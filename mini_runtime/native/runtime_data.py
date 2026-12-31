"""C helpers for CSV, lexical paths and standard input."""

SOURCE = r"""
/* Tell whether the bytes are UTF-8 as Python decodes it, without the zero that ends a text in C. */
static bool text_valid(const unsigned char *s, size_t length) {
    for (size_t i = 0; i < length;) {
        unsigned char c = s[i];
        size_t width = utf8_width(c);
        if (!c || (c >= 0x80 && c < 0xc2) || c > 0xf4 || width > length - i) return false;
        for (size_t j = 1; j < width; ++j) if ((s[i + j] & 0xc0) != 0x80) return false;
        if ((c == 0xe0 && s[i + 1] < 0xa0) || (c == 0xed && s[i + 1] > 0x9f) ||
            (c == 0xf0 && s[i + 1] < 0x90) || (c == 0xf4 && s[i + 1] > 0x8f)) return false;
        i += width;
    }
    return true;
}
static MiniVariant *input_line(void) {
    size_t used = 0, size = 128;
    char *text = mini_alloc(size);
    int c;
    fflush(stdout);
    while ((c = getchar()) != EOF && c != '\n') {
        if (used + 1 == size) {
            if (size > SIZE_MAX / 2) too_long();
            text = mini_resize(text, size *= 2);
        }
        text[used++] = (char)c;
    }
    MiniValue v = {0};
    if (c == EOF && !used) return variant_new(0, v);
    if (used && text[used - 1] == '\r') --used;
    if (!text_valid((const unsigned char *)text, used)) fail("read_line exige texto UTF-8");
    v.s = text_piece(text, used);
    return variant_new(1, v);
}
static MiniVariant *csv_error(const char *message) {
    MiniValue v = {0}; v.s = message; return variant_new(3, v);
}
static void csv_add_field(MiniList *row, const char *field, size_t length) {
    MiniValue v = {0}; v.s = text_piece(field, length); list_append(row, v);
}
static MiniVariant *csv_parse(const char *input) {
    size_t n = strlen(input), used = 0, count = 0;
    char *field = mini_alloc(n + 1);
    MiniList *rows = list_new(0), *row = list_new(0);
    int state = 0; /* 0 start, 1 unquoted, 2 quoted, 3 after quote */
    bool started = false;
    for (size_t i = 0; i < n; ++i) {
        char c = input[i];
        if (state == 2) {
            if (c == '"') state = 3;
            else field[used++] = c;
            continue;
        }
        if (state == 3 && c == '"') { field[used++] = c; state = 2; continue; }
        if (state == 0 && c == '"') { state = 2; started = true; continue; }
        if (c == ',' || c == '\r' || c == '\n') {
            bool newline = c != ',';
            if (!newline || started || state != 0 || row->len) {
                field[used] = 0;
                if (text_len(field) > 131072) return csv_error("CSV inválido: um campo tem mais de 131072 caracteres");
                csv_add_field(row, field, used);
                if (++count > 1000000) return csv_error("Limite de tamanho de coleção atingido");
            }
            used = 0; state = 0;
            if (newline) {
                MiniValue v = {0}; v.p = row; list_append(rows, v);
                if (++count > 1000000) return csv_error("Limite de tamanho de coleção atingido");
                row = list_new(0); started = false;
                if (c == '\r' && i + 1 < n && input[i + 1] == '\n') ++i;
            } else started = true;
            continue;
        }
        if (state == 3) return csv_error("CSV inválido: esperado ',' depois das aspas de fechamento");
        field[used++] = c; state = 1; started = true;
    }
    if (state == 2) return csv_error("CSV inválido: um texto não tem as aspas de fechamento");
    if (started || state != 0 || row->len) {
        field[used] = 0;
        if (text_len(field) > 131072) return csv_error("CSV inválido: um campo tem mais de 131072 caracteres");
        csv_add_field(row, field, used);
        MiniValue v = {0}; v.p = row; list_append(rows, v);
        if (count + 2 > 1000000) return csv_error("Limite de tamanho de coleção atingido");
    }
    MiniValue result = {0}; result.p = rows; return variant_new(2, result);
}
static bool csv_quoted(const char *s, bool single) {
    return (single && !*s) || strpbrk(s, ",\"\r\n") != NULL;
}
static const char *csv_format(MiniList *rows) {
    size_t total = 0;
    for (size_t i = 0; i < rows->len; ++i) {
        MiniList *row = rows->items[i].p;
        if (total > SIZE_MAX - 2) too_long();
        total += 2;
        for (size_t j = 0; j < row->len; ++j) {
            const char *s = row->items[j].s;
            size_t n = strlen(s), extra = (j != 0) + (csv_quoted(s, row->len == 1) ? 2 : 0);
            for (const char *p = s; *p; ++p) if (*p == '"') ++extra;
            if (n > SIZE_MAX - total || extra >= SIZE_MAX - total - n) too_long();
            total += n + extra;
        }
    }
    if (total == SIZE_MAX) too_long();
    char *out = mini_alloc(total + 1), *p = out;
    for (size_t i = 0; i < rows->len; ++i) {
        MiniList *row = rows->items[i].p;
        for (size_t j = 0; j < row->len; ++j) {
            const char *s = row->items[j].s;
            if (j) *p++ = ',';
            bool quoted = csv_quoted(s, row->len == 1);
            if (quoted) *p++ = '"';
            while (*s) { if (*s == '"') *p++ = '"'; *p++ = *s++; }
            if (quoted) *p++ = '"';
        }
        *p++ = '\r'; *p++ = '\n';
    }
    *p = 0; return out;
}
static bool path_separator(char c) {
#ifdef _WIN32
    return c == '/' || c == '\\';
#else
    return c == '/';
#endif
}
static bool path_drive_letter(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
}
/* Return the size of the drive or the network share at the start of a path. */
static size_t path_drive(const char *s) {
#ifdef _WIN32
    size_t n = strlen(s);
    if (n >= 2 && path_drive_letter(s[0]) && s[1] == ':') return 2;
    if (n >= 2 && path_separator(s[0]) && path_separator(s[1])) {
        size_t i = 2;
        while (i < n && !path_separator(s[i])) ++i;
        if (i < n && i > 2) {
            ++i; size_t share = i;
            while (i < n && !path_separator(s[i])) ++i;
            if (i > share) return i;
        }
    }
#endif
    (void)s;
    return 0;
}
static const char *path_basename(const char *s, size_t *length) {
    size_t start = path_drive(s), n = strlen(s);
    while (n > start) {
        while (n > start && path_separator(s[n - 1])) --n;
        size_t begin = n;
        while (begin > start && !path_separator(s[begin - 1])) --begin;
        if (n == begin + 1 && s[begin] == '.') { n = begin; continue; }
        *length = n - begin; return s + begin;
    }
    *length = 0; return s;
}
static const char *path_stem_text(const char *s, bool suffix) {
    size_t n; const char *base = path_basename(s, &n);
    size_t dot = n;
    for (size_t i = 1; i < n; ++i) if (base[i] == '.') dot = i;
    if (dot + 1 == n) dot = n;
    return suffix ? text_piece(base + dot, n - dot) : text_piece(base, dot);
}
static bool path_absolute(const char *s) {
#ifdef _WIN32
    size_t n = strlen(s);
    if (n >= 3 && path_drive_letter(s[0]) && s[1] == ':' && path_separator(s[2])) return true;
    if (n >= 5 && path_separator(s[0]) && path_separator(s[1])) {
        size_t i = 2;
        while (i < n && !path_separator(s[i])) ++i;
        return i > 2 && i + 1 < n && !path_separator(s[i + 1]);
    }
    return false;
#else
    return *s == '/';
#endif
}
"""
