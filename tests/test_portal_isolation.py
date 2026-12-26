"""Two customers on one server never meet: numbers, phones, keys, people and pages (signatures: test_portal_signing.py).
Each of these was once possible, or would be after one other mistake."""
import pytest

pytest.importorskip("mcp")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal.app import create
from portal.google import Google
from tests.test_portal import hired, office
from tests.test_portal_outside import answers
from tests.test_portal_whatsapp import MAYA, OMER, at, come, connect  # noqa: F401


def another(o):
    """A second company, its employee, and its page."""
    eid = hired(o)
    account = o.store.employee(eid)["account"]
    web = TestClient(create(o, watch=False))
    web.cookies.set("portal", o.store.log_in(account))
    return eid, account, web


def guests_of(web, eid):
    return [r for r in web.get(f"/api/employees/{eid}").json()["rooms"] if r["id"].startswith("guest:")]


def test_a_number_never_moves_to_another_company(at):
    o, g, a, web = at
    ours, line = o.store.employee(a)["account"], web.app.line
    connect(o, g, web, a)
    answers(o)
    come(o, g, web, OMER, "A question for the first company")
    o.let_go(a)
    b, them, theirs = another(o)
    assert theirs.get(f"/api/employees/{b}").json()["whatsapp"] is None and not o.store.take_line(line, b)
    g.sent.clear()
    come(o, g, web, OMER, "Private, for the first company")
    come(o, g, web, MAYA, "So is this")
    assert not guests_of(theirs, b) and not g.sent
    again = o.hire(ours, o.store.employee(b)["answers"], "Asia/Jerusalem")                    # the next employee of the same company has it
    assert o.store.free_line(ours)["id"] == line and o.store.take_line(line, again) and o.store.line_of(again)["account"] == ours


def test_whoever_looks_for_another_company_is_not_read_here(at):
    o, g, a, web = at
    b, _, theirs = another(o)
    answers(o)
    page = theirs.get(f"/api/employees/{b}").json()["whatsapp"]["text"]                       # both pages show the one free number
    connect(o, g, web, a)
    come(o, g, web, OMER, page)
    assert "code" in g.texts(OMER)[0].lower() or "קוד" in g.texts(OMER)[0]
    g.sent.clear()
    come(o, g, web, OMER, "The secret of the second company")
    assert not guests_of(web, a) and not g.sent
    come(o, g, web, "333@s.whatsapp.net", "Hi Noa, it's me. My code: ABCD2345")                # an old page: the code itself is forgotten
    come(o, g, web, "333@s.whatsapp.net", "Another secret")
    come(o, g, web, "444@s.whatsapp.net", "Hi, are you open today?")                            # a real customer of the first company
    assert [r["id"] for r in guests_of(web, a)] == ["guest:444@s.whatsapp.net"]


def test_the_people_of_another_company_are_out_of_reach(at):
    o, _, a, web = at
    ours = o.store.employee(a)["account"]
    tal = o.store.join(o.store.invite(ours, "Tal", "tal@example.com"), "long enough")
    o.store.private(a, tal, True)
    _, them, theirs = another(o)
    for body in ({"action": "role", "role": "user"}, {"action": "phone", "phone": "+972 50-000-0009"}, {"action": "remove"}):
        theirs.post("/api/people", json={**body, "id": tal})
    assert o.store.shown_from(a)[tal] == -1 and o.store.person(tal)["role"] == "admin" and not o.store.person(tal)["phone"]
    word, _ = o.store.invite(them, "Gil", "gil@example.com"), o.store.invite(ours, "Gil", "gil@example.com")
    o.store.join(_, "long enough")
    assert [i["email"] for i in o.store.invites(them)] == ["gil@example.com"]                  # joining one company says nothing to the other
    with pytest.raises(ValueError):
        o.store.join(word, "long enough")


def test_a_key_opens_only_under_its_owner(at):
    o, _, a, web = at
    b, them, _ = another(o)
    o.store.connect(a, "noa@one.example", ["mail"], o.google._seal({"refresh": "r", "id": "i", "secret": "s", "by": "x"}, a))
    o.store.connect(b, "noa@two.example", ["mail"], o.store.connection(a)["secret"])             # a mistake somewhere: the first company's key at the second
    assert o.google._open(o.store.connection(a)["secret"], a)["refresh"] == "r" and o.google._open(o.store.connection(b)["secret"], b) == {}
    line = o.store.line(web.app.line)
    assert o.whatsapp.secret(line["id"]) and not o.google._open(line["sealed"], "another line")


def test_keys_from_before_get_their_owner_once(tmp_path):
    o = office(tmp_path, key="k" * 32)
    try:
        eid = hired(o)
        old = o.google.box.encrypt(b'{"refresh": "r"}').decode()
        o.store.connect(eid, "noa@one.example", ["mail"], old)
        o.store.set_google_app(o.google.box.encrypt(b'{"id": "app", "secret": "s", "word": ""}').decode())
        assert not o.google._open(old, eid)
        later = Google(o.store, o.settings)
        assert later._open(o.store.connection(eid)["secret"], eid) == {"refresh": "r", "owner": eid} and later.client()["id"] == "app"
        now = o.store.connection(eid)["secret"]
        Google(o.store, o.settings)
        assert o.store.connection(eid)["secret"] == now
    finally:
        o.close()


def test_a_signed_page_is_only_for_the_employee_who_asks(at):
    o, _, a, _ = at
    b, _, _ = another(o)
    o.google.signing.waits["token"] = {"eid": a, "person": "p", "looks": [(1, b"page")]}
    assert o.whatsapp.read(a, "look/token/1.jpg") == b"page"
    with pytest.raises(ValueError):
        o.whatsapp.read(b, "look/token/1.jpg")


def test_a_login_for_a_website_stays_with_its_company(at):
    o, _, a, web = at
    _, _, theirs = another(o)
    o.google.logins.keep(a, "shop.example", "dana", "the password")
    for body in ({"action": "login", "site": "shop.example", "username": "x", "password": "y"}, {"action": "forget", "site": "shop.example"}):
        assert theirs.post(f"/api/employees/{a}/browser", json=body).status_code == 404
    assert theirs.get(f"/api/employees/{a}").status_code == 404
    assert o.google.logins.at(a, "shop.example")["password"] == "the password"
    web.post(f"/api/employees/{a}/browser", json={"action": "forget", "site": "shop.example"})
    assert o.google.logins.all(a) == []
