"""The internet for an employee: what may be searched, what may be opened, and what never is."""
import http.server
import socket
import threading

import pytest

from portal import hire, internet
from portal.internet import Closed, Internet, fetch, public, words
from portal.settings import Settings

PAGE = """<html><head><title>Rates</title><script>steal()</script></head><body><nav>Menu</nav><h1>Dollar</h1>
<table><tr><th>Date</th><th>ILS</th></tr><tr><td>1 Dec 2026</td><td>3.41</td></tr></table><p>שער יציג &amp; more words here</p></body></html>""".encode()


class Store:
    def __init__(self, on=True, said=()):
        self.on, self.said = on, said

    def employee(self, eid):
        return {"id": eid, "internet": self.on, "profile": {"tz": "Asia/Jerusalem"}}

    def messages(self, eid, limit=0):
        return [{"who": who, "text": text} for who, text in self.said]


def web(tmp_path, asked, store=None, found=None, get=lambda url: ("text/html; charset=utf-8", PAGE)):
    def ask(**what):
        asked.append(what)
        return found if found is not None else [
            {"title": "ערבית", "url": "https://ar.example/x", "text": "مستحقات الإقالة في إسرائيل"},
            {"title": "Rates", "url": "https://rates.example/usd?y=2026", "text": "1 Dec 2026 | 3.41", "publishedAt": "2026-12-23T00:00:00Z"}]
    return Internet(store or Store(), Settings(data=tmp_path), ask, get)


def test_a_search(tmp_path):
    asked = []
    text, bad = web(tmp_path, asked).use("e", "search", {"query": " USD ILS  rate ", "since": "2026-12-01", "site": "https://www.boi.org.il/en/"})
    assert not bad and text.startswith(internet.THEIRS) and "Page from 2026-12-23" in text
    assert text.index("rates.example") < text.index("ar.example")                      # Arabic pages last
    assert asked == [{"searchQuery": "USD ILS rate", "maxResults": 16, "userLocation": {"country": "IL"},
                      "filters": {"domainFilter": {"include": ["boi.org.il"]}, "publishedDateFilter": {"publishedAfter": "2026-12-01T00:00:00Z"}}}]


def test_what_is_never_searched(tmp_path, monkeypatch):
    asked = []
    w = web(tmp_path, asked)
    for q in ("who is dana@carmel.example", "id 123456782", "", "   "):
        assert w.use("e", "search", {"query": q})[1]
    assert not asked
    assert web(tmp_path, asked, Store(on=False)).use("e", "search", {"query": "rate"}) == (internet.OFF, True) and not asked
    monkeypatch.setattr(internet, "A_DAY", 2)
    assert [w.use("e", "search", {"query": "rate"})[1] for _ in range(3)] == [False, False, True] and len(asked) == 2
    assert not w.use("another", "search", {"query": "rate"})[1]

    def down(**what):
        raise RuntimeError("secret words")
    assert Internet(Store(), Settings(data=tmp_path), down).use("e", "search", {"query": "rate"}) == (internet.BROKEN, True)


def test_only_pages_that_were_found_or_given(tmp_path):
    opened = []
    store = Store(said=[("person", "תסתכלי ב-https://supplier.example/prices."), ("employee", "see https://mine.example/")])
    w = web(tmp_path, [], store, get=lambda url: opened.append(url) or ("text/html", PAGE))
    found = "https://rates.example/usd?y=2026"
    assert w.use("e", "read_page", {"url": found}) == (internet.UNKNOWN, True)
    w.use("e", "search", {"query": "rate"})
    text, bad = w.use("e", "read_page", {"url": found})
    assert not bad and "1 Dec 2026 | 3.41" in text and "steal" not in text and "Menu" not in text and "שער יציג & more" in text
    assert not w.use("e", "read_page", {"url": "https://supplier.example/prices"})[1]
    for url in (found + "&secret=1", "https://mine.example/", "https://supplier.example/prices?d=1", "file:///etc/passwd", ""):
        assert w.use("e", "read_page", {"url": url}) == (internet.UNKNOWN, True), url
    assert w.use("another", "read_page", {"url": found}) == (internet.UNKNOWN, True)       # a colleague's search is not yours
    assert opened == [found, "https://supplier.example/prices"]


def test_long_pages_and_files(tmp_path):
    w = web(tmp_path, [], get=lambda url: ("text/plain", b"abcd " * 9000))
    w.use("e", "search", {"query": "x"})
    url = "https://rates.example/usd?y=2026"
    assert "Part 1 of 3" in w.use("e", "read_page", {"url": url})[0] and "Part 3 of 3" in w.use("e", "read_page", {"url": url, "part": 9})[0]
    with pytest.raises(Closed, match="a file"):
        words("application/pdf", b"%PDF")
    assert "שלום" in words("text/html", '<meta charset="windows-1255"><p>שלום'.encode("windows-1255"))
    assert words("text/html; charset=nonsense", b"<p>ok") == "ok"


def test_never_our_own_network():
    for host in ("127.0.0.1", "localhost", "169.254.169.254", "10.0.0.5", "192.168.1.1", "::1", "::ffff:169.254.169.254", "0.0.0.0", "100.64.0.1", "fd00:ec2::254"):
        with pytest.raises(Closed):
            public(host, 80)
    for url in ("http://169.254.169.254/latest/meta-data/", "http://8.8.8.8:8080/", "ftp://8.8.8.8/", "http://a@8.8.8.8/", "http://8.8.8.8:99999/", "http:///x"):
        with pytest.raises(Closed):
            fetch(url)


def test_being_sent_on_is_checked_too(monkeypatch):
    seen = []

    class Site(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.headers["Host"], self.path))
            to = {"/ok": "/page", "/in": "http://inside.example/keys", "/round": "/round"}.get(self.path)
            self.send_response(302 if to else 200 if self.path == "/page" else 404)
            self.send_header(*(("Location", to) if to else ("Content-Type", "text/html")))
            self.end_headers()
            self.wfile.write(b"" if to else PAGE)

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    real = socket.create_connection
    names = {"good.example": "93.184.216.34", "inside.example": "169.254.169.254"}
    monkeypatch.setattr(internet.socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", (names.get(h, h), p))])
    monkeypatch.setattr(internet.socket, "create_connection", lambda at, *a: at == ("93.184.216.34", 80) and real(s.server_address))
    try:
        assert fetch("http://good.example/ok") == ("text/html", PAGE)
        for path in ("/in", "/round", "/none"):
            with pytest.raises(Closed):
                fetch("http://good.example" + path)
        assert not [h for h, _ in seen if h != "good.example"]
    finally:
        s.shutdown()


def test_the_switch(tmp_path):
    e = {"id": "e", "account": "a", "knowledge": [], "carry": [], "profile": {"name": "Noa", "job_title": "Office manager", "company": "Carmel", "job": "x", "character": "x"}}
    on, off = (hire.files({**e, "internet": x}, Settings(data=tmp_path), "w") for x in (True, False))
    assert "# The internet" in on["SOUL.md"] and "# The internet" not in off["SOUL.md"]
    assert '"internet"' in on["config.yaml"] and '"internet"' not in off["config.yaml"]
    assert "look things up on the internet" in on["work/AGENTS.md"] and "on the internet" not in off["work/AGENTS.md"]
