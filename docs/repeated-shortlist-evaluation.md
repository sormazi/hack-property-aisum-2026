# Repeated fixed-pool shortlist evaluation — November 9, 2026

**Decision: nothing enabled or deployed. Existing search stays the default.**
Neural top-2 is promising in this limited case, but a failed third repetition and
inconsistent verifier judgments prevent a release claim. Top-3 did not improve
human-approved coverage despite retaining all approved candidates.

## Human review and immutable inputs

The user reviewed the displayed actual candidate images and replied **“S1 and S3,
P5”**. Those labels map to:

- S1: `1555_sm260811155632463321541`, lighter crewneck sweatshirt, $10.
- S3: `1555_sm261011112206220464703`, heather-gray crewneck, $4.
- P5: `1555_sm2410226077333526`, washed dark cargo jeans, $21.

This is genuine user review of these products, not the earlier assistant-only labels.
It is authorization for evaluation, not training on private activity. Unselected
products were not given explicit negative labels; selections outside the approved
set are reported as unlabelled/unapproved, without manufacturing negative examples.

Inputs: one streetwear reference, two defining component pools, six retained products
per component. Reference bytes, crops, candidate-image bytes, listing metadata and
budget ($150) were frozen. All nine runs have exactly the same combined snapshot
SHA-256, and each strategy's shortlist membership is identical across repetitions.
Images and complete model evidence remain outside Git. Public product IDs, hashes,
timings and the user's review are in `benchmarks/v2/`.

## Protocol

Three strategies, three sequential trials each, balanced cyclic order:

1. **Current ordering:** current title/attribute shortlist, two candidates at a time.
2. **Neural top-2:** frozen SigLIP 2 cosine/MMR ranking, two at a time.
3. **Neural top-3:** same encoder/ranking, three at a time.

All use the same current `VisualSession`, prompt, parser, category/surface/precision
contradiction rules and basket eligibility. This isolates ordering/cohort size; it is
not an acceptance-policy ablation. Cached prior model judgments are cleared before
each trial. The model receives actual frozen reference/candidate images. No fake
judgments, new provider integrations or trained ranker are used.

Only the current cohort is sent for verification. If it produces no eligible match,
the next candidates from that same frozen pool are checked. Supported components
stop expanding; their selections remain available. No product is retried within a
component, no online provider search changes the universe, and no human label is
used to decide ranking, stopping or expansion. Human scoring is post hoc. A model's
incorrectly accepted candidate can therefore stop recovery; that is measured as a
quality failure, not hidden by searching until a labelled product wins.

The existing batching/concurrency and 65-second call setting/180-second comparison
allowance are unchanged. The current batcher can split top-3 into multiple requests,
so candidate count and RPC count are reported separately. Timeouts and cleanup
costs are retained in wall time rather than clipped to nominal deadlines.

Preparation includes local snapshot reads, validation/hash work, per-neural-trial
encoder initialization and embeddings, and cohort preparation. All initial and
fallback verification, repairs, selection and cleanup are included. The one shared
snapshot acquisition took **0.382 seconds**; that common cost is added to every
reported total below. Both raw measured replay time and common-cost-inclusive time
are retained. Python/OS caches can vary: observed neural preparation ranged from
1.1 to 15.9 seconds. No warm-up time is silently removed.

This is **recorded-pool replay latency**, not full online search or current UI latency.
Fresh image inventory, provider retrieval/query planning and unrelated accessories
are outside this controlled comparison. Those components are not silently omitted
to claim a complete outfit: no complete-outfit result is claimed.

## Initial shortlist retention

Identical in all three repetitions:

| Strategy | Approved sweatshirts retained | Approved trousers retained | Approved products retained overall |
|---|---:|---:|---:|
| Current top-2 ordering | 2/2 | 0/1 | 2/3 |
| Neural top-2 | 2/2 | 1/1 | 3/3 |
| Neural top-3 | 2/2 | 1/1 | 3/3 |

These are recall counts against this user's three positive labels, not match
probabilities or general retrieval accuracy. No negatives are inferred from unseen
products. An empty acceptable set would produce undefined recall, not perfect recall.

## Repeated actual outcomes

Times include all preparation, verification, repairs and fixed-pool recovery plus
the common 0.382-second snapshot cost. Coverage counts selected **human-approved**
defining garments, independently of model-supported slot count.

