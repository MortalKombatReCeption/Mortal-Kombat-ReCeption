/* Data-only extras for mod fighters (#included by roster.inc.c after plugins.inc.c). Replaces the compiled mod
 * code (TinyCC plugins) mods used before: everything here is set with roster.ini lines in a [fighter] section.
 *
 *   anim = <anim id> <file.mka>
 *       the fighter plays this animation file (MKA3, e.g. exported by the Blender add-on or made by the editor)
 *       instead of animation <anim id>: 0..99 = its style's own slots, 100..399 = shared ones (hit reactions,
 *       getting up ...), 400.. = its main pack's own. The file is read from the mod folder (path relative to it).
 *   back_weapons = <model> <weapon style 1-3> <bone> <x y z> <tilt> <lean> <length> [flip] [mirror_turn]
 *       two copies of an sh_ model crossed on the bone (9 = upper back) while he fights in any other style
 *       (e.g. a pair of blades); in the weapon style they go (the game puts them in his hands).
 *   hand_prop = <anim id> <model> <bone> <x y z> <turn x y z>
 *       an unskinned sh_ model on a bone for as long as animation <anim id> plays (e.g. a bow while a
 *       shooting animation runs); facing left it goes to the other hand (bones 24 / 25).
 *   spear = <hand desc proc #> <hip desc proc #> <9 main anim slots>
 *       Scorpion's spear (native 1138) for any fighter. The engine picks the spear's hand / hip place (data procs
 *       in the main module, *_spear_hand_desc / *_spear_hip_desc) and its animations by fighter id: Scorpion /
 *       Monster / both Shujinkos only, anything else used Scorpion's main slots 0, 1, 2 (throw, loop, tug),
 *       20 (the victim's dizzy) and 24..28 (the victim pulled in), which other fighters use for their own moves.
 *       The 9 numbers = the fighter's own main slots holding those animations, in that order; they are put into
 *       his animation table while a spear is under way (from native 1138 until 2 s after it ended). The fighter's
 *       startup scripts make the spear with n789(&<hip desc>) like Scorpion's; tools/editor/add_spear.py adds it.
 * Script op (native 52 arg 0 = 0xF1, or the old plugin call "aim_projectile"): turn the projectile just launched
 * towards the opponent's chest, at most 30 degrees. */

#define MP_MAX_ANIM 64
#define MP_MAX_PROP 16
typedef struct { u16 fid, id; u32 rec; u32 style; } MpAnim;     /* style 0 = any, else only while style slot style-1 is active */
typedef struct { u16 fid; char model[24]; int style, bone, flip, mirror; float c[3], tilt, lean, len; } MpBack;
typedef struct { u16 fid, anim; char model[24]; int bone; float off[3], ang[3]; } MpHand;
typedef struct { u16 fid, hand, hip; u8 slot[9]; } MpSpear;
#define MP_MAX_SPEAR 16
static MpSpear g_mp_spear[MP_MAX_SPEAR];
static u32 g_mp_nspear;
static MpAnim g_mp_anim[MP_MAX_ANIM];
static MpBack g_mp_back[MP_MAX_PROP];
static MpHand g_mp_hand[MP_MAX_PROP];
static u32 g_mp_nanim, g_mp_nback, g_mp_nhand;
/* lines of the [fighter] section being read: committed when its fighter id is known */
static char g_mp_pend[24][200];
static u32 g_mp_npend;
static int mp_dbg(void) { static int v = -1; if (v < 0) v = getenv("MKD_DBG_MODPROPS") != 0; return v; }

