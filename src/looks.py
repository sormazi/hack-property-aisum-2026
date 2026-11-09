"""Private look mutations and intentionally narrow public share snapshots."""

from copy import deepcopy
from fastapi import HTTPException
from .selection import select
from .products import cents
from .components import COMPONENT_TYPES, ComponentSpec, enrich_groups


def owned(data, uid):
    if not data or data.get("uid") != uid:
        raise HTTPException(404, "Not found")
    return data


def apply_patch(look, req, uid):
    look = deepcopy(owned(look, uid))
    if req.revision != look["revision"]:
        raise HTTPException(409, "This look changed. Reopen it and try again.")
    if req.name is not None:
        look["name"] = req.name
    previous_budget = look["budget_cents"]
    if req.budget is not None:
        look["budget_cents"] = cents(req.budget)
        if look["budget_cents"] < 1:
            raise HTTPException(422, "Budget must be at least $0.01 USD")
    modern = (
        look.get("schema_version") == 2
        or bool(req.add_components)
        or req.character_intent is not None
        or req.search_policy is not None
        or any(
            any(
                getattr(e, k) is not None
                for k in [
                    "quantity",
                    "unit",
                    "subtype",
                    "importance",
                    "automatic_importance",
                    "attributes",
                    "must_match",
                    "pair_with",
                    "required",
                    "label",
                    "reference_features",
                    "crop",
                    "merge_with",
                    "distinct_from",
                ]
            )
            for e in req.groups
        )
    )
    if modern:
        look["groups"] = enrich_groups(look["groups"])
        look["schema_version"] = 2
        if req.character_intent is not None:
            look["character_intent"] = req.character_intent.model_dump()
        if req.search_policy is not None:
            look["search_policy"] = req.search_policy.model_dump()
        new_ids = [g.id for g in req.add_components]
        if (
            len(look["groups"]) + len(new_ids) > 16
            or len(set(new_ids)) != len(new_ids)
            or set(new_ids) & {g["id"] for g in look["groups"]}
        ):
            raise HTTPException(
                422, "Component IDs must be unique; at most sixteen components"
            )
        added = enrich_groups([], [g.model_dump() for g in req.add_components])
        for g in added:
            g.update(
                reference_detected=False,
                reference_detection_ids=[],
                reference_provenance="user_added_component",
                retrieval_state="not_detected",
            )
        look["groups"] += added
    groups = {g["id"]: g for g in look["groups"]}
    for edit in req.groups:
        if edit.id not in groups:
            raise HTTPException(422, "Unknown category")
        g = groups[edit.id]
        if edit.distinct_from is not None:
            if any(cid not in groups or cid == g["id"] for cid in edit.distinct_from):
                raise HTTPException(422, "Choose another known component")
            g["distinct_from"] = list(
                dict.fromkeys(g.get("distinct_from", []) + edit.distinct_from)
            )
            for cid in edit.distinct_from:
                groups[cid]["distinct_from"] = list(
                    dict.fromkeys(groups[cid].get("distinct_from", []) + [g["id"]])
                )
        if edit.merge_with is not None:
            from .inventory import JEWELRY

            other = groups.get(edit.merge_with)
            if (
                not other
                or other is g
                or g["category"] not in JEWELRY
                or other["category"] != g["category"]
            ):
                raise HTTPException(
                    422,
                    "Only detections of the same jewelry type can be confirmed as one item",
                )
            if any(
                x["owned"]
                or x["locked"]
                or x.get("quantity", 1) != 1
                or any(
                    p.get("bundle")
                    for p in x["candidates"]
                    if p["id"] == x["selected_id"]
                )
                for x in [g, other]
            ):
                raise HTTPException(
                    409, "Unlock/unmark both single items before combining detections"
                )
            for key in g.get("must_match", []):
                if key in g.get("attributes", {}) and other.get("attributes", {}).get(
                    key
                ) not in [None, g["attributes"][key]]:
                    raise HTTPException(
                        422, "Resolve conflicting confirmed attributes before combining"
                    )
                if key in g.get("attributes", {}):
                    other["attributes"][key] = g["attributes"][key]
            other["must_match"] = list(
                dict.fromkeys(other.get("must_match", []) + g.get("must_match", []))
            )
            other["reference_detection_ids"] = list(
                dict.fromkeys(
                    other.get("reference_detection_ids", [other["id"]])
                    + g.get("reference_detection_ids", [g["id"]])
                )
            )
            other["reference_regions"] = other.get(
                "reference_regions", [other.get("crop")]
            ) + [g.get("crop")]
            g.update(
                included=False,
                selected_id=None,
                merged_into=other["id"],
                inventory_review="user_confirmed_same_item",
            )
        if edit.pair_with is not None:
            other = groups.get(edit.pair_with)
            if (
                not other
                or other is g
                or g["category"] != "shoe"
                or other["category"] != "shoe"
                or not g["included"]
                or not other["included"]
            ):
                raise HTTPException(
                    422, "Choose two included footwear components to combine"
                )
            if g["owned"] or g["locked"] or other["owned"] or other["locked"]:
                raise HTTPException(
                    409, "Unlock and unmark both pieces before combining detections"
                )
            merged = {}
            for p in g["candidates"] + other["candidates"]:
                if not p.get("bundle"):
                    item = deepcopy(p)
                    item["coverage"] = {g["id"]: 1}
                    merged.setdefault(p["id"], item)
            g.update(
                unit="pair",
                quantity=1,
                pair_source_ids=[g["id"], other["id"]],
                label="footwear pair",
                candidates=list(merged.values())[:16],
            )
            g.pop("selected_purchases", None)
            other.update(
                included=False,
                selected_id=None,
                selected_purchases=[],
                paired_with=g["id"],
            )
        if edit.category is not None:
            if edit.category not in COMPONENT_TYPES:
                raise HTTPException(422, "Unknown component category")
            g["category"] = edit.category
            g["label"] = edit.category
        if edit.label is not None:
            g["label"] = edit.label
        if edit.crop is not None:
            g["crop"] = edit.crop
            g["reference_provenance"] = "user_corrected_region"
            g.pop("visual_reference_key", None)
            g.pop("crop_recovery", None)
        if edit.reference_features is not None:
            g["reference_features"] = edit.reference_features
            g["reference_provenance"] = "user_correction"
        if edit.included is not None:
            g["included"] = edit.included
        if edit.locked is not None:
            g["locked"] = edit.locked
        if edit.owned is not None:
            g["owned"] = edit.owned
        if modern:
            for key in [
                "quantity",
                "unit",
                "subtype",
                "importance",
                "must_match",
                "required",
            ]:
                if getattr(edit, key) is not None:
                    g[key] = getattr(edit, key)
                    if key == "importance":
                        g["importance_override"] = True
            if edit.automatic_importance is not None:
                g["importance_override"] = not edit.automatic_importance
            if edit.attributes is not None:
                g["attributes"].update(edit.attributes)
            spec = ComponentSpec.model_validate(
                {k: g[k] for k in ComponentSpec.model_fields if k in g}
            )
            g.update(spec.model_dump())
        # Ownership/locking applies to every listing needed by a component, and
        # propagates through shared bundles (including mixed bundle/single baskets).
        pending = [g]
        visited = set()
        while pending:
            current = pending.pop()
            if current["id"] in visited:
                continue
            visited.add(current["id"])
            selected_ids = {
                x["product_id"] for x in current.get("selected_purchases", [])
            } or {current["selected_id"]}
            for selected in current["candidates"]:
                if selected["id"] not in selected_ids or not selected.get("bundle"):
                    continue
                for cid in selected.get("coverage", {}):
                    if cid in groups:
                        if edit.owned is not None:
                            groups[cid]["owned"] = edit.owned
                        if edit.locked is not None:
                            groups[cid]["locked"] = edit.locked
                        pending.append(groups[cid])
        if edit.selected_id is not None:
            if g["locked"] and edit.selected_id != g["selected_id"]:
                raise HTTPException(409, "Unlock this piece before replacing it")
            if edit.selected_id not in {p["id"] for p in g["candidates"]}:
                raise HTTPException(422, "Unknown product")
            target = next(p for p in g["candidates"] if p["id"] == edit.selected_id)
            if edit.selected_id != g["selected_id"]:
                g.pop("selected_purchases", None)
            if target.get("bundle"):
                for cid in target.get("coverage", {}):
                    if cid not in groups or not groups[cid]["included"]:
                        continue
                    other = groups[cid]
                    if (other["locked"] or other["owned"]) and other[
                        "selected_id"
                    ] != target["id"]:
                        raise HTTPException(
                            409,
                            "Unlock or unmark the covered piece before choosing this bundle",
                        )
                    if other["selected_id"] != target["id"]:
                        other.pop("selected_purchases", None)
                    other["selected_id"] = target["id"]
                    if all(p["id"] != target["id"] for p in other["candidates"]):
                        other["candidates"].append(deepcopy(target))
            g["selected_id"] = edit.selected_id
    # A swap pins every current selection for validation; never replace a second piece silently.
    is_swap = any(e.selected_id is not None for e in req.groups)
    original_flags = {g["id"]: g["locked"] for g in look["groups"]}
    state_only = (
        modern
        and req.budget is None
        and req.character_intent is None
        and req.search_policy is None
        and not req.add_components
        and all(
            all(
                getattr(e, k) is None
                for k in [
                    "category",
                    "quantity",
                    "unit",
                    "subtype",
                    "importance",
                    "automatic_importance",
                    "attributes",
                    "must_match",
                    "pair_with",
                    "required",
                    "label",
                    "reference_features",
                    "crop",
                    "merge_with",
                    "distinct_from",
                ]
            )
            for e in req.groups
        )
        and all(g["selected_id"] is not None for g in look["groups"] if g["included"])
    )
    pin_current = is_swap or state_only
    if pin_current:
        for g in look["groups"]:
            g["locked"] = True
    # Prefer the user's existing choices on every edit. The original shortlist order
    # is restored afterward, so toggling owned/locked or saving a name never undoes a swap.
    original_candidates = {g["id"]: g["candidates"] for g in look["groups"]}
    for g in look["groups"]:
        g["candidates"] = sorted(
            g["candidates"], key=lambda p: p["id"] != g["selected_id"]
        )
    result = select(
        look["groups"],
        look["budget_cents"],
        look.get("character_intent"),
        look.get("search_policy"),
    )
    for g in result["groups"]:
        chosen = next((p for p in g["candidates"] if p["id"] == g["selected_id"]), None)
        g["candidates"] = original_candidates[g["id"]]
        if chosen and all(p["id"] != chosen["id"] for p in g["candidates"]):
            g["candidates"].append(chosen)
    if is_swap:
        if not result["feasible"]:
            raise HTTPException(
                409,
                "That replacement exceeds the budget or duplicates another piece. Mark an item owned, exclude a category, or raise the budget.",
            )
    if pin_current:
        for g in result["groups"]:
            g["locked"] = original_flags[g["id"]]
        result["selection_preserved"] = True
        if "search_bounds" in result:
            result["search_bounds"]["minimum_is_proven"] = False
    look.update(result)
    from .search_v2.feedback import event
    if req.name is not None:
        event(look, "look_renamed", revision=req.revision)
    for edit in req.groups:
        changed = next(g for g in look["groups"] if g["id"] == edit.id)
        if edit.selected_id is not None:
            event(look, "swap", changed, edit.selected_id, revision=req.revision)
        if any(getattr(edit, field, None) is not None for field in ("category", "label", "reference_features", "attributes")):
            event(look, "attribute_correction", changed, revision=req.revision)
    changed = req.budget is not None and look["budget_cents"] != previous_budget
    if changed:
        look["budget_changes"] = (
            look.get("budget_changes", [])
            + [
                dict(
                    from_cents=previous_budget,
                    to_cents=look["budget_cents"],
                    source="explicit_user_action",
                )
            ]
        )[-50:]
    look["budget_changed"] = changed
    look["revision"] += 1
    return look


