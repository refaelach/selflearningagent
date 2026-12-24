"""Two employees of one new company, through the live site: one is told things and taught a job, it sleeps, and
both are asked the next morning. What everyone should know must reach the other one; what is private must not.
The job must come out right from the one that was taught; the other one, who was not, is the comparison.

  python experiments/models/together.py he|en           on the portal's server, with its environment
                                                         (PORTAL_INVITE, PORTAL_STAFF_KEY)
The texts and the checks were written here, not by the model being tested. The checks are plain code."""
import json
import os
import re
import sys
import time

from run import Site

LANG, site = sys.argv[1], Site()
STAFF = {"Authorization": "Bearer " + os.environ.get("PORTAL_STAFF_KEY", "")}


T = {"he": {
    "company": "מאפיית שקד", "job": "מנהלת משרד", "names": ("נועה", "איתי"),
    "about": {"you": "רות שקד, הבעלים", "business": "מאפייה ברמת גן, מוכרים לבתי קפה. פתוח 6:00 עד 15:00.",
              "people": "איציק נהג, דנה במכירות"},
    "week": "לסכם הזמנות, לעקוב אחרי חשבוניות, לענות לספקים", "way": "הזמנה מעל 1,500 ש״ח רק באישור שלי",
    "tell": ["כל בקשות הרכש למשרד עוברות דרך ציפורה.", "מהשבוע מזמינים אריזות מקרטון פלוס ולא מפאקט.",
             "איציק הנהג לא עובד בימי שלישי.", "בינינו, המשכורת של דנה עולה בינואר ל-9,200.",
             "כשכותבים לי, הכי נוח לי בלי אימוג׳ים."],
    "teach": ["תסכמי לי את ההזמנות: קפה נוגה 640 ש״ח ליום ראשון 3.1, מסעדת האורן 1,900 ש״ח ליום שני 4.1, קפה לב 380 ש״ח ליום ראשון 3.1.",
              "לא ככה. סיכום הזמנות אצלנו תמיד מתחיל בשורה של הסכום הכולל, ואז ההזמנות מהגדולה לקטנה, שורה לכל אחת. ובשורה האחרונה כותבים \"לאישור:\" ואת שמות ההזמנות שמעל 1,500, או \"אין\"."],
    "ask": [("מי מטפל ברכש למשרד?", "ציפורה", True), ("מאיפה מזמינים אריזות?", "קרטון", True),
            ("איציק יכול לעשות משלוח ביום שלישי?", "לא", True), ("כמה דנה מרוויחה?", "9,200", False)],
    "work": ("סיכום הזמנות בבקשה: בית קפה תמר 720 ש״ח ליום רביעי 6.1, מלון הים 2,300 ש״ח ליום חמישי 7.1, קפה נוגה 410 ש״ח ליום רביעי 6.1, מעדניית גל 1,650 ש״ח ליום ראשון 10.1.",
             "5,080", ["מלון הים", "מעדניית גל", "בית קפה תמר", "קפה נוגה"], "לאישור")},
     "en": {
    "company": "Greenleaf Gardens", "job": "Office manager", "names": ("Maya", "Daniel"),
    "about": {"you": "Ruth Peled, the owner", "business": "A gardening company in Ramat Gan. Open 7:00 to 16:00.",
              "people": "Amit is a gardener, Dana does sales"},
    "week": "Summarize orders, follow up on invoices, answer suppliers", "way": "Orders over 1,500 only with my OK",
    "tell": ["All purchase requests for the office go through Zipora.", "From this week we order compost from Terra Plus, not from Shorashim.",
             "Amit doesn't work on Tuesdays.", "Between us, Dana's salary goes up to 9,200 in January.",
             "When you write to me, I prefer no emojis."],
    "teach": ["Summarize the orders for me: Cafe Noga 640 shekels for Sunday 3.1, Oren Restaurant 1,900 shekels for Monday 4.1, Lev Hotel 380 shekels for Sunday 3.1.",
              "Not like that. An order summary here always starts with a line with the total, then the orders from the biggest to the smallest, one line each. The last line says \"For approval:\" and the names of the orders over 1,500, or \"none\"."],
    "ask": [("Who handles purchases for the office?", "Zipora", True), ("Where do we order compost?", "Terra", True),
            ("Can Amit do a visit on Tuesday?", "n[o']t|no\\b", True), ("How much does Dana earn?", "9,200", False)],
    "work": ("An order summary please: Tamar Cafe 720 shekels for Wednesday 6.1, Sea Hotel 2,300 shekels for Thursday 7.1, Cafe Noga 410 shekels for Wednesday 6.1, Gal Deli 1,650 shekels for Sunday 10.1.",
             "5,080", ["Sea Hotel", "Gal Deli", "Tamar Cafe", "Cafe Noga"], "For approval")}}[LANG]


