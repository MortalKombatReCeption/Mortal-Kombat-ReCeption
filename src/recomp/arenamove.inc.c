/*
 * arenamove.inc.c - moving parts and pick-up weapons of mod arenas (the arena editor, tools/arena; MODDING_REFERENCE.md).
 * #included by recomp_host.c after arenazone.inc.c. Lines of arenas/<x>.ini:
 *
 *   motion = <part hex> <pivot x y z> <spin x y z> <move x y z> <move s> <swing axis> <swing deg> <swing s>
 *       the part turns about the pivot (spin: degrees per second about the world x / y / z axes), slides back and
 *       forth by the move offset (one there-and-back per <move s> seconds, smooth) and swings by +-<swing deg> about
 *       its pivot (axis 0 x, 1 y, 2 z; one swing per <swing s> seconds). 0 = not that one. Every part with that id
 *       (a big part split in pieces) moves. Also used for the editor's turning sky and cloud layer.
 *   pickup = <MODEL> <x> <z> [damage] [hits] [turn x y z degrees] [grip x y z metres]
 *       a weapon (a model item of the arena's pack, grip at its origin, blade along +z) lies on the floor there. A
 *       fighter standing on it picks it up by holding down (the CPU just walks over it); it is held in the right
 *       hand. His hits then take <damage> times the health (default 1.5); after <hits> hits (default 8, 0 = never)
 *       it breaks and comes back to its place 10 s later. Knocked down = he drops it where he is. Every round starts
 *       with the weapons at their places. While it lies on the floor, the model <MODEL>_MK (a green frame the editor
 *       builds round it) turns with it. Picking it up switches the fighter to his weapon style (the
 *       first of his three styles that holds a weapon; his own weapon is hidden, the pick-up is shown instead);
 *       changing style throws it away (back at its place 10 s later) and he returns to the style he had before.
 *       A fighter without a weapon style keeps his style and just holds it.
 *
 * The parts are moved by writing their frames (as `place =` / `drift =` in arena.inc.c); Deception's own spin
 * (native 825) is not used, so this works for copies of stock arenas too (whose script module is kept).
 */
#define AM_MOTIONS 24u
#define AM_PICKUPS 8u
typedef struct { u32 id; float pv[3], spin[3], mv[3], mt; u32 axis; float sw, st;
                 u32 nfr, fr[8]; float base[8][12]; } AmMotion;
typedef struct { char model[24]; float home[2], dmg, ang[3], grip[3]; u32 hits; } AmPickupDef;
typedef struct { u32 nmo, npu; AmMotion mo[AM_MOTIONS]; AmPickupDef pu[AM_PICKUPS]; } AmArena;
static AmArena *g_am[AR_MAX];

static void am_line(u32 n, char *p) {
    char pl[512];
    if (n >= AR_MAX) return;
    if (!ar_key(p, "motion", pl, sizeof pl) && !ar_key(p, "pickup", pl, sizeof pl)) return;
    if (!g_am[n]) { g_am[n] = game_alloc(sizeof(AmArena), 16u); if (!g_am[n]) return; memset(g_am[n], 0, sizeof(AmArena)); }
    AmArena *a = g_am[n];
    const char *s = pl;
    while (*s == ' ' || *s == '\t') s++;
    if (ar_key(p, "motion", pl, sizeof pl)) {
        if (a->nmo >= AM_MOTIONS) return;
        AmMotion *m = &a->mo[a->nmo];
        memset(m, 0, sizeof *m);
        for (; (*s >= '0' && *s <= '9') || ((*s | 32) >= 'a' && (*s | 32) <= 'f'); s++)
            m->id = m->id * 16u + (u32)(*s <= '9' ? *s - '0' : (*s | 32) - 'a' + 10);
        float v[13] = { 0 };
        u32 k = 0;
        while (k < 13u && ar_num(&s, &v[k])) k++;
        if (k < 13u) { printf("[arena] motion line needs 13 numbers after the part id: %s\n", pl); return; }
        for (int i = 0; i < 3; i++) { m->pv[i] = v[i]; m->spin[i] = v[3 + i] * 0.017453293f; m->mv[i] = v[6 + i]; }
        m->mt = v[9];
        m->axis = (u32)v[10] > 2u ? 1u : (u32)v[10]; m->sw = v[11] * 0.017453293f; m->st = v[12];
        m->id &= 0xFFFu;
        a->nmo++;
    } else {
        if (a->npu >= AM_PICKUPS) return;
        AmPickupDef *d = &a->pu[a->npu];
        memset(d, 0, sizeof *d);
        u32 k = 0;
        while (s[k] > ' ' && k < sizeof d->model - 1u) { d->model[k] = s[k]; k++; }
        d->model[k] = 0;
        s += k;
        float v[10] = { 0, 0, 1.5f, 8.0f, 0, 0, 0, 0, 0, 0 };
        k = 0;
        while (k < 10u && ar_num(&s, &v[k])) k++;
        if (!d->model[0] || k < 2u) { printf("[arena] pickup line: MODEL x z [damage hits ...]: %s\n", pl); return; }
        d->home[0] = v[0]; d->home[1] = v[1]; d->dmg = v[2] > 0.0f ? v[2] : 1.0f; d->hits = (u32)v[3];
        for (int i = 0; i < 3; i++) { d->ang[i] = v[4 + i] * 0.017453293f; d->grip[i] = v[7 + i]; }
        a->npu++;
    }
}

