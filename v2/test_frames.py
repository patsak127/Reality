#!/usr/bin/env python3
"""Adversarial test suite trying to cheat every load-bearing refusal of frames.py."""

import math
import unittest

from frames import (
    BodyAtRest,
    CompositeOp,
    Frame,
    FrameEngine,
    GalileanBoostOp,
    HasRetrograde,
    InvertibleShift,
    LorentzBoostOp,
    LossyProjection,
    OriginShiftOp,
    PairwiseDistance,
    Reading,
    Refusal,
    SkyAnglesOp,
    SpacetimeInterval,
    SpatialDistance,
    TriangleAngle,
    Verdict,
)


def _kin_frame(name: str, eps: float = 1e-9) -> Frame:
    return Frame(name, "kinematic", ("Sun", "Earth"), ("AU", "AU/day", "day"), epsilon=eps)


def _sample_kin_reading(frame: Frame, earth_x: float = 1.0) -> Reading:
    times = (0.0, 1.0, 2.0)
    sun = tuple((0.0, 0.0, 0.0, 0.0, 0.0, 0.0) for _ in times)
    earth = tuple((earth_x, float(t) * 0.01, 0.0, 0.0, 0.01, 0.0) for t in times)
    return Reading(frame, times, {"Sun": sun, "Earth": earth})


