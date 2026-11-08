"""Private saved-pool replay and opt-in real controller run. Never exports raw pools.

The five diagnostic conditions use three images, NOT five independent reviewed
references. Two are deliberate original-photo jewelry/budget variants. Human labels
exist only for the user's three required pieces and shirt preference.
"""

import argparse
import asyncio
import copy
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch, AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.controller import run
from src import search
from src.selection import select
from src.mcp_client import McpError
from scripts.benchmark import spend
from PIL import Image


class RecordedSession:
    """Replay only actual prior judgments. Never manufactures visual observations."""

    used_seconds = 0
    deadline = 85
    max_components = 3

    def __init__(self, *args, **kwargs):
        self.telemetry = dict(model_calls=0, image_downloads=0, cache_hits=0)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def rank(self, groups, *args, **kwargs):
        return groups, dict(
            stage="visual_comparison", status="recorded_evidence_only", model_calls=0
        )


def evidence_summary(assessments):
    if assessments is None:
        return None
    rows = copy.deepcopy(assessments)
    for row in rows:
        row["rejections"] = [
            {k: r[k] for k in ("product_id", "reasons", "action") if k in r}
            for r in row.get("rejections", [])
        ]
        constraints = row.get("constraints", {})
        constraints["purchase_unknown_fields"] = sorted(
            {
                x.rsplit(":", 1)[-1]
                for x in constraints.get("purchase_unknown_fields", [])
            }
        )
    return rows


def compact(result):
    return dict(
        total_cents=result.get("total_cents"),
        feasible=result.get("feasible"),
        selected=[
            dict(
                component_id=g["id"],
                category=g["category"],
                product_id=g.get("selected_id"),
                name=next(
                    (
                        p["name"]
                        for p in g["candidates"]
                        if p["id"] == g.get("selected_id")
                    ),
                    None,
                ),
            )
            for g in result["groups"]
            if g["included"]
        ],
        missing_components=result.get("missing_components", []),
        rejections=[
            dict(
                component_id=x["component_id"],
                product_id=x["product_id"],
                reasons=x["reasons"],
            )
            for x in result.get("rejected_candidates", [])
        ],
        assessments=evidence_summary(result.get("quality_assessments")),
        controller=result.get("quality_controller"),
    )


def preflight(path):
    raw = path.read_bytes()
    with Image.open(path) as im:
        im.load()
        dimensions = list(im.size)
    return dict(
        status="decoded_authorized_local_asset",
        sha256=hashlib.sha256(raw).hexdigest(),
        dimensions=dimensions,
    )


