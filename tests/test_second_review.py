"""Findings of the review of 2026-12-22 that are not about one module."""

from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest

from infoforge import api, cli, keys, kiwix, mcp_server, retrieve, staleness
from infoforge.config import Zim
from infoforge.errors import InfoForgeError
from infoforge.retrieve import keyword_query, title_phrases


def titles(cfg, question):
    return [s.title for s in retrieve.retrieve(cfg, question)]


# --------------------------------------------------------------- finding things

@pytest.mark.parametrize("question,query", [
    ("What's the tallest tower?", "tallest tower"),
    ("What\u2019s the tallest tower?", "tallest tower"),
    ("Why doesn't the Emu fly?", "Emu fly"),
    ("What is Tokyo's population?", "Tokyo population"),
    ("What is C++?", "C++"),
    ("Who makes C# and AT&T phones?", "C# AT&T phones"),
])
def test_contractions_go_and_symbols_stay(question, query):
    assert keyword_query(question) == query


def test_names_and_years_as_titles():
    assert "McDonald's" in title_phrases("Who founded McDonald's?", "founded McDonald")
    assert "Twenty One" not in title_phrases("What happened in 2001?", "2001")
    assert "Nineteen Eighty Four" in title_phrases("What is 1984 about?", "1984")


def test_two_articles_that_differ_in_capitals_are_both_offered(library):
    cfg, server = library
    server.add("Iron maiden", "An iron maiden is a device.")
    server.add("Iron Maiden", "Iron Maiden are a band.")
    assert set(titles(cfg, "what is an iron maiden")) == {"Iron maiden", "Iron Maiden"}


def test_words_that_never_meet_are_tried_in_pairs(library):
    cfg, server = library
    server.add("Enron", "In 2001 Enron went bankrupt.")
    assert titles(cfg, "Which company went bankrupt in 2001?") == ["Enron"]


# ------------------------------------------------------------ the date of things

