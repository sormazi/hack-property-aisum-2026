"""Bounded parallel text recovery over the existing AISUM adapter.

No new API/crop capability claims. Reference image retrieval happens once in the
existing detection phase. Query provenance stays on each internal search record.
"""

import asyncio
from copy import deepcopy
from ..providers import AisumProvider, attach_coverage
from ..products import normalize
from ..basket import residual_caps
from ..controller import query_hint
from ..visual import prominence
from .policy import decision


def queries(group):
    first = query_hint(group, "no_eligible_candidates")
    features = group.get("reference_features", {})
    broad = " ".join(
        str(x)
        for x in [features.get("color"), group.get("subtype") or group["category"]]
        if x
    )
    # Equivalent wording is deduplicated across waves by the caller's allowance.
    return list(
        dict.fromkeys(" ".join(q.casefold().split()) for q in [first, broad] if q)
    )


async def recover(
    groups,
    budget,
    intent,
    policy,
    client,
    caller,
    *,
    is_current=None,
    max_calls=8,
    concurrency=2,
    attempted=None,
):
    groups = deepcopy(groups)
    attempted = attempted if attempted is not None else set()
    targets = sorted(
        [
            g
            for g in groups
            if g["included"]
            and not g["owned"]
            and not g["locked"]
            and not any(
                decision(p, g, intent, policy)["shortlist"] for p in g["candidates"]
            )
        ],
        key=lambda g: (not g.get("required", True), -prominence(g)),
    )
    caps = residual_caps(groups, budget, intent, policy)
    work = []
    # Round robin: every missing component's first query before a second query.
    for round_ in range(2):
        for g in targets:
            variants = queries(g)
            if (
                round_ < len(variants)
                and (g["id"], variants[round_]) not in attempted
                and len(work) < max_calls
            ):
                q = variants[round_]
                attempted.add((g["id"], q))
                work.append((g, q))
    sem = asyncio.Semaphore(concurrency)
    provider = AisumProvider(client, caller)

    async def one(g, query):
        async with sem:
            if is_current and not await is_current():
                from ..mcp_client import McpError

                raise McpError("Newer work was preserved.", code="SUPERSEDED")
            log = dict(
                provider="aisum",
                component_id=g["id"],
                query=query,
                status="searched",
                candidate_count=0,
            )
            try:
                payload = await provider.search_text(query, caps.get(g["id"], budget))
                if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                    raise ValueError("Malformed AISUM text-search results envelope")
                products = attach_coverage(
                    normalize(payload["results"]), groups, g["id"]
                )
                for product in products:
                    product["source"] = "text"
                log["candidate_count"] = len(products)
                return g, products, log
            except Exception as e:
                if getattr(e, "code", None) == "SUPERSEDED":
                    raise
                log.update(status="search_failed", error_type=type(e).__name__)
                return g, [], log

    records = []
    for g, products, log in await asyncio.gather(*(one(g, q) for g, q in work)):
        seen = {
            (p["id"], p.get("image_url"), p.get("variant_id")) for p in g["candidates"]
        }
        for p in products:
            key = (p["id"], p.get("image_url"), p.get("variant_id"))
            if key not in seen:
                g["candidates"].append(p)
                seen.add(key)
        g["candidates"] = g["candidates"][:40]
        log["stopping_reason"] = "bounded_query_wave"
        records.append(log)
    return groups, records
