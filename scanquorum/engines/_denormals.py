# scanquorum/engines/_denormals.py
"""Flush-to-zero for the onnxruntime sessions of the two RapidOCR adapters (P24 step 2b).

WHY. The PP-OCRv6 medium detector (both RapidOCR adapters) and the PP-OCRv6 medium
recogniser (rapidocr_multi) carry subnormal float32 weights: 14.5 % of the detector's,
1.03 % of the recogniser's. onnxruntime computes them by IEEE rules by default, and an
x86 CPU takes a slow microcode path on every multiply that touches one. With
onnxruntime's session option "session.set_denormal_as_zero" = "1" the OCR part of a
build ran 3.9x faster on a 12-page canary (747.8 s -> 190.5 s), and the three output
files and every raw box stayed byte-identical (2026-12-03: i9-13980HX, Windows 11,
onnxruntime 1.28.0, rapidocr 3.9.2). Upstream report: RapidAI/RapidOCR issue 743.

HOW. RapidOCR 3.9 and 3.10 have no setting for it. They build every session's options
in OrtInferSession._init_sess_opts (a static method; the same code in both versions).
While our engine is being constructed, and only then, that one method is wrapped so the
options it returns carry the flag; the original is put back afterwards. Nothing here
decides whether the flag took: describe() reads it back from every live session, so a
RapidOCR release that moves the hook shows up as a missing flag in --dump-raw and fails
tests/test_denormals.py, while the build itself carries on exactly as before.

WHAT ELSE IT DOES -- onnxruntime's documented behaviour, read in its source:
- x86 only, and only on a CPU with SSE3. Elsewhere (Apple silicon, ARM Linux)
  onnxruntime ignores the flag and the arithmetic stays IEEE.
- The session's own thread pools always get it. The thread that calls run() gets it only
  from the FIRST onnxruntime session created in the process (std::call_once) and keeps
  it for the rest of the process: page rendering, numpy and Python floats on that thread
  then also flush subnormal values to zero. In the scanquorum command these sessions are
  the first ones. A program that created its own onnxruntime session before importing
  scanquorum keeps an IEEE calling thread, and gains less.
- onnxruntime warns that the flag "may hurt model accuracy". That is why it was adopted
  only on byte identity over real pages, and why --dump-raw records it.
"""
import struct

KEY = "session.set_denormal_as_zero"

# RapidOCR 3.10 no longer builds its three sessions in the constructor: it builds each one on
# first use, from inside the first page's call, outside any window we could open around the
# constructor. These loaders are called here, inside the window, so the sessions carry the flag
# and exist before the first page, as they do in 3.9 (where the loaders do not exist).
_LAZY_LOADERS = ("_load_det_model", "_load_cls_model", "_load_rec_model")


def build(factory):
    """Call factory() -- which constructs a RapidOCR engine -- with KEY = "1" added to the
    options of every onnxruntime session RapidOCR creates meanwhile.
    Returns (engine, hook), hook being "wrapped" or the reason it could not be."""
    try:
        from rapidocr.inference_engine.onnxruntime import main as ort_main
        cls = ort_main.OrtInferSession
        saved = cls.__dict__["_init_sess_opts"]
        inner = saved.__func__ if isinstance(saved, staticmethod) else None
    except Exception as e:                # a stand-in rapidocr, another layout, another version
        return factory(), "not wrapped: %s" % (repr(e)[:120],)
    if inner is None:
        return factory(), "not wrapped: _init_sess_opts is no longer a static method"

    def with_flag(cfg):
        so = inner(cfg)
        so.add_session_config_entry(KEY, "1")
        return so

    cls._init_sess_opts = staticmethod(with_flag)
    try:
        engine = factory()
        loaded = [n for n in _LAZY_LOADERS if callable(getattr(engine, n, None))]
        for n in loaded:
            getattr(engine, n)()
        return engine, "wrapped" + (", sessions built ahead of the first page" if loaded else "")
    finally:
        cls._init_sess_opts = saved


def calling_thread_flushes():
    """True when THIS thread flushes subnormal numbers to zero. The operand is the
    smallest subnormal double, built from its bits so nothing folds it at compile time."""
    tiny = struct.unpack("<d", b"\x01" + b"\x00" * 7)[0]
    return tiny * 1.0 == 0.0


def describe(hook):
    """For --dump-raw. The per-session flag itself is read back by raw.describe_rapidocr."""
    return {"flag": KEY, "hook": hook, "calling_thread_flushes": calling_thread_flushes()}
