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
                surface=dict(reference="plain_visible", candidate="plain_visible", relation="compatible", visibility="visible_region_only", neckline="similar", sleeves="similar", silhouette="similar"),
                precision=dict(
                    status="MATCH",
                    same_visible_region=True,
                    candidate=item,
                    checked_attributes=["silhouette"],
                ),
            )

        calls = []

        async def chat(messages, **kwargs):
            ids = [
                part["text"].split(": ", 1)[1]
                for part in messages[1]["content"]
                if part.get("type") == "text"
                and part["text"].startswith("candidate_id: ")
            ]
            calls.append(ids)
            body = dict(reference=item, judgments=[row(i) for i in ids])
            return {"finish_reason": "stop", "message": {"content": json.dumps(body)}}

        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=chat),
        ):
            images = {
                "https://example.com/a.png": png("blue"),
                "https://example.com/b.png": png("green"),
            }
            async with VisualSession(png(), max_candidates=2, batch_size=2) as s:
                s.fetch = AsyncMock(side_effect=lambda url: images[url])
                groups, record = await s.rank([g])
        for p in groups[0]["candidates"]:
            v = p["visual"]["c"]
            self.assertEqual(v["precision"]["reference"]["garment_type"], "sweater")
        # Two candidates on an idle three-slot model run as two parallel calls.
        self.assertEqual(sorted(calls), [["a"], ["b"]])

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


class UnverifiedPoolsRecover(unittest.TestCase):
    def test_failed_comparisons_lead_to_recovery_not_a_dead_end(self):
        from src.basket import solve
        from src.quality import evaluate

        g = piece("sweater")
        for p in g["candidates"]:
            p["visual_unavailable"] = {"c": "comparison_failed"}
        a = evaluate([g], solve([g], 15000), attempted=["c"])[0]
        self.assertEqual(a["action"], "REFINE_QUERY")
        self.assertEqual(a["reason"], "retained_candidates_unverified")
        self.assertTrue(a["unresolved"])

    def test_assessed_rejections_are_not_relabelled_unverified(self):
        from src.basket import solve
        from src.quality import evaluate

        g = evidence(
            piece("skirt"),
            differences=[critical("plaid colors", "blue/pink", "red/black")],
        )
        a = evaluate([g], solve([g], 15000), attempted=["c"])[0]
        self.assertNotEqual(a["reason"], "retained_candidates_unverified")
        self.assertIsNone(
            next(r for r in solve([g], 15000)["groups"] if r["id"] == "c").get(
                "selected_id"
            )
        )


class MalformedAnswers(unittest.IsolatedAsyncioTestCase):
    def test_json_object_extracted_from_fences_or_prose(self):
        from src.visual import envelope_text

        self.assertEqual(envelope_text('```json\n{"a": 1}\n```'), '{"a": 1}')
        self.assertEqual(envelope_text('Here you go: {"a": 1} done'), '{"a": 1}')
        self.assertEqual(envelope_text("no json"), "no json")

    async def test_one_retry_then_verdict_or_unverified(self):
        from src.visual import AXES, VisualSession

        def answer(cid):
            item = dict(garment_type="sweater", visibility="adequate")
            return json.dumps(
                dict(
                    reference=item,
                    judgments=[
                        dict(
                            candidate_id=cid,
                            status="assessed",
                            grade="close",
                            axes={k: "similar" for k in AXES},
                            foreground_isolated=True,
                            surface=dict(reference="plain_visible", candidate="plain_visible", relation="compatible", visibility="visible_region_only", neckline="similar", sleeves="similar", silhouette="similar"),
                            precision=dict(
                                status="MATCH",
                                same_visible_region=True,
                                candidate=item,
                                checked_attributes=["silhouette"],
                            ),
                        )
                    ],
                )
            )

        for replies, expect_verdict in (
            (["not json at all", None], True),
            (["not json", "still not json"], False),
        ):
            g = piece("sweater")
            g["candidates"][0]["image_url"] = "https://example.com/a.png"
            cid = g["candidates"][0]["id"]
            queue = list(replies)

            async def chat(messages, **kwargs):
                text = queue.pop(0)
                return {
                    "finish_reason": "stop",
                    "message": {"content": text if text else answer(cid)},
                }

            with (
                patch("src.visual.image_supported", return_value=True),
                patch("src.visual.chat", new=chat),
            ):
                async with VisualSession(png(), max_candidates=1, batch_size=1) as s:
                    s.fetch = AsyncMock(return_value=png("blue"))
                    groups, record = await s.rank([g])
            p = groups[0]["candidates"][0]
            self.assertEqual(record["model_calls"], 2)
            self.assertEqual(bool(p.get("visual", {}).get("c")), expect_verdict)
            if not expect_verdict:
                self.assertEqual(p["visual_unavailable"]["c"], "invalid_visual_schema")
                self.assertTrue(
                    all(r.get("validation_status") == "invalid" and r.get("validation_errors") for r in record["comparison_requests"])
                )


