"""C runtime source fragment."""
SOURCE = r"""typedef struct MiniList MiniList;
typedef union { int64_t i; double f; bool b; const char *s; void *p; } MiniValue;
typedef struct { int tag; MiniValue value; } MiniVariant;
/* The type is n, b, i, f, s, l or d, and the value of an integer is its text, because it can have any size.
   The depth is how many lists and objects are one inside another. */
typedef struct { char type; short depth; MiniValue value; } MiniJson;
/* A function receives its own value, which holds the variables that it keeps. */
typedef void (*MiniCode)(void);
typedef struct { MiniCode code; const char *label; MiniValue captures[]; } MiniFunction;
static MiniFunction *function_new(MiniCode code, size_t count) {
    MiniFunction *f = mini_alloc(sizeof(*f) + count * sizeof(MiniValue));
    f->code = code; f->label = "fn"; return f;
}
static MiniVariant *variant_new(int tag, MiniValue value) {
    MiniVariant *v = mini_alloc(sizeof(*v)); v->tag = tag; v->value = value; return v;
}
static const char *value_text(char type, MiniValue value) {
    return type == 's' ? value.s : type == 'i' ? integer_text(value.i) : type == 'f' ? float_text(value.f)
        : type == 'b' ? (value.b ? "true" : "false") : "...";
}
static MiniValue variant_value(MiniVariant *v, char error_type) {
    if (v->tag == 0) fail("unwrap falhou: Nothing");
    if (v->tag == 3) fail(text_add(text_add("unwrap falhou: Err(", value_text(error_type, v->value)), ")"));
    return v->value;
}
static MiniValue variant_error(MiniVariant *v) {
    if (v->tag != 3) fail("unwrap_err exige Err");
    return v->value;
}
static MiniVariant *result_context(MiniVariant *v, const char *context) {
    if (v->tag == 2) return v;
    MiniValue error = {0};
    error.s = text_add(text_add(context, ": "), v->value.s);
    return variant_new(3, error);
}
struct MiniList { size_t len, cap; MiniValue *items; };
static MiniList *list_new(size_t n) {
    MiniList *l = mini_alloc(sizeof(*l));
    l->len = n; l->cap = n; l->items = n ? mini_array(n, sizeof(MiniValue)) : NULL;
    return l;
}
static bool list_append(MiniList *l, MiniValue value) {
    if (l->len == l->cap) {
        size_t cap = l->cap ? l->cap * 2 : 4;
        if (cap < l->cap || cap > SIZE_MAX / sizeof(MiniValue)) no_memory();
        MiniValue *items = mini_resize(l->items, cap * sizeof(MiniValue));
        l->items = items; l->cap = cap;
    }
    l->items[l->len++] = value;
    return true;
}
static MiniVariant *text_split(const char *text, const char *separator) {
    MiniValue error = {0};
    if (!*separator) fail("split_text exige um separador");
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
        if (n > SIZE_MAX - total || (i && width > SIZE_MAX - total - n)) too_long();
        total += n + (i ? width : 0);
    }
    if (total == SIZE_MAX) too_long();
    char *result = mini_alloc(total + 1), *out = result;
    for (size_t i = 0; i < list->len; ++i) {
        if (i) { memcpy(out, separator, width); out += width; }
        size_t n = strlen(list->items[i].s);
        memcpy(out, list->items[i].s, n); out += n;
    }
    *out = 0;
    return result;
}
static void check_size(MiniList *l, size_t expected) {
    if (l->len != expected)
        fail(text_add(text_add(text_add("tamanho de lista incompatível: esperado ", integer_text((int64_t)expected)),
                               ", recebido "), integer_text((int64_t)l->len)));
}
static size_t list_index(MiniList *l, int64_t i) {
    if (i < 0) i += (int64_t)l->len;
    if (i < 0 || (uint64_t)i >= l->len) fail("Índice fora do intervalo");
    return (size_t)i;
}
/* Compare values, given a text with the types: s, f, i or, for a tuple, those of its values between parentheses.
   The fields of a tuple are generic, so they are one MiniValue after another. The text only advances after equal values. */
static int value_order(const char **type, MiniValue a, MiniValue b) {
    switch (*(*type)++) {
    case 's': return strcmp(a.s, b.s);
    case 'f': return (a.f > b.f) - (a.f < b.f);
    case 'i': return (a.i > b.i) - (a.i < b.i);
    case 'b': return a.b - b.b;
    }
    const MiniValue *x = a.p, *y = b.p;
    for (; **type != ')'; ++x, ++y) {
        int order = value_order(type, *x, *y);
        if (order) return order;
    }
    ++*type;
    return 0;
}
static int tuple_order(const char *type, void *a, void *b) {
    return value_order(&type, (MiniValue){.p = a}, (MiniValue){.p = b});
}
static bool sorts_before(const char *type, MiniValue a, MiniValue b) {
    return *type == 's' ? strcmp(a.s, b.s) < 0 : *type == 'f' ? a.f < b.f : *type == 'i' ? a.i < b.i : value_order(&type, a, b) < 0;
}
static bool entry_before(const char *type, MiniList *keys, MiniValue a, MiniValue b) {
    return keys ? sorts_before(type, keys->items[a.i], keys->items[b.i]) : sorts_before(type, a, b);
}
/* Merge sort, which keeps equal elements in order as the VM does. With keys, the elements are positions of keys. */
static MiniList *list_merge_sort(MiniList *source, MiniList *keys, const char *type) {
    size_t n = source->len;
    MiniList *list = list_new(n);
    if (!n) return list;
    MiniValue *from = list->items, *to = mini_array(n, sizeof(MiniValue));
    memcpy(from, source->items, n * sizeof(MiniValue));
    for (size_t width = 1; width < n; width *= 2) {
        for (size_t start = 0; start < n; start += 2 * width) {
            size_t middle = n - start < width ? n : start + width, end = n - middle < width ? n : middle + width;
            size_t a = start, b = middle;
            for (size_t i = start; i < end; ++i)
                to[i] = b < end && (a == middle || entry_before(type, keys, from[b], from[a])) ? from[b++] : from[a++];
        }
        MiniValue *swap = from; from = to; to = swap;
    }
    list->items = from;
    mini_free(to);
    return list;
}
static MiniList *list_sort(MiniList *source, const char *type) { return list_merge_sort(source, NULL, type); }
/* Return the positions of the elements in the order of their keys. */
static MiniList *sorted_positions(MiniList *keys, const char *type) {
    MiniList *positions = list_new(keys->len);
    for (size_t i = 0; i < keys->len; ++i) positions->items[i].i = (int64_t)i;
    return list_merge_sort(positions, keys, type);
}
/* Keep the first of the equal elements, which is also the first of them in the sorted positions. */
static MiniList *list_unique(MiniList *source, const char *type) {
    MiniList *sorted = sorted_positions(source, type), *kept = list_new(source->len), *result = list_new(0);
    for (size_t i = 0; i < source->len; ++i) {
        size_t position = (size_t)sorted->items[i].i;
        kept->items[position].b = !i || sorts_before(type, source->items[sorted->items[i - 1].i], source->items[position]);
    }
    for (size_t i = 0; i < source->len; ++i)
        if (kept->items[i].b) list_append(result, source->items[i]);
    return result;
}
static MiniValue list_extreme(MiniList *list, const char *type, bool smallest) {
    if (!list->len) fail(smallest ? "min exige uma lista com elementos" : "max exige uma lista com elementos");
    MiniValue found = list->items[0];
    for (size_t i = 1; i < list->len; ++i) {
        MiniValue item = list->items[i];
        if (smallest ? sorts_before(type, item, found) : sorts_before(type, found, item)) found = item;
    }
    return found;
}
/* Fill a list with the elements of another in the order of their keys. */
static void list_arrange(MiniList *result, MiniList *source, MiniList *keys, const char *type) {
    MiniList *sorted = sorted_positions(keys, type);
    for (size_t i = 0; i < source->len; ++i) result->items[i] = source->items[sorted->items[i].i];
}
static MiniList *list_slice(MiniList *source, int64_t start, int64_t end) {
    start = slice_position(start, (int64_t)source->len); end = slice_position(end, (int64_t)source->len);
    MiniList *list = list_new(end > start ? (size_t)(end - start) : 0);
    if (list->len) memcpy(list->items, source->items + start, list->len * sizeof(MiniValue));
    return list;
}
static MiniList *list_join(MiniList *a, MiniList *b) {
    if (a->len > SIZE_MAX / sizeof(MiniValue) - b->len) no_memory();
    MiniList *list = list_new(a->len + b->len);
    if (a->len) memcpy(list->items, a->items, a->len * sizeof(MiniValue));
    if (b->len) memcpy(list->items + a->len, b->items, b->len * sizeof(MiniValue));
    return list;
}
static MiniList *list_repeat(MiniList *source, int64_t times) {
    size_t count = times > 0 ? (size_t)times : 0, size = source->len;
    if (size && count > SIZE_MAX / sizeof(MiniValue) / size) no_memory();
    MiniList *list = list_new(size * count);
    for (size_t i = 0; i < list->len; i += size) memcpy(list->items + i, source->items, size * sizeof(MiniValue));
    return list;
}
static MiniValue list_remove(MiniList *list, int64_t position) {
    size_t i = list_index(list, position);
    MiniValue value = list->items[i];
    memmove(list->items + i, list->items + i + 1, (--list->len - i) * sizeof(MiniValue));
    return value;
}
static bool list_insert(MiniList *list, int64_t position, MiniValue value) {
    int64_t length = (int64_t)list->len;
    if (position < -length || position > length)
        fail(text_add(text_add(text_add("insert: posição ", integer_text(position)), " fora da lista de tamanho "),
                      integer_text(length)));
    size_t i = (size_t)(position < 0 ? position + length : position);
    list_append(list, value);
    memmove(list->items + i + 1, list->items + i, ((size_t)length - i) * sizeof(MiniValue));
    list->items[i] = value;
    return true;
}
static MiniList *list_reverse(MiniList *source) {
    MiniList *list = list_new(source->len);
    for (size_t i = 0; i < list->len; ++i) list->items[i] = source->items[list->len - 1 - i];
    return list;
}
static int64_t sum_i(MiniList *list, int64_t total) {
    for (size_t i = 0; i < list->len; ++i) total = add_i(total, list->items[i].i);
    return total;
}
static double sum_f(MiniList *list, double total) {
    for (size_t i = 0; i < list->len; ++i) total = checked_f(total + list->items[i].f);
    return total;
}
static MiniVariant *position_option(int64_t position) {
    MiniValue value = {0};
    value.i = position < 0 ? 0 : position;
    return variant_new(position >= 0, value);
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
typedef struct { MiniValue key, value; bool removed; } MiniEntry;
/* Entries keep insertion order. Larger dictionaries also have a hash index whose slots
   hold the position of an entry plus one. A removed entry keeps its place, so that no other
   one moves, until something goes through the entries or needs room. A set has only keys. */
typedef struct { size_t len, used, cap; const char *key_type; MiniEntry *items; size_t *slots, slot_count; } MiniDict;
static const size_t NO_ENTRY = SIZE_MAX;
static MiniDict *dict_new(const char *key_type) {
    MiniDict *d = mini_alloc(sizeof(*d));
    d->key_type = key_type;
    return d;
}
static bool key_equal(const char *type, MiniValue a, MiniValue b) {
    return *type == 's' ? strcmp(a.s, b.s) == 0 : *type == 'i' ? a.i == b.i : value_order(&type, a, b) == 0;
}
/* Add a key to a hash. The text with its type advances as in value_order. */
static uint64_t hash_key(const char **type, MiniValue key, uint64_t hash) {
    switch (*(*type)++) {
    case 's':
        for (const unsigned char *p = (const unsigned char *)key.s; *p; ++p) hash = (hash ^ *p) * UINT64_C(1099511628211);
        return (hash ^ 255) * UINT64_C(1099511628211);
    case 'b': return (hash ^ (uint64_t)key.b) * UINT64_C(11400714819323198485);
    case 'i': hash = (hash ^ (uint64_t)key.i) * UINT64_C(11400714819323198485); return hash ^ (hash >> 32);
    }
    for (const MiniValue *x = key.p; **type != ')'; ++x) hash = hash_key(type, *x, hash);
    ++*type;
    return hash;
}
static size_t key_hash(const char *type, MiniValue key) {
    uint64_t hash = hash_key(&type, key, UINT64_C(14695981039346656037));
    return (size_t)(hash ^ (hash >> 32));
}
static const char *key_text(const char **type, MiniValue key) {
    char kind = *(*type)++;
    if (kind != '(') return kind == 's' ? text_repr(key.s) : value_text(kind, key);
    const char *text = "(";
    for (const MiniValue *x = key.p; **type != ')'; ++x) text = text_add(text_add(text, x == key.p ? "" : ", "), key_text(type, *x));
    ++*type;
    return text_add(text, ")");
}
static size_t *dict_slot(MiniDict *d, MiniValue key) {
    size_t mask = d->slot_count - 1, i = key_hash(d->key_type, key) & mask;
    while (d->slots[i]) {
        MiniEntry *entry = &d->items[d->slots[i] - 1];
        if (!entry->removed && key_equal(d->key_type, entry->key, key)) break;
        i = (i + 1) & mask;
    }
    return &d->slots[i];
}
static void dict_fill_slots(MiniDict *d) {
    for (size_t i = 0; i < d->used; ++i)
        if (!d->items[i].removed) *dict_slot(d, d->items[i].key) = i + 1;
}
static void dict_index(MiniDict *d) {
    if (d->slot_count ? d->used <= d->slot_count / 2 : d->used <= 8) {
        if (d->slot_count) *dict_slot(d, d->items[d->used - 1].key) = d->used;
        return;
    }
    mini_free(d->slots);
    d->slots = NULL;
    d->slot_count = d->slot_count ? d->slot_count * 2 : 32;
    d->slots = mini_array(d->slot_count, sizeof(size_t));
    (((MiniAllocation *)d->slots) - 1)->info.scan = false;
    dict_fill_slots(d);
}
/* Take out the removed entries, so that the first len entries are all that there is. */
static void dict_pack(MiniDict *d) {
    if (d->used == d->len) return;
    size_t kept = 0;
    for (size_t i = 0; i < d->used; ++i)
        if (!d->items[i].removed) d->items[kept++] = d->items[i];
    memset(d->items + kept, 0, (d->used - kept) * sizeof(MiniEntry));
    d->used = kept;
    if (d->slot_count) {
        memset(d->slots, 0, d->slot_count * sizeof(size_t));
        dict_fill_slots(d);
    }
}
static void dict_make_room(MiniDict *d) {
    if (d->used < d->cap) return;
    if (d->used > d->len && d->len <= d->cap / 2) { dict_pack(d); return; }
    size_t cap = d->cap ? d->cap * 2 : 4;
    if (cap < d->cap || cap > SIZE_MAX / sizeof(MiniEntry)) no_memory();
    MiniEntry *items = mini_resize(d->items, cap * sizeof(MiniEntry));
    d->items = items; d->cap = cap;
}
static size_t dict_find(MiniDict *d, MiniValue key) {
    if (d->slot_count) {
        size_t slot = *dict_slot(d, key);
        return slot ? slot - 1 : NO_ENTRY;
    }
    for (size_t i = 0; i < d->used; ++i)
        if (!d->items[i].removed && key_equal(d->key_type, d->items[i].key, key)) return i;
    return NO_ENTRY;
}
static size_t dict_position(MiniDict *d, const char *type, MiniValue key) {
    size_t i = dict_find(d, key);
    if (i == NO_ENTRY) fail(text_add("Chave não encontrada: ", *type == '(' ? key_text(&type, key) : value_text(*type, key)));
    return i;
}
static MiniValue dict_get(MiniDict *d, const char *type, MiniValue key) { return d->items[dict_position(d, type, key)].value; }
/* The first key tells the type of a dictionary that was written as {}. */
static void dict_put(MiniDict *d, const char *type, MiniValue key, MiniValue value) {
    d->key_type = type;
    size_t i = dict_find(d, key);
    if (i == NO_ENTRY) {
        dict_make_room(d);
        i = d->used++;
        d->items[i].key = key; d->items[i].removed = false; ++d->len;
        dict_index(d);
    }
    d->items[i].value = value;
}
static void dict_erase(MiniDict *d, size_t i) {
    memset(&d->items[i], 0, sizeof(MiniEntry));
    d->items[i].removed = true; --d->len;
}
static MiniValue dict_remove(MiniDict *d, const char *type, MiniValue key) {
    size_t i = dict_position(d, type, key);
    MiniValue value = d->items[i].value;
    dict_erase(d, i);
    return value;
}
static MiniList *dict_key_list(MiniDict *d) {
    dict_pack(d);
    MiniList *l = list_new(d->len);
    for (size_t i = 0; i < d->len; ++i) l->items[i] = d->items[i].key;
    return l;
}
static MiniList *dict_value_list(MiniDict *d) {
    dict_pack(d);
    MiniList *l = list_new(d->len);
    for (size_t i = 0; i < d->len; ++i) l->items[i] = d->items[i].value;
    return l;
}
static MiniList *dict_values(MiniDict *d) { return scratch_list(dict_value_list(d)); }
static MiniList *dict_keys(MiniDict *d) { return scratch_list(dict_key_list(d)); }
static MiniVariant *dict_get_option(MiniDict *d, MiniValue key) {
    size_t i = dict_find(d, key);
    MiniValue value = {0};
    if (i == NO_ENTRY) return variant_new(0, value);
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
static MiniList *range_list(int64_t start, int64_t end, int64_t step) {
    if (!step) fail("range exige passo diferente de zero");
    uint64_t distance = step > 0 ? (uint64_t)end - (uint64_t)start : (uint64_t)start - (uint64_t)end;
    uint64_t size = step > 0 ? (uint64_t)step : 0 - (uint64_t)step;
    uint64_t count = (step > 0 ? end > start : end < start) ? (distance - 1) / size + 1 : 0;
    if (count > 1000000) fail("range excede 1000000 elementos");
    MiniList *list = list_new((size_t)count);
    for (size_t i = 0; i < list->len; ++i) list->items[i].i = i ? list->items[i - 1].i + step : start;
    return list;
}
static MiniDict *dict_clone(MiniDict *source) {
    MiniDict *copy = dict_new(source->key_type);
    dict_pack(source);
    for (size_t i = 0; i < source->len; ++i) dict_put(copy, source->key_type, source->items[i].key, source->items[i].value);
    return copy;
}
static bool set_add(MiniDict *set, const char *type, MiniValue item) {
    MiniValue nothing = {0};
    size_t before = set->len;
    dict_put(set, type, item, nothing);
    return set->len != before;
}
static bool set_remove(MiniDict *set, MiniValue item) {
    size_t i = dict_find(set, item);
    if (i == NO_ENTRY) return false;
    dict_erase(set, i);
    return true;
}
static MiniDict *set_from_list(const char *type, MiniList *list) {
    MiniDict *set = dict_new(type);
    for (size_t i = 0; i < list->len; ++i) set_add(set, type, list->items[i]);
    return set;
}
static MiniDict *set_union(const char *type, MiniDict *a, MiniDict *b) {
    MiniDict *set = dict_clone(a);
    dict_pack(b);
    for (size_t i = 0; i < b->len; ++i) set_add(set, type, b->items[i].key);
    return set;
}
/* Keep the values of a set that are in another, or those that are not. */
static MiniDict *set_select(const char *type, MiniDict *a, MiniDict *b, bool present) {
    MiniDict *set = dict_new(type);
    dict_pack(a);
    for (size_t i = 0; i < a->len; ++i)
        if ((dict_find(b, a->items[i].key) != NO_ENTRY) == present) set_add(set, type, a->items[i].key);
    return set;
}
static MiniList *list_clone(MiniList *source) {
    MiniList *copy = list_new(source->len);
    if (source->len) memcpy(copy->items, source->items, source->len * sizeof(MiniValue));
    return copy;
}
/* The copy that a loop goes through, which it discards at the end. */
static MiniList *list_copy(MiniList *source) { return scratch_list(list_clone(source)); }
"""
