"""Voice messages: what goes to Amazon Transcribe and what is made of its answer. No AWS here: a stand-in that speaks the same way."""
import json
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("botocore")
pytest.importorskip("websockets")
from botocore.eventstream import EventStreamBuffer
from websockets.sync.server import serve

from portal import voice

CLIP = (Path(__file__).parent / "voice" / "he.ogg").read_bytes()


def part(text, sure, partial=False):
    return voice.wrap(json.dumps({"Transcript": {"Results": [{"IsPartial": partial, "Alternatives": [{"Transcript": text, "Items": [{"Confidence": sure}, {"Content": "."}]}]}]}}).encode())


@pytest.fixture
def amazon():
    """answers: by language, what comes back. got: the sound that arrived."""
    class A:
        answers, got = {}, {}
    a = A()
    a.answers, a.got = {}, {}

    def talk(ws):
        language = ws.request.path.split("/")[-1]
        a.got[language] = b""
        for raw in ws:
            b = EventStreamBuffer()                    # checks lengths and checksums
            b.add_data(raw)
            m = next(iter(b))
            assert m.headers == {":message-type": "event", ":event-type": "AudioEvent", ":content-type": "application/octet-stream"}
            a.got[language] += m.payload
            if not m.payload:
                break
        for x in a.answers.get(language, []):
            ws.send(x)
    with serve(talk, "127.0.0.1", 0) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        a.link = lambda region, language: f"ws://127.0.0.1:{s.socket.getsockname()[1]}/{language}"
        yield a
        s.shutdown()


def hear(a, hebrew=True, data=CLIP, seconds=1.0):
    return voice.heard(data, "us-east-1", hebrew, seconds, link=a.link, speed=100)


def test_the_words_come_back(amazon):
    amazon.answers = {"he-IL": [part("של", 0.2, True), part("שלום", 0.9), part("שירה.", 0.8)]}
    assert hear(amazon) == "שלום שירה." and amazon.got == {"he-IL": CLIP, "en-US": CLIP}
    amazon.answers = {}
    assert hear(amazon) == ""


@pytest.mark.parametrize("he, en, hebrew, right", [
    (("שלום של מילים.", 0.35), ("How to.", 0.48), True, "he"), (("היי שירה, בבקשה תזמין", 0.31), ("Hi Shira, please remind me", 0.95), True, "en"),
    (("שתו לי פגישה עם דוד ביום ראשון ב-3.", 0.67), ("She.", 0.88), True, "he"), (("כן.", 0.99), ("Can", 0.70), False, "he"),
    (("מתי הפגישה הבאה שלנו.", 0.76), ("Ma", 0.26), False, "he"), (("שתשלחי ליונתן את החשבונית", 0.51), ("She", 0.45), False, "he"), (("", 0), ("Yes", 0.9), True, "en")])
def test_which_language_it_was(amazon, he, en, hebrew, right):
    amazon.answers = {"he-IL": [part(*he)], "en-US": [part(*en)]}
    assert hear(amazon, hebrew) == (he if right == "he" else en)[0]


def test_what_goes_wrong(amazon):
    refused = voice.wrap(b'{"Message":"Slow down."}', b"exception")
    amazon.answers = {"he-IL": [refused], "en-US": [part("Hello there", 0.9)]}
    assert hear(amazon) == "Hello there"
    amazon.answers = {"he-IL": [refused], "en-US": [refused]}
    with pytest.raises(voice.VoiceError, match="Slow down"):
        hear(amazon)
    with pytest.raises(voice.VoiceError, match="not a voice message"):
        hear(amazon, data=b"ID3 a song")
    with pytest.raises(voice.VoiceError, match="too long"):
        hear(amazon, seconds=voice.LONGEST + 1)
    with pytest.raises(voice.VoiceError):
        voice.heard(CLIP, "us-east-1", True, 1, link=lambda *a: "ws://127.0.0.1:1/")


def test_the_link_is_signed_and_asks_for_one_language(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "not-a-real-one")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    u = urlparse(voice.address("us-east-1", "he-IL"))
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert (u.scheme, u.netloc, u.path) == ("wss", "transcribestreaming.us-east-1.amazonaws.com:8443", "/stream-transcription-websocket")
    assert (q["language-code"], q["media-encoding"], q["sample-rate"], q["X-Amz-Expires"]) == ("he-IL", "ogg-opus", "16000", "60") and q["X-Amz-Signature"]
