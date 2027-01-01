#define GL_GLEXT_PROTOTYPES
#include "recomp_gl.h"
#include "texmod.h"

#include <SDL2/SDL_opengl.h>
#include <SDL2/SDL_opengl_glext.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MKD_GL_MAX_TEX 8192

typedef struct {
    uint32_t id;
    GLuint   gl;
} RecompTexEntry;

static RecompTexEntry g_rtex[MKD_GL_MAX_TEX];
static int g_num_rtex = 0;

static GLuint recomp_find_tex(uint32_t id) {
    for (int i = 0; i < g_num_rtex; i++) {
        if (g_rtex[i].id == id) return g_rtex[i].gl;
    }
    return 0;
}

/* Xbox NV2A Morton/Z-order swizzle address calculation */
static uint32_t recomp_unswizzle_idx(uint32_t x, uint32_t y, uint32_t w, uint32_t h) {
    uint32_t sx = 0, sy = 0, shift = 0;
    for (uint32_t i = 0; (1u << i) < w || (1u << i) < h; i++) {
        if ((1u << i) < w) { if (x & (1u << i)) sx |= (1u << shift); shift++; }
        if ((1u << i) < h) { if (y & (1u << i)) sy |= (1u << shift); shift++; }
    }
    return sx | sy;
}

static void recomp_decode_dxt_block(const uint8_t *blk, uint8_t *out, int out_stride, int mode) {
    const uint8_t *cblk = (mode == 1) ? blk : blk + 8;
    uint16_t c0 = (uint16_t)(cblk[0] | (cblk[1] << 8));
    uint16_t c1 = (uint16_t)(cblk[2] | (cblk[3] << 8));
    uint8_t col[4][4];
    col[0][2] = (uint8_t)(((c0 >> 11) & 31) * 255 / 31);
    col[0][1] = (uint8_t)(((c0 >> 5) & 63) * 255 / 63);
    col[0][0] = (uint8_t)((c0 & 31) * 255 / 31);
    col[0][3] = 255;
    col[1][2] = (uint8_t)(((c1 >> 11) & 31) * 255 / 31);
    col[1][1] = (uint8_t)(((c1 >> 5) & 63) * 255 / 63);
    col[1][0] = (uint8_t)((c1 & 31) * 255 / 31);
    col[1][3] = 255;
    if (mode != 1 || c0 > c1) {
        for (int i = 0; i < 3; i++) {
            col[2][i] = (uint8_t)((2 * col[0][i] + col[1][i]) / 3);
            col[3][i] = (uint8_t)((col[0][i] + 2 * col[1][i]) / 3);
        }
        col[2][3] = 255;
        col[3][3] = 255;
    } else {
        for (int i = 0; i < 3; i++) {
            col[2][i] = (uint8_t)((col[0][i] + col[1][i]) / 2);
            col[3][i] = 0;
        }
        col[2][3] = 255;
        col[3][3] = 0;
    }
    uint32_t bits = (uint32_t)cblk[4] | ((uint32_t)cblk[5] << 8) |
                    ((uint32_t)cblk[6] << 16) | ((uint32_t)cblk[7] << 24);
    uint64_t abits = 0;
    if (mode == 5) {
        for (int i = 0; i < 6; i++) abits |= ((uint64_t)blk[2 + i]) << (i * 8);
    }
    for (int py = 0; py < 4; py++) {
        for (int px = 0; px < 4; px++) {
            int idx = (int)((bits >> ((py * 4 + px) * 2)) & 3);
            uint8_t *dst = out + py * out_stride + px * 4;
            dst[0] = col[idx][0]; dst[1] = col[idx][1]; dst[2] = col[idx][2]; dst[3] = col[idx][3];
            if (mode == 3) {
                int sh = (py * 4 + px) * 4;
                uint8_t a4 = (uint8_t)((blk[sh >> 3] >> (sh & 7)) & 0xF);
                dst[3] = (uint8_t)(a4 * 17);
            } else if (mode == 5) {
                uint8_t a0 = blk[0], a1 = blk[1];
                int ai = (int)((abits >> ((py * 4 + px) * 3)) & 7);
                if (ai == 0) dst[3] = a0;
                else if (ai == 1) dst[3] = a1;
                else if (a0 > a1) dst[3] = (uint8_t)(((8 - ai) * a0 + (ai - 1) * a1) / 7);
                else if (ai < 6)  dst[3] = (uint8_t)(((6 - ai) * a0 + (ai - 1) * a1) / 5);
                else dst[3] = (ai == 6) ? 0 : 255;
            }
        }
    }
}

