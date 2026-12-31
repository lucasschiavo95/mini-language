"""C runtime of run_process. Only programs that use it receive it."""

SOURCE = r"""
#include <time.h>
#ifndef _WIN32
#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
#endif
enum { PROCESS_OUTPUT = 1000000, PROCESS_SECONDS = 30 };
/* The code and the outputs of a program that ended, or what went wrong. */
typedef struct { const char *error; int64_t code; char *out, *err; size_t out_size, err_size; } MiniProcess;
static const char *const process_large = "Saída do processo excede 1 MB", *const process_late = "Tempo limite do processo excedido";
static const char *process_missing(MiniList *command) { return text_add("Programa não encontrado: ", command->items[0].s); }
#ifdef _WIN32
/* Write an argument in the command line, as the programs of Windows read it. */
static char *process_quote(char *out, const char *text) {
    bool quoted = !*text || strpbrk(text, " \t");
    size_t slashes = 0;
    if (quoted) *out++ = '"';
    for (; *text; ++text) {
        if (*text == '"') while (slashes) { *out++ = '\\'; --slashes; }
        if (*text == '"') *out++ = '\\';
        slashes = *text == '\\' ? slashes + 1 : 0;
        *out++ = *text;
    }
    if (quoted) { while (slashes--) *out++ = '\\'; *out++ = '"'; }
    return out;
}
/* An inherited file for an output, which disappears when it is closed. */
static HANDLE process_file(void) {
    wchar_t folder[MAX_PATH + 1], name[MAX_PATH + 1];
    SECURITY_ATTRIBUTES inherited = {sizeof(inherited), NULL, TRUE};
    DWORD size = GetTempPathW(MAX_PATH + 1, folder);
    if (!size || size > MAX_PATH || !GetTempFileNameW(folder, L"mini", 0, name)) return INVALID_HANDLE_VALUE;
    return CreateFileW(name, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, &inherited,
                       CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_DELETE_ON_CLOSE, NULL);
}
static size_t process_size(HANDLE file) {
    LARGE_INTEGER size;
    return GetFileSizeEx(file, &size) ? (size_t)size.QuadPart : 0;
}
static size_t process_read(HANDLE file, char *text) {
    DWORD used = 0, got;
    SetFilePointer(file, 0, NULL, FILE_BEGIN);
    while (used < PROCESS_OUTPUT && ReadFile(file, text + used, PROCESS_OUTPUT - used, &got, NULL) && got) used += got;
    return used;
}
static void process_run(MiniList *command, MiniProcess *process) {
    size_t room = 1;
    for (size_t i = 0; i < command->len; ++i) room += strlen(command->items[i].s) * 2 + 3;
    char *line = mini_alloc(room), *end = line;
    for (size_t i = 0; i < command->len; ++i) {
        if (i) *end++ = ' ';
        end = process_quote(end, command->items[i].s);
    }
    wchar_t *wide = text_wide(line);
    SECURITY_ATTRIBUTES inherited = {sizeof(inherited), NULL, TRUE};
    STARTUPINFOW start = {0};
    PROCESS_INFORMATION child = {0};
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    /* Closing the job ends the program and the ones that it started. */
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    HANDLE job = CreateJobObjectW(NULL, NULL), files[3];
    files[0] = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherited, OPEN_EXISTING, 0, NULL);
    files[1] = process_file(); files[2] = process_file();
    start.cb = sizeof(start); start.dwFlags = STARTF_USESTDHANDLES;
    start.hStdInput = files[0]; start.hStdOutput = files[1]; start.hStdError = files[2];
    DWORD problem = 0, code = 0;
    if (!job || files[0] == INVALID_HANDLE_VALUE || files[1] == INVALID_HANDLE_VALUE || files[2] == INVALID_HANDLE_VALUE
        || !SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits))
        || !CreateProcessW(NULL, wide, NULL, NULL, TRUE, CREATE_SUSPENDED, NULL, NULL, &start, &child)) problem = GetLastError();
    else if (!AssignProcessToJobObject(job, child.hProcess) || ResumeThread(child.hThread) == (DWORD)-1) {
        problem = GetLastError();
        TerminateProcess(child.hProcess, 1);
    } else {
        ULONGLONG limit = GetTickCount64() + PROCESS_SECONDS * 1000;
        while (!process->error) {
            if (process_size(files[1]) > PROCESS_OUTPUT || process_size(files[2]) > PROCESS_OUTPUT) process->error = process_large;
            else if (GetTickCount64() >= limit) process->error = process_late;
            else if (WaitForSingleObject(child.hProcess, 100) == WAIT_OBJECT_0) break;
        }
        GetExitCodeProcess(child.hProcess, &code);
        process->code = code;
    }
    if (job) CloseHandle(job);
    if (child.hProcess) { WaitForSingleObject(child.hProcess, 2000); CloseHandle(child.hProcess); CloseHandle(child.hThread); }
    if (!problem && !process->error) {
        if (process_size(files[1]) > PROCESS_OUTPUT || process_size(files[2]) > PROCESS_OUTPUT) process->error = process_large;
        else {
            process->out_size = process_read(files[1], process->out);
            process->err_size = process_read(files[2], process->err);
        }
    }
    for (int i = 0; i < 3; ++i) if (files[i] != INVALID_HANDLE_VALUE) CloseHandle(files[i]);
    if (problem) process->error = windows_number(problem) == ENOENT ? process_missing(command) : system_error(problem, command->items[0].s);
}
#else
/* The group of the program that is running. A signal that ends Mini ends it too. */
static volatile sig_atomic_t process_group = 0;
static void process_stop(int number) {
    if (process_group > 0) kill(-(pid_t)process_group, SIGKILL);
    signal(number, SIG_DFL);
    raise(number);
}
static size_t process_size(int file) {
    struct stat info;
    return fstat(file, &info) ? 0 : (size_t)info.st_size;
}
static size_t process_read(int file, char *text) {
    size_t used = 0;
    ssize_t got;
    while (used < PROCESS_OUTPUT && (got = pread(file, text + used, PROCESS_OUTPUT - used, (off_t)used)) > 0) used += (size_t)got;
    return used;
}
/* The files that may have the program: the name itself, or the name in each folder of PATH. */
static char **process_places(const char *name) {
    const char *path = getenv("PATH");
    size_t count = 2, size = strlen(name);
    if (!path) path = "/bin:/usr/bin";
    for (const char *p = path; *p; ++p) count += *p == ':';
    char **places = mini_array(count + 1, sizeof(*places));
    if (strchr(name, '/')) { places[0] = (char *)name; return places; }
    for (size_t i = 0;; ++i) {
        size_t width = strcspn(path, ":");
        char *place = places[i] = mini_alloc(width + size + 2);
        memcpy(place, path, width);
        if (width && place[width - 1] != '/') place[width++] = '/';
        memcpy(place + width, name, size);
        path += strcspn(path, ":");
        if (!*path++) return places;
    }
}
/* What the new process does. It only calls what is safe after fork, and tells the error if the program cannot start. */
static void process_start(char **places, char **arguments, const int *files, int report, const sigset_t *mask) {
    int problem = 0, last = 0;
    for (int i = 0; i < 3; ++i) if (dup2(files[i], i) < 0) { problem = errno; goto failed; }
    signal(SIGPIPE, SIG_DFL);
    sigprocmask(SIG_SETMASK, mask, NULL);
    setsid();
    for (; *places; ++places) {
        execve(*places, arguments, environ);
        last = errno;
        if (last != ENOENT && last != ENOTDIR && !problem) problem = last;
    }
failed:
    if (!problem) problem = last;
    if (write(report, &problem, sizeof(problem)) < 0) _exit(126);
    _exit(127);
}
/* A file that closes by itself when a program starts, and that is not one of the three standard ones. */
static int process_keep(int file) {
    if (file < 0) return -1;
    int kept = fcntl(file, F_DUPFD_CLOEXEC, 3), number = errno;
    close(file);
    errno = number;
    return kept;
}
static int process_file(void) {
    FILE *file = tmpfile();
    if (!file) return -1;
    int kept = fcntl(fileno(file), F_DUPFD_CLOEXEC, 3), number = errno;
    fclose(file);
    errno = number;
    return kept;
}
static double process_clock(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (double)now.tv_sec + (double)now.tv_nsec / 1e9;
}
/* Wait for the program while it respects the limits. */
static void process_wait(pid_t child, const int *files, MiniProcess *process) {
    double limit = process_clock() + PROCESS_SECONDS;
    long pause = 500000;
    int status = 0;
    for (;;) {
        pid_t ended = waitpid(child, &status, WNOHANG);
        if (ended == child) break;
        if (ended < 0 && errno != EINTR) return; /* Whoever started Mini may ignore the end of programs, which leaves no code. */
        if (process_size(files[1]) > PROCESS_OUTPUT || process_size(files[2]) > PROCESS_OUTPUT) process->error = process_large;
        else if (process_clock() >= limit) process->error = process_late;
        if (process->error) {
            kill(-child, SIGKILL);
            while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
            return;
        }
        struct timespec time = {0, pause};
        nanosleep(&time, NULL);
        pause = pause < 25000000 ? pause * 2 : 50000000;
    }
    process->code = WIFSIGNALED(status) ? -WTERMSIG(status) : WEXITSTATUS(status);
}
static void process_run(MiniList *command, MiniProcess *process) {
    static const int signals[] = {SIGINT, SIGTERM, SIGHUP};
    struct sigaction ours, before[3];
    sigset_t held, mask;
    char **arguments = mini_array(command->len + 1, sizeof(*arguments)), **places = process_places(command->items[0].s);
    for (size_t i = 0; i < command->len; ++i) arguments[i] = (char *)command->items[i].s;
    int report[2] = {-1, -1}, files[3], problem = 0;
    files[0] = process_keep(open("/dev/null", O_RDONLY));
    files[1] = files[0] < 0 ? -1 : process_file();
    files[2] = files[1] < 0 ? -1 : process_file();
    if (files[2] < 0 || pipe(report)) problem = errno;
    else if ((report[0] = process_keep(report[0])) < 0 || (report[1] = process_keep(report[1])) < 0) problem = errno;
    if (!problem) {
        /* A signal waits until Mini knows which program to end. */
        sigemptyset(&held);
        for (int i = 0; i < 3; ++i) sigaddset(&held, signals[i]);
        sigprocmask(SIG_BLOCK, &held, &mask);
        pid_t child = fork();
        if (child < 0) problem = errno;
        else if (!child) process_start(places, arguments, files, report[1], &mask);
        else {
            close(report[1]); report[1] = -1;
            while (read(report[0], &problem, sizeof(problem)) < 0 && errno == EINTR) {}
            if (problem) {
                while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
                process->error = problem == ENOENT ? process_missing(command) : file_error(problem, command->items[0].s);
            } else {
                process_group = child;
                memset(&ours, 0, sizeof(ours));
                ours.sa_handler = process_stop;
                for (int i = 0; i < 3; ++i) {
                    sigaction(signals[i], NULL, &before[i]);
                    if (before[i].sa_handler != SIG_IGN) sigaction(signals[i], &ours, NULL);
                }
                sigprocmask(SIG_SETMASK, &mask, NULL);
                process_wait(child, files, process);
                kill(-child, SIGKILL); /* The group can outlive its leader. */
                for (int i = 0; i < 3; ++i) sigaction(signals[i], &before[i], NULL);
                process_group = 0;
            }
        }
        sigprocmask(SIG_SETMASK, &mask, NULL);
    }
    if (!problem && !process->error) {
        if (process_size(files[1]) > PROCESS_OUTPUT || process_size(files[2]) > PROCESS_OUTPUT) process->error = process_large;
        else {
            process->out_size = process_read(files[1], process->out);
            process->err_size = process_read(files[2], process->err);
        }
    }
    for (int i = 0; i < 3; ++i) if (files[i] >= 0) close(files[i]);
    for (int i = 0; i < 2; ++i) if (report[i] >= 0) close(report[i]);
    if (problem && !process->error) process->error = file_error(problem, NULL);
}
#endif
/* The bytes as text, with U+FFFD in the place of what is not UTF-8. */
static const char *process_text(const char *bytes, size_t size) {
    char *text = mini_alloc(size * 3 + 1), *out = text;
    const unsigned char *at = (const unsigned char *)bytes, *end = at + size;
    (((MiniAllocation *)text) - 1)->info.scan = false;
    while (at < end) {
        size_t width = utf8_width(*at), good = 1;
        if (*at >= 0x80) {
            unsigned low = *at == 0xe0 ? 0xa0 : *at == 0xf0 ? 0x90 : 0x80, high = *at == 0xed ? 0x9f : *at == 0xf4 ? 0x8f : 0xbf;
            if (*at < 0xc2 || *at > 0xf4) width = 0;
            for (; good < width && at + good < end && at[good] >= low && at[good] <= high; ++good) { low = 0x80; high = 0xbf; }
        }
        if (good == width) { memcpy(out, at, width); out += width; }
        else out += put_code(out, 0xfffd);
        at += good;
    }
    const char *result = text_piece(text, (size_t)(out - text));
    mini_free(text);
    return result;
}
static MiniVariant *run_process(MiniList *command) {
    MiniProcess process = {0};
    MiniValue value = {0};
    if (!command->len || !*command->items[0].s) process.error = "Comando vazio";
    else {
        process.out = mini_alloc(PROCESS_OUTPUT); process.err = mini_alloc(PROCESS_OUTPUT);
        process_run(command, &process);
        if (!process.error && process.code) {
            const char *start = text_add(text_add("Código ", integer_text(process.code)), ": ");
            process.error = text_add(start, text_trim(process_text(process.err, process.err_size)));
        } else if (!process.error && memchr(process.out, 0, process.out_size))
            process.error = "A saída do processo tem um caractere nulo, que o backend C não aceita";
        if (!process.error) value.s = process_text(process.out, process.out_size);
        mini_free(process.out); mini_free(process.err);
    }
    if (!process.error) return variant_new(2, value);
    value.s = process.error;
    return variant_new(3, value);
}
"""


def process_runtime():
    return SOURCE
