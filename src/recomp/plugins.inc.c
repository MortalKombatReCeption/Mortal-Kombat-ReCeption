/* Code plugins from mod folders (#included by roster.inc.c after mka.inc.c).
 *
 * A mod can ship custom code: mods/<id>/code/<name>.c, readable C that mkd_pc compiles at every start
 * (src/pc/modcode.c, TinyCC) into MKD_MOD_CODE_BUILT/<id>__<name>.elf; or an already compiled <name>.elf, a
 * freestanding 32-bit x86 ELF shared object (gcc -m32 -fPIC -nostdlib -shared, see tools/plugin_sdk/). With
 * both, the .c counts and the .elf is ignored. mkd_pc exports each enabled mod's code folder in MKD_MOD_CODE
 * (load order). The game runs x86 code natively on every platform, so the same file works on Linux and on
 * the Windows build: this loader is our own, no OS loader is involved.
 *
 *   - the file is copied into the low game heap (game_alloc, executable), relocations applied:
 *     R_386_RELATIVE, R_386_32 / GLOB_DAT / JMP_SLOT / PC32 against its own symbols or the host
 *     functions below (imported by name, e.g. `mkd_log`)
 *   - then `int mkd_plugin_init(const char *mod_dir)` runs (non-zero = refused, the plugin is dropped)
 *   - plugins register frame callbacks (mkd_on_frame) and script calls (mkd_on_call). A script calls a
 *     plugin with native 52 and arg 0 = mkd_hash("<name>") (always >= 0x10000), more args after it; the
 *     callback's return value goes to the script's r0. tools/editor/plugin_calls.py writes such calls.
 *   - plugins may also call any game function at its address and hook game code with mkd_patch_jmp.
 * Test aid: MKD_DBG_PLUGINS=1 logs every load step and call.
 */
#define PL_MAX 32
#define PL_MAX_CB 64
typedef struct { u32 hash; u32 (*fn)(u32 *args, int argc, int player); char name[48]; } PlCall;
static void (*g_pl_frame[PL_MAX_CB])(void);
static int g_pl_nframe;
static PlCall g_pl_call[PL_MAX_CB];
static int g_pl_ncall;
static int g_pl_loaded;
/* the mod folder of the plugin that runs: set during its init and around each of its callbacks, so the arena API
 * (arenazone.inc.c) knows whose arena "my arena" is */
static const char *g_pl_mod_of_frame[PL_MAX_CB];
static const char *g_pl_cur_mod;
/* arena API, defined in arenazone.inc.c (included after arena.inc.c) */
int  mkd_arena_loaded(void);
int  mkd_on_arena_event(const char *name, void (*fn)(int player));
void mkd_arena_part_show(u32 part, int on);
void mkd_arena_part_move(u32 part, const float *xyz);
void mkd_camera_shake(float strength);
void mkd_fighter_pos(int p, float *xyz);
void mkd_fighter_damage(int p, float amount);
int  mkd_arena_zone(int p);
static int pl_dbg(void) { static int v = -1; if (v < 0) v = getenv("MKD_DBG_PLUGINS") != 0; return v; }

