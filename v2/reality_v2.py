#!/usr/bin/env python3
"""Reality v2: unified custody + byte-verified Frame-Transform-Invariant checker.

Closes manual-signer and replay seams under Rules F11 and F12:
  - `verify-proof` replays a 9-line ASCII `reality 2` transform-proof directly against
    the presented SHA-256-pinned TSV bytes (zero trusted bridge key) and reports
    `FRAME-ARTIFACT` (exit 14) for probe frame-dependence without modifying custody state.
  - `undermine-transform` records a claim-level demotion: an empirically verified
    `FRAME-ARTIFACT` demotes that specific probe on `source-foundation` to `VALID-LOCAL-ONLY`
    (exit 19) and blocks cross-frame citation, without knocking down the whole foundation or
    tainting unrelated empirical measurements tagged on the same foundation.
  - Whole-foundation undermining is reserved for empirically verified foundation-level
    contradictions (`undermine` with a `share-agrees` witness that `DOES-NOT-HOLD`).
  - Every `undermine` (v1 witness), `transform-undermine` / claim-demotion, and `shift-adoption`
    entry stores its backing bytes under `ledger/blobs/` and is replayed fail-closed
    (`LEDGER-UNREADABLE`, exit 6) on missing/corrupted blobs or replay errors.
  - `ledger/log` is hash-chained (`prev_hash` / `entry_hash`). Naive deletion, insertion,
    reordering, or silent edits without recomputing the chain fail closed. Tail truncation
    or a full unkeyed rehash by a writer of `ledger/log` is outside that local check.
  - `ledger/adopters` must explicitly pin every active key with `namespaces="..."` restricted
    to the five declared SSH namespaces.

Every output line is strictly closed through state(). No prose is parsed or echoed.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, NamedTuple

import domain_agent_observer as A
import domain_ai_eval as E
import expr_domain as EX
import frames as F
import prob_domain as PR

NAMESPACE = "reality-adopt-1"
FOUNDATION_NAMESPACE = "reality-foundation-1"
UNDERMINE_NAMESPACE = "reality-undermine-1"
TRANSFORM_NAMESPACE = "reality-transform-1"
SHIFT_NAMESPACE = "reality-shift-1"
ALL_NAMESPACES = (
    NAMESPACE,
    FOUNDATION_NAMESPACE,
    UNDERMINE_NAMESPACE,
    TRANSFORM_NAMESPACE,
    SHIFT_NAMESPACE,
)
CODES = {
    "HOLDS": 0, "DOES-NOT-HOLD": 1, "NOT-CHECKED": 2, "REFUSED": 3, "NOT-RUN": 4,
    "NOT-RECORDED": 5, "LEDGER-UNREADABLE": 6, "FAILED": 7, "PROPOSED": 8, "ADOPTED": 9,
    "NOT-DELIVERED": 10, "UNDERMINED": 11, "HOLDS-UNDERMINED": 12, "IMPACT": 13,
    "FRAME-ARTIFACT": 14, "UNCONTESTED": 15, "INVARIANT-UNDER": 16,
    "UNDERDETERMINED": 17, "PROJECTION-FAILED": 18, "VALID-LOCAL-ONLY": 19,
}
KINDS = tuple(CODES) + ("DEPENDS",)
RULES = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12")
CONDITIONS = (
    "not-reality-1", "not-five-lines", "no-such-question",
    "not-a-table-line", "not-a-predicate-line", "not-a-bar-line", "bar-above-whole", "same-table",
    "not-proposed", "not-verified", "no-adoption", "proposal-only", "adoption-not-verified",
    "signed-other-measure",
    "usage", "file-count", "measure-file-unreadable", "signature-file-unreadable",
    "log-not-written", "ssh-keygen-not-run",
    "log-unreadable", "log-line-not-json", "log-line-not-a-record", "adopters-unreadable",
    "unexpected",
    "bad-line-count", "not-a-foundation-line", "not-a-rests-on-line", "rests-on-not-ascending",
    "not-a-tag-line", "not-a-table-line-of-tag", "parent-not-adopted", "foundation-not-adopted",
    "not-an-undermine-line", "not-a-witness-line", "other-witness", "not-a-comparison",
    "witness-not-presented", "witness-holds", "not-a-side", "both-sides",
    "foundation-file-unreadable", "tag-file-unreadable", "undermine-file-unreadable", "bad-hash",
    # Rule F11 (byte-verified transform-proof)
    "not-reality-2", "not-a-transform-proof-line", "not-a-source-foundation-line",
    "not-a-target-foundation-line", "not-a-source-table-line", "not-a-target-table-line",
    "same-foundation", "bad-epsilon", "bad-shift-line", "bad-probe-line",
    "proof-file-unreadable", "proof-not-presented", "bad-vector-table",
    "table-not-tagged", "transform-refused", "probe-is-invariant",
    "probe-uncontested", "claim-not-true-in-source", "direction-not-broken",
    # Fail-closed replay & adopters isolation
    "blob-unreadable", "replay-failed", "adopters-unpinned",
    "hash-chain-broken", "signature-unverified",
    # Rule F12 (multi-hop shift graph + model comparison)
    "not-a-shift-edge-line", "not-a-probe-query-line", "not-a-model-comparison-line",
    "not-an-observed-table-line", "not-a-candidate-table-line", "bad-projection-line",
    "shift-file-unreadable", "probe-file-unreadable", "comparison-file-unreadable",
    "cycle-broken", "duplicate-shift", "foundation-not-in-graph", "reading-mismatch",
)
FILE_TOKENS = (
    "presented", "unreadable", "other-bytes",
    "passes", "no-final-newline", "repeated-column", "ragged-row", "no-rows", "no-such-column",
    "no-match",
)
SLOTS = (
    "outcome", "rule", "condition", "line", "given", "named",
    "file-1", "file-2", "log-line", "foundation", "tag", "side", "measure", "proof", "shift",
    "signed-measure", "adoption-line",
    "matching-1", "rows-1", "matching-2", "rows-2",
    "undermine-line", "undermined", "undermined-foundation", "undermines",
    "foundations", "measures", "frames", "transforms", "passing", "tested",
)
HASH = re.compile("[0-9a-f]{64}")
GENESIS_HASH = "0" * 64
KNOWN_KINDS = (
    "proposal", "adoption", "check",
    "foundation-adoption", "tag", "undermine", "transform-undermine", "shift-adoption",
)
TOKEN = "[!-~]+"
NUM_RE = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TABLE_LINE = ("F2", "table sha256 ([0-9a-f]{64})")
PREDICATE_LINE = ("F3", f"predicate column-equals ({TOKEN}) ({TOKEN})")
BAR_LINE = ("F4", "at-least ([1-9][0-9]{0,17}) of ([1-9][0-9]{0,17})")
FORMS = {
    "question share-at-least": (TABLE_LINE, PREDICATE_LINE, BAR_LINE),
    "question share-agrees": (TABLE_LINE, TABLE_LINE, PREDICATE_LINE),
}


def state(**slots: object) -> str:
    """Write one statement in the closed vocabulary, in listed slot order."""
    if "outcome" not in slots or set(slots) - set(SLOTS):
        raise ValueError(slots)
    parts = []
    for name in SLOTS:
        if name not in slots:
            continue
        value = slots[name]
        if name == "outcome" and value in KINDS:
            text = value
        elif name == "rule" and value in RULES:
            text = value
        elif name == "condition" and value in CONDITIONS:
            text = value
        elif name in ("file-1", "file-2") and value in FILE_TOKENS:
            text = value
        elif (name in ("measure", "signed-measure", "foundation", "tag", "undermined-foundation", "proof", "shift")
              and isinstance(value, str) and HASH.fullmatch(value)):
            text = value
        elif name == "undermined" and value in ("yes", "no"):
            text = value
        elif name == "side" and type(value) is int and value in (1, 2):
            text = str(value)
        elif name == "line" and type(value) is int and 1 <= value <= 99:
            text = str(value)
        elif name == "named" and type(value) is int and value >= 1:
            text = str(value)
        elif name in ("given", "log-line", "adoption-line", "matching-1", "rows-1", "matching-2", "rows-2",
                      "undermine-line", "undermines", "foundations", "measures",
                      "frames", "transforms", "passing", "tested"):
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                text = str(value)
            else:
                raise ValueError(name, value)
        else:
            raise ValueError(name, value)
        parts.append(f"{name}={text}")
    return " ".join(parts)


class Stop(Exception):
    def __init__(self, **slots: object):
        self.slots = slots
        self.statement = state(**slots)
        super().__init__(self.statement)

    def __str__(self) -> str:
        return self.statement


class Refusal(Stop):
    pass


class NotPresented(Stop):
    pass


class NotRun(Stop):
    pass


class WrongFiles(NotRun):
    pass


class Unreadable(Stop):
    pass


class Measure(NamedTuple):
    text: str
    question: str
    tables: tuple[str, ...]
    column: bytes
    value: bytes
    bar: tuple[int, int] | None


class Foundation(NamedTuple):
    text: str
    parents: tuple[str, ...]


class Tag(NamedTuple):
    text: str
    table: str
    foundation: str


class Undermine(NamedTuple):
    text: str
    foundation: str
    witness: str


class TransformProof(NamedTuple):
    text: str
    source_foundation: str
    target_foundation: str
    source_table: str
    target_table: str
    epsilon: float
    epsilon_target: float
    alpha: float
    morphism_kind: str  # "physics_shift" | "agent_gauge" | "agent_projection" | "eval_span"
    frame_kind: str     # "kinematic" | "spacetime" | "internal_policy" | "embedded_to_microstate" | "eval"
    spec: object        # (fwd_op, inv_op) or discards tuple
    probe: object
    probe_line: str


def _guard(fn):
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Stop:
            raise
        except KeyboardInterrupt:
            raise
        except BaseException as error:
            raise Stop(outcome="FAILED", condition="unexpected") from error
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _files(tokens: list[str]) -> dict[str, str]:
    return {f"file-{i}": token for i, token in enumerate(tokens, 1)}


def ident(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@_guard
def form(raw: bytes) -> Measure:
    text = raw.decode("ascii", "replace")
    lines = text.split("\n")
    if lines[0] != "reality 1":
        raise Refusal(outcome="REFUSED", rule="F1", condition="not-reality-1", line=1)
    if len(lines) != 6 or lines[5] != "":
        raise Refusal(outcome="REFUSED", rule="F1", condition="not-five-lines")
    if lines[1] not in FORMS:
        raise Refusal(outcome="REFUSED", rule="F1", condition="no-such-question", line=2)
    question, found = lines[1].removeprefix("question "), []
    refused = {"F2": "not-a-table-line", "F3": "not-a-predicate-line", "F4": "not-a-bar-line"}
    for number, ((rule, pattern), line) in enumerate(zip(FORMS[lines[1]], lines[2:]), 3):
        hit = re.fullmatch(pattern, line)
        if hit is None:
            raise Refusal(outcome="REFUSED", rule=rule, condition=refused[rule], line=number)
        found += hit.groups()
    if question == "share-agrees":
        first, second, column, value = found
        if first == second:
            raise Refusal(outcome="REFUSED", rule="F2", condition="same-table", line=4)
        return Measure(text, question, (first, second), column.encode(), value.encode(), None)
    table, column, value, n, d = found
    if int(n) > int(d):
        raise Refusal(outcome="REFUSED", rule="F4", condition="bar-above-whole", line=5)
    return Measure(text, question, (table,), column.encode(), value.encode(), (int(n), int(d)))


def _lines(raw: bytes, rule: str, low: int, high: int, header: str = "reality 1") -> list[str]:
    lines = raw.decode("ascii", "replace").split("\n")
    if lines[0] != header:
        cond = "not-reality-1" if header == "reality 1" else "not-reality-2"
        raise Refusal(outcome="REFUSED", rule=rule, condition=cond, line=1)
    if not low + 1 <= len(lines) <= high + 1 or lines[-1] != "":
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-line-count")
    return lines[:-1]


def _hash_line(lines: list[str], at: int, prefix: str, rule: str, condition: str) -> str:
    hit = re.fullmatch(prefix + " sha256 ([0-9a-f]{64})", lines[at - 1])
    if hit is None:
        raise Refusal(outcome="REFUSED", rule=rule, condition=condition, line=at)
    return hit.group(1)


@_guard
def parse_foundation(raw: bytes) -> Foundation:
    lines = _lines(raw, "F9", 2, 5)
    if re.fullmatch(f"foundation {TOKEN}", lines[1]) is None:
        raise Refusal(outcome="REFUSED", rule="F9", condition="not-a-foundation-line", line=2)
    parents = tuple(_hash_line(lines, at, "rests-on", "F9", "not-a-rests-on-line")
                    for at in range(3, len(lines) + 1))
    if list(parents) != sorted(set(parents)):
        raise Refusal(outcome="REFUSED", rule="F9", condition="rests-on-not-ascending")
    return Foundation("\n".join(lines) + "\n", parents)


@_guard
def parse_tag(raw: bytes) -> Tag:
    lines = _lines(raw, "F9", 4, 4)
    if lines[1] != "tag":
        raise Refusal(outcome="REFUSED", rule="F9", condition="not-a-tag-line", line=2)
    table = _hash_line(lines, 3, "table", "F9", "not-a-table-line-of-tag")
    return Tag("\n".join(lines) + "\n", table, _hash_line(lines, 4, "rests-on", "F9", "not-a-rests-on-line"))


@_guard
def parse_undermine(raw: bytes) -> Undermine:
    lines = _lines(raw, "F10", 4, 4)
    if lines[1] != "undermine":
        raise Refusal(outcome="REFUSED", rule="F10", condition="not-an-undermine-line", line=2)
    foundation = _hash_line(lines, 3, "foundation", "F10", "not-an-undermine-line")
    return Undermine("\n".join(lines) + "\n", foundation,
                     _hash_line(lines, 4, "witness", "F10", "not-a-witness-line"))


def _parse_float(token: str, rule: str, line_no: int, condition: str) -> float:
    if re.fullmatch(NUM_RE, token) is None:
        raise Refusal(outcome="REFUSED", rule=rule, condition=condition, line=line_no)
    val = float(token)
    if not math.isfinite(val):
        raise Refusal(outcome="REFUSED", rule=rule, condition=condition, line=line_no)
    return val


def _split_top_comma(arg_str: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(arg_str):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return []
        elif ch == "," and depth == 0:
            parts.append(arg_str[start:i])
            start = i + 1
    if depth != 0:
        return []
    parts.append(arg_str[start:])
    return parts


def _parse_expr_str(tok: str, rule: str, line_no: int, cond: str, depth: int = 0) -> EX.Expr:
    if depth > EX.MAX_AST_DEPTH or not tok:
        raise Refusal(outcome="REFUSED", rule=rule, condition=cond, line=line_no)
    if re.fullmatch(NUM_RE, tok):
        v = float(tok)
        if not math.isfinite(v):
            raise Refusal(outcome="REFUSED", rule=rule, condition=cond, line=line_no)
        return EX.Const(v)
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tok):
        return EX.Var(tok)
    m = re.fullmatch(r"([a-z0-9]+)\((.+)\)", tok)
    if m is None:
        raise Refusal(outcome="REFUSED", rule=rule, condition=cond, line=line_no)
    op, inner = m.group(1), m.group(2)
    args = _split_top_comma(inner)
    if op in ("neg", "abs", "sqrt", "sin", "cos") and len(args) == 1:
        return EX.UnaryOp(op, _parse_expr_str(args[0], rule, line_no, cond, depth + 1))
    if op in ("add", "sub", "mul", "div", "atan2") and len(args) == 2:
        return EX.BinOp(
            op,
            _parse_expr_str(args[0], rule, line_no, cond, depth + 1),
            _parse_expr_str(args[1], rule, line_no, cond, depth + 1),
        )
    raise Refusal(outcome="REFUSED", rule=rule, condition=cond, line=line_no)


def _parse_expr_map_tokens(tokens: list[str], rule: str, line_no: int) -> EX.ExprMapOp:
    if not tokens:
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-shift-line", line=line_no)
    pairs: list[tuple[str, EX.Expr]] = []
    for item in tokens:
        if "=" not in item:
            raise Refusal(outcome="REFUSED", rule=rule, condition="bad-shift-line", line=line_no)
        ch, expr_s = item.split("=", 1)
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", ch):
            raise Refusal(outcome="REFUSED", rule=rule, condition="bad-shift-line", line=line_no)
        pairs.append((ch, _parse_expr_str(expr_s, rule, line_no, "bad-shift-line")))
    return EX.ExprMapOp(tuple(pairs))


def _parse_probe_line(probe_line: str, rule: str, line_no: int) -> object:
    if (m := re.fullmatch(f"probe has-retrograde ({TOKEN})", probe_line)):
        return F.HasRetrograde(m.group(1))
    if (m := re.fullmatch(f"probe body-at-rest ({TOKEN})", probe_line)):
        return F.BodyAtRest(m.group(1))
    if (m := re.fullmatch(f"probe pairwise-distance ({TOKEN}) ({TOKEN})", probe_line)):
        return F.PairwiseDistance(m.group(1), m.group(2))
    if (m := re.fullmatch(f"probe triangle-angle ({TOKEN}) ({TOKEN}) ({TOKEN})", probe_line)):
        return F.TriangleAngle(m.group(1), m.group(2), m.group(3))
    if (m := re.fullmatch(f"probe spatial-distance ({TOKEN}) ({TOKEN})", probe_line)):
        return F.SpatialDistance(m.group(1), m.group(2))
    if (m := re.fullmatch(f"probe spacetime-interval ({TOKEN}) ({TOKEN})", probe_line)):
        return F.SpacetimeInterval(m.group(1), m.group(2), c=1.0)
    if probe_line == "probe has-open-future":
        return A.HasOpenFuture()
    if (m := re.fullmatch(r"probe dedicated-slot-tracks ([01])", probe_line)):
        return A.DedicatedSlotTracksSignal(slot=int(m.group(1)))
    if probe_line == "probe causal-internal-sensitivity":
        return A.CausalInternalSensitivity()
    if probe_line == "probe effective-internal-states":
        return A.EffectiveInternalStates()
    if (m := re.fullmatch(f"probe model-clears-bar ({TOKEN}) ({NUM_RE})", probe_line)):
        return E.ModelClearsBar(m.group(1), _parse_float(m.group(2), rule, line_no, "bad-probe-line"))
    if (m := re.fullmatch(f"probe model-beats ({TOKEN}) ({TOKEN})", probe_line)):
        return E.ModelBeats(m.group(1), m.group(2))
    if (m := re.fullmatch(f"probe top-ranked ({TOKEN})", probe_line)):
        return E.TopRanked(m.group(1))
    if (m := re.fullmatch(f"probe expr (series|mean|max|min) ({TOKEN})", probe_line)):
        return EX.ExprProbe(_parse_expr_str(m.group(2), rule, line_no, "bad-probe-line"), reducer=m.group(1))
    if (m := re.fullmatch(f"probe expr (all_le|any_gt) ({NUM_RE}) ({TOKEN})", probe_line)):
        return EX.ExprProbe(
            _parse_expr_str(m.group(3), rule, line_no, "bad-probe-line"),
            reducer=m.group(1),
            threshold=_parse_float(m.group(2), rule, line_no, "bad-probe-line"),
        )
    if (m := re.fullmatch(f"probe dist-mean-beats ({TOKEN}) ({TOKEN})", probe_line)):
        return PR.MeanBeats(m.group(1), m.group(2))
    if (m := re.fullmatch(f"probe dist-median-beats ({TOKEN}) ({TOKEN})", probe_line)):
        return PR.MedianBeats(m.group(1), m.group(2))
    if (m := re.fullmatch(f"probe dist-tail-exceeds ({TOKEN}) ({NUM_RE}) ({NUM_RE})", probe_line)):
        try:
            return PR.TailQuantileExceeds(
                m.group(1),
                _parse_float(m.group(2), rule, line_no, "bad-probe-line"),
                _parse_float(m.group(3), rule, line_no, "bad-probe-line"),
            )
        except F.Refusal:
            raise Refusal(outcome="REFUSED", rule=rule, condition="bad-probe-line", line=line_no)
    if (m := re.fullmatch(f"probe dist-stat-beats ({TOKEN}) ({TOKEN})", probe_line)):
        return PR.StatisticallyBeats(m.group(1), m.group(2))
    if (m := re.fullmatch(f"probe dist-paired-beats ({TOKEN}) ({TOKEN})", probe_line)):
        return PR.PairedStatisticallyBeats(m.group(1), m.group(2))
    raise Refusal(outcome="REFUSED", rule=rule, condition="bad-probe-line", line=line_no)


def _parse_invertible_shift_line(shift_line: str, rule: str, line_no: int) -> tuple[str, str, tuple[object, object]]:
    m_orig = re.fullmatch(f"shift origin-shift ({TOKEN}) inverse origin-shift ({TOKEN})", shift_line)
    m_gal = re.fullmatch(
        f"shift galilean-boost ({NUM_RE}) ({NUM_RE}) ({NUM_RE}) "
        f"inverse galilean-boost ({NUM_RE}) ({NUM_RE}) ({NUM_RE})",
        shift_line,
    )
    m_comp = re.fullmatch(
        f"shift composite-origin-galilean ({TOKEN}) ({NUM_RE}) ({NUM_RE}) ({NUM_RE}) "
        f"inverse ({NUM_RE}) ({NUM_RE}) ({NUM_RE}) ({TOKEN})",
        shift_line,
    )
    m_lor = re.fullmatch(
        f"shift lorentz-boost ({NUM_RE}) inverse lorentz-boost ({NUM_RE})", shift_line
    )
    m_gauge = re.fullmatch(
        r"shift bit-gauge ([01]) ([01]) ([01]) ([01]) ([01]) ([01]) "
        r"inverse bit-gauge ([01]) ([01]) ([01]) ([01]) ([01]) ([01])",
        shift_line,
    )
    m_expr = re.fullmatch(r"shift expr-map (.+) inverse (.+)", shift_line)
    m_dlog = shift_line == "shift dist-log inverse dist-exp"
    m_daff = re.fullmatch(
        f"shift dist-affine ({NUM_RE}) ({NUM_RE}) inverse ({NUM_RE}) ({NUM_RE})", shift_line
    )
    if m_orig:
        return "physics_shift", "kinematic", (F.OriginShiftOp(m_orig.group(1)), F.OriginShiftOp(m_orig.group(2)))
    if m_gal:
        nums = [_parse_float(g, rule, line_no, "bad-shift-line") for g in m_gal.groups()]
        return "physics_shift", "kinematic", (
            F.GalileanBoostOp((nums[0], nums[1], nums[2])),
            F.GalileanBoostOp((nums[3], nums[4], nums[5])),
        )
    if m_comp:
        g = m_comp.groups()
        v_fwd = (_parse_float(g[1], rule, line_no, "bad-shift-line"),
                 _parse_float(g[2], rule, line_no, "bad-shift-line"),
                 _parse_float(g[3], rule, line_no, "bad-shift-line"))
        v_inv = (_parse_float(g[4], rule, line_no, "bad-shift-line"),
                 _parse_float(g[5], rule, line_no, "bad-shift-line"),
                 _parse_float(g[6], rule, line_no, "bad-shift-line"))
        fwd = F.CompositeOp((F.OriginShiftOp(g[0]), F.GalileanBoostOp(v_fwd)))
        inv = F.CompositeOp((F.GalileanBoostOp(v_inv), F.OriginShiftOp(g[7])))
        return "physics_shift", "kinematic", (fwd, inv)
    if m_lor:
        b1 = _parse_float(m_lor.group(1), rule, line_no, "bad-shift-line")
        b2 = _parse_float(m_lor.group(2), rule, line_no, "bad-shift-line")
        return "physics_shift", "spacetime", (F.LorentzBoostOp(b1, c=1.0), F.LorentzBoostOp(b2, c=1.0))
    if m_gauge:
        bits = [int(g) for g in m_gauge.groups()]
        return "agent_gauge", "internal_policy", (A.BitGaugeShiftOp(*bits[:6]), A.BitGaugeShiftOp(*bits[6:]))
    if m_expr:
        fwd_m = _parse_expr_map_tokens(m_expr.group(1).split(" "), rule, line_no)
        inv_m = _parse_expr_map_tokens(m_expr.group(2).split(" "), rule, line_no)
        return "expr_shift", "expr", (fwd_m, inv_m)
    if m_dlog:
        return "dist_shift", "samples", (PR.LogExpDistShiftOp("log"), PR.LogExpDistShiftOp("exp"))
    if m_daff:
        nums = [_parse_float(g, rule, line_no, "bad-shift-line") for g in m_daff.groups()]
        try:
            return "dist_shift", "samples", (PR.AffineDistShiftOp(nums[0], nums[1]), PR.AffineDistShiftOp(nums[2], nums[3]))
        except F.Refusal:
            raise Refusal(outcome="REFUSED", rule=rule, condition="bad-shift-line", line=line_no)
    raise Refusal(outcome="REFUSED", rule=rule, condition="bad-shift-line", line=line_no)


class ShiftEdge(NamedTuple):
    text: str
    source_foundation: str
    target_foundation: str
    source_table: str
    target_table: str
    epsilon: float
    epsilon_target: float
    alpha: float
    morphism_kind: str  # "physics_shift" | "agent_gauge"
    frame_kind: str     # "kinematic" | "spacetime" | "internal_policy"
    forward_op: object
    inverse_op: object


class ProbeQuery(NamedTuple):
    text: str
    foundation: str
    probe: object
    probe_line: str
    alpha: float
    alpha_specified: bool


class ModelComparison(NamedTuple):
    text: str
    observed_table: str
    epsilon: float
    alpha: float
    proj_kind: str       # "sky-angles" | "external-io"
    proj_op: object      # F.SkyAnglesOp | A.ExternalIOProjectionOp
    discards: tuple[str, ...]
    candidate_tables: tuple[str, ...]


def _parse_eps_line(line: str, rule: str, line_no: int) -> tuple[float, float]:
    m_eps = re.fullmatch(f"epsilon ({NUM_RE})(?: ({NUM_RE}))?", line)
    if m_eps is None:
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-epsilon", line=line_no)
    eps_src = _parse_float(m_eps.group(1), rule, line_no, "bad-epsilon")
    eps_tgt = _parse_float(m_eps.group(2), rule, line_no, "bad-epsilon") if m_eps.group(2) else eps_src
    if eps_src <= 0.0 or eps_tgt <= 0.0:
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-epsilon", line=line_no)
    return eps_src, eps_tgt


def _parse_alpha_line(line: str, rule: str, line_no: int) -> float:
    m_a = re.fullmatch(f"alpha ({NUM_RE})", line)
    if m_a is None:
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-epsilon", line=line_no)
    alpha = _parse_float(m_a.group(1), rule, line_no, "bad-epsilon")
    if not (0.0 < alpha < 0.5):
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-epsilon", line=line_no)
    return alpha


def _parse_pair_header(lines: list[str], rule: str) -> tuple[str, str, str, str, float, float]:
    src_f = _hash_line(lines, 3, "source-foundation", rule, "not-a-source-foundation-line")
    tgt_f = _hash_line(lines, 4, "target-foundation", rule, "not-a-target-foundation-line")
    if src_f == tgt_f:
        raise Refusal(outcome="REFUSED", rule=rule, condition="same-foundation", line=4)
    src_t = _hash_line(lines, 5, "source-table", rule, "not-a-source-table-line")
    tgt_t = _hash_line(lines, 6, "target-table", rule, "not-a-target-table-line")
    if src_t == tgt_t:
        raise Refusal(outcome="REFUSED", rule=rule, condition="same-table", line=6)
    eps_src, eps_tgt = _parse_eps_line(lines[6], rule, 7)
    return src_f, tgt_f, src_t, tgt_t, eps_src, eps_tgt


@_guard
def parse_shift_edge(raw: bytes) -> ShiftEdge:
    """Parse an 8-line ASCII `reality 2` shift-edge doc (Rule F12), optional trailing alpha."""
    lines = _lines(raw, "F12", 8, 9, header="reality 2")
    if lines[1] != "shift-edge":
        raise Refusal(outcome="REFUSED", rule="F12", condition="not-a-shift-edge-line", line=2)
    src_f, tgt_f, src_t, tgt_t, eps, eps_tgt = _parse_pair_header(lines, "F12")
    mkind, fkind, (fwd, inv) = _parse_invertible_shift_line(lines[7], "F12", 8)
    alpha = 0.05
    if len(lines) == 9:
        alpha = _parse_alpha_line(lines[8], "F12", 9)
    return ShiftEdge("\n".join(lines) + "\n", src_f, tgt_f, src_t, tgt_t, eps, eps_tgt, alpha, mkind, fkind, fwd, inv)


@_guard
def parse_probe_query(raw: bytes) -> ProbeQuery:
    """Parse a 4-line ASCII `reality 2` probe-query doc (Rule F12), optional trailing alpha."""
    lines = _lines(raw, "F12", 4, 5, header="reality 2")
    if lines[1] != "probe-query":
        raise Refusal(outcome="REFUSED", rule="F12", condition="not-a-probe-query-line", line=2)
    fid = _hash_line(lines, 3, "foundation", "F12", "not-a-foundation-line")
    alpha = 0.05
    alpha_specified = False
    if len(lines) == 5:
        alpha = _parse_alpha_line(lines[4], "F12", 5)
        alpha_specified = True
    return ProbeQuery(
        "\n".join(lines) + "\n", fid, _parse_probe_line(lines[3], "F12", 4), lines[3], alpha, alpha_specified,
    )


@_guard
def parse_model_comparison(raw: bytes) -> ModelComparison:
    """Parse a `reality 2` model-comparison doc (6+ lines, Rule F12)."""
    lines = _lines(raw, "F12", 6, 33, header="reality 2")
    if lines[1] != "model-comparison":
        raise Refusal(outcome="REFUSED", rule="F12", condition="not-a-model-comparison-line", line=2)
    obs_t = _hash_line(lines, 3, "observed-table", "F12", "not-an-observed-table-line")
    m_eps = re.fullmatch(f"epsilon ({NUM_RE})", lines[3])
    if m_eps is None:
        raise Refusal(outcome="REFUSED", rule="F12", condition="bad-epsilon", line=4)
    eps = _parse_float(m_eps.group(1), "F12", 4, "bad-epsilon")
    if eps <= 0.0:
        raise Refusal(outcome="REFUSED", rule="F12", condition="bad-epsilon", line=4)
    alpha = 0.05
    proj_at = 4
    if lines[4].startswith("alpha "):
        alpha = _parse_alpha_line(lines[4], "F12", 5)
        proj_at = 5
        if len(lines) < 7:
            raise Refusal(outcome="REFUSED", rule="F12", condition="bad-line-count")

    proj_line = lines[proj_at]
    proj_line_no = proj_at + 1
    m_io = re.fullmatch(f"projection external-io discards ({TOKEN})", proj_line)
    m_sky = re.fullmatch(f"projection sky-angles ({TOKEN}) (.+) discards ({TOKEN})", proj_line)
    m_dmean = re.fullmatch(f"projection dist-mean discards ({TOKEN})", proj_line)
    m_dnoise = re.fullmatch(f"projection dist-noise discards ({TOKEN})", proj_line)
    if m_io:
        proj_kind, proj_op, discards = "external-io", A.ExternalIOProjectionOp(), (m_io.group(1),)
    elif m_dmean:
        proj_kind, proj_op, discards = "dist-mean", PR.MeanSummaryOp(), (m_dmean.group(1),)
    elif m_dnoise:
        proj_kind, proj_op, discards = "dist-noise", PR.SamplingNoiseProjOp(), (m_dnoise.group(1),)
    elif m_sky:
        obs_body, toks = m_sky.group(1), m_sky.group(2).split(" ")
        include_vp = bool(toks and toks[-1] == "venus-phase")
        if include_vp:
            toks = toks[:-1]
        if not toks or any(re.fullmatch(TOKEN, t) is None for t in toks) or len(set(toks)) != len(toks):
            raise Refusal(outcome="REFUSED", rule="F12", condition="bad-projection-line", line=proj_line_no)
        proj_kind = "sky-angles"
        proj_op = F.SkyAnglesOp(obs_body, tuple(toks), include_venus_phase=include_vp)
        discards = (m_sky.group(3),)
    else:
        raise Refusal(outcome="REFUSED", rule="F12", condition="bad-projection-line", line=proj_line_no)

    cands: list[str] = []
    for at in range(proj_at + 2, len(lines) + 1):
        ch = _hash_line(lines, at, "candidate-table", "F12", "not-a-candidate-table-line")
        if ch == obs_t or ch in cands:
            raise Refusal(outcome="REFUSED", rule="F12", condition="same-table", line=at)
        cands.append(ch)
    if not cands:
        raise Refusal(outcome="REFUSED", rule="F12", condition="bad-line-count")
    return ModelComparison("\n".join(lines) + "\n", obs_t, eps, alpha, proj_kind, proj_op, discards, tuple(cands))


@_guard
def parse_transform_proof(raw: bytes) -> TransformProof:
    """Parse a strict 9-line ASCII `reality 2` transform-proof, or refuse under rule F11."""
    lines = _lines(raw, "F11", 9, 10, header="reality 2")
    if lines[1] != "transform-proof":
        raise Refusal(outcome="REFUSED", rule="F11", condition="not-a-transform-proof-line", line=2)
    src_f, tgt_f, src_t, tgt_t, eps, eps_tgt = _parse_pair_header(lines, "F11")

    shift_line = lines[7]
    m_emb = re.fullmatch(f"shift embedded-projection discards ({TOKEN})", shift_line)
    m_span = re.fullmatch(f"shift equivalence-span discards-source ({TOKEN}) discards-target ({TOKEN})", shift_line)
    m_dspan = re.fullmatch(f"shift dist-span discards-source ({TOKEN}) discards-target ({TOKEN})", shift_line)
    if m_emb:
        morphism_kind, frame_kind, spec = "agent_projection", "embedded_to_microstate", (m_emb.group(1),)
    elif m_span:
        morphism_kind, frame_kind, spec = "eval_span", "eval", ((m_span.group(1),), (m_span.group(2),))
    elif m_dspan:
        morphism_kind, frame_kind, spec = "dist_span", "samples", ((m_dspan.group(1),), (m_dspan.group(2),))
    else:
        morphism_kind, frame_kind, spec = _parse_invertible_shift_line(shift_line, "F11", 8)

    probe = _parse_probe_line(lines[8], "F11", 9)
    alpha = 0.05
    if len(lines) == 10:
        alpha = _parse_alpha_line(lines[9], "F11", 10)
    return TransformProof(
        "\n".join(lines) + "\n", src_f, tgt_f, src_t, tgt_t, eps, eps_tgt, alpha,
        morphism_kind, frame_kind, spec, probe, lines[8],
    )


def _tsv_rows(data: bytes, expected_header: list[str], rule: str = "F11") -> list[list[str]]:
    """Strictly decode LF-terminated ASCII TSV and verify exact header + row column count."""
    if not data or not data.endswith(b"\n"):
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-vector-table")
    try:
        raw_lines = data.decode("ascii")[:-1].split("\n")
    except UnicodeDecodeError:
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-vector-table")
    if len(raw_lines) < 2 or raw_lines[0].split("\t") != expected_header:
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-vector-table")
    rows = [row.split("\t") for row in raw_lines[1:]]
    if any(len(cols) != len(expected_header) for cols in rows):
        raise Refusal(outcome="REFUSED", rule=rule, condition="bad-vector-table")
    return rows


def _parse_sky_tsv(data: bytes, frame_name: str, op: F.SkyAnglesOp, eps: float) -> tuple[F.Frame, F.Reading]:
    exp_channels = tuple(f"lon_{t}" for t in op.targets) + (("venus_phase",) if op.include_venus_phase else ())
    times: list[float] = []
    cols_map: dict[str, list[float]] = {ch: [] for ch in exp_channels}
    for cols in _tsv_rows(data, ["t", *exp_channels], "F12"):
        try:
            vals = [float(c) for c in cols]
        except ValueError:
            raise Refusal(outcome="REFUSED", rule="F12", condition="bad-vector-table")
        if not all(math.isfinite(v) for v in vals) or (times and vals[0] <= times[-1]):
            raise Refusal(outcome="REFUSED", rule="F12", condition="bad-vector-table")
        times.append(vals[0])
        for ch, v in zip(exp_channels, vals[1:]):
            cols_map[ch].append(v)
    units = ("deg", "pct") if op.include_venus_phase else ("deg",)
    try:
        fr = F.Frame(frame_name, "sky", op.targets, units, epsilon=eps, channels=exp_channels)
        return fr, F.Reading(fr, tuple(times), {ch: tuple(vs) for ch, vs in cols_map.items()})
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F12", condition="bad-vector-table")


def _parse_vector_tsv(data: bytes, frame_name: str, frame_kind: str, eps: float) -> tuple[F.Frame, F.Reading]:
    if frame_kind == "kinematic":
        by_time: dict[float, dict[str, tuple[float, ...]]] = {}
        time_order: list[float] = []
        for cols in _tsv_rows(data, ["t", "body", "x", "y", "z", "vx", "vy", "vz"]):
            try:
                t_val, vec = float(cols[0]), tuple(float(c) for c in cols[2:8])
            except ValueError:
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            if not (math.isfinite(t_val) and all(math.isfinite(v) for v in vec)):
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            if t_val not in by_time:
                if time_order and t_val <= time_order[-1]:
                    raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
                by_time[t_val] = {}
                time_order.append(t_val)
            elif t_val != time_order[-1] or cols[1] in by_time[t_val]:
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            by_time[t_val][cols[1]] = vec
        entities = tuple(sorted(by_time[time_order[0]]))
        if not entities or any(tuple(sorted(by_time[t])) != entities for t in time_order):
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        try:
            fr = F.Frame(frame_name, "kinematic", entities, ("unit", "unit/t"), epsilon=eps)
            return fr, F.Reading(fr, tuple(time_order), {e: tuple(by_time[t][e] for t in time_order) for e in entities})
        except F.Refusal:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")

    if frame_kind == "spacetime":
        ev_map: dict[str, tuple[float, ...]] = {}
        for cols in _tsv_rows(data, ["event", "t", "x", "y", "z"]):
            if cols[0] in ev_map:
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            try:
                coords = tuple(float(c) for c in cols[1:5])
            except ValueError:
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            if not all(math.isfinite(v) for v in coords):
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            ev_map[cols[0]] = coords
        try:
            fr = F.Frame(frame_name, "spacetime", tuple(sorted(ev_map)), ("t", "x"), epsilon=eps)
            return fr, F.Reading(fr, (0.0,), ev_map)
        except F.Refusal:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")

    raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")


def _present_pair(expected_hashes: tuple[str, str], files: tuple[Path, Path], pid: str) -> tuple[bytes, bytes]:
    held, tokens = [], []
    for named, path in zip(expected_hashes, files):
        try:
            data = path.read_bytes()
        except OSError:
            tokens.append("unreadable")
            continue
        if hashlib.sha256(data).hexdigest() != named:
            tokens.append("other-bytes")
        else:
            tokens.append("presented")
            held.append(data)
    if any(tok != "presented" for tok in tokens):
        raise NotPresented(outcome="NOT-RECORDED", proof=pid, **_files(tokens))
    return held[0], held[1]


def _parse_eval_tsv(data: bytes, frame_name: str, eps: float) -> tuple[E.EvalFrame, E.EvalReading]:
    scores: dict[str, float] = {}
    entities: list[str] = []
    for ent, raw_val in _tsv_rows(data, ["entity", "score"]):
        if ent in scores:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        try:
            val = float(raw_val)
        except ValueError:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        if not math.isfinite(val):
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        entities.append(ent)
        scores[ent] = val
    try:
        fr = E.EvalFrame(frame_name, tuple(entities), "score", epsilon=eps)
        return fr, E.EvalReading(fr, scores)
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")


def _parse_agent_tsv(data: bytes, frame_name: str, kind: str, eps: float) -> tuple[A.AgentFrame, A.AgentReading]:
    headers = {
        "internal_policy": ["env_vis", "r0", "r1", "self_signal", "next_action"],
        "embedded": ["t", "env_vis", "r0", "r1", "action", "reward"],
        "microstate": ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"],
        "io": ["t", "env_vis", "action", "reward"],
    }
    if kind not in headers:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
    rows: list[tuple[int, ...]] = []
    seen_keys: set[tuple[int, ...]] = set()
    prev_t: int | None = None
    for cols in _tsv_rows(data, headers[kind]):
        try:
            ints = tuple(int(c) for c in cols)
        except ValueError:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        if kind == "internal_policy":
            if ints[:3] in seen_keys:
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            seen_keys.add(ints[:3])
        else:
            if prev_t is not None and ints[0] <= prev_t:
                raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
            prev_t = ints[0]
        rows.append(ints)
    if kind == "internal_policy":
        rows.sort(key=lambda r: r[:3])
    try:
        fr = A.AgentFrame(frame_name, kind, epsilon=eps)  # type: ignore[arg-type]
        return fr, A.AgentReading(fr, tuple(rows))
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")


def _parse_expr_tsv(data: bytes, frame_name: str, eps: float) -> tuple[EX.ExprFrame, EX.ExprReading]:
    if not data or not data.endswith(b"\n"):
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
    try:
        raw_lines = data.decode("ascii")[:-1].split("\n")
    except UnicodeDecodeError:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
    if len(raw_lines) < 2:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
    header = raw_lines[0].split("\t")
    if not header or len(set(header)) != len(header):
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
    cols_map: dict[str, list[float]] = {ch: [] for ch in header}
    for row_str in raw_lines[1:]:
        cols = row_str.split("\t")
        if len(cols) != len(header):
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        try:
            vals = [float(c) for c in cols]
        except ValueError:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        if not all(math.isfinite(v) for v in vals):
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        for ch, v in zip(header, vals):
            cols_map[ch].append(v)
    try:
        fr = EX.ExprFrame(frame_name, tuple(header), ("u",), epsilon=eps)
        return fr, EX.ExprReading(fr, {ch: tuple(vs) for ch, vs in cols_map.items()})
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")


def _parse_dist_tsv(data: bytes, frame_name: str, kind: str, eps: float, alpha: float = 0.05) -> tuple[PR.DistFrame, PR.DistReading]:
    samples: dict[str, list[float]] = {}
    entities: list[str] = []
    for ent, raw_val in _tsv_rows(data, ["entity", "sample"]):
        try:
            val = float(raw_val)
        except ValueError:
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        if not math.isfinite(val):
            raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")
        if ent not in samples:
            entities.append(ent)
            samples[ent] = []
        samples[ent].append(val)
    try:
        fr = PR.DistFrame(frame_name, kind, tuple(entities), "u", epsilon=eps, alpha=alpha)  # type: ignore[arg-type]
        return fr, PR.DistReading(fr, {e: tuple(vs) for e, vs in samples.items()})
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-vector-table")


def _seed_pair(eng: object, f_src: object, r_src: object, f_tgt: object, r_tgt: object) -> None:
    for frame, reading in ((f_src, r_src), (f_tgt, r_tgt)):
        if frame.name not in eng._frames:  # type: ignore[attr-defined]
            eng.register_frame(frame)  # type: ignore[attr-defined]
            eng.add_reading(reading)  # type: ignore[attr-defined]
        else:
            existing = eng._frames[frame.name]  # type: ignore[attr-defined]
            if existing != frame:
                raise F.Refusal("REFUSED_READING_MISMATCH", f"frame metadata mismatch for '{frame.name}'")
            if frame.name in eng._readings:  # type: ignore[attr-defined]
                diff = eng._diff(eng._readings[frame.name], reading)  # type: ignore[attr-defined]
                if not (diff == 0.0):
                    raise F.Refusal("REFUSED_READING_MISMATCH", f"reading mismatch for '{frame.name}'")


def _run_frames_proof(
    p: TransformProof, src_bytes: bytes, tgt_bytes: bytes, pid: str
) -> F.Verdict:
    """Replay any unified morphism directly from raw bytes.

    Returns FRAME_ARTIFACT for probe frame-dependence (enforcing True -> False orientation on
    boolean probes). Claim-level demotion (`undermine-transform`) uses the same empirical check
    for every morphism; whole-foundation undermining is not performed here.
    """
    if p.epsilon != p.epsilon_target:
        raise Refusal(outcome="REFUSED", rule="F11", condition="bad-epsilon", line=7, proof=pid)
    try:
        if p.morphism_kind == "physics_shift":
            eng: object = F.FrameEngine()
            _seed_pair(eng, *_parse_vector_tsv(src_bytes, "SourceFrame", p.frame_kind, p.epsilon),
                       *_parse_vector_tsv(tgt_bytes, "TargetFrame", p.frame_kind, p.epsilon_target))
            fwd_op, inv_op = p.spec  # type: ignore[misc]
            eng.register_shift(F.InvertibleShift("T_proof", "SourceFrame", "TargetFrame", fwd_op, inv_op))  # type: ignore[attr-defined]
        elif p.morphism_kind == "agent_gauge":
            eng = A.AgentFrameEngine()
            _seed_pair(eng, *_parse_agent_tsv(src_bytes, "SourceFrame", "internal_policy", p.epsilon),
                       *_parse_agent_tsv(tgt_bytes, "TargetFrame", "internal_policy", p.epsilon_target))
            fwd_op, inv_op = p.spec  # type: ignore[misc]
            eng.register_shift(A.AgentShift("T_gauge", "SourceFrame", "TargetFrame", fwd_op, inv_op))  # type: ignore[attr-defined]
        elif p.morphism_kind == "agent_projection":
            f_src, r_src = _parse_agent_tsv(src_bytes, "SourceFrame", "embedded", p.epsilon)
            f_tgt, r_tgt = _parse_agent_tsv(tgt_bytes, "TargetFrame", "microstate", p.epsilon_target)
            if A._rows_exact_diff(A._apply_agent_proj(A.EmbeddedProjectionOp(), r_tgt, f_src), r_src) > 0.0:
                raise F.Refusal("REFUSED_READING_MISMATCH", "microstate does not project to embedded trace")
            eng = A.AgentFrameEngine()
            _seed_pair(eng, f_src, r_src, f_tgt, r_tgt)
            eng.register_projection(A.AgentProjection("P_emb", "TargetFrame", "SourceFrame", A.EmbeddedProjectionOp(), discards=p.spec))  # type: ignore[attr-defined]
        elif p.morphism_kind == "eval_span":
            eng = E.EvalFrameEngine()
            _seed_pair(eng, *_parse_eval_tsv(src_bytes, "SourceFrame", p.epsilon),
                       *_parse_eval_tsv(tgt_bytes, "TargetFrame", p.epsilon_target))
            disc_a, disc_b = p.spec  # type: ignore[misc]
            eng.register_span(E.EquivalenceSpan("Span_proof", "SourceFrame", "TargetFrame", disc_a, disc_b))  # type: ignore[attr-defined]
        elif p.morphism_kind == "expr_shift":
            eng = EX.ExprEngine()
            _seed_pair(eng, *_parse_expr_tsv(src_bytes, "SourceFrame", p.epsilon),
                       *_parse_expr_tsv(tgt_bytes, "TargetFrame", p.epsilon_target))
            fwd_op, inv_op = p.spec  # type: ignore[misc]
            eng.register_shift(EX.ExprShift("T_expr", "SourceFrame", "TargetFrame", fwd_op, inv_op))  # type: ignore[attr-defined]
        elif p.morphism_kind == "dist_shift":
            eng = PR.DistEngine()
            _seed_pair(eng, *_parse_dist_tsv(src_bytes, "SourceFrame", "samples", p.epsilon, p.alpha),
                       *_parse_dist_tsv(tgt_bytes, "TargetFrame", "samples", p.epsilon_target, p.alpha))
            fwd_op, inv_op = p.spec  # type: ignore[misc]
            eng.register_shift(PR.DistShift("T_dist", "SourceFrame", "TargetFrame", fwd_op, inv_op))  # type: ignore[attr-defined]
        elif p.morphism_kind == "dist_span":
            eng = PR.DistEngine()
            _seed_pair(eng, *_parse_dist_tsv(src_bytes, "SourceFrame", "samples", p.epsilon, p.alpha),
                       *_parse_dist_tsv(tgt_bytes, "TargetFrame", "samples", p.epsilon_target, p.alpha))
            disc_a, disc_b = p.spec  # type: ignore[misc]
            eng.register_span(PR.DistSpan("Span_dist", "SourceFrame", "TargetFrame", disc_a, disc_b))  # type: ignore[attr-defined]
        else:
            raise F.Refusal("REFUSED_UNSUPPORTED_OP", f"unknown morphism: {p.morphism_kind}")
        verdict = eng.evaluate_probe(p.probe, "SourceFrame")  # type: ignore[attr-defined]
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F11", condition="transform-refused", proof=pid)

    if verdict.kind == "INVARIANT_UNDER":
        raise Refusal(outcome="REFUSED", rule="F11", condition="probe-is-invariant", proof=pid)
    if verdict.kind == "UNCONTESTED":
        raise Refusal(outcome="REFUSED", rule="F11", condition="probe-uncontested", proof=pid)
    if verdict.kind != "FRAME_ARTIFACT":
        raise Refusal(outcome="REFUSED", rule="F11", condition="transform-refused", proof=pid)

    val_src, val_tgt = verdict.fields["value_in_frame"], verdict.fields["value_after_transform"]
    if isinstance(val_src, bool) and isinstance(val_tgt, bool):
        if val_src is not True:
            raise Refusal(outcome="REFUSED", rule="F11", condition="claim-not-true-in-source", proof=pid)
        if val_tgt is not False:
            raise Refusal(outcome="REFUSED", rule="F11", condition="direction-not-broken", proof=pid)
    return verdict


@_guard
def verify_proof(raw: bytes, src_path: Path, tgt_path: Path) -> str:
    """Permissionless, zero-key byte verification of a `reality 2` transform-proof."""
    p = parse_transform_proof(raw)
    pid = ident(p.text)
    src_bytes, tgt_bytes = _present_pair((p.source_table, p.target_table), (src_path, tgt_path), pid)
    _run_frames_proof(p, src_bytes, tgt_bytes, pid)
    return state(outcome="FRAME-ARTIFACT", foundation=p.source_foundation, proof=pid)


def _ask_bytes(m: Measure, held: list[bytes]) -> list[tuple[int, list[list[bytes]]]]:
    mid = ident(m.text)
    asked, status = [], []
    for data in held:
        header, *body = [line.split(b"\t") for line in data[:-1].split(b"\n")]
        if not data.endswith(b"\n"):
            token = "no-final-newline"
        elif len(set(header)) != len(header):
            token = "repeated-column"
        elif any(len(row) != len(header) for row in body):
            token = "ragged-row"
        elif not body:
            token = "no-rows"
        elif m.column not in header:
            token = "no-such-column"
        else:
            token = "passes"
            asked.append((header.index(m.column), body))
        status.append(token)
    if any(token != "passes" for token in status):
        raise Refusal(outcome="REFUSED", rule="F8", measure=mid, **_files(status))
    if m.question == "share-agrees" and not any(m.value in (row[at] for row in body) for at, body in asked):
        raise Refusal(outcome="REFUSED", rule="F8", measure=mid, **_files(["no-match"] * len(asked)))
    return asked


def _present_measure(m: Measure, files: tuple[Path, ...]) -> tuple[list[bytes], list[tuple[int, list[list[bytes]]]]]:
    mid = ident(m.text)
    if len(files) != len(m.tables):
        raise WrongFiles(outcome="NOT-RUN", condition="file-count", given=len(files),
                         named=len(m.tables), measure=mid)
    held, tokens = [], []
    for named, file in zip(m.tables, files):
        try:
            data = file.read_bytes()
        except OSError:
            tokens.append("unreadable")
            continue
        if hashlib.sha256(data).hexdigest() != named:
            tokens.append("other-bytes")
        else:
            tokens.append("presented")
            held.append(data)
    if any(token != "presented" for token in tokens):
        raise NotPresented(outcome="NOT-RECORDED", measure=mid, **_files(tokens))
    return held, _ask_bytes(m, held)


@_guard
def ask(m: Measure, files: tuple[Path, ...]) -> list[tuple[int, list[list[bytes]]]]:
    return _present_measure(m, files)[1]


SIGNED_KINDS = {
    "foundation-adoption": ("foundation", "adopter", "signature"),
    "tag": ("tag", "adopter", "signature"),
    "undermine": ("undermine", "witness", "adopter", "signature"),
    "transform-undermine": ("proof", "adopter", "signature"),
    "shift-adoption": ("shift", "adopter", "signature"),
}


def _canonical_entry_bytes(entry: dict) -> bytes:
    payload = {k: entry[k] for k in entry if k != "entry_hash"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _entry_hash(entry: dict) -> str:
    return hashlib.sha256(_canonical_entry_bytes(entry)).hexdigest()


_LEDGER_LOCKS: dict[str, list[int]] = {}


@contextmanager
def _ledger_lock(ledger: Path) -> Iterator[None]:
    ledger.mkdir(parents=True, exist_ok=True)
    key = str(ledger.resolve())
    held = _LEDGER_LOCKS.get(key)
    if held is not None:
        held[1] += 1
        try:
            yield
        finally:
            held[1] -= 1
        return
    lock_path = ledger / ".lock"
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _LEDGER_LOCKS[key] = [fd, 1]
        yield
    finally:
        _LEDGER_LOCKS.pop(key, None)
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _ledger_mutating(fn):
    def wrapped(ledger: Path, *args, **kwargs):
        with _ledger_lock(ledger):
            return fn(ledger, *args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def entries(ledger: Path) -> list[dict]:
    return [entry for _, entry in _records(ledger)]


def _records(ledger: Path) -> list[tuple[int, dict]]:
    if ledger.exists() and not ledger.is_dir():
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-unreadable")
    try:
        text = (ledger / "log").read_bytes().decode()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError):
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-unreadable")
    found = []
    prev = GENESIS_HASH
    for number, line in enumerate(text.removesuffix("\n").split("\n") if text else [], 1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-json",
                             **{"log-line": number})
        except (ValueError, RecursionError):
            entry = None
        if not isinstance(entry, dict) or not isinstance(entry.get("kind"), str):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-a-record",
                             **{"log-line": number})
        kind = entry["kind"]
        if kind not in KNOWN_KINDS:
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-a-record",
                             **{"log-line": number})
        if kind == "proposal" and not isinstance(entry.get("measure"), str):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-a-record",
                             **{"log-line": number})
        if kind == "adoption" and not all(isinstance(entry.get(key), str)
                                          for key in ("measure", "adopter", "signature")):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-a-record",
                             **{"log-line": number})
        if kind == "check" and not isinstance(entry.get("outcome"), str):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-a-record",
                             **{"log-line": number})
        if kind in SIGNED_KINDS and not all(isinstance(entry.get(key), str) for key in SIGNED_KINDS[kind]):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="log-line-not-a-record",
                             **{"log-line": number})
        prev_hash = entry.get("prev_hash")
        entry_hash = entry.get("entry_hash")
        if (not isinstance(prev_hash, str) or not HASH.fullmatch(prev_hash)
                or not isinstance(entry_hash, str) or not HASH.fullmatch(entry_hash)
                or prev_hash != prev or _entry_hash(entry) != entry_hash):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="hash-chain-broken",
                             **{"log-line": number})
        prev = entry_hash
        found.append((number, entry))
    return found


def _record_unlocked(ledger: Path, **entry: str) -> int:
    path = ledger / "log"
    data = path.read_bytes() if path.exists() else b""
    if data and not data.endswith(b"\n"):
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    prev = GENESIS_HASH
    if data:
        last = json.loads(data.decode().rstrip("\n").split("\n")[-1])
        if not isinstance(last, dict) or not isinstance(last.get("entry_hash"), str):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="hash-chain-broken")
        prev = last["entry_hash"]
    chained = dict(entry)
    chained["prev_hash"] = prev
    chained["entry_hash"] = _entry_hash(chained)
    with open(path, "a", encoding="utf-8", newline="\n") as log:
        log.write(json.dumps(chained, sort_keys=True, separators=(",", ":")) + "\n")
        log.flush()
        os.fsync(log.fileno())
    return data.count(b"\n") + 1


def record(ledger: Path, **entry: str) -> int:
    try:
        with _ledger_lock(ledger):
            return _record_unlocked(ledger, **entry)
    except Stop:
        raise
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    except (json.JSONDecodeError, UnicodeError, ValueError, TypeError):
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="hash-chain-broken")


def _adopters(ledger: Path) -> None:
    try:
        raw = (ledger / "adopters").read_bytes()
        text = raw.decode("ascii")
    except (OSError, UnicodeDecodeError):
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unreadable")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if re.search(r'(?:^|[\s,])namespaces=(?!")', stripped):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unpinned")
        m = re.fullmatch(r'(\S+)\s+((?:[^"\s]|"[^"]*")*)\s+(\S+)\s+(\S+)(?:\s+.*)?', stripped)
        if m is None:
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unpinned")
        options, keytype = m.group(2), m.group(3)
        if not keytype.startswith(("ssh-", "ecdsa-", "sk-")):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unpinned")
        ns_hits = [
            opt for opt in re.findall(r'(?:^|,)(namespaces="[^"]*")(?=,|$)', options)
        ]
        if len(ns_hits) != 1:
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unpinned")
        ns_list = ns_hits[0].removeprefix('namespaces="').removesuffix('"').split(",")
        if (not ns_list or len(set(ns_list)) != len(ns_list)
                or any(ns not in ALL_NAMESPACES for ns in ns_list)):
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unpinned")
        principal = m.group(1)
        if re.fullmatch(r"[A-Za-z0-9._@-]+", principal) is None:
            raise Unreadable(outcome="LEDGER-UNREADABLE", condition="adopters-unpinned")


def signed(ledger: Path, adopter: str, text: str, signature: str, namespace: str = NAMESPACE) -> bool:
    if not re.fullmatch("[A-Za-z0-9._@-]+", adopter):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        sigfile = Path(tmp, "sig")
        sigfile.write_bytes(signature.replace("\r\n", "\n").encode("ascii", "replace"))
        try:
            done = subprocess.run(
                ["ssh-keygen", "-Y", "verify", "-f", str(ledger / "adopters"), "-I", adopter,
                 "-n", namespace, "-s", str(sigfile)],
                input=text.encode(), capture_output=True,
            )
        except OSError:
            raise NotRun(outcome="NOT-RUN", condition="ssh-keygen-not-run")
        return done.returncode == 0


def _formed(text: str) -> bool:
    try:
        return form(text.encode()) is not None
    except (Stop, UnicodeError):
        return False


@_guard
@_ledger_mutating
def propose(ledger: Path, raw: bytes, *tables: Path) -> str:
    m = form(raw)
    ask(m, tables)
    if not any(e["kind"] == "proposal" and e["measure"] == m.text for e in entries(ledger)):
        record(ledger, kind="proposal", measure=m.text)
    return state(outcome="PROPOSED", measure=ident(m.text))


@_guard
@_ledger_mutating
def adopt(ledger: Path, raw: bytes, adopter: str, signature: str, *tables: Path) -> str:
    m = form(raw)
    ask(m, tables)
    mid = ident(m.text)
    proposed = [e["measure"] for e in entries(ledger) if e["kind"] == "proposal"]
    if m.text not in proposed:
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-proposed", measure=mid)
    _adopters(ledger)
    if not signed(ledger, adopter, m.text, signature):
        for other in proposed:
            if other != m.text and _formed(other) and signed(ledger, adopter, other, signature):
                raise Refusal(outcome="REFUSED", rule="F7", condition="signed-other-measure",
                              measure=mid, **{"signed-measure": ident(other)})
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-verified", measure=mid)
    line = record(ledger, kind="adoption", measure=m.text, adopter=adopter, signature=signature)
    return state(outcome="ADOPTED", measure=mid, **{"adoption-line": line})


@_guard
def check(ledger: Path, raw: bytes, *tables: Path) -> str:
    return _check(ledger, raw, *tables)[0]


def _score_measure(m: Measure, asked: list[tuple[int, list[list[bytes]]]]) -> tuple[str, dict[str, int]]:
    counts = [(sum(row[at] == m.value for row in body), len(body)) for at, body in asked]
    if m.question == "share-at-least":
        (matching, total), (n, d) = counts[0], m.bar
        kind = "HOLDS" if matching * d >= n * total else "DOES-NOT-HOLD"
        return kind, {"matching-1": matching, "rows-1": total}
    (a, b), (c, e) = counts
    kind = "HOLDS" if a * e == c * b else "DOES-NOT-HOLD"
    return kind, {"matching-1": a, "rows-1": b, "matching-2": c, "rows-2": e}


def _verdict_with_bytes(ledger: Path, m: Measure, tables: tuple[Path, ...]):
    mid = ident(m.text)
    held: list[bytes] | None = None
    try:
        held, asked = _present_measure(m, tables)
        tokens = None
    except NotPresented as absent:
        tokens = {key: absent.slots[key] for key in absent.slots if key.startswith("file-")}
    log = _records(ledger)
    adoptions = [(n, e) for n, e in log if e["kind"] == "adoption" and e["measure"] == m.text]
    if not adoptions:
        proposed = any(e["kind"] == "proposal" and e["measure"] == m.text for _, e in log)
        condition = "proposal-only" if proposed else "no-adoption"
        raise Refusal(outcome="REFUSED", rule="F6", condition=condition, measure=mid)
    _adopters(ledger)
    adoption = next(((n, e) for n, e in adoptions if signed(ledger, e["adopter"], m.text, e["signature"])),
                    None)
    if adoption is None:
        raise Refusal(outcome="REFUSED", rule="F6", condition="adoption-not-verified", measure=mid)
    line = adoption[0]
    if tokens is not None:
        return None, tokens, line, log, None
    return _score_measure(m, asked), None, line, log, held


def _verdict(ledger: Path, m: Measure, tables: tuple[Path, ...]):
    result, tokens, line, log, _ = _verdict_with_bytes(ledger, m, tables)
    return result, tokens, line, log


@_guard
@_ledger_mutating
def _check(ledger: Path, raw: bytes, *tables: Path) -> tuple[str, str | None]:
    m = form(raw)
    mid = ident(m.text)
    result, tokens, line, log = _verdict(ledger, m, tables)
    graph = _graph(ledger, log)
    if result is None:
        return state(outcome="NOT-CHECKED", measure=mid, **{"adoption-line": line}, **tokens), None
    kind, numbers = result
    fallen = [f for f in graph.undermined if f in graph.under(m.tables)]
    if fallen:
        kind = "HOLDS-UNDERMINED" if kind == "HOLDS" else kind
        numbers = {**numbers, "undermined-foundation": fallen[0], "undermines": len(fallen)}
    statement = state(outcome=kind, measure=mid, **{"adoption-line": line}, **numbers)
    at = record(ledger, kind="check", outcome=statement)
    return statement, state(outcome="NOT-DELIVERED", measure=mid, **{"log-line": at})


class Graph(NamedTuple):
    parents: dict[str, tuple[str, ...]]
    tags: dict[str, list[str]]
    undermined: dict[str, int]
    demoted: dict[tuple[object, ...], int]

    def above(self, start: set[str]) -> set[str]:
        found, todo = set(), list(start)
        while todo:
            fid = todo.pop()
            if fid not in found:
                found.add(fid)
                todo.extend(self.parents.get(fid, ()))
        return found

    def under(self, tables: tuple[str, ...]) -> set[str]:
        return self.above({fid for table in tables for fid in self.tags.get(table, [])})

    def is_undermined(self, fid: str) -> bool:
        return any(anc in self.undermined for anc in self.above({fid}))


def _adopted(ledger: Path, log, text: str) -> bool:
    return any(e["kind"] == "adoption" and e["measure"] == text and signed(ledger, e["adopter"], text, e["signature"])
               for _, e in log)


def _store_blob(ledger: Path, digest: str, data: bytes) -> None:
    blobs = ledger / "blobs"
    tmp_name = None
    try:
        blobs.mkdir(exist_ok=True)
        path = blobs / digest
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="blob-unreadable")
            return
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(blobs))
        try:
            f = os.fdopen(fd, "wb")
        except Exception:
            os.close(fd)
            raise
        with f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
        tmp_name = None
        dir_fd = os.open(str(blobs), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _require_blob(ledger: Path, digest: str, log_line: int) -> bytes:
    path = ledger / "blobs" / digest
    try:
        data = path.read_bytes()
    except OSError:
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="blob-unreadable", **{"log-line": log_line})
    if hashlib.sha256(data).hexdigest() != digest:
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="blob-unreadable", **{"log-line": log_line})
    return data


def _sides_ok(graph: Graph, src_f: str, tgt_f: str, src_t: str, tgt_t: str) -> bool:
    return (
        src_f in graph.parents and tgt_f in graph.parents
        and src_f in graph.tags.get(src_t, []) and tgt_f in graph.tags.get(tgt_t, [])
        and tgt_f not in graph.under((src_t,)) and src_f not in graph.under((tgt_t,))
    )


def _require_sides(graph: Graph, src_f: str, tgt_f: str, src_t: str, tgt_t: str, rule: str, **extra: object) -> None:
    if src_f not in graph.parents:
        raise Refusal(outcome="REFUSED", rule="F9", condition="foundation-not-adopted", foundation=src_f, line=3)
    if tgt_f not in graph.parents:
        raise Refusal(outcome="REFUSED", rule="F9", condition="foundation-not-adopted", foundation=tgt_f, line=4)
    if src_f not in graph.tags.get(src_t, []) or tgt_f not in graph.tags.get(tgt_t, []):
        raise Refusal(outcome="REFUSED", rule=rule, condition="table-not-tagged", **extra)
    if tgt_f in graph.under((src_t,)) or src_f in graph.under((tgt_t,)):
        raise Refusal(outcome="REFUSED", rule=rule, condition="both-sides", **extra)


def _require_signed(ledger: Path, adopter: str, text: str, signature: str, namespace: str, number: int) -> None:
    if not signed(ledger, adopter, text, signature, namespace):
        raise Unreadable(outcome="LEDGER-UNREADABLE", condition="signature-unverified", **{"log-line": number})


def _replay_ledger(ledger: Path, log) -> tuple[Graph, dict[str, object], dict[str, str]]:
    graph = Graph({}, {}, {}, {})
    engines: dict[str, object] = {
        "physics_shift": F.FrameEngine(),
        "agent_gauge": A.AgentFrameEngine(),
        "expr_shift": EX.ExprEngine(),
        "dist_shift": PR.DistEngine(),
    }
    frame_tables: dict[str, str] = {}
    if any(e["kind"] in SIGNED_KINDS or e["kind"] == "adoption" for _, e in log):
        _adopters(ledger)
    for idx, (number, e) in enumerate(log):
        kind = e["kind"]
        if kind == "adoption":
            if not _formed(e["measure"]):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            _require_signed(ledger, e["adopter"], e["measure"], e["signature"], NAMESPACE, number)
        elif kind == "foundation-adoption":
            try:
                f = parse_foundation(e["foundation"].encode())
            except (Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            _require_signed(ledger, e["adopter"], f.text, e["signature"], FOUNDATION_NAMESPACE, number)
            if not (f.text == e["foundation"] and all(p in graph.parents for p in f.parents)):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            graph.parents.setdefault(ident(f.text), f.parents)
        elif kind == "tag":
            try:
                t = parse_tag(e["tag"].encode())
            except (Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            _require_signed(ledger, e["adopter"], t.text, e["signature"], FOUNDATION_NAMESPACE, number)
            if not (t.text == e["tag"] and t.foundation in graph.parents):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            if t.foundation not in graph.tags.setdefault(t.table, []):
                graph.tags[t.table].append(t.foundation)
        elif kind == "undermine":
            try:
                u, w = parse_undermine(e["undermine"].encode()), form(e["witness"].encode())
            except (Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            _require_signed(ledger, e["adopter"], u.text, e["signature"], UNDERMINE_NAMESPACE, number)
            sides = [u.foundation in graph.under((table,)) for table in w.tables]
            if not (u.text == e["undermine"] and ident(w.text) == u.witness and w.question == "share-agrees"
                    and u.foundation in graph.parents and sides.count(True) == 1
                    and _adopted(ledger, log[:idx], w.text)):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            t1_bytes = _require_blob(ledger, w.tables[0], number)
            t2_bytes = _require_blob(ledger, w.tables[1], number)
            try:
                asked = _ask_bytes(w, [t1_bytes, t2_bytes])
                vkind, _ = _score_measure(w, asked)
            except Refusal:
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            if vkind != "DOES-NOT-HOLD":
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            graph.undermined.setdefault(u.foundation, number)
        elif kind == "transform-undermine":
            try:
                p = parse_transform_proof(e["proof"].encode())
            except (Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            _require_signed(ledger, e["adopter"], p.text, e["signature"], TRANSFORM_NAMESPACE, number)
            if not (p.text == e["proof"]
                    and _sides_ok(graph, p.source_foundation, p.target_foundation, p.source_table, p.target_table)):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            src_bytes = _require_blob(ledger, p.source_table, number)
            tgt_bytes = _require_blob(ledger, p.target_table, number)
            try:
                _run_frames_proof(p, src_bytes, tgt_bytes, ident(p.text))
            except (Refusal, F.Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            graph.demoted.setdefault(_demoted_key(p.source_foundation, p.probe, p.alpha), number)
        elif kind == "shift-adoption":
            try:
                edge = parse_shift_edge(e["shift"].encode())
            except (Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            _require_signed(ledger, e["adopter"], edge.text, e["signature"], SHIFT_NAMESPACE, number)
            if not (edge.text == e["shift"]
                    and _sides_ok(graph, edge.source_foundation, edge.target_foundation, edge.source_table, edge.target_table)):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
            src_bytes = _require_blob(ledger, edge.source_table, number)
            tgt_bytes = _require_blob(ledger, edge.target_table, number)
            try:
                _add_shift_edge_to_engines(edge, src_bytes, tgt_bytes, engines, frame_tables, f"S{number}")
            except (Refusal, F.Refusal, UnicodeError):
                raise Unreadable(outcome="LEDGER-UNREADABLE", condition="replay-failed", **{"log-line": number})
    return graph, engines, frame_tables


def _graph(ledger: Path, log) -> Graph:
    return _replay_ledger(ledger, log)[0]


@_guard
@_ledger_mutating
def adopt_foundation(ledger: Path, raw: bytes, adopter: str, signature: str) -> str:
    f = parse_foundation(raw)
    fid = ident(f.text)
    graph = _graph(ledger, _records(ledger))
    for at, parent in enumerate(f.parents, 3):
        if parent not in graph.parents:
            raise Refusal(outcome="REFUSED", rule="F9", condition="parent-not-adopted", foundation=fid, line=at)
    _adopters(ledger)
    if not signed(ledger, adopter, f.text, signature, FOUNDATION_NAMESPACE):
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-verified", foundation=fid)
    line = record(ledger, kind="foundation-adoption", foundation=f.text, adopter=adopter, signature=signature)
    return state(outcome="ADOPTED", foundation=fid, **{"adoption-line": line})


@_guard
@_ledger_mutating
def tag(ledger: Path, raw: bytes, adopter: str, signature: str) -> str:
    t = parse_tag(raw)
    if t.foundation not in _graph(ledger, _records(ledger)).parents:
        raise Refusal(outcome="REFUSED", rule="F9", condition="foundation-not-adopted", foundation=t.foundation,
                      line=4)
    _adopters(ledger)
    if not signed(ledger, adopter, t.text, signature, FOUNDATION_NAMESPACE):
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-verified", tag=ident(t.text))
    line = record(ledger, kind="tag", tag=t.text, adopter=adopter, signature=signature)
    return state(outcome="ADOPTED", foundation=t.foundation, tag=ident(t.text), **{"adoption-line": line})


@_guard
@_ledger_mutating
def undermine(ledger: Path, raw: bytes, adopter: str, signature: str, witness: bytes, *tables: Path) -> str:
    u = parse_undermine(raw)
    w = form(witness)
    if ident(w.text) != u.witness:
        raise Refusal(outcome="REFUSED", rule="F10", condition="other-witness", foundation=u.foundation)
    if w.question != "share-agrees":
        raise Refusal(outcome="REFUSED", rule="F10", condition="not-a-comparison", measure=u.witness)
    graph = _graph(ledger, _records(ledger))
    if u.foundation not in graph.parents:
        raise Refusal(outcome="REFUSED", rule="F9", condition="foundation-not-adopted", foundation=u.foundation)
    result, tokens, _, _, held = _verdict_with_bytes(ledger, w, tables)
    if result is None:
        raise Refusal(outcome="REFUSED", rule="F10", condition="witness-not-presented", measure=u.witness, **tokens)
    kind, numbers = result
    if kind != "DOES-NOT-HOLD":
        raise Refusal(outcome="REFUSED", rule="F10", condition="witness-holds", measure=u.witness, **numbers)
    sides = [u.foundation in graph.under((table,)) for table in w.tables]
    if sides.count(True) != 1:
        raise Refusal(outcome="REFUSED", rule="F10", condition="both-sides" if all(sides) else "not-a-side",
                      foundation=u.foundation, measure=u.witness)
    _adopters(ledger)
    if not signed(ledger, adopter, u.text, signature, UNDERMINE_NAMESPACE):
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-verified", foundation=u.foundation)
    try:
        with _ledger_lock(ledger):
            _store_blob(ledger, w.tables[0], held[0])
            _store_blob(ledger, w.tables[1], held[1])
            line = _record_unlocked(ledger, kind="undermine", undermine=u.text, witness=w.text,
                                    adopter=adopter, signature=signature)
    except Stop:
        raise
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    return state(outcome="UNDERMINED", foundation=u.foundation, side=sides.index(True) + 1, measure=u.witness,
                 **numbers, **{"undermine-line": line})


@_guard
@_ledger_mutating
def undermine_transform(
    ledger: Path, raw_proof: bytes, adopter: str, signature: str, src_path: Path, tgt_path: Path
) -> str:
    """Demote the specific probe/claim on source-foundation to VALID-LOCAL-ONLY after a live FRAME-ARTIFACT proof."""
    p = parse_transform_proof(raw_proof)
    pid = ident(p.text)
    graph = _graph(ledger, _records(ledger))
    _require_sides(graph, p.source_foundation, p.target_foundation, p.source_table, p.target_table,
                   "F11", foundation=p.source_foundation, proof=pid)
    try:
        src_bytes, tgt_bytes = _present_pair((p.source_table, p.target_table), (src_path, tgt_path), pid)
    except NotPresented as absent:
        tokens = {k: absent.slots[k] for k in absent.slots if k.startswith("file-")}
        raise Refusal(outcome="REFUSED", rule="F11", condition="proof-not-presented", proof=pid, **tokens)
    _run_frames_proof(p, src_bytes, tgt_bytes, pid)
    _adopters(ledger)
    if not signed(ledger, adopter, p.text, signature, TRANSFORM_NAMESPACE):
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-verified",
                      foundation=p.source_foundation, proof=pid)
    try:
        with _ledger_lock(ledger):
            _store_blob(ledger, p.source_table, src_bytes)
            _store_blob(ledger, p.target_table, tgt_bytes)
            line = _record_unlocked(ledger, kind="transform-undermine", proof=p.text,
                                    adopter=adopter, signature=signature)
    except Stop:
        raise
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    return state(outcome="VALID-LOCAL-ONLY", foundation=p.source_foundation, proof=pid,
                 **{"undermine-line": line})


@_guard
def impact(ledger: Path, fid: str) -> str:
    if not HASH.fullmatch(fid):
        raise NotRun(outcome="NOT-RUN", condition="bad-hash")
    log = _records(ledger)
    graph = _graph(ledger, log)
    if fid not in graph.parents:
        raise Refusal(outcome="REFUSED", rule="F9", condition="foundation-not-adopted", foundation=fid)
    above = [f for f in graph.parents if f != fid and fid in graph.above({f})]
    measures = []
    for _, e in log:
        if e["kind"] == "adoption" and ident(e["measure"]) not in measures and _formed(e["measure"]):
            m = form(e["measure"].encode())
            if fid in graph.under(m.tables) and signed(ledger, e["adopter"], m.text, e["signature"]):
                measures.append(ident(m.text))
    fallen = graph.is_undermined(fid)
    lines = [state(outcome="IMPACT", foundation=fid, undermined="yes" if fallen else "no",
                   foundations=len(above), measures=len(measures))]
    lines += [state(outcome="DEPENDS", foundation=f) for f in above]
    lines += [state(outcome="DEPENDS", measure=m) for m in measures]
    return "\n".join(lines)


def _add_shift_edge_to_engines(
    edge: ShiftEdge, src_bytes: bytes, tgt_bytes: bytes,
    engines: dict[str, object], frame_tables: dict[str, str], edge_id: str,
) -> None:
    for fid, thash in ((edge.source_foundation, edge.source_table), (edge.target_foundation, edge.target_table)):
        if fid in frame_tables and frame_tables[fid] != thash:
            raise F.Refusal("REFUSED_READING_MISMATCH", f"foundation {fid} already bound to another table")
    if edge.morphism_kind == "physics_shift":
        eng = engines["physics_shift"]
        _seed_pair(eng, *_parse_vector_tsv(src_bytes, edge.source_foundation, edge.frame_kind, edge.epsilon),
                   *_parse_vector_tsv(tgt_bytes, edge.target_foundation, edge.frame_kind, edge.epsilon_target))
        eng.register_shift(F.InvertibleShift(edge_id, edge.source_foundation, edge.target_foundation, edge.forward_op, edge.inverse_op))  # type: ignore[attr-defined]
    elif edge.morphism_kind == "agent_gauge":
        eng = engines["agent_gauge"]
        _seed_pair(eng, *_parse_agent_tsv(src_bytes, edge.source_foundation, "internal_policy", edge.epsilon),
                   *_parse_agent_tsv(tgt_bytes, edge.target_foundation, "internal_policy", edge.epsilon_target))
        eng.register_shift(A.AgentShift(edge_id, edge.source_foundation, edge.target_foundation, edge.forward_op, edge.inverse_op))  # type: ignore[attr-defined]
    elif edge.morphism_kind == "expr_shift":
        eng = engines["expr_shift"]
        _seed_pair(eng, *_parse_expr_tsv(src_bytes, edge.source_foundation, edge.epsilon),
                   *_parse_expr_tsv(tgt_bytes, edge.target_foundation, edge.epsilon_target))
        eng.register_shift(EX.ExprShift(edge_id, edge.source_foundation, edge.target_foundation, edge.forward_op, edge.inverse_op))  # type: ignore[attr-defined]
    elif edge.morphism_kind == "dist_shift":
        eng = engines["dist_shift"]
        _seed_pair(eng, *_parse_dist_tsv(src_bytes, edge.source_foundation, "samples", edge.epsilon, edge.alpha),
                   *_parse_dist_tsv(tgt_bytes, edge.target_foundation, "samples", edge.epsilon_target, edge.alpha))
        eng.register_shift(PR.DistShift(edge_id, edge.source_foundation, edge.target_foundation, edge.forward_op, edge.inverse_op))  # type: ignore[attr-defined]
    else:
        raise F.Refusal("REFUSED_UNSUPPORTED_OP", f"unsupported shift morphism: {edge.morphism_kind}")
    frame_tables[edge.source_foundation] = edge.source_table
    frame_tables[edge.target_foundation] = edge.target_table


@_guard
@_ledger_mutating
def adopt_shift(
    ledger: Path, raw_shift: bytes, adopter: str, signature: str, src_path: Path, tgt_path: Path
) -> str:
    """Adopt a bidirectional shift edge into the ledger after live N-cycle holonomy verification (Rule F12)."""
    edge = parse_shift_edge(raw_shift)
    sid = ident(edge.text)
    log = _records(ledger)
    graph, engines, frame_tables = _replay_ledger(ledger, log)
    _require_sides(graph, edge.source_foundation, edge.target_foundation, edge.source_table, edge.target_table,
                   "F12", shift=sid)
    try:
        src_bytes, tgt_bytes = _present_pair((edge.source_table, edge.target_table), (src_path, tgt_path), sid)
    except NotPresented as absent:
        tokens = {k: absent.slots[k] for k in absent.slots if k.startswith("file-")}
        raise Refusal(outcome="REFUSED", rule="F12", condition="proof-not-presented", shift=sid, **tokens)
    try:
        _add_shift_edge_to_engines(edge, src_bytes, tgt_bytes, engines, frame_tables, f"cand_{sid[:8]}")
    except F.Refusal as err:
        cond = {
            "REFUSED_CYCLE_BROKEN": "cycle-broken",
            "REFUSED_DUPLICATE_TRANSFORM": "duplicate-shift",
            "REFUSED_READING_MISMATCH": "reading-mismatch",
        }.get(err.code, "transform-refused")
        raise Refusal(outcome="REFUSED", rule="F12", condition=cond, shift=sid)
    _adopters(ledger)
    if not signed(ledger, adopter, edge.text, signature, SHIFT_NAMESPACE):
        raise Refusal(outcome="REFUSED", rule="F5", condition="not-verified", shift=sid)
    try:
        with _ledger_lock(ledger):
            _store_blob(ledger, edge.source_table, src_bytes)
            _store_blob(ledger, edge.target_table, tgt_bytes)
            line = _record_unlocked(ledger, kind="shift-adoption", shift=edge.text,
                                    adopter=adopter, signature=signature)
    except Stop:
        raise
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="log-not-written")
    return state(outcome="ADOPTED", shift=sid, **{"adoption-line": line})


def _prune_undermined_shifts(graph: Graph, engines: dict[str, object]) -> None:
    if not graph.undermined:
        return
    dead = {fid for fid in graph.parents if graph.is_undermined(fid)}
    for eng in engines.values():
        shifts = eng._shifts  # type: ignore[attr-defined]
        for key in [k for k in shifts if k[0] in dead or k[1] in dead]:
            del shifts[key]


@_guard
def check_probe(ledger: Path, raw_query: bytes) -> str:
    """Permissionless multi-hop probe evaluation across the ledger's live verified shift graph (Rule F12)."""
    q = parse_probe_query(raw_query)
    log = _records(ledger)
    graph, engines, _ = _replay_ledger(ledger, log)
    if q.foundation not in graph.parents:
        raise Refusal(outcome="REFUSED", rule="F9", condition="foundation-not-adopted", foundation=q.foundation)
    if graph.is_undermined(q.foundation):
        return state(outcome="UNDERMINED", foundation=q.foundation)
    _prune_undermined_shifts(graph, engines)

    alpha_key = q.alpha
    if (
        isinstance(q.probe, (PR.StatisticallyBeats, PR.PairedStatisticallyBeats))
        and not q.alpha_specified
    ):
        dist_eng = engines.get("dist_shift")
        reading = None if dist_eng is None else dist_eng._readings.get(q.foundation)  # type: ignore[attr-defined]
        if reading is not None:
            alpha_key = reading.frame.alpha
    if _demoted_key(q.foundation, q.probe, alpha_key) in graph.demoted:
        return state(outcome="VALID-LOCAL-ONLY", foundation=q.foundation)

    engine_key = _engine_key_for_probe(q.probe)
    try:
        target_eng = engines.get(engine_key)
        if target_eng is None or q.foundation not in target_eng._readings:  # type: ignore[attr-defined]
            raise Refusal(outcome="REFUSED", rule="F12", condition="foundation-not-in-graph", foundation=q.foundation)
        if (
            q.alpha_specified
            and engine_key == "dist_shift"
            and isinstance(q.probe, (PR.StatisticallyBeats, PR.PairedStatisticallyBeats))
        ):
            _override_dist_alpha(target_eng, q.alpha)
        verdict = target_eng.evaluate_probe(q.probe, q.foundation)  # type: ignore[attr-defined]
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F12", condition="transform-refused", foundation=q.foundation)

    if verdict.kind == "UNCONTESTED":
        return state(outcome="UNCONTESTED", foundation=q.foundation)
    if verdict.kind == "INVARIANT_UNDER":
        return state(
            outcome="INVARIANT-UNDER",
            foundation=q.foundation,
            frames=len(verdict.fields["frames"]),  # type: ignore[arg-type]
            transforms=len(verdict.fields["transforms"]),  # type: ignore[arg-type]
        )
    if verdict.kind == "FRAME_ARTIFACT":
        return state(outcome="FRAME-ARTIFACT", foundation=q.foundation)
    raise Refusal(outcome="REFUSED", rule="F12", condition="transform-refused", foundation=q.foundation)


