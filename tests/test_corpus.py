"""Archives: whole or damaged, healthy or not, and updates that can only end well."""

from __future__ import annotations

import hashlib
from dataclasses import replace

import pytest
from fake_kiwix import zim_bytes

from infoforge import api, cli, corpus, kiwix
from infoforge.config import Zim, load
from infoforge.corpus import UpdateError

FILE = "wikipedia_en_all_nopic.zim"
NEW = "wikipedia_en_all_nopic_2026-09.zim"
OLD_BYTES, NEW_BYTES = zim_bytes(), zim_bytes(b"newer" * 100)


# ------------------------------------------------------------------- the file

def test_a_cut_off_archive_is_noticed(tmp_path):
    path = tmp_path / "a.zim"
    path.write_bytes(NEW_BYTES)
    assert corpus.check_file(path) == "" and corpus.check_content(path) == ""
    path.write_bytes(NEW_BYTES[:-9])
    assert "incomplete" in corpus.check_file(path)
    path.write_bytes(NEW_BYTES[:200] + b"X" + NEW_BYTES[201:])
    assert corpus.check_file(path) == "" and "damaged" in corpus.check_content(path)
    path.write_bytes(b"<html>")
    assert "not a ZIM" in corpus.check_file(path)


# ------------------------------------------------------------------ the health

def test_health_is_ok_and_silent(library, monkeypatch, capsys):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    assert api.health(cfg=cfg)["ok"] is True
    monkeypatch.setattr(api, "load_cfg", lambda config=None, c=None: cfg)
    assert cli.main(["health", "--quiet"]) == 0
    assert capsys.readouterr().out == ""


