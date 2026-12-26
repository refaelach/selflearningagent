"""Everything the portal is told from outside, read once from the environment."""
import os
from dataclasses import dataclass, replace
from pathlib import Path

from sleepcycle.config import EMPLOYEE_MODEL

BANNED = ("deepseek", "qwen", "kimi", "moonshot", "glm", "zhipu", "minimax")   # owner's standing rule


@dataclass(frozen=True)
class Settings:
    data: Path                      # the database and every employee's own folder
    model: str = EMPLOYEE_MODEL
    region: str = "us-east-1"
    hermes_python: str = ""         # the Python that Hermes is installed in
    invite: str = ""                # signing up needs this word when it is set
    staff_key: str = ""             # opens /staff (nights, tests, undo) for us; without it /staff is off
    idle_minutes: int = 20          # an employee nobody talks to is switched off (it wakes on a message)
    most_awake: int = 6             # employees switched on at once: each takes about 450 MB of memory
    computer: str = ""              # the Docker image employees work on (deploy/computer); without it, no computer
    browser: str = ""               # the Docker image of the browser they use (deploy/browser); without it, no browser
    key: str = ""                   # locks the keys to people's Google accounts; without it, no Google
    google_setup: str = ""          # the word in our own one-time link (/#/google-app/<word>) for the product's Google app
    site: str = ""                  # https://… of the site itself, for a link in a WhatsApp message
    night_hour: int = 2             # local hour at which employees sleep
    secure_cookie: bool = True      # False only on 127.0.0.1

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ
        return cls(data=Path(e.get("PORTAL_DATA", "runs/portal")).resolve(),
                   model=e.get("PORTAL_MODEL", EMPLOYEE_MODEL), region=e.get("AWS_REGION", "us-east-1"),
                   hermes_python=e.get("HERMES_PYTHON", ""), invite=e.get("PORTAL_INVITE", ""),
                   staff_key=e.get("PORTAL_STAFF_KEY", ""),
                   idle_minutes=int(e.get("PORTAL_IDLE_MINUTES", "20")),
                   most_awake=int(e.get("PORTAL_MOST_AWAKE", "6")),
                   computer=e.get("PORTAL_COMPUTER", ""),
                   browser=e.get("PORTAL_BROWSER", ""), key=e.get("PORTAL_KEY", ""), google_setup=e.get("PORTAL_GOOGLE_SETUP", ""), site=e.get("PORTAL_SITE", "").rstrip("/"),
                   night_hour=int(e.get("PORTAL_NIGHT_HOUR", "2")),
                   secure_cookie=e.get("PORTAL_INSECURE_COOKIE", "") != "1")

    def __post_init__(self):
        if any(b in self.model.lower() for b in BANNED):
            raise ValueError("this model is not allowed in any role")

    def on(self, model: str) -> "Settings":
        """The same settings with another model; "" = no change."""
        return replace(self, model=model) if model else self

    @property
    def claude(self) -> bool:
        return not self.model.startswith("openai.")

    @property
    def model_id(self) -> str:
        """The id Amazon Bedrock knows it by. Claude: the worldwide endpoint, 10% cheaper than a regional one."""
        return self.model if not self.claude or "anthropic." in self.model else f"global.anthropic.{self.model}"

    @property
    def window(self) -> int:
        """How much the model can read at once, in tokens."""
        return 1_000_000 if self.claude else 128_000

    def missing(self) -> str:
        """What still has to be set before an employee can work, in plain words; "" = nothing."""
        if not self.model:
            return "No model has been chosen yet."
        if not self.hermes_python:
            return "Hermes is not installed on this machine (HERMES_PYTHON is not set)."
        return ""
