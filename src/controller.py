"""Bounded adaptive orchestration over existing retrieval, vision and basket engines."""

import re
import time
import asyncio
import httpx
from copy import deepcopy
from . import search
from .components import enrich_groups
from .selection import select
from .quality import evaluate, priority, signature, scope
from .visual import VisualSession, defining
from .mcp_client import McpClient, McpError

VERSION = "quality-controller-v1"


def query_hint(g, reason):
    details = g.get("reference_features", {})
    detail_words = [
        details.get(k) for k in ("color", "shape", "strap_style", "pattern")
    ]
    # Reuse only attributable observations of the reference, never
    # the candidate's properties or free-form comparison reasoning.
    for candidate in g["candidates"]:
        evidence = candidate.get("visual", {}).get(g["id"], {})
        precision = evidence.get("precision", {})
        reference = precision.get("reference", {})
        if (
            evidence.get("status") == "assessed"
            and precision.get("same_visible_region") is True
            and reference.get("visibility") == "adequate"
        ):
            detail_words = [
                details.get("color") or reference.get("color"),
                details.get("shape") or reference.get("silhouette"),
                details.get("pattern") or reference.get("pattern"),
                reference.get("closures"),
            ]
            break
    # Lead with what the piece IS: the reference garment type the comparison
    # observed (e.g. a structured trucker cap) or the inventory's own label (e.g.
    # a backpack seen only by its straps). Without it a backpack query became
    # "padded curved shoulder straps ... bag" and retrieved sling bags.
    observed_type = next(
        (
            (c.get("visual", {}).get(g["id"], {}).get("precision") or {})
            .get("reference", {})
            .get("garment_type")
            for c in g["candidates"]
            if (c.get("visual", {}).get(g["id"], {}).get("precision") or {})
            .get("reference", {})
            .get("garment_type")
        ),
        None,
    )
    # Short, noun-led queries retrieve far better from AISUM than long descriptive
    # strings: "grey trucker cap black brim" finds heather-grey truckers, while
    # the old 25-word hint found custom-text caps. Color words + garment noun.
    label = g.get("label") or ""
    color_text = str(details.get("color") or "")
    for candidate in g["candidates"]:
        ref_color = (
            (candidate.get("visual", {}).get(g["id"], {}).get("precision") or {})
            .get("reference", {})
            .get("color")
        )
        if ref_color and not color_text:
            color_text = str(ref_color)
    color_words = " ".join(re.findall(r"[a-z]+", color_text.lower())[:2])
    noun_source = observed_type or label or g["category"]
    noun_source = re.split(r"\bwith\b|\(|,|;", noun_source.lower())[0].replace("/", " ")
    noun_words = " ".join(re.findall(r"[a-z-]+", noun_source)[-3:])
    if "backpack" in (label + " " + str(observed_type)).lower():
        noun_words = "backpack"
    # Keep an observed plain/solid surface: it is what stops a plain bag or top
    # from retrieving graphic listings (known regression: plain red bag).
    surface = str(details.get("pattern") or "").lower().strip()
    plain = reason == "unrequested_visible_marking" or surface in {
        "plain",
        "solid",
        "none",
        "no pattern",
        "plain solid",
    }
    short = " ".join(
        w for w in [
            "plain" if plain else None,
            color_words if color_words and color_words not in noun_words else None,
            noun_words,
        ] if w
    ).strip()
    if short:
        return short[:120]
    if reason == "unrequested_visible_marking":
        detail_words.insert(0, "plain")
    return " ".join(
        str(x) for x in detail_words + [g.get("subtype"), g["category"]] if x
    )[:250]


