import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "frontend")]
import dotenv

SETTINGS = dotenv.dotenv_values(ROOT / ".env")
dotenv.load_dotenv = lambda *a, **k: False
for name in list(os.environ):
    if name.startswith(("LANGFUSE", "OPENAI", "GMAIL")):
        del os.environ[name]
os.environ.pop("ALLOW_SEED_LOGIN", None)
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or SETTINGS.get("DATABASE_URL") or ""
os.environ["DATABASE_SCHEMA"] = "riverside_test"
if not os.environ["DATABASE_URL"]:
    pytest.exit("Set DATABASE_URL in .env (or TEST_DATABASE_URL). Tests use the schema riverside_test.")

import accounts
import auth
import gmail_tool
import staff_accounts
import ticket_store
import cases
import checkpoints
import db
import graph
import tools


@pytest.fixture(autouse=True)
def sent(tmp_path, monkeypatch):
    box = []
    monkeypatch.setattr(gmail_tool, "send_email", lambda *a: box.append(a) or "Fake e-mail sent.")
    db.clear_all()
    checkpoints._savers.clear()
    cases._graph.cache_clear()
    for name in ("products.json", "knowledge_base.md"):
        (tmp_path / name).write_text((ROOT / "backend" / "data" / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(tools, "DATA", tmp_path)
    return box


@pytest.fixture
def clock():
    class Clock:
        t = 1_000_000.0

        def __call__(self):
            return self.t

    return Clock()


def add_account(email="ann@example.test", password="longpass1", **extra):
    def edit(data):
        data.append({"name": "Ann", "email": email, "password_hash": accounts.hash_password(password),
                     "created_at": 1, "last_reset_request": None, "reset": None,
                     "ai_consent": {"at": 1, "version": __import__("privacy").NOTICE_VERSION}, **extra})

    accounts._change(edit)
    return email


@pytest.fixture
def page(monkeypatch):
    import secure_form
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    accounts.GUARD, accounts.SESSIONS = accounts.SignInGuard(), accounts.Sessions()
    auth.CODES = auth.CodeStore()
    accounts.SIGNUP_CHECKS = auth.Limiter(10, 100)
    import guest

    guest.AI_MESSAGES, guest.CODES = auth.Limiter(20, 200), auth.CodeStore()
    guest.CODE_REQUESTS, guest.CODE_TRIES = auth.Limiter(5, 30), auth.Limiter(25, 500)
    real_start = guest.start
    monkeypatch.setattr(guest, "start", lambda *a, **k: real_start(*a, **k, background=False))
    import automation
    import chat
    import customer_pages

    monkeypatch.setattr(automation, "start", lambda: None)
    chat.CHAT_TICKETS, customer_pages.TICKETS = auth.Limiter(5, 100), auth.Limiter(10, 200)
    forms = {}
    monkeypatch.setattr(secure_form, "show", lambda key, *a: forms.pop(key, None))
    real = st.components.v2.component
    monkeypatch.setattr(st.components.v2, "component", lambda *a, **k: lambda **kw: None)

    def open_page(file="main.py"):
        at = AppTest.from_file(str(ROOT / "frontend" / file), default_timeout=20)
        at.forms = forms
        return at.run()

    yield open_page
    st.components.v2.component = real


def click(at, label):
    next(b for b in at.button if b.label == label).click()
    return at.run()


def submit(at, form, **values):
    if form == "signup_form" and at.session_state["home_tab"] != "Create account":
        at.session_state["home_tab"] = "Create account"
        at.run()
    at.forms[form] = values
    return at.run()


def texts(at):
    kinds = ("title", "text", "markdown", "error", "info", "success", "warning", "caption", "subheader")
    return " | ".join(str(e.value) for k in kinds for e in getattr(at, k))


def last_code(sent):
    import re

    return re.search(r"\b\d{6}\b", sent[-1][2]).group()


def enter_code(at, sent):
    at.text_input(key="code_input").set_value(last_code(sent))
    return click(at, "Verify")


class FakeAI:

    def __init__(self):
        self.prompts, self.reply = [], "AI answer."
        self.triage = dict(category="shipping", urgency="low", sentiment="neutral", order_id=None,
                           refund_requested=False, summary="asks",
                           important=True, needs_investigation=False, not_received=False)
        self.only_acknowledges = True

    def with_structured_output(self, kind):
        return type("T", (), {"invoke": lambda _, m, **k: self.prompts.append(str(m)) or (
            kind(acknowledgement_only=self.only_acknowledges) if kind is graph.DraftCheck else kind(**self.triage))})()

    def invoke(self, messages, config=None):
        self.prompts.append(str(messages))
        return type("R", (), {"content": self.reply, "text": self.reply})()


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(graph, "get_llm", lambda: fake)
    return fake


def add_orders(*rows):
    data = [{"order_id": i, "customer_name": "Ann Tan", "customer_email": e, "item": "Webcam", "amount_rm": 65.0,
             "status": s, "ordered_days_ago": 5, "delivered_days_ago": 2 if s == "delivered" else None}
            for i, e, s in rows]
    db.replace("orders", data)
