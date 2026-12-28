#include "ssf.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

bool ssf_load(const char *path, ssf_archive *out)
{
    memset(out, 0, sizeof(*out));
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz < 0x20) { fclose(f); return false; }

    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
    if (!buf) { fclose(f); return false; }
    if (fread(buf, 1, (size_t)sz, f) != (size_t)sz) {
        free(buf); fclose(f); return false;
    }
    fclose(f);

    if (memcmp(buf, " CES", 4) != 0) {
        free(buf); return false;
    }

    out->data = buf;
    out->size = (size_t)sz;
    out->is_v02 = (memcmp(buf + 0x14, "0.2\0", 4) == 0);
    out->count = rd32(buf + 0x10);
    if (out->count > 4096) { ssf_free(out); return false; }

    out->entries = (ssf_entry *)calloc(out->count, sizeof(ssf_entry));
    if (!out->entries) { ssf_free(out); return false; }

    if (out->is_v02) {
        for (uint32_t i = 0; i < out->count; i++) {
            const uint8_t *e = buf + 0x20 + i * 16;
            if (e + 16 > buf + sz) break;
            out->entries[i].offset = rd32(e + 0);
            out->entries[i].size   = rd32(e + 4);
            out->entries[i].param  = rd32(e + 8);
            out->entries[i].kind   = rd32(e + 12);
        }
    } else {
        for (uint32_t i = 0; i < out->count; i++) {
            const uint8_t *e = buf + 0x18 + i * 12;
            if (e + 12 > buf + sz) break;
            out->entries[i].kind   = rd32(e + 0);
            out->entries[i].offset = rd32(e + 4);
            out->entries[i].size   = rd32(e + 8);
        }
    }
    return true;
}

void ssf_free(ssf_archive *a)
{
    free(a->entries);
    free(a->data);
    memset(a, 0, sizeof(*a));
}

const uint8_t *ssf_chunk(const ssf_archive *a, uint32_t index, uint32_t *out_size)
{
    if (!a || index >= a->count) return NULL;
    uint32_t off = a->entries[index].offset;
    uint32_t sz  = a->entries[index].size;
    if ((size_t)off + sz > a->size) return NULL;
    if (out_size) *out_size = sz;
    return a->data + off;
}
