"""The library API: every InfoForge operation as a function returning plain dicts.

The CLI (:mod:`infoforge.cli`) is a thin printer over these functions, and the
MCP server and the DisPatch add-on call them directly, so all three surfaces
see the same behaviour, the same JSON shapes and the same error catalog.

Conventions
-----------
* Blocking calls (``requests``).  From async code use ``asyncio.to_thread``.
* ``config`` is a path (or None for the default resolution); ``cfg`` is an
  already-loaded :class:`~infoforge.config.Config` (skips the file read).
* :func:`search`, :func:`status`, :func:`zim_list`, :func:`zim_check_update`,
  :func:`config_show` raise :class:`~infoforge.errors.InfoForgeError` on failure
  (``exc.code`` / ``exc.exit_code`` / ``errors.error_info(exc)``).
* :func:`ask` never raises an InfoForgeError: every outcome, including exit
  3/5/6, is a result envelope with ``ok``, ``exit_code``, ``reason``, ``sources``
  and, on failure, ``error: {code, message, fix, docs}`` — exit 5 still carries
  the sources that were found.
* :func:`search` and :func:`ask` only create or recreate the kiwix container
  when called with ``ensure=True``.  The default for ``search`` is ``False``:
  a caller on a deadline (the DisPatch add-on time-boxes itself to 12 s) must
  never wait on podman.
"""

from __future__ import annotations

import time
import traceback
import urllib.parse
from collections.abc import Callable
from pathlib import Path

import requests

from . import answer as answer_mod
from . import config as config_mod
from . import corpus as corpus_mod
from . import doctor as doctor_mod
from . import extract, kiwix, retrieve, settings_schema, staleness
from . import keys as keys_mod
from .config import Config
from .deadline import BoundedSession
from .errors import (
    EXIT_CITATION,
    EXIT_NOT_IN_SOURCES,
    EXIT_OK,
    REASON_BY_EXIT,
    REASON_OTHER,
    InfoForgeError,
    InternalError,
    NoGroundingError,
    error_info,
    info_for_code,
)
from .logging_ import event, note, question_fields
from .textnorm import clean_line

CATALOG_URL = corpus_mod.CATALOG_URL

#: How long `--no-ensure` waits for a kiwix-serve that accepts and then hangs.
#: A dead one (connection refused) answers instantly.
NO_ENSURE_PROBE_S = 2.0

CC_BY_SA_URL = "https://creativecommons.org/licenses/by-sa/4.0/"

Notify = Callable[[str], None] | None


# ------------------------------------------------------------------- helpers

def load_cfg(config: str | None = None, cfg: Config | None = None) -> Config:
    """``cfg`` if given, else the config at ``config`` (default resolution)."""
    return cfg if cfg is not None else config_mod.load(config)


def check_max_articles(max_articles: int | None) -> None:
    """Reject a ``max_articles`` override below 1 (None means "use the config").

    Without this a 0 silently meant "the config value" and a negative number
    retrieved nothing, which surfaced as ``no_sources`` -- a caller (or an MCP
    client told to treat ``no_sources`` as a real answer) would report that the
    library lacks the topic when the request itself was wrong.
    """
    if max_articles is None:
        return
    if isinstance(max_articles, bool) or not isinstance(max_articles, int) or max_articles < 1:
        raise InfoForgeError(f"max_articles must be an integer >= 1, got {max_articles!r}",
                             code="usage_error")


#: A question, not a document.  Longer input is refused on every surface.
MAX_QUESTION_CHARS = 4000


def check_question(question: object, verb: str) -> str:
    """The question as clean text, or a usage error (never a crash, never a guess)."""
    if not isinstance(question, str):
        raise InfoForgeError(f"{verb} needs text, got {type(question).__name__}",
                             code="usage_error")
    # One printable line: no control characters, no half of an emoji.
    text = clean_line(question)
    if not text:
        what = "query" if verb == "search" else "question"
        raise InfoForgeError(f'{verb} needs a {what}: infoforge {verb} "..."',
                             code="usage_error")
    if len(text) > MAX_QUESTION_CHARS:
        raise InfoForgeError(
            f"the question has {len(text):,} characters; at most {MAX_QUESTION_CHARS:,} are "
            "accepted. Ask about one thing in a few words.", code="usage_error")
    return text


