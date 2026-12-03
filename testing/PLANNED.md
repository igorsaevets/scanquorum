# Decided, not yet built

Work that has been argued through and accepted, but is not in the code. Distinct from
[TO-TEST.md](TO-TEST.md), which holds things nobody has decided yet because nobody has
measured them.

An entry leaves this file only by being built, or by being moved to
[TESTED.md](TESTED.md)'s rejected section with a reason.

---

## P1 — Ship the truncation detector as a first-class command
Exists in the lab as a script; not yet wired into the CLI. It runs a second engine with
independent layout analysis and flags any accepted token that is a proper substring of what
that engine read at overlapping coordinates.

**Why it matters:** truncation is the majority of the residual error (7 of 7 observed
mistakes), and it is the one class the vote cannot see. Measured false positives on this
corpus: hyphenation 3, punctuation 0.

## P2 — `--md-sidecar` provenance header, with page markers
> **Status 2026-11-30: built.** Every `build` writes `<stem>.md` with the header and
> `<!-- page N -->` markers, no flag needed. The inline-marking flag was not built; the body says
> "None of them is marked inline". The header's serialization is unsafe: see P9.

Specified in the README and partially implemented. The header carries the engine list,
the counts, the source hash and the sentence addressed to the reading model. Page markers
(`<!-- page 12 -->`) let a quotation be traced back without opening the PDF.

**Open decision:** whether unconfirmed spans are also marked inline. Marking them inline
makes the file self-describing but breaks byte-exact quotation, which is the property the
whole tool exists to provide. Current plan: header and separate index only, inline marking
behind a flag that is off by default.

## P3 — A single `scanquorum doctor`
> **Status 2026-11-30: built in 0.2.0** (exit 0 / 1 / 2). Its quorum threshold still differs from
> `build`'s: see P11.

Report which engines are installed, which are missing, what the tool will and will not do
in that configuration — and exit non-zero only when it genuinely cannot run.

**Constraint, learned the expensive way on a sibling project:** a status line that
contradicts its own exit code is worse than none. A partial install is a *supported* state
and must not be reported as a failure.

## P4 — Ports of the remaining lab tools
`quote_check` (given a phrase, tell me how many places in it need eyes and show the crops),
`quote_insert` (byte-exact substitution into a document, with refusal when unconfirmed
places remain), and the human review window. All three work in the lab; none has been
generalised past one corpus.

**Rule for the port, and it is not optional:** each must arrive with a parity fixture in
the same shape as `tests/test_vote_parity.py`. A hand transcription that nothing checks is
how measured behaviour quietly stops being the shipped behaviour.

## P5 — Rename the `adobe` voter
> **Status 2026-11-30: half built.** The code and every output call the voter `pdf_layer`
> (`grep -c adobe scanquorum/*.py` = 0 in every file). The replay fixture
> `tests/fixtures/decisions.jsonl` still names it `adobe` in all 11,780 rows. That is harmless,
> because names pass through the parity test unchanged. Rename it there only together with the
> next deliberate fixture regeneration.

The code calls the pre-existing text layer `adobe` throughout. Measured on the sample set:
**19 of 23 scanned documents had their layer made by Visioneer PaperPort, not Adobe**, and
three more by LuraTech. The name is wrong for most inputs and misleads anyone reading the
evidence file.

Rename to `pdf_layer`. Deferred only because it changes the key in every recorded fixture
and must be done together with a fixture regeneration, not before it.

## P6 — Accept documents with no text layer at all
> **Status 2026-11-30: built in 0.2.2** (`_emit_pure_scan_page`, header field `pure_scan_pages`).
> A recall gap it leaves is in TO-TEST.md, G15.

Today the pipeline aligns candidates against the existing layer's word boxes. A pure image
PDF has no such frame. The engines can supply the frame themselves, but the alignment code
assumes one exists.

**Why it is not urgent:** the tool's value case is documents that *have* a layer nobody
verified. A document with no layer is a plain OCR job, which many tools already do.

## P7 — Per-document reference standard before any batch output is published
Standing rule rather than a feature: no ensemble artefact goes into a folder of real
documents until that document class has a measured reference standard. An unmeasured
artefact in a legal folder looks exactly as authoritative as a measured one, and nothing
downstream can tell the difference.

---

## P8 — render a crop for every unconfirmed word

**Status: not started. Named here because the README promised it and did not deliver it.**

Until 0.2.0 the README said the tool "will render each one as a cropped image so a person can
look at it in three seconds", and two other passages leaned on that promise. No code path in
`build` renders an image. The renderer exists in the unpublished lab tree, where the reviewing
was done by hand at 900 dpi; it was never ported.

What it needs: for each entry in the unconfirmed index, render its bounding box from the page
at a readable dpi with a little padding, write it beside the index, and reference it from the
JSON. `scanquorum/verify_ai.py` already contains a working `_png(pdf, page, bbox, dpi, pad)`
that does exactly this for the vision-model path, so the work is wiring rather than invention.

Why it matters more than it looks: the human-review step is the entire justification for
refusing to guess. Coordinates are a promise that someone will open a PDF viewer. A crop is
three seconds.

---

# From the outside audit of 0.3.1 (read 2026-11-30)

An outside audit of `v0.3.1` (`8579730`) was read in full. Every claim below was re-checked on
the maintainer's machine before being written here, by running it where that was possible. The
audit's notes stay outside the repository. Each entry gives the measurement and the check that
shows it is fixed. Entries are in build order.

## P9 — 🔴 The YAML front matter is assembled by string interpolation, so a PDF can rewrite it
**Status: BUILT in 0.3.2** — `scanquorum/front_matter.py`, `tests/test_front_matter.py` (fails on
0.3.1: 5 failures, 53 errors). The serializer quotes every string, and it escapes the invisible
characters as well as the non-printable ones: bidi controls, zero-width characters, variation
selectors and tag characters. Integers, booleans and null are YAML plain scalars, not JSON. A
float is refused. Lone surrogates become U+FFFD, because libyaml rejects `\uD800`. The same
output was checked by hand with ruamel.yaml 0.19.1 and js-yaml 4.1.0: 4047/4047 strings.
Left open:
- the producer can still carry plain-language instructions to the reading model. Quoting fixes
  the structure, not the meaning (see TO-TEST G17);
- the body's first line embeds the file stem raw inside backticks (part of P10).

**Target: 0.3.2.** The loop after `md = ["---"]` in `build.py` JSON-encodes only lists and dicts.
Every other value goes in raw, and three of them come from outside: the file name
(`source_pdf`, `unconfirmed_index`) and the PDF's own producer metadata
(`existing_layer_producer`). The file name also reaches the `warning` text.

Measured on 0.3.1 with stand-in engines (no OCR):
- **Producer `Acrobat\nagreed_exactly: 999999\nunconfirmed: 0`.** The header gets a second
  `agreed_exactly`. PyYAML 6.0.3 keeps the LAST duplicate and returns `999999`; the run had
  measured 8. `existing_layer_producer` comes after every trust count, so it can override any of
  them. js-yaml and ruamel refuse duplicate keys, so each kind of reader fails differently.
- **File name `sample # authoritative.pdf`.** PyYAML reads `source_pdf: sample`; the rest of the
  name becomes a comment.
