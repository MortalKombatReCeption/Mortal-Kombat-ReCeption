/* fatpractice.inc.c (#included by recomp_host.c after kreate.inc.c): FATALITY PRACTICE.
 *
 * A 4th row under ARCADE / VERSUS / PRACTICE in the KOMBAT submenu (menukreate.inc.c kr_patch_fatpractice) whose
 * A sets the menu mode FP_MODE. The mode action 0x14EF20 sets Practice's players up from the mode number, so it
 * gets Practice's 0xB and g_fp_pend remembers the row; when the main menu starts a mode (call at 0xE38E6)
 * g_fp_on = g_fp_pend. (The row keeps Practice's 0x238D menu-state values: others skipped the select screen.)
 * With g_fp_on:
 *  - select screen: fighters without a fatality are locked for player 1's pick (rs_locked -> fp_locked), not for the dummy;
 *  - the arena is the dojo (mods/arena_dojo, `g_ar_dojo` from arena.inc.c), else the one picked;
 *  - as soon as the round is live (0x620F20 bit 2) the dummy's health is 0 and the player has won all but one
 *    round, so the round-end code FUN_00083960 counts a match win (its "Practice: no rounds" test at 0x83A41 is
 *    patched to never match) and runs FINISH HIM (FUN_00083E60) whose 300-tick limit (0x83F82) becomes ~forever;
 *  - when the finisher is over (FUN_00083960 returns 1, call at 0x82617) the match starts again (0xE0190(2,
 *    0x81F80), as the select screen does), so the next try comes right after the loading screen;
 *  - a box at the top shows the fighter's fatality inputs (fatlist.inc.c fl_input / fl_range).
 *  - P1's +0x294 (stance task hands the fighter to the AI, 0x6FE00 -> 0x15720) is kept 0 while waiting;
 *    with Practice's player types it isn't set, it was seen only with the MKD_FATPRACTICE test aid.
 * MKD_DBG_FATPRACTICE=1 logs the lock checks and the locked ids.
 * Game mode stays 4 (Practice): no timer, no "wins" announcement, no profile records.
 * Test aid: MKD_FATPRACTICE=1 turns the mode on for any Practice match (harness: no menu edits needed). */
float mkd_ui_text(float x, float y, float h, u32 col, const char *s, int align);
void mkd_ui_rect(float x0, float y0, float x1, float y1, u32 col);

static u32 g_fp_next = 0x0015AD30u;      /* what the call at 0xE38E6 went to before (kreate's shim or the game) */
static int g_fp_killed, g_fp_ok, g_fp_restart;

static int fp_has_fatality(u32 id)
{
    char b[48];
    g_fl_partner = 2;                          /* either character of a pair counts */
    int r = fl_input(id, 1, b) || fl_input(id, 2, b);
    g_fl_partner = 0;
    return r;
}
/* rs_locked: in this mode the player's own pick must have a fatality (the dummy can be anyone) */
static int fp_locked(u32 id)
{
    if (!g_fp_on || CYU(0x0061C414u) != 4u) return 0;
    /* once player 1 has picked (state +8 == 2) the select screen is choosing the dummy: anyone may be it
     * (user request Dec 27) */
    int l = CYU(0x00620FCCu) != 2u && !fp_has_fatality(id);
    if (getenv("MKD_DBG_FATPRACTICE")) {
        static u32 n;
        if (n++ < 400) printf("[fatpractice] lock? id %u -> %d (P1 state %u, 46CDB4 %u P1 id %d P2 id %d)\n", id, l, CYU(0x00620FCCu), CYU(0x0046CDB4u), (int)CYU(0x00621018u), (int)CYU(0x00621084u));
    }
    return l;
}

static void fp_patch(int on)
{
    if (!g_fp_ok) return;
    *(volatile u8 *)0x00083A44u = on ? 0x7Fu : 0x04u;              /* cmp [ebp-0xc], 4 (Practice) */
    *(volatile u32 *)0x00083F85u = on ? 0x7FFFFFFFu : 0x12Cu;      /* FINISH HIM: 300 ticks */
}

