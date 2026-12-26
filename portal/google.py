"""Google, for an employee: email, calendar, files, tasks and contacts, through Google's own MCP servers for Workspace.

Every employee has a Google account of its own, with its own address, like anyone who works there. Besides that, the
person it works for can connect their calendar: only the calendar, for the employee to look after.

    Hermes  ->  this gate (127.0.0.1)  ->  gmailmcp.googleapis.com, drivemcp.googleapis.com, ...

Hermes never gets the Google keys: it only knows the gate, by a key that is worth nothing elsewhere. The gate
decides what goes through (portal/google_apps.py). Reading and drafts do. What other people would notice (an email, a
meeting, a shared file) waits until a person here presses yes on exactly those words, whatever the employee was told or
talked into. With that yes the person can allow this kind of thing for good, and take it back on the Tools page. A tool that is not named there does not exist for the employee, so a new one at Google changes nothing."""
import asyncio
import base64
import concurrent.futures
import hashlib
import json
import mimetypes
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parseaddr

from cryptography.fernet import Fernet, InvalidToken

from portal import books, browser, clock, folders, howto, inbox, internet, logins, mailbox, signing
from portal.google_apps import (ABOUT, ASK, FIELDS, FILE, KNOWN, OPEN, READS, SCOPE, SCOPES, SERVERS, STOP, TAKE, WHERE, card, file_reaches_out,
                                note, plain, power_of, question, reaches_out, readable)

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
NOT_SHARED, OWNER = "The file is not shared with them.", "This is the owner of the file. It was NOT done."      # only the employee reads these
CLOSED = "Done. They can no longer open it."
READY = "Prepared. It is NOT done yet: it waits under your message, with everything on it, until the person presses yes."
UNREAD = "The person has not allowed you to read this yet. You did NOT read it. The page asks them; you don't."
NO = "The person pressed no. It was NOT done. Don't try again unless they ask for it."
LATE = "Nobody pressed yes in time. It was NOT done. Say so, and that they can ask you again."
FULL = "Too much is waiting already. It was NOT done and does not wait."
DRIVE = "https://www.googleapis.com/drive/v3/files"
PERSON = "+person"                         # after an employee's id: the connection to the person's own calendar and mailbox
PERSON_SCOPES = {"calendar": SCOPES["calendar"], "mail": SCOPES["mail"], "tidy": SCOPES["mail"]}       # tidy: not only to read. Who connected before we asked for that has no "tidy"
READONLY = "gmail.readonly"                # what we asked for then
LOOKS = {"search_threads", "get_thread", "get_message", "list_labels", "list_drafts", "get_draft", "save_attachments", "inbox_overview", "unsubscribe"}       # what there is to do in it with that
WORKS = LOOKS | {"create_draft", "update_draft", "send_message", "arrange_emails", "change_label"}      # and since
AS_THEM = {"create_draft", "update_draft", "send_message"}                                              # from its own address, unless it says otherwise
WHOSE = {"calendar": ("calendar", "of the person you look after it for: your handbook says who."), "mail": ("mailbox", "that you may work in: your own, or the office’s.")}
ONLY_READ = ("NOT done. This mailbox was connected before you could do more in it than read. Tell the person in one line: on your Tools page, under “The office’s email and calendar”, they press “Connect again” once (in Hebrew: "
             "בעמוד הכלים, ״המייל והיומן של המשרד״, ״לחבר שוב״), and then you do it. {0}")
BY_MAIL = "Not now: an email that came in set this off, so nothing is moved, deleted or signed off. Tell the person what you suggest."
NOT_HERE = "You did NOT look: the office’s mailbox is open to everyone who manages you, each in their own private chat, and to nobody else. Say so in one line, and tell nothing about what is in it."
ONLY_THESE = "NOT done. You are reading new email now, and in this mailbox you can open only the conversations that you were given, and prepare an answer to them."

WAIT = 600                                  # seconds a question stays open
MOST = 60_000                               # letters of one answer from Google that the employee gets


# For the employee's eyes only.
AWAY = "Google can't be reached right now."
GONE = "The connection to Google has ended. A person has to connect it again on the Tools page."
BIG = "The files are too big for one email."
NONE = "There is no such tool."
EMPTY = "Google sent no file."
MISSING = "This file was not found. It was NOT done."
FETCHES = "Comments, people's names as links, and pictures or data from web addresses can't be put into a file here. It was NOT done."
UNSEEN = ("Others made this file or can open it, so here you can only insert, replace and format text (in a sheet: write into "
          "cells). It was NOT done. For more, make a new file.")
OFFICE = {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",      # not every machine knows these
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
          "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx", "text/csv": ".csv"}
KINDS = {end: kind for kind, end in OFFICE.items()}
LARGE = 25_000_000                          # bytes of one file from Drive or from an email
NO_FILES = "There is no file on the emails of this conversation."


def load() -> None:
    """Before the first thread starts: two threads that load these at the same moment can fail each other (_DeadlockError),
    and that looked as if Google had refused."""
    import httpx2                                       # noqa: F401
    import mcp.client.streamable_http                   # noqa: F401
    import mcp.server.lowlevel                          # noqa: F401
    import mcp_types                                    # noqa: F401
    import uvicorn                                      # noqa: F401


class GoogleError(ValueError):
    """Carries a sentence a customer can read."""


