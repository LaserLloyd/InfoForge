"""The reader page: what it answers, and what it refuses."""

from __future__ import annotations

import http.client
import json
import threading
from dataclasses import replace

import pytest

from infoforge import web


@pytest.fixture
def site(library, monkeypatch):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation. <script>alert(1)</script>")
    server.redirects["Emu_war"] = "Emu_War"
    cfg = replace(cfg, web_hosts=("library.example.org",))
    page = web.make_server(cfg, port=0)
    threading.Thread(target=page.serve_forever, args=(0.01,), daemon=True).start()
    port = page.server_address[1]

    def call(method, path, body=None, host=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host or f"127.0.0.1:{port}")
        data = body.encode() if isinstance(body, str) else body
        if data is not None:
            conn.putheader("Content-Length", str(len(data)))
        for name, value in headers.items():
            conn.putheader(name, value)
        conn.endheaders(data)
        resp = conn.getresponse()
        out = resp.status, resp.headers, resp.read()
        conn.close()
        return out
    call.server, call.port = server, port
    call.library, call.library_server = page.RequestHandlerClass.library, page
    yield call
    page.shutdown()
    page.server_close()


JSON = {"Content_Type": "application/json"}


def test_the_page_and_its_files_are_served_with_a_strict_policy(site):
    for path in web._STATIC:
        status, headers, body = site("GET", path)
        assert status == 200 and body
        assert "script-src 'self';" in headers["Content-Security-Policy"]
    page = site("GET", "/")[2].decode()
    assert "<script>" not in page and "onclick" not in page


def test_search_gives_passages_and_reader_links(site):
    status, _, body = site("GET", "/api/search?q=What+was+the+Emu+War%3F")
    row = json.loads(body)["sources"][0]
    assert status == 200 and row["read"] == "/read/wikipedia_en_all_nopic/Emu_War"
    assert "1932" in row["excerpt"]


def test_a_broken_library_is_not_reported_as_nothing_found(site):
    site.server.broken_search = True
    body = json.loads(site("GET", "/api/search?q=zebra")[2])
    assert body["error"]["code"] == "search_failed"


def test_an_article_runs_no_script_and_follows_redirects(site):
    status, headers, _ = site("GET", "/read/wikipedia_en_all_nopic/Emu_war")
    assert status == 302 and headers["Location"] == "/read/wikipedia_en_all_nopic/Emu_War"
    status, headers, body = site("GET", headers["Location"])
    policy = headers["Content-Security-Policy"]
    assert status == 200 and b"1932 operation" in body and b"New question" in body
    assert policy.startswith("sandbox") and "allow-scripts" not in policy
    assert "script-src" not in policy and "default-src 'none'" in policy


@pytest.mark.parametrize("path", [
    "/read/other_book/A", "/read/wikipedia_en_all_nopic/../../catalog",
    "/read/wikipedia_en_all_nopic/%2e%2e/%2e%2e/catalog", "/read/", "/etc/passwd", "/keys"])
def test_only_articles_of_enabled_archives_are_passed_on(site, path):
    assert site("GET", path)[0] == 404


@pytest.mark.parametrize("host,status", [
    ("evil.example", 421), ("127.0.0.1.evil.example", 421), ("", 421),
    ("library.example.org", 200), ("localhost:1", 200), ("[::1]:80", 200)])
def test_unknown_hosts_are_refused(site, host, status):
    assert site("GET", "/api/status", host=host or " ")[0] == status


def test_posts_from_other_sites_are_refused(site):
    body = json.dumps({"question": "x"})
    assert site("POST", "/api/check", body, Origin="https://evil.example", **JSON)[0] == 403
    assert site("POST", "/api/check", body, Sec_Fetch_Site="cross-site", **JSON)[0] == 403
    assert site("POST", "/api/check", body, Content_Type="text/plain")[0] == 415
    assert site("POST", "/api/ask", "x" * 9000, **JSON)[0] == 413
    assert site("POST", "/api/ask", "[]", **JSON)[0] == 400


def test_other_sites_cannot_start_searches_and_a_get_has_no_body(site):
    assert site("GET", "/api/search?q=emu", Sec_Fetch_Site="cross-site")[0] == 403
    assert site("GET", "/api/status", "GET /x HTTP/1.1\r\n\r\n")[0] == 400


def test_the_page_follows_a_renamed_archive_and_a_new_key(library, tmp_path):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    path = tmp_path / "live.yaml"
    keyfile = tmp_path / "k"
    keyfile.write_text("one")
    text = (f"model_id: m\nbase_url: http://h/v1\nkiwix_url: {server.url}\n"
            f"zim_dir: {cfg.zim_dir}\napi_key_file: {keyfile}\nzims:\n  - file: NAME.zim\n")
    path.write_text(text.replace("NAME", "wikipedia_en_all_nopic"))
    from infoforge.config import load
    page = web.Library(load(path))
    assert page.search("emu war")["ok"]
    server.books = {"renamed": server.books.pop("wikipedia_en_all_nopic")}
    assert page.search("emu war")["error"]["code"] == "search_failed"
    path.write_text(text.replace("NAME", "renamed"))
    keyfile.write_text("two")
    assert page.search("emu war")["ok"] and page.cfg.api_key == "two"
    path.write_text("half: [")          # being written right now
    assert page.search("emu war")["ok"]


def test_an_uncited_answer_is_withheld(site, monkeypatch):
    monkeypatch.setattr(web.api, "ask", lambda q, **kw: {
        "ok": False, "exit_code": 4, "reason": "uncited", "answer": "made up",
        "sources": [], "error": {"code": "uncited", "message": "m", "fix": "f"}})
    status, _, body = site("POST", "/api/ask", json.dumps({"question": "q"}), **JSON)
    assert status == 200 and b"made up" not in body


def test_status_shows_keys_by_name_only(site):
    body = site("GET", "/api/status")[2].decode()
    data = json.loads(body)
    assert data["archives"][0]["articles"] == 100
    assert {k["name"] for k in data["keys"]} == {"llm", "fallback-1"}
    assert "api_key\"" not in body


def test_questions_are_not_logged(site, tmp_path, capfd):
    site("GET", "/api/search?q=private+thing")
    assert "private" not in capfd.readouterr().err
