import json
import uuid

import accounts
import auth
import chat
import deletion
import privacy
import secure_form
import streamlit as st
import ticket_store
import tools
from common import S, allowed, log_out, show_problem, start_session


TICKETS = auth.Limiter(most=10, total=200)


def clear_chat():
    S.chat_mode = "ai"
    S.messages = []
    S.chat_order_id = None
    S.chat_id = uuid.uuid4().hex


def sign_in(email: str, short: bool):
    start_session("customer", email)
    S.must_change = short
    if S.pop("after_login", None) == "ticket":
        to_ticket()
    else:
        go("orders")


def go(page: str):
    if not allowed("customer"):
        return
    clear_chat()
    S.page = page


def to_ticket():
    order_id = S.get("chat_order_id")
    go("ticket")
    S.ticket_form = uuid.uuid4().hex
    S.ticket_prefill = f"Order {order_id}: " if order_id else ""
    S.submitted = None


def order_label(order: dict) -> str:
    return f"{order['order_id']} · {order['item']}"


def days(value) -> str:
    return "Not yet" if value is None else f"{value} days ago"


def products_list():
    for product in json.loads((tools.DATA / "products.json").read_text(encoding="utf-8")):
        with st.container(border=True):
            a, b = st.columns([3, 1])
            a.text(product["item"])
            b.text(f"RM {product['price_rm']:.2f}")


def short_password_page():
    st.title("Choose a new password")
    st.info("Your password is shorter than 8 characters. Change it to continue.")
    values = secure_form.show("short_form", "Change password", [secure_form.NEW, secure_form.REPEAT])
    if values is not None:
        try:
            email = S.email
            accounts.change_password(email, values.get("password", ""), values.get("repeat", ""))
            accounts.SESSIONS.end_all(email)
            sign_in(email, False)
        except auth.LoginError as error:
            S.problem = str(error)
        st.rerun()
    show_problem()
    st.button("Log out", on_click=log_out)


def orders_page(orders):
    st.title("My Orders")
    with st.container(border=True):
        st.text((accounts.get(S.email) or {}).get("name", ""))
        st.text(privacy.partly_masked(S.email))
    if orders:
        for order in orders:
            with st.container(border=True):
                st.text(f"{order_label(order)} · RM {order['amount_rm']:.2f}")
                a, b = st.columns(2)
                a.text(f"Status: {order['status']}")
                b.text(f"Tracking: {order.get('tracking') or 'Not available'}")
                a.text(f"Ordered: {days(order['ordered_days_ago'])}")
                b.text(f"Delivered: {days(order['delivered_days_ago'])}")
    else:
        st.info("There is no order information for this account.")
    a, b, c, d, e = st.columns(5)
    e.button("Profile", on_click=go, args=("profile",), width="stretch")
    d.button("Products", on_click=go, args=("products",), width="stretch")
    a.button("Chat", type="primary", on_click=go, args=("chat",), width="stretch")
    b.button("Submit a ticket", on_click=to_ticket, width="stretch")
    c.button("Log out", on_click=log_out, width="stretch")


def agree_to_ai():
    if allowed("customer") and S.get("consent_tick") is True:
        accounts.set_consent(S.email, True)


def withdraw():
    if allowed("customer") and S.get("withdraw_tick") is True:
        accounts.set_consent(S.email, False)
        ticket_store.withdraw_consent(S.email)
        go("orders")


def consent_page():
    st.title("AI consent")
    if (accounts.get(S.email) or {}).get("ai_consent"):
        st.warning("Our notice has changed since you agreed. Please read it and answer again. / Notis kami telah berubah.")
    st.info("Every service here uses AI, so the account cannot be used without this agreement.")
    english, malay = st.tabs(["English", "Bahasa Malaysia"])
    english.markdown(privacy.SIGNUP_EN.format(contact=privacy.contact()))
    malay.markdown(privacy.SIGNUP_BM.format(contact=privacy.contact()))
    agreed = st.checkbox(secure_form.CONSENT["label"], key="consent_tick")
    a, b = st.columns(2)
    a.button("Agree and continue", type="primary", disabled=not agreed, on_click=agree_to_ai, width="stretch")
    b.button("Log out", on_click=log_out, width="stretch")
    st.button("Delete my account", on_click=open_delete, type="tertiary")


def profile_page():
    st.title("My profile")
    account = accounts.get(S.email) or {}
    st.text(account.get("name", ""))
    st.text(privacy.partly_masked(S.email))
    st.subheader("AI consent")
    consent = account.get("ai_consent") or {}
    st.write(f"You agreed to notice version {consent.get('version', '-')}.")
    st.write(
        "If you withdraw, you cannot use this account. You will be offered account deletion, "
        "and a person finishes any open ticket without AI."
    )
    sure = st.checkbox("I want to withdraw my AI consent.", key="withdraw_tick")
    st.button("Withdraw consent", disabled=not sure, on_click=withdraw)
    st.subheader("Delete account")
    st.button("Delete my account", on_click=open_delete)
    st.button("Back to My Orders", on_click=go, args=("orders",))


def open_delete():
    if allowed("customer"):
        S.deleting, S.problem = True, ""


