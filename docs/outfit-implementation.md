# Outfit recreation implementation

## Checklist

- [x] Preserve FastAPI, plain JavaScript, AISUM MCP client, Firebase project/configuration.
- [x] Input validation, private JPEG/PNG upload, direct HTTPS URL fallback.
- [x] Bounded image search and one targeted refinement pass.
- [x] Integer USD cents, exact bounded selection, locks, owned pieces, unique IDs.
- [x] Category corrections/exclusions, swaps without silently changing other pieces.
- [x] Firestore jobs, idempotency keys, leases, error/progress states.
- [x] Saved looks, optimistic revision checks, owned/selected/locked persistence.
- [x] Revocable selected-outfit snapshots and independent personal versions.
- [x] New look seeded by a saved or owned piece.
- [ ] Hosted browser verification and runtime storage checks (record below).

## Modules and configuration

`products.py` validates AISUM products and normalizes prices. `selection.py` searches at
most eight categories with six candidates each. `search.py` coordinates AISUM.
`refinement.py` makes at most one bounded model call to propose short text queries;
model failure uses literal category descriptions. `jobs.py` owns persisted stages and
leases. `store.py` uses Firestore exclusively. `uploads.py` owns private image access.
`looks.py` enforces edits and projects narrow public snapshots. `main.py` wires routes.

Existing environment variables remain unchanged. Additional server variables:

- `REFERENCE_BUCKET`: private Cloud Storage bucket for temporary reference photos.
- `APP_ORIGIN`: exact HTTPS deployment origin, without a trailing slash.
- Google Application Default Credentials are supplied by Cloud Run's existing service
  account. Local development requires existing ADC or a Firestore emulator; there is
  no in-memory/SQLite fallback in production.

Never commit `.env`, `env.yaml`, service account files, Firebase tokens, or gateway keys.
Google web configuration still comes from `/api/firebase-config`. Every private route
validates Firebase identity and look/job ownership. Public routes are configuration,
capabilities, the shell, deliberately shared snapshots, and short-lived image access.

## Processing and cost bounds

A POST creates a durable job and returns 202. The browser advances the original job
with GETs. A transaction leases each stage, so repeated clicks or simultaneous polls
cannot issue duplicate calls. Refresh resumes from Firestore. If an instance dies
during an external search, an expired lease becomes an explicit interrupted failure,
rather than silently restarting a potentially billed call. Jobs do not run unattended
when the browser closes; reopen the app to continue. Deterministic look IDs prevent
multiple completions. At most one in-flight job and 20 new looks per user per UTC day;
30 photo uploads per day. Budget changes and swaps reuse the private saved shortlist.

Each job makes one image request; an infeasible result may trigger one model query
planning request (20-second timeout, 2,048 output/reasoning tokens) and up to three
text requests. Each tool call may retry once on RATE_LIMITED after its returned wait
(up to 30 seconds); a second rate limit stops that call. Thus the absolute tool bound
is eight calls including retries, and one model call. Each external tool wait is at
most 65 seconds; each workflow stage is capped at 140 seconds with a 180-second lease.
No scene/video tools, catalog extraction, unbounded agent loop, or model arithmetic.
Results survive model failure. Similarity ordering is used within each image category;
text alternatives are labelled and selected for lower prices without score comparison.

## Images and privacy

Uploads are validated by decoded file type, maximum 5 MB and 20 megapixels, resized
and re-encoded as JPEG to remove metadata. Objects remain private. An unguessable
256-bit bearer link allows AISUM temporary access for 15 minutes; it is invalidated
and the object deleted after the image-search stage, also on handled failures.
A private-bucket lifecycle rule deletes abandoned uploads after one day. The verified bucket soft-delete policy retains recoverable bytes for seven additional
days after logical deletion. These recovery copies remain private. Uploaded reference photos are
not retained with saved looks. The browser can keep its local preview until refresh.
Direct URLs stay private in their owner's look. Shared snapshots omit all reference
URLs, owner/account identifiers, candidate lists, owned/locked state, and search input.

A public snapshot includes only selected products, their categories, the look's chosen
name, and the full listed subtotal of those products. It does not disclose which
products the owner already owns. Creating another snapshot replaces the current
permission; revoking it invalidates access immediately. Personal versions have a new
owner/ID and no inherited share permission. Do not put personal information in a name
intended for sharing.

## Constraints and limitations

Only USD prices are supported, as specified in AISUM's actual product contract. Missing,
ambiguous, non-finite, negative, zero catalog prices, or over-precision prices are rejected. Text-search alternatives
must also contain a matching category word in the returned product name; unrelated
low-price matches are discarded. This is conservative and may omit valid ambiguous names. Returned links
are preserved exactly. Totals are listed item subtotals, without shipping or taxes.
No availability, size, fit, material, stock, or exact-product assertions are made.
The bounded shortlist may miss a cheaper product elsewhere in the catalog; “minimum”
means the minimum complete subtotal in the retained shortlist, respecting locks and
ownership. Photos with more than eight detections are explicitly rejected; use a photo with one person's outfit.
Category corrections relabel the detected group; they do not issue additional searches.
Personal shared versions initially have just the shared selected products; use a piece
as a seed for a new photo search to find alternatives.

The library loads up to 100 saved looks. Saved state changes autosave; Save look also
saves the edited name. No deletion UI, large wardrobe recognizer, or deferred social/
checkout features are included. A lease interrupted during search requires an explicit
new look. Uploaded references are not included in shared views.

## Verification record

Local: 26 meaningful Python tests passed for selection, invalid prices, duplicates,
locks, owned exclusions, swaps, ownership, shares/revocation/cloning, durable stage
resume, lease isolation, failures, empty results, rate limits, and timeouts.
JavaScript syntax check passed. Desktop input interface inspected in Chrome.

Pre-build gateway lookup: team limit $150; spend $0.03; available $149.97.
Development uses the existing Codex tools and does not consume the team's coding key.
Product searches do not consume the LLM allowance, per organizer documentation.
Final hosted checks, observed gateway delta, and any blockers are recorded after deploy.

## Event verification

Verified November 7, 2026 before development: organizer email sent November 6 at
11:28 PM Eastern says kickoff November 7 noon Eastern, submission November 8 noon
Eastern, and live presentations November 8 1 PM Eastern. This updates the older
rules' pitch-time entry. Rules v1.1 (November 2) define evaluation as November 8
4 PM Eastern through December 3 4 PM Eastern. Distinct genuine non-team Google
sign-ins count; artificial accounts or usage do not. Code stays private. No form
submission, outreach, acceptance of terms, or collaborator changes are part of this work.
