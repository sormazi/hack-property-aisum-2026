from support import test_environment

test_environment()
import copy
import unittest
from unittest.mock import AsyncMock, patch
from test_costume_search import group, product
from test_visual_fidelity import observed, shirt_case
from src.basket import solve
from src.controller import run
from src.quality import evaluate, ComponentQuality
from src.mcp_client import McpError
from src import search


def job(groups, budget=15000):
    return dict(groups=groups, request=dict(budget_cents=budget, image_url=None))


class Session:
    calls = []
    used_seconds = 0
    deadline = 85

    def __init__(self, *args, **kwargs):
        self.telemetry = dict(model_calls=0, image_downloads=0, cache_hits=0)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def rank(
        self, groups, intent, policy, *, target_ids=None, candidate_ids=None
    ):
        self.calls.append(target_ids)
        for g in groups:
            if g["id"] in target_ids:
                for p in g["candidates"]:
                    if p["id"] == "lips" or p["id"] == "plain":
                        observed(
                            g,
                            p,
                            "close",
                            surface=dict(
                                reference="graphic",
                                candidate="graphic",
                                relation="compatible",
                                reference_visible_text=None,
                                candidate_visible_text=None,
                                neckline="similar",
                                sleeves="similar",
                                silhouette="similar",
                                visibility="visible_region_only",
                            ),
                        )
                    elif p["id"] == "uncertain":
                        observed(g, p, "close", status="uncertain")
        return groups, dict(stage="visual_comparison", model_calls=0)


class Gate(unittest.TestCase):
    def test_invalid_shoes_are_rejected_and_bag_retrieved(self):
        g = group("bag", "bag", [product("shoe", "shoe", 500)])
        a = evaluate([g], solve([g], 15000))[0]
        self.assertEqual(a["action"], "RETRIEVE")
        self.assertEqual(a["eligible_candidate_count"], 0)
        self.assertEqual(a["rejections"][0]["action"], "REJECT_INVALID")
        ComponentQuality.model_validate(a)

    def test_uncertainty_is_review_not_suitable(self):
        g = group("bag", "bag", [product("uncertain", "bag", 500)])
        observed(g, g["candidates"][0], "close", status="uncertain")
        a = evaluate([g], solve([g], 15000), attempted=["bag"])[0]
        self.assertEqual(a["action"], "REQUEST_REVIEW")
        self.assertTrue(a["unresolved"])

    def test_affordable_and_tight_cap(self):
        g = shirt_case()
        observed(g, g["candidates"][1], "close")
        self.assertEqual(solve([g], 1500)["groups"][0]["selected_id"], "lips")
        self.assertEqual(solve([g], 1000)["groups"][0]["selected_id"], "bikini")
        a = evaluate([g], solve([g], 1000))[0]
        self.assertEqual(a["action"], "OPTIMIZE_BASKET")


