# KVK Training Intelligence — initial prototype

This prototype keeps the familiar KVK table/report style, provides expandable historical report sections/pages for 2020–2024, and a separate form/register for new current-year programmes.

## Run locally

1. Install Python 3.10+.
2. In this folder run `python -m venv .venv` and activate it.
3. Run `pip install -r requirements.txt`.   
4. Run `python app.py` and open `http://127.0.0.1:5000`.

## What is included

- `data/training_reports.json`: text extracted from the training-related portions of the five supplied PDFs. It preserves PDF page number, section heading, and extracted lines for auditability.
- Readable expandable year → training section → PDF page navigation. Extracted rows with the expected 13 numeric columns are rendered as a table with grouped headings for Courses, Other, ST, SC and Grand Total; section/theme headings remain separate shaded rows. Search, print, and CSV export are included.
- Separate current-year entry form with basic participant-count validation; entries are saved in `data/current_year_records.json`.
- `scripts/extract_reports.py`: repeatable PDF text extraction for the supplied five reports.

## Important data-quality limitation

This is a first extraction pass, **not yet a fully verified database of numeric training rows**. The viewer formats lines that contain the expected 13 trailing numeric cells; lines that do not match remain visible as theme/section labels. Annual-report layouts vary and may contain merged headings, blank theme rows, subtotals, and extraction errors. Verify numeric rows against the original PDF before treating them as official statistics. Scanned or poorly extracted tables may require OCR/manual review.

## Scraping future reports

The five PDFs supplied by the user are the current source files. A future updater should discover/download only annual-report PDFs from the official KVK website, store the source URL and retrieval date, then run the extraction pipeline. Do not scrape arbitrary sites or overwrite historical data silently. Keep a human verification step because PDF table extraction can shift values between columns.

### Discover future official PDFs

Install dependencies, then run `python scripts/fetch_official_reports.py --output reports`. It restricts discovery/downloads to the Nadia KVK domains (`nadiakvk.in` and `nadiakvk.org`). Website structure may change or PDF links may be hidden behind menus, so check the output and add direct official PDF links manually if needed. Then run `python scripts/extract_reports.py --reports reports --output data/training_reports.json` and restart the app. Keep a backup of the current JSON before regenerating it.
