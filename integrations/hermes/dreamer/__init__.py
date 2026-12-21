"""Dreamer memory provider for Hermes Agent.

Hermes calls on_pre_compress(messages) right before it compresses old messages into a summary.
We send those messages to our model server's /nap, which trains them into the model's LoRA
adapter (NREM + REM, gated) and serves the new adapter from the next reply on. Hermes' own
notes and summary work exactly as without us: this only adds the nap.

Night mode (DREAMER_NIGHT_TURNS > 0): no nap at compression. The plugin keeps what the user
said in the session (on_turn_start) and sleeps once on it when Hermes ends the session
(shutdown), in episodes of that many user turns. That is the 15-day setup: work all day, sleep
at night.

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
        self.night = int(os.environ.get("DREAMER_NIGHT_TURNS", "0") or 0)
        self.said = []
        self.slept = False

    def get_tool_schemas(self) -> list:
        return []

    def on_turn_start(self, turn_number: int, message: str, **kwargs) -> None:
        if self.night and message:
            self.said.append(message)

    def on_pre_compress(self, messages, **kwargs) -> str:
        if self.night:                       # night mode sleeps once, at the end of the day
            return ""
        self._nap({"messages": messages})
        return ""

    def shutdown(self) -> None:
        if self.night and self.said and not self.slept:
            self.slept = True
            self._nap({"messages": [{"role": "user", "content": t} for t in self.said],
                       "episode_turns": self.night})

    def _nap(self, payload: dict) -> None:
        body = json.dumps(payload, default=str).encode()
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


def register(ctx):
    ctx.register_memory_provider(DreamerProvider())
