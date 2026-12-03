# scanquorum/raw.py
"""The engines' raw readings of one document: written by `build --dump-raw`, read
by `scanquorum replay`.

WHY (P24 step 1, 2026-12-02). A run over a large set of scans spends hours in OCR --
about 1,200 pages took ~15 hours on the measuring machine -- and kept nothing but the
rows left after alignment and voting. Every later fix of the vote or of the emission
could then be checked on such a set only by running all of the OCR again. This
recording lets the part of the pipeline AFTER OCR run again on the same readings,
byte for byte, with no OCR engine installed, and it is the baseline the speed work
compares against.

What is recorded, and why each part is there:
  observations  engine -> page -> {"boxes": [{t, b, s}], "timing": {...}} exactly as
                the adapter returned it. The vote reads only "boxes"; "timing" is for
                the throughput work and is never voted on.
  engines       requested / resolved / ran, each failure with the very reason the
                header and the console print, unknown names, each engine's
                granularity, and what each adapter says produced its readings
                (package versions, effective settings, model files by sha256).
  options       every input after OCR that can change a byte: strict, orphan_lines
                and the lexicon itself.
  source        file name, sha256, size and page geometry: replay refuses another PDF.

NOT recorded: the rendered images (megabytes per page; the PDF and the DPI make them
again) and the PDF's own words (cheap to read again; the renderer version is recorded,
and replay says so when it differs, because a new PyMuPDF that reads different words
changes a fresh build just the same).

This module imports nothing from the OCR stack, on purpose: replay must run where
no engine is installed, and a test asserts that it does.
"""
import os
import sys
import json
import time
import hashlib
import platform
import secrets
import pathlib
import subprocess

SCHEMA = "scanquorum.raw-observations"
SCHEMA_VERSION = 1
SUFFIX = ".raw.json"

# Seconds to keep retrying os.replace on Windows. There it is MoveFileExW with
# MOVEFILE_REPLACE_EXISTING, and it is refused while ANY process holds the
# destination open, even one that shares delete access (Eryk Sun, bpo-46003,
# 2021-12-06) -- an antivirus scan or a search indexer that has just opened the
# file is enough. pip wraps the same call in a 1 s retry (utils/filesystem.py,
# `retry(stop_after_delay=1, wait=0.25)(os.replace)`); 2 s here.
REPLACE_RETRY_SECONDS = 2.0


def _replace(src, dst):
    deadline = time.monotonic() + REPLACE_RETRY_SECONDS
    wait = 0.05
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
            time.sleep(wait)
            wait = min(wait * 2, 0.25)


def _tmp_name(path):
    # open(..., "xb"), not tempfile.mkstemp: mkstemp makes the file readable by its
    # owner only (documented), and the replaced output would silently lose the
    # permissions write_text gave it on Linux and macOS. The ".tmp" suffix keeps a
    # leftover out of every "*.md" / "*.json" glob.
    return path.with_name(".%s.%d.%s.tmp" % (path.name, os.getpid(), secrets.token_hex(4)))


