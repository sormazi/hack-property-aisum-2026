"""Distinguish paid model requests, candidate comparisons and schema repairs."""


def comparison_work(logs):
    # VisualSession emits cumulative snapshots. Never sum successive snapshots.
    snapshots = [x for x in logs if "comparison_requests" in x]
    records = (
        max(snapshots, key=lambda x: len(x["comparison_requests"]))[
            "comparison_requests"
        ]
        if snapshots
        else []
    )
    ordinary = [r for r in records if r["kind"] == "comparison"]
    repairs = [r for r in records if r["kind"] == "schema_repair"]
    return dict(
        comparison_calls=len(ordinary),
        repair_calls=len(repairs),
        candidate_assessments=sum(len(r["candidate_ids"]) for r in ordinary),
        repair_candidate_assessments=sum(len(r["candidate_ids"]) for r in repairs),
        request_elapsed_ms=[r.get("elapsed_ms") for r in records],
    )
