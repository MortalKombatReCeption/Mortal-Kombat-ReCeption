#include "krnl_shim.h"
#include "ssf.h"
#include "tex_gl.h"
#include "audio_sdl.h"
#include "pselect_pc.h"
#include "recomp_gl.h"
#include "recomp_sfd.h"
#include "bugreport_pc.h"
#include "mods.h"
#include "texmod.h"
#include "kreate_pc.h"
#include "proc.h"
#include "ctl_route.h"
#include "../recomp/display_modes.h"
#include <SDL.h>
#include <SDL_opengl.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#endif
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

typedef struct {
    uint16_t wButtons;
    uint8_t  bAnalogButtons[8];
    int16_t  sThumbLX, sThumbLY, sThumbRX, sThumbRY;
} pc_pad_gp;

typedef struct {
    uint32_t dwPacketNumber;
    pc_pad_gp Gamepad;
} pc_pad_st;

/* Settings file written by mkd_launcher (mkd_launcher.json next to run.sh). Read from the
 * current folder by default, so ./run.sh uses the same settings as the launcher. */
static bool g_cfg_fullscreen;
static bool g_cfg_no_arenas;   /* launcher: Custom arenas off */
static unsigned g_cfg_res;     /* index into display_modes.h for the current aspect */
static char g_cfg_path[512] = "mkd_launcher.json";
static char g_ctl_cfg[2][CTL_KEYLEN] = { "auto", "auto" };
static char g_btn_cfg[16] = "auto";       /* "button_icons": auto | xbox | ps2 | gamecube */
static char g_ctl_cname[2][64];
static void cfg_str(const char *buf, const char *key, char *out, size_t cap)
{
    char k[64];
    snprintf(k, sizeof(k), "\"%s\"", key);
    const char *p = strstr(buf, k), *q;
    if (!p || !(p = strchr(p + strlen(k), ':')) || !(p = strchr(p, '"')) || !(q = strchr(p + 1, '"'))) return;
    size_t n = (size_t)(q - p - 1);
    if (n >= cap) n = cap - 1;
    memcpy(out, p + 1, n);
    out[n] = 0;
}

static int cfg_bool(const char *buf, const char *key)
{
    char k[64];
    snprintf(k, sizeof(k), "\"%s\"", key);
    const char *p = strstr(buf, k);
    if (!p) return -1;
    p = strchr(p + strlen(k), ':');
    if (!p) return -1;
    p++;
    while (*p == ' ' || *p == '\t') p++;
    if (*p == '"') p++;                     /* "true" in quotes too (RecompLauncher's settings write strings) */
    if (!strncmp(p, "true", 4)) return 1;
    if (!strncmp(p, "false", 5)) return 0;
    return -1;
}

static bool load_config(const char *path)
{
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    char buf[4096];
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
    buf[n] = 0;

    snprintf(g_cfg_path, sizeof(g_cfg_path), "%s", path);
    if (strstr(buf, "\"patched\"")) g_pc_cfg.patched = true;
    if (cfg_bool(buf, "widescreen") == 0) g_pc_cfg.widescreen = false;
    if (cfg_bool(buf, "fullscreen") == 1) g_cfg_fullscreen = true;
    /* Environment variables set by hand still win over the settings file. */
    if (cfg_bool(buf, "skip_intro") == 1) setenv("MKD_SKIP_INTRO", "1", 0);
    if (cfg_bool(buf, "dump_textures") == 1) setenv("MKD_DUMP_TEXTURES", "1", 0);
    if (cfg_bool(buf, "log_audio") == 1) setenv("MKD_AUDIO_LOG", "1", 0);
    if (cfg_bool(buf, "use_mods") == 0) setenv("MKD_NO_MODS", "1", 0);
    if (cfg_bool(buf, "custom_arenas") == 0) g_cfg_no_arenas = true;
    if (cfg_bool(buf, "unlock_npcs") == 1) setenv("MKD_UNLOCK_NPCS", "1", 0);
    if (cfg_bool(buf, "fatality_list") == 1) setenv("MKD_FATALITY_LIST", "1", 0);
    cfg_str(buf, "p1_device", g_ctl_cfg[0], sizeof g_ctl_cfg[0]);
    cfg_str(buf, "p2_device", g_ctl_cfg[1], sizeof g_ctl_cfg[1]);
    cfg_str(buf, "p1_device_name", g_ctl_cname[0], sizeof g_ctl_cname[0]);
    cfg_str(buf, "p2_device_name", g_ctl_cname[1], sizeof g_ctl_cname[1]);
    cfg_str(buf, "button_icons", g_btn_cfg, sizeof g_btn_cfg);
    const char *p = strstr(buf, "\"mkd_data\"");
    if (p) {
        p = strchr(p + 10, '"');
        if (p) {
            const char *q = strchr(p + 1, '"');
            if (q && q > p + 1 && (size_t)(q - p - 1) < sizeof(g_pc_cfg.mkd_data)) {
                memcpy(g_pc_cfg.mkd_data, p + 1, (size_t)(q - p - 1));
                g_pc_cfg.mkd_data[q - p - 1] = 0;
            }
        }
    }
    {   /* "resolution": "1920x1080" (GAME OPTIONS > DISPLAY); not in the list = the nearest height */
        unsigned w = 0, h = 0;
        const char *r = strstr(buf, "\"resolution\"");
        if (r && (r = strchr(r + 12, ':')) && (r = strchr(r, '"'))) sscanf(r + 1, "%ux%u", &w, &h);
        int wide = g_pc_cfg.widescreen;
        g_cfg_res = h ? mkd_disp_nearest(wide, h) : 0;
        for (unsigned i = 0; i < mkd_disp_count(wide); i++)
            if (mkd_disp_mode(wide, i)->w == w && mkd_disp_mode(wide, i)->h == h) g_cfg_res = i;
    }
    printf("[config] %s: %s, %s%s\n", path, g_pc_cfg.widescreen ? "16:9" : "4:3",
           g_cfg_fullscreen ? "fullscreen" : "windowed", getenv("MKD_SKIP_INTRO") ? ", skip intro" : "");
    return true;
}

