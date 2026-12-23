"""Command line interface: a thin printer over :mod:`infoforge.api`.

Exit codes are a contract other tools depend on (the table is in
:mod:`infoforge.errors`):
  0 ok · 2 config/usage/fault · 3 nothing to ground on · 4 refused: cites nothing
  5 every LLM unreachable · 6 the model said the sources lack the answer.

`ask --json` prints one JSON object on every exit except a crash, always with
``ok``, ``exit_code``, ``reason`` and ``sources``; failures add ``error``
(``{code, message, fix, docs}``).  A wrapper never has to parse prose or cope
with an empty stdout.

Note what exit 5 does *not* do: it still prints the sources that were found.
Retrieval and answering are separate halves, and a working search is useful on
its own when the brain is down.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import shlex
import signal
import sys
import textwrap
import time
from dataclasses import replace
from pathlib import Path

from . import __version__, api, kiwix
from . import answer as answer_mod
from . import doctor as doctor_mod
from . import keys as keys_mod
from . import settings_schema as schema
from .config import (
    EXIT_CITATION,
    EXIT_CONFIG,
    EXIT_NOT_IN_SOURCES,
    EXIT_OK,
    Config,
    InfoForgeError,
    redact_url,
)
from .config import load as load_config
from .errors import (
    EXIT_FAILED,
    EXIT_INTERRUPTED,
    REASON_BY_EXIT,
    REASON_OTHER,
    info_for_code,
)
from .logging_ import event, note, warn
from .textnorm import clean_line
from .zimify import zimify

CATALOG_URL = api.CATALOG_URL

# Kept for callers that imported the 2.0 name.
REASONS = REASON_BY_EXIT


# ------------------------------------------------------------------- helpers

def _dump(payload: dict) -> None:
    print(json.dumps(payload, indent=2))


def _print_sources(sources: list[dict], stream=None) -> None:
    # Resolved at call time, not import time, so a redirected stdout is honoured.
    stream = stream or sys.stdout
    rows = [(f"[{i}] {src['title']} — {src['url']}"
             + (f" ({src['archive']}, {src['archive_date']})" if src.get("archive_date") else ""),
             src.get("cited")) for i, src in enumerate(sources, 1)]
    if not any(cited for _, cited in rows):
        print("Articles read:", file=stream)
        print("\n".join(text for text, _ in rows), file=stream)
        return
    # Only what the answer names is its citation; the rest was merely read.
    for heading, wanted in (("Citations:", True), ("Also read, not cited:", False)):
        lines = [text for text, cited in rows if bool(cited) is wanted]
        if lines:
            print(heading, file=stream)
            print("\n".join(lines), file=stream)


# ---------------------------------------------------------------------- ask

def _at_a_terminal() -> bool:
    """Probably a person: agents and scripts mostly run it without a terminal.
    One that has a terminal (a pty, a loop in a shell) passes --priority itself."""
    return all(s is not None and not s.closed and s.isatty() for s in (sys.stdin, sys.stderr))


def cmd_ask(args) -> int:
    question = " ".join(args.question).strip()
    try:
        cfg = api.load_cfg(args.config)
        cfg = replace(cfg, priority=args.priority or cfg.priority or (
            answer_mod.PRIORITY_PERSON if _at_a_terminal() else answer_mod.PRIORITY_PROGRAM))
        if args.max_wait is not None:
            cfg = replace(cfg, hold_wait_s=max(0, args.max_wait))
    except Exception:  # noqa: BLE001 - whatever is wrong with the file
        cfg = None     # api.ask reports the same problem in the shape the caller expects
    result = api.ask(question, strict=not args.allow_uncited,
                     max_articles=args.max_articles, config=args.config, cfg=cfg,
                     notify=None if args.json else note)
    code = result["exit_code"]
    error = result.get("error")

    if args.json:
        _dump(result)
    elif "answer" in result:
        print(result["answer"])
        print()
        if result["uncited"] and result["verdict"] != "not_in_sources":
            print(answer_mod.UNCITED_WARNING)
            print()
        elif result.get("unsupported_numbers") and result["verdict"] != "not_in_sources":
            print("CHECK: not found in the articles that were read: "
                  + ", ".join(result["unsupported_numbers"]))
            print()
        if result["verdict"] != "not_in_sources":
            for problem in result.get("citation_problems", []):
                print(f"CHECK: the answer {problem}")
            if result.get("answer_truncated"):
                print("CHECK: the answer was cut off at max_tokens and may be incomplete")
        _print_sources(result["sources"])
        if result.get("attribution"):
            print()
            print(f"Attribution: {result['attribution']}")
    elif result["sources"]:
        # The model is away, busy or refused its key: the passages that match
        # are still worth having, and nothing below was written by a model.
        print("No written answer: the answering model is not available. These passages are "
              "quoted from the articles.")
        for i, src in enumerate(result["sources"], 1):
            print()
            print(f"[{i}] {src['title']} — {src['url']}")
            if src.get("excerpt"):
                print(textwrap.fill(src["excerpt"], 88, initial_indent="    ",
                                    subsequent_indent="    "))
        if result.get("attribution"):
            print()
            print(f"Attribution: {result['attribution']}")

    if code == EXIT_NOT_IN_SOURCES:
        print("infoforge: not in the sources: the retrieved articles do not "
              "contain the answer (nothing was invented)", file=sys.stderr)
    elif code == EXIT_CITATION:
        print("infoforge: refused: the reply cited no sources, so it is not an answer from "
              "the library (--allow-uncited accepts it)", file=sys.stderr)
    elif error:
        print(f"infoforge: error: {error['message']}", file=sys.stderr)
    return code


# -------------------------------------------------------------------- search

def cmd_search(args) -> int:
    question = " ".join(args.question).strip()
    result = api.search(question, max_articles=args.max_articles, text=args.text,
                        ensure=not args.no_ensure, config=args.config)
    if args.json:
        _dump(result)
    else:
        for i, src in enumerate(result["sources"], 1):
            print(f"[{i}] {src['title']}  (score {src['score']:.1f}, {src['chars']} chars)")
            print(f"    {src['url']}")
            if src.get("excerpt"):
                print(textwrap.fill(src["excerpt"], 88, initial_indent="    ",
                                    subsequent_indent="    "))
    return EXIT_OK


# ---------------------------------------------------------------------- read

def cmd_read(args) -> int:
    result = api.read(" ".join(args.question), offset=args.offset, max_chars=args.max_chars,
                      ensure=not args.no_ensure, config=args.config)
    if args.json:
        _dump(result)
        return EXIT_OK
    print(result["title"])
    print(f"{result['url']} ({result['archive']}, {result['archive_date'] or 'date unknown'})")
    print()
    print(result["text"])
    print()
    if result["next_offset"] is not None:
        print(f"[{result['next_offset']} of {result['total_chars']} characters; continue with "
              f"--offset {result['next_offset']}]")
    print(f"Attribution: {result['attribution']}")
    return EXIT_OK


# --------------------------------------------------------------------- serve

def cmd_serve(args) -> int:
    cfg = load_config(args.config)
    action = args.action
    if action == "start":
        result = kiwix.ensure(cfg)
        print(f"container {kiwix.CONTAINER_NAME}: {result['state']} ({result['action']})")
        print(f"  serving: {', '.join(result['files'])}")
        print(f"  url: {cfg.kiwix_public_url}")
    elif action == "stop":
        result = kiwix.stop(cfg)
        print(f"container {kiwix.CONTAINER_NAME}: {result['state']} ({result['action']})")
    elif action == "recreate":
        files = kiwix.recreate(cfg)
        print(f"container {kiwix.CONTAINER_NAME}: recreated")
        print(f"  serving: {', '.join(files)}")
    else:  # status
        return _print_status(cfg, args.json)
    event("serve", action=action)
    return EXIT_OK


def _print_status(cfg: Config, as_json: bool = False) -> int:
    info = api.status(cfg=cfg)
    if as_json:
        _dump(info)
        return EXIT_OK
    if info.get("podman") is False:
        print("container: not managed (podman absent)")
    else:
        print(f"container {info['name']}: {info['state']}")
    if info.get("ps"):
        print(f"  {info['ps']}")
    print(f"  serving:    {', '.join(info['serving']) or '(none)'}")
    print(f"  configured: {', '.join(info['configured']) or '(none)'}")
    for book in info["archives"]:
        print(f"  archive:    {book['name']}: {book['articles']:,} articles, made "
              f"{book['date'] or 'on an unknown date'}")
    print(f"  url:        {info['kiwix_url']} "
          f"({'kiwix is answering' if info['kiwix_responding'] else 'kiwix is NOT answering'})")
    return EXIT_OK


def cmd_status(args) -> int:
    return _print_status(load_config(args.config), args.json)


# -------------------------------------------------------------------- doctor

def cmd_doctor(args) -> int:
    report = api.doctor(config=args.config)
    if args.json:
        _dump(report)
    else:
        print(doctor_mod.render(report))
    return EXIT_OK if report["ok"] else EXIT_FAILED


# ------------------------------------------------------------ support bundle

def _bundle_clean(value):
    """Redact for sharing: URL userinfo, secrets already ``***``, the home dir -> ``~``."""
    home = str(Path.home())
    if isinstance(value, dict):
        return {k: _bundle_clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_bundle_clean(v) for v in value]
    if isinstance(value, str):
        text = redact_url(value)
        return text.replace(home, "~") if home and home != "/" else text
    return value


def cmd_support_bundle(args) -> int:
    """One redacted JSON document to attach to a bug report. Never raises, never logs questions."""
    import platform
    bundle = {
        "infoforge": __version__,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()}",
        "config": None,
        "doctor": None,
    }
    try:
        bundle["config"] = api.config_show(config=args.config)
    except Exception as exc:  # a broken config is exactly what the bundle is for
        bundle["config"] = {"error": f"{type(exc).__name__}: {exc}"}
    try:
        bundle["doctor"] = api.doctor(config=args.config)
    except Exception as exc:
        bundle["doctor"] = {"error": f"{type(exc).__name__}: {exc}"}
    _dump(_bundle_clean(bundle))
    return EXIT_OK


# ----------------------------------------------------------------------- zim

def cmd_zim(args) -> int:
    if args.action == "list":
        return _zim_list(api.zim_list(config=args.config), args.json)
    if args.action == "verify":
        return _zim_verify(args)
    if args.action == "update":
        return _zim_update(args)
    return _zim_check_update(api.zim_check_update(config=args.config), args.json)


def _zim_list(result: dict, as_json: bool) -> int:
    if as_json:
        _dump(result)
        return EXIT_OK
    rows = result["zims"]
    print(f"zim_dir: {result['zim_dir']}")
    if not rows:
        print("  (no zims configured and none on disk)")
    for row in rows:
        flags = ("enabled" if row["enabled"] else "disabled") + \
                ("" if row["present"] else ", MISSING on disk")
        print(f"  {row['file']}  [{flags}]  {row['name']}")
    return EXIT_OK


def _zim_verify(args) -> int:
    note("reading every enabled archive in full; a 50 GB archive takes a few minutes")
    result = api.zim_verify(config=args.config)
    if args.json:
        _dump(result)
    else:
        for row in result["archives"]:
            print(f"  {row['file']}: {row['problem'] or 'whole, matches its checksum'}")
        if not result["ok"]:
            print("Fetch it again with: infoforge zim update --go --repair")
    return EXIT_OK if result["ok"] else EXIT_FAILED


def _zim_update(args) -> int:
    if not args.go:
        code = _zim_check_update(api.zim_check_update(config=args.config), args.json)
        if not args.json:
            print("Nothing was changed. `infoforge zim update --go` downloads, checks and "
                  "switches to a newer dump.")
        return code
    # `systemctl stop` and a shutdown send SIGTERM: let the switch undo itself.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    result = api.zim_update(args.file, keep_previous=args.keep_previous,
                            repair=args.repair, config=args.config)
    if args.json:
        _dump(result)
        return EXIT_OK
    for row in result["updated"]:
        if row["action"] == "updated":
            print(f"{row['file']}: now the {row['latest']} dump (was {row['local_date']})")
        elif row["action"] == "not_listed":
            if not args.quiet:
                print(f"{row['file']}: not in the Kiwix catalogue, left alone")
        elif not args.quiet:
            print(f"{row['file']}: already the newest dump ({row['latest']})")
    return EXIT_OK


# -------------------------------------------------------------------- health

def cmd_health(args) -> int:
    report = api.health(fix=args.fix, config=args.config)
    if args.json:
        _dump(report)
        return EXIT_OK if report["ok"] else EXIT_FAILED
    for text in report["fixed"]:
        print(f"infoforge: repaired: {text}")
    if report["problems"]:
        print("infoforge: the offline library is not answering properly: "
              + "; ".join(report["problems"]))
    elif not args.quiet:
        dates = ", ".join(f"{a['file']} of {a['date']}" for a in report["archives"])
        print(f"infoforge: the library answers ({dates})")
        for text in report["warnings"]:
            print(f"infoforge: note: {text}")
    return EXIT_OK if report["ok"] else EXIT_FAILED


# ---------------------------------------------------------------------- keys

def _read_new_key() -> str:
    """From a hidden prompt, or one line of piped input; never an argument."""
    if sys.stdin.isatty():
        return getpass.getpass("New key (not shown): ")
    return sys.stdin.readline()


def _ago(ts: float | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "never recorded"


def cmd_keys(args) -> int:
    cfg = load_config(args.config)
    if args.action == "list":
        rows = keys_mod.status(cfg)
        if args.json:
            _dump({"keys": rows})
            return EXIT_OK
        for row in rows:
            print(f"{row['name']}: {row['state']}")
            print(f"    for:         {row['used_for']}")
            print(f"    set in:      {row['where']}")
            print(f"    last worked: {_ago(row['last_worked'])}")
            if row["state"] == keys_mod.REJECTED:
                print(f"    refused:     {_ago(row['last_refused'])}")
        print("\nThis command never shows a key. "
              "infoforge keys test | set llm | remove llm")
        return EXIT_OK
    if args.action == "set":
        keys_mod.find(cfg, args.name)
        keys_mod._editable(cfg, args.name)   # say so before asking for a key
        keys_mod.set_key(cfg, args.name, _read_new_key())
        print(f"{args.name}: saved in {cfg.path}")
        cfg = load_config(args.config)
    elif args.action == "remove":
        keys_mod.remove_key(cfg, args.name)
        print(f"{args.name}: removed from {cfg.path}")
        return EXIT_OK
    names = [args.name] if args.action == "set" or args.name_given else \
        [keys_mod.slot_name(i) for i in range(len(cfg.endpoints))]
    results = [keys_mod.test(cfg, name) for name in names]
    if args.json:
        _dump({"tests": results})
    else:
        for row in results:
            print(f"{row['name']}: {row['message']}")
    return EXIT_OK if all(r["ok"] for r in results) else EXIT_FAILED


# ----------------------------------------------------------------------- web

def cmd_web(args) -> int:
    from . import web
    cfg = load_config(args.config)
    bind = args.bind or cfg.web_bind
    if bind not in doctor_mod.LOOPBACK_BINDS:
        warn(f"listening on {bind}: this page has no sign-in, so anything that can reach "
             "this machine can use it")
    port = args.port or cfg.web_port
    shown = f"[{bind}]" if ":" in bind else bind
    note(f"open http://{shown}:{port}/ (Ctrl-C stops it)")
    try:
        web.serve(cfg, bind=bind, port=port)
    except OSError as exc:
        raise InfoForgeError(f"cannot listen on {shown}:{port}: {exc.strerror}",
                             code="usage_error",
                             fix="Choose another port with --port or web_port.") from None
    except KeyboardInterrupt:
        pass
    return EXIT_OK


def _zim_check_update(result: dict, as_json: bool) -> int:
    if as_json:
        _dump(result)
        return EXIT_OK
    results = result["checked"]
    if not results:
        print("no zims configured to check")
    for row in results:
        if row["error"]:
            print(f"  {row['file']}: {row['error']}")
        elif not row["latest"]:
            print(f"  {row['file']}: the Kiwix catalogue does not list {row['family']!r}, so "
                  "its age cannot be compared")
        elif row["newer_available"] is None:
            print(f"  {row['file']}: the newest dump is {row['latest']}; the date of the local "
                  "copy is unknown (start kiwix-serve to read it)")
        elif row["newer_available"]:
            print(f"  {row['file']}: NEWER dump available ({row['latest']}, "
                  f"local {row['local_date']})")
        else:
            print(f"  {row['file']}: up to date (catalog {row['latest']}, "
                  f"local {row['local_date']})")
    print("\n(report only; nothing was downloaded)")
    return EXIT_OK


# -------------------------------------------------------------------- config

def cmd_config(args) -> int:
    if args.action == "schema":
        if args.json:
            _dump(api.config_schema())
            return EXIT_OK
        for row in schema.schema_rows():
            bound = f", {schema.BY_KEY[row['key']].range_text()}" \
                if row.get("minimum") is not None else ""
            req = "required" if row["required"] else f"default {row['default']!r}"
            print(f"{row['key']}  ({row['type']}{bound}; {req}; env {row['env']}; "
                  f"{row['level']})")
            print(f"    {row['description']}")
        return EXIT_OK

    shown = api.config_show(config=args.config)
    if args.json:
        _dump(shown)
        return EXIT_OK
    print(f"config file: {shown['config_file'] or '(none: environment only)'}")
    for row in shown["settings"]:
        value = row["value"]
        if isinstance(value, (list, dict)):
            value = json.dumps(value)
        print(f"  {row['key']:<16} = {value}   [{row['source']}]")
    print("\nsource: cli > env (INFOFORGE_<KEY>) > file > default; secrets shown as ***")
    return EXIT_OK


# -------------------------------------------------------------------- zimify

def cmd_zimify(args) -> int:
    cfg = None
    try:
        cfg = load_config(args.config)
    except InfoForgeError:
        # zimify is useful before any config exists; only the default output
        # directory depends on it.
        pass
    input_dir = Path(args.input_dir).expanduser()
    if args.output:
        output = Path(args.output).expanduser()
    else:
        base = cfg.zim_dir if cfg else Path.home() / "zims"
        output = base / f"{input_dir.resolve().name}.zim"

    report = zimify(input_dir, output, title=args.title or "",
                    description=args.description,
                    creator=args.creator, publisher=args.publisher)
    if report["built"]:
        print(f"built {report['zim']} from {report['files']} file(s)")
        print(f"  prepared HTML kept at {report['prep_dir']} (safe to delete)")
        print("  add it to the zims: list in your config, then: infoforge serve recreate")
    else:
        print("zimwriterfs is not installed, so the .zim was NOT built.")
        print(f"  prepared HTML site: {report['prep_dir']}")
        print("  install zimwriterfs (zim-tools), then run from that directory:")
        # shlex.join so a title/description containing spaces stays one
        # argument when the printed command is pasted into a shell.
        print("    " + shlex.join(report["command"]))
    if report.get("skipped"):
        print(f"  not included (subfolders and hidden files): {', '.join(report['skipped'])}")
    event("zimify", built=report["built"], files=report["files"])
    return EXIT_OK


# --------------------------------------------------------------------- parser

#: Flags each question-taking subcommand knows: name -> number of values it takes.
_QUERY_FLAGS: dict[str, dict[str, int]] = {
    "ask": {"--json": 0, "--strict": 0, "--allow-uncited": 0, "--max-wait": 1,
            "--priority": 1,
            "--max-articles": 1, "-h": 0, "--help": 0},
    "search": {"--json": 0, "--text": 0, "--no-ensure": 0, "--max-articles": 1,
               "-h": 0, "--help": 0},
    "read": {"--json": 0, "--no-ensure": 0, "--offset": 1, "--max-chars": 1,
             "-h": 0, "--help": 0},
}


#: Global options that, written after ask/search, are question text (hint only).
_GLOBAL_OPTIONS = ("--config", "--version", "-h", "--help")


def protect_query(argv: list[str]) -> list[str]:
    """Rewrite ``ask``/``search`` argv so the question can never be read as a flag.

    Only the subcommand's *own* known flags are flags; every other token — even
    one starting with ``-`` such as ``-5 degrees in kelvin?`` or ``--version``
    or ``--config=evil.yaml`` — belongs to the question.  A literal ``--``
    ends flag parsing explicitly.  Flags may still come before or after the
    question (``infoforge ask "q" --json``).  The result is argv with the
    flags first, then ``--``, then the question words, which argparse takes
    verbatim.
    """
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--config":
            i += 2
        elif tok.startswith("--config=") or tok in ("--version", "-h", "--help"):
            i += 1
        else:
            break
    if i >= len(argv) or argv[i] not in _QUERY_FLAGS:
        return argv
    known = _QUERY_FLAGS[argv[i]]

    flags: list[str] = []
    words: list[str] = []
    saw_dd = False
    j = i + 1
    while j < len(argv):
        tok = argv[j]
        if tok == "--":
            saw_dd = True
            words.extend(argv[j + 1:])
            break
        name, has_value, _ = tok.partition("=")
        if tok.startswith("-") and name in known and (not has_value or known[name] == 1):
            flags.append(tok)
            if known[name] == 1 and not has_value and j + 1 < len(argv):
                j += 1
                flags.append(argv[j])
        else:
            words.append(tok)
        j += 1
    if (not saw_dd and words and (words[0] in _GLOBAL_OPTIONS
                                  or words[0].startswith("--config="))):
        warn(f"'{words[0]}' is read as part of the question here; global options "
             f"go before the subcommand (infoforge --config X {argv[i]} ...), "
             "and '--' ends options")
    return [*argv[:i + 1], *flags, "--", *words]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="infoforge",
        description="Ask questions grounded in local Kiwix ZIM archives.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version",
                        version=f"infoforge {__version__}")
    parser.add_argument("--config", metavar="PATH",
                        help="config file to use (default: $INFOFORGE_CONFIG, then "
                             "$XDG_CONFIG_HOME/infoforge/config.yaml, then "
                             "~/.config/infoforge/config.yaml)")
    sub = parser.add_subparsers(dest="command", required=True)

    ask = sub.add_parser("ask", help="answer a question from local ZIM sources",
                         allow_abbrev=False)
    ask.add_argument("question", nargs="+",
                     help="the question; anything that is not an ask flag is part of it "
                          "(use -- to be explicit)")
    ask.add_argument("--json", action="store_true", help="machine-readable output")
    ask.add_argument("--strict", action="store_true",
                     help="the default since 2.3: exit 4 if the answer cites none of the "
                          "sources (accepted for older scripts)")
    ask.add_argument("--allow-uncited", action="store_true",
                     help="exit 0, with a warning, for an answer that cites no source")
    ask.add_argument("--max-wait", type=int, metavar="SECONDS",
                     help="longest wait for a busy model before giving up "
                          "(default: hold_wait_s, 300)")
    ask.add_argument("--priority", type=int, choices=(1, 2, 3), metavar="{1,2,3}",
                     help="how urgent this is for a StudioForge server: 1 a person is waiting, "
                          "2 automated work somebody waits for, 3 background (default: the "
                          "config's priority, else 1 in a terminal and 2 otherwise)")
    ask.add_argument("--max-articles", type=int, metavar="N",
                     help="override max_articles from the config")
    ask.set_defaults(func=cmd_ask)

    search = sub.add_parser("search", help="retrieval only: show the sources",
                            allow_abbrev=False)
    search.add_argument("question", nargs="+",
                        help="the query; anything that is not a search flag is part of it "
                             "(use -- to be explicit)")
    search.add_argument("--json", action="store_true", help="machine-readable output")
    search.add_argument("--text", action="store_true",
                        help="with --json: include each source's extracted text")
    search.add_argument("--no-ensure", action="store_true",
                        help="never create/start the kiwix container: fail fast "
                             "(exit 2, code kiwix_unreachable) if kiwix-serve is down")
    search.add_argument("--max-articles", type=int, metavar="N",
                        help="override max_articles from the config")
    search.set_defaults(func=cmd_search)

    read = sub.add_parser("read", help="print one article's text, by exact title or URL",
                          allow_abbrev=False)
    read.add_argument("question", metavar="article", nargs="+",
                      help="the article's exact title, or a url from a search result")
    read.add_argument("--json", action="store_true", help="machine-readable output")
    read.add_argument("--offset", type=int, default=0, metavar="N",
                      help="start at character N (next_offset of the previous part)")
    read.add_argument("--max-chars", type=int, metavar="N",
                      help=f"characters to print (default: max_chars; at most {api.MAX_READ_CHARS})")
    read.add_argument("--no-ensure", action="store_true",
                      help="never create/start the kiwix container: fail fast if it is down")
    read.set_defaults(func=cmd_read)

    serve = sub.add_parser("serve", help="kiwix-serve container lifecycle")
    serve.add_argument("action", choices=("start", "stop", "status", "recreate"))
    serve.add_argument("--json", action="store_true", help="machine-readable (status only)")
    serve.set_defaults(func=cmd_serve)

    status = sub.add_parser("status", help="container + endpoint status")
    status.add_argument("--json", action="store_true", help="machine-readable output")
    status.set_defaults(func=cmd_status)

    doctor = sub.add_parser("doctor", help="check every link in the chain")
    doctor.add_argument("--json", action="store_true", help="machine-readable output")
    doctor.set_defaults(func=cmd_doctor)

    bundle = sub.add_parser("support-bundle",
                            help="print a redacted diagnostic report to attach to a bug report")
    bundle.set_defaults(func=cmd_support_bundle)

    zim = sub.add_parser("zim", help="ZIM registry")
    zim.add_argument("action", choices=("list", "check-update", "update", "verify"),
                     help="update: replace an archive with the newest dump (needs --go); "
                          "verify: read the archives in full against their checksum")
    zim.add_argument("--go", action="store_true",
                     help="update: really download and switch (a dump can be 50 GB)")
    zim.add_argument("--file", metavar="NAME", help="update: only this archive")
    zim.add_argument("--repair", action="store_true",
                     help="update: read each archive in full first and fetch a damaged one "
                          "again, even when there is no newer dump")
    zim.add_argument("--keep-previous", action="store_true",
                     help="update: keep the old archive as <name>.previous")
    zim.add_argument("--quiet", action="store_true",
                     help="update: print nothing when there is nothing newer")
    zim.add_argument("--json", action="store_true", help="machine-readable output")
    zim.set_defaults(func=cmd_zim)

    health = sub.add_parser("health", help="does the library answer? one line, for a timer")
    health.add_argument("--quiet", action="store_true", help="print nothing when healthy")
    health.add_argument("--fix", action="store_true",
                        help="start or recreate a stopped or stale kiwix container")
    health.add_argument("--json", action="store_true", help="machine-readable output")
    health.set_defaults(func=cmd_health)

    keys = sub.add_parser("keys", help="list, set, test or remove the keys (never shown)")
    keys.add_argument("action", nargs="?", default="list",
                      choices=("list", "set", "test", "remove"))
    keys.add_argument("name", nargs="?", default=None,
                      help="llm (the default), fallback-1, ...")
    keys.add_argument("--json", action="store_true", help="machine-readable (list and test)")
    keys.set_defaults(func=cmd_keys)

    web = sub.add_parser("web", help="ask and read in a browser")
    web.add_argument("--port", type=int, metavar="N", help="default: web_port (8091)")
    web.add_argument("--bind", metavar="ADDRESS", help="default: web_bind (127.0.0.1)")
    web.set_defaults(func=cmd_web)

    config = sub.add_parser("config", help="show the effective settings or the schema")
    config.add_argument("action", choices=("show", "schema"))
    config.add_argument("--json", action="store_true", help="machine-readable output")
    config.set_defaults(func=cmd_config)

    zf = sub.add_parser("zimify", help="build a .zim from a folder of docs")
    zf.add_argument("input_dir")
    zf.add_argument("-o", "--output", metavar="FILE",
                    help="output .zim path (default: <zim_dir>/<dirname>.zim)")
    zf.add_argument("--title")
    zf.add_argument("--description", default="Local knowledge base")
    zf.add_argument("--creator", default="InfoForge",
                    help="zimwriterfs --creator (mandatory metadata)")
    zf.add_argument("--publisher", default="InfoForge",
                    help="zimwriterfs --publisher (mandatory metadata)")
    zf.set_defaults(func=cmd_zimify)

    return parser


def _degrade_unprintable() -> None:
    """Never crash on a character the console or pipe cannot encode: one Japanese
    title used to end the run after the answer had been worked out."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            if stream.errors == "strict":
                stream.reconfigure(errors="replace")