static void mp_reset(void) { g_mp_npend = 0; }
static int mp_key(const char *k)
{
    return rs_streq_ci(k, "anim") || rs_streq_ci(k, "back_weapons") || rs_streq_ci(k, "hand_prop")
        || rs_streq_ci(k, "spear");
}
static void mp_pend(const char *k, const char *v)
{
    if (g_mp_npend >= 24u) return;
    snprintf(g_mp_pend[g_mp_npend++], sizeof g_mp_pend[0], "%s %s", k, v);
}
static const char *mp_word(const char *s, char *out, u32 n)
{
    u32 i = 0;
    while (*s == ' ' || *s == '\t' || *s == ',') s++;
    while (*s && *s != ' ' && *s != '\t' && *s != ',' && *s != ';') { if (i + 1 < n) out[i++] = *s; s++; }
    out[i] = 0;
    return s;
}
static const char *mp_num(const char *s, float *f)
{
    char w[32];
    s = mp_word(s, w, sizeof w);
    const char *c = w;
    float sg = 1.0f, v = 0.0f, sc = 0.0f;
    if (*c == '-') { sg = -1.0f; c++; } else if (*c == '+') c++;
    for (; (*c >= '0' && *c <= '9') || *c == '.'; c++) {
        if (*c == '.') { sc = 1.0f; continue; }
        v = v * 10.0f + (float)(*c - '0');
        if (sc > 0.0f) sc *= 10.0f;
    }
    *f = sg * (sc > 0.0f ? v / sc : v);
    return s;
}
static u32 mp_load_mka(const char *path)
{
    int fd = open(path, 0);
    if (fd < 0) { printf("[modprops] can't open %s\n", path); return 0; }
    long sz = lseek(fd, 0, 2);
    lseek(fd, 0, 0);
    u8 *m = sz > 0x48 && sz < 0x800000 ? game_alloc((u32)sz, 16u) : 0;
    long got = 0, r;
    while (m && got < sz && (r = read(fd, m + got, (u32)(sz - got))) > 0) got += r;
    close(fd);
    if (!m || got != sz || memcmp(m, "MKA\x03", 4)) { printf("[modprops] %s is not an MKA3 animation\n", path); return 0; }
    return (u32)m;
}
static void mp_commit(u32 id, const char *roster_path)
{
    char dir[400];
    u32 d = 0;
    for (u32 i = 0; roster_path[i] && i < sizeof dir - 1; i++) if (roster_path[i] == '/' || roster_path[i] == '\\') d = i + 1;
    memcpy(dir, roster_path, d); dir[d] = 0;
    for (u32 k = 0; k < g_mp_npend; k++) {
        char key[24], w[200];
        const char *s = mp_word(g_mp_pend[k], key, sizeof key);
        if (rs_streq_ci(key, "anim") && g_mp_nanim < MP_MAX_ANIM) {
            u32 a = 0;
            s = rs_numx(s, &a);
            char opt[24];
            s = mp_word(s, w, sizeof w);
            mp_word(s, opt, sizeof opt);
            u32 st = (opt[0] == 's' || opt[0] == 'S') && opt[5] == '=' ? (u32)(opt[6] - '0') : 0u;     /* style=N */
            if (st > 3u) st = 0u;
            char path[640];
            snprintf(path, sizeof path, "%s%s", w[0] == '/' ? "" : dir, w);
            u32 rec = mp_load_mka(path);
            if (rec) {
                MpAnim *e = &g_mp_anim[g_mp_nanim++];
                g_mp_any = 1; e->fid = (u16)id; e->id = (u16)a; e->rec = rec; e->style = st;
            }
            printf("[modprops] fighter %u: anim %u <- %s%s%s\n", id, a, w, st ? (st == 1 ? " (style 1)" : st == 2 ? " (style 2)" : " (style 3)") : "", rec ? "" : " (failed)");
        } else if (rs_streq_ci(key, "back_weapons") && g_mp_nback < MP_MAX_PROP) {
            MpBack *b = &g_mp_back[g_mp_nback++];
            float f;
            b->fid = (u16)id;
            s = mp_word(s, b->model, sizeof b->model);
            s = mp_num(s, &f); b->style = (int)f;
            s = mp_num(s, &f); b->bone = (int)f;
            for (int i = 0; i < 3; i++) s = mp_num(s, &b->c[i]);
            s = mp_num(s, &b->tilt); s = mp_num(s, &b->lean); s = mp_num(s, &b->len);
            s = mp_word(s, w, sizeof w); b->flip = w[0] == '1';
            mp_word(s, w, sizeof w); b->mirror = w[0] ? w[0] == '1' : 1;
            printf("[modprops] fighter %u: back weapons %s (style %d, bone %d)\n", id, b->model, b->style, b->bone);
        } else if (rs_streq_ci(key, "spear") && g_mp_nspear < MP_MAX_SPEAR) {
            MpSpear *e = &g_mp_spear[g_mp_nspear];
            u32 v = 0;
            int ok = 1;
            e->fid = (u16)id;
            s = rs_numx(s, &v); e->hand = (u16)v; ok &= v != 0;
            s = rs_numx(s, &v); e->hip = (u16)v; ok &= v != 0;
            for (int i = 0; i < 9; i++) { v = 0xFFu; s = rs_numx(s, &v); e->slot[i] = (u8)v; ok &= v < 0x80u; }
            if (ok) g_mp_nspear++;
            printf("[modprops] fighter %u: spear (hand desc #%u, hip desc #%u)%s\n", id, e->hand, e->hip,
                   ok ? "" : " - bad line, needs 2 proc numbers and 9 slots");
        } else if (rs_streq_ci(key, "hand_prop") && g_mp_nhand < MP_MAX_PROP) {
            MpHand *h = &g_mp_hand[g_mp_nhand++];
            u32 a = 0;
            float f;
            h->fid = (u16)id;
            s = rs_numx(s, &a); h->anim = (u16)a;
            s = mp_word(s, h->model, sizeof h->model);
            s = mp_num(s, &f); h->bone = (int)f;
            for (int i = 0; i < 3; i++) s = mp_num(s, &h->off[i]);
            for (int i = 0; i < 3; i++) s = mp_num(s, &h->ang[i]);
            printf("[modprops] fighter %u: %s on bone %d during anim %u\n", id, h->model, h->bone, a);
        }
    }
    g_mp_npend = 0;
}

