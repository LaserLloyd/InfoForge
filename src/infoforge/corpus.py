"""The archives themselves: are they whole, are they current, do they answer?

Three jobs, all of them about failures that look like success:

* :func:`check_file` reads a ZIM's header, so a truncated or half-downloaded
  file is noticed before kiwix-serve quietly leaves it out;
* :func:`probe` opens random articles and looks them up again through the
  search, so "the server answers" is not mistaken for "the library works";
* :func:`update` replaces an archive with the newest dump: download next to it,
  verify the published SHA-256, swap, restart, probe, and put the old archive
  back if the new one does not answer.

Nothing here runs unless it is asked to: a dump can be 50 GB or more.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import struct
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

import requests
import yaml

from . import kiwix
from .config import Config, Zim
from .errors import InfoForgeError
from .extract import article_text, page_title
from .logging_ import event, log_path, note

CATALOG_URL = "https://library.kiwix.org/catalog/v2/entries"
#: Archives and their checksums are only ever taken from this domain.
DOWNLOAD_DOMAIN = "kiwix.org"

_DATE_RE = re.compile(r"(\d{4})-(\d{2})")
_DATED_NAME = re.compile(r"_(\d{4}-\d{2})$")
#: Free space that must remain on the disk after a download.
SPARE_BYTES = 5 * 1024**3
#: Below this a running download gives its space back: a full disk stops more than us.
LOW_BYTES = 1024**3
TRIES_WITHOUT_PROGRESS = 3
RETRY_WAIT_S = 20
CHUNK = 4 * 1024 * 1024
#: A new dump with fewer articles than this share of the old one is refused.
MIN_ARTICLE_SHARE = 0.8
#: How long `health` waits for an update that is switching archives right now.
SWITCH_WAIT_S = 180
RESTART_EVERY_S = 6 * 3600

Notify = Callable[[str], None] | None


class UpdateError(InfoForgeError):
    code = "update_failed"


# ------------------------------------------------------------------- the file

_ZIM_MAGIC = 72173914
_HEADER = struct.Struct("<IHH16sIIQQQQIIQ")


def check_file(path: Path) -> str:
    """"" when the file is a whole ZIM, else what is wrong with it.

    The header says where the archive's trailing checksum stands, which must be
    exactly 16 bytes before the end: a download that stopped early fails here.
    Instant, however large the file.
    """
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            raw = fh.read(_HEADER.size)
    except OSError as exc:
        return f"cannot be read ({type(exc).__name__})"
    if len(raw) < _HEADER.size:
        return "is not a ZIM archive (too short)"
    fields = _HEADER.unpack(raw)
    if fields[0] != _ZIM_MAGIC:
        return "is not a ZIM archive (wrong file type)"
    if fields[12] + 16 != size:
        return (f"is incomplete: {size:,} bytes on disk, the archive says "
                f"{fields[12] + 16:,}")
    return ""


def check_content(path: Path) -> str:
    """"" when the archive's own MD5 matches its content (reads the whole file)."""
    problem = check_file(path)
    if problem:
        return problem
    digest = hashlib.md5(usedforsecurity=False)
    try:
        left = path.stat().st_size - 16
        with open(path, "rb") as fh:
            while left:
                block = fh.read(min(CHUNK, left))
                if not block:
                    return "ended early while it was read"
                digest.update(block)
                left -= len(block)
            return "" if fh.read(16) == digest.digest() else \
                "is damaged: its content does not match its own checksum"
    except OSError as exc:       # a bad sector, or the file system's own checksum
        return f"cannot be read in full ({exc.strerror or type(exc).__name__})"


# -------------------------------------------------------------------- the probe

