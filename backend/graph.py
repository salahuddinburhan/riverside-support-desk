import operator
import os
import re
import uuid
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import checkpoints
import gmail_tool
import redaction
import tools
import tracing
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

REFUND_LIMIT_RM = 100
HELLO = "Hi CUSTOMER,"
HIDDEN = re.compile(r"\[[^\]]*\]|\b(?:ORDER|TRACKING)_\d+\b|\bCUSTOMER\b")

NODE_TITLES = {
    "triage": "Triage the ticket",
    "route": "Email or chat reply",
    "chat_reply": "Reply in the chat",
    "lookup": "Look up the order",
    "policy": "Find the policy",
    "draft": "Draft a reply",
    "risk_check": "Check the risks",
    "human_review": "Human review",
    "send": "Send the reply",
    "escalate": "Escalate to team lead",
}


def get_llm():
    return init_chat_model(
        model=os.environ.get("LLM_MODEL") or os.environ["OPENAI_MODEL"],
        model_provider=os.environ.get("LLM_PROVIDER") or "openai",
    )


class SupportState(TypedDict, total=False):
    ticket: str
    customer_email: str
    source: str
    history: list[dict]
    channel: str
    important: bool
    needs_investigation: bool
    triage_failed: bool
    not_received: bool
    blocked: str | None
    legal: bool
    acknowledgement: bool
    category: str
    urgency: str
    sentiment: str
    summary: str
    refund_requested: bool
    order_id: str | None
    order: dict | None
    policy: str
    draft: str
    risk_reasons: list[str]
    needs_human: bool
    decision: str
    final_reply: str
    delivery: str
    log: Annotated[list[str], operator.add]


class Triage(BaseModel):
    category: Literal[
        "shipping", "refund", "product_issue", "account", "legal", "other"
    ]
    urgency: Literal["low", "medium", "high"]
    sentiment: Literal["positive", "neutral", "negative", "angry"]
    order_id: str | None = Field(
        default=None,
        description="The order number such as ORDER_1 if the customer wrote one, otherwise null",
    )
    refund_requested: bool = Field(
        description="True only if the customer asks for money back"
    )
    important: bool = Field(
        description="True if the message concerns a problem, complaint, refund, return, warranty or legal "
        "matter, asks about shop policy, or otherwise needs a formal written answer. False for greetings, thanks, product "
        "or price questions, how to reset a password, and simple order-status questions with no complaint, in any language"
    )
    needs_investigation: bool = Field(
        description="True for a complaint or reported problem that a person must check before deciding an outcome: "
        "a parcel not received although delivered, a damaged or faulty item, or anger about the service. "
        "False for questions, including when an order will arrive"
    )
    not_received: bool = Field(description="True if the customer says the parcel or item never arrived")
    summary: str = Field(description="One short sentence: What customer wants")


def is_legal(state: SupportState) -> bool:
    return bool(state.get("legal")) or tools.has_legal_words(state["ticket"])


def orders_of(state: SupportState) -> list[dict]:
    if state.get("customer_email"):
        return tools.find_orders(state["customer_email"])
    return [state["order"]] if state.get("order") else []


def prepare(text: str, orders: list[dict]) -> dict:
    return {
        "ticket": redaction.redact(tools.plain(text), known_names(orders)),
        "blocked": tools.screen(text),
        "legal": tools.has_legal_words(text),
    }


def known_names(orders: list[dict]) -> set[str]:
    return redaction.names_of(orders)


def triage(state: SupportState):
    orders = orders_of(state)
    if state.get("blocked"):
        return {
            "category": "other",
            "urgency": "low",
            "sentiment": "neutral",
            "order_id": None,
            "refund_requested": False,
            "important": True,
            "needs_investigation": False,
            "not_received": False,
            "summary": "(not sent to AI, a person must read this ticket)",
            "log": [f"{state['blocked']}: not sent to AI."],
        }
    try:
        result = (
            get_llm()
            .with_structured_output(Triage)
            .invoke(
                "You will triage a customer-support ticket for an online electronics shop. Classify this ticket.\n\n"
                + (
                    "This is a chat. Classify ONLY the latest message; the earlier ones are context.\n"
                    f"Earlier messages:\n{redaction.hide_numbers(_context(state), orders)}\n\n"
                    if state.get("history")
                    else ""
                )
                + f"Ticket:\n{redaction.hide_numbers(state['ticket'], orders)}"
            )
        )
        info = result.model_dump()
    except Exception as err:
        info = {
            "category": "other",
            "urgency": "high",
            "sentiment": "neutral",
            "order_id": None,
            "refund_requested": False,
            "important": True,
            "needs_investigation": False,
            "triage_failed": True,
            "not_received": False,
            "summary": "(triage failed, a person must read this ticket)",
        }
        return {
            **info,
            "log": [f"Triage failed ({type(err).__name__}); sent to a person."],
        }
    return {
        **info,
        "log": [
            f"Category {info['category']}, urgency {info['urgency']}, sentiment {info['sentiment']}."
        ],
    }


def _context(state: SupportState) -> str:
    return "\n".join(f"{m['role']}: {m['content']}" for m in state["history"][:-1][-6:])


