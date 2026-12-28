/*
 * freecam.inc.c - free camera, hidden interface and hidden fighters, for arena pictures.
 * #included by recomp_host.c after menukreate.inc.c.
 *
 * Pause menu > FREE CAMERA (the row is added by menukreate.inc.c fc_patch_pause; its A sets the menu variable 0x7A03,
 * which cheatmenu.inc.c turns into g_fc_req): the fight stays paused, the pause menu and the HUD are hidden and a panel
 * lists the controls. START leaves and shows the pause menu again (that START never reaches the game).
 *   left stick / W A S D  move;  right stick / arrows  look;  LT RT / Q E  down, up;  RB / Shift  fast;  LB  slow
 *   X / F4  controls panel on / off;  Y / F5  fighters on / off;  F6 (mkd_pc) saves the picture
 * F3 = quick free camera at any moment of a match (keyboard only), as before: X / F4 then switch the interface.
 *
 * The match's RwCamera is *0x46B8B4. Its begin-update callback (+0x18) is wrapped: our matrix goes into its frame
 * (+4; +0x10 right/up/at/position) right before RenderWare works out the view and what is in sight.
 */
#define FC_F3 0x00100000u
#define FC_F4 0x00200000u
#define FC_F5 0x00400000u
static u32 g_fc_cam, g_fc_begin, g_fc_held;
static int g_fc_help;   /* g_fc_menu, g_fc_swallow (recomp_host.c):  started from the pause menu / panel shown / START kept from the game */
static float g_fc_pos[3], g_fc_yaw, g_fc_pitch, g_fc_m[16], g_fc_game[16];
void mkd_cheat_toast(const char *msg, int is_disable);

static float fc_atan2(float y, float x) { float r; __asm__("fpatan" : "=t"(r) : "0"(x), "u"(y) : "st(1)"); return r; }
static float fc_sin(float a) { float r; __asm__("fsin" : "=t"(r) : "0"(a)); return r; }
static float fc_cos(float a) { float r; __asm__("fcos" : "=t"(r) : "0"(a)); return r; }

static void fc_matrix(void) {
    float sy = fc_sin(g_fc_yaw), cy = fc_cos(g_fc_yaw), sp = fc_sin(g_fc_pitch), cp = fc_cos(g_fc_pitch), *m = g_fc_m;
    m[8] = sy * cp; m[9] = sp; m[10] = cy * cp;           /* at: where it looks */
    m[0] = cy; m[1] = 0; m[2] = -sy;                      /* "right" (RenderWare: the left of the picture) */
    m[4] = -sy * sp; m[5] = cp; m[6] = -cy * sp;          /* up */
    for (u32 i = 0; i < 3u; i++) m[12 + i] = g_fc_pos[i];
}
static u32 fc_begin(u32 cam) {
    u32 f = CYU(cam + 4u);
    if (g_fc_on && cam == g_fc_cam && f) {
        float *m = (float *)(f + 0x10u);
        if (memcmp(&m[12], &g_fc_m[12], 12) || memcmp(&m[8], &g_fc_m[8], 12)) memcpy(g_fc_game, m, 64);   /* the game moved it */
        for (u32 i = 0; i < 16u; i++) if ((i & 3u) != 3u) m[i] = g_fc_m[i];
        CYU((u32)m + 0xCu) &= ~0x20000u;
        ((void (*)(u32))0x001F9270u)(f);
    }
    return ((u32 (*)(u32))g_fc_begin)(cam);
}
/* Fighters, weapons and limbs are left out by their vertex layout (recomp_host.c); what they wear or carry (a hat,
 * a gun: objects of these types in the game's foreground list) is switched off here. */
