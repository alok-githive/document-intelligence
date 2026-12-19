# Project 1: Document Intelligence Pipeline

Turn contract PDFs into validated structured records with supporting document evidence, and measure how accurately and efficiently the pipeline works.

**Status:** a local prototype parses PDFs with Docling's PDFium backend, extracts contract fields using OpenAI Structured Outputs, validates them with Pydantic, and saves JSON and DuckDB records. Five contracts have saved batch JSON outputs from an earlier schema; the database was reset after the schema changed. Synchronous PDF upload, contract retrieval, batch reporting, token usage recording, and shared extraction tracing are implemented. All 50 local tests passed without model requests. Systematic accuracy evaluation, container, and deployment work remain unfinished.

## Core principle

Choose parsers and models using evaluation results. Docling, LlamaParse, and the OpenAI SDK are initial candidates; final choices will follow measured field accuracy, latency, and cost.

The evaluation roadmap calls for a specification, a labeled development set, and a reproducible measured baseline. These remain future milestones; the current prototype establishes the processing and storage workflow.

## PDF parsing

Docling uses regional hybrid OCR: native PDF text is reused, while regions containing
images or content missing from the visible text layer can receive OCR. The PDFium
adapter in `pdf_backend.py` applies parent Form XObject transformations when locating
text, images, and shapes. This prevents misplaced object bounds from triggering
unnecessary OCR. Table reconstruction remains enabled.

On pages 1–3 of the local MPLX transportation agreement, a repeated conversion took
0.979 seconds with this correction, compared with 49.053 seconds previously, with
identical Markdown. These are local sample measurements, not a general speed guarantee
or an extraction accuracy evaluation. The adapter uses private Docling backend hooks;
recheck compatibility when upgrading Docling.

## Run the development API

From the project root, run:

```bash
make dev
```

This starts Uvicorn with automatic reloading. Press Ctrl+C to stop.

- `GET /health` returns `{"status": "ok"}` without model credentials.
- `GET /contracts/{document_id}` returns an existing DuckDB record as
  `ContractExtraction` JSON. Enter a stored ID (including the ID returned by an
  upload) through `/docs`. Unknown IDs or an absent database return HTTP 404;
  database failures return HTTP 500. Retrieval makes no model requests.
- `POST /upload_contract` accepts a PDF in the multipart field `file`. In
  http://127.0.0.1:8000/docs, expand this endpoint, choose **Try it out**, select
  a PDF, and choose **Execute**. This invokes paid extraction using `.env`
  credentials; the request waits for parsing and extraction to finish.

Each upload gets a unique document ID. Its PDF is saved to
`data/raw/uploads/<document_id>.pdf`, its extraction to
`data/processed/extractions/<document_id>.json`, and its record to DuckDB.
The endpoint returns the `ContractExtraction` JSON with HTTP 201. Non-PDF
extensions and missing PDF headers are rejected before extraction; a PDF header
does not guarantee a valid or parseable document. The model extracts only contract
fields; the application attaches the document ID. Missing extraction results return
HTTP 502, and other processing errors return HTTP 500 with details
logged in the server terminal. Native parser crashes are not caught by this handler.

## Local pipeline and storage

From the project root, start a Python REPL with `PYTHONPATH=src uv run --no-sync python`.
`run_pipeline("data/raw", "data/processed/extractions")` from
`document_intelligence.pipeline` attempts up to one PDF in filename order by default.
It skips contracts already present in the selected database; skipped files do not
consume `limit`. Pass `limit=5` for up to five processing attempts, or `force=True`
to reprocess saved contracts. Failed attempts consume the limit too.
It makes paid model requests and saves successful results as JSON and in
`data/processed/contracts.duckdb`. Use the keyword argument `database_path` to select
a different database. The pipeline prints per-document progress and a final summary,
and returns a dictionary containing `attempted`, `succeeded`, `failed`, `skipped`,
and `failures`. Currently `attempted` counts examined files including skipped ones;
the processing limit uses only `succeeded + failed`.
Each processed PDF also prints elapsed seconds for extraction and saving, including
failed processing. Timing starts after the saved-record check; skipped files are
not timed. Durations are currently printed, rather than included in the summary.
Each failure includes `document_id` and `error`. Missing results and ordinary
per-document exceptions count as failures, and processing continues to the next PDF.
Success counts only after both JSON and DuckDB saves complete. A database-save
failure can leave the JSON file already written. Initialization failures still stop
the batch, and native parser crashes are not caught.

