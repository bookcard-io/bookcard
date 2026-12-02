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

"""Service for generating OPF (Open Packaging Format) metadata files.

This service encapsulates the business logic for converting book metadata
into OPF XML, following Calibre's metadata conventions. OPF 3.0 is produced
by default; OPF 2.0 can be requested when the metadata is embedded into an
EPUB 2 package, which cannot use EPUB 3 constructs such as ``refines``.
"""

from __future__ import annotations

from dataclasses import dataclass

from lxml import etree  # type: ignore[attr-defined]

from bookcard.repositories.models import BookWithFullRelations  # noqa: TC001
from bookcard.services.metadata_builder import MetadataBuilder, StructuredMetadata
from bookcard.services.metadata_export_utils import FilenameGenerator
from bookcard.services.opf_identifiers import epub3_value, opf2_scheme

# OPF namespaces
NS_OPF = "http://www.idpf.org/2007/opf"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_DCTERMS = "http://purl.org/dc/terms/"
NS_CALIBRE = "http://calibre.kovidgoyal.net/2009/metadata"

OPF_VERSION_2 = "2.0"
OPF_VERSION_3 = "3.0"
UNIQUE_IDENTIFIER_ID = "bookid"


@dataclass
class OpfMetadataResult:
    """Result of OPF metadata generation.

    Attributes
    ----------
    xml_content : str
        Generated OPF XML content as string.
    filename : str
        Suggested filename for the OPF file.
    """

    xml_content: str
    filename: str


