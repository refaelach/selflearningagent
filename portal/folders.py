"""Where files are kept. Every employee has a computer of its own, a container that goes when the employee is idle; what is to
stay is in one of these folders, which the container opens when it starts:

  /workspace         the company's: every employee opens it
  /private           the employee's own: no colleague opens it. It makes folders in it as it likes.
  /folders/<name>    a folder that was shared once. Its owner says which colleague looks at it, and who may change it.

A person who works at the company but doesn't manage the employee has a folder of their own with it (`theirs`). While it talks with them, its commands run
on another computer, where that folder is /private and nothing else is open but the company's folder, to look at (portal/walls.py). Managers see it like any folder.

A folder is shared by moving it out of /private to a place that no employee can write to, with a number for a name. It has to be:
Docker follows links on this server when it opens a folder for a container, and an employee could put a link in its place.

To the page a file is `path` (the company's), `@<employee>/path` or `@<folder>/path`. People see everything here: they are the boss."""
import contextlib
import os
import shutil
import threading
from pathlib import Path

from portal.folder import LINK, MANY, Folder

SEE, CHANGE = "see", "change"
NOBODY = "You have no colleagues here yet, so there is nobody to share with. The person you work for sees all your folders anyway, on the Tools page."
ALONE = "You can't share anything now: nobody asked you to. Tell the person in your message what you would share, and let them say yes."

TOOLS = [
    ("folders", "Where your files are kept: your own folders, the ones that colleagues shared with you, who can open each, and who your colleagues are.", {}, []),
    ("share_folder", "Lets one colleague here open one of your folders, or no longer. Only when the person you work for asked for it. For someone outside "
     "the company this does nothing. A single file: make a folder for it in /private first. For everyone here you put a copy in /workspace instead.",
     {"folder": {"type": "string", "description": "The folder's name: one that is directly in /private, or one of yours in /folders."},
      "colleague": {"type": "string", "description": "Their name, as `folders` shows it."},
      "can": {"type": "string", "enum": [SEE, CHANGE, "nothing"], "description": "see: open and copy the files. change: also add, change and delete them. "
              "nothing: they can't open the folder any more. see, unless they asked for more."}}, ["folder", "colleague", "can"])]


def mounts(data: Path, eid: str, account: str, folders: list) -> list:
    """What the employee's computer opens, as Docker wants it."""
    at = data / "companies" / account
    return [f"{at / 'files'}:/workspace", f"{at / 'own' / eid}:/private",
            *(f"{at / 'shared' / f['id']}:/folders/{f['name']}" + ("" if f["can"] == CHANGE else ":ro") for f in folders)]


