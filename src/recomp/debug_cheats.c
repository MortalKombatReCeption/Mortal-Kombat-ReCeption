/*
 * debug_cheats.c — cheats and debug commands for MK: Deception recomp.
 *
 * Cheats (settings in GAME OPTIONS > CHEATS, menu + saving in cheatmenu.inc.c; Dec 23 2026 the old controller chords
 * and D-pad sequences were removed):
 *   1. UNLOCK EVERYTHING (on / off): every fighter, costume, arena, mode and Krypt / Kontent item for this session;
 *      nothing is written into a profile, so off goes back to what was earned.
 *   2. AUTOMATIC FATALITIES (on / off): when a human player wins and FINISH HIM / HER begins, the winner does
 *      fatality 1 or 2 from any range (hold LT / Q for fatality 1, RT / E for fatality 2, else they alternate).
 *   Keyboard F1 / F2 toggle them for this session only (quick test keys; the headless harness presses F1).
 *
 * Feedback for F1 / F2: the MK gong ("permanent" sfx_idx=10) and a top-left box drawn with the game's own font.
 */

#include "debug_cheats.h"

#if MKD_ENABLE_DEBUG_CHEATS

typedef int      i32;
typedef uint8_t  u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;

/* Freestanding libc imports (matching recomp_host.c) */
int printf(const char *fmt, ...);
int fflush(void *stream);
void *memset(void *s, int c, unsigned int n);

/* Xbox pad digital bitmasks in bridge->pad_buttons[port] */
#define PAD_DPAD_UP     0x0001u
#define PAD_DPAD_DOWN   0x0002u
#define PAD_DPAD_LEFT   0x0004u
#define PAD_DPAD_RIGHT  0x0008u
#define PAD_BACK        0x0020u
#define PAD_LTHUMB      0x0040u
#define PAD_RTHUMB      0x0080u
#define PAD_DBG_F1      0x00010000u /* PC keyboard F1: Unlock Everything */
#define PAD_DBG_F2      0x00020000u /* PC keyboard F2: Toggle Auto-Fatalities */

/* Normalized internal bitmasks combining digital + analog shoulder buttons */
#define BTN_UP          0x0001u
#define BTN_DOWN        0x0002u
#define BTN_LEFT        0x0004u
#define BTN_RIGHT       0x0008u
#define BTN_BACK        0x0020u
#define BTN_L3          0x0040u
#define BTN_R3          0x0080u
#define BTN_RB_BLACK    0x0100u /* pad_analog[port][4] */
#define BTN_LB_WHITE    0x0200u /* pad_analog[port][5] */
#define BTN_LT          0x0400u /* pad_analog[port][6] */
#define BTN_RT          0x0800u /* pad_analog[port][7] */
#define BTN_DBG_F1      0x1000u
#define BTN_DBG_F2      0x2000u

/* Exact XBE bitmask widths verified from 0x001729C0 & 0x00170630 */
#define MKD_CHAR_ALL_MASK    0x000001FFFFFFFFFFULL /* 41 character slots (0..40) */
#define MKD_STAGE_ALL_MASK   0x00000007FFFFFFFFULL /* 35 stage slots (0..34) */
#define MKD_STAGE_ALL_U32    0xFFFFFFFFu
#define MKD_EXTRAS_ALL_U32   0x001FFFFFu           /* Modes / jukebox / extras (types 5 & 6) */
#define MKD_KOFFIN_BYTES     75u                   /* 600 bits (0x258) = 400 Krypt + 200 Konquest Kontent */

/* XBE Fatality coroutine entry points (verified from 0x0010E100 & 0x00147C10..0x00147D0F) */
#define MKD_FN_FATALITY_1    0x00147C10u
#define MKD_FN_FATALITY_2    0x00147CB0u
#define MKD_FN_FIGHTER_IDLE  0x0006FE00u
#define MKD_FN_GET_TASK      0x00011C40u
#define MKD_FN_SET_TASK_FN   0x0013BB40u
#define MKD_STATE_DIZZY      0x00004203u
#define MKD_CHAR_NOOB_SMOKE  0x0000001Bu

/* Top-left toast notification state (195 frames = 3.25s at 60 FPS) */
#define TOAST_DURATION_FRAMES 195u
static char s_toast_text[96];
static u32  s_toast_timer = 0u;
static u32  s_toast_accent = 0xFFD8B050u; /* Gold accent for ACTIVATED, silver-red for DISABLED */

static int s_auto_fatality_enabled = 0;
static u32 s_auto_fatality_alt     = 0;
static u32 s_finish_him_frames     = 0;
static int s_finish_him_fired      = 0;

static void show_cheat_toast(const char *msg, int is_disable)
{
    int i = 0;
    while (msg[i] && i < (int)sizeof(s_toast_text) - 1) {
        s_toast_text[i] = msg[i];
        i++;
    }
    s_toast_text[i] = '\0';
    s_toast_timer = TOAST_DURATION_FRAMES;
    s_toast_accent = is_disable ? 0xFFC05848u : 0xFFD8B050u;
}

void mkd_cheat_toast(const char *msg, int is_disable) { show_cheat_toast(msg, is_disable); }   /* freecam.inc.c */

