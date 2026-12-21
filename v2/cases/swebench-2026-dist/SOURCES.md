Real-Data Case 2: 2026 SWE-bench Verified Distributional Audit

Primary source files (exact same mini-v2.0.0 harness, exact same 500 GitHub issues):
- source/20260217_mini-v2.0.0_claude-4-6-opus.json
  URL: https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/verified/20260217_mini-v2.0.0_claude-4-6-opus/per_instance_details.json
  SHA-256: c669276c9b7c23ffe967df0d7cc9f1f6406001ae02095761ddb2ac067103430d
  Summary: 378/500 resolved (75.6%), mean cost $0.5515, log mean -0.9824, median $0.3082

- source/20260217_mini-v2.0.0_gpt-5-2-high.json
  URL: https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/verified/20260217_mini-v2.0.0_gpt-5-2-high/per_instance_details.json
  SHA-256: 8bac088fcc87374906a207a3cf93e25df715546ace895b3a588cc075f6353fd1
  Summary: 364/500 resolved (72.8%), mean cost $0.4736, log mean -1.0022, median $0.3552

- source/20260217_mini-v2.0.0_deepseek-3-2-high.json
  URL: https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/verified/20260217_mini-v2.0.0_deepseek-3-2-high/per_instance_details.json
  SHA-256: 5eeebd0aa53aa6234f36380d14141597f7776b32b0ba1a020dc2abaf005b50c1
  Summary: 350/500 resolved (70.0%), mean cost $0.4478, log mean -0.9991, median $0.3650

What run_case.py verifies against unmodified v2/reality_v2.py:
- Part A (Real Jensen Linear <-> Log Cost Flip on all 500 real issues):
  1. Mean cost ranking flips between linear ($0.4736 > $0.4478) and log (-1.0022 < -0.9991) scales -> FRAME-ARTIFACT (exit 14) on verify-proof/check-probe; undermine-transform demotes only that mean-cost claim to VALID-LOCAL-ONLY (exit 19), leaving linear-mean-cost-frame intact (impact undermined=no) and the downstream per-repo measure HOLDS (exit 0).
  2. Median cost ranking ($0.3650 > $0.3552) survives the log transform -> REFUSED probe-is-invariant (exit 3) on verify-proof and INVARIANT-UNDER (exit 16) on check-probe, including after the mean-cost claim has been demoted.
  3. Reversing the claim direction in the source frame is refused -> REFUSED claim-not-true-in-source (exit 3).
  4. The linear <-> log shift is adopted with distinct source/target tolerances (`epsilon 1e-4 1e-6`).
- Part B (Paired binary outcomes on the exact same 500 GitHub issues):
  1. Exact McNemar / binomial test on discordant pairs: claude-4-6-opus vs gpt-5-2-high is TIE_IN_NOISE; claude-4-6-opus vs deepseek-3-2-high is A_BEATS_B; gpt-5-2-high vs deepseek-3-2-high is TIE_IN_NOISE.
  2. Unpaired exact Welch Student-t p-values are printed as a contrast. No model is treated as ground-truth observed reality for compare-models.
