from support import test_environment

test_environment()

"""Package fixture ideas adapted to production modules. No live providers or vision scores."""

import copy
import itertools
import json
import random
import time
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from src.components import ComponentSpec, CharacterIntent, enrich_groups
from src.basket import solve, residual_caps
from src.eligibility import assess
from src.providers import attach_coverage, ACTIVE_PROVIDERS
from src.refinement import plan_queries
from src.main import app, Edit
from src.auth import require_user
from src.looks import apply_patch
from test_outfits import MemoryStore


def product(pid="p", category="top", price=1000, **extra):
    p = dict(
        id=pid,
        name=f"{category} {pid}",
        price_cents=price,
        currency="USD",
        provider="fixture",
        source="fixture",
        image_url="https://example.com/photo.jpg",
        purchase_url="https://example.com/product?keep=1",
        score=None,
        evidence=dict(
            component_type=category,
            character=None,
            version=None,
            attributes={},
            provenance="fixture_listing",
        ),
    )
    p.update(extra)
    return p


def group(cid="top", category="top", products=None, **extra):
    products = products if products is not None else [product(category=category)]
    data = dict(
        id=cid,
        category=category,
        label=category,
        candidates=products,
        included=True,
        locked=False,
        owned=False,
        selected_id=products[0]["id"] if products else None,
    )
    data.update(extra)
    return enrich_groups([data])[0]


def purchase(**extra):
    d = dict(
        shipping_cents=0,
        tax_cents=0,
        ships_us=True,
        delivery_method="direct",
        size_available=True,
        stock_available=True,
        variant_verified=True,
        identity_verified=False,
        identity_reference="fixture-reference-product",
        variant_id="fixture-variant-M",
        provenance="fixture_verified_quote",
        quote_scope="listing",
        quote_expires_at=time.time() + 3600,
    )
    d.update(extra)
    return d


def saved(groups, budget=5000, intent=None, policy=None):
    return dict(
        id="look",
        uid="alice",
        revision=1,
        name="Fixture look",
        budget_cents=budget,
        initial_budget_cents=budget,
        schema_version=2,
        character_intent=intent or {},
        search_policy=policy or {},
        share_hash=None,
        updated_at=1,
        **solve(groups, budget, intent, policy),
    )


class ComponentAndEligibility(unittest.TestCase):
    def test_costume_schema_and_unknowns(self):
        for category in [
            "wig",
            "armor",
            "shoulder armor",
            "prop",
            "accessory",
            "costume bundle",
        ]:
            c = ComponentSpec(id="c", category=category, quantity=2)
            self.assertEqual(c.quantity, 2)
            self.assertTrue(all(v is None for v in c.attributes.values()))
        with self.assertRaises(ValidationError):
            ComponentSpec(id="c", category="wig", quantity=True)
        with self.assertRaises(ValidationError):
            ComponentSpec(id="c", category="wig", must_match=["color"])
        with self.assertRaises(ValidationError):
            CharacterIntent(confirmed=True)

    def test_reference_bag_label_does_not_make_retrieved_pumps_a_bag(self):
        shoe = product(
            "pumps",
            "shoe",
            price=800,
            name="Women's Pointed Toe Block Heel Pumps, Patent Suede Splicing, Bow Decoration, Slip-On Thick Heel Shoes For Party, Office And Daily Wear",
            evidence={},
            source="image",
            detected_category="bag",
        )
        bag = product(
            "bag",
            "bag",
            price=1200,
            name="Burgundy shoulder handbag",
            evidence={},
            source="image",
            detected_category="bag",
        )
        g = group("bag", "bag", [shoe, bag])
        self.assertFalse(assess(shoe, g)["eligible"])
        self.assertEqual(solve([g], 2000)["groups"][0]["selected_id"], "bag")
        r = solve([group("bag", "bag", [shoe])], 2000)
        self.assertFalse(r["feasible"])
        self.assertEqual(r["missing_components"][0]["component_id"], "bag")
        self.assertIn("wrong_component_type", r["rejected_candidates"][0]["reasons"])

    def test_wrong_reference_type_does_not_override_title_or_explicit_claim(self):
        for category, title in [
            ("shoe", "Red leather shoulder handbag"),
            ("shirt", "Blue denim jeans pants"),
        ]:
            p = product(
                name=title,
                source="image",
                detected_category=category,
                evidence={"component_type": category},
            )
            self.assertFalse(assess(p, group(category=category))["eligible"])
        unknown = product(
            name="Acme style 42", source="image", detected_category="bag", evidence={}
        )
        self.assertTrue(assess(unknown, group(category="bag"))["eligible"])
        shoe_bag = product(
            name="Travel shoe storage bag",
            source="image",
            detected_category="bag",
            evidence={},
        )
        self.assertTrue(assess(shoe_bag, group(category="bag"))["eligible"])

    def test_wrong_shoulder_component_rejected(self):
        g = group("armor", "shoulder armor", [])
        sword = product("sword", "prop", name="Cosplay sword replica")
        self.assertFalse(assess(sword, g)["eligible"])
        title_only = product(
            "sword", "prop", name="Shoulder armor cosplay sword", evidence={}
        )
        self.assertFalse(assess(title_only, g)["eligible"])
        self.assertTrue(assess(product("pauldrons", "shoulder armor"), g)["eligible"])

    def test_wrong_character_and_version_before_ranking(self):
        intent = dict(character="Naruto", version="Shippuden", confirmed=True)
        wrong = product(
            "wrong",
            "jacket",
            price=1,
            name="Karasuno Haikyu jacket",
            score=1,
            evidence={},
        )
        other = product("other", "jacket", name="Naruto Boruto jacket", evidence={})
        g = group("j", "jacket", [wrong, other])
        r = solve([g], 10000, intent)
        self.assertIsNone(r["best_complete_option"])
        self.assertEqual(r["match_status"], "incomplete")
        self.assertIn("conflicting_character", r["rejected_candidates"][0]["reasons"])
        self.assertIn("conflicting_version", r["rejected_candidates"][1]["reasons"])

    def test_unconfirmed_identity_not_inferred(self):
        p = product("plain", "jacket", evidence={})
        g = group("j", "jacket", [p])
        a = assess(p, g, dict(character="Naruto", version=None, confirmed=True))
        self.assertTrue(a["eligible"])
        self.assertIn("character", a["unknown"])
        self.assertEqual(
            solve([g], 5000, dict(character="Naruto", confirmed=False))["match_status"],
            "similar_alternatives",
        )

    def test_must_match_unknown_and_conflict_excluded(self):
        g = group(
            "w", "wig", [], attributes={"color": "turquoise"}, must_match=["color"]
        )
        self.assertFalse(
            assess(product("pink", "wig", name="Pink wig", evidence={}), g)["eligible"]
        )
        self.assertFalse(assess(product("unknown", "wig", evidence={}), g)["eligible"])
        self.assertTrue(
            assess(
                product("right", "wig", name="Turquoise twin tails wig", evidence={}), g
            )["eligible"]
        )

    def test_title_anchor_is_not_visual_identity(self):
        g = group(
            "w",
            "wig",
            [
                product(
                    "w", "wig", name="Turquoise twin tails wig", score=1, evidence={}
                )
            ],
            attributes={"silhouette": "twin tails"},
            must_match=["silhouette"],
        )
        r = solve([g], 5000)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["match_status"], "similar_alternatives")

    def test_foreign_currency_and_conflicting_duplicates(self):
        r = solve([group(products=[product(currency="CNY")])], 5000)
        self.assertFalse(r["feasible"])
        r = solve([group(products=[product(price=500), product(price=1000)])], 5000)
        self.assertFalse(r["feasible"])
        self.assertIn(
            "conflicting_duplicate_listing", r["rejected_candidates"][0]["reasons"]
        )

    def test_no_unverified_external_adapters(self):
        self.assertEqual(set(ACTIVE_PROVIDERS), {"aisum"})


