"""Preflight licensed reference assets before provider/model spending.
No public copies or catalog exports. Optional thumbnails stay in a private run folder.
"""

import argparse
import shutil, asyncio, hashlib, io, json, time
from pathlib import Path
import httpx
from PIL import Image, ImageOps


async def run(args):
    records = json.loads(Path(args.manifest).read_text())
    sem = asyncio.Semaphore(4)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(
        timeout=20,
        follow_redirects=False,
        headers={
            "User-Agent": "OutfitDiagnostic/1.0 (licensed reference reachability check)"
        },
    ) as client:

        async def one(ref):
            t = time.monotonic()
            row = {
                k: ref[k]
                for k in ["id", "kind", "source_url", "image_url", "annotation_status"]
            }
            async with sem:
                try:
                    if args.transport == "curl":
                        proc = await asyncio.create_subprocess_exec(
                            shutil.which("curl") or "curl",
                            "--fail",
                            "--silent",
                            "--show-error",
                            "--max-time",
                            "20",
                            "--max-filesize",
                            str(15 * 1024 * 1024),
                            ref["image_url"],
                            stdout=asyncio.subprocess.PIPE,
                            stderr=asyncio.subprocess.PIPE,
                        )
                        raw, error = await proc.communicate()
                        if proc.returncode:
                            raise ValueError("curl asset preflight failed")
                        row["transport"] = "curl"
                        row["http_status"] = 200
                    else:
                        async with client.stream("GET", ref["image_url"]) as r:
                            row["http_status"] = r.status_code
                            r.raise_for_status()
                            raw = bytearray()
                            async for chunk in r.aiter_bytes():
                                raw.extend(chunk)
                                if len(raw) > 15 * 1024 * 1024:
                                    raise ValueError("Asset exceeds preflight limit")
                    with Image.open(io.BytesIO(raw)) as im:
                        im.load()
                        row.update(
                            status="decoded",
                            width=im.width,
                            height=im.height,
                            sha256=hashlib.sha256(raw).hexdigest(),
                        )
                        if args.thumbnails:
                            im = ImageOps.exif_transpose(im).convert("RGB")
                            im.thumbnail((900, 900))
                            im.save(out / (ref["id"] + ".jpg"), quality=90)
                except Exception as e:
                    row.update(status="unavailable", error_type=type(e).__name__)
            row["elapsed_s"] = round(time.monotonic() - t, 3)
            return row

        rows = await asyncio.gather(*(one(r) for r in records))
    report = {
        "kind": "reachability_only_not_accuracy",
        "references": rows,
        "decoded": sum(r["status"] == "decoded" for r in rows),
        "human_reviewed": sum(bool(r.get("human_review")) for r in records),
        "license_source": "per-reference source pages and manifest source_notes; no license inferred from image availability",
    }
    (out / "preflight.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "references"}, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", default="benchmarks/references.json")
    p.add_argument("--output", default="benchmark-runs/preflight")
    p.add_argument("--thumbnails", action="store_true")
    p.add_argument("--transport", choices=["httpx", "curl"], default="httpx")
    asyncio.run(run(p.parse_args()))
