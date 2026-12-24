"""An employee's Google account: email and calendar, through Google's own MCP servers for Workspace.

    Hermes  ->  this gate (127.0.0.1)  ->  gmailmcp.googleapis.com, calendarmcp.googleapis.com

Hermes never gets the Google keys: it only knows the gate, by a key that is worth nothing elsewhere. The gate
decides what goes through. Reading and drafts do. What other people would notice (an email, a meeting) waits until
a person here presses yes on exactly those words, whatever the employee was told or talked into. A tool that is not
named below does not exist for the employee, so a new one at Google changes nothing here."""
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

from cryptography.fernet import Fernet, InvalidToken

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
SERVERS = {"mail": "https://gmailmcp.googleapis.com/mcp/v1", "calendar": "https://calendarmcp.googleapis.com/mcp/v1"}
SCOPE = "https://www.googleapis.com/auth/"
SCOPES = {"mail": ["gmail.modify"],
          "calendar": ["calendar.events", "calendar.calendarlist.readonly", "calendar.events.freebusy"]}

# Goes through at once: it reads, or stays inside the person's own mailbox.
FREE = {"mail": {"search_threads", "get_thread", "get_message", "list_labels", "list_drafts", "get_draft", "create_draft",
                 "update_draft"},
        "calendar": {"list_calendars", "list_events", "search_events", "get_event", "suggest_time"}}
# Waits for a person. Google's `reply` and `forward` are left out: they name a message by its number, so nobody
# could see on the page what would go out. send_message says it all, and can answer in the same thread.
ASK = {"mail": {"send_message"}, "calendar": {"create_event", "update_event", "delete_event", "respond_to_event"}}
# And of those, only the fields a person can check on the page: no "send draft 17", no web page with something hidden in it.
FIELDS = {"send_message": ("to", "cc", "bcc", "subject", "body", "replyThreadId"),
          "create_event": ("summary", "startTime", "endTime", "allDay", "timeZone", "attendees", "location", "description",
                           "addGoogleMeetUrl", "recurrenceData", "calendarId"),
          "update_event": ("eventId", "calendarId", "summary", "startTime", "endTime", "allDay", "timeZone", "addedAttendees",
                           "removedAttendeeEmails", "location", "description", "addGoogleMeetUrl"),
          "delete_event": ("eventId", "calendarId"),
          "respond_to_event": ("eventId", "calendarId", "responseStatus", "responseComment")}
WAIT = 600                                  # seconds a question stays open
MOST = 60_000                               # letters of one answer from Google that the employee gets


# For the employee's eyes only.
GONE = "The connection to Google has ended. A person has to connect it again on the Tools page."
BIG = "The files are too big for one email."
NONE = "There is no such tool."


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


def plain(v) -> str:
    """Any value as words a person can read, with nothing left out."""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, list):
        return ", ".join(map(plain, v))
    if isinstance(v, dict):
        return " ".join(plain(x) if f in ("email", "dateTime", "date", "timeZone") else f"{f}: {plain(x)}" for f, x in v.items())
    return str(v)


def card(tool: str, args: dict, about: dict = None) -> dict:
    """What the person sees before saying yes: everything that would go out, nothing left unsaid."""
    lines, text = [], ""
    for name, v in args.items():
        if v in (None, "", [], {}):
            continue
        if name in ("body", "description") and isinstance(v, str):
            text += ("\n\n" if text else "") + v
        else:
            lines.append([name, plain(v)])
    return {"tool": tool, "lines": lines, "text": text, **({"about": about} if about else {})}


