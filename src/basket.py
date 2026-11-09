"""Bounded whole-basket beam search. Evidence counts are NOT visual similarity scores."""

from math import ceil
import time
from .components import enrich_groups, PurchaseEvidence
from .eligibility import assess
from .visual import visual_value, visual_details, feedback_value, prominence, defining

BEAM_WIDTH = 192
PER_COMPONENT_LIMIT = 12


def _valid_price(p):
    return (
        type(p.get("price_cents")) is int
        and 0 < p["price_cents"] <= 10000000
        and p.get("currency") == "USD"
    )


def _identity(v):
    return bool(
        v["identity_verified"]
        and v["variant_verified"]
        and v["provenance"]
        and v["identity_reference"]
        and v["variant_id"]
    )


def _key(p):
    return p.get("provider", "aisum") + ":" + p["id"]


def _purchase(lines, policy):
    unknown = []
    quotes = {}
    added = 0
    new = [line for line in lines if not line["owned"]]
    keys = {_key(line["product"]): line["quantity"] for line in new}
    for line in new:
        p = line["product"]
        v = PurchaseEvidence.model_validate(p.get("purchase") or {}).model_dump()
        key = _key(p)
        if v["stock_available"] is not True:
            unknown.append(key + ":stock_availability")
        if v["ships_us"] is not True or v["delivery_method"] != "direct":
            unknown.append(key + ":US_delivery")
        if v["size_available"] is not True or (
            policy.get("requested_size") and v["size"] != policy["requested_size"]
        ):
            unknown.append(key + ":size_availability")
        if not v["variant_verified"] or not v["variant_id"]:
            unknown.append(key + ":variant")
        fresh = (
            v["provenance"]
            and v["quote_expires_at"] is not None
            and v["quote_expires_at"] > time.time()
        )
        known = fresh and v["shipping_cents"] is not None and v["tax_cents"] is not None
        if v["quote_scope"] == "listing" and line["quantity"] == 1 and known:
            added += v["shipping_cents"] + v["tax_cents"]
        elif v["quote_scope"] == "basket" and known and v["quote_id"]:
            # A basket quote must explicitly name every quantity it prices.
            members = {k: qty for k, qty in keys.items() if k in v["quote_listing_ids"]}
            if members != v["quote_quantities"] or not members or key not in members:
                unknown.append(key + ":basket_quote_scope")
                continue
            signature = (
                v["shipping_cents"],
                v["tax_cents"],
                tuple(sorted(members.items())),
            )
            if v["quote_id"] in quotes and quotes[v["quote_id"]] != signature:
                unknown.append(key + ":conflicting_basket_quote")
            quotes[v["quote_id"]] = signature
        else:
            unknown.extend([key + ":shipping", key + ":tax"])
        if policy.get("deadline") and not v["arrives_by"]:
            unknown.append(key + ":delivery_deadline")
    quoted = set()
    for signature in quotes.values():
        members = {key for key, _ in signature[2]}
        if quoted & members:
            unknown.append("conflicting_basket_quote_scope")
        quoted |= members
    added += sum(v[0] + v[1] for v in quotes.values())
    subtotal = sum(
        0 if line["owned"] else line["product"]["price_cents"] * line["quantity"]
        for line in lines
    )
    return dict(
        status="item_subtotal_only" if unknown else "delivered_cost_confirmed",
        item_subtotal_cents=subtotal,
        delivered_total_cents=None if unknown else subtotal + added,
        unknown_fields=sorted(set(unknown)),
    )


