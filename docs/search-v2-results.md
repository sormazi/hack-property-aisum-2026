# Search V2 measured results — November 9, 2026

**Release decision: disabled, draft review only.** The implementation returns useful
partial garments but has not shown a substantial latency/quality improvement.
No production rollout, merge, model training claim or perfect recreation claim.

## Fresh provider/model searches

All used the same authorized streetwear reference and a $150 budget. These are
local backend invocations against real AISUM/model responses, not production UI
smokes. Benchmark entry points bypass the hardcoded demo. The baseline uses main's
legacy ordering plus the shared-reference parser repair, so both sides have the
same corrected evidence contract. It is not an untouched production baseline.

| Variant | End-to-end | Initial inventory/retrieval | Visual work | Comparison calls | Repairs | Selected subtotal |
|---|---:|---:|---:|---:|---:|---:|
| Legacy ordering + parser repair | 170.958s | 26.932s | 135.532s | 8 | 2 | $40.40 |
| V2 initial diagnostic | 182.255s | 42.383s | 121.942s | 5 | 0 | $25.00 |
| V2 recovery dedup diagnostic | 177.192s | 41.245s | 115.748s | 6 | 0 | $37.10 |
| V2 final correspondence gate | **167.067s** | **32.208s** | **113.246s** | **6** | **0** | **$25.00** |

One baseline search and three successive V2 engineering iterations, not four
identically configured samples. No p50/p95 is reported. First delivered useful
result equals completion: the unchanged API/frontend does not stream product cards.
The final difference from baseline is about 3.9 seconds, within plausible provider
variation. It does not establish a meaningful speed improvement.

Initial independent image inventory alone took 26.881s in baseline and 41.188s in
the dedup diagnostic; AISUM image retrieval took 6.472s and 1.898s respectively.
Generative comparison dominates later time. Neural embedding speed alone cannot
solve this latency with the current verification requirements.

Comparison-call counts include schema repairs. Baseline had two validation failures
and two repairs on separate components; final V2 had zero validation failures and
zero repairs. The final controller's provider-call counter is 11, including its
8-call V2 prewave; plus one initial image search = 12 known search-tool calls.
Baseline had four controller searches plus one initial image search. These counters
do not include MCP session discovery or hidden provider-side retries. Initial
inventory and the query planner each add a model call beyond comparison counts.
Download counts were 13 baseline vs 48 final V2. No token/dollar billing is available,
so cost per useful result remains **unknown**, not assumed lower.

Full sanitized numeric summaries are in `benchmarks/v2/measured-searches.json`.
Raw provider/model pools, images and full diagnostic traces remain outside Git.

## Actual product images and visual outcome

Final fresh selection:
- `1555_sm261011112206220464703`, gray crewneck sweatshirt, **$4.00**.
- `1555_sm2410226077333526`, black/washed charcoal multi-pocket cargo jeans, **$21.00**.
- Integer subtotal **2500 cents**, original budget **15000 cents** unchanged.

The actual final listing images were downloaded and visually inspected against the
original photo. The crewneck, long sleeves and relaxed construction are useful
correspondences. Its gray is darker than the reference and the visible fit is
somewhat more relaxed. The tiny reference chest marking remains unreadable; neither
a required logo nor a confidently plain-front requirement was invented. The cargo
jeans preserve loose dark trousers and side pockets, with differences in leg width,
wash and pocket layout. These are close alternatives, not identical garments.

A $10 lighter crewneck also passed the final evidence gate and remained an
alternative. The existing basket solver treats the ordinal evidence as tied and
chooses the cheaper gray item. A more visually faithful ordering between such
eligible alternatives has not been validated. The untrained ranker is not enabled
to pretend this issue is solved.

Several components remain unresolved: cap, backpack, face covering and jewelry/review
regions. The detected inventory has seven tentative entries, so nominal filled-slot
coverage is 2/7. This is **not** human-ground-truth whole-outfit recall: tentative
ring/accessory inventory needs review. Both main photographed garments have useful
alternatives; a complete outfit is not demonstrated. No confirmed piece was silently
excluded to make the budget feasible. Stock, variants/sizes, shipping, tax and US
availability remain unconfirmed.

The legacy baseline chose the same sweatshirt, $30 plain wide jeans and a $6.40
black disposable-mask listing. Actual images show missing cargo pocket construction
in the plain jeans, and black mask color differs from the reference's blue face
covering. Populated baseline slots therefore must not be scored automatically as
faithful successes.

