"""``infoforge web``: ask and read the library in a browser.

A small standard-library HTTP server over :mod:`infoforge.api`.  It is a
reader's page, not an admin panel: it can search, ask, open articles and show
whether the library is healthy.  It cannot change a setting, a key, an archive
or the container.

Safety, since the page has no sign-in of its own:

* it listens on loopback unless ``web_bind`` says otherwise;
* a request must name a known host (loopback, ``web_bind`` or ``web_hosts``), so a
  web page elsewhere cannot reach it by pointing its own domain at 127.0.0.1;
* with ``web_users`` set, whatever came through a proxy must carry the login name of
  one of them, as Tailscale Serve puts it there (it removes a copy sent by the client).
  A proxy that adds no header at all cannot be told from this machine;
* POST requests must be same-origin JSON;
* articles are passed through with a policy that runs no script and loads
  nothing from other sites;
* questions are never written to a log.
"""

from __future__ import annotations

import html
import ipaddress
import json
import mimetypes
import re
import socket
import threading
import urllib.parse
from concurrent.futures import Future
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path

import requests
from urllib3.exceptions import HTTPError

from . import __version__, api, corpus, keys, kiwix
from .answer import PRIORITY_PERSON
from .config import Config, redact_url
from .config import load as load_config
from .errors import InfoForgeError, error_info
from .logging_ import event

MAX_BODY = 8192
MAX_QUESTION = 500
MAX_ASKS = 2            # answers being written at once
MAX_LOOKUPS = 6         # searches, checks and articles being fetched at once
MAX_HOLD_S = 45         # a reader does not wait five minutes for a busy model
MAX_ANSWER_S = 240      # nor longer than this for an answer; the passages are there already
MAX_CONNECTIONS = 64
MAX_ARTICLE = 40_000_000

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_THEME_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".svg": "image/svg+xml"}


def _theme_files() -> dict[str, tuple[str, str]]:
    """Every script and stylesheet of the shared copy in webpage/ui-theme, whatever it holds: a
    refresh may bring another file, and only the page has to name it."""
    copy = resources.files("infoforge").joinpath("webpage", "ui-theme")
    names = [f.name for f in copy.iterdir() if f.is_file()]
    parts = copy.joinpath("parts")
    names += [f"parts/{f.name}" for f in parts.iterdir()] if parts.is_dir() else []
    return {f"/ui-theme/{name}": (f"ui-theme/{name}", _THEME_TYPES[suffix])
            for name in names if (suffix := name[name.rfind("."):]) in _THEME_TYPES}


_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    **_theme_files(),
}
_PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
                "form-action 'self'; base-uri 'none'; frame-ancestors 'self'")
# No allow-scripts: whatever is inside an archive, it runs nothing here.
_ARTICLE_POLICY = ("sandbox allow-popups allow-top-navigation-by-user-activation "
                   "allow-same-origin; default-src 'none'; "
                   "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' "
                   "data:; media-src 'self'; form-action 'none'; base-uri 'none'")
_PASSED_TYPES = ("text/html", "text/css", "text/plain", "image/", "font/", "audio/", "video/",
                 "application/font", "application/vnd.ms-fontobject")


def _tilde(text: str) -> str:
    home = str(Path.home())
    return text.replace(home, "~") if home != "/" else text


def allowed_hosts(cfg: Config) -> set[str]:
    hosts = set(_LOOPBACK) | set(cfg.web_hosts)
    if cfg.web_bind not in ("0.0.0.0", "::", ""):
        hosts.add(cfg.web_bind.lower())
    return hosts


def _host_name(header: str) -> str:
    """The name in a Host header, without its port."""
    header = header.strip().lower()
    if header.startswith("["):
        return header[1:].split("]", 1)[0]
    return header.rsplit(":", 1)[0] if header.count(":") == 1 else header


def reader_path(cfg: Config, url: str) -> str | None:
    """``http://kiwix/content/<book>/<path>`` -> ``/read/<book>/<path>``."""
    book, article = kiwix.split_content_path(url, kiwix.url_root(cfg))
    if book is None:
        return None
    return f"/read/{kiwix.quote_book(book)}/{'/'.join(article)}"


