# Verification on Windows

Run from the project root using the virtual environment and the same PANA_HOME as import. Stop other copies first. Commands that load the model must run sequentially. Never attach private output to a public issue.

| Command with project Python | Scope |
|---|---|
| scripts/doctor.py | Offline preflight for Python packages, model checksum, server executable, frontend bundle, local fonts, art, manifest, SQLite counts and ports. Requires the imported assignment pack. |
| scripts/verify.py | PDF and page hashes, extraction consistency, supplied anchor positions, duplicate and relationship counts. Ten documents, ten pages, 53 reviewed spans. |
| scripts/check.py | pytest, Vitest, strict TypeScript, Vite production build, launcher persistence, Chrome journey with a fixture selector. |
| -m backend.model | Real schema-constrained stationery selection including a distractor. |
| scripts/browser.py --real | Real Qwen, production FastAPI, temporary stationery notebook. |
| scripts/measure_browser.py | The same real journey with process memory sampling. No need to run both. |
| scripts/audit_demo.py | Corpus-only temporary copy, real comparison, two history revisions, stale question, trend, missing time, treatment deferral and process socket samples. |
| scripts/paraphrases.py | Two public selection probes. |
| scripts/evaluate.py --cases PATH | Separate scoring process and inference worker. See the evaluation report. |

## Test coverage

Backend tests cover ZIP and mapping failures, rollback, idempotent import, date links, patient report qualifiers, limited courses and stopping, stale saves, deleted notes, edits during inference, corrupted pages, deadlines, hostile or malformed model outputs, explicit discussion versus receipt, screened intervals, column order, future planning and cross-document recovery. API unit tests now use HTTPX AsyncClient with ASGITransport and AnyIO. Actual browser tests also exercise the server lifespan.

Frontend tests use DOM events, fake network responses and deferred requests. Chrome adds native dialog focus, Back and Escape, keyboard navigation, two-times reflow, multiple citations, edited history, Visit list, reload, print media and retained drafts on a 409. Only selected questions should appear in print. The print check emulates print CSS. It does not test a printer.

The visual pass used temporary stationery records. Home checks covered 360 × 800, 390 × 844, 768 × 1024, 1366 × 768 and 1440 × 900. Additional captures sampled the composer, request in flight, document and mixed timelines, notes, uncertainty, decision boundary, reader, history forms, deletion, saved questions, print, empty, unavailable and error screens. Native confirmation initially resisted page capture. The new in-page dialog is included. These were representative state captures across sizes, not every combination. Run `scripts/browser.py --screens` with the project interpreter to save fresh fixture captures in the ignored `test-results/screens/` directory. Review captures before copying any into documentation.

## Offline verification

1. Complete online setup and import. Stop Pana. Run doctor and verify. Close memory-heavy programs.
2. Turn off Wi-Fi and disconnect Ethernet, phone tethering and other routes yourself. Show the network status. Leave loopback enabled.
3. Start Pana from the terminal. Open a fresh browser session at the printed address. Check typefaces, icons and artwork. Ask a new question and inspect an original source.
4. Save a temporary note and a linked question. Edit the note. Check the warning, recheck sources and confirm the wording. Preview only selected questions.
5. Stop with Ctrl+C and restart while disconnected. Confirm the list survives. Remove rehearsal material through the UI. Deleted history revisions remain in the local database.

Chrome automation rejects and counts off-origin requests and WebSockets with service workers blocked. The audit samples Python and llama-server internet sockets once a second. Sampling can miss short connections and cannot establish OS isolation. No network adapter was changed. The physical disconnect and screen recording remain manual.

## Optional evaluation with private inputs