def ensure_kiwix(cfg: Config, session: requests.Session | None = None,
                 notify: Notify = None) -> None:
    """Make sure kiwix-serve answers, starting the container only if needed.

    Checking HTTP first means a kiwix started by systemd, by hand, or by
    another tool (or one you run on another machine) is left alone — podman is
    only touched when nothing responds.
    """
    if kiwix.is_up(cfg, session=session):
        return
    if not kiwix.podman_available():
        raise kiwix.KiwixError(
            f"nothing answers at {cfg.kiwix_public_url} and podman is not installed to start "
            "kiwix-serve",
            code="kiwix_unreachable",
        )
    result = kiwix.ensure(cfg)      # may pull an image: that is not lookup time
    _restart_clock(session, cfg.kiwix_timeout_s)
    if result["action"] != "none":
        (notify or note)(
            f"kiwix container {result['action']}: serving {', '.join(result['files'])}")
    # kiwix-serve needs a moment to bind after a create/start.
    for _ in range(20):
        if kiwix.is_up(cfg, session=session):
            return
        time.sleep(0.5)
    raise kiwix.KiwixError(
        f"kiwix container is {result['state']} but nothing answers at {cfg.kiwix_public_url}\n"
        "  Check `infoforge serve status` and `podman logs infoforge-kiwix`.",
        code="kiwix_unreachable",
    )


def require_kiwix(cfg: Config, session: requests.Session | None = None) -> None:
    """Fail fast (no podman, no waiting) when kiwix-serve does not answer."""
    if not kiwix.is_up(cfg, session=session, timeout=NO_ENSURE_PROBE_S):
        raise kiwix.KiwixError(
            f"kiwix-serve does not answer at {cfg.kiwix_public_url}\n"
            "  Start it with `infoforge serve start`, or point kiwix_url at a running "
            "kiwix-serve.",
            code="kiwix_unreachable",
        )


def _licensed(cfg: Config, sources: list[retrieve.Source]) -> list[tuple[retrieve.Source, str]]:
    return [(s, cfg.license_for_url(s.url)) for s in sources]


def _origin(source: retrieve.Source) -> dict:
    return {"archive": source.archive, "archive_date": source.archive_date}


def source_rows(cfg: Config, sources: list[retrieve.Source],
                cited: list[str] | None = None) -> list[dict]:
    """The ``sources`` rows of an ``ask`` envelope; ``cited`` = titles the answer names."""
    return [{"title": s.title, "url": s.url, "score": s.score, "license": lic,
             "excerpt": s.excerpt, **_origin(s),
             **({} if cited is None else {"cited": s.title in cited})}
            for s, lic in _licensed(cfg, sources)]


def attribution(cfg: Config, sources: list[retrieve.Source]) -> str:
    """The attribution line for the sources an answer was built from."""
    return attribution_for(cfg, [{"title": s.title, "url": s.url} for s in sources])


def attribution_for(cfg: Config, rows: list[dict]) -> str:
    """Attribution for ``rows`` (dicts with ``title`` and ``url``).

    Wikipedia-family text is CC BY-SA 4.0, which requires credit and a link to
    the licence; the per-article contributor list is each article's history
    page on the project it came from.  A ZIM with no known licence is reported
    as such rather than silently attributed.
    """
    by_license: dict[str, list[str]] = {}
    wikimedia: dict[str, bool] = {}
    for row in rows:
        lic = cfg.license_for_url(row["url"])
        by_license.setdefault(lic, []).append(row["title"])
        # Other CC BY-SA archives (Stack Exchange, your own) are not Wikipedia.
        wikimedia[lic] = wikimedia.get(lic, True) and cfg.is_wikimedia_url(row["url"])
    parts = []
    for lic, titles in by_license.items():
        names = ", ".join(titles)
        if lic == config_mod.LICENSE_UNKNOWN:
            parts.append(f"{names}: licence unknown (check the ZIM's metadata before reuse).")
        elif lic.upper().startswith("CC BY-SA") and wikimedia[lic]:
            parts.append(f"{names}: from Wikipedia and sister projects, licensed {lic} "
                         f"({CC_BY_SA_URL}); contributors are credited in each article's "
                         "page history.")
        else:
            parts.append(f"{names}: licensed {lic}.")
    return " ".join(parts)


def _restart_clock(session, seconds: float) -> None:
    """A new time limit for the next step (a caller's own session has none)."""
    if isinstance(session, BoundedSession):
        session.limit_to(seconds)


