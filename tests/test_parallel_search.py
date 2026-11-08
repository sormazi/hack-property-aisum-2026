"""Backend scheduling and conservative prefilter regressions; no claimed vision results."""

import asyncio
import unittest
from unittest.mock import patch, AsyncMock
from test_costume_search import group, product
from test_visual_fidelity import png, observed
from src.eligibility import assess, reference_title_support
from src.visual import VisualSession


def reference(**changes):
    g = group(
        "s",
        "sweater",
        [],
        crop=[0.3, 0.25, 0.7, 0.53],
        reference_match_required=True,
        reference_provenance="image_model_observation",
        reference_features={
            "shape": "cropped fitted high-neck long-sleeve sweater with front zipper",
            "pattern": "vertical ribbing",
        },
        reference_uncertainties=[],
    )
    g.update(changes)
    return g


class ConstructionPrefilter(unittest.TestCase):
    def test_explicit_conflicting_neckline_and_fastening_are_rejected(self):
        g = reference()
        for title, reason in [
            ("Blue off-shoulder cropped sweater", "reference_neckline_conflict"),
            ("Blue crewneck ribbed sweater", "reference_neckline_conflict"),
            ("Blue button front cardigan", "reference_front_closure_conflict"),
        ]:
            p = product("p", "sweater", 1000, name=title)
            self.assertIn(reason, assess(p, g)["reasons"])

    def test_unknown_and_occluded_construction_is_not_invented(self):
        p = product("p", "sweater", 1000, name="Blue crewneck button front sweater")
        for g in [
            reference(reference_features={}),
            reference(reference_uncertainties=["Neckline and closure are occluded"]),
            reference(reference_provenance="provider_reference_description"),
            reference(reference_match_required=False),
        ]:
            self.assertFalse(
                any(
                    r.startswith("reference_") and r.endswith("_conflict")
                    for r in assess(p, g)["reasons"]
                )
            )
        g = reference(reference_features={"shape": "cropped zip/placket sweater"})
        self.assertNotIn("reference_front_closure_conflict", assess(p, g)["reasons"])

    def test_positive_words_only_order_shortlist_never_verify_product(self):
        from src.basket import solve

        g = reference()
        good = product(
            "support", "sweater", 2600, name="Blue high neck cropped ribbed zip sweater"
        )
        generic = product("generic", "sweater", 900, name="Blue sweater")
        self.assertGreater(
            reference_title_support(good, g), reference_title_support(generic, g)
        )
        g["candidates"] = [good, generic]
        self.assertTrue(assess(good, g)["eligible"])
        r = solve([g], 15000)
        self.assertFalse(r["feasible"])
        self.assertIsNone(r["groups"][0]["selected_id"])


class BoundedModelConcurrency(unittest.IsolatedAsyncioTestCase):
    async def test_three_component_calls_overlap_but_model_limit_stays_three(self):
        from src.visual import AXES

        groups = [
            group(
                str(i), "bag", [product(str(i), "bag", 1000)], crop=[0.1, 0.1, 0.5, 0.5]
            )
            for i in range(4)
        ]
        for i, g in enumerate(groups):
            g["candidates"][0]["image_url"] = f"https://example.com/{i}.png"
        images = {
            f"https://example.com/{i}.png": png(color)
            for i, color in enumerate(["red", "green", "blue", "yellow"])
        }
        active = 0
        peak = 0
        started = asyncio.Event()
        release = asyncio.Event()

        async def chat(messages, **kwargs):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            if active == 3:
                started.set()
            await release.wait()
            active -= 1
            # A malformed model response is deliberately NOT converted to a pass.
            return {"finish_reason": "stop", "message": {"content": '{"judgments":[]}'}}

        with (
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", new=chat),
        ):
            async with VisualSession(
                png(), max_components=4, max_candidates=1, batch_size=1, concurrency=3
            ) as session:
                session.fetch = AsyncMock(side_effect=lambda url: images[url])
                task = asyncio.create_task(session.rank(groups))
                await asyncio.wait_for(started.wait(), 1)
                self.assertEqual(peak, 3)
                release.set()
                result, record = await task
        self.assertEqual(peak, 3)
        self.assertEqual(record["model_calls"], 8)
        self.assertEqual(record["repair_attempts"], 4)
        self.assertEqual(record["validation_failures"], 8)
        # Each malformed answer is re-asked once, then stays unverified.
        self.assertTrue(
            all(
                r["status"] == "returned" and r["validation_status"] == "invalid"
                for r in record["comparison_requests"]
            )
        )
        self.assertEqual(
            sorted(r["kind"] for r in record["comparison_requests"]),
            ["comparison"] * 4 + ["schema_repair"] * 4,
        )
        self.assertTrue(
            all(not p.get("visual") for g in result for p in g["candidates"])
        )


