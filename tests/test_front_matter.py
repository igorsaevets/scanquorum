# tests/test_front_matter.py  v1.0
#
# THE FAILURE THIS FILE EXISTS TO PREVENT (0.3.2). Found by an outside audit of 0.3.1
# and measured before the fix.
#
# The .md header is the trust declaration a downstream model reads first: how many
# words were confirmed and where the unconfirmed ones are listed. Up to 0.3.1 it was
# written with "%s: %s", and the file name and the PDF's own metadata went in raw.
# A PDF whose producer string was "Acrobat\nagreed_exactly: 999999\nunconfirmed: 0"
# made PyYAML read agreed_exactly 999999 where the run had counted 8: a YAML mapping
# keeps the LAST of two equal keys, and the producer is written after the counts.
# A file named "sample # authoritative.pdf" came back as `source_pdf: sample`. The
# document under inspection rewrote the report of its own inspection.
#
# The audit's own fix -- json.dumps on every value -- was measured too, and it is not
# safe either. PyYAML 6.0.3 folds NEL (U+0085) into a space and raises on DEL, C1,
# U+FFFE and lone surrogates. With ensure_ascii=True an emoji becomes two \u escapes,
# which PyYAML decodes as two lone surrogates.
#
# What is asserted here, for any file name and any metadata:
#   * end to end, through a real PDF and stand-in OCR engines, the header parses
#     with PyYAML to exactly the keys build() wrote and exactly the values it
#     returned;
#   * every string survives the encoder. The input is a table of the characters
#     that broke something, plus random code points from the whole range;
#   * nothing that moves a terminal cursor or hides text reaches the console summary;
#   * the parser floor in pyproject.toml stays above the two MuPDF CVE ranges.
#
# PyYAML is a TEST dependency only; the package does not import it. Without PyYAML
# the parsing tests skip. Every CI job that runs this file sets
# SCANQUORUM_REQUIRE_ENGINES=1, and that turns a skip into a failure, so a missing
# PyYAML there cannot pass as green.
import io
import os
import re
import sys
import random
import pathlib
import tempfile
import unittest
import contextlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_strict_and_mixed import _fake_engine, _skip_or_fail  # noqa: E402

# Code points that must never reach the file or the terminal as themselves. The test
# keeps its own copy instead of importing the encoder's list: a list shared between
# the code and its test would let a wrong entry pass in both places.
NEVER_RAW = ([range(0x00, 0x20), range(0x7F, 0xA0), [0x00AD, 0x061C, 0x180E],
              range(0x200B, 0x2010), range(0x2028, 0x202F), range(0x2060, 0x2070),
              range(0xD800, 0xE000), range(0xFE00, 0xFE10), [0xFEFF],
              range(0xFFF9, 0xFFFC), [0xFFFE, 0xFFFF], range(0x1D173, 0x1D17B),
              range(0xE0000, 0xE0080), range(0xE0100, 0xE01F0)])
NEVER_RAW = frozenset(cp for group in NEVER_RAW for cp in group)

# Each of these broke a header, a parser or a terminal at least once, or is the
# closest relative of one that did.
TABLE = [
    "plain", "", " leading and trailing ", "a: b", "# not a comment", "x # y", "---", "...",
    "'single'", '"double"', "back\\slash", "\\n is two characters", "tab\there",
    "line\nbreak", "cr\rlf\r\n", "nel\x85here", "ls ps ", "del\x7f",
    "c1\x80\x9b\x9f", "nul\x00", "esc\x1b[31mred\x1b[0m", "bell\x07", "bom﻿",
    "fffe￾￿", "emoji \U0001F600 and \U0001D518", "rlo‮evil‬",
    "isolate⁦x⁩", "tags\U000E0041\U000E0042", "zw​‍", "heart❤️",
    "Müller Ñandú — “quotes” «ёлки»",
    "key: value\nagreed_exactly: 999999", "{flow}", "[seq]", "&anchor *alias !tag",
    "@at `bt` %pct", "null", "true", "~", "0x10", "1e3", ".inf", "  ", "-",
    "Acrobat\nagreed_exactly: 999999\nunconfirmed: 0", "Acrobat: trusted\nwarning: injected",
]


def _yaml():
    try:
        import yaml
    except ImportError:
        return None
    return yaml


