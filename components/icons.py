"""Inline SVG icon set. Replaces emoji in the interface.

Every icon is a 24x24 stroke drawing that uses ``currentColor``, so the surrounding CSS sets
its colour. Coloured status markers pass an explicit ``color``. Nothing here is user-supplied
markup: names are looked up in ``_PATHS`` and unknown names render nothing.
"""

from __future__ import annotations

from html import escape

_PATHS: dict[str, str] = {
    "home": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h5v-6h4v6h5V9.5"/>',
    "star": '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    "star_off": '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" fill="none"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M21.5 20a6.5 6.5 0 0 0-4-6"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2.5 12h3M18.5 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/>',
    "book": '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-3"/>',
    "grid": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "heart": '<path d="M12 20s-7.5-4.6-7.5-10A4.2 4.2 0 0 1 12 7.4 4.2 4.2 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
    "download": '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 17v3h16v-3"/>',
    "upload": '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 17v3h16v-3"/>',
    "headphones": '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/>',
    "folder": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>',
    "tag": '<path d="M3 12V4.5A1.5 1.5 0 0 1 4.5 3H12l9 9-8.5 8.5z"/><circle cx="8" cy="8" r="1.5"/>',
    "link": '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>',
    "trash": '<path d="M4 7h16M9 7V4.5h6V7M6.5 7l1 13h9l1-13"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "megaphone": '<path d="M4 10v4h3l8 4V6L7 10z"/><path d="M18 9.5a3.5 3.5 0 0 1 0 5"/><path d="M8 14l1 5h3l-1-5"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "check_circle": '<circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.8 2.8L16 9.7"/>',
    "alert": '<path d="M12 3.5 2.5 20h19z"/><path d="M12 10v4.5M12 17.5v.5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.5"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "chevron_down": '<path d="m6 9 6 6 6-6"/>',
    "chevron_right": '<path d="m9 6 6 6-6 6"/>',
    "chevron_left": '<path d="m15 6-6 6 6 6"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "copy": '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 5.5V5a1.5 1.5 0 0 0-1.5-1.5H5A1.5 1.5 0 0 0 3.5 5v9A1.5 1.5 0 0 0 5 15.5h.5"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "ticket": '<path d="M3 8a2 2 0 0 0 0 4v4h18v-4a2 2 0 0 0 0-4V4H3z"/><path d="M14 4v16" stroke-dasharray="2 2"/>',
    "activity": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "shield": '<path d="M12 3 4.5 6v5.5c0 4.5 3.2 8.2 7.5 9.5 4.3-1.3 7.5-5 7.5-9.5V6z"/>',
    "logout": '<path d="M9 21H5.5A1.5 1.5 0 0 1 4 19.5v-15A1.5 1.5 0 0 1 5.5 3H9"/><path d="M16 17l5-5-5-5M21 12H9"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 0 1 5 .5c0 2-2.5 2-2.5 4"/><path d="M12 17.5v.5"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "chart": '<path d="M4 20V4M4 20h16"/><path d="m8 16 4-5 3 3 5-6"/>',
    "list": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.5" cy="6.5" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="17.5" r="1"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    "play": '<path d="M7 5v14l12-7z"/>',
    "sparkles": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><path d="m6.5 6.5 2 2M15.5 15.5l2 2M17.5 6.5l-2 2M8.5 15.5l-2 2"/>',
    "message": '<path d="M4 5h16v11H9l-5 4z"/>',
    "thumb_up": '<path d="M7 11v9H4v-9zM7 11l4-7.5c1.7 0 2.5 1.2 2.4 3L13 9h5.5a2 2 0 0 1 2 2.3l-1.4 6.5A2 2 0 0 1 17.1 20H7"/>',
    "thumb_down": '<path d="M7 13V4H4v9zM7 13l4 7.5c1.7 0 2.5-1.2 2.4-3L13 15h5.5a2 2 0 0 0 2-2.3l-1.4-6.5A2 2 0 0 0 17.1 4H7"/>',
    "bookmark": '<path d="M6 3.5h12V21l-6-4.5L6 21z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.5M12 19v2.5M4.2 4.2l1.8 1.8M18 18l1.8 1.8M2.5 12H5M19 12h2.5M4.2 19.8 6 18M18 6l1.8-1.8"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.7 5.6 3.7 9s-1.2 6.4-3.7 9c-2.5-2.6-3.7-5.6-3.7-9S9.5 5.6 12 3z"/>',
    "server": '<rect x="3.5" y="3.5" width="17" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="17" height="7" rx="1.5"/><path d="M7 7h.01M7 17h.01"/>',
    "box": '<path d="m12 3 8.5 4.5v9L12 21l-8.5-4.5v-9z"/><path d="m3.5 7.5 8.5 4.5 8.5-4.5M12 12v9"/>',
    "tools": '<path d="M14.5 6.5a4 4 0 0 0 5 5L12 19l-3-3 7.5-7.5a4 4 0 0 0 0 .01"/><path d="M5 3.5 8.5 7 7 8.5 3.5 5z"/>',
    "filter": '<path d="M3.5 5h17l-6.5 8v6l-4-2v-4z"/>',
    "inbox": '<path d="M3 13.5 6 4.5h12l3 9V19a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 19z"/><path d="M3 13.5h5l1 2.5h6l1-2.5h5"/>',
    "flag": '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "arrow_up_right": '<path d="M7 17 17 7M9 7h8v8"/>',
    "zap": '<path d="M13 2.5 4.5 13.5H12L11 21.5l8.5-11H12z"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4M6 12h3l1.5-3 2 5 1.5-2H18"/>',
    "palette": '<path d="M12 3a9 9 0 0 0 0 18c1.2 0 1.9-.8 1.9-1.9 0-.5-.2-1-.5-1.3-.3-.3-.5-.7-.5-1.2 0-1 .8-1.7 1.8-1.7H17a4 4 0 0 0 4-4C21 6.6 17 3 12 3z"/><circle cx="7.5" cy="10.5" r="1"/><circle cx="11" cy="7" r="1"/><circle cx="15.5" cy="8" r="1"/>',
    "headset": '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="13" width="4" height="6" rx="1.5"/><rect x="17" y="13" width="4" height="6" rx="1.5"/><path d="M19 19c0 1.5-2 2.5-5 2.5"/>',
    "bot": '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 8V4.5M9 13h.01M15 13h.01M9 17h6"/>',
    "wrench": '<path d="M14.5 6.5a4 4 0 0 0 5 5L12 19l-3-3 7.5-7.5"/>',
    "dot": '<circle cx="12" cy="12" r="5" fill="currentColor" stroke="none"/>',
}

