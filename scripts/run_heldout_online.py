"""Explicit isolated online baseline/V2 evaluation; production flags stay unchanged."""

import argparse, asyncio, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import search
from src.jobs import quality_result
from src.measurement import capture, phase, summary


async def main(a):
    root = Path(a.directory)
    refs = {r["id"]: r for r in json.loads((root / "references.json").read_text())}
    schedule = [("H1", "off"), ("H2", "on"), ("H1", "on"), ("H2", "off")]
    all_results = []
    for cid, mode in schedule:
        start = time.monotonic()
        ref = refs[cid]
        with capture() as records:
            with phase("initial_inventory_and_retrieval"):
                groups, filters = await search.image(ref["image_url"])
                groups = search.prepare_components(groups, None)
            retrieval_seconds = time.monotonic() - start
            (root / (cid + "-" + mode + "-online.pool.json")).write_text(
                json.dumps(dict(groups=groups, filters=filters))
            )

            async def emit(progress):
                print(
                    json.dumps(
                        dict(
                            case=cid,
                            mode=mode,
                            stage=progress.get("stage"),
                            action=progress.get("current_action"),
                        )
                    ),
                    flush=True,
                )

            with phase("quality_controller"):
                _, result, logs, warnings = await quality_result(
                    dict(
                        search_pipeline=mode,
                        groups=groups,
                        filters=[filters],
                        request=dict(
                            image_url=ref["image_url"],
                            budget_cents=15000,
                            schema_version=2,
                        ),
                    ),
                    emit=emit,
                )
        selected = [
            dict(
                component_id=g["id"],
                category=g["category"],
                id=p["id"],
                name=p["name"],
                price_cents=p["price_cents"],
                image_url=p["image_url"],
            )
            for g in result["groups"]
            for p in g["candidates"]
            if p["id"] == g.get("selected_id")
        ]
        row = dict(
            case=cid,
            mode=mode,
            total_seconds=round(time.monotonic() - start, 3),
            initial_inventory_retrieval_seconds=round(retrieval_seconds, 3),
            selected=selected,
            subtotal_cents=result["total_cents"],
            budget_cents=15000,
            missing_components=result.get("missing_components"),
            measurement=summary(records),
            requests=records,
            controller=result.get("quality_controller"),
            visual_review="pending",
        )
        (root / (cid + "-" + mode + "-online.evidence.json")).write_text(
            json.dumps(dict(result=result, logs=logs, warnings=warnings))
        )
        all_results.append(row)
        (root / "online-results.json").write_text(
            json.dumps(all_results, indent=2) + "\n"
        )
        print(
            json.dumps(
                {
                    k: v
                    for k, v in row.items()
                    if k not in {"requests", "controller", "missing_components"}
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--directory", required=True)
    asyncio.run(main(p.parse_args()))
