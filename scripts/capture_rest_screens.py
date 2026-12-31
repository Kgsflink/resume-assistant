"""Capture the HTML-report and CLI screenshots."""
import subprocess
import sys

from playwright.sync_api import sync_playwright

OUT = "screenshots"


def cli_html() -> str:
    """Run the real CLI under a pseudo-TTY, convert ANSI to HTML."""
    subprocess.run(
        ["script", "-q", "-e", "-c",
         "python3 cli.py optimize --input samples/weak_resume.txt "
         "--role 'Cloud Engineer' --target 95 --engine rule --output /tmp/cli-out",
         "/tmp/cli_ansi.txt"],
        check=True)
    raw = open("/tmp/cli_ansi.txt", encoding="utf-8", errors="replace").read()
    from ansi2html import Ansi2HTMLConverter
    conv = Ansi2HTMLConverter(dark_bg=True)
    body = conv.convert(raw, full=False)
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>body{background:#0b0f1d;margin:0;padding:0;font:12.5px/1.35 "
            "'JetBrains Mono','Fira Code',ui-monospace,Consolas,monospace;}"
            "pre{margin:0;padding:24px 30px;white-space:pre-wrap;}</style></head>"
            f"<body><pre>{body}</pre></body></html>")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # 04 — CLI terminal (real output of `python cli.py optimize`)
        html = cli_html()
        open("/tmp/cli.html", "w", encoding="utf-8").write(html)
        page = browser.new_page(viewport={"width": 1180, "height": 980},
                                device_scale_factor=2)
        page.goto("file:///tmp/cli.html")
        page.wait_for_timeout(500)
        page.screenshot(path=f"{OUT}/04_cli_optimize.png", full_page=False)
        print("04_cli_optimize.png done")

        # 05 — HTML report (from the real CLI run output)
        page2 = browser.new_page(viewport={"width": 1180, "height": 1400},
                                 device_scale_factor=2)
        page2.goto("file:///home/z/projects/draft-cf66288a-db96-41e1-a65d-34ae79bd7a59/"
                   "resume-assistant/samples/output/optimized-resume.html")
        page2.wait_for_timeout(600)
        page2.screenshot(path=f"{OUT}/05_html_report.png", full_page=True)
        print("05_html_report.png done")

        browser.close()


if __name__ == "__main__":
    main()
