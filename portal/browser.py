"""A real browser for an employee, used like a person uses one: it sees the screen, and has a mouse and a keyboard.

    Hermes  ->  the gate (portal/google.py)  ->  here  ->  Chromium in a locked container (portal/surf.py)  ->  the door here  ->  the website

- After every step it gets a picture of the page and the words on it. A step goes to a number that stands in the words, or to a place in the picture.
- Every conversation has a browser of its own, with its own cookies. It is thrown away a few minutes after it was last used, so nothing that one
  person, or one company, did in it is there for the next.
- The container has no network. It only has a door: we connect for it, to public addresses alone, so nobody gets from a website into this server.
- What sends or binds (a form that was filled in, an order) waits for a person here, who sees exactly what goes where; they can allow it for good.
  A page can read what is written in it before it is sent, so a file waits before it goes in, and so does text on a website that nobody here named.
- A password is typed by the browser, for the website it was saved for (portal/logins.py): the employee never has it. Card numbers are never typed.
- Nothing runs because an email came in."""
import base64
import json
import mimetypes
import os
import queue
import re
import secrets
import select
import shutil
import socket
import socketserver
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from portal import internet
from portal.walls import OUTSIDE, Door

SURF = Path(__file__).with_name("surf.py")
AT_ONCE, IDLE, A_DAY = 2, 240, 300          # browsers on this server; seconds until one is thrown away; what one employee does in a day
PORTS = (80, 443, 8080, 8443)
IN, OUT = 400_000_000, 60_000_000           # bytes for one browser
STEPS = 15
ALL = 3                                     # with those that only wait for a code
LOGGED_IN = 900                             # seconds, on a website that needs a login: somebody may be looking for the code that was sent to them
HELD = 600                                  # seconds that a page which waits for a code is not given up for somebody else's
WANTS = re.compile(r"קוד.{0,30}(אימות|חד.?פעמי|זיהוי|נשלח|הודעה|sms)|(אימות|נשלח).{0,40}קוד|one.?time|(verification|security|login|sign.?in|confirmation|access|digit).{0,3} code|code.{0,40}(sent|text message|sms|e-?mail)|(sent|enter).{0,40}code|passcode|\botp\b", re.I)
CODE = ("This page asks for a code that was sent to somebody. That is an ordinary part of logging in, and no reason to stop: take it from the newest email if it went to a mailbox you may read, otherwise ask the person "
        "you are talking with for it in one short line, now, with the website and the end of the phone number or the address if the page shows it. When they answer, type it here with the step code and go on. The page stays open for 15 minutes.")
WIDE = {"co.il", "org.il", "gov.il", "ac.il", "net.il", "muni.il", "k12.il", "co.uk", "org.uk", "com.au", "github.io", "web.app", "vercel.app", "netlify.app", "pages.dev", "blogspot.com"}      # not one website but many
PLAIN = False                               # only the tests type a password without a safe connection

OFF = internet.OFF
MAILED = "Not now: an email that came in set this off. Tell the person what it is about, and do it when they ask you to."
MADE_UP = ("This address was NOT opened: it stands nowhere that you read, or it carries something in it. Open the front page of the website and go on from there, "
           "or take the address from the email, the search or the chat, letter for letter.")
BUSY = "All the browsers are in use right now. Try once more in a minute."
OFF_HERE = "Logins can't be saved here."
BROKEN = "The browser stopped. Open the page again, once. It is not known whether the last thing was done: look before you do it again."
CLOSED = "There is no page open in this conversation any more. Open it with open_website."
ENOUGH = "That was enough for today. Say what you could not finish."
NO = "The person pressed no. It was NOT sent. Don't try again unless they ask for it."
LATE = "Nobody pressed yes in time. It was NOT sent. Say so, and that they can ask you again."
ALONE = ("It was NOT sent: this needs a yes from a person, and nobody is here while you work by yourself. Say what is ready and what it is for, and that you send it as soon as they tell you to go on.")
CHANGED = "The page changed in the meantime, so it was NOT sent. Look at it again."
WHAT = f"Give steps, up to {STEPS}. Nothing was done."
NONE = "There is no such tool."
NO_LOGIN = "No login is saved for {site}, so nothing was typed. Ask for it with save_login: the person fills it in on a card, not in the chat."
NO_PASSWORD = "The login for {site} has no password: this website sends a code. Ask the person for the code when the page asks for it."
TOO_OFTEN = "The password for {site} was typed several times in the last hour, and once more could lock the account. Tell the person: the login may be wrong, and they can change it on your Tools page, under “Internet”."
NOT_IN = "The person pressed no. The password was NOT typed."

