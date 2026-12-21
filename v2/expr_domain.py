#!/usr/bin/env python3
"""Frontier 1: Minimal Closed Algebraic Expression Language on top of kernel.GraphKernel.

Eliminates hardcoding domain physics/ops into the engine while preserving EVERY safety invariant:
  - Total, pure, bounded-depth expression AST (`Expr`): finite constants, declared channel vars,
    and elementary arithmetic/trig ops (+, -, *, /, neg, abs, sqrt, sin, cos, atan2).
  - Zero arbitrary Python eval/lambdas, zero strings, zero hidden state, zero passenger data.
  - Built directly on kernel.GraphKernel: automatically inherits append-once readings,
    bidirectional min-epsilon round-trips, global BFS N-cycle holonomy, LossyProjection tie
    refusal (UNDERDETERMINED), and FrameArtifact import blocking.

Demonstrated on TWO brand-new domains with ZERO domain-specific engine code:
  1. Continuous Neural-Net Hidden Layer Orthogonal Gauge Rotation (Q * h, Q * w):
     - Single-neuron probe `h0` -> FRAME_ARTIFACT (basis-dependent coordinate illusion)
     - Concept dot-product `w0*h0 + w1*h1` & L2 norm `sqrt(h0^2 + h1^2)` -> INVARIANT_UNDER({Std, Rot})
  2. Three-Scale Thermodynamics (Celsius <-> Kelvin <-> Fahrenheit, 3-cycle verified):
     - Ratio `T_hot / T_cold` and freezing-zero check `T_cold <= 0` -> FRAME_ARTIFACT
     - Affine ratio `(T_hot - T_mid) / (T_mid - T_cold)` -> INVARIANT_UNDER({Celsius, Kelvin, Fahrenheit})
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Union

from kernel import GraphKernel, Refusal, Verdict, _check_token, _is_num

MAX_AST_DEPTH = 16
MAX_AST_NODES = 128


# ---------------------------------------------------------------------------
# 1. Closed Pure Expression AST (no strings, no loops, no side effects)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Const:
    value: float

    def __post_init__(self) -> None:
        if not _is_num(self.value):
            raise Refusal("REFUSED_BAD_SCHEMA", f"Const requires finite number, got {self.value!r}")


@dataclass(frozen=True)
class Var:
    channel: str

    def __post_init__(self) -> None:
        _check_token(self.channel, "channel")


@dataclass(frozen=True)
class BinOp:
    op: str  # "add" | "sub" | "mul" | "div" | "atan2"
    left: "Expr"
    right: "Expr"

    def __post_init__(self) -> None:
        if self.op not in ("add", "sub", "mul", "div", "atan2"):
            raise Refusal("REFUSED_UNSUPPORTED_OP", f"unsupported binary op: {self.op}")


@dataclass(frozen=True)
class UnaryOp:
    op: str  # "neg" | "abs" | "sqrt" | "sin" | "cos"
    arg: "Expr"

    def __post_init__(self) -> None:
        if self.op not in ("neg", "abs", "sqrt", "sin", "cos"):
            raise Refusal("REFUSED_UNSUPPORTED_OP", f"unsupported unary op: {self.op}")


Expr = Union[Const, Var, BinOp, UnaryOp]


def _validate_expr(expr: object, allowed_channels: set[str], depth: int = 0) -> int:
    """Static check: verifies AST is closed, bounded in depth/size, and references ONLY declared channels."""
    if depth > MAX_AST_DEPTH:
        raise Refusal("REFUSED_BAD_SCHEMA", f"expression exceeds max depth {MAX_AST_DEPTH}")
    if isinstance(expr, Const):
        return 1
    if isinstance(expr, Var):
        if expr.channel not in allowed_channels:
            raise Refusal("REFUSED_BAD_SCHEMA", f"undeclared channel '{expr.channel}' in expression")
        return 1
    if isinstance(expr, UnaryOp):
        n = 1 + _validate_expr(expr.arg, allowed_channels, depth + 1)
        if n > MAX_AST_NODES:
            raise Refusal("REFUSED_BAD_SCHEMA", f"expression exceeds max node count {MAX_AST_NODES}")
        return n
    if isinstance(expr, BinOp):
        n = 1 + _validate_expr(expr.left, allowed_channels, depth + 1) + _validate_expr(expr.right, allowed_channels, depth + 1)
        if n > MAX_AST_NODES:
            raise Refusal("REFUSED_BAD_SCHEMA", f"expression exceeds max node count {MAX_AST_NODES}")
        return n
    raise Refusal("REFUSED_UNSUPPORTED_OP", f"non-closed expression node: {type(expr).__name__}")


def _eval_expr_row(expr: Expr, row: dict[str, float]) -> float:
    if isinstance(expr, Const):
        return float(expr.value)
    if isinstance(expr, Var):
        return row[expr.channel]
    if isinstance(expr, UnaryOp):
        v = _eval_expr_row(expr.arg, row)
        if expr.op == "neg":
            out = -v
        elif expr.op == "abs":
            out = abs(v)
        elif expr.op == "sqrt":
            if v < 0.0:
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "sqrt of negative value in expression")
            out = math.sqrt(v)
        elif expr.op == "sin":
            out = math.sin(v)
        elif expr.op == "cos":
            out = math.cos(v)
        else:
            raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown unary op: {expr.op}")
    elif isinstance(expr, BinOp):
        a = _eval_expr_row(expr.left, row)
        b = _eval_expr_row(expr.right, row)
        if expr.op == "add":
            out = a + b
        elif expr.op == "sub":
            out = a - b
        elif expr.op == "mul":
            out = a * b
        elif expr.op == "div":
            if b == 0.0:
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "division by zero in expression")
            out = a / b
        elif expr.op == "atan2":
            if a == 0.0 and b == 0.0:
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "atan2(0, 0) is degenerate")
            out = math.atan2(a, b)
        else:
            raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown binary op: {expr.op}")
    else:
        raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown expr: {type(expr).__name__}")

    if not math.isfinite(out):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "expression overflowed to non-finite value")
    return out


# ---------------------------------------------------------------------------
# 2. Generic Channel Frame, Reading, Transforms & Probes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ExprFrame:
    name: str
    channels: tuple[str, ...]
    units: tuple[str, ...]
    epsilon: float

    def __post_init__(self) -> None:
        _check_token(self.name, "expr frame name")
        if not self.channels or len(set(self.channels)) != len(self.channels):
            raise Refusal("REFUSED_BAD_SCHEMA", "channels must be non-empty and unique")
        for ch in self.channels:
            _check_token(ch, "channel")
        if not self.units:
            raise Refusal("REFUSED_BAD_SCHEMA", "units must be declared")
        for u in self.units:
            _check_token(u, "unit")
        if not _is_num(self.epsilon) or self.epsilon <= 0:
            raise Refusal("REFUSED_BAD_SCHEMA", "epsilon must be finite and > 0")


class ExprReading:
    """Immutable numeric table bound to one ExprFrame. Rejects all passenger data."""

    __slots__ = ("_frame", "_n", "_cols")

    def __init__(self, frame: ExprFrame, columns: dict[str, tuple[float, ...]]) -> None:
        if not isinstance(frame, ExprFrame):
            raise Refusal("REFUSED_UNFRAMED", "ExprReading requires an ExprFrame")
        if not isinstance(columns, dict):
            raise Refusal("REFUSED_PASSENGER_DATA", "columns must be a dict of channel -> numeric series")
        expected = set(frame.channels)
        extra = set(columns) - expected
        if extra:
            raise Refusal("REFUSED_PASSENGER_DATA", f"undeclared passenger channel(s): {sorted(extra)}")
        missing = expected - set(columns)
        if missing:
            raise Refusal("REFUSED_BAD_SCHEMA", f"missing channel(s): {sorted(missing)}")
        clean: dict[str, tuple[float, ...]] = {}
        n: int | None = None
        for ch in frame.channels:
            seq = columns[ch]
            if not isinstance(seq, (tuple, list)) or not seq or not all(_is_num(v) for v in seq):
                raise Refusal("REFUSED_PASSENGER_DATA", f"channel '{ch}' must be non-empty finite numbers")
            if n is None:
                n = len(seq)
            elif len(seq) != n:
                raise Refusal("REFUSED_BAD_SCHEMA", f"channel '{ch}' length mismatch: {len(seq)} != {n}")
            clean[ch] = tuple(float(v) for v in seq)
        object.__setattr__(self, "_frame", frame)
        object.__setattr__(self, "_n", n)
        object.__setattr__(self, "_cols", MappingProxyType(clean))

    def __setattr__(self, name: str, value: object) -> None:
        raise Refusal("REFUSED_PASSENGER_DATA", "ExprReading is immutable")

    @property
    def frame(self) -> ExprFrame:
        return self._frame

    @property
    def n_rows(self) -> int:
        return self._n

    def col(self, ch: str) -> tuple[float, ...]:
        if ch not in self._cols:
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown channel '{ch}'")
        return self._cols[ch]

    def row_dict(self, i: int) -> dict[str, float]:
        return {ch: self._cols[ch][i] for ch in self._frame.channels}


@dataclass(frozen=True)
class ExprMapOp:
    """Closed algebraic map assigning one pure `Expr` to each target channel."""
    assignments: tuple[tuple[str, Expr], ...]

    def as_dict(self) -> dict[str, Expr]:
        out: dict[str, Expr] = {}
        for k, expr in self.assignments:
            if k in out:
                raise Refusal("REFUSED_BAD_SCHEMA", f"duplicate target channel '{k}' in ExprMapOp")
            out[k] = expr
        return out


@dataclass(frozen=True)
class ExprShift:
    name: str
    source: str
    target: str
    forward: ExprMapOp
    inverse: ExprMapOp


@dataclass(frozen=True)
class ExprProjection:
    name: str
    source: str
    target: str
    op: ExprMapOp
    discards: tuple[str, ...]


@dataclass(frozen=True)
class ExprProbe:
    """Closed probe reducing a pure Expr across rows: 'series' | 'mean' | 'max' | 'min' | 'all_le' | 'any_gt'."""
    expr: Expr
    reducer: str = "series"
    threshold: float = 0.0

    def __post_init__(self) -> None:
        if self.reducer not in ("series", "mean", "max", "min", "all_le", "any_gt"):
            raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown reducer: {self.reducer}")
        if not _is_num(self.threshold):
            raise Refusal("REFUSED_BAD_SCHEMA", "threshold must be finite")


def _apply_expr_map(op: ExprMapOp, reading: ExprReading, target_frame: ExprFrame) -> ExprReading:
    if not isinstance(op, ExprMapOp):
        raise Refusal("REFUSED_UNSUPPORTED_OP", f"expected ExprMapOp, got {type(op).__name__}")
    amap = op.as_dict()
    if set(amap.keys()) != set(target_frame.channels):
        raise Refusal("REFUSED_BAD_SCHEMA",
                      f"ExprMapOp channels {sorted(amap)} != target frame channels {sorted(target_frame.channels)}")
    src_channels = set(reading.frame.channels)
    for expr in amap.values():
        _validate_expr(expr, src_channels)
    out: dict[str, list[float]] = {ch: [] for ch in target_frame.channels}
    for i in range(reading.n_rows):
        row = reading.row_dict(i)
        for ch in target_frame.channels:
            out[ch].append(_eval_expr_row(amap[ch], row))
    return ExprReading(target_frame, {ch: tuple(vals) for ch, vals in out.items()})


def _eval_expr_probe(probe: ExprProbe, reading: ExprReading) -> object:
    if not isinstance(probe, ExprProbe):
        raise Refusal("REFUSED_UNSUPPORTED_OP", f"expected ExprProbe, got {type(probe).__name__}")
    _validate_expr(probe.expr, set(reading.frame.channels))
    vals = tuple(_eval_expr_row(probe.expr, reading.row_dict(i)) for i in range(reading.n_rows))
    if probe.reducer == "series":
        return vals
    if probe.reducer == "mean":
        try:
            out = math.fsum(vals) / len(vals)
        except OverflowError:
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "mean overflowed to non-finite value")
        if not math.isfinite(out):
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "mean overflowed to non-finite value")
        return out
    if probe.reducer == "max":
        return max(vals)
    if probe.reducer == "min":
        return min(vals)
    if probe.reducer == "all_le":
        return all(v <= probe.threshold + reading.frame.epsilon for v in vals)
    if probe.reducer == "any_gt":
        return any(v > probe.threshold + reading.frame.epsilon for v in vals)
    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown reducer: {probe.reducer}")


def _expr_diff(a: ExprReading, b: ExprReading) -> float:
    if a.frame.channels != b.frame.channels or a.n_rows != b.n_rows:
        return math.inf
    return max(
        abs(x - y)
        for ch in a.frame.channels
        for x, y in zip(a.col(ch), b.col(ch))
    )


def _expr_probe_eq(v1: object, v2: object, eps: float) -> bool:
    if isinstance(v1, bool) and isinstance(v2, bool):
        return v1 == v2
    if _is_num(v1) and _is_num(v2):
        return abs(float(v1) - float(v2)) <= eps
    if isinstance(v1, tuple) and isinstance(v2, tuple) and len(v1) == len(v2):
        return all(_is_num(x) and _is_num(y) and abs(float(x) - float(y)) <= eps for x, y in zip(v1, v2))
    return False


class ExprEngine(GraphKernel):
    """Domain-agnostic algebraic expression specialization of GraphKernel."""

    _FRAME_TYPE = ExprFrame
    _READING_TYPE = ExprReading
    _SHIFT_TYPE = ExprShift
    _PROJ_TYPE = ExprProjection

    def _validate_shift(self, shift: ExprShift, f_src: ExprFrame, f_tgt: ExprFrame) -> None:
        if len(f_src.channels) != len(f_tgt.channels):
            raise Refusal("REFUSED_LOSSY_AS_INVERTIBLE",
                          f"ExprShift '{shift.name}' cannot change channel dimension "
                          f"({len(f_src.channels)} -> {len(f_tgt.channels)})")

    def _apply_shift(self, op: ExprMapOp, reading: ExprReading, target_frame: ExprFrame) -> ExprReading:
        return _apply_expr_map(op, reading, target_frame)

    def _apply_proj(self, op: ExprMapOp, reading: ExprReading, target_frame: ExprFrame) -> ExprReading:
        return _apply_expr_map(op, reading, target_frame)

    def _eval_probe(self, probe: ExprProbe, reading: ExprReading) -> object:
        return _eval_expr_probe(probe, reading)

    def _diff(self, a: ExprReading, b: ExprReading) -> float:
        return _expr_diff(a, b)

    def _probe_equal(self, v1: object, v2: object, eps: float) -> bool:
        return _expr_probe_eq(v1, v2, eps)


# ---------------------------------------------------------------------------
# 3. Proof on 2 Brand-New Domains with ZERO Domain-Specific Engine Code
# ---------------------------------------------------------------------------

def run_expr_proof() -> None:
    print("== Frontier 1: General Closed Expression Language (Zero Domain-Specific Engine Code)")
    eng = ExprEngine()

    # --- Brand-New Domain A: Continuous Neural Hidden-Layer Orthogonal Rotation (Q h, Q w) ---
    theta = 0.7
    ct, st = Const(math.cos(theta)), Const(math.sin(theta))
    f_std = ExprFrame("NN_Hidden_Standard", ("h0", "h1", "w0", "w1"), ("act",), epsilon=1e-9)
    f_rot = ExprFrame("NN_Hidden_Rotated", ("h0", "h1", "w0", "w1"), ("act",), epsilon=1e-9)
    eng.register_frame(f_std)
    eng.register_frame(f_rot)
    eng.add_reading(ExprReading(f_std, {
        "h0": (1.0, 2.0, -1.5, 0.5),
        "h1": (0.5, -1.0, 2.0, 3.0),
        "w0": (1.0, 1.0, 1.0, 1.0),
        "w1": (0.0, 0.0, 0.0, 0.0),
    }))

    def rot_map(cos_c: Const, sin_c: Const) -> ExprMapOp:
        return ExprMapOp((
            ("h0", BinOp("sub", BinOp("mul", cos_c, Var("h0")), BinOp("mul", sin_c, Var("h1")))),
            ("h1", BinOp("add", BinOp("mul", sin_c, Var("h0")), BinOp("mul", cos_c, Var("h1")))),
            ("w0", BinOp("sub", BinOp("mul", cos_c, Var("w0")), BinOp("mul", sin_c, Var("w1")))),
            ("w1", BinOp("add", BinOp("mul", sin_c, Var("w0")), BinOp("mul", cos_c, Var("w1")))),
        ))

    eng.register_shift(ExprShift(
        "T_Orthogonal_Rot_0.7rad", "NN_Hidden_Standard", "NN_Hidden_Rotated",
        forward=rot_map(ct, st), inverse=rot_map(ct, Const(-math.sin(theta))),
    ))

    p_neuron = ExprProbe(Var("h0"), reducer="series")
    p_dot = ExprProbe(
        BinOp("add", BinOp("mul", Var("w0"), Var("h0")), BinOp("mul", Var("w1"), Var("h1"))),
        reducer="series",
    )
    p_norm = ExprProbe(
        UnaryOp("sqrt", BinOp("add", BinOp("mul", Var("h0"), Var("h0")), BinOp("mul", Var("h1"), Var("h1")))),
        reducer="series",
    )
    v_neuron = eng.evaluate_probe(p_neuron, "NN_Hidden_Standard")
    v_dot = eng.evaluate_probe(p_dot, "NN_Hidden_Standard")
    v_norm = eng.evaluate_probe(p_norm, "NN_Hidden_Standard")

    print("\n--- Domain A: Continuous Neural-Net Hidden Layer Rotation (Q*h, Q*w) ---")
    print(f"  Single neuron h0        : {v_neuron}")
    print(f"  Linear readout w . h    : {v_dot}")
    print(f"  Activation L2 norm ||h||: {v_norm}")
    assert v_neuron.kind == "FRAME_ARTIFACT"
    assert v_dot.kind == "INVARIANT_UNDER"
    assert v_norm.kind == "INVARIANT_UNDER"

    # --- Brand-New Domain B: 3-Scale Thermodynamics (Celsius <-> Kelvin <-> Fahrenheit 3-Cycle!) ---
    chs = ("T_cold", "T_mid", "T_hot")
    f_c = ExprFrame("Temp_Celsius", chs, ("degC",), epsilon=1e-9)
    f_k = ExprFrame("Temp_Kelvin", chs, ("K",), epsilon=1e-9)
    f_f = ExprFrame("Temp_Fahrenheit", chs, ("degF",), epsilon=1e-9)
    for fr in (f_c, f_k, f_f):
        eng.register_frame(fr)
    eng.add_reading(ExprReading(f_c, {
        "T_cold": (0.0, -10.0),
        "T_mid": (50.0, 20.0),
        "T_hot": (100.0, 80.0),
    }))

    c_to_k = ExprMapOp(tuple((c, BinOp("add", Var(c), Const(273.15))) for c in chs))
    k_to_c = ExprMapOp(tuple((c, BinOp("sub", Var(c), Const(273.15))) for c in chs))
    c_to_f = ExprMapOp(tuple((c, BinOp("add", BinOp("mul", Const(1.8), Var(c)), Const(32.0))) for c in chs))
    f_to_c = ExprMapOp(tuple((c, BinOp("div", BinOp("sub", Var(c), Const(32.0)), Const(1.8))) for c in chs))
    k_to_f = ExprMapOp(tuple((c, BinOp("add", BinOp("mul", Const(1.8), BinOp("sub", Var(c), Const(273.15))), Const(32.0))) for c in chs))
    f_to_k = ExprMapOp(tuple((c, BinOp("add", BinOp("div", BinOp("sub", Var(c), Const(32.0)), Const(1.8)), Const(273.15))) for c in chs))

    eng.register_shift(ExprShift("C_to_K", "Temp_Celsius", "Temp_Kelvin", c_to_k, k_to_c))
    eng.register_shift(ExprShift("C_to_F", "Temp_Celsius", "Temp_Fahrenheit", c_to_f, f_to_c))
    eng.register_shift(ExprShift("K_to_F", "Temp_Kelvin", "Temp_Fahrenheit", k_to_f, f_to_k))

    p_zero = ExprProbe(Var("T_cold"), reducer="all_le", threshold=0.0)
    p_raw_ratio = ExprProbe(BinOp("div", Var("T_hot"), Var("T_mid")), reducer="series")
    p_affine = ExprProbe(
        BinOp("div", BinOp("sub", Var("T_hot"), Var("T_mid")), BinOp("sub", Var("T_mid"), Var("T_cold"))),
        reducer="series",
    )
    v_zero = eng.evaluate_probe(p_zero, "Temp_Celsius")
    v_raw = eng.evaluate_probe(p_raw_ratio, "Temp_Celsius")
    v_aff = eng.evaluate_probe(p_affine, "Temp_Celsius")

    print("\n--- Domain B: 3-Scale Thermodynamics (Celsius <-> Kelvin <-> Fahrenheit 3-Cycle) ---")
    print(f"  T_cold <= 0 (zero point)         : {v_zero}")
    print(f"  Raw ratio T_hot / T_mid          : {v_raw}")
    print(f"  Affine ratio (Th-Tm)/(Tm-Tc)     : {v_aff}")
    assert v_zero.kind == "FRAME_ARTIFACT"
    assert v_raw.kind == "FRAME_ARTIFACT"
    assert v_aff.kind == "INVARIANT_UNDER" and len(v_aff.fields["frames"]) == 3

    print("\nFRONTIER 1 VERIFIED: BOTH NEW DOMAINS RAN WITH ZERO KERNEL EDITS.")


if __name__ == "__main__":
    run_expr_proof()
