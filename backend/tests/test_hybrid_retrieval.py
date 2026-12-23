"""Hybrid retrieval keeps exact terms decisive and abstains off-topic."""
import unittest

PASSAGES = [
    "Backup and restore drill. Restore the nightly database backup into a scratch instance.",
    "Dengue warning signs. Persistent vomiting, bleeding gums and abdominal pain need urgent care.",
    "Oral rehydration. Mix one packet of ORS in one litre of clean water for diarrhoea.",
    "Uptime monitoring. A free external monitor checks the health route every five minutes.",
    "ডেঙ্গু জ্বরের সতর্কতা। মাড়ি থেকে রক্ত পড়া বা বারবার বমি হলে দ্রুত হাসপাতালে যান।",
]


class HybridRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.ai.hybrid_retrieval import HybridIndex

        cls.index = HybridIndex(PASSAGES)

    def top(self, query, **options):
        hits = self.index.search(query, **options)
        return hits[0].index if hits else None

    def test_exact_terms_win(self):
        self.assertEqual(0, self.top("restore backup"))
        self.assertEqual(2, self.top("ORS packet"))

    def test_misspelling_still_finds_the_passage(self):
        self.assertEqual(3, self.top("uptmie monitorng"))

    def test_bangla_query_finds_the_bangla_passage(self):
        self.assertEqual(4, self.top("মাড়ি থেকে রক্ত"))

    def test_off_topic_queries_return_nothing_in_every_mode(self):
        for mode in ("hybrid", "bm25", "sparse", "dense"):
            with self.subTest(mode=mode):
                self.assertEqual([], self.index.search("quantum gluon confinement", mode=mode))

    def test_results_are_deterministic_and_bounded(self):
        first = self.index.search("dengue vomiting bleeding", limit=2)
        self.assertEqual(first, self.index.search("dengue vomiting bleeding", limit=2))
        self.assertLessEqual(len(first), 2)
        self.assertEqual(1, first[0].index)

    def test_dense_signal_cannot_make_an_unrelated_passage_eligible(self):
        for hit in self.index.search("dengue bleeding", limit=5):
            self.assertTrue(hit.coverage >= 0.5 or hit.sparse >= 0.28, hit)

    def test_benchmark_report_is_checked_in_and_hybrid_is_not_worse_than_legacy(self):
        import json
        from pathlib import Path

        report = json.loads((Path(__file__).resolve().parents[1] / "app/modules/docs/retrieval_benchmark.json")
                            .read_text(encoding="utf-8"))
        results = report["results"]
        self.assertGreaterEqual(results["hybrid_rrf"]["answerable_overall"]["recall_at_1"],
                                results["legacy_char_tfidf"]["answerable_overall"]["recall_at_1"])
        self.assertEqual(1.0, results["hybrid_rrf"]["off_topic"]["abstention_rate"])


if __name__ == "__main__":
    unittest.main()
