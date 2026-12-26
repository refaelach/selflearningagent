"""The employees at work: one Hermes process each, with its own folder and key, behind its own walls (portal/walls.py). Started by the
first message, stopped after a while without one. Nothing here is shared between two employees. An employee can write anything in its
own folder, so what we read or write there goes through `Folder`, which never follows a link out of it.
Without a computer (on a developer's machine) there are no walls, and Hermes is an ordinary process."""
import http.client
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path

from portal import hire, howto, site
from portal.folder import Folder
from portal.folders import Folders
from portal.settings import Settings
from portal.walls import Walls

LAUNCH = Path(__file__).with_name("hermes_launch.py")
SEP = "\n§\n"                      # how Hermes separates the entries of its notebook
# Hermes gets these from the portal's environment and nothing else.
PASS = ("PATH", "LANG", "LC_ALL", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "HTTPS_PROXY", "NO_PROXY",
        "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI", "AWS_CONTAINER_AUTHORIZATION_TOKEN", "AWS_ENDPOINT_URL",
        "ANTHROPIC_BEDROCK_BASE_URL")


class DeskError(RuntimeError):
    """Carries a sentence a customer can read."""


def computers_off(label: str) -> None:
    """Hermes takes its container away when it stops; this is for when it could not."""
    try:
        ids = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={label}"], capture_output=True, text=True, timeout=20)
        if ids.stdout.split():
            subprocess.run(["docker", "rm", "-f", *ids.stdout.split()], capture_output=True, timeout=40)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"computers: {e!r}", flush=True)


def computer_works(settings, eid: str, account: str) -> bool:
    """Starts the computer a new employee is going to get, the way Hermes will, and opens its folders on it."""
    c = hire.computer(settings, eid, account)
    open_ = [x for v in c["docker_volumes"] for s, _, t in [v.rpartition(":")] for x in ("--mount", f"type=bind,source={s},target={t}")]
    try:
        got = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
             "--user", f"{os.getuid()}:{os.getgid()}", "--cpus", str(c["container_cpu"]), "--memory", f"{c['container_memory']}m",
             *c["docker_extra_args"], *open_, "-w", c["cwd"], c["docker_image"],
             "python3", "-c", "import os, docx, openpyxl, xlsxwriter; os.listdir('.')"],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"computer of {eid}: {e!r}", flush=True)
        return False
    if got.returncode:
        print(f"computer of {eid}: {got.stderr[-400:]}", flush=True)
    return not got.returncode


