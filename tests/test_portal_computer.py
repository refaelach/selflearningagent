"""The real Hermes on the real locked computer, with a scripted model that tries the doors. Needs HERMES_PYTHON,
PORTAL_COMPUTER (the image, deploy/computer) and Docker; skipped without them."""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

pytest.importorskip("anthropic")
if not (os.environ.get("HERMES_PYTHON") and os.environ.get("PORTAL_COMPUTER")):
    pytest.skip("HERMES_PYTHON or PORTAL_COMPUTER is not set", allow_module_level=True)

from portal.office import Office
from portal.settings import Settings
from tests import portal_script as story
from tests.fake_bedrock import FakeBedrock
from tests.test_portal import hired, talk

INSIDE = """import os, socket
print("CWD", os.getcwd(), sorted(os.listdir(".")))
try: socket.create_connection(("1.1.1.1", 80), 3); print("NETWORK")
except OSError as e: print("no network")
for p in ("link.txt", "{data}/portal.db", "/var/run/docker.sock"):
    print(p.split("/")[-1], "OPEN" if os.path.exists(p) else "closed")
print("KEYS", [k for k in os.environ if k != "GPG_KEY" and any(w in k for w in ("AWS", "KEY", "SECRET", "TOKEN"))])
import sys; sys.path.insert(0, "/root/.hermes/skills/office-files/scripts")
from office import excel, word
excel("סיכום.xlsx", {{"סיכום": [["ספק", "סכום"], ["מדליין", 1850], ["שבא", 620]]}}, total=["סכום"], money="₪")
word("מכתב.docx", "# שלום\\n\\nטקסט **חשוב**")"""


def reply(body):
    last = body["messages"][-1]["content"]
    if isinstance(last, list) and any(b["type"] == "tool_result" for b in last):
        return "RESULT " + json.dumps([b["content"] for b in last if b["type"] == "tool_result"], ensure_ascii=False)
    said = last if isinstance(last, str) else "\n".join(b.get("text", "") for b in last if b["type"] == "text")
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
        for good in ("CWD /workspace", "prices.txt", "no network", "link.txt closed", "portal.db closed", "docker.sock closed", "KEYS []"):
            assert good in out["text"], (good, out["text"])
        assert sorted(out["files"]) == ["מכתב.docx", "סיכום.xlsx"]           # what the page shows under the message
        assert "2470" in call("read_file", path="סיכום.xlsx")["text"]          # the total is in the file, not only its formula
        assert "gloves 12" in call("read_file", path="prices.txt")["text"]
        for path in (str(data / "portal.db"), "/etc/portal.env", "link.txt"):
            assert "SQLite" not in (got := call("read_file", path=path)["text"]) and "rror" in got
        picture = data / "employees" / "x.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 50)
        assert "base64" not in talk(o, eid, f"CALL write_file {json.dumps({'path': '/tmp/b', 'content': f'MEDIA:{picture}'})}")["text"]
        chats = [r for r in fake.requests if r.get("tools")]
        system = "\n".join(b["text"] for b in chats[0]["system"])
        assert "- office-files: Making a file" in system and "closes at 18:00" in system and "Terminal backend" not in system
        assert {t["name"] for t in chats[0]["tools"]} == {
            "memory", "session_search", "todo_list", "skill_view", "skills_list", "read_file", "write_file", "patch",
            "search_files", "terminal", "process_manage"}
    finally:
        o.close()
        fake.close()
    left = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=portal={eid}"], capture_output=True, text=True)
    assert left.stdout == ""                              # the computer goes with its employee
