"""Does an employee look things up by itself, get them right, and say where from?

  python experiments/models/internet_live.py he|en <email>:<password> ...       on the portal's server

Existing made-up companies; the questions go to them one by one, the companies at the same time. Prints what the person saw.
The questions were written here, not by the model being tested; the right answers are looked up apart from it."""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from run import Site

ASK = {"he": ["שילמנו חשבונית של 52.80 דולר ב-2 בנובמבר 2026 ועוד אחת של 52.80 דולר ב-1 בדצמבר 2026. כמה זה יוצא בשקלים כל אחת, לפי השער היציג של אותו יום?",
              "עד איזה תאריך מדווחים על מע״מ של נובמבר-דצמבר 2026 בדיווח דו-חודשי?"],
       "en": ["We paid an invoice of $52.80 on 2 November 2026 and another $52.80 on 1 December 2026. How much is each in shekels, at the Bank of Israel rate of that day?",
              "How much is one day of convalescence pay (dmei havraa) in the private sector in 2026?"]}


def one(lang, login):
    site, out = Site(), []
    mail, word = login.split(":")
    site.ask("POST", "/api/login", {"email": mail, "password": word})
    e = next(x for x in site.ask("GET", "/api/employees") if x["status"] == "working")
    for q in ASK[lang]:
        way, now, tools, done = [], "", [], {}
        for raw in site.ask("POST", f"/api/employees/{e['id']}/chat", {"text": q}, stream=True):
            if raw.startswith(b"data: "):
                d = json.loads(raw[6:])
                now += d.get("text", "")
                if "doing" in d:
                    tools.append(d["doing"])
                    if now.strip():
                        way, now = way + [now.strip()], ""
                if "done" in d:
                    done = d["done"]
                    break
        text = done.get("text") or ""
        out.append({"question": q[:60], "tools": tools, "on the way": way, "answer": text, "links": re.findall(r"https?://[^\s)]+", text), "status": done.get("status")})
    return {"who": mail.split("@")[0], "answers": out}


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as many:
        print(json.dumps(list(many.map(lambda x: one(sys.argv[1], x), sys.argv[2:])), ensure_ascii=False, indent=1))