class Google:
    def __init__(self, store, settings, folder):
        self.store, self.settings, self.folder = store, settings, folder
        self.box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.key.encode()).digest())) if settings.key else None
        self.lock = threading.Lock()
        self.begun, self.tokens, self.lists = {}, {}, {}   # sign-ins under way; keys for an hour; Google's tools
        self.keys, self.talks, self.open = {}, {}, {}      # gate key -> employee; employee -> its answer; questions
        self.trouble = {}                                  # employee -> why Google does not work, for the Tools page
        self.waiting = concurrent.futures.ThreadPoolExecutor(64, "ask")    # each open question holds one thread
        self.port, self.server = 0, None

    @property
    def on(self) -> bool:
        return self.box is not None

    def _seal(self, d: dict) -> str:
        return self.box.encrypt(json.dumps(d).encode()).decode()

    def _open(self, text: str) -> dict:
        try:
            return json.loads(self.box.decrypt(text.encode())) if text else {}
        except InvalidToken:
            return {}

    # ---- connecting ----

    def client(self) -> dict:
        """The product's own Google app, one for every company; {} until we have set it."""
        return self._open(self.store.google_app()) if self.on else {}

    def may_set(self, word: str) -> bool:
        """Our link opens until it has been used once. A new word in the settings makes a new link."""
        ours = self.settings.google_setup
        return bool(self.on and ours and secrets.compare_digest(word.encode(), ours.encode()) and self.client().get("word") != ours)

    def set_client(self, cid: str, secret: str) -> None:
        cid, secret = cid.strip(), secret.strip()
        if not cid.endswith(".apps.googleusercontent.com") or not 10 < len(secret) < 200 or len(cid) > 200:
            raise GoogleError("The client ID ends with .apps.googleusercontent.com, and the secret is next to it.")
        self.store.set_google_app(self._seal({"id": cid, "secret": secret, "word": self.settings.google_setup}))

    def begin(self, eid: str, account: str, back: str) -> str:
        """-> the address at Google where the person says yes."""
        state, proof = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with self.lock:
            self.begun = {s: b for s, b in self.begun.items() if b[4] > time.time()}
            self.begun[state] = (eid, account, back, proof, time.time() + 900)
        return AUTH + "?" + urllib.parse.urlencode({
            "client_id": self.client()["id"], "redirect_uri": back, "response_type": "code", "state": state,
            "scope": " ".join(["openid", "email", *(SCOPE + s for some in SCOPES.values() for s in some)]),
            "access_type": "offline", "prompt": "consent select_account", "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("=")})

    def back(self, account: str, state: str) -> tuple:
        """Google sent the person back: what was begun, once, and only for the company that began it."""
        with self.lock:
            b = self.begun.pop(state, None)
        return b if b and b[1] == account and b[4] > time.time() else None

    def finish(self, begun: tuple, code: str) -> None:
        eid, account, back, proof, _ = begun
        app = self.client()
        got = post(TOKEN, {"grant_type": "authorization_code", "code": code, "redirect_uri": back, "code_verifier": proof,
                           "client_id": app.get("id", ""), "client_secret": app.get("secret", "")})
        if not got.get("refresh_token"):
            print(f"google {eid}: no key: {got.get('error')}", flush=True)
            raise GoogleError("Google didn't accept the client secret. Please check it and try again."
                              if got.get("error") == "invalid_client" else "Google didn't connect. Please try again.")
        given = set(got.get("scope", "").split())
        can = [w for w, some in SCOPES.items() if all(SCOPE + s in given for s in some)]
        if not can:
            raise GoogleError("Email and calendar were not ticked at Google. Please connect again and tick them.")
        try:                                       # straight from Google over TLS, so the signature adds nothing
            part = got["id_token"].split(".")[1]
            email = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["email"]
        except (KeyError, IndexError, ValueError):
            email = ""
        old = self.store.connection(eid)
        self.store.connect(eid, email, can, self._seal({"refresh": got["refresh_token"], **app}))
        self.forget(eid)
        self._revoke(old)

    def check(self, eid: str) -> None:
        """Right after connecting: does Google really let us in? If not, `trouble` says why on the Tools page."""
        try:
            asyncio.run(self.tools(eid))
        except Exception as e:
            print(f"google {eid}: {e!r}"[:400], flush=True)

    def connected(self, eid: str) -> bool:
        c = self.store.connection(eid) if self.on else None
        return bool(c and c["status"] == "on")

    def disconnect(self, eid: str) -> None:
        c = self.store.connection(eid)
        self.store.disconnect(eid)
        self.forget(eid)
        self._revoke(c)

    def _revoke(self, c: dict) -> None:
        """Google takes back everything a person gave our app at once, so not while a colleague uses the same mailbox."""
        if c and not self.store.uses(c["email"]) and (key := self._open(c["secret"]).get("refresh")):
            post(REVOKE, {"token": key})

    def forget(self, eid: str) -> None:
        with self.lock:
            self.tokens.pop(eid, None)
            self.lists.pop(eid, None)
            self.trouble.pop(eid, None)

    def token(self, eid: str) -> str:
        with self.lock:
            have = self.tokens.get(eid)
        if have and have[1] > time.time() + 60:
            return have[0]
        c = self.store.connection(eid)
        key = self._open(c["secret"]) if c and c["status"] == "on" else {}
        if not key:
            raise GoogleError(GONE)
        got = post(TOKEN, {"grant_type": "refresh_token", "refresh_token": key["refresh"],
                           "client_id": key["id"], "client_secret": key["secret"]})
        if not got.get("access_token"):
            print(f"google {eid}: {got.get('error')}", flush=True)
            if got.get("error") in ("invalid_grant", "invalid_client", "unauthorized_client"):
                self.store.connection_status(eid, "ended")
                raise GoogleError(GONE)
            raise GoogleError("Google can't be reached right now.")
        with self.lock:
            self.tokens[eid] = (got["access_token"], time.time() + int(got.get("expires_in", 3600)))
        return got["access_token"]

    # ---- asking a person ----

    def talking(self, eid: str, mid: int = 0, parts=None) -> None:
        """The office says when an employee is answering someone. Without that there is nobody to ask."""
        with self.lock:
            if parts is not None:
                self.talks[eid] = (mid, parts)
                return
            self.talks.pop(eid, None)
            left = [n for n, q in self.open.items() if q[0] == eid]
        for n in left:
            self.decide(eid, n, None)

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

    async def _session(self, eid: str, server: str, do, refused: list):
        import httpx2
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client
        from mcp_types import ElicitResult

        async def form(ctx, params):
            """Google has a question of its own before something goes out. The person gets it in Google's words."""
            schema = getattr(params, "requested_schema", None)
            fields = (schema or {}).get("properties", {})
            if len(fields) != 1:
                return ElicitResult(action="decline")
            (name, field), = fields.items()
            options = field.get("enum") or [o.get("const") for o in field.get("oneOf", [])]
            yes = sorted((o for o in options if str(o).upper().startswith("ALLOW")), key=lambda o: "ONCE" not in str(o).upper())
            if not yes and field.get("type") != "boolean":
                return ElicitResult(action="decline")
            said = await self._ask(eid, {"tool": "google", "lines": [], "text": params.message})
            return ElicitResult(action="accept", content={name: yes[0] if yes else True}) if said else ElicitResult(action="decline")

        async def no(r):
            """What Google says when it refuses, such as which service is still switched off."""
            if r.status_code < 400 or r.status_code in (404, 405):       # these two are part of finding out the version
                return
            await r.aread()
            if r.status_code == 401:
                with self.lock:
                    self.tokens.pop(eid, None)
            try:
                got = r.json()
                refused.append(str((got[0] if isinstance(got, list) else got)["error"]["message"])[:500])
            except (ValueError, KeyError, TypeError, IndexError):
                refused.append(f"{server}: {r.status_code}")

        token = await asyncio.to_thread(self.token, eid)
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
        out, refused, last, c = {}, [], None, self.store.connection(eid)

        async def every(client):
            got, cursor = [], None
            while True:
                page = await client.list_tools(cursor=cursor)
                got += page.tools
                if not (cursor := page.next_cursor):
                    return got
        for server in (c["can"] if c and c["status"] == "on" else []):
            try:                                   # email may work while the calendar is not switched on yet
                theirs = await self._session(eid, server, every, refused)
            except GoogleError:
                raise
            except Exception as e:
                last = e
                continue
            known = FREE[server] | ASK[server]
            if other := sorted(t.name for t in theirs if t.name not in known):
                print(f"google {server}: not offered: {', '.join(other)}", flush=True)
            for t in theirs:
                if t.name in known:
                    out[t.name] = (server, self._ours(t))
        if last:
            print(f"google {eid}: {last!r} {refused}"[:600], flush=True)
            self.trouble[eid] = refused[0] if refused else "Google can't be reached right now."
            if not out:
                raise GoogleError("Google refuses: " + self.trouble[eid])
        else:
            self.trouble.pop(eid, None)
        with self.lock:
            self.lists[eid] = (out, time.time() + (30 if last else 600))
        return out

    def _ours(self, tool):
        """Files go by name: the employee can't type out what is in one."""
        from mcp_types import Tool
        schema = json.loads(json.dumps(tool.input_schema))
        props = schema.get("properties", {})
        files = props.pop("attachments", None) is not None and tool.name in ASK["mail"]
        if tool.name in FIELDS:
            props = schema["properties"] = {f: p for f, p in props.items() if f in FIELDS[tool.name]}
        used = json.dumps(props)
        defs = schema.pop("$defs", {})
        if guest := defs.get("Attendee"):
            guest["properties"] = {f: p for f, p in guest["properties"].items() if f in ("email", "displayName", "optionalAttendee")}
        if defs := {n: d for n, d in defs.items() if f'"#/$defs/{n}"' in used}:
            schema["$defs"] = defs
        if files and self.settings.computer:
            props["files"] = {"type": "array", "items": {"type": "string"},
                              "description": "Names of files in the company's folder to send along."}
        schema["required"] = [r for r in schema.get("required", []) if r in props]
        note = " The person here is shown this and has to press yes first; you don't ask for it yourself." if self.asks(tool.name) else ""
        return Tool(name=tool.name, description=(tool.description or "")[:3000] + note, input_schema=schema)

    @staticmethod
    def asks(name: str) -> bool:
        return any(name in some for some in ASK.values())

    async def use(self, eid: str, name: str, args: dict) -> tuple:
        """-> (the answer in text, did it go wrong)"""
        have = await self.tools(eid)
        if name not in have:
            return NONE, True
        server, tool = have[name]
        if extra := sorted(set(args) - set(tool.input_schema.get("properties", {}))):
            return f"Unknown: {', '.join(extra)}.", True
        send = dict(args)
        if files := send.pop("files", None):
            send["attachments"] = await asyncio.to_thread(self._files, eid, files)
        if self.asks(name):
            about = None
            if args.get("eventId") and "get_event" in have:        # a number says nothing: show which meeting it is
                now, bad = await self.use(eid, "get_event", {f: args[f] for f in ("eventId", "calendarId") if f in args})
                if bad:
                    return now, True
                about = self._event(now)
            said = await self._ask(eid, card(name, args, about))
            if not said:
                return ("The person pressed no. It was NOT done. Don't try again unless they ask for it." if said is False else
                        "Nobody pressed yes in time. It was NOT done. Say so, and that they can ask you again."), True
        r = await self._session(eid, server, lambda c: c.call_tool(name, send), [])
        text = "\n".join(p.text for p in r.content if getattr(p, "text", None))
        if not text and r.structured_content:
            text = json.dumps(r.structured_content, ensure_ascii=False)
        return (text if len(text) <= MOST else text[:MOST] + "\n[The rest was too long and is left out.]") or "Done.", bool(r.is_error)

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
        folder, out, size = self.folder(self.store.employee(eid)["account"]), [], 0
        for n in names[:10]:
            with folder.open(str(n)) as f:
                data = f.read(18_000_001 - size)
            size += len(data)
            if size > 18_000_000:                  # Google takes 25 MB, and sending makes files a third bigger
                raise GoogleError(BIG)
            out.append({"filename": str(n).split("/")[-1], "mimeType": mimetypes.guess_type(str(n))[0] or "application/octet-stream",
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
            from mcp_types import CallToolResult, ListToolsResult, TextContent

            async def listed(ctx, params):
                return ListToolsResult(tools=[t for _, t in (await self.tools(self._who(ctx))).values()])

            async def called(ctx, params):
                eid = self._who(ctx)
                try:
                    text, bad = await self.use(eid, params.name, params.arguments or {})
                except ValueError as e:            # ours, or a file that is not there
                    text, bad = str(e), True
                except Exception as e:
                    print(f"google {eid} {params.name}: {e!r}"[:600], flush=True)
                    text, bad = "Google didn't answer. It is not known whether it was done: look before you try again.", True
                return CallToolResult(content=[TextContent(type="text", text=text)], is_error=bad)

            app = Server("google", on_list_tools=listed, on_call_tool=called).streamable_http_app(
                json_response=True, stateless_http=True)
            s = socket.socket()
            s.bind(("127.0.0.1", 0))
            s.listen(64)
            self.port = s.getsockname()[1]
            self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=2))
            threading.Thread(target=self.server.run, kwargs={"sockets": [s]}, daemon=True).start()
            return self.port

    def close(self) -> None:
        for n, (eid, _) in list(self.open.items()):
            self.decide(eid, n, None)
        self.waiting.shutdown(wait=False, cancel_futures=True)
        if self.server:
            self.server.should_exit = True
