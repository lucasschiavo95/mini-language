"""C runtime of dates and logs, which enter only the programs that use them."""

SOURCE = r"""
#include <time.h>
/* A moment is a number of microseconds since the year 1, in UTC. */
static const int64_t DATE_DAY = INT64_C(86400000000), DATE_DAYS = 3652059;
/* The days from 0001-01-01 to the first day of a year, in the calendar of today. */
static int64_t date_year_start(int64_t year) { --year; return year * 365 + year / 4 - year / 100 + year / 400; }
static int64_t date_month_start(int64_t year, int64_t month) {
    static const int16_t starts[] = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365};
    bool leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    return starts[month - 1] + (leap && month > 2);
}
/* The days from 0001-01-01 to the Monday of the first week of a year, which has the first Thursday. */
static int64_t date_week_start(int64_t year) {
    int64_t day = date_year_start(year), weekday = day % 7;
    return day - weekday + (weekday > 3 ? 7 : 0);
}
static const char *date_text(int64_t moment) {
    int64_t day = moment / DATE_DAY, rest = moment % DATE_DAY, year = day / 366 + 1, month = 12;
    while (date_year_start(year + 1) <= day) ++year;
    day -= date_year_start(year);
    while (date_month_start(year, month) > day) --month;
    int micro = (int)(rest % 1000000), second = (int)(rest / 1000000);
    char text[64];
    int size = snprintf(text, sizeof(text), "%04d-%02d-%02dT%02d:%02d:%02d", (int)year, (int)month, (int)(day - date_month_start(year, month) + 1),
                        second / 3600, second / 60 % 60, second % 60);
    if (micro) size += snprintf(text + size, sizeof(text) - (size_t)size, ".%06d", micro);
    snprintf(text + size, sizeof(text) - (size_t)size, "+00:00");
    return text_piece(text, strlen(text));
}
static const char *date_now(void) {
    const int64_t epoch = INT64_C(719162) * DATE_DAY; /* 1970-01-01 */
#ifdef _WIN32
    FILETIME time;
    GetSystemTimeAsFileTime(&time);
    uint64_t ticks = (uint64_t)time.dwHighDateTime << 32 | time.dwLowDateTime; /* Tenths of a microsecond since 1601. */
    return date_text((int64_t)(ticks / 10) - INT64_C(134774) * DATE_DAY + epoch);
#else
    struct timespec time;
    if (clock_gettime(CLOCK_REALTIME, &time)) stop("Falha ao ler o relógio");
    return date_text((int64_t)time.tv_sec * 1000000 + time.tv_nsec / 1000 + epoch);
#endif
}
/* Read this many digits and move on, or return false without moving. */
static bool date_digits(const char **at, int count, int64_t *number) {
    int64_t value = 0;
    for (int i = 0; i < count; ++i) {
        char c = (*at)[i];
        if (c < '0' || c > '9') return false;
        value = value * 10 + (c - '0');
    }
    *at += count; *number = value;
    return true;
}
/* Read HH, HH:MM or HH:MM:SS, or the same without the separators. */
static bool date_clock(const char **at, int64_t *parts) {
    parts[0] = parts[1] = parts[2] = -1;
    if (!date_digits(at, 2, &parts[0])) return false;
    bool marks = **at == ':';
    for (int i = 1; i < 3; ++i) {
        const char *next = *at + marks;
        if ((marks && **at != ':') || !date_digits(&next, 2, &parts[i])) break;
        *at = next;
    }
    return true;
}
/* The rest of the text after the date: the time and the zone. Tell whether it is well written, and add it to the moment. */
static bool date_time(const char *at, int64_t *moment, int64_t *offset, bool *exists) {
    int64_t parts[3], micro = 0;
    if (!*at) return true;
    if (*at != 'T' && *at != 't' && *at != ' ') return false;
    ++at;
    if (!date_clock(&at, parts)) return false;
    if ((*at == '.' || *at == ',') && parts[2] >= 0) {
        if (*++at < '0' || *at > '9') return false;
        for (int64_t unit = 100000; *at >= '0' && *at <= '9'; ++at, unit /= 10) micro += unit * (*at - '0');
    }
    if (parts[0] > 23 || parts[1] > 59 || parts[2] > 59) *exists = false;
    *moment += (parts[0] * 3600 + (parts[1] > 0 ? parts[1] : 0) * 60 + (parts[2] > 0 ? parts[2] : 0)) * 1000000 + micro;
    if (!*at) return true;
    if (*at == ' ') ++at;
    if (*at == 'Z' || *at == 'z') return !at[1];
    if (*at != '+' && *at != '-') return false;
    bool before = *at++ == '-';
    if (!date_clock(&at, parts) || *at) return false;
    if (parts[0] > 23 || parts[1] > 59 || parts[2] > 59) *exists = false;
    *offset = (parts[0] * 3600 + (parts[1] > 0 ? parts[1] : 0) * 60 + (parts[2] > 0 ? parts[2] : 0)) * (before ? 1000000 : -1000000);
    return true;
}
static const char *const date_range = "A data sai do intervalo de 0001-01-01 a 9999-12-31";
/* Return what is wrong with the text, or NULL. */
static const char *date_read(const char *text, int64_t *moment) {
    const char *at = text;
    int64_t year, month, day = 1, week, start = 0, offset = 0;
    bool exists = true, valid = date_digits(&at, 4, &year);
    if (valid) {
        bool marks = *at == '-';
        at += marks;
        if (*at == 'W') {
            ++at;
            valid = date_digits(&at, 2, &week);
            if (valid && (!marks || *at == '-')) {
                const char *next = at + marks;
                if (date_digits(&next, 1, &day)) at = next;
            }
            if (valid) {
                exists = year >= 1 && week >= 1 && day >= 1 && day <= 7 && week <= (date_week_start(year + 1) - date_week_start(year)) / 7;
                start = date_week_start(year) + (week - 1) * 7 + day - 1;
                if (start < 0 || start >= DATE_DAYS) exists = false;
            }
        } else {
            valid = date_digits(&at, 2, &month) && (!marks || *at++ == '-') && date_digits(&at, 2, &day);
            if (valid) {
                exists = year >= 1 && month >= 1 && month <= 12 && day >= 1;
                if (exists) {
                    start = date_month_start(year, month) + day - 1;
                    exists = start < (month == 12 ? date_month_start(year, 12) + 31 : date_month_start(year, month + 1));
                    start += date_year_start(year);
                }
            }
        }
    }
    *moment = 0;
    if (!valid || !date_time(at, moment, &offset, &exists))
        return text_add(text_add("Data inválida: \"", text), "\"; use uma como 2026-12-31 ou 2026-12-31T23:59:59Z");
    if (!exists) return text_add(text_add("A data não existe: \"", text), "\"");
    *moment += start * DATE_DAY + offset;
    return *moment < 0 || *moment >= DATE_DAYS * DATE_DAY ? date_range : NULL;
}
static MiniVariant *date_result(const char *error, MiniValue value) {
    if (!error) return variant_new(2, value);
    value.s = error;
    return variant_new(3, value);
}
static MiniVariant *date_add_days(const char *text, int64_t days) {
    int64_t moment;
    MiniValue value = {0};
    const char *error = date_read(text, &moment);
    if (!error) {
        if (days < -DATE_DAYS || days > DATE_DAYS) error = date_range;
        else {
            moment += days * DATE_DAY;
            if (moment < 0 || moment >= DATE_DAYS * DATE_DAY) error = date_range;
            else value.s = date_text(moment);
        }
    }
    return date_result(error, value);
}
static MiniVariant *date_diff_seconds(const char *a, const char *b) {
    int64_t first, second;
    MiniValue value = {0};
    const char *error = date_read(a, &first);
    if (!error) error = date_read(b, &second);
    if (!error) {
        /* The text of the number gives the closest float, which a division of floats may miss. */
        char text[48];
        int64_t distance = first < second ? second - first : first - second;
        snprintf(text, sizeof(text), "%s%" PRId64 ".%06d", first < second ? "-" : "", distance / 1000000, (int)(distance % 1000000));
        value.f = strtod(text, NULL);
    }
    return date_result(error, value);
}
static bool log_write(const char *level, const char *text) {
    fprintf(stderr, "%s %s %s\n", date_now(), level, text);
    return true;
}
"""


def date_runtime():
    return SOURCE
