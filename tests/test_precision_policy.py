from support import test_environment

test_environment()
import copy
import unittest
from unittest.mock import patch, AsyncMock
from test_costume_search import group, product, saved
from test_visual_fidelity import observed
from test_plain_fidelity import case
from src.precision import component, contract, whole_gate, selected_assessments
from src.basket import solve
from src.main import Create
from src.looks import present_look


def evidence(g, p=None, **changes):
    p = p or g["candidates"][0]
    observed(
        g,
        p,
        "close",
        surface=dict(
            reference="plain_visible",
            candidate="plain_visible",
            relation="compatible",
            neckline="similar",
            sleeves="unknown",
            silhouette="similar",
            visibility="visible_region_only",
        ),
    )
    details = dict(
        garment_type=g["category"],
        visibility="adequate",
        color="black",
        construction="other",
        silhouette="matching visible component silhouette",
        graphics="none_visible",
        fit="regular",
        watch_shape="rectangular" if g["category"] == "watch" else "unknown",
        belt_style="ordinary" if g["category"] == "belt" else "unknown",
    )
    e = dict(
        status="MATCH",
        same_visible_region=True,
        reference=details,
        candidate=copy.deepcopy(details),
        checked_attributes=[
            "construction",
            "silhouette",
            "color",
            "graphics",
            "hardware",
            "watch_shape",
            "fit",
            "belt_style",
        ],
        differences=[],
        unknowns=[],
    )
    for k, v in changes.items():
        if k in ["reference", "candidate"]:
            e[k].update(v)
        else:
            e[k] = v
    p["visual"][g["id"]]["precision"] = e
    p["visual"][g["id"]]["provenance"] = "actual_image_region_comparison"
    return g


def full_review(ids, **changes):
    return dict(
        status="MATCH",
        checked_component_ids=ids,
        issues=[],
        missing_reference_components=[],
        layer_relations=["outer jacket remains separate from inner shirt"],
        style_interpretation="tentative smart-casual",
        **changes,
    )


