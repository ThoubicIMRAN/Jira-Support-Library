"""Headless visual check: signs in, then saves screenshots of the main screens.

Usage (app already running):
    VISUAL_BASE_URL=http://localhost:8501 VISUAL_USER=you@corp VISUAL_PASSWORD=... \
        python scripts/visual_check.py --out visual-check

Set VISUAL_CHANNEL=chrome to use an installed Google Chrome instead of Playwright's Chromium.
Requires: pip install playwright && python -m playwright install chromium (or use the channel).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def _settle(page, ms: int = 1500) -> None:
    page.wait_for_timeout(ms)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001 - Streamlit keeps a socket open; a timeout is fine
        pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="visual-check")
    args = parser.parse_args()
    base = os.environ.get("VISUAL_BASE_URL", "http://localhost:8501")
    user = os.environ.get("VISUAL_USER", "")
    password = os.environ.get("VISUAL_PASSWORD", "")
    channel = os.environ.get("VISUAL_CHANNEL") or None
    if not user or not password:
        raise SystemExit("Set VISUAL_USER and VISUAL_PASSWORD.")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base)
        _settle(page, 2500)
        page.screenshot(path=str(out / "01_sign_in.png"))

        page.get_by_label("Email *").fill(user)
        page.get_by_label("Password *").fill(password)
        page.get_by_role("button", name="Sign in").click()
        _settle(page, 4000)
        page.screenshot(path=str(out / "02_home.png"), full_page=True)

        page.locator("[data-testid='stSidebar']").get_by_text("My Dashboard").click()
        _settle(page, 3500)
        page.screenshot(path=str(out / "03_my_dashboard.png"), full_page=True)

        page.locator("[data-testid='stSidebar']").get_by_text("Home").first.click()
        _settle(page, 2500)
        opens = page.get_by_role("button", name="Open library")
        if opens.count():
            opens.first.click()
            _settle(page, 4000)
            page.screenshot(path=str(out / "04_library.png"), full_page=True)

        browser.close()

    (out / "errors.txt").write_text("\n".join(errors) or "no page errors\n", encoding="utf-8")
    print(f"Saved screenshots to {out.resolve()}; page errors: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
