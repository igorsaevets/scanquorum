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

**Later, with P8:**
- a generator for the pending file;
- the box actually drawn, on an image with page context;
- positive and negative controls;
- an attempt log: model, provider, request id, usage.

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
  those rows.
- **Header counts mix units.** Recovered LINES are counted in `words` and in `agreed_exactly`;
  the 0.3.0 warning admits it in prose. Add `line_records` and `word_records`, together with P10's
  split.

## P17 — One command that runs every suite
`pytest` collects 20 tests. The other suites are scripts that only `tests.yml` lists, by hand. A
suite added without editing the workflow never runs, and that has already happened once
(CHANGELOG 0.3.0). Add a `tests/run_all.py`, or make every suite collectable, and have CI,
CONTRIBUTING and the release gate (P13) call it.

After that, add a lint and type gate for new code only. The audit counted 249 ruff findings and 11
mypy errors, mostly style and missing stubs: that is not 249 defects.