def _demoted_key(foundation: str, probe: object, alpha: float) -> tuple[object, ...]:
    if isinstance(probe, (PR.StatisticallyBeats, PR.PairedStatisticallyBeats)):
        return (foundation, repr(probe), alpha)
    return (foundation, repr(probe), None)


def _override_dist_alpha(engine: object, alpha: float) -> None:
    """Apply a probe-query alpha to every live distribution reading and frame."""
    readings = engine._readings  # type: ignore[attr-defined]
    frames = engine._frames  # type: ignore[attr-defined]
    for name, reading in list(readings.items()):
        fr = reading.frame
        new_fr = PR.DistFrame(fr.name, fr.kind, fr.entities, fr.unit, epsilon=fr.epsilon, alpha=alpha)
        frames[name] = new_fr
        readings[name] = PR.DistReading(new_fr, {ent: reading.samples(ent) for ent in fr.entities})


def _engine_key_for_probe(probe: object) -> str:
    if isinstance(probe, (F.HasRetrograde, F.BodyAtRest, F.PairwiseDistance, F.TriangleAngle,
                          F.SpatialDistance, F.SpacetimeInterval)):
        return "physics_shift"
    if isinstance(probe, (A.HasOpenFuture, A.DedicatedSlotTracksSignal, A.CausalInternalSensitivity,
                          A.EffectiveInternalStates)):
        return "agent_gauge"
    if isinstance(probe, EX.ExprProbe):
        return "expr_shift"
    if isinstance(probe, (PR.MeanBeats, PR.MedianBeats, PR.TailQuantileExceeds, PR.StatisticallyBeats,
                          PR.PairedStatisticallyBeats)):
        return "dist_shift"
    return ""