/* ------------------------------------------------------------------ motion */
static void am_rot(u32 axis, float a, float *R) {     /* 3x3 row-major rotation about a world axis */
    float c = rs_cosf(a), s = rs_sinf(a);
    for (int i = 0; i < 9; i++) R[i] = (i % 4 == 0) ? 1.0f : 0.0f;
    if (axis == 0) { R[4] = c; R[5] = -s; R[7] = s; R[8] = c; }
    else if (axis == 1) { R[0] = c; R[2] = s; R[6] = -s; R[8] = c; }
    else { R[0] = c; R[1] = -s; R[3] = s; R[4] = c; }
}
static void am_mul(const float *A, const float *B, float *C) {
    float T[9];
    for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++)
        T[3 * i + j] = A[3 * i] * B[j] + A[3 * i + 1] * B[3 + j] + A[3 * i + 2] * B[6 + j];
    memcpy(C, T, sizeof T);
}
static u32 g_am_obj, g_am_t0;
static void am_motion_tick(AmArena *a, u32 obj) {
    u32 now = CYU(0x0061C3F8u);
    if (obj != g_am_obj) {                          /* a new arena object: frames found and read again */
        g_am_obj = obj; g_am_t0 = now;
        for (u32 i = 0; i < a->nmo; i++) a->mo[i].nfr = 0;
        for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
            u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
            for (u32 l = clump ? CYU(end) : end; l != end && k < 4096u; l = CYU(l), k++) {
                u32 at = l - 0x40u, fr = CYU(at + 4u), pid = CYU(at + 0x80u) & 0xFFFu;
                for (u32 i = 0; fr && i < a->nmo; i++) {
                    AmMotion *m = &a->mo[i];
                    u32 j = 0;
                    if (m->id != pid) continue;
                    while (j < m->nfr && m->fr[j] != fr) j++;
                    if (j < m->nfr || m->nfr >= 8u) continue;
                    m->fr[m->nfr] = fr;
                    for (int r = 0; r < 3; r++) for (int q = 0; q < 3; q++) m->base[m->nfr][3 * r + q] = CYF(fr + 0x10u + 0x10u * (u32)r + 4u * (u32)q);
                    for (int q = 0; q < 3; q++) m->base[m->nfr][9 + q] = CYF(fr + 0x40u + 4u * (u32)q);
                    m->nfr++;
                }
            }
        }
        if (ar_dbg()) for (u32 i = 0; i < a->nmo; i++) printf("[motion] part %x: %u frames\n", a->mo[i].id, a->mo[i].nfr);
    }
    float t = (float)(now - g_am_t0) / 60.0f;
    for (u32 i = 0; i < a->nmo; i++) {
        AmMotion *m = &a->mo[i];
        float Q[9], R[9];
        am_rot(0, m->spin[0] * t, Q);
        am_rot(1, m->spin[1] * t, R); am_mul(R, Q, Q);
        am_rot(2, m->spin[2] * t, R); am_mul(R, Q, Q);
        if (m->sw != 0.0f && m->st > 0.01f) { am_rot(m->axis, m->sw * rs_sinf(6.2831853f * t / m->st), R); am_mul(R, Q, Q); }
        float k = m->mt > 0.01f ? rs_sinf(6.2831853f * t / m->mt) : 0.0f;
        for (u32 j = 0; j < m->nfr; j++) {
            u32 fr = m->fr[j];
            const float *b = m->base[j];
            for (int r = 0; r < 3; r++) {                   /* rows = the part's axes in world space: turned by Q */
                for (int q = 0; q < 3; q++)
                    CYF(fr + 0x10u + 0x10u * (u32)r + 4u * (u32)q) = Q[3 * q] * b[3 * r] + Q[3 * q + 1] * b[3 * r + 1] + Q[3 * q + 2] * b[3 * r + 2];
            }
            float d[3] = { b[9] - m->pv[0], b[10] - m->pv[1], b[11] - m->pv[2] };
            for (int q = 0; q < 3; q++)
                CYF(fr + 0x40u + 4u * (u32)q) = m->pv[q] + Q[3 * q] * d[0] + Q[3 * q + 1] * d[1] + Q[3 * q + 2] * d[2] + m->mv[q] * k;
            CYU(fr + 0x1Cu) &= ~0x20000u;
            ((void (*)(u32))0x001F9270u)(fr);
        }
    }
}

