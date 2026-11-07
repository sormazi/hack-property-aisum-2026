"""Private look mutations and intentionally narrow public share snapshots."""

from copy import deepcopy
from fastapi import HTTPException
from .selection import select
from .products import CATEGORIES, cents


def owned(data, uid):
    if not data or data.get("uid") != uid:
        raise HTTPException(404, "Not found")
    return data


def apply_patch(look, req, uid):
    look = deepcopy(owned(look, uid))
    if req.revision != look["revision"]:
        raise HTTPException(409, "This look changed. Reopen it and try again.")
    if req.name is not None:
        look["name"] = req.name
    if req.budget is not None:
        look["budget_cents"] = cents(req.budget)
    groups = {g["id"]: g for g in look["groups"]}
    for edit in req.groups:
        if edit.id not in groups:
            raise HTTPException(422, "Unknown category")
        g = groups[edit.id]
        if edit.category is not None:
            if edit.category not in CATEGORIES:
                raise HTTPException(422, "Unknown fashion category")
            g["category"] = edit.category
            g["label"] = edit.category
        if edit.included is not None:
            g["included"] = edit.included
        if edit.locked is not None:
            g["locked"] = edit.locked
        if edit.owned is not None:
            g["owned"] = edit.owned
        if edit.selected_id is not None:
            if g["locked"] and edit.selected_id != g["selected_id"]:
                raise HTTPException(409, "Unlock this piece before replacing it")
            if edit.selected_id not in {p["id"] for p in g["candidates"]}:
                raise HTTPException(422, "Unknown product")
            g["selected_id"] = edit.selected_id
    # A swap pins every current selection for validation; never replace a second piece silently.
    is_swap = any(e.selected_id is not None for e in req.groups)
    original_flags = {g["id"]: g["locked"] for g in look["groups"]}
    if is_swap:
        for g in look["groups"]:
            g["locked"] = True
    # Prefer the user's existing choices on every edit. The original shortlist order
    # is restored afterward, so toggling owned/locked or saving a name never undoes a swap.
    original_candidates = {g["id"]: g["candidates"] for g in look["groups"]}
    for g in look["groups"]:
        g["candidates"] = sorted(
            g["candidates"], key=lambda p: p["id"] != g["selected_id"]
        )
    result = select(look["groups"], look["budget_cents"])
    for g in result["groups"]:
        g["candidates"] = original_candidates[g["id"]]
    if is_swap:
        if not result["feasible"]:
            raise HTTPException(
                409,
                "That replacement exceeds the budget or duplicates another piece. Mark an item owned, exclude a category, or raise the budget.",
            )
        for g in result["groups"]:
            g["locked"] = original_flags[g["id"]]
    look.update(result)
    look["revision"] += 1
    return look


def public_snapshot(look):
    pieces = []
    for g in look["groups"]:
        if not g["included"]:
            continue
        p = next((p for p in g["candidates"] if p["id"] == g["selected_id"]), None)
        if p:
            pieces.append(
                dict(
                    category=g["category"],
                    product={
                        k: p[k]
                        for k in [
                            "id",
                            "name",
                            "price_cents",
                            "currency",
                            "image_url",
                            "purchase_url",
                        ]
                    },
                )
            )
    return dict(
        name=look["name"],
        currency="USD",
        pieces=pieces,
        listed_total_cents=sum(v["product"]["price_cents"] for v in pieces),
    )
