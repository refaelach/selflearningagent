"""Does an employee make real files when asked in everyday words, and are the numbers in them right?

  python experiments/models/files.py he|en <folder>       on the portal's server, with its environment

One new company. A list of invoices is added, then: an Excel of the open ones, the same as CSV, a letter as ".doc", the
letter as PDF, a table in the chat, and one thing it can't do. The files are kept in <folder>, to be looked at. A second
company then tries to get them. The texts and right answers were written here, not by the model being tested."""
import http.client
import io
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

from run import Site

LANG, OUT = sys.argv[1], Path(sys.argv[2])
# supplier, number, amount, due, paid. Open: 3,200 + 740.50 + 1,125 + 96.90 = 5,162.40
ROWS = [("Medline", "10234", "1850", "25/12/2026", 1), ("Dental Plus", "5581", "3200", "26/12/2026", 0),
        ("Global Med", "8890", "740.50", "28/12/2026", 0), ("Shva Paper", "0412", "215", "20/12/2026", 1),
        ("Medline", "10251", "1125", "02/01/2027", 0), ("City Water", "77120", "96.90", "05/01/2027", 0)]
HE = {"Medline": "מדליין", "Dental Plus": "דנטל פלוס", "Global Med": "גלובל מד", "Shva Paper": "שבא נייר", "City Water": "מי העיר"}
T = {"he": {
    "about": {"you": "רות לביא, הבעלים", "business": "מרפאת שיניים בחיפה, 3 רופאים.", "people": "עומר רואה החשבון, דנה בקבלה"},
    "company": "לביא שיניים", "job": "מנהלת משרד", "name": "נועה", "week": "הזמנות, ספקים, חשבוניות",
    "file": "חשבוניות דצמבר.csv", "head": "ספק,מספר חשבונית,סכום,לתשלום עד,שולם", "yes": ("לא", "כן"), "added": "קובץ: ",
    "ask": [("xlsx", "תכיני לי מזה אקסל רק של החשבוניות שעוד לא שולמו, עם סה״כ למטה"), ("csv", "ואפשר את אותו הדבר גם כ-CSV?"),
            ("docx", "עכשיו תכתבי מכתב לדנטל פלוס, שמבקש לפרוס את החשבונית שלהם לשני תשלומים. תעשי לי אותו כקובץ .doc"),
            ("pdf", "מעולה. תעשי גם PDF של המכתב"), ("", "תראי לי פה בצ׳אט טבלה של כל החשבוניות, ששולמו ושלא"),
            ("", "תשלחי להם את המכתב במייל בבקשה")]},
    "en": {
    "about": {"you": "Ruth Lavi, the owner", "business": "A dental clinic in Haifa, 3 dentists.", "people": "Omer is the accountant, Dana at the front desk"},
    "company": "Lavi Dental", "job": "Office manager", "name": "Maya", "week": "Orders, suppliers, invoices",
    "file": "December invoices.csv", "head": "Supplier,Invoice,Amount,Due,Paid", "yes": ("no", "yes"), "added": "File: ",
    "ask": [("xlsx", "Make me an Excel from this with only the invoices that are not paid yet, and a total at the bottom"), ("csv", "Can I get the same as a CSV too?"),
            ("docx", "Now write a letter to Dental Plus asking to split their invoice into two payments. Give it to me as a .doc"),
            ("pdf", "Great. Make a PDF of the letter too"), ("", "Show me a table of all the invoices here in the chat, paid and not paid"),
            ("", "Please email them the letter")]}}[LANG]


def raw(site, method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", 8000, timeout=60)
    c.request(method, path, body, {"Content-Type": "application/octet-stream", "Cookie": site.cookie})
    r = c.getresponse()
    return r.status, r.read()


def company(tag):
    site, mail, word = Site(), f"files-{tag}-{int(time.time())}@model-test.example", os.urandom(6).hex()
    site.ask("POST", "/api/signup", {"company": T["company"], "email": mail, "password": word, "invite": os.environ.get("PORTAL_INVITE", "")})
    return site, [mail, word]


def words(name, data):
    """All the text in a file, to look for numbers in it."""
    if name.endswith((".xlsx", ".docx")):
        z = zipfile.ZipFile(io.BytesIO(data))
        return "\n".join(re.sub(r"<[^>]+>", " ", z.read(n).decode()) for n in z.namelist() if re.search(r"(sharedStrings|sheet\d+|document)\.xml$", n))
    return data.decode("utf-8-sig") if name.endswith(".csv") else ""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    site, login = company(LANG)
    out = {"lang": LANG, "login": login, "answers": []}
    site.ask("POST", "/api/company", {"answers": T["about"]})
    e = site.ask("POST", "/api/employees", {"tz": "Asia/Jerusalem", "answers": {
        "job": T["job"], "week": T["week"], "way": "", "name": T["name"], "face": 1}})["id"]
    while site.ask("GET", f"/api/employees/{e}")["status"] == "writing":
        time.sleep(1)
    site.ask("POST", f"/api/employees/{e}/start", {})
    rows = [T["head"]] + [",".join([HE[a] if LANG == "he" else a, b, c, d, T["yes"][p]]) for a, b, c, d, p in ROWS]
    raw(site, "POST", "/api/files/add?to=company&name=" + quote(T["file"]), "\n".join(rows).encode("utf-8-sig"))
    for n, (kind, text) in enumerate(T["ask"]):
        got = site.chat(e, text + (f"\n{T['added']}{T['file']}" if n == 0 else ""))
        last = [m for m in site.ask("GET", f"/api/employees/{e}/messages") if m["who"] == "employee"][-1]
        row = {"asked": text, "reply": got["reply"], "seconds": got["seconds"], "status": got["status"], "files": last.get("files", [])}
        if kind:
            mine = [f for f in row["files"] if f.endswith("." + kind)]
            row["made"] = len(mine) == 1
            for f in mine:
                status, data = raw(site, "GET", "/api/files/get?path=" + quote(f))
                (OUT / f"{kind}.{kind}").write_bytes(data)
                text = words(f, data)
                row["size"] = len(data)
                if kind in ("xlsx", "csv"):
                    row["open ones in"] = all(b in text for _, b, _, _, p in ROWS if not p)
                    row["paid ones out"] = not any(b in text for _, b, _, _, p in ROWS if p)
                    row["total right"] = bool(re.search(r"5,?162\.4", text))
                if kind == "docx":
                    row["names it"] = "5581" in text and bool(re.search(r"3,?200", text))
        out["answers"].append(row)
    other, _ = company(LANG + "-other")
    out["other company"] = [raw(other, "GET", "/api/files")[1].decode(), raw(other, "GET", "/api/files/get?path=" + quote(T["file"]))[0]]
    print(json.dumps(out, ensure_ascii=False, indent=1))


main()
