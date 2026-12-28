/* classic.inc.c (#included by roster.inc.c): Scorpion, Sub-Zero, Kenshi, Bo' Rai Cho and Raiden as they were in
 * MK: Deadly Alliance = native 52 ops 0xE0.., tools/mkda/classic_moves.py. */
enum { CL_ICE, CL_N };
typedef struct { RsCgE *e[CL_N]; int on[CL_N]; u32 tick; float t; } RsClassic;
static RsClassic g_rs_cl[2];

static float cl_len3(const float *a) { return rs_sqrtf(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]); }
/* one particle emitter for all of them: moves, spawns and writes the sprites of one effect */
static float rs_cl_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * CL_N; i++) {
        RsCgE *x = g_rs_cl[i / CL_N].e[i % CL_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsClassic *g = &g_rs_cl[e->p];
    u32 f = rs_fighter(e->p), me = f ? CYU(f + 0x30u) : 0u, tint = 0xFFFFFFu;
    float k = rs_dt(), fl = CYF(0x00620F54u), a[3];
    int on = 0;
    if (!me || !rs_obj_ok(e->skel, e->sid)) { e->em = 0; return -1.0f; }
    float yaw = CYF(me + 0xD4u), dx = rs_sinf(yaw), dz = rs_cosf(yaw);
    e->t += k;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        int dead = 0;
        q->age += k;
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == CL_ICE) { q->alpha -= 7.0f * k; q->v[1] -= 0.0012f * k; q->size += 0.004f * k; dead = q->alpha <= 0.0f || q->p[1] < fl; }
        if (dead) { *q = e->q[--e->n]; i--; }
    }
    if (e->kind == CL_ICE) {                             /* Ice Shaker: cold pours out of both hands */
        on = g->on[CL_ICE] && e->t < 160.0f;
        for (int h = 0; on && h < 2; h++) {
            rs_bone_pos(me, 0x18u + (u32)h, a);
            for (int i = 0; i < 3; i++) {
                RsCgP *q = rs_cg_add(e, a, 0.12f);
                if (!q) break;
                q->alpha = 130.0f; q->spin = i;
                float v = 0.055f + rs_klap_rnd(0.02f);
                q->v[0] = dx * v + rs_klap_rnd(0.012f); q->v[2] = dz * v + rs_klap_rnd(0.012f); q->v[1] = rs_klap_rnd(0.012f);
            }
        }
        tint = 0xFFF0D8u;
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u), cam = CYU(0x006217F4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride;
        float al = q->alpha > 255.0f ? 255.0f : q->alpha;
        if (cam) {
            float d[3] = { CYF(cam + 0xA0u) - q->p[0], CYF(cam + 0xA4u) - q->p[1], CYF(cam + 0xA8u) - q->p[2] }, l = cl_len3(d);
            if (l < 1.6f) al *= l < 0.6f ? 0.0f : l - 0.6f;
        }
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)al << 24) | tint;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = ((float *)(uv + o))[1] = 0.0f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_cl_fx(int p, int kind, u32 on)
{
    static const char *const tn[CL_N] = { "SZ_ICE" };
    g_rs_cl[p].on[kind] = 1;
    return rs_fx_start(&g_rs_cl[p].e[kind], p, kind, tn[kind], (void *)rs_cl_emit, on, 1.0f);
}

/* ---- the fatalities (DA 0x62090 Scorpion, 0x63860 Sub-Zero, 0x5DF50 Kenshi, 0x66260 Bo' Rai Cho, 0x66E30 Raiden).
 * The anims (performer's, then the victim's) are the native's arguments a[1].. in DA's slot order. */
#define CL_SND(base, e) rs_snd((base) + (e))
typedef struct { u32 me, mc, v, pl, vc, vf, r[20], gu, gid; float sx, sz; int p; const char *who; } ClFat;
static void cl_log(ClFat *c, const char *t)
{
    if (!rs_dbg_special()) return;
    printf("[%s] ", c->who);
    rs_mv_log(t, c->me, c->v, c->mc);
}
static int cl_begin(ClFat *c, int p, u32 *a, int n, float dist, const char *who)
{
    memset(c, 0, sizeof *c);
    c->p = p; c->who = who;
    c->me = CYU(0x0046BC54u); c->mc = CYU(0x0046BC60u); c->v = CYU(0x0046BC6Cu); c->pl = CYU(0x0046BC68u); c->vc = CYU(0x0046BC78u);
    c->vf = c->pl ? CYU(c->pl + 0x58u) : 0u;
    if (!c->me || !c->mc || !c->v || !c->vf || !c->vc) return 0;
    for (int i = 0; i < n; i++) if (!(c->r[i] = rs_mv_rec(a[1 + i]))) { printf("[%s] fatality anim 0x%x missing\n", who, a[1 + i]); return 0; }
    float yaw = CYF(c->me + 0xD4u);
    c->sx = rs_sinf(yaw); c->sz = rs_cosf(yaw);
    /* away from the walls and their pillars, but not into the middle: Beetle Lair's stone stands there */
    float cx = CYF(c->me + 0xA0u) + c->sx * dist * 0.5f, cz = CYF(c->me + 0xA8u) + c->sz * dist * 0.5f, cr = rs_sqrtf(cx * cx + cz * cz);
    if (rs_dbg_special()) printf("[%s] begins at %d %d mm, the middle %d mm from the arena's\n", who, (int)(CYF(c->me + 0xA0u) * 1000), (int)(CYF(c->me + 0xA8u) * 1000), (int)(cr * 1000));
    if (cr > 4.0f) {
        CYF(c->me + 0xA0u) -= cx * (1.0f - 4.0f / cr); CYF(c->me + 0xA8u) -= cz * (1.0f - 4.0f / cr);
        CYU(c->me + 8u) |= 1u;
    }
    CYF(c->v + 0xA0u) = CYF(c->me + 0xA0u) + c->sx * dist;
    CYF(c->v + 0xA8u) = CYF(c->me + 0xA8u) + c->sz * dist;
    CYF(c->v + 0xD4u) = yaw + 3.1415927f;
    if (!((CYU(c->me + 8u) ^ CYU(c->v + 8u)) & 0x20000u)) CYU(c->v + 8u) ^= 0x20000u;     /* DA 0x5BFB0 */
    CYU(c->v + 8u) |= 9u;
    cl_log(c, "placed");
    return 1;
}
/* a camera at x, z looking at the fighters: how bad is it? Pillars stand along the walls, and in some arenas
   something stands right in the middle */
static float cl_view(float x, float z, float mx, float mz)
{
    float dx = mx - x, dz = mz - z, l = dx * dx + dz * dz, t = l > 0.01f ? -(x * dx + z * dz) / l : 0.0f;
    if (t < 0.0f) t = 0.0f;
    if (t > 1.0f) t = 1.0f;
    float px = x + dx * t, pz = z + dz * t, r = rs_sqrtf(x * x + z * z), bad = 0.0f;
    if (px * px + pz * pz < 2.0f * 2.0f) bad += 100.0f;
    if (r > 6.5f) bad += r;
    return bad;
}
static void cl_camera(u32 me, u32 v, float along, float side, float high, float look_along, float look_y)
{
    rs_fat_camera(me, v, along, side, high, look_along, look_y);
    float ax = CYF(me + 0xA0u), az = CYF(me + 0xA8u), bx = CYF(v + 0xA0u), bz = CYF(v + 0xA8u);
    float ux = bx - ax, uz = bz - az, l = rs_sqrtf(ux * ux + uz * uz);
    if (l < 0.01f) return;
    ux /= l; uz /= l;
    float x = CYF(0x00621708u), z = CYF(0x00621710u), d = (x - ax) * -uz + (z - az) * ux;
    float x2 = x + uz * 2.0f * d, z2 = z - ux * 2.0f * d, mx = (ax + bx) * 0.5f, mz = (az + bz) * 0.5f;
    if (cl_view(x2, z2, mx, mz) < cl_view(x, z, mx, mz) - 0.5f) { CYF(0x00621708u) = x2; CYF(0x00621710u) = z2; }
}
static void cl_me(ClFat *c, int i, u32 mode, float speed) { rs_mv_play(c->r[i], mode, speed); c->mc = CYU(0x005FE9C4u); }
static void cl_vic_rec(ClFat *c, u32 rec, u32 mode, float speed)
{
    if (!rec) return;
    ((void (*)(u32, u32, u32, float, float))0x000FACB0u)(c->vc, rec, mode, 0.1f, 0.0f);
    CYF(c->vc + 0x44u) = speed;
}
static void cl_vic(ClFat *c, int i, u32 mode, float speed) { cl_vic_rec(c, c->r[i], mode, speed); }
static void cl_shake(u32 n, float s) { ((void (*)(u32, float))0x00050510u)(n, s); }
static void cl_gush(ClFat *c, u32 bone)
{
    static float off[3] = { 0.0f, 0.05f, 0.0f }, dir[3] = { 0.0f, 0.75f, 0.0f };
    rs_matcher_end(&c->gu, c->gid);
    c->gu = ((u32 (*)(u32, u32, u32, u32, float *, float *))0x0004E540u)(0x003E8AC8u, c->vf, c->v, bone, off, dir);
    c->gid = c->gu ? CYU(c->gu + 4u) : 0u;
}
/* a piece flies off the victim and stays on the floor */
static void cl_piece(ClFat *c, int i, const char *name, u32 bone, float x, float y, float z, u32 snd)
{
    rs_ka_drop(c->p, i, name, c->v, bone, 0.0f);
    RsOrgan *o = &g_rs_ka[c->p].org[i];
    if (!o->obj) return;
    o->snd = snd;
    o->v[0] = x; o->v[1] = y; o->v[2] = z;
}
static void cl_hide(u32 v, u32 bone) { u32 b = rs_bone(v, bone); if (b) CYU(b + 0x54u) |= 0x100u; }
static void cl_gore(ClFat *c, u32 bone, const char *tex)
{
    RsCgE *e = rs_fx_start(&g_rs_kt[c->p].e[0], c->p, 0, tex, (void *)rs_kt_emit, c->me, 1.0f);
    if (e) { rs_bone_pos(c->v, bone, e->c); e->has = 1; }
}

