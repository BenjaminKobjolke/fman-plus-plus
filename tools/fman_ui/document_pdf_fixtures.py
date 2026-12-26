"""Write small PDFs with searchable text and stable bytes."""

from collections.abc import Iterator
from pathlib import Path

from document_fixture_models import DocumentFixture

_BATCH_FOLDER = 'pdf-batch'


def write_pdf(path: Path, text: str) -> None:
	"""Draw one line of selectable ASCII text on a single page."""
	escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
	stream = f'BT /F1 14 Tf 36 360 Td ({escaped}) Tj ET\n'.encode('ascii')
	stream_header = f'<< /Length {len(stream)} >>\nstream\n'.encode('ascii')
	objects = (
		b'<< /Type /Catalog /Pages 2 0 R >>',
		b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
		b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 396] '
		b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
		b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
		stream_header + stream + b'endstream',
	)
	pdf = bytearray(b'%PDF-1.4\n')
	offsets = []
	for index, body in enumerate(objects, 1):
		offsets.append(len(pdf))
		pdf.extend(f'{index} 0 obj\n'.encode('ascii') + body + b'\nendobj\n')
	xref_offset = len(pdf)
	count = len(objects) + 1
	pdf.extend(f'xref\n0 {count}\n0000000000 65535 f \n'.encode('ascii'))
	for offset in offsets:
		pdf.extend(f'{offset:010d} 00000 n \n'.encode('ascii'))
	pdf.extend((
		f'trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n'
	).encode('ascii'))
	path.write_bytes(pdf)


def make_pdf_batch(corpus: Path, count: int) -> Iterator[DocumentFixture]:
	"""Write numbered PDF samples when the validated batch count is positive."""
	if not count:
		return
	batch = corpus / _BATCH_FOLDER
	batch.mkdir()
	for index in range(1, count + 1):
		path = batch / f'sample-{index:04d}.pdf'
		marker = f'fmanbatchneedle{index:04d}'
		snippet = f'PDF batch sample contains {marker}.'
		write_pdf(path, snippet)
		yield DocumentFixture.from_file(path, marker, snippet)
