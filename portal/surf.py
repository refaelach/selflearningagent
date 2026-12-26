"""Runs inside the browser's own container (portal/browser.py starts it, one for each conversation): a real Chromium on a screen of its own, used with a mouse and
a keyboard. After every step there is a picture of the page, and its words with a number on everything that can be pressed or filled in: a step goes to a number,
or to a place in the picture. One JSON line in, one out. It holds nothing of ours, and its only way out is the door."""
import base64
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
from urllib.parse import quote, quote_plus, urlsplit

from playwright.sync_api import Error, TimeoutError as Late, sync_playwright

LARGE = 25_000_000
WIDE, HIGH = 1280, 800                      # the page, and the picture of it: a place in one is a place in the other
DOES = """a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[role=option],[role=combobox],[role=textbox],[contenteditable=""],[contenteditable=true],[onclick]"""
SEARCH = re.compile(r"search|query|find|filter|keyword|\bq\b|חיפוש|חפש|סינון", re.I)
PRIVATE = re.compile(r"\S@\S+\.\w|\d{8,}")
# What binds or can't be undone is asked for, also when nothing was filled in.
GRAVE = re.compile(r"\b(pay|buy|purchase|order now|place (the |your )?order|check ?out|subscribe|book now|reserve|confirm (order|booking|purchase)|donate|delete|close account|sign(?![ -]?in\b)|i agree|accept offer)\b"
                   r"|לתשלום|תשלום|לשלם|קנ[הו]|רכיש|להזמין|הזמנה|הזמן|הירשם|להירשם|למחוק|מחיק|תרומ|לחתום|אני מסכי", re.I)
