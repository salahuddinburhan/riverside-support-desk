import auth
import chat
import guest
import privacy
import streamlit as st
from common import S, new_id

visitor = st.components.v2.component(
    "visitor",
    js="""export default function ({ data, setStateValue }) {
      if (data.known) return;
      let id = "";
      try {
        id = localStorage.getItem("rg_visitor") || crypto.randomUUID();
        localStorage.setItem("rg_visitor", id);
      } catch (error) { return; }
      setStateValue("id", id);
    }""",
)


def end():
    for key in [k for k in S if str(k).startswith("guest_")]:
        del S[key]


def visitors():
    return S.get("visitor_id") or S.setdefault("visitor_session", "session-" + new_id()), st.context.ip_address


def agree():
    if S.get("guest_tick") is True:
        S.guest_consent, S.guest_messages, S.guest_chat_id = True, [], new_id()


def start_check():
    try:
        S.guest_check = guest.start(visitors(), order_id=S.get("guest_order", ""), email=S.get("guest_email", ""))
        S.guest_problem = ""
    except auth.LoginError as error:
        S.guest_problem = str(error)


def check_code():
    try:
        order_ids = guest.finish(visitors(), S.guest_check, S.get("guest_code", ""))
    except auth.LoginError as error:
        S.guest_problem = str(error)
        return
    if order_ids is None:
        S.guest_problem = "The code is wrong or expired. Check it, or start again."
        return
    S.guest_verified, S.guest_messages = order_ids, []
    S.guest_check, S.guest_problem, S.guest_chat_id = None, "", new_id()


def cancel_check():
    S.guest_check, S.guest_problem, S.guest_open = None, "", True


def to_ticket():
    end()
    S.after_login, S.home_tab = "ticket", "Create account"
    S.login_message = "Create an account or log in. The ticket form opens after that."


def order_check():
    with st.expander("Ask about an order", expanded=bool(S.get("guest_check") or S.get("guest_problem") or S.get("guest_open"))):
        if S.get("guest_check"):
            st.write(guest.SENT_MESSAGE)
            with st.form("guest_code_form"):
                st.text_input("Code", key="guest_code", max_chars=6)
                st.form_submit_button("Verify code", type="primary", on_click=check_code)
            st.button("Start again", on_click=cancel_check)
        else:
            st.caption("Type these here, not in the chat.")
            forgot = st.checkbox("I forgot my order number", key="guest_forgot")
            with st.form("guest_order_form"):
                if forgot:
                    st.text_input("Email used for the order", key="guest_email", max_chars=200)
                else:
                    st.text_input("Order number", key="guest_order", max_chars=20)
                st.form_submit_button("Send code", type="primary", on_click=start_check)
        if S.get("guest_problem"):
            st.error(S.guest_problem)


def show():
    result = visitor(key="visitor", data={"known": "visitor_id" in S}, on_id_change=lambda: None)
    if result is not None and result.id:
        S.visitor_id = str(result.id)[:100]
    st.subheader("Chat with AI")
    if not S.get("guest_consent"):
        with st.expander("Read the notice / Baca notis", expanded=True):
            english, malay = st.tabs(["English", "Bahasa Malaysia"])
            english.markdown(privacy.GUEST_EN)
            malay.markdown(privacy.GUEST_BM)
        agreed = st.checkbox(
            "I agree to AI chat for this session only. / Saya bersetuju dengan sembang AI untuk sesi ini sahaja.",
            key="guest_tick",
        )
        st.button("Start AI chat", type="primary", disabled=not agreed, on_click=agree)
        st.button("Submit a ticket", on_click=to_ticket)
        return

    order = None
    if S.get("guest_verified"):
        orders = guest.verified_orders(S.guest_verified)
        if orders:
            i = st.selectbox(
                "Verified order",
                range(len(orders)),
                format_func=lambda n: f"{orders[n]['order_id']} · {orders[n]['item']}",
                key=f"guest_pick_{S.guest_chat_id}",
            )
            order = orders[i]
    else:
        order_check()
    chosen = order["order_id"] if order else None
    if chosen != S.get("guest_order_shown"):
        S.guest_order_shown, S.guest_messages = chosen, []

    with st.container(border=True):
        for message in S.guest_messages:
            st.chat_message(message["role"]).text(message["content"])
        with st.form("guest_message_form", clear_on_submit=True):
            text = st.text_input("Message", max_chars=500, key="guest_text")
            sent = st.form_submit_button("Send")
        if sent and text.strip():
            text = privacy.mask_text(text.strip())
            history = S.guest_messages + [{"role": "user", "content": text}]
            try:
                guest.AI_MESSAGES.use(*visitors())
                answer = privacy.mask_text(chat.guest_reply(history, order, S.guest_chat_id))
                S.guest_messages = history + [{"role": "assistant", "content": answer}]
                st.rerun()
            except auth.LoginError as error:
                st.error(str(error))
            except Exception as error:
                print(f"Guest AI chat failed: {type(error).__name__}")
                st.error("The AI is not available now. Please try again later.")
    a, b = st.columns(2)
    a.button("Submit a ticket", on_click=to_ticket, width="stretch")
    b.button("End AI session", on_click=end, width="stretch")
