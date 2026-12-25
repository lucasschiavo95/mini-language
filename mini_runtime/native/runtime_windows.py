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
/* The message of Python for an error of Windows. */
static const char *system_error(DWORD code, const char *path) {
    wchar_t *wide = NULL;
    DWORD size = FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, code,
                                MAKELANGID(LANG_NEUTRAL, SUBLANG_DEFAULT), (LPWSTR)&wide, 0, NULL);
    while (size && (wide[size - 1] <= L' ' || wide[size - 1] == L'.')) wide[--size] = 0;
    const char *detail = size ? wide_text(wide) : NULL;
    LocalFree(wide);
    const char *text = text_add(text_add("[WinError ", integer_text((int64_t)code)), text_add("] ", detail ? detail : "erro desconhecido"));
    return path ? text_add(text_add(text, ": "), text_repr(path)) : text;
}
#endif
"""


def windows_runtime():
    return SOURCE
