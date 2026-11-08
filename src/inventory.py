"""Tentative reference inventory, separate from provider retrieval and product evidence."""

from math import hypot
import re
import json
from pydantic import Field, model_validator, ValidationError
from .components import StrictModel, ComponentSpec, enrich_groups, COMPONENT_TYPES
from . import config
from .llm_client import chat

FEATURES = ["color", "shape", "proportions", "strap_style", "pattern", "placement"]
JEWELRY = {"bracelet", "ring", "earring", "necklace", "anklet"}


class Observation(StrictModel):
    category: str = Field(json_schema_extra={"enum": COMPONENT_TYPES})
    label: str = Field(max_length=160)
    crop: list[float] | None = Field(default=None, min_length=4, max_length=4)
    features: dict[str, str | None] = Field(
        default_factory=dict,
        max_length=6,
        json_schema_extra={
            "properties": {
                key: {
                    "anyOf": [
                        {"type": "string", "minLength": 1, "maxLength": 160},
                        {"type": "null"},
                    ]
                }
                for key in FEATURES
            },
            "additionalProperties": False,
        },
    )
    uncertainties: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def valid(self):
        spec = ComponentSpec(id="observed", category=self.category, crop=self.crop)
        self.category = spec.category
        if set(self.features) - set(FEATURES):
            raise ValueError("Unsupported reference feature")
        if any(
            v is not None and (not v.strip() or len(v) > 160)
            for v in self.features.values()
        ):
            raise ValueError("Invalid feature")
        self.features = {k: self.features.get(k) for k in FEATURES}
        return self


class Observations(StrictModel):
    components: list[Observation] = Field(max_length=16)


async def inspect_reference(url):
    # Verified with a random six-character image transcription through this exact
    # gateway/model on 2026-11-08 UTC. Model names alone are not capability proof.
    # Different gateways/models remain disabled until their image path is verified.
    if config.MODEL != "deepseek-v4.1-flash" or not config.OPENAI_BASE_URL.startswith(
        "https://acts.aedi.ai/"
    ):
        return {"status": "unavailable_capability_not_verified", "components": []}
    schema = Observations.model_json_schema()
    try:
        result = await chat(
            [
                {
                    "role": "system",
                    "content": "Independently inspect visible outfit components only. Return JSON matching the schema. Keep uncertain details null and describe uncertainty. Preserve separate layers and wrist regions; do not invent hidden parts. In shape and proportions capture visible neckline, sleeve length, hem/crop length, fitted/loose silhouette, front closure (zip/button/open) and pleated versus flat construction. Pattern includes ribbing, plaid color distribution, stripes and visible graphics. Do not omit defining visible construction. Do not identify people, infer shopping availability, or invent similarity scores. Crops are normalized [x1,y1,x2,y2]. Your observations are tentative, not user confirmation. Schema: "
                    + json.dumps(schema),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Inventory this reference before product selection. Be concise.",
                        },
                        {"type": "image_url", "image_url": {"url": url}},
                    ],
                },
            ],
            max_tokens=10000,
            timeout=55,
        )
        if result.get("finish_reason") == "length":
            raise ValueError("Incomplete observation")
        content = result["message"].get("content", "").strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
        data = Observations.model_validate_json(content)
        return {
            "status": "observed_tentative",
            "model": config.MODEL,
            "components": [x.model_dump() for x in data.components],
        }
    except Exception as e:
        details = (
            [
                {"field": ".".join(str(x) for x in error["loc"]), "type": error["type"]}
                for error in e.errors()
            ]
            if isinstance(e, ValidationError)
            else []
        )
        return {
            "status": "unavailable",
            "error_type": type(e).__name__,
            "validation_errors": details,
            "components": [],
        }


def area(box):
    return (box[2] - box[0]) * (box[3] - box[1]) if box else 0


def iou(a, b):
    if not a or not b:
        return 0
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1])
    )
    return intersection / (area(a) + area(b) - intersection) if intersection else 0


