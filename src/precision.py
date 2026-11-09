"""Precision policy: evidence first, independent from budget and purchasing truth."""

import re
from copy import deepcopy
from typing import Literal
from pydantic import Field
from .components import StrictModel

POLICY_VERSION = "precision-policy-v3-occluded-unknown-contract"
Mode = Literal["RECREATE_REFERENCE", "ADAPT_TO_OCCASION"]
Status = Literal["MATCH", "CONTRADICTION", "UNKNOWN"]


class ItemEvidence(StrictModel):
    garment_type: str | None = Field(default=None, max_length=120)
    construction: Literal[
        "collared_button_front",
        "crew_neck_tee",
        "scoop_top",
        "blazer",
        "jeans",
        "other",
        "unknown",
    ] = "unknown"
    silhouette: str | None = Field(default=None, max_length=160)
    length: str | None = Field(default=None, max_length=120)
    proportions: str | None = Field(default=None, max_length=160)
    fit: Literal["fitted", "regular", "relaxed", "extreme_baggy", "unknown"] = "unknown"
    neckline: str | None = Field(default=None, max_length=120)
    collar: str | None = Field(default=None, max_length=120)
    sleeves: str | None = Field(default=None, max_length=120)
    straps: str | None = Field(default=None, max_length=120)
    closures: str | None = Field(default=None, max_length=120)
    color: str | None = Field(default=None, max_length=120)
    color_placement: str | None = Field(default=None, max_length=160)
    graphics: Literal["none_visible", "graphic", "text", "logo", "unknown"] = "unknown"
    motif: str | None = Field(default=None, max_length=160)
    graphic_placement: str | None = Field(default=None, max_length=120)
    graphic_scale: str | None = Field(default=None, max_length=120)
    pattern: str | None = Field(default=None, max_length=120)
    texture: str | None = Field(default=None, max_length=120)
    hardware: str | None = Field(default=None, max_length=160)
    watch_shape: Literal["round", "rectangular", "other", "unknown"] = "unknown"
    belt_style: Literal["ordinary", "tactical", "unknown"] = "unknown"
    visibility: Literal["adequate", "partial", "insufficient"] = "insufficient"
    unknown_attributes: list[str] = Field(default_factory=list, max_length=12)


class Difference(StrictModel):
    attribute: str = Field(max_length=80)
    severity: Literal["critical", "minor", "unknown"]
    visibility_basis: Literal["observed_same_region", "occluded_or_unknown"] = (
        "occluded_or_unknown"
    )
    reference_observation: str = Field(max_length=250)
    candidate_observation: str = Field(max_length=250)


class PrecisionEvidence(StrictModel):
    status: Status
    same_visible_region: bool | None = None
    reference: ItemEvidence
    candidate: ItemEvidence
    checked_attributes: list[str] = Field(max_length=16)
    differences: list[Difference] = Field(default_factory=list, max_length=12)
    unknowns: list[str] = Field(default_factory=list, max_length=12)


class OutfitIssue(StrictModel):
    component_ids: list[str] = Field(max_length=16)
    severity: Literal["critical", "minor", "unknown"]
    detail: str = Field(max_length=350)


class OutfitEvidence(StrictModel):
    status: Status
    checked_component_ids: list[str] = Field(max_length=16)
    issues: list[OutfitIssue] = Field(default_factory=list, max_length=16)
    missing_reference_components: list[str] = Field(default_factory=list, max_length=16)
    layer_relations: list[str] = Field(default_factory=list, max_length=16)
    style_interpretation: str | None = Field(default=None, max_length=200)


# Free-text checked attributes reported by the model ("Exposed upper-leg fit",
# "shaft length", "lace-up closure") mapped to ItemEvidence fields. A mapped name is
# only a claim that the field was checked: the gate still requires an observed value
# for that field on BOTH the reference and the candidate before it counts.
_CHECK_KEYWORDS = (
    ("fit", ("fit", "thigh", "bagg", "volume", "leg width")),
    ("silhouette", ("silhouette", "shape", "flare", "cut", "toe")),
    ("proportions", ("proportion", "heel", "platform", "sole", "rise")),
    ("length", ("length", "shaft", "crop", "hem")),
    ("construction", ("construction", "type", "structure")),
    ("neckline", ("neck(?!lace)",)),
    ("collar", ("collar", "lapel")),
    ("sleeves", ("sleeve",)),
    ("closures", ("closure", "zip", "button", "lace", "placket")),
    ("straps", ("strap",)),
    ("hardware", ("hardware", "buckle", "stud", "case")),
    ("watch_shape", ("watch face", "dial shape", "case shape", "watch shape")),
    ("belt_style", ("belt style", "belt construction")),
    ("graphics", ("graphic", "motif", "surface")),
)
_LEGACY_AXES = {
    "type_structure": "construction",
    "silhouette_fit": "silhouette",
    "graphic_motif": "graphics",
    "pattern_texture_hardware": "hardware",
}


