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
static MiniVariant *text_to_int(const char *input) {
    const char *s = text_trim(input), *p = s;
    bool negative = *p == '-';
    if (*p == '+' || *p == '-') ++p;
    const char *digits = p;
    while (decimal_digit(*p)) ++p;
    if (p == digits || *p) return conversion_error("inteiro inv\303\241lido");
    uint64_t limit = negative ? (UINT64_C(1) << 63) : INT64_MAX, n = 0;
    for (p = digits; *p; ++p) {
        unsigned digit = (unsigned)(*p - '0');
        if (n > (limit - digit) / 10)
            return conversion_error("inteiro fora do intervalo de 64 bits");
        n = n * 10 + digit;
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
