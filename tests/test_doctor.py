"""doctor: every row, with fakes for kiwix and the LLM endpoints."""

from __future__ import annotations

import dataclasses
import os

import pytest
import requests
from conftest import FakeResponse

from infoforge import corpus, doctor, kiwix
from infoforge.config import Config, Endpoint

CONFIG = """
model_id: test-model
base_url: http://127.0.0.1:11234/v1
zim_dir: {zim_dir}
zims:
  - file: wikipedia_en_x.zim
"""


CFG = Config(model_id="m", base_url="http://h/v1")


class Net:
    """requests.Session stand-in: routes by URL suffix."""

    def __init__(self, models=None, llm_error=None, status=200):
        self.models = models if models is not None else ["test-model"]
        self.llm_error = llm_error
        self.status = status
        self.calls = []

    def get(self, url, headers=None, timeout=None, params=None):
        self.calls.append((url, headers))
        if url.endswith("/models"):
            if self.llm_error:
                raise self.llm_error
            if self.status >= 400:
                return FakeResponse(self.status)
            return FakeResponse(200, json_data={"data": [{"id": m} for m in self.models]})
        return FakeResponse(200)


@pytest.fixture
def config_path(tmp_path):
    zim_dir = tmp_path / "zims"
    zim_dir.mkdir()
    (zim_dir / "wikipedia_en_x.zim").write_bytes(b"x")
    path = tmp_path / "c.yaml"
    path.write_text(CONFIG.format(zim_dir=zim_dir.as_posix()), encoding="utf-8")
    return path


@pytest.fixture
def healthy(monkeypatch):
    monkeypatch.setattr(kiwix, "podman_available", lambda: True)
    monkeypatch.setattr(kiwix, "container_state", lambda name=kiwix.CONTAINER_NAME: "running")
    monkeypatch.setattr(kiwix, "_serving_files",
                        lambda name=kiwix.CONTAINER_NAME: ["wikipedia_en_x.zim"])
    monkeypatch.setattr(kiwix, "is_up", lambda cfg, session=None, timeout=5: True)
    monkeypatch.setattr(kiwix, "books", lambda cfg, session=None: [
        kiwix.Book("wikipedia_en_x", date="2026-06-17", articles=1234)])
    monkeypatch.setattr(corpus, "probe", lambda *a, **k: "")
    monkeypatch.setattr(corpus, "check_file", lambda path: "")
    monkeypatch.setattr(kiwix, "search", lambda *a, **k: [object(), object()])


def rows(report):
    return {c.name: c for c in report.checks}


def test_everything_healthy(config_path, healthy):
    report = doctor.run(str(config_path), session=Net())
    assert report.ok
    r = rows(report)
    assert r["container"].detail == "infoforge-kiwix: running, serving wikipedia_en_x.zim"
    assert "finds them" in r["search"].detail
    assert "1,234 articles, made 2026-06-17" in r["archive"].detail
    assert "model listed" in r["llm primary"].detail
    assert "all checks passed" in report.render()
    assert report.to_dict()["ok"] is True and "error" not in report.to_dict()


def test_a_damaged_unserved_or_old_archive_shows(config_path, healthy, monkeypatch):
    monkeypatch.setattr(corpus, "check_file", lambda path: "is incomplete")
    monkeypatch.setattr(kiwix, "books", lambda cfg, session=None: [
        kiwix.Book("wikipedia_en_x", date="2020-01-01", articles=5)])
    r = rows(doctor.run(str(config_path), session=Net()))
    assert not r["zims"].ok and "is incomplete" in r["zims"].detail
    assert r["archive"].ok and "WARNING" in r["archive"].detail
    monkeypatch.setattr(kiwix, "books", lambda cfg, session=None: [kiwix.Book("other")])
    r = rows(doctor.run(str(config_path), session=Net()))
    assert not r["archive"].ok and "is not serving" in r["archive"].detail


