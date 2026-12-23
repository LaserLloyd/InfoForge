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
    monkeypatch.setattr(kiwix, "stop", lambda: server.books.clear())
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
    before = len(server.requests)
    if fault == "container":
        # The archive was not at fault: the download is there for the next try.
        server.ranges.clear()
        assert update(cfg)["action"] == "updated"
        assert server.ranges == [f"bytes={len(NEW_BYTES)}-"]
        return
    # and it is not downloaded again on the next timer run
    with pytest.raises(UpdateError, match="was tried before"):
        update(cfg)
    assert not any(NEW in r for r in server.requests[before:])


def test_an_interrupted_download_continues(upstream, monkeypatch):
    cfg, server = upstream
    monkeypatch.setattr(corpus, "CHUNK", 10)
    monkeypatch.setattr(corpus, "TRIES_WITHOUT_PROGRESS", 0)     # one try, as if stopped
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
    cfg, old = dated_config(cfg, server, tmp_path,
                            '  # was {0}\n  - file: "{0}"   # the big one\n')
    path = cfg.path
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


def test_health_fix_keeps_its_hands_off_a_running_update(upstream, monkeypatch):
    cfg, _ = upstream
    (cfg.zim_dir / FILE).rename(cfg.zim_dir / f"{FILE}.previous")
    monkeypatch.setattr(corpus, "SWITCH_WAIT_S", 0.1)
    with corpus._lock(cfg, "switch"):
        report = api.health(cfg=cfg, fix=True)
        # Not repaired, and not called healthy either.
        assert not report["ok"] and "update is already running" in report["problems"][-1]
        assert not (cfg.zim_dir / FILE).exists()
    with corpus._lock(cfg, "update"), pytest.raises(UpdateError, match="already running"):
        update(cfg)


def test_a_dead_library_is_still_repaired_during_a_long_download(upstream, monkeypatch):
    cfg, server = upstream
    server.books = {}
    with corpus._lock(cfg, "update"):
        assert not api.health(cfg=cfg)["ok"]
        report = api.health(cfg=cfg, fix=True)
    assert report["ok"] and report["fixed"] == ["recreated the kiwix container"]


def test_a_restart_that_does_not_help_is_not_repeated_all_day(upstream, monkeypatch):
    cfg, server = upstream
    calls = []
    monkeypatch.setattr(kiwix, "recreate", lambda c: calls.append(1))
    server.books = {}
    for _ in range(3):
        assert not api.health(cfg=cfg, fix=True)["ok"]
    assert len(calls) == 1


def test_a_missing_second_archive_does_not_restart_the_first(upstream, monkeypatch):
    cfg, _ = upstream
    monkeypatch.setattr(kiwix, "recreate", lambda c: pytest.fail("restarted a working library"))
    both = replace(cfg, zims=(*cfg.zims, Zim(file="not_here_yet.zim")))
    report = api.health(cfg=both, fix=True)
    assert not report["ok"] and all("not_here_yet" in p for p in report["problems"])


# ---------------------------------------------------------- cut off mid-switch

class PowerCut(BaseException):
    """Nothing in the program runs after this."""


@pytest.mark.parametrize("stage", ["after the journal", "between the moves", "after the moves",
                                   "while checking"])
@pytest.mark.parametrize("dated", [False, True])
def test_a_switch_cut_off_anywhere_is_undone(upstream, monkeypatch, tmp_path, stage, dated):
    cfg, server = upstream
    name = FILE
    if dated:
        cfg, name = dated_config(cfg, server, tmp_path)
    real_replace, real_recreate = corpus.os.replace, kiwix.recreate
    moves = []

    def move(src, dst):
        if ".zim" not in str(src) or "state" in str(src):
            return real_replace(src, dst)
        if stage == "after the journal" or (stage == "between the moves" and moves):
            raise PowerCut
        moves.append(src)
        return real_replace(src, dst)

    def recreate(c):
        if stage == "after the moves":
            raise PowerCut
        return real_recreate(c)

    def check(*a):
        raise PowerCut
    # A context, not undo(): undo() would also drop conftest's scratch log path.
    with monkeypatch.context() as cut:
        cut.setattr(corpus, "_undo_switch", lambda *a: None)   # the process is gone
        cut.setattr(corpus.os, "replace", move)
        cut.setattr(kiwix, "recreate", recreate)
        if stage == "while checking":
            cut.setattr(corpus, "_verify_served", check)
        with pytest.raises(PowerCut):
            corpus._update(cfg, cfg.zims[0], False, lambda t: None)
    server.books = {}                           # the machine starts again
    now = load(cfg.path) if dated else cfg
    report = api.health(cfg=now, fix=True)
    assert report["ok"], report
    assert (cfg.zim_dir / name).read_bytes() == OLD_BYTES
    assert not (cfg.zim_dir / ".infoforge-switch.json").exists()
    if dated:
        assert load(cfg.path).zims[0].file == name
        assert "changed meanwhile" in cfg.path.read_text()