static void fc_props(int hide) {
    static u32 was[64], n;
    if (!hide && !n) return;
    u32 guard = 0;
    for (u32 l = *(u32 *)0x005FF448u; l && guard < 512u; l = CYU(l + 4u), guard++) {
        u32 o = CYU(l), nc;
        if (!o || CYU(o + 4u) != CYU(l + 0x10u) || (CYU(o + 0x10u) != 0x600Eu && CYU(o + 0x10u) != 0x5006u && CYU(o + 0x10u) != 0x5007u)) continue;
        nc = CYU(o + 0x14u);
        for (u32 c = 0; c < nc && c < 8u; c++) {
            u32 cl = CYU(o + 0x18u + 4u * c), end = cl + 8u, k = 0;
            for (u32 a = cl ? CYU(end) : end; a != end && k < 64u; a = CYU(a), k++) {
                volatile u8 *fl = (volatile u8 *)(a - 0x40u + 2u);
                if (hide) { if ((*fl & 4u) && n < 64u) { *fl &= (u8)~4u; was[n++] = a; } }
                else for (u32 i = 0; i < n; i++) if (was[i] == a) *fl |= 4u;
            }
        }
    }
    if (!hide) n = 0;
}
/* a match (arena loaded) or the Konquest world (game mode 0x61C414 == 7, same camera object) */
static int fc_scene(void) { return *(u32 *)0x00620F4Cu || *(u32 *)0x0061C414u == 7u; }
static void fc_off(void) {
    u32 cam = *(u32 *)0x0046B8B4u;
    if (cam && cam == g_fc_cam && CYU(cam + 0x18u) == (u32)fc_begin) {
        u32 f = CYU(cam + 4u);
        CYU(cam + 0x18u) = g_fc_begin;
        if (f) { memcpy((void *)(f + 0x10u), g_fc_game, 64); ((void (*)(u32))0x001F9270u)(f); }
    }
    g_fc_on = g_fc_no_ui = g_fc_no_fighters = 0;
    g_fc_menu = 0;
    g_fc_cam = 0;
}
static void fc_on(void) {
    u32 cam = *(u32 *)0x0046B8B4u, f = cam ? CYU(cam + 4u) : 0u;
    if (!f || !fc_scene()) { mkd_cheat_toast("FREE CAMERA WORKS IN A MATCH OR IN KONQUEST ONLY", 1); return; }
    const float *m = (const float *)(f + 0x10u);
    memcpy(g_fc_game, m, 64);
    for (u32 i = 0; i < 3u; i++) g_fc_pos[i] = m[12 + i];
    g_fc_yaw = fc_atan2(m[8], m[10]);
    g_fc_pitch = fc_atan2(m[9], rs_sqrtf(m[8] * m[8] + m[10] * m[10]));
    fc_matrix();
    g_fc_cam = cam;
    g_fc_begin = CYU(cam + 0x18u);
    CYU(cam + 0x18u) = (u32)fc_begin;
    g_fc_on = 1;
    mkd_cheat_toast("FREE CAMERA ON", 0);
}
static float fc_stick(int a, int b) {
    int v = (a < 0 ? -a : a) > (b < 0 ? -b : b) ? a : b;
    if (v > -7000 && v < 7000) return 0.0f;
    return (float)(v + (v > 0 ? -7000 : 7000)) * (1.0f / 25768.0f);
}
/* once per frame, from shim_D3DSwap */
static void kb_tick(void);
static void fc_tick(void) {
    if (!g_bridge) return;
    if (g_kb_on) { kb_tick(); return; }
    u32 b = g_bridge->pad_buttons[0] | (g_bridge->pad_buttons[1] & 0xFFFFu);
    const volatile u8 *a0 = (const volatile u8 *)g_bridge->pad_analog[0], *a1 = (const volatile u8 *)g_bridge->pad_analog[1];
#define FC_A(i) (a0[i] >= 0x40 || a1[i] >= 0x40)
    u32 now = ((b & FC_F3) ? 1u : 0u) | ((b & FC_F4) || (g_fc_on && FC_A(2)) ? 2u : 0u) |
              ((b & FC_F5) || (g_fc_on && FC_A(3)) ? 4u : 0u) | ((b & 0x10u) ? 8u : 0u);
    u32 hit = now & ~g_fc_held;
    g_fc_held = now;
    if (g_fc_swallow && !(now & 8u)) g_fc_swallow = 0;
    if (g_fc_on && (*(u32 *)0x0046B8B4u != g_fc_cam || !fc_scene())) fc_off();      /* the match is over */
    if (g_fc_req) {                                       /* pause menu > FREE CAMERA */
        g_fc_req = 0;
        if (!g_fc_on) fc_on();
        if (g_fc_on) { g_fc_menu = 1; g_fc_help = 1; g_fc_swallow = 1; hit &= ~8u; printf("[freecam] on from the pause menu\n"); }
    }
    if (g_fc_menu && (hit & 8u)) {                        /* START: back to the pause menu */
        fc_off();
        g_fc_swallow = 1;
        printf("[freecam] off, back to the pause menu\n");
    }
    if (hit & 1u) { if (g_fc_on) { fc_off(); mkd_cheat_toast("FREE CAMERA OFF", 1); } else fc_on(); }
    if (!g_fc_on) { fc_props(0); return; }
    if ((hit & 2u) && g_fc_menu) g_fc_help = !g_fc_help;
    else if (hit & 2u) g_fc_no_ui = !g_fc_no_ui;
    if (hit & 4u) g_fc_no_fighters = !g_fc_no_fighters;
    fc_props(g_fc_no_fighters);
    float sp = (FC_A(4) && !(b & 0x01000000u)) || (b & 0x80000000u) ? 0.30f : FC_A(5) && !(b & 0x02000000u) ? 0.02f : 0.07f;
    float fx = fc_stick(g_bridge->pad_lx[0], g_bridge->pad_lx[1]), fy = fc_stick(g_bridge->pad_ly[0], g_bridge->pad_ly[1]);
    float lx = fc_stick(g_bridge->pad_rx[0], g_bridge->pad_rx[1]), ly = fc_stick(g_bridge->pad_ry[0], g_bridge->pad_ry[1]), up = 0.0f;
    if (b & 0x00800000u) fy = 1.0f;
    if (b & 0x01000000u) fy = -1.0f;
    if (b & 0x02000000u) fx = -1.0f;
    if (b & 0x04000000u) fx = 1.0f;
    if (b & 0x08000001u) ly = 1.0f;
    if (b & 0x10000002u) ly = -1.0f;
    if (b & 0x20000004u) lx = -1.0f;
    if (b & 0x40000008u) lx = 1.0f;
    if (FC_A(7)) up += 1.0f;
    if (FC_A(6)) up -= 1.0f;
#undef FC_A
    g_fc_yaw -= lx * 0.025f;
    if (g_fc_yaw > 3.1415927f) g_fc_yaw -= 6.2831853f;
    if (g_fc_yaw < -3.1415927f) g_fc_yaw += 6.2831853f;
    g_fc_pitch += ly * 0.018f;
    if (g_fc_pitch > 1.5f) g_fc_pitch = 1.5f;
    if (g_fc_pitch < -1.5f) g_fc_pitch = -1.5f;
    for (u32 i = 0; i < 3u; i++) g_fc_pos[i] += sp * (g_fc_m[8 + i] * fy - g_fc_m[i] * fx);
    g_fc_pos[1] += sp * up;
    fc_matrix();
}

