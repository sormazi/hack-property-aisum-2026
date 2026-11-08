# Scoped close alternatives when reference markings are unreadable

The purchase gate distinguishes a failed candidate assessment from an unavailable reference detail. An actually assessed plain upper garment can be a close alternative when its visible type, color, neckline, sleeves, fit and silhouette correspond, while a faint reference marking cannot be identified. This does not establish an identical graphic, product, variant or purchasable stock.

The exception is deliberately conservative: adequate candidate visibility; corresponding exposed regions; positive structure/silhouette/color axes; matching observed garment type, construction and fit; similar neckline, sleeves and silhouette; no other differing axes or critical differences; a plain candidate; and no user-selected must-match attributes. Unknown reference graphics remain unknown. When the model labels a small faint unreadable reference mark as a critical graphic mismatch, only a generic uncertainty description with explicitly unknown lettering and no transcribed text can qualify. Named or recognizable motifs, prominent graphics, known logos, candidate graphics, other critical differences and failed/uncertain candidate assessments do not qualify. Generic descriptions are checked conservatively; unfamiliar wording abstains.

The raw model verdict, observations and axes remain intact. Backend interpretation returns `match_kind=close_alternative`, concrete minor differences and the unresolved graphic identity. Existing frontend difference/uncertainty presentation is reused unchanged. The same interpretation is used by component acceptance, surface checks, ordinal grading and recovery decisions, so an unreadable reference mark does not separately veto an accepted alternative or force another search. No classification/model call, provider, timeout change, training or frontend change is added.

## Actual evidence

The retained $4 gray crewneck (`1555_sm261011112206220464703`) was visually reviewed against the original streetwear reference. It has the appropriate relaxed crewneck sweatshirt construction, dropped shoulders and ribbed cuffs/hem; the shade is darker and the candidate chest is plain. The reference marking is faint and unreadable. One actual judgment returned UNKNOWN; another returned CONTRADICTION solely for that marking while positively comparing the other visible features. Replaying both recorded actual candidate pools with the scoped policy selects the $4 sweatshirt and retains missing components. This is partial recovery, not a complete outfit or exact graphic match.

The independently assessed $32.79 blue half-zip sweater remains CONTRADICTION: the reference has a fitted cropped full-zip body; the candidate is relaxed, longer and half-zipped. This correction does not turn that different construction into a match.

Actual negative images reviewed again: blue Wonder Woman graphic tee, extreme baggy jeans and numbered/striped red shoulder bag. Replaying their retained evidence does not admit them: the graphic tee retains a recorded critical conflict; stale/malformed jeans/bag evidence remains unverified rather than being silently promoted. Existing actual-image reports document their earlier critical mismatches; this is not claimed as a fresh model assessment of those images.

## Checks

Run `.venv/bin/python -m unittest discover -s tests`, `npm --prefix tests/frontend test`, `uvx ruff check --select E9,F63,F7,F82 src tests scripts`, and `node --check static/app.js`. Verify `git diff --exit-code origin/main -- static tests/frontend` before release.

Targeted tests cover supported close alternatives with differences retained, unreadable marking overclaims, recognizable motifs, explicit graphics/construction/fit conflicts, unknown fit, must-match constraints, and failed/missing/uncertain assessment. Fixtures establish policy behavior; actual image review and fresh live search establish the separate practical outcome.