class BasketFixtures(unittest.TestCase):
    def test_quantities_and_one_purchase_line(self):
        r = solve(
            [
                group(
                    "pauldron",
                    "shoulder armor",
                    [product("single", "shoulder armor", price=700)],
                    quantity=2,
                )
            ],
            1400,
        )
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 1400)
        self.assertEqual(len(r["purchases"]), 1)
        self.assertEqual(r["purchases"][0]["quantity"], 2)
        self.assertFalse(solve(r["groups"], 1399)["feasible"])

    def test_pair_unit_does_not_multiply_two_shoes_twice(self):
        r = solve(
            [
                group(
                    "shoes",
                    "shoe",
                    [product("pair", "shoe", price=2500)],
                    quantity=1,
                    unit="pair",
                )
            ],
            2500,
        )
        self.assertEqual(r["total_cents"], 2500)
        self.assertEqual(r["purchases"][0]["quantity"], 1)

    def test_bundle_no_duplicate_purchase(self):
        bundle = product(
            "kit",
            "costume bundle",
            price=2500,
            bundle=True,
            coverage={"coat": 1, "pants": 1, "belt": 1},
            coverage_evidence={
                c: "fixture_verified_parts" for c in ["coat", "pants", "belt"]
            },
        )
        gs = [
            group("coat", "coat", [product("coat", "coat", price=2000), bundle]),
            group("pants", "pants", [product("pants", "pants", price=1000), bundle]),
            group("belt", "belt", [product("belt", "belt", price=500), bundle]),
        ]
        r = solve(gs, 2500)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 2500)
        self.assertEqual(len(r["purchases"]), 1)
        self.assertEqual({g["selected_id"] for g in r["groups"]}, {"kit"})

    def test_bundle_coverage_must_have_evidence(self):
        p = product("kit", "costume bundle", bundle=True, coverage={"top": 1, "wig": 1})
        r = solve([group(products=[p]), group("wig", "wig", [])], 5000)
        self.assertFalse(r["feasible"])
        self.assertIn(
            "bundle_coverage_unconfirmed", r["rejected_candidates"][0]["reasons"]
        )

    def test_costume_title_does_not_imply_hidden_parts(self):
        gs = [group(), group("wig", "wig", [])]
        self.assertEqual(
            attach_coverage(
                [
                    product(
                        "set",
                        "costume bundle",
                        name="Naruto full cosplay costume set",
                        evidence={},
                    )
                ],
                gs,
            ),
            [],
        )
        explicit = attach_coverage(
            [
                product(
                    "set",
                    "costume bundle",
                    name="Cosplay costume set top and wig",
                    evidence={},
                )
            ],
            gs,
        )
        self.assertEqual(explicit[0]["coverage"], {"top": 1, "wig": 1})

    def test_missing_wig_is_incomplete_even_with_money(self):
        r = solve([group(), group("wig", "wig", [])], 100000)
        self.assertFalse(r["feasible"])
        self.assertIsNone(r["best_complete_option"])
        self.assertEqual(
            r["missing_components"],
            [dict(component_id="wig", category="wig", missing_quantity=1)],
        )
        self.assertEqual(r["optional_budget_alternatives"], [])

    def test_owned_zero_locked_actual_cost_and_residual(self):
        gs = [
            group("coat", "coat", [product("coat", "coat", price=8000)], locked=True),
            group("wig", "wig", [product("wig", "wig", price=9000)], owned=True),
            group("belt", "belt", [product("belt", "belt", price=500)]),
        ]
        r = solve(gs, 8500)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 8500)
        self.assertEqual(residual_caps(gs, 10000)["belt"], 2000)

    def test_expensive_anchor_not_rejected_by_equal_split(self):
        gs = [
            group("wig", "wig", [product("wig", "wig", price=8000)]),
            group("belt", "belt", [product("belt", "belt", price=500)]),
            group("top", "top", [product("top", "top", price=500)]),
        ]
        self.assertEqual(residual_caps(gs, 10000)["wig"], 9000)
        self.assertTrue(solve(gs, 10000)["feasible"])

    def test_proposal_improves_found_match_without_budget_mutation(self):
        gs = [
            group(
                products=[
                    product(
                        "red", price=500, evidence={"attributes": {"color": "red"}}
                    ),
                    product(
                        "blue", price=1000, evidence={"attributes": {"color": "blue"}}
                    ),
                ],
                attributes={"color": "blue"},
            )
        ]
        policy = dict(allow_higher_budget=True, max_increase_cents=500)
        r = solve(gs, 500, policy=policy)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 500)
        self.assertEqual(r["original_budget_cents"], 500)
        self.assertFalse(r["budget_changed"])
        self.assertEqual(r["deviations"][0]["attribute"], "color")
        self.assertEqual(r["optional_budget_alternatives"][0]["extra_cents"], 500)
        self.assertTrue(r["optional_budget_alternatives"][0]["requires_consent"])
        self.assertEqual(solve(gs, 500, policy={})["optional_budget_alternatives"], [])

    def test_no_upsell_for_more_expensive_same_match(self):
        gs = [group(products=[product("a", price=500), product("b", price=1000)])]
        self.assertEqual(
            solve(
                gs, 500, policy=dict(allow_higher_budget=True, max_increase_cents=1000)
            )["optional_budget_alternatives"],
            [],
        )

    def test_large_pool_is_bounded_and_scores_not_fabricated(self):
        gs = [
            group(
                str(i), "top", [product(f"{i}-{j}", price=100 + j) for j in range(100)]
            )
            for i in range(8)
        ]
        r = solve(gs, 1000, beam_width=32)
        self.assertTrue(r["feasible"])
        self.assertLessEqual(r["search_bounds"]["retained_offers"], 96)
        self.assertTrue(r["search_bounds"]["truncated"])
        self.assertNotIn("fidelity", r)
        self.assertNotIn("similarity_score", r)

    def test_small_oracle_cost_and_feasibility(self):
        rng = random.Random(33)
        for _ in range(30):
            gs = [
                group(
                    str(i),
                    "top",
                    [
                        product(f"{i}-{j}", price=rng.randrange(100, 1000))
                        for j in range(3)
                    ],
                )
                for i in range(3)
            ]
            budget = rng.randrange(500, 2500)
            minimum = min(
                sum(p["price_cents"] for p in combo)
                for combo in itertools.product(*[g["candidates"] for g in gs])
            )
            r = solve(gs, budget)
            self.assertEqual(r["minimum_cents"], minimum)
            self.assertEqual(r["feasible"], minimum <= budget)


