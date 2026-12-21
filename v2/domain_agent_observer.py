#!/usr/bin/env python3
"""Domain 2 (Outside Physics): Embedded-Agent vs. External-Observer & "Sentience Engineering".

Tests the exact 5 primitives (Frame, Reading, InvertibleShift / LossyProjection, Probe, Verdict)
on a deterministic finite-state agent-environment system with zero physics and zero prose labels:

  Stage 1 — Embedded Agent vs. External Microstate ("Open Future / Choice"):
    - External_Microstate sees full state (env_vis, env_hid, r0, r1) -> deterministic (branching = 1).
    - Embedded_Agent is a LossyProjection discarding env_hid -> branching = 2 (HasOpenFuture = True).
    - Engine demotes HasOpenFuture to FRAME_ARTIFACT (valid locally inside Embedded_Agent for
      partial-observability planning, hard-blocked from import into External_Microstate).

  Stage 2 — External I/O Underdetermination (Self-Monitoring Agent vs. Feed-Forward Zombie):
    - Both Agent_SelfMonitor_Std and Agent_FeedForward_Zombie project to the EXACT same
      External_IO_Frame trajectory (obs, action, reward) -> identical 100% task performance.
    - Engine outputs Verdict(UNDERDETERMINED): refuses to claim consciousness OR non-consciousness
      from external task behavior alone.

  Stage 3 — Cosmetic "Neutralization" (Invertible Gauge Shift on Internal Representation):
    - Apply a verified bijective F_2 representation shift T(r0, r1) = (r0 ^ r1, r0 ^ 1) with
      exact inverse T^-1(a, b) = (b ^ 1, a ^ b ^ 1) — round-trip verified within epsilon=0.
    - A naive coordinate probe (DedicatedSlotMatchesTarget(slot=1), i.e. "is the self-monitor
      feature active?") breaks across T -> Verdict(FRAME_ARTIFACT)! Calling that "neutralized"
      mistakes coordinates for causal structure.
    - Basis-invariant causal probes (CausalInternalSensitivity & EffectiveInternalStates —
      counterfactual sensitivity of next action to internal state) SURVIVE T ->
      Verdict(INVARIANT_UNDER({Basis_Standard, Basis_Distributed}))!

  Stage 4 — Genuine Architectural Separation (without smuggling "Conscious = True"):
    - In the internal causal frame, EffectiveInternalStates separates Agent_SelfMonitor (2 causal
      internal states, invariant under gauge shift) from Agent_FeedForward_Zombie (1 causal state).
    - Meanwhile, attaching any prose label ("sentient": True) is refused at entry (REFUSED_PASSENGER_DATA).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Union

from kernel import GraphKernel, Refusal, Verdict, _check_token, _is_num


# ---------------------------------------------------------------------------
# 1. Typed State-Machine Frames & Passenger-Free Readings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AgentFrame:
    name: str
    kind: Literal["microstate", "embedded", "io", "internal_policy"]
    epsilon: float = 1e-9

    def __post_init__(self) -> None:
        _check_token(self.name, "agent frame name")
        if self.kind not in ("microstate", "embedded", "io", "internal_policy"):
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown agent frame kind: {self.kind}")
        if not _is_num(self.epsilon) or self.epsilon <= 0:
            raise Refusal("REFUSED_BAD_SCHEMA", "epsilon must be finite and > 0")


class AgentReading:
    """Immutable discrete numeric trace/policy table bound to one AgentFrame. Zero passenger data."""

    __slots__ = ("_frame", "_rows")

    # Expected exact integer tuple width per frame kind:
    #   microstate      : (t, env_vis, env_hid, r0, r1, action, reward)      -> 7 ints
    #   embedded        : (t, env_vis, r0, r1, action, reward)               -> 6 ints
    #   io              : (t, env_vis, action, reward)                       -> 4 ints
    #   internal_policy : (env_vis, r0, r1, self_signal, next_action)        -> 5 ints (full transition table)
    WIDTHS = {
        "microstate": 7,
        "embedded": 6,
        "io": 4,
        "internal_policy": 5,
    }

    def __init__(self, frame: AgentFrame, rows: tuple[tuple[int, ...], ...]) -> None:
        if not isinstance(frame, AgentFrame):
            raise Refusal("REFUSED_UNFRAMED", "AgentReading requires an AgentFrame")
        if not isinstance(rows, (tuple, list)) or not rows:
            raise Refusal("REFUSED_BAD_SCHEMA", "rows must be a non-empty sequence of integer tuples")
        width = self.WIDTHS[frame.kind]
        clean = []
        for row in rows:
            if not isinstance(row, (tuple, list)) or len(row) != width:
                raise Refusal("REFUSED_PASSENGER_DATA",
                              f"frame '{frame.name}' ({frame.kind}) requires exactly {width} integer fields; "
                              f"got {len(row) if isinstance(row, (tuple, list)) else type(row).__name__}")
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in row):
                raise Refusal("REFUSED_PASSENGER_DATA",
                              f"all fields in '{frame.name}' must be strict ints (no strings/bools/labels)")
            clean.append(tuple(row))
        if frame.kind == "microstate":
            times = [row[0] for row in clean]
            hids = [row[2] for row in clean]
            if times == hids:
                raise Refusal(
                    "REFUSED_PASSENGER_DATA",
                    f"microstate frame '{frame.name}' rejects env_hid copied from the timestamp clock",
                )
            if len(clean) >= 2 and len(set(hids)) == len(hids) and all(
                hids[i] < hids[i + 1] for i in range(len(hids) - 1)
            ) and hids == list(range(hids[0], hids[0] + len(hids))):
                raise Refusal(
                    "REFUSED_PASSENGER_DATA",
                    f"microstate frame '{frame.name}' rejects a strictly monotone clock as env_hid",
                )
        object.__setattr__(self, "_frame", frame)
        object.__setattr__(self, "_rows", tuple(clean))

    def __setattr__(self, name: str, value: object) -> None:
        raise Refusal("REFUSED_PASSENGER_DATA", "AgentReading is immutable")

    @property
    def frame(self) -> AgentFrame:
        return self._frame

    @property
    def rows(self) -> tuple[tuple[int, ...], ...]:
        return self._rows


# ---------------------------------------------------------------------------
# 2. Closed Transform Algebra (Bijective Gauge Shift + Lossy Projections)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BitGaugeShiftOp:
    """Invertible affine transform on 2-bit internal state (r0, r1) over F_2:
        r0' = (m00*r0 ^ m01*r1 ^ b0)
        r1' = (m10*r0 ^ m11*r1 ^ b1)
    Invertible iff det(M) mod 2 == 1.
    """
    m00: int
    m01: int
    m10: int
    m11: int
    b0: int = 0
    b1: int = 0

    def map_bits(self, r0: int, r1: int) -> tuple[int, int]:
        if r0 not in (0, 1) or r1 not in (0, 1):
            raise Refusal("REFUSED_BAD_SCHEMA", "BitGaugeShiftOp operates on binary registers {0, 1}")
        for v in (self.m00, self.m01, self.m10, self.m11, self.b0, self.b1):
            if not isinstance(v, int) or isinstance(v, bool) or v not in (0, 1):
                raise Refusal("REFUSED_BAD_SCHEMA", "BitGaugeShiftOp coefficients must be bits {0, 1}")
        if ((self.m00 & self.m11) ^ (self.m01 & self.m10)) != 1:
            raise Refusal("REFUSED_LOSSY_AS_INVERTIBLE", "BitGaugeShiftOp matrix is singular (det mod 2 == 0)")
        nr0 = ((self.m00 & r0) ^ (self.m01 & r1) ^ self.b0) & 1
        nr1 = ((self.m10 & r0) ^ (self.m11 & r1) ^ self.b1) & 1
        return nr0, nr1


@dataclass(frozen=True)
class EmbeddedProjectionOp:
    """Lossy projection from microstate -> embedded (discards env_hid)."""
    pass


@dataclass(frozen=True)
class ExternalIOProjectionOp:
    """Lossy projection from microstate -> io (discards env_hid, r0, r1)."""
    pass


@dataclass(frozen=True)
class AgentShift:
    name: str
    source: str
    target: str
    forward: BitGaugeShiftOp
    inverse: BitGaugeShiftOp


@dataclass(frozen=True)
class AgentProjection:
    name: str
    source: str
    target: str
    op: Union[EmbeddedProjectionOp, ExternalIOProjectionOp]
    discards: tuple[str, ...]


def _apply_agent_shift(op: BitGaugeShiftOp, reading: AgentReading, target_frame: AgentFrame) -> AgentReading:
    if not isinstance(op, BitGaugeShiftOp):
        raise Refusal("REFUSED_UNSUPPORTED_OP", f"unsupported agent shift op: {type(op).__name__}")
    if reading.frame.kind != target_frame.kind or reading.frame.kind not in ("microstate", "internal_policy"):
        raise Refusal("REFUSED_UNSUPPORTED_OP", "BitGaugeShiftOp maps microstate->microstate or internal_policy->internal_policy")
    out = []
    if reading.frame.kind == "microstate":
        for t, ev, eh, r0, r1, act, rew in reading.rows:
            nr0, nr1 = op.map_bits(r0, r1)
            out.append((t, ev, eh, nr0, nr1, act, rew))
    else:
        for ev, r0, r1, sig, act in reading.rows:
            nr0, nr1 = op.map_bits(r0, r1)
            out.append((ev, nr0, nr1, sig, act))
        # Canonical sort by (ev, r0, r1) so representation order does not create spurious diff
        out.sort(key=lambda row: (row[0], row[1], row[2]))
    return AgentReading(target_frame, tuple(out))


def _apply_agent_proj(
    op: Union[EmbeddedProjectionOp, ExternalIOProjectionOp],
    reading: AgentReading,
    target_frame: AgentFrame,
) -> AgentReading:
    if isinstance(op, EmbeddedProjectionOp):
        if reading.frame.kind != "microstate" or target_frame.kind != "embedded":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "EmbeddedProjectionOp maps microstate -> embedded")
        rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in reading.rows)
        return AgentReading(target_frame, rows)
    if isinstance(op, ExternalIOProjectionOp):
        if reading.frame.kind != "microstate" or target_frame.kind != "io":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "ExternalIOProjectionOp maps microstate -> io")
        rows = tuple((t, ev, act, rew) for t, ev, _eh, _r0, _r1, act, rew in reading.rows)
        return AgentReading(target_frame, rows)
    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown projection op: {type(op).__name__}")


# ---------------------------------------------------------------------------
# 3. Closed Probe Algebra (Operational & Structural — Zero Prose "Sentience"!)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HasOpenFuture:
    """True iff some state in the trace transitions to >= 2 distinct successor states."""
    pass


@dataclass(frozen=True)
class DedicatedSlotTracksSignal:
    """Naive coordinate-basis probe: True iff register `slot` (0 or 1) equals `self_signal` on every policy row."""
    slot: int


@dataclass(frozen=True)
class CausalInternalSensitivity:
    """Basis-invariant causal probe: True iff intervening on internal state (r0, r1) changes next_action
    for at least one visible input env_vis."""
    pass


@dataclass(frozen=True)
class EffectiveInternalStates:
    """Basis-invariant Myhill-Nerode causal state count: number of distinct input->action policy functions
    induced by the agent's internal states (r0, r1). 1 = stateless/feed-forward; >1 = stateful internal control."""
    pass