The dedup V2 diagnostic selected a $12.10 backpack as a third item. Visual review
found only generic type/color correspondence against the reference's exposed
straps; the bag body is hidden. V2 now requires some observed shape/construction/
distinctive-detail correspondence beyond generic type/color. This does not require
hidden-body evidence or invent its appearance. The retained-evidence replay removes
that weak item, and the final fresh run leaves the backpack unresolved.

Known slogan/plain-top, button-down/graphic-tee, fitted/baggy denim, numbered/plain-bag,
plaid, belt/watch construction safeguards continue to pass automated regression
checks. These fixtures establish gate behavior, **not** new real-image accuracy for
all those cases. No new broad human-reviewed negative-image evaluation was available.

## Same-pool encoder comparison

Two authorized retained pools: streetwear and the original cropped blue sweater.
Each has 18 initial product images across three populated categories. Same crops,
same candidate images, no new provider/model calls during encoder evaluation.
Both pinned checkpoints load successfully using pretrained safetensors.

| Pool | SigLIP 2 image inference/shortlist | FashionSigLIP image inference/shortlist |
|---|---:|---:|
| Streetwear, first diagnostic | 1.781s | 1.751s |
| Sweater, first diagnostic | 1.618s | 1.370s |

Model initialization excluded above; local cached-weight loads ranged roughly
1.5–3.4s in repeat diagnostics. First downloads/loads were about 37s each. A repeat
streetwear run measured 2.017s vs 1.419s, illustrating machine/load variation. A
local two-model process peaked at about **1480 MiB RSS** on macOS arm64. These are
not Cloud Run 1-CPU latency or per-encoder deployment-memory guarantees.

SigLIP 2 retains the $4 useful gray sweatshirt in the top two; FashionSigLIP's top
two replace it with another eligible gray crewneck. Both retain a lighter crewneck.
Assistant-only labels show useful retention for this component, not a statistically
supported winner. SigLIP 2 remains a provisional test default, not an approved
production choice. Both scored similar sweater candidates; image similarity can
favor pale blue ribbed crew/button-front garments despite the defining high-neck
zip difference. The pictured retained sweater pool has no clearly faithful high-neck
zip match. Retrieval coverage, not neural ordering alone, remains the obstacle.

`diagnostic-annotations.json` contains two development references with explicit
user authorization for evaluation. Relevance labels were reviewed by this assistant;
other component inventories/features are retained tentative observations, not
invented human labels. No held-out outfit/product-family evaluation exists. Empty
relevance sets yield undefined recall, not perfect precision or success.

## What is verified, and what is blocked

Verified: real pretrained inference; same-pool shortlisting; schema repair; useful
fresh partial products with actual image review; deterministic $150 accounting;
feedback delivery/ownership/version/dedup foundation; optional offline pairwise
training plumbing; request-local cache separation/erasure; unchanged frontend.

Blocked: 30–50 permissioned human-reviewed outfits, held-out product-family labels,
legitimate explicit training pairs, permission to train on live activity, a validated
ranker, cloud inference/cost measurement and a substantial end-to-end improvement.
No trained improvement is claimed; synthetic tests only validate serialization and
optimization plumbing. Current 512 MiB production memory also cannot be assumed
sufficient for the measured neural worker.

V2 stays off. Production remains `app-main-3d2d660`; this branch was not deployed.
The next useful step is reviewed candidate coverage/evidence and a faster validated
verifier/inventory strategy, rather than additional empty full-search loops or
relaxing contradictions to fill slots.

Machine-readable same-pool measurements are in `benchmarks/v2/measured-neural.json`.
In the single assistant-labeled streetwear pool, both encoders retained two of three
acceptable crewnecks and the one reviewed cargo alternative at k=2. Legacy title
ordering retained two of those crewnecks but missed the reviewed cargo item at k=2.
This suggests a useful shortlist improvement for that one component; it is not a
held-out quality estimate or evidence that either encoder wins generally.

Follow-up: the user subsequently reviewed S1/S3/P5 in the frozen streetwear pools.
See `repeated-shortlist-evaluation.md` for nine actual-model trials and human-scored
retention/coverage. This adds one reviewed case, not the missing broad held-out
benchmark or permission to train on live activity. Production defaults remain unchanged.
