"""C helpers for JSON, which enter only the programs that use it."""

SOURCE = r"""
#include <errno.h>
enum { JSON_DEPTH = 500, JSON_DIGITS = 4300 };
/* The characters that have a short escape, and the letter of each one. */
static const char json_special[] = "\"\\/\b\f\n\r\t", json_letters[] = "\"\\/bfnrt";
/* A text that grows while something writes to it. */
typedef struct { char *text; size_t used, room; } JsonOut;
static void json_put(JsonOut *out, const char *text, size_t size) {
    if (size >= out->room - out->used) {
        if (size > SIZE_MAX / 4 || out->room > SIZE_MAX / 4) too_long();
        size_t room = (out->room + size) * 2 + 32;
        char *next = mini_resize(out->text, room);
        out->text = next; out->room = room;
    }
    if (size) memcpy(out->text + out->used, text, size);
    out->used += size;
}
static void json_put_text(JsonOut *out, const char *text) { json_put(out, text, strlen(text)); }
static const char *json_done(JsonOut *out) {
    json_put(out, "", 1);
    const char *text = text_piece(out->text, out->used - 1);
    mini_free(out->text);
    return text;
}
static void json_quote(JsonOut *out, const char *text) {
    json_put(out, "\"", 1);
    for (;;) {
        size_t plain = 0;
        while ((unsigned char)text[plain] >= 0x20 && text[plain] != '"' && text[plain] != '\\') ++plain;
        json_put(out, text, plain);
        text += plain;
        if (!*text) break;
        const char *place = strchr(json_special, *text);
        char code[8] = {'\\', 0};
        if (place) code[1] = json_letters[place - json_special];
        else snprintf(code, sizeof(code), "\\u%04x", (unsigned)(unsigned char)*text);
        json_put_text(out, code);
        ++text;
    }
    json_put(out, "\"", 1);
}
/* Write a value given its type: i, f, b, s, j for json, and l and d before the type of what a list or a dictionary holds. */
static void json_write(JsonOut *out, const char *type, MiniValue value) {
    if (*type == 'j') {
        MiniJson *json = value.p;
        if (json->type == 'n') json_put_text(out, "null");
        else if (json->type == 'i') json_put_text(out, json->value.s);
        else {
            char inner[3] = {json->type, json->type == 'l' || json->type == 'd' ? 'j' : 0, 0};
            json_write(out, inner, json->value);
        }
    } else if (*type == 'l') {
        MiniList *list = value.p;
        json_put(out, "[", 1);
        for (size_t i = 0; i < list->len; ++i) {
            if (i) json_put(out, ", ", 2);
            json_write(out, type + 1, list->items[i]);
        }
        json_put(out, "]", 1);
    } else if (*type == 'd') {
        MiniDict *dict = value.p;
        json_put(out, "{", 1);
        dict_pack(dict);
        for (size_t i = 0; i < dict->len; ++i) {
            if (i) json_put(out, ", ", 2);
            json_quote(out, dict->items[i].key.s);
            json_put(out, ": ", 2);
            json_write(out, type + 1, dict->items[i].value);
        }
        json_put(out, "}", 1);
    } else if (*type == 's') json_quote(out, value.s);
    else json_put_text(out, *type == 'b' ? (value.b ? "true" : "false") : *type == 'f' ? float_text(value.f) : integer_text(value.i));
}
static const char *json_stringify(const char *type, MiniValue value) {
    JsonOut out = {0};
    json_write(&out, type, value);
    return json_done(&out);
}
static const char *json_text(MiniJson *json) {
    MiniValue value = {0}; value.p = json;
    return json_stringify("j", value);
}
static MiniJson *json_new(char type) {
    MiniJson *json = mini_alloc(sizeof(*json)); json->type = type; return json;
}
static const char json_deep[] = "JSON excede a profundidade máxima";
static MiniJson *json_int(int64_t value) { MiniJson *json = json_new('i'); json->value.s = integer_text(value); return json; }
static MiniJson *json_float(double value) { MiniJson *json = json_new('f'); json->value.f = value; return json; }
static MiniJson *json_bool(bool value) { MiniJson *json = json_new('b'); json->value.b = value; return json; }
static MiniJson *json_string(const char *value) { MiniJson *json = json_new('s'); json->value.s = value; return json; }
/* Return the json of a list or dictionary of json values, which becomes part of it. */
static MiniJson *json_around(MiniJson *json, short depth) {
    if (depth >= JSON_DEPTH) fail(json_deep);
    json->depth = (short)(depth + 1);
    return json;
}
static MiniJson *json_list(MiniList *list) {
    MiniJson *json = json_new('l'); json->value.p = list;
    short depth = 0;
    for (size_t i = 0; i < list->len; ++i) if (((MiniJson *)list->items[i].p)->depth > depth) depth = ((MiniJson *)list->items[i].p)->depth;
    return json_around(json, depth);
}
static MiniJson *json_dict(MiniDict *dict) {
    MiniJson *json = json_new('d'); json->value.p = dict;
    short depth = 0;
    for (size_t i = 0; i < dict->len; ++i) if (((MiniJson *)dict->items[i].value.p)->depth > depth) depth = ((MiniJson *)dict->items[i].value.p)->depth;
    return json_around(json, depth);
}
/* What is wrong ends the reading, and halves and zeros only matter in a text without other errors. */
typedef struct { const char *start, *at, *error; bool half, zero; } JsonReader;
static bool json_wrong(JsonReader *in, const char *at, const char *message) {
    int64_t line = 1, column = 1;
    for (const char *p = in->start; p < at; ++p) {
        if (*p == '\n') { ++line; column = 1; }
        else if (((unsigned char)*p & 0xc0) != 0x80) ++column;
    }
    const char *place = text_add(text_add("JSON inválido na linha ", integer_text(line)), text_add(", coluna ", integer_text(column)));
    in->error = text_add(text_add(place, ": "), message);
    return false;
}
static void json_space(JsonReader *in) { in->at += strspn(in->at, " \t\n\r"); }
static bool json_digits(const char *at, uint32_t *code) {
    *code = 0;
    for (int i = 0; i < 4; ++i) {
        char c = at[i];
        int digit = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
        if (digit < 0) return false;
        *code = *code * 16 + (uint32_t)digit;
    }
    return true;
}
static bool json_read_text(JsonReader *in, const char **text) {
    const char *begin = in->at++;
    JsonOut out = {0};
    for (;;) {
        const char *at = in->at;
        while ((unsigned char)*at >= 0x20 && *at != '"' && *at != '\\') ++at;
        if (*at == '"' && !out.used) { *text = text_piece(in->at, (size_t)(at - in->at)); in->at = at + 1; mini_free(out.text); return true; }
        json_put(&out, in->at, (size_t)(at - in->at));
        in->at = at + 1;
        if (*at == '"') break;
        if (!*at || (*at == '\\' && !at[1])) return json_wrong(in, begin, "texto sem aspas de fechamento");
        if (*at != '\\') return json_wrong(in, at, "caractere de controle dentro de um texto");
        in->at = at + 2;
        if (at[1] != 'u') {
            const char *place = strchr(json_letters, at[1]);
            if (!place) return json_wrong(in, at, "sequência de escape inválida");
            json_put(&out, &json_special[place - json_letters], 1);
            continue;
        }
        uint32_t code, low;
        if (!json_digits(at + 2, &code)) return json_wrong(in, at + 1, "\\u exige quatro dígitos hexadecimais");
        in->at = at + 6;
        if (code >= 0xd800 && code < 0xdc00 && at[6] == '\\' && at[7] == 'u') {
            if (!json_digits(at + 8, &low)) return json_wrong(in, at + 7, "\\u exige quatro dígitos hexadecimais");
            if (low >= 0xdc00 && low < 0xe000) { code = 0x10000 + ((code - 0xd800) << 10) + (low - 0xdc00); in->at = at + 12; }
        }
        if (code >= 0xd800 && code < 0xe000) in->half = true;
        else if (!code) in->zero = true;
        else { char bytes[4]; json_put(&out, bytes, put_code(bytes, code)); }
    }
    *text = json_done(&out);
    return true;
}
static MiniJson *json_number(JsonReader *in) {
    const char *begin = in->at, *at = begin + (*begin == '-');
    size_t whole_digits = *at == '0' ? 1 : strspn(at, "0123456789"), digits;
    if (!whole_digits) { json_wrong(in, begin, "esperado um valor"); return NULL; }
    at += whole_digits;
    bool real = false;
    if (*at == '.' && (digits = strspn(at + 1, "0123456789")) > 0) { real = true; at += 1 + digits; }
    if (*at == 'e' || *at == 'E') {
        size_t sign = at[1] == '+' || at[1] == '-';
        digits = strspn(at + 1 + sign, "0123456789");
        if (digits) { real = true; at += 1 + sign + digits; }
    }
    const char *text = text_piece(begin, (size_t)(at - begin));
    MiniJson *json = json_new(real ? 'f' : 'i');
    in->at = at;
    if (real) {
        json->value.f = strtod(text, NULL);
        if (!isfinite(json->value.f)) { in->error = text_add("Número JSON fora do intervalo: ", text); return NULL; }
        mini_free((void *)text);
    } else {
        json->value.s = strcmp(text, "-0") == 0 ? "0" : text;
        if (whole_digits > JSON_DIGITS) { in->error = "Número JSON com dígitos demais"; return NULL; }
    }
    return json;
}
static MiniJson *json_read(JsonReader *in) {
    static const char *const constants[] = {"NaN", "Infinity", "-Infinity"};
    MiniValue key = {0}, value = {0};
    const char *comma;
    if (*in->at == '"') {
        const char *text;
        if (!json_read_text(in, &text)) return NULL;
        return json_string(text);
    }
    if (*in->at == '[') {
        MiniList *list = list_new(0);
        ++in->at; json_space(in);
        if (*in->at == ']') { ++in->at; return json_list(list); }
        for (;;) {
            if (!(value.p = json_read(in))) return NULL;
            list_append(list, value);
            json_space(in);
            if (*in->at == ']') { ++in->at; return json_list(list); }
            if (*in->at != ',') { json_wrong(in, in->at, "esperado ',' ou o fechamento"); return NULL; }
            comma = in->at++;
            json_space(in);
            if (*in->at == ']') { json_wrong(in, comma, "vírgula sobrando antes do fechamento"); return NULL; }
        }
    }
    if (*in->at == '{') {
        MiniDict *dict = dict_new("s");
        ++in->at; json_space(in);
        if (*in->at == '}') { ++in->at; return json_dict(dict); }
        for (;;) {
            if (*in->at != '"') { json_wrong(in, in->at, "esperado um nome entre aspas duplas"); return NULL; }
            if (!json_read_text(in, &key.s)) return NULL;
            json_space(in);
            if (*in->at != ':') { json_wrong(in, in->at, "esperado ':' depois do nome"); return NULL; }
            ++in->at; json_space(in);
            if (!(value.p = json_read(in))) return NULL;
            dict_put(dict, "s", key, value);
            json_space(in);
            if (*in->at == '}') { ++in->at; return json_dict(dict); }
            if (*in->at != ',') { json_wrong(in, in->at, "esperado ',' ou o fechamento"); return NULL; }
            comma = in->at++;
            json_space(in);
            if (*in->at == '}') { json_wrong(in, comma, "vírgula sobrando antes do fechamento"); return NULL; }
        }
    }
    if (text_starts_with(in->at, "null")) { in->at += 4; return json_new('n'); }
    if (text_starts_with(in->at, "true")) { in->at += 4; return json_bool(true); }
    if (text_starts_with(in->at, "false")) { in->at += 5; return json_bool(false); }
    for (size_t i = 0; i < 3; ++i)
        if (text_starts_with(in->at, constants[i])) { in->error = text_add("Constante JSON inválida: ", constants[i]); return NULL; }
    return json_number(in);
}
/* The brackets outside of texts tell the depth before anything is read. */
static bool json_too_deep(const char *text) {
    int64_t depth = 0;
    for (; *text; ++text) {
        if (*text == '"') {
            for (++text; *text && *text != '"'; ++text) if (*text == '\\' && text[1]) ++text;
            if (!*text) return false;
        } else if (*text == '[' || *text == '{') { if (++depth > JSON_DEPTH) return true; }
        else if (*text == ']' || *text == '}') --depth;
    }
    return false;
}
static MiniVariant *json_parse(const char *text) {
    JsonReader in = {text, text, NULL, false, false};
    MiniValue value = {0};
    if (json_too_deep(text)) in.error = json_deep;
    else {
        json_space(&in);
        value.p = json_read(&in);
        if (!in.error) json_space(&in);
        if (in.error) {}
        else if (*in.at) json_wrong(&in, in.at, "texto depois do fim do valor");
        else if (in.half) in.error = "JSON com metade de um caractere Unicode";
        else if (in.zero) in.error = "String com byte nulo não é suportada no backend C";
    }
    if (!in.error) return variant_new(2, value);
    value.s = in.error;
    return variant_new(3, value);
}
static MiniVariant *json_get(MiniJson *json, const char *name) {
    MiniValue key = {0}; key.s = name;
    size_t i = json->type == 'd' ? dict_find(json->value.p, key) : NO_ENTRY;
    return i == NO_ENTRY ? variant_new(0, (MiniValue){0}) : variant_new(1, ((MiniDict *)json->value.p)->items[i].value);
}
static MiniVariant *json_as_string(MiniJson *json) {
    return json->type == 's' ? variant_new(1, json->value) : variant_new(0, (MiniValue){0});
}
static MiniVariant *json_as_int(MiniJson *json) {
    MiniValue value = {0};
    if (json->type != 'i') return variant_new(0, value);
    errno = 0;
    value.i = strtoll(json->value.s, NULL, 10);
    return errno == ERANGE ? variant_new(0, (MiniValue){0}) : variant_new(1, value);
}
static MiniVariant *json_as_float(MiniJson *json) {
    MiniValue value = json->value;
    if (json->type == 'i') value.f = strtod(json->value.s, NULL);
    else if (json->type != 'f') return variant_new(0, (MiniValue){0});
    return isfinite(value.f) ? variant_new(1, value) : variant_new(0, (MiniValue){0});
}
static MiniVariant *json_as_bool(MiniJson *json) {
    return json->type == 'b' ? variant_new(1, json->value) : variant_new(0, (MiniValue){0});
}
/* The program can change the list that it receives, so it is a new one. */
static MiniVariant *json_as_list(MiniJson *json) {
    MiniValue value = {0};
    if (json->type != 'l') return variant_new(0, value);
    value.p = list_slice(json->value.p, 0, INT64_MAX);
    return variant_new(1, value);
}
static MiniVariant *json_keys(MiniJson *json) {
    MiniValue value = {0};
    if (json->type != 'd') return variant_new(0, value);
    value.p = dict_key_list(json->value.p);
    return variant_new(1, value);
}
/* What from_json found wrong, and the names and positions that lead to it. */
typedef struct { const char *path, *problem; } JsonFault;
static bool json_refuse(JsonFault *fault, const char *expected, MiniJson *json) {
    char type = json->type;
    const char *found = type == 'n' ? "null" : type == 'b' ? "bool" : type == 'i' ? "int" : type == 'f' ? "float"
        : type == 's' ? "string" : type == 'l' ? "lista" : "objeto";
    fault->problem = text_add(text_add("esperado ", expected), text_add(", recebido ", found));
    return false;
}
static bool json_missing(JsonFault *fault, const char *name) { fault->problem = text_add("falta o campo ", name); return false; }
static bool json_inside(JsonFault *fault, const char *place) {
    fault->path = text_add(place, *fault->path && *fault->path != '[' ? text_add(".", fault->path) : fault->path);
    return false;
}
static bool json_inside_item(JsonFault *fault, size_t i) { return json_inside(fault, text_add("[", text_add(integer_text((int64_t)i), "]"))); }
static bool json_inside_key(JsonFault *fault, const char *key) {
    JsonOut out = {0};
    json_put(&out, "[", 1); json_quote(&out, key); json_put(&out, "]", 1);
    return json_inside(fault, json_done(&out));
}
static MiniVariant *json_fault(JsonFault *fault) {
    MiniValue value = {0};
    value.s = *fault->path ? text_add(text_add(fault->path, ": "), fault->problem) : fault->problem;
    return variant_new(3, value);
}
static MiniVariant *json_whole(MiniJson *json) { MiniValue value = {0}; value.p = json; return variant_new(2, value); }
static MiniJson *json_field(MiniJson *json, const char *name) {
    MiniValue key = {0}; key.s = name;
    size_t i = dict_find(json->value.p, key);
    return i == NO_ENTRY ? NULL : ((MiniDict *)json->value.p)->items[i].value.p;
}
static bool json_to_json(MiniJson *json, MiniJson **out, JsonFault *fault) { (void)fault; *out = json; return true; }
static bool json_to_string(MiniJson *json, const char **out, JsonFault *fault) {
    if (json->type != 's') return json_refuse(fault, "string", json);
    *out = json->value.s;
    return true;
}
static bool json_to_bool(MiniJson *json, bool *out, JsonFault *fault) {
    if (json->type != 'b') return json_refuse(fault, "bool", json);
    *out = json->value.b;
    return true;
}
static bool json_to_int(MiniJson *json, int64_t *out, JsonFault *fault) {
    if (json->type != 'i') return json_refuse(fault, "int", json);
    errno = 0;
    *out = strtoll(json->value.s, NULL, 10);
    if (errno != ERANGE) return true;
    fault->problem = "inteiro fora de 64 bits";
    return false;
}
static bool json_to_float(MiniJson *json, double *out, JsonFault *fault) {
    if (json->type != 'i' && json->type != 'f') return json_refuse(fault, "float", json);
    *out = json->type == 'i' ? strtod(json->value.s, NULL) : json->value.f;
    if (isfinite(*out)) return true;
    fault->problem = "número fora do intervalo de float";
    return false;
}
/* An integer of any size and a float are equal when they are exactly the same number. */
static bool json_same_number(const char *integer, double real) {
    char text[400];
    if (real != floor(real)) return false;
    snprintf(text, sizeof(text), "%.0f", real == 0 ? 0.0 : real);
    return strcmp(integer, text) == 0;
}
static bool json_equal(MiniJson *a, MiniJson *b) {
    if (a == b) return true;
    if (a->type != b->type) {
        if (a->type == 'i' && b->type == 'f') return json_same_number(a->value.s, b->value.f);
        return a->type == 'f' && b->type == 'i' && json_same_number(b->value.s, a->value.f);
    }
    if (a->type == 'l') {
        MiniList *x = a->value.p, *y = b->value.p;
        if (x->len != y->len) return false;
        for (size_t i = 0; i < x->len; ++i) if (!json_equal(x->items[i].p, y->items[i].p)) return false;
        return true;
    }
    if (a->type == 'd') {
        MiniDict *x = a->value.p, *y = b->value.p;
        if (x->len != y->len) return false;
        for (size_t i = 0; i < x->len; ++i) {
            size_t j = dict_find(y, x->items[i].key);
            if (j == NO_ENTRY || !json_equal(x->items[i].value.p, y->items[j].value.p)) return false;
        }
        return true;
    }
    if (a->type == 'b') return a->value.b == b->value.b;
    if (a->type == 'f') return a->value.f == b->value.f;
    return a->type == 'n' || strcmp(a->value.s, b->value.s) == 0;
}
"""


def json_runtime():
    return SOURCE
