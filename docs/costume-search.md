# Search and costume quality

This feature adapts the attached prototype's requirements and fixtures to the existing
FastAPI/Firebase/AISUM application. It does not replace the app with the prototype.
There was no ROADMAP.md on main at the start; the new root roadmap records what is
implemented and what still requires real provider evidence. No model weights change.

## Run locally

Use Python 3.11 and the existing setup in README.md:

```sh
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
node --check static/app.js
.venv/bin/python -m compileall -q src tests
.venv/bin/python -m uvicorn src.main:app --reload --no-access-log
```

Tests override service settings with offline placeholders and mock provider/model
responses. They need no credentials or network calls. Running the app requires the
existing ignored .env, Firebase Google sign-in, and Firestore credentials/emulator.
Uploads additionally require the existing REFERENCE_BUCKET and APP_ORIGIN settings;
otherwise use a public HTTPS image URL. Do not commit credentials.

Create a normal fashion look as before. Expand **Character and required components**
for costume requests. Confirm a known character/version explicitly, list every needed
part, set quantities (one pair means one purchased pair), and select must-match
attributes. Blank details mean unknown. After detection, two footwear components can
be explicitly combined into one pair. Their source IDs and available crops are kept.
The browser does not infer a character or fabricate attribute/visual scores.

Optional higher-budget results require opting in and setting a maximum increase.
That only permits searching for suggestions. **Adopt $… budget** is the separate,
explicit action that changes the saved budget. Editing the budget field is also an
explicit action. Neither planning nor a provider response can increase it.

## Backend contract

`POST /api/looks` retains image_url, budget (USD decimal string), occasion and
request_key, and accepts optional components, character_intent and search_policy.
See `/docs` for the generated API schemas. Example additional fields:

```json
{
  "character_intent": {"character": "Naruto", "version": "Shippuden", "confirmed": true},
  "components": [
    {"id": "wig", "category": "wig", "quantity": 1,
     "attributes": {"color": "yellow"}, "must_match": ["color", "character"]},
    {"id": "jacket", "category": "top", "quantity": 1}
  ],
  "search_policy": {"budget_basis": "item_subtotal", "allow_higher_budget": true,
                    "max_increase_cents": 2000, "destination": "US"}
}
```

Supported additions: wig, armor, shoulder armor, helmet, prop, accessory, costume
bundle and explicit unknown. Components have quantities, item/pair/set units,
importance, optional subtype/crop, nullable color/color placement/silhouette/pattern/
emblem/material appearance, and user-selected hard attributes. Unknown hard attributes
cannot be treated as satisfied. Confirmed conflicting character/version and clear
wrong component types are rejected before ranking. Title claims are listing evidence,
not visual identity. Identity aliases are deliberately small; arbitrary structured
identity claims can also be compared. Unknown identities remain provisional unless a
must-match rule excludes them.

`prompts/outfit_planner.txt` requests only schema-validated queries, at most two per
searched component. Invalid/timeout responses fall back to literal anchored queries.
The server searches at most three priority components plus an optional bundle per
refinement. Prices, eligibility, arithmetic, purchase status and budget consent never
come from model output. Existing MCP rate-limit/retry behavior remains in use.

Residual caps subtract actual locked purchase lines, count owned lines as zero new
cost and reserve a conservative fractional bundle cost for remaining requirements.
Whole-basket selection uses integer cents, listing deduplication, explicit bundle
coverage and quantities. A bounded beam keeps evidence-preferred and cheap frontiers
(default width 192), with eight preferred and four cheapest offers per component plus
fixed selections. Small legacy fashion records keep their existing selection behavior;
large legacy pools also use the bounded path. Search bounds are returned: a pruned
result is the best found in retained candidates, not a proven catalog optimum.

Responses separate `best_complete_option`, `provisional_complete_option`, missing
quantities, deviations, unknown details and optional actual found alternatives.
`purchases` is the authoritative deduplicated list; component cards can repeat bundle
listings. Mixed bundle/single quantities survive saves and owned/locked mutations.
For alternatives, the server requires an actual improved found basket within the
opted-in ceiling. `POST /api/looks/{id}/budget-consent` requires current revision,
proposal_id and strict `accepted: true`; it reoptimizes cached eligible candidates at
the explicitly accepted budget, or rejects if feasibility has expired. Budget history
records explicit changes. Revision and ownership checks still apply.

Match status and purchase verification are independent. Visual/provider similarity
alone never produces `verified_identical`. That status requires explicit identity and
variant proof fields, reference, variant ID and provenance from a trusted adapter.
Delivered cost additionally requires fresh, scoped shipping/tax quotes, direct US
delivery, variant and size evidence (and deadline evidence when requested). Basket
quotes must name exact listings and quantities and are charged once. Unknown or stale
facts stay unknown; saved reads downgrade expired quotes. Listed-budget feasibility
is not a delivered-budget guarantee.

Existing saved fashion looks remain readable without rewriting them. New looks use
schema version 2. Private/share/copy/seed flows retain ownership isolation; public
snapshots contain only selected products and quantities, reset purchase claims and
never expose reference images, account details, ownership flags or private intent.

## Limits and follow-up

Only the existing AISUM adapter is active. No AliExpress, eBay, Taobao or Temu
integration has been added or claimed. New adapters must verify credentials, access,
response schemas, provenance and real quotes before registration. Provider IDs must
be stable and namespaced across adapters. AISUM currently supplies no verified
identity/variant/size/shipping/tax/US delivery evidence, so these remain unknown.
The domain list uses the existing AISUM tool contract, not retailer coverage claims.

No new visual reranker, invented similarity scores, universal character recognizer,
background catalog crawl, live price refresh or FX conversion is included. Non-USD
listings are rejected rather than converted with an invented rate. Title-based type,
color and bundle-part extraction is conservative and can miss useful listings.
A generic “full costume set” does not establish unstated wig/prop/armor coverage.
The bounded solver can miss a feasible or better basket; both truncation and missing
parts are surfaced. Purchase links remain third-party listings, not a checkout promise.

The 75-test offline suite includes existing fashion flows and adapted package cases:
wrong type/identity/version, anchors, residual budgets, quantities/pairs/bundles,
owned/locked pieces, missing parts, explicit budget consent, public copies, schema
fallback, quote scope/expiry, provider boundaries and large-pool bounds. A tiny
exhaustive test oracle checks small fixtures only; production never runs that oracle.
These fixtures do not establish live provider accuracy or visual quality benchmarks.
