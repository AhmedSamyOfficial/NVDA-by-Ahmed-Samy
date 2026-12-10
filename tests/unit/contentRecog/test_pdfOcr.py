# A part of NonVisual Desktop Access (NVDA)
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.
# Copyright (C) 2026 NV Access Limited

"""Unit tests for the contentRecog.pdfOcr module."""

import unittest  # noqa: I001
from unittest.mock import patch
from contentRecog import pdfOcr


def _word(text: str, x: int) -> dict:
	"""Build a word in the format the OCR engine reports."""
	return {"x": x, "y": 0, "width": 10, "height": 10, "text": text}


class TestBuildResult(unittest.TestCase):
	"""The result of recognizing a document is built from its pages, in page order."""

	def test_pagesAreInOrder(self):
		pages = [
			(0, [[_word("بكم", 80), _word("مرحبا", 110)]]),
			(1, [[_word("Hello", 10), _word("world", 60)]]),
		]
		result = pdfOcr.buildResult(pages, 2)
		self.assertEqual(result.text, "Page 1 of 2\nمرحبا بكم\nPage 2 of 2\nHello world\n")

	def test_pageHeaderTemplateIsUsed(self):
		"""The caller supplies the template, so that the page headers can be translated."""
		result = pdfOcr.buildResult([(0, None)], 1, pageHeader="صفحة {page} من {total}")
		self.assertEqual(result.text, "صفحة 1 من 1\n")

	def test_pageThatCouldNotBeRecognizedIsStillAnnounced(self):
		result = pdfOcr.buildResult([(0, None), (1, [[_word("Hello", 10)]])], 2)
		self.assertEqual(result.text, "Page 1 of 2\nPage 2 of 2\nHello\n")

	def test_rightToLeftPageIsReadInReadingOrder(self):
		pages = [(0, [[_word("NVDA", 10), _word("في", 60), _word("مرحبا", 110)]])]
		result = pdfOcr.buildResult(pages, 1)
		self.assertEqual(result.text, "Page 1 of 1\nمرحبا في NVDA\n")

	def test_everyPageHasItsOwnBand(self):
		"""Pages are laid out one below the other, so that the words of two pages never overlap."""
		result = pdfOcr.buildResult([(0, [[_word("Hello", 10)]]), (1, [[_word("world", 10)]])], 2)
		# One word for each page header, and one word for the single line of each page.
		self.assertEqual(len(result.words), 4)
		self.assertLess(result.words[1].top, pdfOcr._PAGE_STRIDE)
		self.assertGreaterEqual(result.words[3].top, pdfOcr._PAGE_STRIDE)
		self.assertEqual(result.imageInfo.recogHeight, 2 * pdfOcr._PAGE_STRIDE)

	def test_emptyDocument(self):
		self.assertEqual(pdfOcr.buildResult([], 0).text, "")


class TestRecognizeDocument(unittest.TestCase):
	"""Every page of the document is recognized, and progress is reported."""

	def _patchPages(self, pages: dict):
		"""Make recognizePage return the given (pageCount, lines) for each page index."""

		def fake(path, pageIndex, language=None, renderScale=None):
			return pages[pageIndex]

		return patch.object(pdfOcr, "recognizePage", fake)

	def test_readsEveryPage(self):
		pages = {0: (2, [[_word("مرحبا", 10)]]), 1: (2, [[_word("Hello", 10)]])}
		with self._patchPages(pages):
			result = pdfOcr.recognizeDocument("document.pdf")
		self.assertEqual(result.text, "Page 1 of 2\nمرحبا\nPage 2 of 2\nHello\n")

	def test_progressIsReportedForEveryPage(self):
		reported = []
		with self._patchPages({0: (2, None), 1: (2, None)}):
			pdfOcr.recognizeDocument(
				"document.pdf",
				onProgress=lambda page, total: reported.append((page, total)),
			)
		self.assertEqual(reported, [(1, 2), (2, 2)])

	def test_unreadableFileRaises(self):
		with self._patchPages({0: (0, None)}), self.assertRaises(pdfOcr.PdfOcrError):
			pdfOcr.recognizeDocument("document.pdf")

	def test_pageCountIsTakenFromTheFirstPage(self):
		"""The document is read to the end even when a later page fails."""
		with self._patchPages({0: (3, None), 1: (3, None), 2: (3, None)}):
			result = pdfOcr.recognizeDocument("document.pdf")
		self.assertEqual(result.text, "Page 1 of 3\nPage 2 of 3\nPage 3 of 3\n")