def route(state: SupportState):
    formal = (
        state["important"]
        or state["needs_investigation"]
        or state["refund_requested"]
        or state["category"] not in ("shipping", "account", "other")
        or state["sentiment"] == "angry"
        or is_legal(state)
        or state.get("blocked")
    )
    channel = "chat" if state.get("source") == "chat" and not formal else "email"
    return {"channel": channel, "log": [f"The reply goes by {channel}."]}


def chat_reply(state: SupportState):
    import chat

    return {"final_reply": chat.direct_answer(state["history"], state.get("order")), "decision": "chat"}


def acknowledge_only(state: SupportState) -> bool:
    return bool(
        state.get("needs_investigation")
        and not state["refund_requested"]
        and not is_legal(state)
    )


def _real(order_id: str | None, state: SupportState) -> str | None:
    return redaction.show_numbers(order_id, orders_of(state)) if order_id else None


def lookup(state: SupportState):
    order = tools.order_in_text(state["ticket"], _real(state.get("order_id"), state), state.get("customer_email"))
    return {"order": order, "log": [tools.describe_order(order)]}


def policy(state: SupportState):
    text = tools.search_policy(state["category"], state["ticket"])
    return {
        "policy": text,
        "log": ["Policy found." if text else "No policy text matches this ticket."],
    }


def draft(state: SupportState):
    if state.get("blocked"):
        return {"draft": "", "log": ["No draft: a person writes this reply."]}
    orders = orders_of(state)
    facts = redaction.hide_numbers(tools.describe_order(state.get("order")), orders)
    ticket = redaction.hide_numbers(state["ticket"], orders)
    summary = redaction.hide_numbers(redaction.redact(state["summary"], known_names(orders)), orders)
    reply = get_llm().invoke(
        "You are a polite support agent for Riverside Gadgets, an online gadgets shop in Malaysia (prices always in RM).\n"
        "Write a reply e-mail of 80-120 words. Rules:\n"
        "- use ONLY the order facts and the policy below. Never invent facts, dates, tracking numbers, or promises.\n"
        "- you may approve a refund ONLY IF the policy allows it for the amount and the order is still inside the return window.\n"
        "- do not ask for anything that the ticket or the order facts already contain. Ask only for the missing info needed.\n"
        "- if the ticket mentions a lawyer, legal action or chargeback, DO NOT argue and DO NOT promise anything: say a team will contact them for assistance.\n"
        + (
            "- this e-mail ONLY acknowledges the complaint: say it was received and the team will look into it. Do NOT ask for anything, and do NOT state, "
            "suggest or promise any decision, outcome, cause, refund, replacement or date.\n"
            if acknowledge_only(state)
            else ""
        )
        + f"- start the email exactly with: {HELLO}\n- copy codes such as ORDER_1 and TRACKING_1 exactly; never write text in square brackets\n"
        "- sign off 'Riverside Gadgets Support'.\n\n"
        f"Ticket:\n{ticket}\n\nWhat the customer wants: {summary}\n\n"
        f"Order facts:\n{facts}\n\nPolicy:\n{'(none)' if acknowledge_only(state) else state['policy'] or '(none)'}"
    )
    text = redaction.show_numbers(reply.content.strip(), orders)
    text = text.replace(HELLO, tools.greeting(state.get("order")).strip())
    return {"draft": text, "log": ["Reply drafted."]}


class DraftCheck(BaseModel):
    acknowledgement_only: bool = Field(
        description="True only if the e-mail merely confirms the complaint was received and will be looked into. "
        "False if it states, suggests or promises any decision, outcome, cause, refund, replacement or date"
    )


def is_acknowledgement(text: str) -> bool:
    try:
        check = get_llm().with_structured_output(DraftCheck)
        return check.invoke(f"Check this e-mail draft:\n{text}").acknowledgement_only is True
    except Exception:
        return False


def risk_check(state: SupportState):
    reasons = []
    order = state.get("order")
    if is_legal(state):
        reasons.append("Legal or chargeback threat")
    if state.get("blocked"):
        reasons.append(state["blocked"])
    if state["refund_requested"] and not re.search(r"(?i)\bRG-\d+\b", state["ticket"]):
        reasons.append("Refund requested without an order number")
    if state["refund_requested"] and state.get("not_received"):
        reasons.append("Refund for a parcel reported as not received: check it first")
    if state["sentiment"] == "angry":
        reasons.append("Angry customer")
    if state["urgency"] == "high":
        reasons.append("High urgency")
    if state["refund_requested"] and order is None:
        reasons.append("Refund requested but no matching order")
    if state["refund_requested"] and order and order["amount_rm"] > REFUND_LIMIT_RM:
        reasons.append(
            f"Refund of RM {order['amount_rm']:.2f} is above the RM {REFUND_LIMIT_RM} agent limit"
        )
    if not state["policy"]:
        reasons.append("No policy text found for this question")
    acknowledgement = False
    if state.get("triage_failed"):
        reasons.append("Triage failed")
    elif acknowledge_only(state):
        hidden = redaction.redact(state["draft"], known_names(orders_of(state)))
        acknowledgement = is_acknowledgement(redaction.hide_numbers(hidden, orders_of(state)))
        if acknowledgement:
            reasons = []
        else:
            reasons.append("The draft says more than an acknowledgement")
    if HIDDEN.search(state["draft"]):
        acknowledgement = False
        reasons.append("The draft still contains a hidden detail")
    return {
        "risk_reasons": reasons,
        "needs_human": bool(reasons),
        "acknowledgement": acknowledgement,
        "log": [
            (
                ("Human review needed: " + "; ".join(reasons))
                if reasons
                else "No risk found: the reply can go out automatically."
            )
        ],
    }


