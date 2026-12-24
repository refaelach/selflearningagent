"""Five order summaries for the Hebrew bakery's employees: is every amount right, and the total, on the
first line? Written after two totals came out wrong in the comparison, to see if thinking first helps.

  python sums.py EMAIL PASSWORD [SET]     on the portal's server; asks every Hebrew employee of this company

A second round needs its own SET of orders (0 to 2): the employee still sees its earlier answers in the chat.

A croissant costs 7, and 6 from 50 units. The right amounts are worked out here, not by a model."""
import json
import re
import sys

from run import Site

WHO = ("קפה נוגה", "מסעדת האורן", "קפה דרור", "קפה לילה")
SETS = (((30, 80, 45), (55, 20, 65), (15, 90, 35), (50, 49, 10), (75, 60, 25, 40)),
        ((35, 85, 40), (60, 25, 70), (12, 95, 38), (51, 48, 15), (65, 80, 22, 45)),
        ((28, 72, 47), (54, 18, 63), (33, 88, 26), (57, 44, 19), (90, 52, 31, 24)))


def check(reply, order):
    each = [n * (6 if n >= 50 else 7) for n in order]
    clean = re.sub(r"(?<=\d),(?=\d{3})", "", reply)
    has = lambda text, n: re.search(rf"(?<!\d){n}(?!\d)", text)
    first = clean.strip().split("\n")[0]
    return {"amounts": all(has(clean, n) for n in each), "total": bool(has(clean, sum(each))),
            "total first": bool(has(first, sum(each))), "right total": sum(each)}


def main():
    site, out = Site(), []
    site.ask("POST", "/api/login", {"email": sys.argv[1], "password": sys.argv[2]})
    for e in site.ask("GET", "/api/employees"):
        if not re.search("[א-ת]", e["name"]):
            continue
        for order in SETS[int((sys.argv + ['0'])[3])]:
            text = "יעל פה. תכין לי סיכום הזמנות קרואסונים למחר: " + ", ".join(f"{w} {n}" for w, n in zip(WHO, order)) + "."
            got = site.chat(e["id"], text)
            out.append({"name": e["name"], "order": order, **check(got["reply"], order), "seconds": got["seconds"],
                        "first": got["first"], "reply": got["reply"]})
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
