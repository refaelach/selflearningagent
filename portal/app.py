"""The web page's server.   python -m portal.app   then open http://127.0.0.1:8000"""
import contextlib
import hashlib
import json
import os
import queue
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlparse

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from portal import hire, whatsapp
from portal.brain import BrainError
from portal.costs import kind
from portal.folder import MANY, ONE
from portal.google import GoogleError, load
from portal.house import House
from portal.knowledge import KINDS
from portal.office import Office
from portal.runtime import DeskError
from portal.settings import Settings
from portal.signing import PICTURE, STAMP

STATIC = Path(__file__).with_name("static")
COOKIE = "portal"
OURS = "manage"                     # our own login, for portal/house.py: sent to no other address
PEOPLE = 30                         # who can log in to one company
PICTURES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}      # these the chat shows; every other file is only ever saved
HEADERS = {"Content-Security-Policy": "default-src 'self'; style-src 'self'; img-src 'self' data:; "
                                      "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"}


# Which page belongs to this server: an open one that is older loads itself again.
VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(STATIC.glob("*.*")))).hexdigest()[:12]
OLD_PAGE = "הדף הזה ישן. צריך לרענן אותו ולהוסיף את הקובץ שוב. / This page is out of date. Refresh it and add the file again."


class Static(StaticFiles):
    """The page's own files; the browser asks each time whether they changed, so an update shows at once."""

    def file_response(self, *args, **kw):
        r = super().file_response(*args, **kw)
        r.headers["Cache-Control"] = "no-cache"
        return r


class Refused(Exception):
    def __init__(self, status: int, text: str):
        self.status, self.text = status, text


class Tries:
    """At most `most` wrong passwords per email in ten minutes."""

    def __init__(self, most: int = 8):
        self.most, self.seen, self.lock = most, {}, threading.Lock()

    def check(self, who: str, wrong: bool = False) -> None:
        with self.lock:
            now = time.time()
            self.seen = {w: [t for t in ts if now - t < 600] for w, ts in self.seen.items()}
            if len(self.seen.get(who, [])) >= self.most:
                raise Refused(429, "Too many tries. Wait ten minutes.")
            if wrong:
                self.seen.setdefault(who, []).append(now)


def unquoted(lines: list) -> list:
    """What an employee knows, without who said it how: those words stay in their conversation."""
    return [{f: v for f, v in i.items() if f != "quote"} for i in lines]


