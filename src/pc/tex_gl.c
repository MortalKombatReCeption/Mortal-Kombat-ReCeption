#include "tex_gl.h"
#include <stdlib.h>
#include <string.h>

static uint32_t rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* De-interleave Xbox Morton (Z-order) 2D coordinates for power-of-2 textures. */
static uint32_t morton_index(uint32_t x, uint32_t y, uint32_t w, uint32_t h)
{
    uint32_t idx = 0, bit = 1;
    uint32_t mx = w - 1, my = h - 1;
    while (mx || my) {
        if (mx) { if (x & 1) idx |= bit; x >>= 1; mx >>= 1; bit <<= 1; }
        if (my) { if (y & 1) idx |= bit; y >>= 1; my >>= 1; bit <<= 1; }
    }
    return idx;
}

bool tex_gl_load_midway(const uint8_t *data, size_t size, bool unswizzle, pc_texture *out)
{
    memset(out, 0, sizeof(*out));
    if (!data || size < 0x480) return false;

    uint32_t w = rd32(data + 0x00) >> 8;
    uint32_t h = rd32(data + 0x04) >> 8;
    if (w == 0 || h == 0 || w > 2048 || h > 2048) return false;
    if (0x480 + (size_t)w * h > size) return false;

    const uint8_t *pal = data + 0x80;
    const uint8_t *pix = data + 0x480;
    uint8_t *rgba = (uint8_t *)malloc((size_t)w * h * 4);
    if (!rgba) return false;

    bool pow2 = ((w & (w - 1)) == 0) && ((h & (h - 1)) == 0);
    for (uint32_t y = 0; y < h; y++) {
        for (uint32_t x = 0; x < w; x++) {
            uint32_t src = (unswizzle && pow2) ? morton_index(x, y, w, h) : (y * w + x);
            uint8_t ci = pix[src];
            uint32_t dst = (y * w + x) * 4;
            rgba[dst + 0] = pal[ci * 4 + 0];
            rgba[dst + 1] = pal[ci * 4 + 1];
            rgba[dst + 2] = pal[ci * 4 + 2];
            rgba[dst + 3] = pal[ci * 4 + 3];
        }
    }

    GLuint tid = 0;
    glGenTextures(1, &tid);
    glBindTexture(GL_TEXTURE_2D, tid);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, (GLsizei)w, (GLsizei)h, 0, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
    free(rgba);

    out->gl_tex = tid;
    out->width = w;
    out->height = h;
    return tid != 0;
}

void tex_gl_draw_quad(const pc_texture *tex, float x, float y, float w, float h)
{
    if (!tex || !tex->gl_tex) return;
    glEnable(GL_TEXTURE_2D);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    glBindTexture(GL_TEXTURE_2D, tex->gl_tex);
    glColor4f(1.0f, 1.0f, 1.0f, 1.0f);
    glBegin(GL_QUADS);
    glTexCoord2f(0.0f, 0.0f); glVertex2f(x, y);
    glTexCoord2f(1.0f, 0.0f); glVertex2f(x + w, y);
    glTexCoord2f(1.0f, 1.0f); glVertex2f(x + w, y + h);
    glTexCoord2f(0.0f, 1.0f); glVertex2f(x, y + h);
    glEnd();
}

void tex_gl_free(pc_texture *tex)
{
    if (tex && tex->gl_tex) {
        glDeleteTextures(1, &tex->gl_tex);
        tex->gl_tex = 0;
    }
}
