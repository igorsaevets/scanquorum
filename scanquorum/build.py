# scanquorum/build.py  v1.0
#
# THE PIPELINE. One PDF in; a quorum-checked text layer, a Markdown sidecar and an
# index of everything that could not be confirmed, out.
#
#   python -m scanquorum build document.pdf
#
# What happens, in order:
#   1. read the text layer already in the PDF, with each word's box
#   2. run the OCR engines that are installed on this machine
#   3. for every word, ask vote.decide() what the engines collectively read
#   4. write:  <name>.md          clean text, provenance header, page markers
#              <name>.unconfirmed.json   every place a person should look at
#              <name>.evidence.json      every candidate from every engine
#      with --dump-raw DIR also DIR/<name>.raw.json: every engine's readings before
#      voting, from which `scanquorum replay` rebuilds the three files with no OCR
#
# DESIGN RULE THROUGHOUT: the tool reports what it could not do. A missing engine is
# printed, counted, and recorded in the sidecar header -- never silently skipped. A
# three-engine run and a four-engine run produce different confidence and the output
# has to say which one it was.
import os
import sys
import json
import time
import hashlib
import pathlib
import argparse
import importlib
import importlib.util
import tempfile
import traceback
import collections

from . import vote
from . import layout
from . import front_matter
from . import raw
from . import __version__

# Module version, bumped when this file's behaviour changes. Distinct from the
# package version above on purpose: the sidecar header records both, so a reader
# who finds an odd number can tell whether the pipeline or the packaging moved.
# 1.5 (0.3.2): the header is written by front_matter.render(), not by "%s: %s".
VERSION = "1.5"

# When the PDF has no text layer at all (`pg.get_text("words") == []`), the
# word-anchored voting path below has nothing to iterate: `owner` is empty,
# every `for bi in order` loop does zero work, and the .md file comes back
# with a valid YAML header and an empty body while every OCR engine sits on
# a full page of boxes it has already read. Found on a private corpus of
# scanned exhibits on 2026-08-17: 5 of 5 pilot pure-scan documents emitted 0 rows,
# and 3 of them still emitted 10-19 rows -- but only because a stamp had been
# ADDED to the PDF layer by the packaging tool, so the "OCR output" was the
# stamp read three times, not the document read once. See CHANGELOG.md 0.2.2.
#
# The fix is a separate emission path (see `_emit_pure_scan_page` below) that
# runs when `words == []` AND at least one engine produced boxes. Voting is
# LINE-to-LINE rather than word-to-word, because there are no per-word anchors
# in the PDF to line up against. The IoU threshold below matches the one the
# workaround pilot (ocr_pilot_v2.py) settled on empirically: 0.30 lets slightly
# tilted engines agree without letting neighbouring lines masquerade as the
# same one. Tests in tests/test_purescan.py assert both that the .md is
# non-empty and that the header's `pure_scan_pages` counter incremented.
PURE_SCAN_IOU_THR = 0.30

# Which engine's line boxes define the page's layout, in order of preference.
# STATED, not alphabetical -- see the note at the frame selection below. The
# first name in this list that produced boxes on a page frames that page, and
# which one it was is written into the sidecar header.
FRAME_PREFERENCE = ("rapidocr_en", "rapidocr_multi", "tesseract")

# 🔴 v0.3.0. THE PURE-SCAN FIX OF v0.2.2 WAS TESTED ON THE WRONG SHAPE OF PAGE.
# It fires only when `pg.get_text("words") == []`, i.e. when the page has NO text
# at all. The commonest scanned exhibit is not that page. It is a page with a
# stamp, an exhibit label or a Bates number in the PDF layer -- 5 to 20 words --
# and the entire body of the document as one image underneath.
#
# On such a page `words != []`, so the pure-scan path never runs; the word path
# runs instead and emits ONLY the label, because the label is the only thing it
# has anchors for. Every OCR engine has read the letter underneath and its boxes
# are discarded exactly as they were before v0.2.2. The bug survived its own fix.
#
# MEASURED on a private three-page scanned letter, 2026-08-17: pages 1-2 carry
# a 152-character exhibit header and
# a ~200 KB image of the letter. ScanQuorum v0.2.2 emitted 235 words, all of them
# the header repeated; `pure_scan_pages` was 0. Adobe Acrobat's OCR extracted
# 1830 + 2640 characters from the same two pages.
#
# The repair does not add a threshold, because a threshold would have to guess
# what "too few words" means. It uses the structure that is already computed:
# `layout.assign()` maps each PDF word to exactly one OCR line box, so a frame
# box that ends up owning NO word is, by construction, a line the OCR engines
# read and the PDF layer does not have. Those boxes -- and only those -- are put
# through the same line-level vote the pure-scan path uses.
#
# The one hazard is double emission: `assign()` gives a word to the nearest line
# box only, so where two OCR detections overlap, the loser owns nothing and would
# be emitted a second time as an "orphan". A box is therefore skipped when this
# much of its area is already covered by boxes that did own words.
ORPHAN_MIN_COVER = 0.50

# Voters that share a text detector: their agreement is one opinion, not two.
# Module level (v0.3.1) so a test can name its own correlated pair.
CORRELATED_GROUPS = [{"rapidocr_multi", "rapidocr_en"}]


class ScanQuorumRefusal(Exception):
    """Base class of every refusal. A refusal writes nothing and the command line
    exits 2. Catch this one class to handle all of them.

    v0.3.1. 0.3.0 had two unrelated refusal classes, a RuntimeError and a
    ValueError, so a caller had to name both, and any refusal added later would
    have escaped the caller's handler.
    """


class ScanQuorumInsufficientEngines(ScanQuorumRefusal, RuntimeError):
    """Not enough independent OCR engines loaded to form a quorum.

    🔴 v0.3.0. This used to be a printed warning and nothing else: `build()`
    carried on with whatever loaded, returned exit status 0 and a normal result
    dict, and the caller had no programmatic way to tell an ensemble result from
    a bare copy of the PDF's own text layer.

    MEASURED, 2026-08-17: a caller passed a PATH where `engines=` was expected.
    A string is iterable, so every character of the path was tried
    as an engine name, each one failed to import, all failures were swallowed, and
    the run completed with `pdf_layer` as the only voter -- 235 words, 0 agreed,
    235 unconfirmed, exit 0. The output was `page.get_text()` wearing a quorum
    tool's header.

    A tool whose entire claim is "it reports what it could not do" must not
    degrade quietly to the thing it exists to replace. Pass `strict=False` to opt
    back into the old behaviour deliberately.
    """


class ScanQuorumUnknownEngine(ScanQuorumRefusal, ValueError):
    """An engine NAME that has no adapter -- a typo, not a missing dependency.

    A ValueError subclass so that callers catching ValueError keep working; its
    own class so that `main()` can refuse it with exit 2 without also swallowing
    every unrelated ValueError raised deep inside an OCR run.
    """


class ScanQuorumUnreadableInput(ScanQuorumRefusal, ValueError):
    """The PDF could not be opened: it is missing, damaged or encrypted.

    v0.3.1. In 0.3.0 this escaped `main()` as a traceback with exit 1, which is
    the code that promises a written, degraded file.
    """


class ScanQuorumBadOption(ScanQuorumRefusal, ValueError):
    """An option cannot be honoured: the `--dump-raw` folder cannot be written, or
    the lexicon cannot be recorded in it.

    P24. Refused BEFORE any engine runs. A recording that fails after hours of
    OCR is exactly the loss the recording exists to prevent.
    """


class ScanQuorumInternalError(RuntimeError):
    """An invariant of the pipeline failed. This is a bug in ScanQuorum, never a
    problem with the caller's input. The command line exits 3.

    v0.3.1. 0.3.0 raised SystemExit from library code here, which ends a host
    process and gets past `except Exception`. It also used `assert`, which
    `python -O` removes.
    """


# The four buckets every decided word falls into. Module level rather than local
# to `build()` because the emission loops must test membership with the SAME
# function that later counts them -- see `classify` below.
EXACT, SUBSTANCE, RULED, UNCONFIRMED = "exact", "substance", "ruled", "unconfirmed"


def classify(rule):
    """Total by construction. An unrecognised rule raises rather than landing
    in a bucket -- the previous version's failure was a rule quietly falling on
    the flattering side of the line, so silence is the thing to forbid.

    🔴 v0.3.0 MOVED THIS OUT OF `build()`. It used to be a closure defined AFTER
    the page loop, while the loop decided what to put in the unconfirmed index
    with a hand-written copy of the same rule list. The two lists disagreed: this
    function sends `EMPTY` and `VOTE1/n` to UNCONFIRMED, the loop's copy did not
    append either of them. Any document that produced one would have run every
    engine to completion and then died on the closing
    `assert unconf_n == len(unconf)` -- after the expensive part, with a message
    about an index rather than about the rule. One definition, used by both.
    """
    base = rule.split("|")[0]
    if base.startswith("VOTE"):
        try:
            k = int(base[4:].split("/")[0])          # "VOTE3/4" -> 3
        except ValueError:
            raise ScanQuorumInternalError("unparseable VOTE rule %r -- refusing to count it" % rule)
        return EXACT if k >= 2 else UNCONFIRMED      # k == 1 is not a quorum
    if base in ("SEP", "SEP=", "NUM"):
        return SUBSTANCE
    if base in ("LEX", "PATTERN"):
        return RULED
    if base in ("DISPUTED", "MEDOID_FLAG", "ONLY_ONE", "EMPTY"):
        return UNCONFIRMED
    raise ScanQuorumInternalError(
        "UNKNOWN RULE %r in the evidence. Add it to classify() in build.py and decide "
        "deliberately which bucket it belongs to. Refusing to guess -- guessing here is "
        "how the header came to overstate by eleven points." % rule)


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _available_engines():
    """Adapter names that exist in this installation, for the error message.

    A refusal that does not say what the legal values were is a refusal the
    caller has to go read the source to act on."""
    d = pathlib.Path(__file__).parent / "engines"
    return sorted(p.stem for p in d.glob("*.py") if not p.stem.startswith("_"))


