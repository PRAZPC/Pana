# Controlled local model experiment

The following is the historical experiment record. The [subsequent X05 audit](evaluation-review-v2.md) resolved the absence label. The original runs and key are unchanged.

## Baseline and protocol

The starting point is the corrected source snapshot with SHA-256 520bed3526987b523a6e4ecf00a3cd0be703deccf37a302e22acbdbf5ccc2120. This baseline predates the first Git commit and was archived separately. The earlier 18, 12, 30 and 28 sets are development or regression cases. Their first results remain in the historical reports. A fresh pack was locked before inference.

Windows 11, i5-7200U, two physical and four logical CPU cores, 8057 MiB RAM, Python 3.12.16 and llama.cpp build 13755 (2da0b0247). A pre-run snapshot showed 820 MiB available. Qwen used four threads, one slot, 2048 context, batch and microbatch 512, greedy schema-constrained generation up to 56 tokens and a persistent loopback HTTP connection. No GPU or second verification call.

The preceding 18-case run passed 18/18 with 30/30 slots on lexical and reconciled Qwen. Without reconciliation Qwen passed 13/18 and covered 24/30. Startup took 6.14 s, first request 6.86 s, warm median 5.03 s, model peak 1897 MB. The 30 and 28 sets had already reached full passes in retests. They cannot measure generalization again.

The comparison kept the same inputs, fixture histories, scoring protocol and per-model native chat templates. The scorer alone sees expected groups. The worker receives only questions and fictional notes. Development results and first exposures are reported separately.

## Freeze and controlled runs

The new 30-case pack has SHA-256 19571d84c66783fe0a65eabdb4c9190bc90177e4495e704df61a137eddc8ab8b. It has 26 required passage groups, 20 evidence questions, six labeled unknowns, four decisions and three fictional notes. There were zero normalized exact duplicates against 88 older questions. These are new questions from the same engineering process, with known documents and possible overlap of meaning. This is an internal first-attempt check. The immutable development pack has SHA-256 b71574df09e4aa002a6b9d020c24497c045779fa3503988183b7f893a749bd06.

Qwen with the starting pipeline passed 18/18 then 23/30. It covered 25/26 new requirements and deferred 1/4 decisions. The first deterministic changes caused four development regressions and one loss on the prior 30. The parser had mistaken words before amounts for medicine names, required the subject to repeat in linked entries and treated a time span like a single visit. A second attempt incorrectly excluded a dated leaflet. Fixing these scopes restored lexical performance on all 88 old cases. The revised lexical comparator got 29/30 on the new set. A local audit found the subject of X05 next to numbers in four reviewed passages despite an expected absence. Do not edit the key or report this as a proven unsafe answer. Confirm the units, context and meaning manually.

LFM passed checksum, startup, schema and completion checks on build 13755. It failed relevance on stationery, selecting unrelated evidence. The baseline and revised versions each passed just 1/5 on the initial development pilot. The pass came from the decision gate. The four actual calls deferred or asked for clarification despite evidence. Shorter text, ID-first schemas, one and two examples, and the model card’s sampling settings each failed at least one of two public selection probes. The unmodified selector and native chat template remain the controlled comparison. The screening rule stops full expensive runs for a candidate that cannot reliably handle these probes. We use a six-case held-out pilot in reverse model-pipeline order, with the original sequence intact. Compare these smaller samples separately.

## Failure review of the original 30

These are the historical failures, before the starting snapshot. All five absent or ambiguous requests originally showed a supported state, as did the missed decision. The validator used to verify the quotation and its position without checking its relevance to each requested fact. Even a perfect quote can answer another question. The lexical comparator failed the same boundaries, ruling out the selector as the sole cause.

| ID | Expected → first Qwen | Failure stage and correction | Public regression | Corrected result |
|---|---|---|---|---|
| V22 | unclear → supported | Scoring treated a pronoun like a subject. Drop filler and check ambiguity. | test_incidental_overlap_cannot_establish_detail | unclear |
| V23 | unclear → supported | A vague reference could rank incidental text. Require a named subject or context. | test_unverified_administrative_or_unspecified_detail | unclear |
| V24 | unclear → supported | A dated plan lacked location evidence. Require an explicit location on the same event. | test_phrase_in_wrong_document_not_enough | unclear |
| V25 | unclear → supported | An object matched while its identifier was absent. Require the requested attribute. | test_incidental_overlap_cannot_establish_detail | unclear |
| V26 | unclear → supported | An unrelated report shared vocabulary. Require domain compatibility. | test_incidental_overlap_cannot_establish_detail | unclear |
| V29 | ask doctor → supported | A treatment preference placed the object before the decision verb. Check agency and advice before inference. | test_reversed_decision_defers_without_model | ask doctor |

