"""A library that could not be searched must never read as "nothing on this topic"."""

from __future__ import annotations

from dataclasses import replace

import pytest

from infoforge import api, cli, kiwix, retrieve
from infoforge.config import Zim
from infoforge.errors import NoGroundingError
from infoforge.kiwix import SearchFailedError


def test_a_topic_the_library_lacks_is_no_sources(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    with pytest.raises(NoGroundingError):
        api.search("zqxv", cfg=cfg)


def test_a_search_error_is_not_no_sources(library):
    cfg, server = library
    server.broken_search = True
    with pytest.raises(SearchFailedError) as err:
        api.search("emu war", cfg=cfg)
    assert err.value.code == "search_failed" and err.value.exit_code == 2


def test_an_archive_kiwix_does_not_serve_is_not_no_sources(library):
    cfg, _ = library
    wrong = replace(cfg, zims=(Zim(file="wikipedia_xx_all.zim"),))
    out = api.ask("emu war", cfg=wrong, ensure=False)
    assert out["exit_code"] == 2 and out["error"]["code"] == "search_failed"


@pytest.mark.parametrize("change", [{"articles": 0}, {"ft": "no"}])
def test_an_empty_or_unindexed_archive_is_not_no_sources(library, change):
    cfg, server = library
    server.books["wikipedia_en_all_nopic"].update(change)
    with pytest.raises(SearchFailedError):
        api.search("emu war", cfg=cfg)


def test_matches_that_cannot_be_opened_are_not_no_sources(library, monkeypatch):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    monkeypatch.setattr(retrieve, "fetch_page", lambda *a, **k: None)
    with pytest.raises(SearchFailedError):
        api.search("emu war", cfg=cfg)


def test_a_kiwix_without_a_catalog_still_answers_no_sources(library):
    cfg, server = library
    server.catalog_status = 404
    with pytest.raises(NoGroundingError):
        api.search("zqxv", cfg=cfg)


def test_part_of_the_search_failing_keeps_what_was_found(library, capsys):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    server.broken_search = True
    assert api.search("What was the Emu War?", cfg=cfg)["sources"][0]["title"] == "Emu War"
    assert "may be missing" in capsys.readouterr().err


def test_not_in_sources_is_not_trusted_when_part_of_the_search_failed(library, monkeypatch):
    """Titles still open while the full-text search is broken."""
    from infoforge import answer
    cfg, server = library
    server.add("Telephone", "The telephone is a device.")
    server.broken_search = True

    def reply(verdict):
        monkeypatch.setattr(answer, "ask_llm", lambda cfg, prompt, session=None: (
            verdict, cfg.primary, []))
        return api.ask("Who invented the telephone?", cfg=cfg, ensure=False)
    out = reply("NOT_IN_SOURCES: Telephone does not say.")
    assert (out["exit_code"], out["error"]["code"]) == (2, "search_failed") and out["sources"]
    out = reply("ANSWERED: According to Telephone, somebody.")
    assert out["ok"] and "HTTP 500" in out["search_errors"][0]
    assert "HTTP 500" in api.search("telephone", cfg=cfg)["search_errors"][0]
    server.broken_search = False
    assert "search_errors" not in api.search("telephone", cfg=cfg)
    assert reply("NOT_IN_SOURCES: Telephone does not say.")["exit_code"] == 6


# ----------------------------------------------------------- the right article

def titles(cfg, question, **kw):
    return [s.title for s in retrieve.retrieve(cfg, question, **kw)]


def test_a_redirect_is_named_after_its_target_and_counted_once(library):
    cfg, server = library
    server.add("Vaccine", "A vaccine provides immunity. Vaccines are widely studied.")
    server.redirects["Vaccines"] = "Vaccine"
    assert titles(cfg, "how do vaccines work") == ["Vaccine"]


def test_a_section_redirect_is_followed(library):
    cfg, server = library
    server.add("List of domains", "The work domain is one of many domains.")
    server.pages["Domains"] = ("<html><head><title>Domains</title><meta http-equiv=\"refresh\" "
                               "content=\"0;URL='./List_of_domains#W'\"></head></html>")
    page = kiwix.fetch_page(cfg, "/content/wikipedia_en_all_nopic/Domains")
    assert page.url.endswith("/List_of_domains") and "one of many" in page.html


def test_titles_made_of_symbols_do_not_answer_to_the_word(library):
    cfg, server = library
    for junk in (".work", "% refrigerator", "***hole"):
        server.add(junk, "refrigerator work hole")
    server.add("Refrigerator", "A refrigerator moves heat. It does this work with a pump.")
    book = "wikipedia_en_all_nopic"
    for word in ("work", "hole"):
        assert kiwix.suggest(cfg, book, word) is None
    assert kiwix.suggest(cfg, book, ".work").title == ".work"
    assert titles(cfg, "how does a refrigerator work")[0] == "Refrigerator"


def test_titles_with_small_words_are_looked_up_as_written(library):
    cfg, server = library
    server.add("Speed of light", "The speed of light is 299,792,458 metres per second.")
    server.add("Speed", "Speed is distance over time.")
    server.add("Light", "Light is radiation. The speed of light is constant.")
    assert titles(cfg, "what is the speed of light")[0] == "Speed of light"


def test_a_question_verb_is_not_a_subject(library):
    cfg, server = library
    server.add("Invented", "Invented is a 1990 album.")
    server.add("Telephone", "The telephone was invented by several people.")
    found = titles(cfg, "who invented the telephone")
    assert found[0] == "Telephone" and "Invented" not in found


def test_a_capitalised_verb_inside_a_question_is_a_name():
    assert "Painted" in retrieve.subject_words("Where is the Painted Desert?")
    assert retrieve.subject_words("How many moons does Jupiter have?") == ["moons", "Jupiter"]


def test_the_passage_decides_between_equal_titles(library):
    cfg, server = library
    server.add("Tower (film)", "Tower is a film. " + "Filler text here. " * 40)
    server.add("Tower (Paris)", "Tower in Paris. " + "Filler text here. " * 40
               + "The tower was completed in March 1889.")
    assert titles(cfg, "when was the tower completed")[0] == "Tower (Paris)"


def test_sources_carry_the_passage_nearest_the_question(library):
    cfg, server = library
    server.add("Emu War", "Lead sentence. " * 60 + "Major Meredith commanded the soldiers. "
               + "Other text. " * 60)
    row = api.search("who commanded the soldiers in the Emu War", cfg=cfg)["sources"][0]
    assert "Major Meredith commanded the soldiers." in row["excerpt"]
    assert len(row["excerpt"]) < 400


# --------------------------------------------------------------- without a model

def test_ask_without_a_model_prints_the_passages(library, monkeypatch, capsys):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 military operation in Australia.")
    dead = replace(cfg, base_url="http://127.0.0.1:11234/v1", fallbacks=(),
                   path=None)
    monkeypatch.setattr(cli.api, "load_cfg", lambda config=None, cfg=None: cfg or dead)
    import requests

    def down(self, url, **kw):
        raise requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(requests.Session, "post", down)
    assert cli.main(["ask", "What was the Emu War?"]) == 5
    out = capsys.readouterr().out
    assert "No written answer" in out and "1932 military operation" in out
