"""`infoforge doctor` — one pass over every link in the chain.

Each check returns a row; nothing raises.  The point of a doctor is to tell you
which link is broken, so a failing check must never abort the ones after it —
and a config that will not even parse still yields a report, not a traceback.
"""

from __future__ import annotations

import os
import posixpath
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import requests
import yaml

from . import corpus, keys, kiwix
from .config import Config, ConfigError, redact_url
from .config import load as load_config
from .deadline import BoundedSession
from .errors import info_for_code


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.checks.append(Check(name, ok, detail))

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def render(self) -> str:
        return render(self.to_dict())

    def to_dict(self) -> dict:
        out: dict = {
            "ok": self.ok,
            "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail}
                       for c in self.checks],
        }
        if not self.ok:
            out["error"] = info_for_code("doctor_failed")
        return out


def render(report: dict) -> str:
    """The human table for a report dict (what ``Report.to_dict`` returns)."""
    checks = report["checks"]
    width = max((len(c["name"]) for c in checks), default=10)
    lines = []
    for check in checks:
        if not check["ok"]:
            mark = "FAIL"
        else:
            mark = "WARN" if "WARNING" in check["detail"] else "PASS"
        lines.append(f"  [{mark}] {check['name'].ljust(width)}  {check['detail']}")
    warnings = sum(1 for c in checks if c["ok"] and "WARNING" in c["detail"])
    lines.append("")
    if not report["ok"]:
        lines.append("doctor: problems found")
    elif warnings:
        lines.append(f"doctor: all checks passed, {warnings} warning(s) above")
    else:
        lines.append("doctor: all checks passed")
    return "\n".join(lines)


def _check_llm(report: Report, cfg: Config, label: str, endpoint, timeout: float,
               session: requests.Session | None = None) -> None:
    """A tiny GET /models — cheap, and it does not spin up a model."""
    get = (session or BoundedSession(30)).get
    headers = {}
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    try:
        resp = get(endpoint.models_url, headers=headers, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        why = redact_url(str(exc))
        if endpoint.api_key and endpoint.api_key in why:
            why = type(exc).__name__   # never repeat a key
        report.add(label, False, f"{redact_url(endpoint.base_url)} unreachable: {why}")
        return
    if resp.status_code in (401, 403):
        if endpoint.api_key:
            keys.record(endpoint, False)
        report.add(label, False, " ".join(
            keys.refusal(cfg, endpoint, resp.status_code).split()))
        return
    if endpoint.api_key and resp.status_code < 400:
        keys.record(endpoint, True)
    if resp.status_code >= 400:
        report.add(label, False,
                   f"{redact_url(endpoint.base_url)} answered HTTP {resp.status_code}")
        return
    served = ""
    try:
        data = resp.json().get("data", [])
        ids = [str(m.get("id")) for m in data if isinstance(m, dict)]
        if len(ids) > 1 and endpoint.model_id not in ids:
            # A server that lists several models (StudioForge, LM Studio,
            # vLLM, a router) rejects an id it does not list: every `ask`
            # would fail, so this is a failure, not a footnote.
            report.add(label, False, f"{redact_url(endpoint.base_url)} reachable, but model "
                                     f"{endpoint.model_id} is not served there "
                                     f"({len(ids)} other models listed)")
            return
        if ids:
            # one id listed: a single-model server may ignore the name
            served = " (model listed)" if endpoint.model_id in ids else \
                     " (WARNING: model_id not in /models list)"
    except (ValueError, AttributeError):
        pass
    report.add(label, True, f"{redact_url(endpoint.base_url)} reachable, model "
                            f"{endpoint.model_id}{served}")


LOOPBACK_BINDS = ("127.0.0.1", "localhost", "::1")


_IS_POSIX = os.name == "posix"


def _file_mode(path) -> int:
    return path.stat().st_mode & 0o777


# Filesystems (as /proc/mounts names them) that cannot carry POSIX modes: a
# Windows or macOS bind mount into a Linux container presents every file as 777
# and ignores chmod.
_NO_POSIX_MODE_FS = frozenset({
    "9p", "cifs", "smb3", "smbfs", "drvfs", "virtiofs", "vboxsf",
    "fuse.grpcfuse", "fuse.osxfs", "fuse.virtiofs", "fuse.vmhgfs-fuse",
})

_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


def _unescape_mount_field(text: str) -> str:
    """/proc/mounts writes a space as an octal escape (and tab, newline, backslash)."""
    return _MOUNT_ESCAPE.sub(lambda m: chr(int(m.group(1), 8)), text)


def _mount_for(path, mounts_file: str = "/proc/mounts") -> tuple[str, str] | None:
    """(mount point, filesystem type) of the longest mount containing ``path``."""
    try:
        # surrogateescape: one odd mount point must not make doctor raise.
        with open(mounts_file, encoding="utf-8", errors="surrogateescape") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    raw = str(path)
    target = posixpath.normpath(raw if raw.startswith("/") else os.path.abspath(raw))
    best: tuple[str, str] | None = None
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        mount = _unescape_mount_field(parts[1])
        inside = target == mount or mount == "/" or target.startswith(mount.rstrip("/") + "/")
        if inside and (best is None or len(mount) >= len(best[0])):
            best = (mount, parts[2])
    return best


def _chmod_probe(path) -> bool | None:
    """Does chmod 600 on a scratch file beside ``path`` stick?  None: cannot tell.

    The probe cannot run on a read-only mount or without write permission; an
    inconclusive probe must never excuse a finding.
    """
    try:
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(os.path.abspath(str(path)))) as tmp:
            os.chmod(tmp.name, 0o600)
            return not os.stat(tmp.name).st_mode & 0o077
    except OSError:
        return None


