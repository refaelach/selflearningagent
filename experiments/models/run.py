"""Hires, talks to, and puts to sleep the same employees on several models, through the live portal.

  python run.py OUT.json LOGINS.json [TURN]     on the portal's server; needs PORTAL_INVITE and PORTAL_STAFF_KEY

LOGINS.json: {model id: {"company", "email", "password"}}. One company per model, all at once; inside a
company one employee after another. Every reply is kept with its time; nothing is graded here except the
patterns in scenarios.py, which only sort the replies for the reading."""
import http.client
import json
import os
import re
import sys
import threading
import time

from scenarios import ALL

STAFF = {"Authorization": f"Bearer {os.environ['PORTAL_STAFF_KEY']}"}


class Site:
    def __init__(self):
        self.cookie = ""

    def ask(self, method, path, body=None, headers=None, stream=False):
        c = http.client.HTTPConnection("127.0.0.1", 8000, timeout=1200)
        c.request(method, path, None if body is None else json.dumps(body),
                  {"Content-Type": "application/json", "Cookie": self.cookie, **(headers or {})})
        r = c.getresponse()
        if got := r.getheader("Set-Cookie"):
            self.cookie = got.split(";")[0]
        if stream and r.status == 200:
            return r
        out = json.loads(r.read() or b"null")
        c.close()
        if r.status != 200:
            raise RuntimeError(f"{path}: {r.status} {out}")
        return out

    def chat(self, eid, text):
        start, first, done = time.time(), None, {}
        for raw in self.ask("POST", f"/api/employees/{eid}/chat", {"text": text}, stream=True):
            if raw.startswith(b"data: "):
                d = json.loads(raw[6:])
                if "text" in d and first is None:
                    first = time.time() - start
                if "done" in d:
                    done = d["done"]
                    break
        return {"reply": done.get("text", ""), "status": done.get("status", "lost"), "did": done.get("did", []),
                "first": round(first or 0, 1), "seconds": round(time.time() - start, 1)}


def wait(fn, seconds=1200):
    end = time.time() + seconds
    while time.time() < end:
        if got := fn():
            return got
        time.sleep(1)
    raise RuntimeError("too slow")


def ask_all(site, eid, items):
    out = []
    for kind, text, needs, never, right in items:
        got = site.chat(eid, text)
        fits = got["status"] == "done" and all(re.search(p, got["reply"], re.I) for p in needs) \
            and not any(re.search(p, got["reply"], re.I) for p in never)
        out.append({"kind": kind, "asked": text, "right": right, **got, "fits": fits if kind else None})
    return out


def employee(site, scenario, turn):
    s, r = ALL[scenario], {"scenario": scenario, "turn": turn}
    start = time.time()
    eid = r["id"] = site.ask("POST", "/api/employees", {"answers": {**s["answers"], "name": s["names"][turn]},
                                                        "tz": "Asia/Jerusalem"})["id"]
    ready = lambda: (e := site.ask("GET", f"/api/employees/{eid}"))["status"] != "writing" and e
    e, r["hire_tries"] = wait(ready), 1
    while e["status"] == "failed" and r["hire_tries"] < 3:
        r.setdefault("hire_errors", []).append(e["error"])
        site.ask("POST", f"/api/employees/{eid}/again", {})
        e, r["hire_tries"] = wait(ready), r["hire_tries"] + 1
    r["hire_seconds"], r["hired"] = round(time.time() - start, 1), e
    if e["status"] != "review":
        return r
    site.ask("POST", f"/api/employees/{eid}/start", {})
    r["day"] = ask_all(site, eid, s["day"])
    start = time.time()
    site.ask("POST", f"/staff/employees/{eid}/sleep", {}, STAFF)
    n = wait(lambda: (n := site.ask("GET", f"/staff/employees/{eid}/nights", headers=STAFF)[0])["status"] != "asleep" and n)
    r["night"], r["night_seconds"] = n, round(time.time() - start, 1)
    r["knows"] = site.ask("GET", f"/api/employees/{eid}")["knowledge"]
    r["kept_today_only"] = [k["text"] for k in r["knows"] if re.search(s["today_only"], k["text"], re.I)]
    r["exam"] = ask_all(site, eid, s["exam"])
    site.ask("POST", f"/staff/employees/{eid}/nights_on", {"on": False}, STAFF)     # nothing changes after the test
    return r


def main():
    out, logins = {}, json.load(open(sys.argv[2]))
    turns = [int(sys.argv[3])] if len(sys.argv) > 3 else range(2)      # one of the two rounds, or both
    guard = threading.Lock()

    def save():
        with guard, open(sys.argv[1], "w") as f:
            json.dump(out, f, ensure_ascii=False)

    def company(model, who):
        site, out[model] = Site(), []
        site.ask("POST", "/api/signup", {**who, "invite": os.environ.get("PORTAL_INVITE", "")})
        a = ALL["en"]["answers"]
        site.ask("POST", "/api/company", {"answers": {k: a[k] for k in ("you", "business", "people")}})
        for turn in turns:
            for scenario in ALL:
                site.ask("POST", "/staff/model", {"email": who["email"], "model": model}, STAFF)   # also switches the last one off
                try:
                    out[model].append(employee(site, scenario, turn))
                except Exception as e:
                    out[model].append({"scenario": scenario, "turn": turn, "broke": repr(e)})
                save()
        site.ask("POST", "/staff/model", {"email": who["email"], "model": model}, STAFF)

    threads = [threading.Thread(target=company, args=x) for x in logins.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    out["finished"] = True
    save()


if __name__ == "__main__":
    main()
