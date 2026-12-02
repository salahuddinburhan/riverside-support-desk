import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import automation
import accounts
import auth
import customer_pages
import guest_pages
import privacy
import secure_form
import staff_pages
import streamlit as st
from common import S, idle_watch, log_out, open_view, session_problem, show_problem, staff_password_login

st.set_page_config(page_title="Riverside Gadgets", page_icon=":material/storefront:")

back_guard = st.components.v2.component(
    "back_guard",
    js="""export default function () {
      if (window.__backGuard) return;
      window.__backGuard = true;
      window.addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });
    }""",
)


def open_code_panel(email: str, purpose: str, **extra):
    S.pending = {"email": email, "purpose": purpose, **extra}
    S.send_now, S.problem, S.login_message, S.view = True, "", "", "code"


def staff_log_in_form():
    values = secure_form.show("staff_form", "Log in", [secure_form.STAFF_ID, secure_form.PASSWORD])
    if values is not None:
        try:
            staff_password_login(values.get("staff_id", ""), values.get("password", ""))
        except auth.LoginError as error:
            S.problem = str(error)
        st.rerun()
    show_problem()


def clear_problem():
    S.problem = ""


def log_in_form():
    if st.selectbox("Role", ["Customer", "Staff"], key="role_choice", on_change=clear_problem) == "Staff":
        staff_log_in_form()
        return
    values = secure_form.show("login_form", "Log in", [secure_form.EMAIL, secure_form.PASSWORD])
    if values is not None:
        try:
            email = auth.clean_email(values.get("email", ""))
            if accounts.GUARD.attempt(email, lambda: accounts.password_ok(email, values["password"])):
                short, browser = len(values["password"]) < accounts.MIN_PASSWORD, values.get("browser", "")
                if accounts.code_needed(email, browser):
                    open_code_panel(
                        email, "login", hash=accounts.get(email)["password_hash"], short=short, browser=browser
                    )
                else:
                    customer_pages.sign_in(email, short)
            else:
                S.problem = "The e-mail or password is wrong."
        except auth.LoginError as error:
            S.problem = str(error)
        st.rerun()
    show_problem()
    st.button("Forgot password?", on_click=open_view, args=("forgot",), type="tertiary")


def sign_up_form():
    st.caption(
        "We use your name and e-mail only for your account, orders and support tickets. / "
        "Nama dan e-mel anda digunakan untuk akaun, pesanan dan tiket sokongan sahaja."
    )
    with st.expander("AI and privacy notice / Notis AI dan privasi", expanded=True):
        english, malay = st.tabs(["English", "Bahasa Malaysia"])
        english.markdown(privacy.SIGNUP_EN.format(contact=privacy.contact()))
        malay.markdown(privacy.SIGNUP_BM.format(contact=privacy.contact()))
    values = secure_form.show(
        "signup_form",
        "Create account",
        [secure_form.NAME, secure_form.EMAIL, secure_form.NEW, secure_form.REPEAT, secure_form.CONSENT],
    )
    if values is not None:
        S.signup_exists = False
        try:
            accounts.SIGNUP_CHECKS.use(values.get("browser"), st.context.ip_address)
            new = accounts.prepare(
                *(values.get(k, "") for k in ("name", "email", "password", "repeat")),
                consent=values.get("consent") == "on",
            )
            S.signup_problem = ""
            open_code_panel(new["email"], "signup", account=new, browser=values.get("browser", ""))
        except auth.LoginError as error:
            S.signup_problem, S.signup_exists = str(error), isinstance(error, accounts.EmailExists)
        st.rerun()
    if S.get("signup_problem"):
        st.error(S.signup_problem)
        if S.get("signup_exists"):
            st.button(
                "Forgot password? Click here to reset password.",
                on_click=open_view,
                args=("forgot",),
                type="tertiary",
            )


def resend():
    S.send_now, S.problem = True, ""


def verify_code():
    pending, email = S.pending, S.pending["email"]
    if not auth.CODES.verify(email, S.code_input):
        S.problem = "The code is wrong or expired. Check it, or ask for a new one."
        return
    try:
        if pending["purpose"] == "signup":
            accounts.create(pending["account"])
        elif (accounts.get(email) or {}).get("password_hash") != pending["hash"]:
            raise auth.LoginError("Your password was changed. Please log in again.")
    except auth.LoginError as error:
        open_view("home")
        S.problem = str(error)
        return
    accounts.remember_browser(email, pending["browser"])
    customer_pages.sign_in(email, pending.get("short", False))


def code_page():
    email = S.pending["email"]
    st.title("Enter your code")
    st.text(f"We are sending a 6-digit code to {privacy.partly_masked(email)}")
    with st.form("code_form"):
        st.text_input("Code", key="code_input", max_chars=6)
        st.form_submit_button("Verify", type="primary", on_click=verify_code)
    a, b = st.columns(2)
    a.button("Resend code", on_click=resend, width="stretch")
    b.button("Back", on_click=open_view, args=("home",), width="stretch")
    if S.pop("send_now", False):
        try:
            auth.CODES.request(email)
            S.problem = ""
        except auth.LoginError as error:
            waiting = auth.CODES.waiting(email)
            S.problem = str(error) + (" Your last code still works." if waiting else "")
    show_problem()


def send_reset():
    try:
        accounts.request_reset(S.forgot_email)
        open_view("home")
        S.login_message = (
            "If this e-mail has an account and no reset was requested in the last 24 hours, "
            "a link was sent. It expires in 30 minutes."
        )
    except auth.LoginError as error:
        S.problem = str(error)


def forgot_page():
    st.title("Forgot password")
    st.write("You can ask for one reset link every 24 hours.")
    with st.form("forgot_form"):
        st.text_input("Email", key="forgot_email")
        st.form_submit_button("Send reset link", type="primary", on_click=send_reset)
    show_problem()
    st.button("Back to log in", on_click=open_view, args=("home",))


def leave_reset():
    st.query_params.clear()
    open_view("home")


def reset_page(token: str):
    st.title("Change your password")
    if not accounts.reset_link_valid(token):
        st.error("This link has expired or was already used.")
        st.button("Go to log in", on_click=leave_reset)
        return
    values = secure_form.show("reset_form", "Change password", [secure_form.NEW, secure_form.REPEAT])
    if values is not None:
        try:
            email = accounts.finish_reset(token, values.get("password", ""), values.get("repeat", ""))
            accounts.SESSIONS.end_all(email)
            S.clear()
            st.query_params.clear()
            S.login_message = "Your password was changed. Please log in."
        except auth.LoginError as error:
            S.problem = str(error)
        st.rerun()
    show_problem()


def home_page():
    st.title("Riverside Gadgets")
    if S.get("login_message"):
        st.info(S.login_message)
    tab = st.segmented_control(
        "Account", ["Log in", "Create account"], key="home_tab", default="Log in" if "home_tab" not in S else None,
        label_visibility="collapsed",
    )
    if tab == "Create account":
        sign_up_form()
    else:
        log_in_form()
    st.divider()
    guest_pages.show()
    st.divider()
    st.subheader("Products")
    customer_pages.products_list()


automation.start()
back_guard(key="back_guard")
if S.get("who"):
    reason = session_problem()
    if reason:
        log_out(reason)

if st.query_params.get("reset"):
    reset_page(st.query_params["reset"])
elif not S.get("who"):
    if S.get("view") == "code" and S.get("pending"):
        code_page()
    elif S.get("view") == "forgot":
        forgot_page()
    else:
        home_page()
else:
    S.last_active = time.time()
    idle_watch()
    if S.role == "staff":
        staff_pages.show()
    else:
        customer_pages.show()
