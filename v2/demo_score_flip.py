#!/usr/bin/env python3
"""Minimal, reproducible Reality v2 CLI demo on a real score flip.

Uses the committed Apple GSM-Symbolic tables in v2/tables/ (zero repo writes):
  - v2/tables/llm-gsm8k-100.tsv (static GSM8K-100)
  - v2/tables/llm-gsm-noop.tsv  (GSM-Symbolic-NoOp)
  - v2/tables/llm-gsm8k-100-open.tsv (unrelated open-weights empirical measure)

Demonstrates end-to-end against unmodified v2/reality_v2.py:
  1. verify-proof        -> FRAME-ARTIFACT (exit 14) on Phi-3-mini-128k-instruct > Llama3-8b-instruct
  2. undermine-transform -> VALID-LOCAL-ONLY (exit 19) demoting only that claim
  3. impact              -> undermined=no (exit 13), foundation left intact
  4. check               -> HOLDS (exit 0, 8/21) on the unrelated measure tagged to the same foundation
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
V2 = HERE / "reality_v2.py"
TABLES = HERE / "tables"
GSM_STATIC = TABLES / "llm-gsm8k-100.tsv"
GSM_NOOP = TABLES / "llm-gsm-noop.tsv"
GSM_OPEN = TABLES / "llm-gsm8k-100-open.tsv"

WINNER = "Phi-3-mini-128k-instruct"
LOSER = "Llama3-8b-instruct"

NS_KEYS = {
    "reality-adopt-1": "DEMO-ADOPT",
    "reality-foundation-1": "DEMO-FOUND",
    "reality-transform-1": "DEMO-TRANSFORM",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("ascii"))


def _extract_scores(src: Path, dst: Path) -> dict[str, str]:
    lines = src.read_text(encoding="ascii").splitlines()
    header = lines[0].split("\t")
    mi, ai = header.index("model"), header.index("accuracy_pct")
    scores: dict[str, str] = {}
    out = ["entity\tscore"]
    for row in lines[1:]:
        cols = row.split("\t")
        scores[cols[mi]] = cols[ai]
        out.append(f"{cols[mi]}\t{cols[ai]}")
    _write(dst, "\n".join(out) + "\n")
    return scores


def _sign(work: Path, filename: str, namespace: str) -> str:
    kid = NS_KEYS[namespace]
    sig = work / f"{filename}.sig"
    if sig.exists():
        sig.unlink()
    subprocess.run(
        ["ssh-keygen", "-q", "-Y", "sign", "-f", f"key_{kid}", "-n", namespace, filename],
        cwd=work, stdin=subprocess.DEVNULL, check=True,
    )
    return f"{filename}.sig"


def _cli(work: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(V2), *args], cwd=work, capture_output=True)
    err = proc.stderr.decode("ascii", "replace").strip()
    if err:
        raise RuntimeError(f"reality_v2.py stderr for {args}: {err}")
    out = proc.stdout.decode("ascii", "replace").replace("\r\n", "\n").removesuffix("\n")
    return proc.returncode, out


def _must(work: Path, want_rc: int, *args: str) -> str:
    rc, out = _cli(work, *args)
    if rc != want_rc:
        raise RuntimeError(f"expected exit {want_rc} for {args}, got {rc}: {out}")
    return out


def main() -> int:
    if shutil.which("ssh-keygen") is None:
        print("error: ssh-keygen (OpenSSH) is required on PATH", file=sys.stderr)
        return 4

    work = Path(tempfile.mkdtemp(prefix="reality-v2-flip."))
    try:
        (work / "ledger").mkdir()
        adopters = []
        for ns, kid in NS_KEYS.items():
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", kid, "-f", f"key_{kid}"],
                cwd=work, stdin=subprocess.DEVNULL, check=True,
            )
            pub = (work / f"key_{kid}.pub").read_text(encoding="ascii").split()
            adopters.append(f'{kid} namespaces="{ns}" {pub[0]} {pub[1]}')
        _write(work / "ledger" / "adopters", "\n".join(adopters) + "\n")

        s_static = _extract_scores(GSM_STATIC, work / "gsm-static.tsv")
        s_noop = _extract_scores(GSM_NOOP, work / "gsm-noop.tsv")
        h_static = _sha(work / "gsm-static.tsv")
        h_noop = _sha(work / "gsm-noop.tsv")
        h_open = _sha(GSM_OPEN)

        _write(work / "f-static.txt", "reality 1\nfoundation gsm8k-100\n")
        _write(work / "f-noop.txt", "reality 1\nfoundation gsm-symbolic-noop\n")
        f_static, f_noop = _sha(work / "f-static.txt"), _sha(work / "f-noop.txt")

        kf = NS_KEYS["reality-foundation-1"]
        for fname in ("f-static.txt", "f-noop.txt"):
            _must(work, 9, "adopt-foundation", "ledger", fname, _sign(work, fname, "reality-foundation-1"), kf)

        for idx, (th, fid) in enumerate(((h_static, f_static), (h_noop, f_noop), (h_open, f_static))):
            tf = f"tag-{idx}.txt"
            _write(work / tf, f"reality 1\ntag\ntable sha256 {th}\nrests-on sha256 {fid}\n")
            _must(work, 9, "tag", "ledger", tf, _sign(work, tf, "reality-foundation-1"), kf)

        _write(
            work / "q-open.txt",
            f"reality 1\nquestion share-at-least\ntable sha256 {h_open}\n"
            f"predicate column-equals meets_80pct yes\nat-least 1 of 3\n",
        )
        _must(work, 8, "propose", "ledger", "q-open.txt", str(GSM_OPEN))
        _must(work, 9, "adopt", "ledger", "q-open.txt",
              _sign(work, "q-open.txt", "reality-adopt-1"), NS_KEYS["reality-adopt-1"], str(GSM_OPEN))

        _write(
            work / "proof.txt",
            f"reality 2\ntransform-proof\n"
            f"source-foundation sha256 {f_static}\n"
            f"target-foundation sha256 {f_noop}\n"
            f"source-table sha256 {h_static}\n"
            f"target-table sha256 {h_noop}\n"
            f"epsilon 0.5\n"
            f"shift equivalence-span discards-source perturbation_robustness discards-target shortcut\n"
            f"probe model-beats {WINNER} {LOSER}\n",
        )
        proof_sig = _sign(work, "proof.txt", "reality-transform-1")

        print(
            f"# {GSM_STATIC.name} -> {GSM_NOOP.name}: "
            f"{WINNER} {s_static[WINNER]}->{s_noop[WINNER]} vs "
            f"{LOSER} {s_static[LOSER]}->{s_noop[LOSER]}"
        )

        steps = (
            (14, ("verify-proof", "proof.txt", "gsm-static.tsv", "gsm-noop.tsv"),
             ("verify-proof", "proof.txt", "gsm-static.tsv", "gsm-noop.tsv")),
            (19, ("undermine-transform", "ledger", "proof.txt", proof_sig, NS_KEYS["reality-transform-1"],
                  "gsm-static.tsv", "gsm-noop.tsv"),
             ("undermine-transform", "ledger", "proof.txt", proof_sig, NS_KEYS["reality-transform-1"],
                  "gsm-static.tsv", "gsm-noop.tsv")),
            (13, ("impact", "ledger", f_static),
             ("impact", "ledger", f_static)),
            (0, ("check", "ledger", "q-open.txt", str(GSM_OPEN)),
             ("check", "ledger", "q-open.txt", "v2/tables/llm-gsm8k-100-open.tsv")),
        )

        for want_rc, cli_args, display_args in steps:
            print(f"$ reality_v2.py {' '.join(display_args)}")
            rc, out = _cli(work, *cli_args)
            print(out)
            print(f"exit={rc}")
            if rc != want_rc:
                raise RuntimeError(f"expected exit {want_rc} for {display_args}, got {rc}")

        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
