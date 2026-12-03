# tests/test_denormals.py
"""P24 step 2b: flush-to-zero on the RapidOCR adapters' onnxruntime sessions.

The stand-in tests need nothing installed and run on every OS. The real one builds both
RapidOCR engines in a fresh process -- a fresh process because onnxruntime applies the
flag to the calling thread only from the first session a process creates -- and reads
the flag back from every session. It skips when rapidocr or onnxruntime is missing,
unless SCANQUORUM_REQUIRE_ENGINES=1 (CI's doctor job), where a skip is a failure.
"""
import json
import os
import pathlib
import platform
import subprocess
import sys
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanquorum.engines import _denormals  # noqa: E402

REQUIRE = os.environ.get("SCANQUORUM_REQUIRE_ENGINES") == "1"
X86 = platform.machine().lower() in ("x86_64", "amd64", "x86", "i386", "i686")


class Opts:
    def __init__(self):
        self.entries = {}

    def add_session_config_entry(self, k, v):
        self.entries[k] = v


def stand_in(with_hook=True):
    """rapidocr.inference_engine.onnxruntime.main with an OrtInferSession shaped like 3.9 / 3.10."""
    main = types.ModuleType("rapidocr.inference_engine.onnxruntime.main")

    class OrtInferSession:
        def __init__(self, cfg):
            self.opts = self._init_sess_opts(cfg)
    if with_hook:
        OrtInferSession._init_sess_opts = staticmethod(lambda cfg: Opts())
    main.OrtInferSession = OrtInferSession
    names = ("rapidocr", "rapidocr.inference_engine", "rapidocr.inference_engine.onnxruntime")
    mods = {n: types.ModuleType(n) for n in names}
    mods["rapidocr"].inference_engine = mods["rapidocr.inference_engine"]
    mods["rapidocr.inference_engine"].onnxruntime = mods["rapidocr.inference_engine.onnxruntime"]
    mods["rapidocr.inference_engine.onnxruntime"].main = main
    mods[main.__name__] = main
    return mods, OrtInferSession


class Hook(unittest.TestCase):
    def test_every_session_built_inside_gets_the_flag_and_the_method_is_put_back(self):
        mods, cls = stand_in()
        original = cls.__dict__["_init_sess_opts"]
        with mock.patch.dict(sys.modules, mods):
            eng, hook = _denormals.build(lambda: [cls({}) for _ in range(3)])   # det, cls, rec
        self.assertEqual(hook, "wrapped")
        self.assertEqual([s.opts.entries for s in eng], [{_denormals.KEY: "1"}] * 3)
        self.assertIs(cls.__dict__["_init_sess_opts"], original)
        self.assertEqual(cls({}).opts.entries, {})            # a session built later is untouched

    def test_sessions_rapidocr_3_10_builds_lazily_are_built_inside_the_window(self):
        mods, cls = stand_in()

        class Lazy:                                           # 3.10: no session until the first page
            def __init__(self):
                self.text_det = self.text_cls = self.text_rec = None

            def _load_det_model(self):
                self.text_det = cls({})

            def _load_cls_model(self):
                self.text_cls = cls({})

            def _load_rec_model(self):
                self.text_rec = cls({})
        with mock.patch.dict(sys.modules, mods):
            eng, hook = _denormals.build(Lazy)
        self.assertEqual(hook, "wrapped, sessions built ahead of the first page")
        self.assertEqual([s.opts.entries for s in (eng.text_det, eng.text_cls, eng.text_rec)],
                         [{_denormals.KEY: "1"}] * 3)

    def test_the_method_is_put_back_when_the_engine_fails_to_build(self):
        mods, cls = stand_in()
        original = cls.__dict__["_init_sess_opts"]

        def boom():
            cls({})
            raise RuntimeError("model download failed")
        with mock.patch.dict(sys.modules, mods), self.assertRaises(RuntimeError):
            _denormals.build(boom)
        self.assertIs(cls.__dict__["_init_sess_opts"], original)

    def test_a_rapidocr_without_the_hook_still_builds_and_says_so(self):
        mods, cls = stand_in(with_hook=False)
        calls = []
        with mock.patch.dict(sys.modules, mods):
            eng, hook = _denormals.build(lambda: calls.append(1) or "engine")
        self.assertEqual((eng, calls), ("engine", [1]))
        self.assertTrue(hook.startswith("not wrapped"), hook)

    def test_a_plain_stand_in_module_still_builds(self):
        flat = types.ModuleType("rapidocr")                   # what tests/test_replay.py injects
        with mock.patch.dict(sys.modules, {"rapidocr": flat}):
            eng, hook = _denormals.build(lambda: "engine")
        self.assertEqual(eng, "engine")
        self.assertTrue(hook.startswith("not wrapped"), hook)


