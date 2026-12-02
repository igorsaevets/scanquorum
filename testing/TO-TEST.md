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
[PLANNED.md](PLANNED.md), P9–P17. A re-read on 2026-12-01 added P19–P20 and additions to
P10–P17.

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

Outside evidence (read 2026-12-01): CrackedPDFs, arXiv 2607.19396, 29,322 generated PDFs.
Document LLM systems often flatten a PDF before a guardrail inspects it, and that step discards the
evidence that an instruction was never visible; PromptGuard had low recall on extracted text alone.
ScanQuorum's `OCR_BLIND` bucket is that evidence, so whatever is decided here should keep it next to
the text rather than drop it.

## G18 — Memory and time on a large PDF
Each adapter opens and renders the whole PDF. Every result and every evidence row stay in memory,
and `evidence.json` is written at once. No peak-memory measurement is on record.

**Measure:** peak RSS and time on 300 pages and on 1,000 pages, before choosing a page-streaming
design (render once, adapters as subprocesses with a timeout, evidence appended as it is made).

**MIXED pilot (2026-12-01, i9-13980HX, 24 cores):** onnxruntime runs at its defaults here (one intra-op thread per
physical core, spin-waiting); RapidOCR's config leaves both at -1. Six `build` processes in parallel were slower
together than one alone: a 374-page file did 2 pages of one engine in 4.5 minutes. One process, one dense page: 60 s
at the defaults, 120 s at 8 threads, 293 s at 4 threads without spin-wait. The outputs were byte-identical at 4, 8 and
default threads on two pages that exercise layer votes, recovered lines, OCR_BLIND, DISPUTED and MEDOID_FLAG rows.
Either document «one process per machine», or give `build` a `--threads` option; a 1,213-page run at three processes
of 8 threads is ~2 pages a minute.

## G19 — Evaluation design: what the audit adds to G1 / G10 / G11 / G13
The audit agrees with those four and adds three things:
- split by whole documents (development / calibration / sealed test);
- exact binomial bounds at small N: gold 7/7 gives an exact one-sided 95 % lower bound of 0.65,
  not 1.0;