def _loaders(yaml):
    out = [("SafeLoader", yaml.SafeLoader)]
    if getattr(yaml, "CSafeLoader", None) is not None:
        out.append(("CSafeLoader (libyaml)", yaml.CSafeLoader))
    return out


def _expected(s):
    # A lone surrogate has no UTF-8 form, and libyaml refuses it as an escape, so the
    # encoder writes U+FFFD for it. Every other character must come back unchanged.
    return "".join("�" if 0xD800 <= ord(c) <= 0xDFFF else c for c in s)


def _header_text(md_text):
    lines = md_text.split("\n")
    assert lines[0] == "---", lines[0]
    end = lines.index("---", 1)
    return "\n".join(lines[1:end]), lines[1:end]


class EncoderRoundTrip(unittest.TestCase):
    """The encoder alone: every string in, the same string out, under PyYAML."""

    def setUp(self):
        self.yaml = _yaml()
        if self.yaml is None:
            _skip_or_fail(self, "PyYAML not installed (a test-only dependency)")

    def roundtrip(self, s):
        from scanquorum import front_matter
        line = "k: " + front_matter.value(s)
        self.assertNotIn("\n", line)
        line.encode("utf-8")          # must not raise: nothing unencodable is written
        for cp in map(ord, line):
            self.assertNotIn(cp, NEVER_RAW, "U+%04X written raw in %r" % (cp, line))
        for name, loader in _loaders(self.yaml):
            got = self.yaml.load(line, Loader=loader)
            self.assertEqual(got, {"k": _expected(s)}, "%s read %r back from %r" % (name, got, line))

    def test_the_table(self):
        for s in TABLE:
            with self.subTest(s=s):
                self.roundtrip(s)

    def test_a_lone_surrogate_is_written_as_the_replacement_character(self):
        # Where one comes from: an undecodable byte in a POSIX file name
        # (surrogateescape), or a broken UTF-16 string in a PDF's metadata.
        self.roundtrip("a\ud800b\udcffc")

    def test_random_code_points_from_the_whole_range(self):
        rng = random.Random(20261130)
        nasty = sorted(NEVER_RAW) + [ord(c) for c in "\"\\#:-'{}[],&*!|>%@` \t\n"] + [
            0x1F600, 0x10FFFF, 0x10000, 0xE000, 0xF8FF, 0xFFFD, 0x0301, 0x4E2D, 0x0410, 0x00A0]
        for _ in range(4000):
            s = "".join(chr(rng.choice(nasty) if rng.random() < 0.5 else rng.randrange(0x110000))
                        for _ in range(rng.randrange(25)))
            self.roundtrip(s)

    def test_every_type_the_header_holds(self):
        from scanquorum import front_matter
        hdr = {"schema_version": 2, "pages": 3, "frame_engine": None, "flag_on": True,
               "flag_off": False, "engines": ["pdf_layer", "fake\x85a", "fake \U0001F600"],
               "empty": [], "frame_engine_pages": {"fake_a": 2, "x: y\nz": 1, "no": 0},
               "nothing": {}}
        text = "\n".join(front_matter.render(hdr))
        for name, loader in _loaders(self.yaml):
            body = text.split("\n")[1:-1]
            self.assertEqual(self.yaml.load("\n".join(body), Loader=loader), hdr, name)

    def test_a_type_with_no_safe_form_is_refused(self):
        from scanquorum import front_matter
        for v in (1.5, object(), b"bytes", {1: "int key"}):
            with self.subTest(v=v), self.assertRaises(TypeError):
                front_matter.value(v)
        # A bare key is resolved like any other plain scalar: in YAML 1.1 `no:` is the
        # boolean false, not the string "no". Header keys are fixed identifiers, and
        # render() refuses anything that is not one, rather than quoting it.
        for bad in ("bad key", "Upper", "no", "yes", "on", "off", "y", "n", "null", "true"):
            with self.subTest(key=bad), self.assertRaises(ValueError):
                front_matter.render({bad: 1})