def test_failing_report_carries_the_doctor_failed_error(config_path, healthy):
    report = doctor.run(str(config_path), session=Net(llm_error=requests.ConnectionError("x")))
    assert not report.ok
    out = report.to_dict()
    assert out["error"]["code"] == "doctor_failed"
    assert "[FAIL] llm primary" in report.render()
    assert "problems found" in doctor.render(out)


def test_llm_http_error_and_unlisted_model(config_path, healthy):
    failed = rows(doctor.run(str(config_path), session=Net(status=500)))["llm primary"]
    assert "HTTP 500" in failed.detail
    # one model listed: a single-model server (llama-server) may ignore the
    # name, so this is a warning -- and the table must SHOW it as one
    report = doctor.run(str(config_path), session=Net(models=["other"]))
    unlisted = rows(report)["llm primary"]
    assert unlisted.ok
    assert "WARNING: model_id not in /models list" in unlisted.detail
    text = report.render()
    assert "[WARN] llm primary" in text and "[PASS] llm primary" not in text
    assert "1 warning" in text


def test_model_missing_from_a_multi_model_server_fails(config_path, healthy):
    # A server that lists several models (StudioForge, LM Studio, vLLM, a
    # router) rejects an id it does not list: every `ask` would fail, so the
    # doctor must not say "all checks passed" (2026-12-16: the rig's copy of
    # the configured model was deleted and doctor still passed).
    report = doctor.run(str(config_path), session=Net(models=["a", "b"]))
    row = rows(report)["llm primary"]
    assert not row.ok
    assert "not served" in row.detail and "test-model" in row.detail
    assert not report.ok
    assert "problems found" in report.render()


def test_llm_probe_sends_the_bearer_token_only_when_configured():
    session = Net()
    doctor._check_llm(doctor.Report(), CFG, "x", Endpoint("m", "http://h/v1", "sk-1"), 5, session)
    assert session.calls[-1][1] == {"Authorization": "Bearer sk-1"}
    doctor._check_llm(doctor.Report(), CFG, "x", Endpoint("m", "http://h/v1"), 5, session)
    assert session.calls[-1][1] == {}


def test_llm_non_json_models_body_is_fine():
    class Odd:
        def get(self, *a, **k):
            return FakeResponse(200)  # .json() raises ValueError
    report = doctor.Report()
    doctor._check_llm(report, CFG, "x", Endpoint("m", "http://h/v1"), 5, Odd())
    assert report.ok and "model listed" not in report.checks[0].detail


def test_fallbacks_are_probed_too(config_path, healthy, tmp_path):
    path = tmp_path / "fb.yaml"
    path.write_text(config_path.read_text(encoding="utf-8") +
                    "fallbacks:\n  - model_id: f1\n    base_url: http://127.0.0.1:11235/v1\n",
                    encoding="utf-8")
    report = doctor.run(str(path), session=Net(models=["test-model", "f1"]))
    assert "llm fallback 1" in rows(report)


def test_missing_zim_dir_and_missing_zims(tmp_path, healthy):
    path = tmp_path / "c.yaml"
    path.write_text(CONFIG.format(zim_dir=(tmp_path / "nope").as_posix()), encoding="utf-8")
    r = rows(doctor.run(str(path), session=Net()))
    assert not r["zim_dir"].ok and "does not exist" in r["zim_dir"].detail
    assert not r["zims"].ok and "missing on disk" in r["zims"].detail


def test_no_enabled_zims_skips_the_search_probe(tmp_path, healthy):
    path = tmp_path / "c.yaml"
    path.write_text("model_id: m\nbase_url: http://127.0.0.1:11234/v1\n"
                    f"zim_dir: {tmp_path.as_posix()}\n", encoding="utf-8")
    r = rows(doctor.run(str(path), session=Net()))
    assert not r["zims"].ok and "no enabled entries" in r["zims"].detail
    assert "search" not in r


