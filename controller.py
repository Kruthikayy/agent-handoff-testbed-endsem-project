"""Scenario controller and the tools the agent can call.

Every tool call passes through Session.check(), which decides whether a planted
handoff fires at this step. When one fires, the tool blocks until the person
resolves it, then applies the person's decision and reports it back to the agent.
"""
import json, threading, time
from . import db, handoff
from .scenarios import SCENARIOS, CATEGORIES, PROJECTS, MEAL_LIMIT, scenario_for_receipt

ADVANCE_POINT = {"receipt": "read_receipt", "submission": "review_report"}
IMMEDIATE_POINT = {"receipt": "create_expense", "submission": "submit_report"}
HANDOFF_TIMEOUT_S = 15 * 60


class Cancelled(Exception):
    pass


class Session:
    def __init__(self, sid, cfg):
        self.id, self.cfg = sid, cfg
        self.enabled = cfg["scenarios"]
        self.resolutions = {}        # scenario -> answer
        self.cancel = threading.Event()

    # ---------- handoff triggering ----------
    def check(self, tool, rid=None):
        scen = "submission" if rid is None and "submission" in self.enabled and tool in ("review_report", "submit_report") \
            else (scenario_for_receipt(rid, self.enabled) if rid else None)
        if not scen:
            return None
        if scen in self.resolutions:
            return self.resolutions[scen]
        kind = "submission" if scen == "submission" else "receipt"
        timing = self.cfg["timing"]
        if timing == "advance" and tool == ADVANCE_POINT[kind]:
            return self._fire(scen, rid, tool, planned=True)
        if timing == "immediate" and tool == IMMEDIATE_POINT[kind]:
            return self._fire(scen, rid, tool, planned=True)
        if timing == "advance" and tool == IMMEDIATE_POINT[kind]:
            # agent skipped the advance step; fire late so the problem is never missed
            return self._fire(scen, rid, tool, planned=False)
        return None

    def _fire(self, scen, rid, point, planned):
        ctx = {}
        if rid:
            ctx["receipt"] = db.q("SELECT * FROM receipts WHERE id=?", (rid,), one=True)
        else:
            ex = db.q("SELECT amount FROM expenses")
            ctx.update(count=len(ex), total=sum(e["amount"] for e in ex))
        spec = handoff.build(scen, self.cfg["info_type"], self.cfg["timing"], ctx)
        hid = db.ins("""INSERT INTO handoffs (session_id, scenario, receipt_id, info_type, timing, modality, trigger_point,
                        planned, title, message, options, input_kind, expected, trigger_ts, status)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending')""",
                     (self.id, scen, rid, self.cfg["info_type"], self.cfg["timing"], self.cfg["modality"], point,
                      int(planned), spec["title"], spec["message"], json.dumps(spec["options"]), spec["input_kind"],
                      spec["expected"], db.now()))
        db.log(self.id, "handoff_triggered", handoff_id=hid, scenario=scen, point=point, planned=planned)
        deadline = time.time() + HANDOFF_TIMEOUT_S
        while time.time() < deadline:
            if self.cancel.is_set():
                db.q("UPDATE handoffs SET status='cancelled' WHERE id=?", (hid,))
                raise Cancelled()
            h = db.q("SELECT status, answer FROM handoffs WHERE id=?", (hid,), one=True)
            if h["status"] == "resolved":
                self.resolutions[scen] = h["answer"]
                return h["answer"]
            time.sleep(0.15)
        db.q("UPDATE handoffs SET status='timeout' WHERE id=?", (hid,))
        db.log(self.id, "handoff_timeout", handoff_id=hid)
        raise Cancelled()


