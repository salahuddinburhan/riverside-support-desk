import secrets

import accounts
import auth
import guest
import db
import ticket_store
import tools

FINISHED = ("delivered", "cancelled", "refunded", "returned")


def delete_account(email: str, password: str) -> None:
    if not accounts.GUARD.attempt(email, lambda: accounts.password_ok(email, password)):
        raise auth.LoginError("The password is wrong. The account was not deleted.")

    def edit_orders(data):
        for o in data:
            if o["customer_email"].lower() == email:
                o["owner_deleted"] = True

    db.change("orders", edit_orders)
    ticket_store.account_deleted(email)
    accounts.remove(email)
    accounts.SESSIONS.end_all(email)
    for store in (auth.CODES, guest.CODES):
        store.codes.pop(email, None)
    tidy()


def tidy() -> None:
    waiting = {t["email"].lower() for t in ticket_store.load_tickets() if t.get("account_deleted") and t.get("email")}

    def edit(data):
        for o in data:
            if (
                o.get("owner_deleted")
                and not o.get("anonymous")
                and o["status"] in FINISHED
                and o["customer_email"].lower() not in waiting
            ):
                o["customer_name"], o["customer_email"] = "Deleted", "deleted-" + secrets.token_hex(8)
                o["anonymous"] = True

    if any(o.get("owner_deleted") and not o.get("anonymous") for o in tools.load_orders()):
        db.change("orders", edit)
