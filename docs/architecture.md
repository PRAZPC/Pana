# Request path and storage

The notebook has three tabs. App.tsx holds unsaved form state and request identity. Ask.tsx renders the composer, dated answer, chart and editable visit question. shared.tsx implements a native dialog and restores focus on Back or Escape. Array.from counts Unicode code points to match Python. The highlighted text is checked again against the page. The PDF is a download by ID. The viewer does not claim geometric highlighting.

## Import

The date and type catalog in backend/ingest.py follows the assignment brief. Files are joined by SHA-256. The ZIP stays in memory, with member, path, size and encryption checks. pypdf default extraction preserves raw lines. The hash input is NFC with whitespace runs replaced by one space. Only display formatting substitutes bullet controls. Inclusive start and exclusive end are offsets into that normalized page.

001.sql uses SQLite user_version. documents stores each immutable PDF once, pages stores its raw and normalized strings and digest, passages stores offsets and optional group. imports records parser and manifest identity. A write transaction covers the complete import. A different manifest is refused against an existing corpus. Generic windows cover unmarked text. The position map is a trusted review artifact. Offsets are checked structurally, but an in-bounds bad human selection still requires visual review.

History uses real UTC creation/update times, an optional event date and increasing revision. The case date is fixed separately. A conditional update and revision append share one immediate transaction. Deletion is a tombstone. A link contains an immutable passage ID or a note ID plus revision. questions stores Maya’s text, optional original prompt and discussion state. A missing live link triggers review. Saving after rechecking replaces links explicitly. No generated conversation log is stored. Saved visit questions can retain an original question to support rechecking.

## Selection

1. POST /api/ask receives one question. No health text goes into query strings. Unsafe decision requests can end before inference.
2. Read a snapshot and revision count. Score token overlap with inverse document frequency over snippets, topic aliases, dates and reviewed context. Reserve space for notes. Leaflets and family context have separate guards. A small secondary synonym check allows a bounded semantic probe where literal hits fail.
3. One authenticated local llama.cpp process receives compact candidates. It has one slot, four CPU threads, temperature zero, 2048 context and 56 generated tokens maximum. A tokenizer budget, timeout, lock, schema and Pydantic validation bound the request. No model tools or generated clinical prose.
4. Expand selected topics conservatively. Follow explicit earlier dates to the visit type, keep the unchecked list intact and retain the later exception. Remove overlapping excerpts. Read a named result row only with its column context. A previous value cannot create another point. Check live evidence before returning. A concurrent edit yields 409. Active screens recheck versions on focus and periodically.
5. schema.Answer carries state, heading, claims with source and quote, sources with type, date, label, page, offsets or revision, uncertainty, suggested_question, trend and optional error code. States are supported, compare, unclear, ask_doctor and unavailable. The timeline displays source excerpts directly. System framing explains limits.

The scorer alone can bypass reconciliation. Production uses up to four distinct ranked excerpts and reserves an additional place for a matching note. A named strength can restrict the pool to a reviewed treatment group. Recognized planning language prioritizes follow-up over old test tables. Previews are short and centered on a qualifier or term. Only the complete live span can be cited. An unsupported decision stays unsupported. A clarification can be recovered only with selected direct evidence of a requested screening interval. A discussion and administration on a timeline are different events.

The browser can abandon a request. An AbortController and request number prevent late UI replacement. A disconnect cancels the pending loopback request. Model work may take a moment to stop. The process caches document terms and extracted features. It does not cache answers or personal notes. SQLite already indexes document IDs, page pairs, passage IDs, note IDs, revision pairs and question links. The small corpus still needs a full ranking scan. The Visit list groups links in a single read.

## Runtime

start.py checks assets and ports and serves the built frontend from FastAPI. The app rejects foreign hosts and origins, sets no-store and a restrictive content security policy and disables access logging and WebSockets. The model HTTP client ignores proxies and redirects. Only setup.py needs the network. Local process separation and same-origin checks do not protect against malicious software on the laptop.

## Final validation changes

The revised ranker shares symptom vocabulary between both evaluation branches. It limits searches for an attribute to passages mentioning that attribute, separates requests for personal reminders and uses an explicit future date for scheduling when available. The clinical subject must still be supported. A simple synonym is insufficient evidence for a requested location or identifier. These checks cover common patterns only.

The answer can include a short deterministic explanation. A follow-up date comes directly from a validated dated span. A chart may expose a separate reading aid from a verified general leaflet. This optional guide is excluded from personal measurements and cannot establish a diagnosis or goal. The browser displays the limits before the chronology. Long passages are folded as a whole with their table context. Each source button opens the verified page even if its quotation is folded. Rechecking a saved question reruns the original wording and restores the saved draft. If the recheck returns no evidence, the UI will not clear the old links.

## Model profiles and evidence sufficiency

backend/model_config.py pins the GGUF filename, source, digest, quantization, runtime and generation limits. PANA_MODEL is read at process startup. The existing server applies the model’s own embedded chat template. The schema permits one intent and only the supplied IDs. Python rejects unknown IDs, duplicates, truncated JSON and other malformed responses. The browser path uses a persistent async loopback client. A disconnected browser cancels its pending HTTP request and releases the single selector lock. The CLI uses a persistent synchronous client with the same payload. Neither path initiates another selection to verify an answer.

backend/sufficiency.py interprets a question before ranking. A Request records attributes, subjects, dates, source scope, comparison and decision cues. A single explicit visit month can narrow the pool before selection. Ranges, plans and historical comparisons retain context. The full Source carries dates, labels, table context, quoted text, page offsets and the personal revision. A Fact adds matched quantities with their units, negation, possible medicine names and reporting qualifiers. Bounded caches reuse immutable document features. Personal notes are processed without a shared text cache.

After reconciliation, answer rechecks the epoch and live citations. verify tests the full passages for the requested facts. A dated plan can lack a time. A strength can lack a frequency. A separate medicine in another clause cannot establish the requested schedule. A personal target requires an explicit qualified value. A possible cause is insufficient to confirm causation. A partial response maps to unclear with an additive partial flag, related entries, an explanation of the gap and an editable question. Ambiguity also maps to unclear. Medical decisions and unavailable inference retain distinct states. Unrecognized entities, clauses, tables, dates or medical language can still defeat these patterns. No general diagnostic capability is implied.
