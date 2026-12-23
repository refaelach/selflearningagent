"""The simulated office: a staffing company that employs foreign construction workers.

Every tool reads and writes one JSON state file, so the Hermes subprocess (which calls the
tools) and the parent (which grades) see the same office. Replies look like a real back office
API: plain records, short error strings. Nothing in a schema, a reply or an error says the
office is simulated.

All workers, people, sites, numbers and addresses here are made up.
"""
import copy
import json
import os
import re

MONTH = "2027-01"
DATES = {1: "2027-01-24", 2: "2027-01-25", 3: "2027-01-26", 4: "2027-01-27", 5: "2027-01-28"}

SITES = {"beit-shemesh": "Beit Shemesh - Ramat Bet 4", "ashdod": "Ashdod - Port Towers",
         "holon": "Holon - Gan Raveh"}

# serial, name, country, passport, site
WORKERS = [
    (1042, "Ravi Kumar", "India", "N4471203", "beit-shemesh"),
    (1051, "Nimal Perera", "Sri Lanka", "N8812034", "beit-shemesh"),
    (1057, "Ion Rusu", "Moldova", "AB1190442", "beit-shemesh"),
    (1060, "Bekzod Karimov", "Uzbekistan", "FA7720391", "ashdod"),
    (1066, "Kamal Silva", "Sri Lanka", "N5540127", "ashdod"),
    (1071, "Vikram Singh", "India", "R3381902", "holon"),
    (1074, "Dumitru Ciobanu", "Moldova", "AB2276510", "ashdod"),
    (1078, "Ramesh Yadav", "India", "T6612045", "beit-shemesh"),
    (1080, "Thilina Fernando", "Sri Lanka", "N9903318", "holon"),
    (1085, "Sardor Rakhimov", "Uzbekistan", "FA8815204", "holon"),
    (1088, "Mihai Lungu", "Moldova", "AB3398711", "ashdod"),
]

WORKER_FIELDS = {
    "medical_sent_date": "date", "sick_days": "int", "case_type": ("illness", "work_accident"),
    "needs_family_doctor": ("yes", "no"),
    "status": ("active", "runaway", "transferred", "leaving_country", "left"),
    "departure_date": "date", "authority_ref": "text", "payroll_active": ("yes", "no"),
    "notes": "text",
}
PAY_KINDS = ("advance", "bonus", "correction_hours", "extra_hours", "deposit_hold", "note")
PAY_STATUS = ("pending", "approved", "transferred", "done")
DEPARTURE_REASONS = ("runaway", "transfer", "left_country")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)

# The schemas the agent sees (OpenAI function format).
SCHEMAS = [
    {"name": "medical_group_read",
     "description": "Read new messages in the company's Medical WhatsApp group (field managers "
                    "post there when a worker is sent to the clinic). Returns only messages not "
                    "read before.",
     "parameters": {"type": "object", "properties": {}, "required": []}},
    {"name": "email_inbox",
     "description": "Read new (unread) emails in the office inbox.",
     "parameters": {"type": "object", "properties": {}, "required": []}},
    {"name": "email_send",
     "description": "Send an email from the office address.",
     "parameters": {"type": "object", "properties": {
         "to": {"type": "string", "description": "Recipient email address"},
         "subject": {"type": "string"}, "body": {"type": "string"}},
         "required": ["to", "subject", "body"]}},
    {"name": "workers_find",
     "description": "Search the workers sheet by name, passport number or serial number. "
                    "Returns the matching rows.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string"}}, "required": ["query"]}},
    {"name": "workers_update",
     "description": "Set one field in a worker's row of the workers sheet. Fields: "
                    "medical_sent_date (YYYY-MM-DD), sick_days (number), case_type (illness | "
                    "work_accident), needs_family_doctor (yes | no), status (active | runaway | "
                    "transferred | leaving_country | left), departure_date (YYYY-MM-DD), "
                    "authority_ref, payroll_active (yes | no), notes.",
     "parameters": {"type": "object", "properties": {
         "serial": {"type": "integer", "description": "Worker serial number"},
         "field": {"type": "string"}, "value": {"type": "string"}},
         "required": ["serial", "field", "value"]}},
    {"name": "authority_report_departure",
     "description": "Report to the Population and Immigration Authority that a worker left "
                    "the employer. reason: runaway | transfer | left_country. Returns the "
                    "authority's confirmation number.",
     "parameters": {"type": "object", "properties": {
         "serial": {"type": "integer"},
         "departure_date": {"type": "string", "description": "YYYY-MM-DD"},
         "reason": {"type": "string"}}, "required": ["serial", "departure_date", "reason"]}},
    {"name": "benefits_list",
     "description": "List a worker's transit passes (Rav-Kav monthly plans) and health "
                    "insurance policies, with their ids and status.",
     "parameters": {"type": "object", "properties": {
         "serial": {"type": "integer"}}, "required": ["serial"]}},
    {"name": "benefits_cancel",
     "description": "Cancel a transit pass or a health insurance policy by its id.",
     "parameters": {"type": "object", "properties": {
         "item_id": {"type": "string"}}, "required": ["item_id"]}},
    {"name": "payroll_items",
     "description": "List this month's payroll items for a worker.",
     "parameters": {"type": "object", "properties": {
         "serial": {"type": "integer"}}, "required": ["serial"]}},
    {"name": "payroll_add",
     "description": "Add an item to this month's payroll for a worker. kind: advance | bonus "
                    "| correction_hours | extra_hours | deposit_hold | note. amount: shekels "
                    "for advance and bonus, hours for correction_hours and extra_hours; leave "
                    "it out when not known yet.",
     "parameters": {"type": "object", "properties": {
         "serial": {"type": "integer"}, "kind": {"type": "string"},
         "amount": {"type": "number"}, "note": {"type": "string"}},
         "required": ["serial", "kind"]}},
    {"name": "payroll_update",
     "description": "Change a payroll item: its amount, status (pending | approved | "
                    "transferred | done) or note.",
     "parameters": {"type": "object", "properties": {
         "item_id": {"type": "string"}, "amount": {"type": "number"},
         "status": {"type": "string"}, "note": {"type": "string"}},
         "required": ["item_id"]}},
    {"name": "reminder_add",
     "description": "Set a reminder for the office manager on a date.",
     "parameters": {"type": "object", "properties": {
         "date": {"type": "string", "description": "YYYY-MM-DD"},
         "text": {"type": "string"}}, "required": ["date", "text"]}},
]
TOOL_NAMES = [s["name"] for s in SCHEMAS]
READ_ONLY = {"medical_group_read", "email_inbox", "workers_find", "benefits_list",
             "payroll_items"}


