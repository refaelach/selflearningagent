---
name: office-files
description: "Making a file someone can open, send or print: Excel, CSV, Word, PDF. Use it whenever a person asks for a file, a table to download, a report, a letter, a form, a price list, or says Excel, sheet, Word, doc, PDF or CSV, in any language."
---
# Making office files

A helper on your computer does the design, the right-to-left layout for Hebrew, and the encoding. Write a short
script in /tmp, run it with python3, and save the file in /private, your own folder.

```python
import sys; sys.path.insert(0, "/root/.hermes/skills/office-files/scripts")
from datetime import date
from office import excel, csv, word, pdf

# Excel. The first row is the headings. Numbers are numbers and dates are datetime.date, not text.
# total: the columns to add up at the bottom, with a real formula.
excel("/private/Open invoices.xlsx", {"Invoices": [
    ["Supplier", "Invoice", "Amount", "Due", "Status"],
    ["Medline", "10234", 1850, date(2026, 12, 25), "Paid"]]}, total=["Amount"], money="₪")

csv("/private/Open invoices.csv", rows)          # the same rows; opens right in Excel, also in Hebrew

# Word and PDF take the same text: # and ## headings, - and 1. lists, | tables |, **bold**, empty line = new paragraph.
word("/private/Letter to Medline.docx", text)
pdf("/private/Letter to Medline.pdf", text)
```

## Steps
1. Choose the kind. Excel for numbers and lists, Word for text they will still change, PDF for something finished.
   Asked for ".doc"? Make .docx: every Word opens it.
2. Use only facts you have, and never fill in a missing one. Don't hold the file back for questions either: make it now,
   with a clear blank where the date, the name or the amount goes, and say in one line what to fill in. Ask first only
   when there is nothing to make without the answer.
3. Name the file the way people here would call it, in their language.
4. Run it. The helper prints what is in the file: read that, and check the numbers against the source.
5. In the chat: the name of the file, the one number or line that matters, and what is missing. Not the whole table again.

## Special cases
- A calculated cell is a pair: ("=B2*C2", 370). The second value is the result, so that a phone shows it too.
- To change a file someone gave you, open it with openpyxl or python-docx, change only what they asked for, and save it
  under a new name. The helper is for new files.
- Something the helper can't do, such as a chart or a logo: openpyxl, python-docx and matplotlib are there.
