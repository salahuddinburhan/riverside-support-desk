import json

import accounts
import db
from conftest import add_account

A, B = "a" * 44, "b" * 44


def test_ten_minutes(clock):
    email = add_account()
    assert accounts.code_needed(email, A, clock)
    accounts.remember_browser(email, A, clock)
    assert not accounts.code_needed(email, A, clock)
    clock.t += 599
    assert not accounts.code_needed(email, A, clock)
    assert accounts.code_needed(email, B, clock)
    assert accounts.code_needed(email, "", clock)
    clock.t += 1
    assert accounts.code_needed(email, A, clock)


def test_only_hash_is_saved_and_password_change_cancels(clock):
    email = add_account()
    accounts.remember_browser(email, A, clock)
    assert A not in json.dumps(db.load("customers"))
    accounts.change_password(email, "newpassword", "newpassword")
    assert accounts.code_needed(email, A, clock)
    accounts.remember_browser(email, A, clock)
    box = []
    accounts.request_reset(email, send=lambda *a: box.append(a), now=clock, background=False)
    token = box[0][2].split("reset=")[1].split()[0]
    accounts.finish_reset(token, "another-pw", "another-pw", clock)
    assert accounts.code_needed(email, A, clock)


def test_short_id_is_never_remembered(clock):
    email = add_account()
    accounts.remember_browser(email, "x", clock)
    assert accounts.code_needed(email, "x", clock)