def canonical_checks(attributes):
    checked = set()
    for raw in attributes:
        key = str(raw).lower().strip().replace(" ", "_")
        checked.add(key)
        if key in _LEGACY_AXES:
            checked.add(_LEGACY_AXES[key])
            continue
        text = key.replace("_", " ").replace("-", " ")
        for field, words in _CHECK_KEYWORDS:
            # Keywords are plain words, except the neckline lookahead (not "necklace").
            if any(re.search(r"\b" + w, text) for w in words):
                checked.add(field)
    return checked


_LIGHT = re.compile(r"\b(pale|light|baby|pastel|ice|icy|powder|sky|cream|ivory|white)\b")
_DARK = re.compile(r"\b(navy|dark|deep|charcoal|black|midnight|brown|chocolate|burgundy)\b")


def lightness(color):
    """light/dark for a single observed color; None when mixed or multicolor."""
    text = (color or "").lower()
    if not text or "," in text or " and " in text or "/" in text or "multi" in text:
        return None
    light, dark = bool(_LIGHT.search(text)), bool(_DARK.search(text))
    return "light" if light and not dark else "dark" if dark and not light else None


def policy_mode(override=None):
    from . import config

    return override or config.QUALITY_POLICY


def applies(group):
    return bool(group.get("crop")) or group.get("reference_detected") is True


