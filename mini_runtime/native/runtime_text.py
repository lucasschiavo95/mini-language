"""C runtime source fragment."""
SOURCE = r"""static int64_t text_len(const char *s) {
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
static const char *integer_text(int64_t value) {
    char buffer[32];
    int count = snprintf(buffer, sizeof(buffer), "%" PRId64, value);
    if (count < 0 || (size_t)count >= sizeof(buffer)) stop("Valor inválido");
    return text_piece(buffer, (size_t)count);
}
static bool space_code(uint32_t c) {
    return (c >= 0x09 && c <= 0x0d) || (c >= 0x1c && c <= 0x20) ||
        c == 0x85 || c == 0xa0 || c == 0x1680 || (c >= 0x2000 && c <= 0x200a) ||
        c == 0x2028 || c == 0x2029 || c == 0x202f || c == 0x205f || c == 0x3000;
}
static size_t text_space_width(const char *s) {
    const unsigned char *p = (const unsigned char *)s;
    uint32_t c = p[0];
    size_t n = 1;
    if (c >= 0xc2 && c <= 0xdf) { c &= 0x1f; n = 2; }
    else if (c >= 0xe0 && c <= 0xef) { c &= 0x0f; n = 3; }
    else if (c >= 0xf0 && c <= 0xf4) { c &= 0x07; n = 4; }
    else if (c >= 0x80) return 0;
    for (size_t i = 1; i < n; ++i) {
        if ((p[i] & 0xc0) != 0x80) return 0;
        c = (c << 6) | (p[i] & 0x3f);
    }
    return space_code(c) ? n : 0;
}
static const char *text_trim(const char *s) {
    size_t width;
    while ((width = text_space_width(s)) != 0) s += width;
    const char *end = s, *p = s;
    while (*p) {
        if ((width = text_space_width(p)) != 0) p += width;
        else { ++p; end = p; }
    }
    return text_piece(s, (size_t)(end - s));
}
static const char *text_at(const char *s, int64_t index) {
    int64_t length = text_len(s);
    if (index < 0) index += length;
    if (index < 0 || index >= length) fail("Índice fora do intervalo");
    while (index--) s += utf8_width((unsigned char)*s);
    return text_piece(s, utf8_width((unsigned char)*s));
}
static const char *text_add(const char *a, const char *b) {
    size_t n = strlen(a), m = strlen(b);
    if (m > SIZE_MAX - n - 1) too_long();
    char *out = mini_alloc(n + m + 1);
    (((MiniAllocation *)out) - 1)->info.scan = false;
    memcpy(out, a, n);
    memcpy(out + n, b, m + 1);
    return out;
}
/* Turn a position that may count from the end into one between 0 and length. */
static int64_t slice_position(int64_t position, int64_t length) {
    if (position < 0) position += length;
    return position < 0 ? 0 : position > length ? length : position;
}
static const char *text_slice(const char *s, int64_t start, int64_t end) {
    int64_t length = text_len(s);
    start = slice_position(start, length); end = slice_position(end, length);
    for (int64_t i = 0; i < start; ++i) s += utf8_width((unsigned char)*s);
    const char *last = s;
    for (int64_t i = start; i < end; ++i) last += utf8_width((unsigned char)*last);
    return text_piece(s, (size_t)(last - s));
}
static const char *text_reverse(const char *s) {
    size_t length = strlen(s);
    char *result = mini_alloc(length + 1), *out = result + length;
    (((MiniAllocation *)result) - 1)->info.scan = false;
    while (*s) {
        size_t width = utf8_width((unsigned char)*s);
        out -= width; memcpy(out, s, width); s += width;
    }
    return result;
}
static const char *text_repeat(const char *s, int64_t times) {
    size_t count = times > 0 ? (size_t)times : 0, size = strlen(s);
    if (size && count > (SIZE_MAX - 1) / size) too_long();
    char *result = mini_alloc(size * count + 1);
    (((MiniAllocation *)result) - 1)->info.scan = false;
    for (size_t i = 0; i < size * count; i += size) memcpy(result + i, s, size);
    return result;
}
/* Return the code of the first character and how many bytes it has. */
static uint32_t text_code(const char *s, size_t *width) {
    *width = utf8_width((unsigned char)*s);
    uint32_t code = (unsigned char)*s & (*width == 1 ? 0x7f : 0xff >> (*width + 1));
    for (size_t i = 1; i < *width; ++i) code = code << 6 | ((unsigned char)s[i] & 0x3f);
    return code;
}
/* Write a character and return its width. */
static size_t put_code(char *out, uint32_t code) {
    size_t width = code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
    for (size_t i = width; --i; code >>= 6) out[i] = (char)(0x80 | (code & 0x3f));
    out[0] = (char)(width == 1 ? code : (0xff00 >> width & 0xff) | code);
    return width;
}
static bool code_in_table(uint32_t code, const uint32_t (*table)[2], size_t count) {
    size_t low = 0;
    while (low < count) {
        size_t middle = low + (count - low) / 2;
        if (code < table[middle][0]) count = middle;
        else if (code > table[middle][1]) low = middle + 1;
        else return true;
    }
    return false;
}
static int64_t char_code(const char *s) {
    size_t width;
    if (text_len(s) != 1) fail("char_code exige um texto com um só caractere");
    return text_code(s, &width);
}
static const char *char_from_code(int64_t code) {
    if (code < 1 || code > 0x10ffff || (code >= 0xd800 && code < 0xe000))
        fail("char_from_code exige um código Unicode, de 1 a 1114111, que seja de um caractere");
    char buffer[4];
    return text_piece(buffer, put_code(buffer, (uint32_t)code));
}
static int64_t text_find(const char *s, const char *piece) {
    const char *found = strstr(s, piece);
    int64_t position = 0;
    if (!found) return -1;
    for (; s < found; s += utf8_width((unsigned char)*s)) ++position;
    return position;
}
static double round_places(double value, int64_t places) {
    char buffer[400];
    if (places < 0 || places > 15) fail("round aceita de 0 a 15 casas");
    snprintf(buffer, sizeof(buffer), "%.*f", (int)places, value);
    value = strtod(buffer, NULL);
    if (!isfinite(value)) fail("float deve ser finito");
    return value;
}
static const char *text_replace(const char *s, const char *old, const char *new_text) {
    size_t width = strlen(old), added = strlen(new_text), count = 0, length = strlen(s);
    if (!width) fail("replace exige um texto para procurar");
    for (const char *p = s; (p = strstr(p, old)) != NULL; p += width) ++count;
    if (added > width && count > (SIZE_MAX - length - 1) / (added - width)) too_long();
    char *result = mini_alloc(length - count * width + count * added + 1), *out = result;
    (((MiniAllocation *)result) - 1)->info.scan = false;
    for (const char *next; (next = strstr(s, old)) != NULL; s = next + width) {
        memcpy(out, s, (size_t)(next - s)); out += next - s;
        memcpy(out, new_text, added); out += added;
    }
    memcpy(out, s, strlen(s) + 1);
    return result;
}
static const char *text_copy(const char *source) {
    size_t size = strlen(source) + 1;
    char *copy = mini_alloc(size);
    (((MiniAllocation *)copy) - 1)->info.scan = false;
    memcpy(copy, source, size);
    return copy;
}
static double root(double a) { if (a < 0) fail("sqrt exige número não negativo"); return sqrt(a); }
static void format_float(double value, char out[64]) {
    if (isnan(value)) { strcpy(out, "nan"); return; }
    if (isinf(value)) { strcpy(out, value < 0 ? "-inf" : "inf"); return; }
    char scientific[64], digits[32];
    double magnitude = fabs(value);
    for (int precision = 0; precision <= 16; ++precision) {
        snprintf(scientific, sizeof(scientific), "%.*e", precision, magnitude);
        if (strtod(scientific, NULL) == magnitude) break;
    }
    char *exponent = strchr(scientific, 'e');
    if (!exponent) stop("Valor inválido");
    int power = atoi(exponent + 1), count = 0;
    for (char *p = scientific; p < exponent; ++p)
        if (*p != '.') digits[count++] = *p;
    digits[count] = 0;
    char *cursor = out;
    if (signbit(value)) *cursor++ = '-';
    if (power < -4 || power >= 16) {
        *cursor++ = digits[0];
        if (count > 1) { *cursor++ = '.'; memcpy(cursor, digits + 1, count - 1); cursor += count - 1; }
        snprintf(cursor, 64 - (size_t)(cursor - out), "e%+03d", power);
    } else if (power < 0) {
        *cursor++ = '0'; *cursor++ = '.';
        for (int i = -1; i > power; --i) *cursor++ = '0';
        strcpy(cursor, digits);
    } else if (power + 1 >= count) {
        memcpy(cursor, digits, count); cursor += count;
        for (int i = count; i < power + 1; ++i) *cursor++ = '0';
        strcpy(cursor, ".0");
    } else {
        memcpy(cursor, digits, power + 1); cursor += power + 1;
        *cursor++ = '.'; strcpy(cursor, digits + power + 1);
    }
}
static const char *float_text(double value) {
    char buffer[64]; format_float(value, buffer);
    return text_piece(buffer, strlen(buffer));
}
static const char *places_text(double value, int64_t places) {
    char buffer[400];
    if (places < 0) return float_text(value);
    int count = snprintf(buffer, sizeof(buffer), "%.*f", (int)places, value);
    if (count < 0 || (size_t)count >= sizeof(buffer)) stop("Valor inválido");
    /* A value that rounds to zero has no sign. */
    const char *text = buffer + (buffer[strspn(buffer, "-0.")] == 0 && *buffer == '-');
    return text_piece(text, strlen(text));
}
static const char *marked_text(const char *text, const char *marks) {
    size_t count = strlen(marks), sign = *text == '-', digits = strspn(text + sign, "0123456789"), at = 0;
    if (!count) return text;
    char *result = mini_alloc(strlen(text) + digits / 3 + 1);
    (((MiniAllocation *)result) - 1)->info.scan = false;
    for (size_t i = 0; text[i]; ++i) {
        size_t place = i - sign;
        if (count > 1 && i > sign && place < digits && (digits - place) % 3 == 0) result[at++] = marks[0];
        result[at++] = text[i] == '.' ? marks[count - 1] : text[i];
    }
    result[at] = 0;
    return result;
}
/* The text of an integer in the base of a letter, or with the marks of thousands. */
static const char *based_text(int64_t value, const char *marks) {
    char buffer[66], *at = buffer + 65;
    int bits = *marks == 'b' ? 1 : *marks == 'o' ? 3 : 4;
    if (!*marks || !strchr("xXob", *marks)) return marked_text(integer_text(value), marks);
    uint64_t rest = value < 0 ? 0 - (uint64_t)value : (uint64_t)value;
    *at = 0;
    do *--at = (*marks == 'X' ? "0123456789ABCDEF" : "0123456789abcdef")[rest & ((1u << bits) - 1)]; while (rest >>= bits);
    if (value < 0) *--at = '-';
    return text_piece(at, strlen(at));
}
static const char *format_text(const char *text, const char *align, int64_t width, bool number) {
    size_t size = strlen(text);
    int64_t length = text_len(text);
    if (length >= width) return text;
    size_t missing = (size_t)(width - length), before = 0, sign = 0;
    if (*align == '0') { before = missing; sign = *text == '-'; }
    else if (*align == '>' || (!*align && number)) before = missing;
    else if (*align == '^') before = missing / 2;
    char *result = mini_alloc(size + missing + 1);
    (((MiniAllocation *)result) - 1)->info.scan = false;
    memcpy(result, text, sign);
    memset(result + sign, *align == '0' ? '0' : ' ', before);
    memcpy(result + sign + before, text + sign, size - sign);
    memset(result + size + before, ' ', missing - before);
    result[size + missing] = 0;
    return result;
}
/* Print a text, or keep it for the message that is being written. */
static void put(const char *text) {
    if (!mini_put.on) { fputs(text, stdout); return; }
    size_t size = strlen(text) + 1;
    if (size > mini_put.room - mini_put.used) {
        size_t room = (mini_put.used + size) * 2;
        char *grown = realloc(mini_put.text, room);
        if (!grown) no_memory();
        mini_put.text = grown; mini_put.room = room;
    }
    memcpy(mini_put.text + mini_put.used, text, size); mini_put.used += size - 1;
}
static void put_start(const char *text) { mini_put.on = true; mini_put.used = 0; put(text); }
static void put_fail(const char *text) { put(text); mini_put.on = false; fail(mini_put.text); }
static void print_int_inline(int64_t value) {
    char buffer[24]; snprintf(buffer, sizeof buffer, "%" PRId64, value); put(buffer);
}
static void print_float_inline(double value) {
    char buffer[64]; format_float(value, buffer); put(buffer);
}
static void print_float(double value) { print_float_inline(value); putchar('\n'); }
/* The text between quotes, as in a list. */
static const char *text_repr(const char *s) {
    char quote = strchr(s, '\'') && !strchr(s, '"') ? '"' : '\'';
    size_t size = strlen(s);
    if (size > (SIZE_MAX - 3) / 4) too_long();
    char *text = mini_alloc(size * 4 + 3), *out = text;
    (((MiniAllocation *)text) - 1)->info.scan = false;
    *out++ = quote;
    for (const unsigned char *p = (const unsigned char *)s; *p; ++p) {
        char escaped = *p == '\n' ? 'n' : *p == '\r' ? 'r' : *p == '\t' ? 't' : *p == (unsigned char)quote || *p == '\\' ? (char)*p : 0;
        if (escaped) { *out++ = '\\'; *out++ = escaped; }
        else if (*p < 32 || *p == 127) out += sprintf(out, "\\x%02x", (unsigned)*p);
        else *out++ = (char)*p;
    }
    *out++ = quote; *out = 0;
    return text;
}
static void print_repr_text(const char *s) {
    char *text = (char *)text_repr(s);
    put(text); mini_free(text);
}
"""