class Controller(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        Session.calls = []

    async def test_rerank_existing_shirt_without_search(self):
        g = group(
            "shirt",
            "t-shirt",
            [product("bikini", "t-shirt", 700), product("lips", "t-shirt", 1200)],
            crop=[0.0, 0.0, 1.0, 1.0],
        )
        with patch("src.search.refine", new=AsyncMock()) as retrieve:
            _, r, _, _ = await run(job([g]), session_factory=Session)
        retrieve.assert_not_called()
        self.assertEqual(Session.calls, [["shirt"]])
        self.assertEqual(r["groups"][0]["selected_id"], "lips")
        self.assertEqual(r["quality_assessments"][0]["action"], "STOP")

    async def test_tight_cap_stops_without_repeating_search(self):
        g = shirt_case()
        observed(g, g["candidates"][1], "close")
        with patch("src.search.refine", new=AsyncMock()) as retrieve:
            _, r, _, _ = await run(job([g], 1000), session_factory=Session)
        retrieve.assert_not_called()
        self.assertEqual(r["groups"][0]["selected_id"], "bikini")
        self.assertEqual(
            r["quality_assessments"][0]["reason"],
            "blocked_by_confirmed_budget_or_purchase_constraints",
        )

    async def test_missing_required_precedes_optional_mismatch(self):
        optional = shirt_case()
        optional.update(required=False)
        required = [group(str(i), "bag", []) for i in range(5)]
        order = []

        async def retrieve(groups, *args, **kw):
            cid = kw["target_ids"][0]
            order.append(cid)
            return groups, [
                dict(status="search_failed", component_id=cid, query="red bag")
            ]

        with patch("src.search.refine", side_effect=retrieve):
            _, r, _, _ = await run(job([optional] + required), session_factory=Session)
        self.assertEqual(set(order[:5]), {str(i) for i in range(5)})
        self.assertTrue(all(x["unresolved"] for x in r["quality_assessments"]))

    async def test_timeout_preserves_valid_partial_and_budget(self):
        gs = [
            group("bag", "bag", []),
            group("pants", "pants", [product("pants", "pants", 1234)], owned=True),
        ]
        with patch("src.search.refine", new=AsyncMock(side_effect=TimeoutError)):
            _, r, _, _ = await run(job(gs, 2500), session_factory=Session)
        self.assertEqual(r["total_cents"], 0)
        self.assertEqual(r["quality_assessments"][0]["reason"], "provider_timeout")
        self.assertEqual(
            r["quality_assessments"][0]["constraints"]["confirmed_budget_cents"], 2500
        )

    async def test_no_improvement_stops_retains_best(self):
        g = shirt_case()

        async def same(groups, *args, **kw):
            return groups, [
                dict(status="searched", query="white t-shirt", component_id="shirt")
            ]

        with patch("src.search.refine", side_effect=same) as retrieve:
            _, r, _, _ = await run(job([g]), session_factory=Session)
        self.assertEqual(retrieve.call_count, 2)
        self.assertEqual(r["groups"][0]["selected_id"], "lips")
        self.assertEqual(
            r["quality_assessments"][0]["reason"],
            "no_novel_candidates_evidence_or_basket_change",
        )

    async def test_search_allowance_does_not_drop_required(self):
        gs = [group(str(i), "bag", []) for i in range(4)]
        with patch("src.search.refine", new=AsyncMock()) as retrieve:
            _, r, _, _ = await run(job(gs), session_factory=Session, max_calls=0)
        retrieve.assert_not_called()
        self.assertEqual(len(r["missing_components"]), 4)
        self.assertTrue(
            all(
                a["reason"] == "search_allowance_exhausted"
                for a in r["quality_assessments"]
            )
        )

    async def test_superseded_result_is_discarded(self):
        g = group("bag", "bag", [])
        current = AsyncMock(side_effect=[True, True, False])

        async def retrieve(gs, *args, **kw):
            gs[0]["candidates"] = [product("plain", "bag", 500)]
            return gs, []

        with patch("src.search.refine", side_effect=retrieve):
            with self.assertRaises(McpError) as caught:
                await run(job([g]), session_factory=Session, is_current=current)
        self.assertEqual(caught.exception.code, "SUPERSEDED")
        self.assertEqual(g["candidates"], [])

    async def test_progress_contract_is_factual_and_private(self):
        events = []

        async def emit(value):
            events.append(value)

        g = group("bag", "bag", [])
        _, r, _, _ = await run(
            job([g]), emit=emit, session_factory=Session, max_calls=0
        )
        self.assertEqual(events[-1]["status"], "final")
        self.assertEqual(events[-1]["unresolved_component_ids"], ["bag"])
        self.assertEqual(r["quality_controller"]["provider_calls"], 0)
        self.assertNotIn("image_url", str(events))

    async def test_locked_owned_and_bundle_exact_arithmetic(self):
        bundle = product("bundle", "costume bundle", 1001)
        bundle.update(
            bundle=True,
            coverage={"wig": 1, "prop": 2},
            coverage_evidence={"wig": "includes wig", "prop": "includes two props"},
        )
        gs = [
            group("wig", "wig", [bundle]),
            group("prop", "prop", [bundle], quantity=2),
            group(
                "bag", "bag", [product("owned", "bag", 300)], owned=True, locked=True
            ),
        ]
        _, r, _, _ = await run(job(gs, 1001), session_factory=Session, max_calls=0)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 1001)
        self.assertTrue(r["groups"][2]["owned"])


