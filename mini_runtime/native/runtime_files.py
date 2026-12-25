"""C runtime of the functions that read, write and look for files. Only programs that use them receive it."""

SOURCE = r"""
#include <errno.h>
#include <sys/types.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <windows.h>
#endif

/* The path as the VM writes it: without repeated separators, "." or a separator at the end. */
static const char *path_clean(const char *path) {
#ifdef _WIN32
    const char separator = '\\';
#else
    const char separator = '/';
#endif
    size_t start = path_drive(path), size = strlen(path);
    char *text = mini_alloc(size + 3), *out = text;
    (((MiniAllocation *)text) - 1)->info.scan = false;
    for (size_t i = 0; i < start; ++i) *out++ = path_separator(path[i]) ? separator : path[i];
    const char *at = path + start;
    if (path_separator(*at) || start > 2) *out++ = separator;
#ifndef _WIN32
    if (at[0] == '/' && at[1] == '/' && at[2] != '/') *out++ = separator;
#endif
    for (bool first = true; *at;) {
        const char *end = at;
        while (*end && !path_separator(*end)) ++end;
        size_t width = (size_t)(end - at);
        if (width && !(width == 1 && *at == '.')) {
            if (!first) *out++ = separator;
            memcpy(out, at, width); out += width; first = false;
        }
        at = *end ? end + 1 : end;
    }
    if (out == text) *out++ = '.';
    *out = 0;
    return text;
}
/* The message of Python for an error of the system. */
static const char *file_error(int number, const char *path) {
    const char *text = text_add(text_add("[Errno ", integer_text(number)), text_add("] ", strerror(number)));
    return path ? text_add(text_add(text, ": "), text_repr(path)) : text;
}
static void file_fail(int number, const char *path) { fail(text_add("Falha de arquivo: ", file_error(number, path))); }
#ifdef _WIN32
static wchar_t *path_wide(const char *path) {
    int size = MultiByteToWideChar(CP_UTF8, 0, path, -1, NULL, 0);
    if (size <= 0) stop("Falha ao converter um caminho");
    wchar_t *wide = mini_alloc((size_t)size * sizeof(wchar_t));
    MultiByteToWideChar(CP_UTF8, 0, path, -1, wide, size);
    return wide;
}
#endif
static FILE *file_open(const char *path, bool writes) {
#ifdef _WIN32
    return _wfopen(path_wide(path), writes ? L"wb" : L"rb");
#else
    return fopen(path, writes ? "wb" : "rb");
#endif
}
/* Tell whether something exists: anything, a regular file or a directory. */
static bool path_is(const char *path, int kind) {
#ifdef _WIN32
    struct _stat64 info;
    return !_wstat64(path_wide(path), &info) && (kind == 0 || (info.st_mode & _S_IFMT) == (kind == 'f' ? _S_IFREG : _S_IFDIR));
#else
    struct stat info;
    return !stat(path, &info) && (kind == 0 || (kind == 'f' ? S_ISREG(info.st_mode) : S_ISDIR(info.st_mode)));
#endif
}
static bool file_exists(const char *path) { return path_is(path_clean(path), 0); }
static bool file_is_file(const char *path) { return path_is(path_clean(path), 'f'); }
/* Return the text of a file, or NULL and the reason. Every end of line becomes \n. */
static const char *file_read(const char *path, bool *system, const char **reason) {
    size_t used = 0, size = 4096, got, kept = 0;
    FILE *file = file_open(path, false);
    *system = true;
    if (!file) { *reason = file_error(errno, path); return NULL; }
#ifndef _WIN32
    if (path_is(path, 'd')) { fclose(file); *reason = file_error(EISDIR, path); return NULL; }
#endif
    char *text = mini_alloc(size);
    bool null = false; /* A device such as /dev/zero would never end. */
    while (!null && (got = fread(text + used, 1, size - used, file)) != 0) {
        null = memchr(text + used, 0, got) != NULL;
        if ((used += got) < size) continue;
        if (size > SIZE_MAX / 2) { fclose(file); too_long(); }
        text = mini_resize(text, size *= 2);
    }
    int number = errno;
    bool failed = ferror(file) != 0;
    fclose(file);
    if (failed) { *reason = file_error(number, NULL); return NULL; }
    *system = false;
    if (null) { *reason = "O arquivo tem um caractere nulo, que o backend C não aceita"; return NULL; }
    if (!text_valid((const unsigned char *)text, used)) { *reason = "O arquivo não está em UTF-8"; return NULL; }
    for (size_t i = 0; i < used; ++i) {
        if (text[i] == '\r' && i + 1 < used && text[i + 1] == '\n') continue;
        text[kept++] = text[i] == '\r' ? '\n' : text[i];
    }
    const char *result = text_piece(text, kept);
    mini_free(text);
    return result;
}
static const char *read_text(const char *path) {
    bool system; const char *reason, *text = file_read(path, &system, &reason);
    if (!text) fail(system ? text_add("Falha de arquivo: ", reason) : reason);
    return text;
}
static MiniVariant *try_read_text(const char *path) {
    bool system; const char *reason, *text = file_read(path, &system, &reason);
    MiniValue value = {0};
    value.s = text ? text : reason;
    return variant_new(text ? 2 : 3, value);
}
static bool write_text(const char *path, const char *text) {
    path = path_clean(path);
    FILE *file = file_open(path, true);
    if (!file) file_fail(errno, path);
    size_t size = strlen(text);
    bool done = fwrite(text, 1, size, file) == size;
    int number = errno;
    if (fclose(file) && done) { done = false; number = errno; }
    if (!done) file_fail(number, NULL);
    return true;
}
"""


def file_runtime():
    return SOURCE
