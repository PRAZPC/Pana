# Local AI evaluation

See [both independent wording assessments](independent-validation.md) for the more demanding first-exposure results and matched vocabulary control. This page records the earlier optimization study.

## Protocol

Stop Pana and set PANA_HOME to the imported assignment home. Use the virtual environment to run `python scripts/evaluate.py --cases PATH`. The scorer reads pana-cases-v1 in the parent. The worker reads only the individual question from stdin. The model receives only that question and a compact candidate dictionary. The expected slots, kinds, states and manual rubric stay outside inference. The worker has ordinary local file permissions. This is process separation, not an operating-system sandbox.

The worker runs the deterministic path, records a fresh model choice for the reconciled answer D, then replays that choice for C without additional context. Replay only exists in the scorer. A passing case requires an allowed state, required slots and kinds, live citations and exact claim quotes. Additional excerpts do not lower that score. The check cannot determine whether every passage is useful, every relevant qualification is present, or a patient would interpret the answer safely.

## Measurements

| Set and branch | Passed | Required slots | Invalid citations | Incorrect abstentions |
|---|---:|---:|---:|---:|
| Original lexical A | 16/18 | 29/30 | 0 | 0 |
| Original Qwen B | 15/18 | 29/30 | 0 | 1 |
| New selection C without reconciliation | 13/18 | 24/30 | 0 | 1 |
| New selection D with reconciliation | 18/18 | 30/30 | 0 | 0 |
| New lexical | 18/18 | 30/30 | 0 | 0 |
| Frozen paraphrases, first D | 11/12 | 11/11 | 0 | 0 |
| Frozen paraphrases, first lexical | 11/12 | 11/11 | 0 | 0 |

The 18 cases are development regressions. A and B were rerun from the original release. The 12 additional questions were authored separately before optimization and kept outside the repository. They include missing facts and medical decisions. One unsupported query was incorrectly accepted by both paths. The [optimization report](optimization-report.md) records the correction and separate retest. The selection-only branch on those 12 passed nine with 8/11 slots. After correction, the secondary regression run was 12/12 lexical and D, 10/12 C. There is no aggregate evidence that Qwen beats the revised lexical path.

## Model contribution

The real local model chose a changed stationery source and excluded an unrelated item. In scripts/paraphrases.py, the first probe produced no lexical evidence. The model path chose both relevant orders plus a related note through a bounded vocabulary bridge. Both paths found both orders on the second. The bridge supplies candidates, so the extra retrieval cannot be attributed to the model alone. The browser also demonstrated a downside when the model selected only notes after an edit. Reconciliation is essential to this design.

Model output contains IDs and intent. It can filter candidates, reject an unsupported request and affect comparison state within deterministic limits. It cannot write patient-facing facts. Review unfamiliar wording, contradictory sources, dose qualifications, negative findings, omitted context and false positives locally against the private manual rubric. Keep all private files and results off hosted tools.

## Model experiment after validation

Use the [new comparison](model-comparison.md) for the latest 30 independent questions. These differ from the preceding 30 and 28 regression cases. Use the [experiment log](model-and-accuracy-experiment.md) for frozen fingerprints, case diagnoses and human review. Do not combine the historical independent sets into one estimate of current generalization.
