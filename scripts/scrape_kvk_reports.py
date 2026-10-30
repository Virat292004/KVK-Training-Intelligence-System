"""Scrape/download Nadia KVK annual reports for 2020-2024 from the official archive page.

Run from the project root:
    python scripts/scrape_kvk_reports.py

This script only discovers and downloads PDFs. It does not extract table values.
Existing report files are not overwritten unless --overwrite is supplied.
"""
import argparse
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

SOURCE_URL = "https://nadiakvk.in/annual-reports/"
YEARS = (2020, 2021, 2022, 2023, 2024)
ALLOWED_HOSTS = {"nadiakvk.in", "www.nadiakvk.in"}
HEADERS = {"User-Agent": "KVKTrainingIntelligenceStudentProject/1.0 (annual report archive retrieval)"}


def is_allowed(url):
    return (urlparse(url).hostname or "").lower() in ALLOWED_HOSTS


def get_page(session, url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response


def discover_links(soup, page_url):
    """Return year -> candidate URL using link text, URL and containing row text."""
    found = {}
    for anchor in soup.select("a[href]"):
        href = urljoin(page_url, anchor.get("href", "")).split("#", 1)[0]
        if not is_allowed(href):
            continue
        label = anchor.get_text(" ", strip=True)
        row = anchor.find_parent("tr")
        context = (label + " " + href + " " + (row.get_text(" ", strip=True) if row else "")).lower()
        path = urlparse(href).path.lower()
        for year in YEARS:
            if re.search(rf"\b{year}\b", context) and (
                path.endswith(".pdf")
                or "download" in label.lower()
                or "download" in href.lower()
                or "pdf" in href.lower()
            ):
                found.setdefault(year, href)
    return found


def download_pdf(session, url, destination):
    with session.get(url, timeout=90, stream=True) as response:
        response.raise_for_status()
        iterator = response.iter_content(chunk_size=64 * 1024)
        first = next(iterator, b"")
        if not first.startswith(b"%PDF-"):
            content_type = response.headers.get("Content-Type", "unknown")
            raise ValueError(f"URL did not return a PDF (Content-Type: {content_type})")
        temp = destination.with_suffix(destination.suffix + ".part")
        with temp.open("wb") as output:
            output.write(first)
            for chunk in iterator:
                if chunk:
                    output.write(chunk)
        temp.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="reports", help="Folder for downloaded annual-report PDFs")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing report PDFs")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update(HEADERS)

    print(f"Scraping official archive: {SOURCE_URL}")
    try:
        response = get_page(session, SOURCE_URL)
    except requests.RequestException as exc:
        raise SystemExit(f"Could not open the official archive page: {exc}")

    soup = BeautifulSoup(response.text, "html.parser")
    links = discover_links(soup, response.url)
    if not links:
        print("No year-specific PDF/download links were detected.")
        print("The page may use a different HTML structure or a redirect; no files were changed.")
        return

    for year in YEARS:
        url = links.get(year)
        if not url:
            print(f"[NOT FOUND] {year}: no matching report link detected")
            continue
        destination = output_dir / f"Annual-Report-{year}.pdf"
        if destination.exists() and destination.stat().st_size > 0 and not args.overwrite:
            print(f"[SKIP] {year}: already exists at {destination}")
            continue
        try:
            print(f"[DOWNLOAD] {year}: {url}")
            download_pdf(session, url, destination)
            print(f"[SAVED] {destination}")
        except (requests.RequestException, OSError, ValueError) as exc:
            print(f"[ERROR] {year}: {exc}")
        time.sleep(1)

    print("\nFinished. Existing PDFs were preserved unless --overwrite was specified.")
    print("Next: inspect the downloaded PDFs, then run the extraction script separately.")


if __name__ == "__main__":
    main()