def probe(cfg: Config, book: str, session: requests.Session | None = None,
          tries: int = 6) -> str:
    """"" when random articles open and the search finds them again, else the problem.

    Works for an archive in any language, because the archive itself supplies
    the questions.
    """
    get = (session or requests).get
    opened = found = 0
    problems: list[str] = []
    for _ in range(tries):
        try:
            resp = get(f"{cfg.kiwix_url}/random", params={"content": book},
                       timeout=kiwix.SUGGEST_TIMEOUT_S, allow_redirects=False)
        except requests.exceptions.RequestException as exc:
            return f"kiwix-serve does not answer ({type(exc).__name__})"
        where = urllib.parse.urlparse(resp.headers.get("Location", "")).path
        if resp.status_code not in (301, 302, 303, 307, 308) or "/content/" not in where:
            problems.append(f"HTTP {resp.status_code} for a random article")
            continue
        failed = len(problems)
        page = kiwix.fetch_page(cfg, where.removeprefix(kiwix.url_root(cfg)), session=session,
                                errors=problems)
        if page is None or not article_text(page.html):
            if len(problems) == failed:
                problems.append("a random article opened empty")
            continue
        opened += 1
        title = page_title(page.html) or urllib.parse.unquote(
            where.rsplit("/", 1)[-1]).replace("_", " ")
        words = [w for w in re.findall(r"[^\W_]+", title) if len(w) > 2]
        if words and kiwix.search(cfg, book, " ".join(words[:4]), 5, session=session,
                                  errors=problems):
            found += 1
        if opened >= 2 and found >= 2:
            return ""
    if not opened:
        return "no random article could be opened" + (f" ({problems[0]})" if problems else "")
    if not found:
        return "articles open, but the full-text search finds none of them" \
            + (f" ({problems[0]})" if problems else "")
    return "" if opened >= tries // 2 else \
        f"only {opened} of {tries} random articles opened ({problems[0]})"


# ------------------------------------------------------------------- the health