def _mount_ignores_modes(path) -> bool:
    """Does the filesystem holding ``path`` fail to carry POSIX permission modes?

    A file that is its own mount (a single-file bind mount) is judged by that
    mount's type alone; its directory belongs to a different filesystem.  Else
    a conclusive chmod probe beside the file wins, and the type list decides
    only when the probe cannot run (the usual read-only config mount).
    """
    mount = _mount_for(path)
    fstype = mount[1] if mount else None
    if mount and posixpath.normpath(str(path)) == mount[0]:
        return fstype in _NO_POSIX_MODE_FS
    worked = _chmod_probe(path)
    if worked is not None:
        return not worked
    return fstype in _NO_POSIX_MODE_FS


def _file_holds_secret(path) -> bool | None:
    """Does the config *file itself* carry an api_key (top level or a fallback)?

    A key that arrives through ``INFOFORGE_API_KEY`` is in the environment, not
    in the file, and is none of this check's business.  None: unreadable.
    """
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(loaded, dict):
        return False
    if str(loaded.get("api_key") or "").strip():
        return True
    fallbacks = loaded.get("fallbacks")
    if isinstance(fallbacks, list):
        return any(isinstance(e, dict) and str(e.get("api_key") or "").strip()
                   for e in fallbacks)
    return False


def _any_key(cfg: Config) -> bool:
    return bool(cfg.api_key) or any(f.api_key for f in cfg.fallbacks)


def _check_config_permissions(report: Report, cfg: Config) -> None:
    """A secret in a group/world-readable config file is a finding (POSIX only).

    Only a key written *in the file* counts.  On a mount that cannot carry
    POSIX modes (a Windows bind mount shows 777) the finding is downgraded to a
    warning, because chmod cannot fix it: move the key to the environment.
    """
    if cfg.path is None or not _IS_POSIX:
        return
    # The mode and the mount belong to the real file, not to a symlink to it.
    real = Path(os.path.realpath(cfg.path))
    in_file = _file_holds_secret(real)
    if in_file is None:
        return
    if not in_file:
        if _any_key(cfg):
            report.add("config perms", True,
                       f"{cfg.path} holds no secret (the api_key comes from the "
                       "environment), so its mode does not matter")
        return
    try:
        mode = _file_mode(real)
    except OSError:
        return
    if not mode & 0o077:
        report.add("config perms", True, f"{cfg.path} is mode {mode:03o}")
    elif _mount_ignores_modes(real):
        report.add("config perms", True,
                   f"WARNING: {cfg.path} holds an api_key and shows mode {mode:03o}, but its "
                   "mount (a Windows/macOS bind mount?) cannot carry POSIX modes, so chmod "
                   "cannot fix it: move the key to the environment (INFOFORGE_API_KEY) and "
                   "blank api_key in the file")
    else:
        report.add("config perms", False,
                   f"{cfg.path} holds an api_key but is mode {mode:03o}: run "
                   f"chmod 600 {cfg.path}")


