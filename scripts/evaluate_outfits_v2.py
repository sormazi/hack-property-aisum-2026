"""Evaluate captured selections against local, permissioned reviewed annotations.

Input captures: [{reference_id, total_seconds, selected:[{component_id,product_id}],
first_useful_seconds, cost_usd}]. Unlabeled products are unknown, never negatives.
"""

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.search_v2.benchmark import validate_annotations, metrics

p = argparse.ArgumentParser()
p.add_argument("annotations")
p.add_argument("captures")
p.add_argument("output")
p.add_argument("--allow-assistant-review", action="store_true")
a = p.parse_args()
annotations = validate_annotations(json.loads(Path(a.annotations).read_text()))
by_id = {x.id: x for x in annotations}
records = []
for capture in json.loads(Path(a.captures).read_text()):
    annotation = by_id[capture["reference_id"]]
    if (
        annotation.permission == "unknown"
        or annotation.review_status == "pending"
        or (
            annotation.review_status != "human_reviewed"
            and not a.allow_assistant_review
        )
    ):
        raise SystemExit(
            "Permissioned human review required; assistant diagnostics need explicit opt-in"
        )
    selected = {x["component_id"]: x["product_id"] for x in capture["selected"]}
    required = [x for x in annotation.components if x.required]
    supported = [x for x in required if selected.get(x.id) in x.relevant_candidate_ids]
    records.append(
        dict(
            reference_id=annotation.id,
            review=annotation.review_status,
            total_seconds=capture["total_seconds"],
            first_useful_seconds=capture.get("first_useful_seconds")
            if supported
            else None,
            cost_usd=capture.get("cost_usd"),
            required=len(required),
            selected=len(supported),
            defining_required=sum(x.defining for x in required),
            defining_selected=sum(x.defining for x in supported),
            unlabeled_selected=sum(
                cid not in {x.id for x in supported} for cid in selected
            ),
            explicit_mismatches=capture.get("visually_reviewed_explicit_mismatches"),
        )
    )
report = dict(
    kind="reviewed_selection_replay",
    records=records,
    metrics=metrics(records),
    held_out_outfits=sum(x.split == "held_out" for x in annotations),
    warning="Assistant labels are exploratory. Missing labels are unknown, not automatic contradictions.",
)
Path(a.output).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
