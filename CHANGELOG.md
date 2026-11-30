# Changelog

## 0.3.2 - 2026-11-30

A security release. An outside audit of 0.3.1 found that the document under
inspection can rewrite the `.md` header that reports on it. It also found that
on Python 3.9 the only PDF parser pip can install has published CVEs. Both
findings were reproduced here before the fix, and the new test fails on 0.3.1.
Everything below the header is byte-identical to 0.3.1: the body, the two JSON
sidecars and every count. That was compared on 12 synthetic runs, including runs
with unconfirmed words.

### A PDF could rewrite the header that reports on it

The header was written with `"%s: %s"`. The file name and the PDF's producer
string went in raw.

- A producer of `"Acrobat\nagreed_exactly: 999999\nunconfirmed: 0"` made PyYAML
  read `agreed_exactly: 999999` where the run had counted 8. A YAML mapping keeps
  the last of two equal keys, and the producer is written after the counts.
- A file named `sample # authoritative.pdf` came back as `source_pdf: sample`.
- A producer with `: ` and a newline made the header unparseable.

Every value now goes through one encoder (`scanquorum/front_matter.py`), the
`warning` included. A string is one YAML double-quoted scalar on one line. These
characters are written as `\xHH`, `\uHHHH` or `\UHHHHHHHH`:

- control characters, DEL, U+FFFE and U+FFFF;
- NEL, LS and PS, which are line breaks in YAML 1.1;
- bidi controls, zero-width characters, the BOM, variation selectors and tag
  characters, which can carry text a reader does not see;
- the quote and the backslash.

A lone surrogate, which no UTF-8 file can hold, is written as U+FFFD. Non-ASCII
letters and emoji are written as themselves.

`tests/test_front_matter.py` runs the attack end to end: a real PDF, stand-in
OCR engines, PyYAML reading the result. It also round-trips a table of hostile
strings and 4000 random strings over the whole code point range. The same output
was checked once with ruamel.yaml 0.19.1 and js-yaml 4.1.0, both YAML 1.2. Each
read 4047 of 4047 strings back unchanged. That check is not in the test suite.

Not used: `json.dumps` per value, the audit's proposal. Measured with PyYAML
6.0.3, NEL comes back as a space, and DEL, C1, U+FFFE and lone surrogates raise
`ReaderError`. With `ensure_ascii=True` an emoji becomes two lone surrogates.

The header format changes, so anything that parsed it by hand must change:

- New first key `schema_version: 2`. The unversioned header of 0.1.0-0.3.1
  counts as 1.
- Strings are quoted. `warning` is one quoted line instead of a folded block.
- `frame_engine` is `null` when no engine framed a page. It used to be the
  string `None`.
- `build()` returns `schema_version` in its dict too.

The console summary printed the file name, producer and creator raw. An escape
sequence there could clear the screen or retitle the window, and a bidi override
could make the terminal show other text than the file held. They are printed
with the same escapes now.

### The PDF parser: Python 3.10+, PyMuPDF 1.28+

ScanQuorum exists to open other people's PDFs, and it renders every page of a
scan. NVD lists two high-severity MuPDF CVEs:

- CVE-2026-25556: a double free, MuPDF 1.23.0-1.27.0;
- CVE-2026-3308: a heap overflow in image loading, MuPDF 1.27.0.

The newest PyMuPDF pip can install on Python 3.9 is 1.26.5. So the floor is now
`requires-python >=3.10` and `pymupdf>=1.28,<2`; PyMuPDF 1.28 bundles MuPDF 1.28.
On Python 3.9, pip keeps installing 0.3.1. `doctor` asks for 3.10.

- CI tests 3.10, 3.12 and 3.14 on Linux, Windows and macOS. setup-python has
  3.10 for `ubuntu-latest`, so the `ubuntu-24.04` special case of the 3.9 leg is
  gone.
- Every leg now also installs PyMuPDF and PyYAML and runs the header test.
  On 3.10 that tests the oldest PyMuPDF the range allows.
- The test also reads `pyproject.toml`, so the floor cannot be lowered without
  a red test.

### Corrections

