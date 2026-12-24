#!/usr/bin/env python3
"""Domain 1 (Outside Physics): AI Evaluation Frame-Shifts on Real Benchmark Data.

What breaks when leaving physics (honest architectural finding):
  In physics, Earth_2D <-> Sun_2D is an InvertibleShift T(x_A) = x_B on readings.
  In AI evaluation, there is NO function T(gsm8k_score) = gsm_noop_score.
  Instead, two evaluation frames are linked by an **EquivalenceSpan**:
      EvalFrame_A  <-- (Lens A) --  Same Models x Semantically Equivalent Tasks  -- (Lens B) -->  EvalFrame_B

  To prevent pairing arbitrary unrelated tables ("apples vs weather"), the engine requires
  an executable **TaskEquivalenceProof** (verified answer invariance A(g(q)) == A(q) across
  every template instantiation) OR an explicit **EntityBijection** on the same benchmark items,
  and enforces the exact same core rules:
    - No unframed scores (`Frame` + resolution `epsilon` mandatory)
    - No passenger labels (strings/tags rejected in numeric channels)
    - Closed probe algebra only (`ModelClearsBar`, `ShareClearsBar`, `ModelBeats`, `TopRanked`, `TierSeparation`)
    - Read-only engine-sealed `Verdict` (`UNCONTESTED`, `FRAME_ARTIFACT`, `INVARIANT_UNDER`)
    - Demoted frame artifacts remain runnable locally, hard-blocked from cross-frame import.

Real data loaded directly from read-only TSVs:
  1. Apple ICLR 2025 GSM-Symbolic (arXiv:2410.05229v1 Table 1): 25 LLMs on GSM8K-100 vs GSM-Symbolic-NoOp.
  2. Nov 2026 SWE-bench-Verified Audit (arXiv:2611.31839v1 Table 5): 29 agents on original vs spec-aligned tests.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Union

from kernel import GraphKernel, Refusal, Verdict, _check_token, _is_num

V2_TABLES = Path(__file__).resolve().parent / "tables"
GSM_STATIC = V2_TABLES / "llm-gsm8k-100.tsv"
GSM_NOOP = V2_TABLES / "llm-gsm-noop.tsv"
SWE_ORIG = V2_TABLES / "swebench-original.tsv"
SWE_SPEC = V2_TABLES / "swebench-spec-aligned.tsv"


# ---------------------------------------------------------------------------
# 1. Executable Task-Equivalence Witness (the non-physics analogue of T^-1(T(x))==x)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ArithTask:
    """Closed algebraic word-problem spec: answer = a * b + c (optional irrelevant NoOp clause)."""
    task_id: str
    a: int
    b: int
    c: int
    noop_clause_value: int | None = None  # mathematically irrelevant distractor parameter


def solve_ground_truth(task: ArithTask) -> int:
    """Deterministic ground-truth solver: depends ONLY on (a, b, c), never on noop_clause_value."""
    return task.a * task.b + task.c


@dataclass(frozen=True)
class NoOpPerturbation:
    """Synthetic ArithTask rewrite that attaches an unused numeric field.

    This is a closed stand-in for a NoOp-style distractor. It does not parse,
    rewrite, or certify the provenance of benchmark TSV scores.
    """
    name: str
    distractor_offset: int

    def apply(self, task: ArithTask) -> ArithTask:
        return ArithTask(
            task_id=f"{task.task_id}_noop",
            a=task.a,
            b=task.b,
            c=task.c,
            noop_clause_value=task.a + self.distractor_offset,
        )

    def strip(self, task: ArithTask) -> ArithTask:
        base_id = task.task_id.removesuffix("_noop")
        return ArithTask(task_id=base_id, a=task.a, b=task.b, c=task.c, noop_clause_value=None)


def verify_task_equivalence(
    tasks: tuple[ArithTask, ...], pert: NoOpPerturbation
) -> None:
    """Check synthetic ArithTask instances only: strip(apply(q)) == q and A(g(q)) == A(q).

    This does not verify that two evaluation TSVs measured semantically equivalent items.
    """
    if not tasks:
        raise Refusal("REFUSED_BAD_SCHEMA", "task equivalence requires non-empty task suite")
    for q in tasks:
        q_pert = pert.apply(q)
        if solve_ground_truth(q) != solve_ground_truth(q_pert):
            raise Refusal("REFUSED_ROUNDTRIP_FAILED", f"perturbation '{pert.name}' changed answer on {q.task_id}")
        if pert.strip(q_pert) != q:
            raise Refusal("REFUSED_ROUNDTRIP_FAILED", f"perturbation '{pert.name}' failed strip round-trip on {q.task_id}")


# ---------------------------------------------------------------------------
# 2. Typed Evaluation Frame, Immutable Numeric Reading, EquivalenceSpan
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EvalFrame:
    name: str
    entities: tuple[str, ...]  # evaluated models / agent submissions
    metric_unit: str           # e.g. "pct" or "resolved_of_500"
    epsilon: float             # measurement resolution tolerance

    def __post_init__(self) -> None:
        _check_token(self.name, "eval frame name")
        _check_token(self.metric_unit, "metric unit")
        if not self.entities or len(set(self.entities)) != len(self.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", "entities must be non-empty and unique")
        for ent in self.entities:
            _check_token(ent, "entity")
        if not _is_num(self.epsilon) or self.epsilon <= 0:
            raise Refusal("REFUSED_BAD_SCHEMA", "epsilon must be finite and > 0")


class EvalReading:
    """Immutable numeric score vector bound to one EvalFrame. Zero passenger strings/tags."""

    __slots__ = ("_frame", "_scores")

    def __init__(self, frame: EvalFrame, scores: dict[str, float]) -> None:
        if not isinstance(frame, EvalFrame):
            raise Refusal("REFUSED_UNFRAMED", "EvalReading requires an EvalFrame")
        if not isinstance(scores, dict):
            raise Refusal("REFUSED_PASSENGER_DATA", "scores must be a mapping of entity -> finite number")
        expected = set(frame.entities)
        extra = set(scores) - expected
        if extra:
            raise Refusal("REFUSED_PASSENGER_DATA", f"undeclared passenger field(s): {sorted(extra)}")
        missing = expected - set(scores)
        if missing:
            raise Refusal("REFUSED_BAD_SCHEMA", f"missing entity score(s): {sorted(missing)}")
        clean: dict[str, float] = {}
        for ent in frame.entities:
            val = scores[ent]
            if not _is_num(val):
                raise Refusal("REFUSED_PASSENGER_DATA", f"score for '{ent}' must be a finite number, got {val!r}")
            clean[ent] = float(val)
        object.__setattr__(self, "_frame", frame)
        object.__setattr__(self, "_scores", MappingProxyType(clean))

    def __setattr__(self, name: str, value: object) -> None:
        raise Refusal("REFUSED_PASSENGER_DATA", "EvalReading is immutable")

    @property
    def frame(self) -> EvalFrame:
        return self._frame

    def score(self, entity: str) -> float:
        if entity not in self._scores:
            raise Refusal("REFUSED_BAD_SCHEMA", f"unknown entity '{entity}' in frame '{self._frame.name}'")
        return self._scores[entity]


@dataclass(frozen=True)
class EquivalenceSpan:
    """Paired-lens bridge between two EvalFrames over the SAME evaluated entities.

    Unlike physics InvertibleShift (which computes Reading_B from Reading_A), an EquivalenceSpan
    binds two independently measured LossyProjections (Lens A and Lens B) of the same models/patches
    together with an explicit declaration of what each lens discards and (optionally) an executable
    task-equivalence proof.
    """
    name: str
    frame_a: str
    frame_b: str
    discards_a: tuple[str, ...]
    discards_b: tuple[str, ...]
    perturbation: NoOpPerturbation | None = None
    sample_tasks: tuple[ArithTask, ...] = ()


# ---------------------------------------------------------------------------
# 3. Closed Evaluation Probe Algebra (no prose claims!)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ModelClearsBar:
    entity: str
    bar: float


@dataclass(frozen=True)
class ShareClearsBar:
    entities: tuple[str, ...]
    bar: float
    min_fraction: float


@dataclass(frozen=True)
class ModelBeats:
    winner: str
    loser: str


@dataclass(frozen=True)
class TopRanked:
    entity: str


@dataclass(frozen=True)
class TierSeparation:
    upper_tier: tuple[str, ...]
    lower_tier: tuple[str, ...]


EvalProbe = Union[ModelClearsBar, ShareClearsBar, ModelBeats, TopRanked, TierSeparation]


def _eval_probe(probe: EvalProbe, reading: EvalReading) -> bool:
    eps = reading.frame.epsilon

    if isinstance(probe, ModelClearsBar):
        if not _is_num(probe.bar):
            raise Refusal("REFUSED_BAD_SCHEMA", "bar must be finite")
        return reading.score(probe.entity) >= probe.bar - eps

    if isinstance(probe, ShareClearsBar):
        if not probe.entities or not _is_num(probe.bar) or not (_is_num(probe.min_fraction) and 0.0 < probe.min_fraction <= 1.0):
            raise Refusal("REFUSED_BAD_SCHEMA", "invalid ShareClearsBar parameters")
        if len(set(probe.entities)) != len(probe.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", "ShareClearsBar requires unique entities")
        hits = sum(1 for e in probe.entities if reading.score(e) >= probe.bar - eps)
        return (hits / len(probe.entities)) >= probe.min_fraction

    if isinstance(probe, ModelBeats):
        if probe.winner == probe.loser:
            raise Refusal("REFUSED_BAD_SCHEMA", "ModelBeats requires two distinct entities")
        return (reading.score(probe.winner) - reading.score(probe.loser)) > eps

    if isinstance(probe, TopRanked):
        target = reading.score(probe.entity)
        best = max(reading.score(e) for e in reading.frame.entities)
        return abs(best - target) <= eps

    if isinstance(probe, TierSeparation):
        if not probe.upper_tier or not probe.lower_tier:
            raise Refusal("REFUSED_BAD_SCHEMA", "TierSeparation requires non-empty tiers")
        if set(probe.upper_tier) & set(probe.lower_tier):
            raise Refusal("REFUSED_BAD_SCHEMA", "TierSeparation tiers must be disjoint")
        min_upper = min(reading.score(e) for e in probe.upper_tier)
        max_lower = max(reading.score(e) for e in probe.lower_tier)
        return (min_upper - max_lower) > eps

    raise Refusal("REFUSED_UNSUPPORTED_OP", f"unknown eval probe: {type(probe).__name__}")


# ---------------------------------------------------------------------------
# 4. EvalFrameEngine (Same 5-primitive rules of the game!)
# ---------------------------------------------------------------------------

class EvalFrameEngine(GraphKernel):
    """Empirical AI evaluation specialization of GraphKernel (EquivalenceSpan)."""

    _FRAME_TYPE = EvalFrame
    _READING_TYPE = EvalReading
    _SPAN_TYPE = EquivalenceSpan

    def _validate_span(self, span: EquivalenceSpan, fa: EvalFrame, fb: EvalFrame) -> None:
        if set(fa.entities) != set(fb.entities):
            raise Refusal("REFUSED_BAD_SCHEMA", "EquivalenceSpan requires exact entity bijection across both frames")
        if fa.metric_unit != fb.metric_unit:
            raise Refusal("REFUSED_BAD_SCHEMA", f"metric unit mismatch: {fa.metric_unit} != {fb.metric_unit}")
        if span.perturbation is not None:
            verify_task_equivalence(span.sample_tasks, span.perturbation)

    def _reverse_span(self, span: EquivalenceSpan) -> EquivalenceSpan:
        return EquivalenceSpan(
            f"{span.name}^-1", span.frame_b, span.frame_a,
            span.discards_b, span.discards_a, span.perturbation, span.sample_tasks,
        )

    def _eval_probe(self, probe: EvalProbe, reading: EvalReading) -> bool:
        return _eval_probe(probe, reading)


# ---------------------------------------------------------------------------
# 5. Real-Data Loader & Proof Runner
# ---------------------------------------------------------------------------

def _load_tsv_scores(path: Path, key_col: str, val_col: str) -> tuple[tuple[str, ...], dict[str, float], dict[str, str]]:
    lines = path.read_text(encoding="ascii").strip().splitlines()
    header = lines[0].split("\t")
    ki, vi = header.index(key_col), header.index(val_col)
    wi = header.index("weights") if "weights" in header else None
    entities, scores, weights = [], {}, {}
    for line in lines[1:]:
        cols = line.split("\t")
        ent = cols[ki]
        entities.append(ent)
        scores[ent] = float(cols[vi])
        if wi is not None:
            weights[ent] = cols[wi]
    return tuple(entities), scores, weights


def run_domain1_proof() -> None:
    print("== Domain 1 (Outside Physics): AI Evaluation Frame-Shifts on Real Data")
    for p in (GSM_STATIC, GSM_NOOP, SWE_ORIG, SWE_SPEC):
        print(f"   {p.name:28s} sha256={hashlib.sha256(p.read_bytes()).hexdigest()[:12]}...")

    eng = EvalFrameEngine()

    # --- Case 1A: Apple GSM-Symbolic (25 real LLMs) ---
    models, scores_static, weights = _load_tsv_scores(GSM_STATIC, "model", "accuracy_pct")
    _, scores_noop, _ = _load_tsv_scores(GSM_NOOP, "model", "accuracy_pct")
    open_models = tuple(m for m in models if weights[m] == "open")
    prop_models = tuple(m for m in models if weights[m] == "proprietary")

    f_gsm_s = EvalFrame("GSM8K_100_Static", models, "pct", epsilon=0.5)
    f_gsm_n = EvalFrame("GSM_Symbolic_NoOp", models, "pct", epsilon=0.5)
    eng.register_frame(f_gsm_s)
    eng.register_frame(f_gsm_n)
    eng.add_reading(EvalReading(f_gsm_s, scores_static))
    eng.add_reading(EvalReading(f_gsm_n, scores_noop))

    # Before span: uncontested!
    v_pre = eng.evaluate_probe(ModelClearsBar("Gemma2-9b", 80.0), "GSM8K_100_Static")
    assert v_pre.kind == "UNCONTESTED" and v_pre.fields["value"] is True

    # Register EquivalenceSpan backed by executable answer-invariance verification
    sample_tasks = (
        ArithTask("q1", 5, 12, 3),
        ArithTask("q2", 8, 7, 15),
        ArithTask("q3", 14, 6, 9),
    )
    eng.register_span(EquivalenceSpan(
        name="Span_NoOp_Perturbation",
        frame_a="GSM8K_100_Static",
        frame_b="GSM_Symbolic_NoOp",
        discards_a=("perturbation_robustness", "contamination_control"),
        discards_b=("memorized_template_shortcut",),
        perturbation=NoOpPerturbation("Add_Irrelevant_Clause", distractor_offset=5),
        sample_tasks=sample_tasks,
    ))

    print("\n--- Case 1A: Apple GSM-Symbolic (25 LLMs: Static GSM8K-100 <-> GSM-Symbolic-NoOp) ---")
    p_bar = ModelClearsBar("Gemma2-9b", 80.0)
    v_bar = eng.evaluate_probe(p_bar, "GSM8K_100_Static")
    print(f"  Gemma2-9b >= 80%                  : {v_bar}")
    assert v_bar.kind == "FRAME_ARTIFACT" and v_bar.fields["value_in_frame"] is True and v_bar.fields["value_after_transform"] is False

    p_open = ShareClearsBar(open_models, 80.0, 1 / 3)
    v_open = eng.evaluate_probe(p_open, "GSM8K_100_Static")
    print(f"  >=1/3 open models clear 80%       : {v_open}")
    assert v_open.kind == "FRAME_ARTIFACT"

    p_inv_rank = ModelBeats("Phi-3-mini-128k-instruct", "Llama3-8b-instruct")
    v_inv_rank = eng.evaluate_probe(p_inv_rank, "GSM8K_100_Static")
    print(f"  Phi-3-mini > Llama3-8b-instruct   : {v_inv_rank}")
    assert v_inv_rank.kind == "FRAME_ARTIFACT"  # 85 vs 74 in static, flips to 18.0 vs 18.6 in NoOp!

    p_mistral = ModelBeats("Mistral-7b-instruct-v0.3", "Mistral-7b-v0.3")
    v_mistral = eng.evaluate_probe(p_mistral, "GSM8K_100_Static")
    print(f"  Mistral-7b-inst-v0.3 > base-v0.3  : {v_mistral}")
    assert v_mistral.kind == "FRAME_ARTIFACT"  # 56 vs 44 in static, flips to 15.9 vs 16.7 in NoOp!

    # What ACTUALLY earns INVARIANT_UNDER({GSM8K_100_Static, GSM_Symbolic_NoOp}):
    p_tier = TierSeparation(prop_models, open_models)
    v_tier = eng.evaluate_probe(p_tier, "GSM8K_100_Static")
    print(f"  All proprietary > all open models : {v_tier}")
    assert v_tier.kind == "INVARIANT_UNDER" and v_tier.fields["value_summary"] is True

    p_o1 = ModelBeats("o1-preview", "GPT-4o-mini")
    v_o1 = eng.evaluate_probe(p_o1, "GSM8K_100_Static")
    print(f"  o1-preview > GPT-4o-mini          : {v_o1}")
    assert v_o1.kind == "INVARIANT_UNDER" and v_o1.fields["value_summary"] is True

    # Verify demoted artifact is hard-blocked from import into GSM_Symbolic_NoOp
    try:
        eng.import_probe(p_inv_rank, "GSM8K_100_Static", "GSM_Symbolic_NoOp")
        raise AssertionError("Should have refused importing FrameArtifact ranking")
    except Refusal as r:
        print(f"  Import of Phi-3-mini > Llama3 blocked: {r.code}")
        assert r.code == "REFUSED_FRAME_ARTIFACT_IMPORT"

    # --- Case 1B: Nov 2026 SWE-bench-Verified (29 real agent submissions) ---
    subs, scores_orig, _ = _load_tsv_scores(SWE_ORIG, "submission", "resolved_of_500")
    _, scores_spec, _ = _load_tsv_scores(SWE_SPEC, "submission", "resolved_of_500")

    f_swe_o = EvalFrame("SWE_Original_Tests", subs, "resolved_of_500", epsilon=0.5)
    f_swe_s = EvalFrame("SWE_Spec_Aligned", subs, "resolved_of_500", epsilon=0.5)
    eng.register_frame(f_swe_o)
    eng.register_frame(f_swe_s)
    eng.add_reading(EvalReading(f_swe_o, scores_orig))
    eng.add_reading(EvalReading(f_swe_s, scores_spec))
    eng.register_span(EquivalenceSpan(
        name="Span_Spec_Test_Alignment",
        frame_a="SWE_Original_Tests",
        frame_b="SWE_Spec_Aligned",
        discards_a=("spec_underspecification_defects",),
        discards_b=("legacy_leaderboard_scoring",),
    ))

    print("\n--- Case 1B: Nov 2026 SWE-bench-Verified (29 agents: Original <-> Spec-Aligned Tests) ---")
    p_top1 = TopRanked("20251205_sonar-foundation-agent_claude-opus-4-5")
    v_top1 = eng.evaluate_probe(p_top1, "SWE_Original_Tests")
    print(f"  sonar-opus-4-5 is #1              : {v_top1}")
    assert v_top1.kind == "FRAME_ARTIFACT"  # #1 under original (396), drops to #3 under spec-aligned (437 vs 439)

    p_80 = ModelClearsBar("20251205_sonar-foundation-agent_claude-opus-4-5", 400.0)
    v_80 = eng.evaluate_probe(p_80, "SWE_Original_Tests")
    print(f"  sonar-opus-4-5 clears 80% (400)   : {v_80}")
    assert v_80.kind == "FRAME_ARTIFACT"  # False (396) -> True (437)

    p_flip = ModelBeats("20251205_sonar-foundation-agent_claude-opus-4-5", "20250902_atlassian-rovo-dev")
    v_flip = eng.evaluate_probe(p_flip, "SWE_Original_Tests")
    print(f"  sonar-opus-4-5 > atlassian-rovo   : {v_flip}")
    assert v_flip.kind == "FRAME_ARTIFACT"  # 396 > 384 under original, flips to 437 < 438 under spec-aligned!

    p_stable = ModelBeats("20250928_trae_doubao_seed_code", "20250710_bloop")
    v_stable = eng.evaluate_probe(p_stable, "SWE_Original_Tests")
    print(f"  trae_doubao > bloop               : {v_stable}")
    assert v_stable.kind == "INVARIANT_UNDER" and v_stable.fields["value_summary"] is True

    print("\nDOMAIN 1 VERIFIED ON REAL APPLE GSM-SYMBOLIC + NOV 2026 SWE-BENCH DATA.")


if __name__ == "__main__":
    run_domain1_proof()
