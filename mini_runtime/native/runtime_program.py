"""C runtime of the command line: arguments, options, the environment and the error output. Only programs that use it receive each part."""

SOURCE = r"""
static bool error_print(const char *text) { fprintf(stderr, "%s\n", text); return true; }
static MiniList *program_arguments(void) {
    MiniList *list = list_new(0);
    MiniValue value = {0};
#ifdef _WIN32
    /* The arguments of main do not have every character. */
    int count = 0;
    wchar_t **wide = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!wide) fail("Falha ao ler os argumentos do programa");
    for (int i = 1; i < count; ++i) {
        if (!(value.s = wide_text(wide[i]))) fail("args exige texto UTF-8");
        list_append(list, value);
    }
    LocalFree(wide);
#else
    for (int i = 1; i < mini_argc; ++i) {
        size_t size = strlen(mini_argv[i]);
        if (!text_valid((const unsigned char *)mini_argv[i], size)) fail("args exige texto UTF-8");
        value.s = text_piece(mini_argv[i], size); list_append(list, value);
    }
#endif
    return list;
}
static MiniVariant *environment_value(const char *name) {
    MiniValue value = {0};
    if (!*name || strchr(name, '=')) return variant_new(0, value);
#ifdef _WIN32
    wchar_t *wide = text_wide(name);
    DWORD size = GetEnvironmentVariableW(wide, NULL, 0);
    if (!size) return variant_new(0, value);
    wchar_t *found = mini_alloc((size_t)size * sizeof(wchar_t));
    GetEnvironmentVariableW(wide, found, size);
    value.s = wide_text(found);
#else
    const char *found = getenv(name);
    if (!found) return variant_new(0, value);
    if (text_valid((const unsigned char *)found, strlen(found))) value.s = text_piece(found, strlen(found));
#endif
    if (!value.s) fail("env exige texto UTF-8");
    return variant_new(1, value);
}
"""

OPTIONS_SOURCE = r"""
static bool list_has_text(MiniList *list, const char *text, size_t size) {
    for (size_t i = 0; i < list->len; ++i)
        if (strlen(list->items[i].s) == size && !memcmp(list->items[i].s, text, size)) return true;
    return false;
}
static bool has_flag(MiniList *arguments, const char *flag) { return list_has_text(arguments, flag, strlen(flag)); }
static const char *options_help(const char *program, MiniList *options) {
    const char *text = text_add("Uso: ", program);
    for (size_t i = 0; i < options->len; ++i) text = text_add(text_add(text, " --"), text_add(options->items[i].s, " VALOR"));
    return text_add(text, " [--help]");
}
static bool option_valid(const char *name) {
    size_t width;
    if (!*name || !strcmp(name, "help")) return false;
    for (; *name; name += width) if (!code_letter(text_code(name, &width)) && *name != '-' && *name != '_') return false;
    return true;
}
static MiniVariant *options_error(const char *message, const char *detail) {
    MiniValue value = {0}; value.s = text_add(message, detail); return variant_new(3, value);
}
static MiniVariant *parse_options(MiniList *arguments, MiniList *options) {
    MiniDict *found = dict_new('s');
    for (size_t i = 0; i < options->len; ++i) {
        MiniValue name = options->items[i], used = {0};
        if (!option_valid(name.s) || dict_find(found, name) != NO_ENTRY) return options_error("Definição de opções inválida", "");
        dict_put(found, 's', name, used);
    }
    found = dict_new('s');
    for (size_t i = 0; i < arguments->len; ++i) {
        const char *text = arguments->items[i].s;
        if (!text_starts_with(text, "--")) return options_error("Argumento inesperado: ", text);
        const char *sign = strchr(text, '=');
        MiniValue key = {0}, value = {0};
        key.s = text_piece(text + 2, sign ? (size_t)(sign - text) - 2 : strlen(text) - 2);
        if (!has_flag(options, key.s)) return options_error("Opção desconhecida: --", key.s);
        if (dict_find(found, key) != NO_ENTRY) return options_error("Opção duplicada: --", key.s);
        if (sign) value.s = text_piece(sign + 1, strlen(sign + 1));
        else if (++i < arguments->len && !text_starts_with(arguments->items[i].s, "--")) value = arguments->items[i];
        else return options_error("Valor ausente: --", key.s);
        dict_put(found, 's', key, value);
    }
    MiniValue result = {0}; result.p = found;
    return variant_new(2, result);
}
"""


def program_runtime():
    return SOURCE


def options_runtime():
    return OPTIONS_SOURCE
