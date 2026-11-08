"""Bounded AISUM coordination through the provider adapter; no merchant integrations."""

import asyncio
from copy import deepcopy
from .products import detections, normalize, category_match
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


async def image(url):
    c = McpClient()
    try:
        payload = await AisumProvider(c, call).search_image(url)
        if len(payload.get("detections", [])) > 8:
            raise McpError(
                "More than eight fashion pieces were detected. Use a photo with fewer pieces.",
                code="TOO_MANY_ITEMS",
            )
        return detections(payload), dict(
            provider="aisum",
            status="searched",
            applied_filters=payload.get("applied_filters", {}),
            ignored_filters=payload.get("ignored_filters", []),
            note=payload.get("note", ""),
        )
    finally:
        await c.aclose()


def prepare_components(image_groups, specs=None):
    groups = enrich_groups(image_groups if specs is None else [], specs)
    if specs is not None:
        products = [p for g in image_groups for p in g["candidates"]]
        for g in groups:
            g["candidates"] = attach_coverage(
                [p for p in products if type_matches(p, g["category"])], groups, g["id"]
            )[:12]
    else:
        for g in groups:
            g["candidates"] = attach_coverage(g["candidates"], groups, g["id"])
    return groups


async def refine(groups, budget, occasion, intent=None, policy=None):
    groups = deepcopy(groups)
    c = McpClient()
    filters = []
    intent = intent or {}
    policy = policy or {}
    modern = any(g.get("_basket_v2") for g in groups)
    try:
        included = [g for g in groups if g["included"]]
        eligible = [g for g in included if not g["locked"] and not g["owned"]]
        # Normally 3 searches; pieces with no products yet (e.g. a look without a
        # reference photo) each need one, up to 6, so none is left empty.
        limit = max(3, min(6, sum(1 for g in eligible if not g["candidates"])))
        targets = sorted(
            eligible,
            key=lambda g: (
                -len(g.get("must_match", [])),
                -g.get("importance", 1),
                not not g["candidates"],
                -min((p["price_cents"] for p in g["candidates"]), default=10**9),
            ),
        )[:limit]
        search_ceiling = budget + (
            policy.get("max_increase_cents", 0)
            if policy.get("allow_higher_budget")
            else 0
        )
        caps = (
            residual_caps(groups, search_ceiling, intent, policy)
            if modern
            else residual_caps(enrich_groups(groups), budget)
        )
        plan, status = await plan_queries(
            targets,
            occasion,
            intent,
            dict(original_budget_cents=budget, residual_component_caps=caps),
        )
        filters.append(
            dict(
                refinement_model=status,
                planner_schema="component_queries_v1",
                budget_strategy="residual_with_remaining_minimum_reserves",
            )
        )
        provider = AisumProvider(c, call)
        requests = [
            (
                g,
                next(q.query for q in plan.queries if q.component_id == g["id"]),
                caps.get(g["id"], budget),
            )
            for g in targets
        ]
        # One optional set search; no claimed coverage until the returned title names parts.
        if modern and plan.bundle_query:
            requests.append(
                (
                    None,
                    plan.bundle_query,
                    max(
                        0,
                        search_ceiling - fixed_purchase_cost(included),
                    ),
                )
            )
        for g, query, cap in requests:
            quantity = g.get("quantity", 1) if g else 1
            payload = await provider.search_text(query, max_price_cents=cap // quantity)
            products = normalize(payload.get("results", []))
            for p in products:
                p["source"] = "text"
            if modern:
                offers = attach_coverage(products, included, g["id"] if g else None)
                for target in included:
                    additions = [p for p in offers if target["id"] in p["coverage"]]
                    existing = target["candidates"]
                    known = {(p["id"], str(p.get("coverage"))) for p in existing}
                    merged = existing + [
                        p
                        for p in additions
                        if (p["id"], str(p.get("coverage"))) not in known
                    ]
                    # Retain visual and inexpensive candidates; the basket engine bounds larger pools.
                    keep = merged[:8]
                    for p in sorted(merged, key=lambda p: p["price_cents"]):
                        if p not in keep:
                            keep.append(p)
                        if len(keep) >= 16:
                            break
                    target["candidates"] = keep
            else:
                new = [p for p in products if category_match(p, g["category"])]
                merged = g["candidates"] + [
                    p for p in new if p["id"] not in {x["id"] for x in g["candidates"]}
                ]
                keep = merged[:3]
                for p in sorted(merged, key=lambda p: p["price_cents"]):
                    if p["id"] not in {x["id"] for x in keep}:
                        keep.append(p)
                    if len(keep) == 6:
                        break
                g["candidates"] = keep
            filters.append(
                dict(
                    provider="aisum",
                    status="searched",
                    category=g["category"] if g else "costume bundle",
                    max_price_cents=cap // quantity,
                    applied_filters=payload.get("applied_filters", {}),
                    ignored_filters=payload.get("ignored_filters", []),
                )
            )
        return groups, filters
    finally:
        await c.aclose()