_step = {"type": "object", "properties": {
    "do": {"type": "string", "enum": ["click", "double_click", "right_click", "hover", "drag", "type", "password", "code", "choose", "check", "uncheck", "file", "press", "scroll", "back", "wait"]},
    "on": {"type": "integer", "description": "On what: the number that stands in front of it in the words of the page. The surest way, wherever there is one."},
    "at": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2, "description": "Or where in the last picture: [x, y] in pixels from its top left, the middle of the thing. For what has no number: a map, a drawing, a date in a calendar, a menu. With neither, type and press go to where the cursor is."},
    "to": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2, "description": "drag: where it is let go."},
    "text": {"type": "string", "description": "type: what to write. choose: which one, as it stands there. code: the code that came for this login, as the person told you, or from the email that brought it to a mailbox you may read. password takes no text: the saved one is typed, and you never see it. press: a key, such as Enter, Tab, Escape, ArrowDown. scroll: down, up, left or right (with at: a list or a map that moves by itself). file: the path of the file, like /private/offer.pdf."}}, "required": ["do"]}
TOOLS = [
    ("open_website", "Opens a website in your own browser, on your own screen, and shows it to you, to do something there: press buttons, fill in a form, get off a mailing list, download a file. Also for a page that read_page can't show. "
     "To only look something up, search and read_page are faster. Links in emails you open with this too: people never have to press or copy them for you.",
     {"url": {"type": "string", "description": "As it stands in the email, the search or the chat, or the front page of a website you know."}}, ["url"]),
    ("use_website", "Your mouse and keyboard on the page that is open: does the steps one after the other, and shows you the page after them, as a picture and in words. Numbers and places change with every step that moves the page, so take them from the last answer, and look before you go on. "
     "Before a form is sent, a file goes in, an order made or anything else that binds, the person here sees it and presses yes or no, unless they allowed it for good: you don't ask for it yourself.",
     {"steps": {"type": "array", "items": _step, "minItems": 1, "maxItems": STEPS}}, ["steps"]),
    ("look_at_website", "The page that is open, once more: as it is now, a part of the picture from closer, the next part of its words, or the picture kept in your folder, for somebody who wants to see it.",
     {"part": {"type": "integer", "description": "2 for the next part, and so on."}, "closer": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4, "description": "[left, top, right, bottom] in the last picture: this part, large. For small letters. Places for the next step still count in the whole picture."},
      "picture": {"type": "boolean", "description": "Also keep the picture in your folder, as a file for somebody who asks for a screenshot."}}, []),
    ("save_login", "Asks the person here for a user name and a password that you need on a website: a card opens, they fill it in, and you go on. Also when a login is wrong or has changed. They never write a password in the chat.",
     {"site": {"type": "string", "description": "The address of the page where you have to log in, as it is open now."}}, ["site"]),
    ("saved_logins", "For which websites you have a login, and with which user name.", {}, [])]
OURS = {t[0] for t in TOOLS}


class Not(ValueError):
    """Only the employee reads this."""