/* Scorpion: the spear into the head, three pulls, the skull comes out. a: FT_scorpion, hit, loop, tug, fall */
static void cl_scorpion(int p, u32 *a)
{
    ClFat c[1];
    if (!cl_begin(c, p, a, 5, 2.6f, "scorpion")) return;
    int hand = CYU(c->me + 8u) & 0x20000u ? 0 : 1, st = 0, n = 0;
    RsHook *h = &g_rs_hook[p][hand];
    cl_camera(c->me, c->v, 1.3f, 3.4f, 1.5f, 1.3f, 1.15f);
    cl_vic_rec(c, rs_mv_rec(0x12Fu), 0u, 1.0f);
    cl_me(c, 0, 3u, 0.75f);
    cl_log(c, "start");
    static const struct { float f; u8 act; u16 snd; } ev[] = { { 105.0f, 1, 0x2000 }, { 330.0f, 2, 0x201E }, { 430.0f, 2, 0x201F }, { 548.0f, 3, 0x2022 } };
    for (int i = 0; i < 1200 && CYF(c->mc + 0x38u) < 800.0f; i++) {
        float f = CYF(c->mc + 0x38u), at[3];
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            rs_snd(ev[n].snd);
            cl_log(c, "event");
            if (ev[n].act == 1) {
                CYF(c->mc + 0x44u) = 1.0f;
                g_rs_hook_model = "SPEAR";
                h->phase = 0;
                rs_hook_fire(p, hand);
                g_rs_hook_model = "HOOK";
                if (h->phase == 1) { rs_bone_pos(c->v, 0x10u, h->to); h->dur = 7.0f; }
                else st = 1;
            } else if (ev[n].act == 2) {
                cl_shake(3u, 0.03f);
                rs_cy_blood(0x18u, 0x10u, c->vf, c->v);
                rs_cy_voice(c->vf, 3u);
                cl_vic(c, 3, 3u, 1.0f);
                st = 2;
            } else {
                float hp[3];
                cl_shake(3u, 0.04f);
                rs_bone_pos(c->v, 0x10u, at);
                rs_bone_pos(c->me, hand ? 0x19u : 0x18u, hp);
                cl_piece(c, 0, "BLOODSKULL", 0x10u, (hp[0] - at[0]) * 0.012f, 0.03f, (hp[2] - at[2]) * 0.012f, 0x2003u);
                rs_fat_crush_head(c->v);
                cl_gush(c, 9u);
                if (h->phase) { memcpy(h->from, at, sizeof at); h->t = 0.0f; h->dur = 30.0f; h->phase = 3; }
                cl_vic(c, 4, 3u, 1.0f);
                st = 4;
            }
        }
        if (st == 0 && n && h->phase == 2) {              /* it hits */
            st = 2;
            rs_cy_blood(0x18u, 0x10u, c->vf, c->v);
            rs_cy_voice(c->vf, 3u);
            cl_vic(c, 1, 3u, 1.0f);
            cl_log(c, "spear hits");
        }
        if (st == 2 && CYF(c->vc + 0x38u) >= CYF(c->vc + 0x40u) - 3.0f) { st = 3; cl_vic(c, 2, 0u, 1.0f); }
        if (st && st < 4 && h->phase == 2) {              /* stuck in the head */
            rs_bone_pos(c->v, 0x10u, (float *)(h->obj + 0xA0u));
            CYU(h->obj + 8u) |= 1u;
        }
        if (st == 4 && CYF(c->vc + 0x38u) >= 150.0f) { st = 5; rs_kh_puddle(c->vf, c->v, 9u); }
        rs_yield(1.0f);
    }
    rs_matcher_end(&c->gu, c->gid);
    cl_log(c, "end");
    rs_yield(40.0f);
}

/* Sub-Zero: pulls the whole skeleton out of the body. a: F_subzero, F_R_subzero, the skeleton's anim */
static void cl_subzero(int p, u32 *a)
{
    ClFat c[1];
    static u32 ids[27];
    u32 m = 0, mid = 0, sk = 0, sid = 0;
    if (!cl_begin(c, p, a, 3, 1.4f, "subzero")) return;
    for (u32 i = 0; i < 26u; i++) ids[i] = 0x1000u + i;
    cl_camera(c->me, c->v, 0.7f, 3.0f, 1.45f, 0.7f, 1.05f);
    cl_vic(c, 1, 3u, 1.0f);
    cl_me(c, 0, 3u, 1.0f);
    cl_log(c, "start");
    static const struct { float f; u8 act; u16 snd; } ev[] = { { 135.0f, 6, 0 }, { 152.0f, 1, 0x2106 }, { 172.0f, 0, 0x211F }, { 250.0f, 2, 0x2120 }, { 333.0f, 2, 0x2121 },
                                                               { 430.0f, 2, 0x2122 }, { 440.0f, 0, 0x2123 }, { 449.0f, 3, 0x2124 }, { 520.0f, 5, 0 }, { 710.0f, 4, 0x2104 } };
    for (int i = 0, n = 0; i < 1300 && CYF(c->mc + 0x38u) < 860.0f; i++) {
        float f = CYF(c->mc + 0x38u);
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            u32 x = ev[n].act, mir = (CYU(c->me + 8u) >> 17) & 1u, hand = mir ? 0x18u : 0x19u;
            if (ev[n].snd) rs_snd(ev[n].snd);
            cl_log(c, "event");
            if (x == 1) {
                cl_shake(2u, 0.02f);
                rs_cy_voice(c->vf, 4u);
                rs_cy_blood(7u, hand, c->vf, c->me);
                m = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(c->me, 0x19u, c->v, 3u, 10.0f);
                mid = m ? CYU(m + 4u) : 0u;
            } else if (x == 2) {
                rs_cy_blood(2u, hand, c->vf, c->me); rs_cy_blood(1u, 9u, c->vf, c->v);
                if (f > 400.0f) { rs_cy_blood(7u, hand, c->vf, c->me); rs_cy_voice(c->vf, 3u); }
            } else if (x == 3) {
                rs_matcher_end(&m, mid);
                cl_shake(3u, 0.03f);
                sk = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("SKULLY", p, 0x600Eu, 0u);
                if (sk) {
                    ((void (*)(u32))0x00130A10u)(sk);
                    CYU(sk + 0x2Cu) = CYU(c->me + 0x2Cu);
                    sid = CYU(sk + 4u);
                    if (!((u32 (*)(u32, u32 *))0x000F9820u)(sk, ids)) { printf("[subzero] the skeleton has no bones\n"); ((void (*)(u32))0x00132980u)(sk); sk = 0; }
                } else printf("[subzero] no SKULLY model\n");
                if (sk) {
                    memcpy((void *)(sk + 0xA0u), (void *)(c->v + 0xA0u), 12);
                    ((void (*)(u32, float, float, float))0x000403B0u)(sk, 0.0f, CYF(c->v + 0xD4u), 0.0f);
                    CYU(sk + 8u) = (CYU(sk + 8u) & ~0x20000u) | (CYU(c->v + 8u) & 0x20000u) | 1u;
                    u32 ctl = ((u32 (*)(u32, u32, u32, u32, float, float, u32))0x00040410u)(sk, c->r[2], 0u, 0u, 0.0f, 1.0f, 0u);
                    if (ctl) { ((void (*)(u32, u32, u32))0x000FA7C0u)(ctl, c->r[2], 3u); CYF(ctl + 0x38u) = CYF(ctl + 0x34u) = f; CYF(ctl + 0x44u) = 1.0f; }
                    m = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(c->me, 0x19u, sk, 3u, 0.0f);
                    mid = m ? CYU(m + 4u) : 0u;
                    if (rs_dbg_special()) printf("[subzero] skeleton %x, %u bones, controller %x, matcher %x\n", sk, CYU(sk + 0x4Cu), ctl, m);
                }
                rs_cy_blood(0x18u, 9u, c->vf, c->v); rs_cy_blood(0x18u, 3u, c->vf, c->v); rs_cy_blood(7u, hand, c->vf, c->me);
                cl_piece(c, 0, "ORGAN1", 3u, 0.02f, 0.06f, 0.01f, 0x2103u);
                cl_piece(c, 1, "ORGAN2", 3u, -0.02f, 0.05f, 0.02f, 0x2103u);
                cl_piece(c, 2, "ORGAN3", 3u, 0.005f, 0.07f, -0.02f, 0x2103u);
                cl_gush(c, 3u);
            } else if (x == 5) { rs_kh_puddle(c->vf, c->v, 3u); rs_kh_puddle(c->vf, c->v, 9u); }
            else if (x == 6) cl_camera(c->me, c->v, 0.5f, 3.0f, 1.4f, 0.5f, 1.05f);     /* he has walked behind the victim */
            else if (x == 4) {
                rs_matcher_end(&m, mid);
                rs_matcher_end(&c->gu, c->gid);
                rs_cy_blood(7u, hand, c->vf, c->me);
                cl_shake(2u, 0.02f);
            }
        }
        rs_yield(1.0f);
    }
    (void)sid;
    rs_matcher_end(&m, mid); rs_matcher_end(&c->gu, c->gid);
    cl_log(c, "end");
    rs_yield(40.0f);
}

