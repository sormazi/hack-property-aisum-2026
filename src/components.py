"""Versioned component requests and evidence. Missing facts stay unknown (None)."""

from copy import deepcopy
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .products import CATEGORIES

COSTUME_TYPES = [
    "wig",
    "armor",
    "shoulder armor",
    "helmet",
    "prop",
    "accessory",
    "costume bundle",
]
COMPONENT_TYPES = CATEGORIES + COSTUME_TYPES + ["unknown"]
ATTRIBUTE_KEYS = [
    "color",
    "color_placement",
    "silhouette",
    "pattern",
    "emblem",
    "material_appearance",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CharacterIntent(StrictModel):
    character: str | None = Field(default=None, min_length=1, max_length=100)
    version: str | None = Field(default=None, min_length=1, max_length=100)
    confirmed: bool = False

    @model_validator(mode="after")
    def confirmation(self):
        if self.confirmed and not self.character:
            raise ValueError(
                "Confirm a character name, or leave character details unknown"
            )
        return self


class ComponentSpec(StrictModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    category: str
    label: str = Field(default="", max_length=160)
    subtype: str | None = Field(default=None, max_length=60)
    quantity: int = Field(default=1, ge=1, le=10, strict=True)
    unit: Literal["item", "pair", "set"] = "item"
    importance: int = Field(default=1, ge=1, le=5, strict=True)
    required: bool = True
    crop: list[Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]] | None = Field(
        default=None, min_length=4, max_length=4
    )
    pair_source_ids: list[str] = Field(default_factory=list, max_length=2)
    attributes: dict[str, str | None] = Field(default_factory=dict, max_length=6)
    must_match: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def attributes_and_type(self):
        if self.category not in COMPONENT_TYPES:
            raise ValueError("Unsupported component type")
        if set(self.attributes) - set(ATTRIBUTE_KEYS):
            raise ValueError("Unsupported attribute")
        if set(self.must_match) - set(ATTRIBUTE_KEYS + ["character", "version"]):
            raise ValueError("Unsupported must-match attribute")
        for key, value in self.attributes.items():
            if value is not None and (not value.strip() or len(value) > 100):
                raise ValueError(
                    "Attribute values must be short, non-empty descriptions or null"
                )
        if any(
            key in ATTRIBUTE_KEYS and not self.attributes.get(key)
            for key in self.must_match
        ):
            raise ValueError("A must-match attribute requires a known requested value")
        if self.crop and not (
            self.crop[0] < self.crop[2] and self.crop[1] < self.crop[3]
        ):
            raise ValueError("Invalid crop coordinates")
        self.attributes = {key: self.attributes.get(key) for key in ATTRIBUTE_KEYS}
        self.must_match = list(dict.fromkeys(self.must_match))
        return self


class SearchPolicy(StrictModel):
    allow_higher_budget: bool = False
    max_increase_cents: int = Field(default=0, ge=0, le=10000000, strict=True)
    budget_basis: Literal["item_subtotal", "delivered"] = "item_subtotal"
    destination: Literal["US"] = "US"
    requested_size: str | None = Field(default=None, max_length=80)
    deadline: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @model_validator(mode="after")
    def valid_date(self):
        if self.deadline:
            from datetime import date

            date.fromisoformat(self.deadline)
        return self


class PurchaseEvidence(StrictModel):
    # These facts are populated by provider adapters, never by the text planner.
    shipping_cents: int | None = Field(default=None, ge=0, strict=True)
    tax_cents: int | None = Field(default=None, ge=0, strict=True)
    ships_us: bool | None = None
    size_available: bool | None = None
    stock_available: bool | None = None
    size: str | None = None
    delivery_method: Literal["direct", "forwarding", "unknown"] = "unknown"
    variant_verified: bool = False
    identity_verified: bool = False
    identity_reference: str | None = None
    variant_id: str | None = None
    arrives_by: str | None = None
    quote_scope: Literal["unknown", "listing", "basket"] = "unknown"
    quote_id: str | None = None
    quote_listing_ids: list[str] = Field(default_factory=list)
    quote_quantities: dict[str, int] = Field(default_factory=dict)
    quote_expires_at: float | None = Field(default=None, allow_inf_nan=False)
    provenance: str | None = None

    @model_validator(mode="after")
    def dates_and_quantities(self):
        if self.arrives_by:
            from datetime import date

            date.fromisoformat(self.arrives_by)
        if any(
            type(v) is not int or v < 1 or v > 10
            for v in self.quote_quantities.values()
        ):
            raise ValueError("Invalid quote quantities")
        return self


def enrich_groups(groups, specs=None):
    """Copy-on-read shape upgrade: never rewrite a legacy saved look in place."""
    if specs is not None:
        groups = [
            dict(
                **s,
                included=True,
                locked=False,
                owned=False,
                selected_id=None,
                candidates=[],
            )
            for s in specs
        ]
    out = deepcopy(groups)
    for g in out:
        spec = ComponentSpec.model_validate(
            {k: g[k] for k in ComponentSpec.model_fields if k in g}
        )
        g.update(spec.model_dump())
        g["_basket_v2"] = True
        g["label"] = g["label"] or g["category"]
        g.setdefault("included", True)
        g.setdefault("locked", False)
        g.setdefault("owned", False)
        g.setdefault("selected_id", None)
        g.setdefault("candidates", [])
    return out