class WallAllowance(unittest.IsolatedAsyncioTestCase):
    async def test_no_new_wave_after_allowance_and_result_is_honest_partial(self):
        from src.controller import run

        g = piece("sweater")
        calls = []

        class Session:
            used_seconds = 0
            deadline = 180
            max_components = 3

            def __init__(self, *args, **kwargs):
                self.telemetry = dict(model_calls=0, image_downloads=0, cache_hits=0)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def rank(self, groups, *args, **kwargs):
                calls.append(kwargs.get("target_ids"))
                return groups, dict(stage="visual_comparison")

        job = dict(
            request=dict(image_url="https://example.com/ref.jpg", budget_cents=15000),
            groups=[g],
        )
        with patch("src.search.refine", new=AsyncMock()) as refine:
            groups, result, logs, warnings = await run(
                job, session_factory=Session, wall_seconds=0
            )
        self.assertEqual(calls, [])
        refine.assert_not_called()
        row = next(r for r in result["groups"] if r["id"] == "c")
        self.assertIsNone(row.get("selected_id"))
        self.assertEqual(row.get("recovery_stop_reason"), "search_time_allowance_reached")


class ColorLightness(unittest.TestCase):
    """Fresh run selected a navy half-zip for a pale baby-blue sweater; never again."""

    def test_pale_blue_against_navy_is_a_conflict_even_if_model_says_match(self):
        g = evidence(
            piece("top"),
            reference={"color": "Pale light blue"},
            candidate={"color": "navy blue"},
            differences=[minor("front closure", "full zip", "half zip")],
        )
        verdict = component(g["candidates"][0], g)
        self.assertEqual(verdict["status"], "CONTRADICTION")
        self.assertIn(
            "color_lightness", [c["attribute"] for c in verdict["critical_conflicts"]]
        )

    def test_same_lightness_shade_and_multicolor_are_not_flagged(self):
        g = evidence(
            piece("top"),
            reference={"color": "baby blue"},
            candidate={"color": "light blue"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "MATCH")
        g = evidence(
            piece("skirt"),
            reference={"color": "Pink, blue, purple, and black plaid"},
            candidate={"color": "pale pink plaid"},
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "MATCH")


class PlainTopSurfaceSafeguard(unittest.TestCase):
    """Fresh streetwear run: a $10 plain crew sweatshirt (model MATCH, close) was
    rejected only because the reference chest marking was unreadable."""

    def surface(self, reference, candidate, relation="unknown", **extra):
        from test_visual_fidelity import observed

        g = piece("sweatshirt")
        p = g["candidates"][0]
        observed(
            g,
            p,
            "close",
            surface=dict(
                reference=reference,
                candidate=candidate,
                relation=relation,
                neckline=extra.get("neckline", "similar"),
                sleeves="similar",
                silhouette="similar",
                visibility="visible_region_only",
            ),
        )
        return p, g

    def test_unreadable_reference_with_plain_candidate_proceeds(self):
        from src.fidelity import check

        p, g = self.surface("unknown", "plain_visible")
        self.assertNotEqual(check(p, g)["reason"], "garment_surface_compatibility_unknown")
        self.assertNotEqual(check(p, g)["status"], "rejected")

    def test_structure_conflict_still_rejected_after_unreadable_surface(self):
        from src.fidelity import check

        p, g = self.surface("unknown", "plain_visible", neckline="different")
        self.assertEqual(check(p, g)["reason"], "visible_garment_structure_conflict")

    def test_candidate_marking_or_unobserved_candidate_stays_unverified(self):
        from src.fidelity import check

        for candidate in ("text", "graphic", "logo", "unknown"):
            p, g = self.surface("unknown", candidate)
            self.assertEqual(check(p, g)["status"], "unassessed", candidate)

    def test_plain_reference_against_slogan_still_rejected(self):
        from src.fidelity import check

        p, g = self.surface("plain_visible", "text", relation="conflicting")
        self.assertEqual(check(p, g)["reason"], "unrequested_visible_marking")


class ModelUnknownFromUnreadableReference(unittest.TestCase):
    def occluded(self):
        return dict(
            attribute="chest graphic/text",
            severity="unknown",
            reference_observation="tiny mark, unreadable",
            candidate_observation="plain chest",
            visibility_basis="occluded_or_unknown",
        )

    def test_model_unknown_with_only_unobservable_reference_detail_is_close(self):
        g = evidence(
            piece("sweatshirt"),
            status="UNKNOWN",
            reference={"graphics": "unknown"},
            differences=[self.occluded(), minor("gray tone", "pale gray", "heather")],
        )
        g["candidates"][0]["visual"]["c"]["status"] = "uncertain"
        verdict = component(g["candidates"][0], g)
        self.assertEqual(verdict["status"], "MATCH")
        self.assertEqual(
            verdict["reason"],
            "supported_close_alternative_reference_detail_unobservable",
        )
        self.assertIn("chest graphic/text", verdict["unknowns"])

    def test_observed_but_ungraded_difference_keeps_it_unverified(self):
        seen = dict(self.occluded(), visibility_basis="observed_same_region")
        g = evidence(
            piece("sweatshirt"),
            status="UNKNOWN",
            reference={"graphics": "unknown"},
            differences=[seen],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_model_unknown_without_any_unobservable_reference_detail_stays(self):
        g = evidence(piece("pants"), status="UNKNOWN")
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_never_overrides_contradiction(self):
        g = evidence(
            piece("sweatshirt"),
            status="CONTRADICTION",
            reference={"graphics": "unknown"},
            differences=[self.occluded()],
        )
        self.assertNotEqual(component(g["candidates"][0], g)["status"], "MATCH")
