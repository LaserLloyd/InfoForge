"""kiwix-serve: rootless-podman container lifecycle + the search/fetch client.

Two halves that both talk to the same service:

* the container half (``ensure``/``start``/``stop``/``status``/``recreate``)
  is a port of the ~/localwiki bash launcher.  Every podman call is a fixed
  argv list handed to subprocess — never a shell string.
* the HTTP half (``suggest``/``search``/``fetch_article``) is the client
  localwiki.py grew against a real kiwix-serve build.

The one non-obvious HTTP fact: **search uses format=xml only**.  This kiwix
build answers ``format=json`` with the HTML search *page*, so the JSON path
silently produced zero results; localwiki.py papered over that with a
try-json-then-xml dance.  Here we ask for the format that actually works.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import requests

from .config import Config, redact_url
from .errors import InfoForgeError
from .logging_ import note, warn

CONTAINER_NAME = "infoforge-kiwix"
#: Image repository.  The tag is the ``kiwix_image_tag`` config key (pinned by
#: default, never an implicit ``latest``); see :func:`image_ref`.
IMAGE = "ghcr.io/kiwix/kiwix-serve"

# kiwix-serve binds inside the container on this port; we publish it outward.
CONTAINER_PORT = 8080

SEARCH_TIMEOUT_S = 20
SUGGEST_TIMEOUT_S = 15
FETCH_TIMEOUT_S = 30
#: Read-only podman calls (exists/inspect/ps) are time-boxed; a wedged rootless
#: podman otherwise hangs status, doctor and the MCP tools.  Never applied to
#: run/start/stop/rm (an image pull can take minutes).
PODMAN_READ_TIMEOUT_S = 15.0


class KiwixError(InfoForgeError):
    """Container or HTTP failure that the caller cannot work around."""

    code = "container_failed"


class SearchFailedError(KiwixError):
    """The library could not be searched.

    Not the same thing as "the library has nothing on this": a caller that is
    told ``no_sources`` reports it as a fact about the archive.
    """

    code = "search_failed"


def image_ref(cfg: Config) -> str:
    """``ghcr.io/kiwix/kiwix-serve:<tag>`` for the configured tag."""
    return f"{IMAGE}:{cfg.kiwix_image_tag}"


def managed(cfg: Config) -> bool:
    """Is the kiwix-serve at ``kiwix_url`` the container this program runs?

    An explicit ``kiwix_url`` is somebody else's server unless it is exactly the
    address the container publishes.
    """
    if cfg.sources.get("kiwix_url", "derived") == "derived":
        return True
    parts = urllib.parse.urlparse(cfg.kiwix_url)
    return (parts.hostname in ("127.0.0.1", "localhost", cfg.kiwix_bind)
            and parts.port == cfg.kiwix_port and parts.path in ("", "/"))


def podman_available() -> bool:
    """True when a ``podman`` binary is on PATH.

    Without it the container half of InfoForge is simply unavailable, which is
    fine when ``kiwix_url`` points at a kiwix-serve you run yourself.
    """
    return shutil.which("podman") is not None


# --------------------------------------------------------------------- podman

def _podman(*args: str, check: bool = False,
            timeout: float | None = None) -> subprocess.CompletedProcess:
    """Run podman with a fixed argv (never shell=True).

    stdin is /dev/null: under ``infoforge-mcp`` (``status``/``doctor`` tools)
    stdin is the MCP protocol stream, and a child must never inherit it.
    """
    try:
        return subprocess.run(
            ["podman", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=check,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise KiwixError(
            f"podman did not answer in {timeout:g} s — a wedged rootless podman; "
            "try `podman system migrate` or restart the user session",
            code="podman_timeout",
        ) from None
    except FileNotFoundError:
        raise KiwixError(
            "podman is not installed or not on PATH — InfoForge runs kiwix-serve "
            "as a rootless podman container (or set kiwix_url to a kiwix-serve "
            "you run yourself)",
            code="podman_missing",
        ) from None


def container_state(name: str = CONTAINER_NAME) -> str:
    """``missing`` | ``running`` | ``exited`` | ``created`` | ``paused`` | ``unknown``."""
    exists = _podman("container", "exists", name, timeout=PODMAN_READ_TIMEOUT_S)
    if exists.returncode != 0:
        return "missing"
    got = _podman("inspect", "-f", "{{.State.Status}}", name,
                  timeout=PODMAN_READ_TIMEOUT_S)
    state = got.stdout.strip()
    return state or "unknown"


def _container_started_epoch(name: str = CONTAINER_NAME) -> float:
    """Epoch seconds the container was started at, 0.0 if unknown.

    podman emits e.g. ``2026-08-20 09:48:48.54468448 +0900 JST``: fractional
    seconds and a trailing timezone *name* that no stdlib parser accepts, so
    strip both before parsing (the bash launcher did the same with sed).
    """
    got = _podman("inspect", "-f", "{{.State.StartedAt}}", name,
                  timeout=PODMAN_READ_TIMEOUT_S)
    raw = got.stdout.strip()
    if not raw:
        return 0.0
    cleaned = re.sub(r"\.\d+", "", raw)
    cleaned = re.sub(r"\s+[A-Z]{2,5}$", "", cleaned).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(cleaned, fmt).timestamp()
        except ValueError:
            continue
    return 0.0


def _container_cmd(name: str = CONTAINER_NAME) -> list[str]:
    """The argv the container was created with (used to spot a ZIM-set change)."""
    got = _podman("inspect", "-f", "{{json .Config.Cmd}}", name,
                  timeout=PODMAN_READ_TIMEOUT_S)
    try:
        value = json.loads(got.stdout.strip() or "null")
    except ValueError:
        return []
    return [str(v) for v in value] if isinstance(value, list) else []


# ----------------------------------------------------------------- zim set

def zim_files(cfg: Config) -> list[str]:
    """Enabled ZIM filenames that actually exist in ``zim_dir``.

    A configured-but-absent file is a warning, not a failure: a half-finished
    download should not stop the archives you *do* have from being served.
    """
    out: list[str] = []
    for zim in cfg.enabled_zims:
        if (cfg.zim_dir / zim.file).is_file():
            out.append(zim.file)
        else:
            warn(f"enabled zim not found on disk, skipping: {cfg.zim_dir / zim.file}")
    return out


def newest_zim_mtime(cfg: Config) -> float:
    """Newest mtime among the .zim files in zim_dir (0.0 if none)."""
    newest = 0.0
    if not cfg.zim_dir.is_dir():
        return 0.0
    for path in cfg.zim_dir.glob("*.zim"):
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    return newest


def _run_args(cfg: Config, files: list[str]) -> list[str]:
    """Full `podman run` argv for a fresh container."""
    bind = cfg.kiwix_bind or "127.0.0.1"
    return [
        "run", "-d",
        "--name", CONTAINER_NAME,
        # kiwix-serve's image entrypoint needs to read the bind-mounted ZIMs;
        # rootless podman maps this back to the invoking user on the host.
        "--user", "root",
        "-p", f"{bind}:{cfg.kiwix_port}:{CONTAINER_PORT}",
        "-v", f"{cfg.zim_dir}:/data:z",
        image_ref(cfg),
        "-k",
        *[f"/data/{name}" for name in files],
    ]


def _serving_files(name: str = CONTAINER_NAME) -> list[str]:
    """ZIM filenames the existing container was told to serve."""
    return [
        arg.rsplit("/", 1)[-1]
        for arg in _container_cmd(name)
        if arg.startswith("/data/")
    ]


def _create(cfg: Config, files: list[str]) -> None:
    result = _podman(*_run_args(cfg, files))
    if result.returncode != 0:
        err = (result.stderr or result.stdout).strip()
        # Race: the container appeared between our existence check and this
        # run.  Starting the existing one is the right answer, not an error.
        if "already in use" in err or "already exists" in err:
            started = _podman("start", CONTAINER_NAME)
            if started.returncode == 0:
                return
            err = (started.stderr or started.stdout).strip()
        raise KiwixError(f"failed to create container {CONTAINER_NAME}: {err}",
                         code="container_failed")


def _ensure_image(cfg: Config) -> None:
    """Have the image locally BEFORE the old container is removed.

    ``podman run`` pulls a missing image, and a pull that fails after ``rm``
    leaves the machine with no library at all.
    """
    image = image_ref(cfg)
    if _podman("image", "exists", image, timeout=PODMAN_READ_TIMEOUT_S).returncode == 0:
        return
    note(f"pulling {image}")
    pulled = _podman("pull", image)
    if pulled.returncode != 0:
        raise KiwixError(
            f"cannot pull {image}: {(pulled.stderr or pulled.stdout).strip()}\n"
            "  The running container was left alone.",
            code="container_failed")


def recreate(cfg: Config) -> list[str]:
    """Force-remove and recreate the container; returns the served files."""
    files = zim_files(cfg)
    if not files:
        raise KiwixError(_no_zims_message(cfg), code="kiwix_no_zims")
    _ensure_image(cfg)
    _podman("rm", "-f", CONTAINER_NAME)
    _create(cfg, files)
    return files


def _no_zims_message(cfg: Config) -> str:
    return (
        f"no enabled .zim files found in {cfg.zim_dir}\n"
        "  Either the download has not finished, or no entry in the config's "
        "zims: list is enabled.\n"
        f"  Put a .zim in {cfg.zim_dir} and add it to zims: with enabled: true."
    )


def ensure(cfg: Config) -> dict:
    """Make sure a container serving exactly the enabled ZIM set is running.

    Recreates when the enabled-ZIM *set* changed or when a .zim is newer than
    the container's start time — kiwix-serve reads its file list once at
    startup and does not hot-reload, so a finished download is invisible until
    the container is rebuilt.  Returns a small action report for the caller.
    """
    cfg.zim_dir.mkdir(parents=True, exist_ok=True)
    files = zim_files(cfg)
    if not files:
        raise KiwixError(_no_zims_message(cfg), code="kiwix_no_zims")

    state = container_state()
    if state == "missing":
        _create(cfg, files)
        return {"action": "created", "state": "running", "files": files}

    started = _container_started_epoch()
    newest = newest_zim_mtime(cfg)
    served = _serving_files()

    if sorted(served) != sorted(files):
        recreate(cfg)
        return {"action": "recreated", "reason": "zim set changed",
                "state": "running", "files": files}
    if started and newest > started:
        recreate(cfg)
        return {"action": "recreated", "reason": "newer zim on disk",
                "state": "running", "files": files}

    if state == "running":
        return {"action": "none", "state": "running", "files": files}

    result = _podman("start", CONTAINER_NAME)
    if result.returncode != 0:
        raise KiwixError(
            f"failed to start container {CONTAINER_NAME}: "
            f"{(result.stderr or result.stdout).strip()}"
        )
    return {"action": "started", "state": "running", "files": files}


def start(cfg: Config) -> dict:
    return ensure(cfg)


def stop(cfg: Config | None = None) -> dict:
    state = container_state()
    if state == "missing":
        return {"action": "none", "state": "missing"}
    if state in ("exited", "stopped", "created"):
        return {"action": "none", "state": state}
    result = _podman("stop", CONTAINER_NAME)
    if result.returncode != 0:
        raise KiwixError(
            f"failed to stop container {CONTAINER_NAME}: "
            f"{(result.stderr or result.stdout).strip()}"
        )
    return {"action": "stopped", "state": "exited"}


def status(cfg: Config) -> dict:
    """Container state plus what it is actually serving (not what config wants)."""
    state = container_state()
    info = {
        "name": CONTAINER_NAME,
        "state": state,
        "kiwix_url": cfg.kiwix_public_url,
        "configured": zim_files(cfg) if cfg.zim_dir.is_dir() else [],
        "serving": _serving_files() if state != "missing" else [],
    }
    if state != "missing":
        ps = _podman(
            "ps", "-a", "--filter", f"name={CONTAINER_NAME}",
            "--format", "{{.Image}} | {{.Status}} | {{.Ports}}",
            timeout=PODMAN_READ_TIMEOUT_S,
        )
        info["ps"] = ps.stdout.strip()
    return info


# ------------------------------------------------------------------ HTTP side

@dataclass
class Hit:
    """One retrieval candidate."""

    url: str            # /content/<book>/<path>
    title: str
    snippet: str = ""
    from_suggest: bool = False
    score: float = 0.0
    phrase: str = ""    # the words of the question that /suggest resolved

    @property
    def key(self) -> str:
        """Dedupe identity: the content path, whatever its encoding.  Capitals count:
        "Iron maiden" and "Iron Maiden" are two articles."""
        return urllib.parse.unquote(self.url).rstrip("/")


def _norm(text: str) -> str:
    """Words without case and punctuation, in any script; "C++" is not "C"."""
    return re.sub(r"(?:(?!\+\+|#)[\W_])+", " ", text.lower()).strip()


def _title_spellings(phrase: str) -> list[str]:
    """The ways a title for ``phrase`` is usually written, most likely first.

    "black hole" -> "Black hole", "Black Hole"; "great wall of china" ->
    "Great wall of china", "Great Wall of China".
    """
    words = phrase.split()
    if not words:
        return []
    small = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "the", "to"}
    cased = " ".join(w if i and w.lower() in small else w[:1].upper() + w[1:]
                     for i, w in enumerate(words))
    first = " ".join([words[0][:1].upper() + words[0][1:], *words[1:]])
    return list(dict.fromkeys([first, cased]))


def lookup_titles(cfg: Config, books_name: str, phrase: str,
                  session: requests.Session | None = None,
                  errors: list[str] | None = None) -> list[Hit]:
    """The articles (or redirects) whose address *is* ``phrase``.

    Two when capitals tell two articles apart: for "iron maiden" both the
    device ("Iron maiden") and the band ("Iron Maiden").

    A Wikipedia archive stores every article under its title, so asking for it
    takes about a millisecond.  ``/suggest`` needs up to a second for a common
    word and lists so many longer titles that the plain one ("Microsoft") can
    be missing.  Archives with other addresses simply answer 404 here.
    """
    get = (session or requests).get
    found: list[Hit] = []
    for title in () if climbs(phrase) else _title_spellings(phrase):
        path = urllib.parse.quote(title.replace(" ", "_"), safe="")
        url = f"/content/{quote_book(books_name)}/{path}"
        try:
            resp = get(cfg.kiwix_url + url, timeout=SUGGEST_TIMEOUT_S, allow_redirects=False)
        except requests.exceptions.RequestException as exc:
            warn(f"title lookup failed for {phrase!r}: {exc}")
            if errors is not None:
                errors.append(f"title lookup: {type(exc).__name__}")
            return found
        if resp.status_code in (200, 301, 302, 303, 307, 308):
            found.append(Hit(url=url, title=title, from_suggest=True))
            continue
        if resp.status_code >= 500 and errors is not None:
            errors.append(f"title lookup: HTTP {resp.status_code}")
    return found


def _edge_punctuation(text: str) -> bool:
    """Does ``text`` start or end with a symbol ("."work, "***hole", "(= (x)")?"""
    first, last = text[:1], text[-1:]
    return not (first.isalnum() and (last.isalnum() or last in ")?!."))


def _title_fit(title: str, phrase: str) -> int | None:
    """How well a title answers to ``phrase`` (lower is better), or None.

    Exact spelling first, then the phrase with a capital first letter (how
    Wikipedia titles common nouns), then any capitalisation, then a match that
    ignores punctuation.  A title that only matches because its own leading or
    trailing symbols were ignored (".work", "% difference") is no match.
    """
    if title == phrase:
        return 0
    if title == phrase[:1].upper() + phrase[1:]:
        return 1
    if title.casefold() == phrase.casefold():
        return 2 if title.istitle() else 3
    if _norm(title) != _norm(phrase) or (_edge_punctuation(title)
                                         and not _edge_punctuation(phrase)):
        return None
    return 4


def suggest(cfg: Config, books_name: str, phrase: str,
            session: requests.Session | None = None,
            errors: list[str] | None = None) -> Hit | None:
    """Exact-title lookup via /suggest, or None.

    /suggest is a title *prefix* index.  Entries with ``"kind": "path"`` are
    real articles; ``"kind": "pattern"`` entries are the "containing ..."
    pseudo-results the web UI shows, and are useless to us.  Matching is
    punctuation-insensitive so the phrase "Nineteen Eighty Four" resolves the
    real title "Nineteen Eighty-Four".  A lookup that fails (as opposed to one
    that finds nothing) appends its reason to ``errors``.
    """
    if not _norm(phrase):
        return None
    errors = errors if errors is not None else []
    get = (session or requests).get
    try:
        resp = get(
            f"{cfg.kiwix_url}/suggest",
            params={"content": books_name, "term": phrase, "count": "25"},
            timeout=SUGGEST_TIMEOUT_S,
        )
    except requests.exceptions.RequestException as exc:
        warn(f"suggest failed for {phrase!r}: {exc}")
        errors.append(f"title lookup: {type(exc).__name__}")
        return None
    if resp.status_code != 200:
        errors.append(f"title lookup: HTTP {resp.status_code}")
        return None
    try:
        items = resp.json()
    except ValueError:
        errors.append("title lookup: the reply was not JSON")
        return None
    if not isinstance(items, list):
        return None
    best: tuple[int, Hit] | None = None
    for item in items:
        if not isinstance(item, dict) or item.get("kind") != "path":
            continue
        value = str(item.get("value") or "").strip()
        path = str(item.get("path") or "").strip()
        fit = _title_fit(value, phrase) if value and path else None
        if fit is not None and (best is None or fit < best[0]):
            best = (fit, Hit(url=f"/content/{books_name}/{path}", title=value,
                             from_suggest=True))
    return best[1] if best else None


def parse_search_xml(text: str, errors: list[str] | None = None) -> list[Hit]:
    """Parse kiwix-serve's XML (RSS 2.0) search response.

    Items carry a <title>, a <link> whose *text* is the article path
    (``/content/<book>/<Article_Path>``) and a <description> holding the
    highlighted snippet.  Atom-style <entry>/<link href=...> is accepted too,
    in case a future build switches formats.
    """
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        warn(f"could not parse search response as XML: {exc}")
        if errors is not None:
            errors.append("search: the reply was not XML")
        return []

    hits: list[Hit] = []
    for entry in root.iter():
        if entry.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        title = url = snippet = None
        for child in entry:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "title" and title is None:
                title = (child.text or "").strip()
            elif tag == "link" and url is None:
                href = (child.get("href") or "").strip()
                if href:
                    url = href
                elif (child.text or "").strip().startswith("/"):
                    url = child.text.strip()
            elif tag == "id" and url is None:
                url = (child.text or "").strip()
            elif tag in ("description", "summary", "content") and snippet is None:
                snippet = "".join(child.itertext()).strip()
        if url and title:
            hits.append(Hit(url=url, title=title, snippet=snippet or ""))
    return hits


def search(cfg: Config, books_name: str, pattern: str, limit: int,
           session: requests.Session | None = None,
           errors: list[str] | None = None) -> list[Hit]:
    """Full-text search one book.

    An empty list means "no match" only while ``errors`` stays empty: a search
    that could not run appends its reason there.

    ``format=xml`` is not a fallback here, it is the only format: this
    kiwix-serve build answers ``format=json`` with the HTML search page.
    ``books.name`` scopes the query to one book — without it kiwix-serve
    returns HTTP 400 as soon as two books in different languages are loaded.
    """
    errors = errors if errors is not None else []
    get = (session or requests).get
    try:
        resp = get(
            f"{cfg.kiwix_url}/search",
            params={
                "pattern": pattern,
                "format": "xml",
                "books.name": books_name,
                "pageLength": str(limit),
            },
            timeout=SEARCH_TIMEOUT_S,
        )
    except requests.exceptions.RequestException as exc:
        warn(f"search failed for book {books_name!r}: {exc}")
        errors.append(f"search of {books_name}: {type(exc).__name__}")
        return []
    if resp.status_code != 200:
        warn(f"search failed for book {books_name!r}: HTTP {resp.status_code}")
        errors.append(f"search of {books_name}: HTTP {resp.status_code}"
                      + (" (kiwix-serve does not serve that archive)"
                         if resp.status_code == 400 else ""))
        return []
    return parse_search_xml(resp.text, errors)


def url_root(cfg: Config) -> str:
    """The path prefix of ``kiwix_url`` (``""``, or e.g. ``/kiwix`` behind a proxy).

    kiwix-serve started with ``--urlRootLocation=/kiwix`` prefixes every link it
    returns with that root, so it has to come off before the book is read.
    """
    return urllib.parse.urlparse(cfg.kiwix_url).path.rstrip("/")


def split_content_path(result_url: str, root: str = "") -> tuple[str | None, list[str]]:
    """Split ``[<root>]/content/<book>/<path>`` into (book, [encoded path parts])."""
    url = result_url.strip()
    if url.startswith("http"):
        url = urllib.parse.urlparse(url).path
    if root and url.startswith(root + "/content/"):
        url = url[len(root):]
    if not url.startswith("/content/"):
        url = "/content/" + url.lstrip("/")
    parts = [p for p in url.split("/") if p]
    if len(parts) < 2 or parts[0] != "content":
        return None, []
    book = urllib.parse.unquote(parts[1])
    # unquote-then-quote each component so an already-encoded path from the
    # search response does not get double-encoded on the way back out.
    names = [urllib.parse.unquote(p) for p in parts[2:]]
    if any(climbs(name) for name in (book, *names)):
        return None, []             # an HTTP client would resolve it to another page
    return book, [urllib.parse.quote(name, safe="") for name in names]


def climbs(path: str) -> bool:
    """Does a decoded path hold a ``.`` or ``..`` step, which leaves the archive?"""
    return any(step in (".", "..") for step in path.replace("\\", "/").split("/"))


def quote_book(book: str) -> str:
    """Percent-encode a book name for use as ONE URL path segment.

    The book comes from a decoded search-result URL; unquoted, a ``%3F`` or
    ``%2F`` in it would turn into a query string or an extra path level when
    the URL is rebuilt.
    """
    return urllib.parse.quote(book, safe="")


def content_url(cfg: Config, result_url: str) -> str:
    """Human-clickable citation URL for a hit."""
    book, article = split_content_path(result_url, url_root(cfg))
    if book is None:
        return result_url
    return f"{cfg.kiwix_public_url}/content/{quote_book(book)}/{'/'.join(article)}"


def _decoded(resp: requests.Response) -> str:
    """The body as text. kiwix-serve sends article HTML as a bare
    ``text/html`` with no charset, and ``requests`` then falls back to
    ISO-8859-1 (RFC 2616), turning every non-ASCII letter into mojibake
    ("GalÃ¡pagos").  ZIM content is UTF-8, so a missing charset means UTF-8;
    a charset the server does declare is honoured."""
    if "charset" not in resp.headers.get("Content-Type", "").lower():
        resp.encoding = "utf-8"
    return resp.text


#: A page that only forwards to another one (kiwix keeps these for redirects
#: to a section); real articles are far larger.
_STUB_MAX_CHARS = 2000
_META_REFRESH = re.compile(
    r"""http-equiv=["']refresh["'][^>]*?url=['"]?([^"'#>]+)""", re.I)


@dataclass
class Page:
    """A fetched article: its markup and the address it was finally served from."""

    url: str
    html: str


def fetch_page(cfg: Config, result_url: str,
               session: requests.Session | None = None, *,
               errors: list[str] | None = None, _hops: int = 1) -> Page | None:
    """Fetch an article, following redirects to the article itself.

    Wikipedia archives are full of redirect titles ("AUSTRALIA", "Vaccines");
    kiwix-serve answers them with a 302, or with a tiny page that refreshes to
    the target.  ``Page.url`` is the target's ``/content/`` path, so the same
    article reached through two titles is recognised as one.
    """
    book, _ = split_content_path(result_url, url_root(cfg))
    got = _fetch(cfg, result_url, session, errors)
    if got is None or book is None:
        return None
    url, body = got
    stub = _META_REFRESH.search(body) if len(body) < _STUB_MAX_CHARS else None
    if stub and _hops > 0:
        path = urllib.parse.unquote(stub.group(1).strip())
        path = re.sub(r"^(?:\.{1,2}/)+", "", path)     # relative to the archive's root
        target = f"/content/{quote_book(book)}/{urllib.parse.quote(path)}"
        return fetch_page(cfg, target, session, errors=errors, _hops=_hops - 1)
    return Page(url=url, html=body)


def _fetch(cfg: Config, result_url: str, session: requests.Session | None,
           errors: list[str] | None = None) -> tuple[str, str] | None:
    """(served address, markup) of an article, or None.

    ``/raw/<book>/content/<path>`` first (no kiwix chrome around the text),
    then the rendered ``/content/<book>/<path>`` page, because /raw 404s on
    some builds and entry types.
    """
    book, article = split_content_path(result_url, url_root(cfg))
    if book is None:
        warn(f"skipping result with unexpected URL: {result_url}")
        return None
    encoded = "/".join(article)
    get = (session or requests).get
    quoted_book = quote_book(book)
    failed: list[str] = []          # reported only when no address worked
    for url in (
        f"{cfg.kiwix_url}/raw/{quoted_book}/content/{encoded}",
        f"{cfg.kiwix_url}/content/{quoted_book}/{encoded}",
    ):
        try:
            resp = get(url, timeout=FETCH_TIMEOUT_S)
        except requests.exceptions.RequestException as exc:
            warn(f"fetch failed for {redact_url(url)}: {type(exc).__name__}")
            failed.append(f"opening an article: {type(exc).__name__}")
            continue
        if resp.status_code == 404:
            continue
        if resp.status_code != 200:
            warn(f"fetch failed for {redact_url(url)}: HTTP {resp.status_code}")
            failed.append(f"opening an article: HTTP {resp.status_code}")
            continue
        kind = str((getattr(resp, "headers", None) or {}).get("Content-Type") or "text/html")
        if not re.search(r"text/|html|xml", kind, re.I):
            break                   # a picture or a PDF is not an article
        # A 302 ends on the target's /content/ page; the /raw address itself
        # (no redirect) says nothing new.
        served = urllib.parse.urlparse(str(getattr(resp, "url", "") or "")).path
        served = served.removeprefix(url_root(cfg))
        return (served if served.startswith("/content/") else result_url), _decoded(resp)
    if errors is not None:
        errors.extend(failed)
    warn(f"could not fetch article content for: {result_url}")
    return None


def fetch_article(cfg: Config, result_url: str,
                  session: requests.Session | None = None) -> str | None:
    """An article's raw markup, or None when it cannot be fetched."""
    got = _fetch(cfg, result_url, session)
    return got[1] if got else None


# ------------------------------------------------------------- the served books

@dataclass
class Book:
    """What kiwix-serve says about one archive it serves (its own catalog)."""

    name: str                   # the book name in /content/<name>/
    title: str = ""
    date: str = ""              # YYYY-MM-DD the archive was made
    articles: int = 0
    fulltext: bool | None = None


def parse_catalog(xml_text: str) -> list[Book]:
    """Books in an OPDS catalog that link to a ``/content/<book>`` page."""
    out: list[Book] = []
    for entry in ET.fromstring(xml_text).iter():
        if entry.tag.rsplit("}", 1)[-1] != "entry":
            continue
        fields: dict[str, str] = {}
        name = ""
        for child in entry:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "link":
                href = child.get("href") or ""
                if child.get("type") == "text/html" and "/content/" in href:
                    name = urllib.parse.unquote(href.split("/content/", 1)[1].strip("/"))
            else:
                fields.setdefault(tag, (child.text or "").strip())
        if not name:
            continue
        count = fields.get("articleCount", "")
        tags = fields.get("tags", "")
        fulltext = None
        if "_ftindex:" in tags:
            fulltext = "_ftindex:yes" in tags
        out.append(Book(name=name, title=fields.get("title", ""),
                        date=(fields.get("issued") or fields.get("updated") or "")[:10],
                        articles=int(count) if count.isdigit() else 0, fulltext=fulltext))
    return out


def books(cfg: Config, session: requests.Session | None = None) -> list[Book] | None:
    """The archives kiwix-serve is serving; None when it cannot say."""
    get = (session or requests).get
    try:
        resp = get(f"{cfg.kiwix_url}/catalog/v2/entries", params={"count": "-1"},
                   timeout=SUGGEST_TIMEOUT_S)
        if resp.status_code != 200:
            return None
        return parse_catalog(resp.text)
    except (requests.exceptions.RequestException, ET.ParseError):
        return None


def is_up(cfg: Config, session: requests.Session | None = None,
          timeout: float = 5) -> bool:
    """True when kiwix-serve answers at all (used by doctor/ensure).

    A refused connection returns at once; ``timeout`` bounds a server that
    accepts and then hangs.
    """
    get = (session or requests).get
    try:
        resp = get(f"{cfg.kiwix_url}/", timeout=timeout)
    except requests.exceptions.RequestException:
        return False
    return resp.status_code < 500


def zim_dir_listing(zim_dir: Path) -> list[str]:
    """Every .zim present on disk, sorted (for `infoforge zim list`)."""
    if not zim_dir.is_dir():
        return []
    return sorted(p.name for p in zim_dir.glob("*.zim"))
