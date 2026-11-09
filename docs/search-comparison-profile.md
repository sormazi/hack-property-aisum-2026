# Production and comparison-work profile — November 9, 2026

## Deployment verification

PR #30 merged at **November 9, 2026, 9:25:13 AM EST (14:25:13 UTC)** as
`bfc148fdcc6675833bcc674d27ed87fbe39c59ab`. A **manual Cloud Run deployment** followed
in the prior chat, not a new GitHub Actions deployment run. Revision
`app-main-bfc148f` was created at **9:26:53 AM EST (14:26:53.349369 UTC)**, and was rechecked live during
this investigation: ready, **100% traffic**, commit label matches, client `gcloud`,
`SEARCH_V2_MODE=off`. Production uses the existing `quality-controller-v1` search.
No new deployment/traffic/configuration changes were made in this investigation.

GitHub still lists the historical `Test and deploy` workflow, but its file
`cloud-run.yml` is absent from current main; the only listed runs are November 7
pull-request runs, not PR #30. These facts do not establish a working merge-triggered
CI deployment. The observed production revision is the manually deployed one.

Frontend files remain byte-for-byte unchanged. The follow-up starts from current
main `bfc148f`; both production's existing search and V2's two-finalist default are
preserved. New behavior is an opt-in authorized-worker experiment only.

## The 167.067-second run

| Work | Wall time | Share of total |
|---|---:|---:|
| Initial inventory + image retrieval, overlapping | 32.208s | 19.3% |
| Initial V2 text recovery before controller | 2.098s | 1.3% |
| Visual phase, including neural preparation/downloads | **113.246s** | **67.8%** |
| Later query planning/retrieval recovery | 19.274s | 11.5% |
| Selection, gates and other bookkeeping | 0.241s | 0.1% |

Visual verification is dominant. Two three-call waves had longest model requests
of 51.384s and 51.866s. Their summed critical-path estimate is 103.250s; this is an
estimate from batch maxima, not an independently timestamped span trace. The sum
of all request durations is larger because calls overlap; do not add that sum to
wall time. Neural embedding/preparation is not the main bottleneck.

## Correction: shortlisting did not reduce the recorded verification workload

| Recorded full run | Ordinary visual calls | Candidate-image assessments | Schema repair calls |
|---|---:|---:|---:|
| Legacy ordering + contract repair, 170.958s | 6 | 12 | 2 |
| Neural shortlist, 167.067s | 6 | 12 | 0 |

Both implementations already capped each compared component at two candidates.
The earlier 8-to-6 total model-call decrease was **repair avoidance**, not reduced
ordinary verification from neural shortlisting. Neural selection changes *which*
candidates are assessed. It has not demonstrated fewer ordinary comparisons or a
substantial whole-search latency improvement. One run per strategy is insufficient
for causal speed/quality claims.

`comparison_work()` reads the largest cumulative trace snapshot once and separates
normal requests, candidate-image counts and repair counts. New runtime counters
also record those separately plus model dispatch/queue wait. Normal API contracts
and frontend output are unchanged.

## Next measured experiment: verify one finalist, keep the second available

Implementation: `NeuralSession` may compare one finalist first. It retains the
second in a request-local queue and checks it before another retrieval when the
first is rejected, failed or unverified. A supported first candidate does not cause
the unused second to become verified. Explicit contradictions and malformed/failed
assessment gates are unchanged. Crop/image/variant changes get a distinct scope;
queues and private embedding caches are cleared on exit.

The switch is `SEARCH_V2_FIRST_PASS_FINALISTS=1` on an already explicitly authorized
V2 test worker. Default remains **2**; production V2 remains **off**. Shadow mode
preserves the original dispatch ordering and allowance.

Actual comparison on the **same retained streetwear pool**, targeting sweatshirt
and trousers only, with the pretrained encoder resident before both timed runs:

| Strategy | First backend-supported garment | Full tested stage | Model calls | Candidate assessments | Supported target components |
|---|---:|---:|---:|---:|---:|
| Two finalists together | 62.021s | 62.036s | 2 | 4 | 1/2 (trousers, $21) |
| One first, second if needed | **34.241s** | **79.791s** | 3 | 3 | 1/2 (sweatshirt, $10) |

No provider searches were made. First-support time fell, but overall stage time
worsened and the supported garments differed. The latter run had one response
rejected as `match_without_required_visible_evidence`; it was not promoted or
repaired into a match. Neither run demonstrates a complete useful outfit. This
experiment **does not pass a release gate** and is not enabled by default.

The two-finalist run also exposed inconsistent image assessments: its sweatshirt
precision objects reported MATCH/minor chest-mark differences, while surface/axis
fields called the unreadable marking conflicting and candidate visibility partial.
The current gates withheld those items. The single-finalist run supported the lighter
crewneck but rejected/failed the trousers. Exact model inconsistency is retained in
private evidence; no acceptance rules were weakened to force a positive result.

These are fresh model comparisons on recorded images, not fresh retrieval,
end-to-end UI latency, held-out quality evaluation or a latency distribution. Under
the unchanged frontend, earlier backend support is not an earlier displayed card.
The actual sweatshirt/trouser images were inspected previously; the lighter
crewneck has a closer shade, and cargo alternatives differ in wash, fit and pockets.
No perfect-match or calibrated-confidence claim follows from these samples.

Reproduce with authorized local inputs:

```bash
.venv/bin/python scripts/profile_finalists.py \
  --pool LOCAL_RETAINED_POOL.json --reference LOCAL_REFERENCE.jpg \
  --component 0 --component 1 --output LOCAL_PROFILE.json
```

Sanitized timings, public product IDs and counts are in
`benchmarks/v2/comparison-work-profile.json`. Full evidence stays outside Git.
The next release-quality gain must reduce the generative critical path while
maintaining reviewed coverage and consistent evidence; this experiment alone does
not establish that gain. Existing search stays the production default.