async def run(
    job,
    *,
    emit=None,
    is_current=None,
    session_factory=VisualSession,
    max_calls=32,
    search_seconds=95,
    visual_passes=6,
    wall_seconds=100,
):
    request = job["request"]
    from .inventory import reconcile_inner_layers

    groups = reconcile_inner_layers(enrich_groups(deepcopy(job["groups"])))
    # New photo recreations require observed matches for every selected item.
    # Preserve old saved data and photo-free requests; locks/ownership remain fixed.
    if request.get("image_url"):
        for g in groups:
            # Demo fixture picks (src/demo.py) were reviewed by a person.
            if g.get("reference_provenance") != "demo_fixture":
                g["reference_match_required"] = True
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
    recovery_without_gain = {}
    state = {
        "planning_groups": [
            g for g in groups if g["included"] and not g["locked"] and not g["owned"]
        ]
    }
    if job.get("_v2_attempted_queries"):
        state["attempted_queries"] = {tuple(pair) for pair in job["_v2_attempted_queries"]}
    calls = len(job.get("_v2_attempted_queries", []))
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
                    "RERANK": "Comparing "
                    + next(
                        (g["category"] for g in groups if g["id"] == component),
                        "candidate",
                    )
                    + " details.",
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
        request.get("image_url"),
        is_current=is_current,
        max_components=4,
        # Model time is ~12-14s per compared candidate; two per component lets a
        # three-component pass run as ONE wave of parallel calls. Later passes and
        # recovery still reach further candidates.
        max_candidates=2,
        deadline=180,
        batch_size=4,
        call_seconds=65,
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
                        max(0, turns.get(a["component_id"], 0) - 1),
                        priority(mapping[a["component_id"]], a)[2:],
                    ),
                )
                cid, action = a["component_id"], a["action"]
                if (
                    action in {"RERANK", "RETRIEVE", "REFINE_QUERY"}
                    and time.monotonic() - started >= wall_seconds
                ):
                    # No new comparison/search wave after the wall allowance: finish
                    # with an honest partial. Unchecked candidates stay unverified.
                    for x in actionable:
                        if x["action"] in {"RERANK", "RETRIEVE", "REFINE_QUERY"}:
                            stopped.setdefault(
                                x["component_id"], "search_time_allowance_reached"
                            )
                    continue
                turns[cid] = turns.get(cid, 0) + 1
                await publish("quality_control", assessments, cid, action, a["reason"])
                before = signature(groups, result)
                blocked_defining = any(
                    row["required"]
                    and row["unresolved"]
                    and defining(mapping[row["component_id"]])
                    and row["action"] in {"STOP", "REQUEST_REVIEW"}
                    for row in assessments
                )
                if action == "OPTIMIZE_BASKET":
                    if cid in optimized:
                        stopped[cid] = (
                            "blocked_by_confirmed_budget_or_purchase_constraints"
                        )
                        continue
                    optimized.add(cid)
                    result = choose()
                elif action == "RERANK":
                    # Compare every piece that already has retained candidates in the
                    # same wave. Accessories used to wait for a lower-priority wave that
                    # the time allowance never reached (the streetwear cap was never
                    # compared). Budget priority still decides the basket, not whether
                    # a piece gets looked at.
                    cohort = [a] + sorted(
                        [
                            x
                            for x in actionable
                            if x["action"] == "RERANK" and x is not a
                        ],
                        key=lambda x: priority(mapping[x["component_id"]], x),
                    )
                    cohort = cohort[: getattr(session, "max_components", 3)]
                    target_ids = [x["component_id"] for x in cohort]
                    attempted.update(target_ids)
                    for target_id in target_ids:
                        if target_id != cid:
                            turns[target_id] = turns.get(target_id, 0) + 1
                    if (
                        passes >= visual_passes
                        or session.used_seconds >= session.deadline
                    ):
                        for target_id in target_ids:
                            stopped[target_id] = "visual_allowance_exhausted"
                        continue
                    total_allowance = session.deadline
                    retained_allowance = total_allowance - min(60, total_allowance / 3)
                    if session.used_seconds >= retained_allowance:
                        for target_id in target_ids:
                            stopped[target_id] = "retained_visual_allowance_exhausted"
                        continue
                    # Reserve image time for newly retrieved candidates. Initial
                    # retained pools cannot consume the entire comparison allowance.
                    t = time.monotonic()
                    session.deadline = retained_allowance
                    try:
                        groups, record = await session.rank(
                            groups, intent, policy, target_ids=target_ids
                        )
                    finally:
                        session.deadline = total_allowance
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
                    recovery = [a] + sorted(
                        [
                            x
                            for x in actionable
                            if x is not a
                            and x["action"] in {"RETRIEVE", "REFINE_QUERY"}
                        ],
                        key=lambda x: priority(mapping[x["component_id"]], x),
                    )
                    # One recovery round for every piece that needs it, not one
                    # round per priority tier that the time allowance never reaches.
                    recovery = recovery[:4]
                    recovery_ids = [x["component_id"] for x in recovery]
                    hints = {
                        x["component_id"]: query_hint(
                            mapping[x["component_id"]], x["reason"]
                        )
                        for x in recovery
                    }
                    for decision in recovery:
                        target_id = decision["component_id"]
                        if target_id != cid:
                            turns[target_id] = turns.get(target_id, 0) + 1
                        if decision["action"] == "REFINE_QUERY":
                            # Raw type-eligible rows are not usable image matches.
                            mapping[target_id]["visual_recovery_needed"] = True
                    from .basket import _offers

                    def supported():
                        _, offers, _, _ = _offers(groups, intent, policy)
                        return {
                            target_id: {
                                o["key"] for o in offers if target_id in o["coverage"]
                            }
                            for target_id in recovery_ids
                        }

                    before_supported = supported()
                    records = []
                    t = time.monotonic()
                    try:
                        groups, records = await asyncio.wait_for(
                            search.refine(
                                groups,
                                budget,
                                occasion,
                                intent=intent,
                                policy=policy,
                                target_ids=recovery_ids,
                                max_calls=max_calls - calls,
                                time_limit=max(0.01, search_seconds - search_used),
                                max_rounds=1,
                                controller_state=state,
                                query_hints=hints,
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
                        for target_id in recovery_ids:
                            target_records = [
                                r for r in records if r.get("component_id") == target_id
                            ]
                            if any(
                                r.get("status") == "search_failed"
                                for r in target_records
                            ):
                                stopped[target_id] = "provider_unavailable"
                            elif not any(r.get("query") for r in target_records):
                                stopped[target_id] = "equivalent_queries_exhausted"
                    except (McpError, TimeoutError, httpx.HTTPError) as e:
                        if getattr(e, "code", None) == "SUPERSEDED":
                            raise
                        for target_id in recovery_ids:
                            stopped[target_id] = (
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
                    # session deduplicates downloads/comparisons and shares its existing comparison allowance.
                    novel = signature(groups, result)[0] != before[0]
                    if (
                        novel
                        and passes < visual_passes
                        and session.used_seconds < session.deadline
                    ):
                        t = time.monotonic()
                        novel_ids = {
                            group["id"]: {
                                p["id"]
                                for p in group["candidates"]
                                if (group["id"], p["id"]) not in before[0]
                            }
                            for group in groups
                            if group["id"] in recovery_ids
                        }
                        novel_ids = {
                            key: value
                            for key, value in novel_ids.items()
                            if value
                        }
                        if novel_ids:
                            groups, record = await session.rank(
                                groups,
                                intent,
                                policy,
                                target_ids=list(novel_ids),
                                candidate_ids=novel_ids,
                            )
                            await current()
                            logs.append(record)
                            passes += 1
                            attempted.update(novel_ids)
                            timings["visual_ms"] += round((time.monotonic() - t) * 1000)
                            result = choose()
                    after_supported = supported()
                    for target_id in recovery_ids:
                        if not any(
                            r.get("component_id") == target_id
                            and r.get("query")
                            and r.get("status") == "searched"
                            for r in records
                        ):
                            continue
                        gained = bool(
                            after_supported[target_id] - before_supported[target_id]
                        )
                        recovery_without_gain[target_id] = (
                            0 if gained else recovery_without_gain.get(target_id, 0) + 1
                        )
                        if recovery_without_gain[target_id] >= 2:
                            stopped[target_id] = (
                                "no_verified_improvement_after_two_searches"
                            )
                            logs.append(
                                dict(
                                    stage="recovery",
                                    component_id=target_id,
                                    status="stopped",
                                    reason=stopped[target_id],
                                )
                            )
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
            # Retrieval presence is not proof of an assessed, affordable match.
            # Keep missing-state explanations tied to the stage that actually failed.
            from .basket import _offers
            from .visual import visual_value

            _, purchasable, _, _ = _offers(result["groups"], intent, policy)
            _, potential, _, _ = _offers(
                result["groups"], intent, policy, require_fidelity=False
            )
            for group in result["groups"]:
                cid = group["id"]
                if group.get("selected_id") or not group.get("candidates"):
                    continue
                if any(cid in offer["coverage"] for offer in purchasable):
                    group["retrieval_state"] = "blocked_by_budget"
                elif any(
                    cid in offer["coverage"]
                    and visual_value(offer["product"], group) is None
                    for offer in potential
                ):
                    group["retrieval_state"] = "comparison_unavailable"
                else:
                    group["retrieval_state"] = "candidates_rejected"
                if cid in stopped:
                    group["recovery_stop_reason"] = stopped[cid]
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