/* anim lookups (shim_anim_by_id / rs_aswap_rec): the fighter's own file for this id, else 0 */
/* f = fighter record (+0x1AC fighter id, +0x2D8 active style slot 0-2) */
static int mp_style_ok(u32 f, const MpAnim *e)
{
    return !e->style || CYU(f + 0x2D8u) == e->style - 1u;
}
static u32 mp_anim(u32 f, int id)
{
    u32 fid = CYU(f + 0x1ACu);
    for (u32 k = 0; k < g_mp_nanim; k++)
        if (g_mp_anim[k].fid == fid && g_mp_anim[k].id == (u32)id && mp_style_ok(f, &g_mp_anim[k])) return g_mp_anim[k].rec;
    return 0;
}
/* the game's own record for anim id `id` of fighter record f (no files of ours) */
static u32 mp_orig_rec(u32 f, u32 id)
{
    if (id >= 400u && id < 600u) return CYU(f + 0x2E8u + 4u * (id - 400u));
    if (id >= 100u && id < 400u) return CYU(0x005FE540u + 4u * (id - 100u));
    if (id < 100u) { u32 st = CYU(f + 0x2DCu); return st ? CYU(st + 0x44u + 4u * id) : 0u; }
    return 0;
}
/* a record the game takes straight from a table (stance, walks, hit reactions): ours instead, f = the fighter
 * record of the running script */
static u32 mp_anim_rec(u32 f, u32 rec)
{
    u32 fid = CYU(f + 0x1ACu);
    for (u32 k = 0; k < g_mp_nanim; k++)
        if (g_mp_anim[k].fid == fid && mp_style_ok(f, &g_mp_anim[k]) && mp_orig_rec(f, g_mp_anim[k].id) == rec) return g_mp_anim[k].rec;
    return 0;
}
/* the record the fighter's anim id names now (our file, else the game's), for hand_prop */
static u32 mp_rec_of(u32 f, u32 id)
{
    u32 r = mp_anim(f, (int)id);
    return r ? r : mp_orig_rec(f, id);
}

static u32 ar_anim_proc(u32 f);
typedef struct { u32 obj, oid, m; } MpObj;
static struct { u32 skel, sid, wait; MpObj pr[2]; } g_mp_bk[2];
static struct { int def; u32 obj, oid, m; } g_mp_hd[2];

