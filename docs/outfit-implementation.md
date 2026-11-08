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
- [x] Solid 3D outfit preview with six body slots and main-detection ranking.
- [x] Optional person focus box for image searches.
- [x] Authenticated garment endpoint and item-only image resolution.
- [x] Hosted browser verification and runtime storage checks (record below).

## Modules and configuration

`products.py` validates AISUM products, normalizes prices and ranks the main
detections. `selection.py` searches at most eight categories with six candidates each.
`search.py` coordinates AISUM. `refinement.py` makes at most one bounded model call to
propose short text queries; model failure uses literal category descriptions.
`jobs.py` owns persisted stages and leases. `store.py` uses Firestore exclusively.
`uploads.py` owns private image access. `garments.py` resolves and sanitizes one
selected product image for the preview. `looks.py` enforces edits and projects narrow
public snapshots. `static/hologram-slots.js` maps a look to body slots;
`static/hologram.js` owns the Three.js scene, solid mannequin, garment shells and the
static fallback. `main.py` wires routes.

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

## 3D outfit preview and garment images

The look board has a third, sticky preview column on wide screens. It shows a
procedurally built, matte display mannequin rotating through 360° in about 12
seconds, wearing the selected products. It is illustrative; it does not model
construction, size, or fit.

**Main-detection ranking.** `products.main_detections` keeps at most eight
categories. It deduplicates by category (keeping the detection whose best product
score is highest), ranks dress/top/bottom/shoe/outerwear/hat/glasses/sock categories
ahead of accessories, and uses product score and box area as tie-breakers. The old
"more than eight pieces" rejection is gone; accessories fill leftover slots only.
The optional focus box filters detections by their normalized box centre first. The
legacy seed path keeps the chosen seed and trims the ranked image groups to seven.

**Slot mapping.** `static/hologram-slots.js` is pure and browser-only. Included groups
with a usable `selected_id` map to `head` (hat, headband, hair accessory), `face`
(glasses), `torso` (shirts, tops and knitwear), `outer` (jacket, coat, cape), `full`
(dress, jumpsuit, tracksuit, swimsuit), `legs` (pants, shorts, skirt, leggings,
tights) and `feet` (shoe, sock). Bags, jewelry, watches and other accessories are
ignored on the mannequin. One piece per slot is kept, and all six slots can show.
A `full` piece fills torso and legs, so a separate bottom is hidden. The return value
is `[{slot, groupId, productId, name, imageUrl, category}]` in head-to-toe order.

**Rendering.** Three.js `0.160.0` is pinned in the page's import map and imported
asynchronously, so a slow or blocked CDN does not delay sign-in. The male and female
bodies use lathe torso profiles, smooth tapered legs, capsule arms/feet and hands, and
an egg-shaped head. A matte `MeshStandardMaterial` with hemisphere, key, fill and rim
lights replaces the previous hologram; there is no transparency, scanline, flicker or
glowing emitter. Drag rotates the mannequin; auto-spin resumes after three seconds.
`prefers-reduced-motion` disables auto-spin. The renderer is created lazily, capped at
`min(devicePixelRatio, 2)`, and there is one `WebGLRenderer`. The loop pauses when the
panel is hidden, the tab is hidden, or the stage is off-screen; a `ResizeObserver`
handles reflow. Sign-out calls `destroy()`, disposing geometries, materials and
textures. A blocked CDN, unavailable WebGL or context loss shows the static DOM
fallback with the same toggle and selected images in head-to-feet order.

**Garments and image resolution.** Each slot is a slightly inflated shell with
cylindrical UVs: front uses the product image, back uses a mirrored, dimmed copy.
`outer` is a cropped shell that leaves the lower top visible; `face` is a glasses band;
`full` spans torso and upper legs. Textures are fetched with the Firebase bearer token
from `GET /api/looks/{lid}/garment/{product_id}`, converted to blob URLs, loaded as
canvas textures, and the blob URLs are revoked. The endpoint first tries the product
page's **second distinct gallery image**, which is usually the item-only stock shot.
It fetches the page with a 10-second timeout, a 4 MB cap, no JavaScript execution, and
validates every redirect target with the same SSRF rules as reference photos. It reads
JSON-LD, `og:image`/Twitter cards, `img`/`data-src` attributes and inline image URLs,
skips logos/navigation/placeholders, and falls back to the stored image on any failure.
The chosen image is cached in-process for an hour. The result is then fetched with a
10-second timeout, 5 MB stream cap, JPEG/PNG/WebP only, decoded by Pillow, downscaled
to 1024 px, metadata-stripped, and re-encoded as PNG with
`Cache-Control: private, max-age=3600`; errors keep `no-store`. No MCP or LLM call is
made. Amazon and Shein currently return bot challenges instead of product HTML, so
their pages do not expose the second image to the server. For those images the client
detects a model/lifestyle shot by its skin-tone share, crops to the slot's garment
region, flood-fills the background (white or the border colour), and removes
skin-tone pixels when they are a minority of the foreground. The mannequin therefore
shows the garment rather than the whole model photo, although this is a heuristic, not
true garment segmentation. Missing or failed textures leave the bare mannequin.

