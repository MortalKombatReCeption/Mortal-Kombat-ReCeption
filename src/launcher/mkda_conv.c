#include "mkda_conv.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static void wr32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}
static uint32_t align2k(uint32_t x) { return (x + 2047u) & ~2047u; }

static uint32_t map_kind(uint32_t k)
{
    if (k == 6) return 1;
    if (k == 7) return 2;
    if (k == 8) return 3;
    if (k == 0) return 0;
    return 1;
}

static int convert_one(const char *src, const char *dst)
{
    FILE *f = fopen(src, "rb");
    if (!f) return 0;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz < 0x20) { fclose(f); return 0; }
    uint8_t *d = (uint8_t *)malloc((size_t)sz);
    if (!d) { fclose(f); return 0; }
    if (fread(d, 1, (size_t)sz, f) != (size_t)sz) { free(d); fclose(f); return 0; }
    fclose(f);

    if (memcmp(d, " CES", 4) != 0) { free(d); return 0; }
    if (memcmp(d + 0x14, "0.2\0", 4) == 0) {
        FILE *wf = fopen(dst, "wb");
        if (wf) { fwrite(d, 1, (size_t)sz, wf); fclose(wf); }
        free(d);
        return 1;
    }

    uint32_t unk1 = rd32(d + 0x04);
    uint32_t unk3 = rd32(d + 0x0C);
    uint32_t cnt  = rd32(d + 0x10);
    if (cnt == 0 || 0x18 + (size_t)cnt * 12 > (size_t)sz) { free(d); return 0; }

    uint32_t hdr_end = align2k(0x20 + cnt * 16);
    uint8_t *hdr_buf = (uint8_t *)calloc(hdr_end, 1);
    memcpy(hdr_buf, " CES", 4);
    wr32(hdr_buf + 0x04, unk1);
    wr32(hdr_buf + 0x08, 0);
    wr32(hdr_buf + 0x0C, unk3);
    wr32(hdr_buf + 0x10, cnt);
    memcpy(hdr_buf + 0x14, "0.2\0", 4);
    wr32(hdr_buf + 0x1C, 1);

    FILE *wf = fopen(dst, "wb");
    if (!wf) { free(hdr_buf); free(d); return 0; }
    fwrite(hdr_buf, 1, hdr_end, wf); /* placeholder header */

    uint32_t cur = hdr_end;
    uint8_t *zeros = (uint8_t *)calloc(2048, 1);
    for (uint32_t i = 0; i < cnt; i++) {
        uint32_t kind = map_kind(rd32(d + 0x18 + i * 12 + 0));
        uint32_t off  = rd32(d + 0x18 + i * 12 + 4);
        uint32_t csz  = rd32(d + 0x18 + i * 12 + 8);
        if ((size_t)off + csz > (size_t)sz) csz = 0;

        uint8_t *ent = hdr_buf + 0x20 + i * 16;
        wr32(ent + 0,  cur);
        wr32(ent + 4,  csz);
        wr32(ent + 8,  0x00350000);
        wr32(ent + 12, kind);

        if (csz) fwrite(d + off, 1, csz, wf);
        uint32_t pad = align2k(csz) - csz;
        if (pad) fwrite(zeros, 1, pad, wf);
        cur += csz + pad;
    }
    wr32(hdr_buf + 0x18, cur - hdr_end);
    fseek(wf, 0, SEEK_SET);
    fwrite(hdr_buf, 1, hdr_end, wf);

    fclose(wf);
    free(zeros);
    free(hdr_buf);
    free(d);
    return 1;
}

int mkda_import_all(const char *mkda_artxbox_dir, const char *mkd_art_dir)
{
    static const char *names[][2] = {
        { "mavado.ssf",  "mkda_mavado.ssf"   },
        { "reptile.ssf", "mkda_reptile.ssf"  },
        { "cyrax.ssf",   "mkda_cyrax.ssf"    },
        { "moloch.ssf",  "mkda_moloch.ssf"   },
        { "khan.ssf",    "mkda_shaokahn.ssf" },
    };
    int imported = 0;
    for (int i = 0; i < 5; i++) {
        char src[1024], dst[1024];
        snprintf(src, sizeof(src), "%s/%s", mkda_artxbox_dir, names[i][0]);
        snprintf(dst, sizeof(dst), "%s/%s", mkd_art_dir, names[i][1]);
        imported += convert_one(src, dst);
    }
    return imported;
}
