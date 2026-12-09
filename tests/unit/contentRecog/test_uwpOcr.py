# tests/unit/contentRecog/test_uwpOcr.py
# A part of NonVisual Desktop Access (NVDA)
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.
# Copyright (C) 2017 NV Access Limited

"""Unit tests for the contentRecog.uwpOcr module."""

import ctypes  # noqa: I001
import json
import unittest
from unittest.mock import patch
from contentRecog import RecogImageInfo, uwpOcr


class TestGetInitialLanguage(unittest.TestCase):
	LANGS = ["de-DE", "en-US"]  # noqa: RUF012

	def test_fullLangFullMatch(self):
		actual = uwpOcr._getInitialLanguage("en_US", self.LANGS)
		self.assertEqual(actual, "en-US")

	def test_primaryLangPrimaryMatch(self):
		actual = uwpOcr._getInitialLanguage("en", self.LANGS)
		self.assertEqual(actual, "en-US")

	def test_fullLangPrimaryMatch(self):
		actual = uwpOcr._getInitialLanguage("en_AU", self.LANGS)
		self.assertEqual(actual, "en-US")

	def test_fullLangNoMatch(self):
		"""Test fall back to first available language if no match."""
		actual = uwpOcr._getInitialLanguage("it_IT", self.LANGS)
		self.assertEqual(actual, "de-DE")

	def test_primaryLangNoMatch(self):
		"""Test fall back to first available language if no match."""
		actual = uwpOcr._getInitialLanguage("it", self.LANGS)
		self.assertEqual(actual, "de-DE")


def _word(text: str, x: int) -> dict:
	"""Build a word in the format the UWP OCR engine reports."""
	return {"x": x, "y": 0, "width": 10, "height": 10, "text": text}


class TestWordAndLineDirection(unittest.TestCase):
	"""The direction of a word or line is decided from its own characters."""

	def test_arabicWordIsRightToLeft(self):
		self.assertTrue(uwpOcr._isRightToLeftWord(_word("مرحبا", 0)))

	def test_arabicWordWithDiacriticsIsRightToLeft(self):
		self.assertTrue(uwpOcr._isRightToLeftWord(_word("مَرْحَبًا", 0)))

	def test_latinWordIsNotRightToLeft(self):
		self.assertFalse(uwpOcr._isRightToLeftWord(_word("NVDA", 0)))

	def test_wordWithNoDirectionalCharacterIsNotRightToLeft(self):
		"""Digits and punctuation carry no direction, so they leave a word where the engine put it."""
		for text in ("2026", "12/09", "،", "12:30"):
			with self.subTest(text=text):
				self.assertFalse(uwpOcr._isRightToLeftWord(_word(text, 0)))

	def test_arabicLineIsRightToLeft(self):
		line = [_word("NVDA", 10), _word("في", 60), _word("بكم", 80), _word("مرحبا", 110)]
		self.assertTrue(uwpOcr._isRightToLeftLine(line))

	def test_latinLineIsNotRightToLeft(self):
		self.assertFalse(uwpOcr._isRightToLeftLine([_word("Hello", 10), _word("world", 60)]))

	def test_numericLineIsNotRightToLeft(self):
		self.assertFalse(uwpOcr._isRightToLeftLine([_word("2026", 10), _word("12", 60)]))

	def test_arabicLineWithOneLatinWordIsRightToLeft(self):
		"""A single Latin word in an Arabic sentence does not flip the direction of the line."""
		line = [_word("https://example.com", 10), _word("في", 60), _word("هذا", 80), _word("الرابط", 110)]
		self.assertTrue(uwpOcr._isRightToLeftLine(line))

	def test_singleArabicWordLineIsRightToLeft(self):
		self.assertTrue(uwpOcr._isRightToLeftLine([_word("مرحبا", 10)]))


