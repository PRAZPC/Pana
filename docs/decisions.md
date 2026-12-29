# Design decisions

- **One question to take along.** Maya needs to compare papers and remember what to ask later. The same question survives correction of a linked note. This connected flow took priority over reminders, sharing and voice.
- **React, FastAPI and SQLite.** Local fonts and native controls make the interface familiar. Pydantic defines the boundary. SQLite transactions and revision predicates handle two open tabs without a database service.
- **Small, constrained selector.** A single quantized model keeps CPU inference feasible. The model interprets wording and selects source IDs and an intent. Python chooses a question template. Free-form summaries would be harder to check, especially around dose changes and who reported a list. Excerpts sometimes retain clinical language as a result.
- **Position map and weighted scan.** The reviewed map supplies no patient answers. Reading all snippets is inexpensive here. Embeddings and a vector database would introduce more assets and a second indexing lifecycle. Larger collections would need patient isolation, full-text indexing, chunk evaluation and remeasured context limits.
- **Observed problems.** The first chart found two dates because the clinic table used a different header. Resolving the adjacent header produced three distinct points. Removing “paper” as a stop word fixed two fixture failures, including an edit test that had never reached the selector. A browser assertion checked discussion state before the server confirmed it. The test now waits for the persisted update. Overlapping dependency installs produced extraction warnings, so the frontend was rebuilt from a clean npm ci. Windows briefly retained a port during restart, which the restart test now allows time to release.
- **Evaluation feedback.** The first implementation classified every multi-date response as a comparison. An ordinary question may need several dated sources. The updated rule looks for comparative language or a compatible comparison intent. Measurement and remaining limitations are recorded separately.

## Optimization experiments

- The first compact selector used one-letter keys, a 40-token limit and an unlabeled input pair. It got faster but selected a stationery distractor, failed one output validation and scored 15/18 with only 27/30 source slots. I restored named fields and explicit intent guidance, kept short IDs and gave the output 56 tokens. The template is now chosen by code.
- Boosting dates alone promoted unrelated tables. Narrowing the corpus without recomputing document frequency then pushed some valid weights below zero. Compute overlap and frequency over the same pool. Prefer a reviewed group anchored by a name near a strength. Date-only context cannot override that group.
- A blanket vaccine ambiguity rule also suppressed genuine comparisons. Separate administration from discussion and expose both dates. A discussion by itself cannot confirm administration.
- FTS5 and embeddings were deferred. On this small pack ranking costs milliseconds and local token processing costs seconds. One authenticated slot, persistent inference HTTP, shared prefix processing and cached document vocabulary address the observed workload. No response or history cache.
- Browser captures caught a nearly full-height delete confirmation from inherited reader geometry. A fit-content dialog now keeps its explanation and actions together. Keep is the first focused action. The progress line covers only the outstanding request. A staged animation would imply internal events the browser cannot observe.

- The real-model browser journey revealed an answer made entirely of notes after adding a memory. A single unambiguous matching document group can now restore a requested comparison. Explicit own-history requests stay restricted to notes.
- The secondary assessment found a false positive from a lone overlap on an unfamiliar subject. The conservative minimum-overlap guard trades some recall for abstention. Its post-fix score must stay separate from the first assessment.

## Final review

The extra vocabulary control matched Qwen’s 18/30 on new wording. A separate intent-only classifier failed 18 of 30 classifications. I kept the bounded production selector, moved reliable symptom variants into the shared vocabulary and strengthened evidence rules before and after selection. The model can filter context but its accuracy advantage is unproven. The original scores, including misses, are retained in independent-validation.md.

Mobile inspection showed that long passages could push uncertainty and doctor questions several screens down. The limit now comes before the evidence. An expandable passage keeps the whole quote with the column header rather than cutting off a negative statement. The source reader remains directly accessible. A question can be rechecked even after a normal restart. No note or saved question is modified simply by rechecking.

## Model experiment

Retain Qwen2.5-1.5B-Instruct Q4_K_M. LFM2.5-1.2B-Instruct Q4_K_M uses less memory, but it selected unrelated stationery, confused lookups with decisions, and missed most required evidence in the pilot. Both use native chat templates. No runtime migration or second model call was needed. The measured accuracy improvement came from source and decision checks. The revised lexical control still led the full test. A production decision would need more representative examples to justify inference cost.

The corpus is ten pages. Bounded document token and extracted feature caches, source restrictions and live link validation keep the pipeline inspectable. A separate index service, FTS migration and embedding model would add setup and storage work without addressing the observed attribute failures. No generated answer is cached. See [the comparison](model-comparison.md).