def close_delete():
    S.deleting, S.problem = False, ""


def delete_page():
    st.title("Delete account")
    st.error("This cannot be undone.")
    st.markdown(
        "**Deleted:** your account, name, e-mail, password, reset link and remembered browsers.\n\n"
        "**Kept, without your name, e-mail or messages:** your orders, and the category, dates and result of closed "
        "tickets, so the shop can analyse its sales and service.\n\n"
        "**Open tickets and unfinished orders:** they keep your details until they are finished, so staff can complete "
        "them without AI. The details are removed after that.\n\n"
        "**Outside this website:** OpenAI and Langfuse may keep their own copies under their own rules."
    )
    values = secure_form.show("delete_form", "Delete my account for ever", [secure_form.PASSWORD])
    if values is not None:
        try:
            deletion.delete_account(S.email, values.get("password", ""))
            S.clear()
            S.login_message = "Your account was deleted."
        except auth.LoginError as error:
            S.problem = str(error)
        st.rerun()
    show_problem()
    st.button("Cancel", on_click=close_delete)


def start_seller():
    S.chat_mode = "seller"


def seller_page():
    st.title("Chat without AI")
    st.info("This feature is not implemented yet.")
    st.button("Return to My Orders", type="primary", on_click=go, args=("orders",))


def ai_page(orders):
    st.title("Chat with AI")
    order = None
    if len(orders) == 1:
        order = orders[0]
        st.text(f"Order: {order_label(order)}")
    elif orders:
        i = st.selectbox(
            "Order",
            range(len(orders)),
            format_func=lambda n: order_label(orders[n]),
            key=f"order_{S.chat_id}",
        )
        order = orders[i]
    order_id = order["order_id"] if order else None
    if order_id != S.chat_order_id:
        S.chat_order_id, S.messages = order_id, []

    for message in S.messages:
        st.chat_message(message["role"]).text(message["content"])
    text = st.chat_input("Type a message", max_chars=1000)
    if text and text.strip() and accounts.has_consent(accounts.get(S.email)):
        text = privacy.mask_text(text.strip())
        st.chat_message("user").text(text)
        history = S.messages + [{"role": "user", "content": text}]
        try:
            answer = privacy.mask_text(chat.reply(history, order, S.chat_id, S.email))
            S.messages = history + [{"role": "assistant", "content": answer}]
            st.chat_message("assistant").text(answer)
        except Exception as error:
            print(f"AI chat failed: {type(error).__name__}")
            st.error("The AI is not available now. Please try again or submit a ticket.")
    st.caption("Finished chatting? Submit a ticket if you still need help. Leaving this page clears the chat.")
    a, b = st.columns(2)
    a.button("Submit a ticket", type="primary", on_click=to_ticket, width="stretch")
    st.button("Chat without AI", on_click=start_seller, type="tertiary")
    b.button("End session", on_click=go, args=("orders",), width="stretch")


def submit_ticket():
    if not allowed("customer") or S.get("must_change") or not accounts.has_consent(accounts.get(S.email)):
        return
    form = S.ticket_form
    try:
        TICKETS.use(S.email)
        S.submitted = ticket_store.add_ticket(
            S[f"title_{form}"], S.email, S[f"text_{form}"], S[f"category_{form}"]
        )
        S.ticket_error = ""
    except (ValueError, auth.LoginError) as error:
        S.ticket_error = str(error)


def ticket_page():
    st.title("Submit a ticket")
    if S.get("submitted"):
        st.success(f"Ticket {S.submitted['ticket_id']} was submitted.")
    else:
        form = S.ticket_form
        st.caption("Reminder: AI may be used to read this ticket and draft a reply. / AI mungkin digunakan untuk membaca tiket ini.")
        with st.form("ticket_form_box"):
            st.text(f"From: {privacy.partly_masked(S.email)}")
            st.text_input("Title", key=f"title_{form}", max_chars=100)
            st.selectbox(
                "Category (choose Others if none fits)",
                ticket_store.CATEGORIES,
                index=None,
                format_func=ticket_store.CATEGORY_LABELS.get,
                key=f"category_{form}",
            )
            st.text_area("Message", value=S.ticket_prefill, key=f"text_{form}", height=160, max_chars=3000)
            st.form_submit_button("Submit", type="primary", on_click=submit_ticket)
        if S.get("ticket_error"):
            st.error(S.ticket_error)
    st.button("Back to My Orders", on_click=go, args=("orders",))


def products_page():
    st.title("Products")
    products_list()
    st.button("Back to My Orders", on_click=go, args=("orders",))


def show():
    if not allowed("customer"):
        st.stop()
    my_orders = tools.find_orders(S.email)
    if S.get("deleting"):
        delete_page()
    elif S.get("must_change"):
        short_password_page()
    elif not accounts.has_consent(accounts.get(S.email)):
        consent_page()
    elif S.page == "profile":
        profile_page()
    elif S.page == "chat" and S.chat_mode == "seller":
        seller_page()
    elif S.page == "chat":
        ai_page(my_orders)
    elif S.page == "ticket":
        ticket_page()
    elif S.page == "products":
        products_page()
    else:
        orders_page(my_orders)
