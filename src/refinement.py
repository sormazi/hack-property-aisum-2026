"""One schema-validated query-planning pass. Code owns all eligibility and budgets."""

import asyncio
import json
import re
from pathlib import Path
from typing import Literal
from pydantic import Field
from .components import StrictModel
from .llm_client import chat
from .eligibility import type_matches


class PlannedQuery(StrictModel):
    component_id: str = Field(max_length=40)
    kind: Literal["identity", "attributes"]
    query: str = Field(min_length=1, max_length=300)


class PlannerPlan(StrictModel):
    queries: list[PlannedQuery] = Field(max_length=32)
    bundle_query: str | None = Field(default=None, max_length=500)


PROMPT = (
    Path(__file__).resolve().parent.parent / "prompts/outfit_planner.txt"
).read_text()


def literal_query(g, occasion="", intent=None):
    intent = intent or {}
    identity = (
        [intent.get("character"), intent.get("version")]
        if intent.get("confirmed")
        else []
    )
    attrs = [v for v in g.get("attributes", {}).values() if v]
    label = g.get("label") or g["category"]
    category = None if g["category"].casefold() in label.casefold() else g["category"]
    return " ".join(
        dict.fromkeys(
            str(v).strip()
            for v in identity + [label, category, g.get("subtype")] + attrs + [occasion]
            if v
        )
    )[:300]


def _validate_queries(plan, groups, intent, occasion):
    allowed = {g["id"]: g for g in groups}
    counts = {}
    for item in plan.queries:
        if item.component_id not in allowed:
            raise ValueError("Unrequested component")
        counts[item.component_id] = counts.get(item.component_id, 0) + 1
        if counts[item.component_id] > 2:
            raise ValueError("Too many queries per component")
        g = allowed[item.component_id]
        if not item.query.strip():
            raise ValueError("Empty query")
        q = item.query.casefold()
        if g["category"] != "unknown" and not type_matches(
            {"name": item.query}, g["category"]
        ):
            raise ValueError("Planner changed component type")
        anchors = (
            [intent.get("character"), intent.get("version")]
            if intent.get("confirmed")
            else []
        )
        anchors += [g.get("attributes", {}).get(k) for k in g.get("must_match", [])] + [
            g.get("subtype")
        ]
        if any(v and str(v).casefold() not in q for v in anchors):
            raise ValueError("Planner dropped a confirmed anchor")
        if re.search(r"https?://|\$|\b(amazon|temu|aliexpress|taobao|ebay)\b", q):
            raise ValueError("Unsupported provider or private data in query")
        supplied = literal_query(g, occasion, intent).casefold()
        if any(
            re.search(r"\b" + w + r"\b", q)
            and not re.search(r"\b" + w + r"\b", supplied)
            for w in ["women", "men", "female", "male", "kids"]
        ):
            raise ValueError("Unrequested wearer filter")
    if plan.bundle_query is not None and not plan.bundle_query.strip():
        raise ValueError("Empty bundle query")
    if plan.bundle_query:
        q = plan.bundle_query.casefold()
        if re.search(r"https?://|\$|\b(amazon|temu|aliexpress|taobao|ebay)\b", q):
            raise ValueError("Unsupported bundle search")
        if not intent.get("confirmed") and not any(
            g["category"]
            in ["wig", "armor", "shoulder armor", "prop", "costume bundle", "helmet"]
            for g in groups
        ):
            raise ValueError("Unrequested costume bundle")
        if intent.get("confirmed") and any(
            intent.get(k) and intent[k].casefold() not in q
            for k in ["character", "version"]
        ):
            raise ValueError("Bundle query dropped confirmed identity")
    if set(counts) != set(allowed):
        raise ValueError("Planner omitted a requested component")
    return plan


async def plan_queries(groups, occasion="", intent=None, backend=None):
    intent = intent or {}
    fallback = PlannerPlan(
        queries=[
            PlannedQuery(
                component_id=g["id"],
                kind="identity" if intent.get("confirmed") else "attributes",
                query=literal_query(g, occasion, intent),
            )
            for g in groups
        ]
    )
    if not groups:
        return fallback, "not_needed"
    if intent.get("confirmed") or any(
        g["category"]
        in ["wig", "armor", "shoulder armor", "prop", "costume bundle", "helmet"]
        for g in groups
    ):
        fallback.bundle_query = " ".join(
            v
            for v in [
                intent.get("character") if intent.get("confirmed") else None,
                intent.get("version") if intent.get("confirmed") else None,
                "cosplay costume set",
            ]
            if v
        )
    try:
        response = await asyncio.wait_for(
            chat(
                [
                    {"role": "system", "content": PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(
                            dict(
                                components=[
                                    {
                                        k: g.get(k)
                                        for k in [
                                            "id",
                                            "category",
                                            "label",
                                            "subtype",
                                            "quantity",
                                            "unit",
                                            "attributes",
                                            "must_match",
                                            "reference_features",
                                            "required",
                                        ]
                                    }
                                    for g in groups
                                ],
                                confirmed_identity=intent,
                                occasion=occasion,
                                backend=backend or {},
                                output_schema=PlannerPlan.model_json_schema(),
                            )
                        ),
                    },
                ],
                max_tokens=4000,
                timeout=20,
            ),
            timeout=22,
        )
        plan = PlannerPlan.model_validate_json(response["message"].get("content", ""))
        return _validate_queries(plan, groups, intent, occasion), "complete"
    except Exception:
        return fallback, "unavailable_literal_queries_used"


async def queries(groups, occasion):
    plan, status = await plan_queries(groups, occasion)
    return {
        g["id"]: next(q.query for q in plan.queries if q.component_id == g["id"])
        for g in groups
    }, status
