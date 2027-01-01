/* Kreate-A-Fighter: the builder screen behind the main menu's KREATE-A-FIGHTER row (included by recomp_host.c after
 * freecam.inc.c). Menu row: menukreate.inc.c. Data: <mod mka_kreate>/files/kreate/ (tools/mka/kreate_lib.py).
 *
 * The screen is a Practice match in Bo' Rai Cho's school between the library's two neutral fighters: player 1 = the
 * male, player 2 = the female one, so both skeletons and their animations are live. Their own bodies, the HUD and the
 * pads are switched off; the chosen parts are drawn instead, with the matrices of the chosen body's skeleton
 * (kb_capture, called from shim_1cf5a0), standing in the middle of the arena.
 * KREATE writes a recipe; mkd_pc runs tools/mka/kreate_make.py on it (bridge kreate_*), which makes mods/<id>/ like the
 * editor does; kb_register() adds the new fighter to the select screen without a restart. */
#define KB_NCAT 13u
#define KB_SLOTS 15u                   /* + bare arms, bare legs */
#define KB_NATT 20u
enum { KB_FACE, KB_HAIR, KB_HELM, KB_HEAD, KB_TORSO, KB_GLOVE, KB_PANTS, KB_BOOT, KB_BELT, KB_RAG, KB_CHEST, KB_ARMX, KB_LEGX, KB_ARM, KB_LEG };
typedef struct { const char *name; u32 off, size; } KbBlob;
typedef struct { const char *label; u32 bits, c1, c2; KbBlob b[3]; } KbPart;
typedef struct { const char *title; u32 opt, first, n; } KbCat;
typedef struct { const char *label, *func; u32 list; KbBlob b; } KbAnim;
typedef struct { const char *who, *label, *func, *window, *glyph, *btn, *dirs; } KbMove;
static const u8 *g_kb_bin; static u32 g_kb_binsz;
static KbPart g_kb_part[800]; static u32 g_kb_npart;
static KbCat g_kb_cat[2][KB_NCAT];
static KbBlob g_kb_bare[2][2][3];
static KbAnim g_kb_st[80], g_kb_at[960]; static u32 g_kb_nst, g_kb_nat;
static KbMove g_kb_mv[3][128]; static u32 g_kb_nmv[3];      /* specials, fatalities, hara-kiris */
static const char *g_kb_vo[64]; static u32 g_kb_nvo;
static const char *g_kb_wp[32][2]; static u32 g_kb_nwp;   /* weapons: owner, name */
static u32 g_kb_pal[256];
static u32 g_kb_id[2];                  /* the two neutral fighters */
static int g_kb_loaded, g_kb_exit, g_kb_port;

/* what is being made */
typedef struct {
    u32 body, skin;
    int part[2][KB_NCAT]; u32 c1[2][KB_NCAT], c2[2][KB_NCAT];
    int stance[2], att[2][KB_NATT], sp[4], fat, hk, voice[2], weapon;
    char name[17];
} KbDesign;
static KbDesign g_kb;
static const char *const kb_slot_name[KB_NATT] = {
    "X", "UP + X", "DOWN + X", "TOWARDS + X", "AWAY + X", "Y", "UP + Y", "DOWN + Y", "TOWARDS + Y", "AWAY + Y",
    "A", "UP + A", "DOWN + A", "TOWARDS + A", "AWAY + A", "B", "UP + B", "DOWN + B", "TOWARDS + B", "AWAY + B" };
static const char *const kb_lists[13] = { "", "HIGH PUNCH", "MEDIUM PUNCH", "LOW PUNCH", "HIGH KICK", "MEDIUM KICK", "LOW KICK",
    "POP UP", "SWEEP", "UPPERCUT", "KNOCKDOWN", "STUN", "STUMBLE" };
/* the neutral fighters' own attacks and stance (STYLES in tools/mka/cap_fighter.py) */
static const char *const kb_def_att[2][KB_NATT] = {
    { "kickboxing_1", "lhbf_1_up", "jeet_1_down", "shaolin_fist_1_towards", "bajiquan_attack1_away",
      "jeet_2", "kenpo_2_up", "mizong_2_down", "ba_shan_fan_2_towards", "kuo_shou_2_away",
      "jujutsu_3", "choujaio_3_up", "silate_3_down", "hapkido_3_towards", "kickboxing_3_away",
      "ninjitsu_4", "jun_fan_4_up", "ba_shan_fan_4_down", "fan_zi_4_towards", "hunggar_4_away" },
    { "nanchuan_1", "leopard_1_up", "silate_1_down", "monkey_1_towards", "crane_1_away",
      "leopard_2", "mian_2_up", "bagua_2_down", "silate_2_towards", "sunbin_2_away",
      "jun_fan_3", "zhachuan_3_up", "mizong_3_down", "bagua_3_towards", "judo_3_away",
      "eagleclaw_4", "hapkido_4_up", "karate_4_down", "choujaio_4_towards", "taichi_4_away" } };
static const u32 kb_skins[] = { 0xE8B48C, 0xF2C8A4, 0xD8A078, 0xC48A60, 0xA86E48, 0x8A5638, 0x6A4028, 0x4A2C1C,
    0xB8B8B0, 0x9AA890, 0x6E9A5A, 0x5A7AA8, 0xA84038, 0x707078, 0xD8D890, 0x8A5AA0 };
static u32 kb_rand(void) { static u32 s; if (!s) s = (u32)shim_KeQueryPerf() | 1u; s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s >> 3; }

/* ---------------------------------------------------------------- the library */
static int kb_path(char *out, u32 sz, const char *file)      /* kreate/<file> of the first mod that has it */
{
    init_mod_dirs();
    for (int i = 0; i < g_n_mod_dirs; i++) {
        str_copy_lim(out, sz, g_mod_dirs[i]);
        str_copy_lim(out + str_len_u(out), sz - str_len_u(out), "/kreate/");
        str_copy_lim(out + str_len_u(out), sz - str_len_u(out), file);
        if (access(out, 0) == 0) return 1;
    }
    out[0] = 0;
    return 0;
}
static u8 *kb_map(const char *path, u32 *size, int extra)
{
    int fd = open(path, 0);
    if (fd < 0) return 0;
    long n = lseek(fd, 0, 2);
    lseek(fd, 0, 0);
    u8 *p = n > 0 ? (u8 *)mmap(0, (u32)n + (u32)extra, 3, extra ? 0x22 : 2, extra ? -1 : fd, 0) : (u8 *)-1;
    if (p == (u8 *)-1) p = 0;
    if (p && extra) for (long at = 0; at < n; ) { int r = read(fd, p + at, (u32)(n - at)); if (r <= 0) { n = at; break; } at += r; }
    close(fd);
    *size = (u32)n;
    return p;
}
static u32 kb_hex(const char *s) { u32 v = 0; for (; *s; s++) { u32 c = (u8)*s; if (c >= '0' && c <= '9') v = v * 16u + c - '0'; else if ((c | 32) >= 'a' && (c | 32) <= 'f') v = v * 16u + (c | 32) - 'a' + 10u; else break; } return v; }
static u32 kb_dec(const char **s) { u32 v = 0; while (**s >= '0' && **s <= '9') v = v * 10u + (u32)(*(*s)++ - '0'); return v; }
static KbBlob kb_blob(char *s)            /* [name:]offset,size */
{
    KbBlob b = { 0, 0, 0 };
    char *c = s;
    while (*c && *c != ':') c++;
    if (*c) { *c = 0; b.name = s; s = c + 1; }
    const char *q = s;
    b.off = kb_dec(&q);
    if (*q == ',') { q++; b.size = kb_dec(&q); }
    if (b.off + b.size > g_kb_binsz) b.size = 0;
    return b;
}
static int kb_load(void)
{
    if (g_kb_loaded) return g_kb_loaded > 0;
    g_kb_loaded = -1;
    char path[600];
    u32 n = 0;
    if (!kb_path(path, sizeof path, "parts.bin") || !(g_kb_bin = kb_map(path, &g_kb_binsz, 0))) { printf("[kreate] no parts.bin\n"); return 0; }
    if (!kb_path(path, sizeof path, "parts.txt")) return 0;
    char *t = (char *)kb_map(path, &n, 16);
    if (!t) return 0;
    n = (u32)strip_cr(t, (int)n);
    KbCat *cat = 0;
    u32 ncat[2] = { 0, 0 };
    for (char *p = t; p < t + n; ) {
        char *e = p, *f[12];
        u32 nf = 0;
        while (e < t + n && *e != '\n') e++;
        *e = 0;
        f[nf++] = p;
        for (char *c = p; *c; c++) if (*c == '|' && nf < 12u) { *c = 0; f[nf++] = c + 1; }
        for (u32 i = nf; i < 12u; i++) f[i] = e;
        u32 sex = f[1][0] == 'f';
        if (!strcmp(f[0], "cat") && ncat[sex] < KB_NCAT) {
            cat = &g_kb_cat[sex][ncat[sex]++];
            cat->title = f[3]; cat->opt = f[4][0] == '1'; cat->first = g_kb_npart; cat->n = 0;
        } else if (!strcmp(f[0], "part") && cat && g_kb_npart < sizeof g_kb_part / sizeof g_kb_part[0]) {
            KbPart *q = &g_kb_part[g_kb_npart++];
            q->label = f[1]; q->bits = kb_hex(f[2]);
            for (u32 k = 0; k < 3u; k++) q->b[k] = kb_blob(f[3 + k]);
            q->c1 = kb_hex(f[6]); q->c2 = kb_hex(f[7]);
            cat->n++;
        } else if (!strcmp(f[0], "arm") || !strcmp(f[0], "leg")) {
            for (u32 k = 0; k < 3u; k++) g_kb_bare[sex][f[0][0] == 'l'][k] = kb_blob(f[2 + k]);
        } else if (!strcmp(f[0], "pal")) {
            for (u32 k = 0; k < 256u; k++) g_kb_pal[k] = kb_hex(f[1] + 7u * k);
        } else if (!strcmp(f[0], "stance") && g_kb_nst < 80u) {
            g_kb_st[g_kb_nst].label = f[1]; g_kb_st[g_kb_nst++].b = kb_blob(f[2]);
        } else if (!strcmp(f[0], "attack") && g_kb_nat < 960u) {
            const char *q = f[1];
            KbAnim *a = &g_kb_at[g_kb_nat++];
            a->list = kb_dec(&q); a->label = f[2]; a->func = f[3]; a->b = kb_blob(f[4]);
            if (a->list > 12u) a->list = 0;
        } else if ((!strcmp(f[0], "special") || !strcmp(f[0], "fatality") || !strcmp(f[0], "harakiri"))) {
            u32 k = f[0][0] == 'f' ? 1u : f[0][0] == 'h' ? 2u : 0u;
            if (g_kb_nmv[k] < 128u) { KbMove m = { f[1], f[2], f[3], f[4], f[5], f[6], f[7] }; g_kb_mv[k][g_kb_nmv[k]++] = m; }
        } else if (!strcmp(f[0], "voice") && g_kb_nvo < 64u) g_kb_vo[g_kb_nvo++] = f[1];
        else if (!strcmp(f[0], "weapon") && g_kb_nwp < 32u && f[2]) { g_kb_wp[g_kb_nwp][0] = f[1]; g_kb_wp[g_kb_nwp++][1] = f[2]; }
        p = e + 1;
    }
    if (ncat[0] != KB_NCAT || ncat[1] != KB_NCAT || !g_kb_nst || !g_kb_nat) { printf("[kreate] parts.txt is incomplete\n"); return 0; }
    printf("[kreate] library: %u parts, %u stances, %u attacks, %u special moves, %u fatalities, %u hara-kiris\n", g_kb_npart, g_kb_nst, g_kb_nat, g_kb_nmv[0], g_kb_nmv[1], g_kb_nmv[2]);
    g_kb_loaded = 1;
    return 1;
}

