"""Sizing rules shared by quicksearch and prompt text."""


TEXT_STEP_PTS = 2


def apply_text_sizes(query, header, footer=None, extra_footers=()):
	query.ensurePolished()
	pts = query.font().pointSizeF()
	header.setStyleSheet('font-size: %gpt;' % (pts + TEXT_STEP_PTS))
	for label in (footer, *extra_footers):
		if label is not None:
			label.setStyleSheet(
				'font-size: %gpt;' % max(1, pts - TEXT_STEP_PTS)
			)