static void play_cheat_confirm_sfx(MkdBridge *bridge, float pitch)
{
    static u32 s_cheat_voice = 0x7F000001u;
    if (!bridge) return;
    u32 w = bridge->sfx_write;
    if (w - bridge->sfx_read >= MKD_SFX_RING_SIZE) return;

    MkdSfxCmd cmd;
    memset(&cmd, 0, sizeof(cmd));
    cmd.cmd = MKD_SFX_CMD_PLAY;
    cmd.voice_id = s_cheat_voice++;
    /* "permanent" bank sfx_idx=10 is the iconic MK UI confirmation gong */
    const char *bname = "permanent";
    for (int i = 0; bname[i] && i < 31; i++) cmd.bank[i] = bname[i];
    cmd.sfx_idx = 10u;
    cmd.vol = 1.0f;
    cmd.pan = 0.0f;
    cmd.pitch = pitch;
    cmd.category = 0u;

    u32 slot = w & (MKD_SFX_RING_SIZE - 1u);
    bridge->sfx_ring[slot] = cmd;
    __asm__ volatile("" ::: "memory");
    bridge->sfx_write = w + 1u;
}

static void push_rect_quad(MkdVert2D *dst, float x0, float y0, float x1, float y1, u32 color)
{
    dst[0].x = x0; dst[0].y = y0; dst[0].z = 0.0f; dst[0].rhw = 1.0f; dst[0].color = color; dst[0].u = 0.0f; dst[0].v = 0.0f;
    dst[1].x = x1; dst[1].y = y0; dst[1].z = 0.0f; dst[1].rhw = 1.0f; dst[1].color = color; dst[1].u = 1.0f; dst[1].v = 0.0f;
    dst[2].x = x1; dst[2].y = y1; dst[2].z = 0.0f; dst[2].rhw = 1.0f; dst[2].color = color; dst[2].u = 1.0f; dst[2].v = 1.0f;
    dst[3].x = x0; dst[3].y = y1; dst[3].z = 0.0f; dst[3].rhw = 1.0f; dst[3].color = color; dst[3].u = 0.0f; dst[3].v = 1.0f;
}

static void push_uv_quad(MkdVert2D *dst, float x0, float y0, float x1, float y1,
                         float u0, float v0, float u1, float v1, u32 color)
{
    dst[0].x = x0; dst[0].y = y0; dst[0].z = 0.0f; dst[0].rhw = 1.0f; dst[0].color = color; dst[0].u = u0; dst[0].v = v0;
    dst[1].x = x1; dst[1].y = y0; dst[1].z = 0.0f; dst[1].rhw = 1.0f; dst[1].color = color; dst[1].u = u1; dst[1].v = v0;
    dst[2].x = x1; dst[2].y = y1; dst[2].z = 0.0f; dst[2].rhw = 1.0f; dst[2].color = color; dst[2].u = u1; dst[2].v = v1;
    dst[3].x = x0; dst[3].y = y1; dst[3].z = 0.0f; dst[3].rhw = 1.0f; dst[3].color = color; dst[3].u = u0; dst[3].v = v1;
}

static u32 scale_alpha(u32 argb, float a_scale)
{
    u32 base_a = (argb >> 24) & 0xFFu;
    u32 na = (u32)((float)base_a * a_scale + 0.5f);
    if (na > 255u) na = 255u;
    return (argb & 0x00FFFFFFu) | (na << 24);
}

/*
 * Resolve an in-game MK: Deception bitmap font from the master font table
 * at 0x003EA0C8 + font_id * 0x18 (permanent fonts 0..9 live in permanent.ssf).
 * Prefers font_id = 2 (DANTONSILVER20 — chiseled silver MK menu letters).
 */
static int s_font_first = -1;           /* mkd_ui_text_font: try this font id first */
static int resolve_mkd_font(u32 *out_rw_tex, u32 *out_metrics)
{
    int k_pref_fonts[] = { 2, 6, 8, 0, 1, 3, 5, 7, 9, 2 };
    if (s_font_first >= 0 && s_font_first < 16) k_pref_fonts[0] = s_font_first;
    if (*(u32 *)0x0007EBF0u != 0x83EC8B55u) return 0;

    /* First prefer any font already resolved by the game itself! */
    for (unsigned int i = 0; i < sizeof(k_pref_fonts) / sizeof(k_pref_fonts[0]); i++) {
        int fid = k_pref_fonts[i];
        u32 desc = 0x003EA0C8u + (u32)fid * 0x18u;
        u32 rw_tex  = *(u32 *)(desc + 0x10u);
        u32 metrics = *(u32 *)(desc + 0x14u);
        if (rw_tex >= 0x00010000u && metrics >= 0x00010000u) {
            *out_rw_tex  = rw_tex;
            *out_metrics = metrics;
            return 1;
        }
    }
    for (unsigned int i = 0; i < sizeof(k_pref_fonts) / sizeof(k_pref_fonts[0]); i++) {
        int fid = k_pref_fonts[i];
        u32 desc = 0x003EA0C8u + (u32)fid * 0x18u;
        u32 arc_id  = *(u32 *)(desc + 0x04u);
        u32 tex_sub = *(u32 *)(desc + 0x08u) >> 16;
        /* the font's archive slot is not loaded on every screen (right after the title movies it
         * is not: looking it up there crashed in 0x1B28F6 when F1 / the unlock chord was pressed) */
        if (!((u32 (*)(u32))0x001B29B0u)(arc_id >> 16) || !((u32 (*)(u32))0x001B2900u)(arc_id)) continue;
        u32 sec_ptr = ((u32 (*)(u32, u32))0x000235D0u)(arc_id, tex_sub);
        if (sec_ptr >= 0x00010000u) {
            ((u32 (*)(int))0x0007EBF0u)(fid);
            u32 rw_tex  = *(u32 *)(desc + 0x10u);
            u32 metrics = *(u32 *)(desc + 0x14u);
            if (rw_tex >= 0x00010000u && metrics >= 0x00010000u) {
                *out_rw_tex  = rw_tex;
                *out_metrics = metrics;
                return 1;
            }
        }
    }
    return 0;
}

