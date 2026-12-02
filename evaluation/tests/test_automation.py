import json
import os
import subprocess
import sys
from collections import Counter

import automation
import cases
import db
import chat
import customer_pages
import pytest
import staff_accounts
import ticket_store
import tools
from conftest import ROOT, add_account, add_orders, enter_code, click, submit, texts

EMAIL = "ann@example.test"
ORDER = {"order_id": "RG-1", "item": "Webcam", "amount_rm": 65.0, "status": "delivered", "ordered_days_ago": 5,
         "delivered_days_ago": 2, "customer_name": "Ann Tan", "customer_email": EMAIL}


@pytest.fixture
def setup(page, ai):
    add_account()
    add_orders(("RG-1", EMAIL, "delivered"))


def new(text="My parcel RG-1 is not here but the status says delivered", category="shipping"):
    return ticket_store.add_ticket("Title", EMAIL, text, category)["ticket_id"]


def ticket(i):
    return next(t for t in ticket_store.load_tickets() if t["ticket_id"] == i)


def say(text):
    return chat.reply([{"role": "user", "content": text}], ORDER, "s", EMAIL)


def test_unimportant_is_answered_in_chat(setup, ai, sent):
    ai.triage["important"] = False
    assert say("what colours are there? me@private.test") == "AI answer."
    assert ticket_store.load_tickets() == [] and sent == [] and not any("@" in p for p in ai.prompts)


@pytest.mark.parametrize("change", [dict(important=True), dict(category="refund"), dict(category="product_issue"),
                                    dict(refund_requested=True), dict(sentiment="angry"),
                                    dict(needs_investigation=True)])
def test_important_becomes_ticket(setup, ai, sent, change):
    ai.triage.update(important=False)
    ai.triage.update(change)
    answer = say("please help")
    t = ticket_store.load_tickets()[0]
    assert t["ticket_id"] in answer and t["text"] == "Order RG-1: please help" and t["ai_consent"] is True
    assert t["category"] == ai.triage["category"] and t["status"] == "new" and sent == []


def test_legal_words_in_chat_go_to_a_person(setup, ai, sent):
    ai.triage["important"] = False
    say("I will call my lawyer")
    automation.run_waiting()
    assert ticket_store.load_tickets()[0]["status"] == "pending_approval" and sent == []


def test_triage_failure_in_chat_is_not_answered_there(setup, ai, sent):
    ai.triage.pop("category")
    say("hello")
    automation.run_waiting()
    t = ticket_store.load_tickets()[0]
    assert t["status"] == "pending_approval" and "Triage failed" in t["review_reasons"]


def test_chat_page(setup, page, ai, sent):
    at = page()
    submit(at, "login_form", email=EMAIL, password="longpass1", browser="a" * 44)
    enter_code(at, sent)
    click(at, "Chat")
    at.chat_input[0].set_value("it is broken").run()
    assert not at.exception and "I created ticket T-" in texts(at)


def test_acknowledgement_is_sent_even_if_angry_and_urgent(setup, ai, sent):
    ai.triage.update(needs_investigation=True, sentiment="angry", urgency="high")
    i = new()
    automation.run_waiting()
    t = ticket(i)
    assert (t["status"], t["result"]) == ("escalated", "acknowledged") and len(sent) == 1
    assert any("ONLY acknowledges" in p for p in ai.prompts)
    automation.run_waiting()
    assert len(sent) == 1
    cases.manual_reply(i, "S001", "shipping", "We found it")
    assert ticket(i)["status"] == "completed"


@pytest.mark.parametrize("change,text", [
    (dict(refund_requested=True), "refund please for RG-99"),
    (dict(), "my lawyer will write"),
])
def test_refund_and_legal_rules_still_apply(setup, ai, sent, change, text):
    ai.triage.update(needs_investigation=True, **change)
    i = new(text)
    automation.run_waiting()
    assert ticket(i)["status"] == "pending_approval" and sent == []


def test_big_refund_needs_person_small_does_not(setup, ai, sent):
    ai.triage.update(refund_requested=True, category="refund", order_id="RG-1")
    i = new("refund RG-1")
    automation.run_waiting()
    assert ticket(i)["result"] == "auto" and len(sent) == 1
    data = db.load("orders")
    data[0]["amount_rm"] = 749
    db.replace("orders", data)
    j = new("refund RG-1")
    automation.run_waiting()
    assert ticket(j)["status"] == "pending_approval" and len(sent) == 1


def test_draft_with_an_outcome_needs_person(setup, ai, sent):
    ai.triage["needs_investigation"], ai.only_acknowledges = True, False
    i = new()
    automation.run_waiting()
    assert ticket(i)["status"] == "pending_approval" and sent == []


def test_no_consent_is_left_alone_and_failed_is_not_retried(setup, ai, sent, monkeypatch):
    i = new()
    ticket_store.withdraw_consent(EMAIL)
    automation.run_waiting()
    assert ticket(i)["status"] == "new" and ai.prompts == []
    j = new()
    import gmail_tool

    def broken(*a):
        raise gmail_tool.MailUnsure("x")

    monkeypatch.setattr(gmail_tool, "send_email", broken)
    automation.run_waiting()
    n = len(ai.prompts)
    automation.run_waiting()
    assert ticket(j)["status"] == "failed" and len(ai.prompts) == n


def test_customer_category_is_kept(setup, ai, sent):
    i = new(category="other")
    automation.run_waiting()
    assert ticket(i)["category"] == "other" and ticket(i)["status"] == "completed"


@pytest.mark.parametrize("old", [True, False])
def test_only_a_fresh_server_starts_automation(old):
    env = {k: v for k, v in os.environ.items() if k not in ("RG_BOOT", "RG_AUTO")} | ({"RG_BOOT": "x"} if old else {})
    code = ("import dotenv; dotenv.load_dotenv=lambda *a,**k:0\nimport automation as a\n"
            "n=[]; a.cases.recover=lambda: n.append(1); a._loop=lambda: None\na.start(); a.start(); print(len(n))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "backend", env=env, capture_output=True, text=True)
    assert out.stdout.strip() == ("0" if old else "1"), out.stderr


def test_left_panel_lists_every_ticket_by_status(setup, page, ai):
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")
    ids = [new() for _ in range(4)]
    for i, s in zip(ids, ("completed", "failed", "escalated", "new")):
        cases._set(i, status=s, completed_at="x")
    at = page()
    at.selectbox(key="role_choice").set_value("Staff").run()
    submit(at, "staff_form", staff_id="S001", password="staff-pass")
    count = Counter(t["status"] for t in ticket_store.load_tickets())
    labels = [e.label for e in at.sidebar.expander]
    assert not at.exception and len(labels) == 6
    for status in ticket_store.STATUSES:
        assert f"{status.replace('_', ' ').capitalize()} ({count[status]})" in labels
    for i in ids:
        at.sidebar.button(key=f"open_{i}").click().run()
        assert not at.exception and i in texts(at)