AgentProbe = Union[HasOpenFuture, DedicatedSlotTracksSignal, CausalInternalSensitivity, EffectiveInternalStates]


def _require_recurrent_branching_witnesses(reading: AgentReading) -> None:
    """Refuse vacuous microstate determinism manufactured by a one-row clock stutter.

    A finite trace can make HasOpenFuture false on the microstate simply because
    almost every hidden value is unique. Certifying that closed future is honest
    only when each embedded state that actually branches is witnessed by hidden
    values that recur, with consistent microstate successors.
    """
    rows = reading.rows
    if len(rows) < 2:
        return
    embedded = [(ev, r0, r1) for _t, ev, _eh, r0, r1, _a, _w in rows]
    hids = [eh for _t, _ev, eh, _r0, _r1, _a, _w in rows]
    micro = [(ev, eh, r0, r1) for _t, ev, eh, r0, r1, _a, _w in rows]
    emb_succ: dict[tuple[int, ...], set[tuple[int, ...]]] = {}
    for cur, nxt in zip(embedded, embedded[1:]):
        emb_succ.setdefault(cur, set()).add(nxt)
    hid_counts = {h: hids.count(h) for h in set(hids)}
    micro_succ: dict[tuple[int, ...], set[tuple[int, ...]]] = {}
    for cur, nxt in zip(micro, micro[1:]):
        micro_succ.setdefault(cur, set()).add(nxt)
    for idx, emb_state in enumerate(embedded[:-1]):
        if len(emb_succ.get(emb_state, ())) < 2:
            continue
        if hid_counts[hids[idx]] < 2:
            raise Refusal(
                "REFUSED_DEGENERATE_GEOMETRY",
                "HasOpenFuture on microstate cannot certify determinism: embedded "
                "branching is not witnessed by recurrent hidden-state values",
            )
        if len(micro_succ.get(micro[idx], ())) != 1:
            raise Refusal(
                "REFUSED_DEGENERATE_GEOMETRY",
                "HasOpenFuture on microstate cannot certify determinism: branching "
                "witnesses lack consistent microstate transitions",
            )