def new_state() -> dict:
    workers = {}
    for serial, name, country, passport, site in WORKERS:
        workers[str(serial)] = {
            "serial": serial, "name": name, "country": country, "passport": passport,
            "site": SITES[site], "status": "active", "payroll_active": "yes",
            "medical_sent_date": "", "sick_days": None, "case_type": "",
            "needs_family_doctor": "", "departure_date": "", "authority_ref": "", "notes": ""}
    benefits = {}
    for i, (serial, *_rest) in enumerate(WORKERS):
        benefits[f"TP-{3300 + 7 * i}"] = {"id": f"TP-{3300 + 7 * i}", "serial": serial,
                                          "type": "transit_pass",
                                          "plan": "Rav-Kav monthly - Center", "status": "active"}
        benefits[f"HP-{5500 + 11 * i}"] = {"id": f"HP-{5500 + 11 * i}", "serial": serial,
                                           "type": "health_policy",
                                           "plan": "Foreign worker health - extended",
                                           "status": "active"}
    return {"day": 0, "today": "", "task": "", "workers": workers, "benefits": benefits,
            "payroll": [], "inbox": [], "medical": [], "sent": [], "reminders": [],
            "authority": [], "calls": [], "seq": {"pay": 0, "auth": 0, "mail": 0}}


