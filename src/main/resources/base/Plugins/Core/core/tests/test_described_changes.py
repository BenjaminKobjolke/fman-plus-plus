from core.described_changes import (
	ChangeOperation, ChangeOperationType, DescribeChangesRequest, DescribedChanges,
	DescribedItem
)
from core.fman_api_models import FmanApiError
from unittest import TestCase


class DescribedChangesTest(TestCase):
	def test_request_serializes_file_metadata(self):
		request = DescribeChangesRequest(
			'Prefix each name', '2026-12-26 14:03:11', 'trip', 'backup',
			(DescribedItem('fête.jpg', False, 1234, '2026-01-15 14:30:22'),)
		)

		self.assertEqual({
			'message': 'Prefix each name',
			'current_time': '2026-12-26 14:03:11',
			'folder_name': 'trip',
			'other_folder_name': 'backup',
			'items': [{
				'name': 'fête.jpg', 'is_directory': False, 'size_bytes': 1234,
				'modified_at': '2026-01-15 14:30:22'
			}]
		}, request.to_json())

	def test_request_serializes_nullable_fields(self):
		request = DescribeChangesRequest(
			'Move the folder', '2026-12-26 14:03:11', 'trip', None,
			(DescribedItem('photos', True, None, None),)
		)

		self.assertEqual({
			'message': 'Move the folder',
			'current_time': '2026-12-26 14:03:11',
			'folder_name': 'trip',
			'other_folder_name': None,
			'items': [{
				'name': 'photos', 'is_directory': True, 'size_bytes': None,
				'modified_at': None
			}]
		}, request.to_json())

	def test_parses_each_operation_type(self):
		for kind, target, other_pane in (
			(ChangeOperationType.COPY, 'backup/a.jpg', True),
			(ChangeOperationType.DELETE, None, False),
			(ChangeOperationType.MOVE, 'documents/a.jpg', True),
			(ChangeOperationType.RENAME, 'new.jpg', False)
		):
			with self.subTest(kind=kind):
				row = {
					'type': kind.value, 'from': 'a.jpg', 'to': target,
					'other_pane': other_pane
				}
				self.assertEqual(
					ChangeOperation(kind, 'a.jpg', target, other_pane),
					ChangeOperation.from_json(row)
				)

	def test_rejects_malformed_operations(self):
		rename = _rename_row()
		for row in (
			None, {**rename, 'type': 'future-operation'},
			{**rename, 'type': ['rename']},
			{key: value for key, value in rename.items() if key != 'from'},
			{**rename, 'from': 12}, {**rename, 'to': None},
			{**rename, 'other_pane': 0}, {**rename, 'type': 'delete'}
		):
			with self.subTest(row=row):
				self.assertIsNone(ChangeOperation.from_json(row))

	def test_keeps_valid_rows_in_answer_order(self):
		rename = _rename_row()
		delete = {'type': 'delete', 'from': 'b.tmp', 'to': None, 'other_pane': False}

		self.assertEqual(DescribedChanges((
			ChangeOperation(ChangeOperationType.RENAME, 'a.jpg', 'new.jpg', False),
			ChangeOperation(ChangeOperationType.DELETE, 'b.tmp', None, False)
		), None), DescribedChanges.from_json({
			'id': 789, 'message': None,
			'operations': [rename, {**rename, 'type': 'future-operation'}, delete]
		}))

	def test_keeps_message_when_there_are_no_operations(self):
		self.assertEqual(
			DescribedChanges((), 'Choose a name.'),
			DescribedChanges.from_json({'operations': [], 'message': 'Choose a name.'})
		)

	def test_requires_an_operation_list(self):
		for data in ({}, {'operations': None}, {'operations': {}}):
			with self.subTest(data=data), self.assertRaisesRegex(
				FmanApiError, 'operations must be a list'
			):
				DescribedChanges.from_json(data)

	def test_rejects_an_invalid_answer_shape(self):
		for data in ([], {'operations': [], 'message': 12}):
			with self.subTest(data=data), self.assertRaises(FmanApiError):
				DescribedChanges.from_json(data)


def _rename_row():
	return {'type': 'rename', 'from': 'a.jpg', 'to': 'new.jpg', 'other_pane': False}
