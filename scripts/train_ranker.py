"""Offline only: python scripts/train_ranker.py train.json test.json model.json"""

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.search_v2.ranker import fit, Ranker, pair_accuracy, validate_split

p = argparse.ArgumentParser()
p.add_argument("train")
p.add_argument("test")
p.add_argument("output")
p.add_argument("--encoder", required=True)
a = p.parse_args()
train = json.loads(Path(a.train).read_text())
test = json.loads(Path(a.test).read_text())
validate_split(train, test)
artifact = fit(train, encoder=a.encoder)
model = Ranker(artifact)
artifact["metrics"] = dict(
    train_pairs=len(train),
    test_pairs=len(test),
    train_accuracy=pair_accuracy(model, train),
    test_accuracy=pair_accuracy(model, test),
)
Path(a.output).write_text(json.dumps(artifact, indent=2) + "\n")
print(artifact["metrics"])
print("Not approved for serving; independent held-out validation required.")
