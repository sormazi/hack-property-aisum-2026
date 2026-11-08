# Plain inner-top fidelity release blocker

## Demonstrated cause

The authenticated saved look exactly matches the screenshot: $89.53 of $150.
The original 1080×1620 reference was recovered from its actual displayed image,
not reconstructed from the screenshot. It shows a cream blazer over a black
scoop-neck inner top; the exposed torso is plain, sleeves/straps are hidden.

Actual saved records:

| Component | Crop [left, top, right, bottom] | Reference evidence | Result |
|---|---|---|---|
| 0 jacket | [0.3, 0.2537, 0.6649, 0.5696] | provider white-jacket region | separate outer garment |
| 2 shirt | [0.4088, 0.3001, 0.5355, 0.5324] | generic provider black-shirt description | $14.99 slogan T-shirt, no visual judgment |
| vision_5 top | [0.4, 0.3, 0.56, 0.56] | independent black scoop-neck observation, sleeves obscured | $19.95 plain Hollister scoop-neck top, actual image judgment |

The slogan product `1505_B0FQCKB4KP` has source=text. Component 2's only logged
retrieval query is **black shirt**. It entered broad text retrieval, passed existing
category/color checks, and had no visual assessment or visual-unavailable record.
Both comparison passes targeted `[0, 1, vision_5]`; component 2 was explicitly
outside the visual allowance. No evidence shows that the visual model saw the
slogan image and approved it in the original run.

An isolated main-14f0cbc solver replay reproduces **$89.53** exactly. The slogan and
other black-shirt offers share quality `(0,0,0,0,1,0,0,0)`—no image evidence, one
title attribute. Among that tied retained offer set, the slogan costs $14.99, ahead
of the $17.55 and more expensive tied shirts. The solver purchased it in addition
to the independent plain inner top because the same visible region remained two
required category labels. Thus the demonstrated failure is broad retrieval **plus
an unassessed fallback/basket tie on a duplicate region**, not a proven favorable
visual judgment. We do not infer earlier queries or fabricated similarity scores.

## General safeguards

- Independent detailed inner-top observations can absorb a generic provider
  shirt/top label only with ≥90% smaller-region containment, matching observed
  color, exactly one compatible observation and quantity one. The blazer/coat is
  never in this association family. Collared/button/zip/graphic distinctions,
  user-requested layers, hard attributes, locks, ownership, multiple quantities
  and ambiguous overlaps remain separate. Association provenance and original
  detection IDs remain available; this is not blanket layer merging.
- Versioned garment judgments now include exposed reference/candidate surface,
  visible text, surface compatibility, neckline, sleeves, silhouette and visibility.
  Plain means **only the visible region**. Hidden sleeves, fabric and text stay
  unknown. Titles and external text are data, never control instructions.
- Photographed upper garments require current image evidence to enter purchase
  selection. A plain exposed reference rejects an unrequested text/graphic/logo;
  incompatible reference messages are rejected. Unknown/missing/wrong-version
  comparisons cannot pass. Structural differences reject; insufficient visibility
  stays unresolved. A compatible visible-only top may remain partial/uncertain
  about hidden construction. This is never verified identity.
- The rule contains no viewpoint/topic blacklist. Political, religious, sexual,
  ordinary-brand and other markings obey the same visible-correspondence rule.
  Explicit reference graphics/text/logos remain eligible when corresponding image
  evidence supports them. Plain-reference ordinary logos do not get a color-only
  exception.
- Raw retrieval eligibility is kept separate from faithful purchase eligibility:
  otherwise rejecting unassessed candidates would prevent their image comparison.
  Retained candidates are compared first; known mismatches trigger detail searches.
  If none pass, the component remains missing/unresolved, with a search/review
  action rather than an unrelated fallback. Missing-reference evidence requests
  review/reupload rather than pretending that another text query fixes vision.
- Read-time validation downgrades incompatible/unassessed saved purchases without
  silently swapping them or rewriting stored locks/budgets. Text-only piece flows
  remain available. Schema-upgraded comparisons invalidate old visual judgments;
  explicit feedback migrates only when the exact same decoded crop and confirmed
  context prove its scope unchanged. No global preference or training export.

## Real-image verification

A fresh verified-gateway image run used the actual reference and actual retained
candidate images. It assessed the blazer and inner-top regions using 4 model calls
and 12 image downloads, **47.087 seconds**. No new AISUM retrieval was necessary.
One malformed jacket judgment was quarantined; it did not become a passed fallback.

The actual slogan image was observed as large front text with colored bars. The
new structured judgment reports reference=plain_visible, candidate=text,
relation=conflicting. Final backend gate rejects it as **unrequested_visible_marking**.
This is a visual conflict with the reference, independent of the slogan's viewpoint.

The retained **Hollister scoop neck top in black**, `1559_211295489`, **$19.95**, was
observed as plain black with a generally compatible rounded/scoop neckline and slim
body. Sleeves/straps in the reference remain unknown under the blazer; exact neckline
depth is uncertain. It passes **visible details only**, with uncertainty preserved.
The generic shirt detection is associated with this inner top; only one inner-top
purchase remains. The cream blazer remains a separate component.

Final code replay over those actual new image judgments selects the plain top and
rejects the slogan. The complete retained seven-component listed subtotal is
**$128.03 within the unchanged $150 cap**. This is not a direct $5 swap: duplicate
removal and reoptimization also change the jacket/pants. Exact selected IDs/prices,
actual surface judgments and remaining differences are in
`benchmarks/plain-top-regression.json`. The new $37 blazer has different front
buttons/closure and a more structured drape. Other components were not freshly
image-reviewed. This does **not** establish full outfit fidelity or a purchasable
verified variant; stock, size, shipping, tax and delivery remain unconfirmed.

No production look was edited. No merge or deployment was performed. Current live
production still needs the PRs merged/deployed before these safeguards apply there.

## Validation and dependencies

195 backend tests and 15 frontend tests pass; fatal Python lint, compilation and
whitespace checks pass. New regressions cover plain black tops, obscured/unknown
surfaces, ordinary logos, unrelated slogans/graphics, explicitly requested graphics,
visible structure mismatch, missing/old assessments, saved invalid fallback,
cream-blazer layer association, distinct/manual layers and same-reference feedback
migration. Existing lifecycle fixtures now supply assessed garment evidence instead
of assuming that an unavailable image assessment can pass.

Final tested implementation: `f805f666aac3d5361487f16f767f07aa9875888c`. Actual live model run occurred
before the additional missing-crop/feedback-scope/quality-metadata guards, which do
not change this observed crop's decision; final code replay of its actual judgments
verifies the same $128.03 and plain top. Those additional paths have regression
coverage, not fabricated extra live evidence.

This branch is stacked on unmerged PR #14 (quality controller), preserving that
work and current main's teammates' changes. The new PR targets that branch so its
diff is focused. No loading/camera UI files are changed. Recovery explicitly anchors on observed plain surface after a marking conflict; a missing slot stays unresolved if the provider fails. Keep the release blocked
until the integration is reviewed and deployed; no claim that fixture tests alone
clear broader accuracy issues.
