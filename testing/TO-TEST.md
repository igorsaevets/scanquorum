# Hypotheses not yet measured

Nothing here is a claim. Each entry states what would have to be measured to move it to
[TESTED.md](TESTED.md), and what result would kill it.

Ordered by how much the answer would change the tool.

---

## G1 — 🔴 There is no pixel-level reference standard except on one document
**The largest known gap.** The 98.65 % / 99.15 % figures are measured on the 41-page
EOIR index alone. Every other document type — full-width decision pages, two-column
reports, Supreme Court volumes with a different scanner — is unmeasured.

**To measure:** build a stratified crop set on a full-width decision page, sampled by
which rule fired, and score against 900 dpi renders.
**Would kill the claim if:** accuracy on running text is materially below the index. The
index has short, numeric, well-separated tokens; running prose is a different problem and
may well be easier or harder. Nobody knows which.

## G2 — 🔴 The reference standard cannot see truncation, by construction
Both the tool and its measurement inherit the same box. Of 24 disagreements checked by
eye, all 7 errors were truncations.

**To measure:** a reference standard built from *page*-level human transcription rather
than crop-level, on a small number of pages, so that text lost to a bad box is visible as
a miss.
**Expected cost:** high — this is the only defect class that requires reading whole pages.
**Would change the headline if:** page-level accuracy is materially below crop-level, which
it almost certainly is. The current figure should be read as an upper bound.

## G3 — End-to-end test on real quotation requests
Fifty realistic "find and quote this passage" tasks driven through the whole pipeline
including the *locating* step, not just the decision step.

**Why it matters:** the token-duplication defect (T4) would have been caught by
construction on the first such test, and instead survived two rounds of code review. Every
test we have exercises a component; none exercises the task.

## G4 — Break a 2:2 split with the CTC lattice instead of calling it a dispute
Tesseract's `lstm_choice_mode=2` emits per-character alternatives with confidences —
**61 % of character positions have a second candidate.** A 2:2 split could be resolved by
asking whether either reading appears in the lattice at all.

**To measure:** how many of the current disputes the lattice resolves, and how often it
resolves them *wrongly* — the second number is the one that decides it.
**Would kill it if:** it resolves disputes wrongly more than about 1 in 20, since a
dispute shown to a human costs three seconds and a wrong citation costs far more.

## G5 — Does the `.md` provenance header actually change model behaviour?
The header tells the reading model which words are unconfirmed. That is an *assumption*
about how models respond to it, and it is the cheapest claim in the README to test.

**To measure:** same document, same questions, with and without the header; count how
often the model quotes an unconfirmed token without flagging it.
**Would kill the feature if:** no measurable difference. Then it is decoration.

## G6 — Is the whitespace-gutter column detector safe outside this corpus?
Two-column detection is a heuristic. It is right on the index. Reading order is not checked
by anything.

**To measure:** run it over documents with pull quotes, footnotes, marginal notes and
tables, and count reading-order inversions.

## G7 — How much does a fifth engine add, and at what point does adding engines stop paying?
T2 showed independence beats strength. That implies a diminishing return but does not
locate it.

**To measure:** add one engine from a genuinely different family and re-run the gold set.
**Prediction to be falsified:** an engine sharing a detector with an existing one adds
approximately nothing.

## G8 — Does this generalise past English legal print from 1950–2010?
Everything measured here is one language, one register, one era, one scanner generation.
Modern colour scans, non-Latin scripts and born-digital-then-rescanned documents are
entirely untested.

## G9 — Cost and speed have never been measured properly
No figure exists for pages per minute, memory, or how it degrades on a laptop without a
GPU. Anyone deciding whether to run this on 10,000 documents currently has nothing to go
on.

---

Added after round 4's nine-channel review (2026-08-09), in the order reviewers weighted them:

## G10 — Fresh gold crops on a second document, drawn after the code froze
The sharpest round-4 finding: the same 56 crops found the tie-break bugs, tuned the
cascade, and now score the curve — a development set scoring itself. Every round-4 number
carries adaptive-reuse optimism nobody can price from inside. Fifty fresh crops on one new
document would do more for credibility than any estimator refinement. Subsumes G1's
motivation and inherits its method.

## G11 — AURC as the one-number ensemble-vs-baseline summary
Fourteen dependent per-point comparisons invite misquotation; the selective-prediction
literature's area-under-the-risk-coverage-curve is one number with one CI. Needs an
interpolation convention between discrete policies — state it before computing.

## G12 — A reject-cost model, so the curve becomes a decision
Chow's threshold needs the relative cost of a rejection and an error. Even a toy model
(review at 3 seconds per token vs a wrong citation at some named cost) turns the
coverage/accuracy trade into a recommendation instead of a table.

