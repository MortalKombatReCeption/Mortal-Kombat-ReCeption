#pragma once
#include <stdbool.h>
#include <stddef.h>

typedef void (*xiso_progress_cb)(int done, int total, const char *rel_path, void *user);

/* Extract an Xbox XISO / Redump ISO to out_dir. Returns extracted file count, or -1 on error. */
int xiso_extract_all(const char *iso_path, const char *out_dir, xiso_progress_cb cb, void *user);
