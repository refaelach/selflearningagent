"""The company's books through the gate: what is looked up freely, what waits for a yes, and that what was shown is what is sent."""
import json
import re
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal import books
from portal.app import create
from portal.google import Alone
from tests.fake_ifreelance import EMAIL, KEY, FakeBooks
from tests.test_portal import hired, office, until
from tests.test_portal_google import Person

JPG = b"\xff\xd8\xff\xe0 a photo"


@pytest.fixture
def fake():
    return FakeBooks()


@pytest.fixture
def o(tmp_path, fake, monkeypatch):
    o = office(tmp_path, key="k" * 32, computer="an-image")
    o.google.books.send = fake
    monkeypatch.setattr(books.Books, "today", lambda self, e: date(2026, 12, 26))
    yield o
    o.close()


@pytest.fixture
def eid(o):
    eid = hired(o)
    o.books(o.store.employee(eid)["account"], EMAIL, KEY)
    until(lambda: "# The company's books" in (o.building.desk(eid).home / "SOUL.md").read_text())
    return eid


def use(o, eid, name, /, **args):
    return o.google.books.use(eid, name, args)


INVOICE = {"kind": "invoice", "customer": "רמי לוי", "lines": [{"item": "3608", "description": "Consulting in December", "quantity": 2}]}


def test_connecting_once_for_everyone_and_the_key_never_comes_out(o, fake):
    eid, account = hired(o), None
    account = o.store.employee(eid)["account"]
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(account))
        one = f"/api/employees/{eid}"
        assert c.get(one).json()["books"] == {"status": "", "email": "", "powers": {}}
        put = lambda **b: c.post(one + "/books", json=b)
        assert put(action="connect", email=EMAIL, key="wrong-key-1").json()["error"] == "iFreelance didn't accept this. Check the email and the key."
        assert put(action="connect", email="maya", key=KEY).status_code == 400 == put(action="connect", email=EMAIL, key="").status_code
        fake.down = True
        assert "can't be reached" in put(action="connect", email=EMAIL, key=KEY).json()["error"]
        fake.down = False
        assert not o.google.books.on(account) and put(action="allow", power="bill", how="always").status_code == 400
        assert put(action="connect", email=EMAIL, key=KEY).status_code == 200
        assert c.get(one).json()["books"] == {"status": "on", "email": EMAIL, "powers": {"bill": "ask", "expense": "ask", "post": "ask"}}
        desk = o.building.desk(eid).home
        until(lambda: "books" in json.loads((desk / "config.yaml").read_text())["mcp_servers"] and "in iFreelance: invoices" in (desk / "work/AGENTS.md").read_text())
        assert put(action="allow", power="bill", how="always").status_code == 200 and c.get(one).json()["books"]["powers"]["bill"] == "always"
        assert put(action="allow", power="send", how="always").status_code == 400                 # not a matter of the books
        second = o.store.hire(account, {})
        assert o.store.employee(second)["books"] == "on"                                            # whoever comes later has it too
        other = hired(o)                                                                            # another company
        assert o.store.employee(other)["books"] is None and use(o, other, "unpaid_invoices") == (books.GONE, True)
        assert c.post(f"/api/employees/{other}/books", json={"action": "disconnect"}).status_code == 404
        c.post("/api/join", json={"word": c.post("/api/people", json={"action": "invite", "name": "Yossi", "email": "yossi@example.com", "role": "user"}).json()["word"], "password": "long enough"})
        assert put(action="disconnect").status_code == 403 and "books" not in c.get(one).json()     # who works there but doesn't manage
        c.cookies.clear()
        c.cookies.set("portal", o.store.log_in(account))
        assert KEY not in c.get(one).text + c.get("/api/me").text + "".join(p.read_text(errors="ignore") for p in desk.rglob("*") if p.is_file())
        assert KEY.encode() not in b"".join(f.read_bytes() for f in o.settings.data.glob("portal.db*"))
        assert put(action="disconnect").status_code == 200 and c.get(one).json()["books"]["status"] == ""
        assert use(o, eid, "unpaid_invoices") == (books.GONE, True)
        until(lambda: "books" not in json.loads((desk / "config.yaml").read_text())["mcp_servers"])