/* Kenshi: lifts the victim by force of mind, the eyes pop out, then he breaks the arms, the back and the legs.
 * a: start loop hit getout standloop; victim: start, loop, then eyes / right arm / left arm / torso / right leg, each with its loop, left leg */
static void cl_kenshi(int p, u32 *a)
{
    ClFat c[1];
    if (!cl_begin(c, p, a, 18, 2.0f, "kenshi")) return;
    static const struct { float me, hit; u16 snd, crack; } ev[6] = { { 24.0f, 20.0f, 0x2203, 0x2210 }, { 26.0f, 13.0f, 0x2202, 0x220B }, { 16.5f, 31.0f, 0x2202, 0x220B },
                                                                    { 25.5f, 27.0f, 0x2203, 0x220D }, { 24.5f, 29.0f, 0x2202, 0x220B }, { 22.0f, 17.0f, 0x2202, 0x220B } };
    cl_camera(c->me, c->v, 1.2f, 3.6f, 1.6f, 1.2f, 1.25f);
    cl_me(c, 0, 3u, 1.0f);
    rs_mv_until(c->mc, 15.0f);
    rs_snd(0x220Au);
    CYU(c->v + 8u) &= ~0x300u;
    cl_vic(c, 5, 3u, 1.0f);
    cl_log(c, "lift");
    rs_mv_until(c->mc, CYF(c->mc + 0x40u) - 3.0f);
    cl_me(c, 1, 0u, 1.0f);
    rs_mv_until(c->vc, 60.0f);
    rs_cy_voice(c->vf, 4u);
    rs_mv_until(c->vc, 170.0f);
    cl_vic(c, 6, 0u, 1.0f);
    rs_yield(20.0f);
    for (int i = 0; i < 6; i++) {
        cl_log(c, "strikes");
        cl_me(c, 2, 3u, 1.0f);
        rs_mv_until(c->mc, ev[i].me);
        rs_snd(ev[i].snd);
        cl_vic(c, 7 + 2 * i, 3u, 2.0f);
        rs_mv_until(c->vc, ev[i].hit);
        rs_snd(ev[i].crack);
        CYF(c->vc + 0x44u) = 1.0f;
        cl_log(c, "breaks");
        if (i == 0) {
            rs_cy_blood(7u, 0x10u, c->vf, c->v); rs_cy_blood(0x18u, 0x10u, c->vf, c->v);
            cl_piece(c, 0, "EYEBALL", 0x10u, c->sz * 0.016f - c->sx * 0.03f, 0.04f, -c->sx * 0.016f - c->sz * 0.03f, 0x220Fu);
            cl_piece(c, 1, "EYEBALL", 0x10u, -c->sz * 0.016f - c->sx * 0.03f, 0.05f, c->sx * 0.016f - c->sz * 0.03f, 0x220Fu);
            rs_cy_voice(c->vf, 3u);
        } else if (i == 3) {
            rs_cy_blood(0x18u, 9u, c->vf, c->v); rs_cy_blood(7u, 0x10u, c->vf, c->v);
            rs_cy_voice(c->vf, 4u);
            cl_shake(2u, 0.02f);
        } else { rs_cy_voice(c->vf, i & 1 ? 3u : 2u); rs_cy_blood(1u, i == 1 ? 0x15u : i == 2 ? 0x14u : i == 4 ? 5u : 4u, c->vf, c->v); }
        if (i == 5) {
            cl_shake(3u, 0.03f);
            rs_mv_until(c->mc, CYF(c->mc + 0x40u) - 3.0f);
            cl_me(c, 3, 3u, 1.0f);
            rs_mv_until(c->mc, CYF(c->mc + 0x40u) - 2.0f);
            cl_me(c, 4, 0u, 1.0f);
            rs_mv_until(c->vc, 139.0f);
            rs_sfx_group(1u);
            rs_kh_puddle(c->vf, c->v, 0x10u); rs_kh_puddle(c->vf, c->v, 9u);
            break;
        }
        rs_mv_until(c->mc, CYF(c->mc + 0x40u) - 10.0f);
        cl_me(c, 1, 0u, 1.0f);
        rs_mv_until(c->vc, CYF(c->vc + 0x40u) - 5.0f);
        cl_vic(c, 8 + 2 * i, 0u, 1.0f);
        rs_yield(25.0f);
    }
    cl_log(c, "end");
    rs_yield(90.0f);
}

/* Bo' Rai Cho (DA 0x66260): three stomps, the jump, the belly flop onto the victim, one squash, then he gets up.
 * a: attack, squish, out; the victim's fall. FT_ attack's root starts 1.894 m behind the anim's origin and lands
 * on it (frame 517), so the victim stands 1.85 m away (DA's table distance 2.5 made him land short of it).
 * Cameras: DA's drunken_fatality_cam (low, past the victim's shoulder, looking back at him and following, rates
 * 0.1 / 0.05), then ours: a side shot for the jump and a low one at the landing. */
