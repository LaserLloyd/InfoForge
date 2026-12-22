"""A small stand-in for kiwix-serve (and for the Kiwix download site) over real HTTP.

It behaves the way kiwix-serve 3.8 was seen to behave: a redirect title answers
302 to the target's /content/ page, a section redirect is a tiny page with a
meta refresh, an archive that is not served answers 400 to a search, and
/suggest ignores punctuation.  The network guard in conftest allows it because
the test process itself is listening.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from conftest import search_xml


def article(title: str, body: str) -> str:
    return (f"<html><head><title>{title}</title></head><body><h1>{title}</h1>"
            f"<p>{body}</p></body></html>")


def zim_bytes(payload: bytes = b"content" * 40) -> bytes:
    """A file with a valid ZIM header and trailing checksum around ``payload``."""
    size = 80 + len(payload)
    header = struct.pack("<IHH16sIIQQQQIIQ", 72173914, 6, 3, b"u" * 16, 1, 1, 80, 80, 80,
                         80, 0, 0xFFFFFFFF, size)
    return header + payload + hashlib.md5(header + payload).digest()


class FakeKiwix:
    def __init__(self, book="wikipedia_en_all_nopic"):
        self.pages: dict[str, str] = {}
        self.redirects: dict[str, str] = {}
        self.books = {book: {"date": "2026-06-17", "articles": 100, "ft": "yes"}}
        self.files: dict[str, bytes] = {}      # downloads, by path
        self.catalog = ""                      # what the Kiwix catalogue answers
        self.broken_search = False
        self.catalog_status = 200
        self.requests: list[str] = []
        self.ranges: list[str] = []
        self.cut_after: int | None = None
        self.trickle = False                   # one byte at a time, for ever
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                outer.requests.append(self.path)
                outer.answer(self)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def add(self, title: str, body: str) -> None:
        self.pages[title.replace(" ", "_")] = article(title, body)

    # ----------------------------------------------------------- the answers

    def answer(self, h) -> None:
        if self.trickle and h.path != "/":
            h.send_response(200)
            h.send_header("Content-Length", "100000")
            h.end_headers()
            for _ in range(200):
                h.wfile.write(b"x")
                h.wfile.flush()
                time.sleep(0.05)
            return
        url = urllib.parse.urlsplit(h.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        parts = urllib.parse.unquote(url.path).strip("/").split("/")
        if url.path in self.files:
            return self.download(h, self.files[url.path])
        if parts[0] == "upstream":
            return self.send(h, 200, self.catalog, "application/atom+xml")
        if parts[0] in ("content", "raw"):
            at = 1 if parts[0] == "content" else 2
            book, path = parts[1], "/".join(parts[at + 1:])
            if book not in self.books:
                return self.send(h, 404, "no such book")
            if path in self.redirects:
                target = urllib.parse.quote(self.redirects[path], safe="")
                return self.send(h, 302, "", headers={"Location": f"/content/{book}/{target}"})
            return self.send(h, 200, self.pages[path]) if path in self.pages \
                else self.send(h, 404, "not found")
        if parts[0] == "random":
            path = urllib.parse.quote(next(iter(self.pages), "none"), safe="")
            return self.send(h, 302, "", headers={
                "Location": f"/content/{query['content']}/{path}"})
        if parts[0] == "suggest":
            squash = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()  # noqa: E731
            names = [p.replace("_", " ") for p in [*self.pages, *self.redirects]]
            rows = [{"kind": "path", "value": n, "path": n.replace(" ", "_")}
                    for n in names if squash(n).startswith(squash(query["term"]))]
            return self.send(h, 200, json.dumps(rows), "application/json")
        if parts[0] == "search":
            if self.broken_search:
                return self.send(h, 500, "boom")
            book = query["books.name"]
            if book not in self.books:
                return self.send(h, 400, "no such book")
            words = query["pattern"].lower().split()
            rows = [(p.replace("_", " "), f"/content/{book}/{p}", "")
                    for p, text in self.pages.items()
                    if all(w in text.lower() for w in words)]
            return self.send(h, 200, search_xml(*rows), "application/xml")
        if parts[0] == "catalog":
            entries = "".join(
                f"<entry><title>{b}</title><issued>{v['date']}T00:00:00Z</issued>"
                f"<articleCount>{v['articles']}</articleCount><tags>_ftindex:{v['ft']}</tags>"
                f"<link type='text/html' href='/content/{b}'/></entry>"
                for b, v in self.books.items())
            return self.send(h, self.catalog_status, f"<feed>{entries}</feed>")
        return self.send(h, 200, "welcome")

    def send(self, h, status, body, ctype="text/html", headers=None):
        data = body if isinstance(body, bytes) else body.encode()
        h.send_response(status)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            h.send_header(name, value)
        h.end_headers()
        h.wfile.write(data)

    def download(self, h, data: bytes) -> None:
        start = 0
        if h.headers.get("Range"):
            self.ranges.append(h.headers["Range"])
            start = int(h.headers["Range"].removeprefix("bytes=").rstrip("-"))
        h.send_response(206 if start else 200)
        h.send_header("Content-Length", str(len(data) - start))
        h.end_headers()
        body = data[start:]
        if self.cut_after is not None and h.path.endswith(".zim"):
            body, self.cut_after = body[:self.cut_after], None
            h.close_connection = True
        h.wfile.write(body)
