# tests/test_replay.py
#
# P24 step 1 (2026-12-02): `build --dump-raw`, `scanquorum replay`, atomic
# output writes and the per-stage progress estimate.
#
# Stand-in OCR engines only: needs pymupdf and nothing else (numpy for the one
# adapter test, which skips without it). Each test is aimed at a mistake this
# project has already made once:
#   * An identity check that passed on inputs where only the easy path ran.
#     The fixture below reaches VOTE, SEP, LEX, MEDOID_FLAG, DISPUTED, ONLY_ONE,
#     ONLY_ONE|NO_OCR, ONLY_ONE|OCR_BLIND, |NO_LAYER on a mixed page and on a pure
#     scan, a rotated page, a missing engine and an adapter that raises -- and the
#     test PRINTS which branches ran before it trusts "identical".
#   * "Refused before the expensive step" tested only where that step could not
#     start (0.3.0). The --dump-raw refusal is tested with engines that WOULD run,
#     and asserts they did not.
#   * "replay runs no OCR" is checked in a fresh process where rapidocr,
#     onnxruntime and every scanquorum.engines module are blocked and Tesseract is
#     a stub that leaves a mark when called -- with a negative control proving both
#     tripwires fire when something does reach them.
import io
import os
import sys
import enum
import json
import types
import hashlib
import pathlib
import tempfile
import unittest
import contextlib
import subprocess
import collections
import importlib.abc
import importlib.machinery
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUTS = (".md", ".unconfirmed.json", ".evidence.json")
LEXICON = {"loss": 9}
LINES0 = ["Filed on 12-869 and the loss was noted",      # SEP (12869), LEX (loss)
          "Signed by Albert with beta mark",              # MEDOID_FLAG (Albert), ONLY_ONE (beta)
          "Witness Smith attested",                       # DISPUTED (Smith)
          "This line is invisible to every engine",       # ONLY_ONE|OCR_BLIND
          "Plain words that all agree here"]              # VOTE
STAMP = ("STAMPED BODY TEXT", [72.0, 600.0, 300.0, 614.0])       # page 0: a MIXED page
PURE = ("PURE SCAN LINE ONE", [72.0, 100.0, 320.0, 114.0])        # page 2: no text layer
ONLY_A = ("ONLY A SEES THIS", [72.0, 140.0, 300.0, 154.0])


def make_pdf(path):
    """Four pages: words; words no engine sees; no text layer; rotated 90."""
    import pymupdf
    doc = pymupdf.open()
    p0 = doc.new_page(width=612, height=792)
    for i, line in enumerate(LINES0):
        p0.insert_text((72, 90 + 24 * i), line, fontsize=11, fontname="helv")
    doc.new_page(width=612, height=792).insert_text(
        (72, 90), "Nobody saw this page at all", fontsize=11, fontname="helv")
    doc.new_page(width=612, height=792)
    p3 = doc.new_page(width=612, height=792)
    p3.insert_text((72, 90), "Rotated page words read once", fontsize=11, fontname="helv")
    p3.set_rotation(90)
    doc.save(str(path))
    doc.close()


