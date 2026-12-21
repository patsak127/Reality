# Reality

This is a deterministic, stdlib-only Python ledger and frame-invariance verifier backed by OpenSSH signatures.

It works on bytes instead of plain English. Foundations can't be discarded on opinion. Symmetric conflicts between frames on real data are flagged as `FRAME-ARTIFACT`. An empirically verified `FRAME-ARTIFACT` demotes that specific claim to `VALID-LOCAL-ONLY` (exit `19`) and blocks cross-frame citation, without knocking down the whole foundation or tainting unrelated empirical measurements tagged on the same foundation. Whole-foundation undermining is reserved for empirically verified foundation-level contradictions (`undermine` with a `share-agrees` witness that `DOES-NOT-HOLD`). Reality tracks everything built on any foundation it knocks down: old measurements aren't deleted, just marked `HOLDS-UNDERMINED`. `v2/reality_v2.py` doesn't output English; every answer and failure mode comes from a fixed output vocabulary, and it's silent by default.

The current implementation lives under [v2/](v2/), with the 8 data TSVs in `v2/tables/`. The previous v1 codebase is preserved in git history under tag `v1-archive`.

See [v2/README.md](v2/README.md) and [v2/SPEC.md](v2/SPEC.md) for the exact wire formats, closed output vocabulary (`state()`, `KINDS`, `RULES`, `CONDITIONS`, `SLOTS`), exit codes (`0`–`19`), and hardening guarantees.

## What is built

- `v2/reality_v2.py` — CLI and ledger implementation (Python 3.10+ standard library + OpenSSH `ssh-keygen`, zero third-party dependencies).
- `v2/kernel.py` — shared `GraphKernel`, `Verdict`, and `Refusal` primitives.
- Five domain modules: `v2/frames.py`, `v2/domain_agent_observer.py`, `v2/domain_ai_eval.py`, `v2/expr_domain.py`, and `v2/prob_domain.py`.
- Five isolated OpenSSH signing namespaces (`reality-adopt-1`, `reality-foundation-1`, `reality-undermine-1`, `reality-transform-1`, `reality-shift-1`), with mandatory `namespaces="..."` pinning in `ledger/adopters`.
- Hash-chained `ledger/log` (`prev_hash` / `entry_hash`) that detects accidental corruption and naive unrehashed edits, plus fail-closed blob replay for `undermine`, `transform-undermine`, and `shift-adoption`. Tail truncation or a writer rehash requires an external tip anchor.

## Semantics & Scope

- `verify-proof` and `check-probe` flag frame-dependent probes as `FRAME-ARTIFACT` (exit `14`).
- `undermine-transform` records a claim-level demotion: after a live byte-verified `FRAME-ARTIFACT`, that probe on `source-foundation` becomes `VALID-LOCAL-ONLY` (exit `19`). The same rule applies to every morphism, including invertible shifts, spans, and `embedded-projection`.
- Whole-foundation custody still operates through v1 `undermine`. On a `share-agrees` mismatch, the `reality-undermine-1` key holder chooses which side's foundation is undermined. `impact` reports transitive undermining.

## Trust Boundaries

1. The local `ledger/log` hash chain detects accidental corruption and naive deletion, insertion, reordering, or silent edits that leave `prev_hash` / `entry_hash` unrecomputed (`LEDGER-UNREADABLE condition=hash-chain-broken`). An attacker who can write `ledger/log` can truncate the tail, or delete a line and recompute the unkeyed chain, without triggering that check. Preventing those writer attacks requires an external tip anchor, such as a signed or pinned tip hash kept outside the ledger directory.
2. Forged signatures and unknown record kinds fail closed (`signature-unverified` / `log-line-not-a-record`).
3. Equivalence provenance for `eval_span` and `dist_span` is not externally verified by the ledger.
4. CLI unit labels are placeholders rather than a full dimensional-analysis system.
5. `embedded-projection` discard labels are carried as metadata.
6. `prob_domain._welch_p_value` uses an exact stdlib Student-t two-tailed p-value (regularized incomplete beta). `check-probe` applies a query `alpha` to `dist-stat-beats` and `dist-paired-beats`, and falls back to the frame `alpha` when the query omits it.
7. Multi-namespace entries in `ledger/adopters` are governed by the pinned `namespaces="..."` list. Unquoted `namespaces=` options and wildcard principals such as `*` fail closed (`adopters-unpinned`).
8. Legacy `decode("ascii", "replace")` behavior is retained in `form()` and `_lines()`.
9. Microstate `HasOpenFuture == False` is refused when a one-row hidden-clock stutter leaves the embedded branching witnesses without recurrent hidden-state values.

## Quickstart

```bash
python3 v2/run_v2_demo.py
python3 -m unittest discover -s v2 -t v2
python3 v2/cases/real-nn-gauge/run_case.py
python3 v2/cases/swebench-2026-dist/run_case.py
```

## License

Apache License 2.0 (`LICENSE`).
