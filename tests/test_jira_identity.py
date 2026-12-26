import pytest

from services.jira_identity import (
    identity_payload,
    identity_ref,
    make_identity,
    mention_token,
)


def test_jira_identity_supports_cloud_and_server_payloads():
    ident = make_identity(
        {
            "username": "jdoe",
            "accountId": "712020:abc-123",
            "displayName": "Jane Doe",
        }
    )

    assert identity_ref(ident, cloud=True) == "712020:abc-123"
    assert identity_payload(ident, cloud=True) == {"accountId": "712020:abc-123"}
    assert mention_token(ident, cloud=True) == "[~accountid:712020:abc-123|Jane Doe]"
    assert identity_ref(ident, cloud=False) == "jdoe"
    assert identity_payload(ident, cloud=False) == {"name": "jdoe"}
    assert mention_token(ident, cloud=False) == "[~jdoe]"


def test_jira_identity_rejects_missing_server_reference():
    ident = make_identity({"displayName": "Jane Doe"})

    assert identity_ref(ident, cloud=False) == ""
    assert mention_token(ident, cloud=False) == ""
    with pytest.raises(ValueError, match="has no username"):
        identity_payload(ident, cloud=False)
