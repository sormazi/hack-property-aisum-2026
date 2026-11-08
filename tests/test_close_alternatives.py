"""Close-alternative evidence: unknown is not a requirement, conflicts still veto."""

from support import test_environment

test_environment()
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from test_costume_search import group, product
from test_precision_policy import evidence
from test_parallel_search import png
from src.precision import canonical_checks, component


def critical(attribute, ref, cand):
    return dict(
        attribute=attribute,
        severity="critical",
        reference_observation=ref,
        candidate_observation=cand,
        visibility_basis="observed_same_region",
    )


def minor(attribute, ref, cand):
    return dict(critical(attribute, ref, cand), severity="minor")


def piece(category, cid="c"):
    return group(
        cid,
        category,
        [product(cid + "-p", category, 2000)],
        crop=[0.2, 0.2, 0.7, 0.7],
        reference_match_required=True,
    )


class UnreadableReferenceMarking(unittest.TestCase):
    """Streetwear case: chest marking on the reference cannot be read."""

    def test_plain_candidate_is_not_blocked_by_unreadable_reference(self):
        g = evidence(
            piece("sweatshirt"),
            reference={"graphics": "unknown"},
            candidate={"graphics": "none_visible"},
            unknowns=["reference chest marking unreadable"],
        )
        verdict = component(g["candidates"][0], g)
        self.assertEqual(verdict["status"], "MATCH")
        self.assertIn("reference chest marking unreadable", verdict["unknowns"])

    def test_candidate_graphic_still_needs_reference_support(self):
        g = evidence(
            piece("sweatshirt"),
            reference={"graphics": "unknown"},
            candidate={"graphics": "text"},
        )
        verdict = component(g["candidates"][0], g)
        self.assertEqual(verdict["status"], "UNKNOWN")
        self.assertEqual(
            verdict["reason"], "candidate_marking_without_reference_support"
        )

    def test_unobserved_candidate_surface_is_unverified_not_a_pass(self):
        g = evidence(piece("top"), candidate={"graphics": "unknown"})
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")


