# Scorify

**Scorify – Text-Based Answer Evaluation System** is a web application that compares descriptive student answers with a reference (model) answer. It uses keyword matching and text-similarity measures to calculate a score and generate rule-based feedback.

**Live application:** https://scorify-anow.onrender.com/  
**Source code:** https://github.com/minis2325/scorify

> **Important:** Scorify uses a heuristic, rule-based evaluation method. It does not use a trained machine-learning model or an external AI API. Its score measures lexical overlap with the reference answer; it does not establish factual correctness, conceptual understanding, or equivalent academic merit. Results should be reviewed by an educator.

## Features

### Single evaluation
- Evaluate one student answer against a reference answer.
- Enter answers directly as text or upload TXT/PDF files.
- View the score out of 10, evaluation metrics, matched keywords, potentially missing keywords, and rule-based feedback.
- Download the evaluation result as JSON.
- Generate a demonstration invoice as a PDF.

### Batch evaluation
- Compare multiple student submissions against one reference answer.
- Upload up to 20 student TXT/PDF files in one batch.
- View individual scores, evaluation details, and the combined illustrative cost.
- Download batch results as a CSV file.

### Evaluation history
- View recent single and batch evaluations associated with the current browser session.
- History stores evaluation metadata, not the submitted answer text or uploaded file contents.
- The application retains up to 25 history entries per session and removes entries older than 30 days.

### Additional details
- Extracts selectable text from PDF files using `pypdf`.
- Displays keyword overlap and similarity measures to help interpret the result.
- Includes illustrative pricing calculations and demonstration invoices; no real payments are collected.

## Evaluation methodology

Scorify normalizes text, tokenizes it, removes a predefined set of common stopwords, and applies a simple suffix-based stemming function before comparing keywords.

The evaluation calculates the following measures:

| Measure | Description |
|---|---|
| Keyword coverage | Proportion of unique reference-answer keywords also found in the student answer |
| Keyword precision | Proportion of the student's keyword tokens that match the reference answer's keyword counts |
| Keyword F1 | Harmonic mean of keyword coverage and keyword precision; reported as a diagnostic metric |
| Jaccard similarity | Overlap between the unique keyword sets divided by their union |
| Cosine similarity | Similarity between keyword-frequency vectors |
| Sequence similarity | Similarity based on the longest common subsequence of the keyword-token sequences |
| Similarity blend | Average of Jaccard, cosine, and sequence similarity |

### Score calculation

The score uses keyword coverage as the primary component and supporting quality as the secondary component.

```text
Supporting Quality =
    (Keyword Precision + Jaccard Similarity
     + Cosine Similarity + Sequence Similarity) / 4

Length Ratio =
    min(Student Keyword Token Count, Reference Keyword Token Count)
    / max(Student Keyword Token Count, Reference Keyword Token Count)

Length Factor = 1.0 by default

If Student Keyword Token Count > Reference Keyword Token Count:
    Length Factor = min(1.0, 1.25 × Length Ratio)

Final Score =
    round(10 × (0.8 × Keyword Coverage
               + 0.2 × Supporting Quality)
          × Length Factor, 2)
```

The length factor only reduces the score when the student answer contains more than 125% of the reference answer's keyword-token count. Keyword F1 and the similarity blend are displayed as diagnostic measures; they are not separately added to the final score.

**Interpretation:** The result is a heuristic similarity score out of 10, not a verified mark. Reworded but correct answers may receive lower scores, while keyword overlap alone cannot confirm that a response is accurate or relevant.

## Illustrative pricing

The application calculates demonstration charges as follows:

| Evaluation mode | Calculation |
|---|---|
| Text input | ₹5 base fee + ₹1 per tokenized word |
| File input | ₹10 base fee + ₹5 per started block of 500 words |
| Large file surcharge | Additional ₹15 when an individual file is larger than 1 MiB |

For batch evaluation, each uploaded student file is priced using the file-input calculation, and the application displays the combined illustrative cost.

These amounts are only sample calculations for demonstration. Scorify does not integrate a payment gateway, collect money, or issue a payment receipt. The generated PDF is labelled as a demonstration invoice.

