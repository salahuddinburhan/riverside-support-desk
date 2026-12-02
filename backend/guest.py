import re
import threading

import auth
import tools

AI_MESSAGES = auth.Limiter(most=20, total=200)
CODE_REQUESTS = auth.Limiter(most=5, total=30)
CODE_TRIES = auth.Limiter(most=25, total=500)
CODES = auth.CodeStore()
SENT_MESSAGE = "If this matches an order, a 6-digit code was sent to the e-mail on that order."


def _orders() -> list[dict]:
    data = tools.load_orders()
    return [o for o in data if not o.get("owner_deleted")]


def start(visitors, order_id: str = "", email: str = "", background=True) -> dict:
    CODE_REQUESTS.use(*visitors)
    order_id, email = re.sub(r"\s+", "", order_id).upper(), email.strip().lower()
    if order_id:
        found = [o for o in _orders() if o["order_id"].upper() == order_id]
    else:
        found = [o for o in _orders() if email and o["customer_email"].lower() == email]
    target = found[0]["customer_email"].lower() if found else None

    def deliver():
        try:
            CODES.request(target, purpose="order check")
        except auth.LoginError as error:
            print(f"Guest code was not sent: {error}")

    if target:
        if background:
            threading.Thread(target=deliver, daemon=True).start()
        else:
            deliver()
    return {"email": target, "order_ids": [o["order_id"] for o in found]}


def finish(visitors, check: dict, code: str) -> list[str] | None:
    CODE_TRIES.use(*visitors)
    if check["email"] and CODES.verify(check["email"], code):
        return check["order_ids"]
    return None


def verified_orders(order_ids: list[str]) -> list[dict]:
    return [o for o in _orders() if o["order_id"] in order_ids]
