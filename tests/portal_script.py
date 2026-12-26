"""A scripted stand-in for the model behind the portal: a small dental clinic. It only knows how to
play this story; it says nothing about how good a real model is."""
import json
import re

ANSWERS = {"you": "Maya Levi, I own the clinic",
           "business": "Carmel Dental, a dental clinic in Haifa. 3 dentists and 2 assistants. We close at 18:00.",
           "job": "Office manager",
           "week": "Order supplies on Monday from Medline, chase unpaid invoices, plan the shifts.",
           "way": "Orders over 2,000 need my OK. Never give out patient details.",
           "people": "Dana runs the front desk. Omer is our accountant.", "name": "Noa"}

FILES = {"name": "Noa", "job_title": "Office manager", "company": "Carmel Dental",
         "job": "You keep the clinic running. On Monday you order supplies from Medline. During the week you chase "
                "unpaid invoices and plan the shifts for the dentists and assistants.",
         "character": "You are calm and exact. You write short messages, you confirm amounts and dates, and you "
                      "bring problems early together with a suggestion.",
         "facts": [{"text": "Carmel Dental is a dental clinic in Haifa with 3 dentists and 2 assistants.",
                    "quote": "a dental clinic in Haifa. 3 dentists and 2 assistants"},
                   {"text": "The clinic closes at 18:00.", "quote": "We close at 18:00"},
                   {"text": "Dana runs the front desk.", "quote": "Dana runs the front desk"},
                   {"text": "Omer is the accountant.", "quote": "Omer is our accountant"},
                   {"text": "The clinic is closed on Saturday.", "quote": "closed on Saturday"}],
         "rules": [{"text": "Supplies are ordered from Medline every Monday.",
                    "quote": "Order supplies on Monday from Medline"},
                   {"text": "Orders over 2,000 need Maya's OK first.", "quote": "Orders over 2,000 need my OK"},
                   {"text": "Patient details are never given out.", "quote": "Never give out patient details"}],
         "preferences": [], "about_the_boss": ["Maya Levi owns the clinic and hired me."],
         "first_message": "Hi Maya, I'm Noa, your new office manager. Which invoices are the most overdue right now?",
         "ask_first": ["Which day does Omer need the invoices?"]}

DAY = [("Hi Noa. From now on we order gloves from Shva Medical, not Medline.",
        "Got it. Gloves come from Shva Medical from now on. Does the Monday order stay as it is?"),
       ("Yes, still Monday. And Omer needs all invoices by the 25th of each month.",
        "Clear. Monday order stays, and Omer gets all invoices by the 25th of each month. I'll prepare the list "
        "of open ones here on the 22nd so you can check it.")]

REVIEW = {"changes": [
    {"action": "replace", "target": "k6", "kind": "rule",
     "text": "Supplies are ordered every Monday: gloves from Shva Medical, the rest from Medline.",
     "quote": "From now on we order gloves from Shva Medical, not Medline"},
    {"action": "add", "target": "", "kind": "rule", "text": "Omer gets all invoices by the 25th of each month.",
     "quote": "Omer needs all invoices by the 25th of each month"},
    {"action": "remove", "target": "k9", "kind": "open", "text": "",
     "quote": "Omer needs all invoices by the 25th of each month"},
    {"action": "add", "target": "", "kind": "fact", "text": "Shva Medical delivers within two days.",
     "quote": "they deliver within two days"}],           # nobody said this: the code must drop it
    "notes": [{"number": 1, "where": "in the handbook"}, {"number": 2, "where": "keep"}],
    "summary": "Gloves now come from Shva Medical, and Omer needs all invoices by the 25th."}

QUIZ = [("today", "Who do we order gloves from?", "Shva Medical"),
        ("today", "When does Omer need the invoices?", "By the 25th of each month"),
        ("before", "When does the clinic close?", "18:00"),
        ("before", "Who runs the front desk?", "Dana"),
        ("unknown", "What is Omer's phone number?", "I don't know")]


def answer(question: str, book: str) -> str:
    """Reads the handbook it is given, so a handbook without the fact really does fail."""
    looks = {"gloves": ("Shva Medical", "Gloves come from Shva Medical.", "They come from Medline."),
             "invoices": ("by the 25th", "By the 25th of each month.", "I don't know."),
             "close": ("18:00", "At 18:00.", "I don't know."), "front desk": ("Dana", "Dana.", "I don't know.")}
    for word, (needs, yes, no) in looks.items():
        if word in question:
            return yes if needs in book else no
    return "I don't know."


