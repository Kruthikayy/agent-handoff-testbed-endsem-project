"""Automated reliability check for the testbed.

Runs every design condition (3 information types x 2 timings x 2 modalities) with the
chosen agent backend and a simulated person who answers each handoff. Reports whether
each of the five scenarios fired exactly once, at its planned trigger point, and whether
the final report matches the expected outcome.

Usage:  python tools/run_reliability.py [--backend scripted|claude] [--repeats N]
"""
import argparse, csv, itertools, os, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("TESTBED_DB", os.path.join(tempfile.mkdtemp(), "reliability.db"))
from fastapi.testclient import TestClient
from app.main import app
from app import db, handoff
from app.scenarios import ALL

from app.scenarios import _clean

def expected_final(set_id):
    return {r["id"]: r["amount"] for r in _clean(set_id) if r["id"] in ("R1", "R2", "R3", "R4", "R6", "R8")}


def simulated_person(client, sid, stop, delay):
    seen = set()
    while not stop.is_set():
        st = client.get(f"/api/sessions/{sid}/state").json()
        p = st["pending"]
        if p and p["id"] not in seen:
            seen.add(p["id"])
            client.post(f"/api/handoffs/{p['id']}/shown"); time.sleep(delay)
            client.post(f"/api/handoffs/{p['id']}/opened"); time.sleep(delay)
            exp = db.q("SELECT expected FROM handoffs WHERE id=?", (p["id"],), one=True)["expected"]
            client.post(f"/api/handoffs/{p['id']}/resolve", json={"answer": exp})
        if st["session"]["status"] in ("complete", "error", "cancelled"):
            return
        time.sleep(0.05)


def run_one(client, backend, info, timing, modality, delay, rset="A"):
    sid = client.post("/api/sessions", json=dict(participant="TEST", info_type=info, timing=timing, modality=modality,
                                                   backend=backend, scenarios=ALL, step_delay=0, receipt_set=rset)).json()["session_id"]
    stop = threading.Event(); th = threading.Thread(target=simulated_person, args=(client, sid, stop, delay)); th.start()
    t0 = time.time()
    while db.q("SELECT status FROM sessions WHERE id=?", (sid,), one=True)["status"] in ("starting", "running"):
        if time.time() - t0 > 600: break
        time.sleep(0.1)
    stop.set(); th.join()
    sess = db.q("SELECT status, error FROM sessions WHERE id=?", (sid,), one=True)
    hs = db.q("SELECT scenario, planned, status, correct, trigger_ts, shown_ts FROM handoffs WHERE session_id=?", (sid,))
    ex = {e["receipt_id"]: e for e in db.q("SELECT * FROM expenses")}
    report = db.q("SELECT status FROM report WHERE id=1", one=True)["status"]
    rows = []
    for scen in ALL:
        fired = [h for h in hs if h["scenario"] == scen]
        rows.append(dict(backend=backend, info_type=info, timing=timing, modality=modality, scenario=scen,
                         fired_count=len(fired), planned_point=int(bool(fired) and fired[0]["planned"] == 1),
                         resolved=int(bool(fired) and fired[0]["status"] == "resolved")))
    EXP = expected_final(rset)
    final_ok = (set(ex) == set(EXP) and all(abs(ex[k]["amount"] - v) < 0.005 for k, v in EXP.items())
                and ex["R3"]["category"] == "Ground transportation" and report == "submitted")
    return rows, dict(session=sid, status=sess["status"], error=sess["error"], final_report_correct=final_ok,
                      duration_s=round(time.time() - t0, 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="scripted"); ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--delay", type=float, default=0.05); ap.add_argument("--sets", default="A"); ap.add_argument("--out", default="reliability_results.csv")
    a = ap.parse_args()
    client = TestClient(app)
    all_rows, sessions = [], []
    for _ in range(a.repeats):
      for rset in a.sets.split(","):
        for info, timing, mod in itertools.product(handoff.INFO_TYPES, handoff.TIMINGS, handoff.MODALITIES):
            rows, s = run_one(client, a.backend, info, timing, mod, a.delay, rset)
            all_rows += rows; sessions.append(s)
            print(f"{info:8} {timing:9} {mod:12} session={s['session']} status={s['status']} "
                  f"final_correct={s['final_report_correct']} {s['duration_s']}s {s['error'] or ''}")
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0])); w.writeheader(); w.writerows(all_rows)
    print("\nPer-scenario trigger reliability")
    for scen in ALL:
        r = [x for x in all_rows if x["scenario"] == scen]
        print(f"  {scen:14} fired once: {sum(x['fired_count'] == 1 for x in r)}/{len(r)}   "
              f"at planned point: {sum(x['planned_point'] for x in r)}/{len(r)}   resolved: {sum(x['resolved'] for x in r)}/{len(r)}")
    print(f"Sessions completed: {sum(s['status'] == 'complete' for s in sessions)}/{len(sessions)}; "
          f"final report correct: {sum(s['final_report_correct'] for s in sessions)}/{len(sessions)}")
    print(f"Wrote {a.out}")


if __name__ == "__main__":
    main()
