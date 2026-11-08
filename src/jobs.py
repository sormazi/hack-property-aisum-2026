"""Refresh-driven durable jobs. A Firestore lease prevents duplicate external calls."""

import asyncio
import time
from starlette.concurrency import run_in_threadpool
from . import search
from .looks import owned
from .selection import select
from .components import enrich_groups
from .mcp_client import McpError


async def advance(store, jid, uid, uploads):
    claimed = False

    def claim(old):
        nonlocal claimed
        job = owned(old, uid)
        now = time.time()
        if job["stage"] in ("complete", "failed"):
            return job
        if job.get("lease_until", 0) > now:
            return job
        if job["stage"] in ("searching", "refining"):
            # The instance died during an external call. Do not duplicate an ambiguous call.
            job.update(
                stage="failed",
                error="Processing was interrupted. Your previous results are safe; create a new look to retry.",
                lease_until=0,
            )
            return job
        claimed = True
        job["stage"] = "searching" if job["stage"] == "queued" else "refining"
        job["lease_until"] = now + 360
        job["updated_at"] = now
        return job

    job = await run_in_threadpool(store.mutate, "jobs", jid, claim)
    if not claimed:
        if job["stage"] == "failed":
            await run_in_threadpool(store.release, job)
        return job
    try:
        request = job["request"]
        budget = request["budget_cents"]
        if job["stage"] == "searching":
            if request.get("image_url"):
                groups, filters = await asyncio.wait_for(
                    search.image(request["image_url"]), timeout=140
                )
            else:
                # No reference photo: start from the user's chosen pieces only; the
                # refinement stage below finds products for them by text search.
                groups, filters = (
                    [],
                    dict(
                        provider="aisum",
                        status="no_reference",
                        note="No reference photo. Products were searched from the pieces you chose.",
                    ),
                )
            if request.get("schema_version") == 2:
                groups = search.prepare_components(groups, request.get("components"))
            if request.get("seeds"):
                seeds = request["seeds"]
                groups = [
                    g
                    for g in groups
                    if g["category"] not in {s["category"] for s in seeds}
                ] + seeds
                if len(groups) > 16:
                    raise McpError(
                        "The saved pieces would exceed sixteen components.",
                        code="TOO_MANY_ITEMS",
                    )
            if request.get("seed"):
                seed = request["seed"]
                seed["id"] = "seed"
                # A seed is deliberately included as a separate editable category.
                remaining = [g for g in groups if g["category"] != seed["category"]]
                if len(remaining) >= 8:
                    raise McpError(
                        "The saved piece would add a ninth category. Use a reference photo with fewer pieces.",
                        code="TOO_MANY_ITEMS",
                    )
                groups = remaining + [seed]
                if request.get("schema_version") == 2:
                    groups = enrich_groups(groups)
            job.update(
                groups=groups, filters=[filters], stage="selecting", lease_until=0
            )
            await run_in_threadpool(store.put, "jobs", jid, job)
            return job
        groups, result, additional_logs, warnings = await quality_result(job)
        job["filters"] += additional_logs
        intent = request.get("character_intent", {})
        policy = request.get("search_policy", {})
        now = time.time()
        look = dict(
            id=jid,
            uid=uid,
            name="Untitled look",
            reference_url=None
            if "/api/reference/" in (request.get("image_url") or "/api/reference/")
            else request["image_url"],
            budget_cents=budget,
            initial_budget_cents=budget,
            schema_version=request.get("schema_version", 1),
            character_intent=intent,
            search_policy=policy,
            currency="USD",
            occasion=request.get("occasion", ""),
            created_at=now,
            updated_at=now,
            revision=1,
            share_hash=None,
            filters=job["filters"],
            warnings=warnings,
            **result,
        )
        # Deterministic look ID makes completion repeat-safe.
        await run_in_threadpool(store.put, "looks", jid, look)
        job.update(stage="complete", look_id=jid, lease_until=0, updated_at=now)
    except McpError as e:
        job.update(
            stage="failed",
            error=str(e),
            code=e.code,
            retry_after_s=e.retry_after_s,
            lease_until=0,
        )
    except (asyncio.TimeoutError, TimeoutError):
        job.update(
            stage="failed",
            error="Search timed out. Try another image or create a new look to retry.",
            code="TIMEOUT",
            lease_until=0,
        )
    except Exception:
        job.update(
            stage="failed",
            error="The search could not finish. Please try again in a moment.",
            code="PROCESSING_ERROR",
            lease_until=0,
        )
    await run_in_threadpool(store.put, "jobs", jid, job)
    await run_in_threadpool(store.release, job)
    if (
        job["stage"] in ("failed", "complete")
        and uploads is not None
        and job["request"].get("image_url")
    ):
        await run_in_threadpool(uploads.erase, job["request"]["image_url"], uid)
    return job


def view(job):
    return {
        k: job[k]
        for k in ["id", "stage", "look_id", "error", "code", "retry_after_s"]
        if k in job
    }


async def quality_result(job):
    from .visual import VisualSession

    request = job["request"]
    groups = job["groups"]
    budget = request["budget_cents"]
    intent = request.get("character_intent", {})
    policy = request.get("search_policy", {})
    logs = []
    warnings = []
    async with VisualSession(request.get("image_url")) as session:
        groups, timing = await session.rank(groups, intent, policy)
        logs.append(timing)
        result = select(groups, budget, intent, policy)
        weak = any(g.get("visual_recovery_needed") for g in groups)
        quality_request = (
            intent.get("confirmed")
            or request.get("components") is not None
            or any(g.get("must_match") for g in groups)
        )
        if groups and (not result["feasible"] or weak or quality_request):
            try:
                groups, records = await asyncio.wait_for(
                    search.refine(
                        groups,
                        budget,
                        request.get("occasion", ""),
                        intent=intent,
                        policy=policy,
                    ),
                    timeout=140,
                )
                logs += records
                groups, timing = await session.rank(groups, intent, policy)
                logs.append(timing)
                result = select(groups, budget, intent, policy)
            except (McpError, TimeoutError):
                warnings.append(
                    "Additional search was unavailable; retained candidates are shown."
                )
        if any(g.get("visual_status") == "unavailable_or_uncertain" for g in groups):
            warnings.append(
                "Some component images could not be reliably compared; visual fidelity is unconfirmed."
            )
    return groups, result, logs, warnings