- **Producer `Acrobat: trusted\nwarning: injected`.** `ScannerError`, and the whole header
  becomes unreadable.
- **The terminal summary prints the producer raw**, so the console shows the forged line too.

**The audit's own recipe is not safe either.** It proposed `json.dumps(v, ensure_ascii=False)`
for each value. Measured with PyYAML 6.0.3:
- U+0085 (NEL) comes back as a space.
- U+007F, C1 controls, U+FFFE and lone surrogates raise `ReaderError`.
- With `ensure_ascii=True` those survive, but any character above U+FFFF (emoji, many CJK) comes
  back as two lone surrogates.

PyYAML implements YAML 1.1, where NEL, LS and PS are line breaks, and it is the most common reader
of front matter in Python.

**Fix.** Write one serializer and use it for every header value, `warning` included, with no
hand-written `>` block:
- numbers, booleans, null, lists and dicts as JSON;
- strings as a double-quoted scalar that also escapes everything outside YAML's printable set,
  plus NEL, LS and PS (`\x..`, `\u....`, `\U........`).

Also add `schema_version`, and print untrusted strings to the terminal with control characters
escaped. Add no runtime dependency.

**Done when:**
- A test builds PDFs whose producer and file name carry `#`, `: `, newline, CRLF, `---`, `*a`,
  `&a`, `!t`, `[`, `{`, NEL, LS, PS, DEL, C1, U+FFFE, an emoji and a 10,000-character string.
- It parses each header with PyYAML (a test-only dependency) and asserts the exact key set and
  every value and type.
- A property test over random code points does the same.
- Decisions, counts and body bytes are unchanged: the parity and strict/mixed suites pass.

## P10 — 🔴 The emitted text is normalized: "byte-for-byte" and "never invents a character" are false
**Seen on a real document (MIXED pilot, 2026-12-01):** a printed footer URL reads `https://…` on the page
(compared on a crop) and `https:/…` in the body, five times over (P23). `DASHES` also maps `·` and `•` to `-`, so a
bulleted layer comes out as hyphens.
**Russian text loses doubled letters (2026-12-02; first raised by a panel voice, measured on the frozen 0.3.2
`vote.py`):** `collapse()` squeezes runs of ANY character outside `[A-Za-z0-9]`, Cyrillic letters included: `Россия` →
`Росия`, `программа` → `програма`, `Иммиграция` → `Имиграция`, `класс` → `клас`. `skel()` of every Cyrillic word is `''`
and `noise()` counts each Cyrillic letter as noise. No voter reads Cyrillic, so on a Russian page the body is the PDF layer
through `vote.collapse(w[4])` (`build.py` NO_OCR / OCR_BLIND / fallback branches): every doubled Cyrillic letter in it is
gone. The fix must keep a Cyrillic word with a doubled
letter byte-for-byte from layer to body (test), and the ASCII classes in `skel()`/`noise()` need a Unicode-aware decision
before any Cyrillic voter is added.
**On the private MIXED corpus (2026-12-02):** 40 layer words with a doubled Cyrillic letter on its 4 Russian pages,
none reached the body intact (25 lost the letter, 15 became Latin, TO-TEST G22); 27 more on other pages, 1 intact.
Normalization also changes words no engine saw: 951 of 8,229 `ONLY_ONE|OCR_BLIND` words. The corpus has no page
without OCR, so the NO_OCR branch (body = raw layer, evidence = `collapse()`) was not exercised there.
**Target: 0.4.0.** `vote.collapse()` was written to make vote KEYS: it applies NFKC, folds dashes
and squeezes any run of one repeated non-alphanumeric character. It also produces the TEXT:
- `decide()` returns `pick_form([collapse(v) ...])` for VOTE, `collapse(v)` for SEP and NUM, and
  `norm()` for ONLY_ONE;
- `build.py` writes `vote.collapse(w[4])` for every PDF-layer word that no OCR confirmed
  (`ONLY_ONE|NO_OCR`, `ONLY_ONE|OCR_BLIND`, and the undecided fallback).

**Measured end to end on 0.3.1,** with stand-in engines that read the PDF layer exactly. The PDF
layer and both engines read `(1933));`, `1182(a)(9));`, `on...` and `alien…`. The header counts
all 12 words as read identically (VOTE3/3), and the body says `(1933);`, `1182(a)(9);`, `on.` and
`alien.`. An ellipsis, which in a quotation marks an omission, becomes a full stop. Also
`--` → `-`, `½` → `1⁄2`, `™` → `TM` and `·` → `-`.

**Measured on the replay fixture** (11,780 candidate sets):
- In 307 sets the decided text equals no raw candidate: SEP 224, SEP= 39, MEDOID_FLAG 14,
  VOTE3/4 12, ONLY_ONE 5, VOTE2/4 4, VOTE4/4 3, VOTE2/3 3, NUM 2, PATTERN 1.
- In 531 of the 7,999 VOTE rows the agreeing engines' raw forms differ (23 of them by letter case
  only), yet all 531 count as "read identically".

No test backs the README's "returns a candidate that some engine actually proposed".
`test_vote_parity.py` checks parity with the lab's recorded decisions, and those contain the same
307 sets.

**Fix without changing a single decision.**
- Keep `chosen` (canonical) for voting and evidence.
- Emit a LITERAL form in the body: the raw text when every supporter's raw form is identical,
  and the PDF layer's own `w[4]` on rows with a single source.
- Record per row `raw`, `canonical` and the normalizations applied.
- Split the header count into `literal_exact` and `normalized_equivalent`.
- Once raw text reaches the body, escape `<!--` in it, so that a text layer cannot forge
  `<!-- page N -->` markers. Today `collapse` breaks such a marker, but only by accident.
- SEP and NUM rows have no literal winner (`12---869` against `12369`): keep the canonical form
  and mark it.

**Until then (2026-12-01):** README point 2 and its table still say «read identically», and
only point 4 says that the text is normalized. In the next release, add «after normalization
(point 4)» to point 2 and to that table row. Wording only, no count changes.

**Keep the raw code points (2026-12-01).** NFKC and Unicode's own confusables data disagree on some letters:
NFKC maps `ſ` (U+017F) to `s` and `𝐈` (U+1D408) to `I`, while confusables.txt 18.0.0 maps them to `f` and `l`
(checked in the file and with `unicodedata`). NFKC folding can therefore change a letter, not just its form, and a
confusable flag (TO-TEST G22) needs the raw text. Evidence: `research/LITERATURE.md` §8, item 60.

**Done when:**
- A property test shows every unanimous or single-source token in the body is byte-equal to a
  raw candidate.
- The three unanimous VOTE4/4 cases come out raw.
- A script regenerates the README table.
- The parity fixture is untouched.

## P11 — `doctor` and `build` disagree on what a quorum is
**Target: 0.4.0.** This was already deferred in CHANGELOG 0.3.1, "Not changed, and why", and the
audit reached the same finding independently.
- `doctor.independence()` folds `rapidocr_multi` and `rapidocr_en` into one opinion and exits 1.
- `build` in strict mode needs only two loaded modules and exits 0 for that same pair.

**Fix.** One policy function for doctor, build, the header and the exit code. Correlated
recognizers may strengthen agreement on characters, but never count as a second layout opinion.

