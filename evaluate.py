import io
import math
import re
from collections import Counter


class EvaluationError(Exception):
    pass


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_ANSWER_CHARACTERS = 10_000
FEEDBACK_KEYWORD_LIMIT = 10
_COVERAGE_WEIGHT = 0.8
_MAX_EXTRA_KEYWORD_RATIO = 1.25

_STOPWORDS = {
    "is",
    "the",
    "and",
    "in",
    "of",
    "to",
    "a",
    "an",
    "for",
    "on",
    "with",
    "as",
    "by",
    "at",
    "from",
}


def simple_stem(word):
    suffixes = ["ing", "ed", "ly", "ity", "s"]
    for suffix in suffixes:
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            return word[: -len(suffix)]
    return word


def _tokenize(text):
    return re.findall(r"[a-zA-Z0-9]+", text.lower())


def _keyword_tokens(text):
    return [
        simple_stem(word)
        for word in _tokenize(text)
        if word not in _STOPWORDS and not word.isdigit()
    ]


def _extract_keywords(text):
    return set(_keyword_tokens(text))


def _keyword_forms(text):
    forms = {}
    for word in _tokenize(text):
        if word not in _STOPWORDS and not word.isdigit():
            forms.setdefault(simple_stem(word), word)
    return forms


def _sequence_similarity(student_tokens, correct_tokens):
    if not student_tokens or not correct_tokens:
        return 0

    # Bit-parallel LCS avoids quadratic Python loops at the input-size limit.
    positions = {}
    for index, word in enumerate(correct_tokens):
        positions[word] = positions.get(word, 0) | (1 << index)

    state = 0
    for word in student_tokens:
        union = state | positions.get(word, 0)
        state = union & ~(union - ((state << 1) | 1))

    common_sequence_length = bin(state).count("1")
    return 2 * common_sequence_length / (len(student_tokens) + len(correct_tokens))


def _build_feedback(
    metrics,
    matched_keywords,
    missing_keywords,
    has_student_keywords,
    has_model_keywords,
):
    strengths = []
    areas_for_improvement = []

    coverage = metrics["keyword_coverage"]
    precision = metrics["keyword_precision"]
    sequence = metrics["sequence_similarity"]

    if coverage >= 0.75:
        strengths.append("The response includes most keywords found in the model answer.")
    elif coverage > 0:
        strengths.append("The response includes some keywords found in the model answer.")

    if precision >= 0.75:
        strengths.append("Most response keywords also appear in the model answer.")
    elif has_student_keywords:
        areas_for_improvement.append(
            "Many response keywords are not present in the model answer; review their relevance. "
            "Unmatched wording is not necessarily incorrect."
        )

    if not has_model_keywords:
        areas_for_improvement.append(
            "The model answer contains no comparable keywords, so this heuristic cannot assess overlap."
        )
    elif not matched_keywords:
        areas_for_improvement.append(
            "No model-answer keywords matched. This lexical comparison may miss valid paraphrases."
        )

    if missing_keywords:
        areas_for_improvement.append(
            "Potentially missing model-answer keywords: "
            + ", ".join(missing_keywords)
            + ". Check whether these points are relevant to the question."
        )

    if sequence < 0.5:
        areas_for_improvement.append(
            "The wording or word order differs from the model answer; lexical sequence similarity "
            "may under-score paraphrases, so review this result manually."
        )

    if not has_student_keywords:
        areas_for_improvement.append(
            "No substantive keywords were found in the response."
        )

    if not strengths and not areas_for_improvement:
        strengths.append("No major lexical gaps were detected against the model answer.")

    return {
        "strengths": strengths,
        "areas_for_improvement": areas_for_improvement,
    }


