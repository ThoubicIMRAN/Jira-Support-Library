#!/usr/bin/env python3
"""
fix_preference_service.py

Audits and repairs the colour tokens in services/preference_service.py.

  --check   Report WCAG 2.1 AA results for every token pair. Changes nothing.
            Exit code 1 if any pair fails.
  (default) Apply fixes. Writes <file>.bak first, compiles the result,
            re-runs the audit, and restores the backup if anything fails.

The module is never imported, so no database connection is needed.

Usage:
  python fix_preference_service.py services/preference_service.py --check
  python fix_preference_service.py services/preference_service.py
"""

from __future__ import annotations

import argparse
import ast
import py_compile
import re
import shutil
import sys
from pathlib import Path

AA_TEXT = 4.5  # WCAG 2.1 normal text
AA_UI = 3.0  # WCAG 2.1 non-text UI boundaries (1.4.11)

# --------------------------------------------------------------------------- #
# Corrected tokens
# --------------------------------------------------------------------------- #
NEW_LIGHT = {
    "bg": "#F3F3F3",
    "bg2": "#FFFFFF",
    "bg3": "#F5F5F5",
    "sb": "#F3F3F3",
    "sb2": "#EBEBEB",
    "border": "#E0E0E0",
    "border2": "#8A8886",  # inputs and boundaries: 3.5:1 on white
    "text": "#242424",
    "text2": "#616161",
    "text3": "#605E5C",  # was #8A8886 (3.5:1); now 6.5:1 on white
    "accent-hover": "#106EBE",
    "on-accent": "#FFFFFF",
    "on-hero": "#242424",  # hero is a light card now
    "hover-bg": "rgba(0, 0, 0, 0.04)",
    "active-bg": "#EBF3FC",
    "active-fg": "#004578",
    "on-sidebar": "#616161",
    "on-sidebar-strong": "#242424",
    "on-sidebar-weak": "#605E5C",  # was #8A8886 (3.2:1 on sidebar)
    "sb-border": "#E0E0E0",
    "sb-hover-bg": "rgba(0, 0, 0, 0.04)",
    "sb-active-bg": "#EBF3FC",
    "sb-active-bar": "#0078D4",
    "link": "#0078D4",
    "green": "#107C10",
    "green-text": "#0B6A0B",  # text-safe green, 6.8:1
    "red": "#D13438",
    "red-text": "#A4262C",  # text-safe red, 7.2:1
    "amber": "#FFB900",  # fills and dots only
    "amber-text": "#835C00",  # text-safe amber, 6.0:1
    "sh": "0 1px 2px rgba(0, 0, 0, 0.06), 0 1px 3px rgba(0, 0, 0, 0.04)",
    "sh2": "0 4px 12px rgba(0, 0, 0, 0.10), 0 2px 4px rgba(0, 0, 0, 0.06)",
    "foot": "#F5F5F5",
    "chip-bg": "rgba(0, 120, 212, 0.08)",
    "chip-border": "rgba(0, 120, 212, 0.18)",
    "chip-fg": "var(--accent)",
    "scheme": "light",
}

NEW_DARK = {
    "bg": "#1F1F1F",
    "bg2": "#2C2C2C",
    "bg3": "#333333",
    "sb": "#252525",
    "sb2": "#1F1F1F",
    "border": "#3B3B3B",
    "border2": "#767676",  # 3.1:1 on #2C2C2C
    "text": "#FFFFFF",
    "text2": "#C8C6C4",
    "text3": "#A19F9D",
    "accent-hover": "#4CC2FF",
    "on-accent": "#FFFFFF",  # was #003966 (about 2.6:1 on the accent)
    "on-hero": "#FFFFFF",
    "hover-bg": "rgba(255, 255, 255, 0.06)",
    "active-bg": "#004578",
    "active-fg": "#C2E7FF",
    "on-sidebar": "#C8C6C4",
    "on-sidebar-strong": "#FFFFFF",
    "on-sidebar-weak": "#A19F9D",
    "sb-border": "#3B3B3B",
    "sb-hover-bg": "rgba(255, 255, 255, 0.06)",
    "sb-active-bg": "#004578",
    "sb-active-bar": "#60CDFF",
    "link": "#60CDFF",
    "green": "#6CCB5F",
    "green-text": "#6CCB5F",
    "red": "#F1707B",
    "red-text": "#F1707B",
    "amber": "#FCE100",
    "amber-text": "#FCE100",
    "sh": "0 2px 8px rgba(0, 0, 0, 0.40)",
    "sh2": "0 8px 24px rgba(0, 0, 0, 0.55)",
    "foot": "#333333",
    "chip-bg": "rgba(96, 205, 255, 0.12)",
    "chip-border": "rgba(96, 205, 255, 0.28)",
    "chip-fg": "#60CDFF",
    "scheme": "dark",
}

