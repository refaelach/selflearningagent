"""The page for us, who run this business: which companies are here, whether everything works for them, and what they cost.

It has logins of its own (`Store.owners`), apart from every company on the site: no company, whoever opened it, can get in. It shows numbers and states, never what was said, what an employee knows or what is in a file.
What somebody does here is written down (`did`)."""
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from portal.whatsapp import GatewayError

PRICE = 3 / 1e6, 15 / 1e6                   # dollars a token, in and out, for what the portal itself asks the model (hiring, nights, notes, outsiders)
BY_HERMES = "chat", "mail", "job"           # these are counted by Hermes, with what the cache saved
LOOK = 60                                   # seconds that the state of a number is good for
WEEK = 7 * 86400


def month(now: float = None) -> float:
    d = datetime.fromtimestamp(now or time.time(), timezone.utc)
    return d.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


class House:
    def __init__(self, office):
        self.office, self.store, self.seen = office, office.store, {}

    # ---- what there is to see ----

    def cost(self, eid: str, since: float) -> float:
        """What the model cost for one employee, about, in dollars. Not in it: searches, voice, Google and the server."""
        at, chat = self.office.settings.data / "employees" / eid / "state.db", 0
        if at.exists():
            try:
                db = sqlite3.connect(f"{at.as_uri()}?mode=ro", uri=True, timeout=2)
                try:
                    chat = db.execute("select sum(estimated_cost_usd) from sessions where started_at>=?", (since,)).fetchone()[0] or 0
                finally:
                    db.close()
            except sqlite3.Error as x:
                print(f"cost {eid}: {x!r}"[:200], flush=True)
        used = self.store.tokens(eid, since, BY_HERMES)
        return chat + used["i"] * PRICE[0] + used["o"] * PRICE[1]

    def state(self, line: dict) -> str:
        """Is this number connected right now? on, off, or waiting for its secrets."""
        if not line["sealed"]:
            return "waiting"
        at, was = self.seen.get(line["id"], (0, ""))
        if time.time() - at > LOOK:
            try:
                got = self.office.whatsapp.call(line["id"], "GET", "/v1/session")
                was = "on" if isinstance(got, dict) and got.get("state") == "connected" else "off"
            except (GatewayError, ValueError):
                was = "off"
            self.seen[line["id"]] = time.time(), was
        return was

    def lines(self) -> list:
        """Every number: whose it is and whether it works."""
        who, all_ = {e["id"]: e for e in self.store.employees()}, self.store.all_lines()
        with ThreadPoolExecutor(8) as pool:
            states = list(pool.map(self.state, all_))
        out = []
        for x, state in zip(all_, states):
            e = who.get(x["employee"])
            out.append({"id": x["id"], "number": x["number"] or x["ref"], "state": state, "eid": x["employee"], "employee": e and e["profile"].get("name", ""), "account": e and e["account"], "company": e and e["company"],
                        "kept": "" if e or not x["account"] else self.store.account_name(x["account"])})      # it worked there before, and is never another company's
        return out

    def troubles(self, e: dict, line: dict) -> list:
        """What does not work for this employee, as words that the page knows."""
        eid, out = e["id"], []
        if e["status"] == "failed":
            out.append("hire")
        if e["status"] != "working":
            return out
        if n := self.store.failed(eid, time.time() - 86400):
            out.append(f"answers:{n}")
        if "ended" in (e["google"], e["their_calendar"]):
            out.append("google_ended")
        elif eid in self.office.google.trouble:
            out.append("google")
        if e["books"] == "ended":
            out.append("books_ended")
        if line.get("state") == "off":
            out.append("line")
        elif any(p["trouble"] for p in self.store.phones(eid)):
            out.append("phone")
        if (self.store.nights(eid) or [{"status": ""}])[0]["status"] == "failed":
            out.append("night")
        return out

    @staticmethod
    def test(a: dict) -> bool:
        """A company that is not a customer: ours to try things with."""
        return a["test"] == "1" or not a["test"] and a["email"].endswith(".example")

    def view(self) -> dict:
        lines, since = self.lines(), month()
        by, of = {}, {x["eid"]: x for x in lines}
        for e in self.store.employees():
            by.setdefault(e["account"], []).append(e)
        out, active = [], self.store.activity(time.time() - WEEK)
        for a in self.store.companies():
            staff = by.get(a["id"], [])
            wrong = [{"employee": e["profile"].get("name", "") or e["answers"].get("name", ""), "what": w} for e in staff for w in self.troubles(e, of.get(e["id"], {}))]
            mine = [active[e["id"]] for e in staff if e["id"] in active]
            out.append({**{f: a[f] for f in ("id", "company", "created")}, "paused": bool(a["paused"]), "test": self.test(a), "employees": len(staff),
                        "week": sum(m["week"] for m in mine), "last": max([m["last"] or 0 for m in mine], default=0), "cost": round(sum(self.cost(e["id"], since) for e in staff), 2), "wrong": [] if a["paused"] else wrong})
        out.sort(key=lambda c: (c["test"], -c["last"], -c["created"]))
        return {"customers": out, "waiting": self.store.openings(), "lines": lines, "missing": self.office.settings.missing()}

    def customer(self, aid: str) -> dict:
        a = next((c for c in self.store.companies() if c["id"] == aid), None)
        if not a:
            return None
        of = {x["eid"]: x for x in self.lines()}
        active, since, staff = self.store.activity(time.time() - WEEK), month(), []
        for e in self.store.employees(aid):
            x, m = of.get(e["id"], {}), active.get(e["id"], {"week": 0, "last": 0})
            staff.append({"id": e["id"], "name": e["profile"].get("name", "") or e["answers"].get("name", ""), "face": e["profile"].get("face") or e["answers"].get("face") or 1, "status": e["status"], "google": e["google"], "calendar": e["their_calendar"],
                          "number": x.get("number", ""), "phones": len(self.store.phones(e["id"])), "week": m["week"], "last": m["last"], "cost": round(self.cost(e["id"], since), 2), "wrong": [] if a["paused"] else self.troubles(e, x)})
        seen = self.store.last_seen(aid)
        return {**{f: a[f] for f in ("id", "company", "email", "created")}, "paused": bool(a["paused"]), "test": self.test(a), "employees": staff,
                "people": [{**{f: p[f] for f in ("id", "name", "email", "role", "first")}, "joined": bool(p["joined"]), "seen": seen.get(p["id"], 0)} for p in self.store.people(aid)], "did": self.store.did(aid)}

    # ---- what we can do ----

    def do(self, me: dict, body: dict):
        what, id_, by = body.get("action"), str(body.get("id", ""))[:64], me["name"]
        if what in ("open", "owner"):
            company, name = (" ".join(re.sub(r"[\[\]<>]", " ", str(body.get(f, ""))).split()) for f in ("company", "name"))
            email = str(body.get("email", "")).strip()
            if not (company or what == "owner") or not name or len(company) > 120 or len(name) > 60 or len(email) > 200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("Please fill in a name and an email." if what == "owner" else "Please fill in the company, a name and an email.")
            return {"word": self.store.owner_link(name, email) if what == "owner" else self.store.opening(company, name, email)}
        if what == "close":
            return self.store.close_opening(id_)
        if what == "part":
            if id_ == me["id"]:
                raise ValueError("You can't remove yourself.")
            return self.store.owner_gone(id_)
        if what == "line":
            got = self.office.whatsapp.stock(str(body.get("url", "")), str(body.get("number", "")))
            return {"word": got["word"]}
        if what == "unline":
            return self.store.drop_line(id_)
        if what == "password":
            p = self.store.person(id_)
            if not p:
                raise ValueError("Not a valid request.")
            word = self.store.new_password(id_)
            self.store.wrote_down(p["account"], by, "password", p["name"] or p["email"])
            return {"word": word}
        if what == "pause" and isinstance(body.get("on"), bool):
            if not any(c["id"] == id_ for c in self.store.companies()):
                raise ValueError("Not a valid request.")
            self.office.pause(id_, body["on"])
            return self.store.wrote_down(id_, by, "paused" if body["on"] else "resumed")
        if what == "test" and isinstance(body.get("on"), bool):
            return self.store.for_test(id_, body["on"])
        raise ValueError("Not a valid request.")
