# Reality v2 (Local `v2-only` Branch)

This local `v2-only` branch contains only **Reality v2** under [v2/](v2/). All v1 files (`reality.py`, `test_reality.py`, `run_demo.py`, `SPEC.md`, etc.) have been removed from this branch; the 8 data TSVs used by v2 live in `v2/tables/`.

See [v2/README.md](v2/README.md) and [v2/SPEC.md](v2/SPEC.md) for the exact wire formats, closed output vocabulary (`state()`, `KINDS`, `RULES`, `CONDITIONS`, `SLOTS`), exit codes (`0`–`18`), hardening guarantees, and trust boundaries.

## What is built

- `v2/reality_v2.py`: 1,745 lines, Python 3.10+ standard library only + OpenSSH `ssh-keygen`.
- `v2/kernel.py`: 433 lines (shared `GraphKernel`, `Verdict`, `Refusal`).
- Five domain modules: `v2/frames.py` (541), `v2/domain_agent_observer.py` (474), `v2/domain_ai_eval.py` (420), `v2/expr_domain.py` (469), `v2/prob_domain.py` (600).
- Five isolated OpenSSH namespaces (`reality-adopt-1`, `reality-foundation-1`, `reality-undermine-1`, `reality-transform-1`, `reality-shift-1`), with mandatory `namespaces="..."` pinning in `ledger/adopters`.
- Fail-closed blob replay for `undermine`, `transform-undermine`, and `shift-adoption`.
- Symmetric shifts/spans report `FRAME-ARTIFACT` via `verify-proof`/`check-probe` and are refused for whole-foundation `undermine-transform`.

## Quickstart

```bash
python3 v2/run_v2_demo.py
python3 -m unittest discover -s v2 -t v2
python3 v2/cases/real-nn-gauge/run_case.py
python3 v2/cases/swebench-2026-dist/run_case.py
```

## License

Apache License 2.0 (`LICENSE`).
