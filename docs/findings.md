# Findings

Things that turned out differently than expected while building and measuring the
pipeline. Each is an observation from this project's 30 CUAD contracts on one Intel
Mac, not a general claim about every PDF, parser version or model.

## 1. A slow extraction was really a slow parser

The first traced extraction of a 26-page transportation agreement (MPLX) took about
8 minutes. The Phoenix trace split it: about 489 s in Docling parsing and 4.3 s in
the model request.

**Takeaway:** trace each stage before optimizing. The model was not the bottleneck,
and token costs say nothing about local parsing compute.

## 2. The text was in the PDF, but Docling OCR'd it anyway

Docling reuses a PDF's own text and runs OCR only on regions that seem to lack it.
On the first three MPLX pages, every page had selectable text and no images, yet
the PDFium backend reported no text in any of the 63 layout regions, so Docling
OCR'd them all.

The cause was coordinates. The PDF draws its text inside transformed groups (Form
XObjects), like text written on a transparent sheet that is then scaled and moved
onto the page. The backend reported positions on the sheet, not on the page: one
text object sat at a vertical position of about 19,454 points on an 842-point page.
Applying the group's transformation put it at 776–782 points, exactly where the
extracted text was.

[`pdf_backend.py`](../src/document_intelligence/pdf_backend.py) applies the missing
transformations, so Docling's own OCR selection works as intended.

| Pages 1–3, repeated conversion | Time |
|---|---:|
| Original backend, OCR on | 49.1 s |
| Original backend, OCR off | 1.1 s |
| Corrected backend, OCR on | 1.0 s |

All three produced identical Markdown, and the corrected backend selected no OCR
regions on those pages. The full 26-page document took about 348 s with the fix,
still OCR'ing five pages that genuinely need it.

**Takeaway:** when a parser is slow, check what it decided to do, not just how long
it took. The fix overrides private Docling hooks, so it must be rechecked on
upgrades.

## 3. A failed parse looked like a successful extraction

The deprecated `llama-parse` package calls LlamaParse's v1 API, which this account
could not use. It printed "Failed to parse the file" but returned empty text instead
of raising an error. The pipeline then called the model with no contract and saved
the result: "1 succeeded, 0 failed". The token log gave it away: 519 input tokens,
the prompt alone.

**Takeaway:** treat a parser's empty or failed output as an error, never as input.
The v2 code checks the job status and raises.

## 4. The answer key has mistakes too

Reading the contracts behind mismatches found errors in CUAD's lawyer-written labels:

- Typos: "Kriomic" for Kiromic, "Mount Kowledge" for Mount Knowledge.
- A role instead of a name: the agent listed as "Agent" where the contract names The
  Butler Company.
- Group labels counted as parties: "SpinCo and Parent (… each a Party)".
- Three people listed as one party.
- An agreement date of 7/7/99 where the clause says "7th day of September, 1999".
- One date written day-first (31/01/2025) among 510 contracts written month-first.

Of 43 mismatched party names in the first run, 18 were label problems and 6 were
name-matching problems; only 19 were model errors.

**Takeaway:** read the source before blaming the model. Record each correction with
its evidence in one place, so every score can say exactly which labels changed.

## 5. A reasonable answer can still be scored wrong

CUAD's expiration dates follow a convention: an explicit end date as written,
otherwise the start date plus the term (one year from 1999-11-05 is 2000-11-05),
renewals ignored, and "perpetual" when the contract runs until terminated. A model
that reads "expires after one year" differently can be sensible and still disagree
with every label.

**Takeaway:** before measuring accuracy, make the prompt and the labels define each
field the same way. Otherwise the score measures the mismatch in definitions, not
the model.

## 6. "No answer" and "unusable answer" are different

A blank label means the contract states no value, so a correct model also returns
nothing. A partial date such as `[]/[]/2004` means the label cannot be compared at
all. Both become "no value" once parsed. Treating them the same would penalize a
model that finds a date the labelers could not complete.

Across all 510 CUAD contracts, 36 effective dates and 23 expiration dates are
unusable in this way; the local sample of 30 had only three. Running the date parser
on the full file also surfaced the day-first date above, which crashed it until
impossible dates were handled.

**Takeaway:** keep "nothing to find" separate from "can't score", skip the second
and report how many were skipped. Run data-handling code on the full dataset, not
just the sample.

## 7. A very fast parse may be a cached one

Uploading a contract that had already been processed in a batch returned almost
immediately. LlamaParse can return a saved result for a file it has seen before.
Forcing a fresh parse (`disable_cache=true`) of the 26-page MPLX agreement still took
only 9.5 s, against about 348 s for Docling on this machine, so the speed was real,
but the first measurement alone did not show that.

**Takeaway:** state whether caching was possible when reporting timings.

## 8. Sending the PDF itself costs about 1.9 times the tokens

Giving the model the PDF directly, so it sees each page's text and image, used 487k
input tokens for the 30 contracts, against 268k for Docling's text and 255k for
LlamaParse's. Accuracy was about the same, and it was the fastest option by far at
about 4 s per contract, with no parser to run or pay for.

The token log recorded the document and model but not the parser, so these totals
had to be separated by run time.

**Takeaway:** the simplest pipeline can be the best one if its token cost is
acceptable. Log the configuration with every usage record, not just the document.