def _find_spec(name):
    try:
        return importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return None


def resolve_engines(names):
    """Import every requested adapter WITHOUT running it: (modules, missing, unknown).

    🔴 v0.3.1. In 0.3.0 importing an adapter and running its OCR were one loop.
    Both refusals -- an unknown name, fewer than two engines -- therefore came
    AFTER every valid engine had read the whole document, and after the progress
    callback had written `<stem>.progress.json` next to the output. The refusal
    then said "Nothing was written". Measured on 0.3.0: `--engines
    rapidocr_multi,tesserct` read the document, left `tiny.progress.json` with
    "finished": true, and exited 2. Every one of the nine reviews of the release
    found it.
    Resolving first lets `build()` refuse before it opens the PDF, creates a
    directory or runs an engine.

    Whether a name is unknown is decided by whether the adapter MODULE exists,
    no longer by reading the ImportError's `name`. With that test an adapter
    whose dependency had the same name would be filed as a typo, and a name
    like "..build" as a missing dependency.

    🔴 v0.3.0. TWO FAILURES USED TO LOOK IDENTICAL HERE and both landed in
    `missing`, where the caller could only print them:

      * `tesseract` -- the adapter exists, the binary is not installed. That is a
        MACHINE fact. Carrying on with the remaining voters is correct.
      * `tesserct`  -- there is no such adapter. That is a CALLER fact: a typo, or
        a value of the wrong type. Carrying on is never correct, because the
        caller believes it asked for an engine that is now silently absent.

    They are separated so `build()` can refuse the second while tolerating the
    first. `unknown` holds only the second kind.

    The `isinstance` guard is the same defect one level up. `engines="tesseract"`
    -- or, as actually measured, `engines=` receiving a filesystem path -- is a
    perfectly good iterable of single characters, and every character became an
    "engine that is not installed". Nine words of type check for a run that
    otherwise completes, reports success, and means nothing.
    """
    if isinstance(names, (str, bytes)):
        raise TypeError(
            "engines= must be a sequence of engine NAMES, not a string. Got %r. "
            "A string is iterable, so this would have been read one character at a "
            "time and every character reported as a missing engine, leaving the run "
            "with no OCR voter at all. Pass a tuple: engines=(%r,)"
            % (names, names if isinstance(names, str) else names.decode("ascii", "replace")))
    names = tuple(names)
    bad = [n for n in names if not isinstance(n, str)]
    if bad:
        raise TypeError("engines= must hold engine NAMES as strings; got %r. Available "
                        "adapters: %s" % (bad, ", ".join(_available_engines())))
    mods, missing, unknown = {}, [], []
    for n in dict.fromkeys(names):          # a name listed twice is still ONE voter
        adapter = "scanquorum.engines." + n
        if not n.isidentifier() or _find_spec(adapter) is None:
            unknown.append((n, "no such engine adapter"))
            continue
        try:
            # The adapters import rapidocr / PIL / the Tesseract binary at module
            # scope, so a missing dependency shows up here, before any OCR.
            mods[n] = importlib.import_module(adapter)
        except Exception as e:
            missing.append((n, "adapter present, dependency missing: %r" % e))
    return mods, missing, unknown


def run_engines(mods, pdf, dpi, progress, timing=None):
    """Run resolved adapters: (loaded, missing).

    `loaded` maps engine_name -> {page: {"boxes": [{"t":text,"b":bbox,"s":conf}]}}.
    An adapter that raises is reported in `missing` and omitted. It is never
    faked and never silently replaced by another engine's output.
    `timing`, when a dict, receives each adapter's wall-clock seconds (P24).
    """
    out, missing = {}, []
    for n, mod in mods.items():
        t = time.time()
        try:
            out[n] = mod.run(pdf, dpi=dpi, progress=progress)
        except Exception as e:
            missing.append((n, repr(e)[:120]))
        if timing is not None:
            timing[n] = round(time.time() - t, 3)
    return out, missing


def load_engines(names, pdf, dpi, progress):
    """Resolve and run in one call: (loaded, missing, unknown), the 0.3.0 interface.
    `build()` does not use it, because it refuses between the two steps."""
    mods, missing, unknown = resolve_engines(names)
    out, failed = run_engines(mods, pdf, dpi, progress)
    return out, missing + failed, unknown


def _page_words(pg):
    """The PDF's own words, in the coordinates of the page AS DISPLAYED.

    🔴 v0.3.1. PyMuPDF returns `get_text()` coordinates for the UNROTATED page
    (documented since 1.17.0), but every OCR adapter reads a rendered pixmap,
    which is the page as displayed. On a page with /Rotate 90 or 270 no PDF word
    fell inside any OCR box, so OCR never confirmed a single word there; and from
    0.3.0 every OCR line on such a page was also an "orphan", so the page's text
    was emitted twice. Measured on 0.3.0, one line rotated by 90 or 270: the
    sentence twice in the body, `words` 5 where it should be 4,
    `agreed_exactly` 1 where it should be 4. `rotation_matrix` maps unrotated to
    displayed coordinates. Every bbox in the evidence of a rotated page is
    therefore in display space, which is also the space `get_pixmap(clip=)`
    reads, so `verify_ai` crops the right region. Unrotated pages are unchanged.
    """
    words = pg.get_text("words")
    if not pg.rotation:
        return words
    import pymupdf
    m = pg.rotation_matrix
    out = []
    for w in words:
        r = pymupdf.Rect(w[:4]) * m
        out.append((r.x0, r.y0, r.x1, r.y1) + tuple(w[4:]))
    return out


def _too_few(loaded, engines, missing):
    return ("%d OCR engine(s) loaded (%s); at least 2 are needed for any quorum. "
            "Requested: %s. Unavailable: %s. Nothing was written -- a run with no "
            "quorum would be the PDF's own text layer wearing this tool's header. "
            "Pass strict=False if you deliberately want that."
            % (len(loaded), ", ".join(sorted(loaded)) or "none",
               ", ".join(engines), "; ".join("%s (%s)" % (n, w) for n, w in missing) or "none"))


def _orphan_boxes(frame, owner):
    """Frame boxes that own no PDF word and are not already covered by one that does.

    🔴 v0.3.0, and the whole of the MIXED-page repair. See the note at
    ORPHAN_MIN_COVER. `layout.assign()` hands each word to the single nearest line
    box, so "owns nothing" has two very different causes and only one of them is
    interesting:

      * the box sits over an IMAGE -- the PDF layer has no words there because the
        text is pixels. This is the case worth emitting, and it is the one the
        v0.2.2 fix missed on every page that also had a stamp or a header.
      * the box OVERLAPS a box that won the words. `layout.assign` was written
        precisely because overlapping detections used to emit the same word once
        per covering line ('On On On November November November', one document
        inflated 1.29x). Emitting the loser as an orphan would reintroduce that
        bug through the back door, so it is filtered here by area coverage.

    Returns the indices into `frame`, in the original order.
    """
    owned = [frame[i]["b"] for i in owner if owner.get(i)]
    out = []
    for bi, fb in enumerate(frame):
        if owner.get(bi):
            continue
        if _union_cover(fb["b"], owned) < ORPHAN_MIN_COVER:
            out.append(bi)
    return out


def _union_cover(box, others):
    """Fraction of `box` covered by the UNION of `others`.

    🔴 THE FIRST VERSION OF THIS TOOK THE MAXIMUM OVER ONE BOX AT A TIME, and an
    outside reviewer refuted it on the same day it was written. Two owned boxes
    covering 30 % and 40 % of DIFFERENT parts of an orphan leave 70 % of it
    accounted for, while `max` sees 0.40, reads that as "mostly uncovered" and
    emits the orphan anyway -- reintroducing the exact double-emission this
    filter exists to prevent. A weaker check in the place whose whole job is to
    be the check.

    Exact, not approximate, by coordinate compression: the union's area is the
    sum of the elementary cells of the grid formed by every rectangle edge, kept
    when the cell falls inside at least one rectangle. Line boxes on a page
    number in the hundreds and the clipped list here is normally two or three,
    so the O(n^3) worst case never arrives; and an exact answer removes a
    tuning parameter rather than adding one.
    """
    x0, y0, x1, y1 = box
    area = (x1 - x0) * (y1 - y0)
    if area <= 0:
        return 1.0                     # a degenerate box is never worth emitting
    clipped = []
    for ob in others:
        cx0, cy0 = max(x0, ob[0]), max(y0, ob[1])
        cx1, cy1 = min(x1, ob[2]), min(y1, ob[3])
        if cx1 > cx0 and cy1 > cy0:
            clipped.append((cx0, cy0, cx1, cy1))
    if not clipped:
        return 0.0
    xs = sorted({c for r in clipped for c in (r[0], r[2])})
    ys = sorted({c for r in clipped for c in (r[1], r[3])})
    covered = 0.0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2.0, (ys[j] + ys[j + 1]) / 2.0
            for r in clipped:
                if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]:
                    covered += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
                    break
    return covered / area