class PurchaseFixtures(unittest.TestCase):
    def test_unknown_stock_is_not_confirmed_and_out_of_stock_rejected(self):
        r = solve(
            [group(products=[product(purchase=purchase(stock_available=None))])], 5000
        )
        self.assertIn(
            "fixture:p:stock_availability", r["purchase_verification"]["unknown_fields"]
        )
        r = solve(
            [group(products=[product(purchase=purchase(stock_available=False))])], 5000
        )
        self.assertFalse(r["feasible"])
        self.assertIn("out_of_stock", r["rejected_candidates"][0]["reasons"])

    def test_similarity_one_is_not_verified_identical(self):
        self.assertEqual(
            solve([group(products=[product(score=1)])], 5000)["match_status"],
            "similar_alternatives",
        )

    def test_identity_and_purchase_status_independent(self):
        p = product(purchase=purchase(identity_verified=True, shipping_cents=None))
        r = solve([group(products=[p])], 5000)
        self.assertEqual(r["match_status"], "verified_identical")
        self.assertEqual(r["purchase_verification"]["status"], "item_subtotal_only")

    def test_variant_unknown_not_identical(self):
        r = solve(
            [
                group(
                    products=[
                        product(
                            purchase=purchase(
                                identity_verified=True, variant_verified=False
                            )
                        )
                    ]
                )
            ],
            5000,
        )
        self.assertNotEqual(r["match_status"], "verified_identical")

    def test_unknown_shipping_tax_destination_size_not_confirmed(self):
        for field in ["shipping_cents", "tax_cents", "ships_us", "size_available"]:
            r = solve(
                [group(products=[product(purchase=purchase(**{field: None}))])],
                5000,
                policy={"budget_basis": "delivered"},
            )
            self.assertFalse(r["feasible"])
            self.assertIsNone(r["best_complete_option"])
            self.assertIsNotNone(r["provisional_complete_option"])
            self.assertIsNone(r["purchase_verification"]["delivered_total_cents"])

    def test_delivery_shipping_break_budget_and_expired_quote(self):
        p = product(price=4500, purchase=purchase(shipping_cents=600))
        r = solve([group(products=[p])], 5000, policy={"budget_basis": "delivered"})
        self.assertFalse(r["feasible"])
        self.assertEqual(r["purchase_verification"]["delivered_total_cents"], 5100)
        p["purchase"]["quote_expires_at"] = time.time() - 1
        self.assertIsNone(
            solve([group(products=[p])], 6000)["purchase_verification"][
                "delivered_total_cents"
            ]
        )

    def test_unavailable_us_size_and_deadline(self):
        for ev, policy in [
            (purchase(ships_us=False), {}),
            (purchase(size_available=False), {"requested_size": "M"}),
            (purchase(arrives_by="2026-12-10"), {"deadline": "2026-12-01"}),
        ]:
            self.assertFalse(
                solve([group(products=[product(purchase=ev)])], 5000, policy=policy)[
                    "feasible"
                ]
            )
        r = solve(
            [group(products=[product(purchase=purchase())])],
            5000,
            policy={"deadline": "2026-12-01"},
        )
        self.assertIsNone(r["purchase_verification"]["delivered_total_cents"])

    def test_same_basket_shipping_charged_once_with_exact_scope(self):
        ev = purchase(
            shipping_cents=500,
            tax_cents=0,
            quote_scope="basket",
            quote_id="q",
            quote_listing_ids=["fixture:a", "fixture:b"],
            quote_quantities={"fixture:a": 1, "fixture:b": 1},
        )
        gs = [
            group("top", "top", [product("a", price=1000, purchase=ev)]),
            group("pants", "pants", [product("b", "pants", price=1000, purchase=ev)]),
        ]
        r = solve(gs, 2500, policy={"budget_basis": "delivered"})
        self.assertTrue(r["feasible"])
        self.assertEqual(r["purchase_verification"]["delivered_total_cents"], 2500)
        gs[1]["candidates"][0]["purchase"] = {
            **ev,
            "quote_quantities": {"fixture:a": 1, "fixture:b": 2},
        }
        self.assertFalse(
            solve(gs, 2500, policy={"budget_basis": "delivered"})["feasible"]
        )


