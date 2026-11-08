"""Fetch one selected product image for the browser's preview.

The preview needs a same-origin, CORS-readable image for colour extraction and an
optional clean product-shot texture. This module performs a deliberately narrow
fetch of the AISUM-supplied image URL: HTTPS only, globally routable hosts only, no
redirects, a 10-second timeout, a 5 MB cap, and a Pillow decode/re-encode to PNG.
It never calls AISUM, the model gateway, or any other billed service.
"""

import io
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from .products import web_url

MAX_BYTES = 5 * 1024 * 1024
MAX_EDGE = 1024
MAX_PIXELS = 20_000_000
ACCEPTED = {"image/jpeg", "image/png", "image/webp"}


def validate_public_url(url):
    """HTTPS and every resolved address globally routable.

    Reference-photo validation calls this too, so the two SSRF rules cannot drift.
    """
    web_url(url)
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


async def fetch(url):
    validate_public_url(url)
    raw = bytearray()
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
        async with client.stream(
            "GET", url, headers={"Accept": "image/jpeg,image/png,image/webp"}
        ) as response:
            if response.status_code != 200:
                raise HTTPException(422, "Product image is unavailable")
            kind = (response.headers.get("content-type") or "").split(";")[0]
            if kind.strip().lower() not in ACCEPTED:
                raise HTTPException(422, "Product image is not a supported format")
            declared = response.headers.get("content-length") or ""
            if declared.isdigit() and int(declared) > MAX_BYTES:
                raise HTTPException(413, "Product image is too large")
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw) > MAX_BYTES:
                    raise HTTPException(413, "Product image is too large")
    return await run_in_threadpool(reencode, bytes(raw))


def reencode(raw):
    """Decode, downscale, strip metadata, and emit a safe PNG."""
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError()
            if im.width * im.height > MAX_PIXELS:
                raise ValueError()
            im.load()
            im = ImageOps.exif_transpose(im)
            has_alpha = im.mode in ("RGBA", "LA") or (
                im.mode == "P" and "transparency" in im.info
            )
            im.thumbnail((MAX_EDGE, MAX_EDGE))
            out = io.BytesIO()
            im.convert("RGBA" if has_alpha else "RGB").save(out, format="PNG")
            return out.getvalue()
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Product image could not be decoded")
