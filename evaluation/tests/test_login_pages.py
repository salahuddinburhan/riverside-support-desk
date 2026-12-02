import conftest as c
from conftest import add_account, click, enter_code, submit, texts

A, B = "a" * 44, "b" * 44
FILE = "main.py"


def test_code_once_then_not_again(page, sent):
    add_account()
    at = page(FILE)
    submit(at, "login_form", email="ann@example.test", password="longpass1", browser=A)
    assert "Enter your code" in texts(at) and len(sent) == 1
    enter_code(at, sent)
    assert not at.exception and "My Orders" in texts(at)
    click(at, "Log out")
    submit(at, "login_form", email="ann@example.test", password="longpass1", browser=A)
    assert "My Orders" in texts(at) and len(sent) == 1
    other = page(FILE)
    submit(other, "login_form", email="ann@example.test", password="longpass1", browser=B)
    assert "Enter your code" in texts(other)


def test_short_password_must_change(page, sent):
    add_account(password="abc")
    at = page(FILE)
    submit(at, "login_form", email="ann@example.test", password="abc", browser=A)
    enter_code(at, sent)
    assert "Choose a new password" in texts(at)
    submit(at, "short_form", password="abcdefgh", repeat="abcdefgh")
    assert "My Orders" in texts(at)


def test_existing_email_at_signup(page, sent):
    add_account()
    at = page(FILE)
    submit(at, "signup_form", name="X", email="ann@example.test", password="longpass1", repeat="longpass1", consent="on", browser=A)
    assert at.error[0].value == "email existed in the system. Please Log in." and sent == []
    click(at, "Forgot password? Click here to reset password.")
    assert "Forgot password" in texts(at)
