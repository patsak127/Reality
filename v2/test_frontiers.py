#!/usr/bin/env python3
"""Adversarial test suite for Frontier 1 (expr_domain.py) and Frontier 2 (prob_domain.py)."""

from __future__ import annotations

import math
import random
import unittest

import expr_domain as EX
import prob_domain as PR
from kernel import Refusal


class FrontierAdversarialTest(unittest.TestCase):
    # --- Frontier 1: Closed Expression AST ---

    def test_01_expr_refuses_depth_bomb_and_undeclared_channel_and_lambda(self) -> None:
        eng = EX.ExprEngine()
        fr = EX.ExprFrame("F", ("x",), ("u",), 1e-6)
        eng.register_frame(fr)
        eng.add_reading(EX.ExprReading(fr, {"x": (1.0, 2.0)}))

        # Depth bomb > MAX_AST_DEPTH (16)
        deep: EX.Expr = EX.Var("x")
        for _ in range(20):
            deep = EX.UnaryOp("neg", deep)
        with self.assertRaises(Refusal) as ctx1:
            eng.evaluate_probe(EX.ExprProbe(deep), "F")
        self.assertEqual(ctx1.exception.code, "REFUSED_BAD_SCHEMA")

        # Undeclared channel
        with self.assertRaises(Refusal) as ctx2:
            eng.evaluate_probe(EX.ExprProbe(EX.Var("passenger")), "F")
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")

        # Arbitrary opaque Python lambda smuggled as Expr
        with self.assertRaises(Refusal) as ctx3:
            eng.evaluate_probe(EX.ExprProbe(lambda r: 1.0), "F")  # type: ignore[arg-type]
        self.assertEqual(ctx3.exception.code, "REFUSED_UNSUPPORTED_OP")

    def test_02_expr_refuses_degenerate_math_as_closed_refusal(self) -> None:
        eng = EX.ExprEngine()
        fr = EX.ExprFrame("F", ("x", "y"), ("u",), 1e-6)
        eng.register_frame(fr)
        eng.add_reading(EX.ExprReading(fr, {"x": (0.0, -4.0), "y": (0.0, 1.0)}))

        for bad_expr in (
            EX.BinOp("div", EX.Const(1.0), EX.Var("x")),
            EX.UnaryOp("sqrt", EX.Var("x")),
            EX.BinOp("atan2", EX.Var("x"), EX.Var("y")),
        ):
            with self.assertRaises(Refusal) as ctx:
                eng.evaluate_probe(EX.ExprProbe(bad_expr), "F")
            self.assertEqual(ctx.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

    def test_03_expr_refuses_dimension_dropping_shift_and_broken_3cycle(self) -> None:
        eng = EX.ExprEngine()
        f2 = EX.ExprFrame("D2", ("x", "y"), ("u",), 1e-6)
        f1 = EX.ExprFrame("D1", ("x",), ("u",), 1e-6)
        eng.register_frame(f2)
        eng.register_frame(f1)
        eng.add_reading(EX.ExprReading(f2, {"x": (1.0, 2.0), "y": (0.0, 0.0)}))
        with self.assertRaises(Refusal) as ctx1:
            eng.register_shift(EX.ExprShift(
                "DropY", "D2", "D1",
                forward=EX.ExprMapOp((("x", EX.Var("x")),)),
                inverse=EX.ExprMapOp((("x", EX.Var("x")), ("y", EX.Const(0.0)))),
            ))
        self.assertEqual(ctx1.exception.code, "REFUSED_LOSSY_AS_INVERTIBLE")

        # Broken 3-cycle in temperature scales
        fc = EX.ExprFrame("C", ("T",), ("C",), 1e-6)
        fk = EX.ExprFrame("K", ("T",), ("K",), 1e-6)
        ff = EX.ExprFrame("F", ("T",), ("F",), 1e-6)
        for fr in (fc, fk, ff):
            eng.register_frame(fr)
        eng.add_reading(EX.ExprReading(fc, {"T": (0.0, 100.0)}))
        eng.register_shift(EX.ExprShift(
            "CK", "C", "K",
            EX.ExprMapOp((("T", EX.BinOp("add", EX.Var("T"), EX.Const(273.15))),)),
            EX.ExprMapOp((("T", EX.BinOp("sub", EX.Var("T"), EX.Const(273.15))),)),
        ))
        eng.register_shift(EX.ExprShift(
            "CF", "C", "F",
            EX.ExprMapOp((("T", EX.BinOp("add", EX.BinOp("mul", EX.Const(1.8), EX.Var("T")), EX.Const(32.0))),)),
            EX.ExprMapOp((("T", EX.BinOp("div", EX.BinOp("sub", EX.Var("T"), EX.Const(32.0)), EX.Const(1.8))),)),
        ))
        # Cheated K->F offset (+32.5 instead of +32.0) breaks 3-cycle!
        with self.assertRaises(Refusal) as ctx2:
            eng.register_shift(EX.ExprShift(
                "KF_cheat", "K", "F",
                EX.ExprMapOp((("T", EX.BinOp("add", EX.BinOp("mul", EX.Const(1.8), EX.BinOp("sub", EX.Var("T"), EX.Const(273.15))), EX.Const(32.5))),)),
                EX.ExprMapOp((("T", EX.BinOp("add", EX.BinOp("div", EX.BinOp("sub", EX.Var("T"), EX.Const(32.5)), EX.Const(1.8)), EX.Const(273.15))),)),
            ))
        self.assertIn(ctx2.exception.code, ("REFUSED_CYCLE_BROKEN", "REFUSED_READING_MISMATCH"))

    def test_04_expr_full_proof_runs_cleanly(self) -> None:
        EX.run_expr_proof()

    # --- Frontier 2: Probabilistic / Distributional Frames ---

    def test_05_prob_refuses_single_point_fake_distribution_and_bad_alpha(self) -> None:
        fr = PR.DistFrame("S", "samples", ("M",), "pct", epsilon=0.1, alpha=0.05)
        with self.assertRaises(Refusal) as ctx1:
            PR.DistReading(fr, {"M": (87.0,)})  # only 1 point — not a sample distribution!
        self.assertEqual(ctx1.exception.code, "REFUSED_PASSENGER_DATA")

        with self.assertRaises(Refusal) as ctx2:
            PR.DistFrame("BadAlpha", "samples", ("M",), "pct", epsilon=0.1, alpha=0.8)
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")

    def test_06_prob_refuses_log_on_nonpositive_and_broken_w1_roundtrip(self) -> None:
        eng = PR.DistEngine()
        f1 = PR.DistFrame("A", "samples", ("X",), "u", epsilon=1e-6)
        f2 = PR.DistFrame("B", "samples", ("X",), "u", epsilon=1e-6)
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(PR.DistReading(f1, {"X": (0.0, 1.0, 2.0)}))

        with self.assertRaises(Refusal) as ctx1:
            eng.register_shift(PR.DistShift("BadLog", "A", "B", PR.LogExpDistShiftOp("log"), PR.LogExpDistShiftOp("exp")))
        self.assertEqual(ctx1.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

        with self.assertRaises(Refusal) as ctx2:
            eng.register_shift(PR.DistShift("BadAff", "A", "B", PR.AffineDistShiftOp(2.0, 1.0), PR.AffineDistShiftOp(0.4, -0.5)))
        self.assertEqual(ctx2.exception.code, "REFUSED_ROUNDTRIP_FAILED")

    def test_07_prob_refuses_certifying_noise_as_statistical_win(self) -> None:
        eng = PR.DistEngine()
        f = PR.DistFrame("Noisy", "samples", ("A", "B"), "pct", epsilon=0.5, alpha=0.05)
        eng.register_frame(f)
        # Tiny 2% mean gap buried inside ±25% spread on n=8 samples -> MUST report TIE_IN_NOISE!
        eng.add_reading(PR.DistReading(f, {
            "A": PR._det_noisy_samples(72.0, 25.0, 8),
            "B": PR._det_noisy_samples(70.0, 25.0, 8),
        }))
        res = eng.run_local(PR.StatisticallyBeats("A", "B"), "Noisy")
        self.assertEqual(res, "TIE_IN_NOISE")

    def test_08_prob_refuses_undisclosed_mean_projection_loss(self) -> None:
        eng = PR.DistEngine()
        eng.register_frame(PR.DistFrame("S", "samples", ("X",), "u", epsilon=1e-6))
        eng.register_frame(PR.DistFrame("M", "mean_summary", ("X",), "u", epsilon=1e-6))
        with self.assertRaises(Refusal) as ctx:
            eng.register_projection(PR.DistProjection("SneakyMean", "S", "M", PR.MeanSummaryOp(), discards=()))
        self.assertEqual(ctx.exception.code, "REFUSED_UNDISCLOSED_LOSS")

    def test_09_prob_full_4_stage_proof_runs_cleanly(self) -> None:
        PR.run_prob_proof()

    def test_10_hardening_float_overflow_and_z_crit_precision_refusals(self) -> None:
        fe = EX.ExprFrame("EO", ("x",), ("u",), 1e-6)
        re_big = EX.ExprReading(fe, {"x": (1e308, 1e308)})
        with self.assertRaises(Refusal) as ctx1:
            EX._eval_expr_probe(EX.ExprProbe(EX.Var("x"), reducer="mean"), re_big)
        self.assertEqual(ctx1.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

        with self.assertRaises(Refusal) as ctx2:
            PR._two_sided_z_crit(1e-30)
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")

        # 1e200 spread now computes cleanly via math.hypot without OverflowError
        pe = PR.DistEngine()
        fo = PR.DistFrame("Obs", "samples", ("X",), "u", epsilon=1e-6)
        fm = PR.DistFrame("M1", "samples", ("X",), "u", epsilon=1e-6)
        pe.register_frame(fo)
        pe.register_frame(fm)
        pe.add_reading(PR.DistReading(fo, {"X": (-1e200, 1e200)}))
        pe.add_reading(PR.DistReading(fm, {"X": (0.0, 0.0)}))
        pe.register_projection(PR.DistProjection("P1", "M1", "Obs", PR.SamplingNoiseProjOp(), discards=("pop",)))
        v = pe.compare_models_at("Obs", ("M1",))
        self.assertEqual(v.kind, "UNCONTESTED")

        # 1e308 vs -1e154 overflows deviation/band -> closed REFUSED_DEGENERATE_GEOMETRY
        pe2 = PR.DistEngine()
        fo2 = PR.DistFrame("Obs2", "samples", ("X",), "u", epsilon=1e-6)
        fm2 = PR.DistFrame("M2", "samples", ("X",), "u", epsilon=1e-6)
        pe2.register_frame(fo2)
        pe2.register_frame(fm2)
        pe2.add_reading(PR.DistReading(fo2, {"X": (-1e154, 1e154)}))
        pe2.add_reading(PR.DistReading(fm2, {"X": (1e308, 1e308)}))
        pe2.register_projection(PR.DistProjection("P2", "M2", "Obs2", PR.SamplingNoiseProjOp(), discards=("pop",)))
        with self.assertRaises(Refusal) as ctx3:
            pe2.compare_models_at("Obs2", ("M2",))
        self.assertEqual(ctx3.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

    def test_11_wasserstein_equal_n_refuses_nonfinite_distance(self) -> None:
        with self.assertRaises(Refusal) as ctx:
            PR._wasserstein_1d((-1e308, -1e308), (1e308, 1e308))
        self.assertEqual(ctx.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

    def test_12_w1_permutation_null_rejection_respects_alpha(self) -> None:
        rng = random.Random(7)

        def t3(r: random.Random) -> float:
            z = r.gauss(0.0, 1.0)
            chi = sum(r.gauss(0.0, 1.0) ** 2 for _ in range(3))
            return z / math.sqrt(chi / 3.0)

        def reject_rate(sampler, trials: int = 240, n: int = 24, alpha: float = 0.05) -> float:
            rejected = 0
            for _ in range(trials):
                a = tuple(sampler(rng) for _ in range(n))
                b = tuple(sampler(rng) for _ in range(n))
                if PR._w1_two_sample_p_value(a, b) <= alpha:
                    rejected += 1
            return rejected / trials

        self.assertLessEqual(reject_rate(lambda r: r.gauss(0.0, 1.0)), 0.08)
        self.assertLessEqual(reject_rate(lambda r: r.expovariate(1.0)), 0.08)
        self.assertLessEqual(reject_rate(t3), 0.08)
        p_same = PR._w1_two_sample_p_value((0.0, 1.0, 2.0, 3.0), (0.0, 1.0, 2.0, 3.0))
        self.assertEqual(p_same, 1.0)
        self.assertEqual(
            PR._w1_two_sample_p_value((0.0, 1.0, 2.0), (3.0, 4.0, 5.0)),
            PR._w1_two_sample_p_value((0.0, 1.0, 2.0), (3.0, 4.0, 5.0)),
        )


if __name__ == "__main__":
    unittest.main()
