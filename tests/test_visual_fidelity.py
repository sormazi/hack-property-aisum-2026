from support import test_environment

test_environment()

import asyncio
import base64
import copy
import io
import itertools
import json
import random
import unittest
from unittest.mock import AsyncMock, patch
from PIL import Image
from test_costume_search import group, product, saved, ApiStore
from src.visual import (
    VisualSession,
    VERSION,
    AXES,
    visual_value,
    visual_details,
    packed,
)
from src.basket import solve, _offers
from src.main import app
from src.auth import require_user
from fastapi.testclient import TestClient


def observed(g, p, grade="partial", **changes):
    g["visual_reference_key"] = "reference-region"
    v = dict(
        status="assessed",
        grade=grade,
        foreground_isolated=True,
        reference_key="reference-region",
        image_url=p["image_url"],
        variant_id=p.get("variant_id"),
        version=VERSION,
        axes={a: "similar" for a in AXES},
        differences=["Graphic differs"] if grade == "poor" else [],
        matching_details=["Reference silhouette"],
        uncertain_details=["Variant not verified"],
    )
    v.update(changes)
    p.setdefault("visual", {})[g["id"]] = v
    return p


def shirt_case():
    g = group(
        "shirt",
        "t-shirt",
        [
            product("bikini", "t-shirt", 700, name="White red bikini print shirt"),
            product("lips", "t-shirt", 1200, name="Red lip graphic loose t-shirt"),
        ],
        importance=3,
    )
    observed(
        g,
        g["candidates"][0],
        "poor",
        axes={
            **{a: "similar" for a in AXES},
            "silhouette_fit": "different",
            "graphic_motif": "different",
        },
    )
    observed(
        g,
        g["candidates"][1],
        "poor",
        axes={**{a: "similar" for a in AXES}, "graphic_motif": "different"},
    )
    return g


class FidelitySelection(unittest.TestCase):
    def test_affordable_closer_shirt_beats_cheaper_wrong_graphic(self):
        result = solve(
            [shirt_case(), group("pants", "pants", [product("pants", "pants", 5000)])],
            15000,
        )
        self.assertEqual(result["groups"][0]["selected_id"], "lips")
        self.assertEqual(result["total_cents"], 6200)
        self.assertNotEqual(result["match_status"], "verified_identical")
        self.assertTrue(
            any(o["kind"] == "lower_cost" for o in result["basket_options"])
        )

    def test_tight_budget_blocks_closer_without_budget_change(self):
        result = solve(
            [shirt_case(), group("pants", "pants", [product("pants", "pants", 5000)])],
            6000,
        )
        self.assertEqual(result["groups"][0]["selected_id"], "bikini")
        self.assertLessEqual(result["total_cents"], 6000)
        self.assertEqual(result["original_budget_cents"], 6000)
        self.assertFalse(result["budget_changed"])

    def test_plain_bag_visual_beats_numbered_bag_and_misleading_title(self):
        g = group(
            "bag",
            "bag",
            [
                product("graphic", "bag", 1130, name="Plain Red Shoulder Bag"),
                product("plain", "bag", 1810, name="Handbag"),
            ],
        )
        observed(
            g,
            g["candidates"][0],
            "poor",
            axes={**{a: "similar" for a in AXES}, "graphic_motif": "different"},
        )
        observed(g, g["candidates"][1], "partial")
        self.assertEqual(solve([g], 5000)["groups"][0]["selected_id"], "plain")

    def test_bad_image_variant_and_foreground_do_not_supply_visual_evidence(self):
        for changes in [
            dict(status="wrong_variant"),
            dict(foreground_isolated=False),
            dict(status="insufficient_visibility"),
            dict(image_url="https://example.com/old.jpg"),
        ]:
            g = shirt_case()
            p = g["candidates"][1]
            observed(g, p, "close", **changes)
            self.assertIsNone(visual_value(p, g))

    def test_high_fidelity_tail_survives_pruning(self):
        g = group("bag", "bag", [product(str(i), "bag", 100 + i) for i in range(30)])
        for p in g["candidates"]:
            observed(g, p, "poor")
        observed(g, g["candidates"][-1], "close")
        result = solve([g], 5000)
        self.assertEqual(result["groups"][0]["selected_id"], "29")
        self.assertTrue(result["search_bounds"]["truncated"])

    def test_locks_owned_and_hard_constraints_override_soft_visual_order(self):
        g = shirt_case()
        g["locked"] = True
        g["selected_id"] = "bikini"
        self.assertEqual(solve([g], 15000)["groups"][0]["selected_id"], "bikini")
        g["owned"] = True
        self.assertEqual(solve([g], 1)["total_cents"], 0)
        g = shirt_case()
        g["must_match"] = ["color"]
        g["attributes"]["color"] = "blue"
        self.assertFalse(solve([g], 15000)["feasible"])

    def test_small_pool_exhaustive_oracle(self):
        rng = random.Random(71)
        for trial in range(35):
            gs = [
                group(
                    str(i),
                    "bag",
                    [
                        product(f"{i}-{j}", "bag", rng.randint(1, 30) * 100)
                        for j in range(3)
                    ],
                )
                for i in range(3)
            ]
            for g in gs:
                for p in g["candidates"]:
                    observed(g, p, rng.choice(["poor", "partial", "close"]))
            budget = rng.randint(15, 70) * 100
            _, offers, _, _ = _offers(gs, {}, {})
            byid = {o["product"]["id"]: o for o in offers}
            combos = [
                c
                for c in itertools.product(*(g["candidates"] for g in gs))
                if sum(p["price_cents"] for p in c) <= budget
            ]
            result = solve(gs, budget)
            self.assertEqual(result["feasible"], bool(combos))
            if combos:

                def key(c):
                    return (
                        tuple(
                            -sum(byid[p["id"]]["quality"][k] for p in c)
                            for k in range(8)
                        ),
                        sum(p["price_cents"] for p in c),
                    )

                expected = min(combos, key=key)
                self.assertEqual(
                    key(expected),
                    key(
                        [
                            next(
                                p
                                for p in g["candidates"]
                                if p["id"] == g["selected_id"]
                            )
                            for g in result["groups"]
                        ]
                    ),
                )