- AUGRC (NeurIPS 2024, "Overcoming Common Flaws in the Evaluation of Selective Classification
  Systems") next to AURC (G11).

The literature audit (2026-12-01; `research/LITERATURE.md` §8, items cited as L-#) adds:
- two transcribers and an UNREADABLE state in the gold set: in one study, 33.0 % of the residual «errors» were label
  errors (L-53); a court transcription manual says «do not guess» and has an «Indiscernible» mark (L-63);
- that manual's error classes (format, verbatim minor and major, punctuation), and separate columns for digits,
  citations and names: VLM errors concentrate on names and dates (L-13), and docTR's CER on person names is 24.08 %
  against 10.82 % overall (arXiv 2610.33004);
- exact McNemar limits: with fewer than 6 discordant pairs even a one-sided split cannot reach p < 0.05
  (2 · 0.5⁵ = 0.0625; our 4 : 0 gave 0.125). A 1-point difference at 2 % discordance needs about 1,570 paired words for
  80 % power (7.84 · 0.02 / 0.01²);
- the effective number of voters, n_eff = K / (1 + (K − 1) ρ̄), with ρ measured on our own gold fixture: nine LLM
  judges came to about two votes (L-55);
- risk control per document type: marginal conformal control broke its budget in up to 47 % of shifted trials
  (L-61);
- sample sizes near 99 % accuracy: a ±1-point 95 % interval needs about 380 words, ±0.5 point about 1,520; zero errors
  in 299 words gives a one-sided 95 % lower bound of 99 %;
- an outside degraded-scan anchor: the per-engine table of L-13 (its dataset's licence is not read yet).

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

---

Added after the literature and tools audit (read 2026-12-01). Sources: `research/LITERATURE.md` §8, cited as
L-#. The decided items are in [PLANNED.md](PLANNED.md): P21, P22 and additions to P10, P12 and P20.

## G21 — Does `verify-ai` choose by the pixels, or by the order and the prior?
The command shows a model a crop and a closed list of candidates. Outside evidence says such a choice can follow
something other than the image: VLMs chose the prior-consistent candidate 18.2–52.1 % of the time (L-48), kept a
1–9 % floor with the image removed (L-49), and favour answer positions (L-68, L-69). Our negative control of
2026-08-05 showed that abstention differs by model: 95 % against 46 %.

**Measure,** per model, on gold crops:
- the same item with the candidates reversed and shuffled;
- the crop replaced by a blank image of the same size;
- a prior-only candidate added: a common word that is not on the page.

**Would make it unfit as a default if:** the answer changes with the order on more than about 1 item in 20, or the
model still picks a candidate for a blank image, instead of abstaining, more than rarely.

## G22 — Confusable and mixed-script characters
A text layer can carry a Cyrillic `а` inside a Latin word; a quote copied from it looks right and is wrong. NFKC and
UTS #39 disagree on some letters (`ſ` → `s` or `f`, `𝐈` → `I` or `l`; L-60), so a check must run on the raw text,
before `collapse()` (P10).

**Measure:** on the replay fixture and on the layers of real PDFs, count tokens that mix scripts or contain a
character that confusables.txt maps to ASCII, and how many of them reach the body.
**Kills it (no flag needed) if:** none occur in thousands of pages of real scans. Otherwise: a flag in the index,
never a rewrite.

**MIXED pilot (2026-12-01): they occur, and the quorum already rewrites them both ways.** One scanned English page whose
layer came from the scanner's OCR held 71 layer words with Cyrillic look-alikes; the vote turned 67 into Latin. One
of them, a printed label code, was compared on a crop: the layer's reading and the winning one are both wrong, and
the winner was carried by the RapidOCR pair alone (`VOTE2/3`). The reverse risk is untested: **no voter reads Cyrillic** (`tesseract -l eng`,
`rapidocr_en`, `rapidocr_multi` = PP-OCRv6 medium), so on a page whose TRUE layer is Russian, two engines agreeing on
Latin look-alikes (`ВСЕ` → `BCE`) outvote a correct layer. The pilot counts `cyr_to_latin_on_russian_pages`.

**Full corpus (run finished 2026-12-02): confirmed.** 4 Russian pages in 2 of 156 documents. Of 480 Cyrillic layer
words, 259 (54 %) reached the body unchanged, 193 (40 %) became Latin or digit look-alikes, 25 lost a
doubled letter (P10), 3 other. Of the 193, 130 are `MEDOID_FLAG` and listed as unconfirmed; 63 are `VOTE`, so the
index does not list them. Crops of 3 random cases plus one more found under changed digits: each page shows the
Cyrillic word the layer had. On English pages 716 Cyrillic look-alikes in the layer became Latin, the direction that
is usually right. No recovered line on the 4 Russian pages, and a Cyrillic name next to a Latin word inside an image
was dropped from its line. A Cyrillic voter needs no new package: rapidocr 3.9.2 has `LangRec.CYRILLIC` and
`LangRec.ESLAV` (PP-OCRv5 mobile recognisers, `default_models.yaml`), and Tesseract has `rus` traineddata.

## G23 — A text layer that lies: does the quorum outvote it?
One ToUnicode entry can make text extraction read `961.00` where the page shows `561.00` (L-59). MuPDF, which reads
our layer, is exposed to 19 of the 25 render-vs-extract gaps in L-57. The pixel engines should outvote such a layer,
but no test shows it, and a word only the layer has lands in `ONLY_ONE|OCR_BLIND`, which is printed in the body (G17).

**Measure:** a synthetic PDF whose ToUnicode map swaps one digit, plus a few of the split-view cases; check the emitted
word, its rule and the index.
**Kills the worry if:** the body has the pixel reading and the layer's reading is listed in the index.

## G24 — Pad each word box and re-vote: a cheap frame-error probe
Frame errors, one shared box cutting a word, are where unanimity is wrong (G2: all 7 errors among 24 disagreements
checked by eye were truncations). A panel channel proposed re-running the voters on each box padded by 10–20 %: a
unanimous reading that changes with the padding signals a frame error. No new engine is needed. The panel's other
answers to the same problem, a second detector (Kraken's segmenter) or box fusion by overlap, can be judged by the same
probe.

**Measure:** on the documents where the 289 shared truncations were counted (LITERATURE §4), how many of them the
probe finds, and how many unanimous words change under padding.
**Kills it if:** it finds few of the known truncations, or flags many words a human finds correct.

## G25 — Repeated citations as evidence inside one document
On the EOIR index ScanQuorum found 3,182 citations of the form `12-855`, 1,825 of them distinct (README). A citation
read the same way in several places is weak evidence that each reading is right, and one that differs from its other
occurrences is a candidate error. A panel channel proposed using this as a free extra voter.

**Measure:** for citations that occur more than once, how often the occurrences disagree, and whether the disagreeing
ones are the known errors.
**Caution:** a systematic misreading repeats too, so agreement across occurrences is weaker than agreement across
engines. It can flag; it cannot confirm.