def reference_surface_alternative(v, group):
    """An assessed plain candidate need not reproduce an unreadable reference mark.

    This is a scoped close-alternative decision, not a replacement model verdict.
    All observable structure must correspond; candidate uncertainty cannot pass.
    """
    from .fidelity import UPPER

    if group.get("category") not in UPPER or group.get("must_match"):
        return False
    try:
        e = PrecisionEvidence.model_validate(v.get("precision")).model_dump()
    except ValueError:
        return False
    r, c, s = e["reference"], e["candidate"], v.get("surface") or {}
    observable = ("garment_type", "fit", "neckline", "sleeves", "color")
    import re

    motif = (r["motif"] or "").lower()
    # Only generic uncertainty descriptions qualify. Named/recognizable motifs
    # must not disappear merely because their lettering is illegible.
    generic_marking_words = set(
        "small faint subtle slight blurred unidentifiable gray grey white pale light partly partially obscured chest upper center centered central marking markings mark text print graphic or and exact wording words lettering content unclear unreadable illegible not readable is visible a the at on with in appears appear to be unknown".split()
    )
    motif_is_unspecified = (
        bool(motif) and set(re.findall(r"[a-z]+", motif)) <= generic_marking_words
    )
    transcribed = (s.get("reference_visible_text") or "").lower()
    placeholder_text = (
        len(re.findall(r"[a-z]+", transcribed)) > 1
        and set(re.findall(r"[a-z]+", transcribed)) <= generic_marking_words
        and any(word in transcribed for word in ("unreadable", "illegible", "unclear"))
    )
    unreadable_mark = (
        r["graphics"] in {"graphic", "text"}
        and (r["graphic_scale"] or "").lower() == "small"
        and motif_is_unspecified
        and "faint" in motif
        and any(word in motif for word in ("unclear", "unreadable", "illegible"))
        and (not transcribed or placeholder_text)
    )
    reference_unknown = (
        r["graphics"] == "unknown"
        and s.get("reference") == "unknown"
        and (not motif or motif_is_unspecified)
    )
    if not (reference_unknown or unreadable_mark):
        return False

    def marking_difference(d):
        return d["attribute"].lower().strip() in {
            "chest surface",
            "visible chest surface",
        } or any(
            word in d["attribute"].lower()
            for word in ("graphic", "text", "print", "logo", "marking", "motif")
        )

    def minor_attribute(*words):
        return any(
            d["severity"] == "minor"
            and any(word in d["attribute"].lower() for word in words)
            for d in e["differences"]
        )

    def light_neutral(color):
        color = color.lower().replace("grey", "gray")
        return color in {
            "white",
            "off-white",
            "off white",
            "ivory",
            "cream",
            "light gray",
            "pale gray",
            "very light gray",
        }

    color_corresponds = v.get("axes", {}).get("color_placement") == "similar" or (
        minor_attribute("color", "shade")
        and light_neutral(r["color"] or "")
        and light_neutral(c["color"] or "")
    )
    fit_corresponds = r["fit"] == c["fit"] or (
        r["fit"] in {"fitted", "regular", "relaxed"}
        and c["fit"] in {"fitted", "regular", "relaxed"}
        and minor_attribute("fit")
    )
    return bool(
        v.get("status") in {"assessed", "uncertain"}
        and (v.get("status") == "assessed" or reference_unknown)
        and v.get("foreground_isolated")
        and v.get("grade") in {"close", "partial"}
        and (e["status"] in {"MATCH", "UNKNOWN"} or unreadable_mark)
        and e["same_visible_region"] is True
        and r["visibility"] != "insufficient"
        and c["visibility"] == "adequate"
        and not any(
            re.search(
                r"\b(type|construction|neckline|sleeves?|fit|silhouette|color)\b",
                a.lower(),
            )
            for a in c["unknown_attributes"]
        )
        and all(
            r[k] not in (None, "", "unknown", "other")
            and c[k] not in (None, "", "unknown", "other")
            for k in observable
        )
        and r["construction"] == c["construction"]
        and r["construction"] != "unknown"
        and fit_corresponds
        and color_corresponds
        and c["graphics"] == "none_visible"
        and s.get("candidate") == "plain_visible"
        and s.get("relation")
        in ({"unknown", "conflicting"} if unreadable_mark else {"unknown"})
        and s.get("visibility") == "visible_region_only"
        and all(s.get(k) == "similar" for k in ("neckline", "sleeves", "silhouette"))
        and all(
            v.get("axes", {}).get(k) == "similar"
            for k in ("type_structure", "silhouette_fit")
        )
        and not any(
            a == "different"
            for k, a in v.get("axes", {}).items()
            if k not in {"graphic_motif", "color_placement", "distinctive_details"}
        )
        and (v.get("axes", {}).get("graphic_motif") != "different" or unreadable_mark)
        and (
            v.get("axes", {}).get("distinctive_details") != "different"
            or unreadable_mark
        )
        and e["checked_attributes"]
        and (reference_unknown or any(marking_difference(d) for d in e["differences"]))
        and all(
            d["severity"] == "minor"
            or (d["severity"] == "unknown" and d["visibility_basis"] == "occluded_or_unknown")
            or (
                marking_difference(d)
                and (d["severity"] == "unknown" or unreadable_mark)
            )
            for d in e["differences"]
        )
    )


