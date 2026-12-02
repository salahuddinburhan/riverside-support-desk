import os
import threading
import time

FRESH = "RG_BOOT" not in os.environ

import cases
import ticket_store

STAFF_ID = "AUTO"
EVERY_SECONDS = 5


def run_waiting() -> None:
    for t in ticket_store.load_tickets():
        if t["status"] == "new" and t["ai_consent"] is True:
            try:
                cases.run(t["ticket_id"], STAFF_ID)
            except Exception as error:
                print(f"Automatic run of {t['ticket_id']}: {type(error).__name__}")


def _loop() -> None:
    while True:
        try:
            run_waiting()
        except Exception as error:
            print(f"Automation: {type(error).__name__}")
        time.sleep(EVERY_SECONDS)


def start() -> None:
    if not FRESH or os.environ.get("RG_AUTO") == str(os.getpid()):
        return
    os.environ["RG_AUTO"] = str(os.getpid())
    cases.recover()
    threading.Thread(target=_loop, daemon=True).start()