static void mp_back_place(int p, const MpBack *b, int k, u32 skel)
{
    MpObj *pr = &g_mp_bk[p].pr[k];
    float side = k ? -1.0f : 1.0f, t = b->tilt * 0.0174533f, l = b->lean * 0.0174533f;
    float at[3] = { side * mkd_sin(t) * mkd_cos(l), -mkd_cos(t) * mkd_cos(l), -mkd_sin(l) };
    float grip[3] = { at[0], at[1], at[2] };
    if (b->mirror) at[0] = -at[0];                  /* the copied bone turn is mirrored left-right against the offset */
    float right[3] = { 0.0f, 0.0f, b->flip ? 1.0f : -1.0f };
    float d = right[0] * at[0] + right[1] * at[1] + right[2] * at[2];
    for (int i = 0; i < 3; i++) right[i] -= d * at[i];
    float n = mkd_sqrt(right[0] * right[0] + right[1] * right[1] + right[2] * right[2]);
    for (int i = 0; i < 3; i++) right[i] /= n;
    float up[3] = { at[1] * right[2] - at[2] * right[1], at[2] * right[0] - at[0] * right[2], at[0] * right[1] - at[1] * right[0] };
    float m[16] = { right[0], right[1], right[2], 0, up[0], up[1], up[2], 0, at[0], at[1], at[2], 0, 0, 0, 0, 1 };
    float off[3];
    for (int i = 0; i < 3; i++) off[i] = b->c[i] - grip[i] * b->len * 0.5f;    /* the blades cross half-way */
    off[2] += k ? 0.012f : -0.012f;
    pr->obj = mkd_load_prop(p, b->model);
    if (!pr->obj) return;
    pr->oid = mkd_obj_id(pr->obj);
    pr->m = mkd_attach_matrix(pr->obj, skel, (u32)b->bone, off, m);
}
static void mp_back_tick(int p)
{
    int fid = mkd_fighter_id(p);
    const MpBack *b = 0;
    for (u32 i = 0; i < g_mp_nback; i++) if (g_mp_back[i].fid == fid) b = &g_mp_back[i];
    u32 skel = b ? mkd_skeleton(p) : 0;
    if (!skel || skel != g_mp_bk[p].skel || !mkd_obj_alive(skel, g_mp_bk[p].sid)) {
        for (int k = 0; k < 2; k++) {                 /* new fight or another fighter: the old props went with the old world */
            MpObj *pr = &g_mp_bk[p].pr[k];
            if (pr->obj && mkd_obj_alive(pr->obj, pr->oid)) mkd_destroy(pr->obj);
            pr->obj = pr->oid = pr->m = 0;
        }
        g_mp_bk[p].skel = skel; g_mp_bk[p].sid = skel ? mkd_obj_id(skel) : 0; g_mp_bk[p].wait = 0;
        if (!skel) return;
    }
    /* the fighter object comes before its bones: wait until they are built and the fight runs */
    if (g_mp_bk[p].wait < 30) { if (mkd_bone(skel, (u32)b->bone) && mkd_fighter(p)) g_mp_bk[p].wait++; return; }
    int on = mkd_style_slot(p) != b->style - 1;
    for (int k = 0; k < 2; k++) {
        MpObj *pr = &g_mp_bk[p].pr[k];
        if (!pr->obj || !mkd_obj_alive(pr->obj, pr->oid)) { pr->obj = 0; mp_back_place(p, b, k, skel); }
        if (pr->obj && !pr->m) { mkd_destroy(pr->obj); pr->obj = 0; continue; }    /* try again next frame */
        if (pr->obj) mkd_show(pr->obj, on);
    }
}
static void mp_hand_off(int p)
{
    if (g_mp_hd[p].obj && mkd_obj_alive(g_mp_hd[p].obj, g_mp_hd[p].oid)) {
        if (g_mp_hd[p].m) mkd_detach(g_mp_hd[p].m);
        mkd_destroy(g_mp_hd[p].obj);
        if (mp_dbg()) printf("[modprops] player %d: prop off\n", p + 1);
    }
    g_mp_hd[p].obj = g_mp_hd[p].oid = g_mp_hd[p].m = 0;
    g_mp_hd[p].def = -1;
}
static void mp_hand_tick(int p)
{
    u32 f = mkd_fighter(p), skel = mkd_skeleton(p);
    int want = -1;
    if (f && skel && g_mp_nhand) {
        u32 pr = ar_anim_proc(f), ctl = pr ? ((u32 (*)(u32))0x0013BDF0u)(pr) : 0u, cur = ctl ? CYU(ctl + 0x2Cu) : 0u;
        for (u32 i = 0; cur && i < g_mp_nhand; i++)
            if (g_mp_hand[i].fid == CYU(f + 0x1ACu) && mp_rec_of(f, g_mp_hand[i].anim) == cur) want = (int)i;
    }
    if (g_mp_hd[p].obj && (!mkd_obj_alive(g_mp_hd[p].obj, g_mp_hd[p].oid) || want != g_mp_hd[p].def)) mp_hand_off(p);
    if (want < 0 || g_mp_hd[p].obj) return;
    const MpHand *h = &g_mp_hand[want];
    u32 obj = mkd_load_prop(p, h->model);
    if (!obj) { g_mp_hd[p].def = want; return; }      /* no such model: don't retry every frame of the anim */
    float a[3], o[3];
    int bone = h->bone, mir = (CYU(skel + 8u) >> 17) & 1u;
    for (int k = 0; k < 3; k++) { a[k] = h->ang[k] * 0.01745329f; o[k] = h->off[k]; }
    if (mir) {                                        /* facing left: the other hand */
        if (bone == 24 || bone == 25) bone = 49 - bone;
        o[0] = -o[0]; a[1] = -a[1]; a[2] = -a[2];
    }
    g_mp_hd[p].obj = obj; g_mp_hd[p].oid = mkd_obj_id(obj); g_mp_hd[p].def = want;
    g_mp_hd[p].m = mkd_attach(obj, skel, (u32)bone, o, a);
    if (mp_dbg()) printf("[modprops] player %d: %s on bone %d\n", p + 1, h->model, bone);
}
/* ---- spear (roster `spear =`): see the header */
static const u8 g_sp_engine[9] = { 0, 1, 2, 20, 24, 25, 26, 27, 28 };
static struct { u32 f; u32 old[9]; u32 idle; const MpSpear *e; } g_sp_on[2];
static const MpSpear *mp_spear_of(u32 f)
{
    u32 fid = f ? CYU(f + 0x1ACu) : 0xFFFFFFFFu;
    for (u32 k = 0; k < g_mp_nspear; k++) if (g_mp_spear[k].fid == fid) return &g_mp_spear[k];
    return 0;
}
static u32 mp_proc(u32 f, u32 n) { return ((u32 (*)(u32, u32))0x0012BFB0u)(CYU(f + 0x444u), n); }
/* n1138 (native table entry 1138, 0x1AC200): the fighter's spear animations into the engine's slots */
static void mp_spear_nat(void)
{
    u32 f = CYU(0x005FE9E0u);
    const MpSpear *e = mp_spear_of(f);
    int p = f == rs_fighter(1) ? 1 : 0;
    if (e && g_sp_on[p].f != f) {
        u32 rec[9];
        for (int i = 0; i < 9; i++) rec[i] = CYU(f + 0x2E8u + 4u * e->slot[i]);
        for (int i = 0; i < 9; i++) {
            g_sp_on[p].old[i] = CYU(f + 0x2E8u + 4u * g_sp_engine[i]);
            *(volatile u32 *)(f + 0x2E8u + 4u * g_sp_engine[i]) = rec[i];
        }
        g_sp_on[p].f = f; g_sp_on[p].e = e; g_sp_on[p].idle = 0;
        if (mp_dbg()) printf("[spear] player %d: own animations in place\n", p + 1);
    }
    if (e) g_sp_on[p].idle = 0;
    ((void (*)(void))0x001AC200u)();
}
static void mp_spear_restore(int p, int write)
{
    u32 f = g_sp_on[p].f;
    if (f && write)
        for (int i = 0; i < 9; i++) *(volatile u32 *)(f + 0x2E8u + 4u * g_sp_engine[i]) = g_sp_on[p].old[i];
    if (f && mp_dbg()) printf("[spear] player %d: animations back%s\n", p + 1, write ? "" : " (fighter gone)");
    g_sp_on[p].f = 0;
}
static void mp_spear_tick(int p)
{
    u32 f = g_sp_on[p].f;
    if (!f) return;
    if (rs_fighter(p) != f) { mp_spear_restore(p, 0); return; }
    if (CYU(f + 0x57Cu)) g_sp_on[p].idle = 0;              /* +0x57C = spear out (FUN_0014A800) */
    else if (++g_sp_on[p].idle > 120u) mp_spear_restore(p, 1);
}
/* the spear object's place: the engine sets obj+0x5C (the desc FUN_001C12D0 attaches by) only for its own
 * fighter ids; these wrap its calls at the hand (0x1617A4 / 0x162FB8) and back to the hip (0x160B05) */
