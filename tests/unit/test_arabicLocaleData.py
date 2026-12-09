# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file is covered by the GNU General Public License, version 2 or later, as modified by the NVDA license.
# For full terms and any additional permissions, see the NVDA license file: https://github.com/nvaccess/nvda/blob/master/copying.txt

"""Regression tests for the Arabic locale data files.

These guard the data files themselves: a malformed line is only logged at runtime,
and a duplicated symbol identifier silently overrides the earlier definition.
"""

import os
import re
import unittest
from unittest import mock

from characterProcessing import SpeechSymbols, SymbolLevel

_AR_LOCALE_DIR = os.path.abspath(
	os.path.join(os.path.dirname(__file__), "..", "..", "source", "locale", "ar"),
)
_SYMBOLS_FILE = os.path.join(_AR_LOCALE_DIR, "symbols.dic")
_CHARACTER_DESCRIPTIONS_FILE = os.path.join(_AR_LOCALE_DIR, "characterDescriptions.dic")


def _readLines(fileName: str) -> list[str]:
	with open(fileName, encoding="utf-8-sig") as f:
		return [line.rstrip("\r\n") for line in f]


class TestArabicSymbolsDic(unittest.TestCase):
	def setUp(self):
		self.symbols = SpeechSymbols(_SYMBOLS_FILE)
		with mock.patch("characterProcessing.log") as self.logMock:
			self.symbols.load(_SYMBOLS_FILE)

	def test_loadsWithoutWarnings(self):
		"""Every line must parse, otherwise the symbol is silently ignored at runtime."""
		self.logMock.warning.assert_not_called()
		self.logMock.error.assert_not_called()

	def test_noDuplicateIdentifiers(self):
		"""A duplicated identifier overrides the earlier definition without any warning."""
		seen: set[str] = set()
		duplicates: set[str] = set()
		inSymbolsSection = False
		for line in _readLines(_SYMBOLS_FILE):
			if line.strip() == "symbols:":
				inSymbolsSection = True
				continue
			if not inSymbolsSection or not line.strip() or line.startswith("#"):
				continue
			identifier = line.split("\t")[0]
			if identifier in seen:
				duplicates.add(identifier)
			seen.add(identifier)
		self.assertEqual(duplicates, set())

	def test_arabicNumericSeparatorsAndMarkers(self):
		expectedLevels = {
			# Always replaced, so "50٪" is spoken as "50 بالمائة".
			"٪": SymbolLevel.NONE,
			# Always replaced, so "3٫14" is spoken as "3 فاصلة 14".
			"٫": SymbolLevel.NONE,
			# Only spoken when reading by character.
			"٬": SymbolLevel.CHAR,
			"٭": SymbolLevel.SOME,
		}
		for character, level in expectedLevels.items():
			with self.subTest(character=character):
				self.assertIn(character, self.symbols.symbols, "symbol is not defined")
				self.assertEqual(self.symbols.symbols[character].level, level)
				self.assertTrue(self.symbols.symbols[character].replacement)

	def test_replacementsAreArabic(self):
		"""A replacement containing Latin letters is spoken in English."""
		latinReplacements = {
			identifier: symbol.replacement
			for identifier, symbol in self.symbols.symbols.items()
			if symbol.replacement and re.search(r"[A-Za-z]", symbol.replacement)
		}
		self.assertEqual(latinReplacements, {})


class TestArabicCharacterDescriptions(unittest.TestCase):
	def setUp(self):
		self.entries: dict[str, list[str]] = {}
		self.duplicates: set[str] = set()
		for line in _readLines(_CHARACTER_DESCRIPTIONS_FILE):
			if not line.strip() or line.startswith("#"):
				continue
			parts = line.split("\t")
			self.assertGreater(len(parts), 1, f"can't parse line {line!r}")
			if parts[0] in self.entries:
				self.duplicates.add(parts[0])
			self.entries[parts[0]] = parts[1:]

	def test_noDuplicateEntries(self):
		self.assertEqual(self.duplicates, set())

	def test_arabicLetters(self):
		"""Letters without a description are sent to the synthesizer as raw characters."""
		for character in "ءؤئةى":
			with self.subTest(character=character):
				self.assertIn(character, self.entries)

	def test_arabicDiacritics(self):
		diacritics = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670"
		for character in diacritics:
			with self.subTest(codepoint=f"U+{ord(character):04X}"):
				self.assertIn(character, self.entries)

	def test_arabicIndicDigits(self):
		for digit in "٠١٢٣٤٥٦٧٨٩":
			with self.subTest(digit=digit):
				self.assertIn(digit, self.entries)
