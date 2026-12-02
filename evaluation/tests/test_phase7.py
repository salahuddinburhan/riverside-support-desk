import json
import threading
import time
from collections import Counter

import accounts
import cases
import checkpoints
import deletion
import gmail_tool
import db
import pytest
import staff_accounts
import ticket_store
import tools
from conftest import add_account, add_orders, click, submit, texts

EMAIL = "ann@example.test"


@pytest.fixture
def setup(page, ai):
    add_account()
    add_orders(("RG-1", EMAIL, "delivered"))
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")


def ticket(i):
    return next(t for t in ticket_store.load_tickets() if t["ticket_id"] == i)


def new(text="Where is RG-1? mail me at me@private.test"):
    return ticket_store.add_ticket("Title", EMAIL, text, "shipping")["ticket_id"]


def risky(ai):
    ai.triage["sentiment"] = "angry"
    i = new()
    cases.run(i, "S001")
    assert ticket(i)["status"] == "pending_approval"
    return i


def restart(monkeypatch):
    checkpoints._savers.clear()
    cases._graph.cache_clear()
    monkeypatch.setattr(cases, "BOOT", "another-run")
    cases.recover()


def test_safe_case_is_sent_once(setup, ai, sent, monkeypatch):
    i, flags = new(), []
    monkeypatch.setattr(gmail_tool, "send_email",
                        lambda *a: flags.append(ticket(i)["sending"]) or sent.append(a) or "ok")
    cases.run(i, "S001")
    t = ticket(i)
    assert (t["status"], t["result"], t["category"], t["handled_by"]) == ("completed", "auto", "shipping", "S001")
    assert flags == [True] and t["completed_at"]
    assert not any("@" in p for p in ai.prompts)
    with pytest.raises(cases.CaseError):
        cases.run(i, "S001")
    assert len(sent) == 1 and not checkpoints.saver().storage


def test_approval_survives_restart(setup, ai, sent, monkeypatch):
    i = risky(ai)
    assert sent == []
    restart(monkeypatch)
    assert ticket(i)["status"] == "pending_approval"
    cases.decide(i, "S002", "approve", "Edited text")
    t = ticket(i)
    assert (t["status"], t["result"], t["handled_by"]) == ("completed", "edited", "S002")
    assert sent[0][0] == EMAIL and sent[0][2] == "Edited text"


def test_two_staff_one_email(setup, ai, sent, monkeypatch):
    i, errors = risky(ai), []
    monkeypatch.setattr(gmail_tool, "send_email", lambda *a: time.sleep(0.3) or sent.append(a) or "ok")

    def go(who):
        try:
            cases.decide(i, who, "approve", "AI answer.")
        except cases.CaseError as e:
            errors.append(e)

    threads = [threading.Thread(target=go, args=(w,)) for w in ("S001", "S002")]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(sent) == 1 and len(errors) == 1 and ticket(i)["status"] == "completed"


def test_reject_is_escalated(setup, ai, sent):
    i = risky(ai)
    cases.decide(i, "S001", "reject", note="call them")
    assert ticket(i)["status"] == "escalated" and ticket(i)["note"] == "call them" and sent == []


@pytest.mark.parametrize("kind,check", [(gmail_tool.MailError, False), (gmail_tool.MailUnsure, True)])
def test_failed_send_is_not_completed(setup, ai, sent, monkeypatch, kind, check):
    i = risky(ai)

    def broken(*a):
        raise kind("no")

    monkeypatch.setattr(gmail_tool, "send_email", broken)
    with pytest.raises(cases.CaseError):
        cases.decide(i, "S001", "approve", "AI answer.")
    assert ticket(i)["status"] == "failed" and ticket(i)["check_before_resending"] is check
    monkeypatch.setattr(gmail_tool, "send_email", lambda *a: sent.append(a) or "ok")
    if check:
        with pytest.raises(cases.CaseError, match="Check"):
            cases.manual_reply(i, "S001", "refund", "Hi")
    cases.manual_reply(i, "S001", "refund", "Hi", checked=True)
    assert len(sent) == 1 and ticket(i)["status"] == "completed"


def test_server_stopped_while_sending(setup, ai, monkeypatch):
    i, j = new(), new()
    for k, sending in ((i, True), (j, False)):
        cases._take(k, "S001", ("new",))
        cases._set(k, sending=sending)
    cases.recover()
    assert ticket(i)["status"] == "processing"
    restart(monkeypatch)
    assert ticket(i)["status"] == ticket(j)["status"] == "failed"
    assert ticket(i)["check_before_resending"] and not ticket(j)["check_before_resending"]


def test_no_consent_never_reaches_ai(setup, ai, sent):
    i = new()
    ticket_store.withdraw_consent(EMAIL)
    with pytest.raises(cases.CaseError, match="consent"):
        cases.run(i, "S001")
    assert ai.prompts == [] and ticket(i)["status"] == "new"
    with pytest.raises(cases.CaseError):
        cases.manual_reply(i, "S001", "uncategorised", "Hi")
    cases.manual_reply(i, "S001", "account", "Hi")
    assert ticket(i)["category"] == "account" and ticket(i)["result"] == "manual"


def test_withdraw_drops_pending_draft_and_saved_case(setup, ai):
    i = risky(ai)
    ticket_store.withdraw_consent(EMAIL)
    assert ticket(i)["status"] == "new" and ticket(i)["draft"] == "" and not checkpoints.saver().storage
    assert EMAIL not in (db.get_text("approvals") or "")


def test_deleted_account_is_cleaned_after_last_ticket(setup, ai, sent):
    i = risky(ai)
    deletion.delete_account(EMAIL, "longpass1")
    assert ticket(i)["email"] == EMAIL
    cases.manual_reply(i, "S001", "other", "Hi Ann")
    assert sent[-1][0] == EMAIL
    everything = json.dumps(db.load("tickets")) + json.dumps(db.load("orders"))
    assert EMAIL not in everything and "Ann" not in everything


def test_staff_page(setup, page, ai, sent):
    p = risky(ai)
    ai.triage["sentiment"] = "neutral"
    cases.run(new(), "S001")
    new()
    at = page()
    at.selectbox(key="role_choice").set_value("Staff").run()
    submit(at, "staff_form", staff_id="S001", password="staff-pass")
    assert not at.exception
    count = Counter(t["status"] for t in ticket_store.load_tickets())
    shown = {m.label: int(m.value) for m in at.metric}
    assert shown == {"New": count["new"], "Pending": count["pending_approval"], "Completed": count["completed"],
                     "My completed": 1, "My pending": 1} and set(count.values()) == {1}
    at.button(key=f"open_{p}").click().run()
    click(at, "Approve & send")
    assert not at.exception and "Done." in texts(at) and len(sent) == 2
    click(at, "Dashboard")
    assert not at.exception and [m.value for m in at.metric][2] == "2"


def test_customer_cannot_do_staff_actions(setup, page, ai):
    import staff_pages

    at = page()
    i = new()
    at.session_state["staff_action"] = ("run", (i,))
    at.run()
    assert ticket(i)["status"] == "new" and ai.prompts == []
    assert staff_pages.allowed("staff") is False