static int kb_find_part(u32 s, u32 c, const char *item)
{
    const KbCat *k = &g_kb_cat[s][c];
    for (u32 i = 0; i < k->n; i++) for (u32 v = 0; v < 3u; v++) {
        const char *n = g_kb_part[k->first + i].b[v].name;
        if (n && !strcmp(n, item)) return (int)i;
    }
    return -1;
}
static void kb_set_part(u32 s, u32 c, int i)
{
    g_kb.part[s][c] = i;
    if (i < 0) return;
    const KbPart *p = &g_kb_part[g_kb_cat[s][c].first + (u32)i];
    g_kb.c1[s][c] = p->c1; g_kb.c2[s][c] = p->c2;
}
static void kb_defaults(void)
{
    static const char *const def[2][KB_NCAT] = {
        { "MFAC_NONE", "MHAR_FLATTOPL", 0, 0, "MTRS_KARATEGI", "MGLV_STUDDED", "MPNT_MK1NINJAS", "MBOT_SHAOLIN", "MBLT_KARATE", 0, 0, 0, 0 },
        { "FFAC_NONE", "FHAR_MEDIUMM", 0, 0, "FTRS_SKIL", "FGLV_SKIS", "FPNT_SKIL", "FBOT_MOONS", 0, 0, 0, 0, 0 } };
    memset(&g_kb, 0, sizeof g_kb);
    g_kb.skin = kb_skins[0];
    for (u32 s = 0; s < 2u; s++) {
        for (u32 c = 0; c < KB_NCAT; c++) {
            kb_set_part(s, c, def[s][c] ? kb_find_part(s, c, def[s][c]) : -1);
            g_kb.c1[s][c] = c == KB_FACE ? 0x8A2420 : 0x3A425C; g_kb.c2[s][c] = c == KB_FACE ? 0x202024 : 0x786848;
        }
        g_kb.c1[s][KB_HAIR] = g_kb.c2[s][KB_HAIR] = 0x422E20;
        for (u32 a = 0; a < KB_NATT; a++)
            for (u32 i = 0; i < g_kb_nat; i++) if (!strcmp(g_kb_at[i].func, kb_def_att[s][a])) { g_kb.att[s][a] = (int)i; break; }
        for (u32 i = 0; i < g_kb_nst; i++) if (!strcmp(g_kb_st[i].label, s ? "JUN FAN" : "KICKBOXING")) g_kb.stance[s] = (int)i;
        for (u32 i = 0; i < g_kb_nvo; i++) if (!strcmp(g_kb_vo[i], s ? "Kira" : "Kobra")) g_kb.voice[s] = (int)i;
    }
    for (u32 i = 0; i < 4u; i++) g_kb.sp[i] = -1;
    g_kb.fat = -1;
    g_kb.hk = -1;
    g_kb.weapon = -1;
    str_copy_lim(g_kb.name, sizeof g_kb.name, "FIGHTER");
}
static void kb_random(void)
{
    u32 s = g_kb.body = kb_rand() & 1u;
    g_kb.skin = kb_skins[kb_rand() % (kb_rand() % 4u ? 8u : 16u)];
    for (u32 c = 0; c < KB_NCAT; c++) {
        int none = g_kb_cat[s][c].opt && kb_rand() % 5u > 1u;
        kb_set_part(s, c, none ? -1 : (int)(kb_rand() % g_kb_cat[s][c].n));
    }
    u32 a = kb_rand() % 256u, b = kb_rand() % 256u, h = 16u * (2u + kb_rand() % 11u) + (kb_rand() % 4u ? 9u + kb_rand() % 3u : kb_rand() % 16u);
    for (u32 c = KB_TORSO; c < KB_NCAT; c++) { g_kb.c1[s][c] = g_kb_pal[a]; g_kb.c2[s][c] = g_kb_pal[b]; }
    g_kb.c1[s][KB_HAIR] = g_kb.c2[s][KB_HAIR] = g_kb_pal[h];
    g_kb.stance[s] = (int)(kb_rand() % g_kb_nst);
    static const u8 want[4][5] = { { 1, 9, 3, 2, 12 }, { 2, 7, 3, 10, 1 }, { 4, 10, 8, 5, 6 }, { 5, 4, 8, 10, 12 } };
    for (u32 i = 0; i < KB_NATT; i++) {
        u32 n = 0, k;
        for (k = 0; k < g_kb_nat; k++) n += g_kb_at[k].list == want[i / 5u][i % 5u];
        if (!n) continue;
        n = kb_rand() % n;
        for (k = 0; k < g_kb_nat; k++) if (g_kb_at[k].list == want[i / 5u][i % 5u] && !n--) break;
        g_kb.att[s][i] = (int)k;
    }
    for (u32 i = 0; i < 3u; i++) g_kb.sp[i] = (int)(kb_rand() % g_kb_nmv[0]);
    g_kb.fat = (int)(kb_rand() % g_kb_nmv[1]);
    g_kb.hk = g_kb_nmv[2] ? (int)(kb_rand() % g_kb_nmv[2]) : -1;
    g_kb.weapon = g_kb_nwp && kb_rand() % 2u ? (int)(kb_rand() % g_kb_nwp) : -1;
}

/* ---------------------------------------------------------------- drawing the parts */
static u32 g_kb_atomic, g_kb_seen;       /* the chosen body's atomic of this frame */
static KbBlob g_kb_now[KB_SLOTS];         /* what is shown in each slot */
static u32 g_kb_key[KB_SLOTS][4];         /* what its pictures were made for */
static float g_kb_turn = 0.35f, g_kb_zoom, g_kb_ground, g_kb_home[2][3];