- README, point 4, "Never invents a character ... verified by a test you can
  run yourself". The decision engine does choose only among readings the engines
  proposed. The text it writes is a normalized form of that reading, though:
  Unicode NFKC, every dash as `-`, and a run of one punctuation mark as one.
  A line that every engine read as `Act (1933)); see 1182(a)(9));` is written
  `Act (1933); see 1182(a)(9);`, and `...` and `…` are both written `.`. No test
  checked the property. The README now says so; the fix is planned
  (`testing/PLANNED.md`, P10) and is not in this release.
- README, "byte-for-byte quotation" and "quotable byte-for-byte". Not true while
  punctuation is normalized; both phrases are removed.
- README, the header example, "real output, copied from a run". It was a 0.1.0
  header, with fields that later versions added missing. It now comes from a
  0.3.2 run of the same sample. `agreed_exactly_from_correlated_voters_only` is
  3 there, not the 4 the old example showed; 0.3.1 also prints 3.
- The 0.3.1 entry, "Python 3.9 stays supported ... not a patch-release change".
  That reasoning did not consider the parser. Dropping 3.9 breaks no 3.9
  install, because pip resolves to 0.3.1 there. Keeping 3.9 kept every user on a
  range that allowed a vulnerable MuPDF.

### Not changed, and why

