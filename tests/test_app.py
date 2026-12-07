from io import BytesIO
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

import app as scorify_app
import history_storage
from history_storage import HISTORY_RETENTION_DAYS
from pypdf import PdfReader, PdfWriter


def _image_only_pdf():
    page_content = b"q 200 0 0 200 0 0 cm /Im0 Do Q\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
        b"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>\n"
        b"stream\n\xff\x00\x00\nendstream",
        f"<< /Length {len(page_content)} >>\nstream\n".encode()
        + page_content
        + b"endstream",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = []
    for object_number, content in enumerate(objects, 1):
        offsets.append(len(body))
        body.extend(f"{object_number} 0 obj\n".encode())
        body.extend(content)
        body.extend(b"\nendobj\n")

    xref_offset = len(body)
    body.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        body.extend(f"{offset:010d} 00000 n \n".encode())
    body.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF".encode()
    )
    return bytes(body)


def _blank_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class AppHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_db_path = history_storage.DB_PATH
        history_storage.DB_PATH = Path(self.temp_dir.name) / "history.sqlite3"
        history_storage.initialize_history_db()
        scorify_app.app.config["TESTING"] = True
        self.client = scorify_app.app.test_client()

    def tearDown(self):
        history_storage.DB_PATH = self.previous_db_path
        self.temp_dir.cleanup()

    def test_evaluation_history_keeps_only_metadata(self):
        response = self.client.post(
            "/evaluate",
            json={
                "correct_answer": "reference answer",
                "student_answer": "private student response",
            },
        )

        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as browser_session:
            history_id = browser_session["history_id"]
        history = history_storage.get_history(history_id)

        self.assertEqual(len(history["entries"]), 1)
        self.assertEqual(history["entries"][0]["filename"], "Student submission")
        self.assertNotIn("student_text", history["entries"][0])
        self.assertNotIn("private student response", str(history))

    def test_history_is_isolated_between_browser_sessions(self):
        response = self.client.post(
            "/evaluate",
            json={"correct_answer": "model", "student_answer": "student"},
        )
        self.assertEqual(response.status_code, 200)

        other_client = scorify_app.app.test_client()
        response = other_client.get("/history")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["entries"], [])

    def test_expired_history_metadata_is_pruned(self):
        history_storage.add_entry(
            "expired-session",
            {
                "timestamp": (
                    datetime.now(timezone.utc)
                    - timedelta(days=HISTORY_RETENTION_DAYS + 1)
                ).isoformat(),
                "type": "single",
                "mode": "text",
                "score": 5,
                "cost": 10,
                "word_count": 5,
                "filename": "Student submission",
            },
            25,
        )

        self.assertEqual(history_storage.get_history("expired-session")["entries"], [])

    def test_persisted_upload_storage_routes_are_not_available(self):
        self.assertEqual(self.client.get("/storage").status_code, 404)

    def test_single_evaluation_returns_metrics_and_feedback(self):
        response = self.client.post(
            "/evaluate",
            json={
                "correct_answer": "Objects combine data and methods.",
                "student_answer": "Objects contain data and methods.",
            },
        )

        self.assertEqual(response.status_code, 200)
        evaluation = response.get_json()["breakdown"]["evaluation"]
        self.assertIn("keyword_coverage", evaluation["metrics"])
        self.assertIn("strengths", evaluation["feedback"])
        self.assertIn("potentially_missing_keywords", evaluation)

    def test_single_evaluation_rejects_text_over_the_limit(self):
        response = self.client.post(
            "/evaluate",
            json={
                "correct_answer": "reference",
                "student_answer": "x" * 10_001,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("10,000 characters", response.get_json()["error"])

    def test_batch_evaluations_return_the_same_metrics_and_feedback(self):
        response = self.client.post(
            "/batch",
            data={
                "correct_answer": "reference answer",
                "student_files": [
                    (BytesIO(b"reference answer"), "first.txt"),
                    (BytesIO(b"reference detail"), "second.txt"),
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["cost_spike"], 30)
        for item in result["results"]:
            self.assertIn("jaccard_similarity", item["breakdown"]["evaluation"]["metrics"])
            self.assertIn("areas_for_improvement", item["breakdown"]["evaluation"]["feedback"])

    def test_invoice_endpoint_returns_readable_pdf(self):
        response = self.client.post(
            "/invoice/pdf",
            json={
                "mode": "text",
                "score": 8,
                "cost": 12,
                "breakdown": {
                    "base_fee": 5,
                    "complexity_surcharge": 7,
                    "word_count": 7,
                    "file_size_bytes": 0,
                },
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        text = PdfReader(BytesIO(response.data)).pages[0].extract_text()
        self.assertIn("DEMONSTRATION INVOICE", text)
        self.assertIn("no payment processed", text)
        self.assertIn("Evaluation score: 8 / 10", text)
        self.assertIn("Illustrative total: Rs 12", text)

    def test_invoice_rejects_untrusted_text_and_inconsistent_costs(self):
        response = self.client.post(
            "/invoice/pdf",
            json={
                "mode": "text",
                "score": "8) Tj T* (injected",
                "cost": 12,
                "breakdown": {
                    "word_count": 7,
                    "file_size_bytes": 0,
                },
            },
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            "/invoice/pdf",
            json={
                "mode": "text",
                "score": 8,
                "cost": 999,
                "breakdown": {
                    "word_count": 7,
                    "file_size_bytes": 0,
                },
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_file_invoice_reuses_heavy_file_pricing(self):
        response = self.client.post(
            "/invoice/pdf",
            json={
                "mode": "file",
                "score": 6.5,
                "cost": 35,
                "breakdown": {
                    "word_count": 501,
                    "file_size_bytes": 1_048_577,
                },
            },
        )

        self.assertEqual(response.status_code, 200)
        text = PdfReader(BytesIO(response.data)).pages[0].extract_text()
        self.assertIn("Large file surcharge: Rs 15", text)
        self.assertIn("Illustrative total: Rs 35", text)

    def test_pdf_upload_extracts_text_and_rejects_image_only_pdf(self):
        invoice_pdf = scorify_app.build_invoice_pdf(
            {
                "mode": "file",
                "score": 8,
                "cost": 10,
                "breakdown": {"word_count": 0, "file_size_bytes": 0},
            }
        )
        response = self.client.post(
            "/evaluate",
            data={
                "model_file": (BytesIO(invoice_pdf), "model.pdf"),
                "student_file": (BytesIO(invoice_pdf), "student.pdf"),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Scorify", response.get_json()["student_text"])

        image_only_pdf = _image_only_pdf()
        self.assertEqual(len(PdfReader(BytesIO(image_only_pdf)).pages[0].images), 1)
        response = self.client.post(
            "/evaluate",
            data={
                "model_file": (BytesIO(invoice_pdf), "model.pdf"),
                "student_file": (BytesIO(image_only_pdf), "scan.pdf"),
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("no extractable text", response.get_json()["error"])

    def test_pdf_with_no_text_is_rejected(self):
        invoice_pdf = scorify_app.build_invoice_pdf(
            {
                "mode": "file",
                "score": 8,
                "cost": 10,
                "breakdown": {"word_count": 0, "file_size_bytes": 0},
            }
        )
        response = self.client.post(
            "/evaluate",
            data={
                "model_file": (BytesIO(invoice_pdf), "model.pdf"),
                "student_file": (BytesIO(_blank_pdf()), "blank.pdf"),
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("no extractable text", response.get_json()["error"])

    def test_batch_rejects_more_than_twenty_files(self):
        response = self.client.post(
            "/batch",
            data={
                "correct_answer": "reference",
                "student_files": [
                    (BytesIO(b"student answer"), f"answer-{index}.txt")
                    for index in range(21)
                ],
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("at most 20", response.get_json()["error"])

    def test_request_size_limit_returns_json_error(self):
        previous_limit = scorify_app.app.config["MAX_CONTENT_LENGTH"]
        scorify_app.app.config["MAX_CONTENT_LENGTH"] = 64
        try:
            response = self.client.post(
                "/evaluate",
                data=b"x" * 100,
                content_type="application/json",
            )
        finally:
            scorify_app.app.config["MAX_CONTENT_LENGTH"] = previous_limit

        self.assertEqual(response.status_code, 413)
        self.assertIn("maximum allowed size", response.get_json()["error"])