static void mp_spear_hand(u32 f, u32 obj)
{
    const MpSpear *e = mp_spear_of(f);
    if (e) *(volatile u32 *)(obj + 0x5Cu) = mp_proc(f, e->hand);
    ((void (*)(u32, u32))0x001C12D0u)(f, obj);
}
static void mp_spear_hip(u32 f, u32 obj)
{
    const MpSpear *e = mp_spear_of(f);
    if (e) *(volatile u32 *)(obj + 0x5Cu) = mp_proc(f, e->hip);
    ((void (*)(u32, u32))0x001C12D0u)(f, obj);
}
/* native 52 op 0x142 (Armageddon 0x300006F, Scorpion's grab, anim frame 30): Armageddon throws the spear into the
 * kicked-away victim and tugs him back on the chain (r_throw_speartug). Here: Deception's spear rope (emitter 0x501A,
 * fn 0x161E50, as Mavado's hooks) hangs on the victim's object and ends at Scorpion's hand bone; the spear on his hip
 * (startup n789, found by its desc obj +0x5C in the foreground list 0x5FF448) is hidden meanwhile. mp_frame ends it
 * at the final kick (anim frame 94, Armageddon's reaction_xfer_him 0x199) or when the grab state 0x120C is over */
static struct { u32 f, obj, ctl, anim, rec[16]; int on; } g_sp_grab[2];
static u32 mp_spear_obj(u32 desc)
{
    u32 guard = 0;
    for (u32 l = *(u32 *)0x005FF448u; l && guard < 512u; l = CYU(l + 4u), guard++) {
        u32 o = CYU(l);
        if (o && CYU(o + 0x5Cu) == desc) return o;
    }
    return 0;
}
static void mp_spear_grab(u32 f)
{
    const MpSpear *e = mp_spear_of(f);
    u32 vic = CYU(0x005FE9D8u), skel = f ? CYU(f + 0x30u) : 0u;
    if (!e || !vic || !skel) return;
    int p = f == rs_fighter(1) ? 1 : 0;
    if (g_sp_grab[p].on) return;
    u32 o = mp_spear_obj(mp_proc(f, e->hip));
    if (o) CYU(o + 8u) |= 0x40000u;                           /* hidden while it is out on the chain */
    u32 *rec = g_sp_grab[p].rec;
    memset(rec, 0, sizeof g_sp_grab[p].rec);
    static u32 serial = 0x5000u;
    rec[1] = ++serial; rec[0x1C / 4] = f;
    u32 em = 0, pr = ((u32 (*)(u32, u32, u32, u32, u32, u32, u32, u32, u32 *))0x00138C90u)(0, 0, 100, 0x202u, 0, 0, 0x501Au, 0x00161E50u, &em);
    g_sp_grab[p].f = f; g_sp_grab[p].obj = o; g_sp_grab[p].on = 1;
    g_sp_grab[p].ctl = CYU(0x005FE9C4u);                      /* his controller + grab animation: the chain goes at the */
    g_sp_grab[p].anim = g_sp_grab[p].ctl ? CYU(g_sp_grab[p].ctl + 0x2Cu) : 0u;   /* final kick (frame 94, user report) */
    if (!pr || !em) return;
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, vic, 0u);
    CYU(em + 0x2B4u) = (u32)rec; CYU(em + 0x2B8u) = rec[1];
    CYU(em + 0x288u) = 0x19u;                                 /* right hand */
    u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), "ROPE");
    if (tex) ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
    CYU(em + 400u) |= 2u; CYF(em + 500u) = 0.1f; CYU(em + 8u) |= 8u;
    CYF(em + 0x294u) = 0.5f; CYF(em + 0x298u) = 0.0f; CYF(em + 0x29Cu) = 0.955f; CYF(em + 0x2A0u) = 0.94f; CYF(em + 0x2A4u) = 0.0f;
    CYU(em + 0x284u) = 3u; CYU(em + 0x28Cu) = 1u; CYF(em + 0x28u) = -50.0f;
    if (mp_dbg()) printf("[spear] player %d: grab, chain to the victim (emitter %x, rope texture %x, hip spear %x)\n", p + 1, em, tex, o);
}
static void mp_spear_grab_tick(int p)
{
    u32 f = g_sp_grab[p].f;
    if (!g_sp_grab[p].on) return;
    u32 c = g_sp_grab[p].ctl;
    int kick = c && (CYU(c + 0x2Cu) != g_sp_grab[p].anim || CYF(c + 0x38u) >= 94.0f);
    if (rs_fighter(p) == f && CYU(f + 0x214u) == 0x120Cu && !kick) return;
    g_sp_grab[p].rec[1]++;                                    /* the rope emitter ends itself */
    if (g_sp_grab[p].obj && rs_fighter(p) == f) CYU(g_sp_grab[p].obj + 8u) &= ~0x40000u;
    if (mp_dbg()) printf("[spear] player %d: grab over, chain gone, spear back on the hip\n", p + 1);
    g_sp_grab[p].on = 0;
}
static void apply_spear(void)
{
    volatile u32 *tab = (volatile u32 *)0x003F9CF0u;
    if (!g_mp_nspear) return;
    if (tab[1137] != 0x001AC200u) { printf("[modprops] native 1138 is not the spear, spear lines off\n"); g_mp_nspear = 0; return; }
    tab[1137] = (u32)mp_spear_nat;
    rs_patch_call(0x001617A4u, (void *)mp_spear_hand);
    rs_patch_call(0x00162FB8u, (void *)mp_spear_hand);
    rs_patch_call(0x00160B05u, (void *)mp_spear_hip);
    printf("[modprops] spear for %u fighter(s)\n", g_mp_nspear);
}

