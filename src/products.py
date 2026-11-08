"""AISUM product validation. All catalog prices are USD per the tool contract."""

from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
import math
import time

CATEGORIES = "t-shirt,shirt,blouse,top,tank top,dress,skirt,pants,shorts,leggings,tights,jumpsuit,jacket,coat,cape,cardigan,sweater,sweatshirt,vest,tracksuit,swimsuit,rashguard,sports bra,shoe,sock,bag,wallet,necklace,earring,bracelet,ring,anklet,pendant,brooch,watch,cufflink,hat,headband,hair accessory,glasses,scarf,belt,glove,tie,keyring".split(
    ","
)


def cents(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("Missing or invalid price")
    try:
        d = Decimal(str(value))
        if (
            not d.is_finite()
            or d < 0
            or d > 100000
            or d * 100 != (d * 100).to_integral_value()
        ):
            raise ValueError(
                "Price must be a finite, non-negative USD amount with at most two decimals"
            )
        return int(d * 100)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid or ambiguous price")


def web_url(value):
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("Invalid URL")
    u = urlsplit(value)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise ValueError("Use an HTTPS URL without embedded credentials")
    return value


def normalize(products):
    out, seen = [], set()
    for p in products[:50]:
        try:
            key, name = p["p_key"], p["product_name"]
            if (
                not isinstance(key, str)
                or not key
                or len(key) > 250
                or not isinstance(name, str)
                or not name
            ):
                continue
            link, image = web_url(p["click_url"]), web_url(p["img_url"])
            if p.get("currency", "USD") != "USD":
                continue  # No implicit FX conversion or currency relabelling.
            price = cents(p["product_price"])
            if price == 0:
                continue  # A zero catalog price is not a verified free purchasable item.
            if key in seen:
                continue
            seen.add(key)
            score = p.get("score")
            if (
                isinstance(score, bool)
                or not isinstance(score, (float, int))
                or not math.isfinite(score)
            ):
                score = None
            out.append(
                dict(
                    id=key,
                    name=name[:700],
                    price_cents=price,
                    currency="USD",
                    image_url=image,
                    purchase_url=link,
                    score=max(0, min(1, score)) if score is not None else None,
                    provider="aisum",
                    listing_id=key,
                    price_observed_at=time.time(),
                    price_timestamp_basis="provider_response_received",
                    variant_id=None,
                    seller=None,
                    source="image",
                )
            )
        except (KeyError, ValueError, TypeError):
            continue
    return out


def detections(payload):
    groups = []
    for i, d in enumerate(payload.get("detections", [])[:16]):
        category = str(d.get("item") or "unknown")[:40]
        box = d.get("box")
        if not (
            isinstance(box, list)
            and len(box) == 4
            and all(
                isinstance(v, (float, int))
                and not isinstance(v, bool)
                and math.isfinite(v)
                and 0 <= v <= 1
                for v in box
            )
            and box[0] < box[2]
            and box[1] < box[3]
        ):
            box = None
        groups.append(
            dict(
                id=str(i),
                category=category,
                label=str(d.get("item_detail") or category)[:160],
                crop=box,
                included=True,
                locked=False,
                owned=False,
                selected_id=None,
                candidates=[
                    {**p, "detected_category": category}
                    for p in normalize(d.get("products", []))[:6]
                ],
            )
        )
    return groups


# The image tool can return more than one person's clothes, background items, or
# several detections of one category. Keep the main outfit categories first and,
# within each category, the detection whose products scored highest.
_MAIN_PRIORITY = {
    **{c: 100 for c in ("dress", "jumpsuit", "tracksuit", "swimsuit")},
    **{
        c: 95
        for c in (
            "t-shirt",
            "shirt",
            "blouse",
            "top",
            "tank top",
            "sweater",
            "sweatshirt",
            "cardigan",
            "vest",
            "sports bra",
            "rashguard",
        )
    },
    **{c: 90 for c in ("pants", "shorts", "skirt", "leggings", "tights")},
    "shoe": 85,
    **{c: 80 for c in ("jacket", "coat", "cape")},
    **{c: 75 for c in ("hat", "headband", "hair accessory")},
    "glasses": 70,
    "sock": 65,
    **{
        c: 20
        for c in (
            "bag",
            "wallet",
            "necklace",
            "earring",
            "bracelet",
            "ring",
            "anklet",
            "pendant",
            "brooch",
            "watch",
            "cufflink",
            "scarf",
            "belt",
            "glove",
            "tie",
            "keyring",
        )
    },
}


def _priority(category):
    return _MAIN_PRIORITY.get(str(category or "").strip().lower(), 10)


def _best_product_score(detection):
    best = 0.0
    products = detection.get("products")
    if not isinstance(products, list):
        return best
    for p in products:
        if not isinstance(p, dict):
            continue
        try:
            score = float(p.get("score", 0))
        except (TypeError, ValueError):
            continue
        if math.isfinite(score):
            best = max(best, max(0.0, min(1.0, score)))
    return best


def _box_area(box):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return 0.0
    try:
        x1, y1, x2, y2 = (float(v) for v in box)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def main_detections(payload, limit=8):
    """At most `limit` detections: one per category, main outfit items first,
    then the highest product score. Accessories fill leftover slots only."""
    rows = payload.get("detections") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    best = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        category = str(row.get("item") or "unknown").strip().lower() or "unknown"
        rank = (_best_product_score(row), _box_area(row.get("box")))
        if category not in best or rank > best[category][0]:
            best[category] = (rank, row)
    ranked = sorted(
        best.values(),
        key=lambda pair: (
            1 if _priority(pair[1].get("item")) >= 60 else 0,
            pair[0][0],
            _priority(pair[1].get("item")),
            pair[0][1],
        ),
        reverse=True,
    )
    return [row for _, row in ranked[:limit]]


# Text search returns no category field. Conservatively require an item-type word
# in the returned name before putting it into a required outfit slot.
_CATEGORY_WORDS = {
    "coat": r"\b(coat|trench|overcoat|parka)\b",
    "jacket": r"\b(jacket|blazer|coat|trench|windbreaker)\b",
    "shoe": r"\b(shoe|shoes|boot|boots|booties|sneaker|sneakers|sandal|sandals|heel|heels|loafer|loafers|slipper|slippers|pump|pumps)\b",
    "shirt": r"\b(shirt|blouse|button.down)\b",
    "top": r"\b(top|tops|shirt|blouse|tank)\b",
    "t-shirt": r"\b(t.shirt|tee)\b",
    "tank top": r"\b(tank|camisole)\b",
    "pants": r"\b(pants|trouser|trousers|jeans|chinos|slacks)\b",
    "bag": r"\b(bag|handbag|purse|tote|clutch|backpack)\b",
    "glasses": r"\b(glasses|sunglasses|eyewear)\b",
    "necklace": r"\b(necklace|pendant|choker)\b",
    "earring": r"\b(earring|earrings)\b",
    "hat": r"\b(hat|cap|beanie|fedora|beret)\b",
}


def category_match(product, category):
    import re

    name = product["name"]
    if category == "shoe" and re.search(
        r"\b(bags?|duffel|backpack|racks?|storage|organizer|shoelaces?|laces?|charms?|socks?|polish|insoles?|inserts?|protectors?)\b",
        name,
        flags=re.IGNORECASE,
    ):
        return False
    if category in (
        "coat",
        "jacket",
        "shirt",
        "top",
        "pants",
        "skirt",
        "dress",
    ) and re.search(
        r"\b(hangers?|racks?|organizers?|covers?|garment bags?)\b",
        name,
        flags=re.IGNORECASE,
    ):
        return False
    pattern = _CATEGORY_WORDS.get(category, r"\b" + re.escape(category) + r"s?\b")
    return bool(re.search(pattern, name, flags=re.IGNORECASE))
