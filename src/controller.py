"""Bounded adaptive orchestration over existing retrieval, vision and basket engines."""

import time
import asyncio
import httpx
from copy import deepcopy
from . import search
from .components import enrich_groups
from .selection import select
from .quality import evaluate, priority, signature, scope
from .visual import VisualSession
from .mcp_client import McpClient, McpError

VERSION = "quality-controller-v1"


async def run(
    job,
    *,
    emit=None,
    is_current=None,
    session_factory=VisualSession,
    max_calls=32,
    search_seconds=95,
    visual_passes=4,
):
    request = job["request"]
    from .inventory import reconcile_inner_layers

    groups = reconcile_inner_layers(enrich_groups(deepcopy(job["groups"])))
    matching_mode = request.get("matching_mode", "RECREATE_REFERENCE")
    requested_context = request.get("occasion", "")
    occasion = requested_context if matching_mode == "ADAPT_TO_OCCASION" else ""
    budget = request["budget_cents"]
    intent, policy = (
        request.get("character_intent", {}),
        request.get("search_policy", {}),
    )
    logs, warnings, events = [], [], []
    attempted, stopped, optimized = set(), {}, set()
    stale_rounds = {}
    state = {
        "planning_groups": [
            g for g in groups if g["included"] and not g["locked"] and not g["owned"]
        ]
    }
    calls = 0
    search_used = 0.0
    passes = 0
    started = time.monotonic()
    timings = dict(eligibility_selection_ms=0, recovery_ms=0, visual_ms=0)

    async def current():
        if is_current and not await is_current():
            raise McpError("Newer work was preserved.", code="SUPERSEDED")

    def choose():
        t = time.monotonic()
        result = select(groups, budget, intent, policy)
        timings["eligibility_selection_ms"] += round((time.monotonic() - t) * 1000)
        return result

    async def publish(
        stage, assessments, component=None, action=None, reason=None, final=False
    ):
        await current()
        unresolved = [a["component_id"] for a in assessments if a["unresolved"]]
        event = dict(
            stage=stage,
            component_id=component,
            action=action,
            reason=reason,
            elapsed_ms=round((time.monotonic() - started) * 1000),
        )
        events.append(event)
        progress = dict(
            version=VERSION,
            stage=stage,
            status="final" if final else "provisional",
            completed_components=sum(not a["unresolved"] for a in assessments),
            total_components=len(assessments),
            current_component_id=component,
            current_action=action,
            unresolved_component_ids=unresolved,
            stopping_reason=reason if final else None,
            message=(
                "Checking the selected combination against the reference."
                if stage == "whole_outfit_review"
                else "Results retained; review unresolved components."
                if final and unresolved
                else "Quality assessment finished."
                if final
                else {
                    "RERANK": "Comparing retained candidate images.",
                    "RETRIEVE": "Searching a missing component.",
                    "REFINE_QUERY": "Searching for an observed missing detail.",
                    "OPTIMIZE_BASKET": "Selecting within the confirmed budget.",
                }.get(action, "Checking component evidence.")
            ),
        )
        if emit:
            await emit(progress)
        return progress

    result = choose()
    async with session_factory(
        request.get("image_url"), is_current=is_current
    ) as session:
        client = McpClient()
        try:
            # Each step makes one bounded decision. Every missing required target gets
            # a turn before a second attempt or an optional quality improvement.
            turns = {}
            while True:
                await current()
                from .precision import region_recheck

                if passes < visual_passes and session.used_seconds < session.deadline:
                    for g in groups:
                        recovery = region_recheck(g, request.get("focus"))
                        if recovery:
                            g["crop_recovery"] = recovery
                            g["crop"] = recovery["expanded_crop"]
                            g.pop("visual_reference_key", None)
                            attempted.discard(g["id"])
                assessments = evaluate(
                    groups,
                    result,
                    intent,
                    policy,
                    attempted=attempted,
                    stopped=stopped,
                    budget_cents=budget,
                )
                mapping = {g["id"]: g for g in groups}
                actionable = [
                    a
                    for a in assessments
                    if a["action"]
                    in {"RERANK", "RETRIEVE", "REFINE_QUERY", "OPTIMIZE_BASKET"}
                ]
                if not actionable:
                    break
                a = min(
                    actionable,
                    key=lambda a: (
                        priority(mapping[a["component_id"]], a)[:2],
                        turns.get(a["component_id"], 0),
                        priority(mapping[a["component_id"]], a)[2:],
                    ),
                )
                cid, action = a["component_id"], a["action"]
                turns[cid] = turns.get(cid, 0) + 1
                await publish("quality_control", assessments, cid, action, a["reason"])
                before = signature(groups, result)
                if action == "OPTIMIZE_BASKET":
                    if cid in optimized:
                        stopped[cid] = (
                            "blocked_by_confirmed_budget_or_purchase_constraints"
                        )
                        continue
                    optimized.add(cid)
                    result = choose()
                elif action == "RERANK":
                    cohort = sorted(
                        [x for x in actionable if x["action"] == "RERANK"],
                        key=lambda x: priority(mapping[x["component_id"]], x),
                    )[: getattr(session, "max_components", 3)]
                    target_ids = [x["component_id"] for x in cohort]
                    attempted.update(target_ids)
                    if (
                        passes >= visual_passes
                        or session.used_seconds >= session.deadline
                    ):
                        for target_id in target_ids:
                            stopped[target_id] = "visual_allowance_exhausted"
                        continue
                    t = time.monotonic()
                    groups, record = await session.rank(
                        groups, intent, policy, target_ids=target_ids
                    )
                    await current()
                    logs.append(record)
                    for g in groups:
                        if g.get("crop_recovery", {}).get("status") == "pending":
                            g["crop_recovery"]["status"] = "assessed_or_unresolved"
                    passes += 1
                    timings["visual_ms"] += round((time.monotonic() - t) * 1000)
                    result = choose()
                else:
                    if calls >= max_calls or search_used >= search_seconds:
                        stopped[cid] = "search_allowance_exhausted"
                        continue
                    # Carry the solver's selected purchases into shortlist protection.
                    for row in result["groups"]:
                        target = mapping[row["id"]]
                        if (row["owned"] or row["locked"]) and row.get(
                            "unresolved_user_selection"
                        ):
                            target["unresolved_user_selection"] = deepcopy(
                                row["unresolved_user_selection"]
                            )
                            continue
                        for key in ("selected_id", "selected_purchases"):
                            if key in row:
                                target[key] = deepcopy(row[key])
                    g = mapping[cid]
                    # Use only observed reference details, never repeat product prose or
                    # model reasoning as a query instruction. Existing recovery adds hard anchors.
                    details = g.get("reference_features", {})
                    detail_words = [
                        details.get(k)
                        for k in ("color", "shape", "strap_style", "pattern")
                    ]
                    if a["reason"] == "unrequested_visible_marking":
                        detail_words.insert(0, "plain")
                    hint = " ".join(
                        str(x)
                        for x in detail_words + [g.get("subtype"), g["category"]]
                        if x
                    )[:250]
                    t = time.monotonic()
                    try:
                        groups, records = await asyncio.wait_for(
                            search.refine(
                                groups,
                                budget,
                                occasion,
                                intent=intent,
                                policy=policy,
                                target_ids=[cid],
                                max_calls=max_calls - calls,
                                time_limit=max(0.01, search_seconds - search_used),
                                max_rounds=1,
                                controller_state=state,
                                query_hints={cid: hint},
                                client=client,
                            ),
                            timeout=max(0.01, search_seconds - search_used),
                        )
                        await current()
                        logs += records
                        calls += sum(
                            bool(r.get("query"))
                            and r.get("status") in ("searched", "search_failed")
                            and not r.get("query_cache_hit", False)
                            for r in records
                        )
                        errors = [
                            r for r in records if r.get("status") == "search_failed"
                        ]
                        if errors:
                            stopped[cid] = "provider_unavailable"
                        elif not any(r.get("query") for r in records):
                            stopped[cid] = "equivalent_queries_exhausted"
                    except (McpError, TimeoutError, httpx.HTTPError) as e:
                        if getattr(e, "code", None) == "SUPERSEDED":
                            raise
                        stopped[cid] = (
                            "provider_timeout"
                            if isinstance(e, TimeoutError)
                            else "provider_unavailable"
                        )
                        logs.append(
                            dict(
                                stage="recovery",
                                component_id=cid,
                                status="search_failed",
                                error_type=type(e).__name__,
                                error_code=getattr(e, "code", None),
                            )
                        )
                    calls = max(calls, state.get("provider_calls", 0))
                    elapsed = time.monotonic() - t
                    search_used += elapsed
                    timings["recovery_ms"] += round(elapsed * 1000)
                    result = choose()
                    # Only new usable candidates can justify more image work. The same
                    # session deduplicates downloads/comparisons and shares its 85s allowance.
                    novel = signature(groups, result)[0] != before[0]
                    if (
                        novel
                        and passes < visual_passes
                        and session.used_seconds < session.deadline
                    ):
                        t = time.monotonic()
                        novel_ids = {
                            p["id"]
                            for group in groups
                            if group["id"] == cid
                            for p in group["candidates"]
                            if (cid, p["id"]) not in before[0]
                        }
                        groups, record = await session.rank(
                            groups,
                            intent,
                            policy,
                            target_ids=[cid],
                            candidate_ids={cid: novel_ids},
                        )
                        await current()
                        logs.append(record)
                        passes += 1
                        attempted.add(cid)
                        timings["visual_ms"] += round((time.monotonic() - t) * 1000)
                        result = choose()
                after = signature(groups, result)
                stale_rounds[cid] = (
                    stale_rounds.get(cid, 0) + 1 if before == after else 0
                )
                if stale_rounds[cid] >= 2 and cid not in stopped:
                    stopped[cid] = "no_novel_candidates_evidence_or_basket_change"
            assessments = evaluate(
                groups,
                result,
                intent,
                policy,
                attempted=attempted,
                stopped=stopped,
                budget_cents=budget,
            )
            unresolved = any(a["unresolved"] for a in assessments)
            stop = (
                "unresolved_components_retained"
                if unresolved
                else "suitable_retained_result"
            )
            from .precision import contract, policy_mode, review_scope

            strict = (
                select(groups, budget, intent, policy, precision_policy="enforce")
                if policy_mode() == "shadow"
                else None
            )
            review_candidate = strict if strict is not None else result
            whole_started = time.monotonic()
            await publish(
                "whole_outfit_review",
                assessments,
                action="RERANK",
                reason="checking_selected_combination",
            )
            whole_review = None
            if policy_mode() != "off" and hasattr(session, "review_outfit"):
                try:
                    whole_review = await asyncio.wait_for(
                        session.review_outfit(
                            review_candidate,
                            matching_mode=matching_mode,
                            occasion=requested_context,
                        ),
                        timeout=max(0.01, session.deadline - session.used_seconds),
                    )
                except TimeoutError:
                    whole_review = dict(
                        status="UNKNOWN", reason="whole_review_allowance_exhausted"
                    )
            progress = await publish(
                "complete", assessments, action="STOP", reason=stop, final=True
            )
            await current()
            timings["whole_outfit_review_ms"] = round(
                (time.monotonic() - whole_started) * 1000
            )
            gate_started = time.monotonic()
            result["precision_review_scope"] = review_scope(
                result["groups"], matching_mode, requested_context
            )
            result["precision_quality"] = contract(
                result,
                budget,
                matching_mode=matching_mode,
                occasion=requested_context,
                review=whole_review
                if review_scope(
                    review_candidate["groups"], matching_mode, requested_context
                )
                == review_scope(result["groups"], matching_mode, requested_context)
                else None,
                search_records=job.get("filters", []) + logs,
            )
            if strict is not None:
                result["precision_shadow_review_scope"] = review_scope(
                    strict["groups"], matching_mode, requested_context
                )
                result["precision_shadow"] = contract(
                    strict,
                    budget,
                    matching_mode=matching_mode,
                    occasion=requested_context,
                    review=whole_review,
                    policy="shadow",
                    search_records=job.get("filters", []) + logs,
                )
            timings["precision_gate_ms"] = round(
                (time.monotonic() - gate_started) * 1000
            )
            result["quality_scope"] = scope(result["groups"], budget, policy)
            result["quality_assessments"] = assessments
            result["quality_progress"] = progress
            result["quality_controller"] = dict(
                version=VERSION,
                events=events[-128:],
                timings=timings,
                elapsed_ms=round((time.monotonic() - started) * 1000),
                provider_calls=calls,
                visual_passes=passes,
                model_calls=session.telemetry["model_calls"],
                planner_invocations=state.get("planner_invocations", 0),
                image_downloads=session.telemetry["image_downloads"],
                comparison_cache_hits=session.telemetry["cache_hits"],
                observed_cost_usd=None,
                cost_status="not_attributable_from_provider_responses",
            )
            if unresolved:
                warnings.append(
                    "Some reference components need review; filled slots do not establish visual fidelity."
                )
            return groups, result, logs, warnings
        finally:
            await client.aclose()
