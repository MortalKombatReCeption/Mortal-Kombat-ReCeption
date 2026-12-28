#include "rw_clump.h"
#include "ssf.h"
#include <SDL_opengl.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static uint16_t rd16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }
static float rdf32(const uint8_t *p) {
    uint32_t u = rd32(p);
    float f;
    memcpy(&f, &u, 4);
    return f;
}

static bool valid_pos(float x, float y, float z)
{
    return isfinite(x) && isfinite(y) && isfinite(z) &&
           fabsf(x) < 100.0f && fabsf(y) < 100.0f && fabsf(z) < 100.0f;
}

bool rw_clump_load_ssf(const char *ssf_path, pc_clump *out)
{
    memset(out, 0, sizeof(*out));
    ssf_archive ssf;
    if (!ssf_load(ssf_path, &ssf)) return false;

    uint32_t csz = 0;
    const uint8_t *c = ssf_chunk(&ssf, 0, &csz);
    if (!c || csz < 64) { ssf_free(&ssf); return false; }

    /* Find first rwID_GEOMETRY (0x000F) with RW 3.6 version (0x1803ffff) */
    const uint8_t *geom = NULL;
    uint32_t geom_sz = 0;
    for (uint32_t i = 0; i + 32 <= csz; i += 4) {
        if (rd32(c + i) == 0x000F && rd32(c + i + 8) == 0x1803ffff) {
            uint32_t sz = rd32(c + i + 4);
            if (sz >= 40 && i + 12 + sz <= csz) {
                geom = c + i + 12;
                geom_sz = sz;
                break;
            }
        }
    }
    if (!geom) { ssf_free(&ssf); return false; }

    /* Inside RpGeometry Struct (0x0001): flags, ntri, nvert, nframe */
    if (rd32(geom) != 0x0001 || geom_sz < 56) { ssf_free(&ssf); return false; }
    uint32_t nvert = rd32(geom + 20);
    if (nvert == 0 || nvert > 65535) { ssf_free(&ssf); return false; }

    /* Locate Xbox NativeData Struct (0x0001 with platform==5) inside geom */
    const uint8_t *nd = NULL;
    uint32_t nd_sz = 0;
    for (uint32_t i = 48; i + 36 <= geom_sz; i++) {
        if (rd32(geom + i) == 0x0001 && rd32(geom + i + 8) == 0x1803ffff &&
            rd32(geom + i + 12) == 5 && rd32(geom + i + 28) == nvert) {
            nd = geom + i + 12;
            nd_sz = rd32(geom + i + 4);
            if (i + 12 + nd_sz <= geom_sz) break;
            nd = NULL;
        }
    }
    if (!nd) { ssf_free(&ssf); return false; }

    uint32_t ib_bytes = rd32(nd + 4);
    uint32_t stride   = rd32(nd + 32);
    if (stride < 12 || stride > 256 || (uint64_t)nvert * stride + 32 > nd_sz) {
        ssf_free(&ssf);
        return false;
    }

    /* Vertex buffer sits immediately after (8 + ib_bytes) inside NativeData */
    uint32_t vb_off = 8 + ib_bytes;
    if (vb_off + (uint64_t)nvert * stride > nd_sz) {
        vb_off = nd_sz - nvert * stride;
    }

    /* Find where the position floats start inside the vertex (offset 0 or 12..36) */
    uint32_t pos_off = 0;
    for (uint32_t po = 0; po + 12 <= stride; po += 4) {
        int good = 0;
        for (uint32_t k = 1; k < 8 && k < nvert; k++) {
            const uint8_t *v = nd + vb_off + k * stride + po;
            float x = rdf32(v), y = rdf32(v + 4), z = rdf32(v + 8);
            if (valid_pos(x, y, z) && (x != 0.0f || y != 0.0f || z != 0.0f)) good++;
        }
        if (good >= 4) { pos_off = po; break; }
    }

    out->verts = (float *)malloc((size_t)nvert * 3 * sizeof(float));
    out->nvert = nvert;
    float minx = 1e9f, maxx = -1e9f, miny = 1e9f, maxy = -1e9f, minz = 1e9f, maxz = -1e9f;
    for (uint32_t i = 0; i < nvert; i++) {
        const uint8_t *v = nd + vb_off + i * stride + pos_off;
        float x = rdf32(v), y = rdf32(v + 4), z = rdf32(v + 8);
        if (!valid_pos(x, y, z)) { x = y = z = 0.0f; }
        out->verts[i * 3 + 0] = x;
        out->verts[i * 3 + 1] = y;
        out->verts[i * 3 + 2] = z;
        if (i > 0 && (x != 0 || y != 0 || z != 0)) {
            if (x < minx) minx = x; if (x > maxx) maxx = x;
            if (y < miny) miny = y; if (y > maxy) maxy = y;
            if (z < minz) minz = z; if (z > maxz) maxz = z;
        }
    }
    out->cx = 0.5f * (minx + maxx);
    out->cy = 0.5f * (miny + maxy);
    out->cz = 0.5f * (minz + maxz);
    float dx = maxx - minx, dy = maxy - miny, dz = maxz - minz;
    out->radius = 0.5f * sqrtf(dx * dx + dy * dy + dz * dz);
    if (out->radius < 0.01f) out->radius = 1.0f;

    /* Extract triangle-strip u16 indices from the IB region before vb_off */
    uint32_t ib_start = 0x440;
    if (ib_start >= vb_off) ib_start = 32;
    uint32_t raw_cnt = (vb_off - ib_start) / 2;
    out->indices = (uint16_t *)malloc((size_t)raw_cnt * 3 * sizeof(uint16_t));
    uint32_t nidx = 0;
    for (uint32_t i = 0; i + 2 < raw_cnt; i++) {
        uint16_t a = rd16(nd + ib_start + i * 2);
        uint16_t b = rd16(nd + ib_start + (i + 1) * 2);
        uint16_t d = rd16(nd + ib_start + (i + 2) * 2);
        if (a < nvert && b < nvert && d < nvert && a != b && b != d && a != d) {
            if (i & 1) {
                out->indices[nidx++] = b;
                out->indices[nidx++] = a;
                out->indices[nidx++] = d;
            } else {
                out->indices[nidx++] = a;
                out->indices[nidx++] = b;
                out->indices[nidx++] = d;
            }
        }
    }
    out->nindex = nidx;
    ssf_free(&ssf);
    return out->nvert > 0 && out->nindex > 0;
}