HC_LIGHT = {
    "text2": "#3B3A39",
    "text3": "#505050",
    "border": "#8A8886",
    "border2": "#605E5C",
    "on-sidebar": "#3B3A39",
    "on-sidebar-weak": "#505050",
    "sb-border": "#8A8886",
}

HC_DARK = {
    "text2": "#F3F2F1",
    "text3": "#C8C6C4",
    "border": "#605E5C",
    "border2": "#8A8886",
    "on-sidebar": "#F3F2F1",
    "on-sidebar-weak": "#C8C6C4",
    "sb-border": "#8A8886",
}

# Accent guard inserted into preference_service.py before _validated()
ACCENT_GUARD = '''
def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    channels = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _accent_is_readable(hex_color: str) -> bool:
    """The accent is a button fill with white labels, so require WCAG AA 4.5:1."""
    return 1.05 / (_relative_luminance(hex_color) + 0.05) >= 4.5


'''

# Pairs checked by the audit: (foreground token, background token)
TEXT_PAIRS = [
    ("text", "bg"),
    ("text", "bg2"),
    ("text", "bg3"),
    ("text2", "bg2"),
    ("text2", "bg3"),
    ("text3", "bg2"),
    ("text3", "bg3"),
    ("on-sidebar", "sb"),
    ("on-sidebar-strong", "sb"),
    ("on-sidebar-weak", "sb"),
    ("red-text", "bg2"),
    ("green-text", "bg2"),
    ("amber-text", "bg2"),
    ("link", "bg2"),
    ("active-fg", "active-bg"),
    ("on-hero", "bg2"),
]
UI_PAIRS = [("border2", "bg2"), ("border2", "bg")]

WANTED = {"DEFAULTS", "LIGHT_TOKENS", "DARK_TOKENS", "_HC_LIGHT", "_HC_DARK"}


# --------------------------------------------------------------------------- #
# WCAG maths
# --------------------------------------------------------------------------- #
def _parse_hex(value):
    if not isinstance(value, str):
        return None
    h = value.strip().lstrip("#")
    if len(h) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", h):
        h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return None  # rgba(), var(): not checked
    return tuple(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))