- The `<2` ceiling on PyMuPDF. PyMuPDF 2.x needs Python 3.11 and bundles layout
  analysis. It also fixes hangs of `get_pixmap()` and `get_text()` on
  particular PDFs (PyMuPDF #5082, a 1.28 regression, and #5125). NVD lists two
  medium-severity MuPDF entries:
  - CVE-2026-112036: a double free in `pdf-xref.c`, up to 1.28.5;
  - CVE-2026-92413: a null dereference in `pdf_open_filter`.
  Whether a released MuPDF contains either fix was not checked. Lifting the
  ceiling waits for a comparison of the renders (`testing/PLANNED.md`, P14).
- No 3.9 backport release (a 0.3.1.1 that pip on 3.9 would pick). Python 3.9
  reached end of life on 2025-10-31. On 3.9, do not trust the header of a PDF
  you did not make yourself.
- The body text, `vote.py` and every decision and count.
- `publish.yml` still publishes a tag without running the tests. That is the
  next item (`testing/PLANNED.md`, P13).

## 0.3.1 - 2026-11-30

A panel of outside models reviewed 0.3.0 as published; nine returned a review.
Its headline promise - a refusal writes nothing - was false, and the one
reviewer that ran the code found a regression 0.3.0 introduced. Every finding
fixed below was re-run here first, and every new test fails on 0.3.0.

### A rotated page was emitted twice (regression in 0.3.0)

PyMuPDF returns `get_text()` coordinates for the UNROTATED page; every OCR
adapter reads a rendered pixmap, which is the page as displayed. On a page with
`/Rotate 90` or `270` no PDF word fell inside any OCR box. Up to 0.2.2 that
meant OCR never confirmed a word on such a page. 0.3.0's orphan-line recovery
then took every OCR line there for text the layer lacked and emitted it again.
MEASURED on 0.3.0, one line rotated by 90 or 270, two RapidOCR engines: the
sentence twice in the body, `words` 5 for four words, `agreed_exactly` 1.

PDF words are now mapped into the displayed page (`page.rotation_matrix`)
before they are compared with anything: the same page gives the sentence once,
`words` 4, `agreed_exactly` 4. Unrotated pages take the same path as before.
Every bbox in the evidence of a rotated page is now in display space. Word rows
used to be in the unrotated one, which is also why `verify_ai` cropped the wrong
region for them: `get_pixmap(clip=)` reads display space (measured).

### "Nothing was written" was false

0.3.0 imported each engine and ran its OCR in one loop, and refused only after
it. `--engines rapidocr_multi,tesserct` read the whole document, wrote
`<stem>.progress.json` with `"finished": true`, then exited 2 saying nothing
was written. All nine reviews found it.

- Engines are resolved (imported, not run) first. An unknown name, or fewer than
  two engines that import, is refused before the PDF is opened, a directory is
  created or any OCR runs.
- An engine that imports and then fails while running (its model cannot be
  downloaded) still ends in a refusal after the others have run. That path now
  removes the progress file it wrote, and the output directory if it made it.
- An unknown name is decided by whether the adapter module exists, no longer by
  reading the ImportError's `name`. A name listed twice counts once; a name that
  is not a string is a `TypeError`.
- `"finished": true` in the progress file now means the output files exist. In
  0.3.0 the first engine to finish its pages wrote it before the next one began.

### Exit codes

- A PDF that cannot be opened (missing, damaged, encrypted) and a `--lexicon`
  that cannot be read are refusals: exit 2 and one line. 0.3.0 left both as
  tracebacks with exit 1, the code that promises a written file.
- New: exit 3, an internal error - a bug, not the input; the traceback is
  printed. `classify()` raised `SystemExit` from library code, and the two
  integrity checks were `assert`s, which `python -O` removes. Both now raise
  `ScanQuorumInternalError`.
- `--no-strict` with an unknown engine name exits 1: the file was written, but
  not by the voters asked for. 0.3.0 exited 0 when two other engines voted.
- `--engines "rapidocr_multi, rapidocr_en"` - a space after the comma - was an
  unknown engine and a refusal. Names are stripped.

`build` now exits 0 for a full quorum, 1 when the file was written but the
quorum is degraded, 2 when it refused and wrote nothing, 3 on an internal error.

### Smaller

- Every refusal derives from `ScanQuorumRefusal`, and the exception classes are
  importable from `scanquorum` itself.
- The PDF is closed on every way out of `build()`, not only on success. On
  Windows an open handle locks the file; this release's own test found it when
  its temporary directory could not be deleted after an internal error.
- The line at the top of the body said "N words were NOT read identically by two
  independent OCR engines" and counted the rows only the RapidOCR pair agreed on
  as independent. 0.3.0 corrected the header for that, not the body. The body
  line now counts them and names them; it is unchanged when there are none.
- The `doctor` CI job sets `SCANQUORUM_REQUIRE_ENGINES=1`, which turns a skipped
  engine test into a failure: `unittest` exits 0 on skips.

### Corrections to the 0.3.0 entry

- "All three are governed by `strict=True`": the `TypeError` for a string
  `engines=` is not. It is raised in every mode.
- "three assert that `build()` REFUSES before any engine runs": true for those
  three cases only. Any engine that could load had already run.
- "matching the convention `doctor` already uses": the codes mean the same, the
  thresholds do not. `doctor` counts independent opinions; `build` exit 1 counts
  engines that voted. Without Tesseract `doctor` exits 1 and `build` exits 0; the
  header's `agreed_exactly_from_correlated_voters_only` says how much of the
  agreement is the RapidOCR pair alone.
- The CI comment's "first seen 2026-11-30" is UTC. In the maintainer's time zone
  it was still 2026-11-29, the release date.

### Not changed, and why

- Python 3.9 stays supported. Seven reviews said drop it, two said keep it;
  dropping it changes `requires-python`, which is not a patch-release change.
- `build` exiting 1 when only correlated voters agreed, to match `doctor`, would
  change the exit code of the commonest install. Left for a minor release.
- Two orphan boxes that overlap each other are both emitted, and text inside a
  graphic on a born-digital page is recovered as a line. Neither has been
  measured on a real document yet.

### Tested

- `tests/test_strict_and_mixed.py`: 19 cases, 10 + 9 new. The new ones run the
  real pipeline on stand-in OCR engines that read the PDF layer perfectly in
  display coordinates, so they need pymupdf and no OCR. Against 0.3.0 all nine
  fail (6 failures, 3 errors); here all 19 pass with skips turned into failures.
- `tests/test_safety.py`: a case for the 0.3.0 `_parse_choice` fix, which had
  none - an index, 71 spaces, then text on the same line.

## 0.3.0 - 2026-11-29

Written and measured 2026-08-18, released 2026-11-29; the dates inside this entry
are the measurement dates.

The 0.2.2 fix was correct and it was aimed at the wrong page. Plus two crashes
found by reading, one safety check that truncated its own input, and a test that
was in the repository and in no CI job.

### The MIXED page - 0.2.2 missed the commonest scanned exhibit

0.2.2 emits from OCR when `pg.get_text("words") == []`, i.e. when the page has
no text whatsoever. The commonest scanned exhibit is not that page. It is a page
with an exhibit stamp, a Bates number or a header in the PDF layer - five to
twenty words - and the entire body of the document as one image underneath.
There `words != []`, the pure-scan path never runs, the word-anchored path runs
instead, and it can only emit text it has anchors for. So the .md contains the
stamp and nothing else, while every engine's reading of the letter is discarded
exactly as it was before 0.2.2. The bug survived its own fix, and it survived it
silently: `pure_scan_pages` reads 0, which is true, and reassuring, and wrong.

MEASURED on a private three-page scanned letter (it cannot be redistributed,
so it is not in `samples/`) - characters of body text in the emitted .md:

| | body characters |
|---|---:|
| the PDF's own text layer | 1387 |
| ScanQuorum 0.2.2 | 1778 |
| **ScanQuorum 0.3.0** | **4999** |
| Adobe Acrobat OCR, same file | 5553 |

and in the header: `words` 235 -> 295, `agreed_exactly` 188 -> 245.

**The fix adds no threshold.** A threshold would have to guess what "too few
words" means. It uses structure the pipeline already computes: `layout.assign()`
gives each PDF word to exactly one OCR line box, so a box that owns NO word is,
by construction, a line the engines read and the PDF layer does not have. Those
boxes go through the same line-level `vote.decide` cascade the pure-scan path
uses, and carry the same `|NO_LAYER` tag.

The hazard is double emission, and it is the bug `layout.assign` was written to
kill: where two detections overlap, the loser owns nothing and would be emitted
a second time ("On On On November November November", one document inflated
1.29x). A box is therefore skipped when `ORPHAN_MIN_COVER` (0.50) of its area is
already covered by boxes that did own words.

- New header fields `mixed_pages_with_recovered_lines` and
  `recovered_lines_not_in_pdf_layer`. Zero on a document you know is scanned
  means the repair did not fire and what you are reading is the stamp.
- `--no-orphan-lines` / `orphan_lines=False` reproduces the exact 0.2.2 emission.

### Fewer than two engines is now an error, not a warning

`build(pdf, "D:\\some\\path")` - a caller passing a path where `engines=` was
expected - used to run to completion and return a normal result dict. A string
is iterable, so every CHARACTER of the path was tried as an engine name, every
import failed, every failure was swallowed, and the run finished with
`pdf_layer` as its only voter: 235 words, 0 agreed, 235 unconfirmed, exit 0.
The output was `page.get_text()` wearing this tool's header. A warning was
printed. Nothing a program could read said anything at all.

- `engines=` receiving a `str`/`bytes` raises `TypeError` naming the fix.
- An unknown engine NAME (a typo) is separated from "the adapter is present and
  its dependency is not". The first is the caller's error and is fatal; the
  second is a fact about the machine and is tolerated, as before.
- Fewer than two OCR engines raises `ScanQuorumInsufficientEngines`.
- All three are governed by `strict=True`, the new default. `strict=False` and
  `--no-strict` opt back into the old behaviour deliberately.
- On the command line a refusal exits **2** with a one-line reason and writes
  nothing - the code `doctor` uses for "cannot run". Left uncaught it was a
  traceback and exit 1, the code for "written, but degraded", so a pipeline
  reading exit codes would have gone looking for a file that was never made.
  An unknown engine name now raises `ScanQuorumUnknownEngine`, a `ValueError`
  subclass, so existing `except ValueError` code keeps working.

**This is a breaking change** for anyone who calls `build()` with one OCR
engine, or who relied on exit 0 from a run that had no quorum: that call now
raises (or, on the command line, exits 2) instead of returning. Pass
`strict=False` / `--no-strict` to keep the 0.2.x behaviour; the file then says
in its header, and with exit 1, that it is not a quorum.

### Two crashes, both found by reading, both after the expensive part

- **A blank page killed the header.** `frames_used[frame_engine] += 1` ran even
  when `frame_engine` was None - a blank verso, a separator sheet, a full-page
  photograph no engine boxed. That put a None key in the dict, and the header's
  `max(sorted(frames_used.items()), ...)` then compared None with a string:
  `TypeError`. It needed a document with both a blank page and a non-blank one,
  which is every scanned exhibit with a blank back, and it fired after all the
  OCR had been paid for. New header field `pages_without_ocr` counts them.
- **Two definitions of "unconfirmed" had drifted apart.** `classify()` sends
  `EMPTY` and `VOTE1/n` to the unconfirmed bucket; the emission loops decided
  what to put in the unconfirmed INDEX from a second, hand-written copy of that
  rule list, which listed neither. The symptom would not have been a wrong index
  - it would have been the closing `assert unconf_n == len(unconf)` failing at
  the end of a long run, with a message about an index rather than about a rule.
  `classify` moved to module level and both loops now call it. One definition.

### verify_ai: the safety check truncated its own input

`_parse_choice` matched an end-anchored pattern against `splitlines()[0][:80]`.
Truncating input before a `$` anchor can only ever turn a non-match into a
match - the wrong direction for the one function in this project whose entire
job is to refuse. A reply of `CHOICE: 12` followed by 70 characters of
whitespace truncates to something `\s*$` accepts. Now `re.fullmatch` against the
whole first line.

### The regression test for the 0.2.2 bug was in no CI job

`tests/test_purescan.py` is the only suite written as a `unittest.TestCase`, so
`pytest` collects it and a workflow that runs each suite as a script does not.
Measured 2026-08-18: `pytest tests` collected 1 test of 6 files, and
`.github/workflows/tests.yml` ran the other 5. Between them they covered
everything and neither said so. Both `test_purescan.py` and the new
`test_strict_and_mixed.py` are now steps in the `doctor` job, where
requirements.txt provides a real OCR engine.

The Linux leg for Python 3.9 now runs on `ubuntu-24.04`: `ubuntu-latest` moved
to Ubuntu 26.04, for which `setup-python` has no 3.9 build, and the leg failed
before running a test. Windows and macOS still test 3.9 on their latest images.

### Found by outside review of this very changeset, and fixed before release

A fourteen-channel panel was given the patched `build.py` and asked to refute it.
Two channels independently returned the same defect, and one returned a sharper
one. Both are repaired above the line, not filed:

- **The double-emission filter did not implement the hazard it names.**
  `_orphan_boxes` took the MAXIMUM overlap against ONE owned box. Two owned
  boxes covering 30 % and 40 % of disjoint halves of an orphan account for 70 %
  of it, while `max` sees 0.40, calls that "mostly uncovered" and emits the
  orphan anyway -- reintroducing exactly the duplication `layout.assign` exists
  to stop. Replaced with `_union_cover`, an exact union area by coordinate
  compression. A unit test now pins the 30 %+40 % geometry that the original
  single-overlap test could not fail.
- **The header sentence said "independent" and the number in front of it did not
  mean that.** `agreed_exactly` counts every row two OCR engines agreed on; on
  the commonest install those two are the RapidOCR pair, which shares a text
  detector. The qualification existed only as
  `agreed_exactly_from_correlated_voters_only`, a separate field. MEASURED on
  the same letter across this change: that field went 4 -> 31 while `agreed_exactly` went
  188 -> 245, so 27 of the 57 newly "confirmed" rows -- nearly half -- are one
  detector agreeing with itself. The warning now carries the qualification in
  the same sentence. This is the project's own signature defect and it had been
  reintroduced by the fix for another instance of it.
- `engines_unknown_name` added to the header: under `strict=False` an unknown
  engine name was printed and then dropped, appearing in no field a machine
  could read.
- The orphan NOTE now states that recovered records are whole LINES counted in a
  field called `words`, so a rate computed from the header mixes two granularities.
- `main()` returns exit code 1 when fewer than two OCR engines voted, matching
  the convention `doctor` already uses (0 = full quorum, 1 = runs but degraded).
  Previously `--no-strict` produced a degraded run and exit 0, so a pipeline
  checking only the exit code could not tell the two apart.

### Tested

- `tests/test_strict_and_mixed.py`, new: ten cases. Seven need no OCR engine at
  all: three assert that `build()` REFUSES before any engine runs
  (string-as-engines, path-as-engines, unknown engine name), one that the
  command line refuses with exit 2 and writes nothing, one pins `classify`
  as total, and two pin the double-emission filter (`_orphan_boxes`, and
  `_union_cover` on the 30 % + 40 % geometry). Three need rapidocr: the
  stamped-scan fixture (a real text-layer header over a rasterised body, with
  both halves of that shape asserted before the run), the blank-page fixture,
  and one engine refused while two make a quorum.
- All six existing suites re-run green at this commit: vote parity (11,780
  candidate sets), safety, gold set, risk-coverage, doctor, pure scan.

## 0.2.2 - 2026-08-17

A silent-failure bug found while using this tool on a corpus it was not built
for: PDFs with NO existing text layer.

`build.py` was anchored to the PDF's own words as landmarks -- the whole
voting loop iterates over `pg.get_text("words")`. On a pure scan that list is
empty, `layout.assign(frame, [])` returns an empty owner map, every `for bi in
order` iteration then reads `owner.get(bi, []) == []` and emits nothing. The
fallback "words the frame did not cover" loop iterates the same empty list a
second time. The .md file comes back with a valid YAML header, a warning that
says "0 unconfirmed" (technically true and materially false: the unconfirmed
count only exists relative to what was emitted, and nothing was), and an
empty body. Every OCR engine has already run to completion and its boxes are
thrown away.

Found on a private corpus of scanned exhibits on 2026-08-17. Five of five
pilot SCAN documents (four scanned papers and one screenshot) came back with
0 emitted rows from the OCR half of the pipeline. Three of the five still
emitted 10-19 rows, but only because an exhibit stamp had been added to
the PDF layer by the packaging tool -- so the "OCR output" was that one stamp
line read three times, not the document read once. If the stamps had not
been there, the count would have been zero for all five.

The consequence is exactly the failure mode this project exists to catch: a
report that says nothing needed a person's attention while producing an
artifact that was invisibly hollow. The bug is at build.py:150-268 in the
pre-fix code and had never fired in the paper's corpus because every EOIR
document there had a text layer.

### Fixed

- **New pure-scan emission path** in build.py (`_emit_pure_scan_page`). Runs
  when `pg.get_text("words") == []` and at least one engine produced boxes for
  the page. Voting is line-to-line rather than word-to-word (there is nothing
  in the PDF to anchor to), using the same `vote.decide` cascade the word path
  uses -- so LEX still refuses Capitalised tokens, PATTERN still requires
  digit-match from at least one other engine, and MEDOID still flags rather
  than accepts. IoU threshold 0.30, matching the workaround pilot
  (`ocr_pilot_v2.py`) that first characterised the bug on real files.
- Every rule tag on this path is suffixed with `|NO_LAYER`. `classify()`
  splits on `|` and reads the base, so the four accounting buckets are
  unaffected; the suffix exists so a reviewer scanning `evidence.json` can
  tell at a glance which rows came from OCR only.
- **New header field `pure_scan_pages`** with the count of pages that fell
  into this path. A run's header is where a downstream reader looks first,
  and the count being zero versus non-zero changes what "line granularity"
  means for the rest of the numbers on this page.
- **Header warning** prepends a "NOTE: N of M pages had no existing text
  layer" clause when the count is non-zero. Explains the coarser SEP/NUM
  behaviour so nobody has to reverse-engineer the difference.

### Tested

- `tests/test_purescan.py` builds a minimal pure-scan PDF fixture from a PIL
  render (no text layer at all, verified inline), runs `build()`, and asserts
  the .md body is non-empty and `pure_scan_pages` is at least 1. It also
  asserts that at least two rendered tokens survive round-trip through OCR,
  as a coarse sanity check that the emitted body reflects the image content.
  Skips if PIL / rapidocr / onnxruntime are missing, matching the doctor
  suite's philosophy that missing-engine paths must fail explicitly rather
  than silently.
- `test_vote_parity.py`, `test_goldset.py`, `test_riskcov.py`,
  `test_safety.py`, `test_doctor.py` -- unchanged, unaffected. This is a new
  code path, not a change to any rule.
- Smoke run on the original 5 pilot documents: rows emitted per file rose
  from `0-19` to `16-69`, matching what the pilot's workaround already
  produced. See the OCR report at
  `07-Исследования-и-рецензии/OCR-exhibits-2026-08-17/OCR-EXHIBITS-НАХОДКИ.md`
  (private repository) for the per-file counts.

### Not fixed

- On a pure-scan page the pipeline still emits at LINE granularity. That is
  not a workaround; it is a consequence of having no per-word anchors. A
  future release could add per-word bounding boxes from an engine that
  reports them (Tesseract does) and vote per-word inside each line, but that
  is a design change, not a bug fix, and the coarser SEP/NUM behaviour is
  reported honestly here rather than hidden.
- The mixed case -- a page with a partial text layer, e.g. the stamped
  document above -- still runs the word-anchored path and misses whatever is
  in the image but not in the layer. This is a separate problem (MIXED, not
  SCAN, in the classifier) and would need a different fix: emitting from both
  paths on the same page and reconciling their overlap. Scoped as a follow-up.

## 0.2.1 - 2026-08-09

The two measurements every reviewer of the paper asked for, now shipped and recomputable.
No change to the voter; the parity fixture still replays byte for byte.

- **The risk-coverage curve** (`tests/test_riskcov.py`, fixture
  `tests/fixtures/index_census.json`): accepted-token accuracy against coverage for
  fourteen acceptance policies, from unanimity-only (77.3 % coverage, 0 errors in 7 gold
  crops, unweighted Wilson floor 64.6 %) to everything-emitted (98.9 % coverage, estimated
  99.3 %, Manski band [97.7, 99.3]).
- **The single-engine confidence baseline**: `rapidocr_multi` alone, thresholded on its own
  line-level confidence, spans 95.9–98.7 % across coverages and barely sorts its own errors.
  The ensemble's point estimate is above it at all fourteen policies matched in both
  directions, and the paired per-resample difference excludes zero at every point; the fair
  word-level challenger (Tesseract) is indistinguishable at the ≤ 83 % coverage it can reach
  and cannot go higher. Round-3 corrections folded in same day: the never-sampled mass is
  560 tokens (1.9 %), not 597; the original head-to-head matched only upward, which flattered
  the ensemble. "No change to the voter" below means no change between 0.2.0 and 0.2.1; the
  34 divergences the replay reports are recorded lab evidence vs shipped code, documented
  since 0.2.0.
- The measuring script's **first version was itself wrong** — it divided an estimated
  numerator by an exact denominator and printed accuracies above 140 %. Recorded in
  `testing/TESTED.md` round 4 with the fix (a Hájek ratio), because a rejected instrument
  that vanishes is an instrument someone rebuilds.
- Replaying all 29,853 recorded decisions through the shipped voter (not just the 11,780
  distinct sets) found the recorded evidence and the shipped code disagree on 34 rules —
  the 33 tie-policy moves plus name translation — and on two gold crops (#27, #38) where
  the shipped code now refuses instead of guessing; #27's guess was wrong, #38's was right.

## 0.2.0 - 2026-08-06

A second round of outside review, this time by six independent models with live web search.
Everything below is a correction. Nothing new was added to the voter.

### The header overstated the only claim this project makes

`accepted_by_quorum` counted `VOTE*` together with `SEP`, `NUM`, `LEX` and `PATTERN`. On the
41-page EOIR index that reports **29,160 of 29,853 words (97.68 %)** as "read identically by at
least two independent OCR engines", when the number that actually won a vote is **25,838
(86.55 %)**. An eleven-point overstatement, in the machine-readable header, in the field a
downstream model is most likely to trust.

`LEX` is the clearest case: it picks whichever candidate is in a dictionary. That is a lookup
breaking a tie, not a second engine agreeing.

Replaced by four fields that **partition** the corpus, with an assertion enforcing it:

- `agreed_exactly` — two or more independent engines produced the same string
- `agreed_on_digits_not_punctuation` — same digits, different separator. `12-869` against
  `12 869` is the difference between two case citations
- `chosen_by_rule_no_second_engine` — dictionary or pattern, no corroboration
- `unconfirmed` — disputed, medoid-flagged, or seen by one engine only

`unconfirmed` is separately asserted to equal the number of records in the index file it names,
so "listed in X" is a fact rather than a caption. `classify()` raises on an unrecognised rule
instead of assigning one, because the original failure was a rule quietly landing on the
flattering side of the line.

### Claims removed because they were not true

- **`--detect-truncation` was described in `artifacts/ARTIFACTS.md` as "shipped".** It does not
  exist. The flag is in no code path. It told readers the largest known residual error class
  already had a defence.
- **The README said unconfirmed words are rendered as cropped images.** No code renders a crop.
- **The README's sidecar example was a hand-written illustration** showing a superseded warning
  string, a wrong version, and engine names (`rapidocr-v6-multi`, `tesseract-5.5-lstm`) that no
  code path produces. It is now real output, pasted from a run.
- **The producer of the main test document was wrong.** README said `Adobe Acrobat 25 Paper
  Capture`; the file's own metadata says `Acrobat PDFWriter 4.0 for Windows NT`, matching
  `samples/MANIFEST.json`. Found by an outside reviewer that read both files.
- **Prior art was dismissed on a negative search** ("what we did not find was..."). Rewritten
  with the actual literature: ROVER, ISRI/UNLV `vote`, Lund and Ringger, Handley, Chow,
  selective prediction, Calamari, OCR-D. Most of this system is thirty years old and the
  README now says so.

### The accuracy figures are now recomputable by a stranger

`tests/fixtures/goldset.json` ships the reference standard: 60 crops from the EOIR index, each
with what a human read from the page at 900 dpi and what each voter read. `tests/test_goldset.py`
scores it, prints Wilson intervals beside every point estimate, and reports per-rule accuracy.

This also resolves a discrepancy nobody had explained: **60 crops were labelled, 4 have an
unusable frame (`BAD_BOX`), 56 are scored.** Both numbers appeared in different documents and
neither said why.

The test carries a permanent check on its own reference standard: *if every engine agrees and
the human disagrees, suspect the human.* An earlier version of the labels was read from a
contact sheet whose padding caught the neighbouring line, and five of sixty were wrong.

### Install became checkable instead of hopeful

- `scanquorum doctor` — probes every dependency by importing it, every engine by running it on
  a generated page and checking it reads back the text that is on it. Exits 0 ready, 1 degraded,
  2 broken. Every failure prints the exact command that fixes it.
- `requirements.txt` with `==` pins, because RapidOCR selects model weights by enum and an
  upstream patch release can move the models under a published number.
- `INSTALL.md` with per-platform Tesseract instructions, `AGENTS.md` for an AI agent asked to
  set this up, and CI that verifies the degraded case rather than only the happy one.

`doctor` was itself written wrong twice and both defects died on first execution: it handed PNG
bytes to adapters that take a PDF path, and it guessed an import name that does not exist. It
now has its own test suite, including a negative control.

## 0.1.0 - 2026-08-06

First public release.

### Included
- `scanquorum.vote` - the decision cascade. Every rule returns a candidate some engine
  proposed, or nothing. No rule composes text.
- `scanquorum build` - full pipeline: PDF in, Markdown sidecar with a provenance header,
  an index of unconfirmed places, and the full evidence record out.
- Four engine adapters: the PDF's existing text layer, two RapidOCR configurations and
  Tesseract 5.
- `scanquorum verify-ai` - a vision model may CHOOSE among engine readings or abstain. It
  cannot supply text; that is enforced in the parser, not requested in the prompt. Every run
  includes negative controls and prints the abstention rate.
- `tests/test_vote_parity.py` - replays 11,780 real decisions recorded from the measured run.
- `tests/test_safety.py` - the model-reply boundary.
- Five sample documents, each verified byte-for-byte against the government's own copy.

### Fixed before release
- **Ties resolved by dictionary ordering, in four places.** 165 of 11,780 distinct decisions
  (1.40 %) changed answer when the engines were reordered; 29 changed a digit. Found by the
  parity test. Punctuation-only ties now use a stated rule; digit-level ties become disputes.
  No gold-set crop changed, so the published accuracy still describes this code.
- **Neural OCR line boxes looked up as word boxes**, which silently muted two of four voters:
  `VOTE4/4` collapsed from 77 % to 0.3 % while the output still looked healthy. Adapters now
  declare their granularity.
- **Crash on a Windows console** using a legacy code page - the tool died on its own
  "engine not available" warning, destroying the diagnostic it was delivering.
- **`_parse_choice` crashed on a blank model reply**, and accepted `CHOICE: 12-855` as
  index 12 whenever twelve or more candidates were offered.
- `--out-dir` did not create the directory it was given.