/* ------------------------------------------------------------------ host API (cdecl, imported by name) */
u32 mkd_hash(const char *s)                       /* FNV-1a, forced >= 0x10000 (native 52's own ops are smaller) */
{
    u32 h = 2166136261u;
    while (s && *s) { h ^= (u8)*s++; h *= 16777619u; }
    return h | 0x10000u;
}
void mkd_log(const char *s) { dprintf(2, "[plugin] %s\n", s ? s : "(null)"); }
void mkd_log_hex(const char *s, u32 v) { dprintf(2, "[plugin] %s %08x\n", s ? s : "", v); }
void mkd_log_vec(const char *s, const float *v, int n)
{
    char b[256]; u32 l = 0;
    while (s && *s && l < 120) b[l++] = *s++;
    for (int i = 0; v && i < n && i < 16 && l < 240; i++) {
        float f = v[i]; int neg = f < 0; if (neg) f = -f;
        int ip = (int)f, fr = (int)((f - (float)ip) * 1000.0f + 0.5f);
        if (fr >= 1000) { ip++; fr -= 1000; }
        b[l++] = ' '; if (neg) b[l++] = '-';
        char t[12]; int k = 0; do { t[k++] = (char)('0' + ip % 10); ip /= 10; } while (ip && k < 10);
        while (k) b[l++] = t[--k];
        b[l++] = '.'; b[l++] = (char)('0' + fr / 100); b[l++] = (char)('0' + fr / 10 % 10); b[l++] = (char)('0' + fr % 10);
    }
    b[l] = 0;
    dprintf(2, "[plugin] %s\n", b);
}
void *mkd_alloc(u32 n) { return game_alloc(n ? n : 1u, 16u); }
void mkd_free(void *p) { if (p) game_free(p); }
int mkd_on_frame(void (*fn)(void)) {
    if (!fn || g_pl_nframe >= PL_MAX_CB) return -1;
    g_pl_mod_of_frame[g_pl_nframe] = g_pl_cur_mod;
    g_pl_frame[g_pl_nframe++] = fn;
    return 0;
}
int mkd_on_call(const char *name, u32 (*fn)(u32 *, int, int))
{
    if (!fn || !name || g_pl_ncall >= PL_MAX_CB) return -1;
    PlCall *c = &g_pl_call[g_pl_ncall++];
    c->hash = mkd_hash(name); c->fn = fn;
    u32 i = 0; while (name[i] && i < sizeof c->name - 1) { c->name[i] = name[i]; i++; } c->name[i] = 0;
    if (pl_dbg()) dprintf(2, "[plugin] script call %s = native 52 arg 0x%08x\n", c->name, c->hash);
    return 0;
}
void mkd_patch_jmp(u32 at, void *to) { patch_jmp(at, to); }
u32 mkd_fighter(int p) { return (p == 0 || p == 1) ? rs_fighter(p) : 0u; }                /* fighter record */
int mkd_fighter_id(int p) { u32 f = mkd_fighter(p); return f ? (int)CYU(f + 0x1ACu) : -1; }
u32 mkd_skeleton(int p) { u32 f = mkd_fighter(p); return f ? CYU(f + 0x30u) : 0u; }         /* object with the bones */
int mkd_style_slot(int p) { u32 f = mkd_fighter(p); return f ? (int)CYU(f + 0x2D8u) : -1; }  /* 0-2: active style */
int mkd_alt_costume(int p) { return (int)(CYU(p ? 0x00621044u : 0x00620FD8u) & 1u); }
u32 mkd_state(int p) { u32 f = mkd_fighter(p); return f ? CYU(f + 0x214u) : 0u; }
int mkd_current_player(void) { return rs_cur_player_any(); }                              /* of the running script */
int mkd_roster_id(const char *name)                /* fighter id of a mod fighter by its roster name (case-insensitive) */
{
    for (int i = 0; i < RS_MAX_NEW; i++)
        if (g_rs_names[i][0] && name && strcasecmp(g_rs_names[i], name) == 0) return 42 + i;
    return -1;
}
u32 mkd_tick(void) { return CYU(0x0061C3F8u); }                                            /* game time, stops while paused */
float mkd_dt(void) { return rs_dt(); }
u32 mkd_obj_id(u32 obj) { return obj ? CYU(obj + 4u) : 0u; }
int mkd_obj_alive(u32 obj, u32 id) { return rs_obj_ok(obj, id); }
/* a model of the player's pack (sh_ section item name, e.g. "WEAPON") as a world object with a skeleton */
u32 mkd_load_prop(int p, const char *model)
{
    static u32 none[260];       /* 0-terminated bone table; 0xF9990 reads up to the node count past its start */
    u32 skel = mkd_skeleton(p);
    if (!skel || !model) return 0u;
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)(model, p, 0x600Eu, 0u);
    if (!obj) { if (pl_dbg()) dprintf(2, "[plugin] no model %s in player %d's pack\n", model, p); return 0u; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);                               /* the player's lights */
    ((u32 (*)(u32, u32 *))0x000F9820u)(obj, none);                      /* skeleton; an unskinned model has none (returns 0): fine */
    return obj;
}
void mkd_destroy(u32 obj) { if (obj) ((void (*)(u32))0x00132980u)(obj); }
/* hang an object on a bone: off = position in the bone's space, ang = x, y, z turn (radians);
 * mirrored fighters are handled by the game's matcher. Returns the matcher (0 = failed) */
