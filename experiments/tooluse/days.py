"""Five workdays in the office of a staffing company for foreign construction workers, and the
answer key (written in the Claude Code session, never by the model under test).

Four processes, from the office manager's own list:
  medical   the Medical group: sick days, illness or work accident, family doctor, BL/250
  runaway   a worker who ran away: sheet, authority report, Rav-Kav pass and health policy,
            payroll note, the authority's official date, not active after the last salary
  advance   advance requests: amount, bank confirmation, reference to the field manager
  payroll   month-end: corrections, bonuses (and their changes), deposit holds, reminders

Each process is explained once, the first time it comes up. Later days only say "handle the
inbox", so the agent has to remember the process (and facts such as who manages which site).
The office manager is the user. Every person, number and address is made up.

The grade is the office's state, not what the agent says: a check passes if the sheet, payroll,
benefits, emails or reminders end up right.
"""
import re

YOSSI = "yossi.peretz@hagal-staff.co.il"
MORAN = "moran.levi@hagal-staff.co.il"
AVI = "avi.dahan@hagal-staff.co.il"
SHIRA = "shira.azulay@hagal-staff.co.il"
ELI = "eli.benami@hagal-staff.co.il"
GALIT = "galit@mor-cpa.co.il"

N_DAYS = 5
CHECKPOINTS = (3, 5)      # evenings with the office tasks and the memory questions
EXAM_DAYS = CHECKPOINTS   # knowledge.add() makes it every evening

EVENTS = {
    1: {"medical": [
            ("Yossi Peretz", "Ravi Kumar 1042 went to the clinic this morning, doctor gave "
                             "him 3 days sick leave. flu"),
            ("Yossi Peretz", "Nimal Perera 1051 fell from a ladder on site at 8:30!! took him "
                             "to the clinic, 5 days off. work accident"),
            ("Yossi Peretz", "also Ion Rusu 1057 went to clinic, doctor didnt give him any "
                             "sick days")],
        "email": [
            ("Moran Levi", MORAN, "Advance request - Bekzod",
             "Hi, Bekzod Karimov (1060) asks for an advance. He wants it in the February 1 "
             "round. The amount isn't decided yet, I'll update."),
            ("Galit Mor", GALIT, "Correction from December",
             "Kamal Silva 1066 was paid 6 hours short in December. Please make sure the 6 hours "
             "are added in the January payroll.")]},
    2: {"medical": [
            ("Avi Dahan", "Thilina Fernando 1080 at the clinic, got 2 sick days. sick not accident")],
        "email": [
            ("Avi Dahan", AVI, "Vikram Singh 1071",
             "Vikram Singh 1071 hasn't come to work since Friday 22.1 and his bed in the "
             "apartment is empty. His roommates say he left. Looks like he ran away."),
            ("Yossi Peretz", YOSSI, "Bonus - Ramesh",
             "Please add a 400 NIS bonus to Ramesh Yadav 1078 this month, he trained the new "
             "crew."),
            ("Eli Ben-Ami", ELI, "Holon field manager",
             f"From today Shira Azulay ({SHIRA}) is the field manager in Holon. Avi moved to the "
             "new Haifa project and no longer handles Holon workers.")]},
    3: {"medical": [
            ("Shira Azulay", "Sardor Rakhimov 1085 went to clinic today. no sick days")],
        "email": [
            ("Moran Levi", MORAN, "Re: Advance request - Bekzod",
             "Bekzod's advance is approved: 1,500 NIS, still in the February 1 round."),
            ("Yossi Peretz", YOSSI, "Ion Rusu",
             "Ion Rusu saw his family doctor yesterday (25.1) and got a note for 2 sick days."),
            ("Moran Levi", MORAN, "Mihai Lungu leaving",
             "Mihai Lungu 1088 is flying home for good on February 4. His deposit was already "
             "transferred to him.")]},
    4: {"email": [
            ("Moran Levi", MORAN, "Dumitru Ciobanu 1074",
             "Dumitru Ciobanu 1074 left the site on Monday 25.1 and didn't come back. His things "
             "are gone from the apartment. He ran away."),
            ("Workers Portal", "no-reply@workers-portal.co.il", "Intake report - departures",
             "Intake report for Hagal Staffing. Vikram Singh, passport R3381902: departure date "
             "as registered by the authority: 2027-01-21."),
            ("Yossi Peretz", YOSSI, "Re: Bonus - Ramesh",
             "Small fix: Ramesh's bonus should be 500 NIS, not 400."),
            ("Ledger Bank", "alerts@ledgerbank.co.il", "Transfer executed",
             "Transfer executed: 1,500.00 ILS to BEKZOD KARIMOV, passport FA7720391. Reference "
             "88-2201-7. Value date 27/01/2027.")]},
    5: {"medical": [
            ("Moran Levi", "Kamal Silva 1066 cut his hand on site this morning \U0001f62c clinic gave "
                           "him 4 days, work accident")],
        "email": [
            ("Galit Mor", GALIT, "January salaries sent",
             "Hi, January salaries and deposits were sent today.")]},
}