def failure(exc: BaseException, **extra) -> dict:
    """The envelope of a failed call: one shape for the CLI, MCP and the API.

    A crash inside InfoForge is ``internal_error`` with the place, not a
    traceback, and never the text of a request (it may hold a password).
    """
    if not isinstance(exc, InfoForgeError):
        where = traceback.extract_tb(exc.__traceback__)[-1:]
        at = f" at {Path(where[0].filename).name}:{where[0].lineno}" if where else ""
        event("crash", error_type=type(exc).__name__, at=at)
        exc = InternalError(f"InfoForge hit an unexpected error: {type(exc).__name__}{at}")
    return {"ok": False, "exit_code": exc.exit_code,
            "reason": REASON_BY_EXIT.get(exc.exit_code, REASON_OTHER),
            "error": error_info(exc), **extra}


# -------------------------------------------------------------------- search

def search(question: str, *, max_articles: int | None = None, text: bool = False,
           ensure: bool = False, config: str | None = None, cfg: Config | None = None,
           session: requests.Session | None = None) -> dict:
    """Retrieval only.  Returns ``{"query": ..., "sources": [{title, url, score, chars[, text]}]}``.

    This is exactly the document ``infoforge search --json [--text]`` prints.
    Raises :class:`~infoforge.errors.InfoForgeError` (``no_sources`` -> exit 3,
    ``kiwix_unreachable`` -> exit 2, ...).  With ``ensure=False`` (the default
    here) a dead kiwix is a fast error, never a container start.
    """
    cfg = load_cfg(config, cfg)
    question = check_question(question, "search")
    check_max_articles(max_articles)
    session = session or BoundedSession(cfg.kiwix_timeout_s)
    if ensure:
        ensure_kiwix(cfg, session=session)
        _restart_clock(session, cfg.kiwix_timeout_s)
    else:
        require_kiwix(cfg, session=session)
    sources = retrieve.retrieve(cfg, question, max_articles=max_articles, session=session)
    if not sources:
        raise NoGroundingError(f"no sources found for {question!r}")
    event("search", **question_fields(question, cfg.log_questions), sources=len(sources))

    rows = []
    for s in sources:
        row = {"title": s.title, "url": s.url, "score": s.score, "chars": len(s.text),
               "excerpt": s.excerpt, **_origin(s), "truncated": s.truncated}
        if text:
            # The extracted article text itself (already cut to max_chars
            # around the question's keywords), for a caller that answers with
            # its own model instead of `ask`.
            row["text"] = s.text
        rows.append(row)
    out = {"query": question, "sources": rows,
           "time_sensitive": staleness.is_time_sensitive(question)}
    if getattr(sources, "errors", None):
        out["search_errors"] = sources.errors
    return out


# ---------------------------------------------------------------------- read

#: Most text one ``read`` returns; ask again from ``next_offset`` for more.
MAX_READ_CHARS = 50_000


def read(article: str, *, offset: int = 0, max_chars: int | None = None,
         ensure: bool = False, config: str | None = None, cfg: Config | None = None,
         session: requests.Session | None = None) -> dict:
    """One article's text from ``offset``, by exact title or by a result's URL.

    ``search`` returns extracts around the query; this gets the rest.  Only the
    path of a URL is used, and only for a configured archive, so it cannot be
    pointed at another server.  ``next_offset`` is None at the end.
    """
    article = check_question(article, "read")
    cfg = load_cfg(config, cfg)
    for name, value, low in (("offset", offset, 0), ("max_chars", max_chars or 1, 1)):
        if isinstance(value, bool) or not isinstance(value, int) or value < low:
            raise InfoForgeError(f"{name} must be an integer >= {low}, got {value!r}",
                                 code="usage_error")
    session = session or BoundedSession(cfg.kiwix_timeout_s)
    if ensure:
        ensure_kiwix(cfg, session=session)
        _restart_clock(session, cfg.kiwix_timeout_s)
    else:
        require_kiwix(cfg, session=session)

    errors: list[str] = []
    hits = _find_article(cfg, article, session, errors)
    page = kiwix.fetch_page(cfg, hits[0].url, session=session, errors=errors) if hits else None
    if page is None:
        if errors:
            raise kiwix.SearchFailedError("the article could not be looked up, so it may well "
                                          "exist: " + "; ".join(dict.fromkeys(errors)))
        raise NoGroundingError(f"no article is called {article[:200]!r}; `search` finds "
                               "articles by their content", code="article_not_found")
    text = extract.article_text(page.html)
    if offset and offset >= len(text):
        raise InfoForgeError(f"offset {offset} is past the end of the article "
                             f"({len(text)} characters)", code="usage_error")
    piece = extract.clip(text[offset:], min(max_chars or cfg.max_chars, MAX_READ_CHARS))
    end = offset + len(piece)
    url = kiwix.content_url(cfg, page.url)
    book = kiwix.split_content_path(page.url, kiwix.url_root(cfg))[0]
    row = {"title": extract.page_title(page.html) or hits[0].title, "url": url}
    event("read", chars=len(piece))
    return {**row, "text": piece, "offset": offset,
            "next_offset": end if end < len(text) else None, "total_chars": len(text),
            "archive": next((z.name for z in cfg.enabled_zims if z.books_name == book), book),
            "archive_date": next((b.date for b in kiwix.books(cfg, session=session) or []
                                  if b.name == book), None) or None,
            "license": cfg.license_for_url(url), "attribution": attribution_for(cfg, [row])}