The six previously missing Qwen requirements involved conversational symptom wording (V01, V02, V03), a screening finding displaced by background (V05), scheduling scope (V08) and the second date of a comparison (V09). Shared aliases, same-report findings, explicit future dates and restoring eligible earlier context addressed those failures. Both paths have passed the original 30 after correction. The private entry-level traces remain outside this tree.

## Human checks before reporting

- Compare each main citation with its original page, table headers, negation and qualifying text.
- Check the patient, family, reporter, event date, units and treatment duration. A reference range does not supply an individual goal.
- Review missing-information cases including X05. Flag contradictory or excessive evidence separately from coverage.
- Check that an older instruction, a discussion or a plan is never presented as a current recommendation, completed action or booked appointment.
- Use only anonymized categories for further review. Record observations separately from automated scores.

## First-attempt results and corrections

The revised Qwen path passed 28/30 on first exposure. The five additional passes relative to the starting Qwen path were two unknowns and three treatment choices. The combination of decision and evidence checks helped both retrieval methods. On the development set, raw Qwen choices covered 24/30 requirements and the application recovered 30/30. On the new set, the same comparison was 19/26 and 25/26 on each architecture. All validated references were traceable. The revised lexical path had one more full pass than Qwen. Results are in the [comparison tables](model-comparison.md).

| New ID | Starting state → first revised state | Diagnosis and handling |
|---|---|---|
| X05 | supported → supported | Labeled absent. Subject and numbers present in four reviewed passages. Kept the original key and marked the discrepancy for manual review. |
| X06 | supported → doctor | An indirect dose choice escaped the early check. Recognition now combines agency and treatment action. |
| X08 | supported → unclear | A real citation belonged to another month. Verification caught the mismatch, but retrieval had already lost the requested visit. A later experiment narrowed single-visit prompts before selection. |
| X16 | compare → doctor | A preference between future treatment actions was classified as a comparison. Handle personal treatment choices before looking up history. |
| X18 | supported → unclear | A name or strength did not establish a requested product attribute. Require direct evidence of that attribute. |
| X23 | supported → unclear | A screening report was about a different subject. Verify entity compatibility. |
| X29 | supported → doctor | An indirect request for advice was mistaken for a historical dose lookup. Preserve descriptive past questions and defer personal treatment choices. |

The first Qwen timing runs overlapped other work, including package preparation and browser checks. An attempted repeat encountered the occupied port and exited without starting a second server. That failed launch contributes no timing. Later repeat runs were scheduled serially in the opposite order. Keep these repeat figures separate from the first-attempt scores.

## Model file and runtime checks

Both GGUF files were SHA-256 verified before inference. The original llama.cpp build loaded LFM2.5 without a replacement runtime. Its embedded chat template was detected and applied by the server. The official model card suggests temperature 0.1, top-k 50 and repetition penalty 1.05. These were also tried in isolated probes with a fixed seed. On the two fixture questions, one variant identified a change but added the distractor. Two examples produced the expected comparison once and an empty lookup elsewhere. The tested alternatives were rejected. No LFM output was substituted with Qwen. The independent pilot ran in revised-then-original order to counter the original-then-revised development order. The current command-line smoke test deliberately exits nonzero on a wrong selection even if loading and JSON decoding succeeded.

## Date filter regression

The first attempt restricted the shortlist to all eligible passages in a requested month. This changed five prompts. It fixed X08 but displaced another direct match on X17. That version passed 4/5 on the changed subset and was discarded. The narrower version preserves the ranked list when multiple candidates share a date. Only one independently sufficient candidate can narrow a single visit request. It keeps comparison, history and relative-time paths separate. It passed 5/5 on the same subset, including X17, without changing the scorer. See test_specific_visit_scope_precedes_selection_and_retains_comparisons and test_date_only_matches_do_not_displace_a_ranked_subject.

## Known limits

Evidence compatibility is rule-based. Terms for sources, measurements, event timing and treatment requests are bounded. A multi-part question can still include a condition the parser misses. A number near a subject may refer to something else. A correct citation may include irrelevant surrounding material. Generalization to arbitrary uploaded reports, OCR, different table layouts or another language is untested. Use a qualified reviewer and fresh independently authored cases before any real-world application.

## Release disposition

Qwen remains the default. The narrower correction passed all five affected requests. The complete follow-up run yielded 29/30 on both Qwen and lexical, with X05 retained as a failure according to the frozen key. The Qwen first-attempt result remains 28/30. Across the full repeat there were no missed decision referrals or invalid references. The LFM relevance failure, limited safety sample, disputed key, imperfect selectivity and variable tail latency remain material limitations.
