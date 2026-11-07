"""Refresh-driven durable jobs. A Firestore lease prevents duplicate external calls."""

import asyncio
import time
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from . import search
from .looks import owned
from .selection import select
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
        job["lease_until"] = now + 180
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
            groups, filters = await asyncio.wait_for(
                search.image(request["image_url"]), timeout=140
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
            job.update(
                groups=groups, filters=[filters], stage="selecting", lease_until=0
            )
            await run_in_threadpool(store.put, "jobs", jid, job)
            await run_in_threadpool(uploads.erase, request["image_url"], uid)
            return job
        groups = job["groups"]
        result = select(groups, budget)
        warnings = []
        if not result["feasible"] and groups:
            try:
                groups, filters = await asyncio.wait_for(
                    search.refine(groups, budget, request.get("occasion", "")),
                    timeout=140,
                )
                job["filters"] += filters
                result = select(groups, budget)
            except (McpError, asyncio.TimeoutError):
                warnings.append(
                    "Additional lower-price search was unavailable. Original matches are shown."
                )
        now = time.time()
        look = dict(
            id=jid,
            uid=uid,
            name="Untitled look",
            reference_url=None
            if "/api/reference/" in request["image_url"]
            else request["image_url"],
            budget_cents=budget,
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
    if job["stage"] == "failed":
        await run_in_threadpool(uploads.erase, job["request"]["image_url"], uid)
    return job


def view(job):
    return {
        k: job[k]
        for k in ["id", "stage", "look_id", "error", "code", "retry_after_s"]
        if k in job
    }