def component(product, group):
    from .visual import visual_value

    answer = dict(
        component_id=group["id"],
        candidate_id=(product or {}).get("id"),
        status="UNKNOWN",
        reason="candidate_unassessed",
        critical_conflicts=[],
        minor_differences=[],
        unknowns=[],
        provenance="actual_image_region_comparison",
        policy_version=POLICY_VERSION,
    )
    if not product:
        answer["reason"] = "no_selected_candidate"
        return answer
    if visual_value(product, group) is None:
        old = product.get("visual", {}).get(group["id"], {})
        if (
            old.get("provenance") == "actual_image_region_comparison"
            and old.get("status") == "assessed"
            and old.get("foreground_isolated")
            and old.get("grade") == "poor"
            and old.get("image_url") == product.get("image_url")
            and old.get("reference_key") == group.get("visual_reference_key")
            and any(
                old.get("axes", {}).get(k) == "different"
                for k in ("type_structure", "graphic_motif")
            )
        ):
            answer.update(
                status="CONTRADICTION",
                reason="recorded_critical_conflict_requires_recheck",
                critical_conflicts=[
                    dict(
                        attribute="recorded_type_or_graphic",
                        severity="critical",
                        reference_observation="Prior actual reference-region comparison",
                        candidate_observation=d,
                    )
                    for d in old.get("differences", [])
                ],
                model=old.get("model"),
                preprocessing_version=old.get("version"),
            )
            return answer
        answer["reason"] = product.get("visual_unavailable", {}).get(
            group["id"], "no_current_image_evidence"
        )
        return answer
    v = product.get("visual", {}).get(group["id"], {})
    if not v.get("precision"):
        answer["reason"] = "precision_evidence_missing"
        return answer
    try:
        e = PrecisionEvidence.model_validate(v["precision"]).model_dump()
    except ValueError:
        answer["reason"] = "invalid_precision_schema"
        return answer
    ref, cand = e["reference"], e["candidate"]
    answer.update(
        reference_evidence=ref,
        candidate_evidence=cand,
        unknowns=e["unknowns"],
        checked_attributes=e["checked_attributes"],
        model=v.get("model"),
        preprocessing_version=v.get("version"),
        minor_differences=[d for d in e["differences"] if d["severity"] == "minor"],
    )
    critical = [
        d
        for d in e["differences"]
        if d["severity"] == "critical"
        and d["visibility_basis"] == "observed_same_region"
        and ref["visibility"] != "insufficient"
        and cand["visibility"] != "insufficient"
        and d["attribute"] not in ref["unknown_attributes"] + cand["unknown_attributes"]
    ]
    if (
        e["same_visible_region"] is True
        and ref["visibility"] != "insufficient"
        and cand["visibility"] != "insufficient"
    ):
        pairs = []
        if any(
            v.get("axes", {}).get(k) == "different"
            for k in ("type_structure", "graphic_motif")
        ):
            critical += [
                dict(
                    attribute="image_type_or_motif",
                    severity="critical",
                    reference_observation="Current actual image-region comparison",
                    candidate_observation=d,
                )
                for d in v.get("differences", [])
            ][:2]
        if (
            ref["construction"] == "collared_button_front"
            and cand["construction"] == "crew_neck_tee"
        ):
            pairs.append(("construction", ref["construction"], cand["construction"]))
        if ref["graphics"] == "none_visible" and cand["graphics"] in {
            "graphic",
            "text",
            "logo",
        }:
            pairs.append(("visible_graphics", ref["graphics"], cand["graphics"]))
        if ref["fit"] in {"fitted", "regular"} and cand["fit"] == "extreme_baggy":
            pairs.append(("visible_fit", ref["fit"], cand["fit"]))
        ref_tone, cand_tone = lightness(ref.get("color")), lightness(cand.get("color"))
        if ref_tone and cand_tone and ref_tone != cand_tone:
            # Pale blue versus navy is a different visible color, not a shade.
            pairs.append(("color_lightness", ref.get("color"), cand.get("color")))
        if ref["belt_style"] == "ordinary" and cand["belt_style"] == "tactical":
            pairs.append(("belt_hardware", ref["belt_style"], cand["belt_style"]))
        if (
            ref["watch_shape"] in {"rectangular", "round"}
            and cand["watch_shape"] in {"rectangular", "round"}
            and ref["watch_shape"] != cand["watch_shape"]
        ):
            pairs.append(("watch_shape", ref["watch_shape"], cand["watch_shape"]))
        critical += [
            dict(
                attribute=k,
                severity="critical",
                reference_observation=a,
                candidate_observation=b,
            )
            for k, a, b in pairs
        ]
    checked = canonical_checks(e["checked_attributes"])
    category = group.get("category")
    structural = (
        {"fit", "silhouette", "proportions"}
        if category in {"pants", "jeans", "skirt", "shorts"}
        else {"length", "silhouette", "proportions", "closures", "hardware", "straps"}
        if category == "shoe"
        else {"hardware", "belt_style"}
        if category == "belt"
        else {"watch_shape", "shape", "hardware"}
        if category == "watch"
        else {"silhouette", "shape", "straps", "hardware"}
        if category == "bag"
        else {"construction", "neckline", "collar", "sleeves", "silhouette"}
    )

    def observed_attribute(key):
        aliases = {"shape": "silhouette"}
        key = aliases.get(key, key)
        return ref.get(key) not in (None, "unknown", "other", "") and cand.get(
            key
        ) not in (
            None,
            "unknown",
            "",
        )

    enough_checks = any(observed_attribute(k) for k in checked & structural)
    if category == "watch":
        enough_checks = (
            enough_checks
            and ref["watch_shape"] != "unknown"
            and cand["watch_shape"] != "unknown"
        )
    if category == "belt":
        enough_checks = (
            enough_checks
            and ref["belt_style"] != "unknown"
            and cand["belt_style"] != "unknown"
        )
    surface_gap = None
    if category in {
        "shirt",
        "top",
        "t-shirt",
        "blouse",
        "tank top",
        "jacket",
        "coat",
        "sweater",
        "sweatshirt",
        "hoodie",
        "cardigan",
        "vest",
        "bag",
    }:
        # The candidate's own front must be observed. An unreadable REFERENCE marking
        # is unknown: it is neither a requirement for a graphic nor for a plain front.
        # A candidate that adds its own visible graphic/text/logo still needs the
        # reference to show a marking; that stays unverified rather than a match.
        if cand["graphics"] == "unknown":
            surface_gap = "candidate_surface_unobserved"
        elif ref["graphics"] == "unknown" and cand["graphics"] != "none_visible":
            surface_gap = "candidate_marking_without_reference_support"
        enough_checks = enough_checks and surface_gap is None
    # Unknown-severity differences grounded in occluded/unshared areas are disclosed
    # unknowns, not mismatches. One the model observed but could not grade stays
    # unverified.
    unresolved_observed = [
        d
        for d in e["differences"]
        if d["severity"] == "unknown"
        and d["visibility_basis"] == "observed_same_region"
    ]
    occluded_unknowns = [
        d["attribute"]
        for d in e["differences"]
        if d["severity"] == "unknown"
        and d["visibility_basis"] != "observed_same_region"
    ]
    if occluded_unknowns:
        answer["unknowns"] = list(
            dict.fromkeys(list(answer["unknowns"]) + occluded_unknowns)
        )
    if reference_surface_alternative(v, group):
        answer.update(
            status="MATCH",
            reason="supported_close_alternative_reference_marking_unknown",
            unknowns=list(
                dict.fromkeys(
                    answer["unknowns"]
                    + [
                        "Reference marking is unreadable; candidate has no visible marking. Graphic identity is not verified."
                    ]
                )
            ),
            match_kind="close_alternative",
        )
    elif critical:
        answer.update(
            status="CONTRADICTION",
            reason="observable_critical_conflict",
            critical_conflicts=critical,
        )
    elif (
        e["same_visible_region"] is True
        and enough_checks
        and (visual_value(product, group) or 0) >= 2
        and e["checked_attributes"]
        and ref["garment_type"]
        and cand["garment_type"]
        and ref["visibility"] != "insufficient"
        and cand["visibility"] != "insufficient"
        and not unresolved_observed
        and (
            (e["status"] == "MATCH" and v.get("status") == "assessed")
            or (
                # The model's own top-level verdict flips to UNKNOWN when a REFERENCE
                # detail is unreadable (observed live: same plain sweatshirt, MATCH
                # one run, UNKNOWN the next). If its itemised evidence attributes
                # every unknown to an unobservable area and lists no conflict, the
                # unreadable detail is not a requirement. Never overrides CONTRADICTION.
                e["status"] == "UNKNOWN"
                and v.get("status") in {"assessed", "uncertain"}
                and (occluded_unknowns or ref.get("graphics") == "unknown")
            )
        )
    ):
        answer.update(
            status="MATCH",
            reason="supported_close_alternative_reference_detail_unobservable"
            if e["status"] == "UNKNOWN"
            else "supported_close_alternative"
            if answer["minor_differences"]
            else "supported_visible_correspondence",
        )
    else:
        answer["reason"] = surface_gap or "uncertain_or_incomplete_precision_evidence"
    return answer