`storage.py` provides `initialize_database()` to create the database and contracts
table, and `save_contract(result)` to insert a record or update the row with the same
document ID. `get_contract(document_id)` retrieves one record or returns None if
the database or ID is absent. Parties are stored as a text list; dates use DATE
columns and allow null. Following CUAD, expiration dates are calculated from a stated
start date and duration, and `expiration_perpetual` records an initial term with no
fixed end. The table has no migrations during development: after a schema change,
delete `data/processed/contracts.duckdb` and reprocess. The database was last reset
on 2026-12-18 and is recreated by the next pipeline run or upload.

To inspect stored records without making model requests:

```python
import duckdb

with duckdb.connect("data/processed/contracts.duckdb", read_only=True) as connection:
    print(connection.execute("SELECT * FROM contracts ORDER BY document_id").fetchall())
```

Run local checks with `uv run --no-sync pytest -q`. All 50 tests passed in the
latest full run. Storage tests cover persistence, null dates, party lists, and
updates. API tests cover upload/retrieval and processing errors; pipeline tests
cover failures, limits, skipping, forced reruns, and elapsed time. Metrics tests
cover token counts, missing usage, append behavior, and metrics-write failures.
API and pipeline tests mock model calls and parsing and use temporary storage.
Parser checks use generated PDFs with real PDFium geometry and Docling's OCR
selection, covering nested Forms, rotated pages, images, invisible text, and shapes
without loading recognition models. Timing checks use
controlled clock readings. Tracing tests check cached setup, nested spans,
function signatures, and exception recording using in-memory spans. Registration
is mocked during tests so spans are not sent to your Phoenix server. No paid
model requests are made by these tests.

## Model usage metrics

`metrics.py` defines `ExtractionMetrics`, `collect_metrics(document_id, response)`,
and `save_metrics(metrics)`. After each model response, `extract_contract()` uses
these helpers to append a UTF-8 JSON line to `data/processed/metrics.jsonl`.
Both batch processing and API uploads use this extraction function, so their
requests are recorded automatically. The existing contract return value and API
response shape stay the same. For standalone extraction, pass `metrics_path` to
choose a different file.

Each record contains `document_id`, `response_id`, the reported `model`,
`input_tokens`, `output_tokens`, `total_tokens`, and a UTC `recorded_at` timestamp.
The counts come from the [SDK response usage fields](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response_usage.py).
Missing usage stays null. Each response gets a separate line, including when no
parsed contract is returned. A file-write error logs a warning and preserves the
contract result. Only returned responses are recorded; earlier SDK errors or
internal retries are not individually tracked. Costs are not calculated yet.
Existing saved contract JSON cannot provide token usage retroactively.

The metrics file is ignored by Git under the existing processed-data rules. No
real model requests were run when implementing metrics; current verification uses
mocked responses. Per-document timings remain printed by the pipeline.

## Local environment setup

uv 0.13.6 was already installed and is reused. This project pins Python 3.12.12 in `.python-version`, keeps its environment in `.venv/`, and records exact dependency versions in `uv.lock`. Include `pyproject.toml`, `.python-version`, and `uv.lock` in version control when committing the project.

**Installation status:** successfully installed 177 packages with the `llamaparse` and `phoenix` extras. Dependency consistency, package imports, and an in-memory DuckDB query passed.

From this project directory, reproduce the selected installation with:

```bash
uv sync --locked --extra llamaparse --extra phoenix
```

Base dependencies provide Docling, the OpenAI SDK, Pydantic/Pydantic Settings, DuckDB, pandas, FastAPI, Uvicorn, multipart uploads, HTTPX, python-dotenv, and PyYAML. The default development group includes pytest, pytest-cov, and Ruff.

| Extra | Purpose | Setup choice |
|---|---|---|
| `llamaparse` | Hosted parser client for future comparisons | Included in the installation command |
| `phoenix` | Phoenix client, evaluation SDK, OpenTelemetry exporter, and OpenAI instrumentation | Included as the initial evaluation candidate |
| `langfuse` | Alternative evaluation/observability SDK | Resolved in the lockfile; not selected for installation |

To install the Langfuse alternative instead of the Phoenix extra:

