Reality v2 is standalone (v1 files archived under tag `v1-archive`; the 8 data tables v2 uses live under `v2/tables/`).

All output lines are strictly closed through `state()` in `v2/reality_v2.py` (1,745 lines; zero prose parsed or echoed). Hardening enforces:
- Probe frame-dependence vs. foundation undermining: `verify-proof` reports `FRAME-ARTIFACT` (exit 14) for frame-dependent probes; `undermine-transform` refuses symmetric invertible shifts/spans (`symmetric-morphism`) and non-boolean probes (`non-boolean-probe`), allowing whole-foundation undermining only for byte-verified asymmetric `embedded-projection` (`microstate -> embedded`) with a boolean `True -> False` probe.
- Fail-closed replay: `undermine` (witness blobs), `transform-undermine`, and `shift-adoption` store backing bytes under `ledger/blobs/` and fail closed with `LEDGER-UNREADABLE` (exit 6: `blob-unreadable` or `replay-failed`) on missing/corrupted blobs or replay errors.
- Per-key SSH namespace pinning: `ledger/adopters` must explicitly restrict every active key line with `namespaces="..."` over the five declared namespaces (`adopters-unpinned`, exit 6).
- Prefix-graph sequential shift replay, `_seed_pair()` metadata equality checks, F12 rule propagation in `_parse_float()`, and finite/overflow guards across the domain engines.

Runs on one shared kernel (`v2/kernel.py`, 433 lines) with three morphisms (`InvertibleShift`, `LossyProjection`, `EquivalenceSpan`) across 5 domains (NASA/JPL orbits + Lorentz boost, Apple GSM-Symbolic + Nov 2026 SWE-bench, agent-vs-observer gauge shifts + partial observation, a closed math expression AST, and raw-sample probability distributions).

How to run it:

    python3 v2/run_v2_demo.py
    python3 -m unittest discover -s v2 -t v2

Real-data cases (UCI Iris neural-network gauge + 2026 SWE-bench Verified 500-issue audit):

    python3 v2/cases/real-nn-gauge/run_case.py
    python3 v2/cases/swebench-2026-dist/run_case.py

See `v2/SPEC.md` for the wire formats, closed vocabulary, exit codes (0-18), and explicit trust boundaries (including unverified CLI `equivalence-span` / `dist-span` task equivalence and discard tokens, placeholder CLI unit strings, normal approximation in Welch tests, and unchained `ledger/log`).
