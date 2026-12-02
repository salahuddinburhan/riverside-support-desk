import json
import sys
import time
from pathlib import Path

import accounts
import db
import privacy
import staff_accounts

HERE = Path(__file__).parent / "data"
CUSTOMER = ("customer@example.test", "Test Customer", "Customer-Test-2026")
STAFF = ("S001", "Test Staff", "Staff-Test-2026")


def main() -> None:
    orders = json.loads((HERE / "orders.json").read_text(encoding="utf-8"))
    tickets = json.loads((HERE / "sample_tickets.json").read_text(encoding="utf-8"))
    print(f"Orders added: {db.add_missing('orders', orders)}")
    print(f"Tickets added: {db.add_missing('tickets', tickets)}")
    email, name, password = CUSTOMER
    customer = {
        "email": email,
        "name": name,
        "password_hash": accounts.hash_password(password),
        "created_at": int(time.time()),
        "ai_consent": {"at": int(time.time()), "version": privacy.NOTICE_VERSION},
        "seed": True,
    }
    print(f"Customer added: {db.add_missing('customers', [customer])}")
    staff_id, staff_name, staff_password = STAFF
    if staff_accounts.get_active(staff_id) is None:
        staff_accounts.save(staff_id, staff_name, staff_password, staff_password)
        print("Staff added: 1")
    else:
        print("Staff added: 0")
    print("Seed users are for local testing only. Remove them before real use.")


if __name__ == "__main__":
    try:
        main()
    except (db.DatabaseError, OSError) as error:
        sys.exit(f"Database not ready: {error}")