def _read_pinned(path: Path, expected_h: str, slot: str, pid: str) -> bytes:
    try:
        data = path.read_bytes()
    except OSError:
        raise Refusal(outcome="REFUSED", rule="F12", condition="proof-not-presented", proof=pid, **{slot: "unreadable"})
    if hashlib.sha256(data).hexdigest() != expected_h:
        raise Refusal(outcome="REFUSED", rule="F12", condition="proof-not-presented", proof=pid, **{slot: "other-bytes"})
    return data


@_guard
def compare_models(raw_spec: bytes, obs_path: Path, *cand_paths: Path) -> str:
    """Permissionless multi-model LossyProjection comparison; refuses Occam's razor ties below epsilon (Rule F12)."""
    mc = parse_model_comparison(raw_spec)
    pid = ident(mc.text)
    if len(cand_paths) != len(mc.candidate_tables):
        raise WrongFiles(outcome="NOT-RUN", condition="file-count",
                         given=len(cand_paths), named=len(mc.candidate_tables), proof=pid)
    obs_bytes = _read_pinned(obs_path, mc.observed_table, "file-1", pid)
    cand_bytes_list = [_read_pinned(p, h, "file-2", pid) for h, p in zip(mc.candidate_tables, cand_paths)]

    try:
        if mc.proj_kind == "sky-angles":
            op = mc.proj_op
            assert isinstance(op, F.SkyAnglesOp)
            eng: object = F.FrameEngine()
            f_obs, r_obs = _parse_sky_tsv(obs_bytes, "Observed", op, mc.epsilon)
            parse_cand = lambda cb, mn: _parse_vector_tsv(cb, mn, "kinematic", 1e-9)
            make_proj = lambda idx, mn: F.LossyProjection(f"P_{idx}", mn, "Observed", op, discards=mc.discards)
        elif mc.proj_kind == "external-io":
            eng = A.AgentFrameEngine()
            f_obs, r_obs = _parse_agent_tsv(obs_bytes, "Observed", "io", mc.epsilon)
            parse_cand = lambda cb, mn: _parse_agent_tsv(cb, mn, "microstate", mc.epsilon)
            make_proj = lambda idx, mn: A.AgentProjection(f"P_{idx}", mn, "Observed", A.ExternalIOProjectionOp(), discards=mc.discards)
        elif mc.proj_kind in ("dist-mean", "dist-noise"):
            eng = PR.DistEngine()
            obs_kind = "mean_summary" if mc.proj_kind == "dist-mean" else "samples"
            f_obs, r_obs = _parse_dist_tsv(obs_bytes, "Observed", obs_kind, mc.epsilon, mc.alpha)
            parse_cand = lambda cb, mn: _parse_dist_tsv(cb, mn, "samples", mc.epsilon, mc.alpha)
            proj_op = PR.MeanSummaryOp() if mc.proj_kind == "dist-mean" else PR.SamplingNoiseProjOp()
            make_proj = lambda idx, mn: PR.DistProjection(f"P_{idx}", mn, "Observed", proj_op, discards=mc.discards)
        else:
            raise F.Refusal("REFUSED_UNSUPPORTED_OP", f"unknown projection: {mc.proj_kind}")

        eng.register_frame(f_obs)  # type: ignore[attr-defined]
        eng.add_reading(r_obs)  # type: ignore[attr-defined]
        mnames = []
        for idx, cbytes in enumerate(cand_bytes_list):
            mname = f"Model_{idx}"
            fm, rm = parse_cand(cbytes, mname)
            eng.register_frame(fm)  # type: ignore[attr-defined]
            eng.add_reading(rm)  # type: ignore[attr-defined]
            eng.register_projection(make_proj(idx, mname))  # type: ignore[attr-defined]
            mnames.append(mname)
        verdict = eng.compare_models_at("Observed", tuple(mnames))  # type: ignore[attr-defined]
    except F.Refusal:
        raise Refusal(outcome="REFUSED", rule="F12", condition="transform-refused", proof=pid)

    tested = len(mc.candidate_tables)
    if verdict.kind == "PROJECTION_FAILED":
        return state(outcome="PROJECTION-FAILED", proof=pid, passing=0, tested=tested)
    if verdict.kind == "UNCONTESTED":
        return state(outcome="UNCONTESTED", proof=pid, passing=1, tested=tested)
    if verdict.kind == "UNDERDETERMINED":
        return state(outcome="UNDERDETERMINED", proof=pid, passing=len(verdict.fields["passing_models"]), tested=tested)  # type: ignore[arg-type]
    raise Refusal(outcome="REFUSED", rule="F12", condition="transform-refused", proof=pid)


