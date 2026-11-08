"""Garment endpoint: authenticated, candidate-only, and bounded."""

import copy
import io
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from src.auth import require_user
from src.garments import MAX_BYTES, MAX_EDGE
from src.main import app


class MemoryStore:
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


def image_bytes(size=(40, 40), fmt="PNG", color="tomato"):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format=fmt)
    return out.getvalue()


def product(pid, url="https://93.184.216.34/p.png"):
    return dict(
        id=pid,
        name="Selected " + pid,
        price_cents=1000,
        currency="USD",
        image_url=url,
        purchase_url="https://93.184.216.34/p",
        score=0.8,
        source="image",
    )


def look():
    return dict(
        id="L",
        uid="alice",
        name="Look",
        revision=1,
        groups=[
            dict(
                id="0",
                category="shoe",
                label="shoe",
                included=True,
                locked=False,
                owned=False,
                selected_id="chosen",
                candidates=[product("chosen"), product("other")],
            )
        ],
    )


class FakeResponse:
    def __init__(self, status=200, content_type="image/png", chunks=(), length=None):
        self.status_code = status
        self.headers = {"content-type": content_type}
        if length is not None:
            self.headers["content-length"] = str(length)
        self.chunks = list(chunks)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_bytes(self):
        for chunk in self.chunks:
            yield chunk


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.response = kwargs.pop("response", None)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, *args, **kwargs):
        return self.response


def client_for(response):
    return lambda *a, **k: FakeClient(*a, response=response, **k)


class GarmentApi(unittest.TestCase):
    def setUp(self):
        app.state.store = MemoryStore()
        app.state.store.put("looks", "L", look())
        self.client = TestClient(app)
        app.dependency_overrides[require_user] = lambda: "alice"

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_requires_authentication(self):
        app.dependency_overrides.clear()
        r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 401)

    def test_other_users_look_is_not_found(self):
        app.dependency_overrides[require_user] = lambda: "bob"
        r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 404)

    def test_product_must_be_a_candidate_in_the_look(self):
        r = self.client.get("/api/looks/L/garment/not-in-look")
        self.assertEqual(r.status_code, 404)

    def test_reencodes_and_sets_private_cache(self):
        png = image_bytes((1600, 900))
        with patch(
            "src.garments.httpx.AsyncClient",
            new=client_for(FakeResponse(chunks=[png])),
        ):
            r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "image/png")
        self.assertEqual(r.headers["cache-control"], "private, max-age=3600")
        with Image.open(io.BytesIO(r.content)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertLessEqual(max(im.size), MAX_EDGE)

    def test_rejects_non_image_content_type(self):
        with patch(
            "src.garments.httpx.AsyncClient",
            new=client_for(
                FakeResponse(content_type="text/html", chunks=[b"<html>"])
            ),
        ):
            r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.headers["cache-control"], "no-store")

    def test_rejects_private_ip_url(self):
        d = look()
        d["groups"][0]["candidates"][0]["image_url"] = "https://127.0.0.1/p.png"
        app.state.store.put("looks", "L", d)
        with patch("src.garments.httpx.AsyncClient") as http:
            r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 422)
        http.assert_not_called()

    def test_rejects_oversized_streamed_body(self):
        with patch(
            "src.garments.httpx.AsyncClient",
            new=client_for(
                FakeResponse(chunks=[b"x" * (MAX_BYTES + 1)], content_type="image/png")
            ),
        ):
            r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 413)

    def test_rejects_declared_oversize_before_reading(self):
        with patch(
            "src.garments.httpx.AsyncClient",
            new=client_for(
                FakeResponse(
                    chunks=[b"x"], content_type="image/png", length=MAX_BYTES + 1
                )
            ),
        ):
            r = self.client.get("/api/looks/L/garment/chosen")
        self.assertEqual(r.status_code, 413)


if __name__ == "__main__":
    unittest.main()
