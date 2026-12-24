"""A stand-in for Amazon Bedrock on 127.0.0.1, for tests and for running the portal with no account.
It speaks the same wire format for Claude (InvokeModel, plain and streamed) and answers from a
function: reply(request body) -> text, or a list of content blocks. Every request is kept."""
import base64
import json
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def frame(event: dict) -> bytes:
    """One AWS event-stream message holding one Claude stream event."""
    head = b""
    for k, v in ((":event-type", "chunk"), (":content-type", "application/json"), (":message-type", "event")):
        head += struct.pack("!B", len(k)) + k.encode() + b"\x07" + struct.pack("!H", len(v)) + v.encode()
    body = json.dumps({"bytes": base64.b64encode(json.dumps(event).encode()).decode()}).encode()
    start = struct.pack("!II", 16 + len(head) + len(body), len(head))
    msg = start + struct.pack("!I", zlib.crc32(start)) + head + body
    return msg + struct.pack("!I", zlib.crc32(msg))


def events(blocks: list, model: str) -> list:
    out = [{"type": "message_start", "message": {
        "id": "msg_fake", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 0}}}]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            out.append({"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
            for k in range(0, len(b["text"]), 12):
                out.append({"type": "content_block_delta", "index": i,
                            "delta": {"type": "text_delta", "text": b["text"][k:k + 12]}})
        else:
            out.append({"type": "content_block_start", "index": i, "content_block": {**b, "input": {}}})
            out.append({"type": "content_block_delta", "index": i,
                        "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}})
        out.append({"type": "content_block_stop", "index": i})
    out.append({"type": "message_delta", "usage": {"output_tokens": 20},
                "delta": {"stop_reason": stop(blocks), "stop_sequence": None}})
    return out + [{"type": "message_stop"}]


def stop(blocks: list) -> str:
    return "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"


class FakeBedrock:
    def __init__(self, reply, port: int = 0):
        self.requests, outer = [], self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                model = self.path.split("/")[2]
                outer.requests.append({"path": self.path, **body})
                out = reply(body)
                blocks = [{"type": "text", "text": out}] if isinstance(out, str) else out
                if "stream" in self.path:
                    data, kind = b"".join(frame(e) for e in events(blocks, model)), "application/vnd.amazon.eventstream"
                else:
                    kind = "application/json"
                    data = json.dumps({"id": "msg_fake", "type": "message", "role": "assistant", "model": model,
                                       "content": blocks, "stop_reason": stop(blocks), "stop_sequence": None,
                                       "usage": {"input_tokens": 10, "output_tokens": 20}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
