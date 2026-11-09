from support import test_environment

test_environment()
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch
from src.visual import VisualSession, comparison_schema
from src.visual_contract import parse_comparison
from test_costume_search import group, product
from test_visual_fidelity import png

FIXTURE = json.loads(
    (
        Path(__file__).parent / "fixtures/actual-sweatshirt-valid-response.json"
    ).read_text()
)


def completion(data):
    return dict(finish_reason="stop", message=dict(content=json.dumps(data)))


class DecodeContract(unittest.TestCase):
    def parse(self, response, ids=None, category="sweatshirt"):
        return parse_comparison(response, category, ids or FIXTURE["expected_ids"])

    def test_actual_valid_capture_preserves_ids_observations_and_conflicts(self):
        valid, errors, normalized = self.parse(FIXTURE["response"])
        self.assertFalse(errors)
        self.assertFalse(normalized)
        self.assertEqual(set(valid), set(FIXTURE["expected_ids"]))
        original = json.loads(FIXTURE["response"]["message"]["content"])["judgments"]
        for row in original:
            j, _ = valid[row["candidate_id"]]
            self.assertEqual(j.precision.status, row["precision"]["status"])
            self.assertEqual(
                j.precision.reference.model_dump(exclude_unset=True),
                row["precision"]["reference"],
            )

    def test_recorded_actual_supported_evidence_still_selects_real_alternative(self):
        from test_visual_fidelity import observed
        from src.basket import solve

        fixture = json.loads(
            (
                Path(__file__).parent
                / "fixtures/actual-sweatshirt-supported-evidence.json"
            ).read_text()
        )
        row = fixture["row"]
        cid = row["candidate_id"]
        valid, errors, _ = self.parse(completion(dict(judgments=[row])), [cid])
        self.assertFalse(errors)
        p = product(
            cid,
            "sweatshirt",
            fixture["price_cents"],
            name=fixture["name"],
            image_url=fixture["image_url"],
        )
        g = group(
            "0", "sweatshirt", [p], crop=fixture["crop"], reference_match_required=True
        )
        j = valid[cid][0]
        p = g["candidates"][0]
        observed(g, p, j.grade, **j.model_dump(exclude={"candidate_id", "grade"}))
        result = solve([g], 15000)
        self.assertEqual(result["groups"][0]["selected_id"], cid)
        self.assertEqual(result["total_cents"], 400)

    def test_synthetic_format_variants_of_actual_capture_are_lossless(self):
        # Transformations are synthetic; the original failure was not retained.
        obj = json.loads(FIXTURE["response"]["message"]["content"])
        for text in (
            "\ufeff```JSON\n" + json.dumps(obj) + "\n```",
            json.dumps(obj["judgments"]),
            json.dumps(json.dumps(obj)),
        ):
            valid, errors, changes = self.parse(dict(message=dict(content=text)))
            self.assertFalse(errors)
            self.assertEqual(set(valid), set(FIXTURE["expected_ids"]))
            self.assertTrue(changes)

    def test_optional_inapplicable_fields_are_unknown_not_invented_evidence(self):
        obj = json.loads(FIXTURE["response"]["message"]["content"])
        row = obj["judgments"][0]
        row["status"] = " ASSESSED "
        row["precision"]["reference"]["watch_shape"] = None
        row["precision"]["candidate"]["belt_style"] = "N/A"
        row["axes"]["distinctive_details"] = "NOT_APPLICABLE"
        valid, errors, changes = self.parse(completion(obj))
        self.assertFalse(errors)
        j, _ = valid[row["candidate_id"]]
        self.assertEqual(j.precision.reference.watch_shape, "unknown")
        self.assertEqual(j.precision.candidate.belt_style, "unknown")
        self.assertEqual(j.axes["distinctive_details"], "unknown")
        self.assertTrue(changes)

    def test_required_evidence_ids_and_consistency_cannot_be_normalized_away(self):
        base = json.loads(FIXTURE["response"]["message"]["content"])
        for kind in (
            "precision",
            "surface",
            "axes",
            "foreign_id",
            "duplicate",
            "critical_match",
            "no_same_region",
        ):
            with self.subTest(kind=kind):
                obj = copy.deepcopy(base)
                row = obj["judgments"][0]
                if kind in {"precision", "surface", "axes"}:
                    row.pop(kind)
                if kind == "foreign_id":
                    row["candidate_id"] = "foreign"
                if kind == "duplicate":
                    obj["judgments"][1]["candidate_id"] = row["candidate_id"]
                if kind == "critical_match":
                    row["precision"]["status"] = "MATCH"
                if kind == "no_same_region":
                    row["precision"]["status"] = "MATCH"
                    row["precision"]["same_visible_region"] = False
                valid, errors, _ = self.parse(completion(obj))
                self.assertTrue(errors)
                self.assertNotIn(FIXTURE["expected_ids"][0], valid)

    def test_schema_requires_nonnull_precision_and_garment_surface(self):
        for category in ("sweatshirt", "shoe"):
            j = comparison_schema(category)["$defs"]["Judgment"]
            self.assertIn("precision", j["required"])
            self.assertEqual(
                j["properties"]["precision"], {"$ref": "#/$defs/PrecisionEvidence"}
            )
            self.assertEqual("surface" in j["required"], category == "sweatshirt")