/* textures the game rewrites again and again (fighter shadow images every frame, render targets) are not dumped:
   each new content had a new hash, so MKD_DUMP_TEXTURES wrote two PNGs per frame in fights (user: 40 fps) */
static int recomp_tex_dynamic(uint32_t id) {
    static uint32_t key[4096], cnt[4096];
    uint32_t h = (id * 2654435761u) >> 20;
    for (uint32_t k = 0; k < 4096u; k++, h = (h + 1u) & 4095u) {
        if (key[h] == id) return ++cnt[h] > 3u;
        if (!key[h]) { key[h] = id; cnt[h] = 1; return 0; }
    }
    return 1;
}
/* Button-icon themes: the original pixels of every texture a theme replaces (fonts with button glyphs, menu
 * icons; about 20) are kept, so a theme change can re-upload them at once (recomp_gl_retheme) without the game
 * sending anything again. */
typedef struct { uint32_t id, w, h; uint64_t hash; uint8_t *bgra; GLuint var[3]; } ThemeTex;
static ThemeTex g_thtex[64];
static int g_nthtex;

static void theme_keep(uint32_t id, uint64_t hash, uint32_t w, uint32_t h, const uint8_t *bgra)
{
    int i = 0;
    while (i < g_nthtex && g_thtex[i].id != id) i++;
    if (i == g_nthtex) {
        if (g_nthtex == 64) return;
        g_nthtex++;
        g_thtex[i].bgra = NULL;
    }
    size_t n = (size_t)w * h * 4;
    uint8_t *c = (uint8_t *)realloc(g_thtex[i].bgra, n);
    if (!c) return;
    memcpy(c, bgra, n);
    for (int v = 0; v < 3; v++) if (g_thtex[i].var[v]) glDeleteTextures(1, &g_thtex[i].var[v]);
    g_thtex[i] = (ThemeTex){ id, w, h, hash, c, { 0, 0, 0 } };
}

/* Per-player icons (Automatic setting): on = players' styles differ. On the game's controller screen the left half
 * of the screen gets player 1's style and the right half player 2's; while a fight is paused everything gets the
 * pausing player's style (`pause` = 0 / 1, else -1). Styles are theme numbers 0 Xbox, 1 PS2, 2 GameCube. */
