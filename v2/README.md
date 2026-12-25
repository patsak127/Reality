Reality v2 is standalone (v1 files archived under tag `v1-archive`; the 8 data tables v2 uses live under `v2/tables/`). It sits in the lineage of Truth Maintenance Systems (TMS/ATMS) for explicit justification dependency tracking and assumption-scoped claim invalidation, paired with OpenSSH `sshsig` (`ssh-keygen -Y`) namespace-pinned signatures over raw SHA-256-addressed bytes.

All output lines are strictly closed through `state()` in `v2/reality_v2.py` (2,021 lines; zero prose parsed or echoed). Hardening enforces:
- Unified custody: `verify-proof` reports `FRAME-ARTIFACT` (exit 14) for frame-dependent probes; `undermine-transform` demotes that specific claim on `source-foundation` to `VALID-LOCAL-ONLY` (exit 19) and blocks cross-frame citation. Whole-foundation undermining remains reserved for empirically verified `share-agrees` contradictions via `undermine`. Unrelated empirical measurements on the same foundation stay `HOLDS`.
- Fail-closed replay: `ledger/log` is hash-chained (`prev_hash` / `entry_hash`). The local chain detects accidental corruption and naive deletion, insertion, reordering, or silent edits that do not recompute the hashes. Tail truncation, or a full unkeyed rehash by a writer of `ledger/log`, is not detected by that chain alone; stopping those writer attacks requires an external tip anchor. `undermine` (witness blobs), `transform-undermine`, and `shift-adoption` store backing bytes under `ledger/blobs/` and fail closed with `LEDGER-UNREADABLE` (exit 6: `hash-chain-broken`, `signature-unverified`, `blob-unreadable`, `replay-failed`, or `log-line-not-a-record`) on missing/corrupted blobs, forged signatures, unknown kinds, or replay errors.
- Per-key SSH namespace pinning: `ledger/adopters` must explicitly restrict every active key line with quoted `namespaces="..."` over the five declared namespaces (`adopters-unpinned`, exit 6). Unquoted `namespaces=` options and wildcard principals (`*`, `?`, `[`, or any non-literal identity) are rejected up front.
- Kernel graph checks: `check-probe` selects the engine that matches the probe type; sibling frames in one connected component cannot drift past epsilon; `transforms=` counts every verified shift/span/projection edge, including cycle-closing edges.
- Prefix-graph sequential shift replay, `_seed_pair()` metadata equality checks, F12 rule propagation in `_parse_float()`, per-frame `epsilon src [tgt]`, optional `alpha` (including `check-probe` query `alpha` for `dist-stat-beats` / `dist-paired-beats`), and finite/overflow guards across the domain engines.

Runs on one shared kernel (`v2/kernel.py`, 518 lines) with three morphisms (`InvertibleShift`, `LossyProjection`, `EquivalenceSpan`) across 5 domains (NASA/JPL orbits + Lorentz boost, Apple GSM-Symbolic + Nov 2026 SWE-bench, agent-vs-observer gauge shifts + partial observation, a closed math expression AST, and raw-sample probability distributions).

How to run it:

    python3 v2/demo_score_flip.py
    python3 v2/demo_aperture_claims.py
    python3 v2/run_v2_demo.py
    python3 -m unittest discover -s v2 -t v2

Minimal reproducible CLI score-flip transcript (`v2/demo_score_flip.py`):

```text
$ python3 v2/demo_score_flip.py
# llm-gsm8k-100.tsv -> llm-gsm-noop.tsv: Phi-3-mini-128k-instruct 85.0->18.0 vs Llama3-8b-instruct 74.0->18.6
$ reality_v2.py verify-proof proof.txt gsm-static.tsv gsm-noop.tsv
outcome=FRAME-ARTIFACT foundation=1c7dc232dc1bc19e765d79748634ecde64d95abc55df03c14507a4bca2b7e3c9 proof=6aa324f2435b3669b8f73f6a17740a5d115ec613b33c817d16a268850f4bb496
exit=14
$ reality_v2.py undermine-transform ledger proof.txt proof.txt.sig DEMO-TRANSFORM gsm-static.tsv gsm-noop.tsv
outcome=VALID-LOCAL-ONLY foundation=1c7dc232dc1bc19e765d79748634ecde64d95abc55df03c14507a4bca2b7e3c9 proof=6aa324f2435b3669b8f73f6a17740a5d115ec613b33c817d16a268850f4bb496 undermine-line=8
exit=19
$ reality_v2.py impact ledger 1c7dc232dc1bc19e765d79748634ecde64d95abc55df03c14507a4bca2b7e3c9
outcome=IMPACT foundation=1c7dc232dc1bc19e765d79748634ecde64d95abc55df03c14507a4bca2b7e3c9 undermined=no foundations=0 measures=1
outcome=DEPENDS measure=3a6a647699e976c26109d6118d3de8c97d5177a898e8fd5ac67edaebd02701bc
exit=13
$ reality_v2.py check ledger q-open.txt v2/tables/llm-gsm8k-100-open.tsv
outcome=HOLDS measure=3a6a647699e976c26109d6118d3de8c97d5177a898e8fd5ac67edaebd02701bc adoption-line=7 matching-1=8 rows-1=21
exit=0
```