def age_days(day: str, today: date | None = None) -> int | None:
    try:
        made = datetime.strptime(day[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return ((today or date.today()) - made).days


def health(cfg: Config, *, fix: bool = False, session: requests.Session | None = None,
           notify: Notify = None) -> dict:
    """Does the library answer?  ``{"ok", "problems", "warnings", "fixed", "archives"}``.

    Only retrieval counts: a chat model that is away is not a fault here.  With
    ``fix`` the things this machine can put right by itself are put right: a
    stopped or stale container, and an update that was cut off mid-switch.
    """
    report = _health(cfg, session)
    if not report["ok"]:
        # An update takes the library away for the seconds it needs to switch.
        # Wait for that to end and look again, rather than report it or, worse,
        # repair files that are being moved.
        try:
            with _lock(cfg, "switch", wait=SWITCH_WAIT_S):
                report = _health(cfg, session)
                if fix and not report["ok"]:
                    report = _repair(cfg, report, session)
        except UpdateError as exc:
            report["problems"].append(str(exc))
    return {k: v for k, v in report.items() if not k.startswith("_")}


def _repair(cfg: Config, report: dict, session: requests.Session | None) -> dict:
    fixed: list[str] = []
    try:
        undone = _finish_interrupted(cfg)
        if undone:
            fixed.append(undone)
        for zim in cfg.enabled_zims:
            if _restore_previous(cfg.zim_dir / zim.file):
                fixed.append(f"put the previous {zim.file} back")
        if not kiwix.managed(cfg):
            pass    # somebody else's kiwix-serve: nothing here can restart it
        elif not kiwix.is_up(cfg, session=session):
            action = kiwix.ensure(cfg)["action"]
            if action == "none":   # "running", yet it does not answer
                kiwix.recreate(cfg)
                action = "recreated"
            fixed.append(f"{action} the kiwix container")
        elif not undone and report["_restart"] and _restart_allowed():
            kiwix.recreate(cfg)
            fixed.append("recreated the kiwix container")
        if fixed:
            _wait_up(cfg, session)
    except (InfoForgeError, OSError) as exc:
        report["problems"].append(f"repair failed: {str(exc).splitlines()[0]}")
        report["fixed"] = fixed
        return report
    if not fixed:
        return report
    before = report["problems"]
    try:   # the config may name another file now
        from .config import load
        cfg = load(cfg.path) if cfg.path else cfg
    except InfoForgeError:
        pass
    report = _health(cfg, session)
    report["fixed"] = fixed
    report["was"] = before
    event("health_fix", ok=report["ok"], actions=len(fixed))
    return report


def _restart_allowed() -> bool:
    """A restart that did not help is not repeated all day: once in six hours."""
    path = log_path().with_name("restart.stamp")
    try:
        if time.time() - path.stat().st_mtime < RESTART_EVERY_S:
            return False
    except OSError:
        pass
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return True


def _health(cfg: Config, session: requests.Session | None) -> dict:
    problems: list[str] = []
    warnings: list[str] = []
    archives: list[dict] = []
    restart = False     # is there a problem that a new container could solve?
    if not cfg.enabled_zims:
        problems.append("no archive is enabled in the config's zims: list")
    up = kiwix.is_up(cfg, session=session)
    if not up:
        problems.append(f"kiwix-serve does not answer at {cfg.kiwix_public_url}")
    served = kiwix.books(cfg, session=session) if up else None
    by_name = {b.name: b for b in served or []}
    local = cfg.zim_dir.is_dir()
    for zim in cfg.enabled_zims:
        row: dict = {"file": zim.file, "date": None, "articles": None, "age_days": None}
        archives.append(row)
        path = cfg.zim_dir / zim.file
        if local:
            fault = check_file(path) if path.exists() else \
                "is missing from zim_dir" if kiwix.managed(cfg) else ""
            if fault:
                problems.append(f"{zim.file} {fault}")
        if not up:
            continue
        book = by_name.get(zim.books_name)
        if served is not None and book is None:
            problems.append(f"kiwix-serve is not serving {zim.file}")
            restart = restart or (path.exists() and not check_file(path))
            continue
        if book:
            row.update(date=book.date or None, articles=book.articles,
                       age_days=age_days(book.date))
            if not book.articles:
                problems.append(f"{zim.file} holds no articles")
            if book.fulltext is False:
                problems.append(f"{zim.file} has no full-text index")
        fault = probe(cfg, zim.books_name, session=session)
        if fault:
            problems.append(f"{zim.file}: {fault}")
            restart = restart or not (book and (book.fulltext is False or not book.articles))
        if (cfg.corpus_max_age_days and row["age_days"]
                and row["age_days"] > cfg.corpus_max_age_days):
            warnings.append(f"{zim.file} was made on {row['date']}, {row['age_days']} days "
                            "ago (`infoforge zim check-update`)")
    return {"ok": not problems, "problems": problems, "warnings": warnings, "fixed": [],
            "archives": archives, "_restart": restart}


def _wait_up(cfg: Config, session: requests.Session | None, seconds: float = 30) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if kiwix.is_up(cfg, session=session):
            return True
        time.sleep(0.5)
    return False


# -------------------------------------------------------------- what is upstream

@dataclass
class Release:
    """One downloadable dump in the Kiwix catalogue."""

    file: str
    url: str
    size: int
    made: str      # YYYY-MM-DD

    @property
    def month(self) -> str:
        match = _DATE_RE.search(self.file)
        return match.group(0) if match else self.made[:7]


def family_of(stem: str) -> str:
    """``wikipedia_en_all_nopic_2026-06`` -> ``wikipedia_en_all_nopic``."""
    return _DATED_NAME.sub("", stem)


def parse_releases(xml_text: str) -> list[Release]:
    out = []
    for entry in ET.fromstring(xml_text).iter():
        if entry.tag.rsplit("}", 1)[-1] != "entry":
            continue
        made = ""
        for child in entry:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "issued" or (tag == "updated" and not made):
                made = (child.text or "").strip()[:10]
        for child in entry:
            if child.tag.rsplit("}", 1)[-1] != "link" or \
                    "acquisition" not in (child.get("rel") or ""):
                continue
            url = (child.get("href") or "").removesuffix(".meta4")
            name = urllib.parse.unquote(url.rsplit("/", 1)[-1])
            size = child.get("length") or ""
            if name.endswith(".zim") and not re.search(r"[\\/\x00-\x1f]", name):
                out.append(Release(name, url, int(size) if size.isdigit() else 0, made))
    return out


def newest_release(family: str) -> Release | None:
    """The newest dump of exactly this family, or None when none is listed.

    The catalogue files the flavour ("nopic") apart from the name
    ("wikipedia_en_all"), so a family is asked for under both names and matched
    on the download's own file name.
    """
    names = [family]
    if "_" in family:
        names.append(family.rsplit("_", 1)[0])
    for name in names:
        resp = requests.get(CATALOG_URL, params={"name": name, "count": "50"}, timeout=20)
        resp.raise_for_status()
        match = [r for r in parse_releases(resp.text)
                 if family_of(r.file.removesuffix(".zim")) == family]
        if match:
            return max(match, key=lambda r: (r.month, r.made))
    return None


def check_update(cfg: Config, zim: Zim, session: requests.Session | None = None) -> dict:
    """Compare one archive with the catalogue.  Downloads nothing.

    ``newer_available`` is None when it cannot be told, never a silent "no".
    """
    stem = zim.books_name
    dated = _DATED_NAME.search(stem)
    local_day = ""
    for book in kiwix.books(cfg, session=session) or []:
        if book.name == stem:
            local_day = book.date
    local = dated.group(1) if dated else local_day[:7] or None
    entry = {"file": zim.file, "family": family_of(stem), "local_date": local,
             "latest": None, "latest_file": None, "size": None,
             "newer_available": None, "error": None}
    try:
        release = newest_release(entry["family"])
    except requests.exceptions.RequestException as exc:
        entry["error"] = f"catalog unreachable: {exc}"
        return entry
    except ET.ParseError as exc:
        entry["error"] = f"catalog response was not XML: {exc}"
        return entry
    if release:
        entry.update(latest=release.month, latest_file=release.file, size=release.size)
        if local_day and release.made:
            entry["newer_available"] = release.made > local_day
        elif local:
            entry["newer_available"] = release.month > local
        entry["_release"] = release
    return entry


# ------------------------------------------------------------------- the update

@contextlib.contextmanager
def _lock(cfg: Config, name: str, wait: float = 0) -> Iterator[None]:
    """A named lock that dies with the process, kept beside the event log.

    ``update`` is held for a whole update, download included; ``switch`` only
    while files change places, so the health check keeps its eyes open during a
    download of several hours.  Not in ``zim_dir``, which may be read-only.
    """
    try:
        import fcntl
    except ImportError:   # pragma: no cover - Windows has no flock
        yield
        return
    digest = hashlib.sha256(str(cfg.zim_dir).encode()).hexdigest()[:12]
    path = log_path().with_name(f"{name}-{digest}.lock")
    end = time.monotonic() + wait
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fh = open(path, "w", encoding="utf-8")
    except OSError as exc:
        raise UpdateError(f"cannot write {path} ({exc.strerror})") from None
    with fh:
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise UpdateError("another update is already running") from None
                time.sleep(0.5)
        yield


def _official(url: str) -> bool:
    parts = urllib.parse.urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == DOWNLOAD_DOMAIN
                                        or host.endswith("." + DOWNLOAD_DOMAIN))


def published_sha256(release: Release) -> str:
    """The SHA-256 the Kiwix server publishes beside the file.

    The archive itself comes from whichever mirror the server picks; the
    checksum must come from the server, over HTTPS, or the check is worth
    nothing.
    """
    url = release.url + ".sha256"
    if not _official(url):
        raise UpdateError(f"the catalogue points outside {DOWNLOAD_DOMAIN}; not downloading")
    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
    except requests.exceptions.RequestException as exc:
        raise UpdateError(f"cannot get the checksum of {release.file}: {exc}") from None
    if not _official(resp.url):
        raise UpdateError("the checksum was served from another domain; not downloading")
    match = re.match(r"\s*([0-9a-fA-F]{64})\b", resp.text)
    if not match:
        raise UpdateError(f"the published checksum of {release.file} is unreadable")
    return match.group(1).lower()


def _too_full(part: Path) -> UpdateError:
    part.unlink(missing_ok=True)
    return UpdateError("the disk filled up during the download, so the download was deleted; "
                       "the archive in use is untouched. Make room and run the command again")


def download(release: Release, part: Path, notify: Callable[[str], None]) -> None:
    """Fetch into ``part``, continuing where an earlier attempt stopped.

    A connection that drops is taken up again as long as each try gets further.
    """
    idle = 0
    while True:
        before = part.stat().st_size if part.exists() else 0
        try:
            return _download_once(release, part, notify)
        except _Dropped as exc:
            idle = 0 if part.exists() and part.stat().st_size > before else idle + 1
            if idle >= TRIES_WITHOUT_PROGRESS:
                raise UpdateError(f"{exc}; run the command again to continue it") from None
            notify(f"{exc}; trying again")
            time.sleep(RETRY_WAIT_S)


class _Dropped(Exception):
    """The download stopped before its end, for a reason that may pass."""


def _download_once(release: Release, part: Path, notify: Callable[[str], None]) -> None:
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        with requests.get(release.url, headers=headers, stream=True, timeout=60) as resp:
            if resp.status_code == 416:   # already complete
                return
            resp.raise_for_status()
            if have and resp.status_code != 206:
                have = 0                  # the mirror ignored Range: start again
            total = have + int(resp.headers.get("Content-Length") or 0)
            shown = time.monotonic()
            with open(part, "ab" if have else "wb") as fh:
                for block in resp.iter_content(CHUNK):
                    fh.write(block)
                    have += len(block)
                    if shutil.disk_usage(part.parent).free < LOW_BYTES:
                        raise OSError(errno.ENOSPC, "almost no space left")
                    if time.monotonic() - shown > 30:
                        shown = time.monotonic()
                        notify(f"{have / 1e9:.1f} of {total / 1e9:.1f} GB")
                # On the disk, not only in memory, before anything relies on it.
                fh.flush()
                os.fsync(fh.fileno())
            if total and have < total:
                raise _Dropped(f"the download stopped at {have:,} of {total:,} bytes")
    except requests.exceptions.RequestException as exc:     # also an OSError
        raise _Dropped(f"the download stopped ({type(exc).__name__}: {exc})") from None
    except OSError as exc:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise _too_full(part) from None
        raise UpdateError(f"the download cannot be written ({exc.strerror})") from None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def previous_path(path: Path) -> Path:
    return path.with_name(path.name + ".previous")


def _restore_previous(path: Path) -> bool:
    """Undo a swap that was cut off between its two renames."""
    previous = previous_path(path)
    if path.exists() or not previous.exists():
        return False
    os.replace(previous, path)
    return True


def _renamed_config(cfg: Config, old: str, new: str) -> str:
    """The config text of this moment with archive ``old`` called ``new``.

    Read when it is needed, never earlier: a download takes hours, and what was
    changed in the file meanwhile must survive.  The result is compared as YAML:
    exactly that entry's ``file`` differs, or nothing is written.
    """
    if cfg.path is None or cfg.sources.get("zims") != "file":
        raise UpdateError(f"{old} has its date in its name and the zims list is not in a "
                          "config file, so it cannot be switched to the new name")
    try:
        text = cfg.path.read_text(encoding="utf-8")
        wanted = yaml.safe_load(text)
        entries = [z for z in wanted["zims"] if z.get("file") == old]
        if len(entries) != 1:
            raise ValueError
        entries[0]["file"] = new
        for hit in re.finditer(r"(?<![\w.-])" + re.escape(old) + r"(?![\w.-])", text):
            candidate = text[:hit.start()] + new + text[hit.end():]
            if yaml.safe_load(candidate) == wanted:
                return candidate
    except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError):
        pass
    raise UpdateError(f"the entry for {old} in {cfg.path} cannot be edited safely; give the "
                      "archive a name without a date, or change the entry by hand")