class Probe(unittest.TestCase):
    def test_a_fresh_process_computes_subnormals_by_ieee_rules(self):
        out = subprocess.run([sys.executable, "-c", "from scanquorum.engines import _denormals as d;"
                              "print(d.calling_thread_flushes())"],
                             cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip(), "False", out.stderr[-500:])

    @unittest.skipUnless(sys.platform == "win32" and X86, "the CRT call that sets the bits is Windows x86")
    def test_the_probe_sees_flush_to_zero_when_it_is_on(self):
        code = ("import ctypes; from scanquorum.engines import _denormals as d\n"
                "f = ctypes.CDLL('ucrtbase')._controlfp\n"
                "f.argtypes, f.restype = [ctypes.c_uint, ctypes.c_uint], ctypes.c_uint\n"
                "f(0x01000000, 0x03000000)   # _DN_FLUSH under the _MCW_DN mask\n"
                "print(d.calling_thread_flushes())\n")
        out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip(), "True", out.stderr[-500:])


REAL = """
import json
from scanquorum.engines import rapidocr_multi, rapidocr_en
res = {}
for m in (rapidocr_multi, rapidocr_en):
    m._engine()
    d = m.describe()
    res[m.__name__.rsplit('.', 1)[1]] = {
        "flags": {st: (v.get("session_options") or {}).get("session.set_denormal_as_zero")
                  for st, v in d["stages"].items()},
        "errors": [v["error"] for v in d["stages"].values() if "error" in v],
        "denormals": d["denormals"]}
print("RESULT " + json.dumps(res))
"""


class RealEngines(unittest.TestCase):
    def test_both_adapters_set_the_flag_on_every_session(self):
        try:
            import rapidocr  # noqa: F401
            import onnxruntime  # noqa: F401
        except ImportError as e:
            if REQUIRE:
                self.fail("SCANQUORUM_REQUIRE_ENGINES=1 but %r" % e)
            self.skipTest("rapidocr / onnxruntime not installed")
        out = subprocess.run([sys.executable, "-c", REAL], cwd=str(ROOT), capture_output=True, text=True,
                             timeout=1800)
        line = [x for x in out.stdout.splitlines() if x.startswith("RESULT ")]
        self.assertTrue(line, out.stdout[-1500:] + out.stderr[-1500:])
        res = json.loads(line[-1][len("RESULT "):])
        print("\n" + json.dumps(res, indent=1))
        for name, r in res.items():
            self.assertEqual(r["errors"], [], name)
            self.assertTrue(r["denormals"]["hook"].startswith("wrapped"), (name, r["denormals"]["hook"]))
            self.assertEqual(set(r["flags"]), {"text_det", "text_cls", "text_rec"}, name)
            self.assertEqual(set(r["flags"].values()), {"1"}, (name, r["flags"]))
            # onnxruntime implements the flag on x86 only; elsewhere the thread stays IEEE.
            self.assertEqual(r["denormals"]["calling_thread_flushes"], X86, (name, platform.machine()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