def relative_luminance(value):
    rgb = _parse_hex(value)
    if rgb is None:
        return None
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(a, b):
    la, lb = relative_luminance(a), relative_luminance(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# --------------------------------------------------------------------------- #
# Reading and writing the module
# --------------------------------------------------------------------------- #
def _assigned_name(node):
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return node.target.id
    if (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
    ):
        return node.targets[0].id
    return None


def load_values(source: str) -> dict:
    found = {}
    for node in ast.parse(source).body:
        name = _assigned_name(node)
        if name in WANTED:
            found[name] = ast.literal_eval(node.value)
    missing = WANTED - found.keys()
    if missing:
        sys.exit(f"Not found in file: {', '.join(sorted(missing))}")
    return found


def render_dict(name, values, annotated):
    head = f"{name}: dict[str, str] = {{" if annotated else f"{name} = {{"
    body = [f"    {k!r}: {v!r}," for k, v in values.items()]
    return "\n".join([head, *body, "}"])


def replace_assignment(source, name, new_block):
    lines = source.splitlines(keepends=True)
    for node in ast.parse(source).body:
        if _assigned_name(node) == name:
            start, end = node.lineno - 1, node.end_lineno
            return "".join(lines[:start]) + new_block + "\n" + "".join(lines[end:])
    sys.exit(f"{name} not found; patch by hand")


def insert_accent_guard(source):
    if "_accent_is_readable" in source:
        return source
    anchor = "def _validated("
    if source.count(anchor) != 1:
        sys.exit("Could not find _validated(); patch by hand")
    source = source.replace(anchor, ACCENT_GUARD + anchor, 1)
    target = "if _HEX_COLOR_RE.match(accent)"
    if source.count(target) != 1:
        sys.exit("Accent validator line not found; patch by hand")
    return source.replace(
        target, "if _HEX_COLOR_RE.match(accent) and _accent_is_readable(accent)"
    )


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #
def audit(values: dict, verbose: bool) -> int:
    accent = values["DEFAULTS"]["accent_color"]
    failures = 0
    rows = []

    themes = (
        ("light", values["LIGHT_TOKENS"], values["_HC_LIGHT"]),
        ("dark", values["DARK_TOKENS"], values["_HC_DARK"]),
    )
    for theme, base, hc in themes:
        for mode, tokens in (("standard", base), ("high-contrast", {**base, **hc})):
            checks = []
            for fg, bg in TEXT_PAIRS:
                checks.append((fg, tokens.get(bg), tokens.get(fg), AA_TEXT, bg))
            for fg, bg in UI_PAIRS:
                checks.append((fg, tokens.get(bg), tokens.get(fg), AA_UI, bg))
            checks.append(
                ("on-accent", accent, tokens.get("on-accent"), AA_TEXT, "accent")
            )

            for fg, bg_value, fg_value, threshold, bg_name in checks:
                if fg_value is None or bg_value is None:
                    ratio = None
                else:
                    ratio = contrast_ratio(fg_value, bg_value)
                if ratio is None:
                    # Missing or non-hex token: report it rather than skip it
                    if fg_value is None or bg_value is None:
                        failures += 1
                        rows.append(
                            f"FAIL {theme:5} {mode:14} {fg} on {bg_name}: token missing"
                        )
                    continue
                ok = ratio >= threshold
                failures += 0 if ok else 1
                if verbose or not ok:
                    status = "PASS" if ok else "FAIL"
                    rows.append(
                        f"{status} {theme:5} {mode:14} {fg:18} on {bg_name:10} "
                        f"{ratio:5.2f}:1 (need {threshold})"
                    )

    accent_ratio = contrast_ratio("#FFFFFF", accent)
    ok = accent_ratio is not None and accent_ratio >= AA_TEXT
    failures += 0 if ok else 1
    if verbose or not ok:
        rows.append(
            f"{'PASS' if ok else 'FAIL'} accent {accent} with white label: "
            f"{accent_ratio:.2f}:1 (need {AA_TEXT})"
        )

    print("\n".join(rows) if rows else "All checks pass.")
    print(f"\nFailures: {failures}")
    return failures


# --------------------------------------------------------------------------- #
# Apply
# --------------------------------------------------------------------------- #
def apply(path: Path) -> int:
    original = path.read_text(encoding="utf-8")
    updated = original
    updated = replace_assignment(
        updated, "LIGHT_TOKENS", render_dict("LIGHT_TOKENS", NEW_LIGHT, True)
    )
    updated = replace_assignment(
        updated, "DARK_TOKENS", render_dict("DARK_TOKENS", NEW_DARK, True)
    )
    updated = replace_assignment(
        updated, "_HC_LIGHT", render_dict("_HC_LIGHT", HC_LIGHT, False)
    )
    updated = replace_assignment(
        updated, "_HC_DARK", render_dict("_HC_DARK", HC_DARK, False)
    )
    updated = insert_accent_guard(updated)

    backup = path.with_name(path.name + ".bak")
    shutil.copy2(path, backup)
    path.write_text(updated, encoding="utf-8")

    try:
        py_compile.compile(str(path), doraise=True)
        failures = audit(load_values(updated), verbose=False)
        if failures:
            raise RuntimeError(f"{failures} contrast check(s) still failing")
    except Exception as exc:  # restore on any failure
        shutil.copy2(backup, path)
        print(f"Restored original from {backup}: {exc}")
        return 1

    print(f"Fixed {path}. Backup at {backup}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("path", type=Path, help="path to preference_service.py")
    parser.add_argument("--check", action="store_true", help="audit only, no changes")
    args = parser.parse_args()

    if not args.path.is_file():
        print(f"File not found: {args.path}")
        return 2

    if args.check:
        failures = audit(
            load_values(args.path.read_text(encoding="utf-8")), verbose=True
        )
        return 1 if failures else 0

    return apply(args.path)


if __name__ == "__main__":
    sys.exit(main())
