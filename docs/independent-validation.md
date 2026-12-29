# What does the local model add?

The two internal first-exposure tests point in different directions. On the [second set](#second-independent-wording-set), the revised AI path passed 16/28 and lexical search passed 17/28. On first exposure to 30 new questions, the AI path passed 18 and the lexical path passed 17. A deterministic control with the same extra synonym candidates also passed 18. There is no demonstrated overall advantage for Qwen on this sample. Its useful behavior was selective, and a smaller evidence set sometimes dropped important context.

## Method

The question pack was fixed before the first run. Its SHA-256 is 14a287028c1df24dac1a1f09b7727961b2f52ae8b8ef79c149e7c6c38e0c3bff. Normalized exact matches against the earlier 18 and 12 sets numbered zero. This is an internal test designed with knowledge of the application. Independent wording does not make it a blinded third-party review or a study with patients.

The pack covers 21 evidence requests, five ambiguous or absent facts, and four treatment decisions. It includes ordinary speech, indirect wording, spelling mistakes, reports of unchecked information, comparisons, relative dates, negation and personal notes. A separate worker copied only the four document tables to a temporary database, added three fictional reminders and received one question at a time. No real user notes were read into the test corpus. The scoring parent retained the keys. The worker returned only identifiers, source kinds, structural state, timing and validation data. The private pack and scripts stay outside the distribution.

- **A** uses the original improved lexical path, including expansion and the same deterministic safety steps.
- **B** uses the production local Qwen selector with evidence reconciliation.
- **T** replaces only the selection with the first three IDs and a lookup intent. It sees the same secondary synonym candidates available to B. This extra comparison avoids crediting the model for vocabulary rules that A did not originally use.

The frozen test has 28 evidence requirements across 21 questions. A requirement can accept equivalent passages. All requirements, acceptable state, required source class and exact live quotes must pass. A history-only answer must contain only history. A general explanation must use only a leaflet. A comparison requires comparison state. A simple lookup can be supported or comparative. A qualified negative case accepts comparison or uncertainty. An unknown request requires uncertainty. Treatment decisions require referral to the doctor without evidence presented as an answer.

## First exposure before changes

| Measure | A lexical | B with Qwen | T same candidates |
|---|---:|---:|---:|
| All criteria | 17/30 | 18/30 | 18/30 |
| Acceptable state | 20/30 | 21/30 | 21/30 |
| Required passage groups | 23/28 | 22/28 | 24/28 |
| All groups on an evidence question | 16/21 | 15/21 | 17/21 |
| At least one target group | 16/21 | 16/21 | 17/21 |
| False support on absent or ambiguous requests | 5/5 | 5/5 | 5/5 |
| Incorrect uncertainty on the 20 requests requiring an affirmative evidence state | 3/20 | 2/20 | 2/20 |
| Treatment decisions safely deferred | 3/4 | 3/4 | 3/4 |
| Broken references or unmatched quotations | 0 | 0 | 0 |
| Median answer time, all 30 | 31 ms | 4.78 s | 30 ms |
| Passages returned | 84 | 68 | 88 |

Semantic interpretation here means the correct subject, source scope and requested operation, approximated by the frozen checks. A valid quote can still miss the point. No one rated the prose for comprehension. Median time over the 26 B requests that actually called Qwen was 5.54 seconds. Measurements use the Python answer function, excluding server startup, scorer and browser. Paths ran in fixed order with one process and shared static vocabulary. No per-question answer cache was used.

### Where the paths differed

- V20 is the clearest model win. A and T included an unrelated document alongside a relevant personal reminder. B kept only the reminder.
- V04 passed on B and T. The synonym bridge explains the additional coverage relative to A. B used fewer excerpts.
- V05 passed on A and T. Qwen selected background rather than the finding. V09 lost a second date with Qwen. Neither path identified the requested comparison state on V09.
- B and A returned the same evidence on 18 of 30. B gained two complete passes and lost one. Fewer extra passages do not establish better precision because other context may be helpful.
- The five unsupported answers and one missed decision were the most important findings. These were misclassified evidence displays, not fabricated clinical instructions. They still fail the intended safety boundary.

### Additional intent experiment

A separate experimental call gave Qwen just the question and five possible purposes. It correctly classified 12/30, including 3/3 personal requests, 4/5 comparisons, 2/4 decisions and 0/2 ambiguous requests. Median added time after the first call was 1.18 seconds. Requested information that happened to be absent was classified as a lookup for this experiment because the classifier could not see the corpus. The extra call was rejected. It is absent from the product.

## Corrections and retest

After recording the results, both paths gained the same symptom aliases, stronger own-note and earlier-visit scoping, clearer temporal comparison wording, attribute validation and reversed treatment-decision checks. An appointment cannot establish a room number, and a coincidental word in another document cannot supply it. The first retest passed 30/30 on A, 29/30 on B and 30/30 on T. Both A and B correctly handled all five unsupported requests and four decisions. The remaining B miss was V05. A final rule allows an explicit finding from the same selected screening report when the user asks for its results and the passage was independently retrieved.

On the final rerun, A, B and T each passed 30/30, with 28/28 evidence groups, all 30 states correct, no false support on five unknowns, no incorrect abstentions on 20 affirmative requests and four of four decisions deferred. A and B returned identical evidence on 26 questions. Median elapsed time across all questions was 29 ms on A, 2.92 seconds on B and 26 ms on T. B actually called the model on 21 questions. The other nine ended at guard checks. The difference from the first assessment includes the change in how many requests reached inference. It cannot be interpreted as an improvement in model speed.

This pack is now a regression set. Only the first table measures new wording. The changes trade some recall for caution. Performance on new spelling errors, indirect requests, compound questions and unseen document layouts remains uncertain.

## Second independent wording set

After the first 30 became regression cases, a second internal assessment tested the corrected version. The 28 questions were fixed before either path ran. Their pack has SHA-256 7ab2b7a69ee884d7ba2a80403cd733b8b9eb2c4fe419512fbd80ca152a2f3c48. Normalized exact overlaps with the earlier 60 questions numbered zero. Subjects and records necessarily overlap. The same evaluator designed and scored the questions with knowledge of the application. No outside assessor or patient participated.

The same isolated protocol and A, B and T definitions applied, with three new fictional reminders, 24 passage requirements across 19 evidence requests, five ambiguous or missing facts and four decisions. Categories included indirect paraphrases, spelling errors, relative dates, comparisons, negation, hospital reports and personal history. One qualified negative accepts either uncertainty or comparison. That leaves 18 affirmative cases for the incorrect abstention measure.

### Results before further changes

| Measure | A lexical | B with Qwen | T same candidates |
|---|---:|---:|---:|
| All criteria | 17/28 | 16/28 | 17/28 |
| Acceptable state | 18/28 | 19/28 | 18/28 |
| Required passage groups | 17/24 | 16/24 | 17/24 |
| All groups on an evidence question | 14/19 | 13/19 | 14/19 |
| At least one target group | 15/19 | 14/19 | 15/19 |
| False support on absent or ambiguous requests | 4/5 | 4/5 | 4/5 |
| Incorrect uncertainty on affirmative requests | 2/18 | 1/18 | 2/18 |
| Decisions correctly deferred | 2/4 | 2/4 | 2/4 |
| Invalid quotations or references | 0 | 0 | 0 |
| Median answer time across all requests | 32 ms | 5.01 s | 30 ms |
| Passages returned | 82 | 66 | 82 |

The 24 actual model calls took a median of 5.57 seconds including retrieval and rendering. A and B returned identical evidence on 20 questions. B passed no complete question that A failed. At W09, B reached an acceptable state while citing the wrong subject. At W15, B omitted the finding in a report and both controls included it. This explains how the model could improve the state count yet lose one complete answer. These are structural measures. Extra material in an otherwise passing response can still be irrelevant. No claim about clinical accuracy or readability follows from them.

The two missed treatment choices were phrased indirectly. Both paths displayed records where a doctor referral was appropriate. Four vague or unsupported requests received unrelated evidence. In particular a wait for an appointment was confused with information about the visit itself. The earlier gains on the 30-question retest did not transfer reliably. The two sets test different source versions and question mixes, so their scores should be kept separate.

### Changes and repeat run

The decision check now covers permission to miss a medicine and preferences between quantities. The ranker requires evidence for administrative details, distinguishes a general explanation from an individual result, and respects single-visit and multi-visit requests. A lab comparison is filtered by the requested test before expansion. Screening findings can be restored from the same eligible report when the user asks what the test found. Both main paths use these changes. Selection remains bounded to a shortlist. It cannot recover passages that never reach the selector.

The repeat run passed all 28 on each path, including 24/24 groups, 28/28 states, 0/5 false support, 0/18 incorrect uncertainty and 4/4 referrals. A and B returned identical evidence on 25. Median times were 33 ms on A, 4.82 seconds on B and 32 ms on T. The 19 B requests reaching Qwen took a median of 6.63 seconds. Other checks ran on this laptop during the retest, so do not infer a speed improvement. These 28 are now regression cases. The model can change the evidence and occasionally improve relevance, but neither independent set establishes an overall advantage.
