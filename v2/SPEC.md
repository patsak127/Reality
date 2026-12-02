Reality v2: Frame-Transform-Invariant Checker and Custody Ledger

Reality v2 extends the v1 checker (reality.py, rules F1 to F10) with two closed
verification layers: Rule F11 (byte-verified transform proofs) and Rule F12 (multi-hop
shift graphs and multi-model projection comparisons). All v1 commands, wire formats,
custody signatures, ledger records, and exit codes remain unchanged and pass the full
63-test v1 suite unmodified.

This document specifies the exact floor, morphisms, wire formats, exit codes, refusal
rules, and limits of Reality v2.


1. What v2 closes (and what it still refuses to claim)

In v1, knocking down a foundation with `undermine` requires a live-recounted
disagreement (`share-agrees` returning DOES-NOT-HOLD), plus a signed statement from a
listed key naming which side falls. The v1 checker cannot decide which side falls: the
same witness lets a key holder knock down the Sun frame instead of the Earth frame.

Reality v2 closes that manual-signer seam wherever a verified mathematical morphism
connects the two frames:

- A frame is never an unstated vantage point. Every datum belongs to a typed Frame
  with explicit units and resolution tolerance epsilon (and significance level alpha
  for sample distributions).
- No passenger data. Numeric tables accept only declared numeric channels or strict
  integers. Undeclared fields, prose tags, booleans disguised as numbers, and
  non-finite floats are refused at entry.
- No trusted bridge key. `undermine-transform` replays the transform and probe directly
  from the presented SHA-256-pinned bytes and pins those bytes under `ledger/blobs/` so
  every subsequent `check` and `impact` replays the proof from scratch. Even a stolen
  adopter SSH key combined with direct ledger log injection cannot forge an undermine
  of an invariant or flip the direction of a boolean claim.
- Earned verdicts only. Verdicts are computed by the engine from raw bytes and are
  deeply immutable. No user or AI system can write an `INVARIANT-UNDER` tag.

What v2 still does not claim:

- The floor is still the bytes presented. Hashing a file proves which bytes were
  checked, not how the sensor or benchmark produced them.
- Invariance is always scoped to the transforms actually supplied (`INVARIANT-UNDER`
  N frames and M transforms), never absolute truth.
- Concepts that have not been formalized into a closed frame, morphism, and probe
  cannot enter the checker.


2. The three morphisms (kernel.py)

Leaving coordinate physics exposed that one morphism is not enough. All five tested
domains reduce to three verified morphisms inside one shared GraphKernel (kernel.py):

1. InvertibleShift (A <-> B)
   A deterministic bidirectional map with explicit forward and inverse ops. Before
   registration, the engine checks:
   - algebraic validity (e.g., det(M) mod 2 == 1 for F_2 bit-gauge shifts; no
     dimension-dropping expression maps; |beta_x| < 1 for Lorentz boosts),
   - bidirectional round-trip identity against strict min(epsilon_A, epsilon_B):
     T^-1(T(x)) == x and T(T^-1(y)) == y,
   - agreement with any existing target reading within target epsilon,
   - global connected-component BFS path consistency across all cycles of length N >= 3.

2. LossyProjection (M -> O)
   A deterministic map from a richer frame to a coarser observed frame. Must explicitly
   declare what it discards (`discards` non-empty) and cannot register as invertible.
   When comparing candidate models at an observed frame:
   - 0 models within tolerance -> PROJECTION-FAILED
   - 1 model within tolerance  -> UNCONTESTED
   - 2 or more models tie      -> UNDERDETERMINED (refuses Occam's razor smuggling;
                                  certainty requires a richer frame or larger sample n)

3. EquivalenceSpan (A <- S -> B)
   Required in empirical domains (such as AI benchmark perturbations or test-suite
   audits) where neither reading can be computed mathematically from the other, because
   both are independent lossy measurements of the same entities across an equivalence
   relation. Requires exact entity bijection, matching metric units, explicit `discards`
   on both lenses, and (where formalized) an executable answer-invariance witness.


3. Closed ASCII wire formats (reality 2)

Every `reality 2` document is pure ASCII, LF-terminated (`\n` only), with fixed line
count and exact tokens (`TOKEN = [!-~]+`, no spaces inside tokens). Prose is never
parsed and input text is never echoed in output.

