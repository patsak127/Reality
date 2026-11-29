#!/usr/bin/env python3
"""Deterministically convert saved Nov 2026 primary sources into Reality TSV tables.

Sources (saved in source/):
1. source/arxiv-2611.31839v1-table11.html
   Table 11 of arXiv:2611.31839v1 ("Spec-Test Coverage Gap: Detecting Overspecified
   Tests in SWE-Bench-Style Benchmarks", published 2026-11-24).
   Extracts all 30 top SWE-bench Verified leaderboard submissions:
   - tables/swebench-original.tsv     (original Resolved / 500; clears_80pct = yes iff >= 400)
   - tables/swebench-spec-aligned.tsv (After flips / 500; clears_80pct = yes iff >= 400)

2. source/arxiv-nov2026-swebench.xml
   Live arXiv API query (`abs:"SWE-bench Verified"`, retrieved 2026-11-28).
   Extracts every entry published in November 2026 (`published >= 2026-11-01`).
   Marks `abstract_flags_defect = yes` iff the abstract mentions any benchmark-defect
   term (`overspec`, `flawed test`, `broken test`, `retired`, `contaminat`,
   `plausible-but-wrong`, `blind spot`, `winner's curse`, `saturation`), else `no`.
   - tables/nov2026-arxiv-swebench.tsv

Usage: python3 convert.py
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFECT_RE = re.compile(
    r"overspec|flawed test|broken test|retired|contaminat|"
    r"plausible-but-wrong|blind spot|winner's curse|saturation",
    re.I,
)


def convert_table11() -> None:
    html = (HERE / "source/arxiv-2611.31839v1-table11.html").read_text(encoding="utf-8")
    parsed = []
    for m in re.finditer(r"<tr\b[^>]*>(.*?)</tr>", html, re.S):
        cells = [
            re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", m.group(1), re.S)
        ]
        if len(cells) != 6 or cells[0] == "Submission":
            continue
        sub, resolved, flips, after, rank, rank_after = cells
        parsed.append((sub, int(resolved), int(flips), int(after), int(rank), int(rank_after)))
    assert len(parsed) == 30, f"expected 30 submissions, got {len(parsed)}"

    orig_lines = ["submission\teval_frame\tresolved_of_500\trank\tclears_80pct"]
    spec_lines = ["submission\teval_frame\tresolved_of_500\trank\tclears_80pct"]
    orig_hits = 0
    spec_hits = 0
    rank_changes = 0
    for sub, resolved, _flips, after, rank, rank_after in parsed:
        o80 = "yes" if resolved >= 400 else "no"
        s80 = "yes" if after >= 400 else "no"
        if o80 == "yes":
            orig_hits += 1
        if s80 == "yes":
            spec_hits += 1
        if rank != rank_after:
            rank_changes += 1
        orig_lines.append(f"{sub}\toriginal-tests\t{resolved}\t{rank}\t{o80}")
        spec_lines.append(f"{sub}\tspec-aligned-tests\t{after}\t{rank_after}\t{s80}")

    (HERE / "tables/swebench-original.tsv").write_bytes(("\n".join(orig_lines) + "\n").encode("ascii"))
    (HERE / "tables/swebench-spec-aligned.tsv").write_bytes(("\n".join(spec_lines) + "\n").encode("ascii"))
    print(f"tables/swebench-original.tsv: 30 rows, {orig_hits} clears_80pct")
    print(f"tables/swebench-spec-aligned.tsv: 30 rows, {spec_hits} clears_80pct ({rank_changes}/30 ranks changed)")


def convert_nov2026_arxiv() -> None:
    xml_bytes = (HERE / "source/arxiv-nov2026-swebench.xml").read_bytes()
    root = ET.fromstring(xml_bytes)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    lines = ["arxiv_id\tpublished\tbenchmark\tabstract_flags_defect"]
    flagged = []
    unflagged = 0
    for e in root.findall("a:entry", ns):
        pub = e.find("a:published", ns).text[:10]
        if pub < "2026-11-01":
            continue
        aid = e.find("a:id", ns).text.split("/abs/")[-1]
        summ = " ".join(e.find("a:summary", ns).text.split())
        m = DEFECT_RE.search(summ)
        if m:
            lines.append(f"{aid}\t{pub}\tSWE-bench-Verified\tyes")
            flagged.append((aid, m.group(0)))
        else:
            lines.append(f"{aid}\t{pub}\tSWE-bench-Verified\tno")
            unflagged += 1
    total = len(lines) - 1
    assert total == 34, f"expected 34 Nov 2026 entries, got {total}"
    (HERE / "tables/nov2026-arxiv-swebench.tsv").write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    print(f"tables/nov2026-arxiv-swebench.tsv: {total} rows, {unflagged} unflagged, {len(flagged)} flagged")
    for aid, tok in flagged:
        print(f"  flagged: {aid} (matched '{tok}')")


if __name__ == "__main__":
    (HERE / "tables").mkdir(exist_ok=True)
    convert_table11()
    convert_nov2026_arxiv()