/* GAME OPTIONS > DISPLAY: set "key": value in the settings file (kept as it is otherwise; the key is added if missing) */
static void cfg_set(char *buf, size_t cap, const char *key, const char *val)
{
    char k[64], tail[4096];
    snprintf(k, sizeof(k), "\"%s\"", key);
    char *p = strstr(buf, k), *v, *e;
    if (p && (v = strchr(p + strlen(k), ':'))) {
        v++;
        while (*v == ' ' || *v == '\t') v++;
        e = v;
        if (*e == '"') { e = strchr(e + 1, '"'); e = e ? e + 1 : v; }
        else while (*e && *e != ',' && *e != '\n' && *e != '\r' && *e != '}') e++;
        snprintf(tail, sizeof(tail), "%s", e);
        snprintf(v, cap - (size_t)(v - buf), "%s%s", val, tail);
    } else if ((p = strchr(buf, '{'))) {
        snprintf(tail, sizeof(tail), "%s", p + 1);
        snprintf(p + 1, cap - (size_t)(p + 1 - buf), "\n  %s: %s,%s", k, val, tail);
    }
}
static void cfg_save_display(int wide, unsigned res, int full)
{
    char buf[4096] = "{\n}\n", val[32];
    FILE *f = fopen(g_cfg_path, "rb");
    if (f) { size_t n = fread(buf, 1, sizeof(buf) - 1, f); buf[n] = 0; fclose(f); if (!strchr(buf, '{')) strcpy(buf, "{\n}\n"); }
    const MkdDisplayMode *m = mkd_disp_mode(wide, res);
    cfg_set(buf, sizeof(buf), "widescreen", wide ? "true" : "false");
    cfg_set(buf, sizeof(buf), "fullscreen", full ? "true" : "false");
    snprintf(val, sizeof(val), "\"%ux%u\"", m->w, m->h);
    cfg_set(buf, sizeof(buf), "resolution", val);
    if (!(f = fopen(g_cfg_path, "wb"))) { printf("[display] could not write %s\n", g_cfg_path); return; }
    fputs(buf, f);
    fclose(f);
}
static void cfg_save_options(int npcs, int fatlist, int dumptex, int skipintro, int logaudio)
{
    char buf[4096] = "{\n}\n";
    FILE *f = fopen(g_cfg_path, "rb");
    if (f) { size_t n = fread(buf, 1, sizeof(buf) - 1, f); buf[n] = 0; fclose(f); if (!strchr(buf, '{')) strcpy(buf, "{\n}\n"); }
    cfg_set(buf, sizeof(buf), "unlock_npcs", npcs ? "true" : "false");
    cfg_set(buf, sizeof(buf), "fatality_list", fatlist ? "true" : "false");
    cfg_set(buf, sizeof(buf), "dump_textures", dumptex ? "true" : "false");
    cfg_set(buf, sizeof(buf), "skip_intro", skipintro ? "true" : "false");
    cfg_set(buf, sizeof(buf), "log_audio", logaudio ? "true" : "false");
    if (!(f = fopen(g_cfg_path, "wb"))) { printf("[options] could not write %s\n", g_cfg_path); return; }
    fputs(buf, f);
    fclose(f);
    printf("[options] unlock_npcs %d, fatality_list %d, dump_textures %d, skip_intro %d, log_audio %d saved\n",
           npcs, fatlist, dumptex, skipintro, logaudio);
}
/* ---- Controls: which device is Player 1 / 2 (launcher Controls tab = "p1_device" / "p2_device" in mkd_launcher.json,
 * GAME OPTIONS > CONTROLLER SLOTS in game). Values: "auto", "keyboard" or a controller key (ctl_route.h); the
 * controller's name is kept as "p1_device_name" / "p2_device_name" so an unplugged choice can still be shown. */
static void cfg_save_ctl(void)
{
    char buf[4096] = "{\n}\n", v[96];
    FILE *f = fopen(g_cfg_path, "rb");
    if (f) { size_t n = fread(buf, 1, sizeof(buf) - 1, f); buf[n] = 0; fclose(f); if (!strchr(buf, '{')) strcpy(buf, "{\n}\n"); }
    static const char *k[2][2] = { { "p1_device", "p1_device_name" }, { "p2_device", "p2_device_name" } };
    for (int p = 0; p < 2; p++) {
        snprintf(v, sizeof v, "\"%s\"", g_ctl_cfg[p]);
        cfg_set(buf, sizeof(buf), k[p][0], v);
        snprintf(v, sizeof v, "\"%s\"", g_ctl_cname[p]);
        cfg_set(buf, sizeof(buf), k[p][1], v);
    }
    if (!(f = fopen(g_cfg_path, "wb"))) { printf("[input] could not write %s\n", g_cfg_path); return; }
    fputs(buf, f);
    fclose(f);
}
static void ctl_clean(char *d, size_t cap, const char *s, int upper)    /* no quotes / backslashes; the game's font: A-Z */
{
    size_t n = 0;
    for (; *s && n + 1 < cap; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\' || c < 32 || c > 126) c = ' ';
        if (upper && c >= 'a' && c <= 'z') c = (unsigned char)(c - 32);
        d[n++] = (char)c;
    }
    d[n] = 0;
}
/* ---- Button icons (launcher Controls tab "button_icons", GAME OPTIONS > CONTROLLER SLOTS > BUTTON ICONS): the PS2 /
 * GameCube pictures built into mkd_pc (texmod.c, button_themes.h) replace the button glyphs and menu icons live.
 * Automatic = by the type of Player 1's controller (keyboard = Xbox). */
