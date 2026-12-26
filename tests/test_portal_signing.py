"""Signing a PDF: whose signature, whose yes, and that what was seen is what is kept. The PDF part itself (portal/pen.py) runs
with PDF_PYTHON, a Python that has what is on the employee's computer (pypdf, weasyprint, pillow, numpy); without it that test is skipped."""
import base64
import hashlib
import json
import os
import queue
import struct
import subprocess
import threading
import zlib

import pytest

pytest.importorskip("mcp")
pytest.importorskip("cryptography")
from starlette.testclient import TestClient

from portal import signing
from portal.app import create
from portal.google import Alone
from portal.signing import STAMP
from tests.test_portal import hired, office, until
from tests.test_portal_google import Person

PDF, DONE = b"%PDF-1.7 a contract", b"%PDF-1.7 a contract, signed"
MARKS = [{"page": 2, "what": "signature", "x": 60, "y": 80, "width": 20}, {"page": 2, "what": "date", "x": 20, "y": 80}]
JOB = {"file": "/private/lease.pdf", "about": "Lease with Medline, 12 months, 4,800 a month.", "marks": MARKS}


def png(w=300, h=100):
    part = lambda kind, d: struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d))
    rows = b"".join(b"\0" + b"".join(b"\x14\x21\x3d" + (b"\xff" if 40 < x < w - 40 and abs(y - h / 2) < 6 else b"\0") for x in range(w)) for y in range(h))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")


@pytest.fixture
def o(tmp_path):
    o = office(tmp_path, key="k" * 32, computer="an-image")
    o.jobs = []

    def pen(job):
        o.jobs.append(job)
        if job["do"] == "places":
            return {"pages": 3, "scans": [3], "looked": 3, "places": [{"page": 2, "what": "line", "near": "Signature:", "x": 60.0, "y": 80.0, "width": 20.0}]}
        return {"pdf": base64.b64encode(DONE).decode(), "of": 3, "signed": [2], "looks": [{"page": 2, "jpg": base64.b64encode(b"\xff\xd8 page 2").decode()}]}
    o.google.signing.pen = pen
    yield o
    o.close()


@pytest.fixture
def eid(o):
    eid = hired(o)
    e = o.store.employee(eid)
    o.folders.own(e).add("lease.pdf", PDF)
    o.where[eid] = (e["account"], e["account"])            # in the boss's own chat
    return eid


def use(o, eid, name="sign_document", **args):
    return o.google.signing.use(eid, name, {**(JOB if name == "sign_document" else {"file": JOB["file"]}), **args})


def test_a_signature_is_seen_by_its_owner_alone(o, eid):
    boss = o.store.employee(eid)["account"]
    yoni = o.store.join(o.store.invite(boss, "Yoni", "yoni@example.com"), "long enough")
    app = create(o, watch=False)
    with TestClient(app) as one, TestClient(app) as two, TestClient(app) as nobody:
        one.cookies.set("portal", o.store.log_in(boss))
        two.cookies.set("portal", o.store.log_in(yoni))
        put = lambda c, data, what="mine": c.post(f"/api/signature?what={what}", content=data, headers={"content-type": "application/octet-stream"})
        assert one.get("/api/signature").status_code == 404 and one.get(f"/api/employees/{eid}").json()["signing"] == {"mine": 0, "stamp": 0, "done": []}
        assert put(nobody, png()).status_code == 401 and put(one, b"<svg/>").status_code == 400 == put(one, png(5, 5)).status_code
        assert put(one, b"\x89PNG" + b"x" * 1_000_001).status_code == 413
        assert put(one, png()).status_code == 200 == put(one, png(200, 120), "stamp").status_code
        assert one.get("/api/signature").content == png() and one.get("/api/signature").headers["content-type"] == "image/png"
        assert two.get("/api/signature").status_code == 404                        # another manager has a signature of their own
        assert two.get("/api/signature?what=stamp").content == png(200, 120)       # the stamp is the company's
        assert two.get(f"/api/employees/{eid}").json()["signing"]["mine"] == 0 < one.get(f"/api/employees/{eid}").json()["signing"]["mine"]
        assert base64.b64encode(png())[:40].decode() not in o.store.signature(boss)          # locked in the database
        assert one.request("DELETE", "/api/signature", json={}).status_code == 200 and not o.google.signing.picture(boss)


