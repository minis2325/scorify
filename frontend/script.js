const invoiceEl = document.getElementById("invoice");
const contentPreviewEl = document.getElementById("contentPreview");
const batchListEl = document.getElementById("batchList");
const batchSummaryEl = document.getElementById("batchSummary");
const batchModelPreviewEl = document.getElementById("batchModelPreview");
const homePanel = document.getElementById("homePanel");
const singlePanel = document.getElementById("singlePanel");
const batchPanel = document.getElementById("batchPanel");
const historyPanel = document.getElementById("historyPanel");
const pageIntroEl = document.querySelector(".page-intro");
const pageTitleEl = document.getElementById("pageTitle");
const pageDescriptionEl = document.getElementById("pageDescription");
const historyListEl = document.getElementById("historyList");
const invoiceDownloadsEl = document.getElementById("invoiceDownloads");
const batchDownloadsEl = document.getElementById("batchDownloads");
const batchProgressEl = document.getElementById("batchProgress");
const batchProgressLabelEl = document.getElementById("batchProgressLabel");

const MAX_ANSWER_CHARACTERS = 10000;
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const MAX_REQUEST_BYTES = 50 * 1024 * 1024;
const MAX_BATCH_FILES = 20;

let lastInvoice = null;
let lastBatchResults = [];

function setStatus(targetId, message, kind = "") {
    const target = document.getElementById(targetId);
    if (!target) return;
    target.textContent = message;
    target.classList.remove("error", "success", "warning");
    if (kind) target.classList.add(kind);
}

function getInputMode() {
    return document.querySelector('input[name="inputMode"]:checked')?.value || "text";
}

function toggleSections() {
    const mode = getInputMode();
    document.getElementById("textSection").classList.toggle("hidden", mode !== "text");
    document.getElementById("fileSection").classList.toggle("hidden", mode !== "file");
}

function updateFileName(inputId, labelId, fallbackText) {
    const input = document.getElementById(inputId);
    const label = document.getElementById(labelId);
    if (!input || !label) return;

    const files = Array.from(input.files || []);
    if (files.length === 1) {
        label.textContent = `Selected: ${files[0].name}`;
    } else if (files.length > 1) {
        label.textContent = `${files.length} files selected: ${files.map(file => file.name).join(", ")}`;
    } else {
        label.textContent = fallbackText;
    }
    label.classList.toggle("has-files", files.length > 0);

    const removeBtn = document.getElementById(`${inputId}Clear`);
    if (removeBtn) {
        removeBtn.classList.toggle("hidden", files.length === 0);
    }
}

function clearFileInput(inputId, labelId, fallbackText) {
    const input = document.getElementById(inputId);
    const label = document.getElementById(labelId);
    if (!input) return;
    input.value = "";
    if (label) {
        label.textContent = fallbackText;
        label.classList.remove("has-files");
    }
    const removeBtn = document.getElementById(`${inputId}Clear`);
    if (removeBtn) removeBtn.classList.add("hidden");
}

