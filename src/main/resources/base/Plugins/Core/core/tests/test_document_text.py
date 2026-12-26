"""Tests for the document formats and input limits used by content search."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from core import document_text

_WORD_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
_DRAWING_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
_PRESENTATION_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
_SHEET_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_ODF_TEXT_NS = 'urn:oasis:names:tc:opendocument:xmlns:text:1.0'
_ODF_OFFICE_NS = 'urn:oasis:names:tc:opendocument:xmlns:office:1.0'

_PDF = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200]
/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>
endobj
4 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj
5 0 obj
<< /Length 66 >>
stream
BT /F1 12 Tf 10 100 Td (PDF needle) Tj 0 -12 Td (Next line) Tj ET
endstream
endobj
6 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>
endobj
xref
0 7
0000000000 65535 f\r
0000000009 00000 n\r
0000000058 00000 n\r
0000000121 00000 n\r
0000000247 00000 n\r
0000000317 00000 n\r
0000000432 00000 n\r
trailer
<< /Size 7 /Root 1 0 R >>
startxref
503
%%EOF
"""


class DocumentTextTest(TestCase):
	def setUp(self) -> None:
		self._folder = Path(self.enterContext(TemporaryDirectory()))

	def test_document_extensions_ignore_case(self) -> None:
		for suffix in ('.DOCX', '.Xlsx', '.pptx', '.odt', '.PDF'):
			with self.subTest(suffix=suffix):
				self.assertTrue(document_text.is_document('document' + suffix))
		self.assertFalse(document_text.is_document('document.pdf.txt'))

	def test_docx_joins_runs_and_turns_tabs_and_breaks_into_spaces(self) -> None:
		xml = (
			f'<w:document xmlns:w="{_WORD_NS}"><w:body>'
			'<w:p><w:r><w:t>nee</w:t></w:r><w:r><w:t>dle</w:t>'
			'<w:tab/><w:t>beside</w:t><w:br/><w:t>text</w:t></w:r></w:p>'
			'<w:p><w:r><w:t>Second paragraph</w:t></w:r></w:p>'
			'</w:body></w:document>'
		)
		path = self._zip('Word.DOCX', {'word/document.xml': xml})
		self.assertEqual(
			['needle beside text', 'Second paragraph'],
			list(document_text.document_lines(path)),
		)

	def test_pptx_joins_runs_and_reads_slides_in_numeric_order(self) -> None:
		path = self._zip('Slides.pptx', {
			'ppt/slides/slide10.xml': self._slide('Ten'),
			'ppt/slides/slide2.xml': self._slide('T', 'wo'),
			'ppt/notesSlides/notesSlide2.xml': self._slide('Speaker notes'),
		})
		self.assertEqual(['Two', 'Ten'], list(document_text.document_lines(path)))

	def test_xlsx_reads_shared_and_inline_strings_and_numbers(self) -> None:
		shared = (
			f'<sst xmlns="{_SHEET_NS}">'
			'<si><r><t>Shared </t></r><r><t>string</t></r></si></sst>'
		)
		cells = (
			'<c t="s"><v>0</v></c>'
			'<c t="inlineStr"><is><r><t>In</t></r><r><t>line</t></r></is></c>'
			'<c><v>42.5</v></c>'
		)
		path = self._zip('Sheet.xlsx', {
			'xl/sharedStrings.xml': shared,
			'xl/worksheets/sheet1.xml': self._sheet(cells),
		})
		self.assertEqual(
			['Shared string\tInline\t42.5'], list(document_text.document_lines(path))
		)

	def test_xlsx_can_have_no_shared_strings(self) -> None:
		path = self._zip('Numbers.xlsx', {
			'xl/worksheets/sheet1.xml': self._sheet('<c><v>73</v></c>'),
		})
		self.assertEqual(['73'], list(document_text.document_lines(path)))

	def test_odt_reads_headings_and_text_inside_spans(self) -> None:
		xml = (
			f'<office:document-content xmlns:office="{_ODF_OFFICE_NS}" '
			f'xmlns:text="{_ODF_TEXT_NS}"><office:body><office:text>'
			'<text:h>Title</text:h>'
			'<text:p>Before <text:span>needle</text:span>'
			'<office:annotation><text:p>Comment</text:p></office:annotation>'
			'<text:s/>'
			'<text:note text:note-class="footnote">'
			'<text:note-citation>1</text:note-citation>'
			'<text:note-body><text:p>Footnote</text:p></text:note-body>'
			'</text:note>after</text:p>'
			'</office:text></office:body></office:document-content>'
		)
		path = self._zip('OpenDocument.odt', {'content.xml': xml})
		self.assertEqual(
			['Title', 'Before needle after'], list(document_text.document_lines(path))
		)

	def test_pdf_returns_text_lines_and_one_line_for_a_blank_page(self) -> None:
		path = self._write('Text.pdf', _PDF)
		self.assertEqual(
			['PDF needle', 'Next line', ''], list(document_text.document_lines(path))
		)

	def test_damaged_documents_are_quietly_skipped(self) -> None:
		paths = (
			self._write('Damaged.docx', b'This is not a ZIP'),
			self._zip('Damaged.odt', {'content.xml': '<broken'}),
			self._write('Damaged.pdf', b'%PDF-1.4\ntruncated'),
		)
		for path in paths:
			with self.subTest(path=path.name), self.assertNoLogs('pypdf'):
				self.assertEqual([], list(document_text.document_lines(path)))

	def test_password_protected_pdf_is_skipped(self) -> None:
		from pypdf import PdfWriter

		path = self._folder / 'Protected.pdf'
		with PdfWriter(clone_from=self._write('Original.pdf', _PDF)) as writer:
			writer.encrypt('fixture-password')
			writer.write(path)
		self.assertEqual([], list(document_text.document_lines(path)))

	def test_document_xml_with_a_doctype_is_skipped(self) -> None:
		xml = (
			'<!DOCTYPE text:p [<!ENTITY sample "Sample text">]>'
			f'<text:p xmlns:text="{_ODF_TEXT_NS}">&sample;</text:p>'
		)
		path = self._zip('Doctype.odt', {'content.xml': xml})
		self.assertEqual([], list(document_text.document_lines(path)))

	def test_file_over_size_limit_is_skipped(self) -> None:
		path = self._write('Large.pdf', _PDF)
		with patch.object(document_text, 'MAX_DOCUMENT_BYTES', len(_PDF) - 1):
			self.assertEqual([], list(document_text.document_lines(path)))

	def test_zip_limit_is_combined_across_parts_before_yielding_lines(self) -> None:
		sheet = self._sheet('<c><v>7</v></c>')
		path = self._zip('Expanded.xlsx', {
			'xl/worksheets/sheet1.xml': sheet,
			'xl/worksheets/sheet2.xml': sheet,
		})
		with patch.object(document_text, 'MAX_XML_BYTES', 2 * len(sheet)):
			self.assertEqual(['7', '7'], list(document_text.document_lines(path)))
		with patch.object(document_text, 'MAX_XML_BYTES', 2 * len(sheet) - 1):
			self.assertEqual([], list(document_text.document_lines(path)))

	def _write(self, name: str, data: bytes) -> Path:
		path = self._folder / name
		path.write_bytes(data)
		return path

	def _zip(self, name: str, parts: dict[str, str]) -> Path:
		path = self._folder / name
		with ZipFile(path, 'w', compression=ZIP_DEFLATED) as archive:
			for part, xml in parts.items():
				archive.writestr(part, xml)
		return path

	def _slide(self, *runs: str) -> str:
		text_runs = ''.join(f'<a:r><a:t>{text}</a:t></a:r>' for text in runs)
		return (
			f'<p:sld xmlns:p="{_PRESENTATION_NS}" xmlns:a="{_DRAWING_NS}">'
			f'<a:p>{text_runs}</a:p></p:sld>'
		)

	def _sheet(self, cells: str) -> str:
		return (
			f'<worksheet xmlns="{_SHEET_NS}"><sheetData><row>{cells}'
			'</row></sheetData></worksheet>'
		)
