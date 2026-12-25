"""C runtime of upper and lower, with the tables of the Python that compiles. Only programs that use them receive it."""
from functools import lru_cache

from mini_runtime.native.runtime_tables import ranges, table
from mini_runtime.native.types import c_string

SOURCE = r"""
/* Write the other form of a character and return its size. */
static size_t case_write(char *out, uint32_t code, const CaseRange *table, size_t count, const CaseText *texts, size_t text_count) {
    size_t low = 0;
    while (low < count) {
        size_t middle = low + (count - low) / 2;
        const CaseRange *range = &table[middle];
        if (code < (uint32_t)range->low) count = middle;
        else if (code > (uint32_t)range->high) low = middle + 1;
        else if ((code - (uint32_t)range->low) % (uint32_t)range->step) break;
        else return put_code(out, (uint32_t)((int32_t)code + range->change));
    }
    for (size_t i = 0; i < text_count && texts[i].code <= code; ++i) if (texts[i].code == code) {
        size_t size = strlen(texts[i].text);
        memcpy(out, texts[i].text, size); return size;
    }
    return put_code(out, code);
}
/* Tell whether the first character that counts, in one direction, is a letter with two forms. */
static bool case_near(const char *text, const char *at, bool forward) {
    size_t width;
    if (forward) at += utf8_width((unsigned char)*at);
    while (forward ? *at != 0 : at > text) {
        if (!forward) do --at; while (((unsigned char)*at & 0xc0) == 0x80);
        uint32_t code = text_code(at, &width);
        if (!code_in_table(code, case_ignored, sizeof(case_ignored) / sizeof(*case_ignored)))
            return code_in_table(code, case_letters, sizeof(case_letters) / sizeof(*case_letters));
        if (forward) at += width;
    }
    return false;
}
static const char *text_case(const char *text, bool upper) {
    size_t size = strlen(text), width;
    if (size > (SIZE_MAX - 1) / CASE_GROWTH) too_long();
    char *buffer = mini_alloc(size * CASE_GROWTH + 1), *out = buffer;
    for (const char *at = text; *at; at += width) {
        char c = *at;
        width = 1;
        if (!((unsigned char)c & 0x80)) {
            if (upper ? c >= 'a' && c <= 'z' : c >= 'A' && c <= 'Z') c = (char)(c ^ 0x20);
            *out++ = c; continue;
        }
        uint32_t code = text_code(at, &width);
        /* The capital sigma has another form at the end of a word. */
        if (!upper && code == 0x3a3 && case_near(text, at, false) && !case_near(text, at, true)) out += put_code(out, 0x3c2);
        else if (upper) out += case_write(out, code, upper_ranges, sizeof(upper_ranges) / sizeof(*upper_ranges), upper_texts, sizeof(upper_texts) / sizeof(*upper_texts));
        else out += case_write(out, code, lower_ranges, sizeof(lower_ranges) / sizeof(*lower_ranges), lower_texts, sizeof(lower_texts) / sizeof(*lower_texts));
    }
    const char *result = text_piece(buffer, (size_t)(out - buffer));
    mini_free(buffer);
    return result;
}
"""


def changes(convert):
    """Return the ranges whose characters change by the same distance, and the characters that become several."""
    found, texts = [], []
    characters = list(map(chr, range(128, 0x110000)))
    # One conversion of all of them is much faster than one for each.
    for old, new in zip(characters, convert("\n".join(characters)).split("\n")):
        if old == new:
            continue
        code = ord(old)
        if len(new) > 1:
            texts.append((code, new))
        else:
            change, last = ord(new) - code, found[-1] if found else None
            if last and last[3] == change and code - last[1] in ((1, 2) if last[0] == last[1] else (last[2],)):
                last[1:3] = code, code - last[1]
            else:
                found.append([code, code, 1, change])
    return found, texts


def case_tables(name, found, texts):
    return (table(f"{name}_ranges", found, "CaseRange", "")
            + table(f"{name}_texts", [(code, c_string(new)) for code, new in texts], "CaseText", ""))


@lru_cache
def case_runtime():
    # The form of the sigma tells which characters Python considers letters and which ones it skips.
    letters = ranges(lambda c: (c + "Σ").lower()[-1] == "ς", 1)
    ignored = ranges(lambda c: ("A" + c + "Σ").lower()[-1] == "ς" and (c + "Σ").lower()[-1] != "ς", 1)
    upper, lower = changes(str.upper), changes(str.lower)
    growth = max(-(-len(new.encode()) // len(chr(code).encode())) for code, new in upper[1] + lower[1])
    return ("typedef struct { int32_t low, high, step, change; } CaseRange;\n"
            "typedef struct { uint32_t code; const char *text; } CaseText;\n"
            f"enum {{ CASE_GROWTH = {growth} }};\n"
            + case_tables("upper", *upper) + case_tables("lower", *lower)
            + table("case_letters", letters) + table("case_ignored", ignored) + SOURCE)