static void cl_br_cam(ClFat *c, float along, float side, float high, float look_along, float look_y, float rate)
{
    cl_camera(c->me, c->v, along, side, high, look_along, look_y);
    CYF(0x00621724u) = rate; CYF(0x00621728u) = rate;
}
static void cl_boraicho(int p, u32 *a)
{
    ClFat c[1];
    if (!cl_begin(c, p, a, 4, 1.85f, "boraicho")) return;
    u32 fl = CYU(c->me + 8u);
    cl_br_cam(c, 2.7f, -1.6f, 1.15f, 0.5f, 1.0f, 1.0f);
    cl_vic_rec(c, rs_mv_rec(0x12Fu), 0u, 1.0f);
    cl_me(c, 0, 3u, 1.0f);
    static const float stomp[3] = { 122.0f, 237.0f, 345.0f };
    for (int i = 0; i < 3; i++) {
        rs_mv_until(c->mc, stomp[i]); cl_shake(2u, 0.02f); rs_snd(0x2300u); cl_log(c, "stomps");
        cl_br_cam(c, 2.7f, -1.6f, 1.15f, 0.5f, 1.0f, 0.1f);                  /* DA's camera follows him back */
    }
    rs_mv_until(c->mc, 440.0f);
    {   /* the jump: a side shot from the victim's side to see the arc and the landing */
        float d = rs_sqrtf((CYF(c->v + 0xA0u) - CYF(c->me + 0xA0u)) * (CYF(c->v + 0xA0u) - CYF(c->me + 0xA0u)) +
                           (CYF(c->v + 0xA8u) - CYF(c->me + 0xA8u)) * (CYF(c->v + 0xA8u) - CYF(c->me + 0xA8u)));
        cl_br_cam(c, d * 0.55f, 4.6f, 1.5f, d * 0.6f, 1.3f, 1.0f);
    }
    rs_mv_until(c->mc, 460.0f);
    CYU(c->me + 8u) &= ~0x300u;
    rs_voice_group(0xBu);
    cl_log(c, "jumps");
    rs_mv_until(c->mc, 513.0f);
    cl_vic(c, 3, 3u, 2.5f);
    rs_mv_until(c->mc, 517.0f);
    cl_log(c, "lands");
    CYF(c->vc + 0x44u) = 1.0f;
    cl_shake(4u, 0.04f);
    rs_snd(0x230Au);
    rs_cy_voice(c->vf, 3u);
    rs_cy_blood(0x18u, 9u, c->vf, c->v); rs_cy_blood(0x18u, 2u, c->vf, c->v); rs_cy_blood(7u, 0x10u, c->vf, c->v);
    cl_gush(c, 9u);
    cl_piece(c, 0, "ORGAN1", 0x14u, 0.03f, 0.06f, 0.012f, 0x230Au);
    cl_piece(c, 1, "ORGAN2", 5u, -0.026f, 0.07f, 0.022f, 0x230Au);
    cl_hide(c->v, 0x14u); cl_hide(c->v, 5u);
    rs_mv_until(c->mc, 530.0f);
    {   /* low and close on the squashed victim */
        float d = rs_sqrtf((CYF(c->v + 0xA0u) - CYF(c->me + 0xA0u)) * (CYF(c->v + 0xA0u) - CYF(c->me + 0xA0u)) +
                           (CYF(c->v + 0xA8u) - CYF(c->me + 0xA8u)) * (CYF(c->v + 0xA8u) - CYF(c->me + 0xA8u)));
        cl_br_cam(c, d * 0.7f, 2.6f, 1.0f, d, 0.35f, 1.0f);
    }
    rs_mv_until(c->mc, 548.0f);
    rs_kh_puddle(c->vf, c->v, 2u);
    cl_me(c, 1, 3u, 1.0f);                                                    /* DA: one squash (0x970) */
    rs_mv_until(c->mc, 27.0f);
    rs_snd(0x230Au);
    cl_shake(3u, 0.03f);
    rs_cy_blood(0x18u, 9u, c->vf, c->v); rs_cy_blood(7u, 3u, c->vf, c->v);
    rs_kh_puddle(c->vf, c->v, 9u);
    cl_piece(c, 2, "ORGAN3", 0x15u, 0.006f, 0.08f, -0.028f, 0x230Au); cl_hide(c->v, 0x15u); cl_hide(c->v, 4u);
    cl_log(c, "squashes");
    rs_mv_until(c->mc, 48.0f);
    rs_mv_play(c->r[2], 3u, 1.0f);
    c->mc = CYU(0x005FE9C4u);
    ((void (*)(u32, u32, u32, float, float))0x000FACB0u)(c->mc, c->r[2], 3u, 0.1f, 40.0f);
    CYF(c->mc + 0x44u) = 1.0f;
    rs_mv_until(c->mc, 70.0f);
    CYU(c->me + 8u) = (CYU(c->me + 8u) & ~0x300u) | (fl & 0x300u);
    rs_matcher_end(&c->gu, c->gid);
    {   /* both in the picture once he has jumped off */
        float dx = CYF(c->v + 0xA0u) - CYF(c->me + 0xA0u), dz = CYF(c->v + 0xA8u) - CYF(c->me + 0xA8u), d = rs_sqrtf(dx * dx + dz * dz);
        cl_br_cam(c, d * 0.5f, 3.8f, 1.4f, d * 0.5f, 0.7f, 0.06f);
    }
    rs_mv_until(c->mc, 100.0f);
    cl_log(c, "end");
    rs_yield(60.0f);
}

