#!/usr/bin/env python3
"""Six-stage orbital proof + Turn 3 Lorentz boost on real NASA/JPL Horizons 2024-25 data.

Demonstrates every refusal and verdict of frames.py with zero handwaving:
  Stage 1: Ptolemy alone (Earth_Sky) -> UNCONTESTED (refuses to call retrograde an invariant)
  Stage 2: Ptolemy vs. Copernicus on Mars sky angles -> UNDERDETERMINED (refuses Occam's razor tie)
  Stage 3: Galileo's real Venus phases (NASA/JPL) -> Ptolemy PROJECTION_FAILED;
           Copernicus vs. Tycho Brahe still UNDERDETERMINED
  Stage 4: Turn 1 (Earth_2D_Tycho <-> Sun_2D_Copernicus) -> has_retrograde(Mars) demoted to
           FRAME_ARTIFACT (still runnable locally inside Earth_2D, hard-blocked from import)
  Stage 5: Turn 2 (Sun_2D <-> Drift_2D + triangle consistency T_SD(T_ES(x)) == T_ED(x)) ->
           sun_at_rest demoted to FRAME_ARTIFACT by the exact same rule
  Stage 6: PairwiseDistance & TriangleAngle -> INVARIANT_UNDER({Earth_2D, Sun_2D, Drift_2D})
  Stage 7: Turn 3 (Lorentz boost, beta=0.6c) -> SpatialDistance demoted to FRAME_ARTIFACT,
           SpacetimeInterval earns INVARIANT_UNDER({Rest_4D, Boost_0.6c})
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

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
)

HERE = Path(__file__).resolve().parent
SRC = HERE / "source"


def parse_vectors(path: Path) -> tuple[tuple[float, ...], tuple[tuple[float, ...], ...]]:
    text = path.read_text(encoding="utf-8")
    body = text.split("$$SOE\n", 1)[1].split("$$EOE", 1)[0].strip().splitlines()
    times, vecs = [], []
    jd0 = None
    for line in body:
        parts = [p.strip() for p in line.split(",")]
        jd = float(parts[0])
        if jd0 is None:
            jd0 = jd
        times.append(jd - jd0)  # days elapsed since 2024-Jan-01 00:00
        vecs.append(tuple(float(parts[k]) for k in range(2, 8)))  # x, y, z, vx, vy, vz
    return tuple(times), tuple(vecs)


def parse_mars_obs(path: Path) -> tuple[float, ...]:
    text = path.read_text(encoding="utf-8")
    body = text.split("$$SOE\n", 1)[1].split("$$EOE", 1)[0].strip().splitlines()
    return tuple(float(line.split(",")[3].strip()) for line in body)


def parse_venus_obs(path: Path) -> tuple[tuple[float, ...], tuple[float, ...]]:
    text = path.read_text(encoding="utf-8")
    body = text.split("$$SOE\n", 1)[1].split("$$EOE", 1)[0].strip().splitlines()
    phases, lons = [], []
    for line in body:
        parts = [p.strip() for p in line.split(",")]
        phases.append(float(parts[3]))  # illuminated percent 0..100 (JPL Quantity 10)
        lons.append(float(parts[4]))    # ecliptic longitude deg (JPL Quantity 31)
    return tuple(phases), tuple(lons)


def main() -> None:
    print("== Reality Frames: 6-Stage Orbital Proof + Turn 3 Lorentz Boost (Real NASA/JPL 2024-25 Data)")
    for f in sorted(SRC.glob("horizons-*.txt")):
        h = hashlib.sha256(f.read_bytes()).hexdigest()[:12]
        print(f"   source/{f.name}  sha256={h}...")
    print()

    times, earth_v = parse_vectors(SRC / "horizons-earth-from-sun-vectors.txt")
    _, mars_v = parse_vectors(SRC / "horizons-mars-from-sun-vectors.txt")
    _, venus_v = parse_vectors(SRC / "horizons-venus-from-sun-vectors.txt")
    mars_obs_lon = parse_mars_obs(SRC / "horizons-mars-from-earth-obs.txt")
    venus_obs_phase, venus_obs_lon = parse_venus_obs(SRC / "horizons-venus-from-earth-obs.txt")
    sun_v = tuple((0.0, 0.0, 0.0, 0.0, 0.0, 0.0) for _ in times)

    engine = FrameEngine()

    # -----------------------------------------------------------------------
    # STAGE 1: Ptolemy alone (Earth_Sky — naked-eye angles, eps = 0.5 deg;
    #          accommodates ~0.35 deg J2000-vs-2025 equinox precession between
    #          JPL J2000 vector tables and ecliptic-of-date observer tables)
    # -----------------------------------------------------------------------
    f_sky_mars = Frame("Earth_Sky_Mars", "sky", ("Mars",), ("deg",), epsilon=0.5, channels=("lon_Mars",))
    engine.register_frame(f_sky_mars)
    engine.add_reading(Reading(f_sky_mars, times, {"lon_Mars": mars_obs_lon}))

    v1 = engine.evaluate_probe(HasRetrograde("Mars"), "Earth_Sky_Mars")
    print("Stage 1 — Ptolemy alone (Earth_Sky_Mars):")
    print(f"  Verdict: {v1}")
    assert v1.kind == "UNCONTESTED" and v1.fields["value"] is True

    # -----------------------------------------------------------------------
    # STAGE 2: Tie refusal — Ptolemy vs. Copernicus on Mars sky angles alone
    # -----------------------------------------------------------------------
    bodies = ("Sun", "Earth", "Mars", "Venus")
    f_cop = Frame("Sun_2D_Copernicus", "kinematic", bodies, ("AU", "AU/day", "day"), epsilon=1e-9)
    f_ptol = Frame("Earth_2D_Ptolemy", "kinematic", bodies, ("AU", "AU/day", "day"), epsilon=1e-9)
    f_tycho = Frame("Earth_2D_Tycho", "kinematic", bodies, ("AU", "AU/day", "day"), epsilon=1e-9)

    for fr in (f_cop, f_ptol, f_tycho):
        engine.register_frame(fr)

    # Copernicus: real NASA/JPL heliocentric state vectors
    r_cop = Reading(f_cop, times, {"Sun": sun_v, "Earth": earth_v, "Mars": mars_v, "Venus": venus_v})
    engine.add_reading(r_cop)

    # Tycho: Earth fixed at (0,0,0), Sun orbits Earth, Mars & Venus orbit Sun (exact shift of Copernicus)
    tycho_sun = tuple(tuple(-c for c in e) for e in earth_v)
    tycho_earth = sun_v
    tycho_mars = tuple(tuple(m[k] - e[k] for k in range(6)) for m, e in zip(mars_v, earth_v))
    tycho_venus = tuple(tuple(v[k] - e[k] for k in range(6)) for v, e in zip(venus_v, earth_v))
    r_tycho = Reading(f_tycho, times, {"Sun": tycho_sun, "Earth": tycho_earth, "Mars": tycho_mars, "Venus": tycho_venus})
    engine.add_reading(r_tycho)

    # Ptolemy: Mars deferent+epicycle matches Earth-centered Mars exactly;
    # Venus epicycle center locked strictly BETWEEN Earth and Sun (0.5 * r_Sun_from_Earth, radius 0.35 AU)
    ptol_venus = []
    for e_vec, v_vec in zip(earth_v, venus_v):
        # Sun from Earth = -e_vec (length ~1 AU). Keep Venus strictly in front of Sun along exact sky bearing
        # projected into the inferior Ptolemaic sphere (0.5 * (-e_vec) + scaled displacement < 0.45 AU):
        sx, sy, sz = -e_vec[0], -e_vec[1], -e_vec[2]
        # Direction Earth->Venus from real geometry, scaled inside inferior sphere (max radius 0.45 AU from center 0.5*S)
        dx, dy, dz = v_vec[0] - e_vec[0], v_vec[1] - e_vec[1], v_vec[2] - e_vec[2]
        dn = math.sqrt(dx * dx + dy * dy + dz * dz)
        # Put Venus at distance 0.35 AU along the Earth->Venus ray (strictly closer than the ~1 AU Sun!)
        scale = 0.35 / dn
        ptol_venus.append((dx * scale, dy * scale, dz * scale, 0.0, 0.0, 0.0))
    r_ptol = Reading(f_ptol, times, {
        "Sun": tycho_sun, "Earth": tycho_earth, "Mars": tycho_mars, "Venus": tuple(ptol_venus)
    })
    engine.add_reading(r_ptol)

    engine.register_projection(LossyProjection(
        "P_Cop_to_SkyMars", "Sun_2D_Copernicus", "Earth_Sky_Mars",
        SkyAnglesOp("Earth", ("Mars",)), discards=("radial_distances", "velocities"),
    ))
    engine.register_projection(LossyProjection(
        "P_Ptol_to_SkyMars", "Earth_2D_Ptolemy", "Earth_Sky_Mars",
        SkyAnglesOp("Earth", ("Mars",)), discards=("radial_distances", "velocities"),
    ))

    v2 = engine.compare_models_at("Earth_Sky_Mars", ("Earth_2D_Ptolemy", "Sun_2D_Copernicus"))
    print("\nStage 2 — Tie refusal on Mars sky angles alone:")
    print(f"  Verdict: {v2}")
    assert v2.kind == "UNDERDETERMINED"
    assert set(v2.fields["passing_models"]) == {"Earth_2D_Ptolemy", "Sun_2D_Copernicus"}

    # -----------------------------------------------------------------------
    # STAGE 3: Galileo's real Venus phases break Ptolemy; Copernicus & Tycho tie
    # -----------------------------------------------------------------------
    f_sky_galileo = Frame(
        "Earth_Sky_Galileo", "sky", ("Mars", "Venus"), ("deg", "pct"),
        epsilon=0.5, channels=("lon_Mars", "lon_Venus", "venus_phase"),
    )
    engine.register_frame(f_sky_galileo)
    engine.add_reading(Reading(f_sky_galileo, times, {
        "lon_Mars": mars_obs_lon,
        "lon_Venus": venus_obs_lon,
        "venus_phase": venus_obs_phase,
    }))

    for mname in ("Earth_2D_Ptolemy", "Sun_2D_Copernicus", "Earth_2D_Tycho"):
        engine.register_projection(LossyProjection(
            f"P_{mname}_Galileo", mname, "Earth_Sky_Galileo",
            SkyAnglesOp("Earth", ("Mars", "Venus"), include_venus_phase=True),
            discards=("radial_distances", "velocities"),
        ))

    v3_ptol = engine.compare_models_at("Earth_Sky_Galileo", ("Earth_2D_Ptolemy",))
    v3_all = engine.compare_models_at(
        "Earth_Sky_Galileo", ("Earth_2D_Ptolemy", "Sun_2D_Copernicus", "Earth_2D_Tycho")
    )
    print(f"\nStage 3 — Adding Galileo's real NASA/JPL Venus phases (max observed={max(venus_obs_phase):.3f}):")
    print(f"  Ptolemy alone: {v3_ptol}")
    print(f"  All 3 models : {v3_all}")
    assert v3_ptol.kind == "PROJECTION_FAILED"
    assert v3_all.kind == "UNDERDETERMINED"
    assert set(v3_all.fields["passing_models"]) == {"Sun_2D_Copernicus", "Earth_2D_Tycho"}

    # -----------------------------------------------------------------------
    # STAGE 4: Turn 1 — Invertible Shift Earth_2D_Tycho <-> Sun_2D_Copernicus
    #          Demotes has_retrograde(Mars) to FRAME_ARTIFACT without deleting it
    # -----------------------------------------------------------------------
    t_es = InvertibleShift(
        "T_Earth_to_Sun", "Earth_2D_Tycho", "Sun_2D_Copernicus",
        forward=OriginShiftOp("Sun"), inverse=OriginShiftOp("Earth"),
    )
    engine.register_shift(t_es)

    p_retro = HasRetrograde("Mars")
    v4 = engine.evaluate_probe(p_retro, "Earth_2D_Tycho")
    local_retro = engine.run_local(p_retro, "Earth_2D_Tycho")
    print("\nStage 4 — Turn 1 of the Spiral (Earth_2D_Tycho <-> Sun_2D_Copernicus):")
    print(f"  Verdict: {v4}")
    print(f"  Still runnable locally inside Earth_2D_Tycho? {local_retro}")
    assert v4.kind == "FRAME_ARTIFACT" and v4.fields["valid_in"] == "Earth_2D_Tycho"
    assert local_retro is True

    try:
        engine.import_probe(p_retro, from_frame="Earth_2D_Tycho", into_frame="Sun_2D_Copernicus")
        raise AssertionError("Should have hard-blocked FrameArtifact import!")
    except Refusal as r:
        print(f"  Import into Sun_2D blocked: {r}")
        assert r.code == "REFUSED_FRAME_ARTIFACT_IMPORT"

    # -----------------------------------------------------------------------
    # STAGE 5: Turn 2 — Catching Copernicus with the exact same rule!
    #          Register Drift_2D + triangle consistency T_SD(T_ES(x)) == T_ED(x)
    # -----------------------------------------------------------------------
    f_drift = Frame("Drift_2D", "kinematic", bodies, ("AU", "AU/day", "day"), epsilon=1e-9)
    engine.register_frame(f_drift)

    v0 = (0.01, -0.005, 0.0)  # AU/day inertial drift
    neg_v0 = (-v0[0], -v0[1], -v0[2])
    t_sd = InvertibleShift(
        "T_Sun_to_Drift", "Sun_2D_Copernicus", "Drift_2D",
        forward=GalileanBoostOp(v0), inverse=GalileanBoostOp(neg_v0),
    )
    engine.register_shift(t_sd)

    # Also register direct triangle edge Earth_2D_Tycho <-> Drift_2D (verified for path consistency!)
    t_ed = InvertibleShift(
        "T_Earth_to_Drift", "Earth_2D_Tycho", "Drift_2D",
        forward=CompositeOp((OriginShiftOp("Sun"), GalileanBoostOp(v0))),
        inverse=CompositeOp((GalileanBoostOp(neg_v0), OriginShiftOp("Earth"))),
    )
    engine.register_shift(t_ed)

    v5 = engine.evaluate_probe(BodyAtRest("Sun"), "Sun_2D_Copernicus")
    print("\nStage 5 — Turn 2 of the Spiral (Catching Copernicus's hidden camera + triangle verified):")
    print(f"  Verdict: {v5}")
    assert v5.kind == "FRAME_ARTIFACT" and v5.fields["valid_in"] == "Sun_2D_Copernicus"

    # -----------------------------------------------------------------------
    # STAGE 6: What actually earns INVARIANT_UNDER({Earth_2D, Sun_2D, Drift_2D})
    # -----------------------------------------------------------------------
    v6_dist = engine.evaluate_probe(PairwiseDistance("Earth", "Mars"), "Earth_2D_Tycho")
    v6_ang = engine.evaluate_probe(TriangleAngle("Sun", "Earth", "Mars"), "Earth_2D_Tycho")
    print("\nStage 6 — Earned invariants (explicitly scoped, never 'Absolute Truth'):")
    print(f"  PairwiseDistance(Earth, Mars) : {v6_dist}")
    print(f"  TriangleAngle(Sun, Earth, Mars): {v6_ang}")
    assert v6_dist.kind == "INVARIANT_UNDER" and len(v6_dist.fields["frames"]) == 3
    assert v6_ang.kind == "INVARIANT_UNDER" and len(v6_ang.fields["frames"]) == 3

    # -----------------------------------------------------------------------
    # STAGE 7: Turn 3 — Relativistic Lorentz Boost (beta = 0.6c)
    #          SpatialDistance demotes to FRAME_ARTIFACT; SpacetimeInterval survives!
    # -----------------------------------------------------------------------
    f_rest4 = Frame("Rest_4D", "spacetime", ("E1", "E2"), ("s", "light-s"), epsilon=1e-9)
    f_boost4 = Frame("Boost_0.6c", "spacetime", ("E1", "E2"), ("s", "light-s"), epsilon=1e-9)
    engine.register_frame(f_rest4)
    engine.register_frame(f_boost4)
    # Two events separated by 10 s in time and 4 light-seconds in x
    engine.add_reading(Reading(f_rest4, (0.0,), {"E1": (0.0, 0.0, 0.0, 0.0), "E2": (10.0, 4.0, 0.0, 0.0)}))
    engine.register_shift(InvertibleShift(
        "T_Lorentz_0.6c", "Rest_4D", "Boost_0.6c",
        forward=LorentzBoostOp(0.6, c=1.0), inverse=LorentzBoostOp(-0.6, c=1.0),
    ))

    v7_spatial = engine.evaluate_probe(SpatialDistance("E1", "E2"), "Rest_4D")
    v7_interval = engine.evaluate_probe(SpacetimeInterval("E1", "E2", c=1.0), "Rest_4D")
    print("\nStage 7 — Turn 3 of the Spiral (Relativistic Lorentz Boost, beta=0.6c):")
    print(f"  SpatialDistance(E1, E2)  : {v7_spatial}")
    print(f"  SpacetimeInterval(E1, E2): {v7_interval}")
    assert v7_spatial.kind == "FRAME_ARTIFACT"
    assert v7_interval.kind == "INVARIANT_UNDER"

    print("\nALL 7 STAGES PASSED WITH ZERO HANDWAVING.")


if __name__ == "__main__":
    main()
