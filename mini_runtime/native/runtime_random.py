"""C runtime helpers for random values, equal to those of the VM for the same seed."""

SOURCE = r"""
#include <time.h>
static uint64_t random_state;
static bool random_ready = false;
static uint64_t random_bits(void) {
    if (!random_ready) {
        FILE *source = fopen("/dev/urandom", "rb");
        if (!source || fread(&random_state, sizeof(random_state), 1, source) != 1)
            random_state = ((uint64_t)time(NULL) * UINT64_C(1000003)) ^ (uint64_t)clock() ^ ((uint64_t)(uintptr_t)&source << 20);
        if (source) fclose(source);
        random_ready = true;
    }
    uint64_t value = random_state += UINT64_C(0x9E3779B97F4A7C15);
    value = (value ^ value >> 30) * UINT64_C(0xBF58476D1CE4E5B9);
    value = (value ^ value >> 27) * UINT64_C(0x94D049BB133111EB);
    return value ^ value >> 31;
}
/* Every number below size is equally likely. Size 0 stands for all the 64 bits. */
static uint64_t random_below(uint64_t size) {
    uint64_t value = random_bits();
    if (!size) return value;
    uint64_t extra = (UINT64_C(0) - size) % size;
    while (value < extra) value = random_bits();
    return value % size;
}
static bool random_seed(int64_t value) { random_state = (uint64_t)value; random_ready = true; return true; }
static double random_float(void) { return (double)(random_bits() >> 11) * 0x1p-53; }
static int64_t random_int(int64_t low, int64_t high) {
    if (low > high) fail("random_int exige o mínimo antes do máximo");
    uint64_t value = (uint64_t)low + random_below((uint64_t)high - (uint64_t)low + 1);
    return value <= INT64_MAX ? (int64_t)value : (int64_t)(value - (UINT64_C(1) << 63)) + INT64_MIN;
}
static MiniValue random_item(MiniList *list) {
    if (!list->len) fail("random_item exige uma lista com elementos");
    return list->items[random_below(list->len)];
}
static MiniList *list_shuffle(MiniList *source) {
    MiniList *list = list_slice(source, 0, INT64_MAX);
    for (size_t last = list->len; last > 1; --last) {
        size_t other = (size_t)random_below(last);
        MiniValue value = list->items[last - 1];
        list->items[last - 1] = list->items[other]; list->items[other] = value;
    }
    return list;
}
"""
