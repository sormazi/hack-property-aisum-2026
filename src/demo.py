"""DEMO FIXTURE: one hardcoded reference photo for the hackathon demo.

This is intentionally NOT the general search. When an uploaded or linked reference
image matches the demo photo's perceptual fingerprint, the search stage returns
these four hand-picked, human-reviewed AISUM listings instead of running image
inventory, retrieval and model comparison. Every other photo takes the normal
path. Remove this module and its one call in jobs.advance to retire the demo.

Picks (reviewed against the photo, listed prices at capture time):
- tee: white crew tee with a red graphic (scooter motif, small black text; the
  reference graphic is red hair clips, which the catalog did not have)
- jeans: dark-wash wide-leg baggy jeans (close)
- bag: burgundy faux-suede hobo shoulder bag (close)
- bracelets: silver bangle set (chunkier than the reference's thin bangles)
"""

import io

import httpx
from PIL import Image

from .components import enrich_groups

DEMO_FINGERPRINT = 0xf1fff9ff79ffc1ffc0fff231f732e4bce298e9cdc849ce0e8e978e83da030e11
MAX_DISTANCE = 24  # re-encoded/resized copies measured at 0-1 bits; other photos ~130

PIECES = [
    {
        "category": "t-shirt",
        "label": "White tee with red graphic",
        "product": {
            "id": "1555_sz260430224498189463959",
            "name": "1pc Women' Red Scooter Rome Print White TShirt Crew Neck Casual Cotton Tee Medium Stretch Knit Fabric Regular Fit For Female Ladies For //",
            "price_cents": 598,
            "currency": "USD",
            "image_url": "https://img.ltwebstatic.com/v4/j/spmp/2026/04/30/80/177756027514d1af7f16908767b5e94a82dcea8eec_square_thumbnail_405x552.jpg",
            "purchase_url": "https://us.shein.com/1pc-Women-Red-Scooter-Rome-Print-White-TShirt-Crew-Neck-Casual-Cotton-Tee-Medium-Stretch-Knit-Fabric-Regular-Fit-For-Female-Ladies-For--p-458251314-cat-1738.html?&feed_tp=LMTT&network={network}&keyword={keyword}",
            "provider": "aisum",
            "listing_id": "1555_sz260430224498189463959",
            "seller": None,
            "variant_id": None,
            "source": "demo_fixture"
        }
    },
    {
        "category": "pants",
        "label": "Baggy dark-wash wide-leg jeans",
        "product": {
            "id": "1555_sz260824183871660698796",
            "name": "Women Dark Wash Wide Leg Jeans Mid Rise Non Stretch Loose Fit Baggy Denim Pants Casual Streetwear Long Trousers With Pockets For Ladies",
            "price_cents": 1158,
            "currency": "USD",
            "image_url": "https://img.ltwebstatic.com/v4/j/spmp/2026/08/24/55/1787567901f62cfb087362fb4dff991c449c6afeaf_thumbnail_405x552.jpg",
            "purchase_url": "https://us.shein.com/Women-Dark-Wash-Wide-Leg-Jeans-Mid-Rise-Non-Stretch-Loose-Fit-Baggy-Denim-Pants-Casual-Streetwear-Long-Trousers-With-Pockets-For-Ladies-p-560506073-cat-1934.html?&feed_tp=LMTT&network={network}&keyword={keyword}",
            "provider": "aisum",
            "listing_id": "1555_sz260824183871660698796",
            "seller": None,
            "variant_id": None,
            "source": "demo_fixture"
        }
    },
    {
        "category": "bag",
        "label": "Burgundy suede shoulder bag",
        "product": {
            "id": "1505_B0HK7P9WMD",
            "name": "Slouchy Faux Suede Hobo Bags for Women Burgundy Shoulder Purse",
            "price_cents": 3900,
            "currency": "USD",
            "image_url": "https://m.media-amazon.com/images/I/61cXwq8Yw7L._AC_UL320_.jpg",
            "purchase_url": "https://www.amazon.com/dp/B0HK7P9WMD?tag=aedi05-20",
            "provider": "aisum",
            "listing_id": "1505_B0HK7P9WMD",
            "seller": None,
            "variant_id": None,
            "source": "demo_fixture"
        }
    },
    {
        "category": "bracelet",
        "label": "Silver bangle bracelets",
        "product": {
            "id": "1555_sj260629123268856758711",
            "name": "6/4pcs Vintage Casual Style Women's Silver Color Bangle Bracelet Set",
            "price_cents": 370,
            "currency": "USD",
            "image_url": "https://img.ltwebstatic.com/v4/j/spmp/2026/10/27/4d/179306707041798ce8c2ae51bb48842f5c5e9752e8_square_thumbnail_405x552.jpg",
            "purchase_url": "https://us.shein.com/6-4pcs-Vintage-Casual-Style-Women-s-Silver-Color-Bangle-Bracelet-Set-p-539998717-cat-4198.html?&feed_tp=LMTT&network={network}&keyword={keyword}",
            "provider": "aisum",
            "listing_id": "1555_sj260629123268856758711",
            "seller": None,
            "variant_id": None,
            "source": "demo_fixture"
        }
    }
]


def fingerprint(data):
    """256-bit difference hash; stable under re-encoding and resizing."""
    img = Image.open(io.BytesIO(data)).convert("L").resize((17, 16), Image.LANCZOS)
    px = img.tobytes()
    bits = 0
    for y in range(16):
        for x in range(16):
            bits = (bits << 1) | (1 if px[y * 17 + x] > px[y * 17 + x + 1] else 0)
    return bits


def is_demo_image(data):
    try:
        return bin(fingerprint(data) ^ DEMO_FINGERPRINT).count("1") <= MAX_DISTANCE
    except Exception:
        return False


async def matches(url):
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            return is_demo_image(response.content)
    except Exception:
        return False


def groups():
    out = []
    for i, piece in enumerate(PIECES):
        product = dict(
            piece["product"],
            evidence=dict(
                component_type=piece["category"],
                character=None,
                version=None,
                attributes={},
                provenance="demo_fixture_reviewed_listing",
            ),
        )
        out.append(
            dict(
                id=f"demo_{i}",
                category=piece["category"],
                label=piece["label"],
                candidates=[product],
                included=True,
                locked=False,
                owned=False,
                required=True,
                selected_id=product["id"],
                # Picks were reviewed by a person, not by the image gate; marking
                # them as model-detected would make the gate abstain for lack of
                # image evidence.
                reference_provenance="demo_fixture",
            )
        )
    return enrich_groups(out)