def _emit_pure_scan_page(pi, frame, frame_engine, ocr, granularity, lex, colf=None):
    """Line-level records for a page whose PDF has no text layer.

    The word-anchored path in `build()` iterates over `pg.get_text("words")`. On a
    pure scan that list is empty, and the whole voting loop does zero work: an .md
    file is written with a valid YAML header and an empty body while every engine's
    boxes are silently discarded. This function replaces that empty output.

    Voting is LINE-to-LINE because the pipeline has no per-word anchors on this
    page. For every line box the frame engine drew, the other engines' readings
    are collected by IoU (for line-granularity engines) or by aggregating words
    whose centres fall inside the frame box (for word engines like tesseract).
    The same `vote.decide` cascade then runs on the candidate map, exactly as in
    the word path -- so LEX still cannot promote a Capitalised token, PATTERN
    still requires digit-match from at least one other engine, and MEDOID still
    flags rather than accepts. Every rule tag is suffixed with "|NO_LAYER" so a
    downstream reader can tell this row was decided without a PDF anchor.

    Returns (rows, per_rule_counter). The rows have the same shape as the word
    path's records so the outer pipeline's `classify` / bucket accounting and
    the unconfirmed-index writer work unchanged.
    """
    import collections
    rows, stats = [], collections.Counter()
    for fb in sorted(frame, key=lambda b: (round(b["b"][1], 1), b["b"][0])):
        fb_box = fb["b"]
        cands = {frame_engine: fb["t"]}
        x0, y0, x1, y1 = fb_box
        for n in sorted(ocr):
            if n == frame_engine:
                continue
            boxes = ocr[n].get(str(pi), {}).get("boxes", [])
            if not boxes:
                continue
            if granularity.get(n) == "word":
                inside = []
                for wb in boxes:
                    wb_box = wb["b"]
                    cx, cy = (wb_box[0] + wb_box[2]) / 2, (wb_box[1] + wb_box[3]) / 2
                    if x0 <= cx <= x1 and y0 <= cy <= y1:
                        inside.append((wb_box[0], wb["t"]))
                if inside:
                    cands[n] = " ".join(t for _, t in sorted(inside))
            else:
                best_iou, best_t = 0.0, None
                for ob in boxes:
                    v = layout.iou(fb_box, ob["b"])
                    if v > best_iou:
                        best_iou, best_t = v, ob["t"]
                if best_iou >= PURE_SCAN_IOU_THR and best_t:
                    cands[n] = best_t
        chosen, rule, who = vote.decide(cands, lex)
        if chosen is None:
            # DISPUTED at line level. Emit the frame engine's version so the .md
            # is not lossy, and let the unconfirmed index flag it. This matches
            # the word-path convention where `vote.collapse` is applied.
            chosen = vote.collapse(fb["t"])
            rule = "DISPUTED"
            who = frame_engine
        # Suffix every rule with |NO_LAYER so a reviewer knows the row came from
        # OCR only. `classify()` splits on "|" and reads the base, so bucket
        # accounting is unaffected.
        rule = rule + "|NO_LAYER"
        rec = {"page": pi, "bbox": [round(x, 1) for x in fb_box],
               "col": 0 if colf is None else colf(fb_box),
               "y": fb_box[1], "x": fb_box[0], "chosen": chosen,
               "rule": rule, "who": who}
        rec.update(cands)
        rows.append(rec)
        stats[rule] += 1
    return rows, stats


def build(pdf, engines=("rapidocr_multi", "rapidocr_en", "tesseract"),
          dpi=300, out_dir=None, lexicon=None, heartbeat=900,
          strict=True, orphan_lines=True, dump_raw=None):
    """Run the pipeline over one PDF.

    dump_raw      -- a folder: write `<stem>.raw.json` there with every engine's
                     readings, timings and versions, taken after OCR and before
                     any voting, so `replay()` can rebuild the three files with
                     no OCR (P24 step 1). It never changes a byte of the outputs.

    strict        -- refuse to produce output that cannot be called a quorum:
                     an unknown engine name, or fewer than two OCR engines
                     loaded, raises instead of printing a warning. See
                     `ScanQuorumInsufficientEngines`. Pass False to opt back
                     into the pre-0.3.0 behaviour deliberately.
    orphan_lines  -- emit OCR lines that the PDF's own text layer does not
                     cover (a stamped scan: header in the layer, letter in an
                     image). See `_orphan_boxes`. Pass False for the exact
                     v0.2.2 emission.

    Every refusal raises a `ScanQuorumRefusal` and writes nothing. v0.3.1: the
    PDF is closed on every way out. 0.3.0 closed it only on success, and on
    Windows an open handle locks the file -- found by this release's own test,
    whose temporary directory could not be deleted after an internal error.
    """
    opened = []
    try:
        return _build(pdf, engines, dpi, out_dir, lexicon, heartbeat, strict,
                      orphan_lines, opened, dump_raw=dump_raw)
    finally:
        for d in opened:
            if not d.is_closed:
                d.close()


