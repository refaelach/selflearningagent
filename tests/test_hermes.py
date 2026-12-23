"""The Hermes bridge: message format, the model server, the dreamer plugin's nap call."""
import json
import os
import socket
import urllib.request

from fakes import FakeTrainer
from sleepcycle.config import DEFAULT
from sleepcycle.hermes_format import parse_reply, to_hermes, transcript
from sleepcycle.server import Brain, finish_reason, serve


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


def test_finish_reason_reports_the_cap():
    assert finish_reason({"content": "x"}, 4096, 4096) == "length"
    assert finish_reason({"content": "x"}, 10, 4096) == "stop"
    assert finish_reason({"tool_calls": [{}]}, 10, 4096) == "tool_calls"
    assert Brain(FakeTrainer(), DEFAULT, "/tmp/x").max_new_tokens == 2048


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
        assert out["choices"][0]["finish_reason"] == "stop"
        logged = [json.loads(l) for l in (tmp_path / "requests.jsonl").read_text().splitlines()]
        assert len(logged) == 2 and logged[-1]["finish"] == "stop" and logged[-1]["adapter"]
        cut = _post(port, "/v1/chat/completions", dict(ask, max_tokens=5))
        assert cut["choices"][0]["finish_reason"] == "length"     # hit the cap: say so
        _post(port, "/freeze", {"on": True})
        assert _post(port, "/nap", {"messages": facts})["skipped"] == "frozen"
        _post(port, "/reset", {})
        assert _post(port, "/v1/chat/completions", ask)["choices"][0]["message"]["content"] \
            == "I don't know"
        _post(port, "/freeze", {"on": False})
        # a night sleep on one day cut into episodes: each episode gets its own file
        more = facts + [{"role": "user", "content": f"{k} = {v}"} for k, v in
                        [("owner", "Ido"), ("tracker", "BLU"), ("late fee", "1%"),
                         ("refunds", "Dana")]]
        night = _post(port, "/nap", {"messages": more, "episode_turns": 4})
        assert night["slept"] is True and night["episodes"] == 2
        assert sorted(p.name for p in tmp_path.glob("run1/nap0/episode/*")) == \
            ["turns-0-00.md", "turns-0-01.md"]
        assert _post(port, "/v1/chat/completions", ask)["choices"][0]["message"]["content"] \
            == "kestrel-02"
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
    assert run.day_messages(log) == [               # default: the user's words only
        {"role": "user", "content": "Launch is March 3."},
        {"role": "user", "content": "Staging is kestrel-02."}]
    assert run.day_messages(log, "both") == [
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
    run.run_arm("dreamer", FakeBrain(), 8765, str(tmp_path), 8000, night=20)
    assert not (tmp_path / "dreamer" / "hermes_home" / "plugins").exists()
    assert calls[0][calls[0].index("--arm-night") + 1] == "20"
    run.run_arm("hermes", FakeBrain(), 8765, str(tmp_path), 8000, night=20)
    assert "--arm-night" not in calls[1]


def test_a_long_day_is_cut_into_episodes():
    from sleepcycle.server import episodes_of
    msgs = []
    for i in range(5):
        msgs += [{"role": "user", "content": f"fact {i}"}, {"role": "assistant", "content": "ok"}]
    chunks = episodes_of(msgs, 2)
    assert [len(c) for c in chunks] == [4, 4, 2]
    assert all(c[0]["role"] == "user" for c in chunks)
    assert sum(chunks, []) == msgs


def test_night_mode_lives_one_day_and_sleeps_each_arm_on_it(tmp_path, monkeypatch):
    run = _runner()
    from sleepcycle.config import DEFAULT
    resets, naps, cmds = [], [], []

    class FakeBrain:
        def reset(self, cfg=None):
            resets.append(cfg)

        def nap(self, messages, episode_turns=0):
            naps.append((resets[-1].sleep.dream, len(messages), episode_turns))
            return {"slept": True}

        def gen(self):
            return None

    def fake_run(cmd, env, check):
        cmds.append(cmd)
        if "--arm-day" in cmd:
            d = cmd[cmd.index("--arm-day") + 1]
            os.makedirs(os.path.join(d, "hermes_home", "memories"), exist_ok=True)
            with open(os.path.join(d, "day.json"), "w") as f:
                json.dump({"log": [{"user": "Launch is March 3.", "reply": "Noted."}],
                           "history": [], "compressions": 0, "notes_chars": {}}, f)
        else:
            rows = [{"id": "t1", "correct": "dreamer" in cmd[cmd.index("--arm-out") + 1]}]
            with open(cmd[cmd.index("--arm-out") + 1], "w") as f:
                json.dump({"probes": {"rows": rows, "by_scenario": {}}}, f)

    monkeypatch.setattr(run.subprocess, "run", fake_run)
    monkeypatch.setattr(run.quiz, "grade", lambda *a, **k: {"correct": 0, "total": 0})
    res = run.run_shared_day(FakeBrain(), 8765, str(tmp_path), 8000, 20, "user", DEFAULT,
                             ["hermes", "dreamer", "selfquiz"])
    assert [r["agent"] for r in res] == ["hermes", "dreamer", "selfquiz"]
    assert sum("--arm-day" in c for c in cmds) == 1               # the day is lived once
    assert naps == [(True, 1, 20), (False, 1, 20)]                # dreamer dreams, selfquiz not
    assert res[0]["naps"] == [] and res[1]["naps"] == [{"slept": True}]
    homes = {c[c.index("--arm-home") + 1] for c in cmds if "--arm-exam" in c}
    assert len(homes) == 3                                         # each arm its own copy
    p = run.pairs(res)
    assert set(p) == {"dreamer_vs_hermes", "selfquiz_vs_hermes", "dreamer_vs_selfquiz"}
    assert p["dreamer_vs_hermes"]["only_a"] == 1


def test_hermes_config_has_no_background_review():
    run = _runner()
    assert "nudge_interval: 0" in run.config_yaml(8765, False, 8000)


def test_smoke_limits_cut_only_when_set(monkeypatch):
    run = _runner()
    monkeypatch.delenv("CTX_LIMIT_DAY", raising=False)
    assert run._limit("CTX_LIMIT_DAY", [1, 2, 3]) == [1, 2, 3]
    monkeypatch.setenv("CTX_LIMIT_DAY", "2")
    assert run._limit("CTX_LIMIT_DAY", [1, 2, 3]) == [1, 2]


def test_a_call_closed_with_a_wrong_bracket_is_still_read():
    from sleepcycle.hermes_format import parse_reply
    want = {"date": "2027-01-28", "text": "Orly: \"check\" {bonuses} ]"}
    args = json.dumps(want)
    good = '[TOOL_CALLS][{"name": "reminder_add", "arguments": ' + args + ', "id": "call00000"}]'
    for text in (good, '[TOOL_CALLS][{"name": "reminder_add", "arguments": ' + args + "}}]",
                 '[TOOL_CALLS][{"name": "reminder_add", "arguments": ' + args + "]",
                 '[TOOL_CALLS][{"name": "reminder_add", "arguments": ' + args + "}}] Done."):
        msg = parse_reply(text)
        assert [c["function"]["name"] for c in msg["tool_calls"]] == ["reminder_add"], text
        assert json.loads(msg["tool_calls"][0]["function"]["arguments"]) == want
        assert msg["content"] == ("Done." if text.endswith("Done.") else None)
    two = '[TOOL_CALLS][{"name": "a", "arguments": {"x": 1}}}, {"name": "b", "arguments": {}}]'
    assert [c["function"]["name"] for c in parse_reply(two)["tool_calls"]] == ["a", "b"]
    cut = '[TOOL_CALLS][{"name": "email_send", "arguments": {"to": "a@x.co.il", "body": "Hi'
    assert not parse_reply(cut).get("tool_calls")            # cut off: never run half a call
    assert not parse_reply(cut + '"').get("tool_calls")