Aperture Bench claims transcript (`v2/demo_aperture_claims.py`), encoding the held-out results from [aperture-bench](https://github.com/patsak127/aperture-bench) at commit `344a097`:

```text
$ python3 v2/demo_aperture_claims.py
# 1. Timeout-cap flip: aperture-unbounded.tsv -> aperture-cap20m.tsv
#   --print-timeout 0   : Neon-High 20/20 vs Carbon-High 13/20
#   --print-timeout 20m : Neon-High 10/20 vs Carbon-High 13/20
#   probe model-beats Neon-High Carbon-High
$ reality_v2.py verify-proof proof.txt aperture-unbounded.tsv aperture-cap20m.tsv
outcome=FRAME-ARTIFACT foundation=f1f208022e8c034d0f085a38d8a5cf227c96d708d633a6a81c9ffbac0d6ec825 proof=e7c9eade051f84b3731619b718f1693789e30026c60e21b24d5cd2c7e00f5fcf
exit=14

# 2. task-01 AST validator flip: task-01-grader-26d1390.tsv -> task-01-grader-87a18b9.tsv
#   grader-26d1390: Carbon-High 1.00 vs Neon-High 0.00
#   grader-87a18b9: Carbon-High 1.00 vs Neon-High 1.00
#   probe model-beats Carbon-High Neon-High
$ reality_v2.py verify-proof proof.txt task-01-grader-26d1390.tsv task-01-grader-87a18b9.tsv
outcome=FRAME-ARTIFACT foundation=a053c9680d837efe9d4ecd76bd2d22c17a0d72f7060202e88794e3b1d88e5d68 proof=9f32e7574a8d43053470a98cc92aa78166c3dd6faa504facfe6d3a34d7364651
exit=14
$ reality_v2.py undermine-transform ledger proof.txt proof.txt.sig AST-NESTED-CLOSURE-BUG task-01-grader-26d1390.tsv task-01-grader-87a18b9.tsv
outcome=VALID-LOCAL-ONLY foundation=a053c9680d837efe9d4ecd76bd2d22c17a0d72f7060202e88794e3b1d88e5d68 proof=9f32e7574a8d43053470a98cc92aa78166c3dd6faa504facfe6d3a34d7364651 undermine-line=8
exit=19
#   task-04 measure: Neon-High 1.00 vs Carbon-High 0.20 (tagged to grader-26d1390); combined win-share: 6/10 (Neon 5/5 + Carbon 1/5)
$ reality_v2.py check ledger q-task-04.txt task-04.tsv
outcome=HOLDS measure=e5ca01c8a5cdd95f17852ce0a350ca903a2755ccfd98aaa90b4b396231f634d4 adoption-line=7 matching-1=6 rows-1=10
exit=0
```

Real-data cases (UCI Iris linear residual-subspace SO(2) gauge + 2026 SWE-bench Verified 500-issue audit):

    python3 v2/cases/real-nn-gauge/run_case.py
    python3 v2/cases/swebench-2026-dist/run_case.py

See `v2/SPEC.md` for the wire formats, closed vocabulary, exit codes (0-19), and explicit trust boundaries (including unverified CLI `equivalence-span` / `dist-span` task equivalence and discard tokens, placeholder CLI unit strings, exact Student-t Welch tests, two-sample Wasserstein-1 model comparison, stutter-clock refusal, and the local hash-chained `ledger/log` plus the external tip-anchor requirement).