## G13 — Page-cluster bootstrap and CER-weighted risk
Two variance refinements reviewers asked for: crops share pages (56 crops on 30 pages,
max 4 per page), so within-page correlation understates CIs; and binary token equality
scores `12-869` vs `12—869` the same as total garbage — a character-error-weighted curve
would separate formatting loss from semantic loss.

## G14 — A single engine with calibrated word-level confidence at high coverage
The one comparison round 4 could not run: nothing in this stack offers per-word
calibrated confidence above ~83 % coverage. Kraken, PaddleOCR's det+rec pipelines, or a
recalibrated Tesseract might. If such an engine dominates the ensemble's curve, the
premise falls; the paper says so.

---

Added after the outside audit of 0.3.1 (read 2026-11-30). The decided items are in
[PLANNED.md](PLANNED.md), P9–P17.

## G15 — Lines that only a non-frame engine sees are dropped on pure-scan pages
`_emit_pure_scan_page` makes one record per box of the frame engine (`FRAME_PREFERENCE`); the
other engines' boxes are only gathered as candidates for those boxes. On a page with no PDF layer,
a line the frame engine missed and Tesseract read produces no record, so it is absent from the
body and from the index, silently. On a page that HAS a layer, the same miss is visible: those
words land in `ONLY_ONE|OCR_BLIND`.

**Measure:** on pure-scan pages, count the Tesseract boxes that overlap no frame box, and read
them. **Kills it:** fewer than one such box per 100 pages.

## G16 — Coordinates under a cropbox with a non-zero origin
0.3.1 fixed rotation and tested it on synthetic pages at 0/90/180/270°. A `/CropBox` offset from
the `/MediaBox`, alone or combined with rotation, is untested, and so is the `verify_ai._png` crop
on such pages.

**Measure:** synthetic pages with cropbox offsets × the four rotations. Round-trip every evidence
bbox through a render and check that there is ink inside it.

## G17 — Hidden text in the PDF layer reaches the body
Words that no OCR engine sees (`ONLY_ONE|OCR_BLIND`) are listed as unconfirmed, but they are still
printed inline in the body, which is what an AI reads. Invisible text (render mode 3) placed over
blank paper is a known carrier of prompt injection for RAG. Invisible text over a scan is also the
normal shape of an OCR layer, so invisibility alone proves nothing.

**Measure** on real corpora:
- how many OCR_BLIND words exist;
- how many of them are invisible (`page.get_texttrace()` span type and opacity) and sit over
  pixels with no ink.

Then decide whether to keep them, mark them, or move them out of the body. This interacts with
P10: raw emission must escape `<!--`.

The same question now applies to the header. Since 0.3.2, `existing_layer_producer` cannot
change the header's structure, and its invisible characters are escaped. It can still carry
plain-language instructions aimed at the model that reads the header, and the file name can too.
Measure whether a reading model obeys such a producer string, before deciding to truncate or
drop the field.

## G18 — Memory and time on a large PDF
Each adapter opens and renders the whole PDF. Every result and every evidence row stay in memory,
and `evidence.json` is written at once. No peak-memory measurement is on record.

**Measure:** peak RSS and time on 300 pages and on 1,000 pages, before choosing a page-streaming
design (render once, adapters as subprocesses with a timeout, evidence appended as it is made).

## G19 — Evaluation design: what the audit adds to G1 / G10 / G11 / G13
The audit agrees with those four and adds three things:
- split by whole documents (development / calibration / sealed test);
- exact binomial bounds at small N: gold 7/7 gives an exact one-sided 95 % lower bound of 0.65,
  not 1.0;
- AUGRC (NeurIPS 2024, "Overcoming Common Flaws in the Evaluation of Selective Classification
  Systems") next to AURC (G11).

Nothing new to build until G1's second document exists.

## G20 — A lone surrogate in the stem or in extracted text may crash the write
Since 0.3.2 the header writes U+FFFD for a lone surrogate. Three other outputs still carry text
as it came in:
- the body's first line embeds the file stem raw;
- `evidence.json` and `unconfirmed.json` are written with `ensure_ascii=False`.

`write_text(encoding="utf-8")` raises on a lone surrogate. That would mean exit 3, after all of
the OCR has run.

Measured on Windows, 2026-11-30: a file name with U+D800 never gets that far. PyMuPDF cannot
open it, and `build` refuses with `ScanQuorumUnreadableInput` (exit 2) before any OCR.

**Measure:**
- on Linux, a file name with an undecodable byte (`surrogateescape`);
- a PDF whose ToUnicode CMap maps a glyph to `<D800>`. That one is controlled by whoever made
  the PDF.

**Kills it:** both write cleanly, or both are refused before OCR.
