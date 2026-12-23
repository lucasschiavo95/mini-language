"""C runtime fragments in dependency order."""
from mini_runtime.native.runtime_collections import SOURCE as NATIVE_RUNTIME_COLLECTIONS
from mini_runtime.native.runtime_conversions import SOURCE as NATIVE_RUNTIME_CONVERSIONS
from mini_runtime.native.runtime_core import SOURCE as NATIVE_RUNTIME_CORE
from mini_runtime.native.runtime_data import SOURCE as NATIVE_RUNTIME_DATA
from mini_runtime.native.runtime_random import SOURCE as NATIVE_RUNTIME_RANDOM
from mini_runtime.native.runtime_text import SOURCE as NATIVE_RUNTIME_TEXT

PRELUDE = (NATIVE_RUNTIME_CORE + NATIVE_RUNTIME_TEXT + NATIVE_RUNTIME_COLLECTIONS + NATIVE_RUNTIME_CONVERSIONS
           + NATIVE_RUNTIME_DATA + NATIVE_RUNTIME_RANDOM)

FFI_PRELUDE = r"""
#ifdef _WIN32
#include <windows.h>
static void *mini_symbol(const char *library, const char *symbol) {
    HMODULE handle = LoadLibraryA(library);
    if (!handle) fail(text_add("Não foi possível carregar ", library));
    FARPROC address = GetProcAddress(handle, symbol);
    if (!address) fail(text_add("Não foi possível carregar ", symbol));
    return (void *)address;
}
#else
#include <dlfcn.h>
static void *mini_symbol(const char *library, const char *symbol) {
    void *handle = dlopen(library, RTLD_NOW | RTLD_LOCAL);
    if (!handle) fail(text_add("Não foi possível carregar ", library));
    void *address = dlsym(handle, symbol);
    if (!address) fail(text_add("Não foi possível carregar ", symbol));
    return address;
}
#endif
"""