class Folders:
    def __init__(self, store, data: Path, changed=lambda eids: None, busy_alone=lambda eid: False, only=lambda eid: ""):
        """changed: these employees have other folders now than when their computer started. only: the number of the one folder that is open while an employee talks with somebody who doesn't manage it."""
        self.only = only
        self.store, self.data, self.changed, self.busy_alone, self.lock = store, data, changed, busy_alone, threading.RLock()

    # ---- somebody who doesn't manage the employee ----

    def theirs(self, e: dict, person: str) -> dict:
        """The folder of this person with this employee. It is made the first time."""
        with self.lock:
            f = next((f for f in self.store.folders(e["account"]) if f["owner"] == e["id"] and f["person"] == person), None)
            if not f:
                name = " ".join("".join(c for c in self.store.name(person) if c.isprintable() and c not in ':$\\/"').split())[:60].strip(". ") or "Files"
                f = self.store.folder(self.store.new_folder(e["account"], e["id"], self._free(e["account"], name), name, person), e["account"])
        self.shared(e["account"], f["id"]).make()
        return f

    def aside(self, e: dict, person: str) -> list:
        """What is open on the computer that it uses while it talks with this person."""
        f, at = self.theirs(e, person), self.data / "companies" / e["account"]
        self.company(e["account"]).make()
        return [f"{at / 'files'}:/workspace:ro", f"{at / 'shared' / f['id']}:/private", f"{at / 'shared' / f['id']}:/folders/{f['name']}"]

    def _free(self, account: str, name: str) -> str:
        taken = {f["name"].casefold() for f in self.store.folders(account)}
        return next(n for n in (name, *(f"{name} ({i})" for i in range(2, 999))) if n.casefold() not in taken)

    # ---- the places ----

    def company(self, account: str) -> Folder:
        return Folder(self.data / "companies" / account / "files")

    def own(self, e: dict) -> Folder:
        return Folder(self.data / "companies" / e["account"] / "own" / e["id"])

    def shared(self, account: str, fid: str) -> Folder:
        return Folder(self.data / "companies" / account / "shared" / fid)

    def make(self, e: dict) -> None:
        """Before Docker does: it would make them as root, and lock us out."""
        self.company(e["account"]).make()
        self.own(e).make()
        for f in e["folders"]:
            self.shared(e["account"], f["id"]).make()

    def place(self, account: str, ref: str) -> tuple:
        """What the page calls a file. -> (its folder, the path in it)"""
        if not ref.startswith("@"):
            return self.company(account), ref
        n, _, path = ref[1:].partition("/")
        if e := self.store.employee(n, account):
            first, _, rest = path.partition("/")
            gone = next((f for f in e["folders"] if f["owner"] == n and f["was"] == first), None)     # shared since the page was drawn
            if gone and rest and first not in self.own(e).dirs():
                return self.shared(account, gone["id"]), rest
            return self.own(e), path
        if self.store.folder(n, account):
            return self.shared(account, n), path
        raise ValueError("This file is no longer there.")

    def find(self, eid: str, name: str) -> tuple:
        """What an employee calls a file. -> (its folder, the path in it)"""
        e, only = self.store.employee(eid), self.only(eid)
        own, company = self.shared(e["account"], only) if only else self.own(e), self.company(e["account"])
        for top, folder in (("/workspace/", company), ("/private/", own)):
            if name.startswith(top):
                return folder, name[len(top):]
        if name.startswith("/folders/"):
            for f in e["folders"]:
                if name.startswith(f"/folders/{f['name']}/") and only in ("", f["id"]):
                    return self.shared(e["account"], f["id"]), name[len(f["name"]) + 10:]
            raise ValueError("This file is no longer there.")
        with contextlib.suppress(ValueError):
            own.open(name).close()
            return own, name
        return company, name

    def ref(self, eid: str, name: str) -> str:
        """What an employee calls a file -> what the page calls it. A file that is not there raises."""
        folder, path = self.find(eid, name)
        folder.open(path).close()
        e = self.store.employee(eid)
        shared = next((f for f in e["folders"] if folder.path == self.shared(e["account"], f["id"]).path), None)
        return (f"@{shared['id']}/" if shared else "" if folder.path == self.company(e["account"]).path else f"@{eid}/") + path

    def stamps(self, e: dict) -> list:
        """Every file this employee can open: [(what the page calls it, size, changed)]"""
        all_ = [("", self.company(e["account"])), (f"@{e['id']}/", self.own(e)), *((f"@{f['id']}/", self.shared(e["account"], f["id"])) for f in e["folders"])]
        return [(at + f["path"], f["size"], f["changed"]) for at, folder in all_ for f in folder.list()]

    # ---- sharing ----

    def share(self, e: dict, name: str, colleague: dict, can: str, by_person: bool) -> str:
        """name: "/x" is the one in /private, a number or "x" one that was shared before; "x" may be either.
        can: see, change, or "" for not any more. -> the folder's name from now on"""
        if can not in (SEE, CHANGE, "") or colleague["account"] != e["account"] or colleague["id"] == e["id"]:
            raise ValueError("Not a valid request.")
        with self.lock:
            f = next((f for f in e["folders"] if f["owner"] == e["id"] and name in (f["id"], f["name"])), None)
            moved, name = not f and bool(can), name.removeprefix("/")
            if not f:
                if name not in self.own(e).dirs():
                    raise ValueError("This folder is no longer there.")
                if not can:
                    return name
                f = self._out(e, name)
            had = next((w["can"] for w in f["with"] if w["id"] == colleague["id"]), "")
            if had == can:
                return f["name"]
            self.store.open_folder(f["id"], colleague["id"], can)
        whose, where = e["profile"].get("name", ""), f"/folders/{f['name']}"
        self.store.news(colleague["id"], f"{whose} shared a folder with you: {where}. You can {'open and change' if can == CHANGE else 'open, but not change,'} what is in it."
                        if can else f"{whose} no longer shares the folder “{f['name']}” with you.")
        if by_person:
            who = colleague["profile"].get("name", "")
            self.store.news(e["id"], f"the person here let {who} {'change' if can == CHANGE else 'open'} your folder “{f['name']}”. It is at {where} now."
                            if can else f"the person here closed your folder “{f['name']}” for {who}. It is still at {where}.")
        self.changed([colleague["id"], *[e["id"]] * moved])
        return f["name"]

    def _out(self, e: dict, name: str) -> dict:
        """Out of /private, to where no employee can put something else in its place."""
        if name != name.strip() or len(name) > 100 or not name.isprintable() or set(name) & set(':$\\/"'):
            raise ValueError("Give this folder a simpler name first: letters, numbers and spaces.")
        fid = self.store.new_folder(e["account"], e["id"], self._free(e["account"], name), name)
        to = self.shared(e["account"], fid).path
        to.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(self.own(e).path / name, to)
            os.close(os.open(to, os.O_RDONLY | os.O_DIRECTORY | LINK))           # not a link that came in between
        except OSError as x:
            if to.is_symlink() or to.is_file():
                to.unlink()
            self.store.drop_folder(fid)
            raise ValueError("This folder is no longer there.") from x
        return {**self.store.folder(fid, e["account"]), "with": []}

    def remove(self, e: dict, name: str) -> None:
        """An empty folder: "/x" in /private, or the number of one that was shared."""
        f = next((f for f in e["folders"] if f["owner"] == e["id"] and f["id"] == name), None)
        name = name.removeprefix("/")
        if not f and name not in self.own(e).dirs():
            raise ValueError("This folder is no longer there.")
        try:
            os.rmdir(self.shared(e["account"], name).path if f else self.own(e).path / name)
        except OSError as x:
            raise ValueError("There are still files in this folder.") from x
        if f:
            self.store.drop_folder(name)
            self.changed([e["id"], *(w["id"] for w in f["with"])])

    def gone(self, e: dict) -> None:
        """The employee was let go: its own files go too, also what it shared."""
        for f in [self.own(e), *(self.shared(e["account"], f["id"]) for f in e["folders"] if f["owner"] == e["id"])]:
            shutil.rmtree(f.path, ignore_errors=True)
        self.changed([w["id"] for f in e["folders"] if f["owner"] == e["id"] for w in f["with"]])

    def closed(self, account: str) -> None:
        """The whole company is gone, with every file it had."""
        if account:
            shutil.rmtree(self.data / "companies" / account, ignore_errors=True)

    # ---- the page ----

    def view(self, e: dict) -> dict:
        team = {c["id"]: c["profile"].get("name", "") for c in self.store.employees(e["account"]) if c["id"] != e["id"] and c["status"] == "working"}
        at, files = f"@{e['id']}/", self.own(e).list()
        mark = lambda at, fs: [{**f, "path": at + f["path"]} for f in fs][:MANY]
        mine = [{"id": "/" + d, "name": d, "from": "", "can": CHANGE, "with": {}, "files": mark(at, [f for f in files if f["path"].startswith(d + "/")])} for d in self.own(e).dirs()]
        return {"files": mark(at, [f for f in files if "/" not in f["path"]]), "team": [{"id": i, "name": n} for i, n in team.items()],
                "folders": [{"id": f["id"], "name": f["name"], "from": "" if f["owner"] == e["id"] else team.get(f["owner"], ""), "can": f["can"],
                             "with": {w["id"]: w["can"] for w in f["with"]} if f["owner"] == e["id"] else {},
                             "files": mark(f"@{f['id']}/", self.shared(e["account"], f["id"]).list())} for f in e["folders"]] + mine}

    # ---- the employee's own tools ----

    def use(self, eid: str, name: str, args: dict) -> tuple:
        """-> (the answer in text, did it go wrong)"""
        e = self.store.employee(eid)
        team = [c for c in self.store.employees(e["account"]) if c["id"] != eid and c["status"] == "working"]
        called = {c["id"]: c["profile"]["name"] for c in team}
        if name == "folders":
            may = lambda f: ", ".join(f"{called.get(w['id'], '?')} can {w['can']}" for w in f["with"]) or "no colleague can open it"
            return "\n".join([
                "/workspace: the company's folder, every employee here can open it", "/private: yours alone",
                *(f"/private/{d}: yours alone" for d in self.own(e).dirs()),
                *(f"/folders/{f['name']}: " + (f"yours; {may(f)}" if f["owner"] == eid else f"from {called.get(f['owner'], 'a colleague')}; you can {f['can']}") for f in e["folders"]),
                "Colleagues: " + (", ".join(called.values()) or "none yet"), "The person you work for can open all of them, on the Tools page."]), False
        if self.busy_alone(eid):                       # an email from a stranger must not open anything
            return ALONE, True
        if not team:
            return NOBODY, True
        want = str(args.get("colleague", "")).strip().casefold()
        found = [c for c in team if c["profile"]["name"].casefold() == want]
        if len(found) != 1:
            return ("There are two colleagues with this name: the person can share it on the Tools page." if found else
                    "There is no colleague with this name. Here are: " + ", ".join(called.values())) + ". It was NOT shared.", True
        can = {"nothing": ""}.get(args.get("can"), args.get("can"))
        folder = str(args.get("folder", "")).strip().rstrip("/").removeprefix("/private").removeprefix("/folders/")
        before = {f["id"] for f in e["folders"]}
        now = self.share(e, folder, found[0], can, by_person=False)
        who = found[0]["profile"]["name"]
        if not can:
            return f"Done. {who} can't open “{now}” any more.", False
        moved = {f["id"] for f in self.store.employee(eid)["folders"]} - before
        return (f"Done. {who} can {'open and change' if can == CHANGE else 'open'} “{now}”."
                + (f" From the next message on you find it at /folders/{now}, no longer in /private: don't touch it before that." if moved else "")), False
