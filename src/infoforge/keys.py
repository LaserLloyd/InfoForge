"""The credentials InfoForge uses: list, set, test and remove them, never show them.

There is one key per chat endpoint: ``llm`` (the primary) and ``fallback-1``,
``fallback-2`` ... .  A key lives in exactly one place, in this order:

1. the ``INFOFORGE_API_KEY`` environment variable;
2. ``api_key`` in the config file (what ``infoforge keys set llm`` writes);
3. the file ``api_key_file`` points at, for a machine whose keys are managed in
   one place: ``/path/to/file`` (the whole file is the key) or
   ``/path/to/keys.env#NAME`` (one ``NAME=value`` line of an environment file).

Nothing in this module returns, prints or logs a value.  A small state file
beside the event log remembers when a key last worked or was last refused.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

import requests
import yaml

from .config import Config, Endpoint, redact_url
from .deadline import BoundedSession
from .errors import ConfigError
from .logging_ import log_path

PRIMARY = "llm"
STATE_NAME = "keys.json"
_REFRESH_S = 600.0

PRESENT, MISSING, REJECTED, UNREACHABLE = "present", "missing", "rejected", "unreachable"


def slot_name(index: int) -> str:
    """``llm`` for the primary endpoint (0), ``fallback-N`` for the others."""
    return PRIMARY if index == 0 else f"fallback-{index}"


# ------------------------------------------------------------ last used / refused

def _state_path() -> Path:
    return log_path().with_name(STATE_NAME)


def _read_state() -> dict:
    try:
        state = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def record(endpoint: Endpoint, accepted: bool) -> None:
    """Remember that an endpoint accepted or refused its key.  Never raises."""
    try:
        state = _read_state()
        name = f"{endpoint.model_id} @ {redact_url(endpoint.base_url)}"
        row = state.get(name) if isinstance(state.get(name), dict) else {}
        field = "last_ok" if accepted else "last_refused"
        now = time.time()
        newest = max(row, key=lambda k: row[k], default=None)
        if newest == field and now - float(row[field]) < _REFRESH_S:
            return
        row[field] = now
        state[name] = row
        _atomic_write(_state_path(), json.dumps(state, indent=1))
    except (OSError, ValueError, TypeError):
        pass


def _history(endpoint: Endpoint) -> dict:
    row = _read_state().get(f"{endpoint.model_id} @ {redact_url(endpoint.base_url)}")
    return row if isinstance(row, dict) else {}


# ------------------------------------------------------------------------- list

def _where(cfg: Config, index: int) -> str:
    if index:
        return f"fallbacks[{index}] in {cfg.path or 'INFOFORGE_FALLBACKS'}"
    source = cfg.sources.get("api_key")
    if source == "env":
        return "the INFOFORGE_API_KEY environment variable"
    if source == "key_file":
        return f"{cfg.api_key_file} (api_key_file)"
    return f"api_key in {cfg.path}" if cfg.path else "not set"


def status(cfg: Config) -> list[dict]:
    """One row per key: name, what it opens, where it is set, state. No values."""
    rows = []
    for i, endpoint in enumerate(cfg.endpoints):
        history = _history(endpoint)
        ok, refused = history.get("last_ok"), history.get("last_refused")
        state = PRESENT if endpoint.api_key else MISSING
        if endpoint.api_key and refused and refused > (ok or 0):
            state = REJECTED
        rows.append({"name": slot_name(i), "used_for": redact_url(endpoint.base_url),
                     "state": state, "where": _where(cfg, i),
                     "last_worked": ok, "last_refused": refused})
    return rows


def find(cfg: Config, name: str) -> tuple[int, Endpoint]:
    for i, endpoint in enumerate(cfg.endpoints):
        if slot_name(i) == name:
            return i, endpoint
    known = ", ".join(slot_name(i) for i in range(len(cfg.endpoints)))
    # Not repeating the name: somebody may have typed the key itself there.
    raise ConfigError(f"there is no key called that (known: {known}); the key itself is asked "
                      "for afterwards, never typed on the command line", code="usage_error")


def test(cfg: Config, name: str, session: requests.Session | None = None) -> dict:
    """Ask the server whether it accepts the key (a model listing, nothing runs)."""
    i, endpoint = find(cfg, name)
    headers = {"Authorization": f"Bearer {endpoint.api_key}"} if endpoint.api_key else {}
    shown = redact_url(endpoint.base_url)
    result = {"name": name, "used_for": shown, "where": _where(cfg, i)}
    try:
        code = (session or BoundedSession(30)).get(endpoint.models_url, headers=headers,
                                         timeout=min(cfg.timeout_s, 15)).status_code
    except requests.exceptions.RequestException as exc:
        return {**result, "ok": False, "state": UNREACHABLE,
                "message": f"{shown} cannot be reached ({type(exc).__name__}), "
                           "so the key was not tested"}
    if code in (401, 403):
        if endpoint.api_key:
            record(endpoint, False)
        return {**result, "ok": False,
                "state": REJECTED if endpoint.api_key else MISSING,
                "message": refusal(cfg, endpoint, code)}
    if code >= 400:
        return {**result, "ok": False, "state": UNREACHABLE,
                "message": f"{shown} answered HTTP {code}, so the key was not tested"}
    if endpoint.api_key:
        record(endpoint, True)
        return {**result, "ok": True, "state": PRESENT, "message": f"{shown} accepted the key"}
    return {**result, "ok": True, "state": MISSING,
            "message": f"no key is set, and {shown} answered without one"}


def refusal(cfg: Config, endpoint: Endpoint, code: int) -> str:
    """The one sentence for a 401/403: which key, and where to set it."""
    index = next((i for i, e in enumerate(cfg.endpoints) if e == endpoint), 0)
    name, shown = slot_name(index), redact_url(endpoint.base_url)
    if endpoint.api_key:
        what = f"{shown} refused the key '{name}' (HTTP {code}). It is set in {_where(cfg, index)}"
    else:
        what = f"{shown} needs a key and none is set for '{name}' (HTTP {code})"
    fix = "infoforge keys set llm" if index == 0 and cfg.sources.get("api_key") not in (
        "env", "key_file") else f"change it in {_where(cfg, index)}"
    return f"{what}.\n  To fix it: {fix}"


# ------------------------------------------------------------------ set / remove

def _atomic_write(path: Path, text: str) -> None:
    """Replace ``path`` in one step, mode 0600, never a half-written file."""
    real = Path(os.path.realpath(path))
    real.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=f".{real.name}.")   # 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, real)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


_KEY_LINE = re.compile(r"^api_key[ \t]*:.*$", re.M)


def _comment(line: str) -> str:
    """The comment behind the value of an ``api_key`` line, with its spaces."""
    match = re.fullmatch(r"""api_key[ \t]*:[ \t]*(?:"(?:[^"\\]|\\.)*"|'[^']*'|[^\s"'#]*)"""
                         r"([ \t]+#.*)", line)
    return match.group(1) if match else ""


