"""The page for us, who run this business: what needs one of us now, which companies are here and how they are doing, and what they cost (portal/costs.py).

It has logins of its own (`Store.owners`), apart from every company on the site: no company, whoever opened it, can get in. It shows numbers and states, never what was said, what an employee knows or what is in a file.
What somebody does here is written down (`did`)."""
import re
import time
from concurrent.futures import ThreadPoolExecutor

from portal.costs import kind
from portal.whatsapp import GatewayError

LOOK = 60                                   # seconds that the state of a number is good for
DAY = 86400
QUIET = 3 * DAY                            # nobody wrote for so long: maybe they stopped using it


def called(e: dict) -> str:
    return e["profile"].get("name", "") or e["answers"].get("name", "")


def face(e: dict) -> int:
    return e["profile"].get("face") or e["answers"].get("face") or 1


class House:
    def __init__(self, office):
        self.office, self.store, self.costs, self.seen = office, office.store, office.costs, {}

    # ---- what there is to see ----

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
                        "kept": "" if e or not x["account"] else self.store.account_name(x["account"]) or self.costs.name(x["account"])})      # it worked there before, and is never another company's
        return out

    def troubles(self, e: dict, line: dict) -> list:
        """What does not work for this employee, as words that the page knows."""
        eid, out = e["id"], []
        if e["status"] == "failed":
            out.append("hire")
        if e["status"] != "working":
            return out
        if n := self.store.failed(eid, time.time() - DAY):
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

    def notes(self, a: dict, staff: list, last: float, ahead: dict) -> list:
        """What one of us should know about a customer, although nothing is broken."""
        out, now = [], time.time()
        if kind(a) == "customer":
            if not any(e["status"] == "working" for e in staff):
                out += ["unstarted"] * (now - a["created"] > DAY)
            elif now - max(last, a["created"]) > QUIET:
                out.append(f"quiet:{int((now - max(last, a['created'])) / DAY)}")
            if a["price"] and ahead["ahead"] > float(a["price"]):
                out.append(f"over:{round(ahead['ahead'])}")
        if self.costs.jumped(a["id"]):
            out.append(f"jump:{round(ahead['today'])}")
        return out

    def view(self) -> dict:
        """Every company, how it is doing and what it costs this month."""
        self.costs.count(every=20)
        lines, by = self.lines(), {}
        of = {x["eid"]: x for x in lines}
        for e in self.store.employees():
            by.setdefault(e["account"], []).append(e)
        out, active = [], self.store.activity(time.time() - 7 * DAY)
        for a in self.store.companies():
            staff = by.get(a["id"], [])
            mine = [active[e["id"]] for e in staff if e["id"] in active]
            last, ahead = max([m["last"] or 0 for m in mine], default=0), self.costs.ahead(a["id"])
            wrong = [] if a["paused"] else [{"employee": called(e), "what": w} for e in staff for w in self.troubles(e, of.get(e["id"], {}))] + [{"employee": "", "what": w} for w in self.notes(a, staff, last, ahead)]
            out.append({**{f: a[f] for f in ("id", "company", "created", "price")}, "paused": bool(a["paused"]), "kind": kind(a), "employees": len(staff), "faces": [face(e) for e in staff][:3],
                        "week": sum(m["week"] for m in mine), "last": last, "today": round(ahead["today"], 2), "cost": round(ahead["month"], 2), "ahead": round(ahead["ahead"], 2), "wrong": wrong})
        out.sort(key=lambda c: (c["kind"] == "test", -c["last"], -c["created"]))
        return {"customers": out, "waiting": self.store.openings(), "lines": lines, "missing": self.office.settings.missing()}

    def customer(self, aid: str) -> dict:
        a = next((c for c in self.store.companies() if c["id"] == aid), None)
        if not a:
            return None
        self.costs.count(every=20)
        of = {x["eid"]: x for x in self.lines()}
        active, ahead, staff = self.store.activity(time.time() - 7 * DAY), self.costs.ahead(aid), []
        for e in self.store.employees(aid):
            x, m = of.get(e["id"], {}), active.get(e["id"], {"week": 0, "last": 0})
            staff.append({"id": e["id"], "name": called(e), "face": face(e), "status": e["status"], "google": e["google"], "calendar": e["their_calendar"],
                          "number": x.get("number", ""), "phones": len(self.store.phones(e["id"])), "week": m["week"], "last": m["last"], "wrong": [] if a["paused"] else self.troubles(e, x)})
        seen = self.store.last_seen(aid)
        last = max([e["last"] or 0 for e in staff], default=0)
        return {**{f: a[f] for f in ("id", "company", "email", "created", "price")}, "paused": bool(a["paused"]), "kind": kind(a), "employees": staff, "last": last,
                "cost": round(ahead["month"], 2), "ahead": round(ahead["ahead"], 2), "notes": [] if a["paused"] else self.notes(a, staff, last, ahead),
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
        if what == "ours" and isinstance(body.get("on"), bool):
            return self.store.for_test(id_, body["on"])
        if what == "price":
            price = str(body.get("price", "")).strip().lstrip("$").replace(",", "")
            if not any(c["id"] == id_ for c in self.store.companies()) or price and not (re.fullmatch(r"\d{1,6}(\.\d{1,2})?", price) and float(price)):
                raise ValueError("Please write the amount in dollars, only a number.")
            return self.store.priced(id_, price)
        if what == "delete":
            a = next((c for c in self.store.companies() if c["id"] == id_), None)
            if not a or " ".join(str(body.get("name", "")).split()) != " ".join(a["company"].split()):
                raise ValueError("This is not the name of the company. Nothing was deleted.")
            self.office.close_company(id_)
            return self.store.wrote_down(id_, by, "deleted", a["company"])
        if what == "bill":
            try:
                monthly = float(str(body.get("monthly", "")).strip().lstrip("$").replace(",", ""))
            except ValueError:
                monthly = 0
            return self.costs.add_bill(" ".join(str(body.get("name", "")).split()), monthly, str(body.get("since", "")))
        if what == "unbill" and str(body.get("id", "")).isdigit():
            return self.costs.end_bill(int(body["id"]))
        raise ValueError("Not a valid request.")
