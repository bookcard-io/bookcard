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

"""SQLite connection policy for local and network filesystems.

WAL mode memory-maps the ``*-shm`` file. That mapping is unsafe on network
filesystems such as NFS and can terminate the process with ``SIGBUS``.
This module centralizes journal-mode and mmap selection so every SQLite
engine follows the same rule.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import suppress
from pathlib import Path

from sqlalchemy.engine.url import make_url

logger = logging.getLogger(__name__)

MOUNTINFO_PATH = Path("/proc/self/mountinfo")
NETWORK_FILESYSTEMS = frozenset({
    "nfs",
    "nfs4",
    "cifs",
    "smb3",
    "smbfs",
    "fuse.sshfs",
    "9p",
    "ceph",
    "glusterfs",
    "lustre",
    "afs",
})


def sqlite_path_from_url(database_url: str) -> Path | None:
    """Return the filesystem path for a SQLite URL.

    Parameters
    ----------
    database_url : str
        SQLAlchemy database URL.

    Returns
    -------
    Path | None
        Filesystem path, or ``None`` for non-SQLite, empty, or in-memory URLs.
    """
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return None
    database = url.database
    if database is None or database in {"", ":memory:"}:
        return None
    return Path(database)


def is_network_filesystem(
    path: Path | str,
    *,
    mountinfo_text: str | None = None,
) -> bool:
    """Return whether ``path`` resides on a network filesystem.

    Parameters
    ----------
    path : Path | str
        Filesystem path to classify. The path does not need to exist.
    mountinfo_text : str | None
        Optional mountinfo contents. When omitted, ``/proc/self/mountinfo``
        is read.

    Returns
    -------
    bool
        ``True`` if the longest matching mount is a known network filesystem.
    """
    mountinfo = mountinfo_text if mountinfo_text is not None else _read_mountinfo()
    if mountinfo is None:
        return False

    candidate = Path(path).expanduser()
    # Injected mountinfo is compared as POSIX paths so tests stay portable.
    # Live classification resolves the real filesystem path first.
    if mountinfo_text is None:
        try:
            candidate = candidate.resolve()
        except OSError:
            candidate = candidate.absolute()

    match = _longest_mount_match(_posix_path(candidate), mountinfo)
    if match is None:
        return False
    return _is_network_fstype(match[1])


def configure_sqlite_connection(
    dbapi_conn: sqlite3.Connection,
    db_path: Path | str | None,
) -> None:
    """Apply SQLite pragmas appropriate for the database location.

    Local databases use WAL for concurrency. Databases on network
    filesystems use DELETE journal mode and disable mmap.

    Parameters
    ----------
    dbapi_conn : sqlite3.Connection
        Open SQLite connection.
    db_path : Path | str | None
        Database file path. ``None`` is treated as a local/in-memory database.
    """
    path = Path(db_path) if db_path is not None else None
    network = path is not None and is_network_filesystem(path)
    db_label = path if path is not None else ":memory:"

    try:
        cursor = dbapi_conn.cursor()
    except sqlite3.Error:
        logger.warning("Failed to apply SQLite pragmas for %s", db_label)
        return

    journal_mode = ""
    try:
        cursor.execute("PRAGMA busy_timeout=30000")
        if network:
            cursor.execute("PRAGMA mmap_size=0")
            journal_mode = _set_journal_mode(cursor, "DELETE")
        else:
            journal_mode = _set_journal_mode(cursor, "WAL")
    except sqlite3.Error:
        logger.warning("Failed to apply SQLite pragmas for %s", db_label)
        if network:
            journal_mode = _read_journal_mode(cursor)
    finally:
        with suppress(sqlite3.Error):
            cursor.close()

    if network and journal_mode != "delete":
        logger.warning(
            "SQLite database %s is on a network filesystem but journal_mode "
            "is still %s; another process may be holding the database open",
            path,
            journal_mode or "WAL",
        )


def _set_journal_mode(cursor: sqlite3.Cursor, journal_mode: str) -> str:
    """Set SQLite journal mode and return the mode reported by SQLite.

    Parameters
    ----------
    cursor : sqlite3.Cursor
        Open SQLite cursor.
    journal_mode : str
        Desired journal mode, either ``WAL`` or ``DELETE``.

    Returns
    -------
    str
        Journal mode reported by SQLite, lowercased.
    """
    if journal_mode == "DELETE":
        cursor.execute("PRAGMA journal_mode=DELETE")
    else:
        cursor.execute("PRAGMA journal_mode=WAL")
    return _journal_mode_from_row(cursor.fetchone())


def _read_journal_mode(cursor: sqlite3.Cursor) -> str:
    """Read the current SQLite journal mode.

    Parameters
    ----------
    cursor : sqlite3.Cursor
        Open SQLite cursor.

    Returns
    -------
    str
        Journal mode reported by SQLite, or an empty string on failure.
    """
    try:
        cursor.execute("PRAGMA journal_mode")
        return _journal_mode_from_row(cursor.fetchone())
    except sqlite3.Error:
        return ""


def _journal_mode_from_row(row: tuple[object, ...] | None) -> str:
    """Normalize a ``PRAGMA journal_mode`` result row.

    Parameters
    ----------
    row : tuple[object, ...] | None
        SQLite result row.

    Returns
    -------
    str
        Lowercased journal mode, or an empty string.
    """
    if row is None:
        return ""
    return str(row[0]).lower()


def _read_mountinfo() -> str | None:
    """Read Linux mountinfo for the current process.

    Returns
    -------
    str | None
        Mountinfo text, or ``None`` when the file is unavailable.
    """
    try:
        return MOUNTINFO_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        logger.warning(
            "Unable to read %s for SQLite filesystem detection",
            MOUNTINFO_PATH,
        )
        return None


def _unescape_mountinfo(value: str) -> str:
    """Decode octal escapes used in mountinfo paths.

    Parameters
    ----------
    value : str
        Raw mountinfo field.

    Returns
    -------
    str
        Unescaped field value.
    """
    return (
        value
        .replace("\\040", " ")
        .replace("\\011", "\t")
        .replace("\\012", "\n")
        .replace("\\134", "\\")
    )


def _parse_mountinfo_line(line: str) -> tuple[str, str] | None:
    """Parse one mountinfo line into a mount point and filesystem type.

    Parameters
    ----------
    line : str
        Single line from ``/proc/self/mountinfo``.

    Returns
    -------
    tuple[str, str] | None
        ``(mount_point, fstype)``, or ``None`` if the line is malformed.
    """
    if " - " not in line:
        return None
    pre, post = line.split(" - ", 1)
    pre_fields = pre.split()
    post_fields = post.split()
    if len(pre_fields) < 5 or not post_fields:
        return None
    mount_point = _posix_path(_unescape_mountinfo(pre_fields[4]))
    return mount_point, post_fields[0]


def _longest_mount_match(path: str, mountinfo: str) -> tuple[str, str] | None:
    """Find the mount whose mount point is the longest prefix of ``path``.

    Parameters
    ----------
    path : str
        POSIX filesystem path.
    mountinfo : str
        Contents of mountinfo.

    Returns
    -------
    tuple[str, str] | None
        Best matching ``(mount_point, fstype)``, if any.
    """
    best: tuple[str, str] | None = None
    best_len = -1
    for line in mountinfo.splitlines():
        parsed = _parse_mountinfo_line(line)
        if parsed is None:
            continue
        mount_point, fstype = parsed
        if not _path_is_on_mount(path, mount_point):
            continue
        mount_len = len(mount_point)
        if mount_len > best_len:
            best = (mount_point, fstype)
            best_len = mount_len
    return best


def _path_is_on_mount(path: str, mount_point: str) -> bool:
    """Return whether ``path`` is the mount point or a descendant of it.

    Parameters
    ----------
    path : str
        POSIX filesystem path.
    mount_point : str
        Candidate POSIX mount point.

    Returns
    -------
    bool
        ``True`` if ``path`` belongs to ``mount_point``.
    """
    if path == mount_point:
        return True
    prefix = mount_point if mount_point.endswith("/") else f"{mount_point}/"
    return path.startswith(prefix)


def _posix_path(path: Path | str) -> str:
    """Normalize a path to a POSIX string for mount matching.

    Parameters
    ----------
    path : Path | str
        Filesystem path.

    Returns
    -------
    str
        POSIX path without a trailing slash, except for root.
    """
    text = Path(path).as_posix().replace("\\", "/")
    if text != "/" and text.endswith("/"):
        return text.rstrip("/")
    return text


def _is_network_fstype(fstype: str) -> bool:
    """Return whether a mount filesystem type is network-backed.

    Parameters
    ----------
    fstype : str
        Filesystem type from mountinfo.

    Returns
    -------
    bool
        ``True`` for NFS, SMB, and other listed network filesystems.
    """
    normalized = fstype.lower()
    if normalized in NETWORK_FILESYSTEMS:
        return True
    return normalized.startswith("nfs")
