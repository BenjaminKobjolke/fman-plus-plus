"""Extract searchable lines from Office documents and PDFs without loading Qt."""
import re
from collections.abc import Iterable, Iterator
from logging import CRITICAL, getLogger
from os import PathLike, fstat
from os.path import splitext
from posixpath import dirname
from typing import BinaryIO
from xml.etree import ElementTree
from zipfile import ZipFile

SEARCH_DOCUMENTS_SETTING = 'search_documents'
SEARCH_DOCUMENTS_ENTER_SETTING = 'search_documents_enter'

MAX_DOCUMENT_BYTES = 50 * 1024 * 1024
MAX_XML_BYTES = 20 * 1024 * 1024

_PDF_EXTENSION = '.pdf'
_SLIDE_NAME = re.compile(r'ppt/slides/slide([0-9]+)\.xml')
_DRAWING_NS = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
_STRICT_PRESENTATION_NS = '{http://purl.oclc.org/ooxml/presentationml/main}'
_STRICT_DRAWING_NS = '{http://purl.oclc.org/ooxml/drawingml/main}'
_ODF_TEXT_NS = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
_ODF_ANNOTATION = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}annotation'
_SHARED_STRINGS_PART = 'xl/sharedStrings.xml'


class _DocumentTreeBuilder(ElementTree.TreeBuilder):
	"""Reject DTDs so entity expansion cannot bypass the XML byte limit."""

	def doctype(
		self, _name: str, _public_id: str | None, _system_id: str | None,
	) -> None:
		raise ValueError('Document XML must not declare a doctype')


def _namespace(element: ElementTree.Element) -> str:
	return element.tag[:element.tag.find('}') + 1]


def _read_xml_parts(
	archive: ZipFile, names: Iterable[str],
) -> list[ElementTree.Element]:
	# Check the combined size before any line from this document can be used.
	remaining = MAX_XML_BYTES
	parts = []
	for name in names:
		with archive.open(name) as part:
			data = part.read(remaining + 1)
		remaining -= len(data)
		if remaining < 0:
			raise ValueError('Document XML exceeds the uncompressed size limit')
		parser = ElementTree.XMLParser(target=_DocumentTreeBuilder())
		parts.append(ElementTree.fromstring(data, parser=parser))
	return parts


def _docx_lines(archive: ZipFile) -> Iterator[str]:
	document, = _read_xml_parts(archive, ('word/document.xml',))
	ns = _namespace(document)
	text_tag = ns + 't'
	spaces = {ns + 'tab', ns + 'br', ns + 'cr'}
	for paragraph in document.iter(ns + 'p'):
		pieces = []
		for element in paragraph.iter():
			if element.tag == text_tag:
				pieces.append(element.text or '')
			elif element.tag in spaces:
				pieces.append(' ')
		yield ''.join(pieces)


def _pptx_lines(archive: ZipFile) -> Iterator[str]:
	slides = []
	for name in archive.namelist():
		if match := _SLIDE_NAME.fullmatch(name):
			slides.append((int(match[1]), name))
	for slide in _read_xml_parts(archive, (name for _, name in sorted(slides))):
		ns = _DRAWING_NS
		if _namespace(slide) == _STRICT_PRESENTATION_NS:
			ns = _STRICT_DRAWING_NS
		for paragraph in slide.iter(ns + 'p'):
			yield _text_of(paragraph.iter(ns + 't'))


def _text_of(elements: Iterable[ElementTree.Element]) -> str:
	return ''.join(element.text or '' for element in elements)


def _spreadsheet_string(element: ElementTree.Element, ns: str) -> str:
	return _text_of(element.findall(ns + 't') + element.findall(f'{ns}r/{ns}t'))


def _cell_text(cell: ElementTree.Element, ns: str, shared: list[str]) -> str:
	cell_type = cell.get('t')
	if cell_type == 'inlineStr':
		inline = cell.find(ns + 'is')
		return _spreadsheet_string(inline, ns) if inline is not None else ''
	value = cell.findtext(ns + 'v', '')
	if cell_type == 's':
		index = int(value)
		if index < 0:
			raise ValueError('Negative shared string index')
		return shared[index]
	return value


def _xlsx_lines(archive: ZipFile) -> Iterator[str]:
	names = archive.namelist()
	has_shared_strings = _SHARED_STRINGS_PART in names
	sheets = [
		name for name in names
		if dirname(name) == 'xl/worksheets' and name.endswith('.xml')
	]
	parts = [_SHARED_STRINGS_PART, *sheets] if has_shared_strings else sheets
	roots = iter(_read_xml_parts(archive, parts))
	shared = []
	if has_shared_strings:
		table = next(roots)
		ns = _namespace(table)
		shared = [_spreadsheet_string(item, ns) for item in table.iter(ns + 'si')]
	for sheet in roots:
		ns = _namespace(sheet)
		for row in sheet.iterfind(f'{ns}sheetData/{ns}row'):
			yield '\t'.join(_cell_text(cell, ns, shared) for cell in row.iter(ns + 'c'))


def _odt_lines(archive: ZipFile) -> Iterator[str]:
	document, = _read_xml_parts(archive, ('content.xml',))
	ns = _ODF_TEXT_NS
	# Inline comments and notes can sit inside a paragraph. Keep its tail text.
	for tag in (_ODF_ANNOTATION, ns + 'note'):
		for element in list(document.iter(tag)):
			tail = element.tail
			element.clear()
			element.tail = tail
	paragraphs = {ns + 'p', ns + 'h'}
	spaces = {ns + 's', ns + 'tab', ns + 'line-break'}
	for element in document.iter():
		if element.tag in spaces:
			element.text = ' '
	for element in document.iter():
		if element.tag in paragraphs:
			yield ''.join(element.itertext())


def _pdf_lines(stream: BinaryIO) -> Iterator[str]:
	from pypdf import PdfReader

	getLogger('pypdf').setLevel(CRITICAL)
	with PdfReader(stream) as reader:
		if reader.is_encrypted:
			return
		for page in reader.pages:
			yield from page.extract_text().splitlines() or ('',)


_OFFICE_READERS = {
	'.docx': _docx_lines,
	'.odt': _odt_lines,
	'.pptx': _pptx_lines,
	'.xlsx': _xlsx_lines,
}


def is_document(path: str | PathLike[str]) -> bool:
	"""Return whether the file extension names a supported document format."""
	extension = splitext(path)[1].lower()
	return extension == _PDF_EXTENSION or extension in _OFFICE_READERS


def document_lines(path: str | PathLike[str]) -> Iterator[str]:
	"""Yield one searchable unit at a time from a supported document."""
	extension = splitext(path)[1].lower()
	office_reader = _OFFICE_READERS.get(extension)
	if extension != _PDF_EXTENSION and office_reader is None:
		return
	try:
		with open(path, 'rb') as stream:
			if fstat(stream.fileno()).st_size > MAX_DOCUMENT_BYTES:
				return
			if office_reader is None:
				yield from _pdf_lines(stream)
			else:
				with ZipFile(stream) as archive:
					yield from office_reader(archive)
	except Exception:
		# Parsers raise many different errors on bad input. Letting one escape
		# would kill the search thread and leave the popup searching forever.
		return
