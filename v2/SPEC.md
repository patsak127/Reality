Reality v2: Frame-Transform-Invariant Checker and Custody Ledger

Reality v2 (`v2/reality_v2.py`, 2,021 lines) is a standalone closed-vocabulary
checker (v1 files archived under tag `v1-archive`; the 8 data tables v2
uses live under `v2/tables/`). It keeps the v1 rule numbers F1 to F10 for
measures, foundations, tags, and witness undermines, and enforces Rules F11
(byte-verified transform proofs) and F12 (multi-hop shift graphs and multi-model
projection comparisons).

This document specifies the exact floor, morphisms, wire formats, exit codes,
closed conditions, refusal rules, and trust boundaries of Reality v2.


1. What v2 closes (and what it still refuses to claim)

- Every datum belongs to a typed Frame with explicit resolution tolerance
  `epsilon` (and significance level `alpha` for sample distributions).
- No passenger data: numeric TSV tables accept only declared numeric columns
  or strict integers. Undeclared fields, prose tags, booleans disguised as
  numbers, non-ASCII bytes, and non-finite floats are refused at entry.
- Unified custody for claims and foundations:
  A `FRAME_ARTIFACT` proves that the *probe* is frame-dependent. Claims/probes
  are first-class custody objects alongside foundations.
  - `verify-proof` reports `FRAME-ARTIFACT` (exit 14) for probe
    frame-dependence without altering custody state.
  - `undermine-transform` records a claim-level demotion after a live
    byte-verified `FRAME-ARTIFACT`: that specific probe on `source-foundation`
    becomes `VALID-LOCAL-ONLY` (exit 19). Cross-frame citation of the demoted
    claim is blocked (`check-probe` returns `VALID-LOCAL-ONLY`). Unrelated
    empirical measurements tagged on the same foundation stay `HOLDS`.
    The same demotion rule applies to every morphism, including invertible
    shifts, spans, and `embedded-projection`. Boolean probes still require
    `True` in source and `False` in target.
  - Whole-foundation undermining is reserved for empirically verified
    foundation-level contradictions (`undermine` with a `share-agrees` witness
    that `DOES-NOT-HOLD`). `impact` reports transitive undermining.
- Fail-closed blob replay and hash-chained log:
  Every `undermine` (v1 witness), `transform-undermine`, and `shift-adoption`
  entry pins its backing bytes under `ledger/blobs/<sha256>` and is replayed on
  every graph read (`check`, `impact`, `adopt-shift`, `check-probe`,
  `adopt-foundation`, `tag`, `undermine`, `undermine-transform`). Missing or
  SHA-256-mismatched blobs fail closed with `LEDGER-UNREADABLE condition=blob-unreadable`
  (exit 6); failed replay of any active signed entry fails closed with
  `LEDGER-UNREADABLE condition=replay-failed` (exit 6). `ledger/log` entries
  carry `prev_hash` / `entry_hash`. The local chain detects accidental
  corruption and naive deletion, insertion, reordering, or silent edits that
  leave those hashes unrecomputed; those cases fail closed with
  `condition=hash-chain-broken`. Forged signatures fail closed with
  `condition=signature-unverified`. Unknown record kinds fail closed with
  `condition=log-line-not-a-record`. Blob writes are atomic
  (temp file in the target directory + `os.replace`). Mutating commands
  (`propose`, `adopt`, `check`, `adopt-foundation`, `tag`, `undermine`,
  `undermine-transform`, `adopt-shift`) hold an exclusive `fcntl` lock
  across the entire read-replay-validate-write critical section.
- Explicit SSH namespace pinning:
  `ledger/adopters` must explicitly pin every active key line with a single
  quoted `namespaces="..."` option containing only non-empty unique entries from the
  five declared namespaces, and every principal must be a concrete literal
  identity (`[A-Za-z0-9._@-]+`). Bare unpinned keys, unquoted `namespaces=...`,
  wildcard principals (`*`, `?`, `[`, or any glob/pattern), unknown namespaces,
  and duplicate `namespaces=` options fail closed with
  `LEDGER-UNREADABLE condition=adopters-unpinned` (exit 6).
- Earned verdicts only: verdicts are engine-computed and deeply immutable.

What v2 still does not claim (explicit trust boundaries):

