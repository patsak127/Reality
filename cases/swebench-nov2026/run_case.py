#!/usr/bin/env python3
"""Reality standalone case study: SWE-bench Verified overspecified tests & live Nov 2026 arXiv papers.

Uses the unmodified ../../reality.py engine against two real primary sources from Nov 2026:
1. arXiv:2611.31839v1 (published 2026-11-24), Table 11: top 30 SWE-bench Verified leaderboard
   submissions under original tests vs. counting overspecified-test flips (0/30 vs. 27/30 >= 80%;
   28/30 leaderboard ranks change).
2. Live arXiv API query (retrieved 2026-11-28) of all 34 November 2026 arXiv papers mentioning
   "SWE-bench Verified" in their abstracts (29/34 do not flag any test/benchmark defect).

Usage:
    python3 run_case.py              pauses between steps
    python3 run_case.py --no-pause   runs straight through (exits 0 iff 0 mismatches)
"""
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if sys.version_info < (3, 10):
    print("reality.py needs Python 3.10 or newer.")
    sys.exit(4)
if shutil.which("ssh-keygen") is None:
    print("This case study needs ssh-keygen (OpenSSH) on PATH.")
    sys.exit(4)

NOPAUSE = "--no-pause" in sys.argv[1:]
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
W = Path(tempfile.mkdtemp(prefix="reality-swebench-nov2026."))

shutil.copyfile(REPO / "reality.py", W / "reality.py")
for f in ("tables/swebench-original.tsv", "tables/swebench-spec-aligned.tsv", "tables/nov2026-arxiv-swebench.tsv"):
    shutil.copyfile(HERE / f, W / Path(f).name)
(W / "ledger").mkdir()

K = "REALITY-TEST-KEY-NOT-PATSAK"
O = "swebench-original.tsv"
A = "swebench-spec-aligned.tsv"
P26 = "nov2026-arxiv-swebench.tsv"
MISMATCH = 0


def out(text=""):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def pause():
    if NOPAUSE:
        out()
        return
    sys.stdout.write("\n[Enter] ")
    sys.stdout.flush()
    try:
        input()
    except EOFError:
        pass
    out()


def write(name, text):
    (W / name).write_bytes(text.encode("ascii"))


def sha(name):
    return hashlib.sha256((W / name).read_bytes()).hexdigest()


def sign(name, namespace):
    out("$ ssh-keygen -Y sign -f testkey -n %s %s" % (namespace, name))
    subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", "testkey", "-n", namespace, name], cwd=W,
                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(want, means, *args):
    global MISMATCH
    out("$ python3 reality.py " + " ".join(args))
    done = subprocess.run([sys.executable, "reality.py", *args], cwd=W, capture_output=True)
    got = done.stdout.decode("ascii", "replace").replace("\r\n", "\n").removesuffix("\n")
    out(got)
    out("  (exit %d)" % done.returncode)
    if got == want:
        out("  means: " + means)
    else:
        MISMATCH += 1
        out("  means: (MISMATCH: expected %r)" % want)


HO, HA, HP26 = sha(O), sha(A), sha(P26)

# Create throwaway keypair
subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", "testkey"], cwd=W,
               stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
pub = (W / "testkey.pub").read_text(encoding="ascii").strip()
(W / "ledger" / "adopters").write_bytes((f"{K} {pub}\n").encode("ascii"))

out("== Reality Case Study: Live November 2026 SWE-bench Verified Cascade.")
out("   Source 1: arXiv:2611.31839v1 (published 2026-11-24), Table 11 (top 30 leaderboard submissions).")
out("             Also Table 5: 117/500 (23%) SWE-bench Verified and 258/731 (35%) SWE-bench Pro flagged.")
out("   Source 2: Live arXiv API query (2026-11-28), all 34 Nov 2026 papers citing 'SWE-bench Verified'.")
out("   orig  = %s (sha256 %s...)" % (O, HO[:12]))
out("   spec  = %s (sha256 %s...)" % (A, HA[:12]))
out("   nov26 = %s (sha256 %s...)" % (P26, HP26[:12]))
pause()

out("== 1. Adopt foundations and tag the three tables.")
write("f-orig.txt", "reality 1\nfoundation swebench-verified-original-tests\n")
write("f-spec.txt", "reality 1\nfoundation swebench-verified-spec-aligned\n")
write("f-nov26.txt", "reality 1\nfoundation nov2026-arxiv-swebench-claims\nrests-on sha256 %s\n" % sha("f-orig.txt"))
FO, FS, FN = sha("f-orig.txt"), sha("f-spec.txt"), sha("f-nov26.txt")

for f, line in (("f-orig.txt", 1), ("f-spec.txt", 2), ("f-nov26.txt", 3)):
    sign(f, "reality-foundation-1")
    run("outcome=ADOPTED foundation=%s adoption-line=%d" % (sha(f), line),
        "adopted foundation (%s)" % f,
        "adopt-foundation", "ledger", f, f + ".sig", K)

for tbl, f, fid, line in [(O, "t-orig.txt", FO, 4), (A, "t-spec.txt", FS, 5), (P26, "t-nov26.txt", FN, 6)]:
    write(f, "reality 1\ntag\ntable sha256 %s\nrests-on sha256 %s\n" % (sha(tbl), fid))
    sign(f, "reality-foundation-1")
    run("outcome=ADOPTED foundation=%s tag=%s adoption-line=%d" % (fid, sha(f), line),
        "tagged %s on its foundation" % tbl,
        "tag", "ledger", f, f + ".sig", K)
