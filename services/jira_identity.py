"""Identity handling for Jira Server/DC (username) and Jira Cloud (accountId)."""

from __future__ import annotations

import re

from config import JIRA_PRODUCT

IS_CLOUD = (JIRA_PRODUCT or "").strip().lower() == "cloud"

_NAME_RE = re.compile(r"^[A-Za-z0-9._@\-]{1,64}$")
_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9:_\-]{1,128}$")


def make_identity(raw: dict | None) -> dict:
    """Normalise a Jira user from search results, issue fields or typed input."""
    raw = raw or {}
    name = str(raw.get("name") or raw.get("username") or "").strip()
    account = str(raw.get("accountId") or raw.get("account_id") or "").strip()
    display = str(raw.get("displayName") or raw.get("display_name") or name or account).strip()
    return {
        "display": display[:120],
        "name": name if _NAME_RE.match(name) else "",
        "account_id": account if _ACCOUNT_RE.match(account) else "",
        "email": str(raw.get("emailAddress") or "")[:254],
    }


def identity_ref(ident: dict, cloud: bool = IS_CLOUD) -> str:
    """The identifier this Jira accepts: accountId on Cloud, username on Server/DC."""
    return ident.get("account_id", "") if cloud else ident.get("name", "")


def identity_payload(ident: dict, cloud: bool = IS_CLOUD) -> dict:
    """Shape for user-typed fields: {'accountId': ...} on Cloud, {'name': ...} on Server/DC."""
    ref = identity_ref(ident, cloud)
    if not ref:
        needed = "accountId" if cloud else "username"
        raise ValueError(f"'{ident.get('display', '?')}' has no {needed} for this Jira")
    return {"accountId": ref} if cloud else {"name": ref}


def mention_token(ident: dict, cloud: bool = IS_CLOUD) -> str:
    """Wire mention. Cloud: [~accountid:ID|Name]. Server/DC: [~username].
    Returns '' when the identity has no usable reference."""
    ref = identity_ref(ident, cloud)
    if not ref:
        return ""
    if cloud:
        name = re.sub(r"[\[\]|]", "", ident.get("display") or "")[:120]
        return f"[~accountid:{ref}|{name}]"
    return f"[~{ref}]"