# The switch writes down what it is about to do before it moves a file, so that
# whatever stops it (an error, a signal, a power cut) can be undone afterwards
# from the files alone.

def _journal_path(cfg: Config) -> Path:
    return cfg.zim_dir / ".infoforge-switch.json"


def _sync_dir(path: Path) -> None:
    with contextlib.suppress(OSError):
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _undo_switch(cfg: Config, journal: dict, new_goes_to: str) -> bool:
    """Put the old archive, its name in the config and its container back.

    Returns whether kiwix-serve answers again (or has nothing left to serve).
    """
    folder = cfg.zim_dir
    current, target = folder / journal["old"], folder / journal["new"]
    previous = previous_path(current)
    if previous.exists():
        if target.exists():
            os.replace(target, folder / new_goes_to)
        os.replace(previous, current)
    elif not journal.get("had_old", True) and target.exists():
        os.replace(target, folder / new_goes_to)    # there was nothing before it
    _sync_dir(folder)
    problem = None
    if journal["new"] != journal["old"]:
        try:
            _replace_text(cfg.path, _renamed_config(cfg, journal["new"], journal["old"]))
        except UpdateError as exc:
            names = [z.file for z in cfg.zims]
            with contextlib.suppress(OSError, yaml.YAMLError, TypeError, KeyError):
                loaded = yaml.safe_load(cfg.path.read_text(encoding="utf-8"))
                names = [z.get("file") for z in loaded["zims"]]
            problem = None if journal["old"] in names else exc
        except OSError as exc:
            problem = exc
    if not problem:
        _journal_path(cfg).unlink(missing_ok=True)      # else the next run finishes this
    old_cfg = replace(cfg, zims=tuple(
        replace(z, file=journal["old"]) if z.file == journal["new"] else z for z in cfg.zims))
    if kiwix.zim_files(old_cfg):
        kiwix.recreate(old_cfg)
        up = _wait_up(cfg, None)
    else:
        kiwix.stop()                 # it would go on serving the file it has open
        up = True
    if problem:
        raise UpdateError(f"the old archive is served again, but {cfg.path} still names "
                          f"{journal['new']}: write {journal['old']} there ({problem})")
    return up


