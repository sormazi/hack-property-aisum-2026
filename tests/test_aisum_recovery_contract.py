from support import test_environment

test_environment()
import json, unittest
from pathlib import Path
from unittest.mock import AsyncMock
from test_costume_search import group
from src.search_v2.retrieval import recover


class ActualProviderEnvelope(unittest.IsolatedAsyncioTestCase):
    async def test_actual_results_envelope_is_not_discarded(self):
        response = json.loads(
            (
                Path(__file__).parent / "fixtures/actual-aisum-text-envelope.json"
            ).read_text()
        )
        g = group("p", "pants", [], label="blue jeans")
        result, logs = await recover(
            [g], 15000, {}, {}, None, AsyncMock(return_value=response), max_calls=1
        )
        self.assertTrue(result[0]["candidates"])
        self.assertGreater(logs[0]["candidate_count"], 0)
        self.assertEqual(result[0]["candidates"][0]["source"], "text")

    async def test_missing_results_is_error_not_false_empty_success(self):
        _, logs = await recover(
            [group("p", "pants", [])],
            15000,
            {},
            {},
            None,
            AsyncMock(return_value={"products": []}),
            max_calls=1,
        )
        self.assertEqual(logs[0]["status"], "search_failed")
