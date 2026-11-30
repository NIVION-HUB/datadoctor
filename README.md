# DataDoctor

Upload a messy CSV, see what is wrong with it, choose what to clean and download the fixed file.

**What it does**
1. Upload and preview a CSV (rows, columns, first 10 rows, per-column health).
2. Detect duplicate rows, empty cells and stray spaces.
3. Remove duplicates, handle empty values, standardize column names and export a cleaned CSV.

**Stack:** Python, Flask, pandas, plain HTML/CSS/JS. No database, no login, no paid APIs.
Files are processed in memory and never stored. Idea reference: [OpenRefine](https://openrefine.org) (BSD).

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # open http://127.0.0.1:5000
```
Try it with `sample_data/messy_students.csv`.

## Deploy on Render
1. Push this folder to GitHub.
2. Render dashboard: **New → Web Service**, connect the repo.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Deploy, then open the public URL and run the full flow with the sample file.

## Deploy on Vercel
1. Push this folder to GitHub (the project root must contain `app.py` and `requirements.txt`).
2. Go to vercel.com/new, import the repo and click Deploy. Vercel detects Flask automatically.
3. Open the `.vercel.app` URL and test the full flow.

Vercel limits request and response bodies to 4.5 MB, so uploads are capped at 3 MB.

Free Render services can sleep after inactivity, so the first load may be slow.

## Project structure
```
app.py               routes, validation, pandas cleaning
templates/index.html page structure
public/style.css     styling
public/script.js     upload, requests, rendering, download
sample_data/         small fake CSV for testing
```