function escapeHtml(value) {
    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function viewFromLocation() {
    const view = window.location.hash.slice(1);
    return ["home", "single", "batch", "history"].includes(view) ? view : "home";
}

function showMode(mode, updateAddress = true) {
    const titles = {
        home: "Project Overview",
        single: "Single Evaluation",
        batch: "Batch Evaluation",
        history: "Evaluation History"
    };
    const descriptions = {
        home: "",
        single: "Compare a student response with a model answer using text or supported files.",
        batch: "Compare up to 20 student submissions against one reference answer.",
        history: "Review scores and evaluation details saved for this browser session."
    };
    if (!Object.prototype.hasOwnProperty.call(titles, mode)) return;

    homePanel.classList.toggle("hidden", mode !== "home");
    singlePanel.classList.toggle("hidden", mode !== "single");
    batchPanel.classList.toggle("hidden", mode !== "batch");
    historyPanel.classList.toggle("hidden", mode !== "history");
    pageIntroEl.classList.toggle("hidden", mode === "home");
    pageTitleEl.textContent = titles[mode];
    pageDescriptionEl.textContent = descriptions[mode];
    document.querySelectorAll(".nav-link").forEach(button => {
        const active = button.dataset.view === mode;
        button.classList.toggle("active", active);
        if (active) {
            button.setAttribute("aria-current", "page");
        } else {
            button.removeAttribute("aria-current");
        }
    });
    if (mode === "single") toggleSections();
    if (mode === "history") refreshHistory();
    if (updateAddress) {
        const address = mode === "home"
            ? `${window.location.pathname}${window.location.search}`
            : `#${mode}`;
        if (window.location.pathname + window.location.search + window.location.hash !== address) {
            window.history.pushState({ view: mode }, "", address);
        }
    }
    window.scrollTo(0, 0);
}

function evaluationFeedbackMarkup(evaluation) {
    if (!evaluation) {
        return "<p class=\"result-caption\">Scoring details are unavailable.</p>";
    }

    const metrics = evaluation.metrics || {};
    const feedback = evaluation.feedback || {};
    const formatPercent = value => {
        const numericValue = Number(value);
        return Number.isFinite(numericValue)
            ? `${(numericValue * 100).toFixed(1)}%`
            : "—";
    };
    const formatList = (items, emptyLabel, className = "") => {
        if (!Array.isArray(items) || items.length === 0) {
            const emptyClass = className ? ` class="${className} empty"` : "";
            return `<span${emptyClass}>${escapeHtml(emptyLabel)}</span>`;
        }
        const classAttribute = className ? ` class="${className}"` : "";
        return `<ul${classAttribute}>${items.map(
            item => `<li>${escapeHtml(item)}</li>`
        ).join("")}</ul>`;
    };
    const metricRows = [
        ["Keyword coverage", metrics.keyword_coverage],
        ["Keyword precision", metrics.keyword_precision],
        ["Keyword F1 balance", metrics.keyword_f1],
        ["Jaccard similarity", metrics.jaccard_similarity],
        ["Cosine similarity", metrics.cosine_similarity],
        ["Sequence similarity", metrics.sequence_similarity],
        ["Combined similarity", metrics.similarity_blend]
    ];

    return `
        <section class="result-section">
            <h3>Scoring and similarity metrics</h3>
            <table class="evaluation-metrics">
                <tbody>
                    ${metricRows.map(([label, value]) => `
                        <tr><th scope="row">${label}</th><td>${formatPercent(value)}</td></tr>
                    `).join("")}
                </tbody>
            </table>
            <p class="result-caption">Keyword coverage contributes 80%; keyword precision and the three similarity measures share the remaining 20%. Responses over 25% longer than the model answer receive a length adjustment. This lexical score does not verify factual correctness or meaning.</p>
        </section>
        <section class="result-section">
            <h3>Keyword analysis</h3>
            <div class="feedback-grid keyword-analysis">
                <div>
                    <h4>Matched model keywords</h4>
                    ${formatList(evaluation.matched_keywords, "No matched keywords.", "keyword-list matched-keywords")}
                </div>
                <div>
                    <h4>Potentially missing model keywords</h4>
                    ${formatList(evaluation.potentially_missing_keywords, "No potentially missing keywords identified.", "keyword-list missing-keywords")}
                </div>
            </div>
        </section>
        <section class="result-section">
            <h3>Rule-based feedback</h3>
            <div class="feedback-grid">
                <div>
                    <h4>Strengths</h4>
                    ${formatList(feedback.strengths, "No strengths identified.")}
                </div>
                <div>
                    <h4>Areas for improvement</h4>
                    ${formatList(feedback.areas_for_improvement, "No specific lexical gaps identified.")}
                </div>
            </div>
        </section>
    `;
}

function formatNumber(value, decimals = 2) {
    const numericValue = Number(value);
    return Number.isFinite(numericValue) ? numericValue.toFixed(decimals) : "—";
}

function buildInvoice(data) {
    const breakdown = data.breakdown || {};
    lastInvoice = invoiceExportData(data);
    invoiceEl.classList.remove("hidden");
    invoiceEl.innerHTML = `
        <div class="result-topline">
            <div>
                <h2 id="resultsTitle">Evaluation Results</h2>
                <p class="result-caption">Rule-based text comparison; review the measures and feedback below.</p>
            </div>
            <div class="result-score">${formatNumber(data.score)} <span>/ 10</span></div>
        </div>
        ${evaluationFeedbackMarkup(breakdown.evaluation)}
        <section class="result-section">
            <h3>Illustrative pricing breakdown</h3>
            <table class="invoice-details">
                <tbody>
                    <tr><th scope="row">Base fee</th><td>Rs ${formatNumber(breakdown.base_fee, 0)}</td></tr>
                    <tr><th scope="row">Complexity surcharge</th><td>Rs ${formatNumber(breakdown.complexity_surcharge, 0)}</td></tr>
                    <tr><th scope="row">Large file surcharge</th><td>Rs ${formatNumber(breakdown.heavy_penalty, 0)}</td></tr>
                    <tr><th scope="row">Words</th><td>${formatNumber(breakdown.word_count, 0)}</td></tr>
                    <tr><th scope="row">File size</th><td>${formatNumber(breakdown.file_size_bytes, 0)} bytes</td></tr>
                    <tr><th scope="row">Illustrative total</th><td>Rs ${formatNumber(data.cost, 0)}</td></tr>
                </tbody>
            </table>
            <p class="invoice-label">Illustrative estimate only. No payment was processed.</p>
        </section>
    `;

    const modelText = data.model_text || "";
    const studentText = data.student_text || "";
    if (modelText || studentText) {
        contentPreviewEl.classList.remove("hidden");
        contentPreviewEl.innerHTML = `
            <h3>Evaluation content preview</h3>
            <div class="content-grid">
                <div>
                    <h4>Model answer</h4>
                    <pre>${escapeHtml(modelText)}</pre>
                </div>
                <div>
                    <h4>Student answer</h4>
                    <pre>${escapeHtml(studentText)}</pre>
                </div>
            </div>
        `;
    } else {
        contentPreviewEl.classList.add("hidden");
    }

    invoiceDownloadsEl.classList.remove("hidden");
}

function validateFiles(files) {
    const selectedFiles = Array.from(files || []);
    let totalBytes = 0;
    for (const file of selectedFiles) {
        const extension = file.name.includes(".")
            ? file.name.split(".").pop().toLowerCase()
            : "";
        if (!["txt", "pdf"].includes(extension)) {
            return "Only TXT and PDF files are supported.";
        }
        if (file.size === 0) {
            return `${file.name} is empty. Choose a non-empty file.`;
        }
        if (file.size > MAX_UPLOAD_BYTES) {
            return `${file.name} exceeds the 10 MiB per-file limit.`;
        }
        totalBytes += file.size;
    }
    if (totalBytes > MAX_REQUEST_BYTES) {
        return "The selected files exceed the 50 MiB request limit.";
    }
    return "";
}

function validateText(text, label) {
    if (!text.trim()) return `Enter the ${label}.`;
    if (text.length > MAX_ANSWER_CHARACTERS) {
        return `${label} must contain 10,000 characters or fewer.`;
    }
    return "";
}

function setButtonBusy(button, busy, loadingText) {
    if (busy) {
        if (!button.dataset.idleText) button.dataset.idleText = button.textContent;
        button.disabled = true;
        button.textContent = loadingText;
    } else {
        button.disabled = false;
        button.textContent = button.dataset.idleText || button.textContent;
    }
}

async function readJsonResponse(response) {
    let data = {};
    try {
        data = await response.json();
    } catch (_error) {
        if (response.ok) {
            throw new Error("The server returned an unreadable response.");
        }
    }
    if (!response.ok) {
        throw new Error(data.error || `The request failed (${response.status}).`);
    }
    if (!data || typeof data !== "object") {
        throw new Error("The server returned an invalid response.");
    }
    return data;
}

async function evaluateSingle() {
    const button = document.getElementById("evalBtn");
    if (button.disabled) return;
    const mode = getInputMode();
    let request;

    if (mode === "text") {
        const model = document.getElementById("modelText").value;
        const student = document.getElementById("studentText").value;
        const validationError = validateText(model, "model answer") ||
            validateText(student, "student answer");
        if (validationError) {
            setStatus("singleStatus", validationError, "error");
            return;
        }
        request = fetch("/evaluate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                correct_answer: model.trim(),
                student_answer: student.trim()
            })
        });
    } else {
        const modelFile = document.getElementById("modelFile").files[0];
        const studentFile = document.getElementById("studentFile").files[0];
        if (!modelFile || !studentFile) {
            setStatus("singleStatus", "Choose both model and student answer files.", "error");
            return;
        }
        const validationError = validateFiles([modelFile, studentFile]);
        if (validationError) {
            setStatus("singleStatus", validationError, "error");
            return;
        }
        const formData = new FormData();
        formData.append("model_file", modelFile);
        formData.append("student_file", studentFile);
        request = fetch("/evaluate", { method: "POST", body: formData });
    }

    setButtonBusy(button, true, "Evaluating…");
    setStatus("singleStatus", "Comparing answers…");
    invoiceEl.classList.add("hidden");
    contentPreviewEl.classList.add("hidden");
    invoiceDownloadsEl.classList.add("hidden");

    try {
        const data = await readJsonResponse(await request);
        if (!data.breakdown || typeof data.score !== "number") {
            throw new Error("The server returned incomplete evaluation details.");
        }
        setStatus("singleStatus", "Evaluation complete.", "success");
        buildInvoice(data);
        await refreshHistory();
    } catch (error) {
        setStatus("singleStatus", error.message || "Evaluation could not be completed.", "error");
    } finally {
        setButtonBusy(button, false);
    }
}

