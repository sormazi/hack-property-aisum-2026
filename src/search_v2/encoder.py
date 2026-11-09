"""Allowlisted, pinned, frozen encoders. No remote code or pickle loading."""

import hashlib
import io
import json
import math
from pathlib import Path

SPECS = {
    "siglip2": (
        "google/siglip2-base-patch16-224",
        "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2",
    ),
    "fashion": (
        "Marqo/marqo-fashionSigLIP",
        "c56244cc94f92419e8369fa71efdaf403b124ce8",
    ),
}
PREPROCESS_VERSION = "rgb-224-squash-v1"


def crop_bytes(raw, crop=None):
    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    if crop is not None:
        if len(crop) != 4 or not all(
            isinstance(x, (int, float)) and math.isfinite(x) for x in crop
        ):
            raise ValueError("Invalid crop")
        x1, y1, x2, y2 = crop
        if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
            raise ValueError("Invalid crop")
        image = image.crop(
            (
                int(x1 * image.width),
                int(y1 * image.height),
                max(int(x2 * image.width), int(x1 * image.width) + 1),
                max(int(y2 * image.height), int(y1 * image.height) + 1),
            )
        )
    return image


def cache_key(raw, crop, encoder, policy):
    # No URL/user ID in cache keys; scopes are still physically separate below.
    return hashlib.sha256(
        raw
        + json.dumps(
            [crop, encoder, PREPROCESS_VERSION, policy], sort_keys=True
        ).encode()
    ).hexdigest()


class FrozenEncoder:
    def __init__(self, name="siglip2", *, local_only=True, device="cpu"):
        import torch
        from huggingface_hub import snapshot_download

        if name not in SPECS:
            raise ValueError("Encoder not allowlisted")
        model_id, revision = SPECS[name]
        self.version = f"{model_id}@{revision}"
        self.name, self.device = name, device
        files = (
            ["config.json", "preprocessor_config.json", "model.safetensors"]
            if name == "siglip2"
            else ["open_clip_config.json", "open_clip_model.safetensors"]
        )
        root = Path(
            snapshot_download(
                model_id,
                revision=revision,
                allow_patterns=files,
                local_files_only=local_only,
            )
        )
        if name == "siglip2":
            from transformers import SiglipVisionModel

            self.model = (
                SiglipVisionModel.from_pretrained(
                    root, use_safetensors=True, local_files_only=True
                )
                .eval()
                .to(device)
            )
        else:
            import timm
            from safetensors.torch import load_file

            self.model = timm.create_model(
                "vit_base_patch16_siglip_224", pretrained=False, num_classes=0
            )
            state = load_file(str(root / "open_clip_model.safetensors"))
            vision = {
                k.removeprefix("visual.trunk."): v
                for k, v in state.items()
                if k.startswith("visual.trunk.")
            }
            self.model.load_state_dict(vision, strict=True)
            self.model.eval().to(device)
        for p in self.model.parameters():
            p.requires_grad_(False)
        self.inference_calls = 0

    def encode(self, images):
        import numpy as np
        import torch

        if not images:
            return []
        # Both pinned model configs specify RGB, 224, bicubic squash, mean/std .5.
        from PIL import Image

        pixels = torch.stack(
            [
                torch.from_numpy(
                    np.array(
                        i.resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32
                    ).copy()
                ).permute(2, 0, 1)
                / 127.5
                - 1
                for i in images
            ]
        ).to(self.device)
        with torch.inference_mode():
            values = (
                self.model(pixel_values=pixels).pooler_output
                if self.name == "siglip2"
                else self.model(pixels)
            )
            values = torch.nn.functional.normalize(values.float(), dim=-1)
        self.inference_calls += 1
        return values.cpu().tolist()


class RequestEmbeddings:
    """No cross-request reference retention, and no public cache until terms verified."""

    def __init__(self, encoder, policy):
        self.encoder, self.policy = encoder, policy
        self.private, self.public = {}, {}
        self.hits = 0

    def batch(self, records):
        # record: (raw bytes, normalized crop or None, private reference bool)
        keys, missing, slots = [], [], []
        for raw, crop, private in records:
            key = cache_key(raw, crop, self.encoder.version, self.policy)
            cache = self.private if private else self.public
            keys.append((cache, key))
            if key in cache:
                self.hits += 1
            else:
                missing.append(crop_bytes(raw, crop))
                slots.append((cache, key))
        if missing:
            for (cache, key), vector in zip(
                slots, self.encoder.encode(missing), strict=True
            ):
                cache[key] = vector
        return [cache[key] for cache, key in keys]

    def clear(self):
        self.private.clear()
        self.public.clear()
