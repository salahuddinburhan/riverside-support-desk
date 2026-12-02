from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import cases
import staff_accounts
import streamlit as st
import ticket_store
import tools
from common import S, allowed, log_out


@st.cache_resource
def workers():
    cases.recover()
    return ThreadPoolExecutor(4)


def ask(name, *args):
    if allowed("staff"):
        S.staff_action = (name, args)


def do_action():
    name, args = S.pop("staff_action")
    actions = {
        "run": cases.run,
        "decide": cases.decide,
        "reply": cases.manual_reply,
        "escalate": cases.manual_escalate,
    }
    with st.spinner("Working..."):
        try:
            workers().submit(actions[name], args[0], S.staff_id, *args[1:]).result()
            S.staff_done, S.staff_error = "Done.", ""
        except cases.CaseError as error:
            S.staff_done, S.staff_error = "", str(error)
        except Exception as error:
            print(f"Case failed: {type(error).__name__}")
            S.staff_done, S.staff_error = "", "Something went wrong. Check the ticket's status."
    st.rerun()


def head(t):
    st.text(f"From: {t['email'] or '(removed)'}")
    st.text(t["text"])
    for order in tools.staff_orders(t["email"]):
        st.text(tools.describe_order(order))


def dashboard(tickets):
    count = Counter(t["status"] for t in tickets)
    a, b, c = st.columns(3)
    a.metric("New", count["new"], border=True)
    b.metric("Pending", count["pending_approval"], border=True)
    c.metric("Completed", count["completed"], border=True)
    st.caption(f"Processing {count['processing']} · Escalated {count['escalated']} · Failed {count['failed']}")
    mine = Counter(t["status"] for t in tickets if t["handled_by"] == S.staff_id)
    a, b = st.columns(2)
    a.metric("My completed", mine["completed"], border=True)
    b.metric("My pending", mine["pending_approval"], border=True)
    st.subheader("Tickets per category")
    per = Counter(t["category"] for t in tickets)
    st.dataframe([{"category": ticket_store.CATEGORY_LABELS[k], "tickets": n} for k, n in per.most_common()], hide_index=True)


def decide_clicked(ticket_id, thread, action):
    ask("decide", ticket_id, action, S.get(f"edit_{thread}", ""), S.get(f"note_{thread}", ""))


def approval(t):
    thread = t["thread_id"]
    st.warning("A person must decide: " + " | ".join(t["review_reasons"]))
    st.text_area("Draft reply (edit if you need)", value=t["draft"], key=f"edit_{thread}", height=240)
    st.text_input("Note (used when rejecting)", key=f"note_{thread}")
    a, b = st.columns(2)
    for column, text, action in ((a, "Approve & send", "approve"), (b, "Reject & escalate", "reject")):
        column.button(
            text,
            key=f"{action}_{thread}",
            type="primary" if action == "approve" else "secondary",
            on_click=decide_clicked,
            args=(t["ticket_id"], thread, action),
            width="stretch",
        )


def manual_clicked(name, i):
    if name == "reply":
        ask("reply", i, S.get(f"cat_{i}"), S.get(f"reply_{i}", ""), S.get(f"checked_{i}", False))
    elif name == "escalate":
        ask("escalate", i, S.get(f"cat_{i}"))
    else:
        ask("run", i, S.get(f"checked_{i}", False))