def test_kiwix_down_and_no_hits(config_path, healthy, monkeypatch):
    monkeypatch.setattr(kiwix, "is_up", lambda cfg, session=None, timeout=5: False)
    monkeypatch.setattr(corpus, "probe", lambda *a, **k: "no answer")
    r = rows(doctor.run(str(config_path), session=Net()))
    assert not r["kiwix http"].ok and not r["search"].ok


def test_container_not_running_and_podman_errors(config_path, healthy, monkeypatch):
    monkeypatch.setattr(kiwix, "container_state", lambda name=kiwix.CONTAINER_NAME: "exited")
    r = rows(doctor.run(str(config_path), session=Net()))
    assert not r["container"].ok and "exited" in r["container"].detail

    def boom(name=kiwix.CONTAINER_NAME):
        raise kiwix.KiwixError("podman exploded\nsecond line")
    monkeypatch.setattr(kiwix, "container_state", boom)
    r = rows(doctor.run(str(config_path), session=Net()))
    assert not r["container"].ok and r["container"].detail == "podman exploded"


def test_bring_your_own_kiwix_passes_without_podman(config_path, healthy, monkeypatch):
    monkeypatch.setattr(kiwix, "podman_available", lambda: False)
    monkeypatch.setattr(kiwix, "container_state",
                        lambda name=kiwix.CONTAINER_NAME: pytest.fail("no podman call"))
    report = doctor.run(str(config_path), session=Net())
    assert report.ok
    assert "podman not installed: skipped" in rows(report)["container"].detail


def test_non_loopback_bind_gets_an_exposure_warning(tmp_path, healthy):
    path = tmp_path / "c.yaml"
    path.write_text(CONFIG.format(zim_dir=tmp_path.as_posix()) + 'kiwix_bind: "0.0.0.0"\n',
                    encoding="utf-8")
    r = rows(doctor.run(str(path), session=Net()))
    assert r["kiwix exposure"].ok  # a warning, not a failure
    assert "no authentication" in r["kiwix exposure"].detail


def test_loopback_bind_has_no_exposure_row(config_path, healthy):
    assert "kiwix exposure" not in rows(doctor.run(str(config_path), session=Net()))


def test_env_only_config_is_reported(monkeypatch, healthy, tmp_path):
    monkeypatch.setenv("INFOFORGE_MODEL_ID", "m")
    monkeypatch.setenv("INFOFORGE_BASE_URL", "http://127.0.0.1:11234/v1")
    monkeypatch.setenv("INFOFORGE_ZIM_DIR", str(tmp_path))
    report = doctor.run(str(tmp_path / "absent.yaml"), session=Net())
    assert "environment" in rows(report)["config"].detail


def test_missing_config_is_a_report_not_a_traceback(tmp_path):
    report = doctor.run(str(tmp_path / "absent.yaml"))
    assert [c.name for c in report.checks] == ["config"]
    assert "config.example.yaml" in report.checks[0].detail


# ---- config file permissions (an api_key in a readable file is a finding)

def _cfg_with_key(path, key="sk-1"):
    return Config(model_id="m", base_url="http://h/v1", api_key=key, path=path)


def _keyed_file(tmp_path, text="model_id: m\nbase_url: http://h/v1\napi_key: sk-1\n"):
    path = tmp_path / "c.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loose_permissions_on_a_config_with_a_key_fail(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path)
    monkeypatch.setattr(doctor, "_IS_POSIX", True)
    monkeypatch.setattr(doctor, "_file_mode", lambda p: 0o644)
    monkeypatch.setattr(doctor, "_mount_ignores_modes", lambda p: False)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path))
    assert not report.ok and "chmod 600" in report.checks[0].detail


def test_tight_permissions_pass(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path)
    monkeypatch.setattr(doctor, "_IS_POSIX", True)
    monkeypatch.setattr(doctor, "_file_mode", lambda p: 0o600)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path))
    assert report.ok and "mode 600" in report.checks[0].detail


