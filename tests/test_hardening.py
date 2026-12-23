"""What happens when something InfoForge needs is away, slow, full or damaged."""

from __future__ import annotations

import errno
import http.client
import json
import threading
import time
from collections import namedtuple
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fake_kiwix import zim_bytes
from test_corpus import FILE, NEW_BYTES, OLD_BYTES, update, upstream
from test_web import JSON, site

from infoforge import answer, api, cli, corpus, keys, retrieve, web
from infoforge.config import Endpoint, Zim
from infoforge.corpus import UpdateError

__all__ = ["site", "upstream"]     # fixtures from the two files above


class Model:
    """A chat server that misbehaves in one way."""

    def __init__(self, mode: str, key: str = "") -> None:
        self.asked = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                outer.asked += 1
                self.rfile.read(int(self.headers["Content-Length"]))
                if key and self.headers.get("Authorization") != f"Bearer {key}":
                    return self.reply(401, b'{"error": "bad key"}')
                if mode == "dead":
                    return self.connection.close()
                if mode == "hangs":
                    return time.sleep(8)
                if mode == "endless":
                    self.send_response(200)
                    self.end_headers()
                    try:
                        for _ in range(400):
                            self.wfile.write(b" " * 1000)
                            time.sleep(0.02)
                    except OSError:
                        pass
                    return None
                text = {"garbage": b"\x00\xff<html>", "wrong shape": b'{"choices": 7}',
                        "error": b"out of memory", "missing model": b"no such model"}.get(
                    mode, json.dumps({"choices": [{"message": {
                        "content": "ANSWERED: According to Emu War, 1932."}}]}).encode())
                return self.reply({"error": 500, "missing model": 404}.get(mode, 200), text)

            def reply(self, status, body):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


@pytest.fixture
def model():
    made = []

    def make(mode="answers", key=""):
        made.append(Model(mode, key))
        return made[-1]
    yield make
    for one in made:
        one.server.shutdown()
        one.server.server_close()