@pytest.mark.parametrize("stop,seen", [
    (PowerCut(), PowerCut), (OSError(28, "No space left on device"), UpdateError)])
def test_an_undo_that_is_cut_off_is_finished(upstream, monkeypatch, tmp_path, stop, seen):
    cfg, server = upstream
    cfg, name = dated_config(cfg, server, tmp_path)
    real, writes = corpus._replace_text, []

    def write(path, text):
        writes.append(1)
        if len(writes) == 2:        # the first is the switch, the second its undo
            raise stop
        real(path, text)
    with monkeypatch.context() as cut:
        cut.setattr(corpus, "_replace_text", write)
        cut.setattr(corpus, "_verify_served", lambda *a: "it has no full-text index")
        with pytest.raises(seen):
            update(cfg)
    assert load(cfg.path).zims[0].file == NEW and not (cfg.zim_dir / NEW).exists()
    server.books = {}
    report = api.health(cfg=load(cfg.path), fix=True)
    assert report["ok"], report
    assert load(cfg.path).zims[0].file == name


# ------------------------------------------------------- the config on the way

def dated_config(cfg, server, tmp_path, entry='  - file: "{0}"\n    name: W\n'):
    old = "wikipedia_en_all_nopic_2026-06.zim"
    (cfg.zim_dir / FILE).rename(cfg.zim_dir / old)
    server.books = {old[:-4]: server.books["wikipedia_en_all_nopic"]}
    path = tmp_path / "c.yaml"
    path.write_text(f"# changed meanwhile\nmodel_id: m\nbase_url: http://h/v1\n"
                    f"zim_dir: {cfg.zim_dir}\nkiwix_port: {server.url.rsplit(':', 1)[1]}\n"
                    f"zims:\n" + entry.format(old))
    return load(path), old


def test_what_was_edited_during_the_download_survives(upstream, tmp_path, monkeypatch):
    cfg, server = upstream
    cfg, _ = dated_config(cfg, server, tmp_path)
    real = corpus.download

    def slow(release, part, notify):
        cfg.path.write_text(cfg.path.read_text() + "max_articles: 9\n")
        real(release, part, notify)
    monkeypatch.setattr(corpus, "download", slow)
    assert update(cfg)["file"] == NEW
    now = load(cfg.path)
    assert now.max_articles == 9 and now.zims[0].file == NEW


def test_only_the_file_of_the_entry_is_renamed(upstream, tmp_path):
    cfg, server = upstream
    cfg, old = dated_config(cfg, server, tmp_path, "  - {{name: {0}, file: {0}}}\n")
    assert update(cfg)["file"] == NEW
    zim = load(cfg.path).zims[0]
    assert (zim.name, zim.file) == (old, NEW)


def test_an_archive_the_catalogue_lacks_does_not_stop_the_others(upstream):
    cfg, _ = upstream
    (cfg.zim_dir / "my_notes.zim").write_bytes(OLD_BYTES)
    both = replace(cfg, zims=(Zim(file="my_notes.zim"), *cfg.zims))
    rows = api.zim_update(cfg=both, notify=lambda t: None)["updated"]
    assert [r["action"] for r in rows] == ["not_listed", "updated"]


def test_somebody_elses_kiwix_is_left_alone(upstream):
    cfg, _ = upstream
    theirs = replace(cfg, kiwix_url="http://127.0.0.1:19999", sources={"kiwix_url": "file"})
    with pytest.raises(UpdateError, match="not run by InfoForge"):
        update(theirs)


def test_a_server_that_still_shows_the_old_archive_is_no_proof(upstream, monkeypatch):
    cfg, server = upstream
    real, seen = kiwix.recreate, []

    def stuck(c):
        seen.append(1)
        return real(c) if len(seen) > 1 else None
    monkeypatch.setattr(kiwix, "recreate", stuck)
    with pytest.raises(UpdateError, match="still answers with the archive"):
        update(cfg)
    assert (cfg.zim_dir / FILE).read_bytes() == OLD_BYTES


def test_half_of_an_outdated_dump_is_cleared_away(upstream):
    cfg, _ = upstream
    stale = cfg.zim_dir / "wikipedia_en_all_nopic_2026-08.zim.part"
    other = cfg.zim_dir / "wikipedia_en_all_maxi_2026-08.zim.part"
    stale.write_bytes(b"x")
    other.write_bytes(b"x")
    update(cfg)
    assert not stale.exists() and other.exists()
