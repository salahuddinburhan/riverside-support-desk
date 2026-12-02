import os
import re

import redaction

NOTICE_VERSION = "draft-4"
EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
HELLO = re.compile(r"\b((?:Hi|Hello|Dear)\s+)[A-Z][\w'-]*")
MASK = "[email hidden]"

SIGNUP_EN = """
**AI is part of every service here, so an account needs your agreement to AI processing.** If you do not agree, no account is created. You can contact a person instead: {contact}.

**What is used:** your chat messages, your support tickets, and the facts of your orders (order number, item, price, status, dates and tracking).

**Why:** so AI can answer your questions in the chat, and so AI can read your tickets and draft replies. Cases that do not need a person are answered by e-mail automatically; a person approves the others. An important chat message becomes a ticket automatically. This covers AI chat **and** tickets, and you are not asked again each time.

**Who receives it:** OpenAI (creates the answers) and Langfuse (records how the AI ran). They may process it outside Malaysia. E-mail addresses, and the names, IC, phone, card and passport numbers and addresses we can recognise, are hidden before they receive anything.

**How long:** this website clears a chat when you leave it, and keeps tickets so it can reply. OpenAI and Langfuse may keep their copies under their own rules.

**Your rights:** you can withdraw your agreement in your profile, and ask the shop to access or correct your data. Without it the account cannot be used: you will be offered account deletion, and a person finishes any open ticket without AI. When an account is deleted, order and ticket records stay for analysis without your name, e-mail and messages. Open tickets and unfinished orders keep them until they are finished.

Do not type your IC number, passwords or bank details.
"""

SIGNUP_BM = """
**AI ialah sebahagian daripada setiap perkhidmatan di sini, jadi akaun memerlukan persetujuan anda terhadap pemprosesan AI.** Jika anda tidak bersetuju, akaun tidak akan dicipta. Anda boleh menghubungi pekerja: {contact}.

**Data yang digunakan:** mesej sembang, tiket sokongan dan butiran pesanan anda (nombor pesanan, barang, harga, status, tarikh dan penjejakan).

**Tujuan:** supaya AI dapat menjawab soalan anda dalam sembang, dan AI boleh membaca tiket serta merangka jawapan. Kes yang tidak memerlukan pekerja dijawab melalui e-mel secara automatik; kes lain diluluskan oleh pekerja. Mesej sembang yang penting menjadi tiket secara automatik. Ini meliputi sembang AI **dan** tiket, dan anda tidak akan ditanya setiap kali.

**Penerima:** OpenAI (menjana jawapan) dan Langfuse (merekod operasi AI). Data mungkin diproses di luar Malaysia. Alamat e-mel, serta nama, nombor IC, telefon, kad dan pasport dan alamat yang dapat dikenali, disembunyikan sebelum dihantar kepada mereka.

**Tempoh simpanan:** laman ini memadam sembang apabila anda meninggalkannya, dan menyimpan tiket untuk membalas. OpenAI dan Langfuse mungkin menyimpan salinan mengikut peraturan mereka sendiri.

**Hak anda:** anda boleh menarik balik persetujuan dalam profil, dan meminta kedai memberi akses kepada data anda atau membetulkannya. Tanpa persetujuan, akaun tidak boleh digunakan: anda akan ditawarkan pemadaman akaun, dan pekerja menyelesaikan tiket yang belum selesai tanpa AI. Apabila akaun dipadam, rekod pesanan dan tiket disimpan untuk analisis tanpa nama, e-mel dan mesej anda. Tiket dan pesanan yang belum selesai mengekalkannya sehingga selesai.

Jangan taip nombor IC, kata laluan atau butiran bank.
"""

GUEST_EN = """
**What is used:** the messages you type here and, only after you verify by an e-mailed code, the facts of that order.

**Why:** so an AI assistant can answer you. **Who receives it:** OpenAI (creates the answer) and Langfuse (records how the AI ran). They may process it outside Malaysia. E-mail addresses, and the names, IC, phone, card and passport numbers and addresses we can recognise, are hidden before they receive anything.

**How long:** this website clears the chat when you press End AI session or leave. OpenAI and Langfuse may keep their copies under their own rules.

Agreeing is optional and covers this chat only. Do not type your IC number, passwords or bank details. You may ask the shop to access or correct your data.
"""

GUEST_BM = """
**Data yang digunakan:** mesej yang anda taip di sini dan, hanya selepas anda disahkan melalui kod e-mel, butiran pesanan tersebut.

**Tujuan:** supaya pembantu AI dapat menjawab anda. **Penerima:** OpenAI (menjana jawapan) dan Langfuse (merekod operasi AI). Data mungkin diproses di luar Malaysia. Alamat e-mel, serta nama, nombor IC, telefon, kad dan pasport dan alamat yang dapat dikenali, disembunyikan sebelum dihantar kepada mereka.

**Tempoh simpanan:** laman ini memadam sembang apabila anda menekan End AI session atau meninggalkan laman. OpenAI dan Langfuse mungkin menyimpan salinan mengikut peraturan mereka sendiri.

Persetujuan adalah pilihan dan untuk sembang ini sahaja. Jangan taip nombor IC, kata laluan atau butiran bank. Anda boleh meminta kedai memberi akses kepada data anda atau membetulkannya.
"""


def contact() -> str:
    return os.environ.get("SUPPORT_CONTACT", "").strip() or "the shop's support team"


def mask_text(text: str) -> str:
    return EMAIL.sub(MASK, text)


def mask_data(data):
    if data is None or isinstance(data, (bool, int, float)):
        return data
    if isinstance(data, str):
        return HELLO.sub(r"\1[name]", redaction.redact(mask_text(data)))
    if isinstance(data, dict):
        return {
            mask_text(str(k)): "[name]" if k == "customer_name" else mask_data(v) for k, v in data.items()
        }
    if isinstance(data, (list, tuple, set)):
        return [mask_data(v) for v in data]
    if hasattr(data, "model_dump"):
        return mask_data(data.model_dump())
    return mask_data(str(data))


def partly_masked(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"
