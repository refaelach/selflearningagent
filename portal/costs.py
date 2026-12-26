"""What everything costs us, by day, by company and by employee: the model, the voice messages, and the server they all share.

Every cost is written once into `spent`, under its day, and stays there when an employee or a company is deleted: what was paid was paid. The amounts are list prices in
dollars, before credits and discounts. Not in it: whatever has no line in `bills`, such as a service that somebody else runs for us."""
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

SCHEMA = """
create table if not exists spent(day text not null, account text not null, employee text not null, part text not null, usd real not null, primary key(day, account, employee, part));
create table if not exists counted(employee text not null, session text not null, usd real not null, primary key(employee, session));
create table if not exists payers(id text primary key, name text not null, kind text not null default '', face integer not null default 0);
create table if not exists bills(id integer primary key autoincrement, name text not null, monthly real not null, since text not null, until text not null default '');
"""
ZONE = ZoneInfo("Asia/Jerusalem")                       # our own day, whatever the company's is
PRICE = 3 / 1e6, 15 / 1e6                               # dollars a token, in and out, for what the portal itself asks the model
HEARD = 2 * 0.0001667                                   # dollars a second of a voice message: it is listened to in two languages
BY_HERMES = "chat", "mail", "job"                       # counted by Hermes itself, with what the cache saved
LEARNING = "night", "note", "how-to", "hire", "site"    # the rest is work
PARTS = "work", "learning", "server"
SERVER = ("Server", 0.0416 * 730), ("Disk", 20 * 0.08), ("Internet address", 0.005 * 730)       # a month, at the list price of the machine in deploy/setup.sh
YEAR = 365                                              # a bill is so much a month, whatever the length of the month
MOST = 366 * 5                                          # days in one report


def day_of(t: float) -> str:
    return datetime.fromtimestamp(t, ZONE).date().isoformat()


def days(start: str, end: str) -> list:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return [(a + timedelta(n)).isoformat() for n in range((b - a).days + 1)]


def kind(a: dict) -> str:
    """customer, ours (we work here ourselves), or test: opened to try something, and deleted afterwards."""
    if a["email"].endswith(".example") and a["test"] != "0":
        return "test"
    return "ours" if a["test"] == "1" else "customer"