void rw_clump_render(const pc_clump *c, float angle_deg, float x_off, float y_off, float scale, bool legacy_tint)
{
    if (!c || !c->verts || !c->indices || c->nindex == 0) return;

    glMatrixMode(GL_PROJECTION);
    glPushMatrix();
    glLoadIdentity();
    float aspect = 16.0f / 9.0f;
    float f = 1.0f / tanf(45.0f * 0.5f * 3.14159265f / 180.0f);
    float zn = 0.1f, zf = 100.0f;
    float proj[16] = {
        f / aspect, 0, 0, 0,
        0, f, 0, 0,
        0, 0, (zf + zn) / (zn - zf), -1,
        0, 0, (2 * zf * zn) / (zn - zf), 0
    };
    glLoadMatrixf(proj);

    glMatrixMode(GL_MODELVIEW);
    glPushMatrix();
    glLoadIdentity();
    glTranslatef(x_off, y_off, -2.6f);
    glRotatef(angle_deg, 0.0f, 1.0f, 0.0f);
    float norm_s = scale / c->radius;
    glScalef(norm_s, norm_s, norm_s);
    glTranslatef(-c->cx, -c->cy, -c->cz);

    glEnable(GL_DEPTH_TEST);
    glDisable(GL_TEXTURE_2D);
    glPolygonMode(GL_FRONT_AND_BACK, GL_LINE);
    glColor3f(legacy_tint ? 1.0f : 0.75f, legacy_tint ? 0.35f : 0.85f, legacy_tint ? 0.25f : 1.0f);

    glEnableClientState(GL_VERTEX_ARRAY);
    glVertexPointer(3, GL_FLOAT, 0, c->verts);
    glDrawElements(GL_TRIANGLES, (GLsizei)c->nindex, GL_UNSIGNED_SHORT, c->indices);
    glDisableClientState(GL_VERTEX_ARRAY);

    glPolygonMode(GL_FRONT_AND_BACK, GL_FILL);
    glDisable(GL_DEPTH_TEST);
    glPopMatrix();
    glMatrixMode(GL_PROJECTION);
    glPopMatrix();
    glMatrixMode(GL_MODELVIEW);
}

void rw_clump_free(pc_clump *c)
{
    if (!c) return;
    free(c->verts);
    free(c->indices);
    memset(c, 0, sizeof(*c));
}