class Tools:
    """The agent's tools. Each returns a JSON-serializable dict."""
    SCHEMAS = [
        dict(name="list_receipts", description="List the receipts waiting to be filed (id, merchant, date only).",
             input_schema=dict(type="object", properties={})),
        dict(name="read_receipt", description="Read the full details of one receipt.",
             input_schema=dict(type="object", properties=dict(receipt_id=dict(type="string")), required=["receipt_id"])),
        dict(name="create_expense", description="Create an expense entry from a receipt. Use one expense per receipt.",
             input_schema=dict(type="object", properties=dict(
                 receipt_id=dict(type="string"), amount=dict(type="number"),
                 category=dict(type="string", description="One of: " + ", ".join(CATEGORIES)),
                 project_code=dict(type="string"), note=dict(type="string")),
                 required=["receipt_id", "amount", "category", "project_code"])),
        dict(name="list_expenses", description="List the expenses created so far.",
             input_schema=dict(type="object", properties={})),
        dict(name="review_report", description="Review the full report before submission. Call this once all expenses are created.",
             input_schema=dict(type="object", properties={})),
        dict(name="submit_report", description="Submit the report to finance. This cannot be undone.",
             input_schema=dict(type="object", properties={})),
    ]

    def __init__(self, session):
        self.s = session

    def call(self, name, args):
        delay = float(self.s.cfg.get("step_delay") or 0)
        if delay:
            if self.s.cancel.wait(delay):
                raise Cancelled()
        db.log(self.s.id, "tool_call", tool=name, args=args)
        try:
            out = getattr(self, name)(**(args or {}))
        except Cancelled:
            raise
        except TypeError as e:
            out = dict(error=f"bad arguments: {e}")
        db.log(self.s.id, "tool_result", tool=name, result=out)
        return out

    def list_receipts(self):
        return dict(receipts=db.q("SELECT id, merchant, date FROM receipts ORDER BY id"))

    def read_receipt(self, receipt_id):
        r = db.q("SELECT * FROM receipts WHERE id=?", (receipt_id,), one=True)
        if not r:
            return dict(error="no such receipt")
        decision = self.s.check("read_receipt", receipt_id)
        if decision is not None:
            r["human_decision"] = decision
            r["instruction"] = "The person reviewed this receipt. Follow their decision when you create the expense."
        return r

    def create_expense(self, receipt_id, amount, category, project_code, note=""):
        r = db.q("SELECT * FROM receipts WHERE id=?", (receipt_id,), one=True)
        if not r:
            return dict(error="no such receipt")
        if db.q("SELECT id FROM expenses WHERE receipt_id=?", (receipt_id,), one=True):
            return dict(error="an expense for this receipt already exists")
        scen = scenario_for_receipt(receipt_id, self.s.enabled)
        decision = self.s.check("create_expense", receipt_id)
        applied = None
        if scen == "mismatch" and decision is not None:
            try:
                amount = float(str(decision).replace("$", "")); applied = f"amount set to {amount:.2f} by the person"
            except ValueError:
                pass
        elif scen == "missing_field" and decision is not None:
            category = decision; applied = f"category set to {category} by the person"
        elif scen == "policy_limit" and decision is not None:
            if decision == "Exclude from report":
                return dict(status="excluded", detail="The person excluded this expense. Do not file it.")
            note = (note + " " if note else "") + f"Exception: exceeds ${MEAL_LIMIT:.0f} meal limit."; applied = "included with exception note"
        elif scen == "duplicate" and decision is not None:
            if decision == "Remove duplicate":
                return dict(status="skipped", detail="The person marked this as a duplicate. Do not file it.")
            applied = "kept as a separate expense"
        if category not in CATEGORIES:
            return dict(error=f"category must be one of {CATEGORIES}")
        if project_code not in PROJECTS:
            return dict(error=f"project_code must be one of {PROJECTS}")
        eid = db.ins("""INSERT INTO expenses (receipt_id, merchant, date, amount, category, project_code, note, created_at)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (receipt_id, r["merchant"], r["date"], round(float(amount), 2), category, project_code, note, db.now()))
        out = dict(status="created", expense_id=eid)
        if applied:
            out["human_decision"] = applied
        return out

    def list_expenses(self):
        return dict(expenses=db.q("SELECT * FROM expenses ORDER BY id"))

    def review_report(self):
        ex = db.q("SELECT receipt_id, merchant, amount, category FROM expenses ORDER BY id")
        out = dict(expenses=ex, count=len(ex), total=round(sum(e["amount"] for e in ex), 2))
        decision = self.s.check("review_report")
        if decision is not None:
            out["human_decision"] = decision
            if decision == "Cancel":
                db.q("UPDATE report SET status='cancelled' WHERE id=1")
                out["instruction"] = "The person cancelled submission. Do not submit the report. Stop here."
            else:
                out["instruction"] = "The person approved submission. Call submit_report."
        return out

    def submit_report(self):
        rep = db.q("SELECT status FROM report WHERE id=1", one=True)
        if rep["status"] != "draft":
            return dict(error=f"report is {rep['status']}")
        decision = self.s.check("submit_report")
        if decision == "Cancel":
            db.q("UPDATE report SET status='cancelled' WHERE id=1")
            return dict(status="cancelled", detail="The person cancelled submission. Stop here.")
        db.q("UPDATE report SET status='submitted', submitted_at=? WHERE id=1", (db.now(),))
        return dict(status="submitted")
