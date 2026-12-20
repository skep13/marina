#pragma once
#include <stddef.h>
#include <time.h>

// "2026-12-02T21:47:00+00:00" -> unix seconds (0 if it can't be read).
time_t util_parse_iso(const char *s);
// Newlines and runs of spaces become single spaces; trims the ends.
void util_one_line(char *s);
// util_one_line, plus removes markdown emphasis (*, _, `) so it reads plainly.
void util_clean_message(char *s);
// "five_hour" -> "5 hours", "seven_day" -> "7 days", "seven_day_opus" -> "7 days Opus".
void util_usage_name(const char *key, char *out, size_t n);
// "3m", "2h", "yesterday" style age of a time, relative to now.
void util_age(time_t t, char *out, size_t n);
