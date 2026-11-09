"""Strict comparison decoding. Formatting is normalized; evidence is never inferred."""

from copy import deepcopy
import json
import re
from typing import Literal, get_args, get_origin

CONTRACT_VERSION = "comparison-contract-v2-consistent-match"

from pydantic import BaseModel


def _normalize(annotation, value, path, changes):
    args = get_args(annotation)
    origin = get_origin(annotation)
    if value is None:
        return value
    if origin is Literal and isinstance(value, str):
        key = value.strip().lower()
        allowed = {str(v).lower(): v for v in args}
        if key in {"n/a", "not applicable", "not_applicable"} and "unknown" in allowed:
            key = "unknown"
        if key in allowed:
            new = allowed[key]
            if new != value:
                changes.append(path)
            return new
    model = next(
        (
            a
            for a in (annotation, *args)
            if isinstance(a, type) and issubclass(a, BaseModel)
        ),
        None,
    )
    if model and isinstance(value, dict):
        row = deepcopy(value)
        for key, field in model.model_fields.items():
            if key not in row:
                continue
            at = f"{path}.{key}"
            if (
                row[key] is None
                and not field.is_required()
                and type(None) not in get_args(field.annotation)
            ):
                default = field.get_default(call_default_factory=True)
                if default in ("unknown", "insufficient") or isinstance(default, list):
                    row[key] = deepcopy(default)
                    changes.append(at)
            if (
                isinstance(row[key], str)
                and row[key].strip().lower()
                in {"n/a", "not applicable", "not_applicable"}
                and type(None) in get_args(field.annotation)
            ):
                row[key] = None
                changes.append(at)
            row[key] = _normalize(field.annotation, row[key], at, changes)
        return row
    if origin is list and isinstance(value, list):
        return [
            _normalize(args[0], v, f"{path}.{i}", changes) for i, v in enumerate(value)
        ]
    if origin is dict and isinstance(value, dict):
        return {
            k: _normalize(args[1], v, f"{path}.{k}", changes) for k, v in value.items()
        }
    return value


def error_details(error, candidate_id=None):
    return (
        [
            dict(
                candidate_id=candidate_id,
                field=".".join(map(str, e["loc"])) or "$",
                code=e["type"],
            )
            for e in error.errors(include_input=False, include_url=False)
        ]
        if hasattr(error, "errors")
        else [dict(candidate_id=candidate_id, field="$", code=str(error))]
    )


def parse_comparison(result, category, expected_ids):
    from .visual import AXES, Envelope, Judgment
    from .fidelity import UPPER

    expected = set(expected_ids)
    changes, valid, issues = [], {}, []
    try:
        if not isinstance(result, dict) or not isinstance(result.get("message"), dict):
            raise ValueError("invalid_completion_envelope")
        if result.get("finish_reason") == "length":
            raise ValueError("truncated_output")
        text = result.get("message", {}).get("content")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty_or_nontext_output")
        text = text.lstrip("\ufeff").strip()
        fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.I | re.S)
        if fence:
            text = fence[1]
            changes.append("$.markdown_fence")
        data = json.loads(text)
        if isinstance(data, str):
            data = json.loads(data)
            changes.append("$.json_string")
        if isinstance(data, list) and all(isinstance(r, dict) for r in data):
            data = dict(judgments=data)
            changes.append("$.array_envelope")
        elif isinstance(data, dict) and "candidate_id" in data and len(expected) == 1:
            data = dict(judgments=[data])
            changes.append("$.single_envelope")
        envelope = Envelope.model_validate(data)
        ids = [r.get("candidate_id") for r in envelope.judgments]
        if (
            any(not isinstance(i, str) for i in ids)
            or len(set(ids)) != len(ids)
            or set(ids) - expected
        ):
            raise ValueError("foreign_duplicate_or_invalid_candidate_ids")
    except (ValueError, TypeError) as error:
        return valid, error_details(error), changes
    for row in envelope.judgments:
        cid = row["candidate_id"]
        try:
            source = deepcopy(row)
            raw_axes = deepcopy(source.get("axes", {}))
            precision = source.get("precision")
            if not isinstance(precision, dict):
                raise ValueError("precision_required")
            if envelope.reference is not None:
                # Wire contract observes one shared reference per batch. Restore it
                # before validating the stored per-candidate evidence contract.
                if "reference" in precision and precision["reference"] != envelope.reference:
                    raise ValueError("conflicting_shared_reference")
                precision["reference"] = deepcopy(envelope.reference)
            if category in UPPER and not isinstance(source.get("surface"), dict):
                raise ValueError("garment_surface_required")
            source.setdefault(
                "differences",
                [
                    "Reference: "
                    + d.get("reference_observation", "")
                    + "; listing: "
                    + d.get("candidate_observation", "")
                    for d in (precision.get("differences") or [])
                    if isinstance(d, dict)
                ],
            )
            source.setdefault("matching_details", [])
            source.setdefault("uncertain_details", precision.get("unknowns") or [])
            source = _normalize(Judgment, source, cid, changes)
            # Historical supported axis aliases mean uncertainty, never similarity.
            if isinstance(source.get("axes"), dict):
                source["axes"] = {
                    k: "unknown"
                    if v
                    in {
                        "uncertain",
                        "not_visible",
                        "partially_visible",
                        "partially_similar",
                    }
                    else v
                    for k, v in source["axes"].items()
                }
            j = Judgment.model_validate(source)
            if set(j.axes) != set(AXES):
                raise ValueError("incomplete_visual_axes")
            e = j.precision
            if e.status == "MATCH" and (
                e.same_visible_region is not True
                or not e.checked_attributes
                or not e.reference.garment_type
                or not e.candidate.garment_type
                or e.reference.visibility == "insufficient"
                or e.candidate.visibility == "insufficient"
                or j.status == "insufficient_visibility"
                or not j.foreground_isolated
            ):
                raise ValueError("match_without_required_visible_evidence")
            if e.status == "MATCH" and any(
                d.severity == "critical"
                and d.visibility_basis == "observed_same_region"
                for d in e.differences
            ):
                raise ValueError("match_with_critical_contradiction")
            if e.status == "MATCH" and (
                j.axes.get("type_structure") == "different"
                or j.axes.get("graphic_motif") == "different"
                or (j.surface is not None and j.surface.relation == "conflicting")
            ):
                # Conflicting assertions are not a coherent match or a confirmed
                # rejection. Reassess once via the existing targeted repair path.
                raise ValueError("inconsistent_match_evidence")
            valid[cid] = (j, raw_axes)
        except (ValueError, TypeError) as error:
            issues.extend(error_details(error, cid))
    issues.extend(
        dict(candidate_id=i, field="candidate_id", code="missing_candidate")
        for i in sorted(expected - set(ids))
    )
    return valid, issues, changes