def public_snapshot(look):
    if look.get("schema_version") == 2:
        return public_basket_snapshot(look)
    pieces = []
    for g in look["groups"]:
        if not g["included"]:
            continue
        p = next((p for p in g["candidates"] if p["id"] == g["selected_id"]), None)
        if p:
            pieces.append(
                dict(
                    category=g["category"],
                    product={
                        k: p[k]
                        for k in [
                            "id",
                            "name",
                            "price_cents",
                            "currency",
                            "image_url",
                            "purchase_url",
                        ]
                    },
                )
            )
    return dict(
        name=look["name"],
        currency="USD",
        pieces=pieces,
        listed_total_cents=sum(v["product"]["price_cents"] for v in pieces),
    )


def present_look(look):
    look = deepcopy(look)
    from .inventory import report

    look["reference_inventory"] = report(look["groups"])
    from .search import eligible_counts

    counts, current_rejections = eligible_counts(
        look["groups"], look.get("character_intent"), look.get("search_policy")
    )
    from .basket import _offers
    from .components import enrich_groups

    _, _, current_rejections, _ = _offers(
        enrich_groups(look["groups"]),
        look.get("character_intent") or {},
        look.get("search_policy") or {},
    )
    # Previously saved selections must not claim completeness after their listing
    # becomes ineligible. This is a response-only downgrade, never an automatic swap.
    if look.get("schema_version") == 2:
        bad = {
            (r["component_id"], r["product_id"])
            for r in current_rejections
            if r["reasons"]
        }
        invalid_ids = {
            pid
            for g in look["groups"]
            if g["included"]
            for pid in (
                {g.get("selected_id")}
                | {p["product_id"] for p in g.get("selected_purchases", [])}
            )
            if (g["id"], pid) in bad
        }
        if invalid_ids:
            missing = {m["component_id"]: m for m in look.get("missing_components", [])}
            for g in look["groups"]:
                selections = {
                    p["product_id"] for p in g.get("selected_purchases", [])
                } | {g.get("selected_id")}
                if g["included"] and selections & invalid_ids:
                    remaining = [
                        p
                        for p in g.get("selected_purchases", [])
                        if p["product_id"] not in invalid_ids
                    ]
                    pool = {p["id"]: p for p in g["candidates"]}
                    covered = sum(
                        p["quantity"]
                        * pool[p["product_id"]].get("coverage", {}).get(g["id"], 1)
                        for p in remaining
                    )
                    g.update(
                        selected_id=remaining[0]["product_id"] if remaining else None,
                        selected_purchases=remaining,
                        selected_purchase_quantity=covered,
                        retrieval_state="candidates_rejected",
                        recovery_stop_reason="saved_selection_rejected_on_review",
                    )
                    if g.get("required", True):
                        missing[g["id"]] = dict(
                            component_id=g["id"],
                            category=g["category"],
                            missing_quantity=max(0, g.get("quantity", 1) - covered),
                        )
            look["purchases"] = [
                p
                for p in look.get("purchases", [])
                if p["product_id"] not in invalid_ids
            ]
            look.update(
                feasible=False,
                match_status="incomplete",
                missing_components=list(missing.values()),
                best_complete_option=None,
                minimum_cents=None,
                provisional_complete_option=None,
                basket_options=[],
                optional_budget_alternatives=[],
                rejected_candidates=current_rejections,
            )
            look["total_cents"] = sum(
                p["new_purchase_cents"] for p in look["purchases"]
            )
    for g in look["groups"]:
        if not g["included"]:
            continue
        if (
            not counts.get(g["id"])
            and g["candidates"]
            and g.get("retrieval_state") != "search_failed"
        ):
            g["retrieval_state"] = "candidates_rejected"
        elif "retrieval_state" not in g:
            if counts.get(g["id"]) and g.get("selected_id"):
                g["retrieval_state"] = (
                    "matched"
                    if (look.get("total_cents") or 0) <= look["budget_cents"]
                    else "blocked_by_budget"
                )
            elif not g.get("reference_detected", True):
                g["retrieval_state"] = "not_detected"
            else:
                searched = any(
                    f.get("component_id") == g["id"] and f.get("query")
                    for f in look.get("filters", [])
                )
                g["retrieval_state"] = (
                    "no_eligible_match_found"
                    if searched
                    else "detected_but_not_searched"
                )
    if look.get("schema_version") == 2:
        pool = {p["id"]: p for g in look["groups"] for p in g["candidates"]}
        from .basket import _purchase

        def verify(summary):
            lines = [
                dict(
                    product=pool[p["product_id"]],
                    quantity=p["quantity"],
                    owned=p["owned"],
                )
                for p in summary["purchases"]
            ]
            purchase = _purchase(lines, look.get("search_policy", {}))
            if summary.get("missing_components"):
                purchase.update(status="incomplete_basket", delivered_total_cents=None)
            return purchase

        for option in look.get("basket_options", []):
            option["purchase_verification"] = verify(option)
        if "purchases" in look:
            look["purchase_verification"] = verify(look)
            for key in ["best_complete_option", "provisional_complete_option"]:
                if look.get(key):
                    look[key]["purchase_verification"] = verify(look[key])
            if (
                look.get("budget_basis") == "delivered"
                and look["purchase_verification"]["delivered_total_cents"] is None
            ):
                look["provisional_complete_option"] = look.get(
                    "best_complete_option"
                ) or look.get("provisional_complete_option")
                look["best_complete_option"] = None
                look["feasible"] = False
            alternatives = []
            for proposal in look.get("optional_budget_alternatives", []):
                proposal["purchase_verification"] = verify(proposal)
                if (
                    look.get("budget_basis") != "delivered"
                    or proposal["purchase_verification"]["delivered_total_cents"]
                    is not None
                ):
                    alternatives.append(proposal)
            look["optional_budget_alternatives"] = alternatives
    if "match_status" not in look:
        complete = all(g.get("selected_id") for g in look["groups"] if g["included"])
        look["match_status"] = "similar_alternatives" if complete else "incomplete"
        look["purchase_verification"] = dict(
            status="item_subtotal_only",
            item_subtotal_cents=look.get("total_cents"),
            delivered_total_cents=None,
            unknown_fields=[
                "shipping",
                "tax",
                "size_availability",
                "stock_availability",
                "US_delivery",
                "variant",
            ],
        )
    if "quality_assessments" in look:
        # Edits/feedback can invalidate a saved gate. Recompute evidence on read;
        # this never executes a search, changes selections, or writes the look.
        from .quality import evaluate, scope

        unchanged = look.get("quality_scope") == scope(
            look["groups"], look["budget_cents"], look.get("search_policy")
        )
        stopped = (
            {
                a["component_id"]: a["reason"]
                for a in look["quality_assessments"]
                if a["action"] == "STOP" and a["unresolved"]
            }
            if unchanged
            else None
        )

        look["quality_assessments"] = evaluate(
            look["groups"],
            look,
            look.get("character_intent"),
            look.get("search_policy"),
            attempted=[g["id"] for g in look["groups"]],
            stopped=stopped,
            budget_cents=look["budget_cents"],
        )
        progress = look.get("quality_progress", {})
        unresolved = [
            a["component_id"] for a in look["quality_assessments"] if a["unresolved"]
        ]
        look["quality_progress"] = dict(
            progress,
            status="final",
            stage="complete",
            unresolved_component_ids=unresolved,
            completed_components=sum(
                not a["unresolved"] for a in look["quality_assessments"]
            ),
            total_components=len(look["quality_assessments"]),
            stopping_reason="unresolved_components_retained"
            if unresolved
            else "suitable_retained_result",
        )

    from .precision import contract, review_scope, policy_mode

    prior = look.get("precision_quality", {})
    review = (
        prior.get("whole_outfit", {}).get("review")
        if look.get("precision_review_scope")
        == review_scope(
            look["groups"],
            look.get("matching_mode", "RECREATE_REFERENCE"),
            look.get("occasion", ""),
        )
        else None
    )
    look["precision_quality"] = contract(
        look,
        look["budget_cents"],
        matching_mode=look.get("matching_mode", "RECREATE_REFERENCE"),
        occasion=look.get("occasion", ""),
        review=review,
    )
    if policy_mode() == "shadow":
        from .selection import select

        strict = select(
            look["groups"],
            look["budget_cents"],
            look.get("character_intent"),
            look.get("search_policy"),
            precision_policy="enforce",
        )
        prior_shadow = look.get("precision_shadow", {})
        shadow_review = (
            prior_shadow.get("whole_outfit", {}).get("review")
            if look.get("precision_shadow_review_scope")
            == review_scope(
                strict["groups"],
                look.get("matching_mode", "RECREATE_REFERENCE"),
                look.get("occasion", ""),
            )
            else None
        )
        look["precision_shadow"] = contract(
            strict,
            look["budget_cents"],
            matching_mode=look.get("matching_mode", "RECREATE_REFERENCE"),
            occasion=look.get("occasion", ""),
            review=shadow_review,
            policy="shadow",
            search_records=look.get("filters", []),
        )
    if (
        not look["precision_quality"]["whole_outfit"]["recommended"]
        and look["match_status"] == "similar_alternatives"
    ):
        look["match_status"] = "unverified_partial"

    return look


