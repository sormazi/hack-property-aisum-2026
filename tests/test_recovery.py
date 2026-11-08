from support import test_environment

test_environment()

import unittest
from unittest.mock import AsyncMock, patch
from test_costume_search import group, product, saved
from src.search import refine, recovery_queries
from src.refinement import PlannerPlan, PlannedQuery
from src.basket import solve
from src.inventory import build, report, Observations, inspect_reference
from src.main import Edit
from src.looks import apply_patch


def raw(pid="bag", name="Red shoulder handbag", price=20):
    return dict(
        p_key=pid,
        product_name=name,
        product_price=price,
        img_url="https://example.com/bag.jpg",
        click_url="https://example.com/bag",
    )


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def run_search(self, groups, responses, queries=None, **kwargs):
        client = type("Client", (), {"aclose": AsyncMock()})()
        plan = PlannerPlan(
            queries=[
                PlannedQuery(component_id=g["id"], kind="attributes", query=q)
                for g in groups
                for q in (queries or {}).get(g["id"], [g["label"]])
            ]
        )
        seen = []

        async def call(client, name, args):
            seen.append(args["query"])
            answer = responses(args["query"])
            if isinstance(answer, Exception):
                raise answer
            return {"results": answer}

        with (
            patch("src.search.McpClient", return_value=client),
            patch("src.search.call", side_effect=call),
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
        ):
            gs, logs = await refine(groups, 5000, "", **kwargs)
        return gs, logs, seen

    async def test_zero_initial_bag_recovers(self):
        gs, logs, seen = await self.run_search(
            [group("bag", "bag", [])], lambda q: [raw()]
        )
        result = solve(gs, 5000)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["total_cents"], 2000)
        self.assertNotEqual(result["match_status"], "verified_identical")
        self.assertEqual(gs[0]["retrieval_state"], "matched")
        self.assertIsNone(result["purchase_verification"]["delivered_total_cents"])

    async def test_wrong_type_and_useful_second_query(self):
        g = group("bag", "bag", [product("shoe", "shoe")], label="red shoulder bag")
        qs = {"bag": ["red shoulder bag", "red small shoulder handbag"]}
        gs, logs, seen = await self.run_search(
            [g],
            lambda q: (
                [raw("wrong", "Red pumps shoes")] if q == qs["bag"][0] else [raw()]
            ),
            qs,
        )
        self.assertEqual(seen[:2], qs["bag"])
        self.assertTrue(solve(gs, 5000)["feasible"])
        self.assertIn(
            "wrong_component_type",
            next(l for l in logs if l.get("query"))["rejections"][0]["reasons"],
        )

    async def test_every_missing_beyond_three_attempted_before_second(self):
        groups = [group(str(i), "bracelet", []) for i in range(5)] + [
            group("bag", "bag", [], label="red bag", crop=[0.1, 0.2, 0.4, 0.7])
        ]
        gs, logs, seen = await self.run_search(groups, lambda q: [])
        first = [l["component_id"] for l in logs if l.get("round") == 1]
        self.assertEqual(set(first), {g["id"] for g in groups})
        self.assertEqual(first[0], "bag")
        self.assertTrue(
            all(g["retrieval_state"] == "no_eligible_match_found" for g in gs)
        )
        self.assertFalse(solve(gs, 5000)["feasible"])

    async def test_timeout_does_not_starve_other_missing_component(self):
        groups = [group("bag", "bag", []), group("wig", "wig", [])]
        gs, logs, seen = await self.run_search(
            groups, lambda q: TimeoutError() if "bag" in q else []
        )
        self.assertTrue(
            any(
                l.get("component_id") == "bag" and l.get("status") == "search_failed"
                for l in logs
            )
        )
        self.assertIn("wig", seen)
        self.assertEqual(gs[0]["retrieval_state"], "search_failed")

    async def test_exhausted_allowance_preserves_missing(self):
        gs, logs, seen = await self.run_search(
            [group("bag", "bag", [])], lambda q: [], max_calls=0
        )
        self.assertEqual(seen, [])
        self.assertEqual(gs[0]["retrieval_state"], "detected_but_not_searched")
        self.assertEqual(gs[0]["recovery_stop_reason"], "search_allowance_exhausted")
        self.assertFalse(solve(gs, 5000)["feasible"])

    async def test_inventory_failure_is_not_an_invented_observation(self):
        with (
            patch("src.inventory.config.MODEL", "deepseek-v4.1-flash"),
            patch("src.inventory.config.OPENAI_BASE_URL", "https://acts.aedi.ai/v1"),
            patch("src.inventory.chat", new=AsyncMock(side_effect=TimeoutError())),
        ):
            data = await inspect_reference("https://example.com/reference")
        self.assertEqual(data["status"], "unavailable")
        self.assertEqual(data["components"], [])


