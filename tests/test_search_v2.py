from support import test_environment

test_environment()
import asyncio
import copy
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from src.search_v2.encoder import RequestEmbeddings, cache_key, crop_bytes
from src.search_v2.shortlist import shortlist, cosine, correspondence
from src.search_v2.policy import decision
from src.search_v2.feedback import delivered, require_delivered, event
from src.search_v2.benchmark import metrics, validate_annotations
from src.search_v2.ranker import fit, Ranker, validate_split
from test_costume_search import group, product, saved
from test_visual_fidelity import png
from test_precision_policy import evidence
from test_close_alternatives import critical


class NeuralShortlist(unittest.TestCase):
    def test_relevant_retained_duplicate_removed_and_diversity(self):
        g = group(
            "c",
            "sweater",
            [
                product("wrong", "shoe", 100),
                product("a", "sweater", 100),
                product("a", "sweater", 100),
                product("b", "sweater", 200),
                product("c", "sweater", 300),
            ],
        )
        chosen, _ = shortlist(
            g,
            [1.0, 0.0],
            {
                "wrong": [1.0, 0.0],
                "a": [1.0, 0.0],
                "b": [0.999, 0.001],
                "c": [0.9, 0.4],
            },
            k=2,
        )
        self.assertEqual(chosen[0]["id"], "a")
        self.assertEqual(len({p["id"] for p in chosen}), 2)
        self.assertNotIn("wrong", [p["id"] for p in chosen])
        self.assertTrue(all(not decision(p, g)["eligible"] for p in chosen))

    def test_invalid_vectors_rejected(self):
        for a, b in [([float("nan")], [1]), ([0], [1]), ([1, 2], [1])]:
            with self.assertRaises(ValueError):
                cosine(a, b)

    def test_cache_scopes_content_crop_encoder_policy_and_erasure(self):
        class Encoder:
            version = "test-encoder"

            def encode(self, images):
                return [[float(i.width), float(i.height)] for i in images]

        c = RequestEmbeddings(Encoder(), "policy")
        raw = png()
        a = c.batch([(raw, None, True), (raw, None, False)])
        self.assertEqual(len(c.private), 1)
        self.assertEqual(len(c.public), 1)
        self.assertEqual(a[0], a[1])
        c.batch([(raw, None, True)])
        self.assertEqual(c.hits, 1)
        self.assertEqual(
            len(
                {
                    cache_key(raw, box, e, p)
                    for box, e, p in [
                        (None, "a", "p"),
                        ([0, 0, 0.5, 0.5], "a", "p"),
                        (None, "b", "p"),
                        (None, "a", "q"),
                    ]
                }
            ),
            4,
        )
        c.clear()
        self.assertFalse(c.private or c.public)
        with self.assertRaises(ValueError):
            crop_bytes(raw, [0, 0, 2, 1])

    def test_unknown_metadata_has_neutral_features(self):
        self.assertEqual(correspondence({}, {}, 0.6), [0.6, 0, 0, 0, 0])


class CentralPolicy(unittest.TestCase):
    def test_recorded_supported_alternative_and_failed_assessment(self):
        from src.visual_contract import parse_comparison
        from test_visual_fidelity import observed

        f = json.loads(
            (
                Path(__file__).parent
                / "fixtures/actual-sweatshirt-supported-evidence.json"
            ).read_text()
        )
        row = f["row"]
        pid = row["candidate_id"]
        valid, issues, _ = parse_comparison(
            dict(message=dict(content=json.dumps(dict(judgments=[row])))),
            "sweatshirt",
            [pid],
        )
        self.assertFalse(issues)
        g = group(
            "c",
            "sweatshirt",
            [product(pid, "sweatshirt", 400, name=f["name"], image_url=f["image_url"])],
            crop=f["crop"],
        )
        p = g["candidates"][0]
        j = valid[pid][0]
        observed(g, p, j.grade, **j.model_dump(exclude={"candidate_id", "grade"}))
        self.assertTrue(decision(p, g)["eligible"])
        from src.basket import solve

        g["_search_v2"] = True
        self.assertEqual(solve([g], 15000)["total_cents"], 400)
        p["image_url"] = "https://example.com/changed.jpg"
        self.assertFalse(decision(p, g)["eligible"])

    def test_explicit_graphic_construction_and_fit_still_rejected(self):
        for attribute, ref, cand in [
            ("graphics", "plain", "slogan"),
            ("construction", "button-front", "graphic tee"),
            ("fit", "fitted", "extreme_baggy"),
            ("pattern", "plain red", "number 96"),
        ]:
            g = evidence(
                group("c", "shirt", [product("p", "shirt", 400)], crop=[0, 0, 1, 1]),
                differences=[critical(attribute, ref, cand)],
            )
            self.assertEqual(decision(g["candidates"][0], g)["state"], "contradiction")


