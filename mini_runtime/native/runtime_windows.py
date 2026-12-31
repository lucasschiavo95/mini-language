"""C helpers for the texts and the errors of Windows, which the parts of the runtime that call the system need."""

SOURCE = r"""
#ifdef _WIN32
#include <windows.h>
#include <shellapi.h>
#ifdef _MSC_VER
#pragma comment(lib, "shell32.lib")
#endif
static wchar_t *text_wide(const char *text) {
    int size = MultiByteToWideChar(CP_UTF8, 0, text, -1, NULL, 0);
    if (size <= 0) stop("Falha ao converter um texto para o Windows");
    wchar_t *wide = mini_alloc((size_t)size * sizeof(wchar_t));
    MultiByteToWideChar(CP_UTF8, 0, text, -1, wide, size);
    return wide;
}
/* Return NULL when the text is not valid Unicode. */
static const char *wide_text(const wchar_t *wide) {
    int size = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide, -1, NULL, 0, NULL, NULL);
    if (size <= 0) return NULL;
    char *text = mini_alloc((size_t)size);
    WideCharToMultiByte(CP_UTF8, 0, wide, -1, text, size, NULL, NULL);
    return text;
}
#endif
"""


def windows_runtime():
    return SOURCE
