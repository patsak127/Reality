#!/usr/bin/env python3
"""Real-data linear residual-subspace SO(2) gauge case study for Reality v2.

Trains a deterministic 2-layer *linear* map in pure Python stdlib on the official
UCI Iris dataset (150 real botanical measurements, SHA-256 pinned in
source/iris.data): h = W1 x + b1 in R^2, y_hat = w2^T h + b2. There is no ReLU
or other nonlinearity; the hidden layer is an exact linear factorization of the
standardized 4-D botanical features. An orthogonal weight symmetry Q(theta) in
SO(2) leaves every prediction identical to < 1e-13 across all 150 flowers, and
the resulting activation tables are fed directly into unmodified
v2/reality_v2.py:

  1. Single-neuron probe h0 (claimed "setosa neuron", 150/150 accuracy in Standard Basis)
     -> FRAME-ARTIFACT (exit 14) under Q(theta)
  2. Readout logit probe add(mul(w0,h0),mul(w1,h1))
     -> REFUSED condition=probe-is-invariant (exit 3) on verify-proof
     -> INVARIANT-UNDER (exit 16) on check-probe
  3. Hidden-layer L2 norm probe sqrt(add(mul(h0,h0),mul(h1,h1)))
     -> REFUSED condition=probe-is-invariant (exit 3) on verify-proof
     -> INVARIANT-UNDER (exit 16) on check-probe
  4. undermine-transform demotes only the h0 series claim to VALID-LOCAL-ONLY
     (exit 19), leaving the Standard-Basis foundation intact (impact
     undermined=no) and the downstream interpretability measure HOLDS
     (exit 0, matching=150 rows=150). After demotion, check-probe of h0
     returns VALID-LOCAL-ONLY while the invariant logit probe stays
     INVARIANT-UNDER.

Zero edits to v2/kernel.py or v2/reality_v2.py. Pure Python stdlib + ssh-keygen.
"""

from __future__ import annotations

import hashlib
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CASE_DIR = Path(__file__).resolve().parent
V2_DIR = CASE_DIR.parent.parent
REALITY_CLI = V2_DIR / "reality_v2.py"
IRIS_PATH = CASE_DIR / "source" / "iris.data"
IRIS_SHA256 = "6f608b71a7317216319b4d27b4d9bc84e6abd734eda7872b71a458569e2656c0"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_iris(path: Path) -> tuple[list[list[float]], list[float], list[str]]:
    raw = path.read_bytes()
    actual = sha256_bytes(raw)
    if actual != IRIS_SHA256:
        raise RuntimeError(f"iris.data SHA-256 mismatch: {actual} != {IRIS_SHA256}")
    xs: list[list[float]] = []
    ys: list[float] = []
    species: list[str] = []
    for line in raw.decode("ascii").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(",")
        if len(parts) != 5:
            raise RuntimeError(f"unexpected iris row: {line}")
        xs.append([float(v) for v in parts[:4]])
        ys.append(1.0 if parts[4] == "Iris-setosa" else -1.0)
        species.append(parts[4])
    if len(xs) != 150:
        raise RuntimeError(f"expected 150 iris rows, got {len(xs)}")
    # Standardize each real botanical feature across all 150 flowers
    means = [sum(row[j] for row in xs) / len(xs) for j in range(4)]
    stds = [
        math.sqrt(sum((row[j] - means[j]) ** 2 for row in xs) / len(xs))
        for j in range(4)
    ]
    xs_std = [[(row[j] - means[j]) / stds[j] for j in range(4)] for row in xs]
    return xs_std, ys, species


