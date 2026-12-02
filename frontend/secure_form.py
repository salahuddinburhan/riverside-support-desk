import base64
import hmac
import json
import secrets

import streamlit as st
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CSS = """
form { display: flex; flex-direction: column; gap: .75rem; padding: 1rem; font-family: var(--st-font);
  border: 1px solid var(--st-border-color); border-radius: .5rem; color: var(--st-text-color); }
label { display: flex; flex-direction: column; gap: .25rem; font-size: .875rem; }
input { font: inherit; font-size: 1rem; padding: .5rem .75rem; border-radius: .5rem; color: inherit;
  border: 1px solid var(--st-border-color); background: var(--st-secondary-background-color); }
button { font: inherit; align-self: flex-start; padding: .5rem 1rem; border: 0; border-radius: .5rem;
  color: #fff; background: var(--st-primary-color); cursor: pointer; }
button:disabled { opacity: .5; cursor: wait; }
label.tick { flex-direction: row; align-items: flex-start; gap: .5rem; }
.row { display: flex; gap: .5rem; } .row input { flex: 1; min-width: 0; }
button.eye { color: inherit; background: var(--st-secondary-background-color); border: 1px solid var(--st-border-color); }
.wrong { color: var(--st-red-text-color, #b00020); font-size: .8rem; } .wrong:empty { display: none; }
p { margin: 0; color: var(--st-red-text-color, #b00020); }
"""

JS = r"""
const EMAIL = /^[^@\s,;<>"]+@[^@\s,;<>"]+\.[A-Za-z]{2,}$/;

function browserId() {
  try {
    let id = localStorage.getItem("rg_browser");
    if (!id) {
      id = toText(crypto.getRandomValues(new Uint8Array(32)));
      localStorage.setItem("rg_browser", id);
    }
    return id;
  } catch (error) { return ""; }
}

function showPassword(input, eye, show) {
  input.type = show ? "text" : "password";
  eye.textContent = show ? "Hide" : "Show";
}

function mistake(input) {
  if (input.type === "checkbox") return input.checked ? "" : "Please tick this box to continue.";
  const value = input.dataset.secret ? input.value : input.value.trim();
  if (!value) return "Please fill in this field.";
  if (input.type === "email" && !EMAIL.test(value)) return "Enter a valid email, such as name@example.com.";
  if ([...value].length < Number(input.dataset.min)) return `Use at least ${input.dataset.min} characters.`;
  return "";
}

const toBytes = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
const toText = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer)));

async function seal(data, values) {
  const rsa = await crypto.subtle.importKey("spki", toBytes(data.publicKey),
    { name: "RSA-OAEP", hash: "SHA-256" }, false, ["encrypt"]);
  const raw = crypto.getRandomValues(new Uint8Array(32));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const aes = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt"]);
  const plain = new TextEncoder().encode(JSON.stringify({ nonce: data.nonce, values }));
  return JSON.stringify({
    key: toText(await crypto.subtle.encrypt({ name: "RSA-OAEP" }, rsa, raw)),
    iv: toText(iv),
    body: toText(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, aes, plain)),
  });
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let form = parentElement.querySelector("form");
  if (!form) {
    form = document.createElement("form");
    form.noValidate = true;
    for (const field of data.fields) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      const wrong = document.createElement("span");
      wrong.className = "wrong";
      wrong.setAttribute("role", "alert");
      input.name = field.name;
      input.type = field.type;
      input.autocomplete = field.autocomplete || "off";
      if (field.type === "checkbox") {
        label.className = "tick";
        label.append(input, document.createTextNode(field.label));
        form.append(label, wrong);
        continue;
      }
      label.textContent = field.label;
      input.maxLength = 128;
      input.dataset.min = field.min || 1;
      const row = document.createElement("div");
      row.className = "row";
      row.appendChild(input);
      if (field.type === "password") {
        input.dataset.secret = "1";
        const eye = document.createElement("button");
        eye.type = "button";
        eye.className = "eye";
        eye.textContent = "Show";
        eye.setAttribute("aria-label", "Show " + field.label);
        eye.onclick = () => showPassword(input, eye, input.type === "password");
        row.appendChild(eye);
      }
      label.appendChild(row);
      form.append(label, wrong);
    }
    const problem = document.createElement("p");
    const button = document.createElement("button");
    button.type = "submit";
    button.textContent = data.button;
    form.append(problem, button);
    parentElement.appendChild(form);
  }
  const button = form.querySelector("button[type=submit]");
  button.disabled = false;
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    const problem = form.querySelector("p");
    let bad = null;
    for (const input of form.querySelectorAll("input")) {
      const message = mistake(input);
      input.closest("label").nextElementSibling.textContent = message;
      if (message && !bad) bad = input;
    }
    if (bad) { bad.focus(); return; }
    if (!window.crypto || !crypto.subtle) {
      problem.textContent = "Open this site with HTTPS or localhost. Nothing was sent.";
      return;
    }
    button.disabled = true;
    problem.textContent = "";
    try {
      const values = { ...Object.fromEntries(new FormData(form)), browser: browserId() };
      const sealed = await seal(data, values);
      form.querySelectorAll("input[data-secret]").forEach((input) => {
        input.value = "";
        showPassword(input, input.nextElementSibling, false);
      });
      setTriggerValue("sealed", sealed);
    } catch (error) {
      problem.textContent = "The form could not be encrypted. Nothing was sent.";
      button.disabled = false;
    }
  };
}
"""