def _write_config_key(cfg: Config, value: str) -> None:
    """Change the ``api_key:`` line of the config file and nothing else."""
    text = cfg.path.read_text(encoding="utf-8")
    line = f"api_key: {json.dumps(value)}"
    if len(_KEY_LINE.findall(text)) > 1:
        raise ConfigError(f"{cfg.path} has more than one api_key line; edit it by hand")
    new = _KEY_LINE.sub(lambda old: line + _comment(old.group(0)), text) if _KEY_LINE.search(text) \
        else text.rstrip("\n") + f"\n\n{line}\n"
    before, after = yaml.safe_load(text), None
    try:
        after = yaml.safe_load(new)
    except yaml.YAMLError:
        pass
    if not isinstance(after, dict) or after != {**before, "api_key": value}:
        raise ConfigError(f"the api_key entry of {cfg.path} is written in a way this command "
                          "cannot change safely; the file was left alone, edit it by hand")
    _atomic_write(cfg.path, new)


def _editable(cfg: Config, name: str) -> None:
    index, _ = find(cfg, name)
    where = _where(cfg, index)
    if index:
        raise ConfigError(f"the key '{name}' is part of {where}; edit it there")
    if cfg.sources.get("api_key") in ("env", "key_file"):
        raise ConfigError(f"the key '{name}' comes from {where}; change it there and "
                          "InfoForge picks it up on the next run")
    if cfg.path is None:
        raise ConfigError("there is no config file to store the key in; set the "
                          "INFOFORGE_API_KEY environment variable instead")


def set_key(cfg: Config, name: str, value: str) -> None:
    """Store a new key in the config file (mode 0600)."""
    _editable(cfg, name)
    value = value.strip()
    if not value or not value.isascii() or not value.isprintable() or " " in value:
        raise ConfigError("that does not look like a key (empty, or it contains spaces or "
                          "control characters); nothing was changed")
    _write_config_key(cfg, value)


def remove_key(cfg: Config, name: str) -> None:
    """Blank the key in the config file."""
    _editable(cfg, name)
    _write_config_key(cfg, "")