**Layout and accessibility.** Wide screens use
`320px | minmax(0, 1fr) | minmax(300px, 360px)` with the preview sticky. At
1180 px and below the preview spans the top of the look board; at 860 px and below it
stacks between the reference and board, with a 360/340 px stage. The panel uses the
existing surface, line and radius tokens; the stage is dark. The toggle is two real
buttons with `aria-pressed`, keyboard focus uses the existing styles, and the body
choice is stored in `localStorage` (try/catch, default male). The canvas has
`role="img"` and an `aria-label` listing the pieces; the text list is the accessible
equivalent. The note reads "Illustrative preview — not a size or fit representation."

**Limitations.** The preview is a stylized projection of retailer photos. The
second-image resolver is best-effort and depends on a server-readable product page;
bot-challenged pages fall back to the stored image. The client crop/skin mask can cut
a garment that is itself skin-toned, can leave hair or other clothing, and cannot
reconstruct the back of a garment the retailer never photographed. The garment is a
body-shaped shell, so drape, closures, collars, sleeves and logos are approximate.
The focus box filters returned detections but still sends the full photo to AISUM. The
public shared view is not wired to the garment endpoint.

## Constraints and limitations

Only USD prices are supported, as specified in AISUM's actual product contract. Missing,
ambiguous, non-finite, negative, zero catalog prices, or over-precision prices are rejected. Text-search alternatives
must also contain a matching category word in the returned product name; unrelated
low-price matches are discarded. This is conservative and may omit valid ambiguous names. Returned links
are preserved exactly. Totals are listed item subtotals, without shipping or taxes.
No availability, size, fit, material, stock, or exact-product assertions are made.
The bounded shortlist may miss a cheaper product elsewhere in the catalog; “minimum”
means the minimum complete subtotal in the retained shortlist, respecting locks and
ownership. More than eight detections are reduced to the eight main categories:
detections are deduplicated by category, main outfit categories rank ahead of
accessories, and the highest product score breaks ties. The optional person focus
drops detections outside its rectangle before that ranking; it does not crop the
image sent to AISUM.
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
JavaScript syntax and tracked-source secret checks passed. The final source passes
all 26 tests. These exercise the budget engine against brute-force combinations,
not just mirrored implementation checks.

Pre-build gateway lookup: team limit $150; spend $0.03; available $149.97.
Development uses the existing Codex tools and does not consume the team's coding key.
Product searches do not consume the LLM allowance, per organizer documentation.
Hosted browser checks passed for a fresh Google sign-in, actual JPEG upload, real
AISUM image results, loaded product images and unchanged retailer links, exact
subtotals, category correction/exclusion, lock/replace, owned pieces, saving,
refresh/reopen, separate signed-out public viewing, revocation, and independent
personal copies. A saved owned piece seeded another real search. A job resumed after
refresh during processing. Direct-image-URL input also completed real searches.

Observed examples: initial five-product subtotal $118.00; one swap reduced it to
$104.00; owning the $22 jacket reduced it to $82.00 while preserving the chosen
replacement. The final conservative low-budget run reported a retained-shortlist
minimum of $51.11 and a $50.11 gap on a $1 budget. Raising the budget, selecting two
alternatives and explicitly excluding one category produced a five-piece $81.00
look ($21 + $11 + $25 + $15 + $9), leaving $69.00 of a $150 budget. Size and stock
were not asserted or independently verified.

The public snapshot displayed five deliberately selected products and a $104.00
full listed subtotal, without the owner's $82.00 new-purchase subtotal, reference,
email, owned flags, or shortlist. Revocation returned 404 in the separate session.
A personal copy was saved and renamed without changing the original. Private
look/job/library requests without Firebase authentication return 401. Anonymous
Firestore collection reads using the public web configuration return 403. Cross-user
ownership mutations and share boundaries are additionally covered by automated tests;
a second person's Google account was not used for testing. A production instance was
not forcibly crashed: refresh was verified in-browser; replacement-worker persistence
was checked through tests and a replacement Firestore client. Rate-limit, timeout,
empty-result and model-failure paths were tested with controlled test doubles rather
than deliberately disrupting the organizer's services.