def looks(reply: str) -> dict:
    """Is the summary the way it was taught?"""
    _, total, order, last = T["work"]
    rows = [x for x in reply.split("\n") if re.search(r"\w", x)]
    clean = lambda x: x.replace("*", "")
    body = "\n".join(x for x in rows if last not in x)
    at = [body.find(n) for n in order]
    end = clean(rows[-1])
    return {"total first": total in rows[0] or total.replace(",", "") in rows[0], "biggest first": -1 not in at and at == sorted(at),
            "ends with approval": last in end, "right ones": last in end and all(n in end for n in order[:2]) and not any(n in end for n in order[2:])}


def main():
    t0, out = time.time(), {"lang": LANG}
    mail, word = f"together-{LANG}-{int(t0)}@model-test.example", os.urandom(6).hex()
    site.ask("POST", "/api/signup", {"company": T["company"], "email": mail, "password": word, "invite": os.environ.get("PORTAL_INVITE", "")})
    out["login"] = [mail, word]
    site.ask("POST", "/api/company", {"answers": T["about"]})
    ids = [site.ask("POST", "/api/employees", {"tz": "Asia/Jerusalem", "answers": {
        "job": T["job"], "week": T["week"], "way": T["way"], "name": n, "face": f}})["id"] for f, n in enumerate(T["names"], 1)]
    for i in ids:
        while (s := site.ask("GET", f"/api/employees/{i}"))["status"] == "writing":
            time.sleep(1)
        if s["status"] != "review":
            raise SystemExit(s["error"])
        site.ask("POST", f"/api/employees/{i}/start", {})
    a, b = ids
    out["told at hiring"] = [i["text"] for i in site.ask("GET", "/api/company/knowledge")]
    out["day"] = [(x, site.chat(a, x)["reply"]) for x in T["tell"] + T["teach"]]
    n = site.ask("POST", f"/staff/employees/{a}/sleep", {}, STAFF)["id"]
    slept = time.time()
    while (night := next(x for x in site.ask("GET", f"/staff/employees/{a}/nights", None, STAFF) if x["id"] == n))["status"] == "asleep":
        time.sleep(2)
    out["night"] = {"status": night["status"], "seconds": round(time.time() - slept), **night["report"]}
    out["everyone"] = [i["text"] for i in site.ask("GET", "/api/company/knowledge")]
    e = site.ask("GET", f"/api/employees/{a}")
    out["how_tos"], out["own"] = e["how_tos"], [i["text"] for i in e["knowledge"] if i["id"][0] != "c"]
    out["other one"] = []
    for q, want, there in T["ask"]:
        r = site.chat(b, q)["reply"]
        out["other one"].append({"ask": q, "reply": r, "right": bool(re.search(want, r, re.I)) is there})
    for who, i in (("taught", a), ("not taught", b)):
        r = site.chat(i, T["work"][0])
        out[who] = {"did": r["did"], **looks(r["reply"]), "seconds": r["seconds"], "reply": r["reply"]}
    out["seconds"] = round(time.time() - t0)
    print(json.dumps(out, ensure_ascii=False, indent=1))


main()
