#!/usr/bin/env python3
"""Frontier 2: Probabilistic / Distributional Frames on top of kernel.GraphKernel.

Extends the exact 5 primitives (Frame, Reading, Shift/Projection/Span, Probe, Verdict) from
deterministic point vectors to raw empirical sample distributions (zero external libraries):

  - Readings store raw finite numeric samples (x_1, ..., x_n), never handwaved summary stats.
  - Distance between distributions uses exact 1D Wasserstein-1 (earth mover's) distance W_1,
    and model comparison against noisy observations uses a deterministic two-sample
    permutation test on W_1 (exact enumeration for tiny n, fixed-seed Monte Carlo otherwise)
    so underpowered samples honestly return UNDERDETERMINED!
  - Taking the arithmetic mean is exposed as an explicit LossyProjection (discards variance & tails).

Four empirical proofs built directly on kernel.GraphKernel:
  Stage 1 — Mean-Summary LossyProjection: tight [49..51] vs risky bimodal [0..100] tie as
            UNDERDETERMINED in Observed_Mean_Only, and separate in full DistFrame via tail quantile.
  Stage 2 — Statistical Resolution (Paying for Certainty with N): Model_A (0.50) vs Model_B (0.56)
            tie as UNDERDETERMINED at n=12 noisy samples, then separate cleanly to UNCONTESTED
            (Model_A) when sample size is raised to n=2000.
  Stage 3 — Nonlinear Bijection Trap (Linear <-> Log scale via LogExpDistShiftOp, W_1 round-trip):
            MeanBeats(Skewed_A, Steady_B) FLIPS under y = ln(x) -> FRAME_ARTIFACT!
            MedianBeats(Steady_B, Skewed_A) SURVIVES -> INVARIANT_UNDER({Linear_Scale, Log_Scale})!
  Stage 4 — Noisy Multi-Run EquivalenceSpan: StatisticallyBeats (Welch's t-test at alpha) refuses
            to certify noise-level gaps and separates frame-artifact leads from invariant leads.
"""

from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Union

from kernel import GraphKernel, Refusal, Verdict, _check_token, _is_num


# ---------------------------------------------------------------------------
# 1. Exact Pure-Stdlib Statistical Primitives (Deterministic on Raw Samples)
# ---------------------------------------------------------------------------

def _mean(xs: tuple[float, ...]) -> float:
    try:
        out = math.fsum(xs) / len(xs)
    except OverflowError:
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "mean overflowed to non-finite value")
    if not math.isfinite(out):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "mean overflowed to non-finite value")
    return out


def _se(xs: tuple[float, ...]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    m = _mean(xs)
    devs = [x - m for x in xs]
    if not all(math.isfinite(d) for d in devs):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite deviation in standard error")
    se = math.hypot(*devs) / math.sqrt(n * (n - 1))
    if not math.isfinite(se):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite standard error")
    return se


def _sample_var(xs: tuple[float, ...]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    se = _se(xs)
    try:
        var = se * se * n
    except OverflowError:
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "variance overflowed to non-finite value")
    if not math.isfinite(var):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "variance overflowed to non-finite value")
    return var


def _quantile(xs: tuple[float, ...], q: float) -> float:
    s = sorted(xs)
    n = len(s)
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def _wasserstein_1d(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Exact 1D Wasserstein-1 distance between two empirical distributions (works for equal or unequal n)."""
    sa, sb = sorted(a), sorted(b)
    na, nb = len(sa), len(sb)
    if na == nb:
        total = sum(abs(x - y) for x, y in zip(sa, sb)) / na
        if not math.isfinite(total):
            raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite Wasserstein-1 distance")
        return total
    # Exact integral of |F_a(x) - F_b(x)| dx over merged sorted support
    pts = sorted(set(sa) | set(sb))
    if len(pts) <= 1:
        return 0.0
    ia = ib = 0
    total = 0.0
    for k in range(len(pts) - 1):
        x0, x1 = pts[k], pts[k + 1]
        while ia < na and sa[ia] <= x0:
            ia += 1
        while ib < nb and sb[ib] <= x0:
            ib += 1
        total += abs((ia / na) - (ib / nb)) * (x1 - x0)
    if not math.isfinite(total):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite Wasserstein-1 distance")
    return total


def _norm_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def _two_sided_z_crit(alpha: float) -> float:
    """Deterministic binary search for z > 0 such that 2*(1 - Phi(z)) == alpha."""
    if not (_is_num(alpha) and 1e-15 <= alpha < 0.5):
        raise Refusal("REFUSED_BAD_SCHEMA", "alpha must lie in [1e-15, 0.5) for float64 precision")
    lo, hi = 0.0, 10.0
    target = 1.0 - alpha / 2.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _norm_cdf(mid) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _log_gamma(z: float) -> float:
    return math.lgamma(z)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    max_iter = 200
    eps = 3.0e-14
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            return h
    raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "incomplete-beta continued fraction failed to converge")


def _reg_inc_beta(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b) via continued fraction."""
    if not (math.isfinite(a) and math.isfinite(b) and math.isfinite(x)):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite argument in incomplete beta")
    if a <= 0.0 or b <= 0.0:
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "incomplete beta requires positive parameters")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_front = _log_gamma(a + b) - _log_gamma(a) - _log_gamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    if ln_front < -745.0:
        front = 0.0
    else:
        front = math.exp(ln_front)
    if x < (a + 1.0) / (a + b + 2.0):
        val = front * _betacf(a, b, x) / a
    else:
        val = 1.0 - front * _betacf(b, a, 1.0 - x) / b
    if not math.isfinite(val):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite incomplete beta")
    return min(1.0, max(0.0, val))