class FeedbackLedger(unittest.TestCase):
    def setUp(self):
        self.look = dict(
            id="look",
            uid="alice",
            revision=1,
            groups=[
                group("c", "bag", [product("a", "bag", 400), product("b", "bag", 500)])
            ],
        )
        self.g = self.look["groups"][0]

    def test_delivery_dedup_order_and_reference_scope(self):
        delivered(self.look, self.look)
        delivered(self.look, self.look)
        rows = self.look["_feedback_foundation"]["deliveries"]
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["position"] for r in rows], [0, 1])
        self.assertIsNone(rows[0]["visible_on_screen"])
        require_delivered(self.look, self.g, ["a", "b"])
        self.g["candidates"][0]["variant_id"] = "new"
        with self.assertRaises(ValueError):
            require_delivered(self.look, self.g, ["a"])
        with self.assertRaises(ValueError):
            require_delivered(self.look, self.g, ["foreign"])

    def test_events_deduplicate_no_training_and_no_unseen_negatives(self):
        event(self.look, "closer", self.g, "a", "b")
        event(self.look, "closer", self.g, "a", "b")
        log = self.look["_feedback_foundation"]
        self.assertEqual(len(log["events"]), 1)
        self.assertFalse(log["training_enabled"])
        self.assertFalse(log["events"][0]["training_eligible"])
        self.assertNotIn("negative", log["events"][0])


class TrainingAndEvaluation(unittest.TestCase):
    @unittest.skipUnless(
        importlib.util.find_spec("numpy"),
        "Install requirements-neural.txt for offline ranker training tests",
    )
    def test_pairwise_training_safe_loading_and_leakage(self):
        # Explicitly synthetic: tests plumbing, not real accuracy.
        rows = [
            dict(
                permission="synthetic",
                reviewed=True,
                signal="explicit_pair",
                reference_id="r",
                product_family="f",
                preferred=[0.9, 1, 0, 0, 0],
                other=[0.1, -1, 0, 0, 0],
            )
        ]
        artifact = fit(rows, encoder="e")
        m = Ranker(artifact)
        self.assertGreater(m.score(rows[0]["preferred"]), m.score(rows[0]["other"]))
        self.assertEqual(artifact, fit(rows, encoder="e"))
        with self.assertRaises(ValueError):
            validate_split(rows, rows)
        with self.assertRaises(ValueError):
            fit([dict(rows[0], permission="unknown")], encoder="e")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "model.json"
            p.write_text(json.dumps(artifact))
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                Ranker.load_validated(p, digest, "e")
            artifact["validation"] = dict(approved=True, report="independent-report")
            p.write_text(json.dumps(artifact))
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            Ranker.load_validated(p, digest, "e")
            with self.assertRaises(ValueError):
                Ranker.load_validated(p, "bad", "e")

    def test_small_samples_have_no_distribution_or_fabricated_cost(self):
        m = metrics(
            [dict(total_seconds=42, first_useful_seconds=None, selected=0, required=3)]
        )
        self.assertIsNone(m["p95_seconds"])
        self.assertIsNone(m["cost_per_useful_result"])
        self.assertEqual(m["coverage"], 0)

    def test_annotations_reject_fabricated_review_and_split_leakage(self):
        row = dict(
            schema_version="outfit-benchmark-v1",
            id="r",
            reference_path="private.jpg",
            permission="explicit",
            permission_evidence="user test authorization",
            review_status="pending",
            split="development",
            product_families=["f"],
            budget_cents=15000,
            components=[],
        )
        validate_annotations([row])
        with self.assertRaises(ValueError):
            validate_annotations([dict(row, review_status="human_reviewed")])
        with self.assertRaises(ValueError):
            validate_annotations([row, dict(row, id="s", split="held_out")])