def test_what_was_seen_is_what_is_kept(o, eid):
    boss = o.store.employee(eid)["account"]
    text, bad = use(o, eid, "signing_places")
    assert not bad and "Page 2, x 60.0, y 80.0, width 20.0 (line): Signature:" in text and "Page 3: a scan" in text
    assert use(o, eid) == (signing.NO_PICTURE["signature"].format(link=""), True)          # nobody there to draw it
    o.google.signing.keep(boss, png())
    assert use(o, eid, marks=[*MARKS, {"page": 2, "what": "stamp", "x": 1, "y": 50}]) == (signing.NO_PICTURE["stamp"], True)
    seen = {}

    p = Person(o, eid, True)
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(boss))
        ask = o.google.decide

        def decide(eid_, n, yes):                                # the person looks at the page before pressing
            what = o.store.asked(eid, n)["what"]
            seen["page"] = c.get(f"/api/employees/{eid}/look?id={what['look']['id']}&page=2")
            seen["other"] = c.get(f"/api/employees/{eid}/look?id={what['look']['id']}&page=1").status_code
            seen["on whatsapp"] = o.whatsapp.read(eid, f"look/{what['look']['id']}/2.jpg")
            seen["what"], seen["files"] = what, [f["path"] for f in o.folders.own(o.store.employee(eid)).list()]
            return ask(eid_, n, yes)
        o.google.decide = decide
        text, bad = use(o, eid)
        assert not bad and "/private/lease - signed.pdf" in text
        assert seen["page"].content == b"\xff\xd8 page 2" == seen["on whatsapp"] and seen["page"].headers["content-type"] == "image/jpeg" and seen["other"] == 400
        what = seen["what"]
        assert what["text"] == JOB["about"] and ["file", "lease.pdf"] in what["lines"] and ["pages", "2 / 3"] in what["lines"] and what["path"] == f"@{eid}/lease.pdf" and what["look"]["at"] == 80
        assert "power" not in what and seen["files"] == ["lease.pdf"]               # there is no "always", and nothing is kept before the yes
        assert c.get(f"/api/employees/{eid}/look?id={what['look']['id']}&page=2").status_code == 400      # the picture goes with the question
        done = c.get(f"/api/employees/{eid}").json()["signing"]["done"]
        assert [d["file"] for d in done] == ["lease - signed.pdf"]
        own = o.folders.own(o.store.employee(eid))
        assert own.open("lease - signed.pdf").read() == DONE and own.open("lease.pdf").read() == PDF
        row = o.store._one("select * from signed")
        assert row["person"] == boss and row["was"] == hashlib.sha256(PDF).hexdigest() and row["became"] == hashlib.sha256(DONE).hexdigest()
        job = o.jobs[-1]
        assert base64.b64decode(job["pictures"]["signature"]) == png() and job["marks"][1]["what"] == "text" and str(row["at"]) and job["marks"][1]["text"][-4:].isdigit()
        assert len(p.seen) == 1


def test_no_means_nothing_is_kept_and_every_document_is_asked_about(o, eid):
    boss = o.store.employee(eid)["account"]
    o.google.signing.keep(boss, png())
    p = Person(o, eid, False, True, True)
    assert use(o, eid) == (signing.NO, True) and not o.google.signing.waits
    assert not use(o, eid)[1] and not use(o, eid)[1] and len(p.seen) == 3
    assert sorted(f["path"] for f in o.folders.own(o.store.employee(eid)).list()) == ["lease - signed (2).pdf", "lease - signed.pdf", "lease.pdf"]
    o.google.talking(eid)
    assert use(o, eid) == (signing.LATE, True)                    # nobody there


def test_only_for_whom_the_employee_talks_with(o, eid):
    boss = o.store.employee(eid)["account"]
    yoni = o.store.join(o.store.invite(boss, "Yoni", "yoni@example.com"), "long enough")
    o.google.signing.keep(boss, png())
    p = Person(o, eid, False)
    o.where[eid] = (yoni, yoni)                                      # another manager: not with the boss's signature
    assert use(o, eid) == (signing.NOT_NOW, True) and p.seen.pop()["what"]["tool"] == "add_signature"
    o.where[eid] = ("group:1@g.us", boss)
    assert use(o, eid) == (signing.NOT_HERE, True)
    o.where[eid] = (boss, boss)
    for work in (Alone([{"from": "x"}]), Alone(asked=True)):          # an email, or a plan at night
        o.google.later[eid] = work
        assert use(o, eid) == (signing.NOT_HERE, True)
    assert not o.jobs and not p.seen