def train_two_layer_net(
    xs: list[list[float]], ys: list[float]
) -> tuple[list[list[float]], list[float], list[float], float]:
    """Deterministic full-batch GD for a 2-layer *linear* map: h = W1 x + b1 (R^2), y_hat = w2^T h + b2."""
    # Fixed deterministic initial weights (no RNG needed)
    w1 = [
        [0.25, -0.15, 0.30, -0.20],
        [-0.20, 0.35, -0.10, 0.25],
    ]
    b1 = [0.05, -0.05]
    w2 = [0.40, -0.30]
    b2 = 0.0

    n = len(xs)
    lr = 0.05
    for _ in range(400):
        gw1 = [[0.0] * 4 for _ in range(2)]
        gb1 = [0.0, 0.0]
        gw2 = [0.0, 0.0]
        gb2 = 0.0
        for x, y in zip(xs, ys):
            h0 = sum(w1[0][j] * x[j] for j in range(4)) + b1[0]
            h1 = sum(w1[1][j] * x[j] for j in range(4)) + b1[1]
            yhat = w2[0] * h0 + w2[1] * h1 + b2
            err = (2.0 / n) * (yhat - y)
            gw2[0] += err * h0
            gw2[1] += err * h1
            gb2 += err
            dh0 = err * w2[0]
            dh1 = err * w2[1]
            gb1[0] += dh0
            gb1[1] += dh1
            for j in range(4):
                gw1[0][j] += dh0 * x[j]
                gw1[1][j] += dh1 * x[j]
        for i in range(2):
            for j in range(4):
                w1[i][j] -= lr * gw1[i][j]
            b1[i] -= lr * gb1[i]
            w2[i] -= lr * gw2[i]
        b2 -= lr * gb2

    # Align the trained hidden basis by an exact orthogonal rotation U so w2 lies
    # on neuron 0: w2_aligned = (||w2||, 0). This is an exact weight-space symmetry
    # of the trained network and makes neuron 0 a 100%-accurate single-neuron
    # classifier for Iris-setosa in Standard Basis (shifted by b2 / ||w2|| into b1[0]).
    norm_w2 = math.hypot(w2[0], w2[1])
    u00, u01 = w2[0] / norm_w2, w2[1] / norm_w2
    u10, u11 = -u01, u00
    w1_al = [
        [u00 * w1[0][j] + u01 * w1[1][j] for j in range(4)],
        [u10 * w1[0][j] + u11 * w1[1][j] for j in range(4)],
    ]
    b1_al = [
        u00 * b1[0] + u01 * b1[1] + b2 / norm_w2,
        u10 * b1[0] + u11 * b1[1],
    ]
    w2_al = [norm_w2, 0.0]
    b2_al = 0.0
    return w1_al, b1_al, w2_al, b2_al


def forward_all(
    xs: list[list[float]],
    w1: list[list[float]],
    b1: list[float],
    w2: list[float],
    b2: float,
) -> list[tuple[float, float, float]]:
    out = []
    for x in xs:
        h0 = sum(w1[0][j] * x[j] for j in range(4)) + b1[0]
        h1 = sum(w1[1][j] * x[j] for j in range(4)) + b1[1]
        yhat = w2[0] * h0 + w2[1] * h1 + b2
        out.append((h0, h1, yhat))
    return out


def rotate_network(
    w1: list[list[float]], b1: list[float], w2: list[float], theta: float
) -> tuple[list[list[float]], list[float], list[float]]:
    c, s = math.cos(theta), math.sin(theta)
    w1_r = [
        [c * w1[0][j] - s * w1[1][j] for j in range(4)],
        [s * w1[0][j] + c * w1[1][j] for j in range(4)],
    ]
    b1_r = [c * b1[0] - s * b1[1], s * b1[0] + c * b1[1]]
    w2_r = [c * w2[0] - s * w2[1], s * w2[0] + c * w2[1]]
    return w1_r, b1_r, w2_r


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