def _build(pdf, engines, dpi, out_dir, lexicon, heartbeat, strict, orphan_lines, opened,
           dump_raw=None, replayed=None):
    import pymupdf
    pdf = pathlib.Path(pdf)
    # 🔴 v0.3.1. Everything that can be refused without reading the document is
    # refused HERE, before the PDF is opened, a directory is created or an engine
    # runs. See `resolve_engines` for what 0.3.0 did instead.
    if replayed is None:
        if not isinstance(engines, (str, bytes)):
            engines = tuple(engines)            # a generator would be spent by the resolver
        mods, missing, unknown = resolve_engines(engines)
    else:
        # Replay (P24): the engine states come from the recording. No adapter is
        # imported -- the real ones import rapidocr or look for the Tesseract
        # binary at module scope -- so a name stands where a module stood, and
        # nothing below runs one. Everything after OCR is the code of a build.
        rec_e = replayed["engines"]
        engines = tuple(rec_e["requested"])
        mods = dict.fromkeys(rec_e["resolved"])
        missing = [tuple(x) for x in rec_e["missing_before_run"]]
        unknown = [tuple(x) for x in rec_e["unknown_name"]]
    # 🔴 v0.3.0. An engine name that does not exist is the caller's error, and it
    # is fatal in strict mode even if other engines loaded: the caller asked for
    # a specific set of voters and is about to be handed a different one without
    # being told in any way a program can read.
    for n, why in unknown:
        print("  🔴 NO SUCH ENGINE: %-16s %s" % (n, why))
    if unknown and strict:
        raise ScanQuorumUnknownEngine(
            "unknown engine name(s): %s. Available adapters: %s. "
            "Nothing was written. Pass strict=False to run with the rest anyway."
            % (", ".join(n for n, _ in unknown), ", ".join(_available_engines())))
    if len(mods) < 2 and strict:
        for n, why in missing:
            print("  🔴 engine NOT available: %-16s %s" % (n, why))
        raise ScanQuorumInsufficientEngines(_too_few(mods, engines, missing))
    try:
        doc = pymupdf.open(pdf)
    except Exception as e:
        raise ScanQuorumUnreadableInput(
            "cannot open %s: %s. Nothing was written." % (pdf, e)) from e
    opened.append(doc)
    if doc.needs_pass:
        doc.close()
        raise ScanQuorumUnreadableInput(
            "%s is encrypted and no password was given. Nothing was written." % pdf.name)
    if replayed is not None and doc.page_count != replayed["source"]["page_count"]:
        doc.close()
        raise ScanQuorumUnreadableInput(
            "%s has %d pages; the recording has %d. Nothing was written."
            % (pdf.name, doc.page_count, replayed["source"]["page_count"]))

    out_dir = pathlib.Path(out_dir or pdf.parent)
    made_dir = not out_dir.exists()
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = pdf.stem
    # P24. The recording is checked BEFORE any engine runs (as in 0.3.1: a refusal
    # meant to come before the expensive step must be tested with an input where
    # that step could start). Hours of OCR followed by "cannot write the dump" is
    # the one outcome --dump-raw must never have.
    dump_dir = None
    if dump_raw is not None and replayed is None:
        dump_dir = pathlib.Path(dump_raw)
        why = None
        try:
            json.dumps(lexicon)
        except (TypeError, ValueError) as e:
            why = "the lexicon cannot be recorded as JSON (%s)" % e
        if why is None:
            try:
                dump_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryFile(dir=str(dump_dir)):
                    pass
            except OSError as e:
                why = "the folder %s cannot be written (%s)" % (dump_dir, e)
        if why:
            doc.close()
            if made_dir:
                try:
                    out_dir.rmdir()
                except OSError:
                    pass
            raise ScanQuorumBadOption("--dump-raw: %s. Nothing was written and no engine ran." % why)
    t0 = time.time()
    last_beat = [t0]
    wrote_progress = [False]
    # P24: every stage is timed from its OWN start. The estimate used to
    # divide the current stage's pages by the time since the BUILD started, so the
    # second and third engines inherited the first one's hours.
    plan = ["voting"] if replayed is not None else list(mods) + ["voting"]
    stages = {}                       # name -> {"t0", "t_last", "done", "total"}
    clock = [t0]                      # when the previous page of any stage ended
    page_seconds = {}                 # stage -> seconds of each page, for the recording

    def _rate(st):
        return (st["t_last"] - st["t0"]) / st["done"] if st and st["done"] else None

    def progress(done, total, what="", final=False, extra=None):
        """Long runs must leave a trace on disk, not only on a terminal nobody is
        watching. Without this, a stalled run and a slow run look identical.

        v0.3.1: "finished" is true only in the record written after the output
        files exist. In 0.3.0 it was `done >= total` of whichever stage reported,
        so the first engine to finish its pages declared the whole run finished
        while the next engine had not started.

        P24: `minutes_left` = this stage at its own page rate, plus every engine
        not yet started at the mean page rate of the engines already finished in
        this run (the running one's when none has); voting is not in it. Each
        stage's measured rate is in `stages`, so the figure can be checked. The
        file is replaced atomically, never rewritten in place."""
        now = time.time()
        if what and not final:
            st = stages.get(what)
            if st is None:
                st = stages[what] = {"t0": clock[0], "t_last": clock[0], "done": 0, "total": total}
            if done > st["done"]:
                page_seconds.setdefault(what, []).append(round(now - clock[0], 3))
                st["done"], st["t_last"] = done, now
            st["total"] = total
        clock[0] = now
        if not final and now - last_beat[0] < heartbeat and done < total:
            return
        last_beat[0] = now
        pct = 100.0 * done / max(total, 1)
        rate = _rate(stages.get(what))
        cur = stages.get(what)
        stage_left = rate * (cur["total"] - cur["done"]) if rate is not None else None
        finished = [_rate(s) for n, s in stages.items()
                    if n not in ("voting", what) and s["done"] and s["done"] >= s["total"]]
        per_page = (sum(finished) / len(finished) if finished
                    else (rate if what != "voting" else None))
        pending = [n for n in plan if n not in stages and n != "voting"]
        if final:
            left = 0.0
        elif stage_left is None or (pending and per_page is None):
            left = None
        else:
            left = stage_left + len(pending) * doc.page_count * (per_page or 0.0)
        names = plan + [n for n in stages if n not in plan]
        rec = {"stage": what, "done": done, "total": total, "percent": round(pct, 1),
               "minutes_left": None if left is None else round(left / 60.0, 1),
               "stage_minutes_left": None if stage_left is None else round(stage_left / 60.0, 1),
               "stages": [{"stage": n,
                           "state": ("pending" if n not in stages
                                     else "done" if stages[n]["done"] >= stages[n]["total"]
                                     else "running" if n == what and not final else "stopped"),
                           "done": stages[n]["done"] if n in stages else 0,
                           "seconds_per_page": (None if _rate(stages.get(n)) is None
                                                else round(_rate(stages[n]), 2))}
                          for n in names],
               "eta_basis": "this stage at its own page rate, plus each engine not yet started at "
                            "the mean page rate of the engines finished in this run (the running "
                            "one's if none has); voting not included",
               "finished": final,
               "stale_if_older_than_seconds": heartbeat * 2,
               "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if extra:
            rec.update(extra)
        raw.atomic_write(out_dir / (stem + ".progress.json"), json.dumps(rec, indent=1).encode("utf-8"))
        wrote_progress[0] = True
        if final:
            print("  [%5.1f%%] %s  %d/%d" % (pct, what, done, total))
        else:
            print("  [%5.1f%%] %s  %d/%d  ~%s min left in this stage, %s min in all"
                  % (pct, what, done, total,
                     "?" if stage_left is None else "%.0f" % (stage_left / 60.0),
                     "?" if left is None else "~%.0f" % (left / 60.0)))

    meta = doc.metadata or {}
    if replayed is None:
        print("scanquorum build v%s" % VERSION)
    else:
        print("scanquorum replay v%s -- no OCR: engine readings from %s (recorded %s)"
              % (VERSION, front_matter.for_terminal(replayed["_replay_source"]["file"]),
                 replayed.get("created_utc", "?")))
    # 🔴 v0.3.2. The file name and the metadata belong to the document under
    # inspection, and they went to the terminal raw: an escape sequence in a
    # producer string could clear the screen or retitle the window, and a bidi
    # override could make the console show other text than the file holds.
    # Escaped the same way as in the header (front_matter.for_terminal).
    print("  document : %s (%d pages)" % (front_matter.for_terminal(pdf.name), doc.page_count))
    print("  existing text layer produced by: %s / %s"
          % (front_matter.for_terminal(meta.get("producer") or "-"),
             front_matter.for_terminal(meta.get("creator") or "-")))

    engine_seconds = {}
    missing_before = list(missing)
    if replayed is None:
        clock[0] = t_ocr = time.time()
        ocr, failed = run_engines(mods, pdf, dpi, progress, timing=engine_seconds)
        ocr_seconds = time.time() - t_ocr
    else:
        ocr = replayed["observations"]
        failed = [tuple(x) for x in replayed["engines"]["failed_while_running"]]
    missing = missing + failed
    # Each adapter declares whether it returns line boxes or word boxes.
    # Defaulting to "line" is the safe side: a word engine mistaken for a line
    # engine still aligns correctly, the reverse silently mutes the voter.
    granularity = {}
    for n in ocr:
        if replayed is not None:
            granularity[n] = replayed["engines"]["granularity"][n]     # recorded, not imported
            continue
        mod = __import__("scanquorum.engines." + n, fromlist=["GRANULARITY"])
        granularity[n] = getattr(mod, "GRANULARITY", "line")

    for n, why in missing:
        print("  🔴 engine NOT available: %-16s %s" % (n, why))
    used = ["pdf_layer"] + sorted(ocr)
    print("  engines voting: %d  (%s)" % (len(used), ", ".join(used)))
    # 🔴 THIS WARNING WAS OFF BY ONE, AND AN OUTSIDE REVIEWER FOUND IT.
    # `used` includes "pdf_layer", so on the commonest configuration -- Tesseract
    # not installed, two RapidOCR voters present -- len(used) is exactly 3 and the
    # warning never fired. That is the install most people will have, and it is
    # precisely the one that needed warning: the two RapidOCR voters SHARE A
    # DETECTOR, so "three engines" there is the PDF layer plus roughly one and a
    # bit opinions. Counting voters is not the same as counting independence.
    CORRELATED = CORRELATED_GROUPS
    independent = len(ocr)
    for group in CORRELATED:
        overlap = group & set(ocr)
        if len(overlap) > 1:
            independent -= len(overlap) - 1
    print("  independent OCR opinions: %d (voters that do not share a detector)" % independent)
    if len(ocr) < 2:
        print("  ⚠  fewer than two OCR engines besides the PDF's own text layer.")
        print("     There is no quorum here at all -- treat every word as unconfirmed.")
        # 🔴 v0.3.0. Until now this printed and carried on. See the docstring of
        # ScanQuorumInsufficientEngines for the run that made it a defect rather
        # than a nicety: exit 0, a normal result dict, and `page.get_text()`
        # dressed as an ensemble result. A warning nobody is reading is not a
        # report, and this tool's whole claim is that it reports.
        if strict:
            # v0.3.1. Reached only when an adapter imported and then failed while
            # running, e.g. its model could not be downloaded. The other engines
            # have run by now, so take back what this run wrote: a refusal that
            # says "nothing was written" must leave nothing behind.
            doc.close()
            pj = out_dir / (stem + ".progress.json")
            if wrote_progress[0] and pj.exists():
                pj.unlink()
            if made_dir:
                try:
                    out_dir.rmdir()                 # only if it is still empty
                except OSError:
                    pass
            raise ScanQuorumInsufficientEngines(_too_few(ocr, engines, missing))
    elif independent < 3:
        print("  ⚠  only %d INDEPENDENT OCR opinions." % independent)
        for group in CORRELATED:
            if len(group & set(ocr)) > 1:
                print("     %s share a text detector, so they are nearer one voter than two;"
                      % " and ".join(sorted(group & set(ocr))))
                print("     their agreement is weaker evidence than the count suggests.")
        print("     Install Tesseract for a voter that draws its own boxes.")

    # P24 step 1. The recording is taken HERE: after every engine has run
    # and after the last refusal, before layout and voting. So a crash anywhere
    # after this point still leaves the hours of OCR on disk, and `replay` can run
    # the fixed code over them.
    if dump_dir is not None:
        _write_recording(dump_dir / (stem + raw.SUFFIX), pdf, doc, engines, mods,
                         missing_before, failed, unknown, ocr, granularity, dpi, strict,
                         orphan_lines, lexicon, engine_seconds, page_seconds, ocr_seconds)
    clock[0] = time.time()                  # the voting stage is timed from here

    lex = lexicon if lexicon is not None else {}
    ev, unconf, stats = [], [], collections.Counter()
    frames_used = {}
    pages_md = []
    # 🔴 Number of pages that fell into the pure-scan emission path (see the
    # comment at PURE_SCAN_IOU_THR near the top). Reported in the header so a
    # downstream reader can tell WHY the .md's line granularity is coarser than
    # the word-anchored path would have produced. On the corpus this bug was
    # found on, this number equals doc.page_count for every failing document.
    pure_scan_pages = 0
    # 🔴 v0.3.0. Pages no engine saw at all used to be counted into
    # `frames_used` under the key None -- see the guard at the frame selection
    # below. Counted separately, where it is a fact about the document rather
    # than a corrupt entry in a metadata dict.
    pages_without_ocr = 0
    # v0.3.0. Lines emitted by the MIXED-page repair (see ORPHAN_MIN_COVER), and
    # how many pages produced any. Both go in the header: on a page with a stamp
    # over a scanned letter these are the body of the document, and a reader who
    # sees `orphan_lines: 0` on a document they know is scanned has learnt that
    # the repair did not fire and the .md is the stamp only.
    orphan_line_rows = 0
    orphan_line_pages = 0

    for pi in range(doc.page_count):
        pg = doc[pi]
        words = _page_words(pg)             # v0.3.1: display space, as the engines see it
        # 🔴 A FIFTH ORDERING DEPENDENCE, found by a third outside reviewer -- and
        # this one lives OUTSIDE the voter, where the parity test cannot see it.
        # This used to be `for n in sorted(ocr)`, i.e. the frame was whichever
        # engine sorted first ALPHABETICALLY. The frame decides the line boxes, and
        # the line boxes decide which words are compared with which, before
        # decide() is ever called. So installing or removing an engine could change
        # the answer for reasons that have nothing to do with what it read.
        #
        # Now the preference is stated, in this constant, and the engine that was
        # actually used is recorded in the sidecar header -- so two runs that
        # disagree can be told apart without rerunning them.
        frame, frame_engine = None, None
        for n in list(FRAME_PREFERENCE) + sorted(ocr):
            b = ocr.get(n, {}).get(str(pi), {}).get("boxes")
            if b:
                frame, frame_engine = b, n
                break
        # 🔴 v0.3.0 CRASH, FOUND BY READING RATHER THAN BY A FAILING RUN, and it
        # only fires on documents with a blank page. `frame_engine` is None when
        # no engine produced a box for this page -- a blank verso, a full-page
        # photograph, a separator sheet. The old line counted that None as a
        # frame engine, so `frames_used` grew a None key; then, at the end of the
        # run, the header does
        #     max(sorted(frames_used.items()), key=...)
        # and `sorted` compares None with 'rapidocr_en' -> TypeError. The run dies
        # AFTER every engine has finished, in the metadata, over a field that
        # merely records what happened. Blank pages are ordinary in scanned
        # exhibits, which is exactly the corpus 0.2.2 was written for.
        if frame is None:
            pages_without_ocr += 1
        else:
            frames_used[frame_engine] = frames_used.get(frame_engine, 0) + 1
        if frame is None:
            # No OCR saw this page. Keep the existing layer, mark it unconfirmed.
            for w in words:
                rec = {"page": pi, "bbox": [round(x, 1) for x in w[:4]],
                       "pdf_layer": w[4], "chosen": vote.collapse(w[4]),
                       "rule": "ONLY_ONE|NO_OCR", "who": "pdf_layer"}
                ev.append(rec)
                unconf.append(rec)
                stats["ONLY_ONE|NO_OCR"] += 1
            pages_md.append((pi, " ".join(w[4] for w in words)))
            progress(pi + 1, doc.page_count, "voting")
            continue

        # 🔴 PURE-SCAN PATH. Before v0.2.2 the loop below dropped straight into
        # `layout.assign(frame, words)`, which with `words == []` returns an
        # empty owner mapping; every subsequent `for bi in order` iteration
        # then read `owner.get(bi, []) == []` and emitted nothing. On a real
        # scanned page (no text layer at all) this meant the OCR engines ran to
        # completion and their output was thrown away. See the comment at the
        # top of this file for the corpus this was found on.
        if not words:
            pure_scan_pages += 1
            page_rows, page_stats = _emit_pure_scan_page(
                pi, frame, frame_engine, ocr, granularity, lex)
            # v0.3.0: `classify` decides, not a second hand-written copy of its
            # rule list. See the note on `classify` -- the two copies disagreed
            # about EMPTY and about VOTE1/n, and the disagreement surfaced as a
            # failed assert at the end of the run rather than here.
            for rec in page_rows:
                if classify(rec["rule"]) == UNCONFIRMED:
                    unconf.append(rec)
            ev.extend(page_rows)
            stats.update(page_stats)
            pages_md.append((pi, "\n".join(r["chosen"] for r in page_rows if r["chosen"])))
            progress(pi + 1, doc.page_count, "voting")
            continue

        cut = layout.gutter([b["b"] for b in frame], pg.rect.width)
        colf = (lambda bb: 0) if cut is None else (lambda bb: 0 if (bb[0] + bb[2]) / 2 < cut else 1)
        owner = layout.assign(frame, words)
        idx = {n: layout.BoxIndex(ocr[n].get(str(pi), {}).get("boxes", [])) for n in ocr}
        order = sorted(range(len(frame)),
                       key=lambda i: (colf(frame[i]["b"]), round(frame[i]["b"][1], 1), frame[i]["b"][0]))
        rows, used_w = [], set()

        for bi in order:
            wis = sorted(owner.get(bi, []))
            used_w.update(wis)
            a_tok = [words[wi][4] for wi in wis]

            # 🔴 GRANULARITY. Neural OCR returns LINE boxes; Tesseract returns WORD
            # boxes. Looking a single word's box up in a line index gives an IoU of
            # roughly word-area over line-area -- almost always under threshold --
            # so the engine returns None for nearly every word and silently stops
            # voting. Measured when this was wrong: VOTE4/4 collapsed from 77 % to
            # 0.3 %, and VOTE2/2 rose to 76 %, i.e. two of four voters had quietly
            # left the room while the output still looked healthy.
            #
            # So line engines are matched line-to-line and their token SEQUENCE is
            # aligned against the word sequence; word engines are looked up
            # directly by box.
            seqs = {}
            for n in sorted(ocr):
                if granularity.get(n) == "word":
                    continue
                best, bt = 0.0, None
                for ob in ocr[n].get(str(pi), {}).get("boxes", []):
                    v = layout.iou(frame[bi]["b"], ob["b"])
                    if v > best:
                        best, bt = v, ob
                toks = bt["t"].split() if (bt and best > 0.3) else []
                seqs[n] = vote.align(a_tok, toks) if toks else {}

            for i, wi in enumerate(wis):
                w = words[wi]
                box = (w[0], w[1], w[2], w[3])
                cands = {"pdf_layer": w[4]}
                for n in sorted(ocr):
                    if granularity.get(n) == "word":
                        cands[n] = idx[n].at(box)[0]
                    else:
                        m = seqs.get(n, {}).get(i, [])
                        # Exactly one aligned token, or nothing. An ambiguous
                        # alignment is dropped rather than guessed: comparing a
                        # word against its neighbour manufactures disagreement,
                        # and disagreement costs a person's time.
                        cands[n] = m[0] if len(m) == 1 else None
                chosen, rule, who = vote.decide(cands, lex)
                rec = {"page": pi, "bbox": [round(x, 1) for x in box], "col": colf(box),
                       "y": box[1], "x": box[0], "chosen": chosen, "rule": rule, "who": who}
                rec.update(cands)
                # 🔴 EVERY word not carried by a quorum belongs in the unconfirmed
                # index -- not only the contested ones. An outside reviewer caught
                # the header claiming that anything absent from this index had been
                # read identically by two engines, which was false for every
                # ONLY_ONE word (~340 per document: running heads, margins, gutters
                # that layout analysis discards). A machine-readable warning that is
                # false is worse than no warning, because it is believed.
                if classify(rule) == UNCONFIRMED:
                    if chosen is None:
                        rec["chosen"] = vote.collapse(w[4])
                    unconf.append(rec)
                rows.append(rec)
                stats[rule] += 1

        # 🔴 v0.3.0. THE MIXED PAGE -- see the long note at ORPHAN_MIN_COVER.
        # Everything above this point can only emit text the PDF layer already
        # had, because every emission is anchored to a word in `words`. On a
        # stamped scan that is the stamp and nothing else, while `frame` holds
        # the OCR's reading of the whole letter. Those frame boxes that own no
        # word are that letter. They are voted line-to-line by the same cascade
        # the pure-scan path uses, and tagged |NO_LAYER for the same reason.
        if orphan_lines:
            orphans = _orphan_boxes(frame, owner)
            if orphans:
                orphan_rows, orphan_stats = _emit_pure_scan_page(
                    pi, [frame[bi] for bi in orphans], frame_engine, ocr,
                    granularity, lex, colf=colf)
                for rec in orphan_rows:
                    if classify(rec["rule"]) == UNCONFIRMED:
                        unconf.append(rec)
                rows.extend(orphan_rows)
                stats.update(orphan_stats)
                if orphan_rows:
                    orphan_line_rows += len(orphan_rows)
                    orphan_line_pages += 1

        for wi, w in enumerate(words):
            if wi in used_w:
                continue
            box = (w[0], w[1], w[2], w[3])
            rec = {"page": pi, "bbox": [round(x, 1) for x in box], "col": colf(box),
                   "y": box[1], "x": box[0], "pdf_layer": w[4],
                   "chosen": vote.collapse(w[4]), "rule": "ONLY_ONE|OCR_BLIND",
                   "who": "pdf_layer"}
            rows.append(rec)
            unconf.append(rec)
            stats["ONLY_ONE|OCR_BLIND"] += 1

        rows.sort(key=lambda r: (r["col"], round(r["y"], 1), r["x"]))
        ev.extend(rows)
        pages_md.append((pi, " ".join(r["chosen"] for r in rows if r["chosen"])))
        progress(pi + 1, doc.page_count, "voting")

    # ---------------- outputs ------------------------------------------------
    # 🔴 A QUORUM OF CORRELATED VOTERS IS NOT A QUORUM. Found by a fourth outside
    # reviewer, and it is sharper than the console warning fixed earlier: that one
    # was about what the run PRINTS, this one is about the NUMBER itself. A 2-of-3
    # majority carried by rapidocr_multi + rapidocr_en is one shared text detector
    # agreeing with itself, and counting it as two independent confirmations is the
    # same overstatement the tool exists to catch elsewhere.
    # 🔴 A DETERMINISTIC REPAIR IS NOT A VOTE, AND THIS FIELD CALLED IT ONE.
    #
    # Until v1.1 `accepted_by_quorum` counted VOTE* together with SEP/NUM/LEX/
    # PATTERN. Measured on the 41-page EOIR index, that is 29,160 of 29,853 words
    # (97.68 %) reported as "read identically by at least two independent OCR
    # engines" -- while the number of words that actually won a vote is 25,838
    # (86.55 %). An eleven-point overstatement, in the machine-readable header, in
    # the one field a downstream model is most likely to trust, in a tool whose
    # entire pitch is that it does not overstate.
    #
    # LEX is the clearest case: it picks the candidate that appears in a lexicon.
    # That is a dictionary breaking a tie, not a second engine agreeing. PATTERN
    # is a regex doing the same. Both are defensible ways to choose; neither is
    # corroboration, and the difference is the whole product.
    #
    # So the three buckets below PARTITION the corpus and the assert proves it.
    # `classify` is deliberately total: an unrecognised rule raises instead of
    # falling into a bucket, because the previous version's failure mode was
    # exactly a rule quietly landing on the flattering side of the line.
    # The buckets are ordered from strongest evidence to none, and the DIFFERENCE
    # between the first two is the one that matters most in this corpus: `SEP`
    # means the engines agreed on the digits and disagreed on the punctuation, and
    # a punctuation disagreement in a case citation is `12-869` against `12369`.
    # Folding that into "read identically" is precisely the claim we cannot make.
    # `classify` and the four bucket names now live at module level -- see the
    # note on that function. They were defined HERE, after the loop that had to
    # agree with them, and the two definitions of "unconfirmed" drifted apart.
    counts = {EXACT: 0, SUBSTANCE: 0, RULED: 0, UNCONFIRMED: 0}
    weak = 0
    for r in ev:
        bucket = classify(r.get("rule", ""))
        counts[bucket] += 1
        if bucket == EXACT:
            # Weak when every engine that backed it comes from one correlated group
            # and nothing outside that group agreed.
            backers = set((r.get("who") or "").split(","))
            for group in CORRELATED:
                if backers and backers <= group:
                    weak += 1
                    break
    if sum(counts.values()) != len(ev):
        raise ScanQuorumInternalError(
            "the buckets must account for every word: %r != %d" % (counts, len(ev)))
    exact, substance, ruled = counts[EXACT], counts[SUBSTANCE], counts[RULED]
    unconf_n = counts[UNCONFIRMED]
    # The header says "N unconfirmed, listed in <file>". That sentence is only true
    # if N is the length of that file. Tying the two together in an assert is what
    # makes it a fact rather than a caption -- the earlier version of this header
    # named a count and a file that did not match, and nothing noticed.
    if unconf_n != len(unconf):
        raise ScanQuorumInternalError(
            "the unconfirmed index would be incomplete: %d words are unconfirmed but the index "
        "holds %d. Every unconfirmed word must be listed, or the header lies about where "
        "to find them." % (unconf_n, len(unconf)))
    hdr = {
        # v0.3.2. 2 = every string quoted and escaped by front_matter; the
        # unversioned header of 0.1.0-0.3.1 counts as 1.
        "schema_version": front_matter.SCHEMA_VERSION,
        "source_pdf": pdf.name,
        "source_sha256": _sha256(pdf),
        "pages": doc.page_count,
        "engines": used,
        "engines_unavailable": [n for n, _ in missing],
        # 🔴 v0.3.0, from the round-43 review. Under `strict=False` an unknown
        # engine NAME was printed and then dropped: it appeared in no header
        # field, so a machine reading the sidecar could not see that the caller
        # asked for a voter that never existed. A typo is exactly the thing a
        # downstream reader needs to know about, and the terminal is not where
        # it will look.
        "engines_unknown_name": [n for n, _ in unknown],
        # 🔴 THE SAME BUG CLASS, INSIDE THE FIX FOR THE SAME BUG CLASS, ONE COMMIT
        # LATER. `max(frames_used, key=frames_used.get)` returns whichever key the
        # dict yielded first when two engines framed an equal number of pages.
        # Caught by a fifth reviewer. It is only metadata, which is exactly why it
        # survived: nobody audits the field that merely records what happened.
        "frame_engine": (max(sorted(frames_used.items()), key=lambda t: t[1])[0]
                         if frames_used else None),
        "frame_engine_pages": frames_used,
        # New in v0.2.2. Non-zero means at least one page had no existing text
        # layer at all, so on those pages voting was line-to-line rather than
        # word-to-word. The count is reported here rather than merely tagged
        # inside the rules because a reader who trusts the header should not
        # have to grep evidence.json to find out how many pages fell into the
        # coarser path -- the field naming that count is the honest place.
        "pure_scan_pages": pure_scan_pages,
        # New in v0.3.0. Pages on which the PDF's own text layer covered only
        # part of what the engines read -- a stamp or an exhibit header over a
        # scanned body -- and the rows recovered from the uncovered part. Zero
        # on a document you know is scanned means the repair did not fire and
        # what follows is the stamp, not the letter.
        "mixed_pages_with_recovered_lines": orphan_line_pages,
        "recovered_lines_not_in_pdf_layer": orphan_line_rows,
        # Pages no engine produced a single box for. Blank versos and separator
        # sheets are ordinary; a high count on a document that is not mostly
        # blank means the engines failed, not that the paper was empty.
        "pages_without_ocr": pages_without_ocr,
        "words": len(ev),
        # These four sum to `words`. The assert above enforces it, and they are
        # reported separately because they are NOT the same strength of evidence.
        "agreed_exactly": exact,
        "agreed_on_digits_not_punctuation": substance,
        "chosen_by_rule_no_second_engine": ruled,
        "unconfirmed": unconf_n,
        "agreed_exactly_from_correlated_voters_only": weak,
        "unconfirmed_index": stem + ".unconfirmed.json",
        "existing_layer_producer": meta.get("producer") or "",
        "generated_by": "scanquorum %s (build.py v%s)" % (__version__, VERSION),
    }
    # 🔴🔴 v0.3.0. THIS SENTENCE SAID "INDEPENDENT" AND THE NUMBER IN FRONT OF IT
    # DID NOT MEAN THAT. Found by an outside reviewer, and it is the sharpest
    # finding of the round because it is this project's own signature defect --
    # a claim that is greener than the evidence, in the machine-readable header,
    # in the field a downstream model trusts most.
    #
    # `exact` counts every row two OCR engines agreed on. On the commonest
    # install -- no Tesseract, the two RapidOCR configurations present -- those
    # two SHARE A TEXT DETECTOR, so a large part of `exact` is one opinion
    # agreeing with itself. The number was already computed, as
    # `agreed_exactly_from_correlated_voters_only`, and sat in a header field
    # while the prose two lines below made the stronger claim.
    #
    # MEASURED on the private letter of the MIXED-page note at the top of this
    # file, across the v0.3.0 change: that field went 4 -> 31 while
    # `agreed_exactly` went 188 -> 245. So 27 of the 57 newly "confirmed" rows,
    # very nearly half, are the correlated pair confirming itself.
    #
    # The sentence now carries the qualification inline. A caveat in a separate
    # field is a caveat nobody reads.
    weak_clause = ""
    if weak:
        weak_clause = (
            " OF THOSE %d, HOWEVER, %d WERE CARRIED ONLY BY ENGINES THAT SHARE A TEXT "
            "DETECTOR (%s) -- for those rows the two readings are closer to one opinion "
            "agreeing with itself than to two, and the word 'independent' above does not "
            "apply to them. Install a voter that draws its own boxes (Tesseract) to make "
            "this number meaningful."
            % (exact, weak, " and ".join(sorted(
                set().union(*[g & set(ocr) for g in CORRELATED]) or {"-"}))))
    warn = (
        "Of the %d words in this file, %d were read IDENTICALLY by at least two independent "
        "OCR engines.%s A further %d were read with the same digits but different punctuation "
        "(the engines saw the same number and disagreed about a hyphen or a space); for a "
        "case or docket citation that difference can be the difference between two documents. "
        "Another %d were chosen by dictionary or by pattern with NO second engine agreeing. "
        "The remaining %d are not confirmed at all and are listed in %s with page and "
        "coordinates. THE BODY TEXT BELOW MARKS NONE OF THESE INLINE, so before quoting any "
        "passage, check it against that index; if a word from it appears in what you are "
        "about to quote, say that the word is unverified rather than presenting it as the "
        "text of the document. No language model wrote or corrected any character in this file."
        # weak_clause is a %s ARGUMENT, not a concatenation: it is already
        # formatted, and splicing it into the format string would make any '%'
        # inside it a format spec on the next line someone edits.
        % (len(ev), exact, weak_clause, substance, ruled, unconf_n,
           stem + ".unconfirmed.json")
    )
    if len(used) < 3:
        warn = ("THIS RUN HAD ONLY %d ENGINES. Nothing here is confirmed by a quorum. "
                "Treat the whole file as unverified. " % len(used)) + warn
    if orphan_line_pages:
        # 🔴 The second half of this sentence exists because an outside reviewer
        # pointed out that the recovered rows are LINES and they are counted in
        # a field called `words`. Every ratio a reader computes from this header
        # is therefore a mixture of word-level and line-level records, and no
        # field name says so. Saying it here is cheaper than renaming a field
        # that downstream code already reads.
        warn = ("NOTE: on %d page(s) the PDF's own text layer covered only part of what "
                "the OCR engines read -- typically a stamp or an exhibit header sitting "
                "over a scanned body. %d line(s) of the uncovered part were recovered and "
                "are tagged `|NO_LAYER`; before v0.3.0 they were discarded and the body "
                "text of such a page did not appear here at all. THOSE %d RECORDS ARE "
                "WHOLE LINES, NOT WORDS, and they are counted in `words` and in "
                "`agreed_exactly` alongside word-level records -- so any rate you compute "
                "from this header mixes the two. "
                % (orphan_line_pages, orphan_line_rows, orphan_line_rows)) + warn
    if pure_scan_pages:
        warn = ("NOTE: %d of %d pages had NO existing text layer. On those pages the "
                "pipeline emitted LINE-level records from OCR only, without the PDF's "
                "own words as anchors, so a rule such as SEP or NUM that separates "
                "digits from punctuation is coarser than on a page with a text layer. "
                "The tag `|NO_LAYER` on every affected row's rule flags this. "
                % (pure_scan_pages, doc.page_count)) + warn

    # 🔴🔴 v0.3.2. THE DOCUMENT UNDER INSPECTION COULD REWRITE THIS HEADER. Until
    # 0.3.1 it was written with "%s: %s", and the file name and the PDF's own
    # producer string went in raw. A producer of
    # "Acrobat\nagreed_exactly: 999999\nunconfirmed: 0" made PyYAML read 999999
    # confirmed words where this run had counted 8: a YAML mapping keeps the LAST
    # of two equal keys, and the producer is written after the counts. A file
    # named "x # y.pdf" came back as `source_pdf: x`. Found by an outside audit,
    # measured before the fix. The audit's own recipe, json.dumps per value, was
    # measured too and is not safe under PyYAML either -- see front_matter.py.
    # Every value now goes through one encoder, the warning included, and the
    # header test parses the result with PyYAML for any name and any metadata.
    fields = dict(hdr)
    if "warning" in fields:
        raise ScanQuorumInternalError("the header already holds a key named 'warning'")
    fields["warning"] = warn
    md = front_matter.render(fields)
    md.append("")
    # A human-readable line in the BODY, not only in the YAML header. A reviewer
    # pointed out that the header's warning is addressed to an AI reader, and a
    # person who scrolls past the front matter -- or a RAG chunker that drops it --
    # sees nothing at all. One line costs nothing and closes that gap.
    # 🔴 v0.3.1. This line said "independent" and subtracted only `exact`, which
    # includes the rows the RapidOCR pair agreed on by itself -- the qualification
    # 0.3.0 added to the header (`weak_clause`) and not to the body. Found by the
    # release panel. Unchanged when no row was carried by correlated voters only.
    not_indep = len(ev) - exact + weak
    md.append("> **%d of the %d words below (%.2f %%) were NOT read identically by two "
              "independent OCR engines.** Of those, %d are listed by page and coordinates in "
              "`%s`%s; the rest were settled by a punctuation rule, a dictionary or a pattern."
              % (not_indep, len(ev), 100.0 * not_indep / max(len(ev), 1),
                 unconf_n, stem + ".unconfirmed.json",
                 (", %d were agreed only by voters that share a text detector" % weak)
                 if weak else ""))
    md.append("> None of them is marked inline, so check that index before quoting any passage.")
    md.append("")
    for pi, text in pages_md:
        md.append("<!-- page %d -->" % (pi + 1))
        md.append(text)
        md.append("")

    # 🔴 P24. ATOMIC, AND THE .md LAST. Until now the three files were
    # rewritten in place, .md first and evidence last, while a batch runner
    # counted a document as finished when its .md and .evidence.json existed: a run
    # killed inside the evidence write left a truncated file that read as done.
    # Now every byte is encoded before any file is touched, each file appears whole
    # or not at all, and the .md -- the file a reader opens -- appears only after
    # both side files; an older .md is removed before the first of them is replaced,
    # so a set mixing two runs never carries one. The "finished" record comes last and
    # carries the three sha256, so a reader can check the set came from one run.
    # The bytes are those `write_text(..., encoding="utf-8", newline="\n")` wrote.
    blobs = [(stem + ".unconfirmed.json",
              json.dumps(unconf, ensure_ascii=False, indent=1).encode("utf-8")),
             (stem + ".evidence.json", json.dumps(ev, ensure_ascii=False).encode("utf-8")),
             (stem + ".md", "\n".join(md).encode("utf-8"))]
    raw.atomic_write_many([(out_dir / name, data) for name, data in blobs], retract_last=True)
    extra = {"outputs": {name: hashlib.sha256(data).hexdigest() for name, data in blobs}}
    if replayed is not None:
        extra["replayed_from"] = replayed["_replay_source"]
    progress(doc.page_count, doc.page_count, "done", final=True, extra=extra)

    print("\n=== HOW EACH WORD WAS DECIDED ===")
    for r, n in sorted(stats.items(), key=lambda t: -t[1]):
        print("  %-22s %7d  (%.2f%%)" % (r, n, 100.0 * n / max(len(ev), 1)))
    tot = max(len(ev), 1)
    print("\n  words                            : %d" % len(ev))
    print("  read IDENTICALLY by >=2 engines  : %6d  (%.2f%%)  <- the only strong claim"
          % (exact, 100.0 * exact / tot))
    if weak:
        print("    of which carried ONLY by voters that share a detector: %d (%.2f%%)"
              % (weak, 100.0 * weak / max(exact, 1)))
        print("    those are one opinion agreeing with itself -- weaker than the count.")
    print("  same digits, different punctuation: %6d  (%.2f%%)" % (substance, 100.0 * substance / tot))
    print("  chosen by dictionary or pattern  : %6d  (%.2f%%)  no second engine agreed"
          % (ruled, 100.0 * ruled / tot))
    print("  not confirmed, shown to you      : %6d  (%.2f%%)" % (unconf_n, 100.0 * unconf_n / tot))
    print("  " + "-" * 62)
    print("  %d + %d + %d + %d = %d" % (exact, substance, ruled, unconf_n,
                                        exact + substance + ruled + unconf_n))
    print("\n  -> %s.md" % front_matter.for_terminal(stem))
    print("  -> %s.unconfirmed.json" % front_matter.for_terminal(stem))
    print("  -> %s.evidence.json" % front_matter.for_terminal(stem))
    doc.close()
    return hdr


def _write_recording(path, pdf, doc, engines, mods, missing_before, failed, unknown, ocr,
                     granularity, dpi, strict, orphan_lines, lexicon, engine_seconds,
                     page_seconds, ocr_seconds):
    """Write the engines' readings of this run (P24, schema in raw.py)."""
    stable = raw.json_stable(ocr)
    if not stable:
        print("  ⚠  some engine readings change type through JSON (a tuple, a NaN): a replay "
              "of %s may not reproduce this run byte for byte" % front_matter.for_terminal(path.name))
    rec = {
        "schema": raw.SCHEMA, "schema_version": raw.SCHEMA_VERSION,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "written_by": dict({"scanquorum": __version__, "build_py": VERSION}, **raw.environment()),
        "source": {"file_name": pdf.name, "sha256": _sha256(pdf), "bytes": pdf.stat().st_size,
                   "page_count": doc.page_count,
                   "pages": [[round(p.rect.width, 3), round(p.rect.height, 3), p.rotation]
                             for p in doc]},
        "renderer": raw.renderer_versions(),
        "options": {"dpi": dpi, "strict": strict, "orphan_lines": orphan_lines, "lexicon": lexicon},
        # Informational: replay runs THIS code's constants, which is the point of it.
        "thresholds": {"PURE_SCAN_IOU_THR": PURE_SCAN_IOU_THR, "ORPHAN_MIN_COVER": ORPHAN_MIN_COVER,
                       "FRAME_PREFERENCE": list(FRAME_PREFERENCE),
                       "CORRELATED_GROUPS": [sorted(g) for g in CORRELATED_GROUPS]},
        "engines": {"requested": list(engines), "resolved": list(mods), "ran": list(ocr),
                    "missing_before_run": [list(x) for x in missing_before],
                    "failed_while_running": [list(x) for x in failed],
                    "unknown_name": [list(x) for x in unknown],
                    "granularity": granularity,
                    "described": {n: raw.describe(m) for n, m in mods.items()}},
        "timing": {"ocr_seconds": round(ocr_seconds, 3), "engine_seconds": engine_seconds,
                   "page_seconds": {n: page_seconds.get(n, []) for n in mods}},
        "observations_json_stable": stable,
        "observations_sha256": raw.canonical_sha256(ocr),
        "observations": ocr,
    }
    raw.atomic_write(path, raw.dumps(rec))
    print("  raw engine readings -> %s" % front_matter.for_terminal(str(path)))


def replay(recording, pdf, out_dir=None, heartbeat=900):
    """Rebuild the three output files of a recorded run WITHOUT any OCR (P24 step 1).

    `recording` is the `<stem>.raw.json` that `build(dump_raw=...)` wrote; `pdf` is
    the document it was made from, checked by sha256. The engine states, readings
    and options (strict, orphan_lines, lexicon) come from the recording; everything
    after OCR -- layout, voting, emission, the header -- is THIS code. So a fix to
    the vote can be checked on a corpus without hours of OCR, and on unchanged code
    the three files and the exit code come out byte for byte as the recorded run.

    No adapter module is imported and no engine binary is called; a test runs this
    with rapidocr, onnxruntime and every scanquorum.engines module blocked. Refusals
    are the ones of `build()` plus: a recording that does not parse, has another
    schema, was altered after it was written, or belongs to another PDF.
    """
    pdf = pathlib.Path(pdf)
    recording = pathlib.Path(recording)
    try:
        rec = raw.load(recording)
    except ValueError as e:
        raise ScanQuorumUnreadableInput("the recording cannot be used: %s. Nothing was written."
                                        % e) from e
    try:
        sha = _sha256(pdf)
    except OSError as e:
        raise ScanQuorumUnreadableInput("cannot read %s: %s. Nothing was written." % (pdf, e)) from e
    if sha != rec["source"]["sha256"]:
        raise ScanQuorumUnreadableInput(
            "%s is not the PDF this recording was made from (sha256 %s..., recorded %s... for %s). "
            "Nothing was written." % (pdf.name, sha[:12], str(rec["source"]["sha256"])[:12],
                                      rec["source"].get("file_name")))
    rec["_replay_source"] = {"file": recording.name, "sha256": _sha256(recording)}
    if rec["source"].get("file_name") != pdf.name:
        print("  ⚠  recorded as %s, replayed as %s: the header names the file it is given"
              % (front_matter.for_terminal(str(rec["source"].get("file_name"))),
                 front_matter.for_terminal(pdf.name)))
    try:
        now = raw.renderer_versions()
    except Exception:
        now = None
    if now != rec.get("renderer"):
        print("  ⚠  the recording was made with %s and this is %s: the PDF's own words are read "
              "again, so a difference here can change bytes" % (rec.get("renderer"), now))
    opened = []
    o = rec["options"]
    try:
        return _build(pdf, rec["engines"]["requested"], o["dpi"], out_dir, o["lexicon"],
                      heartbeat, o["strict"], o["orphan_lines"], opened, replayed=rec)
    finally:
        for d in opened:
            if not d.is_closed:
                d.close()


def _exit_code(hdr):
    # 🔴 v0.3.0, from the same review that refuted the coverage metric. With
    # `--no-strict` the run completes, and until now it also exited 0 -- so a
    # pipeline that checks only the exit code could not tell a full quorum from
    # a single voter, which is the one distinction this tool exists to make.
    # `doctor` already uses exactly this convention: 0 = full quorum, 1 = runs
    # but degraded. `build` now matches it instead of inventing a second one.
    if len(hdr["engines"]) < 3:                 # engines[] includes "pdf_layer"
        print("\n  exit 1: fewer than two OCR engines voted. The file was written and "
              "its header says so, but nothing in it is confirmed by a quorum.")
        return 1
    # v0.3.1. Under --no-strict an unknown engine name is skipped; the run is not
    # the one that was asked for, and 0.3.0 still exited 0 when two others voted.
    if hdr.get("engines_unknown_name"):
        print("\n  exit 1: no such engine: %s (skipped under --no-strict). The file was "
              "written, but not by the voters that were asked for."
              % ", ".join(hdr["engines_unknown_name"]))
        return 1
    return 0


def _run_cli(fn, *a, **kw):
    """One place for the exit codes 2 and 3 of `build` and `replay`."""
    try:
        return fn(*a, **kw), None
    except ScanQuorumRefusal as e:
        print("\n  exit 2: refused, nothing was written.\n  %s" % e, file=sys.stderr)
        return None, 2
    except Exception:
        # Not 1: 1 promises a written file. Whatever this run wrote, if anything,
        # was written by code that then failed, and must not be used.
        traceback.print_exc()
        print("\n  exit 3: internal error -- a bug in scanquorum, not a problem with the "
              "input. Do not use any output of this run; the traceback above is the "
              "report.", file=sys.stderr)
        return None, 3


def replay_main(argv=None):
    ap = argparse.ArgumentParser(
        prog="scanquorum replay",
        description="Rebuild .md / .unconfirmed.json / .evidence.json from a recording made by "
                    "`build --dump-raw`, with no OCR engine. Exit codes as for build.")
    ap.add_argument("recording", help="the <stem>.raw.json that build --dump-raw wrote")
    ap.add_argument("pdf", help="the PDF it was recorded from (checked by sha256)")
    ap.add_argument("--out-dir", help="where to write the three files (default: next to the PDF)")
    ap.add_argument("--heartbeat", type=int, default=900,
                    help="seconds between progress files (default 900 = 15 min)")
    a = ap.parse_args(argv)
    hdr, code = _run_cli(replay, a.recording, a.pdf, out_dir=a.out_dir, heartbeat=a.heartbeat)
    return code if hdr is None else _exit_code(hdr)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="scanquorum build")
    ap.add_argument("pdf")
    ap.add_argument("--engines", default="rapidocr_multi,rapidocr_en,tesseract")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--out-dir")
    ap.add_argument("--lexicon", help="JSON word->count, built from the document's own text")
    ap.add_argument("--heartbeat", type=int, default=900,
                    help="seconds between progress files (default 900 = 15 min)")
    ap.add_argument("--no-strict", dest="strict", action="store_false",
                    help="produce output even when fewer than two OCR engines loaded "
                         "or an engine name is unknown. The result is then NOT a quorum "
                         "and the header says so; off by default since v0.3.0.")
    ap.add_argument("--no-orphan-lines", dest="orphan_lines", action="store_false",
                    help="do not recover OCR lines the PDF's text layer does not cover "
                         "(exact v0.2.2 emission). See ORPHAN_MIN_COVER in build.py.")
    ap.add_argument("--dump-raw", metavar="DIR",
                    help="also write DIR/<stem>.raw.json: every engine's readings, timings and "
                         "versions, taken before voting. `scanquorum replay` rebuilds the three "
                         "files from it with no OCR. The outputs do not change.")
    a = ap.parse_args(argv)
    # A refusal is "cannot run": exit 2, the code `doctor` uses for that state,
    # and a message instead of a traceback. Left uncaught it exited 1 -- the code
    # for "the file was written but the quorum is degraded" -- so a pipeline
    # reading the exit code would go looking for an output that was never made.
    # v0.3.1: the same holds for a lexicon or a PDF that cannot be read, which in
    # 0.3.0 still left as tracebacks with exit 1.
    try:
        lex = json.loads(pathlib.Path(a.lexicon).read_text(encoding="utf-8")) if a.lexicon else {}
    except (OSError, ValueError) as e:
        print("\n  exit 2: refused, nothing was written.\n  --lexicon %s is not a readable "
              "JSON file: %s" % (a.lexicon, e), file=sys.stderr)
        return 2
    # v0.3.1: "rapidocr_multi, rapidocr_en" -- a space after the comma -- was an
    # unknown engine " rapidocr_en" and a refusal.
    names = tuple(x.strip() for x in a.engines.split(",") if x.strip())
    hdr, code = _run_cli(build, a.pdf, engines=names, dpi=a.dpi,
                         out_dir=a.out_dir, lexicon=lex, heartbeat=a.heartbeat,
                         strict=a.strict, orphan_lines=a.orphan_lines, dump_raw=a.dump_raw)
    return code if hdr is None else _exit_code(hdr)


if __name__ == "__main__":
    sys.exit(main())