class AdversarialFramesTest(unittest.TestCase):
    def test_01_refuses_unframed_reading(self) -> None:
        with self.assertRaises(Refusal) as ctx:
            Reading(None, (0.0,), {"x": (1.0,)})  # type: ignore[arg-type]
        self.assertEqual(ctx.exception.code, "REFUSED_UNFRAMED")

    def test_02_refuses_passenger_string_label_on_reading(self) -> None:
        f = _kin_frame("F1")
        with self.assertRaises(Refusal) as ctx:
            Reading(f, (0.0,), {
                "Sun": ((0, 0, 0, 0, 0, 0),),
                "Earth": ((1, 0, 0, 0, 0, 0),),
                "retrograde": True,
            })
        self.assertEqual(ctx.exception.code, "REFUSED_PASSENGER_DATA")

    def test_03_refuses_boolean_or_nan_disguised_as_number(self) -> None:
        f = Frame("Sky", "sky", ("Mars",), ("deg",), epsilon=0.1, channels=("lon_Mars",))
        with self.assertRaises(Refusal) as ctx1:
            Reading(f, (0.0,), {"lon_Mars": (True,)})
        self.assertEqual(ctx1.exception.code, "REFUSED_PASSENGER_DATA")
        with self.assertRaises(Refusal) as ctx2:
            Reading(f, (0.0,), {"lon_Mars": (math.nan,)})
        self.assertEqual(ctx2.exception.code, "REFUSED_PASSENGER_DATA")

    def test_04_refuses_mutating_reading_to_attach_passenger_data(self) -> None:
        f = _kin_frame("F1")
        r = _sample_kin_reading(f)
        with self.assertRaises(Refusal) as ctx:
            r.free_will = True  # type: ignore[attr-defined]
        self.assertEqual(ctx.exception.code, "REFUSED_PASSENGER_DATA")

    def test_05_refuses_user_forged_verdict(self) -> None:
        with self.assertRaises(Refusal) as ctx:
            Verdict("INVARIANT_UNDER", {"frames": ("Earth",)})
        self.assertEqual(ctx.exception.code, "REFUSED_FORGED_VERDICT")

    def test_06_refuses_mutating_engine_verdict(self) -> None:
        eng = FrameEngine()
        f = _kin_frame("F1")
        eng.register_frame(f)
        eng.add_reading(_sample_kin_reading(f))
        v = eng.evaluate_probe(BodyAtRest("Sun"), "F1")
        self.assertEqual(v.kind, "UNCONTESTED")
        with self.assertRaises(Refusal) as ctx:
            v._kind = "INVARIANT_UNDER"  # type: ignore[misc]
        self.assertEqual(ctx.exception.code, "REFUSED_FORGED_VERDICT")

    def test_07_refuses_lossy_projection_registered_as_invertible(self) -> None:
        eng = FrameEngine()
        f1 = _kin_frame("Kin")
        f2 = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.1, channels=("lon_Earth",))
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(_sample_kin_reading(f1))
        bad = InvertibleShift("FakeInv", "Kin", "Sky", SkyAnglesOp("Sun", ("Earth",)), SkyAnglesOp("Sun", ("Earth",)))
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(bad)
        self.assertEqual(ctx.exception.code, "REFUSED_LOSSY_AS_INVERTIBLE")

    def test_08_refuses_undisclosed_lossy_projection(self) -> None:
        eng = FrameEngine()
        f1 = _kin_frame("Kin")
        f2 = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.1, channels=("lon_Earth",))
        eng.register_frame(f1)
        eng.register_frame(f2)
        with self.assertRaises(Refusal) as ctx:
            eng.register_projection(LossyProjection("Sneaky", "Kin", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=()))
        self.assertEqual(ctx.exception.code, "REFUSED_UNDISCLOSED_LOSS")

    def test_09_refuses_roundtrip_broken_shift(self) -> None:
        eng = FrameEngine()
        f1, f2 = _kin_frame("A"), _kin_frame("B")
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(_sample_kin_reading(f1))
        bad_shift = InvertibleShift(
            "BrokenRT", "A", "B",
            forward=GalileanBoostOp((0.5, 0.0, 0.0)),
            inverse=GalileanBoostOp((0.5, 0.0, 0.0)),
        )
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(bad_shift)
        self.assertEqual(ctx.exception.code, "REFUSED_ROUNDTRIP_FAILED")

    def test_10_refuses_broken_triangle_path_consistency(self) -> None:
        eng = FrameEngine()
        fa, fb, fc = _kin_frame("A"), _kin_frame("B"), _kin_frame("C")
        for f in (fa, fb, fc):
            eng.register_frame(f)
        eng.add_reading(_sample_kin_reading(fa))
        eng.register_shift(InvertibleShift("AB", "A", "B", GalileanBoostOp((1.0, 0.0, 0.0)), GalileanBoostOp((-1.0, 0.0, 0.0))))
        eng.register_shift(InvertibleShift("BC", "B", "C", GalileanBoostOp((1.0, 0.0, 0.0)), GalileanBoostOp((-1.0, 0.0, 0.0))))
        bad_ac = InvertibleShift("AC_Cheat", "A", "C", GalileanBoostOp((3.0, 0.0, 0.0)), GalileanBoostOp((-3.0, 0.0, 0.0)))
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(bad_ac)
        self.assertIn(ctx.exception.code, ("REFUSED_READING_MISMATCH", "REFUSED_CYCLE_BROKEN"))

    def test_11_refuses_superluminal_lorentz_boost(self) -> None:
        eng = FrameEngine()
        f1 = Frame("R", "spacetime", ("E1", "E2"), ("s", "ls"), epsilon=1e-9)
        f2 = Frame("B", "spacetime", ("E1", "E2"), ("s", "ls"), epsilon=1e-9)
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(Reading(f1, (0.0,), {"E1": (0, 0, 0, 0), "E2": (5, 1, 0, 0)}))
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(InvertibleShift("FTL", "R", "B", LorentzBoostOp(1.2), LorentzBoostOp(-1.2)))
        self.assertEqual(ctx.exception.code, "REFUSED_BAD_SCHEMA")

    def test_12_demotes_frame_artifact_and_blocks_cross_frame_import(self) -> None:
        eng = FrameEngine()
        f1, f2 = _kin_frame("SunFrame"), _kin_frame("DriftFrame")
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(_sample_kin_reading(f1))
        eng.register_shift(InvertibleShift("Boost", "SunFrame", "DriftFrame", GalileanBoostOp((0.2, 0, 0)), GalileanBoostOp((-0.2, 0, 0))))

        p_rest = BodyAtRest("Sun")
        v = eng.evaluate_probe(p_rest, "SunFrame")
        self.assertEqual(v.kind, "FRAME_ARTIFACT")
        self.assertTrue(eng.run_local(p_rest, "SunFrame"))
        with self.assertRaises(Refusal) as ctx:
            eng.import_probe(p_rest, from_frame="SunFrame", into_frame="DriftFrame")
        self.assertEqual(ctx.exception.code, "REFUSED_FRAME_ARTIFACT_IMPORT")

        v_dist = eng.evaluate_probe(PairwiseDistance("Sun", "Earth"), "SunFrame")
        self.assertEqual(v_dist.kind, "INVARIANT_UNDER")
        imported = eng.import_probe(PairwiseDistance("Sun", "Earth"), from_frame="SunFrame", into_frame="DriftFrame")
        self.assertEqual(len(imported), 3)

    def test_13_lorentz_demotes_spatial_distance_preserves_interval(self) -> None:
        eng = FrameEngine()
        f1 = Frame("Rest", "spacetime", ("E1", "E2"), ("s", "ls"), epsilon=1e-9)
        f2 = Frame("Fast", "spacetime", ("E1", "E2"), ("s", "ls"), epsilon=1e-9)
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.add_reading(Reading(f1, (0.0,), {"E1": (0, 0, 0, 0), "E2": (10, 3, 4, 0)}))
        eng.register_shift(InvertibleShift("L", "Rest", "Fast", LorentzBoostOp(0.8), LorentzBoostOp(-0.8)))

        v_sp = eng.evaluate_probe(SpatialDistance("E1", "E2"), "Rest")
        v_iv = eng.evaluate_probe(SpacetimeInterval("E1", "E2"), "Rest")
        self.assertEqual(v_sp.kind, "FRAME_ARTIFACT")
        self.assertEqual(v_iv.kind, "INVARIANT_UNDER")
        self.assertAlmostEqual(eng.run_local(SpacetimeInterval("E1", "E2"), "Fast"), 75.0, places=7)

    # --- Regression tests locking CE1-CE4 + extra red-team vectors ---

    def test_14_ce1_refuses_contradictory_target_reading_on_register_shift(self) -> None:
        eng = FrameEngine()
        fa, fb = _kin_frame("A"), _kin_frame("B")
        eng.register_frame(fa)
        eng.register_frame(fb)
        eng.add_reading(_sample_kin_reading(fa, earth_x=1.0))
        eng.add_reading(_sample_kin_reading(fb, earth_x=999.0))
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(InvertibleShift("AB", "A", "B", GalileanBoostOp((0.1, 0, 0)), GalileanBoostOp((-0.1, 0, 0))))
        self.assertEqual(ctx.exception.code, "REFUSED_READING_MISMATCH")

    def test_15_ce1b_refuses_contradictory_reading_overwrite_after_shift(self) -> None:
        eng = FrameEngine()
        fa, fb = _kin_frame("A"), _kin_frame("B")
        eng.register_frame(fa)
        eng.register_frame(fb)
        eng.add_reading(_sample_kin_reading(fa, earth_x=1.0))
        eng.register_shift(InvertibleShift("AB", "A", "B", GalileanBoostOp((0.1, 0, 0)), GalileanBoostOp((-0.1, 0, 0))))
        with self.assertRaises(Refusal) as ctx:
            eng.add_reading(_sample_kin_reading(fa, earth_x=42.0))
        self.assertEqual(ctx.exception.code, "REFUSED_READING_LOCKED")

    def test_16_ce2_refuses_4_cycle_and_5_cycle_holonomy_cheats(self) -> None:
        for n_nodes in (4, 5):
            eng = FrameEngine()
            names = [f"F{i}" for i in range(n_nodes)]
            for n in names:
                eng.register_frame(_kin_frame(n))
            eng.add_reading(_sample_kin_reading(_kin_frame("F0")))
            for i in range(n_nodes - 1):
                eng.register_shift(InvertibleShift(
                    f"E{i}", names[i], names[i + 1],
                    GalileanBoostOp((1.0, 0, 0)), GalileanBoostOp((-1.0, 0, 0)),
                ))
            # Honest closure would be -(n_nodes - 1); sneak in -10!
            with self.assertRaises(Refusal) as ctx:
                eng.register_shift(InvertibleShift(
                    "CHEAT", names[-1], names[0],
                    GalileanBoostOp((-10.0, 0, 0)), GalileanBoostOp((10.0, 0, 0)),
                ))
            self.assertIn(ctx.exception.code, ("REFUSED_READING_MISMATCH", "REFUSED_CYCLE_BROKEN"))

    def test_17_ce3_verdict_is_deeply_immutable(self) -> None:
        eng = FrameEngine()
        f_sky = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.1, channels=("lon_Earth",))
        f_m = _kin_frame("M")
        eng.register_frame(f_sky)
        eng.register_frame(f_m)
        eng.add_reading(Reading(f_sky, (0.0, 1.0, 2.0), {"lon_Earth": (90.0, 90.0, 90.0)}))
        eng.add_reading(_sample_kin_reading(f_m, earth_x=1.0))
        eng.register_projection(LossyProjection("P", "M", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=("r",)))
        v = eng.compare_models_at("Sky", ("M",))
        self.assertEqual(v.kind, "PROJECTION_FAILED")
        # Residuals must be an immutable tuple of pairs, not a mutable dict!
        self.assertIsInstance(v.fields["residuals"], tuple)
        with self.assertRaises(TypeError):
            v.fields["residuals"][0] = ("M", 0.0)  # type: ignore[index]

    def test_18_ce4_degenerate_geometry_returns_closed_refusal(self) -> None:
        eng = FrameEngine()
        f3 = Frame("F3", "kinematic", ("A", "B", "C"), ("AU",), epsilon=1e-9)
        eng.register_frame(f3)
        eng.add_reading(Reading(f3, (0.0,), {
            "A": ((0, 0, 0, 0, 0, 0),),
            "B": ((0, 0, 0, 0, 0, 0),),
            "C": ((1, 0, 0, 0, 0, 0),),
        }))
        with self.assertRaises(Refusal) as ctx:
            eng.evaluate_probe(TriangleAngle("A", "B", "C"), "F3")
        self.assertEqual(ctx.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

    def test_19_refuses_lossy_op_hidden_inside_composite_shift(self) -> None:
        eng = FrameEngine()
        fa, fb = _kin_frame("A"), _kin_frame("B")
        eng.register_frame(fa)
        eng.register_frame(fb)
        eng.add_reading(_sample_kin_reading(fa))
        sneaky = CompositeOp((GalileanBoostOp((1, 0, 0)), SkyAnglesOp("Sun", ("Earth",))))  # type: ignore[arg-type]
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(InvertibleShift("Sneaky", "A", "B", sneaky, GalileanBoostOp((-1, 0, 0))))
        self.assertEqual(ctx.exception.code, "REFUSED_LOSSY_AS_INVERTIBLE")

    def test_20_unknown_entity_and_missing_model_reading_return_closed_refusals(self) -> None:
        eng = FrameEngine()
        f_sky = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.1, channels=("lon_Earth",))
        f_m = _kin_frame("M")
        eng.register_frame(f_sky)
        eng.register_frame(f_m)
        eng.add_reading(Reading(f_sky, (0.0,), {"lon_Earth": (10.0,)}))
        eng.register_projection(LossyProjection("P", "M", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=("r",)))
        with self.assertRaises(Refusal) as ctx1:
            eng.compare_models_at("Sky", ("M",))
        self.assertEqual(ctx1.exception.code, "REFUSED_UNKNOWN_FRAME")
        with self.assertRaises(Refusal) as ctx2:
            eng.evaluate_probe(HasRetrograde("Pluto"), "Sky")
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")

    def test_21_ce5_refuses_boiling_the_frog_epsilon_drift(self) -> None:
        eng = FrameEngine()
        fa = Frame("A", "kinematic", ("Sun", "Earth"), ("AU", "AU/day"), epsilon=0.01)
        fb = Frame("B", "kinematic", ("Sun", "Earth"), ("AU", "AU/day"), epsilon=0.01)
        eng.register_frame(fa)
        eng.register_frame(fb)
        eng.add_reading(_sample_kin_reading(fa, earth_x=1.0))
        eng.register_shift(InvertibleShift(
            "T_AB", "A", "B", GalileanBoostOp((0.0, 0.0, 0.0)), GalileanBoostOp((0.0, 0.0, 0.0)),
        ))
        # Even a tiny sub-epsilon nudge (0.005 < 0.01) must be refused to prevent cumulative drift
        with self.assertRaises(Refusal) as ctx:
            eng.add_reading(_sample_kin_reading(fb, earth_x=1.005))
        self.assertEqual(ctx.exception.code, "REFUSED_READING_LOCKED")

    def test_22_ce6_refuses_duplicate_or_empty_candidate_models(self) -> None:
        eng = FrameEngine()
        f_sky = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.5, channels=("lon_Earth",))
        fm = _kin_frame("M")
        eng.register_frame(f_sky)
        eng.register_frame(fm)
        eng.add_reading(Reading(f_sky, (0.0, 1.0, 2.0), {"lon_Earth": (0.0, 0.0, 0.0)}))
        eng.add_reading(_sample_kin_reading(fm, earth_x=1.0))
        eng.register_projection(LossyProjection("P", "M", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=("r",)))
        with self.assertRaises(Refusal) as ctx1:
            eng.compare_models_at("Sky", ("M", "M"))
        self.assertEqual(ctx1.exception.code, "REFUSED_BAD_SCHEMA")
        with self.assertRaises(Refusal) as ctx2:
            eng.compare_models_at("Sky", ())
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")

    def test_22b_evaluate_probe_refuses_mismatched_projection(self) -> None:
        eng = FrameEngine()
        f_sky = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.1, channels=("lon_Earth",))
        f_m = _kin_frame("M")
        eng.register_frame(f_sky)
        eng.register_frame(f_m)
        eng.add_reading(Reading(f_sky, (0.0, 1.0, 2.0), {"lon_Earth": (10.0, 10.0, 10.0)}))
        eng.add_reading(_sample_kin_reading(f_m, earth_x=1.0))
        eng.register_projection(LossyProjection("P", "M", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=("r",)))
        with self.assertRaises(Refusal) as ctx:
            eng.evaluate_probe(PairwiseDistance("Sun", "Earth"), "M")
        self.assertEqual(ctx.exception.code, "REFUSED_READING_MISMATCH")

    def test_23_ce7_refuses_asymmetric_epsilon_broken_inverse(self) -> None:
        eng = FrameEngine()
        f_coarse = Frame("Coarse", "kinematic", ("Sun", "Earth"), ("AU", "AU/day"), epsilon=10.0)
        f_fine = Frame("Fine", "kinematic", ("Sun", "Earth"), ("AU", "AU/day"), epsilon=1e-6)
        eng.register_frame(f_coarse)
        eng.register_frame(f_fine)
        eng.add_reading(_sample_kin_reading(f_coarse, earth_x=1.0))
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(InvertibleShift(
                "T_bad_inv", "Coarse", "Fine",
                GalileanBoostOp((1.0, 0.0, 0.0)),
                GalileanBoostOp((-0.5, 0.0, 0.0)),
            ))
        self.assertEqual(ctx.exception.code, "REFUSED_ROUNDTRIP_FAILED")

    def test_24_ce8_refuses_duplicate_shift_and_projection_overwrites(self) -> None:
        eng = FrameEngine()
        f1, f2 = _kin_frame("F1"), _kin_frame("F2")
        f_sky = Frame("Sky", "sky", ("Earth",), ("deg",), epsilon=0.5, channels=("lon_Earth",))
        eng.register_frame(f1)
        eng.register_frame(f2)
        eng.register_frame(f_sky)
        eng.add_reading(_sample_kin_reading(f1, earth_x=1.0))
        eng.register_shift(InvertibleShift(
            "T1", "F1", "F2", GalileanBoostOp((0.0, 0.0, 0.0)), GalileanBoostOp((0.0, 0.0, 0.0)),
        ))
        with self.assertRaises(Refusal) as ctx1:
            eng.register_shift(InvertibleShift(
                "T2", "F1", "F2", GalileanBoostOp((0.0, 0.0, 0.0)), GalileanBoostOp((0.0, 0.0, 0.0)),
            ))
        self.assertEqual(ctx1.exception.code, "REFUSED_DUPLICATE_TRANSFORM")
        eng.register_projection(LossyProjection("P1", "F1", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=("r",)))
        with self.assertRaises(Refusal) as ctx2:
            eng.register_projection(LossyProjection("P2", "F1", "Sky", SkyAnglesOp("Sun", ("Earth",)), discards=("r",)))
        self.assertEqual(ctx2.exception.code, "REFUSED_DUPLICATE_TRANSFORM")

    def test_25_ce9_internal_reading_and_verdict_mappings_are_readonly(self) -> None:
        eng = FrameEngine()
        fa = _kin_frame("A")
        eng.register_frame(fa)
        r = _sample_kin_reading(fa)
        eng.add_reading(r)
        v = eng.evaluate_probe(PairwiseDistance("Sun", "Earth"), "A")
        with self.assertRaises(TypeError):
            r._data["passenger"] = "retrograde"  # type: ignore[index]
        with self.assertRaises(TypeError):
            v._fields["forged"] = True  # type: ignore[index]

    def test_26_ce10_bad_op_and_probe_params_raise_closed_refusal(self) -> None:
        eng = FrameEngine()
        fa, fb = _kin_frame("A"), _kin_frame("B")
        eng.register_frame(fa)
        eng.register_frame(fb)
        eng.add_reading(_sample_kin_reading(fa))
        with self.assertRaises(Refusal) as ctx1:
            eng.register_shift(InvertibleShift(
                "BadVel", "A", "B",
                GalileanBoostOp((1.0, 2.0)),  # type: ignore[arg-type]
                GalileanBoostOp((-1.0, -2.0)),  # type: ignore[arg-type]
            ))
        self.assertEqual(ctx1.exception.code, "REFUSED_BAD_SCHEMA")
        with self.assertRaises(Refusal) as ctx2:
            eng.evaluate_probe(HasRetrograde("Earth", min_retro_days=0), "A")
        self.assertEqual(ctx2.exception.code, "REFUSED_BAD_SCHEMA")
        f_st = Frame("ST", "spacetime", ("E1", "E2"), ("s", "light-s"), epsilon=1e-9)
        eng.register_frame(f_st)
        eng.add_reading(Reading(f_st, (0.0,), {"E1": (0, 0, 0, 0), "E2": (1, 0, 0, 0)}))
        with self.assertRaises(Refusal) as ctx3:
            eng.evaluate_probe(SpacetimeInterval("E1", "E2", c=float("nan")), "ST")
        self.assertEqual(ctx3.exception.code, "REFUSED_BAD_SCHEMA")

    def test_27_refuses_shift_between_mismatched_units(self) -> None:
        eng = FrameEngine()
        f_au = Frame("AU_F", "kinematic", ("Sun", "Earth"), ("AU", "AU/day"), epsilon=1e-6)
        f_km = Frame("KM_F", "kinematic", ("Sun", "Earth"), ("km", "km/s"), epsilon=1e-6)
        eng.register_frame(f_au)
        eng.register_frame(f_km)
        eng.add_reading(_sample_kin_reading(f_au))
        with self.assertRaises(Refusal) as ctx:
            eng.register_shift(InvertibleShift(
                "UnitCheat", "AU_F", "KM_F",
                GalileanBoostOp((0.0, 0.0, 0.0)), GalileanBoostOp((0.0, 0.0, 0.0)),
            ))
        self.assertEqual(ctx.exception.code, "REFUSED_BAD_SCHEMA")

    def test_28_hardening_wrap_deg_and_large_float_norms(self) -> None:
        from frames import _wrap_deg, _apply_proj_op, _eval_probe
        self.assertEqual(_wrap_deg(180.0), 180.0)
        self.assertEqual(_wrap_deg(-180.0), -180.0)
        self.assertTrue(math.isfinite(_wrap_deg(1e20)))
        with self.assertRaises(Refusal) as ctx:
            _wrap_deg(math.inf)
        self.assertEqual(ctx.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

        f3 = Frame("BigTri", "kinematic", ("A", "V", "B"), ("u",), epsilon=1e-9)
        r3 = Reading(f3, (0.0,), {
            "A": ((1e200, 0.0, 0.0, 0, 0, 0),),
            "V": ((0.0, 0.0, 0.0, 0, 0, 0),),
            "B": ((0.0, 1e200, 0.0, 0, 0, 0),),
        })
        ang = _eval_probe(TriangleAngle("A", "V", "B"), r3)
        self.assertAlmostEqual(ang[0], 90.0, places=9)

        f_kin = Frame("BigKin", "kinematic", ("Sun", "Venus", "Earth"), ("u",), epsilon=1e-9)
        r_kin = Reading(f_kin, (0.0,), {
            "Sun": ((1e200, 0.0, 0.0, 0, 0, 0),),
            "Venus": ((0.0, 0.0, 0.0, 0, 0, 0),),
            "Earth": ((0.0, 1e200, 0.0, 0, 0, 0),),
        })
        f_sky = Frame("BigSky", "sky", ("Venus",), ("deg", "pct"), epsilon=0.5, channels=("lon_Venus", "venus_phase"))
        sky_r = _apply_proj_op(SkyAnglesOp("Earth", ("Venus",), include_venus_phase=True), r_kin, f_sky)
        self.assertAlmostEqual(sky_r.get("venus_phase")[0], 50.0, places=9)


if __name__ == "__main__":
    unittest.main()
