"""Exercise the pure template/colour module through Node, against the real CATEGORIES."""

import json
import subprocess
import unittest
from pathlib import Path

from src.products import CATEGORIES

ROOT = Path(__file__).resolve().parent.parent
HARNESS = Path(__file__).resolve().parent / "garment_templates_harness.mjs"


def evaluate(categories=(), labels=()):
    result = subprocess.run(
        ["node", str(HARNESS)],
        input=json.dumps(
            {"categories": list(categories), "labels": list(labels)}
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
        timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError("node harness failed:\n" + result.stderr)
    return json.loads(result.stdout)


class GarmentTemplates(unittest.TestCase):
    def test_every_category_maps_to_a_template_or_is_not_drawn(self):
        out = evaluate(categories=CATEGORIES)
        mapping = out["templateMap"]
        self.assertEqual(set(mapping), set(CATEGORIES))
        self.assertGreaterEqual(len(out["colorNames"]), 40)
        for category, template in mapping.items():
            self.assertTrue(
                template is None or template in out["templateNames"],
                f"{category} returned unknown template {template!r}",
            )
        expected = {
            "t-shirt": "tshirt",
            "shirt": "shirt",
            "dress": "dress",
            "pants": "pants",
            "skirt": "skirt",
            "jacket": "jacket",
            "coat": "coat",
            "shoe": "shoe",
            "hat": "hat",
            "glasses": "glasses",
            "bag": None,
            "watch": None,
            "sock": None,
        }
        for category, template in expected.items():
            self.assertEqual(mapping[category], template, category)

    def test_colour_word_extraction(self):
        out = evaluate(
            labels=[
                "Navy Blue Wool Sweater",
                "red leather jacket",
                "Charcoal Grey Blazer",
                "no colour here",
                "Burgundy shoulder bag",
                "sky blue top",
                "royal blue dress",
            ]
        )
        self.assertEqual(
            out["colors"],
            [
                0x202B47,
                0xA92822,
                0x3A3D3C,
                None,
                0x5B2030,
                0x8BB7D8,
                0x2449A1,
            ],
        )


if __name__ == "__main__":
    unittest.main()