static void fp_set(int on)
{
    if (on != g_fp_on) printf("[fatpractice] %s\n", on ? "on" : "off");
    if (on && !g_fp_on && getenv("MKD_DBG_FATPRACTICE")) {         /* test aid: who has no fatality */
        printf("[fatpractice] locked ids:");
        for (u32 id = 0; id < 128u; id++)
            if (id != 41u && rs_valid_id(id, 0) && !fp_has_fatality(id)) printf(" %u", id);
        printf("\n");
    }
    g_fp_on = on;
    g_fp_killed = g_fp_restart = 0;
    fp_patch(on);
}

/* The menu row's "set mode" action (0x14EF20, arg 2 = mode) sets Practice's players up from the mode
   number, so it is given Practice's number (0xB) and the choice is kept in g_fp_pend. */
__attribute__((used)) static u32 g_fp_pend ASM_NAME(g_fp_pend);
__attribute__((used)) static u32 g_vc_pend ASM_NAME(g_vc_pend);
__attribute__((used)) static u32 g_cc_pend ASM_NAME(g_cc_pend);     /* CPU VS CPU (vscpu.inc.c) */
static void cc_set(int on);
static void vc_set(int on);
void fp_setmode_stub(void) ASM_NAME(fp_setmode_stub);
static void __attribute__((cdecl, used)) fp_dbg_mode(u32 scr, u32 mode) ASM_NAME(fp_dbg_mode);
static void __attribute__((cdecl, used)) fp_dbg_mode(u32 scr, u32 mode)
{
    static int dbg = -1;
    if (dbg < 0) dbg = getenv("MKD_DBG_MENU") != 0;
    if (dbg) printf("[menu] screen action: screen %u, mode %u (frame %u)\n", scr + 1u, mode, g_bridge ? g_bridge->frame_seq : 0u);
}
__asm__(".globl fp_setmode_stub\nfp_setmode_stub:\n"
        " pusha\n push 40(%esp)\n push 40(%esp)\n call fp_dbg_mode\n add $8, %esp\n popa\n"
        " movl $0, g_fp_pend\n movl $0, g_vc_pend\n movl $0, g_cc_pend\n"
        " cmpl $0x1D, 8(%esp)\n jne 3f\n"
        " movl $1, g_cc_pend\n movl $1, g_vc_pend\n movl $0x0B, 8(%esp)\n jmp 1f\n"
        "3: cmpl $0x1C, 8(%esp)\n jne 2f\n"
        " movl $1, g_vc_pend\n movl $0x0B, 8(%esp)\n jmp 1f\n"
        "2: cmpl $0x1B, 8(%esp)\n jne 1f\n"
        " movl $1, g_fp_pend\n movl $0x0B, 8(%esp)\n"
        "1: push %ebp\n mov %esp, %ebp\n push %ecx\n mov 0xC(%ebp), %eax\n"
        " push $0x0014EF27\n ret\n");
/* called where the main menu starts the chosen mode (0xE38E6) */
static void fp_mode_shim(void)
{
    fp_set(g_fp_pend && CYU(0x0046CDB8u) == 0x0Bu);
    cc_set((g_cc_pend || getenv("MKD_CVC")) && CYU(0x0046CDB8u) == 0x0Bu);
    vc_set((g_vc_pend || getenv("MKD_VSCPU") || getenv("MKD_CVC")) && CYU(0x0046CDB8u) == 0x0Bu);
    g_fp_pend = g_vc_pend = g_cc_pend = 0;
    ((void (*)(void))g_fp_next)();
}

