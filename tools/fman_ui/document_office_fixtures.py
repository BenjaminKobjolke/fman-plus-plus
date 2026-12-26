"""Write self-contained, deterministic Office fixture packages."""

from collections.abc import Mapping
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZipInfo

_OOXML = 'http://schemas.openxmlformats.org'
_WORD_NS = f'{_OOXML}/wordprocessingml/2006/main'
_SHEET_NS = f'{_OOXML}/spreadsheetml/2006/main'
_PRESENTATION_NS = f'{_OOXML}/presentationml/2006/main'
_DRAWING_NS = f'{_OOXML}/drawingml/2006/main'
_REL_NS = f'{_OOXML}/officeDocument/2006/relationships'
_PACKAGE_NS = f'{_OOXML}/package/2006'
_OFFICE_TYPE = 'application/vnd.openxmlformats-officedocument'
_ODF_NS = 'urn:oasis:names:tc:opendocument:xmlns:'
_ODT_MIME = 'application/vnd.oasis.opendocument.text'
_ROOT_RELS = '_rels/.rels'
_CONTENT_TYPES = '[Content_Types].xml'


def _write_package(path: Path, parts: Mapping[str, str]) -> None:
	with ZipFile(path, 'w') as archive:
		for name, text in parts.items():
			# ZipInfo fixes the timestamp, and the host flag keeps headers portable.
			info = ZipInfo(name)
			info.create_system = 0
			archive.writestr(info, text)


def _content_types(parts: Mapping[str, str]) -> str:
	overrides = ''.join(
		f'<Override PartName="/{name}" ContentType="{content_type}"/>'
		for name, content_type in parts.items()
	)
	return (
		f'<Types xmlns="{_PACKAGE_NS}/content-types">'
		'<Default Extension="rels" '
		'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
		f'{overrides}</Types>'
	)


def _relationships(*links: tuple[str, str]) -> str:
	items = ''.join(
		f'<Relationship Id="rId{index}" Type="{_REL_NS}/{kind}" Target="{target}"/>'
		for index, (kind, target) in enumerate(links, 1)
	)
	return f'<Relationships xmlns="{_PACKAGE_NS}/relationships">{items}</Relationships>'


def write_docx(path: Path, text: str) -> None:
	"""Write a Word document with one body paragraph."""
	main = 'word/document.xml'
	_write_package(path, {
		_CONTENT_TYPES: _content_types({
			main: f'{_OFFICE_TYPE}.wordprocessingml.document.main+xml',
		}),
		_ROOT_RELS: _relationships(('officeDocument', main)),
		main: (
			f'<w:document xmlns:w="{_WORD_NS}"><w:body>'
			f'<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>'
			'</w:body></w:document>'
		),
	})


def write_xlsx(path: Path, text: str) -> None:
	"""Write an Excel workbook with one sheet and an inline string cell."""
	main = 'xl/workbook.xml'
	sheet = 'worksheets/sheet1.xml'
	_write_package(path, {
		_CONTENT_TYPES: _content_types({
			main: f'{_OFFICE_TYPE}.spreadsheetml.sheet.main+xml',
			'xl/' + sheet: f'{_OFFICE_TYPE}.spreadsheetml.worksheet+xml',
		}),
		_ROOT_RELS: _relationships(('officeDocument', main)),
		main: (
			f'<workbook xmlns="{_SHEET_NS}" xmlns:r="{_REL_NS}">'
			'<sheets><sheet name="Sample" sheetId="1" r:id="rId1"/></sheets>'
			'</workbook>'
		),
		'xl/_rels/workbook.xml.rels': _relationships(('worksheet', sheet)),
		'xl/' + sheet: (
			f'<worksheet xmlns="{_SHEET_NS}"><sheetData><row r="1">'
			f'<c r="A1" t="inlineStr"><is><t>{escape(text)}</t></is></c>'
			'</row></sheetData></worksheet>'
		),
	})


_PPT_NAMESPACES = (
	f'xmlns:p="{_PRESENTATION_NS}" xmlns:a="{_DRAWING_NS}" xmlns:r="{_REL_NS}"'
)
_SHAPE_TREE_START = (
	'<p:cSld><p:spTree><p:nvGrpSpPr>'
	'<p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
	'</p:nvGrpSpPr><p:grpSpPr/>'
)
_SHAPE_TREE_END = '</p:spTree></p:cSld>'
_EMPTY_SLIDE = _SHAPE_TREE_START + _SHAPE_TREE_END
_COLOR_MAP_OVERRIDE = '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
_PPT_MAIN = 'ppt/presentation.xml'
_PPT_SLIDE = 'slides/slide1.xml'
_PPT_LAYOUT = 'slideLayouts/slideLayout1.xml'
_PPT_MASTER = 'slideMasters/slideMaster1.xml'
_PPT_THEME = 'theme/theme1.xml'


