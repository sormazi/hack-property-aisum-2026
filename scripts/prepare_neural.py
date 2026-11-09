"""Explicit operator download; runtime uses local files only."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.search_v2.encoder import FrozenEncoder

if __name__ == "__main__":
    import argparse, time

    p = argparse.ArgumentParser()
    p.add_argument("encoder", choices=["siglip2", "fashion"])
    a = p.parse_args()
    start = time.monotonic()
    model = FrozenEncoder(a.encoder, local_only=False)
    print(
        {"encoder": model.version, "load_seconds": round(time.monotonic() - start, 3)}
    )
