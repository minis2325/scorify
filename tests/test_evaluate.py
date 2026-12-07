import unittest
from io import BytesIO
from pathlib import Path

from evaluate import (
    EvaluationError,
    MAX_ANSWER_CHARACTERS,
    MAX_UPLOAD_BYTES,
    analyze_answer,
    compute_fee,
    evaluate_answer,
    read_text_from_upload,
    read_text_input,
)


class EvaluateAnswerTests(unittest.TestCase):
    def test_longer_answer_does_not_automatically_receive_full_marks(self):
        score = evaluate_answer(
            "cat unrelated words that keep making this answer longer",
            "cat",
        )

        self.assertLess(score, 10)

    def test_exact_answer_still_receives_full_marks(self):
        self.assertEqual(evaluate_answer("cats are mammals", "cats are mammals"), 10)

    def test_included_examples_score_in_expected_order(self):
        sample_data = Path(__file__).resolve().parents[1] / "sample_data"
        model = (sample_data / "Model_Answer.txt").read_text(encoding="utf-8")
        perfect = (sample_data / "Student_Answer_Perfect.txt").read_text(encoding="utf-8")
        moderate = (
            sample_data / "Student_Answer_Moderately _Correct.txt"
        ).read_text(encoding="utf-8")
        poor = (sample_data / "Student_Answer_Poor.txt").read_text(encoding="utf-8")

        perfect_score = evaluate_answer(perfect, model)
        moderate_score = evaluate_answer(moderate, model)
        self.assertGreater(perfect_score, 9)
        self.assertGreater(perfect_score, moderate_score)
        self.assertGreater(
            evaluate_answer(moderate, model),
            evaluate_answer(poor, model),
        )

    def test_empty_answers_score_zero_without_false_sequence_match(self):
        self.assertEqual(evaluate_answer("", "a reference answer"), 0)
        details = analyze_answer("", "")
        self.assertEqual(details["score"], 0)
        self.assertEqual(details["metrics"]["sequence_similarity"], 0)

        empty_model = analyze_answer("a student response", "")
        self.assertEqual(empty_model["score"], 0)
        self.assertTrue(
            any(
                "model answer contains no comparable keywords" in item
                for item in empty_model["feedback"]["areas_for_improvement"]
            )
        )

    def test_short_answer_receives_a_low_score(self):
        score = evaluate_answer("encapsulation", "encapsulation combines data and methods")

        self.assertGreaterEqual(score, 0)
        self.assertLess(score, 5)

    def test_irrelevant_answer_scores_zero(self):
        self.assertEqual(
            evaluate_answer("quantum mechanics and ocean currents", "object oriented programming"),
            0,
        )

    def test_long_irrelevant_addition_reduces_the_score(self):
        sample_data = Path(__file__).resolve().parents[1] / "sample_data"
        model = (sample_data / "Model_Answer.txt").read_text(encoding="utf-8")
        answers = [
            model,
            (sample_data / "Student_Answer_Moderately _Correct.txt").read_text(
                encoding="utf-8"
            ),
            "objects contain data",
        ]

        for base_answer in answers:
            with self.subTest(answer=base_answer[:30]):
                previous_score = evaluate_answer(base_answer, model)
                for filler_count in (1, 5, 30):
                    answer = base_answer + (" unrelated filler" * filler_count)
                    score = evaluate_answer(answer, model)
                    self.assertLess(score, previous_score)
                    previous_score = score

    def test_repeated_keywords_do_not_outscore_a_concise_answer(self):
        model = "Objects contain data and methods in a class."
        concise = evaluate_answer("objects", model)
        stuffed = evaluate_answer("objects " * 20, model)

        self.assertLess(stuffed, concise)

    def test_irrelevant_stopword_filler_does_not_increase_score(self):
        model = "Objects combine data and methods in a class."
        answer = "Objects combine data and methods in a class."

        self.assertEqual(
            evaluate_answer(answer + " and the of to", model),
            evaluate_answer(answer, model),
        )

    def test_lexical_paraphrase_reports_sequence_limitation(self):
        model = (
            "Encapsulation combines data and methods in a class and restricts direct access."
        )
        paraphrase = (
            "A class puts methods together with data through encapsulation, "
            "while direct access is limited."
        )

        details = analyze_answer(paraphrase, model)

        self.assertGreater(details["score"], 0)
        self.assertLess(details["score"], evaluate_answer(model, model))
        self.assertGreater(
            details["score"],
            evaluate_answer("quantum mechanics and ocean currents", model),
        )
        self.assertTrue(
            any(
                "may under-score paraphrases" in item
                for item in details["feedback"]["areas_for_improvement"]
            )
        )

    def test_analysis_exposes_each_lexical_metric_and_keyword_lists(self):
        details = analyze_answer("objects contain data", "objects contain data and methods")

        self.assertEqual(
            set(details["metrics"]),
            {
                "keyword_coverage",
                "keyword_precision",
                "keyword_f1",
                "jaccard_similarity",
                "cosine_similarity",
                "sequence_similarity",
                "similarity_blend",
                "length_ratio",
            },
        )
        self.assertIn("objects", details["matched_keywords"])
        self.assertIn("methods", details["potentially_missing_keywords"])
        self.assertIn("strengths", details["feedback"])
        self.assertIn("areas_for_improvement", details["feedback"])

    def test_score_matches_the_documented_component_formula(self):
        details = analyze_answer(
            "Objects combine data and methods in a class.",
            "Objects combine data and methods in a class.",
        )
        metrics = details["metrics"]
        supporting_quality = sum(
            metrics[name]
            for name in (
                "keyword_precision",
                "jaccard_similarity",
                "cosine_similarity",
                "sequence_similarity",
            )
        ) / 4

        self.assertEqual(
            details["score"],
            round(
                10
                * (
                    0.8 * metrics["keyword_coverage"]
                    + 0.2 * supporting_quality
                ),
                2,
            ),
        )
        self.assertEqual(details["score"], 10)

    def test_pricing_calculations_are_unchanged(self):
        text_cost, _ = compute_fee(3, 10, "text")
        file_cost, file_breakdown = compute_fee(501, 1_048_577, "file")

        self.assertEqual(text_cost, 8)
        self.assertEqual(file_cost, 35)
        self.assertTrue(file_breakdown["is_heavy"])

    def test_text_input_is_limited(self):
        with self.assertRaises(EvaluationError):
            read_text_input("x" * (MAX_ANSWER_CHARACTERS + 1))

    def test_upload_rejects_unsupported_extensions(self):
        upload = BytesIO(b"not text")
        upload.filename = "answer.exe"
        with self.assertRaises(EvaluationError):
            read_text_from_upload(upload)

    def test_upload_rejects_empty_text_files(self):
        upload = BytesIO(b"")
        upload.filename = "empty.txt"

        with self.assertRaisesRegex(EvaluationError, "empty"):
            read_text_from_upload(upload)

    def test_upload_rejects_oversized_files(self):
        upload = BytesIO(b"x" * (MAX_UPLOAD_BYTES + 1))
        upload.filename = "answer.txt"

        with self.assertRaises(EvaluationError):
            read_text_from_upload(upload)

    def test_upload_rejects_malformed_pdfs(self):
        upload = BytesIO(b"%PDF-1.4\nnot a valid document")
        upload.filename = "answer.pdf"

        with self.assertRaises(EvaluationError):
            read_text_from_upload(upload)


if __name__ == "__main__":
    unittest.main()
