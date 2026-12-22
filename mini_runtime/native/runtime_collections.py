"""C runtime source fragment."""
SOURCE = r"""typedef struct MiniList MiniList;
typedef union { int64_t i; double f; bool b; const char *s; void *p; } MiniValue;
typedef struct { int tag; MiniValue value; } MiniVariant;
static MiniVariant *variant_new(int tag, MiniValue value) {
    MiniVariant *v = mini_alloc(sizeof(*v)); v->tag = tag; v->value = value; return v;
}
static MiniValue variant_value(MiniVariant *v, int required) {
    if (required == 3 ? v->tag != 3 : (v->tag != 1 && v->tag != 2)) fail("unwrap failed");
    return v->value;
}
static MiniVariant *result_context(MiniVariant *v, const char *context) {
    if (v->tag == 2) return v;
    if (v->tag != 3) fail("expected Result");
    MiniValue error = {0};
    error.s = text_add(text_add(context, ": "), v->value.s);
    return variant_new(3, error);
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
/* Entries keep insertion order. Larger dictionaries also have a hash index whose
   slots hold the position of an entry plus one; there is no removal. */
typedef struct { size_t len, cap; char key_type; MiniEntry *items; size_t *slots, slot_count; } MiniDict;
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
static size_t key_hash(char type, MiniValue key) {
    uint64_t hash = UINT64_C(14695981039346656037);
    if (type == 's') {
        for (const unsigned char *p = (const unsigned char *)key.s; *p; ++p)
            hash = (hash ^ *p) * UINT64_C(1099511628211);
    } else hash = (type == 'b' ? (uint64_t)key.b : (uint64_t)key.i) * UINT64_C(11400714819323198485);
    return (size_t)(hash ^ (hash >> 32));
}
static size_t *dict_slot(MiniDict *d, MiniValue key) {
    size_t mask = d->slot_count - 1, i = key_hash(d->key_type, key) & mask;
    while (d->slots[i] && !key_equal(d->key_type, d->items[d->slots[i] - 1].key, key)) i = (i + 1) & mask;
    return &d->slots[i];
}
static void dict_index(MiniDict *d) {
    if (d->slot_count ? d->len <= d->slot_count / 2 : d->len <= 8) {
        if (d->slot_count) *dict_slot(d, d->items[d->len - 1].key) = d->len;
        return;
    }
    mini_free(d->slots);
    d->slots = NULL;
    d->slot_count = d->slot_count ? d->slot_count * 2 : 32;
    d->slots = mini_array(d->slot_count, sizeof(size_t));
    (((MiniAllocation *)d->slots) - 1)->info.scan = false;
    for (size_t i = 0; i < d->len; ++i) *dict_slot(d, d->items[i].key) = i + 1;
}
static size_t dict_find(MiniDict *d, MiniValue key) {
    if (d->slot_count) {
        size_t slot = *dict_slot(d, key);
        return slot ? slot - 1 : d->len;
    }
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
        dict_index(d);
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