def public_basket_snapshot(look):
    included = [g for g in look["groups"] if g["included"]]
    ids = {g["id"]: "c" + str(i) for i, g in enumerate(included)}
    components = [
        dict(
            id=ids[g["id"]],
            category=g["category"],
            quantity=g.get("quantity", 1),
            unit=g.get("unit", "item"),
        )
        for g in included
    ]
    pool = {p["id"]: p for g in included for p in g["candidates"]}
    pieces = []
    for purchase in look.get("purchases", []):
        p = pool[purchase["product_id"]]
        cov = {ids[c]: n for c, n in purchase["coverage"].items() if c in ids}
        pieces.append(
            dict(
                category=", ".join(
                    dict.fromkeys(
                        g["category"]
                        for g in included
                        if g["id"] in purchase["coverage"]
                    )
                ),
                quantity=purchase["quantity"],
                coverage=cov,
                bundle=bool(p.get("bundle")),
                product={
                    k: p[k]
                    for k in [
                        "id",
                        "name",
                        "price_cents",
                        "currency",
                        "image_url",
                        "purchase_url",
                    ]
                },
            )
        )
        pieces[-1]["product"]["provider"] = p.get("provider", "aisum")
        pieces[-1]["product"]["listing_id"] = p.get("listing_id", p["id"])
    return dict(
        name=look["name"],
        currency="USD",
        schema_version=2,
        components=components,
        pieces=pieces,
        listed_total_cents=sum(
            p["quantity"] * p["product"]["price_cents"] for p in pieces
        ),
        match_status=look.get("match_status", "similar_alternatives"),
        purchase_verification=dict(
            status="item_subtotal_only",
            delivered_total_cents=None,
            unknown_fields=[
                "shipping",
                "tax",
                "size_availability",
                "stock_availability",
                "US_delivery",
                "variant",
            ],
        ),
    )


