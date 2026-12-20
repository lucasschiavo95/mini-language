
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <limits.h>
#include <string.h>

static void fail(const char *message) { fprintf(stderr, "%s\n", message); exit(1); }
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
static double divide(double a, double b) { if (b == 0) fail("division by zero"); return a / b; }
static int64_t text_len(const char *s) {
    int64_t n = 0;
    for (const unsigned char *p = (const unsigned char *)s; *p; ++p)
        if ((*p & 0xc0) != 0x80) ++n;
    return n;
}
static const char *text_add(const char *a, const char *b) {
    size_t n = strlen(a), m = strlen(b);
    if (m > SIZE_MAX - n - 1) fail("string overflow");
    char *out = malloc(n + m + 1);
    if (!out) fail("out of memory");
    memcpy(out, a, n);
    memcpy(out + n, b, m + 1);
    return out;
}
static double root(double a) { if (a < 0) fail("negative square root"); return sqrt(a); }

static const char * g_0;
static bool init_0 = false;
int main(void) {
    const char * t_0 = "\101\156\141";
    g_0 = t_0;
    init_0 = true;
    const char * t_1 = "\117\154\303\241\054\040";
    if (!init_0) fail("uninitialized global");
    const char * t_2 = g_0;
    const char * t_3 = text_add(t_1, t_2);
    puts(t_3);
    if (!init_0) fail("uninitialized global");
    const char * t_4 = g_0;
    int64_t t_5 = text_len(t_4);
    printf("%" PRId64 "\n", t_5);
    return 0;
}
