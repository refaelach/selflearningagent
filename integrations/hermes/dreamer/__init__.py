"""Dreamer memory provider for Hermes Agent.

Hermes calls on_pre_compress(messages) right before it compresses old messages into a summary.
We send those messages to our model server's /nap, which trains them into the model's LoRA
adapter (NREM + REM, gated) and serves the new adapter from the next reply on. Hermes' own
notes and summary work exactly as without us: this only adds the nap.

Server address: DREAMER_URL (default http://127.0.0.1:8765).
"""
import json
import os
import urllib.request

from agent.memory_provider import MemoryProvider


class DreamerProvider(MemoryProvider):
    @property
    def name(self) -> str:
        return "dreamer"

    def is_available(self) -> bool:
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        self.url = os.environ.get("DREAMER_URL", "http://127.0.0.1:8765").rstrip("/")
        self.log = os.environ.get("DREAMER_LOG", "")

    def get_tool_schemas(self) -> list:
        return []

    def on_pre_compress(self, messages, **kwargs) -> str:
        body = json.dumps({"messages": messages}, default=str).encode()
        req = urllib.request.Request(self.url + "/nap", body, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=None) as r:
                out = json.loads(r.read())
        except Exception as e:  # a failed nap must not break the agent
            detail = ""
            if hasattr(e, "read"):  # HTTPError: keep the server's own message
                try:
                    detail = e.read().decode(errors="replace")[:2000]
                except Exception:
                    pass
            out = {"slept": False, "error": f"{type(e).__name__}: {e}", "detail": detail}
        if self.log:
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(out) + "\n")
        return ""


def register(ctx):
    ctx.register_memory_provider(DreamerProvider())
