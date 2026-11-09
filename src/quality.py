"""Deterministic, reference-scoped quality decisions. No model-generated control flow."""

from typing import Literal
from pydantic import Field
from .components import StrictModel, enrich_groups
from .basket import _offers
from .visual import visual_value, prominence, defining
from .precision import reference_surface_alternative

Action = Literal[
    "REJECT_INVALID",
    "RETRIEVE",
    "REFINE_QUERY",
    "RERANK",
    "OPTIMIZE_BASKET",
    "REQUEST_REVIEW",
    "STOP",
]


class ComponentQuality(StrictModel):
    component_id: str
    required: bool
    reference: dict
    eligible_candidate_count: int = Field(ge=0)
    rejections: list[dict]
    visual_status: str
    differences: list[str]
    missing_evidence: list[str]
    constraints: dict
    action: Action
    reason: str
    unresolved: bool
    correction: dict | None = None


def evaluate(
    groups,
    result,
    intent=None,
    policy=None,
    *,
    attempted=(),
    stopped=None,
    budget_cents=None,
):
    groups = enrich_groups(groups)
    _, offers, rejected, _ = _offers(
        groups, intent or {}, policy or {}, require_fidelity=False
    )
    selected = {g["id"]: g for g in result["groups"]}
    missing = {m["component_id"] for m in result.get("missing_components", [])}
    out = []
    for g in groups:
        if not g["included"]:
            continue
        cid = g["id"]
        pool = {
            o["product"]["id"]: o["product"] for o in offers if cid in o["coverage"]
        }
        selected_choice = selected[cid].get("selected_id")
        choice = selected_choice
        if not choice:
            # Examine the best retained image evidence even when the purchase gate
            # intentionally left the slot unresolved.
            choice = next((p["id"] for p in g["candidates"] if p["id"] in pool), None)
        p = pool.get(choice)
        v = (p or {}).get("visual", {}).get(cid, {})
        from .fidelity import check, requires_check

        known = [p for p in pool.values() if visual_value(p, g) is not None]
        fidelity = (
            check(p, g) if p else {"status": "unassessed", "reason": "no_candidate"}
        )

        def material_mismatch(product):
            judgment = product.get("visual", {}).get(cid, {})
            from .precision import reference_surface_alternative

            if reference_surface_alternative(judgment, g):
                return False
            return judgment.get("status") == "assessed" and (
                visual_value(product, g) == 1
                or any(
                    value == "different" for value in judgment.get("axes", {}).values()
                )
            )

        useful = [
            p
            for p in known
            if visual_value(p, g) >= 2
            and (
                p.get("visual", {}).get(cid, {}).get("status") == "assessed"
                or reference_surface_alternative(p.get("visual", {}).get(cid, {}), g)
            )
            and not material_mismatch(p)
            and check(p, g)["status"] in {"not_required", "passed_visible_details"}
            and p.get("visual", {}).get(cid, {}).get("axes", {}).get("type_structure")
            == "similar"
            and any(
                p.get("visual", {}).get(cid, {}).get("axes", {}).get(k) == "similar"
                for k in (
                    "silhouette_fit",
                    "color_placement",
                    "graphic_motif",
                    "distinctive_details",
                )
            )
        ]
        if g.get("_search_v2"):
            from .search_v2.policy import decision
            useful = [p for p in pool.values() if decision(p, g, intent, policy)["eligible"]]
        bad = [
            dict(r, action="REJECT_INVALID")
            for r in rejected
            if r.get("component_id") == cid
        ]
        for candidate in pool.values():
            checked = check(candidate, g)
            if checked["reason"]:
                bad.append(
                    dict(
                        product_id=candidate["id"],
                        reasons=[checked["reason"]],
                        action="REJECT_INVALID"
                        if checked["status"] == "rejected"
                        else "REQUEST_REVIEW",
                        stage="faithful_match_gate",
                    )
                )
        unknown = list(g.get("reference_uncertainties", []))
        if not g.get("crop"):
            unknown.append("reference_region_unavailable")
        if not g.get("reference_detected", True):
            unknown.append("reference_not_detected")
        if not g.get("reference_features"):
            unknown.append("reference_details_unconfirmed")
        if v.get("uncertain_details"):
            unknown += v["uncertain_details"]
        status = v.get("status", g.get("visual_status", "not_assessed"))
        if p and visual_value(p, g) is None:
            status = "unassessed"
        from .precision import component, policy_mode

        precision = component(p, g)
        precision_active = (
            bool(v.get("precision"))
            or policy_mode() == "enforce"
            or g.get("reference_match_required", False)
        )
        action, reason, unresolved = "STOP", "suitable_retained_result", False
        if (
            (g["locked"] or g["owned"])
            and precision_active
            and not known
            and cid not in attempted
            and g.get("crop")
        ):
            action, reason, unresolved = (
                "RERANK",
                "assess_fixed_selection_without_replacing_it",
                True,
            )
        elif g["locked"] or g["owned"]:
            reason = "preserved_owned_or_locked"
            unresolved = not p or not useful
        elif g.get("_search_v2") and g.get("_v2_pending_finalists") and not useful:
            action, reason, unresolved = (
                "RERANK", "compare_next_retained_finalist_before_retrieval", True
            )
        elif (
            not pool
            and cid not in attempted
            and any(
                p.get("query_type_unconfirmed") == g["category"]
                for p in g["candidates"]
            )
        ):
            action, reason, unresolved = (
                "RERANK",
                "compare_unconfirmed_type_images",
                True,
            )
        elif not pool:
            action, reason, unresolved = "RETRIEVE", "no_eligible_candidates", True
        elif not known and cid not in attempted and g.get("crop"):
            action, reason, unresolved = (
                "RERANK",
                "compare_retained_candidates_before_search",
                True,
            )
        elif useful and (not p or visual_value(p, g) is None or visual_value(p, g) < 2):
            action, reason, unresolved = (
                "OPTIMIZE_BASKET",
                "better_retained_candidate_available",
                True,
            )
        elif precision_active and precision["status"] == "CONTRADICTION":
            action, reason, unresolved = (
                "REFINE_QUERY",
                "precision_observable_critical_conflict",
                True,
            )
        elif (
            precision_active
            and precision["status"] == "UNKNOWN"
            and cid in attempted
            and g.get("crop")
        ):
            # Nothing retained is a verified match (rejected, inconclusive, failed or
            # unavailable). Look for fresh candidates rather than stopping with an
            # empty slot; the two-search plateau and time allowance bound this.
            action, reason, unresolved = (
                "REFINE_QUERY",
                "retained_candidates_unverified",
                True,
            )
        elif precision_active and precision["status"] == "UNKNOWN" and cid in attempted:
            action, reason, unresolved = "REQUEST_REVIEW", precision["reason"], True
        elif p and requires_check(g) and fidelity["status"] == "rejected":
            action, reason, unresolved = "REFINE_QUERY", fidelity["reason"], True
        elif (
            p
            and requires_check(g)
            and fidelity["status"] == "unassessed"
            and cid in attempted
        ):
            action, reason, unresolved = "REQUEST_REVIEW", fidelity["reason"], True
        elif p and material_mismatch(p):
            action, reason, unresolved = (
                "REFINE_QUERY",
                "observed_material_mismatch",
                True,
            )
        elif p and v.get("differences"):
            action, reason, unresolved = (
                "REQUEST_REVIEW",
                "reported_differences_need_review",
                True,
            )
        elif not useful or v.get("status") != "assessed":
            action, reason, unresolved = (
                "REQUEST_REVIEW",
                "insufficient_reliable_visual_evidence",
                True,
            )
        elif cid in missing or not result.get("feasible"):
            action, reason, unresolved = (
                "REQUEST_REVIEW",
                "basket_or_purchase_constraints_unresolved",
                True,
            )
        if stopped and cid in stopped:
            action, reason = "STOP", stopped[cid]
        if unresolved and status in ("unassessed", "not_assessed"):
            unknown.append("visual_fidelity_unconfirmed")
        record = ComponentQuality(
            component_id=cid,
            required=g.get("required", True),
            reference=dict(
                detected=g.get("reference_detected", True),
                crop=g.get("crop"),
                details=g.get("reference_features", {}),
                attributes=g.get("attributes", {}),
                provenance=g.get("reference_provenance", "user_request_or_unknown"),
                requirement_provenance=g.get(
                    "reference_requirement_source",
                    "request_schema_or_unconfirmed_detection",
                ),
                confirmed_attributes=g.get("must_match", []),
            ),
            eligible_candidate_count=len(pool),
            rejections=bad,
            visual_status=status,
            differences=v.get("differences", []),
            missing_evidence=list(dict.fromkeys(unknown)),
            constraints=dict(
                locked=g["locked"],
                owned=g["owned"],
                quantity=g.get("quantity", 1),
                selected_id=selected_choice,
                evidence_candidate_id=choice,
                precision_status=precision["status"],
                precision_reason=precision["reason"],
                visible_fidelity_status=fidelity["status"],
                visible_fidelity_reason=fidelity["reason"],
                missing=cid in missing,
                budget_feasible=bool(result.get("feasible")),
                confirmed_budget_cents=budget_cents,
                basket_subtotal_cents=result.get("total_cents"),
                purchase_unknown_fields=result.get("purchase_verification", {}).get(
                    "unknown_fields", []
                ),
            ),
            action=action,
            reason=reason,
            unresolved=unresolved,
            correction=dict(
                component_id=cid,
                fields=["category", "reference_features", "must_match"],
                optional=True,
            )
            if unresolved
            else None,
        )
        out.append(record.model_dump())
    return out


def priority(g, assessment):
    return (
        not (assessment["required"] and defining(g)),
        not assessment["required"],
        not bool(g.get("must_match") or g.get("reference_feedback")),
        -prominence(g),
        g["id"],
    )


def signature(groups, result):
    """Novelty, usable evidence and selected basket; no invented similarity delta."""
    return (
        frozenset((g["id"], p["id"]) for g in groups for p in g["candidates"]),
        frozenset(
            (
                g["id"],
                p["id"],
                visual_value(p, g),
                p.get("visual", {}).get(g["id"], {}).get("status"),
                tuple(
                    sorted(p.get("visual", {}).get(g["id"], {}).get("axes", {}).items())
                ),
            )
            for g in groups
            for p in g["candidates"]
            if visual_value(p, g) is not None
        ),
        tuple((g["id"], g.get("selected_id")) for g in result["groups"]),
        result.get("total_cents"),
    )


def scope(groups, budget, policy=None):
    """Fingerprint evidence and user constraints, never a shared/private-image cache."""
    import hashlib
    import json

    return hashlib.sha256(
        json.dumps([groups, budget, policy or {}], sort_keys=True).encode()
    ).hexdigest()
