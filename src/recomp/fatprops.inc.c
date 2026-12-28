/* fatprops.inc.c - props, gore models, the fighter's weapon and thrown props in custom fatalities
 * (native 52 op 0xF5 sub-ops 13..27, written by tools/editor/custom_fatality.py; study: docs/FATALITY_PROPS.md).
 * #included at the end of roster.inc.c (needs plugins.inc.c's mkd_load_prop / mkd_attach).
 *
 * who = 0 performer, 1 victim; bone = bone slot of that fighter; f = float args.
 *  13 k who bone fx fy fz   gameart gore model k (0..9 = 0x20007..0x20010: DRUMSTICK HEART2 KIDNEY LIVER MEAT_LARGE
 *                           MEAT_MEDIUM MEAT_SMALL RIBCAGE2 STOMACH TSTAR) held on the bone (offset in bone space):
 *                           FUN_0015F770 = native 1461
 *  14 k                     it is gone (FUN_0015F980 = native 1462)
 *  15 k fup fout            the held one is thrown: up / away from the performer (m per tick), gravity, 2 bounces, a
 *                           blood splat where it stops (the pool updater FUN_0015EFA0's free mode)
 *  16 k bone                the held one sticks into the victim's bone where it is now
 *  17 which                 weapon out (FUN_00078610 = native 1441: weapon style + shown; which 0 right 1 left)
 *  18 which hidden          weapon hidden / shown (FUN_00078910 = native 1442)
 *  19 which bone            weapon sticks into the victim's bone where it is now (weapon matcher retargeted,
 *                           FUN_00078A30 = native 1443, offset in that bone's space)
 *  20 n who bone fx fy fz fax fay faz   own prop EDPROP<n> (sh_ model added by the editor) held on the bone
 *  21 n                     it is gone
 *  22 n fspeed bone         it flies at the victim's bone (speed m per tick) and sticks there
 *  23 n bone                it sticks into the victim's bone where it is now
 *  24 n                     it falls (gravity, rests on the floor)
 *  25 n slot flags fspeed fscale   own prop EDPROP<n> with joints (tools/editor/prop_rig.py) plays the fatality
 *                           section's record in `slot` (anim id 0x1B3 + slot) with the engine's prop animation
 *                           path (0x40410, as n115 / Mileena's veil): flags 1 = held (stays on its matcher / where
 *                           it sticks, only its joints move), else free: placed in the performer's frame (his
 *                           object's turn and mirroring; origin = his pelvis minus his own clip's root offset at
 *                           this frame, so it lines up however far his root motion has taken him), scale fscale;
 *                           flags 2 = loop (else it holds its last frame); 4 / 8 = origin at the opponent's / the
 *                           performer's feet (floor point, his axes) instead, own size (a prop from its own file).
 *                           Loads the prop if it isn't out yet.
 *  26 limb slot flags fspeed   the victim's limb (game limb number, as n1416) comes off as its own object and plays
 *                           the record in `slot` (FUN_0015C470's steps, as n112: Kabal's cut in two); flags 2 = loop
 * Everything made here is removed when no fatality runs any more (next round / match). MKD_DBG_SPECIAL=1 logs it. */

#define FP_POOL 0x005FE9E8u
static struct FpPool { int slot; u32 grp; } g_fp_pool[10];
static struct FpProp { u32 obj, oid, m, mid, vic, vid, bone; int state, t, n; float vel[3]; u32 ctl, cid, cfl, rec; float org[3]; } g_fp_prop[8];
static struct FpLimb { u32 obj, oid, ctl, cid, cfl; } g_fp_limb[4];
static u32 g_fp_ident[257], g_fp_flip[2];
static int g_fp_any;

/* a world point in a bone's space: solves the bone's world axes (taken through rs_bone_point, so mirroring and
 * scale are included) */
static int fp_local(u32 skel, u32 bone, const float *w, float *l)
{
    float o[3], ax[3][3];
    rs_bone_point(skel, bone, 0, 0, 0, o);
    for (int i = 0; i < 3; i++) {
        float p[3];
        rs_bone_point(skel, bone, i == 0, i == 1, i == 2, p);
        for (int k = 0; k < 3; k++) ax[i][k] = p[k] - o[k];
    }
    float d[3] = { w[0] - o[0], w[1] - o[1], w[2] - o[2] };
    /* columns ax[0..2]: solve A l = d (Cramer) */
    float det = ax[0][0] * (ax[1][1] * ax[2][2] - ax[2][1] * ax[1][2]) - ax[1][0] * (ax[0][1] * ax[2][2] - ax[2][1] * ax[0][2])
              + ax[2][0] * (ax[0][1] * ax[1][2] - ax[1][1] * ax[0][2]);
    if (det > -1e-9f && det < 1e-9f) return 0;
    for (int c = 0; c < 3; c++) {
        float m[3][3];
        for (int i = 0; i < 3; i++) for (int k = 0; k < 3; k++) m[i][k] = (i == c) ? d[k] : ax[i][k];
        l[c] = (m[0][0] * (m[1][1] * m[2][2] - m[2][1] * m[1][2]) - m[1][0] * (m[0][1] * m[2][2] - m[2][1] * m[0][2])
              + m[2][0] * (m[0][1] * m[1][2] - m[1][1] * m[0][2])) / det;
    }
    return 1;
}

