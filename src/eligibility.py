"""Conservative listing evidence and deterministic eligibility, before ranking."""

import re
from .components import ATTRIBUTE_KEYS, PurchaseEvidence
from .products import category_match

TYPE_PATTERNS = {
    "wig": r"\b(wig|wigs|hairpiece)\b",
    "armor": r"\b(armor|armour|cuirass|breastplate|pauldrons?|vambraces?)\b",
    "shoulder armor": r"\b(pauldrons?|shoulder (?:armor|armour|guards?))\b",
    "helmet": r"\b(helmet|helm|headpiece)\b",
    "prop": r"\b(prop|replica|cosplay (?:sword|staff|wand|shield)|foam (?:sword|shield))\b",
    "accessory": r"\b(accessor(?:y|ies)|belt|brooch|gloves?|necklace|pendant|earrings?|bracelet|ring|scarf|tie)\b",
    "costume bundle": r"\b(costume|cosplay)\b.*\b(set|bundle|suit|complete)\b",
}
# Attributable title claims, not visual identification. Unknown names remain unknown.
CHARACTERS = {
    "naruto": ["naruto", "uzumaki"],
    "hatsune miku": ["hatsune miku", "miku"],
    "haikyu": ["karasuno", "haikyu", "hinata shoyo"],
    "luffy": ["luffy", "monkey d. luffy"],
    "sasuke": ["sasuke"],
    "sakura": ["sakura haruno"],
    "goku": ["goku"],
}
VERSIONS = {
    "shippuden": ["shippuden"],
    "boruto": ["boruto"],
    "classic": ["classic", "part 1"],
}
COLORS = [
    "turquoise",
    "teal",
    "pink",
    "blue",
    "black",
    "white",
    "red",
    "burgundy",
    "orange",
    "yellow",
    "green",
    "purple",
    "silver",
    "gold",
    "brown",
    "beige",
]


def canonical(value, aliases):
    text = (value or "").strip().casefold()
    for name, words in aliases.items():
        if text == name or text in words:
            return name
    return text


def evidence(product):
    """Existing adapters may supply claims. AISUM claims are derived only from titles."""
    title = product.get("name", "").casefold()
    e = dict(product.get("evidence") or {})
    for key, aliases in [("character", CHARACTERS), ("version", VERSIONS)]:
        if key not in e:
            hits = [
                name
                for name, words in aliases.items()
                if any(re.search(r"\b" + re.escape(w) + r"\b", title) for w in words)
            ]
            e[key] = hits[0] if len(hits) == 1 else None
    attrs = {key: None for key in ATTRIBUTE_KEYS}
    attrs.update(e.get("attributes") or {})
    if attrs["color"] is None:
        hits = [c for c in COLORS if re.search(r"\b" + c + r"\b", title)]
        if len(hits) == 1:
            attrs["color"] = hits[0]
    e["attributes"] = attrs
    e.setdefault("component_type", None)
    e.setdefault("provenance", "listing_title")
    return e


# Detection labels describe the reference region, not every retrieved listing.
# Keep unknown titles usable, but reject affirmative incompatible product types.
FASHION_FAMILIES = {
    "upper": [
        "top",
        "t-shirt",
        "shirt",
        "blouse",
        "tank top",
        "jacket",
        "coat",
        "cape",
        "cardigan",
        "sweater",
        "sweatshirt",
        "vest",
    ],
    "lower": ["pants", "shorts", "skirt", "leggings", "tights"],
    "whole": ["dress", "jumpsuit", "tracksuit", "swimsuit"],
    "footwear": ["shoe", "sock"],
    "bags": ["bag", "wallet"],
    "jewelry": [
        "necklace",
        "earring",
        "bracelet",
        "ring",
        "pendant",
        "brooch",
        "watch",
    ],
    "headwear": ["hat", "headband", "hair accessory", "glasses"],
}


def title_conflicts_with_type(product, category):
    # A layered model photo does not establish that the visible inner shirt is
    # sold by an explicitly outerwear listing. Sparse/unknown titles remain usable.
    if category in {
        "shirt",
        "t-shirt",
        "top",
        "tank top",
        "blouse",
    } and not product.get("bundle"):
        if not category_match(product, category) and any(
            category_match(product, other) for other in {"jacket", "coat", "cardigan"}
        ):
            return True
        import re

        if not category_match(product, category) and re.search(
            r"\bblazers?\b", product.get("name", ""), re.I
        ):
            return True
    # An image detector's ring label must not override an affirmative earring title.
    # Necklace/pendant intentionally share a family; unknown titles remain usable.
    jewelry = {
        "ring",
        "earring",
        "bracelet",
        "anklet",
        "necklace",
        "pendant",
        "brooch",
        "watch",
        "cufflink",
    }
    if category in jewelry and not category_match(product, category):
        compatible = (
            {"necklace", "pendant"}
            if category in {"necklace", "pendant"}
            else {category}
        )
        if any(category_match(product, other) for other in jewelry - compatible):
            return True
    family = next(
        (name for name, types in FASHION_FAMILIES.items() if category in types), None
    )
    if family is None or category_match(product, category):
        return False
    return any(
        category_match(product, other)
        for name, types in FASHION_FAMILIES.items()
        if name != family
        for other in types
    )