async def main(args):
    private = Path(args.private_dir)
    original = json.loads((private / "hosted-reference-feedback.json").read_text())
    everyday = json.loads((private / "hosted-licensed-everyday.json").read_text())
    cosplay = json.loads((private / "hosted-licensed-cosplay.json").read_text())
    for g in original["groups"]:
        g["included"] = g["category"] in {"t-shirt", "pants", "bag"}
        g["required"] = g["included"]
        if g["included"]:
            g["reference_requirement_source"] = "user_confirmed_for_original_photo"
    cases = [
        ("original", original, Path(args.original_image)),
        ("layered", everyday, private / "licensed-everyday.jpg"),
        ("ambiguous-jewelry", original, Path(args.original_image)),
        ("cosplay", cosplay, private / "licensed-cosplay.jpg"),
        (
            "tight-budget",
            dict(copy.deepcopy(original), budget_cents=5000),
            Path(args.original_image),
        ),
    ]
    baseline_source = subprocess.check_output(
        ["git", "show", args.baseline + ":src/jobs.py"], text=True
    )
    namespace = dict(
        __package__="src",
        search=search,
        select=select,
        asyncio=asyncio,
        McpError=McpError,
    )
    exec(
        baseline_source[baseline_source.index("async def quality_result(job):") :],
        namespace,
    )
    baseline = namespace["quality_result"]
    report = dict(
        design="same actual private pools, actual recorded evidence; no new retrieval/vision in replay",
        baseline_commit=args.baseline,
        distinct_images=3,
        diagnostic_conditions=5,
        human_review="Original shirt/jeans/bag confirmed by user; wrists uncertain; earrings/sunglasses unconfirmed. Other images assistant-reviewed only.",
        independent_human_accuracy=None,
        representative_p95=None,
        cost_per_successful_outfit=None,
        cases=[],
    )
    for cid, source, path in cases:
        j = dict(
            groups=copy.deepcopy(source["groups"]),
            request=dict(
                image_url=None,
                budget_cents=source["budget_cents"],
                character_intent=source.get("character_intent", {}),
                search_policy=source.get("search_policy", {}),
            ),
        )
        row = dict(
            id=cid,
            preflight=preflight(path),
            confirmed_budget_cents=source["budget_cents"],
            reviewer_improvement=None,
            actual_provider_calls=0,
            actual_model_calls=0,
            observed_spend_usd=0,
            limitation="Recorded judgments replay; no fresh visual accuracy or independently reviewed success. Original jewelry and tight-budget conditions reuse the original photo.",
        )
        for mode in ("baseline", "controller"):
            retrieval = AsyncMock(
                side_effect=McpError("Replay has no live retrieval", code="REPLAY_ONLY")
            )
            start = time.perf_counter()
            with (
                patch("src.search.refine", new=retrieval),
                patch("src.visual.VisualSession", RecordedSession),
            ):
                output = (
                    await baseline(copy.deepcopy(j))
                    if mode == "baseline"
                    else await run(copy.deepcopy(j), session_factory=RecordedSession)
                )
            row[mode] = dict(
                elapsed_ms=round((time.perf_counter() - start) * 1000, 3),
                retrieval_intents=retrieval.await_count,
                **compact(output[1]),
            )
        if cid == "ambiguous-jewelry":
            row["review_inventory"] = dict(
                wrists="visible both wrists; number/type unknown",
                earrings="unconfirmed",
                sunglasses="unconfirmed",
                required_accessory_count=None,
            )
        report["cases"].append(row)
    if args.live:
        # Same authorized original image and initial pool, without carried image judgments.
        source = json.loads((private / "fidelity-regression-pool.json").read_text())
        gs = [
            g for g in source["groups"] if g["category"] in {"t-shirt", "pants", "bag"}
        ]
        j = dict(
            groups=gs,
            request=dict(
                image_url=Path(args.original_image).read_bytes(), budget_cents=15000
            ),
        )
        before = spend()
        start = time.perf_counter()
        baseline_output = await baseline(copy.deepcopy(j))
        report["live_original_baseline"] = dict(
            elapsed_ms=round((time.perf_counter() - start) * 1000),
            **compact(baseline_output[1]),
            warnings=baseline_output[3],
            actual_search_queries=[
                dict(
                    component_id=l.get("component_id"),
                    query=l["query"],
                    status=l.get("status"),
                    cache_hit=l.get("query_cache_hit"),
                )
                for l in baseline_output[2]
                if l.get("query")
            ],
            stage_measurements=[
                {
                    k: l.get(k)
                    for k in (
                        "stage",
                        "elapsed_ms",
                        "model_calls",
                        "image_downloads",
                        "cache_hits",
                        "status",
                    )
                }
                for l in baseline_output[2]
                if l.get("stage") == "visual_comparison"
            ],
            limitation="Baseline 14f0cbc orchestration with common current adapters; fresh model draws, not controlled identical image judgments.",
        )
        start = time.perf_counter()
        output = await run(copy.deepcopy(j))
        report["live_original_controller"] = dict(
            elapsed_ms=round((time.perf_counter() - start) * 1000),
            **compact(output[1]),
            warnings=output[3],
            actual_search_queries=[
                dict(
                    component_id=l.get("component_id"),
                    query=l["query"],
                    status=l.get("status"),
                    cache_hit=l.get("query_cache_hit"),
                )
                for l in output[2]
                if l.get("query")
            ],
            stage_measurements=[
                {
                    k: l.get(k)
                    for k in (
                        "stage",
                        "elapsed_ms",
                        "model_calls",
                        "image_downloads",
                        "cache_hits",
                        "status",
                    )
                }
                for l in output[2]
                if l.get("stage") == "visual_comparison"
            ],
            code_commit=subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            shared_spend_before=before,
            shared_spend_after=spend(),
            limitation="One fresh local backend run, not hosted; shared spend includes other team activity. No representative latency or independent approval.",
        )
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                output=args.output,
                cases=len(report["cases"]),
                distinct_images=3,
                live=args.live,
            )
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--private-dir", required=True)
    p.add_argument("--original-image", required=True)
    p.add_argument("--baseline", default="14f0cbc")
    p.add_argument("--output", required=True)
    p.add_argument("--live", action="store_true")
    asyncio.run(main(p.parse_args()))