class Costs:
    def __init__(self, store, data):
        self.store, self.data, self.lock, self.at = store, data, threading.Lock(), 0
        with store.change() as db:
            db.executescript(SCHEMA)

    # ---- writing down ----

    def count(self, now: float = None, every: float = 0) -> None:
        """Everything that was spent since the last time. every: not again within so many seconds."""
        now = now or time.time()
        with self.lock:
            if every and now - self.at < every:
                return
            self.at = now
            companies = {a["id"]: a for a in self.store.companies()}
            staff = self.store.employees()
            with self.store.change() as db:
                for a in companies.values():
                    db.execute("insert or replace into payers values(?,?,?,0)", (a["id"], a["company"], kind(a)))
                for e in staff:
                    p = {**e["answers"], **(e["profile"] or {})}
                    db.execute("insert or replace into payers values(?,?,'',?)", (e["id"], p.get("name") or "", int(p.get("face") or 1)))
            for e in staff:
                self._talked(e, now)
            self._asked(now)
            self._shared([e for e in staff if e["account"] in companies and kind(companies[e["account"]]) != "test"], now)

    @staticmethod
    def _add(db, day: str, account: str, eid: str, part: str, usd: float) -> None:
        db.execute("insert into spent values(?,?,?,?,?) on conflict(day,account,employee,part) do update set usd=usd+excluded.usd", (day, account, eid, part, usd))

    def _talked(self, e: dict, now: float) -> None:
        """The conversations: Hermes keeps a total for each. What was added since the last look was spent today; one that is new to us, on the day it began."""
        at = self.data / "employees" / e["id"] / "state.db"
        if not at.exists():
            return
        try:
            other = sqlite3.connect(f"{at.as_uri()}?mode=ro", uri=True, timeout=2)
            try:
                rows = other.execute("select id, started_at, coalesce(estimated_cost_usd,0) from sessions").fetchall()
            finally:
                other.close()
        except sqlite3.Error as x:
            print(f"cost {e['id']}: {x!r}"[:200], flush=True)
            return
        with self.store.change() as db:
            had = dict(db.execute("select session, usd from counted where employee=?", (e["id"],)).fetchall())
            for sid, began, usd in rows:
                new = usd - had.get(str(sid), 0)
                if new > 0:
                    self._add(db, day_of(now if str(sid) in had else min(began or now, now)), e["account"], e["id"], "work", new)
                if new > 0 or str(sid) not in had:
                    db.execute("insert or replace into counted values(?,?,?)", (e["id"], str(sid), max(usd, had.get(str(sid), 0))))

    def _asked(self, now: float) -> None:
        """What the portal itself asked the model, and the voice messages. Read once each. An id that is no employee's is a company's own."""
        with self.store.change() as db:
            rows = db.execute("select u.rowid, u.employee, u.kind, u.tokens_in, u.tokens_out, u.created, e.account from usage u left join employees e on e.id=u.employee where u.counted=0").fetchall()
            for id_, who, what, i, o, at, account in rows:
                usd = 0 if what in BY_HERMES else i * HEARD if what == "voice" else i * PRICE[0] + o * PRICE[1]
                if usd:
                    self._add(db, day_of(at or now), account or who, who if account else "", "learning" if what in LEARNING else "work", usd)
                db.execute("update usage set counted=1 where rowid=?", (id_,))

    def _shared(self, staff: list, now: float) -> None:
        """The server and all that stands in `bills`: the same share for everyone who is employed on that day. A company that is only a test pays nothing."""
        today = day_of(now)
        midnight = datetime.fromtimestamp(now, ZONE).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with self.store.change() as db:
            if not db.execute("select 1 from bills").fetchone():
                since = day_of(min([a["created"] for a in self.store.companies()], default=now))
                db.executemany("insert into bills(name,monthly,since) values(?,?,?)", [(n, round(m, 2), since) for n, m in SERVER])
            bills = db.execute("select monthly, since, until from bills").fetchall()
            last = db.execute("select max(day) from spent where part='server'").fetchone()[0]
            for d in days(last or min(b[1] for b in bills), today):                 # the last one again: it was not over yet
                self._split(db, d, bills, staff, (now - midnight) / 86400 if d == today else 1)

    @staticmethod
    def _split(db, d: str, bills: list, staff: list, part: float) -> None:
        total = sum(m * 12 / YEAR for m, since, until in bills if since <= d and (not until or d <= until)) * part
        who = [e for e in staff if day_of(e["created"]) <= d]
        for e in who:
            db.execute("delete from spent where day=? and employee=? and part='server'", (d, e["id"]))
        db.execute("delete from spent where day=? and employee='' and part='server'", (d,))
        left = max(0, total - db.execute("select coalesce(sum(usd),0) from spent where day=? and part='server'", (d,)).fetchone()[0])      # who was let go today paid for the hours until then
        for account, eid in [(e["account"], e["id"]) for e in who] or [("", "")]:
            if left:
                db.execute("insert into spent values(?,?,?,'server',?)", (d, account, eid, left / max(1, len(who))))

    # ---- the bills ----

    def bills(self) -> list:
        return self.store.ask_all("select id, name, monthly, since, until from bills order by until!='', id")

    def add_bill(self, name: str, monthly: float, since: str) -> None:
        """Something else we pay for every month. since: also a day that has passed; those days are shared out again."""
        now = time.time()
        try:
            since = date.fromisoformat(since).isoformat()
        except ValueError:
            since = ""
        if not name or len(name) > 60 or not 0 < monthly < 1e6 or not self.first() <= since <= day_of(now):
            raise ValueError("Please fill in a name, an amount and a day.")
        with self.store.change() as db:
            db.execute("insert into bills(name,monthly,since) values(?,?,?)", (name, round(monthly, 2), since))
        self.again(since)

    def end_bill(self, id_: int) -> None:
        """Paid until yesterday. One that began today was a mistake."""
        with self.store.change() as db:
            db.execute("delete from bills where id=? and since=? and (select count(*) from bills)>1", (id_, day_of(time.time())))
            db.execute("update bills set until=? where id=? and until=''", (day_of(time.time() - 86400), id_))
        self.again(day_of(time.time()))

    def again(self, since: str) -> None:
        companies, now = {a["id"]: a for a in self.store.companies()}, time.time()
        staff = [e for e in self.store.employees() if kind(companies[e["account"]]) != "test"]
        with self.lock, self.store.change() as db:
            bills = db.execute("select monthly, since, until from bills").fetchall()
            for d in days(since, day_of(now - 86400)) if since < day_of(now) else []:
                self._split(db, d, bills, staff, 1)
        self.count()

    # ---- reading ----

    def first(self) -> str:
        return (self.store.ask_all("select min(day) as d from spent") or [{}])[0].get("d") or day_of(time.time())

    def name(self, id_: str) -> str:
        """Of a company or an employee, also of one that is gone."""
        return (self.store.ask_all("select name from payers where id=?", id_) or [{"name": ""}])[0]["name"]

    def of(self, account: str, start: str, end: str) -> dict:
        """{day: dollars} of one company"""
        return {r["day"]: r["usd"] for r in self.store.ask_all("select day, sum(usd) as usd from spent where account=? and day between ? and ? group by day", account, start, end)}

    def ahead(self, account: str, now: float = None) -> dict:
        """This month: so far, and where it is heading when the days to come are like those of the last week."""
        now = now or time.time()
        today = date.fromisoformat(day_of(now))
        start, after = today.replace(day=1), (today.replace(day=28) + timedelta(4)).replace(day=1)
        month = self.of(account, start.isoformat(), today.isoformat())
        week = self.of(account, (today - timedelta(7)).isoformat(), (today - timedelta(1)).isoformat())
        so_far = month.get(today.isoformat(), 0)
        a_day = sum(week.values()) / (today - date.fromisoformat(min(week))).days if week else so_far
        return {"month": sum(month.values()), "today": so_far, "ahead": sum(month.values()) - so_far + max(so_far, a_day) + a_day * ((after - today).days - 1)}

    def jumped(self, account: str, now: float = None) -> bool:
        """Today costs far more than the days before it did."""
        now = now or time.time()
        today = day_of(now)
        before = self.of(account, day_of(now - 7 * 86400), day_of(now - 86400))
        cost = self.of(account, today, today).get(today, 0)
        return len(before) >= 3 and cost > 3 and cost > 2.5 * sum(before.values()) / len(before)

    def report(self, start: str = "", end: str = "", by: str = "day", account: str = "") -> dict:
        """From one day to another: the total, how it went over time (by day, month or year), and who it was for."""
        first, today = self.first(), day_of(time.time())
        try:
            end = min(date.fromisoformat(end).isoformat() if end else today, today)
            start = min(max(date.fromisoformat(start).isoformat() if start else first, first), end)
        except ValueError:
            raise ValueError("Not a valid request.") from None
        long = {"day": 10, "month": 7, "year": 4}.get(by)
        if not long or len(all_ := days(start, end)) > MOST:
            raise ValueError("Not a valid request.")
        rows = self.store.ask_all("select * from spent where day between ? and ? and (?='' or account=?)", start, end, account, account)
        names, here = {p["id"]: p for p in self.store.ask_all("select * from payers")}, {a["id"] for a in self.store.companies()} | {e["id"] for e in self.store.employees()}
        nothing = lambda: dict.fromkeys(PARTS, 0.0)
        total, times, who = nothing(), {d[:long]: nothing() for d in all_}, {}
        for r in rows:
            c = who.setdefault(r["account"], {"parts": nothing(), "employees": {}})
            for sums in (total, times[r["day"][:long]], c["parts"], c["employees"].setdefault(r["employee"], nothing())):
                sums[r["part"]] += r["usd"]
        cents = lambda p: {**{k: round(v, 4) for k, v in p.items()}, "total": round(sum(p.values()), 4)}
        named = lambda id_: {"id": id_, "name": names.get(id_, {}).get("name", ""), "gone": bool(id_) and id_ not in here}
        most = lambda all_: sorted(all_, key=lambda x: -x["total"])
        return {"first": first, "from": start, "to": end, "by": by, "total": cents(total), "times": [{"at": d, **cents(p)} for d, p in times.items()],
                "companies": most([{**named(a), "kind": names.get(a, {}).get("kind", ""), **cents(c["parts"]),
                                    "employees": most([{**named(e), "face": names.get(e, {}).get("face", 0), **cents(p)} for e, p in c["employees"].items()])} for a, c in who.items()]),
                "bills": [] if account else self.bills()}