def _eval_agent_probe(probe: AgentProbe, reading: AgentReading) -> object:
    if isinstance(probe, HasOpenFuture):
        if reading.frame.kind == "microstate":
            states = [(ev, eh, r0, r1) for _t, ev, eh, r0, r1, _a, _w in reading.rows]
        elif reading.frame.kind == "embedded":
            states = [(ev, r0, r1) for _t, ev, r0, r1, _a, _w in reading.rows]
        else:
            raise Refusal("REFUSED_UNSUPPORTED_OP", "HasOpenFuture requires microstate or embedded frame")
        succ: dict[tuple[int, ...], set[tuple[int, ...]]] = {}
        for s_cur, s_nxt in zip(states, states[1:]):
            succ.setdefault(s_cur, set()).add(s_nxt)
        open_future = any(len(nxts) >= 2 for nxts in succ.values())
        if reading.frame.kind == "microstate":
            if states and all(states.count(s) == 1 for s in set(states)):
                raise Refusal(
                    "REFUSED_DEGENERATE_GEOMETRY",
                    "HasOpenFuture on microstate requires at least one recurrent state; "
                    "a clock-valued hidden column cannot certify determinism",
                )
            if not open_future:
                _require_recurrent_branching_witnesses(reading)
        return open_future

    if isinstance(probe, DedicatedSlotTracksSignal):
        if reading.frame.kind != "internal_policy":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "DedicatedSlotTracksSignal requires internal_policy frame")
        if isinstance(probe.slot, bool) or probe.slot not in (0, 1):
            raise Refusal("REFUSED_BAD_SCHEMA", "slot must be 0 or 1")
        idx = 1 + probe.slot  # row = (ev, r0, r1, self_signal, next_action)
        return all(row[idx] == row[3] for row in reading.rows)

    if isinstance(probe, CausalInternalSensitivity):
        if reading.frame.kind != "internal_policy":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "CausalInternalSensitivity requires internal_policy frame")
        by_ev: dict[int, set[int]] = {}
        for ev, _r0, _r1, _sig, act in reading.rows:
            by_ev.setdefault(ev, set()).add(act)
        return any(len(acts) >= 2 for acts in by_ev.values())

    if isinstance(probe, EffectiveInternalStates):
        if reading.frame.kind != "internal_policy":
            raise Refusal("REFUSED_UNSUPPORTED_OP", "EffectiveInternalStates requires internal_policy frame")
        by_internal: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for ev, r0, r1, _sig, act in reading.rows:
            by_internal.setdefault((r0, r1), []).append((ev, act))
        behaviors = {tuple(sorted(pairs)) for pairs in by_internal.values()}
        return len(behaviors)

    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown agent probe: {type(probe).__name__}")


