"""Provider boundary. AISUM is the only active adapter; no retailer integrations claimed."""

from typing import Protocol
from .eligibility import type_matches, title_conflicts_with_type


class ProductProvider(Protocol):
    name: str

    async def search_text(
        self, query: str, max_price_cents: int | None = None
    ) -> dict: ...
    async def search_image(self, url: str) -> dict: ...


class AisumProvider:
    name = "aisum"

    # Uses the existing authenticated MCP transport and its verified tool schemas.
    def __init__(self, client, caller):
        self.client, self.caller = client, caller

    async def search_image(self, url):
        return await self.caller(
            self.client,
            "search_products_by_image",
            dict(image_url=url, top_k=20, min_score=0.35),
        )

    async def search_text(self, query, max_price_cents=None):
        args = dict(query=query, domain=["fashion", "jewelry_bags", "toys"], top_k=10)
        if max_price_cents is not None:
            args["max_price"] = max_price_cents / 100
        return await self.caller(self.client, "search_products_by_text", args)


ACTIVE_PROVIDERS = {"aisum": AisumProvider}
# Credentials, access and real response validation are prerequisites for registration.
# AliExpress/eBay/Taobao/Temu are intentionally NOT registered or queried.


def attach_coverage(products, groups, slot_id=None):
    out = []
    for p in products:
        p = dict(p)
        bundle = type_matches(p, "costume bundle")
        if bundle:
            coverage = {g["id"]: 1 for g in groups if type_matches(p, g["category"])}
            # A title saying "full costume" without explicit parts proves no coverage.
            if not coverage:
                continue
            p.update(
                bundle=True,
                coverage=coverage,
                coverage_evidence={k: "listing_title_explicit_part" for k in coverage},
            )
        elif slot_id is not None:
            target = next((g for g in groups if g["id"] == slot_id), None)
            if (
                target
                and not type_matches(p, target["category"])
                and not title_conflicts_with_type(p, target["category"])
            ):
                p["query_type_unconfirmed"] = target["category"]
            p.update(
                bundle=False,
                coverage={slot_id: 1},
                coverage_evidence={slot_id: "search_component"},
            )
        else:
            continue
        out.append(p)
    return out


def provider_statuses():
    return [
        dict(
            provider="aisum",
            status="available",
            note="Existing adapter; only per-look search records prove it was searched.",
        ),
        *[
            dict(provider=name, status="pending", dependency=dependency)
            for name, dependency in [
                (
                    "aliexpress",
                    "Approved Affiliate/Open Platform application credentials and verified product API responses",
                ),
                (
                    "ebay",
                    "Approved developer application credentials, OAuth token and verified Browse API responses",
                ),
                (
                    "taobao",
                    "Approved Taobao Open Platform application and product API permission with verified responses",
                ),
                (
                    "temu",
                    "Approved partner product-search API access, credentials and verified responses",
                ),
            ]
        ],
    ]