- The floor is the bytes presented. Hashing a file proves which bytes were
  checked, not how the sensor, benchmark, or simulator produced them.
- Invariance is always scoped to the transforms actually supplied
  (`INVARIANT-UNDER` N frames and M transforms), never absolute truth.
- Unverified equivalence claims in `eval_span` and `dist_span`: CLI
  `equivalence-span` and `dist-span` verify only SHA-256 byte identity, exact
  entity bijection, finite numeric parsing, and non-empty printable-ASCII
  `discards-source` / `discards-target` tokens. Those discard tokens are
  signer-supplied metadata, not parsed or proven, and the CLI carries no
  byte-level proof that the two tables measured equivalent tasks. Even in
  Python `domain_ai_eval.py`, `NoOpPerturbation` / `verify_task_equivalence`
  checks synthetic `ArithTask` instances, not the provenance of TSV scores.
- Unit headers on CLI TSVs: the CLI TSV wire formats do not carry unit headers;
  `reality_v2.py` populates placeholder unit strings (`("unit", "unit/t")`,
  `("t", "x")`, `"score"`, `("u",)`, `"u"`). Cross-table unit compatibility in
  CLI proofs rests on the caller/signer rather than TSV bytes.
- `embedded-projection` discard label: the `discards <TOKEN>` label is
  signer-supplied metadata; `EmbeddedProjectionOp` itself always projects
  `(t, env_vis, env_hid, r0, r1, action, reward) -> (t, env_vis, r0, r1, action, reward)`.
- Microstate hidden-state clocks: `AgentReading` rejects `env_hid` copied from
  the timestamp or a strictly monotone consecutive clock. `HasOpenFuture` on
  microstate refuses a trace with no recurrent state, and refuses to certify
  `HasOpenFuture == False` when an embedded branching witness is backed only by
  a non-recurrent hidden value (the guard is scoped to hidden-value
  recurrence, not full-microstate recurrence). A one-row stutter such as
  `env_hid = [0, 1, 2, ..., 10, 3]` or `[0, 1, 2, 3, 0]` therefore cannot
  manufacture determinism on an otherwise non-recurrent trace.
- Statistics: `prob_domain._welch_p_value` computes an exact two-sided
  Student-t p-value via the regularized incomplete beta (continued fraction /
  Lentz). Paired binary outcomes use exact McNemar (`dist-paired-beats`) in
  log-space, so discordant `n >= 1024` returns a finite p-value in `[0, 1]`.
  `DistEngine.compare_models_at` under `SamplingNoiseProjOp` uses Wasserstein-1
  with a deterministic two-sample permutation test: exact enumeration when
  `C(n_obs + n_cand, n_obs)` is tiny, otherwise a fixed-seed Monte Carlo
  permutation sample. Gaps within `epsilon` pass; otherwise the candidate is
  rejected only when the permutation p-value is `<= alpha`. Under-sampled true
  generators stay underdetermined, while a well-sampled bimodal mismatch fails.
  `_two_sided_z_crit` requires `alpha` in `[1e-15, 0.5)` to avoid IEEE-754
  float64 precision collapse against `1.0`.
  `PairedStatisticallyBeats` row-order alignment is caller-enforced and
  unchecked by W_1.
- Hash-chain writer attacks: the unkeyed local `ledger/log` chain does not
  stop an attacker with write access from truncating the tail or deleting a
  line and recomputing `prev_hash` / `entry_hash`. Preventing those attacks
  requires an external tip anchor, such as a signed or pinned tip hash kept
  outside the ledger directory.
- Multi-namespace keys: `adopters` forbids unpinned keys, wildcards, and
  unknown namespaces, but permits an operator to explicitly list multiple
  declared namespaces on one key (`namespaces="a,b"`). Physical key separation
  across roles remains an operator responsibility.
- Legacy v1 ASCII decoding: `form()` and `_lines()` retain
  `decode("ascii", "replace")` from v1; TSV parsers (`_tsv_rows`,
  `_parse_expr_tsv`) and `_adopters` use strict `decode("ascii")`.


2. The three morphisms (kernel.py)

All five tested domains share one GraphKernel (`v2/kernel.py`, 518 lines):

