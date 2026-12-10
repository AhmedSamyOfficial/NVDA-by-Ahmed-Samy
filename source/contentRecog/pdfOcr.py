# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""Recognition of text in PDF documents with the Windows OCR engine.

Each page is rendered by nvdaHelperLocalWin10.dll using the PDF support built into Windows,
then recognized by the same OCR engine used for recognizing the screen. The recognized pages are
presented as a single result, in page order, with the words of every line in reading order.
"""

from __future__ import annotations

import json
import threading
from typing import TYPE_CHECKING

from logHandler import log
from NVDAHelper.localWin10 import uwpOcr_PdfCallback, uwpOcr_recognizePdfPage

from . import LinesWordsResult, RecogImageInfo
from .uwpOcr import _reorderLinesForReading, getConfigLanguage

if TYPE_CHECKING:
	from collections.abc import Callable, Sequence

#: How large a page is rendered, relative to its own size. 1.0 is 72 dpi;
#: 2.5 gives 180 dpi, which is comfortably above what the OCR engine needs.
DEFAULT_RENDER_SCALE = 2.5

#: Seconds to wait for a single page before giving up.
PAGE_TIMEOUT_SECONDS = 120.0

#: Template for the line that introduces each page in the result.
#: It is translated by the caller, which passes its own template.
PAGE_HEADER_TEMPLATE = "Page {page} of {total}"

#: Vertical distance between pages in the coordinates of the result.
#: The OCR engine never renders a page more than 4000 pixels tall,
#: so every page fits in a band of this height and no two pages overlap.
_PAGE_STRIDE = 4000

#: Whether a document is being recognized, so that a second request is refused.
_isRecognizing = False


class PdfOcrError(RuntimeError):
	"""Raised when a PDF file can not be read or recognized."""


def recognizePage(
	path: str,
	pageIndex: int,
	language: str | None = None,
	renderScale: float = DEFAULT_RENDER_SCALE,
	timeout: float = PAGE_TIMEOUT_SECONDS,
) -> tuple[int, list[list[dict]] | None]:
	"""Recognize a single page of a PDF file.

	@param path: The path of the PDF file.
	@param pageIndex: The zero based index of the page to recognize.
	@param language: The OCR language, or C{None} to use the configured one.
	@param renderScale: How large to render the page, relative to its own size.
	@param timeout: How many seconds to wait for the page.
	@return: The number of pages in the document, and the recognized lines,
		or C{None} if the page could not be recognized.
	@raise PdfOcrError: If the page is not recognized within the timeout.
	"""
	if language is None:
		language = getConfigLanguage()
	finished = threading.Event()
	pageCount = 0
	lines: list[list[dict]] | None = None

	@uwpOcr_PdfCallback
	def onResult(count: int, recognizedIndex: int, result: str | None) -> None:
		nonlocal pageCount, lines
		pageCount = count
		lines = json.loads(result) if result else None
		finished.set()

	uwpOcr_recognizePdfPage(language, path, pageIndex, renderScale, onResult)
	if not finished.wait(timeout):
		raise PdfOcrError(f"Timed out recognizing page {pageIndex + 1} of {path}")
	return pageCount, lines


def _headerLine(text: str, y: int) -> list[dict]:
	"""Build the line that introduces a page in the result, at the given vertical position."""
	return [{"x": 0, "y": y, "width": 1, "height": 1, "text": text}]


def buildResult(
	pages: Sequence[tuple[int, list[list[dict]] | None]],
	totalPages: int,
	pageHeader: str = PAGE_HEADER_TEMPLATE,
) -> LinesWordsResult:
	"""Build one recognition result from the recognized pages of a document.

	@param pages: Pairs of page index and recognized lines, in the order they should be read.
		The lines of a page may be C{None} if that page could not be recognized.
	@param totalPages: The number of pages in the document.
	@param pageHeader: A template for the line that introduces each page.
	"""
	lines: list[list[dict]] = []
	for pageIndex, pageLines in pages:
		pageTop = pageIndex * _PAGE_STRIDE
		lines.append(_headerLine(pageHeader.format(page=pageIndex + 1, total=totalPages), pageTop))
		if pageLines:
			# The engine reports the words of a line in visual order; restore reading order.
			for line in _reorderLinesForReading(pageLines):
				for word in line:
					# Give every page its own band of the result, so that pages never overlap.
					word["y"] += pageTop
				lines.append(line)
	imageInfo = RecogImageInfo(0, 0, _PAGE_STRIDE, _PAGE_STRIDE * max(totalPages, 1), 1)
	return LinesWordsResult(lines, imageInfo)


def recognizeDocument(
	path: str,
	language: str | None = None,
	pageHeader: str = PAGE_HEADER_TEMPLATE,
	renderScale: float = DEFAULT_RENDER_SCALE,
	onProgress: Callable[[int, int], None] | None = None,
) -> LinesWordsResult:
	"""Recognize every page of a PDF file, in page order.

	@param path: The path of the PDF file.
	@param language: The OCR language, or C{None} to use the configured one.
	@param pageHeader: A template for the line that introduces each page.
	@param renderScale: How large to render each page, relative to its own size.
	@param onProgress: Called with the number of the page recognized and the page count.
	@raise PdfOcrError: If the file can not be read.
	"""
	pages: list[tuple[int, list[list[dict]] | None]] = []
	totalPages = 0
	pageIndex = 0
	while True:
		pageCount, pageLines = recognizePage(path, pageIndex, language, renderScale)
		if pageCount == 0:
			raise PdfOcrError(f"Unable to read {path}")
		totalPages = pageCount
		pages.append((pageIndex, pageLines))
		if onProgress:
			onProgress(pageIndex + 1, totalPages)
		pageIndex += 1
		if pageIndex >= totalPages:
			break
	return buildResult(pages, totalPages, pageHeader)


def recognizePdfFileInteractively() -> None:
	"""Ask the user for a PDF file, recognize it in the background, and present the result."""
	global _isRecognizing
	import gui
	import ui
	import wx

	if _isRecognizing:
		# Translators: Reported when a PDF file is already being recognized.
		ui.message(_("Already recognizing a PDF file"))
		return
	# Translators: The title of the dialog used to choose a PDF file to recognize.
	title = _("Choose a PDF file to recognize")
	with wx.FileDialog(
		gui.mainFrame,
		title,
		# Translators: The file type filter of the dialog used to choose a PDF file to recognize.
		wildcard=_("PDF files (*.pdf)|*.pdf"),
		style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
	) as dialog:
		if dialog.ShowModal() != wx.ID_OK:
			return
		path = dialog.GetPath()
	# Translators: Reported when recognition of a PDF file begins.
	ui.message(_("Recognizing"))
	_isRecognizing = True
	threading.Thread(target=_recognizeInBackground, args=(path,), daemon=True).start()


def _recognizeInBackground(path: str) -> None:
	global _isRecognizing
	import queueHandler

	try:
		# Translators: The line that introduces each page in the result of recognizing a PDF file.
		pageHeader = _("Page {page} of {total}")
		result = recognizeDocument(path, pageHeader=pageHeader, onProgress=_reportProgress)
	except Exception as e:  # noqa: BLE001 - any failure must be reported to the user, not raised in a thread
		log.error(f"Unable to recognize the PDF file {path}: {e}")
		queueHandler.queueFunction(queueHandler.eventQueue, _reportFailure)
		return
	finally:
		_isRecognizing = False
	queueHandler.queueFunction(queueHandler.eventQueue, _showResult, result)


def _reportProgress(page: int, total: int) -> None:
	import queueHandler
	import ui

	if page == total or page % 5 == 0:
		queueHandler.queueFunction(
			queueHandler.eventQueue,
			ui.message,
			# Translators: Reported while a PDF file is being recognized, giving the page reached.
			_("Page {page} of {total}").format(page=page, total=total),
		)


def _reportFailure() -> None:
	import ui

	# Translators: Reported when a PDF file could not be recognized.
	ui.message(_("Unable to recognize the PDF file"))


def _showResult(result: LinesWordsResult) -> None:
	import config  # noqa: I001
	from . import recogUi

	obj = recogUi.RecogResultNVDAObject(result=result)
	obj._shouldSayAllOnFirstFocus = config.conf["uwpOcr"]["autoSayAllOnResult"]
	obj.setFocus()
