"""Is a workflow that is taught again, in other words, put into the skill there is, and another job into its own?

  python experiments/models/same_skill.py MAIL PASSWORD       on the portal's server, with its environment

For the company that workflows.py he left behind: its employee has a skill for new suppliers. The texts and checks
were written here, not by the model being tested."""
import json
import os
import sys
import time

from run import Site

site, STAFF = Site(), {"Authorization": "Bearer " + os.environ.get("PORTAL_STAFF_KEY", "")}
TEACH = ["ככה אנחנו קולטים ספק: לפני הכול מתקשרים לשני לקוחות שלו ושואלים איך הוא. משם ממשיכים כרגיל, ובסוף ציפורה שולחת לו מייל עם שעות הפריקה שלנו.",
         "וכשעובד מבקש חופש, אצלנו עושים ככה: בודקים מי עוד בחופש באותם ימים, שואלים את רות, ורק אחרי שהיא מאשרת רושמים ביומן ועונים לעובד."]


def main():
    site.ask("POST", "/api/login", {"email": sys.argv[1], "password": sys.argv[2]})
    e = site.ask("GET", "/api/employees")
    e = (e["employees"] if isinstance(e, dict) else e)[0]["id"]
    at = f"/api/employees/{e}"
    short = lambda: [{f: s.get(f) for f in ("id", "title", "steps", "special_cases", "source", "made")} for s in site.ask("GET", at)["how_tos"]]
    out = {"before": short()}
    for x in TEACH:
        site.chat(e, x)
    n = site.ask("POST", f"/staff/employees/{e}/sleep", {}, STAFF)["id"]
    while (night := next(x for x in site.ask("GET", f"/staff/employees/{e}/nights", None, STAFF) if x["id"] == n))["status"] == "asleep":
        time.sleep(2)
    out["night"] = [night["status"], round(night["ended"] - night["started"]), [{f: h.get(f) for f in ("title", "status", "why")} for h in night["report"].get("how_tos", [])]]
    print(json.dumps({**out, "after": short()}, ensure_ascii=False, indent=1))


main()