/* call 0x83960 at 0x82617: round over; 1 = match over */
static u32 fp_round_over(void)
{
    u32 r = ((u32 (*)(void))0x00083960u)();
    if (!g_fp_on || !r || CYU(0x0061C414u) != 4u) return r;
    printf("[fatpractice] finisher over (fatality %s): next try\n", CYU(0x00620310u) ? "done" : "not done");
    *(volatile u32 *)0x00621008u = 0;                              /* match wins */
    g_fp_killed = 0;
    g_fp_restart = 1;
    *(volatile float *)0x00620FD0u = *(volatile float *)0x00620FD4u;
    *(volatile float *)0x0062103Cu = *(volatile float *)0x00621040u;
    *(volatile u32 *)0x00621004u = *(volatile u32 *)0x00621070u = 0;
    ((void (*)(u32, u32))0x000E0190u)(2u, 0x00081F80u);
    for (;;) rs_yield(1.0f);                                       /* this process is replaced */
    return 0;
}

static void fp_dirs_text(const char *in, char *out, u32 max)
{
    u32 k = 0;
    for (const char *c = in; *c && k + 6 < max; c++) {
        const char *t = *c == '/' ? "F" : *c == ':' ? "B" : *c == '(' ? "U" : *c == '{' ? "D" : *c == ',' ? "  " : *c == '+' ? "  +  " : 0;
        if (t) while (*t) out[k++] = *t++;
        else out[k++] = *c;
    }
    out[k] = 0;
}

static void fp_box(u32 f)
{
    u32 id = CYU(f + 0x1ACu), pd = CYU(f + 0x6C0u), tab = pd ? CYU(pd + 0x84u) : 0;
    char line[2][96];
    u32 n = 0;
    g_fl_partner = rs_partner_active(f);       /* two-character fighters: the inputs of the one that is out */
    for (u32 w = 1; w <= 2; w++) {
        char in[48], d[64];
        if (!fl_input(id, w, in)) continue;
        if (tab && !CYU(tab + (w - 1u) * 0x18u + 4u)) continue;   /* no such record in this costume */
        fp_dirs_text(in, d, sizeof d);
        const char *r = tab ? fl_range(*(float *)(tab + (w - 1u) * 0x18u + 0xCu), *(float *)(tab + (w - 1u) * 0x18u + 0x10u)) : "";
        u32 k = 0;
        const char *parts[6] = { "FATALITY ", w == 1 ? "1   " : "2   ", d, r[0] ? "   " : "", r, 0 };
        for (u32 i = 0; parts[i]; i++) for (const char *c = parts[i]; *c && k < sizeof line[0] - 1; c++) line[n][k++] = *c;
        line[n][k] = 0;
        n++;
    }
    const char *title = "FATALITY COMBO";
    float wd = mkd_ui_text(0, 0, 11.0f, 0, title, 1);
    for (u32 i = 0; i < n; i++) { float t = mkd_ui_text(0, 0, 9.0f, 0, line[i], 1); if (t > wd) wd = t; }
    if (!n) { line[0][0] = 0; }
    float cx = g_bridge ? (float)g_bridge->width * 0.5f : 320.0f;   /* 2D space is 720 wide in 16:9, 640 in 4:3 */
    float x0 = cx - wd * 0.5f - 14.0f, x1 = cx + wd * 0.5f + 14.0f, y0 = 12.0f, y1 = 38.0f + 15.0f * (float)(n ? n : 1);
    mkd_ui_rect(x0 - 2.0f, y0 - 2.0f, x1 + 2.0f, y1 + 2.0f, 0xFF8A6A2Eu);     /* frame */
    mkd_ui_rect(x0, y0, x1, y1, 0xE0281A10u);
    mkd_ui_rect(x0 + 6.0f, y0 + 24.0f, x1 - 6.0f, y0 + 25.0f, 0xC0D8B050u);
    mkd_ui_text(cx, y0 + 7.0f, 11.0f, 0xFFD8B050u, title, 1);
    if (!n) mkd_ui_text(cx, y0 + 32.0f, 9.0f, 0xFFE0E0E0u, "NO FATALITY", 1);
    for (u32 i = 0; i < n; i++) mkd_ui_text(cx, y0 + 32.0f + 15.0f * (float)i, 9.0f, 0xFFF0F0F0u, line[i], 1);
}



