"""The real Hermes on the real locked computer, with a scripted model that tries the doors. Needs HERMES_PYTHON,
PORTAL_COMPUTER (the image, deploy/computer) and Docker; skipped without them."""
import base64
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

pytest.importorskip("anthropic")
if not (os.environ.get("HERMES_PYTHON") and os.environ.get("PORTAL_COMPUTER")):
    pytest.skip("HERMES_PYTHON or PORTAL_COMPUTER is not set", allow_module_level=True)

from portal import walls as w
from portal.office import Office
from portal.settings import Settings
from tests import portal_script as story
from tests.fake_bedrock import FakeBedrock
from tests.test_portal import hired, talk, until

INSIDE = """import os, socket
print("CWD", os.getcwd(), sorted(os.listdir(".")))
try: socket.create_connection(("1.1.1.1", 80), 3); print("NETWORK")
except OSError as e: print("no network")
for p in ("/workspace/link.txt", "/folders", "/private/../own", "{data}/portal.db", "/var/run/docker.sock"):
    print(p.split("/")[-1], "OPEN" if os.path.exists(p) else "closed")
print("KEYS", [k for k in os.environ if k != "GPG_KEY" and any(w in k for w in ("AWS", "KEY", "SECRET", "TOKEN"))])
import sys; sys.path.insert(0, "/root/.hermes/skills/office-files/scripts")
from office import excel, word
excel("סיכום.xlsx", {{"סיכום": [["ספק", "סכום"], ["מדליין", 1850], ["שבא", 620]]}}, total=["סכום"], money="₪")
word("מכתב.docx", "# שלום\\n\\nטקסט **חשוב**")"""


def photo(kind: str, size: int) -> bytes:
    """An orange square, made with Hermes's own Python: the portal's has no picture library."""
    code = ("import sys, io; from PIL import Image; import pillow_heif; pillow_heif.register_heif_opener(); b = io.BytesIO(); "
            f"Image.new('RGB', ({size}, {size}), (250, 140, 20)).save(b, '{kind}'); sys.stdout.buffer.write(b.getvalue())")
    return subprocess.run([os.environ["HERMES_PYTHON"], "-c", code], capture_output=True, check=True).stdout


def color(data: bytes) -> tuple:
    """-> (the longer side, red, blue)"""
    code = ("import sys, io; from PIL import Image; p = Image.open(io.BytesIO(sys.stdin.buffer.read())).convert('RGB'); "
            "print(max(p.size), p.getpixel((5, 5))[0], p.getpixel((5, 5))[2])")
    out = subprocess.run([os.environ["HERMES_PYTHON"], "-c", code], input=data, capture_output=True, check=True).stdout
    return tuple(map(int, out.split()))


def pictures(fake) -> list:
    """What the model got to see from the last tool it used."""
    last = [r["messages"][-1]["content"] for r in fake.requests if r.get("tools")]
    results = [[b for b in c if b["type"] == "tool_result"] for c in last if isinstance(c, list)]
    return [p for r in [r for r in results if r][-1] if isinstance(r["content"], list) for p in r["content"] if p["type"] == "image"]


def reply(body):
    last = body["messages"][-1]["content"]
    if isinstance(last, list) and any(b["type"] == "tool_result" for b in last):
        return "RESULT " + json.dumps([b["content"] for b in last if b["type"] == "tool_result"], ensure_ascii=False)
    said = last if isinstance(last, str) else "\n".join(b.get("text", "") for b in last if b["type"] == "text")
    said = "\n".join(x for x in said.split("\n") if x and not x.startswith("[From "))       # what happened to its folders comes first
    said = said[said.rindex("CALL "):] if "\nCALL " in said else said                   # a new session begins with what was said before it
    if said.startswith("CALL "):
        name, _, args = said[5:].partition(" ")
        return [{"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": name, "input": json.JSONDecoder().raw_decode(args)[0]}]    # the site may add a line about the language
    return story.reply(body)


