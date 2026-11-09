"""Apply human labels AFTER trials; labels never control ordering or expansion."""

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.search_v2.paired_trials import snapshot_hash, review_metrics

p = argparse.ArgumentParser()
p.add_argument("--inputs", required=True)
p.add_argument("--trials", required=True)
p.add_argument("--labels", required=True)
p.add_argument("--output", required=True)
a = p.parse_args()
root = Path(a.inputs)
pool = json.loads((root / "pool.json").read_text())
mapping = json.loads((root / "images.json").read_text())
fingerprint = snapshot_hash(
    pool["groups"],
    (root / "reference.jpg").read_bytes(),
    {u: (root / f).read_bytes() for u, f in mapping.items()},
)
review = json.loads(Path(a.labels).read_text())
report = json.loads(Path(a.trials).read_text())
common = float(
    json.loads((root / "snapshot-metadata.json").read_text()).get(
        "acquisition_seconds", 0
    )
)
for run in report["records"]:
    if run["snapshot_sha256"] != fingerprint:
        raise ValueError("Trial inputs no longer match frozen snapshot")
    run["raw_candidate_ids"] = {
        g["id"]: [p["id"] for p in g["candidates"]]
        for g in pool["groups"]
        if g["id"] in report["targets"]
    }
    run["human_review"] = review_metrics(run, review, report["targets"])
    run["other_and_cleanup_seconds"] = round(
        run["total_seconds"]
        - sum(
            run[k]
            for k in [
                "preparation_seconds",
                "initial_verification_seconds",
                "recovery_verification_seconds",
                "selection_seconds",
            ]
        ),
        3,
    )
    run["shared_snapshot_acquisition_seconds"] = round(common, 3)
    run["total_including_shared_snapshot_seconds"] = round(
        run["total_seconds"] + common, 3
    )
report["review_dependency"] = (
    "User reviewed S1/S3 sweatshirts and P5 trousers; labels applied post hoc, not supplied to model/ranker/expansion."
)
report["human_review_metadata"] = {
    k: review[k]
    for k in [
        "review_status",
        "reviewer",
        "review_evidence",
        "snapshot_sha256",
        "components",
    ]
}
Path(a.output).write_text(json.dumps(report, indent=2) + "\n")
for strategy in ["current", "neural_top2", "neural_top3"]:
    rows = [r for r in report["records"] if r["strategy"] == strategy]
    print(
        strategy,
        "n=",
        len(rows),
        "seconds=",
        [r["total_including_shared_snapshot_seconds"] for r in rows],
        "human coverage=",
        [r["human_review"]["defining_coverage"] for r in rows],
    )