def _finish_interrupted(cfg: Config) -> str:
    """Undo a switch that was cut off before its archive was accepted."""
    path = _journal_path(cfg)
    try:
        journal = json.loads(path.read_text(encoding="utf-8"))
        old, new, release = journal["old"], journal["new"], journal["release"]
        had_old = journal.get("had_old", True)
    except FileNotFoundError:
        return ""
    except (OSError, ValueError, KeyError, TypeError):
        path.unlink(missing_ok=True)
        return ""
    moved = previous_path(cfg.zim_dir / old).exists() or (
        not had_old and (cfg.zim_dir / new).exists())
    # An undo that was itself cut off: the file is back, its name in the config is not.
    renamed = new != old and not (cfg.zim_dir / new).exists() and any(
        z.file == new for z in cfg.zims)
    if not moved and not renamed:
        # Cut off before the first move, or after the new archive was accepted.
        path.unlink(missing_ok=True)
        return ""
    # Complete but never accepted: kept as a finished download, to be checked again.
    _undo_switch(cfg, {"old": old, "new": new, "had_old": had_old}, f"{release}.part")
    return f"undid an update that was cut off; {old} is back" if had_old else \
        "undid an update that was cut off"


def update(cfg: Config, zim: Zim, *, keep_previous: bool = False, repair: bool = False,
           notify: Notify = None) -> dict:
    """Replace one archive with the newest dump, or leave everything as it was.

    An archive that is missing or not whole is fetched again even when no newer
    dump exists.  ``repair`` reads the archive in full first, and so also finds
    damage that only its own checksum shows (as `infoforge zim verify` does).

    The library keeps answering from the old archive during the download and
    the check; it is away only for the restart of kiwix-serve.  When the new
    archive does not pass the probe, the old one is put back and served.
    """
    say = notify or note
    if not kiwix.managed(cfg) or not kiwix.podman_available():
        raise UpdateError("this kiwix-serve is not run by InfoForge, so an archive cannot be "
                          "switched here; download it where it runs")
    try:
        with _lock(cfg, "update"):
            return _update(cfg, zim, keep_previous, say, repair)
    except OSError as exc:
        raise UpdateError(f"{exc.strerror}: {exc.filename or cfg.zim_dir}") from None


