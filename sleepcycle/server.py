"""A small OpenAI-compatible server over our model, so Hermes Agent can drive it.

  POST /v1/chat/completions   Hermes talks to this (plain or one-chunk SSE; Hermes 3 tool calls)
  GET  /v1/models
  POST /nap      {"messages": [...]}   the dreamer plugin calls this before Hermes compresses
  POST /reset    back to the base model, forget naps (between agents)
  POST /freeze   {"on": true}   ignore naps (during the exam)
  GET  /state

One lock serializes generation and naps, so a nap finishes before the next reply.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .agent import Sleeper
from .hermes_format import parse_reply, to_hermes, transcript

MODEL_NAME = "local-agent"


class Brain:
    """The served model: base + the dreamer's latest adapter."""

    def __init__(self, trainer, cfg, work_dir: str, max_new_tokens: int = 512):
        self.trainer, self.cfg, self.work_dir = trainer, cfg, work_dir
        self.max_new_tokens = max_new_tokens
        self.lock = threading.Lock()
        self.frozen = False
        self.resets = 0
        self.sleeper = Sleeper(trainer, cfg, f"{work_dir}/run{self.resets}")

    def reset(self):
        with self.lock:
            self.resets += 1
            self.sleeper = Sleeper(self.trainer, self.cfg, f"{self.work_dir}/run{self.resets}")
            self.frozen = False

    def gen(self):
        return self.trainer.generator_with(self.sleeper.adapter)

    def chat(self, body: dict) -> dict:
        msgs = to_hermes(body.get("messages", []), body.get("tools"))
        max_new = min(int(body.get("max_tokens") or self.max_new_tokens), self.max_new_tokens)
        with self.lock:
            text, n_in, n_out = self.gen().complete(msgs, max_new_tokens=max_new,
                                                    temperature=float(body.get("temperature") or 0))
        msg = parse_reply(text)
        return {"id": f"chatcmpl-{int(time.time() * 1000)}", "object": "chat.completion",
                "created": int(time.time()), "model": body.get("model", MODEL_NAME),
                "choices": [{"index": 0, "message": msg,
                             "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                "usage": {"prompt_tokens": n_in, "completion_tokens": n_out,
                          "total_tokens": n_in + n_out}}

    def nap(self, messages: list, episode_turns: int = 0) -> dict:
        """episode_turns > 0: cut the messages into episodes of that many user turns. A long day
        as one episode is too much for the judge to read (a 96-turn day gave 0 real dreams)."""
        text = transcript(messages)
        if episode_turns > 0:
            text = [transcript(c) for c in episodes_of(messages, episode_turns)]
            text = [t for t in text if t] or ""
        if self.frozen or not text:
            return {"slept": False, "skipped": "frozen" if self.frozen else "empty"}
        with self.lock:
            return self.sleeper.nap(text, n_turns=sum(m.get("role") == "user" for m in messages))

    def state(self) -> dict:
        return {"adapter": self.sleeper.adapter, "naps": self.sleeper.naps, "frozen": self.frozen}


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
