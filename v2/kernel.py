#!/usr/bin/env python3
"""Shared domain-agnostic core for Reality Frames (Kernel + Sealed Verdicts + Closed Refusals).

Provides the single verified graph engine (GraphKernel) inherited by all three domains:
  - Physics (frames.py): InvertibleShift + LossyProjection
  - AI Evaluation (domain_ai_eval.py): EquivalenceSpan
  - Agent vs. Observer (domain_agent_observer.py): InvertibleShift (F_2 gauge) + LossyProjection
"""

from __future__ import annotations

import math
from types import MappingProxyType
from typing import Any

REFUSAL_CODES = (
    "REFUSED_UNFRAMED",
    "REFUSED_PASSENGER_DATA",
    "REFUSED_BAD_SCHEMA",
    "REFUSED_UNKNOWN_FRAME",
    "REFUSED_DUPLICATE_FRAME",
    "REFUSED_DUPLICATE_TRANSFORM",
    "REFUSED_LOSSY_AS_INVERTIBLE",
    "REFUSED_UNDISCLOSED_LOSS",
    "REFUSED_ROUNDTRIP_FAILED",
    "REFUSED_CYCLE_BROKEN",
    "REFUSED_READING_MISMATCH",
    "REFUSED_READING_LOCKED",
    "REFUSED_DEGENERATE_GEOMETRY",
    "REFUSED_UNSUPPORTED_OP",
    "REFUSED_FRAME_ARTIFACT_IMPORT",
    "REFUSED_FORGED_VERDICT",
    "REFUSED_NO_PROJECTION",
)

VERDICT_KINDS = (
    "UNCONTESTED",
    "UNDERDETERMINED",
    "PROJECTION_FAILED",
    "FRAME_ARTIFACT",
    "INVARIANT_UNDER",
)

_ENGINE_SEAL = object()


class Refusal(Exception):
    """Closed refusal raised whenever a rule of the game is violated."""

    def __init__(self, code: str, detail: str = ""):
        if code not in REFUSAL_CODES:
            raise ValueError(f"Invalid refusal code: {code}")
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


def _is_num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _check_token(name: str, label: str) -> None:
    if not isinstance(name, str) or not name or any(ord(c) < 33 or ord(c) > 126 for c in name):
        raise Refusal("REFUSED_BAD_SCHEMA", f"{label} must be printable ASCII without spaces")


def _freeze(val: object) -> object:
    if isinstance(val, dict):
        return tuple((str(k), _freeze(v)) for k, v in sorted(val.items()))
    if isinstance(val, (list, tuple)):
        return tuple(_freeze(x) for x in val)
    return val


class Verdict:
    """Engine-sealed, deeply immutable verdict. Direct user construction is refused."""

    __slots__ = ("_kind", "_fields")

    def __init__(self, kind: str, fields: dict[str, object], *, _seal: object = None) -> None:
        if _seal is not _ENGINE_SEAL:
            raise Refusal("REFUSED_FORGED_VERDICT", "Verdicts are engine-computed only; users cannot stamp them")
        if kind not in VERDICT_KINDS:
            raise ValueError(f"Unknown verdict kind: {kind}")
        object.__setattr__(self, "_kind", kind)
        object.__setattr__(self, "_fields", MappingProxyType({str(k): _freeze(v) for k, v in fields.items()}))

    def __setattr__(self, name: str, value: object) -> None:
        raise Refusal("REFUSED_FORGED_VERDICT", "Verdict is read-only")

    @property
    def kind(self) -> str:
        return self._kind

    @property
    def fields(self) -> dict[str, object]:
        return dict(self._fields)

    def __repr__(self) -> str:
        inner = ", ".join(f"{k}={v!r}" for k, v in self._fields.items())
        return f"Verdict({self._kind}, {inner})"