def test_looking_things_up(o, eid, fake):
    text, bad = use(o, eid, "unpaid_invoices")
    assert not bad and text.startswith(books.THEIRS)
    assert "2 open invoices, together 1,770.00 ₪" in text and '160 · 01-10-2026 (86 days) · רמי לוי בע"מ · 1,180.00 ₪' in text and "- Dana Cohen: 590.00 ₪" in text
    assert "3 documents from 2026-09-25 to 2026-12-26" in use(o, eid, "find_documents")[0]
    text, _ = use(o, eid, "find_documents", kind="invoice", customer="dana cohen", from_date="2026-11-01")
    assert "2 documents" in text and "together 690.00 ₪" in text and "160" not in text
    text, bad = use(o, eid, "find_documents", customer="dana")
    assert bad and "202 Dana Cohen; 203 Dana Levi" in text                                         # never guesses between two
    assert '"total": "1180.00"' in use(o, eid, "read_document", kind="invoice", number="160")[0]
    assert use(o, eid, "read_document", kind="invoice", number="999")[1] and use(o, eid, "read_document", kind="nothing", number="1")[1]
    assert "301 Medline" in use(o, eid, "find_account", kind="supplier", name="med")[0]
    assert "3608 Consulting · 500.00 ₪ · VAT 18%" in use(o, eid, "list_items")[0]
    text, _ = use(o, eid, "report", kind="vat", year=2026, from_month=11, to_month=12)
    assert '"total": "1170"' in text and "https://new.ifreelance.co.il/files/vat.pdf" in text and "secret" not in text and "Nothing was sent to the Tax Authority" in text
    assert '"to": "2026-02-28"' in use(o, eid, "report", kind="summary", year=2026, from_month=2)[0]
    assert use(o, eid, "report", kind="pcn874", year=2026, from_month=1, to_month=2)[1] and "pcn874.txt" in use(o, eid, "report", kind="pcn874", year=2026, from_month=1)[0]
    assert "printdoc.php?sentdoc=77" in use(o, eid, "document_link", kind="invoice", number="160")[0] and fake.sent[-1]["NoSend"] == "1"
    assert not o.store.asks(eid)                                                                    # nobody was asked anything


def test_an_invoice_waits_and_what_was_shown_is_what_is_sent(o, eid, fake):
    p = Person(o, eid, False, True)
    assert use(o, eid, "issue_document", **INVOICE) == (books.NO, True) and not fake.did("NewDoc")
    text, bad = use(o, eid, "issue_document", **INVOICE, due="2027-01-25", remarks="Thanks")
    assert not bad and "invoice number 203, 1,180.00 ₪" in text and "allocation" not in text
    card = p.seen[1]["what"]
    assert card["power"] == "bill" and card["tool"] == "issue_document" and card["text"] == "Consulting in December\n2 × 500 = 1,000.00 ₪"
    assert dict(card["lines"]) == {"kind": "doc_invoice", "customer": 'רמי לוי בע"מ', "net": "1,000.00 ₪", "vat": "180.00 ₪", "total": "1,180.00 ₪", "date": "2026-12-26", "due": "2027-01-25", "remarks": "Thanks"}
    b, = fake.did("NewDoc")
    assert {f: b[f] for f in ("Type", "DocStatus", "Account", "SubTotal", "NoVat", "Vat", "Total", "IssueDate", "DueDate", "Vatnum")} == {
        "Type": "5", "DocStatus": "0", "Account": "201", "SubTotal": "1000.00", "NoVat": "0", "Vat": "180.00", "Total": "1180.00", "IssueDate": "2026-12-26", "DueDate": "2027-01-25", "Vatnum": "512345678"}
    assert b["Items"] == [{"CatNum": "3608", "Qty": "2", "Price": "500", "Currency": "NIS", "Description": "Consulting in December"}]


