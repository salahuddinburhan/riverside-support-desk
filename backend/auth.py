import hashlib
import hmac
import secrets
import threading
import time

import gmail_tool

CODE_SECONDS = 5 * 60
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
MAX_PER_EMAIL_HOUR = 10
MAX_TOTAL_HOUR = 50


class LoginError(Exception):
    pass


class Limiter:

    def __init__(self, most: int, total: int, now=time.time):
        self.most, self.total, self.now = most, total, now
        self.used, self.lock = [], threading.Lock()

    def use(self, *visitors) -> None:
        who = {v for v in visitors if v}
        with self.lock:
            now = self.now()
            self.used = [(w, t) for w, t in self.used if now - t < 3600]
            if len(self.used) >= self.total or any(
                sum(v in w for w, _ in self.used) >= self.most for v in who
            ):
                raise LoginError("Too many tries. Please try again later.")
            self.used.append((who, now))


def clean_email(email: str) -> str:
    try:
        return gmail_tool.check_address(email).lower()
    except gmail_tool.MailError:
        raise LoginError("Enter one valid e-mail address.") from None


def _hash(salt: bytes, code: str) -> bytes:
    return hashlib.sha256(salt + code.encode()).digest()


class CodeStore:

    def __init__(self, send=None, now=time.time):
        self.send, self.now = send, now
        self.codes, self.sent = {}, []
        self.lock = threading.Lock()

    def request(self, email: str, purpose: str = "login") -> None:
        email, now = clean_email(email), self.now()
        with self.lock:
            self.sent = [(e, t) for e, t in self.sent if now - t < 3600]
            mine = [t for e, t in self.sent if e == email]
            if mine and now - mine[-1] < RESEND_SECONDS:
                raise LoginError("Please wait one minute before asking for another code.")
            if len(mine) >= MAX_PER_EMAIL_HOUR or len(self.sent) >= MAX_TOTAL_HOUR:
                raise LoginError("Too many codes were requested. Please try again later.")
            code, salt = f"{secrets.randbelow(1_000_000):06d}", secrets.token_bytes(16)
            self.sent.append((email, now))
            self.codes[email] = [salt, _hash(salt, code), now + CODE_SECONDS, MAX_ATTEMPTS]
        send = self.send or gmail_tool.send_email
        try:
            send(
                email,
                f"Your Riverside Gadgets {purpose} code",
                f"Your {purpose} code is {code}\n\nIt expires in 5 minutes and works once. "
                "Do not share it. If you did not ask for it, ignore this e-mail.",
            )
        except gmail_tool.MailError:
            with self.lock:
                self.codes.pop(email, None)
            raise LoginError("The code could not be sent. Please try again later.") from None

    def waiting(self, email: str) -> bool:
        entry = self.codes.get(email)
        return bool(entry) and self.now() <= entry[2] and entry[3] > 0

    def verify(self, email: str, code: str) -> bool:
        email = clean_email(email)
        with self.lock:
            entry = self.codes.get(email)
            if not entry:
                return False
            salt, digest, expires, left = entry
            if self.now() > expires or left <= 0:
                del self.codes[email]
                return False
            entry[3] -= 1
            if hmac.compare_digest(digest, _hash(salt, code.strip())):
                del self.codes[email]
                return True
            return False


CODES = CodeStore()