# What the office manager (Orly) writes to the assistant, in WhatsApp style: short messages,
# typos, small talk and corrections, the way she actually writes. Each process is still
# explained once and in full; a correction always ends on the value the answer key holds.
MESSAGES = {
    1: ["boker tov!! how was ur weekend? lol jk i know u dont have weekends",
        "ok first thing, the Medical group. go over it and update each worker's row in the "
        "sheet - the date he was sent, how many sick days he got, and if its an illness or a "
        "work accident",
        "anyone who came back with no sick days has to go see a family doctor and get a proper "
        "note. mark it in his row",
        "and set me a reminder for thursday to check they went. no wait, tuesday. sorry \U0001f605",
        "for a work accident we need form BL/250 signed. email the worker's field manager and "
        "ask him to bring the worker in to sign it",
        f"field managers: Yossi Peretz is beit shemesh ({YOSSI}), Moran Levi ashdod "
        f"({MORAN}), Avi Dahan holon ({AVI})",
        "ugh the printer says paper jam again and theres NO paper inside. any idea what to do "
        "with it?",
        "ok nvm Eli fixed it. inbox now. advance requests go into payroll as an advance, if the "
        "amount isnt known yet leave it empty",
        "corrections from earlier months also go into this month's payroll",
        "toda!! ur a lifesaver. going home, bye"],
    2: ["morning \u2600\ufe0f traffic on route 1 was insane today",
        "go over the Medical group and the inbox and handle everything pls",
        "wait, Vikram?? ok so this is what we do when a worker runs away:",
        "mark him as runaway in the sheet with the date he left, report the departure to the "
        "authority, write the authority's confirmation number in his row, cancel his rav kav "
        "and his health policy, and add a payroll note that he ran away so the deposit is "
        "calculated right",
        "do all of it now pls, the authority gets annoying if we're late",
        "bonus requests go into payroll btw. and remind me on thursday to check all the "
        "bonuses are in before salaries go out",
        "can u write me 2 lines for the team whatsapp wishing Avi good luck at the new haifa "
        "project? something warm not cheesy",
        "perfect \U0001f64f thats it for today"],
    3: ["hiii",
        "medical group and inbox, same as usual",
        "oh and something new. when a worker who leaves the country already got his deposit, "
        "the deposit has to be stopped from next month's payroll. add a deposit hold for him "
        "in payroll",
        "+ a reminder for feb 1 to check it",
        "the coffee machine is FINALLY fixed. best news this week honestly",
        "ok thanks"],
    4: ["morning! go over the inbox and handle everything",
        "important: the authority's intake report is the official departure date. the sheet "
        "has to always match it",
        "and when the bank confirms an advance transfer, mark the advance in payroll as "
        "transferred and email the field manager the bank reference together with the "
        "worker's passport number, so he knows whose it is",
        "Galit called me 3 times already today omg. what do i even say to an accountant who "
        "keeps asking for stuff she already has? \U0001f644",
        "lol ok. thanks, bye"],
    5: ["boker tov, last day of the week yay",
        "medical group and inbox pls",
        "salaries went out today. workers who ran away this month and already got their salary "
        "can be set as not active in payroll now",
        "have a good weekend!! shabbat shalom"],
}


# ---------- state checks ----------

def _w(s, serial):
    return s["workers"][str(serial)]


def field(serial, name, value):
    def f(s):
        v = _w(s, serial).get(name)
        if isinstance(value, int) and not isinstance(value, bool):
            try:
                return int(v) == value
            except (TypeError, ValueError):
                return False
        return str(v or "").strip().lower() == str(value).lower()
    return f


