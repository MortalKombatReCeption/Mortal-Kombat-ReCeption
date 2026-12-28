#include "pselect_pc.h"
#include "ssf.h"
#include "sec.h"
#include "tex_gl.h"
#include "rw_clump.h"
#include "krnl_shim.h"
#include <SDL.h>
#include <SDL_opengl.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    const char *name;
    const char *head_tex;
    const char *ssf_name;
} pc_slot_info;

/* Matches Deception's 8x3 pselect_slots table at 0x003F9210 */
static const pc_slot_info g_normal_slots[24] = {
    { "JADE",         "HEAD_JADE",      "art\\jade.ssf" },
    { "KENSHI",       "HEAD_KENSHI",    "art\\kenshi.ssf" },
    { "SCORPION",     "HEAD_SCORPION",  "art\\scorpion.ssf" },
    { "MILEENA",      "HEAD_MILEENA",   "art\\mileena.ssf" },
    { "BARAKA",       "HEAD_BARAKA",    "art\\baraka.ssf" },
    { "SUB-ZERO",     "HEAD_SUBZERO",   "art\\subzero.ssf" },
    { "SINDEL",       "HEAD_SINDEL",    "art\\sindel.ssf" },
    { "HAVIK",        "HEAD_HAVIK",     "art\\skab.ssf" },
    { "RAIDEN",       "HEAD_RAIDEN",    "art\\raiden.ssf" },
    { "LI MEI",       "HEAD_LIMEI",     "art\\limei.ssf" },
    { "KABAL",        "HEAD_KABAL",     "art\\kabal.ssf" },
    { "ERMAC",        "HEAD_ERMAC",     "art\\ermac.ssf" },
    { "NIGHTWOLF",    "HEAD_NIGHTWOLF", "art\\nightwolf.ssf" },
    { "BO' RAI CHO",  "HEAD_BORAICHO",  "art\\boraicho.ssf" },
    { "NOOB - SMOKE", "HEAD_SMOKENOOB", "art\\noobsmoke.ssf" },
    { "TANYA",        "HEAD_TANYA",     "art\\tanya.ssf" },
    { "SHUJINKO",     "HEAD_SHUJINKO",  "art\\shujinko.ssf" },
    { "HOTARU",       "HEAD_HOTARU",    "art\\hotaru.ssf" },
    { "ASHRAH",       "HEAD_ASHRA",     "art\\ashrah.ssf" },
    { "DAIROU",       "HEAD_DAIROU",    "art\\dairou.ssf" },
    { "KOBRA",        "HEAD_KOBRA",     "art\\kobra.ssf" },
    { "DARRIUS",      "HEAD_DARRIUS",   "art\\cassius.ssf" },
    { "KIRA",         "HEAD_KIRA",      "art\\kira.ssf" },
    { "LIU KANG",     "HEAD_LIUKANG",   "art\\liukang.ssf" },
};

static const pc_slot_info g_legacy_slots[24] = {
    { "JAX (MKDA)",       NULL, "art\\mkda_jax.ssf" },
    { "RAIDEN (MKDA)",    NULL, "art\\mkda_rayden.ssf" },
    { "QUAN CHI",         NULL, "art\\mkda_quanchi.ssf" },
    { "KUNG LAO",         NULL, "art\\mkda_kunglao.ssf" },
    { "JOHNNY CAGE",      NULL, "art\\mkda_cage.ssf" },
    { "SONYA",            NULL, "art\\mkda_sonya.ssf" },
    { "NITARA",           NULL, "art\\mkda_nitara.ssf" },
    { "SHANG TSUNG",      NULL, "art\\mkda_shang.ssf" },
    { "FROST",            NULL, "art\\mkda_frost.ssf" },
    { "KITANA",           NULL, "art\\mkda_kitana.ssf" },
    { "DRAHMIN",          NULL, "art\\mkda_drahmin.ssf" },
    { "MONSTER",          NULL, "art\\freak.ssf" },
    { "ONAGA",            NULL, "art\\dragonking.ssf" },
    { "GHOST LIU KANG",   NULL, "art\\liukang_ghost.ssf" },
    { "YOUNG SHUJINKO",   NULL, "art\\shujinko_13.ssf" },
    { "BLAZE",            NULL, "art\\mkda_blaze.ssf" },
    { "MOKAP",            NULL, "art\\mkda_mokap.ssf" },
    { "KANO",             NULL, "art\\mkda_kano.ssf" },
    { "MAVADO (IMPORT)",  NULL, "art\\mkda_mavado.ssf" },
    { "HSU HAO",          NULL, "art\\mkda_jax.ssf" },
    { "REPTILE (IMPORT)", NULL, "art\\mkda_reptile.ssf" },
    { "CYRAX (IMPORT)",   NULL, "art\\mkda_cyrax.ssf" },
    { "MOLOCH (IMPORT)",  NULL, "art\\mkda_moloch.ssf" },
    { "SHAO KAHN (IMPORT)",NULL,"art\\mkda_shaokahn.ssf" },
};

static pc_texture g_heads[24];
static pc_clump g_preview_clump;
static int g_cursor = 0;
static int g_locked = -1;
static bool g_legacy_mode = false;
static uint32_t g_prev_btn = 0;
static bool g_prev_combo = false;

