"""Fetch one selected product image for the browser's 3D preview.

The preview needs a same-origin, CORS-readable texture, so this module performs a
deliberately narrow fetch: HTTPS only, globally routable hosts only, no redirects,
a 10-second timeout, a 5 MB cap, and a Pillow decode/re-encode to PNG. It never
calls AISUM, the model gateway, or any other billed service.
"""

import io
import ipaddress
import json
import re
import socket
import time
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from .products import web_url

MAX_BYTES = 5 * 1024 * 1024
MAX_EDGE = 1024
MAX_PIXELS = 20_000_000
MAX_PAGE_BYTES = 4 * 1024 * 1024
ACCEPTED = {"image/jpeg", "image/png", "image/webp"}
_IMAGE_CACHE = {}
_IMAGE_TTL_S = 3600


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


_IMAGE_URL_RE = re.compile(
    r"https?://[^\"'\\\s<>]+?\.(?:jpe?g|png|webp)(?:\?[^\"'\\\s<>]*)?",
    re.IGNORECASE,
)
_SKIP_IMAGE_WORDS = (
    "logo",
    "favicon",
    "sprite",
    "placeholder",
    "pixel.",
    "tracking",
    "avatar",
    "nav",
    "header",
    "footer",
    "banner",
    "store",
    "prime",
    "icon",
    "loading",
    "spinner",
    "default",
    "no-image",
)


class _PageImages(HTMLParser):
    """Collect structured image URLs without executing page scripts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.jsonld = []
        self.meta = []
        self.images = []
        self._in_ld = False
        self._buf = []

    def handle_starttag(self, tag, attrs):
        values = {k.lower(): unescape(v or "") for k, v in attrs}
        if tag == "script" and values.get("type", "").lower() == "application/ld+json":
            self._in_ld = True
            self._buf = []
        elif tag == "meta":
            prop = (values.get("property") or values.get("name") or "").lower()
            if prop in (
                "og:image",
                "og:image:url",
                "og:image:secure_url",
                "twitter:image",
                "twitter:image:src",
            ) and values.get("content"):
                self.meta.append(values["content"])
        elif tag == "img":
            for key in (
                "src",
                "data-src",
                "data-old-hires",
                "data-image",
                "data-zoom-image",
                "data-large",
                "data-original",
            ):
                if values.get(key):
                    self.images.append(values[key])
            srcset = values.get("srcset") or values.get("data-srcset") or ""
            if srcset:
                first = srcset.split(",")[0].strip().split(" ")[0]
                if first:
                    self.images.append(first)

    def handle_data(self, data):
        if self._in_ld:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self.jsonld.append("".join(self._buf))
            self._in_ld = False


def _json_urls(node, out):
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).lower() in {
                "image",
                "images",
                "imageurl",
                "contenturl",
                "thumbnailurl",
            }:
                _url_values(value, out)
            else:
                _json_urls(value, out)
    elif isinstance(node, list):
        for item in node:
            _json_urls(item, out)


def _url_values(value, out):
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key in ("url", "contentUrl", "image", "src"):
            if isinstance(value.get(key), str):
                out.append(value[key])
    elif isinstance(value, list):
        for item in value:
            _url_values(item, out)


def _image_candidates(page_url, html):
    parser = _PageImages()
    try:
        parser.feed(html)
    except Exception:
        pass
    raw = []
    for script in parser.jsonld:
        try:
            _json_urls(json.loads(script), raw)
        except (TypeError, ValueError):
            continue
    raw.extend(parser.meta)
    raw.extend(parser.images)
    # Galleries are sometimes only present in inline JavaScript/JSON.
    raw.extend(_IMAGE_URL_RE.findall(html))

    out, seen = [], set()
    for value in raw:
        if not isinstance(value, str):
            continue
        url = urljoin(page_url, value.strip())
        if not url.startswith("https://") or url in seen:
            continue
        low = url.lower()
        if any(word in low for word in _SKIP_IMAGE_WORDS):
            continue
        seen.add(url)
        out.append(url)
    return out


async def _product_page(url):
    """Fetch a bounded HTML page, validating every redirect target."""
    if not isinstance(url, str) or not url:
        return None
    current = url
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
        for _ in range(4):
            try:
                validate_public_url(current)
                async with client.stream(
                    "GET",
                    current,
                    headers={
                        "Accept": "text/html,application/xhtml+xml",
                        "Accept-Language": "en-US,en;q=0.8",
                        "User-Agent": (
                            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/124.0 Safari/537.36"
                        ),
                    },
                ) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            return None
                        current = urljoin(current, location)
                        continue
                    if response.status_code != 200:
                        return None
                    kind = (response.headers.get("content-type") or "").split(";")[0]
                    if kind.strip().lower() not in (
                        "text/html",
                        "application/xhtml+xml",
                    ):
                        return None
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_PAGE_BYTES:
                            return None
                    return bytes(body)
            except (HTTPException, httpx.HTTPError, OSError, ValueError):
                return None
    return None


async def preferred_image_url(purchase_url, fallback_url):
    """Use the product page's second image when it is the item-only stock shot.

    Many retailer galleries put a model photo first and the plain product image
    second. Parsing is best-effort; any failure falls back to the stored image.
    """
    if not isinstance(purchase_url, str) or not purchase_url:
        return fallback_url
    key = (purchase_url, fallback_url)
    now = time.time()
    cached = _IMAGE_CACHE.get(key)
    if cached and cached[1] > now:
        return cached[0]

    chosen = None
    try:
        html = await _product_page(purchase_url)
        if html:
            urls = _image_candidates(
                purchase_url, html.decode("utf-8", "replace")
            )
            # The second distinct gallery image is the usual stock product shot.
            ordered = urls[1:] + urls[:1]
            for url in ordered[:8]:
                if url == fallback_url:
                    continue
                try:
                    validate_public_url(url)
                except HTTPException:
                    continue
                chosen = url
                break
    except (HTTPException, ValueError, OSError, httpx.HTTPError):
        chosen = None

    url = chosen or fallback_url
    _IMAGE_CACHE[key] = (
        url,
        now + (_IMAGE_TTL_S if chosen else 300),
    )
    return url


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