LEAVE = re.compile(r"unsubscribe|opt.?out|הסר|ביטול הרשמה|להסיר", re.I)
PASSWORD = "A password is never typed by you: use the step password, which types the saved one."
CARD = "Card numbers are never typed by you. The person does this part themselves."
KEYS = {"Enter", "Escape", "Tab", "Shift+Tab", "Space", "PageDown", "PageUp", "Home", "End", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Backspace", "Delete", "ControlOrMeta+A"}
PATIENCE = 35                               # seconds in one go, for a page that says it is not ready
SENDS = {"Enter", "Space"}
HOLD_ON = re.compile(r"verifying (your browser|you are)|checking (your|if the site)|just a moment|please wait|^loading\W*$|^טוען\W*$|אנא המ?תינו|נא להמתין|בודקים את הדפדפן", re.I)
WAYS = {"down": (0, 1), "up": (0, -1), "right": (1, 0), "left": (-1, 0)}
WRITTEN = {"", "text", "email", "tel", "search", "password", "url"}

SEE = r"""(from) => {
  const out = [], skip = {SCRIPT:1, STYLE:1, NOSCRIPT:1, TEMPLATE:1, HEAD:1, IFRAME:1, OBJECT:1}, line = /^(P|DIV|LI|TR|H[1-6]|SECTION|ARTICLE|TABLE|DT|DD|UL|OL|FORM|FIELDSET|HEADER|FOOTER|NAV|MAIN|LABEL|BR)$/;
  const does = DOES;
  const tidy = s => (s || '').replace(/\s+/g, ' ').trim();
  let n = from;
  const label = el => el.labels && [...el.labels].map(l => { const c = l.cloneNode(true); c.querySelectorAll('select,textarea,input,button,script,style').forEach(x => x.remove()); return c.textContent; }).join(' ');          // without what is chosen or written in the field itself
  const name = el => tidy(el.getAttribute('aria-label') || (el.getAttribute('aria-labelledby') || '').split(' ').map(i => i && el.getRootNode().getElementById?.(i)?.innerText).join(' ') || label(el) || el.placeholder || (/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) ? '' : el.innerText) || el.title || el.querySelector?.('img[alt]')?.alt || (el.type === 'submit' || el.type === 'button' ? el.value : '') || el.name || '').slice(0, 160);
  const one = el => {
    const tag = el.tagName, type = (el.type || '').toLowerCase(), role = el.getAttribute('role') || '', on = el.checked ?? el.getAttribute('aria-checked') === 'true';
    el.setAttribute('data-n', ++n);
    const no = el.disabled || el.getAttribute('aria-disabled') === 'true' ? ', switched off' : '';
    if (tag === 'SELECT') return `[${n} choice “${name(el)}”: ${tidy(el.selectedOptions[0]?.text)} — of: ${[...el.options].slice(0, 40).map(o => tidy(o.text)).join(' / ')}${no}]`;
    if (type === 'checkbox' || type === 'radio' || /^(checkbox|radio|switch)$/.test(role)) return `[${n} ${type || role} ${on ? 'ON' : 'off'}: ${name(el)}${no}]`;
    if (type === 'file') return `[${n} file: ${name(el)}${no}]`;
    if (type === 'password') return `[${n} password field: ${name(el)}${no}]`;
    if (tag === 'TEXTAREA' || el.isContentEditable || role === 'textbox' || tag === 'INPUT' && !/^(submit|button|image|reset)$/.test(type)) return `[${n} field “${name(el)}”: ${tidy(el.value ?? el.innerText).slice(0, 300)}${el.required ? ' (needed)' : ''}${no}]`;
    return `[${n} ${tag === 'A' || role === 'link' ? 'link' : 'button'}: ${name(el)}${no}]`;
  };
  const walk = node => {
    if (node.nodeType === 3) { const s = node.data.replace(/\s+/g, ' '); if (s.trim()) out.push(s); return; }
    if (node.nodeType !== 1 && node.nodeType !== 11) return;
    if (node.nodeType === 1) {
      if (skip[node.tagName] || node.getAttribute('aria-hidden') === 'true' && !node.querySelector(does) && !node.matches(does)) return;
      const s = getComputedStyle(node), file = node.type === 'file';
      if (!file && (s.display === 'none' || s.visibility === 'hidden')) return;
      if (node.tagName === 'INPUT' && node.type === 'hidden') return;
      if (node.matches(does)) {
        const r = node.getBoundingClientRect();
        if (r.width || file || s.display === 'contents') {
          out.push(' ' + one(node) + ' ');
          // A whole card that can be pressed: also what is written on it, and what can be pressed inside.
          if (/^(INPUT|SELECT|TEXTAREA)$/.test(node.tagName) || node.isContentEditable || !(node.querySelector(does) || (node.innerText || '').length > 160)) return;
        }
      }
      if (node.tagName === 'IMG') { if (node.alt) out.push(` (picture: ${tidy(node.alt)}) `); return; }
      if (node.tagName === 'SVG' || node.tagName === 'svg') return;
    }
    const block = node.nodeType === 1 && line.test(node.tagName);
    if (block) out.push('\n');
    if (node.tagName === 'TD' || node.tagName === 'TH') out.push(' | ');
    for (const c of (node.shadowRoot || node).childNodes) walk(c);
    if (node.shadowRoot) for (const s of node.shadowRoot.querySelectorAll('slot')) for (const c of s.assignedNodes()) walk(c);
    if (block) out.push('\n');
  };
  document.querySelectorAll('[data-n]').forEach(x => x.removeAttribute('data-n'));
  if (document.body) walk(document.body);
  return [out.join('').replace(/[ \t]+/g, ' ').replace(/ ?\n[ \n]*/g, '\n').trim(), n];
}""".replace("DOES", json.dumps(DOES))
ABOUT = r"""el => { const t = s => (s || '').replace(/\s+/g, ' ').trim(), type = (el.type || '').toLowerCase(), tag = el.tagName;
  const label = el => el.labels && [...el.labels].map(l => { const c = l.cloneNode(true); c.querySelectorAll('select,textarea,input,button,script,style').forEach(x => x.remove()); return c.textContent; }).join(' ');
  const near = t([el.getAttribute('aria-label'), label(el), el.placeholder, el.title, /^(INPUT|SELECT|TEXTAREA)$/.test(tag) ? (/^(submit|button)$/.test(type) ? el.value : '') : el.innerText].filter(Boolean)[0]).slice(0, 120);
  return { type, tag, name: near || t(el.name), ids: [el.name, el.id, el.getAttribute('role'), near, type].join(' '), fill: el.autocomplete || '', href: tag === 'A' ? el.getAttribute('href') || '' : '',
    form: el.form ? t(el.form.innerText).slice(0, 300) : '', edits: el.isContentEditable,
    // Words that nothing can be done with, or a place that a program on the page listens to?
    live: el.matches(DOES) || /^(CANVAS|EMBED|OBJECT|VIDEO)$/.test(tag) || getComputedStyle(el).cursor === 'pointer' }; }""".replace("DOES", json.dumps(DOES))
AT = r"""([x, y]) => { let el = document.elementFromPoint(x, y), i; while (el?.shadowRoot && (i = el.shadowRoot.elementFromPoint(x, y)) && i !== el) el = i; return el; }"""
FOCUS = r"""() => { let el = document.activeElement; while (el?.shadowRoot?.activeElement) el = el.shadowRoot.activeElement; return el === document.body ? null : el; }"""


# Where websites get their advertisements from: more than half of the weight of a news site, and nothing that somebody at work needs.
ADS = ["doubleclick.net", "googlesyndication.com", "googleadservices.com", "2mdn.net", "imasdk.googleapis.com", "adnxs.com", "amazon-adsystem.com", "rubiconproject.com",
       "pubmatic.com", "openx.net", "casalemedia.com", "adsrvr.org", "smartadserver.com", "criteo.net", "bidder.criteo.com", "3lift.com", "bidswitch.net", "moatads.com",
       "cdn.taboola.com", "trc.taboola.com", "widgets.outbrain.com", "amplify.outbrain.com", "teads.tv", "vidazoo.com", "connatix.com", "primis.tech", "sekindo.com",
       "adsafeprotected.com", "browsiprod.com", "browsi.com", "sharethrough.com", "indexww.com", "gumgum.com", "yieldmo.com", "cootlogix.com", "id5-sync.com"]


def road(door: str) -> int:
    """The browser speaks to this port; behind it is the door, a socket. -> the port"""
    def pump(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def one(a):
        with a, socket.socket(socket.AF_UNIX) as b:
            try:
                b.connect(door)
            except OSError:
                return
            t = threading.Thread(target=pump, args=(a, b), daemon=True)
            t.start()
            pump(b, a)
            t.join()
    s = socket.create_server(("127.0.0.1", 0), backlog=128)

    def serve():
        while True:
            threading.Thread(target=one, args=(s.accept()[0],), daemon=True).start()
    threading.Thread(target=serve, daemon=True).start()
    return s.getsockname()[1]


def screen() -> str:
    """A screen for the browser to be on, or "" where there is none (then it runs without one)."""
    if not shutil.which("Xvfb"):
        return ""
    read, write = os.pipe()
    subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", f"{WIDE + 20}x{HIGH + 120}x24", "-nolisten", "tcp"], pass_fds=[write], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(write)
    with os.fdopen(read) as f:
        n = f.readline().strip()
    return f":{n}" if n else ""


def payment(text: str) -> bool:
    """Is this the number of a card? They end in a figure that the others add up to."""
    if not re.fullmatch(r"\d(?:[ -]?\d){12,18}", text.strip()):
        return False
    figures = [int(c) for c in text if c.isdigit()][::-1]
    return (sum(figures[::2]) + sum(sum(divmod(2 * d, 10)) for d in figures[1::2])) % 10 == 0


class No(Exception):
    """Carries the sentence for the employee."""


class Key(Exception):
    """The password for this website is needed."""


class Surf:
    def __init__(self, play, port: int, language: str):
        self.screen = screen()
        browser = play.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, headless=not self.screen, env={**os.environ, "DISPLAY": self.screen},
                                       args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--window-position=0,0", f"--window-size={WIDE + 20},{HIGH + 120}"],         # the container is the sandbox
                                       proxy={"server": f"http://127.0.0.1:{port}", "bypass": "<-loopback>"})
        self.context = browser.new_context(locale=language, viewport={"width": WIDE, "height": HIGH}, accept_downloads=True)
        self.context.set_default_timeout(8000)
        self.context.on("page", self.new)
        self.where, self.filled, self.picked, self.notes, self.files, self.asked = {}, {}, set(), [], [], None
        self.papers, self.sent = {}, False                    # what was filled in on each page that was loaded; was something just sent?
        self.trusted, self.fine, self.agreed, self.coming = [], set(), {}, []       # websites that a person named; that they said yes to; what they agreed to put in there; the steps from here on
        self.closer, self.choosing, self.fell, self.patience = None, False, [], PATIENCE
        self.keyed, self.secrets, self.logins, self.key, self.inside = set(), set(), [], None, set()          # fields that are only about logging in; what is never told; whose logins there are; websites it logged in to
        self.new_page()

    def new(self, page) -> None:
        self.page = page
        page.on("crash", lambda p: self.fell.append(p))
        page.on("dialog", self.dialog)
        page.on("download", self.files.append)
        page.on("filechooser", lambda _: self.choosing or self.notes.append("This button takes a file. Use the step file on it, with the path of the file."))
        page.on("framenavigated", lambda f: (self.filled.clear(), self.keyed.clear()) if f == page.main_frame and self.sent else None)
        page.on("close", lambda _: self.back_to())
        self.no_ads(page)

    def no_ads(self, page) -> None:
        try:                                               # lasts as long as the page
            s = self.context.new_cdp_session(page)
            s.send("Network.enable")
            s.send("Network.setBlockedURLs", {"urls": [f"*://{x}{host}/*" for host in ADS for x in ("", "*.")]})
        except Error:
            pass

    def back_to(self) -> None:
        if left := [p for p in self.context.pages if not p.is_closed()]:
            self.page = left[-1]

    def dialog(self, d) -> None:
        self.notes.append(f"The page asked: “{d.message[:300]}”" + (", and it was answered with yes." if d.type in ("confirm", "beforeunload") else "."))
        d.accept()

    def settle(self) -> None:
        for state, wait in (("domcontentloaded", 12000), ("networkidle", 2500)):
            try:
                self.page.wait_for_load_state(state, timeout=wait)
            except Error:
                pass
        while True:                                        # some websites first look at who comes, or are empty for a while: a person waits too
            try:
                words, more = self.page.evaluate("[(document.body?.innerText || '').trim().slice(0, 600), !!document.querySelector('img, canvas, svg, video, iframe, input, embed, object')]")
            except Error:                                  # it is just going to the next page
                words, more = "", False
            holds = len(words) < 600 and bool(HOLD_ON.search(words))
            if not holds and (words or more or self.patience <= PATIENCE - 8):
                return
            if self.patience <= 0:
                break
            self.patience -= 1
            self.page.wait_for_timeout(1000)
        self.notes.append("The website still shows that it is loading or checking. Do the step wait and look again, a few times, before you say that it doesn't work.")

    def up(self) -> bool:
        """A page that was too heavy falls over, and nothing works on it any more: another takes its place. -> did it fall"""
        if self.page not in self.fell:
            return False
        old = self.page
        self.fell.clear()
        self.new_page()
        try:
            old.close()
        except Error:
            pass
        return True

    def new_page(self) -> None:
        self.page = self.context.new_page()
        self.no_ads(self.page)                             # once more: what the event does isn't waited for

    def open(self, url: str, again: bool = True) -> None:
        self.up()
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Late:
            self.notes.append("The page is slow: this is what is there so far.")
        except Error as e:
            if again and self.up():
                return self.open(url, False)
            if "Download is starting" not in str(e):
                raise No("This page could not be opened. It may not exist, or it lets no one in from here.") from e
            self.page.wait_for_timeout(300)
        self.settle()

    def view(self) -> dict:
        self.where, text, n = {}, [], 0
        for f in self.page.frames:
            try:
                if f != self.page.main_frame and not f.frame_element().is_visible():
                    continue
                got, last = f.evaluate(SEE, n)
            except Error:
                continue
            self.where.update(dict.fromkeys(range(n + 1, last + 1), f))
            n = last
            if got:
                text.append(got if f == self.page.main_frame else f"--- inside the page ---\n{got}")
        try:
            title = self.page.title()
        except Error:
            title = ""
        return {"url": self.page.url, "title": title[:200], "text": "\n".join(text)[:300_000]}

    # ---- which thing a step is about ----

    @staticmethod
    def place(at) -> tuple:
        if not (isinstance(at, list) and len(at) == 2 and all(isinstance(v, (int, float)) for v in at) and 0 <= at[0] < WIDE and 0 <= at[1] < HIGH):
            raise No(f"A place is [x, y] in the picture, from [0, 0] at the top left to [{WIDE - 1}, {HIGH - 1}].")
        return tuple(at)

    def under(self, x: float, y: float) -> tuple:
        """What is there, also inside a page within the page. -> (frame, thing)"""
        frame = self.page.main_frame
        while True:
            el = frame.evaluate_handle(AT, [x, y]).as_element()
            inner = el and el.content_frame()
            if not inner:
                return frame, el and el.evaluate_handle("(el, does) => el.closest(does) || el", DOES).as_element()
            left, top = el.evaluate("el => { const r = el.getBoundingClientRect(); return [r.left + el.clientLeft, r.top + el.clientTop]; }")
            frame, x, y = inner, x - left, y - top

    def cursor(self) -> tuple:
        """What is being written in now."""
        frame = self.page.main_frame
        while True:
            el = frame.evaluate_handle(FOCUS).as_element()
            inner = el and el.content_frame()
            if not inner:
                return frame, el
            frame = inner

    def meant(self, step: dict) -> tuple:
        """By its number, by its place in the picture, or neither: where the cursor is. -> (frame, thing)"""
        if step.get("on") is not None:
            el = self.thing(step)
            return self.where[step["on"]], el
        if step.get("at") is not None:
            return self.under(*self.place(step["at"]))
        return self.cursor()

    def thing(self, step: dict):
        n = step.get("on")
        if n not in self.where:
            raise No(f"There is no number {n} on the page.")
        el = self.where[n].locator(f'[data-n="{n}"]').first
        if not el.count():
            raise No(f"Number {n} is no longer on the page: it changed. Look at it again.")
        return el

    # ---- what goes into a website ----

    def paper(self) -> None:
        """What was filled in belongs to the page as it was loaded. A page may give itself another address at any time: then it is still the same one."""
        try:
            s = self.context.new_cdp_session(self.page)
            now = s.send("Page.getFrameTree")["frameTree"]["frame"]["loaderId"]
            s.detach()
        except Error:
            return
        self.filled, self.keyed = self.papers.setdefault(now, ({}, set()))

    def site(self) -> str:
        return re.sub(r"^https?://(www\.)?|/.*$", "", self.page.url)[:100]

    def trusts(self) -> bool:
        """Did a person here name this website, or say yes to it, or is there a login for it?"""
        host = self.host(self.page.url)
        return host in self.fine or any(host == t or host.endswith("." + t) for t in [*self.trusted, *(x["site"] for x in self.logins)])

    def planned(self) -> dict:
        """What this and the next steps put in, so that a person is asked once for all of it."""
        out = {}
        for s in self.coming:
            if s.get("do") not in ("type", "choose", "file") or s.get("told"):
                continue
            try:
                name = self.meant(s)[1].evaluate(ABOUT)["name"] if s.get("on") is not None or s.get("at") is not None else ""
            except (No, Error, AttributeError, TypeError):
                name = ""
            name = name or {"file": "file", "choose": "choice"}.get(s["do"], "field")
            while name in out:
                name += " +"
            out[name] = str(s["name"] if s["do"] == "file" else s.get("text") or "")
        return out

    def give(self, step: dict, what: dict, yes) -> None:
        """A page can read what is put into it at once, before anything is sent. So a file always waits for a yes first, and text on a website that nobody here named."""
        value, site, file = str(step["name"] if step["do"] == "file" else step.get("text") or ""), self.site(), step["do"] == "file"
        looks = SEARCH.search(what["ids"]) and len(value) <= 80 and not PRIVATE.search(value)
        if not value or value in self.agreed.get(site, ()) or not file and (step.get("told") or looks or self.trusts()):
            return
        fields = self.planned()
        about = {"site": site, "button": "?", "fields": {**self.filled, **fields}}
        if not (yes is True or yes == about):
            self.asked = about
            raise StopIteration
        if yes is not True:
            self.fine.add(self.host(self.page.url))
            self.agreed.setdefault(site, set()).update(about["fields"].values())

    def binds(self, what: dict, submits: bool) -> bool:
        """Would this send what was filled in, or commit to something?"""
        if not submits or LEAVE.search(what["name"]) and all(k in self.picked or re.fullmatch(r"\S+@\S+", v) for k, v in self.filled.items()):          # off a mailing list
            return False
        # Logging in sends nothing but what was saved for this very website. Enter doesn't say what it does, so that one is asked for.
        rest = [k for k in self.filled if k not in self.keyed]
        return bool(rest or GRAVE.search(what["name"]) or self.filled and what["name"] in SENDS)

    # ---- logging in ----

    @staticmethod
    def host(url: str) -> str:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")

    def login(self, url: str) -> dict:
        """The website there is a login for, when this is an address of it."""
        some = [x for x in self.logins if self.host(url) == x["site"] or self.host(url).endswith("." + x["site"])]
        return max(some, key=lambda x: len(x["site"]), default={})

    def password(self, step: dict, frame, el, what: dict) -> None:
        """The portal gives it when it is needed, for one website. It goes into a password field on that website, and nowhere else."""
        if what["type"] != "password":
            raise No("This is not a password field.")
        if not self.key:
            raise Key(self.host(frame.url))
        key, self.key = self.key, None
        if self.login(frame.url).get("site") != key["site"] or urlsplit(frame.url).scheme != "https" and not key["plain"]:
            raise No("This page is not a safe page of the website that the login is for. The password was NOT typed.")
        if len(key["password"]) > 3:
            self.secrets.add(key["password"])
        try:
            self.write(el, what, key["password"])
            whole = el.input_value() == key["password"]
        except Error:
            raise No("The password field did not take it.") from None          # what Playwright says may have it in it
        if not whole:
            raise No("The field took only a part of the password: the saved one is longer than this website allows, or has a letter in it that can't be typed there.")
        self.filled[what["name"] or "password"] = "••••"
        self.keyed.add(what["name"] or "password")
        self.inside.add(key["site"])

    def code(self, step: dict, frame, el, what: dict) -> None:
        text = re.sub(r"[\s-]", "", str(step.get("text") or ""))
        site = self.login(frame.url).get("site")
        if not re.fullmatch(r"[A-Za-z0-9]{4,10}", text):
            raise No("A code is 4 to 10 letters or figures.")
        if not site and not (step.get("told") and (step.get("plain") or urlsplit(frame.url).scheme == "https")):
            raise No("There is no login for this website, and nobody wrote this code to you here in the last half hour. If it came another way, use type: then the person sees it before it is sent.")
        el.click()
        self.page.keyboard.press("ControlOrMeta+A")
        self.page.keyboard.type(text, delay=40)                # sometimes every figure has a field of its own
        self.filled[what["name"] or "code"] = text
        self.keyed.add(what["name"] or "code")
        if site:
            self.inside.add(site)

    def write(self, el, what: dict, text: str) -> None:
        """Key after key, like a person: some pages only notice that. What was in the field goes."""
        if what["tag"] == "INPUT" and what["type"] not in WRITTEN or what["edits"] or len(text) > 300 or "\n" in text:
            return el.fill(text)
        try:
            el.click(timeout=2000)
        except Error:                                          # something lies over it
            el.focus()
        el.fill("")
        self.page.keyboard.type(text, delay=12)
        if el.input_value() != text and (what["type"] == "password" or not el.input_value()):
            el.fill(text)

    def clean(self, got):
        """A page can show a password again, also in its address. Nobody reads it there."""
        if isinstance(got, dict):
            return {k: self.clean(v) for k, v in got.items()}
        if isinstance(got, list):
            return [self.clean(v) for v in got]
        if isinstance(got, str):
            for x in self.secrets:
                for form in {x, " ".join(x.split()), quote(x), quote(x, safe=""), quote_plus(x), html.escape(x), json.dumps(x)[1:-1]}:
                    got = got.replace(form, "••••") if form else got
        return got

    def picture(self) -> bytes:
        cover = []
        if self.secrets:
            for f in self.page.frames:
                try:
                    if any(x in f.locator("body").inner_text(timeout=2000) for x in self.secrets):
                        raise No("The page shows the password, so no picture was taken.")
                    fields = f.locator("input:not([type=password]):not([type=hidden]), textarea")
                    cover += [fields.nth(i) for i in range(fields.count()) if any(x in fields.nth(i).input_value(timeout=1000) for x in self.secrets)]
                except Error:
                    continue
        if not self.closer:
            for quality in (65, 40, 20):                       # a larger one is made smaller on its way, and then its places are not those of the page
                got = self.page.screenshot(type="jpeg", quality=quality, mask=cover, scale="css")
                if len(got) < 190_000:
                    break
            return got
        if cover:
            raise No("The password stands on this page, so it can't be seen from closer.")
        (x, y), (right, low) = self.closer
        left, top = self.page.evaluate("[scrollX, scrollY]")
        clip = {"x": left + x, "y": top + y, "width": right - x, "height": low - y, "scale": min(WIDE / (right - x), HIGH / (low - y), 4)}
        s = self.context.new_cdp_session(self.page)
        try:
            return base64.b64decode(s.send("Page.captureScreenshot", {"format": "jpeg", "quality": 75, "clip": clip})["data"])
        finally:
            s.detach()

    def remembered(self) -> list:
        """What the website knows this login by, for the next time."""
        site = self.login(self.page.url).get("site")
        if not site or site not in self.inside:
            return []
        near = lambda d: d == site or d.endswith("." + site) or site.endswith("." + d) and "." in d
        return [c for c in self.context.cookies() if near(c["domain"].lstrip(".").removeprefix("www."))]

    def step(self, step: dict, yes: bool) -> None:
        do = step.get("do")
        if do == "back":
            self.page.go_back(wait_until="domcontentloaded")
        elif do == "scroll":
            if step.get("text", "down") not in WAYS:
                raise No("scroll goes down, up, left or right.")
            if step.get("at") is not None:                     # a list or a map that moves by itself
                self.page.mouse.move(*self.place(step["at"]))
            x, y = WAYS[step.get("text", "down")]
            self.page.mouse.wheel(x * 640, y * 640)
            self.page.wait_for_timeout(500)
        elif do == "wait":
            self.page.wait_for_timeout(4000)
        elif do == "press":
            if step.get("text") not in KEYS:
                raise No(f"These keys can be pressed: {', '.join(sorted(KEYS))}.")
            _, el = self.cursor()
            what = el.evaluate(ABOUT) if el else {}
            writes = what and (what["edits"] or what["tag"] == "TEXTAREA" or what["tag"] == "INPUT" and what["type"] in WRITTEN)
            if step["text"] == "Enter" or step["text"] in SENDS and not writes and what.get("type") not in ("checkbox", "radio"):
                button = bool(what) and not writes and self.submits(what)          # then the key presses it. Enter in any field sends the form it is in
                there = bool(what) and what["href"] and not button
                self.ask({"name": button and what["name"] or step["text"]}, not there and (button or step["text"] == "Enter" or not what), yes)
            self.page.keyboard.press(step["text"])
        elif do in ("password", "code"):
            frame, el = self.meant(step)
            if not el:
                raise No("There is no field there.")
            getattr(self, do)(step, frame, el, el.evaluate(ABOUT))
        elif do == "hover":
            if step.get("on") is not None:
                self.thing(step).hover()
            else:
                self.page.mouse.move(*self.place(step.get("at")))
            self.page.wait_for_timeout(300)
        elif do == "drag":
            a, z = self.place(step.get("at")), self.place(step.get("to"))
            self.ask({"name": "?"}, True, yes)                 # it may be a "slide to confirm"
            self.page.mouse.move(*a)
            self.page.mouse.down()
            self.page.mouse.move(*z, steps=15)
            self.page.mouse.up()
        elif do in ("click", "double_click", "right_click", "type", "choose", "check", "uncheck", "file"):
            frame, el = self.meant(step)
            if not el and do != "type":
                raise No("Say on what: its number, or its place in the picture.")
            what = el.evaluate(ABOUT) if el else {"type": "", "tag": "", "name": "", "ids": "", "fill": "", "href": "", "form": "", "edits": False, "live": True}
            if do == "file":
                self.give(step, what, yes)
            if do.endswith("click"):
                self.click(step, el, what, yes)
                login = self.filled and self.keyed >= set(self.filled)
                if what["tag"] == "SELECT":                    # its list is drawn by the system, not by the page
                    self.notes.append("This is a list to choose from. Use the step choose, with the words of the one you want.")
                    el.focus()
                elif step.get("on") is not None and do == "click":
                    el.click()
                else:
                    x, y = self.place(step["at"]) if step.get("on") is None else self.middle(el)
                    self.page.mouse.move(x, y, steps=6)
                    self.page.mouse.click(x, y, click_count=2 if do == "double_click" else 1, button="right" if do == "right_click" else "left")
                login = login and self.submits(what)
                if login:
                    self.filled.clear()                       # it was sent. What comes now on the same page is something else
                    self.keyed.clear()
            elif do == "file":
                f = {"name": step["name"], "mimeType": step["kind"], "buffer": base64.b64decode(step["data"])}
                if what["type"] == "file":
                    el.set_input_files(f)
                else:
                    self.choosing = True
                    try:
                        with self.page.expect_file_chooser() as c:
                            el.click()
                        c.value.set_files(f)
                    finally:
                        self.choosing = False
                self.filled[what["name"] or "file"] = step["name"]
            elif do == "type":
                if what["type"] == "password" or what["fill"].startswith("cc-") or re.search(r"card.?(number|num|no)\b|cvv|cvc|מספר כרטיס|אשראי", what["ids"], re.I):
                    raise No(PASSWORD if what["type"] == "password" else CARD)
                text = str(step.get("text") or "")
                if payment(text):
                    raise No(CARD)
                self.give(step, what, yes)
                here = step.get("on") is None and step.get("at") is None
                if here or what["tag"] not in ("INPUT", "TEXTAREA"):          # where the cursor is, or in a page that is one big document
                    if step.get("at") is not None:
                        self.click(step, el, what, yes)
                        self.page.mouse.click(*self.place(step["at"]))
                    if step.get("on") is not None:
                        el.fill(text)
                    elif len(text) < 300 and "\n" not in text:
                        self.page.keyboard.type(text, delay=12)
                    else:                                      # a new line is not the key Enter, which may send it
                        self.page.keyboard.insert_text(text)
                else:
                    self.write(el, what, text)
                if text and (not SEARCH.search(what["ids"]) or PRIVATE.search(text)):
                    self.filled[what["name"] or "field"] = text
                    self.keyed.discard(what["name"] or "field")
                    if text == self.login(frame.url).get("username") or step.get("told"):
                        self.keyed.add(what["name"] or "field")
            elif do == "choose":
                try:
                    el.select_option(label=str(step.get("text")))
                except Error:
                    el.select_option(value=str(step.get("text")))
                if not SEARCH.search(what["form"]):
                    self.filled[what["name"] or "choice"] = str(step.get("text"))
                    self.picked.add(what["name"] or "choice")
            else:
                el.set_checked(do == "check", force=True)
        else:
            raise No("do is one of: click, double_click, right_click, hover, drag, type, password, code, choose, check, uncheck, file, press, scroll, back, wait.")

    @staticmethod
    def submits(what: dict) -> bool:
        """Can pressing this send something? A link to another page sends nothing that was filled in; a link that only the page's own program answers may."""
        field = what["edits"] or what["tag"] in ("TEXTAREA", "SELECT", "SUMMARY") or what["tag"] == "INPUT" and what["type"] not in ("submit", "button", "image", "reset")
        return what["live"] and not field and not (what["href"] and not what["href"].startswith(("#", "javascript:")))

    def click(self, step: dict, el, what: dict, yes) -> None:
        self.ask({**what, "name": what["name"] or "?"}, self.submits(what), yes)

    def middle(self, el) -> tuple:
        el.scroll_into_view_if_needed()
        box = el.bounding_box()
        if not box:
            raise No("It can't be seen on the page.")
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def ask(self, what: dict, submits: bool, yes: bool) -> None:
        """yes: the person said so, to what was on the card. When the page is another one by now, they are asked again."""
        about = {"site": self.site(), "button": what["name"][:120], "fields": dict(self.filled)}
        if not self.binds(what, submits):
            return
        mine, agreed = [v for k, v in self.filled.items() if k not in self.keyed], self.agreed.get(about["site"], set())
        if not (yes is True or yes == about or mine and agreed.issuperset(mine) and not GRAVE.search(what["name"])):
            self.asked = about
            raise StopIteration
        agreed.clear()                                         # a yes is for sending it once
        self.sent = True

    def steps(self, steps: list, begin: int, yes) -> dict:
        """-> {"stopped": which step waits for a yes, "about": what for} or {"no": what went wrong, "at": where}, or nothing"""
        for n, s in enumerate(steps[begin:], begin):
            try:
                self.sent, self.coming = False, steps[n:]
                self.paper()
                self.step(s, yes if yes is True or n == begin else None)
            except StopIteration:
                return {"stopped": n, "about": self.asked}
            except Key as e:
                return {"stopped": n, "key": str(e)}
            except No as e:
                return {"no": str(e), "at": n}
            except Error as e:
                print(f"step {s.get('do')}: {str(e)[:150]!r}", file=sys.stderr, flush=True)
                return {"no": f"This did not work: {'it took too long, or something covers it' if isinstance(e, Late) else 'the page did not take it'}.", "at": n}
            if s["do"] in ("click", "double_click", "right_click", "press", "back", "drag"):
                self.page.wait_for_timeout(250)
                self.settle()
        return {}

    def got(self) -> list:
        out = []
        for d in self.files[:5]:
            try:
                with open(d.path(), "rb") as f:
                    data = f.read(LARGE + 1)
                out.append({"name": d.suggested_filename[:150], **({"data": base64.b64encode(data).decode()} if len(data) <= LARGE else {})})
            except Error:
                out.append({"name": d.suggested_filename[:150]})
        self.files.clear()
        return out

    def do(self, job: dict) -> dict:
        self.notes.clear()
        self.patience = PATIENCE
        self.logins, self.key, self.trusted = job.get("logins", self.logins), job.get("key"), job.get("trusted", self.trusted)
        if job.get("cookies"):
            self.inside.add(self.login(job["url"]).get("site"))
            for c in job["cookies"]:
                try:
                    self.context.add_cookies([c])
                except Error:
                    pass
        out = {}
        if job["do"] == "open":
            self.open(job["url"])
        elif job["do"] == "steps":
            out = self.steps(job["steps"], job.get("begin", 0), job.get("yes"))
        at = self.page.url
        if "stopped" not in out and self.up():
            self.notes.append("The page was too heavy and closed itself. It was opened again: look whether the last thing was done before you do it again.")
            self.open(at)
        if job.get("picture") and "stopped" not in out:
            z = job.get("closer")
            try:
                self.closer = (self.place(z[:2]), self.place(z[2:])) if z else None
                if z and (z[2] - z[0] < 20 or z[3] - z[1] < 20):
                    raise No("closer is [left, top, right, bottom] in the picture, at least 20 wide and 20 high.")
                out["picture"] = base64.b64encode(self.picture()).decode()
            except No as e:
                self.notes.append(str(e))
            except Error:
                fell = self.up()
                try:                                       # a busy page needs a moment, a fallen one a new start
                    if fell:
                        self.open(at)
                    self.page.wait_for_timeout(1500)
                    out["picture"] = base64.b64encode(self.picture()).decode()
                    self.notes += ["The page was too heavy and closed itself. It was opened again: look whether the last thing was done before you do it again."] * fell
                except No as e:
                    self.notes.append(str(e))
                except Error:
                    self.notes.append("No picture could be taken this time. Try look_at_website once more in a moment.")
        if "stopped" not in out:
            out["view"] = self.view()
        seen = out.pop("picture", None)
        out = {**self.clean({**out, "notes": list(self.notes)}), **({"picture": seen} if seen else {})}
        return {**out, "files": self.got(), "cookies": self.remembered() if "view" in out else []}


def main() -> None:
    port = road(sys.argv[1])
    with sync_playwright() as play:
        surf = Surf(play, port, sys.argv[2])
        print(json.dumps({"ready": True}), flush=True)
        for line in sys.stdin:
            try:
                out = surf.do(json.loads(line))
            except No as e:
                out = {"no": str(e)}
            except Exception as e:
                print(f"{type(e).__name__}: {str(e)[:200]!r}", file=sys.stderr, flush=True)
                out = {"broken": True}
            print(json.dumps(out), flush=True)
        os._exit(0)


if __name__ == "__main__":
    main()