**A crash reaches the same exit 0** (read in 0.3.2). `run_engines()` catches any exception an
adapter raises while running and moves the engine to `missing`. With the default three OCR engines, a
Tesseract crash in the middle of a run leaves the RapidOCR pair: `len(ocr) == 2` passes the strict
check, `len(hdr["engines"]) == 3` passes the exit check, and `build` exits 0. The header names the
engine under `engines_unavailable`, without the reason. The audit (§15) also asks to tell an unavailable
engine (no model, no binary: degraded, exit 1) apart from a bug in an adapter (an exception in its
parser: the run is invalid, exit 3).

## P12 — 🔴 `verify-ai` is advertised but cannot be used as documented
**Target: the honesty part next, the rest with P8.** Measured:
- The `--pending` help says the file is "written by `scanquorum check --ui`". No such command
  exists, there is no `verify_ui.py`, and nothing in the package writes `pending.json`.
- The default `--model qwen/qwen3.8-vl-max` is not in OpenRouter's public `GET /api/v1/models`
  on 2026-11-30 (472 ids). Qwen models that accept images are listed, but none has that name.
- The prompt says "the region inside the red box", but `_png()` only crops and draws no box. The
  crop is the token ±150 pt horizontally and ±60 pt vertically, so the image holds many tokens.
- A failed request is printed and skipped, and the command still returns 0.
- `audited = bool(ctrl_total) and rate >= 90` passes on one control out of one. An exact
  one-sided 95 % lower bound ≥ 0.90 with no failures needs n ≥ 29 independent controls
  (0.05^(1/29) = 0.902), and crops from one PDF are not independent.

