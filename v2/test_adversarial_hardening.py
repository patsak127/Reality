#!/usr/bin/env python3
"""Adversarial proofs for unified custody, ledger fail-closed replay, kernel, and stats."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import domain_agent_observer as D2
import frames as F
import kernel as K
import prob_domain as PR
import reality_v2 as R

HERE = Path(__file__).resolve().parent
V2 = HERE / "reality_v2.py"
NS_KEYS = {
    "reality-adopt-1": "ADV-ADOPT",
    "reality-foundation-1": "ADV-FOUND",
    "reality-undermine-1": "ADV-UNDERMINE",
    "reality-transform-1": "ADV-TRANSFORM",
    "reality-shift-1": "ADV-SHIFT",
}
KEY_ADOPT = NS_KEYS["reality-adopt-1"]
KEY_FOUND = NS_KEYS["reality-foundation-1"]
KEY_UNDERMINE = NS_KEYS["reality-undermine-1"]
KEY_TRANSFORM = NS_KEYS["reality-transform-1"]
KEY_SHIFT = NS_KEYS["reality-shift-1"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("ascii"))


class AdversarialHardeningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("ssh-keygen") is None:
            raise unittest.SkipTest("ssh-keygen required")

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="reality-v2-adv."))
        (self.work / "ledger").mkdir()
        adopters_lines = []
        for ns, kid in NS_KEYS.items():
            kf = f"key_{kid}"
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", kid, "-f", kf],
                cwd=self.work, stdin=subprocess.DEVNULL, check=True,
            )
            pub = (self.work / f"{kf}.pub").read_text(encoding="ascii").split()
            adopters_lines.append(f'{kid} namespaces="{ns}" {pub[0]} {pub[1]}')
        _write(self.work / "ledger" / "adopters", "\n".join(adopters_lines) + "\n")

    def tearDown(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    def sign(self, filename: str, namespace: str) -> str:
        sig = self.work / f"{filename}.sig"
        if sig.exists():
            sig.unlink()
        kid = NS_KEYS[namespace]
        subprocess.run(
            ["ssh-keygen", "-q", "-Y", "sign", "-f", f"key_{kid}", "-n", namespace, filename],
            cwd=self.work, stdin=subprocess.DEVNULL, check=True,
        )
        return f"{filename}.sig"

    def run_v2(self, *args: str) -> tuple[int, str]:
        proc = subprocess.run([sys.executable, str(V2), *args], cwd=self.work, capture_output=True)
        out = proc.stdout.decode("ascii", "replace").replace("\r\n", "\n").removesuffix("\n")
        return proc.returncode, out

    def _adopt_foundation(self, name: str, text: str) -> str:
        _write(self.work / name, text)
        rc, out = self.run_v2("adopt-foundation", "ledger", name, self.sign(name, "reality-foundation-1"), KEY_FOUND)
        self.assertEqual(rc, 9, out)
        return _sha256(self.work / name)

    def _tag(self, name: str, table_hash: str, foundation: str) -> None:
        _write(self.work / name, f"reality 1\ntag\ntable sha256 {table_hash}\nrests-on sha256 {foundation}\n")
        rc, out = self.run_v2("tag", "ledger", name, self.sign(name, "reality-foundation-1"), KEY_FOUND)
        self.assertEqual(rc, 9, out)

    def _append_chained(self, entry: dict) -> None:
        log_path = self.work / "ledger" / "log"
        data = log_path.read_bytes() if log_path.exists() else b""
        prev = R.GENESIS_HASH
        if data:
            last = json.loads(data.decode().rstrip("\n").split("\n")[-1])
            prev = last["entry_hash"]
        chained = dict(entry)
        chained["prev_hash"] = prev
        chained["entry_hash"] = R._entry_hash(chained)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(chained, sort_keys=True, separators=(",", ":")) + "\n")

    def _log_lines(self) -> list[str]:
        text = (self.work / "ledger" / "log").read_text(encoding="utf-8")
        return [ln for ln in text.split("\n") if ln]

    def test_claim_demotion_does_not_taint_unrelated_measure(self) -> None:
        sm_trace, _, _, _ = D2.simulate_world()
        emb_rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        _write(self.work / "emb.tsv", "t\tenv_vis\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in emb_rows) + "\n")
        _write(self.work / "mic.tsv", "t\tenv_vis\tenv_hid\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in sm_trace) + "\n")
        h_emb, h_mic = _sha256(self.work / "emb.tsv"), _sha256(self.work / "mic.tsv")
        fe = self._adopt_foundation("f-emb.txt", "reality 1\nfoundation embedded-view\n")
        fm = self._adopt_foundation("f-mic.txt", "reality 1\nfoundation microstate-view\n")
        self._tag("te.txt", h_emb, fe)
        self._tag("tm.txt", h_mic, fm)
        _write(self.work / "q-emb.txt",
               f"reality 1\nquestion share-at-least\ntable sha256 {h_emb}\npredicate column-equals reward 1\nat-least 1 of 1\n")
        self.assertEqual(self.run_v2("propose", "ledger", "q-emb.txt", "emb.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "q-emb.txt", self.sign("q-emb.txt", "reality-adopt-1"), KEY_ADOPT, "emb.tsv")[0], 9)
        proof = (
            "reality 2\ntransform-proof\n"
            f"source-foundation sha256 {fe}\n"
            f"target-foundation sha256 {fm}\n"
            f"source-table sha256 {h_emb}\n"
            f"target-table sha256 {h_mic}\n"
            "epsilon 1e-9\n"
            "shift embedded-projection discards env_hidden\n"
            "probe has-open-future\n"
        )
        _write(self.work / "p-emb.txt", proof)
        rc, out = self.run_v2("undermine-transform", "ledger", "p-emb.txt",
                              self.sign("p-emb.txt", "reality-transform-1"), KEY_TRANSFORM, "emb.tsv", "mic.tsv")
        self.assertEqual(rc, 19, out)
        _write(self.work / "pq.txt", f"reality 2\nprobe-query\nfoundation sha256 {fe}\nprobe has-open-future\n")
        rc_p, out_p = self.run_v2("check-probe", "ledger", "pq.txt")
        self.assertEqual(rc_p, 19, out_p)
        rc_c, out_c = self.run_v2("check", "ledger", "q-emb.txt", "emb.tsv")
        self.assertEqual(rc_c, 0, out_c)
        self.assertIn("outcome=HOLDS ", out_c)
        rc_i, out_i = self.run_v2("impact", "ledger", fe)
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=no", out_i)

    def test_env_hid_clock_cheat_is_rejected(self) -> None:
        sm_trace, _, _, _ = D2.simulate_world()
        cheat = tuple((t, ev, t, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        with self.assertRaises(K.Refusal) as ctx:
            D2.AgentReading(D2.AgentFrame("M", "microstate"), cheat)
        self.assertEqual(ctx.exception.code, "REFUSED_PASSENGER_DATA")

        offset = tuple((t, ev, t + 100, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        with self.assertRaises(K.Refusal) as ctx2:
            D2.AgentReading(D2.AgentFrame("M2", "microstate"), offset)
        self.assertEqual(ctx2.exception.code, "REFUSED_PASSENGER_DATA")

        unique = tuple((t, ev, 2 * t, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        reading = D2.AgentReading(D2.AgentFrame("M3", "microstate"), unique)
        with self.assertRaises(K.Refusal) as ctx3:
            D2._eval_agent_probe(D2.HasOpenFuture(), reading)
        self.assertEqual(ctx3.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

        emb_rows = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        _write(self.work / "emb.tsv", "t\tenv_vis\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in emb_rows) + "\n")
        _write(self.work / "cheat.tsv", "t\tenv_vis\tenv_hid\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in cheat) + "\n")
        proof = (
            "reality 2\ntransform-proof\n"
            f"source-foundation sha256 {'a' * 64}\n"
            f"target-foundation sha256 {'b' * 64}\n"
            f"source-table sha256 {_sha256(self.work / 'emb.tsv')}\n"
            f"target-table sha256 {_sha256(self.work / 'cheat.tsv')}\n"
            "epsilon 1e-9\n"
            "shift embedded-projection discards env_hidden\n"
            "probe has-open-future\n"
        )
        _write(self.work / "p-cheat.txt", proof)
        rc, out = self.run_v2("verify-proof", "p-cheat.txt", "emb.tsv", "cheat.tsv")
        self.assertEqual(rc, 3, out)
        self.assertIn("condition=bad-vector-table", out)

    def test_hash_chain_detects_delete_reorder_and_edit(self) -> None:
        fid = self._adopt_foundation("f1.txt", "reality 1\nfoundation chain-a\n")
        self._adopt_foundation("f2.txt", "reality 1\nfoundation chain-b\n")
        lines = self._log_lines()
        self.assertGreaterEqual(len(lines), 2)
        log_path = self.work / "ledger" / "log"

        log_path.write_text(lines[0] + "\n", encoding="utf-8")
        rc, out = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc, 13, out)

        log_path.write_text("\n".join(lines[1:] + [""]), encoding="utf-8")
        rc_d, out_d = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc_d, 6, out_d)
        self.assertIn("condition=hash-chain-broken", out_d)

        log_path.write_text("\n".join([lines[1], lines[0], ""]), encoding="utf-8")
        rc_r, out_r = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc_r, 6, out_r)
        self.assertIn("condition=hash-chain-broken", out_r)

        edited = json.loads(lines[0])
        edited["foundation"] = edited["foundation"] + " "
        log_path.write_text(json.dumps(edited, sort_keys=True, separators=(",", ":")) + "\n" + lines[1] + "\n", encoding="utf-8")
        rc_e, out_e = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc_e, 6, out_e)
        self.assertIn("condition=hash-chain-broken", out_e)

        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        rc_ok, out_ok = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc_ok, 13, out_ok)

    def test_fail_closed_forged_signature_and_unknown_kind(self) -> None:
        fid = self._adopt_foundation("f1.txt", "reality 1\nfoundation sig-a\n")
        last = json.loads(self._log_lines()[-1])
        forged = {
            "kind": "foundation-adoption",
            "foundation": last["foundation"],
            "adopter": KEY_FOUND,
            "signature": "-----BEGIN SSH SIGNATURE-----\nforged\n-----END SSH SIGNATURE-----\n",
        }
        self._append_chained(forged)
        rc, out = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc, 6, out)
        self.assertIn("condition=signature-unverified", out)

        log_path = self.work / "ledger" / "log"
        lines = self._log_lines()
        log_path.write_text(lines[0] + "\n", encoding="utf-8")
        self._append_chained({"kind": "not-a-real-kind", "measure": "x"})
        rc2, out2 = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc2, 6, out2)
        self.assertIn("condition=log-line-not-a-record", out2)

    def test_atomic_blob_write_and_locked_record(self) -> None:
        ledger = self.work / "ledger"
        digest = hashlib.sha256(b"blob-bytes\n").hexdigest()
        R._store_blob(ledger, digest, b"blob-bytes\n")
        self.assertEqual((ledger / "blobs" / digest).read_bytes(), b"blob-bytes\n")
        leftovers = [p.name for p in (ledger / "blobs").iterdir() if p.name.startswith(".tmp-")]
        self.assertEqual(leftovers, [])

        procs = []
        for i in range(4):
            name = f"q{i}.txt"
            _write(self.work / f"t{i}.tsv", f"id\tc\n{i}\tx\n")
            _write(self.work / name,
                   f"reality 1\nquestion share-at-least\ntable sha256 {_sha256(self.work / f't{i}.tsv')}\n"
                   f"predicate column-equals c x\nat-least 1 of 1\n")
            procs.append(subprocess.Popen(
                [sys.executable, str(V2), "propose", "ledger", name, f"t{i}.tsv"],
                cwd=self.work, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ))
        for proc in procs:
            out, _ = proc.communicate()
            self.assertEqual(proc.returncode, 8, out.decode())
        rc, out = self.run_v2("impact", "ledger", self._adopt_foundation("fz.txt", "reality 1\nfoundation lock-z\n"))
        self.assertEqual(rc, 13, out)
        kinds = [json.loads(ln)["kind"] for ln in self._log_lines()]
        self.assertEqual(kinds.count("proposal"), 4)

    def test_check_probe_does_not_shadow_expr_queries(self) -> None:
        _, _, pol, _ = D2.simulate_world()
        rows_a = ["env_vis\tr0\tr1\tself_signal\tnext_action"] + ["\t".join(str(x) for x in r) for r in pol]
        rows_b = ["env_vis\tr0\tr1\tself_signal\tnext_action"] + [
            "\t".join(("00" if x == 0 else str(x)) for x in r) for r in pol
        ]
        _write(self.work / "pa.tsv", "\n".join(rows_a) + "\n")
        _write(self.work / "pb.tsv", "\n".join(rows_b) + "\n")
        ha, hb = _sha256(self.work / "pa.tsv"), _sha256(self.work / "pb.tsv")
        self.assertNotEqual(ha, hb)
        fa = self._adopt_foundation("fa.txt", "reality 1\nfoundation shadow-a\n")
        fb = self._adopt_foundation("fb.txt", "reality 1\nfoundation shadow-b\n")
        self._tag("ta.txt", ha, fa)
        self._tag("tb.txt", hb, fb)
        gauge = (
            "reality 2\nshift-edge\n"
            f"source-foundation sha256 {fa}\n"
            f"target-foundation sha256 {fb}\n"
            f"source-table sha256 {ha}\n"
            f"target-table sha256 {hb}\n"
            "epsilon 1e-9\n"
            "shift bit-gauge 1 0 0 1 0 0 inverse bit-gauge 1 0 0 1 0 0\n"
        )
        _write(self.work / "s-g.txt", gauge)
        rc, out = self.run_v2("adopt-shift", "ledger", "s-g.txt", self.sign("s-g.txt", "reality-shift-1"),
                              KEY_SHIFT, "pa.tsv", "pb.tsv")
        self.assertEqual(rc, 9, out)
        ident = (
            "env_vis=env_vis r0=r0 r1=r1 self_signal=self_signal next_action=next_action"
        )
        expr = (
            "reality 2\nshift-edge\n"
            f"source-foundation sha256 {fa}\n"
            f"target-foundation sha256 {fb}\n"
            f"source-table sha256 {ha}\n"
            f"target-table sha256 {hb}\n"
            "epsilon 1e-9\n"
            f"shift expr-map {ident} inverse {ident}\n"
        )
        _write(self.work / "s-e.txt", expr)
        rc2, out2 = self.run_v2("adopt-shift", "ledger", "s-e.txt", self.sign("s-e.txt", "reality-shift-1"),
                                KEY_SHIFT, "pa.tsv", "pb.tsv")
        self.assertEqual(rc2, 9, out2)
        _write(self.work / "pq.txt", f"reality 2\nprobe-query\nfoundation sha256 {fa}\nprobe expr series r0\n")
        rc3, out3 = self.run_v2("check-probe", "ledger", "pq.txt")
        self.assertEqual(rc3, 16, out3)
        self.assertIn("outcome=INVARIANT-UNDER", out3)

    def test_star_graph_sibling_epsilon_drift_is_rejected(self) -> None:
        def reading(fr: F.Frame, x: float) -> F.Reading:
            return F.Reading(fr, (0.0,), {"A": ((x, 0.0, 0.0, 0.0, 0.0, 0.0),)})

        ident = F.GalileanBoostOp((0.0, 0.0, 0.0))
        eng = F.FrameEngine()
        frames = [F.Frame(n, "kinematic", ("A",), ("unit", "unit/t"), epsilon=1.0) for n in ("F0", "F1", "F2")]
        for fr, x in zip(frames, (0.0, 0.8, -0.8)):
            eng.register_frame(fr)
            eng.add_reading(reading(fr, x))
        eng.register_shift(F.InvertibleShift("E01", "F0", "F1", ident, ident))
        with self.assertRaises(K.Refusal) as ctx:
            eng.register_shift(F.InvertibleShift("E02", "F0", "F2", ident, ident))
        self.assertEqual(ctx.exception.code, "REFUSED_READING_MISMATCH")

        eng_ok = F.FrameEngine()
        for fr, x in zip(frames, (0.0, 0.4, -0.4)):
            eng_ok.register_frame(fr)
            eng_ok.add_reading(reading(fr, x))
        eng_ok.register_shift(F.InvertibleShift("E01", "F0", "F1", ident, ident))
        eng_ok.register_shift(F.InvertibleShift("E02", "F0", "F2", ident, ident))

    def test_three_cycle_reports_three_transforms(self) -> None:
        import expr_domain as EX
        eng = EX.ExprEngine()
        fc = EX.ExprFrame("C", ("T",), ("degC",), 1e-9)
        fk = EX.ExprFrame("K", ("T",), ("K",), 1e-9)
        ff = EX.ExprFrame("F", ("T",), ("degF",), 1e-9)
        for fr in (fc, fk, ff):
            eng.register_frame(fr)
        eng.add_reading(EX.ExprReading(fc, {"T": (10.0, 100.0)}))
        c_to_k = EX.ExprMapOp((("T", EX.BinOp("add", EX.Var("T"), EX.Const(273.15))),))
        k_to_c = EX.ExprMapOp((("T", EX.BinOp("sub", EX.Var("T"), EX.Const(273.15))),))
        c_to_f = EX.ExprMapOp((("T", EX.BinOp("add", EX.BinOp("mul", EX.Const(1.8), EX.Var("T")), EX.Const(32.0))),))
        f_to_c = EX.ExprMapOp((("T", EX.BinOp("div", EX.BinOp("sub", EX.Var("T"), EX.Const(32.0)), EX.Const(1.8))),))
        k_to_f = EX.ExprMapOp((("T", EX.BinOp("add", EX.BinOp("mul", EX.Const(1.8), EX.BinOp("sub", EX.Var("T"), EX.Const(273.15))), EX.Const(32.0))),))
        f_to_k = EX.ExprMapOp((("T", EX.BinOp("add", EX.BinOp("div", EX.BinOp("sub", EX.Var("T"), EX.Const(32.0)), EX.Const(1.8)), EX.Const(273.15))),))
        eng.register_shift(EX.ExprShift("CK", "C", "K", c_to_k, k_to_c))
        eng.register_shift(EX.ExprShift("CF", "C", "F", c_to_f, f_to_c))
        eng.register_shift(EX.ExprShift("KF", "K", "F", k_to_f, f_to_k))
        probe = EX.ExprProbe(EX.Const(1.0), reducer="series")
        verdict = eng.evaluate_probe(probe, "C")
        self.assertEqual(verdict.kind, "INVARIANT_UNDER")
        self.assertEqual(len(verdict.fields["transforms"]), 3)

    def test_exact_student_t_small_df_does_not_certify(self) -> None:
        p = PR._student_t_two_tailed_p(3.5, 2.0)
        self.assertGreater(p, 0.05)
        self.assertAlmostEqual(p, 0.07282735, places=6)
        s = math.sqrt(2.0)
        a = (0.0, 2.0)
        b = (3.5 * s, 2.0 + 3.5 * s)
        self.assertAlmostEqual(PR._welch_p_value(a, b), p, places=9)
        frame = PR.DistFrame("T", "samples", ("A", "B"), "u", epsilon=1e-9, alpha=0.05)
        reading = PR.DistReading(frame, {"A": b, "B": a})
        self.assertEqual(PR._eval_dist_probe(PR.StatisticallyBeats("A", "B"), reading), "TIE_IN_NOISE")
        for df, tcrit in ((1, 12.706), (2, 4.303), (5, 2.571), (30, 2.042)):
            self.assertAlmostEqual(PR._student_t_two_tailed_p(tcrit, float(df)), 0.05, places=3)

    def test_wasserstein_rejects_bimodal_against_tight(self) -> None:
        tight = (49.0, 49.5, 50.0, 50.5, 51.0) * 4
        bimodal = (0.0, 0.0, 50.0, 100.0, 100.0) * 4
        self.assertAlmostEqual(PR._wasserstein_1d(bimodal, tight), 39.4, places=9)
        eng = PR.DistEngine()
        f_obs = PR.DistFrame("Obs", "samples", ("Score",), "pts", epsilon=1e-6, alpha=0.05)
        f_t = PR.DistFrame("Tight", "samples", ("Score",), "pts", epsilon=1e-6, alpha=0.05)
        f_b = PR.DistFrame("Bimodal", "samples", ("Score",), "pts", epsilon=1e-6, alpha=0.05)
        for fr, samples in ((f_obs, tight), (f_t, tight), (f_b, bimodal)):
            eng.register_frame(fr)
            eng.add_reading(PR.DistReading(fr, {"Score": samples}))
        eng.register_projection(PR.DistProjection("P_T", "Tight", "Obs", PR.SamplingNoiseProjOp(), discards=("noise",)))
        eng.register_projection(PR.DistProjection("P_B", "Bimodal", "Obs", PR.SamplingNoiseProjOp(), discards=("noise",)))
        verdict = eng.compare_models_at("Obs", ("Tight", "Bimodal"))
        self.assertEqual(verdict.kind, "UNCONTESTED")
        self.assertEqual(verdict.fields["sole_passing_model"], "Tight")

    def test_transitive_impact_and_v1_undermine_both_sides(self) -> None:
        fa = self._adopt_foundation("fa.txt", "reality 1\nfoundation root-a\n")
        fb = self._adopt_foundation("fb.txt", f"reality 1\nfoundation child-b\nrests-on sha256 {fa}\n")
        fc = self._adopt_foundation("fc.txt", f"reality 1\nfoundation grand-c\nrests-on sha256 {fb}\n")
        _write(self.work / "t1.tsv", "id\tc\n1\tx\n")
        _write(self.work / "t2.tsv", "id\tc\n2\ty\n")
        _write(self.work / "t3.tsv", "id\tc\n3\tx\n")
        h1, h2, h3 = _sha256(self.work / "t1.tsv"), _sha256(self.work / "t2.tsv"), _sha256(self.work / "t3.tsv")
        self._tag("tg1.txt", h1, fc)
        self._tag("tg2.txt", h2, fa)
        self._tag("tg3.txt", h3, fa)

        w_text = f"reality 1\nquestion share-agrees\ntable sha256 {h1}\ntable sha256 {h2}\npredicate column-equals c x\n"
        _write(self.work / "w.txt", w_text)
        self.assertEqual(self.run_v2("propose", "ledger", "w.txt", "t1.tsv", "t2.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "w.txt", self.sign("w.txt", "reality-adopt-1"), KEY_ADOPT, "t1.tsv", "t2.tsv")[0], 9)
        wid = _sha256(self.work / "w.txt")

        _write(self.work / "u-both.txt", f"reality 1\nundermine\nfoundation sha256 {fa}\nwitness sha256 {wid}\n")
        rc_b, out_b = self.run_v2("undermine", "ledger", "u-both.txt",
                                  self.sign("u-both.txt", "reality-undermine-1"), KEY_UNDERMINE,
                                  "w.txt", "t1.tsv", "t2.tsv")
        self.assertEqual(rc_b, 3, out_b)
        self.assertIn("condition=both-sides", out_b)

        # Use an independent foundation fd tagged with t4/t5 so fa can be undermined cleanly.
        fd = self._adopt_foundation("fd.txt", "reality 1\nfoundation other-d\n")
        _write(self.work / "t4.tsv", "id\tc\n4\tx\n")
        _write(self.work / "t5.tsv", "id\tc\n5\ty\n")
        h4, h5 = _sha256(self.work / "t4.tsv"), _sha256(self.work / "t5.tsv")
        self._tag("tg4.txt", h4, fa)
        self._tag("tg5.txt", h5, fd)
        w_ok = f"reality 1\nquestion share-agrees\ntable sha256 {h4}\ntable sha256 {h5}\npredicate column-equals c x\n"
        _write(self.work / "w-ok.txt", w_ok)
        self.assertEqual(self.run_v2("propose", "ledger", "w-ok.txt", "t4.tsv", "t5.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "w-ok.txt", self.sign("w-ok.txt", "reality-adopt-1"), KEY_ADOPT, "t4.tsv", "t5.tsv")[0], 9)
        _write(self.work / "u-ok.txt", f"reality 1\nundermine\nfoundation sha256 {fa}\nwitness sha256 {_sha256(self.work / 'w-ok.txt')}\n")
        rc_u, out_u = self.run_v2("undermine", "ledger", "u-ok.txt",
                                  self.sign("u-ok.txt", "reality-undermine-1"), KEY_UNDERMINE,
                                  "w-ok.txt", "t4.tsv", "t5.tsv")
        self.assertEqual(rc_u, 11, out_u)
        rc_i, out_i = self.run_v2("impact", "ledger", fb)
        self.assertEqual(rc_i, 13, out_i)
        self.assertIn("undermined=yes", out_i)
        rc_g, out_g = self.run_v2("impact", "ledger", fc)
        self.assertEqual(rc_g, 13, out_g)
        self.assertIn("undermined=yes", out_g)

    def test_paired_mcnemar_on_swebench_outcomes(self) -> None:
        src = HERE / "cases" / "swebench-2026-dist" / "source"
        opus = json.loads((src / "20260217_mini-v2.0.0_claude-4-6-opus.json").read_text(encoding="utf-8"))
        gpt = json.loads((src / "20260217_mini-v2.0.0_gpt-5-2-high.json").read_text(encoding="utf-8"))
        ds = json.loads((src / "20260217_mini-v2.0.0_deepseek-3-2-high.json").read_text(encoding="utf-8"))
        keys = sorted(opus)
        self.assertEqual(len(keys), 500)
        a = tuple(1.0 if opus[k]["resolved"] else 0.0 for k in keys)
        b = tuple(1.0 if gpt[k]["resolved"] else 0.0 for k in keys)
        c = tuple(1.0 if ds[k]["resolved"] else 0.0 for k in keys)
        self.assertAlmostEqual(PR._mcnemar_exact_p_value(a, b), 0.1249, places=3)
        self.assertAlmostEqual(PR._mcnemar_exact_p_value(a, c), 0.0015, places=3)
        self.assertAlmostEqual(PR._mcnemar_exact_p_value(b, c), 0.0814, places=3)
        frame = PR.DistFrame("SWE", "samples", ("opus", "gpt", "deepseek"), "resolved", epsilon=1e-4, alpha=0.05)
        reading = PR.DistReading(frame, {"opus": a, "gpt": b, "deepseek": c})
        self.assertEqual(PR._eval_dist_probe(PR.PairedStatisticallyBeats("opus", "gpt"), reading), "TIE_IN_NOISE")
        self.assertEqual(PR._eval_dist_probe(PR.PairedStatisticallyBeats("opus", "deepseek"), reading), "A_BEATS_B")
        self.assertEqual(PR._eval_dist_probe(PR.PairedStatisticallyBeats("gpt", "deepseek"), reading), "TIE_IN_NOISE")

    def test_per_frame_epsilon_and_configurable_alpha_parse(self) -> None:
        proof = (
            "reality 2\ntransform-proof\n"
            f"source-foundation sha256 {'a' * 64}\n"
            f"target-foundation sha256 {'b' * 64}\n"
            f"source-table sha256 {'c' * 64}\n"
            f"target-table sha256 {'d' * 64}\n"
            "epsilon 1e-4 1e-6\n"
            "shift dist-log inverse dist-exp\n"
            "probe dist-mean-beats A B\n"
            "alpha 0.01\n"
        )
        parsed = R.parse_transform_proof(proof.encode("ascii"))
        self.assertEqual(parsed.epsilon, 1e-4)
        self.assertEqual(parsed.epsilon_target, 1e-6)
        self.assertEqual(parsed.alpha, 0.01)
        query = R.parse_probe_query(
            f"reality 2\nprobe-query\nfoundation sha256 {'a' * 64}\nprobe dist-paired-beats A B\nalpha 0.1\n".encode("ascii")
        )
        self.assertEqual(query.alpha, 0.1)
        self.assertIsInstance(query.probe, PR.PairedStatisticallyBeats)

    def test_env_hid_stutter_clock_cannot_manufacture_closed_future(self) -> None:
        sm_trace, _, _, _ = D2.simulate_world()
        stutter = tuple((t, ev, (t if t < 11 else 3), r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in sm_trace)
        reading = D2.AgentReading(D2.AgentFrame("S", "microstate"), stutter)
        with self.assertRaises(K.Refusal) as ctx:
            D2._eval_agent_probe(D2.HasOpenFuture(), reading)
        self.assertEqual(ctx.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

        custom = (
            (0, 0, 0, 0, 0, 0, 1),
            (1, 1, 1, 0, 0, 0, 1),
            (2, 0, 2, 0, 0, 0, 1),
            (3, 0, 3, 1, 0, 0, 1),
            (4, 0, 0, 0, 0, 0, 1),
        )
        custom_reading = D2.AgentReading(D2.AgentFrame("C", "microstate"), custom)
        with self.assertRaises(K.Refusal) as ctx2:
            D2._eval_agent_probe(D2.HasOpenFuture(), custom_reading)
        self.assertEqual(ctx2.exception.code, "REFUSED_DEGENERATE_GEOMETRY")

        official = D2.AgentReading(D2.AgentFrame("M", "microstate"), sm_trace)
        self.assertIs(D2._eval_agent_probe(D2.HasOpenFuture(), official), False)

        def _cli_verify(emb_rows: tuple, mic_rows: tuple, tag: str) -> tuple[int, str]:
            _write(self.work / f"emb-{tag}.tsv",
                   "t\tenv_vis\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in emb_rows) + "\n")
            _write(self.work / f"mic-{tag}.tsv",
                   "t\tenv_vis\tenv_hid\tr0\tr1\taction\treward\n" + "\n".join("\t".join(map(str, r)) for r in mic_rows) + "\n")
            proof = (
                "reality 2\ntransform-proof\n"
                f"source-foundation sha256 {'a' * 64}\n"
                f"target-foundation sha256 {'b' * 64}\n"
                f"source-table sha256 {_sha256(self.work / f'emb-{tag}.tsv')}\n"
                f"target-table sha256 {_sha256(self.work / f'mic-{tag}.tsv')}\n"
                "epsilon 1e-9\n"
                "shift embedded-projection discards env_hidden\n"
                "probe has-open-future\n"
            )
            _write(self.work / f"p-{tag}.txt", proof)
            return self.run_v2("verify-proof", f"p-{tag}.txt", f"emb-{tag}.tsv", f"mic-{tag}.tsv")

        emb_stutter = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in stutter)
        rc, out = _cli_verify(emb_stutter, stutter, "stutter")
        self.assertEqual(rc, 3, out)
        self.assertIn("condition=transform-refused", out)

        emb_custom = tuple((t, ev, r0, r1, act, rew) for t, ev, _eh, r0, r1, act, rew in custom)
        rc2, out2 = _cli_verify(emb_custom, custom, "custom")
        self.assertEqual(rc2, 3, out2)
        self.assertIn("condition=transform-refused", out2)

    def test_wildcard_principal_in_adopters_fails_closed(self) -> None:
        pub = (self.work / f"key_{KEY_FOUND}.pub").read_text(encoding="ascii").split()
        _write(self.work / "ledger" / "adopters",
               f'* namespaces="reality-foundation-1" {pub[0]} {pub[1]}\n')
        _write(self.work / "f-wild.txt", "reality 1\nfoundation wildcard-principal\n")
        rc, out = self.run_v2("adopt-foundation", "ledger", "f-wild.txt",
                              self.sign("f-wild.txt", "reality-foundation-1"), "NOT-THE-KEY-ID")
        self.assertEqual(rc, 6, out)
        self.assertEqual(out, "outcome=LEDGER-UNREADABLE condition=adopters-unpinned")

        _write(self.work / "ledger" / "adopters",
               f'ADV-?FOUND namespaces="reality-foundation-1" {pub[0]} {pub[1]}\n')
        rc2, out2 = self.run_v2("adopt-foundation", "ledger", "f-wild.txt",
                                self.sign("f-wild.txt", "reality-foundation-1"), KEY_FOUND)
        self.assertEqual(rc2, 6, out2)
        self.assertIn("condition=adopters-unpinned", out2)

    def test_check_probe_alpha_governs_dist_stat_beats(self) -> None:
        a = (3.509979081590607, 3.27242617038852, 4.681185852994114, 4.352627101274035, 1.3182009132941344, 1.6335013291342775, 2.7963964082191146, 2.2180696431928077, 2.769607126777328, 3.1347695050007363, 0.3698389380275673, 2.9673422953379522, 4.9388427621135325, 1.1092426264305943, 3.867317979867029, 1.6945847726533954, 3.6134461384778076, 4.769034715649796, 0.38325127547010673, 1.5332417970080947, 4.591900774291075, 0.6042586646915573, 3.9786512492475454, 0.4806413653487205, 1.1597304578992629, 4.270190706456612, 2.5610634106999277, 4.2968446850265405, 1.4859976861392767, 2.6698315260153893, 3.4821770390042377, 4.782397250525989, 3.351441220306912, 3.4319642419099576, 1.0903087105569726, 1.2658584429738966, 0.5728097415128145, 3.898899216108011, 1.2773401040215417, 1.1710814706212906, 0.7021562391951917, 2.5686697678958885, 4.932211038264623, 4.956489969727264, 0.5765639686353602, 2.5422337330391955, 0.9091389987760645, 0.8763792393772865, 3.0053050078101777, 0.6775933537117338, 2.5057722614950606, 2.0744778850374566, 0.6672311699293727, 4.992756516420368, 2.599364069120099, 4.901245900832063, 1.9201101806615268, 3.721053258855797, 3.978128591536947, 2.4335503387892126)
        b = (3.210742072918916, 2.6839398386237407, 4.154365271997623, 3.8304815531413787, 0.5017421948930378, 1.3113224266621033, 2.4837783697839853, 1.5682218726851154, 2.430605315450734, 2.4582009057232583, 0.05, 2.093825573086111, 4.124725691553444, 0.48823511534119923, 3.327430273560393, 1.1496616590499462, 2.9829959304426534, 4.1599278976192995, 0.05, 1.2228551001270946, 3.798656084418453, 0.20726512357586785, 3.5121012647520464, 0.05, 0.3628901753805269, 3.52012613700164, 2.014687500524759, 3.46968278588973, 0.9438739422958279, 1.9604778525906366, 3.1767668901022557, 4.460549905760759, 2.6746401194257294, 2.7145945121873813, 0.2946202757711534, 0.5985705959673325, 0.05, 3.2235900467477268, 0.940830665870465, 0.8689234336026765, 0.05, 1.726146497129227, 4.293857396498048, 4.391097033163431, 0.05, 2.0161099524827244, 0.617381275741615, 0.07082062051985497, 2.115586638966583, 0.14348601532892213, 2.111986735062719, 1.552500892092055, 0.28301481696672676, 4.467832812495638, 1.7881531134524267, 4.398450386240514, 1.3056541922050082, 3.4109285086025714, 3.4547661662168685, 1.7731934391875144)
        p = PR._welch_p_value(a, b)
        self.assertAlmostEqual(p, 0.0382, places=3)
        self.assertGreater(p, 0.01)
        self.assertLessEqual(p, 0.05)
        lin = [("A", v) for v in a] + [("B", v) for v in b]
        log = [(k, math.log(v)) for k, v in lin]
        _write(self.work / "lin.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.17g}" for k, v in lin) + "\n")
        _write(self.work / "log.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.17g}" for k, v in log) + "\n")
        hl, hg = _sha256(self.work / "lin.tsv"), _sha256(self.work / "log.tsv")
        fl = self._adopt_foundation("f-lin.txt", "reality 1\nfoundation alpha-lin\n")
        fg = self._adopt_foundation("f-log.txt", "reality 1\nfoundation alpha-log\n")
        self._tag("t-lin.txt", hl, fl)
        self._tag("t-log.txt", hg, fg)
        edge = (
            "reality 2\nshift-edge\n"
            f"source-foundation sha256 {fl}\n"
            f"target-foundation sha256 {fg}\n"
            f"source-table sha256 {hl}\n"
            f"target-table sha256 {hg}\n"
            "epsilon 1e-6\n"
            "shift dist-log inverse dist-exp\n"
        )
        _write(self.work / "s-alpha.txt", edge)
        rc, out = self.run_v2("adopt-shift", "ledger", "s-alpha.txt",
                              self.sign("s-alpha.txt", "reality-shift-1"), KEY_SHIFT, "lin.tsv", "log.tsv")
        self.assertEqual(rc, 9, out)

        _write(self.work / "pq05.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-stat-beats A B\nalpha 0.05\n")
        rc05, out05 = self.run_v2("check-probe", "ledger", "pq05.txt")
        _write(self.work / "pq01.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-stat-beats A B\nalpha 0.01\n")
        rc01, out01 = self.run_v2("check-probe", "ledger", "pq01.txt")
        self.assertNotEqual((rc05, out05), (rc01, out01))
        self.assertEqual(rc05, 16, out05)
        self.assertIn("outcome=INVARIANT-UNDER", out05)
        self.assertEqual(rc01, 14, out01)
        self.assertIn("outcome=FRAME-ARTIFACT", out01)

        _write(self.work / "pq-default.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-stat-beats A B\n")
        rc_d, out_d = self.run_v2("check-probe", "ledger", "pq-default.txt")
        self.assertEqual(rc_d, 16, out_d)

    def test_mcnemar_exact_survives_large_discordant_n(self) -> None:
        for n, n10, n01 in ((1024, 600, 424), (2000, 1100, 900), (1024, 512, 512)):
            a = tuple([1.0] * n10 + [0.0] * n01)
            b = tuple([0.0] * n10 + [1.0] * n01)
            p = PR._mcnemar_exact_p_value(a, b)
            self.assertTrue(math.isfinite(p))
            self.assertGreaterEqual(p, 0.0)
            self.assertLessEqual(p, 1.0)
        a_eq = tuple([1.0] * 512 + [0.0] * 512)
        b_eq = tuple([0.0] * 512 + [1.0] * 512)
        self.assertEqual(PR._mcnemar_exact_p_value(a_eq, b_eq), 1.0)
        a_small = tuple([1.0] + [0.0] * 9)
        b_small = tuple([0.0] + [1.0] * 9)
        self.assertAlmostEqual(PR._mcnemar_exact_p_value(a_small, b_small), 2.0 * 11 / 1024, places=12)

    def test_wasserstein_two_sample_band_accepts_true_generator(self) -> None:
        obs = PR._det_noisy_samples(0.50, 0.35, 5000)
        cand = PR._det_noisy_samples(0.50, 0.35, 50)
        self.assertAlmostEqual(PR._wasserstein_1d(cand, obs), 0.0140, places=4)
        eng = PR.DistEngine()
        f_obs = PR.DistFrame("Obs", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
        f_a = PR.DistFrame("True_A", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
        f_b = PR.DistFrame("True_B", "samples", ("Y",), "prob", epsilon=0.005, alpha=0.05)
        for fr, samples in ((f_obs, obs), (f_a, cand), (f_b, cand)):
            eng.register_frame(fr)
            eng.add_reading(PR.DistReading(fr, {"Y": samples}))
        eng.register_projection(PR.DistProjection("P_A", "True_A", "Obs", PR.SamplingNoiseProjOp(), discards=("noise",)))
        eng.register_projection(PR.DistProjection("P_B", "True_B", "Obs", PR.SamplingNoiseProjOp(), discards=("noise",)))
        verdict = eng.compare_models_at("Obs", ("True_A", "True_B"))
        self.assertEqual(verdict.kind, "UNDERDETERMINED")
        self.assertEqual(set(verdict.fields["passing_models"]), {"True_A", "True_B"})

        tight = (49.0, 49.5, 50.0, 50.5, 51.0) * 4
        bimodal = (0.0, 0.0, 50.0, 100.0, 100.0) * 4
        eng_b = PR.DistEngine()
        fo = PR.DistFrame("ObsB", "samples", ("Score",), "pts", epsilon=1e-6, alpha=0.05)
        ft = PR.DistFrame("Tight", "samples", ("Score",), "pts", epsilon=1e-6, alpha=0.05)
        fb = PR.DistFrame("Bimodal", "samples", ("Score",), "pts", epsilon=1e-6, alpha=0.05)
        for fr, samples in ((fo, tight), (ft, tight), (fb, bimodal)):
            eng_b.register_frame(fr)
            eng_b.add_reading(PR.DistReading(fr, {"Score": samples}))
        eng_b.register_projection(PR.DistProjection("P_T", "Tight", "ObsB", PR.SamplingNoiseProjOp(), discards=("noise",)))
        eng_b.register_projection(PR.DistProjection("P_M", "Bimodal", "ObsB", PR.SamplingNoiseProjOp(), discards=("noise",)))
        rejected = eng_b.compare_models_at("ObsB", ("Tight", "Bimodal"))
        self.assertEqual(rejected.kind, "UNCONTESTED")
        self.assertEqual(rejected.fields["sole_passing_model"], "Tight")
        only_bimodal = eng_b.compare_models_at("ObsB", ("Bimodal",))
        self.assertEqual(only_bimodal.kind, "PROJECTION_FAILED")

    def test_hash_chain_detects_naive_edits_not_writer_rehash_or_tail_truncation(self) -> None:
        fid = self._adopt_foundation("f1.txt", "reality 1\nfoundation chain-tail-a\n")
        fid2 = self._adopt_foundation("f2.txt", "reality 1\nfoundation chain-tail-b\n")
        lines = self._log_lines()
        self.assertEqual(len(lines), 2)
        log_path = self.work / "ledger" / "log"

        log_path.write_text(lines[0] + "\n", encoding="utf-8")
        rc_tail, out_tail = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc_tail, 13, out_tail)
        rc_gone, out_gone = self.run_v2("impact", "ledger", fid2)
        self.assertEqual(rc_gone, 3, out_gone)
        self.assertIn("condition=foundation-not-adopted", out_gone)
        self.assertNotIn("hash-chain-broken", out_gone)

        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        edited = json.loads(lines[0])
        edited["foundation"] = edited["foundation"] + " "
        log_path.write_text(json.dumps(edited, sort_keys=True, separators=(",", ":")) + "\n" + lines[1] + "\n", encoding="utf-8")
        rc_naive, out_naive = self.run_v2("impact", "ledger", fid)
        self.assertEqual(rc_naive, 6, out_naive)
        self.assertIn("condition=hash-chain-broken", out_naive)

        first = json.loads(lines[0])
        second = json.loads(lines[1])
        second["prev_hash"] = first["entry_hash"]
        second["entry_hash"] = R._entry_hash(second)
        # Writer with log access can drop the first line and rehash the remainder from genesis.
        rebuilt = dict(second)
        rebuilt["prev_hash"] = R.GENESIS_HASH
        rebuilt["entry_hash"] = R._entry_hash(rebuilt)
        log_path.write_text(json.dumps(rebuilt, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
        rc_rehash, out_rehash = self.run_v2("impact", "ledger", fid2)
        self.assertEqual(rc_rehash, 13, out_rehash)
        self.assertNotIn("hash-chain-broken", out_rehash)

    def test_concurrent_adopt_shift_does_not_brick_ledger(self) -> None:
        lin = "entity\tsample\n" + "\n".join(f"A\t{10 + i}\nB\t{5 + i}" for i in range(8)) + "\n"
        logt = "entity\tsample\n" + "\n".join(
            f"A\t{math.log(10 + i):.17g}\nB\t{math.log(5 + i):.17g}" for i in range(8)
        ) + "\n"
        _write(self.work / "lin.tsv", lin)
        _write(self.work / "log.tsv", logt)
        hl, hg = _sha256(self.work / "lin.tsv"), _sha256(self.work / "log.tsv")
        fl = self._adopt_foundation("f-lin.txt", "reality 1\nfoundation race-lin\n")
        fg = self._adopt_foundation("f-log.txt", "reality 1\nfoundation race-log\n")
        self._tag("t-lin.txt", hl, fl)
        self._tag("t-log.txt", hg, fg)
        _write(self.work / "s-race.txt",
               "reality 2\nshift-edge\n"
               f"source-foundation sha256 {fl}\n"
               f"target-foundation sha256 {fg}\n"
               f"source-table sha256 {hl}\n"
               f"target-table sha256 {hg}\n"
               "epsilon 1e-6\n"
               "shift dist-log inverse dist-exp\n")
        sig = self.sign("s-race.txt", "reality-shift-1")
        procs = [
            subprocess.Popen(
                [sys.executable, str(V2), "adopt-shift", "ledger", "s-race.txt", sig, KEY_SHIFT, "lin.tsv", "log.tsv"],
                cwd=self.work, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            for _ in range(2)
        ]
        results = []
        for proc in procs:
            out, _ = proc.communicate()
            results.append((proc.returncode, out.decode("ascii", "replace")))
        self.assertEqual(sum(1 for rc, _ in results if rc == 9), 1, results)
        self.assertEqual(sum(1 for rc, _ in results if rc != 9), 1, results)
        _write(self.work / "pq-race.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-median-beats A B\n")
        rc_p, out_p = self.run_v2("check-probe", "ledger", "pq-race.txt")
        self.assertEqual(rc_p, 16, out_p)
        rc_i, out_i = self.run_v2("impact", "ledger", fl)
        self.assertEqual(rc_i, 13, out_i)
        kinds = [json.loads(ln)["kind"] for ln in self._log_lines()]
        self.assertEqual(kinds.count("shift-adoption"), 1)

    def test_v1_undermine_surfaces_in_check_probe(self) -> None:
        lin = "entity\tsample\n" + "\n".join(f"A\t{10 + i}\nB\t{5 + i}" for i in range(8)) + "\n"
        logt = "entity\tsample\n" + "\n".join(
            f"A\t{math.log(10 + i):.17g}\nB\t{math.log(5 + i):.17g}" for i in range(8)
        ) + "\n"
        _write(self.work / "lin.tsv", lin)
        _write(self.work / "log.tsv", logt)
        hl, hg = _sha256(self.work / "lin.tsv"), _sha256(self.work / "log.tsv")
        fl = self._adopt_foundation("f-lin.txt", "reality 1\nfoundation under-lin\n")
        fg = self._adopt_foundation("f-log.txt", "reality 1\nfoundation under-log\n")
        fo = self._adopt_foundation("f-oth.txt", "reality 1\nfoundation under-other\n")
        self._tag("t-lin.txt", hl, fl)
        self._tag("t-log.txt", hg, fg)
        _write(self.work / "s-u.txt",
               "reality 2\nshift-edge\n"
               f"source-foundation sha256 {fl}\n"
               f"target-foundation sha256 {fg}\n"
               f"source-table sha256 {hl}\n"
               f"target-table sha256 {hg}\n"
               "epsilon 1e-6\n"
               "shift dist-log inverse dist-exp\n")
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-u.txt",
                                     self.sign("s-u.txt", "reality-shift-1"), KEY_SHIFT, "lin.tsv", "log.tsv")[0], 9)
        _write(self.work / "pq-u.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-median-beats A B\n")
        self.assertEqual(self.run_v2("check-probe", "ledger", "pq-u.txt")[0], 16)
        _write(self.work / "w1.tsv", "id\tc\n1\tx\n")
        _write(self.work / "w2.tsv", "id\tc\n2\ty\n")
        h1, h2 = _sha256(self.work / "w1.tsv"), _sha256(self.work / "w2.tsv")
        self._tag("tw1.txt", h1, fl)
        self._tag("tw2.txt", h2, fo)
        w = f"reality 1\nquestion share-agrees\ntable sha256 {h1}\ntable sha256 {h2}\npredicate column-equals c x\n"
        _write(self.work / "w.txt", w)
        self.assertEqual(self.run_v2("propose", "ledger", "w.txt", "w1.tsv", "w2.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "w.txt", self.sign("w.txt", "reality-adopt-1"),
                                     KEY_ADOPT, "w1.tsv", "w2.tsv")[0], 9)
        _write(self.work / "u.txt",
               f"reality 1\nundermine\nfoundation sha256 {fl}\nwitness sha256 {_sha256(self.work / 'w.txt')}\n")
        rc_u, out_u = self.run_v2("undermine", "ledger", "u.txt",
                                  self.sign("u.txt", "reality-undermine-1"), KEY_UNDERMINE, "w.txt", "w1.tsv", "w2.tsv")
        self.assertEqual(rc_u, 11, out_u)
        rc_p, out_p = self.run_v2("check-probe", "ledger", "pq-u.txt")
        self.assertEqual(rc_p, 11, out_p)
        self.assertIn("outcome=UNDERMINED", out_p)
        self.assertNotIn("INVARIANT-UNDER", out_p)

    def test_demotion_keys_canonical_probe_and_alpha(self) -> None:
        a = (3.509979081590607, 3.27242617038852, 4.681185852994114, 4.352627101274035, 1.3182009132941344, 1.6335013291342775, 2.7963964082191146, 2.2180696431928077, 2.769607126777328, 3.1347695050007363, 0.3698389380275673, 2.9673422953379522, 4.9388427621135325, 1.1092426264305943, 3.867317979867029, 1.6945847726533954, 3.6134461384778076, 4.769034715649796, 0.38325127547010673, 1.5332417970080947, 4.591900774291075, 0.6042586646915573, 3.9786512492475454, 0.4806413653487205, 1.1597304578992629, 4.270190706456612, 2.5610634106999277, 4.2968446850265405, 1.4859976861392767, 2.6698315260153893, 3.4821770390042377, 4.782397250525989, 3.351441220306912, 3.4319642419099576, 1.0903087105569726, 1.2658584429738966, 0.5728097415128145, 3.898899216108011, 1.2773401040215417, 1.1710814706212906, 0.7021562391951917, 2.5686697678958885, 4.932211038264623, 4.956489969727264, 0.5765639686353602, 2.5422337330391955, 0.9091389987760645, 0.8763792393772865, 3.0053050078101777, 0.6775933537117338, 2.5057722614950606, 2.0744778850374566, 0.6672311699293727, 4.992756516420368, 2.599364069120099, 4.901245900832063, 1.9201101806615268, 3.721053258855797, 3.978128591536947, 2.4335503387892126)
        b = (3.210742072918916, 2.6839398386237407, 4.154365271997623, 3.8304815531413787, 0.5017421948930378, 1.3113224266621033, 2.4837783697839853, 1.5682218726851154, 2.430605315450734, 2.4582009057232583, 0.05, 2.093825573086111, 4.124725691553444, 0.48823511534119923, 3.327430273560393, 1.1496616590499462, 2.9829959304426534, 4.1599278976192995, 0.05, 1.2228551001270946, 3.798656084418453, 0.20726512357586785, 3.5121012647520464, 0.05, 0.3628901753805269, 3.52012613700164, 2.014687500524759, 3.46968278588973, 0.9438739422958279, 1.9604778525906366, 3.1767668901022557, 4.460549905760759, 2.6746401194257294, 2.7145945121873813, 0.2946202757711534, 0.5985705959673325, 0.05, 3.2235900467477268, 0.940830665870465, 0.8689234336026765, 0.05, 1.726146497129227, 4.293857396498048, 4.391097033163431, 0.05, 2.0161099524827244, 0.617381275741615, 0.07082062051985497, 2.115586638966583, 0.14348601532892213, 2.111986735062719, 1.552500892092055, 0.28301481696672676, 4.467832812495638, 1.7881531134524267, 4.398450386240514, 1.3056541922050082, 3.4109285086025714, 3.4547661662168685, 1.7731934391875144)
        lin = [("A", v) for v in a] + [("B", v) for v in b]
        log = [(k, math.log(v)) for k, v in lin]
        _write(self.work / "lin.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.17g}" for k, v in lin) + "\n")
        _write(self.work / "log.tsv", "entity\tsample\n" + "\n".join(f"{k}\t{v:.17g}" for k, v in log) + "\n")
        hl, hg = _sha256(self.work / "lin.tsv"), _sha256(self.work / "log.tsv")
        fl = self._adopt_foundation("f-lin.txt", "reality 1\nfoundation alpha-lin\n")
        fg = self._adopt_foundation("f-log.txt", "reality 1\nfoundation alpha-log\n")
        self._tag("t-lin.txt", hl, fl)
        self._tag("t-log.txt", hg, fg)
        _write(self.work / "s-alpha.txt",
               "reality 2\nshift-edge\n"
               f"source-foundation sha256 {fl}\n"
               f"target-foundation sha256 {fg}\n"
               f"source-table sha256 {hl}\n"
               f"target-table sha256 {hg}\n"
               "epsilon 1e-6\n"
               "shift dist-log inverse dist-exp\n")
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-alpha.txt",
                                     self.sign("s-alpha.txt", "reality-shift-1"), KEY_SHIFT, "lin.tsv", "log.tsv")[0], 9)
        proof = (
            "reality 2\ntransform-proof\n"
            f"source-foundation sha256 {fl}\n"
            f"target-foundation sha256 {fg}\n"
            f"source-table sha256 {hl}\n"
            f"target-table sha256 {hg}\n"
            "epsilon 1e-6\n"
            "shift dist-log inverse dist-exp\n"
            "probe dist-stat-beats A B\n"
            "alpha 0.01\n"
        )
        _write(self.work / "p-alpha01.txt", proof)
        rc_d, out_d = self.run_v2("undermine-transform", "ledger", "p-alpha01.txt",
                                  self.sign("p-alpha01.txt", "reality-transform-1"), KEY_TRANSFORM, "lin.tsv", "log.tsv")
        self.assertEqual(rc_d, 19, out_d)
        _write(self.work / "pq01.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-stat-beats A B\nalpha 0.01\n")
        _write(self.work / "pq05.txt",
               f"reality 2\nprobe-query\nfoundation sha256 {fl}\nprobe dist-stat-beats A B\nalpha 0.05\n")
        rc01, out01 = self.run_v2("check-probe", "ledger", "pq01.txt")
        rc05, out05 = self.run_v2("check-probe", "ledger", "pq05.txt")
        self.assertEqual(rc01, 19, out01)
        self.assertIn("outcome=VALID-LOCAL-ONLY", out01)
        self.assertEqual(rc05, 16, out05)
        self.assertIn("outcome=INVARIANT-UNDER", out05)

        _write(self.work / "exs.tsv", "x\n-0.5\n-0.2\n")
        _write(self.work / "ext.tsv", "x\n0.5\n0.8\n")
        hs, ht = _sha256(self.work / "exs.tsv"), _sha256(self.work / "ext.tsv")
        fes = self._adopt_foundation("fes.txt", "reality 1\nfoundation expr-s\n")
        fet = self._adopt_foundation("fet.txt", "reality 1\nfoundation expr-t\n")
        self._tag("tes.txt", hs, fes)
        self._tag("tet.txt", ht, fet)
        _write(self.work / "s-ex.txt",
               "reality 2\nshift-edge\n"
               f"source-foundation sha256 {fes}\n"
               f"target-foundation sha256 {fet}\n"
               f"source-table sha256 {hs}\n"
               f"target-table sha256 {ht}\n"
               "epsilon 1e-9\n"
               "shift expr-map x=add(x,1) inverse x=add(x,-1)\n")
        self.assertEqual(self.run_v2("adopt-shift", "ledger", "s-ex.txt",
                                     self.sign("s-ex.txt", "reality-shift-1"), KEY_SHIFT, "exs.tsv", "ext.tsv")[0], 9)
        _write(self.work / "p-ex.txt",
               "reality 2\ntransform-proof\n"
               f"source-foundation sha256 {fes}\n"
               f"target-foundation sha256 {fet}\n"
               f"source-table sha256 {hs}\n"
               f"target-table sha256 {ht}\n"
               "epsilon 1e-9\n"
               "shift expr-map x=add(x,1) inverse x=add(x,-1)\n"
               "probe expr all_le 0 x\n")
        rc_e, out_e = self.run_v2("undermine-transform", "ledger", "p-ex.txt",
                                  self.sign("p-ex.txt", "reality-transform-1"), KEY_TRANSFORM, "exs.tsv", "ext.tsv")
        self.assertEqual(rc_e, 19, out_e)
        _write(self.work / "pq0.txt", f"reality 2\nprobe-query\nfoundation sha256 {fes}\nprobe expr all_le 0 x\n")
        _write(self.work / "pq00.txt", f"reality 2\nprobe-query\nfoundation sha256 {fes}\nprobe expr all_le 0.0 x\n")
        rc0, out0 = self.run_v2("check-probe", "ledger", "pq0.txt")
        rc00, out00 = self.run_v2("check-probe", "ledger", "pq00.txt")
        self.assertEqual(rc0, 19, out0)
        self.assertEqual(rc00, 19, out00)

    def test_asymmetric_epsilon_cannot_manufacture_frame_artifact(self) -> None:
        a = (1.02, 1.03, 1.04, 1.05)
        b = (0.99, 1.00, 1.01, 1.015)
        _write(self.work / "lin.tsv",
               "entity\tsample\n" + "\n".join([f"A\t{v}" for v in a] + [f"B\t{v}" for v in b]) + "\n")
        _write(self.work / "log.tsv",
               "entity\tsample\n" + "\n".join(
                   [f"A\t{math.log(v):.17g}" for v in a] + [f"B\t{math.log(v):.17g}" for v in b]
               ) + "\n")
        hl, hg = _sha256(self.work / "lin.tsv"), _sha256(self.work / "log.tsv")
        fa, fb = "a" * 64, "b" * 64
        _write(self.work / "p-med-sym.txt",
               "reality 2\ntransform-proof\n"
               f"source-foundation sha256 {fa}\n"
               f"target-foundation sha256 {fb}\n"
               f"source-table sha256 {hl}\n"
               f"target-table sha256 {hg}\n"
               "epsilon 0.005\n"
               "shift dist-log inverse dist-exp\n"
               "probe dist-median-beats A B\n")
        rc_sym, out_sym = self.run_v2("verify-proof", "p-med-sym.txt", "lin.tsv", "log.tsv")
        self.assertEqual(rc_sym, 3, out_sym)
        self.assertIn("condition=probe-is-invariant", out_sym)
        _write(self.work / "p-med-asym.txt",
               "reality 2\ntransform-proof\n"
               f"source-foundation sha256 {fa}\n"
               f"target-foundation sha256 {fb}\n"
               f"source-table sha256 {hl}\n"
               f"target-table sha256 {hg}\n"
               "epsilon 0.005 0.05\n"
               "shift dist-log inverse dist-exp\n"
               "probe dist-median-beats A B\n")
        rc_med, out_med = self.run_v2("verify-proof", "p-med-asym.txt", "lin.tsv", "log.tsv")
        self.assertNotEqual(rc_med, 14, out_med)
        self.assertEqual(rc_med, 3, out_med)
        self.assertIn("condition=bad-epsilon", out_med)

        _write(self.work / "e1.tsv", "entity\tscore\nWin\t10\nLose\t9\nX\t1\n")
        _write(self.work / "e2.tsv", "entity\tscore\nWin\t10\nLose\t9\nX\t2\n")
        he1, he2 = _sha256(self.work / "e1.tsv"), _sha256(self.work / "e2.tsv")
        _write(self.work / "p-mb-asym.txt",
               "reality 2\ntransform-proof\n"
               f"source-foundation sha256 {fa}\n"
               f"target-foundation sha256 {fb}\n"
               f"source-table sha256 {he1}\n"
               f"target-table sha256 {he2}\n"
               "epsilon 0.5 100.0\n"
               "shift equivalence-span discards-source x discards-target y\n"
               "probe model-beats Win Lose\n")
        rc_mb, out_mb = self.run_v2("verify-proof", "p-mb-asym.txt", "e1.tsv", "e2.tsv")
        self.assertNotEqual(rc_mb, 14, out_mb)
        self.assertEqual(rc_mb, 3, out_mb)
        self.assertIn("condition=bad-epsilon", out_mb)

    def test_atan2_origin_is_guarded(self) -> None:
        fr = F.Frame("K", "kinematic", ("Mars",), ("unit", "unit/t"), 1e-9)
        rd = F.Reading(fr, (0.0, 1.0), {"Mars": ((0.0, 0.0, 0.0, 0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0, 0.0, 0.0))})
        with self.assertRaises(K.Refusal) as ctx:
            F._eval_probe(F.HasRetrograde("Mars"), rd)
        self.assertEqual(ctx.exception.code, "REFUSED_DEGENERATE_GEOMETRY")


    def _undermine_foundation(self, target: str, other: str, suffix: str) -> None:
        _write(self.work / f"w1-{suffix}.tsv", "id\tc\n1\tx\n")
        _write(self.work / f"w2-{suffix}.tsv", "id\tc\n2\ty\n")
        h1 = _sha256(self.work / f"w1-{suffix}.tsv")
        h2 = _sha256(self.work / f"w2-{suffix}.tsv")
        self._tag(f"tw1-{suffix}.txt", h1, target)
        self._tag(f"tw2-{suffix}.txt", h2, other)
        w = f"reality 1\nquestion share-agrees\ntable sha256 {h1}\ntable sha256 {h2}\npredicate column-equals c x\n"
        _write(self.work / f"w-{suffix}.txt", w)
        self.assertEqual(self.run_v2("propose", "ledger", f"w-{suffix}.txt", f"w1-{suffix}.tsv", f"w2-{suffix}.tsv")[0], 8)
        self.assertEqual(
            self.run_v2(
                "adopt", "ledger", f"w-{suffix}.txt", self.sign(f"w-{suffix}.txt", "reality-adopt-1"),
                KEY_ADOPT, f"w1-{suffix}.tsv", f"w2-{suffix}.tsv",
            )[0],
            9,
        )
        _write(
            self.work / f"u-{suffix}.txt",
            f"reality 1\nundermine\nfoundation sha256 {target}\nwitness sha256 {_sha256(self.work / f'w-{suffix}.txt')}\n",
        )
        rc_u, out_u = self.run_v2(
            "undermine", "ledger", f"u-{suffix}.txt",
            self.sign(f"u-{suffix}.txt", "reality-undermine-1"), KEY_UNDERMINE,
            f"w-{suffix}.txt", f"w1-{suffix}.tsv", f"w2-{suffix}.tsv",
        )
        self.assertEqual(rc_u, 11, out_u)

    def test_check_probe_catches_transitive_undermining(self) -> None:
        _write(self.work / "tb.tsv", "x\n1.0\n2.0\n")
        _write(self.work / "tc.tsv", "x\n2.0\n3.0\n")
        hb, hc = _sha256(self.work / "tb.tsv"), _sha256(self.work / "tc.tsv")
        fa = self._adopt_foundation("fa.txt", "reality 1\nfoundation trans-root-a\n")
        fb = self._adopt_foundation("fb.txt", f"reality 1\nfoundation trans-child-b\nrests-on sha256 {fa}\n")
        fc = self._adopt_foundation("fc.txt", "reality 1\nfoundation trans-healthy-c\n")
        fo = self._adopt_foundation("fo.txt", "reality 1\nfoundation trans-other-o\n")
        self._tag("tgb.txt", hb, fb)
        self._tag("tgc.txt", hc, fc)
        _write(
            self.work / "s-bc.txt",
            "reality 2\nshift-edge\n"
            f"source-foundation sha256 {fb}\n"
            f"target-foundation sha256 {fc}\n"
            f"source-table sha256 {hb}\n"
            f"target-table sha256 {hc}\n"
            "epsilon 1e-9\n"
            "shift expr-map x=add(x,1) inverse x=add(x,-1)\n",
        )
        self.assertEqual(
            self.run_v2("adopt-shift", "ledger", "s-bc.txt", self.sign("s-bc.txt", "reality-shift-1"), KEY_SHIFT, "tb.tsv", "tc.tsv")[0],
            9,
        )
        _write(self.work / "pq-b.txt", f"reality 2\nprobe-query\nfoundation sha256 {fb}\nprobe expr all_le 10 x\n")
        rc_before, out_before = self.run_v2("check-probe", "ledger", "pq-b.txt")
        self.assertEqual(rc_before, 16, out_before)
        self.assertIn("outcome=INVARIANT-UNDER", out_before)

        self._undermine_foundation(fa, fo, "trans")
        rc_after, out_after = self.run_v2("check-probe", "ledger", "pq-b.txt")
        self.assertEqual(rc_after, 11, out_after)
        self.assertIn("outcome=UNDERMINED", out_after)
        self.assertIn(f"foundation={fb}", out_after)

    def test_check_probe_does_not_route_through_undermined_foundation(self) -> None:
        _write(self.work / "tc.tsv", "x\n1.0\n2.0\n")
        _write(self.work / "tx.tsv", "x\n2.0\n3.0\n")
        _write(self.work / "td.tsv", "x\n3.0\n4.0\n")
        hc, hx, hd = _sha256(self.work / "tc.tsv"), _sha256(self.work / "tx.tsv"), _sha256(self.work / "td.tsv")
        fr = self._adopt_foundation("fr.txt", "reality 1\nfoundation bridge-root-r\n")
        fx = self._adopt_foundation("fx.txt", f"reality 1\nfoundation bridge-mid-x\nrests-on sha256 {fr}\n")
        fc = self._adopt_foundation("fc.txt", "reality 1\nfoundation bridge-left-c\n")
        fd = self._adopt_foundation("fd.txt", "reality 1\nfoundation bridge-right-d\n")
        fo = self._adopt_foundation("fo.txt", "reality 1\nfoundation bridge-other-o\n")
        self._tag("tgc.txt", hc, fc)
        self._tag("tgx.txt", hx, fx)
        self._tag("tgd.txt", hd, fd)
        for name, sf, tf, sh, th, sfile, tfile in (
            ("s-cx.txt", fc, fx, hc, hx, "tc.tsv", "tx.tsv"),
            ("s-xd.txt", fx, fd, hx, hd, "tx.tsv", "td.tsv"),
        ):
            _write(
                self.work / name,
                "reality 2\nshift-edge\n"
                f"source-foundation sha256 {sf}\n"
                f"target-foundation sha256 {tf}\n"
                f"source-table sha256 {sh}\n"
                f"target-table sha256 {th}\n"
                "epsilon 1e-9\n"
                "shift expr-map x=add(x,1) inverse x=add(x,-1)\n",
            )
            self.assertEqual(
                self.run_v2("adopt-shift", "ledger", name, self.sign(name, "reality-shift-1"), KEY_SHIFT, sfile, tfile)[0],
                9,
            )

        _write(self.work / "pq-c.txt", f"reality 2\nprobe-query\nfoundation sha256 {fc}\nprobe expr all_le 10 x\n")
        rc_before, out_before = self.run_v2("check-probe", "ledger", "pq-c.txt")
        self.assertEqual(rc_before, 16, out_before)
        self.assertIn("frames=3 transforms=2", out_before)

        self._undermine_foundation(fr, fo, "bridge")
        rc_after, out_after = self.run_v2("check-probe", "ledger", "pq-c.txt")
        self.assertEqual(rc_after, 15, out_after)
        self.assertIn("outcome=UNCONTESTED", out_after)
        self.assertNotIn("INVARIANT-UNDER", out_after)

        _write(self.work / "pq-x.txt", f"reality 2\nprobe-query\nfoundation sha256 {fx}\nprobe expr all_le 10 x\n")
        rc_x, out_x = self.run_v2("check-probe", "ledger", "pq-x.txt")
        self.assertEqual(rc_x, 11, out_x)
        self.assertIn("outcome=UNDERMINED", out_x)

    def test_corrupted_blob_on_undermined_shift_still_fails_closed(self) -> None:
        _write(self.work / "tc.tsv", "x\n1.0\n2.0\n")
        _write(self.work / "tx.tsv", "x\n2.0\n3.0\n")
        hc, hx = _sha256(self.work / "tc.tsv"), _sha256(self.work / "tx.tsv")
        fx = self._adopt_foundation("fx.txt", "reality 1\nfoundation blob-dead-x\n")
        fc = self._adopt_foundation("fc.txt", "reality 1\nfoundation blob-live-c\n")
        fo = self._adopt_foundation("fo.txt", "reality 1\nfoundation blob-other-o\n")
        self._tag("tgc.txt", hc, fc)
        self._tag("tgx.txt", hx, fx)
        _write(
            self.work / "s-cx.txt",
            "reality 2\nshift-edge\n"
            f"source-foundation sha256 {fc}\n"
            f"target-foundation sha256 {fx}\n"
            f"source-table sha256 {hc}\n"
            f"target-table sha256 {hx}\n"
            "epsilon 1e-9\n"
            "shift expr-map x=add(x,1) inverse x=add(x,-1)\n",
        )
        self.assertEqual(
            self.run_v2("adopt-shift", "ledger", "s-cx.txt", self.sign("s-cx.txt", "reality-shift-1"), KEY_SHIFT, "tc.tsv", "tx.tsv")[0],
            9,
        )
        self._undermine_foundation(fx, fo, "blob")
        (self.work / "ledger" / "blobs" / hx).write_bytes(b"corrupted-blob-bytes\n")
        _write(self.work / "pq-c.txt", f"reality 2\nprobe-query\nfoundation sha256 {fc}\nprobe expr all_le 10 x\n")
        rc, out = self.run_v2("check-probe", "ledger", "pq-c.txt")
        self.assertEqual(rc, 6, out)
        self.assertIn("outcome=LEDGER-UNREADABLE", out)
        self.assertIn("condition=blob-unreadable", out)

    def test_parse_model_comparison_refuses_second_epsilon(self) -> None:
        raw = (
            f"reality 2\nmodel-comparison\nobserved-table sha256 {'a' * 64}\n"
            "epsilon 0.5 0.6\nprojection external-io discards x\n"
            f"candidate-table sha256 {'b' * 64}\n"
        ).encode("ascii")
        with self.assertRaises(R.Refusal) as ctx:
            R.parse_model_comparison(raw)
        self.assertEqual(ctx.exception.slots["condition"], "bad-epsilon")
        self.assertEqual(ctx.exception.slots["line"], 4)

    def test_check_replays_ledger_when_referenced_files_are_missing(self) -> None:
        _write(self.work / "t.tsv", "id\tc\n1\tx\n")
        h = _sha256(self.work / "t.tsv")
        fid = self._adopt_foundation("f.txt", "reality 1\nfoundation check-missing\n")
        self._tag("tg.txt", h, fid)
        _write(
            self.work / "q.txt",
            f"reality 1\nquestion share-at-least\ntable sha256 {h}\npredicate column-equals c x\nat-least 1 of 1\n",
        )
        self.assertEqual(self.run_v2("propose", "ledger", "q.txt", "t.tsv")[0], 8)
        self.assertEqual(self.run_v2("adopt", "ledger", "q.txt", self.sign("q.txt", "reality-adopt-1"), KEY_ADOPT, "t.tsv")[0], 9)
        rc_ok, out_ok = self.run_v2("check", "ledger", "q.txt", "missing.tsv")
        self.assertEqual(rc_ok, 2, out_ok)
        self.assertIn("outcome=NOT-CHECKED", out_ok)
        self._undermine_foundation(fid, self._adopt_foundation("fo.txt", "reality 1\nfoundation check-other\n"), "miss")
        blob = next((self.work / "ledger" / "blobs").iterdir())
        blob.unlink()
        rc_bad, out_bad = self.run_v2("check", "ledger", "q.txt", "missing.tsv")
        self.assertEqual(rc_bad, 6, out_bad)
        self.assertIn("outcome=LEDGER-UNREADABLE", out_bad)
        self.assertIn("condition=blob-unreadable", out_bad)

if __name__ == "__main__":
    unittest.main()