/* ------------------------------------------------------------------ pick-up weapons */
static struct {
    int arena; u32 skel[2]; float hp[2];
    struct { u32 obj, oid, mt, mtid, mk, mkid, nomk; int holder; float at[2]; u32 hits, back_t, broken, free_t; } w[AM_PICKUPS];
    int has[2]; u32 down[2];
    int slot0[2], wslot[2], revert[2];       /* style before the pick-up, the weapon style used (-1 none), go back */
} g_pu = { .arena = -1, .wslot = { -1, -1 } };

/* fighter record (rs_fighter): +0x2CC.. the 3 style records, +0x2D8 active slot, +0x2DC its record,
 * +0x2E0 = record + 0xC = its weapon objects {obj, id} x 5 (0 / 6 = the weapons, 2 / 8 their trails).
 * 0x1417B0(style) = is a weapon style; 0x144A00(fighter) = next style (what the style button does). */
static int am_is_wstyle(u32 st) { return st && ((u32 (*)(u32))0x001417B0u)(st) != 0u; }
static void am_next_style(u32 f) { ((void (*)(u32))0x00144A00u)(f); }
static void am_hide_own(u32 f) {
    u32 r = CYU(f + 0x2E0u);
    if (r < 0x10000u) return;
    static const u32 ix[4] = { 0, 2, 6, 8 };
    for (int k = 0; k < 4; k++) {
        u32 o = CYU(r + 4u * ix[k]);
        if (o && CYU(o + 4u) == CYU(r + 4u * ix[k] + 4u)) CYU(o + 8u) |= 0x40000u;     /* hidden, as 0x1C0500 does */
    }
}
static int am_to_wstyle(int p) {                 /* -> the slot switched to, or -1 (no weapon style) */
    u32 f = rs_fighter(p);
    if (!f) return -1;
    int has = 0;
    for (int k = 0; k < 3; k++) if (am_is_wstyle(CYU(f + 0x2CCu + 4u * (u32)k))) has = 1;
    if (!has) return -1;
    g_pu.slot0[p] = (int)CYU(f + 0x2D8u);
    for (int k = 0; k < 3 && !am_is_wstyle(CYU(f + 0x2DCu)); k++) am_next_style(f);
    if (!am_is_wstyle(CYU(f + 0x2DCu))) return -1;
    return (int)CYU(f + 0x2D8u);
}
static void am_revert_tick(int p) {
    u32 f = rs_fighter(p);
    if (!g_pu.revert[p] || !f || az_knocked(p, 0)) return;
    for (int k = 0; k < 3 && (int)CYU(f + 0x2D8u) != g_pu.slot0[p]; k++) am_next_style(f);
    if (ar_dbg()) printf("[pickup] player %d back in style %d\n", p + 1, (int)CYU(f + 0x2D8u));
    g_pu.revert[p] = 0; g_pu.wslot[p] = -1;
}
static void am_mk_free(u32 i) {
    if (rs_obj_ok(g_pu.w[i].mk, g_pu.w[i].mkid)) ((void (*)(u32))0x00132980u)(g_pu.w[i].mk);
    g_pu.w[i].mk = g_pu.w[i].mkid = 0;
}

