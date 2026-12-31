"""C runtime of folders, paths, copies and searches by name. Only programs that use them receive it.

The search follows the glob module of Python step by step.
"""

SOURCE = r"""
#ifdef _WIN32
#include <direct.h>
#include <fcntl.h>
#include <io.h>
#include <process.h>
#define PATH_SEPARATOR "\\"
#else
#include <dirent.h>
#include <fcntl.h>
#include <time.h>
#include <unistd.h>
#define PATH_SEPARATOR "/"
#endif

static MiniVariant *folder_done(const char *reason) {
    MiniValue value = {0};
    if (reason) value.s = reason; else value.b = true;
    return variant_new(reason ? 3 : 2, value);
}
static bool path_is_drive(const char *path) { return path_drive(path) == 2 && !path[2]; }
/* Return the last part of a path, which is empty after a separator. */
static const char *path_last(const char *path) {
    const char *last = path + path_drive(path);
    for (const char *at = last; *at; ++at) if (path_separator(*at)) last = at + 1;
    return last;
}
/* Join a folder and what is inside it, without changing them. */
static const char *path_inside(const char *folder, const char *name) {
    size_t size = strlen(folder);
    if (!size) return name;
    bool ready = path_separator(folder[size - 1]) || path_is_drive(folder);
    return text_add(ready ? folder : text_add(folder, PATH_SEPARATOR), name);
}
static const char *join_path(const char *left, const char *right) {
#ifdef _WIN32
    size_t drive = path_drive(right), other = path_drive(left);
    bool same = drive == 2 && other == 2 && (left[0] | 0x20) == (right[0] | 0x20);
    if (path_separator(right[drive])) return path_clean(drive ? right : text_add(text_piece(left, other), right));
    if (drive && !same) return path_clean(right);
    if (drive) left = text_add(text_piece(right, 2), left + 2);
    right += drive;
#else
    if (*right == '/') return path_clean(right);
#endif
    return path_clean(path_inside(left, right));
}
static const char *path_name(const char *path) {
    size_t size; const char *name = path_basename(path, &size);
    return text_piece(name, size);
}
static const char *path_parent(const char *path) {
    path = path_clean(path);
    size_t start = path_drive(path);
    while (path_separator(path[start])) ++start;
    const char *last = path_last(path);
    if (last <= path + start) return start ? text_piece(path, start) : ".";
    return text_piece(path, (size_t)(last - path) - 1);
}
static const char *current_folder(void) {
#ifdef _WIN32
    wchar_t *wide = _wgetcwd(NULL, 0);
    const char *text = wide ? wide_text(wide) : NULL;
    free(wide);
    if (!text) fail("A pasta atual não está em UTF-8");
#else
    char *text = NULL;
    for (size_t size = 1024; !text; size *= 2) {
        text = mini_alloc(size);
        if (getcwd(text, size)) break;
        if (errno != ERANGE) fail(file_error(errno, NULL));
        mini_free(text); text = NULL;
    }
    if (!text_valid((const unsigned char *)text, strlen(text))) fail("A pasta atual não está em UTF-8");
#endif
    return text;
}
static const char folder_bad_name[] = "Há um nome de arquivo que não está em UTF-8";
/* Return the names inside a folder, or NULL and the reason. */
static MiniList *folder_names(const char *path, const char **reason) {
    MiniList *names = list_new(0);
    MiniValue value = {0};
    *reason = NULL;
#ifdef _WIN32
    WIN32_FIND_DATAW entry;
    HANDLE search = FindFirstFileW(text_wide(text_add(path_inside(path, ""), "*.*")), &entry);
    if (search == INVALID_HANDLE_VALUE) {
        DWORD code = GetLastError();
        if (code == ERROR_FILE_NOT_FOUND) return names;
        *reason = system_error(code, path); return NULL;
    }
    do {
        if (!wcscmp(entry.cFileName, L".") || !wcscmp(entry.cFileName, L"..")) continue;
        if (!(value.s = wide_text(entry.cFileName))) { *reason = folder_bad_name; break; }
        list_append(names, value);
    } while (FindNextFileW(search, &entry));
    DWORD code = GetLastError();
    FindClose(search);
    if (!*reason && code != ERROR_NO_MORE_FILES) *reason = system_error(code, path);
#else
    DIR *folder = opendir(path);
    if (!folder) { *reason = file_error(errno, path); return NULL; }
    struct dirent *entry;
    while ((errno = 0, entry = readdir(folder)) != NULL) {
        size_t size = strlen(entry->d_name);
        if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")) continue;
        if (!text_valid((const unsigned char *)entry->d_name, size)) { *reason = folder_bad_name; break; }
        value.s = text_piece(entry->d_name, size); list_append(names, value);
    }
    if (!*reason && errno) *reason = file_error(errno, path);
    closedir(folder);
#endif
    return *reason ? NULL : names;
}
static MiniVariant *list_dir(const char *path) {
    const char *reason, *folder = path_clean(path);
    MiniList *names = folder_names(*path ? path : ".", &reason);
    if (!names) return folder_done(reason);
    if (!strcmp(folder, ".")) folder = "";
    for (size_t i = 0; i < names->len; ++i) names->items[i].s = path_inside(folder, names->items[i].s);
    MiniValue value = {0}; value.p = list_sort(names, "s");
    return variant_new(2, value);
}
/* Create a folder and the ones around it. Return the reason of a failure. */
static const char *folder_make(const char *path, bool around) {
#ifdef _WIN32
    if (CreateDirectoryW(text_wide(path), NULL)) return NULL;
    DWORD code = GetLastError();
    bool missing = code == ERROR_FILE_NOT_FOUND || code == ERROR_PATH_NOT_FOUND || code == ERROR_INVALID_DRIVE ||
                   code == ERROR_BAD_NETPATH || code == ERROR_BAD_NET_NAME;
#else
    if (!mkdir(path, 0777)) return NULL;
    int code = errno;
    bool missing = code == ENOENT;
#endif
    const char *parent = path_parent(path);
    if (missing && around && strcmp(parent, path)) {
        const char *reason = folder_make(parent, true);
        return reason ? reason : folder_make(path, false);
    }
    if (!missing && path_is(path, 'd')) return NULL;
#ifdef _WIN32
    return system_error(code, path);
#else
    return file_error(code, path);
#endif
}
static MiniVariant *make_dir(const char *path) { return folder_done(folder_make(path_clean(path), true)); }

static bool file_same(const char *first, const char *second) {
#ifdef _WIN32
    const char *paths[] = {first, second};
    BY_HANDLE_FILE_INFORMATION info[2];
    for (int i = 0; i < 2; ++i) {
        HANDLE file = CreateFileW(text_wide(paths[i]), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
        if (file == INVALID_HANDLE_VALUE) return false;
        bool known = GetFileInformationByHandle(file, &info[i]) != 0;
        CloseHandle(file);
        if (!known) return false;
    }
    return info[0].dwVolumeSerialNumber == info[1].dwVolumeSerialNumber && info[0].nFileIndexHigh == info[1].nFileIndexHigh &&
           info[0].nFileIndexLow == info[1].nFileIndexLow;
#else
    struct stat one, other;
    return !stat(first, &one) && !stat(second, &other) && one.st_dev == other.st_dev && one.st_ino == other.st_ino;
#endif
}
/* Copy the contents, the times and the permissions. Return the reason of a failure. */
static const char *file_copy(const char *source, const char *target) {
    if (path_is(target, 'd')) target = path_inside(target, path_last(source));
    if (path_is(source, 'p') || path_is(target, 'p')) return "copy_file não copia pipes";
    FILE *from = file_open(source, false);
    if (!from) return file_error(errno, source);
#ifndef _WIN32
    if (path_is(source, 'd')) { fclose(from); return file_error(EISDIR, source); }
#endif
    const char *reason = NULL;
    size_t length = strlen(target);
    if (length && path_separator(target[length - 1])) reason = text_add("A pasta de destino não existe: ", target);
    else if (file_same(source, target)) reason = "Origem e destino são o mesmo arquivo";
#ifdef _WIN32
    fclose(from);
    if (reason) return reason;
    FILE *to = _wfopen(text_wide(target), L"ab");
    if (!to) return file_error(errno, target);
    fclose(to);
    return CopyFileW(text_wide(source), text_wide(target), FALSE) ? NULL : system_error(GetLastError(), NULL);
#else
    FILE *to = reason ? NULL : file_open(target, true);
    if (!to) { if (!reason) reason = file_error(errno, target); fclose(from); return reason; }
    char buffer[65536];
    size_t got;
    int code = 0;
    while (!code && (got = fread(buffer, 1, sizeof(buffer), from)) != 0) if (fwrite(buffer, 1, got, to) != got) code = errno;
    if (!code && ferror(from)) code = errno;
    fclose(from);
    if (fclose(to) && !code) code = errno;
    if (code == ENOSPC) return text_add(text_add(file_error(code, source), " -> "), text_repr(target));
    if (code) return file_error(code, NULL);
    struct stat info;
    if (stat(source, &info)) return file_error(errno, source);
#ifdef __APPLE__
    struct timespec times[2] = {info.st_atimespec, info.st_mtimespec};
#else
    struct timespec times[2] = {info.st_atim, info.st_mtim};
#endif
    if (utimensat(AT_FDCWD, target, times, 0) || chmod(target, info.st_mode & 07777)) return file_error(errno, target);
    return NULL;
#endif
}
static MiniVariant *copy_file(const char *source, const char *target) { return folder_done(file_copy(source, target)); }
static bool path_any(const char *path) {
#ifdef _WIN32
    return GetFileAttributesW(text_wide(path)) != INVALID_FILE_ATTRIBUTES;
#else
    struct stat info;
    return !lstat(path, &info);
#endif
}
/* Tell whether a path is a folder and not a link to one. */
static bool path_is_folder(const char *path) {
#ifdef _WIN32
    DWORD kind = GetFileAttributesW(text_wide(path));
    if (kind == INVALID_FILE_ATTRIBUTES || !(kind & FILE_ATTRIBUTE_DIRECTORY)) return false;
    WIN32_FIND_DATAW entry;
    HANDLE search = kind & FILE_ATTRIBUTE_REPARSE_POINT ? FindFirstFileW(text_wide(path), &entry) : INVALID_HANDLE_VALUE;
    if (search == INVALID_HANDLE_VALUE) return true;
    FindClose(search);
    return entry.dwReserved0 != IO_REPARSE_TAG_SYMLINK;
#else
    struct stat info;
    return !lstat(path, &info) && S_ISDIR(info.st_mode);
#endif
}
static const char *folder_error(const char *path) { return text_add("É uma pasta, e não um arquivo: ", path); }
/* Delete a file, or a link and not what it points to. Return the reason of a failure. */
static const char *file_delete(const char *path) {
    if (path_is_folder(path)) return folder_error(path);
#ifdef _WIN32
    wchar_t *wide = text_wide(path);
    DWORD kind = GetFileAttributesW(wide);
    bool folder = kind != INVALID_FILE_ATTRIBUTES && (kind & FILE_ATTRIBUTE_DIRECTORY);
    return (folder ? RemoveDirectoryW(wide) : DeleteFileW(wide)) ? NULL : system_error(GetLastError(), path);
#else
    return unlink(path) ? file_error(errno, path) : NULL;
#endif
}
#ifndef _WIN32
/* Copy a file or a link to another disk and delete the original. A failure leaves only the original. */
static const char *file_move_disk(const char *source, const char *target, bool link) {
    const char *reason;
    if (link) {
        char place[4096];
        ssize_t size = readlink(source, place, sizeof(place) - 1);
        if (size < 0) return file_error(errno, source);
        place[size] = 0;
        if (symlink(place, target)) return file_error(errno, target);
        reason = NULL;
    } else reason = file_copy(source, target);
    if (!reason && unlink(source)) reason = file_error(errno, source);
    if (reason) unlink(target);
    return reason;
}
#endif
/* Move a file without replacing another one. Return the reason of a failure. */
static const char *file_move(const char *source, const char *target) {
#ifdef _WIN32
    if (GetFileAttributesW(text_wide(source)) == INVALID_FILE_ATTRIBUTES) return system_error(GetLastError(), source);
#else
    struct stat info;
    if (lstat(source, &info)) return file_error(errno, source);
#endif
    if (path_is_folder(source)) return folder_error(source);
    size_t length = strlen(target);
    if (path_is(target, 'd')) target = path_inside(target, path_last(source));
    else if (length && path_separator(target[length - 1])) return text_add("A pasta de destino não existe: ", target);
    if (path_any(target)) return file_same(source, target) ? "Origem e destino são o mesmo arquivo" : text_add("O destino já existe: ", target);
#ifdef _WIN32
    if (MoveFileExW(text_wide(source), text_wide(target), MOVEFILE_COPY_ALLOWED)) return NULL;
    const char *reason = system_error(GetLastError(), source);
#else
    if (!rename(source, target)) return NULL;
    if (errno == EXDEV && (S_ISREG(info.st_mode) || S_ISLNK(info.st_mode))) return file_move_disk(source, target, S_ISLNK(info.st_mode));
    const char *reason = file_error(errno, source);
#endif
    return text_add(text_add(reason, " -> "), text_repr(target));
}
static MiniVariant *move_file(const char *source, const char *target) { return folder_done(file_move(source, target)); }
static MiniVariant *delete_file(const char *path) { return folder_done(file_delete(path)); }

/* Follow the links of a path that may not exist yet. */
static const char *path_target(const char *path) {
#ifdef _WIN32
    HANDLE file = CreateFileW(text_wide(path), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (file == INVALID_HANDLE_VALUE) return path;
    DWORD size = GetFinalPathNameByHandleW(file, NULL, 0, 0);
    wchar_t *wide = mini_alloc(((size_t)size + 1) * sizeof(wchar_t));
    size = GetFinalPathNameByHandleW(file, wide, size + 1, 0);
    CloseHandle(file);
    const char *text = size ? wide_text(wide) : NULL;
    return text ? text : path;
#else
    const char *at = path;
    for (int links = 0; links < 40; ++links) {
        char buffer[4096];
        ssize_t size = readlink(at, buffer, sizeof(buffer));
        if (size < 0) return at;
        if (size == sizeof(buffer)) return path;
        const char *next = text_piece(buffer, (size_t)size);
        at = *next == '/' ? next : text_add(text_piece(at, (size_t)(path_last(at) - at)), next);
    }
    return path;
#endif
}
/* Write a file with another name and then put it in place. Return the reason of a failure, with the path of the program. */
static const char *file_replace(const char *path, const char *text) {
    static unsigned long count = 0;
    const char *target = path_target(path_clean(path)), *temporary = NULL;
    size_t size = strlen(text), done = 0;
    int file = -1, code = 0;
    if (path_is(target, 'd')) return file_error(EISDIR, path);
#ifndef _WIN32
    struct stat info;
    bool keeps = !lstat(target, &info) && S_ISREG(info.st_mode);
#endif
    for (int tries = 0; file < 0 && tries < 100; ++tries) {
        char name[80];
#ifdef _WIN32
        snprintf(name, sizeof(name), ".mini-%lx-%lx-%lx", (unsigned long)_getpid(), (unsigned long)GetTickCount(), ++count);
        temporary = text_add(text_piece(target, (size_t)(path_last(target) - target)), name);
        file = _wopen(text_wide(temporary), _O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY, _S_IREAD | _S_IWRITE);
#else
        snprintf(name, sizeof(name), ".mini-%lx-%lx-%lx", (unsigned long)getpid(), (unsigned long)time(NULL), ++count);
        temporary = text_add(text_piece(target, (size_t)(path_last(target) - target)), name);
        /* The copy of an existing file stays private until it has the permissions of the original. */
        file = open(temporary, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, keeps ? 0600 : 0666);
#endif
        if (file < 0 && errno != EEXIST) break;
    }
    if (file < 0) return file_error(errno, path);
    while (!code && done < size) {
        size_t part = size - done < 1048576 ? size - done : 1048576;
#ifdef _WIN32
        int written = _write(file, text + done, (unsigned)part);
#else
        ssize_t written = write(file, text + done, part);
        if (written < 0 && errno == EINTR) continue;
#endif
        if (written < 0) code = errno; else done += (size_t)written;
    }
#ifdef _WIN32
    if (!code && _commit(file)) code = errno;
    if (_close(file) && !code) code = errno;
    if (!code && MoveFileExW(text_wide(temporary), text_wide(target), MOVEFILE_REPLACE_EXISTING)) return NULL;
    const char *reason = code ? file_error(code, path) : system_error(GetLastError(), path);
    _wremove(text_wide(temporary));
    return reason;
#else
    if (!code && keeps && fchmod(file, info.st_mode & 0777)) code = errno;
    if (!code && fsync(file)) code = errno;
    if (close(file) && !code) code = errno;
    if (!code && rename(temporary, target)) code = errno;
    if (!code) return NULL;
    unlink(temporary);
    return file_error(code, path);
#endif
}
static MiniVariant *write_text_atomic(const char *path, const char *text) { return folder_done(file_replace(path, text)); }

static bool glob_magic(const char *pattern) { return strpbrk(pattern, "*?[") != NULL; }
/* Return the end of a group such as [a-z], or NULL when it is not closed. */
static const char *glob_group_end(const char *pattern) {
    const char *at = pattern + 1;
    if (*at == '!') ++at;
    if (*at == ']') ++at;
    return strchr(at, ']');
}
static bool glob_group(const char *at, const char *end, uint32_t code) {
    bool negated = *++at == '!', found = false;
    size_t width;
    if (negated) ++at;
    while (at < end) {
        uint32_t low = text_code(at, &width), high = low;
        at += width;
        if (*at == '-' && at + 1 < end) { high = text_code(at + 1, &width); at += 1 + width; }
        if (low <= code && code <= high) found = true;
    }
    return found != negated;
}
/* Tell whether a name follows a pattern. A star first takes nothing and then one more character at each failure. */
static bool glob_matches(const char *pattern, const char *name) {
    const char *star = NULL, *kept = NULL;
    while (*name) {
        size_t width = utf8_width((unsigned char)*name), size = 0, ignored;
        const char *end;
        if (*pattern == '*') { star = ++pattern; kept = name; continue; }
        if (*pattern == '?') size = 1;
        else if (*pattern == '[' && (end = glob_group_end(pattern)) != NULL) {
            if (glob_group(pattern, end, text_code(name, &ignored))) size = (size_t)(end - pattern) + 1;
        } else if (*pattern && !strncmp(pattern, name, width)) size = width;
        if (size) { pattern += size; name += width; continue; }
        if (!star) return false;
        kept += utf8_width((unsigned char)*kept); name = kept; pattern = star;
    }
    while (*pattern == '*') ++pattern;
    return !*pattern;
}
/* Return a name as the system compares it. */
static const char *glob_case(const char *name) {
#ifdef _WIN32
    wchar_t *wide = text_wide(name);
    int size = LCMapStringEx(LOCALE_NAME_INVARIANT, LCMAP_LOWERCASE, wide, -1, NULL, 0, NULL, NULL, 0);
    wchar_t *lower = mini_alloc(((size_t)size + 1) * sizeof(wchar_t));
    LCMapStringEx(LOCALE_NAME_INVARIANT, LCMAP_LOWERCASE, wide, -1, lower, size, NULL, NULL, 0);
    const char *text = wide_text(lower);
    return text ? text : name;
#else
    return name;
#endif
}
static void glob_add(MiniList *found, const char *text) {
    MiniValue value = {0}; value.s = text; list_append(found, value);
}
static MiniList *glob_names(const char *folder, bool folders) {
    const char *reason;
    MiniList *names = folder_names(*folder ? folder : ".", &reason), *kept = list_new(0);
    if (!names && reason == folder_bad_name) fail(reason);
    for (size_t i = 0; names && i < names->len; ++i)
        if (!folders || path_is(path_inside(folder, names->items[i].s), 'd')) list_append(kept, names->items[i]);
    return kept;
}
/* Add everything inside a folder, at any depth. */
static void glob_below(MiniList *found, const char *folder, const char *shown, bool folders) {
    MiniList *names = glob_names(folder, folders);
    for (size_t i = 0; i < names->len; ++i) {
        const char *name = names->items[i].s;
        if (*name == '.') continue;
        glob_add(found, path_inside(shown, name));
        glob_below(found, path_inside(folder, name), path_inside(shown, name), folders);
    }
}
static void glob_find(MiniList *found, const char *pattern, bool folders) {
    const char *name = path_last(pattern);
    size_t start = path_drive(pattern), size = (size_t)(name - pattern);
#ifdef _WIN32
    if (path_separator(pattern[start])) ++start;
#else
    while (path_separator(pattern[start])) ++start;
#endif
    while (size > start && path_separator(pattern[size - 1])) --size;
    const char *folder = text_piece(pattern, size);
    if (!glob_magic(pattern)) {
        if (*name ? path_any(pattern) : path_is(folder, 'd')) glob_add(found, pattern);
        return;
    }
    MiniList *parents = list_new(0);
    if (*folder && strcmp(folder, pattern) && glob_magic(folder)) glob_find(parents, folder, true);
    else glob_add(parents, folder);
    for (size_t i = 0; i < parents->len; ++i) {
        const char *parent = parents->items[i].s;
        if (!strcmp(name, "**")) {
            if (!*parent || path_is(parent, 'd')) glob_add(found, *parent ? path_inside(parent, "") : "");
            glob_below(found, parent, parent, folders);
        } else if (glob_magic(name)) {
            MiniList *names = glob_names(parent, folders);
            const char *wanted = glob_case(name);
            for (size_t j = 0; j < names->len; ++j) {
                const char *item = names->items[j].s;
                if ((*item != '.' || *name == '.') && glob_matches(wanted, glob_case(item))) glob_add(found, path_inside(parent, item));
            }
        } else if (*name ? path_any(path_inside(parent, name)) : path_is(parent, 'd')) glob_add(found, path_inside(parent, name));
    }
}
static MiniList *glob_files(const char *pattern) {
    MiniList *found = list_new(0), *kept = list_new(0);
    glob_find(found, pattern, false);
    /* The empty path of a pattern that starts with ** is the current folder. */
    size_t start = !strncmp(pattern, "**", 2) && found->len && !*found->items[0].s ? 1 : 0;
    for (size_t i = start; i < found->len; ++i) list_append(kept, found->items[i]);
    return list_sort(kept, "s");
}
"""


def folder_runtime():
    return SOURCE
