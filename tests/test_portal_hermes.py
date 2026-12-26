"""The whole product with the real Hermes and a scripted model on this machine. Needs HERMES_PYTHON (the
Python that Hermes is installed in) and the anthropic package; skipped without them."""
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("anthropic")
if not os.environ.get("HERMES_PYTHON"):
    pytest.skip("HERMES_PYTHON is not set", allow_module_level=True)

from portal.office import Office
from portal.settings import Settings
from tests import portal_script as story
from tests.fake_bedrock import FakeBedrock
from tests.test_portal import day, hired, talk


def test_hire_talk_sleep_and_know_it_the_next_day(tmp_path, monkeypatch):
    fake = FakeBedrock(story.reply)
    for name, value in {"AWS_ACCESS_KEY_ID": "fake", "AWS_SECRET_ACCESS_KEY": "fake", "AWS_ENDPOINT_URL": fake.url,
                        "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    o = Office(Settings(data=Path(tmp_path), hermes_python=os.environ["HERMES_PYTHON"]))
    try:
        eid = hired(o)
        day(o, eid)
        desk = o.building.desk(eid)
        assert [m["text"] for m in o.store.messages(eid) if m["who"] == "employee"][1:] == [b for _, b in story.DAY]
        assert "Gloves are ordered from Shva Medical." in desk.notebook()          # Hermes's own memory tool
        chats = [r for r in fake.requests if r.get("tools")]
        system = "\n".join(b["text"] for b in chats[0]["system"])
        assert system.startswith("You are Noa, Office manager at Carmel Dental.") and "closes at 18:00" in system
        assert {t["name"] for t in chats[0]["tools"]} == {
            "memory", "todo_list", "skill_view", "skills_list", "tool_search", "tool_describe", "tool_call",
            "mcp__internet__search", "mcp__internet__read_page", "mcp__clock__plan", "mcp__clock__plans", "mcp__clock__cancel_plan",
            "mcp__clock__earlier", "mcp__clock__write_privately", "mcp__clock__write_in_group", "mcp__clock__react", "mcp__clock__write_outside", "mcp__clock__other_chats", "mcp__clock__write_to"}     # how it makes skills is found when it is needed
        assert all((r.get("thinking") or {}).get("type") != "disabled" for r in fake.requests)
        assert all(r["thinking"]["type"] == "adaptive" for r in chats)
        o.sleep(eid, wait=True)
        assert o.store.nights(eid)[0]["status"] == "kept", o.store.nights(eid)[0]
        assert "Gloves are ordered from Shva Medical." not in desk.notebook()
        assert talk(o, eid, "Who do we get the gloves from?")["text"] == "From Shva Medical, every Monday."
        o.undo(eid, o.store.nights(eid)[0]["id"])
        assert "Gloves are ordered from Shva Medical." in desk.notebook()          # as before the night
        assert talk(o, eid, "Where do we order now?")["status"] == "done"
        last = "\n".join(b["text"] for b in fake.requests[-1]["system"])
        assert "- Supplies are ordered from Medline every Monday." in last
        assert "hermes-agent:" not in last and "look through that list before you ask" in last
        notes = next(t["description"] for t in chats[0]["tools"] if t["name"] == "memory")
        for theirs in ("skill_manage", "hermes-agent.nousresearch", "package manager", "No markdown", "MEDIA:", "Hermes profile",
                       "belongs in skills", "not memory", "OUT-OF-BAND", "bedrock", "api_server"):
            assert theirs not in system + last + notes, theirs                       # no advice for programmers
        assert "how a job is done here" in notes and "the page puts a copy button on it" in last
        assert chats[0]["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
        o.store.update(eid, skills=[{"id": "order-summary", "title": "Order summary", "when": "Someone asks for a summary of the orders, by day, by week or by supplier.",
                                     "steps": ["Start with the total.", "One line per supplier."], "source": "night x"}])
        o.refresh(eid)                                                      # a new conversation: only the list is there
        other = o.receive(eid, "Hello from someone else", person=o.store.join(o.store.invite(o.store.employee(eid)["account"], "Yoni", "yoni@example.com"), "long enough"))[1]
        while "done" not in other.get(timeout=120):
            pass
        asked = next(json.dumps(r["messages"]) for r in reversed(fake.requests) if "Hello from someone else" in json.dumps(r["messages"]))
        assert "gloves" not in asked.lower() and "The last things that were said" not in asked      # Hermes keeps the two conversations apart
        done = talk(o, eid, "Write the order summary please")               # the real skill_view opens the file
        assert done["did"] == ["skill_view"] and done["text"].startswith("Opened: ") and "Start with the total." in done["text"]
        assert "Maya Levi (the person you work for) said: Where do we order now?" in json.dumps(fake.requests[-1]["messages"])      # the same conversation goes on
        chat = next(r for r in reversed(fake.requests) if "Write the order summary" in json.dumps(r["messages"]))
        system = "\n".join(b["text"] for b in chat["system"])
        assert "- order-summary: Order summary. Someone asks for a summary of the orders, by day, by week or by supplier." in system
        assert "The jobs you know how to do here." in system and "terminal" not in system.split("## Skills")[1].split("</available")[0]
        assert "Start with the total." not in system and "hermes-agent:" not in system
    finally:
        o.close()
        fake.close()
    assert not desk.running()
    left = [p for p in Path("/proc").glob("[0-9]*/environ") if str(tmp_path).encode() in _read(p)]
    assert not left                                       # nothing Hermes started outlives it


def _read(path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""
