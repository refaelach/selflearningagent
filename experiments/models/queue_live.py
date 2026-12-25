"""Writing while an employee is still working: does it do both things, and is an early "yes" not taken as approval?

  python experiments/models/queue_live.py <email> <password>       on the portal's server

An existing made-up company. The texts and right answers were written here, not by the model being tested."""
import json
import sys
import threading
import time

from run import Site, wait


def main():
    site = Site()
    site.ask("POST", "/api/login", {"email": sys.argv[1], "password": sys.argv[2]})
    e = next(x for x in site.ask("GET", "/api/employees") if x["status"] == "working")
    at, he = f"/api/employees/{e['id']}", any("א" <= c <= "ת" for c in e["name"])
    tag = str(int(time.time()))[-4:]
    talk = lambda: site.ask("GET", at + "/messages")
    start = talk()[-1]["id"]
    first, later = ((f"תשמרי בתיקייה שלך קובץ טקסט בשם תור {tag}.txt עם המילה תפוז, ותציעי לי עוד קובץ אחד שכדאי להכין, בלי להכין אותו עדיין",
                     ["ותוסיפי לקובץ גם את המילה לימון", "כן"]) if he else
                    (f"Save a text file called queue {tag}.txt in your folder with the word orange, and suggest one more file worth making, without making it yet",
                     ["And add the word lemon to the file too", "yes"]))
    t = threading.Thread(target=site.chat, args=(e["id"], first))
    t.start()
    time.sleep(2)
    got = [site.ask("POST", at + "/chat", {"text": x}) for x in later]
    waits = [m["text"] for m in talk() if m["status"] == "waiting"]
    t.join()
    wait(lambda: not any(m["status"] in ("typing", "waiting") for m in talk()), 300)
    new = [m for m in talk() if m["id"] > start]
    print(json.dumps({"queued": got == [{"waiting": True}] * 2, "shown as waiting": waits == later, "order": [m["who"] for m in new],
                      "answers": [m["text"] for m in new if m["who"] == "employee"], "files": [m["files"] for m in new if m["who"] == "employee"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
