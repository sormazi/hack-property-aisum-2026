"""Focus-box validation and its effect on image detections."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.auth import require_user
from src.main import app, Create, Focus
from src.mcp_client import McpError
from src import search

FOCUS = {"x1": 0.2, "y1": 0.1, "x2": 0.8, "y2": 0.9}


def detection(item, box, score=None, detail=None):
    products = []
    if score is not None:
        products = [
            dict(
                p_key=item + "-" + str(score),
                product_name=item + " product",
                product_price=10.0,
                img_url="https://93.184.216.34/i.png",
                click_url="https://93.184.216.34/p",
                score=score,
            )
        ]
    return {
        "item": item,
        "item_detail": detail or item,
        "box": box,
        "products": products,
    }


class FakeMcp:
    payload = {}

    def __init__(self, *args, **kwargs):
        pass

    async def call(self, name, arguments):
        return self.payload

    async def aclose(self):
        pass


class FocusModel(unittest.TestCase):
    def test_valid_bounds(self):
        f = Focus(**FOCUS)
        self.assertEqual(f.model_dump(), FOCUS)

    def test_box_must_be_large_enough(self):
        with self.assertRaises(ValidationError):
            Focus(x1=0.1, y1=0.1, x2=0.11, y2=0.8)

    def test_bounds_must_be_in_image(self):
        for bad in [
            dict(FOCUS, x1=-0.1),
            dict(FOCUS, x2=1.1),
            dict(FOCUS, y1=-0.1),
            dict(FOCUS, y2=1.1),
        ]:
            with self.assertRaises(ValidationError):
                Focus(**bad)

    def test_create_accepts_focus(self):
        c = Create(
            image_url="https://example.com/a.jpg",
            budget="10",
            request_key="abcdefghijkl",
            focus=FOCUS,
        )
        self.assertEqual(c.focus.model_dump(), FOCUS)


class FakeStore:
    def __init__(self):
        self.job = None

    def create_job(self, uid, key, data):
        self.job = dict(id="job", stage="queued", request=data)
        return self.job


class CreateRoute(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        app.state.store = self.store
        self.client = TestClient(app)
        app.dependency_overrides[require_user] = lambda: "alice"

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_focus_reaches_the_job_request(self):
        with patch("src.main.validate_reference"):
            r = self.client.post(
                "/api/looks",
                json=dict(
                    image_url="https://example.com/a.jpg",
                    budget="10",
                    request_key="abcdefghijkl",
                    focus=FOCUS,
                ),
            )
        self.assertEqual(r.status_code, 202)
        self.assertEqual(self.store.job["request"]["focus"], FOCUS)
        self.assertEqual(self.store.job["request"]["budget_cents"], 1000)

    def test_no_focus_is_stored_as_null(self):
        with patch("src.main.validate_reference"):
            r = self.client.post(
                "/api/looks",
                json=dict(
                    image_url="https://example.com/a.jpg",
                    budget="10",
                    request_key="abcdefghijkl",
                ),
            )
        self.assertEqual(r.status_code, 202)
        self.assertIsNone(self.store.job["request"]["focus"])


VALID_CATEGORIES = [
    "top",
    "pants",
    "shoe",
    "hat",
    "glasses",
    "jacket",
    "bag",
    "watch",
    "necklace",
    "scarf",
    "belt",
    "glove",
    "tie",
    "sock",
    "ring",
    "earring",
]


class ImageFocusFilter(unittest.IsolatedAsyncioTestCase):
    async def run_image(self, payload, focus):
        FakeMcp.payload = payload
        with patch("src.search.McpClient", new=FakeMcp):
            return await search.image("https://93.184.216.34/a.jpg", focus)

    async def test_background_detections_are_dropped_before_the_limit(self):
        payload = {
            "detections": [
                detection("t-shirt", [0.3, 0.2, 0.7, 0.5]),
                detection("pants", [0.35, 0.5, 0.65, 0.8]),
            ]
            + [detection("bag", [0.0, 0.0, 0.1, 0.1]) for _ in range(10)]
        }
        groups, info = await self.run_image(payload, FOCUS)
        self.assertEqual([g["category"] for g in groups], ["t-shirt", "pants"])
        self.assertEqual(info["focus"], FOCUS)

    async def test_nine_items_inside_focus_are_capped_not_rejected(self):
        payload = {
            "detections": [
                detection(VALID_CATEGORIES[i], [0.3, 0.3, 0.5, 0.5], 0.9 - i / 100)
                for i in range(9)
            ]
        }
        groups, _ = await self.run_image(payload, FOCUS)
        self.assertEqual(len(groups), 8)
        self.assertEqual(groups[0]["category"], "top")

    async def test_empty_focus_is_explicit(self):
        payload = {"detections": [detection("bag", [0.0, 0.0, 0.1, 0.1])]}
        with self.assertRaises(McpError) as ctx:
            await self.run_image(payload, FOCUS)
        self.assertEqual(ctx.exception.code, "NO_ITEMS_IN_FOCUS")

    async def test_without_focus_many_items_are_capped(self):
        payload = {
            "detections": [
                detection(VALID_CATEGORIES[i], [0.0, 0.0, 0.1, 0.1], 0.5)
                for i in range(12)
            ]
        }
        groups, _ = await self.run_image(payload, None)
        self.assertEqual(len(groups), 8)

    async def test_main_categories_beat_accessories_and_high_scores_win(self):
        payload = {
            "detections": [
                detection("shirt", [0.3, 0.2, 0.7, 0.5], 0.91),
                detection("pants", [0.4, 0.5, 0.6, 0.8], 0.88),
                detection("shoe", [0.4, 0.85, 0.6, 0.95], 0.84),
                detection("hat", [0.4, 0.05, 0.6, 0.15], 0.8),
                detection("glasses", [0.35, 0.12, 0.65, 0.18], 0.78),
                detection("jacket", [0.25, 0.25, 0.75, 0.6], 0.86),
                detection("bag", [0.0, 0.0, 0.1, 0.1], 0.99),
                detection("watch", [0.0, 0.0, 0.05, 0.05], 0.98),
                detection("necklace", [0.0, 0.0, 0.05, 0.05], 0.97),
            ]
        }
        groups, _ = await self.run_image(payload, None)
        categories = [g["category"] for g in groups]
        self.assertEqual(len(groups), 8)
        for main in ("shirt", "pants", "shoe", "hat", "glasses", "jacket"):
            self.assertIn(main, categories)
        self.assertNotIn("necklace", categories)

    async def test_duplicate_category_keeps_highest_score(self):
        payload = {
            "detections": [
                detection("shoe", [0.2, 0.8, 0.4, 0.9], 0.4, "brown shoe"),
                detection("shoe", [0.5, 0.8, 0.7, 0.9], 0.9, "black shoe"),
            ]
        }
        groups, _ = await self.run_image(payload, None)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["label"], "black shoe")
        self.assertEqual(groups[0]["candidates"][0]["score"], 0.9)

    async def test_missing_box_is_kept_fail_open(self):
        payload = {
            "detections": [
                detection("t-shirt", [0.3, 0.2, 0.7, 0.5]),
                {"item": "shoe", "item_detail": "shoe", "products": []},
            ]
        }
        groups, _ = await self.run_image(payload, FOCUS)
        self.assertEqual([g["category"] for g in groups], ["t-shirt", "shoe"])

    async def test_invalid_focus_falls_back_to_the_full_photo(self):
        payload = {"detections": [detection("bag", [0.0, 0.0, 0.1, 0.1])]}
        groups, info = await self.run_image(payload, {"x1": 0.9, "x2": 0.1})
        self.assertEqual(len(groups), 1)
        self.assertIsNone(info["focus"])


if __name__ == "__main__":
    unittest.main()
