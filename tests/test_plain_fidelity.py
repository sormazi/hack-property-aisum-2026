from support import test_environment

test_environment()
import copy
import unittest
from test_costume_search import group, product, saved
from test_visual_fidelity import observed
from src.fidelity import check
from src.basket import solve
from src.inventory import reconcile_inner_layers
from src.looks import present_look


def case(
    reference="plain_visible",
    candidate="plain_visible",
    relation="compatible",
    status="assessed",
):
    g = group(
        "inner",
        "top",
        [product("p", "top", 1499)],
        crop=[0.4, 0.3, 0.56, 0.56],
        reference_provenance="image_model_observation",
    )
    observed(
        g,
        g["candidates"][0],
        "close",
        status=status,
        surface=dict(
            reference=reference,
            candidate=candidate,
            relation=relation,
            neckline="similar",
            sleeves="unknown",
            silhouette="similar",
            visibility="visible_region_only",
            reference_visible_text=None,
            candidate_visible_text=None,
        ),
    )
    return g


class PlainSurface(unittest.TestCase):
    def test_plain_black_top_can_pass_visible_details_with_hidden_sleeves(self):
        g = case()
        self.assertEqual(
            check(g["candidates"][0], g)["status"], "passed_visible_details"
        )
        self.assertTrue(solve([g], 15000)["feasible"])
        self.assertEqual(
            g["candidates"][0]["visual"]["inner"]["surface"]["sleeves"], "unknown"
        )

    def test_plain_reference_rejects_unrelated_slogans_and_logos_viewpoint_neutrally(
        self,
    ):
        for title, kind in [
            ("Political campaign T-shirt", "text"),
            ("Religious quote top", "text"),
            ("Sexual slogan top", "text"),
            ("Ordinary sports brand logo top", "logo"),
            ("Cartoon print top", "graphic"),
        ]:
            with self.subTest(title=title):
                g = case(candidate=kind, relation="conflicting")
                g["candidates"][0]["name"] = title
                self.assertEqual(
                    check(g["candidates"][0], g)["reason"],
                    "unrequested_visible_marking",
                )
                r = solve([g], 15000)
                self.assertFalse(r["feasible"])
                self.assertIsNone(r["groups"][0]["selected_id"])
                self.assertEqual(r["missing_components"][0]["component_id"], "inner")

    def test_occluded_reference_does_not_assert_plain_or_hidden_text(self):
        g = case(
            reference="unknown",
            candidate="text",
            relation="unknown",
            status="uncertain",
        )
        self.assertEqual(check(g["candidates"][0], g)["status"], "unassessed")
        self.assertFalse(solve([g], 15000)["feasible"])
        self.assertIsNone(
            g["candidates"][0]["visual"]["inner"]["surface"]["reference_visible_text"]
        )

    def test_explicit_reference_graphic_or_text_is_preserved_regardless_of_viewpoint(
        self,
    ):
        for kind in ["text", "graphic", "logo"]:
            g = case(reference=kind, candidate=kind)
            self.assertTrue(solve([g], 15000)["feasible"])

    def test_explicit_reference_message_conflict_rejected(self):
        g = case(reference="text", candidate="text", relation="conflicting")
        self.assertEqual(check(g["candidates"][0], g)["status"], "rejected")

    def test_missing_or_old_visual_evidence_never_passes(self):
        g = case()
        g["candidates"][0].pop("visual")
        self.assertFalse(solve([g], 15000)["feasible"])
        g = case()
        g["candidates"][0]["visual"]["inner"]["version"] = "region-comparison-v1"
        self.assertFalse(solve([g], 15000)["feasible"])

    def test_neckline_or_silhouette_difference_cannot_be_color_only_pass(self):
        for axis in ["neckline", "sleeves", "silhouette"]:
            g = case()
            g["candidates"][0]["visual"]["inner"]["surface"][axis] = "different"
            self.assertFalse(solve([g], 15000)["feasible"])

    def test_unassessed_saved_slogan_is_unresolved_without_silent_replacement(self):
        g = group("inner", "top", [product("slogan", "top", 1499)])
        data = saved([g])
        data["groups"][0]["crop"] = [0.4, 0.3, 0.56, 0.56]
        before = copy.deepcopy(data)
        r = present_look(data)
        self.assertFalse(r["feasible"])
        self.assertIsNone(r["groups"][0]["selected_id"])
        self.assertEqual(data, before)