class FootwearEvidence(unittest.TestCase):
    def shoe(self, **changes):
        from test_precision_policy import evidence

        g = group(
            "boot",
            "shoe",
            [product("boot", "shoe", 3000)],
            crop=[0.3, 0.7, 0.5, 1],
            reference_match_required=True,
        )
        evidence(
            g,
            reference={
                "length": "knee high",
                "hardware": "silver lace eyelets",
                "visibility": "partial",
            },
            candidate={"length": "knee high", "hardware": "silver lace eyelets"},
            checked_attributes=["shaft length", "hardware"],
            **changes,
        )
        return g

    def test_footwear_specific_observations_do_not_require_neckline_evidence(self):
        from src.precision import component

        g = self.shoe()
        self.assertEqual(component(g["candidates"][0], g)["status"], "MATCH")

    def test_critical_difference_unknown_or_missing_image_observation_still_vetoes(
        self,
    ):
        from src.precision import component

        g = self.shoe(
            differences=[
                dict(
                    attribute="shaft height",
                    severity="critical",
                    reference_observation="knee-high shaft",
                    candidate_observation="ankle-high shaft",
                    visibility_basis="observed_same_region",
                )
            ]
        )
        self.assertEqual(component(g["candidates"][0], g)["status"], "CONTRADICTION")
        for mutation in ["missing", "unknown", "insufficient"]:
            g = self.shoe()
            e = g["candidates"][0]["visual"]["boot"]["precision"]
            if mutation == "missing":
                e["candidate"]["length"] = None
                e["candidate"]["hardware"] = None
            elif mutation == "unknown":
                e["status"] = "UNKNOWN"
            else:
                e["candidate"]["visibility"] = "insufficient"
            self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")


class ConciseEvidenceSchema(unittest.TestCase):
    def test_compact_wire_keeps_required_checks_and_unknowns(self):
        from src.visual import comparison_schema
        from src.precision import component

        schema = comparison_schema("shoe")
        required = schema["$defs"]["Judgment"]["required"]
        self.assertIn("axes", required)
        self.assertIn("foreground_isolated", required)
        self.assertIn("precision", schema["$defs"]["Judgment"]["properties"])
        self.assertIn("unknowns", schema["$defs"]["PrecisionEvidence"]["properties"])
        self.assertIn(
            "surface", comparison_schema("sweater")["$defs"]["Judgment"]["properties"]
        )
        self.assertNotIn("neckline", schema["$defs"]["ItemEvidence"]["properties"])
        g = FootwearEvidence().shoe()
        g["candidates"][0]["visual"]["boot"]["status"] = "uncertain"
        self.assertEqual(component(g["candidates"][0], g)["status"], "UNKNOWN")


class RecoveryPlateau(unittest.IsolatedAsyncioTestCase):
    async def execute(self, second_matches):
        from src.controller import run
        from test_precision_policy import evidence

        g = reference()
        g["candidates"] = [product("old", "sweater", 1000)]
        queries = []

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

            async def rank(
                self, groups, *args, target_ids=None, candidate_ids=None, **kwargs
            ):
                for row in groups:
                    if row["id"] in target_ids:
                        for p in row["candidates"]:
                            if second_matches and p["id"] == "new2":
                                evidence(row, p)
                            else:
                                evidence(
                                    row,
                                    p,
                                    status="CONTRADICTION",
                                    differences=[
                                        dict(
                                            attribute="neckline",
                                            severity="critical",
                                            reference_observation="high neck",
                                            candidate_observation="crew neck",
                                            visibility_basis="observed_same_region",
                                        )
                                    ],
                                )
                return groups, dict(stage="visual_comparison")

        async def retrieve(groups, *args, **kwargs):
            self.assertTrue(groups[0]["visual_recovery_needed"])
            queries.append("distinct query " + str(len(queries) + 1))
            groups[0]["candidates"].append(
                product("new" + str(len(queries)), "sweater", 1100)
            )
            return groups, [
                dict(component_id="s", query=queries[-1], status="searched")
            ]

        with patch("src.search.refine", new=retrieve):
            _, result, logs, _ = await run(
                dict(groups=[g], request=dict(budget_cents=15000, image_url=None)),
                session_factory=Session,
            )
        return queries, result, logs

    async def test_new_raw_ids_do_not_count_as_verified_improvement(self):
        queries, result, logs = await self.execute(False)
        self.assertEqual(len(queries), 2)
        self.assertFalse(result["feasible"])
        self.assertIsNone(result["groups"][0]["selected_id"])
        self.assertTrue(result["groups"][0]["included"])
        self.assertEqual(
            result["quality_assessments"][0]["reason"],
            "no_verified_improvement_after_two_searches",
        )

    async def test_useful_second_query_is_assessed_before_stopping(self):
        queries, result, _ = await self.execute(True)
        self.assertEqual(len(queries), 2)
        self.assertEqual(result["groups"][0]["selected_id"], "new2")
        self.assertEqual(result["total_cents"], 1100)