class TargetedRepair(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, repair_fails=False, repair_timeout=False):
        obj = json.loads(FIXTURE["response"]["message"]["content"])
        good, bad = copy.deepcopy(obj["judgments"][:2])
        first = copy.deepcopy(bad)
        first.pop("precision")
        g = group(
            "g",
            "sweatshirt",
            [product(r["candidate_id"], "sweatshirt", 400) for r in (good, bad)],
            crop=[0, 0, 1, 1],
        )
        requests = []

        async def model(messages, **kwargs):
            ids = [
                v["text"][14:]
                for v in messages[1]["content"]
                if v.get("type") == "text" and v["text"].startswith("candidate_id: ")
            ]
            requests.append(ids)
            if len(requests) == 1:
                return completion(dict(judgments=[good, first]))
            if repair_timeout:
                raise TimeoutError()
            return completion(dict(judgments=[first if repair_fails else bad]))

        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", side_effect=model),
        ):
            async with VisualSession(
                png(), max_components=1, max_candidates=2, deadline=30, concurrency=1
            ) as session:
                session.fetch = AsyncMock(return_value=png())
                result, diag = await session.rank([g])
                await session.rank(result)
        return good, bad, result[0], diag, requests

    async def test_only_invalid_candidate_repaired_once_valid_conflict_untouched(self):
        good, bad, g, diag, requests = await self.run_case()
        self.assertEqual(
            requests,
            [[good["candidate_id"], bad["candidate_id"]], [bad["candidate_id"]]],
        )
        self.assertEqual(diag["repair_attempts"], 1)
        self.assertEqual(diag["validation_failures"], 1)
        self.assertEqual(diag["repair_recovered_candidates"], 1)
        self.assertEqual(diag["model_calls"], 2)
        self.assertTrue(all(p.get("visual") for p in g["candidates"]))

    async def test_failed_repair_never_passes_or_retries_again(self):
        good, bad, g, diag, requests = await self.run_case(repair_fails=True)
        byid = {p["id"]: p for p in g["candidates"]}
        self.assertEqual(len(requests), 2)
        self.assertEqual(diag["validation_failures"], 2)
        self.assertTrue(byid[good["candidate_id"]].get("visual"))
        self.assertFalse(byid[bad["candidate_id"]].get("visual"))

    async def test_contradictory_match_is_rejected_without_repair(self):
        row = copy.deepcopy(
            json.loads(FIXTURE["response"]["message"]["content"])["judgments"][0]
        )
        row["precision"]["status"] = "MATCH"
        p = product(row["candidate_id"], "sweatshirt", 400)
        g = group("g", "sweatshirt", [p], crop=[0, 0, 1, 1])
        with (
            patch("src.visual.image_supported", return_value=True),
            patch(
                "src.visual.chat",
                new=AsyncMock(return_value=completion(dict(judgments=[row]))),
            ) as model,
        ):
            async with VisualSession(png(), max_components=1) as session:
                session.fetch = AsyncMock(return_value=png())
                groups, diag = await session.rank([g])
        self.assertEqual(model.call_count, 1)
        self.assertEqual(diag["repair_attempts"], 0)
        self.assertFalse(groups[0]["candidates"][0].get("visual"))

    async def test_repair_never_resets_exhausted_allowance(self):
        p = product("p", "sweatshirt", 400)
        g = group("g", "sweatshirt", [p], crop=[0, 0, 1, 1])
        async with VisualSession(png(), max_components=1, deadline=10) as session:

            async def expired(messages, **kwargs):
                session.start -= 11
                return completion(dict(judgments=[]))

            session.fetch = AsyncMock(return_value=png())
            with (
                patch("src.visual.image_supported", return_value=True),
                patch("src.visual.chat", side_effect=expired) as model,
            ):
                groups, diag = await session.rank([g])
        self.assertEqual(model.call_count, 1)
        self.assertEqual(diag["repair_attempts"], 0)
        self.assertFalse(groups[0]["candidates"][0].get("visual"))

    async def test_repair_timeout_preserves_initial_valid_row(self):
        good, bad, g, diag, requests = await self.run_case(repair_timeout=True)
        byid = {p["id"]: p for p in g["candidates"]}
        self.assertEqual(len(requests), 2)
        self.assertTrue(byid[good["candidate_id"]].get("visual"))
        self.assertFalse(byid[bad["candidate_id"]].get("visual"))
