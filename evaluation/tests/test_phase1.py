import accounts
import auth
import pytest
from conftest import add_account


def test_bad_email_rejected_on_server():
    for bad in ("", "x", "a@b", "a@b.com,c@d.com", "a@b.com\nBcc: c@d.com"):
        with pytest.raises(auth.LoginError):
            accounts.prepare("Ann", bad, "longpass1", "longpass1", True)


def test_short_password_rejected_on_server():
    with pytest.raises(auth.LoginError):
        accounts.prepare("Ann", "a@example.test", "1234567", "1234567", True)
    accounts.prepare("Ann", "a@example.test", "12345678", "12345678", True)
    add_account("b@example.test", "short")
    with pytest.raises(auth.LoginError):
        accounts.change_password("b@example.test", "1234567", "1234567")
    accounts.change_password("b@example.test", "12345678", "12345678")
    assert accounts.password_ok("b@example.test", "12345678")


def test_existing_email_exact_message(sent):
    add_account()
    with pytest.raises(accounts.EmailExists) as error:
        accounts.prepare("Ann", "ANN@example.test", "longpass1", "longpass1", True)
    assert str(error.value) == "email existed in the system. Please Log in."
    assert sent == []


def test_signup_checks_limited(clock):
    limiter = auth.Limiter(3, 5, clock)
    for _ in range(3):
        limiter.use("browser", None)
    with pytest.raises(auth.LoginError):
        limiter.use("browser")
    limiter.use("other"), limiter.use("other")
    with pytest.raises(auth.LoginError):
        limiter.use("third")
    clock.t += 3600
    limiter.use("browser")


def test_three_wrong_passwords(clock):
    guard = accounts.SignInGuard(clock)
    for _ in range(3):
        assert not guard.attempt("a", lambda: False)
    with pytest.raises(auth.LoginError):
        guard.attempt("a", lambda: True)
    clock.t += 60
    assert guard.attempt("a", lambda: True)