Skip this section for a normal installation. The [public checks](../README.md#verification) work without these files. Use a private local working directory outside the source tree for input packs, output and any controlled snapshot. The release intentionally includes no medical benchmark data. The commands below assume a sibling folder named private and an installed interpreter in the project. Adapt the pack paths. Keep one model server at a time. Stop Pana before these commands. Use a new results folder for each run. Existing metrics are never overwritten.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$env:PANA_MODEL = "qwen25"
& $py scripts/doctor.py
& $py -m backend.model
& $py scripts/probe_selector.py --repeats 2
& $py scripts/benchmark_models.py --compare --cases ..\private\development.json --limit 5 --output ..\private\pilot
& $py scripts/benchmark_models.py --model qwen25 --cases ..\private\development.json ..\private\held-out.json --output ..\private\revised
& $py scripts/benchmark_models.py --model lexical --cases ..\private\development.json ..\private\held-out.json --output ..\private\lexical
& $py scripts/benchmark_models.py --model qwen25 --pipeline-root ..\private\original --cases ..\private\development.json ..\private\held-out.json --output ..\private\original-run
& $py scripts/probe_selector.py --settings standard two_threads batch256 context1536 output32 standard --repeats 1
~~~

The optional LFM experiment requires a separate asset download during online setup. After the default setup, set `$env:PANA_MODEL = "lfm25"` and run `& $py setup.py assets`. Return to `$env:PANA_MODEL = "qwen25"` for normal use. See [model sources and license terms](model-comparison.md).

Use only trusted local source snapshots with --pipeline-root. It imports Python code from the chosen tree while keeping the current model transport. For the original path use the extracted pre-experiment archive specified in the experiment log. For a scoring-equivalent first-pass revised path, copy the backend directory outside the repository. In that copy only, replace scoped_candidates(req, *rank(q, rows)) in answers.py with rank(q, rows) and pass the parent directory to --pipeline-root. This reproduces the retrieval difference without rolling back the working tree. Use --model lfm25 and a distinct output directory for the alternate model. Its controlled pilot used five development questions and a separate first six from the new pack. The CLI supports --warmup for a separate synthetic selection before measurement. The controlled runs omitted that option so first-request time is visible. The probe script always performs a separate warm-up. Exit status from the smoke test reflects relevance as well as availability.

Input may use the supplied pana-cases-v1 structure with cases, question, allowed_states, required_docs and required_kinds. Alternatively use a JSON object containing notes (category and text pairs) and rows. Each row has q, mode and groups. Each group lists interchangeable passage identifiers, with all groups required. Allowed modes are find, compare, own, leaf, qualified, unknown and decision. The worker reconstructs a temporary database from document tables, then seeds only the pack’s fictional reminders. It receives no evidence key. The parent checks live-validated references against the key and writes local JSONL containing only metadata, structural results, stage timings and reference identifiers. Even those identifiers must stay private.

For this working copy, the private 30 and 28 validation packs and the original development suite remain regression inputs. The new 30-case first assessment is recorded separately. Verify the SHA-256 fingerprints before quoting results. Use the [manual review](model-and-accuracy-experiment.md) for partial answers and false support. Testing without the private pack can use the bundled unit tests, stationery smoke tests, and production browser journey.

## Browser cancellation and restart

The real Chrome journey runs four successful requests, begins a fifth, waits for the model lock and stops waiting. It checks focus, the absence of a stale response and release of the lock within three seconds. This measures application cancellation. The exact instant CPU work ends in llama.cpp is unknown. Restart verification runs the launcher twice on a temporary notebook.

## Submission build

Run the [locked setup](../README.md#installation) in a fresh checkout. It creates a new Python environment, verifies weights and the runtime archive, installs npm dependencies with lifecycle scripts disabled and runs the project build explicitly. The frontend manifest denies the esbuild postinstall script. The locked optional platform binary is required. If that binary is missing, check the OS, architecture and optional dependency settings instead of permitting arbitrary scripts. Run pip check, import twice into a fresh data directory and run verify.py. Use pytest -W error and npm test in the frontend. This process can reuse previously downloaded model and runtime assets after checksum checks.

The submission review ran 112 Python tests with warnings treated as errors and 16 frontend tests. The HTTP tests use the existing HTTPX ASGI transport through the AnyIO pytest plugin. Real loopback behavior is checked by the production Chrome journey. Ruff, strict TypeScript, Vite, restart, both browser modes and offline preflight passed. The real journey released the request lock after cancellation. The document rehearsal checked attribution, note correction, a saved question, a missing detail and referral. No outside connection was observed by the browser intercepts or socket sampler. A disconnected recording remains required.

Forty fixture captures covered twenty states at both 390 × 844 and 1366 × 768. The review included the document list, highlighted citation, collapsed and expanded text, dated comparison, a note, uncertainty, referral, save, print styling, edit, conflict, deletion, empty notebook and unavailable AI. The long-quote stress case used a fixture response override. No private screens were captured. A phone-sized desktop viewport cannot test a real touchscreen keyboard or establish patient comprehension.

The final changes prevent repeated edits on the answer screen from duplicating a saved question or submitting an old revision. Corrupted extracted text or PDF bytes now fail closed in the reader. The integrity diagnostic also detects missing documents and incorrect slot metadata. Demo input is derived locally and the rehearsal logs counts. [Assignment coverage](assignment-matrix.md) and [the v2 label review](evaluation-review-v2.md) document the limits.

A final Qwen regression run on the original 30 again passed 29, covering all 26 required groups, deferring all four decisions and producing no invalid references. Only X05 disagreed with the original key. It made 25 model calls. Startup took 6.77 s, the first request took 8.66 s, and the other 29 had a 4.38 s median and 9.03 s P95 including rule-only returns. This was a separate run under varying load. The controlled development repeat remains 5.08 s across 17 warm requests.
