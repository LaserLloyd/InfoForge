"""Cite or refuse: what counts as a citation, and what an uncited answer becomes."""

from __future__ import annotations

import pytest
from helpers import stub_answer, stub_retrieve

from infoforge import cli
from infoforge.answer import cited_titles, unsupported_numbers
from infoforge.errors import EXIT_CITATION, EXIT_OK
from infoforge.retrieve import Source


def src(title, text=""):
    return Source(title=title, url="u", text=text)


@pytest.mark.parametrize("title,answer", [
    (".work", "It does not work that way."),
    ("Art", "The party started in 1932."),
    ("Moon", "Two full moons ago."),
    ("Heart", "By heart, I would say 1932."),
])
def test_a_common_word_is_not_a_citation(title, answer):
    assert cited_titles(answer, [src(title)]) == []


@pytest.mark.parametrize("answer", [
    "According to Moon, it is 384,400 km away.", "It is far away [1].", "See Source 1."])
def test_a_named_or_numbered_source_is_a_citation(answer):
    assert cited_titles(answer, [src("Moon"), src("Earth")]) == ["Moon"]


@pytest.mark.parametrize("title,answer,cited", [
    ("1969", "According to 1969, the landing was in July.", True),
    ("1969", "It happened in 1969.", False),
    ("東京", "「東京」によると、首都です。", True),
    ("東京タワー", "東京タワーによると、333メートルです。", True),
    ("Water", "According to _Water_, it boils.", True),
    ("install", "According to install, run make.", True),
    ("install", "Then install it.", False),
    ("iPhone", "The iPhone was sold in 2007.", True),
])
def test_one_word_titles(title, answer, cited):
    assert bool(cited_titles(answer, [src(title)])) is cited


def test_a_name_cites_one_article_not_its_namesakes():
    sources = [src(t) for t in ("Eiffel Tower", "Eiffel Tower (Paris, Texas)", "Eiffel (film)")]
    assert cited_titles("Completed in 1889, according to Eiffel Tower.", sources) == ["Eiffel Tower"]
    assert cited_titles("According to Eiffel, it is a film.", sources) == ["Eiffel (film)"]
    assert cited_titles("See Eiffel Tower (Paris, Texas).", sources) == [
        "Eiffel Tower (Paris, Texas)"]


def test_several_numbers_and_a_title_with_a_qualifier():
    sources = [src("Mercury (planet)"), src("Venus"), src("Mars")]
    assert cited_titles("Both do [1, 3].", sources) == ["Mercury (planet)", "Mars"]
    assert cited_titles("According to Mercury, yes.", sources) == ["Mercury (planet)"]
    assert cited_titles("Out of range [9].", sources) == []


def test_figures_missing_from_the_sources_are_named():
    sources = [src("Telephone", "Patents of 1876 and 1877. It cost $1,500 in 2.5 years.")]
    assert unsupported_numbers("Patented in 1871 and 1876 for 1500 over 2.5 years.",
                               "q", sources) == ["1871"]
    assert unsupported_numbers("In 1984 there were 3 [1].", "novel 1984", sources) == []


def test_an_uncited_answer_is_refused(config_file, monkeypatch, capsys):
    stub_retrieve(monkeypatch)
    stub_answer(monkeypatch, text="It was 1932.", uncited=True)
    assert cli.main(["ask", "q"]) == EXIT_CITATION
    captured = capsys.readouterr()
    assert "refused" in captured.err and "WARNING" in captured.out


def test_allow_uncited_accepts_it_with_the_warning(config_file, monkeypatch, capsys):
    stub_retrieve(monkeypatch)
    stub_answer(monkeypatch, text="It was 1932.", uncited=True)
    assert cli.main(["ask", "q", "--allow-uncited"]) == EXIT_OK
    assert "WARNING" in capsys.readouterr().out