```bash
uv sync --locked --extra llamaparse --extra langfuse
```

Optional integrations remain explicit. Installing a candidate does not finalize parser, model, or evaluation-platform selection. The full LlamaIndex framework is not a direct dependency, although LlamaParse brings LlamaIndex-related packages transitively.

Keep extras explicit when running project commands:

```bash
uv run --locked --extra llamaparse --extra phoenix python --version
uv run --locked --extra llamaparse --extra phoenix ruff --version
```

Alternatively, activate the existing environment with `source .venv/bin/activate`. The pipeline is callable from Python; no standalone application command exists yet.

Copy `.env.example` to `.env` when configuring services. Set `OPENAI_API_KEY` for hosted extraction and `LLAMA_CLOUD_API_KEY` for LlamaParse. The extraction module loads `.env` and creates its OpenAI client at import time, so its key must be available when importing extraction or the pipeline. Storage can be used without model credentials. Never commit real credentials.

The Phoenix extra installs client/evaluation libraries. Start the dashboard server
separately in another terminal from the project root:

```bash
make phoenix
```

This runs `uvx --python 3.12 arize-phoenix serve`, downloading the server into an
isolated environment on its first run. Open http://localhost:6006 and keep that
terminal running; press Ctrl+C to stop. The template's collector endpoint points
to this local server. The shortcut was checked with `make -n phoenix`; the
assistant did not start the server or make model requests. Langfuse server/account
configuration remains a future step.

### Application tracing

`tracing.py` owns `setup_tracing()` and the synchronous `trace_operation(name)`
decorator. Setup is cached per process. API startup and `run_pipeline()` initialize
it, and the API flushes pending spans on shutdown. Importing extraction no longer
initializes tracing. Standalone calls to extraction should be preceded by
`setup_tracing()`.

`extract_contract()` has one tracing decorator. It creates a CHAIN span around
the function, and OpenAI auto-instrumentation captures the model request inside
it. Raised exceptions are recorded and re-raised. Returning None does not itself
mark a span as failed. Individual parsing and storage spans are not added yet.

Start `make phoenix` and `make dev` in separate terminals. New upload extractions
are sent to project `document-intelligence` at `http://localhost:6006/v1/traces`
using HTTP. The shared decorator and initialization have been verified with
mocked registration and in-memory spans; live delivery to the dashboard has not
been checked by the assistant.

To send one sample span without a paid model call, start a Python REPL from the
project root with `PYTHONPATH=src uv run --no-sync python`, then enter:

```python
from document_intelligence.tracing import setup_tracing, trace_operation

setup_tracing()

@trace_operation("setup-check")
def check_tracing():
    return "ok"

check_tracing()
```

In the REPL, enter an empty line after the function body before calling it. Open
the `document-intelligence` project in Phoenix to find the `setup-check` span.

### Setup verification

The installed environment passed:

- Dependency consistency for all 177 installed packages.
- Imports of the Docling converter and compiled PDF parser, OpenAI SDK, LlamaParse, Pydantic, Pydantic Settings, DuckDB, pandas, FastAPI, and Uvicorn.
- Imports of the Phoenix client, evaluation SDK, tracing SDK, and OpenAI instrumentation.
- An in-memory DuckDB query and availability checks for pytest and Ruff.

These initial setup checks established dependency installation and basic runtime compatibility. Subsequent local runs established parsing, extraction, and storage on the examples described above; they do not establish accuracy across contracts.

### Intel Mac compatibility