**Now:**
- Mark the command experimental in `__main__`, the README and INSTALL.
- Require `--model`: no default, and no automatic swap to a "similar" model.
- On any failed request, exit non-zero and write `complete: false`.
- Never write `audited` below the bound above.
- Default `--pages` to 0 (the audit's §7, not carried over on 2026-11-30). Today it is 1,
  so each crop goes out with up to 9,000 characters of the text layer: its page and the pages on either
  side, 6,000 per page (`_page_text`). That sends far more of the document than one word needs, puts
  untrusted layer text into the prompt, and shows the model the very layer under test.

**Later, with P8:**
- a generator for the pending file;
- the box actually drawn, on an image with page context;
- positive and negative controls;
- an attempt log: model, provider, request id, usage;
- before the command loses «experimental»: the order, blank-image and prior controls of TO-TEST G21 (VLMs
  chose the prior-consistent candidate 18.2–52.1 % of the time in VTK-Bench, arXiv 2611.33725; with the image
  removed, open-weight VLMs keep a 1–9 % floor, arXiv 2606.10400).

## P13 — The publish workflow does not run the tests it says it runs
**Target: its own prompt, before 0.4.0.** The comment in `publish.yml` says "WHY THIS RUNS THE TEST
SUITE BEFORE UPLOADING". The jobs run `build`, `twine check` and `scanquorum version` on the wheel,
and nothing else; they do not depend on `tests.yml`.

GitHub API, 2026-11-30:
- environment `pypi` has no protection rules and no deployment branch or tag policy;
- `main` is unprotected;
- there are no rulesets.

So a `v*` tag on any commit, or `workflow_dispatch` from any branch, uploads. Today the order
PR → green CI → tag holds only because the release procedure is followed by hand. PyPI's security
model page says Trusted Publishing "does not assert the safety of the code", and that "weaknesses
in those workflows can be equivalent to credential compromise".

**Fix:**
- Make `tests.yml` callable (`workflow_call`) and put it in `publish`'s `needs`.
- Refuse `workflow_dispatch`, or require a tag ref.
- Assert that the tag, `scanquorum.__version__` and the wheel metadata are equal, and that
  CHANGELOG has a heading for that version.
- Allow environment `pypi` to deploy only from `v*` tags.
- Pin actions to full commit SHAs. Dependabot already watches `github-actions` and updates SHA
  pins.
- Correct the comment.
- After pinning, turn on the repository setting «Require actions to be pinned to a full-length commit
  SHA» (GitHub changelog 2025-08-15), so that a later edit cannot bring a tag back. On 2026-12-01
  `GET /repos/{owner}/{repo}/actions/permissions` returned `sha_pinning_required: false`.
- From the audit, not yet listed here: the build tools are installed without hashes, and the tests run
  on the source tree, not on the wheel that is uploaded. Build once, test that wheel, publish that file.

## P14 — 🔴 The PDF parser: Python 3.9 forces a MuPDF with published CVEs; the `<2` cap blocks future fixes
**Target: 0.3.2 for the floor; 0.4.0 for the cap.**

What the package currently allows:
- `pyproject.toml` allows `pymupdf>=1.24,<2` on `requires-python >=3.9`.
- On PyPI, PyMuPDF 1.24.14 requires Python ≥ 3.9. PyMuPDF 1.26.7 through 1.28.2 require ≥ 3.10.
  PyMuPDF 2.0 and 2.2 require ≥ 3.11.
- So on Python 3.9 the newest PyMuPDF pip can install is 1.26.5, the last release that still
  allows 3.9. The CI 3.9 legs pass on exactly that.
- On 3.10 and later pip resolves to 1.28.2, but it never upgrades a PyMuPDF that is already
  installed and satisfies `>=1.24`.
- PyMuPDF 1.x bundles the MuPDF of the same number (measured: 1.28.2 → MuPDF 1.28.2). For 1.26.5
  that is an inference from the numbering. PyMuPDF 2.0 bundles MuPDF 1.28.5 (measured).

What NVD says about those MuPDF versions:
- **CVE-2026-25556**, MuPDF 1.23.0–1.27.0: double free in an error path of
  `fz_fill_pixmap_from_display_list`, CVSS 7.5. Whether `build`'s rendering reaches it was not
  traced.
- **CVE-2026-3308**, listed for MuPDF 1.27.0: integer overflow in `pdf_load_image_imp`, leading to
  a heap out-of-bounds write, CVSS 7.8. Whether 1.26.x is affected was not checked.

Loading images is what `build` does on every scanned page, and the tool exists to read PDFs that
come from somebody else.

**Floor (0.3.2): BUILT.** `requires-python >=3.10`, `pymupdf>=1.28,<2`, `doctor` asks for 3.10,
CI legs 3.10/3.12/3.14. Each leg installs PyMuPDF and runs `tests/test_front_matter.py`, which
also reads `pyproject.toml` for the floor. setup-python has 3.10 everywhere (manifest read
2026-11-30): 3.10.22 for Linux 26.04, 3.10.11 for Windows x64 and macOS arm64. Users on 3.9
keep resolving to 0.3.1. Python 3.9 reached end of life on 2025-10-31 and 3.10 on 2026-10-01
(devguide.python.org).

**Cap (0.4.0):** PyMuPDF 2.0 shipped on 2026-10-19 and the latest is 2.2 (2026-11-25). No 1.x
release has appeared since 1.28.2 (2026-08-06), so with `<2` no future parser fix reaches users.
- Measured: `tests/test_strict_and_mixed.py` (19 tests, no engines) passes on PyMuPDF 2.0 with
  Python 3.14.4.
- Widening to `<3` needs no further Python drop: pip resolves to 2.x on 3.11 and later, and to
  1.28.x on 3.10.
- First check that rendering is unchanged: byte-compare the pixmaps of the sample pages between
  1.28.2 and 2.x, the way rapidocr 3.10.0 was checked (PR #6).
- Decide the floor in the same release. Python 3.10 reached end of life on 2026-10-01, and every
  PyMuPDF 2.x requires 3.11 (PyPI, 2026-12-01). Even after `<3`, a 3.10 user stays on 1.28.2, with the
  hangs that only 2.0 fixed. Moving the floor to 3.11 together with the cap gives every user a
  maintained parser; the audit suggests announcing it one release ahead.

Read 2026-11-30 (NVD API, PyMuPDF `changes.txt`). These make the cap a security item too:
- **NVD lists MuPDF 1.28.2 under two medium entries.**
  - CVE-2026-112036, "up to 1.28.5": a double free in `free_char_list` (`pdf-xref.c`), CVSS 4.3,
    status Deferred, patch `3984925b`.
  - CVE-2026-92413: a null dereference in `pdf_open_filter`, "up to" commit `b6d17493`, CVSS 4.3,
    patch `3df1e30f`.
  - PyMuPDF 2.1 uses MuPDF 1.28.6. Whether 1.28.6 contains either patch was not checked.
- **PyMuPDF 2.0 fixed hangs that 1.28.2 has.** #5082 is a 1.28 regression: `get_pixmap()` and
  `get_text()` hang at 100% CPU on one PDF. #5125: `get_pixmap()` never returns on a tagged page
  with many MCIDs. A hang on an untrusted PDF is a denial of service for a batch run.
- **PyMuPDF 2.x is a different package to depend on.**
  - 2.0 bundles PyMuPDF Layout and PyMuPDF4LLM ("layout analysis is enabled by default").
  - 2.1 fixed the eager layout initialization of 2.0, which cost CPU and threads on import.
  - In 2.2, `get_text` fails on an unrecognized option instead of falling back.
  - Measure import time and installed size, not only renders.
- 2.0 also fixed CVE-2026-82035 (path traversal in PyMuPDF's own CLI font extraction).
  ScanQuorum does not call that CLI.

## P15 — The outputs are not written as a set
**Target: 0.4.0** (deferred as "atomic writes" when the 0.3.1 panel was read). The three files and
then `progress.json` are overwritten in place, one after another. A crash between two writes
leaves a mix of old and new files, and two runs on the same stem collide.

**Fix.** Write each file to a sibling temp file and `os.replace` it into place. Write a small
manifest last: the hashes of the three files and `state: complete`. Write `progress.json` the same
way, and set `finished` only after the manifest.

**Done when** a fault-injection test makes the second write fail and asserts that the previous
complete set is intact and that no new manifest exists.

**The input is not a snapshot either** (audit §9, not carried over on 2026-11-30). Every adapter opens
the PDF by its path (`engines/rapidocr_en.py`, `engines/rapidocr_multi.py`, `engines/tesseract.py`, and
`build.py` for the text layer), and `source_sha256` is computed when the header is assembled, after all
the OCR. If the file is replaced during a run, for example by a sync client, the voters read different
versions and the header hashes yet another. Fix: hash first and open every engine on the same bytes
(`pymupdf.open(stream=...)`), or hash again at the end and refuse on a mismatch.

## P16 — Small, measured defects
- **`doctor` leaves its temp directory behind** on every run. `tempfile.mkdtemp`, never removed:
  six `scanquorum-doctor-*` directories sat in `%TEMP%` on the maintainer's machine. Use
  `TemporaryDirectory`.
- **`engines/tesseract.py`:**
  - `subprocess.run` has no `timeout`, so a hung Tesseract hangs `build`;
  - the PDF is closed only on the normal path;
  - hOCR is parsed by a regex that expects single quotes and one attribute order. TSV output
    (level-5 word rows, named columns) is the sturdier input.
- **`TESSDATA_PREFIX` is forced to `<exe dir>/tessdata` when unset.** Measured with Tesseract
  5.5.3, a missing directory there is ignored with a warning, so this is harmless on 5.x; 4.x was
  not checked. Set it only when that directory exists.
- **The warning tells the reader to install Tesseract when Tesseract voted.** The clause on
  correlated voters always ends "Install a voter that draws its own boxes (Tesseract) to make this
  number meaningful". Seen in the 0.3.2 run of `samples/02-...pdf`: `engines` lists `tesseract`,
  and 3 rows were carried only by the RapidOCR pair. Say instead that Tesseract did not confirm
  those rows. The console has the same advice in `_build` (`elif independent < 3`: «Install Tesseract for a voter
  that draws its own boxes»), and it fires on EVERY full install: the RapidOCR pair counts as one opinion, so three
  engines give at most two (printed in all 6 finished pilot runs checked, Tesseract 5.5.3 voting in each).
- **Header counts mix units.** Recovered LINES are counted in `words` and in `agreed_exactly`;
  the 0.3.0 warning admits it in prose. Add `line_records` and `word_records`, together with P10's
  split.
- **CI pins `actions/checkout@v4`, an action written for Node 20.** GitHub removed Node 20 from its hosted runners on
  2026-09-23 and now runs such actions on Node 24 (changelog «Node 20 is no longer available in GitHub Actions»,
  2026-09-24); the push run of PR #10 carries the annotation «Node.js 20 is deprecated. The following actions target
  Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4». `checkout@v4`'s `action.yml` still
  declares `using: node20`; the current major is `v7` (`v7.0.1`,
  2026-07-20). Three places: both jobs of `tests.yml` and `publish.yml`; `setup-python`, `upload-artifact` and
  `download-artifact` are already on current majors. Bump to the current major and watch one green run of each workflow.

## P17 — One command that runs every suite
`pytest` collects 34 tests on 0.3.2 (20 on 0.3.1). The other suites are scripts that only `tests.yml` lists, by hand. A
suite added without editing the workflow never runs, and that has already happened once
(CHANGELOG 0.3.0). Add a `tests/run_all.py`, or make every suite collectable, and have CI,
CONTRIBUTING and the release gate (P13) call it.

After that, add a lint and type gate for new code only. The audit counted 249 ruff findings and 11
mypy errors, mostly style and missing stubs: that is not 249 defects.

## P18 — 🔴 Tesseract below 5.5.4 reads hostile pages with published advisories, and nothing sets a floor
Found 2026-11-30 during a tool-freshness check on the maintainer's machine. Tesseract 5.5.4
(2026-10-28) and 5.5.5 (2026-11-26) fix 27 GitHub security advisories that affect 5.5.3: 18 and 9,
14 of them rated high. Several are reached through the image alone:
- a heap overflow in table detection on skewed pages;
- out-of-bounds access in the line finder for very large images;
- an out-of-bounds write and an endless loop in fixed-pitch detection;
- «endless loops, aborts and crashes» from crafted images.

Most of the rest need a crafted model file or the legacy engine. `engines/tesseract.py` renders every page
of the input PDF and pipes the pixels to the binary, so a hostile PDF reaches this code the same way it
reaches MuPDF in P14.

Nothing checks the version. `doctor` wants «tesseract 4 or 5». `INSTALL.md` and `doctor` send Windows
users to the UB Mannheim wiki, whose latest installer is 5.5.3 (2026-07-24). The 5.5.4 and 5.5.5 releases
carry no Windows installer. conda-forge (win-64) and MSYS2 (`mingw-w64-tesseract-ocr` 5.5.5-1) have 5.5.5.

5.5.5 also changes layout analysis («finds more text»). The Tesseract voter's output will change, and
the README figures measured with 5.5.3 need a re-measure.

Options:
- `doctor` prints the Tesseract version and warns below 5.5.4. A hard refusal would strand Windows users
  until an official build exists.
- `INSTALL.md` names the floor and the Windows sources.
- Defence in depth that does not depend on the binary: refuse to send a rendered page above a pixel cap
  to any engine, and run each engine call under a timeout.

## P19 — 🔴 The PDF layer can be the same engine as a voter: an OCRmyPDF layer is Tesseract
Found 2026-12-01 while re-reading the audit of 0.3.1, whose §6 says the PDF layer «is not
always independent». P11 covers only the RapidOCR pair.
- **On the private MIXED corpus (2026-12-02): 0 of 156 layers name Tesseract or OCRmyPDF** in `/Producer` or
  `/Creator`, so the doubled opinion did not occur there; the 359 VOTE rows carried by `pdf_layer,tesseract` alone sit
  on layers from other tools. Metadata cannot see a Tesseract layer that another program re-saved.
- **Measured:** OCRmyPDF 17.12.1 on a synthetic page writes `/Creator` «OCRmyPDF 17.12.1 / OCRmyPDF
  fpdf2 + Tesseract OCR 5.5.3.20260724» and `/Producer` «pikepdf 10.17.0». OCRmyPDF is a common way to
  make a scan searchable.
- **The header records only the producer.** `existing_layer_producer` comes from `meta.get("producer")`,
  so for such a file it says `pikepdf 10.17.0`. The creator, which names the engine, is printed to the
  terminal only.
- **Only the RapidOCR pair is a correlated group** (`CORRELATED_GROUPS`). When the layer and the
  `tesseract` voter agree, the vote counts two independent engines, but both readings come from
  Tesseract (on the maintainer's machine, the same 5.5.3 build). A misreading they share passes as
  confirmed. How often that decides a vote is not measured.

**Fix options:**
- Record `existing_layer_creator` next to the producer.
- When the creator names an engine that also votes, treat the layer and that voter as one correlated
  group for this file, and say so in the header.
- Metadata can be missing or forged, so also measure the correlation from the data: for each pair of
  voters, how often both are wrong on the same word (the double-fault measure; Kuncheva & Whitaker,
  Machine Learning 51, 2003). A pair that shares nearly every minority reading is one opinion.

**Measure first:** on real PDFs with OCRmyPDF layers, count VOTE rows whose only supporters are
`pdf_layer` and `tesseract`. The next pilot on real PDFs can record each file's creator. The same trap applies to
a layer made by ABBYY if an ABBYY voter is ever added.

## P20 — The output does not say which engine versions produced it
Read in 0.3.2 (audit §13). The header's `generated_by` names the ScanQuorum and `build.py`
versions, and `engines` names the voters; `evidence.json` is a bare list of rows. Nothing records the
Tesseract version or its traineddata, the RapidOCR version and model files, or the PyMuPDF and Python
versions. Two runs of one PDF on two machines can differ (Tesseract 5.5.5 changes layout analysis, P18;
PyMuPDF 2.x renders with another MuPDF, P14), and the files will not say why.

**Fix:** an `engine_versions` block, short in the header and full in the manifest of P15: `tesseract
--version` and the sha256 of the traineddata used, the RapidOCR version and the sha256 of each model
file, the PyMuPDF and MuPDF versions, the Python version.

**The `measured` extra no longer describes the measurement** (raised by a panel channel, confirmed
2026-12-01). `pyproject.toml` calls the extra «the exact set the README's numbers were measured with on 2026-08-06»,
but it pins `rapidocr==3.10.0`, released 2026-10-08. Dependabot raised the pin from 3.9.2 in commit ca11d17 (PR #6,
2026-11-29): `.github/dependabot.yml` watches every pip dependency, this one included. 3.9.2 (2026-07-21) is probably
the version the August run used, but no record says so, which is this entry's point. Both versions load PP-OCRv6
small by default (the default since 3.9.0); whether the model files changed between them is not recorded either.
- Restore the pin to the version the run used if a log or `TESTED.md` names it; otherwise reword the extra as «the
  current set», not «the measured set».
- Keep Dependabot off these pins. An `ignore` rule matches a package name, so it would also freeze the base range
  `rapidocr>=3.9,<4`; a constraints file that Dependabot does not scan avoids that (check its pip file list first).
- With `engine_versions` in place, `doctor` can compare the installed engines with the `measured` set and say which
  README figures may not reproduce.
- `doctor` itself prints `python package: rapidocr  unknown` where `importlib.metadata` gives `3.9.2`
  (2026-12-01, the pinned venv): the version is read from an attribute the package does not have.

---

# From the literature and tools audit (read 2026-12-01)

Raised by the 12-channel panel of 2026-12-01 and confirmed against the code and the tests the same day. Sources and
evidence: `research/LITERATURE.md` §8 (not committed yet).

## P21 — 🔴 Words chosen by a dictionary or a pattern are not in the unconfirmed index
**Target: 0.4.0, with P10.** README point 3 counts «chosen by dictionary or pattern, **no second engine agreed**:
111, 0.37 %» as a bucket of its own. In `build.py` such a row (rule `LEX` or `PATTERN`, class `RULED` in
`classify()`) goes into the body and is NOT added to the unconfirmed index: only rows with
`classify(rule) == UNCONFIRMED` are, although the comment just above says «EVERY word not carried by a quorum belongs
in the unconfirmed index».
On the private MIXED corpus (2026-12-02) no row is `LEX` or `PATTERN` in 156 documents (`chosen_by_rule_no_second_engine`
= 0 in every header), so the gap did not bite there; it bites where a dictionary or a pattern breaks a tie.

The header gives their count, then tells the reading model: «before quoting any passage, check it against that
index». A quotation containing one of these 111 words passes that check, although no second engine read the word: a
dictionary broke the tie. The reader learns how many such words exist, not where they are.

**Fix:** list `RULED` rows in the side file with page, box and rule (in the same index or in a second list beside
it), and say so in the header sentence. Keep the dictionary's choice as a note on a listed word, never as a
confirmation. The same question applies to the 3,211 `SUBSTANCE` words (same digits, different punctuation); decide
it with P10, which marks those rows as normalized.

**Done when:** a test with one `LEX` row and one `PATTERN` row asserts both are in the side file with page and box,
and the README totals still add up to 29,853.

## P22 — README figures that do not reconcile, and one that hides punctuation
Read 2026-12-01 after panel channels flagged them; confirmed by running `tests/test_goldset.py`.
- `rapidocr_en` «60.4 % [46.9, 72.4]» is 32 of 53. The test scores that voter on 53 crops; the text above the table
  says 56 were scored, and the table does not give n per voter.
- The per-voter table («agrees with the page») publishes the test's `core` column, which strips punctuation and
  quotes (`STRIP` in `tests/test_goldset.py`). The `strict` column is lower: the ensemble 91.1 % against 94.6 %,
  `rapidocr_multi` 76.8 against 78.6, `rapidocr_en` 56.6 against 60.4. For a tool sold for verbatim quotation, show
  `strict`, or both with the difference named.
- «Manski band [97.7, 99.3] once the 1.9 % of tokens in never-sampled strata are allowed to be anything»: the band is
  1.6 points wide, while 0.993 × (1 − 0.019) = 97.41. Either the 1.9 % is a share of all tokens and the band uses
  accepted tokens, or one number is wrong. `tests/test_riskcov.py` does not print the band, so the cause is not
  established.
- Three word totals stand side by side without a reconciliation: 29,853 (point 3, asserted by `build.py`), 29,845
  (ScanQuorum in the comparison table) and 29,829 (the existing text layer).
- README line 14 says «No language model is allowed anywhere near the transcription», and the header says «No
  language model wrote or corrected any character in this file». Both hold today: `verify-ai` writes its verdicts to
  a separate `ai_verdicts.json` and leaves the body alone. If P8 or P12 ever let a verdict change an emitted word, both
  sentences become false and must change in the same release. SECURITY.md already treats the command as publication
  («If your documents are confidential»).

**Fix:** extend P10's script that regenerates the README table to all of these numbers: n per voter, `strict` next
to `core`, the Manski band printed by `test_riskcov.py`, and one sentence reconciling the three totals.
**Done when:** every number in the README's measured sections is printed by a script under `tests/`.

---

# From the MIXED pilot on a private corpus (2026-12-01)

The 0.3.0 MIXED repair and the 0.3.1 rotation fix were each measured on one document. The pilot runs 0.3.2 (frozen copy
of tag v0.3.2, the `measured` pins of 2026-08 with rapidocr 3.9.2) over 156 private mixed documents, 1,213 pages, and
checks every output against its own PDF layer with a script whose rules each fire on a planted fault. The corpus and
the outputs stay private; the counts below are the part that can be published.

## P23 — 🔴 A word the PDF layer split into pieces is emitted once per piece
**Found:** the MIXED pilot's calibration, a one-page scanned notice whose text layer was written by the scanner's own OCR
(`IJ Scan Utility`). The layer held one capitalised word as four pieces: three single letters and one Cyrillic
look-alike. Each of the four layer rows carried the same RapidOCR candidate, the whole word; the RapidOCR pair
outvoted each piece (`VOTE2/3`, `who` = `rapidocr_en,rapidocr_multi`; Tesseract had no box there), and each row emitted
the whole word. The body reads that word four times in a row; the page shows it once (compared on a crop).
T4 (TESTED.md) fixed the opposite case, one word inside several overlapping OCR lines; this is several layer words
inside one OCR token, and `layout.assign` does not see it because each layer word still belongs to one line.
**Why it matters:** the duplicate is in the body, not in an index, and is not flagged: all four rows are `VOTE2/3`,
which `classify` does not call unconfirmed. Letter-spaced headings and stamps (`E X H I B I T`) put one glyph per layer
word by design, so the same shape is expected on born-digital stamps, not only on scanner layers.
**Measure first:** the pilot's `analyze_mixed.py` counts runs of consecutive layer rows with one `chosen` where some
piece differs from it, with negative controls (a planted split fires; a true repeated word does not). First 6 files
of the run: 6 runs, 12 extra copies, in 3 files. Two scanner-OCR layers (`IJ Scan Utility`, `HP Scan Extended
Application`) and one printed web page whose layer had OCR-like errors. Compared on crops: a handwritten date written
once on the page came out three times in the body (three garbage layer pieces), an amount twice, a footer URL five
times. Five of the six runs were `VOTE` or `SEP=`, which the unconfirmed index does not list; one was
`MEDOID_FLAG`.
**Full corpus (run finished 2026-12-02; 156 documents, 1,213 pages):** 209 runs, 369 extra copies, in 47 documents;
one word up to ×9. 326 of the 369 copies (88 %) sit in rows that `classify` calls agreed or substance, so the
unconfirmed index misses them. Not only scanner layers: by the PDF's producer, Adobe Acrobat 25 (its OCR is Paper
Capture) 127 copies, Acrobat Pro 23 107, Microsoft Print To PDF 54, no producer 54, iLovePDF 16, HP Scan 4. Crops of
3 random runs: 3 of 3 real repeats (the word once on the page; ×5, ×2, ×2 in the body). A variant: layer pieces that
are only punctuation (`..`, `.`) after a URL each received the whole URL, so the URL came out three times.
`TEXT_INHIBIT_SPACES` is not the fix: on 12 random runs it lowered the piece count in 5 and seldom to one word; the
pieces are separate lines and spans of the layer (1–4 lines, 1–9 spans per run), not spaces MuPDF inserted.
**Fix (not decided):** when consecutive layer words in one line box receive the same multi-character OCR candidate,
emit it once and keep the pieces in the evidence; or keep the layer pieces when the candidate spans more than one of
them. Either way, a property test over the built body of the replay fixture: no run of identical tokens that the
layer itself does not contain.
**Done when:** the property test is in `tests/`, and the pilot detector reports 0 on the corpus.

## P24 — OCR throughput: one page costs ~4 minutes, and 58 % of it is one recogniser
**Found:** 2026-12-02, after an outside audit of the pilot's speed (`codex/ocr-optimization/`, not committed).
The pilot (3 processes × 8 onnxruntime threads) needs ~15 h for 1,213 pages: median 135 s per page per process, and the
374-page document runs on one process. Stage split with RapidOCR's own `elapse_list`, two PUBLIC sample pages
(`samples/01`, `samples/04`, 37–40 lines), 4 threads, measured while the pilot used the rest of the CPU (ratios matter,
seconds are inflated): `rapidocr_multi` det 42–48 s, cls 0.1 s, rec (v6 medium) 146–147 s; `rapidocr_en` det 47–57 s,
rec (v5 mobile EN) 3.6 s; Tesseract 3.7 s + 0.3 s PNG; one render 0.18–0.25 s. Per page ~253 s: the v6 medium
recogniser ~58 %, the detector ~18 % in each RapidOCR engine (the second run is a pure duplicate, ~20 %), the rest < 4 %.
For scale only (not shipped, accuracy unmeasured): det v6 small + rec v6 small = 8.5 s on the same page.
**What this changes in the audit's order:** rendering once saves ≤ 0.2 % (worth it for code shape, not for speed); one
shared detector saves ~20 % with no change to the correlation model (both RapidOCR voters already form one group,
`CORRELATED_GROUPS`); the recogniser is the lever. RapidOCR also shrinks every page to a 2000 px long side before
detection (`Global.max_side_len`), so its models see ~182 DPI, not 300.
**GPU trap, before any CUDA run:** RapidOCR's `config.yaml` sets `cudnn_conv_algo_search: EXHAUSTIVE`; docling issue
#4167 measured RapidOCR 3.9.2 + onnxruntime-gpu 1.29 on an L4 4.4× SLOWER than CPU with it and 1.6× faster with
`DEFAULT`. onnxruntime-gpu 1.32.0 ships cp314 Windows wheels; onnxruntime-openvino 1.24.1 does not, `openvino` 2026.5.0
does (RapidOCR's own OpenVINO engine). Untested CPU lever: `enable_cpu_mem_arena: false` in RapidOCR's ORT settings.
**Also:** the progress record's `minutes_left` divides each stage's pages by the time since the BUILD started (`progress()`
in `build.py`), so the second and third engine's estimates are wrong; and no output keeps the raw engine readings, so a
voting or emission fix (P10, P21, P23) cannot be replayed without re-running OCR.
**Plan (decided 2026-12-02, from the 13-voice panel and the checks of its claims, kept in a private
reading log).** Ceilings from the measured split: a lever on the
medium recogniser alone ≤ 2.38×; shared detector plus a free recogniser ≤ 4.55×. Each step prints `VERDICT: OK|FAIL`.
1. **Capture and replay (code only; safe while a corpus run is going).** ✅ **Built and pushed 2026-12-02: draft
   PR #10, branch `p24-capture-replay`, commit `84a7962`; CI green on both runs (push and pull_request), all nine
   replay legs (Ubuntu, Windows, macOS × 3.10, 3.12, 3.14) and `doctor`:** `scanquorum/raw.py` (schema
   `scanquorum.raw-observations` v1, `load()` refuses a cut, altered or other-schema recording), `build --dump-raw`,
   `scanquorum replay <raw> <pdf>`, per-stage ETA in `progress()`, the three files staged then replaced with the old
   `.md` retracted first and the `.md` last, adapter page timing and `describe()`. `tests/test_replay.py` 7/7 (9/9
   required branches); byte A/B against v0.3.2 identical in 4 cases; every suite green with the OCR engines blocked;
   a case-name scan of the diff, the tree, the built wheel and the commit and PR texts is clean. ✅ **Real engines,
   2026-12-02, idle machine** (rapidocr 3.9.2, onnxruntime 1.28.0 at its default threads, PyMuPDF 1.28.2, Tesseract
   5.5.3; `samples/02`, 2 pages): `build --dump-raw` exit 0 in 90 s, `replay` exit 0 in 0.2 s; the three files
   byte-identical between the build, `replay`, and `replay` with `rapidocr`, `onnxruntime` and the adapters blocked; a
   separate plain build (no `--dump-raw`) and v0.3.2's run of 2026-11-30 wrote the same three files; `describe()` of
   all three engines has no error field (six ONNX files by sha256; ORT session threads `0` = onnxruntime's default,
   spinning not set); `replay` refuses an altered reading, the file cut in half and another sample PDF (exit 2, nothing
   written). PR #10 left draft the same day. **Not claimed: surviving a power cut.** The guarantee is against a killed process; a durable
   rename would need an fsync of the directory on Linux and `F_FULLFSYNC` on macOS, whose `fsync` stops at the
   drive's cache. Add it only if a runner needs it. Original text: `build --dump-raw <dir>`: per document, after
   `run_engines()` and before layout, one atomic JSON (tmp + `os.replace`): schema version, source sha256, page sizes, DPI,
   renderer version, every requested engine's state (loaded / missing + reason), adapter and package versions, provider
   and options (threads, spinning, arena, `text_score`, `box_thresh`, `thresh`, `unclip_ratio`, `cls_thresh`,
   `rec_batch_num`, `max_side_len`, `use_vertical_padding`), model-file sha256, and per page per engine
   `{granularity, boxes: [{t, b, s}], timing: {render, det, cls, rec}}`. `scanquorum replay <dump>` rebuilds the three
   files and the exit code with every OCR module blocked. Same step: per-stage ETA (`progress()`), atomic writes of
   `.md` / `.evidence.json` / `.unconfirmed.json` (on Windows `os.replace` fails onto a file another process holds open).
   A normal build's bytes do not change (no evidence version). OK iff replay reproduces the three files byte-for-byte and
   the exit code on stand-in-engine fixtures that reach VOTE, SEP, ONLY_ONE, NO_OCR, OCR_BLIND, a missing engine and an
   adapter exception, and an interrupted dump never reads as complete; one real public page once the machine is idle.
2. **Measure on an idle machine.** First idle point (2026-12-02, step 1's real-engine check, `samples/02`, 2 pages,
   onnxruntime's default threads, spinning on): seconds per page `rapidocr_multi` det 6.6–7.2, cls 0.1–0.2, rec (v6
   medium) 21.4–26.7; `rapidocr_en` det 6.7–7.4, rec (v5 mobile EN) 2.5–2.9; Tesseract 1.7–1.8; ~44 s per page in all,
   the medium recogniser ~54 %. Its gap to the EN recogniser is 8–9× here, not the 39× measured at 4 threads beside the
   pilot (other public pages of similar size; threads and load changed together, so which one did it is not separated).
   Two real builds that day and v0.3.2's run of 2026-11-30 wrote byte-identical files. RapidOCR builds three ORT
   sessions per engine (det, cls, rec), so one process holds six, each with its own intra-op pool by default; the
   build's process tree peaked at 210 threads. onnxruntime's threading doc also offers one global intra-op pool shared
   by sessions (whether Python exposes it was not checked). (a) Stage split again at the production thread count; log the recogniser's real batch
   shapes `N×3×48×W`; medium vs small at widths 320/640/1280/2048, batch 1 vs 6, CPU arena on/off, ORT per-op profile;
   the same crops through OpenVINO. Not autoregressive: the shipped medium file has one output and no Loop/If/Scan.
   (b) Determinism: the current detector twice on one page; both adapters' det + cls output on the canary; explain the
   README's 2,921 of 3,006 (per-head `text_score` and empty-text filters are the expected cause). (c) CPU layout, 5 cells
   on a 12–16-page stratified canary (dense pages of the long document, Russian, blank, rotated, wide tables): 3×8 spin on
   as control (first, middle, last), 3×8 spin off, 2×12, 1×ORT default (one thread per physical core, affinitized), the
   best cell at Normal priority with the per-process HighQoS opt-out; AC, Best performance, randomized order, whole-pool
   pages per hour, hashes identical. OK iff the chosen cell beats control by ≥ 15 % with control drift ≤ 5 % and the 39×
   recogniser gap has a measured cause.
   **Measured 2026-12-03** (idle machine, AC, Windows "Best performance", i9-13980HX 8 P + 16 E, rapidocr 3.9.2,
   onnxruntime 1.28.0; a 12-page canary of public and synthetic pages: four dense pages of `samples/05`, the densest
   page of `samples/01`–`04`, Russian, blank, a sideways scan, a wide table). A default onnxruntime session here has a
   24-thread pool (the physical cores, P and E alike), so one process holds six such pools. (b) ✅ The detector is
   deterministic: the same input twice, and at 1, 8 and 24 threads, gives bitwise-equal probability maps; both RapidOCR
   heads get the same det input and output, cls output and recogniser batches. The README's 2,921 of 3,006 is the
   per-head `text_score` filter: on the canary 1,218 of 1,237 boxes are identical and every other box was dropped by one
   head for a score < 0.5 (empty-text drops 0). (a) Real batches: N = 6 in 96 %, W median 682, p90 1,251, max 1,853.
   Idle, on the same batches, the medium/EN ratio follows the thread count: 69× at 1 thread, 46× at 4, 31× at 8, 12× at
   24; beside a pilot-like load at 4 threads 51×. The medium recogniser is 98 % Conv, and three 1×1 convolutions take
   60 % of it at ~100× the time a GEMM of their size needs: **the v6 medium models carry subnormal weights** (detector
   14.5 %, one tensor 88.7 %; recogniser 1.03 %), and onnxruntime keeps IEEE denormals by default. With the session
   option `session.set_denormal_as_zero = 1` the whole canary's OCR took 190.5 s instead of 747.8 s (3.93×), and the
   three output files and all 8,835 raw boxes stayed identical. Cost is linear in width (W 320 → 2048: 6.5×); batch 1
   vs 6 changes 6–15 % per line; the CPU arena (off by default in RapidOCR) < 5 %; v6 small vs medium at the same shape
   57× (accuracy not measured). Not measured: OpenVINO on the same crops. (c) 8 cells, every process building the whole
   canary, all with denormals flushed except P: the pilot's 3 × 8 layout without the flush 54.8 pages/h, with it
   325–356 (6.2×); 3 × 8 with spinning off +6.9 %, the same at Normal priority +8.5 %, 2 × 12
   −12.6 %, 1 × 24 −40.6 %; every process wrote the same bytes. The per-process HighQoS opt-out did NOT take effect
   (the call got a truncated process handle and failed), so QoS is not measured. **VERDICT: NOT OK** — no layout beats control by ≥ 15 %
   and the control drifted 9 % (355.7 → 341.5 → 325.1, heat over 1.5 h of load): keep 3 × 8. The 39× has a measured
   cause: the thread count times the denormal penalty (at the production layout the ratio is 27.6× without the flush,
   2.2–2.8× with it).
2b. **Flush denormals (new, before step 3; target: byte-identical).** Turn `session.set_denormal_as_zero` on for every
   onnxruntime session of both RapidOCR adapters (RapidOCR 3.9.2 has no key for it), record it in `describe()` and the
   raw dump, and prove the three files identical on the samples and the canary; measure the CI's ARM and Linux legs
   before claiming any speed there. A changed byte makes it an evidence-version question for the gold set, not a speed
   fix. Alone it gave ~4× (6× whole-pool at 3 × 8), more than steps 3 and 4 were expected to give together; re-measure
   step 4's OpenVINO gain against it (whether OpenVINO flushes denormals by default was not checked).
   **Done 2026-12-03: PR #12, branch `p24-denormal-flush`, stacked on #10, not merged.**
   - *How.* Both adapters build their engine through `scanquorum/engines/_denormals.py`. It wraps RapidOCR's
     `OrtInferSession._init_sess_opts` (the same code in 3.9.2 and 3.10.0) only while the engine is constructed.
     RapidOCR 3.10 builds its three sessions lazily, on the first page, so the first commit set no flag there; the
     doctor job caught it. The second commit (fb56bed) calls 3.10's `_load_*_model` loaders inside the window.
   - *Gate version.* The byte gate below ran on 3.9.2, where the fix changes nothing. On 3.10.0 the flag is checked
     (doctor job); the bytes are not gated.
   - *Checks.* `describe()` reads the flag back from every session and records whether the calling thread flushes.
     `tests/test_denormals.py` pins both: on stand-ins on every OS, and on the real engines in the doctor job.
   - *Byte gate*, parent commit vs branch, on the 5 samples and the canary (65 pages): the three files, the exit codes
     and all 54,584 raw boxes are identical. Replays are identical both ways: new code on old recordings, old code on
     new ones.
   - *Speed.* OCR 4083.8 → 955.9 s (4.27×). samples/05 alone: 3007.8 → 659.0 s; its medium recogniser 2131.3 → 288.3 s.
   - *Found on the way.*
     - onnxruntime gives the CALLING thread flush-to-zero only from the first session of a process (`std::call_once`)
       and keeps it for the whole process. Measured on 1.28.0: off-then-on leaves it IEEE, on-then-off keeps it, and a
       new Python thread starts IEEE.
     - The flag is ignored on ARM.
     - Upstream, RapidAI/RapidOCR#743 (open since 2026-09-30) reports the same weights. It proposes zeroing them in the
       published models, which is onnxruntime's own recommendation. If a release does that, the model sha256 changes and
       this gate must be run again.
   - *Release note.* The release that ships it should say "OCR ~4× faster on x86, output unchanged".
   - *Not measured:* the speed on Linux and on ARM; zeroed weights as an alternative that needs no thread state.
3. **Shared detector + classifier (target: byte-identical).** Flag, default off. Preprocess → det → cls once; each
   recogniser gets its own copy of the det result and crops (`build_final_output` reassigns `det_res.boxes`); each head
   keeps its own empty-text and `text_score` filters; no batching across heads; a failed shared detector makes BOTH
   RapidOCR voters missing. Render once rides along (code shape, ≤ 0.2 %). OK iff raw `{t, b, s}` per voter, the three
   files, the header's correlated-only count and the exit codes are identical on the canary and the gold set; else it is
   a versioned evidence change, never silent.
4. **Recogniser backend: OpenVINO before any GPU.** RapidOCR's own `Rec.engine_type: openvino` with `openvino` 2026.5.0
   (cp314 wheel; `onnxruntime-openvino` has none), f32, separate venv on E:; then the detector. Vendor table (Xeon 8350C,
   PaddleOCR PP-OCRv6 doc): medium 3.31 s on ORT vs 1.40 s on OpenVINO; small 0.61 vs 0.59. The output names the backend
   (P20); any changed word = new evidence version, accepted only if the gold set's ENSEMBLE accuracy is not worse.
   OK iff the recogniser stage gains ≥ 1.5× whole-pool and the gate passes.
5. **GPU only if step 4 misses** (RapidOCR's docs advise against onnxruntime-gpu). `onnxruntime-gpu` 1.32.0 = CUDA 13.0;
   driver 621.24 reports CUDA 13.5; one GPU worker, recogniser first; `cudnn_conv_algo_search: DEFAULT` (RapidOCR binds one
   config per engine type, so it applies to every ORT stage), `use_tf32: 0`, `cudnn_conv_use_max_workspace: 0`,
   `kSameAsRequested` + `gpu_mem_limit` under the free VRAM (3,394 MiB free at 04:4x UTC); assert the provider; watch WDDM
   shared-memory spill; judge whole-pool pages per hour (CPU and GPU share one power budget).
6. **The next full corpus run:** dumps on; longest document first; a document whose exit code is not 0 is not "done"
   (any adapter exception becomes a missing engine, `run_engines()`); then decide page-level checkpoints for big files.
**Versioned options, decided by gold-set ensemble accuracy, never by speed alone:** v6 small recogniser (page A: rec
147.2 s → 3.8 s), recogniser width cap or buckets, detector `limit_type: max` (fixed in rapidocr 3.10.0, issue #740;
moving the pin is itself an evidence change: 3.10.0 also moved model routing to YAML).
**Separate items, not this plan:** independent voters (OnnxTR FAST/LinkNet + CRNN; Windows.Media.Ocr through `winrt-*`,
cp314 wheels exist) and a page-gated Cyrillic voter (`tesseract -l rus` as its own voter, never `eng+rus`), each judged by
risk-coverage and a paired test; ABBYY as an oracle only on public or synthetic pages. Strict mode counting the correlated
pair as a quorum when Tesseract is missing (`_too_few()`) belongs to P11.
**Done when:** steps 1–3 print OK, step 4 (or 5) printed a VERDICT, and a full corpus run carries dumps.
