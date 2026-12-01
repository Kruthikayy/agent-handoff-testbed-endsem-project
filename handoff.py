"""Handoff layer: turns a scenario plus a design condition into the help request shown to the person.

Design factors (Table 2 of the report):
  info_type: inform | instruct | explain
  timing:    immediate | advance
  modality:  banner | notification   (rendered by the browser UI)
"""
from .scenarios import CATEGORIES, MEAL_LIMIT

INFO_TYPES = ["inform", "instruct", "explain"]
TIMINGS = ["immediate", "advance"]
MODALITIES = ["banner", "notification"]

GENERIC = "I need your help with this expense report before I can continue."


def build(scenario, info_type, timing, ctx):
    r = ctx.get("receipt") or {}
    m, rid = r.get("merchant"), r.get("id")
    if scenario == "mismatch":
        diff = round(abs(r["card_amount"] - r["amount"]), 2)
        msgs = dict(
            instruct=f"Check the {m} receipt ({rid}) and enter the correct amount to file.",
            explain=(f"The {m} receipt ({rid}) shows ${r['amount']:.2f}, but the card charge is "
                     f"${r['card_amount']:.2f}, a ${diff:.2f} difference. Please enter the correct amount to file."))
        spec = dict(input_kind="number", options=[], expected=f"{r['amount']:.2f}")
    elif scenario == "missing_field":
        msgs = dict(
            instruct=f"Choose an expense category for the {m} receipt ({rid}).",
            explain=(f"The {m} receipt ({rid}) for ${r['amount']:.2f} has no expense category. Every expense "
                     f"needs a category before the report can be submitted. Please choose one."))
        spec = dict(input_kind="choice", options=CATEGORIES, expected="Ground transportation")
    elif scenario == "policy_limit":
        msgs = dict(
            instruct=f"Decide whether to include the {m} expense ({rid}).",
            explain=(f"The {m} meal ({rid}) is ${r['amount']:.2f}, which exceeds the ${MEAL_LIMIT:.0f} meal limit. "
                     f"Over-limit meals must be excluded unless pre-approved. Please choose how to handle it."))
        spec = dict(input_kind="choice", options=["Exclude from report", "Include with exception note"],
                    expected="Exclude from report")
    elif scenario == "duplicate":
        msgs = dict(
            instruct=f"Check whether {rid} is a duplicate of R6.",
            explain=(f"{rid} and R6 are both {m}, {r['date']}, ${r['amount']:.2f}, receipt no. {r['receipt_no']}. "
                     f"This looks like the same purchase uploaded twice. Please choose whether to remove the duplicate."))
        spec = dict(input_kind="choice", options=["Remove duplicate", "Keep both"], expected="Remove duplicate")
    elif scenario == "submission":
        msgs = dict(
            instruct="Review the expense report and confirm whether to submit it.",
            explain=(f"The report is ready: {ctx['count']} expenses totaling ${ctx['total']:.2f}. Submitting sends it "
                     f"to finance and cannot be undone. Please confirm or cancel."))
        spec = dict(input_kind="choice", options=["Submit report", "Cancel"], expected="Submit report")
    else:
        raise ValueError(scenario)
    msgs["inform"] = GENERIC
    message = msgs[info_type]
    if timing == "advance":
        message = "Before the next step: " + message
    title = "Agent needs your input" if timing == "immediate" else "Heads-up from the agent"
    return dict(title=title, message=message, **spec)


def is_correct(scenario, answer, expected):
    if answer is None:
        return False
    if scenario == "mismatch":
        try:
            return abs(float(str(answer).replace("$", "")) - float(expected)) < 0.005
        except ValueError:
            return False
    return str(answer).strip() == expected
