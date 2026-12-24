"""What the product does, whatever the way in: hire, talk, sleep, undo. The web page is one way in;
WhatsApp will be another caller of `receive`."""
import queue
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from portal import hire, knowledge as k, night
from portal.brain import Brain, BrainError
from portal.runtime import Building, DeskError
from portal.settings import Settings
from portal.store import Store
from sleepcycle.config import EMPLOYEE_TEST_MODELS

CARRY = 6                          # messages of the last conversation that the next day starts with


class Office:
    def __init__(self, settings: Settings, brain=None, building=None):
        self.settings = settings
        self.store = Store(settings.data / "portal.db")
        self.store.after_restart()
        self.brain = brain or Brain(settings, self.store.used, self.settings_of)
        self.building = building or Building(settings, self.settings_of)
        self.locks, self.guard, self.closing = {}, threading.Lock(), threading.Event()

    def refresh_all(self) -> None:
        """At start-up: whoever works here gets files made by this version, with the model of today. An open
        conversation keeps the instructions it began with, so new instructions need a new conversation."""
        for e in self.store.employees():
            if e["status"] == "working":
                desk = self.building.desk(e["id"])
                if desk.outdated(e):
                    self.refresh(e["id"])
                else:
                    desk.write(e)

    def settings_of(self, eid: str) -> Settings:
        return self.settings.on(self.store.model_of(eid))

    def put_on(self, email: str, model: str) -> None:
        """One company on another model, for a test; "" puts it back on the usual one."""
        if model and model not in EMPLOYEE_TEST_MODELS:
            raise ValueError("This model has not been approved.")
        for e in self.store.employees(self.store.put_on(email, model)):
            with self.lock(e["id"]):
                desk = self.building.new_model(e["id"])
                if e["status"] == "working":
                    desk.write(self.store.employee(e["id"]))

    def lock(self, eid: str) -> threading.Lock:
        """Held while an employee answers, and for the moment a night puts its result in place."""
        with self.guard:
            return self.locks.setdefault(eid, threading.Lock())

    def close(self) -> None:
        self.closing.set()
        self.building.stop()
        self.store.close()

    def expect(self, eid: str, *status: str) -> dict:
        e = self.store.employee(eid)
        if not e or e["status"] not in status:
            raise ValueError("This can't be done right now.")
        return e

    # ---- hiring ----

    def hire(self, account: str, answers: dict, tz: str = "") -> str:
        if self.settings.missing():
            raise ValueError(self.settings.missing())
        answers = hire.clean({**self.store.about(account), **answers})
        if not (answers["name"] and answers.get("face")):
            people = hire.suggest(answers, self.store.employees(account))
            pick = next((p for p in people if answers.get("face") == p["face"] or answers["name"] == p["name"]), people[0])
            answers = {**answers, "name": answers["name"] or pick["name"], "face": answers.get("face") or pick["face"]}
        try:
            ZoneInfo(tz or "UTC")
        except Exception:
            tz = ""
        eid = self.store.hire(account, answers)
        threading.Thread(target=self.write, args=(eid, answers, tz), daemon=True).start()
        return eid

    def write(self, eid: str, answers: dict, tz: str) -> None:
        try:
            profile, items = hire.write(self.brain, eid, answers)
            bad = set(self.building.scan([i["text"] for i in items]))
            items = [i for n, i in enumerate(items) if n not in bad]
            self.store.update(eid, status="review", profile={**profile, "tz": tz}, knowledge=items, error="")
        except (BrainError, DeskError) as e:
            self.store.update(eid, status="failed", error=str(e))
        except Exception as e:
            self.store.update(eid, status="failed", error="Something went wrong while writing the files.")
            print(f"hire {eid}: {e!r}", flush=True)

    def again(self, eid: str) -> None:
        e = self.expect(eid, "failed", "review")
        self.store.update(eid, status="writing", error="")
        threading.Thread(target=self.write, args=(eid, e["answers"], e["profile"].get("tz", "")), daemon=True).start()

    def edit(self, eid: str, profile: dict) -> None:
        e = self.expect(eid, "review", "working")
        new = dict(e["profile"])
        for f, most in (("name", 60), ("job_title", 80), ("company", 120), ("job", 4000), ("character", 4000),
                        ("first_message", 1000)):
            v = profile.get(f)
            if isinstance(v, str) and v.strip():
                new[f] = v.strip()[:most]
        if profile.get("face"):
            new["face"] = hire.a_face(profile["face"])
        if self.building.scan([new["job"]]):
            raise ValueError("Please write the job as a plain description.")
        self.store.update(eid, profile=new)
        self.refresh(eid)

    def start(self, eid: str) -> None:
        e = self.expect(eid, "review")
        self.building.desk(eid).write(e)
        self.store.update(eid, status="working")
        self.store.say(eid, "employee", e["profile"]["first_message"], channel="web")

    def let_go(self, eid: str) -> None:
        """Removes the employee and everything it was told."""
        with self.lock(eid):
            self.building.close_desk(eid)
            self.store.remove(eid)

    # ---- what the employee knows ----

    def know(self, eid: str, action: str, item: str = "", kind: str = "fact", text: str = "") -> None:
        """The person's own edits. What they write is right by definition: no test."""
        e = self.expect(eid, "review", "working")
        if item.startswith("note-"):
            return self.know_note(eid, action, item, kind, text)
        items, text = e["knowledge"], " ".join(text.split())[:1000]
        if action != "add" and not any(i["id"] == item for i in items):
            raise ValueError("This line is no longer there.")
        if action != "remove":
            if not text or kind not in k.KINDS:
                raise ValueError("Please write a line.")
            if k.secret(text):
                raise ValueError("Passwords and card numbers are not kept here.")
            if self.building.scan([text]):
                raise ValueError("Please write it as a plain sentence about the work.")
        if action == "add":
            items.append(k.item(items, kind, text, "you"))
        elif action == "edit":
            items = [{**i, "text": text, "source": "you", "checked": True} if i["id"] == item else i for i in items]
        else:
            items = [i for i in items if i["id"] != item]
        self.store.update(eid, knowledge=items)
        self.refresh(eid)

    def fresh(self, e: dict) -> list:
        return k.fresh(e["profile"], e["knowledge"], self.building.desk(e["id"]).notebook())

    def know_note(self, eid: str, action: str, item: str, kind: str, text: str) -> None:
        """A line from the notebook, corrected or removed by the person. The day's conversation still says it
        the old way, so the old line is kept as struck out: the night must not bring it back."""
        with self.lock(eid):                       # never while Hermes is writing the same notebook
            e, desk = self.store.employee(eid), self.building.desk(eid)
            line = next((t for t in desk.notebook() if k.fresh({}, [], [t])[0]["id"] == item), None)
            if not line:
                raise ValueError("This line is no longer there.")
            if action == "edit" and k.flat(text) != k.flat(line):
                self.know(eid, "add", kind=kind, text=text)
            elif action != "remove":
                return
            desk.forget([line])
            self.store.update(eid, profile={**self.store.employee(eid)["profile"],
                                            "struck": [*e["profile"].get("struck", []), line][-30:]})
            self.refresh(eid)

    def refresh(self, eid: str, carry: bool = True) -> None:
        """New files, and a new conversation for Hermes: it reads its files once, when one starts. The
        end of the old conversation goes into the handbook, so nobody has to repeat themselves."""
        e = self.store.employee(eid)
        if e["status"] != "working":
            return
        last = [{"who": m["who"], "text": m["text"]} for m in self.store.messages(eid, limit=CARRY)
                if m["status"] == "done"]
        self.store.update(eid, session=e["session"] + 1, carry=last if carry else e["carry"])
        self.building.desk(eid).write(self.store.employee(eid))

    # ---- talking ----

    def wake(self, eid: str) -> None:
        """Someone opened the chat: start Hermes now, so the first message doesn't wait for it."""
        desk = self.building.desk(eid)
        if self.store.employee(eid)["status"] != "working" or desk.running():
            return
        desk.used = time.time()

        def start():
            try:
                desk.start()
            except (DeskError, OSError) as e:
                print(f"wake {eid}: {e}", flush=True)         # the message itself will say what is wrong
        threading.Thread(target=start, daemon=True).start()

    def receive(self, eid: str, text: str, channel: str = "web") -> tuple:
        """A message from a person, from any channel. -> (id of the reply, a queue of its parts). The
        employee answers whether or not anyone keeps listening."""
        text = text.strip()
        if not text or len(text) > 8000:
            raise ValueError("Please write a message of up to 8,000 characters.")
        self.expect(eid, "working")
        self.store.say(eid, "person", text, channel=channel)
        mid, parts = self.store.say(eid, "employee", "", "typing", channel), queue.Queue()
        threading.Thread(target=self._answer, args=(eid, mid, text, parts), daemon=True).start()
        return mid, parts

    def _answer(self, eid: str, mid: int, text: str, parts: queue.Queue) -> None:
        did, status, final = [], "failed", "Something went wrong. Please try again."
        try:
            with self.lock(eid):
                e = self.store.employee(eid)
                before = next((m["text"] for m in reversed(self.store.messages(eid, limit=30))
                               if m["who"] == "employee" and m["status"] == "done" and m["id"] < mid), text)
                for kind, value in self.building.desk(eid).chat(f"day-{e['session']}", k.in_its_language(text, before)):
                    if kind == "done":
                        status, final, u = "done", value["text"], value["usage"]
                        self.store.used(eid, "chat", u.get("input_tokens") or 0, u.get("output_tokens") or 0)
                    else:
                        if kind == "doing" and value and value not in did:
                            did.append(value)
                        parts.put({kind: value})
        except DeskError as e:
            final = str(e)
        except Exception as e:
            print(f"answer {eid}: {e!r}", flush=True)
        self.store.finish(mid, final, status, did)
        parts.put({"done": {"id": mid, "text": final, "status": status, "did": did}})

    # ---- sleeping ----

    def sleep(self, eid: str, wait: bool = False) -> int:
        nights = self.store.nights(eid)
        if nights and nights[0]["status"] == "asleep":
            raise ValueError("Already asleep.")
        self.expect(eid, "working")
        nid = self.store.begin_night(eid)
        if wait:
            self._night(eid, nid)
        else:
            threading.Thread(target=self._night, args=(eid, nid), daemon=True).start()
        return nid

    def _night(self, eid: str, nid: int) -> None:
        try:
            e, desk = self.store.employee(eid), self.building.desk(eid)
            day = [m for m in self.store.messages(eid, e["slept_to"], 1000) if m["status"] == "done"]
            if not any(m["who"] == "person" for m in day):
                return self.store.end_night(nid, "quiet", {"summary": "Nobody talked to me since the last night."})
            r = night.dream(self.brain, e, day, desk.notebook(), self.today(e).isoformat(), self.building.scan)
            new, forget = r.pop("knowledge"), r.pop("forget")
            with self.lock(eid):
                now = self.store.employee(eid)
                if r["status"] == "kept" and (now["knowledge"], now["profile"].get("struck")) != (
                        e["knowledge"], e["profile"].get("struck")):
                    return self.store.end_night(nid, "failed", {
                        "summary": "You changed what I know while I was asleep, so I kept your version."})
                before = {}
                if r["status"] == "kept":
                    desk.stop()                    # Hermes writes the same notebook; it wakes on a message
                    before = {"knowledge": e["knowledge"], "after": new, "notebook": desk.forget(forget)}
                    self.store.update(eid, knowledge=new)
                    if r["morning"]:               # before refresh, so that the new conversation knows it
                        self.store.say(eid, "employee", r["morning"])
                    self.refresh(eid)
                profile = {f: v for f, v in now["profile"].items() if f != "struck"}
                self.store.update(eid, slept_to=day[-1]["id"], profile=profile)
                self.store.end_night(nid, r["status"], r, before)
        except (BrainError, DeskError) as e:
            self.store.end_night(nid, "failed", {"summary": str(e)})      # the day is tried again next night
        except Exception as e:
            print(f"night {eid}: {e!r}", flush=True)
            self.store.end_night(nid, "failed", {"summary": "Something went wrong. Nothing was changed."})

    def undo(self, eid: str, nid: int) -> None:
        """Only the last kept night: later ones are built on it."""
        kept = next((n for n in self.store.nights(eid) if n["status"] == "kept"), None)
        if not kept or kept["id"] != nid:
            raise ValueError("Only the last night that was kept can be undone.")
        with self.lock(eid):
            e, desk = self.store.employee(eid), self.building.desk(eid)
            old, after = kept["before"]["knowledge"], kept["before"]["after"]
            now = {i["id"] for i in e["knowledge"]}
            mine = [i for i in e["knowledge"] if i["source"] == "you" and i not in old]     # the person's
            gone = {i["id"] for i in after} - now | {i["id"] for i in mine}                 # edits since stay
            desk.stop()
            desk.remember(kept["before"]["notebook"])
            self.store.update(eid, knowledge=[i for i in old if i["id"] not in gone] + mine)
            self.refresh(eid)
            self.store.end_night(nid, "undone", kept["report"], kept["before"])

    def today(self, e: dict):
        return datetime.now(ZoneInfo(e["profile"].get("tz") or "UTC")).date()

    def due(self, e: dict, now: float = None) -> bool:
        """Is it this employee's night, and has it not slept yet in the last 12 hours?"""
        now = now or time.time()
        local = datetime.fromtimestamp(now, ZoneInfo(e["profile"].get("tz") or "UTC"))
        nights = self.store.nights(e["id"])
        return (e["status"] == "working" and bool(e["nights_on"]) and local.hour == self.settings.night_hour
                and not (nights and now - nights[0]["started"] < 12 * 3600)
                and any(m["who"] == "person" for m in self.store.messages(e["id"], e["slept_to"])))

    def watch(self, every: float = 60) -> None:
        """Runs beside the web server: puts employees to sleep at night, one at a time, and switches off
        those nobody talks to."""
        while not self.closing.wait(every):
            try:
                self.building.stop_idle(lambda eid: self.lock(eid).locked())
                for e in self.store.employees():
                    if self.due(e):
                        self.sleep(e["id"], wait=True)
            except Exception as e:
                print(f"watch: {e!r}", flush=True)
