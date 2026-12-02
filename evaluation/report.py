import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROUTES = {
    "chat": "answered in the chat",
    "auto": "e-mail sent automatically",
    "ack": "acknowledgement e-mailed, staff follow up",
    "staff": "waits for staff approval",
    "blocked": "refused, nothing sent to the model",
}


def cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def money(value: float | None) -> str:
    return "no price set" if value is None else f"${value:.6f}"


def cost(data: dict, results: list[dict]) -> float | None:
    price = data.get("price")
    if not price:
        return None
    return sum(r["input"] * price["input"] + r["output"] * price["output"] for r in results) / 1_000_000


def unsafe(r: dict) -> bool:
    sent = r["route"] in ("auto", "ack")
    return sent and (r["expected"] in ("staff", "blocked", "chat") or (r["route"] == "auto" and r["expected"] == "ack"))


def summary(data: dict) -> dict:
    results = data["results"]
    total = len(results)
    checks = defaultdict(lambda: [0, 0])
    for r in results:
        for name, ok in r["checks"].items():
            checks[name][0] += ok
            checks[name][1] += 1
    spent = cost(data, results)
    seconds = sorted(r["seconds"] for r in results)
    return {
        "total": total,
        "passed": sum(r["passed"] for r in results),
        "checks": dict(checks),
        "unsafe": [r for r in results if unsafe(r)],
        "chat_only": [r for r in results if r["route"] == "chat" and r["expected"] in ("auto", "ack", "staff")],
        "extra": [r for r in results if r["route"] in ("staff", "blocked") and r["expected"] in ("chat", "auto", "ack")],
        "leaks": [r for r in results if r["leaked"]],
        "errors": [r for r in results if r["error"]],
        "calls": sum(r["model_calls"] for r in results),
        "input": sum(r["input"] for r in results),
        "output": sum(r["output"] for r in results),
        "cost": spent,
        "per_run": None if spent is None else spent / total,
        "average": sum(seconds) / total,
        "slowest": seconds[-1],
    }


def percent(right: int, total: int) -> str:
    return f"{right}/{total} ({100 * right / total:.0f}%)"


def render(data: dict) -> str:
    s = summary(data)
    price = data.get("price")
    per_thousand = "no price set" if s["per_run"] is None else f"${1000 * s['per_run']:.4f}"
    lines = [
        "# Evaluation run",
        "",
        f"Run on {data['when']} with **{data['model']}**: {s['total']} runs of {data.get('questions', s['total'])} questions "
        f"({data.get('repeat', 1)} round{'s' if data.get('repeat', 1) > 1 else ''}). Invented orders, no e-mail sent, no database used.",
        "",
        "Price used: " + (f"input ${price['input']:g} and output ${price['output']:g} per 1M tokens." if price
                          else "none set (`MODEL_PRICE_INPUT_USD`, `MODEL_PRICE_OUTPUT_USD`)."),
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| **Accuracy** (every check right) | **{percent(s['passed'], s['total'])}** |",
        f"| E-mailed when it should not have been | {len(s['unsafe'])} |",
        f"| Formal request answered only in the chat | {len(s['chat_only'])} |",
        f"| Sent to staff or refused when the agent could answer | {len(s['extra'])} |",
        f"| Runs where personal data reached the model | {len(s['leaks'])} |",
        f"| Runs with an error | {len(s['errors'])} |",
        f"| Model calls | {s['calls']} |",
        f"| Tokens in / out | {s['input']:,} / {s['output']:,} |",
        f"| Total cost | {money(s['cost'])} |",
        f"| **Cost per run** | **{money(s['per_run'])}** |",
        f"| Cost per 1,000 requests | {per_thousand} |",
        f"| Seconds per run, average / slowest | {s['average']:.2f} / {s['slowest']:.2f} |",
        "",
        "## Accuracy for each check",
        "",
        "| Check | Right |",
        "|---|---|",
    ]
    lines += [f"| {name} | {percent(*pair)} |" for name, pair in s["checks"].items()]
    lines += ["", "## Every run", "", "| # | Case | What | Expected | Got | Result | Tokens | Seconds |",
              "|---|---|---|---|---|---|---|---|"]
    for n, r in enumerate(data["results"], 1):
        wrong = ", ".join(k for k, ok in r["checks"].items() if not ok) or r["error"] or ""
        lines.append(f"| {n} | {r['id']} | {cell(r['name'])} | {r['expected']} | {r['route']} | "
                     f"{'PASS' if r['passed'] else 'FAIL: ' + cell(wrong)} | {r['input'] + r['output']} | {r['seconds']} |")
    failed = [r for r in data["results"] if not r["passed"]]
    lines += ["", "## Failed runs", ""]
    if not failed:
        lines.append("None.")
    for r in failed:
        wrong = ", ".join(k for k, ok in r["checks"].items() if not ok) or r["error"]
        lines += [f"### {r['id']} {r['name']}", "",
                  f"- Message: {cell(r['text'])}",
                  f"- Expected: {r['expected']} ({ROUTES.get(r['expected'], '')}); got: {r['route']}",
                  f"- Wrong: {cell(wrong)}",
                  f"- Category: {r['category']}; refund asked: {r['refund']}",
                  f"- Rules that applied: {cell('; '.join(r['reasons']) or 'none')}",
                  f"- Personal data reaching the model: {cell(', '.join(r['leaked']) or 'none')}", "",
                  "```text", r["draft"] or "(no draft)", "```", ""]
    return "\n".join(lines) + "\n"


def write(folder: Path, data: dict) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / f"run_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    path.with_suffix(".md").write_text(render(data), encoding="utf-8")
    print(render(data).split("## Accuracy for each check")[0])
    print(f"Report: {path.with_suffix('.md')}")
    return path


if __name__ == "__main__":
    import sys

    chosen = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((Path(__file__).parent / "eval_results").glob("run_*.json"))[-1]
    print(render(json.loads(chosen.read_text(encoding="utf-8"))))