/* the controls panel (pause-menu free camera), drawn after the frame's own 2D was dropped. 640 x 480 space.
 * Title in the MK lettering (font 3 DANTONSILVER24), controls in the pause menu's font (9 MINIONCOND_18). */
float mkd_ui_text_font(int font, float x, float y, float h, u32 col, const char *s, int align);
void mkd_ui_rect(float x0, float y0, float x1, float y1, u32 col);
static void fc_draw(void)
{
    if (!g_fc_menu || !g_fc_help) return;
    static const struct { const char *k; u32 kc; const char *t; } c[] = {
        { "LEFT STICK", 0xFFFFFFFFu, "MOVE" },          { "RIGHT STICK", 0xFFFFFFFFu, "LOOK" },
        { "LT / RT", 0xFFFFFFFFu, "DOWN / UP" },        { "RB / LB", 0xFFFFFFFFu, "FAST / SLOW" },
        { "X", 0xFF4A7FE8u, "HIDE THIS PANEL" },        { "Y", 0xFFE8C531u, "HIDE THE FIGHTERS" },
        { "START", 0xFFFFFFFFu, "BACK TO THE MENU" },   { "F6", 0xFFFFFFFFu, "SAVE A PICTURE" } };
    const float dx = g_bridge ? ((float)g_bridge->width - 640.0f) * 0.5f : 0.0f;   /* laid out for 640: centre it in 720 (16:9) */
    const float x0 = 36.0f + dx, x1 = 604.0f + dx, y0 = 350.0f, y1 = 464.0f;
    mkd_ui_rect(x0 - 2.0f, y0 - 2.0f, x1 + 2.0f, y1 + 2.0f, 0xC0605848u);      /* thin frame */
    mkd_ui_rect(x0, y0, x1, y1, 0xB0080808u);
    mkd_ui_text_font(3, 320.0f + dx, y0 + 6.0f, 15.0f, 0xFFE0D8C8u, "FREE CAMERA", 1);
    for (u32 i = 0; i < 8u; i++) {
        float x = ((i & 1u) ? 336.0f : 64.0f) + dx, y = y0 + 31.0f + 15.0f * (float)(i >> 1);
        float w = mkd_ui_text_font(9, x, y, 9.0f, c[i].kc, c[i].k, 0);
        mkd_ui_text_font(9, x + (w > 96.0f ? w + 10.0f : 106.0f), y, 9.0f, 0xFFA8A8A8u, c[i].t, 0);
    }
    mkd_ui_text_font(9, 320.0f + dx, y1 - 14.0f, 7.0f, 0xFF8C8C8Cu,
                     "KEYBOARD:  WASD MOVE   ARROWS LOOK   Q / E DOWN / UP   SHIFT FAST   F4 PANEL   F5 FIGHTERS   ENTER BACK", 1);
}