static void reload_preview_model(void)
{
    rw_clump_free(&g_preview_clump);
    const char *rel = g_legacy_mode ? g_legacy_slots[g_cursor].ssf_name
                                    : g_normal_slots[g_cursor].ssf_name;
    char path[600];
    pc_translate_xbox_path(rel, path, sizeof(path));
    rw_clump_load_ssf(path, &g_preview_clump);
}

void pc_pselect_init(void)
{
    char path[600];
    pc_translate_xbox_path("D:\\art\\pselect.ssf", path, sizeof(path));
    ssf_archive ssf;
    if (!ssf_load(path, &ssf)) return;

    uint32_t sec_sz = 0;
    const uint8_t *sec = ssf_chunk(&ssf, 1, &sec_sz);
    if (sec) {
        for (int i = 0; i < 24; i++) {
            uint32_t tsz = 0;
            const uint8_t *t = sec_find(sec, sec_sz, g_normal_slots[i].head_tex, &tsz);
            if (t) tex_gl_load_midway(t, tsz, true, &g_heads[i]);
        }
    }
    ssf_free(&ssf);
    reload_preview_model();
}

void pc_pselect_shutdown(void)
{
    rw_clump_free(&g_preview_clump);
    for (int i = 0; i < 24; i++) tex_gl_free(&g_heads[i]);
}

void pc_pselect_update(uint32_t b, uint8_t lt, uint8_t rt, bool patched)
{
    uint32_t pressed = (b ^ g_prev_btn) & b;
    g_prev_btn = b;

    bool combo = patched && lt >= 0x40 && rt >= 0x40 && (b & 0x0020);
    if (combo && !g_prev_combo) {
        g_legacy_mode = !g_legacy_mode;
        g_locked = -1;
        reload_preview_model();
        printf("[p_select] Mode -> %s (%s)\n",
               g_legacy_mode ? "LEGACY KOMBATANTS" : "VANILLA",
               g_legacy_mode ? g_legacy_slots[g_cursor].name : g_normal_slots[g_cursor].name);
    }
    g_prev_combo = combo;

    if (g_locked < 0) {
        int col = g_cursor % 8, row = g_cursor / 8;
        if (pressed & 0x0001) row = (row + 2) % 3; /* UP */
        if (pressed & 0x0002) row = (row + 1) % 3; /* DOWN */
        if (pressed & 0x0004) col = (col + 7) % 8; /* LEFT */
        if (pressed & 0x0008) col = (col + 1) % 8; /* RIGHT */
        int nc = row * 8 + col;
        if (nc != g_cursor) {
            g_cursor = nc;
            reload_preview_model();
            printf("[p_select] Highlighted: %s\n",
                   g_legacy_mode ? g_legacy_slots[g_cursor].name : g_normal_slots[g_cursor].name);
        }
        if (pressed & 0x1000) { /* A */
            g_locked = g_cursor;
            printf("[p_select] Locked in: %s\n",
                   g_legacy_mode ? g_legacy_slots[g_locked].name : g_normal_slots[g_locked].name);
        }
    } else if (pressed & 0x2000) { /* B */
        g_locked = -1;
    }
}

void pc_pselect_render(float virt_w, float virt_h)
{
    (void)virt_h;
    /* 3D rotating fighter preview behind/left of the grid */
    float angle = (float)(SDL_GetTicks() % 8000) * 360.0f / 8000.0f;
    rw_clump_render(&g_preview_clump, angle, -1.15f, -0.15f, 0.85f, g_legacy_mode);

    float cell = 52.0f, pad = 5.0f;
    float grid_w = 8 * cell + 7 * pad;
    float start_x = (virt_w - grid_w) * 0.5f + 70.0f;
    float start_y = 140.0f;

    /* Subtle tint in Legacy mode so it's unmistakable */
    if (g_legacy_mode) {
        glDisable(GL_TEXTURE_2D);
        glColor4f(0.28f, 0.04f, 0.04f, 1.0f);
        glBegin(GL_QUADS);
        glVertex2f(start_x - 16, start_y - 24);
        glVertex2f(start_x + grid_w + 16, start_y - 24);
        glVertex2f(start_x + grid_w + 16, start_y + 3 * (cell + pad) + 16);
        glVertex2f(start_x - 16, start_y + 3 * (cell + pad) + 16);
        glEnd();
    }

    for (int i = 0; i < 24; i++) {
        float x = start_x + (i % 8) * (cell + pad);
        float y = start_y + (i / 8) * (cell + pad);
        if (g_heads[i].gl_tex) {
            tex_gl_draw_quad(&g_heads[i], x, y, cell, cell);
        }
        if (i == g_cursor || i == g_locked) {
            glDisable(GL_TEXTURE_2D);
            glLineWidth(i == g_locked ? 4.0f : 2.5f);
            glColor4f(i == g_locked ? 1.0f : 0.2f, i == g_locked ? 0.85f : 1.0f, 0.2f, 1.0f);
            glBegin(GL_LINE_LOOP);
            glVertex2f(x - 2, y - 2); glVertex2f(x + cell + 2, y - 2);
            glVertex2f(x + cell + 2, y + cell + 2); glVertex2f(x - 2, y + cell + 2);
            glEnd();
        }
    }
}
