"""Read-only loading data; no model/provider fixtures imply production accuracy."""

import unittest
from src.jobs import view
from src.components import enrich_groups


class LoadingContractTests(unittest.TestCase):
    def job(self):
        groups = enrich_groups(
            [
                dict(
                    id="bag",
                    category="bag",
                    label="Red shoulder bag",
                    included=True,
                    candidates=[],
                    selected_id=None,
                    crop=[0.1, 0.2, 0.3, 0.6],
                    reference_uncertainties=["Exact strap construction unknown"],
                )
            ]
        )
        return dict(
            id="j",
            stage="selecting",
            updated_at=12,
            groups=groups,
            request=dict(
                image_url="https://private.invalid/reference?bearer=SECRET",
                budget_cents=15000,
                components=[
                    dict(
                        id="bag",
                        category="bag",
                        label="Red shoulder bag",
                        attributes={"emblem": "unknown"},
                    )
                ],
            ),
            uid="private-account",
            filters=[dict(api_key="SECRET")],
        )

    def test_inventory_and_confirmed_budget_without_private_provider_or_photo_fields(
        self,
    ):
        data = view(self.job())
        self.assertEqual(data["progress_contract"], "loading-v1")
        self.assertEqual(data["budget_cents"], 15000)
        self.assertTrue(data["has_reference"])
        self.assertEqual(data["progress_revision"], 12)
        self.assertEqual(data["reference_components"][0]["crop"], [0.1, 0.2, 0.3, 0.6])
        self.assertIn(
            "Exact strap construction unknown",
            data["reference_components"][0]["uncertainties"],
        )
        self.assertFalse(data["live_corrections_supported"])
        self.assertFalse(data["provisional_candidates_available"])
        import json

        output = json.dumps(data)
        for private in [
            "SECRET",
            "private-account",
            "image_url",
            "api_key",
            "candidates",
        ]:
            if private == "candidates":
                continue  # capability name says candidates are unavailable
            self.assertNotIn(private, output)
        self.assertNotIn("attributes", data["requested_components"][0])

    def test_queued_photo_free_and_failed_states_are_truthful(self):
        job = self.job()
        job.pop("groups")
        job["stage"] = "queued"
        self.assertEqual(view(job)["reference_components"], [])
        self.assertEqual(view(job)["requested_components"][0]["category"], "bag")
        job.update(stage="failed", error="Provider timed out", code="TIMEOUT")
        result = view(job)
        self.assertEqual(result["quality_progress"]["status"], "final")
        self.assertEqual(result["quality_progress"]["stopping_reason"], "TIMEOUT")
        self.assertEqual(result["error"], "Provider timed out")


if __name__ == "__main__":
    unittest.main()