def create(office: Office, watch: bool = True) -> Starlette:
    store, settings, tries, house = office.store, office.settings, Tries(), House(office)

    def api(fn, public: bool = False, staff: bool = False, upload: int = 0, user: bool = False, ours: bool = False):
        """Every request: who is it, is it from our own page, and is this employee theirs. user: also for who is no admin; all the rest is closed to them.
        ours: only for us, who run this business: a login of its own, and that of a customer is not even looked at. fn then gets who of us it is."""
        async def run(request):
            try:
                body = {}
                if request.method != "GET":
                    origin = request.headers.get("origin")
                    if origin and urlparse(origin).netloc != request.headers.get("host"):
                        raise Refused(403, "This request came from another site.")
                    kind = "application/octet-stream" if upload else "application/json"
                    if not request.headers.get("content-type", "").startswith(kind):
                        raise Refused(415, "JSON only.")
                    if upload and not await run_in_threadpool(store.account, request.cookies.get(COOKIE, "")):
                        raise Refused(401, "Please log in.")       # before the file is taken in
                    raw = bytearray()
                    async for part in request.stream():
                        raw += part
                        if len(raw) > (upload or 100_000):
                            raise Refused(413, "This file is too big. Up to 25 MB." if upload == ONE else "This picture can't be used. Try another one." if upload else "Too long.")
                    body = {"file": bytes(raw)} if upload else json.loads(bytes(raw) or b"{}")
                    if not isinstance(body, dict):
                        raise Refused(400, "Not a valid request.")
                if staff:
                    given = request.headers.get("authorization", "").encode()
                    if not settings.staff_key or not secrets.compare_digest(
                            given, f"Bearer {settings.staff_key}".encode()):
                        raise Refused(404, "Not found.")
                account = None if staff else await run_in_threadpool(*(store.owner, request.cookies.get(OURS, "")) if ours else (store.account, request.cookies.get(COOKIE, "")))
                if not public and not staff and not account:
                    raise Refused(401, "Please log in.")
                if account and not ours and account["role"] != "admin" and not (user or public):
                    raise Refused(403, "Only an admin can do this.")
                e = None
                if "eid" in request.path_params:
                    e = await run_in_threadpool(store.employee, request.path_params["eid"],
                                                account and account["id"])
                    if not e:
                        raise Refused(404, "Not found.")
                out = await run_in_threadpool(fn, request, body, account, e)
                r = out if isinstance(out, Response) else JSONResponse(out if out is not None else {"ok": True})
            except Refused as x:
                r = JSONResponse({"error": x.text}, x.status)
            except json.JSONDecodeError:
                r = JSONResponse({"error": "Not a valid request."}, 400)
            except (ValueError, BrainError, DeskError) as x:
                r = JSONResponse({"error": str(x)}, 400)
            r.headers.update({**HEADERS, "Cache-Control": "no-store", "X-Page": VERSION})
            return r
        return run

    # ---- accounts ----

    def logged_in(account: str) -> Response:
        r = JSONResponse({"ok": True})
        r.set_cookie(COOKIE, store.log_in(account), max_age=30 * 86400, httponly=True, samesite="lax",
                     secure=settings.secure_cookie)
        return r

    def signup(request, body, account, e):
        company, email, password = (str(body.get(f, "")).strip() for f in ("company", "email", "password"))
        if settings.invite and body.get("invite") != settings.invite:
            tries.check("invite", wrong=True)
            raise Refused(403, "This invite code is not right.")
        if not company or len(company) > 120 or "@" not in email or len(email) > 200:
            raise ValueError("Please fill in the company and your email.")
        if not 8 <= len(password) <= 200:
            raise ValueError("The password needs at least 8 characters.")
        return logged_in(store.sign_up(company, email, password, " ".join(re.sub(r"[\[\]<>]", " ", str(body.get("name") or "")).split())[:60]))

    def number(x) -> str:
        """A phone as WhatsApp has it: only digits, with the country in front. One that starts with 0 is from Israel."""
        x = re.sub(r"[\s()./-]", "", str(x or ""))[:30]
        x = "972" + x[1:] if re.fullmatch(r"0[1-9]\d+", x) else re.sub(r"^(\+|00)", "", x)
        x = re.sub(r"^9720", "972", x)
        if x and not re.fullmatch(r"[1-9]\d{7,14}", x):
            raise ValueError("This phone number is not right.")
        return x

    def people(request, body, account, e):
        """Who can log in here: admins, who may do the same as whoever opened the company, and users, who only have a conversation of their own."""
        role = body.get("role")
        if body and body.get("action") not in ("remove", "phone", "name", "boss", "email") and role not in ("admin", "user"):
            raise ValueError("Not a valid request.")
        if body.get("action") == "role":
            if body.get("id") == account["person"]:
                raise ValueError("You can’t change this for yourself.")
            return store.role(account["id"], str(body.get("id")), role)
        if body.get("action") == "name":
            name, title = (" ".join(re.sub(r"[\[\]<>]", " ", str(body.get(f) or "")).split()) for f in ("name", "title"))
            if not name or len(name) > 60 or len(title) > 80:
                raise ValueError("Please fill in a name.")
            return store.rename(account["id"], str(body.get("id")), name, title)
        if body.get("action") == "boss":
            return store.bossed(account["id"], str(body.get("id")))
        if body.get("action") == "email":                      # only one's own, with the password once more
            email = str(body.get("email", "")).strip()
            if len(email) > 200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("Please fill in an email.")
            tries.check("move " + account["person"])
            try:
                return store.move(account["person"], email, str(body.get("password", ""))[:200])
            except ValueError:
                tries.check("move " + account["person"], wrong=True)
                raise
        if body.get("action") == "phone":
            if store.expect(account["id"], str(body.get("id")), number(body.get("phone"))):
                return None
            who = store.person(str(body.get("id")))
            if not who or who["account"] != account["id"]:
                raise Refused(404, "Not found.")
            # The phone opens their private chat with the employee: nobody else can point it at a phone of their own.
            if who["id"] != account["person"] and who["role"] == "admin" and store.spoke(who["id"]):
                raise ValueError("They already have a private chat, so only they can change their phone.")
            return store.their_phone(account["id"], who["id"], number(body.get("phone")))
        if body.get("action") == "remove":
            if body.get("id") == account["person"]:
                raise ValueError("You can't remove yourself.")
            return store.part(account["id"], str(body.get("id")))
        if body.get("action") == "invite":
            name = " ".join(re.sub(r"[\[\]<>]", " ", str(body.get("name", ""))).split())
            email = str(body.get("email", "")).strip()
            if not name or len(name) > 60 or len(email) > 200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("Please fill in a name and an email.")
            if len(store.people(account["id"])) + len(store.invites(account["id"])) >= PEOPLE:
                raise ValueError("There are too many people here already.")
            return {"word": store.invite(account["id"], name, email, role, phone=number(body.get("phone")))}
        return {"people": [{**p, "me": p["id"] == account["person"]} for p in store.people(account["id"])], "invites": store.invites(account["id"])}

    def join(request, body, account, e):
        """An invitation: first whose it is, then the password they choose."""
        word, password = str(body.get("word", ""))[:200], body.get("password")
        i = store.link(word) or store.invited(word)
        if not i:
            raise Refused(404, "This invitation has been used, or it has ended. Ask for a new one.")
        if password is None:
            return {**{f: i[f] for f in ("company", "name", "email")}, **({"kind": i["kind"]} if "kind" in i else {})}
        if not 8 <= len(str(password)) <= 200:
            raise ValueError("The password needs at least 8 characters.")
        person = store.join(word, str(password))
        if not person:
            raise Refused(404, "This invitation has been used, or it has ended. Ask for a new one.")
        return logged_in(person)

    def login(request, body, account, e):
        email = str(body.get("email", "")).strip().lower()[:200]
        tries.check(email)
        found = store.check_password(email, str(body.get("password", ""))[:200])
        if not found:
            tries.check(email, wrong=True)
            raise Refused(403, "The email or the password is not right.")
        return logged_in(found)

    def logout(request, body, account, e):
        store.log_out(request.cookies.get(COOKIE, ""))
        r = JSONResponse({"ok": True})
        r.delete_cookie(COOKIE)
        return r

    def me(request, body, account, e):
        return {"account": account and {**{f: account[f] for f in ("company", "email", "about")}, "name": store.name(account["person"]), "admin": account["role"] == "admin", "paused": store.paused(account["id"]),
                                        "first": store.people(account["id"])[0]["email"] if account["role"] == "admin" else ""}, "missing": settings.missing(),
                "computer": bool(settings.computer), "invite": bool(settings.invite), "about": hire.COMPANY, "questions": hire.QUESTIONS, "kinds": KINDS}

    def company(request, body, account, e):
        given = body.get("answers")
        store.tell(account["id"], hire.clean(given if isinstance(given, dict) else {}, hire.COMPANY))

    def company_site(request, body, account, e):
        """What the company's own website says, for everyone who works here."""
        if body.get("action") == "read":
            office.sites.start(account["id"], body.get("address"), body.get("lang") if body.get("lang") in ("he", "en") else "")
        elif body.get("action") == "undo":
            office.sites.undo(account["id"])
        elif body.get("action") == "forget":
            office.sites.forget(account["id"])
        elif body:
            raise ValueError("Not a valid request.")
        got = office.sites.view(account["id"])
        host = account["email"].split("@")[-1].lower()              # the business's own email says which website it is
        return {**got, "suggested": "" if got["address"] or hire.ANYONES.search("@" + host) else host}

    def company_knows(request, body, account, e):
        if request.method == "GET":
            return unquoted(store.shared(account["id"]))
        office.company_knows(account["id"], *(str(body.get(f, "")) for f in ("action", "item", "kind", "text")))

    # ---- folders ----

    def folder(account):
        if not settings.computer:
            raise Refused(404, "Not found.")
        return office.folder(account["id"])

    def place(account, ref: str) -> tuple:
        folder(account)
        return office.folders.place(account["id"], ref)

    def company_files(request, body, account, e):
        if request.method == "GET":
            return folder(account).list()[:MANY]
        at, path = place(account, str(body.get("path", "")))
        at.remove(path)

    def upload(request, body, account, e):
        """to: whose own folder, which shared one, or "company". Never a guess: a page from before an update left it out, and
        files that were meant for one employee ended up where everyone can open them."""
        to = request.query_params.get("to", "")
        if not to:
            raise Refused(409, OLD_PAGE)
        to = "" if to == "company" else to
        if account["role"] != "admin" and not store.employee(to, account["id"]):
            raise Refused(403, "Only an admin can do this.")
        if account["role"] != "admin":
            folder(account)
            at, where = office.folder_of(store.employee(to, account["id"]), account["person"])
        else:
            (at, _), where = place(account, f"@{to}/" if to else ""), f"@{to}/" if to else ""
        return {"path": where + office.bring(at, where, request.query_params.get("name", ""), body["file"])}

    def own_folders(request, body, account, e):
        folder(account)
        if request.method == "GET":
            return office.folders.view(e)
        name = str(body.get("folder", ""))
        if body.get("action") == "remove":
            return office.folders.remove(e, name)
        other = store.employee(str(body.get("to", "")), account["id"])
        if not other:
            raise Refused(404, "Not found.")
        office.folders.share(e, name, other, str(body.get("can", "")), by_person=True)

    def download(request, body, account, e):
        """Always saved, never shown as a page: what is in it may come from anyone."""
        path = request.query_params.get("path", "")
        if account["role"] != "admin" and not store.sent_in(account["person"], path):
            raise Refused(404, "Not found.")
        at, inside = place(account, path)
        f = at.open(inside)

        def parts():
            with f:
                while part := f.read(1 << 16):
                    yield part
        return StreamingResponse(parts(), media_type=PICTURES.get(path.lower().rsplit(".", 1)[-1], "application/octet-stream"), headers={
            "Content-Length": str(os.fstat(f.fileno()).st_size),
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(path.split('/')[-1], safe='')}"})

    # ---- employees ----

    def card(e: dict) -> dict:
        return {"id": e["id"], "status": e["status"], "error": e["error"], "name": e["profile"].get("name") or e["answers"].get("name", ""), "face": hire.look(e),
                "job_title": e["profile"].get("job_title", "") or e["answers"].get("job", "")}

    def last_words(eid: str, person: str) -> str:
        return next((m["text"][:400] for m in reversed(store.messages(eid, limit=6, room=person))
                     if m["who"] == "employee" and m["status"] == "done"), "")

    def employees(request, body, account, e):
        if request.method == "GET":
            return [{**card(x), "last": last_words(x["id"], account["person"])} for x in store.employees(account["id"])
                    if account["role"] == "admin" or x["status"] == "working"]
        if account["role"] != "admin":
            raise Refused(403, "Only an admin can do this.")
        answers = body.get("answers")
        if not isinstance(answers, dict) or answers.get("job") not in hire.JOBS:
            raise ValueError("For now you can only hire an office manager.")
        return {"id": office.hire(account["id"], answers, str(body.get("tz", "")))}

    def names(request, body, account, e):
        given = body.get("answers")
        return hire.suggest({**account["about"], **(given if isinstance(given, dict) else {}), "name": ""}, store.employees(account["id"]))

    def employee(request, body, account, e):
        admin, person = account["role"] == "admin", account["person"]
        if request.method == "DELETE" and admin:
            return office.let_go(e["id"])
        if request.method != "GET":
            raise Refused(403, "Only an admin can do this.")
        mine = {"rooms": office.chats(e, person), "whatsapp": number_of(request, e, person, admin) if e["status"] == "working" else None}
        if admin and settings.key and e["status"] == "working" and not mine["whatsapp"]:
            mine["hook"] = hook(request, office.whatsapp.address(e["id"]))         # the service wants to know it before there is a number
        if not admin:
            return {**card(e), **mine}
        return {**card(e), **mine, "profile": {f: v for f, v in e["profile"].items() if f not in ("tz", "struck", "struck_howtos")},
                "knowledge": unquoted(office.fresh(e) + e["knowledge"] + e["shared"]),
                 "website": [x["title"] for x in e["website"].get("topics", [])], "how_tos": e["skills"], "made": e["made"],
                "internet": e["internet"], "strangers": bool(e["strangers"]),
                "plans": [{f: p[f] for f in ("id", "text", "job", "due", "repeat", "days", "whose", "to")} for p in office.planned(e, person)],
                "me": person, "reach": [x for x in office.reachable(e["id"]) if x["kind"] != "guest"],
                "alone": len(store.employees(e["account"])) < 2, "has_computer": e["id"] in office.has_computer,
                "google": google_of(e, person) if office.google.client() else None, "books": books_of(e) if office.google.on else None,
                "signing": office.google.signing.view(e, person) if office.google.signing.on else None,
                "browser": office.google.powers(e["id"], ["web"]) if hire.browses(settings, e["internet"]) else None,
                "logins": office.google.logins.view(e["id"]) if hire.browses(settings, e["internet"]) and office.google.logins.on else None}

    def cancel_plan(request, body, account, e):
        """Cancels it, or with "to": who gets it from now on."""
        if "to" in body:
            if not (isinstance(body["to"], list) and all(isinstance(x, str) for x in body["to"]) and office.readdress(e, account["person"], body.get("id"), body["to"])):
                raise ValueError("Not a valid request.")
            return {}
        if not (body.get("id") in [p["id"] for p in office.planned(e, account["person"])] and store.unplan(e["id"], body["id"])):
            raise ValueError("This is no longer planned.")

    def internet(request, body, account, e):
        """On or off for this employee. Its instructions change with it."""
        if e["status"] != "working" or not isinstance(body.get("on"), bool):
            raise ValueError("This can't be done right now.")
        store.allow(e["id"], "internet", "always" if body["on"] else "off")
        if not body["on"]:
            office.google.browser.gone(e["id"])
        office.new_tools(e["id"])

    # ---- WhatsApp ----

    async def webhook(request):
        """The gateway's messages. Everything else that knocks here is turned away before it is read as anything."""
        raw = bytearray()
        async for part in request.stream():
            raw += part
            if len(raw) > 1_000_000:
                return Response(status_code=413)
        line = request.path_params["line"]
        if not whatsapp.genuine(await run_in_threadpool(office.whatsapp.secret, line), request.headers.get("x-gateway-timestamp", ""),
                                request.headers.get("x-gateway-signature", ""), bytes(raw)):
            return Response(status_code=401)
        try:
            said = json.loads(bytes(raw))
            ref = (store.line(line) or {"ref": ""})["ref"]
            if ref and str(said.get("number_id") or ref) != ref:                  # another number's message at this address: never this company's
                return Response(status_code=409)
            if said.get("event") == "message.received":
                await run_in_threadpool(office.whatsapp.came, line, said["message"])
        except (ValueError, KeyError, AttributeError):
            return Response(status_code=400)
        return Response(status_code=200)

    def whatsapp_line(request, body, account, e):
        """Staff only: one more number in stock. -> the line, and the word of its one-time page."""
        return office.whatsapp.stock(str(body.get("url", "")), str(body.get("number", "")))

    def whatsapp_setup(request, body, account, e):
        """For us, once for each number: its secrets, through a link that ends when it has been used."""
        word = str(body.get("word", ""))[:200]
        line = office.whatsapp.new_line(word)
        if not line:
            raise Refused(404, "This link has already been used, or it is not right.")
        if "key" in body:
            office.whatsapp.set_secrets(word, *(str(body.get(f, ""))[:600] for f in ("key", "secret")))
        return {"number": line["number"], "hook": hook(request, line["id"])}

    def phone(request, body, account, e):
        office.whatsapp.disconnect(e["id"], account["person"])

    def own_number(request, body, account, e):
        """An admin brings a WhatsApp number for this employee, with the secrets of whoever runs it; or takes it away."""
        if e["status"] != "working":
            raise ValueError("This can't be done right now.")
        if body.get("action") == "remove":
            return office.whatsapp.leave(e["id"])
        office.whatsapp.bring(e["id"], *(str(body.get(f, ""))[:600] for f in ("number_id", "key", "secret")))

    def number_of(request, e, person: str, admin: bool):
        """For the Channels page. An admin also sees where the service has to send what comes in, when the company brought the number itself."""
        got, line = office.whatsapp.view(e, person), store.line_of(e["id"])
        return {**got, "hook": hook(request, line["id"])} if got and admin and line and line["own"] else got

    def hook(request, line: str) -> str:
        """Where the WhatsApp service sends what comes in for this number."""
        return way_back(request).replace("google/callback", f"whatsapp/{line}")

    def strangers(request, body, account, e):
        """Does the employee answer people from outside who write to its number?"""
        store.update(e["id"], strangers="1" if body.get("on") is True else "")

    # ---- signatures: each person's own, and the company's stamp (portal/signing.py) ----

    def signature(request, body, account, e):
        """Only its owner sees a signature again. The stamp is the company's: whoever manages it."""
        whose = account["id"] + STAMP if request.query_params.get("what") == "stamp" else account["person"]
        if not office.google.signing.on:
            raise Refused(404, "Not found.")
        if request.method == "DELETE":
            return store.drop_signature(whose)
        if request.method == "POST":
            return office.google.signing.keep(whose, body["file"])
        if not (picture := office.google.signing.picture(whose)):
            raise Refused(404, "Not found.")
        return Response(picture, media_type="image/png")

    def look(request, body, account, e):
        """A page as it will be signed, on the card that asks."""
        page = request.query_params.get("page", "")
        return Response(office.google.signing.look(request.query_params.get("id", ""), int(page) if page.isdigit() else 0, account["person"]), media_type="image/jpeg")

    def web(request, body, account, e):
        """What it may send on websites without asking, and the logins it has there (portal/logins.py). A password goes in, and never comes out."""
        logins, what = office.google.logins, body.get("action")
        if what == "forget":                               # also when the browser is off
            return logins.forget(e["id"], str(body.get("site")))
        if what == "login" and hire.browses(settings, e["internet"]) and logins.on:
            return logins.keep(e["id"], body.get("site"), body.get("username"), body.get("password"))
        if what != "allow" or body.get("power") != "web" or not hire.browses(settings, e["internet"]):
            raise ValueError("This can't be changed.")
        office.google.allow(e["id"], "web", str(body.get("how")))

    # ---- the company's books, one connection for everyone who works there (portal/books.py) ----

    def books_of(e: dict) -> dict:
        c = store.connection(e["account"] + "+books") or {"status": "", "email": ""}
        return {"status": c["status"], "email": c["email"], "powers": office.google.powers(e["id"], ["books"]) if c["status"] == "on" else {}}

    def books(request, body, account, e):
        if not office.google.on:
            raise Refused(404, "Not found.")
        what = body.get("action")
        if what == "allow":
            if body.get("power") not in books_of(e)["powers"]:
                raise ValueError("This can't be changed.")
            return office.google.allow(e["id"], str(body["power"]), str(body.get("how")))
        if what == "disconnect":
            return office.books(e["account"])
        if what != "connect" or not str(body.get("key") or "").strip():
            raise ValueError("Fill in the email you use at iFreelance, and the key from their page.")
        office.books(e["account"], str(body.get("email") or ""), str(body["key"]))

    # ---- Google ----

    def google_of(e: dict, person: str) -> dict:
        checking = "on" in (e["google"], e["their_calendar"]) and office.google.look(e["id"])
        return {"status": e["google"], "email": e["google_email"], "checking": checking,
                "yours": bool(e["google_email"]) and e["google_email"].lower() in (e["company_email"].lower(), (e["their_email"] or "").lower()),
                "can": hire.works_with_google(e), "down": office.google.down.get(e["id"], []), "trouble": office.google.trouble.get(e["id"], ""), "said": said.pop(e["id"], ""),
                "powers": office.google.powers(e["id"], hire.works_with_google(e) + ["calendar"] * bool(hire.looks_after(e)), tuple(a for a in ("mail", "tidy") if hire.looks_after(e, a))),
                "like": hire.address((e["profile"] or e["answers"]).get("name", ""), e["their_email"] or e["company_email"]),
                "theirs": {"status": e["their_calendar"], "email": e["their_email"], "can": e["their_can"] or [], "told": store.hears(e, False),
                           "whose": e["their_name"]},
                "told": store.hears(e, True), "managers": [{"id": p["id"], "name": p["name"] or p["email"]} for p in store.people(e["account"]) if p["role"] == "admin"]}
    said = {}                                  # what went wrong while connecting: the page says it once

    def way_back(request) -> str:
        """Where Google sends people after they said yes; our Google app has to have the same address."""
        return f"{'https' if settings.secure_cookie else 'http'}://{request.headers.get('host', '')}/api/google/callback"

    def google(request, body, account, e):
        what = body.get("action")
        if not office.google.client():
            raise Refused(404, "Not found.")
        if e["status"] != "working":
            raise ValueError("This can't be done right now.")
        if what == "allow":
            return office.google.allow(e["id"], str(body.get("power")), str(body.get("how")))
        if what == "tell":
            office.google.tell(e["id"], body.get("whose") == "theirs", str(body.get("to")))
            return office.new_tools(e["id"])
        if what == "disconnect":
            return office.disconnected(e["id"], body.get("whose") == "theirs")
        return {"go": office.google.begin(e["id"], account["id"], way_back(request), body.get("whose") == "theirs",
                                          "email" if body.get("then") == "email" else "tools", account["person"])}

    def google_app(request, body, account, e):
        """For us, once: the product's own Google app, through a link that ends when it has been used."""
        if not office.google.may_set(str(body.get("word", ""))):
            raise Refused(404, "This link has already been used, or it is not right.")
        if "id" in body:
            return office.google.set_client(str(body["id"]), str(body.get("secret", "")))
        return {"back": way_back(request)}

    def google_back(request, body, account, e):
        begun = office.google.back(account["id"], request.query_params.get("state", ""))
        if not begun:
            return RedirectResponse("/", 303)
        try:
            if code := request.query_params.get("code"):
                office.connected(begun, code)
        except GoogleError as x:
            said[begun[0]] = str(x)
        return RedirectResponse(f"/#/e/{begun[0]}/{begun[-1]}", 303)

    def answer(request, body, account, e):
        """Yes or no to something the employee wants to do outside."""
        if not (isinstance(body.get("id"), int) and isinstance(body.get("yes"), bool) and office.may_decide(e, body["id"], account["person"])):
            raise ValueError("This question is already closed.")
        return office.decide(e["id"], body["id"], body["yes"], body.get("always") is True)

    def files(request, body, account, e):
        if not e["profile"]:
            return []
        home = office.building.desk(e["id"]).home
        got = hire.files(e, settings, str(home / "work"))
        notes = office.building.desk(e["id"]).notebook()
        return [{"name": "SOUL.md", "about": "Who they are", "text": got["SOUL.md"]},
                {"name": "AGENTS.md", "about": "Their handbook, read every morning", "text": got["work/AGENTS.md"]},
                {"name": "Notebook", "about": "Their own notes until the night",
                 "text": "\n".join(f"- {n}" for n in notes) or "(empty)"}]

    def switch(request, body, account, e):
        store.update(e["id"], nights_on=int(bool(body.get("on"))))

    def knowledge(request, body, account, e):
        office.know(e["id"], *(str(body.get(f, "")) for f in ("action", "item", "kind", "text")))

    def how_tos(request, body, account, e):
        office.edit_howto(e["id"], *(str(body.get(f, "")) for f in ("action", "item", "text")),
                          {f: str(body[f]) for f in ("title", "when", "example", "special_cases", "check") if f in body})

    def messages(request, body, account, e):
        after, room = request.query_params.get("after", "0"), request.query_params.get("room", "") or account["person"]
        this = next((r for r in office.rooms(e, account["person"]) if r["id"] == room), None)
        if not this:
            raise Refused(404, "Not found.")
        since = this.get("since", 0)                   # said before the other admins could read it
        if after == "0":
            office.wake(e["id"])
        if request.query_params.get("seen"):           # it is on their screen
            store.saw(account["person"], e["id"], room)
        after = max(int(after) if after.isdigit() else 0, since)
        asks = store.asks(e["id"], after)
        return [{**{f: m[f] for f in ("id", "who", "text", "status", "did", "files", "created", "channel", "writer", "mark")},
                 "asks": [a for a in asks if a["message"] == m["id"] and m["status"] != "waiting"]} for m in ([m for m in reversed(store.marked(e["id"], room, after)) if m["id"] > since] if request.query_params.get("marks") else []) + office.talk(e["id"], after, room)]

    def private(request, body, account, e):
        """Only whose chat it is can say so."""
        if not isinstance(body.get("on"), bool):
            raise ValueError("Not a valid request.")
        store.private(e["id"], account["person"], body["on"])

    def take_back(request, body, account, e):
        office.take_back(e["id"], int(body.get("id", 0)), account["person"])

    def chat(request, body, account, e):
        mid, parts = office.receive(e["id"], str(body.get("text", "")), person=account["person"])
        if not parts:
            return {"waiting": True}

        def stream():
            yield f"data: {json.dumps({'id': mid, 'on': store.asked_by(e['id'], mid)})}\n\n"
            while True:
                try:
                    part = parts.get(timeout=15)
                except queue.Empty:
                    yield ": still here\n\n"
                    continue
                yield f"data: {json.dumps(part, ensure_ascii=False)}\n\n"
                if "done" in part:
                    return
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    def nights(request, body, account, e):
        got = store.nights(e["id"])
        last = next((n["id"] for n in got if n["status"] == "kept"), None)
        return [{**{f: n[f] for f in ("id", "status", "started", "ended", "report")}, "can_undo": n["id"] == last}
                for n in got[:60]]

    def ours_in(oid: str) -> Response:
        r = JSONResponse({"ok": True})
        r.set_cookie(OURS, store.owner_in(oid), max_age=14 * 86400, path="/api/house", httponly=True, samesite="strict", secure=settings.secure_cookie)
        return r

    def ours_login(request, body, account, e):
        email = str(body.get("email", "")).strip().lower()[:200]
        tries.check("manage " + email)
        found = store.owner_password(email, str(body.get("password", ""))[:200])
        if not found:
            tries.check("manage " + email, wrong=True)
            raise Refused(403, "The email or the password is not right.")
        return ours_in(found)

    def ours_join(request, body, account, e):
        word, password = str(body.get("word", ""))[:200], body.get("password")
        i = store.link(word, ours=True)
        if i and password is None:
            return {"name": i["name"], "email": i["email"]}
        if i and not 10 <= len(str(password)) <= 200:
            raise ValueError("The password needs at least 10 characters.")
        oid = i and store.owner_joins(word, str(password))
        if not oid:
            raise Refused(404, "This invitation has been used, or it has ended. Ask for a new one.")
        return ours_in(oid)

    def ours_logout(request, body, account, e):
        store.owner_out(request.cookies.get(OURS, ""))
        r = JSONResponse({"ok": True})
        r.delete_cookie(OURS, path="/api/house")
        return r

    def us(request, body, account, e):
        return {"people": [{**o, "me": o["id"] == account["id"]} for o in store.owners()], "waiting": store.openings("owner")}

    def customer(request, body, account, e):
        got = house.customer(request.path_params["id"])
        if not got:
            raise Refused(404, "Not found.")
        return got

    def costs(request, body, account, e):
        ask = {f: request.query_params.get(q, "")[:32] for f, q in (("start", "from"), ("end", "to"), ("by", "by"), ("account", "customer"))}
        office.costs.count(every=20)
        return office.costs.report(**{**ask, "by": ask["by"] or "day"})

    def close_test(request, body, account, e):
        """Deletes a company that was opened to try something. Never one of a customer: that is done on our page, by one of us."""
        if not any(c["id"] == request.path_params["id"] and kind(c) == "test" for c in store.companies()):
            raise Refused(404, "Not found.")
        office.close_company(request.path_params["id"])

    def model(request, body, account, e):
        """Puts one test company on another model, to compare."""
        office.put_on(str(body.get("email", "")), str(body.get("model", "")))

    async def health(request):
        """For the server itself (deploy/ops.py, deploy/release.sh): does the site work, and does its database?"""
        await run_in_threadpool(store.companies)
        return JSONResponse({"ok": True}, headers={**HEADERS, "Cache-Control": "no-store"})

    def index(request):
        return FileResponse(STATIC / "index.html", headers={**HEADERS, "Cache-Control": "no-cache"})

    def privacy(request):                       # Google asks for it by its address, and so may anyone
        return FileResponse(STATIC / "privacy.html", headers={**HEADERS, "Cache-Control": "no-cache"})

    # Customers see what an employee knows, not how it learns: nights are for us only.
    one, staff = "/api/employees/{eid}", "/staff/employees/{eid}"
    routes = [
        Route("/", index), Route("/privacy", privacy), Route("/health", health), Mount("/static", Static(directory=STATIC)),
        Route("/api/me", api(me, public=True)),
        Route("/api/signup", api(signup, public=True), methods=["POST"]),
        Route("/api/login", api(login, public=True), methods=["POST"]),
        Route("/api/logout", api(logout, public=True), methods=["POST"]),
        Route("/api/people", api(people), methods=["GET", "POST"]),
        Route("/api/house", api(lambda r, b, a, e: house.do(a, b) if r.method == "POST" else house.view(), ours=True), methods=["GET", "POST"]),
        Route("/api/house/login", api(ours_login, public=True, ours=True), methods=["POST"]),
        Route("/api/house/join", api(ours_join, public=True, ours=True), methods=["POST"]),
        Route("/api/house/logout", api(ours_logout, public=True, ours=True), methods=["POST"]),
        Route("/api/house/us", api(us, ours=True)),
        Route("/api/house/costs", api(costs, ours=True)),
        Route("/api/house/customer/{id}", api(customer, ours=True)),
        Route("/api/join", api(join, public=True), methods=["POST"]),
        Route("/api/company", api(company), methods=["POST"]),
        Route("/api/company/site", api(company_site), methods=["GET", "POST"]),
        Route("/api/company/knowledge", api(company_knows), methods=["GET", "POST"]),
        Route("/api/signature", api(signature, upload=PICTURE), methods=["POST"]),
        Route("/api/signature", api(signature), methods=["GET", "DELETE"]),
        Route("/api/files", api(company_files), methods=["GET", "POST"]),
        Route("/api/files/add", api(upload, upload=ONE, user=True), methods=["POST"]),
        Route("/api/files/get", api(download, user=True)),
        Route("/api/employees", api(employees, user=True), methods=["GET", "POST"]),
        Route("/api/names", api(names), methods=["POST"]),
        Route(one, api(employee, user=True), methods=["GET", "DELETE"]),
        Route(one + "/files", api(files)),
        Route(one + "/folders", api(own_folders), methods=["GET", "POST"]),
        Route(one + "/edit", api(lambda r, b, a, e: office.edit(e["id"], b)), methods=["POST"]),
        Route(one + "/again", api(lambda r, b, a, e: office.again(e["id"])), methods=["POST"]),
        Route(one + "/start", api(lambda r, b, a, e: office.start(e["id"])), methods=["POST"]),
        Route(one + "/knowledge", api(knowledge), methods=["POST"]),
        Route(one + "/how-tos", api(how_tos), methods=["POST"]),
        Route(one + "/messages", api(messages, user=True)),
        Route(one + "/private", api(private), methods=["POST"]),
        Route(one + "/rooms", api(lambda r, b, a, e: office.chats(e, a["person"]), user=True)),
        Route(one + "/waiting", api(take_back, user=True), methods=["POST"]),
        Route(one + "/google", api(google), methods=["POST"]),
        Route(one + "/look", api(look)),
        Route(one + "/books", api(books), methods=["POST"]),
        Route(one + "/browser", api(web), methods=["POST"]),
        Route(one + "/plans", api(cancel_plan), methods=["POST"]),
        Route(one + "/internet", api(internet), methods=["POST"]),
        Route(one + "/answer", api(answer), methods=["POST"]),
        Route(one + "/whatsapp/off", api(phone, user=True), methods=["POST"]),
        Route(one + "/whatsapp/number", api(own_number), methods=["POST"]),
        Route(one + "/whatsapp/strangers", api(strangers), methods=["POST"]),
        Route("/api/whatsapp/setup", api(whatsapp_setup, public=True), methods=["POST"]),
        Route("/api/whatsapp/{line}", webhook, methods=["POST"]),
        Route("/staff/whatsapp", api(whatsapp_line, staff=True), methods=["POST"]),
        Route("/api/google/app", api(google_app, public=True), methods=["POST"]),
        Route("/api/google/callback", api(google_back)),
        Route(one + "/chat", api(chat, user=True), methods=["POST"]),
        Route("/staff/companies/{id}", api(close_test, staff=True), methods=["DELETE"]),
        Route("/staff/model", api(model, staff=True), methods=["POST"]),
        Route(staff + "/nights", api(nights, staff=True)),
        Route(staff + "/nights_on", api(switch, staff=True), methods=["POST"]),
        Route(staff + "/sleep", api(lambda r, b, a, e: {"id": office.sleep(e["id"])}, staff=True), methods=["POST"]),
        Route(staff + "/nights/{nid:int}/undo",
              api(lambda r, b, a, e: office.undo(e["id"], r.path_params["nid"]), staff=True), methods=["POST"]),
    ]

    @contextlib.asynccontextmanager
    async def life(app):
        if office.google.on:
            load()
        if watch:
            office.refresh_all()
            threading.Thread(target=office.watch, daemon=True).start()
            threading.Thread(target=office.watch_mail, daemon=True).start()
            threading.Thread(target=office.whatsapp.watch, daemon=True).start()
            threading.Thread(target=office.whatsapp.watch_out, daemon=True).start()
            for job in (False, True):
                threading.Thread(target=office.watch_clock, args=(job,), daemon=True).start()
        yield
        await run_in_threadpool(office.close)

    return Starlette(routes=routes, lifespan=life)


def main() -> None:
    import uvicorn
    settings = Settings.from_env()
    if settings.missing():
        print(f"Employees can't work yet: {settings.missing()}", flush=True)
    uvicorn.run(create(Office(settings)), host=os.environ.get("PORTAL_HOST", "127.0.0.1"),
                port=int(os.environ.get("PORTAL_PORT", "8000")), timeout_graceful_shutdown=10)


if __name__ == "__main__":
    main()
