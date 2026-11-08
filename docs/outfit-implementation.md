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
- [x] Rebuilt 3D hologram mannequin with parametric six-slot garments.
- [x] Optional person focus box for image searches.
- [x] Authenticated garment endpoint and label/image colour fallbacks.
- [x] Hosted browser verification and runtime storage checks (record below).

## Modules and configuration

`products.py` validates AISUM products, normalizes prices and ranks the main
detections. `selection.py` searches at most eight categories with six candidates each.
`search.py` coordinates AISUM. `refinement.py` makes at most one bounded model call to
propose short text queries; model failure uses literal category descriptions.
`jobs.py` owns persisted stages and leases. `store.py` uses Firestore exclusively.
`uploads.py` owns private image access. `garments.py` sanitizes one selected product
image for colour extraction. `looks.py` enforces edits and projects narrow public
snapshots. `static/hologram-slots.js` maps a look to body slots;
`static/garment-templates.js` maps every category to a template and label colour;
`static/hologram.js` owns the Three.js scene, rebuilt mannequin, parametric garments
and the static fallback. `main.py` wires routes.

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

## 3D hologram preview and parametric garments

The look board has a third, sticky preview column on wide screens. It shows a
procedurally built display mannequin rotating through 360° in about 12 seconds,
wearing template garments for the selected pieces. It is illustrative; it is not an
exact garment or a size/fit representation.

**Shared skeleton and body.** `static/hologram.js` defines one landmark skeleton
(base top, ankle, knee, hip, waist, chest, shoulder, neck, head centre/top) and
male/female radii. The body uses smooth lathe torso/hip profiles, tapered lathe legs
and arms, capsule feet and hands, shoulder caps and an egg-shaped head. The pieces are
transformed into place, normals are recomputed, and `BufferGeometryUtils` merges them
into one body surface when the addon is available (otherwise the parts draw as a
group). The figure is about 7.5–8 heads tall; the male has broader shoulders and a
straighter torso, the female a narrower waist and wider hips; the arms rest slightly
away from the torso and the feet have flat soles on a square plinth. The mannequin
rotates around the vertical axis through the base centre. The camera auto-frames the
full figure and base with about 8% clear on each side at every panel size.

**Hologram body.** The body keeps a cyan hologram shader (fresnel rim, scanlines and
reduced-motion-aware flicker) over a low-opacity solid inner pass; the square base has
a pulsing additive emitter ring. The body is deliberately lower opacity than the
garments so the outfit reads. Garment materials use a lighter hologram tint, mostly
opaque colour, `renderOrder` and `polygonOffset` to avoid sorting and z-fighting. Drag
rotates; auto-spin resumes after three seconds. Reduced motion stops auto-spin and
flicker. One renderer is created lazily, capped at `min(devicePixelRatio, 2)`, and
paused when the panel/tab is hidden or off-screen; `ResizeObserver` reframes it.
Sign-out disposes geometries/materials. A failed CDN or WebGL context shows the
same-panel static image fallback.

**Main-detection ranking and slots.** `products.main_detections` deduplicates by
category, keeps the highest product score, ranks main outfit categories ahead of
accessories, and keeps at most eight categories. The incoming provider guard still
requires reference review above sixteen raw/focused detections; the optional focus box
filters by detection-box centre first. The legacy seed path trims to seven image
groups plus the seed. `static/hologram-slots.js` maps included groups with a usable
selection to `head` (hat/headband/hair), `face` (glasses), `torso`, `outer`, `full`,
`legs` and `feet`; accessories are not drawn. One piece per slot and up to six slots
are shown; a full piece fills torso+legs. The returned piece includes `label` so the
garment colour can use the detection wording.

**Parametric garment library.** `static/garment-templates.js` maps every category in
`products.CATEGORIES` to a template or to “not drawn”. Templates cover t-shirt,
shirt/blouse, sweater/sweatshirt, cardigan, jacket (open front and lapels), coat, vest,
tank, dress (flared skirt), jumpsuit, pants, shorts, skirt, leggings, shoe, hat
(crown+brim) and glasses (thin frames). Each template is a set of inflated shells
fitted to the shared skeleton: torso lathes, tapered sleeves/legs, collars, cuffs,
lapels, flared skirts, shoe shapes, hats and frames. The result is a recognizable
silhouette and colour for every drawable slot even when no product image can load.
Colour is taken from the selected product image first: a slot-specific crop (head,
torso, outer, full, legs or feet) on a 64 px canvas, a flood-fill that removes the
background connected to the border using the sampled border colours as well as near
white, then k-means k=3 and the largest cluster. This keeps a white shoe or shirt in
the centre from being erased as background, and uses the item actually selected
rather than a noisy multi-item detection label. For the feet slot, a colour word in
the group label (about fifty common shades, including navy, burgundy, olive, camel,
charcoal, cream and denim) is preferred because shoes are often tiny or occluded in a
full-body product photo. The label is otherwise the fallback when the image cannot be
loaded, and neutral grey is the final fallback. Colours are cached per product and
slot. Simple material hints were not added; the hologram tint and lighting carry the
look.

**Garment endpoint.** `GET /api/looks/{lid}/garment/{product_id}` requires
`Depends(require_user)`, checks the product is a candidate in the owned look, and
fetches only the stored AISUM `image_url` (no retailer page scraping, no browser
emulation, no MCP/LLM calls). It enforces HTTPS, globally routable hosts, no redirects,
a 10-second timeout, a 5 MB stream cap and JPEG/PNG/WebP only; Pillow downscales to
1024 px, strips metadata and re-encodes PNG. A successful response is
`Cache-Control: private, max-age=3600`; errors keep `no-store`. The client fetches it
with the Firebase bearer token for the colour calculation. Product-photo textures are
not applied: the available AISUM images are often model/lifestyle shots, and the
conservative clean-product-shot texture path is optional; the template colour path
always renders.