3.1 Transform Proof (Rule F11, exactly 9 lines)

    reality 2
    transform-proof
    source-foundation sha256 <64-hex>
    target-foundation sha256 <64-hex>
    source-table sha256 <64-hex>
    target-table sha256 <64-hex>
    epsilon <positive-finite-float>
    shift <morphism-spec>
    probe <probe-spec>

Constraints:
- source-foundation != target-foundation (else F11 same-foundation, line 4).
- source-table != target-table (else F11 same-table, line 6).
- In `undermine-transform`, source-table must be tagged on source-foundation and not
  transitively under target-foundation; target-table must be tagged on
  target-foundation and not transitively under source-foundation.
- Anti-flip rule: for boolean claim probes, source-foundation falls only if the probe
  evaluates to True in source and False in target. Flipping source and target to attack
  the frame where the claim was False is refused (`claim-not-true-in-source`).
- Invariant probes are refused (`probe-is-invariant`).

3.2 Shift Edge (Rule F12, exactly 8 lines)

    reality 2
    shift-edge
    source-foundation sha256 <64-hex>
    target-foundation sha256 <64-hex>
    source-table sha256 <64-hex>
    target-table sha256 <64-hex>
    epsilon <positive-finite-float>
    shift <invertible-shift-spec>

Adopted under SSH namespace `reality-shift-1` after rebuilding the entire existing
ledger shift graph from `ledger/log` and `ledger/blobs/` and verifying round-trip,
reading consistency, and N-cycle holonomy against all existing edges.

3.3 Probe Query (Rule F12, exactly 4 lines)

    reality 2
    probe-query
    foundation sha256 <64-hex>
    probe <probe-spec>

Permissionless (no SSH key required). Rebuilds the verified shift graph live from
`ledger/log` and `ledger/blobs/` (isolating any corrupted blob) and evaluates `probe`
across every frame reachable from `foundation`.

3.4 Model Comparison (Rule F12, 6 to 32 lines)

    reality 2
    model-comparison
    observed-table sha256 <64-hex>
    epsilon <positive-finite-float>
    projection <projection-spec> discards <TOKEN>
    candidate-table sha256 <64-hex>
    [candidate-table sha256 <64-hex> ...]

Permissionless. Duplicate candidate hashes or observed == candidate are refused
(`same-table`).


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
  `dist-stat-beats <EntityA> <EntityB>`


5. CLI commands and closed exit codes

All v1 commands work identically:
  propose <ledger> <measure> <table1> [table2]
  adopt <ledger> <measure> <sig> <adopter> <table1> [table2]
  check <ledger> <measure> <table1> [table2]
  adopt-foundation <ledger> <foundation> <sig> <adopter>
  tag <ledger> <tag> <sig> <adopter>
  undermine <ledger> <undermine> <sig> <adopter> <witness> <t1> <t2>
  impact <ledger> <foundation-sha256>

New v2 commands:
  verify-proof <proof-file> <src-tsv> <tgt-tsv>
  undermine-transform <ledger> <proof-file> <sig> <adopter> <src-tsv> <tgt-tsv>
  adopt-shift <ledger> <shift-file> <sig> <adopter> <src-tsv> <tgt-tsv>
  check-probe <ledger> <probe-file>
  compare-models <spec-file> <obs-tsv> <cand1-tsv> [cand2-tsv ...]

Closed exit codes:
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

Dedicated OpenSSH signing namespaces:
- reality-adopt-1       (v1 measure adoption)
- reality-foundation-1  (v1 foundation adoption and table tags)
- reality-undermine-1   (v1 witness undermine)
- reality-transform-1   (v2 byte-verified transform undermine)
- reality-shift-1       (v2 multi-hop shift-edge adoption)


6. Known limits and next engineering steps

- `reality_v2.py` replays blobs on every `check`, `impact`, `adopt-shift`, and
  `check-probe`. For very large ledgers this is O(edges * rows) per invocation;
  content-addressed memoization is left for a later step so replay stays stateless
  and directly auditable.
- `frames.py` still keeps dedicated kinematic/spacetime op implementations alongside
  the general `expr_domain.py` AST. Collapsing kinematic ops onto the expression AST
  would shrink the physics module further once time-indexed series expressions are added.
- `dist-noise` uses two-sided normal/Welch bounds at default alpha=0.05 in the CLI;
  non-parametric exact permutation tests and custom CLI alpha lines are natural next
  extensions.