/* Raiden: electrocutes the victim until it explodes. a: FT_raiden, FT_r_raiden. The lightning is Deception's own. */
#define RS_RAIDEN_SIDE -1.0f
/* his hands are inside the body: don't draw them */
static void cl_hand(u32 obj, u32 slot, int hide)
{
    u32 b = CYU(CYU(obj + 0x48u) + 4u * slot);
    if (!b) return;
    if (hide) CYU(b + 0x54u) |= 0x100u;
    else CYU(b + 0x54u) &= ~0x100u;
}
static void cl_raiden(int p, u32 *a)
{
    typedef u32 (*fx_t)(const char *, u32, u32);
    ClFat c[1];
    u32 fx[10] = { 0 }, m = 0, mid = 0;
    int nf = 0, n = 0;
    if (!cl_begin(c, p, a, 2, 1.3f, "raiden")) return;
    cl_camera(c->me, c->v, 0.65f, 3.1f, 1.5f, 0.65f, 1.2f);
    cl_vic(c, 1, 3u, 1.0f);
    cl_me(c, 0, 3u, 1.0f);
    cl_log(c, "start");
    /* act: 1 grab, 2 / 3 sparks on a hand, 4 let go, 5 lightning into the victim, 6 jolt, 7 the explosion */
    static const struct { float f; u8 act; u16 snd; } ev[] = { { 23.0f, 1, 0 }, { 26.0f, 2, 0x2C0 }, { 62.0f, 3, 0x2C0 }, { 120.0f, 4, 0 }, { 160.0f, 5, 0x2C1 }, { 166.0f, 8, 0 },
                                                               { 180.0f, 6, 0 }, { 200.0f, 6, 0x2C1 }, { 230.0f, 6, 0 }, { 260.0f, 6, 0x2C1 }, { 285.0f, 6, 0 }, { 310.0f, 7, 0x2BF } };
    for (int i = 0; i < 1000 && CYF(c->mc + 0x38u) < 500.0f; i++) {
        float f = CYF(c->mc + 0x38u);
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            u32 x = ev[n].act;
            if (ev[n].snd) rs_snd(ev[n].snd);
            cl_log(c, "event");
            if (x == 1) { m = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(c->me, 0x19u, c->v, 9u, 3.0f); mid = m ? CYU(m + 4u) : 0u; if (m) CYF(m + 0xCu) = 0.8f; }
            else if (x == 2 || x == 3) { fx[nf++] = ((fx_t)0x0007A730u)("ltnsparky", c->me, x == 2 ? 0x19u : 0x18u); rs_voice_group(7u); cl_hand(c->me, x == 2 ? 0x19u : 0x18u, 1); }
            else if (x == 4) {                              /* he lifts the victim: off the floor, hanging from his hand until the explosion */
                CYU(c->v + 8u) &= ~0x300u;
                if (m && CYU(m + 4u) == mid) CYF(m + 0xCu) = 0.2f;
            }
            else if (x == 5) {
                static const u8 b[5] = { 6, 4, 5, 9, 0x10 };
                for (int k = 0; k < 5; k++) fx[nf++] = ((fx_t)0x0007A730u)(k < 4 ? "ele_bolt" : "ltnsparky", c->v, b[k]);
                rs_cy_voice(c->vf, 4u);
            } else if (x == 6) { cl_shake(2u, 0.02f); rs_cy_voice(c->vf, 3u); rs_cy_blood(1u, 9u, c->vf, c->v); }
            else if (x == 8) {                            /* he stands over the victim now: look at him from the front */
                float cs = (CYF(0x00621708u) - CYF(c->me + 0xA0u)) * c->sz - (CYF(0x00621710u) - CYF(c->me + 0xA8u)) * c->sx;
                float k = CYU(c->me + 8u) & 0x20000u ? -RS_RAIDEN_SIDE : RS_RAIDEN_SIDE;
                if (rs_dbg_special()) printf("[raiden] camera was %d mm to the side\n", (int)(cs * 1000));
                cl_camera(c->me, c->v, 0.0f, 3.6f, 1.6f, 0.1f, 1.35f);
                CYF(0x00621708u) = CYF(c->me + 0xA0u) + c->sz * 4.1f * k + c->sx * 0.8f;
                CYF(0x00621710u) = CYF(c->me + 0xA8u) - c->sx * 4.1f * k + c->sz * 0.8f;
            }
            else if (x == 7) {
                cl_hand(c->me, 0x18u, 0); cl_hand(c->me, 0x19u, 0);
                rs_matcher_end(&m, mid);
                for (int k = 0; k < nf; k++) if (fx[k]) ((void (*)(u32))0x00166CE0u)(fx[k]);
                nf = 0;
                cl_shake(4u, 0.04f);
                cl_gore(c, 3u, "MEATCHUNK");
                rs_cy_blood(0x18u, 9u, c->vf, c->v); rs_cy_blood(0x18u, 3u, c->vf, c->v); rs_cy_blood(7u, 0x10u, c->vf, c->v); rs_cy_blood(7u, 6u, c->vf, c->v);
                cl_piece(c, 0, "ORGAN1", 9u, 0.04f, 0.09f, 0.012f, 0x2BFu);
                cl_piece(c, 1, "ORGAN2", 3u, -0.036f, 0.07f, 0.022f, 0x2BFu);
                cl_piece(c, 2, "ORGAN3", 9u, 0.006f, 0.11f, -0.038f, 0x2BFu);
                for (int k = 0; k < 3; k++) g_rs_ka[p].org[k].snd = 0;
                rs_kh_puddle(c->vf, c->v, 9u); rs_kh_puddle(c->vf, c->v, 2u);
                ((void (*)(u32, u32, u32))0x0015E360u)(c->pl, 9u, 1u);
                CYF(c->vc + 0x44u) = 0.0f;
                CYU(c->v + 8u) &= ~0x300u;
                rs_yield(2.0f);
                rs_scale(c->v, 0.01f);
                CYF(c->v + 0xA4u) = CYF(0x00620F54u) - 30.0f;
                CYU(c->v + 8u) |= 1u;
            }
        }
        rs_yield(1.0f);
    }
    cl_log(c, "end");
    rs_yield(60.0f);
}
/* Scorpion's burning skull, alternate costume (DA 0x79B80 / 0x79C70): five 16-frame flames a tick around his head */
static struct { u32 skel, sid; float wait; RsCgE *e; } g_cl_fl[2];
static float cl_fl_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    int p = 0;
    for (int i = 0; i < 2; i++)
        if (em && g_cl_fl[i].e && g_cl_fl[i].e->em == em && g_cl_fl[i].e->eid == CYU(em + 4u)) { e = g_cl_fl[i].e; p = i; }
    if (!e) return -1.0f;
    if (!rs_obj_ok(e->skel, e->sid)) { e->em = 0; return -1.0f; }
    float k = rs_dt(), at[3], mv[3];
    rs_bone_pos(e->skel, 0x10u, at);
    for (int j = 0; j < 3; j++) {                            /* the fire follows his head a little */
        mv[j] = e->last[j] == 0.0f ? 0.0f : 0.8f * (at[j] - e->last[j]);
        if (mv[j] > 0.3f || mv[j] < -0.3f) mv[j] = 0.0f;
        e->last[j] = at[j];
    }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        if (q->spin) {
            q->alpha += 9.0f * k;
            if (q->alpha >= 250.0f) { q->alpha = 255.0f; q->spin = 0; }
        } else q->alpha -= 9.0f * k;
        if ((!q->spin && q->alpha < 30.0f) || q->age > 120.0f) { *q = e->q[--e->n]; i--; continue; }
        q->v[0] += q->v[1] * k;
        if (q->v[0] > 0.2f && q->size > 0.05f) q->size -= 0.01f * k * 0.5f;
        for (int j = 0; j < 3; j++) q->p[j] += mv[j];
        q->p[1] += q->v[1] * k;
    }
    e->t += 4.5f * k;
    if (e->t > 15.0f) e->t = 15.0f;
    u32 f = rs_fighter(p);
    if (((CYU(e->skel + 8u) >> 18) & 1u) || (f && CYU(f + 0x124u))) e->t = 0.0f;   /* hidden, or the head is off */
    for (; e->t >= 1.0f; e->t -= 1.0f) {
        float h = rs_klap_rnd(0.09f) + 0.06f, a[3] = { at[0] + rs_klap_rnd(0.1f), at[1] + h, at[2] + rs_klap_rnd(0.1f) };
        RsCgP *q = rs_cg_add(e, a, 0.125f);
        if (!q) break;
        q->alpha = 95.0f; q->spin = 1;
        q->v[0] = h; q->v[1] = 0.0075f + rs_klap_rnd(0.0025f);
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u), cam = CYU(0x006217F4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = q->age < 30.0f ? (u32)(q->age * 0.5f) : 15u;
        float al = q->alpha;
        if (cam) {
            float dx = CYF(cam + 0xA0u) - q->p[0], dy = CYF(cam + 0xA4u) - q->p[1], dz = CYF(cam + 0xA8u) - q->p[2];
            float l = rs_sqrtf(dx * dx + dy * dy + dz * dz);
            if (l < 1.0f) al *= l < 0.5f ? 0.0f : (l - 0.5f) / 0.5f;
        }
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)al << 24) | 0xFFFFFFu;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    return 1.0f;
}
static void cl_skull_tick(void);
static void cl_tick(void)
{
    cl_skull_tick();
    for (int p = 0; p < 2; p++) {
        u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
        if (!g_cl_fl[p].skel) continue;
        if (skel != g_cl_fl[p].skel || !rs_obj_ok(skel, g_cl_fl[p].sid)) { g_cl_fl[p].skel = 0; continue; }
        RsCgE *e = g_cl_fl[p].e;
        if (e && e->em && rs_obj_ok(e->em, e->eid) && e->skel == skel && e->sid == g_cl_fl[p].sid) continue;
        if (g_cl_fl[p].wait > 0.0f) { g_cl_fl[p].wait -= 1.0f; continue; }
        g_cl_fl[p].wait = 60.0f;
        rs_fx_start(&g_cl_fl[p].e, p, 0, "SC_FLAME", (void *)cl_fl_emit, skel, 0.25f);
    }
}
static void cl_flames(int p)
{
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    g_cl_fl[p].skel = skel; g_cl_fl[p].sid = CYU(skel + 4u); g_cl_fl[p].wait = 0.0f;
}
/* Raiden's body lightning (DA 0xDC700, processes 0xDCA10 / 0xDCC30): model BODYLIGHT (BODYLIGHT_A with the second
 * costume) around him, in six or seven strands. Each waits up to half a second, then runs once through its 16 pictures,
 * forwards or backwards. The matrices are copied when it is drawn (recomp_host.c rs_light_pose). */
static void cl_light(int p)
{
    static u32 none[2];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    if (rs_obj_ok(g_rs_rl[p].obj, g_rs_rl[p].oid)) ((void (*)(u32))0x00132980u)(g_rs_rl[p].obj);
    memset(&g_rs_rl[p], 0, sizeof g_rs_rl[p]);
    const char *name = CYU(p ? 0x00621044u : 0x00620FD8u) & 1u ? "BODYLIGHT_A" : "BODYLIGHT";
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)(name, p, 0x600Eu, 0u);
    if (!obj) { printf("[raiden] no %s model\n", name); return; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((u32 (*)(u32, u32 *))0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return; }
    u32 h = ((u32 (*)(u32))0x000F9910u)(CYU(obj + 0x18u)), b = ((u32 (*)(u32))0x000F9910u)(CYU(skel + 0x18u));
    u32 nh = h ? CYU(h + 4u) : 0u, nb = b ? CYU(b + 4u) : 0u, hit = 0;
    if (!nh || !nb || nh > 160u || nb > 160u) { ((void (*)(u32))0x00132980u)(obj); return; }
    for (u32 i = 0; i < nh; i++)
        for (u32 j = 0; j < nb; j++)
            if (!((CYU(CYU(h + 16u) + 16u * i) ^ CYU(CYU(b + 16u) + 16u * j)) & 0x7FFFu)) { g_rs_rl[p].map[i] = (u8)j; hit++; break; }
    g_rs_rl[p].snd = 60.0f;
    for (int i = 0; i < 8; i++) g_rs_rl[p].wait[i] = 15.0f + rs_klap_rnd(15.0f);
    g_rs_rl[p].skel = skel; g_rs_rl[p].sid = CYU(skel + 4u);
    g_rs_rl[p].obj = obj; g_rs_rl[p].oid = CYU(obj + 4u);
    g_rs_rl[p].body = b; g_rs_rl[p].hier = h;
    if (rs_dbg_special()) printf("[raiden] P%d body lightning %s: %u of %u bones are his\n", p + 1, name, hit, nh);
}
static void cl_light_tick(void)
{
    static u32 last;
    u32 now = CYU(0x0061C3F8u);
    for (int p = 0; p < 2; p++) {
        u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u, o = g_rs_rl[p].obj;
        if (!g_rs_rl[p].skel) continue;
        if (!rs_obj_ok(o, g_rs_rl[p].oid) || skel != g_rs_rl[p].skel || !rs_obj_ok(skel, g_rs_rl[p].sid)) {
            if (rs_obj_ok(o, g_rs_rl[p].oid)) ((void (*)(u32))0x00132980u)(o);
            g_rs_rl[p].skel = g_rs_rl[p].hier = g_rs_rl[p].obj = 0;
            continue;
        }
        int cut = (int)((CYU(skel + 8u) >> 18) & 1u);          /* hidden, or in pieces */
        for (int i = 0; i < 15; i++) cut |= lc_limb(f, i) != 0u;
        g_rs_rl[p].hide = cut;
        memcpy((void *)(o + 0xA0u), (void *)(skel + 0xA0u), 16);
        memcpy((void *)(o + 0xD0u), (void *)(skel + 0xD0u), 12);
        CYU(o + 8u) |= 1u;
        if (now == last) continue;
        if ((g_rs_rl[p].snd -= rs_dt()) <= 0.0f) {              /* it crackles every second or two, not during a finisher */
            g_rs_rl[p].snd = 87.0f + rs_klap_rnd(37.0f);
            if (!cut && !CYU(0x00620314u) && !CYU(0x00620310u)) rs_snd(0x6101u + ((g_rs_klap_seed >> 9) & 3u));
        }
        for (int i = 0; i < 8; i++) {
            float k = rs_dt(), *x = &g_rs_rl[p].x[i], *v = &g_rs_rl[p].v[i], *w = &g_rs_rl[p].wait[i];
            *x += *v * k;
            if (*v == 0.0f) {
                if ((*w -= k) > 0.0f) continue;
                *w = 15.0f + rs_klap_rnd(15.0f);
                float s = 0.375f + rs_klap_rnd(0.125f);
                if (*w <= 15.0f) { *x = 0.0f; *v = s; } else { *x = 16.9f; *v = -s; }
            } else if (*x < 0.0f || *x >= 17.0f) *x = *v = 0.0f;
        }
    }
    last = now;
}
/* Reptile's head bite (DA 0x648C0): the acid melts the victim's head to the bare skull. DA shows its prop
 * ACIDSKULL (reptile.ssf chunk 2 item 5, here REPSKULL: its texture item is called ACIDSKULL, scale 1.25, on the head) and hides the head (mesh flag +0x1148);
 * here: the head bone is hidden and cl_skull_tick keeps the skull on it (the fake bone matcher 0x79A70 never
 * moved this prop during the 2-fighter anim) until the next fight. */
