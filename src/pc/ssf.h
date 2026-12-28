#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

typedef struct {
    uint32_t offset;
    uint32_t size;
    uint32_t param;
    uint32_t kind;
} ssf_entry;

typedef struct {
    uint8_t   *data;
    size_t     size;
    bool       is_v02;
    uint32_t   count;
    ssf_entry *entries;
} ssf_archive;

bool ssf_load(const char *path, ssf_archive *out);
void ssf_free(ssf_archive *a);
const uint8_t *ssf_chunk(const ssf_archive *a, uint32_t index, uint32_t *out_size);