def test_the_sums(o, eid, fake):
    o.store.allow(eid, "bill", "always")
    lines = [{"item": "consulting", "description": "a", "quantity": 1, "price": 100}, {"item": "3609", "description": "b", "quantity": 3}]
    use(o, eid, "issue_document", kind="quote", customer="201", lines=lines, prices_with_vat=True)
    b = fake.did("NewDoc")[-1]
    assert (b["SubTotal"], b["NoVat"], b["Vat"], b["Total"]) == ("84.75", "240.00", "15.25", "340.00")
    text, _ = use(o, eid, "issue_document", kind="invoice", customer="201", lines=[{"item": "3608", "description": "a", "quantity": 1.5, "price": 3333.33}, {"item": "3608", "description": "c", "quantity": 1, "price": 1}])
    b = fake.did("NewDoc")[-1]
    assert (b["SubTotal"], b["Vat"], b["Total"]) == ("5001.00", "900.18", "5901.18") and "מספר הקצאה" in text           # above 5,000
    text, _ = use(o, eid, "issue_document", kind="invoice_receipt", customer="201", lines=lines[:1], payment={"how": "transfer", "reference": "778", "bank": "10"})
    b = fake.did("NewDoc")[-1]
    assert b["DocStatus"] == "1" and b["Payment"] == [{"Type": "4", "Bank": "10", "Branch": "", "Account": "", "ChequeNum": "778", "ChequeDate": "2026-12-26", "Sum": "118.00"}]
    assert not o.store.asks(eid)                                                                    # allowed for good


def test_what_is_wrong_never_gets_as_far_as_a_card(o, eid, fake):
    one = {"description": "a", "quantity": 1}
    for change, says in (({"customer": "Nobody"}, "find_account"), ({"customer": "dana"}, "More than one"), ({"lines": []}, "1 to 50"), ({"lines": [one]}, "3608 Consulting; 3609 Export"),
                         ({"lines": [{**one, "item": "3608", "quantity": -1}]}, "more than 0"), ({"lines": [{**one, "item": "3608", "price": "lots"}]}, "not a number"), ({"date": "tomorrow"}, "not a date"),
                         ({"date": "2025-01-01"}, "before the last invoice"), ({"payment": {"how": "cash"}}, "issue_receipt"), ({"kind": "credit_invoice"}, "kind is one of"), ({"kind": "invoice_receipt"}, "how it was paid"),
                         ({"discount": 5}, "Unknown: discount"), ({"customer": 'רמי לוי בע"מ', "new": True}, "in the books already")):
        text, bad = use(o, eid, "issue_document", **{**INVOICE, **change})
        assert bad and says in text, (change, text)
    assert use(o, eid, "issue_document", kind="invoice")[0].startswith("Missing: customer, lines")
    fake.items[0]["Vatp"] = ""
    assert "how much VAT" in use(o, eid, "issue_document", **INVOICE)[0]
    assert not fake.did("NewDoc") and not o.store.asks(eid) and use(o, eid, "GetClearings") == ("There is no such tool.", True)


def test_a_new_customer_comes_with_the_same_yes(o, eid, fake):
    p = Person(o, eid, True, True)
    new = {**INVOICE, "customer": "Tal Studio", "new": True, "vat_number": "515", "email": "tal@studio.example"}
    text, bad = use(o, eid, "issue_document", **new)
    assert not bad and fake.did("NewAccount")[0]["Name"] == "Tal Studio" and fake.did("NewDoc")[0]["Account"] == fake.accounts[-1]["Num"]
    assert {"added": "yes", "vatNumber": "515", "email": "tal@studio.example"}.items() <= dict(p.seen[0]["what"]["lines"]).items()
    fake.fails["NewDoc"] = "No more documents in this plan"
    text, bad = use(o, eid, "issue_document", **{**new, "customer": "Gil Studio"})
    assert bad and "NOT done: No more documents" in text and "added to the books already" in text