# Brand mark: rounded tile with a book and a magnifier. Uses the accent colour.
_LOGO = (
    '<rect x="2" y="2" width="20" height="20" rx="6" fill="currentColor" opacity="0.12" stroke="none"/>'
    '<path d="M6.5 6.5h6.2a2 2 0 0 1 2 2v9.2a1.6 1.6 0 0 0-1.6-1.6H6.5z"/>'
    '<path d="M17.5 6.5v9.2" />'
    '<circle cx="15.8" cy="15.2" r="2"/><path d="m17.2 16.6 1.8 1.8"/>'
)

# Microsoft mark (four coloured squares) for the SSO button, drawn with fixed brand colours.
_MICROSOFT = (
    '<rect x="2" y="2" width="9" height="9" fill="#F25022"/>'
    '<rect x="13" y="2" width="9" height="9" fill="#7FBA00"/>'
    '<rect x="2" y="13" width="9" height="9" fill="#00A4EF"/>'
    '<rect x="13" y="13" width="9" height="9" fill="#FFB900"/>'
)

NAMES = tuple(sorted(_PATHS))


def svg(name: str, *, size: int = 18, color: str | None = None, css_class: str = "jsl-icon") -> str:
    """Return an inline SVG for ``name``. Unknown names return an empty string."""
    if name == "logo":
        body = _LOGO
    elif name == "microsoft":
        return (
            f'<svg class="{escape(css_class)}" width="{int(size)}" height="{int(size)}" '
            'viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + _MICROSOFT + "</svg>"
        )
    else:
        body = _PATHS.get(name)
    if body is None:
        return ""
    style = f' style="color:{escape(color)}"' if color else ""
    return (
        f'<svg class="{escape(css_class)}" width="{int(size)}" height="{int(size)}" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true" focusable="false"{style}>{body}</svg>'
    )


def status_dot(color: str, *, size: int = 10) -> str:
    """Filled coloured dot for health and due-date status. Colour must be a CSS colour value."""
    return (
        f'<svg class="jsl-status-dot" width="{int(size)}" height="{int(size)}" viewBox="0 0 24 24" '
        f'aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="10" fill="{escape(color)}"/></svg>'
    )


# Common emoji that may already be stored in project icon fields -> icon names.
LEGACY_EMOJI_TO_ICON = {
    "📁": "folder", "📂": "folder", "🗂️": "folder", "📘": "book", "📖": "book", "📚": "book",
    "🛠️": "tools", "🛠": "tools", "🔧": "wrench", "👥": "users", "🛡️": "shield", "🔐": "lock",
    "🎫": "ticket", "📊": "chart", "🌐": "globe", "📧": "mail", "✉️": "mail", "🖥️": "monitor",
    "☎️": "headset", "📦": "box", "🏷️": "tag", "⭐": "star", "💬": "message",
}


def icon_name_for(value: str | None, default: str = "folder") -> str:
    """Map a stored project icon (icon name or legacy emoji) to an icon name."""
    raw = (value or "").strip()
    if raw in _PATHS:
        return raw
    return LEGACY_EMOJI_TO_ICON.get(raw, default)