function startBatchProgress(totalFiles) {
    batchProgressLabelEl.textContent = `Evaluating ${totalFiles} submission${totalFiles === 1 ? "" : "s"}…`;
    batchProgressEl.classList.remove("hidden");
}

function stopBatchProgress() {
    batchProgressEl.classList.add("hidden");
}

async function runBatch() {
    const button = document.getElementById("batchBtn");
    if (button.disabled) return;

    const modelText = document.getElementById("batchModelText").value;
    const modelFile = document.getElementById("batchModelFile").files[0];
    const studentFiles = Array.from(document.getElementById("batchFiles").files || []);
    if (!modelText.trim() && !modelFile) {
        setStatus("batchStatus", "Provide a model answer as text or a file.", "error");
        return;
    }
    if (!modelFile && modelText.length > MAX_ANSWER_CHARACTERS) {
        setStatus("batchStatus", "The model answer must contain 10,000 characters or fewer.", "error");
        return;
    }
    if (studentFiles.length === 0) {
        setStatus("batchStatus", "Choose at least one student answer file.", "error");
        return;
    }
    if (studentFiles.length > MAX_BATCH_FILES) {
        setStatus("batchStatus", `A batch may contain at most ${MAX_BATCH_FILES} files.`, "error");
        return;
    }
    const validationError = validateFiles(
        modelFile ? [modelFile, ...studentFiles] : studentFiles
    );
    if (validationError) {
        setStatus("batchStatus", validationError, "error");
        return;
    }

    const formData = new FormData();
    if (modelFile) {
        formData.append("model_file", modelFile);
    } else {
        formData.append("correct_answer", modelText.trim());
    }
    studentFiles.forEach(file => formData.append("student_files", file));

    batchSummaryEl.classList.add("hidden");
    batchModelPreviewEl.classList.add("hidden");
    batchListEl.replaceChildren();
    batchDownloadsEl.classList.add("hidden");
    setButtonBusy(button, true, "Evaluating…");
    setStatus("batchStatus", "Preparing batch…");
    startBatchProgress(studentFiles.length);

    try {
        const data = await readJsonResponse(await fetch("/batch", {
            method: "POST",
            body: formData
        }));
        if (!Array.isArray(data.results) || typeof data.cost_spike !== "number") {
            throw new Error("The server returned incomplete batch results.");
        }

        setStatus("batchStatus", "Batch evaluation complete.", "success");
        batchSummaryEl.classList.remove("hidden");
        batchSummaryEl.innerHTML = `
            <span><strong>${formatNumber(data.count, 0)}</strong> submissions evaluated</span>
            <span>Total estimated cost: <strong>Rs ${formatNumber(data.cost_spike, 0)}</strong></span>
            <span>No payment was processed</span>
        `;
        batchDownloadsEl.classList.remove("hidden");

        if (data.model_text) {
            batchModelPreviewEl.classList.remove("hidden");
            batchModelPreviewEl.innerHTML = `
                <h3>Shared model answer</h3>
                <pre>${escapeHtml(data.model_text)}</pre>
            `;
        }

        const table = document.createElement("table");
        table.className = "results-table";
        table.innerHTML = `
            <thead>
                <tr>
                    <th scope="col">Submission</th>
                    <th scope="col">Score</th>
                    <th scope="col">Keyword coverage</th>
                    <th scope="col">Words</th>
                    <th scope="col">Estimated cost</th>
                    <th scope="col">Review</th>
                </tr>
            </thead>
            <tbody></tbody>
        `;
        const resultsBody = table.querySelector("tbody");

        data.results.forEach(item => {
            const breakdown = item.breakdown || {};
            const evaluation = breakdown.evaluation || {};
            const metrics = evaluation.metrics || {};
            const row = document.createElement("tr");
            row.innerHTML = `
                <td>${escapeHtml(item.filename || "Student submission")}</td>
                <td class="score-cell">${formatNumber(item.score)} / 10</td>
                <td>${Number.isFinite(Number(metrics.keyword_coverage))
                    ? `${(Number(metrics.keyword_coverage) * 100).toFixed(1)}%`
                    : "—"}</td>
                <td>${formatNumber(breakdown.word_count, 0)}</td>
                <td>Rs ${formatNumber(item.cost, 0)}</td>
                <td>
                    <details>
                        <summary class="table-detail-button">View details</summary>
                        <div class="batch-detail-content">
                            ${evaluationFeedbackMarkup(evaluation)}
                            <details class="submitted-content">
                                <summary>View submitted content</summary>
                                <pre>${escapeHtml(item.student_text || "")}</pre>
                            </details>
                        </div>
                    </details>
                </td>
            `;
            resultsBody.appendChild(row);
        });

        batchListEl.appendChild(table);
        lastBatchResults = data.results.map(item => ({
            filename: item.filename,
            score: item.score,
            cost: item.cost,
            breakdown: {
                word_count: item.breakdown?.word_count,
                file_size_bytes: item.breakdown?.file_size_bytes
            }
        }));
        await refreshHistory();
    } catch (error) {
        setStatus("batchStatus", error.message || "Batch evaluation could not be completed.", "error");
    } finally {
        stopBatchProgress();
        setButtonBusy(button, false);
    }
}

