"""C runtime source fragment."""
SOURCE = r"""
#define _DEFAULT_SOURCE 1 /* The functions of POSIX that some parts of the runtime use. */
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <limits.h>
#include <string.h>

static bool text_starts_with(const char *text, const char *prefix) {
    return strncmp(text, prefix, strlen(prefix)) == 0;
}

static bool text_ends_with(const char *text, const char *suffix) {
    size_t n = strlen(suffix), length = strlen(text);
    return length >= n && memcmp(text + length - n, suffix, n) == 0;
}
#include <stddef.h>
#include <setjmp.h>
#if defined(_MSC_VER) && !defined(__clang__)
#include <intrin.h>
#endif
#ifdef _WIN32
__declspec(dllimport) void __stdcall GetCurrentThreadStackLimits(uintptr_t *low, uintptr_t *high);
#else
#include <sys/resource.h>
#endif

typedef struct MiniRoots { struct MiniRoots *prev; void * volatile *slots; size_t count; } MiniRoots;
static MiniRoots *mini_roots = NULL;
static void **mini_globals = NULL;
static size_t mini_global_count = 0;
static void *mini_kept = NULL; /* What the runtime keeps between calls. */
typedef struct MiniHandler {
    jmp_buf env; struct MiniHandler *prev; void *scratch_mark; MiniRoots *roots;
} MiniHandler;
static MiniHandler *mini_handler = NULL;
static const char *mini_error = NULL;
/* The position in the source of what runs, set before each operation that may fail. */
static const char *mini_place = "", *mini_error_place = "";
static void mini_unwind_scratch(void *mark);
static const char *text_add(const char *a, const char *b);
static int mini_argc = 0;
static char **mini_argv = NULL;
/* An exit goes through the handlers as an error without a message, whose place points to its code in this table. */
static const char mini_codes[256] = {0};
/* What is printed goes here instead when the text of a value is part of a message. */
static struct { char *text; size_t used, room; bool on; } mini_put;
/* Go to the innermost handler, which receives the message without the place. */
static void mini_raise(const char *place, const char *message) {
    mini_error_place = place; mini_error = message; mini_put.on = false;
    if (mini_handler) {
        mini_unwind_scratch(mini_handler->scratch_mark);
        mini_roots = mini_handler->roots;
        longjmp(mini_handler->env, 1);
    }
    if (!message) exit((int)(place - mini_codes));
    fflush(stdout);
    fprintf(stderr, "Erro: %s%s\n", place, message); exit(1);
}
static void fail(const char *message) { mini_raise("", text_add(mini_place, message)); }
static void fail_reported(const char *message) { mini_raise(mini_place, message); }
static void program_exit(int64_t code) {
    if (code < 0 || code > 255) fail("Código de saída deve estar entre 0 e 255");
    mini_raise(mini_codes + code, NULL);
}
/* Fail for a reason that has nothing to do with the position. */
static void stop(const char *message) { mini_raise("", message); }
/* The end of the stack, less the room that the runtime itself may need. */
static uintptr_t mini_stack_floor = 0;
#if defined(__GNUC__) || defined(__clang__)
#define STACK_HERE() ((uintptr_t)__builtin_frame_address(0))
#else
#define STACK_HERE() ((uintptr_t)_AddressOfReturnAddress())
#endif
static void find_stack(void) {
#ifdef _WIN32
    uintptr_t low, high;
    GetCurrentThreadStackLimits(&low, &high);
    mini_stack_floor = low + 131072;
#else
    struct rlimit limit;
    uintptr_t size = getrlimit(RLIMIT_STACK, &limit) || limit.rlim_cur > 67108864 ? 67108864 : (uintptr_t)limit.rlim_cur;
    mini_stack_floor = STACK_HERE() - size + (size > 1048576 ? 262144 : size / 4);
#endif
}
/* Stop before a recursion without an end takes all of the stack. */
static void need_stack(void) {
    if (STACK_HERE() < mini_stack_floor) fail("Limite de chamadas atingido");
}
static void no_memory(void) { stop("Memória insuficiente"); }
static void too_long(void) { stop("Limite de tamanho de string atingido"); }
typedef union MiniAllocation MiniAllocation;
union MiniAllocation {
    struct {
        MiniAllocation *prev, *next, *bucket_next, *work_next;
        size_t size; bool marked, scan;
    } info;
    long double alignment;
    void *pointer_alignment;
    int64_t integer_alignment;
};
static MiniAllocation *mini_allocations = NULL;
static MiniAllocation *mini_first_buckets[8192];
static MiniAllocation **mini_buckets = mini_first_buckets;
static size_t mini_bucket_count = 8192, mini_allocation_count = 0;
static size_t mini_live = 0, mini_threshold = 1048576;
#ifdef MINI_GC_STATS
static size_t mini_gc_runs = 0, mini_gc_reclaimed = 0;
#endif
static size_t mini_bucket(uintptr_t address) {
    return (size_t)((address >> 4) ^ (address >> 17)) & (mini_bucket_count - 1);
}
static MiniAllocation *mini_lookup(uintptr_t address) {
    if (!address) return NULL;
    for (MiniAllocation *a = mini_buckets[mini_bucket(address)]; a; a = a->info.bucket_next)
        if ((uintptr_t)(a + 1) == address) return a;
    return NULL;
}
static void mini_release_all(void) {
    while (mini_allocations) {
        MiniAllocation *next = mini_allocations->info.next;
        free(mini_allocations); mini_allocations = next;
    }
    if (mini_buckets != mini_first_buckets) free(mini_buckets);
}
static void mini_insert(MiniAllocation *a) {
    size_t bucket = mini_bucket((uintptr_t)(a + 1));
    a->info.bucket_next = mini_buckets[bucket]; mini_buckets[bucket] = a;
}
static void mini_grow_buckets(void) {
    if (mini_bucket_count > SIZE_MAX / 2 / sizeof(*mini_buckets)) return;
    MiniAllocation **buckets = calloc(mini_bucket_count * 2, sizeof(*buckets));
    if (!buckets) return; /* Longer chains are slower but still correct. */
    if (mini_buckets != mini_first_buckets) free(mini_buckets);
    mini_buckets = buckets; mini_bucket_count *= 2;
    for (MiniAllocation *a = mini_allocations; a; a = a->info.next) mini_insert(a);
}
static void *mini_alloc(size_t size) {
    static bool initialized = false;
    if (!initialized) { if (atexit(mini_release_all)) stop("Não foi possível registrar a limpeza da memória"); initialized = true; }
    if (size > SIZE_MAX - sizeof(MiniAllocation)) no_memory();
    MiniAllocation *a = calloc(1, sizeof(*a) + size);
    if (!a) no_memory();
    a->info.size = size; a->info.next = mini_allocations;
    a->info.scan = true;
    if (++mini_allocation_count > mini_bucket_count) mini_grow_buckets();
    mini_insert(a);
    mini_live += size;
    if (mini_allocations) mini_allocations->info.prev = a;
    mini_allocations = a;
    return a + 1;
}
static void mini_free(void *ptr) {
    if (!ptr) return;
    MiniAllocation *a = (MiniAllocation *)ptr - 1;
    size_t bucket = mini_bucket((uintptr_t)ptr);
    MiniAllocation **link = &mini_buckets[bucket];
    while (*link && *link != a) link = &(*link)->info.bucket_next;
    if (*link) *link = a->info.bucket_next;
    mini_live -= a->info.size; --mini_allocation_count;
    if (a->info.prev) a->info.prev->info.next = a->info.next;
    else mini_allocations = a->info.next;
    if (a->info.next) a->info.next->info.prev = a->info.prev;
    free(a);
}
static void mini_mark(uintptr_t address, MiniAllocation **work) {
    MiniAllocation *a = mini_lookup(address);
    if (!a || a->info.marked) return;
    a->info.marked = true; a->info.work_next = *work; *work = a;
}
static void mini_collect(void) {
    if (mini_live < mini_threshold) return;
#ifdef MINI_GC_STATS
    ++mini_gc_runs;
#endif
    MiniAllocation *work = NULL;
    for (size_t i = 0; i < mini_global_count; ++i) mini_mark((uintptr_t)mini_globals[i], &work);
    for (MiniRoots *r = mini_roots; r; r = r->prev)
        for (size_t i = 0; i < r->count; ++i) mini_mark((uintptr_t)r->slots[i], &work);
    extern void *mini_scratch_root(void);
    mini_mark((uintptr_t)mini_scratch_root(), &work);
    mini_mark((uintptr_t)mini_error, &work);
    mini_mark((uintptr_t)mini_kept, &work);
    while (work) {
        MiniAllocation *a = work; work = a->info.work_next;
        if (!a->info.scan) continue;
        const unsigned char *bytes = (const unsigned char *)(a + 1);
        for (size_t i = 0; i + sizeof(uintptr_t) <= a->info.size; i += sizeof(uintptr_t)) {
            uintptr_t word; memcpy(&word, bytes + i, sizeof(word)); mini_mark(word, &work);
        }
    }
    MiniAllocation *a = mini_allocations;
    while (a) {
        MiniAllocation *next = a->info.next;
        if (a->info.marked) a->info.marked = false;
        else {
#ifdef MINI_GC_STATS
            mini_gc_reclaimed += a->info.size;
#endif
            mini_free(a + 1);
        }
        a = next;
    }
    mini_threshold = mini_live > (SIZE_MAX / 2) ? SIZE_MAX : mini_live * 2;
    if (mini_threshold < 1048576) mini_threshold = 1048576;
}
/* Tell whether a value holds the target. The marks are cleared before returning. */
static bool mini_holds(const void *value, const void *target) {
    MiniAllocation *first = mini_lookup((uintptr_t)value), *last = first;
    bool found = false;
    if (first) { first->info.marked = true; first->info.work_next = NULL; }
    for (MiniAllocation *a = first; a && !found; a = a->info.work_next) {
        found = (const void *)(a + 1) == target;
        if (!a->info.scan) continue;
        const unsigned char *bytes = (const unsigned char *)(a + 1);
        for (size_t i = 0; i + sizeof(uintptr_t) <= a->info.size; i += sizeof(uintptr_t)) {
            uintptr_t word; memcpy(&word, bytes + i, sizeof(word));
            MiniAllocation *next = mini_lookup(word);
            if (!next || next->info.marked) continue;
            next->info.marked = true; next->info.work_next = NULL;
            last->info.work_next = next; last = next;
        }
    }
    for (MiniAllocation *a = first; a; a = a->info.work_next) a->info.marked = false;
    return found;
}
static void *mini_array(size_t n, size_t size) {
    if (size && n > SIZE_MAX / size) no_memory();
    return mini_alloc(n * size);
}
static void *mini_resize(void *ptr, size_t size) {
    void *next = mini_alloc(size);
    if (ptr) {
        size_t old = ((MiniAllocation *)ptr - 1)->info.size;
        memcpy(next, ptr, old < size ? old : size);
        mini_free(ptr);
    }
    return next;
}
static int64_t add_i(int64_t a, int64_t b) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) fail("inteiro fora do intervalo de 64 bits");
    return a + b;
}
static int64_t sub_i(int64_t a, int64_t b) {
    if ((b < 0 && a > INT64_MAX + b) || (b > 0 && a < INT64_MIN + b)) fail("inteiro fora do intervalo de 64 bits");
    return a - b;
}
static int64_t mul_i(int64_t a, int64_t b) {
    if (a > 0 ? (b > 0 ? a > INT64_MAX / b : b < INT64_MIN / a) :
        (a < 0 ? (b > 0 ? a < INT64_MIN / b : b < 0 && a < INT64_MAX / b) : false))
        fail("inteiro fora do intervalo de 64 bits");
    return a * b;
}
/* The sign of a remainder follows the divisor, as in the VM. */
static int64_t mod_i(int64_t a, int64_t b) {
    if (b == 0) fail("divisão por zero");
    if (b == -1) return 0; /* INT64_MIN % -1 overflows in C. */
    int64_t rest = a % b;
    return rest != 0 && (rest < 0) != (b < 0) ? rest + b : rest;
}
static int64_t idiv_i(int64_t a, int64_t b) {
    if (b == 0) fail("divisão por zero");
    if (b == -1) return sub_i(0, a);
    return a / b - (a % b != 0 && (a < 0) != (b < 0));
}
static int64_t shr_i(int64_t a, int64_t b) {
    if (b < 0 || b > 63) fail("o deslocamento deve ficar entre 0 e 63");
    return a < 0 ? ~(~a >> b) : a >> b;
}
static int64_t shl_i(int64_t a, int64_t b) {
    int64_t limit = shr_i(INT64_MAX, b);
    if (a > limit || a < -limit - 1) fail("inteiro fora do intervalo de 64 bits");
    return a < 0 ? ~(int64_t)((((uint64_t)~a + 1) << b) - 1) : a << b;
}
static int64_t whole(double value) {
    if (value < -9223372036854775808.0 || value >= 9223372036854775808.0) fail("inteiro fora do intervalo de 64 bits");
    return (int64_t)value;
}
static double mod_f(double a, double b) {
    if (b == 0) fail("divisão por zero");
    double rest = fmod(a, b);
    if (rest == 0) return copysign(0.0, b);
    return (rest < 0) != (b < 0) ? rest + b : rest;
}
static double checked_f(double value) { if (!isfinite(value)) fail("float deve ser finito"); return value; }
static int64_t power_i(int64_t base, int64_t exponent) {
    int64_t result = 1;
    if (exponent < 0) fail("pow com int exige expoente a partir de 0; para outros, use float");
    if (base == 0 || base == 1) return exponent ? base : 1;
    if (base == -1) return exponent % 2 ? -1 : 1;
    /* Any other base overflows after at most 64 steps. */
    while (exponent--) result = mul_i(result, base);
    return result;
}
static double power_f(double base, double exponent) {
    if ((base == 0 && exponent < 0) || (base < 0 && exponent != floor(exponent))) fail("pow não tem resultado para esses valores");
    return checked_f(pow(base, exponent));
}
static double divide(double a, double b) { if (b == 0) fail("divisão por zero"); return checked_f(a / b); }
"""