static const char *g_btn_names[4] = { "auto", "xbox", "ps2", "gamecube" };
static int btn_setting(void)
{
    for (int i = 0; i < 4; i++) if (!strcmp(g_btn_cfg, g_btn_names[i])) return i;
    return 0;
}
static void btn_tick(MkdBridge *b, const int src[4])
{
    static uint32_t seen;
    static int shown = -1;
    if (b->btn_seq != seen) {
        seen = b->btn_seq;
        if (b->btn_req < 4) {
            snprintf(g_btn_cfg, sizeof g_btn_cfg, "%s", g_btn_names[b->btn_req]);
            char buf[4096] = "{\n}\n", v[32];
            FILE *f = fopen(g_cfg_path, "rb");
            if (f) { size_t n = fread(buf, 1, sizeof(buf) - 1, f); buf[n] = 0; fclose(f); if (!strchr(buf, '{')) strcpy(buf, "{\n}\n"); }
            snprintf(v, sizeof v, "\"%s\"", g_btn_cfg);
            cfg_set(buf, sizeof(buf), "button_icons", v);
            if ((f = fopen(g_cfg_path, "wb"))) { fputs(buf, f); fclose(f); }
            printf("[buttons] button icons: %s (saved)\n", g_btn_cfg);
        }
    }
    int set = btn_setting(), want = set, ps[2];
    for (int p = 0; p < 2; p++) { ps[p] = src[p] >= 0 ? pc_input_slot_style(src[p]) : 1; if (ps[p] < 1) ps[p] = 1; }
    if (!want) want = ps[0];
    if (want < 1) want = 1;
    /* Automatic with two kinds of controllers: each player's half of the controller screen, and the pause menu of
     * whoever paused, show that player's icons */
    int pp = b->btn_pause_port < 2u ? (int)b->btn_pause_port : -1;
    recomp_gl_player_icons(!set && ps[0] != ps[1], ps[0] - 1, ps[1] - 1, pp);
    b->ctl_screen = (uint32_t)recomp_gl_ctl_screen();
    b->btn_setting = (uint32_t)set;
    b->btn_have = (texmod_theme_available(1) ? 4u : 0u) | (texmod_theme_available(2) ? 8u : 0u);
    b->btn_shown = (uint32_t)want;
    if (want != shown) {
        shown = want;
        texmod_theme_set(want - 1);
        recomp_gl_retheme();
        printf("[buttons] showing %s button icons\n", g_btn_names[want]);
    }
}

/* every frame: menu changes, the choice list for the menu, and the device of each game port */
static void ctl_tick(MkdBridge *b, int src[4])
{
    static char lkey[8][CTL_KEYLEN], lname[8][64];
    static uint32_t seen;
    static int logged = -1;
    char keys[4][CTL_KEYLEN], names[4][64];
    for (int s = 0; s < 4; s++) { keys[s][0] = names[s][0] = 0; pc_input_slot_key(s, keys[s], CTL_KEYLEN, names[s], 64); }
    if (b->ctl_seq != seen) {                              /* GAME OPTIONS > CONTROLLER SLOTS */
        seen = b->ctl_seq;
        for (int p = 0; p < 2; p++) {
            uint32_t i = b->ctl_req[p];
            if (i >= b->ctl_n || i >= 8) continue;
            snprintf(g_ctl_cfg[p], CTL_KEYLEN, "%s", lkey[i]);
            if (i >= 2) ctl_clean(g_ctl_cname[p], 64, lname[i], 0); else g_ctl_cname[p][0] = 0;
        }
        cfg_save_ctl();
        printf("[input] controller slots: player 1 = %s, player 2 = %s (saved)\n", g_ctl_cfg[0], g_ctl_cfg[1]);
    }
    /* the list: AUTOMATIC, KEYBOARD, connected controllers, then chosen ones that are unplugged */
    uint32_t n = 0;
    snprintf(lkey[n], CTL_KEYLEN, "auto"); snprintf(lname[n++], 64, "Automatic");
    snprintf(lkey[n], CTL_KEYLEN, "keyboard"); snprintf(lname[n++], 64, "Keyboard");
    for (int s = 0; s < 4 && n < 8; s++) {
        if (!keys[s][0]) continue;
        int dup = 0, same = 0;
        for (int t = 0; t < 4; t++) if (keys[t][0] && !strcmp(names[t], names[s])) { same++; if (t < s) dup++; }
        snprintf(lkey[n], CTL_KEYLEN, "%s", keys[s]);
        if (same > 1) snprintf(lname[n++], 64, "%.56s %d", names[s], dup + 1); else snprintf(lname[n++], 64, "%s", names[s]);
    }
    for (int p = 0; p < 2 && n < 8; p++) {
        int have = 0;
        for (uint32_t i = 0; i < n; i++) if (!strcmp(lkey[i], g_ctl_cfg[p])) have = 1;
        if (have) continue;
        snprintf(lkey[n], CTL_KEYLEN, "%s", g_ctl_cfg[p]);
        snprintf(lname[n++], 64, "%.48s (unplugged)", g_ctl_cname[p][0] ? g_ctl_cname[p] : "Controller");
    }
    for (uint32_t i = 0; i < n; i++) {
        char up[40];
        ctl_clean(up, sizeof up, lname[i], 1);
        if (strcmp(b->ctl_names[i], up)) memcpy(b->ctl_names[i], up, sizeof up);
    }
    b->ctl_n = n;
    for (int p = 0; p < 2; p++) {
        uint32_t sel = 0;
        for (uint32_t i = 0; i < n; i++) if (!strcmp(lkey[i], g_ctl_cfg[p])) sel = i;
        b->ctl_sel[p] = sel;
    }
    ctl_route(g_ctl_cfg[0], g_ctl_cfg[1], keys, src);
    int sig = 0;
    for (int p = 0; p < 4; p++) sig = sig * 7 + src[p] + 3;
    if (sig != logged) {
        logged = sig;
        for (int p = 0; p < 2; p++)
            printf("[input] Player %d: %s\n", p + 1, src[p] == CTL_KB ? "keyboard" : src[p] >= 0 ? names[src[p]] : "none");
    }    btn_tick(b, src);
}

