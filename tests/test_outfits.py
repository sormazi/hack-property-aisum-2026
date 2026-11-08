from support import test_environment

test_environment()

import asyncio
import copy
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from src.products import cents, normalize
from src.selection import select
from src.looks import apply_patch, public_snapshot
from src.main import app, Edit
from src.auth import require_user
from src.jobs import advance
from src.mcp_client import McpError
from src import search


def p(key, price):
    return dict(
        id=key,
        name=key,
        price_cents=price,
        currency="USD",
        image_url="https://example.com/i.jpg",
        purchase_url="https://example.com/p?tag=keep",
        score=0.8,
        source="image",
    )


def group(key, products, **kw):
    return dict(
        id=key,
        category="shoe",
        label="brown shoe",
        included=True,
        locked=False,
        owned=False,
        selected_id=products[0]["id"] if products else None,
        candidates=products,
        **kw,
    )


def look():
    return dict(
        id="a",
        uid="alice",
        name="Work look",
        budget_cents=1000,
        revision=1,
        groups=[
            group("0", [p("shoe", 500), p("shoe2", 650)]),
            group("1", [p("coat", 400)]),
        ],
    )


class Selection(unittest.TestCase):
    def test_feasible_and_minimum(self):
        gs = [
            group("a", [p("a", 800), p("b", 400)]),
            group("b", [p("c", 600), p("d", 300)]),
        ]
        r = select(gs, 1000)
        self.assertTrue(r["feasible"])
        self.assertLessEqual(r["total_cents"], 1000)
        self.assertEqual(r["minimum_cents"], 700)
        r = select(gs, 699)
        self.assertFalse(r["feasible"])
        self.assertEqual(r["minimum_cents"], 700)
        self.assertEqual(r["total_cents"], 700)

    def test_locked_owned(self):
        gs = [group("a", [p("a", 800), p("b", 400)]), group("b", [p("c", 300)])]
        gs[0]["locked"] = True
        self.assertFalse(select(gs, 1000)["feasible"])
        gs[0]["owned"] = True
        r = select(gs, 300)
        self.assertTrue(r["feasible"])
        self.assertEqual(r["groups"][0]["selected_id"], "a")
        self.assertEqual(r["total_cents"], 300)

    def test_duplicate(self):
        self.assertFalse(
            select([group("a", [p("same", 1)]), group("b", [p("same", 1)])], 100)[
                "feasible"
            ]
        )
        r = select(
            [group("a", [p("same", 1), p("other", 2)]), group("b", [p("same", 1)])], 100
        )
        self.assertEqual(r["total_cents"], 3)

    def test_empty(self):
        self.assertIsNone(select([group("a", [])], 100)["minimum_cents"])

    def test_prices(self):
        for bad in [
            None,
            True,
            "$10",
            "1,000",
            "NaN",
            "Infinity",
            float("nan"),
            -1,
            1.001,
        ]:
            with self.assertRaises(ValueError):
                cents(bad)
        self.assertEqual(cents("19.99"), 1999)
        self.assertEqual(cents(0), 0)

    def test_normalization(self):
        valid = dict(
            p_key="a",
            product_name="Coat",
            product_price=12.34,
            img_url="https://e.com/i",
            click_url="https://e.com/p?tag=x",
            score=0.8,
        )
        rows = normalize(
            [
                valid,
                valid,
                {**valid, "p_key": "b", "product_price": None},
                {**valid, "p_key": "c", "click_url": "javascript:alert(1)"},
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price_cents"], 1234)
        self.assertEqual(rows[0]["purchase_url"], valid["click_url"])

    def test_rejected_swap(self):
        with self.assertRaises(HTTPException) as ctx:
            apply_patch(
                look(),
                Edit(revision=1, groups=[dict(id="0", selected_id="shoe2")]),
                "alice",
            )
        self.assertEqual(ctx.exception.status_code, 409)

    def test_allowed_swap(self):
        a = look()
        a["budget_cents"] = 1100
        r = apply_patch(
            a, Edit(revision=1, groups=[dict(id="0", selected_id="shoe2")]), "alice"
        )
        self.assertEqual(r["total_cents"], 1050)
        self.assertEqual(r["groups"][1]["selected_id"], "coat")

    def test_owned_persistence_and_lock(self):
        r = apply_patch(
            look(),
            Edit(revision=1, groups=[dict(id="0", owned=True, locked=True)]),
            "alice",
        )
        self.assertEqual(r["total_cents"], 400)
        with self.assertRaises(HTTPException):
            apply_patch(
                r, Edit(revision=2, groups=[dict(id="0", selected_id="shoe2")]), "alice"
            )

    def test_isolation_share(self):
        with self.assertRaises(HTTPException):
            apply_patch(look(), Edit(revision=1), "bob")
        a = look()
        a.update(reference_url="private image", email="private email", secret="no")
        s = public_snapshot(a)
        self.assertEqual(set(s), {"name", "currency", "pieces", "listed_total_cents"})
        self.assertNotIn("uid", str(s))
        self.assertNotIn("owned", str(s))
        self.assertNotIn("reference", str(s))
        self.assertEqual(s["listed_total_cents"], 900)

    def test_stale_revision(self):
        with self.assertRaises(HTTPException):
            apply_patch(look(), Edit(revision=0), "alice")


class SearchFailures(unittest.IsolatedAsyncioTestCase):
    async def test_rate_once(self):
        c = type("Client", (), {})()
        c.call = AsyncMock(
            side_effect=[
                McpError("busy", code="RATE_LIMITED", retry_after_s=1),
                {"results": []},
            ]
        )
        with patch("src.search.asyncio.sleep", new=AsyncMock()):
            self.assertEqual(await search.call(c, "x", {}), {"results": []})
        self.assertEqual(c.call.await_count, 2)

    async def test_rate_twice_stops(self):
        c = type("Client", (), {})()
        c.call = AsyncMock(
            side_effect=McpError("busy", code="RATE_LIMITED", retry_after_s=1)
        )
        with patch("src.search.asyncio.sleep", new=AsyncMock()):
            with self.assertRaises(McpError):
                await search.call(c, "x", {})
        self.assertEqual(c.call.await_count, 2)

    async def test_timeout(self):
        c = type("Client", (), {})()
        c.call = AsyncMock(side_effect=asyncio.TimeoutError)
        with self.assertRaises(asyncio.TimeoutError):
            await search.call(c, "x", {})


class MemoryStore:
    """Test double only. Production exclusively uses Firestore."""

    def __init__(self):
        self.data = {}

    def put(self, k, i, d):
        self.data[k, i] = copy.deepcopy(d)

    def get(self, k, i, uid=None):
        from src.looks import owned

        d = copy.deepcopy(self.data.get((k, i)))
        if uid:
            return owned(d, uid)
        if not d:
            raise HTTPException(404, "Not found")
        return d

    def mutate(self, k, i, fn):
        v = fn(self.data.get((k, i)))
        self.put(k, i, v)
        return copy.deepcopy(v)

    def release(self, j):
        pass


class DurableJob(unittest.IsolatedAsyncioTestCase):
    async def test_persisted_stage_can_resume_in_new_worker(self):
        s = MemoryStore()
        s.put(
            "jobs",
            "j",
            dict(
                id="j",
                uid="alice",
                request={"image_url": "https://example.com/a", "budget_cents": 1000},
                stage="queued",
                lease_until=0,
            ),
        )
        uploads = type("Uploads", (), {"erase": lambda *args: None})()
        with patch(
            "src.search.image",
            new=AsyncMock(
                return_value=([group("a", [dict(p("a", 500), name="Brown shoe")])], {})
            ),
        ) as call:
            j = await advance(s, "j", "alice", uploads)
            self.assertEqual(j["stage"], "selecting")
            # No process-local continuation: read persisted state as a replacement worker.
            other = MemoryStore()
            other.data = copy.deepcopy(s.data)
            j = await advance(other, "j", "alice", uploads)
            self.assertEqual(j["stage"], "complete")
            await advance(other, "j", "alice", uploads)
            self.assertEqual(call.await_count, 1)
            # Persisting/reopening succeeds, but absent image evidence is not a match.
            saved = other.get("looks", "j", "alice")
            self.assertIsNone(saved["total_cents"])
            self.assertFalse(saved["feasible"])
            self.assertIsNone(saved["groups"][0]["selected_id"])
            self.assertEqual(len(saved["groups"][0]["candidates"]), 1)

    async def test_failure_and_empty(self):
        for result in [
            ([], {"note": "No fashion"}),
            McpError("busy", code="RATE_LIMITED", retry_after_s=90),
        ]:
            s = MemoryStore()
            s.put(
                "jobs",
                "j",
                dict(
                    id="j",
                    uid="alice",
                    request={
                        "image_url": "https://example.com/a",
                        "budget_cents": 1000,
                    },
                    stage="queued",
                    lease_until=0,
                ),
            )
            uploads = type("Uploads", (), {"erase": lambda *args: None})()
            mock = (
                AsyncMock(side_effect=result)
                if isinstance(result, Exception)
                else AsyncMock(return_value=result)
            )
            with patch("src.search.image", new=mock):
                j = await advance(s, "j", "alice", uploads)
            if isinstance(result, Exception):
                self.assertEqual(j["stage"], "failed")
                self.assertEqual(j["retry_after_s"], 90)
            else:
                j = await advance(s, "j", "alice", uploads)
                self.assertEqual(j["stage"], "complete")
                self.assertFalse(s.get("looks", "j")["groups"])

    async def test_lease_and_owner(self):
        import time

        s = MemoryStore()
        s.put(
            "jobs",
            "j",
            dict(
                id="j",
                uid="alice",
                request={},
                stage="searching",
                lease_until=time.time() + 100,
            ),
        )
        with self.assertRaises(HTTPException):
            await advance(s, "j", "bob", None)
        with patch("src.search.image", new=AsyncMock()) as call:
            self.assertEqual(
                (await advance(s, "j", "alice", None))["stage"], "searching"
            )
            call.assert_not_called()
        s.data["jobs", "j"]["lease_until"] = 0
        self.assertEqual((await advance(s, "j", "alice", None))["stage"], "failed")

    async def test_refinement_failure_core_usable(self):
        s = MemoryStore()
        s.put(
            "jobs",
            "j",
            dict(
                id="j",
                uid="alice",
                request={"image_url": "https://e.com/a", "budget_cents": 1},
                stage="selecting",
                lease_until=0,
                groups=[group("a", [dict(p("a", 500), name="Brown shoe")])],
                filters=[],
            ),
        )
        with patch("src.search.refine", new=AsyncMock(side_effect=McpError("failed"))):
            j = await advance(s, "j", "alice", None)
        self.assertEqual(j["stage"], "complete")
        saved = s.get("looks", "j")
        self.assertIsNone(saved["minimum_cents"])
        self.assertFalse(saved["feasible"])
        self.assertEqual(len(saved["groups"][0]["candidates"]), 1)


class Api(unittest.TestCase):
    def setUp(self):
        app.state.store = MemoryStore()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_anonymous_rejection(self):
        for method, path in [
            ("get", "/api/me/looks"),
            ("get", "/api/looks/a"),
            ("get", "/api/jobs/a"),
            ("post", "/api/looks"),
            ("patch", "/api/looks/a"),
            ("post", "/api/looks/a/share"),
            ("delete", "/api/looks/a/share"),
            ("post", "/api/versions"),
        ]:
            self.assertEqual(
                getattr(self.client, method)(
                    path, json={} if method in ["post", "patch"] else None
                ).status_code,
                401,
            ) if method in ["post", "patch"] else self.assertEqual(
                getattr(self.client, method)(path).status_code, 401
            )

    def test_private_read_and_mutation(self):
        app.state.store.put("looks", "a", look())
        app.dependency_overrides[require_user] = lambda: "bob"
        self.assertEqual(self.client.get("/api/looks/a").status_code, 404)
        self.assertEqual(
            self.client.patch("/api/looks/a", json={"revision": 1}).status_code, 404
        )

    def test_share_revoke_clone(self):
        a = look()
        a["feasible"] = True
        app.state.store.put("looks", "a", a)
        app.dependency_overrides[require_user] = lambda: "alice"
        s = self.client.post("/api/looks/a/share").json()
        token = s["token"]
        public = self.client.get("/api/shared/" + token).json()
        self.assertNotIn("uid", public)
        app.dependency_overrides[require_user] = lambda: "bob"
        r = self.client.post("/api/versions", json={"token": token})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["uid"], "bob")
        self.assertEqual(app.state.store.get("looks", "a")["uid"], "alice")
        app.dependency_overrides[require_user] = lambda: "alice"
        self.client.delete("/api/looks/a/share")
        self.assertEqual(self.client.get("/api/shared/" + token).status_code, 404)


class ImagesAndModel(unittest.IsolatedAsyncioTestCase):
    async def test_model_failure_uses_literal_description(self):
        from src.refinement import queries

        with patch(
            "src.refinement.chat",
            new=AsyncMock(side_effect=RuntimeError("gateway down")),
        ):
            values, status = await queries([group("a", [p("a", 100)])], "workday")
        self.assertEqual(values, {"a": "brown shoe workday"})
        self.assertEqual(status, "unavailable_literal_queries_used")

    async def test_image_validation_and_metadata(self):
        import io
        from PIL import Image
        from src.uploads import clean_image

        raw = io.BytesIO()
        Image.new("RGB", (30, 40), "white").save(raw, format="PNG")
        cleaned = clean_image(raw.getvalue())
        self.assertEqual(Image.open(io.BytesIO(cleaned)).format, "JPEG")
        for bad in [b"not a photo", b"X" * (5 * 1024 * 1024 + 1)]:
            with self.assertRaises(HTTPException):
                clean_image(bad)


class ExhaustiveCrossCheck(unittest.TestCase):
    def test_engine_against_brute_force(self):
        import random, itertools

        rng = random.Random(12)
        for _ in range(50):
            gs = [
                group(
                    str(i),
                    [
                        p(str(rng.randrange(7)), rng.randrange(1, 1000))
                        for j in range(3)
                    ],
                )
                for i in range(4)
            ]
            budget = rng.randrange(200, 3000)
            valid = [
                combo
                for combo in itertools.product(*[g["candidates"] for g in gs])
                if len({p["id"] for p in combo}) == len(gs)
            ]
            r = select(gs, budget)
            minimum = min(
                (sum(p["price_cents"] for p in combo) for combo in valid), default=None
            )
            self.assertEqual(r["minimum_cents"], minimum)
            self.assertEqual(r["feasible"], minimum is not None and minimum <= budget)


class SelectionStateRegression(unittest.TestCase):
    def test_owned_and_name_edits_preserve_previous_swap(self):
        a = look()
        a["budget_cents"] = 1100
        swapped = apply_patch(
            a, Edit(revision=1, groups=[dict(id="0", selected_id="shoe2")]), "alice"
        )
        owned = apply_patch(
            swapped, Edit(revision=2, groups=[dict(id="1", owned=True)]), "alice"
        )
        self.assertEqual(owned["groups"][0]["selected_id"], "shoe2")
        self.assertEqual(owned["total_cents"], 650)
        saved = apply_patch(owned, Edit(revision=3, name="Saved outfit"), "alice")
        self.assertEqual(saved["total_cents"], 650)
        self.assertEqual(saved["groups"][0]["selected_id"], "shoe2")
        self.assertEqual(saved["groups"][0]["candidates"], a["groups"][0]["candidates"])


class RefinedCandidateValidation(unittest.TestCase):
    def test_unrelated_and_zero_price_results_are_excluded(self):
        from src.products import category_match

        self.assertFalse(category_match(p("Leather Bracelet", 1), "shoe"))
        self.assertFalse(category_match(p("Big Lewie", 1), "coat"))
        self.assertFalse(
            category_match(p("Gym Bag with Shoes Compartment 28L Duffel", 1), "shoe")
        )
        self.assertFalse(category_match(p("Coat Hanger Storage Rack", 100), "coat"))
        self.assertTrue(category_match(p("Faux Suede Chelsea Boots", 1000), "shoe"))
        self.assertTrue(category_match(p("Belted Trench Coat", 2100), "coat"))
        self.assertEqual(
            normalize(
                [
                    dict(
                        p_key="free",
                        product_name="Coat",
                        product_price=0,
                        img_url="https://e.com/i",
                        click_url="https://e.com/p",
                    )
                ]
            ),
            [],
        )


class NoReferencePhoto(unittest.IsolatedAsyncioTestCase):
    """A look can be created from chosen pieces alone, found by text search."""

    def test_create_requires_photo_or_pieces(self):
        from pydantic import ValidationError
        from src.main import Create

        base = dict(budget="100", request_key="request-key-123")
        with self.assertRaises(ValidationError):
            Create(**base)
        Create(**base, image_url="https://example.com/a.jpg")
        Create(**base, components=[dict(id="c0", category="pants")])

    async def test_job_without_photo_searches_every_chosen_piece(self):
        from src.components import ComponentSpec
        from src.refinement import PlannerPlan, PlannedQuery

        pieces = {
            "jacket": "classic denim jacket",
            "t-shirt": "white cotton t-shirt",
            "pants": "black straight pants",
            "shoe": "white leather shoe",
        }
        specs = [
            ComponentSpec(id=f"c{i}", category=c, label=l).model_dump()
            for i, (c, l) in enumerate(pieces.items())
        ]
        s = MemoryStore()
        s.put(
            "jobs",
            "j",
            dict(
                id="j",
                uid="alice",
                request=dict(budget_cents=50000, schema_version=2, components=specs),
                stage="queued",
                lease_until=0,
            ),
        )

        async def planned(targets, *args, **kwargs):
            return (
                PlannerPlan(
                    queries=[
                        PlannedQuery(
                            component_id=g["id"], kind="attributes", query=g["label"]
                        )
                        for g in targets
                    ]
                ),
                "complete",
            )

        async def text_search(client, name, args):
            return {
                "results": [
                    dict(
                        p_key="p-" + args["query"],
                        product_name=args["query"].title(),
                        product_price=40,
                        img_url="https://e.com/i.jpg",
                        click_url="https://e.com/p",
                    )
                ]
            }

        uploads = type("Uploads", (), {"erase": AsyncMock()})()
        client = type("Client", (), {"aclose": AsyncMock()})()
        with (
            patch("src.search.image", new=AsyncMock()) as image_search,
            patch("src.search.McpClient", return_value=client),
            patch("src.search.call", side_effect=text_search) as calls,
            patch("src.search.plan_queries", side_effect=planned),
        ):
            self.assertEqual(
                (await advance(s, "j", "alice", uploads))["stage"], "selecting"
            )
            self.assertEqual(
                (await advance(s, "j", "alice", uploads))["stage"], "complete"
            )
        image_search.assert_not_awaited()
        uploads.erase.assert_not_called()
        # Four pieces exceed the normal three searches; each still gets one.
        self.assertEqual(calls.call_count, 4)
        look = s.get("looks", "j", "alice")
        self.assertIsNone(look["reference_url"])
        self.assertEqual(sorted(g["category"] for g in look["groups"]), sorted(pieces))
        self.assertTrue(all(g["selected_id"] for g in look["groups"]))
        self.assertTrue(look["feasible"])

    async def test_no_photo_failure_does_not_attempt_upload_cleanup(self):
        from src.mcp_client import McpError

        s = MemoryStore()
        s.put(
            "jobs",
            "j",
            dict(
                id="j",
                uid="alice",
                request=dict(
                    budget_cents=10000,
                    schema_version=2,
                    components=[dict(id="bag", category="bag", label="red bag")],
                ),
                stage="queued",
                lease_until=0,
            ),
        )
        uploads = type("Uploads", (), {"erase": AsyncMock()})()
        with patch(
            "src.search.prepare_components", side_effect=McpError("fixture failure")
        ):
            result = await advance(s, "j", "alice", uploads)
        self.assertEqual(result["stage"], "failed")
        uploads.erase.assert_not_called()
