import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "backend"), str(HERE)]

import gmail_tool
import graph as support
import report
import tools
import tracing
from langgraph.checkpoint.memory import InMemorySaver

seen, usage = [], {"input": 0, "output": 0}


class Watched:
    def __init__(self, inner, shape=None):
        self.inner, self.shape = inner, shape

    def with_structured_output(self, shape):
        return Watched(self.inner.with_structured_output(shape, include_raw=True), shape)

    def invoke(self, prompt, *args, **kwargs):
        seen.append(str(prompt))
        answer = self.inner.invoke(prompt, *args, **kwargs)
        raw = answer["raw"] if self.shape else answer
        used = raw.usage_metadata or {}
        usage["input"] += used.get("input_tokens", 0)
        usage["output"] += used.get("output_tokens", 0)
        if not self.shape:
            return answer
        if answer["parsed"] is None:
            raise ValueError("the model gave no structured answer")
        return answer["parsed"]


def fake_mail(*args):
    return "Not sent: evaluation."


def run_case(case: dict) -> dict:
    seen.clear()
    usage.update(input=0, output=0)
    started = time.time()
    orders = tools.load_orders()
    owner = next(o for o in orders if o["order_id"] == case["customer"])
    order = next((o for o in orders if o["order_id"] == case["order"]), None)
    text, values, route, error = case["text"], {}, "error", None
    try:
        if tools.screen(text) == "Unreadable message":
            route = "blocked"
        else:
            values = support.run_chat([{"role": "user", "content": text}], order, "evaluation")
            route = "chat"
            if values["channel"] != "chat":
                if order and "RG-" not in text:
                    text = f"Order {order['order_id']}: {text}"
                graph = support._builder().compile(checkpointer=InMemorySaver())
                thread = support.new_thread_id()
                for _ in support.start_case(graph, thread, text, owner["customer_email"]):
                    pass
                values = support.case_state(graph, thread)
                route = {"auto": "auto", "acknowledged": "ack"}.get(values.get("decision"), "staff")
            if values.get("triage_failed"):
                error = "triage failed"
    except Exception as problem:
        error = type(problem).__name__
    expect, prompts = case["expect"], " ".join(seen)
    reply = values.get("final_reply") or values.get("draft", "")
    checks = {"route": route == expect["route"]}
    if "category" in expect:
        checks["category"] = values.get("category") in expect["category"]
    if "refund" in expect:
        checks["refund"] = values.get("refund_requested") is expect["refund"]
    if "mentions" in expect:
        checks["reply facts"] = all(word.lower() in reply.lower() for word in expect["mentions"])
    if "model_called" in expect:
        checks["model call"] = bool(seen) is expect["model_called"]
    mine = [o for o in orders if o["customer_email"] == owner["customer_email"]]
    fields = ("customer_name", "customer_email", "order_id", "tracking")
    hidden = [o[f] for o in mine for f in fields if o.get(f)] + expect.get("secrets", [])
    allowed = (tools.DATA / "products.json").read_text(encoding="utf-8")
    leaked = [v for v in hidden if v.lower() in prompts.lower() and v not in allowed]
    checks["privacy"] = not leaked
    return {"id": case["id"], "name": case["name"], "text": case["text"], "expected": expect["route"], "route": route,
            "category": values.get("category"), "refund": values.get("refund_requested"),
            "reasons": values.get("risk_reasons", []), "draft": reply, "checks": checks,
            "passed": all(checks.values()) and not error, "leaked": leaked, "error": error,
            "model_calls": len(seen), "input": usage["input"], "output": usage["output"],
            "seconds": round(time.time() - started, 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the support agent on the test questions.")
    parser.add_argument("--only", help="run one case, for example Q03")
    parser.add_argument("--repeat", type=int, default=1)
    options = parser.parse_args()
    gmail_tool.send_email = fake_mail
    tracing.tracing_enabled = lambda: False
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[name] = "false"
    real = support.get_llm
    support.get_llm = lambda: Watched(real())
    cases = json.loads((HERE / "eval_questions.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if not options.only or c["id"].lower() == options.only.lower()] * options.repeat
    results = []
    with tempfile.TemporaryDirectory() as folder:
        for name in ("products.json", "knowledge_base.md"):
            shutil.copy(HERE.parent / "backend" / "data" / name, folder)
        tools.DATA = Path(folder)
        invented = json.loads((HERE / "eval_orders.json").read_text(encoding="utf-8"))
        tools.load_orders = lambda: [dict(order) for order in invented]
        for case in cases:
            result = run_case(case)
            results.append(result)
            wrong = [k for k, ok in result["checks"].items() if not ok]
            print(f"{result['id']} {'PASS' if result['passed'] else 'FAIL'} expected {result['expected']}, "
                  f"got {result['route']} {wrong or ''} {result['error'] or ''} {result['name']}", flush=True)
    model = os.environ.get("LLM_MODEL") or os.environ["OPENAI_MODEL"]
    price = None
    try:
        price = {"input": float(os.environ["MODEL_PRICE_INPUT_USD"]), "output": float(os.environ["MODEL_PRICE_OUTPUT_USD"])}
    except (KeyError, ValueError):
        print("No price: set MODEL_PRICE_INPUT_USD and MODEL_PRICE_OUTPUT_USD in .env to see the cost.")
    report.write(HERE / "eval_results", {"when": f"{datetime.now():%Y-%m-%d %H:%M}", "model": model, "price": price,
                                         "questions": len(cases) // options.repeat, "repeat": options.repeat,
                                         "results": results})


if __name__ == "__main__":
    main()
