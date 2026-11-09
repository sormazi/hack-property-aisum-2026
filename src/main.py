"""Outfit recreation API. Firebase authentication and AISUM clients are reused."""

import hashlib
import secrets
import time
from typing import Literal
from urllib.parse import urlsplit
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, model_validator
from starlette.concurrency import run_in_threadpool
from .auth import require_user
from . import config, jobs
from .products import cents, web_url
from .components import (
    ComponentSpec,
    CharacterIntent,
    SearchPolicy,
    COMPONENT_TYPES,
    enrich_groups,
)
from .providers import provider_statuses
from .looks import present_client_look, clone_snapshot
from .looks import owned, apply_patch, public_snapshot
from .store import Store
from .uploads import Uploads, MAX_BYTES, BUCKET
from .garments import fetch as fetch_garment, validate_public_url

app = FastAPI(title="the fit.")
app.mount("/static", StaticFiles(directory=config.ROOT / "static"), name="static")


def store():
    if not hasattr(app.state, "store"):
        app.state.store = Store()
    return app.state.store


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Focus(Strict):
    """Normalized rectangle around the person in the reference photo."""

    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)
    x2: float = Field(ge=0, le=1)
    y2: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def ordered(self):
        if self.x2 - self.x1 < 0.02 or self.y2 - self.y1 < 0.02:
            raise ValueError("Focus box is too small")
        return self


