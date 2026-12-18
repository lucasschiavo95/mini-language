#include <stdint.h>

#ifdef _WIN32
#define MINI_EXPORT __declspec(dllexport)
#else
#define MINI_EXPORT __attribute__((visibility("default")))
#endif

MINI_EXPORT int64_t soma_i64(int64_t a, int64_t b) {
    return a + b;
}

