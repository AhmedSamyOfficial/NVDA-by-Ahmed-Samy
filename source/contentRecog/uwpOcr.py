# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2017-2025 NV Access Limited, Cary-rowen
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""Recognition of text using the UWP OCR engine included in Windows 10 and later."""

from ctypes import (  # noqa: I001
	cast,
	POINTER,
)
import json
import unicodedata
from typing import Any
from winBindings.gdi32 import RGBQUAD
import NVDAHelper
from NVDAHelper.localWin10 import (
	uwpOcr_getLanguages,
	uwpOcr_initialize,
	uwpOcr_recognize,
	uwpOcr_terminate,
	uwpOcr_Callback as _uwpOcr_Callback,
)
from . import ContentRecognizer, LinesWordsResult
import config
import languageHandler
from utils import _deprecate

__getattr__ = _deprecate.handleDeprecations(
	_deprecate.MovedSymbol("uwpOcr_Callback", "NVDAHelper.localWin10"),
)


def getLanguages():
	"""Return the available recognition languages.
	@return: A list of language codes suitable to be passed to L{UwpOcr}'s constructor.
		These need to be normalized with L{languageHandler.normalizeLanguage}
		for use as NVDA language codes.
	@rtype: list of str
	"""
	langs = uwpOcr_getLanguages()
	return langs.split(";")[:-1]


def getInitialLanguage():
	"""Get the language to use the first time UWP OCR is used.
	The NVDA interface language is used if a matching OCR language is available.
	Otherwise, this falls back to the first available language.
	"""
	nvdaLang = languageHandler.getLanguage()
	ocrLangs = getLanguages()
	return _getInitialLanguage(nvdaLang, ocrLangs)


def _getInitialLanguage(nvdaLang, ocrLangs):
	# Try the full language code.
	for lang in ocrLangs:
		normLang = languageHandler.normalizeLanguage(lang)
		if nvdaLang == normLang:
			return lang
	# Try the language code without country.
	nvdaLangPrimary = nvdaLang.split("_", 1)[0]
	for lang in ocrLangs:
		# Don't need to normalize here because the primary code is
		# the same when normalized.
		if lang.startswith(nvdaLangPrimary):
			return lang
	# Fall back to the first OCR language.
	if len(ocrLangs) >= 1:
		return ocrLangs[0]
	raise LookupError("No UWP OCR languages installed")


def getConfigLanguage():
	"""Get the user's configured OCR language.
	If no language has been configured, choose an initial language
	and update the configuration.
	"""
	lang = config.conf["uwpOcr"]["language"]
	if lang:
		return lang
	initial = getInitialLanguage()
	config.conf["uwpOcr"]["language"] = initial
	return initial


#: Bidirectional character classes which mean a character belongs to right-to-left text.
_RTL_BIDI_CLASSES = frozenset(("R", "AL"))
#: Bidirectional character classes which mean a character belongs to left-to-right text.
_LTR_BIDI_CLASSES = frozenset(("L",))


def _isRightToLeftWord(word: dict[str, Any]) -> bool:
	"""Decide whether a single recognized word reads right-to-left.

	The decision is made from the word's own characters, so it works for any language,
	including mixed lines. Punctuation, digits and combining marks carry no direction
	and are ignored; when a word has no directional character at all it counts as
	left-to-right, which leaves it where the engine put it.
	"""
	for char in word["text"]:
		if unicodedata.bidirectional(char) in _RTL_BIDI_CLASSES:
			return True
	return False


def _isRightToLeftLine(words: list[dict[str, Any]]) -> bool:
	"""Decide whether a recognized line reads right-to-left.

	A line is right-to-left when most of its words are right-to-left, counted by word
	rather than by character so that a long left-to-right word such as a URL or a file
	name does not flip the direction of the line around it.
	"""
	rtlWords = 0
	ltrWords = 0
	for word in words:
		if _isRightToLeftWord(word):
			rtlWords += 1
		elif any(unicodedata.bidirectional(char) in _LTR_BIDI_CLASSES for char in word["text"]):
			ltrWords += 1
	return rtlWords > ltrWords


def _reorderLinesForReading(lines: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
	"""Put the words of every line into reading order.

	The UWP OCR engine reports the words of a line in visual order, left to right,
	whatever the direction of the text. For right-to-left text that is the reverse of
	reading order, so a screen reader would read Arabic lines backwards. Words of a
	right-to-left line are therefore sorted by their horizontal position, descending,
	which restores the order a reader would follow. Lines and the words of
	left-to-right lines are left exactly as the engine reported them, and the sort is
	stable, so words that share a position keep the engine's order.
	"""
	reordered: list[list[dict[str, Any]]] = []
	for line in lines:
		if len(line) > 1 and _isRightToLeftLine(line):
			line = sorted(line, key=lambda word: word["x"], reverse=True)
		reordered.append(line)
	return reordered


class UwpOcr(ContentRecognizer):
	@classmethod
	def _get_allowAutoRefresh(cls) -> bool:
		return config.conf["uwpOcr"]["autoRefresh"]

	@classmethod
	def _get_autoRefreshInterval(cls) -> int:
		return config.conf["uwpOcr"]["autoRefreshInterval"]

	@classmethod
	def _get_autoSayAllOnResult(cls) -> bool:
		return config.conf["uwpOcr"]["autoSayAllOnResult"]

	def getResizeFactor(self, width, height):
		# UWP OCR performs poorly with small images, so increase their size.
		if width < 100 or height < 100:
			return 4
		return 1

	def __init__(self, language=None):
		"""
		@param language: The language code of the desired recognition language,
			C{None} to use the user's configured language.
		"""
		if language:
			self.language = language
		else:
			self.language = getConfigLanguage()
		self._dll = NVDAHelper.getHelperLocalWin10Dll()

	def recognize(self, pixels, imgInfo, onResult):
		self._onResult = onResult

		@_uwpOcr_Callback
		def callback(result):
			# If self._onResult is None, recognition was cancelled.
			if self._onResult:
				if result:
					data = _reorderLinesForReading(json.loads(result))
					self._onResult(LinesWordsResult(data, imgInfo))
				else:
					self._onResult(RuntimeError("UWP OCR failed"))
			uwpOcr_terminate(self._handle)
			self._callback = None
			self._handle = None

		self._callback = callback
		self._handle = uwpOcr_initialize(self.language, callback)
		if not self._handle:
			onResult(RuntimeError("UWP OCR initialization failed"))
			return
		uwpOcr_recognize(
			self._handle,
			# pixels, as fetched from screenBitmap.captureImage is a 2d array of RGBQUAD values.
			# However uwpOcr_recognize expects a 1d array (pointer).
			# These are identical in memory, so we can just cast.
			cast(pixels, POINTER(RGBQUAD)),
			imgInfo.recogWidth,
			imgInfo.recogHeight,
		)

	def cancel(self):
		self._onResult = None
