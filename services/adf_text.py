"""Convert Jira comment bodies (Atlassian Document Format or wiki/plain text) to plain text."""

from __future__ import annotations

from typing import Any

_BLOCK = {"paragraph", "heading", "blockquote", "codeBlock", "listItem"}


def adf_to_text(node: Any) -> str:
    """Flatten an ADF node tree to text. Plain strings pass through unchanged."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_to_text(n) for n in node)
    if not isinstance(node, dict):
        return ""
    kind = node.get("type")
    if kind == "text":
        return str(node.get("text") or "")
    if kind == "hardBreak":
        return "\n"
    if kind == "mention":
        return str((node.get("attrs") or {}).get("text") or "@user")
    if kind in ("inlineCard", "media"):
        attrs = node.get("attrs") or {}
        return str(attrs.get("url") or "[attachment]")
    inner = "".join(adf_to_text(c) for c in node.get("content") or [])
    if kind in _BLOCK:
        return inner.strip() + "\n"
    return inner


def comment_text(body: Any) -> str:
    """Plain text for a comment body, collapsing excess blank lines."""
    text = adf_to_text(body).replace("\r\n", "\n").strip()
    out: list[str] = []
    for line in text.split("\n"):
        if line.strip() or (out and out[-1].strip()):
            out.append(line.rstrip())
    return "\n".join(out).strip()