class InventoryAndBasket(unittest.TestCase):
    def test_nearby_jewelry_review_never_auto_merges(self):
        gs = build(
            [
                group("a", "bracelet", crop=[0.25, 0.67, 0.3, 0.685]),
                group("b", "bracelet", crop=[0.25, 0.68, 0.3, 0.704]),
                group("c", "bracelet", crop=[0.61, 0.69, 0.66, 0.71]),
            ]
        )
        r = report(gs)
        self.assertEqual(len(r["relationships"]), 1)
        self.assertEqual(r["relationships"][0]["component_ids"], ["a", "b"])
        self.assertEqual(sum(g["included"] for g in gs), 3)
        separate = apply_patch(
            saved(gs),
            Edit(revision=1, groups=[dict(id="a", distinct_from=["b"])]),
            "alice",
        )
        self.assertEqual(report(separate["groups"])["relationships"], [])
        merged = apply_patch(
            saved(gs), Edit(revision=1, groups=[dict(id="a", merge_with="b")]), "alice"
        )
        self.assertEqual(sum(g["included"] for g in merged["groups"]), 2)
        self.assertTrue(next(g for g in merged["groups"] if g["id"] == "c")["included"])

    def test_overlapping_regions_and_opposite_wrists(self):
        gs = build(
            [
                group("a", "bracelet", crop=[0.2, 0.6, 0.3, 0.7]),
                group("b", "bracelet", crop=[0.2, 0.6, 0.3, 0.7]),
                group("c", "bracelet", crop=[0.7, 0.6, 0.8, 0.7]),
            ]
        )
        self.assertEqual(
            report(gs)["relationships"][0]["reason"], "overlapping_regions"
        )
        self.assertEqual(len(report(gs)["relationships"]), 1)

    def test_missing_observation_added_and_unknowns_preserved(self):
        obs = Observations.model_validate(
            {
                "components": [
                    {
                        "category": "bag",
                        "label": "red shoulder bag",
                        "crop": [0.2, 0.3, 0.4, 0.7],
                        "features": {"color": "red", "strap_style": "shoulder"},
                    }
                ]
            }
        )
        gs = build([group("top", "top")], obs.model_dump())
        bag = next(g for g in gs if g["category"] == "bag")
        self.assertFalse(bag["reference_detected"])
        self.assertIsNone(bag["reference_features"]["pattern"])
        self.assertEqual(report(gs)["completeness"], "not_verified")

    def test_prominent_required_bag_precedes_optional_jewelry(self):
        gs = [
            group("bag", "bag", [product("bag", "bag", 4000)], importance=3),
            group(
                "bracelet", "bracelet", [product("j", "bracelet", 2000)], required=False
            ),
        ]
        result = solve(gs, 5000)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["total_cents"], 4000)
        self.assertEqual(result["groups"][0]["selected_id"], "bag")
        gs[1]["required"] = True
        self.assertFalse(solve(gs, 5000)["feasible"])

    def test_broadening_preserves_confirmed_anchors_without_invented_burgundy(self):
        g = group(
            "bag",
            "bag",
            [],
            label="red shoulder bag",
            attributes={"color": "red"},
            must_match=["color"],
        )
        qs = recovery_queries(
            g,
            ["shoulder bag"],
            {"confirmed": True, "character": "Alice", "version": "Movie"},
        )
        self.assertTrue(all("Alice" in q and "Movie" in q and "red" in q for q in qs))
        self.assertFalse(any("burgundy" in q for q in qs))
        self.assertTrue(any("underarm" in q for q in qs))


