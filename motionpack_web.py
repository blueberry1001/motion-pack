"""Local browser UI. Only serve built assets and accept same-origin requests."""
import json
import secrets
import sys
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from motionpack import ROOT, compile_pack, encode_effect, load_pack, require, validate_motions
from site_import import discover, load_selected


def describe(motions):
    return [dict(id=m.id, name=m.name, durationMs=m.duration_ms, tracks=m.tracks,
                 original=json.dumps(m.native)) for m in motions]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=str(ROOT / "web/dist"))

    def end_headers(self):
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get("Host") != host or
                self.headers.get("Origin") != "http://" + host or
                self.headers.get("X-MotionPack") != "1"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            require(0 <= size <= 8 * 1024**2, "リクエストが大きすぎます")
            data = self.read_action(self.rfile.read(size))
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(200)
        except (ValueError, OSError, RecursionError, TypeError, KeyError, OverflowError) as exc:
            data = str(exc).encode("utf-8", errors="replace")
            self.send_response(400)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_action(self, body):
        if self.path == "/demo":
            return describe(load_pack([ROOT / "examples/site" / name
                                       for name in ("stamp-turn.json", "paper-slide.css")]))
        if self.path in ("/json", "/css", "/zip"):
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / ("input." + self.path[1:])
                path.write_bytes(body)
                return describe(load_pack([path], float(self.headers.get("X-Duration", 1000))))
        request = json.loads(body)
        if self.path == "/catalog":
            catalog = discover(request["url"], authorized=request["authorized"],
                               css_duration_ms=request["duration"])
            token = secrets.token_hex(16)
            self.server.selection = (token, catalog)
            return dict(token=token, entries=[dict(id=e.id, name=e.name) for e in catalog.entries])
        if self.path == "/import":
            token, catalog = getattr(self.server, "selection", (None, None))
            require(catalog and token == request["token"],
                    "候補を再取得してください")
            return describe(load_selected(catalog, request["ids"]))
        if self.path == "/export":
            motions = validate_motions([("motion", json.loads(request))])
            return encode_effect(compile_pack(motions))
        raise ValueError("不明な操作です")


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