/* window size / fullscreen for a display mode; fullscreen = the screen switched to that mode (the nearest one it has) */
static void disp_apply(SDL_Window *win, int wide, unsigned res, int full, bool hidden)
{
    const MkdDisplayMode *m = mkd_disp_mode(wide, res);
    g_pc_cfg.widescreen = wide;
    recomp_gl_set_aspect(wide ? 16.0f / 9.0f : 4.0f / 3.0f);
    if (full && !hidden) {
        SDL_DisplayMode want = { 0, m->w, m->h, 0, 0 }, got;
        int di = SDL_GetWindowDisplayIndex(win);
        if (di >= 0 && SDL_GetClosestDisplayMode(di, &want, &got)) {
            SDL_SetWindowFullscreen(win, 0);
            SDL_SetWindowDisplayMode(win, &got);
            SDL_SetWindowFullscreen(win, SDL_WINDOW_FULLSCREEN);
            printf("[display] fullscreen %dx%d (asked %ux%u)\n", got.w, got.h, m->w, m->h);
        } else {
            SDL_SetWindowFullscreen(win, SDL_WINDOW_FULLSCREEN_DESKTOP);
            printf("[display] fullscreen at the desktop size (no %ux%u mode)\n", m->w, m->h);
        }
    } else {
        if (SDL_GetWindowFlags(win) & SDL_WINDOW_FULLSCREEN) SDL_SetWindowFullscreen(win, 0);
        SDL_SetWindowSize(win, m->w, m->h);
        SDL_SetWindowPosition(win, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED);
        printf("[display] window %ux%u%s\n", m->w, m->h, full ? " (fullscreen is not used for a hidden window)" : "");
    }
}

static uint32_t rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void load_legal_screen(pc_texture *left_tex, pc_texture *right_tex)
{
    char path[600];
    pc_translate_xbox_path("D:\\art\\attract.ssf", path, sizeof(path));
    ssf_archive ssf;
    if (!ssf_load(path, &ssf)) return;

    uint32_t sec_sz = 0;
    const uint8_t *sec = ssf_chunk(&ssf, 0, &sec_sz);
    if (sec && sec_sz >= 0x40 && memcmp(sec, " CES", 4) == 0 && rd32(sec + 0x10) >= 2) {
        uint32_t o0 = rd32(sec + 0x20), s0 = rd32(sec + 0x24);
        uint32_t o1 = rd32(sec + 0x30), s1 = rd32(sec + 0x34);
        if (o0 + s0 <= sec_sz) tex_gl_load_midway(sec + o0, s0, true, left_tex);
        if (o1 + s1 <= sec_sz) tex_gl_load_midway(sec + o1, s1, true, right_tex);
    }
    ssf_free(&ssf);
}

/* the shared memory mkd_recomp made: /dev/shm file on Linux, named mapping Local\<name> on Windows */
static MkdBridge *map_bridge(void)
{
#ifdef _WIN32
    char name[128];
    const char *base = strrchr(MKD_BRIDGE_PATH, '/');
    snprintf(name, sizeof name, "Local\\%s", base ? base + 1 : MKD_BRIDGE_PATH);
    HANDLE m = OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, name);
    if (!m) return NULL;
    MkdBridge *p = (MkdBridge *)MapViewOfFile(m, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(MkdBridge));
    CloseHandle(m);
    if (p && p->magic == MKD_BRIDGE_MAGIC) return p;
    if (p) UnmapViewOfFile(p);
    return NULL;
#else
    int fd = open(MKD_BRIDGE_PATH, O_RDWR);
    if (fd < 0) return NULL;
    void *p = mmap(NULL, sizeof(MkdBridge), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (p != MAP_FAILED && ((MkdBridge *)p)->magic == MKD_BRIDGE_MAGIC) return (MkdBridge *)p;
    if (p != MAP_FAILED) munmap(p, sizeof(MkdBridge));
    return NULL;
#endif
}

/* Keyboard keys that copy a controller. Steam Input's desktop layout (Steam Deck, or any pad used in a game
 * Steam doesn't know) turns the d-pad into arrow keys, A into Enter and B into Escape: exactly our keyboard
 * keys. With one controller the keyboard is player 2, so every press arrived twice and menus moved two steps.
 * A key is ignored while it is held if it went down within 100 ms of a controller pressing the same button;
 * after 6 such copies in a row the keyboard is ignored while a controller is plugged in.
 * Bits: d-pad / Start / Back / sticks as in wButtons, A 0x1000, B 0x2000, X..RT 1 << 16..21. */
#define KM_X (1u << 16)
#define KM_Y (1u << 17)
#define KM_BLK (1u << 18)
#define KM_WHT (1u << 19)
#define KM_LT (1u << 20)
#define KM_RT (1u << 21)
static const struct { SDL_Scancode k; uint32_t bits; } g_kmap[] = {
    { SDL_SCANCODE_UP, 0x0001 }, { SDL_SCANCODE_DOWN, 0x0002 }, { SDL_SCANCODE_LEFT, 0x0004 }, { SDL_SCANCODE_RIGHT, 0x0008 },
    { SDL_SCANCODE_RETURN, 0x1010 }, { SDL_SCANCODE_SPACE, 0x0010 }, { SDL_SCANCODE_Z, 0x1000 },
    { SDL_SCANCODE_ESCAPE, 0x2000 }, { SDL_SCANCODE_X, 0x2000 }, { SDL_SCANCODE_C, KM_X }, { SDL_SCANCODE_V, KM_Y },
    { SDL_SCANCODE_S, KM_BLK }, { SDL_SCANCODE_A, KM_WHT }, { SDL_SCANCODE_Q, KM_LT }, { SDL_SCANCODE_E, KM_RT },
    { SDL_SCANCODE_BACKSPACE, 0x0020 }, { SDL_SCANCODE_TAB, 0x0080 }, { SDL_SCANCODE_GRAVE, 0x0040 },   /* Tab = R3, ` = L3 (select pages) */
};
#define KMAP_N (sizeof(g_kmap) / sizeof(g_kmap[0]))

static uint32_t pad_bits(const pc_pad_st *g)
{
    uint32_t b = g->Gamepad.wButtons & 0x0FFFu;
    static const uint32_t ab[8] = { 0x1000, 0x2000, KM_X, KM_Y, KM_BLK, KM_WHT, KM_LT, KM_RT };
    for (int i = 0; i < 8; i++) if (g->Gamepad.bAnalogButtons[i] >= 0x40) b |= ab[i];
    return b;
}

