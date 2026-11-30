"use strict";

const $ = (sel) => document.querySelector(sel);
let currentFile = null;
let cleanedCsv = "";

// ---- helpers ---------------------------------------------------------------
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  children.forEach((c) => node.append(c));
  return node;
}

function showError(message) {
  const box = $("#error");
  box.textContent = message;
  box.hidden = !message;
}

async function post(url, formData) {
  let response;
  try {
    response = await fetch(url, { method: "POST", body: formData });
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("The server sent an unexpected reply. Try again in a moment.");
  }
  if (!response.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

function renderTable(table, preview, markEmpty) {
  table.replaceChildren();
  table.append(el("thead", {}, el("tr", {}, ...preview.columns.map((c) => el("th", { textContent: c })))));
  const body = el("tbody");
  preview.rows.forEach((row) => {
    body.append(el("tr", {}, ...row.map((cell) => {
      const empty = cell === null || cell === "";
      return el("td", { textContent: empty && markEmpty ? "empty" : cell ?? "", className: empty && markEmpty ? "empty" : "" });
    })));
  });
  table.append(body);
}

function stat(label, value, tone) {
  return el("div", { className: tone || "" }, el("dt", { textContent: label }), el("dd", { textContent: value.toLocaleString() }));
}

// ---- step 1: upload and analyze --------------------------------------------
async function handleFile(file) {
  showError("");
  if (!file) return;
  currentFile = file;
  $("#loading").hidden = false;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const info = await post("/analyze", fd);
    renderInspect(file.name, info);
  } catch (err) {
    currentFile = null;
    showError(err.message);
  } finally {
    $("#loading").hidden = true;
    $("#file-input").value = "";
  }
}

function renderInspect(name, info) {
  $("#file-name").textContent = name;
  $("#stats").replaceChildren(
    stat("Rows", info.rows),
    stat("Columns", info.cols),
    stat("Duplicate rows", info.duplicates, info.duplicates ? "bad" : "ok"),
    stat("Empty cells", info.missing_cells, info.missing_cells ? "bad" : "ok"),
    stat("Cells with extra spaces", info.trimmed_cells, info.trimmed_cells ? "bad" : "ok"),
  );

  const health = $("#columns");
  health.replaceChildren(
    el("thead", {}, el("tr", {}, ...["Column", "Type", "Empty values"].map((t) => el("th", { textContent: t })))),
  );
  const body = el("tbody");
  info.columns.forEach((c) => {
    const bar = el("div", { className: "bar", title: `${c.missing_pct}% empty` }, el("i", { style: `width:${c.missing_pct}%` }));
    body.append(el("tr", {}, el("td", { textContent: c.name }), el("td", { textContent: c.type }),
      el("td", {}, bar, el("small", { className: "muted", textContent: `${c.missing} empty (${c.missing_pct}%)` }))));
  });
  health.append(body);

  renderTable($("#preview"), info.preview, true);
  $("#opt-dupes").textContent = info.duplicates
    ? `${info.duplicates} duplicate row${info.duplicates === 1 ? "" : "s"} found. The first copy is kept.`
    : "No duplicates found.";

  $("#upload").hidden = true;
  $("#result").hidden = true;
  $("#inspect").hidden = false;
}

// ---- step 2: clean ---------------------------------------------------------
$("#options").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#clean-error").hidden = true;
  const button = $("#clean-btn");
  const form = event.target;
  const options = {
    remove_duplicates: form.remove_duplicates.checked,
    standardize_headers: form.standardize_headers.checked,
    missing: form.missing.value,
  };
  const fd = new FormData();
  fd.append("file", currentFile);
  fd.append("options", JSON.stringify(options));

  button.disabled = true;
  button.textContent = "Cleaning…";
  try {
    const data = await post("/clean", fd);
    cleanedCsv = data.csv;
    renderResult(data);
  } catch (err) {
    $("#clean-error").textContent = err.message;
    $("#clean-error").hidden = false;
  } finally {
    button.disabled = false;
    button.textContent = "Clean file";
  }
});

function renderResult({ report, preview }) {
  const lines = [`${report.rows_before.toLocaleString()} rows in, ${report.rows_after.toLocaleString()} rows out`];
  if (report.trimmed_cells) lines.push(`Trimmed extra spaces in ${report.trimmed_cells} cells`);
  if (report.headers_renamed) lines.push(`Renamed ${report.headers_renamed} column${report.headers_renamed === 1 ? "" : "s"}`);
  if (report.duplicates_removed !== undefined) lines.push(`Removed ${report.duplicates_removed} duplicate row${report.duplicates_removed === 1 ? "" : "s"}`);
  if (report.rows_dropped_for_missing !== undefined) lines.push(`Removed ${report.rows_dropped_for_missing} row${report.rows_dropped_for_missing === 1 ? "" : "s"} with empty values`);
  if (report.cells_filled !== undefined) lines.push(`Filled ${report.cells_filled} empty cell${report.cells_filled === 1 ? "" : "s"}`);
  $("#report").replaceChildren(...lines.map((t) => el("li", { textContent: t })));
  renderTable($("#result-preview"), preview, true);
  $("#result").hidden = false;
  $("#result").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---- step 3: download ------------------------------------------------------
$("#download").addEventListener("click", () => {
  const base = (currentFile?.name || "data.csv").replace(/\.csv$/i, "");
  const url = URL.createObjectURL(new Blob([cleanedCsv], { type: "text/csv;charset=utf-8" }));
  const link = el("a", { href: url, download: `${base}_cleaned.csv` });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

// ---- navigation ------------------------------------------------------------
$("#adjust").addEventListener("click", () => { $("#result").hidden = true; $("#options").scrollIntoView({ behavior: "smooth" }); });
$("#reset").addEventListener("click", () => {
  currentFile = null;
  cleanedCsv = "";
  $("#inspect").hidden = true;
  $("#result").hidden = true;
  $("#upload").hidden = false;
});

// ---- file input and drag-and-drop -----------------------------------------
$("#file-input").addEventListener("change", (e) => handleFile(e.target.files[0]));
const drop = $("#drop");
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => handleFile(e.dataTransfer.files[0]));