def test_permission_check_is_skipped_without_a_key_or_off_posix(tmp_path, monkeypatch):
    path = tmp_path / "c.yaml"
    monkeypatch.setattr(doctor, "_IS_POSIX", True)
    monkeypatch.setattr(doctor, "_file_mode", lambda p: 0o644)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path, key=""))
    doctor._check_config_permissions(report, _cfg_with_key(None))
    monkeypatch.setattr(doctor, "_IS_POSIX", False)
    doctor._check_config_permissions(report, _cfg_with_key(path))
    assert report.checks == []


def test_permission_check_tolerates_a_vanished_file(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "_IS_POSIX", True)

    def gone(p):
        raise FileNotFoundError
    monkeypatch.setattr(doctor, "_file_mode", gone)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(_keyed_file(tmp_path)))
    doctor._check_config_permissions(report, _cfg_with_key(tmp_path / "missing.yaml"))
    assert report.checks == []


def test_file_mode_reads_the_real_mode(tmp_path):
    path = tmp_path / "f"
    path.write_text("x", encoding="utf-8")
    assert 0 <= doctor._file_mode(path) <= 0o777


# ---- the key is in the environment, or the mount cannot carry modes (Windows bind mount)

posix_only = pytest.mark.skipif(os.name != "posix", reason="needs real POSIX modes")


def _posix_777(monkeypatch):
    monkeypatch.setattr(doctor, "_IS_POSIX", True)
    monkeypatch.setattr(doctor, "_file_mode", lambda p: 0o777)


def _fs(monkeypatch, mount, probe):
    """Pretend the config sits on ``mount`` and a chmod probe answers ``probe``."""
    monkeypatch.setattr(doctor, "_mount_for", lambda p: mount)
    monkeypatch.setattr(doctor, "_chmod_probe", lambda p: probe)


def test_env_supplied_key_with_a_keyless_file_passes_whatever_the_mode(tmp_path, monkeypatch):
    # The Windows-bind-mount case: mode 777, but the file holds no secret.
    path = _keyed_file(tmp_path, 'model_id: m\nbase_url: http://h/v1\napi_key: ""\n')
    _posix_777(monkeypatch)
    monkeypatch.setattr(doctor, "_mount_ignores_modes",
                        lambda p: pytest.fail("a keyless file needs no mount probe"))
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path, key="from-env"))
    row = report.checks[0]
    assert report.ok and row.name == "config perms"
    assert "no secret" in row.detail and "environment" in row.detail
    assert "[PASS] config perms" in report.render()


def test_file_without_the_api_key_field_at_all_also_passes(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path, "model_id: m\nbase_url: http://h/v1\n")
    _posix_777(monkeypatch)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path, key="from-env"))
    assert report.ok and "no secret" in report.checks[0].detail


def test_no_key_anywhere_and_none_in_the_file_adds_no_row(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path, "model_id: m\nbase_url: http://h/v1\n")
    _posix_777(monkeypatch)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path, key=""))
    assert report.checks == []


def test_secret_on_a_mount_without_posix_modes_is_a_warning_not_a_failure(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path)
    _posix_777(monkeypatch)
    _fs(monkeypatch, ("/", "fuse.grpcfuse"), None)     # read-only mount: probe cannot run
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path))
    row = report.checks[0]
    assert report.ok
    assert row.detail.startswith("WARNING") and "move the key to the environment" in row.detail
    assert "[WARN] config perms" in report.render()


def test_secret_on_a_normal_filesystem_still_fails(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path)
    _posix_777(monkeypatch)
    _fs(monkeypatch, ("/", "ext4"), True)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path))
    assert not report.ok and "chmod 600" in report.checks[0].detail
    assert "[FAIL] config perms" in report.render()


def test_inconclusive_probe_on_a_normal_filesystem_still_fails(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path)
    _posix_777(monkeypatch)
    _fs(monkeypatch, ("/", "ext4"), None)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path))
    assert not report.ok