def write_pptx(path: Path, text: str) -> None:
	"""Write a PowerPoint presentation with one text box on a blank layout."""
	_write_package(path, {
		_CONTENT_TYPES: _content_types({
			_PPT_MAIN: f'{_OFFICE_TYPE}.presentationml.presentation.main+xml',
			'ppt/' + _PPT_SLIDE: f'{_OFFICE_TYPE}.presentationml.slide+xml',
			'ppt/' + _PPT_LAYOUT: f'{_OFFICE_TYPE}.presentationml.slideLayout+xml',
			'ppt/' + _PPT_MASTER: f'{_OFFICE_TYPE}.presentationml.slideMaster+xml',
			'ppt/' + _PPT_THEME: f'{_OFFICE_TYPE}.theme+xml',
		}),
		_ROOT_RELS: _relationships(('officeDocument', _PPT_MAIN)),
		_PPT_MAIN: (
			f'<p:presentation {_PPT_NAMESPACES}>'
			'<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
			'</p:sldMasterIdLst>'
			'<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
			'<p:sldSz cx="9144000" cy="6858000"/>'
			'<p:notesSz cx="6858000" cy="9144000"/>'
			'</p:presentation>'
		),
		'ppt/_rels/presentation.xml.rels': _relationships(
			('slideMaster', _PPT_MASTER), ('slide', _PPT_SLIDE)),
		'ppt/' + _PPT_SLIDE: _slide(text),
		'ppt/slides/_rels/slide1.xml.rels': _relationships(
			('slideLayout', '../' + _PPT_LAYOUT)),
		'ppt/' + _PPT_LAYOUT: (
			f'<p:sldLayout {_PPT_NAMESPACES} type="blank">'
			f'{_EMPTY_SLIDE}{_COLOR_MAP_OVERRIDE}</p:sldLayout>'
		),
		'ppt/slideLayouts/_rels/slideLayout1.xml.rels': _relationships(
			('slideMaster', '../' + _PPT_MASTER)),
		'ppt/' + _PPT_MASTER: _slide_master(),
		'ppt/slideMasters/_rels/slideMaster1.xml.rels': _relationships(
			('slideLayout', '../' + _PPT_LAYOUT), ('theme', '../' + _PPT_THEME)),
		'ppt/' + _PPT_THEME: _slide_theme(),
	})


def _slide(text: str) -> str:
	return (
		f'<p:sld {_PPT_NAMESPACES}>{_SHAPE_TREE_START}'
		'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Sample text"/>'
		'<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
		'<p:spPr><a:xfrm><a:off x="457200" y="457200"/>'
		'<a:ext cx="8229600" cy="914400"/></a:xfrm>'
		'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
		'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="2400"/>'
		f'<a:t>{escape(text)}</a:t></a:r></a:p></p:txBody></p:sp>'
		f'{_SHAPE_TREE_END}{_COLOR_MAP_OVERRIDE}</p:sld>'
	)


def _slide_master() -> str:
	return (
		f'<p:sldMaster {_PPT_NAMESPACES}>{_EMPTY_SLIDE}'
		'<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
		'accent1="accent1" accent2="accent2" accent3="accent3" '
		'accent4="accent4" accent5="accent5" accent6="accent6" '
		'hlink="hlink" folHlink="folHlink"/>'
		'<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
		'</p:sldLayoutIdLst></p:sldMaster>'
	)


def _slide_theme() -> str:
	colors = ''.join(f'<a:{name}><a:srgbClr val="{color}"/></a:{name}>'
		for name, color in (
			('dk1', '000000'), ('lt1', 'FFFFFF'), ('dk2', '333333'), ('lt2', 'EEEEEE'),
			('accent1', '336699'), ('accent2', '993366'), ('accent3', '669933'),
			('accent4', '663399'), ('accent5', '339999'), ('accent6', '996633'),
			('hlink', '0000FF'), ('folHlink', '800080'),
		))
	solid = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
	lines = ''.join(f'<a:ln w="{width}">{solid}</a:ln>'
		for width in (9525, 25400, 38100))
	fonts = '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/>'
	effects = '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
	return (
		f'<a:theme xmlns:a="{_DRAWING_NS}" name="Fixture"><a:themeElements>'
		f'<a:clrScheme name="Fixture">{colors}</a:clrScheme>'
		'<a:fontScheme name="Fixture">'
		f'<a:majorFont>{fonts}</a:majorFont><a:minorFont>{fonts}</a:minorFont>'
		'</a:fontScheme><a:fmtScheme name="Fixture">'
		f'<a:fillStyleLst>{solid * 3}</a:fillStyleLst>'
		f'<a:lnStyleLst>{lines}</a:lnStyleLst>'
		f'<a:effectStyleLst>{effects}</a:effectStyleLst>'
		f'<a:bgFillStyleLst>{solid * 3}</a:bgFillStyleLst>'
		'</a:fmtScheme></a:themeElements></a:theme>'
	)


def write_odt(path: Path, text: str) -> None:
	"""Write an OpenDocument Text package with a single paragraph."""
	_write_package(path, {
		'mimetype': _ODT_MIME,
		'content.xml': (
			f'<office:document-content xmlns:office="{_ODF_NS}office:1.0" '
			f'xmlns:text="{_ODF_NS}text:1.0" office:version="1.2">'
			'<office:body><office:text>'
			f'<text:p>{escape(text)}</text:p>'
			'</office:text></office:body></office:document-content>'
		),
		'META-INF/manifest.xml': (
			f'<manifest:manifest xmlns:manifest="{_ODF_NS}manifest:1.0" '
			'manifest:version="1.2">'
			'<manifest:file-entry manifest:full-path="/" '
			f'manifest:media-type="{_ODT_MIME}" manifest:version="1.2"/>'
			'<manifest:file-entry manifest:full-path="content.xml" '
			'manifest:media-type="text/xml"/>'
			'</manifest:manifest>'
		),
	})