static const float *lookup_glyph(u32 metrics, u8 ch)
{
    if (ch < 33u || ch > 126u) return 0;
    const float *g = (const float *)(metrics + 0x58u + (u32)(ch - 33u) * 36u);
    if (g[0] > 0.0f && g[1] > 0.0f) return g;
    /* Fallback case-mapping for uppercase-only MK display fonts */
    if (ch >= 'a' && ch <= 'z') {
        g = (const float *)(metrics + 0x58u + (u32)(ch - 32u - 33u) * 36u);
        if (g[0] > 0.0f && g[1] > 0.0f) return g;
    } else if (ch >= 'A' && ch <= 'Z') {
        g = (const float *)(metrics + 0x58u + (u32)(ch + 32u - 33u) * 36u);
        if (g[0] > 0.0f && g[1] > 0.0f) return g;
    }
    return 0;
}

/*
 * Renders the top-left cheat toast box + MK bitmap font text into MkdBridge.
 * Glyph metrics layout verified from XBE 0x0024F613..0x0024F6A8 & 0x002535B0:
 *   metrics + 0x24: float line_height
 *   metrics + 0x28: float letter_spacing
 *   metrics + 0x30: float space_width
 *   glyph[0..8]:    width, height, bearing_x, bearing_y, u0, u1, v0, v1, advance_x
 */
static void render_cheat_toast(MkdBridge *bridge)
{
    if (!bridge || s_toast_timer == 0u || !s_toast_text[0]) return;

    u32 rw_tex = 0, metrics = 0;
    if (!resolve_mkd_font(&rw_tex, &metrics)) {
        /* Keep timer waiting until permanent font archive finishes loading */
        return;
    }

    u32 elapsed = TOAST_DURATION_FRAMES - s_toast_timer;
    float alpha = 1.0f;
    if (elapsed < 10u) {
        alpha = (float)(elapsed + 1u) / 10.0f;
    } else if (s_toast_timer < 30u) {
        alpha = (float)s_toast_timer / 30.0f;
    }
    s_toast_timer--;

    float letter_spacing = *(const float *)(metrics + 0x28u);
    float space_width    = *(const float *)(metrics + 0x30u);
    if (space_width <= 1.0f) space_width = 7.0f;

    /* Pass 1: Measure exact unscaled glyph bounds so box sizing & centering are exact */
    float pen_x = 0.0f;
    float min_x = 0.0f, max_x = 0.0f;
    float min_y = 9999.0f, max_y = -9999.0f;
    int glyph_cnt = 0;

    for (int i = 0; s_toast_text[i]; i++) {
        u8 ch = (u8)s_toast_text[i];
        if (ch == ' ') {
            pen_x += space_width + letter_spacing;
            continue;
        }
        const float *g = lookup_glyph(metrics, ch);
        if (!g) continue;
        float x0 = pen_x - g[2];
        float y0 = -g[3];
        float x1 = x0 + g[0];
        float y1 = y0 + g[1];
        if (glyph_cnt == 0 || x0 < min_x) min_x = x0;
        if (glyph_cnt == 0 || x1 > max_x) max_x = x1;
        if (y0 < min_y) min_y = y0;
        if (y1 > max_y) max_y = y1;
        pen_x += g[8] + letter_spacing;
        glyph_cnt++;
    }
    if (glyph_cnt == 0 || max_y <= min_y) return;

    float raw_h = max_y - min_y;
    float scale = 15.0f / raw_h; /* Crisp ~15px cap-height in 640x480 virtual space */
    if (scale > 0.90f) scale = 0.90f;
    if (scale < 0.55f) scale = 0.55f;

    float text_w = (max_x - min_x) * scale;
    float text_h = raw_h * scale;
    float pad_x  = 11.0f;
    float pad_y  = 7.0f;

    float box_x0 = 14.0f;
    float box_y0 = 12.0f;
    float box_x1 = box_x0 + text_w + pad_x * 2.0f;
    float box_y1 = box_y0 + text_h + pad_y * 2.0f;

    /* Emit 4 untextured quads for the MK-styled bordered box:
     *   0: Drop shadow, 1: Gold/accent outer frame, 2: Dark obsidian fill, 3: Left accent bar */
    static MkdVert2D box_verts[4 * 4];
    push_rect_quad(&box_verts[0],  box_x0 + 2.0f, box_y0 + 2.0f, box_x1 + 2.5f, box_y1 + 2.5f,
                   scale_alpha(0x90000000u, alpha));
    push_rect_quad(&box_verts[4],  box_x0 - 1.5f, box_y0 - 1.5f, box_x1 + 1.5f, box_y1 + 1.5f,
                   scale_alpha(s_toast_accent, alpha));
    push_rect_quad(&box_verts[8],  box_x0,        box_y0,        box_x1,        box_y1,
                   scale_alpha(0xE0101016u, alpha));
    push_rect_quad(&box_verts[12], box_x0,        box_y0,        box_x0 + 3.0f, box_y1,
                   scale_alpha(s_toast_accent, alpha));
    mkd_host_emit_overlay_quads(0u, box_verts, 16u);

    /* Pass 2: Emit drop-shadow + foreground glyph quads using the in-game font atlas */
    static MkdVert2D glyph_verts[96 * 2 * 4];
    u32 v_used = 0u;
    float base_x = box_x0 + pad_x - min_x * scale;
    float base_y = box_y0 + pad_y - min_y * scale;
    u32 shadow_col = scale_alpha(0xE8000000u, alpha);
    u32 text_col   = scale_alpha(0xFFF6EFE0u, alpha);

    pen_x = 0.0f;
    for (int i = 0; s_toast_text[i] && v_used + 8u <= (u32)(sizeof(glyph_verts) / sizeof(glyph_verts[0])); i++) {
        u8 ch = (u8)s_toast_text[i];
        if (ch == ' ') {
            pen_x += space_width + letter_spacing;
            continue;
        }
        const float *g = lookup_glyph(metrics, ch);
        if (!g) continue;

        float x0 = base_x + (pen_x - g[2]) * scale;
        float y0 = base_y + (-g[3]) * scale;
        float x1 = x0 + g[0] * scale;
        float y1 = y0 + g[1] * scale;
        float u0 = g[4], u1 = g[5], v0 = g[6], v1 = g[7];

        push_uv_quad(&glyph_verts[v_used],      x0 + 1.2f, y0 + 1.2f, x1 + 1.2f, y1 + 1.2f, u0, v0, u1, v1, shadow_col);
        push_uv_quad(&glyph_verts[v_used + 4u], x0,        y0,        x1,        y1,        u0, v0, u1, v1, text_col);
        v_used += 8u;
        pen_x += g[8] + letter_spacing;
    }

    if (v_used > 0u) {
        mkd_host_emit_overlay_quads(rw_tex, glyph_verts, v_used);
    }
}

