import time
import uuid

import accounts
import auth
import staff_accounts
import streamlit as st

IDLE_SECONDS = 15 * 60
S = st.session_state


def show_problem():
    if S.get("problem"):
        st.error(S.problem)


def open_view(view: str):
    S.view, S.problem, S.login_message = view, "", ""


def start_session(role: str, who: str):
    keep = {k: S[k] for k in ("after_login",) if k in S}
    S.clear()
    S.update(keep)
    S.role, S.who, S.last_active = role, who, time.time()
    if role == "customer":
        S.email = who
    else:
        S.staff_id = who.removeprefix("staff:")
    S.token = accounts.SESSIONS.start(who)


def log_out(message: str = ""):
    if S.get("who"):
        accounts.SESSIONS.end_all(S.who)
    S.clear()
    S.login_message = message


def session_problem() -> str | None:
    if not accounts.SESSIONS.valid(S.get("token"), S.get("who") or ""):
        return "You were signed out. Please log in again."
    if time.time() - S.last_active > IDLE_SECONDS:
        return "You were logged out after 15 minutes without activity."
    if S.role == "staff" and not staff_accounts.get_active(S.staff_id):
        return "You were signed out. Please log in again."
    if S.role == "customer" and not accounts.get(S.email):
        return "You were signed out. Please log in again."
    return None


def allowed(role: str) -> bool:
    return bool(S.get("who")) and S.get("role") == role and session_problem() is None


def staff_password_login(staff_id: str, password: str) -> None:
    staff_id = staff_accounts.clean_id(staff_id)
    if not accounts.GUARD.attempt("staff:" + staff_id, lambda: staff_accounts.password_ok(staff_id, password)):
        raise auth.LoginError("The staff ID or password is wrong.")
    start_session("staff", "staff:" + staff_id)


@st.fragment(run_every=30)
def idle_watch():
    if S.get("who") and session_problem():
        st.rerun()


def new_id() -> str:
    return uuid.uuid4().hex
