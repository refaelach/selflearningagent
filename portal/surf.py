"""Runs inside the browser's own container (portal/browser.py starts it, one for each conversation): opens pages, says what is on them with a number on
everything that can be pressed or filled in, and presses and fills in. One JSON line in, one out. It holds nothing of ours, and its only way out is the door."""
import base64
import json
import os
import re
import socket
import sys
import threading

from playwright.sync_api import Error, TimeoutError as Late, sync_playwright

LARGE = 25_000_000
SEARCH = re.compile(r"search|query|find|filter|keyword|\bq\b|חיפוש|חפש|סינון", re.I)
PRIVATE = re.compile(r"\S@\S+\.\w|\d{8,}")
# What binds or can't be undone is asked for, also when nothing was filled in.
GRAVE = re.compile(r"\b(pay|buy|purchase|order now|place (the |your )?order|check ?out|subscribe|book now|reserve|confirm (order|booking|purchase)|donate|delete|close account|sign|i agree|accept offer)\b"
                   r"|לתשלום|תשלום|לשלם|קנ[הו]|רכיש|להזמין|הזמנה|הזמן|הירשם|להירשם|למחוק|מחיק|תרומ|לחתום|אני מסכי", re.I)
LEAVE = re.compile(r"unsubscribe|opt.?out|הסר|ביטול הרשמה|להסיר", re.I)
KEYS = {"Enter", "Escape", "Tab", "PageDown", "PageUp", "ArrowDown", "ArrowUp", "Backspace"}

SEE = r"""(from) => {
  const out = [], skip = {SCRIPT:1, STYLE:1, NOSCRIPT:1, TEMPLATE:1, HEAD:1, IFRAME:1, OBJECT:1}, line = /^(P|DIV|LI|TR|H[1-6]|SECTION|ARTICLE|TABLE|DT|DD|UL|OL|FORM|FIELDSET|HEADER|FOOTER|NAV|MAIN|LABEL|BR)$/;
  const does = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[role=option],[role=combobox],[role=textbox],[contenteditable=""],[contenteditable=true],[onclick]';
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
}"""
ABOUT = r"""el => { const t = s => (s || '').replace(/\s+/g, ' ').trim(), type = (el.type || '').toLowerCase(), tag = el.tagName;
  const label = el => el.labels && [...el.labels].map(l => { const c = l.cloneNode(true); c.querySelectorAll('select,textarea,input,button,script,style').forEach(x => x.remove()); return c.textContent; }).join(' ');
  const near = t([el.getAttribute('aria-label'), label(el), el.placeholder, el.title, /^(INPUT|SELECT|TEXTAREA)$/.test(tag) ? (/^(submit|button)$/.test(type) ? el.value : '') : el.innerText].filter(Boolean)[0]).slice(0, 120);
  return { type, tag, name: near || t(el.name), ids: [el.name, el.id, el.getAttribute('role'), near, type].join(' '), fill: el.autocomplete || '', href: tag === 'A' ? el.getAttribute('href') || '' : '',
    form: el.form ? t(el.form.innerText).slice(0, 300) : '' }; }"""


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


class No(Exception):
    """Carries the sentence for the employee."""