/* Text and boxes for host-drawn screens (kreate.inc.c), 640x480 space. h = height of a capital letter.
 * Returns the width; align 0 left, 1 centre, 2 right; col 0 = only measure. */
void mkd_ui_rect(float x0, float y0, float x1, float y1, u32 col)
{
    MkdVert2D v[4];
    push_rect_quad(v, x0, y0, x1, y1, col);
    mkd_host_emit_overlay_quads(0u, v, 4u);
}
float mkd_ui_text(float x, float y, float h, u32 col, const char *s, int align)
{
    static MkdVert2D vb[96 * 2 * 4];
    u32 tex = 0, metrics = 0, n = 0;
    if (!resolve_mkd_font(&tex, &metrics)) return 0.0f;
    const float *cap = lookup_glyph(metrics, 'E');
    float k = h / (cap && cap[1] > 1.0f ? cap[1] : 20.0f), pen = 0.0f, sp = *(const float *)(metrics + 0x28u), space = *(const float *)(metrics + 0x30u);
    float base = cap ? cap[3] : 20.0f;
    if (space <= 1.0f) space = 7.0f;
    for (int pass = 0; pass < 2; pass++) {
        if (pass) {
            if (!col) break;
            x -= align == 1 ? pen * k * 0.5f : align == 2 ? pen * k : 0.0f;
        }
        float w = pen;
        pen = 0.0f;
        for (const char *c = s; *c; c++) {
            const float *g = *c == ' ' ? 0 : lookup_glyph(metrics, (u8)*c);
            if (!g) {
                if (*c == '+') {                          /* not in the font: two bars */
                    float m = y + h * 0.5f, x0 = x + (pen + 2.0f) * k;
                    if (pass) { mkd_ui_rect(x0, m - h * 0.08f, x0 + h * 0.8f, m + h * 0.08f, col); mkd_ui_rect(x0 + h * 0.32f, m - h * 0.4f, x0 + h * 0.48f, m + h * 0.4f, col); }
                    pen += h * 0.8f / k + 4.0f;
                } else pen += space + sp;
                continue;
            }
            if (pass && n + 8u <= sizeof vb / sizeof vb[0]) {
                float x0 = x + (pen - g[2]) * k, y0 = y + (base - g[3]) * k, x1 = x0 + g[0] * k, y1 = y0 + g[1] * k;
                push_uv_quad(&vb[n], x0 + 1.0f, y0 + 1.0f, x1 + 1.0f, y1 + 1.0f, g[4], g[6], g[5], g[7], (col & 0xFF000000u));
                push_uv_quad(&vb[n + 4u], x0, y0, x1, y1, g[4], g[6], g[5], g[7], col);
                n += 8u;
            }
            pen += g[8] + sp;
        }
        if (pass) pen = w;
    }
    if (n) mkd_host_emit_overlay_quads(tex, vb, n);
    return pen * k;
}

/* the same with a font of the master table 0x3EA0C8 (3 DANTONSILVER24, 9 MINIONCOND_18 = the pause menu's...);
 * falls back to the usual fonts while that one is not loaded */
float mkd_ui_text_font(int font, float x, float y, float h, u32 col, const char *s, int align)
{
    s_font_first = font;
    float w = mkd_ui_text(x, y, h, col, s, align);
    s_font_first = -1;
    return w;
}