def _offers(groups, intent, policy, *, require_fidelity=True, precision_policy=None):
    required = {g["id"]: g for g in groups if g["included"]}
    offers = []
    rejected = []
    seen = {}
    conflicts = set()
    image_evidence = {}
    for g in required.values():
        for p in g["candidates"]:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            signature = (_key(p), p.get("image_url"), p.get("variant_id"))
            for cid, v in p.get("visual", {}).items():
                if (
                    cid in required
                    and v.get("reference_key")
                    == required[cid].get("visual_reference_key")
                    and v.get("image_url") == p.get("image_url")
                    and v.get("variant_id") == p.get("variant_id")
                ):
                    image_evidence.setdefault(signature, {})[cid] = v
    for g in required.values():
        for p in g["candidates"]:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            key = _key(p)
            signature = (p.get("price_cents"), p.get("currency"), p.get("variant_id"))
            if key in seen and seen[key] != signature:
                conflicts.add(key)
            seen[key] = signature
    for g in required.values():
        for index, p in enumerate(g["candidates"]):
            if isinstance(p, dict):
                p = dict(p)
                p["visual"] = {
                    **(p.get("visual") or {}),
                    **image_evidence.get(
                        (_key(p), p.get("image_url"), p.get("variant_id")), {}
                    ),
                }
            if not isinstance(p, dict) or not p.get("id"):
                continue
            key = _key(p)
            reason = []
            if key in conflicts:
                reason = ["conflicting_duplicate_listing"]
            elif not _valid_price(p):
                reason = ["invalid_or_unsupported_price"]
            coverage = (
                p.get("coverage")
                if p.get("bundle")
                else {g["id"]: p.get("coverage", {}).get(g["id"], 1)}
            )
            coverage = coverage or {}
            if any(type(v) is not int or v < 1 or v > 10 for v in coverage.values()):
                reason += ["invalid_coverage"]
            if p.get("bundle") and (
                not coverage
                or any(not p.get("coverage_evidence", {}).get(c) for c in coverage)
            ):
                reason += ["bundle_coverage_unconfirmed"]
            coverage = {k: v for k, v in coverage.items() if k in required}
            assessments = {}
            try:
                for cid in coverage:
                    a = assess(
                        p,
                        required[cid],
                        intent,
                        policy,
                        type_checked=bool(p.get("bundle")),
                    )
                    assessments[cid] = a
                    reason += a["reasons"]
                    if require_fidelity and required[cid].get("_search_v2") and not (required[cid]["owned"] or required[cid]["locked"]):
                        from .search_v2.policy import decision
                        match = decision(p, required[cid], intent, policy)
                        if not match["eligible"]:
                            reason.append("v2_" + match["state"])
                    elif require_fidelity:
                        from .fidelity import check

                        fidelity = check(p, required[cid])
                        if fidelity["reason"]:
                            reason.append(fidelity["reason"])
                        from .precision import component, policy_mode

                        text_only = (
                            required[cid].get("reference_detected") is False
                            and required[cid].get("reference_provenance")
                            == "user_requested_component"
                            and not required[cid].get("crop")
                        )
                        if required[cid].get("reference_match_required") or (
                            policy_mode(precision_policy) == "enforce" and not text_only
                        ):
                            decision = component(p, required[cid])
                            if decision["status"] != "MATCH":
                                reason.append(
                                    "precision_"
                                    + decision["status"].lower()
                                    + ":"
                                    + decision["reason"]
                                )
            except (ValueError, TypeError):
                reason += ["invalid_provider_evidence"]
            if reason:
                rejected.append(
                    dict(
                        product_id=p["id"],
                        product_name=p.get("name"),
                        component_id=g["id"],
                        reasons=sorted(set(reason)),
                    )
                )
                continue
            if not coverage:
                continue
            signature = (key, tuple(sorted(coverage.items())))
            if any(o["signature"] == signature for o in offers):
                continue
            visual = [(c, visual_value(p, required[c])) for c in assessments]
            quality = (
                sum(
                    feedback_value(p, required[c]) * prominence(required[c])
                    for c in assessments
                ),
                sum(
                    (v - 2) * prominence(required[c])
                    for c, v in visual
                    if v is not None
                ),
                sum(
                    visual_details(p, required[c]) * prominence(required[c])
                    for c, v in visual
                    if v is not None
                ),
                sum(
                    sum(
                        a["purchase"].get(k) is True
                        for k in [
                            "stock_available",
                            "size_available",
                            "ships_us",
                            "variant_verified",
                        ]
                    )
                    for a in assessments.values()
                ),
                sum(
                    len(a["matched_attributes"]) * required[c]["importance"]
                    for c, a in assessments.items()
                ),
                sum(bool(_identity(a["purchase"])) for a in assessments.values()),
                -sum(len(a["deviations"]) for a in assessments.values()),
                -sum(len(a["unknown"]) for a in assessments.values()),
            )
            offers.append(
                dict(
                    signature=signature,
                    key=key,
                    product=p,
                    coverage=coverage,
                    assessments=assessments,
                    quality=quality,
                    order=index,
                )
            )
    bounded = []
    for cid in required:
        rows = [o for o in offers if cid in o["coverage"]]
        ranked = sorted(
            rows,
            key=lambda o: (
                tuple(-v for v in o["quality"]),
                o["product"]["price_cents"],
                o["order"],
            ),
        )[:8]
        cheapest = sorted(rows, key=lambda o: o["product"]["price_cents"])[:4]
        fixed = [
            o
            for o in rows
            if any(
                x["selected_id"] == o["product"]["id"] and (x["locked"] or x["owned"])
                for x in required.values()
            )
        ]
        for o in ranked + cheapest + fixed:
            if o not in bounded:
                bounded.append(o)
    return required, bounded, rejected, len(bounded) < len(offers)


