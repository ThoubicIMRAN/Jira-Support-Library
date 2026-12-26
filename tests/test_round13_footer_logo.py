"""Round 13: footer credit on every page and the sign-in page, and a neutral tile for brand logos."""

from __future__ import annotations

from pathlib import Path

from components.footer import footer_html

ROOT = Path(__file__).resolve().parents[1]


def test_footer_credits_the_owner_and_the_lab():
    html = footer_html(2026)
    assert "© 2026 Thoubic Imran. All rights reserved." in html
    assert "TI Labs (Thoubic Imran Labs)" in html


def test_footer_is_escaped():
    import config

    original = config.APP_FOOTER_OWNER
    try:
        config.APP_FOOTER_OWNER = "<img src=x onerror=alert(1)>"
        import components.footer as f

        assert "<img" not in f.footer_html(2026)
    finally:
        config.APP_FOOTER_OWNER = original


def test_footer_is_on_every_page_and_the_sign_in_page():
    assert "render_footer()" in (ROOT / "app.py").read_text(encoding="utf-8")
    assert "render_footer()" in (ROOT / "views" / "login.py").read_text(encoding="utf-8")


def test_brand_logo_has_a_neutral_tile_so_it_stays_visible():
    css = (ROOT / "assets" / "bookbase.css").read_text(encoding="utf-8")
    assert ".jsl-brand-logo," in css and "background: #ffffff !important" in css
    assert "<" not in css
