"""Findings of the last review before 2.4.0."""

from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest

from infoforge import answer, api, corpus, extract, kiwix
from infoforge.answer import VERDICT_ANSWERED, VERDICT_NOT_IN_SOURCES, parse_verdict, strip_cot
from infoforge.deadline import BoundedSession
from infoforge.errors import InfoForgeError


@pytest.mark.parametrize("reply", [
    "The provided sources do not mention who won the 2024 final, but they describe the 2020 "
    "final (according to Emu War).",
    "Unfortunately, the sources do not contain this; however, Emu War mentions emus.",
    "The sources do not contain the answer: Emu War only covers events of 1932.",
    "I cannot answer this. Emu War is about birds.",
    "There is no information about the winner. Emu War is about birds.",
    "No source covers this. Emu War is about birds.",
    "Emu War does not mention the winner.",
    "Les sources ne mentionnent pas le vainqueur.",
])
def test_a_refusal_behind_the_marker_is_a_refusal(reply):
    assert parse_verdict("ANSWERED: " + reply, ["Emu War"]).verdict == VERDICT_NOT_IN_SOURCES


@pytest.mark.parametrize("reply", [
    "The sources do not say exactly, but Emu War puts it in 1932.",
    "There was no mention of slavery in the treaty (according to Treaty).",
    "According to Treaty, no information was exchanged.",
    "The Treaty does not mention God (according to Treaty).",
    "Treaty was signed in 1932 and does not include Spain.",
])
def test_a_fact_with_a_negation_is_an_answer(reply):
    assert parse_verdict("ANSWERED: " + reply, ["Treaty", "Emu War"]).verdict == VERDICT_ANSWERED


SHAPES = ["." , ".!", "1", "1.", '"', "'", "(", "[1]", "<sup>1", "<table><tr><td rowspan=2>x",
          "<!--", "<![CDATA[", "<script>", "<a b='", "&", "&#1", "<li>", "</sup>", "^", "- ",
          "a.b", "The sources ", "no information ", "NOT_IN_SOURCES", "ANSWERED: ", "<think>",
          "10<sup>2</sup>", "\u3002", "; ", "according to ", "<h2 ", "<title", "http://", "\ue000",
          "<td colspan=" + "9" * 5000 + ">", "<div style='display:none'>", "<sup></sup>", "``` "]


@pytest.mark.parametrize("shape", SHAPES)
def test_no_shape_of_text_costs_more_than_its_length(shape):
    text = (shape * (60_000 // len(shape) + 1))[:60_000] + "x"
    source = replace_text(text)
    start = time.perf_counter()
    body = extract.article_text(text)
    extract.article_prose(text)
    extract.excerpt(body, "emu war")
    extract.smart_truncate(text, 3000, "emu war")
    extract.clip(text, 50_000)
    verdict = parse_verdict(strip_cot(text), ["Emu War"])
    answer.cited_titles(verdict.text, [source])
    answer.citation_problems(verdict.text, [source])
    answer.unsupported_numbers(verdict.text, "q", [source])
    assert time.perf_counter() - start < 5


def replace_text(text):
    from infoforge.retrieve import Source
    return Source(title="emu", url="http://h/content/w/emu", text=text[:3000])


def test_a_slow_first_start_is_not_lookup_time(cfg, monkeypatch):
    up = []
    monkeypatch.setattr(kiwix, "podman_available", lambda: True)

    def start(cfg):
        time.sleep(0.3)
        up.append(1)
        return {"action": "created", "files": ["a"], "state": "running"}
    monkeypatch.setattr(kiwix, "ensure", start)
    monkeypatch.setattr(kiwix, "is_up", lambda cfg, session: bool(up) and not session.limit.expired)
    api.ensure_kiwix(replace(cfg, kiwix_timeout_s=0.2), session=BoundedSession(0.2),
                     notify=lambda text: None)


@pytest.mark.parametrize("path", ["../../catalog/v2/entries", "%2e%2e/%2e%2e/catalog",
                                  "A/%2e%2e%2f%2e%2e/x", ".."])
def test_read_cannot_climb_out_of_the_archive(library, path):
    cfg, server = library
    server.add("Emu War", "x")
    book = cfg.enabled_zims[0].books_name
    with pytest.raises(InfoForgeError) as err:
        api.read(f"/content/{book}/{path}", cfg=cfg)
    assert err.value.code == "usage_error"
    with pytest.raises(InfoForgeError) as err:
        api.read("../../catalog", cfg=cfg)
    assert err.value.code == "article_not_found"


def test_a_server_fault_is_not_a_missing_article(library):
    cfg, server = library
    server.add("Emu War", "x")
    real = server.answer
    server.answer = lambda h: (h.send_error(500) if "/raw/" in h.path or "/content/" in h.path
                               else real(h))
    book = cfg.enabled_zims[0].books_name
    with pytest.raises(InfoForgeError) as err:
        api.read(f"/content/{book}/Emu_War", cfg=cfg)
    assert err.value.code == "search_failed"


def test_health_does_not_show_the_password(cfg):
    down = replace(cfg, kiwix_url="http://user:hidden@127.0.0.1:9")
    assert "hidden" not in json.dumps(corpus.health(down, session=Dead()), default=str)


class Dead:
    def get(self, *a, **k):
        import requests
        raise requests.exceptions.ConnectionError("down")


def test_the_total_limit_follows_longer_settings(cfg):
    assert replace(cfg, timeout_s=1800, hold_wait_s=0, total_timeout_s=0).answer_limit_s == 1800
    assert replace(cfg, timeout_s=10, hold_wait_s=10, total_timeout_s=0).answer_limit_s == 600
    assert replace(cfg, timeout_s=1800, total_timeout_s=50).answer_limit_s == 50


def test_a_reply_without_end_is_refused(library, monkeypatch):
    from infoforge import deadline
    cfg, server = library
    server.add("Emu War", "x" * 5000)
    monkeypatch.setattr(deadline, "MAX_BODY_BYTES", 1000)
    with pytest.raises(Exception, match="too large"):
        BoundedSession(5).get(f"{cfg.kiwix_url}/raw/{cfg.enabled_zims[0].books_name}"
                              "/content/Emu_War")


def test_clip_always_moves_on():
    assert extract.clip(" abc def", 1)
    assert extract.clip("price 13,96", 9) == "price"
