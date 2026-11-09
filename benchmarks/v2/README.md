# Reviewed benchmark contract

Target: 30–50 permissioned outfits, including held-out everyday, layered, accessory,
cosplay and costume references. **No such reviewed dataset exists in this repo.**
Do not turn the old downloaded URL list or hardcoded demo into human ground truth.

`src.search_v2.benchmark.Annotation.model_json_schema()` defines the versioned format.
Keep local manifests/reference images, candidate pools and review identities outside
Git. Each manifest needs permission evidence, reviewer status, observable component
attributes, uncertainty, acceptable alternatives and contradictions. Human-reviewed
requires an actual attributable reviewer. Assistant review is a separate status.

Use `validate_annotations` before evaluation: reference IDs and product families
must not cross development/held-out. `relevant_candidate_ids` is a reviewed relevance
label, not a product-title heuristic. Recall@k is undefined without those labels.
The two existing user-authorized regression photos support exploratory diagnostics,
not held-out evaluation or a trained improvement claim.

Neural comparison: `python scripts/benchmark_neural.py --pool LOCAL_POOL --reference
LOCAL_IMAGE --output LOCAL_REPORT` scores identical retained pools with both pinned
encoders. This measures image inference/shortlisting, not a fresh provider search.
`--annotations LOCAL_MANIFEST` enables reviewed recall@k only when explicit/licensed
permission and review are present. Product-download failures are reported.

Full flow: `python scripts/benchmark_search_v2.py --reference-url URL --budget 150
--mode off --output LOCAL_REPORT` then the same command with `--mode on`. Explicit
operator invocations only, never all-user doubled paid traffic. A separate replay
command uses `--pool LOCAL_POOL`, preserving actual captured candidate evidence.
Cost is unknown unless returned by the provider. No invented dollar estimates.

When annotations contain multiple outfits, select the matching one explicitly:
`--annotations LOCAL_MANIFEST --reference-id OUTFIT_ID`. Component IDs are scoped to
that reference; never merge labels from different outfits by component ID alone.
Align fresh detections with annotated component IDs by reviewed region/category;
provider array indices across searches are not a ground-truth correspondence.

`python scripts/evaluate_outfits_v2.py LOCAL_ANNOTATIONS LOCAL_CAPTURES LOCAL_REPORT`
computes supported defining/required coverage from reviewed candidate labels. Use
`--allow-assistant-review` only for explicitly exploratory assistant diagnostics.
Unlabeled selections remain unknown; a missing mismatch review is not zero errors.

## Human-reviewed repeated fixed-pool comparison

`human-reviewed-streetwear-pool.json` records the user's actual S1/S3/P5 review,
bound to an immutable input snapshot. It is evaluation-only, not permission for
training on live activity. `repeated-shortlist-trials.json` contains nine completed
actual-model trials: current title ordering, neural top-2, neural top-3, three repeats
each. See `docs/repeated-shortlist-evaluation.md` for scope, preparation/repair/fallback
accounting, coverage, inconsistent verdicts and why nothing was enabled.

Frozen input folder contract (private, outside Git): `pool.json` with captured groups,
`reference.jpg`, `images.json` mapping public image URLs to local frozen image files,
and `snapshot-metadata.json` with the measured shared acquisition time. Labels never
control ranking or fallback; score them afterward with `score_recorded_trials.py`.

```bash
python scripts/compare_recorded_pools.py --inputs LOCAL_FROZEN_INPUTS \
  --component 0 --component 1 --repeats 3 --output LOCAL_TRIALS.json
python scripts/score_recorded_trials.py --inputs LOCAL_FROZEN_INPUTS \
  --trials LOCAL_TRIALS.json --labels LOCAL_REVIEW.json --output LOCAL_SCORED.json
```

Current ordering uses the same verifier, common eligibility and fixed-pool expansion
as neural arms. This compares selection/verification on retained candidates, not
fresh search-provider recall, full inventory latency, accessories or UI streaming.
Keep the current production pipeline as default; broader held-out reviewed outfits
and full-pipeline paired searches remain necessary before rollout.