class Library:
    """What the handlers share: the config and the limits."""

    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._stamp = self._read_stamp()
        self.hosts = allowed_hosts(cfg)
        self.asks = threading.BoundedSemaphore(MAX_ASKS)
        self._writing: dict[str, Future] = {}       # question -> its answer, only while it is written
        self._writing_lock = threading.Lock()
        self.lookups = threading.BoundedSemaphore(MAX_LOOKUPS)

    def _read_stamp(self) -> tuple:
        """What tells that the config or the managed key file has changed."""
        files = [self._cfg.path, Path(self._cfg.api_key_file.split("#")[0]).expanduser()
                 if self._cfg.api_key_file else None]
        out = []
        for path in files:
            try:
                out.append(path.stat().st_mtime_ns if path else None)
            except OSError:
                out.append(None)
        return tuple(out)

    @property
    def cfg(self) -> Config:
        """The config as it is now: an update may have renamed the archive, or a
        key may have been replaced, since the page was started.  A file that
        cannot be read at the moment keeps the last good one in use.  The address
        and the allowed hosts stay what they were at the start."""
        stamp = self._read_stamp()
        if self._cfg.path and stamp != self._stamp:
            try:
                fresh = load_config(self._cfg.path)
            except InfoForgeError:
                return self._cfg
            self._cfg = replace(fresh, web_bind=self._cfg.web_bind)
            self._stamp = stamp
        return self._cfg

    def _sources(self, rows: list[dict]) -> list[dict]:
        return [{**row, "read": reader_path(self.cfg, row["url"])} for row in rows]

    def search(self, question: str) -> dict:
        try:
            found = api.search(question, cfg=self.cfg)
        except InfoForgeError as exc:
            return {"ok": False, "error": _public_error(exc), "sources": []}
        rows = found["sources"]
        return {"ok": True, "sources": self._sources(rows),
                "attribution": api.attribution_for(self.cfg, rows)}

    def ask(self, question: str) -> tuple[int, dict]:
        """The written answer.  A question whose answer is being written right now (its reader
        opened an article and came back, or stopped waiting) gets that one, not a second."""
        with self._writing_lock:
            coming = self._writing.get(question)
            if coming is None:
                if not self.asks.acquire(blocking=False):
                    return 429, {"ok": False, "reason": "busy", "sources": []}
                mine = self._writing[question] = Future()
        if coming is not None:
            return coming.result()
        try:
            out = self._ask(question)
        except BaseException as exc:
            mine.set_exception(exc)
            raise
        else:
            mine.set_result(out)
            return out
        finally:
            with self._writing_lock:
                del self._writing[question]
                self.asks.release()

    def _ask(self, question: str) -> tuple[int, dict]:
        cfg = replace(self.cfg, priority=self.cfg.priority or PRIORITY_PERSON,
                      hold_wait_s=min(self.cfg.hold_wait_s, MAX_HOLD_S),
                      total_timeout_s=min(self.cfg.answer_limit_s, MAX_ANSWER_S))
        out = api.ask(question, cfg=cfg, ensure=False)
        out["sources"] = self._sources(out.get("sources", []))
        if out.get("error"):
            out["error"] = _public_error(out["error"])
        if out.get("reason") == "uncited":
            out.pop("answer", None)    # refused: the page must not show it as an answer
        return 200, out

    def status(self) -> dict:
        books = kiwix.books(self.cfg) or []
        names = {z.books_name: z.name for z in self.cfg.enabled_zims}
        return {"version": __version__,
                "archives": [{"name": names.get(b.name) or b.title, "date": b.date,
                              "articles": b.articles}
                             for b in books if b.name in names],
                "keys": [{**row, "where": _tilde(row["where"])}
                         for row in keys.status(self.cfg)]}

    def check(self) -> dict:
        report = corpus.health(self.cfg)
        tests = []
        for i, _ in enumerate(self.cfg.endpoints):
            result = keys.test(self.cfg, keys.slot_name(i))
            result["message"], result["where"] = map(
                _tilde, (result["message"], result["where"]))
            tests.append(result)
        return {"library": {k: report[k] for k in ("ok", "problems", "warnings")},
                "model": tests}


