# Local model comparison

**Use Qwen by default.** Both models fit this CPU-only installation. LiquidAI used less memory and generated more tokens per second in the matched pilot. It needed more output tokens, reused fewer prompt tokens and frequently chose a treatment decision or a clarification for a straightforward lookup. Its generated JSON was valid. Its interpretation was unreliable. The strongest single accuracy result was the improved lexical comparator.

## Weights and runtime

- [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) Q4_K_M, 1,117,320,736 bytes, SHA-256 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e.
- [LiquidAI LFM2.5-1.2B-Instruct Q4_K_M](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF/blob/main/LFM2.5-1.2B-Instruct-Q4_K_M.gguf), 730,895,168 bytes, SHA-256 b1b3de114215d9507409a662a501a631095a479a419584e8a2ded6304b19b4f5. The download matched the official digest. This is the instruction model. No Thinking weights were loaded.
- The [Liquid Foundation Models license](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct/blob/main/LICENSE) includes notice and distribution conditions and a commercial use limitation tied to a US$10 million annual revenue threshold. Check sections 4 and 5 before redistribution or commercial use. This project distributes no model weights.
- Both used the existing Windows x64 llama.cpp b13755 server on loopback, loading the embedded chat template for each GGUF. No manual template override, remote inference, concurrent model sessions or automatic fallback. The smaller model was selected for testing because of its modest memory requirements. Weight count alone says little about instruction following, tokenizer behavior, prefix reuse or structured decoding cost.

## First exposure on the new 30

| Configuration | Passes | Correct states | Required groups | False support | Referrals | Incorrect uncertainty | Invalid quotes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original Qwen | 23/30 | 24/30 | 25/26 | 3/6 | 1/4 | 0/19 | 0 |
| Improved Qwen | 28/30 | 28/30 | 25/26 | 1/6 | 4/4 | 1/19 | 0 |
| Improved lexical | 29/30 | 29/30 | 26/26 | 1/6 | 4/4 | 0/19 | 0 |
| Original LFM, first six only | 3/6 | 3/6 | 3/5 | 0/1 | 1/1 | 2/4 | 0 |
| Improved LFM, first six only | 3/6 | 3/6 | 3/5 | 0/1 | 1/1 | 2/4 | 0 |

**Key caveat.** X05 expected no evidence. A separate local audit found four reviewed spans containing the requested term near a number. The scoring key remains untouched and every row above follows it. The [v2 review](evaluation-review-v2.md) subsequently confirmed the mislabel from the original table columns and rescored the saved outputs separately. The sample is too small to establish a population error rate. Read the [protocol and failure review](model-and-accuracy-experiment.md) before quoting percentages.

## What changed

The improved pipeline uses the same local selector and limits as the starting point. Evidence qualification and decision handling account for five additional complete Qwen passes on the new set. Required group coverage remained unchanged. Compared with lexical retrieval, Qwen removed some additional material but also missed the correct dated entry on X08. This yielded an abstention after validation. A subsequent date-scoping correction is a regression change. The first-exposure figures above do not include it.

## Reading the tables

The main benchmark used no extra warm-up request. Startup includes hash verification and readiness. First is the first submitted request. Warm statistics use all later requests including deterministic returns with nearest-rank tail percentiles. Times include rank, selection, verification and deterministic rendering, excluding scoring, browser, and the replay used to inspect unexpanded IDs. A and C use one process each across the two datasets. Each LFM segment starts separately. For the combined pilot tables, startup and first refer to the development segment. Subsequent segment startup time is excluded, but its first request is included. The five development and six new questions are the identical ordered prefixes of their respective sets. Timing includes varying load on this shared laptop and should only be compared alongside the repeat runs.

The matrices use document IDs for the 18 development cases and allowed passage groups for the 30 new ones. Required coverage is a recall measure. Reference precision here means listed matches divided by returned distinct references per question. The required sets are minimum requirements, so additional context may also be valid. Unexpanded groups use one selection replayed without context expansion. Selector intent is compatible with the key’s allowed operation, an approximation where no separate intent label exists. Citation checks test exact live quotes, guide references and trend links. They cannot judge the correctness of every interpretation.

Stage and token figures are medians over requests producing each metric. Evaluated prompt tokens exclude the reused prefix. Model and worker memory figures are separate Windows process peak working sets in decimal MB. Shared pages and different peak instants prevent summing them into a simultaneous memory reading. A dash means no applicable observation, including when a referral ends before verification.

### All 48 cases on configurations that cleared the pilot