/* which keyboard keys may play: bit i = g_kmap[i] */
static uint32_t kb_allowed(const uint8_t *ks, uint32_t pad_now, int n_pads)
{
    static uint32_t pad_was, pad_edge[22], key_edge[KMAP_N], was, shadow, checked;
    static int copies;          /* keyboard presses in a row that were copies of a controller press */
    uint32_t now = SDL_GetTicks() | 1u;
    for (int b = 0; b < 22; b++)
        if ((pad_now & ~pad_was) & (1u << b)) pad_edge[b] = now;
    pad_was = pad_now;
    uint32_t ok = 0;
    for (unsigned i = 0; i < KMAP_N; i++) {
        uint32_t m = 1u << i;
        if (!ks[g_kmap[i].k]) { was &= ~m; shadow &= ~m; checked &= ~m; continue; }
        if (!(was & m)) { key_edge[i] = now; was |= m; }
        if (n_pads > 0 && !(shadow & m)) {
            for (int b = 0; b < 22; b++) {
                if (!(g_kmap[i].bits & (1u << b)) || !pad_edge[b]) continue;
                uint32_t d = pad_edge[b] > key_edge[i] ? pad_edge[b] - key_edge[i] : key_edge[i] - pad_edge[b];
                if (d < 100) { shadow |= m; break; }
            }
        }
        if (!(checked & m) && (shadow & m || now - key_edge[i] >= 100)) {   /* a press is judged once */
            checked |= m;
            if (!(shadow & m)) copies = 0;
            else if (++copies == 6)
                fprintf(stderr, "[input] the keyboard copies the controller (Steam Input?): keyboard keys are "
                                "ignored while a controller is plugged in\n");
        }
        if (!(shadow & m) && !(n_pads > 0 && (copies >= 6 || now - key_edge[i] < 40))) ok |= m;   /* 40 ms: room for a late controller press */
    }
    return ok;
}

