"""The real Hermes with Google connected: it finds the tools at the gate, and an email waits for a person. Needs
HERMES_PYTHON (Hermes with its `mcp` extra); skipped without it."""
import asyncio
import base64
import io
import json
import os
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("anthropic")
pytest.importorskip("mcp")
if not os.environ.get("HERMES_PYTHON"):
    pytest.skip("HERMES_PYTHON is not set", allow_module_level=True)

from portal import hire
from portal.office import Office
from portal.settings import Settings
from tests import portal_script as story
from tests.fake_bedrock import FakeBedrock
from tests.fake_google import SECRET, FakeGoogle
from tests.fake_ifreelance import EMAIL, KEY, FakeBooks
from tests.test_portal import hired, talk, until
from tests.test_portal_google import LETTER, connect


def reply(body):
    last = body["messages"][-1]["content"]
    if isinstance(last, list) and any(b["type"] == "tool_result" for b in last):
        return "RESULT " + json.dumps([b["content"] for b in last if b["type"] == "tool_result"], ensure_ascii=False)
    said = last if isinstance(last, str) else "\n".join(b.get("text", "") for b in last if b["type"] == "text")
    said = said.split("Now they write to you:]\n\n")[-1]
    said = said.split("in your private chat with them.]\n")[-1]          # who wrote it comes first
    if said.startswith("CALL "):
        name, _, args = said[5:].partition(" ")
        return [{"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": name, "input": json.JSONDecoder().raw_decode(args)[0]}]
    return story.reply(body)