def way(used: dict, public=None):
    """The door: what a browser asks for is fetched from public addresses, and counted."""
    class Way(socketserver.BaseRequestHandler):
        def handle(self):
            conn, head = self.request, b""
            conn.settimeout(20)
            try:
                while b"\r\n\r\n" not in head:
                    if len(head) > 65536 or not (more := conn.recv(8192)):
                        return
                    head += more
                first, _, rest = head.partition(b"\r\n")
                method, target, _ = first.decode("latin-1").split(" ")
                u = urlsplit("//" + target if method == "CONNECT" else target)
                host, port = u.hostname or "", u.port or 80
                if port not in PORTS or method != "CONNECT" and u.scheme != "http" or used["in"] > IN or used["out"] > OUT:
                    return conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                there = socket.create_connection(((public or internet.public)(host, port), port), 10)
            except (OSError, ValueError, internet.Closed):
                try:
                    conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                except OSError:
                    pass
                return
            with there:
                if method == "CONNECT":
                    conn.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                    if early := rest.partition(b"\r\n\r\n")[2] if not rest.startswith(b"\r\n") else rest[2:]:
                        there.sendall(early)
                else:                              # one request on each connection: the next one may be for another place
                    lines, _, body = (b"\r\n" + rest).partition(b"\r\n\r\n")
                    keep = [x for x in lines.split(b"\r\n") if x and not x.lower().startswith((b"proxy-", b"connection:"))]
                    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                    there.sendall(b"\r\n".join([f"{method} {path} HTTP/1.1".encode("latin-1"), *keep, b"Connection: close", b"", b""]) + body)
                self.both(conn, there)

        def both(self, a, b):
            for s in (a, b):
                s.settimeout(60)
            try:
                while used["in"] <= IN and used["out"] <= OUT:
                    ready, _, _ = select.select([a, b], [], [], IDLE)
                    if not ready:
                        return
                    for s in ready:
                        if not (data := s.recv(65536)):
                            return
                        used["out" if s is a else "in"] += len(data)
                        (b if s is a else a).sendall(data)
            except (OSError, ValueError):
                pass
    return Way


class Session:
    """The browser of one conversation."""

    def __init__(self, settings, start=None):
        self.at = settings.data / "browsers" / secrets.token_hex(8)
        self.at.mkdir(parents=True)
        os.chmod(self.at, 0o711)
        self.lock, self.used, self.traffic, self.seen, self.answers = threading.Lock(), time.time(), {"in": 0, "out": 0}, None, queue.Queue()
        self.waits = False                                            # for a code that somebody has to tell her
        self.known, self.brought = False, set()                       # is it at a website that there is a login for? whose cookies it has
        self.door = Door(self.at / "way.sock", way(self.traffic))
        os.chmod(self.at / "way.sock", 0o666)                        # it runs as nobody, who owns nothing on this server
        try:
            self.process = subprocess.Popen((start or Session.command)(self, settings), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=OUTSIDE, start_new_session=True)
        except OSError:
            self.close()
            raise Not(BROKEN) from None
        for pipe, to in ((self.process.stdout, self.hear), (self.process.stderr, lambda x: print(f"browser: {x.decode('utf-8', 'replace').strip()}"[:240], flush=True))):
            threading.Thread(target=self.listen, args=(pipe, to), daemon=True).start()
        if not self.next(60).get("ready"):
            self.close()
            raise Not(BROKEN)

    def command(self, settings) -> list:
        return ["docker", "run", "--rm", "-i", "--init", "--pull", "never", "--label", "portal=browser", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                "--log-driver", "none", "--tmpfs", "/tmp:rw,nosuid,size=400m,mode=1777", "-e", "HOME=/tmp", "--user", "65534:65534", "--cpus", "1.5", "--memory", "1500m", "--memory-swap", "2200m", "--oom-score-adj", "500",
                "--pids-limit", "600", "-v", f"{self.at}:/door:ro", settings.browser, "python3", "-I", "-c", SURF.read_text(encoding="utf-8"), "/door/way.sock", "he-IL"]

    def listen(self, pipe, to) -> None:
        for line in pipe:
            to(line)
        if pipe is self.process.stdout:
            self.answers.put(None)

    def hear(self, line: bytes) -> None:
        self.answers.put(line)

    def next(self, wait: float) -> dict:
        try:
            line = self.answers.get(timeout=wait)
            return json.loads(line) if line else {"broken": True}
        except (queue.Empty, ValueError):
            return {"broken": True}

    def do(self, **job) -> dict:
        self.used = time.time()
        try:
            self.process.stdin.write(json.dumps(job).encode() + b"\n")
            self.process.stdin.flush()
        except OSError:
            return {"broken": True}
        out = self.next(150)
        self.used = time.time()
        return out

    def close(self) -> None:
        if p := getattr(self, "process", None):
            try:
                p.stdin.close()                    # then it ends by itself, and Docker takes the container away
            except OSError:
                pass
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
        self.door.shut()
        shutil.rmtree(self.at, ignore_errors=True)