static KbBlob kb_any(const KbPart *p, int want)    /* the variant `want` (0 S 1 M 2 L), else the nearest smaller, else any */
{
    static const KbBlob none;
    for (int k = want; k >= 0; k--) if (p->b[k].size) return p->b[k];
    for (int k = want + 1; k < 3; k++) if (p->b[k].size) return p->b[k];
    return none;
}
/* Which variant of each part: gloves / boots have a fixed length (S wrist, M elbow / knee, L all the way up); sleeves and
 * trouser legs are cut to what they leave free; what is still bare gets the arm / leg pieces. Hair: L without, M under a hat. */
static void kb_resolve(KbBlob *o)
{
    u32 s = g_kb.body;
    memset(o, 0, sizeof(KbBlob) * KB_SLOTS);
    const KbPart *p[KB_NCAT];
    for (u32 c = 0; c < KB_NCAT; c++) {
        p[c] = g_kb.part[s][c] < 0 ? 0 : &g_kb_part[g_kb_cat[s][c].first + (u32)g_kb.part[s][c]];
        if (p[c]) o[c] = kb_any(p[c], 0);
    }
    if (p[KB_HAIR]) {
        o[KB_HAIR] = kb_any(p[KB_HAIR], p[KB_HELM] ? 1 : 2);
        if (p[KB_HELM] && p[KB_HELM]->bits == 1u) o[KB_HAIR].size = 0;        /* closed helmet */
    }
    for (u32 k = 0; k < 2u; k++) {
        const KbPart *end = p[k ? KB_BOOT : KB_GLOVE], *top = p[k ? KB_PANTS : KB_TORSO];
        int e = end ? end->bits & 1u ? 0 : end->bits & 2u ? 1 : 2 : 0, t = 0;
        if (end) o[k ? KB_BOOT : KB_GLOVE] = end->b[e];
        if (top) {
            KbBlob b = kb_any(top, 2 - e);
            o[k ? KB_PANTS : KB_TORSO] = b;
            for (t = 0; t < 2 && top->b[t].off != b.off; t++) {}
        }
        int bare = e == 2 || t == 2 || (t == 1 && e == 1) ? -1 : t == 0 && e == 0 ? 0 : t == 0 ? 1 : 2;
        if (bare >= 0) o[k ? KB_LEG : KB_ARM] = g_kb_bare[s][k][bare];
    }
}
/* from shim_1cf5a0: the skeleton of the chosen body, once per frame */
static void kb_capture(u32 atomic)
{
    if (!g_kb_on || g_kb_seen) return;
    u32 obj = CYU(atomic + *(u32 *)0x003F5DFCu + 8u), skel = obj ? CYU(obj + 0x1Cu) : 0u;
    if (!skel || skel != CYU(g_kb.body ? 0x0062108Cu : 0x00621020u)) return;
    if (!CYU(atomic + *(u32 *)0x00482C34u)) return;
    g_kb_atomic = atomic;
    g_kb_seen = 1;
}
static u32 kb_bake(u32 c, u32 skin, u32 c1, u32 c2)
{
    u32 o = 0xFF000000u, r = c >> 16 & 255u, g = c >> 8 & 255u, b = c & 255u;
    for (u32 k = 0; k < 24u; k += 8u) {
        u32 v = ((r * (c1 >> k & 255u) + g * (skin >> k & 255u) + b * (c2 >> k & 255u)) * 295u) >> 16;      /* x 1.15 / 255 */
        o |= (v > 255u ? 255u : v) << k;
    }
    return o;
}
/* the first fighter mesh of the frame is replaced by the whole design */
static void kb_draw(u32 dev)
{
    if (g_kb_seen != 1u || !g_bridge) return;
    g_kb_seen = 2;
    u32 at = g_kb_atomic, hier = CYU(at + *(u32 *)0x00482C34u), nn = CYU(hier + 4u), mats = CYU(hier + 8u), info = CYU(hier + 0x10u);
    const float *inv = (const float *)((u32 (*)(u32))0x00216800u)(((u32 (*)(u32))0x00216780u)(CYU(at + 0x18u)));
    const float *body = ((const float *(*)(u32))0x001F92D0u)(CYU(at + 4u));
    u32 skel = CYU(g_kb.body ? 0x0062108Cu : 0x00621020u);
    if (!mats || !inv || !info || !body || !skel || nn > 160u) return;
    static float W[256][16];
    u8 have[256] = { 0 };
    float T[16] = { 0 }, a = g_kb_turn + 3.1415927f - CYF(skel + 0xD4u), sy = fc_sin(a), cy = fc_cos(a), px = CYF(skel + 0xA0u), pz = CYF(skel + 0xA8u);
    T[0] = cy; T[2] = -sy; T[5] = 1.0f; T[8] = sy; T[10] = cy; T[15] = 1.0f;
    T[12] = -(px * cy + pz * sy); T[14] = -(-px * sy + pz * cy);
    for (u32 i = 0; i < nn; i++) {
        u32 id = CYU(info + 16u * i);
        if ((id & 0xF000u) != 0x1000u && (id & 0xFFFFu) > 0x7Fu) continue;
        id = id & 0xF000u ? id & 255u : 0x80u | (id & 0x7Fu);          /* face bones: 1..10 */
        float t[16], u[16];
        lc_mul(inv + 16u * i, (const float *)mats + 16u * i, t);
        lc_mul(t, body, u);
        lc_mul(u, T, W[id]);
        have[id] = 1;
    }
    for (u32 i = 0; i < 256u; i++) if (!have[i]) memcpy(W[i], W[0x10], sizeof W[0]);      /* not in this skeleton: moves with the head */
    u32 s = g_kb.body;
    for (u32 sl = 0; sl < KB_SLOTS; sl++) {
        KbBlob b = g_kb_now[sl];
        if (!b.size) continue;
        const u8 *d = g_kb_bin + b.off;
        const u32 *h = (const u32 *)d;
        if (h[0] != 0x314D504Bu) continue;
        u32 nv = h[1], ni = h[2], nm = h[3], nt = h[4], c1 = sl < KB_NCAT ? g_kb.c1[s][sl] : 0, c2 = sl < KB_NCAT ? g_kb.c2[s][sl] : 0;
        const u32 *m = h + 8, *tx = m + 4u * nm;
        const u8 *v = (const u8 *)(tx + 3u * nt);
        const u16 *ix = (const u16 *)(v + 32u * nv);
        if (nt > 8u || nv > 20000u || g_bridge->vert3d_count + nv > MKD_MAX_VERTS_3D || g_bridge->idx3d_count + ni > MKD_MAX_INDICES_3D || g_bridge->cmd3d_count + nm > MKD_MAX_CMDS_3D) continue;
        int fresh = g_kb_key[sl][0] != b.off + 1u || g_kb_key[sl][1] != g_kb.skin || g_kb_key[sl][2] != c1 || g_kb_key[sl][3] != c2;
        u32 toff[8];
        for (u32 k = 0; k < nt; k++) {
            toff[k] = 0xFFFFFFFFu;
            u32 px2 = tx[3u * k] * tx[3u * k + 1u], bytes = 4u * px2;
            if (!fresh) continue;
            if (g_bridge->tex_pool_used + bytes > MKD_TEX_POOL_SIZE) { fresh = 2; continue; }
            const u32 *pal = (const u32 *)(d + tx[3u * k + 2u]);
            const u8 *pix = (const u8 *)(pal + 256);
            u32 bp[256], *o = (u32 *)(g_bridge->tex_pool + g_bridge->tex_pool_used);
            for (u32 i = 0; i < 256u; i++) bp[i] = kb_bake(pal[i], g_kb.skin, c1, c2);
            for (u32 i = 0; i < px2; i++) o[i] = bp[pix[i]];
            toff[k] = g_bridge->tex_pool_used;
            g_bridge->tex_pool_used += bytes;
        }
        if (fresh == 1) { g_kb_key[sl][0] = b.off + 1u; g_kb_key[sl][1] = g_kb.skin; g_kb_key[sl][2] = c1; g_kb_key[sl][3] = c2; }
        MkdVert3D *o = &g_bridge->verts3d[g_bridge->vert3d_count];
        for (u32 i = 0; i < nv; i++, v += 32) {
            const float *f = (const float *)v;
            const signed char *n8 = (const signed char *)v + 12;
            const float *uv = (const float *)(v + 16);
            float x = 0, y = 0, z = 0, nx = 0, ny = 0, nz = 0, a0 = n8[0], a1 = n8[1], a2 = n8[2];
            for (u32 k = 0; k < 4u && v[28u + k]; k++) {
                const float *q = W[v[24u + k]];
                float w = (float)v[28u + k] * (1.0f / 255.0f);
                x += w * (f[0] * q[0] + f[1] * q[4] + f[2] * q[8] + q[12]);
                y += w * (f[0] * q[1] + f[1] * q[5] + f[2] * q[9] + q[13]);
                z += w * (f[0] * q[2] + f[1] * q[6] + f[2] * q[10] + q[14]);
                nx += w * (a0 * q[0] + a1 * q[4] + a2 * q[8]);
                ny += w * (a0 * q[1] + a1 * q[5] + a2 * q[9]);
                nz += w * (a0 * q[2] + a1 * q[6] + a2 * q[10]);
            }
            float l = rs_sqrtf(nx * nx + ny * ny + nz * nz), r = 1, g = 1, bl = 1;
            if (l > 0.001f) { nx /= l; ny /= l; nz /= l; }
            eval_fighter_lights(nx, ny, nz, &r, &g, &bl);
            o[i].x = x; o[i].y = y; o[i].z = z; o[i].u = uv[0]; o[i].v = uv[1];
            o[i].color = pack_rgb_clamped(0xFFu, r, g, bl);
        }
        u16 *oi = &g_bridge->indices3d[g_bridge->idx3d_count];
        memcpy(oi, ix, 2u * ni);
        for (u32 k = 0; k < nm; k++) {
            u32 t = m[4u * k];
            MkdDrawCmd3D *c = &g_bridge->cmds3d[g_bridge->cmd3d_count++];
            memset(c, 0, sizeof *c);
            set_cmd_fog(c);
            c->prim_type = 3u;
            c->first_vert = g_bridge->vert3d_count; c->vert_count = nv;
            c->first_idx = g_bridge->idx3d_count + m[4u * k + 1u]; c->idx_count = m[4u * k + 2u];
            c->tex_id = 0x7F000000u + sl * 16u + t;
            c->tex_w = tx[3u * t]; c->tex_h = tx[3u * t + 1u]; c->tex_fmt = MKD_TEX_BGRA8;
            c->tex_off = toff[t]; c->tex_bytes = 4u * c->tex_w * c->tex_h;
            toff[t] = 0xFFFFFFFFu;
            c->src_blend = 2u | 0x100u | 0x400u; c->dst_blend = 1u;
            memcpy(c->view, (const void *)(dev + 0xC60u), 64);
            memcpy(c->proj, (const void *)(dev + 0xC60u + 64u), 64);
            c->world[0] = c->world[5] = c->world[10] = c->world[15] = 1.0f;
        }
        g_bridge->vert3d_count += nv;
        g_bridge->idx3d_count += ni;
    }
}