class NeuralSessionFailures(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_encoder_preserves_legacy_order_not_verification(self):
        from src.search_v2.session import NeuralSession

        g = group("c", "bag", [product("a", "bag", 400)])
        with patch(
            "src.search_v2.session.encoder",
            AsyncMock(side_effect=RuntimeError("missing weights")),
        ):
            async with NeuralSession(png(), mode="on") as s:
                result = await s.shortlist_pool(g, g["candidates"], png(), {}, {})
                self.assertEqual(result, g["candidates"])
                self.assertFalse(decision(result[0], g)["eligible"])
                self.assertEqual(
                    s.telemetry["neural"]["status"],
                    "legacy_fallback_encoder_unavailable",
                )


class ParallelRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_missing_components_fair_bounded_and_errors_recorded(self):
        from src.search_v2.retrieval import recover
        from src.mcp_client import McpError

        active = peak = 0
        seen = []

        async def call(client, name, args):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            seen.append(args["query"])
            await asyncio.sleep(0.001)
            active -= 1
            if "ring" in args["query"]:
                raise TimeoutError()
            return {"products": []}

        groups = [
            group(str(i), category, [], reference_features={"color": "red"})
            for i, category in enumerate(["bag", "hat", "ring", "sock"])
        ]
        attempts = set()
        output, logs = await recover(
            groups, 15000, {}, {}, None, call, max_calls=4, attempted=attempts
        )
        self.assertEqual(len(logs), 4)
        self.assertLessEqual(peak, 2)
        self.assertEqual({r["component_id"] for r in logs}, {"0", "1", "2", "3"})
        self.assertTrue(any(r["status"] == "search_failed" for r in logs))
        self.assertTrue(all(not g.get("selected_id") for g in output))
        _, again = await recover(
            groups, 15000, {}, {}, None, call, max_calls=4, attempted=attempts
        )
        self.assertFalse(again)  # single normalized query per simple label

    async def test_preserves_fixed_purchases(self):
        from src.search_v2.retrieval import recover

        groups = [
            group("a", "bag", [product("p", "bag", 900)], locked=True),
            group("b", "pants", [product("q", "pants", 1000)], owned=True),
        ]
        call = AsyncMock()
        result, logs = await recover(groups, 15000, {}, {}, None, call)
        self.assertFalse(logs)
        call.assert_not_awaited()
        self.assertEqual(result, groups)


class FeedbackApiBoundaries(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from src.main import app
        from src.auth import require_user
        from test_outfits import MemoryStore

        self.app = app
        self.auth = require_user
        self.store = MemoryStore()
        self.previous = getattr(app.state, "store", None)
        app.state.store = self.store
        app.dependency_overrides[require_user] = lambda: "alice"
        self.client = TestClient(app)
        from test_visual_fidelity import shirt_case

        self.store.put("looks", "look", saved([shirt_case()]))

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.app.state.store = self.previous

    def test_delivery_private_owner_and_stale_candidate(self):
        response = self.client.get("/api/looks/look")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_feedback_foundation", response.json())
        look = self.store.get("looks", "look")
        self.assertTrue(look["_feedback_foundation"]["deliveries"])
        look["groups"][0]["candidates"][0]["image_url"] = (
            "https://example.com/changed.jpg"
        )
        self.store.put("looks", "look", look)
        response = self.client.post(
            "/api/looks/look/feedback",
            json=dict(
                revision=1,
                component_id="shirt",
                product_id=look["groups"][0]["candidates"][0]["id"],
                compared_to=look["groups"][0]["candidates"][1]["id"],
                action="closer",
            ),
        )
        self.assertEqual(response.status_code, 409)
        self.app.dependency_overrides[self.auth] = lambda: "bob"
        self.assertEqual(self.client.get("/api/looks/look").status_code, 404)
        self.assertEqual(
            self.client.post(
                "/api/looks/look/feedback",
                json=dict(revision=1, component_id="shirt", action="reset"),
            ).status_code,
            404,
        )


class ShadowCompatibility(unittest.IsolatedAsyncioTestCase):
    async def test_shadow_scores_without_reordering_or_model_calls(self):
        from src.search_v2.session import NeuralSession

        class Encoder:
            version = "test"

            def encode(self, images):
                return [[1.0, 0.0] for _ in images]

        g = group(
            "c",
            "bag",
            [product("a", "bag", 400), product("b", "bag", 500)],
            crop=[0, 0, 1, 1],
        )
        with patch("src.search_v2.session.encoder", AsyncMock(return_value=Encoder())):
            async with NeuralSession(png(), mode="shadow") as s:
                s.fetch = AsyncMock(return_value=png())
                result = await s.shortlist_pool(g, g["candidates"], png(), {}, {})
                self.assertEqual(result, g["candidates"])
                self.assertEqual(s.telemetry["model_calls"], 0)
                self.assertEqual(s.telemetry["neural"]["status"], "scored")
            self.assertFalse(s.embedding_cache.private or s.embedding_cache.public)

    async def test_photo_free_components_keep_existing_eligibility(self):
        from src.search_v2.session import run

        gs = [group("c", "bag", [product("a", "bag", 400)])]
        fake = AsyncMock(return_value=(gs, {"quality_controller": {}}, [], []))
        with (
            patch.dict("os.environ", {"SEARCH_V2_MODE": "on"}),
            patch("src.controller.run", fake),
        ):
            await run(dict(groups=gs, request=dict(budget_cents=15000)))
        self.assertFalse(fake.call_args.args[0]["groups"][0].get("_search_v2"))


class ObservableCorrespondence(unittest.TestCase):
    def test_type_color_only_is_unverified_but_observed_shape_can_support_alternative(
        self,
    ):
        g = evidence(group("c", "bag", [product("p", "bag", 400)], crop=[0, 0, 1, 1]))
        p = g["candidates"][0]
        v = p["visual"]["c"]
        v["axes"] = {k: "unknown" for k in v["axes"]}
        v["axes"].update(type_structure="similar", color_placement="similar")
        with patch(
            "src.search_v2.policy.component",
            return_value=dict(
                status="MATCH", reason="supported", unknowns=["hidden body"]
            ),
        ):
            self.assertEqual(decision(p, g)["state"], "unverified")
            v["axes"]["distinctive_details"] = "similar"
            self.assertTrue(decision(p, g)["eligible"])