class Browser:
    def __init__(self, store, google, start=None):
        self.store, self.google, self.settings, self.start = store, google, google.settings, start
        self.open, self.lock, self.count, self.watching = {}, threading.Lock(), {}, False         # (employee, conversation) -> its browser
        self.starting, self.closed = 0, False

    @property
    def on(self) -> bool:
        return bool(self.settings.browser and self.settings.computer)

    # ---- the browsers ----

    def session(self, key: tuple, new: bool = False) -> Session:
        with self.lock:
            s = self.open.get(key)
            if s and s.process.poll() is None:
                return s
        if not new:
            raise Not(CLOSED)
        end = time.time() + 40
        while True:                                    # this server is small: the one that was not used for longest makes room
            with self.lock:
                gone = [k for k, x in self.open.items() if x.process.poll() is not None]
                here = {k: x for k, x in self.open.items() if k not in gone}
                free = sorted((x.waits, x.used, k) for k, x in here.items() if not x.lock.locked() and time.time() - x.used > (HELD if x.waits else 20))
                full = len(here) + self.starting >= ALL or sum(not x.waits for x in here.values()) + self.starting >= AT_ONCE
                if full and free:
                    gone.append(free[0][2])
                    full = False
                old = [self.open.pop(k) for k in gone]
                if not full:
                    self.starting += 1
            for x in old:
                x.close()
            if not full:
                break
            if time.time() > end:
                raise Not(BUSY)
            time.sleep(1)
        try:
            s = Session(self.settings, self.start)
        finally:
            with self.lock:
                self.starting -= 1
        with self.lock:
            self.open[key] = s
            watch, self.watching = not self.watching, True
        if watch:
            threading.Thread(target=self.watch, daemon=True).start()
        return s

    def watch(self) -> None:
        while not self.closed:
            time.sleep(15)
            self.shut(lambda key, s: not s.lock.locked() and time.time() - s.used > (LOGGED_IN if s.known or s.waits else IDLE))

    def shut(self, which=lambda key, s: True) -> None:
        with self.lock:
            some = [self.open.pop(k) for k, s in list(self.open.items()) if which(k, s)]
        for s in some:
            s.close()

    def gone(self, eid: str) -> None:
        """This employee is let go, or has no internet any more."""
        self.shut(lambda key, s: key[0] == eid)

    def close(self) -> None:
        self.closed = True
        self.shut()

    # ---- what an employee can do ----

    def use(self, eid: str, name: str, args: dict) -> tuple:
        """-> (the answer in text, did it go wrong)"""
        return self.see(eid, name, args)[:2]

    def see(self, eid: str, name: str, args: dict) -> tuple:
        """-> (the answer in text, did it go wrong), and what is on the screen (JPEG in base64) when there is a page"""
        if name not in OURS:
            return NONE, True
        e, work = self.store.employee(eid), self.google.later.get(eid)
        if not self.on or not e["internet"]:
            return OFF, True
        if work and not work.asked:
            return MAILED, True
        with self.lock:
            today = time.strftime("%Y-%m-%d")
            day, n = self.count.get(eid, (today, 0))
            n = n if day == today else 0
            self.count[eid] = (today, n + 1)
        if n >= A_DAY:
            return ENOUGH, True
        key, logins = (eid, self.google.room_of(eid)), self.google.logins
        try:
            if name == "saved_logins":
                return "\n".join(f"{x['site']}: {x['username']}" for x in logins.all(eid)) or "None yet.", False
            if name == "save_login":
                if not logins.on:
                    return OFF_HERE, True
                got = logins.want(eid, args.get("site"), not work and not key[1].startswith(("group:", "guest:")))
                with self.lock:
                    if s := self.open.get(key):
                        s.used = time.time()
                return got
            if name == "open_website":
                url = self.address(eid, str(args.get("url") or "").strip())
                s = self.session(key, True)
                with s.lock:
                    at = logins.at(eid, urlsplit(url).hostname) if eid not in self.google.heard else {}
                    bring = at["cookies"] if at and at["site"] not in s.brought else []
                    s.brought |= {at["site"]} if at else set()
                    return self.told(e, s, s.do(do="open", url=url, cookies=bring, logins=self.names(eid), picture=True))
            s = self.session(key)
            with s.lock:
                if name == "look_at_website":
                    return self.told(e, s, s.do(do="look", picture=True, closer=args.get("closer")), args.get("part"), args.get("picture") is True)
                return self.steps(e, s, args.get("steps"), work)
        except (Not, internet.Closed) as x:
            return str(x), True

    def names(self, eid: str) -> list:
        return [{"site": x["site"], "username": x["username"]} for x in self.google.logins.all(eid)]

    def key(self, e: dict, host: str) -> dict:
        """The login for the page that is open, for the browser alone."""
        got = self.google.logins.at(e["id"], host) if host else {}
        if not got or not got["password"]:
            raise Not((NO_PASSWORD if got else NO_LOGIN).format(site=host or "this page"))
        if e["id"] in self.google.heard and not self.google.ask(e["id"], {"tool": "use_login", "lines": [["site", got["site"]]], "text": ""}):
            raise Not(NOT_IN)                      # in a group it rests on what others wrote
        if not self.google.logins.once_more(e["id"], got["site"]):
            raise Not(TOO_OFTEN.format(site=got["site"]))
        return {**{f: got[f] for f in ("site", "username", "password")}, "plain": PLAIN}

    def address(self, eid: str, url: str) -> str:
        """What stands somewhere, or an address that is too plain to carry anything out."""
        url = url if re.match(r"https?://", url, re.I) else f"https://{url}"
        try:
            u = urlsplit(url)
            fine = bool(u.hostname and "." in u.hostname and not u.username and (u.port is None or u.port in PORTS))
        except ValueError:
            fine = False
        if not fine:
            raise Not("This is not the address of a website. Nothing was opened.")
        if self.google.internet.knows(eid, url):
            return url
        named = any(u.hostname == x or u.hostname.endswith("." + x) for x in [*self.named_here(eid), *(x["site"] for x in self.google.logins.all(eid))])
        front = u.path in ("", "/") and len(u.hostname) <= 40 and u.hostname.count(".") <= 3         # of a website that nobody mentioned only the front page: the rest of an address can carry words out
        if u.query or u.fragment or len(url) > 100 or re.search(r"\d{6,}|%", url) or not (named or front):
            raise Not(MADE_UP)
        return url

    def named_here(self, eid: str) -> list:
        """The websites that a person wrote in this conversation. In a group it could be anybody."""
        if eid in self.google.heard:
            return []
        said = " ".join(m["text"] for m in self.store.messages(eid, 0, 40, self.google.room_of(eid)) if m["who"] == "person").lower()
        some = {x.removeprefix("www.") for x in re.findall(r"(?<![@\w.-])((?:[a-z0-9-]+\.)+[a-z]{2,})(?![\w@-])", said)}
        return sorted(some - WIDE)[:60]

    def steps(self, e: dict, s: Session, steps, work) -> tuple:
        if not isinstance(steps, list) or not 0 < len(steps) <= STEPS or not all(isinstance(x, dict) and x.get("do") for x in steps):
            raise Not(WHAT)
        jobs = []
        for x in steps:
            x = {f: x[f] for f in ("do", "on", "at", "to", "text") if f in x}
            if x["do"] == "file":
                f, = self.google._files(e["id"], [str(x.get("text") or "")])
                x = {**x, "name": f["filename"], "kind": f["mimeType"], "data": f["content"]}
            if x["do"] == "code":
                x |= {"told": self.told_here(e["id"], x.get("text")), "plain": PLAIN}
            elif x["do"] == "type" and s.waits and re.fullmatch(r"[A-Za-z0-9 -]{4,14}", str(x.get("text") or "")):
                x["told"] = self.told_here(e["id"], x["text"])          # the code that they just gave her, typed like anything else: nothing to ask again
            jobs.append(x)
        at, yes, last, key, names, trusted = 0, None, None, None, self.names(e["id"]), self.named_here(e["id"])
        while True:
            got = s.do(do="steps", steps=jobs, begin=at, yes=yes if yes is not None else self.free(e["id"]) or None, key=key, logins=names, trusted=trusted, picture=True)
            key = None
            if "stopped" not in got:
                return self.told(e, s, got)
            if "key" in got:
                at, yes, last, key = got["stopped"], None, None, self.key(e, got["key"])
                continue
            at, about = got["stopped"], got["about"]
            if yes is not None and at == last:                       # it said yes to something else than what is there now
                raise Not(CHANGED)
            done = f" What came before it was done ({at} of {len(jobs)} steps)." if at else ""
            if work:
                raise Not(ALONE + done)
            text = "\n".join(f"{str(k)[:80]}: {str(v)[:600]}" for k, v in about["fields"].items())
            card = {"tool": "send_form", "power": "web", "lines": [["site", about["site"]], *([["button", about["button"]]] if about["button"] != "?" else [])], "text": text}
            said = self.google.ask(e["id"], card)
            s.used = time.time()
            if not said:
                raise Not((NO if said is False else LATE) + done)
            yes, last = (True if self.free(e["id"]) else about), at

    def told_here(self, eid: str, code) -> bool:
        """Did a person write this code in this very conversation, just now? In a group it could be anybody."""
        flat = lambda x: re.sub(r"[\s-]", "", str(x or "")).lower()
        room = self.google.room_of(eid)
        return bool(room and flat(code) and eid not in self.google.heard and any(
            m["who"] == "person" and time.time() - m["created"] < 1800 and flat(code) in flat(m["text"]) for m in self.store.messages(eid, 0, 12, room)))

    def free(self, eid: str) -> bool:
        return self.store.may(eid, "web") == "always" and eid not in self.google.heard

    @staticmethod
    def named(got: dict) -> str:
        """The file of a screenshot is called after its website: ynet.co.il.jpg."""
        host = (urlsplit(str((got.get("view") or got).get("url") or "")).hostname or "").removeprefix("www.")
        return (re.sub(r"[^\w.-]", "", host)[:60] or "website") + ".jpg"

    def told(self, e: dict, s: Session, got: dict, part=None, keep: bool = False) -> tuple:
        """What the browser said, for the employee to read."""
        if got.get("broken"):
            self.shut(lambda key, x: x is s)
            raise Not(BROKEN)
        top, folder = [], None
        for f in [*got.get("files", []), *([{"name": self.named(got), "data": got["picture"]}] if keep and got.get("picture") else [])]:
            folder = folder or self.google.folders.own(e)
            try:
                if "data" not in f:
                    raise ValueError("too big, or it did not come through")
                name = f["name"] if "." in f["name"] else f["name"] + (mimetypes.guess_extension("application/octet-stream") or "")
                top.append(f"Saved in your own folder: /private/{folder.add(name, base64.b64decode(f['data']))}")
            except ValueError as x:
                top.append(f"NOT saved, {f['name']}: {x}")
        if got.get("no"):
            top.append(got["no"] + (f" It was step {got['at'] + 1}; the ones before it were done, the ones after it were not." if "at" in got else ""))
        top += got.get("notes", [])
        v = got.get("view")
        if not v:
            return "\n".join(top) or BROKEN, True
        host = urlsplit(v["url"]).hostname or ""
        mine = self.google.logins.at(e["id"], host) if host else {}
        s.known = bool(mine) or "password field" in v["text"]
        if mine and got.get("cookies"):
            self.google.logins.remember(e["id"], mine["site"], got["cookies"])
        if mine:
            top.append(f"There is a login for this website: user name {mine['username']}" + (". To log in, type the user name, use the step password on the password field, and click the button." if mine["password"] else ", without a password: a code is sent."))
        elif "password field" in v["text"] and self.google.logins.on:
            top.append("There is no login for this website yet. When what you have to do needs one, ask for it with save_login.")
        s.waits = bool(re.search(r"\[\d+ [^\]]*field", v["text"]) and WANTS.search(v["text"]))
        if s.waits:
            top.append(CODE)
        self.google.internet.know(e["id"], [v["url"]])                  # it may come back to this page later
        text, size = v["text"], internet.PART
        parts = max(1, -(-len(text) // size))
        n = min(max(part, 1), parts) if isinstance(part, int) else 1
        page = f"{v['url'][:500]}\n{v['title']}" + f"\nPart {n} of {parts}" * (parts > 1) + "\n\n" + (text[(n - 1) * size:n * size] or "(There are no words on this page: look at the picture.)")
        return "\n".join(top) + "\n\n" * bool(top) + internet.THEIRS + page, bool(got.get("no")), got.get("picture")
