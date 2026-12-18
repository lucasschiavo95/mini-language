
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <limits.h>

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
static double root(double a) { if (a < 0) fail("negative square root"); return sqrt(a); }

static int64_t g_0;
static bool init_0 = false;
static int64_t fn_0(int64_t);
static int64_t fn_0(int64_t p_0) {
    int64_t t_0 = p_0;
    int64_t t_1 = p_0;
    int64_t t_2 = mul_i(t_0, t_1);
    return t_2;
}
int main(void) {
    int64_t t_3 = INT64_C(7);
    g_0 = t_3;
    init_0 = true;
    if (!init_0) fail("uninitialized global");
    int64_t t_4 = g_0;
    int64_t t_5 = fn_0(t_4);
    printf("%" PRId64 "\n", t_5);
    return 0;
}
