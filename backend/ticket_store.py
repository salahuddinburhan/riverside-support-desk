import uuid
from datetime import datetime, timezone
from pathlib import Path

import accounts
import checkpoints
import db

TABLE = "tickets"
STATUSES = ("new", "processing", "pending_approval", "completed", "escalated", "failed")
CATEGORIES = ("shipping", "refund", "product_issue", "account", "legal", "other")
CATEGORY_LABELS = {
    "shipping": "Shipping",
    "refund": "Refund or return",
    "product_issue": "Product issue",
    "account": "Account",
    "legal": "Legal",
    "other": "Others",
    "uncategorised": "Uncategorised",
}
OPEN = ("new", "processing", "pending_approval", "escalated", "failed")


def now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_tickets() -> list[dict]:
    return db.load(TABLE)


def _blank() -> dict:
    return {
        "ticket_id": "T-" + uuid.uuid4().hex[:8].upper(),
        "status": "new",
        "category": "uncategorised",
        "handled_by": None,
        "created_at": None,
        "updated_at": None,
        "completed_at": None,
        "draft": "",
        "review_reasons": [],
        "thread_id": None,
        "result": None,
        "ai_consent": False,
    }


def migrate() -> None:

    def edit(data):
        for t in data:
            for key, value in _blank().items():
                t.setdefault(key, value)

    if any(key not in t for t in load_tickets() for key in _blank()):
        db.change(TABLE, edit)


def update(ticket_id: str, edit):

    def edit_all(data):
        ticket = next(t for t in data if t.get("ticket_id") == ticket_id)
        result = edit(ticket)
        ticket["updated_at"] = now_text()
        return result

    return db.change(TABLE, edit_all)


def purge_cases() -> None:
    checkpoints.purge({t.get("thread_id") for t in load_tickets()})


def add_ticket(title: str, email: str, text: str, category: str) -> dict:
    title, text = title.strip(), text.strip()
    if not title or not text:
        raise ValueError("Please fill in the title and the message.")
    if category not in CATEGORIES:
        raise ValueError("Please choose a category. If none fits, choose Others.")
    account = accounts.get(email)
    consent = account["ai_consent"] if accounts.has_consent(account) else None
    ticket = {
        **_blank(),
        "title": title,
        "email": email,
        "text": text,
        "category": category,
        "ai_consent": bool(consent),
        "notice_version": consent["version"] if consent else None,
        "created_at": now_text(),
    }
    db.change(TABLE, lambda data: data.append(ticket))
    return ticket


def withdraw_consent(email: str) -> None:

    def edit(data):
        for t in data:
            if t.get("email", "").lower() == email and t.get("status", "new") in OPEN:
                t["ai_consent"] = False
                if t.get("status") == "pending_approval":
                    t.update(status="new", review_reasons=[], thread_id=None)
                if t.get("status") != "processing":
                    t["draft"] = ""

    db.change(TABLE, edit)
    purge_cases()


KEPT = ("ticket_id", "status", "category", "handled_by", "created_at", "updated_at", "completed_at", "result")


def scrub(ticket: dict) -> None:
    kept = {k: ticket.get(k) for k in KEPT}
    ticket.clear()
    ticket.update(kept, title="(removed)", email="", text="", ai_consent=False, account_deleted=True)


def account_deleted(email: str) -> None:

    def edit(data):
        for t in data:
            if t.get("email", "").lower() == email:
                t["account_deleted"] = True
                if t.get("status", "new") not in OPEN:
                    scrub(t)

    withdraw_consent(email)
    db.change(TABLE, edit)