**Layout and accessibility.** Wide screens use
`320px | minmax(0, 1fr) | minmax(300px, 360px)` with the preview sticky. At
1180 px and below the preview spans the top of the look board; at 860 px and below it
stacks between the reference and board, with a 360/340 px stage. The panel uses the
existing surface, line and radius tokens; the stage is dark. The toggle is two real
buttons with `aria-pressed`, keyboard focus uses the existing styles, and the body
choice is stored in `localStorage` (try/catch, default male). The canvas has
`role="img"` and an `aria-label` listing the pieces; the text list is the accessible
equivalent. The note reads "Illustrative preview — not a size or fit representation."

**Limitations.** The preview is a stylized approximation, not a garment reconstruction
or a fit/size representation. The templates simplify drape, collars, closures, sleeves
and logos; the silhouette is clothing-appropriate but not the exact product. Colour
comes from the label or a k-means estimate of a product image, which can be influenced
by a model, background or lighting; the neutral grey fallback is intentional.
Product-photo textures are not applied: the available AISUM images are often
model/lifestyle shots, and the conservative clean-product-shot texture path is
optional. The focus box filters returned detections but still sends the full photo to
AISUM. The public shared view is not wired to the preview or garment endpoint.

## Constraints and limitations

Only USD prices are supported, as specified in AISUM's actual product contract. Missing,
ambiguous, non-finite, negative, zero catalog prices, or over-precision prices are rejected. Text-search alternatives
must also contain a matching category word in the returned product name; unrelated
low-price matches are discarded. This is conservative and may omit valid ambiguous names. Returned links
are preserved exactly. Totals are listed item subtotals, without shipping or taxes.
No availability, size, fit, material, stock, or exact-product assertions are made.
The bounded shortlist may miss a cheaper product elsewhere in the catalog; “minimum”
means the minimum complete subtotal in the retained shortlist, respecting locks and
ownership. Up to sixteen raw/focused detections are accepted; more than sixteen
requires reference review. The survivors are deduplicated by category, main outfit
categories rank ahead of accessories, and the highest product score breaks ties; at
most eight categories are kept. The optional person focus drops detections outside
its rectangle before that ranking; it does not crop the image sent to AISUM.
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

Verified November 7, 2026 on `feature/hologram-v2`, rebuilt from upstream `849ed89`
(optional reference photo + Inspiration page). The port commit is `90e7e5c`; the
mannequin rebuild and endpoint simplification are the later working change. Nothing
was deployed. The full suite passed 136 tests, including the garment-endpoint security
cases (401, cross-owner 404, product-not-in-look 404, non-image, private-IP, declared
and streamed oversize), the category/template coverage, colour-word extraction,
slot-mapping tests through Node against the real modules, and the existing upstream
costume/recovery tests. `compileall`, `git diff --check`, and `node --check` on every
`static/*.js` passed.

In Chrome at `http://localhost:8000`, the preview auto-framed the full figure and base.
The male and female toggles produced the intended broad-shouldered/straight male and
narrow-waist/wider-hip female silhouettes; the pieces were the same across the toggle.
The saved look (hat, top, trousers, shoes) and a six-slot synthetic look (hat, glasses,
shirt, open jacket, trousers, shoes) rendered with one canvas and no app/WebGL/shader
console errors. The six-slot look showed the glasses frames, the open jacket with the
red shirt strip, the hat, trousers and shoes. A dress synthetic look rendered the
bodice and flared skirt. An image-failure synthetic look (fake product ids, no label
colour) rendered neutral solid-colour templates instead of failing. Swapping the
shirt from the hoodie candidate to the black tee changed the garment from dark red to
black with the same single canvas, confirming the productId diff path. A drag rotated
the mannequin and auto-spin resumed after three seconds.

Reduced motion was measured in an offscreen same-origin frame using the real module:
silhouette alpha was identical after 2.6 s with reduce (delta 0.000) and changed
without it (0.464), confirming auto-spin stopped. The WebGL-off test overrode
`HTMLCanvasElement.getContext` to return null: no canvas was created, the fallback note
appeared, and the four selected images stacked head-to-feet. A 390 × 844 same-origin
frame using the real stylesheet reported `clientWidth = scrollWidth = 371`, a 340 px
stage, static preview, and reference → preview → board order. Front/side/back
screenshots were captured for both mannequins (six images). The browser window resize
tool does not change this tab's viewport in this environment, so the mobile check used
the same-origin frame rather than full device emulation.

Gateway budget: two final reads reported $2.73 and then $2.84 spent (app key +
Claude Code key together). The preview, endpoint and template code make no MCP or LLM
calls, and no AISUM search or model request was made for these checks. The observed
spend reflects this coding session on the shared Claude Code key, not the feature; it
is an observation, not proof about concurrent teammate use. No infrastructure, IAM, Cloud
Run or Firebase setting was changed.

## Event verification

Verified November 7, 2026 before development: organizer email sent November 6 at
11:28 PM Eastern says kickoff November 7 noon Eastern, submission November 8 noon
Eastern, and live presentations November 8 1 PM Eastern. This updates the older
rules' pitch-time entry. Rules v1.1 (November 2) define evaluation as November 8
4 PM Eastern through December 3 4 PM Eastern. Distinct genuine non-team Google
sign-ins count; artificial accounts or usage do not. Code stays private. No form
submission, outreach, acceptance of terms, or collaborator changes are part of this work.