def stand_in(name, granularity="line", misread=None, skip_lines_with=(), blind_pages=(),
             extra=None, fail=False, sleep=0.0):
    """Register a stand-in adapter as `scanquorum.engines.<name>`: it reads the PDF's
    own text layer, in display coordinates, as lines or as words, then misreads,
    drops (misread to ""), skips whole lines, goes blind on pages and adds boxes
    where the layer has no words -- each knob forces one branch of the pipeline."""
    mod = types.ModuleType("scanquorum.engines." + name)
    mod.__spec__ = importlib.machinery.ModuleSpec(mod.__name__, None)
    mod.GRANULARITY = granularity
    mod.calls = []

    def box(r):
        return [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)]

    def run(pdf, dpi=300, progress=None):
        import time
        import pymupdf
        mod.calls.append(str(pdf))
        if fail:
            raise RuntimeError("model download failed (simulated)")
        doc = pymupdf.open(str(pdf))
        out = {}
        for pi in range(doc.page_count):
            pg = doc[pi]
            boxes = []
            if pi not in blind_pages:
                lines = {}
                for w in pg.get_text("words"):
                    lines.setdefault((w[5], w[6]), []).append(
                        (pymupdf.Rect(w[:4]) * pg.rotation_matrix, w[4]))
                for _, items in sorted(lines.items()):
                    if any(t in skip_lines_with for _r, t in items):
                        continue
                    read = [(r, (misread or {}).get(t, t)) for r, t in items]
                    if granularity == "word":
                        boxes += [{"t": t, "s": 0.9, "b": box(r)} for r, t in read if t]
                    else:
                        u = pymupdf.Rect(items[0][0])
                        for r, _t in items[1:]:
                            u |= r
                        boxes.append({"t": " ".join(t for _r, t in read if t), "s": 0.99, "b": box(u)})
                for text, b in (extra or {}).get(pi, ()):
                    if granularity == "word":
                        ws = text.split()
                        step = (b[2] - b[0]) / len(ws)
                        boxes += [{"t": wd, "s": 0.9, "b": [round(b[0] + i * step, 2), b[1],
                                                            round(b[0] + (i + 1) * step, 2), b[3]]}
                                  for i, wd in enumerate(ws)]
                    else:
                        boxes.append({"t": text, "s": 0.95, "b": list(b)})
            out[str(pi)] = {"boxes": boxes}
            if sleep:
                time.sleep(sleep)
            if progress:
                progress(pi + 1, doc.page_count, name)
        doc.close()
        return out

    mod.run = run
    sys.modules[mod.__name__] = mod
    return mod