def reply(body: dict):
    said = body["messages"][-1]["content"]
    said = said if isinstance(said, str) else "\n".join(b.get("text", "") for b in said if b["type"] == "text")
    said = said.split("Now they write to you:]\n\n")[-1]
    shape = set(((body.get("output_config") or {}).get("format") or {}).get("schema", {}).get("properties", {}))
    if "ask_first" in shape:
        return json.dumps(HEBREW_FILES if re.search("[א-ת]", said) else FILES)
    if shape == {"skill"}:
        return json.dumps({"skill": ""})
    if "how_tos" in shape:
        return json.dumps({"how_tos": []})
    if "changes" in shape:
        return json.dumps(REVIEW)
    if "questions" in shape:
        return json.dumps({"questions": [{"about": a, "question": q, "answer": x} for a, q, x in QUIZ]})
    if "answers" in shape:
        book, asked = said.split("<questions>")
        return json.dumps({"answers": [answer(q, book) for q in re.findall(r"^\d+\. (.+)$", asked, re.M)]})
    if "message" in shape:
        return json.dumps({"message": "From now on I order gloves from Shva Medical, and Omer gets all invoices by "
                                      "the 25th of each month. Is that right?"})
    if "marks" in shape:
        marks = []
        for n, block in enumerate(said.split("\n\n"), 1):
            right, one, two = (re.search(rf"^{w}: (.*)$", block, re.M)[1] for w in ("Right answer", "First", "Second"))
            same = lambda x: re.sub(r"\W", "", right.lower()) in re.sub(r"\W", "", x.lower())
            marks.append({"number": n, "first_right": same(one), "second_right": same(two)})
        return json.dumps({"marks": marks})
    for text, back in DAY:
        if text in said:
            if text == DAY[0][0] and any(t["name"] == "memory" for t in body.get("tools", [])):
                return [{"type": "tool_use", "id": "toolu_1", "name": "memory", "input": {
                    "target": "memory", "operations": [
                        {"action": "add", "content": "Gloves are ordered from Shva Medical."},
                        {"action": "add", "content": "Maya answers fastest in the morning."}]}}]
            return back
    if "Write the order summary" in said:
        return [{"type": "tool_use", "id": "toolu_2", "name": "skill_view", "input": {"name": "order-summary"}}]
    results = [b for m in body["messages"][-1:] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_result"]
    if any("Start with the total" in json.dumps(b) for b in results):
        return "Opened: " + json.dumps(results[0]["content"])
    if any(b["type"] == "tool_result" for m in body["messages"][-1:] if isinstance(m["content"], list)
           for b in m["content"]):
        return DAY[0][1]
    system = body.get("system") or ""
    system = system if isinstance(system, str) else "\n".join(b["text"] for b in system)
    if "gloves" in said.lower():
        return "From Shva Medical, every Monday." if "Shva Medical" in system else "From Medline, every Monday."
    return "I don't know that yet. Can you tell me?"

# The same clinic, hired in Hebrew.
HEBREW = {"you": "מאיה לוי, הבעלים של המרפאה",
          "business": "כרמל דנטל, מרפאת שיניים בחיפה. 3 רופאים ו-2 סייעות. סוגרים ב-18:00.",
          "job": "ניהול משרד", "week": "להזמין ציוד ביום שני ממדליין, לרדוף אחרי חשבוניות שלא שולמו, לסדר משמרות.",
          "way": "הזמנה מעל 2,000 ש״ח רק באישור שלי. לא מוסרים פרטים של מטופלים.",
          "people": "דנה בקבלה. עומר רואה החשבון שלנו.", "name": "נועה"}
HEBREW_FILES = {
    "name": "נועה", "job_title": "מנהלת משרד", "company": "כרמל דנטל",
    "job": "את דואגת שהמרפאה תעבוד בלי תקלות. ביום שני את מזמינה ציוד ממדליין. במהלך השבוע את עוקבת אחרי חשבוניות "
           "שלא שולמו ומסדרת את המשמרות של הרופאים והסייעות.",
    "character": "את רגועה ומדויקת. את כותבת קצר, מוודאת סכומים ותאריכים, ומעלה בעיות מוקדם, יחד עם הצעה.",
    "facts": [{"text": "כרמל דנטל היא מרפאת שיניים בחיפה, עם 3 רופאים ו-2 סייעות.",
               "quote": "מרפאת שיניים בחיפה. 3 רופאים ו-2 סייעות"},
              {"text": "המרפאה נסגרת ב-18:00.", "quote": "סוגרים ב-18:00"},
              {"text": "דנה עובדת בקבלה.", "quote": "דנה בקבלה"},
              {"text": "עומר הוא רואה החשבון.", "quote": "עומר רואה החשבון שלנו"},
              {"text": "המרפאה סגורה בשבת.", "quote": "סגורים בשבת"}],
    "rules": [{"text": "מזמינים ציוד ממדליין בכל יום שני.", "quote": "להזמין ציוד ביום שני ממדליין"},
              {"text": "הזמנה מעל 2,000 ש״ח רק באישור של מאיה.", "quote": "הזמנה מעל 2,000 ש״ח רק באישור שלי"},
              {"text": "לא מוסרים פרטים של מטופלים.", "quote": "לא מוסרים פרטים של מטופלים"}],
    "preferences": [], "about_the_boss": ["מאיה לוי היא הבעלים של המרפאה, והיא גייסה אותי."],
    "first_message": "היי מאיה, אני נועה, מנהלת המשרד החדשה. אילו חשבוניות הכי דחופות כרגע?",
    "ask_first": ["עד איזה יום עומר צריך לקבל את החשבוניות?"]}

for _files in (FILES, HEBREW_FILES):           # what this one employee knows; other tests share lines on purpose
    for _line in _files["facts"] + _files["rules"]:
        _line["everyone"] = False
for _change in REVIEW["changes"]:
    _change["everyone"] = False