def _public_error(error: InfoForgeError | dict) -> dict:
    info = error if isinstance(error, dict) else error_info(error)
    return {"code": info["code"], "message": _tilde(redact_url(info["message"])),
            "fix": info["fix"]}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "infoforge"
    sys_version = ""
    timeout = 30
    library: Library

    def log_message(self, *args) -> None:
        """Nothing: a request line holds the question."""

    # ------------------------------------------------------------- replies

    def _send(self, status: int, body: bytes, ctype: str, policy: str = "default-src 'none'",
              cache: str = "no-store", extra: dict | None = None) -> None:
        self.send_response(status)
        headers = {"Content-Type": ctype, "Content-Length": str(len(body)),
                   "Content-Security-Policy": policy, "X-Content-Type-Options": "nosniff",
                   "Referrer-Policy": "no-referrer", "Cache-Control": cache,
                   "Cross-Origin-Resource-Policy": "same-origin", **(extra or {})}
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

    def _refuse(self, status: int, message: str) -> None:
        self.close_connection = True   # an unread body must not be taken for a request
        self._json(status, {"ok": False, "error": {"code": "refused", "message": message,
                                                   "fix": ""}, "sources": []})

    def _host_ok(self) -> bool:
        if _host_name(self.headers.get("Host", "")) not in self.library.hosts:
            self._refuse(421, "this address is not in web_hosts")
            return False
        if not self._user_ok():
            self._refuse(403, "this library is shared with named people only, and you are not "
                              "signed in as one of them")
            return False
        return True

    def _user_ok(self) -> bool:
        """Is the reader at this machine, or one of ``web_users``?

        Judged by the proxy's traces, not by the Host header alone: that one is
        the client's to choose.
        """
        users = self.library.cfg.web_users
        if not users:
            return True
        if not ipaddress.ip_address(self.client_address[0].split("%")[0]).is_loopback:
            return False            # nobody vouches for a name that comes from the network
        came_through_proxy = any(
            name.lower().startswith(("x-forwarded-", "tailscale-"))
            or name.lower() in ("forwarded", "via", "x-real-ip") for name in self.headers)
        if not came_through_proxy:
            return _host_name(self.headers.get("Host", "")) in _LOOPBACK
        names = self.headers.get_all("Tailscale-User-Login") or []
        return len(names) == 1 and names[0].strip().lower() in users

    # -------------------------------------------------------------- routes

    def do_HEAD(self) -> None:
        self.do_GET()

    def _same_site(self) -> bool:
        if self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none"):
            return True
        self._refuse(403, "requests from other sites are refused")
        return False

    def _limited(self, work) -> None:
        """Run ``work`` in one of a few places; a flood waits briefly, then is told."""
        if not self.library.lookups.acquire(timeout=10):
            return self._refuse(503, "too many requests at once; try again in a moment")
        try:
            work()
        finally:
            self.library.lookups.release()

    def do_GET(self) -> None:
        if self.headers.get("Content-Length", "0") != "0" or \
                self.headers.get("Transfer-Encoding"):
            # Unread, a body would be taken for the next request on this connection.
            return self._refuse(400, "a GET request has no body")
        if not self._host_ok():
            return
        url = urllib.parse.urlsplit(self.path)
        if url.path.startswith("/api/") and not self._same_site():
            return
        if url.path in _STATIC:
            name, ctype = _STATIC[url.path]
            body = resources.files("infoforge").joinpath("webpage", name).read_bytes()
            self._send(200, body, ctype, policy=_PAGE_POLICY, cache="no-cache")
        elif url.path == "/api/search":
            question = urllib.parse.parse_qs(url.query).get("q", [""])[0].strip()
            if not question or len(question) > MAX_QUESTION:
                self._refuse(400, f"a question of 1 to {MAX_QUESTION} characters is needed")
            else:
                self._limited(lambda: self._json(200, self.library.search(question)))
        elif url.path == "/api/status":
            self._json(200, self.library.status())
        elif url.path.startswith("/read/"):
            self._limited(lambda: self._article(url))
        else:
            self._refuse(404, "there is no such page")

    def do_POST(self) -> None:
        if not self._host_ok():
            return
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlsplit(origin).netloc.lower() != \
                self.headers.get("Host", "").strip().lower():
            return self._refuse(403, "requests from other sites are refused")
        if not self._same_site():
            return None
        if self.headers.get("Transfer-Encoding"):
            return self._refuse(411, "send the length of the request")
        if self.headers.get_content_type() != "application/json":
            return self._refuse(415, "send JSON")
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            return self._refuse(413, "the request is too large")
        raw = self.rfile.read(int(length))
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self._refuse(400, "send a JSON object")
        if self.path == "/api/ask":
            question = body.get("question")
            if not isinstance(question, str) or not question.strip() \
                    or len(question) > MAX_QUESTION:
                return self._refuse(400, f"a question of 1 to {MAX_QUESTION} characters "
                                         "is needed")
            return self._json(*self.library.ask(question.strip()))
        if self.path == "/api/check":
            return self._limited(lambda: self._json(200, self.library.check()))
        return self._refuse(404, "there is no such page")

    # ------------------------------------------------------------- articles

    def _article(self, url: urllib.parse.SplitResult) -> None:
        cfg = self.library.cfg
        book, parts = kiwix.split_content_path("/content/" + url.path[len("/read/"):])
        known = {z.books_name for z in cfg.enabled_zims}
        if book not in known or any(p in ("", ".", "..") for p in parts):
            return self._refuse(404, "there is no such article")
        target = f"{cfg.kiwix_url}/content/{kiwix.quote_book(book)}/{'/'.join(parts)}"
        # The question whose results led here: for the way back only, never sent on.
        question = urllib.parse.parse_qs(url.query).get("q", [""])[0].strip()[:MAX_QUESTION]
        back = f"?q={urllib.parse.quote(question, safe='')}" if question else ""
        try:
            with requests.get(target, timeout=kiwix.FETCH_TIMEOUT_S, allow_redirects=False,
                              stream=True) as resp:
                if resp.is_redirect:
                    where = urllib.parse.urlparse(resp.headers.get("Location", "")).path
                    path = where.removeprefix(kiwix.url_root(cfg))
                    path = reader_path(cfg, path) if path.startswith("/content/") else None
                    if not path or path == url.path:
                        return self._refuse(404, "there is no such article")
                    return self._send(302, b"", "text/plain", extra={"Location": path + back})
                if resp.status_code != 200:
                    return self._refuse(404, "there is no such article")
                body = resp.raw.read(MAX_ARTICLE + 1, decode_content=True)
                ctype = resp.headers.get("Content-Type", "").strip()
        except (requests.exceptions.RequestException, HTTPError, OSError):
            return self._refuse(502, "the library is not answering")
        if len(body) > MAX_ARTICLE:
            return self._refuse(502, "the file is too large to show here")
        kind = ctype.split(";", 1)[0].lower() or mimetypes.guess_type(url.path)[0] or ""
        if not kind.startswith(_PASSED_TYPES):
            return self._refuse(404, "this kind of file is not shown here")
        if kind == "text/html":
            body = _with_bar(body, back)
            ctype = "text/html; charset=utf-8" if "charset" not in ctype.lower() else ctype
        self._send(200, body, ctype, policy=_ARTICLE_POLICY, cache="private, max-age=600")


