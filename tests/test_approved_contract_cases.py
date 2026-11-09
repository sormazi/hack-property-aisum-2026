from support import test_environment

test_environment()
import copy, json, unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from src.visual_contract import parse_comparison
from src.visual import VisualSession
from src.precision import component
from src.basket import solve
from test_visual_fidelity import observed, png
from test_costume_search import group, product

CASES = {
    r["case"]: r
    for r in json.loads(
        (
            Path(__file__).parent / "fixtures/approved-candidate-contract-cases.json"
        ).read_text()
    )
}


def response(row):
    return dict(
        finish_reason="stop", message=dict(content=json.dumps(dict(judgments=[row])))
    )


def replay(case):
    f = CASES[case]
    row = copy.deepcopy(f["row"])
    g = group(
        "c",
        f["category"],
        [
            product(
                row["candidate_id"],
                f["category"],
                f["price_cents"],
                image_url=f["image_url"],
            )
        ],
        crop=f["crop"],
        reference_match_required=True,
    )
    p = g["candidates"][0]
    observed(
        g,
        p,
        row["grade"],
        **{k: v for k, v in row.items() if k not in {"grade", "candidate_id"}},
    )
    return g, p


class ActualContractCases(unittest.TestCase):
    def test_actual_unrelated_occluded_hem_unknown_is_not_a_requirement(self):
        g, p = replay("unknown_hem")
        self.assertEqual(component(p, g)["status"], "MATCH")
        self.assertTrue(component(p, g)["unknowns"])
        self.assertEqual(solve([g], 15000)["groups"][0]["selected_id"], p["id"])

    def test_occluded_hem_never_overrides_observed_construction_or_graphics(self):
        for axis in ["type_structure", "graphic_motif"]:
            g, p = replay("unknown_hem")
            p["visual"]["c"]["axes"][axis] = "different"
            self.assertNotEqual(component(p, g)["status"], "MATCH")

    def test_actual_conflicting_match_is_invalid_not_a_pass(self):
        row = CASES["conflicting_match"]["row"]
        valid, errors, _ = parse_comparison(
            response(row), "sweatshirt", [row["candidate_id"]]
        )
        self.assertFalse(valid)
        self.assertIn("inconsistent_match_evidence", [e["code"] for e in errors])

    def test_actual_explicit_conflict_remains_a_valid_negative(self):
        f = CASES["explicit_conflict"]
        row = f["row"]
        valid, errors, _ = parse_comparison(
            response(row), f["category"], [row["candidate_id"]]
        )
        self.assertFalse(errors)
        self.assertEqual(
            valid[row["candidate_id"]][0].precision.status, "CONTRADICTION"
        )
        g, p = replay("explicit_conflict")
        self.assertEqual(component(p, g)["status"], "CONTRADICTION")


class OneTargetedRepair(unittest.IsolatedAsyncioTestCase):
    async def test_inconsistent_match_gets_one_repair_and_negative_is_preserved(self):
        row = copy.deepcopy(CASES["conflicting_match"]["row"])
        negative = copy.deepcopy(row)
        negative["precision"]["status"] = "CONTRADICTION"
        negative["grade"] = "poor"
        g, _ = replay("conflicting_match")
        g["candidates"][0].pop("visual", None)
        model = AsyncMock(side_effect=[response(row), response(negative)])
        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", model),
        ):
            async with VisualSession(png(), max_candidates=1) as s:
                s.fetch = AsyncMock(return_value=png())
                groups, diag = await s.rank([g])
        self.assertEqual(model.await_count, 2)
        self.assertEqual(diag["repair_attempts"], 1)
        self.assertEqual(
            component(groups[0]["candidates"][0], groups[0])["status"], "CONTRADICTION"
        )

    async def test_failed_repair_stays_unverified(self):
        row = copy.deepcopy(CASES["conflicting_match"]["row"])
        g, _ = replay("conflicting_match")
        g["candidates"][0].pop("visual", None)
        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", AsyncMock(return_value=response(row))) as model,
        ):
            async with VisualSession(png(), max_candidates=1) as s:
                s.fetch = AsyncMock(return_value=png())
                groups, diag = await s.rank([g])
        self.assertEqual(model.await_count, 2)
        self.assertEqual(diag["repair_attempts"], 1)
        self.assertFalse(groups[0]["candidates"][0].get("visual"))
        self.assertNotEqual(
            component(groups[0]["candidates"][0], groups[0])["status"], "MATCH"
        )