static int g_pp_on, g_pp_style[2], g_pp_pause = -1;
void recomp_gl_player_icons(int on, int s1, int s2, int pause_port)
{
    g_pp_on = on; g_pp_style[0] = s1; g_pp_style[1] = s2; g_pp_pause = pause_port;
}
static ThemeTex *theme_of(uint32_t id)
{
    for (int i = 0; i < g_nthtex; i++) if (g_thtex[i].id == id && g_thtex[i].bgra) return &g_thtex[i];
    return NULL;
}
static GLuint theme_variant(ThemeTex *t, int style)          /* that style's copy of a themed texture */
{
    if (style < 0 || style > 2) return 0;
    if (!t->var[style]) {
        int rw = 0, rh = 0;
        uint8_t *rep = style ? texmod_load_theme(t->hash, style, &rw, &rh) : NULL;
        glGenTextures(1, &t->var[style]);
        glBindTexture(GL_TEXTURE_2D, t->var[style]);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, GL_TRUE);
        if (rep) { glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, rw, rh, 0, GL_RGBA, GL_UNSIGNED_BYTE, rep); texmod_free(rep); }
        else glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, (GLsizei)t->w, (GLsizei)t->h, 0, GL_BGRA, GL_UNSIGNED_BYTE, t->bgra);
    }
    return t->var[style];
}
/* the game's controller screen: its pad picture XB_CONTROLLER_1 (themed) and a player's panel frame CONTROLLER_BOT */
#define HASH_PAD 0xa88bdd772e8bb25dull
#define HASH_PANEL 0x03db2c0824c05d03ull
static uint32_t g_panel_id;
static int g_ctl_now;
int recomp_gl_ctl_screen(void) { return g_ctl_now; }
static void ctl_scan(const MkdBridge *br)
{
    int pad = 0, panel = 0;
    for (uint32_t i = 0; i < br->cmd_count && i < MKD_MAX_CMDS; i++) {
        uint32_t id = br->cmds[i].tex_id;
        if (!id) continue;
        if (g_panel_id && id == g_panel_id) panel = 1;
        const ThemeTex *t = theme_of(id);
        if (t && t->hash == HASH_PAD) pad = 1;
    }
    g_ctl_now = pad ? (panel ? 2 : 1) : 0;
}
static void theme_player_bind(const MkdBridge *br, const MkdDrawCmd *c)
{
    if (!g_pp_on || !c->tex_id) return;
    int side;
    if (g_pp_pause == 0 || g_pp_pause == 1) side = g_pp_pause;
    else if (g_ctl_now) {
        float sx = 0.0f;
        uint32_t n = c->vert_count ? c->vert_count : 1u;
        for (uint32_t j = 0; j < c->vert_count; j++) sx += br->verts[c->first_vert + j].x;
        side = sx / (float)n >= (float)br->width * 0.5f;
    } else return;
    ThemeTex *t = theme_of(c->tex_id);
    if (!t) return;
    GLuint v = theme_variant(t, g_pp_style[side]);
    if (v) { glBindTexture(GL_TEXTURE_2D, v); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
             glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE); }
}

static void theme_upload(GLuint tex, const ThemeTex *t)
{
    int rw = 0, rh = 0;
    uint8_t *rep = texmod_load(t->hash, &rw, &rh);
    glBindTexture(GL_TEXTURE_2D, tex);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, GL_TRUE);
    if (rep) {
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, rw, rh, 0, GL_RGBA, GL_UNSIGNED_BYTE, rep);
        texmod_free(rep);
    } else {
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, (GLsizei)t->w, (GLsizei)t->h, 0, GL_BGRA, GL_UNSIGNED_BYTE, t->bgra);
    }
}

void recomp_gl_retheme(void)
{
    int n = 0;
    for (int i = 0; i < g_nthtex; i++) {
        GLuint tex = recomp_find_tex(g_thtex[i].id);
        if (tex && g_thtex[i].bgra) { theme_upload(tex, &g_thtex[i]); n++; }
    }
    printf("[buttons] %d texture(s) switched\n", n);
}

