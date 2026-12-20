"""C runtime embedded in generated Mini programs."""

PRELUDE = r"""
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <limits.h>
#include <string.h>

static bool text_starts_with(const char *text, const char *prefix) {
    size_t n = strlen(prefix);
    return strlen(text) >= n && memcmp(text, prefix, n) == 0;
}

static bool text_ends_with(const char *text, const char *suffix) {
    size_t n = strlen(suffix), length = strlen(text);
    return length >= n && memcmp(text + length - n, suffix, n) == 0;
}
#include <stddef.h>
#include <setjmp.h>

typedef struct MiniRoots { struct MiniRoots *prev; void * volatile *slots; size_t count; } MiniRoots;
static MiniRoots *mini_roots = NULL;
static void **mini_globals = NULL;
static size_t mini_global_count = 0;
typedef struct MiniHandler {
    jmp_buf env; struct MiniHandler *prev; void *scratch_mark; MiniRoots *roots;
} MiniHandler;
static MiniHandler *mini_handler = NULL;
static const char *mini_error = NULL;
static void mini_unwind_scratch(void *mark);
static void fail(const char *message) {
    mini_error = message;
    if (mini_handler) {
        mini_unwind_scratch(mini_handler->scratch_mark);
        mini_roots = mini_handler->roots;
        longjmp(mini_handler->env, 1);
    }
    fprintf(stderr, "%s\n", message); exit(1);
}
static bool fail_assert(void) { fail("assert failed"); return false; }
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
static MiniAllocation *mini_buckets[8192];
static size_t mini_live = 0, mini_threshold = 1048576;
#ifdef MINI_GC_STATS
static size_t mini_gc_runs = 0, mini_gc_reclaimed = 0;
#endif
static size_t mini_bucket(uintptr_t address) {
    return (size_t)((address >> 4) ^ (address >> 17)) % 8192;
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
}
static void *mini_alloc(size_t size) {
    static bool initialized = false;
    if (!initialized) { if (atexit(mini_release_all)) fail("cannot register cleanup"); initialized = true; }
    if (size > SIZE_MAX - sizeof(MiniAllocation)) fail("allocation overflow");
    MiniAllocation *a = calloc(1, sizeof(*a) + size);
    if (!a) fail("out of memory");
    a->info.size = size; a->info.next = mini_allocations;
    a->info.scan = true;
    size_t bucket = mini_bucket((uintptr_t)(a + 1));
    a->info.bucket_next = mini_buckets[bucket]; mini_buckets[bucket] = a;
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
    mini_live -= a->info.size;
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
static void *mini_array(size_t n, size_t size) {
    if (size && n > SIZE_MAX / size) fail("allocation overflow");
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
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) fail("integer overflow");
    return a + b;
}
static int64_t sub_i(int64_t a, int64_t b) {
    if ((b < 0 && a > INT64_MAX + b) || (b > 0 && a < INT64_MIN + b)) fail("integer overflow");
    return a - b;
}
static int64_t mul_i(int64_t a, int64_t b) {
    if (a > 0 ? (b > 0 ? a > INT64_MAX / b : b < INT64_MIN / a) :
        (a < 0 ? (b > 0 ? a < INT64_MIN / b : b < 0 && a < INT64_MAX / b) : false))
        fail("integer overflow");
    return a * b;
}
static double checked_f(double value) { if (!isfinite(value)) fail("non-finite float"); return value; }
static double divide(double a, double b) { if (b == 0) fail("division by zero"); return checked_f(a / b); }
static int64_t text_len(const char *s) {
    int64_t n = 0;
    for (const unsigned char *p = (const unsigned char *)s; *p; ++p)
        if ((*p & 0xc0) != 0x80) ++n;
    return n;
}
static size_t utf8_width(unsigned char c) {
    return c < 0x80 ? 1 : c < 0xe0 ? 2 : c < 0xf0 ? 3 : 4;
}
static const char *text_piece(const char *s, size_t width) {
    char *piece = mini_alloc(width + 1);
    (((MiniAllocation *)piece) - 1)->info.scan = false;
    memcpy(piece, s, width);
    return piece;
}
static const char *text_at(const char *s, int64_t index) {
    int64_t length = text_len(s);
    if (index < 0) index += length;
    if (index < 0 || index >= length) fail("index out of bounds");
    while (index--) s += utf8_width((unsigned char)*s);
    return text_piece(s, utf8_width((unsigned char)*s));
}
static const char *text_add(const char *a, const char *b) {
    size_t n = strlen(a), m = strlen(b);
    if (m > SIZE_MAX - n - 1) fail("string overflow");
    char *out = mini_alloc(n + m + 1);
    (((MiniAllocation *)out) - 1)->info.scan = false;
    if (!out) fail("out of memory");
    memcpy(out, a, n);
    memcpy(out + n, b, m + 1);
    return out;
}
static const char *text_copy(const char *source) {
    size_t size = strlen(source) + 1;
    char *copy = mini_alloc(size);
    (((MiniAllocation *)copy) - 1)->info.scan = false;
    memcpy(copy, source, size);
    return copy;
}
static double root(double a) { if (a < 0) fail("negative square root"); return sqrt(a); }
static void print_float_inline(double value) {
    if (isnan(value)) { fputs("nan", stdout); return; }
    if (isinf(value)) { fputs(value < 0 ? "-inf" : "inf", stdout); return; }
    char scientific[64], digits[32];
    double magnitude = fabs(value);
    for (int precision = 0; precision <= 16; ++precision) {
        snprintf(scientific, sizeof(scientific), "%.*e", precision, magnitude);
        if (strtod(scientific, NULL) == magnitude) break;
    }
    char *exponent = strchr(scientific, 'e');
    if (!exponent) fail("float formatting error");
    int power = atoi(exponent + 1), count = 0;
    for (char *p = scientific; p < exponent; ++p)
        if (*p != '.') digits[count++] = *p;
    digits[count] = 0;
    if (signbit(value)) putchar('-');
    if (power < -4 || power >= 16) {
        putchar(digits[0]);
        if (count > 1) { putchar('.'); fputs(digits + 1, stdout); }
        printf("e%+03d", power);
    } else if (power < 0) {
        fputs("0.", stdout);
        for (int i = -1; i > power; --i) putchar('0');
        fputs(digits, stdout);
    } else if (power + 1 >= count) {
        fputs(digits, stdout);
        for (int i = count; i < power + 1; ++i) putchar('0');
        fputs(".0", stdout);
    } else {
        fwrite(digits, 1, power + 1, stdout);
        putchar('.'); fputs(digits + power + 1, stdout);
    }
}
static void print_float(double value) { print_float_inline(value); putchar('\n'); }
static void print_repr_text(const char *s) {
    char quote = strchr(s, '\'') && !strchr(s, '"') ? '"' : '\'';
    putchar(quote);
    for (const unsigned char *p = (const unsigned char *)s; *p; ++p) {
        if (*p == (unsigned char)quote || *p == '\\') { putchar('\\'); putchar(*p); }
        else if (*p == '\n') fputs("\\n", stdout);
        else if (*p == '\r') fputs("\\r", stdout);
        else if (*p == '\t') fputs("\\t", stdout);
        else if (*p < 32 || *p == 127) printf("\\x%02x", (unsigned)*p);
        else putchar(*p);
    }
    putchar(quote);
}
typedef struct MiniList MiniList;
typedef union { int64_t i; double f; bool b; const char *s; void *p; } MiniValue;
typedef struct { int tag; MiniValue value; } MiniVariant;
static MiniVariant *variant_new(int tag, MiniValue value) {
    MiniVariant *v = mini_alloc(sizeof(*v)); v->tag = tag; v->value = value; return v;
}
static MiniValue variant_value(MiniVariant *v, int required) {
    if (required == 3 ? v->tag != 3 : (v->tag != 1 && v->tag != 2)) fail("unwrap failed");
    return v->value;
}
struct MiniList { size_t len, cap; MiniValue *items; };
static MiniList *list_new(size_t n) {
    MiniList *l = mini_alloc(sizeof(*l));
    if (!l) fail("out of memory");
    l->len = n; l->cap = n; l->items = n ? mini_array(n, sizeof(MiniValue)) : NULL;
    if (n && !l->items) fail("out of memory");
    return l;
}
static bool list_append(MiniList *l, MiniValue value) {
    if (l->len == l->cap) {
        size_t cap = l->cap ? l->cap * 2 : 4;
        if (cap < l->cap || cap > SIZE_MAX / sizeof(MiniValue)) fail("list overflow");
        MiniValue *items = mini_resize(l->items, cap * sizeof(MiniValue));
        if (!items) fail("out of memory");
        l->items = items; l->cap = cap;
    }
    l->items[l->len++] = value;
    return true;
}
static MiniVariant *text_split(const char *text, const char *separator) {
    MiniValue error = {0};
    if (!*separator) {
        error.s = "Separador vazio";
        return variant_new(3, error);
    }
    size_t width = strlen(separator), count = 1;
    const char *cursor = text, *next;
    while ((next = strstr(cursor, separator)) != NULL) {
        if (++count > 1000000) {
            error.s = "Limite de tamanho de coleção atingido";
            return variant_new(3, error);
        }
        cursor = next + width;
    }
    MiniList *list = list_new(count);
    cursor = text;
    for (size_t i = 0; i < count; ++i) {
        next = strstr(cursor, separator);
        list->items[i].s = text_piece(cursor, next ? (size_t)(next - cursor) : strlen(cursor));
        if (next) cursor = next + width;
    }
    MiniValue result = {0};
    result.p = list;
    return variant_new(2, result);
}
static const char *text_join(MiniList *list, const char *separator) {
    size_t total = 0, width = strlen(separator);
    for (size_t i = 0; i < list->len; ++i) {
        size_t n = strlen(list->items[i].s);
        if (n > SIZE_MAX - total || (i && width > SIZE_MAX - total - n)) fail("string overflow");
        total += n + (i ? width : 0);
    }
    if (total == SIZE_MAX) fail("string overflow");
    char *result = mini_alloc(total + 1), *out = result;
    for (size_t i = 0; i < list->len; ++i) {
        if (i) { memcpy(out, separator, width); out += width; }
        size_t n = strlen(list->items[i].s);
        memcpy(out, list->items[i].s, n); out += n;
    }
    *out = 0;
    return result;
}
static size_t list_index(MiniList *l, int64_t i) {
    if (i < 0) i += (int64_t)l->len;
    if (i < 0 || (uint64_t)i >= l->len) fail("index out of bounds");
    return (size_t)i;
}
typedef struct MiniScratch { MiniList *list; struct MiniScratch *prev; } MiniScratch;
static MiniScratch *mini_scratch = NULL;
void *mini_scratch_root(void) { return mini_scratch; }
static void *mini_scratch_mark(void) { return mini_scratch; }
static MiniList *scratch_list(MiniList *list) {
    MiniScratch *entry = mini_alloc(sizeof(*entry));
    entry->list = list; entry->prev = mini_scratch; mini_scratch = entry;
    return list;
}
static void list_discard(MiniList *list) {
    if (!mini_scratch || mini_scratch->list != list) {
        fprintf(stderr, "invalid scratch order\n"); exit(1);
    }
    MiniScratch *entry = mini_scratch;
    mini_scratch = entry->prev;
    mini_free(list->items); mini_free(list); mini_free(entry);
}
static void mini_unwind_scratch(void *mark) {
    while (mini_scratch && mini_scratch != mark) list_discard(mini_scratch->list);
}
typedef struct { MiniValue key, value; } MiniEntry;
typedef struct { size_t len, cap; char key_type; MiniEntry *items; } MiniDict;
static MiniDict *dict_new(char key_type) {
    MiniDict *d = mini_alloc(sizeof(*d));
    if (!d) fail("out of memory");
    d->key_type = key_type;
    return d;
}
static bool key_equal(char type, MiniValue a, MiniValue b) {
    if (type == 's') return strcmp(a.s, b.s) == 0;
    if (type == 'b') return a.b == b.b;
    return a.i == b.i;
}
static size_t dict_find(MiniDict *d, MiniValue key) {
    for (size_t i = 0; i < d->len; ++i)
        if (key_equal(d->key_type, d->items[i].key, key)) return i;
    return d->len;
}
static MiniValue dict_get(MiniDict *d, MiniValue key) {
    size_t i = dict_find(d, key);
    if (i == d->len) fail("key not found");
    return d->items[i].value;
}
static void dict_put(MiniDict *d, MiniValue key, MiniValue value) {
    size_t i = dict_find(d, key);
    if (i == d->len) {
        if (d->len == d->cap) {
            size_t cap = d->cap ? d->cap * 2 : 4;
            if (cap < d->cap || cap > SIZE_MAX / sizeof(MiniEntry)) fail("dictionary overflow");
            MiniEntry *items = mini_resize(d->items, cap * sizeof(MiniEntry));
            if (!items) fail("out of memory");
            d->items = items; d->cap = cap;
        }
        d->items[i].key = key; ++d->len;
    }
    d->items[i].value = value;
}
static MiniList *dict_key_list(MiniDict *d) {
    MiniList *l = list_new(d->len);
    for (size_t i = 0; i < d->len; ++i) l->items[i] = d->items[i].key;
    return l;
}
static MiniList *dict_keys(MiniDict *d) { return scratch_list(dict_key_list(d)); }
static MiniVariant *dict_get_option(MiniDict *d, MiniValue key) {
    size_t i = dict_find(d, key);
    MiniValue value = {0};
    if (i == d->len) return variant_new(0, value);
    return variant_new(1, d->items[i].value);
}
static MiniList *text_chars(const char *s) {
    MiniList *list = list_new((size_t)text_len(s));
    for (size_t i = 0; i < list->len; ++i) {
        size_t width = utf8_width((unsigned char)*s);
        list->items[i].s = text_piece(s, width); s += width;
    }
    return scratch_list(list);
}
static MiniList *range_list(int64_t start, int64_t end) {
    uint64_t count = end > start ? (uint64_t)end - (uint64_t)start : 0;
    if (count > 100000) fail("range too large");
    MiniList *list = list_new((size_t)count);
    for (size_t i = 0; i < list->len; ++i) list->items[i].i = add_i(start, (int64_t)i);
    return list;
}
static MiniList *list_copy(MiniList *source) {
    MiniList *copy = list_new(source->len);
    if (source->len) memcpy(copy->items, source->items, source->len * sizeof(MiniValue));
    return scratch_list(copy);
}
"""

FFI_PRELUDE = r"""
#ifdef _WIN32
#include <windows.h>
static void *mini_symbol(const char *library, const char *symbol) {
    HMODULE handle = LoadLibraryA(library);
    if (!handle) fail("cannot load library");
    FARPROC address = GetProcAddress(handle, symbol);
    if (!address) fail("cannot load symbol");
    return (void *)address;
}
#else
#include <dlfcn.h>
static void *mini_symbol(const char *library, const char *symbol) {
    void *handle = dlopen(library, RTLD_NOW | RTLD_LOCAL);
    if (!handle) fail("cannot load library");
    void *address = dlsym(handle, symbol);
    if (!address) fail("cannot load symbol");
    return address;
}
#endif
"""