class KnownNegativesStayRejected(unittest.TestCase):
    def test_plain_inner_top_against_slogan_tee(self):
        g = evidence(
            piece("t-shirt"),
            reference={"graphics": "none_visible"},
            candidate={"graphics": "text"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_button_down_against_crew_tee(self):
        g = evidence(
            piece("shirt"),
            reference={"construction": "collared_button_front"},
            candidate={"construction": "crew_neck_tee"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_fitted_denim_against_extreme_baggy(self):
        g = evidence(
            piece("pants"),
            reference={"fit": "regular"},
            candidate={"fit": "extreme_baggy"},
            checked_attributes=["Exposed upper-leg fit"],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_ordinary_against_tactical_belt(self):
        g = evidence(
            piece("belt"),
            reference={"belt_style": "ordinary"},
            candidate={"belt_style": "tactical"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_watch_case_shape(self):
        g = evidence(
            piece("watch"),
            reference={"watch_shape": "rectangular"},
            candidate={"watch_shape": "round"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_plain_bag_against_graphic_bag(self):
        g = evidence(
            piece("bag"),
            reference={"graphics": "none_visible"},
            candidate={"graphics": "graphic"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_model_declared_critical_difference_vetoes(self):
        g = evidence(
            piece("skirt"),
            differences=[
                critical("plaid colors", "blue/pink plaid", "red/black plaid")
            ],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")

    def test_contradiction_without_attributable_conflict_is_not_promoted(self):
        g = evidence(
            piece("jacket"),
            status="CONTRADICTION",
            differences=[minor("sleeve", "smooth", "ruched")],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")


class CloseAlternatives(unittest.TestCase):
    def test_minor_differences_are_eligible_and_disclosed(self):
        g = evidence(
            piece("sweater"),
            differences=[
                minor("closure", "full center zip", "half zip"),
                minor("length", "cropped at waist", "hip length"),
            ],
        )
        verdict = component(g["candidates"][0], g)
        self.assertEqual(verdict["status"], "MATCH")
        self.assertEqual(verdict["reason"], "supported_close_alternative")
        self.assertEqual(len(verdict["minor_differences"]), 2)

    def test_free_text_pants_checks_count_when_both_values_observed(self):
        # Recorded real judgment shape: model MATCH, close, minor differences only.
        g = evidence(
            piece("pants"),
            checked_attributes=["Exposed upper-leg fit", "Color"],
            differences=[minor("denim color", "mid blue", "lighter blue")],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "MATCH")

    def test_free_text_check_without_observed_values_is_unverified(self):
        g = evidence(
            piece("pants"),
            reference={"fit": "unknown", "silhouette": None},
            checked_attributes=["Exposed upper-leg fit"],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_occluded_unknown_is_disclosed_but_observed_unknown_blocks(self):
        occluded = dict(
            attribute="opening structure",
            severity="unknown",
            reference_observation="hidden by trouser hem",
            candidate_observation="visible",
            visibility_basis="occluded_or_unknown",
        )
        g = evidence(piece("pants"), differences=[occluded])
        verdict = component(g["candidates"][0], g)
        self.assertEqual(verdict["status"], "MATCH")
        self.assertIn("opening structure", verdict["unknowns"])
        observed = dict(occluded, visibility_basis="observed_same_region")
        g = evidence(piece("pants"), differences=[observed])
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_check_names_map_on_word_boundaries(self):
        self.assertNotIn("closures", canonical_checks(["color placement"]))
        self.assertNotIn("neckline", canonical_checks(["necklace"]))
        self.assertIn("neckline", canonical_checks(["high neckline"]))
        self.assertIn("length", canonical_checks(["shaft length"]))
        self.assertIn("closures", canonical_checks(["lace-up closure"]))


class BatchReferenceObservedOnce(unittest.IsolatedAsyncioTestCase):
    async def test_shared_reference_restored_into_each_judgment(self):
        from src.visual import AXES, VisualSession, comparison_schema

        schema = comparison_schema("sweater")
        self.assertIn("reference", schema["required"])
        self.assertNotIn(
            "reference", schema["$defs"]["PrecisionEvidence"]["properties"]
        )
        g = piece("sweater")
        g["candidates"] = [product(i, "sweater", 1000) for i in ("a", "b")]
        for p in g["candidates"]:
            p["image_url"] = f"https://example.com/{p['id']}.png"
        item = dict(
            garment_type="sweater",
            visibility="adequate",
            graphics="none_visible",
            silhouette="cropped",
        )

        def row(cid):
            return dict(
                candidate_id=cid,
                status="assessed",
                grade="close",
                axes={k: "similar" for k in AXES},
                foreground_isolated=True,
                precision=dict(
                    status="MATCH",
                    same_visible_region=True,
                    candidate=item,
                    checked_attributes=["silhouette"],
                ),
            )

        async def chat(messages, **kwargs):
            body = dict(reference=item, judgments=[row("a"), row("b")])
            return {"finish_reason": "stop", "message": {"content": json.dumps(body)}}

        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=chat),
        ):
            async with VisualSession(png(), max_candidates=2, batch_size=2) as s:
                s.fetch = AsyncMock(return_value=png("blue"))
                groups, record = await s.rank([g])
        for p in groups[0]["candidates"]:
            v = p["visual"]["c"]
            self.assertEqual(v["precision"]["reference"]["garment_type"], "sweater")
        self.assertEqual(record["model_calls"], 1)

    async def test_missing_reference_is_invalid_not_a_pass(self):
        from src.visual import AXES, VisualSession

        g = piece("sweater")
        g["candidates"][0]["image_url"] = "https://example.com/a.png"

        async def chat(messages, **kwargs):
            body = dict(
                judgments=[
                    dict(
                        candidate_id=g["candidates"][0]["id"],
                        status="assessed",
                        grade="close",
                        axes={k: "similar" for k in AXES},
                        foreground_isolated=True,
                        precision=dict(
                            status="MATCH",
                            same_visible_region=True,
                            candidate=dict(visibility="adequate"),
                            checked_attributes=["silhouette"],
                        ),
                    )
                ]
            )
            return {"finish_reason": "stop", "message": {"content": json.dumps(body)}}

        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=chat),
        ):
            async with VisualSession(png(), max_candidates=1, batch_size=1) as s:
                s.fetch = AsyncMock(return_value=png("blue"))
                groups, _ = await s.rank([g])
        p = groups[0]["candidates"][0]
        self.assertFalse(p.get("visual", {}).get("c"))
        self.assertEqual(p["visual_unavailable"]["c"], "invalid_visual_schema")


if __name__ == "__main__":
    unittest.main()
