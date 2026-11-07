"""Outfit recreation API. Firebase authentication and AISUM clients are reused."""

import hashlib
import ipaddress
import secrets
import socket
import time
from urllib.parse import urlsplit
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from starlette.concurrency import run_in_threadpool
from .auth import require_user
from . import config, jobs
from .products import cents, web_url, CATEGORIES
from .looks import owned, apply_patch, public_snapshot
from .store import Store
from .uploads import Uploads, MAX_BYTES, BUCKET

app = FastAPI(title="Outfit looks")
app.mount("/static", StaticFiles(directory=config.ROOT / "static"), name="static")


def store():
    if not hasattr(app.state, "store"):
        app.state.store = Store()
    return app.state.store


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Create(Strict):
    image_url: str = Field(min_length=8, max_length=4096)
    budget: str = Field(max_length=20)
    occasion: str = Field(default="", max_length=160)
    request_key: str = Field(min_length=12, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    seed_look_id: str | None = None
    seed_group_id: str | None = None


class GroupEdit(Strict):
    id: str
    category: str | None = None
    included: bool | None = None
    locked: bool | None = None
    owned: bool | None = None
    selected_id: str | None = None


class Edit(Strict):
    revision: int
    name: str | None = Field(default=None, max_length=100)
    budget: str | None = Field(default=None, max_length=20)
    groups: list[GroupEdit] = Field(default_factory=list, max_length=8)


class Clone(Strict):
    token: str = Field(min_length=30, max_length=100)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith(("/api/", "/static/")):
        response.headers["Cache-Control"] = "no-store"
    return response


from google.api_core.exceptions import GoogleAPICallError


@app.exception_handler(GoogleAPICallError)
async def storage_failure(request, e):
    return JSONResponse(
        {"detail": "Storage is temporarily unavailable. Please try again."},
        status_code=503,
    )


@app.exception_handler(ValueError)
async def invalid(request, e):
    return JSONResponse({"detail": str(e)}, status_code=422)


@app.get("/")
@app.get("/shared/{token}")
async def index(token: str = ""):
    return FileResponse(config.ROOT / "static/index.html")


@app.get("/api/firebase-config")
def firebase_config():
    return dict(
        apiKey=config.FIREBASE_API_KEY,
        authDomain=config.FIREBASE_AUTH_DOMAIN,
        projectId=config.FIREBASE_PROJECT_ID,
        storageBucket=config.FIREBASE_STORAGE_BUCKET,
        messagingSenderId=config.FIREBASE_MESSAGING_SENDER_ID,
        appId=config.FIREBASE_APP_ID,
    )


@app.get("/api/capabilities")
def capabilities():
    return dict(uploads=bool(BUCKET), currency="USD", categories=CATEGORIES)


@app.post("/api/uploads")
async def upload(file: UploadFile = File(), uid: str = Depends(require_user)):
    raw = await file.read(MAX_BYTES + 1)
    return await run_in_threadpool(Uploads(store()).save, uid, raw)


@app.get("/api/reference/{token}")
def reference(token: str):
    if len(token) > 100:
        raise HTTPException(404, "Not found")
    return Response(
        Uploads(store()).read(token),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


def validate_reference(url, uid):
    web_url(url)
    from .uploads import ORIGIN

    if ORIGIN and url.startswith(ORIGIN + "/api/reference/"):
        key = hashlib.sha256(url.rsplit("/", 1)[-1].encode()).hexdigest()
        v = store().get("uploads", key, uid)
        if v["expires_at"] < time.time():
            raise HTTPException(422, "Upload expired. Upload the photo again.")
        return
    host = urlsplit(url).hostname
    if host in ("localhost", "metadata.google.internal") or host.endswith(".local"):
        raise HTTPException(422, "Use a publicly reachable image URL")
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(
            not ipaddress.ip_address(a[4][0]).is_global for a in addresses
        ):
            raise ValueError()
    except (ValueError, OSError):
        raise HTTPException(422, "Use a publicly reachable image URL")


@app.post("/api/looks", status_code=202)
def create(req: Create, uid: str = Depends(require_user)):
    validate_reference(req.image_url, uid)
    budget = cents(req.budget)
    if budget < 1:
        raise HTTPException(422, "Budget must be at least $0.01 USD")
    data = dict(image_url=req.image_url, budget_cents=budget, occasion=req.occasion)
    if req.seed_look_id:
        look = store().get("looks", req.seed_look_id, uid)
        group = next((g for g in look["groups"] if g["id"] == req.seed_group_id), None)
        if not group:
            raise HTTPException(422, "Choose a saved piece")
        p = next(
            (p for p in group["candidates"] if p["id"] == group["selected_id"]), None
        )
        if not p:
            raise HTTPException(422, "That piece has no selected product")
        data["seed"] = dict(
            id="seed",
            category=group["category"],
            label=group["label"],
            included=True,
            locked=True,
            owned=group["owned"],
            selected_id=p["id"],
            candidates=[p],
        )
    return jobs.view(store().create_job(uid, req.request_key, data))


@app.get("/api/jobs/{jid}")
async def get_job(jid: str, uid: str = Depends(require_user)):
    return jobs.view(await jobs.advance(store(), jid, uid, Uploads(store())))


@app.get("/api/me/looks")
def mine(uid: str = Depends(require_user)):
    return [
        dict(
            id=l["id"],
            name=l["name"],
            total_cents=l["total_cents"],
            updated_at=l["updated_at"],
            image_url=next(
                (
                    p["image_url"]
                    for g in l["groups"]
                    for p in g["candidates"]
                    if p["id"] == g["selected_id"]
                ),
                None,
            ),
        )
        for l in store().looks(uid)
    ]


@app.get("/api/looks/{lid}")
def read(lid: str, uid: str = Depends(require_user)):
    return store().get("looks", lid, uid)


@app.patch("/api/looks/{lid}")
def edit(lid: str, req: Edit, uid: str = Depends(require_user)):
    def update(old):
        new = apply_patch(old, req, uid)
        new["updated_at"] = time.time()
        return new

    return store().mutate("looks", lid, update)


@app.post("/api/looks/{lid}/share")
def share(lid: str, uid: str = Depends(require_user)):
    token = secrets.token_urlsafe(32)
    hashed = hashlib.sha256(token.encode()).hexdigest()

    # The share response is a snapshot of only the explicitly selected outfit.
    def update(old):
        look = owned(old, uid)
        if not look["feasible"] or not public_snapshot(look)["pieces"]:
            raise HTTPException(409, "Complete a feasible look before sharing")
        look["share_hash"] = hashed
        return look

    look = store().mutate("looks", lid, update)
    store().put("shares", hashed, dict(look_id=lid, snapshot=public_snapshot(look)))
    return dict(token=token, url="/shared/" + token)


@app.delete("/api/looks/{lid}/share", status_code=204)
def revoke(lid: str, uid: str = Depends(require_user)):
    def update(old):
        look = owned(old, uid)
        look["share_hash"] = None
        return look

    store().mutate("looks", lid, update)
    return Response(status_code=204)


@app.get("/api/shared/{token}")
def shared(token: str):
    if len(token) > 100:
        raise HTTPException(404, "Not found")
    hashed = hashlib.sha256(token.encode()).hexdigest()
    s = store().get("shares", hashed)
    look = store().get("looks", s["look_id"])
    if not secrets.compare_digest(look.get("share_hash") or "", hashed):
        raise HTTPException(404, "This share link is no longer available")
    return s["snapshot"]


@app.post("/api/versions", status_code=201)
def clone(req: Clone, uid: str = Depends(require_user)):
    public = shared(req.token)
    lid = secrets.token_hex(20)
    now = time.time()
    groups = [
        dict(
            id=str(i),
            category=p["category"],
            label=p["category"],
            included=True,
            locked=False,
            owned=False,
            selected_id=p["product"]["id"],
            candidates=[dict(**p["product"], score=0, source="shared")],
        )
        for i, p in enumerate(public["pieces"])
    ]
    from .selection import select

    look = dict(
        id=lid,
        uid=uid,
        name=public["name"] + " (my version)",
        reference_url=None,
        budget_cents=public["listed_total_cents"],
        currency="USD",
        occasion="",
        created_at=now,
        updated_at=now,
        revision=1,
        share_hash=None,
        filters=[],
        warnings=[],
        **select(groups, public["listed_total_cents"]),
    )
    store().put("looks", lid, look)
    return look
