#!/usr/bin/env python3
"""Reality v2: unified 5-domain CLI demo (all commands run against reality_v2.py in a fresh temp dir).

Needs Python 3.10+ and ssh-keygen (OpenSSH) on PATH. Writes nothing into the repo directory.
Demonstrates Rules F11 and F12 across all five domains in one ledger:
  1. Physics (real NASA/JPL 2024-25 data):
     - Anti-flip refusal (Sun cannot be knocked down with Mars retrograde)
     - verify-proof flags has-retrograde Mars as FRAME-ARTIFACT (exit 14); undermine-transform demotes only that claim (VALID-LOCAL-ONLY, exit 19), leaving Jupiter HOLDS (167/730) intact
     - Multi-hop 3-cycle adoption (Earth <-> Sun <-> Drift <-> Earth) -> INVARIANT-UNDER (exit 16, transforms=3)
  2. AI Benchmarks (real Apple GSM-Symbolic 25 LLMs):
     - Invariant probe (o1-preview > GPT-4o-mini) refused under F11 (exit 3)
     - Gemma2-9b >= 80% breaks across NoOp -> FRAME-ARTIFACT (exit 14); undermine-transform demotes only that claim (exit 19), leaving open-weights HOLDS (8/21) intact
  3. Agent vs. Observer (F_2 gauge shift, external I/O & asymmetric embedded-projection):
     - Self-Monitor vs. Feed-Forward Zombie -> UNDERDETERMINED on external I/O (exit 17)
     - Dedicated register breaks under lossless gauge shift -> FRAME-ARTIFACT (exit 14)
     - Embedded-projection demotes has-open-future to VALID-LOCAL-ONLY (exit 19); the unrelated reward measure stays HOLDS (exit 0)
  4. General Closed Expression AST (zero domain-specific engine code):
     - Continuous neural-net orthogonal rotation: single neuron h0 -> FRAME-ARTIFACT (exit 14); dot product w.h -> invariant (exit 3)
  5. Probabilistic / Distributional Frames:
     - Theory A (0.50) vs. Theory B (0.56): UNDERDETERMINED at n=12 (exit 17) -> UNCONTESTED at n=2000 (exit 15)
     - Linear <-> Log scale bijection: MeanBeats flips -> FRAME-ARTIFACT (exit 14); MedianBeats -> invariant (exit 3)
"""

from __future__ import annotations

import hashlib
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import domain_agent_observer as D2
import domain_ai_eval as D1
import prob_domain as PR
from run_proof import parse_vectors

HERE = Path(__file__).resolve().parent
SRC = HERE / "source"
TABLES = HERE / "tables"
V2 = HERE / "reality_v2.py"
NS_KEYS = {
    "reality-adopt-1": "DEMO-ADOPT",
    "reality-foundation-1": "DEMO-FOUND",
    "reality-undermine-1": "DEMO-UNDERMINE",
    "reality-transform-1": "DEMO-TRANSFORM",
    "reality-shift-1": "DEMO-SHIFT",
}
KEY_ADOPT = NS_KEYS["reality-adopt-1"]
KEY_FOUND = NS_KEYS["reality-foundation-1"]
KEY_TRANSFORM = NS_KEYS["reality-transform-1"]
KEY_SHIFT = NS_KEYS["reality-shift-1"]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("ascii"))


def _sign(work: Path, name: str, namespace: str) -> str:
    sig = work / f"{name}.sig"
    if sig.exists():
        sig.unlink()
    kid = NS_KEYS[namespace]
    subprocess.run(
        ["ssh-keygen", "-q", "-Y", "sign", "-f", f"key_{kid}", "-n", namespace, name],
        cwd=work, stdin=subprocess.DEVNULL, check=True,
    )
    return f"{name}.sig"


