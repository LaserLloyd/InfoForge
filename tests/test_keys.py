"""Keys are listed, set, tested and removed by name; the value never appears."""

from __future__ import annotations

import io
import os
import stat

import pytest
import requests
import yaml
from conftest import FakeResponse

from infoforge import answer, cli, keys
from infoforge.config import load, read_key_file
from infoforge.errors import ConfigError

SECRET = "sk-Very:Secret#1'\"x"


@pytest.fixture
def server(monkeypatch):
    """The chat server's /models, accepting only SECRET."""
    def request(self, method, url, headers=None, **kw):
        ok = (headers or {}).get("Authorization") == f"Bearer {SECRET}"
        return FakeResponse(200 if ok else 401, json_data={"data": []})
    monkeypatch.setattr(requests.Session, "request", request)


def run(monkeypatch, *argv, typed=""):
    monkeypatch.setattr("sys.stdin", io.StringIO(typed))
    return cli.main(["keys", *argv])


def test_set_test_list_and_remove_without_showing_the_value(config_file, server, monkeypatch,
                                                            capsys):
    before = yaml.safe_load(config_file.read_text())
    config_file.write_text("# my notes\n" + config_file.read_text())
    assert run(monkeypatch, "test") == 1
    assert "needs a key and none is set for 'llm'" in capsys.readouterr().out
    assert run(monkeypatch, "set", "llm", typed=SECRET + "\n") == 0
    assert "accepted the key" in capsys.readouterr().out
    text = config_file.read_text()
    assert text.startswith("# my notes\n")
    assert yaml.safe_load(text) == {**before, "api_key": SECRET}
    assert stat.S_IMODE(os.stat(config_file).st_mode) == 0o600
    assert run(monkeypatch) == 0
    listing = capsys.readouterr().out
    assert "llm: present" in listing and str(config_file) in listing
    assert "never recorded" not in listing and SECRET not in listing
    assert run(monkeypatch, "remove", "llm") == 0
    assert yaml.safe_load(config_file.read_text())["api_key"] == ""
    state = keys._state_path().read_text() if keys._state_path().exists() else ""
    assert SECRET not in state


def test_a_refused_key_is_named_with_its_place(config_file, server, monkeypatch, capsys):
    assert run(monkeypatch, "set", "llm", typed="wrong-key\n") == 1
    out = capsys.readouterr().out
    assert "refused the key 'llm'" in out and str(config_file) in out
    assert "wrong-key" not in out
    run(monkeypatch)
    assert "llm: rejected" in capsys.readouterr().out


@pytest.mark.parametrize("typed", ["", "two words\n", "bell\x07\n", "ключ\n"])
def test_a_value_that_cannot_be_a_key_changes_nothing(config_file, server, monkeypatch, typed):
    before = config_file.read_text()
    assert run(monkeypatch, "set", "llm", typed=typed) == 2
    assert config_file.read_text() == before


def test_a_layout_that_cannot_be_edited_safely_is_left_alone(config_file, monkeypatch, server):
    config_file.write_text(config_file.read_text() + "api_key: >-\n  folded\n")
    before = config_file.read_text()
    assert run(monkeypatch, "set", "llm", typed=SECRET + "\n") == 2
    assert config_file.read_text() == before


def test_a_key_from_the_environment_or_a_managed_file_is_changed_there(
        config_file, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INFOFORGE_API_KEY", SECRET)
    assert run(monkeypatch, "set", "llm", typed="x\n") == 2
    assert "INFOFORGE_API_KEY" in capsys.readouterr().err
    monkeypatch.delenv("INFOFORGE_API_KEY")
    store = tmp_path / "keys.env"
    store.write_text(f"OTHER=nope\nexport RIG_KEY='{SECRET}'\n")
    config_file.write_text(config_file.read_text() + f"api_key_file: '{store}#RIG_KEY'\n")
    assert load().api_key == SECRET
    assert run(monkeypatch, "remove", "llm") == 2
    captured = capsys.readouterr()
    assert "keys.env#RIG_KEY" in captured.err and SECRET not in captured.err + captured.out


def test_key_file_problems_are_told_without_the_content(tmp_path, capsys):
    store = tmp_path / "k"
    store.write_text(SECRET + "\n")
    assert read_key_file(str(store)) == SECRET
    store.write_text(f"A={SECRET}\nB=2\n")
    assert read_key_file(str(store)) == ""
    assert read_key_file(f"{store}#C") == ""
    assert read_key_file(str(tmp_path / "absent")) == ""
    err = capsys.readouterr().err
    assert "path#NAME" in err and "no value for C" in err and SECRET not in err


@pytest.mark.parametrize("key,code", [("", "key_missing"), ("bad-key", "key_rejected")])
def test_ask_says_which_key_and_where(cfg, key, code):
    from dataclasses import replace
    cfg = replace(cfg, api_key=key, path=cfg.zim_dir / "c.yaml", sources={"api_key": "file"})

    class S:
        def post(self, url, **kw):
            return FakeResponse(401, "no")
    with pytest.raises(answer.LLMKeyError) as err:
        answer.call_endpoint(cfg, cfg.primary, "p", session=S())
    assert err.value.code == code
    assert "infoforge keys set llm" in str(err.value) and "bad-key" not in str(err.value)


@pytest.mark.parametrize("raw", ["sk-SECRET\n", "  sk-SECRET  ", "sk-SECRET\r"])
def test_line_ends_around_a_key_are_removed(config_file, monkeypatch, raw):
    monkeypatch.setenv("INFOFORGE_API_KEY", raw)
    assert load().api_key == "sk-SECRET"


def test_a_key_never_appears_in_an_error(config_file, monkeypatch, capsys):
    monkeypatch.setenv("INFOFORGE_API_KEY", "sk-SEC\nRET")
    with pytest.raises(ConfigError) as err:
        load()
    assert "sk-SEC" not in str(err.value)
    monkeypatch.delenv("INFOFORGE_API_KEY")
    config_file.write_text('model_id: m\napi_key: "sk-SECRET\nbase_url: http://h/v1\n')
    with pytest.raises(ConfigError) as err:
        load()
    assert "sk-SECRET" not in str(err.value) and "line" in str(err.value)


def test_a_key_in_a_transport_error_is_not_logged(cfg, capsys, monkeypatch):
    import os
    from dataclasses import replace
    from pathlib import Path
    cfg = replace(cfg, api_key="sk-SECRET", fallbacks=())

    class S:
        def post(self, *a, **k):
            raise requests.exceptions.InvalidHeader("bad header 'Bearer sk-SECRET'")
    with pytest.raises(answer.LLMUnreachableError):
        answer.ask_llm(cfg, "p", session=S())
    log = Path(os.environ["INFOFORGE_LOG"]).read_text()
    assert "sk-SECRET" not in capsys.readouterr().err + log and "InvalidHeader" in log


def test_a_key_typed_as_a_name_is_not_echoed(config_file, monkeypatch, capsys):
    assert run(monkeypatch, "set", "sk-typed-here", typed="x\n") == 2
    assert "sk-typed-here" not in capsys.readouterr().err


def test_unknown_key_name(cfg):
    with pytest.raises(ConfigError, match="no key called"):
        keys.find(cfg, "sync")
