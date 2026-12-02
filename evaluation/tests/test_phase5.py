import accounts
import auth
import guest
import pytest
from conftest import add_account, add_orders, click, enter_code, last_code, submit, texts

A = "a" * 44


@pytest.fixture
def at(page, ai):
    add_orders(("RG-1", "ann@example.test", "shipped"), ("RG-2", "bob@example.test", "shipped"),
               ("RG-3", "ann@example.test", "delivered"))
    return page()


def consent(at):
    at.checkbox(key="guest_tick").check().run()
    return click(at, "Start AI chat")


def ask_order(at, order=None, email=None):
    if email:
        at.checkbox(key="guest_forgot").check().run()
        at.text_input(key="guest_email").set_value(email)
    else:
        at.text_input(key="guest_order").set_value(order)
    return click(at, "Send code")


def say(at, text):
    at.text_input(key="guest_text").set_value(text)
    return click(at, "Send")


def code(at, value):
    at.text_input(key="guest_code").set_value(value)
    return click(at, "Verify code")


def test_no_ai_without_consent(at, ai):
    assert not any(b.label == "Send" for b in at.button)
    assert at.button and next(b for b in at.button if b.label == "Start AI chat").disabled
    assert ai.prompts == []


def test_general_question_masks_email_and_end_clears(at, ai):
    consent(at)
    say(at, "price? me@private.test")
    assert not at.exception and "AI answer." in texts(at)
    assert "@" not in ai.prompts[0] and "RG-1" not in ai.prompts[0] and "Webcam" in ai.prompts[0]
    click(at, "End AI session")
    assert not any(k in at.session_state for k in ("guest_messages", "guest_consent", "guest_verified", "guest_check"))
    assert "AI answer." not in texts(at)


def test_order_only_after_right_code(at, ai, sent):
    consent(at)
    ask_order(at, "rg-1")
    assert sent[-1][0] == "ann@example.test"
    right = last_code(sent)
    code(at, "000000" if right != "000000" else "111111")
    say(at, "where is it")
    assert "shipped" not in ai.prompts[-1]
    code(at, right)
    assert at.selectbox[-1].options == ["RG-1 · Webcam"]
    say(at, "where is it")
    assert "Order ORDER_1" in ai.prompts[-1] and "RG-2" not in ai.prompts[-1] and "@" not in ai.prompts[-1]
    assert "who" not in at.session_state
    click(at, "End AI session")
    assert "guest_verified" not in at.session_state


def test_forgot_number_shows_only_own_orders(at, sent):
    consent(at)
    ask_order(at, email="ANN@example.test")
    code(at, last_code(sent))
    assert at.selectbox[-1].options == ["RG-1 · Webcam", "RG-3 · Webcam"]


@pytest.mark.parametrize("kind", ["order", "email"])
def test_unknown_looks_the_same(page, ai, sent, kind):
    add_orders(("RG-1", "ann@example.test", "shipped"))
    seen = []
    for value in ({"order": "RG-1", "email": "ann@example.test"}[kind], {"order": "RG-99", "email": "no@example.test"}[kind]):
        at = consent(page())
        ask_order(at, **{kind: value})
        first = texts(at)
        code(at, "abcdef")
        seen.append((first, texts(at)))
    assert seen[0] == seen[1] and len(sent) == 1


def test_repeat_request_also_looks_the_same(at, sent):
    visitors = ("v", None)
    assert guest.start(visitors, order_id="RG-1")["email"] and guest.start(visitors, order_id="RG-1")["email"]
    assert len(sent) == 1


def test_limits(at):
    for _ in range(5):
        guest.start(("v",), order_id="RG-99")
    with pytest.raises(auth.LoginError):
        guest.start(("v",), order_id="RG-99")


def test_guest_code_cannot_log_in(at, sent):
    guest.start(("v",), order_id="RG-1")
    assert not auth.CODES.verify("ann@example.test", last_code(sent))


def test_ai_message_limit(at, ai):
    consent(at)
    at.session_state["visitor_id"] = "x"
    for _ in range(20):
        try:
            guest.AI_MESSAGES.use("x")
        except auth.LoginError:
            break
    say(at, "hello")
    assert "Too many" in texts(at) and ai.prompts == []


def test_ticket_needs_account(at, sent):
    add_account()
    consent(at)
    click(at, "Submit a ticket")
    assert at.session_state["home_tab"] == "Create account" and "guest_consent" not in at.session_state
    submit(at, "signup_form", name="N", email="new@example.test", password="longpass1", repeat="longpass1",
           consent="on", browser=A)
    enter_code(at, sent)
    assert "Submit a ticket" in texts(at) and accounts.get("new@example.test")


def test_ticket_after_log_in(at, sent):
    add_account()
    click(at, "Submit a ticket")
    at.session_state["home_tab"] = "Log in"
    at.run()
    submit(at, "login_form", email="ann@example.test", password="longpass1", browser=A)
    enter_code(at, sent)
    assert "Submit a ticket" in texts(at) and "Your code" not in texts(at)