static u32 *fp_pool_rec(int k, u32 **mat)
{
    u32 pool = CYU(FP_POOL);
    if (!pool || k < 0 || k > 9 || g_fp_pool[k].slot < 0) return 0;
    u32 grp = CYU(pool + 8u + 4u * (u32)k);
    if (!grp || (u32)g_fp_pool[k].slot >= CYU(grp + 0x10u)) return 0;
    if (mat) *mat = (u32 *)(CYU(grp + 8u) + 0x40u * (u32)g_fp_pool[k].slot);
    return (u32 *)(CYU(grp + 0x18u) + 0x44u * (u32)g_fp_pool[k].slot);
}

static void fp_prop_free_matcher(struct FpProp *o)
{
    /* the matcher's process owns the prop (0x079A70 links it into process +0x3C): unlink it first, then end the
     * matcher (as mka.inc.c mk_fake_release) */
    if (!o->m || CYU(o->m + 4u) != o->mid) { o->m = 0; return; }
    u32 pr = CYU(o->m + 8u);
    for (u32 n = pr ? CYU(pr + 0x3Cu) : 0u, k = 0; n && k < 64u; n = CYU(n + 4u), k++)
        if (CYU(n) == o->obj) { CYU(n) = 0; CYU(n + 0x10u) = 0; }
    rs_matcher_end(&o->m, o->mid);
    o->m = 0;
}

static void fp_prop_stick(struct FpProp *o, u32 v, u32 bone)
{
    typedef u32 (*fake_t)(u32, u32, u32, float *, float *, float *, u32, float);
    float w[3] = { CYF(o->obj + 0xA0u), CYF(o->obj + 0xA4u), CYF(o->obj + 0xA8u) }, l[3];
    if (!rs_bone(v, bone) || !fp_local(v, bone, w, l)) return;
    fp_prop_free_matcher(o);
    o->m = ((fake_t)0x00079A70u)(o->obj, v, bone, 0, 0, l, 1u, 0.0f);
    o->mid = o->m ? CYU(o->m + 4u) : 0u;
    o->state = 1;
}

/* end an animation controller made by 0x40410 / 0xFA610 before its object goes: weight 0 makes the anim process
 * (0xFF680) switch itself off on its next step instead of evaluating a freed object */