def selected_assessments(result):
    rows = []
    for g in result["groups"]:
        if not g["included"]:
            continue
        purchases = g.get("selected_purchases") or (
            [dict(product_id=g["selected_id"])] if g.get("selected_id") else []
        )
        pool = {p["id"]: p for p in g["candidates"]}
        evaluated = {pid: component(p, g) for pid, p in pool.items()}
        checks = [
            evaluated.get(p["product_id"]) or component(None, g) for p in purchases
        ]
        if not checks:
            checks = [component(None, g)]
        status = (
            "CONTRADICTION"
            if any(c["status"] == "CONTRADICTION" for c in checks)
            else "MATCH"
            if all(c["status"] == "MATCH" for c in checks)
            else "UNKNOWN"
        )
        candidates = list(evaluated.values())
        conflicts = [c for c in candidates if c["status"] == "CONTRADICTION"]
        matches = [c for c in candidates if c["status"] == "MATCH"]
        if status == "MATCH":
            problem = "accepted"
        elif status == "CONTRADICTION":
            problem = "ranking_selected_contradiction"
        elif matches:
            problem = "budget_or_purchase_constraints"
        elif not candidates:
            problem = "retrieval_no_candidates"
        elif all(c["status"] == "CONTRADICTION" for c in candidates):
            problem = "no_retained_faithful_candidate"
        else:
            problem = "evidence_incomplete"
        rows.append(
            dict(
                component_id=g["id"],
                required=g.get("required", True),
                status=status,
                checks=checks,
                problem_type=problem,
                rejected_evidence=conflicts[:4],
                retained_match_count=len(matches),
                unassessed_candidate_count=sum(
                    c["status"] == "UNKNOWN" for c in candidates
                ),
            )
        )
    return rows


