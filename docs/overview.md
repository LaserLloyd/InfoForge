# How InfoForge works

dump, a Wiktionary, a Stack Exchange archive, or a ZIM you built yourself — and
every answer names the articles it used.

```console
$ infoforge ask "What is the capital of France?"
Paris is the capital and most populous city of France …

Citations:
[1] Paris — http://127.0.0.1:8090/content/wikipedia_en_all_nopic/A/Paris
[2] France — http://127.0.0.1:8090/content/wikipedia_en_all_nopic/A/France

Attribution: Paris, France: from Wikipedia and sister projects, licensed CC BY-SA 4.0 (…)
```

The pipeline is: **search the ZIMs** (a local `kiwix-serve`) → **rerank the
hits** → **fetch the article text** → **build a grounded prompt** ("answer ONLY
from these sources and cite the titles") → **ask an OpenAI-compatible LLM** →
**print the answer plus citations**.

There is no embedding model, no vector store and no index of InfoForge's own —
retrieval is Kiwix's built-in full-text search plus a lexical reranker, which is
fast, explainable, and good enough because Wikipedia titles are already
excellent keys. No telemetry, no accounts. What does touch the network is
listed under [Network use](guide.md#network-use) — it is not "nothing", and you should
know exactly what it is.

**Why this exists.** An agent that cannot look something up will confabulate
instead, confidently. InfoForge gives it a lookup that either grounds the
answer or **fails loudly with a non-zero exit code** — never a plausible
sentence with nothing behind it.

**Ways to use it:** the [CLI](guide.md#the-cli), an [MCP server](guide.md#mcp-server) for any
MCP client, a [DisPatch add-on](guide.md#dispatch-add-on), or the [Python
API](guide.md#python-api).
