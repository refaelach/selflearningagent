"""What was said in a voice message, in words. Amazon Transcribe hears it: its live stream knows Hebrew (its one-call API does not) and takes a WhatsApp
voice message as it is, Opus in an Ogg file. It can't tell the language of such a file by itself, so it listens twice at once, in Hebrew and in English, and the
words it was surer of count. The recording goes to Amazon and is not kept here; the words are what stays."""
import json
import struct
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

RATE = 16000                        # what is heard; Opus is made to be read at any rate
PIECE = 4096                        # bytes sent at a time
SPEED = 20                          # times faster than it was spoken
LONGEST = 600                       # seconds of one message
LANGUAGES = ("he-IL", "en-US")
SURE = 0.7                          # how sure it has to be of the language that they don't usually write in


class VoiceError(Exception):
    """It could not be heard."""


def wrap(data: bytes, kind: bytes = b"event") -> bytes:
    """A piece of sound as AWS wants it: lengths, headers, the sound, and a checksum after each half. An empty one says that this was all."""
    headers = b"".join(bytes([len(k)]) + k + b"\x07" + struct.pack(">H", len(v)) + v for k, v in (
        (b":message-type", kind), (b":event-type", b"AudioEvent"), (b":content-type", b"application/octet-stream")))
    head = struct.pack(">II", 16 + len(headers) + len(data), len(headers))
    out = head + struct.pack(">I", zlib.crc32(head)) + headers + data
    return out + struct.pack(">I", zlib.crc32(out))


def unwrap(got: bytes) -> tuple:
    """-> (is it an error or an exception, what it says)"""
    from botocore.eventstream import EventStreamBuffer
    buffer = EventStreamBuffer()
    buffer.add_data(got)
    m = next(iter(buffer))
    return m.headers.get(":message-type") != "event", json.loads(m.payload or b"{}")


def address(region: str, language: str) -> str:
    """A link that opens one stream, signed with this machine's own role. Good for a minute."""
    import boto3
    from botocore.auth import SigV4QueryAuth
    from botocore.awsrequest import AWSRequest
    keys = boto3.Session().get_credentials()
    if not keys:
        raise VoiceError("no AWS role")
    ask = {"language-code": language, "media-encoding": "ogg-opus", "sample-rate": RATE}
    r = AWSRequest("GET", f"https://transcribestreaming.{region}.amazonaws.com:8443/stream-transcription-websocket?{urlencode(ask)}")
    SigV4QueryAuth(keys.get_frozen_credentials(), "transcribe", region, expires=60).add_auth(r)
    return "wss" + r.url.removeprefix("https")


def heard(data: bytes, region: str, hebrew: bool, seconds: float = 0, link=address, speed: float = SPEED) -> str:
    """The words, or "" when nobody said any. hebrew: the likelier of the two languages."""
    if data[:4] != b"OggS" or b"OpusHead" not in data[:200]:
        raise VoiceError("not a voice message")
    if seconds > LONGEST:
        raise VoiceError("too long")
    with ThreadPoolExecutor(len(LANGUAGES)) as both:
        got = [(language, both.submit(listen, data, link, region, language, seconds, speed)) for language in LANGUAGES]
    said, wrong = {}, None
    for language, one in got:
        try:
            said[(language == "he-IL") is hebrew] = one.result()
        except VoiceError as x:
            wrong = x
    (likely, sure), (other, surer) = said.get(True, ("", 0)), said.get(False, ("", 0))
    # The wrong language gives some words too: not sure of them, or one that it is sure of and nothing for the rest.
    words, more = len(likely.split()), len(other.split())
    if other and surer > sure and 2 * more >= words and (surer > SURE or more >= 3 * max(1, words)):
        return other
    if wrong and not likely:
        raise wrong
    return likely


def listen(data: bytes, link, region: str, language: str, seconds: float, speed: float) -> tuple:
    """-> (the words, how sure it was of them, 0 to 1)"""
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect
    pause = (seconds or len(data) / 2500) / speed * PIECE / len(data)
    lines, sure, stop = [], [], threading.Event()
    try:
        with connect(link(region, language), open_timeout=10, close_timeout=3, max_size=None) as ws:
            def send():
                try:
                    for i in range(0, len(data), PIECE):
                        ws.send(wrap(data[i:i + PIECE]))
                        if stop.wait(pause):
                            return
                    ws.send(wrap(b""))
                except WebSocketException:
                    pass                                   # the reason is what comes in
            threading.Thread(target=send, daemon=True).start()
            until = time.time() + 40 + 1.5 * seconds / speed
            try:
                while True:
                    try:
                        got = ws.recv(timeout=max(0.1, until - time.time()))
                    except TimeoutError:
                        raise VoiceError("no answer in time") from None
                    except WebSocketException as x:
                        if getattr(x, "rcvd", None) and x.rcvd.code == 1000:
                            break
                        raise
                    bad, said = unwrap(got)
                    if bad:
                        raise VoiceError(str(said.get("Message"))[:200])
                    for part in said.get("Transcript", {}).get("Results", []):
                        if not part["IsPartial"] and part.get("Alternatives"):
                            lines.append(part["Alternatives"][0]["Transcript"].strip())
                            sure += [w["Confidence"] for w in part["Alternatives"][0].get("Items", []) if w.get("Confidence") is not None]
            finally:
                stop.set()
    except (WebSocketException, OSError) as x:
        raise VoiceError(f"{type(x).__name__}: {x}"[:200]) from x
    return " ".join(filter(None, lines)), sum(sure) / len(sure) if sure else 0.0