static GLuint recomp_upload_tex(uint32_t id, uint32_t w, uint32_t h, uint32_t fmt,
                                const uint8_t *data, uint32_t bytes) {
    GLuint tex = recomp_find_tex(id);
    if (!tex) {
        glGenTextures(1, &tex);
        if (g_num_rtex < MKD_GL_MAX_TEX) {
            g_rtex[g_num_rtex].id = id;
            g_rtex[g_num_rtex].gl = tex;
            g_num_rtex++;
        }
    }
    glBindTexture(GL_TEXTURE_2D, tex);

    /* Decode to linear BGRA8 */
    uint8_t *tmp = NULL;
    const uint8_t *bgra = data;
    if (fmt != MKD_TEX_BGRA8) {
        tmp = (uint8_t *)malloc((size_t)w * (size_t)h * 4);
        if (!tmp) return tex;
        if (fmt == MKD_TEX_BGRA_SWIZ) {
            const uint32_t *src = (const uint32_t *)data;
            uint32_t *dst = (uint32_t *)tmp;
            for (uint32_t y = 0; y < h; y++)
                for (uint32_t x = 0; x < w; x++)
                    dst[y * w + x] = src[recomp_unswizzle_idx(x, y, w, h)];
        } else if (fmt == MKD_TEX_P8_SWIZ) {
            const uint32_t *pal = (const uint32_t *)data;
            const uint8_t  *idx = data + 1024;
            uint32_t *dst = (uint32_t *)tmp;
            for (uint32_t y = 0; y < h; y++)
                for (uint32_t x = 0; x < w; x++)
                    dst[y * w + x] = pal[idx[recomp_unswizzle_idx(x, y, w, h)]];
        } else {
            int mode = (fmt == MKD_TEX_DXT1) ? 1 : (fmt == MKD_TEX_DXT3 ? 3 : 5);
            int bsz = (mode == 1) ? 8 : 16;
            const uint8_t *p = data;
            for (uint32_t by = 0; by < h; by += 4)
                for (uint32_t bx = 0; bx < w; bx += 4) {
                    recomp_decode_dxt_block(p, tmp + (by * w + bx) * 4, (int)w * 4, mode);
                    p += bsz;
                }
        }
        bgra = tmp;
    }

    /* HD texture packs / dumping (mods/<id>/textures, MKD_DUMP_TEXTURES) */
    if (texmod_active()) {
        uint64_t hsh = texmod_hash(w, h, fmt, data, bytes ? bytes : (size_t)w * h * 4);
        if (!recomp_tex_dynamic(id)) texmod_dump(hsh, w, h, bgra);
        if (texmod_theme_knows(hsh)) theme_keep(id, hsh, w, h, bgra);
        if (hsh == HASH_PANEL) g_panel_id = id;
        int rw = 0, rh = 0;
        uint8_t *rep = texmod_load(hsh, &rw, &rh);
        if (rep) {
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, GL_TRUE);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, rw, rh, 0, GL_RGBA, GL_UNSIGNED_BYTE, rep);
            texmod_free(rep);
            free(tmp);
            return tex;
        }
    }

    /* mipmaps + anisotropic filtering: without them fine textures (woven cloth, floor cracks, distant walls)
     * shimmered and flickered whenever they were drawn smaller than their size (the Xbox textures carry their
     * own mip chains; generating them here gives the same result). MKD_NO_MIPMAPS=1 = the old behaviour. */
    static int mip = -1;
    static float aniso = 0.0f;
    if (mip < 0) {
        mip = !getenv("MKD_NO_MIPMAPS");
        const char *ext = (const char *)glGetString(GL_EXTENSIONS);
        if (mip && ext && strstr(ext, "GL_EXT_texture_filter_anisotropic")) {
            glGetFloatv(0x84FF /* MAX_TEXTURE_MAX_ANISOTROPY_EXT */, &aniso);
            if (aniso > 8.0f) aniso = 8.0f;
        }
    }
    glTexParameteri(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, mip ? GL_TRUE : GL_FALSE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, mip ? GL_LINEAR_MIPMAP_LINEAR : GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    if (aniso > 1.0f) glTexParameterf(GL_TEXTURE_2D, 0x84FE /* TEXTURE_MAX_ANISOTROPY_EXT */, aniso);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, (GLsizei)w, (GLsizei)h, 0,
                 GL_BGRA, GL_UNSIGNED_BYTE, bgra);
    free(tmp);
    return tex;
}

unsigned (*recomp_movie_tex_fn)(const MkdBridge *br);
static GLuint recomp_bind_tex(const MkdBridge *br, uint32_t id, uint32_t w, uint32_t h,
                              uint32_t fmt, uint32_t off, uint32_t bytes) {
    GLuint tex = 0;
    if (fmt == MKD_TEX_MOVIE) {
        tex = recomp_movie_tex_fn ? recomp_movie_tex_fn(br) : 0;
    } else if (id) {
        if (off != 0xFFFFFFFFu && off + bytes <= MKD_TEX_POOL_SIZE && w && h) {
            tex = recomp_upload_tex(id, w, h, fmt, br->tex_pool + off, bytes);
        } else {
            tex = recomp_find_tex(id);
        }
    }
    if (tex) {
        glEnable(GL_TEXTURE_2D);
        glBindTexture(GL_TEXTURE_2D, tex);
    } else {
        glDisable(GL_TEXTURE_2D);
    }
    return tex;
}

