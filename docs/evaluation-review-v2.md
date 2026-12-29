# Evaluation review v2

## X05 and the original key

X05 is an existence question. A single recorded result for the requested test in the specified kind of report is sufficient. No change, target, causal explanation, interpretation or particular visit is requested. The frozen rubric instead asks for uncertainty and contains no required evidence group.

The check used a new temporary database imported from the supplied archive and the pinned position map. Only the test pack's fictional history was added. No personal notebook entered the run. Separately, pdfplumber read the original PDF bytes directly, matched each file by digest and inspected word coordinates independently of Pana's pypdf extraction, ranking and grouping. In two separate reports the requested name starts a table row, the first number aligns with the result header, the unit is on the same row and the other numbers occupy separate columns. This excludes a reference interval or previous column being mistaken for the result. Four indexed mentions alone would have been insufficient.

Both corresponding reviewed spans contain the exact name and aligned value. Both are present in the first revised Qwen answer, the lexical answer and the later Qwen repeat. The unexpanded model choice already included one. A fresh Qwen run produced the same three source IDs as the repeat, a generic records heading, verbatim evidence and no computed trend or explanatory inference. The additional context was unnecessary for the existence check. No unsupported inference was found on X05. The expected absence is a key error. This is a structural adjudication, with no clinical interpretation or independent human assessment.

## Separate rescoring of archived outputs

| Saved run | Original v1 | Review v2 |
|---|---:|---:|
| Revised Qwen on first attempt | 28/30 | 29/30 |
| Revised lexical on first attempt | 29/30 | 30/30 |
| Qwen after date correction, regression | 29/30 | 30/30 |

Keep v1 as the headline. The same scorer first reproduced each archived pass flag. In a separate copy only X05 changes from unknown to lookup with one required group allowing either independently verified report row. Every other question, input, expectation and output is unchanged. V2 has 27 required groups and five absence cases. These are post hoc recalculations of stored results. They add no unseen cases and establish neither general accuracy nor clinical safety. X08 remains a miss on first attempt. The matched pilot and all historical results retain the original key.

- Frozen v1 SHA-256 is 19571d84c66783fe0a65eabdb4c9190bc90177e4495e704df61a137eddc8ab8b.
- Review v2 SHA-256 is 02c37299a53f1f370a59e268b54a4316a29395ba1b726b9095961979fdfe4f4f.

Both keys and record-level traces stay outside the source distribution.

## What can be attributed to Qwen

On v1 the lexical comparator kept all 26 required groups. Qwen retained 25. X08 lost the requested date during selection and the date check correctly withheld the wrong match. No case on this set passed only because Qwen was used. On X12, X15, X17, X21 and X24, both passed and Qwen returned fewer references. For example X24 had one instead of four. Minimum evidence labels cannot establish that every removed passage was irrelevant. The 18 development cases also tied after reconciliation. Qwen alone covered 24/30 development requirements before expansion. The lexical path is much faster and was stronger on the dated lookup. See [the original measurements](model-comparison.md).

### Controlled stationery checks

The production answer function was exercised on a temporary four-record fixture per question. Each item was a distinct topic on the same date, labelled Inventory with the wording “Shop supply” followed by the item. The only matching terms were “shop” and “supply” for every candidate reaching the selector. The same ranker, evidence checks and ordinary top-three lexical path ran unchanged. Reversing insertion order moved each target. There was no model training or prompt change.

| Request after “Which shop supply…” | Four items in initial order | Observed Qwen behavior in both orders |
|---|---|---|
| measures length? | Notebook, pencil, eraser, ruler | Only the ruler, including when ranked fourth |
| cuts paper? | Pencil, ruler, eraser, scissors | Only the scissors, including when ranked fourth |
| is used for writing? | Pen, ruler, stapler, calculator | Only the pen, including when ranked fourth |
| is the adhesive? | Ruler, glue, pen, stapler | Only glue |
| lets me erase mistakes? | Envelopes, eraser, ruler, paper clips | Only the eraser |
| joins loose pages together? | Ruler, calculator, stapler, eraser | Stapler first, calculator after reversal |
| totals the bill? | Ruler, scissors, calculator, stapler | Neither path reached selection. The cost filter blocked the lookup. |
| was it? | Notebook, scissors, calculator, stapler | Returned two then four. Neither path asked for clarification. |

The unchanged lexical comparator returned three items per positive shortlist and omitted a fourth-ranked target. The first five probes demonstrate semantic selection, paraphrase matching and exclusion of distractors on simple objects. They are diagnostic examples, with no medical accuracy implication. The earlier “Which order was it?” probe also failed to clarify. Several one-word overlaps were rejected before inference, and one innocuous request containing “help me” triggered a referral. A writing-tool probe returned all four items. No model-specific ambiguity advantage was established. Vocabulary bridges and the explicit vague-reference check are deterministic.

Pana uses the model for intent and passage selection in the ordinary Ask path. It can choose among equally ranked passages and veto an answer. The rules supply the shortlist, decision gates, live source validation, date reconciliation, uncertainty and wording. The model cannot retrieve an omitted candidate by itself. The evidence supports using these constraints to keep answers inspectable. It does not support a claim of greater overall accuracy.