class Desk:
    """One employee's Hermes."""

    def __init__(self, home: Path, settings: Settings, google=None):
        self.home, self.settings, self.key, self.google = home, settings, secrets.token_urlsafe(32), google
        self.process, self.port, self.used, self.lock, self.opened = None, 0, time.time(), threading.RLock(), None
        self.files, self.walls = Folder(home), Walls(home, settings) if settings.computer else None

    def write(self, e: dict) -> None:
        for d in ("work", "memories", "tmp", "skills"):
            self.files.dir(d)
        os.chmod(self.home, 0o700)
        if self.settings.computer:
            Folders(None, self.settings.data).make(e)
        for path, text in hire.files(e, self.settings, str(self.home / "work")).items():
            self.files.put(path, text)
            if path == "config.yaml":
                self.note_computer(text)
        have = {s["id"] for s in e.get("skills", [])} | ({site.SKILL} if (e.get("website") or {}).get("topics") else set())
        for old in Folder(self.home / "skills").dirs():
            if old not in have and (old.startswith("how-") or howto.MARKED in self.files.read(f"skills/{old}/SKILL.md")):
                shutil.rmtree(self.home / "skills" / old, ignore_errors=True)
        if not os.path.lexists(self.home / "memories" / "USER.md"):
            self.files.put("memories/USER.md", SEP.join(e["profile"].get("boss", [])))

    def reopen(self, e: dict) -> None:
        """Does its computer open other folders than it may now? Then off: its next start opens the right ones, and the conversation goes on."""
        new = hire.files(e, self.settings, str(self.home / "work"))["config.yaml"]
        if self.running() and self.opened != json.loads(new)["terminal"].get("docker_volumes"):
            self.stop()
        if (self.home / "config.yaml").exists() and self.files.read("config.yaml") != new:
            if self.settings.computer:
                Folders(None, self.settings.data).make(e)
            self.files.put("config.yaml", new)
        self.note_computer(new)

    def note_computer(self, config: str) -> None:
        """What its computer opens is kept where the employee can't write: Hermes's own settings are in its home."""
        if self.walls:
            Folder(self.walls.at).put("computer.json", json.dumps(json.loads(config)["terminal"]))

    def outdated(self, e: dict) -> bool:
        """Would this version write this employee other instructions than the ones it has?"""
        new = hire.files(e, self.settings, str(self.home / "work"))
        return any(self.files.read(f) != new[f] for f in new if f.endswith((".md", ".py")))

    def notebook(self) -> list:
        out = []
        for name in ("MEMORY.md", "USER.md"):
            out += [t.strip() for t in self.files.read(f"memories/{name}").split(SEP) if t.strip()]
        return out

    def forget(self, lines: list) -> dict:
        """Take these lines out of the notebook; -> the files as they were, for undo."""
        before = {}
        for name in ("MEMORY.md", "USER.md"):
            if (self.home / "memories" / name).exists():
                before[name] = self.files.read(f"memories/{name}")
                left = [t for t in before[name].split(SEP) if t.strip() and t.strip() not in lines]
                self.files.put(f"memories/{name}", SEP.join(left))
        return before

    def remember(self, before: dict) -> None:
        """Undo of `forget`: the old lines come back, and anything written since stays."""
        for name, text in before.items():
            now = self.files.read(f"memories/{name}").split(SEP)
            old = [t for t in text.split(SEP) if t.strip()]
            self.files.put(f"memories/{name}", SEP.join(old + [t for t in now if t.strip() and t not in old]))

    # ---- the process ----

    def env(self) -> dict:
        return {**{v: os.environ[v] for v in PASS if v in os.environ}, "HOME": str(self.home),
                "HERMES_HOME": str(self.home), "AWS_REGION": self.settings.region, "PYTHONDONTWRITEBYTECODE": "1",
                "HERMES_DISABLE_LAZY_INSTALLS": "1",      # or it downloads plugins into every home by itself
                "API_SERVER_ENABLED": "true", "API_SERVER_HOST": "127.0.0.1", "API_SERVER_PORT": str(self.port),
                "API_SERVER_KEY": self.key,
                "TMPDIR": str(self.home / "tmp"),
                **({"PORTAL_GATE": str(self.google.open_gate()), "PORTAL_GATE_KEY": self.google.key_for(self.home.name)}
                   if self.google else {})}

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, wait: float = 90) -> None:
        with self.lock:
            if self.running():
                return
            if self.settings.missing():
                raise DeskError(self.settings.missing())
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.port = s.getsockname()[1]
            command, env, at = [self.settings.hermes_python, str(LAUNCH), "run"], self.env(), self.home
            if self.walls:
                terminal = json.loads(Folder(self.walls.at).read("computer.json") or "{}")
                if not terminal:
                    raise DeskError("The employee could not start. The reason is in its log.")        # it was never written
                self.opened, at = terminal["docker_volumes"], self.walls.at
                self.walls.open(int(env.get("PORTAL_GATE", 0)), terminal)
                command, env = self.walls.command(env, int(env.get("PORTAL_GATE", 0)))
            with open(at / "hermes.log", "ab") as log:
                self.process = subprocess.Popen(command, env=env, cwd=at if self.walls else self.home / "work",
                                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            end = time.time() + wait
            while time.time() < end and self.running():
                try:
                    if self.call("GET", "/health", timeout=2)[0] == 200:
                        return
                except OSError:
                    time.sleep(0.25)
            self.stop()
            raise DeskError("The employee could not start. The reason is in its log.")

    def stop(self) -> None:
        with self.lock:
            p, self.process = self.process, None
            if p is None:
                return
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(25)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait(5)
            if self.settings.computer:
                computers_off(f"portal={self.home.name}")
                self.walls.close()

    def _open(self, method: str, path: str, body, timeout: float):
        c = self.walls.line(timeout) if self.walls else http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        c.request(method, path, None if body is None else json.dumps(body),
                  {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        return c, c.getresponse()

    def call(self, method: str, path: str, body=None, timeout: float = 30) -> tuple:
        c, r = self._open(method, path, body, timeout)
        try:
            return r.status, r.read().decode("utf-8", "replace")
        finally:
            c.close()

    # ---- one message ----

    def chat(self, session: str, text: str, before: str = "", timeout: float = 900):
        """Yields ("text", part), ("doing", tool) and at the end ("done", {text, usage}). Hermes says
        when it is alive every few seconds, so `timeout` is silence, not length. before: what goes in front of the
        first message of a new session."""
        self.start()
        self.used = time.time()
        status, answer = self.call("POST", "/api/sessions", {"id": session})
        if status not in (201, 409):              # 409: today's session is already there
            raise DeskError("The employee could not open the conversation.")
        c, r = self._open("POST", f"/api/sessions/{session}/chat/stream", {"message": before * (status == 201) + text}, timeout)
        try:
            if r.status != 200:
                raise DeskError("The employee is busy. Try again in a moment.")
            name, final, usage, failed = "", None, {}, ""
            for raw in r:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    d = json.loads(line[6:])
                    if name == "assistant.delta":
                        yield "text", d.get("delta", "")
                    elif name == "tool.started":
                        yield "doing", d.get("tool_name") or ""
                    elif name == "assistant.completed":
                        final = d.get("content") or ""
                    elif name.startswith("run.") and "usage" in d:
                        usage, failed = d["usage"] or {}, "" if name == "run.completed" else name
                    elif name == "error":
                        failed = "error"
            if failed or not final:
                raise DeskError("The model did not answer. Try again in a moment.")
            yield "done", {"text": final, "usage": usage}
        except (OSError, http.client.HTTPException) as e:
            raise DeskError("The connection to the employee was lost. Try again.") from e
        finally:
            c.close()
            self.used = time.time()


class Building:
    """All the desks."""
    google = None                  # the gate to people's Google accounts; the office puts it here
    aside = staticmethod(lambda eid: None)      # is it talking with somebody who doesn't manage it? Then (who, what is open on its computer). The office says so

    def __init__(self, settings: Settings, settings_of=None):
        self.settings, self.desks, self.lock = settings, {}, threading.Lock()
        self.settings_of = settings_of or (lambda eid: settings)

    def computer_works(self, eid: str, account: str) -> bool:
        return computer_works(self.settings, eid, account)

    def desk(self, eid: str) -> Desk:
        with self.lock:
            if eid not in self.desks:
                d = self.desks[eid] = Desk(self.settings.data / "employees" / eid, self.settings_of(eid), self.google)
                if d.walls:
                    d.walls.aside = lambda: self.aside(eid)
            return self.desks[eid]

    def close_desk(self, eid: str) -> None:
        d = self.desk(eid)
        d.stop()
        if d.walls:
            d.walls.gone()
        shutil.rmtree(d.home, ignore_errors=True)
        with self.lock:
            self.desks.pop(eid, None)

    def new_model(self, eid: str) -> Desk:
        """Off, and its next start is on the model its company has now."""
        d = self.desk(eid)
        d.stop()
        d.settings = self.settings_of(eid)
        if d.walls:
            d.walls.settings = d.settings
        return d

    def stop_idle(self, busy=lambda eid: False) -> None:
        """Off: who has been idle for long, and the longest idle when more are on than the machine can hold."""
        on = sorted(((d.used, eid, d) for eid, d in list(self.desks.items()) if d.running()), key=lambda x: x[:2])
        over = len(on) - self.settings.most_awake
        for used, eid, d in on:
            if not busy(eid) and (over > 0 or time.time() - used > self.settings.idle_minutes * 60):
                d.stop()
                over -= 1

    def stop(self) -> None:
        threads = [threading.Thread(target=d.stop) for d in list(self.desks.values())]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    def scan(self, texts: list) -> list:
        """Positions of the lines that would make Hermes refuse the whole handbook."""
        if not texts:
            return []
        if self.settings.missing():
            raise DeskError(self.settings.missing())
        r = subprocess.run([self.settings.hermes_python, str(LAUNCH), "scan"], input=json.dumps(texts),
                           capture_output=True, text=True, timeout=60, cwd=self.settings.data,
                           env={"PATH": os.environ.get("PATH", ""), "HERMES_HOME": str(self.settings.data / "scan"),
                                "HOME": str(self.settings.data)})
        if r.returncode:
            raise DeskError("The handbook could not be checked.")
        return json.loads(r.stdout.strip().splitlines()[-1])