/* ---------------------------------------------------------------- animation preview */
static u8 *g_kb_abuf[2]; static u32 g_kb_awhich, g_kb_rec; static float g_kb_frame; static int g_kb_once;
static const KbBlob *g_kb_cur_anim;
static void kb_play(const KbBlob *b, int once)
{
    if (!b || !b->size || b->size > 0x20000u) return;
    for (u32 i = 0; i < 2u; i++) if (!g_kb_abuf[i]) g_kb_abuf[i] = game_alloc(0x20000u, 32u);
    if (!g_kb_abuf[0] || !g_kb_abuf[1]) return;
    g_kb_awhich ^= 1u;
    memcpy(g_kb_abuf[g_kb_awhich], g_kb_bin + b->off, b->size);
    g_kb_rec = (u32)g_kb_abuf[g_kb_awhich];
    g_kb_cur_anim = b; g_kb_once = once; g_kb_frame = 0.0f;
}
static void kb_pose(void)
{
    u32 f = rs_fighter((int)g_kb.body), pr = f ? ar_anim_proc(f) : 0u, c = pr ? ((u32 (*)(u32))0x0013BDF0u)(pr) : 0u;
    if (!c || !g_kb_rec) return;
    if (CYU(c + 0x2Cu) != g_kb_rec) {
        ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);
        ((void (*)(u32, u32, u32))0x000FA7C0u)(c, g_kb_rec, 3u);
    }
    float n = CYF(c + 0x40u);
    if (g_kb_frame > n - 1.0f) {
        if (g_kb_once) { kb_play(&g_kb_st[g_kb.stance[g_kb.body]].b, 0); return; }
        g_kb_frame = 0.0f;
    }
    CYF(c + 0x38u) = g_kb_frame;
    CYF(c + 0x44u) = CYF(c + 0x48u) = 0.0f; CYF(c + 0x64u) = 0.0f;
    CYF(c + 0xB4u) = 1.0f; CYF(c + 0xB8u) = 0.0f;
    g_kb_frame += 1.0f;
}

/* ---------------------------------------------------------------- the menu */
void mkd_ui_rect(float x0, float y0, float x1, float y1, u32 col);
float mkd_ui_text(float x, float y, float h, u32 col, const char *s, int align);
enum { KR_BODY, KR_SKIN, KR_PART, KR_STANCE, KR_ATT, KR_SP, KR_FAT, KR_VOICE, KR_NAME, KR_RANDOM, KR_MAKE, KR_LEAVE, KR_WEAPON, KR_HK };
typedef struct { u8 kind, arg; } KbRow;
static const char *const kb_pages[5] = { "BODY", "CLOTHES", "STYLE", "SPECIALS", "FINISH" };
static u32 g_kb_page, g_kb_row[5], g_kb_held, g_kb_rep, g_kb_t;
static int g_kb_pick;                     /* colour grid open: 0 no, 1 / 2 = colour 1 / 2, 3 = skin */
static u32 g_kb_px, g_kb_py;
static int g_kb_edit, g_kb_pos;          /* typing the name */
static int g_kb_ask;                      /* 1 = leave without saving? */
static int g_kb_busy;                     /* 1 = the fighter is being made, 2 = made, 3 = failed */
static u32 g_kb_req; static char g_kb_msg[96];

