"""C runtime helpers for explicit primitive conversions."""

SOURCE = r"""
static MiniVariant *conversion_error(const char *message) {
    MiniValue value = {0}; value.s = message;
    return variant_new(3, value);
}
static MiniVariant *conversion_int(int64_t n) {
    MiniValue value = {0}; value.i = n; return variant_new(2, value);
}
static MiniVariant *conversion_float(double n) {
    MiniValue value = {0}; value.f = n; return variant_new(2, value);
}
static MiniVariant *conversion_string(const char *s) {
    MiniValue value = {0}; value.s = s; return variant_new(2, value);
}
static bool decimal_digit(char c) { return c >= '0' && c <= '9'; }
static unsigned digit_value(char c) {
    return decimal_digit(c) ? (unsigned)(c - '0') : c >= 'a' && c <= 'z' ? (unsigned)(c - 'a') + 10 :
           c >= 'A' && c <= 'Z' ? (unsigned)(c - 'A') + 10 : 36;
}
static MiniVariant *text_to_int(const char *input, int64_t base) {
    if (base < 2 || base > 36) fail("a base de parse_int deve ser um int de 2 a 36");
    const char *s = text_trim(input), *p = s;
    bool negative = *p == '-';
    if (*p == '+' || *p == '-') ++p;
    char prefix = base == 16 ? 'x' : base == 8 ? 'o' : base == 2 ? 'b' : 0;
    if (prefix && p[0] == '0' && (p[1] == prefix || p[1] == prefix - 32)) p += 2;
    const char *digits = p;
    while (digit_value(*p) < (unsigned)base) ++p;
    if (p == digits || *p)
        return conversion_error(base == 10 ? "inteiro inv\303\241lido" :
                                text_add("inteiro inv\303\241lido na base ", integer_text(base)));
    uint64_t limit = negative ? (UINT64_C(1) << 63) : INT64_MAX, n = 0;
    for (p = digits; *p; ++p) {
        unsigned digit = digit_value(*p);
        if (n > (limit - digit) / (uint64_t)base)
            return conversion_error("inteiro fora do intervalo de 64 bits");
        n = n * (uint64_t)base + digit;
    }
    return conversion_int(negative ? (n == (UINT64_C(1) << 63) ? INT64_MIN : -(int64_t)n) : (int64_t)n);
}
static MiniVariant *float_to_int(double n) {
    if (!isfinite(n) || trunc(n) != n)
        return conversion_error("float n\303\243o \303\251 inteiro exato");
    if (n < -9223372036854775808.0 || n >= 9223372036854775808.0)
        return conversion_error("inteiro fora do intervalo de 64 bits");
    return conversion_int((int64_t)n);
}
static MiniVariant *text_to_float(const char *input) {
    const char *s = text_trim(input), *p = s;
    if (*p == '+' || *p == '-') ++p;
    bool digits = false;
    while (decimal_digit(*p)) { digits = true; ++p; }
    if (*p == '.') {
        ++p;
        while (decimal_digit(*p)) { digits = true; ++p; }
    }
    if (!digits) return conversion_error("n\303\272mero inv\303\241lido");
    if (*p == 'e' || *p == 'E') {
        ++p;
        if (*p == '+' || *p == '-') ++p;
        if (!decimal_digit(*p)) return conversion_error("n\303\272mero inv\303\241lido");
        while (decimal_digit(*p)) ++p;
    }
    if (*p) return conversion_error("n\303\272mero inv\303\241lido");
    double n = strtod(s, NULL);
    if (!isfinite(n)) return conversion_error("n\303\272mero n\303\243o finito");
    return conversion_float(n);
}
"""