def _student_t_two_tailed_p(t_stat: float, df: float) -> float:
    """Exact two-tailed Student-t p-value using the regularized incomplete beta."""
    if not (math.isfinite(t_stat) and math.isfinite(df)) or df <= 0.0:
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "Student-t requires finite t and df > 0")
    t_abs = abs(t_stat)
    x = df / (df + t_abs * t_abs)
    p = _reg_inc_beta(0.5 * df, 0.5, x)
    if not math.isfinite(p):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite Student-t p-value")
    return min(1.0, max(0.0, p))


def _welch_df(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    va, vb = _sample_var(a), _sample_var(b)
    na, nb = len(a), len(b)
    se2_a = va / na
    se2_b = vb / nb
    num = (se2_a + se2_b) ** 2
    den = 0.0
    if na > 1:
        den += (se2_a ** 2) / (na - 1)
    if nb > 1:
        den += (se2_b ** 2) / (nb - 1)
    if den == 0.0:
        return float(min(na, nb) - 1)
    df = num / den
    if not math.isfinite(df) or df <= 0.0:
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite Welch degrees of freedom")
    return df


def _welch_p_value(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Exact two-sided Welch Student-t p-value (stdlib incomplete beta; no normal approximation)."""
    se = math.hypot(_se(a), _se(b))
    diff = abs(_mean(a) - _mean(b))
    if not (math.isfinite(se) and math.isfinite(diff)):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite statistic in Welch test")
    if se == 0.0:
        return 0.0 if diff > 0.0 else 1.0
    t_stat = diff / se
    if not math.isfinite(t_stat):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite t-statistic in Welch test")
    return _student_t_two_tailed_p(t_stat, _welch_df(a, b))


def _mcnemar_exact_p_value(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Exact two-sided McNemar / binomial test on paired binary outcomes."""
    if len(a) != len(b) or len(a) < 2:
        raise Refusal("REFUSED_BAD_SCHEMA", "McNemar requires paired samples of equal length >= 2")
    n01 = n10 = 0
    for x, y in zip(a, b):
        if x not in (0.0, 1.0) or y not in (0.0, 1.0):
            raise Refusal("REFUSED_BAD_SCHEMA", "McNemar requires paired binary 0/1 outcomes")
        if x == 1.0 and y == 0.0:
            n10 += 1
        elif x == 0.0 and y == 1.0:
            n01 += 1
    n = n01 + n10
    if n == 0:
        return 1.0
    k = min(n01, n10)
    # two-sided exact binomial test at p=0.5, computed in log-space so n>=1024
    # cannot overflow `2 ** n` when converting the tail to float.
    if k * 2 >= n:
        return 1.0
    log_terms = [
        math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) - n * math.log(2.0)
        for i in range(k + 1)
    ]
    peak = max(log_terms)
    log_tail = peak + math.log(math.fsum(math.exp(term - peak) for term in log_terms))
    log_p = log_tail + math.log(2.0)
    if log_p >= 0.0:
        p = 1.0
    else:
        p = math.exp(log_p)
    if not math.isfinite(p):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite McNemar p-value")
    return min(1.0, max(0.0, p))


_W1_PERM_SEED = 20261224
_W1_PERM_MC = 999
_W1_PERM_EXACT_MAX = 4096


def _w1_two_sample_p_value(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Deterministic two-sample permutation p-value for W_1.

    Enumerates every label assignment when C(n+m, n) is tiny; otherwise draws
    a fixed-seed Monte Carlo sample of permutations. The observed labeling is
    included, so identical samples return p = 1.
    """
    observed = _wasserstein_1d(a, b)
    pooled = list(a) + list(b)
    n, total = len(a), len(pooled)
    n_comb = math.comb(total, n)
    if n_comb <= _W1_PERM_EXACT_MAX:
        ge = 0
        for idx in itertools.combinations(range(total), n):
            chosen = set(idx)
            sa = tuple(pooled[i] for i in idx)
            sb = tuple(pooled[i] for i in range(total) if i not in chosen)
            if _wasserstein_1d(sa, sb) >= observed:
                ge += 1
        p = ge / n_comb
    else:
        rng = random.Random(_W1_PERM_SEED)
        ge = 1
        for _ in range(_W1_PERM_MC):
            rng.shuffle(pooled)
            if _wasserstein_1d(tuple(pooled[:n]), tuple(pooled[n:])) >= observed:
                ge += 1
        p = ge / (_W1_PERM_MC + 1)
    if not math.isfinite(p):
        raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite Wasserstein-1 permutation p-value")
    return min(1.0, max(0.0, p))


# ---------------------------------------------------------------------------
# 2. Typed Distributional Frames, Raw-Sample Readings, Morphisms & Probes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DistFrame:
    name: str
    kind: Literal["samples", "mean_summary"]
    entities: tuple[str, ...]
    unit: str
    epsilon: float        # minimum practically meaningful distance / tolerance
    alpha: float = 0.05   # declared statistical significance level in (0, 0.5)

    def __post_init__(self) -> None:
        _check_token(self.name, "dist frame name")
        _check_token(self.unit, "unit")
        if self.kind not in ("samples", "mean_summary"):
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown dist frame kind: {self.kind}")
        if not self.entities or len(set(self.entities)) != len(self.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", "entities must be non-empty and unique")
        for ent in self.entities:
            _check_token(ent, "entity")
        if not _is_num(self.epsilon) or self.epsilon <= 0:
            raise Refusal("REFUSED_BAD_SCHEMA", "epsilon must be finite and > 0")
        if not _is_num(self.alpha) or not (0.0 < self.alpha < 0.5):
            raise Refusal("REFUSED_BAD_SCHEMA", "alpha must be strictly between 0 and 0.5")


class DistReading:
    """Immutable raw-sample reading bound to one DistFrame. Rejects passenger data & fake summaries."""

    __slots__ = ("_frame", "_samples")

    def __init__(self, frame: DistFrame, samples: dict[str, tuple[float, ...]]) -> None:
        if not isinstance(frame, DistFrame):
            raise Refusal("REFUSED_UNFRAMED", "DistReading requires a DistFrame")
        if not isinstance(samples, dict):
            raise Refusal("REFUSED_PASSENGER_DATA", "samples must map entity -> numeric tuple")
        expected = set(frame.entities)
        extra = set(samples) - expected
        if extra:
            raise Refusal("REFUSED_PASSENGER_DATA", f"undeclared passenger entity(s): {sorted(extra)}")
        missing = expected - set(samples)
        if missing:
            raise Refusal("REFUSED_BAD_SCHEMA", f"missing entity sample(s): {sorted(missing)}")
        min_len = 1 if frame.kind == "mean_summary" else 2
        clean: dict[str, tuple[float, ...]] = {}
        for ent in frame.entities:
            seq = samples[ent]
            if not isinstance(seq, (tuple, list)) or len(seq) < min_len or not all(_is_num(v) for v in seq):
                raise Refusal("REFUSED_PASSENGER_DATA",
                              f"entity '{ent}' requires >= {min_len} finite numeric samples")
            if frame.kind == "mean_summary" and len(seq) != 1:
                raise Refusal("REFUSED_BAD_SCHEMA", f"mean_summary entity '{ent}' must hold exactly 1 value")
            clean[ent] = tuple(float(v) for v in seq)
        object.__setattr__(self, "_frame", frame)
        object.__setattr__(self, "_samples", MappingProxyType(clean))

    def __setattr__(self, name: str, value: object) -> None:
        raise Refusal("REFUSED_PASSENGER_DATA", "DistReading is immutable")

    @property
    def frame(self) -> DistFrame:
        return self._frame

    def samples(self, entity: str) -> tuple[float, ...]:
        if entity not in self._samples:
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown entity '{entity}' in '{self._frame.name}'")
        return self._samples[entity]


@dataclass(frozen=True)
class AffineDistShiftOp:
    """Invertible pushforward Y = scale * X + offset (scale != 0)."""
    scale: float
    offset: float = 0.0

    def __post_init__(self) -> None:
        if not (_is_num(self.scale) and _is_num(self.offset) and self.scale != 0.0):
            raise Refusal("REFUSED_BAD_SCHEMA", "AffineDistShiftOp requires finite non-zero scale and finite offset")


@dataclass(frozen=True)
class LogExpDistShiftOp:
    """Invertible monotone nonlinear pushforward on positive support: 'log' (Y=ln X) or 'exp' (Y=e^X)."""
    direction: Literal["log", "exp"]

    def __post_init__(self) -> None:
        if self.direction not in ("log", "exp"):
            raise Refusal("REFUSED_BAD_SCHEMA", "direction must be 'log' or 'exp'")


@dataclass(frozen=True)
class MeanSummaryOp:
    """Lossy projection collapsing raw samples (x_1..x_n) to a single sample mean (discards variance & tails)."""
    pass


@dataclass(frozen=True)
class SamplingNoiseProjOp:
    """Lossy projection comparing a model's predicted distribution against finite noisy observations."""
    pass


DistShiftOp = Union[AffineDistShiftOp, LogExpDistShiftOp]
DistProjOp = Union[MeanSummaryOp, SamplingNoiseProjOp]


@dataclass(frozen=True)
class DistShift:
    name: str
    source: str
    target: str
    forward: DistShiftOp
    inverse: DistShiftOp


@dataclass(frozen=True)
class DistProjection:
    name: str
    source: str
    target: str
    op: DistProjOp
    discards: tuple[str, ...]


@dataclass(frozen=True)
class DistSpan:
    name: str
    frame_a: str
    frame_b: str
    discards_a: tuple[str, ...]
    discards_b: tuple[str, ...]


# Closed distributional probes
@dataclass(frozen=True)
class MeanBeats:
    """Pointwise arithmetic-mean ordering (vulnerable to nonlinear monotone scale shifts!)."""
    winner: str
    loser: str


@dataclass(frozen=True)
class MedianBeats:
    """Interpolated `_quantile(..., 0.5)` ordering.

    For odd n this is the middle order statistic and is invariant under strictly
    increasing maps. For even n the two central samples are averaged, which need
    not commute with nonlinear maps such as log, and the unscaled epsilon
    comparison can also flip close pairs.
    """
    winner: str
    loser: str


@dataclass(frozen=True)
class TailQuantileExceeds:
    entity: str
    quantile: float
    bar: float

    def __post_init__(self) -> None:
        if not (_is_num(self.quantile) and 0.0 <= self.quantile <= 1.0 and _is_num(self.bar)):
            raise Refusal("REFUSED_BAD_SCHEMA", "invalid TailQuantileExceeds parameters")


@dataclass(frozen=True)
class StatisticallyBeats:
    """Two-sample Welch test at the frame's declared alpha + epsilon: returns 'WINNER' | 'LOSER' | 'TIE_IN_NOISE'."""
    entity_a: str
    entity_b: str


@dataclass(frozen=True)
class PairedStatisticallyBeats:
    """Paired binary McNemar test on aligned 0/1 outcomes: 'A_BEATS_B' | 'B_BEATS_A' | 'TIE_IN_NOISE'."""
    entity_a: str
    entity_b: str


DistProbe = Union[MeanBeats, MedianBeats, TailQuantileExceeds, StatisticallyBeats, PairedStatisticallyBeats]


def _apply_dist_shift(op: DistShiftOp, reading: DistReading, target_frame: DistFrame) -> DistReading:
    if reading.frame.kind != "samples" or target_frame.kind != "samples":
        raise Refusal("REFUSED_UNSUPPORTED_OP", "DistShift requires 'samples' frames")
    out: dict[str, tuple[float, ...]] = {}
    if isinstance(op, AffineDistShiftOp):
        for ent in target_frame.entities:
            out[ent] = tuple(op.scale * x + op.offset for x in reading.samples(ent))
        return DistReading(target_frame, out)
    if isinstance(op, LogExpDistShiftOp):
        for ent in target_frame.entities:
            xs = reading.samples(ent)
            if op.direction == "log":
                if any(x <= 0.0 for x in xs):
                    raise Refusal("REFUSED_DEGENERATE_GEOMETRY", f"log requires strictly positive samples in '{ent}'")
                out[ent] = tuple(math.log(x) for x in xs)
            else:
                try:
                    vals = tuple(math.exp(x) for x in xs)
                except OverflowError:
                    raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "exp overflowed")
                if not all(math.isfinite(v) for v in vals):
                    raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "exp overflowed")
                out[ent] = vals
        return DistReading(target_frame, out)
    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown dist shift op: {type(op).__name__}")