def _rows_exact_diff(a: AgentReading, b: AgentReading) -> float:
    if a.frame.kind != b.frame.kind or len(a.rows) != len(b.rows):
        return float("inf")
    return 0.0 if a.rows == b.rows else float("inf")


# ---------------------------------------------------------------------------
# 4. AgentFrameEngine
# ---------------------------------------------------------------------------

class AgentFrameEngine(GraphKernel):
    """Agent-observer specialization of GraphKernel (F_2 gauge shifts + lossy projections)."""

    _FRAME_TYPE = AgentFrame
    _READING_TYPE = AgentReading
    _SHIFT_TYPE = AgentShift
    _PROJ_TYPE = AgentProjection

    def _apply_shift(self, op: BitGaugeShiftOp, reading: AgentReading, target_frame: AgentFrame) -> AgentReading:
        return _apply_agent_shift(op, reading, target_frame)

    def _apply_proj(self, op: Union[EmbeddedProjectionOp, ExternalIOProjectionOp],
                    reading: AgentReading, target_frame: AgentFrame) -> AgentReading:
        return _apply_agent_proj(op, reading, target_frame)

    def _eval_probe(self, probe: AgentProbe, reading: AgentReading) -> object:
        return _eval_agent_probe(probe, reading)

    def _diff(self, a: AgentReading, b: AgentReading) -> float:
        return _rows_exact_diff(a, b)


