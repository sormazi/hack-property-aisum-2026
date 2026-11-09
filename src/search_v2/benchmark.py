"""Versioned permission/review-aware evaluation, with outfit + family disjoint splits."""

import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ComponentAnnotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    category: str
    required: bool = True
    defining: bool = False
    crop: list[float] | None = None
    visible: dict[str, str] = Field(default_factory=dict)
    unknown: list[str] = Field(default_factory=list)
    acceptable_alternatives: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    relevant_candidate_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def bounds(self):
        if self.crop is not None and (
            len(self.crop) != 4
            or not all(math.isfinite(x) for x in self.crop)
            or not (
                0 <= self.crop[0] < self.crop[2] <= 1
                and 0 <= self.crop[1] < self.crop[3] <= 1
            )
        ):
            raise ValueError("Invalid crop")
        return self


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["outfit-benchmark-v1"]
    id: str
    reference_path: str  # local manifest only; never copied to the public report
    permission: Literal["explicit", "licensed", "unknown"]
    permission_evidence: str | None = None
    review_status: Literal["pending", "human_reviewed", "assistant_reviewed"]
    reviewer: str | None = None
    split: Literal["development", "held_out"]
    product_families: list[str]
    budget_cents: int = Field(gt=0)
    components: list[ComponentAnnotation]

    @model_validator(mode="after")
    def honest_review(self):
        if self.review_status == "human_reviewed" and not self.reviewer:
            raise ValueError("Human review requires attributable reviewer")
        if self.permission != "unknown" and not self.permission_evidence:
            raise ValueError("Permission evidence required")
        if len({c.id for c in self.components}) != len(self.components):
            raise ValueError("Duplicate component")
        return self


def validate_annotations(rows):
    data = [Annotation.model_validate(r) for r in rows]
    if len({a.id for a in data}) != len(data):
        raise ValueError("Duplicate reference ID")
    dev = [a for a in data if a.split == "development"]
    held = [a for a in data if a.split == "held_out"]
    if {a.id for a in dev} & {a.id for a in held} or {
        f for a in dev for f in a.product_families
    } & {f for a in held for f in a.product_families}:
        raise ValueError("Reference or product-family leakage")
    return data


def metrics(records):
    n = len(records)
    latencies = sorted(r["total_seconds"] for r in records)
    useful = [
        r["first_useful_seconds"]
        for r in records
        if r.get("first_useful_seconds") is not None
    ]
    result = dict(
        n=n,
        total_seconds=latencies,
        first_useful_seconds=useful,
        selected=sum(r.get("selected", 0) for r in records),
        required=sum(r.get("required", 0) for r in records),
        defining_selected=sum(r.get("defining_selected", 0) for r in records),
        defining_required=sum(r.get("defining_required", 0) for r in records),
        explicit_mismatches=(
            sum(r["explicit_mismatches"] for r in records)
            if records
            and all(r.get("explicit_mismatches") is not None for r in records)
            else None
        ),
    )
    result["coverage"] = (
        result["selected"] / result["required"] if result["required"] else None
    )
    result["defining_coverage"] = (
        result["defining_selected"] / result["defining_required"]
        if result["defining_required"]
        else None
    )
    # Predeclare sample threshold; two-case timings are NOT latency distributions.
    result["p50_seconds"] = latencies[(n - 1) // 2] if n >= 20 else None
    result["p95_seconds"] = latencies[math.ceil(n * 0.95) - 1] if n >= 20 else None
    result["cost_per_useful_result"] = (
        sum(r["cost_usd"] for r in records) / len(useful)
        if useful and all(r.get("cost_usd") is not None for r in records)
        else None
    )
    return result