def observed_features(label):
    colors = re.findall(
        r"\b(red|burgundy|blue|white|black|gold|silver|green|pink|brown)\b",
        label.lower(),
    )
    return {
        k: (colors[0] if k == "color" and len(set(colors)) == 1 else None)
        for k in FEATURES
    }


def build(groups, observations=None):
    groups = enrich_groups(groups)
    for g in groups:
        g.setdefault("reference_features", observed_features(g["label"]))
        g.setdefault("reference_provenance", "provider_reference_description")
        g.setdefault("reference_detection_ids", [g["id"]])
        g.setdefault("reference_detected", True)
    used = set()
    for item in (observations or {}).get("components", []):
        obs = Observation.model_validate(item)
        matches = [
            g
            for g in groups
            if g["category"] == obs.category
            and g["id"] not in used
            and iou(g.get("crop"), obs.crop) >= 0.15
        ]
        if not obs.crop or not any(
            g.get("crop") for g in groups if g["category"] == obs.category
        ):
            same = [
                g
                for g in groups
                if g["category"] == obs.category and g["id"] not in used
            ]
            if len(same) == 1:
                matches = same
            elif same:
                continue  # Ambiguous region: never manufacture another detection.
        if not matches and obs.category in JEWELRY and obs.crop:
            # Independent boxes are approximate. Associate one observation with
            # one nearby existing region; never merge two provider detections.
            nearby = [
                g
                for g in groups
                if g["category"] == obs.category
                and g["id"] not in used
                and g.get("crop")
                and hypot(
                    (g["crop"][0] + g["crop"][2] - obs.crop[0] - obs.crop[2]) / 2,
                    (g["crop"][1] + g["crop"][3] - obs.crop[1] - obs.crop[3]) / 2,
                )
                <= 0.16
            ]
            if nearby:
                matches = [
                    min(
                        nearby,
                        key=lambda g: hypot(
                            (g["crop"][0] + g["crop"][2] - obs.crop[0] - obs.crop[2])
                            / 2,
                            (g["crop"][1] + g["crop"][3] - obs.crop[1] - obs.crop[3])
                            / 2,
                        ),
                    )
                ]
                matches[0]["region_association"] = (
                    "approximate_nearby_same_type_requires_review"
                )
        if matches:
            g = max(matches, key=lambda x: iou(x.get("crop"), obs.crop))
            used.add(g["id"])
        elif len(groups) < 16:
            new_id = "vision_" + str(len(groups))
            while any(g["id"] == new_id for g in groups):
                new_id += "_"
            g = enrich_groups(
                [],
                [
                    dict(
                        id=new_id,
                        category=obs.category,
                        label=obs.label,
                        crop=obs.crop,
                    )
                ],
            )[0]
            g.update(reference_detected=False, reference_detection_ids=[])
            groups.append(g)
        else:
            continue
        g.update(
            independent_crop=obs.crop,
            reference_features=obs.features,
            reference_provenance="image_model_observation",
            reference_uncertainties=obs.uncertainties,
        )
        if not g.get("crop"):
            g["crop"] = obs.crop
        # Never replace confirmed attributes with a model observation.
    return reconcile_inner_layers(groups)


