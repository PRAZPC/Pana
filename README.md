# Pana

Pana is an offline patient portal for the ten synthetic medical documents in Vectrah’s internship assignment. Maya runs a tea shop and has several medicine strips at home. A hospital list can look like a prescription even when it records what someone reported. Pana helps her compare the dated wording, add what she remembers and save a question for her doctor.

![Pana’s Ask screen with fictional stationery records](docs/home1366.png)

## Installation

Use a Windows x64 laptop with an AVX2-capable CPU, 8 GB RAM and several GB of free disk. Install **Python 3.12**, **Node.js 22.12+ with npm**, and **curl**. A browser is required. The Windows automation uses Google Chrome. Testing used Windows 11 Pro, Python 3.12.16, Node 26 and npm 11. No GPU is required.

Start in the root of a fresh checkout. Keep the original assignment ZIP outside the checkout. The examples place `mayas-documents.zip` in the parent directory. Substitute its actual path if needed.

### Online setup, once

In PowerShell, check that `python` runs Python 3.12, then run

```powershell
python --version
python setup.py
```

Setup creates `.venv`, installs [locked Python packages](requirements.lock), runs `npm ci` with dependency install scripts disabled and builds the frontend using the [npm lockfile](frontend/package-lock.json). It downloads the [Qwen2.5-1.5B-Instruct Q4_K_M weights](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) and [llama.cpp b13755 CPU runtime](https://github.com/ggml-org/llama.cpp/releases/tag/b13755). It checks both downloads against the SHA-256 values in [model configuration](backend/model_config.py) and [setup.py](setup.py). Startup verifies the model again.

Pana defaults to `.pana` in your home directory for weights, runtime and SQLite data. No environment file is needed. To isolate a second installation, set `PANA_HOME` to the same absolute folder outside the checkout **before setup and in every subsequent shell**. The default `PANA_MODEL` is `qwen25`.

### Offline import and startup

You can disconnect from the internet after setup. Run these commands from the repository root with Pana stopped.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py scripts/import_records.py --zip "..\mayas-documents.zip" --anchors config/anchors.json
& $py scripts/verify.py
& $py scripts/doctor.py
& $py start.py
```

Expect **10 documents, 10 pages and 53 verified passages**. Reimporting the same pack preserves notes. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) when the terminal reports the model is ready. Use Ctrl+C to stop. For subsequent offline sessions run only `.\.venv\Scripts\python.exe start.py`. The application serves the built frontend, fonts and icons locally. The model server uses loopback port 8081.

Without the assignment ZIP, use `& $py start.py --demo` after setup for a separate stationery notebook. The document audit and preflight expect the assignment pack. If inference is unavailable, `& $py start.py --no-model` still supports browsing and editing both lists.

<details>
<summary>Ubuntu x64 or WSL2 · unverified portability instructions</summary>

Install Python 3.12 with venv, Node.js 22.12+ with npm, curl and the C++ runtime. Use an x64 Linux checkout and run

```sh
python3.12 setup.py
.venv/bin/python scripts/import_records.py --zip ../mayas-documents.zip --anchors config/anchors.json
.venv/bin/python scripts/verify.py
.venv/bin/python scripts/doctor.py
.venv/bin/python start.py
```

For browser tests only, install Chromium online with `.venv/bin/python -m playwright install --with-deps chromium`.

</details>

## Walkthrough

1. In **Ask**, choose “What changed in my medicines?” Expand the wording, open a citation and compare the source date and label. Escape returns to the answer.
2. In **My history**, add a fictional observation about finding an older strip. Check the records again. Personal history appears under **You wrote**, separately from clinical evidence.
3. Edit the proposed question and save it to **Visit list**. Correct the linked note. Recheck the sources from the list and confirm that your saved wording survives. Print only the questions you select.
4. Ask about a missing appointment time or which dose to take. Pana should identify the missing detail or refer the decision to a doctor.

![Dated excerpts and an editable visit question on stationery data](docs/answer.png)

[Mobile fixture view](docs/mobile-answer.png) · [Assignment coverage](docs/assignment-matrix.md)

## How answers work

- **Import** — The [importer](backend/ingest.py) matches PDF digests against the [position map](config/anchors.json). SQLite stores the PDFs, extracted pages and passage offsets. The [schema](backend/001.sql) keeps history revisions and links to saved questions.
- **Selection** — FastAPI ranks passages and active notes using vocabulary, dates and context. One CPU-based Qwen process chooses an intent and passage IDs from a short list. The model can distinguish related meanings or miss a relevant source.
- **Verification** — Python follows dated references, checks whether passages support the requested detail and revalidates excerpts and note revisions. The React reader checks the highlighted slice again. The model cannot write clinical claims into the answer.
- **Uncertainty** — A partial answer distinguishes a recorded detail from a missing one. Treatment decisions go to a doctor. An unavailable model leaves document browsing and lists accessible.

See [architecture](docs/architecture.md) and [design decisions](docs/decisions.md) for the request path, safety rules and trade-offs.

## Verification

Stop Pana before running these commands. Run model checks one at a time. The main suite uses temporary fixtures and a deterministic selector. The final three commands use the actual model. Only the last requires the imported documents.

```powershell
$py = ".\.venv\Scripts\python.exe"
& .\.venv\Scripts\ruff.exe check backend tests scripts setup.py start.py
& $py scripts/check.py
& $py -m backend.model
& $py scripts/browser.py --real
& $py scripts/audit_demo.py
```

The Windows suite passed **112 Python tests and 16 frontend tests**, strict TypeScript, a Vite production build, restart and Chrome journeys. Browser testing uses port 8059. The document rehearsal copies the corpus into a temporary notebook. See [testing](docs/testing.md) for coverage, offline checks and optional evaluation tools.

## Measurements

These internal checks use a fixed synthetic corpus. The 30 questions were held out from earlier tests. The regression reused them after a date-filter correction. A subsequent [PDF review](docs/evaluation-review-v2.md) verified an incorrect absence label and rescored saved outputs separately.

| Run | Original key | Retrospective corrected key |
|---|---:|---:|
| Revised Qwen, first attempt | 28/30 | 29/30 |
| Revised lexical search, first attempt | 29/30 | 30/30 |
| Qwen regression | 29/30 | 30/30 |

Qwen showed no overall accuracy advantage over lexical search. The [controlled development repeat](docs/model-comparison.md) on an Intel Core i5-7200U with 8 GB RAM measured **5.08 seconds** median across 17 warm requests. A previous run measured 6.39 seconds with a 14.23-second maximum. These figures include rule-only responses and exclude startup. See the [experiment protocol](docs/model-and-accuracy-experiment.md) and [earlier validation](docs/independent-validation.md) for context.

## Limits and troubleshooting

- This single-user prototype is for synthetic data. It has no login, database encryption or clinical validation. Anyone with local file access can read prior revisions and saved questions. Use no real patient data.
- Only the supplied text-based PDFs have reviewed mappings. Check the original PDF for layout and table context. Trends cover identifiable HbA1c percentage rows. A valid quote can still be incomplete or misunderstood.
- For a failed import, check the original ZIP, pinned parser and position map. Never edit a hash to force a match. For startup problems, stop other instances, check ports and free memory, run `scripts/doctor.py` with the project interpreter and repeat online setup if assets are missing.
- A concurrent edit can return HTTP 409. Copy your draft and reload the latest version before saving again.

## Development and acknowledgments

OpenAI Codex helped implement the frontend, backend, model prompts, scripts and tests, review fixture screenshots, debug failures, measure inference and draft documentation. The supplied Pana kit provided design assets, review tools, the position map and private evaluation materials. The assignment documents and private test packs are excluded from Git.

Pana uses React, FastAPI, SQLite, pypdf, Qwen and llama.cpp. The bundled [DM Sans](frontend/assets/fonts/dm-sans/OFL.txt) and [Fraunces](frontend/assets/fonts/fraunces/OFL.txt) licenses accompany the fonts. [Model sources and license notes](docs/model-comparison.md) cover the default and experimental profiles. Model weights and runtime binaries are downloaded separately.