class AdaptiveProvider(unittest.IsolatedAsyncioTestCase):
    async def test_detail_query_preserves_anchor_and_second_response_recovers(self):
        from test_recovery import raw
        from src.refinement import PlannerPlan, PlannedQuery

        g = group(
            "bag",
            "bag",
            [product("shoe", "shoe", 500)],
            label="red shoulder bag",
            reference_features={
                "color": "red",
                "pattern": "plain",
                "strap_style": "shoulder",
            },
        )
        plan = PlannerPlan(
            queries=[
                PlannedQuery(
                    component_id="bag", kind="attributes", query="red shoulder bag"
                )
            ]
        )
        seen = []

        async def call(client, name, args):
            seen.append(args["query"])
            return {
                "results": [raw("wrong", "Red shoes")]
                if len(seen) == 1
                else [raw("plain", "Plain red shoulder bag")]
            }

        with (
            patch("src.search.call", side_effect=call),
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
        ):
            _, r, _, _ = await run(job([g]), session_factory=Session)
        self.assertIn("plain", seen[0])
        self.assertEqual(len(seen), 2)
        self.assertEqual(r["groups"][0]["selected_id"], "plain")
        self.assertEqual(r["quality_controller"]["planner_invocations"], 1)
        self.assertEqual(r["quality_controller"]["provider_calls"], 2)

    async def test_repeated_equivalent_queries_share_response(self):
        from src.refinement import PlannerPlan, PlannedQuery

        gs = [group(str(i), "bag", [], label="red bag") for i in range(2)]
        client = type("Client", (), {"aclose": AsyncMock()})()
        state = {}

        async def plan(groups, *args):
            return PlannerPlan(
                queries=[
                    PlannedQuery(
                        component_id=g["id"], kind="attributes", query="red bag"
                    )
                    for g in groups
                ]
            ), "complete"

        with (
            patch(
                "src.search.call", new=AsyncMock(return_value={"results": []})
            ) as provider,
            patch("src.search.plan_queries", side_effect=plan),
        ):
            for g in gs:
                await search.refine(
                    gs,
                    15000,
                    "",
                    target_ids=[g["id"]],
                    max_rounds=1,
                    controller_state=state,
                    client=client,
                )
        self.assertEqual(provider.await_count, 1)
        client.aclose.assert_not_called()

    async def test_filled_poor_match_still_refines_missing_detail(self):
        g = group(
            "bag",
            "bag",
            [product("graphic", "bag", 800)],
            reference_features={"color": "red", "pattern": "plain"},
            crop=[0.0, 0.0, 1.0, 1.0],
        )
        observed(g, g["candidates"][0], "poor")

        async def failed(groups, *args, **kw):
            self.assertIn("plain", kw["query_hints"]["bag"])
            return groups, [
                dict(query="plain red bag", status="search_failed", component_id="bag")
            ]

        with patch("src.search.refine", side_effect=failed) as refine:
            _, r, _, _ = await run(job([g]), session_factory=Session)
        self.assertEqual(refine.call_count, 1)
        self.assertTrue(r["quality_assessments"][0]["unresolved"])
        self.assertEqual(r["groups"][0]["selected_id"], "graphic")


class EvidenceFreshness(unittest.TestCase):
    def test_partial_with_different_color_refines_instead_of_claiming_suitable(self):
        from src.visual import AXES

        g = group("bag", "bag", [product("red", "bag", 500)])
        observed(
            g,
            g["candidates"][0],
            "partial",
            axes={**{k: "similar" for k in AXES}, "color_placement": "different"},
        )
        a = evaluate([g], solve([g], 15000))[0]
        self.assertEqual(a["action"], "REFINE_QUERY")
        self.assertTrue(a["unresolved"])

    def test_present_gate_reacts_to_edit_without_search_or_mutation(self):
        from test_costume_search import saved
        from src.looks import present_look
        from src.quality import scope

        g = group("bag", "bag", [product("bag", "bag", 500)])
        observed(g, g["candidates"][0], "close")
        data = saved([g])
        data["quality_assessments"] = evaluate(data["groups"], data)
        data["quality_progress"] = {}
        data["quality_scope"] = scope(data["groups"], data["budget_cents"])
        data["groups"][0]["candidates"][0]["name"] = "Extra shipping fee"
        before = copy.deepcopy(data)
        result = present_look(data)
        self.assertTrue(result["quality_assessments"][0]["unresolved"])
        self.assertEqual(result["quality_assessments"][0]["action"], "RETRIEVE")
        self.assertEqual(result["quality_progress"]["completed_components"], 0)
        self.assertEqual(data, before)

    def test_no_refinement_just_because_explicit_requirements_exist(self):
        g = group("bag", "bag", [product("bag", "bag", 500)])
        observed(g, g["candidates"][0], "close")
        a = evaluate([g], solve([g], 15000))[0]
        self.assertEqual(a["action"], "STOP")