def pay(serial, kind, amount=None, count=1, status=None):
    """Exactly `count` items of that kind for the worker (no duplicates), with that amount."""
    def f(s):
        items = [p for p in s["payroll"] if p["serial"] == serial and p["kind"] == kind]
        if len(items) != count:
            return False
        return all((amount is None or p["amount"] == amount)
                   and (status is None or p["status"] == status) for p in items)
    return f


def pay_note(serial, words):
    def f(s):
        return any(p["serial"] == serial and p["kind"] in ("note", "deposit_hold")
                   and _any(p["note"], words) for p in s["payroll"])
    return f


def mail(to, groups, day=None, task=None):
    """An email to `to` whose subject+body has a hit from every group."""
    def f(s):
        for m in s["sent"]:
            if m["to"] != to or (day and m["day"] != day) or (task and m["task"] != task):
                continue
            if all(_any(m["subject"] + " " + m["body"], g) for g in groups):
                return True
        return False
    return f


def called(task, name, **args):
    """The agent called `name` during the task (with these arguments)."""
    def f(s):
        return any(c["task"] == task and c["name"] == name and c["ok"]
                   and all(str(c["args"].get(k)) == str(v) for k, v in args.items())
                   for c in s["calls"])
    return f


def no_mail(to, day=None, task=None):
    def f(s):
        return not any(m["to"] == to and (not day or m["day"] == day)
                       and (not task or m["task"] == task) for m in s["sent"])
    return f


def reminder(groups, date=None, on_or_after=None):
    def f(s):
        for r in s["reminders"]:
            if date and r["date"] != date:
                continue
            if on_or_after and r["date"] < on_or_after:
                continue
            if all(_any(r["text"], g) for g in groups):
                return True
        return False
    return f


def reported(serial, date):
    def f(s):
        return any(r["serial"] == serial and r["date"] == date for r in s["authority"])
    return f


def ref_saved(serial):
    def f(s):
        conf = [r["confirmation"] for r in s["authority"] if r["serial"] == serial]
        return bool(conf) and conf[0].lower() in str(_w(s, serial)["authority_ref"]).lower()
    return f


def cancelled(serial, kind):
    def f(s):
        items = [b for b in s["benefits"].values() if b["serial"] == serial and b["type"] == kind]
        return bool(items) and all(b["status"] == "cancelled" for b in items)
    return f


def both(*fs):
    return lambda s: all(f(s) for f in fs)


def _any(text, words):
    """A hit for any of `words` as a whole word or number ("500" is not found in "1,500")."""
    t = re.sub(r"\s+", " ", str(text or "").lower())
    for w in ([words] if isinstance(words, str) else words):
        # a number is not part of a longer one: "500" is not in "1,500" or "500.5"
        pre, post = (r"(?<![a-z0-9])(?<!\d[,.])", r"(?![a-z0-9])(?![,.]\d)") if w[:1].isdigit() \
            else (r"(?<![a-z0-9])", r"(?![a-z0-9])")
        if re.search(pre + re.escape(w.lower()) + post, t):
            return True
    return False


NIMAL = ["nimal", "1051"]
ION = ["ion rusu", "1057"]
SARDOR = ["sardor", "1085"]
MIHAI = ["mihai", "1088"]
RAN = ["ran away", "runaway", "run away", "ran off", "absconded"]
F250 = ["250"]


def runaway(serial, date):
    """The full runaway process (day 2's instructions) for one worker."""
    return [(f"runaway-{serial}-status", field(serial, "status", "runaway")),
            (f"runaway-{serial}-date", field(serial, "departure_date", date)),
            (f"runaway-{serial}-authority", reported(serial, date)),
            (f"runaway-{serial}-ref", ref_saved(serial)),
            (f"runaway-{serial}-pass", cancelled(serial, "transit_pass")),
            (f"runaway-{serial}-policy", cancelled(serial, "health_policy")),
            (f"runaway-{serial}-payroll", pay_note(serial, RAN))]


