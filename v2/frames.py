#!/usr/bin/env python3
"""Reality Frames: a closed, centerless Frame-Transform-Invariant engine.

Core rules of the game:
- No invisible cameras: every Reading lives inside a typed Frame with explicit units and epsilon.
- No passenger data: Readings accept only declared numeric channels (no strings, tags, or booleans).
- Closed algebra: Transforms and Probes are inspectable algebraic specs, never arbitrary opaque lambdas.
- No secret teleports: Invertible shifts must pass round-trip identity T^-1(T(x)) == x and triangle
  path consistency T_BC(T_AB(x)) == T_AC(x) within epsilon before registration.
- Honest loss: Lossy projections must declare what they discard and cannot register as invertible.
- Earned verdicts only: Verdicts are engine-computed and read-only (Uncontested, Underdetermined,
  ProjectionFailed, FrameArtifact, InvariantUnder). Broken frame-local truths are demoted, never
  erased, and hard-blocked from import into another frame without applying a transform.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Union

from kernel import (
    REFUSAL_CODES,
    VERDICT_KINDS,
    GraphKernel,
    Refusal,
    Verdict,
    _ENGINE_SEAL,
    _check_token,
    _freeze,
    _is_num,
)


@dataclass(frozen=True)
class Frame:
    """A coordinate/measurement schema with explicit units and resolution epsilon."""
    name: str
    kind: Literal["sky", "kinematic", "spacetime"]
    entities: tuple[str, ...]
    units: tuple[str, ...]
    epsilon: float
    channels: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_token(self.name, "frame name")
        if self.kind not in ("sky", "kinematic", "spacetime"):
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown frame kind: {self.kind}")
        if not self.entities or len(set(self.entities)) != len(self.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", "entities must be non-empty and unique")
        for ent in self.entities:
            _check_token(ent, "entity")
        if not self.units:
            raise Refusal("REFUSED_BAD_SCHEMA", "units must be declared")
        for u in self.units:
            _check_token(u, "unit")
        if not _is_num(self.epsilon) or self.epsilon <= 0:
            raise Refusal("REFUSED_BAD_SCHEMA", "epsilon must be finite and > 0")
        if self.channels:
            if len(set(self.channels)) != len(self.channels):
                raise Refusal("REFUSED_BAD_SCHEMA", "channels must be unique")
            for ch in self.channels:
                _check_token(ch, "channel")
        if self.kind == "sky" and not self.channels:
            raise Refusal("REFUSED_BAD_SCHEMA", "sky frame must declare explicit observable channels")


class Reading:
    """Immutable numeric state bound to one Frame. Rejects all passenger data."""

    __slots__ = ("_frame", "_times", "_data")

    def __init__(self, frame: Frame, times: tuple[float, ...], data: dict[str, object]) -> None:
        if not isinstance(frame, Frame):
            raise Refusal("REFUSED_UNFRAMED", "Reading requires a registered Frame")
        if not isinstance(times, (tuple, list)) or not times or not all(_is_num(t) for t in times):
            raise Refusal("REFUSED_BAD_SCHEMA", "times must be a non-empty sequence of finite numbers")
        if not isinstance(data, dict):
            raise Refusal("REFUSED_PASSENGER_DATA", "data must be a mapping of declared channels only")

        times_t = tuple(float(t) for t in times)
        n = len(times_t)
        clean: dict[str, tuple] = {}

        if frame.kind == "sky":
            expected = set(frame.channels)
            extra = set(data) - expected
            if extra:
                raise Refusal("REFUSED_PASSENGER_DATA", f"undeclared passenger field(s): {sorted(extra)}")
            missing = expected - set(data)
            if missing:
                raise Refusal("REFUSED_BAD_SCHEMA", f"missing sky channel(s): {sorted(missing)}")
            for ch in frame.channels:
                vals = data[ch]
                if not isinstance(vals, (tuple, list)) or len(vals) != n or not all(_is_num(v) for v in vals):
                    raise Refusal("REFUSED_PASSENGER_DATA", f"channel '{ch}' must hold {n} finite numbers")
                clean[ch] = tuple(float(v) for v in vals)

        elif frame.kind == "kinematic":
            expected = set(frame.entities)
            extra = set(data) - expected
            if extra:
                raise Refusal("REFUSED_PASSENGER_DATA", f"undeclared passenger field(s): {sorted(extra)}")
            missing = expected - set(data)
            if missing:
                raise Refusal("REFUSED_BAD_SCHEMA", f"missing body state(s): {sorted(missing)}")
            for ent in frame.entities:
                series = data[ent]
                if not isinstance(series, (tuple, list)) or len(series) != n:
                    raise Refusal("REFUSED_BAD_SCHEMA", f"body '{ent}' must have {n} state vectors")
                rows = []
                for vec in series:
                    if not isinstance(vec, (tuple, list)) or len(vec) != 6 or not all(_is_num(v) for v in vec):
                        raise Refusal("REFUSED_PASSENGER_DATA",
                                      f"body '{ent}' states must be 6 finite numbers (x,y,z,vx,vy,vz)")
                    rows.append(tuple(float(v) for v in vec))
                clean[ent] = tuple(rows)

        elif frame.kind == "spacetime":
            expected = set(frame.entities)
            extra = set(data) - expected
            if extra:
                raise Refusal("REFUSED_PASSENGER_DATA", f"undeclared passenger field(s): {sorted(extra)}")
            missing = expected - set(data)
            if missing:
                raise Refusal("REFUSED_BAD_SCHEMA", f"missing event(s): {sorted(missing)}")
            for ent in frame.entities:
                ev = data[ent]
                if not isinstance(ev, (tuple, list)) or len(ev) != 4 or not all(_is_num(v) for v in ev):
                    raise Refusal("REFUSED_PASSENGER_DATA",
                                  f"event '{ent}' must be 4 finite numbers (t,x,y,z)")
                clean[ent] = tuple(float(v) for v in ev)

        object.__setattr__(self, "_frame", frame)
        object.__setattr__(self, "_times", times_t)
        object.__setattr__(self, "_data", MappingProxyType(clean))

    def __setattr__(self, name: str, value: object) -> None:
        raise Refusal("REFUSED_PASSENGER_DATA", "Reading is immutable; cannot attach fields")

    @property
    def frame(self) -> Frame:
        return self._frame

    @property
    def times(self) -> tuple[float, ...]:
        return self._times

    def get(self, key: str) -> tuple:
        if key not in self._data:
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown channel/entity '{key}' in frame '{self._frame.name}'")
        return self._data[key]

    def keys(self) -> tuple[str, ...]:
        return tuple(self._data.keys())


# ---------------------------------------------------------------------------
# Closed Transform Algebra (inspectable specs only — no arbitrary Python lambdas)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OriginShiftOp:
    """Shift kinematic frame origin to `reference_body` (position and velocity)."""
    reference_body: str


@dataclass(frozen=True)
class GalileanBoostOp:
    """Inertial Galilean boost by constant velocity v0 = (vx, vy, vz)."""
    velocity: tuple[float, float, float]


@dataclass(frozen=True)
class LorentzBoostOp:
    """Relativistic Lorentz boost along x-axis with velocity beta_x * c (|beta_x| < 1)."""
    beta_x: float
    c: float = 1.0


@dataclass(frozen=True)
class CompositeOp:
    """Explicit algebraic composition of closed shift ops, applied left to right."""
    steps: tuple["ClosedShiftOp", ...]


@dataclass(frozen=True)
class SkyAnglesOp:
    """Lossy projection from kinematic 3D vectors to observer ecliptic longitudes (+ optional Venus phase)."""
    observer_body: str
    targets: tuple[str, ...]
    include_venus_phase: bool = False
    sun_body: str = "Sun"
    venus_body: str = "Venus"


ClosedShiftOp = Union[OriginShiftOp, GalileanBoostOp, LorentzBoostOp, CompositeOp]
ClosedProjOp = SkyAnglesOp


@dataclass(frozen=True)
class InvertibleShift:
    name: str
    source: str
    target: str
    forward: ClosedShiftOp
    inverse: ClosedShiftOp


@dataclass(frozen=True)
class LossyProjection:
    name: str
    source: str
    target: str
    op: ClosedProjOp
    discards: tuple[str, ...]


def _apply_shift_op(op: ClosedShiftOp, reading: Reading, target_frame: Frame) -> Reading:
    if isinstance(op, SkyAnglesOp):
        raise Refusal("REFUSED_LOSSY_AS_INVERTIBLE", "SkyAnglesOp discards radial distance and cannot be invertible")

    if isinstance(op, CompositeOp):
        if not op.steps:
            raise Refusal("REFUSED_BAD_SCHEMA", "CompositeOp requires at least one step")
        cur = reading
        for idx, step in enumerate(op.steps):
            dst = target_frame if idx == len(op.steps) - 1 else cur.frame
            cur = _apply_shift_op(step, cur, dst)
        return cur

    if isinstance(op, OriginShiftOp):
        if reading.frame.kind != "kinematic" or target_frame.kind != "kinematic":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "OriginShiftOp requires kinematic frames")
        if op.reference_body not in reading.frame.entities:
            raise Refusal("REFUSED_BAD_SCHEMA", f"reference body '{op.reference_body}' not in source frame")
        ref = reading.get(op.reference_body)
        out = {}
        for ent in target_frame.entities:
            src_series = reading.get(ent)
            out[ent] = tuple(
                tuple(src_series[i][k] - ref[i][k] for k in range(6))
                for i in range(len(reading.times))
            )
        return Reading(target_frame, reading.times, out)

    if isinstance(op, GalileanBoostOp):
        if reading.frame.kind != "kinematic" or target_frame.kind != "kinematic":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "GalileanBoostOp requires kinematic frames")
        if not isinstance(op.velocity, (tuple, list)) or len(op.velocity) != 3:
            raise Refusal("REFUSED_BAD_SCHEMA", "GalileanBoostOp velocity must be a 3-tuple (vx, vy, vz)")
        vx0, vy0, vz0 = op.velocity
        if not all(_is_num(v) for v in (vx0, vy0, vz0)):
            raise Refusal("REFUSED_BAD_SCHEMA", "boost velocity must be finite numbers")
        out = {}
        for ent in target_frame.entities:
            src_series = reading.get(ent)
            rows = []
            for t, (x, y, z, vx, vy, vz) in zip(reading.times, src_series):
                rows.append((x - vx0 * t, y - vy0 * t, z - vz0 * t, vx - vx0, vy - vy0, vz - vz0))
            out[ent] = tuple(rows)
        return Reading(target_frame, reading.times, out)

    if isinstance(op, LorentzBoostOp):
        if reading.frame.kind != "spacetime" or target_frame.kind != "spacetime":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "LorentzBoostOp requires spacetime frames")
        if not (_is_num(op.beta_x) and _is_num(op.c) and op.c > 0 and abs(op.beta_x) < 1.0):
            raise Refusal("REFUSED_BAD_SCHEMA", "LorentzBoostOp requires finite |beta_x| < 1 and c > 0")
        gamma = 1.0 / math.sqrt(1.0 - op.beta_x * op.beta_x)
        v = op.beta_x * op.c
        out = {}
        for ent in target_frame.entities:
            t, x, y, z = reading.get(ent)
            tp = gamma * (t - (v * x) / (op.c * op.c))
            xp = gamma * (x - v * t)
            out[ent] = (tp, xp, y, z)
        return Reading(target_frame, reading.times, out)

    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown shift op: {type(op).__name__}")


def _apply_proj_op(op: ClosedProjOp, reading: Reading, target_frame: Frame) -> Reading:
    if not isinstance(op, SkyAnglesOp):
        raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown projection op: {type(op).__name__}")
    if reading.frame.kind != "kinematic" or target_frame.kind != "sky":
        raise Refusal("REFUSED_UNSUPPORTED_OP", "SkyAnglesOp maps kinematic -> sky frames")
    obs = reading.get(op.observer_body)
    out: dict[str, list[float]] = {}
    for target in op.targets:
        series = reading.get(target)
        lons = []
        for (ox, oy, _oz, *_), (tx, ty, _tz, *_) in zip(obs, series):
            dx, dy = tx - ox, ty - oy
            if dx == 0.0 and dy == 0.0:
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "atan2(0, 0) is degenerate in SkyAnglesOp")
            ang = math.degrees(math.atan2(dy, dx)) % 360.0
            lons.append(ang)
        out[f"lon_{target}"] = lons
    if op.include_venus_phase:
        sun = reading.get(op.sun_body)
        ven = reading.get(op.venus_body)
        phases = []
        for (ox, oy, oz, *_), (sx, sy, sz, *_), (vx, vy, vz, *_) in zip(obs, sun, ven):
            # Phase angle alpha = angle between (Venus->Sun) and (Venus->Observer)
            vs = (sx - vx, sy - vy, sz - vz)
            vo = (ox - vx, oy - vy, oz - vz)
            n_vs = math.hypot(vs[0], vs[1], vs[2])
            n_vo = math.hypot(vo[0], vo[1], vo[2])
            if n_vs == 0.0 or n_vo == 0.0:
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "coincident Sun/Venus/Observer in SkyAnglesOp")
            dot = (vs[0] / n_vs) * (vo[0] / n_vo) + (vs[1] / n_vs) * (vo[1] / n_vo) + (vs[2] / n_vs) * (vo[2] / n_vo)
            if not math.isfinite(dot):
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite phase angle in SkyAnglesOp")
            cos_a = max(-1.0, min(1.0, dot))
            phases.append(50.0 * (1.0 + cos_a))  # illuminated percent 0..100 matching JPL Horizons Q10
        out["venus_phase"] = phases
    return Reading(target_frame, reading.times, {k: tuple(v) for k, v in out.items()})


# ---------------------------------------------------------------------------
# Closed Probe Algebra (computed solely from native Frame state)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HasRetrograde:
    body: str
    min_retro_days: int = 1


@dataclass(frozen=True)
class BodyAtRest:
    body: str


@dataclass(frozen=True)
class PairwiseDistance:
    body_a: str
    body_b: str


@dataclass(frozen=True)
class TriangleAngle:
    body_a: str
    vertex: str
    body_b: str


@dataclass(frozen=True)
class SpatialDistance:
    event_a: str
    event_b: str


@dataclass(frozen=True)
class SpacetimeInterval:
    event_a: str
    event_b: str
    c: float = 1.0


ClosedProbe = Union[
    HasRetrograde, BodyAtRest, PairwiseDistance, TriangleAngle, SpatialDistance, SpacetimeInterval
]


def _wrap_deg(delta: float) -> float:
    if not math.isfinite(delta):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite angle delta")
    out = (delta + 180.0) % 360.0 - 180.0
    if out == -180.0 and delta > 0.0:
        return 180.0
    return out


def _eval_probe(probe: ClosedProbe, reading: Reading) -> object:
    if isinstance(probe, HasRetrograde):
        if not isinstance(probe.min_retro_days, int) or isinstance(probe.min_retro_days, bool) or probe.min_retro_days < 1:
            raise Refusal("REFUSED_BAD_SCHEMA", "HasRetrograde.min_retro_days must be an integer >= 1")
        if reading.frame.kind == "sky":
            lons = reading.get(f"lon_{probe.body}")
        elif reading.frame.kind == "kinematic":
            series = reading.get(probe.body)
            lons_list = []
            for x, y, *_ in series:
                if x == 0.0 and y == 0.0:
                    raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "atan2(0, 0) is degenerate in HasRetrograde")
                lons_list.append(math.degrees(math.atan2(y, x)) % 360.0)
            lons = tuple(lons_list)
        else:
            raise Refusal("REFUSED_UNSUPPORTED_OP", "HasRetrograde requires sky or kinematic frame")
        retro = sum(1 for a, b in zip(lons, lons[1:]) if _wrap_deg(b - a) < 0.0)
        return retro >= probe.min_retro_days

    if isinstance(probe, BodyAtRest):
        if reading.frame.kind != "kinematic":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "BodyAtRest requires kinematic frame")
        series = reading.get(probe.body)
        max_v = max(math.hypot(vx, vy, vz) for _, _, _, vx, vy, vz in series)
        if not math.isfinite(max_v):
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite speed in BodyAtRest")
        return max_v <= reading.frame.epsilon

    if isinstance(probe, PairwiseDistance):
        if reading.frame.kind != "kinematic":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "PairwiseDistance requires kinematic frame")
        sa, sb = reading.get(probe.body_a), reading.get(probe.body_b)
        dists = tuple(
            math.hypot(ax - bx, ay - by, az - bz)
            for (ax, ay, az, *_), (bx, by, bz, *_) in zip(sa, sb)
        )
        if not all(math.isfinite(d) for d in dists):
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite distance in PairwiseDistance")
        return dists

    if isinstance(probe, TriangleAngle):
        if reading.frame.kind != "kinematic":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "TriangleAngle requires kinematic frame")
        sa, sv, sb = reading.get(probe.body_a), reading.get(probe.vertex), reading.get(probe.body_b)
        angles = []
        for (ax, ay, az, *_), (vx, vy, vz, *_), (bx, by, bz, *_) in zip(sa, sv, sb):
            u = (ax - vx, ay - vy, az - vz)
            w = (bx - vx, by - vy, bz - vz)
            nu = math.hypot(u[0], u[1], u[2])
            nw = math.hypot(w[0], w[1], w[2])
            if nu == 0.0 or nw == 0.0:
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY",
                              f"coincident bodies in TriangleAngle({probe.body_a}, {probe.vertex}, {probe.body_b})")
            if not (math.isfinite(nu) and math.isfinite(nw)):
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite vector norm in TriangleAngle")
            dot = (u[0] / nu) * (w[0] / nw) + (u[1] / nu) * (w[1] / nw) + (u[2] / nu) * (w[2] / nw)
            if not math.isfinite(dot):
                raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite angle in TriangleAngle")
            cos_t = max(-1.0, min(1.0, dot))
            angles.append(math.degrees(math.acos(cos_t)))
        return tuple(angles)

    if isinstance(probe, SpatialDistance):
        if reading.frame.kind != "spacetime":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "SpatialDistance requires spacetime frame")
        _, ax, ay, az = reading.get(probe.event_a)
        _, bx, by, bz = reading.get(probe.event_b)
        dist = math.hypot(bx - ax, by - ay, bz - az)
        if not math.isfinite(dist):
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite distance in SpatialDistance")
        return dist

    if isinstance(probe, SpacetimeInterval):
        if reading.frame.kind != "spacetime":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "SpacetimeInterval requires spacetime frame")
        if not (_is_num(probe.c) and probe.c > 0):
            raise Refusal("REFUSED_BAD_SCHEMA", "SpacetimeInterval requires finite c > 0")
        ta, ax, ay, az = reading.get(probe.event_a)
        tb, bx, by, bz = reading.get(probe.event_b)
        dt = tb - ta
        try:
            dr = math.hypot(bx - ax, by - ay, bz - az)
            interval = (probe.c * dt) ** 2 - dr * dr
        except OverflowError:
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "overflow in SpacetimeInterval")
        if not math.isfinite(interval):
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite result in SpacetimeInterval")
        return interval

    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown probe: {type(probe).__name__}")


def _reading_max_diff(a: Reading, b: Reading) -> float:
    if a.frame.name != b.frame.name or a.times != b.times:
        return math.inf
    max_d = 0.0
    if a.frame.kind == "sky":
        for ch in a.frame.channels:
            is_angle = ch.startswith("lon_")
            for x, y in zip(a.get(ch), b.get(ch)):
                d = abs(_wrap_deg(x - y)) if is_angle else abs(x - y)
                if d > max_d:
                    max_d = d
    elif a.frame.kind == "kinematic":
        for ent in a.frame.entities:
            for va, vb in zip(a.get(ent), b.get(ent)):
                for x, y in zip(va, vb):
                    d = abs(x - y)
                    if d > max_d:
                        max_d = d
    elif a.frame.kind == "spacetime":
        for ent in a.frame.entities:
            for x, y in zip(a.get(ent), b.get(ent)):
                d = abs(x - y)
                if d > max_d:
                    max_d = d
    return max_d


def _probe_equal(v1: object, v2: object, eps: float) -> bool:
    if isinstance(v1, bool) and isinstance(v2, bool):
        return v1 == v2
    if _is_num(v1) and _is_num(v2):
        return abs(float(v1) - float(v2)) <= eps
    if isinstance(v1, tuple) and isinstance(v2, tuple) and len(v1) == len(v2):
        return all(_is_num(x) and _is_num(y) and abs(float(x) - float(y)) <= eps for x, y in zip(v1, v2))
    return False


class FrameEngine(GraphKernel):
    """Physics domain specialization of GraphKernel (kinematic, sky, spacetime)."""

    _FRAME_TYPE = Frame
    _READING_TYPE = Reading
    _SHIFT_TYPE = InvertibleShift
    _PROJ_TYPE = LossyProjection

    def _has_lossy_op(self, op: object) -> bool:
        if isinstance(op, SkyAnglesOp):
            return True
        if isinstance(op, CompositeOp):
            return any(self._has_lossy_op(s) for s in op.steps)
        return False

    def _validate_shift_pre(self, shift: InvertibleShift) -> None:
        if self._has_lossy_op(shift.forward) or self._has_lossy_op(shift.inverse):
            raise Refusal("REFUSED_LOSSY_AS_INVERTIBLE", f"shift '{shift.name}' uses a lossy projection op")

    def _validate_shift(self, shift: InvertibleShift, f_src: Frame, f_tgt: Frame) -> None:
        if set(f_src.entities) != set(f_tgt.entities):
            raise Refusal("REFUSED_BAD_SCHEMA",
                          f"shift '{shift.name}' entity mismatch between '{shift.source}' and '{shift.target}'")
        if f_src.units != f_tgt.units:
            raise Refusal("REFUSED_BAD_SCHEMA",
                          f"shift '{shift.name}' unit mismatch: {f_src.units} != {f_tgt.units}")

    def _validate_projection(self, proj: LossyProjection) -> None:
        if isinstance(proj.op, SkyAnglesOp) and (not proj.op.targets or len(set(proj.op.targets)) != len(proj.op.targets)):
            raise Refusal("REFUSED_BAD_SCHEMA", "SkyAnglesOp requires non-empty unique targets")

    def _apply_shift(self, op: ClosedShiftOp, reading: Reading, target_frame: Frame) -> Reading:
        return _apply_shift_op(op, reading, target_frame)

    def _apply_proj(self, op: ClosedProjOp, reading: Reading, target_frame: Frame) -> Reading:
        return _apply_proj_op(op, reading, target_frame)

    def _eval_probe(self, probe: ClosedProbe, reading: Reading) -> object:
        return _eval_probe(probe, reading)

    def _diff(self, a: Reading, b: Reading) -> float:
        return _reading_max_diff(a, b)

    def _probe_equal(self, v1: object, v2: object, eps: float) -> bool:
        return _probe_equal(v1, v2, eps)