1. InvertibleShift (A <-> B)
   Bidirectional map with explicit forward and inverse ops. Before registration
   the kernel checks:
   - algebraic validity (e.g. `det(M) mod 2 == 1` for F_2 bit-gauge shifts; no
     dimension-dropping expression maps; `|beta_x| < 1` for Lorentz boosts),
   - bidirectional round-trip identity against `min(epsilon_A, epsilon_B)`
     using `not (err <= eps)` so NaN cannot fail open,
   - agreement with any existing target reading within target epsilon,
   - global connected-component BFS path consistency across all cycles N >= 3,
   - stored-reading consistency across every sibling pair in the component, so
     `F0 -> F1` at `+0.8 epsilon` and `F0 -> F2` at `-0.8 epsilon` is refused.

2. LossyProjection (M -> O)
   Deterministic map from a richer frame to a coarser observed frame. Must
   declare non-empty `discards` and cannot register as invertible. In
   `compare_models_at`:
   - 0 models within tolerance -> PROJECTION-FAILED
   - 1 model within tolerance  -> UNCONTESTED
   - 2 or more models tie      -> UNDERDETERMINED

3. EquivalenceSpan (A <- S -> B)
   Links two independently measured readings over an exact entity bijection with
   matching frame units and non-empty `discards` on both lenses (see trust
   boundary above regarding CLI metadata and task provenance).

`evaluate_probe` validates transported readings against registered readings and
counts every verified undirected edge, including cycle-closing edges.
`check-probe` selects the engine that matches the probe type, so an
`internal_policy` TSV adopted in both `agent_gauge` and `expr_shift` cannot
shadow a valid `ExprProbe`.


3. Closed ASCII wire formats (reality 2)

Every `reality 2` document is ASCII, LF-terminated (`\n` only), with fixed
line count and exact tokens (`TOKEN = [!-~]+`, no spaces inside tokens). Prose
is never parsed and input text is never echoed in output.

3.1 Transform Proof (Rule F11, 9 lines, optional trailing `alpha`)

    reality 2
    transform-proof
    source-foundation sha256 <64-hex>
    target-foundation sha256 <64-hex>
    source-table sha256 <64-hex>
    target-table sha256 <64-hex>
    epsilon <positive-finite-float> [<positive-finite-float>]
    shift <morphism-spec>
    probe <probe-spec>
    [alpha <float in (0, 0.5)>]

Constraints:
- `source-foundation != target-foundation` (else F11 `same-foundation`, line 4).
- `source-table != target-table` (else F11 `same-table`, line 6).
- Transform-proof `epsilon` must use one shared tolerance (`eps_src == eps_tgt`);
  mismatched proof-mode epsilons are refused (`bad-epsilon`, line 7). Distinct
  source/target tolerances remain valid on shift-edge adoption.
- In `undermine-transform`, `source-table` must be tagged on
  `source-foundation` and not transitively under `target-foundation`;
  `target-table` must be tagged on `target-foundation` and not transitively
  under `source-foundation`.
- Invariant probes are refused (`probe-is-invariant`). Uncontested probes are
  refused (`probe-uncontested`).
- Boolean orientation rule: for boolean probes, `value_in_frame` must be `True`
  (`claim-not-true-in-source`) and `value_after_transform` must be `False`
  (`direction-not-broken`).
- `verify-proof` accepts non-boolean probes as `FRAME-ARTIFACT` (exit 14).
- `undermine-transform` (and replay of `transform-undermine` ledger entries)
  demotes the named probe on `source-foundation` after the same empirical
  `FRAME-ARTIFACT` check used by `verify-proof`.

3.2 Shift Edge (Rule F12, 8 lines, optional trailing `alpha`)

    reality 2
    shift-edge
    source-foundation sha256 <64-hex>
    target-foundation sha256 <64-hex>
    source-table sha256 <64-hex>
    target-table sha256 <64-hex>
    epsilon <positive-finite-float> [<positive-finite-float>]
    shift <invertible-shift-spec>
    [alpha <float in (0, 0.5)>]

Adopted under SSH namespace `reality-shift-1` after replaying the ledger
sequentially against the prefix graph up to each log entry, verifying
round-trip, frame metadata equality (`_seed_pair`), reading consistency, and
N-cycle holonomy. Later `tag` entries do not retroactively drop earlier valid
shift edges.

3.3 Probe Query (Rule F12, 4 lines, optional trailing `alpha`)

    reality 2
    probe-query
    foundation sha256 <64-hex>
    probe <probe-spec>
    [alpha <float in (0, 0.5)>]

