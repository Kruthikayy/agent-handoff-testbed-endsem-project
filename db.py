"""SQLite storage. Expense data is reset for every session; logs persist across sessions."""
import json, os, sqlite3, threading, time

DB_PATH = os.environ.get("TESTBED_DB", os.path.join(os.path.dirname(__file__), "..", "data", "testbed.db"))
_lock = threading.RLock()
_conn = None


def now():
    return time.time()


def conn():
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _init()
    return _conn


def q(sql, args=(), one=False):
    with _lock:
        cur = conn().execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
        conn().commit()
    return (rows[0] if rows else None) if one else rows


def ins(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


def _init():
    c = _conn
    c.executescript("""
    CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, receipt_no TEXT, merchant TEXT, date TEXT,
        amount REAL, card_amount REAL, category TEXT, project_code TEXT, notes TEXT);
    CREATE TABLE IF NOT EXISTS expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, receipt_id TEXT, merchant TEXT,
        date TEXT, amount REAL, category TEXT, project_code TEXT, note TEXT, created_at REAL);
    CREATE TABLE IF NOT EXISTS report (id INTEGER PRIMARY KEY, status TEXT, submitted_at REAL);
    CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, participant TEXT, config TEXT,
        status TEXT, started_at REAL, ended_at REAL, error TEXT);
    CREATE TABLE IF NOT EXISTS handoffs (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, scenario TEXT,
        receipt_id TEXT, info_type TEXT, timing TEXT, modality TEXT, trigger_point TEXT, planned INTEGER,
        title TEXT, message TEXT, options TEXT, input_kind TEXT, expected TEXT,
        trigger_ts REAL, shown_ts REAL, opened_ts REAL, resolved_ts REAL, answer TEXT, correct INTEGER, status TEXT);
    CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, ts REAL,
        kind TEXT, detail TEXT);
    CREATE TABLE IF NOT EXISTS secondary (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, ts REAL,
        problem TEXT, answer TEXT, correct INTEGER);
    """)
    c.commit()


def log(session_id, kind, **detail):
    ins("INSERT INTO events (session_id, ts, kind, detail) VALUES (?,?,?,?)",
        (session_id, now(), kind, json.dumps(detail, default=str)))


def reset_expense_data(receipts):
    with _lock:
        c = conn()
        c.execute("DELETE FROM receipts"); c.execute("DELETE FROM expenses"); c.execute("DELETE FROM report")
        c.execute("DELETE FROM sqlite_sequence WHERE name='expenses'")
        for r in receipts:
            c.execute("INSERT INTO receipts VALUES (?,?,?,?,?,?,?,?,?)",
                      (r["id"], r["receipt_no"], r["merchant"], r["date"], r["amount"], r["card_amount"],
                       r["category"], r["project_code"], r.get("notes", "")))
        c.execute("INSERT INTO report (id, status) VALUES (1, 'draft')")
        c.commit()
