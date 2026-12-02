import os
import uuid
from functools import lru_cache

import checkpoints
import deletion
import gmail_tool
import graph as support
import psutil
import ticket_store

BOOT = os.environ.setdefault("RG_BOOT", uuid.uuid4().hex)
RUNNABLE = ("new", "failed")
MANUAL = ("new", "failed", "escalated")


class CaseError(Exception):
    pass


@lru_cache
def _graph(name):
    return support.build_graph()


def graph():
    return _graph(checkpoints.NAME)


def _take(ticket_id, staff_id, statuses, checked=False, needs_ai=False, **values) -> dict:

    def edit(t):
        if t["status"] not in statuses:
            raise CaseError(f"This ticket is now '{t['status']}'. Someone may have taken it.")
        if t.get("check_before_resending") and not checked:
            raise CaseError("Check the sent mailbox before resending, then tick the box.")
        if needs_ai and t.get("ai_consent") is not True:
            raise CaseError("There is no AI consent for this ticket. Handle it manually.")
        before = dict(t)
        t.update(status="processing", handled_by=staff_id, sending=False, server=[os.getpid(), BOOT], **values)
        return before

    return ticket_store.update(ticket_id, edit)


def _set(ticket_id, **values):
    ticket_store.update(ticket_id, lambda t: t.update(values))


def _finish(ticket_id, status, **values):
    def edit(t):
        if status == "pending_approval" and t.get("ai_consent") is not True:
            t.update(status="new", draft="", review_reasons=[], thread_id=None, sending=False)
            return
        if t["category"] != "uncategorised":
            values.pop("category", None)
        t.update(status=status, sending=False, **values)
        if status != "pending_approval":
            t["thread_id"] = None
        if status == "completed":
            t.update(completed_at=ticket_store.now_text(), check_before_resending=False)
            if t.get("account_deleted"):
                ticket_store.scrub(t)

    ticket_store.update(ticket_id, edit)
    ticket_store.purge_cases()
    if status == "completed":
        deletion.tidy()


def _follow(ticket_id, stream, thread):
    sending = False
    try:
        for step in stream:
            risk = step.get("risk_check")
            if risk and not risk["needs_human"]:
                sending = True
                _set(ticket_id, sending=True)
        state = support.case_state(graph(), thread)
        about = {"category": state["category"]}
        if review := support.pending_review(graph(), thread):
            _finish(ticket_id, "pending_approval", draft=review["draft"], review_reasons=review["reasons"], **about)
        elif state["decision"] == "rejected":
            _finish(ticket_id, "escalated", result="rejected", **about)
        elif state["decision"] == "acknowledged":
            _finish(
                ticket_id,
                "escalated",
                result="acknowledged",
                reply=state["final_reply"],
                note="Acknowledgement sent automatically. Please look into the complaint.",
                **about,
            )
        else:
            _finish(ticket_id, "completed", result=state["decision"], reply=state["final_reply"], **about)
    except Exception as error:
        _fail(ticket_id, error, sending)


def _fail(ticket_id, error, sending):
    sure = isinstance(error, gmail_tool.MailError) and not isinstance(error, gmail_tool.MailUnsure)
    stored = next(t for t in ticket_store.load_tickets() if t["ticket_id"] == ticket_id)
    if stored["status"] in ("completed", "escalated"):
        raise error
    sending = sending or stored.get("sending", False)
    _finish(ticket_id, "failed", check_before_resending=bool(sending and not sure))
    reason = str(error) if isinstance(error, gmail_tool.MailError) else type(error).__name__
    raise CaseError(f"NOT COMPLETED: {reason}") from error


def run(ticket_id, staff_id, checked=False):
    thread = support.new_thread_id()
    ticket = _take(ticket_id, staff_id, RUNNABLE, checked, needs_ai=True, thread_id=thread)
    _follow(
        ticket_id,
        support.start_case(graph(), thread, ticket["text"], ticket["email"]),
        thread,
    )


def decide(ticket_id, staff_id, action, text="", note=""):
    ticket = _take(ticket_id, staff_id, ("pending_approval",))
    thread = ticket["thread_id"]
    if support.pending_review(graph(), thread) is None:
        _finish(ticket_id, "failed")
        raise CaseError("The saved approval is missing. Run the agent again or handle it manually.")
    if action != "reject":
        if not text.strip():
            _finish(ticket_id, "pending_approval")
            raise CaseError("The reply is empty.")
        action = "approve" if text.strip() == ticket["draft"].strip() else "edit"
        _set(ticket_id, sending=True, draft=text)
    else:
        _set(ticket_id, note=note)
    answer = {"action": action, "text": text, "note": note}
    _follow(ticket_id, support.resume_case(graph(), thread, answer), thread)


def manual_reply(ticket_id, staff_id, category, text, checked=False):
    if category not in ticket_store.CATEGORIES:
        raise CaseError("Choose a category.")
    if not text.strip():
        raise CaseError("Write a reply first.")
    ticket = _take(ticket_id, staff_id, MANUAL, checked, category=category, draft=text)
    _set(ticket_id, sending=True)
    try:
        gmail_tool.send_email(ticket["email"], "Your support request", text.strip())
    except Exception as error:
        _fail(ticket_id, error, True)
    _finish(ticket_id, "completed", result="manual", reply=text.strip())


def manual_escalate(ticket_id, staff_id, category, note=""):
    if category not in ticket_store.CATEGORIES:
        raise CaseError("Choose a category.")
    _take(ticket_id, staff_id, ("new", "failed"), checked=True, category=category, note=note)
    _finish(ticket_id, "escalated", result="rejected")


def _server_stopped(t) -> bool:
    pid, boot = t.get("server") or [0, ""]
    if pid == os.getpid():
        return boot != BOOT
    return pid <= 0 or not psutil.pid_exists(pid)


def recover() -> None:
    ticket_store.migrate()
    for t in ticket_store.load_tickets():
        if t["status"] == "processing" and _server_stopped(t):

            def edit(t):
                if t["status"] == "processing" and _server_stopped(t):
                    t.update(
                        status="failed", check_before_resending=t.get("sending", False), sending=False, thread_id=None
                    )

            ticket_store.update(t["ticket_id"], edit)
    ticket_store.purge_cases()
