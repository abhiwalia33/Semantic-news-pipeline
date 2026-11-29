import unittest

from evaluation.scoring import (
    answer_matches,
    is_refusal,
    recall_at_k,
    reciprocal_rank,
    summarize,
)


class AnswerMatchingTests(unittest.TestCase):
    def test_numeric_answer_ignores_explanation_and_unit(self):
        case = {"answer_type": "number", "expected_answer": "48%"}
        self.assertTrue(answer_matches(case, "48 percent of Gen Z travellers."))

    def test_numeric_answer_rejects_wrong_number(self):
        case = {"answer_type": "number", "expected_answer": "48%"}
        self.assertFalse(answer_matches(case, "43%"))

    def test_boolean_accepts_true_and_yes(self):
        case = {"answer_type": "boolean", "expected_answer": "true"}
        self.assertTrue(answer_matches(case, "True. Apps update over Wi-Fi."))
        self.assertTrue(answer_matches(case, "Yes, they do."))

    def test_boolean_rejects_opposite_answer(self):
        case = {"answer_type": "boolean", "expected_answer": "false"}
        self.assertFalse(answer_matches(case, "True"))

    def test_text_accepts_alias(self):
        case = {
            "answer_type": "text",
            "expected_answer": "Kobo Clara BW",
            "accepted_answers": ["Clara BW"],
        }
        self.assertTrue(answer_matches(case, "The only tested model is Clara BW."))


class RetrievalAndRefusalMetricTests(unittest.TestCase):
    def test_reciprocal_rank_uses_first_hit_within_k(self):
        self.assertEqual(reciprocal_rank(["a", "b", "x", "x"], "x"), 1 / 3)
        self.assertEqual(reciprocal_rank(["a", "b", "c", "d", "e", "x"], "x", k=5), 0.0)

    def test_recall_at_k(self):
        self.assertEqual(recall_at_k(["a", "x"], "x"), 1.0)
        self.assertEqual(recall_at_k([], "x"), 0.0)

    def test_is_refusal(self):
        self.assertTrue(is_refusal("Anything", supported=False))
        self.assertTrue(is_refusal("Not enough information.", supported=True))
        self.assertFalse(is_refusal("95", supported=True))

    def test_summarize_splits_answerable_and_refusal_groups(self):
        answerable = {
            "category": "answerable",
            "answer_type": "number",
            "expected_answer": "95",
            "source_id": "s1",
        }
        results = [
            {"case": answerable, "retrieved_source_ids": ["s2", "s1"], "answer": "95", "supported": True},
            {"case": answerable, "retrieved_source_ids": [], "answer": "Not enough information", "supported": False},
            {"case": {"category": "unanswerable"}, "retrieved_source_ids": [], "answer": "Not enough information", "supported": False},
            {"case": {"category": "near_miss"}, "retrieved_source_ids": ["s9"], "answer": "Use LoRA", "supported": True},
        ]
        m = summarize(results)
        self.assertEqual(m["recall_at_k"], 0.5)
        self.assertEqual(m["mrr"], 0.25)
        self.assertEqual(m["answer_accuracy"], 0.5)
        self.assertEqual(m["false_refusal_rate"], 0.5)
        self.assertEqual(m["correct_refusal_rate"], 0.5)

    def test_summarize_reports_none_for_empty_group(self):
        m = summarize([])
        self.assertIsNone(m["mrr"])
        self.assertIsNone(m["correct_refusal_rate"])


if __name__ == "__main__":
    unittest.main()