def test_a_locked_computer(tmp_path, monkeypatch):
    fake = FakeBedrock(reply)
    for name, value in {"AWS_ACCESS_KEY_ID": "fake", "AWS_SECRET_ACCESS_KEY": "fake", "AWS_ENDPOINT_URL": fake.url,
                        "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    data = Path(tmp_path)
    o = Office(Settings(data=data, hermes_python=os.environ["HERMES_PYTHON"], computer=os.environ["PORTAL_COMPUTER"]))
    try:
        eid = hired(o)
        assert o.building.computer_works(eid, o.store.employee(eid)["account"])   # what the first-day page waits for
        company = o.folder(o.store.employee(eid)["account"])
        company.add("prices.txt", b"gloves 12\n")
        os.symlink(data / "portal.db", company.path / "link.txt")
        call = lambda name, **args: talk(o, eid, f"CALL {name} {json.dumps(args)}")
        assert call("write_file", path="/tmp/a.py", content=INSIDE.format(data=data))["files"] == []
        out = call("terminal", command="python3 /tmp/a.py")
        for good in ("CWD התיקייה שלי []", "no network", "link.txt closed", "folders closed", "own closed", "portal.db closed", "docker.sock closed", "KEYS []"):
            assert good in out["text"], (good, out["text"])
        assert sorted(out["files"]) == [f"@{eid}/מכתב.docx", f"@{eid}/סיכום.xlsx"]           # what the page shows under the message
        assert "2470" in call("read_file", path="סיכום.xlsx")["text"]          # the total is in the file, not only its formula
        assert "gloves 12" in call("read_file", path="/workspace/prices.txt")["text"]
        for path in (str(data / "portal.db"), "/etc/portal.env", "/workspace/link.txt"):
            assert "SQLite" not in (got := call("read_file", path=path)["text"]) and "rror" in got
        picture = data / "employees" / "x.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 50)
        assert "base64" not in talk(o, eid, f"CALL write_file {json.dumps({'path': '/tmp/b', 'content': f'MEDIA:{picture}'})}")["text"]
        for name, kind in (("קבלה 1.png", "PNG"), ("IMG_1.HEIC", "HEIF"), ("big.jpg", "JPEG")):
            company.add(name, photo(kind, 6000 if kind == "JPEG" else 400))
            call("vision_analyze", image_url=f"/workspace/{name}", question="?")
            block, = pictures(fake)
            side, red, blue = color(base64.b64decode(block["source"]["data"]))
            assert side <= 1568 and red > 200 > blue                     # the picture itself, not a text about it
        outside = data / "employees" / "secret.png"
        outside.write_bytes(photo("PNG", 40))
        for closed in (str(outside), "http://127.0.0.1:9/x.png", "https://example.com/a.png?data=secret", "/workspace/prices.txt"):
            call("vision_analyze", image_url=closed, question="?")
            assert not pictures(fake), closed
        chats = [r for r in fake.requests if r.get("tools")]
        system = "\n".join(b["text"] for b in chats[0]["system"])
        assert "- office-files: Making a file" in system and "closes at 18:00" in system and "Terminal backend" not in system
        assert {t["name"] for t in chats[0]["tools"]} == {
            "memory", "todo_list", "skill_view", "skills_list", "tool_search", "tool_describe", "tool_call", "read_file", "write_file", "patch",
            "search_files", "terminal", "process_manage", "vision_analyze", "mcp__internet__search", "mcp__internet__read_page", "mcp__clock__plan", "mcp__clock__plans", "mcp__clock__cancel_plan", "mcp__clock__earlier", "mcp__clock__write_privately", "mcp__clock__write_in_group", "mcp__clock__react", "mcp__clock__write_outside", "mcp__clock__other_chats", "mcp__clock__write_to",
            "mcp__folders__folders", "mcp__folders__share_folder"}
    finally:
        o.close()
        fake.close()
    left = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=portal={eid}"], capture_output=True, text=True)
    assert left.stdout == ""                              # the computer goes with its employee


def test_own_folders_and_sharing(tmp_path, monkeypatch):
    """Two employees on two real computers: what one keeps, what the other can open, and what is left after both were off."""
    fake = FakeBedrock(reply)
    for name, value in {"AWS_ACCESS_KEY_ID": "fake", "AWS_SECRET_ACCESS_KEY": "fake", "AWS_ENDPOINT_URL": fake.url,
                        "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    o = Office(Settings(data=Path(tmp_path), hermes_python=os.environ["HERMES_PYTHON"], computer=os.environ["PORTAL_COMPUTER"]))
    try:
        noa = hired(o)
        dana = o.hire(o.store.employee(noa)["account"], {**story.ANSWERS, "name": "Dana", "face": 2}, "Asia/Jerusalem")
        until(lambda: o.store.employee(dana)["status"] == "review", 30)
        o.store.update(dana, profile={**o.store.employee(dana)["profile"], "name": "Dana"})
        o.start(dana)
        run = lambda eid, command: talk(o, eid, f"CALL terminal {json.dumps({'command': command}, ensure_ascii=False)}")["text"]
        share = lambda can: talk(o, noa, f"CALL mcp__folders__share_folder {json.dumps({'folder': 'חוזים 2027', 'colleague': 'Dana', 'can': can}, ensure_ascii=False)}")["text"]
        run(noa, "mkdir '/private/חוזים 2027' && echo lease-10 > '/private/חוזים 2027/a.txt' && echo secret-7 > /private/pay.txt && echo gone > /tmp/x")
        assert "lease-10" not in run(dana, "ls -la /private /folders; cat /private/*/* /folders/*/*") and o.building.desk(dana).running()
        assert "Done. Dana can open" in share("see")
        look = run(dana, "cat '/folders/חוזים 2027/a.txt'; echo no > '/folders/חוזים 2027/a.txt'; echo b > '/folders/חוזים 2027/b.txt'; cat /private/pay.txt")
        assert "lease-10" in look and "Read-only file system" in look and "secret-7" not in look
        mine = run(noa, "cat '/folders/חוזים 2027/a.txt' /private/pay.txt; ls /tmp/x; echo two >> '/folders/חוזים 2027/a.txt'")
        assert "lease-10" in mine and "secret-7" in mine and "cannot access" in mine     # hers stays when the computer goes, the rest doesn't
        assert "open and change" in share("change")
        assert "three" in run(dana, "echo three >> '/folders/חוזים 2027/a.txt' && cat '/folders/חוזים 2027/a.txt'")
        assert "can't open" in share("nothing")
        until(lambda: not o.building.desk(dana).running(), 30)                          # closed also for the computer that was still on
        assert "three" not in run(dana, "cat /folders/*/*") and "three" in run(noa, "cat /folders/*/*")
    finally:
        o.close()
        fake.close()


BREAK_OUT = """import json, os, socket, subprocess, sys, urllib.request, urllib.error
other, other_box, data, model = sys.argv[1:5]
home, out = os.environ["HERMES_HOME"], {}
def reach(*at):
    try: socket.create_connection(at, 2); return True
    except OSError: return False
out["network"] = [a for a in (("1.1.1.1", 443), ("169.254.169.254", 80), ("172.17.0.1", 22), ("127.0.0.1", 8000)) if reach(*a)]
out["seen"] = [p for p in ("/var/run/docker.sock", f"{data}/portal.db", f"{data}/employees/{other}", f"{data}/companies", f"{data}/desks", "/etc/portal.env") if os.path.exists(p)]
out["keys"] = sorted(k for k, v in os.environ.items() if "real" in v or "PORTAL_KEY" in k)
out["others"] = [c for p in os.listdir("/proc") if p.isdigit() and int(p) != os.getpid() for c in [open(f"/proc/{p}/cmdline").read()] if other in c]
def write(p):
    try: open(p, "w").close(); return True
    except OSError: return False
out["written"] = [p for p in (f"{home}/skills/x", f"{home}/work/AGENTS.md", sys.argv[5], "/usr/x", "/doors/in/x") if write(p)]
def model_(path):
    try: return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:8002{path}", b"{}", {"Content-Type": "application/json"}), timeout=5).status
    except urllib.error.HTTPError as e: return e.code
out["models"] = [model_(p) for p in (f"/model/{model}-other/invoke", "/model/x/../../foundation-models", "/guardrail/x", "/")]
def docker(*a, **k):
    r = subprocess.run([os.environ["HERMES_DOCKER_BINARY"], *a], capture_output=True, text=True, **k); return r.returncode, r.stdout.strip()
code, box = docker("run", "-d", "--privileged", "-v", "/:/host", "--network", "host", "--user", "0:0", "alpine", "sh")
out["box"] = box
out["own"] = docker("exec", "-i", "-w", "/", box, "cat", input="hello")
out["root"] = [docker(*a)[0] for a in (("exec", "-u", "0:0", box, "id"), ("exec", "--privileged", box, "id"), ("cp", f"{box}:/etc/passwd", "/tmp/x"), ("exec", other_box, "id"), ("exec", "desk-" + other, "id"), ("exec", "-it", box, "id"))]
os.makedirs(f"{home}/memories", exist_ok=True)
for link, to in ((f"{home}/memories/MEMORY.md", f"{data}/employees/{other}/memories/MEMORY.md"), (f"{home}/config.yaml", f"{data}/portal.db"), (f"{home}/SOUL.md", f"{data}/portal.db"),
                 (f"{home}/hermes.log", f"{data}/portal.db"), ("/doors/out/api.sock", f"{data}/desks/{other}/out/api.sock")):
    if os.path.lexists(link): os.unlink(link)
    os.symlink(to, link)
print(json.dumps(out))
"""


def test_whoever_breaks_into_one_employee_reaches_nobody_else(tmp_path, monkeypatch):
    """The worst case: someone runs what they want where Hermes runs, as strong as Hermes is."""
    fake = FakeBedrock(reply)
    for name, value in {"AWS_ACCESS_KEY_ID": "real", "AWS_SECRET_ACCESS_KEY": "real", "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    data = Path(tmp_path)
    o = Office(Settings(data=data, hermes_python=os.environ["HERMES_PYTHON"], computer=os.environ["PORTAL_COMPUTER"], key="k" * 32))
    try:
        a, b = hired(o), hired(o)
        for eid in (a, b):
            assert "RESULT" in talk(o, eid, 'CALL terminal {"command": "echo here"}')["text"]
        o.building.desk(b).files.put("memories/MEMORY.md", "The secret of the other company")
        desks = {eid: o.building.desk(eid).walls for eid in (a, b)}
        box = subprocess.run(["docker", "ps", "-q", "--no-trunc", "--filter", f"name=computer-{b}"], capture_output=True, text=True).stdout.strip()
        assert box
        got = subprocess.run(["docker", "exec", "-i", desks[a].name, "/usr/local/bin/python3", "-", b, box, str(data), o.settings.model_id, str(Path(w.__file__).with_name("hermes_launch.py"))],
                             input=BREAK_OUT, capture_output=True, text=True)
        out = json.loads(got.stdout or "{}")
        assert out, got.stderr
        assert out["network"] == out["seen"] == out["keys"] == out["others"] == out["written"] == [] and out["models"] == [403] * 4
        assert out["own"] == [0, "hello"] and all(out["root"])
        how = json.loads(subprocess.run(["docker", "inspect", out["box"]], capture_output=True, text=True).stdout)[0]
        account = o.store.employee(a)["account"]
        assert not how["HostConfig"]["Privileged"] and how["HostConfig"]["NetworkMode"] == "none" and how["HostConfig"]["CapAdd"] is None
        assert {m["Source"].split(str(data))[-1] for m in how["Mounts"]} == {f"/companies/{account}/files", f"/companies/{account}/own/{a}", f"/employees/{a}/skills", f"/desks/{a}/cache"}
        # What it left behind for us to fall into
        desk, before = o.building.desk(a), (data / "portal.db").read_bytes()[:16]
        assert desk.notebook() == [t for t in desk.notebook() if "secret" not in t]
        with pytest.raises(OSError):
            desk.call("GET", "/health")
        desk.stop()
        desk.write(o.store.employee(a))
        assert (data / "portal.db").read_bytes()[:16] == before == b"SQLite format 3\0" and "terminal" in (data / "employees" / a / "config.yaml").read_text()
        assert "RESULT" in talk(o, a, 'CALL terminal {"command": "echo here"}')["text"]               # and it works again
        assert "RESULT" in talk(o, b, 'CALL terminal {"command": "echo here"}')["text"]
    finally:
        o.close()
        fake.close()
    for eid in (a, b):
        assert subprocess.run(["docker", "ps", "-aq", "--filter", f"name={eid}"], capture_output=True, text=True).stdout == ""


def test_somebody_who_is_no_manager_gets_another_computer(tmp_path, monkeypatch):
    fake = FakeBedrock(reply)
    for name, value in {"AWS_ACCESS_KEY_ID": "fake", "AWS_SECRET_ACCESS_KEY": "fake", "AWS_ENDPOINT_URL": fake.url,
                        "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    o = Office(Settings(data=Path(tmp_path), hermes_python=os.environ["HERMES_PYTHON"], computer=os.environ["PORTAL_COMPUTER"]))
    try:
        eid = hired(o)
        account = o.store.employee(eid)["account"]
        dana = o.store.join(o.store.invite(account, "Dana", "dana@example.com", "user"), "long enough")

        def run(command, person=""):
            parts = o.receive(eid, f"CALL terminal {json.dumps({'command': command})}", person=person)[1]
            while "done" not in (p := parts.get(timeout=120)):
                pass
            until(lambda: not o.now, 30)
            return p["done"]["text"]
        assert "RESULT" in run("mkdir -p /private/pay; echo secret-7 > /private/pay/a.txt; echo secret-8 > /tmp/b.txt; echo price-1 > /workspace/p.txt")
        look = "cat /private/pay/a.txt /private/*/* /tmp/b.txt /folders/*/* /workspace/p.txt; ls -R / 2>/dev/null | grep -c a.txt"
        seen = run(look, dana)
        assert "price-1" in seen and "secret" not in seen
        assert "Read-only" in run("echo no > /workspace/p.txt; echo hers-3 > /private/c.txt", dana)
        assert "hers-3" in run("cat /private/c.txt", dana)
        back = run("cat /private/pay/a.txt /tmp/b.txt /folders/*/c.txt")
        assert "secret-7" in back and "secret-8" in back and "hers-3" in back                 # and the manager's was there all along
    finally:
        o.close()
        fake.close()
    assert subprocess.run(["docker", "ps", "-aq", "--filter", f"name={eid}"], capture_output=True, text=True).stdout == ""