/* ---- UNLOCK EVERYTHING as an on / off setting (GAME OPTIONS > CHEATS, cheatmenu.inc.c).
 * On: the default unlock masks in .data get every bit, the game rebuilds its session masks from them and the
 * signed-in profiles (FUN_001726E0), and the Krypt / Kontent bit test answers yes (cheatmenu.inc.c). Nothing is written
 * into a profile, so Off puts the saved defaults back, rebuilds the session masks and everything is as earned. */
static int s_unlock_on = 0, s_unlock_snap = 0;
static u64 s_def[5];
static const u32 k_def_at[5] = { 0x003F8FF0u, 0x003F8FF8u, 0x00471B28u, 0x003E4AF0u, 0x003E4AF8u };
static const u64 k_def_all[5] = { MKD_CHAR_ALL_MASK, MKD_CHAR_ALL_MASK, MKD_CHAR_ALL_MASK, MKD_STAGE_ALL_MASK, MKD_STAGE_ALL_MASK };

static int session_all(void)
{
    return (*(u64 *)0x00601E60u & MKD_CHAR_ALL_MASK) == MKD_CHAR_ALL_MASK && (*(u32 *)0x00601E78u & MKD_EXTRAS_ALL_U32) == MKD_EXTRAS_ALL_U32;
}
static void session_or_all(void)
{
    *(u64 *)0x00601E60u |= MKD_CHAR_ALL_MASK;
    *(u64 *)0x00601E68u |= MKD_CHAR_ALL_MASK;
    *(u64 *)0x00601E70u |= MKD_STAGE_ALL_MASK;
    *(u32 *)0x00601E78u |= MKD_EXTRAS_ALL_U32;
    *(u64 *)0x00601E80u |= MKD_CHAR_ALL_MASK;
    *(u64 *)0x00601E88u |= MKD_CHAR_ALL_MASK;
    *(u64 *)0x00601E90u |= MKD_CHAR_ALL_MASK;
    *(u64 *)0x00601E98u |= MKD_STAGE_ALL_MASK;
}

int mkd_cheat_unlock_on(void) { return s_unlock_on; }
int mkd_cheat_auto_fatality_on(void) { return s_auto_fatality_enabled; }

void mkd_cheat_set_unlock(MkdBridge *bridge, int on, int loud)
{
    if (*(u32 *)0x001726E0u != 0x83EC8B55u) return;
    on = !!on;
    if (on == s_unlock_on) return;
    if (!s_unlock_snap) {                       /* the defaults as the game, roster mods and Unlock NPCs made them */
        for (int i = 0; i < 5; i++) s_def[i] = *(u64 *)k_def_at[i];
        s_unlock_snap = 1;
    }
    s_unlock_on = on;
    for (int i = 0; i < 5; i++) *(u64 *)k_def_at[i] = on ? (s_def[i] | k_def_all[i]) : s_def[i];
    ((void (*)(void))0x001726E0u)();            /* session masks from the defaults + signed-in profiles; refreshes the select screen */
    if (on) session_or_all();
    if (loud) {
        play_cheat_confirm_sfx(bridge, on ? 1.0f : 0.75f);
        show_cheat_toast(on ? "UNLOCK EVERYTHING ON" : "UNLOCK EVERYTHING OFF", !on);
    }
    printf("[cheats] UNLOCK EVERYTHING %s\n", on ? "on (every fighter, costume, arena, mode and Krypt item, this session only)" : "off");
    fflush(0);
}

void mkd_cheat_set_auto_fatality(MkdBridge *bridge, int on, int loud)
{
    on = !!on;
    if (on == s_auto_fatality_enabled) return;
    s_auto_fatality_enabled = on;
    s_finish_him_frames = 0;
    s_finish_him_fired = 0;
    if (loud) {
        play_cheat_confirm_sfx(bridge, on ? 1.0f : 0.75f);
        show_cheat_toast(on ? "AUTOMATIC FATALITIES ON" : "AUTOMATIC FATALITIES OFF", !on);
    }
    printf("[cheats] AUTOMATIC FATALITIES %s\n", on ? "on (hold LT / Q for fatality 1, RT / E for fatality 2, else they alternate)" : "off");
    fflush(0);
}

