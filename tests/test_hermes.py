"""The Hermes bridge: message format, the model server, the dreamer plugin's nap call."""
import json
import socket
import urllib.request

from fakes import FakeTrainer
from sleepcycle.config import DEFAULT
from sleepcycle.hermes_format import parse_reply, to_hermes, transcript
from sleepcycle.server import Brain, serve


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_format_round_trip():
    tools = [{"type": "function", "function": {"name": "memory", "parameters": {}}}]
    msgs = to_hermes([{"role": "system", "content": "S"}, {"role": "user", "content": "hi"},
                      {"role": "assistant", "content": None, "tool_calls": [
                          {"id": "x", "function": {"name": "memory", "arguments": "{\"a\": 1}"}}]},
                      {"role": "tool", "tool_call_id": "x", "content": "ok"}], tools)
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "tool"]
    assert msgs[0]["content"].startswith("S") and "<tools>" in msgs[0]["content"]
    assert "<tool_call>" in msgs[2]["content"] and "<tool_response>" in msgs[3]["content"]
    r = parse_reply('Saved.<tool_call>{"name": "memory", "arguments": {"action": "add"}}'
                    '</tool_call>')
    assert r["content"] == "Saved." and r["tool_calls"][0]["function"]["name"] == "memory"
    assert json.loads(r["tool_calls"][0]["function"]["arguments"]) == {"action": "add"}
    assert parse_reply("plain")["content"] == "plain" and "tool_calls" not in parse_reply("plain")
    assert transcript([{"role": "system", "content": "x"}, {"role": "user", "content": "a"},
                       {"role": "tool", "content": "y"}]) == "user: a"


def test_server_naps_resets_and_freezes(tmp_path):
    port = _port()
    srv = serve(Brain(FakeTrainer(), DEFAULT, str(tmp_path)), port)
    try:
        ask = {"model": "local-agent", "messages": [{"role": "user", "content":
                                                     "What is the staging server?"}]}
        assert _post(port, "/v1/chat/completions", ask)["choices"][0]["message"]["content"] \
            == "I don't know"
        facts = [{"role": "user", "content": f"{k} = {v}"} for k, v in
                 [("staging server", "kestrel-02"), ("launch date", "March 17"),
                  ("budget cap", "6000"), ("designer", "Tamar")]]
        nap = _post(port, "/nap", {"messages": facts})
        assert nap["slept"] is True
        out = _post(port, "/v1/chat/completions", ask)
        assert out["choices"][0]["message"]["content"] == "kestrel-02"
        assert out["usage"]["prompt_tokens"] > 0
        _post(port, "/freeze", {"on": True})
        assert _post(port, "/nap", {"messages": facts})["skipped"] == "frozen"
        _post(port, "/reset", {})
        assert _post(port, "/v1/chat/completions", ask)["choices"][0]["message"]["content"] \
            == "I don't know"
    finally:
        srv.shutdown()


def _runner():
    import importlib.util
    import os
    p = os.path.join(os.path.dirname(__file__), "..", "experiments", "context_loss", "run.py")
    spec = importlib.util.spec_from_file_location("ctx_run_h", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_arms_differ_only_by_the_dreamer(tmp_path):
    run = _runner()
    plain = run.config_yaml(8765, False, 8000).splitlines()
    dream = run.config_yaml(8765, True, 8000).splitlines()
    assert set(dream) - set(plain) == {"  provider: dreamer", "plugins:", "  enabled:",
                                       "    - dreamer"}
    assert set(plain) <= set(dream)
    assert "  threshold_tokens: 8000" in plain and "  context_length: 65536" in plain
    # a nap takes minutes: Hermes must wait for it instead of dropping the compression
    assert "  context_timeout_seconds: 3600" in plain
    run.setup_home(str(tmp_path / "d"), 8765, True, 8000)
    assert (tmp_path / "d" / "plugins" / "dreamer" / "__init__.py").exists()
    run.setup_home(str(tmp_path / "h"), 8765, False, 8000)
    assert not (tmp_path / "h" / "plugins").exists()


def test_exam_grading_and_summary():
    run = _runner()
    key = run.quiz.load_key(run.os.path.join(run.HERE, "key.json"))
    good = run.grade_rows(key[:2], ["- Shipped\n- Tested", "Let's meet at 11:00."])
    assert good["correct"] == 2
    r = lambda n, p: {"agent": n, "probes": p, "naps": [], "notes_chars": {"MEMORY.md": 10},
                      "general": {"correct": 12, "total": 12}}
    bad = run.grade_rows(key[:2], ["We should leverage this.", "9:00 works."])
    text = run.summary([r("hermes", bad), r("dreamer", good)])
    assert "only dreamer passed 2, only hermes passed 0" in text


def test_smoke_nap_runs_one_nap_then_resets(tmp_path):
    mod = _runner()
    brain = Brain(FakeTrainer(), DEFAULT, str(tmp_path / "naps"))
    row = mod.smoke_nap(brain, str(tmp_path))
    assert "slept" in row and (tmp_path / "smoke_nap.json").exists()
    assert brain.state()["naps"] == []   # the arm starts from the base model


def test_smoke_nap_aborts_when_the_nap_crashed(tmp_path):
    mod = _runner()

    class Crashing:
        def nap(self, msgs):
            return {"nap": 0, "slept": False, "error": "AttributeError: boom"}

        def reset(self):
            raise AssertionError("must not reset after a crash")

    import pytest
    with pytest.raises(SystemExit, match="smoke nap crashed"):
        mod.smoke_nap(Crashing(), str(tmp_path))
    assert (tmp_path / "smoke_nap.json").exists()


def test_night_mode_sleeps_once_on_the_whole_day(tmp_path, monkeypatch):
    run = _runner()
    log = [{"user": "Launch is March 3.", "reply": "Noted."},
           {"user": "Staging is kestrel-02.", "reply": "Saved."}]
    assert run.day_messages(log) == [
        {"role": "user", "content": "Launch is March 3."},
        {"role": "assistant", "content": "Noted."},
        {"role": "user", "content": "Staging is kestrel-02."},
        {"role": "assistant", "content": "Saved."}]
    # during the day the night arm runs the same Hermes as the plain arm: no nap plugin
    calls = []

    class FakeBrain:
        def reset(self):
            pass

        def state(self):
            return {"naps": []}

        def gen(self):
            return None

    def fake_run(cmd, env, check):
        calls.append(cmd)
        with open(cmd[cmd.index("--arm-out") + 1], "w") as f:
            json.dump({"probes": {}}, f)

    monkeypatch.setattr(run.subprocess, "run", fake_run)
    monkeypatch.setattr(run.quiz, "grade", lambda *a, **k: {})
    run.run_arm("dreamer", FakeBrain(), 8765, str(tmp_path), 8000, night=True)
    assert not (tmp_path / "dreamer" / "hermes_home" / "plugins").exists()
    assert "--arm-night" in calls[0]
    run.run_arm("hermes", FakeBrain(), 8765, str(tmp_path), 8000, night=True)
    assert "--arm-night" not in calls[1]