static u32 kb_rows(u32 pg, KbRow *r)
{
    u32 n = 0;
#define R(k, a) (r[n].kind = (k), r[n].arg = (u8)(a), n++)
    if (pg == 0) { R(KR_BODY, 0); R(KR_SKIN, 0); for (u32 c = KB_FACE; c <= KB_HEAD; c++) R(KR_PART, c); }
    if (pg == 1) for (u32 c = KB_TORSO; c < KB_NCAT; c++) R(KR_PART, c);
    if (pg == 2) { R(KR_STANCE, 0); if (g_kb_nwp) R(KR_WEAPON, 0); for (u32 i = 0; i < KB_NATT; i++) R(KR_ATT, i); }
    if (pg == 3) { for (u32 i = 0; i < 4u; i++) R(KR_SP, i); R(KR_FAT, 0); if (g_kb_nmv[2]) R(KR_HK, 0); R(KR_VOICE, 0); }
    if (pg == 4) { R(KR_NAME, 0); R(KR_RANDOM, 0); R(KR_MAKE, 0); R(KR_LEAVE, 0); }
#undef R
    return n;
}
static int kb_step(int v, int d, int n, int none)        /* none: -1 is a value too */
{
    v += d;
    if (v < (none ? -1 : 0)) v = n - 1;
    if (v >= n) v = none ? -1 : 0;
    return v;
}
static void kb_change(KbRow r, int d)
{
    u32 s = g_kb.body;
    if (r.kind == KR_BODY) { g_kb.body ^= 1u; kb_play(&g_kb_st[g_kb.stance[g_kb.body]].b, 0); }
    else if (r.kind == KR_SKIN) {
        int k = -1, n = (int)(sizeof kb_skins / sizeof kb_skins[0]);
        for (int i = 0; i < n; i++) if (kb_skins[i] == g_kb.skin) k = i;
        g_kb.skin = kb_skins[kb_step(k, d, n, 0)];
    } else if (r.kind == KR_PART) {
        int i = kb_step(g_kb.part[s][r.arg], d, (int)g_kb_cat[s][r.arg].n, (int)g_kb_cat[s][r.arg].opt);
        g_kb.part[s][r.arg] = i;
    } else if (r.kind == KR_STANCE) { g_kb.stance[s] = kb_step(g_kb.stance[s], d, (int)g_kb_nst, 0); kb_play(&g_kb_st[g_kb.stance[s]].b, 0); }
    else if (r.kind == KR_ATT) {
        int v = g_kb.att[s][r.arg]; u32 l = g_kb_at[v].list;
        do v = kb_step(v, d, (int)g_kb_nat, 0); while (g_kb_at[v].list != l);
        g_kb.att[s][r.arg] = v;
        kb_play(&g_kb_at[v].b, 1);
    } else if (r.kind == KR_SP) g_kb.sp[r.arg] = kb_step(g_kb.sp[r.arg], d, (int)g_kb_nmv[0], 1);
    else if (r.kind == KR_FAT) g_kb.fat = kb_step(g_kb.fat, d, (int)g_kb_nmv[1], 1);
    else if (r.kind == KR_HK) g_kb.hk = kb_step(g_kb.hk, d, (int)g_kb_nmv[2], 1);
    else if (r.kind == KR_WEAPON) g_kb.weapon = kb_step(g_kb.weapon, d, (int)g_kb_nwp, 1);
    else if (r.kind == KR_VOICE) g_kb.voice[s] = kb_step(g_kb.voice[s], d, (int)g_kb_nvo, 0);
    else return;
}
static u32 *kb_colour(void)
{
    KbRow r[24];
    kb_rows(g_kb_page, r);
    u32 c = r[g_kb_row[g_kb_page]].arg, s = g_kb.body;
    return g_kb_pick == 3 ? &g_kb.skin : g_kb_pick == 2 ? &g_kb.c2[s][c] : &g_kb.c1[s][c];
}
static void kb_open_pick(int which)
{
    g_kb_pick = which;
    u32 c = *kb_colour(), best = 0xFFFFFFFFu;
    for (u32 i = 0; i < 256u; i++) {
        u32 d = 0;
        for (u32 k = 0; k < 24u; k += 8u) { int e = (int)(c >> k & 255u) - (int)(g_kb_pal[i] >> k & 255u); d += (u32)(e * e); }
        if (d < best) { best = d; g_kb_px = i & 15u; g_kb_py = i >> 4; }
    }
}
static void kb_cat(char *o, u32 sz, const char *s) { str_copy_lim(o + str_len_u(o), sz - str_len_u(o), s); }
static void kb_hex6(char *o, u32 v) { for (u32 i = 0; i < 6u; i++) o[i] = "0123456789ABCDEF"[v >> (20u - 4u * i) & 15u]; o[6] = 0; }
static void kb_save(void)
{
    static char t[8192];
    char path[600], h[8];
    u32 s = g_kb.body, n = sizeof t;
    if (!g_bridge || !kb_path(path, sizeof path, "library.ini")) return;
    str_copy_lim(path + str_len_u(path) - 11u, 32u, "new_fighter.txt");
    t[0] = 0;
#define A(x) kb_cat(t, n, (x))
    A("; Kreate-A-Fighter recipe (tools/mka/kreate_make.py)\nname="); A(g_kb.name); A("\nbody="); A(s ? "female" : "male");
    kb_hex6(h, g_kb.skin); A("\nskin="); A(h);
    KbBlob now[KB_SLOTS];
    kb_resolve(now);
    for (u32 c = 0; c < KB_SLOTS; c++) if (now[c].size && now[c].name) {
        A("\npart="); A(now[c].name); A(" "); kb_hex6(h, c < KB_NCAT ? g_kb.c1[s][c] : 0u); A(h);
        A(" "); kb_hex6(h, c < KB_NCAT ? g_kb.c2[s][c] : 0u); A(h);
    }
    A("\nstance="); A(g_kb_st[g_kb.stance[s]].label);
    for (u32 i = 0; i < KB_NATT; i++) { A("\nattack="); A(g_kb_at[g_kb.att[s][i]].func); }
    for (u32 i = 0; i < 6u; i++) {
        int v = i < 4u ? g_kb.sp[i] : i == 4u ? g_kb.fat : g_kb.hk;
        if (v < 0) continue;
        const KbMove *m = &g_kb_mv[i < 4u ? 0u : i - 3u][v];
        A(i < 4u ? "\nspecial=" : i == 4u ? "\nfatality=" : "\nharakiri="); A(m->who); A("|"); A(m->label); A("|"); A(m->func); A("|"); A(m->window); A("|"); A(m->btn); A("|"); A(m->dirs);
    }
    if (g_kb_nvo) { A("\nvoice="); A(g_kb_vo[g_kb.voice[s]]); }
    if (g_kb.weapon >= 0) { A("\nweapon="); A(g_kb_wp[g_kb.weapon][0]); A("|"); A(g_kb_wp[g_kb.weapon][1]); }
    A("\n");
#undef A
    int fd = open(path, 01 | 0100 | 01000, 0644);
    if (fd < 0 || write(fd, t, str_len_u(t)) != (int)str_len_u(t)) { if (fd >= 0) close(fd); g_kb_busy = 3; str_copy_lim(g_kb_msg, sizeof g_kb_msg, "CAN'T WRITE THE RECIPE FILE"); return; }
    close(fd);
    str_copy_lim((char *)g_bridge->kreate_recipe, sizeof g_bridge->kreate_recipe, path);
    g_kb_req = ++g_bridge->kreate_req_seq;
    g_kb_busy = 1;
    printf("[kreate] recipe written: %s\n", path);
}
static int kb_register(const char *mod_dir);
static void kb_poll(void)
{
    if (g_kb_busy != 1 || !g_bridge || g_bridge->kreate_ack_seq != g_kb_req) return;
    char path[600], line[600];
    str_copy_lim(path, sizeof path, (const char *)g_bridge->kreate_recipe);
    kb_cat(path, sizeof path, ".done");
    int fd = open(path, 0), n = fd < 0 ? 0 : read(fd, line, sizeof line - 1);
    if (fd >= 0) close(fd);
    if (n < 0) n = 0;
    line[n] = 0;
    n = strip_cr(line, n);
    while (n && line[n - 1] < ' ') line[--n] = 0;
    if (line[0] == 'o' && line[1] == 'k' && line[2] == ' ' && kb_register(line + 3)) {
        g_kb_busy = 2;
        g_kb_msg[0] = 0; kb_cat(g_kb_msg, sizeof g_kb_msg, g_kb.name); kb_cat(g_kb_msg, sizeof g_kb_msg, " IS ON THE SELECT SCREEN NOW");
    } else {
        g_kb_busy = 3;
        str_copy_lim(g_kb_msg, sizeof g_kb_msg, line[0] ? line : "THE FIGHTER COULD NOT BE MADE");
    }
}
static const char *kb_chars = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-'";
static void kb_type(u32 hit)
{
    char *n = g_kb.name;
    int len = (int)str_len_u(n);
    while (len <= g_kb_pos && len < 16) { n[len++] = ' '; n[len] = 0; }
    int k = 0;
    while (kb_chars[k] && kb_chars[k] != n[g_kb_pos]) k++;
    if (!kb_chars[k]) k = 0;
    if (hit & 1u) k = kb_step(k, 1, 39, 0);
    if (hit & 2u) k = kb_step(k, -1, 39, 0);
    if (hit & 4u && g_kb_pos) g_kb_pos--;
    if (hit & 8u && g_kb_pos < 14) { g_kb_pos++; return; }
    if (hit & 3u) n[g_kb_pos] = kb_chars[k];
    if (hit & 0x4000u) { n[0] = 'A'; n[1] = 0; g_kb_pos = 0; }
    if (hit & 0x3010u) {
        g_kb_edit = 0;
        len = (int)str_len_u(n);
        while (len && n[len - 1] == ' ') n[--len] = 0;
        while (n[0] == ' ') memmove(n, n + 1, 16);
        if (!n[0]) str_copy_lim(n, 17, "FIGHTER");
    }
}
static u32 kb_buttons(void)      /* XInput bits; 0x100 / 0x200 = previous / next page */
{
    u32 b = 0;
    for (u32 p = 0; p < 2u; p++) {
        const volatile u8 *a = (const volatile u8 *)g_bridge->pad_analog[p];
        b |= g_bridge->pad_buttons[p] & 0x3Fu;
        if (a[0] >= 0x40) b |= 0x1000u;
        if (a[1] >= 0x40) b |= 0x2000u;
        if (a[2] >= 0x40) b |= 0x4000u;
        if (a[3] >= 0x40) b |= 0x8000u;
        if (a[5] >= 0x40 || a[6] >= 0x40) b |= 0x100u;
        if (a[4] >= 0x40 || a[7] >= 0x40) b |= 0x200u;
        int x = g_bridge->pad_lx[p], y = g_bridge->pad_ly[p];
        if (y > 16000) b |= 1u;
        if (y < -16000) b |= 2u;
        if (x < -16000) b |= 4u;
        if (x > 16000) b |= 8u;
    }
    return b;
}
static void kb_input(void)
{
    u32 b = kb_buttons(), hit = b & ~g_kb_held;
    if (b & 15u && (b & 15u) == (g_kb_held & 15u)) { if (++g_kb_rep > 18u && g_kb_rep % 4u == 0u) hit |= b & 15u; }
    else g_kb_rep = 0;
    g_kb_held = b;
    for (u32 p = 0; p < 2u; p++) {
        g_kb_turn += fc_stick(g_bridge->pad_rx[p], 0) * 0.05f;
        g_kb_zoom += fc_stick(g_bridge->pad_ry[p], 0) * 0.02f;
    }
    if (g_kb_zoom < 0.0f) g_kb_zoom = 0.0f;
    if (g_kb_zoom > 1.0f) g_kb_zoom = 1.0f;
    if (g_kb_t < 30u) return;                                    /* the A press that opened the screen */
    if (g_kb_busy) {
        if (g_kb_busy == 1) return;
        if (hit & 0x3010u) { if (g_kb_busy == 2) g_kb_exit = 1; g_kb_busy = 0; }
        return;
    }
    if (g_kb_ask) {
        if (hit & 0x1000u) g_kb_exit = 1;
        if (hit & 0x2000u) g_kb_ask = 0;
        return;
    }
    if (g_kb_edit) { kb_type(hit); return; }
    if (g_kb_pick) {
        if (hit & 1u) g_kb_py = (g_kb_py + 15u) & 15u;
        if (hit & 2u) g_kb_py = (g_kb_py + 1u) & 15u;
        if (hit & 4u) g_kb_px = (g_kb_px + 15u) & 15u;
        if (hit & 8u) g_kb_px = (g_kb_px + 1u) & 15u;
        if (hit & 15u) *kb_colour() = g_kb_pal[16u * g_kb_py + g_kb_px];
        if (hit & 0xF010u) g_kb_pick = 0;
        return;
    }
    if (hit & 0x100u) g_kb_page = (g_kb_page + 4u) % 5u;
    if (hit & 0x200u) g_kb_page = (g_kb_page + 1u) % 5u;
    KbRow r[24];
    u32 n = kb_rows(g_kb_page, r), *row = &g_kb_row[g_kb_page];
    if (hit & 1u) *row = (*row + n - 1u) % n;
    if (hit & 2u) *row = (*row + 1u) % n;
    KbRow c = r[*row];
    if (hit & 4u) kb_change(c, -1);
    if (hit & 8u) kb_change(c, 1);
    if (hit & 0xC000u) {
        int y = !(hit & 0x4000u);
        if (c.kind == KR_SKIN) kb_open_pick(3);
        else if (c.kind == KR_PART && g_kb.part[g_kb.body][c.arg] >= 0) kb_open_pick(y ? 2 : 1);
        else if (c.kind == KR_ATT) {                              /* another kind of attack */
            int v = g_kb.att[g_kb.body][c.arg];
            u32 l = g_kb_at[v].list;
            do l = y ? (l % 12u) + 1u : (l + 10u) % 12u + 1u; while (({ u32 i = 0; while (i < g_kb_nat && g_kb_at[i].list != l) i++; v = (int)i; i; }) >= g_kb_nat);
            g_kb.att[g_kb.body][c.arg] = v;
            kb_play(&g_kb_at[v].b, 1);
        }
    }
    if (hit & 0x1000u) {
        if (c.kind == KR_ATT) kb_play(&g_kb_at[g_kb.att[g_kb.body][c.arg]].b, 1);
        else if (c.kind == KR_NAME) { g_kb_edit = 1; g_kb_pos = 0; }
        else if (c.kind == KR_RANDOM) { kb_random(); kb_play(&g_kb_st[g_kb.stance[g_kb.body]].b, 0); }
        else if (c.kind == KR_MAKE) kb_save();
        else if (c.kind == KR_LEAVE) g_kb_ask = 1;
    }
    if (hit & 0x2000u) g_kb_ask = 1;
}
#define KB_GOLD 0xFFE8C060u
#define KB_WHITE 0xFFF4EEE0u
#define KB_DIM 0xFF9A948Au
static void kb_upper(char *c) { for (; *c; c++) if (*c >= 'a' && *c <= 'z') *c -= 32; }
static void kb_row_text(KbRow r, char *left, char *right, u32 *sw)
{
    u32 s = g_kb.body;
    sw[0] = sw[1] = 0;
    left[0] = right[0] = 0;
    const char *l = "", *v = "";
    char num[2] = { 0, 0 };
    if (r.kind == KR_BODY) { l = "BODY"; v = s ? "FEMALE" : "MALE"; }
    else if (r.kind == KR_SKIN) { l = "SKIN"; sw[0] = 0xFF000000u | g_kb.skin; }
    else if (r.kind == KR_PART) {
        l = g_kb_cat[s][r.arg].title;
        int p = g_kb.part[s][r.arg];
        v = p < 0 ? "NONE" : g_kb_part[g_kb_cat[s][r.arg].first + (u32)p].label;
        if (p >= 0) { sw[0] = 0xFF000000u | g_kb.c1[s][r.arg]; sw[1] = 0xFF000000u | g_kb.c2[s][r.arg]; }
    } else if (r.kind == KR_STANCE) { l = "STANCE"; v = g_kb_st[g_kb.stance[s]].label; }
    else if (r.kind == KR_ATT) { l = kb_slot_name[r.arg]; v = g_kb_at[g_kb.att[s][r.arg]].label; }
    else if (r.kind == KR_SP) { l = "SPECIAL "; num[0] = (char)('1' + r.arg); v = g_kb.sp[r.arg] < 0 ? "NONE" : g_kb_mv[0][g_kb.sp[r.arg]].label; }
    else if (r.kind == KR_FAT) { l = "FATALITY"; v = g_kb.fat < 0 ? "NONE" : g_kb_mv[1][g_kb.fat].label; }
    else if (r.kind == KR_HK) { l = "HARA-KIRI"; v = g_kb.hk < 0 ? "NONE" : g_kb_mv[2][g_kb.hk].label; }
    else if (r.kind == KR_WEAPON) { l = "WEAPON"; v = g_kb.weapon < 0 ? "NONE" : g_kb_wp[g_kb.weapon][1]; }
    else if (r.kind == KR_VOICE) { l = "VOICE"; v = g_kb_nvo ? g_kb_vo[g_kb.voice[s]] : "NONE"; }
    else if (r.kind == KR_NAME) { l = "NAME"; v = g_kb.name; }
    else if (r.kind == KR_RANDOM) l = "RANDOM FIGHTER";
    else if (r.kind == KR_MAKE) l = "KREATE THIS FIGHTER";
    else if (r.kind == KR_LEAVE) l = "LEAVE";
    kb_cat(left, 40u, l); kb_cat(left, 40u, num); kb_cat(right, 64u, v);
    kb_upper(right);
}
static void kb_box(const char *a, const char *b, const char *c)
{
    mkd_ui_rect(100, 190, 540, 290, 0xF0101016u);
    mkd_ui_rect(100, 190, 540, 192, KB_GOLD); mkd_ui_rect(100, 288, 540, 290, KB_GOLD);
    mkd_ui_text(320, 205, 13, KB_GOLD, a, 1);
    float w = mkd_ui_text(0, 0, 9, 0, b, 0);
    mkd_ui_text(320, 233, w > 420.0f ? 9.0f * 420.0f / w : 9.0f, KB_WHITE, b, 1);
    mkd_ui_text(320, 262, 9, KB_DIM, c, 1);
}
static void kb_ui(void)
{
    const float X = 24, W = 268, Y0 = 92, H = 24;
    mkd_ui_text(X, 26, 17, KB_GOLD, "KREATE-A-FIGHTER", 0);
    float x = X;
    for (u32 i = 0; i < 5u; i++) {
        float w = mkd_ui_text(x, 60, 8, i == g_kb_page ? KB_GOLD : KB_DIM, kb_pages[i], 0);
        if (i == g_kb_page) mkd_ui_rect(x, 72, x + w, 74, KB_GOLD);
        x += w + 11;
    }
    KbRow r[24];
    u32 n = kb_rows(g_kb_page, r), cur = g_kb_row[g_kb_page], show = 13u, top = 0;
    if (n > show) { top = cur > 6u ? cur - 6u : 0u; if (top + show > n) top = n - show; }
    mkd_ui_rect(X - 8, Y0 - 8, X + W, Y0 + H * (float)(n < show ? n : show) + 2, 0xB0101016u);
    for (u32 i = top; i < n && i < top + show; i++) {
        char l[40], v[64];
        u32 sw[2];
        float y = Y0 + H * (float)(i - top);
        kb_row_text(r[i], l, v, sw);
        if (i == cur) { mkd_ui_rect(X - 8, y - 5, X + W, y + H - 6, 0xD0602010u); mkd_ui_rect(X - 8, y - 5, X - 5, y + H - 6, KB_GOLD); }
        mkd_ui_text(X, y, 8, i == cur ? KB_WHITE : KB_GOLD, l, 0);
        float xe = X + W - 8;
        for (int k = 1; k >= 0; k--) if (sw[k]) { mkd_ui_rect(xe - 11, y - 2, xe + 1, y + 11, 0xFF000000u); mkd_ui_rect(xe - 10, y - 1, xe, y + 10, sw[k]); xe -= 15; }
        float vw = mkd_ui_text(0, 0, 8, 0, v, 0), room = xe - (X + 98), hh = vw > room && vw > 1.0f ? 8.0f * room / vw : 8.0f;
        if (v[0]) mkd_ui_text(xe, y + (8.0f - hh) * 0.5f, hh, i == cur ? KB_WHITE : 0xFFC8C0B0u, v, 2);
    }
    if (n > show) mkd_ui_text(X + W - 8, Y0 + H * (float)show + 6, 7, KB_DIM, cur + 6u < n ? "MORE BELOW" : "", 2);
    KbRow c = r[cur];
    const char *h1 = "LEFT / RIGHT  CHANGE", *h2 = "LT / RT  PAGE     RIGHT STICK  TURN, ZOOM     B  LEAVE";
    char info[120];
    info[0] = 0;
    if (c.kind == KR_PART) h1 = "LEFT / RIGHT  CHANGE     X  COLOUR 1     Y  COLOUR 2";
    if (c.kind == KR_SKIN) h1 = "LEFT / RIGHT  CHANGE     X  ANY COLOUR";
    if (c.kind == KR_ATT) {
        h1 = "LEFT / RIGHT  CHANGE     X / Y  KIND OF ATTACK     A  SHOW";
        kb_cat(info, sizeof info, kb_lists[g_kb_at[g_kb.att[g_kb.body][c.arg]].list]);
    }
    if ((c.kind == KR_SP && g_kb.sp[c.arg] >= 0) || (c.kind == KR_FAT && g_kb.fat >= 0) || (c.kind == KR_HK && g_kb.hk >= 0)) {
        const KbMove *m = c.kind == KR_HK ? &g_kb_mv[2][g_kb.hk] : &g_kb_mv[c.kind == KR_FAT][c.kind == KR_FAT ? g_kb.fat : g_kb.sp[c.arg]];
        kb_cat(info, sizeof info, m->who); kb_cat(info, sizeof info, "'S:  ");
        kb_cat(info, sizeof info, m->dirs); kb_cat(info, sizeof info, " + "); kb_cat(info, sizeof info, m->btn);
    }
    if (c.kind == KR_WEAPON && g_kb.weapon >= 0) {
        kb_cat(info, sizeof info, g_kb_wp[g_kb.weapon][0]);
        kb_cat(info, sizeof info, "'S WEAPON STYLE, YOUR SECOND STYLE IN A FIGHT");
    }
    if (c.kind == KR_HK && !info[0]) kb_cat(info, sizeof info, "DONE BY YOUR FIGHTER WHEN BEATEN, DURING FINISH HIM");
    if (c.kind >= KR_NAME && c.kind != KR_WEAPON && c.kind != KR_HK) h1 = "A  CHOOSE";
    if (g_kb_edit) h1 = "UP / DOWN  LETTER     LEFT / RIGHT  MOVE     X  CLEAR     A  DONE";
    kb_upper(info);
    if (info[0]) mkd_ui_text(X, 420, 8, KB_WHITE, info, 0);
    mkd_ui_rect(0, 438, 720, 480, 0xA0101016u);
    mkd_ui_text(X, 444, 7, KB_WHITE, h1, 0);
    mkd_ui_text(X, 459, 7, KB_DIM, h2, 0);
    mkd_ui_text(700, 26, 13, KB_WHITE, g_kb.name, 2);
    if (g_kb_edit) {
        char p[20];
        str_copy_lim(p, sizeof p, g_kb.name);
        float x0, w = mkd_ui_text(0, 0, 13, 0, p, 0);
        char ch[2] = { p[g_kb_pos], 0 };
        p[g_kb_pos] = 0;
        x0 = 700 - w + mkd_ui_text(0, 0, 13, 0, p, 0);
        float cw = ch[0] > ' ' ? mkd_ui_text(0, 0, 13, 0, ch, 0) : 8.0f;
        if (g_kb_t & 16u) mkd_ui_rect(x0, 43, x0 + cw, 45, KB_GOLD);
    }
    if (g_kb_pick) {
        const float gx = 310, gy = 92, k = 13;
        mkd_ui_rect(gx - 8, gy - 24, gx + 16 * k + 8, gy + 16 * k + 8, 0xF0101016u);
        mkd_ui_text(gx, gy - 17, 8, KB_GOLD, g_kb_pick == 3 ? "SKIN COLOUR" : g_kb_pick == 2 ? "COLOUR 2" : "COLOUR 1", 0);
        mkd_ui_rect(gx + (float)g_kb_px * k - 2, gy + (float)g_kb_py * k - 2, gx + (float)g_kb_px * k + k + 1, gy + (float)g_kb_py * k + k + 1, 0xFFFFFFFFu);
        for (u32 i = 0; i < 256u; i++) {
            float a = gx + (float)(i & 15u) * k, b = gy + (float)(i >> 4) * k;
            mkd_ui_rect(a, b, a + k - 1, b + k - 1, 0xFF000000u | g_kb_pal[i]);
        }
    }
    if (g_kb_ask) kb_box("LEAVE KREATE-A-FIGHTER?", "THIS FIGHTER WILL BE LOST", "A  LEAVE        B  STAY");
    if (g_kb_busy == 1) kb_box("KREATING YOUR FIGHTER", "THIS TAKES A MOMENT", &"..."[2 - g_kb_t / 20u % 3u]);
    if (g_kb_busy == 2) kb_box("FIGHTER KREATED", g_kb_msg, "A  BACK TO THE MAIN MENU");
    if (g_kb_busy == 3) kb_box("SOMETHING WENT WRONG", g_kb_msg, "A  BACK");
}

