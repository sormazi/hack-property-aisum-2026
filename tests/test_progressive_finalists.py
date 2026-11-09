from support import test_environment

test_environment()
import copy, json, unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from test_costume_search import group, product
from test_visual_fidelity import png
from src.search_v2.finalists import FinalistQueue
from src.search_v2.session import NeuralSession
from src.search_v2.policy import decision
from src.quality import evaluate
from src.selection import select


class QueueTests(unittest.TestCase):
    def test_second_retained_then_new_cohort_and_no_repeat(self):
        q = FinalistQueue()
        items = [
            {"id": str(i), "image_url": f"https://example.com/{i}.jpg"}
            for i in range(3)
        ]
        chosen, pending = q.take("crop1", items[:2], items)
        self.assertEqual(chosen, [items[0]])
        self.assertTrue(pending)
        # New ordering may favor 3, but the original second is examined first.
        chosen, pending = q.take("crop1", [items[2], items[1]], items)
        self.assertEqual(chosen, [items[1]])
        self.assertFalse(pending)
        chosen, _ = q.take("crop1", items, items)
        self.assertEqual(chosen, [items[2]])
        chosen, _ = q.take("crop1", items, items)
        self.assertFalse(chosen)
        chosen, _ = q.take("crop2", items, items)
        self.assertEqual(chosen, [items[0]])
        q.clear()
        self.assertFalse(q.queues or q.attempted)


class ProgressiveExecution(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, first_status):
        fixture = json.loads(
            (
                Path(__file__).parent
                / "fixtures/actual-sweatshirt-supported-evidence.json"
            ).read_text()
        )
        g = group(
            "c",
            "sweatshirt",
            [
                product(x, "sweatshirt", 400, image_url=f"https://example.com/{x}.png")
                for x in ["a", "b"]
            ],
            crop=fixture["crop"],
            reference_match_required=True,
        )
        g["_search_v2"] = True

        class Encoder:
            version = "test-encoder"

            def encode(self, images):
                return [
                    [1.0, 0.0] if im.getpixel((0, 0))[2] == 0 else [0.9, 0.1]
                    for im in images
                ]

        requests = []

        async def model(messages, **kwargs):
            ids = [
                x["text"][14:]
                for x in messages[1]["content"]
                if x.get("type") == "text" and x["text"].startswith("candidate_id: ")
            ]
            requests.append(ids)
            if ids == ["a"] and first_status == "timeout":
                raise TimeoutError()
            rows = []
            for pid in ids:
                row = copy.deepcopy(fixture["row"])
                row["candidate_id"] = pid
                if pid == "a" and first_status == "conflict":
                    row["precision"]["status"] = "CONTRADICTION"
                    row["grade"] = "poor"
                    row["axes"]["type_structure"] = "different"
                    row["precision"]["differences"] = [
                        dict(
                            attribute="construction",
                            severity="critical",
                            visibility_basis="observed_same_region",
                            reference_observation="crewneck",
                            candidate_observation="hoodie",
                        )
                    ]
                rows.append(row)
            return dict(
                message=dict(content=json.dumps(dict(judgments=rows))),
                finish_reason="stop",
            )

        with (
            patch("src.search_v2.session.encoder", AsyncMock(return_value=Encoder())),
            patch("src.visual.image_supported", return_value=True),
            patch("src.visual.chat", side_effect=model),
        ):
            async with NeuralSession(
                png("red"), mode="on", first_pass_finalists=1, max_candidates=2
            ) as s:
                s.fetch = AsyncMock(
                    side_effect=lambda u: png("red" if "/a." in u else "blue")
                )
                gs, _ = await s.rank([g])
                basket = select(gs, 15000)
                actions = evaluate(gs, basket, attempted=["c"])
                if first_status != "supported":
                    self.assertEqual(actions[0]["action"], "RERANK")
                    self.assertEqual(
                        actions[0]["reason"],
                        "compare_next_retained_finalist_before_retrieval",
                    )
                    self.assertFalse(
                        decision(gs[0]["candidates"][0], gs[0])["eligible"]
                    )
                    gs, diag = await s.rank(gs)
                    self.assertEqual(select(gs, 15000)["groups"][0]["selected_id"], "b")
                    self.assertEqual(diag["candidate_assessments"], 2)
                    self.assertEqual(requests, [["a"], ["b"]])
                else:
                    self.assertNotEqual(actions[0]["action"], "RERANK")
                    self.assertEqual(s.telemetry["model_calls"], 1)
                    self.assertEqual(s.telemetry["candidate_assessments"], 1)
                    self.assertFalse(gs[0]["candidates"][1].get("visual"))
            self.assertFalse(s.finalist_queue.queues or s.finalist_queue.attempted)

    async def test_conflicting_first_checks_second_without_new_retrieval(self):
        await self.exercise("conflict")

    async def test_timeout_remains_unverified_and_checks_second(self):
        await self.exercise("timeout")

    async def test_supported_first_does_not_verify_unneeded_second(self):
        await self.exercise("supported")


class PendingTypeEvidence(unittest.TestCase):
    def test_unconfirmed_title_checks_retained_candidate_before_query(self):
        p = product(
            "x",
            "bag",
            400,
            name="Sparse catalog listing",
            evidence={"component_type": None},
        )
        p["query_type_unconfirmed"] = "bag"
        g = group("c", "bag", [p], crop=[0, 0, 1, 1])
        g.update(_search_v2=True, _v2_pending_finalists=True)
        a = evaluate([g], select([g], 15000), attempted=["c"])[0]
        self.assertEqual(a["action"], "RERANK")
        self.assertEqual(a["reason"], "compare_next_retained_finalist_before_retrieval")
