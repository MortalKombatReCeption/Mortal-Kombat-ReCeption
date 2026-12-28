#include "sec.h"
#include <string.h>

static uint32_t rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

const uint8_t *sec_find(const uint8_t *sec, size_t sec_size, const char *name, uint32_t *out_size)
{
    if (!sec || sec_size < 0x20 || memcmp(sec, " CES", 4) != 0) return NULL;
    uint32_t cnt = rd32(sec + 0x10);
    if (cnt == 0 || 0x20 + (size_t)cnt * 16 > sec_size) return NULL;
    size_t str_base = 0x20 + (size_t)cnt * 16 - 4;

    for (uint32_t i = 0; i < cnt; i++) {
        const uint8_t *e = sec + 0x20 + i * 16;
        uint32_t off  = rd32(e + 0);
        uint32_t sz   = rd32(e + 4);
        uint32_t nidx = rd32(e + 8);
        if (str_base + nidx >= sec_size) continue;
        const char *ename = (const char *)(sec + str_base + nidx);
        if (strcmp(ename, name) == 0 && (size_t)off + sz <= sec_size) {
            if (out_size) *out_size = sz;
            return sec + off;
        }
    }
    return NULL;
}
