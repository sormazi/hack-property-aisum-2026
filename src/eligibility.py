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


def type_matches(product, category):
    e = evidence(product)
    if e["component_type"] is not None:
        # A declared shoulder piece can satisfy generic armor, never vice versa.
        return e["component_type"] == category or (
            category == "armor" and e["component_type"] == "shoulder armor"
        )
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


def assess(product, group, intent=None, policy=None, *, type_checked=False):
    intent = intent or {}
    policy = policy or {}
    e = evidence(product)
    reasons = []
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
    purchase = PurchaseEvidence.model_validate(
        product.get("purchase") or {}
    ).model_dump()
    if not group.get("owned"):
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
