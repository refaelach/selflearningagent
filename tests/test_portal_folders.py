"""Every employee's own folder, and what it shares with a colleague (portal/folders.py)."""
import json
import os

import pytest

pytest.importorskip("anthropic")
from starlette.testclient import TestClient

from portal import folders as fo
from portal.app import create
from tests import portal_script as story
from tests.test_portal import FakeDesk, hired, office, talk, until


@pytest.fixture
def team(tmp_path):
    """Noa and Dana work at one company, Tal at another."""
    o = office(tmp_path, computer="office-computer:test")
    noa = hired(o)
    dana = o.hire(o.store.employee(noa)["account"], {**story.ANSWERS, "name": "Dana", "face": 2}, "Asia/Jerusalem")
    until(lambda: o.store.employee(dana)["status"] == "review")
    o.store.update(dana, profile={**o.store.employee(dana)["profile"], "name": "Dana"})
    o.start(dana)
    yield o, noa, dana, hired(o)
    o.close()


def own(o, eid):
    return o.folders.own(o.store.employee(eid))


def opens(o, eid):
    """What Docker is told to open for this employee, without where it is on the server."""
    v = json.loads((o.building.desk(eid).home / "config.yaml").read_text())["terminal"]["docker_volumes"]
    return [x.rpartition("/companies/")[2].split("/", 1)[1] for x in v]


def test_a_new_folder_is_private(team):
    o, noa, dana, _ = team
    (own(o, noa).path / "Contracts").mkdir()
    (own(o, noa).path / "Contracts" / "lease.pdf").write_bytes(b"x")
    assert opens(o, noa) == ["files:/workspace", f"own/{noa}:/private"] and noa not in str(opens(o, dana))
    assert "/private/Contracts: yours alone" in o.folders.use(noa, "folders", {})[0] and "Contracts" not in o.folders.use(dana, "folders", {})[0]
    assert "Colleagues: Dana" in o.folders.use(noa, "folders", {})[0]


def test_sharing_and_taking_it_back(team):
    o, noa, dana, _ = team
    (own(o, noa).path / "Contracts").mkdir()
    (own(o, noa).path / "Contracts" / "lease.pdf").write_bytes(b"the lease")
    use = lambda **a: o.folders.use(noa, "share_folder", a)
    text, bad = use(folder="/private/Contracts", colleague="dana", can="see")
    assert not bad and "/folders/Contracts" in text and own(o, noa).dirs() == []
    f, = o.store.employee(dana)["folders"]
    until(lambda: opens(o, dana)[2:] == [f"shared/{f['id']}:/folders/Contracts:ro"])          # to look at, not to change
    until(lambda: opens(o, noa)[2:] == [f"shared/{f['id']}:/folders/Contracts"])
    talk(o, dana, "Hello")
    assert o.building.desk(dana).said[-1][1].startswith("[From the page: Noa shared a folder with you: /folders/Contracts. You can open, but not change,")
    talk(o, dana, "Hello again")
    assert "From the page" not in o.building.desk(dana).said[-1][1]                         # once is enough
    assert not use(folder="Contracts", colleague="Dana", can="change")[1]
    until(lambda: opens(o, dana)[2:] == [f"shared/{f['id']}:/folders/Contracts"])
    assert use(folder="/folders/Contracts", colleague="Dana", can="nothing") == ("Done. Dana can't open “Contracts” any more.", False)
    until(lambda: opens(o, dana)[2:] == [])
    assert len(opens(o, noa)) == 3 and o.store.employee(dana)["folders"] == []
    assert "no colleague can open it" in o.folders.use(noa, "folders", {})[0]
    # its link still works, also the one from before it was shared
    for ref in (f"@{noa}/Contracts/lease.pdf", f"@{f['id']}/lease.pdf"):
        at, path = o.folders.place(o.store.employee(noa)["account"], ref)
        with at.open(path) as x:
            assert x.read() == b"the lease"