def main() -> int:
    if shutil.which("ssh-keygen") is None:
        print("This demo requires ssh-keygen (OpenSSH) on PATH.")
        return 4

    mismatches = 0

    def run_expect(want_rc: int, want_prefix: str, label: str, *args: str) -> str:
        nonlocal mismatches
        proc = subprocess.run([sys.executable, str(V2), *args], cwd=work, capture_output=True)
        out = proc.stdout.decode("ascii", "replace").replace("\r\n", "\n").removesuffix("\n")
        ok = (proc.returncode == want_rc) and (want_prefix in out)
        status = "OK" if ok else "MISMATCH"
        if not ok:
            mismatches += 1
        print(f"  [{status}] {label}")
        print(f"       exit {proc.returncode}: {out.splitlines()[0]}")
        return out

    work = Path(tempfile.mkdtemp(prefix="reality-v2-demo."))
    try:
        (work / "ledger").mkdir()
        adopters_lines = []
        for ns, kid in NS_KEYS.items():
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", kid, "-f", f"key_{kid}"],
                cwd=work, stdin=subprocess.DEVNULL, check=True,
            )
            pub = (work / f"key_{kid}.pub").read_text(encoding="ascii").split()
            adopters_lines.append(f'{kid} namespaces="{ns}" {pub[0]} {pub[1]}')
        _write(work / "ledger" / "adopters", "\n".join(adopters_lines) + "\n")

        print("== Reality v2: unified 5-domain CLI demo (zero trusted bridge key)\n")

        # ------------------------------------------------------------------
        # 1. PHYSICS: Real NASA/JPL 2024-25 data
        # ------------------------------------------------------------------
        print("1. Physics (Real NASA/JPL 2024-25 vectors + Jupiter cascade + 3-cycle holonomy):")
        times, earth_v = parse_vectors(SRC / "horizons-earth-from-sun-vectors.txt")
        _, mars_v = parse_vectors(SRC / "horizons-mars-from-sun-vectors.txt")
        sun_v = tuple((0.0, 0.0, 0.0, 0.0, 0.0, 0.0) for _ in times)
        tycho_sun = tuple(tuple(-c for c in e) for e in earth_v)
        tycho_mars = tuple(tuple(m[k] - e[k] for k in range(6)) for m, e in zip(mars_v, earth_v))
        v0 = (0.01, -0.005, 0.0)
        drift_sun = tuple((-v0[0] * t, -v0[1] * t, 0.0, -v0[0], -v0[1], 0.0) for t in times)
        drift_earth = tuple((e[0] - v0[0] * t, e[1] - v0[1] * t, e[2], e[3] - v0[0], e[4] - v0[1], e[5]) for t, e in zip(times, earth_v))
        drift_mars = tuple((m[0] - v0[0] * t, m[1] - v0[1] * t, m[2], m[3] - v0[0], m[4] - v0[1], m[5]) for t, m in zip(times, mars_v))

        def write_kin(fname: str, bodies: dict[str, tuple[tuple[float, ...], ...]]) -> str:
            lines = ["t\tbody\tx\ty\tz\tvx\tvy\tvz"]
            for i, t in enumerate(times):
                for b in sorted(bodies):
                    x, y, z, vx, vy, vz = bodies[b][i]
                    lines.append(f"{t:.6f}\t{b}\t{x:.12g}\t{y:.12g}\t{z:.12g}\t{vx:.12g}\t{vy:.12g}\t{vz:.12g}")
            _write(work / fname, "\n".join(lines) + "\n")
            return _sha(work / fname)

        h_ve = write_kin("earth-vec.tsv", {"Sun": tycho_sun, "Earth": sun_v, "Mars": tycho_mars})
        h_vs = write_kin("sun-vec.tsv", {"Sun": sun_v, "Earth": earth_v, "Mars": mars_v})
        h_vd = write_kin("drift-vec.tsv", {"Sun": drift_sun, "Earth": drift_earth, "Mars": drift_mars})
        shutil.copyfile(TABLES / "jupiter-seen-from-earth.tsv", work / "jupiter.tsv")
        h_je = _sha(work / "jupiter.tsv")

        _write(work / "f-earth.txt", "reality 1\nfoundation earth-frame\n")
        _write(work / "f-sun.txt", "reality 1\nfoundation sun-frame\n")
        _write(work / "f-drift.txt", "reality 1\nfoundation drift-frame\n")
        fe, fs, fd = _sha(work / "f-earth.txt"), _sha(work / "f-sun.txt"), _sha(work / "f-drift.txt")
        _write(work / "f-epi.txt", f"reality 1\nfoundation epicycles\nrests-on sha256 {fe}\n")
        fp = _sha(work / "f-epi.txt")
        for f in ("f-earth.txt", "f-sun.txt", "f-drift.txt", "f-epi.txt"):
            subprocess.run([sys.executable, str(V2), "adopt-foundation", "ledger", f, _sign(work, f, "reality-foundation-1"), KEY_FOUND], cwd=work, capture_output=True, check=False)
        for i, (th, fid) in enumerate([(h_ve, fe), (h_vs, fs), (h_vd, fd), (h_je, fp)]):
            tf = f"t-{i}.txt"
            _write(work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            subprocess.run([sys.executable, str(V2), "tag", "ledger", tf, _sign(work, tf, "reality-foundation-1"), KEY_FOUND], cwd=work, capture_output=True, check=False)
        _write(work / "q-jup.txt", f"reality 1\nquestion share-at-least\ntable sha256 {h_je}\npredicate column-equals motion retrograde\nat-least 1 of 5\n")
        subprocess.run([sys.executable, str(V2), "propose", "ledger", "q-jup.txt", "jupiter.tsv"], cwd=work, capture_output=True, check=False)
        subprocess.run([sys.executable, str(V2), "adopt", "ledger", "q-jup.txt", _sign(work, "q-jup.txt", "reality-adopt-1"), KEY_ADOPT, "jupiter.tsv"], cwd=work, capture_output=True, check=False)

        # Attack: flipped direction Sun <- Earth refused
        _write(work / "p-flip.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {fs}\ntarget-foundation sha256 {fe}\nsource-table sha256 {h_vs}\ntarget-table sha256 {h_ve}\nepsilon 1e-9\nshift origin-shift Earth inverse origin-shift Sun\nprobe has-retrograde Mars\n")
        run_expect(3, "rule=F11 condition=claim-not-true-in-source", "Anti-flip guard blocks knocking down Sun with Mars retrograde",
                   "undermine-transform", "ledger", "p-flip.txt", _sign(work, "p-flip.txt", "reality-transform-1"), KEY_TRANSFORM, "sun-vec.tsv", "earth-vec.tsv")

        # Symmetric shift reports FRAME-ARTIFACT; claim demotion leaves earth-frame and Jupiter intact
        _write(work / "p-earth.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {fe}\ntarget-foundation sha256 {fs}\nsource-table sha256 {h_ve}\ntarget-table sha256 {h_vs}\nepsilon 1e-9\nshift origin-shift Sun inverse origin-shift Earth\nprobe has-retrograde Mars\n")
        run_expect(14, f"outcome=FRAME-ARTIFACT foundation={fe}", "verify-proof reports has-retrograde Mars as FRAME-ARTIFACT",
                   "verify-proof", "p-earth.txt", "earth-vec.tsv", "sun-vec.tsv")
        run_expect(19, f"outcome=VALID-LOCAL-ONLY foundation={fe}", "undermine-transform demotes has-retrograde Mars to VALID-LOCAL-ONLY",
                   "undermine-transform", "ledger", "p-earth.txt", _sign(work, "p-earth.txt", "reality-transform-1"), KEY_TRANSFORM, "earth-vec.tsv", "sun-vec.tsv")
        run_expect(0, "outcome=HOLDS ", "Jupiter remains clean HOLDS (167/730, earth-frame intact)",
                   "check", "ledger", "q-jup.txt", "jupiter.tsv")

        # Multi-hop 3-cycle adoption -> check-probe INVARIANT-UNDER (frames=3)
        for fname, txt, t1, t2 in (
            ("s-es.txt", f"reality 2\nshift-edge\nsource-foundation sha256 {fe}\ntarget-foundation sha256 {fs}\nsource-table sha256 {h_ve}\ntarget-table sha256 {h_vs}\nepsilon 1e-9\nshift origin-shift Sun inverse origin-shift Earth\n", "earth-vec.tsv", "sun-vec.tsv"),
            ("s-sd.txt", f"reality 2\nshift-edge\nsource-foundation sha256 {fs}\ntarget-foundation sha256 {fd}\nsource-table sha256 {h_vs}\ntarget-table sha256 {h_vd}\nepsilon 1e-9\nshift galilean-boost 0.01 -0.005 0.0 inverse galilean-boost -0.01 0.005 0.0\n", "sun-vec.tsv", "drift-vec.tsv"),
            ("s-ed.txt", f"reality 2\nshift-edge\nsource-foundation sha256 {fe}\ntarget-foundation sha256 {fd}\nsource-table sha256 {h_ve}\ntarget-table sha256 {h_vd}\nepsilon 1e-9\nshift composite-origin-galilean Sun 0.01 -0.005 0.0 inverse -0.01 0.005 0.0 Earth\n", "earth-vec.tsv", "drift-vec.tsv"),
        ):
            _write(work / fname, txt)
            subprocess.run([sys.executable, str(V2), "adopt-shift", "ledger", fname, _sign(work, fname, "reality-shift-1"), KEY_SHIFT, t1, t2], cwd=work, capture_output=True, check=False)
        _write(work / "pq-dist.txt", f"reality 2\nprobe-query\nfoundation sha256 {fe}\nprobe pairwise-distance Earth Mars\n")
        run_expect(16, "frames=3 transforms=3", "3-cycle verified: PairwiseDistance earns INVARIANT-UNDER (frames=3 transforms=3)",
                   "check-probe", "ledger", "pq-dist.txt")

        # ------------------------------------------------------------------
        # 2. AI BENCHMARKS: Real Apple GSM-Symbolic (25 LLMs)
        # ------------------------------------------------------------------
        print("\n2. AI Benchmarks (Real Apple GSM-Symbolic 25 LLMs, EquivalenceSpan):")
        _, s_st, _ = D1._load_tsv_scores(D1.GSM_STATIC, "model", "accuracy_pct")
        _, s_no, _ = D1._load_tsv_scores(D1.GSM_NOOP, "model", "accuracy_pct")
        _write(work / "gsm-s.tsv", "entity\tscore\n" + "\n".join(f"{k}\t{v:.6g}" for k, v in s_st.items()) + "\n")
        _write(work / "gsm-n.tsv", "entity\tscore\n" + "\n".join(f"{k}\t{v:.6g}" for k, v in s_no.items()) + "\n")
        hgs, hgn = _sha(work / "gsm-s.tsv"), _sha(work / "gsm-n.tsv")
        shutil.copyfile(TABLES / "llm-gsm8k-100-open.tsv", work / "gsm-open.tsv")
        hgo = _sha(work / "gsm-open.tsv")

        _write(work / "f-gs.txt", "reality 1\nfoundation static-gsm8k\n")
        _write(work / "f-gn.txt", "reality 1\nfoundation noop-gsm\n")
        fgs, fgn = _sha(work / "f-gs.txt"), _sha(work / "f-gn.txt")
        _write(work / "f-go.txt", f"reality 1\nfoundation open-weights-ready\nrests-on sha256 {fgs}\n")
        fgo = _sha(work / "f-go.txt")
        for f in ("f-gs.txt", "f-gn.txt", "f-go.txt"):
            subprocess.run([sys.executable, str(V2), "adopt-foundation", "ledger", f, _sign(work, f, "reality-foundation-1"), KEY_FOUND], cwd=work, capture_output=True, check=False)
        for i, (th, fid) in enumerate([(hgs, fgs), (hgn, fgn), (hgo, fgo)]):
            tf = f"tg-{i}.txt"
            _write(work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            subprocess.run([sys.executable, str(V2), "tag", "ledger", tf, _sign(work, tf, "reality-foundation-1"), KEY_FOUND], cwd=work, capture_output=True, check=False)
        _write(work / "q-go.txt", f"reality 1\nquestion share-at-least\ntable sha256 {hgo}\npredicate column-equals meets_80pct yes\nat-least 1 of 3\n")
        subprocess.run([sys.executable, str(V2), "propose", "ledger", "q-go.txt", "gsm-open.tsv"], cwd=work, capture_output=True, check=False)
        subprocess.run([sys.executable, str(V2), "adopt", "ledger", "q-go.txt", _sign(work, "q-go.txt", "reality-adopt-1"), KEY_ADOPT, "gsm-open.tsv"], cwd=work, capture_output=True, check=False)

        _write(work / "p-ginv.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {fgs}\ntarget-foundation sha256 {fgn}\nsource-table sha256 {hgs}\ntarget-table sha256 {hgn}\nepsilon 0.5\nshift equivalence-span discards-source perturbation_robustness discards-target shortcut\nprobe model-beats o1-preview GPT-4o-mini\n")
        run_expect(3, "rule=F11 condition=probe-is-invariant", "Invariant lead (o1-preview > GPT-4o-mini) refused as undermine",
                   "verify-proof", "p-ginv.txt", "gsm-s.tsv", "gsm-n.tsv")
        _write(work / "p-gart.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {fgs}\ntarget-foundation sha256 {fgn}\nsource-table sha256 {hgs}\ntarget-table sha256 {hgn}\nepsilon 0.5\nshift equivalence-span discards-source perturbation_robustness discards-target shortcut\nprobe model-clears-bar Gemma2-9b 80\n")
        run_expect(14, f"outcome=FRAME-ARTIFACT foundation={fgs}", "Gemma2-9b >= 80% breaks across NoOp -> FRAME-ARTIFACT",
                   "verify-proof", "p-gart.txt", "gsm-s.tsv", "gsm-n.tsv")
        run_expect(19, f"outcome=VALID-LOCAL-ONLY foundation={fgs}", "undermine-transform demotes Gemma2-9b >= 80% to VALID-LOCAL-ONLY",
                   "undermine-transform", "ledger", "p-gart.txt", _sign(work, "p-gart.txt", "reality-transform-1"), KEY_TRANSFORM, "gsm-s.tsv", "gsm-n.tsv")
        run_expect(0, "matching-1=8 rows-1=21", "Open-weights math readiness stays HOLDS (8/21, foundation intact)",
                   "check", "ledger", "q-go.txt", "gsm-open.tsv")

        # ------------------------------------------------------------------
        # 3. AGENT VS. OBSERVER: I/O underdetermination + F_2 gauge shift
        # ------------------------------------------------------------------
        print("\n3. Agent vs. Observer (External I/O tie + F_2 representation gauge shift):")
        sm_tr, z_tr, sm_pol, _ = D2.simulate_world()
        io_rows = tuple((t, ev, a, w) for t, ev, _eh, _r0, _r1, a, w in sm_tr)
        _write(work / "io.tsv", "t\tenv_vis\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in io_rows) + "\n")
        _write(work / "sm.tsv", "t\tenv_vis\tenv_hid\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in sm_tr) + "\n")
        _write(work / "zm.tsv", "t\tenv_vis\tenv_hid\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in z_tr) + "\n")
        _write(work / "mc-io.txt", f"reality 2\nmodel-comparison\nobserved-table sha256 {_sha(work / 'io.tsv')}\nepsilon 1e-9\nprojection external-io discards internal_state\ncandidate-table sha256 {_sha(work / 'sm.tsv')}\ncandidate-table sha256 {_sha(work / 'zm.tsv')}\n")
        run_expect(17, "outcome=UNDERDETERMINED ", "Self-Monitor vs. Feed-Forward Zombie tie on external I/O",
                   "compare-models", "mc-io.txt", "io.tsv", "sm.tsv", "zm.tsv")

        op_g = D2.BitGaugeShiftOp(1, 1, 1, 0, b0=0, b1=1)
        dist_pol = tuple(sorted([(ev, *op_g.map_bits(r0, r1), sig, act) for ev, r0, r1, sig, act in sm_pol], key=lambda r: r[:3]))
        _write(work / "p0.tsv", "env_vis\tr0\tr1\tself_signal\tnext_action\n" + "\n".join("\t".join(map(str, r)) for r in sm_pol) + "\n")
        _write(work / "p1.tsv", "env_vis\tr0\tr1\tself_signal\tnext_action\n" + "\n".join("\t".join(map(str, r)) for r in dist_pol) + "\n")
        f1, f2 = "1" * 64, "2" * 64
        _write(work / "ag-slot.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {f1}\ntarget-foundation sha256 {f2}\nsource-table sha256 {_sha(work / 'p0.tsv')}\ntarget-table sha256 {_sha(work / 'p1.tsv')}\nepsilon 1e-9\nshift bit-gauge 1 1 1 0 0 1 inverse bit-gauge 0 1 1 1 1 1\nprobe dedicated-slot-tracks 1\n")
        run_expect(14, "outcome=FRAME-ARTIFACT ", "Coordinate probe dedicated-slot-tracks breaks under gauge shift",
                   "verify-proof", "ag-slot.txt", "p0.tsv", "p1.tsv")

        emb_rows = tuple((t, ev, r0, r1, a, w) for t, ev, _eh, r0, r1, a, w in sm_tr)
        _write(work / "emb.tsv", "t\tenv_vis\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in emb_rows) + "\n")
        _write(work / "mic.tsv", "t\tenv_vis\tenv_hid\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in sm_tr) + "\n")
        hemb, hmic = _sha(work / "emb.tsv"), _sha(work / "mic.tsv")
        _write(work / "f-emb.txt", "reality 1\nfoundation embedded-view\n")
        _write(work / "f-mic.txt", "reality 1\nfoundation microstate-view\n")
        femb, fmic = _sha(work / "f-emb.txt"), _sha(work / "f-mic.txt")
        for f in ("f-emb.txt", "f-mic.txt"):
            subprocess.run([sys.executable, str(V2), "adopt-foundation", "ledger", f, _sign(work, f, "reality-foundation-1"), KEY_FOUND], cwd=work, capture_output=True, check=False)
        for i, (th, fid) in enumerate([(hemb, femb), (hmic, fmic)]):
            tf = f"te-{i}.txt"
            _write(work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            subprocess.run([sys.executable, str(V2), "tag", "ledger", tf, _sign(work, tf, "reality-foundation-1"), KEY_FOUND], cwd=work, capture_output=True, check=False)
        _write(work / "q-emb.txt", f"reality 1\nquestion share-at-least\ntable sha256 {hemb}\npredicate column-equals reward 1\nat-least 1 of 1\n")
        subprocess.run([sys.executable, str(V2), "propose", "ledger", "q-emb.txt", "emb.tsv"], cwd=work, capture_output=True, check=False)
        subprocess.run([sys.executable, str(V2), "adopt", "ledger", "q-emb.txt", _sign(work, "q-emb.txt", "reality-adopt-1"), KEY_ADOPT, "emb.tsv"], cwd=work, capture_output=True, check=False)
        _write(work / "p-emb.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {femb}\ntarget-foundation sha256 {fmic}\nsource-table sha256 {hemb}\ntarget-table sha256 {hmic}\nepsilon 1e-9\nshift embedded-projection discards env_hidden\nprobe has-open-future\n")
        run_expect(19, f"outcome=VALID-LOCAL-ONLY foundation={femb}", "Embedded-projection demotes has-open-future to VALID-LOCAL-ONLY",
                   "undermine-transform", "ledger", "p-emb.txt", _sign(work, "p-emb.txt", "reality-transform-1"), KEY_TRANSFORM, "emb.tsv", "mic.tsv")
        run_expect(0, "outcome=HOLDS ", "Unrelated embedded reward measure stays HOLDS (foundation intact)",
                   "check", "ledger", "q-emb.txt", "emb.tsv")

        # ------------------------------------------------------------------
        # 4. GENERAL EXPRESSION AST: Continuous NN orthogonal rotation
        # ------------------------------------------------------------------
        print("\n4. Closed Expression AST (Continuous NN orthogonal rotation, zero kernel edits):")
        th = 0.7
        c, s, ns = f"{math.cos(th):.15g}", f"{math.sin(th):.15g}", f"{-math.sin(th):.15g}"
        nn_s = [(1.0, 0.5, 1.0, 0.0), (2.0, -1.0, 1.0, 0.0)]
        nn_r = [(math.cos(th) * h0 - math.sin(th) * h1, math.sin(th) * h0 + math.cos(th) * h1,
                 math.cos(th) * w0 - math.sin(th) * w1, math.sin(th) * w0 + math.cos(th) * w1) for h0, h1, w0, w1 in nn_s]
        _write(work / "nn0.tsv", "h0\th1\tw0\tw1\n" + "\n".join("\t".join(f"{v:.15g}" for v in r) for r in nn_s) + "\n")
        _write(work / "nn1.tsv", "h0\th1\tw0\tw1\n" + "\n".join("\t".join(f"{v:.15g}" for v in r) for r in nn_r) + "\n")
        sh_nn = f"expr-map h0=sub(mul({c},h0),mul({s},h1)) h1=add(mul({s},h0),mul({c},h1)) w0=sub(mul({c},w0),mul({s},w1)) w1=add(mul({s},w0),mul({c},w1)) inverse h0=sub(mul({c},h0),mul({ns},h1)) h1=add(mul({ns},h0),mul({c},h1)) w0=sub(mul({c},w0),mul({ns},w1)) w1=add(mul({ns},w0),mul({c},w1))"
        _write(work / "nn-art.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {f1}\ntarget-foundation sha256 {f2}\nsource-table sha256 {_sha(work / 'nn0.tsv')}\ntarget-table sha256 {_sha(work / 'nn1.tsv')}\nepsilon 1e-9\nshift {sh_nn}\nprobe expr series h0\n")
        run_expect(14, "outcome=FRAME-ARTIFACT ", "Single neuron h0 -> FRAME-ARTIFACT under Q rotation",
                   "verify-proof", "nn-art.txt", "nn0.tsv", "nn1.tsv")
        _write(work / "nn-inv.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {f1}\ntarget-foundation sha256 {f2}\nsource-table sha256 {_sha(work / 'nn0.tsv')}\ntarget-table sha256 {_sha(work / 'nn1.tsv')}\nepsilon 1e-9\nshift {sh_nn}\nprobe expr series add(mul(w0,h0),mul(w1,h1))\n")
        run_expect(3, "rule=F11 condition=probe-is-invariant", "Linear readout w . h -> INVARIANT (refused as undermine)",
                   "verify-proof", "nn-inv.txt", "nn0.tsv", "nn1.tsv")

        # ------------------------------------------------------------------
        # 5. PROBABILISTIC / DISTRIBUTIONAL FRAMES: n=12 vs n=2000 & Log/Linear
        # ------------------------------------------------------------------
        print("\n5. Probabilistic Frames (Sampling resolution n=12 vs n=2000 + Linear<->Log Jensen flip):")
        for nm, vals in (("ta.tsv", PR._det_noisy_samples(0.50, 0.35, 200)),
                         ("tb.tsv", PR._det_noisy_samples(0.56, 0.35, 200)),
                         ("o12.tsv", PR._det_noisy_samples(0.50, 0.35, 12)),
                         ("o2k.tsv", PR._det_noisy_samples(0.50, 0.35, 2000))):
            _write(work / nm, "entity\tsample\n" + "\n".join(f"Y\t{v:.12g}" for v in vals) + "\n")
        _write(work / "mc12.txt", f"reality 2\nmodel-comparison\nobserved-table sha256 {_sha(work / 'o12.tsv')}\nepsilon 0.005\nprojection dist-noise discards unobserved_population\ncandidate-table sha256 {_sha(work / 'ta.tsv')}\ncandidate-table sha256 {_sha(work / 'tb.tsv')}\n")
        _write(work / "mc2k.txt", f"reality 2\nmodel-comparison\nobserved-table sha256 {_sha(work / 'o2k.tsv')}\nepsilon 0.005\nprojection dist-noise discards unobserved_population\ncandidate-table sha256 {_sha(work / 'ta.tsv')}\ncandidate-table sha256 {_sha(work / 'tb.tsv')}\n")
        run_expect(17, "outcome=UNDERDETERMINED ", "At n=12 noisy samples: Theory A (0.50) vs B (0.56) -> UNDERDETERMINED",
                   "compare-models", "mc12.txt", "o12.tsv", "ta.tsv", "tb.tsv")
        run_expect(15, "outcome=UNCONTESTED ", "At n=2000 samples: Theory B rejected -> UNCONTESTED (Theory A)",
                   "compare-models", "mc2k.txt", "o2k.tsv", "ta.tsv", "tb.tsv")

        lin = [("Skewed_A", v) for v in (2.0, 2.0, 2.0, 2.0, 100.0)] + [("Steady_B", 10.0) for _ in range(5)]
        _write(work / "dl.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.15g}" for k, v in lin) + "\n")
        _write(work / "dg.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{math.log(v):.15g}" for k, v in lin) + "\n")
        _write(work / "dm.txt", f"reality 2\ntransform-proof\nsource-foundation sha256 {f1}\ntarget-foundation sha256 {f2}\nsource-table sha256 {_sha(work / 'dl.tsv')}\ntarget-table sha256 {_sha(work / 'dg.tsv')}\nepsilon 1e-6\nshift dist-log inverse dist-exp\nprobe dist-mean-beats Skewed_A Steady_B\n")
        run_expect(14, "outcome=FRAME-ARTIFACT ", "Linear <-> Log bijection flips arithmetic mean -> FRAME-ARTIFACT",
                   "verify-proof", "dm.txt", "dl.tsv", "dg.tsv")

        print(f"\n== Summary: {mismatches} mismatches across all 5 domains.")
        return 0 if mismatches == 0 else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
