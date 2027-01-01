/* vscpu.inc.c (#included by recomp_host.c after fatpractice.inc.c): PLAYER VS CPU.
 *
 * A 5th KOMBAT row (menukreate.inc.c kr_patch_vscpu) sets menu mode VC_MODE (0x1C); fp_setmode_stub gives the
 * mode action Practice's 0xB (player 1 human, player 2 CPU) and g_vc_pend remembers the row, so the select
 * screen runs as in Practice: player 1 picks his fighter, the CPU's and the arena. The game mode (0x61C414) is
 * switched to 1 (Versus: rounds, timer, the CPU fights back) when the match process starts (0x81F80, hook on its
 * call 0x89E30 at 0x81F86) and back to 4 when the select screen starts (0x179A60, call at 0x179A6D). With Versus
 * rules on the select screen itself the game would pick the opponent like Arcade (ladder screen).
 * Test aid: MKD_VSCPU=1 turns every Practice into this. */
static int g_vc_ok;                      /* g_vc_on / g_vc_hl_tex: recomp_host.c, next to the texture upload */

/* CPU difficulty (Jan 1 2027, user request): RT on the select screen of PLAYER VS CPU / CPU VS CPU steps through the
 * game's five levels (KOMBAT CPU option 0x5FC998: 0 NOVICE .. 4 MAX; the AI copies it when the match starts, 0x18F8C).
 * The option itself is put back when the select screen comes again, so GAME OPTIONS keeps the player's choice.
 * CPU VS CPU = the same mode with player 1's fighter handed to the AI too (fighter +0x294 = 1: the stance task
 * 0x6FE00 then switches to the AI task 0x15720) and player 1's cursor box / "1" shown as CPU. */
static int g_vc_diff = -1, g_vc_sel, g_vc_keep = -1;
static const char *g_vc_diff_name[5] = { "NOVICE", "EASY", "MEDIUM", "HARD", "MAX" };

static void vc_set(int on)
{
    if (!g_vc_ok) on = 0;
    if (on != g_vc_on) printf("[vscpu] %s\n", on ? "on" : "off");
    if (on && !g_vc_on) { g_vc_diff = (int)CYU(0x005FC998u); if (g_vc_diff < 0 || g_vc_diff > 4) g_vc_diff = 2; g_vc_sel = 1; }
    if (!on && g_vc_keep >= 0) { *(volatile u32 *)0x005FC998u = (u32)g_vc_keep; g_vc_keep = -1; }
    g_vc_on = on;
}
static void cc_set(int on)
{
    if (!g_vc_ok) on = 0;
    if (on != g_cc_on) printf("[vscpu] CPU VS CPU %s\n", on ? "on" : "off");
    g_cc_on = on;
}

static void vc_match_start(void)
{
    if (g_vc_on) {                                           /* the chosen CPU difficulty for this match */
        g_vc_sel = 0;
        if (g_vc_keep < 0) g_vc_keep = (int)CYU(0x005FC998u);
        if (g_vc_diff >= 0) *(volatile u32 *)0x005FC998u = (u32)g_vc_diff;
        printf("[vscpu] CPU difficulty %s\n", g_vc_diff >= 0 ? g_vc_diff_name[g_vc_diff] : "?");
    }
    if (g_vc_on && CYU(0x0061C414u) == 4u) {
        *(volatile u32 *)0x0061C414u = 1u;
        /* player 2's state 3 = Practice dummy; 0 = CPU as in Arcade, where START on a free pad joins (FUN_001BAA00) */
        if (CYU(0x00621038u) == 3u) *(volatile u32 *)0x00621038u = 0u;
        printf("[vscpu] match: Versus rules\n");
    }
    ((void (*)(void))0x00089E30u)();
}

static void vc_select_start(void)
{
    if (g_vc_on && (int)CYU(0x00621030u) >= 0) {            /* player 2 pressed START in the fight: Versus from now on */
        printf("[vscpu] player 2 joined (port %d): Versus\n", (int)CYU(0x00621030u));
        cc_set(0);
        vc_set(0);
        *(volatile u32 *)0x0061C414u = 1u;
        *(volatile u32 *)0x0046CDB8u = 7u;                  /* menu mode Versus, as if picked from the menu */
    }
    if (g_vc_on && CYU(0x0061C414u) == 1u) { *(volatile u32 *)0x0061C414u = 4u; printf("[vscpu] select screen: Practice rules\n"); }
    if (g_vc_on) {
        g_vc_sel = 1;
        if (g_vc_keep >= 0) { *(volatile u32 *)0x005FC998u = (u32)g_vc_keep; g_vc_keep = -1; }
    }
    ((void (*)(void))0x00089E30u)();
}

