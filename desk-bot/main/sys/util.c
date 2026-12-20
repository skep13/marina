#include "util.h"
#include <ctype.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// Days since 1970-01-01 for a civil date (Howard Hinnant's algorithm).
static long days_from_civil(int y, int m, int d)
{
    y -= m <= 2;
    long era = (y >= 0 ? y : y - 399) / 400;
    long yoe = y - era * 400;
    long doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe - 719468;
}

time_t util_parse_iso(const char *s)
{
    int y, mo, d, h, mi, sec = 0;
    if (!s || sscanf(s, "%4d-%2d-%2dT%2d:%2d:%2d", &y, &mo, &d, &h, &mi, &sec) < 5) return 0;
    long long t = (long long)days_from_civil(y, mo, d) * 86400 + h * 3600 + mi * 60 + sec;
    // Offset: "Z", "+HH:MM" or "-HH:MM" after the seconds (and any fraction).
    const char *p = s + 19;
    while (*p == '.' || isdigit((unsigned char)*p)) p++;
    if (*p == '+' || *p == '-') {
        int oh = 0, om = 0;
        sscanf(p + 1, "%2d:%2d", &oh, &om);
        long off = oh * 3600 + om * 60;
        t -= (*p == '+') ? off : -off;
    }
    return (time_t)t;
}

void util_one_line(char *s)
{
    char *w = s;
    bool space = true;   // drops leading spaces
    for (char *r = s; *r; r++) {
        char c = (*r == '\n' || *r == '\r' || *r == '\t') ? ' ' : *r;
        if (c == ' ') {
            if (!space) *w++ = ' ';
            space = true;
        } else {
            *w++ = c;
            space = false;
        }
    }
    if (w > s && w[-1] == ' ') w--;
    *w = 0;
}

void util_clean_message(char *s)
{
    char *w = s;
    for (char *r = s; *r; r++) {
        if (*r == '*' || *r == '`' || (*r == '_' && (r == s || r[-1] == ' ' || r[1] == ' ' || !r[1]))) continue;
        *w++ = *r;
    }
    *w = 0;
    util_one_line(s);
}

void util_usage_name(const char *key, char *out, size_t n)
{
    static const struct { const char *word; const char *num; } nums[] = {
        {"one", "1"}, {"two", "2"}, {"three", "3"}, {"four", "4"}, {"five", "5"},
        {"six", "6"}, {"seven", "7"}, {"ten", "10"}, {"thirty", "30"},
    };
    char buf[48];
    strlcpy(buf, key ? key : "", sizeof buf);
    out[0] = 0;
    char *save = NULL;
    const char *num = NULL;
    for (char *tok = strtok_r(buf, "_", &save); tok; tok = strtok_r(NULL, "_", &save)) {
        bool done = false;
        for (size_t i = 0; i < sizeof nums / sizeof nums[0] && !done; i++) {
            if (strcmp(tok, nums[i].word) == 0) { num = nums[i].num; done = true; }
        }
        if (done) continue;
        char word[24];
        bool plural = num && strcmp(num, "1") != 0 &&
                      (strcmp(tok, "hour") == 0 || strcmp(tok, "day") == 0 || strcmp(tok, "minute") == 0);
        snprintf(word, sizeof word, "%s%s%s", num ? num : "", num ? " " : "", tok);
        if (plural) strlcat(word, "s", sizeof word);
        num = NULL;
        if (out[0]) strlcat(out, " ", n);
        if (strcmp(tok, "opus") == 0 || strcmp(tok, "sonnet") == 0) word[0] = toupper((unsigned char)word[0]);
        strlcat(out, word, n);
    }
}

void util_age(time_t t, char *out, size_t n)
{
    long d = (long)(time(NULL) - t);
    if (t <= 0) snprintf(out, n, "");
    else if (d < 60) snprintf(out, n, "now");
    else if (d < 3600) snprintf(out, n, "%ldm ago", d / 60);
    else if (d < 86400) snprintf(out, n, "%ldh ago", d / 3600);
    else snprintf(out, n, "%ldd ago", d / 86400);
}
