#!/usr/bin/env python3
"""Real-data distributional audit on 2026 SWE-bench Verified (500 GitHub issues).

Uses three official 2026 per-instance evaluation logs from SWE-bench/experiments,
all run under the exact same mini-v2.0.0 harness on the same 500 real GitHub issues
(SHA-256 pinned in source/):
  - claude-4-6-opus    (378/500 = 75.6% resolved)
  - gpt-5-2-high       (364/500 = 72.8% resolved)
  - deepseek-3-2-high  (350/500 = 70.0% resolved)

Drives unmodified v2/reality_v2.py directly on the raw empirical samples:

  Part A (Real Jensen Linear <-> Log Cost Flip, all 500 issues, 0 synthetic rows):
    - Linear mean cost: gpt-5-2-high ($0.4736) > deepseek-3-2-high ($0.4478)
    - Log mean cost:    gpt-5-2-high (-1.0022) < deepseek-3-2-high (-0.9991) -> FLIPS
    - Median cost:      deepseek-3-2-high ($0.3650) > gpt-5-2-high ($0.3552) -> SURVIVES
    - verify-proof (dist-mean-beats)   -> FRAME-ARTIFACT (exit 14)
    - verify-proof (dist-median-beats) -> REFUSED condition=probe-is-invariant (exit 3)
    - verify-proof (false direction)   -> REFUSED condition=claim-not-true-in-source (exit 3)
    - adopt-shift + check-probe        -> FRAME-ARTIFACT (14) vs INVARIANT-UNDER (16)
    - undermine-transform              -> REFUSED condition=symmetric-morphism (exit 3); foundation intact, measure HOLDS (exit 0)

  Part B (Real Statistical Resolution & Leaderboard Noise, 500 real 0/1 outcomes):
    - Welch test via DistEngine:
        claude-4-6-opus (75.6%) vs gpt-5-2-high (72.8%)      -> TIE_IN_NOISE (p = 0.3118)
        claude-4-6-opus (75.6%) vs deepseek-3-2-high (70.0%) -> A_BEATS_B    (p = 0.0464)
    - compare-models (projection dist-noise) using observed=opus vs candidates=[gpt, deepseek]:
        first 50 real issues  -> UNDERDETERMINED (exit 17, passing=2 tested=2)
        all 500 real issues   -> UNCONTESTED     (exit 15, passing=1 tested=2)

Zero edits to v2/kernel.py or v2/reality_v2.py. Pure Python stdlib + ssh-keygen.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CASE_DIR = Path(__file__).resolve().parent
V2_DIR = CASE_DIR.parent.parent
REALITY_CLI = V2_DIR / "reality_v2.py"
SOURCE_DIR = CASE_DIR / "source"

if str(V2_DIR) not in sys.path:
    sys.path.insert(0, str(V2_DIR))
import prob_domain as PR  # noqa: E402

EXPECTED_SOURCES = {
    "claude-4-6-opus": (
        "20260217_mini-v2.0.0_claude-4-6-opus.json",
        "c669276c9b7c23ffe967df0d7cc9f1f6406001ae02095761ddb2ac067103430d",
    ),
    "gpt-5-2-high": (
        "20260217_mini-v2.0.0_gpt-5-2-high.json",
        "8bac088fcc87374906a207a3cf93e25df715546ace895b3a588cc075f6353fd1",
    ),
    "deepseek-3-2-high": (
        "20260217_mini-v2.0.0_deepseek-3-2-high.json",
        "5eeebd0aa53aa6234f36380d14141597f7776b32b0ba1a020dc2abaf005b50c1",
    ),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_swebench() -> tuple[list[str], dict[str, dict[str, dict]]]:
    models: dict[str, dict[str, dict]] = {}
    for model, (fname, expected_hash) in EXPECTED_SOURCES.items():
        path = SOURCE_DIR / fname
        raw = path.read_bytes()
        actual = sha256_bytes(raw)
        if actual != expected_hash:
            raise RuntimeError(f"{fname} SHA-256 mismatch: {actual} != {expected_hash}")
        models[model] = json.loads(raw.decode("utf-8"))
    keys = sorted(models["claude-4-6-opus"].keys())
    if len(keys) != 500:
        raise RuntimeError(f"expected 500 SWE-bench Verified instances, got {len(keys)}")
    for model, data in models.items():
        if sorted(data.keys()) != keys:
            raise RuntimeError(f"instance key mismatch for {model}")
        if any(v["cost"] <= 0.0 for v in data.values()):
            raise RuntimeError(f"non-positive cost found in {model}")
    return keys, models


def run_cli(*args: str) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(REALITY_CLI), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout.strip()
    if proc.stderr.strip():
        raise RuntimeError(f"CLI stderr for {args}: {proc.stderr.strip()}")
    return proc.returncode, out


def ssh_sign(key_path: Path, namespace: str, doc: str, work: Path, tag: str) -> Path:
    doc_path = work / f"{tag}.doc"
    doc_path.write_bytes(doc.encode("ascii"))
    subprocess.run(
        ["ssh-keygen", "-Y", "sign", "-f", str(key_path), "-n", namespace, str(doc_path)],
        check=True,
        capture_output=True,
    )
    return Path(f"{doc_path}.sig")


def write_dist_tsv(path: Path, rows: list[tuple[str, float]]) -> str:
    lines = ["entity\tsample"] + [f"{ent}\t{val:.12f}" for ent, val in rows]
    raw = ("\n".join(lines) + "\n").encode("ascii")
    path.write_bytes(raw)
    return sha256_bytes(raw)


def main() -> int:
    print("REAL-DATA CASE 2: 2026 SWE-bench Verified Distributional Audit (500 GitHub Issues)")
    keys, models = load_swebench()

    for m in ("claude-4-6-opus", "gpt-5-2-high", "deepseek-3-2-high"):
        resolved = sum(1 for k in keys if models[m][k]["resolved"])
        costs = [models[m][k]["cost"] for k in keys]
        mean_c = sum(costs) / len(costs)
        log_c = sum(math.log(c) for c in costs) / len(costs)
        med_c = PR._quantile(tuple(costs), 0.5)
        print(
            f"  {m:18s}: resolved={resolved}/500 ({100.0*resolved/500:.1f}%), "
            f"mean_cost=${mean_c:.4f}, log_mean={log_c:.4f}, median=${med_c:.4f}"
        )

    checks: list[tuple[str, bool, str]] = []

    # Part B (direct DistEngine Welch checks on real 500-issue 0/1 outcomes)
    opus_500 = tuple(1.0 if models["claude-4-6-opus"][k]["resolved"] else 0.0 for k in keys)
    gpt_500 = tuple(1.0 if models["gpt-5-2-high"][k]["resolved"] else 0.0 for k in keys)
    ds_500 = tuple(1.0 if models["deepseek-3-2-high"][k]["resolved"] else 0.0 for k in keys)

    p_opus_gpt = PR._welch_p_value(opus_500, gpt_500)
    p_opus_ds = PR._welch_p_value(opus_500, ds_500)
    p_opus_ds_50 = PR._welch_p_value(opus_500[:50], ds_500[:50])

    f_500 = PR.DistFrame("SWE500", "samples", ("opus", "gpt", "deepseek"), "resolved", epsilon=1e-4, alpha=0.05)
    r_500 = PR.DistReading(f_500, {"opus": opus_500, "gpt": gpt_500, "deepseek": ds_500})
    f_50 = PR.DistFrame("SWE50", "samples", ("opus", "gpt", "deepseek"), "resolved", epsilon=1e-4, alpha=0.05)
    r_50 = PR.DistReading(f_50, {"opus": opus_500[:50], "gpt": gpt_500[:50], "deepseek": ds_500[:50]})

    v_opus_gpt = PR._eval_dist_probe(PR.StatisticallyBeats("opus", "gpt"), r_500)
    v_opus_ds_500 = PR._eval_dist_probe(PR.StatisticallyBeats("opus", "deepseek"), r_500)
    v_opus_ds_50 = PR._eval_dist_probe(PR.StatisticallyBeats("opus", "deepseek"), r_50)

    print(f"  Welch test (500 issues): opus vs gpt      -> {v_opus_gpt} (p={p_opus_gpt:.4f})")
    print(f"  Welch test (500 issues): opus vs deepseek -> {v_opus_ds_500} (p={p_opus_ds:.4f})")
    print(f"  Welch test ( 50 issues): opus vs deepseek -> {v_opus_ds_50} (p={p_opus_ds_50:.4f})")

    checks.append(("welch_opus_vs_gpt_500_tie", v_opus_gpt == "TIE_IN_NOISE", f"{v_opus_gpt} p={p_opus_gpt:.4f}"))
    checks.append(("welch_opus_vs_deepseek_50_tie", v_opus_ds_50 == "TIE_IN_NOISE", f"{v_opus_ds_50} p={p_opus_ds_50:.4f}"))
    checks.append(("welch_opus_vs_deepseek_500_beats", v_opus_ds_500 == "A_BEATS_B", f"{v_opus_ds_500} p={p_opus_ds:.4f}"))

    work = Path(tempfile.mkdtemp(prefix="reality_swebench_"))
    try:
        ledger = work / "ledger"
        ledger.mkdir()
        ns_keys = {
            "reality-adopt-1": "swe-adopt",
            "reality-foundation-1": "swe-found",
            "reality-undermine-1": "swe-undermine",
            "reality-transform-1": "swe-transform",
            "reality-shift-1": "swe-shift",
        }
        key_paths: dict[str, Path] = {}
        adopters_lines = []
        for ns, kid in ns_keys.items():
            kp = work / f"{kid}_ed25519"
            subprocess.run(
                ["ssh-keygen", "-t", "ed25519", "-N", "", "-C", kid, "-f", str(kp)],
                check=True,
                capture_output=True,
            )
            pub = Path(f"{kp}.pub").read_text(encoding="ascii").strip()
            adopters_lines.append(f'{kid} namespaces="{ns}" {pub}')
            key_paths[ns] = kp
        (ledger / "adopters").write_text("\n".join(adopters_lines) + "\n", encoding="ascii")

        # --- PART A: Real Jensen Linear <-> Log Cost Flip via unmodified v2/reality_v2.py ---
        lin_rows: list[tuple[str, float]] = []
        log_rows: list[tuple[str, float]] = []
        for ent in ("gpt-5-2-high", "deepseek-3-2-high"):
            for k in keys:
                c = models[ent][k]["cost"]
                lin_rows.append((ent, c))
                log_rows.append((ent, math.log(c)))

        lin_tsv = work / "cost-linear.tsv"
        log_tsv = work / "cost-log.tsv"
        h_lin = write_dist_tsv(lin_tsv, lin_rows)
        h_log = write_dist_tsv(log_tsv, log_rows)

        # Downstream v1 table recording per-repo linear mean cost comparison (12 real repos)
        repos = sorted({k.split("__")[0] for k in keys})
        repo_claim_lines = ["repo\tgpt_higher_linear_mean"]
        higher_count = 0
        for repo in repos:
            rkeys = [k for k in keys if k.startswith(repo + "__")]
            g_mean = sum(models["gpt-5-2-high"][k]["cost"] for k in rkeys) / len(rkeys)
            d_mean = sum(models["deepseek-3-2-high"][k]["cost"] for k in rkeys) / len(rkeys)
            hi = g_mean > d_mean
            if hi:
                higher_count += 1
            repo_claim_lines.append(f"{repo}\t{'yes' if hi else 'no'}")
        claim_tsv = work / "repo-linear-mean-cost.tsv"
        claim_tsv.write_bytes(("\n".join(repo_claim_lines) + "\n").encode("ascii"))
        h_claim = sha256_bytes(claim_tsv.read_bytes())

        f_lin_doc = "reality 1\nfoundation linear-mean-cost-frame\n"
        f_log_doc = "reality 1\nfoundation log-cost-frame\n"
        fid_lin = sha256_bytes(f_lin_doc.encode("ascii"))
        fid_log = sha256_bytes(f_log_doc.encode("ascii"))

        for name, doc in [("f_lin", f_lin_doc), ("f_log", f_log_doc)]:
            sig = ssh_sign(key_paths["reality-foundation-1"], "reality-foundation-1", doc, work, name)
            rc, out = run_cli("adopt-foundation", str(ledger), str(work / f"{name}.doc"), str(sig), ns_keys["reality-foundation-1"])
            checks.append((f"adopt_{name}", rc == 9, f"rc={rc} {out}"))

        for name, fid, th in [
            ("tag_lin", fid_lin, h_lin),
            ("tag_log", fid_log, h_log),
            ("tag_claim", fid_lin, h_claim),
        ]:
            doc = f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n"
            sig = ssh_sign(key_paths["reality-foundation-1"], "reality-foundation-1", doc, work, name)
            rc, out = run_cli("tag", str(ledger), str(work / f"{name}.doc"), str(sig), ns_keys["reality-foundation-1"])
            checks.append((name, rc == 9, f"rc={rc} {out}"))

        # Adopt downstream v1 measure tagged on linear-mean-cost-frame
        bar = max(1, higher_count)
        meas_doc = (
            "reality 1\n"
            "question share-at-least\n"
            f"table sha256 {h_claim}\n"
            "predicate column-equals gpt_higher_linear_mean yes\n"
            f"at-least {bar} of {len(repos)}\n"
        )
        meas_path = work / "measure.doc"
        meas_path.write_bytes(meas_doc.encode("ascii"))
        rc, out = run_cli("propose", str(ledger), str(meas_path), str(claim_tsv))
        checks.append(("propose_cost_measure", rc == 8, f"rc={rc} {out}"))

        sig_m = ssh_sign(key_paths["reality-adopt-1"], "reality-adopt-1", meas_doc, work, "adopt_m")
        rc, out = run_cli("adopt", str(ledger), str(meas_path), str(sig_m), ns_keys["reality-adopt-1"], str(claim_tsv))
        checks.append(("adopt_cost_measure", rc == 9, f"rc={rc} {out}"))

        rc, out = run_cli("check", str(ledger), str(meas_path), str(claim_tsv))
        checks.append(("check_before_undermine", rc == 0 and "outcome=HOLDS" in out, f"rc={rc} {out}"))

        def write_cost_proof(name: str, probe_line: str) -> tuple[Path, str]:
            doc = (
                "reality 2\n"
                "transform-proof\n"
                f"source-foundation sha256 {fid_lin}\n"
                f"target-foundation sha256 {fid_log}\n"
                f"source-table sha256 {h_lin}\n"
                f"target-table sha256 {h_log}\n"
                "epsilon 1e-4\n"
                "shift dist-log inverse dist-exp\n"
                f"{probe_line}\n"
            )
            p = work / f"{name}.proof"
            p.write_bytes(doc.encode("ascii"))
            return p, doc

        # 1. Mean cost ordering flips under log scale -> FRAME-ARTIFACT (exit 14)
        p_mean, p_mean_doc = write_cost_proof("p_mean", "probe dist-mean-beats gpt-5-2-high deepseek-3-2-high")
        rc, out = run_cli("verify-proof", str(p_mean), str(lin_tsv), str(log_tsv))
        checks.append(("verify_jensen_mean_flip", rc == 14 and "outcome=FRAME-ARTIFACT" in out, f"rc={rc} {out}"))

        # 2. Median cost ordering survives log scale -> REFUSED probe-is-invariant (exit 3)
        p_med, _ = write_cost_proof("p_med", "probe dist-median-beats deepseek-3-2-high gpt-5-2-high")
        rc, out = run_cli("verify-proof", str(p_med), str(lin_tsv), str(log_tsv))
        checks.append(("verify_median_invariant_refused", rc == 3 and "condition=probe-is-invariant" in out, f"rc={rc} {out}"))

        # 3. Anti-flip check: claiming false direction in source -> REFUSED claim-not-true-in-source (exit 3)
        p_flip, _ = write_cost_proof("p_flip", "probe dist-mean-beats deepseek-3-2-high gpt-5-2-high")
        rc, out = run_cli("verify-proof", str(p_flip), str(lin_tsv), str(log_tsv))
        checks.append(("verify_antiflip_refused", rc == 3 and "condition=claim-not-true-in-source" in out, f"rc={rc} {out}"))

        # 4. Adopt shift edge + check-probe over ledger shift graph
        edge_doc = (
            "reality 2\n"
            "shift-edge\n"
            f"source-foundation sha256 {fid_lin}\n"
            f"target-foundation sha256 {fid_log}\n"
            f"source-table sha256 {h_lin}\n"
            f"target-table sha256 {h_log}\n"
            "epsilon 1e-4\n"
            "shift dist-log inverse dist-exp\n"
        )
        sig_e = ssh_sign(key_paths["reality-shift-1"], "reality-shift-1", edge_doc, work, "shift_log")
        rc, out = run_cli("adopt-shift", str(ledger), str(work / "shift_log.doc"), str(sig_e), ns_keys["reality-shift-1"], str(lin_tsv), str(log_tsv))
        checks.append(("adopt_dist_log_shift", rc == 9, f"rc={rc} {out}"))

        for qname, pline, exp_rc, exp_tok in [
            ("check_probe_mean_artifact", "probe dist-mean-beats gpt-5-2-high deepseek-3-2-high", 14, "outcome=FRAME-ARTIFACT"),
            ("check_probe_median_invariant", "probe dist-median-beats deepseek-3-2-high gpt-5-2-high", 16, "outcome=INVARIANT-UNDER"),
        ]:
            qdoc = f"reality 2\nprobe-query\nfoundation sha256 {fid_lin}\n{pline}\n"
            qpath = work / f"{qname}.query"
            qpath.write_bytes(qdoc.encode("ascii"))
            rc, out = run_cli("check-probe", str(ledger), str(qpath))
            checks.append((qname, rc == exp_rc and exp_tok in out, f"rc={rc} {out}"))

        # 5. Symmetric dist-log shift CANNOT undermine linear-mean-cost-frame foundation
        sig_u = ssh_sign(key_paths["reality-transform-1"], "reality-transform-1", p_mean_doc, work, "undermine_lin")
        rc, out = run_cli(
            "undermine-transform",
            str(ledger),
            str(work / "undermine_lin.doc"),
            str(sig_u),
            ns_keys["reality-transform-1"],
            str(lin_tsv),
            str(log_tsv),
        )
        checks.append(("undermine_linear_mean_frame_refused", rc == 3 and "condition=symmetric-morphism" in out, f"rc={rc} {out}"))

        # 6. Downstream measure remains HOLDS (foundation intact)
        rc, out = run_cli("check", str(ledger), str(meas_path), str(claim_tsv))
        checks.append((
            "measure_remains_holds",
            rc == 0 and "outcome=HOLDS " in out,
            f"rc={rc} {out}",
        ))

        rc, out = run_cli("impact", str(ledger), fid_lin)
        checks.append((
            "impact_reports_foundation_intact",
            rc == 13 and "undermined=no" in out and "measures=1" in out,
            f"rc={rc} {out.splitlines()[0]}",
        ))

        # --- PART B: Real Sampling-Noise Resolution via compare-models (projection dist-noise) ---
        # Observed = real claude-4-6-opus 0/1 outcomes; Candidates = real gpt-5-2-high & deepseek-3-2-high
        for tag, n_slice, exp_rc, exp_tok in [
            ("compare_50_underdetermined", 50, 17, "outcome=UNDERDETERMINED"),
            ("compare_500_uncontested", 500, 15, "outcome=UNCONTESTED"),
        ]:
            obs_p = work / f"obs_{n_slice}.tsv"
            gpt_p = work / f"gpt_{n_slice}.tsv"
            ds_p = work / f"ds_{n_slice}.tsv"
            h_obs = write_dist_tsv(obs_p, [("swe_verified", v) for v in opus_500[:n_slice]])
            h_gpt = write_dist_tsv(gpt_p, [("swe_verified", v) for v in gpt_500[:n_slice]])
            h_ds = write_dist_tsv(ds_p, [("swe_verified", v) for v in ds_500[:n_slice]])

            spec_doc = (
                "reality 2\n"
                "model-comparison\n"
                f"observed-table sha256 {h_obs}\n"
                "epsilon 1e-4\n"
                "projection dist-noise discards sampling_noise\n"
                f"candidate-table sha256 {h_gpt}\n"
                f"candidate-table sha256 {h_ds}\n"
            )
            spec_p = work / f"{tag}.spec"
            spec_p.write_bytes(spec_doc.encode("ascii"))
            rc, out = run_cli("compare-models", str(spec_p), str(obs_p), str(gpt_p), str(ds_p))
            checks.append((tag, rc == exp_rc and exp_tok in out, f"rc={rc} {out}"))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    failed = 0
    print("\nCLI Verification Results (unmodified v2/reality_v2.py):")
    for label, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"  [{status}] {label}: {detail}")

    print(f"\nSUMMARY: {len(checks) - failed}/{len(checks)} checks passed, {failed} mismatches")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