def _find_article(cfg: Config, article: str, session, errors: list[str]) -> list[kiwix.Hit]:
    if article.startswith(("http://", "https://", "/content/")):
        book, path = kiwix.split_content_path(article, kiwix.url_root(cfg))
        if not path or book not in {z.books_name for z in cfg.enabled_zims}:
            raise InfoForgeError("that is not the address of an article in a configured archive",
                                 code="usage_error",
                                 fix="Pass a url from a `search` result, or the exact title.")
        return [kiwix.Hit(url=f"/content/{kiwix.quote_book(book)}/{'/'.join(path)}",
                          title=urllib.parse.unquote(path[-1]).replace("_", " "))]
    for zim in cfg.enabled_zims:
        named = kiwix.lookup_titles(cfg, zim.books_name, article, session=session, errors=errors)
        guess = None if named else kiwix.suggest(cfg, zim.books_name, article, session=session,
                                                 errors=errors)
        if named or guess:
            return named or [guess]
    return []


# ----------------------------------------------------------------------- ask

def _envelope(cfg: Config | None, exit_code: int, question: str,
              sources: list[retrieve.Source], error: dict | None = None,
              named: list[str] | None = None, **extra) -> dict:
    out: dict = {
        "ok": exit_code == EXIT_OK,
        "exit_code": exit_code,
        "reason": REASON_BY_EXIT.get(exit_code, REASON_OTHER),
        "question": question,
        **extra,
    }
    if error is not None:
        out["error"] = error
    if cfg is not None:
        out["sources"] = source_rows(cfg, sources, named)
        if sources:
            out["attribution"] = attribution(cfg, sources)
    else:
        out["sources"] = [{"title": s.title, "url": s.url, "score": s.score} for s in sources]
    return out


def ask(question: str, *, strict: bool = True, max_articles: int | None = None,
        ensure: bool = True, config: str | None = None, cfg: Config | None = None,
        session: requests.Session | None = None, notify: Notify = None) -> dict:
    """The whole pipeline.  Always returns the result envelope (see module doc).

    An answer that cites none of its sources is refused (exit 4, ``uncited``)
    unless ``strict`` is False.
    """
    sources: list[retrieve.Source] = []
    loaded: Config | None = cfg
    try:
        question = check_question(question, "ask")
        loaded = load_cfg(config, cfg)
        return _ask(loaded, question, sources, strict=strict, max_articles=max_articles,
                    ensure=ensure, session=session, notify=notify)
    except Exception as exc:
        # Not the whole of an over-long or odd question: an error stays readable.
        shown = clean_line(str(question)[:200])
        failed = failure(exc)
        return _envelope(loaded, failed["exit_code"], shown, sources, error=failed["error"])


