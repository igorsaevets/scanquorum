# tests/test_strict_and_mixed.py  v1.0
#
# THE THREE FAILURES THIS FILE EXISTS TO PREVENT. All three were found on
# 2026-08-18, on a private corpus of scanned exhibits and by reading the code that
# had just been written for the previous one.
#
# 1. SILENT FALLBACK. `build(pdf, "some/path")` -- a caller passing a path where
#    `engines=` was expected -- ran to completion, exit 0, and returned a normal
#    result dict. A string is iterable, so every CHARACTER of the path was tried
#    as an engine name, every import failed, every failure was swallowed, and the
#    run finished with `pdf_layer` as its only voter: 235 words, 0 agreed, 235
#    unconfirmed. The output was `page.get_text()` wearing a quorum tool's header.
#    A warning was printed. Nothing else marked it.
#
# 2. THE MIXED PAGE -- the pure-scan fix of 0.2.2 missing the commonest shape of
#    scanned exhibit. That fix fires only when the page has NO text at all. A
#    scanned letter with an exhibit stamp has 5-20 words in the PDF layer and the
#    whole letter as an image, so `words != []`, the fix never runs, and the .md
#    contains the stamp and nothing else. MEASURED on a private three-page
#    scanned letter: 235 words emitted, all of them the header repeated,
#    `pure_scan_pages: 0`, while Adobe Acrobat read 4470 characters of letter off
#    the same two pages.
#
# 3. THE BLANK-PAGE CRASH. `frames_used[None] += 1` on a page no engine saw,
#    then `max(sorted(frames_used.items()), ...)` in the header ->
#    `TypeError: '<' not supported between 'NoneType' and 'str'`. It fires only
#    when a document has BOTH a blank page and a non-blank one, which is every
#    scanned exhibit with a blank verso, and it fires AFTER all the OCR has been
#    paid for, in a metadata field.
#
# The first two tests below need no OCR engine and no network: they assert that
# `build()` REFUSES, and the refusal happens before any engine runs. They belong
# in every CI job. The rest skip without rapidocr.
import io
import sys
import unittest
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _font(size):
    from PIL import ImageFont
    for candidate in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _make_stamped_scan_pdf(header, body_lines, out_path):
    """A page shaped like a real scanned exhibit.

    The header is REAL TEXT in the PDF layer -- an exhibit stamp added by a
    packaging tool. The body is an IMAGE of a letter, with no text layer at all.
    So `pg.get_text("words")` returns the handful of stamp words and nothing
    else, which is precisely the shape that defeats the `words == []` test.
    """
    from PIL import Image, ImageDraw
    import pymupdf
    W, H = 1400, 1000
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f = _font(56)
    y = 120
    for line in body_lines:
        d.text((90, y), line, fill="black", font=f)
        y += 110
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=W * 72 / 150, height=H * 72 / 150)
    # image occupies everything below the stamp line
    rect = pymupdf.Rect(0, 40, page.rect.width, page.rect.height)
    page.insert_image(rect, stream=buf.getvalue())
    # the stamp goes in as genuine text, on top
    page.insert_text((20, 24), header, fontsize=9, fontname="helv")
    doc.save(str(out_path))
    doc.close()


def _make_blank_plus_text_pdf(out_path):
    """Two pages: one genuinely blank, one with a rasterised line.

    A blank verso is ordinary in scanned exhibits and it is what makes the
    frame-engine metadata crash reachable."""
    from PIL import Image, ImageDraw
    import pymupdf
    doc = pymupdf.open()
    doc.new_page(width=612, height=792)          # page 1: entirely blank
    W, H = 1200, 400
    img = Image.new("RGB", (W, H), "white")
    ImageDraw.Draw(img).text((80, 140), "SECOND PAGE HAS WORDS", fill="black", font=_font(58))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    p2 = doc.new_page(width=W * 72 / 150, height=H * 72 / 150)
    p2.insert_image(p2.rect, stream=buf.getvalue())
    doc.save(str(out_path))
    doc.close()