def type_matches(product, category):
    if title_conflicts_with_type(product, category):
        return False
    e = evidence(product)
    if e["component_type"] is not None:
        # A declared shoulder piece can satisfy generic armor, never vice versa.
        return e["component_type"] == category or (
            category == "armor" and e["component_type"] == "shoulder armor"
        )
    # Actual candidate-image type observations can resolve a sparse title. They
    # never override an affirmative conflicting listing or declared component type.
    from .visual import VERSION

    for v in product.get("visual", {}).values():
        observed = (v.get("precision") or {}).get("candidate", {})
        if (
            v.get("version") == VERSION
            and v.get("provenance") == "actual_image_region_comparison"
            and v.get("image_url") == product.get("image_url")
            and v.get("variant_id") == product.get("variant_id")
            and v.get("foreground_isolated")
            and observed.get("visibility") in {"adequate", "partial"}
            and (
                category_match({"name": observed.get("garment_type") or ""}, category)
                or (
                    category == "top"
                    and any(
                        category_match(
                            {"name": observed.get("garment_type") or ""}, inner
                        )
                        for inner in ("shirt", "t-shirt", "blouse", "tank top")
                    )
                )
            )
        ):
            return True
    if category in TYPE_PATTERNS:
        title = product["name"]
        if category in ["armor", "shoulder armor", "helmet"] and re.search(
            r"\b(sword|wand|staff|wig|liner)\b", title, re.I
        ):
            return False
        if category == "wig" and re.search(
            r"\b(wig cap|wig stand|wig brush|wig holder)\b", title, re.I
        ):
            return False
        return bool(re.search(TYPE_PATTERNS[category], title, re.I))
    # AISUM image detection is category evidence for legacy fashion, not identity.
    if (
        product.get("source") == "image"
        and product.get("detected_category") == category
    ):
        return True
    return category_match(product, category)


def observed_construction_conflicts(product, group):
    """Reject explicit listing conflicts, never infer absent/hidden construction."""
    if (
        not group.get("reference_match_required")
        or group.get("reference_provenance") != "image_model_observation"
        or not group.get("crop")
        or group.get("category")
        not in {"sweater", "cardigan", "top", "shirt", "t-shirt", "blouse", "tank top"}
        or product.get("bundle")
    ):
        return []
    shape = (group.get("reference_features", {}).get("shape") or "").lower()
    uncertainty = " ".join(group.get("reference_uncertainties", [])).lower()
    title = product.get("name", "").lower()
    reasons = []
    high = (
        r"high[- ]neck|turtle[- ]?neck|mock[- ]neck|stand(?:ing)? collar|funnel[- ]neck"
    )
    if re.search(high, shape) and not re.search(r"neck|collar", uncertainty):
        if re.search(
            r"\b(?:off[- ]shoulder|slash neck|boat neck|v[- ]neck|crew[- ]?neck|scoop neck)\b",
            title,
        ) and not re.search(high, title):
            reasons.append("reference_neckline_conflict")
    # A zip/placket observation is explicitly ambiguous; do not turn it into a veto.
    if (
        re.search(r"zip(?:per)?", shape)
        and not re.search(r"placket|button|uncertain|\bor\b|zip|closure", uncertainty)
        and not re.search(r"placket|\bor\b", shape)
    ):
        if re.search(
            r"button[- ]?(?:up|front|down|through)|front button", title
        ) and not re.search(r"zip", title):
            reasons.append("reference_front_closure_conflict")
    return reasons


def reference_title_support(product, group):
    """Shortlist evidence count only. Never accepts a product or scores its image."""
    features = group.get("reference_features", {})
    observed = " ".join(
        str(features.get(k) or "") for k in ("color", "shape", "pattern", "proportions")
    ).lower()
    title = product.get("name", "").lower()
    pairs = [
        (
            r"high[- ]neck|turtle[- ]?neck|mock[- ]neck|funnel[- ]neck",
            r"high[- ]neck|turtle[- ]?neck|mock[- ]neck|funnel[- ]neck",
        ),
        (r"cropped|crop\b|above (?:the )?(?:waist|navel)", r"cropped|crop\b"),
        (r"ribbing|ribbed|rib[- ]knit", r"ribbing|ribbed|rib[- ]knit"),
        (r"long[- ]sleeve", r"long[- ]sleeve"),
        (r"zip", r"zip"),
        (r"pleat", r"pleat"),
    ]
    return sum(bool(re.search(a, observed) and re.search(b, title)) for a, b in pairs)


