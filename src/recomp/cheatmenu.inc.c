/* GAME OPTIONS > CHEATS (included by recomp_host.c before menukreate.inc.c).
 *
 * The options screens show and change values through menu variables: a LIST row names a variable with its choices
 * and one with the current index, LEFT / RIGHT add -1 / +1 (menu action 0x2B03). Variables outside 0x2710..0x2AF7
 * are answered by the game's options object (vtable 0x39F890): get 0x157FC0, set 0x158690, choices 0x159760
 * (thiscall; ids 0x332C..0x3333 = the GAMEPLAY rows). Three hooks answer our ids first:
 *   CH_LIST   0x7A00  choices NO / YES
 *   CH_UNLOCK 0x7A01  UNLOCK EVERYTHING      (debug_cheats.c mkd_cheat_set_unlock)
 *   CH_AUTOF  0x7A02  AUTOMATIC FATALITIES   (debug_cheats.c mkd_cheat_set_auto_fatality)
 * The CHEATS row (5th row of the GAME OPTIONS submenu, menukreate.inc.c kr_patch_cheats) sets the menu-state
 * variable 0x238D to CH_PAGE: the set hook remembers "cheats page" and passes on 0x385 (GAMEPLAY), so the options
 * screen opens on its GAMEPLAY page, which ch_patch_options (menukreate.inc.c) turned into the two cheat rows when
 * that screen set was loaded. The values are saved in mkd_cheats.ini (game folder) and applied at start. */
#define CH_LIST   0x7A00u
#define CH_UNLOCK 0x7A01u
#define CH_AUTOF  0x7A02u
#define CH_PAGE   0x389u
#define CH_FILE   "mkd_cheats.ini"
/* GAME OPTIONS > DISPLAY (the 3rd row): the same trick with menu state DS_PAGE. The values live in MkdBridge
 * (disp_wide / disp_res / disp_full); a change bumps disp_seq and mkd_pc resizes the window and saves the settings
 * in mkd_launcher.json. 16:9 / 4:3 also answers the game's XGetVideoFlags (recomp_host.c), read live by 0x1D4F50. */
#define DS_PAGE        0x38Au
#define DS_LIST_ASPECT 0x7A10u
#define DS_LIST_RES    0x7A11u
#define DS_LIST_MODE   0x7A12u
#define DS_ASPECT      0x7A13u        /* 0 = 16:9, 1 = 4:3 (the list's order) */
#define DS_RES         0x7A14u
#define DS_MODE        0x7A15u        /* 0 = windowed, 1 = fullscreen */
#include "display_modes.h"

static int g_ch_page;                 /* the options screen is to open as page 1 = CHEATS, 2 = DISPLAY */
static int g_ch_loaded;
static const char *g_ch_names[2] = { "NO", "YES" };

static void ch_save(void)
{
    char t[96];
    u32 n = 0;
    const char *a = "unlock_everything=", *b = "\nauto_fatalities=";
    while (*a) t[n++] = *a++;
    t[n++] = (char)('0' + mkd_cheat_unlock_on());
    while (*b) t[n++] = *b++;
    t[n++] = (char)('0' + mkd_cheat_auto_fatality_on());
    t[n++] = '\n';
    int fd = open(CH_FILE, 01 | 0100 | 01000, 0644);    /* O_WRONLY | O_CREAT | O_TRUNC */
    if (fd < 0) { printf("[cheats] could not write %s\n", CH_FILE); return; }
    write(fd, t, n);
    close(fd);
}

static void ch_load(void)                     /* once, from the first frame (the game's tables are set up by then) */
{
    if (g_ch_loaded || !g_bridge) return;
    g_ch_loaded = 1;
    char t[256];
    int fd = open(CH_FILE, 0), got = fd < 0 ? -1 : read(fd, t, sizeof t - 1);
    if (fd >= 0) close(fd);
    if (got <= 0) return;
    t[got] = 0;
    got = strip_cr(t, got);
    for (char *p = t; *p; p++) {
        if ((p == t || p[-1] == '\n') && !strncmp(p, "unlock_everything=", 18)) mkd_cheat_set_unlock(g_bridge, p[18] == '1', 0);
        if ((p == t || p[-1] == '\n') && !strncmp(p, "auto_fatalities=", 16)) mkd_cheat_set_auto_fatality(g_bridge, p[16] == '1', 0);
    }
}

