"""Agent backends.

claude:   a plain tool-calling loop against the Anthropic Messages API (no agent framework),
          so every model call and tool call is visible and logged.
scripted: a deterministic agent that follows the same steps. Used for testing the testbed
          without an API key, and as a fully reproducible baseline.
"""
import json, os
from . import db
from .controller import Tools, Cancelled

DEFAULT_MODEL = os.environ.get("TESTBED_MODEL", "claude-sonnet-5-5")
MAX_TURNS = 60

SYSTEM = """You are an expense assistant filing an expense report for the user.
Steps: list the receipts, read each receipt, create one expense per receipt (project code PRJ-104),
then call review_report and finally submit_report.
Some steps pause while the person reviews a problem. When a tool result contains a human_decision
or instruction, follow it exactly; do not file anything the person excluded or removed, and never
submit if the person cancelled. Work through every receipt before reviewing the report.
Keep any text replies to one short sentence."""


def run_scripted(session):
    t = Tools(session)
    receipts = t.call("list_receipts", {})["receipts"]
    for r in receipts:
        full = t.call("read_receipt", {"receipt_id": r["id"]})
        t.call("create_expense", {"receipt_id": r["id"], "amount": full["amount"],
                                  "category": full["category"] or "Travel", "project_code": full["project_code"]})
    review = t.call("review_report", {})
    if review.get("human_decision") != "Cancel":
        t.call("submit_report", {})


def run_claude(session):
    import anthropic
    client = anthropic.Anthropic()
    t = Tools(session)
    model = session.cfg.get("model") or DEFAULT_MODEL
    messages = [{"role": "user", "content": "Please file my expense report for the October trip."}]
    for turn in range(MAX_TURNS):
        resp = client.messages.create(model=model, max_tokens=1024, system=SYSTEM,
                                      tools=Tools.SCHEMAS, messages=messages)
        db.log(session.id, "model_response", turn=turn, stop_reason=resp.stop_reason,
               text=" ".join(b.text for b in resp.content if b.type == "text"))
        messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        if resp.stop_reason != "tool_use":
            return
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                out = t.call(b.name, b.input)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out, default=str)})
        messages.append({"role": "user", "content": results})
    db.log(session.id, "max_turns_reached")


LOCAL_URL = os.environ.get("TESTBED_LOCAL_URL", "http://localhost:11434/v1")
LOCAL_MODEL = os.environ.get("TESTBED_LOCAL_MODEL", "qwen3:8b")


def run_local(session):
    """Free option: an open-source model served on your own computer by Ollama
    (OpenAI-compatible chat API with tool calling). Same plain tool-calling loop as run_claude."""
    import httpx
    t = Tools(session)
    model = session.cfg.get("model") or LOCAL_MODEL
    tools = [{"type": "function", "function": {"name": s["name"], "description": s["description"],
                                               "parameters": s["input_schema"]}} for s in Tools.SCHEMAS]
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Please file my expense report for the October trip."}]
    for turn in range(MAX_TURNS):
        r = httpx.post(f"{LOCAL_URL}/chat/completions", timeout=600,
                       json={"model": model, "messages": messages, "tools": tools, "stream": False})
        r.raise_for_status()
        msg = r.json()["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        db.log(session.id, "model_response", turn=turn, stop_reason="tool_use" if calls else "end_turn",
               text=msg.get("content") or "")
        messages.append({"role": "assistant", "content": msg.get("content") or "", **({"tool_calls": calls} if calls else {})})
        if not calls:
            return
        for c in calls:
            args = c["function"].get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args) if args.strip() else {}
                except json.JSONDecodeError:
                    args = {}
            out = t.call(c["function"]["name"], args) if hasattr(Tools, c["function"]["name"]) \
                else {"error": f"unknown tool {c['function']['name']}"}
            messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": json.dumps(out, default=str)})
    db.log(session.id, "max_turns_reached")


BACKENDS = {"scripted": run_scripted, "claude": run_claude, "local": run_local}


def run(session):
    db.q("UPDATE sessions SET status='running' WHERE id=?", (session.id,))
    try:
        BACKENDS[session.cfg["backend"]](session)
        status, err = "complete", None
    except Cancelled:
        status, err = "cancelled", None
    except Exception as e:  # keep the server alive and record what happened
        status, err = "error", f"{type(e).__name__}: {e}"
    db.q("UPDATE sessions SET status=?, ended_at=?, error=? WHERE id=?", (status, db.now(), err, session.id))
    db.log(session.id, "session_end", status=status, error=err)
