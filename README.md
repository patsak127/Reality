# Reality

This is a deterministic, stdlib-only Python ledger and frame-invariance verifier backed by OpenSSH signatures.

It works on bytes instead of plain English. Foundations can't be discarded on opinion, with symmetric conflicts between frames on real data being flagged as `FRAME-ARTIFACT`, and knocking down a foundation requires a verified conflict (a witness mismatch or an asymmetric `embedded-projection`). Reality tracks everything built on any foundation it knocks down: old measurements aren't deleted, just marked `HOLDS-UNDERMINED`. `v2/reality_v2.py` doesn't output English; every answer and failure mode comes from a fixed output vocabulary, and it's silent by default.

The current implementation lives under [v2/](v2/), with the 8 data TSVs in `v2/tables/`. The previous v1 codebase is preserved in git history under tag `v1-archive`.

See [v2/README.md](v2/README.md) and [v2/SPEC.md](v2/SPEC.md) for the exact wire formats, closed output vocabulary (`state()`, `KINDS`, `RULES`, `CONDITIONS`, `SLOTS`), exit codes (`0`–`18`), and hardening guarantees.

## What is built

- `v2/reality_v2.py` — CLI and ledger implementation (Python 3.10+ standard library + OpenSSH `ssh-keygen`, zero third-party dependencies).
- `v2/kernel.py` — shared `GraphKernel`, `Verdict`, and `Refusal` primitives.
- Five domain modules: `v2/frames.py`, `v2/domain_agent_observer.py`, `v2/domain_ai_eval.py`, `v2/expr_domain.py`, and `v2/prob_domain.py`.
- Five isolated OpenSSH signing namespaces (`reality-adopt-1`, `reality-foundation-1`, `reality-undermine-1`, `reality-transform-1`, `reality-shift-1`), with mandatory `namespaces="..."` pinning in `ledger/adopters`.
- Fail-closed blob replay for `undermine`, `transform-undermine`, and `shift-adoption`.

## Semantics & Scope

- `verify-proof` and `check-probe` flag symmetric shifts and spans as `FRAME-ARTIFACT` (exit `14`).
- `undermine-transform` knocks down a foundation only for the asymmetric `embedded-projection` morphism with a boolean `True -> False` probe. Symmetric shifts/spans (such as Demo 2 / GSM8K) are refused with `symmetric-morphism`, and non-boolean probes (such as `dist-stat-beats`, which returns a 3-way string) are refused with `non-boolean-probe`.
- Custody operates on whole foundations (no per-claim undermine). On a v1 `share-agrees` mismatch, the `reality-undermine-1` key holder chooses which side's foundation is undermined.

## Trust Boundaries

1. `ledger/log` is append-only and unchained (no hash chain over log entries).
2. Equivalence provenance for `eval_span` and `dist_span` is not externally verified by the ledger.
3. CLI unit labels are placeholders rather than a full dimensional-analysis system.
4. `embedded-projection` discard labels are carried as metadata.
5. `prob_domain._welch_p_value` uses a Welch normal approximation rather than an exact Student-t CDF.
6. Multi-namespace entries in `ledger/adopters` are governed by the pinned `namespaces="..."` list.
7. Legacy `decode("ascii", "replace")` behavior is retained in `form()` and `_lines()`.

## Quickstart

```bash
python3 v2/run_v2_demo.py
python3 -m unittest discover -s v2 -t v2
python3 v2/cases/real-nn-gauge/run_case.py
python3 v2/cases/swebench-2026-dist/run_case.py
```

## License

Apache License 2.0 (`LICENSE`).
