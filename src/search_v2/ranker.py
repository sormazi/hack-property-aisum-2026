"""Small pairwise MLP, frozen image features. JSON arrays only, never pickle.

Training is explicit offline work; production requires an operator-pinned artifact
hash and independent validation record. User feedback is not auto-exported here.
"""

import hashlib
import json
import math
from pathlib import Path
from .shortlist import FEATURE_VERSION, FEATURE_NAMES

VERSION = "pairwise-mlp-v1"


class Ranker:
    def __init__(self, artifact):
        import numpy as np

        if (
            artifact.get("version") != VERSION
            or artifact.get("feature_version") != FEATURE_VERSION
            or artifact.get("features") != FEATURE_NAMES
        ):
            raise ValueError("Incompatible ranker")
        self.w = np.asarray(artifact["w"], dtype=float)
        self.b = np.asarray(artifact["b"], dtype=float)
        self.v = np.asarray(artifact["v"], dtype=float)
        if (
            self.w.ndim != 2
            or self.w.shape[0] != len(FEATURE_NAMES)
            or not 1 <= self.w.shape[1] <= 32
            or self.b.shape != (self.w.shape[1],)
            or self.v.shape != self.b.shape
            or not all(np.isfinite(x).all() for x in [self.w, self.b, self.v])
        ):
            raise ValueError("Invalid model arrays")
        self.artifact = artifact

    def score(self, features):
        import numpy as np

        x = np.asarray(features, dtype=float)
        if x.shape != (len(FEATURE_NAMES),) or not np.isfinite(x).all():
            raise ValueError("Invalid features")
        return float(np.tanh(x @ self.w + self.b) @ self.v)

    @classmethod
    def load_validated(cls, path, sha256, encoder):
        raw = Path(path).read_bytes()
        if (
            len(raw) > 100_000
            or not sha256
            or hashlib.sha256(raw).hexdigest() != sha256
        ):
            raise ValueError("Untrusted artifact hash/size")
        artifact = json.loads(raw)
        if (
            artifact.get("encoder") != encoder
            or artifact.get("validation", {}).get("approved") is not True
            or not artifact["validation"].get("report")
        ):
            raise ValueError("Ranker lacks compatible independent validation")
        return cls(artifact)


def fit(rows, *, encoder, seed=7, steps=300, rate=0.02):
    import numpy as np

    if not rows:
        raise ValueError("No authorized reviewed pairs")
    for r in rows:
        if (
            r.get("permission") not in {"licensed", "explicit", "synthetic"}
            or not r.get("reviewed")
            or r.get("signal") != "explicit_pair"
            or not r.get("reference_id")
            or not r.get("product_family")
        ):
            raise ValueError("Training requires authorized explicit reviewed pairs")
    a = np.asarray([r["preferred"] for r in rows], dtype=float)
    z = np.asarray([r["other"] for r in rows], dtype=float)
    if (
        a.shape != (len(rows), len(FEATURE_NAMES))
        or z.shape != a.shape
        or not np.isfinite(a).all()
        or not np.isfinite(z).all()
        or (np.abs(a) > 1).any()
        or (np.abs(z) > 1).any()
    ):
        raise ValueError("Invalid feature matrix")
    rng = np.random.default_rng(seed)
    w = rng.normal(0, 0.1, (len(FEATURE_NAMES), 8))
    b = np.zeros(8)
    v = rng.normal(0, 0.1, 8)
    for _ in range(steps):
        ha = np.tanh(a @ w + b)
        hz = np.tanh(z @ w + b)
        margin = (ha - hz) @ v
        derivative = -1 / (1 + np.exp(np.clip(margin, -40, 40))) / len(rows)
        da = derivative[:, None] * v * (1 - ha * ha)
        dz = -derivative[:, None] * v * (1 - hz * hz)
        dw = a.T @ da + z.T @ dz + 0.001 * w
        db = (da + dz).sum(axis=0)
        dv = (ha - hz).T @ derivative + 0.001 * v
        w -= rate * dw
        b -= rate * db
        v -= rate * dv
    dataset_hash = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    return dict(
        version=VERSION,
        feature_version=FEATURE_VERSION,
        features=FEATURE_NAMES,
        encoder=encoder,
        seed=seed,
        steps=steps,
        dataset_sha256=dataset_hash,
        w=w.tolist(),
        b=b.tolist(),
        v=v.tolist(),
        synthetic_only=all(r["permission"] == "synthetic" for r in rows),
        validation={"approved": False, "report": None},
    )


def pair_accuracy(model, rows):
    return (
        sum(model.score(r["preferred"]) > model.score(r["other"]) for r in rows)
        / len(rows)
        if rows
        else None
    )


def validate_split(train, test):
    for field in ["reference_id", "product_family"]:
        if {r[field] for r in train} & {r[field] for r in test}:
            raise ValueError("Train/test leakage: " + field)
