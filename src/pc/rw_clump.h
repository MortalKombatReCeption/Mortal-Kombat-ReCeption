#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    float   *verts;      /* 3 floats per vertex (x, y, z) */
    uint32_t nvert;
    uint16_t *indices;   /* triangle list (converted from strips) */
    uint32_t nindex;
    float    cx, cy, cz, radius;
} pc_clump;

/* Load the primary RpGeometry from a fighter/stage .ssf file. */
bool rw_clump_load_ssf(const char *ssf_path, pc_clump *out);
void rw_clump_render(const pc_clump *c, float angle_deg, float x_off, float y_off, float scale, bool legacy_tint);
void rw_clump_free(pc_clump *c);