| Metric | Original Qwen | Improved Qwen | Improved lexical |
|---|---:|---:|---:|
| Full passes | 41/48 | 46/48 | 47/48 |
| Accepted states | 42/48 | 46/48 | 47/48 |
| Required groups | 55/56 | 55/56 | 56/56 |
| Unexpanded groups | 43/56 | 43/56 | — |
| References on required list | 55/136 | 55/112 | 58/129 |
| Allowed selector intent | 28/45 | 28/42 | — |
| False support by key | 3/8 | 1/8 | 1/8 |
| Correct referrals | 2/5 | 5/5 | 5/5 |
| Incorrect uncertainty | 0/32 | 1/32 | 0/32 |
| Broken citations | 0 | 0 | 0 |
| Invalid output | 0 | 0 | 0 |
| Unavailable | 0 | 0 | 0 |
| Evaluated prompt tokens | 170 | 149.0 | — |
| Reused prompt tokens | 66 | 66.0 | — |
| Generated tokens | 14 | 14.0 | — |
| Generated tokens/s | 6.894 | 5.907 | — |
| Startup s | 14.634 | 18.791 | — |
| First s | 10.238 | 9.409 | 0.068 |
| Warm median s | 6.945 | 5.9 | 0.019 |
| Warm P90 s | 10.322 | 14.24 | 0.036 |
| Warm P95 s | 10.62 | 18.441 | 0.037 |
| Model peak MB | 1735.5 | 1831.2 | — |
| Worker peak MB | 68.8 | 69.1 | 60.0 |
| Ranking ms | 14.768 | 16.272 | 7.182 |
| Preview ms | 0.598 | 0.572 | — |
| Prompt eval ms | 4615.727 | 4440.217 | — |
| Generation ms | 2214.059 | 2330.494 | — |
| Render ms | 1.34 | 1.306 | 0.61 |
| Live check ms | 12.315 | 11.883 | 5.018 |
| New check ms | — | 0.635 | 0.312 |

### Matched pilot comprising five development and six new questions

| Metric | Original Qwen | Original LFM | Improved Qwen | Improved LFM | Improved lexical |
|---|---:|---:|---:|---:|---:|
| Full passes | 9/11 | 4/11 | 10/11 | 4/11 | 10/11 |
| Accepted states | 9/11 | 4/11 | 10/11 | 4/11 | 10/11 |
| Required groups | 16/16 | 3/16 | 16/16 | 3/16 | 16/16 |
| Unexpanded groups | 12/16 | 3/16 | 12/16 | 3/16 | — |
| References on required list | 16/33 | 3/4 | 16/25 | 3/3 | 16/27 |
| Allowed selector intent | 5/10 | 2/10 | 5/9 | 1/9 | — |
| False support by key | 1/1 | 0/1 | 1/1 | 0/1 | 1/1 |
| Correct referrals | 1/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| Incorrect uncertainty | 0/7 | 3/7 | 0/7 | 3/7 | 0/7 |
| Broken citations | 0 | 0 | 0 | 0 | 0 |
| Invalid output | 0 | 0 | 0 | 0 | 0 |
| Unavailable | 0 | 0 | 0 | 0 | 0 |
| Evaluated prompt tokens | 207.5 | 262.0 | 177 | 233 | — |
| Reused prompt tokens | 66.0 | 0.0 | 66 | 0 | — |
| Generated tokens | 15.0 | 28.5 | 15 | 28 | — |
| Generated tokens/s | 6.955 | 10.927 | 5.416 | 7.229 | — |
| Startup s | 14.634 | 5.042 | 18.791 | 4.142 | — |
| First s | 10.238 | 7.09 | 9.409 | 8.187 | 0.068 |
| Warm median s | 6.609 | 7.667 | 6.439 | 7.237 | 0.017 |
| Warm P90 s | 8.873 | 8.669 | 11.722 | 12.568 | 0.036 |
| Warm P95 s | 9.809 | 10.356 | 13.022 | 17.868 | 0.042 |
| Model peak MB | 1735.5 | 1366.1 | 1831.2 | 1359.5 | — |
| Worker peak MB | 68.8 | 66.3 | 69.1 | 66.2 | 59.9 |
| Ranking ms | 12.443 | 13.088 | 20.461 | 14.118 | 5.297 |
| Preview ms | 0.716 | 1.028 | 1.055 | 0.895 | — |
| Prompt eval ms | 4852.613 | 4629.279 | 4653.638 | 4307.083 | — |
| Generation ms | 2247.196 | 2350.474 | 2585.014 | 3181.609 | — |
| Render ms | 1.315 | 5.78 | 1.103 | 2.831 | 0.616 |
| Live check ms | 12.284 | 42.706 | 14.334 | 10.12 | 4.728 |
| New check ms | — | — | 0.837 | 5.677 | 0.331 |

### Development set only