static GLenum rw_blend_to_gl(uint32_t b) {
    switch (b) {
    case 1:  return GL_ZERO;
    case 2:  return GL_ONE;
    case 3:  return GL_SRC_COLOR;
    case 4:  return GL_ONE_MINUS_SRC_COLOR;
    case 5:  return GL_SRC_ALPHA;
    case 6:  return GL_ONE_MINUS_SRC_ALPHA;
    case 7:  return GL_DST_ALPHA;
    case 8:  return GL_ONE_MINUS_DST_ALPHA;
    case 9:  return GL_DST_COLOR;
    case 10: return GL_ONE_MINUS_DST_COLOR;
    default: return GL_ONE;
    }
}

static GLenum rw_prim_to_gl(uint32_t p) {
    if (p == 1 || p == 2) return GL_LINE_STRIP;
    if (p == 4) return GL_TRIANGLE_STRIP;
    if (p == 5) return GL_TRIANGLE_FAN;
    if (p == 8) return GL_QUADS;
    if (p == 9) return GL_QUAD_STRIP;
    return GL_TRIANGLES;
}

static void recomp_render_3d(const MkdBridge *br, uint32_t first, uint32_t ncmd) {
    if (first >= ncmd) return;

    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    glDepthMask(GL_TRUE);
    glEnable(GL_BLEND);
    glEnable(GL_ALPHA_TEST);
    glAlphaFunc(GL_GREATER, 0.02f);

    /* pass 1 = arena decals (src_blend 0x800: floor shadows / stripes lying on the floor), drawn after the
     * surfaces they lie on whatever order the game used */
    for (int pass = 0; pass < 2; pass++)
    for (uint32_t i = first; i < ncmd; i++) {
        const MkdDrawCmd3D *c = &br->cmds3d[i];
        if (((c->src_blend & 0x800u) != 0) != pass) continue;
        if (c->first_vert + c->vert_count > MKD_MAX_VERTS_3D) continue;
        if (c->first_idx + c->idx_count > MKD_MAX_INDICES_3D) continue;

        if (recomp_bind_tex(br, c->tex_id, c->tex_w, c->tex_h, c->tex_fmt, c->tex_off, c->tex_bytes)) {
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);
        }
        uint32_t sb = c->src_blend & 0xFFu;
        /* 0x100 = D3DRS_ZWRITEENABLE on, 0x200 = explicitly off, neither = legacy opaque heuristic */
        GLboolean zw = (c->src_blend & 0x200u) ? GL_FALSE
                     : ((c->src_blend & 0x100u) != 0 || (sb == 2 && c->dst_blend == 1)) ? GL_TRUE : GL_FALSE;
        glDepthMask(zw);
        /* decals (blended, no depth writes: Slaughterhouse's SH_WoodCrack floor cracks, blood pools) lie exactly on
         * the surface below; pull them towards the camera a little or they z-fight (flickering streaks) */
        { static int off = -1; if (off < 0) off = !getenv("MKD_NO_DECAL_OFFSET");
          if (off && !zw) { glEnable(GL_POLYGON_OFFSET_FILL); glPolygonOffset(-1.0f, -4.0f); }
          else glDisable(GL_POLYGON_OFFSET_FILL); }
        glBlendFunc(rw_blend_to_gl(sb), rw_blend_to_gl(c->dst_blend));
        /* 0x400 = game had alpha test off / ALWAYS (fighter gloss-mask alpha must not cut holes) */
        if (c->src_blend & 0x400u) glDisable(GL_ALPHA_TEST);
        else glEnable(GL_ALPHA_TEST);
        /* 0x1000 / 0x2000 = D3DRS_CULLMODE CW / CCW: D3D winding is in screen space (y down), GL's in window space
         * (y up); checked on screen: 0x1000 culls GL clockwise faces (the other way showed the inside of faces) */
        if (c->src_blend & 0x3000u) { glEnable(GL_CULL_FACE); glCullFace(GL_BACK); glFrontFace((c->src_blend & 0x1000u) ? GL_CCW : GL_CW); }
        else glDisable(GL_CULL_FACE);
        if (c->fog_mode) {
            GLfloat fc[4] = { ((c->fog_color >> 16) & 0xFF) / 255.0f, ((c->fog_color >> 8) & 0xFF) / 255.0f,
                              (c->fog_color & 0xFF) / 255.0f, 1.0f };
            glEnable(GL_FOG);
            glFogi(GL_FOG_MODE, c->fog_mode == 3 ? GL_LINEAR : (c->fog_mode == 2 ? GL_EXP2 : GL_EXP));
            glFogf(GL_FOG_START, c->fog_start);
            glFogf(GL_FOG_END, c->fog_end);
            glFogf(GL_FOG_DENSITY, c->fog_density);
            glFogfv(GL_FOG_COLOR, fc);
        } else {
            glDisable(GL_FOG);
        }

        glMatrixMode(GL_PROJECTION);
        glLoadMatrixf(c->proj);
        glMatrixMode(GL_MODELVIEW);
        glLoadMatrixf(c->view);
        glMultMatrixf(c->world);

        const MkdVert3D *v = &br->verts3d[c->first_vert];
        glBegin(rw_prim_to_gl(c->prim_type));
        if (c->idx_count) {
            const uint16_t *idx = &br->indices3d[c->first_idx];
            for (uint32_t j = 0; j < c->idx_count; j++) {
                uint16_t k = idx[j];
                if (k >= c->vert_count) continue;
                uint32_t col = v[k].color;
                glColor4ub((col >> 16) & 0xFF, (col >> 8) & 0xFF, col & 0xFF, (col >> 24) & 0xFF);
                glTexCoord2f(v[k].u, v[k].v);
                glVertex3f(v[k].x, v[k].y, v[k].z);
            }
        } else {
            for (uint32_t j = 0; j < c->vert_count; j++) {
                uint32_t col = v[j].color;
                glColor4ub((col >> 16) & 0xFF, (col >> 8) & 0xFF, col & 0xFF, (col >> 24) & 0xFF);
                glTexCoord2f(v[j].u, v[j].v);
                glVertex3f(v[j].x, v[j].y, v[j].z);
            }
        }
        glEnd();
    }
    glDisable(GL_ALPHA_TEST);
    glDisable(GL_FOG);
    glDisable(GL_CULL_FACE);
    glDisable(GL_POLYGON_OFFSET_FILL);
    glDepthMask(GL_TRUE);
}