def test_a_fallback_key_in_the_file_counts_as_a_secret(tmp_path, monkeypatch):
    path = _keyed_file(tmp_path, "model_id: m\nbase_url: http://h/v1\nfallbacks:\n"
                                 "  - {model_id: f, base_url: http://f/v1, api_key: sk-2}\n")
    _posix_777(monkeypatch)
    _fs(monkeypatch, ("/", "ext4"), True)
    report = doctor.Report()
    cfg = dataclasses.replace(_cfg_with_key(path, key=""),
                              fallbacks=(Endpoint("f", "http://f/v1", "sk-2"),))
    doctor._check_config_permissions(report, cfg)
    assert not report.ok


def test_a_file_secret_is_checked_even_when_the_environment_replaced_every_key(
        tmp_path, monkeypatch):
    # INFOFORGE_FALLBACKS can replace the file's fallbacks, leaving the config
    # object keyless; the key still sits in the file and must not go unchecked.
    path = _keyed_file(tmp_path)
    _posix_777(monkeypatch)
    _fs(monkeypatch, ("/", "ext4"), True)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(path, key=""))
    assert not report.ok


def test_unparsable_file_gives_no_perms_row(tmp_path, monkeypatch):
    _posix_777(monkeypatch)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(_keyed_file(tmp_path, "a: [")))
    assert report.checks == []


def test_file_holds_secret_shapes(tmp_path):
    assert doctor._file_holds_secret(_keyed_file(tmp_path, "- just\n- a list\n")) is False
    assert doctor._file_holds_secret(_keyed_file(tmp_path, "fallbacks: nope\n")) is False
    assert doctor._file_holds_secret(_keyed_file(tmp_path, "api_key: '  '\n")) is False
    assert doctor._file_holds_secret(_keyed_file(tmp_path, "api_key: sk\n")) is True


@posix_only
def test_a_symlinked_config_is_judged_by_the_real_file(tmp_path, monkeypatch):
    real = tmp_path / "real.yaml"
    real.write_text("model_id: m\nbase_url: http://h/v1\napi_key: sk-1\n", encoding="utf-8")
    real.chmod(0o644)
    link = tmp_path / "link.yaml"
    link.symlink_to(real)
    monkeypatch.setattr(doctor, "_IS_POSIX", True)
    seen = []
    monkeypatch.setattr(doctor, "_mount_ignores_modes", lambda p: seen.append(p) or False)
    report = doctor.Report()
    doctor._check_config_permissions(report, _cfg_with_key(link))
    assert seen == [real.resolve()]
    assert not report.ok and str(link) in report.checks[0].detail


def test_mount_for_picks_the_longest_containing_mount(tmp_path):
    mounts = tmp_path / "mounts"
    lines = ["overlay / overlay rw 0 0",
             "hostfs /config ext4 rw 0 0",
             "grpcfuse /config/config.yaml fuse.grpcfuse ro 0 0",
             "tmpfs /config2 tmpfs rw 0 0",
             "9p /my" + chr(92) + "040data 9p rw 0 0",   # /proc/mounts escapes a space as \040
             "garbage"]
    mounts.write_text("\n".join(lines) + "\n", encoding="utf-8")
    f = str(mounts)
    assert doctor._mount_for("/config/config.yaml", f) == ("/config/config.yaml", "fuse.grpcfuse")
    assert doctor._mount_for("/config/other.yaml", f) == ("/config", "ext4")
    assert doctor._mount_for("/config2/x", f) == ("/config2", "tmpfs")  # /config is no prefix
    assert doctor._mount_for("/etc/x", f) == ("/", "overlay")
    assert doctor._mount_for("/my data/x", f) == ("/my data", "9p")
    assert doctor._mount_for("/x", str(tmp_path / "missing")) is None


def test_mount_for_survives_a_non_utf8_mount_point(tmp_path):
    mounts = tmp_path / "mounts"
    mounts.write_bytes(b"overlay / overlay rw 0 0\nodd /mnt/caf\xe9 ext4 rw 0 0\n")
    assert doctor._mount_for("/etc/x", str(mounts)) == ("/", "overlay")