def test_only_the_owner_shares_and_only_with_colleagues(team):
    o, noa, dana, tal = team
    (own(o, noa).path / "Pay").mkdir()
    use = lambda who, **a: o.folders.use(who, "share_folder", {"folder": "Pay", "can": "see", **a})
    assert use(noa, colleague="Tal")[1] and use(noa, colleague="Noa")[1] and "NOT shared" in use(noa, colleague="x")[0]
    assert use(tal, colleague="Noa") == (fo.NOBODY, True)
    with pytest.raises(ValueError):
        use(dana, colleague="Noa")                             # not hers
    use(noa, colleague="Dana", can="change")
    with pytest.raises(ValueError):
        use(dana, colleague="Noa", can="nothing")              # may change what is in it, not who opens it
    with pytest.raises(ValueError):
        o.folders.share(o.store.employee(noa), "Pay", o.store.employee(tal), "see", True)
    for bad in ("..", ".", "", "../own", "/etc", "nope", "a/b"):
        with pytest.raises(ValueError):
            use(noa, folder=bad, colleague="Dana")
    o.google.later[noa] = object()                               # an email from a stranger woke it
    (own(o, noa).path / "More").mkdir()
    assert use(noa, folder="More", colleague="Dana") == (fo.ALONE, True)
    del o.google.later[noa]


def test_a_link_is_never_shared(team, tmp_path, monkeypatch):
    """Docker would follow it on this server, and open what is behind it for the colleague."""
    o, noa, dana, _ = team
    home, e = own(o, noa).path, o.store.employee(noa)
    os.symlink(tmp_path, home / "way out")
    share = lambda n: o.folders.share(e, n, o.store.employee(dana), "see", False)
    with pytest.raises(ValueError):
        share("way out")
    monkeypatch.setattr(fo.Folder, "dirs", lambda self: ["way out"])                     # it came in after we looked
    with pytest.raises(ValueError):
        share("way out")
    monkeypatch.undo()
    assert o.store.folders(e["account"]) == [] and tmp_path.exists() and (tmp_path / "portal.db").exists()
    for name in ("a:b", "${AWS_SECRET}", " x", "a\nb", "a\\b", 'a"b'):                    # Docker or Hermes would read something else in it
        (home / name).mkdir()
        with pytest.raises(ValueError):
            share(name)


def test_two_folders_with_one_name(team):
    o, noa, dana, _ = team
    for a, b in ((noa, dana), (dana, noa)):
        (own(o, a).path / "חוזים").mkdir()
        o.folders.share(o.store.employee(a), "/חוזים", o.store.employee(b), "see", True)
    assert [f["name"] for f in o.store.employee(noa)["folders"]] == ["חוזים", "חוזים (2)"]
    (own(o, noa).path / "חוזים").mkdir()                         # a new one, private: not the one that is shared already
    o.folders.share(o.store.employee(noa), "/חוזים", o.store.employee(dana), "change", True)
    assert [(f["name"], f["can"]) for f in o.store.employee(dana)["folders"]] == [("חוזים", "see"), ("חוזים (2)", "change"), ("חוזים (3)", "change")]


def test_the_computer_starts_again_only_when_its_folders_changed(team, monkeypatch):
    o, noa, dana, _ = team
    off, desk = [], o.building.desk(dana)
    monkeypatch.setattr(FakeDesk, "running", lambda self: True)
    monkeypatch.setattr(FakeDesk, "stop", lambda self: off.append(self.home.name))
    desk.opened = json.loads((desk.home / "config.yaml").read_text())["terminal"]["docker_volumes"]
    before = o.store.employee(dana)["session"]
    talk(o, dana, "Hello")
    assert off == []
    monkeypatch.setattr(o.folders, "changed", lambda eids: None)
    (own(o, noa).path / "A").mkdir()
    o.folders.share(o.store.employee(noa), "A", o.store.employee(dana), "see", True)
    desk.write(o.store.employee(dana))                           # its files were written in between: it is still on with the old ones
    talk(o, dana, "Hello")
    assert off == [dana] and o.store.employee(dana)["session"] == before              # and the conversation goes on


def test_what_the_employee_calls_a_file(team):
    o, noa, dana, _ = team
    company = o.folder(o.store.employee(noa)["account"])
    company.add("both.txt", b"company"), own(o, noa).add("both.txt", b"own"), company.add("prices.txt", b"p")
    (own(o, noa).path / "C").mkdir()
    (own(o, noa).path / "C" / "x.txt").write_bytes(b"c")
    o.folders.share(o.store.employee(noa), "C", o.store.employee(dana), "see", True)

    def read(eid, name):
        at, path = o.folders.find(eid, name)
        with at.open(path) as f:
            return f.read()
    assert [read(noa, n) for n in ("both.txt", "/workspace/both.txt", "/private/both.txt", "prices.txt", "/folders/C/x.txt")] == [b"own", b"company", b"own", b"p", b"c"]
    assert read(dana, "/folders/C/x.txt") == b"c" and read(dana, "both.txt") == b"company"
    for bad in ("/private/both.txt", "/folders/D/x.txt", "/folders/C/../../x", f"/private/../{noa}/both.txt", "/etc/passwd"):
        with pytest.raises(ValueError):
            read(dana, bad)