int main(int argc, char **argv)
{
    recomp_movie_tex_fn = recomp_loop_movie_tex;    /* main-menu movies (recomp_sfd.c) */
    bool recomp_mode = false, have_cfg = false;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--recomp") == 0) recomp_mode = true;
        if (strcmp(argv[i], "--config") == 0 && i + 1 < argc) {
            have_cfg = load_config(argv[++i]);
        }
    }
    if (!have_cfg) load_config("mkd_launcher.json");

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--dump-audio") == 0) {
            /* --dump-audio [--out <dir>] [bank ...]  (no banks = everything, ~2.7 GB) */
            const char *out = "dump/audio";
            const char *only[64];
            int n_only = 0;
            for (int k = i + 1; k < argc; k++) {
                if (strcmp(argv[k], "--out") == 0 && k + 1 < argc) out = argv[++k];
                else if (argv[k][0] != '-' && n_only < 64) only[n_only++] = argv[k];
            }
            if (strncmp(out, "dump/", 5) == 0) mkdir("dump", 0755);
            if (n_only == 0) printf("[dump-audio] dumping every bank: this needs about 2.7 GB of disk space\n");
            return pc_audio_dump_all(out, only, n_only);
        }
    }

    if (mods_vanilla()) {
        printf("[mods] vanilla mode: mods are switched off (launcher \"Use mods\" / MKD_NO_MODS)\n");
    } else {
        int nm = mods_scan(NULL);
        printf("[mods] %d mod(s) found, %d enabled\n", nm, mods_enabled_count());
        for (int i = 0; i < nm; i++) {
            ModInfo *m = mods_get(i);
            printf("[mods]   %s %s (%s%s%s)\n", m->enabled ? "[on] " : "[off]", m->id, m->name,
                   m->version[0] ? " v" : "", m->version);
            if (m->wanted && !m->enabled)
                printf("[mods]        not loaded: it needs the mod \"%s\", which is not installed or is switched off\n", m->missing);
        }
    }
    const char *hl_mode = getenv("MKD_HEADLESS");
    if (hl_mode) {
        SDL_setenv("SDL_AUDIODRIVER", "dummy", 1);
    }
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_GAMECONTROLLER) != 0) {
        fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }

    int win_w = mkd_disp_mode(g_pc_cfg.widescreen, g_cfg_res)->w;
    int win_h = mkd_disp_mode(g_pc_cfg.widescreen, g_cfg_res)->h;
    char title[128];
    snprintf(title, sizeof(title), "Mortal Kombat: ReCeption (%s%s)",
             g_pc_cfg.patched ? "Patched, " : "",
             g_pc_cfg.widescreen ? "16:9" : "4:3");

    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 1);
    SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
    /* 24-bit depth like the Xbox's Z24S8. SDL's default is 16 bits, which made close layers z-fight at fight-camera
     * distance (DA Shang Tsung's sash over his robe, user report Dec 27; the headless harness has 24 bits) */
    SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 24);

    Uint32 win_flags = SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE;
    if (hl_mode) win_flags |= SDL_WINDOW_HIDDEN;
    SDL_Window *win = SDL_CreateWindow(
        title, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
        win_w, win_h, win_flags);
    if (!win) {                                      /* no 24-bit depth on this system: take what SDL gives */
        SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 16);
        win = SDL_CreateWindow(title, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, win_w, win_h, win_flags);
    }
    if (!win) {
        fprintf(stderr, "SDL_CreateWindow failed: %s\n", SDL_GetError());
        SDL_Quit();
        return 1;
    }
    SDL_GLContext gl = SDL_GL_CreateContext(win);
    { int db = 0; SDL_GL_GetAttribute(SDL_GL_DEPTH_SIZE, &db); printf("[gl] depth buffer %d bits\n", db); }
    if (g_cfg_fullscreen && !hl_mode) disp_apply(win, g_pc_cfg.widescreen, g_cfg_res, 1, false);
    recomp_gl_set_aspect(g_pc_cfg.widescreen ? 16.0f / 9.0f : 4.0f / 3.0f);
    SDL_GL_SetSwapInterval(getenv("MKD_NO_FPS_CAP") ? 0 : 1);
    {   /* Windows without a graphics driver (e.g. a VM without 3D) falls back to Microsoft's software OpenGL 1.1
         * ("GDI Generic"): textures come out as white boxes. Say so instead of showing a broken picture. */
        const char *gr = (const char *)glGetString(GL_RENDERER), *gv = (const char *)glGetString(GL_VERSION);
        if (gr && strstr(gr, "GDI Generic") && !hl_mode)
            SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_WARNING, "Mortal Kombat: ReCeption",
                "No graphics driver with OpenGL was found (Windows is using its basic software renderer, "
                "\"GDI Generic\").\n\nThe game will show white boxes instead of pictures. Install the driver for "
                "your graphics card (in a virtual machine: turn on 3D acceleration and install the guest "
                "additions), then start the game again.", win);
    }
    pc_input_init();

    pc_texture legal_l = {0}, legal_r = {0};
    load_legal_screen(&legal_l, &legal_r);
    pc_pselect_init();
    char bgm_path[600];
    pc_translate_xbox_path("D:\\sndsxbox\\shell_music.msx", bgm_path, sizeof(bgm_path));
    if (!recomp_mode) pc_audio_init(bgm_path);

    mkd_proc recomp_pid = 0;
    MkdBridge *bridge = NULL;
    if (recomp_mode) {
        bugreport_pc_init_logging();     /* stdout/stderr of both processes -> bugreports/last_run.log */
        {   const char *gr = (const char *)glGetString(GL_RENDERER), *gv = (const char *)glGetString(GL_VERSION);
            fprintf(stderr, "[pc] OpenGL: %s / %s\n", gv ? gv : "?", gr ? gr : "?"); }
        bugreport_pc_install_handlers(); /* F12 / SIGUSR1 bug reports, crash reports */
        mods_export_env();
        if (g_cfg_no_arenas) setenv("MKD_MOD_ARENAS", "", 1);
        {   char dv[32];   /* display settings for the recomp (GAME OPTIONS > DISPLAY, the game's 16:9 flag) */
            snprintf(dv, sizeof(dv), "%d,%u,%d", g_pc_cfg.widescreen ? 1 : 0, g_cfg_res, g_cfg_fullscreen ? 1 : 0);
            setenv("MKD_DISPLAY", dv, 1); }
        texmod_arena_images();
        texmod_init();
        unlink(MKD_BRIDGE_PATH);
        recomp_pid = proc_spawn_recomp();
        /* Wait while mkd_recomp is alive (slow disks: up to 30 s); stop as soon as it exits. */
        int recomp_exited = 0, recomp_code = 0, recomp_sig = 0;
        for (int tries = 0; tries < 1500 && !bridge; tries++) {
            if (!recomp_pid || proc_poll(recomp_pid, 0, &recomp_code, &recomp_sig)) { recomp_exited = 1; break; }
            bridge = map_bridge();
            if (bridge) { bridge->pc_attached = 1; break; }
            SDL_Delay(20);
        }
        if (!bridge) {
            SDL_Delay(300);   /* let the log thread pass on mkd_recomp's own error message */
            if (!recomp_exited)
                fprintf(stderr, "[pc] ERROR: mkd_recomp did not create %s within 30 s\n", MKD_BRIDGE_PATH);
            else if (!recomp_pid)
                fprintf(stderr, "[pc] ERROR: could not start mkd_recomp\n");
            else if (recomp_sig)
                fprintf(stderr, "[pc] ERROR: mkd_recomp crashed during startup (signal %d, code 0x%x)\n", recomp_sig, recomp_code);
            else
                fprintf(stderr, "[pc] ERROR: mkd_recomp quit during startup (exit code %d)%s\n", recomp_code,
                        recomp_code == 127 ? ": could not start it (32-bit loader missing?)" : "");
            fflush(stderr);
            SDL_Delay(300);
            if (!hl_mode) {
                char msg[600];
                snprintf(msg, sizeof(msg), "The game could not start.\n\nSee bugreports/last_run.log in the game "
                                           "folder for details. Most common cause: the game files are missing "
                                           "(extract your Xbox ISO in the launcher first).");
                SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Mortal Kombat: ReCeption", msg, win);
            }
            if (recomp_pid && !recomp_exited) proc_signal(recomp_pid, PROC_KILL);
            return 1;
        }
        bugreport_pc_attach(bridge, recomp_pid, win, hl_mode != NULL);
    }
    const char *br_at_env = getenv("MKD_BUGREPORT_AT"); /* test aid: request a report at this frame */
    uint32_t br_at = br_at_env ? (uint32_t)strtoul(br_at_env, NULL, 0) : 0;

    uint32_t start_ms = SDL_GetTicks();
    bool in_pselect = false;
    bool running = true, want_shot = false;
    const char *sa = getenv("MKD_SHOT_AT");            /* test aid: press F6 at this frame */
    uint32_t shot_at = sa ? (uint32_t)strtoul(sa, NULL, 0) : 0;
    while (running) {
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) running = false;
            if (ev.type == SDL_KEYDOWN && !in_pselect) in_pselect = true;
            if (ev.type == SDL_KEYDOWN && !ev.key.repeat &&
                (ev.key.keysym.scancode == SDL_SCANCODE_F11 ||
                 (ev.key.keysym.scancode == SDL_SCANCODE_RETURN && (ev.key.keysym.mod & KMOD_ALT)))) {
                bool fs = (SDL_GetWindowFlags(win) & SDL_WINDOW_FULLSCREEN) != 0;
                g_cfg_fullscreen = !fs;
                disp_apply(win, g_pc_cfg.widescreen, g_cfg_res, g_cfg_fullscreen, hl_mode != NULL);
                if (recomp_mode && bridge) bridge->disp_full = g_cfg_fullscreen;   /* the DISPLAY page shows it */
                if (recomp_mode) cfg_save_display(g_pc_cfg.widescreen, g_cfg_res, g_cfg_fullscreen);
                continue;
            }
            if (recomp_mode && ev.type == SDL_KEYDOWN && ev.key.keysym.scancode == SDL_SCANCODE_F12 && !ev.key.repeat)
                bugreport_pc_request("manual");
            if (ev.type == SDL_KEYDOWN && ev.key.keysym.scancode == SDL_SCANCODE_F6 && !ev.key.repeat) want_shot = true;
            pc_input_poll_event(&ev);
        }

        pc_pad_st pst = {0};
        uint32_t btn = 0;
        uint8_t lt = 0, rt = 0;
        if (pc_XInputGetState(0, &pst) == 0) {
            btn = pst.Gamepad.wButtons;
            if (pst.Gamepad.bAnalogButtons[0] >= 0x40) btn |= 0x1000; /* A */
            if (pst.Gamepad.bAnalogButtons[1] >= 0x40) btn |= 0x2000; /* B */
            lt = pst.Gamepad.bAnalogButtons[6];
            rt = pst.Gamepad.bAnalogButtons[7];
            if (!in_pselect && (btn || lt >= 0x40 || rt >= 0x40)) in_pselect = true;
        }
        /* Keyboard fallback for playing without controller */
        uint8_t kb_x = 0, kb_y = 0, kb_blk = 0, kb_wht = 0;
        uint32_t kbtn = 0;          /* keyboard-only state (one virtual pad) */
        uint8_t klt = 0, krt = 0;
        const uint8_t *ks = SDL_GetKeyboardState(NULL);
        {   /* arrows, Enter = Start + A, Space = Start, Z = A, Escape / X = B, C = X, V = Y, S = Black, A = White,
             * Q / E = triggers, Backspace = Back, Tab = R3 (select screen pages); keys that copy a controller are
             * dropped (kb_allowed) */
            uint32_t pad_now = 0;
            for (uint32_t port = 0; port < 4; port++) {
                pc_pad_st g = {0};
                if (pc_XInputGetState(port, &g) == 0) pad_now |= pad_bits(&g);
            }
            uint32_t ok = kb_allowed(ks, pad_now, pc_input_pad_count());
            for (unsigned i = 0; i < KMAP_N; i++) {
                if (!(ok & (1u << i))) continue;
                uint32_t b = g_kmap[i].bits;
                kbtn |= b & 0xFFFFu;
                if (b & KM_X) kb_x = 0xFF;
                if (b & KM_Y) kb_y = 0xFF;
                if (b & KM_BLK) kb_blk = 0xFF;
                if (b & KM_WHT) kb_wht = 0xFF;
                if (b & KM_LT) klt = 0xFF;
                if (b & KM_RT) krt = 0xFF;
            }
        }
        if (ks[SDL_SCANCODE_F1])     kbtn |= 0x00010000u; /* Debug cheat: Unlock Everything */
        if (ks[SDL_SCANCODE_F2])     kbtn |= 0x00020000u; /* Debug cheat: Toggle Auto-Fatalities */
        btn |= kbtn;                /* combined pad0+keyboard, for the legacy viewer */
        if (klt) lt = klt;
        if (krt) rt = krt;

        if (recomp_mode && bridge) {
            bridge->pc_attached = 1;
            if (!bugreport_pc_tick(bridge->sfd_req_seq != bridge->sfd_ack_seq)) { running = false; continue; }
            kreate_pc_tick(bridge);
            if (br_at && bridge->frame_seq >= br_at) { br_at = 0; bugreport_pc_request("manual"); }
            /* Player assignment (ctl_route.c): launcher Controls tab / GAME OPTIONS > CONTROLLER SLOTS choose a device
             * per player; "auto" for both = the old rules:
             *   0 controllers  -> keyboard is Player 1
             *   1 controller   -> controller is Player 1, keyboard is Player 2
             *   2+ controllers -> controllers are Players 1..N, keyboard does not play
             * (F1/F2 debug cheat keys always stay on port 0; they are not game buttons.) */
            int src[4];
            ctl_tick(bridge, src);
            pc_input_set_p1(src[0] >= 0 ? src[0] : -1);
            uint32_t connected = 1u; /* port 0 always present, like a pad in slot 1 */
            for (int port = 0; port < 4; port++) {
                pc_pad_st gp = {0};
                bridge->pad_buttons[port] = 0;
                memset(bridge->pad_analog[port], 0, 8);
                bridge->pad_lx[port] = bridge->pad_ly[port] = 0;
                bridge->pad_rx[port] = bridge->pad_ry[port] = 0;
                if (src[port] >= 0 && pc_XInputGetState((uint32_t)src[port], &gp) == 0) {
                    connected |= 1u << port;
                    bridge->pad_buttons[port] = gp.Gamepad.wButtons;
                    memcpy(bridge->pad_analog[port], gp.Gamepad.bAnalogButtons, 8);
                    bridge->pad_lx[port] = gp.Gamepad.sThumbLX;
                    bridge->pad_ly[port] = gp.Gamepad.sThumbLY;
                    bridge->pad_rx[port] = gp.Gamepad.sThumbRX;
                    bridge->pad_ry[port] = gp.Gamepad.sThumbRY;
                }
                if (src[port] == CTL_KB) {
                    connected |= 1u << port;
                    bridge->pad_buttons[port] |= kbtn & 0xFFFFu;
                    if (kbtn & 0x1000) bridge->pad_analog[port][0] = 0xFF;
                    if (kbtn & 0x2000) bridge->pad_analog[port][1] = 0xFF;
                    if (kb_x)   bridge->pad_analog[port][2] = kb_x;
                    if (kb_y)   bridge->pad_analog[port][3] = kb_y;
                    if (kb_blk) bridge->pad_analog[port][4] = kb_blk;
                    if (kb_wht) bridge->pad_analog[port][5] = kb_wht;
                    if (klt > bridge->pad_analog[port][6]) bridge->pad_analog[port][6] = klt;
                    if (krt > bridge->pad_analog[port][7]) bridge->pad_analog[port][7] = krt;
                }
            }
            bridge->pad_buttons[0] |= kbtn & 0x00030000u; /* F1 / F2 debug cheats */
            {   /* free camera keys (src/recomp/freecam.inc.c) */
                static const struct { SDL_Scancode k; uint32_t b; } fc[] = {
                    { SDL_SCANCODE_F3, 0x00100000u }, { SDL_SCANCODE_F4, 0x00200000u }, { SDL_SCANCODE_F5, 0x00400000u },
                    { SDL_SCANCODE_W, 0x00800000u }, { SDL_SCANCODE_S, 0x01000000u }, { SDL_SCANCODE_A, 0x02000000u }, { SDL_SCANCODE_D, 0x04000000u },
                    { SDL_SCANCODE_UP, 0x08000000u }, { SDL_SCANCODE_DOWN, 0x10000000u }, { SDL_SCANCODE_LEFT, 0x20000000u }, { SDL_SCANCODE_RIGHT, 0x40000000u },
                    { SDL_SCANCODE_LSHIFT, 0x80000000u } };
                for (size_t i = 0; i < sizeof(fc) / sizeof(fc[0]); i++) if (ks[fc[i].k]) bridge->pad_buttons[0] |= fc[i].b;
            }
            bridge->pad_connected = connected;
            if (bridge->sfd_req_seq != bridge->sfd_ack_seq) {
                if (hl_mode) {
                    if (!recomp_sfd_skip_intro(bridge->sfd_path))
                        printf("[movie] %s: not played (headless)\n", bridge->sfd_path);
                    bridge->sfd_result = 1;
                    bridge->sfd_ack_seq = bridge->sfd_req_seq;
                    continue;
                }
                pc_audio_shutdown();
                for (int ai = 0; ai < MKD_MAX_ACTIVE_SFX; ai++) bridge->sfx_active_ids[ai] = 0u;
                int r = recomp_sfd_play(win, bridge->sfd_path, 0);
                if (r < 0) {
                    running = 0;
                    bridge->sfd_result = 1;
                } else {
                    bridge->sfd_result = (uint32_t)r;
                }
                bridge->sfd_ack_seq = bridge->sfd_req_seq;
                continue;
            }
            pc_audio_process_bridge(bridge);
            {   /* GAME OPTIONS > DISPLAY changed something */
                static uint32_t disp_seen;
                if (bridge->disp_seq != disp_seen) {
                    disp_seen = bridge->disp_seq;
                    int wide = bridge->disp_wide != 0, full = bridge->disp_full != 0;
                    unsigned res = bridge->disp_res < mkd_disp_count(wide) ? bridge->disp_res : 0u;
                    disp_apply(win, wide, res, full, hl_mode != NULL);
                    g_cfg_res = res; g_cfg_fullscreen = full;
                    cfg_save_display(wide, res, full);
                }
            }
            {   /* GAME OPTIONS > CHEATS > UNLOCK NPCS / GAMEPLAY > FATALITIES MENU = launcher settings too */
                static uint32_t opt_seen;
                if (bridge->opt_seq != opt_seen) {
                    opt_seen = bridge->opt_seq;
                    int dt = bridge->opt_dumptex != 0, si = bridge->opt_skipintro != 0, la = bridge->opt_logaudio != 0;
                    texmod_set_dump(dt);                              /* GAME OPTIONS > EXTRAS: live */
                    setenv("MKD_SKIP_INTRO", si ? "1" : "0", 1);
                    audio_set_log(la);
                    cfg_save_options(bridge->opt_npcs != 0, bridge->opt_fatlist != 0, dt, si, la);
                }
            }
            if (bridge->frame_seq != bridge->ack_seq) {
                int cur_w, cur_h;
                SDL_GetWindowSize(win, &cur_w, &cur_h);
                recomp_render_frame(bridge, cur_w, cur_h);
                if (shot_at && bridge->frame_seq >= shot_at) { shot_at = 0; want_shot = true; }
                if (want_shot) {    /* F6: screenshots/<time>.png */
                    char sp[64];
                    time_t t = time(NULL);
                    static int n;
                    want_shot = false;
                    mkdir("screenshots", 0755);
                    size_t l = strftime(sp, sizeof(sp), "screenshots/%Y-%m-%d_%H-%M-%S", localtime(&t));
                    snprintf(sp + l, sizeof(sp) - l, "_%d.png", ++n);
                    uint8_t *px = malloc((size_t)cur_w * cur_h * 3);
                    if (px) {
                        glPixelStorei(GL_PACK_ALIGNMENT, 1);
                        glReadPixels(0, 0, cur_w, cur_h, GL_RGB, GL_UNSIGNED_BYTE, px);
                        printf("[screenshot] %s %s\n", texmod_write_png(sp, cur_w, cur_h, px) ? "saved" : "could not save", sp);
                        free(px);
                    }
                }
                bugreport_pc_frame_rendered();
                SDL_GL_SwapWindow(win);
            } else {
                SDL_Delay(1);
            }
            continue;
        }

        if (!in_pselect && SDL_GetTicks() - start_ms > 2500) {
            in_pselect = true;
        }
        if (in_pselect) {
            pc_pselect_update(btn, lt, rt, g_pc_cfg.patched);
        }

        int cur_w, cur_h;
        SDL_GetWindowSize(win, &cur_w, &cur_h);
        glViewport(0, 0, cur_w, cur_h);
        glMatrixMode(GL_PROJECTION);
        glLoadIdentity();
        float virt_w = (pc_XGetVideoFlags() & XC_VIDEO_FLAGS_WIDESCREEN) ? 720.0f : 640.0f;
        glOrtho(0.0, virt_w, 480.0, 0.0, -1.0, 1.0);
        glMatrixMode(GL_MODELVIEW);
        glLoadIdentity();

        glClearColor(0.0f, 0.0f, 0.0f, 1.0f);
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);

        if (!in_pselect) {
            float x0 = (virt_w - 640.0f) * 0.5f - 64.0f;
            tex_gl_draw_quad(&legal_l, x0, 0.0f, (float)legal_l.width, (float)legal_l.height);
            tex_gl_draw_quad(&legal_r, x0 + 512.0f, 0.0f, (float)legal_r.width, (float)legal_r.height);
        } else {
            pc_pselect_render(virt_w, 480.0f);
        }

        SDL_GL_SwapWindow(win);
    }

    if (recomp_pid) proc_signal(recomp_pid, PROC_TERM);
    pc_audio_shutdown();
    pc_pselect_shutdown();
    tex_gl_free(&legal_l);
    tex_gl_free(&legal_r);
    pc_input_shutdown();
    SDL_GL_DeleteContext(gl);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
