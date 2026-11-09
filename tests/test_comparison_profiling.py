import unittest
from src.search_v2.profiling import comparison_work


class WorkCounters(unittest.TestCase):
    def test_cumulative_snapshots_and_repairs_are_not_shortlist_savings(self):
        first = [
            dict(kind="comparison", candidate_ids=["a", "b"], elapsed_ms=100),
            dict(kind="comparison", candidate_ids=["c", "d"], elapsed_ms=100),
        ]
        final = first + [dict(kind="schema_repair", candidate_ids=["b"], elapsed_ms=50)]
        counts = comparison_work(
            [dict(comparison_requests=first), dict(comparison_requests=final)]
        )
        self.assertEqual(counts["comparison_calls"], 2)
        self.assertEqual(counts["repair_calls"], 1)
        self.assertEqual(counts["candidate_assessments"], 4)
        self.assertEqual(counts["repair_candidate_assessments"], 1)