class GraphKernel:
    """Domain-agnostic Frame-Transform-Invariant graph engine.

    Subclasses supply domain types (`_FRAME_TYPE`, `_READING_TYPE`, `_SHIFT_TYPE`, `_PROJ_TYPE`,
    `_SPAN_TYPE`) and 5 pure hooks (`_apply_shift`, `_apply_proj`, `_eval_probe`, `_diff`,
    `_probe_equal`), plus optional validation overrides.
    """

    _FRAME_TYPE: type = object
    _READING_TYPE: type = object
    _SHIFT_TYPE: type | None = None
    _PROJ_TYPE: type | None = None
    _SPAN_TYPE: type | None = None

    def __init__(self) -> None:
        self._frames: dict[str, Any] = {}
        self._readings: dict[str, Any] = {}
        self._shifts: dict[tuple[str, str], Any] = {}
        self._projections: dict[tuple[str, str], Any] = {}
        self._spans: dict[tuple[str, str], Any] = {}

    # --- Domain hooks (overridden cleanly by each domain subclass) ---
    def _validate_shift(self, shift: Any, f_src: Any, f_tgt: Any) -> None:
        pass

    def _validate_projection(self, proj: Any) -> None:
        pass

    def _validate_span(self, span: Any, fa: Any, fb: Any) -> None:
        pass

    def _reverse_shift(self, shift: Any) -> Any:
        return type(shift)(f"{shift.name}^-1", shift.target, shift.source, shift.inverse, shift.forward)

    def _reverse_span(self, span: Any) -> Any:
        raise NotImplementedError

    def _apply_shift(self, op: Any, reading: Any, target_frame: Any) -> Any:
        raise Refusal("REFUSED_UNSUPPORTED_OP", "shifts not supported in this domain")

    def _apply_proj(self, op: Any, reading: Any, target_frame: Any) -> Any:
        raise Refusal("REFUSED_UNSUPPORTED_OP", "projections not supported in this domain")

    def _eval_probe(self, probe: Any, reading: Any) -> object:
        raise NotImplementedError

    def _diff(self, a: Any, b: Any) -> float:
        raise NotImplementedError

    def _probe_equal(self, v1: object, v2: object, eps: float) -> bool:
        return v1 == v2

    # --- Core Frame / Reading registration ---
    def register_frame(self, frame: Any) -> None:
        if not isinstance(frame, self._FRAME_TYPE):
            raise Refusal("REFUSED_UNFRAMED", f"expected {self._FRAME_TYPE.__name__}")
        if frame.name in self._frames:
            raise Refusal("REFUSED_DUPLICATE_FRAME", f"frame '{frame.name}' already registered")
        self._frames[frame.name] = frame

    def add_reading(self, reading: Any) -> None:
        if not isinstance(reading, self._READING_TYPE):
            raise Refusal("REFUSED_UNFRAMED", f"expected {self._READING_TYPE.__name__}")
        fname = reading.frame.name
        if fname not in self._frames or self._frames[fname] != reading.frame:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"frame '{fname}' is not registered")
        if fname in self._readings:
            raise Refusal("REFUSED_READING_LOCKED",
                          f"reading for frame '{fname}' is already locked; register a new frame for new state")
        self._readings[fname] = reading

    # --- Morphism 1: InvertibleShift (with bidirectional round-trip + global N-cycle holonomy) ---
    def register_shift(self, shift: Any) -> None:
        if self._SHIFT_TYPE is None or not isinstance(shift, self._SHIFT_TYPE):
            raise Refusal("REFUSED_BAD_SCHEMA", "expected valid Shift")
        _check_token(shift.name, "shift name")
        self._validate_shift_pre(shift)
        if shift.source not in self._frames or shift.target not in self._frames:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"unknown frame in shift '{shift.name}'")
        if shift.source == shift.target:
            raise Refusal("REFUSED_BAD_SCHEMA", f"shift '{shift.name}' cannot map a frame to itself")
        if (shift.source, shift.target) in self._shifts:
            raise Refusal("REFUSED_DUPLICATE_TRANSFORM",
                          f"shift between '{shift.source}' and '{shift.target}' already registered")
        if shift.source not in self._readings:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"source frame '{shift.source}' needs a reading to verify shift")

        f_src, f_tgt = self._frames[shift.source], self._frames[shift.target]
        self._validate_shift(shift, f_src, f_tgt)
        x = self._readings[shift.source]

        strict_eps = min(f_src.epsilon, f_tgt.epsilon)
        y = self._apply_shift(shift.forward, x, f_tgt)
        x_back = self._apply_shift(shift.inverse, y, f_src)
        rt_fwd = self._diff(x, x_back)
        if not (rt_fwd <= strict_eps):
            raise Refusal("REFUSED_ROUNDTRIP_FAILED",
                          f"shift '{shift.name}' failed forward round-trip: max_err={rt_fwd:.3e} > eps={strict_eps:.3e}")
        y_back = self._apply_shift(shift.forward, x_back, f_tgt)
        rt_rev = self._diff(y, y_back)
        if not (rt_rev <= strict_eps):
            raise Refusal("REFUSED_ROUNDTRIP_FAILED",
                          f"shift '{shift.name}' failed reverse round-trip: max_err={rt_rev:.3e} > eps={strict_eps:.3e}")

        if shift.target in self._readings:
            tgt_err = self._diff(y, self._readings[shift.target])
            if not (tgt_err <= f_tgt.epsilon):
                raise Refusal("REFUSED_READING_MISMATCH",
                              f"shift '{shift.name}' disagrees with reading in '{shift.target}': "
                              f"max_err={tgt_err:.3e} > eps={f_tgt.epsilon:.3e}")

        rev = self._reverse_shift(shift)
        candidate_edges = dict(self._shifts)
        candidate_edges[(shift.source, shift.target)] = shift
        candidate_edges[(shift.target, shift.source)] = rev

        # Global connected-component BFS N-cycle path-consistency check (all N >= 3)
        seen: dict[str, Any] = {shift.source: x}
        queue: list[str] = [shift.source]
        while queue:
            u = queue.pop(0)
            ru = seen[u]
            for (a, b), edge in candidate_edges.items():
                if a != u:
                    continue
                fb = self._frames[b]
                rb = self._apply_shift(edge.forward, ru, fb)
                if b in seen:
                    cyc_err = self._diff(rb, seen[b])
                    if not (cyc_err <= fb.epsilon):
                        raise Refusal("REFUSED_CYCLE_BROKEN",
                                      f"path inconsistency closing '{shift.name}' at '{b}': "
                                      f"max_err={cyc_err:.3e} > eps={fb.epsilon:.3e}")
                else:
                    if b in self._readings:
                        stored_err = self._diff(rb, self._readings[b])
                        if not (stored_err <= fb.epsilon):
                            raise Refusal("REFUSED_READING_MISMATCH",
                                          f"path via '{shift.name}' disagrees with stored reading in '{b}'")
                    seen[b] = rb
                    queue.append(b)

        self._assert_component_stored_consistency(candidate_edges, shift.source)

        self._shifts[(shift.source, shift.target)] = shift
        self._shifts[(shift.target, shift.source)] = rev
        if shift.target not in self._readings:
            self._readings[shift.target] = y

    def _component_frames(self, edges: dict[tuple[str, str], Any], start: str) -> set[str]:
        found: set[str] = set()
        todo = [start]
        while todo:
            u = todo.pop()
            if u in found:
                continue
            found.add(u)
            for (a, b) in edges:
                if a == u and b not in found:
                    todo.append(b)
        return found

    def _assert_component_stored_consistency(self, edges: dict[tuple[str, str], Any], start: str) -> None:
        """Reject sibling drift: every stored reading in the component must agree within epsilon
        after transporting every other stored reading along verified shift edges."""
        component = self._component_frames(edges, start)
        stored = [name for name in component if name in self._readings]
        for src in stored:
            seen: dict[str, Any] = {src: self._readings[src]}
            queue: list[str] = [src]
            while queue:
                u = queue.pop(0)
                ru = seen[u]
                for (a, b), edge in edges.items():
                    if a != u:
                        continue
                    fb = self._frames[b]
                    rb = self._apply_shift(edge.forward, ru, fb)
                    if b in seen:
                        cyc_err = self._diff(rb, seen[b])
                        if not (cyc_err <= fb.epsilon):
                            raise Refusal(
                                "REFUSED_CYCLE_BROKEN",
                                f"stored-reading path inconsistency at '{b}': "
                                f"max_err={cyc_err:.3e} > eps={fb.epsilon:.3e}",
                            )
                    else:
                        if b in self._readings:
                            stored_err = self._diff(rb, self._readings[b])
                            if not (stored_err <= fb.epsilon):
                                raise Refusal(
                                    "REFUSED_READING_MISMATCH",
                                    f"stored reading in '{src}' disagrees with stored reading in '{b}': "
                                    f"max_err={stored_err:.3e} > eps={fb.epsilon:.3e}",
                                )
                        # Keep the transported value so sibling drift accumulates across hops.
                        seen[b] = rb
                        queue.append(b)

    def _validate_shift_pre(self, shift: Any) -> None:
        pass

    # --- Morphism 2: LossyProjection + compare_models_at ---
    def register_projection(self, proj: Any) -> None:
        if self._PROJ_TYPE is None or not isinstance(proj, self._PROJ_TYPE):
            raise Refusal("REFUSED_BAD_SCHEMA", "expected valid Projection")
        _check_token(proj.name, "projection name")
        if proj.source not in self._frames or proj.target not in self._frames:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"unknown frame in projection '{proj.name}'")
        if (proj.source, proj.target) in self._projections:
            raise Refusal("REFUSED_DUPLICATE_TRANSFORM",
                          f"projection for {proj.source} -> {proj.target} already registered")
        if not proj.discards:
            raise Refusal("REFUSED_UNDISCLOSED_LOSS", f"projection '{proj.name}' must declare what it discards")
        self._validate_projection(proj)
        self._projections[(proj.source, proj.target)] = proj

    def compare_models_at(self, observed_frame: str, candidate_models: tuple[str, ...]) -> Verdict:
        if observed_frame not in self._readings:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"no reading in observed frame '{observed_frame}'")
        if not isinstance(candidate_models, (tuple, list)) or not candidate_models:
            raise Refusal("REFUSED_BAD_SCHEMA", "candidate_models must be a non-empty sequence of unique frame names")
        if len(set(candidate_models)) != len(candidate_models):
            raise Refusal("REFUSED_BAD_SCHEMA", "candidate_models must not contain duplicates")
        obs = self._readings[observed_frame]
        eps = obs.frame.epsilon
        passing, residuals = [], {}
        for model in candidate_models:
            if (model, observed_frame) not in self._projections:
                raise Refusal("REFUSED_NO_PROJECTION", f"no LossyProjection registered for {model} -> {observed_frame}")
            if model not in self._readings:
                raise Refusal("REFUSED_UNKNOWN_FRAME", f"no reading in candidate model frame '{model}'")
            proj = self._projections[(model, observed_frame)]
            err = self._diff(self._apply_proj(proj.op, self._readings[model], obs.frame), obs)
            residuals[model] = round(err, 6)
            if err <= eps:
                passing.append(model)
        if not passing:
            return Verdict("PROJECTION_FAILED", {"at_frame": observed_frame, "epsilon": eps, "residuals": residuals}, _seal=_ENGINE_SEAL)
        if len(passing) >= 2:
            return Verdict("UNDERDETERMINED", {
                "at_frame": observed_frame, "passing_models": tuple(passing), "epsilon": eps, "residuals": residuals,
            }, _seal=_ENGINE_SEAL)
        return Verdict("UNCONTESTED", {
            "at_frame": observed_frame, "sole_passing_model": passing[0], "epsilon": eps, "residuals": residuals,
        }, _seal=_ENGINE_SEAL)

    # --- Morphism 3: EquivalenceSpan ---
    def register_span(self, span: Any) -> None:
        if self._SPAN_TYPE is None or not isinstance(span, self._SPAN_TYPE):
            raise Refusal("REFUSED_BAD_SCHEMA", "expected valid EquivalenceSpan")
        _check_token(span.name, "span name")
        if span.frame_a not in self._frames or span.frame_b not in self._frames:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"unknown frame in span '{span.name}'")
        if span.frame_a == span.frame_b:
            raise Refusal("REFUSED_BAD_SCHEMA", "span cannot link a frame to itself")
        if (span.frame_a, span.frame_b) in self._spans:
            raise Refusal("REFUSED_DUPLICATE_TRANSFORM", f"span between {span.frame_a} and {span.frame_b} already registered")
        if not span.discards_a or not span.discards_b:
            raise Refusal("REFUSED_UNDISCLOSED_LOSS", "both lenses in an EquivalenceSpan must declare what they discard")
        if span.frame_a not in self._readings or span.frame_b not in self._readings:
            raise Refusal("REFUSED_UNKNOWN_FRAME", "both frames must have readings before registering span")
        self._validate_span(span, self._frames[span.frame_a], self._frames[span.frame_b])
        self._spans[(span.frame_a, span.frame_b)] = span
        self._spans[(span.frame_b, span.frame_a)] = self._reverse_span(span)

    # --- Probe evaluation & FrameArtifact import guard ---
    def _reading_for_eval(self, frame_name: str, transported: Any) -> Any:
        """Prefer the registered reading after empirically checking it against the transported reading."""
        if frame_name not in self._readings:
            return transported
        stored = self._readings[frame_name]
        err = self._diff(transported, stored)
        eps = self._frames[frame_name].epsilon
        if not (err <= eps):
            raise Refusal(
                "REFUSED_READING_MISMATCH",
                f"transported reading disagrees with registered reading in '{frame_name}': "
                f"max_err={err:.3e} > eps={eps:.3e}",
            )
        return stored

    def evaluate_probe(self, probe: Any, start_frame: str) -> Verdict:
        if start_frame not in self._readings:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"no reading in frame '{start_frame}'")
        base_r = self._readings[start_frame]
        base_val = self._eval_probe(probe, base_r)

        visited: dict[str, Any] = {start_frame: base_r}
        queue: list[str] = [start_frame]
        tested: list[str] = []
        seen_edges: set[tuple[str, str, str]] = set()

        def _note_edge(kind: str, a: str, b: str, name: str) -> None:
            key = (kind, a, b) if a <= b else (kind, b, a)
            if key not in seen_edges:
                seen_edges.add(key)
                tested.append(name)

        def _artifact(broken_by: str, target: str, other_val: object) -> Verdict:
            return Verdict("FRAME_ARTIFACT", {
                "valid_in": start_frame, "broken_by": broken_by, "target_frame": target,
                "value_in_frame": base_val, "value_after_transform": other_val,
            }, _seal=_ENGINE_SEAL)

        while queue:
            cur = queue.pop(0)
            cur_r = visited[cur]
            for (src, tgt), shift in self._shifts.items():
                if src != cur:
                    continue
                transported = self._apply_shift(shift.forward, cur_r, self._frames[tgt])
                nxt_r = self._reading_for_eval(tgt, transported)
                nxt_val = self._eval_probe(probe, nxt_r)
                if tgt in self._readings:
                    transported_val = self._eval_probe(probe, transported)
                    tol_reg = self._frames[tgt].epsilon
                    if not self._probe_equal(transported_val, nxt_val, tol_reg):
                        raise Refusal(
                            "REFUSED_READING_MISMATCH",
                            f"probe disagrees between transported and registered readings in '{tgt}'",
                        )
                tol = max(base_r.frame.epsilon, self._frames[tgt].epsilon)
                _note_edge("shift", src, tgt, shift.name)
                if not self._probe_equal(base_val, nxt_val, tol):
                    return _artifact(shift.name, tgt, nxt_val)
                if tgt not in visited:
                    visited[tgt] = nxt_r
                    queue.append(tgt)

            for (src, tgt), span in self._spans.items():
                if src != cur:
                    continue
                nxt_r = self._readings[tgt]
                nxt_val = self._eval_probe(probe, nxt_r)
                tol = max(base_r.frame.epsilon, self._frames[tgt].epsilon)
                _note_edge("span", src, tgt, span.name)
                if not self._probe_equal(base_val, nxt_val, tol):
                    return _artifact(span.name, tgt, nxt_val)
                if tgt not in visited:
                    visited[tgt] = nxt_r
                    queue.append(tgt)

        if self._PROJ_TYPE is not None:
            for (src, tgt), proj in self._projections.items():
                pair: tuple[str, str, Any] | None = None
                if src == start_frame and tgt in self._readings:
                    try:
                        pr = self._apply_proj(proj.op, base_r, self._frames[tgt])
                        if self._diff(pr, self._readings[tgt]) <= self._frames[tgt].epsilon:
                            pair = (proj.name, tgt, self._readings[tgt])
                        else:
                            raise Refusal(
                                "REFUSED_READING_MISMATCH",
                                f"projection '{proj.name}' disagrees with registered reading in '{tgt}'",
                            )
                    except Refusal as r:
                        if r.code != "REFUSED_UNSUPPORTED_OP":
                            raise
                elif tgt == start_frame and src in self._readings:
                    try:
                        pr = self._apply_proj(proj.op, self._readings[src], base_r.frame)
                        if self._diff(pr, base_r) <= base_r.frame.epsilon:
                            pair = (f"{proj.name}^-1(lift)", src, self._readings[src])
                        else:
                            raise Refusal(
                                "REFUSED_READING_MISMATCH",
                                f"projection '{proj.name}' disagrees with registered reading in '{start_frame}'",
                            )
                    except Refusal as r:
                        if r.code != "REFUSED_UNSUPPORTED_OP":
                            raise
                if pair is not None:
                    pname, other, other_r = pair
                    try:
                        other_val = self._eval_probe(probe, other_r)
                    except Refusal as r:
                        if r.code != "REFUSED_UNSUPPORTED_OP":
                            raise
                        continue
                    tol = max(base_r.frame.epsilon, other_r.frame.epsilon)
                    _note_edge("proj", start_frame, other, pname)
                    if not self._probe_equal(base_val, other_val, tol):
                        return _artifact(pname, other, other_val)
                    visited[other] = other_r

        if not tested:
            return Verdict("UNCONTESTED", {"frame": start_frame, "value": base_val}, _seal=_ENGINE_SEAL)
        return Verdict("INVARIANT_UNDER", {
            "frames": tuple(visited.keys()),
            "transforms": tuple(tested),
            "value_summary": base_val if not isinstance(base_val, tuple) else f"series[{len(base_val)}]",
        }, _seal=_ENGINE_SEAL)

    def run_local(self, probe: Any, frame_name: str) -> object:
        if frame_name not in self._readings:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"no reading in frame '{frame_name}'")
        return self._eval_probe(probe, self._readings[frame_name])

    def import_probe(self, probe: Any, from_frame: str, into_frame: str) -> object:
        if from_frame == into_frame:
            return self.run_local(probe, from_frame)
        v = self.evaluate_probe(probe, from_frame)
        if v.kind == "FRAME_ARTIFACT":
            raise Refusal(
                "REFUSED_FRAME_ARTIFACT_IMPORT",
                f"probe {type(probe).__name__} is a FrameArtifact valid only in '{from_frame}' "
                f"(broken by {v.fields['broken_by']}); cannot import into '{into_frame}'",
            )
        if v.kind != "INVARIANT_UNDER" or into_frame not in v.fields["frames"]:
            raise Refusal(
                "REFUSED_FRAME_ARTIFACT_IMPORT",
                f"cannot import {type(probe).__name__} from '{from_frame}' into '{into_frame}' (verdict={v.kind})",
            )
        return self.run_local(probe, into_frame)
