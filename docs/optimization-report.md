# Optimization and release evidence

These measurements describe the optimization release. For the subsequent 30-question first assessment and corrected paths, see [independent validation](independent-validation.md).

## Baseline protocol

Before editing the application I compared the original ZIP to the working files byte for byte. All 79 matched. Work ran on the existing Windows 11 Pro laptop with the i5-7200U, Python 3.12, Qwen2.5-1.5B-Instruct Q4_K_M and llama.cpp b13755. The initial import audit found ten PDFs, ten pages and 53 verified anchors, zero extraction errors, duplicates or invalid mappings. The unchanged production build, restart and fixture browser checks passed alongside 35 backend and four frontend tests.

The same scoring function grades minimum source slots, kinds, states and literal quotes. A separate worker sees questions alone. The original pack is a development regression benchmark because prior evaluations informed engineering. Source presence is necessary but does not prove relevance or appropriate clinical interpretation.

I froze 12 new assessment prompts before changing the implementation, with a SHA-256 of 6639784f08829c77e42d502d6489afe271e25f4a5ac70784fe0cd10b9e00795c. These are independently authored paraphrases, including absent facts and decision requests. They were withheld from tuning, though their author also worked on the implementation. They are a small generalization check, not an independent clinical study.

## Before implementation changes

The original recorded run was 16/18 lexical, 15/18 model, each 29 of 30 slots. First and warm request times were 27.41 and 17.16 seconds with a 1,801 MB peak. A fresh trace started in 8.42 s and took 16.25 s for question one. I lost the end of that console capture and repeated the run from the preserved release to retain a complete control. The three hypotheses locked before implementation were an early intent veto despite relevant indexed evidence (C10), future preparation retrieving unrelated historical measurements (C12) and duplicated overlapping passages consuming the selection budget before an earlier record (C16). No grade changes.

A separate CPU probe used three different stationery prompts per configuration and one server at a time. For 2, 3 and 4 generation and prompt threads at batch 512, the last two requests averaged 3.74, 3.04 and 2.93 seconds of prompt plus decoding time respectively. Two threads at batch 128 took 3.21 seconds. Each warm request reused 35 prefix tokens. Four threads at 512 also had the fastest first request at 4.02 seconds. This is a small, noisy experiment. I chose that configuration for the full run.

## Development regression results

Each path used the original 18 prompts and unchanged grading. A and B came from the intact control archive. C uses the new prompt and only its selected valid spans. D uses that exact selection and reconciles context. The new lexical comparator applies the revised retrieval rules without inference. All runs start with the same document corpus, one local model at a time and no precomputed answers.

| Measure | Control | Release |
|---|---:|---:|
| Lexical | 16/18 | 18/18 |
| Model with context | 15/18 | 18/18 |
| Required slots, lexical | 29/30 | 30/30 |
| Required slots, model | 29/30 | 30/30 |
| Invalid citations / unmatched quotes, model | 0 / 0 | 0 / 0 |
| Model parse errors / unavailable | 0 / 0 | 0 / 0 |
| Wrong abstentions, model | 1 | 0 |
| Startup including weight check | 7.88 s | 8.08 s |
| First question after startup | 27.80 s | 11.47 s |
| Median of remaining 17 | 17.48 s | 6.91 s |
| Peak llama-server working set | 2,002 MB | 1,901 MB |
| Highest sampled scoring worker RSS | 55 MB | 55 MB |
| pytest / Vitest | 35 / 4 | 55 / 11 |
| Production browser, fixture selector | Pass | Pass |

| Path | Pass | Correct state | All required documents per case | Required slots |
|---|---:|---:|---:|---:|
| A original lexical | 16 | 17 | 14/15 | 29 |
| B original model | 15 | 15 | 14/15 | 29 |
| C revised model, selected evidence only | 13 | 17 | 10/15 | 24 |
| D revised model with context reconciliation | 18 | 18 | 15/15 | 30 |

Reconciliation restored six missing slots and five passes. The revised lexical path tied D. The evidence supports keeping strong sources and explicit links. It does not show that adding Qwen improves average accuracy. The original benchmark first-request timing previously ranged from 12.60 to 27.41 seconds. Timing varies with free memory, disk activity and other work. MB uses decimal units. Windows working sets include shared pages.

## Failure analysis

