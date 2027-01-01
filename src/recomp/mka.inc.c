/* mka.inc.c (#included by roster.inc.c): script calls of MK: Armageddon that Deception doesn't have = native 52
 * ops 0x100.., numbered in tools/mka/mk7x_manual.py. Addresses in the comments are Armageddon's (Xbox). */
#define MK_RET CYU(CYU(0x005FF630u) + 0x2Cu)
static void mk_play(u32 id, u32 mode) { ((void (*)(u32, u32, float))0x00073000u)(((u32 (*)(u32))0x001A05D0u)(id), mode, 0.1f); }
#define MKF(x) (*(float *)&(x))
typedef struct { u32 obj, oid, proj; int kind, n; float t, to[3], v0; } MkMove;    /* moves of a projectile */
static MkMove g_mk_mv[4];
typedef struct { u32 on, fx[2]; float t, r, x, z; } MkHole;
static MkHole g_mk_hole[2];
typedef struct { u32 obj, oid; int st; float s, step, t, hold, wait; } MkScale;
static MkScale g_mk_sc[2];
static u32 g_mk_item[2][2];
static u8 g_mk_fake[2][0x110];

static const char *mk_str(int i) { return ((const char *(*)(u32))0x0012C5A0u)((u32)i); }
static void mk_alpha(u32 obj, u32 al)
{
    for (u32 c = 0; obj && c < CYU(obj + 0x14u) && c < 8u; c++)
        ((void (*)(u32, u32, u32))0x0020CCF0u)(CYU(obj + 0x18u + 4u * c), 0x000801D0u, al > 255u ? 255u : al);
}
static void mk_dir(float *d, float yaw) { d[0] = rs_sinf(yaw); d[1] = 0.0f; d[2] = rs_cosf(yaw); }
/* 0x0817D0: is he inside the capsule (radius, length) that starts `high` up and `fwd` in front of me? Then hit him */
static u32 mk_check(u32 *a)
{
    u32 me = CYU(0x005FE9DCu), pl = CYU(0x005FE9E0u), him = pl ? CYU(pl + 0x10u) : 0u;
    float d[3], p[3];
    if (!him || !((u32 (*)(u32))0x00069DA0u)(pl)) return 0;
    if (!a[6]) {                                        /* an attack that can't be blocked does not hit him lying down */
        u32 s = CYU(him + 0x214u);
        if (s == 0x100u || s == 0x101u || s == 0x302u || s == 0x900u || s == 0x901u || s == 0x1300u) return 0;
    }
    mk_dir(d, CYF(me + 0xD4u));
    p[0] = CYF(me + 0xA0u) + d[0] * MKF(a[3]); p[1] = CYF(me + 0xA4u) + MKF(a[2]); p[2] = CYF(me + 0xA8u) + d[2] * MKF(a[3]);
    if (!((u32 (*)(u32, float *, u32, u32, u32))0x000621A0u)(CYU(him + 0x18u), p, me + 0xD0u, a[0], a[1])) return 0;
    ((void (*)(u32, u32))0x000BC4A0u)(1u, pl == CYU(0x0062101Cu));
    ((void (*)(void))0x00071650u)();
    ((void (*)(u32, u32, u32))0x0019E8D0u)(a[4], a[5], a[6]);
    return 1;
}
static int mk_window(void)                              /* may the attack still hit? */
{
    if (((u32 (*)(u32))0x00069DA0u)(CYU(0x005FE9E0u))) return 1;
    int s = ((int (*)(void))0x00094AC0u)();
    return (s == -1 || s == 3) ? 0 : -1;
}
static void mk_check_ticks(u32 *a)                      /* 0x0B27F0 */
{
    ((void (*)(void))0x00094A80u)();
    for (float t = 0.0f; t < MKF(a[7]); t += rs_dt()) {
        int w = mk_window();
        if (w < 0 || (w > 0 && mk_check(a))) break;
        rs_yield(1.0f);
        ((void (*)(void))0x000732B0u)();
    }
    ((void (*)(void))0x00071DE0u)();
}
static void mk_ray(u32 *a)                              /* 0x0B2530: origin, direction, radius, -, reaction, damage, block, ticks */
{
    float *o = (float *)a[0], *d = (float *)a[1], l = rs_sqrtf(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
    if (l < 1e-6f) return;
    ((void (*)(void))0x00094A80u)();
    for (float t = 0.0f; t < MKF(a[7]); t += rs_dt()) {
        int w = mk_window();
        if (w < 0) break;
        if (w > 0) {
            float *h = (float *)(CYU(0x005FE9D8u) + 0xA0u), q[3], k = 0.0f, e = 0.0f;
            for (int i = 0; i < 3; i++) { q[i] = h[i] - o[i]; k += q[i] * d[i] / l; }
            for (int i = 0; i < 3; i++) { q[i] -= k * d[i] / l; e += q[i] * q[i]; }
            if (k >= 0.0f && rs_sqrtf(e) < MKF(a[2])) { ((void (*)(u32, u32, u32))0x0019E8D0u)(a[4], a[5], a[6]); break; }
        }
        rs_yield(1.0f);
        ((void (*)(void))0x000732B0u)();
    }
    ((void (*)(void))0x00071DE0u)();
}
static void mk_beside_him(float dist, float high)       /* 0x1D31D0: to the other side of him */
{
    float *m = (float *)(CYU(0x005FE9DCu) + 0xA0u), *h = (float *)(CYU(0x005FE9D8u) + 0xA0u);
    float x = m[0] - h[0], z = m[2] - h[2], l = rs_sqrtf(x * x + z * z);
    if (l < 1e-4f) { x = 1.0f; z = 0.0f; l = 1.0f; }
    m[0] = h[0] - x / l * dist; m[2] = h[2] - z / l * dist;
    if (high != 0.0f) m[1] = CYF(0x00620F54u) + high;
}
/* projectile moves: 1 bounce (n times, keeping `v0` of the speed), 2 / 3 = after `t` ticks go to the point `to`
 * and fall from above / come up out of the floor (0x2044F0, 0x203EF0). */
static void mk_move(int kind, int n, float v, const float *to)
{
    u32 pr = CYU(0x00471AF4u), o = pr ? rs_proj_obj(pr) : 0u;
    if (!o) return;
    MkMove *m = &g_mk_mv[0];
    for (int i = 0; i < 4; i++) if (!g_mk_mv[i].obj) { m = &g_mk_mv[i]; break; }
    memset(m, 0, sizeof *m);
    m->obj = o; m->oid = CYU(o + 4u); m->proj = pr; m->kind = kind; m->n = n; m->v0 = v;
    if (to) { memcpy(m->to, to, 12); m->t = CYF(pr + 0x30u); CYF(pr + 0x30u) = 600.0f; }
}
static RsProp g_mk_bomb[2];
static void mk_fx_at(const char *name, int p, const float *q)
{
    u32 tmp[2], d = ((u32 (*)(const char *, u32, u32 *))0x00168FB0u)(name, 1u << (CYU(p ? 0x00621034u : 0x00620FC8u) & 31u), tmp);
    if (rs_dbg_special()) printf("[fx] %s: %x, %x\n", name, d, d ? ((u32 (*)(u32))0x00164740u)(d) : 0u);
    if (!d || !((u32 (*)(u32))0x00164740u)(d)) return;
    ((void (*)(u32, u32, float, float, float))0x00168940u)(d, 0x202u, q[0], q[1], q[2]);
    ((void (*)(u32))0x00166D90u)(d);
    ((void (*)(u32))0x00166B80u)(d);
}
/* 0x0A6ED0 / 0x0A72F0: Cyrax's bomb, on a script process of its own. a: speed, can be kicked away, reaction, sounds
 * bounce 1-3 / explosion */
static void mk_bomb(int p, u32 *a)
{
    typedef u32 (*near_t)(u32, float *, float *, float, float);
    RsProp *b = &g_mk_bomb[p];
    u32 sk = CYU(rs_fighter(p) + 0x30u), pl[2] = { 0x00620FC4u, 0x00621030u };
    float v[3], at[3], down[3] = { -1.5707964f, 0.0f, 0.0f }, roll = 0.0f, turn = 0.2f, yaw, fuse = 100.0f;
    int n = 0, who = p ^ 1, held = 0;
    rs_prop_free(b);
    u32 o = sk ? ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("CYRAX_BOMB", p, 0x600Eu, 0u) : 0u;
    if (!o) { printf("[mka] no CYRAX_BOMB in player %d's pack\n", p + 1); return; }
    ((void (*)(u32))0x00130A10u)(o);
    { static u32 none[2]; ((u32 (*)(u32, u32 *))0x000F9820u)(o, none); }
    CYU(o + 0x2Cu) = CYU(sk + 0x2Cu);
    b->obj = o; b->oid = CYU(o + 4u);
    rs_scale(o, 1.5f);
    rs_bone_pos(sk, 9u, at);
    yaw = CYF(sk + 0xD4u);
    mk_dir(v, yaw);
    for (int i = 0; i < 3; i++) v[i] *= MKF(a[0]);
    if (rs_dbg_special()) printf("[bomb] P%d throws at %.3f\n", p + 1, MKF(a[0]));
    for (;;) {
        float k = rs_dt(), g = CYF(0x00620F54u) + 0.16f;
        if (!rs_obj_ok(o, b->oid)) { b->obj = 0; return; }
        b->beat = CYU(0x0061C3F8u);
        if (n < 3) {
            v[1] -= 0.005f * k;
            for (int i = 0; i < 3; i++) at[i] += v[i] * k;
            roll += turn * k;
            if (at[1] < g) {
                at[1] = g;
                rs_snd(a[3 + (int)(rs_klap_rnd(1.49f) + 1.5f) % 3]);
                if (++n == 3) v[0] = v[1] = v[2] = 0.0f;
                else { v[0] *= 0.5f; v[1] *= -0.6f; v[2] *= 0.5f; turn *= -0.6f; }
            }
        }
        memcpy((float *)(o + 0xA0u), at, 12);
        CYU(o + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(o, roll, yaw, 0.0f);
        if ((fuse -= k) < 1.0f) break;
        if (a[1]) {                                     /* it bounces off a body, and a fighter's foot sends it away */
            int touch = -1;
            for (int i = 0; i < 2; i++) if (((near_t)0x000621A0u)(pl[i], at, down, 0.15f, 0.02f)) { if (i == who) touch = i; else if (touch < 0) touch = 2; }
            if (touch < 0) held = 0;
            else if (!held && touch == who) {
                if (n < 3) { v[0] *= -0.3f; v[1] *= 0.6f; v[2] *= -0.3f; }
                else {
                    u32 q = CYU(rs_fighter(who) + 0x30u), r = CYU(rs_fighter(who ^ 1) + 0x30u);
                    float x = CYF(r + 0xA0u) - CYF(q + 0xA0u), z = CYF(r + 0xA8u) - CYF(q + 0xA8u), l = rs_sqrtf(x * x + z * z);
                    if (l > 0.01f) { v[0] = x / l * 0.04f; v[2] = z / l * 0.04f; v[1] = 0.03f; n = 1; turn = 0.2f; }
                }
                held = 1; who ^= 1;
            }
        }
        rs_yield(1.0f);
    }
    rs_prop_free(b);
    rs_snd(a[6]);
    mk_fx_at("bomb_explosion", p, at);
    mk_fx_at("bomb_shards", p, at);
    int hit = ((near_t)0x000621A0u)(pl[p ^ 1], at, down, 1.0f, 0.1f) && !((CYU(rs_fighter(p ^ 1) + 0x1Cu) >> 7) & 1u);
    if (rs_dbg_special()) printf("[bomb] explodes at %.2f %.2f %.2f: %s\n", at[0], at[1], at[2], hit ? "hit" : "miss");
    if (hit) ((void (*)(u32, u32, u32))0x0019E8D0u)(a[2], 0x3E23D70Au, 5u);
}
static void mk_tick(void)
{
    for (int i = 0; i < 2; i++)                         /* its process is gone (end of the round) */
        if (g_mk_bomb[i].obj && CYU(0x0061C3F8u) - g_mk_bomb[i].beat > 4u) rs_prop_free(&g_mk_bomb[i]);
    float k = rs_dt(), fl = CYF(0x00620F54u);
    for (int i = 0; i < 4; i++) {
        MkMove *m = &g_mk_mv[i];
        if (!m->obj) continue;
        if (!rs_obj_ok(m->obj, m->oid)) { m->obj = 0; continue; }
        float *p = (float *)(m->obj + 0xA0u), *v = (float *)(m->obj + 0xB0u);
        if (m->kind == 2 && CYU(m->proj + 0x44u) == 0xFFFFFFFFu) CYF(m->proj + 0x50u) = 0.01f;    /* (black hole) must reach the floor, not end at a body */
        if (m->kind == 1) {
            if (v[1] < 0.0f && p[1] + v[1] * k < fl + 0.1f && m->n > 0) { v[1] *= -m->v0; v[0] *= m->v0; v[2] *= m->v0; p[1] = fl + 0.1f; m->n--; }
        } else if (m->t > 0.0f && (m->t -= k) <= 0.0f) {
            p[0] = m->to[0]; p[2] = m->to[2];
            if (m->kind == 2 && v[1] > 0.0f) { v[0] = -v[0]; v[1] = -v[1]; v[2] = -v[2]; }
            else if (m->kind == 2) p[1] = fl + 4.0f;
            else if (v[1] <= 0.0f) { v[0] = -v[0]; v[1] = -v[1]; v[2] = -v[2]; }
            else p[1] = fl - 0.5f;
        }
    }
    for (int i = 0; i < 2; i++) {
        MkScale *s = &g_mk_sc[i];
        if (!s->obj) continue;
        if (!rs_obj_ok(s->obj, s->oid)) { s->obj = 0; continue; }
        if (s->st == 0) { s->s -= s->step * k; if (s->s < 0.1f) s->s = 0.1f; if ((s->hold -= k) < 0.0f) s->st = 1; }
        else if (s->st == 1) { if ((s->wait -= k) <= 0.0f) s->st = 2; }
        else s->s += s->step * k;
        if (s->s >= 1.0f && s->st == 2) { s->s = 1.0f; }
        float *q = (float *)(s->obj + 0xF0u);
        q[0] = q[1] = q[2] = s->s;
        CYU(s->obj + 8u) |= 0x40u;
        if (s->s >= 1.0f && s->st == 2) s->obj = 0;
    }
}
/* Stryker's stun gun, engine code behind native throw_spear: the tip flies to his chest on its wire and holds on while
 * his reaction script r_tazer shakes. a: reaction, his animations in / loop / out, sounds shot / end */
static void mk_tazer(int p, u32 *a)
{
    u32 pl = CYU(0x005FE9E0u), me = CYU(0x005FE9DCu), him = CYU(0x005FE9D8u), hp = pl ? CYU(pl + 0x10u) : 0u;
    if (p < 0 || !hp || !him) return;
    int mir = (CYU(me + 8u) >> 17) & 1u, hand = mir ? 0 : 1, hit = 0;
    RsHook *h = &g_rs_hook[p][hand];
    float t;
    ((void (*)(u32))0x00073AC0u)(0x426Au);
    mk_play(a[1], 3u);
    for (t = 0.0f; t < 14.0f; t += rs_dt()) rs_yield(1.0f);
    float *m = (float *)(me + 0xA0u), *q = (float *)(him + 0xA0u), dx = q[0] - m[0], dz = q[2] - m[2], l = rs_sqrtf(dx * dx + dz * dz), d[3], to[3];
    mk_dir(d, CYF(me + 0xD4u));
    if (l < 1e-3f) l = 1e-3f;
    int ahead = (dx * d[0] + dz * d[2]) / l > 0.8f && l < 5.0f;
    g_rs_hook_model = "STRYKER_TAZER_TIP";
    h->phase = 0;
    rs_hook_fire(p, hand);
    g_rs_hook_model = "HOOK";
    if (ahead) rs_bone_pos(him, 9u, to);
    else { to[0] = h->from[0] + d[0] * 4.5f; to[1] = h->from[1]; to[2] = h->from[2] + d[2] * 4.5f; }
    memcpy(h->to, to, 12);
    h->dur = ahead ? 3.0f + l * 2.0f : 12.0f;
    rs_snd(a[4]);
    mk_play(a[2], 0u);
    if (rs_dbg_special()) printf("[tazer] shot, %.2f m, %s, prop %x\n", l, ahead ? "at him" : "past him", h->obj);
    for (t = 0.0f; t < 20.0f && h->phase == 1; t += rs_dt()) rs_yield(1.0f);
    if (ahead) {
        u32 s = CYU(hp + 0x214u);
        rs_bone_pos(him, 9u, d);
        for (int i = 0; i < 3; i++) d[i] -= to[i];
        if (d[0] * d[0] + d[1] * d[1] + d[2] * d[2] < 0.5f && s != 0x100u && s != 0x101u && s != 0x302u && s != 0x900u && s != 0x901u && s != 0x1300u) {
            ((void (*)(u32, u32))0x000BC4A0u)(1u, pl == CYU(0x0062101Cu));
            ((void (*)(u32, float, u32))0x0019E8D0u)(a[0], 0.12f, 3u);
            rs_yield(2.0f);
            hit = CYU(hp + 0x214u) == 0x425Cu;
        }
    }
    if (rs_dbg_special()) printf("[tazer] %s\n", hit ? "hit" : "missed or blocked");
    for (t = 0.0f; hit && t < 70.0f && CYU(hp + 0x214u) == 0x425Cu; t += rs_dt()) {
        if (h->phase == 2 && rs_obj_ok(h->obj, h->oid)) { rs_bone_pos(him, 9u, (float *)(h->obj + 0xA0u)); CYU(h->obj + 8u) |= 1u; }
        rs_yield(1.0f);
    }
    ((void (*)(u32))0x00073AC0u)(0x4206u);
    rs_hook_reel(p, hand);
    mk_play(a[3], 3u);
    for (t = 0.0f; t < 24.0f; t += rs_dt()) rs_yield(1.0f);
}
/* Jarek's lasso (engine process 0x5019 of Armageddon): the script makes the hook, this flies it on its cord.
 * g_mk_las: 1 thrown, 2 caught him (the cord then holds on to him until he is down) */
static struct { int st, hand; float t; } g_mk_las[2];
static RsHook *mk_lasso(int p, u32 hook)
{
    int hand = (CYU(CYU(0x005FE9DCu) + 8u) >> 17) & 1u ? 0 : 1;
    RsHook *h = &g_rs_hook[p][hand];
    if (h->phase) { if (h->obj == hook) h->obj = 0; rs_hook_free(h); }
    for (int i = 0; i < 3; i++) CYU(hook + 0xB0u + 4u * (u32)i) = 0u;
    g_rs_hook_own = hook;
    rs_hook_fire(p, hand);
    g_rs_hook_own = 0;
    g_mk_las[p].hand = hand; g_mk_las[p].t = 0.0f;
    return h;
}
static u32 mk_lasso_wait(int p, u32 rx)                 /* -> 1 = he is caught */
{
    u32 pl = CYU(0x005FE9E0u), me = CYU(0x005FE9DCu), him = CYU(0x005FE9D8u), hp = pl ? CYU(pl + 0x10u) : 0u, hit = 0;
    if (!hp || !him || !g_mk_las[p].st) return 0;
    RsHook *h = &g_rs_hook[p][g_mk_las[p].hand];
    float *m = (float *)(me + 0xA0u), *q = (float *)(him + 0xA0u), dx = q[0] - m[0], dz = q[2] - m[2], l = rs_sqrtf(dx * dx + dz * dz), d[3];
    mk_dir(d, CYF(me + 0xD4u));
    if (l < 1e-3f) l = 1e-3f;
    int ahead = (dx * d[0] + dz * d[2]) / l > 0.8f && l < 4.5f;
    if (ahead) rs_bone_pos(him, 9u, h->to);
    else { h->to[0] = h->from[0] + d[0] * 4.5f; h->to[1] = h->from[1]; h->to[2] = h->from[2] + d[2] * 4.5f; }
    h->dur = ahead ? 4.0f + l * 4.0f : 22.0f;
    for (float t = 0.0f; t < 40.0f && h->phase == 1; t += rs_dt()) rs_yield(1.0f);
    if (ahead && h->phase == 2) {
        u32 s = CYU(hp + 0x214u);
        rs_bone_pos(him, 9u, d);
        for (int i = 0; i < 3; i++) d[i] -= h->to[i];
        if (d[0] * d[0] + d[1] * d[1] + d[2] * d[2] < 0.4f && s != 0x100u && s != 0x101u && s != 0x302u && s != 0x900u && s != 0x901u && s != 0x1300u) {
            ((void (*)(u32, u32))0x000BC4A0u)(1u, pl == CYU(0x0062101Cu));
            ((void (*)(u32, float, u32))0x0019E8D0u)(rx, 0.05f, 3u);
            rs_yield(2.0f);
            hit = CYU(hp + 0x214u) == 0x605u;
        }
    }
    if (rs_dbg_special()) printf("[lasso] %.2f m, %s, his state %x\n", l, hit ? "caught" : "missed or blocked", CYU(hp + 0x214u));
    g_mk_las[p].st = hit ? 2 : 0; g_mk_las[p].t = 0.0f;
    if (!hit) rs_hook_reel(p, g_mk_las[p].hand);
    return hit;
}
static void mk_lasso_tick(void)
{
    for (int p = 0; p < 2; p++) {
        if (g_mk_las[p].st != 2) continue;
        RsHook *h = &g_rs_hook[p][g_mk_las[p].hand];
        u32 f = rs_fighter(p ^ 1), sk = f ? CYU(f + 0x30u) : 0u;
        g_mk_las[p].t += rs_dt();
        if (h->phase != 2 || !sk || !rs_obj_ok(h->obj, h->oid)) { g_mk_las[p].st = 0; continue; }
        if (CYU(f + 0x214u) == 0x600u || g_mk_las[p].t > 180.0f) { g_mk_las[p].st = 0; rs_hook_reel(p, g_mk_las[p].hand); continue; }
        rs_bone_pos(sk, 9u, (float *)(h->obj + 0xA0u));
        CYU(h->obj + 8u) |= 1u;
    }
}
/* A script of the player's that runs beside his own: his process header (+8..+0x14), which the hit code reads, and the
 * "current player" variables while it runs, as the game's own smoke process 0xB011 has them */
/* Process header: +8 the opponent's process, +0x10 / +0x14 the OPPONENT's record and object (the hit function
 * 0x19E8D0 takes its victim from there); ours is kept at +0x20. */
typedef struct { u32 obj, id, ctl, cid; } MkProp;
static MkProp g_mk_prop[4];
static MkProp *mk_prop(u32 obj)
{
    MkProp *f = 0;
    if (!obj) return 0;
    for (int i = 0; i < 4; i++) {
        MkProp *q = &g_mk_prop[i];
        if (q->obj == obj && q->id == CYU(obj + 4u)) { if (q->ctl && CYU(q->ctl + 4u) != q->cid) q->ctl = 0; return q; }
        if (!q->obj || !rs_obj_ok(q->obj, q->id)) f = q;
    }
    if (f) { f->obj = obj; f->id = CYU(obj + 4u); f->ctl = f->cid = 0; }
    return f;
}
static u32 mk_prop_anim(u32 *a)                         /* object, animation, mode, speed, blend, start frame */
{
    MkProp *q = mk_prop(a[0]);
    u32 rec = ((u32 (*)(u32))0x001A05D0u)(a[1]);
    if (!q || !rec) return 0u;
    if (!q->ctl) {
        q->ctl = ((u32 (*)(u32, u32, u32, u32, float, float, u32))0x00040410u)(q->obj, rec, 0u, 0u, 1.0f, MKF(a[3]), 0u);
        q->cid = q->ctl ? CYU(q->ctl + 4u) : 0u;
        if (!q->ctl) return 0u;
    }
    CYF(q->ctl + 0x64u) = 1.0f;                           /* the root track lifts it out of the floor */
    if (MKF(a[4]) < 1.0f) ((u32 (*)(u32, u32, u32, float, float))0x000FACB0u)(q->ctl, rec, a[2], MKF(a[4]), MKF(a[5]));
    else ((u32 (*)(u32, u32, u32))0x000FA7C0u)(q->ctl, rec, a[2]);
    CYF(q->ctl + 0x44u) = MKF(a[3]);
    return 1u;
}
static void mk_enter(void)
{
    u32 d = CYU(0x005FF3D8u), f = d ? CYU(d + 0x20u) : 0u, g = !f ? 0u : f == CYU(0x0062101Cu) ? CYU(0x00621088u) : CYU(0x0062101Cu);
    CYU(0x005FE9E0u) = f; CYU(0x005FE9D4u) = g;
    CYU(0x005FE9DCu) = f ? CYU(f + 0x30u) : 0u; CYU(0x005FE9D8u) = g ? CYU(g + 0x30u) : 0u;
}
static void mk_leave(void) { CYU(0x005FE9E0u) = CYU(0x005FE9DCu) = CYU(0x005FE9D4u) = CYU(0x005FE9D8u) = 0u; }
static float mk_proc(void)
{
    u32 d = CYU(0x005FF3D8u), m = CYU(d + 0x18u);
    mk_enter();
    ((void (*)(u32, u32))0x0012BD20u)(m, CYU(d + 0x1Cu));
    ((void (*)(u32))0x0012BE10u)(m);
    return -1.0f;                                       /* < 0 = done, 0 = again */
}
static void mk_start(int p, u32 func)
{
    u32 cur = CYU(0x005FF3D8u), f = p >= 0 ? rs_fighter(p) : 0u, g, d = 0, pr;
    if (!f || (f != CYU(0x0062101Cu) && f != CYU(0x00621088u))) { printf("[mka] script %u: no player\n", func); return; }
    pr = ((u32 (*)(u32, u32, float (*)(void), u32, u32 *))0x00139E30u)(0xB011u, 0x1Eu, mk_proc, 0x28u, &d);
    if (!pr || !d) return;
    CYU(d + 8u) = CYU(cur + 8u); CYU(d + 0xCu) = CYU(cur + 0xCu);
    g = f == CYU(0x0062101Cu) ? CYU(0x00621088u) : CYU(0x0062101Cu);
    CYU(d + 0x10u) = g; CYU(d + 0x14u) = g ? CYU(g + 0x30u) : 0u; CYU(d + 0x20u) = f;
    CYU(d + 0x18u) = CYU(f + 0x444u); CYU(d + 0x1Cu) = func;
    CYU(pr + 0x28u) = (u32)mk_enter; CYU(pr + 0x2Cu) = (u32)mk_leave;
    ((void (*)(u32))0x0012B3A0u)(pr);
}
/* Stryker's gun (MKA 0x3000043 load_weapon2 / 0x10001EF its object): WEAPON2 of his pack held
 * on the right hand (bone 0x19, grip from his MKA hand desc; mirrored like rs_jx_gun); his own scripts hide / show it around a shot. */
static struct { u32 obj, id, m, mid, skel, sid; } g_mk_gun[2];
static void mk_gun_show(u32 o, u32 on)
{
    u32 nc = CYU(o + 0x14u);                                   /* as fc_props: atomic flag byte +2 bit 4 = drawn */
    for (u32 c = 0; c < nc && c < 8u; c++) {
        u32 cl = CYU(o + 0x18u + 4u * c), end = cl + 8u, k = 0;
        for (u32 at = cl ? CYU(end) : end; at != end && k < 64u; at = CYU(at), k++) {
            volatile u8 *fl = (volatile u8 *)(at - 0x40u + 2u);
            if (on) *fl |= 4u; else *fl &= (u8)~4u;
        }
    }
}
/* fake bone matchers made by a script (MKA 0x1000179): Armageddon lets go of a prop when it is thrown as a
 * projectile (Meat's head), Deception's projectile code doesn't */
static struct { u32 m, id, prop; } g_mk_held[2][4];
static void mk_fake_note(int p, u32 m)
{
    if (p < 0 || p > 1 || !m) return;
    int k = 0;
    for (int i = 0; i < 4; i++) if (!g_mk_held[p][i].m || CYU(g_mk_held[p][i].m + 4u) != g_mk_held[p][i].id) { k = i; break; } else k = (i + 1) & 3;
    g_mk_held[p][k].m = m; g_mk_held[p][k].id = CYU(m + 4u); g_mk_held[p][k].prop = CYU(m + 0x10u);
}
static void mk_fake_release(int p, u32 obj)
{
    if (p < 0 || p > 1 || !obj) return;
    for (int i = 0; i < 4; i++) if (g_mk_held[p][i].m && g_mk_held[p][i].prop == obj) {
        if (rs_dbg_special()) printf("[mka] P%d lets go of %x (matcher %x)\n", p + 1, obj, g_mk_held[p][i].m);
        /* the matcher's process owns the prop (0x079A70 links it into process +0x3C), so ending the matcher would
           destroy the head; take it off that list first */
        u32 m = g_mk_held[p][i].m;
        if (CYU(m + 4u) == g_mk_held[p][i].id && CYU(m + 0x10u) == obj) {
            u32 pr = CYU(m + 8u);
            for (u32 n = pr ? CYU(pr + 0x3Cu) : 0u, k = 0; n && k < 64u; n = CYU(n + 4u), k++)
                if (CYU(n) == obj) { CYU(n) = 0; CYU(n + 0x10u) = 0; }
            rs_matcher_end(&g_mk_held[p][i].m, g_mk_held[p][i].id);
        }
        g_mk_held[p][i].m = 0;
    }
}
static u32 mk_gun(int p, int load)
{
    static u32 none[2] = { 0, 0 };
    static const float off[3] = { -0.1f, -0.01f, 0.0f };          /* stryker_machine_gun_hand_desc: bone 0x19, grip */
    static const float half[3] = { 0.0f, 0.0f, 3.1415927f }, hq[4] = { 0.0f, 0.0f, 1.0f, 0.0f }, zero[3] = { 0, 0, 0 };
    if (p < 0 || p > 1) return 0;
    __typeof__(&g_mk_gun[0]) g = &g_mk_gun[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!load) return rs_obj_ok(g->obj, g->id) && g->skel == skel ? g->obj : 0u;
    if (!skel) return 0;
    rs_matcher_end(&g->m, g->mid);
    if (rs_obj_ok(g->obj, g->id)) ((void (*)(u32))0x00132980u)(g->obj);
    g->obj = 0;
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("WEAPON2", p, 0x600Eu, 0u);
    if (!obj) { printf("[mka] no WEAPON2 model in player %d's pack\n", p + 1); return 0; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((u32 (*)(u32, u32 *))0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return 0; }
    int mir = (CYU(skel + 8u) >> 17) & 1u;                    /* as rs_jx_gun: mirrored, the bone points the other way */
    rs_hat_turn(obj, mir ? half : zero);
    if (mir && rs_bone(obj, 0u)) { memcpy((void *)(rs_bone(obj, 0u) + 0xD0u), hq, 16); memcpy((void *)(rs_bone(obj, 0u) + 0xE0u), hq, 16); }
    g->m = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(skel, 0x19u, obj, 0u, 0.0f);
    g->mid = g->m ? CYU(g->m + 4u) : 0u;
    if (g->m) { CYU(g->m + 8u) |= mir ? 10u : 2u; memcpy((void *)(g->m + 0x1Cu), off, 12); }
    g->obj = obj; g->id = CYU(obj + 4u); g->skel = skel; g->sid = CYU(skel + 4u);
    if (rs_dbg_special()) printf("[mka] P%d gun %x matcher %x\n", p + 1, obj, g->m);
    return obj;
}
static void ma_op(u32 op, u32 *a);
static void mp_spear_grab(u32 f);                  /* modprops.inc.c */
static void rs_mka(u32 *a)
{
    u32 op = a[0], me = CYU(0x005FE9DCu);
    if (op >= 0x200u && op < 0x300u) { ma_op(op, a + 1); return; }
    int p = rs_cur_player_any();
    a++;
    switch (op) {
    case 0x100: mk_alpha(a[0], a[1]); break;                                                /* 0x0969C0 */
    case 0x101: MK_RET = a[0] ? 1u << (CYU(a[0] + 4u) & 31u) : 0u; break;                   /* 0x1E0110 */
    case 0x102: MK_RET = a[0] == 0u ? CYU(0x0062101Cu) : a[0] == 1u ? CYU(0x00621088u) : 0u; break;    /* pdata of player n */
    case 0x103: { u32 d = CYU(0x005FF3D8u), w = d ? CYU(d + 8u) : 0u;                        /* the projectile's victim */
                  MK_RET = !w ? 0u : w == CYU(0x0062101Cu) ? CYU(0x00621088u) : CYU(0x0062101Cu); break; }
    case 0x104: MK_RET = CYU(0x00620F54u); break;                                           /* ground height */
    case 0x105: MK_RET = (u32)(i32)MKF(a[0]); break;                                        /* float -> int */
    case 0x106: {                                                                           /* 0x09D0C0: effect at a point */
        u32 d = a[0];
        if (!d || !((u32 (*)(u32))0x00164740u)(d)) break;
        ((void (*)(u32, u32, u32, u32, u32))0x00168940u)(d, 0x202u, a[1], a[2], a[3]);
        ((void (*)(u32))0x00166D90u)(d);
        ((void (*)(u32))0x00166B80u)(d);
        break; }
    case 0x107:
        if (a[0] && a[1]) { CYU(a[1]) = a[0]; CYU(a[1] + 4u) = CYU(a[0] + 4u); }             /* insert_item_obj, also for "none" */
        else if (a[1]) { CYU(a[1]) = 0u; CYU(a[1] + 4u) = 0u; }
        break;
    case 0x108: MK_RET = a[0] && CYU(a[0]) && CYU(CYU(a[0]) + 4u) == CYU(a[0] + 4u) ? CYU(a[0]) : 0u; break;
    case 0x109: if (a[0]) { CYU(a[0]) = 0u; CYU(a[0] + 4u) = 0u; } break;
    case 0x10A: MK_RET = mk_check(a); break;
    case 0x10B: mk_check_ticks(a); break;
    case 0x10C: mk_ray(a); break;
    case 0x10D: { float d[3], h[3]; mk_dir(d, CYF(me + 0xD4u)); mk_dir(h, CYF(CYU(0x005FE9D8u) + 0xD4u));
                  MK_RET = d[0] * h[0] + d[2] * h[2] < 0.0f; break; }
    case 0x10E: case 0x10F: {                                                               /* hide / show a bone */
        u32 b = a[0] && a[1] < CYU(a[0] + 0x4Cu) ? CYU(CYU(a[0] + 0x48u) + 4u * a[1]) : 0u;
        if (b) { if (op == 0x10Eu) CYU(b + 0x54u) |= 0x100u; else CYU(b + 0x54u) &= ~0x100u; }
        break; }
    case 0x110: MK_RET = a[0] && CYU(a[0] + 8u) && rs_obj_ok(CYU(a[0] + 8u), CYU(a[0] + 0xCu)) ? CYU(a[0] + 8u) : 0u; break;    /* a bone matcher's object */
    case 0x111: {                                                                           /* the projectile whose script runs */
        u32 d = CYU(0x005FF3D8u), w = d ? CYU(d + 8u) : 0u, f;
        int i = w && w == CYU(0x00621088u);
        f = (u32)g_mk_fake[i];
        memset(g_mk_fake[i], 0, sizeof g_mk_fake[i]);
        if (d) memcpy((void *)(f + 0xA0u), (void *)(d + 0x14u), 12);
        MK_RET = d ? f : 0u;
        break; }
    case 0x112: if (p >= 0) { g_mk_item[p][0] = a[1]; g_mk_item[p][1] = a[1] ? CYU(a[1] + 4u) : 0u; } break;
    case 0x113: if (p >= 0) { rs_matcher_end(&g_mk_item[p][0], g_mk_item[p][1]); } break;            /* (it is a bone matcher) */
    case 0x114: MK_RET = p >= 0 && g_mk_item[p][0] && rs_obj_ok(g_mk_item[p][0], g_mk_item[p][1]) ? g_mk_item[p][0] : 0u; break;
    case 0x116: {                                                                           /* 0x054CF0: load a model and put it into the world */
        u32 o = p >= 0 ? ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)(mk_str(2), p, a[1], a[2]) : 0u;
        if (o) {
            static u32 none[2] = { 0, 0 };
            ((void (*)(u32))0x00130A10u)(o);
            CYU(o + 0x2Cu) = CYU(me + 0x2Cu);
            ((u32 (*)(u32, u32 *))0x000F9820u)(o, none);                                  /* a skinned model needs its bones; does nothing for others */
        }
        MK_RET = o;
        break; }
    case 0x119: mk_beside_him(MKF(a[0]), MKF(a[1])); break;
    case 0x11A: if (p >= 0) {                                                               /* 0x1D3E40: shrink, wait, grow */
        MkScale *s = &g_mk_sc[p];
        memset(s, 0, sizeof *s);
        s->obj = me; s->oid = CYU(me + 4u); s->s = 1.0f; s->step = MKF(a[1]); s->hold = MKF(a[2]); s->wait = MKF(a[3]); }
        break;
    case 0x11B: if (p >= 0 && g_mk_sc[p].obj) { float *q = (float *)(g_mk_sc[p].obj + 0xF0u); if (rs_obj_ok(g_mk_sc[p].obj, g_mk_sc[p].oid)) q[0] = q[1] = q[2] = 1.0f; g_mk_sc[p].obj = 0; } break;
    case 0x11C: { float *x = (float *)a[0], *y = (float *)a[1], d[3] = { y[0] - x[0], y[1] - x[1], y[2] - x[2] }, l = rs_sqrtf(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
                  CYF(CYU(0x005FF630u) + 0x2Cu) = l; break; }
    case 0x11D: { float *x = (float *)a[0], l = rs_sqrtf(x[0] * x[0] + x[2] * x[2]); if (l > 0.0f) { x[0] /= l; x[2] /= l; } CYF(CYU(0x005FF630u) + 0x2Cu) = l; break; }
    case 0x11E: {                                                                           /* 0x0B4030: Noob's black hole opens (projectile script) */
        int i = a[0] == CYU(0x00621088u);
        MkHole *h = &g_mk_hole[i];
        h->on = 1; h->fx[0] = a[1]; h->fx[1] = a[2]; h->t = MKF(a[3]); h->r = MKF(a[4]); h->x = MKF(a[5]); h->z = MKF(a[6]);
        if (rs_dbg_special()) printf("[hole] player %d at %.2f %.2f, %.0f ticks, radius %.2f, effects %x %x\n", i + 1, h->x, h->z, h->t, h->r, h->fx[0], h->fx[1]);
        break; }
    case 0x11F: if (p >= 0) {                                                               /* its watcher, a script process of Noob's */
        MkHole *h = &g_mk_hole[p];
        for (int i = 0; i < 90 && !h->on; i++) rs_yield(1.0f);
        if (rs_dbg_special()) printf("[hole] watcher of player %d: open %u, he is at %.2f %.2f\n", p + 1, h->on, CYF(CYU(0x005FE9D8u) + 0xA0u), CYF(CYU(0x005FE9D8u) + 0xA8u));
        while (h->on && h->t > 0.0f) {
            float *q = (float *)(CYU(0x005FE9D8u) + 0xA0u), x = q[0] - h->x, z = q[2] - h->z;
            if (rs_sqrtf(x * x + z * z) < h->r + 0.2f && q[1] < CYF(0x00620F54u) + 1.6f && !((CYU(CYU(0x005FE9E0u) + 0x1Cu) >> 6) & 1u)) {
                if (rs_dbg_special()) printf("[hole] caught him\n");
                ((void (*)(u32, u32, u32))0x0019E8D0u)(a[0], 0x3DCCCCCDu, 5u);
                h->on = 0;
                return;
            }
            h->t -= rs_dt();
            rs_yield(1.0f);
        }
        if (h->on) for (int i = 0; i < 2; i++) if (h->fx[i]) ((void (*)(u32))0x00166CE0u)(h->fx[i]);
        h->on = 0; }
        break;
    case 0x120: if (p >= 0) {                                                               /* 0x0B1890: the smoke that stays behind */
        float *m = (float *)(me + 0xA0u), x = m[0], z = m[2];
        for (float t = MKF(a[1]); t > 0.0f; t -= rs_dt()) {
            float *q = (float *)(CYU(0x005FE9D8u) + 0xA0u), dx = q[0] - x, dz = q[2] - z;
            if (rs_sqrtf(dx * dx + dz * dz) < 0.45f && q[1] < CYF(0x00620F54u) + 1.6f) { ((void (*)(u32, u32, u32))0x0019E8D0u)(a[0], 0u, 0u); break; }
            rs_yield(1.0f);
        } }
        break;
    case 0x121: mk_move(1, (int)a[0], MKF(a[1]), 0); break;
    case 0x122: mk_move(2, 0, 0.0f, (float *)a[0]); break;
    case 0x125: mk_tazer(p, a); break;
    case 0x124: MK_RET = a[0] ? CYU(a[0] + 0x214u) : 0u; break;                              /* a player's state */
    case 0x123: mk_move(3, 0, 0.0f, (float *)a[0]); break;
    case 0x126: if (p >= 0 && a[2]) { mk_lasso(p, a[2]); g_mk_las[p].st = 1; } break;         /* 0x1E7630: player, -, hook */
    case 0x127: if (p >= 0 && a[2]) {                                                       /* 0x1E7450: into the floor behind him */
        float *v = (float *)a[1]; RsHook *h = mk_lasso(p, a[2]);
        float n = v[1] < -0.01f ? (h->from[1] - CYF(0x00620F54u)) / -v[1] : 8.0f;
        for (int i = 0; i < 3; i++) h->to[i] = h->from[i] + v[i] * n;
        h->dur = n > 1.0f ? n : 1.0f; g_mk_las[p].st = 0;
        break; }
        break;
    case 0x128: if (p >= 0) { g_mk_las[p].st = 0; rs_hook_reel(p, 0); rs_hook_reel(p, 1); } break;
    case 0x129: if (a[1]) mk_dir((float *)a[0], rs_klap_rnd(3.14159f)); else mk_dir((float *)a[0], CYF(me + 0xD4u)); break;
    case 0x12A: { float *v = (float *)a[0]; v[1] = CYF(0x00620F54u); } break;                /* (landing dust: its point only) */
    case 0x12B: MK_RET = p >= 0 ? mk_lasso_wait(p, a[0]) : 0u; break;
    case 0x132: case 0x133: {                                                               /* 0x1D47E0 Noob, Reiko / 0x1D47B0 Rain */
        u32 him = CYU(0x005FE9D8u);                                                         /* teleport: to the other side of the opponent */
        if (me && him) {
            float *m = (float *)(me + 0xA0u), *q = (float *)(him + 0xA0u), dx = m[0] - q[0], dz = m[2] - q[2], l = rs_sqrtf(dx * dx + dz * dz);
            float d = op == 0x132 ? 0.6f : 0.8f;
            if (l < 0.01f) { dx = 1.0f; dz = 0.0f; l = 1.0f; }
            m[0] = q[0] - dx / l * d; m[2] = q[2] - dz / l * d;
            m[1] = CYF(0x00620F54u) - 1.0f;                                              /* comes up out of the floor */
            ((void (*)(void *))0x000982C0u)(q);
            ((void (*)(void))0x00073E30u)();
            ((void (*)(u32))0x00029140u)(CYU(0x005FE9E0u));
        } }
        break;
    case 0x12C: if (p >= 0) mk_bomb(p, a); break;
    case 0x12D: if (p >= 0) { RsSaw w = { "WEAPON2", 4u, a[0], a[1], a[2] }; rs_cy_saw(p, &w); } break;    /* 0x0A7FE0 */
    case 0x12E: MK_RET = me ? ((u32 (*)(u32, u32, u32))0x0015D580u)(me, a[0], 0u) : 0u; break;    /* 0x055F40: cut the limb off (or the one that is) */
    case 0x12F: ((void (*)(u32))0x001BE800u)(a[0] == CYU(0x00621088u)); break;                /* 0x1B8720: and all back on */
    case 0x130: rs_cy_victim_loop(a[0]); break;
    /* Shinnok's big hand: a prop that plays animations of its own. Its handle is the object itself */
    case 0x134: if (a[0]) CYU(a[0] + 0x2Cu) = me ? CYU(me + 0x2Cu) : a[1]; break;             /* 0x1BF900: a projectile's lights = the player's */
    case 0x135: MK_RET = mk_prop_anim(a); break;                                             /* 0x054D90 */
    case 0x136: MK_RET = a[0]; break;                                                        /* 0x054F10 */
    case 0x137: { MkProp *q = mk_prop(a[0]); if (q && q->ctl) CYF(q->ctl + 0x44u) = 0.0f; break; }    /* 0x054E90: hold still */
    case 0x138: { u32 m = a[0]; if (m) rs_matcher_end(&m, CYU(m + 4u)); break; }             /* 0x0553E0: let go */
    case 0x139: if (a[0] && me) {                                                            /* 0x1D2F90: under the opponent */
        const float *x = (const float *)(me + 0xA0u), *y = (const float *)(CYU(0x005FE9D8u) + 0xA0u);
        float dx = x[0] - y[0], dz = x[2] - y[2], l = rs_sqrtf(dx * dx + dz * dz), k = l > 0.01f ? MKF(a[1]) / l : 0.0f;
        CYU(a[0] + 8u) |= 0x13u;
        CYF(a[0] + 0xA0u) = y[0] + dx * k; CYF(a[0] + 0xA4u) = CYF(0x00620F54u) - 1.9f; CYF(a[0] + 0xA8u) = y[2] + dz * k;
        CYF(a[0] + 0xD4u) = CYF(me + 0xD4u) + 3.14159274f;
        }
        break;
    case 0x142: mp_spear_grab(CYU(0x005FE9E0u)); break;                                      /* 0x300006F: spear into the hand (grab) */
    case 0x13F: if (a[0] && a[2]) rs_bone_point(a[0], a[1], 0.0f, 0.0f, 0.0f, (float *)a[2]); break;    /* 0x3000237 get_bone_world_pos */
    case 0x140: case 0x141: if (a[0]) {                                                    /* 0x100015D / E hide / unhide_sobj: */
        u32 blk[2] = { 1u, a[0] }, sv = CYU(0x005FF46Cu);                                    /* Armageddon's sub-object lookup can */
        CYU(0x005FF46Cu) = (u32)blk;                                                         /* find none in our model (Ashrah's muzzle) */
        ((void (*)(void))CYU(0x003F9CF0u + 4u * (op == 0x140 ? 1378u : 1379u)))();
        CYU(0x005FF46Cu) = sv; }
        break;
    case 0x13A: if (a[0]) {                                                                 /* 0x06A6F0: cloth bones follow the animation (0) or the cloth (1); Meat's eye stalk */
        u32 n = CYU(a[0] + 0x4Cu), bs = CYU(a[0] + 0x48u);
        for (u32 i = 0; bs && i < n && i < 256u; i++) {
            u32 b = CYU(bs + 4u * i);
            if (!b || !(CYU(b + 0x54u) & 4u)) continue;
            if (a[1]) CYU(b + 0x54u) |= 0x20u; else CYU(b + 0x54u) &= ~0x20u;
        } }
        break;
    case 0x13D: mk_fake_note(p, MK_RET); break;                                              /* after 0x079A70: remember the matcher */
    case 0x13E: mk_fake_release(p, MK_RET); break;                                           /* after 0x176D50: the thrown prop is let go */
    case 0x13B: mk_gun(p, 1); break;                                                         /* 0x219E20: load WEAPON2 into the hand */
    case 0x13C: { u32 g = mk_gun(p, 0);                                                     /* 0x1DF900: that object; a[0] 0 hide, 1 show */
        if (g && a[0] < 2u) mk_gun_show(g, a[0]);
        MK_RET = a[0] < 2u ? 0u : g; break; }                                                /* 0 = the script then skips MKA's own hide */
    case 0x131: mk_start(p, a[0]); break;                                                    /* own script on a process of the player's */
    default: printf("[mka] unknown call %x\n", op);
    }
}