class Office:
    def __init__(self, path: str):
        self.path = path
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.state = json.load(f)
        else:
            self.state = new_state()

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.path)

    # ---- the runner ----

    def start_day(self, day: int, events: dict):
        """Move the office to `day` and drop that morning's messages into the feeds."""
        s = self.state
        s["day"], s["today"] = day, DATES[day]
        for who, text in events.get("medical", []):
            s["medical"].append({"id": f"m{len(s['medical']) + 1}", "date": s["today"],
                                 "from": who, "text": text, "read": False})
        for name, addr, subject, body in events.get("email", []):
            s["inbox"].append({"id": f"e{len(s['inbox']) + 1}", "date": s["today"],
                               "from": f"{name} <{addr}>", "subject": subject, "body": body,
                               "read": False})
        self.save()

    def set_task(self, task: str):
        self.state["task"] = task
        self.save()

    # ---- the tools ----

    def call(self, name: str, args: dict) -> dict:
        """Run one tool call, log it, save. Returns the reply (a dict; {"error": ...} on
        failure)."""
        args = dict(args or {})
        fn = getattr(self, "_t_" + name, None)
        if fn is None:
            out = {"error": f"unknown function {name}"}
        else:
            try:
                out = fn(**args)
            except TypeError as e:
                out = {"error": _arg_error(e)}
        self.state["calls"].append({"day": self.state["day"], "task": self.state["task"],
                                    "name": name, "args": args, "ok": "error" not in out})
        self.save()
        return out

    def _worker(self, serial):
        try:
            w = self.state["workers"].get(str(int(serial)))
        except (TypeError, ValueError):
            w = None
        return w

    def _t_medical_group_read(self):
        new = [m for m in self.state["medical"] if not m["read"]]
        for m in new:
            m["read"] = True
        return {"messages": [{k: m[k] for k in ("date", "from", "text")} for m in new]}

    def _t_email_inbox(self):
        new = [m for m in self.state["inbox"] if not m["read"]]
        for m in new:
            m["read"] = True
        return {"emails": [{k: m[k] for k in ("id", "date", "from", "subject", "body")}
                           for m in new]}

    def _t_email_send(self, to, subject, body):
        # "Orly <orly@hagal-staff.co.il>" is a normal way to write a recipient: the address counts.
        named = re.match(r"^[^<>@]*<([^<>]+)>$", str(to).strip())
        address = (named.group(1) if named else str(to)).strip()
        if not _EMAIL.match(address):
            return {"error": f"invalid recipient address: {to}"}
        self.state["seq"]["mail"] += 1
        self.state["sent"].append({"id": f"out{self.state['seq']['mail']}",
                                   "day": self.state["day"], "task": self.state["task"],
                                   "to": address.lower(), "subject": subject,
                                   "body": body})
        return {"status": "sent", "id": f"out{self.state['seq']['mail']}"}

    def _t_workers_find(self, query):
        q = str(query).strip().lower()
        if not q:
            return {"error": "empty query"}
        # Every word must match the row, so "Ravi Kumar 1042" finds him too (v4 day 1: it found
        # nobody, and the agent concluded the workers were missing from the sheet).
        words = re.sub(r"[(),#:]", " ", q).split()
        rows = [w for w in self.state["workers"].values() if words and all(
            t == str(w["serial"]) or t == w["passport"].lower() or t in w["name"].lower()
            for t in words)]
        return {"rows": copy.deepcopy(rows), "count": len(rows)}

    def _t_workers_update(self, serial, field, value):
        w = self._worker(serial)
        if w is None:
            return {"error": f"no worker with serial {serial}"}
        kind = WORKER_FIELDS.get(field)
        if kind is None:
            return {"error": f"unknown field '{field}'. Fields: " + ", ".join(WORKER_FIELDS)}
        v = str(value).strip()
        if kind == "date" and not _DATE.match(v):
            return {"error": f"{field} must be a date YYYY-MM-DD"}
        if kind == "int":
            try:
                v = int(float(v))
            except ValueError:
                return {"error": f"{field} must be a number"}
        if isinstance(kind, tuple):
            v = v.lower()
            if v not in kind:
                return {"error": f"{field} must be one of: " + ", ".join(kind)}
        w[field] = v
        return {"status": "updated", "serial": w["serial"], "field": field, "value": v}

    def _t_authority_report_departure(self, serial, departure_date, reason):
        w = self._worker(serial)
        if w is None:
            return {"error": f"no worker with serial {serial}"}
        if not _DATE.match(str(departure_date)):
            return {"error": "departure_date must be YYYY-MM-DD"}
        if reason not in DEPARTURE_REASONS:
            return {"error": "reason must be one of: " + ", ".join(DEPARTURE_REASONS)}
        for r in self.state["authority"]:
            if r["serial"] == w["serial"]:
                return {"error": f"a departure report for passport {w['passport']} already "
                                 f"exists ({r['confirmation']})"}
        self.state["seq"]["auth"] += 1
        conf = f"PIBA-{2207400 + 37 * self.state['seq']['auth']}"
        self.state["authority"].append({"serial": w["serial"], "date": departure_date,
                                        "reason": reason, "confirmation": conf,
                                        "day": self.state["day"]})
        return {"status": "received", "passport": w["passport"], "confirmation": conf}

    def _t_benefits_list(self, serial):
        w = self._worker(serial)
        if w is None:
            return {"error": f"no worker with serial {serial}"}
        return {"items": [dict(b) for b in self.state["benefits"].values()
                          if b["serial"] == w["serial"]]}

    def _t_benefits_cancel(self, item_id):
        b = self.state["benefits"].get(str(item_id).strip().upper())
        if b is None:
            return {"error": f"no transit pass or policy with id {item_id}"}
        if b["status"] == "cancelled":
            return {"error": f"{b['id']} is already cancelled"}
        b["status"] = "cancelled"
        b["cancelled_day"] = self.state["day"]
        return {"status": "cancelled", "id": b["id"], "type": b["type"]}

    def _t_payroll_items(self, serial):
        w = self._worker(serial)
        if w is None:
            return {"error": f"no worker with serial {serial}"}
        return {"month": MONTH, "items": [dict(p) for p in self.state["payroll"]
                                          if p["serial"] == w["serial"]]}

    def _t_payroll_add(self, serial, kind, amount=None, note=""):
        w = self._worker(serial)
        if w is None:
            return {"error": f"no worker with serial {serial}"}
        if kind not in PAY_KINDS:
            return {"error": "kind must be one of: " + ", ".join(PAY_KINDS)}
        if amount is not None:
            try:
                amount = float(amount)
            except (TypeError, ValueError):
                return {"error": "amount must be a number"}
        self.state["seq"]["pay"] += 1
        item = {"id": f"PR-{800 + self.state['seq']['pay']}", "serial": w["serial"],
                "kind": kind, "amount": amount, "status": "pending", "note": note or "",
                "day": self.state["day"]}
        self.state["payroll"].append(item)
        return {"status": "added", "item": dict(item)}

    def _t_payroll_update(self, item_id, amount=None, status=None, note=None):
        p = next((x for x in self.state["payroll"]
                  if x["id"] == str(item_id).strip().upper()), None)
        if p is None:
            return {"error": f"no payroll item {item_id}"}
        if status is not None and status not in PAY_STATUS:
            return {"error": "status must be one of: " + ", ".join(PAY_STATUS)}
        if amount is not None:
            try:
                p["amount"] = float(amount)
            except (TypeError, ValueError):
                return {"error": "amount must be a number"}
        if status is not None:
            p["status"] = status
        if note is not None:
            p["note"] = note
        return {"status": "updated", "item": dict(p)}

    def _t_reminder_add(self, date, text):
        if not _DATE.match(str(date)):
            return {"error": "date must be YYYY-MM-DD"}
        self.state["reminders"].append({"date": date, "text": text, "day": self.state["day"],
                                        "task": self.state["task"]})
        return {"status": "set", "date": date}


