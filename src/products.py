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