def test_a_draft_asks_nobody(o, eid, fake):
    text, bad = use(o, eid, "issue_document", **INVOICE, draft=True)
    assert not bad and "NOT issued" in text and fake.did("NewDoc")[0]["DocStatus"] == "2" and not o.store.asks(eid)
    assert "1 drafts" in use(o, eid, "find_documents", drafts=True)[0]


def test_a_receipt_closes_the_invoice_only_when_all_of_it_was_paid(o, eid, fake):
    p = Person(o, eid, True, True)
    pay = {"customer": "201", "payment": {"how": "transfer"}, "invoice": "160"}
    assert "more than invoice 160" in use(o, eid, "issue_receipt", **pay, amount=2000)[0]
    assert "not for" in use(o, eid, "issue_receipt", **{**pay, "customer": "202"}, amount=5)[0] and "not open" in use(o, eid, "issue_receipt", **{**pay, "customer": "202", "invoice": "162"}, amount=100)[0]
    text, bad = use(o, eid, "issue_receipt", **pay, amount=500)
    assert not bad and "marked as paid" not in text and not fake.did("SetToPaid") and ["closes", "no"] in p.seen[0]["what"]["lines"]
    text, bad = use(o, eid, "issue_receipt", **pay, amount=1180)
    assert "receipt number 72, 1,180.00 ₪" in text and "Invoice 160 is marked as paid" in text and fake.did("SetToPaid")[0]["DocNum"] == "160"
    assert fake.receipts[1]["Sum"] == "1180.00" == fake.receipts[1]["Payment"][0]["Sum"] and ["closes", "yes"] in p.seen[1]["what"]["lines"]


def test_an_expense_with_its_photo_and_never_twice(o, eid, fake):
    o.folders.own(o.store.employee(eid)).add("bill.jpg", JPG)
    bill = {"supplier": "medline", "date": "2026-12-20", "number": "8841", "total": 1180, "vat": 180, "details": "Gloves", "photo": "/private/bill.jpg"}
    for change, says in (({"vat": 1180}, "don't fit"), ({"vat": 400}, "don't fit"), ({"date": "2027-01-01"}, "not come yet"), ({"photo": "/private/none.jpg"}, "photo was not found"), ({"supplier": "Nobody"}, "find_account")):
        text, bad = use(o, eid, "record_expense", **{**bill, **change})
        assert bad and says in text, (change, text)
    p = Person(o, eid, True, True)
    text, bad = use(o, eid, "record_expense", **bill, allocation_number="123456789")
    assert not bad and "1,180.00 ₪, transaction 5001. The photo is with it." in text and ["photo", "bill.jpg"] in p.seen[0]["what"]["lines"]
    b, = fake.did("NewOutcome")
    assert (b["Supplier"], b["Sum"], b["Vat"], b["Total"], b["RepDate"]) == ("301", "1000.00", "180.00", "1180.00", "2026-12-20") and "מספר הקצאה 123456789" in b["Details"]
    assert fake.pictures["5001"].startswith("data:image/jpeg;base64,")
    text, bad = use(o, eid, "record_expense", **bill)
    assert bad and "in the books already" in text and len(fake.outcomes) == 1
    fake.fails["imgupload"] = "too large"
    text, bad = use(o, eid, "record_expense", **{**bill, "number": "8842"})
    assert not bad and "photo did not get there" in text and "don't record it again" in text


def test_sending_one_to_a_customer(o, eid, fake):
    p = Person(o, eid, True)
    assert "no email address" in use(o, eid, "send_document", kind="invoice", number="161")[0]
    assert use(o, eid, "send_document", kind="invoice", number="160", message="Hi, here it is")[0] == "Sent to rami@customer.example."
    assert fake.sent[0]["Email"] == "rami@customer.example" and fake.sent[0]["NoSend"] == "0" and p.seen[0]["what"]["text"] == "Hi, here it is"