static void mp_frame(void)
{
    static int init;
    if (!init) { init = 1; g_mp_hd[0].def = g_mp_hd[1].def = -1; }
    for (int p = 0; p < 2; p++) {
        if (g_mp_nback) mp_back_tick(p);
        if (g_mp_nhand) mp_hand_tick(p);
        if (g_mp_nspear) { mp_spear_tick(p); mp_spear_grab_tick(p); }
    }
}

/* native 52 op 0xF1, right after a script launched its projectile (n1230): turn its flight and model towards the
 * opponent's chest, level, by at most 30 degrees (one let go beside the body would pass next to him) */
static void mp_aim(void)
{
    u32 pr = CYU(0x00471AF4u), o = pr > 0x10000u ? CYU(pr + 0x28u) : 0u;
    u32 foe = o > 0x10000u ? CYU(pr + 0x14u) : 0u;          /* the opponent's skeleton object */
    if (!foe || (foe != mkd_skeleton(0) && foe != mkd_skeleton(1))) return;
    float *pos = (float *)(o + 0xA0u), *v = (float *)(o + 0xB0u), at[3];
    mkd_bone_pos(foe, 9, at);
    float dx = at[0] - pos[0], dz = at[2] - pos[2];
    float n = mkd_sqrt(dx * dx + dz * dz), sp = mkd_sqrt(v[0] * v[0] + v[2] * v[2]);
    if (n < 0.3f || sp < 0.001f || (dx * v[0] + dz * v[2]) / (n * sp) < 0.866f) return;
    v[0] = dx / n * sp;
    v[2] = dz / n * sp;
    ((void (*)(u32, float, float, float))0x000403B0u)(o, 0.0f, mkd_atan2(v[0], v[2]), 0.0f);
    if (mp_dbg()) printf("[modprops] projectile aimed\n");
}
