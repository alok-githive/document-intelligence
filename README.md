# Document Intelligence Pipeline

An exploration of how much the parsing step matters when extracting structured
fields from contract PDFs. The pipeline extracts fields with an LLM, scores them
against lawyer-labeled answers, and compares three ways of getting from a PDF to
answers: a local OCR-style parser (Docling), a cloud document parser (LlamaParse),
and sending the PDF straight to a multimodal model (OpenAI).

## Results at a glance

30 contracts from CUAD, the same prompt, schema and model (`gpt-6-luna`) for every
run; only the parser changes. Measured 2026-12-20 on an Intel Mac.

| | Docling | LlamaParse | OpenAI PDF input |
|---|---|---|---|
| How the model sees the contract | Text extracted locally, OCR where needed | Text from LlamaParse's cloud document model (`agentic` tier) | The PDF itself: each page's text and image |
| Effective date (precision / recall) | 0.90 / 0.90 | 0.86 / 0.90 | 0.86 / 0.95 |
| Expiration date | 0.88 / 0.94 | 0.83 / 0.94 | 0.83 / 0.94 |
| Parties | 0.85 / 0.88 | 0.85 / 0.96 | 0.83 / 0.94 |
| Time per contract, end to end (median) | ~38 s, up to ~5 min | ~28 s | ~4 s |
| Model input tokens, 30 contracts | 268k | 255k | 487k |
| Parser charge | none (local compute) | 10 credits/page, about $4.90 for the 394 pages | none |

**Takeaways**

- Accuracy is close across all three. With 30 contracts, a difference of one or two
  answers is not meaningful; the clearest gap is that the two cloud options miss
  fewer party names.
- Sending the PDF to the model is the fastest and simplest setup (no parser), but
  uses about 1.9 times the input tokens, because page images are counted too.
- Docling is free and keeps documents local, but is slow on an Intel Mac and ran out
  of GPU memory partway through a 27-contract batch (rerunning the failed contracts
  succeeded).
- LlamaParse is the default parser in the code; each run can choose another.

What surprised us along the way, from a parser OCR'ing text that was already there
to mistakes in the lawyer-written labels, is written up in
[docs/findings.md](docs/findings.md).

## How it works

```text
PDF ──► parser (docling | llamaparse | openai_pdf) ──► OpenAI Structured Outputs
    ──► Pydantic record ──► JSON file + DuckDB row
                                   │
CUAD labels (+ corrections) ──► scorer ──► precision / recall per field + CSV of every comparison
```

- `parsing.py`: Docling (with a PDF geometry fix, below) and LlamaParse v2.
- `extraction.py`: builds the model request; for `openai_pdf` it sends the PDF as a
  base64 file input instead of text.
- `pipeline.py`: batch processing of a folder; `api.py`: upload one contract.
- `scoring.py`: compares saved results with CUAD's answers.
- Every stage is traced to Arize Phoenix; token usage is logged to
  `data/processed/metrics.jsonl`.

## The documents

30 contracts from [CUAD v1](https://www.atticusprojectai.org/cuad/) (510 commercial
contracts labeled by lawyers), downloaded from Hugging Face
`theatticusproject/cuad` at a pinned revision. They were chosen at random (seed 42),
spread across contract types: distribution, licensing, services, joint ventures,
endorsements and others. They range from 3 to 68 pages (median 9, 394 in total). No train/test
split was assigned, so all 30 were used while building the prompt and scorer; the
results are development results, not a held-out test.

## Fields and how they are scored

| Field | Type | CUAD label |
|---|---|---|
| `parties` | list of names | Parties |
| `effective_date` | date or null | Effective Date |
| `expiration_date` + `expiration_perpetual` | date or null, plus true/false | Expiration Date (a date, `perpetual`, or blank) |

The full rules are in [docs/field-spec.md](docs/field-spec.md). In short:

- **Expiration follows CUAD's convention:** an explicit end date as written,
  otherwise the start date plus the term (one year from 1999-11-05 is 2000-11-05);
  renewals are ignored; "until terminated" is `perpetual`.
- **Each answer gets one mark:** right, wrong (the model gave an answer the label
  does not have), missed (the label has an answer the model did not give), or
  right-empty. A different date counts as both wrong and missed.
- **Precision** is the share of the model's answers that were right; **recall** is
  the share of labeled answers the model found.
- **Party names** are compared after removing defined-term aliases (`("Company")`),
  punctuation, "dba …", "and all of its subsidiaries …", and trailing legal forms
  such as Inc and LLC. Each name is marked separately.
- **Unusable labels are skipped and counted**, not guessed: partial dates such as
  `[]/[]/2004`, two answers in one field, and impossible dates.
- **Corrections:** 13 CUAD labels across 11 contracts were corrected from the
  contract text (typos such as "Kriomic" for Kiromic, a role written instead of a
  name, group labels such as "SpinCo and Parent", and three people listed as one
  party). Each correction records its reason. They are kept locally in
  `data/annotations/cuad-corrections.json`; pass `corrections_path=None` to score
  against CUAD as published.

## What the model handled well and badly

- **Dates: good.** Effective and expiration dates score 0.83–0.95 with every
  parser. Getting there required writing CUAD's expiration convention into the
  prompt; before that, reasonable answers disagreed with the labels.
- **Parties: weaker, and mostly not the model's fault.** Of 43 mismatched party
  names in the first Docling run, 6 were name-cleaning problems, 18 were CUAD label
  problems, and 19 were model errors. The remaining model errors are concentrated in
  two contracts: a joint filing agreement where the model listed 4 of 11 funds, and
  an affiliate agreement where it left out two companies and listed ten individual
  signatories (who may genuinely be parties).