def _ask(cfg: Config, question: str, sources: list[retrieve.Source], *, strict: bool,
         max_articles: int | None, ensure: bool, session: requests.Session | None,
         notify: Notify) -> dict:
    check_max_articles(max_articles)

    # One session for the whole run: retrieval makes a dozen-plus HTTP calls
    # to the same two hosts, and per-call connections add up.
    session = session or BoundedSession(cfg.kiwix_timeout_s)
    if ensure:
        ensure_kiwix(cfg, session=session, notify=notify)
        _restart_clock(session, cfg.kiwix_timeout_s)
    else:
        require_kiwix(cfg, session=session)
    found = retrieve.retrieve(cfg, question, max_articles=max_articles, session=session)
    sources.extend(found)
    failed = {"search_errors": found.errors} if getattr(found, "errors", None) else {}
    if not sources:
        raise NoGroundingError(
            f"no sources found for {question!r}\n"
            f"  Tried {len(cfg.enabled_zims)} enabled ZIM(s) via {cfg.kiwix_public_url}.\n"
            "  Try fewer/plainer keywords, or check `infoforge doctor`."
        )
    qfields = question_fields(question, cfg.log_questions)
    titles = {"titles": [s.title for s in sources]} if cfg.log_questions else {}
    event("retrieve", **qfields, sources=len(sources), **titles)
    if notify:
        notify(f"grounding on {len(sources)} article(s)")

    # Exit 5 (every LLM down) propagates as LLMUnreachableError; `ask` turns it
    # into an envelope that still lists the sources, so the run is not a total
    # loss.
    _restart_clock(session, cfg.answer_limit_s)
    result = answer_mod.answer_question(cfg, question, sources, session=session)

    # Order matters: a NOT_IN_SOURCES reply usually names a title ("Eiffel
    # Tower does not mention..."), so it passes the citation check — the
    # verdict must be decided first, under strict or not.
    if result.not_in_sources and failed:
        # Part of the library was never searched, so its silence proves nothing.
        raise kiwix.SearchFailedError(
            "the articles that could be found do not answer this, but part of the search "
            "failed: " + "; ".join(failed["search_errors"])
            + "\n  This says nothing about whether the library covers the topic. "
              "Run `infoforge doctor`.")
    if result.not_in_sources:
        code = EXIT_NOT_IN_SOURCES
    elif result.uncited and strict:
        code = EXIT_CITATION
    else:
        code = EXIT_OK

    # Titles reveal the topic as surely as the question does: counts only,
    # unless the owner opted in to question logging.
    cited = {"cited": result.cited} if cfg.log_questions else {"cited_n": len(result.cited)}
    event("ask", **qfields, model_id=result.endpoint.model_id, **cited,
          uncited=result.uncited, verdict=result.verdict,
          verdict_source=result.verdict_source, exit_code=code)

    error = None
    if code == EXIT_NOT_IN_SOURCES:
        error = info_for_code("not_in_sources")
    elif code == EXIT_CITATION:
        error = info_for_code("uncited")
    text, current = result.text, staleness.is_time_sensitive(question)
    if current and code == EXIT_OK:
        # In the text itself: an agent often passes on nothing else.
        used = [s for s in sources if s.title in result.cited] or sources
        text = staleness.as_of(text, [s.archive_date for s in used])
    return _envelope(
        cfg, code, question, sources, error=error,
        named=None if code == EXIT_NOT_IN_SOURCES else result.cited,
        answer=text,
        time_sensitive=current,
        answer_truncated=result.truncated,
        citation_problems=result.citation_problems,
        verdict=result.verdict,
        verdict_source=result.verdict_source,
        model_id=result.endpoint.model_id,
        cited=result.cited,
        uncited=result.uncited,
        unsupported_numbers=result.unsupported_numbers,
        **failed,
    )


# -------------------------------------------------------------------- status

def status(*, config: str | None = None, cfg: Config | None = None,
           session: requests.Session | None = None) -> dict:
    """Container state, what it serves, and whether kiwix answers.

    Works without podman (``state: "unavailable"``): a bring-your-own
    kiwix-serve install has no container to report on.
    """
    cfg = load_cfg(config, cfg)
    try:
        if not kiwix.podman_available():
            raise kiwix.KiwixError("podman is not installed", code="podman_missing")
        info = kiwix.status(cfg)
        info["podman"] = True
    except kiwix.KiwixError as exc:
        if exc.code != "podman_missing":
            raise
        info = {
            "name": kiwix.CONTAINER_NAME,
            "state": "unavailable",
            "kiwix_url": cfg.kiwix_public_url,
            "configured": kiwix.zim_files(cfg) if cfg.zim_dir.is_dir() else [],
            "serving": [],
            "podman": False,
        }
    info["kiwix_responding"] = kiwix.is_up(cfg, session=session)
    served = kiwix.books(cfg, session=session) if info["kiwix_responding"] else None
    info["archives"] = [{"name": b.name, "date": b.date or None, "articles": b.articles}
                        for b in served or []]
    return info


# -------------------------------------------------------------------- doctor

def doctor(*, config: str | None = None,
           session: requests.Session | None = None) -> dict:
    """Run every health check; returns ``{"ok": bool, "checks": [...]}`` (never raises)."""
    report = doctor_mod.run(config, session=session)
    event("doctor", ok=report.ok)
    return report.to_dict()