async function refreshHistory() {
    try {
        const response = await fetch("/history");
        const data = await readJsonResponse(response);
        const entries = Array.isArray(data.entries) ? data.entries : [];

        historyListEl.replaceChildren();
        if (!entries.length) {
            const emptyState = document.createElement("div");
            emptyState.className = "history-empty";
            const message = document.createElement("p");
            message.textContent =
                "No evaluations yet in this browser session. Start an evaluation to see scores and details here.";
            const action = document.createElement("button");
            action.type = "button";
            action.className = "button-primary";
            action.textContent = "Go to Single Evaluation";
            action.addEventListener("click", () => showMode("single"));
            emptyState.append(message, action);
            historyListEl.appendChild(emptyState);
            return;
        }

        const table = document.createElement("table");
        table.className = "history-table";
        table.innerHTML = `
            <thead>
                <tr>
                    <th scope="col">Date and time</th>
                    <th scope="col">Type</th>
                    <th scope="col">Mode</th>
                    <th scope="col">Score</th>
                    <th scope="col">Words</th>
                    <th scope="col">Filename</th>
                    <th scope="col">Estimated cost</th>
                </tr>
            </thead>
            <tbody></tbody>
        `;
        const historyBody = table.querySelector("tbody");
        entries.forEach(item => {
            const timestamp = new Date(item.timestamp);
            const dateLabel = Number.isNaN(timestamp.getTime())
                ? "—"
                : timestamp.toLocaleString();
            const row = document.createElement("tr");
            row.innerHTML = `
                <td>${escapeHtml(dateLabel)}</td>
                <td>${escapeHtml(item.type || "—")}</td>
                <td>${escapeHtml(item.mode || "—")}</td>
                <td class="score-cell">${formatNumber(item.score)} / 10</td>
                <td class="number-cell">${formatNumber(item.word_count, 0)}</td>
                <td>${escapeHtml(item.filename || "—")}</td>
                <td class="number-cell">Rs ${formatNumber(item.cost, 0)}</td>
            `;
            historyBody.appendChild(row);
        });
        historyListEl.appendChild(table);
    } catch (_error) {
        historyListEl.replaceChildren();
        const errorState = document.createElement("p");
        errorState.className = "history-empty";
        errorState.textContent = "History could not be loaded. Your evaluation result is unaffected.";
        historyListEl.appendChild(errorState);
    }
}