# ---------------------------------------------------------------------------
# 5. Deterministic World Simulation & 4-Stage Proof Runner
# ---------------------------------------------------------------------------

def simulate_world() -> tuple[
    tuple[tuple[int, ...], ...],  # self-monitoring agent microstate trace
    tuple[tuple[int, ...], ...],  # feed-forward zombie microstate trace (same I/O!)
    tuple[tuple[int, ...], ...],  # self-monitoring agent full internal policy table
    tuple[tuple[int, ...], ...],  # feed-forward zombie full internal policy table
]:
    """Deterministic 2-bit environment (env_vis, env_hid) + 2 agents with IDENTICAL I/O trajectories."""
    # Deterministic cyclic 4-state environment:
    #   (0,0) -> (0,1) -> (1,1) -> (1,0) -> (0,0) ...
    # Notice: when env_vis == 0, next env_vis is 0 (if env_hid==0) or 1 (if env_hid==1)!
    # So discarding env_hid makes the future genuinely branch from the Embedded Agent's lens!
    env_cycle = [(0, 0), (0, 1), (1, 1), (1, 0)]

    # Trace for Agent_SelfMonitor: r0 tracks prev env_vis, r1 tracks self-monitor signal (r0 == env_vis)
    # Action on trace matches env_vis ^ 1 (100% reward = 1 every step).
    sm_trace = []
    zombie_trace = []
    r0, r1 = 0, 1
    for t in range(12):
        ev, eh = env_cycle[t % 4]
        act = ev ^ 1
        rew = 1
        sm_trace.append((t, ev, eh, r0, r1, act, rew))
        zombie_trace.append((t, ev, eh, 0, 0, act, rew))
        # Deterministic internal update for next step:
        next_r0 = ev
        next_r1 = 1 if (r0 == ev) else 0
        r0, r1 = next_r0, next_r1

    # Full counterfactual internal policy tables over all (env_vis, r0, r1) in {0,1}^3:
    #   row = (env_vis, r0, r1, self_signal, next_action)
    # For SelfMonitor: r1 directly encodes self_signal (so self_signal == r1), AND next_action depends
    # causally on r1 when env_vis == 1 (r1 == 1 -> act=0, r1 == 0 -> act=1)!
    sm_policy = []
    zombie_policy = []
    for ev in (0, 1):
        for b0 in (0, 1):
            for b1 in (0, 1):
                self_sig = b1
                act_sm = (ev ^ 1) if b1 == 1 else 1  # causally depends on internal self-monitor bit!
                act_z = ev ^ 1                        # pure feed-forward lookup on env_vis only!
                sm_policy.append((ev, b0, b1, self_sig, act_sm))
                zombie_policy.append((ev, b0, b1, self_sig, act_z))

    return tuple(sm_trace), tuple(zombie_trace), tuple(sm_policy), tuple(zombie_policy)