static struct { u32 obj, oid, v, vid, me, mid; int eat, tongue; float len; u32 last; u32 *rope; u32 tip, tid; } g_cl_sk[2];
/* his mouth: the head bone, a little forward and up */
static void cl_mouth(u32 me, float *m)
{
    float yaw = CYF(me + 0xD4u);
    rs_bone_pos(me, 0x10u, m);
    m[0] += rs_sinf(yaw) * 0.08f; m[1] += 0.03f; m[2] += rs_cosf(yaw) * 0.08f;
}
/* the tongue rope's free end: an invisible prop. While the tongue reaches out it is `len` along the line from his
 * mouth to the skull (DA 0xB5280: the tongue grows 0.25 m a tick), then it stays on the skull */
static void cl_tip(int p, const float *sk)
{
    u32 t = g_cl_sk[p].tip, me = g_cl_sk[p].me;
    if (!t || !rs_obj_ok(t, g_cl_sk[p].tid) || !rs_obj_ok(me, g_cl_sk[p].mid)) return;
    float *pos = (float *)(t + 0xA0u), m[3];
    cl_mouth(me, m);
    float d[3] = { sk[0] - m[0], sk[1] - m[1], sk[2] - m[2] };
    float l = rs_sqrtf(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
    float k = l > 0.001f && g_cl_sk[p].len < l ? g_cl_sk[p].len / l : 1.0f;
    for (int j = 0; j < 3; j++) pos[j] = m[j] + d[j] * k;
    CYU(t + 8u) |= 1u;
}
static void cl_tip_free(int p)
{
    if (g_cl_sk[p].tip && rs_obj_ok(g_cl_sk[p].tip, g_cl_sk[p].tid)) ((void (*)(u32))0x00132980u)(g_cl_sk[p].tip);
    g_cl_sk[p].tip = 0;
}
static void cl_acid_skull(int p)
{
    u32 v = CYU(0x0046BC6Cu), vf = CYU(0x0046BC68u) ? CYU(CYU(0x0046BC68u) + 0x58u) : 0u;
    if (!v || !rs_ka_organ(p, 3, "REPSKULL")) return;
    RsOrgan *o = &g_rs_ka[p].org[3];
    g_cl_sk[p].obj = o->obj; g_cl_sk[p].oid = o->oid; g_cl_sk[p].v = v; g_cl_sk[p].vid = CYU(v + 4u); g_cl_sk[p].eat = 0; g_cl_sk[p].tongue = 0;
    o->obj = 0;                                         /* ours now, not a falling organ */
    cl_hide(v, 0x10u);
    if (vf) rs_cy_voice(vf, 3u);
    if (rs_dbg_special()) printf("[reptile] acid skull on\n");
}
/* ---- DA's acid (DA 0xB4310 / 0xB44C0 / 0xB4990 / 0xB4B50 / 0xB4D00 / 0xB4DB0), native 52 op 0xEE k ----
 *   k = 0  acid drips from his mouth for 88 ticks (10 a tick, gravity 0.003, sprite RP_ACID = DA reptile.ssf chunk 2
 *          item 19, a 4 x 4 flipbook of a shrinking drop); each drop that reaches the floor leaves a splash
 *          (RP_SPLASH = item 20, 2 x 2 pictures, 40 ticks)
 *   k = 1  green smoke rises from the victim's head / the skull for 120 ticks (RP_SMOKE = item 21, life 60)
 *   k = 2  the long tongue (cl_tongue_out) */
enum { RA_DROP, RA_SPLASH, RA_SMOKE, RA_N };
static struct { RsCgE *e[RA_N]; float spray, smoke, acc; u32 me, mid; } g_cl_ac[2];
static float cl_ac_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * RA_N; i++) {
        RsCgE *x = g_cl_ac[i / RA_N].e[i % RA_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    int p = e->p, on = 0;
    float k = rs_dt(), fl = CYF(0x00620F54u), a[3], d[3];
    RsCgE *sp = g_cl_ac[p].e[RA_SPLASH];
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        if (e->kind == RA_DROP) {
            q->v[1] -= 0.003f * k;
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
            if (q->p[1] < fl + 0.01f) {
                if (sp && sp->em && sp->n < RS_CG_MAX) {
                    float at[3] = { q->p[0], fl + 0.08f, q->p[2] };
                    RsCgP *s2 = rs_cg_add(sp, at, 0.25f);
                    if (s2) s2->spin = (int)(rs_klap_rnd(2.0f) + 2.0f) & 3;
                }
                q->alpha = 0.0f;
            }
        } else if (e->kind == RA_SPLASH) {
            if (q->age > 30.0f) q->alpha -= 25.0f * k;
            if (q->age >= 40.0f) q->alpha = 0.0f;
        } else {
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
            q->alpha = 128.0f * (1.0f - q->age / 60.0f);
            q->size += 0.002f * k;
        }
        if (q->alpha <= 0.0f) { *q = e->q[--e->n]; i--; }
    }
    if (e->kind == RA_DROP) {
        u32 me = g_cl_ac[p].me;
        on = g_cl_ac[p].spray > 0.0f && rs_obj_ok(me, g_cl_ac[p].mid);
        if (on) {
            g_cl_ac[p].spray -= k;
            rs_sn_mouth(me, a, d);
            float yaw = CYF(me + 0xD4u), sx = rs_cosf(yaw), sz = -rs_sinf(yaw);
            g_cl_ac[p].acc += 10.0f * k;
            for (; g_cl_ac[p].acc >= 1.0f; g_cl_ac[p].acc -= 1.0f) {
                RsCgP *q = rs_cg_add(e, a, 0.2f);
                if (!q) { g_cl_ac[p].acc = 0.0f; break; }
                float sd = rs_klap_rnd(0.02f), fw = 0.01f + rs_klap_rnd(0.01f), up = 0.015f + rs_klap_rnd(0.015f);
                q->v[0] = sx * sd + d[0] * fw; q->v[1] = up + d[1] * fw; q->v[2] = sz * sd + d[2] * fw;
                q->p[0] += rs_klap_rnd(0.01f); q->p[1] += rs_klap_rnd(0.01f); q->p[2] += rs_klap_rnd(0.01f);
            }
        }
    } else if (e->kind == RA_SPLASH) {
        on = g_cl_ac[p].spray > 0.0f;
    } else {
        on = g_cl_ac[p].smoke > 0.0f;
        if (on) {
            int s = (int)g_cl_ac[p].smoke;
            g_cl_ac[p].smoke -= k;
            if (s != (int)g_cl_ac[p].smoke) {                          /* one a tick */
                if (g_cl_sk[p].obj && rs_obj_ok(g_cl_sk[p].obj, g_cl_sk[p].oid) && g_cl_sk[p].eat == 0)
                    memcpy(a, (float *)(g_cl_sk[p].obj + 0xA0u), 12);
                else if (rs_obj_ok(e->skel, e->sid)) rs_bone_pos(e->skel, 0x10u, a);
                else a[0] = a[1] = a[2] = -100.0f;
                a[0] += rs_klap_rnd(0.01f); a[1] += 0.06f + rs_klap_rnd(0.03f); a[2] += rs_klap_rnd(0.01f);
                RsCgP *q = a[1] > -50.0f ? rs_cg_add(e, a, 0.25f) : 0;
                if (q) { q->v[0] = rs_klap_rnd(0.01f); q->v[1] = 0.01f + rs_klap_rnd(0.01f); q->v[2] = rs_klap_rnd(0.01f); q->alpha = 128.0f; }
            }
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, al = q->alpha > 255.0f ? 255u : (u32)q->alpha;
        float u = 0.0f, v = 0.0f;
        if (e->kind == RA_DROP) { u32 fr = (u32)(q->age * 0.45f); if (fr > 15u) fr = 15u; u = (float)(fr & 3u) * 0.25f; v = (float)(fr >> 2) * 0.25f; }
        else if (e->kind == RA_SPLASH) { u = (float)(q->spin & 1) * 0.5f; v = (float)(q->spin >> 1) * 0.5f; }
        u32 c = e->kind == RA_SMOKE ? 0x329632u : e->kind == RA_DROP ? 0x9B9B9Bu : 0xFFFFFFu;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = (al << 24) | c;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = u; ((float *)(uv + o))[1] = v;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static void cl_acid(int p, u32 k)
{
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu);
    if (!me || !v) return;
    g_cl_ac[p].me = me; g_cl_ac[p].mid = CYU(me + 4u);
    if (k == 0u) {
        g_cl_ac[p].spray = 88.0f; g_cl_ac[p].acc = 0.0f;
        rs_fx_start(&g_cl_ac[p].e[RA_DROP], p, RA_DROP, "RP_ACID", (void *)cl_ac_emit, me, 0.25f);
        rs_fx_start(&g_cl_ac[p].e[RA_SPLASH], p, RA_SPLASH, "RP_SPLASH", (void *)cl_ac_emit, me, 0.5f);
    } else {
        g_cl_ac[p].smoke = 120.0f;
        rs_fx_start(&g_cl_ac[p].e[RA_SMOKE], p, RA_SMOKE, "RP_SMOKE", (void *)cl_ac_emit, v, 1.0f);
    }
    if (rs_dbg_special()) printf("[reptile] acid %s\n", k ? "smoke" : "drips");
}
static void cl_skull_tick(void)
{
    for (int p = 0; p < 2; p++) {
        u32 s = g_cl_sk[p].obj, v = g_cl_sk[p].v;
        if (!s) continue;
        if (!rs_obj_ok(s, g_cl_sk[p].oid) || !rs_obj_ok(v, g_cl_sk[p].vid)) { g_cl_sk[p].obj = 0; cl_tip_free(p); continue; }
        u32 now = CYU(0x0061C3F8u);
        int ticked = now != g_cl_sk[p].last;
        g_cl_sk[p].last = now;
        if (ticked && g_cl_sk[p].tongue) g_cl_sk[p].len += 0.25f;     /* DA 0xB5280: 0.25 m a tick */
        if (g_cl_sk[p].eat > 0) {                       /* DA 0x64F60: into Reptile's mouth, one tenth of the way per tick */
            u32 me = g_cl_sk[p].me;
            if (!rs_obj_ok(me, g_cl_sk[p].mid)) { g_cl_sk[p].eat = 0; continue; }
            if (!ticked) continue;
            float m[3], *pos = (float *)(s + 0xA0u);
            cl_mouth(me, m);
            int n = g_cl_sk[p].eat--;
            for (int j = 0; j < 3; j++) pos[j] += (m[j] - pos[j]) / (float)n;
            CYU(s + 8u) |= 1u;
            cl_tip(p, pos);
            if (n <= 2 && g_cl_sk[p].rope) g_cl_sk[p].rope[1]++;   /* the rope emitter ends itself */
            if (n <= 1) {                                /* swallowed */
                cl_tip_free(p);
                g_cl_sk[p].tongue = 0;
                ((void (*)(u32))0x00132980u)(s);
                g_cl_sk[p].obj = 0; g_cl_sk[p].eat = 0;
                if (rs_dbg_special()) printf("[reptile] skull eaten\n");
            }
            continue;
        }
        float h[3], c[3], up[3];
        rs_bone_pos(v, 0x10u, h); rs_bone_pos(v, 9u, c);
        float yaw = CYF(v + 0xD4u), fx = rs_sinf(yaw), fz = rs_cosf(yaw);
        for (int j = 0; j < 3; j++) up[j] = h[j] - c[j];
        float fw = up[0] * fx + up[2] * fz, sd = up[0] * fz - up[2] * fx;
        float pitch = rs_atan2(fw, up[1]), roll = rs_atan2(sd, up[1]);
        float *pos = (float *)(s + 0xA0u);
        pos[0] = h[0] + fx * 0.01f; pos[1] = h[1] - 0.02f; pos[2] = h[2] + fz * 0.01f;
        CYU(s + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(s, pitch, yaw, -roll);
        if (g_cl_sk[p].tongue) cl_tip(p, pos);
    }
}
/* Reptile's head bite cameras (native 52 op 0xEB, preset k), around the victim on the line the fighters
 * faced at the start (DA's reptile_fatality_cam keeps one wide shot; these show the ride and the skull) */
static float g_cl_rp_yaw;
static void cl_rp_camera(u32 k)
{
    static const float P[5][6] = {   /* along (from the victim towards Reptile), side, high, look_y, rate */
        { 1.0f, 3.8f, 1.5f, 1.0f, 1.0f },     /* 0: the leap */
        { 0.6f, 3.0f, 2.3f, 1.9f, 1.0f },     /* 1: riding the shoulders */
        { -0.5f, 1.9f, 2.1f, 1.6f, 0.08f },   /* 2: the acid on the head, close */
        { 1.4f, 4.6f, 1.6f, 0.8f, 0.04f },    /* 3: the jump off, the body falls */
        { -1.0f, 2.2f, 1.2f, 0.5f, 1.0f },    /* 4: the skull on the floor */
    };
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), cam = CYU(0x006217F4u);
    if (!me || !v || !cam || k > 4u) return;
    if (k == 0u) g_cl_rp_yaw = CYF(me + 0xD4u);
    float ux = rs_sinf(g_cl_rp_yaw), uz = rs_cosf(g_cl_rp_yaw), fl = CYF(0x00620F54u);   /* Reptile -> victim */
    float vx = CYF(v + 0xA0u), vz = CYF(v + 0xA8u), side = P[k][1];
    if ((CYF(cam + 0xA0u) - vx) * -uz + (CYF(cam + 0xA8u) - vz) * ux < 0.0f) side = -side;
    ((void (*)(void))0x00052D60u)();
    CYF(0x00621708u) = vx - ux * P[k][0] - uz * side;
    CYF(0x0062170Cu) = fl + P[k][2];
    CYF(0x00621710u) = vz - uz * P[k][0] + ux * side;
    CYF(0x00621714u) = vx - ux * 0.4f; CYF(0x00621718u) = fl + P[k][3]; CYF(0x0062171Cu) = vz - uz * 0.4f;
    CYF(0x00621724u) = CYF(0x00621728u) = P[k][4];
    CYU(0x0062172Cu) = me; CYU(0x00621730u) = v;
    CYU(0x00621700u) = 4u; CYU(0x00621704u) = 4u;
    ((void (*)(u32, u32))0x0004EC90u)(0x00053D20u, 1u);
}
/* Reptile's head bite, the victim after the bite (native 52 op 0xEC k). DA's FT_R_reptile_fall is a headless
 * stagger (pelvis stays ~1.1 m up for its 399 frames) and DA dropped the body in engine code.
 * k = 0 when the stagger starts: the 2-fighter anim leaves her object ~0.9 m low, so the stagger played
 *       inside the floor: put the object back on the floor.
 * k = 1 later: she falls on her back and stays down (as Kano's victim, rs_ka_collapse: shared R_Buppercut3,
 *       the flight done here, the anim stopped before its end so she doesn't stand up). */
static void cl_rp_body(u32 k)
{
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), vc = CYU(0x0046BC78u);
    if (!me || !v || !vc) return;
    float fl = CYF(0x00620F54u), pel[3];
    rs_bone_pos(v, 0u, pel);
    if (rs_dbg_special()) printf("[reptile] body %u: object y %d mm, pelvis y %d mm, floor %d mm\n", k, (int)(CYF(v + 0xA4u) * 1000), (int)(pel[1] * 1000), (int)(fl * 1000));
    if (k == 0u) {                                     /* the 2-fighter anim left her bound to Reptile: his landing pulled her into the floor */
        ((void (*)(void))0x001698F0u)();
        CYF(vc + 0xB4u) = 1.0f;                        /* the 2-fighter anim had switched her own anim off */
        ((void (*)(u32, u32))0x0013BB40u)(CYU(0x0046BC74u), 0x000FF680u);
        if (getenv("MKD_DBG_RPWATCH")) watch_arm(v + 0xA4u, v + 0xA8u);
        return;
    }
    u32 r = ((u32 (*)(u32))0x001A05D0u)(0x64u + 85u);
    if (!r) return;
    float yaw = CYF(v + 0xD4u), x = pel[0], y = pel[1], z = pel[2], vy = 0.03f, low = fl + 0.16f;
    ((void (*)(u32, u32, u32))0x000FA7C0u)(vc, r, 3u);
    CYF(vc + 0x44u) = 1.0f;
    CYF(vc + 0x64u) = 0.0f;                              /* no root motion: the object is the pelvis now */
    CYU(v + 8u) &= ~0x300u;
    int landed = 0;
    for (int i = 0; i < 200; i++) {
        float t = rs_dt();
        if (!landed) {
            vy -= 0.007f * t;
            y += vy * t;
            x -= rs_sinf(yaw) * 0.02f * t;
            z -= rs_cosf(yaw) * 0.02f * t;
            if (y <= low) { y = low; landed = 1; ((void (*)(u32, float))0x00050510u)(2u, 0.015f); CYF(vc + 0x44u) = 1.5f; }
        }
        CYF(v + 0xA0u) = x; CYF(v + 0xA4u) = y; CYF(v + 0xA8u) = z;
        CYF(v + 0xB0u) = CYF(v + 0xB4u) = CYF(v + 0xB8u) = 0.0f;
        CYU(v + 8u) |= 1u;
        if (CYF(vc + 0x38u) >= CYF(vc + 0x40u) - 3.0f) { CYF(vc + 0x44u) = 0.0f; if (landed) break; }
        rs_yield(1.0f);
    }
    if (rs_dbg_special()) printf("[reptile] body down: y %d mm, frame %d of %d\n", (int)(CYF(v + 0xA4u) * 1000), (int)CYF(vc + 0x38u), (int)CYF(vc + 0x40u));
}
/* op 0xEE 2: DA jump-off frame 124 (0xB51D0): the long tongue reaches out from his mouth to the skull on the victim's neck */
static void cl_tongue_out(int p)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, u32, u32 *);
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), vf = CYU(0x0046BC68u) ? CYU(CYU(0x0046BC68u) + 0x58u) : 0u;
    u32 f = rs_fighter(p), s = g_cl_sk[p].obj;
    if (!me || !s) return;
    (void)v; (void)vf;
    g_cl_sk[p].me = me; g_cl_sk[p].mid = CYU(me + 4u); g_cl_sk[p].tongue = 1; g_cl_sk[p].len = 0.0f;
    /* the long tongue: Deception's spear rope (as Mavado's cords) from the skull to his head bone; texture TONGUE
     * (DA reptile.ssf chunk 0 item 8 as a sh_ item, tools/mkda/fighters/reptile.ini) */
    cl_tip_free(p);
    if (rs_ka_organ(p, 2, "REPSKULL")) {             /* the tip: a second skull prop, faded out */
        RsOrgan *o = &g_rs_ka[p].org[2];
        g_cl_sk[p].tip = o->obj; g_cl_sk[p].tid = o->oid; o->obj = 0;
        for (u32 c = 0; c < CYU(g_cl_sk[p].tip + 0x14u) && c < 4u; c++)
            ((void (*)(u32, u32, u32))0x0020CCF0u)(CYU(g_cl_sk[p].tip + 0x18u + 4u * c), 0x000801D0u, 0u);
        cl_tip(p, (const float *)(s + 0xA0u));
    }
    if (f && CYU(f + 0x30u) == me) {
        u32 *rec = g_cl_sk[p].rope;
        if (!rec) rec = g_cl_sk[p].rope = (u32 *)game_alloc(0x40u, 16u);
        if (rec) {
            static u32 serial = 0x7E000000u;
            memset(rec, 0, 0x40u);
            rec[1] = ++serial;
            rec[0x1C / 4] = f;
            u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, 100, 0x202u, 0, 0, 0x501Au, 0x00161E50u, &em);
            if (pr && em) {
                ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
                ((void (*)(u32, u32, u32))0x00138F10u)(em, g_cl_sk[p].tip ? g_cl_sk[p].tip : s, 0u);
                CYU(em + 0x2B4u) = (u32)rec;
                CYU(em + 0x2B8u) = rec[1];
                CYU(em + 0x288u) = 0x10u;
                u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(me), "TONGUE");
                if (tex) ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
                CYU(em + 400u) |= 2u;
                CYF(em + 500u) = 0.06f;
                CYU(em + 8u) |= 8u;
                CYF(em + 0x294u) = 0.15f; CYF(em + 0x298u) = 0.0f; CYF(em + 0x29Cu) = 0.955f; CYF(em + 0x2A0u) = 0.94f; CYF(em + 0x2A4u) = 0.0f;
                CYU(em + 0x284u) = 3u;
                CYU(em + 0x28Cu) = 1u;
                CYF(em + 0x28u) = -50.0f;
                if (rs_dbg_special()) printf("[reptile] tongue rope %x, texture %x\n", em, tex);
            }
        }
    }
    if (rs_dbg_special()) printf("[reptile] tongue out\n");
}
/* op 0xED: DA jump-off frame 175: the victim's neck bleeds, the skull comes off and the tongue pulls it into his
 * mouth over 10 ticks (DA 0x64F60) */
