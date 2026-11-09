"""Private server-authoritative response delivery and explicit feedback ledger.

Delivery is NOT proof a card was on screen. No dwell/click inference, no implicit
negatives, no training exports. Existing UI has no view/click instrumentation.
"""

import hashlib
import json
import time
from .policy import VERSION

LEDGER_VERSION = "feedback-ledger-v1"


def candidate_version(product):
    fields = {
        k: product.get(k)
        for k in ["id", "image_url", "variant_id", "name", "price_cents"]
    }
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def ledger(look):
    return look.setdefault(
        "_feedback_foundation",
        dict(version=LEDGER_VERSION, training_enabled=False, events=[], deliveries=[]),
    )


def delivered(look, projection):
    """Record exact response order, not imagined UI impressions."""
    log = ledger(look)
    for g in projection["groups"]:
        internal = next(x for x in look["groups"] if x["id"] == g["id"])
        for position, p in enumerate(g["candidates"]):
            row = dict(
                revision=look["revision"],
                component_id=g["id"],
                candidate_id=p["id"],
                candidate_version=candidate_version(p),
                reference_version=internal.get("visual_reference_key")
                or "look:" + look["id"] + ":" + g["id"],
                position=position,
                delivery="api_response",
                visible_on_screen=None,
                timestamp=time.time(),
            )
            key = (
                row["revision"],
                row["component_id"],
                row["candidate_id"],
                row["candidate_version"],
            )
            if not any(
                (
                    x["revision"],
                    x["component_id"],
                    x["candidate_id"],
                    x["candidate_version"],
                )
                == key
                for x in log["deliveries"]
            ):
                log["deliveries"].append(row)
    log["deliveries"] = log["deliveries"][-512:]


def require_delivered(look, group, ids):
    # Older saved looks need reopening to establish delivery; never assume unseen
    # products were exposed. Existing frontend reopens before sending feedback.
    rows = ledger(look)["deliveries"]
    for pid in ids:
        product = next((p for p in group["candidates"] if p["id"] == pid), None)
        if product is None or not any(
            r["component_id"] == group["id"]
            and r["candidate_id"] == pid
            and r["candidate_version"] == candidate_version(product)
            and r["reference_version"]
            == (
                group.get("visual_reference_key")
                or "look:" + look["id"] + ":" + group["id"]
            )
            for r in rows
        ):
            raise ValueError("Candidate was not delivered for this reference/version")


def event(look, kind, group=None, product_id=None, compared_to=None, revision=None):
    log = ledger(look)
    record = dict(
        kind=kind,
        search_id=look["id"],
        component_id=(group or {}).get("id"),
        candidate_id=product_id,
        compared_to=compared_to,
        revision=revision if revision is not None else look["revision"],
        reference_version=(
            (group or {}).get("visual_reference_key")
            or ("look:" + look["id"] + ":" + group["id"] if group else None)
        ),
        policy=look.get("search_v2_versions", {}).get(
            "policy", VERSION.split(":", 1)[-1]
        ),
        encoder=look.get("search_v2_versions", {}).get("encoder"),
        ranker=look.get("search_v2_versions", {}).get("ranker", "legacy-ordering"),
        training_eligible=False,
    )
    key = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    if any(x["event_id"] == key for x in log["events"]):
        return
    record["candidate_versions"] = {
        p["id"]: candidate_version(p)
        for p in (group or {}).get("candidates", [])
        if p["id"] in {product_id, compared_to}
    }
    record.update(
        event_id=key,
        timestamp=time.time(),
        interpretation="reference_specific_pair"
        if kind == "closer"
        else "interest_not_fidelity"
        if kind in {"save", "swap"}
        else "ambiguous_interest"
        if kind == "look_renamed"
        else "reference_specific_correction",
    )
    log["events"].append(record)
    log["events"] = log["events"][-256:]
