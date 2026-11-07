"""AISUM product validation. All catalog prices are USD per the tool contract."""

from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
import math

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
            price = cents(p["product_price"])
            if key in seen:
                continue
            seen.add(key)
            score = p.get("score", 0)
            if not isinstance(score, (float, int)) or not math.isfinite(score):
                score = 0
            out.append(
                dict(
                    id=key,
                    name=name[:700],
                    price_cents=price,
                    currency="USD",
                    image_url=image,
                    purchase_url=link,
                    score=max(0, min(1, score)),
                    source="image",
                )
            )
        except (KeyError, ValueError, TypeError):
            continue
    return out


def detections(payload):
    groups = []
    for i, d in enumerate(payload.get("detections", [])[:8]):
        category = str(d.get("item") or "unknown")[:40]
        groups.append(
            dict(
                id=str(i),
                category=category,
                label=str(d.get("item_detail") or category)[:160],
                included=True,
                locked=False,
                owned=False,
                selected_id=None,
                candidates=normalize(d.get("products", []))[:6],
            )
        )
    return groups