function invoiceExportData(data) {
    const breakdown = data.breakdown || {};
    return {
        score: data.score,
        cost: data.cost,
        mode: data.mode,
        breakdown: {
            base_fee: breakdown.base_fee,
            complexity_surcharge: breakdown.complexity_surcharge,
            heavy_penalty: breakdown.heavy_penalty,
            word_count: breakdown.word_count,
            file_size_bytes: breakdown.file_size_bytes
        }
    };
}

function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function downloadInvoicePdf() {
    if (!lastInvoice) return;
    try {
        const response = await fetch("/invoice/pdf", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(lastInvoice)
        });
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(errorData.error || "The demo invoice PDF could not be generated.");
        }
        downloadBlob(await response.blob(), "scorify-demo-invoice.pdf");
        setStatus("singleStatus", "Demo invoice PDF downloaded.", "success");
    } catch (error) {
        setStatus("singleStatus", error.message || "The demo invoice PDF could not be generated.", "error");
    }
}

function downloadInvoiceJson() {
    if (!lastInvoice) return;
    const invoice = {
        document_type: "illustrative_demo_invoice",
        payment_processed: false,
        ...lastInvoice
    };
    const blob = new Blob([JSON.stringify(invoice, null, 2)], {
        type: "application/json"
    });
    downloadBlob(blob, "scorify-demo-invoice.json");
}