static void am_pu_free(u32 i) {
    if (g_pu.w[i].mt) rs_matcher_end(&g_pu.w[i].mt, g_pu.w[i].mtid);     /* the matcher's process owns the prop: gone with it */
    else if (rs_obj_ok(g_pu.w[i].obj, g_pu.w[i].oid)) ((void (*)(u32))0x00132980u)(g_pu.w[i].obj);
    g_pu.w[i].obj = g_pu.w[i].oid = g_pu.w[i].mt = 0;
    am_mk_free(i);
    if (g_pu.w[i].holder >= 0) {
        int h = g_pu.w[i].holder;
        g_pu.has[h] = 0;
        if (g_pu.wslot[h] >= 0) g_pu.revert[h] = 1;               /* back to his own style once he can */
    }
    g_pu.w[i].holder = -1;
}
static void am_pu_reset(AmArena *a) {
    for (u32 i = 0; i < AM_PICKUPS; i++) {
        am_pu_free(i);
        g_pu.w[i].broken = 0; g_pu.w[i].free_t = 0;
        if (i < a->npu) { g_pu.w[i].at[0] = a->pu[i].home[0]; g_pu.w[i].at[1] = a->pu[i].home[1]; g_pu.w[i].hits = a->pu[i].hits; }
    }
    g_pu.has[0] = g_pu.has[1] = 0;
}
static int am_down_held(int p) {
    int port = *(int *)(p ? 0x00621030u : 0x00620FC4u);
    if (port < 0 || port > 3 || !g_bridge) return -1;                 /* the CPU */
    return (g_bridge->pad_buttons[port] & 2u) || g_bridge->pad_ly[port] < -16000;
}
static u32 am_new_obj(AmArena *a, u32 i, u32 lights) {
    u32 o = ar_model(a->pu[i].model);
    if (!o) return 0;
    g_pu.w[i].obj = o; g_pu.w[i].oid = CYU(o + 4u);
    CYU(o + 0x2Cu) = lights;
    return o;
}
static void am_pickup_tick(AmArena *a, int n, u32 obj, u32 step) {
    u32 now = CYU(0x0061C3F8u);
    if (!rs_fighter(0) || !rs_fighter(1) || !ar_skel(0) || !ar_skel(1)) return;
    int fresh = n != g_pu.arena || ar_skel(0) != g_pu.skel[0] || ar_skel(1) != g_pu.skel[1];
    for (int p = 0; p < 2; p++) if (*az_hp(p) > g_pu.hp[p] + 0.3f) fresh = 1;      /* health refilled: a new round */
    if (fresh) {
        if (n != g_pu.arena) {
            for (u32 i = 0; i < AM_PICKUPS; i++) { g_pu.w[i].obj = g_pu.w[i].mt = g_pu.w[i].mk = 0; g_pu.w[i].holder = -1; }
            g_pu.revert[0] = g_pu.revert[1] = 0; g_pu.wslot[0] = g_pu.wslot[1] = -1;
        }
        g_pu.arena = n; g_pu.skel[0] = ar_skel(0); g_pu.skel[1] = ar_skel(1);
        am_pu_reset(a);
        if (ar_dbg()) printf("[pickup] new round: %u weapons\n", a->npu);
    }
    float floor = CYF(0x00620F54u);
    for (u32 i = 0; i < a->npu; i++) {
        AmPickupDef *d = &a->pu[i];
        int h = g_pu.w[i].holder;
        if (g_pu.w[i].broken) {                                        /* back at its place 10 s after it broke */
            if (now - g_pu.w[i].back_t < 600u) continue;
            g_pu.w[i].broken = 0; g_pu.w[i].hits = d->hits; g_pu.w[i].at[0] = d->home[0]; g_pu.w[i].at[1] = d->home[1];
        }
        if (h >= 0) {
            int q = 1 - h;
            int gone = !rs_obj_ok(g_pu.w[i].obj, g_pu.w[i].oid) || ar_skel(h) != g_pu.skel[h];
            u32 f = rs_fighter(h);
            if (!gone && g_pu.wslot[h] >= 0 && f) {
                if ((int)CYU(f + 0x2D8u) != g_pu.wslot[h]) {             /* he changed style: the weapon is thrown away */
                    am_pu_free(i);
                    g_pu.w[i].broken = 1; g_pu.w[i].back_t = now;
                    if (ar_dbg()) printf("[pickup] player %d changed style: %s away\n", h + 1, d->model);
                    continue;
                }
                am_hide_own(f);
            }
            if (!gone && step) {
                float was = g_pu.hp[q], hp = *az_hp(q);
                if (hp < was - 0.002f && was > 0.0f) {                /* a hit of the holder: more damage */
                    float nv = hp - (was - hp) * (d->dmg - 1.0f);
                    if (hp > 0.0f && nv <= 0.0f) nv = 0.0005f;
                    if (d->dmg != 1.0f && hp > 0.0f) *az_hp(q) = nv;
                    if (ar_dbg()) printf("[pickup] %s hit: player %d health %.3f -> %.3f\n", d->model, q + 1, was, *az_hp(q));
                    if (d->hits && --g_pu.w[i].hits == 0) {
                        u32 k = ar_skel(h);
                        am_pu_free(i);
                        g_pu.w[i].broken = 1; g_pu.w[i].back_t = now;
                        if (ar_dbg()) printf("[pickup] %s broke (player %d at %.2f %.2f)\n", d->model, h + 1, CYF(k + 0xA0u), CYF(k + 0xA8u));
                        continue;
                    }
                }
            }
            if (gone || az_knocked(h, 0)) {                            /* knocked down: dropped where he is */
                u32 k = ar_skel(h);
                if (k) { g_pu.w[i].at[0] = CYF(k + 0xA0u); g_pu.w[i].at[1] = CYF(k + 0xA8u); }
                am_pu_free(i);
                g_pu.w[i].free_t = now + 120u;                           /* nobody takes it for 2 s */
                if (ar_dbg()) printf("[pickup] %s dropped by player %d at %.2f %.2f\n", d->model, h + 1, g_pu.w[i].at[0], g_pu.w[i].at[1]);
            }
            continue;
        }
        /* on the floor: turning slowly, a little above it */
        if (!rs_obj_ok(g_pu.w[i].obj, g_pu.w[i].oid) && !am_new_obj(a, i, CYU(obj + 0x2Cu))) continue;
        u32 o = g_pu.w[i].obj;
        float t = (float)now / 60.0f;
        if (!rs_obj_ok(g_pu.w[i].mk, g_pu.w[i].mkid) && !g_pu.w[i].nomk) {     /* the green box */
            char mn[32];
            u32 k = 0;
            while (d->model[k] && k < 20u) { mn[k] = d->model[k]; k++; }
            mn[k++] = '_'; mn[k++] = 'M'; mn[k++] = 'K'; mn[k] = 0;
            u32 pk = g_ar_group ? ((u32 (*)(u32, u32))0x001B29F0u)(g_ar_group, 1u) : 0u, found = 0;
            for (u32 j = 0; pk && j < CYU(pk + 0x18u); j++)
                if (rs_streq_ci(*(const char **)(CYU(pk + 0x1Cu) + 0xCu + 16u * j), mn)) found = 1;
            u32 m = found ? ar_model(mn) : 0u;
            if (m) { g_pu.w[i].mk = m; g_pu.w[i].mkid = CYU(m + 4u); CYU(m + 0x2Cu) = CYU(obj + 0x2Cu); }
            else g_pu.w[i].nomk = 1;                           /* an arena built before the boxes: none */
            if (ar_dbg()) printf("[pickup] marker %s: %s\n", mn, m ? "shown" : "none in the pack");
        }
        for (int q = 0; q < 2; q++) {
            u32 x = q ? g_pu.w[i].mk : o;
            if (q && !rs_obj_ok(x, g_pu.w[i].mkid)) continue;
            CYF(x + 0xA0u) = g_pu.w[i].at[0]; CYF(x + 0xA4u) = floor + 0.2f + 0.04f * rs_sinf(t * 3.0f); CYF(x + 0xA8u) = g_pu.w[i].at[1];
            CYU(x + 8u) |= 1u;
            ((void (*)(u32, float, float, float))0x000403B0u)(x, 0.0f, t * 1.2f, 1.5707963f);
        }
        for (int p = 0; p < 2 && (int)(now - g_pu.w[i].free_t) >= 0; p++) {
            u32 k = ar_skel(p);
            if (g_pu.has[p] || az_knocked(p, 0) || !k) { g_pu.down[p] = 0; continue; }
            float dx = CYF(k + 0xA0u) - g_pu.w[i].at[0], dz = CYF(k + 0xA8u) - g_pu.w[i].at[1];
            if (dx * dx + dz * dz > 0.81f) continue;
            int dn = am_down_held(p);
            if (dn == 0) { g_pu.down[p] = 0; continue; }
            if (dn > 0 && (g_pu.down[p] += step) < 6u) continue;      /* a human holds down for 6 ticks */
            /* picked up: a fresh copy of the model in his right hand, his weapon style on */
            ((void (*)(u32))0x00132980u)(o);
            g_pu.w[i].obj = 0;
            am_mk_free(i);
            u32 w = am_new_obj(a, i, CYU(k + 0x2Cu));
            u32 mt = w ? mkd_attach(w, k, 0x19u, d->grip, d->ang) : 0u;
            if (!mt) { if (w) ((void (*)(u32))0x00132980u)(w); g_pu.w[i].obj = 0; continue; }
            g_pu.w[i].mt = mt; g_pu.w[i].mtid = CYU(mt + 4u); g_pu.w[i].holder = p;
            g_pu.has[p] = 1; g_pu.down[p] = 0;
            g_pu.revert[p] = 0;
            if (g_pu.wslot[p] < 0) g_pu.wslot[p] = am_to_wstyle(p);
            else if (rs_fighter(p)) g_pu.wslot[p] = (int)CYU(rs_fighter(p) + 0x2D8u);    /* still in it (reverting) */
            if (g_pu.wslot[p] >= 0) am_hide_own(rs_fighter(p));
            if (ar_dbg()) printf("[pickup] player %d took %s (weapon style slot %d, was %d)\n", p + 1, d->model, g_pu.wslot[p], g_pu.slot0[p]);
            break;
        }
    }
    for (int p = 0; p < 2; p++) {
        am_revert_tick(p);
        if (g_pu.revert[p] && rs_fighter(p) && (int)CYU(rs_fighter(p) + 0x2D8u) == g_pu.wslot[p]) am_hide_own(rs_fighter(p));
    }
    g_pu.hp[0] = *az_hp(0); g_pu.hp[1] = *az_hp(1);
}