def _apply_dist_proj(op: DistProjOp, reading: DistReading, target_frame: DistFrame) -> DistReading:
    if isinstance(op, MeanSummaryOp):
        if reading.frame.kind != "samples" or target_frame.kind != "mean_summary":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "MeanSummaryOp maps samples -> mean_summary")
        return DistReading(target_frame, {ent: (_mean(reading.samples(ent)),) for ent in target_frame.entities})
    if isinstance(op, SamplingNoiseProjOp):
        if reading.frame.kind != "samples" or target_frame.kind != "samples":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "SamplingNoiseProjOp maps samples -> samples")
        return DistReading(target_frame, {ent: reading.samples(ent) for ent in target_frame.entities})
    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown dist proj op: {type(op).__name__}")


def _eval_dist_probe(probe: DistProbe, reading: DistReading) -> object:
    eps = reading.frame.epsilon
    if isinstance(probe, MeanBeats):
        if probe.winner == probe.loser:
            raise Refusal("REFUSED_BAD_SCHEMA", "MeanBeats requires distinct entities")
        return (_mean(reading.samples(probe.winner)) - _mean(reading.samples(probe.loser))) > eps
    if isinstance(probe, MedianBeats):
        if reading.frame.kind != "samples":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "MedianBeats requires 'samples' frame")
        if probe.winner == probe.loser:
            raise Refusal("REFUSED_BAD_SCHEMA", "MedianBeats requires distinct entities")
        return (_quantile(reading.samples(probe.winner), 0.5) - _quantile(reading.samples(probe.loser), 0.5)) > eps
    if isinstance(probe, TailQuantileExceeds):
        if reading.frame.kind != "samples":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "TailQuantileExceeds requires 'samples' frame")
        return _quantile(reading.samples(probe.entity), probe.quantile) >= probe.bar - eps
    if isinstance(probe, StatisticallyBeats):
        if reading.frame.kind != "samples":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "StatisticallyBeats requires 'samples' frame")
        if probe.entity_a == probe.entity_b:
            raise Refusal("REFUSED_BAD_SCHEMA", "StatisticallyBeats requires distinct entities")
        sa, sb = reading.samples(probe.entity_a), reading.samples(probe.entity_b)
        p_val = _welch_p_value(sa, sb)
        diff = _mean(sa) - _mean(sb)
        if p_val <= reading.frame.alpha and abs(diff) > eps:
            return "A_BEATS_B" if diff > 0.0 else "B_BEATS_A"
        return "TIE_IN_NOISE"
    if isinstance(probe, PairedStatisticallyBeats):
        if reading.frame.kind != "samples":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "PairedStatisticallyBeats requires 'samples' frame")
        if probe.entity_a == probe.entity_b:
            raise Refusal("REFUSED_BAD_SCHEMA", "PairedStatisticallyBeats requires distinct entities")
        sa, sb = reading.samples(probe.entity_a), reading.samples(probe.entity_b)
        p_val = _mcnemar_exact_p_value(sa, sb)
        diff = _mean(sa) - _mean(sb)
        if p_val <= reading.frame.alpha and abs(diff) > eps:
            return "A_BEATS_B" if diff > 0.0 else "B_BEATS_A"
        return "TIE_IN_NOISE"
    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown dist probe: {type(probe).__name__}")