def post(url: str, form: dict) -> dict:
    r = urllib.request.Request(url, urllib.parse.urlencode(form).encode(), {"Accept": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as got:
            return json.loads(got.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read()).get("error", "")
        except ValueError:
            why = ""
        return {"error": why if isinstance(why, str) and why else f"http {e.code}"}
    except (OSError, ValueError) as e:
        return {"error": f"offline: {type(e).__name__}"}

LIMITED = ("Not for the person you are talking with now: emails, meetings, Google files, sharing, signing and the company's books are only for those who manage you. Nothing was done. "
           "Tell them in one line that a manager has to ask you for it.")


class Alone:
    """An employee works while nobody is in the chat: it reads new email, or (asked) does what a person asked for at this time."""
    def __init__(self, mails: list = (), may_read: bool = False, asked: bool = False, box: str = ""):
        """box: the connection, when the email came to the mailbox of the person it works for and not to its own."""
        self.mails, self.may_read, self.asked, self.box = mails, may_read, asked, box
        self.prepared, self.unread = [], set()     # what waits for a yes; what Google would not show without one


class Google:
    def __init__(self, store, settings):
        self.store, self.settings, self.folders = store, settings, None              # portal/folders.py: the office puts it here
        self.box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.key.encode()).digest())) if settings.key else None
        self.lock = threading.Lock()
        self.begun, self.tokens, self.lists = {}, {}, {}   # sign-ins under way; keys for an hour; Google's tools
        self.keys, self.talks, self.open = {}, {}, {}      # gate key -> employee; employee -> its answer; questions
        self.looks = {}                                    # employee -> the answer for which it may read, just this once
        self.heard = set()                                 # employees whose answer now rests on what others wrote in a group
        self.later = {}                                    # employee -> what it prepares while nobody is in the chat
        self.limited = lambda eid: False                   # is it talking with someone who may not use it to get at emails, meetings and shared files? The office says so
        self.alone_with = lambda eid: ""                   # whose private chat is it in now? The office says so
        self.clock = None                                  # its plans (portal/clock.py): the office puts it here
        self.internet = internet.Internet(store, settings)
        self.books = books.Books(store, self)               # invoices and expenses, in the company's own account
        self.signing = signing.Signing(store, self)         # the signatures of the people here, each for its owner alone
        self.browser = browser.Browser(store, self)         # one for each conversation, thrown away after use
        self.logins = logins.Logins(store, self)           # for websites. Typed by the browser, never seen by an employee
        self.room_of = lambda eid: ""                      # the conversation it is in now. The office says so
        self.trouble, self.down = {}, {}                   # employee -> why Google does not work, and which apps don't
        self.looking, self.looked = set(), {}              # the Tools page is asking Google right now; when it last did
        self.waiting = concurrent.futures.ThreadPoolExecutor(64, "ask")    # each open question holds one thread
        self.port, self.server = 0, None
        if self.box:
            self._name_owners()

    @property
    def on(self) -> bool:
        return self.box is not None

    def _seal(self, d: dict, owner: str) -> str:
        """owner: whose it is, inside the lock too. A key that ends up under somebody else's name does not open there."""
        return self.box.encrypt(json.dumps({**d, "owner": owner}).encode()).decode()

    def _open(self, text: str, owner: str) -> dict:
        got = self._inside(text)
        return got if got.get("owner") == owner else {}

    def _inside(self, text: str) -> dict:
        try:
            return json.loads(self.box.decrypt(text.encode())) if text else {}
        except InvalidToken:
            return {}

    def _name_owners(self) -> None:
        """What was locked before the owner stood inside."""
        for table, column, id, owner, sealed in self.store.locked():
            if (got := self._inside(sealed)) and "owner" not in got:
                self.store.lock_again(table, column, id, self._seal(got, owner), sealed)
        for key in self.store.of_people():
            if by := self.whose(key.removesuffix(PERSON)):
                self.store.whose(key, by)

    # ---- connecting ----

    def client(self) -> dict:
        """The product's own Google app, one for every company; {} until we have set it."""
        return self._open(self.store.google_app(), "google") if self.on else {}

    def may_set(self, word: str) -> bool:
        """Our link opens until it has been used once. A new word in the settings makes a new link."""
        ours = self.settings.google_setup
        return bool(self.on and ours and secrets.compare_digest(word.encode(), ours.encode()) and self.client().get("word") != ours)

    def set_client(self, cid: str, secret: str) -> None:
        cid, secret = cid.strip(), secret.strip()
        if not cid.endswith(".apps.googleusercontent.com") or not 10 < len(secret) < 200 or len(cid) > 200:
            raise GoogleError("The client ID ends with .apps.googleusercontent.com, and the secret is next to it.")
        self.store.set_google_app(self._seal({"id": cid, "secret": secret, "word": self.settings.google_setup}, "google"))

    def begin(self, eid: str, account: str, back: str, person: bool = False, then: str = "tools", by: str = "") -> str:
        """-> the address at Google where someone says yes. person: for the calendar and the mailbox of the person, not for the
        employee's own account. then: the page to come back to. by: who presses."""
        state, proof = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with self.lock:
            self.begun = {s: b for s, b in self.begun.items() if b[4] > time.time()}
            self.begun[state] = (eid, account, back, proof, time.time() + 900, person, by, then)
        return AUTH + "?" + urllib.parse.urlencode({
            "client_id": self.client()["id"], "redirect_uri": back, "response_type": "code", "state": state,
            "scope": " ".join(["openid", "email", *dict.fromkeys(SCOPE + s for some in (PERSON_SCOPES if person else SCOPES).values() for s in some)]),
            "access_type": "offline", "prompt": "consent select_account", "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("=")})

    def back(self, account: str, state: str) -> tuple:
        """Google sent the person back: what was begun, once, and only for the company that began it."""
        with self.lock:
            b = self.begun.pop(state, None)
        return b if b and b[1] == account and b[4] > time.time() else None

    def finish(self, begun: tuple, code: str) -> None:
        eid, account, back, proof, _, person, by, _ = begun
        key = eid + PERSON if person else eid
        app = self.client()
        got = post(TOKEN, {"grant_type": "authorization_code", "code": code, "redirect_uri": back, "code_verifier": proof,
                           "client_id": app.get("id", ""), "client_secret": app.get("secret", "")})
        if not got.get("refresh_token"):
            print(f"google {eid}: no key: {got.get('error')}", flush=True)
            raise GoogleError("Google didn't accept the client secret. Please check it and try again."
                              if got.get("error") == "invalid_client" else "Google didn't connect. Please try again.")
        given = set(got.get("scope", "").split())
        can = [w for w, some in (PERSON_SCOPES if person else SCOPES).items() if all(SCOPE + s in given for s in some) or person and w == "mail" and SCOPE + READONLY in given]
        if not can:
            raise GoogleError("Nothing was ticked at Google. Please connect again and tick the boxes.")
        try:                                       # straight from Google over TLS, so the signature adds nothing
            part = got["id_token"].split(".")[1]
            email = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["email"]
        except (KeyError, IndexError, ValueError):
            email = ""
        old = self.store.connection(key)
        self.store.connect(key, email, can, self._seal({"refresh": got["refresh_token"], **app, "by": by}, key), by if person else "")
        self.forget(eid)
        self._revoke(old)

    def check(self, eid: str) -> None:
        """Right after connecting: does Google really let us in? If not, `trouble` says why on the Tools page."""
        try:
            asyncio.run(self.tools(eid))
        except Exception as e:
            print(f"google {eid}: {e!r}"[:400], flush=True)

    def look(self, eid: str) -> bool:
        """For the Tools page: asks Google again when it refused last time, or when we don't know yet. -> still asking?"""
        with self.lock:
            have = self.lists.get(eid)
            if eid in self.looking:
                return True
            if have and (eid not in self.trouble or have[1] > time.time()) or time.time() < self.looked.get(eid, 0) + 30:
                return False
            self.looking.add(eid)
            self.looked[eid] = time.time()

        def run():
            self.check(eid)
            with self.lock:
                self.looking.discard(eid)
        threading.Thread(target=run, daemon=True).start()
        return True

    def connected(self, eid: str) -> bool:
        return self.on and any(c and c["status"] == "on" for c in map(self.store.connection, (eid, eid + PERSON)))

    def disconnect(self, eid: str, person: bool = False) -> None:
        key = eid + PERSON if person else eid
        c = self.store.connection(key)
        self.store.disconnect(key)
        self.forget(eid)
        self._revoke(c)

    def accounts(self, eid: str, app: str) -> dict:
        """{address: connection}: its own calendar or mailbox, and that of the person it works for."""
        out = {}
        for key in (eid + PERSON, eid):            # the same account twice: then it is its own
            c = self.store.connection(key)
            if c and c["status"] == "on" and app in c["can"]:
                out[c["email"] or ("own" if key == eid else "theirs")] = key
        return dict(reversed(out.items()))

    def _revoke(self, c: dict) -> None:
        """Google takes back everything a person gave our app at once, so not while a colleague uses the same mailbox."""
        if c and not self.store.uses(c["email"]) and (key := self._open(c["secret"], c["employee"]).get("refresh")):
            post(REVOKE, {"token": key})

    def forget(self, eid: str) -> None:
        with self.lock:
            self.tokens.pop(eid, None)
            self.tokens.pop(eid + PERSON, None)
            self.lists.pop(eid, None)
            self.trouble.pop(eid, None)
            self.down.pop(eid, None)

    def token(self, key_of: str) -> str:
        with self.lock:
            have = self.tokens.get(key_of)
        if have and have[1] > time.time() + 60:
            return have[0]
        c = self.store.connection(key_of)
        key = self._open(c["secret"], key_of) if c and c["status"] == "on" else {}
        if not key:
            raise GoogleError(GONE)
        got = post(TOKEN, {"grant_type": "refresh_token", "refresh_token": key["refresh"],
                           "client_id": key["id"], "client_secret": key["secret"]})
        if not got.get("access_token"):
            print(f"google {key_of}: {got.get('error')}", flush=True)
            if got.get("error") in ("invalid_grant", "invalid_client", "unauthorized_client"):
                self.store.connection_status(key_of, "ended")
                raise GoogleError(GONE)
            raise GoogleError(AWAY)
        with self.lock:
            self.tokens[key_of] = (got["access_token"], time.time() + int(got.get("expires_in", 3600)))
        return got["access_token"]

    # ---- asking a person ----

    def talking(self, eid: str, mid: int = 0, parts=None) -> None:
        """The office says when an employee is answering someone. Without that there is nobody to ask."""
        with self.lock:
            if parts is not None:
                self.talks[eid] = (mid, parts)
                return
            self.talks.pop(eid, None)
            self.heard.discard(eid)
            left = [n for n, q in self.open.items() if q[0] == eid]
        for n in left:
            self.decide(eid, n, None)

    def overheard(self, eid: str, group: bool) -> None:
        """This message came from a group, where anyone can write: "always" does not count until it is answered, a person presses each time."""
        with self.lock:
            (self.heard.add if group else self.heard.discard)(eid)

    def alone(self, eid: str, work: Alone = None) -> None:
        """The employee works while nobody is in the chat: whatever needs a yes goes into `prepared` and waits there. None: no more."""
        with self.lock:
            self.later.pop(eid, None)
            if work is not None:
                self.later[eid] = work

    def powers(self, eid: str, can: list, theirs: tuple = ()) -> dict:
        """For the Tools page: what a person can allow, and what they have. theirs: what is open in the person's own mailbox, ("mail", "tidy")."""
        return {p: "always" if self.store.may(eid, p) == "always" else "ask" for p, apps in WHERE.items()
                if set(apps) & set(can) or p == "read" and "mail" in theirs or p in ("tidy", "speak") and "tidy" in theirs}

    def allow(self, eid: str, power: str, how: str) -> None:
        if power not in WHERE or how not in ("always", "ask"):
            raise GoogleError("This can't be changed.")
        self.store.allow(eid, power, how)
        if how == "always":                        # the same question may be open more than once: this answers all of them
            with self.lock:
                left = [n for n, q in self.open.items() if q[0] == eid]
            for n in left:
                if self.store.asked(eid, n)["what"].get("power") == power:
                    self.decide(eid, n, True)

    def ask(self, eid: str, what: dict, wait: float = None):
        """-> True, False, or None when nobody answered."""
        with self.lock:
            if eid not in self.talks:
                return None
            mid, parts = self.talks[eid]
            n = self.store.ask(eid, mid, what)
            event = threading.Event()
            self.open[n] = (eid, event)
        parts.put({"ask": self.store.asked(eid, n)})
        if not event.wait(WAIT if wait is None else wait):
            self.decide(eid, n, None)
        said = self.store.asked(eid, n)
        parts.put({"ask": said})
        return {"yes": True, "no": False}.get(said["status"])

    def waits(self, eid: str, n: int) -> bool:
        """Does the employee stand still for this answer?"""
        with self.lock:
            return self.open.get(n, ("",))[0] == eid

    def decide(self, eid: str, n: int, yes) -> bool:
        """The person pressed a button; the first press counts. -> was the question still open?"""
        with self.lock:
            if self.open.get(n, ("",))[0] != eid:
                return False
            _, event = self.open.pop(n)
            self.store.answer(n, "late" if yes is None else "yes" if yes else "no")
        event.set()
        return True

    # ---- Google's servers ----

    async def _ask(self, eid: str, what: dict):
        return await asyncio.get_running_loop().run_in_executor(self.waiting, self.ask, eid, what)

    async def _session(self, eid: str, key: str, server: str, do, refused: list, agreed=False, tool: str = "", args: dict = None):
        import httpx2
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client
        from mcp_types import ElicitResult

        async def form(ctx, params):
            """Google has a question of its own before something goes out, or before reading what came from outside. The person
            gets it, unless they have just said yes to exactly this on our own card, or allowed it always. Always is given to
            Google as always. Where Google offers no such answer, the company's administrator wants every single one asked."""
            schema = getattr(params, "requested_schema", None)
            fields = (schema or {}).get("properties", {})
            if len(fields) != 1:
                return ElicitResult(action="decline")
            (name, field), = fields.items()
            options = field.get("enum") or [o.get("const") for o in field.get("oneOf", [])]
            once = "ALLOW_ONCE" if "ALLOW_ONCE" in options else True if not options and field.get("type") == "boolean" else None
            always = "ALLOW_TOOL_ALWAYS" if "ALLOW_TOOL_ALWAYS" in options else None
            if once is None:
                return ElicitResult(action="decline")
            said, power, work = agreed, power_of(tool), self.later.get(eid)
            if said == "always" and not always:
                said = False
            if not said and work:
                said = power == "read" and work.may_read
                if not said:
                    work.unread.update(str(v) for v in (args or {}).values())
            elif not said and await self._ask(eid, {**question(params.message, power), **({"power": power} if always else {})}):
                said = "now" if always and self.store.may(eid, power) == "always" else True
            if not said:
                return ElicitResult(action="decline")
            return ElicitResult(action="accept", content={name: always if always and said in ("always", "now") else once})

        async def no(r):
            """What Google says when it refuses, such as which service is still switched off."""
            if r.status_code < 400 or r.status_code in (404, 405):       # these two are part of finding out the version
                return
            await r.aread()
            if r.status_code == 401:
                with self.lock:
                    self.tokens.pop(key, None)
            try:
                got = r.json()
                refused.append(str((got[0] if isinstance(got, list) else got)["error"]["message"])[:500])
            except (ValueError, KeyError, TypeError, IndexError):
                refused.append(f"{server}: {r.status_code}")

        token = await asyncio.to_thread(self.token, key)
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=httpx2.Timeout(60, read=120),
                                      event_hooks={"response": [no]}) as http:
            async with Client(streamable_http_client(SERVERS[server], http_client=http), elicitation_callback=form) as c:
                return await do(c)

    async def tools(self, eid: str) -> dict:
        """{name: (server, tool)} of what this employee may use, as Google describes it today."""
        with self.lock:
            have = self.lists.get(eid)
        if have and have[1] > time.time():
            return have[0]
        own = self.store.connection(eid)
        can = [(a, eid) for a in SERVERS if a in own["can"]] if own and own["status"] == "on" else []
        whose = {app: self.accounts(eid, app) for app in WHOSE}
        can += [(app, key) for app, some in whose.items() for key in some.values() if key != eid]
        from mcp_types import Tool
        out, down, why = {}, [], []

        async def every(client):
            got, cursor = [], None
            while True:
                page = await client.list_tools(cursor=cursor)
                got += page.tools
                if not (cursor := page.next_cursor):
                    return got

        async def one(server, key):
            for last in (False, True):             # what Google didn't refuse itself may work a moment later
                refused = []
                try:                               # email may work while the calendar is not switched on yet
                    return await self._session(eid, key, server, every, refused)
                except GoogleError:
                    raise
                except Exception as e:
                    print(f"google {key} {server}: {e!r} {refused}"[:600], flush=True)
                    if refused or last:
                        down.append(server if key == eid else "theirs")
                        why.extend(refused)
                        return None
                    await asyncio.sleep(1)
        ended = None
        for key in dict.fromkeys(key for _, key in can):      # the key once, not once for every app
            try:
                await asyncio.to_thread(self.token, key)
            except GoogleError as e:
                ended, can = e, [(a, k) for a, k in can if k != key]
        if ended and not can:
            raise ended
        for (server, key), theirs in zip(can, await asyncio.gather(*(one(*c) for c in can))):
            if other := sorted(t.name for t in theirs or [] if t.name not in KNOWN[server]):
                print(f"google {server}: not offered: {', '.join(other)}", flush=True)
            for t in theirs or []:
                if key != eid and server == "mail" and t.name not in (WORKS if self._tidies(eid) else LOOKS):
                    continue
                if t.name in KNOWN[server] and (t.name != "download_file_content" or self.settings.computer):
                    out[t.name] = (server, self._ours(t, self._which(eid, server, t.name, whose), server))
        if "get_thread" in out and self.settings.computer:
            out["save_attachments"] = ("mail", self._ours(Tool(name="save_attachments", description="", input_schema=TAKE), self._which(eid, "mail", "save_attachments", whose), "mail"))
        if "search_threads" in out:
            for name, (about, props, need) in mailbox.TOOLS.items():
                out[name] = ("mail", self._ours(Tool(name=name, description=about + mailbox.SEEN * (name == "arrange_emails"), input_schema={"type": "object", "properties": props, "required": need}),
                                                self._which(eid, "mail", name, whose), "mail"))
        if "share_file" in out:
            out["stop_sharing"] = ("drive", Tool(name="stop_sharing", description=ABOUT["stop_sharing"] + note("stop_sharing"), input_schema=STOP))
        with self.lock:
            self.down[eid] = down
            if down:
                self.trouble[eid] = why[0] if why else AWAY
            else:
                self.trouble.pop(eid, None)
            if out or not can:
                self.lists[eid] = (out, time.time() + (30 if down else 600))
        if down and not out:
            raise GoogleError("Google refuses: " + self.trouble[eid])
        return out

    @staticmethod
    def _which(eid: str, server: str, tool: str, whose: dict) -> list:
        """The addresses to choose from."""
        some = whose.get(server, {})
        return list(some) if server == "calendar" or tool in WORKS and set(some.values()) - {eid} else []

    def _tidies(self, eid: str) -> bool:
        """May it do more than read in the mailbox of the person?"""
        return "tidy" in ((self.store.connection(eid + PERSON) or {}).get("can") or [])

    def _ours(self, tool, whose: list = (), server: str = ""):
        """Files go by name: the employee can't type out what is in one."""
        from mcp_types import Tool
        schema = json.loads(json.dumps(tool.input_schema))
        props = schema.get("properties", {})
        files = props.pop("attachments", None) is not None and tool.name in ASK["mail"]
        if tool.name in FIELDS:
            props = schema["properties"] = {f: p for f, p in props.items() if f in FIELDS[tool.name]}
        defs = schema.pop("$defs", {})
        if guest := defs.get("Attendee"):
            guest["properties"] = {f: p for f, p in guest["properties"].items() if f in ("email", "displayName", "optionalAttendee")}
        used, before = {}, None                    # also what is only named inside another one
        while used != before:
            before, seen = used, json.dumps([props, used])
            used = {n: d for n, d in defs.items() if f'"#/$defs/{n}"' in seen}
        if used:
            schema["$defs"] = used
        if files and self.settings.computer:
            props["files"] = {"type": "array", "items": {"type": "string"},
                              "description": "Files to send along, with their path, like /private/offer.pdf."}
        if tool.name == "create_file" and self.settings.computer:
            props["file"] = {"type": "string", "description": "Instead of textContent: the path of a file on your computer, like /private/list.xlsx, to put "
                             "in Drive. Word, Excel and PowerPoint files become Google files, unless disableConversionToGoogleType is true."}
        if whose:
            props["whose"] = {"type": "string", "enum": whose, "description": f"Whose {WHOSE[server][0]}. " + " ".join(
                f"{w}: {'your own.' if n == 0 and len(whose) > 1 else WHOSE[server][1] if n or server == 'mail' else 'the only one.'}"
                for n, w in enumerate(whose)) + (" Left out: your own. Take theirs only when they want it to come from them." if tool.name in AS_THEM else
                                                 " Left out: all of them, one after the other. That is right unless they named one." if tool.name == "search_threads" else "") * (len(whose) > 1)}
        schema["required"] = [r for r in schema.get("required", []) if r in props] + (["whose"] if len(whose) > 1 and tool.name not in AS_THEM | {"search_threads"} else [])
        about = ABOUT.get(tool.name) or (tool.description or "")[:4500]
        return Tool(name=tool.name, description=about + note(tool.name), input_schema=schema)

    def do(self, eid: str, name: str, args: dict) -> tuple:
        """What was prepared earlier, after the person's yes."""
        if name in books.OURS:
            return self.books.do(eid, name, args)
        return asyncio.run(self.use(eid, name, args, True))

    async def use(self, eid: str, name: str, args: dict, agreed=False) -> tuple:
        """agreed: True, the person said yes to exactly this; "always", they allow it without being asked; "now", both.
        -> (the answer in text, did it go wrong)"""
        have = await self.tools(eid)
        if name not in have:
            return NONE, True
        server, tool = have[name]
        if extra := sorted(set(args) - set(tool.input_schema.get("properties", {})) - ({"messages"} if agreed is True else set())):
            return f"Unknown: {', '.join(extra)}.", True
        send, key = dict(args), eid
        if "whose" in tool.input_schema.get("properties", {}):
            some, whose = self.accounts(eid, server), send.pop("whose", None)
            if name == "search_threads" and not whose and len(some) > 1 and not send.get("pageToken"):
                return await self._in_both(eid, args, some, agreed)
            if not whose and name in AS_THEM and eid in some.values():
                whose = next(w for w, k in some.items() if k == eid)
            if whose not in some and (whose or len(some) != 1):
                return f"Say whose {WHOSE[server][0]}: {' or '.join(some)}.", True
            key = some[whose] if whose else next(iter(some.values()))
            if server == "mail" and key != eid and agreed is not True:          # True: they said yes to it, in that very chat
                if (now := self.later.get(eid)) and now.box == key:
                    if not self._came_in(now, name, args):
                        return ONLY_THESE, True
                elif not self._its_owner(eid, key):
                    return NOT_HERE, True
            if server == "mail" and key != eid and name not in LOOKS and not self._tidies(eid):
                return ONLY_READ.format(self.signing.link(eid).replace("/signing", "/calendar")), True
            if server == "mail" and name in WORKS - LOOKS:                    # what waits for a yes is about this mailbox, whatever is connected by then
                args = {**args, "whose": next(w for w, k in some.items() if k == key)}
        if files := send.pop("files", None):
            send["attachments"] = await asyncio.to_thread(self._files, eid, files)
        if (name in FILE or name == "create_file") and reaches_out(args):
            return FETCHES, True
        if file := send.pop("file", None):
            f, = await asyncio.to_thread(self._files, eid, [file])
            if await asyncio.to_thread(file_reaches_out, base64.b64decode(f["content"])):
                return FETCHES, True
            send = {**send, "base64Content": f["content"], "contentMimeType": f["mimeType"]}
        work, power = self.later.get(eid), "speak" if name == "send_message" and key != eid else power_of(name)
        # What came in from outside set this off: then nothing is done at once but reading, and answering whoever wrote.
        asked = work is None or work.asked
        agreed = agreed or asked and await self._at_once(eid, name, args)
        if not agreed and self.store.may(eid, power) == "always" and eid not in self.heard and (asked or power == "read" or not work.box and self._an_answer(eid, name, args, work.mails)):
            agreed = "always"
            if name in FILE and "requests" in args and not readable(args["requests"]):
                return UNSEEN, True
        if not agreed and name in READS and self.store.may(eid, "read") == "ask" and not await self._may_look(eid, args):
            return UNREAD, True
        if name in mailbox.TOOLS:
            return await self._tidy(eid, key, name, args, agreed, work)
        if not agreed and (name in ASK[server] or name in FILE):
            shown, about = dict(args), None
            if server == "mail":
                shown = {**{f: v for f, v in shown.items() if f != "whose"}, **({"sender": args["whose"]} if len(self.accounts(eid, server)) > 1 and "whose" in args else {})}
            if name in FILE and "requests" in args and not readable(args["requests"]):
                return UNSEEN, True
            for field in ("fileId", FILE.get(name), "parentId"):     # a file's number says nothing either
                if shown.get(field):
                    now, bad = await self.use(eid, "get_file_metadata", {"fileId": shown[field]})
                    title = self._read(now).get("title")
                    if bad or not title:
                        return now if bad else MISSING, True
                    if field == "parentId":
                        shown[field] = title
                    else:
                        about = {"file": title}
                        shown.pop(field)
            if args.get("eventId") and "get_event" in have:        # a number says nothing: show which meeting it is
                now, bad = await self.use(eid, "get_event", {f: args[f] for f in ("eventId", "calendarId", "whose") if f in args})
                if bad:
                    return now, True
                about = self._event(now)
            if name == "share_file" and self._outside(eid, args.get("emailAddress")):
                shown["outside"] = "yes"
            what = {**card(name, shown, about), "power": power}
            if work:
                return self._wait(work, what, name, args)
            said = await self._ask(eid, what)
            agreed = "now" if said and self.store.may(eid, power) == "always" else said
            if not said:
                return NO if said is False else LATE, True
        if name == "stop_sharing":
            return await asyncio.to_thread(self._stop, eid, str(args.get("fileId")), str(args.get("who")))
        if name == "save_attachments":
            return await asyncio.to_thread(self._take, eid, key, str(args.get("threadId") or ""), [str(n) for n in args.get("names") or []])
        r = await self._session(eid, key, server, lambda c: c.call_tool(name, send), [], agreed, name, args)
        if work and r.is_error and agreed == "always" and power != "read" and set(map(str, args.values())) <= work.unread:
            return self._wait(work, card(name, args), name, args)          # Google wants a yes for this one
        text = "\n".join(p.text for p in r.content if getattr(p, "text", None))
        if not text and r.structured_content:
            text = json.dumps(r.structured_content, ensure_ascii=False)
        if name == "download_file_content" and not r.is_error:
            return await asyncio.to_thread(self._keep, eid, self._read(text))
        if name in READS and not r.is_error:
            self.internet.saw(eid, text)                   # a link in it can be opened now: nobody has to copy it into the chat
        if name in ("create_file", "copy_file") and not r.is_error and (made := self._read(text)).get("id"):
            self.store.make(eid, str(made["id"]), *self._named(made, args.get("title")))
        return (text if len(text) <= MOST else text[:MOST] + "\n[The rest was too long and is left out.]") or "Done.", bool(r.is_error)

    async def _tidy(self, eid: str, key: str, name: str, args: dict, agreed, work) -> tuple:
        """Labels, archive, spam, trash and mailing lists (portal/mailbox.py). use() has checked that the employee may be in this mailbox now."""
        box, run = mailbox.Mailbox(self, key), asyncio.to_thread
        try:
            if name == "inbox_overview":
                return await run(box.overview, args), False
            if work and not work.asked:
                return BY_MAIL, True
            if name == "unsubscribe":
                text, pages = await run(box.unsubscribe, args)
                self.internet.saw(eid, "\n".join(pages))
                return text, False
            plan = await run(box.plan, args) if name == "arrange_emails" else {}
            grave = next((x for x in mailbox.GRAVE if x in plan.get("do", ())), "") or "delete_label" * (args.get("delete") is True)
            if grave and agreed is not True and not (self.store.may(eid, "tidy") == "always" and eid not in self.heard):
                address = (self.store.connection(key) or {}).get("email") or ""
                lines = [["emails", str(len(plan["ids"]))], ["senders", await run(box.senders, plan["ids"])]] if plan else [["label", str(args.get("label"))]]
                what = {"tool": {"trash": "trash_emails", "spam": "spam_emails"}.get(grave, grave), "lines": [["mailbox", address], *lines], "text": "", "power": "tidy"}
                if work:
                    return self._wait(work, what, name, {**{f: v for f, v in args.items() if f not in ("threadIds", "search")}, **({"messages": plan["ids"]} if plan else {})})
                said = await self._ask(eid, what)
                if not said:
                    return NO if said is False else LATE, True
            return await run(box.arrange, plan, args) if plan else await run(box.change_label, args), False
        except mailbox.Not as e:
            return str(e), True
        except urllib.error.HTTPError as e:
            print(f"google {key} {name}: {e.code}", flush=True)
            return f"Google refused ({e.code}). It was NOT done.", True

    @staticmethod
    def _read(text: str) -> dict:
        try:
            got = json.loads(text)
        except ValueError:
            return {}
        got = got.get("file", got) if isinstance(got, dict) else {}
        return got if isinstance(got, dict) else {}

    @staticmethod
    def _wait(work: Alone, what: dict, name: str, args: dict) -> tuple:
        if len(work.prepared) >= 10:
            return FULL, True
        work.prepared.append((what, (name, args)))
        return READY, False

    async def _may_look(self, eid: str, args: dict) -> bool:
        """The person wants to be asked before it reads: once for every answer it writes, not for every email."""
        if work := self.later.get(eid):
            if not work.may_read:
                work.unread.update(map(str, args.values()))
            return work.may_read
        with self.lock:
            mid = self.talks.get(eid, (0,))[0]
            if mid and self.looks.get(eid) == mid:
                return True
        said = await self._ask(eid, {"tool": "read", "lines": [], "text": "", "power": "read"})
        if said:
            with self.lock:
                self.looks[eid] = mid
        return bool(said)

    @staticmethod
    def _came_in(work: Alone, name: str, args: dict) -> bool:
        """New email in the mailbox of the person: the employee opens what came in, and prepares answers. A stranger's words can't send it looking through the rest."""
        given = {m[f] for m in work.mails for f in ("threadId", "messageId")}
        asks = [str(args[f]) for f in ("threadId", "messageId", "replyThreadId") if args.get(f)]
        return name in ("get_thread", "get_message", "save_attachments", "send_message") and bool(asks) and set(asks) <= given

    async def _in_both(self, eid: str, args: dict, some: dict, agreed) -> tuple:
        """Nobody said which mailbox: then it is looked up in all that the employee may see now, so that "nothing came in" is never said after one."""
        out, bad = [], []
        for address, key in some.items():
            text, wrong = await self.use(eid, "search_threads", {**args, "whose": address}, agreed)
            out.append(f"{'Your own mailbox' if key == eid else 'The mailbox'} {address}:\n{text}")
            bad.append(wrong)
            if text in (UNREAD, LATE):
                break
        return "\n\n".join(out), all(bad)

    def _an_answer(self, eid: str, name: str, args: dict, mails: list) -> bool:
        """Does this email go only to who wrote in that conversation, and to the person here, with no file on it?"""
        wrote = {parseaddr(m["from"])[1].lower() for m in mails if m["threadId"] == args.get("replyThreadId")}
        to = {str(a).strip().lower() for f in ("to", "cc", "bcc") for a in ([args[f]] if isinstance(args.get(f), str) else args.get(f) or [])}
        return name == "send_message" and bool(to) and not args.get("files") and to <= (wrote | {self._person(eid)}) - {""}

    async def _at_once(self, eid: str, name: str, args: dict) -> bool:
        """What would wait for a yes elsewhere, but not in a file of the employee's own: working in it, giving it to the person
        it works for (at the address they signed in to Google with themselves), and closing it."""
        if name in FILE:
            return await self._private(eid, args.get(FILE[name]))
        if name == "stop_sharing":
            return self.store.made(eid, str(args.get("fileId")))
        return (name == "share_file" and self._person(eid) == str(args.get("emailAddress")).lower()
                and args.get("role") in ("reader", "commenter", "writer") and await self._private(eid, args.get("fileId")))

    def _its_owner(self, eid: str, key: str) -> bool:
        """The office's mailbox belongs to the company, like every tool: is the employee with somebody who manages it, and with nobody else? Not in a group, and not because an
        email came in. When whoever connected it doesn't work here any more it is closed, until somebody else connects it."""
        who, work = self.alone_with(eid), self.later.get(eid)
        return bool(who) and self._manages(eid, who) and self._works_here(eid, self.whose(eid)) and (work is None or work.asked)

    def whose(self, eid: str) -> str:
        """The person who connected their own mailbox and calendar here; "" when nobody did."""
        c = self.store.connection(eid + PERSON)
        return self._open(c["secret"], c["employee"]).get("by") or "" if c else ""

    def tell(self, eid: str, theirs: bool, person: str) -> None:
        """Who hears of new email: one of those who manage the employee."""
        if not self._manages(eid, person) or not self.store.connection(eid + PERSON * theirs):
            raise GoogleError("Not a valid request.")
        self.store.told_to(eid + PERSON * theirs, person)

    def _works_here(self, eid: str, person: str) -> bool:
        who, e = self.store.person(person), self.store.employee(eid)
        return bool(who and e) and who["account"] == e["account"]

    def _manages(self, eid: str, person: str) -> bool:
        return self._works_here(eid, person) and self.store.person(person)["role"] == "admin"

    def _person(self, eid: str) -> str:
        return ((self.store.connection(eid + PERSON) or {}).get("email") or "").lower()

    def _outside(self, eid: str, address) -> bool:
        """Is this address of another company?"""
        home = ((self.store.connection(eid) or {}).get("email") or "").lower().split("@")[-1]
        return bool(home) and str(address).lower().split("@")[-1] != home

    @staticmethod
    def _named(file: dict, title: str = "") -> tuple:
        """-> (its name, a link that opens it, whatever kind of file it is)"""
        kind = {"document": "document", "spreadsheet": "spreadsheets", "presentation": "presentation"}.get(str(file.get("mimeType")).rpartition(".")[2])
        at = urllib.parse.quote(str(file["id"]), safe="")
        return (" ".join(str(file.get("title") or file.get("name") or title or "").split())[:200],
                f"https://docs.google.com/{kind}/d/{at}/edit" if kind else f"https://drive.google.com/open?id={at}")

    def name_files(self, eid: str) -> bool:
        """Files from before we wrote down their names. -> is there a new name?"""
        new = False
        for f in reversed(self.store.files(eid)):
            if not f["name"]:
                try:
                    got = self.web(eid, f"{DRIVE}/{urllib.parse.quote(f['file'], safe='')}?fields=id,name,mimeType&supportsAllDrives=true")
                    self.store.make(eid, f["file"], *self._named(got))
                    new = True
                except (GoogleError, OSError, ValueError, KeyError) as x:
                    print(f"file name {eid}: {x!r}"[:200], flush=True)
        return new

    async def _private(self, eid: str, file) -> bool:
        """Did the employee make this file, and can nobody but the person it works for open it too? When in doubt: no."""
        if not file or not self.store.made(eid, str(file)):
            return False
        text, bad = await self.use(eid, "get_file_permissions", {"fileId": file})
        who = self._read(text).get("permissions")
        person = self._person(eid)
        return not bad and isinstance(who, list) and bool(who) and all(
            isinstance(w, dict) and (str(w.get("role")).lower() == "owner" or bool(person) and str(w.get("emailAddress")).lower() == person)
            for w in who)

    def web(self, eid: str, url: str, method: str = "GET", body: dict = None) -> dict:
        """Google's ordinary web interface, for the little that its servers for employees don't have."""
        head = {"Authorization": f"Bearer {self.token(eid)}", "Accept": "application/json", **({"Content-Type": "application/json"} if body is not None else {})}
        with urllib.request.urlopen(urllib.request.Request(url, None if body is None else json.dumps(body).encode(), head, method=method), timeout=30) as got:
            return json.loads(got.read() or b"{}")

    def _stop(self, eid: str, file: str, who: str) -> tuple:
        """Takes access away, at Drive itself."""
        at = f"{DRIVE}/{urllib.parse.quote(file, safe='')}/permissions"
        try:
            have = self.web(eid, at + "?supportsAllDrives=true&pageSize=100&fields=permissions(id,type,role,emailAddress)").get("permissions", [])
            gone = [p for p in have if (p.get("type") == "anyone" if who == OPEN else str(p.get("emailAddress")).lower() == who.lower())]
            if not gone:
                return NOT_SHARED, True
            if any(p.get("role") == "owner" for p in gone):
                return OWNER, True
            for p in gone:
                self.web(eid, f"{at}/{urllib.parse.quote(p['id'], safe='')}?supportsAllDrives=true", "DELETE")
        except urllib.error.HTTPError as e:
            try:
                why = json.loads(e.read())["error"]["message"]
            except (ValueError, KeyError, TypeError):
                why = str(e.code)
            return f"Google refused. It was NOT done: {why[:300]}", True
        except (OSError, ValueError, KeyError) as e:
            return f"Google can't be reached right now. It was NOT done, or not all of it: {type(e).__name__}", True
        return CLOSED, False

    def _keep(self, eid: str, got: dict) -> tuple:
        """A file from Drive goes into the employee's own folder; what is in it would only fill the employee's head."""
        try:
            data = base64.b64decode(got["content"], validate=True)
        except (KeyError, TypeError, ValueError):
            return EMPTY, True
        if len(data) > LARGE:
            return "This file is too big. Up to 25 MB.", True
        name, kind = str(got.get("title") or "file"), str(got.get("mimeType") or "")
        end = OFFICE.get(kind) or mimetypes.guess_extension(kind) or ""
        name += "" if not end or name.lower().endswith(end) or mimetypes.guess_type(name)[0] == kind else end
        return f"Saved in your own folder: /private/{self.folders.own(self.store.employee(eid)).add(name, data)}", False

    def _take(self, eid: str, key: str, thread: str, names: list) -> tuple:
        """The files on the emails of one conversation go into the employee's own folder. key: whose mailbox it is in; `use` has checked that she may look there now."""
        at, q = f"{inbox.GMAIL}/messages", lambda x: urllib.parse.quote(str(x), safe="")
        found, within, done, failed = {}, [], [], []

        def look(part: dict, mail: str) -> None:
            body, name = part.get("body") or {}, str(part.get("filename") or "")
            head = {h["name"].lower(): h["value"].lower() for h in part.get("headers") or []}
            if name and str(part.get("mimeType")).startswith("image/") and head.get("content-disposition", "").startswith("inline") and name not in names:
                within.append(name)                    # a logo in somebody's signature
            elif name:
                found[name] = (mail, body, str(part.get("mimeType") or ""))        # the newest one of this name: they come in order
            for p in part.get("parts") or []:
                look(p, mail)
        try:
            for m in self.web(key, f"{inbox.GMAIL}/threads/{q(thread)}?format=full").get("messages", []):
                look(m.get("payload") or {}, m["id"])
            if lost := [n for n in names if n not in found]:
                return f"Not on these emails: {', '.join(lost)}. There is: {', '.join([*found, *within]) or 'no file'}. Nothing was saved.", True
            for name, (mail, body, kind) in list(found.items())[:20]:
                if names and name not in names:
                    continue
                if int(body.get("size") or 0) > LARGE:
                    failed.append(f"{name}: too big, up to 25 MB")
                    continue
                data = body.get("data") or self.web(key, f"{at}/{q(mail)}/attachments/{q(body.get('attachmentId'))}").get("data") or ""
                try:
                    where = self.folders.own(self.store.employee(eid)).add(name, base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
                    done.append(f"/private/{where}")
                except ValueError as e:
                    failed.append(f"{name}: {e}")
        except urllib.error.HTTPError as e:
            print(f"google {key} save_attachments: {e.code}", flush=True)
            return ("There is no such conversation in this mailbox." if e.code in (400, 404) else f"Google refused ({e.code}).") + (f" Saved before that: {', '.join(done)}." if done else " Nothing was saved."), True
        except OSError as e:
            return f"Google can't be reached right now ({type(e).__name__})." + (f" Saved before that: {', '.join(done)}." if done else " Nothing was saved."), True
        said = [f"Saved in your own folder: {', '.join(done)}"] * bool(done) + [f"NOT saved: {'; '.join(failed)}"] * bool(failed) + [f"Pictures inside the text, not saved: {', '.join(within)}"] * bool(within)
        return "\n".join(said) or NO_FILES, not done

    @staticmethod
    def _event(text: str) -> dict:
        try:
            e = json.loads(text)
            e = e.get("event", e)
            when = lambda x: (x or {}).get("dateTime") or (x or {}).get("date") or "" if isinstance(x, dict) or not x else str(x)
            got = {"summary": e.get("summary") or "", "start": when(e.get("start") or e.get("startTime")),
                   "attendees": plain([a.get("email", "") for a in e.get("attendees") or []]), "recurrenceData": plain(e.get("recurrence") or "")}
        except (ValueError, AttributeError):
            got = {}
        return {f: v for f, v in got.items() if v} or {"summary": text[:300]}

    def _files(self, eid: str, names: list) -> list:
        out, size = [], 0
        for n in names[:10]:
            folder, path = self.folders.find(eid, str(n))
            with folder.open(path) as f:
                data = f.read(18_000_001 - size)
            size += len(data)
            if size > 18_000_000:                  # Google takes 25 MB, and sending makes files a third bigger
                raise GoogleError(BIG)
            out.append({"filename": str(n).split("/")[-1], "mimeType": KINDS.get("." + str(n).rpartition(".")[2].lower()) or mimetypes.guess_type(str(n))[0] or "application/octet-stream",
                        "content": base64.b64encode(data).decode()})
        return out

    # ---- the gate Hermes talks to ----

    def key_for(self, eid: str) -> str:
        """A new key each time the employee starts; the old one stops working."""
        key = secrets.token_urlsafe(32)
        with self.lock:
            self.keys = {k: e for k, e in self.keys.items() if e != eid}
            self.keys[key] = eid
        return key

    def _who(self, ctx) -> str:
        key = ctx.request.headers.get("authorization", "").removeprefix("Bearer ") if ctx.request else ""
        with self.lock:
            eid = self.keys.get(key)
        if not eid:
            raise PermissionError("unknown key")
        return eid

    def open_gate(self) -> int:
        """Listens on this machine only, on a port of its own: the web can't reach it. -> the port"""
        with self.lock:
            if self.port:
                return self.port
            import uvicorn
            from mcp.server.lowlevel import Server
            from mcp_types import CallToolResult, ImageContent, ListToolsResult, TextContent, Tool

            def counter(ctx) -> str:
                """The same gate has more counters: Google and the books, for who is connected, and the clock, the folders and the internet, for everyone."""
                return ctx.request.headers.get("counter") or "google"
            ours = {"clock": clock.TOOLS, "skillmaker": howto.TOOLS, "folders": folders.TOOLS, "internet": internet.TOOLS, "books": books.TOOLS, "signing": signing.TOOLS, "browser": browser.TOOLS}

            async def listed(ctx, params):
                if self._who(ctx) and counter(ctx) in ours:
                    return ListToolsResult(tools=[Tool(name=n, description=about, input_schema={"type": "object", "properties": props, "required": need})
                                                  for n, about, props, need in ours[counter(ctx)]])
                return ListToolsResult(tools=[t for _, t in (await self.tools(self._who(ctx))).values()])

            async def called(ctx, params):
                eid, seen = self._who(ctx), []
                try:
                    if counter(ctx) not in ("clock", "internet") and self.limited(eid):
                        text, bad = LIMITED, True
                    elif counter(ctx) == "folders":
                        text, bad = self.folders.use(eid, params.name, params.arguments or {})
                    elif counter(ctx) == "internet":
                        text, bad = await asyncio.to_thread(self.internet.use, eid, params.name, params.arguments or {})
                    elif counter(ctx) == "books":  # a question may stay open for minutes: with the other questions, not in anybody's way
                        text, bad = await asyncio.get_running_loop().run_in_executor(self.waiting, self.books.use, eid, params.name, params.arguments or {})
                    elif counter(ctx) == "skillmaker":
                        text, bad = await asyncio.get_running_loop().run_in_executor(self.waiting, self.skillmaker, eid, params.name, params.arguments or {})
                    elif counter(ctx) == "signing":
                        text, bad = await asyncio.get_running_loop().run_in_executor(self.waiting, self.signing.use, eid, params.name, params.arguments or {})
                    elif counter(ctx) == "browser":
                        text, bad, *seen = await asyncio.get_running_loop().run_in_executor(self.waiting, self.browser.see, eid, params.name, params.arguments or {})
                    elif counter(ctx) == "clock":
                        text, bad = self.clock.use(eid, params.name, params.arguments or {}, time.time())
                    else:
                        text, bad = await self.use(eid, params.name, params.arguments or {})
                except ValueError as e:            # ours, or a file that is not there
                    text, bad = str(e), True
                except Exception as e:
                    print(f"google {eid} {params.name}: {e!r}"[:600], flush=True)
                    text, bad = {"books": "iFreelance", "signing": "The signing tool", "browser": "The browser", "skillmaker": "The try-out"}.get(counter(ctx), "Google") + " didn't answer. It is not known whether it was done: look before you try again.", True
                # Hermes shows no picture with an error, and a step that didn't work is just when she has to look.
                return CallToolResult(content=[TextContent(type="text", text=text), *(ImageContent(type="image", data=x, mime_type="image/jpeg") for x in seen if x)], is_error=bad and not any(seen))

            app = Server("google", on_list_tools=listed, on_call_tool=called).streamable_http_app(
                json_response=True, stateless_http=True)

            async def door(scope, receive, send):
                """There is nothing to listen to here, only questions to answer. Said at once: Hermes asks for it at every start, and waited five seconds."""
                if scope["type"] == "http" and scope["method"] != "POST":
                    await send({"type": "http.response.start", "status": 405, "headers": [(b"allow", b"POST"), (b"content-length", b"0")]})
                    return await send({"type": "http.response.body", "body": b""})
                await app(scope, receive, send)

            s = socket.socket()
            s.bind(("127.0.0.1", 0))
            s.listen(64)
            self.port = s.getsockname()[1]
            self.server = uvicorn.Server(uvicorn.Config(door, log_level="warning", timeout_graceful_shutdown=2))
            threading.Thread(target=self.server.run, kwargs={"sockets": [s]}, daemon=True).start()
            return self.port

    def close(self) -> None:
        for n, (eid, _) in list(self.open.items()):
            self.decide(eid, n, None)
        self.waiting.shutdown(wait=False, cancel_futures=True)
        self.browser.close()
        if self.server:
            self.server.should_exit = True