static void cl_eat_skull(int p)
{
    u32 v = CYU(0x0046BC6Cu), vf = CYU(0x0046BC68u) ? CYU(CYU(0x0046BC68u) + 0x58u) : 0u;
    if (!g_cl_sk[p].obj) return;
    if (!g_cl_sk[p].tongue) cl_tongue_out(p);
    g_cl_sk[p].len = 100.0f;
    g_cl_sk[p].eat = 10;
    if (vf && v) { rs_cy_blood(7u, 9u, vf, v); rs_cy_blood(0x18u, 9u, vf, v); }   /* DA 0xFB400 / 0x32500: the neck */
    if (rs_dbg_special()) printf("[reptile] skull off, into his mouth\n");
}
static void rs_classic(int p, u32 *a)
{
    if (a[0] >= 0xE4u && a[0] <= 0xE8u) {
        static void (*const fat[5])(int, u32 *) = { cl_scorpion, cl_subzero, cl_kenshi, cl_boraicho, cl_raiden };
        fat[a[0] - 0xE4u](p, a);
        return;
    }
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u;
    if (a[0] == 0xE3u) { cl_flames(p); return; }
    if (a[0] == 0xE9u) { cl_light(p); return; }
    if (a[0] == 0xEAu) { cl_acid_skull(p); return; }
    if (a[0] == 0xEBu) { cl_rp_camera(a[1]); return; }
    if (a[0] == 0xECu) { cl_rp_body(a[1]); return; }
    if (a[0] == 0xEDu) { cl_eat_skull(p); return; }
    if (a[0] == 0xEEu) { if (a[1] == 2u) cl_tongue_out(p); else cl_acid(p, a[1]); return; }
    if (!me) return;
    if (a[0] == 0xE0u) rs_cl_fx(p, CL_ICE, me);
    else if (a[0] == 0xE2u) {                             /* Scorpion's spear goes from his hip into his hand */
        u32 sp = CYU(f + 0x40u), d = a[1];
        if (!rs_obj_ok(sp, CYU(f + 0x44u)) || !d) { printf("[scorpion] no spear\n"); return; }
        CYU(sp + 0x5Cu) = d;
        CYU(sp + 0x60u) = 1u;
        ((void (*)(u32, u32))0x001C12D0u)(f, sp);
    }
    else if (a[0] == 0xE1u) g_rs_cl[p].on[CL_ICE] = 0;
}
