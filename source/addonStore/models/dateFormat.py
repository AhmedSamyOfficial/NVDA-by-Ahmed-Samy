# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file is covered by the GNU General Public License, version 2 or later, as modified by the NVDA license.
# For full terms and any additional permissions, see the NVDA license file: https://github.com/nvaccess/nvda/blob/master/copying.txt

"""Date formatting for the Add-on Store."""

from datetime import datetime

import winKernel


def formatDate(date: datetime) -> str:
	"""Formats a date for display, using the user's regional format with the Gregorian calendar.

	``datetime.strftime("%x")`` follows the C locale of the process, which NVDA sets from the
	interface language. For some languages that locale selects a non Gregorian calendar
	(for example Umm al-Qura for Arabic), even when Windows itself is set to Gregorian.
	``GetDateFormatEx`` with ``LOCALE_NAME_USER_DEFAULT`` follows the user's own regional
	settings instead, matching what NVDA reports for NVDA+f12.
	"""
	return winKernel.GetDateFormatEx(
		winKernel.LOCALE_NAME_USER_DEFAULT,
		winKernel.DATE_SHORTDATE,
		date,
		None,
  )
