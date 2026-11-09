"""Recorded-pool comparison. Local private inputs/outputs; no new provider calls."""

import argparse, asyncio, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.search_v2.encoder import FrozenEncoder, RequestEmbeddings
from src.search_v2.shortlist import shortlist
from src.search_v2.benchmark import validate_annotations


async def main(a):
    from src.visual import VisualSession

    pool = json.loads(Path(a.pool).read_text())
    groups = pool["groups"]
    raw = Path(a.reference).read_bytes()
    downloads = {}
    errors = []
    download_started = time.monotonic()
    async with VisualSession(raw) as session:
        for group in groups:
            results = await asyncio.gather(
                *[session.fetch(p["image_url"]) for p in group["candidates"]],
                return_exceptions=True,
            )
            for p, r in zip(group["candidates"], results):
                if isinstance(r, bytes):
                    downloads[p["id"]] = r
                else:
                    errors.append(
                        dict(candidate_id=p["id"], error_type=type(r).__name__)
                    )
    from src.eligibility import reference_title_support
    from src.search_v2.policy import decision

    baseline = [
        dict(
            component_id=g["id"],
            candidate_ids=[
                p["id"]
                for p in sorted(
                    g["candidates"], key=lambda p: -reference_title_support(p, g)
                )
                if decision(p, g)["shortlist"]
            ][: a.k],
        )
        for g in groups
    ]
    report = dict(
        baseline_title_shortlist=baseline,
        kind="recorded_pool",
        provider_calls=0,
        generative_calls=0,
        download_seconds=round(time.monotonic() - download_started, 3),
        download_errors=errors,
        models=[],
    )
    labels = None
    if a.annotations:
        annotations = validate_annotations(json.loads(Path(a.annotations).read_text()))
        if any(
            x.permission == "unknown" or x.review_status == "pending"
            for x in annotations
        ):
            raise ValueError("No permissioned review")
        if a.reference_id:
            annotations = [x for x in annotations if x.id == a.reference_id]
        if len(annotations) != 1:
            raise ValueError("Select one annotated outfit with --reference-id")
        labels = {c.id: c.relevant_candidate_ids for c in annotations[0].components}
    for name in ["siglip2", "fashion"]:
        start = time.monotonic()
        encoder = FrozenEncoder(name)
        load = time.monotonic() - start
        cache = RequestEmbeddings(encoder, "v2-benchmark-1")
        rows = []
        infer_started = time.monotonic()
        for group in groups:
            products = [p for p in group["candidates"] if p["id"] in downloads]
            if not products or not group.get("crop"):
                continue
            records = [(raw, group["crop"], True)] + [
                (downloads[p["id"]], None, False) for p in products
            ]
            t = time.monotonic()
            vectors = cache.batch(records)
            chosen, scores = shortlist(
                dict(group, candidates=products),
                vectors[0],
                dict(zip([p["id"] for p in products], vectors[1:])),
                k=a.k,
            )
            relevant = (labels or {}).get(group["id"], [])
            rows.append(
                dict(
                    component_id=group["id"],
                    category=group["category"],
                    seconds=round(time.monotonic() - t, 3),
                    pool_count=len(products),
                    selected=scores,
                    recall_at_k=len(set(p["id"] for p in chosen) & set(relevant))
                    / len(relevant)
                    if relevant
                    else None,
                )
            )
        report["models"].append(
            dict(
                encoder=encoder.version,
                load_seconds=round(load, 3),
                inference_seconds=round(time.monotonic() - infer_started, 3),
                inference_calls=encoder.inference_calls,
                components=rows,
            )
        )
        cache.clear()
        del encoder
    import platform, resource

    report["machine"] = dict(
        system=platform.system(),
        architecture=platform.machine(),
        peak_rss_mib=round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            / (1024**2 if platform.system() == "Darwin" else 1024),
            1,
        ),
    )
    Path(a.output).write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pool", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--annotations")
    p.add_argument("--reference-id")
    p.add_argument("--k", type=int, default=2)
    asyncio.run(main(p.parse_args()))
