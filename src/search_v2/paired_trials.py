"""Fixed-pool comparison utilities. Review labels are evaluation-only, never ranking."""

import hashlib
import json
import random
from collections import Counter

STRATEGIES = ("current", "neural_top2", "neural_top3")


def trial_order(repeats, seed=17):
    if repeats < 3:
        raise ValueError("At least three repetitions are required")
    start = list(STRATEGIES)
    random.Random(seed).shuffle(start)
    # Balanced rotation prevents always granting the same strategy an early slot.
    return [
        (r + 1, name)
        for r in range(repeats)
        for name in (start[r % 3 :] + start[: r % 3])
    ]


def snapshot_hash(groups, reference, images):
    payload = dict(
        groups=groups,
        reference_sha256=hashlib.sha256(reference).hexdigest(),
        images={u: hashlib.sha256(b).hexdigest() for u, b in sorted(images.items())},
    )
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def review_metrics(run, review, targets):
    if (
        not review
        or review.get("review_status") != "human_reviewed"
        or not review.get("reviewer")
    ):
        return dict(
            status="blocked_missing_human_review",
            initial_retention=None,
            defining_coverage=None,
        )
    if run["snapshot_sha256"] != review.get("snapshot_sha256"):
        raise ValueError("Review belongs to a different candidate/image snapshot")
    components = review.get("components", {})
    if set(targets) - set(components):
        raise ValueError("Incomplete component review")
    selected = {s["component_id"]: s["id"] for s in run["selected"]}
    retention = {}
    covered = 0
    unknown = []
    rejected = []
    for cid in targets:
        c = components[cid]
        acceptable = set(c.get("acceptable_ids", []))
        negative = set(c.get("rejected_ids", []))
        raw = set(run.get("raw_candidate_ids", {}).get(cid, []))
        if not (acceptable | negative) <= raw:
            raise ValueError("Review contains foreign candidate IDs")
        if acceptable & negative:
            raise ValueError("Contradictory human review")
        retained = set(run["initial_candidate_ids"].get(cid, []))
        retention[cid] = dict(
            acceptable_in_pool=len(acceptable),
            retained=len(acceptable & retained),
            recall=len(acceptable & retained) / len(acceptable) if acceptable else None,
        )
        if selected.get(cid) in acceptable:
            covered += 1
        elif selected.get(cid) in negative:
            rejected.append(cid)
        elif selected.get(cid):
            unknown.append(cid)
    return dict(
        status="human_reviewed",
        initial_retention=retention,
        defining_coverage=covered / len(targets),
        confirmed_defining_matches=covered,
        defining_components=len(targets),
        human_rejected_selected_components=rejected,
        unlabelled_selected_components=unknown,
    )


def work_summary(requests):
    comparisons = [r for r in requests if r["kind"] == "comparison"]
    repairs = [r for r in requests if r["kind"] == "schema_repair"]
    return dict(
        model_calls=len(requests),
        ordinary_calls=len(comparisons),
        candidate_assessments=sum(len(r["candidate_ids"]) for r in comparisons),
        repair_calls=len(repairs),
        repair_candidate_assessments=sum(len(r["candidate_ids"]) for r in repairs),
    )


def take_batches(order, offsets, active, size):
    if type(size) is not int or not 1 <= size <= 4:
        raise ValueError("Invalid verifier batch size")
    if set(active) - set(order):
        raise ValueError("Unknown component")
    result = {}
    for cid in order:
        if cid not in active:
            continue
        result[cid] = order[cid][offsets[cid] : offsets[cid] + size]
        offsets[cid] += len(result[cid])
    return result


def remaining_failures(targets, supported, offsets, order):
    return {
        cid
        for cid in targets
        if cid not in supported and offsets[cid] < len(order[cid])
    }
