# Sources — Live November 2026 SWE-bench Verified Case Study

Retrieved on **2026-11-28** directly from `arxiv.org` and `export.arxiv.org`. Every TSV in `tables/` is deterministically generated from the saved raw files in `source/` by running `python3 convert.py`.

## Primary Sources

1. **`arXiv:2611.31839v1`** (published 2026-11-24): *Spec-Test Coverage Gap: Detecting Overspecified Tests in SWE-Bench-Style Benchmarks* (`https://arxiv.org/html/2611.31839v1`, companion repo `https://github.com/ObviAvi/Spec-Test-Coverage-Gap`).
   - `source/arxiv-2611.31839v1-table5.html`: Table 5 — dual-judge overspecification flag rates on `SWE-bench Verified` (`117/500`, 23%) and its replacement `SWE-bench Pro` (`258/731`, 35%).
   - `source/arxiv-2611.31839v1-table11.html`: Table 11 — top 30 `SWE-bench Verified` leaderboard submissions under original tests (`0/30` clear 80% / `>= 400/500`, max `396/500`) vs. counting overspecified-test flips (`27/30` clear 80%; `28/30` leaderboard ranks change; `#1` drops to `#3`, `#3` moves to `#1`, `#6` moves to `#2`).
   - *Honest scope note:* Table 11 represents the upper-bound estimate where every candidate flip on a flagged task counts as resolved (Table 7 reports 61% of candidate patches on flagged tasks flipped under valid test relaxations).

2. **Live arXiv API query (November 2026 cohort):**
   - URL: `http://export.arxiv.org/api/query?search_query=abs:%22SWE-bench+Verified%22&sortBy=submittedDate&sortOrder=descending&max_results=50`
   - `source/arxiv-nov2026-swebench.xml`: exact raw Atom XML retrieved on 2026-11-28, containing **34** papers published in November 2026 (`2026-11-01` through `2026-11-25`).
   - Deterministic abstract filter (`DEFECT_RE` in `convert.py`): **5/34** flag benchmark/test defects in their abstracts (`2611.33639v1`, `2611.31839v1`, `2611.29242v1`, `2611.22227v1`, `2611.13541v1`); **29/34** cite `SWE-bench Verified` without flagging any test/benchmark defect in their abstracts.

## Exact SHA-256 Provenance

| file | sha256 |
|---|---|
| `source/arxiv-2611.31839v1-table11.html` | `148c90f1ad6c59803b68c82174ccf1c3d667080cfa79d5eebf6a9be6601f844a` |
| `source/arxiv-2611.31839v1-table5.html` | `e775686841b60bf709f68171d4f25087adf819c2e499102e2876f5b5904fd533` |
| `source/arxiv-nov2026-swebench.xml` | `f2c0cbb1b421499f69936a870b6c68a589e16cb7e37c29e924cea9bed03b8ca7` |
| `tables/swebench-original.tsv` | `7c4466259be2768b0a87db9539e3afb357a4bcd440419718edbe30c7cf446823` |
| `tables/swebench-spec-aligned.tsv` | `39cda884b70d816582e8fde4277b7b1baed4bea433ef4d590ed872086ad37ecb` |
| `tables/nov2026-arxiv-swebench.tsv` | `30fa244145a5e28d215dfc7a04051ae1420ff38143abe640c789806f5dcf8c4e` |

Run `shasum -a 256 source/* tables/*` (macOS/Linux) to verify every byte.
