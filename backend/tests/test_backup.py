"""Phase 11: backup and restore (D-138). Uses a real SQLite file so the database part runs too."""

import sqlite3

import pytest

from apps.core import backup


@pytest.fixture
def fake_site(tmp_path, monkeypatch, settings):
    """A small SQLite database file and a private-files folder, standing in for the live ones."""
    db = tmp_path / "live.sqlite3"
    con = sqlite3.connect(db)
    con.execute("create table cases (title text)")
    con.execute("insert into cases values ('Patil vs. Joshi (synthetic)')")
    con.commit()
    con.close()
    media = tmp_path / "private"
    (media / "documents").mkdir(parents=True)
    (media / "documents" / "a.pdf").write_bytes(b"%PDF-1.4 synthetic")
    monkeypatch.setattr(backup, "_db", lambda: {"NAME": str(db)})
    monkeypatch.setattr(backup, "_migrations", lambda: {"cases": "0001_initial"})
    settings.APP_VERSION = "test"
    return {"db": db, "media": media, "dir": tmp_path / "backups"}


def _rows(db):
    con = sqlite3.connect(db)
    rows = con.execute("select title from cases").fetchall()
    con.close()
    return rows


@pytest.mark.parametrize("encrypted", [False, True])
def test_backup_and_restore_round_trip(fake_site, monkeypatch, encrypted):
    if encrypted:
        monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", backup.new_key())
    else:
        monkeypatch.delenv("BACKUP_ENCRYPTION_KEY", raising=False)
    folder = backup.create(fake_site["dir"], media_root=fake_site["media"])
    m = backup.verify(folder)
    assert m["encrypted"] is encrypted
    names = set(m["files"])
    assert names == (
        {"database.sqlite3.enc", "files.tar.gz.enc"} if encrypted else {"database.sqlite3", "files.tar.gz"}
    )
    if encrypted:  # nothing readable inside
        assert b"Patil" not in (folder / "database.sqlite3.enc").read_bytes()

    # damage the live site, then restore
    con = sqlite3.connect(fake_site["db"])
    con.execute("delete from cases")
    con.commit()
    con.close()
    (fake_site["media"] / "documents" / "a.pdf").unlink()
    (fake_site["media"] / "stray.txt").write_text("new")
    backup.restore(folder, media_root=fake_site["media"])
    assert _rows(fake_site["db"]) == [("Patil vs. Joshi (synthetic)",)]
    assert (fake_site["media"] / "documents" / "a.pdf").read_bytes() == b"%PDF-1.4 synthetic"
    assert not (fake_site["media"] / "stray.txt").exists()


def test_tampered_or_wrong_key_backups_are_refused(fake_site, monkeypatch):
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", backup.new_key())
    folder = backup.create(fake_site["dir"], media_root=fake_site["media"])
    enc = folder / "database.sqlite3.enc"
    data = bytearray(enc.read_bytes())
    data[-5] ^= 0xFF
    enc.write_bytes(bytes(data))
    with pytest.raises(backup.BackupError, match="checksum"):
        backup.verify(folder)

    folder2 = backup.create(fake_site["dir"] / "second", media_root=fake_site["media"])
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", backup.new_key())  # a different key
    with pytest.raises(backup.BackupError, match="key is wrong"):
        backup.restore(folder2, media_root=fake_site["media"])
    assert _rows(fake_site["db"]) == [("Patil vs. Joshi (synthetic)",)]  # nothing was replaced


def test_cut_encrypted_file_is_refused(tmp_path):
    key = backup.base64.b64decode(backup.new_key())
    src = tmp_path / "plain"
    src.write_bytes(b"x" * (backup.CHUNK * 2 + 10))
    enc = tmp_path / "plain.enc"
    backup.encrypt_file(src, enc, key)
    out = tmp_path / "out"
    backup.decrypt_file(enc, out, key)
    assert out.read_bytes() == src.read_bytes()
    raw = enc.read_bytes()
    first_chunk_end = len(backup.MAGIC) + 5 + 12 + backup.CHUNK + 16
    (tmp_path / "cut.enc").write_bytes(raw[:first_chunk_end])
    with pytest.raises(backup.BackupError, match="cut short"):
        backup.decrypt_file(tmp_path / "cut.enc", tmp_path / "o2", key)


def test_prune_keeps_the_newest(tmp_path):
    for name in ("backup-20270101-000000", "backup-20270102-000000", "backup-20270103-000000"):
        (tmp_path / name).mkdir()
    removed = backup.prune(tmp_path, keep=2)
    assert [p.name for p in removed] == ["backup-20270101-000000"]


def test_restore_command_needs_yes(db):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="--yes"):
        call_command("restore", "nowhere")
