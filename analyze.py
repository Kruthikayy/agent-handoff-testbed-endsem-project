"""Compute the study measures from the testbed log.

Writes two CSV files:
  measures_by_handoff.csv    one row per handoff
  measures_by_condition.csv  one row per participant x condition (block)

Measure definitions
  time_to_open_s      opened_ts - shown_ts
  response_time_s     resolved_ts - shown_ts
  correct             1 if the person's decision matched the expected answer
  resumption_time_s   first arithmetic answer after resolved_ts - resolved_ts
                      (resumption lag; Altmann & Trafton, 2004)
  secondary_rate      arithmetic answers per minute during the block
  secondary_accuracy  share of arithmetic answers that were correct

Usage: python tools/analyze.py data/testbed.db [--exclude-participant TEST]
"""
import argparse, csv, json, sqlite3, statistics as st


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("db"); ap.add_argument("--exclude-participant", action="append", default=["TEST"])
    a = ap.parse_args()
    c = sqlite3.connect(a.db); c.row_factory = sqlite3.Row
    sessions = {r["id"]: dict(r) for r in c.execute("SELECT * FROM sessions")}
    for s in sessions.values(): s["cfg"] = json.loads(s["config"])
    sec = {}
    for r in c.execute("SELECT session_id, ts, correct FROM secondary ORDER BY ts"):
        sec.setdefault(r["session_id"], []).append((r["ts"], r["correct"]))
    rows = []
    for h in c.execute("SELECT * FROM handoffs WHERE status='resolved' ORDER BY id"):
        s = sessions[h["session_id"]]
        if s["participant"] in a.exclude_participant: continue
        after = [t for t, _ in sec.get(h["session_id"], []) if t > h["resolved_ts"]]
        rows.append(dict(participant=s["participant"], session=h["session_id"], block=s["cfg"].get("block"),
                         receipt_set=s["cfg"].get("receipt_set"), info_type=h["info_type"], timing=h["timing"],
                         modality=h["modality"], scenario=h["scenario"], planned_trigger=h["planned"],
                         time_to_open_s=round(h["opened_ts"] - h["shown_ts"], 3) if h["opened_ts"] and h["shown_ts"] else None,
                         response_time_s=round(h["resolved_ts"] - h["shown_ts"], 3) if h["shown_ts"] else None,
                         correct=h["correct"],
                         resumption_time_s=round(min(after) - h["resolved_ts"], 3) if after else None))
    if not rows:
        print("No resolved handoffs from participants yet."); return
    with open("measures_by_handoff.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    agg = []
    for sid in sorted({r["session"] for r in rows}):
        rs = [r for r in rows if r["session"] == sid]; s = sessions[sid]
        answers = sec.get(sid, []); dur = ((s["ended_at"] or s["started_at"]) - s["started_at"]) / 60 or None
        mean = lambda k: round(st.mean([r[k] for r in rs if r[k] is not None]), 3) if any(r[k] is not None for r in rs) else None
        agg.append(dict(participant=rs[0]["participant"], block=rs[0]["block"], info_type=rs[0]["info_type"], timing=rs[0]["timing"],
                        modality=rs[0]["modality"], handoffs=len(rs), accuracy=round(sum(r["correct"] for r in rs) / len(rs), 3),
                        mean_time_to_open_s=mean("time_to_open_s"), mean_response_time_s=mean("response_time_s"),
                        mean_resumption_time_s=mean("resumption_time_s"),
                        secondary_rate_per_min=round(len(answers) / dur, 2) if dur else None,
                        secondary_accuracy=round(sum(x for _, x in answers) / len(answers), 3) if answers else None))
    with open("measures_by_condition.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(agg[0])); w.writeheader(); w.writerows(agg)
    print(f"Wrote measures_by_handoff.csv ({len(rows)} handoffs) and measures_by_condition.csv ({len(agg)} blocks)")


if __name__ == "__main__":
    main()