static void recomp_render_2d(const MkdBridge *br, uint32_t first, uint32_t ncmd) {
    if (first >= ncmd) return;
    glDisable(GL_DEPTH_TEST);
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glOrtho(0.0, (double)br->width, (double)br->height, 0.0, -1.0, 1.0);
    glMatrixMode(GL_MODELVIEW);
    glLoadIdentity();
    glEnable(GL_BLEND);

    for (uint32_t i = first; i < ncmd; i++) {
        const MkdDrawCmd *c = &br->cmds[i];
        if (c->first_vert + c->vert_count > MKD_MAX_VERTS) continue;
        if (c->idx_count && c->first_idx + c->idx_count > MKD_MAX_INDICES) continue;

        if (recomp_bind_tex(br, c->tex_id, c->tex_w, c->tex_h, c->tex_fmt, c->tex_off, c->tex_bytes)) {
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            theme_player_bind(br, c);
        }
        glBlendFunc(rw_blend_to_gl(c->src_blend), rw_blend_to_gl(c->dst_blend));

        const MkdVert2D *v = &br->verts[c->first_vert];
        glBegin(rw_prim_to_gl(c->prim_type));
        if (c->idx_count) {
            const uint16_t *idx = &br->indices[c->first_idx];
            for (uint32_t j = 0; j < c->idx_count; j++) {
                uint16_t k = idx[j];
                if (k >= c->vert_count) continue;
                uint32_t col = v[k].color;
                glColor4ub((col >> 16) & 0xFF, (col >> 8) & 0xFF, col & 0xFF, (col >> 24) & 0xFF);
                glTexCoord2f(v[k].u, v[k].v);
                glVertex2f(v[k].x, v[k].y);
            }
        } else {
            for (uint32_t j = 0; j < c->vert_count; j++) {
                uint32_t col = v[j].color;
                glColor4ub((col >> 16) & 0xFF, (col >> 8) & 0xFF, col & 0xFF, (col >> 24) & 0xFF);
                glTexCoord2f(v[j].u, v[j].v);
                glVertex2f(v[j].x, v[j].y);
            }
        }
        glEnd();
    }
}

