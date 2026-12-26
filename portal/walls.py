"""The walls around one employee. Its Hermes runs in a container of its own: no network at all, no Docker, none of our keys, and of
this server's disk only its own home. What it needs from outside goes through three doors, which are sockets that only it has:

  gate       our tools (portal/google.py), which ask who may do what
  model      its company's model, and nothing else at Amazon. We sign the request here: Hermes never holds a key of ours
  computer   its own computer (portal/hire.py, `computer`). Hermes wants to run Docker for that, and whoever may do that is as strong as
             root here. So what Hermes takes for Docker (walls_docker.py) only passes on what it wants, and here we do of that what
             is about its own computer: start it, always in the same way, run a command on it, and take it away.

A fourth one leads in: Hermes answers us there. The other ends are in hermes_launch.py (`doors`)."""
import functools
import http.client
import json
import os
import re
import secrets
import select
import shutil
import socket
import socketserver
import stat
import struct
import subprocess
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import quote, unquote

from portal import hire
from portal.folder import Folder

HERE = Path(__file__).parent
LAUNCH, DOCKER = HERE / "hermes_launch.py", HERE / "walls_docker.py"
API, MODEL = 8001, 8002             # inside the container, where nobody else is
MANY = 100                          # connections at one door at the same time
LARGE = 60_000_000                  # bytes in one request to the model
CALL = re.compile(r"/model/([^/?]+)/(invoke|invoke-with-response-stream|converse|converse-stream)")
FORWARD = ("content-type", "accept", "x-amzn-bedrock-accept", "x-amzn-bedrock-guardrailidentifier", "x-amzn-bedrock-trace")
OUTSIDE = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/nonexistent"}       # for Docker itself: never a home that an employee writes in


