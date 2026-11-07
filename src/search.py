"""Bounded AISUM search; at most one image call + three targeted text calls (+ one rate retry)."""

import asyncio
from .products import detections, normalize, category_match
from .selection import select
from .refinement import queries
from .mcp_client import McpClient, McpError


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
        p = await call(
            c, "search_products_by_image", dict(image_url=url, top_k=20, min_score=0.35)
        )
        if len(p.get("detections", [])) > 8:
            raise McpError(
                "More than eight pieces were detected. Use a photo of one person's outfit with up to eight pieces.",
                code="TOO_MANY_ITEMS",
            )
        return detections(p), dict(
            applied_filters=p.get("applied_filters", {}),
            ignored_filters=p.get("ignored_filters", []),
            note=p.get("note", ""),
        )
    finally:
        await c.aclose()


async def refine(groups, budget, occasion):
    c = McpClient()
    filters = []
    try:
        included = [g for g in groups if g["included"]]
        # Target cheapest missing/most expensive categories, at most three once.
        targets = sorted(
            [g for g in included if not g["locked"] and not g["owned"]],
            key=lambda g: min(
                (p["price_cents"] for p in g["candidates"]), default=10**9
            ),
            reverse=True,
        )[:3]
        cap = budget / max(1, len(included)) / 100
        planned, model_status = await queries(targets, occasion)
        filters.append(dict(refinement_model=model_status))
        for g in targets:
            p = await call(
                c,
                "search_products_by_text",
                dict(
                    query=planned[g["id"]],
                    domain=["fashion", "jewelry_bags"],
                    max_price=round(cap, 2),
                    top_k=10,
                ),
            )
            new = [
                p
                for p in normalize(p.get("results", []))
                if category_match(p, g["category"])
            ]
            for item in new:
                item["source"] = "text"
            # Text refinement is labelled; its scores aren't compared to image scores.
            existing = g["candidates"]
            seen = {x["id"] for x in existing}
            merged = existing + [x for x in new if x["id"] not in seen]
            # Preserve up to 3 visual matches and 3 cheapest alternatives.
            keep = merged[:3]
            for x in sorted(merged, key=lambda x: x["price_cents"]):
                if x["id"] not in {v["id"] for v in keep}:
                    keep.append(x)
                if len(keep) == 6:
                    break
            g["candidates"] = keep
            filters.append(
                dict(
                    category=g["category"],
                    applied_filters=p.get("applied_filters", {}),
                    ignored_filters=p.get("ignored_filters", []),
                )
            )
        return groups, filters
    finally:
        await c.aclose()
