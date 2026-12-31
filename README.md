# InfoForge

Ask questions against an offline copy of Wikipedia and get answers with citations, or a clear refusal when the sources do not contain the answer.

<table>
  <tr>
    <td width="68%"><img src="docs/screenshots/readme/page-desktop-dark.png" alt="The reader page in a dark theme: a question about sourdough, an answer that names two articles, and the matching passages below it"></td>
    <td width="32%"><img src="docs/screenshots/readme/page-phone-light.png" alt="The same question and answer on a phone in a light theme"></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/screenshots/readme/cli-ask-and-refuse.png" alt="Terminal: infoforge ask answers one question with citations and exit code 0, and refuses a second one with exit code 6 because the articles do not contain the answer"></td>
  </tr>
</table>

<sub>The reader page and the command line, run against a small demo archive and a stand-in model. The second question in the terminal is refused: its answer is not in the articles.</sub>

## Why InfoForge

- You get facts from articles you can open, not from a model's memory.
- When the archive has nothing on your question, you are told so. You do not get a plausible guess.
- Lookups run on your own machine, against a Kiwix archive and a model you choose.
- A script or an AI agent can use it too: every outcome has a fixed exit code and a JSON form.

## Features

**Cited answers.** `infoforge ask` searches the archive, fetches the matching articles, and asks your model to answer only from them. The answer prints with the article titles, their links and the licence credit line.

**Refuses instead of guessing.** If nothing relevant is found, or the articles do not contain the answer, the command says so and exits with a distinct code (3 and 6). An answer that cites none of its articles is refused too (4), and a figure that stands in none of them is pointed out. A library that could not be searched is reported as a fault (2), never as "nothing found".