def _quality(lines):
    return tuple(sum(line["offer"]["quality"][i] for line in lines) for i in range(8))


def _row(lines, coverage, required, policy):
    purchase = _purchase(lines, policy)
    missing = [
        dict(
            component_id=c,
            category=g["category"],
            missing_quantity=g["quantity"] - coverage.get(c, 0),
        )
        for c, g in required.items()
        if g.get("required", True) and coverage.get(c, 0) < g["quantity"]
    ]
    if missing:
        purchase = {
            **purchase,
            "status": "incomplete_basket",
            "delivered_total_cents": None,
        }
    deviations = []
    unknown = []
    for line in lines:
        for cid, a in line["offer"]["assessments"].items():
            deviations += [dict(component_id=cid, **d) for d in a["deviations"]]
            unknown += [dict(component_id=cid, attribute=k) for k in a["unknown"]]
    identity = bool(lines) and all(
        _identity(a["purchase"])
        for line in lines
        for a in line["offer"]["assessments"].values()
    )
    return dict(
        lines=lines,
        purchase_verification=purchase,
        missing_components=missing,
        deviations=deviations,
        unknown_details=unknown,
        match_status="incomplete"
        if missing
        else "verified_identical"
        if identity
        else "similar_alternatives",
        quality=_quality(lines),
        defining_covered=sum(
            n
            for c, n in coverage.items()
            if required[c].get("required", True) and defining(required[c])
        ),
        covered=sum(n * required[c].get("importance", 1) for c, n in coverage.items()),
    )


def _summary(row):
    if row is None:
        return None
    return dict(
        purchases=[
            dict(
                product_id=l["product"]["id"],
                provider=l["product"].get("provider", "aisum"),
                quantity=l["quantity"],
                owned=l["owned"],
                coverage=l["offer"]["coverage"],
                unit_price_cents=l["product"]["price_cents"],
                new_purchase_cents=0
                if l["owned"]
                else l["product"]["price_cents"] * l["quantity"],
            )
            for l in row["lines"]
        ],
        match_status=row["match_status"],
        purchase_verification=row["purchase_verification"],
        missing_components=row["missing_components"],
        deviations=row["deviations"],
        unknown_details=row["unknown_details"],
    )