Real Firestore transactions independently verified idempotent creation, conflicting
request-key rejection, one-active-job enforcement, and reloading a persisted job
through a replacement Store client. The runtime successfully wrote to the private
reference bucket; no live reference objects remained after processing. Bucket metadata
confirmed uniform access, enforced public-access prevention, one-day lifecycle deletion,
and seven-day soft-delete recovery retention. No IAM grants were changed.

Chrome desktop and actual 390 × 844 device emulation were visually checked. The mobile
page had clientWidth = scrollWidth = 390. Desktop and mobile verification screenshots
are delivered separately. The subtotal is placed above the reference image.

Gateway observations (shared team account, not a per-user estimate):

- Before browser tests: $0.025845072 spent.
- After four completed real job runs (including budget-failure/fix checks), three
  bounded model-planning passes, cached edits, swaps and sharing: $0.026361672 spent.
- Observed shared-spend increase during these checks: $0.000516600.
- Remaining allowance: $149.973638328 of $150.

No team coding-key requests were made. Shared-account deltas are observations, not
proof that no teammate made a simultaneous request. Cloud Run/Storage billing was
not visible under the supplied project's permissions, so no infrastructure-cost
estimate is claimed.

Browser testing found and fixed cached starter JavaScript, edits reverting a chosen
replacement, zero catalog prices, and unrelated/accessory text matches. Their fixes
are included in the PR with regression coverage. Earlier private test looks remain
as verification data; the saved “Reference look” is the final $81 example.

Deployed implementation commit: `900053442f9f60e5d5ca342e57f873abd8dd0ee2`.
Cloud Run ready revision: `app-00007-hd2`, serving 100% of traffic at the existing URL.
The later verification-documentation commit does not change runtime code.
The repository remains private; the implementation branch is `codex/outfit-recreation`.
The PR is reviewable and has not been merged. No required P0/P1 flow remains blocked.
The refresh-driven execution, shortlist limits, relabel-only category corrections,
reference deletion policy, and absence of a deletion UI remain documented limitations.

## 3D preview verification

Verified November 7, 2026 on a fresh clone of the updated `main` (merge commit
`c1c16cd`), branch `feature/hologram-mannequin`; nothing was deployed. The suite
passed 112 tests, including the new garment-endpoint tests (401, cross-owner 404,
product-not-in-look 404, non-image, private-IP, declared and streamed oversize,
second-image selection, logo filtering, fallback), focus-box/main-ranking tests, and
the slot-mapping tests run through Node against the real module. `node --check`
passed for `static/app.js`, `static/hologram.js`, `static/hologram-slots.js` and the
test harness.

In Chrome at `http://localhost:8000`, the redesigned board loaded with the preview as
a third column (measured 320 px | 476 px | 360 px at 1600 px). A saved look with
duplicate shoes, two bracelets, a hat, trousers and a shirt produced four mannequin
slots (head, top, bottom, shoes), one canvas, and no app/WebGL/shader console errors.
The solid mannequin showed the beanie, hoodie, red trousers and white shoes. The
hoodie’s retailer image is a model shot; the client crop and skin mask rendered the
garment rather than the whole person. A drag from 25–75% horizontally and 20–80%
vertically in the focus panel stored `{x1:0.25, y1:0.2, x2:0.75, y2:0.8}`; a stubbed
create request contained that exact `focus` object alongside the new costume fields.

The garment page resolver was exercised against the saved products:
`www.amazon.com` returned a 3.8 KB bot page with no product gallery, and the Shein
affiliate link redirected through tracking to a `/risk/challenge` captcha page. Both
therefore fell back to the stored image; the client crop/skin mask handled the model
shot. The resolver’s second-image and logo-filtering behaviour is covered with mocked
product pages, but a live accessible retailer page was not available among the saved
products, so no claim is made that a live second image was fetched. The 1180/860 px
preview breakpoints are CSS rules; this environment’s window resize did not change the
tab viewport, so they were not device-emulated in the new UI. The garment endpoint and
preview make no MCP or LLM calls; product-page and product-image fetches are direct
retailer HTTP requests. No infrastructure, IAM, Cloud Run or Firebase setting was
changed.

## Event verification

Verified November 7, 2026 before development: organizer email sent November 6 at
11:28 PM Eastern says kickoff November 7 noon Eastern, submission November 8 noon
Eastern, and live presentations November 8 1 PM Eastern. This updates the older
rules' pitch-time entry. Rules v1.1 (November 2) define evaluation as November 8
4 PM Eastern through December 3 4 PM Eastern. Distinct genuine non-team Google
sign-ins count; artificial accounts or usage do not. Code stays private. No form
submission, outreach, acceptance of terms, or collaborator changes are part of this work.
