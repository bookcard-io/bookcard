# Copyright (C) 2025 knguyen and others
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

from bookcard.db.sqlite_runtime import (
    _journal_mode_from_row,
    _read_journal_mode,
    configure_sqlite_connection,
    is_network_filesystem,
    sqlite_path_from_url,
)

if TYPE_CHECKING:
    import pytest

NFS_MOUNTINFO = """\
28 1 8:1 / / rw,relatime shared:1 - ext4 /dev/sda1 rw,errors=remount-ro
100 28 0:47 / /media/nas/books rw,relatime shared:50 - nfs4 nas3:/mnt/artemis-nas/books rw
101 28 0:48 / /mnt/smb\\040share rw,relatime shared:51 - cifs //nas/share rw
"""


def test_sqlite_path_from_url_file(tmp_path: Path) -> None:
    db_file = tmp_path / "bookcard.db"
    assert sqlite_path_from_url(f"sqlite:///{db_file}") == db_file


def test_sqlite_path_from_url_memory_and_other_backends() -> None:
    assert sqlite_path_from_url("sqlite:///:memory:") is None
    assert sqlite_path_from_url("sqlite://") is None
    assert (
        sqlite_path_from_url("postgresql+psycopg://admin:admin@localhost/bookcard")
        is None
    )


def test_is_network_filesystem_detects_nfs_mount() -> None:
    assert is_network_filesystem(
        "/media/nas/books/metadata.db",
        mountinfo_text=NFS_MOUNTINFO,
    )
    assert not is_network_filesystem(
        "/home/khoa/.bookcard/bookcard.db",
        mountinfo_text=NFS_MOUNTINFO,
    )


def test_is_network_filesystem_detects_cifs_with_escaped_mount() -> None:
    assert is_network_filesystem(
        "/mnt/smb share/library/metadata.db",
        mountinfo_text=NFS_MOUNTINFO,
    )


def test_is_network_filesystem_without_mountinfo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime._read_mountinfo",
        lambda: None,
    )
    assert not is_network_filesystem("/media/nas/books/metadata.db")


def test_configure_sqlite_connection_uses_wal_on_local_disk(tmp_path: Path) -> None:
    db_file = tmp_path / "local.db"
    conn = sqlite3.connect(db_file)
    try:
        configure_sqlite_connection(conn, db_file)
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()
        assert journal_mode is not None
        assert journal_mode[0].lower() == "wal"
        assert busy_timeout is not None
        assert busy_timeout[0] == 30000
    finally:
        conn.close()


def test_configure_sqlite_connection_uses_delete_on_network_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "network.db"
    conn = sqlite3.connect(db_file)
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime.is_network_filesystem",
        lambda _path: True,
    )
    try:
        configure_sqlite_connection(conn, db_file)
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()
        mmap_size = conn.execute("PRAGMA mmap_size").fetchone()
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()
        assert journal_mode is not None
        assert journal_mode[0].lower() == "delete"
        assert mmap_size is not None
        assert mmap_size[0] == 0
        assert busy_timeout is not None
        assert busy_timeout[0] == 30000
    finally:
        conn.close()


def test_configure_sqlite_connection_warns_when_wal_cannot_be_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_file = tmp_path / "locked.db"
    conn = sqlite3.connect(db_file)
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime.is_network_filesystem",
        lambda _path: True,
    )
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime._set_journal_mode",
        lambda _cursor, _mode: "wal",
    )
    try:
        with caplog.at_level("WARNING"):
            configure_sqlite_connection(conn, db_file)
        assert "journal_mode is still wal" in caplog.text
    finally:
        conn.close()


def test_configure_sqlite_connection_treats_missing_path_as_local() -> None:
    conn = sqlite3.connect(":memory:")
    try:
        configure_sqlite_connection(conn, None)
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()
        assert busy_timeout is not None
        assert busy_timeout[0] == 30000
    finally:
        conn.close()


def test_configure_sqlite_connection_logs_operational_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = sqlite3.connect(":memory:")
    conn.close()
    with caplog.at_level("WARNING"):
        configure_sqlite_connection(conn, None)
    assert "Failed to apply SQLite pragmas" in caplog.text


def test_is_network_filesystem_ignores_malformed_mountinfo() -> None:
    assert not is_network_filesystem(
        "/tmp/metadata.db",
        mountinfo_text="not-a-mount-line\n1 0 0:1 / /tmp rw\n",
    )


def test_is_network_filesystem_treats_nfs_prefix_as_network() -> None:
    mountinfo = "100 28 0:47 / /nfs-library rw,relatime - nfs nas:/export rw\n"
    assert is_network_filesystem(
        "/nfs-library/metadata.db",
        mountinfo_text=mountinfo,
    )


def test_read_mountinfo_missing_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime.MOUNTINFO_PATH",
        tmp_path / "missing-mountinfo",
    )
    assert not is_network_filesystem(tmp_path / "metadata.db")


def test_is_network_filesystem_resolve_oserror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise_oserror(self: Path, strict: bool = False) -> Path:
        raise OSError("resolve failed")

    monkeypatch.setattr(Path, "resolve", _raise_oserror)
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime._read_mountinfo",
        lambda: NFS_MOUNTINFO,
    )
    assert not is_network_filesystem("/home/khoa/.bookcard/bookcard.db")


def test_configure_sqlite_connection_network_pragma_error_reads_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_file = tmp_path / "broken.db"
    conn = sqlite3.connect(db_file)
    monkeypatch.setattr(
        "bookcard.db.sqlite_runtime.is_network_filesystem",
        lambda _path: True,
    )

    def _boom(_cursor: sqlite3.Cursor, _mode: str) -> str:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr("bookcard.db.sqlite_runtime._set_journal_mode", _boom)
    try:
        with caplog.at_level("WARNING"):
            configure_sqlite_connection(conn, db_file)
        assert "Failed to apply SQLite pragmas" in caplog.text
    finally:
        conn.close()


def test_read_journal_mode_returns_empty_on_error() -> None:
    conn = sqlite3.connect(":memory:")
    cursor = conn.cursor()
    conn.close()
    assert _read_journal_mode(cursor) == ""


def test_journal_mode_from_row_handles_missing_row() -> None:
    assert _journal_mode_from_row(None) == ""


def test_parse_mountinfo_rejects_empty_fstype() -> None:
    assert not is_network_filesystem(
        "/tmp/metadata.db",
        mountinfo_text="1 0 0:1 / /tmp rw,relatime shared:1 - \n",
    )


def test_read_mountinfo_oserror(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mountinfo_path = tmp_path / "mountinfo"
    mountinfo_path.write_text("unused", encoding="utf-8")
    monkeypatch.setattr("bookcard.db.sqlite_runtime.MOUNTINFO_PATH", mountinfo_path)

    def _raise_oserror(*_args: object, **_kwargs: object) -> str:
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "read_text", _raise_oserror)
    with caplog.at_level("WARNING"):
        assert not is_network_filesystem(tmp_path / "metadata.db")
    assert "Unable to read" in caplog.text
