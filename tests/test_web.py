"""The reader page: what it answers, and what it refuses."""

from __future__ import annotations

import http.client
import json
import re
import threading
import urllib.parse
from dataclasses import replace
from importlib import resources
from pathlib import Path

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


def test_an_answer_that_is_being_written_is_shared_not_asked_for_twice(site, monkeypatch):
    """A reader who opens an article and comes back, or presses Enter twice, asks the same again."""
    started, go, asked = threading.Event(), threading.Event(), []

    def slow(question, **kw):
        asked.append(question)
        started.set()
        assert go.wait(10)
        return {"ok": True, "reason": "answered", "answer": f"answer {len(asked)}", "sources": []}
    monkeypatch.setattr(web.api, "ask", slow)
    out = []

    def ask(question="why"):
        out.append(site("POST", "/api/ask", json.dumps({"question": question}), **JSON))
    readers = [threading.Thread(target=ask) for _ in range(web.MAX_ASKS + 2)]
    readers[0].start()
    assert started.wait(10)
    for reader in readers[1:]:
        reader.start()
    ask_other = threading.Thread(target=ask, args=("another",))     # they hold one place, not all
    ask_other.start()
    while len(asked) < 2:
        threading.Event().wait(0.01)
    go.set()
    for thread in [*readers, ask_other]:
        thread.join(10)
    assert asked == ["why", "another"] and [status for status, _, _ in out] == [200] * len(out)
    ask()                                                           # a finished one is not kept
    assert asked == ["why", "another", "why"] and not site.library._writing


def test_an_answer_that_fails_gives_its_place_back(site, monkeypatch):
    def broken(question, **kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(web.api, "ask", broken)
    for _ in range(web.MAX_ASKS + 1):
        with pytest.raises(RuntimeError):
            site.library.ask("why")
    assert not site.library._writing


def test_status_shows_keys_by_name_only(site):
    body = site("GET", "/api/status")[2].decode()
    data = json.loads(body)
    assert data["archives"][0]["articles"] == 100
    assert {k["name"] for k in data["keys"]} == {"llm", "fallback-1"}
    assert "api_key\"" not in body


def test_questions_are_not_logged(site, tmp_path, capfd):
    site("GET", "/api/search?q=private+thing")
    assert "private" not in capfd.readouterr().err


# ------------------------------------------------------------------ the way back

def test_an_article_leads_back_to_the_results_it_was_opened_from(site):
    page = site("GET", "/read/wikipedia_en_all_nopic/Emu_War?q=What+was+it%3F")[2].decode()
    assert '<a href="/?q=What%20was%20it%3F"' in page and "Back to the results" in page
    assert "New question" not in page
    status, headers, _ = site("GET", "/read/wikipedia_en_all_nopic/Emu_war?q=emu+war")
    assert status == 302
    assert headers["Location"] == "/read/wikipedia_en_all_nopic/Emu_War?q=emu%20war"
    assert not any("q=" in path for path in site.server.requests)      # kiwix never sees it


@pytest.mark.parametrize("question", ['"><script>alert(1)</script>', "'\"&<", "\U0001f986 é"])
def test_the_question_cannot_write_markup_into_an_article(site, question):
    quoted = urllib.parse.quote(question)
    page = site("GET", f"/read/wikipedia_en_all_nopic/Emu_War?q={quoted}")[2].decode()
    bar = page[page.index("position:sticky"):page.index("Offline copy")]
    assert f'href="/?q={urllib.parse.quote(question, safe="")}"' in bar
    assert "<script" not in bar


def test_the_question_in_the_way_back_has_a_limit(site):
    page = site("GET", f"/read/wikipedia_en_all_nopic/Emu_War?q={'a' * 3000}")[2].decode()
    assert "a" * web.MAX_QUESTION in page and "a" * (web.MAX_QUESTION + 1) not in page


# ------------------------------------------------------------------ the page's own files

def _file(name):
    return resources.files("infoforge").joinpath("webpage", name).read_text("utf-8")


def test_every_part_the_script_looks_up_is_on_the_page():
    ids = re.findall(r'\sid="([\w-]+)"', _file("index.html"))
    assert len(ids) == len(set(ids))
    wanted = set(re.findall(r"\$\('([\w-]+)'\)", _file("app.js")))
    assert wanted and wanted <= set(ids), sorted(wanted - set(ids))


def test_the_script_never_writes_markup():
    """Questions, answers and passages are other people's text: text nodes only."""
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(",
                         _file("app.js"))


def test_a_question_on_its_way_is_not_sent_again():
    script = _file("app.js")
    submit = script[script.index("$('form').addEventListener"):script.index("$('new')")]
    guard = "if (shown?.question === question && (running || !shown.found)) return;"
    assert submit.index(guard) < submit.index("run(question);")
    switch = script[script.index("switches.forEach(s => s.addEventListener"):script.index("function saved")]
    assert "else if (running) shown.wait();" in switch and "abort" not in switch and "halt" not in switch


def test_kept_results_are_checked_before_they_are_shown():
    script = _file("app.js")
    assert "rows.filter(isKept)" in script and script.count("sessionStorage.getItem") == 1


def test_the_focus_moves_on_when_the_pressed_button_goes():
    script = _file("app.js")
    box = script[script.index("function showBox"):script.index("// Bold the question")]
    assert box.index("box.contains(document.activeElement)") < box.index("box.replaceChildren")
    assert ".focus(" in box


def test_colours_come_from_the_theme_only():
    css = _file("app.css")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\s*[;,)]|\b(?:rgb|hsl|oklch)a?\(", css)
    themed = _file("ui-theme/ui-theme.css")
    used = {v for v in re.findall(r"var\((--[\w-]+)\)", css)}
    assert not [v for v in used if f"{v}:" not in themed]


def test_the_settings_window_holds_what_the_footer_held():
    page = _file("index.html")
    window = page[page.index('id="settings"'):]
    assert "data-ui-themes" in window and "data-ui-comfort" in window and 'id="check"' in window
    assert page.count("data-write") == 2       # beside the question and in the settings


def test_every_file_the_page_names_is_served(site):
    named = re.findall(r'<(?:script|link)[^>]+(?:src|href)="(/[^"]+)"', _file("index.html"))
    assert "/ui-theme/ui-theme.css" in named and "/ui-theme/ui-components.css" in named
    for path in named:
        status, headers, body = site("GET", path)
        assert status == 200 and body, path
    assert site("GET", "/ui-theme/files.json")[0] == 404       # the copy's own records are not
    assert site("GET", "/ui-theme/../app.js")[0] == 404


def test_the_page_starts_with_the_themes_the_copy_was_made_for():
    """forgeui.json names the themes; a refresh checks that the new ThemeForge still has them."""
    manifest = Path(__file__).parent.parent / "forgeui.json"
    chosen = json.loads(manifest.read_text("utf-8"))["settings"]
    head = _file("index.html")
    said = {name: value for name, value in re.findall(r'data-([\w-]+)="([^"]+)"', head[:head.index("</head>")])}
    assert said == {"themes": ",".join(chosen["themes"]), "default": chosen["default"],
                    "default-dark": chosen["default_dark"], "default-light": chosen["default_light"],
                    "storage-key": chosen["storage_key"]}
