import os
import sys

import accounts
import db
import seed
import staff_accounts
import ticket_store
import tools
from conftest import ROOT, click, submit, texts


def test_seed_twice_does_no_harm(monkeypatch, capsys):
    monkeypatch.setattr(tools, "DATA", ROOT / "backend" / "data")
    seed.main()
    counts = [len(db.load(t)) for t in ("orders", "tickets", "customers", "staff")]
    ticket_store.withdraw_consent("nobody@example.test")
    seed.main()
    assert [len(db.load(t)) for t in ("orders", "tickets", "customers", "staff")] == counts
    assert counts[2] == counts[3] == 1 and counts[0] >= 2
    assert all(t["ai_consent"] is False for t in ticket_store.load_tickets())
    assert len(tools.find_orders(seed.CUSTOMER[0])) >= 2
    assert staff_accounts.password_ok(seed.STAFF[0], seed.STAFF[2])
    assert accounts.password_ok(seed.CUSTOMER[0], seed.CUSTOMER[2])
    assert "local testing only" in capsys.readouterr().out


def test_seed_customer_skips_code_only_when_allowed(page, sent, monkeypatch):
    seed.main()
    email, _, password = seed.CUSTOMER
    at = page()
    submit(at, "login_form", email=email, password=password, browser="a" * 44)
    assert "Enter your code" in texts(at) and len(sent) == 1
    monkeypatch.setenv("ALLOW_SEED_LOGIN", "true")
    at = page()
    submit(at, "login_form", email=email, password=password, browser="b" * 44)
    assert "My Orders" in texts(at) and len(sent) == 1
    at = page()
    submit(at, "login_form", email=email, password="wrong-password", browser="c" * 44)
    assert "who" not in at.session_state


def test_other_customers_still_need_a_code(page, sent, monkeypatch):
    monkeypatch.setenv("ALLOW_SEED_LOGIN", "true")
    from conftest import add_account

    add_account()
    at = page()
    submit(at, "login_form", email="ann@example.test", password="longpass1", browser="a" * 44)
    assert "Enter your code" in texts(at)