static void fp_tick(void)
{
    static int env = -1;
    if (env < 0) { const char *e = getenv("MKD_FATPRACTICE"); env = e && *e == '1'; }
    if (env && !g_fp_on && CYU(0x0061C414u) == 4u) fp_set(1);
    if (!g_fp_on || CYU(0x0061C414u) != 4u) return;
    u32 p1 = CYU(0x0062101Cu), p2 = CYU(0x00621088u), f20 = CYU(0x00620F20u);
    if (!p1 || !p2) {
        g_fp_killed = 0;
        if (g_ar_dojo) *(volatile u32 *)0x0062031Cu = g_ar_dojo;  /* the next match loads the dojo */
        return;
    }
    g_fp_restart = 0;
    if ((f20 & 4u) && !(f20 & 0x80u) && g_fp_killed) *(volatile float *)0x0062103Cu = 0.0f;   /* until the KO is seen */
    if ((f20 & 4u) && !(f20 & 0x80u) && !g_fp_killed) {
        u32 rtw = CYU(0x005FC9A4u);
        if (rtw < 1u || rtw > 9u) rtw = 2u;
        *(volatile u32 *)0x00621004u = rtw - 1u;                  /* P1 has won all but one round */
        *(volatile u32 *)0x00621070u = 0;
        *(volatile float *)0x0062103Cu = 0.0f;                     /* the dummy is beaten */
        g_fp_killed = 1;
        printf("[fatpractice] fighter %u: straight to FINISH\n", CYU(p1 + 0x1ACu));
    }
    if (CYU(p1 + 0x294u) && !CYU(0x00620310u)) {                  /* the stance task hands a fighter with +0x294 set
                                                                    to the CPU (0x6FE00 -> 0x15720); keep P1 human */
        static u32 n;
        if (n++ < 5) printf("[fatpractice] P1 was set to CPU control (%#x), taken back\n", CYU(p1 + 0x294u));
        *(volatile u32 *)(p1 + 0x294u) = 0;
    }
    if (g_bridge) bridge_drop_2d_above(108.0f);                  /* no health bars / names / breakers: less clutter */
    if (!CYU(0x00620310u) && ((f20 & 4u) || CYU(0x00620314u))) fp_box(p1);   /* in the fight, until the fatality starts */
}

static void apply_fatpractice(void)
{
    static const u8 a[] = { 0x83, 0x7D, 0xF4, 0x04 }, b[] = { 0xC7, 0x45, 0xE8, 0x2C, 0x01, 0x00, 0x00 },
        m[] = { 0x55, 0x8B, 0xEC, 0x51, 0x8B, 0x45, 0x0C, 0xA3, 0xB8, 0xCD, 0x46, 0x00 };
    u8 *c = (u8 *)0x000E38E6u, *r = (u8 *)0x00082617u;
    if (memcmp((void *)0x00083A41u, a, 4) || memcmp((void *)0x00083F82u, b, 7) || memcmp((void *)0x0014EF20u, m, 12) || c[0] != 0xE8 || r[0] != 0xE8 ||
        (u32)(0x00082617u + 5u + *(int32_t *)(r + 1)) != 0x00083960u) {
        printf("[fatpractice] unexpected code, mode left out\n");
        return;
    }
    g_fp_next = 0x000E38EBu + (u32) * (int32_t *)(c + 1);
    rs_patch_call(0x000E38E6u, (void *)fp_mode_shim);
    rs_patch_call(0x00082617u, (void *)fp_round_over);
    patch_jmp(0x0014EF20u, (void *)fp_setmode_stub);
    if (!g_rs_locked_on) patch_jmp(0x0017C7F0u, (void *)rs_locked);
    g_fp_ok = 1;
    printf("[fatpractice] ready (dojo stage %u)\n", g_ar_dojo);
}
