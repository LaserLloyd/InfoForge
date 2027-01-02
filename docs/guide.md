# User guide

The CLI, exit codes, configuration, privacy, using InfoForge from an agent, troubleshooting and contributing.

## The CLI

Full reference: [docs/reference/cli.md](reference/cli.md) (generated from
the code).

| Command | What it does |
|---|---|
| `infoforge ask "…"` | The whole pipeline: retrieve, ground, answer, cite. `--json` for machine output, `--allow-uncited` to accept an answer that cites nothing (refused by default), `--max-wait N` to give up on a busy model sooner, `--max-articles N` to override the config. Always ensures kiwix is up (starts the container if needed). |
| `infoforge search "…"` | Retrieval only — the ranked articles, no LLM. The fastest way to see *why* an answer came out the way it did. `--json` prints `{"query", "sources": [{title, url, score, chars}]}`; **`--json --text`** adds each source's extracted article text (already cut around the query's keywords) so a caller can answer with its own model. `--max-articles N` overrides the config. **`--no-ensure`** never creates, starts or recreates the container: if kiwix-serve is down it fails fast (exit 2, `error.code: kiwix_unreachable`) — what a caller on a deadline wants. |
| `infoforge read "Title"` | One article's text, by exact title or by a url from a search. `--offset N` continues where the last part ended. |
| `infoforge serve start` | Bring the `infoforge-kiwix` container up (recreating it if the ZIM set changed). |
| `infoforge serve stop` | Stop the container. |
| `infoforge serve status` | running / exited / not created. `--json` supported. |
| `infoforge serve recreate` | Force a rebuild of the container — the way to pick up a ZIM you just added. |
| `infoforge status` | Container, ZIMs, endpoint. `--json` supported. Works without podman (`--json` says `state: unavailable`; the table says `not managed`). |
| `infoforge doctor` | The health table. Start here when anything is wrong. `--json` supported. |
| `infoforge config show` | The effective settings, where each value came from (`cli` / `env` / `file` / `default`), secrets redacted. `--json` supported. |
| `infoforge config schema` | Every setting with type, default, range and environment variable. `--json` prints a JSON Schema. |
| `infoforge zim list` | The configured ZIMs, which exist on disk, which are enabled. `--json` supported. |
| `infoforge zim check-update` | Ask the Kiwix library catalogue whether a newer dump exists. Reports only; it says so when it cannot tell. |
| `infoforge zim update --go` | Replace an archive with the newest dump, verified ([below](#keeping-the-library-current)). Without `--go` it only reports. |
| `infoforge zim verify` | Read the enabled archives in full against their own checksum. |
| `infoforge health` | One line: does the library answer? `--quiet` says nothing when it does, `--fix` restarts a stopped or stale container. |
| `infoforge keys` | The keys by name, where each is set and whether it works ([below](#keys)). Never a value. |
| `infoforge web` | The reader page on `http://127.0.0.1:8091/` ([below](#the-reader-page)). |
| `infoforge zimify <dir>` | Turn a folder of Markdown/HTML into a small `.zim` you can serve alongside Wikipedia. |

Global: `--config PATH` (which config file), `--version`.

### Questions that start with a dash

For `ask` and `search`, only the command's own flags are flags; **everything
else is part of the question**. `infoforge search -5 degrees in kelvin` and
`infoforge search --version` search for exactly that text, and `--config=…` in
a question cannot re-point the config. Flags may come before or after the
question, and a literal `--` ends flag parsing explicitly. Anything that passes
user text on a command line should use it:

```bash
infoforge search --json --text --no-ensure --max-articles 3 -- "$USER_TEXT"
```

### Exit codes

They are the contract an agent scripts against (unchanged since 2.0):

| Code | `reason` (`--json`) | Meaning |
|---|---|---|
| `0` | `answered` | Answered, grounded in retrieved sources. |
| `1` | — | `doctor` found a failing check (or an unexpected crash). |
| `2` | `config` | Config, usage or infrastructure error: a bad or missing config, a question that is empty, kiwix-serve unreachable, podman problems, a `zimify` failure, or an LLM 4xx. The finer `error.code` says which. |
| `3` | `no_sources` | Nothing relevant found — **no answer was invented**. |
| `4` | `uncited` | The model answered without citing any source it was given, so the answer is refused. Before 2.3 this needed `--strict`; `--allow-uncited` gives the old exit 0 with a warning. |
| `5` | `llm_unreachable` | No LLM was reachable. The retrieved sources are still printed, so search alone remains useful. |
| `6` | `not_in_sources` | Articles were found, but the model says **they do not contain the answer**. Its one-line explanation and the sources are still printed. Applies with or without `--strict`. |

How exit 6 is decided: the prompt tells the model to open its reply with
`ANSWERED:` or `NOT_IN_SOURCES:`; InfoForge reads that marker (tolerating
markdown, case and a leaked reasoning preamble — the last marker wins) and
strips it from the printed answer. If a model omits the marker, the first
sentence of the reply is checked against common refusal phrasing instead, and
`--json` reports `verdict_source: "fallback"`. A refusal usually names an
article ("Eiffel Tower does not mention…"), which is why the citation check on
its own could never catch one.

With `--json`, `ask` prints **one JSON object on every exit** except a crash —
always with `ok`, `exit_code`, `reason`, `question` and `sources` (empty when
retrieval found nothing); a successful or exit-6 run adds `answer`, `verdict`,
`verdict_source`, `model_id`, `cited`, `uncited`; every non-zero exit adds
`error: {code, message, fix, docs}`. Each source row carries its `license`, and
`attribution` is a ready-made credit line. `ok` is `true` only for exit 0.
`search --json` failures print the same `ok`/`exit_code`/`reason`/`error` shape
(with `query` and empty `sources`) on stdout.

> 2.1 change: `error` in `ask --json` used to be a plain string; it is now the
> `{code, message, fix, docs}` object (`message` is the old string). Exit codes
> and `reason` strings did not change. The catalog is
> [docs/reference/errors.md](reference/errors.md).

---

## Configuration

Real config lives **outside the repo** at
`$XDG_CONFIG_HOME/infoforge/config.yaml` (`~/.config/infoforge/config.yaml` when
unset); `--config PATH` or `INFOFORGE_CONFIG` pick another. The repo ships
`config.example.yaml` with loopback placeholders and no real hosts. That
separation is deliberate: your endpoint, your model and your network are not
this project's business, and a config that lives in the working tree is a config
that eventually gets committed.

Every key is declared once in `src/infoforge/settings_schema.py` and every one
can be set from the environment as **`INFOFORGE_<KEY>`** (list-valued keys take a
JSON list). Precedence: **CLI flag > environment > file > default.**
`infoforge config show` tells you which layer won. The full table — type,
default, range, environment variable — is
[docs/reference/config.md](reference/config.md); the keys at a glance:

| Key | Default | Meaning |
|---|---|---|
| `model_id` | *(required)* | Model name the LLM server should use. |
| `base_url` | *(required)* | OpenAI-compatible API root; InfoForge POSTs to `{base_url}/chat/completions`. |
| `api_key` | `""` | Bearer token. Omitted from requests when empty. Prefer `INFOFORGE_API_KEY` over plaintext in the file; `doctor` flags a readable file that holds one. |
| `studioforge` | `false` | Set `true` when the endpoint is a StudioForge server (adds its scheduling `priority`). |
| `priority` | `0` | With `studioforge`: `1` a person is waiting, `2` automated work somebody waits for, `3` background. `0` picks by caller: `1` for the reader page and a terminal, `2` for agents, MCP and scripts. `ask --priority` overrides it for one question; a batch loop in a terminal, or an agent that has one, should pass it. |
| `fallbacks` | `[]` | `{model_id, base_url, api_key}` tried in order when the primary cannot answer ([below](#the-fallback-chain)). |
| `kiwix_bind` | `127.0.0.1` | Host address the container publishes on. Leave it on loopback: kiwix-serve has no authentication. |
| `kiwix_port` | `8090` (see below) | Host port. |
| `kiwix_url` | *(derived)* | Base URL of kiwix-serve. Set it to use your own server. |
| `kiwix_image_tag` | `3.8.2` | Pinned kiwix-serve image tag. |
| `zim_dir` | `~/zims` | Where the `.zim` files live. |
| `zims` | `[]` | The registry: `{file, name, enabled, license}`. `file` is a bare filename (no `/`, no `\`). |
| `max_articles` / `max_chars` / `search_pool` | `5` / `8000` / `15` | Retrieval tuning. |
| `timeout_s` / `hold_wait_s` | `180` / `300` | LLM timeout; how long to wait out a busy endpoint. |
| `log_questions` | `false` | Store question text in the event log (default: hash and length only). |

### Ports

InfoForge itself opens no listening port; only the kiwix-serve it talks to does.

| Port | Who | Notes |
|---|---|---|
| **8090** | kiwix-serve (host side) | The default for fresh configs (`config.example.yaml`, `install.sh`) and for the Docker compose route (`KIWIX_PORT`). Published on `kiwix_bind` (default `127.0.0.1`; leave it on loopback, kiwix-serve has no authentication). Maps to 8080 inside the kiwix container. |
| 8080 | **StudioForge's panel**, not InfoForge | Why the default moved off 8080: a co-located install collided with it. kiwix uses 8080 only inside its container. |

A config file that *omits* `kiwix_port` keeps the old value of 8080: upgrading never moves a
running container, so set the key explicitly if you hit the collision.

### The fallback chain

`fallbacks` exists for the times when the first model cannot answer: its machine
is asleep, it returns an error or nothing usable, or it refuses the key or the
model name. InfoForge then asks the next endpoint, which has its own model and
key. When none answers, a refused key or model name is the error you see, because
that is the one you can put right. Two replies are final: "the sources do not say",
because it is a correct answer and a weaker model would only give a worse one, and
a model server that says somebody else has reserved it.

---

## Network use

InfoForge sends no telemetry. These are *all* the connections it makes:

| To | When | Why |
|---|---|---|
| kiwix-serve (`kiwix_url`, loopback by default) | every `ask`/`search` | suggest, full-text search, article fetch |
| your LLM (`base_url`, plus any `fallbacks`) | `ask`, and `doctor` (a `GET /models`) | the answer; your question and the retrieved article text are sent there |
| `library.kiwix.org` | only `infoforge zim check-update` and `zim update` | compare your ZIM dates with the catalogue |
| `download.kiwix.org` and the mirror it picks | only `infoforge zim update --go` | the new archive; its checksum always comes from kiwix.org over HTTPS |
| `ghcr.io` (via podman) | only when the container is created and the pinned image is not local | pull `ghcr.io/kiwix/kiwix-serve:<kiwix_image_tag>` |

If your `base_url` is a remote host, questions leave the machine to reach it —
point it at a local server if that matters.

## Privacy

The event log (`~/.local/state/infoforge/log.jsonl`) is created mode `0600`,
rotated at 1 MB (3 files kept) and, by default, stores **no question text** —
only a keyed digest (HMAC under a random per-install `question.key`, mode `0600`,
beside the log) and the length, plus counts. Set `log_questions: true` to keep
the text and article titles. While it is off, InfoForge also scrubs any question
text an older release (2.0) or an earlier `log_questions: true` period left in
the log files, once per process and best-effort. `api_key` is never logged, and
`infoforge config show` prints it as `***`; a `user:password@` part in a
`base_url` is redacted everywhere it is printed or logged.

## Content licensing

Wikipedia, Wiktionary and the other Wikimedia ZIMs are
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); Stack Exchange
archives carry their own CC BY-SA terms. InfoForge's code is MIT-0, but **what it
prints from a ZIM is not**: if you republish it, you owe attribution and a link
to the licence. `ask` output therefore ends with an attribution line and every
`--json` source row has a `license` field. The per-ZIM licence string comes from
the registry (`zims[].license`); Wikimedia-family ZIMs default to `CC BY-SA 4.0`
and anything else is reported as `unknown` until you say what it is. `search`
output is unchanged (it carries no licence data) — attribute it yourself.

---

## The kiwix container, and why the flags look like that

`infoforge serve start` runs, in effect:

```bash
podman run -d --name infoforge-kiwix --user root \
  -p 127.0.0.1:8090:8080 \
  -v ~/zims:/data:z \
  ghcr.io/kiwix/kiwix-serve:3.8.2 -k /data/<file1>.zim /data/<file2>.zim
```

Every unusual flag there is load-bearing on a rootless-podman + SELinux host,
and each one was added because the container failed without it:

- **`--user root`** — under rootless podman, container root maps to *your* host
  user, which is the only identity that can traverse a mode-700 home directory
  and read your ZIMs. The image's default user (uid 1001) is remapped into the
  subuid range, is nobody as far as the host is concerned, and gets
  `Permission denied` on `/data`. This is *less* privilege than it looks like,
  not more.
- **`:z` on the bind mount** — with SELinux enforcing, an unlabelled bind mount
  is unreadable from inside the container even by root. `:z` relabels it as
  shared container content. Without it, kiwix-serve cannot open `/data` at all.
- **Explicit `/data/<file>.zim` arguments** — the image's entrypoint otherwise
  runs `kiwix-serve --port=8080` with no path and dies with "Arguments did not
  match expected patterns". The file list comes from the `zims:` registry
  (enabled entries that actually exist); if none match, InfoForge refuses to
  start the container and says so — an empty file list is a configuration
  error, not something to paper over by serving whatever happens to be in
  `zim_dir`.
- **`-k` (`--skipInvalid`)** — a partially downloaded ZIM is invalid, and
  without this flag one in-progress download takes the whole server down. With
  it, the finished databases keep working.

**Recreate, don't restart.** kiwix-serve does not hot-reload its file list, so
InfoForge recreates the container whenever the enabled-ZIM set changed *or* any
served `.zim` is newer than the container's start time. Finish a download, and
the next `infoforge ask` picks it up on its own. To force it: `infoforge serve
recreate`. (`search --no-ensure` never does this — it fails fast instead.)

**Search uses `format=xml`, not `format=json`.** Some kiwix-serve builds answer
`&format=json` with an HTML page; the XML/Atom endpoint is the one that behaves
consistently across builds, so that is what the client parses.

---

## Autostart

The container has no podman restart policy, so a systemd `--user` unit brings
it back after a reboot. `deploy/install.sh` installs and enables it:

```console
$ systemctl --user status infoforge.service     # Type=oneshot, RemainAfterExit=yes
$ systemctl --user restart infoforge.service    # re-asserts `serve start`
```

Restarting the unit is also the right way to revive a stopped or missing
container. Enable lingering (`loginctl enable-linger "$USER"`) if you want
kiwix up before you log in.

**No systemd user session?** On hosts without one (a container, a minimal
image), stop after `uv tool install .` and `infoforge serve start`.
Everything except autostart works exactly the same; you just bring the
container up yourself after a reboot.

---

## Keeping the library current

```bash
infoforge zim update          # what would change
infoforge zim update --go     # do it
```

The old archive keeps answering while the new one downloads next to it (you need
that much free disk space). An interrupted download continues on the next run.
Then the published SHA-256 is compared, the container is restarted on the new
file, and random articles are opened and searched for. Only when that works is
the old archive removed (`--keep-previous` keeps it); otherwise it is put back
and the new file is set aside as `<name>.rejected`. An archive with its date in
its file name gets the new name in your config file.

A connection that drops is taken up again by itself. If the disk fills up, the
download is deleted and the archive in use stays. An archive that is missing or cut
short is fetched again by the next `infoforge zim update --go`, even when there is
no newer dump. Damage inside the file shows only when all of it is read, which takes
minutes for a big archive:

```bash
infoforge zim verify                    # is every archive whole?
infoforge zim update --go --repair      # the same check, then fetch the damaged one again
```

Two optional timers do the watching (`deploy/install.sh --with-health
--with-update`): every 30 minutes `infoforge health --fix --quiet`, and once a
month the update, which is tried up to three more times, two hours apart, after a
failure. Both are silent unless something is wrong; then there is one line in the
journal and the unit fails (the update's after its last try).

## Keys

InfoForge needs one key at most per chat endpoint. `infoforge keys` lists them by
name, with where each is set and when it last worked; no command, log or page
ever shows a value.

```bash
infoforge keys                # list
infoforge keys set llm        # asks for the key without showing it, saves it, tests it
infoforge keys test           # does the server accept it?
infoforge keys remove llm
```

`keys set` rewrites the `api_key` line of the config file (mode 600) and no other
line. Two other places work too, and then the key is changed there:
`INFOFORGE_API_KEY` in the environment, or a file that something else manages:

```yaml
api_key: ""
api_key_file: "~/.config/keys/models.env#MODEL_SERVER_KEY"   # or a file that is only the key
```

A fallback's key is part of its `fallbacks` entry (`api_key` or `api_key_file`).

## The reader page

`infoforge web` serves one page: ask a question, read the matching passages while
the model writes, open the article. It cannot change a setting, a key or an
archive. It listens on loopback and has no sign-in, so to use it from a phone put
a proxy that signs people in in front of it and add the proxy's name to
`web_hosts`; requests for any other host name are refused. Articles are shown with
scripts switched off. `deploy/install.sh --with-web` keeps it running.

**Settings** at the top holds whether an answer is written or only the passages are shown, the
theme (or one from a colour of your own), text size, font and spacing, and the state of the
library and the model; **Check now** tests both. All but the last are remembered in the browser. The last eight results stay in the open tab, so that Back
from an article shows them without asking the model again; closing the tab removes them. If the
answer was still being written when you opened the article, Back picks it up; one that was finished
in the meantime is written again, and so is one you go back to from an article in a new tab.

With Tailscale Serve as the proxy you can also name the people who may read:

```yaml
web_hosts: ["library.example.org"]
web_users: ["avery@example.com"]      # Tailscale login names
```

Serve adds the reader's login name to each request, and anybody who is not on the list
gets a 403. This is for Serve's normal HTTPS mode. A proxy that passes requests on
without adding a header (nginx as it comes, `tailscale serve --tcp`, an SSH tunnel)
looks like this machine itself, so its readers are let in. Another proxy works only if it
sets `Tailscale-User-Login` itself and removes a copy sent by the reader.

## Using it from an agent

### CLI

Whatever runs your agents, give it a shell tool that calls:

```bash
infoforge ask --json -- "<the question>"
```

`--json` returns the answer, the source titles and their URLs, and the exit
code plus a stable `reason` string, on every exit — so a wrapper does not have
to parse prose. For read-only lookups that answer with your own model, use
`infoforge search --json --text --no-ensure -- "<query>"`.

Two rules are worth writing into the agent's own instructions, because they are
what make the tool trustworthy:

1. **A non-zero exit is a real answer.** Exit 3 means offline Wikipedia had
   nothing relevant; exit 6 means it had articles but they do not answer the
   question. The agent must report that, not fall back to what it
   thinks it remembers.
2. **Citations are load-bearing.** The titles InfoForge prints are the evidence
   the answer stands on; pass them through to the user rather than
   summarising them away.

### MCP server

```bash
# InfoForge is not on PyPI: install from the clone (the [mcp] extra adds the SDK)
uv tool install '.[mcp]'            # or: pip install '.[mcp]'
infoforge-mcp [--config PATH]       # stdio
```

```json
{"mcpServers": {"infoforge": {"command": "infoforge-mcp"}}}
```

Five **read-only** tools — `search`, `ask`, `status`, `doctor`, `zim_list` — over
the same library API as the CLI ([reference](reference/mcp.md)). They never
create or recreate the container (a dead kiwix is a fast `kiwix_unreachable`
result), and there is deliberately no tool for `serve` or `zimify`. Requires
`mcp>=1.23,<3`.

### DisPatch add-on

```bash
# from the InfoForge clone, into DisPatch's own environment (not on PyPI)
uv pip install --python /path/to/DisPatch_Chat/backend/.venv/bin/python '/path/to/InfoForge[dispatch]'
```

The `dispatch.extensions` entry point `infoforge` registers one live tool,
`wiki_search(query, max_articles)`, backed by `api.search` with
`ensure=False` (read-only, never starts podman) and run in a worker thread.
Name it in a bot's `tools:` list (and in `tools_locked` to allow it on a
Safe-Mode device). InfoForge itself must be configured (`infoforge doctor`).

### Python API

```python
from infoforge import api

api.search("Emu War", text=True)      # {"query": ..., "sources": [{title, url, score, chars, text}]}
api.ask("Who won the Emu War?")       # result envelope: ok, exit_code, reason, answer, sources, error, attribution
api.status(); api.doctor(); api.zim_list()
```

Blocking calls; use `asyncio.to_thread` from async code. `search` raises
`infoforge.errors.InfoForgeError` (with `.code`, `.exit_code`); `ask` always
returns the envelope.

---

## Building your own database

```bash
infoforge zimify ./notes
```

`zimify` converts a folder of Markdown/HTML into a small `.zim`: it prepares an
HTML tree (converting Markdown with `pandoc` or `markdown` when one is
installed), builds an `index.html` welcome page linking every document, and
then calls `zimwriterfs` if it is available. If it is not, the prepared
directory is kept and the exact `zimwriterfs` command is printed for you to run
later (`zim-tools` from <https://github.com/openzim/zim-tools>).

Drop the result into `zim_dir`, add it to `zims:` in your config (with a
`license:` for your own content), and `infoforge serve recreate`.

---

## Troubleshooting

**Start with `infoforge doctor`.** It checks, in order: the config parses (and
is not world-readable if it holds a key); the ZIM directory and every enabled
ZIM exist; the container is running (skipped without podman); kiwix answers
HTTP; random articles open and the search finds them; the primary LLM is reachable;
each fallback is reachable. It prints a table and exits non-zero if any row
failed — so the first red row is the thing to fix.

The `search` row opens random articles from each enabled ZIM and looks them up again through
the full-text search, so it works for an archive in any language. The `archive` row shows how
many articles each one holds and when it was made.

| Symptom | Usually |
|---|---|
| `no sources found` (exit 3) | The library was searched and has nothing on this. Try a name or fewer words. |
| `search_failed` (exit 2) | The library could not be searched, so nothing is known about the topic. `infoforge doctor`, then `infoforge serve recreate`. A *partially downloaded* ZIM is skipped by kiwix-serve without a word; the `zims` row names it. |
| `key_missing`, `key_rejected` (exit 2) | `infoforge keys` says where the key is set; `infoforge keys set llm` replaces it. |
| `kiwix_unreachable` (exit 2) | kiwix-serve is down. `infoforge serve start`, or check `kiwix_url`. |
| Container exits immediately | `podman logs infoforge-kiwix`. "Permission denied" on `/data` means the `--user root` or `:z` flag got lost; "Arguments did not match expected patterns" means it started with no ZIM paths. |
| `all LLM endpoints unreachable` (exit 5) | Is the server up at `base_url`, and is `model_id` the name it actually serves? The sources are still printed above the error. |
| Answers ignore the sources | Small models drift. An answer that cites nothing is refused; raise `max_chars`, or lower `search_pool` so fewer marginal articles crowd the prompt. |
| Retrieval returns junk | `infoforge search "…"` shows the ranking. Disambiguation pages, "List of …" and `Category:` titles are already demoted; if a specific query is bad, the reranker's weights are in `retrieve.py`. |

Every error code, with its fix, is in [docs/reference/errors.md](reference/errors.md).

---

## Repository layout

```
src/infoforge/          the package: config + settings_schema + errors, kiwix, retrieve,
                        extract, answer, api, cli, doctor, logging_, zimify, mcp_server
src/infoforge_dispatch/ the DisPatch add-on (wiki_search)
tests/                  pytest; no network, no podman (enforced by tests/conftest.py)
docs/reference/         cli / config / errors / mcp pages, GENERATED by scripts/gen_docs.py
deploy/                 systemd unit + install.sh (--uninstall keeps your data)
scripts/                gen_docs.py, scrub_check.py privacy gate, install-hooks.sh
config.example.yaml     the template for ~/.config/infoforge/config.yaml
CHANGELOG.md  SECURITY.md  THIRD_PARTY_NOTICES.md
```

### Contributing

```bash
scripts/install-hooks.sh          # once per clone
uv sync --extra mcp
uv run pytest
uv run python scripts/gen_docs.py # after changing the CLI, config schema, errors or MCP tools
```

The other checks CI runs:

```bash
uv run coverage run --source=src -m pytest && uv run coverage report --fail-under=80
uvx ruff@0.16.5 check .                      # the version is pinned in .github/workflows/ci.yml
uv run python scripts/gen_docs.py --check
python3 scripts/themeforge/check.py          # the copy of the interface kit is whole and unedited
uv export --locked --all-extras --no-emit-project --no-hashes -o /tmp/requirements.audit.txt
uvx pip-audit -r /tmp/requirements.audit.txt --no-deps --disable-pip   # asks PyPI for known advisories
```

All of it runs in a plain container: no library files, podman, model server or GPU. CI also tests the server against the
oldest and newest `mcp` it allows (the `mcp-compat` job).

`scripts/scrub_check.py` is a fail-closed scanner for private data — API keys,
private and Tailscale IP addresses, MagicDNS hostnames, absolute paths inside
somebody's home directory, and (in commit messages) AI-assistant session URLs
and co-author trailers. The hooks run it over the staged index and over every
commit message. `python3 scripts/scrub_check.py --selftest` verifies the
scanner itself; genuine false positives are silenced with an inline
`# scrub-ok: <reason>` comment on that line.

Security reports: see [SECURITY.md](../SECURITY.md). Third-party components and
their licences: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). History:
[CHANGELOG.md](../CHANGELOG.md).

## Licence

MIT No Attribution ([MIT-0](../LICENSE)). You don't need to credit this project — but if you do, a link back is appreciated.
Releases up to 2.1.0 were MIT. The content you retrieve has its own licence; see
[Content licensing](#content-licensing).