def ticket_page(t):
    i = t["ticket_id"]
    st.subheader(t["title"])
    st.caption(
        f"{i} · Status: {name(t['status'])} · Category: {ticket_store.CATEGORY_LABELS[t['category']]} · "
        f"Handled by: {t['handled_by'] or '-'} · AI consent: "
        f"{'given' if t['ai_consent'] else 'not given, handle without AI'}"
    )
    head(t)
    if t.get("account_deleted"):
        st.warning("This account was deleted. Details are removed once the ticket is completed.")
    if t.get("note"):
        st.text(f"Note: {t['note']}")
    if t["status"] == "pending_approval":
        approval(t)
    if t.get("reply"):
        st.text(f"Result: {t['result']} · {t['completed_at'] or t['updated_at']}")
        st.text_area("Reply that was sent", value=t["reply"], disabled=True, height=240, key=f"sent_{i}_{t['updated_at']}")
    if t.get("check_before_resending"):
        st.error("CHECK BEFORE RESENDING: the reply may already have been sent.")
        st.checkbox("I checked the sent mailbox and the reply was not sent", key=f"checked_{i}")
    if t["status"] == "new" and t["ai_consent"]:
        st.info("This ticket runs automatically in a few seconds.")
    if t["status"] == "failed":
        st.button(
            "Run the agent", type="primary", disabled=not t["ai_consent"], on_click=manual_clicked, args=("run", i)
        )
    if t["status"] in cases.MANUAL:
        with st.expander("Handle manually"):
            options = list(ticket_store.CATEGORIES)
            index = options.index(t["category"]) if t["category"] in options else None
            st.selectbox(
                "Category", options, index=index, format_func=ticket_store.CATEGORY_LABELS.get, key=f"cat_{i}"
            )
            st.text_area("Reply", value=t["draft"], key=f"reply_{i}", height=200)
            a, b = st.columns(2)
            a.button("Send reply", on_click=manual_clicked, args=("reply", i), width="stretch")
            if t["status"] != "escalated":
                b.button("Escalate", on_click=manual_clicked, args=("escalate", i), width="stretch")


def name(status: str) -> str:
    return status.replace("_", " ").capitalize()


def open_ticket(ticket_id):
    S.open_ticket, S.staff_done, S.staff_error = ticket_id, "", ""


def left_panel(tickets):
    with st.sidebar:
        st.button("Dashboard", on_click=open_ticket, args=(None,), width="stretch")
        category = st.selectbox(
            "Category",
            ["All", *ticket_store.CATEGORY_LABELS],
            format_func=lambda c: ticket_store.CATEGORY_LABELS.get(c, c),
            key="f_category",
        )
        mine = st.checkbox("Mine", key="f_mine")
        for status in sorted(ticket_store.STATUSES, key=lambda s: s != "pending_approval"):
            group = [
                t
                for t in tickets
                if t["status"] == status
                and category in ("All", t["category"])
                and (not mine or t["handled_by"] == S.staff_id)
            ]
            with st.expander(f"{name(status)} ({len(group)})", expanded=bool(group)):
                for t in group:
                    st.button(
                        f"{t['ticket_id']} · {t['title']}",
                        key=f"open_{t['ticket_id']}",
                        on_click=open_ticket,
                        args=(t["ticket_id"],),
                        type="primary" if S.get("open_ticket") == t["ticket_id"] else "secondary",
                        width="stretch",
                    )
                if not group:
                    st.caption("No tickets")


@st.fragment(run_every=15)
def refresh_when_changed():
    stamp = [(t["ticket_id"], t["status"]) for t in ticket_store.load_tickets()]
    if S.get("ticket_stamp") not in (None, stamp):
        st.info("Tickets have changed. Press Dashboard or open a ticket to refresh.")


def show():
    if not allowed("staff"):
        st.stop()
    workers()
    who = (staff_accounts.get_active(S.staff_id) or {}).get("name", "")
    st.sidebar.header("Support desk")
    st.sidebar.text(f"{who} ({S.staff_id})")
    st.sidebar.button("Log out", on_click=log_out)
    st.title("Support desk")
    if S.get("staff_action"):
        do_action()
    if S.get("staff_error"):
        st.error(S.staff_error)
    elif S.get("staff_done"):
        st.success(S.staff_done)
    ticket_store.migrate()
    tickets = ticket_store.load_tickets()
    S.ticket_stamp = [(t["ticket_id"], t["status"]) for t in tickets]
    left_panel(tickets)
    refresh_when_changed()
    chosen = next((t for t in tickets if t["ticket_id"] == S.get("open_ticket")), None)
    if chosen:
        ticket_page(chosen)
    else:
        dashboard(tickets)