static void tick_auto_fatality(const MkdBridge *bridge)
{
    if (!s_auto_fatality_enabled) return;
    if (*(u32 *)0x0010E100u != 0x83EC8B55u) return;

    u32 finish_window = *(u32 *)0x00620314u;
    u32 already_done  = *(u32 *)0x00620310u;
    if (finish_window == 0u) {
        s_finish_him_frames = 0;
        s_finish_him_fired = 0;
        return;
    }
    if (s_finish_him_fired || already_done != 0u) return;

    u32 match_winner = *(u32 *)0x00620320u; /* 1 = P1 won, 2 = P2 won */
    u32 winner_obj = 0, loser_obj = 0, winner_slot_arg = 0;
    i32 winner_pad = -1;

    if (match_winner == 1u) {
        winner_pad      = *(i32 *)0x00620FC4u;
        winner_obj      = *(u32 *)0x0062101Cu;
        winner_slot_arg = *(u32 *)0x00621020u;
        loser_obj       = *(u32 *)0x00621088u;
    } else if (match_winner == 2u) {
        winner_pad      = *(i32 *)0x00621030u;
        winner_obj      = *(u32 *)0x00621088u;
        winner_slot_arg = *(u32 *)0x0062108Cu;
        loser_obj       = *(u32 *)0x0062101Cu;
    } else {
        return;
    }

    if (winner_pad < 0 || winner_pad >= 4) return;
    if (winner_obj < 0x00010000u || loser_obj < 0x00010000u) return;
    if (*(u32 *)(loser_obj + 0x214u) != MKD_STATE_DIZZY) return;

    u32 winner_task = ((u32 (*)(u32))MKD_FN_GET_TASK)(winner_slot_arg);
    if (winner_task < 0x00010000u) return;

    s_finish_him_frames++;
    u32 cur_task_fn = *(u32 *)(winner_task + 0x30u);
    {   /* MKD_AUTOFAT_FAST=1 (test aid): fire after 14 frames, before a CPU loser can do its
         * Hara-Kiri. Not sooner: the finisher's anims are loaded over the fighters' style anims, and a loser
         * still blending out of one crashes in 0xFE7D9 (seen at 5 frames). */
        extern char *getenv(const char *);
        static int fast = -1;
        if (fast < 0) fast = getenv("MKD_AUTOFAT_FAST") ? 1 : 0;
        if (fast) { if (s_finish_him_frames < 14u) return; }
        else {
            if (s_finish_him_frames < 45u) return;
            if (cur_task_fn != MKD_FN_FIGHTER_IDLE && s_finish_him_frames < 90u) return;
        }
    }

    u32 char_info = *(u32 *)(winner_obj + 0x6C0u);
    if (char_info < 0x00010000u) { s_finish_him_fired = 1; return; }
    u32 fat_tbl = *(u32 *)(char_info + 0x84u);
    if (fat_tbl < 0x00010000u)   { s_finish_him_fired = 1; return; }

    int has_fat1 = (*(u32 *)(fat_tbl + 0x00u) != 0u);
    int has_fat2 = (*(u32 *)(fat_tbl + 0x18u) != 0u);
    if (!has_fat1 && !has_fat2)  { s_finish_him_fired = 1; return; }

    int use_fat2 = 0;
    u32 char_id = *(u32 *)(winner_obj + 0x1ACu);
    if (char_id == MKD_CHAR_NOOB_SMOKE) {
        use_fat2 = (*(u32 *)(winner_obj + 0x704u) != 0u);
    } else if (has_fat1 && has_fat2) {
        u8 lt = bridge->pad_analog[winner_pad][6];
        u8 rt = bridge->pad_analog[winner_pad][7];
        if (lt >= 0x40u && rt < 0x40u) {
            use_fat2 = 0;
        } else if (rt >= 0x40u && lt < 0x40u) {
            use_fat2 = 1;
        } else {
            use_fat2 = (int)(s_auto_fatality_alt & 1u);
            s_auto_fatality_alt ^= 1u;
        }
        {   /* MKD_AUTOFAT_WHICH=1|2 (test aid): always that fatality */
            extern char *getenv(const char *);
            const char *w = getenv("MKD_AUTOFAT_WHICH");
            if (w && (w[0] == '1' || w[0] == '2')) use_fat2 = (w[0] == '2');
        }
    } else {
        use_fat2 = has_fat2 ? 1 : 0;
    }

    u32 target_fn = use_fat2 ? MKD_FN_FATALITY_2 : MKD_FN_FATALITY_1;
    ((void (*)(u32, u32))MKD_FN_SET_TASK_FN)(winner_task, target_fn);
    s_finish_him_fired = 1;
    printf("[cheats] Auto-Fatality triggered (P%u -> Fatality %d)!\n",
           match_winner, use_fat2 ? 2 : 1);
    fflush(0);
}

static u32 read_port_mask(const MkdBridge *bridge, int port)
{
    u32 raw = bridge->pad_buttons[port];
    u32 m = 0;
    if (raw & PAD_DPAD_UP)    m |= BTN_UP;
    if (raw & PAD_DPAD_DOWN)  m |= BTN_DOWN;
    if (raw & PAD_DPAD_LEFT)  m |= BTN_LEFT;
    if (raw & PAD_DPAD_RIGHT) m |= BTN_RIGHT;
    if (raw & PAD_BACK)       m |= BTN_BACK;
    if (raw & PAD_LTHUMB)     m |= BTN_L3;
    if (raw & PAD_RTHUMB)     m |= BTN_R3;
    if (raw & PAD_DBG_F1)     m |= BTN_DBG_F1;
    if (raw & PAD_DBG_F2)     m |= BTN_DBG_F2;
    if (bridge->pad_analog[port][4] >= 0x40u) m |= BTN_RB_BLACK;
    if (bridge->pad_analog[port][5] >= 0x40u) m |= BTN_LB_WHITE;
    if (bridge->pad_analog[port][6] >= 0x40u) m |= BTN_LT;
    if (bridge->pad_analog[port][7] >= 0x40u) m |= BTN_RT;
    return m;
}