def test_every_source_has_its_archive_and_date(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    row = api.search("emu war", cfg=cfg)["sources"][0]
    assert (row["archive"], row["archive_date"], row["truncated"]) == \
        ("English Wikipedia", "2026-06-17", False)


def test_an_answer_about_now_says_what_day_it_is_from(library, monkeypatch):
    from infoforge import answer
    cfg, server = library
    server.add("France", "Emmanuel is the president of France.")
    monkeypatch.setattr(answer, "ask_llm", lambda cfg, prompt, session=None: (
        "ANSWERED: According to France, Emmanuel.", cfg.primary, []))
    out = api.ask("Who is the president of France?", cfg=cfg, ensure=False)
    assert out["time_sensitive"] and out["answer"].startswith("[Offline snapshot 2026-06-17")
    assert out["sources"][0]["cited"] is True
    assert not staleness.is_time_sensitive("How does an electric current flow?")


# ------------------------------------------------------------------ time limits

def test_a_server_that_trickles_cannot_hold_a_lookup(library):
    cfg, server = library
    server.trickle = True
    start = time.monotonic()
    with pytest.raises(InfoForgeError) as err:
        api.search("emu war", cfg=replace(cfg, kiwix_timeout_s=1))
    assert err.value.code == "search_failed" and time.monotonic() - start < 5


# ----------------------------------------------------------------- credentials

def test_netrc_does_not_replace_the_configured_key(library, tmp_path, monkeypatch):
    cfg, server = library
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login other password other-secret\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    seen = []
    real = server.answer
    server.answer = lambda h: (seen.append(h.headers.get("Authorization")), real(h))
    keys.test(replace(cfg, base_url=server.url + "/v1", api_key="right-key"), "llm")
    assert seen == ["Bearer right-key"]


def test_a_password_in_kiwix_url_is_never_cited(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    secret = replace(cfg, kiwix_url=server.url.replace("//", "//user:hidden@"))
    assert "hidden" not in json.dumps(api.search("emu war", cfg=secret))
    server.broken_search = True
    out = json.dumps(api.ask("zebra", cfg=secret, ensure=False))
    assert "hidden" not in out


# --------------------------------------------------------- one shape for failures

@pytest.mark.parametrize("argv", [["status"], ["zim", "list"], ["config", "show"], ["keys"],
                                  ["health"], ["read", "x"], ["search", "x"]])
def test_every_json_command_prints_json_when_it_fails(tmp_path, monkeypatch, capsys, argv):
    monkeypatch.setenv("INFOFORGE_CONFIG", str(tmp_path / "absent.yaml"))
    assert cli.main([*argv[:1], "--json", *argv[1:]] if argv[0] in ("read", "search")
                    else [*argv, "--json"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["error"]["code"] == "config_missing"


def test_a_bad_flag_with_json_is_json(capsys):
    with pytest.raises(SystemExit):
        cli.main(["status", "--json", "--nonsense"])
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "usage_error"


def test_a_crash_is_an_internal_error_without_its_text(library, monkeypatch, capsys):
    cfg, _ = library

    def crash(*a, **k):
        raise ZeroDivisionError("secret detail")
    monkeypatch.setattr(retrieve, "retrieve", crash)
    out = api.ask("emu war", cfg=cfg, ensure=False)
    assert (out["exit_code"], out["error"]["code"]) == (1, "internal_error")
    assert "secret detail" not in json.dumps(out)
    monkeypatch.setattr(api, "load_cfg", lambda config=None, c=None: cfg)
    assert mcp_server.tool_search("emu war")["error"]["code"] == "internal_error"


# ------------------------------------------------------------------------ read

def test_read_pages_through_an_article(library):
    cfg, server = library
    server.add("Emu War", " ".join(f"Sentence number {i}." for i in range(300)))
    server.redirects["The_Emu_War"] = "Emu_War"
    first = api.read("The Emu War", max_chars=1000, cfg=cfg)
    assert first["title"] == "Emu War" and first["archive_date"] == "2026-06-17"
    text, at = first["text"], first["next_offset"]
    while at is not None:
        part = api.read(first["url"], offset=at, max_chars=1000, cfg=cfg)
        text, at = text + part["text"], part["next_offset"]
    assert len(text) == first["total_chars"] and "number 299." in text


@pytest.mark.parametrize("article,code", [
    ("No Such Title", "article_not_found"), ("http://evil.example/content/other/A", "usage_error"),
    ("/content/other_book/A", "usage_error"), ("", "usage_error")])
def test_read_refuses_what_is_not_there(library, article, code):
    cfg, _ = library
    with pytest.raises(InfoForgeError) as err:
        api.read(article, cfg=cfg)
    assert err.value.code == code


# ------------------------------------------------------------------ attribution

def test_only_wikipedia_is_credited_as_wikipedia(cfg):
    both = replace(cfg, zims=(*cfg.zims, Zim(file="stack.zim", license="CC BY-SA 4.0")))
    line = api.attribution_for(both, [{"title": "Q", "url": "http://h/content/stack/Q"}])
    assert "Wikipedia" not in line and "CC BY-SA 4.0" in line
    assert "Wikipedia" in api.attribution_for(
        both, [{"title": "A", "url": "http://h/content/wikipedia_en_all_nopic/A"}])


def test_the_add_on_returns_the_passage_that_matched(library, monkeypatch):
    import infoforge_dispatch as addon
    cfg, server = library
    server.add("Emu War", "Filler words here. " * 900 + "Major Meredith commanded. "
               + "Filler words here. " * 900)
    monkeypatch.setattr(api, "load_cfg", lambda config=None, c=None: c or cfg)
    out = addon._lookup("Emu War Major Meredith commanded", 1)
    assert "Major Meredith commanded." in out and "snapshot of 2026-06-17" in out
    assert len(out) < 4000
    server.broken_search = True
    monkeypatch.setattr(kiwix, "lookup_titles", lambda *a, **k: [])
    assert "says nothing about whether" in addon._lookup("zebra", 1)