class TestReorderLinesForReading(unittest.TestCase):
	"""The words of a right-to-left line are restored to reading order."""

	def test_arabicLineIsReversed(self):
		# The engine reports the words of this line left to right: "NVDA في بكم مرحبا".
		line = [_word("NVDA", 10), _word("في", 60), _word("بكم", 80), _word("مرحبا", 110)]
		reordered = uwpOcr._reorderLinesForReading([line])
		self.assertEqual([word["text"] for word in reordered[0]], ["مرحبا", "بكم", "في", "NVDA"])

	def test_latinLineIsUnchanged(self):
		line = [_word("Hello", 10), _word("world", 60)]
		reordered = uwpOcr._reorderLinesForReading([line])
		self.assertEqual(reordered, [line])

	def test_numericLineIsUnchanged(self):
		line = [_word("12", 10), _word("09", 60), _word("2026", 80)]
		reordered = uwpOcr._reorderLinesForReading([line])
		self.assertEqual(reordered, [line])

	def test_wordPositionsAreKept(self):
		"""Reordering changes the order of the words, never where they are on screen."""
		line = [_word("بكم", 80), _word("مرحبا", 110)]
		reordered = uwpOcr._reorderLinesForReading([line])
		self.assertEqual([(word["text"], word["x"]) for word in reordered[0]], [("مرحبا", 110), ("بكم", 80)])

	def test_emptyLineIsUnchanged(self):
		self.assertEqual(uwpOcr._reorderLinesForReading([[]]), [[]])

	def test_singleWordLineIsUnchanged(self):
		line = [_word("مرحبا", 10)]
		self.assertEqual(uwpOcr._reorderLinesForReading([line]), [line])

	def test_linesKeepTheirOrder(self):
		"""Only the words within a line are reordered; the lines themselves stay as recognized."""
		first = [_word("في", 60), _word("مرحبا", 110)]
		second = [_word("Hello", 10), _word("world", 60)]
		reordered = uwpOcr._reorderLinesForReading([first, second])
		self.assertEqual([line[0]["text"] for line in reordered], ["مرحبا", "Hello"])


class TestRecognizeOrder(unittest.TestCase):
	"""The text handed to the caller of recognize is in reading order."""

	def _recognize(self, data: list) -> object:
		"""Run recognize against a fake engine which reports the given data, and return the result."""
		imgInfo = RecogImageInfo(0, 0, 100, 100, 1)
		results = []
		captured = {}

		def fakeInitialize(language, callback):
			captured["callback"] = callback
			return 1

		def fakeRecognize(handle, pixels, width, height):
			captured["callback"](json.dumps(data))

		ocr = object.__new__(uwpOcr.UwpOcr)
		ocr.language = "ar-SA"
		with (
			patch.object(uwpOcr, "_uwpOcr_Callback", lambda func: func),
			patch.object(uwpOcr, "uwpOcr_initialize", fakeInitialize),
			patch.object(uwpOcr, "uwpOcr_recognize", fakeRecognize),
			patch.object(uwpOcr, "uwpOcr_terminate", lambda handle: None),
		):
			ocr.recognize((ctypes.c_char * 4)(), imgInfo, results.append)
		self.assertEqual(len(results), 1, "recognize should report exactly one result")
		return results[0]

	def test_arabicLineIsReportedInReadingOrder(self):
		result = self._recognize(
			[[_word("NVDA", 10), _word("في", 60), _word("بكم", 80), _word("مرحبا", 110)]],
		)
		self.assertEqual(result.text, "مرحبا بكم في NVDA\n")

	def test_wordOffsetsFollowTheReadingOrder(self):
		result = self._recognize(
			[[_word("NVDA", 10), _word("في", 60), _word("بكم", 80), _word("مرحبا", 110)]],
		)
		self.assertEqual([word.offset for word in result.words], [0, 6, 10, 13])

	def test_wordCoordinatesStillPointAtTheWords(self):
		"""Reordering must not move words on screen: the first word read is the rightmost one."""
		result = self._recognize(
			[[_word("NVDA", 10), _word("في", 60), _word("بكم", 80), _word("مرحبا", 110)]],
		)
		self.assertEqual([word.left for word in result.words], [110, 80, 60, 10])

	def test_latinLineIsReportedAsRecognized(self):
		result = self._recognize([[_word("Hello", 10), _word("world", 60)]])
		self.assertEqual(result.text, "Hello world\n")

	def test_mixedDocumentKeepsEachLineInItsOwnDirection(self):
		result = self._recognize(
			[
				[_word("NVDA", 10), _word("في", 60), _word("مرحبا", 110)],
				[_word("Hello", 10), _word("world", 60)],
			],
		)
		self.assertEqual(result.text, "مرحبا في NVDA\nHello world\n")

	def test_emptyRecognitionIsReportedAsEmptyText(self):
		result = self._recognize([])
		self.assertEqual(result.text, "")