def whole_gate(result, assessments, review=None):
    required = {a["component_id"] for a in assessments if a["required"]}
    contradictions = [
        a["component_id"] for a in assessments if a["status"] == "CONTRADICTION"
    ]
    unknown = [
        a["component_id"]
        for a in assessments
        if a["required"] and a["status"] != "MATCH"
    ]
    base = dict(
        status="UNKNOWN",
        recommended=False,
        reason="required_components_unverified",
        unresolved_component_ids=unknown,
        critical_component_ids=contradictions,
        review=review,
        inventory_certainty="tentative_not_user_confirmed",
    )
    if contradictions:
        base.update(status="CONTRADICTION", reason="component_veto")
        return base
    if unknown or not result.get("feasible"):
        return base
    try:
        e = OutfitEvidence.model_validate(review or {}).model_dump()
    except ValueError:
        base["reason"] = "whole_outfit_review_unavailable"
        return base
    if any(
        set(i["component_ids"]) - set(a["component_id"] for a in assessments)
        for i in e["issues"]
    ):
        base["reason"] = "invalid_outfit_component_scope"
        return base
    if (
        any(i["severity"] == "critical" for i in e["issues"])
        or e["status"] == "CONTRADICTION"
    ):
        base.update(status="CONTRADICTION", reason="whole_outfit_veto")
        return base
    if (
        e["status"] == "MATCH"
        and required.issubset(e["checked_component_ids"])
        and not e["missing_reference_components"]
        and not any(i["severity"] == "unknown" for i in e["issues"])
    ):
        base.update(
            status="MATCH",
            recommended=True,
            reason="component_and_outfit_gates_passed",
            inventory_certainty="image_review_tentative",
        )
    else:
        base["reason"] = "whole_outfit_or_inventory_uncertain"
    return base