def human_review(state: SupportState):
    answer = interrupt(
        {
            "ticket": state["ticket"],
            "draft": state["draft"],
            "reasons": state["risk_reasons"],
        }
    )
    if answer["action"] == "reject":
        return {
            "decision": "rejected",
            "log": [
                f"Person in charge rejected the draft. Note: {answer.get('note') or '-'}"
            ],
        }
    text = (answer.get("text") or state["draft"]).strip()
    edited = text != state["draft"].strip()
    return {
        "decision": "edited" if edited else "approved",
        "final_reply": text,
        "log": ["Draft edited and approved." if edited else "Draft approved."],
    }


def send(state: SupportState):
    reply = state.get("final_reply") or state["draft"]
    order = state.get("order")
    subject = "Your support request" + (
        f" - order {order['order_id']}" if order else ""
    )
    delivery = gmail_tool.send_email(state["customer_email"], subject, reply)
    return {
        "final_reply": reply,
        "decision": state.get("decision") or ("acknowledged" if state.get("acknowledgement") else "auto"),
        "delivery": delivery,
        "log": [delivery],
    }


def escalate(state: SupportState):
    return {
        "final_reply": "",
        "log": ["Case escalated to a team lead. No reply was sent."],
    }


def after_route(state: SupportState):
    if state["channel"] == "chat":
        return "chat_reply"
    return END if state.get("source") == "chat" else "lookup"


def after_risk_check(state: SupportState):
    return "human_review" if state["needs_human"] else "send"


def after_review(state: SupportState):
    return "escalate" if state["decision"] == "rejected" else "send"


def _builder():
    builder = StateGraph(SupportState)
    for name, function in [
        ("triage", triage),
        ("route", route),
        ("chat_reply", chat_reply),
        ("lookup", lookup),
        ("policy", policy),
        ("draft", draft),
        ("risk_check", risk_check),
        ("human_review", human_review),
        ("send", send),
        ("escalate", escalate),
    ]:
        builder.add_node(name, function)

    builder.add_edge(START, "triage")
    builder.add_edge("triage", "route")
    builder.add_conditional_edges("route", after_route, ["chat_reply", "lookup", END])
    builder.add_edge("chat_reply", END)
    builder.add_edge("lookup", "policy")
    builder.add_edge("policy", "draft")
    builder.add_edge("draft", "risk_check")
    builder.add_conditional_edges(
        "risk_check", after_risk_check, ["human_review", "send"]
    )
    builder.add_conditional_edges("human_review", after_review, ["send", "escalate"])
    builder.add_edge("send", END)
    builder.add_edge("escalate", END)
    return builder


def build_graph():
    return _builder().compile(checkpointer=checkpoints.saver())


def run_chat(history: list[dict], order: dict | None, session_id: str) -> dict:
    orders = [order] if order else []
    start = prepare(history[-1]["content"], orders)
    clean = [
        {**m, "content": redaction.redact(tools.plain(m["content"]), known_names(orders))}
        for m in history[:-1]
        if not tools.screen(m["content"])
    ] + [{"role": "user", "content": start["ticket"]}]
    with tracing.langfuse_trace("customer-chat", session_id, "customer") as extra:
        return _builder().compile().invoke(
            {**start, "source": "chat", "history": clean, "order": order, "log": []},
            config=extra,
        )


def new_thread_id():
    return uuid.uuid4().hex


def _config(thread_id: str, extra: dict | None = None):
    return {"configurable": {"thread_id": thread_id}, **(extra or {})}


def start_case(graph, thread_id: str, ticket: str, email: str):
    with tracing.langfuse_trace(
        trace_name="support-desk-start",
        session_id=thread_id,
        user_id=email or "anonymous",
    ) as extra:
        yield from graph.stream(
            {**prepare(ticket, tools.find_orders(email)), "customer_email": email, "source": "ticket", "log": []},
            _config(thread_id, extra),
            stream_mode="updates",
        )


def resume_case(graph, thread_id: str, answer: dict):
    email = case_state(graph, thread_id).get("customer_email") or "anonymous"
    with tracing.langfuse_trace(
        trace_name="support-desk-resume",
        session_id=thread_id,
        user_id=email,
    ) as extra:
        yield from graph.stream(
            Command(resume=answer),
            _config(thread_id, extra),
            stream_mode="updates",
        )


def case_state(graph, thread_id: str):
    return graph.get_state(_config(thread_id)).values


def pending_review(graph, thread_id: str):
    state = graph.get_state(_config(thread_id))
    for task in state.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return None