class PlannerFixtures(unittest.IsolatedAsyncioTestCase):
    async def test_valid_plan_preserves_confirmed_anchors(self):
        gs = [
            group(
                "wig",
                "wig",
                [],
                attributes={"color": "turquoise"},
                must_match=["color"],
            )
        ]
        plan = {
            "queries": [
                {
                    "component_id": "wig",
                    "kind": "identity",
                    "query": "Hatsune Miku standard turquoise wig",
                }
            ],
            "bundle_query": "Hatsune Miku standard cosplay costume set",
        }
        with patch(
            "src.refinement.chat",
            new=AsyncMock(return_value={"message": {"content": json.dumps(plan)}}),
        ):
            out, status = await plan_queries(
                gs,
                intent=dict(
                    character="Hatsune Miku", version="standard", confirmed=True
                ),
            )
        self.assertEqual(status, "complete")
        self.assertEqual(out.queries[0].query, plan["queries"][0]["query"])

    async def test_bad_model_outputs_fall_back_without_owning_budget(self):
        gs = [
            group(
                "w", "wig", [], attributes={"color": "turquoise"}, must_match=["color"]
            )
        ]
        for data in [
            {
                "queries": [
                    {"component_id": "w", "kind": "identity", "query": "pink wig"}
                ]
            },
            {"queries": [], "budget_cents": 999999},
            {
                "queries": [
                    {"component_id": "invented", "kind": "attributes", "query": "wig"}
                ]
            },
            {
                "queries": [
                    {
                        "component_id": "w",
                        "kind": "attributes",
                        "query": "Temu turquoise wig",
                    }
                ]
            },
        ]:
            with patch(
                "src.refinement.chat",
                new=AsyncMock(return_value={"message": {"content": json.dumps(data)}}),
            ):
                plan, status = await plan_queries(gs)
            self.assertEqual(status, "unavailable_literal_queries_used")
            self.assertIn("turquoise", plan.queries[0].query)


class ApiStore(MemoryStore):
    def create_job(self, uid, key, data):
        jid = "job-" + key
        try:
            return self.get("jobs", jid, uid)
        except HTTPException:
            pass
        job = dict(
            id=jid,
            uid=uid,
            request=data,
            stage="queued",
            lease_until=0,
            updated_at=time.time(),
        )
        self.put("jobs", jid, job)
        return job

    def looks(self, uid):
        return [
            copy.deepcopy(v)
            for (kind, _), v in self.data.items()
            if kind == "looks" and v["uid"] == uid
        ]


