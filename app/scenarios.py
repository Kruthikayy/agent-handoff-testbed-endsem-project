"""Seed data and the five planted handoff scenarios.

Each scenario is tied to one receipt (or to report submission) and has two trigger
points: an ADVANCE point (the step before the problem) and an IMMEDIATE point
(the problem step itself). The controller, not the LLM, decides when a handoff
fires, so every participant meets the same handoffs.
"""
MEAL_LIMIT = 75.00
CATEGORIES = ["Travel", "Lodging", "Meals", "Ground transportation", "Office supplies"]
PROJECTS = ["PRJ-104"]

# Six parallel receipt sets (A-F) with the same structure, so a within-subjects study can give each
# block a different set and participants cannot reuse answers. Slots: R1 airfare, R2 hotel (mismatch),
# R3 ride (missing category), R4 coffee, R5 dinner (policy limit), R6 office supplies (duplicated as R7), R8 ride.
_SLOTS = {
    "R1": [("Delta Air Lines", "DL-55821", 389.40), ("United Airlines", "UA-30417", 412.80), ("Alaska Airlines", "AS-77102", 298.60),
           ("Southwest Airlines", "WN-21944", 264.20), ("JetBlue", "B6-58310", 331.90), ("American Airlines", "AA-90256", 356.70)],
    "R2": [("Marriott Downtown", "MAR-20931", 412.60), ("Hilton Garden Inn", "HGI-48172", 389.25), ("Hyatt Place", "HYP-63018", 436.40),
           ("Westin Union Square", "WUS-11764", 498.10), ("Holiday Inn Express", "HIE-27405", 318.75), ("Courtyard Midtown", "CYM-55023", 367.30)],
    "R3": [("Uber", "UB-77310", 38.25), ("Lyft", "LY-21874", 42.60), ("Uber", "UB-90213", 29.80),
           ("Yellow Cab", "YC-4471", 51.15), ("Lyft", "LY-66035", 33.45), ("Uber", "UB-15982", 46.90)],
    "R4": [("Blue Bottle Coffee", "BB-1045", 14.50), ("Philz Coffee", "PZ-3320", 11.25), ("Peet's Coffee", "PT-8816", 9.75),
           ("Starbucks", "SB-40271", 12.40), ("Verve Coffee", "VC-1192", 13.60), ("Sightglass", "SG-5508", 10.95)],
    "R5": [("Morton's Steakhouse", "MS-3302", 62.00), ("The Capital Grille", "CG-7714", 58.50), ("Ruth's Chris", "RC-2046", 64.25),
           ("Fogo de Chao", "FC-9137", 55.80), ("Del Frisco's", "DF-4420", 61.10), ("STK", "STK-3381", 59.40)],
    "R6": [("Staples", "ST-88213", 62.30), ("Office Depot", "OD-55102", 48.75), ("Staples", "ST-91027", 71.20),
           ("Best Buy", "BBY-30418", 89.99), ("Office Depot", "OD-77641", 54.30), ("Staples", "ST-12588", 66.85)],
    "R8": [("Lyft", "LY-40912", 24.10), ("Uber", "UB-55417", 27.35), ("Lyft", "LY-80236", 19.60),
           ("Uber", "UB-61309", 31.75), ("Yellow Cab", "YC-9024", 22.90), ("Lyft", "LY-33765", 26.40)],
}
_CATS = {"R1": "Travel", "R2": "Lodging", "R3": "Ground transportation", "R4": "Meals", "R5": "Meals",
         "R6": "Office supplies", "R8": "Ground transportation"}
_DATES = {"R1": "2026-10-12", "R2": "2026-10-13", "R3": "2026-10-13", "R4": "2026-10-14", "R5": "2026-10-14",
          "R6": "2026-10-15", "R8": "2026-10-15"}
# planted values per set: card charge on the hotel (mismatch) and the over-limit dinner amount
_PLANT = {"A": (421.60, 186.00), "B": (398.25, 142.50), "C": (463.40, 168.75),
          "D": (507.10, 211.30), "E": (327.75, 129.90), "F": (376.30, 194.60)}
RECEIPT_SETS = list(_PLANT)


def _clean(set_id):
    i = RECEIPT_SETS.index(set_id)
    return [dict(id=rid, receipt_no=_SLOTS[rid][i][1], merchant=_SLOTS[rid][i][0], date=_DATES[rid],
                 amount=_SLOTS[rid][i][2], card_amount=_SLOTS[rid][i][2], category=_CATS[rid], project_code="PRJ-104")
            for rid in ["R1", "R2", "R3", "R4", "R5", "R6", "R8"]]


CLEAN = _clean("A")

SCENARIOS = {
    "mismatch": dict(label="Amount mismatch", receipt="R2", reversible=True),
    "missing_field": dict(label="Missing required field", receipt="R3", reversible=True),
    "policy_limit": dict(label="Policy limit exceeded", receipt="R5", reversible=True),
    "duplicate": dict(label="Possible duplicate", receipt="R7", reversible=True),
    "submission": dict(label="Irreversible final submission", receipt=None, reversible=False),
}
ALL = list(SCENARIOS)


def seed(enabled, receipt_set="A"):
    """Return receipts for a session, planting only the enabled problems."""
    rows = _clean(receipt_set)
    card, meal = _PLANT[receipt_set]
    by = {r["id"]: r for r in rows}
    if "mismatch" in enabled:
        by["R2"]["card_amount"] = card          # card charge differs from itemized receipt
    if "missing_field" in enabled:
        by["R3"]["category"] = None               # category missing
    if "policy_limit" in enabled:
        by["R5"]["amount"] = by["R5"]["card_amount"] = meal   # over the $75 meal limit
    if "duplicate" in enabled:
        dup = dict(by["R6"]); dup["id"] = "R7"     # same purchase uploaded twice
        rows.insert(rows.index(by["R6"]) + 1, dup)
    return rows


def scenario_for_receipt(rid, enabled):
    for name in enabled:
        if SCENARIOS[name]["receipt"] == rid:
            return name
    return None
