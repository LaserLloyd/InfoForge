"""Who asks decides how urgent a question is for a shared StudioForge server."""

from __future__ import annotations

import io
import json

import pytest
from helpers import SOURCES

from infoforge import answer as answer_mod
from infoforge import cli, mcp_server, retrieve, web
from infoforge import config as config_mod
from infoforge.answer import Answer
from infoforge.config import Endpoint
from infoforge.errors import ConfigError


class Stream(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty


@pytest.fixture
def sent(config_file, monkeypatch):
    """The priority of every chat body that would have been posted."""
    seen = []

    def fake(cfg, question, sources, session=None):
        seen.append(answer_mod.chat_body(cfg, cfg.primary, "p").get("priority"))
        return Answer(text="According to Emu War, 1932.",
                      endpoint=Endpoint("test-model", "http://x/v1"), cited=["Emu War"],
                      uncited=False, verdict="answered", verdict_source="model")
    monkeypatch.setattr(retrieve, "retrieve",
                        lambda cfg, q, max_articles=None, session=None: list(SOURCES))
    monkeypatch.setattr(answer_mod, "answer_question", fake)
    monkeypatch.setenv("INFOFORGE_STUDIOFORGE", "true")
    return seen


def terminal(monkeypatch, stdin, stderr=True):
    monkeypatch.setattr("sys.stdin", Stream(stdin))
    monkeypatch.setattr("sys.stderr", Stream(stderr))


@pytest.mark.parametrize("stdin, stderr, tier", [(True, True, 1), (False, True, 2),
                                                 (True, False, 2), (False, False, 2)])
def test_a_person_at_a_terminal_goes_before_a_script(sent, monkeypatch, stdin, stderr, tier):
    terminal(monkeypatch, stdin, stderr)
    assert cli.main(["ask", "what was the emu war"]) == 0
    assert sent == [tier]


def test_a_closed_stdin_is_not_a_person(sent, monkeypatch):
    monkeypatch.setattr("sys.stdin", None)
    assert cli.main(["ask", "q"]) == 0
    assert sent == [2]


def test_the_flag_beats_the_config_and_the_config_beats_the_caller(sent, monkeypatch):
    terminal(monkeypatch, True)
    monkeypatch.setenv("INFOFORGE_PRIORITY", "3")
    assert cli.main(["ask", "q"]) == 0
    assert cli.main(["ask", "q", "--priority", "2", "--max-wait", "5"]) == 0
    assert mcp_server.tool_ask("q")["ok"]
    assert sent == [3, 2, 3]


def test_mcp_is_a_program_and_the_page_is_a_person(sent):
    assert mcp_server.tool_ask("q")["ok"]
    assert web.Library(config_mod.load()).ask("q")[0] == 200
    assert sent == [2, 1]


def test_the_config_counts_for_the_page_too(sent, monkeypatch):
    monkeypatch.setenv("INFOFORGE_PRIORITY", "3")
    assert web.Library(config_mod.load()).ask("q")[0] == 200
    assert sent == [3]


def test_an_unreadable_config_keeps_the_answer_shape(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_bytes(b"model_id: \xff\xfe\n")
    assert cli.main(["--config", str(bad), "ask", "q", "--json"]) != 0
    out = json.loads(capsys.readouterr().out)
    assert out["question"] == "q" and out["sources"] == []


def test_only_the_three_tiers(sent, monkeypatch):
    with pytest.raises(SystemExit) as exc:
        cli.main(["ask", "q", "--priority", "4"])
    assert exc.value.code == 2 and sent == []
    monkeypatch.setenv("INFOFORGE_PRIORITY", "4")
    with pytest.raises(ConfigError):
        config_mod.load()


def test_nothing_is_sent_to_another_kind_of_server(sent, monkeypatch):
    monkeypatch.setenv("INFOFORGE_STUDIOFORGE", "false")
    assert cli.main(["ask", "q", "--priority", "1"]) == 0
    assert sent == [None]
