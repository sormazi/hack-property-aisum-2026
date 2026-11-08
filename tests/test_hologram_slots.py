"""Exercise static/hologram-slots.js itself through Node, not a Python mirror."""

import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HARNESS = Path(__file__).resolve().parent / "hologram_slots_harness.mjs"


def product(group_id, name=None):
    return {
        "id": "p-" + group_id,
        "name": name or ("Item " + group_id),
        "image_url": "https://example.com/%s.jpg" % group_id,
        "price_cents": 100,
    }


def group(group_id, category, included=True, owned=False, selected=True, name=None):
    item = product(group_id, name)
    return {
        "id": group_id,
        "category": category,
        "label": category,
        "included": included,
        "owned": owned,
        "selected_id": item["id"] if selected else None,
        "candidates": [item],
    }


def look(*groups):
    return {"groups": list(groups)}


def evaluate(*looks):
    result = subprocess.run(
        ["node", str(HARNESS)],
        input=json.dumps(list(looks)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
        timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError("node harness failed:\n" + result.stderr)
    return json.loads(result.stdout)


class SlotMapping(unittest.TestCase):
    def test_main_slots_keep_outer_and_ignore_bag(self):
        out = evaluate(
            look(
                group("0", "t-shirt"),
                group("1", "pants"),
                group("2", "shoe"),
                group("3", "hat"),
                group("4", "jacket"),
                group("5", "bag"),
            )
        )[0]
        self.assertEqual(
            [p["slot"] for p in out["slots"]],
            ["head", "torso", "outer", "legs", "feet"],
        )
        self.assertEqual(out["count"], 5)
        self.assertEqual([p["groupId"] for p in out["slots"]], ["3", "0", "4", "1", "2"])
        self.assertNotIn("bag", [p["category"] for p in out["slots"]])

    def test_dress_fills_torso_and_legs(self):
        out = evaluate(
            look(group("0", "dress"), group("1", "pants"), group("2", "shoe"))
        )[0]
        self.assertEqual([p["slot"] for p in out["slots"]], ["full", "feet"])
        self.assertEqual([p["groupId"] for p in out["slots"]], ["0", "2"])
        self.assertEqual(out["count"], 2)

    def test_no_hat_and_excluded_groups(self):
        out = evaluate(
            look(
                group("0", "shirt"),
                group("1", "hat", included=False),
                group("2", "shoe"),
            )
        )[0]
        self.assertEqual([p["slot"] for p in out["slots"]], ["torso", "feet"])
        self.assertEqual(out["count"], 2)

    def test_group_without_usable_selection_is_ignored(self):
        out = evaluate(
            look(
                group("0", "pants", selected=False),
                group("1", "top", selected=False),
                group("2", "shoe"),
            )
        )[0]
        self.assertEqual([p["slot"] for p in out["slots"]], ["feet"])
        self.assertEqual(out["count"], 1)

    def test_earliest_group_wins_within_a_slot_and_owned_still_shows(self):
        out = evaluate(
            look(
                group("0", "sweater", owned=True),
                group("1", "shirt"),
                group("2", "shoe"),
            )
        )[0]
        self.assertEqual([p["groupId"] for p in out["slots"]], ["0", "2"])
        self.assertEqual(out["slots"][0]["productId"], "p-0")

    def test_accessories_only_is_empty(self):
        out = evaluate(look(group("0", "watch"), group("1", "necklace")))[0]
        self.assertEqual(out["slots"], [])
        self.assertEqual(out["count"], 0)

    def test_full_outfit_slot_order(self):
        out = evaluate(
            look(
                group("0", "coat"),
                group("1", "skirt"),
                group("2", "headband"),
                group("3", "sock"),
                group("4", "tank top"),
            )
        )[0]
        self.assertEqual(
            [p["slot"] for p in out["slots"]],
            ["head", "torso", "outer", "legs", "feet"],
        )
        self.assertEqual([p["groupId"] for p in out["slots"]], ["2", "4", "0", "1", "3"])
        self.assertEqual(out["count"], 5)

    def test_hat_and_glasses_use_separate_slots(self):
        out = evaluate(
            look(
                group("0", "hat"),
                group("1", "glasses"),
                group("2", "shirt"),
                group("3", "jacket"),
                group("4", "pants"),
                group("5", "shoe"),
            )
        )[0]
        self.assertEqual(
            [p["slot"] for p in out["slots"]],
            ["head", "face", "torso", "outer", "legs", "feet"],
        )
        self.assertEqual(out["count"], 6)
        self.assertEqual(out["slots"][1]["category"], "glasses")

    def test_glasses_alone_reach_the_face(self):
        out = evaluate(look(group("0", "glasses")))[0]
        self.assertEqual([p["slot"] for p in out["slots"]], ["face"])
        self.assertEqual(out["count"], 1)


if __name__ == "__main__":
    unittest.main()