class OpfService:
    """Service for generating OPF metadata files from book data.

    Follows SRP by focusing solely on OPF XML generation logic.
    Uses IOC by accepting BookWithFullRelations as input, allowing
    the service to be tested independently of data source.
    """

    def generate_opf(
        self,
        book_with_rels: BookWithFullRelations,
        *,
        opf_version: str = OPF_VERSION_3,
    ) -> OpfMetadataResult:
        """Generate OPF XML metadata from book data.

        Parameters
        ----------
        book_with_rels : BookWithFullRelations
            Book with all related metadata.
        opf_version : str
            Target OPF version. Versions starting with ``2`` produce OPF 2.0
            markup (``opf:scheme``, ``opf:role``, ``opf:event``); anything else
            produces OPF 3.0 markup. Calibre ``meta`` tags are emitted for both.

        Returns
        -------
        OpfMetadataResult
            Generated OPF XML content and suggested filename.

        Raises
        ------
        ValueError
            If book ID is missing.
        """
        # Use shared metadata builder to eliminate DRY violation
        structured_metadata = MetadataBuilder.build(book_with_rels)

        epub2 = opf_version.startswith("2")

        # Create root package element
        package = self._create_package_element(
            OPF_VERSION_2 if epub2 else OPF_VERSION_3
        )

        # Create metadata element
        metadata = etree.SubElement(package, "metadata")

        # Add all metadata fields from structured metadata
        self._add_identifier(metadata, structured_metadata, epub2=epub2)
        self._add_title(metadata, structured_metadata)
        self._add_title_sort(metadata, structured_metadata)
        self._add_authors(metadata, structured_metadata, epub2=epub2)
        self._add_publisher(metadata, structured_metadata)
        self._add_publication_date(metadata, structured_metadata, epub2=epub2)
        self._add_description(metadata, structured_metadata)
        self._add_languages(metadata, structured_metadata)
        self._add_identifiers(metadata, structured_metadata, epub2=epub2)
        self._add_series(metadata, structured_metadata, epub2=epub2)
        self._add_tags(metadata, structured_metadata)
        self._add_rating(metadata, structured_metadata)
        self._add_modified_date(metadata, structured_metadata, epub2=epub2)

        # Generate XML string
        xml_string = etree.tostring(
            package,
            encoding="utf-8",
            xml_declaration=True,
            pretty_print=True,
        ).decode("utf-8")

        # Generate filename using shared utility
        filename = FilenameGenerator.generate(
            book_with_rels, book_with_rels.book, "opf"
        )

        return OpfMetadataResult(xml_content=xml_string, filename=filename)

    def _create_package_element(self, version: str = OPF_VERSION_3) -> etree._Element:
        """Create the root package element with namespaces.

        Parameters
        ----------
        version : str
            OPF version written to the ``version`` attribute.

        Returns
        -------
        etree._Element
            Root package element.
        """
        return etree.Element(
            "package",
            {"version": version, "unique-identifier": UNIQUE_IDENTIFIER_ID},
            nsmap={
                None: NS_OPF,
                "dc": NS_DC,
                "dcterms": NS_DCTERMS,
                "opf": NS_OPF,
                "calibre": NS_CALIBRE,
            },
        )

    @staticmethod
    def _add_calibre_meta(metadata: etree._Element, name: str, content: str) -> None:
        """Add a Calibre ``<meta name=... content=...>`` element.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add the meta tag to.
        name : str
            Meta name, e.g. ``calibre:series``.
        content : str
            Meta content.
        """
        etree.SubElement(metadata, "meta", attrib={"name": name, "content": content})

    def _add_identifier(
        self,
        metadata: etree._Element,
        structured: StructuredMetadata,
        *,
        epub2: bool = False,
    ) -> None:
        """Add unique identifier to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add identifier to.
        structured : StructuredMetadata
            Structured metadata instance.
        epub2 : bool
            Whether to emit OPF 2.0 markup.
        """
        identifier_elem = etree.SubElement(
            metadata,
            f"{{{NS_DC}}}identifier",
            attrib={"id": UNIQUE_IDENTIFIER_ID},
        )
        if epub2:
            identifier_elem.set(f"{{{NS_OPF}}}scheme", "uuid")
        identifier_elem.text = structured.uuid

    def _add_title(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add title to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add title to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        if structured.title:
            title_elem = etree.SubElement(metadata, f"{{{NS_DC}}}title")
            title_elem.text = structured.title

    def _add_title_sort(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add Calibre title sort to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add title sort to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        if structured.title_sort:
            self._add_calibre_meta(
                metadata, "calibre:title_sort", structured.title_sort
            )

    def _add_authors(
        self,
        metadata: etree._Element,
        structured: StructuredMetadata,
        *,
        epub2: bool = False,
    ) -> None:
        """Add authors with author role and sort name to metadata.

        The sort name is only attached when there is a single author, since
        ``author_sort`` is one string for the whole author list.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add authors to.
        structured : StructuredMetadata
            Structured metadata instance.
        epub2 : bool
            Whether to emit OPF 2.0 markup.
        """
        file_as = structured.author_sort if len(structured.authors) == 1 else None
        for position, author in enumerate(structured.authors, start=1):
            creator_elem = etree.SubElement(metadata, f"{{{NS_DC}}}creator")
            creator_elem.text = author
            if epub2:
                creator_elem.set(f"{{{NS_OPF}}}role", "aut")
                if file_as:
                    creator_elem.set(f"{{{NS_OPF}}}file-as", file_as)
                continue
            creator_id = f"creator{position:02d}"
            creator_elem.set("id", creator_id)
            role_elem = etree.SubElement(
                metadata,
                "meta",
                attrib={
                    "refines": f"#{creator_id}",
                    "property": "role",
                    "scheme": "marc:relators",
                },
            )
            role_elem.text = "aut"
            if file_as:
                file_as_elem = etree.SubElement(
                    metadata,
                    "meta",
                    attrib={"refines": f"#{creator_id}", "property": "file-as"},
                )
                file_as_elem.text = file_as

    def _add_publisher(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add publisher to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add publisher to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        if structured.publisher:
            publisher_elem = etree.SubElement(metadata, f"{{{NS_DC}}}publisher")
            publisher_elem.text = structured.publisher

    def _add_publication_date(
        self,
        metadata: etree._Element,
        structured: StructuredMetadata,
        *,
        epub2: bool = False,
    ) -> None:
        """Add publication date to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add publication date to.
        structured : StructuredMetadata
            Structured metadata instance.
        epub2 : bool
            Whether to emit OPF 2.0 markup.
        """
        if structured.pubdate:
            date_elem = etree.SubElement(metadata, f"{{{NS_DC}}}date")
            if epub2:
                date_elem.set(f"{{{NS_OPF}}}event", "publication")
            # Extract date part from ISO string (YYYY-MM-DD)
            date_elem.text = structured.pubdate.split("T")[0]

    def _add_description(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add description to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add description to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        if structured.description:
            description_elem = etree.SubElement(metadata, f"{{{NS_DC}}}description")
            description_elem.text = structured.description

    def _add_languages(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add languages to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add languages to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        for lang in structured.languages or []:
            language_elem = etree.SubElement(metadata, f"{{{NS_DC}}}language")
            language_elem.text = lang

    def _add_identifiers(
        self,
        metadata: etree._Element,
        structured: StructuredMetadata,
        *,
        epub2: bool = False,
    ) -> None:
        """Add typed identifiers (ISBN, ASIN, etc.) to metadata.

        OPF 2.0 carries the type in ``opf:scheme``; OPF 3.0 encodes it as a
        value prefix, as Calibre does.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add identifiers to.
        structured : StructuredMetadata
            Structured metadata instance.
        epub2 : bool
            Whether to emit OPF 2.0 markup.
        """
        for identifier in structured.identifiers or []:
            id_type = identifier.get("type", "")
            id_val = identifier.get("val", "")
            if not id_val:
                continue
            id_elem = etree.SubElement(metadata, f"{{{NS_DC}}}identifier")
            if epub2:
                if id_type:
                    id_elem.set(f"{{{NS_OPF}}}scheme", opf2_scheme(id_type))
                id_elem.text = id_val
            else:
                id_elem.text = epub3_value(id_type, id_val)

    def _add_series(
        self,
        metadata: etree._Element,
        structured: StructuredMetadata,
        *,
        epub2: bool = False,
    ) -> None:
        """Add series information to metadata.

        Calibre ``calibre:series`` meta tags are always written since most
        readers (and OPF 2.0) only understand those. OPF 3.0 additionally gets
        a ``belongs-to-collection`` typed as a series.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add series to.
        structured : StructuredMetadata
            Structured metadata instance.
        epub2 : bool
            Whether to emit OPF 2.0 markup.
        """
        if not structured.series:
            return
        self._add_calibre_meta(metadata, "calibre:series", structured.series)
        if structured.series_index is not None:
            self._add_calibre_meta(
                metadata, "calibre:series_index", str(structured.series_index)
            )
        if epub2:
            return
        series_elem = etree.SubElement(
            metadata,
            "meta",
            attrib={"id": "series", "property": "belongs-to-collection"},
        )
        series_elem.text = structured.series
        collection_type_elem = etree.SubElement(
            metadata,
            "meta",
            attrib={"property": "collection-type", "refines": "#series"},
        )
        collection_type_elem.text = "series"
        if structured.series_index is not None:
            series_index_elem = etree.SubElement(
                metadata,
                "meta",
                attrib={"property": "group-position", "refines": "#series"},
            )
            series_index_elem.text = str(structured.series_index)

    def _add_tags(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add tags/subjects to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add tags to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        for tag in structured.tags or []:
            subject_elem = etree.SubElement(metadata, f"{{{NS_DC}}}subject")
            subject_elem.text = tag

    def _add_rating(
        self, metadata: etree._Element, structured: StructuredMetadata
    ) -> None:
        """Add rating to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add rating to.
        structured : StructuredMetadata
            Structured metadata instance.
        """
        if structured.rating is not None:
            self._add_calibre_meta(metadata, "calibre:rating", str(structured.rating))

    def _add_modified_date(
        self,
        metadata: etree._Element,
        structured: StructuredMetadata,
        *,
        epub2: bool = False,
    ) -> None:
        """Add modified date to metadata.

        Parameters
        ----------
        metadata : etree._Element
            Metadata element to add modified date to.
        structured : StructuredMetadata
            Structured metadata instance.
        epub2 : bool
            Whether to emit OPF 2.0 markup.
        """
        if structured.timestamp:
            if epub2:
                modified_elem = etree.SubElement(
                    metadata,
                    f"{{{NS_DC}}}date",
                    attrib={f"{{{NS_OPF}}}event": "modification"},
                )
            else:
                modified_elem = etree.SubElement(
                    metadata,
                    "meta",
                    attrib={"property": "dcterms:modified"},
                )
            # Extract and format timestamp (already in ISO format from builder)
            # OPF expects: YYYY-MM-DDTHH:MM:SSZ
            timestamp_str = structured.timestamp
            if "T" in timestamp_str and "Z" not in timestamp_str:
                # Ensure Z suffix for UTC
                if timestamp_str.endswith("+00:00"):
                    timestamp_str = timestamp_str.replace("+00:00", "Z")
                elif not timestamp_str.endswith("Z"):
                    timestamp_str = f"{timestamp_str}Z"
            modified_elem.text = timestamp_str