def png(color="white"):
    out = io.BytesIO()
    Image.new("RGB", (100, 100), color).save(out, format="PNG")
    return out.getvalue()


class ImageExecution(unittest.IsolatedAsyncioTestCase):
    async def test_cached_parallel_equivalence_crop_and_no_title_input(self):
        g = group(
            "shirt",
            "t-shirt",
            [product("a", "t-shirt"), product("b", "t-shirt", 1200)],
            crop=[0.1, 0.2, 0.6, 0.8],
        )
        calls = []

        async def model(messages, **kw):
            calls.append(messages)
            content = messages[1]["content"]
            ref = base64.b64decode(content[1]["image_url"]["url"].split(",", 1)[1])
            with Image.open(io.BytesIO(ref)) as im:
                self.assertEqual(im.size, (50, 60))
            self.assertNotIn("price_cents", json.dumps(messages))
            ids = [
                v["text"].split(": ", 1)[1]
                for v in content
                if v.get("type") == "text" and v["text"].startswith("candidate_id:")
            ]
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "judgments": [
                                dict(
                                    candidate_id=i,
                                    status="assessed",
                                    grade="partial",
                                    axes={a: "similar" for a in AXES},
                                    differences=[],
                                    matching_details=["Same shape"],
                                    uncertain_details=[],
                                    foreground_isolated=True,
                                    precision=dict(
                                        status="UNKNOWN",
                                        same_visible_region=True,
                                        reference=dict(
                                            garment_type="t-shirt",
                                            visibility="adequate",
                                        ),
                                        candidate=dict(
                                            garment_type="t-shirt",
                                            visibility="adequate",
                                        ),
                                        checked_attributes=["type_structure"],
                                        unknowns=["Fixture evidence only"],
                                    ),
                                    surface=dict(
                                        reference="unknown",
                                        candidate="unknown",
                                        relation="unknown",
                                        neckline="similar",
                                        sleeves="unknown",
                                        silhouette="similar",
                                        visibility="visible_region_only",
                                    ),
                                )
                                for i in ids
                            ]
                        }
                    )
                }
            }

        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", side_effect=model),
        ):
            async with VisualSession(png()) as session:
                session.fetch = AsyncMock(return_value=png())
                cold, diag = await session.rank([g])
                warm, wd = await session.rank(cold)
        self.assertEqual(len(calls), 1)
        self.assertEqual(solve(cold, 5000)["purchases"], solve(warm, 5000)["purchases"])
        self.assertEqual(wd["model_calls"], diag["model_calls"])
        self.assertEqual(session.images, {})

    async def test_visual_failure_degrades_without_fabricated_judgment(self):
        g = group("bag", "bag", crop=[0.1, 0.1, 0.8, 0.8])
        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=AsyncMock(side_effect=TimeoutError())),
        ):
            async with VisualSession(png()) as session:
                session.fetch = AsyncMock(return_value=png())
                gs, diag = await session.rank([g])
                warm, wd = await session.rank(gs)
        self.assertIsNone(visual_value(gs[0]["candidates"][0], gs[0]))
        self.assertEqual(diag["errors"][0]["error_type"], "TimeoutError")
        self.assertEqual(wd["model_calls"], 1)
        self.assertTrue(solve(gs, 5000)["feasible"])

    async def test_wrong_selected_variant_is_not_compared(self):
        g = group(
            "bag",
            "bag",
            [
                product(
                    variant_id="red",
                    variant_images={"blue": "https://example.com/blue"},
                )
            ],
            crop=[0.1, 0.1, 0.8, 0.8],
        )
        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=AsyncMock()) as model,
        ):
            async with VisualSession(png()) as session:
                session.fetch = AsyncMock(return_value=png())
                gs, diag = await session.rank([g])
        model.assert_not_awaited()
        self.assertIsNone(visual_value(gs[0]["candidates"][0], gs[0]))

    async def test_no_region_does_not_compare_scene(self):
        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=AsyncMock()) as model,
        ):
            async with VisualSession(png()) as session:
                gs, diag = await session.rank([group("bag", "bag")])
        model.assert_not_awaited()
        self.assertEqual(gs[0]["visual_status"], "unavailable_or_uncertain")