function csvCell(value) {
    let text = String(value ?? "");
    if (/^\s*[=+\-@]/.test(text)) text = `'${text}`;
    return `"${text.replace(/"/g, '""')}"`;
}

function downloadBatchCsv() {
    if (!lastBatchResults.length) return;
    const header = ["filename", "score", "illustrative_cost", "words", "size_bytes"].join(",");
    const rows = lastBatchResults.map(item => {
        const breakdown = item.breakdown || {};
        return [
            csvCell(item.filename || "Student submission"),
            formatNumber(item.score),
            formatNumber(item.cost, 0),
            formatNumber(breakdown.word_count, 0),
            formatNumber(breakdown.file_size_bytes, 0)
        ].join(",");
    });
    downloadBlob(
        new Blob([["Scorify demonstration results (no payments processed)", header, ...rows].join("\n")], {
            type: "text/csv;charset=utf-8"
        }),
        "scorify-demo-batch-results.csv"
    );
}

function wireDropZone(zoneId, inputId, labelId, fallbackText) {
    const zone = document.getElementById(zoneId);
    const input = document.getElementById(inputId);
    if (!zone || !input) return;

    zone.addEventListener("dragover", event => {
        event.preventDefault();
        zone.classList.add("drag-over");
    });
    zone.addEventListener("dragleave", () => zone.classList.remove("drag-over"));
    zone.addEventListener("drop", event => {
        event.preventDefault();
        zone.classList.remove("drag-over");
        if (event.dataTransfer && event.dataTransfer.files) {
            input.files = event.dataTransfer.files;
            updateFileName(inputId, labelId, fallbackText);
        }
    });
    input.addEventListener("change", () =>
        updateFileName(inputId, labelId, fallbackText)
    );
}

document.addEventListener("DOMContentLoaded", () => {
    showMode(viewFromLocation(), false);
    document.querySelectorAll(".nav-link").forEach(button => {
        button.addEventListener("click", () => showMode(button.dataset.view));
    });
    document.querySelectorAll("[data-go-view]").forEach(button => {
        button.addEventListener("click", () => showMode(button.dataset.goView));
    });
    window.addEventListener("popstate", () => showMode(viewFromLocation(), false));
    document.querySelectorAll('input[name="inputMode"]').forEach(input => {
        input.addEventListener("change", toggleSections);
    });

    document.getElementById("evalBtn").addEventListener("click", evaluateSingle);
    document.getElementById("batchBtn").addEventListener("click", runBatch);
    document.getElementById("downloadPdf").addEventListener("click", downloadInvoicePdf);
    document.getElementById("downloadJson").addEventListener("click", downloadInvoiceJson);
    document.getElementById("downloadCsv").addEventListener("click", downloadBatchCsv);
    document.getElementById("newEvaluation").addEventListener("click", () => {
        invoiceEl.classList.add("hidden");
        contentPreviewEl.classList.add("hidden");
        invoiceDownloadsEl.classList.add("hidden");
        setStatus("singleStatus", "");
        const focusTarget = getInputMode() === "text"
            ? document.getElementById("studentText")
            : document.getElementById("studentFile");
        focusTarget.focus();
    });

    wireDropZone("modelDrop", "modelFile", "modelFileName", "No file selected");
    wireDropZone("singleDrop", "studentFile", "singleFileName", "No file selected");
    wireDropZone("batchModelDrop", "batchModelFile", "batchModelFileName", "No file selected");
    wireDropZone("batchDrop", "batchFiles", "batchFileName", "No files selected");

    document.getElementById("modelFileClear").addEventListener("click", () =>
        clearFileInput("modelFile", "modelFileName", "No file selected")
    );
    document.getElementById("studentFileClear").addEventListener("click", () =>
        clearFileInput("studentFile", "singleFileName", "No file selected")
    );
    document.getElementById("batchModelFileClear").addEventListener("click", () =>
        clearFileInput("batchModelFile", "batchModelFileName", "No file selected")
    );
    document.getElementById("batchFilesClear").addEventListener("click", () =>
        clearFileInput("batchFiles", "batchFileName", "No files selected")
    );
    document.querySelectorAll(".clear-button").forEach(button => {
        button.classList.add("hidden");
    });
});