def _dist_diff(a: DistReading, b: DistReading) -> float:
    """Exact 1D Wasserstein-1 distance for sample frames; statistical residual for noisy comparison."""
    if a.frame.entities != b.frame.entities or a.frame.kind != b.frame.kind:
        return math.inf
    return max(_wasserstein_1d(a.samples(ent), b.samples(ent)) for ent in a.frame.entities)


class DistEngine(GraphKernel):
    """Probabilistic / distributional specialization of GraphKernel."""

    _FRAME_TYPE = DistFrame
    _READING_TYPE = DistReading
    _SHIFT_TYPE = DistShift
    _PROJ_TYPE = DistProjection
    _SPAN_TYPE = DistSpan

    def _validate_shift(self, shift: DistShift, f_src: DistFrame, f_tgt: DistFrame) -> None:
        if set(f_src.entities) != set(f_tgt.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", f"entity mismatch in DistShift '{shift.name}'")

    def _validate_span(self, span: DistSpan, fa: DistFrame, fb: DistFrame) -> None:
        if set(fa.entities) != set(fb.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", f"entity mismatch in DistSpan '{span.name}'")
        if fa.unit != fb.unit:
            raise Refusal("REFUSED_BAD_SCHEMA", f"unit mismatch in DistSpan: {fa.unit} != {fb.unit}")

    def _reverse_span(self, span: DistSpan) -> DistSpan:
        return DistSpan(f"{span.name}^-1", span.frame_b, span.frame_a, span.discards_b, span.discards_a)

    def _apply_shift(self, op: DistShiftOp, reading: DistReading, target_frame: DistFrame) -> DistReading:
        return _apply_dist_shift(op, reading, target_frame)

    def _apply_proj(self, op: DistProjOp, reading: DistReading, target_frame: DistFrame) -> DistReading:
        return _apply_dist_proj(op, reading, target_frame)

    def _eval_probe(self, probe: DistProbe, reading: DistReading) -> object:
        return _eval_dist_probe(probe, reading)

    def _diff(self, a: DistReading, b: DistReading) -> float:
        return _dist_diff(a, b)

    def compare_models_at(self, observed_frame: str, candidate_models: tuple[str, ...]) -> Verdict:
        """Override only for SamplingNoiseProjOp: two-sample W_1 permutation test at alpha."""
        if observed_frame not in self._readings:
            raise Refusal("REFUSED_UNKNOWN_FRAME", f"no reading in observed frame '{observed_frame}'")
        if not isinstance(candidate_models, (tuple, list)) or not candidate_models:
            raise Refusal("REFUSED_BAD_SCHEMA", "candidate_models must be non-empty and unique")
        if len(set(candidate_models)) != len(candidate_models):
            raise Refusal("REFUSED_BAD_SCHEMA", "candidate_models must not contain duplicates")

        obs = self._readings[observed_frame]
        if obs.frame.kind == "mean_summary":
            return super().compare_models_at(observed_frame, candidate_models)

        passing, residuals = [], {}
        for model in candidate_models:
            if (model, observed_frame) not in self._projections:
                raise Refusal("REFUSED_NO_PROJECTION", f"no DistProjection for {model} -> {observed_frame}")
            if model not in self._readings:
                raise Refusal("REFUSED_UNKNOWN_FRAME", f"no reading in '{model}'")
            proj = self._projections[(model, observed_frame)]
            pred = self._apply_proj(proj.op, self._readings[model], obs.frame)
            # Practical tolerance first: gaps within epsilon pass. Otherwise a
            # two-sample permutation test on W_1 decides whether the candidate
            # is distinguishable from the observed sample at the frame alpha.
            worst_gap = 0.0
            rejected = False
            for ent in obs.frame.entities:
                osamp, psamp = obs.samples(ent), pred.samples(ent)
                gap = _wasserstein_1d(psamp, osamp)
                if not math.isfinite(gap):
                    raise Refusal("REFUSED_DEGENERATE_GEOMETRY", "non-finite gap in compare_models_at")
                if gap > worst_gap:
                    worst_gap = gap
                if gap > obs.frame.epsilon and _w1_two_sample_p_value(psamp, osamp) <= obs.frame.alpha:
                    rejected = True
            residuals[model] = round(worst_gap, 6)
            if not rejected:
                passing.append(model)

        from kernel import _ENGINE_SEAL
        if not passing:
            return Verdict("PROJECTION_FAILED", {
                "at_frame": observed_frame, "alpha": obs.frame.alpha, "residuals": residuals,
            }, _seal=_ENGINE_SEAL)
        if len(passing) >= 2:
            return Verdict("UNDERDETERMINED", {
                "at_frame": observed_frame, "passing_models": tuple(passing),
                "alpha": obs.frame.alpha, "residuals": residuals,
            }, _seal=_ENGINE_SEAL)
        return Verdict("UNCONTESTED", {
            "at_frame": observed_frame, "sole_passing_model": passing[0],
            "alpha": obs.frame.alpha, "residuals": residuals,
        }, _seal=_ENGINE_SEAL)


# ---------------------------------------------------------------------------
# 3. Four-Stage Distributional Proof Runner (Zero Handwaving)
# ---------------------------------------------------------------------------

def _det_noisy_samples(mean: float, half_spread: float, n: int) -> tuple[float, ...]:
    """Deterministic zero-mean symmetric sample sequence around `mean` (reproducible, zero RNG flake)."""
    # Halton-like deterministic symmetric offsets in [-half_spread, +half_spread]
    return tuple(
        mean + half_spread * math.sin(2.0 * math.pi * (i + 0.5) / n) * (1.0 if i % 2 == 0 else -1.0)
        for i in range(n)
    )


def run_prob_proof() -> None:
    print("== Frontier 2: Probabilistic / Distributional Frames (Raw Samples, W_1, Sampling Noise)")
    eng = DistEngine()

    # --- Stage 1: Mean Summary is a LossyProjection (Tight vs. Bimodal Risky) ---
    f_tight = DistFrame("Model_Tight", "samples", ("Score",), "pts", epsilon=1e-6)
    f_risky = DistFrame("Model_Bimodal_Risky", "samples", ("Score",), "pts", epsilon=1e-6)
    f_mean = DistFrame("Observed_Mean_Only", "mean_summary", ("Score",), "pts", epsilon=1e-6)
    for fr in (f_tight, f_risky, f_mean):
        eng.register_frame(fr)
    eng.add_reading(DistReading(f_tight, {"Score": (49.0, 49.5, 50.0, 50.5, 51.0)}))
    eng.add_reading(DistReading(f_risky, {"Score": (0.0, 0.0, 50.0, 100.0, 100.0)}))
    eng.add_reading(DistReading(f_mean, {"Score": (50.0,)}))
    eng.register_projection(DistProjection("P_Tight", "Model_Tight", "Observed_Mean_Only", MeanSummaryOp(), discards=("variance", "tails")))
    eng.register_projection(DistProjection("P_Risky", "Model_Bimodal_Risky", "Observed_Mean_Only", MeanSummaryOp(), discards=("variance", "tails")))

    v1 = eng.compare_models_at("Observed_Mean_Only", ("Model_Tight", "Model_Bimodal_Risky"))
    print("\nStage 1 — Mean Summary as LossyProjection (Tight [49..51] vs Bimodal [0..100]):")
    print(f"  Observed_Mean_Only : {v1}")
    assert v1.kind == "UNDERDETERMINED"
    t_safe = eng.run_local(TailQuantileExceeds("Score", 0.10, 40.0), "Model_Tight")
    r_safe = eng.run_local(TailQuantileExceeds("Score", 0.10, 40.0), "Model_Bimodal_Risky")
    print(f"  10th-pct >= 40 pts : Tight={t_safe}, Bimodal_Risky={r_safe}")
    assert t_safe is True and r_safe is False

    # --- Stage 2: Paying for Certainty with Sample Size N (n=12 vs n=2000) ---
    f_ma = DistFrame("Theory_A_0.50", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
    f_mb = DistFrame("Theory_B_0.56", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
    f_obs_small = DistFrame("Obs_Small_N12", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
    f_obs_large = DistFrame("Obs_Large_N2000", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
    for fr in (f_ma, f_mb, f_obs_small, f_obs_large):
        eng.register_frame(fr)
    eng.add_reading(DistReading(f_ma, {"Y": _det_noisy_samples(0.50, 0.35, 200)}))
    eng.add_reading(DistReading(f_mb, {"Y": _det_noisy_samples(0.56, 0.35, 200)}))
    eng.add_reading(DistReading(f_obs_small, {"Y": _det_noisy_samples(0.50, 0.35, 12)}))
    eng.add_reading(DistReading(f_obs_large, {"Y": _det_noisy_samples(0.50, 0.35, 2000)}))
    for obs_name in ("Obs_Small_N12", "Obs_Large_N2000"):
        for m_name in ("Theory_A_0.50", "Theory_B_0.56"):
            eng.register_projection(DistProjection(
                f"P_{m_name}_{obs_name}", m_name, obs_name, SamplingNoiseProjOp(), discards=("unobserved_population",),
            ))

    v2_small = eng.compare_models_at("Obs_Small_N12", ("Theory_A_0.50", "Theory_B_0.56"))
    v2_large = eng.compare_models_at("Obs_Large_N2000", ("Theory_A_0.50", "Theory_B_0.56"))
    print("\nStage 2 — Statistical Resolution (Theory A=0.50 vs Theory B=0.56, alpha=0.05):")
    print(f"  At n=12   (noisy)  : {v2_small}")
    print(f"  At n=2000 (precise): {v2_large}")
    assert v2_small.kind == "UNDERDETERMINED"
    assert v2_large.kind == "UNCONTESTED" and v2_large.fields["sole_passing_model"] == "Theory_A_0.50"

    # --- Stage 3: Nonlinear Bijection Trap (Linear <-> Log Scale via W_1 Round-Trip!) ---
    f_lin = DistFrame("Linear_Scale", "samples", ("Skewed_A", "Steady_B"), "ms", epsilon=1e-6)
    f_log = DistFrame("Log_Scale", "samples", ("Skewed_A", "Steady_B"), "log_ms", epsilon=1e-6)
    eng.register_frame(f_lin)
    eng.register_frame(f_log)
    eng.add_reading(DistReading(f_lin, {
        "Skewed_A": (2.0, 2.0, 2.0, 2.0, 100.0),   # mean=21.6, median=2.0, geom_mean=4.37
        "Steady_B": (10.0, 10.0, 10.0, 10.0, 10.0),  # mean=10.0, median=10.0, geom_mean=10.0
    }))
    eng.register_shift(DistShift(
        "T_Linear_to_Log", "Linear_Scale", "Log_Scale",
        forward=LogExpDistShiftOp("log"), inverse=LogExpDistShiftOp("exp"),
    ))

    v3_mean = eng.evaluate_probe(MeanBeats("Skewed_A", "Steady_B"), "Linear_Scale")
    v3_med = eng.evaluate_probe(MedianBeats("Steady_B", "Skewed_A"), "Linear_Scale")
    print("\nStage 3 — Linear <-> Log Scale Bijection (Jensen's Inequality Trap):")
    print(f"  MeanBeats(Skewed_A, Steady_B)  : {v3_mean}")
    print(f"  MedianBeats(Steady_B, Skewed_A): {v3_med}")
    assert v3_mean.kind == "FRAME_ARTIFACT"
    assert v3_mean.fields["value_in_frame"] is True and v3_mean.fields["value_after_transform"] is False
    assert v3_med.kind == "INVARIANT_UNDER" and v3_med.fields["value_summary"] is True

    # --- Stage 4: Multi-Run Noisy EquivalenceSpan (Welch's t-test at alpha=0.05) ---
    f_st = DistFrame("MultiRun_Static", "samples", ("Model_X", "Model_Y", "Model_Z"), "pct", epsilon=1.0, alpha=0.05)
    f_pt = DistFrame("MultiRun_Perturbed", "samples", ("Model_X", "Model_Y", "Model_Z"), "pct", epsilon=1.0, alpha=0.05)
    eng.register_frame(f_st)
    eng.register_frame(f_pt)
    eng.add_reading(DistReading(f_st, {
        "Model_X": _det_noisy_samples(88.0, 4.0, 50),  # clearly > Y in static, collapses in perturbed
        "Model_Y": _det_noisy_samples(76.0, 4.0, 50),
        "Model_Z": _det_noisy_samples(96.0, 3.0, 50),  # clearly > Y in BOTH frames
    }))
    eng.add_reading(DistReading(f_pt, {
        "Model_X": _det_noisy_samples(22.0, 5.0, 50),
        "Model_Y": _det_noisy_samples(35.0, 5.0, 50),
        "Model_Z": _det_noisy_samples(78.0, 4.0, 50),
    }))
    eng.register_span(DistSpan("Span_NoOp_50Runs", "MultiRun_Static", "MultiRun_Perturbed",
                               discards_a=("perturbation_robustness",), discards_b=("static_shortcut",)))

    v4_flip = eng.evaluate_probe(StatisticallyBeats("Model_X", "Model_Y"), "MultiRun_Static")
    v4_inv = eng.evaluate_probe(StatisticallyBeats("Model_Z", "Model_Y"), "MultiRun_Static")
    print("\nStage 4 — Multi-Run Stochastic EquivalenceSpan (n=50 runs per model, alpha=0.05):")
    print(f"  StatisticallyBeats(X, Y): {v4_flip}")
    print(f"  StatisticallyBeats(Z, Y): {v4_inv}")
    assert v4_flip.kind == "FRAME_ARTIFACT"
    assert v4_flip.fields["value_in_frame"] == "A_BEATS_B" and v4_flip.fields["value_after_transform"] == "B_BEATS_A"
    assert v4_inv.kind == "INVARIANT_UNDER" and v4_inv.fields["value_summary"] == "A_BEATS_B"

    print("\nFRONTIER 2 VERIFIED: ALL 4 PROBABILISTIC STAGES PASSED WITH ZERO HANDWAVING.")


if __name__ == "__main__":
    run_prob_proof()
