/*
Code for C dll bridge to UWP OCR.
This file is a part of the NVDA project.
URL: http://www.nvaccess.org/
Copyright 2017 NV Access Limited.
    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License version 2.0, as published by
    the Free Software Foundation.
    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
This license can be found at:
http://www.gnu.org/licenses/old-licenses/gpl-2.0.html
*/

#include <winrt/Windows.Storage.Streams.h>
#include <winrt/Windows.Media.Ocr.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Globalization.h>
#include <winrt/Windows.Graphics.Imaging.h>
#include <winrt/Windows.Data.Json.h>
#include <winrt/Windows.Data.Pdf.h>
#include <winrt/Windows.Storage.h>
#include <windows.h>
#include <cstring>
#include <common/log.h>
#include "uwpOcr.h"

using namespace std;
using namespace winrt;
using namespace winrt::Windows::Storage::Streams;
using namespace winrt::Windows::Media::Ocr;
using namespace winrt::Windows::Foundation::Collections;
using namespace winrt::Windows::Globalization;
using namespace winrt::Windows::Graphics::Imaging;
using namespace winrt::Windows::Data::Json;
using namespace winrt::Windows::Data::Pdf;
using namespace winrt::Windows::Storage;

UwpOcr::UwpOcr(OcrEngine const& engine, uwpOcr_Callback callback) : engine(engine), callback(callback) { }

UwpOcr* __stdcall uwpOcr_initialize(const wchar_t* language, uwpOcr_Callback callback) {
	auto engine = OcrEngine::TryCreateFromLanguage(Language{ language });
	if (!engine) {
		return nullptr;
	}
	auto instance = new UwpOcr{ engine, callback };
	return instance;
}

void __stdcall uwpOcr_terminate(UwpOcr* instance) {
	delete instance;
}

//: The largest width or height, in pixels, that a PDF page is rendered at before recognition.
static const unsigned int MAX_RENDER_DIMENSION = 4000;

static hstring linesToJson(OcrResult const& result) {
	JsonArray jLines {};

	for (auto const& line : result.Lines()) {
		auto words = line.Words();
		JsonArray jWords {};

		for (auto const& word : words) {
			JsonObject jWord {};

			auto rect = word.BoundingRect();
			jWord.Insert(L"x", JsonValue::CreateNumberValue(rect.X));
			jWord.Insert(L"y", JsonValue::CreateNumberValue(rect.Y));
			jWord.Insert(L"width", JsonValue::CreateNumberValue(rect.Width));
			jWord.Insert(L"height", JsonValue::CreateNumberValue(rect.Height));
			jWord.Insert(L"text", JsonValue::CreateStringValue(word.Text()));
			jWords.Append(jWord);
		}
		jLines.Append(jWords);
	}
	return jLines.Stringify();
}

fire_and_forget UwpOcr::recognize(SoftwareBitmap bitmap) {
	// Ensure we catch all exceptions in this method,

	// as an unhandled exception causes std::terminate to get called, resulting in a crash.
	// See https://devblogs.microsoft.com/oldnewthing/20190320-00/?p=102345
	try {
		// Ensure that work is performed on a background thread.
		co_await resume_background();

		auto result = co_await engine.RecognizeAsync(bitmap);
		auto json = linesToJson(result);
		callback(json.c_str());
	} catch (hresult_error const& e) {
		LOG_ERROR(L"Error " << e.code() << L": " << e.message().c_str());
		callback(nullptr);
	} catch (...) {
		LOG_ERROR(L"Unexpected error in UwpOcr::recognize");
		callback(nullptr);
	}
}

void __stdcall uwpOcr_recognize(UwpOcr* instance, const RGBQUAD* image, unsigned int width, unsigned int height) {
	unsigned int numBytes = sizeof(RGBQUAD) * width * height;
	Buffer buf { numBytes };
	buf.Length(numBytes);
	BYTE* bytes = buf.data();
	memcpy(bytes, image, numBytes);
	auto sbmp = SoftwareBitmap::CreateCopyFromBuffer(buf, BitmapPixelFormat::Bgra8, width, height, BitmapAlphaMode::Ignore);
	instance->recognize(sbmp);
}