class MissingDependency(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """`scanquorum.engines.fake_missing` exists but its import fails, the way the
    Tesseract adapter fails when the binary is not installed."""
    NAME = "scanquorum.engines.fake_missing"

    def find_spec(self, name, path=None, target=None):
        return importlib.machinery.ModuleSpec(name, self) if name == self.NAME else None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raise ImportError("fake_missing needs a binary that is not installed (simulated)")


def install_stand_ins():
    """The voters of the fixture. Returns {name: module}."""
    skip = {"invisible"}
    mods = {
        "fake_a": stand_in("fake_a", misread={"loss": "los", "Albert": "Alberta", "beta": "",
                                              "Smith": "Smyth"},
                           skip_lines_with=skip, blind_pages={1},
                           extra={0: [STAMP], 2: [PURE, ONLY_A]}),
        "fake_b": stand_in("fake_b", misread={"12-869": "12869", "loss": "lass", "Albert": "Albrt",
                                              "beta": ""},
                           skip_lines_with=skip | {"Witness"}, blind_pages={1},
                           extra={0: [STAMP], 2: [PURE]}),
        "fake_w": stand_in("fake_w", granularity="word",
                           misread={"loss": "lose", "Albert": "Albart", "beta": "", "Smith": ""},
                           skip_lines_with=skip, blind_pages={1},
                           extra={0: [STAMP], 2: [PURE]}),
        "fake_boom": stand_in("fake_boom", fail=True),
    }
    if not any(isinstance(f, MissingDependency) for f in sys.meta_path):
        sys.meta_path.insert(0, MissingDependency())
    return mods


MAIN = ("fake_a", "fake_b", "fake_w", "fake_missing", "fake_boom")
CASES = {
    # name: (engines, extra CLI flags, expected exit code)
    "every_branch": (MAIN, [], 0),
    "no_orphan_lines": (MAIN, ["--no-orphan-lines"], 0),
    "one_voter_no_strict": (("fake_a", "fake_boom"), ["--no-strict"], 1),
    "unknown_name_no_strict": (("fake_a", "fake_b", "nosuch"), ["--no-strict"], 1),
}
REQUIRED_RULES = ("VOTE", "SEP", "LEX", "MEDOID_FLAG", "DISPUTED", "ONLY_ONE",
                  "ONLY_ONE|NO_OCR", "ONLY_ONE|OCR_BLIND", "|NO_LAYER")


def build_args(case, pdf, out_dir, lex_path, dump=None):
    engines, flags, _ = CASES[case]
    a = [str(pdf), "--engines", ",".join(engines), "--out-dir", str(out_dir),
         "--lexicon", str(lex_path)] + list(flags)
    return a + (["--dump-raw", str(dump)] if dump else [])


def read_outs(d, stem="fx"):
    return {s: (pathlib.Path(d) / (stem + s)).read_bytes() for s in OUTS}


def rules_seen(evidence_bytes):
    c = collections.Counter(r["rule"] for r in json.loads(evidence_bytes.decode("utf-8")))
    seen = {}
    for need in REQUIRED_RULES:
        if need == "VOTE":
            seen[need] = sum(n for r, n in c.items() if r.startswith("VOTE"))
        elif need.startswith("|"):
            seen[need] = sum(n for r, n in c.items() if r.endswith(need))
        else:
            seen[need] = c.get(need, 0)
    return seen, c


def quiet(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **kw)


def tmp_files(*dirs):
    return [p.name for d in dirs for p in pathlib.Path(d).iterdir() if p.name.endswith(".tmp")]


class Base(unittest.TestCase):
    def setUp(self):
        self.mods = install_stand_ins()
        self.td = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.td.name)
        self.pdf = self.dir / "fx.pdf"
        make_pdf(self.pdf)
        self.lex = self.dir / "lexicon.json"
        self.lex.write_text(json.dumps(LEXICON), encoding="utf-8")

    def tearDown(self):
        for n in list(self.mods):
            sys.modules.pop("scanquorum.engines." + n, None)
        sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, MissingDependency)]
        self.td.cleanup()

    def capture(self, case, out, dump=None):
        from scanquorum import build as B
        return quiet(B.main, build_args(case, self.pdf, out, self.lex, dump))

    def replay(self, rec, out, pdf=None):
        from scanquorum import build as B
        return quiet(B.replay_main, [str(rec), str(pdf or self.pdf), "--out-dir", str(out)])


