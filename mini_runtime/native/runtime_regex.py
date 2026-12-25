"""C runtime of the regular expressions, which follows the engine of mini_runtime/runtime/regex.py step by step.

Only programs that use them receive it, with the tables of the characters that Python considers letters and digits.
"""
from functools import lru_cache

SOURCE = r"""
/* What a step accepts: ranges of characters and classes. The answers for ASCII are ready. */
typedef struct { uint32_t low, high; } RegexRange;
typedef struct { uint32_t ascii[4]; RegexRange *ranges; size_t count; unsigned classes; bool negated; } RegexSet;
enum { REGEX_DIGIT = 1, REGEX_WORD = 2, REGEX_SPACE = 4, REGEX_OTHERS = 8 };
/* The nodes of a parsed expression and the steps of its program. */
enum { REGEX_SET, REGEX_CHECK, REGEX_SEQUENCE, REGEX_OPTIONS, REGEX_GROUP, REGEX_REPEAT };
enum { REGEX_ACCEPT, REGEX_HOLDS, REGEX_SPLIT, REGEX_JUMP, REGEX_SAVE, REGEX_MATCH };
typedef struct RegexNode RegexNode;
struct RegexNode { int kind; RegexNode *first, *next; RegexSet *set; size_t value; int64_t low, high; bool lazy; };
typedef struct { int kind; RegexSet *set; size_t to, other; } RegexStep;
typedef struct { size_t at, value; bool restore; } RegexPending;
typedef struct { size_t *steps, *slots; } RegexThreads;
typedef struct Regex Regex;
struct Regex {
    Regex *next; const char *source;
    size_t groups, size, emitted, round;
    RegexStep *steps;
    /* The sets that can start a match, unless it can be empty or depend on the position. */
    bool has_first; RegexSet **first; size_t first_count;
    size_t *seen, *slots; RegexPending *pending; RegexThreads now, following;
};
typedef struct { uint32_t *text; size_t size, index, groups, depth; } RegexParser;
enum { REGEX_MAX = 1000, REGEX_MAX_STEPS = 2000, REGEX_MAX_GROUPS = 50, REGEX_KEPT = 32 };

static bool regex_in_table(uint32_t code, const uint32_t (*table)[2], size_t count) {
    size_t low = 0;
    while (low < count) {
        size_t middle = low + (count - low) / 2;
        if (code < table[middle][0]) count = middle;
        else if (code > table[middle][1]) low = middle + 1;
        else return true;
    }
    return false;
}
static bool regex_digit(uint32_t code) { return code >= '0' && code <= '9'; }
static bool regex_letter(uint32_t code) {
    if (code < 128) return regex_digit(code) || (code >= 'a' && code <= 'z') || (code >= 'A' && code <= 'Z');
    return regex_in_table(code, regex_letters, sizeof(regex_letters) / sizeof(*regex_letters));
}
static bool regex_word(uint32_t code) { return code == '_' || regex_letter(code); }
static bool regex_test_set(const RegexSet *set, uint32_t code) {
    bool found = false;
    for (size_t i = 0; i < set->count && !found; ++i) found = set->ranges[i].low <= code && code <= set->ranges[i].high;
    for (unsigned side = 0; side < 2 && !found; ++side) {
        unsigned classes = side ? set->classes / REGEX_OTHERS : set->classes % REGEX_OTHERS;
        found = ((classes & REGEX_DIGIT) && regex_digit(code) != (side == 1)) ||
                ((classes & REGEX_WORD) && regex_word(code) != (side == 1)) ||
                ((classes & REGEX_SPACE) && space_code(code) != (side == 1));
    }
    return found != set->negated;
}
static bool regex_accepts(const RegexSet *set, uint32_t code) {
    return code < 128 ? set->ascii[code / 32] >> code % 32 & 1 : regex_test_set(set, code);
}

static void regex_error(const char *message, size_t index) {
    fail(text_add(text_add(text_add("Expressão regular inválida na posição ", integer_text((int64_t)index + 1)), ": "), message));
}
static uint32_t regex_current(RegexParser *p) { return p->index < p->size ? p->text[p->index] : 0; }
static bool regex_one_of(uint32_t code, const char *list) { return code && code < 128 && strchr(list, (int)code); }
static bool regex_take(RegexParser *p, uint32_t code) {
    if (regex_current(p) != code) return false;
    ++p->index; return true;
}
static RegexNode *regex_node(int kind, RegexNode *first) {
    RegexNode *node = mini_alloc(sizeof(*node));
    node->kind = kind; node->first = first; return node;
}
static RegexNode *regex_set_node(RegexSet *set) {
    for (uint32_t code = 0; code < 128; ++code)
        if (regex_test_set(set, code)) set->ascii[code / 32] |= UINT32_C(1) << code % 32;
    RegexNode *node = regex_node(REGEX_SET, NULL);
    node->set = set; return node;
}
static RegexSet *regex_new_set(size_t ranges) {
    RegexSet *set = mini_alloc(sizeof(*set));
    set->ranges = mini_array(ranges, sizeof(RegexRange)); return set;
}
static void regex_add_range(RegexSet *set, uint32_t low, uint32_t high) {
    set->ranges[set->count].low = low; set->ranges[set->count++].high = high;
}
/* Read what comes after a backslash. A class, such as \d, goes to classes and the result is 0. */
static uint32_t regex_escape(RegexParser *p, size_t start, unsigned *classes) {
    uint32_t code = regex_current(p);
    ++p->index;
    switch (code) {
        case 0: regex_error("falta o caractere depois de '\\'", start); break;
        case 'd': *classes |= REGEX_DIGIT; return 0;
        case 'w': *classes |= REGEX_WORD; return 0;
        case 's': *classes |= REGEX_SPACE; return 0;
        case 'D': *classes |= REGEX_DIGIT * REGEX_OTHERS; return 0;
        case 'W': *classes |= REGEX_WORD * REGEX_OTHERS; return 0;
        case 'S': *classes |= REGEX_SPACE * REGEX_OTHERS; return 0;
        case 'n': return '\n';
        case 't': return '\t';
        case 'r': return '\r';
        default: break;
    }
    if (regex_digit(code) || regex_in_table(code, regex_digits, sizeof(regex_digits) / sizeof(*regex_digits)))
        regex_error("referência a um grupo não é aceita", start);
    if (regex_letter(code)) regex_error(text_add("escape desconhecido: \\", char_from_code(code)), start);
    return code;
}
static uint32_t regex_set_item(RegexParser *p, size_t start, unsigned *classes) {
    uint32_t code = regex_current(p);
    ++p->index;
    if (!code) regex_error("'[' sem ']'", start);
    return code == '\\' ? regex_escape(p, p->index - 1, classes) : code;
}
static RegexNode *regex_character_set(RegexParser *p, size_t start) {
    RegexSet *set = regex_new_set(p->size);
    set->negated = regex_take(p, '^');
    for (bool first = true; first || regex_current(p) != ']'; first = false) {
        if (!regex_current(p)) regex_error("'[' sem ']'", start);
        size_t position = p->index;
        uint32_t low = regex_set_item(p, start, &set->classes);
        if (regex_current(p) == '-' && p->index + 1 < p->size && p->text[p->index + 1] != ']') {
            ++p->index;
            uint32_t high = regex_set_item(p, start, &set->classes);
            if (!low || !high || high < low) regex_error("intervalo inválido", position);
            regex_add_range(set, low, high);
        } else if (low) regex_add_range(set, low, low);
    }
    ++p->index;
    return regex_set_node(set);
}
static RegexNode *regex_alternatives(RegexParser *p);
static RegexNode *regex_group(RegexParser *p, size_t start) {
    size_t number = 0;
    if (regex_take(p, '?')) {
        if (!regex_take(p, ':')) regex_error("esperado (?:...); outras formas de (? não são aceitas", start);
    } else if ((number = ++p->groups) > REGEX_MAX_GROUPS) regex_error("mais de 50 grupos", start);
    if (++p->depth > REGEX_MAX_GROUPS) regex_error("grupos demais uns dentro dos outros", start);
    RegexNode *node = regex_alternatives(p);
    --p->depth;
    if (!regex_take(p, ')')) regex_error("'(' sem ')'", start);
    if (!number) return node;
    node = regex_node(REGEX_GROUP, node);
    node->value = number; return node;
}
static RegexNode *regex_check(uint32_t code) {
    RegexNode *node = regex_node(REGEX_CHECK, NULL);
    node->value = code; return node;
}
static RegexNode *regex_atom(RegexParser *p) {
    size_t start = p->index;
    uint32_t code = regex_current(p);
    ++p->index;
    if (code == '(') return regex_group(p, start);
    if (code == '[') return regex_character_set(p, start);
    if (code == '^' || code == '$') return regex_check(code);
    if (code == '\b') regex_error("a string trocou \\b por outro caractere; para o limite de uma palavra, escreva \\\\b", start);
    if (regex_one_of(code, "*+?")) regex_error("não há o que repetir", start);
    if (code == '{') regex_error("para o texto '{', use \\\\{", start);
    RegexSet *set = regex_new_set(1);
    if (code == '.') { set->negated = true; code = '\n'; }
    else if (code == '\\') {
        if (regex_one_of(regex_current(p), "bB")) return regex_check(p->text[p->index++]);
        code = regex_escape(p, start, &set->classes);
    }
    if (code) regex_add_range(set, code, code);
    return regex_set_node(set);
}
static int64_t regex_number(RegexParser *p) {
    size_t start = p->index;
    int64_t value = 0;
    for (; regex_digit(regex_current(p)); ++p->index)
        if (value <= REGEX_MAX) value = value * 10 + (int64_t)(regex_current(p) - '0');
    if (p->index == start) regex_error("esperada a quantidade de repetições; para o texto '{', use \\\\{", p->index);
    if (p->index - start > 4 || value > REGEX_MAX) regex_error("mais de 1000 repetições", start);
    return value;
}
static RegexNode *regex_repeated(RegexParser *p, RegexNode *node) {
    size_t start = p->index;
    int64_t low = 0, high = -1; /* -1 stands for no limit. */
    if (regex_take(p, '+')) low = 1;
    else if (regex_take(p, '?')) high = 1;
    else if (regex_take(p, '{')) {
        low = high = regex_number(p);
        if (regex_take(p, ',')) high = regex_current(p) == '}' ? -1 : regex_number(p);
        if (!regex_take(p, '}')) regex_error("esperado '}'", p->index);
        if (high >= 0 && high < low) regex_error("o máximo de repetições é menor que o mínimo", start);
    } else if (!regex_take(p, '*')) return node;
    if (node->kind == REGEX_CHECK) regex_error("não há o que repetir", start);
    node = regex_node(REGEX_REPEAT, node);
    node->low = low; node->high = high; node->lazy = regex_take(p, '?');
    if (regex_one_of(regex_current(p), "*+?{")) regex_error("repetição de uma repetição; use (?:...)", p->index);
    return node;
}
static RegexNode *regex_sequence(RegexParser *p) {
    RegexNode *node = regex_node(REGEX_SEQUENCE, NULL), **end = &node->first;
    while (regex_current(p) && !regex_one_of(regex_current(p), "|)")) {
        *end = regex_repeated(p, regex_atom(p)); end = &(*end)->next;
    }
    return node;
}
static RegexNode *regex_alternatives(RegexParser *p) {
    RegexNode *first = regex_sequence(p), *last = first;
    while (regex_take(p, '|')) { last->next = regex_sequence(p); last = last->next; }
    return first == last ? first : regex_node(REGEX_OPTIONS, first);
}

static void regex_too_large(void) { fail("Expressão regular grande demais; diminua as repetições"); }
static size_t regex_add(Regex *r, int kind, size_t to, size_t other) {
    if (r->size >= REGEX_MAX_STEPS) regex_too_large();
    RegexStep *step = &r->steps[r->size];
    step->kind = kind; step->to = to; step->other = other;
    return r->size++;
}
static void regex_emit(Regex *r, RegexNode *node);
static void regex_emit_options(Regex *r, RegexNode *option) {
    size_t *ends = mini_array(REGEX_MAX + 1, sizeof(size_t)), count = 0;
    for (; option->next; option = option->next) {
        size_t split = regex_add(r, REGEX_SPLIT, 0, 0);
        regex_emit(r, option);
        ends[count++] = regex_add(r, REGEX_JUMP, 0, 0);
        r->steps[split].to = split + 1; r->steps[split].other = r->size;
    }
    regex_emit(r, option);
    while (count) r->steps[ends[--count]].to = r->size;
    mini_free(ends);
}
static void regex_emit_repeat(Regex *r, RegexNode *node) {
    for (int64_t i = 0; i < node->low; ++i) regex_emit(r, node->first);
    size_t start = r->size, *splits = mini_array(REGEX_MAX + 1, sizeof(size_t)), count = 0;
    for (int64_t i = node->high < 0 ? node->low - 1 : node->low; i < (node->high < 0 ? node->low : node->high); ++i) {
        splits[count++] = regex_add(r, REGEX_SPLIT, 0, 0);
        regex_emit(r, node->first);
    }
    if (node->high < 0) regex_add(r, REGEX_JUMP, start, 0);
    while (count) {
        size_t split = splits[--count];
        r->steps[split].to = node->lazy ? r->size : split + 1;
        r->steps[split].other = node->lazy ? split + 1 : r->size;
    }
    mini_free(splits);
}
static void regex_emit(Regex *r, RegexNode *node) {
    /* Repeating something empty adds no step, but it takes time. */
    if (++r->emitted > REGEX_MAX * 10) regex_too_large();
    if (node->kind == REGEX_SET) {
        size_t at = regex_add(r, REGEX_ACCEPT, 0, 0);
        r->steps[at].set = node->set;
    } else if (node->kind == REGEX_CHECK) regex_add(r, REGEX_HOLDS, node->value, 0);
    else if (node->kind == REGEX_SEQUENCE) for (RegexNode *item = node->first; item; item = item->next) regex_emit(r, item);
    else if (node->kind == REGEX_OPTIONS) regex_emit_options(r, node->first);
    else if (node->kind == REGEX_REPEAT) regex_emit_repeat(r, node);
    else {
        regex_add(r, REGEX_SAVE, 2 * node->value, 0);
        regex_emit(r, node->first);
        regex_add(r, REGEX_SAVE, 2 * node->value + 1, 0);
    }
}
static size_t *regex_numbers(size_t rows, size_t columns) {
    size_t *numbers = mini_array(rows * columns, sizeof(size_t));
    (((MiniAllocation *)numbers) - 1)->info.scan = false;
    return numbers;
}
static void regex_find_first(Regex *r) {
    size_t *pending = regex_numbers(2 * r->size + 1, 1), count = 1;
    r->first = mini_array(r->size, sizeof(RegexSet *));
    r->round = 1; r->has_first = true;
    while (count && r->has_first) {
        size_t at = pending[--count];
        RegexStep *step = &r->steps[at];
        if (r->seen[at]) continue;
        r->seen[at] = r->round;
        if (step->kind == REGEX_ACCEPT) {
            size_t i = 0;
            while (i < r->first_count && r->first[i] != step->set) ++i;
            if (i == r->first_count) r->first[r->first_count++] = step->set;
        } else if (step->kind == REGEX_SPLIT) { pending[count++] = step->to; pending[count++] = step->other; }
        else if (step->kind == REGEX_JUMP) pending[count++] = step->to;
        else if (step->kind == REGEX_SAVE) pending[count++] = at + 1;
        else r->has_first = false;
    }
    mini_free(pending);
}
static Regex *regex_compile(const char *source) {
    RegexParser p = {0};
    if (text_len(source) > REGEX_MAX) fail("Expressão regular com mais de 1000 caracteres");
    p.text = mini_array(REGEX_MAX, sizeof(uint32_t));
    for (size_t width; *source; source += width) p.text[p.size++] = text_code(source, &width);
    RegexNode *node = regex_node(REGEX_GROUP, regex_alternatives(&p));
    if (regex_current(&p)) regex_error("')' sem '('", p.index);
    Regex *r = mini_alloc(sizeof(*r));
    r->groups = p.groups;
    r->steps = mini_array(REGEX_MAX_STEPS, sizeof(RegexStep));
    regex_emit(r, node);
    regex_add(r, REGEX_MATCH, 0, 0);
    r->steps = mini_resize(r->steps, r->size * sizeof(RegexStep));
    size_t slots = 2 * r->groups + 2;
    r->seen = regex_numbers(r->size, 1); r->slots = regex_numbers(slots, 1);
    r->pending = mini_array(r->size + 1, sizeof(RegexPending));
    r->now.steps = regex_numbers(r->size, 1); r->now.slots = regex_numbers(r->size, slots);
    r->following.steps = regex_numbers(r->size, 1); r->following.slots = regex_numbers(r->size, slots);
    regex_find_first(r);
    return r;
}
/* The last expressions, the most recent first. The collector keeps them. */
static Regex *regex_get(const char *source) {
    Regex *before = NULL, *r = mini_kept;
    for (size_t count = 1; r && strcmp(r->source, source); ++count) {
        if (count == REGEX_KEPT) { before->next = NULL; r = NULL; break; }
        before = r; r = r->next;
    }
    if (!r) { r = regex_compile(source); r->source = text_copy(source); }
    else if (before) before->next = r->next;
    else return r;
    r->next = mini_kept; mini_kept = r;
    return r;
}

static bool regex_holds(size_t check, const char *text, size_t size, size_t at) {
    if (check == '^') return at == 0;
    if (check == '$') return at == size;
    size_t start = at, width;
    while (start && ((unsigned char)text[--start] & 0xc0) == 0x80) {}
    bool before = at && regex_word(text_code(text + start, &width));
    bool after = at < size && regex_word(text_code(text + at, &width));
    return (before != after) == (check == 'b');
}
/* Skip to a character that can start a match. */
static size_t regex_skip(Regex *r, const char *text, size_t size, size_t at) {
    for (size_t width; at < size; at += width) {
        uint32_t code = text_code(text + at, &width);
        for (size_t i = 0; i < r->first_count; ++i) if (regex_accepts(r->first[i], code)) return at;
    }
    return size;
}
/* Follow a thread up to the character at the position. Return whether it reached the end of the expression. */
static bool regex_follow(Regex *r, size_t at, const char *text, size_t size, size_t position, uint32_t code, size_t width, size_t *count) {
    size_t top = 0, *slots = r->slots;
    r->pending[top++] = (RegexPending){at, 0, false};
    while (top) {
        RegexPending next = r->pending[--top];
        if (next.restore) { slots[next.at] = next.value; continue; }
        for (at = next.at; r->seen[at] != r->round;) {
            RegexStep *step = &r->steps[at];
            r->seen[at] = r->round;
            if (step->kind == REGEX_MATCH) return true;
            if (step->kind == REGEX_ACCEPT) {
                if (position < size && regex_accepts(step->set, code)) {
                    r->following.steps[*count] = at + 1;
                    memcpy(r->following.slots + *count * width, slots, width * sizeof(size_t));
                    ++*count;
                }
                break;
            }
            if (step->kind == REGEX_HOLDS) { if (!regex_holds(step->to, text, size, position)) break; ++at; }
            else if (step->kind == REGEX_JUMP) at = step->to;
            else if (step->kind == REGEX_SPLIT) { r->pending[top++] = (RegexPending){step->other, 0, false}; at = step->to; }
            else {
                if (step->to < width) {
                    r->pending[top++] = (RegexPending){step->to, slots[step->to], true};
                    slots[step->to] = position;
                }
                ++at;
            }
        }
    }
    return false;
}
/* Find the first match from the position. Only the first slots, up to width, are kept in best. */
static bool regex_search(Regex *r, const char *text, size_t size, size_t position, size_t width, size_t *best) {
    size_t count = 0;
    for (bool found = false;;) {
        if (!count && r->has_first && (position = regex_skip(r, text, size, position)) == size) return false;
        if (!found) {
            r->now.steps[count] = 0;
            for (size_t i = 0; i < width; ++i) r->now.slots[count * width + i] = SIZE_MAX;
            ++count;
        }
        size_t step = 0, following = 0;
        uint32_t code = position < size ? text_code(text + position, &step) : 0;
        ++r->round;
        for (size_t i = 0; i < count; ++i) {
            memcpy(r->slots, r->now.slots + i * width, width * sizeof(size_t));
            if (!regex_follow(r, r->now.steps[i], text, size, position, code, width, &following)) continue;
            found = true;
            if (!width) return true;
            memcpy(best, r->slots, width * sizeof(size_t));
            break;
        }
        RegexThreads threads = r->now;
        r->now = r->following; r->following = threads; count = following;
        if (position == size || (found && !count)) return found;
        position += step;
    }
}
/* Find the match after the one in best, whose text does not overlap it. */
static bool regex_next(Regex *r, const char *text, size_t size, bool first, size_t width, size_t *best) {
    size_t position = first ? 0 : best[1];
    if (!first && best[0] == best[1]) {
        if (position == size) return false;
        position += utf8_width((unsigned char)text[position]);
    }
    return regex_search(r, text, size, position, width, best);
}
static bool regex_test(const char *text, const char *source) {
    return regex_search(regex_get(source), text, strlen(text), 0, 0, NULL);
}
static MiniVariant *regex_find(const char *text, const char *source) {
    Regex *r = regex_get(source);
    size_t slots[2 * REGEX_MAX_GROUPS + 2];
    MiniValue result = {0};
    if (!regex_search(r, text, strlen(text), 0, 2 * r->groups + 2, slots)) return variant_new(0, result);
    MiniList *groups = list_new(r->groups + 1);
    for (size_t i = 0; i <= r->groups; ++i) {
        bool present = slots[2 * i] != SIZE_MAX && slots[2 * i + 1] != SIZE_MAX;
        groups->items[i].s = present ? text_piece(text + slots[2 * i], slots[2 * i + 1] - slots[2 * i]) : "";
    }
    result.p = groups;
    return variant_new(1, result);
}
static MiniList *regex_find_all(const char *text, const char *source) {
    Regex *r = regex_get(source);
    MiniList *found = list_new(0);
    size_t slots[2], size = strlen(text);
    for (bool first = true; regex_next(r, text, size, first, 2, slots); first = false) {
        MiniValue value = {0};
        value.s = text_piece(text + slots[0], slots[1] - slots[0]);
        list_append(found, value);
    }
    return found;
}
typedef struct { char *text; size_t size, room; } RegexOutput;
static void regex_write(RegexOutput *out, const char *text, size_t size) {
    if (size >= out->room - out->size) {
        if (size > SIZE_MAX / 4 - out->room) too_long();
        out->room = (out->room + size + 8) * 2;
        out->text = mini_resize(out->text, out->room);
        (((MiniAllocation *)out->text) - 1)->info.scan = false;
    }
    memcpy(out->text + out->size, text, size); out->size += size;
}
static void regex_check_new(const char *new_text, size_t groups) {
    while ((new_text = strchr(new_text, '$')) != NULL) {
        char next = new_text[1];
        if (next >= '0' && next <= '9') {
            if ((size_t)(next - '0') > groups)
                fail(text_add("regex_replace: a expressão não tem o grupo $", integer_text(next - '0')));
        } else if (next != '$') fail("regex_replace: depois de $ vem o número de um grupo; para o próprio sinal, use $$");
        new_text += 2;
    }
}
static const char *regex_replace(const char *text, const char *source, const char *new_text) {
    Regex *r = regex_get(source);
    size_t slots[2 * REGEX_MAX_GROUPS + 2], size = strlen(text), last = 0;
    RegexOutput out = {0};
    regex_check_new(new_text, r->groups);
    regex_write(&out, "", 0);
    for (bool first = true; regex_next(r, text, size, first, 2 * r->groups + 2, slots); first = false) {
        regex_write(&out, text + last, slots[0] - last);
        for (const char *part = new_text, *sign; *part; part = sign + 2) {
            sign = strchr(part, '$');
            regex_write(&out, part, sign ? (size_t)(sign - part) : strlen(part));
            if (!sign) break;
            size_t group = (size_t)(sign[1] - '0');
            if (sign[1] == '$') regex_write(&out, "$", 1);
            else if (slots[2 * group] != SIZE_MAX && slots[2 * group + 1] != SIZE_MAX)
                regex_write(&out, text + slots[2 * group], slots[2 * group + 1] - slots[2 * group]);
        }
        last = slots[1];
    }
    regex_write(&out, text + last, size - last);
    out.text[out.size] = 0;
    return out.text;
}
"""


def table(name, test):
    """Return a C table with the ranges of the characters after ASCII that pass a test."""
    ranges, start = [], None
    for code in range(128, 0x110001):
        found = code < 0x110000 and test(chr(code))
        if found and start is None:
            start = code
        elif not found and start is not None:
            ranges.append(f"{{{start},{code - 1}}}")
            start = None
    lines = [",".join(ranges[at:at + 8]) for at in range(0, len(ranges), 8)]
    return f"static const uint32_t {name}[][2] = {{\n" + ",\n".join(lines) + "\n};\n"


@lru_cache
def regex_runtime():
    return table("regex_letters", str.isalnum) + table("regex_digits", str.isdigit) + SOURCE
