#!/usr/bin/env python3
"""Minimal, reproducible Reality v2 CLI demo on the real aperture-bench results (commit 344a097).

Modeled on v2/demo_score_flip.py. All inputs are written inside a
tempfile.TemporaryDirectory(); nothing in the repo is written.

Encodes the aperture-bench held-out results as entity/score TSV tables and runs
unmodified v2/reality_v2.py against them:

  1. Timeout-cap flip (Neon High vs. Carbon High), probe model-beats Neon-High Carbon-High
       unbounded (--print-timeout 0):  Neon 20/20 vs Carbon 13/20
       20m cap   (--print-timeout 20m): Neon 10/20 vs Carbon 13/20
         (only task-02 at 18m34s and task-03 at 19m55s finish; task-01 at 28m26s
          and task-04 at 23m21s time out)
     verify-proof -> FRAME-ARTIFACT (exit 14)?

  2. task-01 AST validator flip, probe model-beats Carbon-High Neon-High
       grader-26d1390: Carbon 1.00 vs Neon 0.00 (nested-closure bug on self._bfs_dist_map)
       grader-87a18b9: Carbon 1.00 vs Neon 1.00
     undermine-transform on grader-26d1390 -> VALID-LOCAL-ONLY (exit 19)
     task-04 measure (Neon 1.00 vs Carbon 0.20), tagged to grader-26d1390 -> HOLDS (exit 0)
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

NEON = "Neon-High"
CARBON = "Carbon-High"

NS_KEYS = {
    "reality-adopt-1": "DEMO-ADOPT",
    "reality-foundation-1": "DEMO-FOUND",
    "reality-transform-1": "AST-NESTED-CLOSURE-BUG",
}

# aperture-bench @ 344a097, held-out levels won (of 5) per task.
NEON_UNBOUNDED = {"task-01": 5, "task-02": 5, "task-03": 5, "task-04": 5}   # 20/20
CARBON_LEVELS = {"task-01": 5, "task-02": 5, "task-03": 2, "task-04": 1}           # 13/20
# Neon High wall-clock per task; under a 20m cap a task that did not finish scores 0.
NEON_WALLCLOCK_S = {"task-01": 28 * 60 + 26, "task-02": 18 * 60 + 34,
                    "task-03": 19 * 60 + 55, "task-04": 23 * 60 + 21}
CAP_S = 20 * 60
NEON_CAPPED = {t: (n if NEON_WALLCLOCK_S[t] <= CAP_S else 0) for t, n in NEON_UNBOUNDED.items()}  # 10/20

# task-01 reward under the two graders; task-04 reward (unaffected by the validator bug).
T01_OLD = {CARBON: "1.00", NEON: "0.00"}   # grader-26d1390 (nested-closure bug)
T01_NEW = {CARBON: "1.00", NEON: "1.00"}   # grader-87a18b9 (fixed)
T04 = {NEON: "1.00", CARBON: "0.20"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("ascii"))


def _score_table(path: Path, scores: dict[str, object]) -> None:
    _write(path, "entity\tscore\n" + "".join(f"{k}\t{v}\n" for k, v in scores.items()))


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


def _init_ledger(work: Path) -> None:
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


def _adopt_foundation(work: Path, fname: str, name: str) -> str:
    _write(work / fname, f"reality 1\nfoundation {name}\n")
    kf = NS_KEYS["reality-foundation-1"]
    _must(work, 9, "adopt-foundation", "ledger", fname, _sign(work, fname, "reality-foundation-1"), kf)
    return _sha(work / fname)


def _tag(work: Path, idx: int, table_hash: str, foundation: str) -> None:
    tf = f"tag-{idx}.txt"
    _write(work / tf, f"reality 1\ntag\ntable sha256 {table_hash}\nrests-on sha256 {foundation}\n")
    _must(work, 9, "tag", "ledger", tf, _sign(work, tf, "reality-foundation-1"),
          NS_KEYS["reality-foundation-1"])


def _proof(src_f: str, tgt_f: str, src_t: str, tgt_t: str, winner: str, loser: str,
           disc_src: str, disc_tgt: str) -> str:
    return (
        f"reality 2\ntransform-proof\n"
        f"source-foundation sha256 {src_f}\n"
        f"target-foundation sha256 {tgt_f}\n"
        f"source-table sha256 {src_t}\n"
        f"target-table sha256 {tgt_t}\n"
        f"epsilon 0.5\n"
        f"shift equivalence-span discards-source {disc_src} discards-target {disc_tgt}\n"
        f"probe model-beats {winner} {loser}\n"
    )


def _step(work: Path, want_rc: int, cli_args: tuple[str, ...], results: list[tuple[str, int, int]]) -> None:
    print(f"$ reality_v2.py {' '.join(cli_args)}")
    rc, out = _cli(work, *cli_args)
    print(out)
    print(f"exit={rc}")
    results.append((cli_args[0], want_rc, rc))


def scenario_timeout(root: Path, results: list[tuple[str, int, int]]) -> None:
    work = root / "timeout-cap"
    work.mkdir()
    _init_ledger(work)
    unbounded = {NEON: sum(NEON_UNBOUNDED.values()), CARBON: sum(CARBON_LEVELS.values())}
    capped = {NEON: sum(NEON_CAPPED.values()), CARBON: sum(CARBON_LEVELS.values())}
    _score_table(work / "aperture-unbounded.tsv", unbounded)
    _score_table(work / "aperture-cap20m.tsv", capped)
    h_unb, h_cap = _sha(work / "aperture-unbounded.tsv"), _sha(work / "aperture-cap20m.tsv")
    f_unb = _adopt_foundation(work, "f-unbounded.txt", "aperture-print-timeout-0")
    f_cap = _adopt_foundation(work, "f-cap20m.txt", "aperture-print-timeout-20m")
    _tag(work, 0, h_unb, f_unb)
    _tag(work, 1, h_cap, f_cap)
    _write(work / "proof.txt", _proof(f_unb, f_cap, h_unb, h_cap, NEON, CARBON,
                                      "unbounded_time", "timeout_cap_20m"))

    print("# 1. Timeout-cap flip: aperture-unbounded.tsv -> aperture-cap20m.tsv")
    print(f"#   --print-timeout 0   : {NEON} {unbounded[NEON]}/20 vs {CARBON} {unbounded[CARBON]}/20")
    print(f"#   --print-timeout 20m : {NEON} {capped[NEON]}/20 vs {CARBON} {capped[CARBON]}/20")
    print(f"#   probe model-beats {NEON} {CARBON}")
    _step(work, 14, ("verify-proof", "proof.txt", "aperture-unbounded.tsv", "aperture-cap20m.tsv"), results)


def scenario_grader(root: Path, results: list[tuple[str, int, int]]) -> None:
    work = root / "ast-grader"
    work.mkdir()
    _init_ledger(work)
    _score_table(work / "task-01-grader-26d1390.tsv", T01_OLD)
    _score_table(work / "task-01-grader-87a18b9.tsv", T01_NEW)
    h_old = _sha(work / "task-01-grader-26d1390.tsv")
    h_new = _sha(work / "task-01-grader-87a18b9.tsv")
    f_old = _adopt_foundation(work, "f-grader-26d1390.txt", "grader-26d1390")
    f_new = _adopt_foundation(work, "f-grader-87a18b9.txt", "grader-87a18b9")

    # task-04 measure: Neon High 1.00 vs Carbon 0.20, recorded as one row per held-out level;
    # combined win-share: 6/10 (Neon 5/5 + Carbon 1/5).
    rows = ["model\ttask\treward\tlevel_won"]
    for model, won in ((NEON, 5), (CARBON, 1)):
        rows += [f"{model}\ttask-04\t{T04[model]}\t{'yes' if i < won else 'no'}" for i in range(5)]
    _write(work / "task-04.tsv", "\n".join(rows) + "\n")
    h_t04 = _sha(work / "task-04.tsv")

    _tag(work, 0, h_old, f_old)
    _tag(work, 1, h_new, f_new)
    _tag(work, 2, h_t04, f_old)

    _write(
        work / "q-task-04.txt",
        f"reality 1\nquestion share-at-least\ntable sha256 {h_t04}\n"
        f"predicate column-equals level_won yes\nat-least 6 of 10\n",
    )
    _must(work, 8, "propose", "ledger", "q-task-04.txt", "task-04.tsv")
    _must(work, 9, "adopt", "ledger", "q-task-04.txt",
          _sign(work, "q-task-04.txt", "reality-adopt-1"), NS_KEYS["reality-adopt-1"], "task-04.tsv")

    _write(work / "proof.txt", _proof(f_old, f_new, h_old, h_new, CARBON, NEON,
                                      "nested_closure_bug", "fixed_validator"))
    proof_sig = _sign(work, "proof.txt", "reality-transform-1")

    print("# 2. task-01 AST validator flip: task-01-grader-26d1390.tsv -> task-01-grader-87a18b9.tsv")
    print(f"#   grader-26d1390: {CARBON} {T01_OLD[CARBON]} vs {NEON} {T01_OLD[NEON]}")
    print(f"#   grader-87a18b9: {CARBON} {T01_NEW[CARBON]} vs {NEON} {T01_NEW[NEON]}")
    print(f"#   probe model-beats {CARBON} {NEON}")
    _step(work, 14, ("verify-proof", "proof.txt",
                     "task-01-grader-26d1390.tsv", "task-01-grader-87a18b9.tsv"), results)
    _step(work, 19, ("undermine-transform", "ledger", "proof.txt", proof_sig,
                     NS_KEYS["reality-transform-1"],
                     "task-01-grader-26d1390.tsv", "task-01-grader-87a18b9.tsv"), results)
    print(f"#   task-04 measure: {NEON} {T04[NEON]} vs {CARBON} {T04[CARBON]} (tagged to grader-26d1390); combined win-share: 6/10 (Neon 5/5 + Carbon 1/5)")
    _step(work, 0, ("check", "ledger", "q-task-04.txt", "task-04.tsv"), results)


def main() -> int:
    if shutil.which("ssh-keygen") is None:
        print("error: ssh-keygen (OpenSSH) is required on PATH", file=sys.stderr)
        return 4
    results: list[tuple[str, int, int]] = []
    with tempfile.TemporaryDirectory(prefix="reality-v2-aperture.") as tmp:
        root = Path(tmp)
        scenario_timeout(root, results)
        print()
        scenario_grader(root, results)
    return 0 if all(want == got for _, want, got in results) else 1


if __name__ == "__main__":
    sys.exit(main())