static float g_aspect;
void recomp_gl_set_aspect(float aspect) { g_aspect = aspect; }
void recomp_render_frame(MkdBridge *br, int win_w, int win_h) {
    ctl_scan(br);
    if (g_aspect > 0.0f && win_w > 0 && win_h > 0) {   /* black bars around a picture of the game's shape */
        int vw = win_w, vh = win_h;
        if ((float)win_w > (float)win_h * g_aspect + 1.0f) vw = (int)((float)win_h * g_aspect + 0.5f);
        else if ((float)win_h > (float)win_w / g_aspect + 1.0f) vh = (int)((float)win_w / g_aspect + 0.5f);
        glDisable(GL_SCISSOR_TEST);
        glViewport(0, 0, win_w, win_h);
        glClearColor(0.0f, 0.0f, 0.0f, 1.0f);
        glClear(GL_COLOR_BUFFER_BIT);
        glViewport((win_w - vw) / 2, (win_h - vh) / 2, vw, vh);
        glEnable(GL_SCISSOR_TEST);
        glScissor((win_w - vw) / 2, (win_h - vh) / 2, vw, vh);
    } else glViewport(0, 0, win_w, win_h);
    uint32_t cc = br->clear_color;
    glClearColor(((cc >> 16) & 0xFF) / 255.0f,
                 ((cc >> 8)  & 0xFF) / 255.0f,
                 (cc         & 0xFF) / 255.0f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);

    /* Replay 2D and 3D in the order the game issued them.  Most screens draw 3D then the 2D HUD, but
     * e.g. Puzzle Kombat draws a 2D backdrop first, then the 3D fighters/blocks, then 2D boards; drawing
     * all 3D before all 2D hid the fighters and blocks behind the backdrop. */
    uint32_t n2 = br->cmd_count, n3 = br->cmd3d_count;
    if (n2 > MKD_MAX_CMDS) n2 = MKD_MAX_CMDS;
    if (n3 > MKD_MAX_CMDS_3D) n3 = MKD_MAX_CMDS_3D;
    uint32_t i2 = 0, i3 = 0;
    while (i2 < n2 || i3 < n3) {
        uint32_t lim2 = (i3 < n3 && br->cmds3d[i3].order2d < n2) ? br->cmds3d[i3].order2d : n2;
        if (lim2 > i2) { recomp_render_2d(br, i2, lim2); i2 = lim2; }
        uint32_t k = i3;
        while (k < n3 && br->cmds3d[k].order2d <= i2) k++;
        if (k > i3) { recomp_render_3d(br, i3, k); i3 = k; }
        else if (lim2 <= i2 && i2 >= n2) { recomp_render_3d(br, i3, n3); i3 = n3; }
    }

    glDisable(GL_SCISSOR_TEST);
    br->ack_seq = br->frame_seq;
}