class RefusesWithoutQuorum(unittest.TestCase):
    """No OCR engine needed: every assertion here is that build() stops early."""

    def _tiny_pdf(self, td):
        import pymupdf
        p = pathlib.Path(td) / "tiny.pdf"
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "hello", fontsize=12, fontname="helv")
        doc.save(str(p))
        doc.close()
        return p

    def test_a_string_where_engines_belong_is_a_TypeError(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("pymupdf not installed")
        from scanquorum.build import build
        with tempfile.TemporaryDirectory() as td:
            p = self._tiny_pdf(td)
            with self.assertRaises(TypeError) as cm:
                build(str(p), engines="rapidocr_multi", out_dir=td)
            msg = str(cm.exception)
            self.assertIn("engines=", msg)
            # The message must show what to write instead. A refusal that does
            # not is a refusal the caller has to guess their way out of.
            self.assertIn("tuple", msg.lower())

    def test_a_path_where_engines_belong_is_a_TypeError(self):
        """The exact call that was measured. It used to return a result dict."""
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("pymupdf not installed")
        from scanquorum.build import build
        with tempfile.TemporaryDirectory() as td:
            p = self._tiny_pdf(td)
            with self.assertRaises(TypeError):
                build(str(p), r"D:\some\output\directory", out_dir=td)

    def test_unknown_engine_name_is_refused_in_strict_mode(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("pymupdf not installed")
        from scanquorum.build import build
        with tempfile.TemporaryDirectory() as td:
            p = self._tiny_pdf(td)
            with self.assertRaises(ValueError) as cm:
                build(str(p), engines=("tesserct",), out_dir=td)
            # and it must list what WAS available, or the typo is unfixable
            self.assertIn("tesseract", str(cm.exception))

    def test_a_cli_refusal_exits_2_and_writes_nothing(self):
        """Refused is 'cannot run' (2), never 'ran but degraded' (1).

        Found while preparing the 0.3.0 release: uncaught, a refusal was a
        traceback and exit 1 -- the code that promises a written, degraded file --
        so a pipeline reading exit codes would look for an output never made.
        Both refusals are checked: a typo in an engine name, and an engine list
        with no OCR engine in it at all.
        """
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("pymupdf not installed")
        from scanquorum import build as B
        with tempfile.TemporaryDirectory() as td:
            p = self._tiny_pdf(td)
            for engines in ("tesserct", ","):
                rc = B.main([str(p), "--engines", engines, "--out-dir", td])
                self.assertEqual(rc, 2, "engines=%r" % engines)
                self.assertFalse((pathlib.Path(td) / "tiny.md").exists(),
                                 "a refusal wrote an output file (engines=%r)" % engines)

    def test_classify_is_total_and_sends_EMPTY_and_VOTE1_to_unconfirmed(self):
        """The two rules the old hand-written copy of this list did not append.

        They are why the duplicate existed at all: `classify` counted them as
        unconfirmed, the emission loop did not add them to the index, and the
        closing `assert unconf_n == len(unconf)` would have fired at the end of
        a long run with a message about an index rather than about a rule."""
        from scanquorum.build import classify, UNCONFIRMED, EXACT, SUBSTANCE, RULED
        self.assertEqual(classify("EMPTY"), UNCONFIRMED)
        self.assertEqual(classify("VOTE1/3"), UNCONFIRMED)
        self.assertEqual(classify("VOTE1/3|NO_LAYER"), UNCONFIRMED)
        self.assertEqual(classify("VOTE2/3"), EXACT)
        self.assertEqual(classify("VOTE2/3|NO_LAYER"), EXACT)
        self.assertEqual(classify("SEP="), SUBSTANCE)
        self.assertEqual(classify("PATTERN|NO_LAYER"), RULED)
        with self.assertRaises(SystemExit):
            classify("SOMETHING_NOBODY_DECIDED_ABOUT")

    def test_orphan_boxes_does_not_re_emit_a_box_that_lost_its_words(self):
        """The double-emission hazard, in isolation.

        `layout.assign` gives each word to ONE line box. Where two detections
        overlap, the loser owns nothing -- and emitting it as an 'orphan' would
        bring back the bug assign() was written to kill ('On On On November
        November November', one document inflated 1.29x)."""
        from scanquorum.build import _orphan_boxes
        frame = [
            {"b": (0, 0, 100, 20), "t": "winner"},     # owns words
            {"b": (2, 1, 98, 19), "t": "loser"},       # overlapping, owns none
            {"b": (0, 200, 100, 220), "t": "image"},   # far away, owns none
        ]
        owner = {0: [0, 1, 2]}
        self.assertEqual(_orphan_boxes(frame, owner), [2])

    def test_coverage_is_the_union_not_the_largest_single_overlap(self):
        """Refuted by an outside reviewer on the day the filter was written.

        Two owned boxes covering 30 % and 40 % of DIFFERENT halves of an orphan
        account for 70 % of it. Taking the maximum over one box at a time sees
        0.40, calls that "mostly uncovered", and emits the orphan -- which is
        precisely the double emission the filter exists to prevent."""
        from scanquorum.build import _union_cover, _orphan_boxes
        orphan = (0.0, 0.0, 100.0, 10.0)          # area 1000
        left = (0.0, 0.0, 30.0, 10.0)             # 30 %
        right = (60.0, 0.0, 100.0, 10.0)          # 40 %, disjoint from `left`
        self.assertAlmostEqual(_union_cover(orphan, [left]), 0.30, places=6)
        self.assertAlmostEqual(_union_cover(orphan, [right]), 0.40, places=6)
        self.assertAlmostEqual(_union_cover(orphan, [left, right]), 0.70, places=6)
        # overlapping rectangles must not be counted twice
        self.assertAlmostEqual(_union_cover(orphan, [left, (20.0, 0.0, 50.0, 10.0)]),
                               0.50, places=6)
        self.assertAlmostEqual(_union_cover(orphan, []), 0.0, places=6)

        # and end to end: the 30 %+40 % orphan is now suppressed, as it must be
        frame = [{"b": left, "t": "a"}, {"b": right, "t": "b"}, {"b": orphan, "t": "c"}]
        self.assertEqual(_orphan_boxes(frame, {0: [0], 1: [1]}), [])


class MixedAndBlankPages(unittest.TestCase):
    def _require(self, *modules):
        for m in modules:
            try:
                __import__(m)
            except ImportError:
                self.skipTest("%s not installed" % m)

    def test_a_stamped_scan_emits_the_letter_not_only_the_stamp(self):
        self._require("PIL", "pymupdf", "rapidocr", "onnxruntime")
        from scanquorum.build import build
        import pymupdf
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            pdf = td / "stamped.pdf"
            body = ["QUORUM LETTER 12-855", "SECOND BODY LINE", "THIRD BODY LINE"]
            _make_stamped_scan_pdf("Exhibit A-1 - Sample Document", body, pdf)

            # The fixture must have the shape the bug needs, or the test is
            # asserting nothing. Both halves are checked.
            d = pymupdf.open(str(pdf))
            words = d[0].get_text("words")
            d.close()
            self.assertNotEqual(words, [], "fixture has no text layer -- that is "
                                           "the pure-scan case, already covered")
            self.assertLess(len(words), 30, "fixture stamp is too big to model a stamp")

            hdr = build(str(pdf), engines=("rapidocr_multi", "rapidocr_en"),
                        dpi=200, out_dir=str(td))

            body_md = (td / "stamped.md").read_text(encoding="utf-8").split("\n---\n")[-1]
            self.assertGreaterEqual(
                hdr.get("mixed_pages_with_recovered_lines", 0), 1,
                "the MIXED repair did not fire; the .md is the stamp only. "
                "Header was: %r" % {k: hdr[k] for k in list(hdr)[:12]})
            self.assertEqual(hdr.get("pure_scan_pages", -1), 0,
                             "this page HAS a text layer; pure_scan_pages must stay 0, "
                             "or the two paths have been confused")
            found = [t for t in ("QUORUM", "LETTER", "SECOND", "THIRD", "BODY") if t in body_md]
            self.assertGreaterEqual(
                len(found), 2,
                "expected >=2 body tokens in the .md, got %r. The stamp alone is "
                "the failure this test exists to catch." % found)

    def test_a_blank_page_does_not_crash_the_header(self):
        self._require("PIL", "pymupdf", "rapidocr", "onnxruntime")
        from scanquorum.build import build
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            pdf = td / "blank_plus.pdf"
            _make_blank_plus_text_pdf(pdf)
            # Before the fix this raised TypeError comparing None with a str,
            # AFTER every engine had finished, while building metadata.
            hdr = build(str(pdf), engines=("rapidocr_multi", "rapidocr_en"),
                        dpi=200, out_dir=str(td))
            self.assertIsNotNone(hdr["frame_engine"])
            self.assertNotIn(None, hdr["frame_engine_pages"])
            self.assertGreaterEqual(hdr["pages_without_ocr"], 1,
                                    "the blank page was not counted; either the "
                                    "fixture is not blank or the counter is not wired")

    def test_two_engines_is_a_quorum_and_one_is_not(self):
        self._require("PIL", "pymupdf", "rapidocr", "onnxruntime")
        from scanquorum.build import build, ScanQuorumInsufficientEngines
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            pdf = td / "one_engine.pdf"
            _make_blank_plus_text_pdf(pdf)
            with self.assertRaises(ScanQuorumInsufficientEngines):
                build(str(pdf), engines=("rapidocr_multi",), dpi=150, out_dir=str(td))
            # and the escape hatch still works, deliberately
            hdr = build(str(pdf), engines=("rapidocr_multi",), dpi=150,
                        out_dir=str(td), strict=False)
            self.assertEqual(hdr["engines"], ["pdf_layer", "rapidocr_multi"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
