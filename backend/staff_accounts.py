import re
from pathlib import Path

import accounts
import auth
import db

TABLE = "staff"
STAFF_ID = re.compile(r"[A-Z0-9-]{2,20}")


def clean_id(staff_id: str) -> str:
    staff_id = staff_id.strip().upper()
    if not STAFF_ID.fullmatch(staff_id):
        raise auth.LoginError("The staff ID or password is wrong.")
    return staff_id


def get_active(staff_id: str) -> dict | None:
    return next((s for s in db.load(TABLE) if s["staff_id"] == staff_id and s["active"] is True), None)


def password_ok(staff_id: str, password: str) -> bool:
    account = get_active(staff_id)
    ok = accounts._matches(
        password[: accounts.MAX_PASSWORD], account["password_hash"] if account else accounts._DUMMY
    )
    return ok and account is not None


def save(staff_id: str, name: str, password: str, repeat: str) -> None:
    staff_id, name = clean_id(staff_id), " ".join(name.split())
    if not name:
        raise auth.LoginError("Enter a name.")
    accounts.check_new_password(password, repeat)
    new = {
        "staff_id": staff_id,
        "name": name,
        "password_hash": accounts.hash_password(password),
        "active": True,
    }

    def edit(data):
        data[:] = [s for s in data if s["staff_id"] != staff_id] + [new]

    db.change(TABLE, edit)


def deactivate(staff_id: str) -> bool:
    staff_id = clean_id(staff_id)

    def edit(data):
        for s in data:
            if s["staff_id"] == staff_id:
                s["active"] = False
                return True
        return False

    return db.change(TABLE, edit)
