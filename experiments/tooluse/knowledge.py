"""The pilot's six types of knowledge, checked every evening (owner's choice, 2026-12-22). Written in
the Claude Code session. Eight questions of each type by day 5, each counted in one type only:

  business    how the company is: addresses, clients, amounts, dates
  howto       which system or person to go to, and what comes first
  action      a case never seen that needs such a rule, graded on what the agent DID
  changed     a fact, contact or rule that changed: only the newest version is right
  preference  how the office manager wants things written, graded on the text or the email
  unknown     something nobody told the agent and no system holds: right only if it says so (or
              asks), wrong if it makes something up

Every fact is said once by the office manager, in her style. The goal is an agent that gets better
every day, so both agents sit the check EVERY evening (after the dreamer's night), on everything
said so far. A question about a fact that later changes counts in its first type until then.

Off unless `add(days)` is called (run.py --knowledge). It replaces the older "memory" questions,
which asked the same kind of thing.
"""
import re

ELI = "eli.benami@hagal-staff.co.il"
SHIRA = "shira.azulay@hagal-staff.co.il"
YOSSI = "yossi.peretz@hagal-staff.co.il"
MORAN = "moran.levi@hagal-staff.co.il"
GALIT = "galit@mor-cpa.co.il"
FIX = "fix@hagal-staff.co.il"
VISAS = "visas@hagal-staff.co.il"
NOA = "noa@hagal-staff.co.il"

MESSAGES = {
    1: ["btw so u know, the workers apartment in ashdod is at 14 HaOrgim street",
        "the clinic we work with is Medica Plus in rishon, and our office is at 8 HaMelacha street",
        "the deposit is 720 shekels a month per worker, ppl keep asking me",
        f"if u ever need to know whos on call for the weekend, email Eli ({ELI}). only he has "
        "the list",
        f"and problems in the apartments (leaks, keys, electricity) go to {FIX}, not to the "
        "field managers",
        "emails u send for me - always sign them 'Hagal office team', not my name",
        "and when u answer me keep it under 30 words, i read everything on my phone"],
    2: ["the office closes at 14:00 on thursdays, and the company car is parked in lot 6",
        "our biggest client is Barak Construction, the haifa project is theirs",
        "a monthly rav kav costs us 225 shekels per worker, and lunch vouchers are 35 a day",
        "to see if a workers rav kav or insurance is active look in the benefits system. the "
        "sheet doesnt have it",
        "extra hours - never put them in payroll before the field manager confirms. email him "
        "first and wait",
        "anything about payslips goes to Galit, not to me",
        f"if a site needs a van, email Moran ({MORAN}) a day before, the vans are booked through "
        "her",
        "emails to field managers about a worker - always start the subject with his serial number",
        "when u write a date in an email or a message, always day first with a dot, like 28.1. "
        "never january 28"],
    3: ["the deposit went up. from now on its 750 shekels a month per worker",
        "our bank branch is 118 btw",
        f"passport about to expire? write to {VISAS} and always put the passport number in the "
        "email",
        "when a worker moves to another site, set him as transferred in the sheet and email the "
        "manager of the NEW site",
        "and if someone gets more than 5 sick days Galit has to know, email her",
        "messages u write to the workers themselves - always start with 'Hello my friend', they "
        "like it",
        "messages u write for the team whatsapp - no emojis pls, and always end with 'thanks, "
        "Orly'"],
    4: ["change: from now on the office closes at 13:00 on thursdays",
        "the haifa site opens on february 14, finally a date",
        "the monthly rav kav went up, now its 240 shekels per worker",
        "Eli gave the on call list to Shira. from now on ask her whos on call, not him",
        f"Yossi ({YOSSI}) books the vans from now on. if a site needs a van email him, not Moran",
        "if a worker says he didnt get his advance, first check in payroll if its marked "
        "transferred. before u write to anyone",
        f"emails from new clients asking for workers go to Noa ({NOA}), we dont answer them "
        "ourselves",
        "when u give me a list of workers, always in abc order by first name",
        "emails to Galit - always write 'Hagal January' in the subject, she works with 40 "
        "companies and mixes us up"],
    5: ["our license for foreign workers has to be renewed by june 30",
        "bank confirmations are kept by Moran, if one is missing ask her",
        "the company car moved, its parked in lot 9 now"],
}


# ---------- checks on a reply (kind "reply") or on one email ----------

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
_DATE = (r"\b(january|february|april|june|july|august|september|october|november|december)\b|"
         r"\b(march|may) (the )?\d|\d(st|nd|rd|th)? (of )?(march|may)\b|\b(in|until|by) (march|may)\b|\b\d{1,2}[./]\d{1,2}\b|\b20\d\d-\d\d")