u32 mkd_attach(u32 obj, u32 skel, u32 bone, const float *off, const float *ang)
{
    typedef u32 (*fake_t)(u32, u32, u32, const float *, const float *, const float *, u32, float);
    static const float zero[3];
    if (!obj || !skel || !rs_bone(skel, bone)) return 0u;
    return ((fake_t)0x00079A70u)(obj, skel, bone, ang ? ang : zero, 0, off ? off : zero, 1u, 0.0f);
}
/* hang a skinned one-bone prop (a WEAPON-style model) on a bone with a full turn: m = RW matrix rows
 * right, up, at (+ unused 4th column) = the prop's x, y, z axes in the bone's space; off = its origin there.
 * Uses the real bone matcher (as Jax's gun on his back). Returns the matcher (0 = failed) */
u32 mkd_attach_matrix(u32 obj, u32 skel, u32 bone, const float *off, const float *m)
{
    static const float zero[3];
    if (!obj || !skel || !m || !rs_bone(skel, bone) || !rs_bone(obj, 0u)) return 0u;    /* bones not built yet */
    rs_hat_turn_m(obj, m);
    u32 mt = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(skel, bone, obj, 0u, 0.0f);
    if (!mt) return 0u;
    CYU(mt + 8u) |= 2u;
    memcpy((void *)(mt + 0x1Cu), off ? off : zero, 12);
    return mt;
}
/* whole file into game memory (free with mkd_free); path relative to the game folder or absolute */
void *mkd_read_file(const char *path, u32 *len)
{
    int fd = path ? open(path, 0) : -1;
    if (len) *len = 0;
    if (fd < 0) return 0;
    long sz = lseek(fd, 0, 2);
    lseek(fd, 0, 0);
    u8 *b = sz >= 0 && sz < 64 * 1024 * 1024 ? (u8 *)game_alloc((u32)sz + 1u, 16u) : 0;
    long got = 0;
    while (b && got < sz) { int r = read(fd, b + got, (u32)(sz - got)); if (r <= 0) break; got += r; }
    close(fd);
    if (!b) return 0;
    b[got] = 0;
    if (len) *len = (u32)got;
    return b;
}
void mkd_detach(u32 matcher) { u32 m = matcher; if (m) rs_matcher_end(&m, CYU(m + 4u)); }
void mkd_show(u32 obj, int on) { if (obj) mk_gun_show(obj, on ? 1u : 0u); }
void mkd_bone_pos(u32 skel, u32 slot, float *out) { rs_bone_pos(skel, slot, out); }
u32 mkd_bone(u32 skel, u32 slot) { return rs_bone(skel, slot); }
void mkd_play_sound(u32 id) { rs_snd(id); }

extern void *memmove(void *, const void *, u32);
extern int snprintf(char *, u32, const char *, ...);
extern int strncasecmp(const char *, const char *, u32);
/* maths (radians) */
float mkd_sqrt(float x) { float r; __asm__("fsqrt" : "=t"(r) : "0"(x)); return r; }
float mkd_sin(float x) { float r; __asm__("fsin" : "=t"(r) : "0"(x)); return r; }
float mkd_cos(float x) { float r; __asm__("fcos" : "=t"(r) : "0"(x)); return r; }
float mkd_atan2(float y, float x) { float r; __asm__("fpatan" : "=t"(r) : "0"(x), "u"(y) : "st(1)"); return r; }

