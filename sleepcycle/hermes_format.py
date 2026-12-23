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


def _args(f: dict):
    a = f.get("arguments", "{}")
    try:
        return json.loads(a or "{}") if isinstance(a, str) else a
    except ValueError:
        return a


def call_text(msg: dict, style: str = "hermes") -> str:
    """An assistant message as the model writes it: its words, then its tool calls."""
    body = _text(msg.get("content")).strip()
    calls = [c.get("function", {}) for c in msg.get("tool_calls") or []]
    if style == "mistral":
        if not calls:
            return body
        return body + "[TOOL_CALLS]" + json.dumps(
            [{"name": f.get("name"), "arguments": _args(f), "id": c.get("id") or _ID0}
             for f, c in zip(calls, msg["tool_calls"])], ensure_ascii=False)
    for f in calls:
        body += "\n<tool_call>\n" + json.dumps({"name": f.get("name"), "arguments": _args(f)}) \
                + "\n</tool_call>"
    return body.strip()


_ID0 = "call00000"          # Mistral wants ids of exactly 9 letters or digits


def to_mistral(messages: list, tools: list = None) -> list:
    """OpenAI-style messages (+ tools) -> messages for backends.MISTRAL_TEMPLATE in Mistral's own
    tool format (the v7 template in the model's repo, read from the v3 run's dump): the tool list
    right before the last user message, calls as [TOOL_CALLS][{name, arguments, id}], results in
    [TOOL_RESULTS]. Pilot v3 showed this model the Hermes 3 format instead, with results posing
    as user turns; it wrote made-up tool results and reported work it had not done. Ids are
    numbered by position, so the same conversation always gives the same prompt."""
    out, sys_parts, ids = [], [], {}
    for m in messages:
        role = m.get("role")
        if role in ("system", "developer"):
            sys_parts.append(_text(m.get("content")))
        elif role == "assistant":
            calls = []
            for c in m.get("tool_calls") or []:
                ids[c.get("id")] = f"call{len(out):03d}{len(calls):02d}"
                calls.append(dict(c, id=ids[c.get("id")]))
            text = call_text(dict(m, tool_calls=calls), "mistral")
            if text:
                out.append({"role": "assistant", "content": text})
        elif role == "tool":
            out.append({"role": "tool", "content": "[TOOL_RESULTS]"
                        + ids.get(m.get("tool_call_id"), _ID0) + "[TOOL_CONTENT]"
                        + _text(m.get("content")) + "[/TOOL_RESULTS]"})
        elif out and out[-1]["role"] == "user":
            out[-1]["content"] += "\n\n" + _text(m.get("content"))
        else:
            out.append({"role": "user", "content": _text(m.get("content"))})
    last = max((i for i, m in enumerate(out) if m["role"] == "user"), default=None)
    if tools and last is not None:
        fs = [t.get("function", t) for t in tools]
        sigs = [{"type": "function", "function": {
            "name": f.get("name"), "description": f.get("description") or "",
            "parameters": f.get("parameters") or {}}} for f in fs]
        out.insert(last, {"role": "tools", "content": "[AVAILABLE_TOOLS]"
                          + json.dumps(sigs, ensure_ascii=False) + "[/AVAILABLE_TOOLS]"})
    if any(sys_parts):
        out.insert(0, {"role": "system", "content": "\n\n".join(p for p in sys_parts if p)})
    return out


def to_prompt(messages: list, tools: list = None, style: str = "hermes") -> list:
    return (to_mistral if style == "mistral" else to_hermes)(messages, tools)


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
            out.append({"role": "assistant", "content": call_text(m)})
        elif role == "tool":
            out.append({"role": "tool", "content": "<tool_response>\n"
                        + _text(m.get("content")) + "\n</tool_response>"})
        else:
            out.append({"role": "user", "content": _text(m.get("content"))})
    if sys_parts:
        out.insert(0, {"role": "system", "content": "\n\n".join(p for p in sys_parts if p)})
    return out


def _closed(text: str) -> tuple:
    """(a call list with its brackets put right, where it ends in `text`). v10, night 2: the agent
    wrote the right call and closed it with one bracket too many ("}}}]") or too few; unread, it
    counted as no call. A closing bracket that closes nothing is left out, a missing one is added.
    A list that never ends (a reply cut off) is not completed: ("", 0)."""
    out, stack, quoted, skip = [], [], False, False
    for i, c in enumerate(text):
        if quoted:
            skip, quoted = (c == "\\" and not skip), (c != '"' or skip)
        elif c == '"':
            quoted = True
        elif c in "[{":
            stack.append("]" if c == "[" else "}")
        elif c in "]}":
            if c not in stack:
                continue
            while stack[-1] != c:
                out.append(stack.pop())
            stack.pop()
            if not stack:
                return "".join(out) + c, i + 1
        out.append(c)
    return "", 0


def _native_calls(text: str) -> tuple:
    """A Mistral-native call, `[TOOL_CALLS][{"name": ..., "arguments": {...}}, ...]`, which a
    Mistral agent may emit out of habit: (call objects, text without it)."""
    i = text.find("[TOOL_CALLS]")
    if i < 0:
        return [], text
    # A slip seen after a night (v10): the marker twice and the list's "[" missing, around calls that
    # are otherwise right. Read as the list it is, for every agent.
    rest = re.sub(r"^(?:\s*\[TOOL_CALLS\])+", "", text[i:]).lstrip()
    for whole in (["[" + rest] if rest.startswith("{") else []) + [rest]:
        try:
            obj, end = json.JSONDecoder().raw_decode(whole)
            break
        except ValueError:
            continue
    else:
        whole, end = _closed(rest)
        try:
            obj = json.loads(whole)
        except ValueError:
            return [], text
        whole = whole + rest[end:]
        end = len(whole) - len(rest[end:])
    objs = obj if isinstance(obj, list) else [obj]
    return [o for o in objs if isinstance(o, dict)], (text[:i] + whole[end:]).strip()


def parse_reply(text: str) -> dict:
    """Model text -> OpenAI assistant message (content + tool_calls). Reads Hermes 3
    <tool_call> tags and a Mistral-native [TOOL_CALLS] list."""
    calls = []
    objs = []
    for raw in _CALL.findall(text or ""):
        try:
            objs.append(json.loads(raw))
        except ValueError:
            continue
    native, text = _native_calls(text or "")
    for obj in objs + native:
        if not isinstance(obj, dict) or "name" not in obj:
            continue
        args = obj.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                pass
        calls.append({"id": "call_" + uuid.uuid4().hex[:12], "type": "function",
                      "function": {"name": obj["name"], "arguments": json.dumps(args)}})
    content = _CALL.sub("", text or "").replace("[TOOL_CALLS]", "").strip()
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
