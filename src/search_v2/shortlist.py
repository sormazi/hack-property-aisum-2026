"""Diverse in-memory vector shortlist, never a fidelity verifier."""

import math
from .policy import decision

FEATURE_VERSION = "correspondence-v1"
FEATURE_NAMES = [
    "cosine",
    "color_agreement",
    "shape_agreement",
    "pattern_agreement",
    "strap_agreement",
]


def correspondence(group, product, cosine):
    reference = group.get("reference_features", {})
    candidate = (product.get("evidence") or {}).get("attributes", {})
    # Unknown=0, agreement=1, disagreement=-1. These are metadata, not vision claims.
    return [cosine] + [
        0.0
        if not reference.get(a) or not candidate.get(a)
        else (
            1.0
            if str(reference[a]).casefold() == str(candidate[a]).casefold()
            else -1.0
        )
        for a in ["color", "shape", "pattern", "strap_style"]
    ]


def cosine(a, b):
    if len(a) != len(b) or not a or not all(math.isfinite(x) for x in [*a, *b]):
        raise ValueError("Invalid embedding")
    denom = math.sqrt(sum(x * x for x in a) * sum(x * x for x in b))
    if not denom:
        raise ValueError("Zero embedding")
    return sum(x * y for x, y in zip(a, b)) / denom


def shortlist(group, reference, vectors, *, k=3, intent=None, policy=None, ranker=None):
    if not 1 <= k <= 8:
        raise ValueError("Finalist allowance must be 1–8")
    scored, seen = [], set()
    for p in group["candidates"]:
        if (
            p["id"] in seen
            or p["id"] not in vectors
            or not decision(p, group, intent, policy)["shortlist"]
        ):
            continue
        seen.add(p["id"])
        similarity = cosine(reference, vectors[p["id"]])
        features = correspondence(group, p, similarity)
        value = ranker.score(features) if ranker else similarity
        scored.append((p, similarity, value))
    # MMR discourages repeated photographs/product families; no probability claim.
    chosen = []
    while scored and len(chosen) < k:
        best = max(
            scored,
            key=lambda row: (
                row[2]
                - 0.15
                * max(
                    [
                        max(0, cosine(vectors[row[0]["id"]], vectors[c[0]["id"]]))
                        for c in chosen
                    ]
                    or [0]
                )
            ),
        )
        chosen.append(best)
        scored.remove(best)
    return [row[0] for row in chosen], [
        dict(candidate_id=p["id"], cosine=round(s, 6), ranking_score=round(v, 6))
        for p, s, v in chosen
    ]
