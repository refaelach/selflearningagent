"""Messages the harness writes itself are neither requests nor things the day told the agent."""
import json

from test_tooluse import _office_tools
from sleepcycle import toolpractice


def test_a_message_the_harness_wrote_is_no_request():
    import office
    go = {"role": "user", "content": "[System: Continue now. Execute the required tool calls.]"}
    call = lambda i, name: {"role": "assistant", "content": "Next.", "tool_calls": [{  # noqa: E731
        "id": i, "type": "function", "function": {"name": name, "arguments": "{}"}}]}
    ok = lambda i: {"role": "tool", "tool_call_id": i, "content": '{"status": "ok"}'}  # noqa: E731
    day = [{"role": "user", "content": "do the inbox"}, call("a", "email_inbox"), ok("a"),
           {"role": "assistant", "content": "Next I will do the rest."}, go,
           call("b", "email_inbox"), ok("b"), {"role": "assistant", "content": "Done."}]
    ex = toolpractice.examples(day, "S", _office_tools())
    assert [e["prompt"] for e in ex] == ["do the inbox"] * 2
    assert "Continue now" not in json.dumps(ex) and len(toolpractice.tasks_of(day)) == 1
    assert len(toolpractice.probes(day, "S", _office_tools())) == 1
    assert len(toolpractice.finished(day, "S", _office_tools())) == 1
    assert not any("Continue now" in l for l in office.world_lines(day))
    assert not toolpractice.from_harness({"role": "user", "content": "[System: x] pls call Eli"})
