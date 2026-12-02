import json

import accounts
import db
import pytest
import ticket_store
import tools
import deletion
from conftest import add_account, add_orders, click, enter_code, submit, texts

A = "a" * 44
EMAIL = "ann@example.test"


@pytest.fixture
def data():
    add_account()
    add_orders(("RG-1", EMAIL, "delivered"), ("RG-2", EMAIL, "shipped"), ("RG-3", "bob@example.test", "delivered"))


def orders():
    return {o["order_id"]: o for o in db.load("orders")}


def test_page_wrong_then_right_password(page, sent, data):
    other = page()
    at = page()
    for p in (at, other):
        submit(p, "login_form", email=EMAIL, password="longpass1", browser=A)
        if "Enter your code" in texts(p):
            enter_code(p, sent)
    click(at, "Profile")
    click(at, "Delete my account")
    assert "cannot be undone" in texts(at)
    submit(at, "delete_form", password="wrong")
    assert accounts.get(EMAIL) and "was not deleted" in texts(at)
    submit(at, "delete_form", password="longpass1")
    assert accounts.get(EMAIL) is None and "Your account was deleted" in texts(at)
    other.run()
    assert "who" not in other.session_state


def test_three_tries(page, data):
    for _ in range(3):
        with pytest.raises(Exception, match="wrong"):
            deletion.delete_account(EMAIL, "x")
    with pytest.raises(Exception, match="Too many"):
        deletion.delete_account(EMAIL, "longpass1")
    assert accounts.get(EMAIL)


def test_orders_and_tickets(page, data):
    closed = dict(ticket_id="T-1", title="My title", email=EMAIL, text="secret", ai_consent=True, status="completed",
                  category="refund", reply="Hi Ann", draft="Hi Ann", handled_by="S001", result="approved")
    db.replace("tickets", [closed])
    deletion.delete_account(EMAIL, "longpass1")
    o = orders()
    assert o["RG-1"]["customer_email"].startswith("deleted-") and o["RG-1"]["customer_name"] == "Deleted"
    assert o["RG-2"]["customer_email"] == EMAIL
    assert o["RG-3"]["customer_email"] == "bob@example.test"
    text = json.dumps(db.load("tickets"))
    assert EMAIL not in text and "secret" not in text and "Ann" not in text and "My title" not in text
    assert ticket_store.load_tickets()[0]["category"] == "refund"
    add_account()
    assert tools.find_orders(EMAIL) == [] and tools.find_order("RG-2", EMAIL) is None


def test_open_ticket_keeps_details_until_finished(page, data):
    ticket_store.add_ticket("t", EMAIL, "help", "other")
    deletion.delete_account(EMAIL, "longpass1")
    ticket = ticket_store.load_tickets()[0]
    assert ticket["email"] == EMAIL and ticket["ai_consent"] is False
    assert orders()["RG-1"]["customer_email"] == EMAIL