class Create(Strict):
    # Optional: without a photo, the user's chosen pieces are found by text search.
    image_url: str | None = Field(default=None, min_length=8, max_length=4096)
    budget: str = Field(max_length=20)
    occasion: str = Field(default="", max_length=160)
    matching_mode: Literal["RECREATE_REFERENCE", "ADAPT_TO_OCCASION"] = (
        "RECREATE_REFERENCE"
    )
    request_key: str = Field(min_length=12, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    components: list[ComponentSpec] | None = Field(
        default=None, min_length=1, max_length=16
    )
    character_intent: CharacterIntent = Field(default_factory=CharacterIntent)
    search_policy: SearchPolicy = Field(default_factory=SearchPolicy)
    focus: Focus | None = None

    @model_validator(mode="after")
    def unique_components(self):
        if not self.image_url and not self.components and not self.seed_look_id:
            raise ValueError("Add a reference photo or choose at least one piece")
        if self.components:
            if len({g.id for g in self.components}) != len(self.components):
                raise ValueError("Duplicate component IDs")
            for g in self.components:
                for key in ["character", "version"]:
                    if key in g.must_match and (
                        not self.character_intent.confirmed
                        or not getattr(self.character_intent, key)
                    ):
                        raise ValueError(
                            "Must-match identity requires a confirmed character/version"
                        )
        return self

    seed_look_id: str | None = None
    seed_group_id: str | None = None


class GroupEdit(Strict):
    id: str
    category: str | None = None
    included: bool | None = None
    locked: bool | None = None
    owned: bool | None = None
    selected_id: str | None = None
    pair_with: str | None = Field(default=None, max_length=40)
    label: str | None = Field(default=None, min_length=1, max_length=160)
    reference_features: dict[str, str | None] | None = None
    crop: list[float] | None = Field(default=None, min_length=4, max_length=4)
    required: bool | None = None
    merge_with: str | None = None
    distinct_from: list[str] | None = Field(default=None, max_length=16)
    quantity: int | None = Field(default=None, ge=1, le=10, strict=True)
    unit: str | None = None
    subtype: str | None = Field(default=None, max_length=60)
    importance: int | None = Field(default=None, ge=1, le=5, strict=True)
    automatic_importance: bool | None = None
    attributes: dict[str, str | None] | None = None
    must_match: list[str] | None = Field(default=None, max_length=8)

    @model_validator(mode="after")
    def valid_reference(self):
        if self.crop is not None:
            self.crop = ComponentSpec(
                id="corrected", category="unknown", crop=self.crop
            ).crop
        if self.reference_features is not None:
            from .inventory import Observation

            self.reference_features = Observation(
                category="unknown", label="correction", features=self.reference_features
            ).features
        return self


class Edit(Strict):
    revision: int
    name: str | None = Field(default=None, max_length=100)
    budget: str | None = Field(default=None, max_length=20)
    groups: list[GroupEdit] = Field(default_factory=list, max_length=16)
    add_components: list[ComponentSpec] = Field(default_factory=list, max_length=16)
    character_intent: CharacterIntent | None = None
    search_policy: SearchPolicy | None = None


class RecoveryRequest(Strict):
    revision: int
    component_id: str | None = Field(default=None, max_length=40)


class FidelityFeedback(Strict):
    revision: int
    component_id: str = Field(max_length=40)
    product_id: str | None = Field(default=None, max_length=250)
    compared_to: str | None = Field(default=None, max_length=250)
    action: Literal[
        "closer",
        "wrong_graphic",
        "wrong_shape",
        "wrong_color",
        "too_expensive",
        "reset",
    ]


class VisualRequest(Strict):
    revision: int
    image_url: str = Field(max_length=4096)


class BasketChoice(Strict):
    revision: int
    kind: Literal["closest_within_budget", "lower_cost"]


class BudgetConsent(Strict):
    revision: int
    proposal_id: str = Field(min_length=24, max_length=24)
    accepted: bool = Field(strict=True)


class Clone(Strict):
    token: str = Field(min_length=30, max_length=100)


def garment_path(path):
    """The one private image route allowed to set its own Cache-Control."""
    parts = path.split("/")
    return (
        len(parts) == 6
        and parts[1] == "api"
        and parts[2] == "looks"
        and parts[4] == "garment"
    )


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    cacheable_garment = response.status_code == 200 and garment_path(request.url.path)
    if (
        request.url.path == "/"
        or request.url.path.startswith(("/shared/", "/api/", "/static/"))
    ) and not cacheable_garment:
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
    return dict(
        uploads=bool(BUCKET),
        providers=provider_statuses(),
        currency="USD",
        categories=COMPONENT_TYPES,
        component_attributes=[
            "color",
            "color_placement",
            "silhouette",
            "pattern",
            "emblem",
            "material_appearance",
        ],
    )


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
    validate_public_url(url)


@app.post("/api/looks", status_code=202)
def create(req: Create, uid: str = Depends(require_user)):
    if req.image_url:
        validate_reference(req.image_url, uid)
    budget = cents(req.budget)
    if budget < 1:
        raise HTTPException(422, "Budget must be at least $0.01 USD")
    data = dict(
        image_url=req.image_url,
        budget_cents=budget,
        occasion=req.occasion,
        matching_mode=req.matching_mode,
        schema_version=2,
        character_intent=req.character_intent.model_dump(),
        search_policy=req.search_policy.model_dump(),
        focus=req.focus.model_dump() if req.focus else None,
        components=[g.model_dump() for g in req.components]
        if req.components is not None
        else None,
    )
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
        selected_groups = [
            g
            for g in look["groups"]
            if g["included"]
            and (
                g["id"] in p.get("coverage", {})
                if p.get("bundle")
                else g["id"] == group["id"]
            )
        ]
        mapped = {g["id"]: "seed_" + str(i) for i, g in enumerate(selected_groups)}
        from copy import deepcopy

        product = deepcopy(p)
        product["coverage"] = {
            mapped[c]: n
            for c, n in p.get("coverage", {group["id"]: 1}).items()
            if c in mapped
        }
        product["coverage_evidence"] = {
            mapped[c]: v
            for c, v in p.get("coverage_evidence", {}).items()
            if c in mapped
        }
        purchase_quantity = next(
            (
                x["quantity"]
                for x in group.get("selected_purchases", [])
                if x["product_id"] == p["id"]
            ),
            group.get("selected_purchase_quantity", 1),
        )
        seeds = []
        for g in selected_groups:
            seed = deepcopy(g)
            seed.update(
                id=mapped[g["id"]],
                locked=True,
                owned=group["owned"],
                selected_id=p["id"],
                candidates=[product],
                quantity=product["coverage"].get(mapped[g["id"]], 1)
                * purchase_quantity,
                selected_purchases=[
                    dict(product_id=p["id"], quantity=purchase_quantity)
                ],
            )
            seeds.append(seed)
        data["seeds"] = enrich_groups(seeds)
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
    # Persist response-delivery evidence without changing the user's revision.
    from .search_v2.feedback import delivered

    def record(old):
        data = owned(old, uid)
        if data.get("schema_version") == 2:
            delivered(data, present_client_look(data))
        return data

    return present_client_look(store().mutate("looks", lid, record))


@app.get("/api/looks/{lid}/garment/{product_id}")
async def garment(lid: str, product_id: str, uid: str = Depends(require_user)):
    """The selected product's image, sanitized for use as a WebGL texture."""
    look = store().get("looks", lid, uid)
    product = next(
        (
            p
            for g in look.get("groups", [])
            for p in g.get("candidates", [])
            if p.get("id") == product_id
        ),
        None,
    )
    if not product or not product.get("image_url"):
        raise HTTPException(404, "Not found")
    return Response(
        await fetch_garment(product["image_url"]),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.patch("/api/looks/{lid}")
def edit(lid: str, req: Edit, uid: str = Depends(require_user)):
    def update(old):
        new = apply_patch(old, req, uid)
        new["updated_at"] = time.time()
        return new

    return present_client_look(store().mutate("looks", lid, update))


@app.post("/api/looks/{lid}/feedback")
def fidelity_feedback(
    lid: str, req: FidelityFeedback, uid: str = Depends(require_user)
):
    from .selection import select

    def update(old):
        data = owned(old, uid)
        if data["revision"] != req.revision:
            raise HTTPException(409, "This look changed. Reopen it.")
        groups = enrich_groups(data["groups"])
        g = next((g for g in groups if g["id"] == req.component_id), None)
        if not g:
            raise HTTPException(422, "Unknown component")
        ids = {p["id"] for p in g["candidates"]}
        if req.action != "reset" and (
            req.product_id not in ids
            or (
                req.action == "closer"
                and (req.compared_to not in ids or req.compared_to == req.product_id)
            )
        ):
            raise HTTPException(422, "Choose two different listings for this component")
        from .search_v2.feedback import event, require_delivered

        # Legacy looks without a ledger keep their existing correction contract;
        # newly delivered looks additionally enforce exact candidate/reference versions.
        if "_feedback_foundation" in data and req.action != "reset":
            try:
                require_delivered(data, g, [req.product_id] + ([req.compared_to] if req.action == "closer" else []))
            except ValueError as error:
                raise HTTPException(409, str(error))
        event(data, req.action, g, req.product_id, req.compared_to, req.revision)
        scope = g.setdefault("visual_reference_key", "look:" + lid + ":" + g["id"])
        feedback = g.get("reference_feedback", {})
        if feedback.get("reference_key") != scope:
            feedback = {"reference_key": scope, "pairs": [], "flags": {}}
        if req.action == "reset":
            feedback = {"reference_key": scope, "pairs": [], "flags": {}}
        elif req.action == "closer":
            feedback["pairs"] = [
                p
                for p in feedback["pairs"]
                if set(p) != {req.product_id, req.compared_to}
            ]
            feedback["pairs"].append([req.product_id, req.compared_to])
            feedback["pairs"] = feedback["pairs"][-40:]
        else:
            feedback["flags"][req.product_id] = list(
                dict.fromkeys(feedback["flags"].get(req.product_id, []) + [req.action])
            )
        feedback["scope"] = "this_reference_only"
        g["reference_feedback"] = feedback
        data.update(
            select(
                groups,
                data["budget_cents"],
                data.get("character_intent"),
                data.get("search_policy"),
            )
        )
        data["schema_version"] = 2
        data["revision"] += 1
        data["updated_at"] = time.time()
        return data

    return present_client_look(store().mutate("looks", lid, update))


@app.post("/api/looks/{lid}/basket-choice")
def basket_choice(lid: str, req: BasketChoice, uid: str = Depends(require_user)):
    from copy import deepcopy
    from .basket import solve

    def update(old):
        data = owned(old, uid)
        if data["revision"] != req.revision:
            raise HTTPException(409, "This look changed. Reopen it.")
        result = solve(
            data["groups"],
            data["budget_cents"],
            data.get("character_intent"),
            data.get("search_policy"),
        )
        option = next(
            (o for o in result["basket_options"] if o["kind"] == req.kind), None
        )
        if not option:
            raise HTTPException(409, "This option is no longer available.")
        groups = deepcopy(result["groups"])
        flags = {g["id"]: g["locked"] for g in groups}
        for g in groups:
            lines = [p for p in option["purchases"] if g["id"] in p["coverage"]]
            if lines:
                g["selected_id"] = lines[0]["product_id"]
                g["selected_purchases"] = [
                    dict(product_id=p["product_id"], quantity=p["quantity"])
                    for p in lines
                ]
            else:
                g["selected_id"] = None
                g["selected_purchases"] = []
            if lines:
                g["locked"] = True
        chosen = solve(
            groups,
            data["budget_cents"],
            data.get("character_intent"),
            data.get("search_policy"),
        )
        if not chosen["feasible"]:
            raise HTTPException(409, "This basket is no longer feasible.")
        for g in chosen["groups"]:
            g["locked"] = flags[g["id"]]
        chosen["basket_options"] = result["basket_options"]
        data.update(chosen)
        data["revision"] += 1
        data["updated_at"] = time.time()
        return data

    return present_client_look(store().mutate("looks", lid, update))


@app.post("/api/looks/{lid}/assess")
async def reassess(lid: str, req: VisualRequest, uid: str = Depends(require_user)):
    from .visual import VisualSession
    from .selection import select

    validate_reference(req.image_url, uid)

    def claim(old):
        data = owned(old, uid)
        if (
            data["revision"] != req.revision
            or data.get("recovery_lease_until", 0) > time.time()
        ):
            raise HTTPException(409, "This look changed or a comparison is running.")
        if data.get("visual_runs", 0) >= 3:
            raise HTTPException(
                429, "This look's visual comparison allowance is exhausted."
            )
        data["visual_runs"] = data.get("visual_runs", 0) + 1
        data["revision"] += 1
        data["recovery_lease_until"] = time.time() + 150
        return data

    data = await run_in_threadpool(store().mutate, "looks", lid, claim)
    conflict = False
    try:

        async def is_current():
            current = await run_in_threadpool(store().get, "looks", lid, uid)
            return current["revision"] == data["revision"]

        async with VisualSession(req.image_url, is_current=is_current) as session:
            groups, logs = await session.rank(
                data["groups"], data.get("character_intent"), data.get("search_policy")
            )

        def finish(current):
            nonlocal conflict
            current = owned(current, uid)
            current["recovery_lease_until"] = 0
            if current["revision"] != data["revision"]:
                conflict = True
                return current
            current.update(
                select(
                    groups,
                    current["budget_cents"],
                    current.get("character_intent"),
                    current.get("search_policy"),
                )
            )
            current["filters"] = (current.get("filters", []) + [logs])[-200:]
            current["revision"] += 1
            current["updated_at"] = time.time()
            return current

        result = await run_in_threadpool(store().mutate, "looks", lid, finish)
        if conflict:
            raise HTTPException(409, "Newer edits were preserved. Reopen the look.")
        return present_client_look(result)
    finally:

        def release(current):
            current = owned(current, uid)
            current["recovery_lease_until"] = 0
            return current

        await run_in_threadpool(store().mutate, "looks", lid, release)
        await run_in_threadpool(Uploads(store()).erase, req.image_url, uid)


@app.post("/api/looks/{lid}/recover")
async def recover(lid: str, req: RecoveryRequest, uid: str = Depends(require_user)):
    from . import search
    from .selection import select

    def claim(old):
        data = owned(old, uid)
        if (
            data["revision"] != req.revision
            or data.get("recovery_lease_until", 0) > time.time()
        ):
            raise HTTPException(
                409, "This look changed or a search is already running. Reopen it."
            )
        if req.component_id and req.component_id not in {
            g["id"] for g in data["groups"]
        }:
            raise HTTPException(422, "Unknown component")
        if data.get("manual_recovery_runs", 0) >= 3:
            raise HTTPException(
                429, "This look's additional search allowance is exhausted."
            )
        data.pop("recovery_conflict", None)
        data["manual_recovery_runs"] = data.get("manual_recovery_runs", 0) + 1
        data["recovery_lease_until"] = time.time() + 150
        data["revision"] += 1
        return data

    data = await run_in_threadpool(store().mutate, "looks", lid, claim)
    try:
        groups, logs = await search.refine(
            data["groups"],
            data["budget_cents"],
            data.get("occasion", ""),
            data.get("character_intent"),
            data.get("search_policy"),
            target_ids={req.component_id} if req.component_id else None,
        )
    except Exception:

        def release(current):
            current = owned(current, uid)
            current["recovery_lease_until"] = 0
            return current

        await run_in_threadpool(store().mutate, "looks", lid, release)
        raise HTTPException(
            503, "Recovery was unavailable. Your saved selections are unchanged."
        )

    conflict = False

    def finish(current):
        nonlocal conflict
        current = owned(current, uid)
        if current["revision"] != data["revision"]:
            current["recovery_lease_until"] = 0
            conflict = True
            return current
        current.update(
            select(
                groups,
                current["budget_cents"],
                current.get("character_intent"),
                current.get("search_policy"),
            )
        )
        current["filters"] = (current.get("filters", []) + logs)[-200:]
        current["recovery_lease_until"] = 0
        current["revision"] += 1
        current["updated_at"] = time.time()
        return current

    result = await run_in_threadpool(store().mutate, "looks", lid, finish)
    if conflict:
        raise HTTPException(
            409,
            "The look changed during recovery. Newer selections were preserved; reopen it.",
        )
    return present_client_look(result)


@app.post("/api/looks/{lid}/budget-consent")
def budget_consent(lid: str, req: BudgetConsent, uid: str = Depends(require_user)):
    if req.accepted is not True:
        raise HTTPException(422, "Budget increase requires an explicit acceptance")

    def update(old):
        look = owned(old, uid)
        if look["revision"] != req.revision:
            raise HTTPException(409, "This look changed. Review the current proposals.")
        proposal = next(
            (
                p
                for p in look.get("optional_budget_alternatives", [])
                if p["proposal_id"] == req.proposal_id
            ),
            None,
        )
        if not proposal:
            raise HTTPException(404, "Proposal not found")
        value = proposal["proposed_budget_cents"]
        new = apply_patch(
            look,
            Edit(
                revision=req.revision,
                budget=f"{value // 100}.{value % 100:02d}",
                groups=[],
            ),
            uid,
        )
        if not new["feasible"]:
            raise HTTPException(
                409, "That basket is no longer eligible. Review the current results."
            )
        new["updated_at"] = time.time()
        new["accepted_proposal_id"] = req.proposal_id
        return new

    return present_client_look(store().mutate("looks", lid, update))


@app.post("/api/looks/{lid}/share")
def share(lid: str, uid: str = Depends(require_user)):
    token = secrets.token_urlsafe(32)
    hashed = hashlib.sha256(token.encode()).hexdigest()

    # The share response is a snapshot of only the explicitly selected outfit.
    def update(old):
        look = owned(old, uid)
        if (
            not present_client_look(look)["feasible"]
            or not public_snapshot(look)["pieces"]
        ):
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
    look = clone_snapshot(public, lid, uid, now)
    store().put("looks", lid, look)
    return look