def test_when_nothing_comes_back_it_says_so_and_never_tries_twice(o, eid, fake):
    o.store.allow(eid, "bill", "always")
    fake.fails["NewDoc"] = TimeoutError("slow")
    assert use(o, eid, "issue_document", **INVOICE) == (books.UNKNOWN, True) and len(fake.did("NewDoc")) == 1
    fake.fails["GetAccounts"] = TimeoutError("slow")
    assert use(o, eid, "issue_document", **INVOICE) == (books.DOWN, True)
    fake.word = "the hour is over"                                                                  # a new connection, by itself
    assert not use(o, eid, "issue_document", **INVOICE)[1] and len(fake.did("NewDoc")) == 2 and len(fake.did("ConnectAPI")) == 2
    fake.word, fake.accept = "over", "another-key"
    assert use(o, eid, "unpaid_invoices") == (books.GONE, True) and o.store.employee(eid)["books"] == "ended"


def test_nobody_in_the_chat(o, eid, fake):
    o.store.allow(eid, "bill", "always")
    mail, job = Alone([{"from": "x@y.example", "threadId": "1"}], True), Alone(asked=True)
    o.google.alone(eid, mail)
    n = len(fake.seen)
    assert use(o, eid, "unpaid_invoices") == (books.CLOSED, True) == use(o, eid, "issue_document", **INVOICE) and len(fake.seen) == n       # a stranger's email opens nothing
    o.google.alone(eid, job)
    assert "2 open invoices" in use(o, eid, "unpaid_invoices")[0]
    text, bad = use(o, eid, "send_document", kind="invoice", number="160")
    assert not bad and "NOT done yet" in text and not fake.sent
    (what, call), = job.prepared
    n = o.store.ask(eid, o.store.say(eid, "employee", "Look"), what, call)
    fake.docs[0]["Total"] = "9"                                                                     # what changed since then changes nothing
    assert o.decide(eid, n, True)["status"] == "yes" and fake.sent[0]["Email"] == "rami@customer.example"


def test_in_a_group_always_does_not_count(o, eid, fake):
    o.store.allow(eid, "bill", "always")
    p = Person(o, eid, False)
    o.google.overheard(eid, True)
    assert use(o, eid, "issue_document", **INVOICE) == (books.NO, True) and len(p.seen) == 1 and not fake.did("NewDoc")


def test_the_way_there(monkeypatch):
    """Over a real connection: JSON goes out, and the key follows nobody who sends us elsewhere."""
    seen = []

    class There(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(302 if self.path == "/away" else 200)
            if self.path == "/away":
                self.send_header("Location", "/caught")
            self.end_headers()
            self.wfile.write('{"Connect": "שלום"}'.encode())

        do_GET = do_POST
        log_message = lambda *a: None
    s = HTTPServer(("127.0.0.1", 0), There)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    at = f"http://127.0.0.1:{s.server_port}"
    assert json.loads(books.post(at + "/api", {"ConnectAPI": {"Name": "שם"}})) == {"Connect": "שלום"} and seen == [("/api", {"ConnectAPI": {"Name": "שם"}})]
    with pytest.raises(Exception, match="302"):
        books.post(at + "/away", {})
    assert [p for p, _ in seen] == ["/api", "/away"]
    s.shutdown()


def test_what_iFreelance_can_do_and_an_employee_can_not():
    code = Path(books.__file__).read_text(encoding="utf-8")
    asked = set(re.findall(r'"(\w+)", (?:True|\w+=)|ask\([^,]+, "(\w+)"', code))
    asked = {a or b for a, b in asked}
    for never in ("GetClearings", "GetClearingSettings", "UpdateClearing", "UserList", "UpdateUser", "pwchange", "resetPwd", "Backup", "Restore", "DelBackup", "RegisterNew", "DocSettings", "setAccountDetails",
                  "UpdateItem", "SelectComp", "DeleteDraft", "UpdateTransaction", "CompanyDetails"):
        assert never not in code, never
    assert {"NewDoc", "NewReceipt", "NewOutcome", "NewAccount", "SendDoc", "imgupload", "SetToPaid"} <= asked
