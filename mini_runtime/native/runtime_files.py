"""C runtime of the functions that read, write and look for files. Only programs that use them receive it."""

SOURCE = r"""
#include <errno.h>
#include <sys/types.h>
#include <sys/stat.h>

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
/* What each error of the system means, as system_errors.py tells it, or NULL. */
static const char *system_problem(int number) {
    switch (number) {
    case ENOENT: return "Arquivo ou pasta não existe";
    case EISDIR: return "É uma pasta, e não um arquivo";
    case ENOTDIR: return "Uma parte do caminho não é uma pasta";
    case EEXIST: return "Já existe um arquivo ou uma pasta com esse nome";
    case EACCES: case EPERM: return "O sistema negou o acesso";
    case EROFS: return "O disco só permite leitura";
    case ENOSPC: return "Não há espaço no disco";
    case ENAMETOOLONG: return "O nome é longo demais";
    case ENOTEMPTY: return "A pasta não está vazia";
    case ELOOP: return "Os links do caminho formam um ciclo";
    case EMFILE: return "Há arquivos abertos demais";
    case EBUSY: return "Em uso por outro programa";
    case EIO: return "O disco falhou ao ler ou gravar";
    case ENOEXEC: return "O sistema não consegue executar esse arquivo";
    }
    return NULL;
}
static const char *error_with(const char *text, int64_t code, const char *detail, const char *path) {
    if (!text) text = text_add(text_add("Erro ", integer_text(code)), text_add(" do sistema: ", detail));
    return path ? text_add(text_add(text, ": "), path) : text;
}
static const char *file_error(int number, const char *path) { return error_with(system_problem(number), number, strerror(number), path); }
#ifdef _WIN32
/* Python groups the errors of Windows in the same way. */
static int windows_number(DWORD code) {
    switch (code) {
    case 2: case 3: case 15: case 18: case 53: case 67: case 161: case 206: return ENOENT;
    case 4: return EMFILE;
    case 5: case 16: case 65: case 82: case 83: case 108: case 132: case 158: case 167: return EACCES;
    case 80: case 183: return EEXIST;
    case 39: case 112: return ENOSPC;
    case 32: case 33: return EBUSY;
    case 145: return ENOTEMPTY;
    case 267: return ENOTDIR;
    }
    return code >= 19 && code <= 36 ? EACCES : code >= 188 && code <= 202 ? ENOEXEC : 0;
}
static const char *system_error(DWORD code, const char *path) {
    const char *known = code == 123 ? "O nome não é válido no Windows" : system_problem(windows_number(code));
    if (known) return error_with(known, 0, NULL, path);
    wchar_t *wide = NULL;
    DWORD size = FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, code,
                                MAKELANGID(LANG_NEUTRAL, SUBLANG_DEFAULT), (LPWSTR)&wide, 0, NULL);
    while (size && (wide[size - 1] <= L' ' || wide[size - 1] == L'.')) wide[--size] = 0;
    const char *detail = size ? wide_text(wide) : NULL;
    LocalFree(wide);
    return error_with(NULL, (int64_t)code, detail ? detail : "erro desconhecido", path);
}
#endif
static void file_fail(int number, const char *path) { fail(file_error(number, path)); }
static FILE *file_open(const char *path, bool writes) {
#ifdef _WIN32
    return _wfopen(text_wide(path), writes ? L"wb" : L"rb");
#else
    return fopen(path, writes ? "wb" : "rb");
#endif
}
/* Tell whether something exists: anything, a regular file, a directory or a pipe. */
static bool path_is(const char *path, int kind) {
#ifdef _WIN32
    struct _stat64 info;
    return !_wstat64(text_wide(path), &info) && (kind == 0 || (info.st_mode & _S_IFMT) == (kind == 'f' ? _S_IFREG : kind == 'd' ? _S_IFDIR : _S_IFIFO));
#else
    struct stat info;
    return !stat(path, &info) && (kind == 0 || (kind == 'f' ? S_ISREG(info.st_mode) : kind == 'd' ? S_ISDIR(info.st_mode) : S_ISFIFO(info.st_mode)));
#endif
}
static bool file_exists(const char *path) { return path_is(path_clean(path), 0); }
static bool file_is_file(const char *path) { return path_is(path_clean(path), 'f'); }
/* Return the text of a file, or NULL and the reason. Every end of line becomes \n. */
static const char *file_read(const char *path, const char **reason) {
    size_t used = 0, size = 4096, got, kept = 0;
    FILE *file = file_open(path, false);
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
    const char *reason, *text = file_read(path, &reason);
    if (!text) fail(reason);
    return text;
}
static MiniVariant *try_read_text(const char *path) {
    const char *reason, *text = file_read(path, &reason);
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
