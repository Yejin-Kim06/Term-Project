import pytest
from pacs_db import AuthClient, AuthError


def test_sign_in_success_and_error_messages():
    ok = AuthClient("key", post=lambda url, body: {"localId": "u1", "email": body["email"]})
    assert ok.sign_in(" a@test.com ", "pw") == {"uid": "u1", "email": "a@test.com"}
    bad = AuthClient("key", post=lambda url, body: {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}})
    with pytest.raises(AuthError, match="확인"):
        bad.sign_in("a@test.com", "x")
    unknown = AuthClient("key", post=lambda url, body: {"error": {"message": "SOMETHING_NEW : detail"}})
    with pytest.raises(AuthError, match="SOMETHING_NEW"):
        unknown.sign_in("a@test.com", "x")


def test_missing_api_key():
    with pytest.raises(AuthError):
        AuthClient("")