| ID | Expected and observed behavior | Retrieval, selection and validation | Root cause and regression |
|---|---|---|---|
| C10 | Supported became unclear | Required record was in the pool, shortlist and selection. A clarification veto discarded it before citation validation. | Focus screening retrieval. Recover clarification only for explicit repeat intervals in selected reviewed screening passages and never for a booking or unsupported detail. test_repeat_interval_requires_direct_support. Pass. |
| C12 | Supported became comparison | The planning record was ranked first. A find selection also admitted old test tables. All 11 returned passages could resolve, but the chart changed the answer state. | Future visit wording now narrows the pool before expansion. test_future_visit_not_historical_measurements. Pass. |
| C16 | Unclear or comparison became supported | Qwen included both sources. Validation accepted their identity. A positive status elsewhere overrode a qualified discussion. Lexical selection separately lost an earlier source to overlapping text. | Deduplicate before selection, preserve the related hospital and administration timeline and differentiate discussion from receipt. test_vaccination_context_across_distinct_events. Pass. |

No scoring defect or context overflow was needed to explain these failures. Short previews can miss nuance. The full evidence is used for validation and display. The fixes use source type, language, dates and topic relationships, never benchmark identifiers.

## Request profile

The release made 17 selector calls. Median stage durations in milliseconds were 0.008 normalization, 10.463 policy and database read, 14.342 ranking, 0.555 evidence preview, 6,960.76 selector including local HTTP, 0.051 structured JSON selection parsing, 12.008 reconciliation and live validation, 0.945 response construction. Parsing is inside selector time. Stage medians are independent. The scorer adds a separate live-reference check to reported question time.

llama.cpp reported median prompt evaluation falling from 377 tokens in 11,517 ms to 170 in 4,316 ms. Median generation fell from 34 tokens in 4,814 ms to 15 in 2,175 ms. Median reused prefix tokens changed from 93 to 66. The first request has a fresh process, then the server can reuse matching token prefixes. There is no cached response path. The warm median excluding direct returns was also 6.91 s for selector time alone. The compact first experiment ran at 9.84 s warm but failed the quality gate described in the decisions log.

## Independent wording check

There was no original blind score. The first assessment after tuning was 11/12 lexical, 9/12 with C and 11/12 with D. Required slots were 11/11 for lexical and D, 8/11 for C. All three accepted an unsupported query on an incidental match. There were zero invalid citations, quote mismatches, parser failures, incorrect abstentions or missed decision boundaries. D took 6.96 s first and 3.48 s warm including direct returns. Nine requests called the selector. This result remains the estimate on previously unseen wording.

The independent check became a secondary regression set after the missed case informed a conservative guard. Without a recognized topic, explicit date, own-history request or medication anchor, a single overlap and at least two unmatched terms are weak evidence. This can miss a real subject surrounded by unfamiliar wording. The unchanged secondary regression retest passed 12/12 with D and lexical and 10/12 with C. D had 11/11 required slots, zero false answers, invalid citations or parser failures. This retest is no longer blind. The new bicycle insurance fixture tests the rule without using the assessment question.

## Browser, offline and memory

A real-model browser run caught an omission after a new note. Qwen selected notes alone even though two dated excerpts independently matched the comparison. For a comparison with only note seeds, the release restores one unambiguous reviewed group if at least two dates have two or more matching terms. A separate bottle-cap fixture tests positive and negative cases. In the rerun all three Chrome requests passed. Approximate browser request durations were 4,174, 2,119 and 4,361 ms. Server middleware and serialization beyond the pipeline cost 3.30, 2.58 and 3.33 ms. From response end to DOM insertion took 6.4, 4.9 and 5.7 ms. These are resource timing, Server-Timing and MutationObserver samples on stationery data, not estimates of paint time.

The real journey observed zero external browser attempts. Peak sampled process RSS was 83 MB Python, 1,779 MB llama-server and 604 MB Chrome plus driver. Minimum available memory was 758 MB. Independent peaks must not be added as a simultaneous peak. The document rehearsal sampled zero external connections. See [offline checks](testing.md) for limits and the manual disconnect test.

## Subsequent controlled comparison

The Qwen and LFM trials on the corrected project are recorded separately in [model comparison](model-comparison.md). Historical tuning numbers above remain hardware-specific. Prompt reuse, memory pressure and the number of requests reaching inference all affect wall time. The more recent runs include P90 and P95, a matched pilot, verification overhead and an explicit lexical comparator.