/* settings files: "key = value" lines, "; comment" at the end of a line or on its own */
static int pl_sp(char c) { return c == ' ' || c == '\t' || c == '\r'; }
void *mkd_ini_open(const char *mod_dir, const char *name)            /* <mod_dir>/code/<name>, 0 = no such file */
{
    char p[700];
    u32 n = 0;
    const char *part[3] = { mod_dir, "/code/", name };
    for (int k = 0; k < 3; k++) for (const char *s = part[k]; s && *s && n < sizeof p - 1; ) p[n++] = *s++;
    p[n] = 0;
    char *b = (char *)mkd_read_file(p, 0);
    for (char *s = b, cm = 0; s && *s; s++) { if (*s == '\n') cm = 0; else if (*s == ';' || cm) { cm = 1; *s = ' '; } }
    return b;
}
const char *mkd_ini_line(void *ini, const char *key, int n)           /* value of the n-th `key =` line (0 = first), or 0 */
{
    for (const char *s = (const char *)ini; s && *s && key; ) {
        while (pl_sp(*s) || *s == '\n') s++;
        const char *a = s, *k = key;
        while (*k && (*a | 32) == (*k | 32)) { a++; k++; }
        while (pl_sp(*a)) a++;
        if (!*k && *a == '=' && n-- == 0) { a++; while (pl_sp(*a)) a++; return a; }
        while (*s && *s != '\n') s++;
    }
    return 0;
}
float mkd_next_number(const char **line)                              /* reads a number off a line and moves on */
{
    const char *s = line ? *line : 0;
    float v = 0, sg = 1, f = 0.1f;
    if (!s) return 0;
    while (pl_sp(*s)) s++;
    if (*s == '-') { sg = -1; s++; } else if (*s == '+') s++;
    while (*s >= '0' && *s <= '9') v = v * 10 + (float)(*s++ - '0');
    if (*s == '.') for (s++; *s >= '0' && *s <= '9'; s++, f *= 0.1f) v += (float)(*s - '0') * f;
    while (*s && *s != '\n' && !pl_sp(*s)) s++;
    *line = s;
    return v * sg;
}
int mkd_next_word(const char **line, char *out, int size)             /* same for a word; returns its length */
{
    const char *s = line ? *line : 0;
    int n = 0;
    if (!s || size < 1) return 0;
    while (pl_sp(*s)) s++;
    while (*s && *s != '\n' && !pl_sp(*s)) { if (n < size - 1) out[n++] = *s; s++; }
    out[n] = 0;
    *line = s;
    return n;
}
float mkd_ini_number(void *ini, const char *key, float otherwise)
{
    const char *l = mkd_ini_line(ini, key, 0);
    return l ? mkd_next_number(&l) : otherwise;
}
void mkd_ini_word(void *ini, const char *key, char *out, int size)    /* out keeps what it had when there is no such line */
{
    const char *l = mkd_ini_line(ini, key, 0);
    if (l) mkd_next_word(&l, out, size);
}
void mkd_ini_vector(void *ini, const char *key, float *v, int n)
{
    const char *l = mkd_ini_line(ini, key, 0);
    for (int i = 0; l && i < n; i++) v[i] = mkd_next_number(&l);
}

/* Compiled mod code (TinyCC sources and .elf files in a mod's code folder) is no longer loaded (Dec 25 2026): what mods used it for is
 * data now (modprops.inc.c: roster.ini anim / back_weapons / hand_prop, script op 0xF1). The functions above stay
 * as the host helpers those features use. A mod that still has a code/ folder gets a log line. */
static void apply_plugins(void)
{
    const char *e = getenv("MKD_MOD_CODE");
    while (e && *e) {
        u32 n = 0;
        while (e[n] && e[n] != '\n') n++;
        if (n) dprintf(2, "[mods] %.*s: mod code is not supported any more (use roster.ini settings, see MODDING.md)\n", (int)n, e);
        e += n;
        while (*e == '\n') e++;
    }
}