class SeparateLayers(unittest.TestCase):
    def groups(self):
        return [
            group(
                "blazer",
                "jacket",
                [],
                crop=[0.3, 0.25, 0.66, 0.57],
                reference_provenance="provider_reference_description",
                reference_features={"color": "cream"},
            ),
            group(
                "generic",
                "shirt",
                [],
                label="black shirt",
                crop=[0.4088, 0.3001, 0.5355, 0.5324],
                reference_provenance="provider_reference_description",
                reference_features={"color": "black"},
            ),
            group(
                "inner",
                "top",
                [],
                label="black scoop-neck top",
                crop=[0.4, 0.3, 0.56, 0.56],
                reference_provenance="image_model_observation",
                reference_features={
                    "color": "black",
                    "shape": "scoop neckline; sleeves hidden by blazer",
                },
            ),
        ]

    def test_cream_blazer_and_inner_top_stay_separate_generic_alias_does_not_duplicate_purchase(
        self,
    ):
        r = reconcile_inner_layers(self.groups())
        self.assertEqual([g["id"] for g in r], ["blazer", "inner"])
        self.assertEqual(r[1]["associated_generic_detection_ids"], ["generic"])

    def test_confirmed_distinct_or_structured_layers_not_merged(self):
        for field, value in [
            ("label", "black collared shirt"),
            ("reference_requirement_source", "user_requested_component"),
            ("locked", True),
            ("quantity", 2),
        ]:
            gs = self.groups()
            gs[1][field] = value
            self.assertEqual(len(reconcile_inner_layers(gs)), 3)


class MissingEvidence(unittest.TestCase):
    def test_photo_detection_without_crop_cannot_use_unassessed_fallback(self):
        g = case()
        g["crop"] = None
        g["reference_detected"] = True
        g["candidates"][0].pop("visual")
        self.assertFalse(solve([g], 15000)["feasible"])

    def test_text_only_piece_flow_has_no_invented_image_requirement(self):
        g = group("top", "top", [product("plain", "top", 500)])
        self.assertTrue(solve([g], 15000)["feasible"])


class FeedbackUpgrade(unittest.IsolatedAsyncioTestCase):
    async def test_exact_reference_correction_survives_schema_upgrade_without_reusing_old_judgment(
        self,
    ):
        import io, json
        from PIL import Image
        from src.visual import VisualSession, packed, digest, VERSION
        from src import config

        raw = io.BytesIO()
        Image.new("RGB", (50, 50), "black").save(raw, format="JPEG")
        g = case()
        g["reference_feedback"] = {
            "reference_key": digest(
                packed(raw.getvalue(), g["crop"])
                + json.dumps(
                    [g["crop"], config.MODEL, "region-comparison-v1"], sort_keys=True
                ).encode()
            ),
            "pairs": [["a", "b"]],
        }
        async with VisualSession(raw.getvalue()) as session:
            await session.compare(g, [], raw.getvalue())
        self.assertEqual(
            g["reference_feedback"]["reference_key"], g["visual_reference_key"]
        )
        self.assertEqual(g["reference_feedback"]["pairs"], [["a", "b"]])
        self.assertNotEqual(VERSION, "region-comparison-v1")


class PlainRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_all_marked_candidates_leave_missing_slot_and_search_plain_detail(
        self,
    ):
        from unittest.mock import patch
        from src.controller import run
        from test_quality_controller import Session, job

        g = case(candidate="text", relation="conflicting")

        async def failed(groups, *args, **kwargs):
            self.assertIn("plain", kwargs["query_hints"]["inner"])
            return groups, [
                dict(
                    component_id="inner",
                    status="search_failed",
                    query="plain black top",
                )
            ]

        with patch("src.search.refine", side_effect=failed) as recovery:
            _, result, _, _ = await run(job([g]), session_factory=Session)
        self.assertEqual(recovery.call_count, 1)
        self.assertIsNone(result["groups"][0]["selected_id"])
        self.assertFalse(result["feasible"])
