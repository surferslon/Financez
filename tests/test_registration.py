import pytest

from infra.errors import ValidationError
from domains.configs.services import list_currencies
from domains.users.passwords import hash_password
from domains.users.use_cases.registration import register_without_password
from domains.users.services import list_users, password_hash, set_password


def test_registration_creates_user_with_selected_currency():
    user = register_without_password("carol", "eur")
    assert list_users() == [user]
    assert [(c.name, c.selected) for c in list_currencies(user)] == [("eur", True)]
    assert password_hash(user).startswith("!")


@pytest.mark.parametrize("username, currency", [("", "eur"), ("with space", "eur"), ("a" * 151, "eur"), ("carol", "")])
def test_invalid_registration(username, currency):
    with pytest.raises(ValidationError):
        register_without_password(username, currency)
    assert list_users() == []


def test_username_is_unique():
    register_without_password("carol", "eur")
    with pytest.raises(ValidationError, match="already exists"):
        register_without_password("carol", "usd")


def test_password_hash_is_the_one_of_django():
    # created with Django's PBKDF2PasswordHasher
    expected = "pbkdf2_sha256$1000000$abcDEF123456abcDEF1234$XltITjVVA1EvQ5N0GJyL2VnvsY3XZJLI4BV09qTCiOw="
    assert hash_password("s3cret-ä", salt="abcDEF123456abcDEF1234") == expected

    user = register_without_password("carol", "eur")
    set_password(user, "secret", "secret")
    algorithm, iterations, salt, _ = password_hash(user).split("$")
    assert password_hash(user) == hash_password("secret", salt, int(iterations))


@pytest.mark.parametrize("password, repetition, message", [("", "", "empty"), ("secret", "other", "do not match")])
def test_invalid_password_is_not_saved(password, repetition, message):
    user = register_without_password("carol", "eur")
    before = password_hash(user)
    with pytest.raises(ValidationError, match=message):
        set_password(user, password, repetition)
    assert password_hash(user) == before