def solve(
    groups,
    budget,
    intent=None,
    policy=None,
    beam_width=BEAM_WIDTH,
    *,
    precision_policy=None,
):
    if type(budget) is not int or budget < 0:
        raise ValueError("Invalid budget cents")
    intent = intent or {}
    policy = policy or {}
    groups = enrich_groups(groups)
    for g in groups:
        pending = g.get("unresolved_user_selection", {})
        if (
            (g["owned"] or g["locked"])
            and not g.get("selected_id")
            and pending.get("selected_id")
        ):
            g["selected_id"] = pending["selected_id"]
            g["selected_purchases"] = pending.get("selected_purchases", [])
    required, offers, rejected, truncated = _offers(
        groups, intent, policy, precision_policy=precision_policy
    )
    fixed = {}
    fixed_ids_by_component = {}
    for g in required.values():
        if g["locked"] or g["owned"]:
            if g["selected_id"] is None:
                continue
            selections = g.get("selected_purchases") or [
                dict(product_id=g["selected_id"], quantity=None)
            ]
            fixed_ids_by_component[g["id"]] = {x["product_id"] for x in selections}
            for selection in selections:
                pid = selection["product_id"]
                value = (g["owned"], selection.get("quantity"))
                if pid in fixed and fixed[pid] != value:
                    raise ValueError("Owned/locked bundle states must change together")
                fixed[pid] = value
    coverage = {}
    lines = []
    used = set()
    fixed_missing = []

    def add(state, offer, qty, owned=False):
        cov, ls, keys = state
        if offer["key"] in keys:
            return None
        if any(
            cov.get(c, 0) + q * qty > required[c]["quantity"]
            for c, q in offer["coverage"].items()
        ):
            return None
        updated = {**cov}
        for c, q in offer["coverage"].items():
            updated[c] = updated.get(c, 0) + q * qty
        return (
            updated,
            ls
            + [dict(product=offer["product"], offer=offer, quantity=qty, owned=owned)],
            keys | {offer["key"]},
        )

    for pid, (is_owned, fixed_quantity) in fixed.items():
        candidates = [
            o
            for o in offers
            if o["product"]["id"] == pid
            and all(
                not (required[c]["locked"] or required[c]["owned"])
                or pid in fixed_ids_by_component.get(c, set())
                for c in o["coverage"]
            )
        ]
        chosen = None
        for offer in candidates:
            qty = fixed_quantity or max(
                ceil(required[c]["quantity"] / n) for c, n in offer["coverage"].items()
            )
            chosen = add((coverage, lines, used), offer, qty, is_owned)
            if chosen:
                break
        if chosen:
            coverage, lines, used = chosen
        else:
            fixed_missing += [
                g["id"] for g in required.values() if g["selected_id"] == pid
            ]
    reserved_locked_cents = sum(
        line["new_purchase_cents"]
        for line in _fixed_purchase_lines(groups, required)
        if line["listing_key"] not in {_key(line["product"]) for line in lines}
    )
    states = [(coverage, lines, used)]
    completed = []
    partials = []
    reference_recreation = any(g.get("reference_match_required") for g in groups)
    for _ in range(sum(g["quantity"] for g in required.values()) + 1):
        next_states = []
        for cov, ls, keys in states:
            if reference_recreation:
                partials.append(_row(ls, cov, required, policy))
            missing = [c for c, g in required.items() if cov.get(c, 0) < g["quantity"]]
            mandatory_missing = [
                c for c in missing if required[c].get("required", True)
            ]
            if not mandatory_missing and not fixed_missing:
                completed.append(_row(ls, cov, required, policy))
            if not missing:
                continue
            # Missing fixed pieces and empty slots do not erase other attainable parts.
            fillable = [
                c
                for c in missing
                if c not in fixed_missing
                and not (required[c]["locked"] or required[c]["owned"])
                and any(c in o["coverage"] for o in offers)
            ]
            if not fillable:
                partials.append(_row(ls, cov, required, policy))
                continue
            cid = min(
                fillable,
                key=lambda c: (
                    not required[c].get("required", True),
                    not defining(required[c]),
                    -prominence(required[c]),
                    sum(c in o["coverage"] for o in offers),
                ),
            )
            expanded = False
            for offer in offers:
                if cid not in offer["coverage"] or any(
                    c in fixed_missing for c in offer["coverage"]
                ):
                    continue
                # Do not purchase another listing for an owned or locked slot.
                if any(
                    (required[c]["locked"] or required[c]["owned"])
                    and cov.get(c, 0) >= required[c]["quantity"]
                    for c in offer["coverage"]
                ):
                    continue
                maximum = (required[cid]["quantity"] - cov.get(cid, 0)) // offer[
                    "coverage"
                ][cid]
                for qty in range(maximum, 0, -1):
                    added = add((cov, ls, keys), offer, qty)
                    if added:
                        next_states.append(added)
                        expanded = True
            if not expanded:
                partials.append(_row(ls, cov, required, policy))
        if not next_states:
            break

        # Keep both low-cost and evidence-preferred frontiers. Bounded, never 2^catalog.
        def cost(s):
            return sum(
                0 if l["owned"] else l["product"]["price_cents"] * l["quantity"]
                for l in s[1]
            )

        def rank(s):
            return (
                tuple(-v for v in _quality(s[1])),
                cost(s),
                sum(l["offer"]["order"] for l in s[1]),
            )

        unique = {
            tuple(
                sorted(
                    (l["offer"]["signature"], l["quantity"], l["owned"]) for l in s[1]
                )
            ): s
            for s in next_states
        }
        rows = list(unique.values())
        truncated |= len(rows) > beam_width
        cheap = sorted(rows, key=cost)[: max(1, beam_width // 2)]
        preferred = sorted(rows, key=rank)[: max(1, beam_width // 2)]
        states = list(
            {
                tuple(
                    sorted(
                        (l["offer"]["signature"], l["quantity"], l["owned"])
                        for l in s[1]
                    )
                ): s
                for s in cheap + preferred
            }.values()
        )

    def amount(row):
        if policy.get("budget_basis") == "delivered" and reserved_locked_cents:
            return None
        v = row["purchase_verification"]
        return (
            v["delivered_total_cents"]
            if policy.get("budget_basis") == "delivered"
            else v["item_subtotal_cents"] + reserved_locked_cents
        )

    def order(row):
        return (
            tuple(-v for v in row["quality"]),
            row["purchase_verification"]["item_subtotal_cents"],
            sum(l["offer"]["order"] for l in row["lines"]),
        )

    inside = [r for r in completed if amount(r) is not None and amount(r) <= budget]
    best = min(inside, key=order) if inside else None
    minimum = (
        min(completed, key=lambda r: r["purchase_verification"]["item_subtotal_cents"])
        if completed
        else None
    )
    if reference_recreation:
        partials = [
            r for r in partials if amount(r) is not None and amount(r) <= budget
        ]
    partial = (
        min(partials, key=lambda r: (-r["defining_covered"], -r["covered"], *order(r)))
        if partials
        else None
    )
    chosen = (
        (best or partial or minimum)
        if reference_recreation
        else (best or minimum or partial)
    )
    chosen = chosen or _row([], {}, required, policy)
    proposals = []
    if policy.get("allow_higher_budget") and policy.get("max_increase_cents", 0) > 0:
        baseline = best or partial
        for row in sorted(
            completed, key=lambda r: (amount(r) is None, amount(r) or 0, *order(r))
        ):
            value = amount(row)
            improvement = (
                (row["covered"], row["quality"])
                > (baseline["covered"], baseline["quality"])
                if baseline
                else True
            )
            if (
                value is not None
                and budget < value <= budget + policy["max_increase_cents"]
                and improvement
            ):
                import hashlib, json

                proposal_id = hashlib.sha256(
                    json.dumps(
                        [budget, value, _summary(row)["purchases"]], sort_keys=True
                    ).encode()
                ).hexdigest()[:24]
                proposals.append(
                    dict(
                        **_summary(row),
                        proposal_id=proposal_id,
                        proposed_budget_cents=value,
                        extra_cents=value - budget,
                        requires_consent=True,
                        improvements=["completes_missing_components"]
                        if not best
                        else [
                            "more_requested_attributes_supported_by_listing_evidence"
                        ],
                    )
                )
                if len(proposals) == 2:
                    break
    options = []
    if best:
        options.append(
            dict(
                kind="closest_within_budget",
                visual_assessment_status="assessed_tentative"
                if all(
                    visual_value(l["product"], required[c]) is not None
                    for l in best["lines"]
                    for c in l["offer"]["coverage"]
                    if not l["owned"]
                )
                else "partial_or_unavailable",
                **_summary(best),
                uses_confirmed_owned=any(l["owned"] for l in best["lines"]),
            )
        )
        if (
            minimum
            and amount(minimum) is not None
            and amount(minimum) <= budget
            and amount(minimum) < amount(best)
        ):
            diffs = []
            for line in minimum["lines"]:
                for cid in line["offer"]["coverage"]:
                    preferred = next(
                        (l for l in best["lines"] if cid in l["offer"]["coverage"]),
                        None,
                    )
                    if (
                        preferred
                        and preferred["product"]["id"] != line["product"]["id"]
                    ):
                        v = line["product"].get("visual", {}).get(cid, {})
                        diffs.append(
                            dict(
                                component_id=cid,
                                product_id=line["product"]["id"],
                                differences=v.get("differences")
                                or [
                                    "Visual fidelity is unassessed or not proven comparable."
                                ],
                            )
                        )
            options.append(
                dict(kind="lower_cost", **_summary(minimum), tradeoffs=diffs)
            )
    selected = {c: l for l in chosen["lines"] for c in l["offer"]["coverage"]}
    for g in groups:
        if not g["included"]:
            continue
        line = selected.get(g["id"])
        if not line and (g["owned"] or g["locked"]) and g.get("selected_id"):
            g["unresolved_user_selection"] = dict(
                selected_id=g["selected_id"],
                selected_purchases=g.get("selected_purchases", []),
            )
        if line:
            g.pop("unresolved_user_selection", None)
        g["selected_id"] = line["product"]["id"] if line else None
        g["selected_purchase_quantity"] = line["quantity"] if line else 0
        g["selected_purchases"] = [
            dict(product_id=l["product"]["id"], quantity=l["quantity"])
            for l in chosen["lines"]
            if g["id"] in l["offer"]["coverage"]
        ]
        if line and all(p["id"] != line["product"]["id"] for p in g["candidates"]):
            g["candidates"].append(line["product"])
    summary = _summary(chosen)
    if reserved_locked_cents:
        summary["match_status"] = "unverified_partial"
        summary["purchase_verification"].update(
            status="incomplete_basket", delivered_total_cents=None
        )
        summary["purchase_verification"]["unknown_fields"].append(
            "unresolved_locked_purchase_verification"
        )
    return dict(
        groups=groups,
        reserved_locked_cents=reserved_locked_cents,
        total_cents=chosen["purchase_verification"]["item_subtotal_cents"]
        if chosen["lines"] or not required
        else None,
        minimum_cents=minimum["purchase_verification"]["item_subtotal_cents"]
        if minimum
        else None,
        feasible=best is not None and bool(required),
        best_complete_option=_summary(best),
        basket_options=options,
        provisional_complete_option=_summary(minimum) if minimum and not best else None,
        optional_budget_alternatives=proposals,
        original_budget_cents=budget,
        budget_changed=False,
        budget_basis=policy.get("budget_basis", "item_subtotal"),
        **{
            k: summary[k]
            for k in [
                "match_status",
                "purchase_verification",
                "missing_components",
                "deviations",
                "unknown_details",
            ]
        },
        purchases=summary["purchases"],
        rejected_candidates=rejected,
        search_bounds=dict(
            strategy="bounded_beam",
            beam_width=beam_width,
            retained_offers=len(offers),
            truncated=truncated,
            minimum_is_proven=not truncated,
        ),
    )


def _fixed_purchase_lines(groups, required):
    fixed_lines = {}
    for g in groups:
        if not g["included"] or not (g["owned"] or g["locked"]):
            continue
        pending = g.get("unresolved_user_selection", {})
        selections = (
            g.get("selected_purchases")
            or pending.get("selected_purchases")
            or [
                dict(
                    product_id=g.get("selected_id") or pending.get("selected_id"),
                    quantity=None,
                )
            ]
        )
        for selection in selections:
            p = next(
                (p for p in g["candidates"] if p["id"] == selection["product_id"]), None
            )
            if not p or not _valid_price(p):
                continue
            cov = p.get("coverage") if p.get("bundle") else {g["id"]: 1}
            cov = {
                c: n
                for c, n in (cov or {}).items()
                if c in required and type(n) is int and n > 0
            }
            if not cov:
                continue
            qty = selection.get("quantity") or max(
                ceil(required[c]["quantity"] / n) for c, n in cov.items()
            )
            fixed_lines[_key(p)] = dict(
                listing_key=_key(p),
                product_id=p["id"],
                new_purchase_cents=0 if g["owned"] else p["price_cents"] * qty,
                coverage=cov,
            )
    return list(fixed_lines.values())


def fixed_purchase_cost(groups):
    required = {g["id"]: g for g in groups if g["included"]}
    return sum(p["new_purchase_cents"] for p in _fixed_purchase_lines(groups, required))


def residual_caps(groups, budget, intent=None, policy=None):
    """Maximum total slot allowance after fixed costs and cheapest remaining coverage.

    Reserves a fraction of each bundle's cost for every unit it explicitly covers.
    This lower bound never double-charges a bundle or pretends equal slot spending.
    """
    from fractions import Fraction

    groups = enrich_groups(groups)
    required, offers, _, _ = _offers(groups, intent or {}, policy or {})
    fixed_lines = _fixed_purchase_lines(groups, required)
    fixed_ids = {p["product_id"] for p in fixed_lines}
    spent = sum(p["new_purchase_cents"] for p in fixed_lines)
    covered = {c for p in fixed_lines for c in p["coverage"]}
    remaining = [g for g in groups if g["included"] and g["id"] not in covered]
    minima = {}
    for g in remaining:
        costs = [
            Fraction(o["product"]["price_cents"], sum(o["coverage"].values()))
            * g["quantity"]
            for o in offers
            if g["id"] in o["coverage"] and o["product"]["id"] not in fixed_ids
        ]
        minima[g["id"]] = min(costs) if costs else Fraction(0)
    return {
        g["id"]: max(
            0,
            budget
            - spent
            - int(
                sum(
                    (
                        v
                        for c, v in minima.items()
                        if c != g["id"] and required[c].get("required", True)
                    ),
                    Fraction(0),
                )
            ),
        )
        for g in remaining
    }