void mkd_debug_cheats_tick(MkdBridge *bridge)
{
    static u32 s_prev_mask[4] = {0, 0, 0, 0};

    if (!bridge) return;

    {   /* MKD_TEST_SOUND=<id> (test aid): play that sound id once, 400 frames after boot, through the
         * game's play function 0x1B6FB0 (= shim_play_sfx); e.g. 0x7005 = mod sound da_names/5 */
        extern char *getenv(const char *);
        static int sid = -2, t;
        if (sid == -2) { const char *e = getenv("MKD_TEST_SOUND"); sid = -1;
            if (e) { sid = 0; int hex = e[0] == '0' && (e[1] | 32) == 'x'; if (hex) e += 2;
                for (; *e; e++) { int c = *e | 32, v = c >= 'a' ? c - 'a' + 10 : c - '0'; if (v < 0 || v > (hex ? 15 : 9)) break; sid = sid * (hex ? 16 : 10) + v; } } }
        if (sid >= 0 && ++t == 400) {
            printf("[sound] MKD_TEST_SOUND 0x%x -> voice %x\n", sid, ((u32 (*)(int, float))0x001B6FB0u)(sid, 1.0f));
        }
    }
    {   /* MKD_DBG_BONES=<frame_seq> (test aid): dump P1's skeleton bone objects (slots 0-2, 9, 12-18) as
         * words/floats, to compare how the game stores a fighter's bones with another fighter's */
        extern char *getenv(const char *);
        static int at = -2;
        if (at == -2) { const char *e = getenv("MKD_DBG_BONES"); at = -1; if (e) { at = 0; while (*e >= '0' && *e <= '9') at = at * 10 + (*e++ - '0'); } }
        u32 f = *(volatile u32 *)0x0062101Cu;
        if (at >= 0 && bridge->frame_seq == (u32)at && f && (f = *(u32 *)(f + 0x30)) && *(u32 *)f == 0x3F5ED8u) {
            static const int sl[] = { 0, 1, 2, 9, 12, 13, 14, 15, 16, 17, 18 };
            u32 bones = *(u32 *)(f + 0x48);
            printf("[bones] skel %x bones %x count %u root %u\n", f, bones, *(u32 *)(f + 0x4C), *(u32 *)(f + 0x50));
            for (int k = 0; k < (int)(sizeof sl / sizeof sl[0]); k++) {
                u32 b = *(u32 *)(bones + sl[k] * 4);
                if (!b) continue;
                printf("[bones] slot %d @%x:", sl[k], b);
                for (u32 o = 0; o < 0x110; o += 4) {
                    u32 w = *(u32 *)(b + o); float v = *(float *)(b + o);
                    if (w > 0x00010000u && w < 0x10000000u) printf(" %x:p%x", o, w);
                    else if (v > -1000.f && v < 1000.f && (v > 1e-4f || v < -1e-4f)) printf(" %x:%.4f", o, v);
                    else if (w) printf(" %x:w%x", o, w);
                }
                printf("\n");
            }
            fflush(0);
        }
    }
    {   /* MKD_TEST_VOICE=<idx>[,<idx>...] (test aid): 300 frames after P1's fighter object appears, make
         * P1 say Deception voice <idx> through the game's voice call 0x1B6EB0 (roster fighters: the
         * hook rs_plyr_snd_req), one index every 60 frames; e.g. 70 = the Sky Temple fall scream */
        extern char *getenv(const char *);
        static int list[16], n = -1, k, t;
        if (n < 0) { const char *e = getenv("MKD_TEST_VOICE"); n = 0;
            for (; e && *e && n < 16; ) { int v = 0; while (*e >= '0' && *e <= '9') v = v * 10 + *e++ - '0'; list[n++] = v; if (*e) e++; } }
        u32 p1 = *(volatile u32 *)0x0062101Cu;
        if (n && k < n && p1 && ++t >= 300 && (t - 300) % 60 == 0) {
            printf("[sound] MKD_TEST_VOICE P1 voice %d -> %x\n", list[k], ((u32 (*)(u32, int))0x001B6EB0u)(p1, list[k]));
            k++;
        }
    }
    {   /* MKD_DBG_FPOS=<n> (test aid): while a finisher runs (0x620310 != 0), every n frames print
         * both fighters' root/pelvis/head bone positions in mm (bone word 12..14 = matrix pos). */
        extern char *getenv(const char *);
        static int every = -2, cnt = 0;
        if (every == -2) { const char *e = getenv("MKD_DBG_FPOS"); every = e ? (e[0] - '0') * 1 : -1; if (every == 0) every = 1; }
        if (every > 0 && (++cnt % every) == 0 && (*(volatile u32 *)0x00620310u || *(volatile u32 *)0x00620314u || getenv("MKD_DBG_FPOS_ALL"))) {
            for (int pl = 0; pl < 2; pl++) {
                u32 f = *(volatile u32 *)(pl ? 0x00621088u : 0x0062101Cu);
                if (!f) { printf("[fpos] P%d none\n", pl + 1); continue; }
                f = *(u32 *)(f + 0x30);             /* player struct -> skeleton object (vtable 0x3F5ED8) */
                if (!f || *(u32 *)f != 0x3F5ED8u) continue;
                u32 bones = *(u32 *)(f + 0x48), root = *(u32 *)(f + 0x50);
                if (!bones || root > 200) { printf("[fpos] P%d f=%x bones=%x root=%u\n", pl + 1, f, bones, root); continue; }
                {   /* MKD_DBG_FOBJ=1: skeleton object floats +0x54..+0x130 (looking for the ground offset) */
                    static int fo = -1; if (fo < 0) fo = getenv("MKD_DBG_FOBJ") ? 1 : 0;
                    if (fo && pl == 0 && (cnt % (every * 8)) == 0) {
                        printf("[fobj] t%d", cnt);
                        for (u32 o = 0x54; o < 0x130; o += 4) { float v = *(float *)(f + o); int iv = (int)(v * 1000);
                            if (v > -100.f && v < 100.f && (iv > 2 || iv < -2)) printf(" %x:%d", o, iv); }
                        printf("\n");
                    }
                }
                {   /* MKD_DBG_WATCH=<n>: watch writes to P1's object position +0xA0..+0xAC, armed n frames
                     * (counted in fpos ticks x MKD_DBG_FPOS) after a finisher begins */
                    extern void mkd_watch_arm(u32 lo, u32 hi);
                    static int dly = -2, armed, since;
                    if (dly == -2) { const char *e = getenv("MKD_DBG_WATCH"); dly = -1; if (e) { dly = 0; while (*e >= '0' && *e <= '9') dly = dly * 10 + (*e++ - '0'); } }
                    if (dly >= 0 && pl == 0 && !armed && *(volatile u32 *)0x00620310u) {
                        since += every;
                        if (since >= dly) { armed = 1; mkd_watch_arm(f + 0xA0, f + 0xAC); printf("[watch] armed on %x\n", f + 0xA0); }
                    }
                }
                u32 slots[3] = { root, 0, 16 };
                printf("[fpos] t%d %x/%x P%d", cnt, *(volatile u32 *)0x00620310u, *(volatile u32 *)0x00620314u, pl + 1);
                for (int k = 0; k < 3; k++) {
                    u32 b = *(u32 *)(bones + slots[k] * 4);
                    if (!b) { printf(" -"); continue; }
                    float *m = (float *)b;
                    printf(" s%u(%d,%d,%d)", slots[k], (int)(m[12] * 1000), (int)(m[13] * 1000), (int)(m[14] * 1000));
                }
                {   /* object height and the lowest bone (about the feet) */
                    u32 nb = *(volatile u32 *)(f + 0x4Cu);
                    float lo = 1e9f;
                    for (u32 k = 0; k < nb && k < 128; k++) { u32 b = *(u32 *)(bones + k * 4); if (b && ((float *)b)[12] != 0.0f && ((float *)b)[13] < lo) lo = ((float *)b)[13]; }
                    printf(" obj_y %d low %d", (int)(*(float *)(f + 0xA4) * 1000), lo < 1e8f ? (int)(lo * 1000) : -1);
                }
                printf("\n");
            }
            {   /* *0x5FF458 = current pack descriptor used by the by-name lookup FUN_0012D1D0 */
                static u32 last, dumps; u32 t = *(volatile u32 *)0x005FF458u;
                if (t && t != last && dumps < 12 && (*(volatile u32 *)0x00620314u || *(volatile u32 *)0x00620310u)) {
                    last = t; dumps++; u32 n = 0;
                    printf("[fpos] pack %x file %s:", t, (const char *)**(u32 **)t);
                    for (u32 e = t + 0xC; *(u32 *)e && n < 64; e += 12, n++)
                        printf(" %s", (const char *)**(u32 **)e);
                    printf("\n");
                }
            }
            /* names of the MKA records referenced from the fatality participant block's anim
             * controllers (0x46BC50 +0x10 performer, +0x28 victim), one level deep */
            for (int w = 0; w < 2; w++) {
                u32 c = *(volatile u32 *)(0x0046BC50u + (w ? 0x28u : 0x10u));
                if (c < 0x01000000u || c >= 0x08000000u) continue;
                printf("[fpos] %s ctl %x [%x %x %x %x %x %x %x %x]:", w ? "victim" : "perf", c, *(u32 *)c, *(u32 *)(c + 4), *(u32 *)(c + 8), *(u32 *)(c + 12), *(u32 *)(c + 16), *(u32 *)(c + 20), *(u32 *)(c + 24), *(u32 *)(c + 28));
                for (u32 o = 0; o < 0x200; o += 4) {
                    u32 q = *(u32 *)(c + o);
                    if (((q >= 0x01000000u && q < 0x08000000u) || (q >= 0x80000000u && q < 0x84000000u)) && (q & 3) == 0 && *(u32 *)q == 0x03414B4Du)
                        printf(" +%x=%.19s", o, (char *)(q + 4));
                    else if ((q >= 0x01000000u && q < 0x08000000u) || (q >= 0x80000000u && q < 0x84000000u)) {
                        for (u32 o2 = 0; o2 < 0x40; o2 += 4) {
                            u32 r = *(u32 *)(q + o2);
                            if (((r >= 0x01000000u && r < 0x08000000u) || (r >= 0x80000000u && r < 0x84000000u)) && (r & 3) == 0 && *(u32 *)r == 0x03414B4Du)
                                printf(" +%x+%x=%.19s", o, o2, (char *)(r + 4));
                        }
                    }
                }
                printf("\n");
            }
            { extern int fflush(void *); fflush((void *)0); }
        }
    }

    /* The cheats are settings in GAME OPTIONS > CHEATS now; the old controller chords and button sequences are
     * gone. F1 / F2 on the keyboard stay as quick test keys (this session only, not saved). */
    for (int p = 0; p < 4; p++) {
        u32 cur = read_port_mask(bridge, p);
        u32 pressed = cur & ~s_prev_mask[p];
        s_prev_mask[p] = cur;
        if (pressed & BTN_DBG_F1) mkd_cheat_set_unlock(bridge, !s_unlock_on, 1);
        if (pressed & BTN_DBG_F2) mkd_cheat_set_auto_fatality(bridge, !s_auto_fatality_enabled, 1);
    }

    if (s_unlock_on && !session_all()) session_or_all();
    tick_auto_fatality(bridge);
    render_cheat_toast(bridge);
}

#endif /* MKD_ENABLE_DEBUG_CHEATS */
