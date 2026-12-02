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

"""Encoding and decoding of typed identifiers in OPF metadata.

OPF 2.0 types identifiers with the ``opf:scheme`` attribute, while EPUB 3
removed that attribute. For EPUB 3 the type is carried in the value itself,
following Calibre's convention (``urn:isbn:...``, ``amazon:B0...``).
"""

from __future__ import annotations

import re

ISBN_TYPES = frozenset({"isbn", "isbn10", "isbn13"})

_PREFIXED_VALUE = re.compile(r"^(?:urn:)?([a-z][a-z0-9_-]*):(?!//)(.+)$", re.IGNORECASE)
_UUID_VALUE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def opf2_scheme(id_type: str) -> str:
    """Return the OPF 2.0 ``opf:scheme`` value for an identifier type.

    Parameters
    ----------
    id_type : str
        Identifier type, e.g. ``isbn`` or ``amazon``.

    Returns
    -------
    str
        Upper-cased scheme, with all ISBN variants mapped to ``ISBN``.
    """
    normalized = id_type.lower()
    return "ISBN" if normalized in ISBN_TYPES else normalized.upper()


def epub3_value(id_type: str, value: str) -> str:
    """Return an EPUB 3 identifier value with its type encoded as a prefix.

    Parameters
    ----------
    id_type : str
        Identifier type, e.g. ``isbn`` or ``amazon``.
    value : str
        Raw identifier value.

    Returns
    -------
    str
        ``urn:isbn:<value>`` for ISBNs, ``<type>:<value>`` otherwise.
    """
    normalized = id_type.lower()
    if normalized in ISBN_TYPES:
        return f"urn:isbn:{value}"
    return f"{normalized}:{value}" if normalized else value


def split_prefixed_value(value: str) -> tuple[str, str] | None:
    """Split a type-prefixed identifier value into its type and value.

    Parameters
    ----------
    value : str
        Identifier value such as ``urn:isbn:978...`` or ``amazon:B0...``.

    Returns
    -------
    tuple[str, str] | None
        Lower-cased type and raw value, or None if the value has no prefix.
        URLs (``https://...``) are not treated as prefixed.
    """
    match = _PREFIXED_VALUE.match(value.strip())
    if match is None:
        return None
    return match.group(1).lower(), match.group(2)


def is_uuid(value: str) -> bool:
    """Check whether a value is a bare UUID.

    Parameters
    ----------
    value : str
        Identifier value.

    Returns
    -------
    bool
        True if the value is a canonical UUID string.
    """
    return _UUID_VALUE.match(value.strip()) is not None