/* every tick (arena.inc.c's arena tick): n = custom arena index or -1 */
/* MKD_DBG_PICKUP=1: Deception's own arena items (lists 0x620F84 takeable, 0x620F80 shown) every 60 ticks */
static void am_dbg_items(void) {
    static int on = -1;
    if (on < 0) on = getenv("MKD_DBG_PICKUP") != 0;
    if (!on || CYU(0x0061C3F8u) % 60u) return;
    for (int l = 0; l < 2; l++) {
        u32 n = 0;
        for (u32 nd = CYU(l ? 0x00620F80u : 0x00620F84u); nd && n < 8u; nd = CYU(nd + 4u), n++) {
            u32 it = CYU(nd);
            if (!it || CYU(nd + 16u) != CYU(it + 4u)) continue;
            printf("[items] %s item %08X type %u style %u part %u marker %u at %.2f %.2f %.2f flags84 %08X\n", l ? "shown" : "takeable",
                   it, CYU(it + 8u), CYU(it + 0x1Cu), CYU(it + 0x2Cu), CYU(it + 0x24u), CYF(it + 0x34u), CYF(it + 0x38u), CYF(it + 0x3Cu), CYU(it + 0x84u));
        }
    }
    for (int p = 0; p < 2; p++) { u32 f = rs_fighter(p); if (f) printf("[items] P%d style slot %d at %.2f %.2f\n", p + 1, (int)CYU(f + 0x2D8u), ar_skel(p) ? CYF(ar_skel(p) + 0xA0u) : 0.f, ar_skel(p) ? CYF(ar_skel(p) + 0xA8u) : 0.f); }
}
static void am_tick(int n, u32 obj, u32 step) {
    am_dbg_items();
    if (n < 0 || !g_am[n] || obj < 0x10000u) {
        if (g_pu.arena >= 0) { for (u32 i = 0; i < AM_PICKUPS; i++) { g_pu.w[i].obj = g_pu.w[i].mt = 0; g_pu.w[i].holder = -1; } g_pu.arena = -1; }
        g_am_obj = 0;
        return;
    }
    AmArena *a = g_am[n];
    if (a->nmo) am_motion_tick(a, obj);
    if (a->npu) am_pickup_tick(a, n, obj, step);
}
