"""Bounded AISUM coordination through the provider adapter; no merchant integrations."""

import re

import asyncio
from copy import deepcopy
from .products import detections, main_detections, normalize
from .refinement import plan_queries
from .mcp_client import McpClient, McpError
from .providers import AisumProvider, attach_coverage
from .components import enrich_groups
from .eligibility import type_matches
from .basket import residual_caps, fixed_purchase_cost


async def call(client, name, args):
    try:
        return await asyncio.wait_for(client.call(name, args), timeout=65)
    except McpError as e:
        if e.code != "RATE_LIMITED":
            raise
        wait = e.retry_after_s if e.retry_after_s is not None else 3
        if wait > 30:
            raise
        await asyncio.sleep(max(1, wait))
        return await asyncio.wait_for(client.call(name, args), timeout=65)


def _focus_bounds(focus):
    """A validated normalized rectangle, or None when no usable focus is set."""
    if not isinstance(focus, dict):
        return None
    try:
        x1, y1, x2, y2 = (float(focus[k]) for k in ("x1", "y1", "x2", "y2"))
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        return None
    return x1, y1, x2, y2


def _box(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        x1, y1, x2, y2 = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        return None
    return x1, y1, x2, y2


def in_focus(detection, bounds):
    """Keep a detection whose box centre is inside the focus rectangle.

    A missing or malformed box is kept: losing a worn item is worse than keeping
    one extra detection, and the main-detection cap still applies afterwards.
    """
    box = _box(detection.get("box"))
    if box is None:
        return True
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return bounds[0] <= cx <= bounds[2] and bounds[1] <= cy <= bounds[3]


def within_focus(items, bounds):
    if bounds is None:
        return list(items)
    return [item for item in items if in_focus(item, bounds)]


async def image(url, focus=None):
    import time

    timings = {}

    async def timed(name, coroutine):
        t = time.monotonic()
        try:
            return await coroutine
        finally:
            timings[name] = round((time.monotonic() - t) * 1000)

    from .inventory import inspect_reference, build

    c = McpClient()
    try:
        results = await asyncio.gather(
            timed("image_provider_ms", AisumProvider(c, call).search_image(url)),
            timed("reference_inventory_ms", inspect_reference(url)),
            return_exceptions=True,
        )
        payload, observation = results
        if isinstance(observation, Exception):
            observation = dict(status="unavailable", components=[])
        if isinstance(payload, Exception):
            if not observation.get("components"):
                raise payload
            groups = []
            metadata = dict(
                provider="aisum",
                status="search_failed",
                error_type=type(payload).__name__,
            )
        else:
            raw = payload.get("detections")
            items = (
                [d for d in raw if isinstance(d, dict)] if isinstance(raw, list) else []
            )
            bounds = _focus_bounds(focus)
            selected = within_focus(items, bounds)
            if bounds is not None and not selected:
                raise McpError(
                    "No fashion items were detected inside the focus box. Adjust or clear it.",
                    code="NO_ITEMS_IN_FOCUS",
                )
            if len(selected) > 16:
                raise McpError(
                    "More than sixteen detections require reference review; no complete result can be claimed.",
                    code="TOO_MANY_ITEMS",
                )
            primary = main_detections({"detections": selected})
            groups = detections({**payload, "detections": primary})
            metadata = dict(
                provider="aisum",
                status="searched",
                applied_filters=payload.get("applied_filters", {}),
                ignored_filters=payload.get("ignored_filters", []),
                note=payload.get("note", ""),
                focus=focus if bounds is not None else None,
            )
        groups = build(groups, observation)
        metadata["stage_timings"] = timings
        metadata["independent_inventory"] = observation
        metadata["crop_search"] = dict(
            status="unsupported",
            reason="Verified image-tool schema has image_url but no crop/region argument; no crop hosting adapter is active",
        )
        return groups, metadata
    finally:
        await c.aclose()


def prepare_components(image_groups, specs=None):
    groups = enrich_groups(image_groups if specs is None else [], specs)
    if specs is not None:
        products = [p for g in image_groups for p in g["candidates"]]
        for g in groups:
            g["reference_requirement_source"] = "user_requested_component"
            matching = [x for x in image_groups if x["category"] == g["category"]]
            g["reference_detected"] = bool(matching)
            g["reference_detection_ids"] = [x["id"] for x in matching]
            if not matching:
                g["reference_provenance"] = "user_requested_component"
            if len(matching) == 1:
                for key in [
                    "crop",
                    "reference_features",
                    "reference_provenance",
                    "reference_detection_ids",
                    "reference_uncertainties",
                ]:
                    if key in matching[0] and (key != "crop" or not g.get("crop")):
                        g[key] = deepcopy(matching[0][key])
            g["candidates"] = attach_coverage(
                [p for p in products if type_matches(p, g["category"])], groups, g["id"]
            )[:12]
    else:
        for g in groups:
            g["candidates"] = attach_coverage(g["candidates"], groups, g["id"])
    from .inventory import build

    return build(groups)


def eligible_counts(groups, intent=None, policy=None):
    from .basket import _offers

    required, offers, rejected, _ = _offers(
        enrich_groups(groups), intent or {}, policy or {}, require_fidelity=False
    )
    return {
        cid: len({o["key"] for o in offers if cid in o["coverage"]}) for cid in required
    }, rejected


def recovery_queries(group, planned, intent):
    from .refinement import literal_query
    import re

    queries = list(dict.fromkeys(planned + [literal_query(group, intent=intent)]))
    f = group.get("reference_features", {})
    color = group.get("attributes", {}).get("color") or f.get("color")
    if not color:
        found = re.findall(
            r"\b(red|blue|black|white|burgundy|brown|pink)\b", group["label"].lower()
        )
        color = found[0] if len(set(found)) == 1 else None
    if group["category"] == "sweater":
        # Use independently observed construction, never candidate listing prose.
        shape = f.get("shape") or ""
        texture = f.get("pattern") or ""
        construction = " ".join(str(v) for v in [color, shape, texture] if v)
        synonym = "zip cardigan" if "zip" in shape.lower() else "knit pullover"
        queries = [construction + " sweater", construction + " " + synonym] + [
            query
            if construction.lower() in query.lower()
            else construction + " " + query
            for query in queries
        ]
    if group["category"] == "bag" and "backpack" in group["label"].lower():
        # Two straps over both shoulders is a backpack, not a shoulder bag.
        queries = [" ".join(v for v in [color, "backpack"] if v)] + queries
    elif group["category"] == "bag":
        strap = (f.get("strap_style") or "").lower()
        shoulder = (
            "shoulder" in strap
            or "underarm" in strap
            or "shoulder" in group["label"].lower()
        )
        nouns = (
            ["shoulder bag", "small shoulder handbag", "underarm bag"]
            if shoulder
            else ["handbag", "bag"]
        )
        variants = [" ".join(v for v in [color, n] if v) for n in nouns]
        queries = variants + queries if shoulder else queries + variants
        if color and "burgundy" in color.lower():
            queries += ["burgundy shoulder bag"]
    anchors = (
        [intent.get("character"), intent.get("version")]
        if intent.get("confirmed")
        else []
    )
    anchors += [
        group.get("attributes", {}).get(k) for k in group.get("must_match", [])
    ] + [group.get("subtype")]
    out = []
    for query in queries:
        # Broadening optional wording never drops a confirmed hard anchor.
        query = " ".join(
            [str(a) for a in anchors if a and str(a).lower() not in query.lower()]
            + [query]
        )[:300]
        if query not in out:
            out.append(query)
    return out[:4]


async def refine(
    groups,
    budget,
    occasion,
    intent=None,
    policy=None,
    *,
    target_ids=None,
    max_calls=32,
    time_limit=95,
    max_rounds=5,
    controller_state=None,
    query_hints=None,
    client=None,
):
    from .inventory import area
    from .selection import select
    import time

    groups = enrich_groups(deepcopy(groups))
    intent, policy = intent or {}, policy or {}
    included = [g for g in groups if g["included"]]
    counts, _ = eligible_counts(groups, intent, policy)
    eligible = [
        g
        for g in included
        if not g["locked"]
        and not g["owned"]
        and (target_ids is None or g["id"] in target_ids)
    ]
    targets = sorted(
        eligible,
        key=lambda g: (
            counts.get(g["id"], 0) > 0 and not g.get("visual_recovery_needed"),
            not g.get("required", True),
            -g.get("importance", 1),
            -area(g.get("crop")),
        ),
    )
    for g in targets:
        g.pop("recovery_stop_reason", None)
    ceiling = budget + (
        policy.get("max_increase_cents", 0) if policy.get("allow_higher_budget") else 0
    )
    caps = residual_caps(groups, ceiling, intent, policy)
    state = controller_state if controller_state is not None else {}
    planning_groups = state.get("planning_groups", targets)
    planning_key = tuple(g["id"] for g in planning_groups)
    if planning_key in state.setdefault("plans", {}):
        plan, status = state["plans"][planning_key]
    else:
        state["planner_invocations"] = state.get("planner_invocations", 0) + 1
        plan, status = await plan_queries(
            planning_groups,
            occasion,
            intent,
            dict(original_budget_cents=budget, residual_component_caps=caps),
        )
        state["plans"][planning_key] = (plan, status)
    filters = [
        dict(
            planner_cache_hit=planning_key in state.setdefault("planned_before", set()),
            refinement_model=status,
            planner_schema="component_queries_v2",
            budget_strategy="residual_with_remaining_minimum_reserves",
        )
    ]
    state["planned_before"].add(planning_key)
    query_lists = {
        g["id"]: recovery_queries(
            g, [q.query for q in plan.queries if q.component_id == g["id"]], intent
        )
        for g in targets
    }
    for g in targets:
        hint = (query_hints or {}).get(g["id"])
        if hint:
            hint_queries = recovery_queries(g, [hint], intent)
            anchored = next((q for q in hint_queries if hint in q), None)
            if anchored:
                query_lists[g["id"]].insert(0, anchored)
    costume_targets = [
        g
        for g in targets
        if g["category"]
        in {"wig", "armor", "shoulder armor", "prop", "costume bundle", "helmet"}
    ]
    if plan.bundle_query and targets and (controller_state is None or costume_targets):
        # One bundle attempt shares the same global allowance; explicit coverage
        # still passes each component's eligibility checks below.
        target = next(
            (
                g
                for g in targets
                if g["category"]
                in {
                    "wig",
                    "armor",
                    "shoulder armor",
                    "prop",
                    "costume bundle",
                    "helmet",
                }
            ),
            targets[0],
        )
        query_lists[target["id"]].insert(1, plan.bundle_query)
    initial_missing = {
        g["id"]
        for g in targets
        if not counts.get(g["id"]) or g.get("visual_recovery_needed")
    }
    attempts = {g["id"]: 0 for g in targets}
    errors = {}
    calls = 0
    query_cache = state.setdefault("query_cache", {})
    attempted_queries = state.setdefault("attempted_queries", set())
    start = time.monotonic()
    c = client or McpClient()
    try:
        provider = AisumProvider(c, call)
        # Round-robin: every missing component gets a first attempt before any gets
        # its second. Missing requirements precede optional/evidence upgrades.
        for round_index in range(max_rounds):
            for g in targets:
                cid = g["id"]
                if round_index >= len(query_lists[cid]):
                    continue
                current, _ = eligible_counts(groups, intent, policy)
                basket = select(groups, budget, intent, policy)
                selected_group = next(x for x in basket["groups"] if x["id"] == cid)
                selected_product = next(
                    (
                        p
                        for p in selected_group["candidates"]
                        if p["id"] == selected_group["selected_id"]
                    ),
                    None,
                )
                from .eligibility import assess

                reference_resolved = True
                if selected_product:
                    assessment = assess(
                        selected_product,
                        g,
                        intent,
                        policy,
                        type_checked=bool(selected_product.get("bundle")),
                    )
                    reference_resolved = not any(
                        x.startswith("reference_") for x in assessment["unknown"]
                    ) and not any(
                        x["attribute"].startswith("reference_")
                        for x in assessment["deviations"]
                    )
                if (
                    (round_index or (cid not in initial_missing and target_ids is None))
                    and current.get(cid)
                    and basket["feasible"]
                    and reference_resolved
                    and not g.get("visual_recovery_needed")
                ):
                    g["recovery_stop_reason"] = "eligible_complete_basket_found"
                    continue
                if calls >= max_calls or time.monotonic() - start >= time_limit:
                    g["recovery_stop_reason"] = "search_allowance_exhausted"
                    continue
                # Do not spend an extra search on an already-covered minor slot while
                # a missing required target has not had its first attempt.
                if cid not in initial_missing and (
                    round_index > 1
                    or any(
                        not current.get(x["id"]) and x.get("required", True)
                        for x in targets
                    )
                ):
                    continue
                available = [
                    q
                    for q in dict.fromkeys(query_lists[cid])
                    if (cid, " ".join(q.casefold().split())) not in attempted_queries
                ]
                if not available:
                    g["recovery_stop_reason"] = "equivalent_queries_exhausted"
                    continue
                query = available[0]
                cap = residual_caps(groups, ceiling, intent, policy).get(cid, ceiling)
                quantity = g.get("quantity", 1)
                if query == plan.bundle_query:
                    cap = max(0, ceiling - fixed_purchase_cost(groups))
                    quantity = 1
                log = dict(
                    provider="aisum",
                    component_id=cid,
                    category=g["category"],
                    query=query,
                    max_price_cents=cap // quantity,
                    round=round_index + 1,
                )
                cache_key = (query.casefold().strip(), cap // quantity)
                if cache_key not in query_cache:
                    calls += 1
                attempted_queries.add((cid, " ".join(query.casefold().split())))
                attempts[cid] += 1
                t = time.monotonic()
                try:
                    log["query_cache_hit"] = cache_key in query_cache
                    if cache_key in query_cache:
                        payload = deepcopy(query_cache[cache_key])
                    else:
                        state["provider_calls"] = state.get("provider_calls", 0) + 1
                        payload = await asyncio.wait_for(
                            provider.search_text(
                                query, max_price_cents=cap // quantity
                            ),
                            timeout=min(
                                12, max(0.01, time_limit - (time.monotonic() - start))
                            ),
                        )
                        query_cache[cache_key] = deepcopy(payload)
                    if not isinstance(payload, dict) or not isinstance(
                        payload.get("results", []), list
                    ):
                        raise McpError(
                            "Malformed provider results", code="INVALID_RESPONSE"
                        )
                    products = normalize(payload.get("results", []))
                    for p in products:
                        p["source"] = "text"
                    offers = attach_coverage(products, included, cid)
                    # Rejection diagnostics are logged; only eligible additions are
                    # retained ahead of bounded shortlist pruning.
                    additions = []
                    reasons = []
                    for p in offers:
                        a = assess(
                            p, g, intent, policy, type_checked=bool(p.get("bundle"))
                        )
                        if p.get("bundle"):
                            for covered in included:
                                if covered["id"] in p["coverage"]:
                                    check = assess(
                                        p, covered, intent, policy, type_checked=True
                                    )
                                    if not check["eligible"]:
                                        a = dict(
                                            eligible=False,
                                            reasons=a["reasons"] + check["reasons"],
                                        )
                        if a["eligible"]:
                            additions.append(p)
                        else:
                            reasons.append(
                                dict(product_id=p["id"], reasons=a["reasons"])
                            )
                    for target in included:
                        new = [p for p in offers if target["id"] in p["coverage"]]
                        pool = {p["id"]: p for p in target["candidates"]}
                        for p in new:
                            pool.setdefault(p["id"], p)
                        valid = []
                        invalid = []
                        for p in pool.values():
                            a = assess(
                                p,
                                target,
                                intent,
                                policy,
                                type_checked=bool(p.get("bundle")),
                            )
                            (valid if a["eligible"] else invalid).append(p)
                        fixed = [
                            p
                            for p in valid
                            if p["id"] == target["selected_id"]
                            and (
                                target["locked"]
                                or target["owned"]
                                or controller_state is not None
                            )
                        ]

                        def evidence_order(p):
                            a = assess(
                                p,
                                target,
                                intent,
                                policy,
                                type_checked=bool(p.get("bundle")),
                            )
                            from .visual import visual_value

                            return (
                                -(visual_value(p, target) or 0),
                                -len(a["matched_attributes"]),
                                len(a["deviations"]),
                                len(a["unknown"]),
                                -len(
                                    set(re.findall(r"[a-z]+", query.lower()))
                                    & set(
                                        re.findall(r"[a-z]+", p.get("name", "").lower())
                                    )
                                ),
                                p["price_cents"],
                            )

                        valid.sort(key=evidence_order)
                        image_rows = [p for p in valid if p.get("source") == "image"][
                            :6
                        ]
                        keep = list(
                            {
                                p["id"]: p for p in fixed + valid[:8] + image_rows
                            }.values()
                        )
                        for p in (
                            sorted(valid, key=lambda p: p["price_cents"]) + invalid
                        ):
                            if p not in keep:
                                keep.append(p)
                            if len(keep) >= 24:
                                break
                        target["candidates"] = keep
                    errors.pop(cid, None)
                    log.update(
                        status="searched",
                        raw_candidate_count=len(products),
                        eligible_candidate_count=len(additions),
                        rejections=reasons,
                        applied_filters=payload.get("applied_filters", {}),
                        ignored_filters=payload.get("ignored_filters", []),
                    )
                except (McpError, TimeoutError) as e:
                    errors[cid] = type(e).__name__
                    log.update(
                        status="search_failed",
                        error_type=type(e).__name__,
                        error_code=getattr(e, "code", None),
                    )
                log["elapsed_ms"] = round((time.monotonic() - t) * 1000)
                filters.append(log)
        current, _ = eligible_counts(groups, intent, policy)
        result = select(groups, budget, intent, policy)
        for g in included:
            cid = g["id"]
            if controller_state is not None and cid not in query_lists:
                continue
            g["recovery_attempts"] = g.get("recovery_attempts", 0) + attempts.get(
                cid, 0
            )
            if current.get(cid):
                selected = next(x for x in result["groups"] if x["id"] == cid)
                g["retrieval_state"] = (
                    "matched"
                    if selected.get("selected_id")
                    and (result.get("total_cents") or 0) <= budget
                    else "blocked_by_budget"
                    if not result["missing_components"]
                    or min((p["price_cents"] for p in g["candidates"]), default=0)
                    > budget
                    else "eligible_match_not_selected"
                )
            elif errors.get(cid):
                g["retrieval_state"] = "search_failed"
            elif attempts.get(cid) or (cid in initial_missing and g["candidates"]):
                g["retrieval_state"] = (
                    "candidates_rejected"
                    if g["candidates"]
                    or any(
                        l.get("rejections")
                        for l in filters
                        if l.get("component_id") == cid
                    )
                    else "no_eligible_match_found"
                )
            else:
                g["retrieval_state"] = (
                    "detected_but_not_searched"
                    if g.get("reference_detected", True)
                    else "not_detected"
                )
            g.setdefault(
                "recovery_stop_reason",
                "queries_exhausted" if attempts.get(cid) else "not_targeted",
            )
            filters.append(
                dict(
                    component_id=cid,
                    status=g["retrieval_state"],
                    stopping_reason=g["recovery_stop_reason"],
                    attempts=attempts.get(cid, 0),
                    eligible_count=current.get(cid, 0),
                )
            )
        return groups, filters
    finally:
        if client is None:
            await c.aclose()