def report(groups):
    relationships = []
    active = [g for g in groups if g["included"]]
    for i, a in enumerate(active):
        for b in active[i + 1 :]:
            if (
                a["category"] != b["category"]
                or a["category"] not in JEWELRY
                or b["id"] in a.get("distinct_from", [])
            ):
                continue
            x, y = a.get("crop"), b.get("crop")
            if not x or not y:
                continue
            overlap = iou(x, y)
            distance = hypot(
                (x[0] + x[2] - y[0] - y[2]) / 2, (x[1] + x[3] - y[1] - y[3]) / 2
            )
            if overlap >= 0.75 or (distance < 0.04 and max(area(x), area(y)) < 0.02):
                relationships.append(
                    dict(
                        component_ids=[a["id"], b["id"]],
                        status="review_needed",
                        reason="overlapping_regions"
                        if overlap >= 0.75
                        else "adjacent_regions_may_be_distinct_stacked_items",
                        iou=round(overlap, 4),
                    )
                )
    return dict(
        completeness="not_verified",
        components=[
            dict(
                id=g["id"],
                category=g["category"],
                required=g.get("required", True),
                included=g["included"],
                crop=g.get("crop"),
                independent_crop=g.get("independent_crop"),
                region_association=g.get("region_association"),
                reference_regions=g.get("reference_regions", [g.get("crop")]),
                features=g.get("reference_features", observed_features(g["label"])),
                provenance=g.get(
                    "reference_provenance", "provider_reference_description"
                ),
                provider_detection_ids=g.get("reference_detection_ids", [g["id"]]),
                uncertainties=g.get("reference_uncertainties", []),
            )
            for g in groups
        ],
        relationships=relationships,
    )


def reconcile_inner_layers(groups):
    """Associate a generic provider label with one detailed same-region observation.

    Never merge the outer blazer, user-confirmed layers, locks, quantities or two
    independent detailed garment observations. Ambiguous overlaps stay separate.
    """
    from copy import deepcopy

    groups = deepcopy(groups)
    absorbed = set()
    inner = {"top", "shirt", "t-shirt", "tank top", "blouse"}
    for generic in groups:
        if (
            generic["category"] not in inner
            or generic.get("reference_provenance") != "provider_reference_description"
            or generic.get("locked")
            or generic.get("owned")
            or generic.get("must_match")
            or generic.get("reference_requirement_source") == "user_requested_component"
            or generic.get("quantity", 1) != 1
            or not generic.get("crop")
        ):
            continue
        # Generic color/type labels only: a collar, opening or other structure may
        # represent a genuinely separate visible layer and must not be inferred away.
        label = generic.get("label", "").lower()
        if any(
            w in label
            for w in ("collar", "button", "zip", "strip", "print", "graphic", "logo")
        ):
            continue
        color = generic.get("reference_features", {}).get("color")
        candidates = []
        for observed in groups:
            if (
                observed is generic
                or observed["category"] not in inner
                or observed.get("reference_provenance") != "image_model_observation"
                or observed.get("locked")
                or observed.get("owned")
                or observed.get("must_match")
                or observed.get("reference_requirement_source")
                == "user_requested_component"
                or observed.get("quantity", 1) != 1
                or not observed.get("crop")
            ):
                continue
            a, b = generic["crop"], observed["crop"]
            intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
                0, min(a[3], b[3]) - max(a[1], b[1])
            )
            smaller = min(area(a), area(b))
            if (
                smaller
                and intersection / smaller >= 0.9
                and color
                and color == observed.get("reference_features", {}).get("color")
            ):
                candidates.append(observed)
        if len(candidates) != 1:
            continue
        target = candidates[0]
        # Do not collapse multiple provider regions onto the same observation.
        if target.get("associated_generic_detection_ids"):
            continue
        target["associated_generic_detection_ids"] = [generic["id"]]
        target["region_association"] = (
            "generic_provider_label_same_visible_inner_region"
        )
        target["reference_detection_ids"] = list(
            dict.fromkeys(
                target.get("reference_detection_ids", [])
                + generic.get("reference_detection_ids", [generic["id"]])
            )
        )
        target["candidates"] = list(
            {p["id"]: p for p in generic["candidates"] + target["candidates"]}.values()
        )
        for p in target["candidates"]:
            from .eligibility import type_matches, title_conflicts_with_type

            if not type_matches(
                p, target["category"]
            ) and not title_conflicts_with_type(p, target["category"]):
                p["query_type_unconfirmed"] = target["category"]
            if not p.get("bundle"):
                p["coverage"] = {target["id"]: 1}
        absorbed.add(generic["id"])
    return [g for g in groups if g["id"] not in absorbed]
