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

"""Round-trip tests: embed metadata with the enforcer, read it back."""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from lxml import etree  # type: ignore[import]

from bookcard.models.core import Book
from bookcard.repositories.models import BookWithFullRelations
from bookcard.services.metadata_enforcement.epub_enforcer import (
    EpubMetadataEnforcer,
)
from bookcard.services.metadata_extractors.epub import EpubMetadataExtractor

if TYPE_CHECKING:
    from pathlib import Path

NS = {
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
}

CONTAINER_XML = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""

OPF_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="{version}"
    unique-identifier="uuid_id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"
      xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:title>Old Title</dc:title>
    <dc:identifier id="uuid_id" opf:scheme="uuid">old-uuid</dc:identifier>
    <meta name="cover" content="cover"/>
  </metadata>
  <manifest>
    <item id="cover" href="cover.jpeg" media-type="image/jpeg"/>
    <item id="text" href="text.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="text"/></spine>
</package>"""


def _write_epub(path: Path, version: str) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", CONTAINER_XML)
        zf.writestr("content.opf", OPF_TEMPLATE.format(version=version))
        zf.writestr("cover.jpeg", b"\xff\xd8\xff\xd9")
        zf.writestr(
            "text.xhtml",
            '<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>x</p></body></html>',
        )


@pytest.fixture
def book_with_rels() -> BookWithFullRelations:
    """Create a fully populated single-author book."""
    book = Book(
        id=5,
        title="The Butcher's Masquerade",
        sort="Butcher's Masquerade, The",
        author_sort="Dinniman, Matt",
        series_index=5.0,
        pubdate=datetime(2022, 2, 28, tzinfo=UTC),
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        uuid="8dfc0d98-4713-456c-9dcb-062eee974883",
    )
    return BookWithFullRelations(
        book=book,
        authors=["Matt Dinniman"],
        series="Dungeon Crawler Carl",
        series_id=None,
        tags=["LitRPG"],
        identifiers=[
            {"type": "isbn", "val": "9780593955994"},
            {"type": "amazon", "val": "B09R6C5X88"},
        ],
        description="<p>Run.</p>",
        publisher="Dandy House",
        publisher_id=None,
        languages=["en"],
        language_ids=[],
        rating=None,
        rating_id=None,
        formats=[],
    )


@pytest.mark.parametrize("version", ["2.0", "3.0"])
def test_enforced_metadata_round_trips(
    tmp_path: Path, book_with_rels: BookWithFullRelations, version: str
) -> None:
    """Test metadata written into EPUB 2 and EPUB 3 packages reads back intact."""
    epub = tmp_path / "book.epub"
    _write_epub(epub, version)

    assert EpubMetadataEnforcer().enforce_metadata(book_with_rels, epub)

    meta = EpubMetadataExtractor().extract(epub, epub.name)
    assert meta.title == "The Butcher's Masquerade"
    assert meta.sort_title == "Butcher's Masquerade, The"
    assert meta.author == "Matt Dinniman"
    assert meta.contributors is not None
    assert meta.contributors[0].sort_as == "Dinniman, Matt"
    assert meta.contributors[0].role == "author"
    assert meta.series == "Dungeon Crawler Carl"
    assert meta.series_index == 5.0
    assert meta.publisher == "Dandy House"
    assert meta.pubdate == datetime(2022, 2, 28, tzinfo=UTC)
    assert meta.languages == ["en"]
    assert meta.tags == ["LitRPG"]
    assert meta.identifiers is not None
    ids = {i["type"]: i["val"] for i in meta.identifiers}
    assert ids["uuid"] == "8dfc0d98-4713-456c-9dcb-062eee974883"
    assert ids["amazon"] == "B09R6C5X88"
    assert "9780593955994" in ids.values()


@pytest.mark.parametrize("version", ["2.0", "3.0"])
def test_enforced_package_stays_consistent(
    tmp_path: Path, book_with_rels: BookWithFullRelations, version: str
) -> None:
    """Test the package keeps its version, a valid unique-identifier and cover."""
    epub = tmp_path / "book.epub"
    _write_epub(epub, version)

    assert EpubMetadataEnforcer().enforce_metadata(book_with_rels, epub)

    with zipfile.ZipFile(epub) as zf:
        root = etree.fromstring(zf.read("content.opf"))
    assert root.get("version") == version
    unique_id = root.get("unique-identifier")
    assert root.find(f".//dc:identifier[@id='{unique_id}']", NS) is not None
    assert root.find(".//opf:meta[@name='cover']", NS).get("content") == "cover"
    if version == "2.0":
        assert root.findall(".//opf:meta[@property]", NS) == []
