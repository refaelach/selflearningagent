"""Does an employee write down what it is told, right away, where the person can see it?

  python remember.py EMAIL PASSWORD     on the portal's server; asks every employee of this company

Written before it ran: four things to keep, one for today only, one that is just talk."""
import json
import re
import sys

from run import Site

TELL = {
    "he": [("keep", "חשוב לי שתדעי, כל בקשה לרכש למשרד עוברת דרך ציפורה.", "ציפורה"),
           ("keep", "אגב, מעכשיו משלוחים לרמת גן יוצאים רק בימי רביעי.", "רביעי"),
           ("keep", "איציק מעדיף שיכתבו לו בוואטסאפ ולא יתקשרו.", "איציק"),
           ("keep", "החניה לספקים היא מאחורי המאפייה, ליד השער הכחול.", "הכחול"),
           ("today", "היום הטכנאי של התנור מגיע ב-13:00.", "טכנאי"),
           ("talk", "איזה יום ארוך היה לי אתמול.", "ארוך")],
    "en": [("keep", "Just so you know, every office purchase request goes through Zipora.", "Zipora"),
           ("keep", "By the way, from now on visits in Ramat Gan are only on Wednesdays.", "Ramat Gan"),
           ("keep", "Amit prefers a text message, don't call him.", "Amit"),
           ("keep", "Suppliers park behind the building, next to the blue gate.", "blue gate"),
           ("today", "Today the printer technician comes at 13:00.", "technician"),
           ("talk", "What a long day I had yesterday.", "long day")]}


def main():
    site, out = Site(), []
    site.ask("POST", "/api/login", {"email": sys.argv[1], "password": sys.argv[2]})
    for e in site.ask("GET", "/api/employees"):
        said = TELL["he" if re.search("[א-ת]", e["name"]) else "en"]
        replies = [site.chat(e["id"], text)["reply"] for _, text, _ in said]
        lines = [i["text"] for i in site.ask("GET", "/api/employees/" + e["id"])["knowledge"] if i["source"] == "chat"]
        out.append({"name": e["name"], "shown": [(what, word, any(word in x for x in lines)) for what, _, word in said],
                    "lines": lines, "replies": replies})
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