def assess(product, group, intent=None, policy=None, *, type_checked=False):
    intent = intent or {}
    policy = policy or {}
    e = evidence(product)
    reasons = observed_construction_conflicts(product, group)
    if re.search(
        r"\b(?:extra|shipping|postage|customi[sz]ation)\s+fee\b|\b(?:price difference|deposit only)\b",
        product.get("name", ""),
        re.I,
    ):
        reasons.append("non_product_fee_listing")
    unknown = []
    deviations = []
    matched = []
    if not type_checked and not type_matches(product, group["category"]):
        reasons.append("wrong_component_type")
    if group.get("subtype"):
        subtype = e.get("component_subtype")
        if (
            subtype is None
            and group["subtype"].casefold() in product["name"].casefold()
        ):
            subtype = group["subtype"]
        if subtype is None:
            reasons.append("component_subtype_unconfirmed")
        elif subtype.casefold() != group["subtype"].casefold():
            reasons.append("wrong_component_subtype")
    expected = {**group.get("attributes", {})}
    if intent.get("confirmed"):
        for key, aliases in [("character", CHARACTERS), ("version", VERSIONS)]:
            desired = intent.get(key)
            actual = e.get(key)
            if (
                desired
                and actual
                and canonical(desired, aliases) != canonical(actual, aliases)
            ):
                reasons.append("conflicting_" + key)
            expected[key] = desired
    for key, desired in expected.items():
        if desired is None:
            continue
        actual = (
            e.get(key) if key in ["character", "version"] else e["attributes"].get(key)
        )
        if (
            actual is None
            and key in ATTRIBUTE_KEYS
            and re.search(
                r"(?<!\w)" + re.escape(str(desired)) + r"(?!\w)", product["name"], re.I
            )
            and not re.search(
                r"\b(?:not|without)\s+" + re.escape(str(desired)), product["name"], re.I
            )
        ):
            actual = desired
            e["attributes"][key] = desired
        same = (
            actual is not None
            and str(actual).strip().casefold() == str(desired).strip().casefold()
        )
        if key in ["character", "version"] and actual is not None:
            aliases = CHARACTERS if key == "character" else VERSIONS
            same = canonical(actual, aliases) == canonical(desired, aliases)
        if same:
            matched.append(key)
        elif actual is None:
            unknown.append(key)
        else:
            deviations.append(dict(attribute=key, requested=desired, found=actual))
        if key in group.get("must_match", []) and not same:
            reasons.append(
                "must_match_unconfirmed:" + key
                if actual is None
                else "must_match_conflict:" + key
            )
    for key in group.get("must_match", []):
        if key in ["character", "version"] and not expected.get(key):
            reasons.append("must_match_unconfirmed:" + key)
    # These are listing-title claims compared with tentative reference observations,
    # never a visual similarity score or identity verification.
    features = group.get("reference_features", {})
    title = product.get("name", "").lower()
    patterns = {
        "color": {c: r"\b" + re.escape(c) + r"\b" for c in COLORS},
    }
    if group["category"] == "bag":
        patterns.update(
            {
                "strap_style": {
                    "shoulder": r"\b(shoulder|underarm)\b",
                    "backpack": r"\bbackpack\b",
                    "handheld": r"\b(clutch|handheld)\b",
                },
                "proportions": {
                    "small": r"\b(small|mini|compact)\b",
                    "large": r"\b(large|oversized|large capacity)\b",
                },
                "shape": {
                    "tote": r"\btote\b",
                    "crescent": r"\b(crescent|half.moon)\b",
                    "bucket": r"\bbucket\b",
                },
            }
        )
    for key, vocabulary in patterns.items():
        desired = features.get(key)
        if not desired or (key == "color" and expected.get("color")):
            continue
        reference = [k for k, p in vocabulary.items() if re.search(p, desired, re.I)]
        claims = [
            k
            for k, p in vocabulary.items()
            if re.search(p, title)
            and not re.search(r"\b(?:not|without)\s+" + re.escape(k), title)
        ]
        attribute = "reference_" + key
        if len(reference) != 1:
            unknown.append(attribute)
        elif reference[0] in claims and len(claims) == 1:
            matched.append(attribute)
        elif len(claims) == 1:
            deviations.append(
                dict(attribute=attribute, requested=desired, found=claims[0])
            )
        else:
            unknown.append(attribute)
    purchase = PurchaseEvidence.model_validate(
        product.get("purchase") or {}
    ).model_dump()
    if not group.get("owned"):
        if purchase["stock_available"] is False:
            reasons.append("out_of_stock")
        if purchase["ships_us"] is False:
            reasons.append("no_us_delivery")
        if policy.get("requested_size") and purchase["size_available"] is False:
            reasons.append("size_unavailable")
        if (
            policy.get("requested_size")
            and purchase["size"]
            and purchase["size"] != policy["requested_size"]
        ):
            reasons.append("conflicting_size")
        if policy.get("deadline"):
            if purchase["arrives_by"] and purchase["arrives_by"] > policy["deadline"]:
                reasons.append("arrives_after_deadline")
            elif not purchase["arrives_by"]:
                unknown.append("delivery_deadline")
    return dict(
        eligible=not reasons,
        reasons=reasons,
        unknown=unknown,
        deviations=deviations,
        matched_attributes=matched,
        evidence=e,
        purchase=purchase,
    )