static void fp_ctl_end(u32 *ctl, u32 cid)
{
    if (*ctl && CYU(*ctl + 4u) == cid) { CYF(*ctl + 0xB4u) = 0.0f; CYF(*ctl + 0xB8u) = 0.0f; }
    *ctl = 0;
}
static void fp_prop_kill(struct FpProp *o)
{
    fp_ctl_end(&o->ctl, o->cid);
    if (rs_obj_ok(o->obj, o->oid)) { fp_prop_free_matcher(o); ((void (*)(u32))0x00132980u)(o->obj); }
    memset(o, 0, sizeof *o);
}
/* root key (type-1 track on anim bone 0, mm, one key per frame) of a record at a frame, in metres */
static int fp_root_key(u32 rec, float frame, float *out)
{
    if (!rs_is_anim(rec)) return 0;
    u32 n = CYU(rec + 0x1Cu);
    for (u32 i = 0; i < n && i < 400u; i++) {
        u32 t = rec + 0x3Cu + 12u * i;
        if (CYU(t) != 1u || CYU(t + 4u) != 0u) continue;
        u32 o = CYU(t + 8u), e = CYU(t + 20u), cnt = (e - o) / 8u;
        if (!cnt) return 0;
        u32 k = frame <= 0.0f ? 0u : (u32)frame;
        if (k >= cnt) k = cnt - 1u;
        const short *v = (const short *)(rec + o + 8u * k + 2u);
        out[0] = v[0] / 1000.0f; out[1] = v[1] / 1000.0f; out[2] = v[2] / 1000.0f;
        return 1;
    }
    return 0;
}
/* an object's scale: +0xF0 only counts while flag 0x40 is set (rs_scale) */
static float fp_obj_scale(u32 obj)
{
    float s = CYF(obj + 0xF0u);
    return (CYU(obj + 8u) & 0x40u) && s > 0.001f && s < 1000.0f ? s : 1.0f;
}
/* object space of a fighter-like object (turn + mirroring) -> world offset */
static void fp_obj_dir(u32 obj, const float *l, float *w)
{
    float yaw = CYF(obj + 0xD4u), c = rs_cosf(yaw), sn = rs_sinf(yaw);
    float x = (CYU(obj + 8u) & 0x20000u) ? -l[0] : l[0];
    w[0] = x * c + l[2] * sn; w[1] = l[1]; w[2] = -x * sn + l[2] * c;
}
/* the fatality's frame in the world: the performer's pelvis now minus his clip's root offset now */
static int fp_fat_origin(u32 me, float *org)
{
    u32 mc = CYU(0x0046BC60u), prec = mc ? CYU(mc + 0x2Cu) : 0u;
    float pk[3], pw[3], d[3];
    if (!me || !fp_root_key(prec, mc ? CYF(mc + 0x38u) : 0.0f, pk)) {
        org[0] = CYF(me + 0xA0u); org[1] = CYF(0x00620F54u); org[2] = CYF(me + 0xA8u);
        return 0;
    }
    rs_bone_pos(me, 0u, pw);
    fp_obj_dir(me, pk, d);
    for (int i = 0; i < 3; i++) org[i] = pw[i] - d[i];
    return 1;
}
static u32 fp_flip_table(u32 obj)
{
    u32 nb = CYU(obj + 0x4Cu);
    if (nb > 256u) nb = 256u;
    for (u32 i = 0; i < 256u; i++) g_fp_ident[i] = i;
    g_fp_flip[0] = nb; g_fp_flip[1] = (u32)(uintptr_t)g_fp_ident;
    return (u32)(uintptr_t)g_fp_flip;
}
/* severed limb with its own animation (FUN_0015C470's steps; rs_kh_upper for any limb) */
static u32 fp_limb_ctl(u32 v, u32 vf, u32 limb, u32 rec, float rate, u32 *obj)
{
    typedef u32 (*new_t)(u32, u32, u32 *, u32);
    u32 c = 0, pr = ((new_t)0x000FA610u)(0x9012u, 0x000FF680u, &c, 0u);
    *obj = 0;
    if (!pr || !c) return 0;
    u32 l = ((u32 (*)(u32, u32, u32, u32))0x00130EE0u)(v, limb, 0u, 1u);
    if (!l || !CYU(CYU(l + 0x48u) + 4u * CYU(l + 0x50u))) {                 /* nothing was cut off */
        if (rs_dbg_special()) printf("[fprop] limb %u: nothing to cut off\n", limb);
        if (CYU(pr + 4u)) ((void (*)(u32))CYU(CYU(pr) + 0x10u))(pr);
        return 0;
    }
    CYU(l + 8u) |= 0x100u;
    ((void (*)(u32))0x00130AB0u)(l);
    CYU(l + 0x2Cu) = CYU(v + 0x2Cu);
    CYU(c + 0x10u) = l; CYU(c + 0x14u) = CYU(l + 4u);
    CYU(vf + 0x124u + limb * 8u) = l; CYU(vf + 0x128u + limb * 8u) = CYU(l + 4u);
    CYU(l + 0x6Cu) = CYU(v + 0x6Cu); CYU(l + 0x70u) = CYU(v + 0x70u);
    CYU(l + 8u) &= ~0x20000000u;
    ((void (*)(u32, u32, float))0x000FB160u)(c, 0u, 1.0f);
    ((void (*)(u32, u32, u32))0x000FA7C0u)(c, rec, 3u);
    CYF(c + 0x44u) = rate;
    *obj = l;
    return c;
}

