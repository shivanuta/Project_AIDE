
import pytest

from app.auth.security import (
    hash_token,
    verify_token_hash,
    generate_session_token,
    generate_csrf_token,
)


def test_valid_token_hash_verification():
    token = generate_session_token()
    token_hash = hash_token(token)

    assert verify_token_hash(token, token_hash) is True


def test_invalid_token_is_rejected():
    token = generate_session_token()
    token_hash = hash_token(token)

    assert verify_token_hash(
        "different-token",
        token_hash,
    ) is False


@pytest.mark.parametrize(
    "invalid_token",
    [
        "",
        None,
        123,
        [],
        {},
        False,
    ],
)
def test_invalid_token_inputs_are_rejected(invalid_token):
    assert verify_token_hash(
        invalid_token,
        "valid-looking-hash",
    ) is False


@pytest.mark.parametrize(
    "invalid_hash",
    [
        "",
        None,
        123,
        [],
        {},
        False,
    ],
)
def test_invalid_expected_hash_inputs_are_rejected(invalid_hash):
    assert verify_token_hash(
        "valid-token",
        invalid_hash,
    ) is False


def test_mismatched_hash_is_rejected():
    token = generate_session_token()

    assert verify_token_hash(
        token,
        "0" * 64,
    ) is False


def test_csrf_token_generation():
    token = generate_csrf_token()

    assert isinstance(token, str)
    assert len(token) >= 32


def test_session_tokens_are_unique():
    token_one = generate_session_token()
    token_two = generate_session_token()

    assert token_one != token_two


def test_csrf_tokens_are_unique():
    token_one = generate_csrf_token()
    token_two = generate_csrf_token()

    assert token_one != token_two