## Technology stack

- **Backend:** Python, Flask
- **Frontend:** HTML, CSS, JavaScript
- **Database:** SQLite
- **PDF text extraction:** pypdf
- **Production server:** Gunicorn
- **Hosting:** Render

Scorify does not use a trained ML model or an external AI service for answer evaluation.

## Project structure

```text
scorify/
├── app.py
├── evaluate.py
├── history_storage.py
├── frontend/
│   ├── index.html
│   ├── styles.css
│   └── script.js
├── sample_data/
│   ├── Model_Answer.txt
│   ├── Question.txt
│   ├── Student_Answer_Perfect.txt
│   ├── Student_Answer_Moderately _Correct.txt
│   └── Student_Answer_Poor.txt
├── tests/
│   ├── test_app.py
│   └── test_evaluate.py
├── requirements.txt
├── render.yaml
└── README.md
```

The SQLite history database is created by the application when it starts. It is not required to be committed to the repository.

## Run locally

### 1. Clone the repository

```bash
git clone https://github.com/minis2325/scorify.git
cd scorify
```

### 2. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**Linux/macOS:**

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure the Flask session secret

Set a `SECRET_KEY` environment variable before running the application. Use a long, random value and do not commit it to Git.

**Windows (PowerShell):**

```powershell
$env:SECRET_KEY = "replace-with-a-long-random-secret"
```

**Linux/macOS:**

```bash
export SECRET_KEY="replace-with-a-long-random-secret"
```

The application has a development fallback if this variable is not set. For a stable local session, configure your own secret.

### 5. Start the application

```bash
python app.py
```

Open the application at:

```text
http://127.0.0.1:5000
```

## Run tests

Run the automated test suite from the project root:

```bash
python -m unittest discover -s tests -v
```

The tests cover answer evaluation and application routes. Run them in the same virtual environment in which the project dependencies are installed.

## Data handling and privacy

- Student and reference answer text is processed to perform the evaluation and is returned to the browser for displaying the result.
- The evaluation-history database stores metadata such as timestamp, evaluation type, input mode, score, illustrative cost, word count, and a generic submission label.
- Answer text and uploaded file contents are not written to the evaluation-history database.
- History is associated with a browser session using a Flask session cookie.
- The application retains up to 25 entries per session and deletes entries older than 30 days.
- Uploaded files are subject to the application's request and file-size limits and are processed in memory for evaluation.

Do not upload confidential or sensitive student information unless you have appropriate authorization and have reviewed the hosting and data-handling arrangements.

## Deployment on Render

The repository includes a `render.yaml` Blueprint configuration.

1. Push the project to GitHub.
2. In Render, create a new Blueprint deployment and connect the GitHub repository.
3. Render installs the dependencies using `pip install -r requirements.txt`.
4. The configured production start command is `gunicorn app:app`.
5. The Blueprint generates a `SECRET_KEY` and enables secure session cookies for the hosted service.

The included configuration uses Render's free web-service plan. Check Render's current plan and filesystem policies before relying on persistent data. The application uses SQLite by default, and a local SQLite file on an ephemeral hosting filesystem may not survive restarts, redeployments, or instance replacement. Persistent history requires an appropriately configured persistent disk or an external database.

## Input limits and known limitations

- Text answers are limited to 10,000 characters each.
- TXT and PDF files are supported; each uploaded file is limited to 10 MiB.
- A batch accepts up to 20 student files. The application request limit is 50 MiB.
- PDFs must contain extractable text. Scanned/image-only PDFs are not processed using OCR.
- The comparison uses English-oriented tokenization, a fixed stopword list, and simple suffix-based stemming.
- The method does not understand subject-specific marking rubrics, factual correctness, negation, context, or conceptual equivalence.
- Correct paraphrases and answers using synonyms may be under-scored if their wording differs from the reference answer.
- Keyword-heavy or irrelevant text can still influence lexical metrics; scores should not be treated as fully automated academic grading.
- Educator review is necessary before using results for actual assessment decisions.

