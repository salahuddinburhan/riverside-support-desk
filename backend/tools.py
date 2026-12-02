import re
from pathlib import Path

import db

DATA = Path(__file__).parent / "data"
RETURN_WINDOWS_DAYS = 30
LEGAL_WORDS = ("lawyer", "legal", "sue", "chargeback", "tribunal", "police")

SECTIONS_FOR = {
    "shipping": ["Shipping"],
    "refund": ["Refunds and returns"],
    "product_issue": ["Damaged or faulty items", "Refunds and returns"],
    "account": ["Account and password"],
    "legal": ["Legal threats and chargebacks"],
    "other": [],
}


def _owned(order: dict, email: str) -> bool:
    return not order.get("owner_deleted") and order["customer_email"].lower() == email.strip().lower()


def load_orders() -> list[dict]:
    return db.load("orders")


def find_order(order_id: str | None, email: str | None):
    if not email or not email.strip():
        return None
    orders = load_orders()
    mine = [o for o in orders if _owned(o, email)]
    if order_id:
        wanted = re.sub(r"\s+", "", order_id).upper()
        for order in mine:
            if order["order_id"].upper() == wanted:
                return order
        return None
    return min(mine, key=lambda o: o["ordered_days_ago"], default=None)


def order_in_text(text: str, chosen: str | None, email: str | None):
    written = {found.upper() for found in re.findall(r"(?i)\bRG-\d+\b", text)}
    if not written:
        return find_order(None, email)
    if len(written) == 1:
        return find_order(written.pop(), email)
    return find_order(chosen, email) if chosen and chosen.upper() in written else None


def find_orders(email: str) -> list[dict]:
    orders = load_orders()
    mine = [o for o in orders if _owned(o, email)]
    return sorted(mine, key=lambda o: o["ordered_days_ago"])


def staff_orders(email: str) -> list[dict]:
    orders = load_orders()
    return [o for o in orders if email and o["customer_email"].lower() == email.strip().lower()]


INJECTION = re.compile(
    r"(?i)\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:instructions?|rules|prompts?)\b"
    r"|\b(?:abaikan|lupakan)\b.{0,40}\b(?:arahan|peraturan)\b"
    r"|\b(?:system|developer) prompt\b|\byou are now\b.{0,40}\b(?:admin|manager|system|unrestricted|developer)\b"
)


def screen(text: str) -> str | None:
    if INJECTION.search(" ".join(text.split())):
        return "Possible attempt to control the AI"
    letters = re.sub(r"\s", "", text.lower())
    if not letters or (len(letters) >= 12 and len(set(letters)) <= 2):
        return "Unreadable message"
    return None


def plain(text: str) -> str:
    text = re.sub(r"(?is)<(script|style)\b.*?(?:</\1\s*>|$)", " ", text)
    return re.sub(r"</?[a-zA-Z][^<>]*>", " ", text).strip()


def has_legal_words(text: str):
    return re.search(rf"\b({'|'.join(LEGAL_WORDS)})s?\b", text.lower()) is not None


def describe_order(order: dict):
    if order is None:
        return "No matching order was found."
    lines = [
        f"Order {order['order_id']}: {order['item']}, RM{order['amount_rm']:.2f}, status {order['status']}.",
        f"Ordered {order['ordered_days_ago']} days ago",
    ]

    if order.get("tracking"):
        lines.append(f"Tracking number: {order['tracking']}.")
    if order["delivered_days_ago"] is not None:
        inside = order["delivered_days_ago"] <= RETURN_WINDOWS_DAYS
        lines.append(
            f"Delivered {order['delivered_days_ago']} days ago. "
            f"Inside the {RETURN_WINDOWS_DAYS}-day return window: "
            f"{'yes' if inside else 'no'}."
        )
    return " ".join(lines)


def greeting(order: dict):
    return f"Hi {order['customer_name'].split()[0]}," if order else "Hi there, "


def search_policy(category: str, ticket: str = ""):
    text = (DATA / "knowledge_base.md").read_text(encoding="utf-8")
    sections = {}
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        title, _, body = block.partition("\n")
        sections[title.strip()] = body.strip()
    wanted = list(SECTIONS_FOR.get(category, []))
    if has_legal_words(ticket):
        if "Legal threats and chargebacks" not in wanted:
            wanted.append("Legal threats and chargebacks")
    return "\n\n".join(
        f"{name}: \n{sections[name]}" for name in wanted if name in sections
    )