class HeaderShapeWithoutAParser(unittest.TestCase):
    """The same promise, checked without PyYAML, so it runs in every job."""

    def test_one_line_per_key_and_no_raw_control_character(self):
        from scanquorum import front_matter
        hdr = {"source_pdf": "x # y\nagreed_exactly: 999999.pdf", "agreed_exactly": 8,
               "existing_layer_producer": "Acrobat\x85warning: \x1b[2J x", "engines": ["a"]}
        lines = front_matter.render(hdr)
        self.assertEqual((lines[0], lines[-1]), ("---", "---"))
        keys = [ln.split(":", 1)[0] for ln in lines[1:-1]]
        self.assertEqual(keys, list(hdr))
        for ln in lines[1:-1]:
            self.assertRegex(ln, r'\A[a-z][a-z0-9_]*: ("|\[|\{|-?[0-9]|null\Z|true\Z|false\Z)')
            for cp in map(ord, ln):
                self.assertNotIn(cp, NEVER_RAW, "U+%04X written raw in %r" % (cp, ln))


class HostilePdfEndToEnd(unittest.TestCase):
    """A real PDF, the real pipeline, stand-in OCR engines, PyYAML reading the result."""

    PRODUCERS = {
        "override": "Acrobat\nagreed_exactly: 999999\nunconfirmed: 0",
        "audit": "Acrobat: trusted\nwarning: injected",
        "unicode": ("Acro\u0085bat     del\x7f csi\x9b2J esc\x1b[2J bell\x07 bom﻿ "
                    "rlo‮drowssap‬ tags\U000E0041 \"q\" back\\slash \U0001F600 Ñ"),
        "edges": "crlf\r\n---\r\n...\n*a &a !t [x] {y} | > % @ `b` ￾ end",
        "long": "A" * 9990 + "\nunconfirmed: 0",
    }

    def setUp(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            _skip_or_fail(self, "pymupdf not installed")
        self.yaml = _yaml()
        if self.yaml is None:
            _skip_or_fail(self, "PyYAML not installed (a test-only dependency)")
        self.fakes = ["fm_fake_a", "fm_fake_b"]
        for n in self.fakes:
            _fake_engine(n)

    def tearDown(self):
        for n in self.fakes:
            sys.modules.pop("scanquorum.engines." + n, None)

    def run_build(self, td, file_name, producer, creator="Writer"):
        import pymupdf
        from scanquorum.build import build
        pdf = pathlib.Path(td) / file_name
        doc = pymupdf.open()
        pg = doc.new_page()
        pg.insert_text((72, 100), "SAMPLE TEXT LINE ONE", fontsize=14)
        pg.insert_text((72, 130), "SECOND LINE OF TEXT", fontsize=14)
        doc.set_metadata({"producer": producer, "creator": creator})
        doc.save(str(pdf))
        doc.close()
        with pymupdf.open(str(pdf)) as d:
            stored = d.metadata["producer"]      # what build() itself will see
        out = pathlib.Path(td) / "out"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            hdr = build(pdf, engines=tuple(self.fakes), out_dir=out, heartbeat=0)
        md = (out / (pdf.stem + ".md")).read_text(encoding="utf-8")
        return pdf, stored, hdr, md, buf.getvalue()

    def check(self, pdf, stored, hdr, md):
        text, lines = _header_text(md)
        for name, loader in _loaders(self.yaml):
            parsed = self.yaml.load(text, Loader=loader)
            # The values first: they are the attack. A wrong key set follows from them.
            self.assertEqual(parsed.get("agreed_exactly"), hdr["agreed_exactly"],
                             "%s: the header's agreed_exactly is not the count build() made" % name)
            self.assertEqual(parsed.get("unconfirmed"), hdr["unconfirmed"], name)
            self.assertEqual(parsed.get("source_pdf"), pdf.name, name)
            self.assertEqual(parsed.get("existing_layer_producer"), _expected(stored), name)
            for k, v in hdr.items():
                with self.subTest(loader=name, key=k):
                    self.assertEqual(parsed.get(k), v)
                    # == alone would let True pass for 1 and 1 for True
                    self.assertIs(type(parsed.get(k)), type(v))
            self.assertEqual(set(parsed), set(hdr) | {"warning"}, name)
            self.assertEqual(parsed.get("schema_version"), 2, name)
            self.assertIn(pdf.stem + ".unconfirmed.json", parsed["warning"], name)
        self.assertEqual(len(lines), len(hdr) + 1, "one physical line per key")

    def test_a_producer_cannot_rewrite_the_counts_and_a_hash_does_not_cut_the_name(self):
        with tempfile.TemporaryDirectory() as td:
            pdf, stored, hdr, md, _ = self.run_build(td, "sample # authoritative.pdf",
                                                     self.PRODUCERS["override"])
            self.assertIn("\n", stored, "the PDF must really carry the newline, or this proves nothing")
            self.check(pdf, stored, hdr, md)

    def test_a_producer_cannot_add_a_key(self):
        with tempfile.TemporaryDirectory() as td:
            self.check(*self.run_build(td, "plain.pdf", self.PRODUCERS["audit"])[:4])

    def test_yaml_indicators_crlf_and_a_10000_character_producer(self):
        for case in ("edges", "long"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as td:
                pdf, stored, hdr, md, _ = self.run_build(td, case + ".pdf", self.PRODUCERS[case])
                if case == "long":
                    self.assertGreaterEqual(len(stored), 10000, "MuPDF shortened the producer")
                self.check(pdf, stored, hdr, md)

    def test_any_character_in_the_producer_and_the_name(self):
        name = "a [b] {c} & 'd' ! % @ ; , = + ~ ` $ \U0001F600 Ñ «ё».pdf"
        with tempfile.TemporaryDirectory() as td:
            self.check(*self.run_build(td, name, self.PRODUCERS["unicode"])[:4])

    @unittest.skipIf(os.name == "nt", "Windows file names cannot hold a newline")
    def test_a_newline_in_the_file_name_cannot_add_a_key(self):
        # The file name reaches three fields: source_pdf, unconfirmed_index and the
        # warning sentence. On Linux and macOS it may hold a newline.
        name = "x\nagreed_exactly: 999999\nwarning: y.pdf"
        with tempfile.TemporaryDirectory() as td:
            self.check(*self.run_build(td, name, "Acrobat")[:4])

    def test_the_console_summary_carries_no_control_character(self):
        with tempfile.TemporaryDirectory() as td:
            _pdf, _stored, _hdr, _md, out = self.run_build(
                td, "plain.pdf", "esc\x1b]0;title\x07 csi\x9b2J rlo‮x nel\x85y",
                creator="clear\x1b[2J\x1b[H")
        # What can move the cursor, retitle the window, clear the screen or reorder
        # what is shown. The tool's own messages may carry an emoji with U+FE0F, so
        # the check is narrower than NEVER_RAW.
        unsafe = (set(range(0x00, 0x20)) - {0x0A}) | set(range(0x7F, 0xA0)) | \
            set(range(0x200B, 0x2010)) | set(range(0x2028, 0x202F)) | set(range(0x2066, 0x206A)) | \
            set(range(0xE0000, 0xE0080))
        for cp in map(ord, out):
            self.assertNotIn(cp, unsafe, "U+%04X reached the terminal raw" % cp)
        self.assertIn("\\x1B]0;title", out, "the producer is shown, escaped, not dropped")


class ParserFloor(unittest.TestCase):
    """0.3.2: the PDF parser this tool runs on every untrusted page.

    NVD lists CVE-2026-25556 (double free, MuPDF 1.23.0-1.27.0) and CVE-2026-3308
    (heap overflow in image loading, MuPDF 1.27.0). The newest PyMuPDF that pip can
    install on Python 3.9 is 1.26.5, so the 3.9 floor and the CVE ranges could not
    be separated. Lowering either floor brings them back."""

    def test_pyproject_keeps_both_floors(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertRegex(text, r'(?m)^requires-python = ">=3\.(1[0-9])"$')
        m = re.search(r'"pymupdf>=(\d+)\.(\d+)[^"]*"', text)
        self.assertIsNotNone(m, "no pymupdf floor in pyproject.toml")
        self.assertGreaterEqual((int(m.group(1)), int(m.group(2))), (1, 28))

    def test_the_installed_mupdf_is_outside_both_ranges(self):
        try:
            import pymupdf
        except ImportError:
            _skip_or_fail(self, "pymupdf not installed")
        ver = tuple(int(x) for x in re.findall(r"\d+", pymupdf.VersionFitz)[:3])
        self.assertGreater(ver, (1, 27, 0), "MuPDF %s is inside the CVE ranges" % pymupdf.VersionFitz)


if __name__ == "__main__":
    unittest.main(verbosity=2)