| Strategy | Trial 1: seconds / approved garments | Trial 2 | Trial 3 | Approved garments across repeats | Trials with both approved garments |
|---|---:|---:|---:|---:|---:|
| Current ordering | 147.9s / 1 of 2 | 65.8s / 1 of 2 | 203.3s / 1 of 2 | 3/6 | 0/3 |
| Neural top-2 | 66.8s / 2 of 2 | 52.0s / 2 of 2 | 126.9s / 1 of 2 | **5/6** | **2/3** |
| Neural top-3 | 61.5s / 1 of 2 | 56.6s / 1 of 2 | 114.6s / 0 of 2 | 2/6 | 0/3 |

Top-2's first two runs selected S3+P5 ($25) and S1+P5 ($31). Its third selected P5
but a different sweatshirt ($58 total), so it did not repeat the positive result.
Current ordering never selected the approved trousers. Top-3 retained P5 but failed
to select it in all three runs; its third run selected neither approved garment.

The small-sample descriptive means are 139.0s current, 81.9s top-2 and 77.6s top-3.
They do not establish a production latency distribution. Top-3's slightly lower
mean is not a win given its much lower approved coverage. No p95 is reported.

| Work across three trials | Current | Neural top-2 | Neural top-3 |
|---|---:|---:|---:|
| Ordinary generative requests | 14 | **10** | 15 |
| Candidate-image assessments | 20 | **16** | 21 |
| Schema repair requests | 0 | 0 | 0 |
| Fresh retrieval calls | 0 | 0 | 0 |

Unlike the earlier 167-second comparison, top-2 here actually reduced ordinary
verification work after failure-only expansion: 14 to 10 RPCs and 20 to 16 candidate
checks. This is measured on one fixed pool, not a guaranteed rate for other outfits.
Repairs contributed zero in these runs; their time/calls would remain included.

Mean phase wall times (seconds; rounded, not a distribution):

| Phase | Current | Neural top-2 | Neural top-3 |
|---|---:|---:|---:|
| Preparation | 0.01 | 10.85 | 1.37 |
| Initial verification, including repairs | 59.13 | 53.31 | 58.60 |
| Failure-only fallback verification, including repairs | 75.51 | 16.79 | 17.08 |
| Selection | 0.32 | 0.46 | 0.03 |
| Other/session cleanup | 3.65 | 0.12 | 0.11 |
| Shared snapshot acquisition | 0.38 | 0.38 | 0.38 |
| Total | 139.00 | 81.92 | 77.57 |

Parallel model-request durations are not added to these phase wall times. In current
trial 3, two failed requests measured roughly 89.6 seconds each despite the nominal
call setting; those observed delays and subsequent cleanup were retained. This run
is not censored or labelled successful because it finished with an empty trouser slot.

## Why retained acceptable products still lost

The same frozen P5 image was assessed **close / MATCH** in top-2 trial 1, but
**partial / CONTRADICTION** in top-3 trial 1. P6 was then the eligible trouser offer
and was selected. This demonstrates inconsistent verification against the human
positive label; it is not a missing retrieval candidate or a reason to override the
contradiction gate. Sampling/cohort differences may contribute, but this experiment
does not isolate a single causal mechanism.

Top-2 trial 3 similarly failed to preserve an approved sweatshirt selection and
expanded to other retained candidates. The labels were not fed back into the model
or solver to force a success. Existing plain/graphic, category, construction and
silhouette rejection checks remain unchanged and their regression tests still pass.

## Rollout and reproduction

No deployment, V2 activation, trained weights, timeout reduction or frontend changes.
Production remains on the existing default search; benchmark tools do not change its
flags. Top-2 warrants broader reviewed references and a full-pipeline paired search,
but this one-outfit test does not satisfy a general release gate.

```bash
.venv/bin/python scripts/compare_recorded_pools.py \
  --inputs LOCAL_FROZEN_INPUTS --component 0 --component 1 \
  --repeats 3 --output LOCAL_TRIALS.json
.venv/bin/python scripts/score_recorded_trials.py \
  --inputs LOCAL_FROZEN_INPUTS --trials LOCAL_TRIALS.json \
  --labels LOCAL_HUMAN_REVIEW.json --output LOCAL_SCORED.json
```

Review files bind human approval to the exact snapshot hash, component IDs and raw
candidate IDs. Foreign/stale/incomplete review is rejected. Contradictory review is
rejected. Assistant-only annotations cannot fill in missing human review. Tests
also cover balanced scheduling, no repeated candidates and failure-only expansion.