static void rs_fprop(int p, u32 *a)
{
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vf = pl ? CYU(pl + 0x58u) : 0u;
    /* the weapon natives take the performer's player block (fatality block 0x46BC50 +0x14, as the stock
     * fatalities' FF07(.., 0x14, ..) loads), not the fighter record *0x5FE9E0 */
    u32 op = a[1], rec = CYU(0x0046BC64u);
    g_fp_any = 1;
    if (op >= 13u && op <= 16u) {
        int k = (int)a[2];
        if (k < 0 || k > 9) return;
        u32 id = 0x20007u + (u32)k;
        if (op == 13u) {
            u32 obj = a[3] ? v : me;
            float off[3] = { CYF(a + 5), CYF(a + 6), CYF(a + 7) };
            g_fp_pool[k].slot = ((int (*)(u32, u32, u32, float *, float *))0x0015F770u)(obj, a[4], id, off, 0);
            if (rs_dbg_special()) printf("[fprop] gore model %u on %s bone %u -> slot %d\n", k, a[3] ? "victim" : "performer", a[4], g_fp_pool[k].slot);
            return;
        }
        u32 *mat = 0, *r = fp_pool_rec(k, &mat);
        if (!r) { if (rs_dbg_special()) printf("[fprop] gore model %u: not held\n", k); return; }
        if (op == 14u) { ((void (*)(u32, int))0x0015F980u)(id, g_fp_pool[k].slot); g_fp_pool[k].slot = -1; return; }
        if (op == 15u) {
            float dx = CYF(v + 0xA0u) - CYF(me + 0xA0u), dz = CYF(v + 0xA8u) - CYF(me + 0xA8u), d = rs_sqrtf(dx * dx + dz * dz);
            if (d < 0.01f) { float yaw = CYF(me + 0xD4u); dx = rs_sinf(yaw); dz = rs_cosf(yaw); d = 1.0f; }
            r[0] = (r[0] & ~0x13u) | 8u;               /* free: velocity, keeps its current turn */
            CYF(&r[7]) = dx / d * CYF(a + 4); CYF(&r[8]) = CYF(a + 3); CYF(&r[9]) = dz / d * CYF(a + 4);
            CYF(&r[10]) = -0.004f; r[11] = 2u; CYF(&r[12]) = 0.3f; r[0x10] = vf;
            if (rs_dbg_special()) printf("[fprop] gore model %u thrown\n", k);
            return;
        }
        /* 16: into the victim's bone where it is now (the slot's world matrix position = mat[12..14]) */
        float w[3] = { CYF(&mat[12]), CYF(&mat[13]), CYF(&mat[14]) }, l[3];
        if (!rs_bone(v, a[3]) || !fp_local(v, a[3], w, l)) return;
        r[0] = (r[0] & ~0x7u) | 0x18u;
        r[0xd] = v; r[0xe] = CYU(v + 4u); r[0xf] = a[3];
        CYF(&r[7]) = l[0]; CYF(&r[8]) = l[1]; CYF(&r[9]) = l[2];
        CYU(rs_bone(v, a[3]) + 0x54u) |= 8u;
        if (rs_dbg_special()) printf("[fprop] gore model %u stuck in victim bone %u at %.3f %.3f %.3f\n", k, a[3], l[0], l[1], l[2]);
        return;
    }
    if (op >= 17u && op <= 19u) {
        u32 which = a[2] ? 1u : 0u;
        if (!rec) return;
        if (op == 17u) {
            u32 w = ((u32 (*)(u32, u32))0x00078610u)(rec, which);
            if (rs_dbg_special()) {
                printf("[fprop] weapon %u out -> %x (record %x, P1 %x P2 %x, slot %u)\n", which, w, rec, CYU(0x0062101Cu), CYU(0x00621088u), CYU(rec + 0x2D8u));
                for (u32 i = 0; i < 3u; i++) { u32 st = CYU(rec + 0x2CCu + 4u * i);
                    if (st) printf("[fprop]   style %u: %x weapon r %x/%x l %x/%x\n", i, st, CYU(st + 0xCu), CYU(st + 0x10u), CYU(st + 0x24u), CYU(st + 0x28u)); }
            }
            return;
        }
        if (op == 18u) { ((void (*)(u32, u32, u32))0x00078910u)(rec, which, a[3] ? 1u : 0u); return; }
        u32 st = CYU(rec + 0x2DCu), wobj = st ? CYU(st + (which ? 0x24u : 0x0Cu)) : 0u;
        if (!wobj || CYU(wobj + 4u) != CYU(st + (which ? 0x28u : 0x10u))) { if (rs_dbg_special()) printf("[fprop] no weapon %u\n", which); return; }
        float w[3], l[3];
        rs_bone_pos(wobj, 0u, w);
        if (!rs_bone(v, a[3]) || !fp_local(v, a[3], w, l)) return;
        u32 m = ((u32 (*)(u32, u32, u32, u32, u32, float *, float *))0x00078A30u)(which, wobj, v, a[3], 0u, 0, l);
        if (rs_dbg_special()) printf("[fprop] weapon %u stuck in victim bone %u (matcher %x) at %.3f %.3f %.3f\n", which, a[3], m, l[0], l[1], l[2]);
        return;
    }
    if (op == 25u || op == 26u) {
        u32 slot = a[3], fl = a[4];
        float speed = CYF(a + 5);
        /* the performer's fatality-section records sit at his fighter record +0x374 + 4 * slot (Mileena's veil reads
         * slot 1 at +0x378); anim ids reach only slots 0..5 */
        u32 pf = CYU(0x0046BC64u), r = 0;
        if (!pf) pf = CYU(0x005FE9E0u);
        if (slot <= 12u && pf) r = CYU(pf + 0x374u + 4u * slot);
        if (!rs_is_anim(r) || speed <= 0.0f || speed > 10.0f) {
            printf("[fprop] sub-op %u: no animation in fatality slot %u\n", op, slot);
            return;
        }
        if (op == 26u) {
            u32 limb = a[2], l = 0;
            if (limb > 14u || !vf) return;
            struct FpLimb *q = &g_fp_limb[0];
            for (int k = 0; k < 4; k++) if (!rs_obj_ok(g_fp_limb[k].obj, g_fp_limb[k].oid)) { q = &g_fp_limb[k]; break; }
            u32 c = fp_limb_ctl(v, vf, limb, r, speed, &l);
            if (!c) return;
            q->obj = l; q->oid = CYU(l + 4u); q->ctl = c; q->cid = CYU(c + 4u); q->cfl = fl;
            if (rs_dbg_special()) printf("[fprop] limb %u plays slot %u (%u frames)%s\n", limb, slot, CYU(r + 0x18u), fl & 2u ? " looping" : "");
            return;
        }
        u32 n = a[2] & 7u;
        struct FpProp *o = &g_fp_prop[n];
        if (!rs_obj_ok(o->obj, o->oid)) {
            char name[16];
            if (fl & 1u) { if (rs_dbg_special()) printf("[fprop] prop %u: not out (a held clip needs it held first)\n", n); return; }
            memset(o, 0, sizeof *o);
            snprintf(name, sizeof name, "EDPROP%u", n);
            int pp = p;
            if (pp < 0) pp = CYU(0x0062101Cu) && CYU(CYU(0x0062101Cu) + 0x30u) == me ? 0 : 1;
            u32 obj = mkd_load_prop(pp, name);
            if (!obj) { printf("[fprop] no %s model in player %d's pack\n", name, pp + 1); return; }
            o->obj = obj; o->oid = CYU(obj + 4u); o->state = 1;
        }
        if (!rs_bone(o->obj, 0u)) { printf("[fprop] prop %u has no joints: it can't play a clip\n", n); return; }
        /* animated model: what 0x23CC0(..., 1) does for Mileena's veil (0x13D400 on every atomic: the mesh is drawn
         * from the joints the controller poses; without it the joints are never updated) */
        for (u32 c = 0; c < CYU(o->obj + 0x14u) && c < 8u; c++)
            if (CYU(o->obj + 0x18u + 4u * c))
                ((u32 (*)(u32, u32, u32))0x0020CCF0u)(CYU(o->obj + 0x18u + 4u * c), 0x0013D400u, 0u);
        ((void (*)(u32))0x00133E50u)(o->obj);    /* each atomic's mesh object (made only where missing) */
        fp_ctl_end(&o->ctl, o->cid);
        if (!(fl & 1u)) {                         /* free: in the performer's frame */
            float sc = CYF(a + 6), org[3];
            int ok = fp_fat_origin(me, org);
            if (fl & 12u) {                       /* 4 / 8: the prop file's origin at the opponent's / his own feet */
                u32 who = (fl & 4u) ? v : me;
                if (who) { org[0] = CYF(who + 0xA0u); org[1] = CYF(0x00620F54u); org[2] = CYF(who + 0xA8u); ok = 2; }
            }
            fp_prop_free_matcher(o);
            o->state = 1;
            static const u16 cp[] = { 0xB0, 0xB4, 0xB8, 0xD0, 0xD4, 0xD8, 0xE0, 0xE4, 0xE8, 0xF0, 0xF4, 0xF8 };
            for (u32 i = 0; i < sizeof cp / sizeof cp[0]; i++) CYU(o->obj + cp[i]) = CYU(me + cp[i]);   /* as 0x1336D0 */
            CYF(o->obj + 0xA0u) = org[0]; CYF(o->obj + 0xA4u) = org[1]; CYF(o->obj + 0xA8u) = org[2];
            CYU(o->obj + 8u) = ((CYU(me + 8u) & ~0x24u) | 9u) & ~0x300u;      /* his flags (mirroring), no floor contact */
            ((void (*)(u32, float, float, float))0x000403B0u)(o->obj, 0.0f, CYF(me + 0xD4u), 0.0f);   /* turn + matrix */
            CYU(o->obj + 8u) &= ~0x40u;
            if (!(sc > 0.01f && sc < 100.0f)) sc = 1.0f;
            if (!(fl & 12u)) sc *= fp_obj_scale(me);
            if (sc < 0.999f || sc > 1.001f) rs_scale(o->obj, sc);
            memcpy(o->org, org, 12);
            if (rs_dbg_special()) printf("[fprop] prop %u placed at %.3f %.3f %.3f (%s), yaw %.3f, mirror %u, scale %.3f\n", n,
                                         org[0], org[1], org[2], ok == 2 ? (fl & 4u ? "at the opponent" : "at his feet") :
                                         ok ? "from his pelvis" : "his object", CYF(me + 0xD4u),
                                         (CYU(me + 8u) >> 17) & 1u, sc);
        }
        CYU(o->obj + 0x6Cu) = CYU(me + 0x6Cu); CYU(o->obj + 0x70u) = CYU(me + 0x70u);
        typedef u32 (*play_t)(u32, u32, u32, u32, u32, float, u32);
        o->ctl = ((play_t)0x00040410u)(o->obj, r, 0u, fp_flip_table(o->obj), CYU(me + 0x6Cu), speed, 1u);
        o->cid = o->ctl ? CYU(o->ctl + 4u) : 0u;
        o->cfl = fl; o->rec = r;
        if (o->ctl) CYF(o->ctl + 0x64u) = 0.0f;   /* the root track places the root bone; the object stays */
        if (rs_dbg_special()) printf("[fprop] prop %u plays slot %u (%u frames, %s%s), controller %x\n", n, slot, CYU(r + 0x18u),
                                     fl & 1u ? "held" : "free", fl & 2u ? ", looping" : "", o->ctl);
        return;
    }
    if (op >= 20u && op <= 24u) {
        u32 n = a[2] & 7u;
        struct FpProp *o = &g_fp_prop[n];
        if (op == 20u) {
            char name[16];
            fp_prop_kill(o);
            snprintf(name, sizeof name, "EDPROP%u", n);
            int pp = p;
            if (pp < 0) pp = CYU(0x0062101Cu) && CYU(CYU(0x0062101Cu) + 0x30u) == me ? 0 : 1;
            u32 obj = mkd_load_prop(pp, name);
            if (!obj) { printf("[fprop] no %s model in player %d's pack\n", name, pp + 1); return; }
            float off[3] = { CYF(a + 5), CYF(a + 6), CYF(a + 7) }, ang[3] = { CYF(a + 8), CYF(a + 9), CYF(a + 10) };
            o->obj = obj; o->oid = CYU(obj + 4u);
            o->m = mkd_attach(obj, a[3] ? v : me, a[4], off, ang);
            o->mid = o->m ? CYU(o->m + 4u) : 0u;
            o->state = 1;
            if (rs_dbg_special()) printf("[fprop] %s on %s bone %u (matcher %x)\n", name, a[3] ? "victim" : "performer", a[4], o->m);
            return;
        }
        if (!rs_obj_ok(o->obj, o->oid)) { if (rs_dbg_special()) printf("[fprop] prop %u: not there\n", n); return; }
        if (op == 21u) { fp_prop_kill(o); return; }
        if (o->ctl && !(o->cfl & 1u)) fp_ctl_end(&o->ctl, o->cid);    /* a free clip would keep placing it */
        if (op == 23u) { fp_prop_stick(o, v, a[3]); return; }
        fp_prop_free_matcher(o);
        o->vic = v; o->vid = CYU(v + 4u); o->t = 0;
        if (op == 22u) {                          /* flies at the victim's bone, homing, then sticks */
            float sp = CYF(a + 3);
            o->bone = a[4]; o->state = 2; o->vel[0] = sp > 0.005f ? sp : 0.2f;
        } else {                                  /* falls */
            o->state = 3; o->vel[0] = o->vel[2] = 0.0f; o->vel[1] = 0.0f;
        }
        if (rs_dbg_special()) printf("[fprop] prop %u %s\n", n, op == 22u ? "flies" : "falls");
    }
}