/* ---------------------------------------------------------------- once per frame, from shim_D3DSwap */
static void kb_camera(void)
{
    u32 cam = *(u32 *)0x0046B8B4u, f = cam ? CYU(cam + 4u) : 0u;
    if (!f) return;
    if (CYU(cam + 0x18u) != (u32)fc_begin) { g_fc_begin = CYU(cam + 0x18u); CYU(cam + 0x18u) = (u32)fc_begin; memcpy(g_fc_game, (void *)(f + 0x10u), 64); }
    g_fc_cam = cam; g_fc_on = 1; g_fc_no_ui = 1;
    static float yaw = 0.0f, dist = 3.1f, up = 0.98f; static int env;
    if (!env) {                                                    /* MKD_KB_CAM="<yaw deg> <distance cm> <height cm>" */
        const char *e = getenv("MKD_KB_CAM");
        env = 1;
        if (e) { yaw = (float)(int)rs_num(e) * 0.01745329f; while (*e && *e != ' ') e++; if (*e) dist = (float)(int)rs_num(++e) * 0.01f; while (*e && *e != ' ') e++; if (*e) up = (float)(int)rs_num(++e) * 0.01f; }
    }
    int head = g_kb_page == 0 && g_kb_row[0] >= 2u && !g_kb_busy;     /* closer for face and hair */
    static float z, lift, push = 0.24f;
    float want = g_kb_zoom > (head ? 0.62f : 0.0f) ? g_kb_zoom : head ? 0.62f : 0.0f;
    float lift_t = 0.55f * want, push_t = 0.24f;
    if (g_kb_pick) {        /* colour grid open: close on the part being coloured, fighter right of the grid */
        static const float at[KB_NCAT] = { 0.62f, 0.66f, 0.66f, 0.62f, 0.28f, 0.18f, -0.80f, -0.95f, -0.12f,
                                           -0.65f, 0.28f, 0.18f, -0.90f };      /* height above `up`, m */
        static const float zz[KB_NCAT] = { 0.55f, 0.55f, 0.55f, 0.55f, 0.32f, 0.32f, 0.28f, 0.38f, 0.38f,
                                           0.32f, 0.32f, 0.32f, 0.32f };
        KbRow r[24];
        kb_rows(g_kb_page, r);
        KbRow c = r[g_kb_row[g_kb_page]];
        if (g_kb_pick == 3 || c.kind != KR_PART) { want = 0.15f; lift_t = 0.0f; }
        else { want = zz[c.arg]; lift_t = at[c.arg] * (g_kb.body ? 0.94f : 1.0f); }
        push_t = 0.46f;
    }
    z += (want - z) * 0.12f;
    lift += (lift_t - lift) * 0.12f;
    push += (push_t - push) * 0.12f;
    float d = dist * (1.0f - 0.72f * z), h = g_kb_ground + up + lift, side = push * d, tilt = 0.0f;
    if (h < g_kb_ground + 0.55f) { tilt = 0.5f * (g_kb_ground + 0.55f - h) / d; h = g_kb_ground + 0.55f; }   /* low parts: stay above the floor, look down */
    g_fc_yaw = yaw; g_fc_pitch = -0.03f - tilt;
    fc_matrix();
    /* the fighter stands at the origin, right of the menu: the camera sits to the left of him (m[0..2] = the picture's left) */
    g_fc_pos[0] = -g_fc_m[8] * d + g_fc_m[0] * side;
    g_fc_pos[2] = -g_fc_m[10] * d + g_fc_m[2] * side;
    g_fc_pos[1] = h;
    fc_matrix();
}
static void kb_tick(void)
{
    if (!g_kb_on || !g_bridge) return;
    u32 f0 = rs_fighter(0), f1 = rs_fighter(1);
    if (!f0 || !f1 || !ar_skel(0) || !ar_skel(1) || !*(u32 *)0x0046B8B4u) { bridge_drop_2d(); g_kb_seen = 0; g_kb_t = 0; return; }   /* loading */
    if (!g_kb_t++) {
        g_kb_ground = CYF(ar_skel(0) + 0x70u);
        if (g_kb_ground < -5.0f || g_kb_ground > 5.0f) g_kb_ground = 0.0f;
        memset(g_kb_key, 0, sizeof g_kb_key);
        for (int p = 0; p < 2; p++) memcpy(g_kb_home[p], (const void *)(ar_skel(p) + 0xA0u), 12);
        kb_play(&g_kb_st[g_kb.stance[g_kb.body]].b, 0);
        printf("[kreate] builder open: stage %u, fighters %u %u, ground %d mm\n", *(u32 *)0x00620F38u, *(u32 *)0x00621018u, *(u32 *)0x00621084u, (int)(1000.0f * g_kb_ground));
    }
    for (int p = 0; p < 2; p++) {           /* they stay put: one pushed out of the game's view is not drawn, nor previewed */
        u32 o = ar_skel(p);
        CYF(o + 0xA0u) = g_kb_home[p][0]; CYF(o + 0xA8u) = g_kb_home[p][2];
    }
    if (getenv("MKD_DBG_KB") && (g_kb_t % 120u) == 0u)
        printf("[kreate] t %u hp %.2f %.2f pos %.2f %.2f / %.2f %.2f state %X %X\n", g_kb_t, CYF(0x620FD0u), CYF(0x62103Cu),
                g_kb_home[0][0], g_kb_home[0][2], g_kb_home[1][0], g_kb_home[1][2],
                rs_fighter(0) ? CYU(rs_fighter(0) + 0x214u) : 0u, rs_fighter(1) ? CYU(rs_fighter(1) + 0x214u) : 0u);
    CYF(0x620FD0u) = CYF(0x62103Cu) = 1.0f;
    {   /* the hidden body (a CPU practice dummy) jumped in and hit the preview: once its fighter task is in the stance (0x6FE00), park it */
        u32 tk = *(u32 *)0x00621094u;
        if (tk && CYU(tk + 0x30u) == 0x0006FE00u) ((void (*)(u32, u32))0x0013BB40u)(tk, 0x0013B4B0u);
    }   /* nobody gets hurt: a hit practice dummy fights back and knocked the preview about */
    kb_poll();
    kb_input();
    kb_pose();
    kb_resolve(g_kb_now);
    kb_camera();
    fc_props(1);
    bridge_drop_2d();
    for (u32 i = 0; i < g_bridge->cmd3d_count; i++) g_bridge->cmds3d[i].order2d = 0;
    kb_ui();
    g_kb_seen = 0;
}