- Every mismatch is written to `data/processed/scores*.csv` for review.

## Schema validation

- The model fills a Pydantic schema through OpenAI Structured Outputs
  (`responses.parse(text_format=ContractFields)`), so the response is either a
  valid record or no record.
- All fields are required (nullable where a value can be absent). There are no
  migrations during development: after a schema change, old outputs are deleted and
  regenerated, and the scorer refuses saved results that do not match the current
  schema rather than filling in missing fields.
- The model never supplies the document ID. The application generates it and
  attaches it, so a model cannot save a result under the wrong contract.
- An empty result is reported as a failure (HTTP 502 from the API). A failed
  LlamaParse job raises an error instead of sending empty text to the model.
- Not yet enforced: `expiration_perpetual = true` should require
  `expiration_date = null`.

## Parsers in more detail

**Docling** runs locally with hybrid OCR: native PDF text is reused and only regions
that need it are OCR'd. Some CUAD PDFs place text inside transformed groups (Form
XObjects), and the PDFium backend reported their positions wrongly, so Docling
OCR'd pages that already had text. `pdf_backend.py` applies the missing
transformations. On the 26-page MPLX agreement, parsing took about 348 s with the
fix versus about 489 s before (separate runs, not a controlled benchmark), and
pages 1–3 dropped from 49 s to 1 s with identical output. It overrides private Docling hooks, so recheck it when upgrading Docling.

**LlamaParse** uses the v2 API (`llama-cloud` SDK) and the `agentic` tier. The older
`llama-parse` package only calls the v1 API, which new accounts cannot use. It may
return a cached result for a file it has parsed before; `disable_cache=True` forces
a fresh, charged parse. A fresh parse of the MPLX agreement took 9.5 s.

**OpenAI PDF input** sends the file as a base64 `input_file`. OpenAI extracts each
page's text and an image of the page and gives both to the model.

## Running it

**Setup** (Python 3.12, [uv](https://docs.astral.sh/uv/)):

```bash
uv sync --locked --extra llamaparse --extra phoenix
cp .env.example .env   # then set OPENAI_API_KEY and LLAMA_CLOUD_API_KEY
```

**API.** `make dev` starts the API at http://127.0.0.1:8000; open `/docs` for
Swagger.

- `POST /upload_contract`: upload a PDF. Options: `parser` (`llamaparse` by
  default, `docling` or `openai_pdf`) and `disable_cache` (LlamaParse only). Makes a
  paid model request and returns the extracted record.
- `GET /contracts/{document_id}`: fetch a saved record.
- `GET /health`.

**Batch pipeline** (paid). From a Python REPL started with
`PYTHONPATH=src uv run --no-sync python`:

```python
from document_intelligence.pipeline import run_pipeline

run_pipeline("data/raw", "data/processed/extractions-openai-pdf", limit=30,
             parser="openai_pdf", database_path="data/processed/contracts-openai-pdf.duckdb")
```

It skips contracts already in the chosen database, so give each parser its own
output folder and database.

**Scoring** (free, no model calls):

```python
from document_intelligence.scoring import score_extractions

score_extractions("data/processed/extractions-openai-pdf",
                  "data/raw/cuad-labels/master_clauses.csv",
                  output_csv="data/processed/scores-openai-pdf.csv")
```

It prints precision and recall per field and writes every comparison to the CSV.
The CUAD labels file is not in the repository; download `CUAD_v1/master_clauses.csv`
from the Hugging Face dataset into `data/raw/cuad-labels/`.

**Tracing.** `make phoenix` starts Phoenix at http://localhost:6006. Uploads and
pipeline runs then appear in the `document-intelligence` project, with time spent
in parsing and in the model call shown separately.

**Tests.** `uv run --no-sync pytest -q` runs 70 tests with no network or paid
calls (model, parsers and tracing are replaced with stand-ins).

## Limitations

- 30 contracts, three fields, one run per configuration: small differences are noise.
- No held-out test set; the prompt and scorer were developed on the same contracts.
- Model cost is reported in tokens only. Token usage from all parsers goes to one
  file, so the per-parser figures above were separated by run time.
- Docling's GPU memory grows across a long batch because a new converter is created
  for every contract.
- LlamaIndex does not document exactly how the `agentic` tier reads pages, so it is
  treated here as a cloud document model rather than a confirmed vision model.
- Not deployed yet (Docker and Cloud Run are next).

## Repository layout

```text
src/document_intelligence/
  api.py           FastAPI upload and retrieval
  pipeline.py      batch processing
  parsing.py       Docling and LlamaParse
  pdf_backend.py   PDFium geometry fix for Docling
  extraction.py    prompt, model request, OpenAI PDF input
  schemas.py       Pydantic models
  storage.py       DuckDB
  scoring.py       comparison with CUAD labels
  metrics.py       token usage log
  tracing.py       Phoenix / OpenTelemetry
tests/             pytest suite (no paid calls)
docs/field-spec.md field definitions, matching rules, corrections
docs/findings.md   what surprised us, with evidence
data/              downloaded contracts, labels and outputs (ignored by Git)
```

## Environment notes

- On Intel Macs, Docling needs PyTorch 2.2.2, NumPy below 2 and Transformers below
  5; `pyproject.toml` pins these for that platform only. `docling-parse` builds from
  source there, which needs Xcode Command Line Tools.
- `.env` is ignored by Git. Never commit real credentials.

## References

- [CUAD dataset](https://www.atticusprojectai.org/cuad/) and [paper](https://arxiv.org/abs/2103.06268)
- [Docling](https://docling-project.github.io/docling/)
- [LlamaParse](https://developers.llamaindex.ai/llamaparse/parse/)
- [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Arize Phoenix](https://arize.com/docs/phoenix)
