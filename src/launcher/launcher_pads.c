/* launcher_pads.c: see launcher_pads.h */
#include "launcher_pads.h"
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#ifdef _WIN32
#include <windows.h>
#define LP_OPEN(n) ((void *)LoadLibraryA(n))
#define LP_SYM(h, n) ((void *)GetProcAddress((HMODULE)(h), n))
#else
#include <dlfcn.h>
#define LP_OPEN(n) dlopen(n, RTLD_NOW | RTLD_LOCAL)
#define LP_SYM(h, n) dlsym(h, n)
#endif

typedef struct { uint8_t data[16]; } LpGuid;
static struct {
    int (*InitSubSystem)(uint32_t);
    int (*SetHint)(const char *, const char *);
    void (*PumpEvents)(void);
    int (*NumJoysticks)(void);
    int (*IsGameController)(int);
    LpGuid (*JoystickGetDeviceGUID)(int);
    void (*JoystickGetGUIDString)(LpGuid, char *, int);
    int32_t (*JoystickGetDeviceInstanceID)(int);
    const char *(*GameControllerNameForIndex)(int);
    void *(*GameControllerOpen)(int);
    void (*GameControllerClose)(void *);
    int (*GameControllerGetAttached)(void *);
    void *(*GameControllerGetJoystick)(void *);
    int32_t (*JoystickInstanceID)(void *);
    uint8_t (*GameControllerGetButton)(void *, int);
    int16_t (*GameControllerGetAxis)(void *, int);
} S;
static bool g_ok;
static void *g_open[16];            /* opened controllers (needed to read their buttons) */

bool lp_init(void)
{
    static int tried;
    if (tried) return g_ok;
    tried = 1;
#ifdef _WIN32
    void *h = LP_OPEN("SDL2.dll");
#else
    void *h = LP_OPEN("libSDL2-2.0.so.0");
    if (!h) h = LP_OPEN("libSDL2.so");
#endif
    if (!h) return false;
#define L(f) if (!(*(void **)&S.f = LP_SYM(h, "SDL_" #f))) return false;
    L(InitSubSystem) L(SetHint) L(PumpEvents) L(NumJoysticks) L(IsGameController) L(JoystickGetDeviceGUID)
    L(JoystickGetGUIDString) L(JoystickGetDeviceInstanceID) L(GameControllerNameForIndex) L(GameControllerOpen)
    L(GameControllerClose) L(GameControllerGetAttached) L(GameControllerGetJoystick) L(JoystickInstanceID)
    L(GameControllerGetButton) L(GameControllerGetAxis)
#undef L
    S.SetHint("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1");   /* the launcher has no SDL window to focus */
    if (S.InitSubSystem(0x200u | 0x2000u | 0x4000u) != 0) return false;   /* JOYSTICK | GAMECONTROLLER | EVENTS */
    g_ok = true;
    return true;
}

static bool lp_held(void *c)
{
    for (int b = 0; b < 15; b++) if (S.GameControllerGetButton(c, b)) return true;
    for (int a = 0; a < 6; a++) { int v = S.GameControllerGetAxis(c, a); if (v > 16000 || v < -16000) return true; }
    return false;
}

int lp_poll(LpPad out[LP_MAX])
{
    if (!g_ok) return 0;
    S.PumpEvents();
    for (int i = 0; i < 16; i++)
        if (g_open[i] && !S.GameControllerGetAttached(g_open[i])) { S.GameControllerClose(g_open[i]); g_open[i] = NULL; }
    int n = 0, nj = S.NumJoysticks();
    char guids[LP_MAX][40];
    for (int d = 0; d < nj && n < LP_MAX; d++) {
        if (!S.IsGameController(d)) continue;
        char g[40];
        S.JoystickGetGUIDString(S.JoystickGetDeviceGUID(d), g, sizeof g);
        int same = 0;
        for (int k = 0; k < n; k++) if (!strcmp(guids[k], g)) same++;
        strcpy(guids[n], g);
        LpPad *p = &out[n];
        snprintf(p->key, sizeof p->key, "%s#%d", g, same);
        const char *nm = S.GameControllerNameForIndex(d);
        snprintf(p->name, sizeof p->name, "%s", nm && *nm ? nm : "Controller");
        /* find or open it, to read its buttons */
        int32_t id = S.JoystickGetDeviceInstanceID(d);
        void *c = NULL;
        for (int i = 0; i < 16 && !c; i++)
            if (g_open[i] && S.JoystickInstanceID(S.GameControllerGetJoystick(g_open[i])) == id) c = g_open[i];
        if (!c && (c = S.GameControllerOpen(d)))
            for (int i = 0; i < 16; i++) if (!g_open[i]) { g_open[i] = c; break; }
        p->pressed = c && lp_held(c);
        n++;
    }
    for (int i = 0; i < n; i++) {              /* same names: number them (as mkd_pc does) */
        int dup = 0, same = 0;
        for (int k = 0; k < n; k++) if (!strcmp(out[k].name, out[i].name)) { same++; if (k < i) dup++; }
        if (same > 1) { char t[64]; snprintf(t, sizeof t, "%.56s %d", out[i].name, dup + 1); strcpy(out[i].name, t); }
    }
    return n;
}