def test_she_sees_what_is_on_her_screen(tmp_path, monkeypatch):
    """The picture of a page reaches the model as a picture, and Hermes's own browser is not there."""
    image = pytest.importorskip("PIL.Image")
    fake = FakeBedrock(reply)
    for name, value in {"AWS_ACCESS_KEY_ID": "fake", "AWS_SECRET_ACCESS_KEY": "fake", "AWS_ENDPOINT_URL": fake.url, "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(hire, "browses", lambda *a: True)
    o = Office(Settings(data=Path(tmp_path), hermes_python=os.environ["HERMES_PYTHON"], key="k" * 32))
    try:
        eid, shot = hired(o), io.BytesIO()
        image.effect_noise((1280, 800), 30).convert("RGB").save(shot, "JPEG", quality=30)
        assert 110_000 < len(shot.getvalue()) < 190_000                                # as large as it gets (portal/surf.py)
        o.google.browser.see = lambda eid, name, args: ("That did not work. [1 button: Go]", True, base64.b64encode(shot.getvalue()).decode())
        talk(o, eid, "CALL tool_call " + json.dumps({"calls": [{"name": "mcp__browser__open_website", "arguments": {"url": "https://shop.example"}}]}))
        chat = next(r for r in reversed(fake.requests) if r.get("tools"))
        result, = [b for b in chat["messages"][-1]["content"] if b["type"] == "tool_result"]
        words, picture = "\n".join(b.get("text", "") for b in result["content"]), [b for b in result["content"] if b["type"] == "image"]
        assert "[1 button: Go]" in words and "MEDIA:" not in words and len(picture) == 1
        assert image.open(io.BytesIO(base64.b64decode(picture[0]["source"]["data"]))).size == (1280, 800)          # as it was: places in it are places on the page
        menu = json.dumps(chat["tools"]) + "\n".join(b["text"] for b in chat["system"])
        assert "mcp__browser__" in menu or "use_website" in menu
        assert not any(x in menu for x in ("browser_exec", "browser_vault", "browser_cdp"))
    finally:
        o.close()
        fake.close()


def test_hermes_at_the_gate(tmp_path, monkeypatch):
    fake, theirs = FakeBedrock(reply), FakeGoogle().use(monkeypatch)
    for name, value in {"AWS_ACCESS_KEY_ID": "fake", "AWS_SECRET_ACCESS_KEY": "fake", "AWS_ENDPOINT_URL": fake.url,
                        "ANTHROPIC_BEDROCK_BASE_URL": fake.url, "NO_PROXY": "127.0.0.1"}.items():
        monkeypatch.setenv(name, value)
    o = Office(Settings(data=Path(tmp_path), hermes_python=os.environ["HERMES_PYTHON"], key="k" * 32))
    try:
        eid = hired(o)
        in_view = ("mcp__google__search_threads", "mcp__google__get_thread", "mcp__google__list_events")
        through = lambda name, a: talk(o, eid, f"CALL {name} " + json.dumps(a)) if name in in_view else talk(o, eid, "CALL tool_call " + json.dumps({"calls": [{"name": name, "arguments": a}]}))        # found by its name in the list
        call = lambda name, **a: through(f"mcp__google__{name}", a)

        def press(yes):
            def run():
                a = until(lambda: next((a for a in o.store.asks(eid) if a["status"] == "open"), None), 90)
                time.sleep(1)
                o.google.decide(eid, a["id"], yes)
            threading.Thread(target=run, daemon=True).start()

        talk(o, eid, "Hi")
        assert not any(t["name"].startswith("mcp__google") for t in fake.requests[-1]["tools"])      # not connected: no such tools
        connect(o, eid)
        assert "Prices for January" in call("search_threads", query="medline")["text"]
        chat = next(r for r in reversed(fake.requests) if r.get("tools"))
        assert {t["name"] for t in chat["tools"]} == {
            "memory", "todo_list", "skill_view", "skills_list", "mcp__internet__search", "mcp__internet__read_page", "mcp__clock__plan", "mcp__clock__plans", "mcp__clock__cancel_plan", "mcp__clock__earlier", "mcp__clock__write_privately", "mcp__clock__write_in_group", "mcp__clock__react", "mcp__clock__write_outside", "mcp__clock__other_chats", "mcp__clock__write_to",
            *in_view, "tool_search", "tool_describe", "tool_call"}
        google, menu = asyncio.run(o.google.tools(eid)), next(t["description"] for t in chat["tools"] if t["name"] == "tool_search")
        assert all(f"mcp__google__{n}" in menu or n in menu or f"mcp__google__{n}" in in_view for n in google)                  # every name is there, what it takes is not
        full = lambda name: talk(o, eid, "CALL tool_describe " + json.dumps({"names": [name]}))["text"]
        assert "to" in full("mcp__google__send_message") and "send_message" in talk(o, eid, 'CALL tool_search {"queries": ["send email message"]}')["text"]
        assert "Not all your tools are open" in "\n".join(b["text"] for b in chat["system"])
        print("TOOLS", len(json.dumps(chat["tools"])), "MENU", len(menu), menu[:1500])
        assert talk(o, eid, "CALL tool_call " + json.dumps({"calls": [{"name": "mcp__google__list_tasks", "arguments": {}}]}))["did"] == ["mcp__google__list_tasks"]
        system = "\n".join(b["text"] for b in chat["system"])
        assert "# Google" in system and "own Google account, noa@carmel.example: email, the calendar, Drive, Docs, Sheets, Slides, Tasks and Contacts." in system
        assert len(asyncio.run(o.google.tools(eid))) == 27
        said = talk(o, eid, 'CALL mcp__clock__plan {"text": "Call Dana", "job": false, "in_minutes": 1}')["text"]
        assert "Planned for" in said and [p["text"] for p in o.store.plans(eid)] == ["Call Dana"]
        press(False)
        assert "NOT done" in call("send_message", **LETTER)["text"] and theirs.did("send_message") == []
        press(True)
        assert "SENT" in call("send_message", **LETTER)["text"] and len(theirs.did("send_message")) == 1
        assert [a["status"] for a in o.store.asks(eid)] == ["no", "yes"]
        o.google.books.send = theirs_books = FakeBooks()                    # the company's books: the same gate, the same yes
        o.books(o.store.employee(eid)["account"], EMAIL, KEY)
        until(lambda: '"books"' in (o.building.desk(eid).home / "config.yaml").read_text())
        books = lambda name, **a: through(f"mcp__books__{name}", a)["text"]
        assert "2 open invoices" in books("unpaid_invoices")
        assert "# The company's books" in "\n".join(b["text"] for b in fake.requests[-1]["system"])
        press(True)
        assert "Issued: invoice" in books("issue_document", kind="invoice", customer="Dana Cohen", lines=[{"item": "3608", "description": "Consulting", "quantity": 1}])
        assert theirs_books.did("NewDoc")[0]["Total"] == "590.00"
        home = o.building.desk(eid).home
        files = b"".join(p.read_bytes() for p in home.rglob("*") if p.is_file() and not p.is_symlink())
        env = Path(f"/proc/{o.building.desk(eid).process.pid}/environ").read_bytes()
        seen = files + env + json.dumps(fake.requests).encode()
        assert not any(x in seen for x in (b"access-1", b"refresh-1", SECRET.encode(), b"k" * 32, KEY.encode()))      # she never has the keys
    finally:
        o.close()
        fake.close()
        theirs.close()