_component = st.components.v2.component("secure_form", css=CSS, js=JS)

EMAIL = {"name": "email", "label": "Email", "type": "email", "autocomplete": "username"}
NAME = {"name": "name", "label": "Name", "type": "text", "autocomplete": "name"}
STAFF_ID = {"name": "staff_id", "label": "Staff ID", "type": "text", "autocomplete": "username"}
PASSWORD = {"name": "password", "label": "Password", "type": "password", "autocomplete": "current-password"}
NEW = {"name": "password", "label": "New password (at least 8 characters)", "type": "password", "autocomplete": "new-password", "min": 8}
CONSENT = {
    "name": "consent",
    "label": "I have read the notice and agree to AI processing of my chats and tickets. / Saya telah membaca notis dan bersetuju dengan pemprosesan AI bagi sembang dan tiket saya.",
    "type": "checkbox",
}
REPEAT = {"name": "repeat", "label": "Repeat password", "type": "password", "autocomplete": "new-password"}


@st.cache_resource
def _private_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=3072)


@st.cache_resource
def _public_key() -> str:
    der = _private_key().public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.b64encode(der).decode()


def unseal(sealed: str, nonce: str) -> dict | None:
    try:
        box = {k: base64.b64decode(v) for k, v in json.loads(sealed).items()}
        key = _private_key().decrypt(
            box["key"],
            padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None),
        )
        data = json.loads(AESGCM(key).decrypt(box["iv"], box["body"], None))
        if not hmac.compare_digest(data["nonce"], nonce):
            return None
        return {str(k): str(v) for k, v in data["values"].items()}
    except (ValueError, KeyError, TypeError, AttributeError, InvalidTag):
        return None


def show(key: str, button: str, fields: list[dict]) -> dict | None:
    name = f"nonce_{key}"
    nonce = st.session_state.setdefault(name, secrets.token_urlsafe(16))
    result = _component(
        key=key,
        data={"publicKey": _public_key(), "nonce": nonce, "button": button, "fields": fields},
        on_sealed_change=lambda: None,
    )
    if not result.sealed:
        return None
    st.session_state[name] = secrets.token_urlsafe(16)
    values = unseal(result.sealed, nonce)
    if values is None or any(f["name"] not in values for f in fields if f["type"] != "checkbox"):
        return {}
    return values