class Surf:
    def __init__(self, play, port: int, language: str):
        browser = play.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],         # the container is the sandbox
                                       proxy={"server": f"http://127.0.0.1:{port}", "bypass": "<-loopback>"})
        self.context = browser.new_context(locale=language, viewport={"width": 1280, "height": 900}, accept_downloads=True)
        self.context.set_default_timeout(8000)
        self.context.on("page", self.new)
        self.where, self.filled, self.picked, self.notes, self.files, self.asked = {}, {}, set(), [], [], None
        self.page = self.context.new_page()

    def new(self, page) -> None:
        self.page = page
        page.on("dialog", self.dialog)
        page.on("download", self.files.append)
        page.on("framenavigated", lambda f: self.filled.clear() if f == page.main_frame else None)
        page.on("close", lambda _: self.back_to())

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

    def open(self, url: str) -> None:
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Late:
            self.notes.append("The page is slow: this is what is there so far.")
        except Error as e:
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

    def thing(self, step: dict):
        n = step.get("on")
        if n not in self.where:
            raise No(f"There is no number {n} on the page.")
        el = self.where[n].locator(f'[data-n="{n}"]').first
        if not el.count():
            raise No(f"Number {n} is no longer on the page: it changed. Look at it again.")
        return el

    def binds(self, what: dict, submits: bool) -> bool:
        """Would this send what was filled in, or commit to something?"""
        if not submits or LEAVE.search(what["name"]) and all(k in self.picked or re.fullmatch(r"\S+@\S+", v) for k, v in self.filled.items()):          # off a mailing list
            return False
        return bool(self.filled or GRAVE.search(what["name"]))

    def step(self, step: dict, yes: bool) -> None:
        do = step.get("do")
        if do == "back":
            self.page.go_back(wait_until="domcontentloaded")
        elif do == "scroll":
            self.page.mouse.wheel(0, 2500)
            self.page.wait_for_timeout(700)
        elif do == "wait":
            self.page.wait_for_timeout(4000)
        elif do == "press":
            if step.get("text") not in KEYS:
                raise No(f"These keys can be pressed: {', '.join(sorted(KEYS))}.")
            if step["text"] == "Enter":
                self.ask({"name": "Enter"}, True, yes)
            self.page.keyboard.press(step["text"])
        elif do in ("click", "type", "choose", "check", "uncheck", "file"):
            el = self.thing(step)
            what = el.evaluate(ABOUT)
            if do == "click":
                # A link to another page sends nothing that was filled in; a link that only the page's own program answers may.
                self.ask(what, not (what["href"] and not what["href"].startswith(("#", "javascript:"))) and not what["type"] in ("checkbox", "radio") and what["tag"] != "SUMMARY", yes)
                el.click()
            elif do == "file":
                f = {"name": step["name"], "mimeType": step["kind"], "buffer": base64.b64decode(step["data"])}
                if what["type"] == "file":
                    el.set_input_files(f)
                else:
                    with self.page.expect_file_chooser() as c:
                        el.click()
                    c.value.set_files(f)
                self.filled[what["name"] or "file"] = step["name"]
            elif do == "type":
                if what["type"] == "password" or what["fill"].startswith("cc-") or re.search(r"card.?(number|num|no)\b|cvv|cvc|מספר כרטיס|אשראי", what["ids"], re.I):
                    raise No("Passwords and card numbers are never typed by you. The person does this part themselves.")
                text = str(step.get("text") or "")
                el.fill(text)
                if text and (not SEARCH.search(what["ids"]) or PRIVATE.search(text)):
                    self.filled[what["name"] or "field"] = text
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
            raise No("do is one of: click, type, choose, check, uncheck, file, press, scroll, back, wait.")

    def ask(self, what: dict, submits: bool, yes: bool) -> None:
        """yes: the person said so, to what was on the card. When the page is another one by now, they are asked again."""
        about = {"site": re.sub(r"^https?://(www\.)?|/.*$", "", self.page.url)[:100], "button": what["name"][:120], "fields": dict(self.filled)}
        if self.binds(what, submits) and not (yes is True or yes == about):
            self.asked = about
            raise StopIteration

    def steps(self, steps: list, begin: int, yes) -> dict:
        """-> {"stopped": which step waits for a yes, "about": what for} or {"no": what went wrong, "at": where}, or nothing"""
        for n, s in enumerate(steps[begin:], begin):
            try:
                self.step(s, yes if yes is True or n == begin else None)
            except StopIteration:
                return {"stopped": n, "about": self.asked}
            except No as e:
                return {"no": str(e), "at": n}
            except Error as e:
                print(f"step {s.get('do')}: {str(e)[:150]!r}", file=sys.stderr, flush=True)
                return {"no": f"This did not work: {'it took too long, or something covers it' if isinstance(e, Late) else 'the page did not take it'}.", "at": n}
            if s["do"] in ("click", "press", "back"):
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
        out = {}
        if job["do"] == "open":
            self.open(job["url"])
        elif job["do"] == "steps":
            out = self.steps(job["steps"], job.get("begin", 0), job.get("yes"))
        if job.get("picture"):
            out["picture"] = base64.b64encode(self.page.screenshot(type="jpeg", quality=70)).decode()
        if "stopped" not in out:
            out["view"] = self.view()
        return {**out, "files": self.got(), "notes": list(self.notes)}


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