def run(explicit_config: str | None = None,
        session: requests.Session | None = None) -> Report:
    """Run every check and return the report (never raises)."""
    report = Report()

    try:
        cfg: Config | None = load_config(explicit_config)
    except ConfigError as exc:
        # Keep the pointed message (advice lines and all) but stay a report,
        # not a traceback: a missing config is the most common doctor result.
        lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()]
        report.add("config", False, "\n      ".join(lines))
        return report

    report.add("config", True,
               f"parsed {cfg.path}" if cfg.path else "from INFOFORGE_* environment (no file)")
    _check_config_permissions(report, cfg)

    # --- ZIM files
    if not cfg.zim_dir.is_dir():
        report.add("zim_dir", False, f"{cfg.zim_dir} does not exist")
    else:
        report.add("zim_dir", True, str(cfg.zim_dir))

    enabled = cfg.enabled_zims
    if not enabled:
        report.add("zims", False, "no enabled entries in the config's zims: list")
    else:
        missing = [z.file for z in enabled if not (cfg.zim_dir / z.file).is_file()]
        faults = [f"{z.file} {fault}" for z in enabled if z.file not in missing
                  and (fault := corpus.check_file(cfg.zim_dir / z.file))]
        if missing:
            report.add("zims", False, f"enabled but missing on disk: {', '.join(missing)}")
        elif faults:
            report.add("zims", False, "; ".join(faults))
        else:
            report.add("zims", True,
                       f"{len(enabled)} enabled: {', '.join(z.file for z in enabled)}")

    # --- container
    if not kiwix.podman_available():
        # Bring-your-own kiwix-serve: there is no container to check.  The
        # "kiwix http" row below is what decides whether this setup works.
        report.add("container", True,
                   "podman not installed: skipped (using the kiwix-serve at kiwix_url)")
    else:
        try:
            state = kiwix.container_state()
            serving = kiwix._serving_files() if state != "missing" else []
            report.add("container", state == "running",
                       f"{kiwix.CONTAINER_NAME}: {state}"
                       + (f", serving {', '.join(serving)}" if serving else ""))
        except Exception as exc:
            report.add("container", False, str(exc).splitlines()[0])

    # --- exposure: kiwix-serve has no authentication
    if cfg.kiwix_bind not in LOOPBACK_BINDS:
        report.add("kiwix exposure", True,
                   f"WARNING: kiwix_bind is {cfg.kiwix_bind}, so the whole library is "
                   "readable by anything that can reach this host (kiwix-serve has no "
                   "authentication); use 127.0.0.1 unless you mean it")

    # --- the reader page, once it can be reached from elsewhere
    if cfg.web_bind not in LOOPBACK_BINDS:
        report.add("reader page", True,
                   f"WARNING: web_bind is {cfg.web_bind} and the page has no sign-in; use "
                   "127.0.0.1 and a proxy that signs people in")
    elif cfg.web_hosts and not cfg.web_users:
        report.add("reader page", True,
                   "WARNING: web_hosts is set and web_users is not, so everybody who can reach "
                   "the proxy can read here and use your model")

    # --- kiwix HTTP
    if kiwix.is_up(cfg, session=session):
        report.add("kiwix http", True, f"{cfg.kiwix_public_url} responds")
    else:
        report.add("kiwix http", False, f"{cfg.kiwix_public_url} does not respond")

    # --- full-text search
    served = {b.name: b for b in kiwix.books(cfg, session=session) or []}
    for zim in enabled:
        name = zim.books_name
        fault = corpus.probe(cfg, name, session=session)
        report.add("search", not fault,
                   f"{name}: {fault}" if fault else
                   f"{name}: random articles open and the full-text search finds them")
        book = served.get(name)
        if book is None:
            if served:
                report.add("archive", False, f"kiwix-serve is not serving {zim.file}: run "
                                             "`infoforge serve recreate`")
            continue
        age = corpus.age_days(book.date)
        old = cfg.corpus_max_age_days and age and age > cfg.corpus_max_age_days
        report.add("archive", book.articles > 0,
                   ("WARNING: " if old else "") + f"{name}: {book.articles:,} articles, made "
                   f"{book.date or 'on an unknown date'}"
                   + (f" ({age} days ago): see `infoforge zim check-update`" if old else ""))

    # --- the LLM chain
    _check_llm(report, cfg, "llm primary", cfg.primary, min(cfg.timeout_s, 15), session)
    for i, fallback in enumerate(cfg.fallbacks, 1):
        _check_llm(report, cfg, f"llm fallback {i}", fallback, min(cfg.timeout_s, 15), session)

    return report