class RecoveryApi(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from src.main import app
        from src.auth import require_user
        from test_costume_search import ApiStore

        self.app = app
        self.store = ApiStore()
        app.state.store = self.store
        app.dependency_overrides[require_user] = lambda: "alice"
        self.client = TestClient(app)
        self.store.put("looks", "look", saved([group("bag", "bag", [])]))

    def tearDown(self):
        self.app.dependency_overrides.clear()

    def test_recovery_uses_same_look_and_budget_and_enforces_revision(self):
        async def found(gs, *args, **kw):
            gs[0]["candidates"] = [product("bag", "bag", 2000)]
            return gs, [{"component_id": "bag", "query": "red shoulder bag"}]

        with patch("src.search.refine", side_effect=found):
            r = self.client.post(
                "/api/looks/look/recover", json={"revision": 1, "component_id": "bag"}
            )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["budget_cents"], 5000)
        self.assertTrue(r.json()["feasible"])
        self.assertEqual(
            self.client.post(
                "/api/looks/look/recover", json={"revision": 1}
            ).status_code,
            409,
        )

    def test_timeout_releases_lease_and_new_revision_can_retry(self):
        with patch("src.search.refine", new=AsyncMock(side_effect=TimeoutError())):
            r = self.client.post("/api/looks/look/recover", json={"revision": 1})
        self.assertEqual(r.status_code, 503)
        data = self.store.get("looks", "look")
        self.assertEqual(data["recovery_lease_until"], 0)
        self.assertEqual(data["budget_cents"], 5000)
        self.assertEqual(data["groups"][0]["candidates"], [])
        data["manual_recovery_runs"] = 3
        self.store.put("looks", "look", data)
        self.assertEqual(
            self.client.post(
                "/api/looks/look/recover", json={"revision": data["revision"]}
            ).status_code,
            429,
        )

    def test_concurrent_edit_preserved_without_stale_recovery(self):
        async def editing(gs, *args, **kw):
            data = self.store.get("looks", "look")
            data.update(name="Newer name", revision=data["revision"] + 1)
            self.store.put("looks", "look", data)
            return gs, []

        with patch("src.search.refine", side_effect=editing):
            r = self.client.post("/api/looks/look/recover", json={"revision": 1})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.store.get("looks", "look")["name"], "Newer name")
        self.assertNotIn("recovery_conflict", self.store.get("looks", "look"))

    def test_ownership_and_invalid_reference_fields(self):
        from src.auth import require_user

        self.app.dependency_overrides[require_user] = lambda: "bob"
        self.assertEqual(
            self.client.post(
                "/api/looks/look/recover", json={"revision": 1}
            ).status_code,
            404,
        )
        self.app.dependency_overrides[require_user] = lambda: "alice"
        self.assertEqual(
            self.client.patch(
                "/api/looks/look",
                json={
                    "revision": 1,
                    "groups": [{"id": "bag", "reference_features": {"made_up": "red"}}],
                },
            ).status_code,
            422,
        )


class ReferenceEvidence(unittest.TestCase):
    def test_title_claims_favor_small_shoulder_bag_and_report_tote_difference(self):
        from src.eligibility import assess

        g = group(
            "bag",
            "bag",
            [
                product("tote", "bag", 1000, name="Red large tote bag"),
                product("small", "bag", 1200, name="Red small shoulder handbag"),
            ],
            reference_features={
                "color": "red",
                "strap_style": "single shoulder strap",
                "proportions": "small relative to torso",
            },
        )
        result = solve([g], 2000)
        self.assertEqual(result["groups"][0]["selected_id"], "small")
        self.assertNotEqual(result["match_status"], "verified_identical")
        tote = assess(g["candidates"][0], g)
        self.assertTrue(
            any(d["attribute"] == "reference_proportions" for d in tote["deviations"])
        )
        self.assertIn("reference_strap_style", tote["unknown"])


class BundleRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_bundle_query_preserved_and_purchase_counted_once(self):
        gs = [group("wig", "wig", []), group("top", "top", [])]
        plan = PlannerPlan(
            queries=[
                PlannedQuery(
                    component_id=g["id"], kind="attributes", query=g["category"]
                )
                for g in gs
            ],
            bundle_query="cosplay costume set wig top",
        )
        seen = []

        async def call(client, name, args):
            seen.append(args["query"])
            return {
                "results": [raw("bundle", "Cosplay costume set wig top", 30)]
                if args["query"] == plan.bundle_query
                else []
            }

        client = type("Client", (), {"aclose": AsyncMock()})()
        with (
            patch("src.search.McpClient", return_value=client),
            patch("src.search.call", side_effect=call),
            patch(
                "src.search.plan_queries",
                new=AsyncMock(return_value=(plan, "complete")),
            ),
        ):
            gs, logs = await refine(gs, 5000, "")
        result = solve(gs, 5000)
        self.assertIn(plan.bundle_query, seen)
        self.assertTrue(result["feasible"])
        self.assertEqual(len(result["purchases"]), 1)
        self.assertEqual(result["total_cents"], 3000)


class IndependentRegions(unittest.TestCase):
    def test_approximate_model_wrist_boxes_do_not_add_duplicate_bracelets(self):
        gs = [
            group("a", "bracelet", crop=[0.256, 0.682, 0.303, 0.703]),
            group("b", "bracelet", crop=[0.255, 0.674, 0.299, 0.684]),
            group("c", "bracelet", crop=[0.614, 0.690, 0.663, 0.707]),
        ]
        obs = {
            "components": [
                {
                    "category": "bracelet",
                    "label": "left wrist band",
                    "crop": [0.35, 0.64, 0.42, 0.69],
                    "features": {},
                    "uncertainties": ["May be stacked"],
                },
                {
                    "category": "bracelet",
                    "label": "right wrist band",
                    "crop": [0.57, 0.64, 0.64, 0.69],
                    "features": {},
                },
            ]
        }
        built = build(gs, obs)
        self.assertEqual(len(built), 3)
        self.assertTrue(all(g["included"] for g in built))
        self.assertEqual(sum(g.get("independent_crop") is not None for g in built), 2)
        self.assertEqual(report(built)["completeness"], "not_verified")