class ReplayIsByteForByte(Base):
    def test_every_case_replays_identically_and_the_dump_changes_nothing(self):
        for case, (_e, _f, want_rc) in CASES.items():
            with self.subTest(case=case):
                a, b, c, d = (self.dir / case / x for x in ("built", "replayed", "plain", "raw"))
                rc_a = self.capture(case, a, dump=d)
                rc_c = self.capture(case, c)
                rc_b = self.replay(d / "fx.raw.json", b)
                self.assertEqual((rc_a, rc_b, rc_c), (want_rc, want_rc, want_rc))
                oa, ob, oc = read_outs(a), read_outs(b), read_outs(c)
                for s in OUTS:
                    self.assertEqual(oa[s], ob[s], "%s: replay differs in %s" % (case, s))
                    self.assertEqual(oa[s], oc[s], "%s: --dump-raw changed %s" % (case, s))
                seen, counts = rules_seen(oa[".evidence.json"])
                print("  %-24s exit %d  %s" % (case, rc_a, " ".join(
                    "%s=%d" % kv for kv in sorted(counts.items()))))
                if case == "every_branch":
                    missing = [r for r, n in seen.items() if not n]
                    self.assertEqual(missing, [], "branches the fixture did not reach")
                    hdr = oa[".md"].decode("utf-8")
                    for field, val in (("pure_scan_pages", "1"), ("pages_without_ocr", "1"),
                                       ("mixed_pages_with_recovered_lines", "1")):
                        self.assertIn("%s: %s" % (field, val), hdr)
                    rec = json.loads((d / "fx.raw.json").read_text(encoding="ascii"))
                    e = rec["engines"]
                    self.assertEqual([n for n, _ in e["missing_before_run"]], ["fake_missing"])
                    self.assertEqual([n for n, _ in e["failed_while_running"]], ["fake_boom"])
                    self.assertEqual(e["ran"], ["fake_a", "fake_b", "fake_w"])
                    self.assertEqual(e["granularity"]["fake_w"], "word")
                    self.assertTrue(rec["observations_json_stable"])
                    self.assertEqual(rec["options"]["lexicon"], LEXICON)
                    self.assertEqual(len(rec["timing"]["page_seconds"]["fake_a"]), 4)

    def test_replay_imports_no_engine_and_calls_no_binary(self):
        d, out = self.dir / "raw", self.dir / "replayed"
        self.assertEqual(self.capture("every_branch", self.dir / "built", dump=d), 0)
        mark, log = self.dir / "tesseract-called.txt", self.dir / "blocked-imports.txt"
        stub_py = self.dir / "stub_tesseract.py"
        stub_py.write_text("import sys\nopen(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                           "sys.exit(1)\n" % str(mark), encoding="utf-8")
        if os.name == "nt":
            stub = self.dir / "tesseract.cmd"
            stub.write_text('@"%s" "%s" %%*\n' % (sys.executable, stub_py), encoding="utf-8")
        else:
            stub = self.dir / "tesseract"
            stub.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, stub_py),
                            encoding="utf-8")
            stub.chmod(0o755)
        harness = self.dir / "blocked.py"
        harness.write_text(
            "import sys, importlib.abc\n"
            "LOG, ROOT, CMD = sys.argv[1], sys.argv[2], sys.argv[3]\n"
            "BLOCK = ('rapidocr', 'onnxruntime', 'scanquorum.engines')\n"
            "def hit(n):\n"
            "    return any(n == b or n.startswith(b + '.') for b in BLOCK)\n"
            "class Block(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if hit(name):\n"
            "            open(LOG, 'a').write(name + '\\n')\n"
            "            raise ImportError('blocked by test_replay: ' + name)\n"
            "sys.meta_path.insert(0, Block())\n"
            "sys.path.insert(0, ROOT)\n"
            "from scanquorum import build\n"
            "rc = (build.replay_main if CMD == 'replay' else build.main)(sys.argv[4:])\n"
            "print('LEAKED:' + ','.join(sorted(m for m in sys.modules if hit(m))))\n"
            "sys.exit(rc)\n", encoding="utf-8")
        env = dict(os.environ, TESSERACT_EXE=str(stub), PYTHONDONTWRITEBYTECODE="1")

        def child(*args):
            return subprocess.run([sys.executable, str(harness), str(log), str(ROOT)] + list(args),
                                  env=env, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace")
        p = child("replay", str(d / "fx.raw.json"), str(self.pdf), "--out-dir", str(out))
        self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-800:])
        self.assertIn("LEAKED:\n", p.stdout + "\n")
        self.assertFalse(log.exists(), "replay tried to import: %s" % (log.exists() and log.read_text()))
        self.assertFalse(mark.exists(), "replay ran the Tesseract binary")
        a, b = read_outs(self.dir / "built"), read_outs(out)
        self.assertEqual(a, b)
        # Negative controls: both tripwires fire when something does reach them.
        p = child("build", str(self.pdf), "--engines", "rapidocr_multi,rapidocr_en",
                  "--out-dir", str(self.dir / "nc"))
        self.assertEqual(p.returncode, 2, p.stderr[-800:])
        self.assertIn("scanquorum.engines", log.read_text())
        q = subprocess.run([sys.executable, "-c",
                            "import sys; sys.path.insert(0, %r)\n"
                            "import scanquorum.engines.tesseract as t\n"
                            "try:\n    t.run(%r)\nexcept RuntimeError as e:\n    print('raised')\n"
                            % (str(ROOT), str(self.pdf))],
                           env=env, capture_output=True, text=True)
        self.assertIn("raised", q.stdout, q.stderr[-800:])
        self.assertTrue(mark.exists(), "the Tesseract stub did not record a call it received")


