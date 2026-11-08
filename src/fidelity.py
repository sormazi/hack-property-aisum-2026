"""Viewpoint-neutral purchase gates for photographed garment surfaces."""

UPPER = {
    "top",
    "shirt",
    "t-shirt",
    "blouse",
    "tank top",
    "jacket",
    "coat",
    "cardigan",
    "sweater",
    "vest",
    "sweatshirt",
}


def requires_check(group):
    return group.get("category") in UPPER and (
        bool(group.get("crop"))
        or (
            group.get("reference_detected") is True
            and group.get("reference_provenance")
            in {"provider_reference_description", "image_model_observation"}
        )
    )


def check(product, group):
    if not requires_check(group):
        return dict(status="not_required", reason=None)
    from .visual import visual_value

    v = product.get("visual", {}).get(group["id"], {})
    if visual_value(product, group) is None:
        return dict(status="unassessed", reason="garment_fidelity_unassessed")
    surface = v.get("surface") or {}
    if not surface or not v.get("foreground_isolated"):
        return dict(status="unassessed", reason="garment_surface_evidence_missing")
    if surface.get("visibility") != "visible_region_only":
        return dict(
            status="unassessed", reason="garment_surface_visibility_insufficient"
        )
    reference, candidate = surface.get("reference"), surface.get("candidate")
    relation = surface.get("relation")
    if reference == "plain_visible" and candidate in {"graphic", "text", "logo"}:
        if relation == "conflicting":
            return dict(status="rejected", reason="unrequested_visible_marking")
        return dict(status="unassessed", reason="visible_marking_scope_unknown")
    from .precision import reference_surface_alternative

    if reference_surface_alternative(v, group):
        return dict(status="passed_visible_details", reason=None)
    if relation == "conflicting":
        return dict(status="rejected", reason="reference_graphic_or_text_conflict")
    # An unreadable REFERENCE marking is unknown: it is not a requirement for a plain
    # front. An observed plain candidate proceeds to the structure checks below. An
    # unobserved candidate surface, or a candidate adding its own marking, stays
    # unverified.
    unreadable_reference_plain_candidate = (
        reference == "unknown" and candidate == "plain_visible"
    )
    if not unreadable_reference_plain_candidate and (
        reference == "unknown" or candidate == "unknown" or relation != "compatible"
    ):
        return dict(status="unassessed", reason="garment_surface_compatibility_unknown")
    if any(
        surface.get(k) == "different" for k in ("neckline", "sleeves", "silhouette")
    ):
        return dict(status="rejected", reason="visible_garment_structure_conflict")
    if surface.get("neckline") == "unknown" and surface.get("silhouette") == "unknown":
        return dict(status="unassessed", reason="visible_garment_structure_unknown")
    if (visual_value(product, group) or 0) < 2:
        return dict(status="rejected", reason="observed_garment_mismatch")
    return dict(status="passed_visible_details", reason=None)