**Offline search over Kiwix archives.** Retrieval uses [Kiwix](https://kiwix.org) ZIM files: a Wikipedia dump, Wiktionary, a Stack Exchange archive, or a ZIM you build from your own Markdown and HTML. There is no vector store and no embedding model to set up.

**Useful without a model.** When the model is away or busy, you still get the passages from the articles that match your question, marked as such.

**A page to read in.** `infoforge web` serves a small page for phone and desktop: ask, see the passages, open the article. It answers on your own machine only, unless you say otherwise, and then you can name who may use it ([the reader page](docs/guide.md#the-reader-page)).

**Additionally:**
- Search only, without a model: `infoforge search`; one whole article: `infoforge read "Emu War"` ([CLI](docs/guide.md#the-cli))
- Every source carries the date of the archive, and an answer about "now" says it is a snapshot
- Health check for every link in the chain: `infoforge doctor`, and a one-line `infoforge health` for a timer that can restart a dead library by itself
- Keep the archive current: `infoforge zim update --go` downloads the newest dump, verifies it, switches over, and puts the old one back if the new one does not answer; a damaged archive is fetched again with `--repair` ([updating](docs/guide.md#keeping-the-library-current))
- Keys by name, never shown: `infoforge keys` ([keys](docs/guide.md#keys))
- Stable JSON output and exit codes for scripts ([exit codes](docs/guide.md#exit-codes))
- MCP server for any MCP client ([MCP server](docs/guide.md#mcp-server))
- Add-on for [DisPatch Chat](https://github.com/LaserLloyd/DisPatch_Chat) and a Python API ([agent use](docs/guide.md#using-it-from-an-agent)) <!-- scrub-ok: public repo URL -->
- Build your own ZIM from a folder of files ([guide](docs/guide.md#building-your-own-database))
- Managed kiwix container with autostart ([autostart](docs/guide.md#autostart))
- No telemetry and no accounts ([network use and privacy](docs/guide.md#network-use))

## Quick start

On Linux with podman and systemd. You also need an OpenAI-compatible chat server; set its address and model name in the config below.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh && source "$HOME/.local/bin/env"
git clone https://github.com/LaserLloyd/InfoForge.git && cd InfoForge
mkdir -p ~/zims ~/.config/infoforge
ZIM=$(curl -sL https://download.kiwix.org/zim/wikipedia/ | grep -o 'wikipedia_en_top_mini_[0-9-]*\.zim' | sort -u | tail -1)
curl -L -o ~/zims/$ZIM https://download.kiwix.org/zim/wikipedia/$ZIM
printf 'model_id: "your-model-id"\nbase_url: "http://127.0.0.1:1234/v1"\nkiwix_port: 8090\nzim_dir: "~/zims"\nzims:\n  - file: "%s"\n    name: "Wikipedia (top articles)"\n    enabled: true\n    license: "CC BY-SA 4.0"\n' "$ZIM" > ~/.config/infoforge/config.yaml
podman pull ghcr.io/kiwix/kiwix-serve:3.8.2
deploy/install.sh
infoforge ask "Why is the sky blue?"
```

You should see an answer followed by a list of cited articles and a licence line. The download is about 300 MB. Other platforms, Docker and bring-your-own `kiwix-serve` are in [docs/install.md](docs/install.md).

## Requirements

- Python 3.12 or newer and an OpenAI-compatible chat endpoint (StudioForge, LM Studio, llama.cpp, vLLM or a remote one).
- `kiwix-serve`: managed for you with podman, or your own on any OS.
- Works with: [StudioForge](https://github.com/LaserLloyd/StudioForge) as the model server, [DisPatch Chat](https://github.com/LaserLloyd/DisPatch_Chat) through the add-on. <!-- scrub-ok: public repo URLs -->

## Documentation

| Document | Contents |
|---|---|
| [Install](docs/install.md) | Linux, Windows, macOS, Docker, upgrade and uninstall |
| [User guide](docs/guide.md) | CLI, exit codes, configuration, privacy, agent use, troubleshooting, contributing |
| [How it works](docs/overview.md) | The pipeline and why there is no vector store |
| [CLI reference](docs/reference/cli.md), [config](docs/reference/config.md), [errors](docs/reference/errors.md), [MCP tools](docs/reference/mcp.md) | Generated from the code |
| [Containers](docs/deploy/docker.md) | Running InfoForge in Docker |
| [Security](SECURITY.md), [third-party notices](THIRD_PARTY_NOTICES.md), [changelog](CHANGELOG.md) | Current version 2.6.0 |

## How it compares

As of December 2026.

| | InfoForge | [Kiwix](https://github.com/kiwix/kiwix-tools) alone | [AnythingLLM](https://docs.anythingllm.com/) | [Perplexity](https://www.perplexity.ai/help-center/en/articles/10352895-how-does-perplexity-work) | [Gemini Notebook](https://support.google.com/notebooklm/answer/16164461) |
|---|---|---|---|---|---|
| Main job | Answers questions from Kiwix archives with a local or remote model | Serves ZIM files over HTTP; full-text search is a separate tool | Chat and RAG over your own documents, with agents | Answers from a real-time internet search, with numbered citations | Answers from the sources you upload, with in-line citations |
| Writes an answer for you | Yes | No | Yes | Yes | Yes |
| Says when the sources lack the answer | Yes, with its own exit code | Not applicable | Query mode says when it finds no match | Not found in the page we read | Not found in the page we read |
| Content | Any ZIM, such as offline Wikipedia | Any ZIM | Documents you add | The live internet | Your uploads: PDFs, websites, YouTube videos, audio files, Google Docs or Slides |
| Licence | MIT-0 (Kiwix content keeps its own licence) | GPLv3 or later | MIT | A web service | A Google service; you sign in with a Google account |

Use Kiwix alone when you want to read and browse articles yourself; InfoForge is built on it. Use AnythingLLM, or Open WebUI (which can run fully offline with local models), when you want a chat interface over your own files rather than a command-line lookup tool.

Use Perplexity when you are connected and need current information. Use Gemini Notebook, the Google service that notebooklm.google now leads to, when the sources are your own documents. InfoForge works offline, on whole archives such as Wikipedia on your own disk.

<!-- themeforge:start -->
## Interface

The look, the controls and some of the scripts come from [CoreForge](https://github.com/LaserLloyd/CoreForge) and are committed here, so nothing has to be downloaded. How the interface works and how to change it: [docs/UI.md](docs/UI.md).
<!-- themeforge:end -->

## License and contact

MIT No Attribution ([MIT-0](LICENSE)). Retrieved content keeps its own licence; see [Content licensing](docs/guide.md#content-licensing). Security reports: [SECURITY.md](SECURITY.md). History: [CHANGELOG.md](CHANGELOG.md).

## Recent updates

- **2027-01-01:** The interface kit is now called CoreForge (3.0). The name and the cross of the Settings window stay in view while it scrolls, so it can be closed from anywhere.
- **2026-12-31:** The interface kit is on its release 2.6.2: in a list one can type in, Enter takes the choice and nothing else.
- **2026-12-31:** The reader page's Settings now show the themes as pictures you can try on, and let you make one from a colour of your own. Text size, font, spacing, contrast and motion can be set there too.
- **2026-12-30:** Copy answer now also works when you open the reader page from another device over plain http, where the button used to be missing.
- **2026-12-24:** In the reader page's Settings, each switch now shows a tick when it is on and a cross when it is off, so you can read its state without relying on colour.
- **2026-12-24:** The reader page has one Settings window: the theme, whether an answer is written, and the state of the library and the model with a Check now button. While an answer is being written the page says how long it has taken and offers Stop, and a written answer can be copied with its sources. Going back from an article shows the results at once and the same answer finishes, instead of asking the model again.
- **2026-12-24 (2.6.0):** On a StudioForge server that other programs share, a question you ask on the reader page or in a terminal now goes ahead of background work. Questions from agents and scripts come right after, and `--priority` lets you choose.
- **2026-12-23 (2.5.0):** When the first model refuses your key or model name, the next one you configured is asked. A missing or damaged archive can be downloaded again with one command, and a short question such as "What is a novel?" now finds its article.

Older changes are in [CHANGELOG.md](CHANGELOG.md).