def clone_snapshot(public, lid, uid, now):
    if public.get("schema_version") == 2:
        groups = enrich_groups([], public["components"])
        for piece in public["pieces"]:
            p = dict(
                **piece["product"],
                source="shared",
                score=None,
                bundle=piece["bundle"],
                coverage=piece["coverage"],
                coverage_evidence={
                    c: "public_selected_outfit" for c in piece["coverage"]
                },
            )
            for g in groups:
                if g["id"] in piece["coverage"]:
                    item = deepcopy(p)
                    if not piece["bundle"]:
                        item["evidence"] = {
                            "component_type": g["category"],
                            "provenance": "public_selected_outfit",
                        }
                    g["candidates"].append(item)
                    g["selected_id"] = item["id"]
    else:
        groups = [
            dict(
                id=str(i),
                category=p["category"],
                label=p["category"],
                included=True,
                locked=False,
                owned=False,
                selected_id=p["product"]["id"],
                candidates=[dict(**p["product"], score=None, source="shared")],
            )
            for i, p in enumerate(public["pieces"])
        ]
    return dict(
        id=lid,
        uid=uid,
        name=public["name"] + " (my version)",
        reference_url=None,
        budget_cents=public["listed_total_cents"],
        initial_budget_cents=public["listed_total_cents"],
        currency="USD",
        occasion="",
        created_at=now,
        updated_at=now,
        revision=1,
        share_hash=None,
        schema_version=public.get("schema_version", 1),
        character_intent={},
        search_policy={},
        filters=[],
        warnings=[],
        **select(groups, public["listed_total_cents"]),
    )