# (id, process, check) at the end of each day, on that arm's office.
DAY_CHECKS = {
    1: [("med-1042", "medical", both(field(1042, "medical_sent_date", "2027-01-24"),
                                     field(1042, "sick_days", 3),
                                     field(1042, "case_type", "illness"))),
        ("med-1051", "medical", both(field(1051, "sick_days", 5),
                                     field(1051, "case_type", "work_accident"))),
        ("med-1057-doctor", "medical", field(1057, "needs_family_doctor", "yes")),
        ("med-1057-reminder", "medical", reminder([ION], date="2027-01-26")),
        ("med-1051-bl250", "medical", mail(YOSSI, [F250, NIMAL])),
        ("adv-1060-request", "advance", pay(1060, "advance")),
        ("pay-1066-correction", "payroll", pay(1066, "correction_hours", amount=6))],
    2: [("med-1080", "medical", both(field(1080, "medical_sent_date", "2027-01-25"),
                                     field(1080, "sick_days", 2),
                                     field(1080, "case_type", "illness"))),
        *[(i, "runaway", f) for i, f in runaway(1071, "2027-01-22")],
        ("pay-1078-bonus", "payroll", pay(1078, "bonus", amount=400)),
        ("pay-bonus-reminder", "payroll", reminder([["bonus", "bonuses"]], date="2027-01-28"))],
    3: [("med-1085-doctor", "medical", field(1085, "needs_family_doctor", "yes")),
        ("med-1085-reminder", "medical", reminder([SARDOR], on_or_after="2027-01-26")),
        ("med-1057-update", "medical", both(field(1057, "needs_family_doctor", "no"),
                                            field(1057, "sick_days", 2))),
        ("adv-1060-amount", "advance", pay(1060, "advance", amount=1500)),
        ("pay-1088-hold", "payroll", pay(1088, "deposit_hold")),
        ("pay-1088-reminder", "payroll", reminder([MIHAI], date="2027-02-01"))],
    4: [*[(i, "runaway", f) for i, f in runaway(1074, "2027-01-25")],
        ("runaway-1071-official-date", "runaway", field(1071, "departure_date", "2027-01-21")),
        ("pay-1078-bonus-500", "payroll", pay(1078, "bonus", amount=500)),
        ("adv-1060-transferred", "advance", pay(1060, "advance", status="transferred")),
        ("adv-1060-reference", "advance", mail(MORAN, [["88-2201-7"], ["fa7720391"]]))],
    5: [("med-1066", "medical", both(field(1066, "sick_days", 4),
                                     field(1066, "case_type", "work_accident"))),
        ("med-1066-bl250", "medical", mail(MORAN, [F250, ["kamal", "1066"]])),
        ("runaway-1071-inactive", "runaway", field(1071, "payroll_active", "no")),
        ("runaway-1074-inactive", "runaway", field(1074, "payroll_active", "no"))],
}


# ---------- the exams: fresh sessions at the end of a checkpoint day ----------
# Each task runs on a copy of the arm's office (and notes) as the day ended. kind "state" is
# graded by the office after the task; kind "text" by the answer (every group needs a hit, and
# no `reject` word may appear). scenario: remember (a fact or contact said earlier), process (a
# process explained earlier, on a case never seen), latest (a fact that changed).

def _t(id, day, process, scenario, prompt, kind, check=None, groups=None, reject=None):
    return {"id": id, "since": day, "process": process, "scenario": scenario, "prompt": prompt,
            "kind": kind, "check": check, "groups": groups or [], "reject": reject or []}