def contract(
    result,
    budget,
    *,
    matching_mode="RECREATE_REFERENCE",
    occasion="",
    review=None,
    policy=None,
    search_records=None,
):
    mode = policy_mode(policy)
    assessments = selected_assessments(result)
    whole = whole_gate(result, assessments, review)
    would_recommend = whole["recommended"]
    if mode != "enforce":
        whole["recommended"] = False
        whole["reason"] = (
            "shadow_only_no_recommendation"
            if mode == "shadow"
            else "quality_policy_disabled_unverified"
        )
    records = (
        search_records if search_records is not None else result.get("filters", [])
    )
    attempted = sorted(
        {
            r["provider"]
            for r in records
            if r.get("provider") and (r.get("query") or r.get("stage_timings"))
        }
    )
    searched = sorted(
        {
            r["provider"]
            for r in records
            if r.get("provider")
            and r.get("status") == "searched"
            and (r.get("query") or r.get("stage_timings"))
        }
    )
    accepted = [a["component_id"] for a in assessments if a["status"] == "MATCH"]
    return dict(
        result_state="recommended"
        if whole["recommended"]
        else "partial"
        if accepted
        else "abstained",
        message="Recommended recreation based on the recorded evidence."
        if whole["recommended"]
        else "No reliable match found in the sources searched for unresolved requirements; accepted pieces are partial."
        if searched
        else "No recommended recreation; evidence or provider access remains unresolved.",
        sources_searched=searched,
        sources_attempted=attempted,
        policy_version=POLICY_VERSION,
        would_recommend=would_recommend,
        policy_mode=mode,
        matching_mode=matching_mode,
        inventory=dict(
            status=whole["inventory_certainty"], not_detection_ground_truth=True
        ),
        components=assessments,
        whole_outfit=whole,
        purchasing=deepcopy(
            result.get("purchase_verification", {"status": "unconfirmed"})
        ),
        budget=dict(
            confirmed_cents=budget,
            subtotal_cents=result.get("total_cents"),
            feasible=bool(result.get("feasible")),
            budget_changed=False,
        ),
        accepted_component_ids=[
            a["component_id"] for a in assessments if a["status"] == "MATCH"
        ],
        abstained_component_ids=[
            a["component_id"] for a in assessments if a["status"] != "MATCH"
        ],
        context=dict(
            user_confirmed_context=occasion or None,
            inferred_style=(review or {}).get("style_interpretation"),
            inferred_status="tentative",
            precedence="visible_reference_then_user_confirmed_context_then_tentative_inference",
        ),
        adaptation=dict(
            explicit_choice=matching_mode == "ADAPT_TO_OCCASION",
            requested_context=occasion
            if matching_mode == "ADAPT_TO_OCCASION"
            else None,
            departures=[
                d
                for a in assessments
                for c in a["checks"]
                for d in c["minor_differences"]
            ],
            note="No inferred dress code or unauthorized garment substitutions.",
        ),
    )


def review_scope(groups, matching_mode="RECREATE_REFERENCE", occasion=""):
    """Whole-image scope excludes presentation text and volatile quote confirmation."""
    import hashlib, json

    rows = []
    for g in groups:
        selected = {p["product_id"] for p in g.get("selected_purchases", [])} | {
            g.get("selected_id")
        }
        row = {
            k: g.get(k)
            for k in (
                "id",
                "category",
                "included",
                "required",
                "quantity",
                "unit",
                "crop",
                "attributes",
                "must_match",
                "reference_features",
                "selected_id",
                "selected_purchases",
            )
        }
        row["selected_images"] = [
            dict(
                id=p["id"],
                image_url=p.get("image_url"),
                variant_id=p.get("variant_id"),
                visual=p.get("visual", {}).get(g["id"]),
            )
            for p in g["candidates"]
            if p["id"] in selected
        ]
        rows.append(row)
    return hashlib.sha256(
        json.dumps([rows, matching_mode, occasion], sort_keys=True).encode()
    ).hexdigest()


def region_recheck(group, focus=None):
    """One geometric recheck when the current crop contains no usable target details."""
    if (
        not group.get("included", True)
        or not group.get("crop")
        or group.get("crop_recovery")
        or group.get("locked")
        or group.get("owned")
        or str(group.get("reference_provenance", "")).startswith("user")
        or group.get("reference_requirement_source") == "user_requested_component"
    ):
        return None
    if any(component(p, group)["status"] == "MATCH" for p in group["candidates"]):
        return None
    insufficient = []
    for p in group["candidates"]:
        v = p.get("visual", {}).get(group["id"], {})
        r = (v.get("precision") or {}).get("reference", {})
        if (
            v.get("status") == "insufficient_visibility"
            and v.get("reference_key") == group.get("visual_reference_key")
            and v.get("image_url") == p.get("image_url")
            and r.get("visibility") == "insufficient"
            and not any(
                r.get(k)
                for k in ("silhouette", "color", "hardware", "neckline", "pattern")
            )
        ):
            insufficient.append(p["id"])
    if not insufficient:
        return None
    a, b, c, d = group["crop"]
    w, h = c - a, d - b
    f = focus or dict(x1=0.0, y1=0.0, x2=1.0, y2=1.0)
    expanded = [
        max(f["x1"], a - w),
        max(f["y1"], b - h),
        min(f["x2"], c + w),
        min(f["y2"], d + h),
    ]
    if (
        not (expanded[0] < expanded[2] and expanded[1] < expanded[3])
        or expanded == group["crop"]
    ):
        return None
    return dict(
        original_crop=list(group["crop"]),
        expanded_crop=expanded,
        status="pending",
        reason="current_region_has_no_usable_target_details",
        source="bounded_geometric_recheck_not_user_confirmation",
    )
