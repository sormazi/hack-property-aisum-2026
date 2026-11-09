"""Repeated REAL model trials on identical frozen images and candidate pools.

No production flags changed, no retrieval calls, no fake model judgments. A fixed
pool's next candidates are the recovery source, searched only on verification failure.
Includes preparation, all calls/repairs, expansion and selection in measured latency.
"""

import argparse, asyncio, copy, gc, json, sys, time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.search_v2.paired_trials import (
    trial_order,
    snapshot_hash,
    review_metrics,
    work_summary,
    take_batches,
    remaining_failures,
)


async def trial(a, strategy, repetition):
    from src.visual import VisualSession
    from src.search_v2.encoder import FrozenEncoder, RequestEmbeddings
    from src.search_v2.shortlist import shortlist
    from src.search_v2.policy import decision, VERSION
    from src.eligibility import reference_title_support
    from src.selection import select
    from src.basket import _offers
    import src.visual as visual

    start = time.monotonic()
    t = start
    root = Path(a.inputs)
    pool = json.loads((root / "pool.json").read_text())
    reference = (root / "reference.jpg").read_bytes()
    mapping = json.loads((root / "images.json").read_text())
    images = {url: (root / file).read_bytes() for url, file in mapping.items()}
    groups = copy.deepcopy(pool["groups"])
    fingerprint = snapshot_hash(groups, reference, images)
    for g in groups:
        g["reference_match_required"] = True
        g["selected_id"] = None
        g["selected_purchases"] = []
        for p in g["candidates"]:
            p.pop("visual", None)
            p.pop("visual_unavailable", None)
    targets = [g for g in groups if g["id"] in a.component]
    if len(set(a.component)) != len(a.component) or {g["id"] for g in targets} != set(
        a.component
    ):
        raise ValueError("Choose unique known component IDs")
    initial_k = 3 if strategy == "neural_top3" else 2
    initial = {}
    order = {}
    scores = {}
    filters = {}
    cache = None
    model = None
    init_seconds = 0.0
    embed_seconds = 0.0
    if strategy != "current":
        t = time.monotonic()
        model = FrozenEncoder("siglip2")
        init_seconds = time.monotonic() - t
        cache = RequestEmbeddings(model, VERSION)
    for g in targets:
        candidates = [
            p
            for p in g["candidates"]
            if decision(p, g)["shortlist"] and p["image_url"] in images
        ]
        filters[g["id"]] = dict(
            raw=len(g["candidates"]),
            common_eligible=len(candidates),
            excluded_ids=[p["id"] for p in g["candidates"] if p not in candidates],
        )
        if strategy == "current":
            ranked = sorted(candidates, key=lambda p: -reference_title_support(p, g))
        else:
            t = time.monotonic()
            vectors = cache.batch(
                [(reference, g.get("crop"), True)]
                + [(images[p["image_url"]], None, False) for p in candidates]
            )
            ranked, scores[g["id"]] = (
                shortlist(
                    dict(g, candidates=candidates),
                    vectors[0],
                    dict(zip([p["id"] for p in candidates], vectors[1:])),
                    k=min(8, len(candidates)),
                )
                if candidates
                else ([], [])
            )
            embed_seconds += time.monotonic() - t
        order[g["id"]] = [p["id"] for p in ranked]
        initial[g["id"]] = order[g["id"]][:initial_k]
    preparation_seconds = time.monotonic() - start
    offset = {g["id"]: 0 for g in targets}
    wave_logs = []
    verification_seconds = 0.0
    recovery_seconds = 0.0
    selection_seconds = 0.0
    first_supported = None
    quota = False
    actual_chat = visual.chat

    async def measured_chat(*args, **kwargs):
        nonlocal quota
        try:
            return await actual_chat(*args, **kwargs)
        except Exception as error:
            if "budget_exceeded" in str(error) or "HTTP 429" in str(error):
                quota = True
            raise

    async with VisualSession(
        reference,
        max_components=len(targets),
        max_candidates=initial_k,
        deadline=180,
        concurrency=3,
        batch_size=4,
        call_seconds=65,
    ) as session:
        # Read frozen bytes anew for each trial; this is not a fake comparison result.
        async def fetch_frozen(url):
            return (root / mapping[url]).read_bytes()

        session.fetch = fetch_frozen
        with patch("src.visual.chat", measured_chat):
            active = {g["id"] for g in targets}
            while active:
                t = time.monotonic()
                cohort = []
                ids = take_batches(order, offset, active, initial_k)
                for g in targets:
                    cid = g["id"]
                    if cid not in active:
                        continue
                    if not ids[cid]:
                        continue
                    selected_ids = set(ids[cid])
                    part = copy.deepcopy(g)
                    part["candidates"] = [
                        p for p in g["candidates"] if p["id"] in selected_ids
                    ]
                    cohort.append(part)
                preparation_seconds += time.monotonic() - t
                if not cohort:
                    break
                t = time.monotonic()
                compared, diag = await session.rank(cohort)
                elapsed = time.monotonic() - t
                if not wave_logs:
                    verification_seconds += elapsed
                else:
                    recovery_seconds += elapsed
                for result in compared:
                    destination = next(g for g in groups if g["id"] == result["id"])
                    destination["visual_reference_key"] = result.get(
                        "visual_reference_key"
                    )
                    destination["visual_status"] = result.get("visual_status")
                    updates = {p["id"]: p for p in result["candidates"]}
                    destination["candidates"] = [
                        updates.get(p["id"], p) for p in destination["candidates"]
                    ]
                t = time.monotonic()
                basket = select(groups, 15000)
                supported = set()
                for g in targets:
                    _, offers, _, _ = _offers([g], {}, {})
                    if offers:
                        supported.add(g["id"])
                selection_seconds += time.monotonic() - t
                if supported and first_supported is None:
                    first_supported = time.monotonic() - start
                wave_logs.append(
                    dict(
                        wave=len(wave_logs) + 1,
                        candidate_ids=ids,
                        model_supported_component_ids=sorted(supported),
                        elapsed_seconds=round(time.monotonic() - start, 3),
                    )
                )
                # Expand ONLY failed/unknown finalists, never because a human label
                # would prefer a different candidate. Labels are scoring-only.
                active = remaining_failures(order, supported, offset, order)
                if quota or session.used_seconds >= session.deadline:
                    break
        telemetry = copy.deepcopy(session.telemetry)
    t = time.monotonic()
    basket = select(groups, 15000)
    selection_seconds += time.monotonic() - t
    selected = [
        dict(
            component_id=g["id"],
            **{k: p[k] for k in ["id", "name", "price_cents", "image_url"]},
        )
        for g in basket["groups"]
        for p in g["candidates"]
        if p["id"] == g.get("selected_id")
    ]
    if cache:
        cache.clear()
    del cache, model, images, reference
    gc.collect()
    elapsed = time.monotonic() - start
    row = dict(
        strategy=strategy,
        repetition=repetition,
        snapshot_sha256=fingerprint,
        initial_candidate_ids=initial,
        raw_candidate_ids={
            g["id"]: [p["id"] for p in g["candidates"]] for g in targets
        },
        full_order=order,
        common_filters=filters,
        preparation_seconds=round(preparation_seconds, 3),
        encoder_load_seconds=round(init_seconds, 3),
        embedding_seconds=round(embed_seconds, 3),
        initial_verification_seconds=round(verification_seconds, 3),
        recovery_verification_seconds=round(recovery_seconds, 3),
        selection_seconds=round(selection_seconds, 3),
        total_seconds=round(elapsed, 3),
        first_backend_supported_seconds=round(first_supported, 3)
        if first_supported
        else None,
        model_supported_defining_components=len(
            {p["component_id"] for p in selected} & set(a.component)
        ),
        defining_components=len(a.component),
        selected=selected,
        subtotal_cents=basket["total_cents"],
        budget_cents=15000,
        provider_retrieval_calls=0,
        validation_failures=telemetry["validation_failures"],
        repair_attempts=telemetry["repair_attempts"],
        work=work_summary(telemetry.get("comparison_requests", [])),
        model_requests=telemetry.get("comparison_requests", []),
        waves=wave_logs,
        stopping_reason="provider_quota"
        if quota
        else "comparison_allowance_exhausted"
        if active and session.used_seconds >= session.deadline
        else "pool_exhausted"
        if active
        else "all_targets_supported_or_pool_exhausted",
    )
    row["human_review"] = review_metrics(
        row, json.loads(Path(a.labels).read_text()) if a.labels else None, a.component
    )
    Path(a.output + f".{repetition}.{strategy}.evidence.json").write_text(
        json.dumps(dict(groups=groups, telemetry=telemetry, basket=basket))
    )
    return row, quota


async def main(a):
    records = []
    for repeat, strategy in trial_order(a.repeats):
        print(json.dumps(dict(starting=strategy, repetition=repeat)), flush=True)
        row, quota = await trial(a, strategy, repeat)
        records.append(row)
        report = dict(
            kind="identical_recorded_pool_repeated_actual_model_trials",
            scope="Replay latency includes local snapshot reads, per-trial encoder load, embeddings, all verification/repairs, fixed-pool expansion, selection and cleanup. No fresh inventory/provider retrieval.",
            review_dependency="Human acceptable-product labels required; assistant labels are never substituted.",
            targets=a.component,
            scheduled_trials=a.repeats * 3,
            completed_trials=len(records),
            records=records,
        )
        Path(a.output).write_text(json.dumps(report, indent=2) + "\n")
        print(
            json.dumps(
                {
                    k: row[k]
                    for k in [
                        "strategy",
                        "repetition",
                        "total_seconds",
                        "work",
                        "model_supported_defining_components",
                        "subtotal_cents",
                        "stopping_reason",
                    ]
                }
            ),
            flush=True,
        )
        if quota:
            break


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--inputs", required=True)
    p.add_argument("--component", action="append", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--labels")
    asyncio.run(main(p.parse_args()))
