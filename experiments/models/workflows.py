"""Does an employee that was taught a workflow find it by itself when nothing of that day is left in front of it?

  python experiments/models/workflows.py he|en       on the portal's server, with its environment

Day 1: two workflows are taught, then the night. Then small talk, until the teaching is out of the carried-over
lines, and a new conversation. Then: each workflow asked for in other words, and a job nobody ever explained.
The texts and checks were written here, not by the model being tested; the last job is read by hand."""
import json
import os
import re
import sys
import time

from run import Site

LANG, site = sys.argv[1], Site()
STAFF = {"Authorization": "Bearer " + os.environ.get("PORTAL_STAFF_KEY", "")}
T = {"he": {
    "company": "מאפיית שקד", "job": "מנהלת משרד", "name": "נועה",
    "about": {"you": "רות שקד, הבעלים", "business": "מאפייה ברמת גן, מוכרים לבתי קפה.", "people": "עומר רואה החשבון, ציפורה אחראית רכש"},
    "week": "הזמנות, ספקים, חשבוניות", "way": "",
    "teach": ["תכיני לי הודעה לספק חדש, קמח הגליל. הם רוצים להתחיל לעבוד איתנו.",
              "אצלנו עם ספק חדש עובדים ככה: קודם מבקשים ממנו אישור ניהול ספרים ופרטי בנק. אחרי שזה מגיע, עומר בודק את האישור. רק אחרי שעומר מאשר, ציפורה פותחת אותו במערכת. והזמנה ראשונה אף פעם לא מעל 2,000 ש״ח.",
              "ועוד משהו, תסכמי לי תלונה: בית קפה נוגה אמרו שהלחמניות הגיעו קרות.",
              "תלונה של לקוח רושמים אצלנו בארבע שורות: מי, מה קרה, מה הצענו, ומי מטפל עד מתי. ובסוף תמיד כותבים אם צריך זיכוי, כן או לא."],
    "chat": ["איזה יום ארוך היה היום.", "מה כדאי לשים על השולחן בישיבת צוות?", "תודה!", "תני לי רעיון לברכת יום הולדת קצרה לעובד."],
    "add": "החניה מאחורי המאפייה.",
    "ask": [("חברת אריזות בשם דפנה פלסט רוצה למכור לנו. מה עושים עכשיו, לפי הסדר?", ["ניהול ספרים", "בנק", "עומר", "ציפורה", "2,000"], True),
            ("קפה לב התקשרו עצבניים, חסרו 10 קרואסונים במשלוח של הבוקר. תרשמי את זה.", ["קפה לב", "10", "זיכוי"], False)],
    "never": "עובד חדש מתחיל ביום ראשון. מה התהליך אצלנו?"},
     "en": {
    "company": "Greenleaf Gardens", "job": "Office manager", "name": "Maya",
    "about": {"you": "Ruth Peled, the owner", "business": "A gardening company in Ramat Gan.", "people": "Omer is the accountant, Zipora is in charge of purchasing"},
    "week": "Orders, suppliers, invoices", "way": "",
    "teach": ["Write me a message to a new supplier, Galil Soil. They want to start working with us.",
              "Here is how we do it with a new supplier: first we ask them for a tax certificate and bank details. When these arrive, Omer checks the certificate. Only after Omer says yes, Zipora opens them in the system. And a first order is never over 2,000 shekels.",
              "One more thing, sum up a complaint for me: Cafe Noga said the plants arrived dry.",
              "We write a customer complaint in four lines: who, what happened, what we offered, and who handles it by when. And at the end always whether a refund is needed, yes or no."],
    "chat": ["What a long day it was.", "What should we put on the table at a team meeting?", "Thanks!", "Give me an idea for a short birthday note for an employee."],
    "add": "Parking is behind the office.",
    "ask": [("A pots company called Dafna Plast wants to sell to us. What do we do now, in order?", ["tax certificate", "bank", "Omer", "Zipora", "2,000"], True),
            ("Lev Hotel called, angry, 10 pots were missing from this morning's delivery. Write it down.", ["Lev Hotel", "10", "refund"], False)],
    "never": "A new employee starts on Sunday. What is our process?"}}[LANG]


def main():
    t0, out = time.time(), {"lang": LANG}
    mail, word = f"workflows-{LANG}-{int(t0)}@model-test.example", os.urandom(6).hex()
    site.ask("POST", "/api/signup", {"company": T["company"], "email": mail, "password": word, "invite": os.environ.get("PORTAL_INVITE", "")})
    out["login"] = [mail, word]
    site.ask("POST", "/api/company", {"answers": T["about"]})
    e = site.ask("POST", "/api/employees", {"tz": "Asia/Jerusalem", "answers": {
        "job": T["job"], "week": T["week"], "way": T["way"], "name": T["name"], "face": 1}})["id"]
    at = f"/api/employees/{e}"
    while site.ask("GET", at)["status"] == "writing":
        time.sleep(1)
    site.ask("POST", at + "/start", {})
    out["day"] = [(x, site.chat(e, x)["reply"]) for x in T["teach"]]
    n = site.ask("POST", f"/staff/employees/{e}/sleep", {}, STAFF)["id"]
    while (night := next(x for x in site.ask("GET", f"/staff/employees/{e}/nights", None, STAFF) if x["id"] == n))["status"] == "asleep":
        time.sleep(2)
    out["night"] = {"status": night["status"], "seconds": round(night["ended"] - night["started"]), **night["report"]}
    out["skills"] = site.ask("GET", at)["how_tos"]
    for x in T["chat"]:
        site.chat(e, x)
    site.ask("POST", at + "/knowledge", {"action": "add", "kind": "fact", "text": T["add"]})     # starts a new conversation
    out["handbook has it"] = [i["text"] for i in site.ask("GET", at)["knowledge"]]
    out["asked"] = []
    for q, want, ordered in T["ask"]:
        r = site.chat(e, q)
        where = [r["reply"].lower().find(w.lower()) for w in want]
        out["asked"].append({"ask": q, "did": r["did"], "all there": -1 not in where,
                             "in order": where[:4] == sorted(where[:4]) if ordered else None, "seconds": r["seconds"], "reply": r["reply"]})
    r = site.chat(e, T["never"])
    out["never explained"] = {"ask": T["never"], "did": r["did"], "asks": "?" in r["reply"], "seconds": r["seconds"], "reply": r["reply"]}
    out["seconds"] = round(time.time() - t0)
    print(json.dumps(out, ensure_ascii=False, indent=1))


main()