def test_health_sees_what_an_answering_server_hides(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    server.broken_search = True          # the front page still answers 200
    assert "finds none of them" in api.health(cfg=cfg)["problems"][0]
    server.broken_search = False
    server.pages["Emu_War"] = "<html></html>"
    assert "no random article could be opened" in api.health(cfg=cfg)["problems"][0]


def test_health_flags_an_old_archive_as_a_warning_only(library):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    server.books["wikipedia_en_all_nopic"]["date"] = "2020-01-01"
    report = api.health(cfg=cfg)
    assert report["ok"] and "2020-01-01" in report["warnings"][0]
    assert not api.health(cfg=replace(cfg, corpus_max_age_days=0))["warnings"]


def test_health_fix_restarts_a_dead_container(library, monkeypatch):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    alive = []
    real = kiwix.is_up
    monkeypatch.setattr(kiwix, "is_up", lambda *a, **k: bool(alive) and real(*a, **k))
    monkeypatch.setattr(kiwix, "podman_available", lambda: True)
    monkeypatch.setattr(kiwix, "ensure",
                        lambda c: alive.append(1) or {"action": "started", "files": []})
    assert not api.health(cfg=cfg)["ok"]
    report = api.health(cfg=cfg, fix=True)
    assert report["ok"] and report["fixed"] == ["started the kiwix container"]


# --------------------------------------------------------------- check-update

def catalog(server, name=NEW, day="2026-09-15", size=len(NEW_BYTES)):
    """The real catalogue's shape: the flavour stands apart from the name."""
    server.catalog = (
        "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:dc='http://purl.org/dc/terms/'>"
        "<entry><name>wikipedia_en_all</name><flavour>maxi</flavour>"
        "<dc:issued>2026-11-01T00:00:00Z</dc:issued><link "
        "rel='http://opds-spec.org/acquisition/open-access' length='9' "
        f"href='{server.url}/d/wikipedia_en_all_maxi_2026-11.zim.meta4'/></entry>"
        "<entry><name>wikipedia_en_all</name><flavour>nopic</flavour>"
        f"<dc:issued>{day}T00:00:00Z</dc:issued><link "
        f"rel='http://opds-spec.org/acquisition/open-access' length='{size}' "
        f"href='{server.url}/d/{name}.meta4'/></entry></feed>")


@pytest.fixture
def upstream(library, monkeypatch):
    cfg, server = library
    server.add("Emu War", "The Emu War was a 1932 operation.")
    monkeypatch.setattr(corpus, "CATALOG_URL", server.url + "/upstream")
    monkeypatch.setattr(corpus, "_official", lambda url: url.startswith(server.url))
    catalog(server)
    server.files[f"/d/{NEW}"] = NEW_BYTES
    server.files[f"/d/{NEW}.sha256"] = \
        f"{hashlib.sha256(NEW_BYTES).hexdigest()}  {NEW}\n".encode()

    def recreate(c):
        """What a new container does: serve what is on disk now."""
        served = {}
        for z in c.enabled_zims:
            data = (c.zim_dir / z.file).read_bytes()
            new = data == NEW_BYTES
            served[z.books_name] = {"date": "2026-09-15" if new else "2026-06-17",
                                    "articles": server.new_count if new else 100, "ft": "yes"}
        server.books = served
        return [z.file for z in c.enabled_zims]
    server.new_count = 110
    monkeypatch.setattr(kiwix, "recreate", recreate)
    monkeypatch.setattr(kiwix, "podman_available", lambda: True)
    return cfg, server


def test_check_update_matches_the_flavour_and_dates_an_undated_file(upstream):
    cfg, _ = upstream
    row = api.zim_check_update(cfg=cfg)["checked"][0]
    assert (row["local_date"], row["latest"], row["newer_available"]) == \
        ("2026-06", "2026-09", True)


def test_check_update_never_calls_unknown_up_to_date(upstream, monkeypatch, capsys):
    cfg, server = upstream
    server.books = {}
    row = api.zim_check_update(cfg=cfg)["checked"][0]
    assert row["newer_available"] is None
    cli._zim_check_update({"checked": [row]}, False)
    assert "up to date" not in capsys.readouterr().out


# --------------------------------------------------------------------- update

def update(cfg, **kw):
    return api.zim_update(cfg=cfg, notify=lambda text: None, **kw)["updated"][0]


def test_update_switches_and_removes_the_old_archive(upstream):
    cfg, _ = upstream
    assert update(cfg)["action"] == "updated"
    assert (cfg.zim_dir / FILE).read_bytes() == NEW_BYTES
    assert sorted(p.name for p in cfg.zim_dir.glob("*.zim*")) == [FILE]
    assert update(cfg)["action"] == "none"


def test_update_can_keep_the_old_archive(upstream):
    cfg, _ = upstream
    update(cfg, keep_previous=True)
    assert (cfg.zim_dir / f"{FILE}.previous").read_bytes() == OLD_BYTES


def test_a_bad_checksum_changes_nothing(upstream):
    cfg, server = upstream
    server.files[f"/d/{NEW}.sha256"] = b"0" * 64
    with pytest.raises(UpdateError, match="does not match"):
        update(cfg)
    assert [p.name for p in cfg.zim_dir.glob("*.zim*")] == [FILE]
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES


@pytest.mark.parametrize("fault", ["few articles", "container"])
def test_an_archive_that_does_not_answer_is_rolled_back(upstream, monkeypatch, fault):
    cfg, server = upstream
    if fault == "few articles":
        server.new_count = 3
    else:
        real, calls = kiwix.recreate, []

        def once(c):
            calls.append(1)
            if len(calls) == 1:
                raise kiwix.KiwixError("podman said no")
            return real(c)
        monkeypatch.setattr(kiwix, "recreate", once)
    with pytest.raises(UpdateError, match="previous one is being served"):
        update(cfg)
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES
    assert server.books["wikipedia_en_all_nopic"]["articles"] == 100
    # and it is not downloaded again on the next timer run
    before = len(server.requests)
    with pytest.raises(UpdateError, match="was tried before"):
        update(cfg)
    assert not any(NEW in r for r in server.requests[before:])


def test_an_interrupted_download_continues(upstream, monkeypatch):
    cfg, server = upstream
    monkeypatch.setattr(corpus, "CHUNK", 10)
    server.cut_after = 100
    with pytest.raises(UpdateError, match="again to continue"):
        update(cfg)
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES
    assert update(cfg)["action"] == "updated"
    assert server.ranges == ["bytes=100-"]   # continued, not started again
    assert (cfg.zim_dir / FILE).read_bytes() == NEW_BYTES


def test_a_swap_cut_off_between_its_renames_is_undone(upstream):
    cfg, server = upstream
    (cfg.zim_dir / FILE).rename(cfg.zim_dir / f"{FILE}.previous")
    assert "missing" in api.health(cfg=cfg)["problems"][0]
    report = api.health(cfg=cfg, fix=True)
    assert report["ok"] and (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES


def test_too_little_space_is_said_before_the_download(upstream, monkeypatch):
    cfg, server = upstream
    monkeypatch.setattr(corpus.shutil, "disk_usage",
                        lambda p: type("U", (), {"free": 10})())
    with pytest.raises(UpdateError, match="disk space"):
        update(cfg)
    assert not any(NEW in r for r in server.requests)


def test_a_dated_archive_is_renamed_in_the_config(upstream, tmp_path):
    cfg, server = upstream
    old = "wikipedia_en_all_nopic_2026-06.zim"
    (cfg.zim_dir / FILE).rename(cfg.zim_dir / old)
    server.books = {old[:-4]: server.books["wikipedia_en_all_nopic"]}
    path = tmp_path / "c.yaml"
    path.write_text(f"# was {old}\nmodel_id: m\nbase_url: http://h/v1\n"
                    f"kiwix_url: {cfg.kiwix_url}\nzim_dir: {cfg.zim_dir}\nzims:\n"
                    f"  - file: \"{old}\"   # the big one\n    name: W\n")
    assert update(load(path))["file"] == NEW
    text = path.read_text()
    assert f"file: \"{NEW}\"   # the big one" in text and f"# was {old}" in text
    assert [p.name for p in cfg.zim_dir.glob("*.zim*")] == [NEW]


def test_downloads_come_only_from_the_kiwix_domain():
    assert corpus._official("https://lb.download.kiwix.org/zim/a.zim")
    for url in ("http://download.kiwix.org/a", "https://kiwix.org.evil.example/a",
                "https://notkiwix.org/a"):
        assert not corpus._official(url)
    with pytest.raises(UpdateError, match="outside"):
        corpus.published_sha256(corpus.Release("a.zim", "https://evil.example/a.zim", 1, ""))


def test_update_command_needs_go(upstream, monkeypatch, capsys):
    cfg, server = upstream
    monkeypatch.setattr(api, "load_cfg", lambda config=None, c=None: cfg)
    assert cli.main(["zim", "update"]) == 0
    assert "Nothing was changed" in capsys.readouterr().out
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES


def test_recreate_keeps_the_old_container_when_the_image_cannot_be_pulled(cfg, monkeypatch):
    import subprocess
    calls = []

    def podman(*args, check=False, timeout=None):
        calls.append(args[0])
        bad = args[:2] == ("image", "exists") or args[0] == "pull"
        return subprocess.CompletedProcess(args, 1 if bad else 0, "", "offline")
    monkeypatch.setattr(kiwix, "_podman", podman)
    cfg = replace(cfg, zims=(Zim(file=FILE),))
    with pytest.raises(kiwix.KiwixError, match="left alone"):
        kiwix.recreate(cfg)
    assert "rm" not in calls


def test_health_fix_keeps_its_hands_off_a_running_update(upstream):
    cfg, _ = upstream
    (cfg.zim_dir / FILE).rename(cfg.zim_dir / f"{FILE}.previous")
    with corpus._update_lock(cfg.zim_dir):
        report = api.health(cfg=cfg, fix=True)
        assert report["ok"] and "an update is running" in report["warnings"][0]
        assert not (cfg.zim_dir / FILE).exists()
        with pytest.raises(UpdateError, match="already running"):
            update(cfg)
