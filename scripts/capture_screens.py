"""Capture real screenshots of the app with Playwright (headless Chromium)."""
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5000"
OUT = "screenshots"
SAMPLE = open("samples/weak_resume.txt", encoding="utf-8").read()


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1460, "height": 940},
                                device_scale_factor=2)
        page.goto(BASE, wait_until="networkidle")

        # 01 — input page with the sample pasted in
        page.fill("#resumeText", SAMPLE)
        page.wait_for_timeout(400)
        page.screenshot(path=f"{OUT}/01_web_input.png", full_page=False)
        print("01_web_input.png done")

        # 02 — mid-optimization live view
        page.click("#runBtn")
        page.wait_for_timeout(2600)
        page.screenshot(path=f"{OUT}/02_optimizing.png", full_page=False)
        print("02_optimizing.png done")

        # 03 — final results (score card, chart, change log)
        page.wait_for_selector("#results:not([hidden])", timeout=90_000)
        page.wait_for_timeout(900)
        page.screenshot(path=f"{OUT}/03_results.png", full_page=True)
        print("03_results.png done")

        # 04 — HTML report downloaded from the same job
        job = page.evaluate("currentJob")
        page2 = browser.new_page(viewport={"width": 1180, "height": 1500},
                                 device_scale_factor=2)
        page2.goto(f"{BASE}/api/job/{job}/download/report-html", wait_until="load")
        page2.wait_for_timeout(600)
        page2.screenshot(path=f"{OUT}/05_html_report.png", full_page=True)
        print("05_html_report.png done")

        browser.close()


if __name__ == "__main__":
    main()
