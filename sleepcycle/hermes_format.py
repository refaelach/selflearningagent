"""OpenAI chat messages <-> Hermes 3 function-calling format. Pure, no torch.

Hermes 3 reads tool signatures inside <tools></tools> in the system prompt, answers with
<tool_call>{"name": ..., "arguments": {...}}</tool_call>, and reads results from a `tool`
turn wrapped in <tool_response></tool_response>.
"""
import json
import re
import uuid

TOOLS_PREAMBLE = (
    "You are a function calling AI model. You are provided with function signatures within "
    "<tools></tools> XML tags. You may call one or more functions to assist with the user query. "
    "Don't make assumptions about what values to plug into functions. Here are the available "
    "tools: <tools>{tools}</tools> For each function call return a json object with function "
    "name and arguments within <tool_call></tool_call> XML tags as follows:\n"
    "<tool_call>\n{{\"name\": <function-name>, \"arguments\": <args-dict>}}\n</tool_call>")

_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def _text(content) -> str:
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def to_hermes(messages: list, tools: list = None) -> list:
    """OpenAI-style messages (+ tools) -> plain role/content messages for the chat template."""
    out, sys_parts = [], []
    if tools:
        sigs = " ".join(json.dumps(t.get("function", t)) for t in tools)
        sys_parts.append(TOOLS_PREAMBLE.format(tools=sigs))
    for m in messages:
        role = m.get("role")
        if role in ("system", "developer"):
            sys_parts.insert(0, _text(m.get("content")))
        elif role == "assistant":
            body = _text(m.get("content"))
            for c in m.get("tool_calls") or []:
                f = c.get("function", {})
                args = f.get("arguments", "{}")
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                except ValueError:
                    pass
                body += "\n<tool_call>\n" + json.dumps({"name": f.get("name"), "arguments": args}) \
                        + "\n</tool_call>"
            out.append({"role": "assistant", "content": body.strip()})
        elif role == "tool":
            out.append({"role": "tool", "content": "<tool_response>\n"
                        + _text(m.get("content")) + "\n</tool_response>"})
        else:
            out.append({"role": "user", "content": _text(m.get("content"))})
    if sys_parts:
        out.insert(0, {"role": "system", "content": "\n\n".join(p for p in sys_parts if p)})
    return out


def parse_reply(text: str) -> dict:
    """Model text -> OpenAI assistant message (content + tool_calls)."""
    calls = []
    for raw in _CALL.findall(text or ""):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict) or "name" not in obj:
            continue
        calls.append({"id": "call_" + uuid.uuid4().hex[:12], "type": "function",
                      "function": {"name": obj["name"],
                                   "arguments": json.dumps(obj.get("arguments", {}))}})
    content = _CALL.sub("", text or "").strip()
    msg = {"role": "assistant", "content": content or None}
    if calls:
        msg["tool_calls"] = calls
    return msg


def transcript(messages: list) -> str:
    """The user/assistant text of a message list, for a nap. Tool plumbing is left out."""
    lines = []
    for m in messages:
        role, text = m.get("role"), _text(m.get("content")).strip()
        if role in ("user", "assistant") and text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines)
