"""Private GCS objects with short-lived, revocable bearer access for AISUM only."""

import hashlib
import io
import os
import secrets
import time
from fastapi import HTTPException
from google.cloud import storage
from PIL import Image, ImageOps, UnidentifiedImageError
from .config import FIREBASE_PROJECT_ID
from .isolation import object_prefix, check_object_path

BUCKET = os.getenv("REFERENCE_BUCKET", "")
ORIGIN = os.getenv("APP_ORIGIN", "").rstrip("/")
MAX_BYTES = 5 * 1024 * 1024


def clean_image(raw):
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Choose a JPEG or PNG under 5 MB")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG") or im.width * im.height > 20_000_000:
                raise ValueError()
            im.load()
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1800, 1800))
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=88)
            return out.getvalue()
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose a valid JPEG or PNG, at most 20 megapixels")


class Uploads:
    def __init__(self, store):
        self.store = store

    def save(self, uid, raw):
        if not BUCKET or not ORIGIN:
            raise HTTPException(
                503,
                "Photo upload is unavailable. Use a direct HTTPS image URL instead.",
            )
        data = clean_image(raw)

        def allowance(old):
            old = old or {}
            day = int(time.time() // 86400)
            count = old.get("count", 0) if old.get("day") == day else 0
            if count >= 30:
                raise HTTPException(
                    429,
                    "Daily photo upload limit reached. Reuse a saved look or try tomorrow.",
                )
            return dict(day=day, count=count + 1)

        self.store.upload_allowance(hashlib.sha256(uid.encode()).hexdigest(), allowance)
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode()).hexdigest()
        obj = object_prefix(self.store.namespace) + key + ".jpg"
        storage.Client(project=FIREBASE_PROJECT_ID).bucket(BUCKET).blob(obj).upload_from_string(
            data, content_type="image/jpeg", if_generation_match=0
        )
        self.store.put(
            "uploads", key, dict(uid=uid, object=obj, expires_at=time.time() + 900)
        )
        return dict(image_url=ORIGIN + "/api/reference/" + token, expires_in_s=900)

    def read(self, token):
        key = hashlib.sha256(token.encode()).hexdigest()
        v = self.store.get("uploads", key)
        if v["expires_at"] < time.time():
            raise HTTPException(404, "Image link expired")
        return storage.Client(project=FIREBASE_PROJECT_ID).bucket(BUCKET).blob(check_object_path(v["object"], self.store.namespace)).download_as_bytes()

    def erase(self, url, uid):
        if not ORIGIN or not url.startswith(ORIGIN + "/api/reference/"):
            return
        key = hashlib.sha256(url.rsplit("/", 1)[-1].encode()).hexdigest()
        try:
            v = self.store.get("uploads", key, uid)
            check_object_path(v["object"], self.store.namespace)
            self.store.ref("uploads", key).update({"expires_at": 0})
            storage.Client(project=FIREBASE_PROJECT_ID).bucket(BUCKET).blob(check_object_path(v["object"], self.store.namespace)).delete()
        except Exception:
            # Link still expires automatically, and bucket lifecycle is a deletion backstop.
            pass
