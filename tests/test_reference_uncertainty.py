"""Reference uncertainty is distinct from failed candidate assessment."""

from support import test_environment

test_environment()
import copy
import unittest
from test_costume_search import group, product, saved
from test_precision_policy import evidence
from src.precision import component
from src.fidelity import check
from src.basket import solve


class ReferenceUncertainty(unittest.TestCase):
    def setUp(self):
        self.g = evidence(
            group(
                "c", "sweatshirt", [product("p", "sweatshirt", 400)], crop=[0, 0, 1, 1]
            ),
            status="UNKNOWN",
            reference=dict(
                garment_type="crewneck sweatshirt",
                construction="crew_neck_tee",
                fit="relaxed",
                neckline="ribbed crew",
                sleeves="long ribbed cuffs",
                graphics="unknown",
                color="off-white",
            ),
            candidate=dict(
                garment_type="crewneck sweatshirt",
                construction="crew_neck_tee",
                fit="relaxed",
                neckline="ribbed crew",
                sleeves="long ribbed cuffs",
                color="light gray",
            ),
            differences=[
                dict(
                    attribute="chest print/text",
                    severity="unknown",
                    reference_observation="faint unreadable marking",
                    candidate_observation="no visible marking",
                    visibility_basis="observed_same_region",
                ),
                dict(
                    attribute="color shade",
                    severity="minor",
                    reference_observation="off-white",
                    candidate_observation="light gray",
                    visibility_basis="observed_same_region",
                ),
            ],
            unknowns=["reference chest text content"],
        )
        self.g["reference_match_required"] = True
        self.v = self.g["candidates"][0]["visual"]["c"]
        self.v["axes"].update(
            type_structure="similar",
            silhouette_fit="similar",
            color_placement="similar",
            graphic_motif="unknown",
        )
        self.v["surface"].update(
            reference="unknown",
            candidate="plain_visible",
            relation="unknown",
            sleeves="similar",
        )

    def test_supported_alternative_selected_with_uncertainty_and_differences(self):
        p = self.g["candidates"][0]
        a = component(p, self.g)
        self.assertEqual(a["status"], "MATCH")
        self.assertEqual(a["match_kind"], "close_alternative")
        self.assertTrue(a["unknowns"])
        self.assertEqual(a["minor_differences"][0]["attribute"], "color shade")
        self.assertEqual(check(p, self.g)["status"], "passed_visible_details")
        r = solve([self.g], 15000)
        self.assertEqual(r["groups"][0]["selected_id"], "p")
        self.assertEqual(r["total_cents"], 400)

    def test_minor_neutral_shade_and_fit_are_not_exact_identity_requirements(self):
        e = self.v["precision"]
        e["reference"].update(
            construction="other", garment_type="sweatshirt", color="Light gray"
        )
        e["candidate"].update(
            construction="other",
            garment_type="crew-neck sweatshirt",
            color="White",
            fit="regular",
        )
        self.v["axes"]["color_placement"] = "different"
        e["differences"].append(
            dict(
                attribute="fit",
                severity="minor",
                reference_observation="Relaxed fit",
                candidate_observation="More regular fit",
                visibility_basis="observed_same_region",
            )
        )
        self.assertEqual(solve([self.g], 15000)["total_cents"], 400)
        e["candidate"]["color"] = "Black"
        self.assertIsNone(solve([self.g], 15000)["groups"][0]["selected_id"])

    def test_unknown_reference_field_needs_no_duplicate_difference_row(self):
        self.v["precision"]["differences"] = []
        self.assertEqual(
            component(self.g["candidates"][0], self.g)["match_kind"],
            "close_alternative",
        )
        self.assertEqual(solve([self.g], 15000)["total_cents"], 400)

    def test_unknown_label_cannot_hide_a_recognizable_reference_motif(self):
        self.v["precision"]["reference"]["motif"] = "Nike swoosh"
        self.assertNotEqual(
            component(self.g["candidates"][0], self.g)["status"], "MATCH"
        )
        self.assertIsNone(solve([self.g], 15000)["groups"][0]["selected_id"])

    def test_uncertain_reference_is_not_failed_candidate_assessment(self):
        self.v["status"] = "uncertain"
        self.v["precision"]["differences"][0]["attribute"] = "Chest surface"
        self.assertEqual(
            component(self.g["candidates"][0], self.g)["match_kind"],
            "close_alternative",
        )
        self.assertEqual(solve([self.g], 15000)["total_cents"], 400)
        self.v["precision"]["candidate"]["visibility"] = "insufficient"
        self.assertNotEqual(
            component(self.g["candidates"][0], self.g)["status"], "MATCH"
        )

    def test_existing_client_evidence_discloses_uncertainty_without_mutating_raw_verdict(
        self,
    ):
        from src.looks import present_client_look

        data = saved([self.g], 15000)
        shown = present_client_look(data)
        v = shown["groups"][0]["candidates"][0]["visual"]["c"]
        self.assertTrue(
            any("Graphic identity is unverified" in d for d in v["uncertain_details"])
        )
        self.assertEqual(
            data["groups"][0]["candidates"][0]["visual"]["c"]["precision"]["status"],
            "UNKNOWN",
        )
        self.assertNotIn("precision_quality", shown)

    def test_unreadable_mark_cannot_become_a_required_graphic(self):
        e = self.v["precision"]
        e["status"] = "CONTRADICTION"
        e["reference"].update(
            graphics="graphic",
            motif="Small faint chest marking; exact text unclear",
            graphic_scale="Small",
            unknown_attributes=["Exact chest graphic text"],
        )
        e["differences"][0]["severity"] = "critical"
        self.v["surface"].update(reference="graphic", relation="conflicting")
        self.v["axes"]["graphic_motif"] = "different"
        self.assertEqual(
            component(self.g["candidates"][0], self.g)["match_kind"],
            "close_alternative",
        )
        self.assertEqual(solve([self.g], 15000)["total_cents"], 400)
        for motif in (
            "Small faint Nike swoosh; text unclear",
            "Large red heart",
            "Small faint floral graphic; text unclear",
        ):
            with self.subTest(motif=motif):
                e["reference"]["motif"] = motif
                self.assertEqual(
                    component(self.g["candidates"][0], self.g)["status"],
                    "CONTRADICTION",
                )
                self.assertIsNone(solve([self.g], 15000)["groups"][0]["selected_id"])

    def test_conflicts_and_candidate_failures_never_get_exception(self):
        for change in (
            "failed",
            "missing",
            "uncertain",
            "graphic",
            "plain_reference",
            "construction",
            "fit",
            "critical",
            "unknown_fit",
            "must_match",
        ):
            with self.subTest(change=change):
                g = copy.deepcopy(self.g)
                p = g["candidates"][0]
                v = p["visual"]["c"]
                e = v["precision"]
                if change == "failed":
                    v["status"] = "insufficient_visibility"
                if change == "missing":
                    p.pop("visual")
                if change == "uncertain":
                    v["status"] = "uncertain"
                    e["candidate"]["unknown_attributes"] = ["fit"]
                if change == "graphic":
                    e["candidate"]["graphics"] = "text"
                    v["surface"]["candidate"] = "text"
                if change == "plain_reference":
                    e["reference"]["graphics"] = "none_visible"
                    v["surface"]["reference"] = "plain_visible"
                if change == "construction":
                    e["reference"]["construction"] = "collared_button_front"
                if change == "fit":
                    e["candidate"]["fit"] = "extreme_baggy"
                    v["axes"]["silhouette_fit"] = "different"
                if change == "critical":
                    e["differences"][0]["severity"] = "critical"
                if change == "unknown_fit":
                    e["differences"][0]["attribute"] = "fit"
                if change == "must_match":
                    g["must_match"] = ["color"]
                    g["attributes"]["color"] = "off-white"
                self.assertNotEqual(component(p, g)["status"], "MATCH")
                self.assertIsNone(solve([g], 15000)["groups"][0]["selected_id"])