def test_a_missing_signature_is_asked_for_in_the_chat(o, eid):
    boss = o.store.employee(eid)["account"]
    parts, seen = queue.Queue(), []
    o.google.talking(eid, 1, parts)

    def person():
        first = parts.get(timeout=10)["ask"]
        seen.append(first["what"])
        o.google.signing.keep(boss + "x", png())                     # somebody else's: not what is waited for
        assert o.store.asked(eid, first["id"])["status"] == "open"
        o.google.signing.keep(boss, png())                             # drawn on the card, or on the page
        assert parts.get(timeout=10)["ask"]["status"] == "yes"
        second = parts.get(timeout=10)["ask"]
        seen.append(second["what"])
        o.google.decide(eid, second["id"], True)
    t = threading.Thread(target=person, daemon=True)
    t.start()
    text, bad = use(o, eid)
    t.join(10)
    assert not bad and "/private/lease - signed.pdf" in text and [w["tool"] for w in seen] == ["add_signature", "sign_document"]
    assert o.google.signing.wanted == {boss: set()}


def test_two_companies_never_meet(o, eid):
    boss = o.store.employee(eid)["account"]
    other = hired(o, "other@example.com")
    them = o.store.employee(other)["account"]
    assert them != boss
    o.google.signing.keep(boss, png(300, 100))
    o.google.signing.keep(boss + STAMP, png(200, 120))
    o.folders.own(o.store.employee(other)).add("lease.pdf", PDF)
    stamped = [*MARKS, {"page": 2, "what": "stamp", "x": 1, "y": 50}]
    o.where[other] = (them, them)
    assert use(o, other) == (signing.NO_PICTURE["signature"].format(link=""), True) and use(o, other, marks=stamped)[0] == signing.NO_PICTURE["stamp"] and not o.jobs
    o.where[other] = (boss, boss)                                     # even if a mistake put the other company's boss in this chat
    p = Person(o, other, True)
    assert use(o, other) == (signing.STRANGER, True) and not o.jobs and not p.seen
    o.store.keep_signature(them, o.store.signature(boss))               # or their picture in this one's row
    o.where[other] = (them, them)
    assert o.google.signing.picture(them) == b"" and o.google.signing.picture(boss)
    with TestClient(create(o, watch=False)) as c:
        c.cookies.set("portal", o.store.log_in(them))
        assert c.get("/api/signature").status_code == 404 == c.get("/api/signature?what=stamp").status_code
        assert c.get(f"/api/employees/{eid}/look?id=x&page=1").status_code == 404 == c.get(f"/api/employees/{eid}").status_code
        c.request("DELETE", "/api/signature?what=stamp", json={})
        assert o.google.signing.picture(boss + STAMP) == png(200, 120)
        o.google.signing.keep(them, png(310, 90))
        p = Person(o, other, True)
        assert not use(o, other)[1] and base64.b64decode(o.jobs[-1]["pictures"]["signature"]) == png(310, 90)
        assert {r["account"] for r in o.store._all("select account from signed")} == {them}


def test_what_makes_no_sense_is_refused(o, eid):
    boss = o.store.employee(eid)["account"]
    o.google.signing.keep(boss, png())
    o.folders.own(o.store.employee(eid)).add("lease.docx", b"PK a word file")
    for args, why in (({"file": "/private/lease.docx"}, "Only a PDF"), ({"file": "/private/../portal.db"}, "no longer there"), ({"marks": []}, "what goes where"),
                      ({"marks": [{**MARKS[0], "x": 140}]}, "percent"), ({"marks": [{**MARKS[0], "what": "picture"}]}, "one of"), ({"marks": MARKS[1:]}, "no signature or stamp"),
                      ({"marks": [MARKS[0], {"page": 1, "what": "text", "x": 1, "y": 1}]}, "needs what to write"), ({"marks": [{"page": "one", "what": "signature", "x": 1, "y": 1}]}, "in numbers")):
        with pytest.raises(ValueError, match=why):
            use(o, eid, **args)
    assert use(o, eid, about=" ")[1] and not o.jobs
    o.google.signing.pen = lambda job: {"no": "It is locked."}
    assert use(o, eid) == ("It is locked.", True) == use(o, eid, "signing_places")


def test_every_employee_has_it_and_knows_how(o, eid, tmp_path):
    home = o.building.desk(eid).home
    config, soul = json.loads((home / "config.yaml").read_text()), (home / "SOUL.md").read_text()
    assert config["mcp_servers"]["signing"]["headers"]["Counter"] == "signing" and "signing" in config["platform_toolsets"]["api_server"]
    assert "# Signing documents" in soul and "You can't collect the signature of anybody else" in soul
    plain = office(tmp_path / "plain")
    try:
        other = hired(plain)
        assert "signing" not in (plain.building.desk(other).home / "config.yaml").read_text()
    finally:
        plain.close()