class ContradictionGate(unittest.TestCase):
    def test_three_regression_families_have_critical_veto(self):
        cases = [
            (
                "shirt",
                dict(construction="collared_button_front"),
                dict(construction="crew_neck_tee"),
            ),
            ("pants", dict(fit="regular"), dict(fit="extreme_baggy")),
            ("belt", dict(belt_style="ordinary"), dict(belt_style="tactical")),
            ("watch", dict(watch_shape="rectangular"), dict(watch_shape="round")),
            ("bag", dict(graphics="none_visible"), dict(graphics="graphic")),
        ]
        for category, ref, candidate in cases:
            with self.subTest(category=category):
                g = evidence(
                    group(
                        "c",
                        category,
                        [product("bad", category, 500)],
                        crop=[0.0, 0.0, 1.0, 1.0],
                    ),
                    reference=ref,
                    candidate=candidate,
                )
                self.assertEqual(
                    component(g["candidates"][0], g)["status"], "CONTRADICTION"
                )
                r = solve([g], 15000, precision_policy="enforce")
                self.assertFalse(r["feasible"])
                self.assertIsNone(r["groups"][0]["selected_id"])

    def test_unknown_visibility_never_invents_hidden_absence(self):
        g = evidence(
            group("c", "bag", [product("p", "bag", 500)]),
            reference=dict(visibility="insufficient", graphics="unknown"),
            candidate=dict(graphics="text"),
            status="UNKNOWN",
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_hidden_critical_claim_cannot_hard_reject(self):
        g = evidence(
            group("c", "bag", [product("p", "bag", 500)]),
            reference=dict(visibility="insufficient"),
            status="UNKNOWN",
            differences=[
                dict(
                    attribute="hidden_text",
                    severity="critical",
                    reference_observation="not visible",
                    candidate_observation="logo",
                )
            ],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_invalid_missing_wrong_variant_or_download_failure_cannot_pass(self):
        g = evidence(group("c", "watch", [product("p", "watch", 500)]))
        for mutation in ["missing", "malformed", "variant", "image", "version"]:
            x = copy.deepcopy(g)
            p = x["candidates"][0]
            v = p["visual"]["c"]
            if mutation == "missing":
                v.pop("precision")
            if mutation == "malformed":
                v["precision"]["status"] = "99%"
            if mutation == "variant":
                p["variant_id"] = "different"
            if mutation == "image":
                p["image_url"] = "https://example.com/new.jpg"
            if mutation == "version":
                v["version"] = "old"
            self.assertEqual(component(p, x)["status"], "UNKNOWN")

    def test_only_color_checks_are_not_enough(self):
        g = evidence(
            group("c", "watch", [product("p", "watch", 500)]),
            checked_attributes=["color"],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_explicit_message_matching_is_viewpoint_neutral(self):
        g = evidence(
            case(reference="text", candidate="text"),
            reference=dict(graphics="text"),
            candidate=dict(graphics="text"),
        )
        g["candidates"][0]["visual"]["inner"]["surface"].update(
            reference="text", candidate="text"
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "MATCH")
        self.assertTrue(solve([g], 2000, precision_policy="enforce")["feasible"])

    def test_minor_difference_can_be_retained_without_false_identity(self):
        g = evidence(
            group("c", "pants", [product("p", "pants", 500)]),
            differences=[
                dict(
                    attribute="wash",
                    severity="minor",
                    reference_observation="slightly faded",
                    candidate_observation="less faded",
                )
            ],
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "MATCH")
        self.assertEqual(len(component(g["candidates"][0], g)["minor_differences"]), 1)


class WholeOutfit(unittest.TestCase):
    def result(self):
        gs = [
            evidence(group("jacket", "jacket", [product("j", "jacket", 1000)])),
            evidence(group("pants", "pants", [product("p", "pants", 2000)])),
        ]
        return solve(gs, 5000, precision_policy="enforce")

    def test_not_abstain_everything_positive_complete_can_be_accepted(self):
        r = self.result()
        q = contract(r, 5000, review=full_review(["jacket", "pants"]), policy="enforce")
        self.assertTrue(q["whole_outfit"]["recommended"])
        self.assertEqual(q["components"][1]["status"], "MATCH")
        self.assertFalse(q["budget"]["budget_changed"])
        self.assertEqual(q["purchasing"]["status"], "item_subtotal_only")

    def test_whole_review_can_veto_passing_components(self):
        r = self.result()
        review = full_review(["jacket", "pants"])
        review["issues"] = [
            dict(
                component_ids=["jacket", "pants"],
                severity="critical",
                detail="Combined exaggerated proportions conflict with reference",
            )
        ]
        q = contract(r, 5000, review=review, policy="enforce")
        self.assertEqual(q["whole_outfit"]["status"], "CONTRADICTION")
        self.assertFalse(q["whole_outfit"]["recommended"])

    def test_missing_scope_unknown_inventory_and_no_model_review_abstain(self):
        r = self.result()
        for review in [
            None,
            full_review(["jacket"]),
            dict(
                full_review(["jacket", "pants"]),
                missing_reference_components=["collared shirt"],
            ),
        ]:
            self.assertFalse(
                contract(r, 5000, review=review, policy="enforce")["whole_outfit"][
                    "recommended"
                ]
            )

    def test_shadow_and_off_never_promote_an_unverified_recreation(self):
        r = self.result()
        for mode in ["shadow", "off"]:
            q = contract(r, 5000, review=full_review(["jacket", "pants"]), policy=mode)
            self.assertFalse(q["whole_outfit"]["recommended"])
            self.assertEqual(q["policy_mode"], mode)

    def test_modes_are_explicit_blazer_does_not_forbid_jeans(self):
        base = dict(
            image_url="https://example.com/reference.jpg",
            budget="50",
            request_key="precision-mode-test",
        )
        self.assertEqual(
            Create(**base, occasion="Formal").matching_mode, "RECREATE_REFERENCE"
        )
        self.assertEqual(
            Create(**base, matching_mode="ADAPT_TO_OCCASION").matching_mode,
            "ADAPT_TO_OCCASION",
        )
        r = self.result()
        self.assertEqual(r["groups"][1]["category"], "pants")
        self.assertTrue(r["feasible"])


class ArithmeticAndPresentation(unittest.TestCase):
    def test_affordable_better_beats_bad_and_tight_budget_abstains(self):
        g = group(
            "pants",
            "pants",
            [product("bad", "pants", 500), product("good", "pants", 1200)],
        )
        evidence(
            g,
            g["candidates"][0],
            reference=dict(fit="fitted"),
            candidate=dict(fit="extreme_baggy"),
        )
        evidence(g, g["candidates"][1])
        self.assertEqual(
            solve([g], 1500, precision_policy="enforce")["groups"][0]["selected_id"],
            "good",
        )
        r = solve([g], 700, precision_policy="enforce")
        self.assertFalse(r["feasible"])
        self.assertNotEqual(r["groups"][0]["selected_id"], "bad")

    def test_owned_locked_quantity_arithmetic_is_preserved(self):
        g = evidence(
            group(
                "watch",
                "watch",
                [product("w", "watch", 1501)],
                quantity=2,
                owned=True,
                locked=True,
            )
        )
        r = solve([g], 1, precision_policy="enforce")
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 0)
        self.assertTrue(r["groups"][0]["locked"])
        self.assertEqual(r["groups"][0]["quantity"], 2)

    def test_read_time_abstention_does_not_mutate_saved_choices(self):
        g = group("watch", "watch", [product("w", "watch", 1501)])
        data = saved([g])
        before = copy.deepcopy(data)
        with patch("src.config.QUALITY_POLICY", "enforce"):
            r = present_look(data)
        self.assertEqual(data, before)
        self.assertFalse(r["precision_quality"]["whole_outfit"]["recommended"])
        self.assertFalse(r["feasible"])
        self.assertIsNone(r["groups"][0]["selected_id"])

    def test_partial_result_retains_accepted_components_and_unresolved_slot(self):
        good = evidence(group("pants", "pants", [product("p", "pants", 1201)]))
        bad = group("watch", "watch", [product("w", "watch", 300)])
        r = solve([good, bad], 15000, precision_policy="enforce")
        self.assertEqual(r["total_cents"], 1201)
        self.assertEqual(r["groups"][0]["selected_id"], "p")
        self.assertIsNone(r["groups"][1]["selected_id"])
        q = contract(r, 15000, policy="enforce")
        self.assertEqual(q["accepted_component_ids"], ["pants"])
        self.assertEqual(q["abstained_component_ids"], ["watch"])


class ListingScope(unittest.TestCase):
    def test_blazer_photo_inner_shirt_is_not_a_shirt_purchase(self):
        from src.eligibility import assess

        g = group(
            "shirt",
            "shirt",
            [
                product(
                    "outer",
                    "shirt",
                    3000,
                    name="Men's Formal Lapel Long Sleeve Single-Breasted Blazer",
                )
            ],
        )
        evidence(g)
        self.assertIn("wrong_component_type", assess(g["candidates"][0], g)["reasons"])
        self.assertFalse(solve([g], 5000, precision_policy="enforce")["feasible"])

    def test_incomplete_title_is_not_eliminated_by_itself(self):
        from src.eligibility import title_conflicts_with_type

        self.assertFalse(title_conflicts_with_type({"name": "Style 42"}, "shirt"))

    def test_unknown_structural_attributes_do_not_count_as_checked(self):
        g = evidence(
            group("c", "watch", [product("p", "watch", 500)]),
            reference=dict(watch_shape="unknown", hardware=None),
            candidate=dict(watch_shape="unknown", hardware=None),
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")


class ReviewCacheScope(unittest.TestCase):
    def test_saved_review_survives_presentation_only_changes_but_not_user_context_change(
        self,
    ):
        from src.precision import review_scope

        gs = [evidence(group("pants", "pants", [product("p", "pants", 2000)]))]
        data = saved(gs)
        data["precision_quality"] = contract(
            data, data["budget_cents"], review=full_review(["pants"]), policy="enforce"
        )
        data["precision_review_scope"] = review_scope(data["groups"])
        with patch("src.config.QUALITY_POLICY", "enforce"):
            current = present_look(data)
            self.assertTrue(current["precision_quality"]["whole_outfit"]["recommended"])
            data["occasion"] = "Different user-confirmed context"
            changed = present_look(data)
        self.assertFalse(changed["precision_quality"]["whole_outfit"]["recommended"])
        self.assertEqual(changed["groups"][0]["selected_id"], "p")


class ModeOrchestration(unittest.IsolatedAsyncioTestCase):
    async def test_occasion_only_changes_query_context_after_explicit_adapt_choice(
        self,
    ):
        from src.controller import run
        from test_quality_controller import Session, job

        seen = []

        async def unavailable(groups, budget, occasion, **kwargs):
            seen.append(occasion)
            return groups, [
                dict(component_id="bag", query="bag", status="search_failed")
            ]

        for mode in ["RECREATE_REFERENCE", "ADAPT_TO_OCCASION"]:
            j = job([group("bag", "bag", [])])
            j["request"].update(matching_mode=mode, occasion="wedding")
            with patch("src.search.refine", side_effect=unavailable):
                _, r, _, _ = await run(j, session_factory=Session)
            self.assertEqual(r["precision_quality"]["matching_mode"], mode)
        self.assertEqual(seen, ["", "wedding"])


class ReferenceRegionRecovery(unittest.TestCase):
    def insufficient(self):
        g = evidence(
            group(
                "watch",
                "watch",
                [product("w", "watch", 500)],
                crop=[0.74, 0.73, 0.81, 0.8],
            )
        )
        v = g["candidates"][0]["visual"]["watch"]
        v["status"] = "insufficient_visibility"
        v["grade"] = "unassessed"
        ref = v["precision"]["reference"]
        ref.update(
            visibility="insufficient",
            silhouette=None,
            color=None,
            hardware=None,
            neckline=None,
            pattern=None,
        )
        return g

    def test_small_missing_target_region_gets_one_bounded_recheck(self):
        from src.precision import region_recheck

        g = self.insufficient()
        r = region_recheck(g)
        self.assertIsNotNone(r)
        self.assertLess(r["expanded_crop"][0], g["crop"][0])
        self.assertGreater(r["expanded_crop"][3], g["crop"][3])
        g["crop_recovery"] = r
        self.assertIsNone(region_recheck(g))

    def test_user_corrected_and_stale_regions_not_automatically_changed(self):
        from src.precision import region_recheck

        g = self.insufficient()
        g["reference_provenance"] = "user_corrected_region"
        self.assertIsNone(region_recheck(g))
        g = self.insufficient()
        g["visual_reference_key"] = "different-reference"
        self.assertIsNone(region_recheck(g))

    def test_region_correction_is_validated_and_does_not_change_budget(self):
        from src.main import Edit
        from src.looks import apply_patch
        from pydantic import ValidationError

        for box in [[0.7, 0.7, 0.6, 0.9], [-0.1, 0.0, 0.4, 0.4], [0.0, 0.0, 2.0, 1.0]]:
            with self.assertRaises(ValidationError):
                Edit(revision=1, groups=[dict(id="watch", crop=box)])
        data = saved([self.insufficient()])
        budget = data["budget_cents"]
        result = apply_patch(
            data,
            Edit(revision=1, groups=[dict(id="watch", crop=[0.67, 0.66, 0.88, 0.87])]),
            "alice",
        )
        self.assertEqual(result["budget_cents"], budget)
        self.assertEqual(
            result["groups"][0]["reference_provenance"], "user_corrected_region"
        )
        self.assertNotIn("visual_reference_key", result["groups"][0])


class FixedChoicePrecision(unittest.TestCase):
    def test_unverified_fixed_choice_is_retained_as_unresolved_not_replaced(self):
        g = group(
            "watch",
            "watch",
            [product("chosen", "watch", 1000), product("other", "watch", 500)],
            locked=True,
        )
        result = solve([g], 2000, precision_policy="enforce")
        self.assertFalse(result["feasible"])
        self.assertIsNone(result["groups"][0]["selected_id"])
        self.assertEqual(
            result["groups"][0]["unresolved_user_selection"]["selected_id"], "chosen"
        )
        evidence(result["groups"][0], result["groups"][0]["candidates"][0])
        resolved = solve(result["groups"], 2000, precision_policy="enforce")
        self.assertEqual(resolved["groups"][0]["selected_id"], "chosen")
        self.assertTrue(resolved["groups"][0]["locked"])


class SparseTitleImages(unittest.TestCase):
    def test_actual_image_type_can_resolve_an_incomplete_title(self):
        from src.eligibility import type_matches

        g = evidence(
            group(
                "watch",
                "watch",
                [product("p", "watch", 500, name="Style 42", evidence={})],
            )
        )
        self.assertTrue(type_matches(g["candidates"][0], "watch"))
        self.assertTrue(solve([g], 1000, precision_policy="enforce")["feasible"])

    def test_query_type_hint_alone_never_becomes_a_verified_type(self):
        from src.providers import attach_coverage
        from src.eligibility import type_matches

        g = group("watch", "watch", [])
        p = attach_coverage(
            [product("p", "watch", 500, name="Style 42", evidence={})], [g], "watch"
        )[0]
        self.assertEqual(p["query_type_unconfirmed"], "watch")
        self.assertFalse(type_matches(p, "watch"))

    def test_wrong_affirmative_listing_still_rejected_despite_background_image(self):
        from src.eligibility import type_matches

        g = evidence(
            group(
                "shirt",
                "shirt",
                [product("p", "shirt", 500, name="Formal Blazer Jacket")],
            )
        )
        self.assertFalse(type_matches(g["candidates"][0], "shirt"))


class TextOnlyCompatibility(unittest.TestCase):
    def test_chosen_pieces_without_photo_are_shopping_choices_not_verified_recreation(
        self,
    ):
        g = group(
            "watch",
            "watch",
            [product("w", "watch", 500)],
            reference_detected=False,
            reference_provenance="user_requested_component",
        )
        r = solve([g], 1000, precision_policy="enforce")
        self.assertTrue(r["feasible"])
        self.assertEqual(r["groups"][0]["selected_id"], "w")
        self.assertFalse(
            contract(r, 1000, policy="enforce")["whole_outfit"]["recommended"]
        )
        self.assertEqual(
            contract(r, 1000, policy="enforce")["components"][0]["status"], "UNKNOWN"
        )


class SharedVisibleRegion(unittest.TestCase):
    def test_hidden_back_graphic_cannot_be_contradiction_against_visible_front(self):
        g = evidence(
            group("c", "bag", [product("p", "bag", 500)]),
            reference=dict(graphics="none_visible"),
            candidate=dict(graphics="graphic"),
            same_visible_region=False,
            status="UNKNOWN",
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_unconfirmed_same_region_is_never_match(self):
        g = evidence(
            group("c", "pants", [product("p", "pants", 500)]), same_visible_region=None
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")

    def test_unknown_surface_relation_abstains_instead_of_inventing_absence(self):
        from src.fidelity import check

        g = case(reference="plain_visible", candidate="graphic", relation="unknown")
        self.assertEqual(check(g["candidates"][0], g)["status"], "unassessed")


class BundleEvidence(unittest.TestCase):
    def test_same_bundle_uses_each_scoped_part_judgment_and_is_purchased_once(self):
        bundle = product(
            "bundle",
            "costume bundle",
            1001,
            bundle=True,
            coverage={"wig": 1, "prop": 2},
            coverage_evidence={"wig": "includes wig", "prop": "includes two props"},
        )
        wig = evidence(group("wig", "wig", [bundle]))
        prop = evidence(group("prop", "prop", [bundle], quantity=2))
        r = solve([wig, prop], 1001, precision_policy="enforce")
        self.assertTrue(r["feasible"])
        self.assertEqual(r["total_cents"], 1001)
        self.assertEqual(len(r["purchases"]), 1)
        prop["candidates"][0]["visual"].clear()
        self.assertFalse(
            solve([wig, prop], 1001, precision_policy="enforce")["feasible"]
        )

    def test_variant_collision_is_not_merged_into_one_bundle_purchase(self):
        a = product(
            "bundle",
            "costume bundle",
            1001,
            bundle=True,
            coverage={"wig": 1, "prop": 1},
            coverage_evidence={"wig": "includes wig", "prop": "includes prop"},
            variant_id="A",
        )
        b = copy.deepcopy(a)
        b["variant_id"] = "B"
        r = solve(
            [evidence(group("wig", "wig", [a])), evidence(group("prop", "prop", [b]))],
            2002,
            precision_policy="enforce",
        )
        self.assertFalse(r["feasible"])


class ShadowWouldRecommend(unittest.TestCase):
    def test_shadow_can_report_counterfactual_pass_without_promoting_result(self):
        g = evidence(group("pants", "pants", [product("p", "pants", 500)]))
        r = solve([g], 1000, precision_policy="enforce")
        q = contract(r, 1000, review=full_review(["pants"]), policy="shadow")
        self.assertTrue(q["would_recommend"])
        self.assertFalse(q["whole_outfit"]["recommended"])


class NativeReferenceRegion(unittest.IsolatedAsyncioTestCase):
    async def test_reference_keeps_native_pixels_and_reuses_candidate_download(self):
        import io, httpx
        from PIL import Image
        from src.visual import VisualSession, packed

        raw = io.BytesIO()
        Image.new("RGB", (1600, 1200), "black").save(raw, format="JPEG")
        calls = []

        async def response(request):
            calls.append(str(request.url))
            return httpx.Response(200, content=raw.getvalue())

        with patch("src.visual.public_url", new=AsyncMock()):
            async with VisualSession(None) as session:
                await session.client.aclose()
                session.client = httpx.AsyncClient(
                    transport=httpx.MockTransport(response)
                )
                native = await session.fetch_reference("https://example.com/image.jpg")
                preview = await session.fetch("https://example.com/image.jpg")
                with Image.open(io.BytesIO(native)) as im:
                    self.assertEqual(im.size, (1600, 1200))
                with Image.open(io.BytesIO(preview)) as im:
                    self.assertEqual(im.size, (640, 480))
                with Image.open(io.BytesIO(packed(native, [0.4, 0.4, 0.5, 0.5]))) as im:
                    self.assertEqual(im.size, (160, 120))
                self.assertEqual(len(calls), 1)


class ImageBackedGenericTop(unittest.TestCase):
    def test_generic_top_can_use_image_confirmed_inner_shirt_but_not_outerwear(self):
        from src.eligibility import type_matches

        g = evidence(
            group(
                "top", "top", [product("p", "top", 500, name="Style 42", evidence={})]
            ),
            candidate=dict(garment_type="T-shirt"),
        )
        self.assertTrue(type_matches(g["candidates"][0], "top"))
        g["candidates"][0]["name"] = "Blazer Jacket"
        self.assertFalse(type_matches(g["candidates"][0], "top"))