static void rs_fatcam_dbg(void);
static void rs_fprop_tick(void)
{
    static u32 beat, idle;
    rs_fatcam_dbg();
    if (getenv("MKD_DBG_WEAPONS") && g_ps_frame_counter % 300u == 0u) {
        u32 rec = CYU(0x0062101Cu);
        for (u32 i = 0; rec && i < 3u; i++) { u32 st = CYU(rec + 0x2CCu + 4u * i);
            if (st) printf("[weapons] P1 slot %u (now %u) style %x: r %x l %x\n", i, CYU(rec + 0x2D8u), st, CYU(st + 0xCu), CYU(st + 0x24u)); }
    }
    if (!g_fp_any) return;
    u32 now = CYU(0x0061C3F8u);
    if (now == beat) return;                       /* paused */
    beat = now;
    if (!CYU(0x00620310u)) {                       /* no fatality: clear up after 60 ticks */
        if (++idle < 60u) return;
        for (int n = 0; n < 8; n++) fp_prop_kill(&g_fp_prop[n]);
        for (int k = 0; k < 4; k++) { fp_ctl_end(&g_fp_limb[k].ctl, g_fp_limb[k].cid); memset(&g_fp_limb[k], 0, sizeof g_fp_limb[k]); }
        for (int k = 0; k < 10; k++) if (g_fp_pool[k].slot >= 0 && fp_pool_rec(k, 0)) {
            ((void (*)(u32, int))0x0015F980u)(0x20007u + (u32)k, g_fp_pool[k].slot);
            g_fp_pool[k].slot = -1;
        }
        g_fp_any = 0; idle = 0;
        if (rs_dbg_special()) printf("[fprop] fatality over: props removed\n");
        return;
    }
    idle = 0;
    static float lastf[12];
    static u32 lastc[12];
    for (int n = 0; n < 12; n++) {                 /* clips: loop, or hold the last frame */
        u32 *ctl = n < 8 ? &g_fp_prop[n].ctl : &g_fp_limb[n - 8].ctl, cid = n < 8 ? g_fp_prop[n].cid : g_fp_limb[n - 8].cid;
        u32 cfl = n < 8 ? g_fp_prop[n].cfl : g_fp_limb[n - 8].cfl;
        if (!*ctl) continue;
        if (CYU(*ctl + 4u) != cid) { *ctl = 0; continue; }
        float nf = CYF(*ctl + 0x40u), fr = CYF(*ctl + 0x38u);
        if (lastc[n] != cid) { lastc[n] = cid; lastf[n] = 0.0f; }    /* a new clip (next fatality) */
        if (nf > 1.0f && fr > nf) {
            if (cfl & 2u) { CYF(*ctl + 0x38u) = fr - nf; CYF(*ctl + 0x34u) = 0.0f; }
            else { CYF(*ctl + 0x38u) = nf; CYF(*ctl + 0x44u) = 0.0f; }
        } else if (!(cfl & 2u) && nf > 1.0f && fr + 0.5f < lastf[n] && lastf[n] > nf - 3.0f) {
            /* the controller wrapped round by itself (frame went back to the start): hold the last frame */
            CYF(*ctl + 0x38u) = nf; CYF(*ctl + 0x44u) = 0.0f;
        }
        lastf[n] = CYF(*ctl + 0x38u);
        if (n < 8 && !(cfl & 1u)) {           /* free: the object follows the clip's root track in the fatality's frame */
            struct FpProp *o = &g_fp_prop[n];
            float k[3], w[3], sc = fp_obj_scale(o->obj);
            if (fp_root_key(o->rec, CYF(*ctl + 0x38u), k)) {
                for (int i = 0; i < 3; i++) k[i] *= sc;
                fp_obj_dir(o->obj, k, w);
                CYF(o->obj + 0xA0u) = o->org[0] + w[0]; CYF(o->obj + 0xA4u) = o->org[1] + w[1]; CYF(o->obj + 0xA8u) = o->org[2] + w[2];
                /* flag 1 = moved: the engine rebuilds the object's matrix from +0xA0 only when it is set (0x403B0's
                 * flag 8 is the same for the turn); the drawn mesh follows that matrix, so without it a prop whose clip
                 * moves far (one dropping from 3 m) stayed where its first frame put it, off-screen */
                CYU(o->obj + 8u) |= 1u;
            }
        }
        if (n < 8 && rs_dbg_special() && (now % 15u) == 0u) {
            struct FpProp *o = &g_fp_prop[n];
            float rp[3], k[3], w[3];
            rs_bone_pos(o->obj, 0u, rp);
            if (!(cfl & 1u) && fp_root_key(o->rec, fr, k)) {
                float sc = fp_obj_scale(o->obj);
                for (int i = 0; i < 3; i++) k[i] *= sc;
                fp_obj_dir(o->obj, k, w);
                printf("[fprop] prop %d f %.1f/%.0f root %.3f %.3f %.3f expected %.3f %.3f %.3f\n", n, fr, nf, rp[0], rp[1], rp[2],
                       o->org[0] + w[0], o->org[1] + w[1], o->org[2] + w[2]);
            } else printf("[fprop] prop %d f %.1f/%.0f root %.3f %.3f %.3f\n", n, fr, nf, rp[0], rp[1], rp[2]);
            {   float b1[3]; rs_bone_pos(o->obj, 1u, b1);
                printf("[fprop] prop %d joint 1 at %.3f %.3f %.3f, object at %.3f %.3f %.3f\n", n, b1[0], b1[1], b1[2],
                       CYF(o->obj + 0xA0u), CYF(o->obj + 0xA4u), CYF(o->obj + 0xA8u)); }
        }
    }
    for (int n = 0; n < 8; n++) {
        struct FpProp *o = &g_fp_prop[n];
        if (o->state < 2 || !rs_obj_ok(o->obj, o->oid)) continue;
        float *pos = (float *)(o->obj + 0xA0u);
        CYU(o->obj + 8u) |= 2u;
        if (o->state == 2) {
            float tg[3];
            if (!rs_obj_ok(o->vic, o->vid)) { o->state = 3; continue; }
            rs_bone_pos(o->vic, o->bone, tg);
            float d[3] = { tg[0] - pos[0], tg[1] - pos[1], tg[2] - pos[2] }, l = rs_sqrtf(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
            if (l <= o->vel[0] || ++o->t > 240) {
                for (int i = 0; i < 3; i++) pos[i] = tg[i];
                fp_prop_stick(o, o->vic, o->bone);
                if (rs_dbg_special()) printf("[fprop] prop %d hit victim bone %u\n", n, o->bone);
                continue;
            }
            for (int i = 0; i < 3; i++) pos[i] += d[i] / l * o->vel[0];
        } else {
            float fl = CYF(0x00620F54u) + 0.03f;
            o->vel[1] -= 0.004f;
            for (int i = 0; i < 3; i++) pos[i] += o->vel[i];
            if (pos[1] < fl) { pos[1] = fl; o->state = 1; }
        }
    }
}

static void rs_fprop_init(void) { for (int k = 0; k < 10; k++) g_fp_pool[k].slot = -1; }

/* MKD_DBG_FATCAM=1: while a fatality's camera animation plays (camera process 0x57A50: fatality section slot 12 on
 * the CAM_BONE object), log every 10th frame: anim frame, origin (+0xB0), turn (+0x80 row 0), mirror (+0x6C bit 2),
 * camera position / view direction (RwFrame matrix *0x6217F0: at = row 2) and both fighters (docs/FATALITY_CAMERA.md) */
static void rs_fatcam_dbg(void)
{
    static int on = -1;
    static u32 last;
    if (on < 0) on = getenv("MKD_DBG_FATCAM") != 0;
    u32 st = CYU(0x0046B8A8u), cc = CYU(0x0046B8ACu);
    if (!on || !st || !cc || CYU(st + 0x30u) != 0x00057A50u) return;
    u32 ctl = CYU(cc + 0x54u), m = CYU(0x006217F0u), rec = CYU(cc + 0x64u);
    if (!ctl || !m || g_ps_frame_counter - last < 10u) return;
    last = g_ps_frame_counter;
    u32 p1 = CYU(0x0062101Cu), p2 = CYU(0x00621088u);
    u32 o1 = p1 ? CYU(p1 + 0x30u) : 0, o2 = p2 ? CYU(p2 + 0x30u) : 0;
    printf("[fatcam] %.20s f %.1f origin %.3f %.3f %.3f turn %.3f %.3f %.3f mirror %u | cam %.3f %.3f %.3f at %.3f %.3f %.3f"
           " | P1 %.3f %.3f yaw %.3f P2 %.3f %.3f yaw %.3f camyaw %.3f\n",
           rec ? (const char *)(rec + 4u) : "?", CYF(ctl + 0x38u), CYF(cc + 0xB0u), CYF(cc + 0xB4u), CYF(cc + 0xB8u),
           CYF(cc + 0x80u), CYF(cc + 0x84u), CYF(cc + 0x88u), (CYU(cc + 0x6Cu) >> 2) & 1u,
           CYF(m + 0x30u), CYF(m + 0x34u), CYF(m + 0x38u), CYF(m + 0x20u), CYF(m + 0x24u), CYF(m + 0x28u),
           o1 ? CYF(o1 + 0xA0u) : 0.f, o1 ? CYF(o1 + 0xA8u) : 0.f, o1 ? CYF(o1 + 0xD4u) : 0.f,
           o2 ? CYF(o2 + 0xA0u) : 0.f, o2 ? CYF(o2 + 0xA8u) : 0.f, o2 ? CYF(o2 + 0xD4u) : 0.f,
           CYF(CYU(0x006217F4u) + 0xD4u));

}
