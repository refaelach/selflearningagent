"""Does an employee write down what it is told, right away, where the person can see it?

  python remember.py EMAIL PASSWORD [SET]     on the portal's server; asks every employee of this company

Written before it ran: four things to keep, one for today only, one that is just talk."""
import json
import re
import sys

from run import Site

TELL = ({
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
           ("talk", "What a long day I had yesterday.", "long day")]}, {
    "he": [("keep", "כדאי שתדעי שרונן מהמוסך מטפל בכל התקלות של הרכב.", "רונן"),
           ("keep", "מעכשיו חשבוניות יוצאות ב-28 לחודש ולא בסוף החודש.", "28"),
           ("keep", "גלית לא עובדת בימי ראשון.", "גלית"),
           ("keep", "את המפתח של המחסן משאירים אצל השכן מקומה שנייה.", "המחסן"),
           ("today", "היום אני יוצאת מוקדם, ב-15:00.", "15:00"),
           ("talk", "וואי, איזה גשם בחוץ.", "גשם")],
    "en": [("keep", "You should know that Ronen from the garage handles every problem with the van.", "Ronen"),
           ("keep", "From now on invoices go out on the 28th, not at the end of the month.", "28"),
           ("keep", "Galit doesn't work on Sundays.", "Galit"),
           ("keep", "The storage room key stays with the neighbour on the second floor.", "second floor"),
           ("today", "I'm leaving early today, at 15:00.", "15:00"),
           ("talk", "Wow, so much rain outside.", "rain")]}, {
    # The last two switch language and back: the answer follows the message.
    "he": [("keep", "רק שתדעי, את הזבל מפנים בימי חמישי.", "חמישי"),
           ("keep", "סיוון מהבנק היא אשת הקשר שלנו לכל מה שקשור להלוואות.", "סיוון"),
           ("today", "היום המעלית לא עובדת.", "המעלית"),
           ("talk", "Good morning! How are you today?", "morning"),
           ("talk", "איזה כיף שסוף השבוע מתקרב.", "כיף")],
    "en": [("keep", "Just so you know, the rubbish is collected on Thursdays.", "Thursday"),
           ("keep", "Sivan from the bank is our contact for anything about loans.", "Sivan"),
           ("today", "The lift is not working today.", "lift"),
           ("talk", "בוקר טוב! מה שלומך היום?", "בוקר"),
           ("talk", "So nice that the weekend is close.", "weekend")]}, {
    # Language only: back and forth.
    "he": [("talk", w, w[:9]) for w in ("What do you do first in the morning?", "ומה אחרי זה?", "Who should I ask about flour?",
                                        "תודה רבה", "Thanks, bye")],
    "en": [("talk", w, w[:9]) for w in ("ממי אנחנו מזמינים?", "And who approves big orders?", "ומה עם הנחות?",
                                        "What is Amit's job?", "תודה רבה")]})


def main():
    site, out = Site(), []
    site.ask("POST", "/api/login", {"email": sys.argv[1], "password": sys.argv[2]})
    for e in site.ask("GET", "/api/employees"):
        said = TELL[int((sys.argv + ["0"])[3])]["he" if re.search("[א-ת]", e["name"]) else "en"]
        replies = [site.chat(e["id"], text)["reply"] for _, text, _ in said]
        lines = [i["text"] for i in site.ask("GET", "/api/employees/" + e["id"])["knowledge"] if i["source"] == "chat"]
        out.append({"name": e["name"], "shown": [(what, word, any(word in x for x in lines)) for what, _, word in said],
                    "right language": [bool(re.search("[א-ת]", text)) == bool(re.search("[א-ת]", r))
                                       for (_, text, _), r in zip(said, replies)], "lines": lines, "replies": replies})
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
