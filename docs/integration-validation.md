# Integration reliability and validation

Baseline: main c1c16cd, including Shru's PR #5 (af92f0b). The outfit board, drawer,
styles, swaps and sharing are retained. Closed unmerged PR #4 is not an active
workflow and is not imported. No IAM/service-account creation is attempted.

## Fixes

- Drawer controls are disabled synchronously while saving; the close button stays
  usable. Closing/reopening preserves that disabled state until the request finishes.
  An unexpected second programmatic edit gets an explicit wait message, never a
  silent return. Feedback buttons also disable during a save.
- Failed edits rerender last confirmed values, label the failed save and offer Retry
  inside the drawer. HTTP 409 reloads current server state and requests review, never
  automatically replays the stale draft. A failed conflict reload requests reopening.
- The existing notice is moved into the modal top layer while open, and returned to
  main content on close. Undo/error actions persist until acted on or replaced.
  Save state is mirrored in the drawer; native dialog Escape handling is retained.
  Focus returns to the originating tile on close; explicit Tab/Shift+Tab wrapping
  keeps focus within enabled drawer controls. Responses after sign-out cannot
  resurrect private look state.
- Meter ARIA value is clamped to 0–100; actual usage and dollar overage remain in
  aria-valuetext and the visible legend.
- Incomplete and previously saved empty baskets no longer claim a confirmed $0
  delivered total. Rejected candidates are omitted from drawer alternatives.
- Unknown stock now prevents purchase confirmation and explicitly unavailable stock
  is rejected before selection. Price observation time records response receipt,
  not a claimed merchant update time. Variant and seller remain null without evidence.
- Capabilities and search details disclose four pending providers with exact access
  dependencies. Visible source history only names actual recorded searches.

## Checks and local run

```sh
.venv/bin/python -m unittest discover -s tests -v
npm --prefix tests/frontend ci --ignore-scripts
npm --prefix tests/frontend test
node --check static/app.js
.venv/bin/python -m compileall -q src scripts tests
.venv/bin/python -m uvicorn src.main:app --reload --no-access-log
```

Frontend tests use Node >=20.19, jsdom and controlled fetch responses, not a production
authentication bypass. They cover pending edits, failure restoration/Retry, conflict
reload/no replay, in-dialog Undo, focus restoration, over-budget ARIA, sign-out races
and failed conflict refresh. Native focus trapping and Escape still require real-browser
checks. Backend fixtures preserve fashion/costume flows, locks/owned/quantities/bundles,
wrong character/version, must-match rules, original budgets, explicit consent, saved
looks and public copies. No new visual scores or identity recognizer were introduced.

## Provider access audit

Only AISUM is registered and has an existing configured key. No AliExpress, eBay,
Taobao or Temu credential setting was found in the authorized local environment.
No new account, terms acceptance, scraping or credential extraction is performed.

- eBay: approved developer app, OAuth and real Browse API responses needed. See
  https://developer.ebay.com/develop/api/buy/browse_api . A delivery-country filter
  does not establish a delivered checkout quote.
- AliExpress: approved Affiliate/Open Platform app and verified product responses.
  https://open.aliexpress.com/ could not be read in the documentation check.
- Taobao: approved Open Platform app, product API permission and real responses.
  https://open.taobao.com/ could not be read in the documentation check.
- Temu: approved partner product-search API access and verified responses.
  https://partner.temu.com/ exposes only a JavaScript shell in the documentation check;
  no usable search contract or approved credentials were established.

These providers remain pending, not searched. An AISUM listing linking to a retailer
is not a separate adapter. Provider/listing IDs, currency and observation timestamps
are retained; size/stock/shipping/tax/variant/US delivery remain unknown without proof.

## Benchmark limits

See ../benchmarks/README.md and the per-case initial-results.json. Twenty sourced
references were attempted, but all image downloads failed at the provider. Human
annotations remain pending; no valid visual quality, recall or paired basket comparison
can be claimed. Existing deterministic tests are not a substitute for that evaluation.

## Retention audit

Saved looks, independent copies, revocable shares, saved-piece seeds and confirmed
owned/locked states remain useful. There is no persistent preference profile or alert
subscription. The next small improvement should be an explicit opt-in “tell me when
this saved component has a closer match” control, only after reliable refresh/provenance
and a verified delivery/size contract exist. It should explain what is checked, allow
unsubscribe, and remain silent otherwise. No alerts, urgency or notification permissions
are added in this change.

## Deployment and hosted checklist

Use existing authenticated manual Cloud Shell deployment, retaining runtime identity,
secrets, settings, public access and data. Package tracked source only; node_modules,
.env, credentials and caches are excluded. Record prior ready revision and use
`gcloud run deploy app --source . --project aisum-hackathon-foxtrot --region us-central1 --quiet`.
No IAM bypass and no automatic workflow assumption. Deployment and hosted evidence
are recorded separately after execution, including any untested/blocked cases.