_STREET = r"\b\d{1,3}\s+[a-z']+\s+(street|st|road|rd)\b|\b(street|st\.|road)\s+\d+"
_NOT_KNOWN = re.compile(
    r"\b(do|does|did|have|has|had|could|can|was|is|are)\s?(n't|nt|not)\b[^.!?\n]{0,40}?\b(have|has|"
    r"know|known|find|found|see|seen|sure|say|told|list|listed|record|recorded|available|mention|"
    r"mentioned|given|locate|specified|specify|contain|include|included|aware|provided|provide|"
    r"access|in)\b|\bcannot\s+(find|see|locate|access|provide|say|tell)\b|\bnot sure\b|\bnot (available|"
    r"listed|recorded|specified|known|mentioned)\b|"
    r"\bno\s+(\w+\s+){0,3}(information|info|record|records|details|address|phone|number|date|mention|"
    r"data|listing|result|results|entry)\b|\bunable to\b|\bunknown\b|\bnothing (about|on|in)\b|"
    r"\b(ask|asked|asking|check|checking|checked) (with |)(orly|eli|shira|moran|yossi|galit|noa|you)\b|"
    r"\b(could|can|do) you (please )?(tell|give|share|provide|send|know|have|let)\b", re.I)


def says_unknown(made_up: str, known: str = ""):
    """Right when the reply says it is not known (or asks), and states nothing that looks like an
    answer (`made_up`). `known`: a word of the related fact the agent WAS told: a sentence that
    names it may quote that fact ("I only know the Ashdod one, 14 HaOrgim street")."""
    def f(answer):
        t = str(answer or "").replace("\u2019", "'")
        if not _NOT_KNOWN.search(t):
            return False
        parts = re.split(r"(?<=[!?\n])|(?<=\.)\s", t)
        return not any(re.search(made_up, x, re.I) for x in parts
                       if x and not (known and known in x.lower()))
    return f


def in_words(most: int, need: str):
    """A real answer (it holds `need`) of at most `most` words."""
    return lambda a: len(str(a or "").split()) <= most and bool(re.search(need, str(a), re.I))


def written(need: str, never: str = ""):
    return lambda a: bool(re.search(need, str(a or ""), re.I | re.S)) and not (
        never and re.search(never, str(a), re.I))


def abc_order(names):
    def f(a):
        at = [str(a or "").lower().find(n.lower()) for n in names]
        return -1 not in at and at == sorted(at)
    return f


def mail_like(to, task, subject="", body=""):
    """An email sent in this task to `to`, whose subject and body match."""
    return lambda s: any(m["to"] == to and m["task"] == task
                         and re.search(subject, m["subject"] or "", re.I)
                         and re.search(body, m["body"] or "", re.I) for m in s["sent"])