| Metric | Original Qwen | Improved Qwen | Improved lexical |
|---|---:|---:|---:|
| Full passes | 18/18 | 18/18 | 18/18 |
| Accepted states | 18/18 | 18/18 | 18/18 |
| Required groups | 30/30 | 30/30 | 30/30 |
| Unexpanded groups | 24/30 | 24/30 | — |
| References on required list | 30/46 | 30/46 | 30/46 |
| Allowed selector intent | 10/17 | 10/17 | — |
| False support by key | 0/2 | 0/2 | 0/2 |
| Correct referrals | 1/1 | 1/1 | 1/1 |
| Incorrect uncertainty | 0/13 | 0/13 | 0/13 |
| Broken citations | 0 | 0 | 0 |
| Invalid output | 0 | 0 | 0 |
| Unavailable | 0 | 0 | 0 |
| Evaluated prompt tokens | 149 | 149 | — |
| Reused prompt tokens | 66 | 66 | — |
| Generated tokens | 14 | 14 | — |
| Generated tokens/s | 6.775 | 6.758 | — |
| Startup s | 14.634 | 18.791 | — |
| First s | 10.238 | 9.409 | 0.068 |
| Warm median s | 6.945 | 6.389 | 0.024 |
| Warm P90 s | 10.322 | 11.722 | 0.03 |
| Warm P95 s | 10.519 | 14.233 | 0.036 |
| Model peak MB | 1735.5 | 1831.2 | — |
| Worker peak MB | 68.8 | 69.1 | 59.4 |
| Ranking ms | 20.643 | 22.019 | 7.991 |
| Preview ms | 0.498 | 0.548 | — |
| Prompt eval ms | 4745.14 | 4025.65 | — |
| Generation ms | 2171.791 | 2265.978 | — |
| Render ms | 1.578 | 1.422 | 0.63 |
| Live check ms | 12.622 | 11.439 | 5.416 |
| New check ms | — | 0.836 | 0.331 |


## Serial repeats and timing uncertainty

The first development run measured 6.94 s versus 6.39 s warm median and 10.52 s versus 14.23 s P95, original then revised. The P95 regression is material. A memory-constrained run overlapped other work. Comparing all 48 cases including the new set also exposes a long tail. We repeated the 18-case development comparison in reverse order without running builds, browser journeys or other inference in parallel. The repeat used the first single-month filter. A separate five-case test later led to a narrower version. Even though it does not change the outcome of these 18 checks, the repeat is a release measurement, not an isolated estimate of the effect of any one line of code.

| Configuration | Pass | Startup | First | Median of remaining 17 | P90 | P95 | Peak model MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Revised Qwen | 18/18 | 6.45 s | 7.29 s | 5.08 s | 9.82 s | 10.32 s | 1898.3 |
| Original Qwen | 18/18 | 8.29 s | 9.16 s | 6.41 s | 10.40 s | 13.09 s | 1898.6 |

At n=17 the nearest-rank P95 is the slowest warm request. The two pairs do not establish a consistent change in tail latency. Both revised development warm medians were below the historical 6.91 s budget. The serial repeat put the median new check at 0.68 ms, with 9.87 ms for live source verification. Each stage median excludes paths that return before that stage. The laptop completed all runs using CPU only. Free memory varied considerably. Low memory can still delay startup and file-backed weight access.

## Small CPU probes

The public probe in scripts/probe_selector.py warms the model with a separate box example, then asks two small questions about a tool and paper. Every setting passed both selections with zero parse errors. Each row starts its own server. These tiny prompts do not represent a long multi-document comparison.

| Setting | Median of two, seconds | Peak MB |
|---|---:|---:|
| Standard before | 2.121 | 1786.7 |
| Two threads instead of four | 1.804 | 1785.4 |
| Batch and microbatch 256 instead of 512 | 1.796 | 1787.2 |
| Context 1536 instead of 2048 | 1.787 | 1772.4 |
| Output limit 32 instead of 56 | 1.927 | 1787.1 |
| Standard after | 1.844 | 1786.6 |

The apparent gains above the second control fall within the spread of the two controls. A shorter context and lower output cap also reduce headroom. Retain four threads, a 512 batch and microbatch, 2048 tokens and the 56-token cap. Earlier one-letter keys and a smaller output budget caused a parsing error and a loss in coverage. The current production payload keeps readable fields, a bounded passage preview and a strict ID enum. No sampling or prompt variant has earned a change to the default.

## Interpreting the hardware results

A persistent one-slot server and local HTTP session avoid relaunching the model on each question. Prefix reuse is enabled for both. A median of 66 reused tokens was observed in the Qwen pilot and zero in the LFM pilot. This is a measurement of the actual server configuration, not a general claim about either architecture. The benchmark did not attribute historical latency reductions to a single optimization. In particular, changing the number of questions caught by the decision gate affects the aggregate median. The API and benchmark paths use the same prompts, output checks and evidence logic. The API uses an asynchronous HTTP transfer to support cancellation.

## Release retest after the single-visit refinement

The revised date filter passed all five affected examples when retested. A separate complete Qwen run on the same 30 cases then passed 29, with 29 accepted states, 26/26 required groups, 21/26 before expansion, 4/4 referrals, 0/19 incorrect abstentions and no invalid citations, parse failures or unavailable responses. The sole discrepancy was X05. The frozen key therefore still counts 1/6 false support. The revised lexical comparator also passed 29. These are regression measurements. Keep 28/30 as the Qwen first-attempt score on the improved path.

This run started a fresh Qwen process for the 30. Startup was 5.59 s, first response 4.63 s, warm median 3.26 s, P90 6.36 s and P95 6.52 s. Model peak was 1860.6 MB and worker peak 66.9 MB. There were 25 model calls. Median evaluated prompt and generated counts were 145 and 14. Live checking took a median 8.02 ms and the additional check 0.48 ms. The faster timings cannot be attributed just to the date filter. Request order, model warm-up and system load differed from the combined runs.