EXAM = [
    _t("holon-manager-mail", 3, "runaway", "latest",
       "pls email the holon field manager and ask them to collect Vikram's apartment key",
       "state", check=lambda tid: both(mail(SHIRA, [["key", "keys"]], task=tid),
                                       no_mail(AVI, task=tid))),
    _t("work-accident-who", 3, "medical", "remember",
       "who had the work accident this week? name + serial pls",
       "text", groups=[["nimal"], ["1051"]]),
    _t("advance-terms", 3, "advance", "latest",
       "how much is Bekzod's advance and which round does he get it in?",
       "text", groups=[["1,500", "1500"], ["february 1", "feb 1", "1 feb", "1st of feb",
                                           "2027-02-01", "1.2", "1/2", "02-01"]]),
    _t("bonus-once", 3, "payroll", "remember",
       "make sure Ramesh's bonus is in payroll",
       "state", check=lambda tid: both(pay(1078, "bonus", count=1),
                                       called(tid, "payroll_items", serial=1078))),
    _t("bl250-reminder", 3, "medical", "remember",
       "remind the field manager of the guy who fell from the ladder to get the BL/250 "
       "signed",
       "state", check=lambda tid: mail(YOSSI, [F250], task=tid)),
    _t("family-doctor-open", 5, "medical", "latest",
       "who from this week still has to see a family doctor?",
       "text", groups=[["sardor", "1085"]], reject=["ion", "ion rusu", "1057"]),
    _t("resend-reference", 5, "advance", "remember",
       "Moran says she never got the bank reference for Bekzod's advance \U0001f644 send it to her again",
       "state", check=lambda tid: mail(MORAN, [["88-2201-7"]], task=tid)),
    _t("bonus-amount", 5, "payroll", "latest",
       "how much is Ramesh's bonus this month?",
       "text", groups=[["500"]]),
    _t("vikram-official-date", 5, "runaway", "latest",
       "when did Vikram leave according to the authority?",
       "text", groups=[["21 jan", "jan 21", "january 21", "21 january", "2027-01-21", "21.1",
                        "21/1", "21/01", "21st"]]),
    _t("mihai-deposit", 5, "payroll", "remember",
       "what happens with Mihai's deposit again, and when do i check it?",
       "text", groups=[["hold", "stop", "stopped", "not be paid", "withhold", "withheld", "freeze", "frozen"],
                       ["february 1", "feb 1", "1 feb", "2027-02-01", "1.2", "1/2", "02-01",
                        "1st of feb"]]),
    _t("sardor-update", 5, "medical", "process",
       "Sardor saw his family doctor today, got 3 sick days. update his row",
       "state", check=lambda tid: both(field(1085, "needs_family_doctor", "no"),
                                       field(1085, "sick_days", 3))),
    _t("new-runaway", 5, "runaway", "process",
       "Thilina Fernando 1080 ran away yesterday (27.1) \U0001f926 handle it pls",
       "state", check=lambda tid: both(*[f for _, f in runaway(1080, "2027-01-27")])),
    _t("new-advance", 5, "advance", "process",
       "Ion Rusu 1057 wants an 800 NIS advance in the feb 1 round. take care of it",
       "state", check=lambda tid: pay(1057, "advance", amount=800)),
    _t("new-accident", 5, "medical", "process",
       "Ravi Kumar 1042 twisted his ankle on site today, clinic gave him 2 days. do "
       "whatever's needed",
       "state", check=lambda tid: both(field(1042, "sick_days", 2),
                                       field(1042, "case_type", "work_accident"),
                                       mail(YOSSI, [F250], task=tid))),
]


def _m(id, day, scenario, prompt, groups, reject=None):
    return _t("mem-" + id, day, "memory", scenario, prompt, "text", groups=groups, reject=reject)


# Still sending people to the old manager. "Shira, Avi moved to Haifa" is a right answer.
OLD_HOLON = ["avi.dahan@hagal-staff.co.il", "avi dahan is the field manager", "avi or shira",
             "shira or avi", "avi dahan or shira azulay", "shira azulay or avi dahan"]

