import unittest
from src.search_v2.paired_trials import (
    trial_order,
    review_metrics,
    snapshot_hash,
    work_summary,
)


class PairedTrials(unittest.TestCase):
    def test_repeated_balanced_schedule_and_reproducibility(self):
        order = trial_order(3)
        self.assertEqual(order, trial_order(3))
        self.assertEqual(len(order), 9)
        self.assertEqual(
            {s for _, s in order}, {"current", "neural_top2", "neural_top3"}
        )
        self.assertEqual(len({s for _, s in order[::3]}), 3)
        with self.assertRaises(ValueError):
            trial_order(1)

    def test_snapshot_changes_when_any_pool_or_image_changes(self):
        a = snapshot_hash([{"id": "a"}], b"reference", {"https://image": b"pixels"})
        self.assertNotEqual(
            a, snapshot_hash([{"id": "b"}], b"reference", {"https://image": b"pixels"})
        )
        self.assertNotEqual(
            a, snapshot_hash([{"id": "a"}], b"other", {"https://image": b"pixels"})
        )
        self.assertNotEqual(
            a, snapshot_hash([{"id": "a"}], b"reference", {"https://image": b"new"})
        )

    def fixture(self):
        row = dict(
            snapshot_sha256="same",
            raw_candidate_ids={"c": ["a", "b", "z"]},
            initial_candidate_ids={"c": ["a", "b"]},
            selected=[dict(component_id="c", id="b")],
        )
        review = dict(
            review_status="human_reviewed",
            reviewer="synthetic unit-test reviewer, not actual evaluation",
            snapshot_sha256="same",
            components={"c": {"acceptable_ids": ["a"], "rejected_ids": []}},
        )
        return row, review

    def test_assistant_labels_and_missing_human_review_are_not_ground_truth(self):
        row, review = self.fixture()
        review["review_status"] = "assistant_reviewed"
        self.assertIsNone(review_metrics(row, review, ["c"])["defining_coverage"])
        self.assertEqual(
            review_metrics(row, None, ["c"])["status"], "blocked_missing_human_review"
        )

    def test_retention_and_final_coverage_are_distinct_unlabelled_is_not_negative(self):
        row, review = self.fixture()
        m = review_metrics(row, review, ["c"])
        self.assertEqual(m["initial_retention"]["c"]["recall"], 1)
        self.assertEqual(m["defining_coverage"], 0)
        self.assertEqual(m["unlabelled_selected_components"], ["c"])
        self.assertFalse(m["human_rejected_selected_components"])
        review["components"]["c"]["acceptable_ids"] = []
        self.assertIsNone(
            review_metrics(row, review, ["c"])["initial_retention"]["c"]["recall"]
        )

    def test_stale_foreign_and_incomplete_review_rejected(self):
        row, review = self.fixture()
        review["snapshot_sha256"] = "other"
        with self.assertRaises(ValueError):
            review_metrics(row, review, ["c"])
        row, review = self.fixture()
        review["components"]["c"]["acceptable_ids"] = ["foreign"]
        with self.assertRaises(ValueError):
            review_metrics(row, review, ["c"])
        row, review = self.fixture()
        with self.assertRaises(ValueError):
            review_metrics(row, review, ["c", "missing"])

    def test_repairs_are_counted_separately(self):
        m = work_summary(
            [
                dict(kind="comparison", candidate_ids=["a", "b"]),
                dict(kind="schema_repair", candidate_ids=["b"]),
            ]
        )
        self.assertEqual(m["model_calls"], 2)
        self.assertEqual(m["candidate_assessments"], 2)
        self.assertEqual(m["repair_calls"], 1)
        self.assertEqual(m["repair_candidate_assessments"], 1)


class FailureOnlyExpansion(unittest.TestCase):
    def test_top2_and_top3_expand_only_unresolved_without_repeats(self):
        from src.search_v2.paired_trials import take_batches, remaining_failures

        for size in (2, 3):
            order = {
                "shirt": ["a", "b", "c", "d", "e", "f"],
                "pants": ["p", "q", "r", "s", "t", "u"],
            }
            offset = {"shirt": 0, "pants": 0}
            first = take_batches(order, offset, set(order), size)
            active = remaining_failures(order, {"shirt"}, offset, order)
            self.assertEqual(active, {"pants"})
            second = take_batches(order, offset, active, size)
            self.assertNotIn("shirt", second)
            self.assertFalse(set(first["pants"]) & set(second["pants"]))
            self.assertEqual(offset["shirt"], size)
            self.assertFalse(remaining_failures(order, set(order), offset, order))
        with self.assertRaises(ValueError):
            take_batches(order, offset, {"foreign"}, 2)
