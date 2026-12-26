"""Keyboard shortcuts for the whole app.

  /            focus the search box (when not typing in a field)
  L            load the ticket in the open Jira dialog (when not typing)
  P            post the open Jira comment (when not typing and Post is enabled)
  Ctrl+Enter   post the open Jira comment or the bulk comment (when Post is enabled)
  Esc          closes dialogs (handled by Streamlit itself)

The script runs in a zero-height component and attaches one listener to the app page. Buttons
are found by their label. A disabled button is never clicked, so a shortcut cannot post a form
that the page has not already validated.
"""

from __future__ import annotations

import streamlit.components.v1 as components

_SCRIPT = """
<script>
(function () {
  var doc = null;
  try { doc = window.parent && window.parent.document; } catch (e) { doc = null; }
  if (!doc || doc.__jslShortcuts) return;
  doc.__jslShortcuts = true;

  function typing(el) {
    return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable);
  }

  function buttons() {
    return Array.prototype.slice.call(doc.querySelectorAll("button"));
  }

  function clickEnabled(labels) {
    var hit = buttons().find(function (b) {
      var text = (b.innerText || "").trim();
      return !b.disabled && labels.some(function (l) { return text.indexOf(l) >= 0; });
    });
    if (hit) { hit.click(); return true; }
    return false;
  }

  // Mark the current navigation item for assistive technology. Streamlit gives the
  // selected item the primary style, so that style is the source of truth.
  function markCurrentPage() {
    var nav = doc.querySelector('[data-testid="stSidebar"]');
    if (!nav) return;
    Array.prototype.forEach.call(nav.querySelectorAll("button"), function (b) {
      if (b.getAttribute("aria-current")) b.removeAttribute("aria-current");
      var isPrimary = b.getAttribute("kind") === "primary" || b.classList.contains("primary");
      if (isPrimary && (b.innerText || "").trim()) b.setAttribute("aria-current", "page");
    });
  }
  var pending = false;
  new MutationObserver(function () {
    if (pending) return;
    pending = true;
    setTimeout(function () { pending = false; markCurrentPage(); }, 120);
  }).observe(doc.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["kind", "class"] });
  markCurrentPage();

  doc.addEventListener("keydown", function (e) {
    var plain = !e.ctrlKey && !e.metaKey && !e.altKey;
    if (e.key === "/" && plain && !typing(doc.activeElement)) {
      var box = doc.querySelector('input[placeholder^="Search"]');
      if (box) { e.preventDefault(); box.focus(); }
      return;
    }
    if (plain && !typing(doc.activeElement) && (e.key === "l" || e.key === "L")) {
      if (clickEnabled(["Load"])) e.preventDefault();
      return;
    }
    if (plain && !typing(doc.activeElement) && (e.key === "p" || e.key === "P")) {
      if (clickEnabled(["Post to Jira", "Post to all"])) e.preventDefault();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      if (clickEnabled(["Post to Jira", "Post to all"])) e.preventDefault();
    }
  }, true);
})();
</script>
"""


def install_shortcuts() -> None:
    """Attach the shortcut listener once per page. Safe to call on every rerun."""
    components.html(_SCRIPT, height=0)
