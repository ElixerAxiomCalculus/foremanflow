"""Prints one local HTML file to PDF in its own process."""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Error, sync_playwright


def main(source: str, target: str) -> int:
    with sync_playwright() as p:
        for channel in ("chrome", "msedge"):
            try:
                browser = p.chromium.launch(channel=channel, headless=True)
            except Error:
                continue
            page = browser.new_context(java_script_enabled=False, offline=True).new_page()
            page.goto(Path(source).resolve().as_uri())
            page.pdf(path=target, format="A4", print_background=True)
            browser.close()
            return 0
    sys.stderr.write("no installed Chrome or Edge\n")
    return 3


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
