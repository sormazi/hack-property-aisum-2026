"""Exact bounded combination search; arithmetic is exclusively integer cents."""

from copy import deepcopy


def select(groups, budget, intent=None, policy=None, *, precision_policy=None):
    from .precision import policy_mode, applies
    from .fidelity import requires_check

    if (
        (policy_mode(precision_policy) == "enforce" and any(applies(g) for g in groups))
        or any(requires_check(g) for g in groups)
        or len(groups) > 8
        or any(len(g["candidates"]) > 6 for g in groups)
        or any(
            g.get("_basket_v2")
            or any(p.get("visual") for p in g["candidates"])
            or g.get("quantity", 1) != 1
            or any(p.get("bundle") for p in g["candidates"])
            for g in groups
        )
    ):
        from .basket import solve

        return solve(groups, budget, intent, policy, precision_policy=precision_policy)
    return legacy_select(groups, budget)


def legacy_select(groups, budget):
    groups = deepcopy(groups)
    for g in groups:
        if not g.get("selected_id") and g["candidates"]:
            g["selected_id"] = g["candidates"][0]["id"]
    included = [g for g in groups if g["included"]]
    if not included:
        return dict(groups=groups, total_cents=0, minimum_cents=0, feasible=True)
    choices = []
    for g in included:
        candidates = g["candidates"]
        if g["locked"] or g["owned"]:
            candidates = [p for p in candidates if p["id"] == g["selected_id"]]
        choices.append(candidates)
    if any(not c for c in choices):
        return dict(groups=groups, total_cents=None, minimum_cents=None, feasible=False)
    # At most 8 categories x 6 candidates. Exact search with independent lower bounds.
    costs = [
        [0 if g["owned"] else p["price_cents"] for p in c]
        for g, c in zip(included, choices)
    ]
    suffix = [0] * (len(choices) + 1)
    for i in range(len(choices) - 1, -1, -1):
        suffix[i] = suffix[i + 1] + min(costs[i])
    best, best_rank, minimum, minimum_items = None, float("inf"), float("inf"), None

    def visit(i, total, rank, used, items):
        nonlocal best, best_rank, minimum, minimum_items
        if total + suffix[i] > minimum and (
            total + suffix[i] > budget or rank >= best_rank
        ):
            return
        if i == len(choices):
            if total < minimum:
                minimum, minimum_items = total, list(items)
            if total <= budget and rank < best_rank:
                best, best_rank = list(items), rank
            return
        for j, p in enumerate(choices[i]):
            if p["id"] not in used:
                visit(
                    i + 1, total + costs[i][j], rank + j, used | {p["id"]}, items + [p]
                )

    visit(0, 0, 0, set(), [])
    chosen = best or minimum_items
    if chosen:
        for g, p in zip(included, chosen):
            g["selected_id"] = p["id"]
    total = (
        sum(0 if g["owned"] else p["price_cents"] for g, p in zip(included, chosen))
        if chosen
        else None
    )
    return dict(
        groups=groups,
        total_cents=total,
        minimum_cents=None if minimum == float("inf") else minimum,
        feasible=best is not None,
    )