# ----------------------------------------------------------------------- zim

def zim_list(*, config: str | None = None, cfg: Config | None = None) -> dict:
    """The configured ZIMs, whether each exists on disk, and any unregistered files."""
    cfg = load_cfg(config, cfg)
    on_disk = set(kiwix.zim_dir_listing(cfg.zim_dir))
    rows = []
    for zim in cfg.zims:
        rows.append({"file": zim.file, "name": zim.name, "enabled": zim.enabled,
                     "present": zim.file in on_disk})
    for name in sorted(on_disk - {z.file for z in cfg.zims}):
        rows.append({"file": name, "name": "(not in config)", "enabled": False,
                     "present": True})
    return {"zim_dir": str(cfg.zim_dir), "zims": rows}


def zim_check_update(*, config: str | None = None, cfg: Config | None = None) -> dict:
    """Ask library.kiwix.org whether a newer dump exists.  REPORT ONLY.

    Downloads nothing.  ``newer_available`` is True, False, or None when it
    cannot be told (the catalogue does not list the archive, or its own date is
    unknown).
    """
    cfg = load_cfg(config, cfg)
    results = []
    for zim in cfg.zims:
        row = corpus_mod.check_update(cfg, zim)
        row.pop("_release", None)
        results.append(row)
    return {"checked": results}


def zim_update(file: str | None = None, *, keep_previous: bool = False,
               repair: bool = False, config: str | None = None, cfg: Config | None = None,
               notify: Notify = None) -> dict:
    """Download, verify and switch to the newest dump (see :mod:`infoforge.corpus`).

    Without ``file``, every enabled archive.  Raises ``update_failed`` with the
    old archive still in service.
    """
    cfg = load_cfg(config, cfg)
    names = [z.file for z in cfg.enabled_zims if file is None or z.file == file]
    if not names:
        raise InfoForgeError(f"no enabled archive is called {file!r}" if file
                             else "no archive is enabled", code="usage_error")
    results, failures = [], []
    for name in names:
        # Read the config again each time: an update may have renamed an entry.
        cfg = config_mod.load(cfg.path) if cfg.path and (results or failures) else cfg
        zim = next(z for z in cfg.zims if z.file == name)
        try:
            results.append(corpus_mod.update(cfg, zim, keep_previous=keep_previous,
                                             repair=repair, notify=notify))
        except corpus_mod.UpdateError as exc:   # the other archives still get their turn
            failures.append(f"{name}: {exc}")
    if failures:
        raise corpus_mod.UpdateError("\n".join(failures))
    return {"updated": results}


def zim_verify(*, config: str | None = None, cfg: Config | None = None) -> dict:
    """Read every enabled archive in full and compare it with its own checksum."""
    cfg = load_cfg(config, cfg)
    rows = []
    for zim in cfg.enabled_zims:
        fault = corpus_mod.check_content(cfg.zim_dir / zim.file)
        rows.append({"file": zim.file, "ok": not fault, "problem": fault or None})
    return {"ok": all(r["ok"] for r in rows) and bool(rows), "archives": rows}


# -------------------------------------------------------------------- health

def health(*, fix: bool = False, config: str | None = None, cfg: Config | None = None,
           session: requests.Session | None = None, notify: Notify = None) -> dict:
    """Does the library answer?  See :func:`infoforge.corpus.health`."""
    cfg = load_cfg(config, cfg)
    report = corpus_mod.health(cfg, fix=fix, session=session, notify=notify)
    event("health", ok=report["ok"], problems=len(report["problems"]))
    return report


# ---------------------------------------------------------------------- keys

def keys_status(*, config: str | None = None, cfg: Config | None = None) -> dict:
    """Every key by name, where it is set and whether it works.  Never a value."""
    return {"keys": keys_mod.status(load_cfg(config, cfg))}


# -------------------------------------------------------------------- config

def config_show(*, config: str | None = None, cfg: Config | None = None) -> dict:
    """The effective configuration, each value with its source; secrets redacted."""
    return config_mod.show(load_cfg(config, cfg))


def config_schema() -> dict:
    """The JSON Schema for the config file (also what `config schema --json` prints)."""
    return settings_schema.json_schema()


__all__ = [
    "ask", "attribution", "attribution_for", "config_schema", "config_show", "doctor", "ensure_kiwix",
    "failure", "health", "keys_status", "read", "require_kiwix", "search", "status", "zim_check_update",
    "zim_list", "zim_update", "zim_verify",
]
