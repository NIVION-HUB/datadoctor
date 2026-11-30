"""DataDoctor - upload a CSV, see what is wrong with it, clean it, download it.

Flow: Browser -> Flask routes -> validation -> pandas processing -> JSON back.
Nothing is written to disk: uploads are processed in memory and discarded.
"""
import io
import json
import logging
import re

import pandas as pd
from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

MAX_UPLOAD_MB = 3  # Vercel caps request and response bodies at 4.5 MB
PREVIEW_ROWS = 10
MISSING_CHOICES = {"keep", "drop_rows", "fill_median", "fill_mean"}

# Static files live in public/ (served at /) so the same layout works on Vercel and Render.
app = Flask(__name__, static_folder="public", static_url_path="/")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
logging.basicConfig(level=logging.INFO)


class UserError(Exception):
    """An error the user can fix (wrong file, bad option). Shown as-is in the UI."""


# ---------------------------------------------------------------- reading ---
def read_upload(file):
    """Validate the upload and return (dataframe_of_strings, whitespace_cells_trimmed)."""
    if file is None or not file.filename:
        raise UserError("Choose a CSV file to upload.")
    if not file.filename.lower().endswith(".csv"):
        raise UserError("That file is not a .csv. Export your data as CSV and try again.")

    raw = file.read()
    if not raw.strip():
        raise UserError("The file is empty.")

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")  # never fails; covers most Excel exports

    try:
        # dtype=str keeps values exactly as written (e.g. leading zeros in IDs).
        df = pd.read_csv(io.StringIO(text), dtype=str)
    except pd.errors.EmptyDataError:
        raise UserError("The file has no columns. Check that the first row holds column names.")
    except pd.errors.ParserError as exc:
        raise UserError(f"Could not read this CSV: {exc}")

    if df.shape[1] == 0 or df.shape[0] == 0:
        raise UserError("The file has column names but no data rows.")

    return trim_cells(df)


def trim_cells(df):
    """Strip spaces around text and treat blank cells as missing."""
    trimmed = 0
    for col in df.columns:
        s = df[col]
        stripped = s.str.strip()
        trimmed += int(((s != stripped) & s.notna()).sum())
        df[col] = stripped.replace("", pd.NA)
    return df, trimmed


def numeric_values(series):
    """Return the column as numbers if every non-missing value is numeric, else None."""
    present = series.dropna()
    if present.empty:
        return None
    nums = pd.to_numeric(present.str.replace(",", "", regex=False), errors="coerce")
    return nums if nums.notna().all() else None


def clean_header(name, position):
    name = re.sub(r"[^0-9a-z]+", "_", str(name).strip().lower()).strip("_")
    return name or f"column_{position}"


# --------------------------------------------------------------- analysis ---
def analyze(df, trimmed):
    n_rows = len(df)
    columns = []
    for col in df.columns:
        missing = int(df[col].isna().sum())
        columns.append({
            "name": str(col),
            "type": "number" if numeric_values(df[col]) is not None else "text",
            "missing": missing,
            "missing_pct": round(missing / n_rows * 100, 1),
        })
    return {
        "rows": n_rows,
        "cols": df.shape[1],
        "duplicates": int(df.duplicated().sum()),
        "missing_cells": int(df.isna().sum().sum()),
        "rows_with_missing": int(df.isna().any(axis=1).sum()),
        "trimmed_cells": trimmed,
        "messy_headers": sum(clean_header(c, i + 1) != str(c) for i, c in enumerate(df.columns)),
        "columns": columns,
        "preview": preview(df),
    }


def preview(df):
    return {
        "columns": [str(c) for c in df.columns],
        "rows": df.head(PREVIEW_ROWS).astype(object).where(df.head(PREVIEW_ROWS).notna(), None).values.tolist(),
    }


# --------------------------------------------------------------- cleaning ---
def fmt_number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def clean(df, trimmed, opts):
    """Apply the chosen actions in a fixed order and return (df, report)."""
    df = df.copy()
    report = {"rows_before": len(df)}

    if trimmed:
        report["trimmed_cells"] = trimmed

    if opts["standardize_headers"]:
        new_names, seen = [], {}
        for i, col in enumerate(df.columns):
            name = clean_header(col, i + 1)
            seen[name] = seen.get(name, 0) + 1
            new_names.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
        report["headers_renamed"] = sum(a != b for a, b in zip(df.columns, new_names))
        df.columns = new_names

    if opts["remove_duplicates"]:
        before = len(df)
        df = df.drop_duplicates()
        report["duplicates_removed"] = before - len(df)

    missing = opts["missing"]
    if missing == "drop_rows":
        before = len(df)
        df = df.dropna()
        report["rows_dropped_for_missing"] = before - len(df)
    elif missing in ("fill_median", "fill_mean"):
        filled = 0
        for col in df.columns:
            gaps = int(df[col].isna().sum())
            if not gaps:
                continue
            nums = numeric_values(df[col])
            if nums is not None:
                stat = nums.median() if missing == "fill_median" else nums.mean()
                df[col] = df[col].fillna(fmt_number(stat))
            else:
                df[col] = df[col].fillna("Unknown")
            filled += gaps
        report["cells_filled"] = filled

    report["rows_after"] = len(df)
    return df, report


def parse_options():
    raw = request.form.get("options", "")
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        raise UserError("Cleaning options were not understood. Reload the page and try again.")
    missing = data.get("missing", "keep")
    if missing not in MISSING_CHOICES:
        raise UserError("Pick one of the listed ways to handle missing values.")
    return {
        "remove_duplicates": bool(data.get("remove_duplicates")),
        "standardize_headers": bool(data.get("standardize_headers")),
        "missing": missing,
    }


# ----------------------------------------------------------------- routes ---
@app.get("/")
def index():
    return render_template("index.html", max_mb=MAX_UPLOAD_MB)


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.post("/analyze")
def analyze_route():
    df, trimmed = read_upload(request.files.get("file"))
    return jsonify(analyze(df, trimmed))


@app.post("/clean")
def clean_route():
    df, trimmed = read_upload(request.files.get("file"))
    cleaned, report = clean(df, trimmed, parse_options())
    if cleaned.empty:
        raise UserError("These settings remove every row. Choose a gentler way to handle missing values.")
    return jsonify({
        "report": report,
        "preview": preview(cleaned),
        "csv": cleaned.to_csv(index=False, na_rep=""),
    })


# --------------------------------------------------------- error handling ---
@app.errorhandler(UserError)
def handle_user_error(err):
    return jsonify(error=str(err)), 400


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(_err):
    return jsonify(error=f"That file is larger than {MAX_UPLOAD_MB} MB. Try a smaller CSV."), 413


@app.errorhandler(Exception)
def handle_unexpected(err):
    if hasattr(err, "code") and isinstance(err.code, int) and err.code < 500:  # 404, 405...
        return jsonify(error=getattr(err, "description", "Request not found.")), err.code
    app.logger.exception("Unexpected error")
    return jsonify(error="Something went wrong while processing the file. Check it is a normal CSV and try again."), 500


if __name__ == "__main__":
    app.run(debug=True)
