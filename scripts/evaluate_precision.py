"""Opt-in bounded real-image diagnostic. No production writes or training export.
Private source pools/photos are supplied explicitly and never copied to the report.
"""

import argparse, asyncio, copy, json, sys, time, subprocess
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from src.visual import VisualSession, VERSION
from src.inventory import reconcile_inner_layers
from src.selection import select
from src.precision import component, contract, region_recheck
from scripts.benchmark import spend

NEGATIVES = {
    "1505_B0FQCKB4KP",
    "1505_B072RC7TYS",
    "1555_sz260908123114104036505",
    "1555_sc261027141496251896388",
    "1505_B0DMZ3BKK9",
    "1555_sz260317095578127210969",
    "1555_sg260825182768364744942",
}


def summary(result):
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
        missing=result.get("missing_components", []),
    )


def visual_record(v):
    return {
        k: v[k]
        for k in (
            "status",
            "grade",
            "effective_grade",
            "differences",
            "matching_details",
            "uncertain_details",
            "axes",
            "surface",
            "precision",
            "provenance",
            "model",
            "version",
            "variant_scope",
        )
        if k in v
    }


async def main(args):
    private = Path(args.private_dir)
    sources = [
        ("cream", "cream-regression-private.json", private / "cream-reference.jpg"),
        ("gray", "gray-regression-private.json", private / "gray-reference.jpg"),
        ("red-bag", "hosted-reference-feedback.json", Path(args.original_image)),
    ]
    if args.licensed_only:
        sources = [
            (
                "licensed-layered",
                "hosted-licensed-everyday.json",
                private / "licensed-everyday.jpg",
            ),
            (
                "licensed-cosplay",
                "hosted-licensed-cosplay.json",
                private / "licensed-cosplay.jpg",
            ),
        ]
    report = dict(
        design="Authorized diagnostic pools, clean references, same new judgments for strict/soft comparison, no production writes",
        predeclared_gate=dict(
            critical_contradictions=0,
            confirmed_budget_violations=0,
            nonzero_reviewed_acceptable_coverage_required=True,
        ),
        human_review_limit="User identified regression negatives; no independently accepted positive outfit labels. These are tuning diagnostics, not held-out accuracy.",
        deployed_revision="app-main-fede917",
        code_commit=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        cases=[],
        shared_spend_before=spend(),
    )
    for cid, name, path in sources:
        data = json.loads((private / name).read_text())
        groups = reconcile_inner_layers(data["groups"])
        if cid == "red-bag":
            groups = [g for g in groups if g["category"] in {"t-shirt", "pants", "bag"}]
        baseline_selected = {g["id"]: g.get("selected_id") for g in groups}
        priority = {
            g["id"]: {p["id"] for p in g["candidates"] if p["id"] in NEGATIVES}
            for g in groups
        }
        with Image.open(path) as image:
            image.load()
            dimensions = list(image.size)
        start = time.perf_counter()
        async with VisualSession(
            path.read_bytes(), max_components=8, max_candidates=3
        ) as session:
            cold_start = time.perf_counter()
            groups, cold = await session.rank(
                groups, target_ids=[g["id"] for g in groups], candidate_ids=priority
            )
            cold_ms = round((time.perf_counter() - cold_start) * 1000)
            recoveries = []
            for g in groups:
                recovery = region_recheck(g)
                if recovery and session.used_seconds < session.deadline:
                    recoveries.append(dict(component_id=g["id"], **recovery))
                    g["crop_recovery"] = recovery
                    g["crop"] = recovery["expanded_crop"]
                    g.pop("visual_reference_key", None)
                    groups, _ = await session.rank(
                        groups, target_ids=[g["id"]], candidate_ids=priority
                    )
            warm_start = time.perf_counter()
            previous = copy.deepcopy(session.telemetry)
            groups, warm = await session.rank(
                groups, target_ids=[g["id"] for g in groups], candidate_ids=priority
            )
            warm_ms = round((time.perf_counter() - warm_start) * 1000)
            strict = select(
                groups,
                data["budget_cents"],
                data.get("character_intent"),
                data.get("search_policy"),
                precision_policy="enforce",
            )
            # Explicit offline counterfactual only. This is never a user-visible fallback:
            # compare the same image judgments with mandatory visual gates omitted.
            with patch(
                "src.fidelity.check",
                return_value=dict(status="not_required", reason=None),
            ):
                soft = select(
                    groups,
                    data["budget_cents"],
                    data.get("character_intent"),
                    data.get("search_policy"),
                    precision_policy="off",
                )
            try:
                review = await asyncio.wait_for(
                    session.review_outfit(strict),
                    timeout=max(0.01, session.deadline - session.used_seconds),
                )
            except TimeoutError:
                review = dict(
                    status="UNKNOWN", reason="whole_review_allowance_exhausted"
                )
            quality = contract(
                strict,
                data["budget_cents"],
                review=review,
                policy="enforce",
                search_records=data.get("filters", []),
            )
            checks = []
            for g in groups:
                for p in g["candidates"]:
                    v = p.get("visual", {}).get(g["id"], {})
                    if v.get("version") == VERSION or p["id"] == baseline_selected.get(
                        g["id"]
                    ):
                        checks.append(
                            dict(
                                component_id=g["id"],
                                category=g["category"],
                                candidate_id=p["id"],
                                name=p["name"],
                                price_cents=p["price_cents"],
                                was_baseline_selection=p["id"]
                                == baseline_selected.get(g["id"]),
                                label="unacceptable"
                                if p["id"] in NEGATIVES
                                else "uncertain",
                                label_provenance="user-identified negative"
                                if p["id"] in NEGATIVES
                                else "no independent positive label",
                                decision=component(p, g),
                                visual=visual_record(v),
                            )
                        )
            selected_ids = {
                p["product_id"]
                for g in strict["groups"]
                for p in g.get("selected_purchases", [])
            }
            case = dict(
                id=cid,
                reference_preflight=dict(
                    status="decoded",
                    dimensions=dimensions,
                    rights="authorized original/app reference, not redistributed",
                ),
                historical_saved_total_cents=data["total_cents"],
                historical_component_count=len(data["groups"]),
                input_component_count=len(groups),
                elapsed_ms=round((time.perf_counter() - start) * 1000),
                confirmed_budget_cents=data["budget_cents"],
                result=summary(strict),
                soft_same_judgments=summary(soft),
                soft_comparison_limit="same current judgments, visual gates disabled offline; not a replay of the historical production pipeline",
                quality=quality,
                candidate_checks=checks,
                cold_ms=cold_ms,
                warm_same_session_ms=warm_ms,
                warm_model_call_delta=warm["model_calls"] - previous["model_calls"],
                warm_download_delta=warm["image_downloads"]
                - previous["image_downloads"],
                telemetry=copy.deepcopy(session.telemetry),
                region_recoveries=recoveries,
                whole_review=review,
                reviewed_negative_accepted_ids=sorted(selected_ids & NEGATIVES),
                budget_violation=bool(
                    strict["feasible"] and strict["total_cents"] > data["budget_cents"]
                ),
            )
            report["cases"].append(case)
        print(
            json.dumps(
                dict(
                    case=cid,
                    elapsed_ms=case["elapsed_ms"],
                    accepted=quality["accepted_component_ids"],
                    abstained=quality["abstained_component_ids"],
                )
            ),
            flush=True,
        )
        Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    report["shared_spend_after"] = spend()
    report["metrics"] = dict(
        reviewed_negative_accepted_count=sum(
            len(c["reviewed_negative_accepted_ids"]) for c in report["cases"]
        ),
        confirmed_budget_violations=sum(c["budget_violation"] for c in report["cases"]),
        recommended_outfits=sum(
            c["quality"]["whole_outfit"]["recommended"] for c in report["cases"]
        ),
        outfit_coverage=sum(
            c["quality"]["whole_outfit"]["recommended"] for c in report["cases"]
        )
        / len(report["cases"]),
        accepted_components=sum(
            len(c["quality"]["accepted_component_ids"]) for c in report["cases"]
        ),
        known_components=sum(c["input_component_count"] for c in report["cases"]),
        precision_among_human_reviewed_accepted=None,
        required_detection_precision_recall=None,
        whole_outfit_human_usability=None,
        representative_p95=None,
        cost_per_human_approved_outfit=None,
    )
    report["release_status"] = (
        "blocked_pending_independent_positive_review_and_nonzero_reviewed_usable_coverage"
    )
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--private-dir", required=True)
    p.add_argument("--original-image", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--licensed-only", action="store_true")
    asyncio.run(main(p.parse_args()))