class Door(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads, block_on_close, request_queue_size = True, False, 64

    def __init__(self, path: Path, handler):
        path.unlink(missing_ok=True)
        self.room = threading.BoundedSemaphore(MANY)
        at = os.open(path.parent, os.O_PATH | os.O_DIRECTORY)            # the name of a socket may be 107 letters long at most: this way it always fits
        try:
            super().__init__(f"/proc/self/fd/{at}/{path.name}", handler)
        finally:
            os.close(at)
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()

    def process_request(self, request, address):
        if not self.room.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.room.release()

    def handle_error(self, request, address):
        pass                                               # it went away in the middle

    def shut(self) -> None:
        self.shutdown()
        self.server_close()


def pump(a, b) -> None:
    """What comes in at a goes out at b, until a says that was all."""
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    try:
        b.shutdown(socket.SHUT_WR)
    except OSError:
        pass


def join(a, b) -> None:
    t = threading.Thread(target=pump, args=(a, b), daemon=True)
    t.start()
    pump(b, a)
    t.join()


def gate(port: int):
    class Gate(socketserver.BaseRequestHandler):
        def handle(self):
            with socket.create_connection(("127.0.0.1", port), 10) as to:
                to.settimeout(None)
                join(self.request, to)
    return Gate


# ---- the model ----

@functools.cache
def amazon():
    """-> (our own credentials, which renew themselves; the connections)"""
    import boto3
    import httpx
    return boto3.Session().get_credentials(), httpx.Client(timeout=httpx.Timeout(900, connect=20), limits=httpx.Limits(max_connections=200))


def model(allowed: str, region: str, who: str):
    class Model(BaseHTTPRequestHandler):
        protocol_version, timeout = "HTTP/1.1", 900

        def log_message(self, *a):
            pass

        def address_string(self):
            return who

        def refuse(self, code: int, why: str) -> None:
            body = json.dumps({"message": why}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def do_GET(self):
            self.refuse(403, "Not allowed from here.")

        def do_POST(self):
            size, call = self.headers.get("Content-Length") or "", CALL.fullmatch(self.path)
            if not call or unquote(call[1]) != allowed:
                print(f"walls {who}: refused {self.path[:120]!r}", flush=True)
                return self.refuse(403, "Not allowed from here.")
            if not size.isdigit() or int(size) > LARGE:
                return self.refuse(413, "This is too large.")
            from botocore.auth import SigV4Auth
            from botocore.awsrequest import AWSRequest
            keys, line = amazon()
            base = (os.environ.get("ANTHROPIC_BEDROCK_BASE_URL") or f"https://bedrock-runtime.{region}.amazonaws.com").rstrip("/")
            url, body = f"{base}/model/{quote(allowed, safe='')}/{call[2]}", self.rfile.read(int(size))
            ask = AWSRequest("POST", url, {k: self.headers[k] for k in FORWARD if self.headers.get(k)}, body)
            SigV4Auth(keys.get_frozen_credentials(), "bedrock", region).add_auth(ask)
            begun = False
            try:
                with line.stream("POST", url, headers={**dict(ask.headers.items()), "accept-encoding": "identity"}, content=body) as got:
                    self.send_response(got.status_code)
                    for k, v in got.headers.items():
                        if k in ("content-type", "retry-after") or k.startswith("x-amzn-"):
                            self.send_header(k, v)
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    begun = True
                    for part in got.iter_raw():
                        if part:
                            self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
                            self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
            except Exception as e:                 # half an answer has to look like one: the connection ends without the last piece
                self.close_connection = True
                print(f"walls {who}: the model: {e!r}"[:200], flush=True)
                if not begun:
                    self.refuse(503, "The model did not answer.")
    return Model


# ---- the computer ----

class Computer:
    """The container an employee's commands run in. While it talks with somebody who doesn't manage it, they run in another one, where only that person's
    folder is open (portal/folders.py, `theirs`). Hermes doesn't know that there are two: it is decided here, for every command, by who it talks with now."""

    def __init__(self, walls):
        self.walls, self.lock, self.id, self.whose, self.other = walls, threading.Lock(), "", "", ""

    def start(self) -> tuple:
        """-> (exit code, what Docker says). Nothing in how it is started comes from Hermes."""
        with self.lock:
            self._off()
            got = self._run([*self.walls.computer["docker_volumes"], f"{self.walls.at / 'cache'}:/root/.hermes/cache:ro"])      # long results of earlier work: not for the other one
            self.id = got.stdout.strip() if not got.returncode else ""
            return got.returncode, got.stdout, got.stderr

    def _run(self, volumes: list):
        w, c = self.walls, self.walls.computer
        return subprocess.run(
                ["docker", "run", "-d", "--init", "--name", f"computer-{w.eid}-{secrets.token_hex(4)}", *w.locked(), "--network", "none",
                 "--cpus", str(c["container_cpu"]), "--memory", f"{c['container_memory']}m", "--pids-limit", "1024", *c["docker_extra_args"],
                 "--tmpfs", "/tmp:rw,nosuid,size=512m", "--tmpfs", "/var/tmp:rw,noexec,nosuid,size=256m", "--tmpfs", "/run:rw,noexec,nosuid,size=64m",
                 "--tmpfs", f"/root:rw,nosuid,size=256m,mode=700,uid={os.getuid()},gid={os.getgid()}",
                 *(x for v in [*volumes, f"{w.home / 'skills'}:/root/.hermes/skills:ro"] for x in ("-v", v)),
                 "-w", c["cwd"], c["docker_image"], "sleep", "infinity"], capture_output=True, text=True, timeout=110, env=OUTSIDE)

    def now(self) -> str:
        """Which of the two this command is for; "" when it can't be had. Each person gets a new one: nothing of the last conversation is on it."""
        who = self.walls.aside()
        if not who:
            return self.id
        with self.lock:
            if self.other and self.whose == who[0]:
                return self.other
            self._other_off()
            got = self._run(who[1])
            self.other, self.whose = got.stdout.strip() if not got.returncode else "", who[0]
            if got.returncode:
                print(f"walls {self.walls.eid}: {got.stderr.strip()}"[:300], flush=True)
            return self.other

    def _other_off(self) -> None:
        if self.other:
            subprocess.run(["docker", "rm", "-f", "-v", self.other], capture_output=True, timeout=40, env=OUTSIDE)
            self.other = ""

    def _off(self) -> None:
        self._other_off()
        if self.id:
            subprocess.run(["docker", "rm", "-f", "-v", self.id], capture_output=True, timeout=40, env=OUTSIDE)
            self.id = ""

    def off(self, id: str) -> None:
        with self.lock:
            if id == self.id:
                self._off()

    def asked(self, args: list) -> tuple:
        """What Hermes wants from Docker. -> (exit code, stdout, stderr), or ([the command to run on the computer], does it get input)"""
        first, last = args[0] if args else "", args[-1] if args else ""
        if first == "version":
            return 0, "ok\n", ""
        if args[:2] == ["image", "inspect"]:
            return 0, "null\n", ""
        if first in ("ps", "info"):
            return 0, "", ""                               # there is nothing to find again: every start has a new computer
        if first == "run":
            return self.start() if "-d" in args else (0, "", "")         # without: Hermes tries whether limits work here
        if first in ("stop", "rm"):
            self.off(last)
            return 0, last + "\n", ""
        if first == "exec":
            at, input_, rest = "/", False, args[1:]
            while rest and rest[0].startswith("-"):
                flag = rest.pop(0)
                if flag == "-i":
                    input_ = True
                elif flag == "-w" and rest:
                    at = rest.pop(0)
                elif flag == "-e" and rest:
                    rest.pop(0)                            # we give it nothing from the environment
                else:
                    return 125, "", "This is not possible here.\n"
            if not rest or rest[0] != self.id or not self.id:
                return 1, "", "Error response from daemon: No such container\n"
            if not (box := self.now()):
                return 125, "", "The computer did not start.\n"
            return ["docker", "exec", *["-i"] * input_, "-w", at, box, *rest[1:]], input_
        return 125, "", "This is not possible here.\n"


def exactly(conn, n: int) -> bytes:
    out = b""
    while len(out) < n:
        if not (part := conn.recv(n - len(out))):
            raise ConnectionError("it went away")
        out += part
    return out


def computer(own: Computer):
    class Command(socketserver.BaseRequestHandler):
        """In: the length of the list, the list as JSON, and then what the command gets to read. Out: pieces of (1 stdout, 2 stderr, 3 the exit code; length; it)"""

        def handle(self):
            conn, lock = self.request, threading.Lock()

            def send(kind: int, data: bytes) -> None:
                with lock:
                    conn.sendall(struct.pack("!BI", kind, len(data)) + data)
            size, = struct.unpack("!I", exactly(conn, 4))
            if size > 4_000_000:
                return
            args = json.loads(exactly(conn, size))
            if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                return
            try:
                got = own.asked(args)
            except (OSError, subprocess.TimeoutExpired) as e:
                print(f"walls {own.walls.eid}: {e!r}"[:200], flush=True)
                got = 125, "", "The computer did not start.\n"
            if len(got) == 3:
                code, out, err = got
                if code == 125:
                    print(f"walls {own.walls.eid}: docker {args[:3]}: {err.strip()}"[:400], flush=True)
                send(1, out.encode())
                send(2, err.encode())
                return send(3, str(code).encode())
            command, input_ = got
            p = subprocess.Popen(command, stdin=subprocess.PIPE if input_ else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=OUTSIDE)

            def feed():
                try:
                    while data := conn.recv(65536):
                        p.stdin.write(data)
                        p.stdin.flush()
                except OSError:
                    pass
                try:
                    p.stdin.close()
                except OSError:
                    pass

            def tell(kind: int, pipe):
                try:
                    while data := pipe.read1(65536):
                        send(kind, data)
                except (OSError, ValueError):
                    p.kill()
            telling = [threading.Thread(target=tell, args=x, daemon=True) for x in ((1, p.stdout), (2, p.stderr))]
            for t in telling + ([threading.Thread(target=feed, daemon=True)] if input_ else []):
                t.start()
            gone = select.poll()
            gone.register(conn, 0)                         # only: whoever asked is no longer there
            while p.poll() is None:
                if gone.poll(0) and p.poll() is None:
                    p.kill()
                try:
                    p.wait(0.5)
                except subprocess.TimeoutExpired:
                    pass
            for t in telling:
                t.join(5)
            send(3, str(p.returncode).encode())
    return Command


# ---- all of it ----

@functools.cache
def installed(python: str) -> tuple:
    """Where Hermes and its Python are on this server, to open them (read-only) in the container under the same names."""
    code = "import json, sys, pathlib, hermes_cli; print(json.dumps([sys.prefix, str(pathlib.Path(hermes_cli.__file__).parents[1]), sys.base_prefix, sys._base_executable]))"
    got = json.loads(subprocess.run([python, "-c", code], capture_output=True, text=True, check=True, timeout=60, cwd="/").stdout)
    base = Path(got[3]).parents[1]                         # the same Python has two names, one a link to the other: both are used
    return tuple(dict.fromkeys((str(Path(p).resolve()), str(p)) for p in (got[0], got[1], got[2], base, Path(got[2]).resolve())))


class Inside(http.client.HTTPConnection):
    """To Hermes, through the door in."""

    def __init__(self, door: Path, timeout: float):
        super().__init__("127.0.0.1", API, timeout=timeout)
        self.door = door

    def connect(self):
        # The employee can put anything in this folder, also a link to a socket that is not its own. So: this very file, and only when it is a socket.
        fd = os.open(self.door, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            if not stat.S_ISSOCK(os.fstat(fd).st_mode):
                raise OSError("This is not a door.")
            self.sock = socket.socket(socket.AF_UNIX)
            self.sock.settimeout(self.timeout)
            self.sock.connect(f"/proc/self/fd/{fd}")
        finally:
            os.close(fd)


class Walls:
    def __init__(self, home: Path, settings):
        self.home, self.settings, self.eid, self.at = home, settings, home.name, home.parent.parent / "desks" / home.name
        self.doors, self.computer, self.name, self.aside = [], {}, "", lambda: None

    def locked(self) -> list:
        return ["--label", f"portal={self.eid}", "--pull", "never", "--user", f"{os.getuid()}:{os.getgid()}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges"]

    def open(self, port: int, terminal: dict) -> None:
        """port: of our gate. terminal: how its computer is to be, as we wrote it ourselves."""
        self.close()
        for d in ("in", "out", "cache"):
            (self.at / d).mkdir(parents=True, exist_ok=True)
        os.chmod(self.at, 0o700)
        home = Folder(self.home)
        for d in ("work", "skills", "memories", "cache"):
            home.dir(d)
        (self.at / "out" / "api.sock").unlink(missing_ok=True)
        self.computer, own = terminal, Computer(self)
        for name, handler in (("gate", gate(port)), ("model", model(self.settings.model_id, self.settings.region, self.eid)), ("computer", computer(own))):
            self.doors.append(Door(self.at / "in" / f"{name}.sock", handler))

    def command(self, env: dict, port: int) -> tuple:
        """-> (how to start Hermes in its container, the environment to start that in). Its two keys are not in the command: anyone here can read those."""
        ours = {"HOME": str(self.home), "HERMES_HOME": str(self.home), "TMPDIR": "/tmp", "LANG": "C.UTF-8", "HERMES_DOCKER_BINARY": str(DOCKER),
                "API_SERVER_PORT": str(API), "PORTAL_DOORS": f"{port}:{MODEL}:{API}", "PORTAL_GATE": str(port),
                "ANTHROPIC_BEDROCK_BASE_URL": f"http://127.0.0.1:{MODEL}", "AWS_ENDPOINT_URL": f"http://127.0.0.1:{MODEL}",
                "AWS_ACCESS_KEY_ID": "none", "AWS_SECRET_ACCESS_KEY": "none", "AWS_EC2_METADATA_DISABLED": "true", "NO_PROXY": "127.0.0.1",      # signed outside
                **{k: env[k] for k in ("AWS_REGION", "PYTHONDONTWRITEBYTECODE", "HERMES_DISABLE_LAZY_INSTALLS", "API_SERVER_ENABLED", "API_SERVER_HOST")}}
        keys = {k: env[k] for k in ("API_SERVER_KEY", "PORTAL_GATE_KEY") if k in env}
        self.name = f"desk-{self.eid}-{secrets.token_hex(4)}"
        open_ = [f"{self.home}:{self.home}", f"{self.home / 'work'}:{self.home / 'work'}:ro", f"{self.home / 'skills'}:{self.home / 'skills'}:ro", f"{self.at / 'cache'}:{self.home / 'cache'}",
                 f"{self.at / 'in'}:/doors/in:ro", f"{self.at / 'out'}:/doors/out", f"{LAUNCH}:{LAUNCH}:ro", f"{DOCKER}:{DOCKER}:ro",
                 *(f"{real}:{name}:ro" for real, name in installed(self.settings.hermes_python))]
        return (["docker", "run", "--rm", "--init", "--name", self.name, *self.locked(), "--network", "none", "--read-only", "--log-driver", "none",
                 "--cpus", "2", "--memory", "1200m", "--memory-swap", "1200m", "--pids-limit", "1024", "--tmpfs", "/tmp:rw,nosuid,size=256m",
                 *(x for k, v in ours.items() for x in ("-e", f"{k}={v}")), *(x for k in keys for x in ("-e", k)), *(x for v in open_ for x in ("-v", v)),
                 "-w", str(self.home / "work"), self.settings.computer, self.settings.hermes_python, str(LAUNCH), "run"], {**OUTSIDE, **keys})

    def line(self, timeout: float) -> Inside:
        return Inside(self.at / "out" / "api.sock", timeout)

    def close(self) -> None:
        doors, self.doors = self.doors, []
        for d in doors:
            d.shut()

    def gone(self) -> None:
        self.close()
        shutil.rmtree(self.at, ignore_errors=True)
