"""Deterministic policy regressions. Image/provider success is evaluated separately."""

import unittest
from unittest.mock import patch
from test_costume_search import group, product
from test_precision_policy import evidence
from src.basket import solve
from src.quality import evaluate, priority
from src.search import recovery_queries


def sweater(products=None):
    return group(
        "sweater",
        "sweater",
        products,
        crop=[0.3, 0.25, 0.7, 0.53],
        reference_detected=True,
        reference_match_required=True,
        reference_features=dict(
            color="light blue",
            shape="cropped high neck long sleeve",
            pattern="vertical ribbing",
        ),
    )


class SweaterRelease(unittest.TestCase):
    def test_retained_garment_precedes_empty_accessory(self):
        g = sweater([product("s", "sweater", 2000)])
        accessory = group("ring", "ring", [], crop=[0.5, 0.4, 0.55, 0.45])
        assessments = evaluate([g, accessory], solve([g, accessory], 15000))
        byid = {a["component_id"]: a for a in assessments}
        self.assertEqual(byid["sweater"]["action"], "RERANK")
        self.assertEqual(byid["ring"]["action"], "RETRIEVE")
        self.assertLess(priority(g, byid["sweater"]), priority(accessory, byid["ring"]))

    def test_queries_preserve_construction_not_only_color(self):
        q = recovery_queries(sweater(), ["blue sweater"], {})
        self.assertIn("high neck", q[0])
        self.assertIn("ribbing", q[0])
        self.assertIn("knit pullover", q[1])

    def test_affordable_supported_sweater_retained_over_accessory_spending(self):
        g = sweater([product("s", "sweater", 900)])
        evidence(g)
        accessories = [
            group(
                str(i),
                "bracelet",
                [product(str(i), "bracelet", 300)],
                reference_match_required=True,
                crop=[0.1, 0.1, 0.2, 0.2],
            )
            for i in range(2)
        ]
        for a in accessories:
            evidence(a)
        r = solve([g] + accessories, 1000)
        self.assertEqual(r["groups"][0]["selected_id"], "s")
        self.assertEqual(r["total_cents"], 900)
        self.assertFalse(r["feasible"])
        self.assertEqual(len(r["missing_components"]), 2)
        self.assertTrue(all(g["included"] and g["required"] for g in r["groups"]))

    def test_all_unassessed_or_wrong_sweaters_stay_missing(self):
        g = sweater([product("unassessed", "sweater", 800)])
        with patch("src.config.QUALITY_POLICY", "shadow"):
            r = solve([g], 15000)
        self.assertIsNone(r["groups"][0]["selected_id"])
        self.assertFalse(r["feasible"])
        evidence(
            g,
            status="CONTRADICTION",
            differences=[
                dict(
                    attribute="neckline",
                    severity="critical",
                    reference_observation="high neck",
                    candidate_observation="crew neck",
                    visibility_basis="observed_same_region",
                )
            ],
        )
        self.assertIsNone(solve([g], 15000)["groups"][0]["selected_id"])

    def test_timeout_differs_from_budget_failure(self):
        g = sweater([product("s", "sweater", 20000)])
        r = solve([g], 15000)
        a = evaluate(
            [g],
            r,
            attempted={"sweater"},
            stopped={"sweater": "visual_allowance_exhausted"},
        )[0]
        self.assertEqual(a["reason"], "visual_allowance_exhausted")
        evidence(g)
        r = solve([g], 15000)
        self.assertFalse(r["feasible"])
        self.assertIsNone(r["groups"][0]["selected_id"])
        self.assertEqual(r["minimum_cents"], 20000)
        self.assertEqual(r["missing_components"][0]["component_id"], "sweater")

    def test_wrong_plaid_and_unassessed_sock_cannot_fill_photo_basket(self):
        skirt = group(
            "skirt",
            "skirt",
            [product("plaid", "skirt", 1200)],
            crop=[0.2, 0.4, 0.6, 0.6],
            reference_match_required=True,
        )
        evidence(
            skirt,
            status="CONTRADICTION",
            differences=[
                dict(
                    attribute="construction",
                    severity="critical",
                    reference_observation="multicolor pleated skirt",
                    candidate_observation="flat red plaid skirt",
                    visibility_basis="observed_same_region",
                )
            ],
        )
        sock = group(
            "sock",
            "sock",
            [product("multipack", "sock", 500)],
            crop=[0.3, 0.7, 0.4, 0.8],
            reference_match_required=True,
        )
        r = solve([skirt, sock], 15000)
        self.assertFalse(r["feasible"])
        self.assertTrue(all(g["selected_id"] is None for g in r["groups"]))
        self.assertTrue(all(g["included"] for g in r["groups"]))


class ComparisonRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_fresh_candidates_receive_allowance_before_cached_selection(self):
        from unittest.mock import AsyncMock
        from src.visual import VisualSession

        g = sweater(
            [
                product("cached", "sweater", 900),
                product("new1", "sweater", 1000),
                product("new2", "sweater", 1100),
            ]
        )
        evidence(g, g["candidates"][0])
        g["selected_id"] = "cached"
        seen = []

        async def compare(group, products, reference, intent):
            seen.extend(p["id"] for p in products)
            return [(p, None, "fixture_no_assessment") for p in products]

        with patch("src.visual.image_supported", return_value=True):
            async with VisualSession(
                b"fixture", max_candidates=2, batch_size=1
            ) as session:
                session.compare = compare
                await session.rank(
                    [g],
                    target_ids=["sweater"],
                    candidate_ids={"sweater": {"new1", "new2"}},
                )
        self.assertEqual(seen, ["new1", "new2"])

    async def test_timeout_is_not_a_pass_and_marks_only_attempted_candidates(self):
        from unittest.mock import AsyncMock
        from src.visual import VisualSession

        g = sweater([product("one", "sweater", 900), product("two", "sweater", 1000)])
        with patch("src.visual.image_supported", return_value=True):
            async with VisualSession(
                b"fixture", max_candidates=1, batch_size=1
            ) as session:
                session.compare = AsyncMock(side_effect=TimeoutError())
                groups, log = await session.rank([g], target_ids=["sweater"])
        p, q = groups[0]["candidates"]
        self.assertEqual(p["visual_unavailable"]["sweater"], "comparison_timeout")
        self.assertNotIn("visual_unavailable", q)
        self.assertIsNone(solve(groups, 15000)["groups"][0]["selected_id"])


class UnresolvedCommitments(unittest.TestCase):
    def test_unassessed_locked_purchase_reserves_actual_cost_across_reopen(self):
        locked = group(
            "bag",
            "bag",
            [product("locked", "bag", 600)],
            locked=True,
            crop=[0.1, 0.1, 0.2, 0.3],
            reference_match_required=True,
        )
        g = sweater([product("s", "sweater", 500)])
        evidence(g)
        r = solve([g, locked], 1000)
        self.assertEqual(r["reserved_locked_cents"], 600)
        self.assertIsNone(r["groups"][0]["selected_id"])
        self.assertEqual(
            r["groups"][1]["unresolved_user_selection"]["selected_id"], "locked"
        )
        r = solve(r["groups"], 1100)
        self.assertEqual(r["reserved_locked_cents"], 600)
        self.assertEqual(r["groups"][0]["selected_id"], "s")
        self.assertEqual(r["total_cents"], 500)
        self.assertFalse(r["feasible"])

    def test_owned_unassessed_piece_uses_no_new_purchase_budget(self):
        owned = group(
            "bag",
            "bag",
            [product("owned", "bag", 600)],
            owned=True,
            crop=[0.1, 0.1, 0.2, 0.3],
            reference_match_required=True,
        )
        g = sweater([product("s", "sweater", 1000)])
        evidence(g)
        r = solve([g, owned], 1000)
        self.assertEqual(r["reserved_locked_cents"], 0)
        self.assertEqual(r["groups"][0]["selected_id"], "s")
        self.assertEqual(r["total_cents"], 1000)
        self.assertFalse(r["feasible"])


class DiagnosticProjection(unittest.TestCase):
    def test_client_omits_crops_and_model_evidence_without_deleting_analysis(self):
        import copy
        from test_costume_search import saved
        from src.looks import present_client_look

        g = sweater([product("s", "sweater", 1000)])
        evidence(g)
        data = saved([g])
        data["quality_controller"] = {"events": [{"query": "INTERNAL QUERY"}]}
        before = copy.deepcopy(data)
        shown = present_client_look(data)
        self.assertEqual(data, before)
        self.assertNotIn("reference_inventory", shown)
        self.assertNotIn("quality_controller", shown)
        self.assertNotIn("precision_quality", shown)
        self.assertNotIn("crop", shown["groups"][0])
        self.assertNotIn(
            "precision", shown["groups"][0]["candidates"][0]["visual"]["sweater"]
        )
        self.assertIn("reference_features", shown["groups"][0])
        self.assertIn(
            "precision", data["groups"][0]["candidates"][0]["visual"]["sweater"]
        )


class ReservedRecoveryAllowance(unittest.IsolatedAsyncioTestCase):
    async def test_initial_comparisons_cannot_consume_new_candidate_reserve(self):
        from unittest.mock import AsyncMock
        from src.controller import run

        g = sweater([product("old", "sweater", 900)])
        seen = []

        class Session:
            used_seconds = 0
            deadline = 180
            max_components = 1

            def __init__(self, *args, **kwargs):
                self.telemetry = dict(model_calls=0, image_downloads=0, cache_hits=0)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def rank(
                self, groups, intent, policy, *, target_ids=None, candidate_ids=None
            ):
                seen.append((self.deadline, candidate_ids))
                if candidate_ids:
                    evidence(groups[0], groups[0]["candidates"][-1])
                    self.used_seconds = 170
                else:
                    evidence(
                        groups[0],
                        status="CONTRADICTION",
                        differences=[
                            dict(
                                attribute="neckline",
                                severity="critical",
                                reference_observation="high neck",
                                candidate_observation="crew neck",
                                visibility_basis="observed_same_region",
                            )
                        ],
                    )
                    self.used_seconds = 120
                return groups, dict(stage="visual_comparison")

        async def recover(groups, *args, **kwargs):
            groups[0]["candidates"].append(product("new", "sweater", 1000))
            return groups, [
                dict(
                    component_id="sweater",
                    query="light blue high neck sweater",
                    status="searched",
                )
            ]

        with patch("src.search.refine", new=recover):
            _, r, _, _ = await run(
                dict(groups=[g], request=dict(budget_cents=15000, image_url=None)),
                session_factory=Session,
            )
        self.assertEqual(seen[0][0], 120)
        self.assertEqual(seen[1][0], 180)
        self.assertEqual(seen[1][1], {"sweater": {"new"}})
        self.assertEqual(r["groups"][0]["selected_id"], "new")
