# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file is covered by the GNU General Public License, version 2 or later, as modified by the NVDA license.
# For full terms and any additional permissions, see the NVDA license file: https://github.com/nvaccess/nvda/blob/master/copying.txt

"""Unit tests for the Add-on Store date formatting helper."""

import unittest
from datetime import datetime
from unittest import mock

import winKernel
from addonStore.models.addon import _AddonStoreModel
from addonStore.models.dateFormat import formatDate


class TestFormatDate(unittest.TestCase):
	"""Dates in the Add-on Store must follow the user's regional format with the Gregorian calendar."""

	def test_usesUserDefaultLocaleAndShortDateFormat(self):
		"""Formatting goes through GetDateFormatEx for the user's own locale, not the C locale."""
		date = datetime(2026, 12, 9, 15, 30)  # noqa: DTZ001
		with mock.patch.object(winKernel, "GetDateFormatEx", return_value="09/12/2026") as getDateFormatEx:
			self.assertEqual(formatDate(date), "09/12/2026")
		getDateFormatEx.assert_called_once_with(
			winKernel.LOCALE_NAME_USER_DEFAULT,
			winKernel.DATE_SHORTDATE,
			date,
			None,
		)

	def test_shortDateFlagValue(self):
		"""DATE_SHORTDATE is defined by NVDA, as winBindings does not export it."""
		self.assertEqual(winKernel.DATE_SHORTDATE, 0x00000001)

	def test_publicationDateUsesFormatDate(self):
		"""The store model formats its publication date with the helper, not with strftime("%x")."""
		submissionTime = 1765296000000
		expectedDate = datetime.fromtimestamp(submissionTime // 1000)  # noqa: DTZ006
		model = object.__new__(_AddonStoreModel)
		object.__setattr__(model, "submissionTime", submissionTime)
		with mock.patch("addonStore.models.addon.formatDate", return_value="formatted") as formatDateMock:
			self.assertEqual(model.publicationDate, "formatted")
		formatDateMock.assert_called_once_with(expectedDate)

	def test_publicationDateIsNoneWithoutSubmissionTime(self):
		model = object.__new__(_AddonStoreModel)
		object.__setattr__(model, "submissionTime", None)
		self.assertIsNone(model.publicationDate)
