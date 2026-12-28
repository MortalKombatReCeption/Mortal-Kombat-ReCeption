#pragma once
#include <stdint.h>
#include <stddef.h>

/* Find a named sub-entry inside a nested Midway " CES" (.sec) container. */
const uint8_t *sec_find(const uint8_t *sec, size_t sec_size, const char *name, uint32_t *out_size);