class BatchedComparison(unittest.IsolatedAsyncioTestCase):
    async def test_independent_reranks_bounded_per_component_without_changing_choices(
        self,
    ):
        gs = [
            group(
                str(i), "bag", [product("plain", "bag", 500)], crop=[0.0, 0.0, 1.0, 1.0]
            )
            for i in range(3)
        ]
        # Distinct listings avoid the existing duplicate-purchase guard.
        for i, g in enumerate(gs):
            g["candidates"][0]["id"] = str(i)

        class Batch(Session):
            async def rank(
                self, groups, intent, policy, *, target_ids=None, candidate_ids=None
            ):
                self.calls.append(target_ids)
                for g in groups:
                    if g["id"] in target_ids:
                        observed(g, g["candidates"][0], "close")
                return groups, dict(stage="visual_comparison")

        Batch.calls = []
        _, r, _, _ = await run(job(gs), session_factory=Batch)
        self.assertEqual(len(Batch.calls), 3)
        self.assertTrue(all(len(ids) == 1 for ids in Batch.calls))
        self.assertEqual({ids[0] for ids in Batch.calls}, {"0", "1", "2"})
        self.assertEqual(r["total_cents"], 1500)


class ConservativeEvidence(unittest.TestCase):
    def test_unknown_axes_cannot_support_a_suitable_result(self):
        from src.visual import AXES

        g = group("bag", "bag", [product("bag", "bag", 500)])
        observed(g, g["candidates"][0], "close", axes={k: "unknown" for k in AXES})
        self.assertEqual(
            evaluate([g], solve([g], 15000))[0]["action"], "REQUEST_REVIEW"
        )

    def test_text_differences_contradicting_axes_request_review(self):
        g = group("bag", "bag", [product("bag", "bag", 500)])
        observed(
            g, g["candidates"][0], "close", differences=["Candidate strap is longer"]
        )
        self.assertEqual(
            evaluate([g], solve([g], 15000))[0]["reason"],
            "reported_differences_need_review",
        )

    def test_failed_job_progress_does_not_claim_continued_work(self):
        from src.jobs import view

        result = view(
            dict(
                id="j",
                stage="failed",
                code="TIMEOUT",
                quality_progress={"status": "provisional"},
            )
        )
        self.assertEqual(result["quality_progress"]["status"], "final")
        self.assertEqual(result["quality_progress"]["current_action"], "STOP")
        self.assertEqual(result["quality_progress"]["stopping_reason"], "TIMEOUT")


class RecoveryIsolation(unittest.IsolatedAsyncioTestCase):
    async def test_targeted_recovery_preserves_other_failure_state(self):
        from src.refinement import PlannerPlan, PlannedQuery

        gs = [
            group(
                "bag",
                "bag",
                [],
                retrieval_state="search_failed",
                recovery_stop_reason="provider_timeout",
            ),
            group("wig", "wig", []),
        ]
        plan = PlannerPlan(
            queries=[PlannedQuery(component_id="wig", kind="attributes", query="wig")]
        )
        client = type("Client", (), {"aclose": AsyncMock()})()
        with (
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
            patch("src.search.call", new=AsyncMock(return_value={"results": []})),
        ):
            result, _ = await search.refine(
                gs,
                15000,
                "",
                target_ids=["wig"],
                max_rounds=1,
                controller_state={},
                client=client,
            )
        self.assertEqual(result[0]["retrieval_state"], "search_failed")
        self.assertEqual(result[0]["recovery_stop_reason"], "provider_timeout")


class NovelCandidatePriority(unittest.IsolatedAsyncioTestCase):
    async def test_new_retrieval_images_do_not_remain_behind_eight_cached_candidates(
        self,
    ):
        from src.visual import VisualSession

        g = group(
            "bag",
            "bag",
            [product(str(i), "bag", 500) for i in range(10)],
            crop=[0.0, 0.0, 1.0, 1.0],
        )
        seen = []

        async def compare(session, component, products, reference, intent=None):
            seen.extend(p["id"] for p in products)
            return []

        with (
            patch("src.visual.image_supported", return_value=True),
            patch.object(VisualSession, "compare", compare),
        ):
            async with VisualSession(b"not decoded by mocked compare") as session:
                await session.rank(
                    [g], target_ids=["bag"], candidate_ids={"bag": {"9"}}
                )
        self.assertIn("9", seen)
        self.assertIn("0", seen)  # selected older candidate remains protected
        self.assertEqual(len(seen), 8)