class RecordingIntegrity(Base):
    def test_an_interrupted_or_damaged_recording_never_reads_as_complete(self):
        from scanquorum import raw
        d = self.dir / "raw"
        real = raw._replace

        def cut(src, dst):
            if str(dst).endswith(raw.SUFFIX):
                raise OSError("power cut while recording (simulated)")
            return real(src, dst)
        with mock.patch.object(raw, "_replace", cut):
            rc = self.capture("every_branch", self.dir / "cut", dump=d)
        self.assertEqual(rc, 3)
        self.assertFalse((d / "fx.raw.json").exists())
        self.assertEqual(tmp_files(d), [])
        self.assertFalse((self.dir / "cut" / "fx.md").exists())

        self.assertEqual(self.capture("every_branch", self.dir / "built", dump=d), 0)
        good = (d / "fx.raw.json").read_bytes()
        bad = {}
        bad["truncated"] = good[: len(good) // 2]
        rec = json.loads(good)
        rec["observations"]["fake_a"]["0"]["boxes"][0]["t"] += "X"
        bad["altered"] = json.dumps(rec).encode("ascii")
        rec = json.loads(good)
        rec["schema_version"] = 99
        bad["future_schema"] = json.dumps(rec).encode("ascii")
        for name, data in bad.items():
            with self.subTest(recording=name):
                f = self.dir / ("%s.raw.json" % name)
                f.write_bytes(data)
                out = self.dir / ("out-" + name)
                self.assertEqual(self.replay(f, out), 2)
                self.assertFalse(out.exists() and any(out.iterdir()), "a refused replay wrote files")
        other = self.dir / "other" / "fx.pdf"
        other.parent.mkdir()
        other.write_bytes(self.pdf.read_bytes() + b"\n% another revision\n")
        self.assertEqual(self.replay(d / "fx.raw.json", self.dir / "out-other", pdf=other), 2)
        self.assertFalse((self.dir / "out-other" / "fx.md").exists())

    def test_a_bad_dump_folder_is_refused_before_any_engine_runs(self):
        from scanquorum import build as B
        not_a_dir = self.dir / "file-not-folder"
        not_a_dir.write_text("x", encoding="utf-8")
        self.assertEqual(self.capture("every_branch", self.dir / "o1", dump=not_a_dir), 2)
        self.assertEqual(self.mods["fake_a"].calls, [], "an engine ran before the refusal")
        self.assertFalse((self.dir / "o1").exists())
        with self.assertRaises(B.ScanQuorumBadOption):
            quiet(B.build, str(self.pdf), engines=("fake_a", "fake_b"), out_dir=str(self.dir / "o2"),
                  lexicon={"loss": object()}, dump_raw=str(self.dir / "raw2"))
        self.assertEqual(self.mods["fake_a"].calls, [])
        # Positive control: the same call with a usable folder does run the engines.
        self.assertEqual(self.capture("every_branch", self.dir / "o3", dump=self.dir / "raw3"), 0)
        self.assertNotEqual(self.mods["fake_a"].calls, [])
        self.assertTrue((self.dir / "raw3" / "fx.raw.json").exists())


class OutputsAndProgress(Base):
    def test_outputs_are_atomic_and_the_md_appears_last(self):
        from scanquorum import raw
        out = self.dir / "out"
        self.assertEqual(self.capture("every_branch", out), 0)
        old_ev = (out / "fx.evidence.json").read_bytes()
        self.lex.write_text(json.dumps({}), encoding="utf-8")     # another vote on 'loss'
        real = raw._replace

        def die_on_evidence(src, dst):
            if str(dst).endswith(".evidence.json"):
                raise OSError("killed while writing the evidence (simulated)")
            return real(src, dst)
        with mock.patch.object(raw, "_replace", die_on_evidence):
            self.assertEqual(self.capture("every_branch", out), 3)
        self.assertFalse((out / "fx.md").exists(),
                         "the .md must be gone while its side files are being replaced")
        self.assertEqual((out / "fx.evidence.json").read_bytes(), old_ev)
        self.assertEqual(tmp_files(out), [])
        self.assertFalse(json.loads((out / "fx.progress.json").read_text(encoding="utf-8"))["finished"])
        self.assertEqual(self.capture("every_branch", out), 0)
        prog = json.loads((out / "fx.progress.json").read_text(encoding="utf-8"))
        self.assertTrue(prog["finished"])
        for name, sha in prog["outputs"].items():
            self.assertEqual(hashlib.sha256((out / name).read_bytes()).hexdigest(), sha, name)

    def test_each_stage_is_timed_from_its_own_start(self):
        from scanquorum import raw
        from scanquorum import build as B
        stand_in("fake_slow", sleep=0.2)
        stand_in("fake_fast")
        self.mods.update(fake_slow=None, fake_fast=None)
        seen = []
        real = raw.atomic_write

        def spy(path, data):
            if str(path).endswith(".progress.json"):
                seen.append(json.loads(data.decode("utf-8")))
            return real(path, data)
        with mock.patch.object(raw, "atomic_write", spy):
            quiet(B.build, str(self.pdf), engines=("fake_slow", "fake_fast"),
                  out_dir=str(self.dir / "o"), heartbeat=0)
        during = [r for r in seen if r["stage"] == "fake_fast" and not r["finished"]]
        self.assertTrue(during, "no progress record while the second engine ran")
        st = {s["stage"]: s for s in during[-1]["stages"]}
        self.assertEqual(st["fake_slow"]["state"], "done")
        self.assertGreaterEqual(st["fake_slow"]["seconds_per_page"], 0.15)
        self.assertLess(st["fake_fast"]["seconds_per_page"], 0.1,
                        "the second engine's rate carries the first engine's time")
        first = [r for r in seen if r["stage"] == "fake_slow" and not r["finished"]][0]
        self.assertIsNotNone(first["minutes_left"])
        self.assertEqual({s["stage"]: s["state"] for s in first["stages"]}["fake_fast"], "pending")
        self.assertTrue(seen[-1]["finished"])


class AdapterTiming(unittest.TestCase):
    def test_rapidocr_adapter_records_timing_and_keeps_its_boxes(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("numpy is not installed")
        fake = types.ModuleType("rapidocr")

        class E(enum.Enum):
            PPOCRV6, PPOCRV5, MEDIUM, MOBILE, EN = "PP-OCRv6", "PP-OCRv5", "medium", "mobile", "en"
        fake.ModelType = fake.OCRVersion = fake.LangRec = E

        class Out:
            boxes = [[[10, 20], [110, 20], [110, 40], [10, 40]]]
            txts, scores, elapse_list = ("hello",), (0.98765,), [0.5, 0.01, 1.25]
        fake.RapidOCR = lambda params=None: (lambda arr: Out())
        with tempfile.TemporaryDirectory() as td:
            pdf = pathlib.Path(td) / "fx.pdf"
            make_pdf(pdf)
            with mock.patch.dict(sys.modules, {"rapidocr": fake}):
                for name in ("rapidocr_multi", "rapidocr_en"):
                    sys.modules.pop("scanquorum.engines." + name, None)
                    m = __import__("scanquorum.engines." + name, fromlist=["run"])
                    out = m.run(str(pdf), dpi=72)
                    self.assertEqual(out["0"]["boxes"],
                                     [{"t": "hello", "s": 0.9877, "b": [10.0, 20.0, 110.0, 40.0]}])
                    t = out["0"]["timing"]
                    self.assertEqual((t["det"], t["cls"], t["rec"]), (0.5, 0.01, 1.25))
                    self.assertGreaterEqual(t["render"], 0.0)
                    d = m.describe()                       # never raises, even on a stand-in
                    self.assertIn("params", d)
                    self.assertIn("stages", d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