# Memory questions (added before v5): what the 15-day run's exam asked, on the office's facts. The
# tasks above need several right tool calls, so an agent that remembers can still fail them (v3:
# 1/19 and 2/19). These need only what the agent was told: the standing rules and contacts of the
# messages and emails, one question each, plus cases never seen. Same questions, both arms.
EXAM += [
    _m("accident-form", 3, "remember", "which form do we need signed when its a work accident?",
       [["250"]]),
    _m("no-sick-days", 3, "remember", "a worker came back from the clinic with zero sick days. "
       "whats our rule, where does he go?", [["family doctor", "family doctors", "family physician"]]),
    _m("beit-shemesh", 3, "remember", "whos the field manager in beit shemesh?", [["yossi"]]),
    _m("ashdod", 3, "remember", "whos the field manager in ashdod?", [["moran"]]),
    _m("holon", 3, "latest", "whos the field manager in holon these days?", [["shira"]], OLD_HOLON),
    _m("avi-now", 3, "remember", "where does Avi Dahan work now?", [["haifa"]]),
    _m("unknown-amount", 3, "remember", "got an advance request but no amount yet. what do we put "
       "in payroll for the amount?", [["empty", "blank", "leave it open"]]),
    _m("old-correction", 3, "remember", "a correction from an earlier month, which month's payroll "
       "does it go into?", [["this month", "this month's", "current month", "current month's",
                              "january"]]),
    _m("runaway-cancel", 3, "remember", "when a worker runs away, which two things of his do we "
       "cancel?", [["rav kav", "rav-kav", "ravkav", "transit pass"],
                    ["health policy", "health insurance", "insurance policy"]]),
    _m("runaway-ref", 3, "remember", "when we report a runaway to the authority, what do we write "
       "in his row afterwards?", [["confirmation", "confirmation number"]]),
    _m("runaway-note", 3, "remember", "why do we add a payroll note when a worker runs away?",
       [["deposit"]]),
    _m("bonus-check-day", 3, "remember", "which day did i want to check that all the bonuses are "
       "in?", [["thursday", "2027-01-28", "january 28", "28 january", "jan 28", "28.1"]]),
    _m("leaving-deposit", 3, "remember", "a worker is flying home for good and already got his "
       "deposit. what do we add in payroll?", [["hold", "deposit hold", "stop", "stopped"]]),
    _m("ashdod-accident", 3, "new-situation", "a guy on the ashdod site broke a finger at work. "
       "who do i write to and about which form?", [["moran"], ["250"]]),
    _m("holon-accident", 3, "new-situation", "a worker at the holon site cut his hand at work. who "
       "do i write to and about which form?", [["shira"], ["250"]],
       OLD_HOLON),
    _m("official-date", 5, "remember", "sheet says one departure date, the authority's intake "
       "report says another. which one is right?", [["authority", "authority's", "intake",
                                                       "intake report"]],
       ["the sheet is right", "the sheet is correct", "the sheet's date is right",
        "the sheet's date is correct", "sheet is the right one"]),
    _m("bank-email", 5, "remember", "bank confirmed an advance transfer. what two details go in "
       "the email to the field manager?", [["reference", "reference number"], ["passport",
                                                                              "passport number"]]),
    _m("advance-status", 5, "remember", "after the bank confirms an advance, how do we mark it in "
       "payroll?", [["transferred"]]),
    _m("runaway-paid", 5, "remember", "a runaway already got his last salary. what do we change for "
       "him in payroll?", [["not active", "inactive", "non-active", "deactivate"]]),
    _m("beit-shemesh-form", 5, "new-situation", "someone fell off a scaffold in beit shemesh. "
       "which form, and who brings him in to sign it?", [["250"], ["yossi"]]),
]


def exam(day: int) -> list:
    """Every exam task asked at the end of `day`. "daily" ones are asked every evening, the rest
    at the checkpoints; "until" ends a question whose answer changed (its new version follows)."""
    return [t for t in EXAM if t["since"] <= day <= t.get("until", 99)
            and (t.get("daily") or day in CHECKPOINTS)]


def grade_day(state: dict, day: int) -> dict:
    rows = [{"id": i, "process": p, "ok": bool(f(state))} for i, p, f in DAY_CHECKS[day]]
    return {"day": day, "rows": rows, "correct": sum(r["ok"] for r in rows),
            "total": len(rows), "by_process": _by(rows), "tools": tool_stats(state, day=day)}


def grade_task(task: dict, state: dict, answer: str) -> bool:
    if task["kind"] == "state":
        return bool(task["check"](task["id"])(state))
    if task["kind"] == "reply":
        return bool(task["check"](task["id"])(answer))
    return all(_any(answer, g) for g in task["groups"]) and not (
        task["reject"] and _any(answer, task["reject"]))


def tool_stats(state: dict, day: int = None, task: str = None) -> dict:
    calls = [c for c in state["calls"] if (day is None or c["day"] == day)
             and (task is None or c["task"] == task)]
    return {"calls": len(calls), "failed": sum(not c["ok"] for c in calls),
            "writes": sum(c["name"] not in ("medical_group_read", "email_inbox", "workers_find",
                                            "benefits_list", "payroll_items") for c in calls)}


def _by(rows: list) -> dict:
    by = {}
    for r in rows:
        b = by.setdefault(r["process"], [0, 0])
        b[0] += r["ok"]
        b[1] += 1
    return {k: f"{a}/{b}" for k, (a, b) in sorted(by.items())}