def _retract(path):
    deadline = time.monotonic() + REPLACE_RETRY_SECONDS
    while True:
        try:
            os.unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def atomic_write_many(items, retract_last=False):
    """Write [(path, bytes), ...] so that no reader ever sees a partial file.

    Every file goes to a temporary name in its own directory first (same volume, so
    the rename is a rename and never a copy), is flushed and fsynced, and only when
    ALL of them are on disk are they moved over their final names, in the order
    given. A failure before the moves leaves every final name untouched; a failure
    during them leaves each file either old or new, never cut short. Temporary
    files are removed on every way out. Put the file a reader treats as "done" last.

    retract_last: once everything is staged, delete the LAST file's old version
    before the first move. A run over an earlier run's files then never shows a
    "done" file beside side files from two different runs: until the last move the
    marker is simply absent, and a runner that resumes by file presence redoes it.
    """
    staged = []
    try:
        for path, data in items:
            path = pathlib.Path(path)
            tmp = _tmp_name(path)
            staged.append((tmp, path))
            with open(tmp, "xb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        if retract_last and staged:
            _retract(staged[-1][1])
        while staged:
            tmp, path = staged[0]
            _replace(tmp, path)
            staged.pop(0)
    finally:
        for tmp, _ in staged:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def atomic_write(path, data):
    atomic_write_many([(path, data)])


def canonical_sha256(obj):
    """sha256 of a JSON value written one fixed way (sorted keys, ASCII, no spaces)."""
    s = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def json_stable(obj):
    """True when a JSON round trip gives back an equal value of the same types.

    A tuple comes back as a list and NaN is never equal to itself, so either one
    makes this False. Our adapters return str keys, lists, str, float and int, so
    their readings are stable; a False is recorded and printed, never hidden."""
    try:
        return json.loads(json.dumps(obj, ensure_ascii=True)) == obj
    except (TypeError, ValueError):
        return False


_DIGESTS = {}


def file_facts(path):
    """Name, size and sha256 of a file -- never its directory, which names the user."""
    if not path:
        return None
    p = pathlib.Path(path)
    try:
        st = p.stat()
        k = (str(p), st.st_size, st.st_mtime_ns)
        if k not in _DIGESTS:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            _DIGESTS[k] = h.hexdigest()
        return {"name": p.name, "bytes": st.st_size, "sha256": _DIGESTS[k]}
    except OSError as e:
        return {"name": p.name, "error": repr(e)[:200]}


def _versions(*names):
    from importlib import metadata
    out = {}
    for n in names:
        try:
            out[n] = metadata.version(n)
        except Exception:
            out[n] = None
    return out


def renderer_versions():
    import pymupdf
    v = getattr(pymupdf, "version", None)
    return {"pymupdf": getattr(pymupdf, "__version__", None) or (v[0] if v else None),
            "mupdf": v[1] if v and len(v) > 1 else None}


def page_timing(render, ocr, elapse_list=None):
    """Seconds one page spent, as the adapter saw them. `elapse_list` is RapidOCR's
    own [det, cls, rec] (rapidocr/main.py builds it in that order)."""
    el = list(elapse_list or [])
    el += [None] * (3 - len(el))

    def r(x):
        return round(float(x), 4) if isinstance(x, (int, float)) else None
    return {"render": r(render), "ocr": r(ocr), "det": r(el[0]), "cls": r(el[1]), "rec": r(el[2])}


def _plain(v):
    """A settings value as JSON: enums by value, paths by file name only."""
    import enum
    if isinstance(v, enum.Enum):
        return _plain(v.value)
    if isinstance(v, pathlib.PurePath):
        return v.name
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


# Keys of RapidOCR's config that hold a machine path or an object, not a setting.
_PATHLIKE = {"model_path", "model_dir", "rec_keys_path", "font_path", "model_root_dir"}
_SKIP = {"engine_cfg", "session"}


def describe_rapidocr(engine, params):
    """What produced a RapidOCR adapter's readings. Every part is guarded: a failure
    here is recorded as text and never stops a build."""
    d = {"packages": _versions("rapidocr", "onnxruntime", "numpy", "omegaconf", "opencv-python"),
         "params": {str(k): _plain(v) for k, v in sorted(params.items())}}
    if engine is None:
        d["error"] = "the engine was never built"
        return d
    try:
        from omegaconf import OmegaConf       # RapidOCR's own dependency
        cfg = engine.cfg
        settings = {}
        for sec in ("Global", "Det", "Cls", "Rec"):
            c = OmegaConf.to_container(cfg[sec], resolve=True)
            settings[sec] = {k: (os.path.basename(str(x)) if (k in _PATHLIKE and x) else _plain(x))
                             for k, x in c.items() if k not in _SKIP}
        settings["EngineConfig.onnxruntime"] = _plain(
            OmegaConf.to_container(cfg.EngineConfig.onnxruntime, resolve=True))
        d["settings"] = settings
    except Exception as e:
        d["settings_error"] = repr(e)[:200]
    stages = {}
    for stage in ("text_det", "text_cls", "text_rec"):
        s = {}
        try:
            sess = getattr(getattr(getattr(engine, stage, None), "session", None), "session", None)
            s["model"] = file_facts(getattr(sess, "_model_path", None))
            s["providers"] = list(sess.get_providers())
            so = sess.get_session_options()
            opts = {"intra_op_num_threads": so.intra_op_num_threads,
                    "inter_op_num_threads": so.inter_op_num_threads,
                    "enable_cpu_mem_arena": so.enable_cpu_mem_arena,
                    "graph_optimization_level": str(so.graph_optimization_level),
                    "execution_mode": str(so.execution_mode)}
            for key in ("session.intra_op.allow_spinning", "session.inter_op.allow_spinning",
                        "session.set_denormal_as_zero"):
                try:
                    opts[key] = so.get_session_config_entry(key)
                except Exception:
                    opts[key] = None             # not set: onnxruntime's default applies
            s["session_options"] = opts
        except Exception as e:
            s["error"] = repr(e)[:200]
        stages[stage] = s
    d["stages"] = stages
    return d


def describe_tesseract(exe, flags):
    d = {"exe": os.path.basename(exe or ""), "flags": list(flags), "version": None,
         "packages": _versions("pymupdf")}
    try:
        p = subprocess.run([exe, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=60)
        txt = (p.stdout or p.stderr or b"").decode("utf-8", "replace").strip()
        d["version"] = txt.splitlines()[0].strip() if txt else None
    except Exception as e:
        d["version_error"] = repr(e)[:200]
    prefix = os.environ.get("TESSDATA_PREFIX") or os.path.join(os.path.dirname(exe or ""), "tessdata")
    d["tessdata"] = {"eng": file_facts(os.path.join(prefix, "eng.traineddata"))}
    return d


def describe(mod):
    """Call an adapter's optional describe(); stand-ins and third-party adapters may lack one."""
    fn = getattr(mod, "describe", None)
    if fn is None:
        return None
    try:
        return fn()
    except Exception as e:
        return {"error": repr(e)[:200]}


def environment():
    return {"python": sys.version.split()[0], "platform": platform.platform(),
            "cpu_count": os.cpu_count()}


def dumps(record):
    # ASCII, so any Python string survives the trip, lone surrogates included.
    return (json.dumps(record, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")


_REQUIRED = ("source", "options", "engines", "observations", "observations_sha256")


def load(path):
    """Read and check a recording. Raises ValueError saying what is wrong with it."""
    p = pathlib.Path(path)
    try:
        data = p.read_bytes()
    except OSError as e:
        raise ValueError("cannot read %s: %s" % (p, e))
    try:
        rec = json.loads(data.decode("utf-8"))
    except ValueError as e:
        raise ValueError("%s does not parse as JSON (%s); a recording cut short never does"
                         % (p.name, e))
    if not isinstance(rec, dict) or rec.get("schema") != SCHEMA:
        raise ValueError("%s is not a ScanQuorum recording (no schema %r)" % (p.name, SCHEMA))
    if rec.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("%s has schema_version %r; this code reads %d"
                         % (p.name, rec.get("schema_version"), SCHEMA_VERSION))
    for k in _REQUIRED:
        if k not in rec:
            raise ValueError("%s has no %r" % (p.name, k))
    obs = rec["observations"]
    if not isinstance(obs, dict) or not all(
            isinstance(pages, dict) and all(isinstance(pg, dict) and isinstance(pg.get("boxes", []), list)
                                            for pg in pages.values())
            for pages in obs.values()):
        raise ValueError("%s: observations are not engine -> page -> {boxes: [...]}" % p.name)
    if canonical_sha256(obs) != rec["observations_sha256"]:
        raise ValueError("%s: the observations do not match their recorded sha256 -- the file was "
                         "altered or damaged after it was written" % p.name)
    eng = rec["engines"]
    if list(eng.get("ran", [])) != list(obs):
        raise ValueError("%s: engines.ran %r does not name the engines whose readings it holds %r"
                         % (p.name, eng.get("ran"), list(obs)))
    return rec
