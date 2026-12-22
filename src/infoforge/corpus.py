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
import hashlib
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

from . import kiwix
from .config import Config, Zim
from .errors import InfoForgeError
from .extract import article_html, page_title, strip_html
from .logging_ import event, note

CATALOG_URL = "https://library.kiwix.org/catalog/v2/entries"
#: Archives and their checksums are only ever taken from this domain.
DOWNLOAD_DOMAIN = "kiwix.org"

_DATE_RE = re.compile(r"(\d{4})-(\d{2})")
_DATED_NAME = re.compile(r"_(\d{4}-\d{2})$")
#: Free space that must remain on the disk after a download.
SPARE_BYTES = 5 * 1024**3
CHUNK = 4 * 1024 * 1024
#: A new dump with fewer articles than this share of the old one is refused.
MIN_ARTICLE_SHARE = 0.8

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
        page = kiwix.fetch_page(cfg, where.removeprefix(kiwix.url_root(cfg)), session=session)
        text = strip_html(article_html(page.html)) if page else ""
        if not text:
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
    ``fix`` the two things this machine can put right by itself are put right:
    a stopped or stale container, and an update that was cut off mid-swap.
    """
    report = _health(cfg, session)
    if report["ok"] or not fix:
        return report
    try:
        with _update_lock(cfg.zim_dir):
            return _repair(cfg, report, session)
    except UpdateError:
        # The library is away for the seconds an update needs to switch over;
        # repairing now would pull the files from under it.
        return {**report, "ok": True, "problems": [],
                "warnings": [*report["warnings"], "an update is running; checked again later"]}
    except OSError as exc:
        report["problems"].append(f"repair failed: {exc.strerror} ({cfg.zim_dir})")
        return report


def _repair(cfg: Config, report: dict, session: requests.Session | None) -> dict:
    fixed = []
    for zim in cfg.enabled_zims:
        if _restore_previous(cfg.zim_dir / zim.file):
            fixed.append(f"put the previous {zim.file} back")
    if kiwix.podman_available():
        try:
            if kiwix.is_up(cfg, session=session):
                kiwix.recreate(cfg)
                fixed.append("recreated the kiwix container")
            else:
                action = kiwix.ensure(cfg)["action"]
                if action == "none":   # "running", yet it does not answer
                    kiwix.recreate(cfg)
                    action = "recreated"
                fixed.append(f"{action} the kiwix container")
            _wait_up(cfg, session)
        except InfoForgeError as exc:
            report["problems"].append(f"repair failed: {str(exc).splitlines()[0]}")
            return report
    before = report["problems"]
    report = _health(cfg, session)
    report["fixed"] = fixed
    report["was"] = before
    event("health_fix", ok=report["ok"], actions=len(fixed))
    return report


def _health(cfg: Config, session: requests.Session | None) -> dict:
    problems: list[str] = []
    warnings: list[str] = []
    archives: list[dict] = []
    if not cfg.enabled_zims:
        problems.append("no archive is enabled in the config's zims: list")
    up = kiwix.is_up(cfg, session=session)
    if not up:
        problems.append(f"kiwix-serve does not answer at {cfg.kiwix_url}")
    served = kiwix.books(cfg, session=session) if up else None
    by_name = {b.name: b for b in served or []}
    local = cfg.zim_dir.is_dir()
    for zim in cfg.enabled_zims:
        row: dict = {"file": zim.file, "date": None, "articles": None, "age_days": None}
        archives.append(row)
        path = cfg.zim_dir / zim.file
        if local:
            managed = cfg.sources.get("kiwix_url", "derived") == "derived"
            fault = check_file(path) if path.exists() else \
                "is missing from zim_dir" if managed else ""
            if fault:
                problems.append(f"{zim.file} {fault}")
        if not up:
            continue
        book = by_name.get(zim.books_name)
        if served is not None and book is None:
            problems.append(f"kiwix-serve is not serving {zim.file}")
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
        if (cfg.corpus_max_age_days and row["age_days"]
                and row["age_days"] > cfg.corpus_max_age_days):
            warnings.append(f"{zim.file} was made on {row['date']}, {row['age_days']} days "
                            "ago (`infoforge zim check-update`)")
    return {"ok": not problems, "problems": problems, "warnings": warnings, "fixed": [],
            "archives": archives}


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
def _update_lock(zim_dir: Path) -> Iterator[None]:
    """One update at a time; the lock dies with the process."""
    try:
        import fcntl
    except ImportError:   # pragma: no cover - Windows has no flock
        yield
        return
    with open(zim_dir / ".infoforge-update.lock", "w", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise UpdateError("another update is already running") from None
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


def download(release: Release, part: Path, notify: Callable[[str], None]) -> None:
    """Fetch into ``part``, continuing where an earlier attempt stopped."""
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
                    if time.monotonic() - shown > 30:
                        shown = time.monotonic()
                        notify(f"{have / 1e9:.1f} of {total / 1e9:.1f} GB")
            if total and have < total:
                raise UpdateError(f"the download stopped at {have:,} of {total:,} bytes; "
                                  "run the command again to continue it")
    except (requests.exceptions.RequestException, OSError) as exc:
        raise UpdateError(f"the download stopped ({type(exc).__name__}: {exc}); "
                          "run the command again to continue it") from None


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


def _config_with_file(cfg: Config, old: str, new: str) -> str:
    """The config text with the archive renamed, or an error before anything runs."""
    if cfg.path is None or cfg.sources.get("zims") != "file":
        raise UpdateError(f"{old} has its date in its name and the zims list is not in a "
                          "config file, so it cannot be switched to the new name")
    text = cfg.path.read_text(encoding="utf-8")
    pattern = re.compile(r"(?<![\w.-])" + re.escape(old) + r"(?![\w.-])")
    lines = [i for i, line in enumerate(text.splitlines())
             if pattern.search(line.split(" #", 1)[0]) and not line.lstrip().startswith("#")]
    if len(lines) != 1:
        raise UpdateError(f"{cfg.path} names {old} {len(lines)} times; expected once, so "
                          "it cannot be edited safely")
    parts = text.splitlines(keepends=True)
    parts[lines[0]] = pattern.sub(lambda _: new, parts[lines[0]], count=1)
    return "".join(parts)


def update(cfg: Config, zim: Zim, *, keep_previous: bool = False,
           notify: Notify = None) -> dict:
    """Replace one archive with the newest dump, or leave everything as it was.

    The library keeps answering from the old archive during the download and
    the check; it is away only for the restart of kiwix-serve.  When the new
    archive does not pass the probe, the old one is put back and served.
    """
    say = notify or note
    if not kiwix.podman_available():
        raise UpdateError("this kiwix-serve is not run by InfoForge (no podman), so an "
                          "archive cannot be switched here; download it where it runs")
    current = cfg.zim_dir / zim.file
    with _update_lock(cfg.zim_dir):
        if _restore_previous(current):
            say(f"an earlier update was cut off; {zim.file} is back in place")
        state = check_update(cfg, zim)
        release = state.pop("_release", None)
        if state["error"]:
            raise UpdateError(state["error"])
        if release is None:
            raise UpdateError(f"the Kiwix catalogue lists no {state['family']!r}")
        if state["newer_available"] is None:
            raise UpdateError(f"cannot tell how old {zim.file} is: start kiwix-serve first "
                              "(`infoforge serve start`)")
        if not state["newer_available"]:
            return {**state, "action": "none"}

        rejected = cfg.zim_dir / f"{release.file}.rejected"
        if rejected.exists():
            raise UpdateError(f"{release.file} was tried before and did not answer; delete "
                              f"{rejected} to try it again")
        new_name = release.file if _DATED_NAME.search(zim.books_name) else zim.file
        old_config = new_config = None
        if new_name != zim.file:
            new_config = _config_with_file(cfg, zim.file, new_name)
            old_config = cfg.path.read_text(encoding="utf-8")
        part = cfg.zim_dir / f"{release.file}.part"
        have = part.stat().st_size if part.exists() else 0
        free = shutil.disk_usage(cfg.zim_dir).free
        need = max(0, release.size - have) + SPARE_BYTES
        if free < need:
            raise UpdateError(f"not enough disk space: {need / 1e9:.0f} GB needed (the old "
                              f"archive stays until the new one works), {free / 1e9:.0f} GB "
                              "free")

        expected = published_sha256(release)
        say(f"downloading {release.file} ({release.size / 1e9:.1f} GB)")
        download(release, part, say)
        say("checking the download")
        if _sha256(part) != expected:
            part.unlink()
            raise UpdateError(f"{release.file} does not match its published checksum; the "
                              "download was deleted and the current archive kept")
        fault = check_file(part)
        if fault:
            part.unlink()
            raise UpdateError(f"{release.file} {fault}; the current archive was kept")

        old_book = next((b for b in kiwix.books(cfg) or [] if b.name == zim.books_name), None)
        previous = previous_path(current)
        target = cfg.zim_dir / new_name
        new_cfg = replace(cfg, zims=tuple(replace(z, file=new_name) if z.file == zim.file
                                          else z for z in cfg.zims))
        say("switching to the new archive")
        moved_old = False
        try:
            if current.exists():
                os.replace(current, previous)
                moved_old = True
            os.replace(part, target)
            if new_config is not None:
                _replace_text(cfg.path, new_config)
            kiwix.recreate(new_cfg)
            problem = _verify_served(new_cfg, replace(zim, file=new_name), old_book)
        except (InfoForgeError, OSError) as exc:
            problem = str(exc).splitlines()[0]
        except BaseException:
            _roll_back(cfg, target, rejected, previous, current, moved_old, old_config)
            raise
        if problem:
            _roll_back(cfg, target, rejected, previous, current, moved_old, old_config)
            event("zim_update", ok=False, file=release.file)
            raise UpdateError(f"the new archive was not accepted ({problem}); the previous "
                              f"one is being served again. The new file is {rejected.name}")
        if moved_old and not keep_previous:
            previous.unlink(missing_ok=True)
        event("zim_update", ok=True, file=release.file)
        return {**state, "action": "updated", "file": new_name,
                "previous": str(previous) if moved_old and keep_previous else None}


def _replace_text(path: Path, text: str) -> None:
    from .keys import _atomic_write
    _atomic_write(path, text)


def _roll_back(cfg: Config, target: Path, rejected: Path, previous: Path, current: Path,
               moved_old: bool, old_config: str | None) -> None:
    if moved_old and previous.exists():
        if target.exists():
            os.replace(target, rejected)
        os.replace(previous, current)
    if old_config is not None:
        _replace_text(cfg.path, old_config)
    kiwix.recreate(cfg)
    _wait_up(cfg, None)


def _verify_served(cfg: Config, zim: Zim, old: kiwix.Book | None) -> str:
    """"" when the new archive is served, about as large as the old one, and answers."""
    if not _wait_up(cfg, None):
        return "kiwix-serve did not come back"
    book = next((b for b in kiwix.books(cfg) or [] if b.name == zim.books_name), None)
    if book is None:
        return "kiwix-serve does not serve it"
    if old and old.articles and book.articles < old.articles * MIN_ARTICLE_SHARE:
        return f"it holds {book.articles:,} articles, the previous one {old.articles:,}"
    if book.fulltext is False:
        return "it has no full-text index"
    return probe(cfg, zim.books_name)