/* call 0x84500 at 0x826B6 (number of human players; 1 = Arcade: ladder or continue screen): against the CPU
   the match ends as a Versus match does, back on the select screen */
static u32 vc_humans(void)
{
    u32 r = ((u32 (*)(void))0x00084500u)() & 0xFFu;
    return g_vc_on && r == 1u ? 2u : r;
}

static void apply_vscpu(void)
{
    u8 *a = (u8 *)0x00081F86u, *b = (u8 *)0x00179A6Du, *h = (u8 *)0x000826B6u;
    if (h[0] != 0xE8 || (u32)(0x000826BBu + *(int32_t *)(h + 1)) != 0x00084500u || a[0] != 0xE8 || b[0] != 0xE8 || (u32)(0x00081F8Bu + *(int32_t *)(a + 1)) != 0x00089E30u ||
        (u32)(0x00179A72u + *(int32_t *)(b + 1)) != 0x00089E30u) {
        printf("[vscpu] unexpected code, mode left out\n");
        return;
    }
    rs_patch_call(0x00081F86u, (void *)vc_match_start);
    rs_patch_call(0x00179A6Du, (void *)vc_select_start);
    rs_patch_call(0x000826B6u, (void *)vc_humans);
    g_vc_ok = 1;
}

/* the select screen: RT steps the difficulty; the line at the bottom says which (called from shim_D3DSwap) */
float mkd_ui_text_font(int font, float x, float y, float h, u32 col, const char *s, int align);
void mkd_ui_rect(float x0, float y0, float x1, float y1, u32 col);
static void vc_draw(void)
{
    static u32 held;
    if (!g_vc_on || !g_vc_sel || !g_bridge || CYU(0x0062101Cu)) return;
    u32 rt = 0;
    for (u32 p = 0; p < 2; p++) if (g_bridge->pad_analog[p][7] >= 0x40u) rt = 1;
    if (rt && !held && g_vc_diff >= 0) {
        g_vc_diff = (g_vc_diff + 1) % 5;
        printf("[vscpu] CPU difficulty -> %s\n", g_vc_diff_name[g_vc_diff]);
    }
    held = rt;
    if (g_vc_diff < 0) return;
    float cx = g_bridge->width ? (float)g_bridge->width * 0.5f : 360.0f, y = 459.0f;
    char t[48] = "CPU DIFFICULTY:  ";
    u32 k = 17;
    for (const char *c = g_vc_diff_name[g_vc_diff]; *c && k < 40; c++) t[k++] = *c;
    t[k] = 0;
    float w = mkd_ui_text_font(3, 0, 0, 11.0f, 0, t, 0), wk = mkd_ui_text_font(3, 0, 0, 11.0f, 0, "RT", 0);
    float x0 = cx - (w + wk + 20.0f) * 0.5f;
    mkd_ui_rect(x0 - 10.0f, y - 5.0f, x0 + w + wk + 30.0f, y + 17.0f, 0xB0080808u);
    mkd_ui_text_font(3, x0, y, 11.0f, 0xFFD8B050u, "RT", 0);
    mkd_ui_text_font(3, x0 + wk + 20.0f, y, 11.0f, 0xFFF0E8D8u, t, 0);
}

static void vc_tick(void)
{
    if (g_cc_on && CYU(0x0061C414u) == 1u) {                 /* CPU VS CPU: player 1's fighter belongs to the AI too */
        u32 p1 = CYU(0x0062101Cu);
        if (p1 && !CYU(p1 + 0x294u)) {
            *(volatile u32 *)(p1 + 0x294u) = 1u;
            static u32 n;
            if (n++ < 3) printf("[vscpu] CPU VS CPU: player 1 is the computer\n");
        }
    }
    if (getenv("MKD_DBG_VSCPU")) {
        static u32 n;
        if (!(n++ % 60u)) {
            int sp = (int)CYU(0x00430DA4u);
            printf("[vscpu] on %d mode %u menu %u screen %u states %u %u ports %d %d 6202F8 %08x\n", g_vc_on, CYU(0x0061C414u), CYU(0x0046CDB8u),
                   sp >= 0 ? CYU(0x004724F8u + 4u * (u32)sp) : 0u, CYU(0x00620FCCu), CYU(0x00621038u), (int)CYU(0x00620FC4u), (int)CYU(0x00621030u), CYU(0x006202F8u));
        }
    }
}
