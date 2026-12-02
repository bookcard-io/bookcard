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

"""Tests for OPF identifier encoding helpers."""

from __future__ import annotations

import pytest

from bookcard.services.opf_identifiers import (
    epub3_value,
    is_uuid,
    opf2_scheme,
    split_prefixed_value,
)


@pytest.mark.parametrize(
    ("id_type", "expected"),
    [("isbn", "ISBN"), ("ISBN13", "ISBN"), ("isbn10", "ISBN"), ("amazon", "AMAZON")],
)
def test_opf2_scheme(id_type: str, expected: str) -> None:
    """Test opf2_scheme upper-cases types and collapses ISBN variants."""
    assert opf2_scheme(id_type) == expected


@pytest.mark.parametrize(
    ("id_type", "value", "expected"),
    [
        ("isbn13", "9780593955994", "urn:isbn:9780593955994"),
        ("Amazon", "B09R6C5X88", "amazon:B09R6C5X88"),
        ("", "raw", "raw"),
    ],
)
def test_epub3_value(id_type: str, value: str, expected: str) -> None:
    """Test epub3_value encodes the identifier type as a prefix."""
    assert epub3_value(id_type, value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("urn:isbn:9780593955994", ("isbn", "9780593955994")),
        ("amazon:B09R6C5X88", ("amazon", "B09R6C5X88")),
        ("GOODREADS:123", ("goodreads", "123")),
        ("https://example.com/x", None),
        ("9780593955994", None),
    ],
)
def test_split_prefixed_value(value: str, expected: tuple[str, str] | None) -> None:
    """Test split_prefixed_value parses prefixes and ignores URLs."""
    assert split_prefixed_value(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("8dfc0d98-4713-456c-9dcb-062eee974883", True), ("calibre-book-1", False)],
)
def test_is_uuid(value: str, expected: bool) -> None:
    """Test is_uuid only matches canonical UUIDs."""
    assert is_uuid(value) is expected