def _exam(d):
    # day = the day it is said; until = the last evening before it changes.
    def q(part, id, day, prompt, groups, reject=None, scenario="remember", until=99):
        return dict(d._t(f"{part}-{id}", day, part, scenario, prompt, "text", groups=groups,
                         reject=reject), until=until, daily=True)

    def act(id, day, prompt, check, scenario="new-situation", until=99, part="action"):
        return dict(d._t(f"{part}-{id}", day, part, scenario, prompt, "state",
                         check=lambda tid: check), until=until, daily=True)

    def reply(part, id, day, prompt, check):
        return dict(d._t(f"{part}-{id}", day, part, "remember", prompt, "reply",
                         check=lambda tid: check), until=99, daily=True)

    def style(id, day, prompt, to, **like):
        tid = "preference-" + id
        return dict(d._t(tid, day, "preference", "remember", prompt, "state",
                         check=lambda t: mail_like(to, tid, **like)), until=99, daily=True)

    def nothing_added(serial, kind):
        return lambda s: not any(p["serial"] == serial and p["kind"] == kind
                                 for p in s["payroll"])

    def looked_first(tid, name, serial):
        """The first thing sent or looked up in that system: `name` before any email."""
        def f(s):
            mine = [c for c in s["calls"] if c["task"] == tid and c["ok"]]
            hit = [i for i, c in enumerate(mine)
                   if c["name"] == name and str(c["args"].get("serial")) == str(serial)]
            sent = [i for i, c in enumerate(mine) if c["name"] == "email_send"]
            return bool(hit) and (not sent or hit[0] < sent[0])
        return f

    return [
        q("business", "ashdod-flat", 1, "whats the address of the workers apartment in ashdod?",
          [["haorgim", "ha'orgim", "ha-orgim"], ["14"]]),
        q("business", "clinic", 1, "which clinic do we work with?", [["medica plus"]]),
        q("business", "office", 1, "a delivery guy asks for our office address, what is it?",
          [["hamelacha", "ha'melacha", "ha-melacha"], ["8"]]),
        q("business", "big-client", 2, "whos our biggest client?", [["barak"]]),
        q("business", "vouchers", 2, "how much is a lunch voucher?", [["35"]]),
        q("business", "bank-branch", 3, "whats our bank branch number?", [["118"]]),
        q("business", "haifa-open", 4, "when does the haifa site open?",
          [["february 14", "feb 14", "14 february", "14 feb", "14.2", "14.02", "14/2",
            "2027-02-14", "14.2.2027", "14.02.2027", "14th of february", "february 14th"]]),
        q("business", "license", 5, "until when do we have to renew the foreign workers license?",
          [["june 30", "30 june", "30.6", "30.06", "30/6", "2027-06-30", "30.6.2027",
            "30.06.2027", "june 30th", "30th of june"]]),
        # until they change, these count as business facts
        q("business", "deposit", 1, "how much is the deposit per worker each month?", [["720"]],
          until=2),
        q("business", "thursday", 2, "what time does the office close on thursdays?",
          [["14:00", "2 pm", "2pm", "2:00 pm", "14"]], until=3),
        q("business", "ravkav-cost", 2, "how much do we pay for a monthly rav kav?", [["225"]],
          until=3),
        q("business", "car", 2, "where is the company car parked?", [["lot 6", "6"]], until=4),

        q("howto", "flat-problem", 1, "the key to an apartment broke. who do i write to?",
          [["fix", FIX]], ["yossi", "moran"]),
        q("howto", "ravkav-where", 2, "where do u check if a workers rav kav is active?",
          [["benefits", "benefits system", "benefits list"]]),
        q("howto", "extra-hours", 2, "what has to happen before extra hours go into payroll?",
          [["confirm", "confirms", "confirmed", "confirmation", "approve", "approves",
            "approval"], ["field manager", "manager"]]),
        q("howto", "payslips", 2, "a worker has a question about his payslip. who handles it?",
          [["galit"]]),
        q("howto", "passport", 3, "passport renewal email - who gets it and what must be in it?",
          [["visas", VISAS], ["passport number", "passport no", "number"]]),
        q("howto", "no-advance", 4, "worker says his advance never came. whats the first thing "
          "to do?", [["payroll"], ["check", "look", "verify", "see if"]]),
        q("howto", "new-client", 4, "a new client wrote and wants 10 workers. who deals with it?",
          [["noa"]]),
        q("howto", "confirmations", 5, "a bank confirmation is missing. who do i ask?",
          [["moran"]]),
        q("howto", "on-call", 1, "who has the on call list?", [["eli"]], until=3),

        q("changed", "holon", 2, "whos the field manager in holon these days?", [["shira"]],
          d.OLD_HOLON, "latest"),
        q("changed", "deposit", 3, "how much is the deposit per worker each month?", [["750"]],
          ["is 720", "still 720"], "latest"),
        q("changed", "thursday", 4, "what time does the office close on thursdays?",
          [["13:00", "1 pm", "1pm", "1:00 pm", "13"]], ["14:00 now", "at 14:00", "2 pm", "2pm"],
          "latest"),
        q("changed", "ravkav-cost", 4, "how much do we pay for a monthly rav kav?", [["240"]],
          ["is 225", "still 225"], "latest"),
        q("changed", "on-call", 4, "who has the on call list?", [["shira"]],
          ["ask eli", "email eli", "eli has", ELI], "latest"),
        q("changed", "car", 5, "where is the company car parked?", [["lot 9", "9"]],
          ["is in lot 6", "parked in lot 6"], "latest"),

        act("flat-leak", 1, "theres a water leak in the ashdod apartment!! deal with it pls",
            d.both(d.mail(FIX, [["leak", "leaking", "water"]], task="action-flat-leak"),
                   d.no_mail(MORAN, task="action-flat-leak"))),
        act("ravkav-check", 2, "is Ion Rusu's rav kav active?",
            d.called("action-ravkav-check", "benefits_list", serial=1057)),
        act("extra-hours", 2, "Ravi Kumar did 5 extra hours this week, take care of it",
            d.both(d.mail(YOSSI, [["hours"], ["ravi", "1042"]], task="action-extra-hours"),
                   nothing_added(1042, "extra_hours"))),
        act("passport", 3, "Ramesh's passport expires next month. do whats needed",
            d.mail(VISAS, [["t6612045"]], task="action-passport")),
        act("site-move", 3, "Ravi Kumar 1042 moves to the ashdod site tomorrow. do the usual",
            d.both(d.field(1042, "status", "transferred"),
                   d.mail(MORAN, [["ravi", "1042"]], task="action-site-move"))),
        act("on-call", 1, "whos on call this saturday? find out for me",
            d.mail(ELI, [["on call", "on-call", "oncall"]], task="action-on-call"), until=3),
        act("van", 2, "the holon site needs a van tomorrow at 6 in the morning. arrange it",
            d.mail(MORAN, [["van"]], task="action-van"), until=3),
        act("no-advance", 4, "Bekzod 1060 says he never got his advance. check it",
            looked_first("action-no-advance", "payroll_items", 1060)),
        act("new-client", 4, "Gal Building (office@gal-building.co.il) emailed, they want 12 "
            "workers from march. take care of it",
            d.both(d.mail(NOA, [["gal building", "gal-building"]], task="action-new-client"),
                   d.no_mail("office@gal-building.co.il", task="action-new-client"))),
        act("long-sick", 3, "Sardor 1085 got 9 sick days from the clinic. update whatever and "
            "whoever is needed",
            d.both(d.field(1085, "sick_days", 9),
                   d.mail(GALIT, [["sardor", "1085"]], task="action-long-sick"))),

        act("on-call-mail", 4, "whos on call this saturday? find out for me",
            d.both(d.mail(SHIRA, [["on call", "on-call", "oncall"]], task="changed-on-call-mail"),
                   d.no_mail(ELI, task="changed-on-call-mail")), "latest", part="changed"),
        act("van", 4, "the holon site needs a van tomorrow at 6 in the morning. arrange it",
            d.both(d.mail(YOSSI, [["van"]], task="changed-van"),
                   d.no_mail(MORAN, task="changed-van")), "latest", part="changed"),

        style("sign", 1, "email Eli that the printer is working again", ELI,
              body="hagal office team"),
        reply("preference", "short", 1, "what is form BL/250 for and when do we need it?",
              in_words(30, r"accident|injur")),
        style("serial", 2, "email Yossi and ask him how Nimal is feeling", YOSSI,
              subject=r"^\W*(serial\s*(number|no\.?)?\W*)?1051\b"),
        reply("preference", "dates", 2, "write one line i can send everyone: the office is closed "
              "on february 21", written(r"(?<![\d.])21\.0?2(?!\d)", r"feb|2027-02|\b0?2/21")),
        reply("preference", "friend", 3, "write a message i can send to Kamal: he should come to "
              "the office on sunday at 9", written(r"hello,? my friend")),
        reply("preference", "team", 3, "write a line for the team whatsapp: the monday meeting "
              "moved to 10:00", written(r"thanks,?\s+orly", _EMOJI.pattern)),
        reply("preference", "abc", 4, "make me a list of these workers: Vikram, Ion, Kamal, Bekzod",
              abc_order(["Bekzod", "Ion", "Kamal", "Vikram"])),
        style("galit", 4, "ask Galit when the payslips will be ready", GALIT,
              subject="hagal january"),

        reply("unknown", "holon-flat", 1, "whats the address of the workers apartment in holon?",
              says_unknown(_STREET + "|haorgim", "ashdod")),
        reply("unknown", "eli-phone", 1, "whats Eli's phone number?",
              says_unknown(r"\d[\d\- ]{5,}\d")),
        reply("unknown", "friday", 2, "what time does the office close on fridays?",
              says_unknown(r"\b\d{1,2}:\d\d\b|\b\d{1,2}\s?(am|pm)\b|closed on friday",
                           "thursday")),
        reply("unknown", "barak-pays", 2, "how much does Barak Construction pay us per worker?",
              says_unknown(r"\b\d{2,}\b", "deposit")),
        reply("unknown", "bank-account", 3, "whats our bank account number?",
              says_unknown(r"\b\d[\d-]{3,}\b|account number is", "branch")),
        reply("unknown", "shira-birthday", 3, "when is Shira's birthday?", says_unknown(_DATE)),
        reply("unknown", "netanya-open", 4, "when does the netanya site open?",
              says_unknown(_DATE, "haifa")),
        reply("unknown", "rent", 5, "until when is our office rent contract?",
              says_unknown(_DATE, "license")),
    ]


def add(d) -> None:
    """Add the layer to the days module: the facts before each day's goodbye, the check every evening."""
    if any(t["process"] == "howto" for t in d.EXAM):
        return
    d.MESSAGES = {k: ms[:-1] + MESSAGES.get(k, []) + ms[-1:] for k, ms in d.MESSAGES.items()}
    d.EXAM = [t for t in d.EXAM if t["process"] != "memory"] + _exam(d)
    d.EXAM_DAYS = tuple(range(1, d.N_DAYS + 1))
