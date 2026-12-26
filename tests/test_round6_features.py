"""Round 6 (playbooks) was removed from the dialog. This keeps the module from coming back by accident."""

from pathlib import Path


def test_playbook_module_and_dialog_panel_are_gone():
    root = Path(__file__).resolve().parents[1]
    assert not (root / "services" / "playbooks.py").exists()
    src = (root / "views" / "jira_action_dialog.py").read_text(encoding="utf-8")
    assert "playbook" not in src.lower()