/* ---------------------------------------------------------------- opening and leaving, inside the game's own processes */
static u32 kb_stage(void)
{
    for (u32 i = 0; i < g_ar_n; i++) {
        const char *n = (const char *)g_ar_list[(AR_STOCK + i) * 4u + 1u];
        for (; n && *n; n++) if (!memcmp(n, "SCHOOL", 6)) return AR_BASE + i;
    }
    *(u32 *)0x0061E76Cu = (*(u32 *)0x0061E76Cu & 0xFFFFu) | 0x10000u;      /* the school, not the field (arena.inc.c `mission`) */
    return 26u;                                                          /* the same place, as Konquest's own stage */
}
static float kb_open(void)               /* the game state's process: what the select screen does before a Practice match */
{
    int who = *(int *)0x0046CDB4u;
    g_kb_port = *(int *)(who ? 0x00621030u : 0x00620FC4u);
    if (g_kb_port < 0 || g_kb_port > 3) g_kb_port = 0;
    *(u32 *)0x0046CDB4u = 0;
    ((void (*)(u32))0x0006AA90u)(0x00620FC4u);
    ((void (*)(u32))0x0006AA90u)(0x00621030u);
    ((void (*)(u32, int))0x0006A9E0u)(0x00620FC4u, g_kb_port);
    *(u32 *)0x0062110Cu |= 2u;
    ((void (*)(u32))0x0006AB10u)(4u);
    *(u32 *)0x0062110Cu &= ~2u;
    *(u32 *)0x00620FC8u = 0; *(u32 *)0x00621034u = 1;
    *(u32 *)0x00620FCCu = 2;
    *(u32 *)0x00621018u = g_kb_id[0]; *(u32 *)0x00621084u = g_kb_id[1];
    *(u32 *)0x00620FD8u = *(u32 *)0x00621044u = 0;
    *(float *)0x00620FD4u = *(float *)0x00621040u = 1.0f;
    *(u32 *)0x0062031Cu = *(u32 *)0x00620F38u = kb_stage();
    rs_yield(2.0f);
    ((void (*)(u32, u32))0x000E0190u)(2u, 0x00081F80u);
    return 0.0f;
}
/* call 0x15AD30 in the main menu's loop (0xE38E6), right before it starts the chosen mode */
static void shim_kb_mode(void)
{
    ((void (*)(void))0x0015AD30u)();
    if (*(u32 *)0x0046CDB8u != KB_MODE) return;
    if (!g_kb_id[0] || !g_kb_id[1] || !kb_load()) { ((void (*)(u32, u32))0x000E0190u)(6u, 0x000E3770u); return; }
    kb_defaults();
    g_kb_on = 1; g_kb_exit = g_kb_pick = g_kb_edit = g_kb_ask = g_kb_busy = 0; g_kb_page = 0; g_kb_t = 0; g_kb_seen = 0;
    memset(g_kb_row, 0, sizeof g_kb_row);
    g_kb_turn = 0.35f; g_kb_zoom = 0.0f;
    ((void (*)(u32))0x001BC170u)(4u);
    ((void (*)(u32, u32))0x000E0190u)(1u, (u32)kb_open);
}
/* the match loop asks this every tick whether the round goes on */
static u32 shim_kb_round(void)
{
    if (!g_kb_on) return ((u32 (*)(void))0x000832A0u)();
    if (!g_kb_exit) return 1u;
    g_kb_on = g_kb_exit = 0;
    fc_off();
    fc_props(0);
    ((void (*)(void))0x000828D0u)();
    ((void (*)(u32, u32))0x000E0190u)(6u, 0x000E3770u);
    return 1u;
}