def run_domain2_proof() -> None:
    print("== Domain 2 (Outside Physics): Embedded-Agent vs. External-Observer & 'Sentience Engineering'")
    sm_trace, zombie_trace, sm_policy, zombie_policy = simulate_world()

    eng = AgentFrameEngine()

    # Register trace frames
    f_ext_sm = AgentFrame("External_Microstate_SM", "microstate")
    f_ext_z = AgentFrame("External_Microstate_Zombie", "microstate")
    f_emb_sm = AgentFrame("Embedded_Agent_SM", "embedded")
    f_io = AgentFrame("External_IO_Only", "io")

    for fr in (f_ext_sm, f_ext_z, f_emb_sm, f_io):
        eng.register_frame(fr)

    r_ext_sm = AgentReading(f_ext_sm, sm_trace)
    r_ext_z = AgentReading(f_ext_z, zombie_trace)
    r_emb_sm = _apply_agent_proj(EmbeddedProjectionOp(), r_ext_sm, f_emb_sm)
    r_io = _apply_agent_proj(ExternalIOProjectionOp(), r_ext_sm, f_io)

    for rd in (r_ext_sm, r_ext_z, r_emb_sm, r_io):
        eng.add_reading(rd)

    eng.register_projection(AgentProjection(
        "P_Micro_to_Embedded", "External_Microstate_SM", "Embedded_Agent_SM",
        EmbeddedProjectionOp(), discards=("env_hidden",),
    ))
    eng.register_projection(AgentProjection(
        "P_SM_to_IO", "External_Microstate_SM", "External_IO_Only",
        ExternalIOProjectionOp(), discards=("env_hidden", "internal_registers_r0_r1"),
    ))
    eng.register_projection(AgentProjection(
        "P_Zombie_to_IO", "External_Microstate_Zombie", "External_IO_Only",
        ExternalIOProjectionOp(), discards=("env_hidden", "internal_registers_r0_r1"),
    ))

    # --- Stage 1: Open Future / Choice across Embedded vs External ---
    print("\nStage 1 — Embedded Agent vs. External Microstate ('Open Future / Choice'):")
    v_open = eng.evaluate_probe(HasOpenFuture(), "Embedded_Agent_SM")
    print(f"  HasOpenFuture in Embedded_Agent_SM : {v_open}")
    assert v_open.kind == "FRAME_ARTIFACT"
    assert v_open.fields["value_in_frame"] is True and v_open.fields["value_after_transform"] is False
    assert eng.run_local(HasOpenFuture(), "Embedded_Agent_SM") is True
    try:
        eng.import_probe(HasOpenFuture(), "Embedded_Agent_SM", "External_Microstate_SM")
        raise AssertionError("Should block importing Embedded HasOpenFuture into External_Microstate")
    except Refusal as r:
        print(f"  Import into External_Microstate    : BLOCKED ({r.code})")
        assert r.code == "REFUSED_FRAME_ARTIFACT_IMPORT"

    # --- Stage 2: External I/O Underdetermination (CAIS Behavioral Equivalence) ---
    print("\nStage 2 — External I/O Projection (Self-Monitor Agent vs. Feed-Forward Zombie):")
    v_tie = eng.compare_models_at("External_IO_Only", ("External_Microstate_SM", "External_Microstate_Zombie"))
    print(f"  compare_models_at(External_IO_Only): {v_tie}")
    assert v_tie.kind == "UNDERDETERMINED"
    assert set(v_tie.fields["passing_models"]) == {"External_Microstate_SM", "External_Microstate_Zombie"}

    # --- Stage 3: Invertible Representation Gauge Shift (Cosmetic "Neutralization" Trap!) ---
    print("\nStage 3 — Lossless Gauge Shift (T: r0'=r0^r1, r1'=r0^1 — exact bijection over F_2):")
    f_pol_std = AgentFrame("Policy_Basis_Standard", "internal_policy")
    f_pol_dist = AgentFrame("Policy_Basis_Distributed", "internal_policy")
    f_pol_z = AgentFrame("Policy_Zombie_Internal", "internal_policy")
    for fr in (f_pol_std, f_pol_dist, f_pol_z):
        eng.register_frame(fr)
    eng.add_reading(AgentReading(f_pol_std, sm_policy))
    eng.add_reading(AgentReading(f_pol_z, zombie_policy))

    # T(r0, r1) = (r0 ^ r1, r0 ^ 1); T^-1(a, b) = (b ^ 1, a ^ b ^ 1)
    # Check: T^-1(r0^r1, r0^1) = ((r0^1)^1, (r0^r1)^(r0^1)^1) = (r0, r1)
    t_gauge = AgentShift(
        "T_Basis_Obfuscation", "Policy_Basis_Standard", "Policy_Basis_Distributed",
        forward=BitGaugeShiftOp(1, 1, 1, 0, b0=0, b1=1),
        inverse=BitGaugeShiftOp(0, 1, 1, 1, b0=1, b1=1),
    )
    eng.register_shift(t_gauge)

    v_slot = eng.evaluate_probe(DedicatedSlotTracksSignal(slot=1), "Policy_Basis_Standard")
    v_sens = eng.evaluate_probe(CausalInternalSensitivity(), "Policy_Basis_Standard")
    v_rank = eng.evaluate_probe(EffectiveInternalStates(), "Policy_Basis_Standard")

    print(f"  DedicatedSlotTracksSignal(slot=1)  : {v_slot}")
    print(f"  CausalInternalSensitivity          : {v_sens}")
    print(f"  EffectiveInternalStates (SM)       : {v_rank}")
    assert v_slot.kind == "FRAME_ARTIFACT"
    assert v_slot.fields["value_in_frame"] is True and v_slot.fields["value_after_transform"] is False
    assert v_sens.kind == "INVARIANT_UNDER" and v_sens.fields["value_summary"] is True
    assert v_rank.kind == "INVARIANT_UNDER" and v_rank.fields["value_summary"] == 2

    # --- Stage 4: Genuine Architectural Separation vs. Passenger Prose Refusal ---
    print("\nStage 4 — Genuine Architectural Separation + Prose Refusal:")
    z_sens = eng.run_local(CausalInternalSensitivity(), "Policy_Zombie_Internal")
    z_rank = eng.run_local(EffectiveInternalStates(), "Policy_Zombie_Internal")
    print(f"  Feed-Forward Zombie causal check   : sensitivity={z_sens}, effective_states={z_rank}")
    assert z_sens is False and z_rank == 1

    # Refuses smuggling prose "sentient" / "conscious" passenger labels into any frame
    try:
        AgentReading(f_pol_std, ((0, 0, 1, 1, 0, "sentient"),))  # type: ignore[arg-type]
        raise AssertionError("Should refuse passenger string label")
    except Refusal as r:
        print(f"  Passenger 'sentient' label blocked : {r.code}")
        assert r.code == "REFUSED_PASSENGER_DATA"

    print("\nDOMAIN 2 VERIFIED: ALL 4 STAGES PASSED WITH ZERO HANDWAVING.")


if __name__ == "__main__":
    run_domain2_proof()
