# Changelog

All notable changes to InfoForge. Format: [Keep a Changelog](https://keepachangelog.com/);
versions follow [Semantic Versioning](https://semver.org/). Exit codes and the
`reason` strings of `ask --json` are a stable contract and have not changed
since 2.0.0.

## [Unreleased]

### Added
- Settings on the reader page shows the themes as small pictures; pointing at one tries it on. A theme can be made from a colour of
  your own, and "Match system" takes one theme for day and one for night.
- Text size, font, line spacing, density, contrast and motion can be set for this browser, in the same window.
- The page glides from the question to the articles and back; not for people who asked for less motion.
- The reader page has one Settings window: the theme, whether an answer is written, and the state of
  the library and the model with **Check now**. It replaces the footer with the theme list and the
  separate "Library status" window.
- While an answer is being written the page says how long it has taken and offers **Stop**. A written
  answer has **Copy answer**, which adds the articles and their date. What fails offers **Try again**.
- `/read/…?q=<question>`: the bar over an article leads back to the results it was opened from. The
  question is used for that link only; it is neither logged nor sent to kiwix-serve.

### Changed
- The Settings window keeps its title and its close button in view while it scrolls. On a phone they used to scroll away.
- The shared interface parts come from CoreForge 3.0, the new name of the kit.
- Going back from an article shows the results at once. The page used to ask the model the same
  question again. The last eight results are kept in the tab (`sessionStorage`) and go when it is
  closed; reloading the page asks afresh.
- A question whose answer is being written right now is not sent to the model a second time: pressing
  Enter twice, switching the answer off and on, or opening an article and coming back picks up the one
  that is on its way. If it was finished while the article was open, it is written again, because
  nothing is kept on the server once an answer is sent. "Back to the results" in an article that was
  opened in a new tab asks again too: results belong to the tab they were shown in.
- The article names in square brackets inside an answer are links.
- "Write an answer from the articles" acts at once on the question on screen, in both directions.
- When two answers are already being written, the page waits for a place, for up to a minute, before
  it says so.
- A library that is not answering is reported on the first screen, before a question is typed. A
  failed search shows what InfoForge reported in a fold-out, with the way to fix it.

- The switches show a tick when on and a cross when off (ThemeForge 2.2.0).
- The copy of ThemeForge in the page is refreshed by ThemeForge's own command, which keeps a record of
  every file and runs these tests first. [docs/UI.md](docs/UI.md) says how the page is built.

### Fixed
- The status no longer says "Set in not set" for a key that comes from nowhere.

## [2.6.0] - 2026-12-24

### Added
- `ask --priority 1|2|3` and the config key `priority`, for a StudioForge server that several
  programs share. Left alone, a question on the reader page or in a terminal goes ahead (1) and
  one from an agent, MCP or a script comes after it (2). Every question used to be sent as
  background work (3).

## [2.5.0] - 2026-12-23

### Added
- `web_users`: only the people named there may use the reader page through Tailscale Serve.
  `doctor` warns when the page can be reached from elsewhere and nobody is named.
- `infoforge zim update --go --repair` reads each archive in full and fetches a damaged one again.
  One that is missing or cut short is fetched again without the option, even when no newer dump
  exists. A good copy that `--keep-previous` left under the same name is put back
  first.

### Changed
- A model server that refuses the key or the model name no longer ends the question: the next
  fallback is asked. The refusal is the error reported when none of them answers.
- A download that loses its connection continues by itself, and the monthly update is tried up to
  three more times, two hours apart.
- When this machine, not the new archive, is what made a switch fail, the download is kept for the
  next try. It used to be set aside as `.rejected`, which blocked every later update.
- The installer uses uv's own Python, so an upgrade of the system's Python no longer breaks the
  installed command, and it restarts a reader page that an earlier run set up.
- The reader page waits at most four minutes for an answer and serves at most 64 connections.

### Fixed
- A question made of filler words ("of the of the ...") kept kiwix-serve busy until the time limit.
  Slow title lookups now leave time for the search, and a search that failed is not repeated in
  other words.
- "What is a novel?" did not find the article "Novel".
- "Water does not contain carbon", an answer about the article "Water", was taken for a refusal.
- An update whose undo was cut off left the config naming a file that did not exist.
- A disk that fills up during a download gets its space back.
- `keys set` keeps the comment behind the `api_key` value.

## [2.4.0] - 2026-12-23

### Security
- **A long question could use up the machine's memory.** Every sub-phrase of the question was
  built before the list was cut: 1,500 words needed more than 2 GB, a few thousand far more. All
  earlier versions have this fault, on the CLI, the MCP server and the Python API. A question is
  now limited to 4,000 characters, and the work done on it no longer grows with its length.
- A fallback without its own `api_key` gets the primary's key only when it is the same server.
- `~/.netrc` no longer replaces the configured key. A password in `kiwix_url` is no longer
  copied into citations, and a key or password echoed by the model server is not printed.
- A model reply or a page made of one repeated symbol or tag no longer stalls InfoForge, and a
  server's reply is limited to 32 MB.
- An article address with `..` in it is refused.

### Added
- `infoforge read` (CLI, API, MCP): the whole text of one article, part by part.
- Every source carries `archive` and `archive_date`; the answer to a question about "now" says in
  its text that it comes from a snapshot (`time_sensitive`).
- `citation_problems` (a citation of something the model was not given), `answer_truncated`,
  `cited` per source, `truncated` per source.
- Settings `kiwix_timeout_s`, `total_timeout_s`, `max_tokens`: limits for a whole step, not per
  byte received.

### Changed
- Only the articles an answer names are printed under "Citations:"; the others are "Also read".
- With `--json` every command prints one JSON object on every exit, a crash and a bad flag
  included.
- `zimify` skips hidden files (`.env`) and subfolders and says so, and no longer overwrites a
  file whose converted name collides with another.

### Fixed
- Refusals that left as answers ("ANSWERED: The sources do not say...", a guess after
  `NOT_IN_SOURCES:`, a curly apostrophe), and answers taken for refusals ("Penguins cannot be
  found in the Arctic").
- A reply that is empty, only reasoning, or cut off before the answer is not an answer.
- Facts changed on the way to the model: "Height330 m", 10^24 as 1024, table cells in the wrong
  column, hidden sort keys, numbers cut in half.
- "What's", "C++", years 2001 to 2009, "Iron maiden" beside "Iron Maiden", and words that never
  occur together in one article.
- Other CC BY-SA archives were credited to Wikipedia.
- The DisPatch add-on returned the start of an extract instead of the passage that matched.

## [2.3.0] - 2026-12-22

### Changed
- **An answer that cites none of its sources is refused** (exit 4, `uncited`) without
  `--strict` too. `--allow-uncited` (API: `strict=False`) accepts it with the old warning;
  `--strict` stays accepted.
- **A library that could not be searched is no longer reported as "no sources found"**
  (exit 3, which callers are told to treat as a real answer). A search error, an archive
  kiwix-serve does not serve, an empty or unindexed archive, or matches that cannot be
  opened are now `search_failed` (exit 2).
- Retrieval finds the right article far more often. Titles are looked up directly and as
  they are written ("Speed of light"), question verbs and symbols no longer match titles
  ("Invented", ".work"), redirects are followed to the article and counted once, and the
  text of the best candidates decides the order.
- A source counts as cited by its number too (`[2]`), and a one-word title only as a whole,
  capitalised word: "party" no longer cites "Art".
- `ask` without a reachable model prints the passages that match, marked as quotes.
- `doctor` opens random articles and searches for them instead of asking for the word
  "water", and shows each archive's size and date.
- `serve recreate` pulls a missing image before it removes the running container.

### Added
- `infoforge web`: a reader page for phone and desktop.
- `infoforge zim update --go`: download, verify, switch, and roll back an archive that does
  not answer. `infoforge zim verify` reads an archive against its own checksum.
- `infoforge health` (`--quiet`, `--fix`) with optional systemd timers, and
  `deploy/install.sh --with-web --with-health --with-update`.
- `infoforge keys`: list, set, test and remove keys by name; `api_key_file` reads one from
  a managed file. Error codes `key_missing` and `key_rejected` say which key and where.
- `ask --max-wait`; `excerpt` on every source and `unsupported_numbers` in `ask --json`
  (figures in the answer that stand in none of the sources).
- Settings `api_key_file`, `corpus_max_age_days`, `web_bind`, `web_port`, `web_hosts`.

### Fixed
- `zim check-update` never matched a flavoured Wikipedia archive (`..._nopic`), and called an
  archive without a date in its name up to date. It reads the date from kiwix-serve now and
  says when it cannot tell.
- A truncated archive is reported by `doctor`.
- `doctor` failed to flag a model the server does not serve: when the endpoint lists several
  models and `model_id` is not among them, the `llm` row now FAILS (every `ask` would be
  rejected). With a single listed model (a single-model server may ignore the name) it stays a
  warning, and the table now shows it as `[WARN]` and counts it in the summary line.

## [2.2.1] - 2026-11-01

Same as 2.2.0 plus what its first CI run needed (the `v2.2.0` tag was pushed before this
landed, so it is superseded rather than moved).

### Added
- `infoforge support-bundle` prints one redacted JSON report (version, Python, OS, effective
  config with secrets and URL userinfo masked, the `doctor` result, home directory shown as `~`)
  to attach to a bug report; it never logs a question (#9).

### Fixed
- CI: `certifi` bumped to 2026.10.23 (pip-audit PYSEC-2026-4320); workflow actions pinned to commit SHAs;
  the privacy scanner no longer flags this project's own public repo and image names.

## [2.2.0] - 2026-11-01

November 2026 monthly update: the MIT-0 relicense, the two October fixes, and the
review items filed as GitHub issues #2–#18 (every one that did not need the
maintainer's account or a new feature).

### Added
- `infoforge ask/search` print a stderr hint when the question starts with
  `--config`, `--config=…` or `--version` and no `--` was given: global options
  go before the subcommand. The text is still searched literally, as before (#2).
- Error code `podman_timeout` (exit 2, additive): a read-only podman call
  (`container exists`, `inspect`, `ps`) that does not answer in 15 s no longer
  hangs `status`, `doctor` and the MCP tools. `run`/`start`/`stop`/`rm` are not
  time-boxed (an image pull may take minutes) (#11).
- `zimify` validates the ZIM `--title` (max 30 characters, including the
  folder-name default) and `--description` (max 80) before any prep work (#17).
- A test that `deploy/compose/compose.yml`'s default `INFOFORGE_TAG` equals the
  package version (#7).

### Changed
- `infoforge status` without podman prints `container: not managed (podman
  absent)` and says whether kiwix is answering, instead of `unavailable`;
  `--json` is unchanged (#3).
- Boolean settings and `INFOFORGE_*` overrides accept `1`/`0`/`on`/`off` as
  well as `true`/`false`/`yes`/`no` (#14).
- The DisPatch add-on returns its failures (library unavailable, timed out,
  empty query, no articles) as DisPatch `ToolResult(ok=False)` when it runs
  inside DisPatch, so they are no longer recorded as successful tool results;
  outside DisPatch they stay plain strings. Nothing is imported from DisPatch at
  import time (#15).
- `SECURITY.md` points to GitHub private vulnerability reporting instead of a
  placeholder address (#5).

- **Licence: MIT No Attribution (MIT-0).** You can use, copy, change and ship InfoForge with no
  conditions; no copyright notice has to be kept. You don't need to credit this project — but if you
  do, a link back is appreciated. `LICENSE`, `pyproject.toml` (`MIT-0`), the Docker image label and the
  README say so. Releases up to 2.1.0 were MIT. Retrieved ZIM content keeps its own licence.

### Security
- A `user:password@` part in `base_url` (primary or fallback) is redacted to
  `***@` in the event log, warnings, `doctor` output, `config show` and any
  exception text that embeds the URL. Requests still use the real URL (#13).
- Log files written by 2.0 (plaintext `question`, `titles`, `cited`) and by
  pre-release 2.1 builds (`question_sha256`) are scrubbed automatically: while
  `log_questions` is off, the first digest-mode question per process rewrites
  `log.jsonl` and its rotated copies (0600 temp file + rename, under the
  rotation lock, best effort); old records keep only `question_chars`, and one
  `log_scrub` event records the rewrite (#18).
- Log rotation takes an `O_EXCL` `log.jsonl.lock` (stale after 60 s), so two
  writers (the MCP server, DisPatch) can no longer double-rotate and drop the
  oldest file (#12).

### Fixed
- `api.py` said DisPatch gives the add-on 8 s; the add-on time-boxes itself to
  12 s and DisPatch imposes no deadline (#16).
- README "Privacy" described the digest as a SHA-256 prefix; it has been a keyed
  HMAC since 2.1.0. `THIRD_PARTY_NOTICES.md` now says MIT-0.
- Questions with non-ASCII words were searched in pieces: the keyword
  tokenizer only knew `[A-Za-z0-9]`, so "Galápagos" became "Gal pagos" and
  "Zürich" became "Z rich" (CJK words vanished). Tokens and title words now
  take letters and digits of any script.
- Article text with non-ASCII letters came back as mojibake ("GalÃ¡pagos",
  "AsociaciÃ³n") in `search --text`, `ask` and the MCP/DisPatch tools:
  kiwix-serve sends article HTML as `text/html` without a charset and
  `requests` decoded it as ISO-8859-1. A missing charset now means UTF-8.
- `infoforge doctor` no longer fails `config perms` for a key that lives in the
  environment: only an `api_key` written in the config *file* is checked. On a
  filesystem that cannot carry POSIX modes (a Windows or macOS bind mount into a
  container always shows 777) a key in the file is a `WARN` ("move the key to
  the environment"), not a `FAIL`; a world-readable key on a normal filesystem
  still fails. The human table now prints `WARN` for rows whose detail starts
  with `WARNING` (`--json` output is unchanged).

## [2.1.0] - 2026-10-18

Hardening, a library API, and two new ways to consume InfoForge (MCP server and
DisPatch add-on). No new retrieval or generation features: no embeddings, no
new ranking.

### Added
- **Library API** `infoforge.api` (`search`, `ask`, `status`, `doctor`, `zim_list`,
  `zim_check_update`, `config_show`, `config_schema`) returning plain dicts; the
  CLI is now a thin printer over it. `search --json [--text]` output is
  byte-identical to 2.0 (golden-file test).
- **MCP server** `infoforge-mcp` (stdio; extra `infoforge[mcp]`, `mcp>=1.23,<3`) with
  five read-only tools: `search`, `ask`, `status`, `doctor`, `zim_list`.
- **DisPatch add-on** `infoforge_dispatch` (entry point `dispatch.extensions`,
  extra `infoforge[dispatch]`) registering the `wiki_search` live tool.
- **Error catalog** `infoforge.errors`: every exit code, `reason` and a new
  fine-grained `error.code` with message, fix and docs link. `--json` output
  carries `error: {code, message, fix, docs}`; `search --json` failures now print
  JSON too.
- **Settings schema** `infoforge.settings_schema` for all keys; `INFOFORGE_<KEY>`
  environment overrides for every key (precedence: CLI flag > env > file >
  default); a config *file* is optional when the environment supplies
  `model_id` and `base_url`; `infoforge config show [--json]` and
  `infoforge config schema [--json]`; unknown keys now warn.
- `search --no-ensure`: never creates, starts or recreates the container; fails
  fast (exit 2, `kiwix_unreachable`) if kiwix-serve is down.
- `kiwix_image_tag` setting (default `3.8.2`): the kiwix-serve image is pinned by
  tag instead of floating.
- `log_questions` setting (default `false`).
- `zims[].license` and CC BY-SA 4.0 attribution: `ask` prints an `Attribution:`
  line; `ask --json` adds `attribution` and a `license` per source.
- Generated reference docs `docs/reference/{cli,config,errors,mcp}.md`
  (`scripts/gen_docs.py`, drift-tested and checked in CI).
- `doctor`: config-file permission check when an `api_key` is set, an exposure
  warning for a non-loopback `kiwix_bind`, and the container check is skipped
  (not failed) when podman is not installed.
- `deploy/install.sh --uninstall` (keeps config, ZIMs and logs).
- `CHANGELOG.md`, `SECURITY.md`, `THIRD_PARTY_NOTICES.md`; README platform
  statement, network-use table and `search --text` documentation.
- Tests: socket/subprocess guard in `tests/conftest.py`; coverage for `doctor`,
  `cli`, the API, MCP, the add-on, and the podman-free bring-your-own-kiwix path.
  CI runs `pip-audit` and the docs-drift check.

### Changed
- **`ask --json` `error` is now an object** `{code, message, fix, docs}`; it was a
  string (`message` is the old string). Non-zero exits 4 and 6 now carry an
  `error` too. Everything else in the envelope is unchanged.
- **Default `kiwix_port` is 8090 for fresh configs** (`config.example.yaml`,
  `install.sh`). 8080 collides with the StudioForge panel. A config file that
  omits `kiwix_port` keeps 8080, so existing installs are not moved.
- `ask`/`search`: a question that starts with `-` is searched, not parsed as an
  option, and `--` is accepted; `--config=` inside a question cannot re-point the
  config. Abbreviated long options are no longer accepted.
- The config file is found via `$XDG_CONFIG_HOME` like `install.sh` does.
- The `book` segment of kiwix URLs is percent-encoded as a single path segment.
- The event log is mode 0600, rotated at 1 MB (3 files), and stores a keyed digest
  (`question_hmac`: HMAC-SHA-256 under a random per-install `question.key` kept 0600
  beside the log) and the length instead of the question text by default. An unkeyed
  hash would let anyone holding the log confirm a guessed question.
- `max_articles` passed to `ask`/`search` (CLI `--max-articles`, the library API, MCP)
  must be >= 1: a 0 or negative value is a `usage_error` (exit 2). It used to fall back
  to the config (0) or retrieve nothing and report `no_sources` (negative).
- `status` works without podman. `urllib3` 2.7.0 -> 2.8.0 (fixes three advisories).
- `install.sh`: the legacy `~/localwiki` migration is now an isolated, optional block.
- Test fixtures use ports 11234/11235/18080 instead of the live 1234/1235/8080.

### Fixed
- `enabled: "false"` (a quoted string) in `zims:` silently enabled the ZIM.
- `zims[].file` accepted backslashes (`a\b.zim`); it now must be a bare filename.
- The installer could seed a config the CLI never read when `XDG_CONFIG_HOME` was set.
- `zimify`: the `zimwriterfs` command it runs (or prints) lacked the `--illustration` and `--name`
  arguments that zim-tools 3.x makes mandatory, so the build failed with "too few arguments"; a
  48x48 `illustration.png` is now written into the prepared directory and both flags are passed.
- README install lines pointed at PyPI (`pip install 'infoforge[mcp]'`), where InfoForge is not
  published; they now install from the clone. `deploy/compose` defaulted `INFOFORGE_TAG` to `2.0.0`
  (now `2.1.0`) and published kiwix on 8081 (now 8090, the native default); `docs/deploy/docker.md`
  no longer claims `doctor` fails inside the stack.
- `infoforge-mcp` reports its version in the MCP initialize handshake (SDK 2.x).
- A `kiwix_url` with a path prefix (kiwix-serve `--urlRootLocation`, e.g. behind a
  reverse proxy) works: the root was read as the book name, so every article fetch
  404'd and retrieval found nothing.
- `ask` attribution found the configured `license` of a ZIM whose name needs
  percent-encoding (spaces, `+`, ...) again.
- `zimify .` no longer passes an empty `--title` (zimwriterfs refuses it).
- `install.sh --uninstall` no longer misses an installed CLI when `uv tool list | grep -q`
  trips over `pipefail`, and names the log path the CLI actually uses.
- `config show` labels a `kiwix_port` kept at 8080 for an existing file as
  `legacy_default`, not `default`.
- podman runs with stdin at /dev/null, so under `infoforge-mcp` (whose stdin is the
  protocol stream) the `status`/`doctor` tools cannot hand it to a child.
- Docs said `docker compose down -v` deletes the log volume; it does not (the `infoforge` service is
  behind the `cli` profile) — `docker compose --profile cli down -v` does. The containers workflow
  referenced `sigstore/cosign-installer@v4`, which does not exist; it now uses `@v3`.

## [2.0.0]

First packaged release: `ask`, `search` (with `--text`), `serve`, `status`,
`doctor`, `zim`, `zimify`; the 0/2/3/4/5/6 exit-code contract; the
`ANSWERED:` / `NOT_IN_SOURCES:` verdict.
