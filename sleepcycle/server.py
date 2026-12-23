"""A small OpenAI-compatible server over our model, so Hermes Agent can drive it.

  POST /v1/chat/completions   Hermes talks to this (plain or one-chunk SSE; Hermes 3 tool calls)
  GET  /v1/models
  POST /nap      {"messages": [...]}   the dreamer plugin calls this before Hermes compresses
  POST /reset    back to the base model, forget naps (between agents)
  POST /freeze   {"on": true}   ignore naps (during the exam)
  GET  /state

One lock serializes generation and naps, so a nap finishes before the next reply. Every chat
request is logged to <work_dir>/requests.jsonl (tokens in/out, finish reason, adapter, time).
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .agent import Sleeper
from .hermes_format import parse_reply, to_prompt, transcript

MODEL_NAME = "local-agent"


class Brain:
    """The served model: base + the dreamer's latest adapter."""

    # Hermes asks for up to ~3.3k tokens for a compression summary and retries a reply cut at the
    # cap only when it is told so (finish_reason "length"); 512 silently cut summaries.
    def __init__(self, trainer, cfg, work_dir: str, max_new_tokens: int = 2048):
        self.trainer, self.cfg, self.work_dir = trainer, cfg, work_dir
        self.max_new_tokens = max_new_tokens
        self.lock = threading.Lock()
        self.frozen = False
        self.resets = 0
        self.last_system, self.last_tools = "", None
        # night_inputs(messages) -> (text, tool examples): how a whole session the dreamer plugin
        # hands over at its end becomes the night's input. Set by the runner; None: plain text.
        self.night_inputs = None
        self.tools_seen = {}
        self.full = ("", [])               # the latest whole system prompt, with all its tools
        self.sleeper = Sleeper(trainer, cfg, f"{work_dir}/run{self.resets}")

    def reset(self, cfg=None, longterm: bool = False):
        """Back to the base model. cfg: sleep settings for the next naps (e.g. no dreaming).
        longterm: keep a long-term fact store from night to night (multi-day runs)."""
        with self.lock:
            self.resets += 1
            self.sleeper = Sleeper(self.trainer, cfg or self.cfg,
                                   f"{self.work_dir}/run{self.resets}",
                                   memory=[] if longterm else None)
            self.frozen = False
        return self.sleeper

    def use(self, sleeper):
        """Serve another agent's sleeper (its adapter, replay and memory); returns the old one.
        Lets two agents live their days in turn on one loaded model."""
        with self.lock:
            old, self.sleeper, self.frozen = self.sleeper, sleeper, False
        return old

    def gen(self):
        return self.trainer.generator_with(self.sleeper.adapter)

    def chat(self, body: dict) -> dict:
        sys_msg = next((m for m in body.get("messages", []) if m.get("role") == "system"), None)
        if sys_msg is not None:            # what the agent was shown: tool practice reuses it
            self.last_system, self.last_tools = sys_msg.get("content"), body.get("tools")
            for t in body.get("tools") or []:   # every tool the agent was shown, by name
                name = (t.get("function") or {}).get("name") or t.get("name")
                if name:
                    self.tools_seen[name] = t
            if len(body.get("tools") or []) >= len(self.full[1]):     # not a side task's short list
                self.full = (sys_msg.get("content"), body.get("tools") or [])
        msgs = to_prompt(body.get("messages", []), body.get("tools"),
                         getattr(self.cfg, "tool_format", "hermes"))
        max_new = min(int(body.get("max_tokens") or self.max_new_tokens), self.max_new_tokens)
        t0 = time.time()
        with self.lock:
            adapter = self.sleeper.adapter
            text, n_in, n_out = self.gen().complete(msgs, max_new_tokens=max_new,
                                                    temperature=float(body.get("temperature") or 0))
        msg = parse_reply(text)
        finish = finish_reason(msg, n_out, max_new)
        row = {"t": round(t0, 1), "secs": round(time.time() - t0, 1), "in": n_in,
               "out": n_out, "max": max_new, "asked": body.get("max_tokens"),
               "finish": finish, "adapter": adapter}
        if n_out > 700:                     # longer than any honest reply so far: keep a look at it
            row["text"] = text[:300] + " ... " + text[-300:]
        self._log(row)
        return {"id": f"chatcmpl-{int(time.time() * 1000)}", "object": "chat.completion",
                "created": int(time.time()), "model": body.get("model", MODEL_NAME),
                "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                "usage": {"prompt_tokens": n_in, "completion_tokens": n_out,
                          "total_tokens": n_in + n_out}}

    def _log(self, row: dict):
        os.makedirs(self.work_dir, exist_ok=True)
        with open(os.path.join(self.work_dir, "requests.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def nap(self, messages: list, episode_turns: int = 0, text=None,
            tool_examples: list = None, behavior_probes: list = None) -> dict:
        """episode_turns > 0: cut the messages into episodes of that many user turns. A long day
        as one episode is too much for the judge to read (a 96-turn day gave 0 real dreams)."""
        if text is not None:               # the caller built the night's text itself
            pass
        elif episode_turns <= 0:
            text = transcript(messages)
        else:
            text = [transcript(c) for c in episodes_of(messages, episode_turns)]
            text = [t for t in text if t] or ""
        if self.frozen or not text:
            return {"slept": False, "skipped": "frozen" if self.frozen else "empty"}
        with self.lock:
            return self.sleeper.nap(text, n_turns=sum(m.get("role") == "user" for m in messages),
                                    tool_examples=tool_examples,
                                    behavior_probes=behavior_probes)

    def state(self) -> dict:
        return {"adapter": self.sleeper.adapter, "naps": self.sleeper.naps, "frozen": self.frozen}


def finish_reason(msg: dict, n_out: int, max_new: int) -> str:
    """OpenAI finish reason. "length" when the reply hit the cap, so Hermes can retry or drop a
    cut summary instead of taking it as complete."""
    if msg.get("tool_calls"):
        return "tool_calls"
    return "length" if n_out >= max_new else "stop"


def episodes_of(messages: list, turns: int) -> list:
    """Split a message list into chunks that each start at a user message and hold `turns` of them."""
    chunks, cur, n = [], [], 0
    for m in messages:
        if m.get("role") == "user":
            if n == turns:
                chunks.append(cur)
                cur, n = [], 0
            n += 1
        cur.append(m)
    if cur:
        chunks.append(cur)
    return chunks


def make_handler(brain: Brain):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, obj: dict):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _stream(self, out: dict):
            """The whole reply as one SSE chunk, then the finish chunk and [DONE]."""
            msg, base = out["choices"][0]["message"], {k: out[k] for k in ("id", "created", "model")}
            delta = {"role": "assistant", "content": msg.get("content") or ""}
            if msg.get("tool_calls"):
                delta["tool_calls"] = [dict(c, index=i) for i, c in enumerate(msg["tool_calls"])]
            chunks = [dict(base, object="chat.completion.chunk",
                           choices=[{"index": 0, "delta": delta, "finish_reason": None}]),
                      dict(base, object="chat.completion.chunk", usage=out["usage"],
                           choices=[{"index": 0, "delta": {},
                                     "finish_reason": out["choices"][0]["finish_reason"]}])]
            data = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            raw = data.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            if self.path.rstrip("/").endswith("/models"):
                return self._send(200, {"object": "list", "data": [
                    {"id": MODEL_NAME, "object": "model", "owned_by": "local"}]})
            if self.path == "/state":
                return self._send(200, brain.state())
            self._send(404, {"error": "not found"})

        def do_POST(self):
            try:
                body = self._body()
                if self.path.endswith("/chat/completions"):
                    out = brain.chat(body)
                    return self._stream(out) if body.get("stream") else self._send(200, out)
                if self.path == "/nap":
                    if body.get("session") and brain.night_inputs:
                        text, tex, *more = brain.night_inputs(body.get("messages", []))
                        return self._send(200, brain.nap(body.get("messages", []), text=text,
                                                         tool_examples=tex,
                                                         behavior_probes=more[0] if more else None))
                    return self._send(200, brain.nap(body.get("messages", []),
                                                     int(body.get("episode_turns") or 0)))
                if self.path == "/reset":
                    brain.reset()
                    return self._send(200, brain.state())
                if self.path == "/freeze":
                    brain.frozen = bool(body.get("on", True))
                    return self._send(200, brain.state())
                self._send(404, {"error": "not found"})
            except Exception as e:  # report, don't kill the server
                import traceback
                traceback.print_exc()
                try:
                    self._send(500, {"error": {"message": f"{type(e).__name__}: {e}"}})
                except OSError:  # client already gone
                    pass
    return H


def serve(brain: Brain, port: int = 8765) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(brain))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
