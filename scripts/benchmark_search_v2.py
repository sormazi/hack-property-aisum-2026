"""Explicit paid test invocation; bypasses demo fixtures, reports actual omissions."""

import argparse, asyncio, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main(a):
    os.environ["SEARCH_V2_MODE"] = a.mode
    os.environ["SEARCH_V2_AUTHORIZED_TEST"] = "1"
    from src import search
    from src.jobs import quality_result
    from src.products import cents

    start = time.monotonic()
    if a.pool:
        captured = json.loads(Path(a.pool).read_text())
        groups = captured["groups"]
        filters = captured.get("filters", {})
    else:
        groups, filters = await search.image(a.reference_url)
        groups = search.prepare_components(groups, None)
        # Local evidence allows same-pool replays without repeating paid retrieval.
        Path(a.output + ".pool.json").write_text(
            json.dumps(dict(groups=groups, filters=filters))
        )
    retrieval_seconds = time.monotonic() - start
    first_useful = None

    async def emit(progress):
        # Current UI contract has no provisional products. Do not pretend stage
        # messages are a first usable verified result.
        print(
            json.dumps(
                {
                    k: progress.get(k)
                    for k in ["stage", "current_action", "stopping_reason"]
                }
            ),
            flush=True,
        )

    _, result, logs, warnings = await quality_result(
        dict(
            groups=groups,
            filters=[filters],
            request=dict(
                image_url=a.reference_url,
                budget_cents=cents(a.budget),
                schema_version=2,
            ),
        ),
        emit=emit,
    )
    selected = [
        dict(
            component_id=g["id"],
            product_id=p["id"],
            name=p["name"],
            price_cents=p["price_cents"],
            image_url=p["image_url"],
        )
        for g in result["groups"]
        for p in g["candidates"]
        if p["id"] == g.get("selected_id")
    ]
    total = time.monotonic() - start
    if selected:
        first_useful = total  # Delivered only at completion under unchanged UI.
    report = dict(
        kind="recorded_pool_with_fresh_comparisons" if a.pool else "fresh_search",
        mode=a.mode,
        total_seconds=round(total, 3),
        retrieval_seconds=round(retrieval_seconds, 3),
        first_useful_seconds=round(first_useful, 3) if first_useful else None,
        selected=selected,
        subtotal_cents=result["total_cents"],
        budget_cents=cents(a.budget),
        telemetry=result.get("quality_controller"),
        result=result,
        logs=logs,
        warnings=warnings,
        visual_review="pending",
        cost_usd=None,
    )
    Path(a.output).write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in {"result", "logs", "warnings", "telemetry"}
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--reference-url", required=True)
    p.add_argument("--budget", default="150")
    p.add_argument("--mode", choices=["off", "shadow", "on"], default="off")
    p.add_argument("--pool")
    p.add_argument("--output", required=True)
    asyncio.run(main(p.parse_args()))
