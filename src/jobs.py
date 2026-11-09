"""Refresh-driven durable jobs. A Firestore lease prevents duplicate external calls."""

import asyncio
import time
from starlette.concurrency import run_in_threadpool
from . import search, config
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
        # Pin backend policy for this job; a rollout changes new jobs, not an
        # in-flight request's detection/verification contract.
        job.setdefault("search_pipeline", config.SEARCH_V2_MODE)
        job["stage"] = "searching" if job["stage"] == "queued" else "refining"
        job["quality_progress"] = dict(
            version="quality-controller-v1",
            stage=job["stage"],
            status="provisional",
            completed_components=0,
            total_components=len(job["groups"]) if "groups" in job else None,
            current_component_id=None,
            current_action=None,
            unresolved_component_ids=[],
            stopping_reason=None,
            message="Inspecting reference and retrieving candidates."
            if job["stage"] == "searching"
            else "Checking retained candidate evidence.",
        )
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
            from . import demo

            if (
                job.get("search_pipeline", "off") == "off"
                and request.get("image_url")
                and await demo.matches(request["image_url"])
            ):
                # DEMO FIXTURE (see src/demo.py): the hackathon demo photo returns
                # hand-reviewed listings; every other photo takes the normal search.
                groups, filters = demo.groups(), dict(
                    provider="aisum",
                    status="demo_fixture",
                    note="Demo reference: hand-reviewed listings.",
                )
            elif request.get("image_url"):
                groups, filters = await asyncio.wait_for(
                    search.image(request["image_url"], request.get("focus")),
                    timeout=140,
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
            if filters.get("status") == "demo_fixture":
                # Demo picks were reviewed by a person; keep the image gate off them.
                for g in groups:
                    if g.get("reference_provenance") == "demo_fixture":
                        g["reference_detected"] = False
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
                # A seed is deliberately included as a separate editable category;
                # keep it and trim the ranked image groups to the eight-category limit.
                remaining = [g for g in groups if g["category"] != seed["category"]][:7]
                groups = remaining + [seed]
                if request.get("schema_version") == 2:
                    groups = enrich_groups(groups)
            job.update(
                groups=groups, filters=[filters], stage="selecting", lease_until=0
            )
            job["quality_progress"].update(
                stage="selecting",
                total_components=len(groups),
                message="Reference inventory retained; waiting for quality assessment.",
            )
            await run_in_threadpool(store.put, "jobs", jid, job)
            return job
        claimed_lease = job["lease_until"]

        async def is_current():
            current = await run_in_threadpool(store.get, "jobs", jid, uid)
            return (
                current.get("lease_until") == claimed_lease
                and current.get("stage") == job["stage"]
            )

        async def progress(value):
            def update(current):
                if current.get("lease_until") == claimed_lease:
                    current["quality_progress"] = value
                return current

            await run_in_threadpool(store.mutate, "jobs", jid, update)

        groups, result, additional_logs, warnings = await quality_result(
            job, emit=progress, is_current=is_current
        )
        job["quality_progress"] = result["quality_progress"]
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
            matching_mode=request.get("matching_mode", "RECREATE_REFERENCE"),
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
        if e.code == "SUPERSEDED":
            return await run_in_threadpool(store.get, "jobs", jid, uid)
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
    job = dict(job)
    if job["stage"] == "failed":
        job["quality_progress"] = dict(
            job.get("quality_progress", {}),
            version="quality-controller-v1",
            stage="failed",
            status="final",
            current_action="STOP",
            current_component_id=None,
            stopping_reason=job.get("code", "processing_interrupted"),
            message="Processing stopped; no further work is running.",
        )
    result = {
        "progress_contract": "loading-v1",
        "has_reference": bool(job.get("request", {}).get("image_url")),
        "progress_revision": job.get("updated_at"),
        "budget_cents": job.get("request", {}).get("budget_cents"),
        "requested_components": [
            {k: c[k] for k in ("id", "category", "label", "quantity") if k in c}
            for c in job.get("request", {}).get("components", []) or []
        ],
        "live_corrections_supported": False,
        "provisional_candidates_available": False,
    }
    result.update(
        {
            k: job[k]
            for k in [
                "id",
                "stage",
                "look_id",
                "error",
                "code",
                "retry_after_s",
                "quality_progress",
            ]
            if k in job
        }
    )
    return result


async def quality_result(job, *, emit=None, is_current=None):
    if job.get("search_pipeline", config.SEARCH_V2_MODE) != "off":
        from .search_v2.session import run
    else:
        from .controller import run
    return await run(job, emit=emit, is_current=is_current)
