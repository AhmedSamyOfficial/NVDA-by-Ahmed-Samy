# A part of NonVisual Desktop Access (NVDA)
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.
# Copyright (C) 2026 NV Access Limited.

"""Unit tests for the position of table cells in the PowerPoint appModule."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from appModules import powerpnt


class FakeTable:
	"""A table as the appModule sees it, without PowerPoint running."""

	rowCount = 3
	columnCount = 4
	windowHandle = 42
	ppObject = SimpleNamespace(ID=7)


def _makeCell(rowNumber=2, columnNumber=3, table=None):
	"""Build a table cell without starting PowerPoint."""
	cell = powerpnt.TableCell.__new__(powerpnt.TableCell)
	cell.rowNumber = rowNumber
	cell.columnNumber = columnNumber
	cell.table = table if table is not None else FakeTable()
	return cell


def _makeFrame(cell):
	"""Build the text frame that gets focus inside a table cell."""
	frame = powerpnt.TableCellTextFrame.__new__(powerpnt.TableCellTextFrame)
	frame.parent = cell
	return frame


class TestPresentationalColumnNumber(unittest.TestCase):
	"""The column number that is presented follows the direction the table is read in."""

	def test_leftToRightKeepsTheLogicalNumber(self):
		self.assertEqual(powerpnt._getPresentationalColumnNumber(2, 4, False), 2)

	def test_rightToLeftCountsFromTheRight(self):
		self.assertEqual(powerpnt._getPresentationalColumnNumber(1, 4, True), 4)
		self.assertEqual(powerpnt._getPresentationalColumnNumber(2, 4, True), 3)
		self.assertEqual(powerpnt._getPresentationalColumnNumber(4, 4, True), 1)


class TestTableCell(unittest.TestCase):
	def test_cellReportsTheSizeAndIdentityOfItsTable(self):
		cell = _makeCell()
		self.assertEqual(cell.rowCount, 3)
		self.assertEqual(cell.columnCount, 4)
		self.assertEqual(cell.tableID, (42, 7))

	@patch.object(powerpnt, "_isRightToLeftTable", return_value=True)
	def test_rightToLeftTablePresentsTheColumnFromTheRight(self, isRightToLeft):
		cell = _makeCell(columnNumber=1)
		self.assertEqual(cell.presentationalColumnNumber, 4)

	@patch.object(powerpnt, "_isRightToLeftTable", return_value=False)
	def test_leftToRightTablePresentsTheLogicalColumn(self, isRightToLeft):
		cell = _makeCell(columnNumber=1)
		self.assertEqual(cell.presentationalColumnNumber, 1)


class TestTableCellTextFrame(unittest.TestCase):
	"""The object that gets focus inside a table cell reports the position of that cell."""

	def test_frameReportsThePositionOfItsCell(self):
		frame = _makeFrame(_makeCell())
		self.assertEqual(frame.rowNumber, 2)
		self.assertEqual(frame.columnNumber, 3)
		self.assertEqual(frame.rowCount, 3)
		self.assertEqual(frame.columnCount, 4)
		self.assertEqual(frame.tableID, (42, 7))

	@patch.object(powerpnt, "_isRightToLeftTable", return_value=True)
	def test_framePresentsTheColumnNumberForItsTableDirection(self, isRightToLeft):
		frame = _makeFrame(_makeCell(columnNumber=1))
		self.assertEqual(frame.presentationalColumnNumber, 4)

	def test_frameOutsideATableReportsNoPosition(self):
		frame = powerpnt.TableCellTextFrame.__new__(powerpnt.TableCellTextFrame)
		frame.parent = object()
		for attribute in (
			"rowNumber",
			"columnNumber",
			"rowCount",
			"columnCount",
			"tableID",
			"presentationalColumnNumber",
		):
			with self.subTest(attribute=attribute), self.assertRaises(NotImplementedError):
				getattr(frame, attribute)