def test_chmod_probe_is_inconclusive_when_it_cannot_run(tmp_path):
    assert doctor._chmod_probe(tmp_path / "no-such-dir" / "c.yaml") is None


@posix_only
def test_chmod_probe_is_inconclusive_in_a_read_only_directory(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root can write anywhere")
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        assert doctor._chmod_probe(ro / "c.yaml") is None
    finally:
        ro.chmod(0o700)


@posix_only
def test_chmod_probe_sees_a_real_filesystem_honour_chmod(tmp_path):
    assert doctor._chmod_probe(tmp_path / "c.yaml") is True


def test_chmod_probe_detects_a_chmod_that_does_not_stick(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor.os, "chmod", lambda *a, **k: None)
    monkeypatch.setattr(doctor.os, "stat",
                        lambda p, *a, **k: type("S", (), {"st_mode": 0o100777})())
    assert doctor._chmod_probe(tmp_path / "c.yaml") is False


def test_a_file_that_is_its_own_mount_is_judged_by_its_type_alone(monkeypatch):
    # Single-file bind mount: the directory's filesystem says nothing about it.
    path = "/config/config.yaml"
    monkeypatch.setattr(doctor, "_chmod_probe",
                        lambda p: pytest.fail("the directory's filesystem is not the file's"))
    monkeypatch.setattr(doctor, "_mount_for", lambda p: (path, "9p"))
    assert doctor._mount_ignores_modes(path) is True
    monkeypatch.setattr(doctor, "_mount_for", lambda p: (path, "ext4"))
    assert doctor._mount_ignores_modes(path) is False


def test_a_conclusive_probe_beats_the_type_list_and_the_list_covers_a_silent_probe(monkeypatch):
    monkeypatch.setattr(doctor, "_mount_for", lambda p: ("/config", "9p"))
    monkeypatch.setattr(doctor, "_chmod_probe", lambda p: True)    # drvfs with metadata
    assert doctor._mount_ignores_modes("/config/c.yaml") is False
    monkeypatch.setattr(doctor, "_chmod_probe", lambda p: False)
    assert doctor._mount_ignores_modes("/config/c.yaml") is True
    monkeypatch.setattr(doctor, "_chmod_probe", lambda p: None)
    assert doctor._mount_ignores_modes("/config/c.yaml") is True
    monkeypatch.setattr(doctor, "_mount_for", lambda p: ("/config", "ext4"))
    assert doctor._mount_ignores_modes("/config/c.yaml") is False
    monkeypatch.setattr(doctor, "_mount_for", lambda p: None)
    assert doctor._mount_ignores_modes("/config/c.yaml") is False


def test_doctor_rows_never_show_url_credentials(config_path, healthy, monkeypatch):
    real = doctor.load_config

    def with_creds(path):
        cfg = real(path)
        return dataclasses.replace(cfg, base_url="http://u:s3cretpw@127.0.0.1:11234/v1")

    monkeypatch.setattr(doctor, "load_config", with_creds)
    for net in (Net(), Net(status=500),
                Net(llm_error=requests.exceptions.ConnectionError(
                    "boom http://u:s3cretpw@127.0.0.1:11234/v1/models"))):
        report = doctor.run(str(config_path), session=net)
        text = " ".join(c.detail for c in report.checks)
        assert "s3cretpw" not in text
        assert "***@127.0.0.1" in text


@pytest.mark.parametrize("extra,said", [
    ("", None),
    ("web_hosts: [library.example.org]", "web_users is not"),
    ("web_hosts: [library.example.org]\nweb_users: [avery@example.com]", None),
    ("web_bind: 0.0.0.0", "no sign-in")])
def test_a_page_that_others_can_reach_is_pointed_out(config_path, healthy, extra, said):
    config_path.write_text(config_path.read_text() + extra + "\n")
    row = rows(doctor.run(str(config_path), session=Net())).get("reader page")
    assert said in row.detail if said else row is None