def _read(path: Path, condition: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition=condition)


def _signature(sigfile: str) -> str:
    try:
        return Path(sigfile).read_text(encoding="ascii", errors="replace")
    except OSError:
        raise NotRun(outcome="NOT-RUN", condition="signature-file-unreadable")


def _run(argv: list[str]) -> tuple[str, str | None]:
    match argv:
        case ["propose", ledger, measure, *tables] if len(tables) in (1, 2):
            return propose(Path(ledger), _read(Path(measure), "measure-file-unreadable"),
                           *map(Path, tables)), None
        case ["adopt", ledger, measure, sigfile, adopter, *tables] if len(tables) in (1, 2):
            return adopt(Path(ledger), _read(Path(measure), "measure-file-unreadable"),
                         adopter, _signature(sigfile), *map(Path, tables)), None
        case ["check", ledger, measure, *tables] if len(tables) in (1, 2):
            return _check(Path(ledger), _read(Path(measure), "measure-file-unreadable"),
                          *map(Path, tables))
        case ["adopt-foundation", ledger, found, sigfile, adopter]:
            return adopt_foundation(Path(ledger), _read(Path(found), "foundation-file-unreadable"), adopter,
                                    _signature(sigfile)), None
        case ["tag", ledger, claim, sigfile, adopter]:
            return tag(Path(ledger), _read(Path(claim), "tag-file-unreadable"), adopter,
                       _signature(sigfile)), None
        case ["undermine", ledger, knock, sigfile, adopter, witness, first, second]:
            return undermine(Path(ledger), _read(Path(knock), "undermine-file-unreadable"), adopter,
                             _signature(sigfile), _read(Path(witness), "measure-file-unreadable"),
                             Path(first), Path(second)), None
        case ["verify-proof", proof_file, src_tsv, tgt_tsv]:
            return verify_proof(_read(Path(proof_file), "proof-file-unreadable"),
                                Path(src_tsv), Path(tgt_tsv)), None
        case ["undermine-transform", ledger, proof_file, sigfile, adopter, src_tsv, tgt_tsv]:
            return undermine_transform(Path(ledger), _read(Path(proof_file), "proof-file-unreadable"),
                                       adopter, _signature(sigfile), Path(src_tsv), Path(tgt_tsv)), None
        case ["adopt-shift", ledger, shift_file, sigfile, adopter, src_tsv, tgt_tsv]:
            return adopt_shift(Path(ledger), _read(Path(shift_file), "shift-file-unreadable"),
                               adopter, _signature(sigfile), Path(src_tsv), Path(tgt_tsv)), None
        case ["check-probe", ledger, probe_file]:
            return check_probe(Path(ledger), _read(Path(probe_file), "probe-file-unreadable")), None
        case ["compare-models", spec_file, obs_tsv, *cand_tsvs] if len(cand_tsvs) >= 1:
            return compare_models(_read(Path(spec_file), "comparison-file-unreadable"),
                                  Path(obs_tsv), *map(Path, cand_tsvs)), None
        case ["impact", ledger, fid]:
            return impact(Path(ledger), fid), None
        case _:
            return state(outcome="NOT-RUN", condition="usage"), None


def main(argv: list[str]) -> int:
    try:
        undelivered = None
        try:
            statement, undelivered = _run(argv)
        except Stop as stop:
            statement = str(stop)
        except BaseException:
            statement = state(outcome="FAILED", condition="unexpected")
        try:
            sys.stdout.write(statement + "\n")
            sys.stdout.flush()
        except BaseException:
            os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
            if undelivered is None:
                return 7
            statement = undelivered
        return CODES[statement.split()[0].removeprefix("outcome=")]
    except BaseException:
        return 7


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
