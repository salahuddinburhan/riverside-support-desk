import accounts
import auth
import pytest
import ticket_store
from conftest import add_account, click, enter_code, submit, texts

A = "a" * 44
NEW = dict(name="New", email="new@example.test", password="longpass1", repeat="longpass1", browser=A)


def login(at, sent, email="ann@example.test"):
    submit(at, "login_form", email=email, password="longpass1", browser=A)
    return enter_code(at, sent)


def test_no_tick_no_account_no_code(page, sent):
    at = page()
    submit(at, "signup_form", **NEW)
    assert "AI consent is required" in texts(at) and sent == [] and accounts.get("new@example.test") is None
    with pytest.raises(auth.LoginError):
        accounts.create({"name": "x", "email": "x@example.test", "password_hash": "x"})


def test_signup_saves_consent_and_is_not_asked_again(page, sent):
    at = page()
    submit(at, "signup_form", consent="on", **NEW)
    enter_code(at, sent)
    assert accounts.get("new@example.test")["ai_consent"]["version"] == __import__("privacy").NOTICE_VERSION
    assert "My Orders" in texts(at)
    click(at, "Chat")
    assert "Chat with AI" in texts(at) and not at.checkbox


def test_existing_account_must_answer_once(page, sent):
    add_account(ai_consent=None)
    at = login(page(), sent)
    assert "AI consent" in texts(at) and "My Orders" not in texts(at)
    at.checkbox(key="consent_tick").check().run()
    click(at, "Agree and continue")
    assert "My Orders" in texts(at)
    assert accounts.has_consent(accounts.get("ann@example.test"))


def test_ticket_copies_consent_from_account():
    add_account()
    add_account("no@example.test", ai_consent=None)
    assert ticket_store.add_ticket("t", "ann@example.test", "x", "other")["ai_consent"] is True
    ticket = ticket_store.add_ticket("t", "no@example.test", "x", "other")
    assert ticket["ai_consent"] is False and ticket["notice_version"] is None


def test_ticket_form_and_withdraw(page, sent):
    add_account()
    at = login(page(), sent)
    click(at, "Submit a ticket")
    assert not at.checkbox
    at.text_input[0].set_value("Help")
    at.text_area[0].set_value("My thing")
    click(at, "Submit")
    assert "choose a category" in texts(at) and ticket_store.load_tickets() == []
    at.selectbox[0].set_value("product_issue")
    click(at, "Submit")
    assert ticket_store.load_tickets()[0]["category"] == "product_issue"
    assert ticket_store.load_tickets()[0]["ai_consent"] is True
    click(at, "Back to My Orders")
    click(at, "Profile")
    at.checkbox(key="withdraw_tick").check().run()
    click(at, "Withdraw consent")
    assert "AI consent" in texts(at) and "My Orders" not in texts(at)
    assert ticket_store.load_tickets()[0]["ai_consent"] is False


def test_older_notice_is_asked_again(page, sent):
    add_account(ai_consent={"at": 1, "version": "draft-2"})
    assert ticket_store.add_ticket("t", "ann@example.test", "x", "other")["ai_consent"] is False
    at = login(page(), sent)
    assert "notice has changed" in texts(at) and "My Orders" not in texts(at)
    at.checkbox(key="consent_tick").check().run()
    click(at, "Agree and continue")
    assert "My Orders" in texts(at)
    assert ticket_store.add_ticket("t", "ann@example.test", "x", "other")["ai_consent"] is True
