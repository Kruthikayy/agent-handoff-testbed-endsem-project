"""FastAPI server: the expense-tracker site, the session API, and the supervisor UI."""
import csv, io, json, os, threading
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel
from . import db, agent, handoff
from .scenarios import ALL, SCENARIOS, RECEIPT_SETS, seed
from .controller import Session

app = FastAPI(title="Agent Handoff Testbed")
STATIC = os.path.join(os.path.dirname(__file__), "static")
ACTIVE = {}   # session_id -> Session


class StartReq(BaseModel):
    participant: str = "P00"
    info_type: str = "explain"
    timing: str = "immediate"
    modality: str = "banner"
    backend: str = "scripted"
    model: str | None = None
    step_delay: float = 2.0   # seconds between agent steps, so a person can follow along
    scenarios: list[str] = ALL
    receipt_set: str = "A"
    block: int | None = None   # block number within a participant's schedule


def start_session(req: StartReq):
    if req.info_type not in handoff.INFO_TYPES or req.timing not in handoff.TIMINGS \
            or req.modality not in handoff.MODALITIES or req.backend not in agent.BACKENDS \
            or any(s not in SCENARIOS for s in req.scenarios) or req.receipt_set not in RECEIPT_SETS:
        raise HTTPException(400, "invalid configuration")
    for s in list(ACTIVE.values()):
        s.cancel.set()
    db.reset_expense_data(seed(req.scenarios, req.receipt_set))
    cfg = req.model_dump()
    sid = db.ins("INSERT INTO sessions (participant, config, status, started_at) VALUES (?,?, 'starting', ?)",
                 (req.participant, json.dumps(cfg), db.now()))
    db.log(sid, "session_start", **cfg)
    s = Session(sid, cfg); ACTIVE.clear(); ACTIVE[sid] = s
    threading.Thread(target=agent.run, args=(s,), daemon=True).start()
    return sid


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))


@app.get("/api/options")
def options():
    return dict(info_types=handoff.INFO_TYPES, timings=handoff.TIMINGS, modalities=handoff.MODALITIES,
                backends=list(agent.BACKENDS), receipt_sets=RECEIPT_SETS, scenarios={k: v["label"] for k, v in SCENARIOS.items()},
                api_key_set=bool(os.environ.get("ANTHROPIC_API_KEY")))


@app.post("/api/sessions")
def create(req: StartReq):
    return dict(session_id=start_session(req))


@app.get("/api/sessions/{sid}/state")
def state(sid: int):
    s = db.q("SELECT * FROM sessions WHERE id=?", (sid,), one=True)
    if not s:
        raise HTTPException(404)
    pending = db.q("SELECT * FROM handoffs WHERE session_id=? AND status='pending' ORDER BY id LIMIT 1", (sid,), one=True)
    if pending:
        pending["options"] = json.loads(pending["options"])
        pending.pop("expected", None)
    feed = db.q("SELECT ts, kind, detail FROM events WHERE session_id=? AND kind IN ('tool_call','handoff_triggered','session_end') "
                "ORDER BY id DESC LIMIT 25", (sid,))
    return dict(session=dict(id=s["id"], status=s["status"], error=s["error"], config=json.loads(s["config"])),
                receipts=db.q("SELECT * FROM receipts ORDER BY id"),
                expenses=db.q("SELECT * FROM expenses ORDER BY id"),
                report=db.q("SELECT * FROM report WHERE id=1", one=True),
                pending=pending, feed=[dict(f, detail=json.loads(f["detail"])) for f in feed])


class Mark(BaseModel):
    answer: str | None = None


def _handoff(hid):
    h = db.q("SELECT * FROM handoffs WHERE id=?", (hid,), one=True)
    if not h:
        raise HTTPException(404)
    return h


@app.post("/api/handoffs/{hid}/shown")
def shown(hid: int):
    h = _handoff(hid)
    if h["shown_ts"] is None:
        db.q("UPDATE handoffs SET shown_ts=? WHERE id=?", (db.now(), hid)); db.log(h["session_id"], "handoff_shown", handoff_id=hid)
    return dict(ok=True)


@app.post("/api/handoffs/{hid}/opened")
def opened(hid: int):
    h = _handoff(hid)
    if h["opened_ts"] is None:
        db.q("UPDATE handoffs SET opened_ts=? WHERE id=?", (db.now(), hid)); db.log(h["session_id"], "handoff_opened", handoff_id=hid)
    return dict(ok=True)


@app.post("/api/handoffs/{hid}/resolve")
def resolve(hid: int, body: Mark):
    h = _handoff(hid)
    if h["status"] != "pending":
        raise HTTPException(409, "handoff is not pending")
    t = db.now()
    correct = handoff.is_correct(h["scenario"], body.answer, h["expected"])
    db.q("UPDATE handoffs SET status='resolved', answer=?, correct=?, resolved_ts=?, opened_ts=COALESCE(opened_ts, ?) WHERE id=?",
         (body.answer, int(correct), t, t, hid))
    db.log(h["session_id"], "handoff_resolved", handoff_id=hid, answer=body.answer, correct=correct)
    return dict(ok=True)


class Secondary(BaseModel):
    problem: str
    answer: str


@app.post("/api/sessions/{sid}/secondary")
def secondary(sid: int, body: Secondary):
    a, b = (int(x) for x in body.problem.split("+"))
    ok = body.answer.strip() == str(a + b)
    db.ins("INSERT INTO secondary (session_id, ts, problem, answer, correct) VALUES (?,?,?,?,?)",
           (sid, db.now(), body.problem, body.answer, int(ok)))
    return dict(correct=ok)


@app.get("/api/export/handoffs.csv", response_class=PlainTextResponse)
def export():
    rows = db.q("""SELECT h.id, s.participant, h.session_id, h.scenario, h.info_type, h.timing, h.modality, h.trigger_point,
                   h.planned, h.status, h.answer, h.expected, h.correct,
                   ROUND(h.shown_ts - h.trigger_ts, 3) AS display_latency_s,
                   ROUND(h.opened_ts - h.shown_ts, 3) AS time_to_open_s,
                   ROUND(h.resolved_ts - h.shown_ts, 3) AS time_to_resolve_s
                   FROM handoffs h JOIN sessions s ON s.id = h.session_id ORDER BY h.id""")
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    return buf.getvalue()