pause()

out("== 2. Propose, adopt, and check claims under both frames + the live Nov 2026 arXiv cohort.")
write("q-orig-sub80.txt",
      "reality 1\nquestion share-at-least\ntable sha256 %s\npredicate column-equals clears_80pct no\nat-least 9 of 10\n" % HO)
write("q-spec-80.txt",
      "reality 1\nquestion share-at-least\ntable sha256 %s\npredicate column-equals clears_80pct yes\nat-least 4 of 5\n" % HA)
write("q-nov26-unflagged.txt",
      "reality 1\nquestion share-at-least\ntable sha256 %s\npredicate column-equals abstract_flags_defect no\nat-least 4 of 5\n" % HP26)
write("q-agree-80.txt",
      "reality 1\nquestion share-agrees\ntable sha256 %s\ntable sha256 %s\npredicate column-equals clears_80pct yes\n" % (HO, HA))

for q, tbls, ad_line in [
    ("q-orig-sub80.txt", (O,), 8),
    ("q-spec-80.txt", (A,), 10),
    ("q-nov26-unflagged.txt", (P26,), 12),
    ("q-agree-80.txt", (O, A), 14),
]:
    run("outcome=PROPOSED measure=" + sha(q), "proposed", "propose", "ledger", q, *tbls)
    sign(q, "reality-adopt-1")
    run("outcome=ADOPTED measure=%s adoption-line=%d" % (sha(q), ad_line), "adopted",
        "adopt", "ledger", q, q + ".sig", K, *tbls)

run("outcome=HOLDS measure=%s adoption-line=8 matching-1=30 rows-1=30" % sha("q-orig-sub80.txt"),
    "holds: under original SWE-bench Verified tests, 30/30 top submissions sit below 80% (max 396/500)",
    "check", "ledger", "q-orig-sub80.txt", O)
run("outcome=HOLDS measure=%s adoption-line=10 matching-1=27 rows-1=30" % sha("q-spec-80.txt"),
    "holds: counting overspecified-test flips (Table 11), 27/30 top submissions clear 80% (>= 400/500)",
    "check", "ledger", "q-spec-80.txt", A)
run("outcome=HOLDS measure=%s adoption-line=12 matching-1=29 rows-1=34" % sha("q-nov26-unflagged.txt"),
    "holds: 29 of 34 November 2026 arXiv papers citing SWE-bench Verified flag no test/benchmark defect in their abstract",
    "check", "ledger", "q-nov26-unflagged.txt", P26)
run("outcome=DOES-NOT-HOLD measure=%s adoption-line=14 matching-1=0 rows-1=30 matching-2=27 rows-2=30" % sha("q-agree-80.txt"),
    "do not agree: 0/30 clear 80% under original tests vs 27/30 under spec-aligned tests (and 28/30 ranks shift)",
    "check", "ledger", "q-agree-80.txt", O, A)
pause()

out("== 3. Knock down swebench-verified-original-tests and cascade to live Nov 2026 arXiv papers.")
write("u-orig.txt", "reality 1\nundermine\nfoundation sha256 %s\nwitness sha256 %s\n" % (FO, sha("q-agree-80.txt")))
sign("u-orig.txt", "reality-undermine-1")
run("outcome=UNDERMINED foundation=%s side=1 measure=%s matching-1=0 rows-1=30 matching-2=27 rows-2=30 undermine-line=19"
    % (FO, sha("q-agree-80.txt")),
    "undermined: recounted live (0/30 vs 27/30); signer knocked down side 1 (swebench-verified-original-tests)",
    "undermine", "ledger", "u-orig.txt", "u-orig.txt.sig", K, "q-agree-80.txt", O, A)

run("\n".join([
    "outcome=IMPACT foundation=%s undermined=yes foundations=1 measures=3" % FO,
    "outcome=DEPENDS foundation=%s" % FN,
    "outcome=DEPENDS measure=%s" % sha("q-orig-sub80.txt"),
    "outcome=DEPENDS measure=%s" % sha("q-nov26-unflagged.txt"),
    "outcome=DEPENDS measure=%s" % sha("q-agree-80.txt"),
]), "impact: catches nov2026-arxiv-swebench-claims and all three dependent measures automatically",
    "impact", "ledger", FO)

run("outcome=HOLDS-UNDERMINED measure=%s adoption-line=12 matching-1=29 rows-1=34 undermined-foundation=%s undermines=1"
    % (sha("q-nov26-unflagged.txt"), FO),
    "29/34 live November 2026 arXiv papers preserved intact, flagged HOLDS-UNDERMINED (exit 12)",
    "check", "ledger", "q-nov26-unflagged.txt", P26)
run("outcome=HOLDS-UNDERMINED measure=%s adoption-line=8 matching-1=30 rows-1=30 undermined-foundation=%s undermines=1"
    % (sha("q-orig-sub80.txt"), FO),
    "original sub-80% ceiling claim (30/30) preserved intact, flagged HOLDS-UNDERMINED (exit 12)",
    "check", "ledger", "q-orig-sub80.txt", O)
run("outcome=HOLDS measure=%s adoption-line=10 matching-1=27 rows-1=30" % sha("q-spec-80.txt"),
    "spec-aligned side was not knocked down, so it remains HOLDS (exit 0)",
    "check", "ledger", "q-spec-80.txt", A)

out("\nDone. Working folder: %s" % W)
if MISMATCH:
    out("NOTE: %d line(s) did not match expected output." % MISMATCH)
    sys.exit(1)