class FeedbackApi(unittest.TestCase):
    def setUp(self):
        self.store = ApiStore()
        app.state.store = self.store
        app.dependency_overrides[require_user] = lambda: "alice"
        self.client = TestClient(app)
        self.store.put("looks", "look", saved([shirt_case()]))

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_explicit_pair_is_resettable_scoped_and_budget_preserved(self):
        r = self.client.post(
            "/api/looks/look/feedback",
            json=dict(
                revision=1,
                component_id="shirt",
                product_id="bikini",
                compared_to="lips",
                action="closer",
            ),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["groups"][0]["selected_id"], "bikini")
        self.assertEqual(r.json()["budget_cents"], 5000)
        reset = self.client.post(
            "/api/looks/look/feedback",
            json=dict(revision=2, component_id="shirt", action="reset"),
        )
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(reset.json()["groups"][0]["selected_id"], "lips")
        self.assertEqual(
            self.client.post(
                "/api/looks/look/feedback",
                json=dict(revision=1, component_id="shirt", action="reset"),
            ).status_code,
            409,
        )

    def test_lower_cost_choice_is_explicit_and_preserves_budget(self):
        r = self.client.post(
            "/api/looks/look/basket-choice", json=dict(revision=1, kind="lower_cost")
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total_cents"], 700)
        self.assertEqual(r.json()["budget_cents"], 5000)

    def test_other_owner_cannot_send_feedback(self):
        app.dependency_overrides[require_user] = lambda: "bob"
        self.assertEqual(
            self.client.post(
                "/api/looks/look/feedback",
                json=dict(revision=1, component_id="shirt", action="reset"),
            ).status_code,
            404,
        )


class SupersededWork(unittest.IsolatedAsyncioTestCase):
    async def test_queued_comparisons_do_not_run_after_newer_edit(self):
        g = group("bag", "bag", crop=[0.1, 0.1, 0.8, 0.8])
        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=AsyncMock()) as model,
        ):
            async with VisualSession(
                png(), is_current=AsyncMock(return_value=False)
            ) as session:
                session.fetch = AsyncMock(return_value=png())
                gs, diag = await session.rank([g])
        model.assert_not_awaited()
        self.assertEqual(diag["errors"][0]["error_type"], "RuntimeError")


class QueryDeduplication(unittest.IsolatedAsyncioTestCase):
    async def test_identical_query_cap_reuses_real_response_within_request(self):
        from src.search import refine
        from src.refinement import PlannerPlan, PlannedQuery

        gs = [group("a", "bag", []), group("b", "bag", [])]
        plan = PlannerPlan(
            queries=[
                PlannedQuery(component_id=g["id"], kind="attributes", query="red bag")
                for g in gs
            ]
        )
        client = type("Client", (), {"aclose": AsyncMock()})()
        caller = AsyncMock(return_value={"results": []})
        with (
            patch("src.search.McpClient", return_value=client),
            patch("src.search.call", caller),
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
        ):
            gs, logs = await refine(gs, 5000, "")
        actual = [c.args[2]["query"] for c in caller.await_args_list]
        self.assertEqual(len(actual), len(set(actual)))
        self.assertTrue(any(l.get("query_cache_hit") for l in logs))