def test_the_picture_goes_before_the_question_on_whatsapp(o, eid):
    boss = o.store.employee(eid)["account"]
    sent = []
    o.store.go = lambda *a, **kw: sent.append((a[3], kw))
    a = {"id": 7, "what": {"tool": "sign_document", "lines": [["file", "lease.pdf"], ["pages", "2 / 3"], ["stamped", "yes"]], "text": JOB["about"], "look": {"id": "tok_en-1", "pages": [2], "at": 80}}}
    o.whatsapp.question(o.store.employee(eid), a, {"line": "l", "chat": "c", "person": boss})
    assert sent[0] == ("", {"file": "look/tok_en-1/2.jpg"}) and sent[1][1]["ask"] == 7
    o.whatsapp.question(o.store.employee(eid), {"id": 8, "what": {"tool": "add_signature", "lines": [["file", "lease.pdf"]], "link": "https://x.example/#/e/1/tools/signing"}}, {"line": "l", "chat": "c", "person": boss})
    assert "https://x.example/#/e/1/tools/signing" in sent[2][0] and "lease.pdf" in sent[2][0] and "ask" not in sent[2][1]             # "yes" is no signature
    assert "Sign this document?" in sent[1][0] and "Company stamp: Yes" in sent[1][0] and "always" not in sent[1][0].lower()


# ---- the locked computer ----

@pytest.mark.skipif(not os.environ.get("PDF_PYTHON"), reason="PDF_PYTHON is not set")
def test_the_pen_on_real_documents():
    python = os.environ["PDF_PYTHON"]
    run = lambda code, inp="": subprocess.run([python, "-I", "-c", code], input=inp, capture_output=True, text=True, check=True).stdout
    make = """
import base64, io, json
from weasyprint import HTML
from pypdf import PdfReader, PdfWriter
one = lambda body: HTML(string='<meta charset=utf-8>' + body).write_pdf()
def turned(b, d):
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(b)))
    for p in w.pages: p.rotate(360 - d); p.transfer_rotation_to_content(); p.rotate(d)
    o = io.BytesIO(); w.write(o); return o.getvalue()
def closed(b):
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(b))); w.encrypt('secret'); o = io.BytesIO(); w.write(o); return o.getvalue()
en = one('<p>Between Carmel Dental and Medline.</p><p style="margin-top:80pt">Signature: ____________________ &nbsp; Date: ______________</p>')
he = one('<body dir=rtl><p>שם: ______________ תאריך: ______________</p><p style="margin-top:80pt">חתימה: ______________________</p>')
print(json.dumps({k: base64.b64encode(v).decode() for k, v in {'en': en, 'he': he, 'en90': turned(en, 90), 'en180': turned(en, 180), 'en270': turned(en, 270), 'closed': closed(en)}.items()}))"""
    pen, docs = signing.PEN.read_text(), json.loads(run(make))
    ask = lambda **job: json.loads(run(pen, json.dumps(job)))
    art = {"signature": base64.b64encode(png()).decode()}
    first = None
    for name in ("en", "en90", "en180", "en270"):                         # however the page is turned, it is the same to people
        got = ask(do="places", pdf=docs[name])["places"]
        assert [p["near"] for p in got] == ["Signature:", "Date:"], (name, got)
        first = first or got
        assert all(abs(a[f] - b[f]) < 1 for a, b in zip(first, got) for f in ("x", "y", "width")), (name, got)
        done = ask(do="sign", pdf=docs[name], marks=[{**got[0], "what": "signature"}, {**got[1], "what": "text", "text": "26 Dec 2026"}], pictures=art)
        assert done["signed"] == [1] and done["of"] == 1 and base64.b64decode(done["looks"][0]["jpg"])[:2] == b"\xff\xd8"
        assert run("import base64, io, sys; from pypdf import PdfReader; p = PdfReader(io.BytesIO(base64.b64decode(sys.stdin.read()))).pages[0]; print(len(p.images), '26 Dec 2026' in p.extract_text(), p.rotation)",
                   done["pdf"]).split()[:2] == ["1", "True"], name
    he = ask(do="places", pdf=docs["he"])["places"]
    assert [p["near"] for p in he] == ["תאריך:", "שם:", "חתימה:"]
    over = ask(do="sign", pdf=docs["en"], marks=[{"page": 1, "what": "signature", "x": 8, "y": 13.5, "width": 30}], pictures=art)
    assert "would be covered" in over["no"] and "Carmel" in over["no"]
    assert "There is no page 4" in ask(do="sign", pdf=docs["en"], marks=[{"page": 4, "what": "signature", "x": 8, "y": 50, "width": 0}], pictures=art)["no"]
    assert "fall off" in ask(do="sign", pdf=docs["en"], marks=[{"page": 1, "what": "signature", "x": 95, "y": 50, "width": 20}], pictures=art)["no"]
    assert "locked with a password" in ask(do="places", pdf=docs["closed"])["no"]
    assert "not a PDF" in ask(do="places", pdf=base64.b64encode(b"%PDF-1.4 nothing").decode())["no"]
