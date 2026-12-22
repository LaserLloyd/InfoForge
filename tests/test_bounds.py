"""No input makes the program build more than it uses.

A long pasted text once cost gigabytes: every sub-phrase was built before the
list was cut.  The tests run with tracemalloc, and the size is one that the old
code could just survive, so a regression fails here instead of taking the
machine down.
"""

from __future__ import annotations

import time
import tracemalloc

import pytest

from infoforge import api, extract, retrieve
from infoforge.errors import InfoForgeError


def words(n):
    return " ".join(f"word{i}" for i in range(n))


def peak_mb(call):
    tracemalloc.start()
    start = time.perf_counter()
    try:
        call()
        return tracemalloc.get_traced_memory()[1] / 1e6, time.perf_counter() - start
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("text", [words(500), words(500).title(), "of the " * 250 + words(250),
                                  "1984 " * 500, "how many " * 250],
                         ids=["words", "names", "small words", "numbers", "stopwords"])
def test_title_phrases_build_only_what_is_used(text):
    mb, _ = peak_mb(lambda: retrieve.title_phrases(text, text))   # was 180 MB for words(500)
    assert mb < 3


def test_the_work_does_not_grow_with_the_question(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation. " * 2000)
    mb, seconds = peak_mb(lambda: retrieve.retrieve(cfg, "Emu War " + words(560)))
    assert mb < 30 and seconds < 10
    asked = max(len(r) for r in server.requests)
    assert asked < 1000            # the words sent to the search are bounded too


def test_a_passage_search_is_bounded():
    text = "The Emu War was a 1932 operation. " * 5000
    _, few = peak_mb(lambda: extract.best_window(text, words(30).split(), 400))
    _, many = peak_mb(lambda: extract.best_window(text, words(3000).split(), 400))
    assert many < few * 5 + 0.5


@pytest.mark.parametrize("verb", ["ask", "search"])
@pytest.mark.parametrize("bad", ["x" * 4001, "", "  ", None, 7, ["a"]],
                         ids=["long", "empty", "blank", "none", "number", "list"])
def test_every_surface_refuses_what_is_not_a_question(cfg, verb, bad):
    if verb == "ask":
        error = api.ask(bad, cfg=cfg, ensure=False)["error"]
        assert error["code"] == "usage_error"
    else:
        with pytest.raises(InfoForgeError) as err:
            api.search(bad, cfg=cfg)
        assert err.value.code == "usage_error"


def test_half_an_emoji_is_no_crash(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    assert api.search("Emu War \ud83d", cfg=cfg)["sources"]
