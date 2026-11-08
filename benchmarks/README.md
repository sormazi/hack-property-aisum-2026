# Initial quality benchmark: incomplete evaluation, not an accuracy claim

`references.json` lists 20 distinct source photos: 10 street/everyday looks and 10
costumes. Each links to its Wikimedia Commons file page and the original image,
with captured source/license notes. Original photographs are not redistributed.
Their source pages are the authority for attribution and license details. Costume
photos include Miku/Snow Miku, Sailor Moon/Eternal Sailor Moon, Naruto/Shippuden,
Iron Man, Link, Darth Vader and Stormtrooper armor. Actual version and components
must be confirmed by a human; titles alone are not annotations.

All `human_review` entries are null. Proposed component lists in `review-template.json`
are review prompts, not human ground truth. A reviewer must inspect each reference,
choose the intended person in multi-person photos, mark visible/occluded components,
confirm quantities, character/version and must-match attributes, and leave uncertain
attributes null. Record reviewer, date, annotation version and expected components
in `references.json` before measuring reference recall. Hidden parts are not inferred.
Wigs, shoulder armor, layered garments, pair quantities and possible bundle coverage
need special review. A photo never proves that parts are sold in a bundle; bundle
coverage must come from the listing evidence separately.

Run the 20-image, selection-only paired comparison (uses shared AISUM credits):

```sh
mkdir -p work/baseline
# Use an empty directory and keep its source outside the build context.
git archive c1c16cd | tar -x -C work/baseline
.venv/bin/python scripts/benchmark.py --live --baseline work/baseline \
  --output benchmark-runs/initial
```

The runner makes one existing image-provider call per reference, reuses the same
candidate snapshot for baseline/candidate selection, and uses a $150 item budget.
No text refinement or model generation occurs. This isolates backend selection;
it is not a comparison of end-to-end retrieval/planning or a representative visual
benchmark. Raw outputs, per-case errors, shared retrieval latency and separate local
selection latency are recorded. Wrong-type/identity checks are deterministic listing
claims, not a human visual label. "Detected requirement coverage" measures the
solver filling detections; it must not be called reference component recall.
`reference_component_recall` and `visual_accuracy` stay null until valid annotations
and human judgment are available. Image-domain limitations can miss costume parts.
The initial run's 20 DOWNLOAD_ERROR responses provide no coverage/quality denominator.
The benchmark must not report 0% visual accuracy or a pass for those failures.

`initial-results.json` records that run: 0/20 images retrieved, 20 download failures,
0 human-reviewed references. No baseline selection rows could be computed. Observed
shared-gateway spend delta was $0 at the immediate readings; that is not a claim of
free provider calls, no delayed billing, or known infrastructure cost. No model calls
were made by this runner; infrastructure billing is unavailable. Provider responses
were not fabricated or replaced by synthetic photos to conceal this failure.

Next: obtain 20 fetchable, licensed/consented reference URLs with the same intended
looks (or an approved temporary upload route), have a human validate the annotations,
and rerun paired retrieval plus separate visual review. Keep failure counts, approved
sample changes, spend windows, and baseline commits in the report.
