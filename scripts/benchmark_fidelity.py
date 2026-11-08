"""Opt-in paired diagnostic. Private input images/pools stay outside version control.
Model judgments, user pairwise labels, and independent human grades remain separate.
"""

import argparse, asyncio, copy, importlib.util, json, math, statistics, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import config
from src.visual import VisualSession, visual_value, visual_details
from src.basket import solve
from scripts.benchmark import spend


def percentile(values, q):
    if not values:
        return None
    v = sorted(values)
    return v[max(0, math.ceil(q * len(v)) - 1)]


def graded_ndcg(ranking, labels):
    if not labels:
        return None

    ranking = [item for item in ranking if item in labels]

    def dcg(values):
        return sum((2**value - 1) / math.log2(i + 2) for i, value in enumerate(values))

    ideal = dcg(sorted(labels.values(), reverse=True))
    return dcg([labels.get(i, 0) for i in ranking]) / ideal if ideal else None


def selected(result, category):
    g = next(g for g in result["groups"] if g["category"] == category)
    return next((p for p in g["candidates"] if p["id"] == g["selected_id"]), None)


async def run(args):
    source = json.loads(Path(args.pool).read_text())
    raw = Path(args.reference).read_bytes()
    spec = importlib.util.spec_from_file_location(
        "fidelity_baseline",
        Path(args.baseline) / "src/__init__.py",
        submodule_search_locations=[str(Path(args.baseline) / "src")],
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    from importlib import import_module

    baseline = import_module("fidelity_baseline.basket").solve(
        copy.deepcopy(source["groups"]),
        source["budget_cents"],
        source.get("character_intent"),
        source.get("search_policy"),
    )
    report = {
        "design": "same actual saved candidate pools; only shirt/bag compared with actual reference crops; no new retrieval",
        "reference_source": "authorized user photo, not redistributed",
        "baseline_commit": "9ed04db",
        "user_pair_label": {
            "preferred": "1555_sz25070929441927929",
            "over": "1555_sz260317095578127210969",
            "scope": "this reference only, user explicit request",
        },
        "cold_seconds": [],
        "warm_seconds": [],
        "runs": [],
        "spend_before": spend(),
        "true_identity_topk": None,
        "graded_human_ndcg": None,
        "human_inventory_precision_recall": None,
        "independent_second_review": None,
    }
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    for index in range(args.repeats):
        groups = [
            g
            for g in copy.deepcopy(source["groups"])
            if g["category"] in ["t-shirt", "bag"]
        ]
        async with VisualSession(raw, max_components=2, deadline=110) as session:
            t = time.monotonic()
            ranked, diag = await session.rank(
                groups, source.get("character_intent"), source.get("search_policy")
            )
            cold = time.monotonic() - t
            report["cold_seconds"].append(cold)
            for _ in range(5):
                t = time.monotonic()
                cached, wd = await session.rank(
                    ranked, source.get("character_intent"), source.get("search_policy")
                )
                report["warm_seconds"].append(time.monotonic() - t)
                if (
                    solve(cached, source["budget_cents"])["purchases"]
                    != solve(ranked, source["budget_cents"])["purchases"]
                ):
                    raise RuntimeError("Warm/cold decision mismatch")
        allgroups = [
            next((x for x in ranked if x["id"] == g["id"]), g)
            for g in copy.deepcopy(source["groups"])
        ]
        result = solve(
            allgroups,
            source["budget_cents"],
            source.get("character_intent"),
            source.get("search_policy"),
        )
        (out / f"run-{index}-private-pool.json").write_text(
            json.dumps(allgroups, indent=2)
        )
        ranking = []
        for g in ranked:
            ranking.append(
                {
                    "component": g["category"],
                    "candidates": [
                        dict(
                            id=p["id"],
                            grade=visual_value(p, g),
                            observed_detail_order=visual_details(p, g),
                            status=p.get("visual", {}).get(g["id"], {}).get("status"),
                            differences=p.get("visual", {})
                            .get(g["id"], {})
                            .get("differences"),
                        )
                        for p in g["candidates"]
                    ],
                }
            )
        row = {
            "total_cents": result["total_cents"],
            "feasible": result["feasible"],
            "budget_cents": source["budget_cents"],
            "match_status": result["match_status"],
            "shirt": selected(result, "t-shirt"),
            "bag": selected(result, "bag"),
            "ranking": ranking,
            "timing": diag,
            "warm_extra_model_calls": wd["model_calls"] - diag["model_calls"],
            "false_exact_claim": result["match_status"] == "verified_identical",
            "budget_violation": result["feasible"]
            and result["total_cents"] > source["budget_cents"],
            "user_pair_agreement_selected_shirt": selected(result, "t-shirt")["id"]
            == report["user_pair_label"]["preferred"],
        }
        labeled_groups = copy.deepcopy(allgroups)
        for g in labeled_groups:
            if g["category"] == "t-shirt":
                g["reference_feedback"] = {
                    "reference_key": g.get("visual_reference_key"),
                    "pairs": [
                        [
                            report["user_pair_label"]["preferred"],
                            report["user_pair_label"]["over"],
                        ]
                    ],
                    "flags": {},
                }
        labeled = solve(
            labeled_groups,
            source["budget_cents"],
            source.get("character_intent"),
            source.get("search_policy"),
        )
        row["with_explicit_shirt_label"] = {
            "shirt": selected(labeled, "t-shirt")["id"],
            "total_cents": labeled["total_cents"],
            "budget_cents": source["budget_cents"],
            "condition": "user reference-specific pair applied; not automatic model accuracy",
        }
        report["runs"].append(row)
        print(
            index, row["total_cents"], row["shirt"]["id"], row["bag"]["id"], flush=True
        )
        (out / "report.json").write_text(json.dumps(report, indent=2))
    report["baseline"] = {k: selected(baseline, k) for k in ["t-shirt", "bag"]}
    report["baseline"]["total_cents"] = baseline["total_cents"]
    report["latency"] = {
        name: {
            "n": len(v),
            "p50": statistics.median(v),
            "p95_nearest_rank": percentile(v, 0.95),
        }
        for name, v in [
            ("cold", report["cold_seconds"]),
            ("warm_same_request", report["warm_seconds"]),
        ]
    }
    report["spend_after"] = spend()
    a = report["spend_before"]["shared_gateway_usd"]
    b = report["spend_after"]["shared_gateway_usd"]
    report["observed_shared_gateway_delta_usd"] = (
        None if a is None or b is None else b - a
    )
    report["cost_per_successful_human_reviewed_outfit"] = None
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(report["latency"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pool", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--baseline", required=True)
    p.add_argument("--output", default="benchmark-runs/fidelity")
    p.add_argument("--repeats", type=int, choices=[1, 2, 3], default=1)
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    if not args.live:
        p.error(
            "--live authorizes at most 12 bounded comparison calls for three repeats; no training"
        )
    asyncio.run(run(args))
