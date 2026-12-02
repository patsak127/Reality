v2 is now out in v2/, separate from v1. Instead of a key holder choosing which of the two recounted disagreeing tables falls, v2 adds undermine-transform and takes that liability out of the picture by checking transforms directly against bytes.

No more unframed data, no passenger strings or labels, and no fabricated results. Even with an SSH key or direct ledger log tampering, you can't undermine an invariant, can't flip source and target to knock down Sun with Mars retrograde, and can't bypass replay, as bytes are stored under ledger/blobs/ and replayed on every check and impact.

Runs in one shared kernel (v2/kernel.py) with three morphisms (InvertibleShift, LossyProjection, EquivalenceSpan), tested across 5 domains (NASA/JPL orbits + Lorentz boost, Apple GSM-Symbolic + Nov 2026 SWE-bench, agent-vs-observer gauge shifts, a closed math expression language, and raw-sample probability distributions). All previous 63 tests pass, 69 new tests pass.

How to run it:

    python3 v2/run_v2_demo.py
    python3 -m unittest discover -s v2 -t v2
    python3 -m unittest test_reality

Real-data cases (UCI Iris neural-network gauge + 2026 SWE-bench Verified 500-issue audit):

    python3 v2/cases/real-nn-gauge/run_case.py
    python3 v2/cases/swebench-2026-dist/run_case.py

See v2/SPEC.md for the wire formats, exit codes (0-18), and limits.