class FeeListingRegression(unittest.TestCase):
    def test_real_cosplay_extra_fee_cannot_fill_required_shoe(self):
        fee = product("fee", "shoe", 100, name="HEUIVZAR Women Shoes Extra fee Black")
        result = solve([group("shoe", "shoe", [fee])], 15000)
        self.assertFalse(result["feasible"])
        self.assertIn(
            "non_product_fee_listing", result["rejected_candidates"][0]["reasons"]
        )
        self.assertEqual(result["missing_components"][0]["category"], "shoe")


class JewelryTypeRegression(unittest.TestCase):
    def test_affirmative_earrings_cannot_satisfy_ring_image_detection(self):
        p = product(
            "earrings",
            "ring",
            900,
            name="Sterling Silver Post Flat Back Earrings for Men Women",
        )
        p.pop("evidence")
        p.update(source="image", detected_category="ring")
        r = solve([group("ring", "ring", [p])], 15000)
        self.assertFalse(r["feasible"])
        self.assertIn("wrong_component_type", r["rejected_candidates"][0]["reasons"])


class SavedListingDowngrade(unittest.TestCase):
    def test_newly_rejected_saved_item_cannot_claim_complete_or_be_silently_swapped(
        self,
    ):
        from src.looks import present_look

        data = saved([group("ring", "ring", [product("old", "ring", 900)])])
        data["groups"][0]["candidates"][0]["name"] = (
            "Sterling Silver Post Flat Back Earrings"
        )
        data["minimum_cents"] = 900
        data["groups"][0]["recovery_stop_reason"] = "eligible_complete_basket_found"
        result = present_look(data)
        self.assertIsNone(result["minimum_cents"])
        self.assertEqual(
            result["groups"][0]["recovery_stop_reason"],
            "saved_selection_rejected_on_review",
        )
        self.assertFalse(result["feasible"])
        self.assertEqual(result["match_status"], "incomplete")
        self.assertIsNone(result["groups"][0]["selected_id"])
        self.assertEqual(result["missing_components"][0]["category"], "ring")
        self.assertIsNone(result["purchase_verification"]["delivered_total_cents"])
        self.assertEqual(data["groups"][0]["selected_id"], "old")
        self.assertTrue(data["feasible"])


class PartialSavedQuantity(unittest.TestCase):
    def test_second_rejected_purchase_retains_first_unit_and_reports_one_missing(self):
        from src.looks import present_look

        gs = [
            group(
                "ring",
                "ring",
                [product("a", "ring", 900), product("b", "ring", 1000)],
                quantity=2,
            )
        ]
        data = saved(gs)
        # Construct the prior valid two-listing saved basket without rerunning the
        # now-changed eligibility check that this read-time regression exercises.
        data["groups"][0]["selected_id"] = "a"
        data["groups"][0]["selected_purchases"] = [
            dict(product_id="a", quantity=1),
            dict(product_id="b", quantity=1),
        ]
        data["purchases"] = [
            dict(
                product_id=p,
                provider="fixture",
                quantity=1,
                owned=False,
                coverage={"ring": 1},
                unit_price_cents=price,
                new_purchase_cents=price,
            )
            for p, price in [("a", 900), ("b", 1000)]
        ]
        data["groups"][0]["candidates"][1]["name"] = "Sterling Silver Earrings"
        result = present_look(data)
        self.assertEqual(result["groups"][0]["selected_id"], "a")
        self.assertEqual(result["missing_components"][0]["missing_quantity"], 1)
        self.assertEqual(result["total_cents"], 900)
        self.assertFalse(result["feasible"])


class ProminencePriority(unittest.TestCase):
    def test_large_costume_wig_precedes_small_shoe_and_override_can_reduce_it(self):
        from src.visual import prominence, region_area

        wig = group("wig", "wig", crop=[0.05, 0.11, 0.47, 0.97])
        shoe = group("shoe", "shoe", crop=[0.47, 0.81, 0.74, 1.0])
        self.assertGreater(prominence(wig), prominence(shoe))
        wig.update(importance_override=True, importance=1)
        self.assertEqual(prominence(wig), 1)
        from src.main import Edit
        from src.looks import apply_patch

        d = saved([wig])
        d = apply_patch(
            d,
            Edit(revision=1, groups=[dict(id="wig", automatic_importance=True)]),
            "alice",
        )
        self.assertFalse(d["groups"][0]["importance_override"])
        self.assertGreater(prominence(d["groups"][0]), 1)
