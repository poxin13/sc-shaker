from __future__ import annotations

from shaker.home import data_dir, install_home, install_kind, migrate_legacy


def test_home_honours_env(home):
    assert install_home() == home
    assert data_dir() == home / "data"
    assert (home / "data").is_dir()


def test_install_kind(tmp_path):
    inst = tmp_path / "inst"
    code = inst / "app" / "0.2.0"
    code.mkdir(parents=True)
    (inst / "launch.pyw").write_text("")
    assert install_kind(code) == "installer"

    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert install_kind(repo) == "git"

    plain = tmp_path / "plain"
    plain.mkdir()
    assert install_kind(plain) == "folder"


def test_migrate_moves_old_files(tmp_path):
    code, data = tmp_path / "code", tmp_path / "data"
    (code / "certs").mkdir(parents=True)
    (code / "captures").mkdir()
    data.mkdir()
    (code / "shaker.json").write_text("{}")
    (code / "certs" / "livemotion.crt").write_bytes(b"\x00crt\xff")
    (code / "certs" / "livemotion.key").write_bytes(b"\x01key\xfe")
    (code / "captures" / "a.jsonl").write_text("{}\n")
    (code / "shaker.log").write_text("hi")

    moved = migrate_legacy(code, data)

    assert sorted(moved) == ["captures", "certs", "shaker.json", "shaker.log"]
    assert (data / "certs" / "livemotion.crt").read_bytes() == b"\x00crt\xff"
    assert (data / "certs" / "livemotion.key").read_bytes() == b"\x01key\xfe"
    assert (data / "captures" / "a.jsonl").exists()
    assert (data / "shaker.json").exists() and (data / "shaker.log").exists()
    for name in moved:
        assert not (code / name).exists()


def test_migrate_says_what_was_copied_across_drives(tmp_path, monkeypatch):
    from shaker import home as home_mod

    code, data = tmp_path / "code", tmp_path / "data"
    (code / "certs").mkdir(parents=True)
    data.mkdir()
    (code / "shaker.json").write_text("{}")
    (code / "certs" / "livemotion.crt").write_bytes(b"crt")
    copied: list[str] = []
    assert sorted(migrate_legacy(code, data, copied=copied)) == ["certs", "shaker.json"]
    assert copied == []                          # same drive: renamed

    code2, data2 = tmp_path / "code2", tmp_path / "data2"
    code2.mkdir()
    data2.mkdir()
    (code2 / "shaker.log").write_text("log")
    monkeypatch.setattr(home_mod, "_same_drive", lambda a, b: False)
    assert migrate_legacy(code2, data2, copied=copied) == ["shaker.log"]
    assert copied == ["shaker.log"]


def test_migrate_skips_when_data_has_settings(tmp_path):
    code, data = tmp_path / "code", tmp_path / "data"
    code.mkdir()
    data.mkdir()
    (data / "shaker.json").write_text("{}")
    (code / "shaker.json").write_text('{"old": 1}')
    assert migrate_legacy(code, data) == []
    assert (code / "shaker.json").read_text() == '{"old": 1}'


def test_migrate_nothing_to_move(tmp_path):
    code, data = tmp_path / "code", tmp_path / "data"
    code.mkdir()
    data.mkdir()
    assert migrate_legacy(code, data) == []


def test_migrate_survives_failed_move(tmp_path, monkeypatch):
    import shutil

    code, data = tmp_path / "code", tmp_path / "data"
    code.mkdir()
    data.mkdir()
    (code / "shaker.json").write_text("{}")
    (code / "shaker.log").write_text("held open")
    real_move = shutil.move

    def flaky(src, dst, *a, **kw):
        if str(src).endswith("shaker.log"):
            open(dst, "w").close()          # a partial copy, then the failure
            raise PermissionError("in use")
        return real_move(src, dst, *a, **kw)

    monkeypatch.setattr(shutil, "move", flaky)
    failed: list[str] = []
    moved = migrate_legacy(code, data, failed)

    assert moved == ["shaker.json"]
    assert len(failed) == 1 and failed[0].startswith("shaker.log: ")
    assert (code / "shaker.log").read_text() == "held open"
    assert not (data / "shaker.log").exists()       # partial copy removed


def test_migrate_directory_keeps_every_file_when_one_is_locked(tmp_path, monkeypatch):
    import os
    from pathlib import Path

    code, data = tmp_path / "code", tmp_path / "data"
    (code / "captures").mkdir(parents=True)
    data.mkdir()
    (code / "captures" / "free.jsonl").write_text("free")
    (code / "captures" / "locked.jsonl").write_text("locked")

    def no_rename(*a, **kw):                 # as across drives: force the copy path
        raise OSError("cross-device")

    real_unlink = Path.unlink

    def unlink(self, *a, **kw):
        if self.name == "locked.jsonl":
            raise PermissionError("in use")
        return real_unlink(self, *a, **kw)

    monkeypatch.setattr(os, "replace", no_rename)
    monkeypatch.setattr(Path, "unlink", unlink)
    failed: list[str] = []
    moved = migrate_legacy(code, data, failed)

    assert moved == []
    assert (data / "captures" / "free.jsonl").read_text() == "free"
    assert (data / "captures" / "locked.jsonl").read_text() == "locked"
    assert not (code / "captures" / "free.jsonl").exists()
    assert (code / "captures" / "locked.jsonl").exists()
    assert len(failed) == 1 and "locked.jsonl" in failed[0]
