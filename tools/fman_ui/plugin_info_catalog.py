"""Local plugin descriptions used by isolated UI validation runs."""


SHORT_README = '''# Short description

A compact plugin README for checking how a brief description fits in the info dialog.
'''

_LONG_SECTION = '''## Working with the fixture

This local example explains one small part of a fictional plugin. Its headings and
paragraphs provide enough content to exercise the description dialog's size limit
and scrolling while keeping the validation independent of network access.
'''

LONG_README = '# Long description\n\n' + '\n'.join(
	'## Example section %02d\n\n%s' % (index, _LONG_SECTION.split('\n\n', 1)[1])
	for index in range(1, 81)
)


def plugin_info_catalog():
	return [
		{
			'name': 'FmanShortReadmeFixture',
			'description': SHORT_README,
		},
		{
			'name': 'FmanLongReadmeFixture',
			'description': LONG_README,
		},
	]