_BODY_TAG = re.compile(rb"<body\b[^>]*>", re.I)
_BAR = (
    '<div style="position:sticky;top:0;z-index:99;display:flex;align-items:center;gap:12px;'
    "padding:0 16px;min-height:48px;background:#fff;color:#202122;border-bottom:1px solid "
    '#c8ccd1;font:15px system-ui,sans-serif"><a href="{href}" style="color:#2a4b8d;'
    'text-decoration:none;font-weight:600;padding:12px 0">{label}</a>'
    '<span style="color:#54595d">{note}</span></div>'
)


def _with_bar(page: bytes, back: str = "") -> bytes:
    """Add the way back at the top of an article: to the results it was opened from
    (``back`` is their query string), else to an empty page."""
    label = "‹ Back to the results" if back else "‹ New question"
    bar = _BAR.format(href=html.escape("/" + back), label=html.escape(label),
                      note=html.escape("Offline copy")).encode()
    match = _BODY_TAG.search(page)
    return page[:match.end()] + bar + page[match.end():] if match else bar + page


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args, **kwargs) -> None:
        self._places = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address) -> None:
        """One thread per connection, but not without end."""
        if not self._places.acquire(timeout=2):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:       # no thread was started that would give it back
            self._places.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._places.release()

    def handle_error(self, request, client_address) -> None:
        """A reader who closed the page is not an error worth a traceback."""


def make_server(cfg: Config, bind: str | None = None, port: int | None = None) -> Server:
    bind = bind or cfg.web_bind
    handler = type("LibraryHandler", (Handler,),
                   {"library": Library(replace(cfg, web_bind=bind))})
    cls = type("V6Server", (Server,), {"address_family": socket.AF_INET6}) \
        if ":" in bind else Server
    return cls((bind, cfg.web_port if port is None else port), handler)


def serve(cfg: Config, bind: str | None = None, port: int | None = None) -> None:
    """Run until interrupted."""
    server = make_server(cfg, bind, port)
    event("web", bind=server.server_address[0], port=server.server_address[1])
    try:
        server.serve_forever()
    finally:
        server.server_close()
