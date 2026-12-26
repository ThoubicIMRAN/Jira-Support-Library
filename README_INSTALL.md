# Jira Support Library — feature pack (for 2.6.3)

Drop-in files developed against the 2.6.2 codebase.

## Features in this pack

1. **Rich-text editor** (optional) for template fields and resolution notes  
   - Uses `streamlit-lexical-extended` when installed; falls back to `st.text_area`.
2. **Mandatory custom fields** from Jira editmeta in the action dialog  
   - Type-aware widgets; Post blocked until required fields are filled.
3. **Action items / subtasks** listed from the loaded ticket.
4. **Field updates as a retry-safe post step** before transitions.
5. **Service support**: `load_issue` returns `subtasks`, `required_fields`, `custom_fields`;  
   `update_issue_fields`; client `get_edit_meta` / `update_issue`.

## Install

From the repository root:

```bash
# Backup first
cp services/jira_client.py services/jira_client.py.bak
cp services/jira_service.py services/jira_service.py.bak
cp services/jira_post_flow.py services/jira_post_flow.py.bak
cp views/jira_action_dialog.py views/jira_action_dialog.py.bak
cp tests/test_jira_post_flow.py tests/test_jira_post_flow.py.bak
cp requirements.txt requirements.txt.bak

# Copy pack files
cp pack/services/jira_client.py services/
cp pack/services/jira_service.py services/
cp pack/services/jira_post_flow.py services/
cp pack/views/jira_action_dialog.py views/
cp pack/tests/test_jira_post_flow.py tests/
cp pack/requirements.txt requirements.txt   # or merge the new line only

pip install -r requirements.txt
python -m pytest tests/test_jira_post_flow.py tests/test_transition_chains.py tests/test_jira_dialog_helpers.py -q
```

## requirements.txt delta

```
# Optional rich-text editor for the Jira action dialog (falls back to text_area)
streamlit-lexical-extended>=0.3
```

## Version bump (your step)

When ready to ship 2.6.3:

- `config.py` → `APP_VERSION = "2.6.3"`
- `docs/releases.json` — add 2.6.3 entry
- `CHANGELOG.md` — document the features above

Sidebar icon rail is assumed already present in your tree; this pack does not touch layout/sidebar CSS.