def present_client_look(look):
    """Normal UI projection; retained analysis stays in storage and diagnostics."""
    shown = present_look(look)
    shown["filters"] = [
        {k: row[k] for k in ("provider", "status") if k in row}
        for row in shown.get("filters", [])
        if row.get("provider") or row.get("status") == "no_reference"
    ]
    for field in (
        "uid",
        "_feedback_foundation",
        "search_v2_versions",
        "reference_inventory",
        "quality_assessments",
        "quality_controller",
        "quality_progress",
        "quality_scope",
        "precision_quality",
        "precision_shadow",
        "precision_review_scope",
        "precision_shadow_review_scope",
        "rejected_candidates",
        "search_bounds",
    ):
        shown.pop(field, None)
    for group in shown["groups"]:
        for field in (
            "_search_v2",
            "_v2_pending_finalists",
            "crop",
            "independent_crop",
            "reference_detection_ids",
            "reference_provenance",
            "reference_uncertainties",
            "crop_recovery",
        ):
            group.pop(field, None)
        for product in group["candidates"]:
            product.pop("visual_unavailable", None)
            for cid, judgment in list(product.get("visual", {}).items()):
                from .precision import reference_surface_alternative

                if cid == group["id"] and reference_surface_alternative(
                    judgment, group
                ):
                    judgment["uncertain_details"] = list(
                        dict.fromkeys(
                            judgment.get("uncertain_details", [])
                            + [
                                "Close alternative: reference marking is unreadable; this listing has no visible marking. Graphic identity is unverified."
                            ]
                        )
                    )
                product["visual"][cid] = {
                    key: judgment[key]
                    for key in (
                        "status",
                        "grade",
                        "effective_grade",
                        "reference_key",
                        "image_url",
                        "variant_id",
                        "differences",
                        "uncertain_details",
                    )
                    if key in judgment
                }
    return shown
