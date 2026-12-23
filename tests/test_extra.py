"""The extra test after the week: which home runs on which adapter, and that nothing is overwritten."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "experiments", "tooluse"))
import extra  # noqa: E402


class _Brain:
    frozen, sleeper, full = False, None, ("s", [{}])

    def use(self, s):
        self.sleeper, self.frozen = s, False


def test_the_two_mixes_swap_notes_and_training(tmp_path, monkeypatch):
    brain, seen = _Brain(), []
    monkeypatch.setattr(extra, "reread", lambda *a, **k: [])

    def run_exam(out, arm, day, home, office, port, ed):
        assert brain.frozen
        seen.append((os.path.basename(ed), arm, home, office, brain.sleeper))

    grade = lambda day, ed: {"correct": 1, "total": 2, "by_process": {}, "rows": []}
    two = {"hermes": "H", "dreamer": "D"}
    args = (str(tmp_path), 5, brain, {"hermes": "plain", "dreamer": "trained"}, two, two, 1,
            run_exam, grade)
    assert set(extra.run(*args)) == {"notes_only", "training_only"}
    assert seen == [("extra_notes_only_day05", "dreamer", "D", "D", "plain"),
                    ("extra_training_only_day05", "hermes", "H", "H", "trained")]
    extra.run(*args)                       # after a restart: what is there stays
    assert len(seen) == 2


def test_the_dreamers_notes_on_its_other_trainings(tmp_path, monkeypatch):
    import types
    brain, seen = _Brain(), []
    monkeypatch.setattr(extra, "reread", lambda *a, **k: [])
    there = tmp_path / "naps" / "dreamer" / "nap2" / "adapter"
    there.mkdir(parents=True)
    (there / "adapter_model.safetensors").write_text("x")
    own = types.SimpleNamespace(adapter="kept")
    two = {"hermes": "H", "dreamer": "D"}
    res = extra.run(str(tmp_path), 5, brain, {"hermes": "plain", "dreamer": own}, two, two, 1,
                    lambda *a: seen.append((a[1], brain.sleeper)),
                    lambda day, ed: {"correct": 1, "total": 2, "by_process": {}, "rows": []})
    assert set(res) == {"notes_only", "training_only", "night3"}      # the other is not on disk
    assert seen[-1][0] == "dreamer" and seen[-1][1].adapter == str(there) and own.adapter == "kept"


def test_finds_memory_calls_without_a_target():
    call = lambda name, **a: {"role": "assistant", "tool_calls": [
        {"function": {"name": name, "arguments": json.dumps(a)}}]}
    h = [{"role": "user", "content": "x"}, call("memory", action="add", content="c"),
         call("memory", action="add", target="memory", content="c"), call("email_send", to="a")]
    assert extra.failed_saves(h) == [1]


def test_sees_a_field_written_beside_the_arguments():
    t = '[TOOL_CALLS][{"name": "memory", "arguments": {"action": "add"}, "target": "memory"}]'
    assert extra.dropped(t) == [{"name": "memory", "beside": ["target"], "arguments": ["action"]}]
    assert extra.dropped("hello") == []
