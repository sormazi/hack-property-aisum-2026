"""Small opt-in live retrieval run; shared candidates isolate baseline selection changes.
No uploads, accounts or production records are modified. No visual accuracy metric.
"""

import argparse, asyncio, copy, importlib.util, json, os, sys, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import config
from src.search import prepare_components, call
from src.providers import AisumProvider
from src.mcp_client import McpClient
from src.products import detections
from src.visual import packed
from src.selection import select
from src.eligibility import assess
from src.mcp_client import McpError


def spend():
    try:
        base = config.OPENAI_BASE_URL.rstrip("/").removesuffix("/v1")
        with httpx.Client(
            base_url=base,
            headers={"Authorization": "Bearer " + config.OPENAI_API_KEY},
            timeout=20,
        ) as c:
            team_id = c.get("/key/info").json()["info"]["team_id"]
            v = c.get("/team/info", params={"team_id": team_id}).json()["team_info"]
            return {"shared_gateway_usd": v.get("spend"), "infrastructure_usd": None}
    except Exception:
        return {"shared_gateway_usd": None, "infrastructure_usd": None}


def metrics(result, intent):
    included = [g for g in result["groups"] if g["included"]]
    chosen = [
        (g, next((p for p in g["candidates"] if p["id"] == g["selected_id"]), None))
        for g in included
    ]
    violations = []
    for g, p in chosen:
        if p and not p.get("bundle"):
            violations += assess(p, g, intent)["reasons"]
    return dict(
        detected_component_count=len(included),
        selected_component_count=sum(p is not None for g, p in chosen),
        detected_requirement_coverage=None
        if not included
        else sum(p is not None for g, p in chosen) / len(included),
        wrong_type_count=violations.count("wrong_component_type"),
        identity_conflict_count=sum(
            x in ["conflicting_character", "conflicting_version"] for x in violations
        ),
        budget_violation=bool(result["feasible"] and result["total_cents"] > 15000),
        unknown_cost_disclosed=result.get("purchase_verification", {}).get(
            "delivered_total_cents"
        )
        is None,
        stock_unknown_disclosed=any(
            "stock_availability" in s
            for s in result.get("purchase_verification", {}).get("unknown_fields", [])
        ),
        match_status=result.get("match_status"),
        feasible=result["feasible"],
        reference_component_recall=None,
        visual_accuracy=None,
    )


async def run(args):
    records = json.loads(Path(args.manifest).read_text())
    preflight = (
        json.loads(Path(args.preflight_report).read_text())
        if args.preflight_report
        else None
    )
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    baseline_path = Path(args.baseline) / "src"
    spec = importlib.util.spec_from_file_location(
        "benchmark_baseline",
        baseline_path / "__init__.py",
        submodule_search_locations=[str(baseline_path)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    from importlib import import_module

    baseline = import_module("benchmark_baseline.selection").select
    report = {
        "baseline_commit": "c1c16cd",
        "candidate_commit": os.environ.get("BENCHMARK_COMMIT", "working-tree"),
        "design": "One image retrieval per reference; same candidate snapshots, USD 150, no text refinement/model calls. Selection-only paired comparison.",
        "annotation_limit": "All human annotations pending. Detected coverage is not reference recall or visual accuracy.",
        "spend_before": spend(),
        "cases": [],
    }
    for ref in records:
        start = time.monotonic()
        row = {
            "id": ref["id"],
            "kind": ref["kind"],
            "source_url": ref["source_url"],
            "annotation_status": ref["annotation_status"],
        }
        try:
            asset = ref.get("evaluation_image_url") or ref["image_url"]
            if preflight:
                evidence = next(
                    (
                        r
                        for r in preflight["references"]
                        if r["id"] == ref["id"]
                        and r["image_url"] == asset
                        and r["status"] == "decoded"
                    ),
                    None,
                )
                if not evidence:
                    raise ValueError(
                        "No matching decoded preflight asset; skipped before provider spend"
                    )
            else:
                async with httpx.AsyncClient(
                    timeout=15, follow_redirects=False
                ) as client:
                    response = await client.get(asset)
                    response.raise_for_status()
                    packed(response.content)
            provider_client = McpClient()
            try:
                payload = await AisumProvider(provider_client, call).search_image(asset)
            finally:
                await provider_client.aclose()
            groups = detections(payload)
            row["retrieval_seconds"] = round(time.monotonic() - start, 4)
            groups = prepare_components(groups)
            (out / (ref["id"] + "-candidates.json")).write_text(
                json.dumps(groups, indent=2)
            )
            # Identity is deliberately unconfirmed until a human reviews it.
            for name, solver in [("baseline", baseline), ("candidate", select)]:
                t = time.monotonic()
                result = solver(copy.deepcopy(groups), 15000)
                row[name] = dict(
                    **metrics(result, {}),
                    selection_seconds=round(time.monotonic() - t, 6),
                )
                (out / (ref["id"] + "-" + name + ".json")).write_text(
                    json.dumps(result, indent=2)
                )
            row["status"] = "retrieved"
        except (
            McpError,
            ValueError,
            KeyError,
            TypeError,
            TimeoutError,
            httpx.HTTPError,
        ) as e:
            row.update(
                status="failed",
                failure_type=type(e).__name__,
                failure_code=getattr(e, "code", None),
                error=str(e)[:400],
                retrieval_seconds=round(time.monotonic() - start, 4),
            )
        report["cases"].append(row)
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(ref["id"], row["status"], flush=True)
    report["spend_after"] = spend()
    a = report["spend_before"]["shared_gateway_usd"]
    b = report["spend_after"]["shared_gateway_usd"]
    report["observed_shared_spend_delta_usd"] = (
        None if a is None or b is None else b - a
    )
    report["successful_retrievals"] = sum(
        x["status"] == "retrieved" for x in report["cases"]
    )
    report["human_reviewed_references"] = 0
    (out / "report.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--baseline", required=True)
    p.add_argument("--manifest", default=str(ROOT / "benchmarks/references.json"))
    p.add_argument("--preflight-report")
    p.add_argument("--output", default="benchmark-runs/initial")
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    if not args.live:
        p.error(
            "Pass --live to authorize up to 20 existing AISUM image calls (shared credits)."
        )
    asyncio.run(run(args))