@pytest.fixture
def emus(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    return replace(cfg, fallbacks=(), hold_wait_s=0, timeout_s=1, total_timeout_s=2), server


# ------------------------------------------------------------------ the model

@pytest.mark.parametrize("mode", ["dead", "hangs", "endless", "garbage", "wrong shape", "error",
                                  "missing model", "wrong key"])
def test_whatever_the_model_does_the_passages_are_there_in_time(emus, model, mode):
    cfg, _ = emus
    key = "right" if mode == "wrong key" else ""
    url = model(mode, key).url
    start = time.monotonic()
    out = api.ask("When was the Emu War?", ensure=False,
                  cfg=replace(cfg, base_url=url, api_key="wrong" if key else ""))
    assert time.monotonic() - start < 6
    assert out["ok"] is False and "answer" not in out
    assert out["sources"][0]["excerpt"].endswith("The Emu War was a 1932 operation.")
    assert out["error"]["fix"] and "Traceback" not in out["error"]["message"]
    assert not key or "wrong" not in out["error"]["message"]


@pytest.mark.parametrize("mode", ["dead", "hangs", "garbage", "error", "missing model",
                                  "wrong key"])
def test_the_fallback_answers_when_the_first_model_cannot(emus, model, mode):
    cfg, _ = emus
    first = model(mode, "right" if mode == "wrong key" else "").url
    second = Endpoint(base_url=model().url, model_id="second", api_key="")
    out = api.ask("When was the Emu War?", ensure=False,
                  cfg=replace(cfg, base_url=first, total_timeout_s=5, fallbacks=(second,)))
    assert out["ok"] and out["model_id"] == "second"


def test_a_refused_key_is_the_error_when_the_fallback_is_away_too(emus, model):
    cfg, _ = emus
    second = Endpoint(base_url=model("dead").url, model_id="second", api_key="")
    out = api.ask("When was the Emu War?", ensure=False, cfg=replace(
        cfg, base_url=model("answers", "right").url, api_key="old", fallbacks=(second,)))
    assert out["error"]["code"] == "key_rejected"


def test_a_lease_that_somebody_else_holds_is_final(emus, monkeypatch):
    cfg, _ = emus
    seen = []

    def refuse(cfg, endpoint, prompt, session=None):
        seen.append(endpoint.model_id)
        raise answer.LLMRequestError("held", final=True)
    monkeypatch.setattr(answer, "call_endpoint", refuse)
    second = Endpoint(base_url="http://127.0.0.1:9/v1", model_id="second", api_key="")
    with pytest.raises(answer.LLMRequestError):
        answer.ask_llm(replace(cfg, fallbacks=(second,)), "p")
    assert len(seen) == 1


def test_a_benchmark_lease_is_final_too(emus, monkeypatch, fake_response):
    cfg, _ = emus
    body = {"error": {"code": "gpu_leased", "lease": {"kind": "benchmark"}}}
    for status in (409, 503):
        asked = []

        class Session:
            def post(self, url, **k):
                asked.append(url)
                return fake_response(status, "leased", body)
        second = Endpoint(base_url="http://127.0.0.1:9/v1", model_id="second", api_key="")
        with pytest.raises(answer.LLMRequestError):
            answer.ask_llm(replace(cfg, fallbacks=(second,)), "p", session=Session())
        assert len(asked) == 1


@pytest.mark.parametrize("text,verdict", [
    ("Water does not contain carbon. According to Water, it is H2O.", "answered"),
    ("Bats do not give birth to eggs. According to Bats, they bear live young.", "answered"),
    ("Water does not contain any information about that.", "not_in_sources"),
    ("Water does not give a date.", "not_in_sources"),
    ("Water does not cover the 2020 final.", "not_in_sources"),
    ("Water does not include the height of the tower.", "not_in_sources"),
    ("Water does not provide the winner. It describes a molecule.", "not_in_sources"),
    ("Water does not cover dental care. Source: Water", "answered"),
    ("Water does not mention the winner.", "not_in_sources")])
def test_a_subject_that_does_not_is_not_a_source_that_does_not(text, verdict):
    assert answer.parse_verdict("ANSWERED: " + text, ["Water", "Bats"]).verdict == verdict


# ------------------------------------------------------------ expensive questions

def asked(server, what):
    return [r for r in server.requests if r.startswith(f"/{what}")]


def test_fillers_are_never_looked_up_in_the_title_index(emus):
    cfg, server = emus
    server.add("Emu War", "The end of the Emu War.")
    api.search("of the " * 120, cfg=cfg)
    assert not asked(server, "suggest") and len(asked(server, "search")) == 1
    assert len(asked(server, "search")[0]) < 200


def test_a_title_made_of_fillers_is_found_without_a_full_text_search(emus):
    cfg, server = emus
    server.add("The Who", "The Who are a band.")
    assert api.search("the who", cfg=cfg)["sources"][0]["title"] == "The Who"
    assert not asked(server, "search")


def test_a_search_that_failed_is_not_tried_in_other_words(emus):
    cfg, server = emus
    server.broken_search = True
    api.search("Emu War soldiers machine guns", cfg=cfg)
    assert len(asked(server, "search")) == 1


@pytest.mark.parametrize("question,title", [
    ("What is a novel?", "Novel"), ("What is C?", "C (programming language)")])
def test_a_filler_that_is_the_subject_is_still_looked_up(emus, question, title):
    cfg, server = emus
    server.add(title, "An article.")
    assert title in [s["title"] for s in api.search(question, cfg=cfg)["sources"]]
    assert title == "Novel" or asked(server, "suggest")
    assert "What is" not in retrieve.title_phrases(question, question)


def test_exact_titles_are_looked_up_after_the_time_for_guesses(emus, monkeypatch):
    cfg, _ = emus
    monkeypatch.setattr(retrieve, "suggest", lambda *a, **k: time.sleep(1.1))
    monkeypatch.setattr(retrieve, "search", lambda *a, **k: [])
    out = api.search("soldiers guns emu war", cfg=replace(cfg, kiwix_timeout_s=3))
    assert out["sources"][0]["title"] == "Emu War"


def test_slow_title_lookups_leave_time_for_the_search(emus, monkeypatch):
    cfg, server = emus
    monkeypatch.setattr(retrieve, "suggest", lambda *a, **k: time.sleep(0.4))
    api.search("1932 operation war", cfg=replace(cfg, kiwix_timeout_s=1))
    assert asked(server, "search")


# ------------------------------------------------------------------ the archive

def test_a_missing_archive_is_fetched_again(upstream):
    cfg, server = upstream
    (cfg.zim_dir / FILE).unlink()
    server.books[FILE.removesuffix(".zim")]["date"] = "2026-09-15"     # nothing newer exists
    assert update(cfg)["action"] == "updated"
    assert (cfg.zim_dir / FILE).read_bytes() == NEW_BYTES


def test_a_missing_archive_whose_successor_fails_leaves_no_half_state(upstream, monkeypatch):
    cfg, _ = upstream
    (cfg.zim_dir / FILE).unlink()
    monkeypatch.setattr(corpus, "_verify_served", lambda *a: "it has no full-text index")
    with pytest.raises(UpdateError, match="not accepted"):
        update(cfg)
    assert not (cfg.zim_dir / FILE).exists() and not corpus._journal_path(cfg).exists()
    assert list(cfg.zim_dir.glob("*.rejected"))


def test_a_rejected_replacement_for_a_missing_archive_is_not_served_on(upstream, monkeypatch):
    cfg, server = upstream
    (cfg.zim_dir / FILE).unlink()
    (cfg.zim_dir / "notes.zim").write_bytes(OLD_BYTES)
    both = replace(cfg, zims=(*cfg.zims, Zim(file="notes.zim")))
    server.new_count = 0
    monkeypatch.setattr(corpus, "_verify_served", lambda *a: "it has no full-text index")
    with monkeypatch.context() as gone:
        real = corpus.kiwix.recreate
        gone.setattr(corpus.kiwix, "recreate", lambda c: real(replace(c, zims=tuple(
            z for z in c.zims if (c.zim_dir / z.file).exists()))))
        with pytest.raises(UpdateError, match="not accepted"):
            update(both)
    assert list(server.books) == ["notes"]


def test_a_cut_off_switch_without_an_old_archive_goes_on(upstream, monkeypatch):
    cfg, server = upstream
    (cfg.zim_dir / FILE).rename(cfg.zim_dir / "x")
    (cfg.zim_dir / FILE).write_bytes(NEW_BYTES)
    corpus._write_journal(cfg, {"old": FILE, "new": FILE, "release": "r.zim", "had_old": False})
    server.books = {}
    real = corpus.kiwix.is_up
    monkeypatch.setattr(corpus.kiwix, "is_up", lambda *a, **k: bool(server.books) and real(*a, **k))
    assert update(cfg)["action"] == "updated"


def test_a_kept_archive_comes_back_before_a_damaged_one_is_replaced(upstream):
    cfg, server = upstream
    path = cfg.zim_dir / FILE
    corpus.previous_path(path).write_bytes(OLD_BYTES)
    path.write_bytes(OLD_BYTES[:200])
    server.catalog = "<feed/>"              # and nothing to fetch
    assert update(cfg)["action"] == "not_listed"
    assert path.read_bytes() == OLD_BYTES


def test_a_repair_that_cannot_be_done_is_not_a_success(upstream):
    cfg, server = upstream
    (cfg.zim_dir / FILE).write_bytes(OLD_BYTES[:200])
    server.catalog = "<feed/>"
    with pytest.raises(UpdateError, match="incomplete.*no archive of that name"):
        update(cfg)


def test_an_archive_that_cannot_be_read_counts_as_damaged(upstream, monkeypatch):
    cfg, server = upstream
    path = cfg.zim_dir / FILE

    class Bad:
        def update(self, block):
            raise OSError(errno.EIO, "Input/output error")
    monkeypatch.setattr(corpus.hashlib, "md5", lambda **k: Bad())
    assert "cannot be read in full" in corpus.check_content(path)
    server.books[FILE.removesuffix(".zim")]["date"] = "2026-09-15"
    assert corpus.update(cfg, cfg.zims[0], repair=True)["action"] == "updated"


@pytest.mark.parametrize("missing,problem", [
    (False, "kiwix-serve does not answer (ReadTimeout)"), (True, corpus.NOT_BACK),
    (False, "kiwix-serve does not say what it serves")])
def test_a_busy_machine_does_not_condemn_the_new_archive(upstream, monkeypatch, missing, problem):
    cfg, _ = upstream
    if missing:
        (cfg.zim_dir / FILE).unlink()
    with monkeypatch.context() as busy:
        busy.setattr(corpus, "_verify_served", lambda *a: problem)
        with pytest.raises(UpdateError, match="kept for the next try"):
            update(cfg)
    assert not list(cfg.zim_dir.glob("*.rejected"))
    assert update(cfg)["action"] == "updated"


def test_articles_that_come_too_late_are_not_called_empty(library, monkeypatch):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")

    def late(cfg, url, session=None, errors=None):
        if errors is not None:
            errors.append("opening an article: ReadTimeout")
    monkeypatch.setattr(corpus.kiwix, "fetch_page", late)
    said = corpus.probe(cfg, "wikipedia_en_all_nopic")
    assert corpus._NO_REPLY.search(said), said


def test_a_podman_failure_in_the_undo_says_both_reasons(upstream, monkeypatch):
    cfg, _ = upstream

    def no(c):
        raise corpus.kiwix.KiwixError("podman said no")
    monkeypatch.setattr(corpus.kiwix, "recreate", no)
    with pytest.raises(UpdateError, match="podman said no.*files are back"):
        api.zim_update(cfg=cfg, notify=lambda t: None)
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES


def test_a_repair_leaves_a_whole_archive_alone(upstream):
    cfg, server = upstream
    server.books[FILE.removesuffix(".zim")]["date"] = "2026-09-15"
    assert corpus.update(cfg, cfg.zims[0], repair=True)["action"] == "none"


def test_a_damaged_archive_is_fetched_again_on_request(upstream):
    cfg, server = upstream
    path = cfg.zim_dir / FILE
    path.write_bytes(OLD_BYTES[:200] + b"X" + OLD_BYTES[201:])
    server.books[FILE.removesuffix(".zim")]["date"] = "2026-09-15"
    assert not api.zim_verify(cfg=cfg)["ok"]
    assert update(cfg)["action"] == "none"
    assert corpus.update(cfg, cfg.zims[0], repair=True)["action"] == "updated"
    assert api.zim_verify(cfg=cfg)["ok"] and not corpus.previous_path(path).exists()


def test_a_dropped_download_goes_on_by_itself(upstream, monkeypatch):
    cfg, server = upstream
    monkeypatch.setattr(corpus, "CHUNK", 10)
    monkeypatch.setattr(corpus, "RETRY_WAIT_S", 0)
    server.cut_after = 100
    assert update(cfg)["action"] == "updated"
    assert server.ranges == ["bytes=100-"]


@pytest.mark.parametrize("how", ["write", "nearly"])
def test_a_disk_that_fills_up_is_given_its_space_back(upstream, monkeypatch, how):
    cfg, _ = upstream
    usage = namedtuple("usage", "total used free")
    calls = []

    def disk(path):
        calls.append(1)
        return usage(1, 1, 10**12 if len(calls) == 1 or how == "write" else 10)
    monkeypatch.setattr(corpus.shutil, "disk_usage", disk)
    if how == "write":
        def full(*a):
            raise OSError(errno.ENOSPC, "No space left on device")
        monkeypatch.setattr(corpus.os, "fsync", full)
    with pytest.raises(UpdateError, match="disk filled up"):
        update(cfg)
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES
    assert not list(cfg.zim_dir.glob("*.part"))


def test_a_full_disk_during_the_switch_keeps_the_old_archive(upstream, monkeypatch):
    cfg, _ = upstream

    def full(*a):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(corpus, "_write_journal", full)
    with pytest.raises(UpdateError, match="No space"):
        update(cfg)
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES
    assert zim_bytes() == OLD_BYTES


# ---------------------------------------------------------------- many at once

def test_many_readers_at_once_are_all_told_something(site):
    out = []
    threads = [threading.Thread(target=lambda: out.append(
        site("GET", "/api/search?q=Emu+War")[0])) for _ in range(30)]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    assert out == [200] * 30


def test_a_connection_without_a_thread_gives_its_place_back(site, monkeypatch):
    page = site.library_server
    monkeypatch.setattr(ThreadingHTTPServer, "process_request",
                        lambda *a: (_ for _ in ()).throw(RuntimeError("can't start new thread")))
    for _ in range(web.MAX_CONNECTIONS + 1):
        with pytest.raises(RuntimeError):
            page.process_request(None, ("127.0.0.1", 1))


def test_a_full_page_turns_the_next_connection_away(site, monkeypatch):
    page = site.library_server
    monkeypatch.setattr(page._places, "acquire", lambda timeout: False)
    with pytest.raises((http.client.HTTPException, OSError)):
        site("GET", "/")


def test_a_reader_does_not_wait_for_ever(site, monkeypatch):
    seen = {}
    monkeypatch.setattr(web.api, "ask", lambda q, cfg, **k: seen.update(
        total=cfg.total_timeout_s) or {"ok": True, "sources": []})
    page = site.library
    page._cfg = replace(page._cfg, timeout_s=3000)
    site("POST", "/api/ask", '{"question": "When was the Emu War?"}', **JSON)
    assert seen["total"] == web.MAX_ANSWER_S


def test_many_questions_at_once_in_one_process(emus, model):
    cfg, _ = emus
    cfg = replace(cfg, base_url=model().url, total_timeout_s=20, timeout_s=20)
    out = []
    threads = [threading.Thread(target=lambda: out.append(
        api.ask("When was the Emu War?", cfg=cfg, ensure=False)["ok"])) for _ in range(12)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert out == [True] * 12


# ------------------------------------------------------------ who may use the page

PROXY = {"X_Forwarded_For": "203.0.113.9", "X_Forwarded_Proto": "https"}


@pytest.fixture
def shared(site):
    page = site.library
    page._cfg = replace(page._cfg, web_users=("avery@example.com",))
    return site


@pytest.mark.parametrize("path", ["/", "/api/search?q=Emu", "/api/status",
                                  "/read/wikipedia_en_all_nopic/Emu_War"])
def test_only_named_people_get_in_through_the_proxy(shared, path):
    host = "library.example.org"
    assert shared("GET", path, host=host, **PROXY)[0] == 403
    assert shared("GET", path, host=host, Tailscale_User_Login="sam@example.com", **PROXY)[0] == 403
    assert shared("GET", path, host=host, Tailscale_User_Login="Avery@example.com",
                  **PROXY)[0] == 200


def test_a_proxied_reader_cannot_pose_as_this_machine(shared):
    assert shared("GET", "/")[0] == 200                         # at the machine itself
    assert shared("GET", "/", **PROXY)[0] == 403                # Host: 127.0.0.1 through the proxy
    assert shared("GET", "/", host="library.example.org")[0] == 403
    assert shared("POST", "/api/check", "{}", **PROXY, **JSON)[0] == 403


# -------------------------------------------------------------------------- keys

@pytest.mark.parametrize("line,kept", [
    ('api_key: "old"   # from the model server', "   # from the model server"),
    ("api_key: old # mine", " # mine"), ('api_key: "a#b"', ""), ("api_key: ''", "")])
def test_a_new_key_keeps_the_comment_behind_it(tmp_path, line, kept):
    from infoforge.config import load
    path = tmp_path / "config.yaml"
    path.write_text(f"model_id: m\nbase_url: http://h/v1\n{line}\nzims: []\n")
    keys.set_key(load(path), "llm", "new-key")
    assert f'api_key: "new-key"{kept}\n' in path.read_text()


def test_the_repair_option_reaches_the_update(monkeypatch):
    seen = {}
    monkeypatch.setattr(api, "zim_update", lambda *a, **k: seen.update(k) or {"updated": []})
    monkeypatch.setattr(cli.signal, "signal", lambda *a: None)
    assert cli.main(["zim", "update", "--go", "--repair"]) == 0 and seen["repair"] is True