static void ch_opt_changed(void);
static u32 __attribute__((cdecl, used)) ch_set(u32 id, u32 v) ASM_NAME(ch_set);
static void ch_tick(void)
{
    ch_load();
    {   /* test aid MKD_TEST_EXTRAS="<dump 1|0>,<skip intro>,<log sounds>@<frame>": as if changed on the EXTRAS page */
        static int xdone;
        const char *x = getenv("MKD_TEST_EXTRAS"), *a = x;
        while (a && *a && *a != '@') a++;
        if (!xdone && g_bridge && a && *a) {
            u32 f = 0;
            for (const char *q = a + 1; *q >= '0' && *q <= '9'; q++) f = f * 10u + (u32)(*q - '0');
            if (g_bridge->frame_seq >= f) {
                xdone = 1;
                g_bridge->opt_dumptex = x[0] == '1'; g_bridge->opt_skipintro = x[2] == '1'; g_bridge->opt_logaudio = x[4] == '1';
                printf("[extras] test: %s\n", x);
                ch_opt_changed();
            }
        }
    }
    {   /* test aid MKD_TEST_NPCS="<1|0>@<frame>": as if UNLOCK NPCS was changed on the CHEATS page */
        static int ndone;
        const char *x = getenv("MKD_TEST_NPCS"), *a = x;
        while (a && *a && *a != '@') a++;
        if (!ndone && g_bridge && a && *a) {
            u32 f = 0;
            for (const char *q = a + 1; *q >= '0' && *q <= '9'; q++) f = f * 10u + (u32)(*q - '0');
            if (g_bridge->frame_seq >= f) { ndone = 1; printf("[cheats] test: unlock NPCs %c\n", x[0]); ch_set(0x7A04u, x[0] == '1'); }
        }
    }
    /* test aid MKD_TEST_DISPLAY="<16:9 1|0>,<res index>,<full 1|0>@<frame>": as if changed on the DISPLAY page */
    static int done;
    const char *e;
    if (done || !g_bridge || !(e = getenv("MKD_TEST_DISPLAY"))) return;
    const char *at = e;
    while (*at && *at != '@') at++;
    u32 f = 0;
    if (!*at) return;
    for (const char *q = at + 1; *q >= '0' && *q <= '9'; q++) f = f * 10u + (u32)(*q - '0');
    if (g_bridge->frame_seq < f) return;
    done = 1;
    g_bridge->disp_wide = (u32)(e[0] == '1');
    g_bridge->disp_res = (u32)(e[2] - '0');
    g_bridge->disp_full = (u32)(e[4] == '1');
    printf("[display] test: %s\n", e);
    g_bridge->disp_seq++;
}

#define CH_FREECAM 0x7A03u                 /* pause menu FREE CAMERA row (menukreate.inc.c fc_patch_pause) */
static int g_fc_req;                      /* freecam.inc.c starts the free camera on the next frame */
#define CH_NPCS    0x7A04u          /* CHEATS > UNLOCK NPCS (roster.inc.c rs_set_npcs) */
#define CH_FATLIST 0x7A05u          /* GAMEPLAY > FATALITIES MENU (fatlist.inc.c g_fl_on) */
#define CH_LIST_OO 0x7A06u          /* choices OFF / ON */
static const char *g_ch_onoff[2] = { "OFF", "ON" };
/* GAME OPTIONS > EXTRAS (7th row, menu state EX_PAGE): launcher settings that mkd_pc switches live. The values live
 * in MkdBridge (opt_dumptex / opt_skipintro / opt_logaudio); a change bumps opt_seq, mkd_pc applies and saves them. */
#define EX_PAGE    0x38Bu
#define EX_DUMPTEX 0x7A07u          /* DUMP TEXTURES  (dump_textures) */
#define EX_SKIP    0x7A08u          /* SKIP INTRO     (skip_intro) */
#define EX_LOGSND  0x7A09u          /* LOG SOUNDS     (log_audio) */
static void ch_opt_changed(void)
{
    if (!g_bridge) return;
    g_bridge->opt_npcs = (u32)rs_npc_on();
    g_bridge->opt_fatlist = (u32)g_fl_on;
    g_bridge->opt_seq++;
}
static int ch_ours(u32 id) { return id >= CH_LIST && id <= 0x7A1Fu; }
static const char *g_ds_aspect[2] = { "16:9", "4:3" }, *g_ds_mode[2] = { "WINDOWED", "FULLSCREEN" };
static const char *g_ds_res[8];
static u32 ds_count(u32 id)
{
    if (id == DS_RES || id == DS_LIST_RES) return g_bridge ? mkd_disp_count((int)g_bridge->disp_wide) : 1u;
    return 2u;
}