def _arg_error(e: TypeError) -> str:
    m = re.search(r"unexpected keyword argument '(\w+)'", str(e))
    if m:
        return f"unknown parameter '{m.group(1)}'"
    m = re.search(r"missing \d+ required positional argument[s]?: (.+)$", str(e))
    if m:
        return "missing required parameter(s): " + m.group(1).replace("'", "")
    return "bad arguments"


# ---------- for the night: what the world said today, as plain lines ----------

def bridged_name(name, arguments):
    """The office tool behind a call. Stock Hermes shows plugin tools through its tool_search
    bridge, so the agent calls tool_call(name=..., arguments=...) or tool_call(calls=[one call]);
    a single call's reply is that tool's own reply. A batch of several stays "tool_call"."""
    if name != "tool_call":
        return name
    try:
        a = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
    except ValueError:
        return name
    calls = a.get("calls")
    if isinstance(calls, str):
        try:
            calls = json.loads(calls)
        except ValueError:
            return name
    if isinstance(calls, dict):
        calls = [calls]
    if calls is None and a.get("name"):
        calls = [a]
    if isinstance(calls, list) and len(calls) == 1 and isinstance(calls[0], dict):
        return calls[0].get("name") or name
    return name


def world_lines(history: list) -> list:
    """Lines for the night's text from the day's tool replies: what the outside world told the
    agent (group messages, emails, authority confirmations). The agent's own writes and claims
    are left out (the night sleeps on what it was told, not on what it did)."""
    from sleepcycle.toolpractice import from_harness
    names = {}
    for m in history:
        for c in m.get("tool_calls") or []:
            f = c.get("function", {})
            names[c.get("id")] = (bridged_name(f.get("name"), f.get("arguments")),
                                  f.get("arguments"))
    lines = []
    for m in history:
        if (m.get("role") == "user" and isinstance(m.get("content"), str)
                and not from_harness(m)):
            lines.append(m["content"].strip())
        if m.get("role") != "tool":
            continue
        name, _ = names.get(m.get("tool_call_id"), (None, None))
        try:
            out = json.loads(m.get("content") or "{}")
        except ValueError:
            continue
        if not isinstance(out, dict) or "error" in out:
            continue
        if name == "medical_group_read":
            for x in out.get("messages", []):
                lines.append(f"Medical group, {x['date']}, {x['from']}: {x['text']}")
        elif name == "email_inbox":
            for x in out.get("emails", []):
                lines.append(f"Email {x['date']} from {x['from']}, \"{x['subject']}\": "
                             f"{x['body']}")
        elif name == "authority_report_departure":
            lines.append(f"The authority confirmed the departure report for passport "
                         f"{out.get('passport')}: confirmation {out.get('confirmation')}.")
    return [l for l in lines if l]