This machine runs macOS on x86_64. The [Docling installation guidance](https://docling-project.github.io/docling/getting_started/installation/) specifies PyTorch 2.2.2 and torchvision 0.17.2 with Python 3.12 or lower for Intel Macs. Platform-specific constraints also keep NumPy below 2 and Transformers below 5 for compatibility with those PyTorch wheels. These constraints do not apply to Linux or Apple Silicon.

`docling-parse` has no Intel Mac wheel for the compatible releases checked during setup and builds from source here. Reproducing this environment may require Xcode Command Line Tools with a C/C++ compiler. The first installation can take a substantial amount of time because bundled PDF, font, and image libraries also compile; uv installs isolated Python build dependencies automatically.

Docling has now parsed actual contracts. Its default native PDF backend crashed locally; the prototype uses `PyPdfiumDocumentBackend`, which completed the five-contract batch. This does not establish reliability across all input documents.

If uv encounters a local certificate-store issue, prefix the installation command with `UV_SYSTEM_CERTS=true` to use the operating system's trusted certificates. Do not disable certificate verification.

## Intended workflow

Contract PDF → parse document → assemble extraction context → extract fields and evidence → validate structure and evidence → save records → evaluate results.

The workflow includes handling missing fields, incomplete responses, parser failures, retries, and documents requiring human review. We can implement the sequence with ordinary Python functions and a provider SDK. LlamaIndex remains an optional framework if its components or workflow features provide a demonstrated benefit.

## Repository layout

```text
document-intelligence/
├── README.md
├── .gitignore
├── .env.example                # Credential placeholders; no real secrets
├── .python-version             # Development interpreter pin
├── pyproject.toml              # Dependencies, optional integrations, and tools
├── uv.lock                     # Exact dependency resolution
├── configs/                    # Future experiment and pipeline configurations
├── data/
│   ├── raw/                    # Original contracts and downloaded source data
│   ├── processed/              # Parser output and intermediate document representations
│   ├── annotations/            # Adapted reference answers and verified evidence
│   └── splits/                 # Versioned contract IDs for development and test sets
├── deployment/                 # Future container and deployment assets
├── docs/
│   └── decisions/              # Architecture choices and supporting measurements
├── evals/                      # Future evaluation runner and field-specific scorers
├── prompts/                    # Future versioned extraction prompts
├── reports/                    # Generated experiment results and error analysis
├── src/
│   └── document_intelligence/  # Parsing, extraction, schemas, pipeline, and storage
└── tests/                      # Storage and mocked pipeline integration checks
```

Empty directories are not tracked by Git; create them as needed. Use `__init__.py` only for Python packages, such as `src/document_intelligence/`. Raw documents, intermediate data, adapted annotations, and generated reports are ignored by default. Keep reproducible split manifests and experiment configurations in version control. Keep model outputs and expected answers out of configuration and split files. Record durable findings in `docs/decisions/`.

## Proposed tools and decisions still open

| Component | Starting candidates or plan | How we will choose or use it |
|---|---|---|
| Language and environment | Python 3.12 and uv | Local environment installed and verified; dependencies are recorded in `pyproject.toml` and `uv.lock`. |
| Parsing | Docling and LlamaParse | Compare preservation of relevant text, difficult layouts, processing failures, latency, and cost. Check local hardware compatibility before installation. |
| Extraction | OpenAI SDK with Structured Outputs | Establish an initial model baseline. Pin the selected model version where available; evaluate alternative models against the same scoring rules. Anthropic is an optional provider comparison. |
| Workflow | Ordinary Python functions with the provider SDK; optional LlamaIndex | Start with explicit stages. Adopt a framework if it improves the workflow enough to justify its additional concepts and dependencies. |
| Validation | Pydantic plus evidence checks | Check schema, types, business rules, source references, and support for extracted values. |
| Storage | DuckDB | Store structured results and calculate aggregate experiment metrics. |
| Evaluation platform | Arize Phoenix proposed; Langfuse is an alternative | Select one platform before integrating it. Phoenix follows the guide's Arize recommendation; no final platform selection has been made. |
| Evaluation logic | Custom Python evaluators | Score CUAD-derived answers using explicit field-specific rules. These rules remain usable independently of the platform. |
| Verification | pytest | Check evaluator correctness, validation behavior, and meaningful regressions. |
| API | FastAPI | Expose the working pipeline after the batch baseline is established. |
| Packaging and hosting | Docker and Cloud Run | Package and deploy only after local quality and reliability are measured. |

Neither Phoenix nor Langfuse supplies all of our contract-specific correctness rules. The platform organizes traces, datasets, runs, scores, and human review; our evaluators define correctness. Trace latency and model token cost also need to be supplemented with parser cost, retries, and other pipeline costs.

## Step-by-step build plan

### 1. Define the extraction contract and evaluation rules

- Select 5–8 CUAD categories with enough examples to evaluate. Candidates include parties, agreement date, expiration date, governing law, and selected clause categories; verify each against the dataset before committing to it.
- Specify the output fields, multiple-value handling, missing-value behavior, supporting quotes, and document/page references.
- Define matching and normalization separately for dates, entities, and clause passages. Decide how partial answers are scored before comparing systems.
- Distinguish a field labeled absent from one that is unreviewed or outside the dataset's annotation scope. Do not treat missing annotation as evidence of absence without checking the dataset conventions.
- Define the expected handling of abstentions, validation failures, and unsupported output.

**Deliverable:** a reviewed specification in `docs/` with worked scoring examples. No parser or model is selected by this step.

### 2. Inspect CUAD and prepare reference answers

- Inspect the original contracts, annotation format, labeling guidance, and available dataset splits.
- Map CUAD's labeled passages and categories into the extraction specification. CUAD is not a ready-made set of arbitrary business JSON records.
- Manually verify the mapping and source evidence on a pilot sample, including absent fields and multiple answers.
- Record dataset provenance, version, licensing/attribution information, and any annotation corrections.

**Deliverable:** verified reference answers in `data/annotations/` and a documented adaptation process. This step will download data later; no data is included in the scaffold.

### 3. Freeze development and held-out test sets

- Preserve the official test split where practical; create development subsets from the training portion and record any departures from the official benchmark setup.
- Split at the contract level, keeping related versions together. Never distribute pages or chunks from one contract across development and test sets.
- Include enough examples of each selected field being present and absent. Report category counts and limitations for rare fields.
- Use development data for prompts, context policy, parser settings, and model selection. Keep test answers out of prompts and tuning.
- Keep artificially scanned or degraded copies in the same split as their originals and report those stress tests separately.

**Deliverable:** versioned split manifests in `data/splits/`, with stable document IDs and dataset checksums. Sample sizes will follow category coverage and budget rather than an arbitrary fixed number.

### 4. Build and verify the evaluation harness

- Implement deterministic evaluators for normalized values, one-to-one matching of multiple answers, and the agreed passage scoring rules.
- Record correct predictions, incorrect predictions, and missed reference answers per field. An incorrect replacement can contribute both an incorrect prediction and a missed expected answer.
- Score schema validity and evidence support separately from answer correctness. A supporting quote must actually support the claimed value; merely appearing in the document is insufficient.
- Use human review for ambiguous clause matches and suspected annotation issues. LLM judges may assist later, but will not establish the reference answers.
- Verify scoring with small hand-calculated examples, including duplicates, missing answers, empty outputs, and processing failures.
- Integrate the chosen evaluation platform and retain machine-readable results locally.

**Deliverable:** a repeatable evaluation run with verified scoring and a report organized by field.

### 5. Establish the first baseline

- Choose the simplest viable initial parser/model configuration and run it on development contracts.
- Start with a fixed prompt, schema, and context policy. Document how long contracts are chunked or truncated and how answers from chunks are combined.
- Save input document IDs, parser output, extraction output, evidence, errors, timing, and usage.
- Inspect representative successes and failures before adding complexity.

**Deliverable:** a reproducible baseline report. Completion means the system can be measured consistently, not that it has already met the final quality requirements.

### 6. Compare parsers and models

- **Parser comparison:** use the same PDFs and inspect whether required passages survive parsing, along with reading order, failures, latency, and cost. For downstream extraction comparisons, hold the model and extraction policy fixed.
- **Model comparison:** feed the same verified document text to each candidate, using equivalent instructions, output requirements, and a documented context policy. Separate context-limit differences from extraction errors.
- **End-to-end comparison:** evaluate shortlisted combinations on the same PDFs. Include a direct multimodal document path if budget and document conditions justify it.
- Change one factor at a time initially. Repeat shortlisted runs to estimate variation, recording seeds where supported, cache behavior, concurrency, and retry settings.

**Deliverable:** a comparison report showing quality, operational measurements, and failure categories for each configuration.

### 7. Select a configuration and run the held-out evaluation

- Document field-specific quality requirements and the cost/latency budget before the final comparison. Use the development baseline to make realistic requirements explicit.
- Select candidates that meet the quality requirements, then compare cost and latency. Where differences are within the uncertainty of the sample, prefer the simpler and cheaper approach.
- Freeze the selected configuration and any predeclared comparators before opening the held-out results.
- Report sample counts and uncertainty, using contract-level resampling where appropriate. Avoid claims of superiority based on a few examples or a small score difference.
- If the final test motivates changes, document that use of the test set and obtain fresh held-out evidence for later claims.

**Deliverable:** a final evaluation report and decision record explaining the chosen parser, model, prompt, context policy, and remaining limitations.

### 8. Implement the usable batch pipeline

- Organize parsing, context assembly, extraction, validation, and storage into explicit stages.
- Preserve document IDs and evidence locations across stages.
- Add bounded retries, useful error categories, duplicate-processing handling, and a review path for uncertain or invalid records.
- Re-run evaluations after changes that can affect extraction behavior.

**Deliverable:** a repeatable batch workflow that saves validated records and reports failures visibly.

### 9. Expose the API and package the application

- Add FastAPI endpoints for document submission and result/status retrieval, choosing synchronous or background processing based on observed runtimes.
- Add meaningful integration checks and regression cases drawn from observed failures.
- Package with Docker and verify the packaged application against the established evaluation cases.
- Document setup, configuration, and local API usage once they exist.

**Deliverable:** a documented local API and reproducible container build.

### 10. Deploy and publish the project evidence

- Deploy to Cloud Run after local checks pass and hosting is configured. Keep deployment optional until this stage.
- Verify the deployed service and measure operational behavior at a documented workload.
- Publish the architecture, evaluation method, comparisons, failure analysis, costs, and decisions. Use measured results in portfolio or resume claims.

**Deliverable:** a usable demonstration and a reproducible explanation of what works, what fails, and why the final choices were made.

## Evaluation report requirements

| Measurement | Reporting rule |
|---|---|
| Precision, recall, and F1 | Report per field from aggregated match counts. Report micro and macro summaries with their definitions, sample counts, and matching rules. |
| Missing-field behavior | Report false positives when a field is absent and recall when it is present; avoid an overall accuracy dominated by absent fields. |
| Passage quality | Report the predeclared exact/overlap matching scores separately. Do not label our adapted task as an official CUAD benchmark score. |
| Evidence support | Record whether the evidence is locatable and actually supports the extracted value, with human review where needed. |
| Schema validity and failures | Report separately; retain failed documents in end-to-end coverage and recall denominators according to the specification. |
| Latency | Report per stage and end-to-end, including median and P95 where the sample size supports them. State workload and concurrency. |
| Cost | Include parser charges, model usage, retries, and relevant compute costs. State the basis of local compute estimates and record pricing dates. |
| Error analysis | Categorize parsing loss, missing context, extraction errors, normalization errors, unsupported output, and operational failures. |

An experiment must identify the dataset and split versions, parser/model versions and settings, prompt/schema/scorer versions, context policy, retry settings, and code revision when one exists. Record immutable identifiers or hashes for these artifacts where possible.

## Current checklist

- [x] Create the project directory scaffold.
- [x] Document the workflow, evaluation strategy, and build sequence.
- [x] Set up the uv environment, lock dependencies, and verify local imports.
- [x] Implement a local parsing/extraction prototype and save five batch outputs.
- [x] Add DuckDB storage and import the five saved batch results.
- [ ] Define the initial fields and correctness rules.
- [ ] Inspect CUAD and verify reference-answer mapping.
- [ ] Prepare and freeze dataset splits.
- [ ] Choose one evaluation platform: Phoenix or Langfuse.
- [ ] Implement and verify evaluators.
- [ ] Establish and compare baselines.
- [ ] Select and test the final configuration.
- [ ] Build the usable batch pipeline, API, and container.
- [ ] Deploy and publish measured results.

The prototype and local storage work. The remaining checklist describes work needed for measured accuracy, operational reliability, and deployment.

## References

- [Original Project 1 description](https://github.com/aishwaryanr/awesome-generative-ai-guide/blob/main/youtube/ai-engineer-projects.md#project-1-document-intelligence-pipeline)
- [Original transcript](https://github.com/aishwaryanr/awesome-generative-ai-guide/blob/main/youtube/ai-engineer-projects.md#transcript)
- [CUAD dataset](https://www.atticusprojectai.org/cuad/)
- [CUAD paper](https://arxiv.org/abs/2103.06268)
- [Docling](https://docling-project.github.io/docling/)
- [LlamaParse](https://developers.llamaindex.ai/llamaparse/parse/)
- [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Arize Phoenix](https://arize.com/docs/phoenix)
- [Langfuse evaluation](https://langfuse.com/docs/evaluation/overview)