def test_files_made_in_any_folder_are_shown(team, monkeypatch):
    o, noa, dana, _ = team
    (own(o, noa).path / "C").mkdir()
    (own(o, noa).path / "C" / "old.txt").write_bytes(b"c")
    was = FakeDesk.chat

    def chat(self, session, text, timeout=900):
        own(o, noa).add("plan.docx", b"new")
        o.folders.use(noa, "share_folder", {"folder": "C", "colleague": "Dana", "can": "see"})
        yield from was(self, session, text)
    monkeypatch.setattr(FakeDesk, "chat", chat)
    assert talk(o, noa, "Make me a file")["files"] == [f"@{noa}/plan.docx"]            # old.txt only moved


def test_on_the_page(team):
    o, noa, dana, tal = team
    raw = {"Content-Type": "application/octet-stream"}
    app = create(o, watch=False)
    boss, other = TestClient(app), TestClient(app)
    for c, eid in ((boss, noa), (other, tal)):
        c.cookies.set("portal", o.store.log_in(o.store.employee(eid)["account"]))
    at = f"/api/employees/{noa}/folders"
    ref = boss.post(f"/api/files/add?name=cv.pdf&to={noa}", content=b"cv", headers=raw).json()["path"]
    assert ref == f"@{noa}/cv.pdf" and boss.get("/api/files").json() == []
    assert boss.get("/api/files/get", params={"path": ref}).content == b"cv"
    for r in (other.get("/api/files/get", params={"path": ref}), other.post("/api/files", json={"path": ref}),
              other.post(f"/api/files/add?name=x&to={noa}", content=b"x", headers=raw)):
        assert r.status_code == 400
    (own(o, noa).path / "Pay").mkdir()
    (own(o, noa).path / "Pay" / "may.xlsx").write_bytes(b"x")
    v = boss.get(at).json()
    assert [f["path"] for f in v["files"]] == [ref] and v["team"] == [{"id": dana, "name": "Dana"}]
    assert v["folders"][0]["id"] == "/Pay" and v["folders"][0]["with"] == {} and v["folders"][0]["files"][0]["path"] == f"@{noa}/Pay/may.xlsx"
    assert boss.post(at, json={"action": "remove", "folder": "/Pay"}).status_code == 400                     # not empty
    assert boss.post(at, json={"action": "share", "folder": "/Pay", "to": tal, "can": "see"}).status_code == 404
    assert boss.post(at, json={"action": "share", "folder": "/Pay", "to": dana, "can": "all"}).status_code == 400
    assert boss.post(at, json={"action": "share", "folder": "/Pay", "to": dana, "can": "see"}).status_code == 200
    f, = boss.get(at).json()["folders"]
    assert f["with"] == {dana: "see"} and f["files"][0]["path"] == f"@{f['id']}/may.xlsx"
    theirs, = boss.get(f"/api/employees/{dana}/folders").json()["folders"]
    assert theirs["from"] == "Noa" and theirs["can"] == "see" and theirs["with"] == {}
    assert other.get("/api/files/get", params={"path": f["files"][0]["path"]}).status_code == 400
    talk(o, noa, "Hi")
    assert "the person here let Dana open your folder “Pay”. It is at /folders/Pay now." in o.building.desk(noa).said[-1][1]
    boss.post("/api/files", json={"path": f["files"][0]["path"]})
    assert boss.post(at, json={"action": "remove", "folder": f["id"]}).status_code == 200 and o.store.employee(dana)["folders"] == []


def test_letting_go_takes_the_own_files_along(team):
    o, noa, dana, _ = team
    e = o.store.employee(noa)
    o.folder(e["account"]).add("ours.txt", b"x"), own(o, noa).add("mine.txt", b"x")
    (own(o, noa).path / "C").mkdir()
    o.folders.share(e, "C", o.store.employee(dana), "see", True)
    top, mine = o.folder(e["account"]).path.parent, own(o, noa).path
    o.let_go(noa)
    assert not mine.exists() and list((top / "shared").iterdir()) == [] and [f["path"] for f in o.folder(e["account"]).list()] == ["ours.txt"]
    until(lambda: len(opens(o, dana)) == 2)
    assert o.store.folders(e["account"]) == []