Permissionless. Replays the verified ledger fail-closed and evaluates `probe`
across every frame reachable from `foundation`. If the queried foundation is
in `graph.undermined`, `check-probe` returns `UNDERMINED` (exit 11). A
previously demoted claim returns `VALID-LOCAL-ONLY` (exit 19); demotion is
keyed by the canonical parsed probe, plus the effective `alpha` for
`dist-stat-beats` / `dist-paired-beats`. When the optional `alpha` line is
present, those probes use that query `alpha`. When it is omitted, they fall
back to the frame `alpha` recorded by the adopted shift.

3.4 Model Comparison (Rule F12, 6 to 33 lines)

    reality 2
    model-comparison
    observed-table sha256 <64-hex>
    epsilon <positive-finite-float>
    [alpha <float in (0, 0.5)>]
    projection <projection-spec> discards <TOKEN>
    candidate-table sha256 <64-hex>
    [candidate-table sha256 <64-hex> ...]

Permissionless. Duplicate candidate hashes or observed == candidate are refused
(`same-table`). Float parse errors in all F12 parsers emit `rule=F12`.


4. Closed morphism, projection, and probe grammars

Supported `<morphism-spec>` forms:
- Physics (kinematic TSV: `t body x y z vx vy vz`, strictly ascending t):
    origin-shift <BodyFwd> inverse origin-shift <BodyInv>
    galilean-boost <vx> <vy> <vz> inverse galilean-boost <ivx> <ivy> <ivz>
    composite-origin-galilean <BodyFwd> <vx> <vy> <vz> inverse <ivx> <ivy> <ivz> <BodyInv>
- Physics (spacetime TSV: `event t x y z`):
    lorentz-boost <beta_x> inverse lorentz-boost <ibeta_x>
- Agent internals (internal_policy TSV: `env_vis r0 r1 self_signal next_action`):
    bit-gauge <m00> <m01> <m10> <m11> <b0> <b1> inverse bit-gauge <im00> <im01> <im10> <im11> <ib0> <ib1>
- Agent partial observation (embedded TSV -> microstate TSV):
    embedded-projection discards <TOKEN>
- Empirical evaluation (eval TSV: `entity score`):
    equivalence-span discards-source <TOKEN> discards-target <TOKEN>
- General closed expression AST (arbitrary unique numeric columns):
    expr-map <c1>=<expr> [<c2>=<expr> ...] inverse <c1>=<expr> [<c2>=<expr> ...]
    where `<expr>` is space-free functional prefix notation:
    finite numbers, `[A-Za-z_][A-Za-z0-9_]*` channel names,
    unary `neg|abs|sqrt|sin|cos(a)`, binary `add|sub|mul|div|atan2(a,b)`,
    max depth 16, max nodes 128.
- Probabilistic distributions (raw sample TSV: `entity sample`, >= 2 samples/entity):
    dist-log inverse dist-exp
    dist-affine <scale> <offset> inverse <iscale> <ioffset>
    dist-span discards-source <TOKEN> discards-target <TOKEN>

Supported `<projection-spec>` forms (for `compare-models`):
- sky-angles <ObsBody> <Target1> [<Target2> ...] [venus-phase] discards <TOKEN>
- external-io discards <TOKEN>
- dist-mean discards <TOKEN>
- dist-noise discards <TOKEN>

Supported `<probe-spec>` forms:
- Physics: `has-retrograde <Body>`, `body-at-rest <Body>`,
  `pairwise-distance <A> <B>`, `triangle-angle <A> <V> <B>`,
  `spatial-distance <E1> <E2>`, `spacetime-interval <E1> <E2>`
- Agent: `has-open-future`, `dedicated-slot-tracks <0|1>`,
  `causal-internal-sensitivity`, `effective-internal-states`
- Eval: `model-clears-bar <Entity> <Bar>`, `model-beats <Winner> <Loser>`,
  `top-ranked <Entity>`
- Expr AST: `expr (series|mean|max|min) <expr>`,
  `expr (all_le|any_gt) <threshold> <expr>`