fire_and_forget recognizePdfPageAsync(
	hstring language,
	hstring path,
	unsigned int pageIndex,
	double renderScale,
	uwpOcr_PdfCallback callback
) {
	// Reported to the caller even if the page itself can not be recognized,
	// so that the pages that can be recognized are still read.
	unsigned int pageCount = 0;
	try {
		// Ensure that work is performed on a background thread.
		co_await resume_background();

		auto engine = OcrEngine::TryCreateFromLanguage(Language{ language });
		if (!engine) {
			LOG_ERROR(L"Unable to create an OCR engine for " << language.c_str());
			callback(0, pageIndex, nullptr);
			co_return;
		}

		auto file = co_await StorageFile::GetFileFromPathAsync(path);
		auto document = co_await PdfDocument::LoadFromFileAsync(file);
		pageCount = document.PageCount();
		if (pageIndex >= pageCount) {
			LOG_ERROR(L"Page " << pageIndex << L" is past the end of " << path.c_str());
			callback(pageCount, pageIndex, nullptr);
			co_return;
		}

		auto page = document.GetPage(pageIndex);
		auto pageSize = page.Size();
		auto width = static_cast<unsigned int>(pageSize.Width * renderScale);
		auto height = static_cast<unsigned int>(pageSize.Height * renderScale);
		if (width == 0 || height == 0) {
			LOG_ERROR(L"Page " << pageIndex << L" of " << path.c_str() << L" has no size");
			callback(pageCount, pageIndex, nullptr);
			co_return;
		}
		if (width > MAX_RENDER_DIMENSION || height > MAX_RENDER_DIMENSION) {
			auto factor = static_cast<double>(MAX_RENDER_DIMENSION) / (width > height ? width : height);
			width = static_cast<unsigned int>(width * factor);
			height = static_cast<unsigned int>(height * factor);
		}

		PdfPageRenderOptions options {};
		options.DestinationWidth(width);
		options.DestinationHeight(height);

		InMemoryRandomAccessStream stream {};
		co_await page.RenderToStreamAsync(stream, options);
		// The decoder reads from the start of the stream.
		stream.Seek(0);

		auto decoder = co_await BitmapDecoder::CreateAsync(stream);
		auto bitmap = co_await decoder.GetSoftwareBitmapAsync(BitmapPixelFormat::Bgra8, BitmapAlphaMode::Ignore);
		auto result = co_await engine.RecognizeAsync(bitmap);
		auto json = linesToJson(result);
		callback(pageCount, pageIndex, json.c_str());
	} catch (hresult_error const& e) {
		LOG_ERROR(L"Error recognizing page " << pageIndex << L" of " << path.c_str() << L": " << e.code() << L": " << e.message().c_str());
		callback(pageCount, pageIndex, nullptr);
	} catch (...) {
		LOG_ERROR(L"Unexpected error recognizing page " << pageIndex << L" of " << path.c_str());
		callback(pageCount, pageIndex, nullptr);
	}
}

void __stdcall uwpOcr_recognizePdfPage(
	const wchar_t* language,
	const wchar_t* path,
	unsigned int pageIndex,
	double renderScale,
	uwpOcr_PdfCallback callback
) {
	recognizePdfPageAsync(hstring{ language }, hstring{ path }, pageIndex, renderScale, callback);
}

// We use BSTR because we need the string to stay around until the caller is done with it
// but the caller then needs to free it.
// We can't just use malloc because the caller might be using a different CRT
// and calling malloc and free from different CRTs isn't safe.
BSTR __stdcall uwpOcr_getLanguages() {
	wstring langsStr;
	auto langs = OcrEngine::AvailableRecognizerLanguages();
	for (auto const& lang : langs) {
		langsStr += lang.LanguageTag();
		langsStr += L";";
	}
	return SysAllocString(langsStr.c_str());
}