def _update(cfg: Config, zim: Zim, keep_previous: bool, say: Callable[[str], None],
            repair: bool = False) -> dict:
    with _lock(cfg, "switch", wait=60):
        undone = _finish_interrupted(cfg)
        if _restore_previous(cfg.zim_dir / zim.file):
            undone = f"{zim.file} is back in place"
    if undone:
        say(undone)
        if cfg.path:
            from .config import load
            cfg = load(cfg.path)
            zim = next((z for z in cfg.zims if family_of(z.books_name)
                        == family_of(zim.books_name)), zim)
        if not kiwix.is_up(cfg) and kiwix.zim_files(cfg):
            kiwix.recreate(cfg)
            _wait_up(cfg, None)
    current = cfg.zim_dir / zim.file
    previous = previous_path(current)
    fault = check_file(current) if current.exists() else "is missing"
    if repair and not fault:
        say(f"reading {zim.file} in full")
        fault = check_content(current)
        if not fault:
            say(f"{zim.file} is whole: there is nothing to repair")
    if fault and previous.exists() and not check_content(previous):
        # Kept from an earlier update (`--keep-previous`): better than a damaged one.
        with _lock(cfg, "switch", wait=60):
            os.replace(previous, current)
            _sync_dir(cfg.zim_dir)
            kiwix.recreate(cfg)
            _wait_up(cfg, None)
        say(f"{zim.file} {fault}: the previous archive is back in its place")
        fault = ""
    state = check_update(cfg, zim)
    release = state.pop("_release", None)
    if state["error"]:
        raise UpdateError(state["error"])
    if release is None:
        if fault:
            raise UpdateError(f"{zim.file} {fault}, and the Kiwix catalogue has no archive of "
                              "that name: put a good copy there yourself")
        return {**state, "action": "not_listed"}
    if fault:
        say(f"{zim.file} {fault}: fetching {release.file}")
    if not fault and state["newer_available"] is None:
        raise UpdateError(f"cannot tell how old {zim.file} is: start kiwix-serve first "
                          "(`infoforge serve start`)")
    if not fault and not state["newer_available"]:
        return {**state, "action": "none"}

    rejected = cfg.zim_dir / f"{release.file}.rejected"
    if rejected.exists():
        raise UpdateError(f"{release.file} was tried before and did not answer; delete "
                          f"{rejected} to try it again")
    new_name = release.file if _DATED_NAME.search(zim.books_name) else zim.file
    if new_name != zim.file:
        _renamed_config(cfg, zim.file, new_name)   # say so now, not after the download
    part = cfg.zim_dir / f"{release.file}.part"
    for left in cfg.zim_dir.glob(f"{state['family']}_*.zim.*"):
        name, _, kind = left.name.rpartition(".zim.")
        if kind in ("part", "rejected") and left != part and family_of(name) == state["family"]:
            left.unlink()    # of a dump that is no longer the newest
    have = part.stat().st_size if part.exists() else 0
    free = shutil.disk_usage(cfg.zim_dir).free
    need = max(0, release.size - have) + SPARE_BYTES
    if free < need:
        raise UpdateError(f"not enough disk space: {need / 1e9:.0f} GB needed (the old "
                          f"archive stays until the new one works), {free / 1e9:.0f} GB free")

    expected = published_sha256(release)
    say(f"downloading {release.file} ({release.size / 1e9:.1f} GB)")
    download(release, part, say)
    say("checking the download")
    if _sha256(part) != expected:
        part.unlink()
        raise UpdateError(f"{release.file} does not match its published checksum; the "
                          "download was deleted and the current archive kept")
    unusable = check_file(part)
    if unusable:
        part.unlink()
        raise UpdateError(f"{release.file} {unusable}; the current archive was kept")

    old_book = next((b for b in kiwix.books(cfg) or [] if b.name == zim.books_name), None)
    if fault:
        old_book = None      # the same dump again, or one nobody can compare
    journal = {"old": zim.file, "new": new_name, "release": release.file,
               "had_old": current.exists()}
    new_cfg = replace(cfg, zims=tuple(replace(z, file=new_name) if z.file == zim.file
                                      else z for z in cfg.zims))
    say("switching to the new archive")
    with _lock(cfg, "switch", wait=60):
        previous.unlink(missing_ok=True)   # kept from an earlier update
        _write_journal(cfg, journal)
        verdict = False      # is the archive at fault, or this machine?
        try:
            if current.exists():
                os.replace(current, previous)
            os.replace(part, cfg.zim_dir / new_name)
            _sync_dir(cfg.zim_dir)
            if new_name != zim.file:
                _replace_text(cfg.path, _renamed_config(cfg, zim.file, new_name))
            kiwix.recreate(new_cfg)
            problem = _verify_served(new_cfg, replace(zim, file=new_name), old_book, release)
            verdict = bool(problem)
        except (InfoForgeError, OSError) as exc:
            problem = str(exc).splitlines()[0]
        except BaseException:
            _undo_switch(cfg, journal, f"{release.file}.part")
            raise
        if problem:
            event("zim_update", ok=False, file=release.file)
            try:
                up = _undo_switch(cfg, journal, part.name)
            except kiwix.KiwixError as exc:
                raise UpdateError(f"the switch to the new archive failed ({problem}); the "
                                  "files are back, but kiwix-serve did not start again: "
                                  f"{str(exc).splitlines()[0]}") from None
            back = "; the previous one is being served again" if journal["had_old"] else ""
            if not verdict or _NO_REPLY.search(problem) or (
                    problem == NOT_BACK and not (up and journal["had_old"])):
                raise UpdateError(f"the switch to the new archive failed ({problem}){back}. "
                                  "The download is kept for the next try")
            os.replace(part, rejected)
            raise UpdateError(f"the new archive was not accepted ({problem}){back}. "
                              f"The new file is {rejected.name}")
        # Accepted. Without the journal nothing would undo this any more.
        _journal_path(cfg).unlink(missing_ok=True)
        kept = previous.exists() and keep_previous
        if not kept:
            previous.unlink(missing_ok=True)
        _sync_dir(cfg.zim_dir)
    event("zim_update", ok=True, file=release.file)
    return {**state, "action": "updated", "file": new_name,
            "previous": str(previous) if kept else None}