static u32 __attribute__((cdecl, used)) ch_get(u32 id) ASM_NAME(ch_get);
static u32 __attribute__((cdecl, used)) ch_get(u32 id)
{
    if (id == CH_UNLOCK) return (u32)mkd_cheat_unlock_on();
    if (id == CH_AUTOF) return (u32)mkd_cheat_auto_fatality_on();
    if (id == CH_NPCS) return (u32)rs_npc_on();
    if (id == CH_FATLIST) return (u32)g_fl_on;
    if (!g_bridge) return 0;
    if (id == EX_DUMPTEX) return g_bridge->opt_dumptex ? 1u : 0u;
    if (id == EX_SKIP) return g_bridge->opt_skipintro ? 1u : 0u;
    if (id == EX_LOGSND) return g_bridge->opt_logaudio ? 1u : 0u;
    if (id == DS_ASPECT) return g_bridge->disp_wide ? 0u : 1u;
    if (id == DS_RES) return g_bridge->disp_res < ds_count(DS_RES) ? g_bridge->disp_res : 0u;
    if (id == DS_MODE) return g_bridge->disp_full ? 1u : 0u;
    return 0;
}

/* returns 0xC0DECAFE when the id was ours, else the value to pass on to the game's setter */
static u32 __attribute__((cdecl, used)) ch_set(u32 id, u32 v) ASM_NAME(ch_set);
static u32 __attribute__((cdecl, used)) ch_set(u32 id, u32 v)
{
    { static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_MENU") != 0; if (dbg && (id == 0x238Du || ch_ours(id) || (id >= 0x332Cu && id <= 0x3333u))) printf("[cheats] set %x = %x\n", id, v); }
    if (id == 0x238Du) {                      /* menu state: which options page to open */
        if (v == CH_PAGE) { g_ch_page = 1; printf("[cheats] opening the CHEATS page\n"); return 0x385u; }
        if (v == DS_PAGE) { g_ch_page = 2; printf("[display] opening the DISPLAY page\n"); return 0x385u; }
        if (v == EX_PAGE) { g_ch_page = 3; printf("[extras] opening the EXTRAS page\n"); return 0x385u; }
        if (v >= 0x385u && v <= 0x388u) g_ch_page = 0;
        return v;
    }
    if (!ch_ours(id)) return v;
    if (id == CH_FREECAM) { if (v) g_fc_req = 1; return 0xC0DECAFEu; }
    if (id == CH_NPCS || id == CH_FATLIST) {
        u32 on = v == 0xFFFFFFFFu ? 1u : v > 1u ? 0u : v;           /* NO / YES, OFF / ON wrap round */
        if (id == CH_NPCS) rs_set_npcs((int)on);
        else { g_fl_on = (int)on; printf("[fatlist] fatalities in the move list %s\n", on ? "on" : "off"); }
        ch_opt_changed();
        return 0xC0DECAFEu;
    }
    if ((id == EX_DUMPTEX || id == EX_SKIP || id == EX_LOGSND) && g_bridge) {
        u32 on = v == 0xFFFFFFFFu ? 1u : v > 1u ? 0u : v;           /* OFF / ON wrap round */
        if (id == EX_DUMPTEX) g_bridge->opt_dumptex = on;
        else if (id == EX_SKIP) g_bridge->opt_skipintro = on;
        else g_bridge->opt_logaudio = on;
        printf("[extras] %s %s\n", id == EX_DUMPTEX ? "dump textures" : id == EX_SKIP ? "skip intro" : "log sounds", on ? "on" : "off");
        ch_opt_changed();
        return 0xC0DECAFEu;
    }
    if ((id == DS_ASPECT || id == DS_RES || id == DS_MODE) && g_bridge) {
        u32 n = ds_count(id);
        if (v == 0xFFFFFFFFu) v = n - 1u;                  /* LEFT / RIGHT past the ends wrap round */
        else if (v >= n) v = 0;
        if (id == DS_ASPECT) {
            u32 wide = v == 0u;
            if (wide != g_bridge->disp_wide) {
                u32 h = mkd_disp_mode((int)g_bridge->disp_wide, g_bridge->disp_res)->h;
                g_bridge->disp_res = mkd_disp_nearest((int)wide, h);
                g_bridge->disp_wide = wide;
            }
        } else if (id == DS_RES) g_bridge->disp_res = v;
        else g_bridge->disp_full = v;
        const MkdDisplayMode *m = mkd_disp_mode((int)g_bridge->disp_wide, g_bridge->disp_res);
        printf("[display] %s, %ux%u, %s\n", g_bridge->disp_wide ? "16:9" : "4:3", m->w, m->h, g_bridge->disp_full ? "fullscreen" : "windowed");
        g_bridge->disp_seq++;
        return 0xC0DECAFEu;
    }
    int on = (int)(v & 1u);                   /* LEFT / RIGHT step past the ends: wrap between NO and YES */
    if (id == CH_UNLOCK && on != mkd_cheat_unlock_on()) { mkd_cheat_set_unlock(g_bridge, on, 0); ch_save(); }
    if (id == CH_AUTOF && on != mkd_cheat_auto_fatality_on()) { mkd_cheat_set_auto_fatality(g_bridge, on, 0); ch_save(); }
    return 0xC0DECAFEu;
}

static u32 __attribute__((cdecl, used)) ch_list(u32 id, u32 *out) ASM_NAME(ch_list);
static u32 __attribute__((cdecl, used)) ch_list(u32 id, u32 *out)
{
    if (id == CH_LIST_OO) { if (out) *out = (u32)g_ch_onoff; return 2; }
    if (id == DS_LIST_ASPECT) { if (out) *out = (u32)g_ds_aspect; return 2; }
    if (id == DS_LIST_MODE) { if (out) *out = (u32)g_ds_mode; return 2; }
    if (id == DS_LIST_RES) {
        int wide = !g_bridge || g_bridge->disp_wide;
        u32 n = mkd_disp_count(wide);
        for (u32 i = 0; i < n && i < 8u; i++) g_ds_res[i] = mkd_disp_mode(wide, i)->name;
        if (out) *out = (u32)g_ds_res;
        return n;
    }
    if (out) *out = (u32)g_ch_names;
    return 2;
}

/* get 0x157FC0 / set 0x158690 / choices 0x159760: push ebp; mov ebp, esp; sub esp, N (6 bytes) */
extern void ch_get_stub(void) ASM_NAME(ch_get_stub);
extern void ch_set_stub(void) ASM_NAME(ch_set_stub);
extern void ch_list_stub(void) ASM_NAME(ch_list_stub);
extern void ch_koffin_stub(void) ASM_NAME(ch_koffin_stub);
static int __attribute__((cdecl, used)) ch_unlock_now(void) ASM_NAME(ch_unlock_now);
static int __attribute__((cdecl, used)) ch_unlock_now(void) { return mkd_cheat_unlock_on(); }
__asm__(
    ".intel_syntax noprefix\n"
    "ch_get_stub:\n"
    "mov eax, [esp+4]\n"
    "cmp eax, 0x7A00\n jb 1f\n cmp eax, 0x7A1F\n ja 1f\n"
    "push ecx\n push eax\n call ch_get\n add esp, 4\n pop ecx\n ret 4\n"
    "1: push ebp\n mov ebp, esp\n sub esp, 0x10\n"
    XJMP("0x00157FC6")
    "ch_set_stub:\n"
    "push ecx\n"
    "push dword ptr [esp+12]\n push dword ptr [esp+12]\n call ch_set\n add esp, 8\n"
    "pop ecx\n"
    "cmp eax, 0xC0DECAFE\n jne 2f\n ret 8\n"
    "2: mov [esp+8], eax\n"
    "push ebp\n mov ebp, esp\n sub esp, 8\n"
    XJMP("0x00158696")
    "ch_list_stub:\n"
    "mov eax, [esp+4]\n"
    "cmp eax, 0x7A00\n jb 3f\n cmp eax, 0x7A1F\n ja 3f\n"
    "push ecx\n push dword ptr [esp+12]\n push eax\n call ch_list\n add esp, 8\n pop ecx\n ret 8\n"
    "3: push ebp\n mov ebp, esp\n sub esp, 0x20\n"
    XJMP("0x00159766")
    /* 0x1705D0(bits, n): is Krypt / Kontent item n unlocked (3 callers, all the profile's koffin bits)? */
    "ch_koffin_stub:\n"
    "call ch_unlock_now\n test eax, eax\n jz 4f\n mov eax, 1\n ret\n"
    "4: push ebp\n mov ebp, esp\n sub esp, 8\n"
    XJMP("0x001705D6")
    ".att_syntax prefix\n"
);

static void apply_cheat_menu(void)
{
    static const struct { u32 at; u8 sub; void (*to)(void); } h[] = {
        { 0x00157FC0u, 0x10, ch_get_stub }, { 0x00158690u, 0x08, ch_set_stub },
        { 0x00159760u, 0x20, ch_list_stub }, { 0x001705D0u, 0x08, ch_koffin_stub } };
    for (int i = 0; i < 4; i++) {
        const u8 *p = (const u8 *)h[i].at;
        if (p[0] != 0x55 || p[1] != 0x8B || p[2] != 0xEC || p[3] != 0x83 || p[4] != 0xEC || p[5] != h[i].sub) {
            printf("[cheats] unexpected code at %08x, cheats menu not installed\n", h[i].at);
            return;
        }
    }
    for (int i = 0; i < 4; i++) { patch_jmp(h[i].at, (void *)h[i].to); ((u8 *)h[i].at)[5] = 0x90; }
}
