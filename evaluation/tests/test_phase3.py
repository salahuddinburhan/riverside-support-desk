import accounts
import common
import staff_accounts
from conftest import add_account, click, enter_code, submit, texts

A = "a" * 44


def staff_login(at, who="S001", password="staff-pass"):
    at.selectbox(key="role_choice").set_value("Staff")
    at.run()
    return submit(at, "staff_form", staff_id=who, password=password)


def test_staff_login_and_logout(page):
    staff_accounts.save("s001", "Sam", "staff-pass", "staff-pass")
    at = staff_login(page())
    assert not at.exception and at.session_state["role"] == "staff"
    click(at, "Log out")
    assert "who" not in at.session_state


def test_customer_choosing_staff_cannot_enter(page):
    add_account()
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")
    at = staff_login(page(), "ann@example.test", "longpass1")
    assert "who" not in at.session_state
    at = staff_login(page(), "S001", "longpass1")
    assert "who" not in at.session_state


def test_staff_three_tries(page):
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")
    at = page()
    for _ in range(3):
        staff_login(at, password="wrong")
    staff_login(at)
    assert "who" not in at.session_state and "Too many" in texts(at)


def test_deactivated_staff_is_signed_out(page):
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")
    at = staff_login(page())
    staff_accounts.deactivate("S001")
    at.run()
    assert "who" not in at.session_state and "signed out" in texts(at)


def test_forged_role_in_session_fails(page, sent):
    add_account()
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")
    at = page()
    submit(at, "login_form", email="ann@example.test", password="longpass1", browser=A)
    enter_code(at, sent)
    at.session_state["role"], at.session_state["staff_id"] = "staff", "S001"
    at.session_state["who"] = "staff:S001"
    at.run()
    assert "who" not in at.session_state


def test_idle_logout(page, monkeypatch):
    staff_accounts.save("S001", "Sam", "staff-pass", "staff-pass")
    at = staff_login(page())
    at.session_state["last_active"] -= common.IDLE_SECONDS + 1
    at.run()
    assert "15 minutes" in texts(at)