def _write_journal(cfg: Config, journal: dict) -> None:
    with open(_journal_path(cfg), "w", encoding="utf-8") as fh:
        json.dump(journal, fh)
        fh.flush()
        os.fsync(fh.fileno())
    _sync_dir(cfg.zim_dir)


def _replace_text(path: Path, text: str) -> None:
    from .keys import _atomic_write
    _atomic_write(path, text)


NOT_BACK = "kiwix-serve did not come back"
#: A busy machine or a cold disk, which says nothing about the archive.
_NO_REPLY = re.compile(r"does not answer|does not say|no complete reply|Timeout|ConnectionError")


def _verify_served(cfg: Config, zim: Zim, old: kiwix.Book | None,
                   release: Release) -> str:
    """"" when the new archive is served, about as large as the old one, and answers."""
    if not _wait_up(cfg, None):
        return NOT_BACK
    served = kiwix.books(cfg)
    if served is None:
        return "kiwix-serve does not say what it serves"
    book = next((b for b in served if b.name == zim.books_name), None)
    if book is None:
        return "kiwix-serve does not serve it"
    if old and old.date and book.date and book.date <= old.date:
        return f"kiwix-serve still answers with the archive of {book.date}"
    if old and old.articles and book.articles < old.articles * MIN_ARTICLE_SHARE:
        return f"it holds {book.articles:,} articles, the previous one {old.articles:,}"
    if book.fulltext is False:
        return "it has no full-text index"
    return probe(cfg, zim.books_name)