def _failure_payload(args, exc: BaseException) -> dict:
    if args.command == "search":
        return api.failure(exc, query=clean_line(" ".join(args.question))[:200], sources=[])
    return api.failure(exc)


def main(argv: list[str] | None = None) -> int:
    """Run a command.  With ``--json`` there is one JSON object on every exit."""
    _degrade_unprintable()
    parser = build_parser()
    raw = list(sys.argv[1:] if argv is None else argv)
    line = protect_query(raw)
    try:
        args = parser.parse_args(line)
    except SystemExit as exc:
        if exc.code == EXIT_CONFIG and "--json" in (line[:line.index("--")] if "--" in line
                                                    else line):
            _dump(api.failure(InfoForgeError("the command line was not understood; the reason "
                                             "is on stderr", code="usage_error")))
        raise
    if args.command == "keys":
        args.name_given = args.name is not None
        args.name = args.name or keys_mod.PRIMARY
    as_json = getattr(args, "json", False)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        if as_json:
            _dump({"ok": False, "exit_code": EXIT_INTERRUPTED, "reason": REASON_OTHER,
                   "error": info_for_code("interrupted")})
        print("infoforge: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    except Exception as exc:
        if not isinstance(exc, InfoForgeError) and os.environ.get("INFOFORGE_DEBUG"):
            raise
        payload = _failure_payload(args, exc)
        if as_json:
            _dump(payload)
        print(f"infoforge: error: {payload['error']['message']}", file=sys.stderr)
        if not isinstance(exc, InfoForgeError):
            print("  (set INFOFORGE_DEBUG=1 to see the traceback)", file=sys.stderr)
        return payload["exit_code"]


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
