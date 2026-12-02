import hashlib
import hmac
import os
import secrets
import threading
import time
from pathlib import Path

import auth
import gmail_tool
import db
import privacy

TABLE = "customers"
MIN_PASSWORD, MAX_PASSWORD = 8, 128
MAX_WRONG, WRONG_SECONDS = 3, 60
EXISTS_MESSAGE = "email existed in the system. Please Log in."
CODE_EVERY_SECONDS = 10 * 60
RESET_LINK_SECONDS = 30 * 60
RESET_EVERY_SECONDS = 24 * 60 * 60


def _load() -> list[dict]:
    return db.load(TABLE)


def _change(edit):
    return db.change(TABLE, edit)


def _find(data, email):
    return next((a for a in data if a["email"] == email), None)


def get(email: str) -> dict | None:
    return _find(_load(), email.strip().lower())


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def _matches(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest)


_DUMMY = hash_password(secrets.token_hex(16))


class EmailExists(auth.LoginError):
    pass


def check_new_password(password: str, repeat: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise auth.LoginError(f"The password must have {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
    if password != repeat:
        raise auth.LoginError("The two passwords are different.")


class SignInGuard:

    def __init__(self, now=time.time):
        self.now, self.wrong, self.lock = now, {}, threading.Lock()

    def attempt(self, who: str, check) -> bool:
        with self.lock:
            now = self.now()
            recent = [t for t in self.wrong.get(who, []) if now - t < WRONG_SECONDS]
            if len(recent) >= MAX_WRONG:
                raise auth.LoginError("Too many wrong passwords. Please wait one minute.")
            self.wrong[who] = recent + [now]
        if check():
            with self.lock:
                self.wrong.pop(who, None)
            return True
        return False


def password_ok(email: str, password: str) -> bool:
    account = get(email)
    ok = _matches(password[:MAX_PASSWORD], account["password_hash"] if account else _DUMMY)
    return ok and account is not None


def new_consent() -> dict:
    return {"at": int(time.time()), "version": privacy.NOTICE_VERSION}


def has_consent(account: dict | None) -> bool:
    consent = (account or {}).get("ai_consent")
    return bool(consent and consent["version"] == privacy.NOTICE_VERSION)


def set_consent(email: str, agreed: bool) -> None:
    def edit(data):
        account = _find(data, email)
        if account:
            account["ai_consent"] = new_consent() if agreed else None

    _change(edit)


def prepare(name: str, email: str, password: str, repeat: str, consent: bool) -> dict:
    if consent is not True:
        raise auth.LoginError("AI consent is required to create an account. No account was created.")
    name, email = " ".join(name.split()), auth.clean_email(email)
    if not name or len(name) > 80:
        raise auth.LoginError("Enter your name (at most 80 characters).")
    check_new_password(password, repeat)
    if get(email):
        raise EmailExists(EXISTS_MESSAGE)
    return {
        "name": name,
        "email": email,
        "password_hash": hash_password(password),
        "ai_consent": new_consent(),
    }


def create(prepared: dict) -> None:
    if not has_consent(prepared):
        raise auth.LoginError("AI consent is required to create an account.")

    def edit(data):
        if _find(data, prepared["email"]):
            raise EmailExists(EXISTS_MESSAGE)
        data.append({**prepared, "created_at": int(time.time()), "last_reset_request": None, "reset": None})

    _change(edit)


def remove(email: str) -> None:
    def edit(data):
        data[:] = [a for a in data if a["email"] != email]

    _change(edit)


def request_reset(email: str, send=None, now=time.time, background=True) -> None:
    email, token, when = auth.clean_email(email), secrets.token_urlsafe(32), now()
    digest = hashlib.sha256(token.encode()).hexdigest()

    def edit(data):
        account = _find(data, email)
        if not account:
            return False
        last = account.get("last_reset_request")
        if last is not None and when - last < RESET_EVERY_SECONDS:
            return False
        account["last_reset_request"] = when
        account["reset"] = {"token_hash": digest, "expires": when + RESET_LINK_SECONDS}
        return True

    if not _change(edit):
        return

    def deliver():
        url = os.environ.get("PORTAL_URL", "http://localhost:8501").rstrip("/")
        try:
            (send or gmail_tool.send_email)(
                email,
                "Reset your Riverside Gadgets password",
                f"Open this link to change your password:\n{url}/?reset={token}\n\n"
                "It expires in 30 minutes and works once. If you did not ask for it, ignore this e-mail.",
            )
        except gmail_tool.MailError as error:
            print(f"Reset e-mail was not sent: {error}")

            def undo(data):
                account = _find(data, email)
                if account and (account.get("reset") or {}).get("token_hash") == digest:
                    account["reset"] = account["last_reset_request"] = None

            _change(undo)

    if background:
        threading.Thread(target=deliver, daemon=True).start()
    else:
        deliver()


def _by_token(data, token, when):
    digest = hashlib.sha256(token.encode()).hexdigest()
    for account in data:
        reset = account.get("reset")
        if reset and hmac.compare_digest(reset["token_hash"], digest) and when <= reset["expires"]:
            return account
    return None


def reset_link_valid(token: str, now=time.time) -> bool:
    return _by_token(_load(), token, now()) is not None


def finish_reset(token: str, password: str, repeat: str, now=time.time) -> str:
    check_new_password(password, repeat)
    new_hash = hash_password(password)

    def edit(data):
        account = _by_token(data, token, now())
        if not account:
            raise auth.LoginError("This link has expired or was already used.")
        account["password_hash"], account["reset"] = new_hash, None
        account["browsers"] = []
        return account["email"]

    return _change(edit)


def change_password(email: str, password: str, repeat: str) -> None:
    check_new_password(password, repeat)
    new_hash = hash_password(password)

    def edit(data):
        account = _find(data, email)
        if not account:
            raise auth.LoginError("This account does not exist.")
        account["password_hash"], account["reset"] = new_hash, None
        account["browsers"] = []

    _change(edit)


def _browser_hash(browser: str) -> str | None:
    return hashlib.sha256(browser.encode()).hexdigest() if browser and 40 <= len(browser) <= 100 else None


def remember_browser(email: str, browser: str, now=time.time) -> None:
    digest, when = _browser_hash(browser), now()
    if not digest:
        return

    def edit(data):
        account = _find(data, email)
        if account:
            fresh = [
                b
                for b in account.get("browsers", [])
                if when - b["code_at"] < CODE_EVERY_SECONDS and b["id_hash"] != digest
            ]
            account["browsers"] = fresh + [{"id_hash": digest, "code_at": when}]

    _change(edit)


def seed_login_allowed(account: dict | None) -> bool:
    return bool(account and account.get("seed")) and os.environ.get("ALLOW_SEED_LOGIN", "").lower() == "true"


def code_needed(email: str, browser: str, now=time.time) -> bool:
    digest, account = _browser_hash(browser), get(email)
    if seed_login_allowed(account):
        return False
    if not digest or not account:
        return True
    return not any(
        hmac.compare_digest(b["id_hash"], digest) and 0 <= now() - b["code_at"] < CODE_EVERY_SECONDS
        for b in account.get("browsers", [])
    )


class Sessions:

    def __init__(self):
        self.tokens, self.lock = {}, threading.Lock()

    def start(self, email: str) -> str:
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.tokens[token] = email
        return token

    def valid(self, token: str | None, email: str) -> bool:
        return token is not None and self.tokens.get(token) == email

    def end_all(self, email: str) -> None:
        with self.lock:
            self.tokens = {t: e for t, e in self.tokens.items() if e != email}


GUARD = SignInGuard()
SIGNUP_CHECKS = auth.Limiter(most=10, total=100)
SESSIONS = Sessions()
