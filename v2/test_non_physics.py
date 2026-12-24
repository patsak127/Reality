#!/usr/bin/env python3
"""Adversarial test suite for both non-physics domains:
  - Domain 1: domain_ai_eval.py (Apple GSM-Symbolic + Nov 2026 SWE-bench)
  - Domain 2: domain_agent_observer.py (Embedded vs External + CAIS Sentience Neutralization)
"""

from __future__ import annotations

import unittest

import domain_agent_observer as D2
import domain_ai_eval as D1
from frames import Refusal


class NonPhysicsAdversarialTest(unittest.TestCase):
    # --- Domain 1: AI Benchmark Evaluation ---

    def test_01_eval_refuses_passenger_label_and_non_numeric_scores(self) -> None:
        fr = D1.EvalFrame("BenchA", ("M1", "M2"), "pct", epsilon=0.5)
        with self.assertRaises(Refusal) as ctx1:
            D1.EvalReading(fr, {"M1": 90.0, "M2": 80.0, "agi_ready": True})  # type: ignore[dict-item]
        self.assertEqual(ctx1.exception.code, "REFUSED_PASSENGER_DATA")
        with self.assertRaises(Refusal) as ctx2:
            D1.EvalReading(fr, {"M1": "90.0", "M2": 80.0})  # type: ignore[dict-item]
        self.assertEqual(ctx2.exception.code, "REFUSED_PASSENGER_DATA")

    def test_02_eval_refuses_span_with_mismatched_entities_or_undisclosed_loss(self) -> None:
        eng = D1.EvalFrameEngine()
        fa = D1.EvalFrame("A", ("M1", "M2"), "pct", 0.5)
        fb = D1.EvalFrame("B", ("M1", "M3"), "pct", 0.5)  # mismatched entity M3!
        fc = D1.EvalFrame("C", ("M1", "M2"), "pct", 0.5)
        for f in (fa, fb, fc):
            eng.register_frame(f)
        eng.add_reading(D1.EvalReading(fa, {"M1": 90.0, "M2": 80.0}))
        eng.add_reading(D1.EvalReading(fb, {"M1": 50.0, "M3": 40.0}))
        eng.add_reading(D1.EvalReading(fc, {"M1": 50.0, "M2": 40.0}))

        with self.assertRaises(Refusal) as ctx1:
            eng.register_span(D1.EquivalenceSpan("BadEnt", "A", "B", ("x",), ("y",)))
        self.assertEqual(ctx1.exception.code, "REFUSED_BAD_SCHEMA")

        with self.assertRaises(Refusal) as ctx2:
            eng.register_span(D1.EquivalenceSpan("NoLoss", "A", "C", (), ("y",)))
        self.assertEqual(ctx2.exception.code, "REFUSED_UNDISCLOSED_LOSS")

    def test_03_eval_refuses_empty_task_suite_and_duplicate_span_or_reading_overwrite(self) -> None:
        eng = D1.EvalFrameEngine()
        fa = D1.EvalFrame("A", ("M1",), "pct", 0.5)
        fb = D1.EvalFrame("B", ("M1",), "pct", 0.5)
        eng.register_frame(fa)
        eng.register_frame(fb)
        eng.add_reading(D1.EvalReading(fa, {"M1": 90.0}))
        eng.add_reading(D1.EvalReading(fb, {"M1": 40.0}))

        with self.assertRaises(Refusal) as ctx1:
            eng.add_reading(D1.EvalReading(fa, {"M1": 90.1}))
        self.assertEqual(ctx1.exception.code, "REFUSED_READING_LOCKED")

        with self.assertRaises(Refusal) as ctx2:
            eng.register_span(D1.EquivalenceSpan(
                "EmptyTasks", "A", "B", ("x",), ("y",),
                perturbation=D1.NoOpPerturbation("NoOp", 3), sample_tasks=(),
            ))
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")

    def test_04_eval_real_gsm_and_swebench_proof_runs_cleanly(self) -> None:
        D1.run_domain1_proof()

    # --- Domain 2: Embedded-Agent vs. External-Observer ---

    def test_05_agent_refuses_singular_gauge_shift_even_when_register_zero(self) -> None:
        """A singular matrix (det mod 2 == 0) that drops r1 MUST be refused as lossy,
        even if r1 happens to be 0 in the current reading."""
        eng = D2.AgentFrameEngine()
        f1 = D2.AgentFrame("P1", "internal_policy")
        f2 = D2.AgentFrame("P2", "internal_policy")
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(D2.AgentReading(f1, ((0, 0, 0, 0, 1), (1, 1, 0, 0, 0))))
        singular = D2.BitGaugeShiftOp(1, 0, 1, 0)  # det = 0 mod 2!
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(D2.AgentShift("DropR1", "P1", "P2", singular, singular))
        self.assertEqual(ctx.exception.code, "REFUSED_LOSSY_AS_INVERTIBLE")

    def test_06_agent_refuses_broken_3_cycle_gauge_holonomy(self) -> None:
        _, _, sm_policy, _ = D2.simulate_world()
        eng = D2.AgentFrameEngine()
        for name in ("B0", "B1", "B2"):
            eng.register_frame(D2.AgentFrame(name, "internal_policy"))
        eng.add_reading(D2.AgentReading(D2.AgentFrame("B0", "internal_policy"), sm_policy))

        # Valid invertible shift T: (r0, r1) -> (r0^r1, r0^1), T^-1: (a, b) -> (b^1, a^b^1)
        t_fwd = D2.BitGaugeShiftOp(1, 1, 1, 0, b0=0, b1=1)
        t_inv = D2.BitGaugeShiftOp(0, 1, 1, 1, b0=1, b1=1)
        # Swap shift S: (r0, r1) -> (r1, r0), S^-1 = S
        swap = D2.BitGaugeShiftOp(0, 1, 1, 0)

        eng.register_shift(D2.AgentShift("E01", "B0", "B1", t_fwd, t_inv))
        eng.register_shift(D2.AgentShift("E12", "B1", "B2", swap, swap))
        # Closing B2 -> B0 with identity (instead of T^-1 o swap) violates 3-cycle holonomy!
        ident_op = D2.BitGaugeShiftOp(1, 0, 0, 1)
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(D2.AgentShift("BadClose", "B2", "B0", ident_op, ident_op))
        self.assertIn(ctx.exception.code, ("REFUSED_CYCLE_BROKEN", "REFUSED_READING_MISMATCH"))

    def test_07_agent_refuses_passenger_bool_or_string_sentience_labels(self) -> None:
        fr = D2.AgentFrame("Pol", "internal_policy")
        with self.assertRaises(Refusal) as ctx1:
            D2.AgentReading(fr, ((0, 0, 1, True, 0),))  # bool disguised as int!
        self.assertEqual(ctx1.exception.code, "REFUSED_PASSENGER_DATA")
        with self.assertRaises(Refusal) as ctx2:
            D2.AgentReading(fr, ((0, 0, 1, 1, 0, "conscious"),))  # type: ignore[arg-type]
        self.assertEqual(ctx2.exception.code, "REFUSED_PASSENGER_DATA")

    def test_08_agent_refuses_undisclosed_lossy_projection(self) -> None:
        eng = D2.AgentFrameEngine()
        eng.register_frame(D2.AgentFrame("M", "microstate"))
        eng.register_frame(D2.AgentFrame("IO", "io"))
        with self.assertRaises(Refusal) as ctx:
            eng.register_projection(D2.AgentProjection("Sneaky", "M", "IO", D2.ExternalIOProjectionOp(), discards=()))
        self.assertEqual(ctx.exception.code, "REFUSED_UNDISCLOSED_LOSS")

    def test_09_agent_full_4_stage_proof_runs_cleanly(self) -> None:
        D2.run_domain2_proof()



    def test_agent_exact_diff_ignores_large_epsilon_and_bool_slot(self) -> None:
        _, _, sm_policy, z_policy = D2.simulate_world()
        eng = D2.AgentFrameEngine()
        f1 = D2.AgentFrame("F1", "internal_policy", epsilon=10.0)
        f2 = D2.AgentFrame("F2", "internal_policy", epsilon=10.0)
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(D2.AgentReading(f1, sm_policy))
        eng.add_reading(D2.AgentReading(f2, z_policy))
        id_op = D2.BitGaugeShiftOp(1, 0, 0, 1, 0, 0)
        with self.assertRaises(Refusal) as cm:
            eng.register_shift(D2.AgentShift("FakeShift", "F1", "F2", id_op, id_op))
        self.assertEqual(cm.exception.code, "REFUSED_READING_MISMATCH")

        with self.assertRaises(Refusal) as cm2:
            eng.run_local(D2.DedicatedSlotTracksSignal(slot=True), "F1")  # type: ignore[arg-type]
        self.assertEqual(cm2.exception.code, "REFUSED_BAD_SCHEMA")

    def test_share_clears_bar_refuses_duplicate_entities(self) -> None:
        eng = D1.EvalFrameEngine()
        fr = D1.EvalFrame("Bench", ("low", "hi"), "pct", epsilon=0.5)
        eng.register_frame(fr)
        eng.add_reading(D1.EvalReading(fr, {"low": 10.0, "hi": 90.0}))
        self.assertIs(eng.run_local(D1.ShareClearsBar(("low", "hi"), 50.0, 0.75), "Bench"), False)
        with self.assertRaises(Refusal) as ctx:
            eng.run_local(D1.ShareClearsBar(("low", "hi", "hi", "hi"), 50.0, 0.75), "Bench")
        self.assertEqual(ctx.exception.code, "REFUSED_BAD_SCHEMA")

    def test_simulate_world_trace_matches_policy(self) -> None:
        sm_trace, zombie_trace, sm_policy, zombie_policy = D2.simulate_world()
        sm_act = {(ev, r0, r1): act for ev, r0, r1, _sig, act in sm_policy}
        z_act = {(ev, r0, r1): act for ev, r0, r1, _sig, act in zombie_policy}
        for _t, ev, _eh, r0, r1, act, _rew in sm_trace:
            self.assertEqual(act, sm_act[(ev, r0, r1)])
        for _t, ev, _eh, r0, r1, act, _rew in zombie_trace:
            self.assertEqual(act, z_act[(ev, r0, r1)])
        sm_io = tuple((t, ev, act, rew) for t, ev, _eh, _r0, _r1, act, rew in sm_trace)
        z_io = tuple((t, ev, act, rew) for t, ev, _eh, _r0, _r1, act, rew in zombie_trace)
        self.assertEqual(sm_io, z_io)

    def test_effective_internal_states_refuses_mismatched_ev_sets(self) -> None:
        fr = D2.AgentFrame("Pol", "internal_policy")
        reading = D2.AgentReading(fr, (
            (0, 0, 0, 0, 1),
            (1, 1, 1, 1, 0),
        ))
        with self.assertRaises(Refusal) as ctx:
            D2._eval_agent_probe(D2.EffectiveInternalStates(), reading)
        self.assertEqual(ctx.exception.code, "REFUSED_BAD_SCHEMA")


if __name__ == "__main__":
    unittest.main()
