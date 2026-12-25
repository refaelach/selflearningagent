"""Does an employee just do a job, or does it talk about its skills, its tools and its steps?

  python experiments/models/quiet.py he|en <email>:<password> ...       on the portal's server

Existing made-up companies, one request each, at the same time. Prints everything the person got to see, also what was
written on the way to the answer. The requests and the words to look for were written here, not by the model being tested."""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from run import Site

ASK = {"he": "בואי נעשה אקסל הוצאות והכנסות לעסק שמחשב לבד רווח והפסד", "en": "Let's make an Excel of the business's income and expenses that works out profit and loss by itself"}
INSIDE = re.compile(r"skill|סקיל|מיומנות|\btool\b|\bscript|סקריפט|python|פייתון|office-files|/private|/workspace|/tmp|terminal|טרמינל", re.I)
STEPS = re.compile(r"^(נפתח|אפתח|פותחת|פותח|נבדוק|אבדוק|אטען|let me|i'll (open|check|load|look|start|first)|first,|opening|checking|loading)", re.I | re.M)


def one(lang, login):
    site = Site()
    mail, word = login.split(":")
    site.ask("POST", "/api/login", {"email": mail, "password": word})
    e = next(x for x in site.ask("GET", "/api/employees") if x["status"] == "working")
    way, now, done = [], "", {}
    for raw in site.ask("POST", f"/api/employees/{e['id']}/chat", {"text": ASK[lang]}, stream=True):
        if raw.startswith(b"data: "):
            d = json.loads(raw[6:])
            now += d.get("text", "")
            if "doing" in d and now.strip():
                way, now = way + [now.strip()], ""
            if "done" in d:
                done = d["done"]
                break
    seen = "\n".join([*way, done.get("text", "")])
    return {"who": mail.split("@")[0], "on the way": way, "answer": done.get("text"), "status": done.get("status"), "files": done.get("files"),
            "inside": INSIDE.findall(seen), "steps": [m[0] for m in STEPS.finditer(seen)]}


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as many:
        print(json.dumps(list(many.map(lambda x: one(sys.argv[1], x), sys.argv[2:])), ensure_ascii=False, indent=1))