def analyze_answer(student, correct):
    student_tokens = [simple_stem(word) for word in _tokenize(student)]
    correct_tokens = [simple_stem(word) for word in _tokenize(correct)]

    student_words = _extract_keywords(student)
    correct_words = _extract_keywords(correct)
    common = student_words.intersection(correct_words)
    student_keyword_tokens = _keyword_tokens(student)
    correct_keyword_tokens = _keyword_tokens(correct)
    student_keyword_counts = Counter(student_keyword_tokens)
    correct_keyword_counts = Counter(correct_keyword_tokens)
    correct_keyword_forms = _keyword_forms(correct)
    matched_keywords = [
        form
        for stem, form in correct_keyword_forms.items()
        if stem in student_words
    ][:FEEDBACK_KEYWORD_LIMIT]
    missing_keywords = [
        form
        for stem, form in correct_keyword_forms.items()
        if stem not in student_words
    ][:FEEDBACK_KEYWORD_LIMIT]

    coverage = len(common) / len(correct_words) if correct_words else 0

    union = student_words.union(correct_words)
    jaccard = len(common) / len(union) if union else 0

    dot = sum(
        count * correct_keyword_counts[word]
        for word, count in student_keyword_counts.items()
    )
    student_norm = sum(count * count for count in student_keyword_counts.values())
    correct_norm = sum(count * count for count in correct_keyword_counts.values())

    if student_norm == 0 or correct_norm == 0:
        cosine = 0
    else:
        cosine = min(dot / ((student_norm ** 0.5) * (correct_norm ** 0.5)), 1.0)

    sequence_ratio = _sequence_similarity(
        student_keyword_tokens, correct_keyword_tokens
    )
    student_keyword_length = len(student_keyword_tokens)
    correct_keyword_length = len(correct_keyword_tokens)
    length_ratio = (
        min(student_keyword_length, correct_keyword_length)
        / max(student_keyword_length, correct_keyword_length)
        if student_keyword_length and correct_keyword_length
        else 0
    )
    length_factor = 1.0
    if student_keyword_length > correct_keyword_length > 0:
        length_factor = min(
            1.0,
            _MAX_EXTRA_KEYWORD_RATIO * length_ratio,
        )
    keyword_precision = (
        sum(
            min(count, correct_keyword_counts.get(word, 0))
            for word, count in student_keyword_counts.items()
        )
        / len(student_keyword_tokens)
        if student_keyword_tokens
        else 0
    )
    keyword_f1 = (
        2 * coverage * keyword_precision / (coverage + keyword_precision)
        if coverage + keyword_precision
        else 0
    )
    similarity_blend = (jaccard + cosine + sequence_ratio) / 3
    supporting_quality = (
        keyword_precision + jaccard + cosine + sequence_ratio
    ) / 4
    score = round(
        10
        * (
            _COVERAGE_WEIGHT * coverage
            + (1 - _COVERAGE_WEIGHT) * supporting_quality
        )
        * length_factor,
        2,
    )
    metrics = {
        "keyword_coverage": coverage,
        "keyword_precision": keyword_precision,
        "keyword_f1": keyword_f1,
        "jaccard_similarity": jaccard,
        "cosine_similarity": cosine,
        "sequence_similarity": sequence_ratio,
        "similarity_blend": similarity_blend,
        "length_ratio": length_ratio,
    }
    return {
        "score": score,
        "metrics": metrics,
        "matched_keywords": matched_keywords,
        "potentially_missing_keywords": missing_keywords,
        "feedback": _build_feedback(
            metrics,
            matched_keywords,
            missing_keywords,
            bool(student_keyword_tokens),
            bool(correct_words),
        ),
    }


def evaluate_answer(student, correct):
    return analyze_answer(student, correct)["score"]


def compute_fee(word_count, size_bytes, pricing_mode):
    if pricing_mode == "text":
        base_fee = 5
        complexity_surcharge = word_count * 1
        heavy_penalty = 0
    else:
        base_fee = 10
        complexity_units = math.ceil(word_count / 500) if word_count > 0 else 0
        complexity_surcharge = complexity_units * 5
        heavy_penalty = 15 if size_bytes > 1_048_576 else 0

    total = base_fee + complexity_surcharge + heavy_penalty

    breakdown = {
        "base_fee": base_fee,
        "complexity_surcharge": complexity_surcharge,
        "heavy_penalty": heavy_penalty,
        "word_count": word_count,
        "file_size_bytes": size_bytes,
        "is_heavy": size_bytes > 1_048_576,
    }

    return total, breakdown


def _decode_bytes(data):
    for encoding in ("utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _extract_pdf_text(data):
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise EvaluationError(
            "PDF support is unavailable because pypdf is not installed."
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise EvaluationError("Encrypted PDF files are not supported.")
        pages_text = [page.extract_text() or "" for page in reader.pages]
    except EvaluationError:
        raise
    except (OSError, ValueError, PdfReadError) as exc:
        raise EvaluationError("The uploaded PDF could not be read.") from exc

    text = "\n".join(pages_text).strip()
    if not text:
        raise EvaluationError("The PDF contains no extractable text.")
    return text


def read_text_from_upload(upload):
    original_name = upload.filename or "upload"
    extension = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    if extension not in {"txt", "pdf"}:
        raise EvaluationError("Only TXT and PDF files are supported.")

    data = upload.read(MAX_UPLOAD_BYTES + 1)
    size_bytes = len(data)
    if size_bytes > MAX_UPLOAD_BYTES:
        raise EvaluationError("Each uploaded file must be 10 MB or smaller.")
    if not data:
        raise EvaluationError("The uploaded file is empty.")

    if extension == "pdf":
        if not data.startswith(b"%PDF-"):
            raise EvaluationError("The uploaded file is not a valid PDF.")
        text = _extract_pdf_text(data)
    else:
        text = _decode_bytes(data)

    if not text.strip():
        raise EvaluationError("The uploaded file contains no text.")
    if len(text) > MAX_ANSWER_CHARACTERS:
        raise EvaluationError("Each answer must contain 10,000 characters or fewer.")
    return text, size_bytes


def read_text_input(text):
    if len(text) > MAX_ANSWER_CHARACTERS:
        raise EvaluationError("Each answer must contain 10,000 characters or fewer.")
    size_bytes = len(text.encode("utf-8"))
    return text, size_bytes


def count_words(text):
    return len(_tokenize(text))


def evaluate_submission(student_text, correct_text, size_bytes, pricing_mode):
    word_count = count_words(student_text)
    evaluation = analyze_answer(student_text, correct_text)
    score = evaluation["score"]
    cost, breakdown = compute_fee(word_count, size_bytes, pricing_mode)
    breakdown["evaluation"] = {
        key: value for key, value in evaluation.items() if key != "score"
    }
    return score, cost, breakdown
