import math
import os
import secrets
from datetime import datetime, timezone

from flask import Flask, jsonify, request, send_from_directory, Response, session
from werkzeug.exceptions import RequestEntityTooLarge

from evaluate import (
    EvaluationError,
    compute_fee,
    evaluate_submission,
    read_text_from_upload,
    read_text_input,
)
from history_storage import add_entry, get_history, initialize_history_db

app = Flask(__name__, static_folder="frontend", static_url_path="/frontend")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
)

HISTORY_LIMIT = 25
MAX_BATCH_FILES = 20
initialize_history_db()


def _history_session_id():
    if "history_id" not in session:
        session["history_id"] = secrets.token_urlsafe(32)
    return session["history_id"]


def build_invoice_pdf(data):
    if not isinstance(data, dict) or not isinstance(data.get("breakdown"), dict):
        raise ValueError("Provide valid demonstration invoice data.")

    breakdown = data["breakdown"]
    mode = data.get("mode")
    if mode not in {"text", "file"}:
        raise ValueError("Invoice pricing mode must be text or file.")

    score = data.get("score")
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or (isinstance(score, float) and not math.isfinite(score))
        or not 0 <= score <= 10
    ):
        raise ValueError("Invoice score must be between 0 and 10.")

    word_count = breakdown.get("word_count")
    file_size_bytes = breakdown.get("file_size_bytes")
    for label, value, maximum in (
        ("Word count", word_count, 10_000),
        ("File size", file_size_bytes, 10 * 1024 * 1024),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= maximum
        ):
            raise ValueError(f"Invoice {label.lower()} is invalid.")

    cost, expected_breakdown = compute_fee(word_count, file_size_bytes, mode)
    if data.get("cost") != cost:
        raise ValueError("Invoice total does not match the illustrative pricing calculation.")

    lines = [
        "Scorify",
        "DEMONSTRATION INVOICE",
        "Illustrative estimate only - no payment processed",
        "",
        f"Evaluation score: {score:g} / 10",
        f"Base fee: Rs {expected_breakdown['base_fee']}",
        f"Complexity: Rs {expected_breakdown['complexity_surcharge']}",
        f"Large file surcharge: Rs {expected_breakdown['heavy_penalty']}",
        f"Words: {word_count}",
        f"File size: {file_size_bytes} bytes",
        f"Illustrative total: Rs {cost}",
    ]

    text_lines = " ".join(f"({line}) Tj T*" for line in lines)
    content = f"BT /F1 12 Tf 72 720 Td 16 TL {text_lines} ET"
    content_bytes = content.encode("latin-1")

    objects = []
    objects.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj")
    objects.append(b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj")
    objects.append(
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 4 0 R >> >> >> endobj"
    )
    objects.append(
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj"
    )
    objects.append(
        b"5 0 obj << /Length %d >> stream\n" % len(content_bytes)
        + content_bytes
        + b"\nendstream endobj"
    )

    header = b"%PDF-1.4\n"
    offsets = [len(header)]
    body = header
    for obj in objects:
        body += obj + b"\n"
        offsets.append(len(body))

    xref_offset = len(body) + 1
    xref = [b"xref", b"0 6", b"0000000000 65535 f "]
    for offset in offsets[:-1]:
        xref.append(f"{offset:010d} 00000 n ".encode("ascii"))
    xref.append(b"trailer << /Size 6 /Root 1 0 R >>")
    xref.append(b"startxref")
    xref.append(str(xref_offset).encode("ascii"))
    xref.append(b"%%EOF")

    return body + b"\n" + b"\n".join(xref)


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/evaluate", methods=["POST"])
def evaluate():
    try:
        pricing_mode = "file"
        if request.is_json:
            data = request.get_json(silent=True) or {}
            if not isinstance(data, dict):
                return jsonify({"error": "Provide answers as a JSON object."}), 400
            correct_text = data.get("correct_answer", "")
            student_text = data.get("student_answer", "")
            if not isinstance(correct_text, str) or not isinstance(student_text, str):
                return jsonify({"error": "Both answers must be text."}), 400
            correct_text = correct_text.strip()
            student_text = student_text.strip()

            if not correct_text or not student_text:
                return jsonify({"error": "Both answers are required."}), 400

            correct_text, _ = read_text_input(correct_text)
            student_text, size_bytes = read_text_input(student_text)
            pricing_mode = "text"
        else:
            model_file = request.files.get("model_file")
            student_file = request.files.get("student_file")

            if model_file:
                correct_text, _ = read_text_from_upload(model_file)
            else:
                correct_text = request.form.get("correct_answer", "").strip()
                if correct_text:
                    correct_text, _ = read_text_input(correct_text)

            if student_file:
                student_text, size_bytes = read_text_from_upload(student_file)
            else:
                student_text = request.form.get("student_answer", "").strip()
                student_text, size_bytes = read_text_input(student_text)
                pricing_mode = "text"

            if not correct_text or not student_text:
                return jsonify({"error": "Provide both model and student answers."}), 400

        score, cost, breakdown = evaluate_submission(
            student_text, correct_text, size_bytes, pricing_mode
        )

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": "single",
            "mode": pricing_mode,
            "score": score,
            "cost": cost,
            "word_count": breakdown.get("word_count", 0),
            "filename": "Student submission",
        }
        add_entry(_history_session_id(), entry, HISTORY_LIMIT)

        return jsonify({
            "score": score,
            "cost": cost,
            "mode": pricing_mode,
            "breakdown": breakdown,
            "model_text": correct_text,
            "student_text": student_text,
        })
    except EvaluationError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/batch", methods=["POST"])
def batch():
    try:
        model_file = request.files.get("model_file")
        if model_file:
            correct_text, _ = read_text_from_upload(model_file)
        else:
            correct_text = request.form.get("correct_answer", "").strip()
            if correct_text:
                correct_text, _ = read_text_input(correct_text)

        if not correct_text:
            return jsonify({"error": "A model answer is required for batch processing."}), 400

        student_files = request.files.getlist("student_files")
        if not student_files:
            return jsonify({"error": "Upload at least one student file."}), 400
        if len(student_files) > MAX_BATCH_FILES:
            return jsonify({
                "error": f"A batch may contain at most {MAX_BATCH_FILES} student files."
            }), 400

        results = []
        cost_spike = 0
        prepared_students = []

        for upload in student_files:
            student_filename = upload.filename or "student_file"
            student_text, size_bytes = read_text_from_upload(upload)
            prepared_students.append((student_filename, student_text, size_bytes))

        for student_filename, student_text, size_bytes in prepared_students:
            score, cost, breakdown = evaluate_submission(
                student_text, correct_text, size_bytes, "file"
            )
            cost_spike += cost

            add_entry(_history_session_id(), {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type": "batch",
                "mode": "file",
                "score": score,
                "cost": cost,
                "word_count": breakdown.get("word_count", 0),
                "filename": "Student submission",
            }, HISTORY_LIMIT)

            results.append({
                "filename": student_filename,
                "score": score,
                "cost": cost,
                "breakdown": breakdown,
                "student_text": student_text,
            })

        return jsonify({
            "results": results,
            "cost_spike": cost_spike,
            "count": len(results),
            "model_text": correct_text,
        })
    except EvaluationError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/history", methods=["GET"])
def history():
    return jsonify(get_history(_history_session_id()))


@app.route("/invoice/pdf", methods=["POST"])
def invoice_pdf():
    data = request.get_json(silent=True) or {}
    try:
        pdf_bytes = build_invoice_pdf(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": "attachment; filename=invoice.pdf"},
    )


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify({"error": "The request exceeds the maximum allowed size."}), 413


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port)