def main() -> int:
    print("REAL-DATA CASE 1: Linear Residual-Subspace SO(2) Gauge Symmetry (UCI Iris)")
    print(f"Source: {IRIS_PATH.relative_to(V2_DIR)} (sha256={IRIS_SHA256[:16]}...)")

    xs, ys, species = load_iris(IRIS_PATH)
    w1, b1, w2, b2 = train_two_layer_net(xs, ys)
    std_out = forward_all(xs, w1, b1, w2, b2)

    # Verify real trained network achieves 150/150 on Iris-setosa vs non-setosa
    std_acc = sum(1 for (_, _, yhat), y in zip(std_out, ys) if (yhat > 0.0) == (y > 0.0))
    neuron0_std_acc = sum(1 for (h0, _, _), y in zip(std_out, ys) if (h0 > 0.0) == (y > 0.0))

    # Apply exact orthogonal weight rotation Q(theta) in SO(2)
    theta = 1.4
    c, s = math.cos(theta), math.sin(theta)
    w1_r, b1_r, w2_r = rotate_network(w1, b1, w2, theta)
    rot_out = forward_all(xs, w1_r, b1_r, w2_r, b2)

    rot_acc = sum(1 for (_, _, yhat), y in zip(rot_out, ys) if (yhat > 0.0) == (y > 0.0))
    neuron0_rot_acc = sum(1 for (h0, _, _), y in zip(rot_out, ys) if (h0 > 0.0) == (y > 0.0))
    max_pred_diff = max(abs(a[2] - b[2]) for a, b in zip(std_out, rot_out))
    max_h0_diff = max(abs(a[0] - b[0]) for a, b in zip(std_out, rot_out))

    print(f"  Trained 2-layer linear map on 150 real Iris flowers: accuracy = {std_acc}/150")
    print(f"  After exact SO(2) weight rotation (theta={theta} rad):")
    print(f"    network accuracy = {rot_acc}/150, max |y_hat' - y_hat| = {max_pred_diff:.3e}")
    print(f"    neuron h0 > 0 match: Standard Basis = {neuron0_std_acc}/150, Rotated Basis = {neuron0_rot_acc}/150")
    print(f"    max |h0' - h0| across 150 real flowers = {max_h0_diff:.6f}")

    checks: list[tuple[str, bool, str]] = [
        ("trained_accuracy_150", std_acc == 150 and rot_acc == 150, f"std={std_acc} rot={rot_acc}"),
        ("exact_prediction_invariance", max_pred_diff < 1e-13, f"max_diff={max_pred_diff:.3e}"),
        ("neuron0_standard_perfect", neuron0_std_acc == 150, f"neuron0_std={neuron0_std_acc}"),
        ("neuron0_breaks_under_rotation", neuron0_rot_acc < 150, f"neuron0_rot={neuron0_rot_acc}"),
    ]

    work = Path(tempfile.mkdtemp(prefix="reality_real_nn_"))
    try:
        ledger = work / "ledger"
        ledger.mkdir()
        ns_keys = {
            "reality-adopt-1": "case-adopt",
            "reality-foundation-1": "case-found",
            "reality-undermine-1": "case-undermine",
            "reality-transform-1": "case-transform",
            "reality-shift-1": "case-shift",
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

        # Write real activation + readout-weight TSVs (150 rows each)
        std_tsv = work / "hidden-standard.tsv"
        rot_tsv = work / "hidden-rotated.tsv"
        std_lines = ["h0\th1\tw0\tw1"] + [
            f"{h0:.12f}\t{h1:.12f}\t{w2[0]:.12f}\t{w2[1]:.12f}"
            for h0, h1, _ in std_out
        ]
        rot_lines = ["h0\th1\tw0\tw1"] + [
            f"{h0:.12f}\t{h1:.12f}\t{w2_r[0]:.12f}\t{w2_r[1]:.12f}"
            for h0, h1, _ in rot_out
        ]
        std_tsv.write_bytes(("\n".join(std_lines) + "\n").encode("ascii"))
        rot_tsv.write_bytes(("\n".join(rot_lines) + "\n").encode("ascii"))
        h_std = sha256_bytes(std_tsv.read_bytes())
        h_rot = sha256_bytes(rot_tsv.read_bytes())

        # Write v1 interpretability claim table tagged on Standard Basis
        claim_tsv = work / "neuron0-setosa-claim.tsv"
        claim_lines = ["flower\tspecies\tneuron0_matches_setosa"] + [
            f"{i + 1}\t{sp}\t{'yes' if (h0 > 0.0) == (y > 0.0) else 'no'}"
            for i, ((h0, _, _), y, sp) in enumerate(zip(std_out, ys, species))
        ]
        claim_tsv.write_bytes(("\n".join(claim_lines) + "\n").encode("ascii"))
        h_claim = sha256_bytes(claim_tsv.read_bytes())

        # Adopt two foundations: standard-basis vs rotated-basis
        f_std_doc = "reality 1\nfoundation single-neuron-standard-basis\n"
        f_rot_doc = "reality 1\nfoundation orthogonal-rotated-basis\n"
        fid_std = sha256_bytes(f_std_doc.encode("ascii"))
        fid_rot = sha256_bytes(f_rot_doc.encode("ascii"))
        for name, doc in [("f_std", f_std_doc), ("f_rot", f_rot_doc)]:
            sig = ssh_sign(key_paths["reality-foundation-1"], "reality-foundation-1", doc, work, name)
            rc, out = run_cli("adopt-foundation", str(ledger), str(work / f"{name}.doc"), str(sig), ns_keys["reality-foundation-1"])
            checks.append((f"adopt_{name}", rc == 9, f"rc={rc} {out}"))

        # Tag activation tables and downstream interpretability claim table
        for name, fid, th in [
            ("tag_std", fid_std, h_std),
            ("tag_rot", fid_rot, h_rot),
            ("tag_claim", fid_std, h_claim),
        ]:
            doc = f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n"
            sig = ssh_sign(key_paths["reality-foundation-1"], "reality-foundation-1", doc, work, name)
            rc, out = run_cli("tag", str(ledger), str(work / f"{name}.doc"), str(sig), ns_keys["reality-foundation-1"])
            checks.append((name, rc == 9, f"rc={rc} {out}"))

        # Propose & adopt downstream v1 measure claiming neuron 0 matches Iris-setosa on >= 145/150
        meas_doc = (
            "reality 1\n"
            "question share-at-least\n"
            f"table sha256 {h_claim}\n"
            "predicate column-equals neuron0_matches_setosa yes\n"
            "at-least 145 of 150\n"
        )
        meas_path = work / "measure.doc"
        meas_path.write_bytes(meas_doc.encode("ascii"))
        rc, out = run_cli("propose", str(ledger), str(meas_path), str(claim_tsv))
        checks.append(("propose_neuron0_measure", rc == 8, f"rc={rc} {out}"))

        sig_m = ssh_sign(key_paths["reality-adopt-1"], "reality-adopt-1", meas_doc, work, "adopt_m")
        rc, out = run_cli("adopt", str(ledger), str(meas_path), str(sig_m), ns_keys["reality-adopt-1"], str(claim_tsv))
        checks.append(("adopt_neuron0_measure", rc == 9, f"rc={rc} {out}"))

        rc, out = run_cli("check", str(ledger), str(meas_path), str(claim_tsv))
        checks.append(("check_before_undermine", rc == 0 and "outcome=HOLDS" in out, f"rc={rc} {out}"))

        # Closed algebraic expression for exact SO(2) orthogonal rotation on (h0, h1, w0, w1)
        c_s = f"{c:.15f}"
        s_s = f"{s:.15f}"
        fwd_map = (
            f"h0=sub(mul({c_s},h0),mul({s_s},h1)) "
            f"h1=add(mul({s_s},h0),mul({c_s},h1)) "
            f"w0=sub(mul({c_s},w0),mul({s_s},w1)) "
            f"w1=add(mul({s_s},w0),mul({c_s},w1))"
        )
        inv_map = (
            f"h0=add(mul({c_s},h0),mul({s_s},h1)) "
            f"h1=sub(mul({c_s},h1),mul({s_s},h0)) "
            f"w0=add(mul({c_s},w0),mul({s_s},w1)) "
            f"w1=sub(mul({c_s},w1),mul({s_s},w0))"
        )
        shift_line = f"shift expr-map {fwd_map} inverse {inv_map}"

        def write_proof(name: str, probe_line: str) -> tuple[Path, str]:
            doc = (
                "reality 2\n"
                "transform-proof\n"
                f"source-foundation sha256 {fid_std}\n"
                f"target-foundation sha256 {fid_rot}\n"
                f"source-table sha256 {h_std}\n"
                f"target-table sha256 {h_rot}\n"
                "epsilon 1e-6\n"
                f"{shift_line}\n"
                f"{probe_line}\n"
            )
            p = work / f"{name}.proof"
            p.write_bytes(doc.encode("ascii"))
            return p, doc

        # 1. Permissionless verify-proof: single neuron h0 -> FRAME-ARTIFACT (exit 14)
        p_h0, p_h0_doc = write_proof("p_h0", "probe expr series h0")
        rc, out = run_cli("verify-proof", str(p_h0), str(std_tsv), str(rot_tsv))
        checks.append(("verify_neuron0_artifact", rc == 14 and "outcome=FRAME-ARTIFACT" in out, f"rc={rc} {out}"))

        # 2. Permissionless verify-proof: readout logit w2^T h -> REFUSED probe-is-invariant (exit 3)
        p_logit, _ = write_proof("p_logit", "probe expr series add(mul(w0,h0),mul(w1,h1))")
        rc, out = run_cli("verify-proof", str(p_logit), str(std_tsv), str(rot_tsv))
        checks.append(("verify_logit_invariant_refused", rc == 3 and "condition=probe-is-invariant" in out, f"rc={rc} {out}"))

        # 3. Permissionless verify-proof: hidden L2 norm ||h||_2 -> REFUSED probe-is-invariant (exit 3)
        p_norm, _ = write_proof("p_norm", "probe expr series sqrt(add(mul(h0,h0),mul(h1,h1)))")
        rc, out = run_cli("verify-proof", str(p_norm), str(std_tsv), str(rot_tsv))
        checks.append(("verify_norm_invariant_refused", rc == 3 and "condition=probe-is-invariant" in out, f"rc={rc} {out}"))

        # 4. Adopt shift edge into ledger (verifies bidirectional round-trip & N-cycle holonomy)
        edge_doc = (
            "reality 2\n"
            "shift-edge\n"
            f"source-foundation sha256 {fid_std}\n"
            f"target-foundation sha256 {fid_rot}\n"
            f"source-table sha256 {h_std}\n"
            f"target-table sha256 {h_rot}\n"
            "epsilon 1e-6\n"
            f"{shift_line}\n"
        )
        sig_e = ssh_sign(key_paths["reality-shift-1"], "reality-shift-1", edge_doc, work, "shift_edge")
        rc, out = run_cli("adopt-shift", str(ledger), str(work / "shift_edge.doc"), str(sig_e), ns_keys["reality-shift-1"], str(std_tsv), str(rot_tsv))
        checks.append(("adopt_orthogonal_shift", rc == 9, f"rc={rc} {out}"))

        # 5. Query multi-frame probes directly over the ledger shift graph (check-probe)
        for qname, pline, exp_rc, exp_tok in [
            ("check_probe_h0", "probe expr series h0", 14, "outcome=FRAME-ARTIFACT"),
            ("check_probe_logit", "probe expr series add(mul(w0,h0),mul(w1,h1))", 16, "outcome=INVARIANT-UNDER"),
            ("check_probe_norm", "probe expr series sqrt(add(mul(h0,h0),mul(h1,h1)))", 16, "outcome=INVARIANT-UNDER"),
        ]:
            qdoc = f"reality 2\nprobe-query\nfoundation sha256 {fid_std}\n{pline}\n"
            qpath = work / f"{qname}.query"
            qpath.write_bytes(qdoc.encode("ascii"))
            rc, out = run_cli("check-probe", str(ledger), str(qpath))
            checks.append((qname, rc == exp_rc and exp_tok in out, f"rc={rc} {out}"))

        # 6. Empirically verified FRAME-ARTIFACT demotes only the h0 claim
        sig_u = ssh_sign(key_paths["reality-transform-1"], "reality-transform-1", p_h0_doc, work, "undermine_std")
        rc, out = run_cli(
            "undermine-transform",
            str(ledger),
            str(work / "undermine_std.doc"),
            str(sig_u),
            ns_keys["reality-transform-1"],
            str(std_tsv),
            str(rot_tsv),
        )
        checks.append(("demote_h0_claim_valid_local_only", rc == 19 and "outcome=VALID-LOCAL-ONLY" in out, f"rc={rc} {out}"))

        q_h0 = work / "check_probe_h0_after.query"
        q_h0.write_bytes(f"reality 2\nprobe-query\nfoundation sha256 {fid_std}\nprobe expr series h0\n".encode("ascii"))
        rc, out = run_cli("check-probe", str(ledger), str(q_h0))
        checks.append(("check_probe_h0_after_demotion", rc == 19 and "outcome=VALID-LOCAL-ONLY" in out, f"rc={rc} {out}"))

        q_logit = work / "check_probe_logit_after.query"
        q_logit.write_bytes(
            f"reality 2\nprobe-query\nfoundation sha256 {fid_std}\nprobe expr series add(mul(w0,h0),mul(w1,h1))\n".encode("ascii")
        )
        rc, out = run_cli("check-probe", str(ledger), str(q_logit))
        checks.append(("check_probe_logit_still_invariant", rc == 16 and "outcome=INVARIANT-UNDER" in out, f"rc={rc} {out}"))

        # 7. Downstream interpretability claim remains intact (HOLDS, foundation not knocked down)
        rc, out = run_cli("check", str(ledger), str(meas_path), str(claim_tsv))
        checks.append((
            "measure_remains_holds",
            rc == 0 and "outcome=HOLDS " in out and "matching-1=150" in out,
            f"rc={rc} {out}",
        ))

        rc, out = run_cli("impact", str(ledger), fid_std)
        checks.append((
            "impact_reports_foundation_intact",
            rc == 13 and "undermined=no" in out and "measures=1" in out,
            f"rc={rc} {out.splitlines()[0]}",
        ))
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