class ApiIntegration(unittest.TestCase):
    def setUp(self):
        self.s = ApiStore()
        app.state.store = self.s
        app.dependency_overrides[require_user] = lambda: "alice"
        self.client = TestClient(app)
        self.reference = patch("src.main.validate_reference", return_value=None)
        self.reference.start()

    def tearDown(self):
        self.reference.stop()
        app.dependency_overrides.clear()

    def test_existing_photo_create_save_owned_lock_reopen_flow(self):
        legacy = dict(
            id="0",
            category="shirt",
            label="white shirt",
            included=True,
            owned=False,
            locked=False,
            selected_id=None,
            candidates=[product("shirt", "shirt", price=1200)],
        )
        # Lifecycle fixture now supplies assessed image evidence. An unavailable
        # garment assessment intentionally cannot make a photographed slot feasible.
        from test_visual_fidelity import observed

        legacy["crop"] = [0.1, 0.1, 0.7, 0.7]
        observed(
            legacy,
            legacy["candidates"][0],
            "close",
            surface=dict(
                reference="plain_visible",
                candidate="plain_visible",
                relation="compatible",
                neckline="similar",
                sleeves="similar",
                silhouette="similar",
                visibility="visible_region_only",
            ),
        )
        from test_precision_policy import evidence

        evidence(legacy)
        with patch("src.search.image", new=AsyncMock(return_value=([legacy], {}))):
            r = self.client.post(
                "/api/looks",
                json={
                    "image_url": "https://example.com/i.jpg",
                    "budget": "20",
                    "request_key": "existing-flow-123",
                },
            )
            self.assertEqual(r.status_code, 202)
            jid = r.json()["id"]
            self.assertEqual(
                self.client.get("/api/jobs/" + jid).json()["stage"], "selecting"
            )
            self.assertEqual(
                self.client.get("/api/jobs/" + jid).json()["stage"], "complete"
            )
        current = self.client.get("/api/looks/" + jid).json()
        self.assertTrue(current["feasible"])
        self.assertEqual(current["total_cents"], 1200)
        r = self.client.patch(
            "/api/looks/" + jid,
            json={
                "revision": 1,
                "groups": [{"id": "0", "owned": True, "locked": True}],
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total_cents"], 0)
        reopened = self.client.get("/api/looks/" + jid).json()
        self.assertTrue(reopened["groups"][0]["locked"])
        self.assertTrue(reopened["groups"][0]["owned"])

    def test_seed_from_mixed_basket_keeps_selected_listing_quantity(self):
        pair = product(
            "pair",
            "armor",
            500,
            bundle=True,
            coverage={"armor": 2},
            coverage_evidence={"armor": "fixture"},
        )
        single = product("single", "armor", 400)
        l = saved([group("armor", "armor", [pair, single], quantity=3)], 1000)
        self.s.put("looks", "look", l)
        r = self.client.post(
            "/api/looks",
            json={
                "image_url": "https://example.com/i.jpg",
                "budget": "20",
                "request_key": "mixed-seed-123",
                "seed_look_id": "look",
                "seed_group_id": "armor",
            },
        )
        self.assertEqual(r.status_code, 202, r.text)
        seed = self.s.get("jobs", r.json()["id"])["request"]["seeds"][0]
        self.assertEqual(seed["quantity"], 1)
        self.assertEqual(
            seed["selected_purchases"], [{"product_id": "single", "quantity": 1}]
        )
        self.assertTrue(solve([seed], 1000)["feasible"])

    def test_missing_costume_parts_job_and_wrong_character(self):
        components = [{"id": "j", "category": "jacket"}, {"id": "w", "category": "wig"}]
        original = [
            dict(
                id="image",
                category="jacket",
                label="jacket",
                included=True,
                owned=False,
                locked=False,
                selected_id=None,
                candidates=[
                    product(
                        "wrong", "jacket", name="Karasuno Haikyu jacket", evidence={}
                    )
                ],
            )
        ]

        async def no_more(groups, *args, **kwargs):
            return groups, [{"provider": "fixture", "status": "empty"}]

        with (
            patch("src.search.image", new=AsyncMock(return_value=(original, {}))),
            patch("src.search.refine", side_effect=no_more),
        ):
            r = self.client.post(
                "/api/looks",
                json={
                    "image_url": "https://example.com/i.jpg",
                    "budget": "100",
                    "request_key": "costume-flow-123",
                    "components": components,
                    "character_intent": {
                        "character": "Naruto",
                        "version": "Shippuden",
                        "confirmed": True,
                    },
                },
            )
            jid = r.json()["id"]
            self.client.get("/api/jobs/" + jid)
            self.client.get("/api/jobs/" + jid)
        look = self.client.get("/api/looks/" + jid).json()
        self.assertFalse(look["feasible"])
        self.assertEqual(
            {m["component_id"] for m in look["missing_components"]}, {"j", "w"}
        )

    def test_budget_increase_requires_explicit_consent(self):
        gs = [
            group(
                products=[
                    product(
                        "red", price=500, evidence={"attributes": {"color": "red"}}
                    ),
                    product(
                        "blue", price=1000, evidence={"attributes": {"color": "blue"}}
                    ),
                ],
                attributes={"color": "blue"},
            )
        ]
        l = saved(
            gs, 500, policy={"allow_higher_budget": True, "max_increase_cents": 500}
        )
        self.s.put("looks", "look", l)
        proposal = l["optional_budget_alternatives"][0]
        denied = self.client.post(
            "/api/looks/look/budget-consent",
            json={
                "revision": 1,
                "proposal_id": proposal["proposal_id"],
                "accepted": False,
            },
        )
        self.assertEqual(denied.status_code, 422)
        self.assertEqual(self.s.get("looks", "look")["budget_cents"], 500)
        accepted = self.client.post(
            "/api/looks/look/budget-consent",
            json={
                "revision": 1,
                "proposal_id": proposal["proposal_id"],
                "accepted": True,
            },
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        result = accepted.json()
        self.assertEqual(result["budget_cents"], 1000)
        self.assertEqual(result["initial_budget_cents"], 500)
        self.assertEqual(result["groups"][0]["selected_id"], "blue")
        self.assertTrue(result["budget_changed"])

    def test_bundle_save_share_copy_never_duplicates_or_exposes_owned(self):
        p = product(
            "kit",
            "costume bundle",
            price=2000,
            bundle=True,
            coverage={"top": 1, "pants": 1},
            coverage_evidence={"top": "fixture", "pants": "fixture"},
        )
        l = saved([group(products=[p]), group("pants", "pants", [p])], 2000)
        self.s.put("looks", "look", l)
        r = self.client.patch(
            "/api/looks/look",
            json={
                "revision": 1,
                "groups": [{"id": "top", "owned": True, "locked": True}],
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total_cents"], 0)
        share = self.client.post("/api/looks/look/share").json()
        pub = self.client.get("/api/shared/" + share["token"]).json()
        self.assertEqual(len(pub["pieces"]), 1)
        self.assertEqual(pub["listed_total_cents"], 2000)
        self.assertNotIn("owned", str(pub))
        clone = self.client.post("/api/versions", json={"token": share["token"]})
        self.assertEqual(clone.status_code, 201, clone.text)
        self.assertEqual(clone.json()["total_cents"], 2000)
        self.assertEqual(len(clone.json()["purchases"]), 1)

    def test_legacy_saved_record_not_rewritten_and_api_isolation(self):
        from test_outfits import look

        old = look()
        self.s.put("looks", "look", old)
        r = self.client.get("/api/looks/look")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.s.get("looks", "look"), old)
        self.assertEqual(
            r.json()["purchase_verification"]["status"], "item_subtotal_only"
        )
        app.dependency_overrides[require_user] = lambda: "bob"
        self.assertEqual(
            self.client.patch(
                "/api/looks/look",
                json={
                    "revision": 1,
                    "add_components": [{"id": "wig", "category": "wig"}],
                },
            ).status_code,
            404,
        )


class AdditionalBoundaries(unittest.TestCase):
    def test_mixed_quantity_bundle_and_single_part(self):
        pair = product(
            "pair",
            "armor",
            price=500,
            bundle=True,
            coverage={"armor": 2},
            coverage_evidence={"armor": "fixture_pair"},
        )
        single = product("single", "armor", price=400)
        r = solve([group("armor", "armor", [pair, single], quantity=3)], 1000)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 900)
        self.assertEqual(len(r["purchases"]), 2)
        l = saved([group("armor", "armor", [pair, single], quantity=3)], 1000)
        renamed = apply_patch(l, Edit(revision=1, name="Mixed basket"), "alice")
        self.assertTrue(renamed["feasible"])
        self.assertEqual(renamed["total_cents"], 900)
        owned = apply_patch(
            renamed, Edit(revision=2, groups=[{"id": "armor", "owned": True}]), "alice"
        )
        self.assertTrue(owned["feasible"])
        self.assertEqual(owned["total_cents"], 0)
        self.assertEqual(len(owned["purchases"]), 2)
        locked_groups = copy.deepcopy(renamed["groups"])
        locked_groups[0]["locked"] = True
        locked_groups.append(group("wig", "wig", [product("wig", "wig", price=100)]))
        self.assertEqual(residual_caps(locked_groups, 1000)["wig"], 100)

    def test_quantity_quote_not_blindly_multiplied(self):
        r = solve(
            [
                group(
                    products=[product(purchase=purchase(shipping_cents=200))],
                    quantity=2,
                )
            ],
            5000,
            policy={"budget_basis": "delivered"},
        )
        self.assertFalse(r["feasible"])
        self.assertIsNone(r["purchase_verification"]["delivered_total_cents"])

    def test_bundle_swap_updates_covered_components_and_preserves_other(self):
        kit = product(
            "kit",
            "costume bundle",
            price=1500,
            bundle=True,
            coverage={"top": 1, "pants": 1},
            coverage_evidence={"top": "fixture", "pants": "fixture"},
        )
        l = saved(
            [
                group(products=[product("top", price=1000), kit]),
                group("pants", "pants", [product("pants", "pants", price=1000)]),
                group("shoe", "shoe", [product("shoe", "shoe", price=500)]),
            ],
            3000,
        )
        r = apply_patch(
            l, Edit(revision=1, groups=[{"id": "top", "selected_id": "kit"}]), "alice"
        )
        self.assertEqual(r["total_cents"], 2000)
        self.assertEqual(r["groups"][1]["selected_id"], "kit")
        self.assertIn("kit", {p["id"] for p in r["groups"][1]["candidates"]})
        self.assertEqual(r["groups"][2]["selected_id"], "shoe")

    def test_bundle_cannot_replace_owned_or_locked_other_piece(self):
        kit = product(
            "kit",
            "costume bundle",
            price=1500,
            bundle=True,
            coverage={"top": 1, "pants": 1},
            coverage_evidence={"top": "fixture", "pants": "fixture"},
        )
        l = saved(
            [
                group(products=[product("top", price=1000), kit]),
                group(
                    "pants",
                    "pants",
                    [product("pants", "pants", price=1000)],
                    locked=True,
                ),
            ],
            3000,
        )
        with self.assertRaises(HTTPException):
            apply_patch(
                l,
                Edit(revision=1, groups=[{"id": "top", "selected_id": "kit"}]),
                "alice",
            )

    def test_edited_selection_survives_name_save_despite_better_evidence(self):
        gs = [
            group(
                products=[
                    product(
                        "blue", price=1000, evidence={"attributes": {"color": "blue"}}
                    ),
                    product(
                        "red", price=500, evidence={"attributes": {"color": "red"}}
                    ),
                ],
                attributes={"color": "blue"},
            )
        ]
        l = saved(gs, 2000)
        l = apply_patch(
            l, Edit(revision=1, groups=[{"id": "top", "selected_id": "red"}]), "alice"
        )
        l = apply_patch(l, Edit(revision=2, name="Kept choice"), "alice")
        self.assertEqual(l["groups"][0]["selected_id"], "red")
        self.assertEqual(l["total_cents"], 500)

    def test_legacy_large_pools_use_bounded_path(self):
        from src.selection import select

        g = dict(
            id="a",
            category="top",
            label="top",
            included=True,
            owned=False,
            locked=False,
            selected_id=None,
            candidates=[product(str(i), price=100 + i) for i in range(100)],
        )
        self.assertEqual(select([g], 1000)["search_bounds"]["strategy"], "bounded_beam")


class SearchIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_actual_coordinator_uses_residual_cap_and_type_filters(self):
        from src.search import refine
        from src.refinement import PlannerPlan, PlannedQuery

        gs = [
            group("wig", "wig", [product("wig", "wig", price=8000)]),
            group("belt", "belt", [product("belt", "belt", price=500)]),
            group("top", "top", [product("top", "top", price=500)]),
        ]
        plan = PlannerPlan(
            queries=[
                PlannedQuery(
                    component_id=g["id"], kind="attributes", query=g["category"]
                )
                for g in gs
            ]
        )
        c = type("Client", (), {"aclose": AsyncMock()})()
        seen = []

        async def call(client, name, args):
            seen.append(args)
            return {
                "results": [],
                "applied_filters": {"max_price": args["max_price"]},
                "ignored_filters": [],
            }

        with (
            patch("src.search.McpClient", return_value=c),
            patch("src.search.call", side_effect=call),
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
        ):
            _, details = await refine(gs, 10000, "", target_ids={"wig"})
        self.assertEqual(next(v["max_price"] for v in seen if v["query"] == "wig"), 90)
        self.assertTrue(
            any(
                v.get("budget_strategy") == "residual_with_remaining_minimum_reserves"
                for v in details
            )
        )

    async def test_wrong_text_components_cannot_enter_basket(self):
        from src.search import refine
        from src.refinement import PlannerPlan, PlannedQuery

        gs = [group("armor", "shoulder armor", [])]
        plan = PlannerPlan(
            queries=[
                PlannedQuery(
                    component_id="armor", kind="attributes", query="shoulder armor"
                )
            ]
        )
        c = type("Client", (), {"aclose": AsyncMock()})()
        raw = {
            "p_key": "sword",
            "product_name": "Cosplay sword prop",
            "product_price": 10,
            "img_url": "https://e.com/i",
            "click_url": "https://e.com/p",
        }
        with (
            patch("src.search.McpClient", return_value=c),
            patch("src.search.call", new=AsyncMock(return_value={"results": [raw]})),
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
        ):
            gs, _ = await refine(gs, 10000, "")
        result = solve(gs, 10000)
        self.assertFalse(result["feasible"])
        self.assertIn(
            "wrong_component_type", result["rejected_candidates"][0]["reasons"]
        )


class VerificationRefresh(unittest.TestCase):
    def test_identity_flags_without_proof_are_not_identical(self):
        ev = purchase(identity_verified=True)
        ev["identity_reference"] = None
        self.assertNotEqual(
            solve([group(products=[product(purchase=ev)])], 5000)["match_status"],
            "verified_identical",
        )

    def test_saved_expired_quote_is_downgraded_without_mutation(self):
        from src.looks import present_look

        l = saved(
            [group(products=[product(purchase=purchase())])],
            5000,
            policy={"budget_basis": "delivered"},
        )
        self.assertTrue(l["feasible"])
        l["groups"][0]["candidates"][0]["purchase"]["quote_expires_at"] = (
            time.time() - 1
        )
        out = present_look(l)
        self.assertFalse(out["feasible"])
        self.assertIsNone(out["best_complete_option"])
        self.assertIsNone(out["purchase_verification"]["delivered_total_cents"])
        self.assertTrue(l["feasible"])

    def test_overlapping_basket_quotes_not_double_charged(self):
        ev = purchase(
            quote_scope="basket",
            quote_id="q1",
            shipping_cents=500,
            quote_listing_ids=["fixture:a", "fixture:b"],
            quote_quantities={"fixture:a": 1, "fixture:b": 1},
        )
        gs = [
            group("top", "top", [product("a", purchase=ev)]),
            group(
                "pants",
                "pants",
                [product("b", "pants", purchase={**ev, "quote_id": "q2"})],
            ),
        ]
        self.assertIsNone(
            solve(gs, 5000)["purchase_verification"]["delivered_total_cents"]
        )

    def test_arbitrary_explicit_identity_conflict(self):
        p = product(
            "wrong",
            "wig",
            evidence={"character": "Cloud Strife", "version": "Advent Children"},
        )
        r = solve(
            [group("wig", "wig", [p])],
            5000,
            intent={"confirmed": True, "character": "Sephiroth", "version": None},
        )
        self.assertEqual(
            r["rejected_candidates"][0]["reasons"], ["conflicting_character"]
        )


class FootwearPairing(unittest.TestCase):
    def test_explicit_pairing_does_not_buy_two_pairs(self):

        l = saved(
            [
                group("left", "shoe", [product("boots", "shoe", price=3000)]),
                group("right", "shoe", [product("other", "shoe", price=3500)]),
            ],
            7000,
        )
        r = apply_patch(
            l, Edit(revision=1, groups=[{"id": "left", "pair_with": "right"}]), "alice"
        )
        self.assertEqual(r["total_cents"], 3000)
        self.assertEqual(len(r["purchases"]), 1)
        self.assertEqual(r["groups"][0]["unit"], "pair")
        self.assertFalse(r["groups"][1]["included"])

    def test_pairing_never_silently_changes_locked_piece(self):
        l = saved(
            [
                group("a", "shoe", [product("boots", "shoe")], locked=True),
                group("b", "shoe", [product("other", "shoe")]),
            ],
            5000,
        )
        with self.assertRaises(HTTPException):
            apply_patch(
                l, Edit(revision=1, groups=[{"id": "a", "pair_with": "b"}]), "alice"
            )


class IntegrationAuditBoundaries(unittest.TestCase):
    def test_provider_statuses_never_claim_pending_sources_are_active(self):
        from src.providers import provider_statuses

        statuses = {s["provider"]: s for s in provider_statuses()}
        self.assertEqual(statuses["aisum"]["status"], "available")
        for name in ["aliexpress", "ebay", "taobao", "temu"]:
            self.assertEqual(statuses[name]["status"], "pending")
            self.assertTrue(statuses[name]["dependency"])
            self.assertNotIn(name, ACTIVE_PROVIDERS)

    def test_firm_budget_removes_suggestions_and_stays_firm_on_save(self):
        gs = [
            group(
                products=[
                    product(
                        "red", price=500, evidence={"attributes": {"color": "red"}}
                    ),
                    product(
                        "blue", price=1000, evidence={"attributes": {"color": "blue"}}
                    ),
                ],
                attributes={"color": "blue"},
            )
        ]
        l = saved(
            gs, 500, policy={"allow_higher_budget": True, "max_increase_cents": 1000}
        )
        self.assertTrue(l["optional_budget_alternatives"])
        firm = apply_patch(
            l,
            Edit(
                revision=1,
                search_policy={"allow_higher_budget": False, "max_increase_cents": 0},
            ),
            "alice",
        )
        self.assertEqual(firm["optional_budget_alternatives"], [])
        renamed = apply_patch(firm, Edit(revision=2, name="Firm cap"), "alice")
        self.assertEqual(renamed["budget_cents"], 500)
        self.assertEqual(renamed["optional_budget_alternatives"], [])

    def test_source_manifest_does_not_claim_unreviewed_ground_truth(self):
        from pathlib import Path

        records = json.loads(
            (
                Path(__file__).resolve().parent.parent / "benchmarks/references.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(len(records), 20)
        self.assertEqual(sum(r["kind"] == "costume" for r in records), 10)
        self.assertEqual(len({r["source_url"] for r in records}), 20)
        for r in records:
            self.assertTrue(r["image_url"].startswith("https://upload.wikimedia.org/"))
            self.assertIsNone(r["human_review"])
            self.assertEqual(r["expected_components"], [])


class IncompletePurchaseDisclosure(unittest.TestCase):
    def test_empty_or_partial_basket_never_claims_complete_delivered_cost(self):
        from src.looks import present_look

        for gs in [
            [group("wig", "wig", [])],
            [group(products=[product(purchase=purchase())]), group("wig", "wig", [])],
        ]:
            l = saved(gs)
            self.assertFalse(l["feasible"])
            self.assertEqual(l["purchase_verification"]["status"], "incomplete_basket")
            self.assertIsNone(l["purchase_verification"]["delivered_total_cents"])
            # Refresh old empty/partial saves that previously claimed a $0 quote.
            l["purchase_verification"].update(
                status="delivered_cost_confirmed", delivered_total_cents=0
            )
            shown = present_look(l)
            self.assertEqual(
                shown["purchase_verification"]["status"], "incomplete_basket"
            )
            self.assertIsNone(shown["purchase_verification"]["delivered_total_cents"])
