"""The logins an employee uses on websites: a user name and a password, for one website each.

- A person types them on our page, never in a chat. They are locked with our key right away, with whose they are and for which website inside the lock.
- The employee knows for which website there is one and the user name, and never the password. It is typed for the employee by the browser (portal/surf.py),
  and only on that website, over a safe connection: not on a page that only looks like it. If a page shows it again, it is struck out before the employee reads it.
- What the website remembers a login by (its cookies) is locked in the same way, so that not every visit takes a new code.
- Taking a login away takes all of it away, at once."""
import json
import re
import threading
import time
from urllib.parse import urlsplit

WAIT = 420                       # seconds that the question stays open
TRIES = 4                        # times that a password is typed in an hour: more, and websites lock the account
REMEMBERED = 200_000             # letters of cookies of one website
ENDS = re.compile(r"(co|com|org|net|gov|ac|edu|muni|k12|idf|ltd|plc|gob|or|ne|go)\.[a-z]{2}")          # the end of many people's addresses, not the address of a website

NOT_NOW = "The person didn't want to save a login now. Don't ask again before they say so."
WITH = ("Now log in (open the page again if it closed): type the user name, and use the step `password` on the password field. If the website refuses it, don't type it again and don't guess why: "
        "say what the website wrote, in its own words, and ask two things: is the password on the card right (“Show” lets them see it), and at which address do they log in themselves, because it may be another page.")
# What comes along when text is copied from a chat, and nobody sees: marks for the direction of writing, and spaces around it.
UNSEEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
WITHOUT = "There is no password: this website sends a code."
LATE = "Nobody saved the login in time.{link} Say it in one line, and go on when they tell you that it is there."
IN_PRIVATE = "This is not the place to ask for a login: somebody who manages you adds it in your private chat, or on your Tools page, under “Internet” (in Hebrew: בעמוד הכלים, ״אינטרנט״).{link}"


def website(text: str) -> str:
    """"https://www.shop.co.il/login" -> "shop.co.il". A login holds for this address and everything under it."""
    text = str(text or "").strip().lower()
    try:
        host = (urlsplit(text if "://" in text else f"https://{text}").hostname or "").rstrip(".").removeprefix("www.").encode("idna").decode()
    except (ValueError, UnicodeError):
        host = ""
    if not re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]+", host) or ENDS.fullmatch(host) or len(host) > 200:
        raise ValueError("This is not the address of a website.")
    return host


class Logins:
    def __init__(self, store, google):
        self.store, self.google, self.lock, self.tried = store, google, threading.Lock(), {}

    @property
    def on(self) -> bool:
        return bool(self.google.settings.key)

    def keep(self, eid: str, site: str, username: str, password: str) -> None:
        site, username = website(site), " ".join(UNSEEN.sub("", str(username or "")).split())
        password = UNSEEN.sub("", str(password or "")).strip()
        if not self.on or not username or len(username) > 200 or len(password) > 500 or "\n" in password:
            raise ValueError("Fill in the website and the user name.")
        # It holds for everything under this address: an older one for a part of it would be typed there instead.
        for old in [x["site"] for x in self.store.sites(eid) if self.fits(site, x["site"])]:
            self.forget(eid, old)
        self.store.keep_site(eid, site, self.google._seal({"username": username, "password": password}, f"{eid}/{site}"))
        for a in self.store.asks(eid):                     # the employee stands still for it, in the chat
            if a["status"] == "open" and a["what"]["tool"] == "save_login" and self.fits(site, dict(a["what"]["lines"])["site"]):
                self.google.decide(eid, a["id"], True)

    def forget(self, eid: str, site: str) -> None:
        self.store.drop_site(eid, site)
        self.google.browser.gone(eid)                      # it may be logged in right now
        with self.lock:
            self.tried.pop((eid, site), None)

    @staticmethod
    def fits(site: str, host: str) -> bool:
        return host == site or host.endswith("." + site)

    def _open(self, eid: str, row: dict, what: str = "sealed") -> dict:
        return self.google._open(row[what], f"{eid}/{row['site']}")

    def all(self, eid: str) -> list:
        return [{"site": r["site"], "username": self._open(eid, r).get("username", ""), "used": r["used"]} for r in self.store.sites(eid)]

    def at(self, eid: str, host: str) -> dict:
        """The login for this address: {site, username, password, cookies}, or {}. The nearest, when there are two."""
        host = host.lower().removeprefix("www.")
        rows = sorted((r for r in self.store.sites(eid) if self.fits(r["site"], host)), key=lambda r: -len(r["site"]))
        if not rows or not (got := self._open(eid, rows[0])):
            return {}
        return {"site": rows[0]["site"], "username": got["username"], "password": got["password"], "cookies": self._open(eid, rows[0], "cookies").get("cookies", [])}

    def once_more(self, eid: str, site: str) -> bool:
        """May the password be typed again?"""
        now = time.time()
        with self.lock:
            before = [x for x in self.tried.get((eid, site), []) if x > now - 3600]
            self.tried[eid, site] = [*before, now][:TRIES + 1]
        if len(before) >= TRIES:
            return False
        self.store.site_used(eid, site)
        return True

    def remember(self, eid: str, site: str, cookies: list) -> None:
        if len(json.dumps(cookies)) <= REMEMBERED:
            self.store.site_cookies(eid, site, self.google._seal({"cookies": cookies}, f"{eid}/{site}"))

    # ---- asking for one ----

    def link(self, eid: str) -> str:
        site = self.google.settings.site
        return f"{site}/#/e/{eid}/tools/internet" if site else ""

    def want(self, eid: str, host: str, here: bool) -> tuple:
        """The person fills it in where the question is, and the employee goes on. here: is this a private chat with somebody in it?"""
        site = website(host)
        link = f" The page: {self.link(eid)}" if self.link(eid) else ""
        if not here:
            return IN_PRIVATE.format(link=link), True
        said = self.google.ask(eid, {"tool": "save_login", "lines": [["site", site]], "link": self.link(eid)}, WAIT)
        got = self.at(eid, site)
        if said and got:
            return f"Saved, for {got['site']}. The user name is {got['username']}. " + (WITH if got["password"] else WITHOUT), False
        return (NOT_NOW if said is False else LATE.format(link=link)), True

    def view(self, eid: str) -> dict:
        """For the page. Never a password."""
        have = self.all(eid)
        asked = [dict(a["what"]["lines"])["site"] for a in self.store.asks(eid) if a["what"]["tool"] == "save_login" and a["status"] in ("open", "late")][-1:]
        return {"have": have, "wanted": next((s for s in asked if not any(self.fits(x["site"], s) for x in have)), "")}
