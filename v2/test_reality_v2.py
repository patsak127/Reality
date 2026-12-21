#!/usr/bin/env python3
"""Adversarial & end-to-end test suite for Reality v2 (byte-verified Rule F11).

Tests:
  1. Real NASA/JPL 2024-25 Turn 1 (Earth -> Sun via OriginShiftOp):
     - Permissionless `verify-proof` (exit 14, zero SSH keys)
     - Live `undermine-transform` demotes only the frame-local claim (`VALID-LOCAL-ONLY`, exit 19)
     - Jupiter remains clean `HOLDS` (exit 0, 167/730); earth-frame stays `undermined=no`
     - Sun remains clean `DOES-NOT-HOLD` (exit 1, unflagged)
  2. Turn 2 (Sun -> Drift via GalileanBoostOp + BodyAtRest(Sun)) demotes that claim on sun-frame
  3. Turn 3 (Rest_4D -> Boost_0.6c via LorentzBoostOp): SpatialDistance is FRAME-ARTIFACT; SpacetimeInterval REFUSED
  4. All 11 adversarial attacks:
     - Flipped-direction attack (trying to knock down Sun with HasRetrograde(Mars))
     - Invariant undermine attack (PairwiseDistance)
     - Broken shift round-trip
     - 1-byte tampered TSV (hash mismatch)
     - Re-hashed contradictory vectors (transform mismatch)
     - Scrambled non-ascending timestamps fabricating fake retrograde
     - Passenger string / extra column in vector TSV
     - Compromised key + direct ledger/log JSON injection (caught on live replay!)
     - Post-hoc blob corruption in ledger/blobs/
     - Untagged table & transitive both-sides ancestor tag
     - Cross-namespace SSH signature replay
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import domain_agent_observer as D2
import domain_ai_eval as D1
import prob_domain as PR
from run_proof import parse_mars_obs, parse_vectors, parse_venus_obs

HERE = Path(__file__).resolve().parent
SRC = HERE / "source"
TABLES = HERE / "tables"
V2 = HERE / "reality_v2.py"
NS_KEYS = {
    "reality-adopt-1": "KEY-ADOPT",
    "reality-foundation-1": "KEY-FOUND",
    "reality-undermine-1": "KEY-UNDERMINE",
    "reality-transform-1": "KEY-TRANSFORM",
    "reality-shift-1": "KEY-SHIFT",
}
KEY_ADOPT = NS_KEYS["reality-adopt-1"]
KEY_FOUND = NS_KEYS["reality-foundation-1"]
KEY_UNDERMINE = NS_KEYS["reality-undermine-1"]
KEY_TRANSFORM = NS_KEYS["reality-transform-1"]
KEY_SHIFT = NS_KEYS["reality-shift-1"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("ascii"))


def _format_kinematic_tsv(times: tuple[float, ...], bodies: dict[str, tuple[tuple[float, ...], ...]]) -> str:
    lines = ["t\tbody\tx\ty\tz\tvx\tvy\tvz"]
    names = sorted(bodies.keys())
    for i, t in enumerate(times):
        for b in names:
            x, y, z, vx, vy, vz = bodies[b][i]
            lines.append(f"{t:.6f}\t{b}\t{x:.12g}\t{y:.12g}\t{z:.12g}\t{vx:.12g}\t{vy:.12g}\t{vz:.12g}")
    return "\n".join(lines) + "\n"


def _format_spacetime_tsv(events: dict[str, tuple[float, float, float, float]]) -> str:
    lines = ["event\tt\tx\ty\tz"]
    for name in sorted(events.keys()):
        t, x, y, z = events[name]
        lines.append(f"{name}\t{t:.12g}\t{x:.12g}\t{y:.12g}\t{z:.12g}")
    return "\n".join(lines) + "\n"


class RealityV2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("ssh-keygen") is None:
            raise unittest.SkipTest("ssh-keygen required")
        # Pre-render real NASA/JPL 2024-25 kinematic TSVs once for speed
        times, earth_v = parse_vectors(SRC / "horizons-earth-from-sun-vectors.txt")
        _, mars_v = parse_vectors(SRC / "horizons-mars-from-sun-vectors.txt")
        sun_v = tuple((0.0, 0.0, 0.0, 0.0, 0.0, 0.0) for _ in times)

        tycho_sun = tuple(tuple(-c for c in e) for e in earth_v)
        tycho_mars = tuple(tuple(m[k] - e[k] for k in range(6)) for m, e in zip(mars_v, earth_v))

        v0 = (0.01, -0.005, 0.0)
        drift_sun = tuple((0.0 - v0[0] * t, 0.0 - v0[1] * t, 0.0, -v0[0], -v0[1], 0.0) for t in times)
        drift_earth = tuple(
            (e[0] - v0[0] * t, e[1] - v0[1] * t, e[2], e[3] - v0[0], e[4] - v0[1], e[5])
            for t, e in zip(times, earth_v)
        )
        drift_mars = tuple(
            (m[0] - v0[0] * t, m[1] - v0[1] * t, m[2], m[3] - v0[0], m[4] - v0[1], m[5])
            for t, m in zip(times, mars_v)
        )

        cls.earth_vec_tsv = _format_kinematic_tsv(times, {"Sun": tycho_sun, "Earth": sun_v, "Mars": tycho_mars})
        cls.sun_vec_tsv = _format_kinematic_tsv(times, {"Sun": sun_v, "Earth": earth_v, "Mars": mars_v})
        cls.drift_vec_tsv = _format_kinematic_tsv(times, {"Sun": drift_sun, "Earth": drift_earth, "Mars": drift_mars})

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="reality-v2-test."))
        (self.work / "ledger").mkdir()
        adopters_lines = []
        for ns, kid in NS_KEYS.items():
            kf = f"key_{kid}"
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", kid, "-f", kf],
                cwd=self.work, stdin=subprocess.DEVNULL, check=True,
            )
            pub = (self.work / f"{kf}.pub").read_text(encoding="ascii").split()
            adopters_lines.append(f'{kid} namespaces="{ns}" {pub[0]} {pub[1]}')
        _write(self.work / "ledger" / "adopters", "\n".join(adopters_lines) + "\n")

        for fname in (
            "mars-seen-from-earth.tsv",
            "mars-seen-from-sun.tsv",
            "jupiter-seen-from-earth.tsv",
        ):
            shutil.copyfile(TABLES / fname, self.work / fname)

        _write(self.work / "earth-vectors.tsv", self.earth_vec_tsv)
        _write(self.work / "sun-vectors.tsv", self.sun_vec_tsv)
        _write(self.work / "drift-vectors.tsv", self.drift_vec_tsv)

    def tearDown(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    def sign(self, filename: str, namespace: str, *, key_namespace: str | None = None) -> str:
        sig = self.work / f"{filename}.sig"
        if sig.exists():
            sig.unlink()
        kid = NS_KEYS[key_namespace or namespace]
        subprocess.run(
            ["ssh-keygen", "-q", "-Y", "sign", "-f", f"key_{kid}", "-n", namespace, filename],
            cwd=self.work, stdin=subprocess.DEVNULL, check=True,
        )
        return f"{filename}.sig"

    def run_v2(self, *args: str) -> tuple[int, str]:
        proc = subprocess.run([sys.executable, str(V2), *args], cwd=self.work, capture_output=True)
        out = proc.stdout.decode("ascii", "replace").replace("\r\n", "\n").removesuffix("\n")
        return proc.returncode, out

    def setup_orbital_ledger(self) -> dict[str, str]:
        _write(self.work / "f-earth.txt", "reality 1\nfoundation earth-frame\n")
        _write(self.work / "f-sun.txt", "reality 1\nfoundation sun-frame\n")
        _write(self.work / "f-drift.txt", "reality 1\nfoundation drift-frame\n")
        fe = _sha256(self.work / "f-earth.txt")
        fs = _sha256(self.work / "f-sun.txt")
        fd = _sha256(self.work / "f-drift.txt")
        _write(self.work / "f-epicycles.txt", f"reality 1\nfoundation epicycles\nrests-on sha256 {fe}\n")
        fp = _sha256(self.work / "f-epicycles.txt")

        for f in ("f-earth.txt", "f-sun.txt", "f-drift.txt", "f-epicycles.txt"):
            rc, out = self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9, out)

        h_me = _sha256(self.work / "mars-seen-from-earth.tsv")
        h_ms = _sha256(self.work / "mars-seen-from-sun.tsv")
        h_je = _sha256(self.work / "jupiter-seen-from-earth.tsv")
        h_ve = _sha256(self.work / "earth-vectors.tsv")
        h_vs = _sha256(self.work / "sun-vectors.tsv")
        h_vd = _sha256(self.work / "drift-vectors.tsv")

        for idx, (tbl_h, fid) in enumerate([
            (h_me, fe), (h_ms, fs), (h_je, fp), (h_ve, fe), (h_vs, fs), (h_vd, fd),
        ]):
            tf = f"tag-{idx}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {tbl_h}\nrests-on sha256 {fid}\n")
            rc, out = self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9, out)

        _write(self.work / "q-jupiter.txt",
               f"reality 1\nquestion share-at-least\ntable sha256 {h_je}\npredicate column-equals motion retrograde\nat-least 1 of 5\n")
        _write(self.work / "q-sun.txt",
               f"reality 1\nquestion share-at-least\ntable sha256 {h_ms}\npredicate column-equals motion retrograde\nat-least 1 of 10\n")
        for q, tbl in (("q-jupiter.txt", "jupiter-seen-from-earth.tsv"), ("q-sun.txt", "mars-seen-from-sun.tsv")):
            rc, _ = self.run_v2("propose", "ledger", q, tbl)
            self.assertEqual(rc, 8)
            rc, _ = self.run_v2("adopt", "ledger", q, self.sign(q, "reality-adopt-1"), KEY_ADOPT, tbl)
            self.assertEqual(rc, 9)

        return {"fe": fe, "fs": fs, "fd": fd, "fp": fp, "h_ve": h_ve, "h_vs": h_vs, "h_vd": h_vd}

    def make_proof(self, src_f: str, tgt_f: str, src_t: str, tgt_t: str, eps: str, shift: str, probe: str) -> str:
        return (
            "reality 2\n"
            "transform-proof\n"
            f"source-foundation sha256 {src_f}\n"
            f"target-foundation sha256 {tgt_f}\n"
            f"source-table sha256 {src_t}\n"
            f"target-table sha256 {tgt_t}\n"
            f"epsilon {eps}\n"
            f"shift {shift}\n"
            f"probe {probe}\n"
        )

    def test_01_turn1_nasa_end_to_end_and_permissionless_verify(self) -> None:
        ids = self.setup_orbital_ledger()
        proof = self.make_proof(
            ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
            "origin-shift Sun inverse origin-shift Earth",
            "has-retrograde Mars",
        )
        _write(self.work / "p-turn1.txt", proof)

        # Permissionless zero-key byte verification reports probe as FRAME-ARTIFACT (exit 14)
        rc_v, out_v = self.run_v2("verify-proof", "p-turn1.txt", "earth-vectors.tsv", "sun-vectors.tsv")
        self.assertEqual(rc_v, 14, out_v)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={ids['fe']}", out_v)

        # Empirically verified FRAME-ARTIFACT demotes only this claim; earth-frame stays intact
        sig = self.sign("p-turn1.txt", "reality-transform-1")
        rc_u, out_u = self.run_v2("undermine-transform", "ledger", "p-turn1.txt", sig, KEY_TRANSFORM,
                                  "earth-vectors.tsv", "sun-vectors.tsv")
        self.assertEqual(rc_u, 19, out_u)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={ids['fe']}", out_u)

        rc_i, out_i = self.run_v2("impact", "ledger", ids["fe"])
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn(f"outcome=IMPACT foundation={ids['fe']} undermined=no foundations=1 measures=1", out_i)
        self.assertIn(f"outcome=DEPENDS foundation={ids['fp']}", out_i)

        _write(self.work / "pq-retro.txt", self.make_probe_query(ids["fe"], "has-retrograde Mars"))
        rc_p, out_p = self.run_v2("check-probe", "ledger", "pq-retro.txt")
        self.assertEqual(rc_p, 19, out_p)
        self.assertEqual(out_p, f"outcome=VALID-LOCAL-ONLY foundation={ids['fe']}")

        rc_j, out_j = self.run_v2("check", "ledger", "q-jupiter.txt", "jupiter-seen-from-earth.tsv")
        self.assertEqual(rc_j, 0, out_j)
        self.assertIn("outcome=HOLDS ", out_j)
        self.assertIn("matching-1=167 rows-1=730", out_j)

        rc_s, out_s = self.run_v2("check", "ledger", "q-sun.txt", "mars-seen-from-sun.tsv")
        self.assertEqual(rc_s, 1, out_s)
        self.assertNotIn("undermined-foundation=", out_s)

    def test_02_turn2_galilean_boost_reports_artifact_refuses_foundation_undermine(self) -> None:
        ids = self.setup_orbital_ledger()
        proof = self.make_proof(
            ids["fs"], ids["fd"], ids["h_vs"], ids["h_vd"], "1e-9",
            "galilean-boost 0.01 -0.005 0.0 inverse galilean-boost -0.01 0.005 0.0",
            "body-at-rest Sun",
        )
        _write(self.work / "p-turn2.txt", proof)
        rc_v, out_v = self.run_v2("verify-proof", "p-turn2.txt", "sun-vectors.tsv", "drift-vectors.tsv")
        self.assertEqual(rc_v, 14, out_v)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={ids['fs']}", out_v)

        sig = self.sign("p-turn2.txt", "reality-transform-1")
        rc, out = self.run_v2("undermine-transform", "ledger", "p-turn2.txt", sig, KEY_TRANSFORM,
                              "sun-vectors.tsv", "drift-vectors.tsv")
        self.assertEqual(rc, 19, out)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={ids['fs']}", out)

        rc_i, out_i = self.run_v2("impact", "ledger", ids["fs"])
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)

    def test_03_turn3_lorentz_boost_demotes_spatial_distance_refuses_interval(self) -> None:
        _write(self.work / "f-rest.txt", "reality 1\nfoundation rest-4d\n")
        _write(self.work / "f-boost.txt", "reality 1\nfoundation boost-0.6c\n")
        fr = _sha256(self.work / "f-rest.txt")
        fb = _sha256(self.work / "f-boost.txt")
        for f in ("f-rest.txt", "f-boost.txt"):
            rc, _ = self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9)

        gamma = 1.25  # 1 / sqrt(1 - 0.6^2)
        _write(self.work / "rest4d.tsv", _format_spacetime_tsv({
            "E1": (0.0, 0.0, 0.0, 0.0),
            "E2": (10.0, 4.0, 0.0, 0.0),
        }))
        _write(self.work / "boost4d.tsv", _format_spacetime_tsv({
            "E1": (0.0, 0.0, 0.0, 0.0),
            "E2": (gamma * (10.0 - 0.6 * 4.0), gamma * (4.0 - 0.6 * 10.0), 0.0, 0.0),
        }))
        hr, hb = _sha256(self.work / "rest4d.tsv"), _sha256(self.work / "boost4d.tsv")
        for name, th, fid in (("tr.txt", hr, fr), ("tb.txt", hb, fb)):
            _write(self.work / name, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            rc, _ = self.run_v2("tag", "ledger", name, self.sign(name, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9)

        # SpacetimeInterval MUST be refused (it is invariant!)
        p_inv = self.make_proof(fr, fb, hr, hb, "1e-9",
                                "lorentz-boost 0.6 inverse lorentz-boost -0.6",
                                "spacetime-interval E1 E2")
        _write(self.work / "p-inv.txt", p_inv)
        rc_inv, out_inv = self.run_v2("undermine-transform", "ledger", "p-inv.txt",
                                      self.sign("p-inv.txt", "reality-transform-1"), KEY_TRANSFORM,
                                      "rest4d.tsv", "boost4d.tsv")
        self.assertEqual(rc_inv, 3, out_inv)
        self.assertIn("rule=F11 condition=probe-is-invariant", out_inv)

        # SpatialDistance IS a frame artifact; claim demotion leaves rest-4d intact
        p_art = self.make_proof(fr, fb, hr, hb, "1e-9",
                                "lorentz-boost 0.6 inverse lorentz-boost -0.6",
                                "spatial-distance E1 E2")
        _write(self.work / "p-art.txt", p_art)
        rc_v, out_v = self.run_v2("verify-proof", "p-art.txt", "rest4d.tsv", "boost4d.tsv")
        self.assertEqual(rc_v, 14, out_v)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={fr}", out_v)

        rc_art, out_art = self.run_v2("undermine-transform", "ledger", "p-art.txt",
                                      self.sign("p-art.txt", "reality-transform-1"), KEY_TRANSFORM,
                                      "rest4d.tsv", "boost4d.tsv")
        self.assertEqual(rc_art, 19, out_art)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={fr}", out_art)
        rc_i, out_i = self.run_v2("impact", "ledger", fr)
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)

    def test_04_attack_flipped_direction_cannot_knock_down_sun_with_retrograde(self) -> None:
        ids = self.setup_orbital_ledger()
        # Attacker flips source=Sun, target=Earth trying to weaponize HasRetrograde(Mars) against Sun!
        flipped = self.make_proof(
            ids["fs"], ids["fe"], ids["h_vs"], ids["h_ve"], "1e-9",
            "origin-shift Earth inverse origin-shift Sun",
            "has-retrograde Mars",
        )
        _write(self.work / "p-flip.txt", flipped)
        sig = self.sign("p-flip.txt", "reality-transform-1")
        rc, out = self.run_v2("undermine-transform", "ledger", "p-flip.txt", sig, KEY_TRANSFORM,
                              "sun-vectors.tsv", "earth-vectors.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F11 condition=claim-not-true-in-source", out)

    def test_05_attack_invariant_pairwise_distance_refused(self) -> None:
        ids = self.setup_orbital_ledger()
        proof = self.make_proof(
            ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
            "origin-shift Sun inverse origin-shift Earth",
            "pairwise-distance Earth Mars",
        )
        _write(self.work / "p-dist.txt", proof)
        sig = self.sign("p-dist.txt", "reality-transform-1")
        rc, out = self.run_v2("undermine-transform", "ledger", "p-dist.txt", sig, KEY_TRANSFORM,
                              "earth-vectors.tsv", "sun-vectors.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F11 condition=probe-is-invariant", out)

    def test_06_attack_broken_shift_and_tampered_or_contradictory_vectors(self) -> None:
        ids = self.setup_orbital_ledger()
        # 6a. Broken shift inverse
        bad_shift = self.make_proof(
            ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
            "origin-shift Sun inverse origin-shift Mars",
            "has-retrograde Mars",
        )
        _write(self.work / "p-badshift.txt", bad_shift)
        rc, out = self.run_v2("undermine-transform", "ledger", "p-badshift.txt",
                              self.sign("p-badshift.txt", "reality-transform-1"), KEY_TRANSFORM,
                              "earth-vectors.tsv", "sun-vectors.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F11 condition=transform-refused", out)

        # 6b. 1-byte tampered TSV (hash mismatch)
        good_proof = self.make_proof(
            ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
            "origin-shift Sun inverse origin-shift Earth",
            "has-retrograde Mars",
        )
        _write(self.work / "p-good.txt", good_proof)
        tampered = self.sun_vec_tsv.replace("Mars\t", "Mars\t ", 1)
        _write(self.work / "sun-tampered.tsv", tampered)
        rc2, out2 = self.run_v2("undermine-transform", "ledger", "p-good.txt",
                                self.sign("p-good.txt", "reality-transform-1"), KEY_TRANSFORM,
                                "earth-vectors.tsv", "sun-tampered.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("condition=proof-not-presented", out2)
        self.assertIn("file-2=other-bytes", out2)

        # 6c. Re-hashed contradictory target vectors (distinct hash -> passes SHA-256, fails frames.py consistency!)
        # Use drift vectors pretending to be Sun-centered vectors under OriginShift("Sun")!
        p_fake = self.make_proof(
            ids["fe"], ids["fd"], ids["h_ve"], ids["h_vd"], "1e-9",
            "origin-shift Sun inverse origin-shift Earth",
            "has-retrograde Mars",
        )
        _write(self.work / "p-fake.txt", p_fake)
        rc3, out3 = self.run_v2("undermine-transform", "ledger", "p-fake.txt",
                                self.sign("p-fake.txt", "reality-transform-1"), KEY_TRANSFORM,
                                "earth-vectors.tsv", "drift-vectors.tsv")
        self.assertEqual(rc3, 3, out3)
        self.assertIn("rule=F11 condition=transform-refused", out3)

    def test_07_attack_scrambled_timestamps_and_passenger_columns_refused(self) -> None:
        # Scrambled timestamps: t=0, t=2, t=1 trying to manufacture fake retrograde!
        scrambled = (
            "t\tbody\tx\ty\tz\tvx\tvy\tvz\n"
            "0.0\tSun\t0\t0\t0\t0\t0\t0\n"
            "0.0\tMars\t1\t0\t0\t0\t1\t0\n"
            "2.0\tSun\t0\t0\t0\t0\t0\t0\n"
            "2.0\tMars\t0\t1\t0\t-1\t0\t0\n"
            "1.0\tSun\t0\t0\t0\t0\t0\t0\n"
            "1.0\tMars\t0.707\t0.707\t0\t-0.707\t0.707\t0\n"
        )
        _write(self.work / "scram.tsv", scrambled)
        _write(self.work / "scram2.tsv", scrambled + " ")  # distinct hash
        hs1, hs2 = _sha256(self.work / "scram.tsv"), _sha256(self.work / "scram2.tsv")
        f1 = "a" * 64
        f2 = "b" * 64
        p = self.make_proof(f1, f2, hs1, hs2, "1e-9",
                            "galilean-boost 0 0 0 inverse galilean-boost 0 0 0",
                            "has-retrograde Mars")
        _write(self.work / "p-scram.txt", p)
        rc, out = self.run_v2("verify-proof", "p-scram.txt", "scram.tsv", "scram2.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F11 condition=bad-vector-table", out)

        # Passenger column attached to vector TSV
        passenger = (
            "t\tbody\tx\ty\tz\tvx\tvy\tvz\tretrograde_label\n"
            "0.0\tSun\t0\t0\t0\t0\t0\t0\ttrue\n"
        )
        _write(self.work / "pass.tsv", passenger)
        hp = _sha256(self.work / "pass.tsv")
        p2 = self.make_proof(f1, f2, hp, hs2, "1e-9",
                             "galilean-boost 0 0 0 inverse galilean-boost 0 0 0",
                             "has-retrograde Sun")
        _write(self.work / "p-pass.txt", p2)
        rc2, out2 = self.run_v2("verify-proof", "p-pass.txt", "pass.tsv", "scram2.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F11 condition=bad-vector-table", out2)

    def test_08_attack_compromised_key_direct_ledger_injection_caught_on_replay(self) -> None:
        """Direct ledger/log injection of an invalid transform-undermine fails closed (LEDGER-UNREADABLE)."""
        ids = self.setup_orbital_ledger()
        bad_proof = self.make_proof(
            ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
            "origin-shift Sun inverse origin-shift Earth",
            "pairwise-distance Earth Mars",
        )
        _write(self.work / "p-inj.txt", bad_proof)
        sig_file = self.sign("p-inj.txt", "reality-transform-1")
        sig_text = (self.work / sig_file).read_text(encoding="ascii")

        blobs = self.work / "ledger" / "blobs"
        blobs.mkdir(exist_ok=True)
        (blobs / ids["h_ve"]).write_bytes((self.work / "earth-vectors.tsv").read_bytes())
        (blobs / ids["h_vs"]).write_bytes((self.work / "sun-vectors.tsv").read_bytes())
        with open(self.work / "ledger" / "log", "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "kind": "transform-undermine",
                "proof": bad_proof,
                "adopter": KEY_TRANSFORM,
                "signature": sig_text,
            }) + "\n")

        rc_i, out_i = self.run_v2("impact", "ledger", ids["fe"])
        self.assertEqual(rc_i, 6, out_i)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=hash-chain-broken", out_i)

        rc_j, out_j = self.run_v2("check", "ledger", "q-jupiter.txt", "jupiter-seen-from-earth.tsv")
        self.assertEqual(rc_j, 6, out_j)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=hash-chain-broken", out_j)

    def test_09_attack_post_hoc_blob_corruption_fails_closed(self) -> None:
        sm_trace, _, _, _ = D2.simulate_world()
        emb_rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        h_emb = self._write_trace_tsv("emb.tsv", ["t", "env_vis", "r0", "r1", "action", "reward"], emb_rows)
        h_mic = self._write_trace_tsv("mic.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], sm_trace)
        _write(self.work / "f-emb.txt", "reality 1\nfoundation emb-frame\n")
        _write(self.work / "f-mic.txt", "reality 1\nfoundation mic-frame\n")
        fe, fm = _sha256(self.work / "f-emb.txt"), _sha256(self.work / "f-mic.txt")
        for f in ("f-emb.txt", "f-mic.txt"):
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)[0], 9)
        for i, (th, fid) in enumerate([(h_emb, fe), (h_mic, fm)]):
            tf = f"te-{i}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)

        proof = self.make_proof(fe, fm, h_emb, h_mic, "1e-9", "embedded-projection discards env_hidden", "has-open-future")
        _write(self.work / "p-ok.txt", proof)
        rc, out = self.run_v2("undermine-transform", "ledger", "p-ok.txt",
                              self.sign("p-ok.txt", "reality-transform-1"), KEY_TRANSFORM, "emb.tsv", "mic.tsv")
        self.assertEqual(rc, 19, out)

        # Corrupt 1 byte of the pinned blob -> MUST fail closed (LEDGER-UNREADABLE, exit 6)
        blob_path = self.work / "ledger" / "blobs" / h_mic
        orig = blob_path.read_bytes()
        raw = bytearray(orig)
        raw[-2] = ord("9") if raw[-2] != ord("9") else ord("8")
        blob_path.write_bytes(bytes(raw))
        rc_i, out_i = self.run_v2("impact", "ledger", fe)
        self.assertEqual(rc_i, 6, out_i)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=blob-unreadable", out_i)

        # Delete the pinned blob -> MUST fail closed (LEDGER-UNREADABLE, exit 6)
        blob_path.unlink()
        rc_d, out_d = self.run_v2("impact", "ledger", fe)
        self.assertEqual(rc_d, 6, out_d)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=blob-unreadable", out_d)

    def test_10_attack_wrong_namespace_and_transitive_both_sides(self) -> None:
        sm_trace, _, _, _ = D2.simulate_world()
        emb_rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        h_emb = self._write_trace_tsv("emb10.tsv", ["t", "env_vis", "r0", "r1", "action", "reward"], emb_rows)
        h_mic = self._write_trace_tsv("mic10.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], sm_trace)
        _write(self.work / "fe10.txt", "reality 1\nfoundation emb10\n")
        _write(self.work / "fm10.txt", "reality 1\nfoundation mic10\n")
        fe, fm = _sha256(self.work / "fe10.txt"), _sha256(self.work / "fm10.txt")
        _write(self.work / "fc10.txt", f"reality 1\nfoundation emb10-child\nrests-on sha256 {fe}\n")
        fc = _sha256(self.work / "fc10.txt")
        for f in ("fe10.txt", "fm10.txt", "fc10.txt"):
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)[0], 9)
        for i, (th, fid) in enumerate([(h_emb, fe), (h_mic, fm)]):
            tf = f"t10-{i}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)

        proof = self.make_proof(fe, fm, h_emb, h_mic, "1e-9",
                                "embedded-projection discards env_hidden", "has-open-future")
        _write(self.work / "p-ns.txt", proof)
        # Signed under wrong namespace (and with undermine-scoped key)
        wrong_sig = self.sign("p-ns.txt", "reality-undermine-1")
        rc, out = self.run_v2("undermine-transform", "ledger", "p-ns.txt", wrong_sig, KEY_UNDERMINE,
                              "emb10.tsv", "mic10.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F5 condition=not-verified", out)

        # Valid transform namespace signature made by foundation-scoped key MUST fail!
        wrong_key_sig = self.sign("p-ns.txt", "reality-transform-1", key_namespace="reality-foundation-1")
        rc_wk, out_wk = self.run_v2("undermine-transform", "ledger", "p-ns.txt", wrong_key_sig, KEY_FOUND,
                                    "emb10.tsv", "mic10.tsv")
        self.assertEqual(rc_wk, 3, out_wk)
        self.assertIn("rule=F5 condition=not-verified", out_wk)

        # Tag mic10.tsv on emb10-child (transitively rests on emb10!) -> both-sides refused
        _write(self.work / "tag-both.txt",
               f"reality 1\ntag\ntable sha256 {h_mic}\nrests-on sha256 {fc}\n")
        self.assertEqual(self.run_v2("tag", "ledger", "tag-both.txt", self.sign("tag-both.txt", "reality-foundation-1"), KEY_FOUND)[0], 9)
        good_sig = self.sign("p-ns.txt", "reality-transform-1")
        rc2, out2 = self.run_v2("undermine-transform", "ledger", "p-ns.txt", good_sig, KEY_TRANSFORM,
                                "emb10.tsv", "mic10.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F11 condition=both-sides", out2)

    # --- Unified Cross-Domain Tests (AI Eval Span + Agent Gauge + Embedded Projection) ---

    def _write_eval_tsv(self, filename: str, scores: dict[str, float]) -> str:
        lines = ["entity\tscore"] + [f"{k}\t{v:.6g}" for k, v in scores.items()]
        _write(self.work / filename, "\n".join(lines) + "\n")
        return _sha256(self.work / filename)

    def _write_policy_tsv(self, filename: str, rows: tuple[tuple[int, ...], ...]) -> str:
        lines = ["env_vis\tr0\tr1\tself_signal\tnext_action"] + [
            "\t".join(str(x) for x in r) for r in rows
        ]
        _write(self.work / filename, "\n".join(lines) + "\n")
        return _sha256(self.work / filename)

    def _write_trace_tsv(self, filename: str, header: list[str], rows: tuple[tuple[int, ...], ...]) -> str:
        lines = ["\t".join(header)] + ["\t".join(str(x) for x in r) for r in rows]
        _write(self.work / filename, "\n".join(lines) + "\n")
        return _sha256(self.work / filename)

    def test_11_unified_ai_eval_gsm_span_reports_artifact_refuses_undermine(self) -> None:
        _, s_static, _ = D1._load_tsv_scores(D1.GSM_STATIC, "model", "accuracy_pct")
        _, s_noop, _ = D1._load_tsv_scores(D1.GSM_NOOP, "model", "accuracy_pct")
        hs = self._write_eval_tsv("gsm-static-scores.tsv", s_static)
        hn = self._write_eval_tsv("gsm-noop-scores.tsv", s_noop)
        shutil.copyfile(TABLES / "llm-gsm8k-100-open.tsv", self.work / "llm-gsm8k-100-open.tsv")
        ho = _sha256(self.work / "llm-gsm8k-100-open.tsv")

        _write(self.work / "f-gs.txt", "reality 1\nfoundation static-gsm8k-frame\n")
        _write(self.work / "f-gn.txt", "reality 1\nfoundation gsm-noop-frame\n")
        fgs, fgn = _sha256(self.work / "f-gs.txt"), _sha256(self.work / "f-gn.txt")
        _write(self.work / "f-open.txt", f"reality 1\nfoundation open-weights-readiness\nrests-on sha256 {fgs}\n")
        fop = _sha256(self.work / "f-open.txt")
        for f in ("f-gs.txt", "f-gn.txt", "f-open.txt"):
            rc, _ = self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9)

        for idx, (th, fid) in enumerate([(hs, fgs), (hn, fgn), (ho, fop)]):
            tf = f"tg-{idx}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            rc, _ = self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9)

        _write(self.work / "q-open.txt",
               f"reality 1\nquestion share-at-least\ntable sha256 {ho}\npredicate column-equals meets_80pct yes\nat-least 1 of 3\n")
        rc, _ = self.run_v2("propose", "ledger", "q-open.txt", "llm-gsm8k-100-open.tsv")
        self.assertEqual(rc, 8)
        rc, _ = self.run_v2("adopt", "ledger", "q-open.txt", self.sign("q-open.txt", "reality-adopt-1"), KEY_ADOPT, "llm-gsm8k-100-open.tsv")
        self.assertEqual(rc, 9)

        p_inv = self.make_proof(fgs, fgn, hs, hn, "0.5",
                                "equivalence-span discards-source perturbation_robustness discards-target memorized_shortcut",
                                "model-beats o1-preview GPT-4o-mini")
        _write(self.work / "p-gsm-inv.txt", p_inv)
        rc_inv, out_inv = self.run_v2("undermine-transform", "ledger", "p-gsm-inv.txt",
                                      self.sign("p-gsm-inv.txt", "reality-transform-1"), KEY_TRANSFORM,
                                      "gsm-static-scores.tsv", "gsm-noop-scores.tsv")
        self.assertEqual(rc_inv, 3, out_inv)
        self.assertIn("rule=F11 condition=probe-is-invariant", out_inv)

        p_flip = self.make_proof(fgn, fgs, hn, hs, "0.5",
                                 "equivalence-span discards-source memorized_shortcut discards-target perturbation_robustness",
                                 "model-clears-bar Gemma2-9b 80")
        _write(self.work / "p-gsm-flip.txt", p_flip)
        rc_fl, out_fl = self.run_v2("undermine-transform", "ledger", "p-gsm-flip.txt",
                                    self.sign("p-gsm-flip.txt", "reality-transform-1"), KEY_TRANSFORM,
                                    "gsm-noop-scores.tsv", "gsm-static-scores.tsv")
        self.assertEqual(rc_fl, 3, out_fl)
        self.assertIn("rule=F11 condition=claim-not-true-in-source", out_fl)

        p_art = self.make_proof(fgs, fgn, hs, hn, "0.5",
                                "equivalence-span discards-source perturbation_robustness discards-target memorized_shortcut",
                                "model-beats Phi-3-mini-128k-instruct Llama3-8b-instruct")
        _write(self.work / "p-gsm-art.txt", p_art)
        rc_v, out_v = self.run_v2("verify-proof", "p-gsm-art.txt", "gsm-static-scores.tsv", "gsm-noop-scores.tsv")
        self.assertEqual(rc_v, 14, out_v)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={fgs}", out_v)

        rc_u, out_u = self.run_v2("undermine-transform", "ledger", "p-gsm-art.txt",
                                  self.sign("p-gsm-art.txt", "reality-transform-1"), KEY_TRANSFORM,
                                  "gsm-static-scores.tsv", "gsm-noop-scores.tsv")
        self.assertEqual(rc_u, 19, out_u)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={fgs}", out_u)

        rc_c, out_c = self.run_v2("check", "ledger", "q-open.txt", "llm-gsm8k-100-open.tsv")
        self.assertEqual(rc_c, 0, out_c)
        self.assertIn("outcome=HOLDS ", out_c)
        self.assertIn("matching-1=8 rows-1=21", out_c)

    def test_12_unified_swebench_top_ranked_span_undermines_original_tests(self) -> None:
        _, s_orig, _ = D1._load_tsv_scores(D1.SWE_ORIG, "submission", "resolved_of_500")
        _, s_spec, _ = D1._load_tsv_scores(D1.SWE_SPEC, "submission", "resolved_of_500")
        ho = self._write_eval_tsv("swe-orig.tsv", s_orig)
        hs = self._write_eval_tsv("swe-spec.tsv", s_spec)
        f1, f2 = "1" * 64, "2" * 64

        # Permissionless verify-proof on real Nov 2026 SWE-bench #1 rank flip
        p_top = self.make_proof(f1, f2, ho, hs, "0.5",
                                "equivalence-span discards-source spec_alignment discards-target legacy_score",
                                "top-ranked 20251205_sonar-foundation-agent_claude-opus-4-5")
        _write(self.work / "p-swe-top.txt", p_top)
        rc, out = self.run_v2("verify-proof", "p-swe-top.txt", "swe-orig.tsv", "swe-spec.tsv")
        self.assertEqual(rc, 14, out)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={f1}", out)

        # Invariant pair refused
        p_inv = self.make_proof(f1, f2, ho, hs, "0.5",
                                "equivalence-span discards-source spec_alignment discards-target legacy_score",
                                "model-beats 20250928_trae_doubao_seed_code 20250710_bloop")
        _write(self.work / "p-swe-inv.txt", p_inv)
        rc2, out2 = self.run_v2("verify-proof", "p-swe-inv.txt", "swe-orig.tsv", "swe-spec.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F11 condition=probe-is-invariant", out2)

    def test_13_unified_agent_bit_gauge_undermines_coordinate_probe_refuses_causal_invariants(self) -> None:
        _, _, sm_pol, _ = D2.simulate_world()
        op_fwd = D2.BitGaugeShiftOp(1, 1, 1, 0, b0=0, b1=1)
        dist_pol = tuple(sorted(
            [(ev, *op_fwd.map_bits(r0, r1), sig, act) for ev, r0, r1, sig, act in sm_pol],
            key=lambda r: (r[0], r[1], r[2]),
        ))
        h_std = self._write_policy_tsv("pol-std.tsv", sm_pol)
        h_dist = self._write_policy_tsv("pol-dist.tsv", dist_pol)

        _write(self.work / "f-std.txt", "reality 1\nfoundation standard-basis-frame\n")
        _write(self.work / "f-dist.txt", "reality 1\nfoundation distributed-basis-frame\n")
        fstd, fdist = _sha256(self.work / "f-std.txt"), _sha256(self.work / "f-dist.txt")
        for f in ("f-std.txt", "f-dist.txt"):
            rc, _ = self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9)
        for idx, (th, fid) in enumerate([(h_std, fstd), (h_dist, fdist)]):
            tf = f"ta-{idx}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            rc, _ = self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)
            self.assertEqual(rc, 9)

        # Causal invariants MUST be refused
        for probe_str in ("causal-internal-sensitivity", "effective-internal-states"):
            p_inv = self.make_proof(fstd, fdist, h_std, h_dist, "1e-9",
                                    "bit-gauge 1 1 1 0 0 1 inverse bit-gauge 0 1 1 1 1 1",
                                    probe_str)
            _write(self.work / "p-ainv.txt", p_inv)
            rc, out = self.run_v2("undermine-transform", "ledger", "p-ainv.txt",
                                  self.sign("p-ainv.txt", "reality-transform-1"), KEY_TRANSFORM,
                                  "pol-std.tsv", "pol-dist.tsv")
            self.assertEqual(rc, 3, out)
            self.assertIn("rule=F11 condition=probe-is-invariant", out)

        # Singular (non-invertible) gauge matrix MUST be refused
        p_sing = self.make_proof(fstd, fdist, h_std, h_dist, "1e-9",
                                 "bit-gauge 1 0 1 0 0 0 inverse bit-gauge 1 0 1 0 0 0",
                                 "dedicated-slot-tracks 1")
        _write(self.work / "p-asing.txt", p_sing)
        rc_s, out_s = self.run_v2("verify-proof", "p-asing.txt", "pol-std.tsv", "pol-dist.tsv")
        self.assertEqual(rc_s, 3, out_s)
        self.assertIn("rule=F11 condition=transform-refused", out_s)

        # Coordinate probe is FRAME-ARTIFACT; claim demotion leaves the foundation intact
        p_slot = self.make_proof(fstd, fdist, h_std, h_dist, "1e-9",
                                 "bit-gauge 1 1 1 0 0 1 inverse bit-gauge 0 1 1 1 1 1",
                                 "dedicated-slot-tracks 1")
        _write(self.work / "p-aslot.txt", p_slot)
        rc_v, out_v = self.run_v2("verify-proof", "p-aslot.txt", "pol-std.tsv", "pol-dist.tsv")
        self.assertEqual(rc_v, 14, out_v)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={fstd}", out_v)

        rc_u, out_u = self.run_v2("undermine-transform", "ledger", "p-aslot.txt",
                                  self.sign("p-aslot.txt", "reality-transform-1"), KEY_TRANSFORM,
                                  "pol-std.tsv", "pol-dist.tsv")
        self.assertEqual(rc_u, 19, out_u)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={fstd}", out_u)
        rc_i, out_i = self.run_v2("impact", "ledger", fstd)
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)

    def test_14_unified_embedded_projection_undermines_open_future_and_rejects_mismatch(self) -> None:
        sm_trace, zombie_trace, _, _ = D2.simulate_world()
        emb_rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        h_emb = self._write_trace_tsv("emb.tsv", ["t", "env_vis", "r0", "r1", "action", "reward"], emb_rows)
        h_mic = self._write_trace_tsv("mic.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], sm_trace)
        h_bad = self._write_trace_tsv("badmic.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], zombie_trace)
        _write(self.work / "f-emb.txt", "reality 1\nfoundation embedded-view\n")
        _write(self.work / "f-mic.txt", "reality 1\nfoundation microstate-view\n")
        f1, f2 = _sha256(self.work / "f-emb.txt"), _sha256(self.work / "f-mic.txt")
        for f in ("f-emb.txt", "f-mic.txt"):
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)[0], 9)
        for i, (th, fid) in enumerate([(h_emb, f1), (h_mic, f2)]):
            tf = f"tem-{i}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)

        # Valid asymmetric lossy projection: Embedded HasOpenFuture=True -> Microstate HasOpenFuture=False
        p_ok = self.make_proof(f1, f2, h_emb, h_mic, "1e-9",
                               "embedded-projection discards env_hidden",
                               "has-open-future")
        _write(self.work / "p-emb.txt", p_ok)
        rc, out = self.run_v2("verify-proof", "p-emb.txt", "emb.tsv", "mic.tsv")
        self.assertEqual(rc, 14, out)
        self.assertIn(f"outcome=FRAME-ARTIFACT foundation={f1}", out)

        # Claim demotion marks has-open-future VALID-LOCAL-ONLY without tainting the reward measure
        _write(self.work / "q-emb.txt",
               f"reality 1\nquestion share-at-least\ntable sha256 {h_emb}\npredicate column-equals reward 1\nat-least 1 of 1\n")
        self.assertEqual(self.run_v2("propose", "ledger", "q-emb.txt", "emb.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "q-emb.txt", self.sign("q-emb.txt", "reality-adopt-1"), KEY_ADOPT, "emb.tsv")[0], 9)
        rc_u, out_u = self.run_v2("undermine-transform", "ledger", "p-emb.txt",
                                  self.sign("p-emb.txt", "reality-transform-1"), KEY_TRANSFORM, "emb.tsv", "mic.tsv")
        self.assertEqual(rc_u, 19, out_u)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={f1}", out_u)
        _write(self.work / "pq-open.txt", self.make_probe_query(f1, "has-open-future"))
        rc_p, out_p = self.run_v2("check-probe", "ledger", "pq-open.txt")
        self.assertEqual(rc_p, 19, out_p)
        rc_c, out_c = self.run_v2("check", "ledger", "q-emb.txt", "emb.tsv")
        self.assertEqual(rc_c, 0, out_c)
        self.assertIn("outcome=HOLDS ", out_c)
        rc_i, out_i = self.run_v2("impact", "ledger", f1)
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)

        # Mismatched microstate (zombie trace does NOT project to sm embedded trace!) -> REFUSED!
        p_bad = self.make_proof(f1, f2, h_emb, h_bad, "1e-9",
                                "embedded-projection discards env_hidden",
                                "has-open-future")
        _write(self.work / "p-embbad.txt", p_bad)
        rc2, out2 = self.run_v2("verify-proof", "p-embbad.txt", "emb.tsv", "badmic.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F11 condition=transform-refused", out2)

    def test_15_attack_cross_domain_morphism_probe_mismatch_refused(self) -> None:
        ids = self.setup_orbital_ledger()
        # Pairing physics origin-shift with eval probe model-beats MUST return closed F11 refusal!
        bad = self.make_proof(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                              "origin-shift Sun inverse origin-shift Earth",
                              "model-beats Earth Mars")
        _write(self.work / "p-cross.txt", bad)
        rc, out = self.run_v2("verify-proof", "p-cross.txt", "earth-vectors.tsv", "sun-vectors.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F11 condition=transform-refused", out)

    def test_16_unified_single_ledger_holds_all_three_domains_simultaneously(self) -> None:
        """One single ledger holds Physics (shift graph), AI Eval (span proof), and Agent/Observer
        (gauge shift graph + asymmetric embedded-projection undermine with live blob replay)."""
        ids = self.setup_orbital_ledger()
        s_phys = self.make_shift_edge(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                                      "origin-shift Sun inverse origin-shift Earth")
        _write(self.work / "s-phys.txt", s_phys)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-phys.txt",
                                     self.sign("s-phys.txt", "reality-shift-1"), KEY_SHIFT,
                                     "earth-vectors.tsv", "sun-vectors.tsv")[0], 9)

        _, s_static, _ = D1._load_tsv_scores(D1.GSM_STATIC, "model", "accuracy_pct")
        _, s_noop, _ = D1._load_tsv_scores(D1.GSM_NOOP, "model", "accuracy_pct")
        hs = self._write_eval_tsv("g-s.tsv", s_static)
        hn = self._write_eval_tsv("g-n.tsv", s_noop)
        p_eval = self.make_proof("1" * 64, "2" * 64, hs, hn, "0.5",
                                 "equivalence-span discards-source perturbation_robustness discards-target memorized_shortcut",
                                 "model-clears-bar Gemma2-9b 80")
        _write(self.work / "u-eval.txt", p_eval)
        rc_ev, out_ev = self.run_v2("verify-proof", "u-eval.txt", "g-s.tsv", "g-n.tsv")
        self.assertEqual(rc_ev, 14, out_ev)

        sm_trace, _, sm_pol, _ = D2.simulate_world()
        op_fwd = D2.BitGaugeShiftOp(1, 1, 1, 0, b0=0, b1=1)
        dist_pol = tuple(sorted(
            [(ev, *op_fwd.map_bits(r0, r1), sig, act) for ev, r0, r1, sig, act in sm_pol],
            key=lambda r: (r[0], r[1], r[2]),
        ))
        ha1 = self._write_policy_tsv("a1.tsv", sm_pol)
        ha2 = self._write_policy_tsv("a2.tsv", dist_pol)
        emb_rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        h_emb = self._write_trace_tsv("emb.tsv", ["t", "env_vis", "r0", "r1", "action", "reward"], emb_rows)
        h_mic = self._write_trace_tsv("mic.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], sm_trace)
        _write(self.work / "fa1.txt", "reality 1\nfoundation agent-std-basis\n")
        _write(self.work / "fa2.txt", "reality 1\nfoundation agent-dist-basis\n")
        _write(self.work / "femb.txt", "reality 1\nfoundation agent-emb\n")
        _write(self.work / "fmic.txt", "reality 1\nfoundation agent-mic\n")
        fa1, fa2 = _sha256(self.work / "fa1.txt"), _sha256(self.work / "fa2.txt")
        femb, fmic = _sha256(self.work / "femb.txt"), _sha256(self.work / "fmic.txt")
        for f in ("fa1.txt", "fa2.txt", "femb.txt", "fmic.txt"):
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)[0], 9)
        for i, (th, fid) in enumerate([(ha1, fa1), (ha2, fa2), (h_emb, femb), (h_mic, fmic)]):
            tf = f"tau-{i}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)
        s_ag = self.make_shift_edge(fa1, fa2, ha1, ha2, "1e-9", "bit-gauge 1 1 1 0 0 1 inverse bit-gauge 0 1 1 1 1 1")
        _write(self.work / "s-ag.txt", s_ag)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-ag.txt",
                                     self.sign("s-ag.txt", "reality-shift-1"), KEY_SHIFT, "a1.tsv", "a2.tsv")[0], 9)
        p_emb = self.make_proof(femb, fmic, h_emb, h_mic, "1e-9", "embedded-projection discards env_hidden", "has-open-future")
        _write(self.work / "u-emb.txt", p_emb)
        rc3, out3 = self.run_v2("undermine-transform", "ledger", "u-emb.txt",
                                self.sign("u-emb.txt", "reality-transform-1"), KEY_TRANSFORM, "emb.tsv", "mic.tsv")
        self.assertEqual(rc3, 19, out3)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={femb}", out3)

        _write(self.work / "pq-p.txt", self.make_probe_query(ids["fe"], "has-retrograde Mars"))
        self.assertEqual(self.run_v2("check-probe", "ledger", "pq-p.txt")[0], 14)
        _write(self.work / "pq-a.txt", self.make_probe_query(fa1, "effective-internal-states"))
        self.assertEqual(self.run_v2("check-probe", "ledger", "pq-a.txt")[0], 16)
        rc_i, out_i = self.run_v2("impact", "ledger", femb)
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)

    # --- Rule F12: Multi-Hop Shift Graph (adopt-shift / check-probe) & compare-models ---

    def make_shift_edge(self, src_f: str, tgt_f: str, src_t: str, tgt_t: str, eps: str, shift: str) -> str:
        return (
            "reality 2\n"
            "shift-edge\n"
            f"source-foundation sha256 {src_f}\n"
            f"target-foundation sha256 {tgt_f}\n"
            f"source-table sha256 {src_t}\n"
            f"target-table sha256 {tgt_t}\n"
            f"epsilon {eps}\n"
            f"shift {shift}\n"
        )

    def make_probe_query(self, fid: str, probe: str) -> str:
        return f"reality 2\nprobe-query\nfoundation sha256 {fid}\nprobe {probe}\n"

    def test_17_rule_f12_multi_hop_nasa_triangle_and_2hop_probe_queries(self) -> None:
        ids = self.setup_orbital_ledger()
        # Adopt 3 edges forming the full real NASA/JPL triangle: Earth <-> Sun <-> Drift <-> Earth
        s_es = self.make_shift_edge(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                                    "origin-shift Sun inverse origin-shift Earth")
        s_sd = self.make_shift_edge(ids["fs"], ids["fd"], ids["h_vs"], ids["h_vd"], "1e-9",
                                    "galilean-boost 0.01 -0.005 0.0 inverse galilean-boost -0.01 0.005 0.0")
        s_ed = self.make_shift_edge(ids["fe"], ids["fd"], ids["h_ve"], ids["h_vd"], "1e-9",
                                    "composite-origin-galilean Sun 0.01 -0.005 0.0 inverse -0.01 0.005 0.0 Earth")
        for fname, text, t1, t2 in (
            ("s-es.txt", s_es, "earth-vectors.tsv", "sun-vectors.tsv"),
            ("s-sd.txt", s_sd, "sun-vectors.tsv", "drift-vectors.tsv"),
            ("s-ed.txt", s_ed, "earth-vectors.tsv", "drift-vectors.tsv"),
        ):
            _write(self.work / fname, text)
            rc, out = self.run_v2("adopt-shift", "ledger", fname, self.sign(fname, "reality-shift-1"), KEY_SHIFT, t1, t2)
            self.assertEqual(rc, 9, out)

        # Earned 3-frame invariants (permissionless check-probe!)
        for probe_str in ("pairwise-distance Earth Mars", "triangle-angle Sun Earth Mars"):
            _write(self.work / "pq.txt", self.make_probe_query(ids["fe"], probe_str))
            rc, out = self.run_v2("check-probe", "ledger", "pq.txt")
            self.assertEqual(rc, 16, out)
            self.assertEqual(out, f"outcome=INVARIANT-UNDER foundation={ids['fe']} frames=3 transforms=3")

        # Frame artifacts caught across the multi-hop graph
        _write(self.work / "pq-retro.txt", self.make_probe_query(ids["fe"], "has-retrograde Mars"))
        rc_r, out_r = self.run_v2("check-probe", "ledger", "pq-retro.txt")
        self.assertEqual(rc_r, 14, out_r)
        self.assertEqual(out_r, f"outcome=FRAME-ARTIFACT foundation={ids['fe']}")

        _write(self.work / "pq-sun.txt", self.make_probe_query(ids["fs"], "body-at-rest Sun"))
        rc_s, out_s = self.run_v2("check-probe", "ledger", "pq-sun.txt")
        self.assertEqual(rc_s, 14, out_s)
        self.assertEqual(out_s, f"outcome=FRAME-ARTIFACT foundation={ids['fs']}")

    def test_18_rule_f12_refuses_broken_triangle_holonomy_and_duplicate_shift(self) -> None:
        ids = self.setup_orbital_ledger()
        s_es = self.make_shift_edge(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                                    "origin-shift Sun inverse origin-shift Earth")
        s_sd = self.make_shift_edge(ids["fs"], ids["fd"], ids["h_vs"], ids["h_vd"], "1e-9",
                                    "galilean-boost 0.01 -0.005 0.0 inverse galilean-boost -0.01 0.005 0.0")
        _write(self.work / "s-es.txt", s_es)
        _write(self.work / "s-sd.txt", s_sd)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-es.txt",
                                     self.sign("s-es.txt", "reality-shift-1"), KEY_SHIFT,
                                     "earth-vectors.tsv", "sun-vectors.tsv")[0], 9)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-sd.txt",
                                     self.sign("s-sd.txt", "reality-shift-1"), KEY_SHIFT,
                                     "sun-vectors.tsv", "drift-vectors.tsv")[0], 9)

        # Duplicate shift edge refused
        rc_dup, out_dup = self.run_v2("adopt-shift", "ledger", "s-es.txt",
                                      self.sign("s-es.txt", "reality-shift-1"), KEY_SHIFT,
                                      "earth-vectors.tsv", "sun-vectors.tsv")
        self.assertEqual(rc_dup, 3, out_dup)
        self.assertIn("rule=F12 condition=duplicate-shift", out_dup)

        # Cheated triangle closure (wrong boost 0.05 instead of 0.01) refused!
        s_cheat = self.make_shift_edge(ids["fe"], ids["fd"], ids["h_ve"], ids["h_vd"], "1e-9",
                                       "composite-origin-galilean Sun 0.05 -0.005 0.0 inverse -0.05 0.005 0.0 Earth")
        _write(self.work / "s-cheat.txt", s_cheat)
        rc_c, out_c = self.run_v2("adopt-shift", "ledger", "s-cheat.txt",
                                  self.sign("s-cheat.txt", "reality-shift-1"), KEY_SHIFT,
                                  "earth-vectors.tsv", "drift-vectors.tsv")
        self.assertEqual(rc_c, 3, out_c)
        self.assertIn("rule=F12 ", out_c)

    def test_19_rule_f12_2hop_agent_gauge_chain_and_tampered_blob_fails_closed(self) -> None:
        _, _, p0, _ = D2.simulate_world()
        op1 = D2.BitGaugeShiftOp(1, 1, 1, 0, b0=0, b1=1)
        op2 = D2.BitGaugeShiftOp(1, 0, 0, 1, b0=1, b1=0)  # bit-flip r0 (distinct table!)
        p1 = tuple(sorted([(ev, *op1.map_bits(r0, r1), sig, act) for ev, r0, r1, sig, act in p0], key=lambda r: r[:3]))
        p2 = tuple(sorted([(ev, *op2.map_bits(r0, r1), sig, act) for ev, r0, r1, sig, act in p1], key=lambda r: r[:3]))

        h0 = self._write_policy_tsv("b0.tsv", p0)
        h1 = self._write_policy_tsv("b1.tsv", p1)
        h2 = self._write_policy_tsv("b2.tsv", p2)

        fids = []
        for idx, (fname, th) in enumerate([("fb0.txt", h0), ("fb1.txt", h1), ("fb2.txt", h2)]):
            _write(self.work / fname, f"reality 1\nfoundation basis-{idx}\n")
            fid = _sha256(self.work / fname)
            fids.append(fid)
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", fname,
                                         self.sign(fname, "reality-foundation-1"), KEY_FOUND)[0], 9)
            tf = f"tb-{idx}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)

        # Adopt 2-hop chain B0 <-> B1 <-> B2
        s01 = self.make_shift_edge(fids[0], fids[1], h0, h1, "1e-9", "bit-gauge 1 1 1 0 0 1 inverse bit-gauge 0 1 1 1 1 1")
        s12 = self.make_shift_edge(fids[1], fids[2], h1, h2, "1e-9", "bit-gauge 1 0 0 1 1 0 inverse bit-gauge 1 0 0 1 1 0")
        _write(self.work / "s01.txt", s01)
        _write(self.work / "s12.txt", s12)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s01.txt", self.sign("s01.txt", "reality-shift-1"), KEY_SHIFT, "b0.tsv", "b1.tsv")[0], 9)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s12.txt", self.sign("s12.txt", "reality-shift-1"), KEY_SHIFT, "b1.tsv", "b2.tsv")[0], 9)

        _write(self.work / "q-inv.txt", self.make_probe_query(fids[0], "effective-internal-states"))
        rc, out = self.run_v2("check-probe", "ledger", "q-inv.txt")
        self.assertEqual(rc, 16, out)
        self.assertEqual(out, f"outcome=INVARIANT-UNDER foundation={fids[0]} frames=3 transforms=2")

        # Tamper 1 byte in blob h2 -> MUST fail closed (LEDGER-UNREADABLE, exit 6)!
        b2_blob = self.work / "ledger" / "blobs" / h2
        raw = bytearray(b2_blob.read_bytes())
        raw[-2] = ord("0") if raw[-2] != ord("0") else ord("1")
        b2_blob.write_bytes(bytes(raw))

        rc2, out2 = self.run_v2("check-probe", "ledger", "q-inv.txt")
        self.assertEqual(rc2, 6, out2)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=blob-unreadable", out2)

        # Delete blob h2 -> MUST fail closed (LEDGER-UNREADABLE, exit 6)!
        b2_blob.unlink()
        rc3, out3 = self.run_v2("check-probe", "ledger", "q-inv.txt")
        self.assertEqual(rc3, 6, out3)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=blob-unreadable", out3)

    def test_20_rule_f12_compare_models_galileo_venus_tie_and_ptolemy_failure(self) -> None:
        import math
        times, earth_v = parse_vectors(SRC / "horizons-earth-from-sun-vectors.txt")
        _, mars_v = parse_vectors(SRC / "horizons-mars-from-sun-vectors.txt")
        _, venus_v = parse_vectors(SRC / "horizons-venus-from-sun-vectors.txt")
        mars_obs = parse_mars_obs(SRC / "horizons-mars-from-earth-obs.txt")
        venus_ph, venus_obs = parse_venus_obs(SRC / "horizons-venus-from-earth-obs.txt")
        sun_v = tuple((0.0, 0.0, 0.0, 0.0, 0.0, 0.0) for _ in times)

        tycho_sun = tuple(tuple(-c for c in e) for e in earth_v)
        tycho_mars = tuple(tuple(m[k] - e[k] for k in range(6)) for m, e in zip(mars_v, earth_v))
        tycho_venus = tuple(tuple(v[k] - e[k] for k in range(6)) for v, e in zip(venus_v, earth_v))
        ptol_venus = []
        for e_vec, v_vec in zip(earth_v, venus_v):
            dx, dy, dz = v_vec[0] - e_vec[0], v_vec[1] - e_vec[1], v_vec[2] - e_vec[2]
            scale = 0.35 / math.sqrt(dx * dx + dy * dy + dz * dz)
            ptol_venus.append((dx * scale, dy * scale, dz * scale, 0.0, 0.0, 0.0))

        # Write observed Galileo sky TSV + 3 candidate kinematic TSVs
        sky_lines = ["t\tlon_Mars\tlon_Venus\tvenus_phase"] + [
            f"{t:.6f}\t{ml:.8g}\t{vl:.8g}\t{vp:.8g}"
            for t, ml, vl, vp in zip(times, mars_obs, venus_obs, venus_ph)
        ]
        _write(self.work / "sky-galileo.tsv", "\n".join(sky_lines) + "\n")
        _write(self.work / "m-cop.tsv", _format_kinematic_tsv(times, {"Sun": sun_v, "Earth": earth_v, "Mars": mars_v, "Venus": venus_v}))
        _write(self.work / "m-tycho.tsv", _format_kinematic_tsv(times, {"Sun": tycho_sun, "Earth": sun_v, "Mars": tycho_mars, "Venus": tycho_venus}))
        _write(self.work / "m-ptol.tsv", _format_kinematic_tsv(times, {"Sun": tycho_sun, "Earth": sun_v, "Mars": tycho_mars, "Venus": tuple(ptol_venus)}))

        h_obs = _sha256(self.work / "sky-galileo.tsv")
        h_cop, h_tycho, h_ptol = _sha256(self.work / "m-cop.tsv"), _sha256(self.work / "m-tycho.tsv"), _sha256(self.work / "m-ptol.tsv")

        # 20a. Ptolemy alone -> PROJECTION-FAILED (exit 18)
        spec_p = (
            f"reality 2\nmodel-comparison\nobserved-table sha256 {h_obs}\nepsilon 0.5\n"
            f"projection sky-angles Earth Mars Venus venus-phase discards radial_distance\n"
            f"candidate-table sha256 {h_ptol}\n"
        )
        _write(self.work / "mc-p.txt", spec_p)
        rc1, out1 = self.run_v2("compare-models", "mc-p.txt", "sky-galileo.tsv", "m-ptol.tsv")
        self.assertEqual(rc1, 18, out1)
        self.assertIn("outcome=PROJECTION-FAILED ", out1)
        self.assertIn("passing=0 tested=1", out1)

        # 20b. All 3 models -> UNDERDETERMINED (Copernicus & Tycho tie; Ptolemy fails -> passing=2 tested=3, exit 17)
        spec_3 = spec_p + f"candidate-table sha256 {h_cop}\ncandidate-table sha256 {h_tycho}\n"
        _write(self.work / "mc-3.txt", spec_3)
        rc2, out2 = self.run_v2("compare-models", "mc-3.txt", "sky-galileo.tsv", "m-ptol.tsv", "m-cop.tsv", "m-tycho.tsv")
        self.assertEqual(rc2, 17, out2)
        self.assertIn("outcome=UNDERDETERMINED ", out2)
        self.assertIn("passing=2 tested=3", out2)

        # 20c. Duplicate candidate table hash -> REFUSED (same-table, exit 3)
        spec_dup = (
            f"reality 2\nmodel-comparison\nobserved-table sha256 {h_obs}\nepsilon 0.5\n"
            f"projection sky-angles Earth Mars Venus venus-phase discards radial_distance\n"
            f"candidate-table sha256 {h_cop}\ncandidate-table sha256 {h_cop}\n"
        )
        _write(self.work / "mc-dup.txt", spec_dup)
        rc3, out3 = self.run_v2("compare-models", "mc-dup.txt", "sky-galileo.tsv", "m-cop.tsv", "m-cop.tsv")
        self.assertEqual(rc3, 3, out3)
        self.assertIn("rule=F12 condition=same-table", out3)

    def test_21_rule_f12_compare_models_agent_vs_zombie_external_io_underdetermined(self) -> None:
        sm_trace, zombie_trace, _, _ = D2.simulate_world()
        io_rows = tuple((t, ev, act, rew) for t, ev, _eh, _r0, _r1, act, rew in sm_trace)
        h_io = self._write_trace_tsv("obs-io.tsv", ["t", "env_vis", "action", "reward"], io_rows)
        h_sm = self._write_trace_tsv("m-sm.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], sm_trace)
        h_z = self._write_trace_tsv("m-z.tsv", ["t", "env_vis", "env_hid", "r0", "r1", "action", "reward"], zombie_trace)

        spec = (
            f"reality 2\nmodel-comparison\nobserved-table sha256 {h_io}\nepsilon 1e-9\n"
            f"projection external-io discards internal_registers\n"
            f"candidate-table sha256 {h_sm}\ncandidate-table sha256 {h_z}\n"
        )
        _write(self.work / "mc-io.txt", spec)
        rc, out = self.run_v2("compare-models", "mc-io.txt", "obs-io.tsv", "m-sm.tsv", "m-z.tsv")
        self.assertEqual(rc, 17, out)
        self.assertIn("outcome=UNDERDETERMINED ", out)
        self.assertIn("passing=2 tested=2", out)

    def test_22_cli_expr_ast_nn_rotation_and_thermo_3cycle(self) -> None:
        import math
        # 22a. Continuous NN orthogonal rotation via `shift expr-map`
        th = 0.7
        c, s = f"{math.cos(th):.15g}", f"{math.sin(th):.15g}"
        ns = f"{-math.sin(th):.15g}"
        std_rows = [(1.0, 0.5, 1.0, 0.0), (2.0, -1.0, 1.0, 0.0), (-1.5, 2.0, 1.0, 0.0)]
        rot_rows = [
            (math.cos(th) * h0 - math.sin(th) * h1, math.sin(th) * h0 + math.cos(th) * h1,
             math.cos(th) * w0 - math.sin(th) * w1, math.sin(th) * w0 + math.cos(th) * w1)
            for h0, h1, w0, w1 in std_rows
        ]
        _write(self.work / "nn-std.tsv", "h0\th1\tw0\tw1\n" + "\n".join("\t".join(f"{v:.15g}" for v in r) for r in std_rows) + "\n")
        _write(self.work / "nn-rot.tsv", "h0\th1\tw0\tw1\n" + "\n".join("\t".join(f"{v:.15g}" for v in r) for r in rot_rows) + "\n")
        hs, hr = _sha256(self.work / "nn-std.tsv"), _sha256(self.work / "nn-rot.tsv")
        f1, f2 = "1" * 64, "2" * 64
        shift_expr = (
            f"expr-map h0=sub(mul({c},h0),mul({s},h1)) h1=add(mul({s},h0),mul({c},h1)) "
            f"w0=sub(mul({c},w0),mul({s},w1)) w1=add(mul({s},w0),mul({c},w1)) "
            f"inverse h0=sub(mul({c},h0),mul({ns},h1)) h1=add(mul({ns},h0),mul({c},h1)) "
            f"w0=sub(mul({c},w0),mul({ns},w1)) w1=add(mul({ns},w0),mul({c},w1))"
        )
        # Single neuron h0 -> FRAME-ARTIFACT (exit 14)
        _write(self.work / "p-nn-art.txt", self.make_proof(f1, f2, hs, hr, "1e-9", shift_expr, "expr series h0"))
        rc1, out1 = self.run_v2("verify-proof", "p-nn-art.txt", "nn-std.tsv", "nn-rot.tsv")
        self.assertEqual(rc1, 14, out1)
        # Linear readout w . h -> INVARIANT (refused under F11, exit 3)
        _write(self.work / "p-nn-inv.txt", self.make_proof(f1, f2, hs, hr, "1e-9", shift_expr, "expr series add(mul(w0,h0),mul(w1,h1))"))
        rc2, out2 = self.run_v2("verify-proof", "p-nn-inv.txt", "nn-std.tsv", "nn-rot.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F11 condition=probe-is-invariant", out2)

    def test_23_cli_dist_log_jensen_flip_and_median_invariant(self) -> None:
        import math
        lin = [("Skewed_A", v) for v in (2.0, 2.0, 2.0, 2.0, 100.0)] + [("Steady_B", v) for v in (10.0,) * 5]
        log = [(k, math.log(v)) for k, v in lin]
        _write(self.work / "d-lin.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.15g}" for k, v in lin) + "\n")
        _write(self.work / "d-log.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.15g}" for k, v in log) + "\n")
        hl, hg = _sha256(self.work / "d-lin.tsv"), _sha256(self.work / "d-log.tsv")
        f1, f2 = "a" * 64, "b" * 64

        # MeanBeats flips under Linear <-> Log -> FRAME-ARTIFACT (exit 14)
        _write(self.work / "p-dmean.txt", self.make_proof(f1, f2, hl, hg, "1e-6", "dist-log inverse dist-exp", "dist-mean-beats Skewed_A Steady_B"))
        rc1, out1 = self.run_v2("verify-proof", "p-dmean.txt", "d-lin.tsv", "d-log.tsv")
        self.assertEqual(rc1, 14, out1)

        # MedianBeats survives -> REFUSED probe-is-invariant (exit 3)
        _write(self.work / "p-dmed.txt", self.make_proof(f1, f2, hl, hg, "1e-6", "dist-log inverse dist-exp", "dist-median-beats Steady_B Skewed_A"))
        rc2, out2 = self.run_v2("verify-proof", "p-dmed.txt", "d-lin.tsv", "d-log.tsv")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F11 condition=probe-is-invariant", out2)

    def test_24_cli_compare_models_dist_sampling_resolution_n12_vs_n2000(self) -> None:
        def write_samp(name: str, vals: tuple[float, ...]) -> str:
            _write(self.work / name, "entity\tsample\n" + "\n".join(f"Y\t{v:.12g}" for v in vals) + "\n")
            return _sha256(self.work / name)

        ha = write_samp("ta.tsv", PR._det_noisy_samples(0.50, 0.35, 200))
        hb = write_samp("tb.tsv", PR._det_noisy_samples(0.56, 0.35, 200))
        h12 = write_samp("obs12.tsv", PR._det_noisy_samples(0.50, 0.35, 12))
        h2k = write_samp("obs2k.tsv", PR._det_noisy_samples(0.50, 0.35, 2000))

        spec12 = (
            f"reality 2\nmodel-comparison\nobserved-table sha256 {h12}\nepsilon 0.005\n"
            f"projection dist-noise discards unobserved_population\n"
            f"candidate-table sha256 {ha}\ncandidate-table sha256 {hb}\n"
        )
        _write(self.work / "mc12.txt", spec12)
        rc1, out1 = self.run_v2("compare-models", "mc12.txt", "obs12.tsv", "ta.tsv", "tb.tsv")
        self.assertEqual(rc1, 17, out1)
        self.assertIn("outcome=UNDERDETERMINED ", out1)
        self.assertIn("passing=2 tested=2", out1)

        spec2k = spec12.replace(h12, h2k)
        _write(self.work / "mc2k.txt", spec2k)
        rc2, out2 = self.run_v2("compare-models", "mc2k.txt", "obs2k.tsv", "ta.tsv", "tb.tsv")
        self.assertEqual(rc2, 15, out2)
        self.assertIn("outcome=UNCONTESTED ", out2)
        self.assertIn("passing=1 tested=2", out2)

    # --- Hardening regression tests (audit items 1-4) ---

    def test_25_hardening_symmetric_flip_cannot_undermine_either_foundation(self) -> None:
        ids = self.setup_orbital_ledger()
        p1 = self.make_proof(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                             "origin-shift Sun inverse origin-shift Earth", "body-at-rest Earth")
        p2 = self.make_proof(ids["fs"], ids["fe"], ids["h_vs"], ids["h_ve"], "1e-9",
                             "origin-shift Earth inverse origin-shift Sun", "body-at-rest Sun")
        _write(self.work / "pe1.txt", p1)
        _write(self.work / "pe2.txt", p2)
        rc1, out1 = self.run_v2("undermine-transform", "ledger", "pe1.txt",
                                self.sign("pe1.txt", "reality-transform-1"), KEY_TRANSFORM,
                                "earth-vectors.tsv", "sun-vectors.tsv")
        rc2, out2 = self.run_v2("undermine-transform", "ledger", "pe2.txt",
                                self.sign("pe2.txt", "reality-transform-1"), KEY_TRANSFORM,
                                "sun-vectors.tsv", "earth-vectors.tsv")
        self.assertEqual(rc1, 19, out1)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={ids['fe']}", out1)
        self.assertEqual(rc2, 19, out2)
        self.assertIn(f"outcome=VALID-LOCAL-ONLY foundation={ids['fs']}", out2)
        rc_i, out_i = self.run_v2("impact", "ledger", ids["fe"])
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)
        rc_j, out_j = self.run_v2("impact", "ledger", ids["fs"])
        self.assertEqual(rc_j, 13, out_j)
        self.assertIn("undermined=no", out_j)

    def test_26_hardening_non_boolean_probes_refused_in_both_directions(self) -> None:
        s1 = "entity\tsample\n" + "\n".join(f"A\t{80 + i}\nB\t{10 + i}" for i in range(10)) + "\n"
        s2 = "entity\tsample\n" + "\n".join(f"A\t{10 + i}\nB\t{80 + i}" for i in range(10)) + "\n"
        _write(self.work / "d1.tsv", s1)
        _write(self.work / "d2.tsv", s2)
        hs1, hs2 = _sha256(self.work / "d1.tsv"), _sha256(self.work / "d2.tsv")
        _write(self.work / "fd1.txt", "reality 1\nfoundation d1\n")
        _write(self.work / "fd2.txt", "reality 1\nfoundation d2\n")
        f1, f2 = _sha256(self.work / "fd1.txt"), _sha256(self.work / "fd2.txt")
        for f in ("fd1.txt", "fd2.txt"):
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)[0], 9)
        for i, (th, fid) in enumerate([(hs1, f1), (hs2, f2)]):
            tf = f"td-{i}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)

        for nm, sf, tf_, st, tt, d1, d2, t1, t2 in (
            ("pd1.txt", f1, f2, hs1, hs2, "a", "b", "d1.tsv", "d2.tsv"),
            ("pd2.txt", f2, f1, hs2, hs1, "b", "a", "d2.tsv", "d1.tsv"),
        ):
            _write(self.work / nm, self.make_proof(sf, tf_, st, tt, "0.5",
                                                   f"dist-span discards-source {d1} discards-target {d2}",
                                                   "dist-stat-beats A B"))
            rc, out = self.run_v2("undermine-transform", "ledger", nm,
                                  self.sign(nm, "reality-transform-1"), KEY_TRANSFORM, t1, t2)
            self.assertEqual(rc, 19, out)
            self.assertIn("outcome=VALID-LOCAL-ONLY", out)

    def test_27_hardening_v1_undermine_replays_witness_blobs_fail_closed(self) -> None:
        _write(self.work / "t1.tsv", "id\tc\n1\tx\n")
        _write(self.work / "t2.tsv", "id\tc\n2\tx\n")
        _write(self.work / "t3.tsv", "id\tc\n3\ty\n")
        ht1, ht2, ht3 = _sha256(self.work / "t1.tsv"), _sha256(self.work / "t2.tsv"), _sha256(self.work / "t3.tsv")
        _write(self.work / "fa.txt", "reality 1\nfoundation fa\n")
        _write(self.work / "fb.txt", "reality 1\nfoundation fb\n")
        fa, fb = _sha256(self.work / "fa.txt"), _sha256(self.work / "fb.txt")
        for f in ("fa.txt", "fb.txt"):
            self.assertEqual(self.run_v2("adopt-foundation", "ledger", f, self.sign(f, "reality-foundation-1"), KEY_FOUND)[0], 9)
        for i, (th, fid) in enumerate([(ht1, fa), (ht2, fb), (ht3, fb)]):
            tf = f"tw-{i}.txt"
            _write(self.work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            self.assertEqual(self.run_v2("tag", "ledger", tf, self.sign(tf, "reality-foundation-1"), KEY_FOUND)[0], 9)

        # Legitimate DOES-NOT-HOLD witness (t1 vs t3) stores blobs and replays cleanly
        w_bad_text = f"reality 1\nquestion share-agrees\ntable sha256 {ht1}\ntable sha256 {ht3}\npredicate column-equals c x\n"
        _write(self.work / "w-bad.txt", w_bad_text)
        wid_bad = _sha256(self.work / "w-bad.txt")
        self.assertEqual(self.run_v2("propose", "ledger", "w-bad.txt", "t1.tsv", "t3.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "w-bad.txt", self.sign("w-bad.txt", "reality-adopt-1"), KEY_ADOPT, "t1.tsv", "t3.tsv")[0], 9)
        _write(self.work / "u-ok.txt", f"reality 1\nundermine\nfoundation sha256 {fa}\nwitness sha256 {wid_bad}\n")
        self.assertEqual(self.run_v2("undermine", "ledger", "u-ok.txt", self.sign("u-ok.txt", "reality-undermine-1"), KEY_UNDERMINE, "w-bad.txt", "t1.tsv", "t3.tsv")[0], 11)
        rc_i0, out_i0 = self.run_v2("impact", "ledger", fa)
        self.assertEqual(rc_i0, 13, out_i0)
        self.assertIn("undermined=yes", out_i0)

        # Deleting a witness blob fails closed
        blob3 = self.work / "ledger" / "blobs" / ht3
        saved3 = blob3.read_bytes()
        blob3.unlink()
        rc_del, out_del = self.run_v2("impact", "ledger", fa)
        self.assertEqual(rc_del, 6, out_del)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=blob-unreadable", out_del)
        blob3.write_bytes(saved3)

        # Direct log injection of a HOLDS witness (t1 vs t2) with blobs fails closed
        w_ok_text = f"reality 1\nquestion share-agrees\ntable sha256 {ht1}\ntable sha256 {ht2}\npredicate column-equals c x\n"
        _write(self.work / "w-ok.txt", w_ok_text)
        wid_ok = _sha256(self.work / "w-ok.txt")
        self.assertEqual(self.run_v2("propose", "ledger", "w-ok.txt", "t1.tsv", "t2.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "w-ok.txt", self.sign("w-ok.txt", "reality-adopt-1"), KEY_ADOPT, "t1.tsv", "t2.tsv")[0], 9)
        u_inj_text = f"reality 1\nundermine\nfoundation sha256 {fb}\nwitness sha256 {wid_ok}\n"
        _write(self.work / "u-inj.txt", u_inj_text)
        sig_inj = (self.work / self.sign("u-inj.txt", "reality-undermine-1")).read_text(encoding="ascii")
        (self.work / "ledger" / "blobs" / ht2).write_bytes((self.work / "t2.tsv").read_bytes())
        with open(self.work / "ledger" / "log", "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "kind": "undermine", "undermine": u_inj_text, "witness": w_ok_text,
                "adopter": KEY_UNDERMINE, "signature": sig_inj,
            }) + "\n")
        rc_inj, out_inj = self.run_v2("impact", "ledger", fb)
        self.assertEqual(rc_inj, 6, out_inj)
        self.assertIn("outcome=LEDGER-UNREADABLE condition=hash-chain-broken", out_inj)

    def test_28_hardening_adopters_requires_explicit_namespace_pinning(self) -> None:
        pub = (self.work / f"key_{KEY_FOUND}.pub").read_text(encoding="ascii").split()
        _write(self.work / "f1.txt", "reality 1\nfoundation nstest\n")
        sig = self.sign("f1.txt", "reality-foundation-1")
        for bad_line in (
            f"{KEY_FOUND} {pub[0]} {pub[1]}\n",
            f"{KEY_FOUND} namespaces=reality-foundation-1 {pub[0]} {pub[1]}\n",
            f'{KEY_FOUND} namespaces="*" {pub[0]} {pub[1]}\n',
            f'{KEY_FOUND} namespaces="reality-unknown-1" {pub[0]} {pub[1]}\n',
            f'{KEY_FOUND} namespaces="reality-foundation-1",namespaces="reality-shift-1" {pub[0]} {pub[1]}\n',
        ):
            _write(self.work / "ledger" / "adopters", bad_line)
            rc, out = self.run_v2("adopt-foundation", "ledger", "f1.txt", sig, KEY_FOUND)
            self.assertEqual(rc, 6, out)
            self.assertEqual(out, "outcome=LEDGER-UNREADABLE condition=adopters-unpinned")

    def test_29_hardening_f12_parse_float_emits_rule_f12(self) -> None:
        f1, f2, t1, t2 = "a" * 64, "b" * 64, "c" * 64, "d" * 64
        _write(self.work / "s-eps.txt", self.make_shift_edge(f1, f2, t1, t2, "1e999", "origin-shift Sun inverse origin-shift Earth"))
        rc1, out1 = self.run_v2("adopt-shift", "ledger", "s-eps.txt", self.sign("s-eps.txt", "reality-shift-1"), KEY_SHIFT, "x", "y")
        self.assertEqual(rc1, 3, out1)
        self.assertIn("rule=F12 condition=bad-epsilon line=7", out1)

        _write(self.work / "s-gal.txt", self.make_shift_edge(f1, f2, t1, t2, "1e-9", "galilean-boost 1e999 0 0 inverse galilean-boost -1e999 0 0"))
        rc2, out2 = self.run_v2("adopt-shift", "ledger", "s-gal.txt", self.sign("s-gal.txt", "reality-shift-1"), KEY_SHIFT, "x", "y")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("rule=F12 condition=bad-shift-line line=8", out2)

        _write(self.work / "pq-bar.txt", f"reality 2\nprobe-query\nfoundation sha256 {f1}\nprobe model-clears-bar M1 1e999\n")
        rc3, out3 = self.run_v2("check-probe", "ledger", "pq-bar.txt")
        self.assertEqual(rc3, 3, out3)
        self.assertIn("rule=F12 condition=bad-probe-line line=4", out3)

        _write(self.work / "mc-eps.txt", f"reality 2\nmodel-comparison\nobserved-table sha256 {t1}\nepsilon 1e999\nprojection external-io discards x\ncandidate-table sha256 {t2}\n")
        rc4, out4 = self.run_v2("compare-models", "mc-eps.txt", "x", "y")
        self.assertEqual(rc4, 3, out4)
        self.assertIn("rule=F12 condition=bad-epsilon line=4", out4)

    def test_30_hardening_later_tag_does_not_drop_earlier_shift_edge(self) -> None:
        ids = self.setup_orbital_ledger()
        s_es = self.make_shift_edge(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                                    "origin-shift Sun inverse origin-shift Earth")
        _write(self.work / "s-es.txt", s_es)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-es.txt",
                                     self.sign("s-es.txt", "reality-shift-1"), KEY_SHIFT,
                                     "earth-vectors.tsv", "sun-vectors.tsv")[0], 9)
        _write(self.work / "pq.txt", self.make_probe_query(ids["fe"], "pairwise-distance Earth Mars"))
        self.assertEqual(self.run_v2("check-probe", "ledger", "pq.txt")[0], 16)

        _write(self.work / "t-late.txt", f"reality 1\ntag\ntable sha256 {ids['h_vs']}\nrests-on sha256 {ids['fe']}\n")
        self.assertEqual(self.run_v2("tag", "ledger", "t-late.txt", self.sign("t-late.txt", "reality-foundation-1"), KEY_FOUND)[0], 9)
        rc, out = self.run_v2("check-probe", "ledger", "pq.txt")
        self.assertEqual(rc, 16, out)
        self.assertEqual(out, f"outcome=INVARIANT-UNDER foundation={ids['fe']} frames=2 transforms=1")

    def test_31_hardening_seed_pair_rejects_mismatched_metadata(self) -> None:
        ids = self.setup_orbital_ledger()
        s_es = self.make_shift_edge(ids["fe"], ids["fs"], ids["h_ve"], ids["h_vs"], "1e-9",
                                    "origin-shift Sun inverse origin-shift Earth")
        _write(self.work / "s-es.txt", s_es)
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-es.txt",
                                     self.sign("s-es.txt", "reality-shift-1"), KEY_SHIFT,
                                     "earth-vectors.tsv", "sun-vectors.tsv")[0], 9)
        # Second edge reuses foundation fe/h_ve with mismatched epsilon 1e-3 -> REFUSED reading-mismatch
        s_bad_eps = self.make_shift_edge(ids["fe"], ids["fd"], ids["h_ve"], ids["h_vd"], "1e-3",
                                         "composite-origin-galilean Sun 0.01 -0.005 0.0 inverse -0.01 0.005 0.0 Earth")
        _write(self.work / "s-badeps.txt", s_bad_eps)
        rc, out = self.run_v2("adopt-shift", "ledger", "s-badeps.txt",
                              self.sign("s-badeps.txt", "reality-shift-1"), KEY_SHIFT,
                              "earth-vectors.tsv", "drift-vectors.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("rule=F12 condition=reading-mismatch", out)


if __name__ == "__main__":
    unittest.main()