- Distributions: `dist-mean-beats <Winner> <Loser>`,
  `dist-median-beats <Winner> <Loser>`,
  `dist-tail-exceeds <Entity> <Quantile> <Bar>`,
  `dist-stat-beats <EntityA> <EntityB>`,
  `dist-paired-beats <EntityA> <EntityB>`


5. CLI commands, closed vocabulary, and exit codes

Commands:
  propose <ledger> <measure> <table1> [table2]
  adopt <ledger> <measure> <sig> <adopter> <table1> [table2]
  check <ledger> <measure> <table1> [table2]
  adopt-foundation <ledger> <foundation> <sig> <adopter>
  tag <ledger> <tag> <sig> <adopter>
  undermine <ledger> <undermine> <sig> <adopter> <witness> <t1> <t2>
  impact <ledger> <foundation-sha256>
  verify-proof <proof-file> <src-tsv> <tgt-tsv>
  undermine-transform <ledger> <proof-file> <sig> <adopter> <src-tsv> <tgt-tsv>
  adopt-shift <ledger> <shift-file> <sig> <adopter> <src-tsv> <tgt-tsv>
  check-probe <ledger> <probe-file>
  compare-models <spec-file> <obs-tsv> <cand1-tsv> [cand2-tsv ...]

Closed exit codes (`CODES` / `KINDS = tuple(CODES) + ("DEPENDS",)`):
   0  HOLDS
   1  DOES-NOT-HOLD
   2  NOT-CHECKED
   3  REFUSED
   4  NOT-RUN
   5  NOT-RECORDED
   6  LEDGER-UNREADABLE
   7  FAILED
   8  PROPOSED
   9  ADOPTED
  10  NOT-DELIVERED
  11  UNDERMINED
  12  HOLDS-UNDERMINED
  13  IMPACT
  14  FRAME-ARTIFACT
  15  UNCONTESTED
  16  INVARIANT-UNDER
  17  UNDERDETERMINED
  18  PROJECTION-FAILED
  19  VALID-LOCAL-ONLY

Conditions added in hardening:
- `blob-unreadable` (LEDGER-UNREADABLE): a blob referenced by an active signed
  `undermine`, `transform-undermine`, or `shift-adoption` entry is missing,
  unreadable, or fails SHA-256 verification.
- `replay-failed` (LEDGER-UNREADABLE): an active signed ledger entry fails
  parsing, structural/side checks, witness `DOES-NOT-HOLD` replay, transform
  proof replay, or shift-edge graph/metadata replay.
- `hash-chain-broken` (LEDGER-UNREADABLE): `ledger/log` fails `prev_hash` /
  `entry_hash` verification after accidental corruption or a naive edit that
  does not recompute the chain. Tail truncation of a still-valid prefix, and a
  writer who recomputes the unkeyed hashes, are outside this local check.
- `signature-unverified` (LEDGER-UNREADABLE): a signed ledger entry fails
  `ssh-keygen -Y verify`, including forged signatures and keys removed from
  `ledger/adopters`.
- `adopters-unpinned` (LEDGER-UNREADABLE): `ledger/adopters` contains an
  active key line without a single valid quoted `namespaces="..."` restriction
  over the five declared namespaces, or a principal that is not a concrete
  literal identity.

Dedicated OpenSSH signing namespaces:
- `reality-adopt-1`       (measure adoption)
- `reality-foundation-1`  (foundation adoption and table tags)
- `reality-undermine-1`   (witness undermine; witness blobs stored and replayed)
- `reality-transform-1`   (byte-verified claim demotion)
- `reality-shift-1`       (multi-hop shift-edge adoption)


6. Trusted surface and line counts

- `v2/reality_v2.py`: 2,021 lines
- `v2/kernel.py`: 518 lines
- `v2/frames.py`: 549 lines
- `v2/domain_agent_observer.py`: 531 lines
- `v2/domain_ai_eval.py`: 429 lines
- `v2/expr_domain.py`: 469 lines
- `v2/prob_domain.py`: 801 lines
- Runtime dependencies: Python 3.10+ standard library + OpenSSH `ssh-keygen`.
- `v2/reality_v2.py` replays blobs on every read; memoization is deferred so
  replay stays stateless and directly auditable.
- `v2/frames.py` keeps dedicated kinematic/spacetime op implementations
  alongside `v2/expr_domain.py`. `HasRetrograde` and `SkyAnglesOp` refuse
  `atan2(0, 0)`.
