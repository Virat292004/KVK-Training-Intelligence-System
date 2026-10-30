KVK Training Intelligence - safe test copy

This folder is a separate test copy. It does not modify your main project folder.
It includes the existing Flask dashboard files, five local report PDFs, the current extraction script,
and a new scraper for the official archive page:
https://nadiakvk.in/annual-reports/

TEST THE SCRAPER
1. Extract this ZIP to a new folder.
2. Open that extracted folder in VS Code.
3. Open a terminal in the project root.
4. Install dependencies:
   python -m pip install -r requirements.txt
5. Test scraping:
   python scripts/scrape_kvk_reports.py

The scraper targets 2020-2024 only. It skips existing PDFs by default and does not overwrite them.
To force re-downloads after verifying links:
   python scripts/scrape_kvk_reports.py --overwrite

IMPORTANT
- This scraper discovers/downloads report PDFs; it does not scrape participant counts directly from HTML.
- The PDF extraction script is separate. Verify its output before relying on historical figures.
- Do not copy this test folder over your main project. If it works, copy only the needed changes later.

RUN THE DASHBOARD
   python app.py
Then open http://127.0.0.1:5000
