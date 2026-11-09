"""Controlled actual-image comparison on a retained pool; no provider retrieval.

Compares unchanged two-finalist verification with opt-in lazy one-then-next.
Not an end-to-end search benchmark or an accuracy distribution.
"""

import argparse, asyncio, copy, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main(a):
    from src.search_v2.session import NeuralSession, encoder
    from src.search_v2.policy import decision
    from src.selection import select

    source = json.loads(Path(a.pool).read_text())["groups"]
    reference = Path(a.reference).read_bytes()
    await (
        encoder()
    )  # same resident encoder for both; never include download as inference
    results = []
    for first in [2, 1]:
        groups = copy.deepcopy(source)
        for g in groups:
            g["_search_v2"] = True
            g["reference_match_required"] = True
            for p in g["candidates"]:
                p.pop("visual", None)
                p.pop("visual_unavailable", None)
        start = time.monotonic()
        first_useful = None
        async with NeuralSession(
            reference,
            mode="on",
            first_pass_finalists=first,
            max_components=len(a.component),
            max_candidates=2,
            deadline=180,
            concurrency=3,
            batch_size=4,
            call_seconds=65,
        ) as session:
            targets = a.component
            waves = []
            for _ in range(2):
                groups, diag = await session.rank(groups, target_ids=targets)
                supported = {
                    g["id"]
                    for g in groups
                    if any(decision(p, g)["eligible"] for p in g["candidates"])
                }
                if supported and first_useful is None:
                    first_useful = time.monotonic() - start
                targets = [
                    g["id"]
                    for g in groups
                    if g["id"] in a.component
                    and g["id"] not in supported
                    and g.get("_v2_pending_finalists")
                ]
                waves.append(
                    dict(
                        elapsed_seconds=round(time.monotonic() - start, 3),
                        supported_target_ids=sorted(supported & set(a.component)),
                        pending_target_ids=targets,
                    )
                )
                if not targets:
                    break
            basket = select(groups, 15000)
            selected = [
                dict(
                    component_id=g["id"],
                    **{k: p[k] for k in ["id", "name", "price_cents", "image_url"]},
                )
                for g in basket["groups"]
                for p in g["candidates"]
                if p["id"] == g.get("selected_id")
            ]
            result = dict(
                first_pass_finalists=first,
                total_stage_seconds=round(time.monotonic() - start, 3),
                first_supported_seconds=round(first_useful, 3)
                if first_useful
                else None,
                provider_calls=0,
                model_calls=session.telemetry["model_calls"],
                candidate_assessments=session.telemetry["candidate_assessments"],
                repair_candidate_assessments=session.telemetry[
                    "repair_candidate_assessments"
                ],
                repair_attempts=session.telemetry["repair_attempts"],
                validation_failures=session.telemetry["validation_failures"],
                model_requests=session.telemetry.get("comparison_requests", []),
                waves=waves,
                selected=selected,
                subtotal_cents=basket["total_cents"],
                supported_targets=len(
                    [
                        g
                        for g in basket["groups"]
                        if g["id"] in a.component and g.get("selected_id")
                    ]
                ),
                total_targets=len(a.component),
            )
            Path(a.output + f".first{first}.private.json").write_text(
                json.dumps(
                    dict(groups=groups, telemetry=session.telemetry, basket=basket)
                )
            )
            results.append(result)
            print(
                json.dumps(
                    {k: v for k, v in result.items() if k not in {"model_requests"}},
                    indent=2,
                ),
                flush=True,
            )
    Path(a.output).write_text(
        json.dumps(
            dict(
                kind="retained_pool_fresh_model_comparisons",
                scope="targeted stage; encoder preloaded; no full retrieval/recovery/UI",
                results=results,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pool", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--component", action="append", required=True)
    asyncio.run(main(p.parse_args()))
