"""Single V2 eligibility decision for shortlist, selection and recovery.

Reuse audited category/identity and precision rules instead of a second interpretation.
Embeddings order pending assessments; they do not supply missing visual evidence.
"""

from ..eligibility import assess, title_conflicts_with_type
from ..precision import component, POLICY_VERSION
from ..fidelity import check
from ..products import web_url

VERSION = "v2-policy-1:" + POLICY_VERSION


def decision(product, group, intent=None, policy=None):
    price = product.get("price_cents")
    if (
        not isinstance(product.get("id"), str)
        or not product["id"]
        or not isinstance(product.get("name"), str)
        or not product.get("name")
        or not product.get("image_url")
        or isinstance(price, bool)
        or not isinstance(price, int)
        or price <= 0
        or product.get("currency", "USD") != "USD"
    ):
        return dict(
            state="contradiction",
            eligible=False,
            shortlist=False,
            reasons=["malformed_listing"],
            differences=[],
        )
    try:
        web_url(product["image_url"])
        web_url(product.get("purchase_url"))
        claims = assess(
            product, group, intent, policy, type_checked=bool(product.get("bundle"))
        )
    except (ValueError, TypeError):
        return dict(
            state="contradiction",
            eligible=False,
            shortlist=False,
            reasons=["invalid_provider_evidence"],
            differences=[],
        )
    reasons = claims["reasons"]
    # Text search's unknown category is pending evidence, not an explicit contradiction.
    if (
        reasons == ["wrong_component_type"]
        and product.get("query_type_unconfirmed") == group["category"]
        and not title_conflicts_with_type(product, group["category"])
    ):
        reasons = []
    if reasons:
        return dict(
            state="contradiction",
            eligible=False,
            shortlist=False,
            reasons=reasons,
            differences=[],
        )
    evidence = component(product, group)
    surface = check(product, group)
    if evidence["status"] == "CONTRADICTION" or surface["status"] == "rejected":
        return dict(
            state="contradiction",
            eligible=False,
            shortlist=False,
            reasons=[evidence["reason"], surface["reason"]],
            differences=evidence.get("critical_conflicts", []),
        )
    if evidence["status"] == "MATCH" and surface["reason"] is None:
        # Type and color alone cannot demonstrate a useful recreation. Require
        # some observed shape/construction/detail correspondence, without inventing
        # hidden requirements or demanding universally complete evidence.
        judgment = product.get("visual", {}).get(group["id"], {})
        axes = judgment.get("axes", {})
        shape_supported = any(
            axes.get(k) == "similar"
            for k in (
                "silhouette_fit",
                "pattern_texture_hardware",
                "distinctive_details",
            )
        )
        if axes.get("type_structure") != "similar" or not shape_supported:
            return dict(
                state="unverified",
                eligible=False,
                shortlist=True,
                reasons=["only_generic_type_color_correspondence"],
                differences=[],
                unknowns=evidence.get("unknowns", []),
            )
        return dict(
            state="supported_alternative",
            eligible=True,
            shortlist=True,
            match_kind=evidence.get("match_kind", "close_alternative"),
            reasons=[],
            differences=evidence.get("minor_differences", []),
            unknowns=evidence.get("unknowns", []),
        )
    return dict(
        state="unverified",
        eligible=False,
        shortlist=True,
        reasons=[evidence["reason"], surface["reason"]],
        differences=[],
    )
