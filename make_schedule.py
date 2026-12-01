"""Counterbalanced session schedule for the recommended design.

Design: information type (3) x timing (2) within subjects = 6 blocks per participant;
modality (banner / notification) between subjects. Condition order follows a balanced
Latin square (Williams design), so each condition appears once in every position and
follows every other condition equally often. Receipt sets A-F are tied to block position,
so no participant sees the same receipts twice.

Usage: python tools/make_schedule.py --participants 24 --out schedule.csv
"""
import argparse, csv, itertools

INFO = ["inform", "instruct", "explain"]; TIMING = ["immediate", "advance"]; SETS = list("ABCDEF")
CONDS = list(itertools.product(INFO, TIMING))


def williams(n):
    """Balanced Latin square rows for an even number of conditions."""
    first = [0]; lo, hi = 1, n - 1
    for k in range(1, n):
        first.append(lo if k % 2 else hi)
        if k % 2: lo += 1
        else: hi -= 1
    return [[(x + r) % n for x in first] for r in range(n)]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--participants", type=int, default=24); ap.add_argument("--out", default="schedule.csv")
    a = ap.parse_args()
    orders = williams(len(CONDS)); rows = []
    for i in range(a.participants):
        pid = f"P{i + 1:02d}"
        modality = "banner" if (i // len(orders)) % 2 == 0 else "notification"
        for block, c in enumerate(orders[i % len(orders)], start=1):
            info, timing = CONDS[c]
            rows.append(dict(participant=pid, modality=modality, block=block, info_type=info, timing=timing,
                             receipt_set=SETS[block - 1], order_row=i % len(orders) + 1))
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"Wrote {a.out}: {a.participants} participants x {len(CONDS)} blocks")


if __name__ == "__main__":
    main()