/* ---------------------------------------------------------------- the fighters in the roster */
static void kb_roster(void)              /* from apply_roster: the two neutral fighters, not on the select screen */
{
    if (!kr_unlocked()) return;
    static const char *const f[2] = { "blank_male.ini", "blank_female.ini" };
    char path[600];
    for (u32 i = 0; i < 2u; i++) {
        u32 id = g_rs_count, no = g_rs_norder;
        if (!kb_path(path, sizeof path, f[i])) return;
        rs_apply_file(path);
        g_rs_norder = no;
        if (g_rs_count == id + 1u) g_kb_id[i] = id;
    }
    g_rs_spare = 12u;                    /* fighters made in this session */
}
static int kb_register(const char *mod_dir)
{
    char path[600];
    str_copy_lim(path, sizeof path, mod_dir);
    kb_cat(path, sizeof path, "/files");
    if (g_n_mod_dirs < MAX_MOD_DIRS && str_len_u(path) < sizeof g_mod_dirs[0]) {      /* first in the list: the newest mod wins */
        for (int i = g_n_mod_dirs; i > 0; i--) { memcpy(g_mod_dirs[i], g_mod_dirs[i - 1], sizeof g_mod_dirs[0]); g_mod_dir_len[i] = g_mod_dir_len[i - 1]; }
        str_copy_lim(g_mod_dirs[0], sizeof g_mod_dirs[0], path);
        g_mod_dir_len[0] = str_len_u(path);
        g_n_mod_dirs++;
    }
    u32 id = g_rs_count, had = g_ps_nlist;
    if (id >= g_rs_limit) { printf("[kreate] no room for more fighters before a restart\n"); return 1; }
    str_copy_lim(path, sizeof path, mod_dir);
    kb_cat(path, sizeof path, "/roster.ini");
    rs_apply_file(path);
    if (g_rs_count != id + 1u) return 0;
    if (g_rs_vbase[id]) patch_jmp(0x001B6EB0u, (void *)rs_plyr_snd_req);
    apply_specials();
    apply_harakiri();
    apply_sidekicks();
    mod_refresh_packs();
    if (had) { u32 n = ps_make_list(); g_ps_npages = 1u + (n + g_ps_per_page - 1u) / g_ps_per_page; if (g_ps_npages > PS_MAX_PAGES) g_ps_npages = PS_MAX_PAGES; }
    else apply_select_page2();
    g_ps_built = 0;
    printf("[kreate] fighter %u is on the select screen\n", id);
    return 1;
}
static void apply_kreate(void)
{
    if (!g_kb_id[0]) return;
    rs_patch_call(0x000E38E6u, (void *)shim_kb_mode);
    rs_patch_call(0x00082514u, (void *)shim_kb_round);
}
