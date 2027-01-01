/* mkarena.inc.c - host natives for converted Armageddon (Xbox) arena scripts (Dec 28 2026)
 *
 * tools/mka/mka_arena_conv.py converts an Armageddon arena's own script module; its natives that Deception lacks
 * become native 52 ops 0x200.. (dispatched from rs_mka). Read from Armageddon's XBE (mka Ghidra project):
 *
 * Wall hider (Armageddon 0x305C0 .. 0x311A0, groups 0xDC bytes in the list 0x831AA8+8; Deception's own 830-834
 * groups have another, smaller layout): a group hides up to 12 arena parts (+ shows up to 12 others while it hides)
 * when the camera is more than 10 m from the arena centre and
 *   plane group  (0x20000EC x,y,z,nx,ny,nz): the camera is behind the plane  n.(cam - p) < 0
 *   view group   (0x20000EB nx,ny,nz,d):       the camera looks along n       n.forward >= d
 * Parts are (part id, model object); 0 / the arena = the arena model. A group's callback (0x20000EA) and effect
 * list (0x2000055) are kept but not run yet.
 *
 * Tracked sounds (Armageddon 0x398F0 .. 0x39CA0, list 0x833AE4): a sound at a point / part / object whose volume
 * follows the camera's distance; id = the script's own handle for stop / is-playing.
 */
#define MA_UV_N 8
static struct { u32 id; float rec[5 + 16]; } g_ma_uv[MA_UV_N];
static u32 g_ma_uv_n;
static u32 g_ma_trap_v, g_ma_trap_a, g_ma_trap_vb, g_ma_trap_ab, g_ma_trap_ar;   /* trap victim / attacker objects + player blocks (op 0x23A) */
static u32 g_mn_cue_victim, g_mn_cue_task;   /* set by mkanis.inc.c when it starts a cut-scene cue */
#define MA_ARG(k) (a[k])
#define MAF(v) (*(float *)&(v))

typedef struct { u32 id, obj; } MaPart;
typedef struct {
    int used, plane, hidden, script_id;
    float p[3], n[3], d;
    MaPart hide[12]; u32 nhide;
    MaPart show[12]; u32 nshow;
    u32 fx[4], nfx, func;
} MaGroup;
static MaGroup g_ma_grp[32];
static int g_ma_ngrp = -1, g_ma_cur = -1;
static float g_ma_r2 = 100.0f;        /* camera nearer the centre than this (squared): nothing hidden */

typedef struct { int used, id; u32 voice, snd, obj, part; float p[3], inner, outer, vol; } MaSnd;
static MaSnd g_ma_snd[24];

/* a real object lives in the XBE image or game_alloc's arena (0x01000000..0x08000000) */
#define MA_IS_OBJ(p) ((p) >= 0x00010000u && (p) < 0x08000000u)
static int g_ma_dbg = -1;
#define MA_LOG(...) do { if (g_ma_dbg < 0) g_ma_dbg = getenv("MKD_DBG_MKARENA") ? 1 : 0; if (g_ma_dbg) printf(__VA_ARGS__); } while (0)

static u32 ma_part_obj(u32 container, u32 id) {
    u32 c = container ? container : CYU(0x00620F4Cu);
    return c ? ((u32 (*)(u32, u32))0x00134220u)(c, id) : 0u;
}
static void ma_part_show(MaPart *p, int show) {
    u32 o = ma_part_obj(p->obj, p->id);
    if (o) ((void (*)(u32))(show ? 0x00130560u : 0x00130540u))(o);
}
/* camera position / looking direction (RwCamera *0x46B8B4, frame +4; frame LTM at +0x50: at +0x70, pos +0x80) */
static int ma_camera(float *pos, float *fwd) {
    u32 cam = CYU(0x0046B8B4u), fr = cam ? CYU(cam + 4u) : 0u;
    if (!fr) return 0;
    for (int k = 0; k < 3; k++) { pos[k] = CYF(fr + 0x80u + 4u * k); fwd[k] = CYF(fr + 0x70u + 4u * k); }
    return 1;
}
static void ma_group_set(MaGroup *g, int hide) {
    g->hidden = hide;
    for (u32 i = 0; i < g->nhide; i++) ma_part_show(&g->hide[i], !hide);
    for (u32 i = 0; i < g->nshow; i++) ma_part_show(&g->show[i], hide);
}
static void ma_reset(void) {
    for (int i = 0; i < 24; i++) if (g_ma_snd[i].used && g_ma_snd[i].voice) shim_stop_voice(g_ma_snd[i].voice);
    memset(g_ma_grp, 0, sizeof g_ma_grp); memset(g_ma_snd, 0, sizeof g_ma_snd);
    g_ma_ngrp = 0; g_ma_cur = -1; g_ma_r2 = 100.0f;
}
static MaGroup *ma_cur(void) { return g_ma_cur >= 0 ? &g_ma_grp[g_ma_cur] : 0; }
static MaGroup *ma_new_group(void) {
    if (g_ma_ngrp < 0) ma_reset();
    if (g_ma_ngrp >= 32) return 0;
    g_ma_cur = g_ma_ngrp++;
    MaGroup *g = &g_ma_grp[g_ma_cur];
    memset(g, 0, sizeof *g); g->used = 1;
    return g;
}

static float ma_snd_gain(MaSnd *s, const float *cam) {
    float p[3] = { s->p[0], s->p[1], s->p[2] };
    if (s->obj) for (int k = 0; k < 3; k++) p[k] = CYF(s->obj + 0xA0u + 4u * k);
    float d = 0.0f;
    for (int k = 0; k < 3; k++) d += (p[k] - cam[k]) * (p[k] - cam[k]);
    d = rs_sqrtf(d);
    if (d <= s->inner) return 1.0f;
    if (d >= s->outer) return 0.0f;
    return (s->outer - d) / (s->outer - s->inner);
}
static void ma_snd_vol(MaSnd *s, float v) {
    if (!g_bridge || !s->voice) return;
    MkdSfxCmd c;
    memset(&c, 0, sizeof c);
    c.cmd = MKD_SFX_CMD_UPDATE; c.voice_id = s->voice; c.vol = v; c.pan = -999.0f; c.category = 5;
    push_sfx_cmd(&c);
}
static void ma_snd_start(u32 *a, int kind) {
    int i = 0;
    while (i < 24 && g_ma_snd[i].used) i++;
    if (i == 24) return;
    MaSnd *s = &g_ma_snd[i];
    memset(s, 0, sizeof *s);
    s->used = 1; s->id = (int)a[0]; s->snd = a[1];
    float x = MAF(a[2]), y = MAF(a[3]);
    s->inner = x < y ? x : y; s->outer = x < y ? y : x + y;
    if (kind == 0 && a[4]) for (int k = 0; k < 3; k++) s->p[k] = CYF(a[4] + 4u * k);
    if (kind == 1) { u32 o = ma_part_obj(0, a[4]); if (o) for (int k = 0; k < 3; k++) s->p[k] = CYF(o + 0xA0u + 4u * k); }
    if (kind == 2) s->obj = a[4];
    float cam[3], f[3];
    s->vol = ma_camera(cam, f) ? ma_snd_gain(s, cam) : 1.0f;
    s->voice = shim_play_sfx_ex((int)s->snd, 0.0f, 1.0f, 1.0f);
    ma_snd_vol(s, s->vol);
    MA_LOG("[mkarena] sound %d = 0x%x at (%.1f %.1f %.1f) %.1f..%.1f voice %08x\n", s->id, s->snd, s->p[0], s->p[1], s->p[2], s->inner, s->outer, s->voice);
}

/* Armageddon's player-info block = Deception's player block (0x620FC4 / 0x621030) from +0x28: Armageddon +0x2C fighter
   id, +0x30 pdata (record), +0x34 object, +0x38 reflection = Deception +0x54 / +0x58 / +0x5C / +0x60 (checked in a
   fight with MKD_DBG_PINFO and against both games' shadow-box natives): the info pointer is the live block + 0x28.
   Deception natives taking a player block (1408-1411) get it back by ma_pblk_<n>. */
static u32 ma_pinfo(u32 blk) {
    return blk == 0x00620FC4u || blk == 0x00621030u ? blk + 0x28u : 0u;
}

static struct { u32 obj, tick; float last[3]; } g_mv[4];
static u32 ar_bgnd_fill(u32 id);
static struct { u32 obj, limb; } g_ma_limb;   /* op 0x236 -> 0x238 */
static u32 ar_skel(int p);
static struct { u32 on, mark[2]; } g_mdrop;   /* own-script level drop in progress (ma_n1336) */
static void ma_drop_steer(u32 obj);        /* arena.inc.c: fill the arena anim table from arena_anim lines */   /* host op 0x233: objects moved by their velocity */
static u32 mn_op(u32 op, u32 *a);    /* mkanis.inc.c: the NIS cut-scene player */
static void ma_op(u32 op, u32 *a) {
    if (op >= 0x22Au && op <= 0x231u) { MK_RET = mn_op(op, a); return; }
    switch (op) {
    case 0x200: MK_RET = 0u; break;                                     /* Konquest-only / no counterpart: nothing */
    case 0x201: if (a[0] && a[1]) for (int k = 0; k < 3; k++) CYU(a[0] + 4u * k) = CYU(a[1] + 4u * k); break;
    case 0x202: { float f = MAF(a[0]); f = f < 0.0f ? -f : f; MK_RET = *(u32 *)&f; break; }
    /* tracked sounds */
    case 0x203: ma_snd_start(a, 0); break;                              /* (id, sound, near, far, &pos, flag) */
    case 0x204: ma_snd_start(a, 1); break;                              /* (id, sound, near, far, part, flag) */
    case 0x205: ma_snd_start(a, 2); break;                              /* (id, sound, near, far, obj, flag) */
    case 0x206: for (int i = 0; i < 24; i++) if (g_ma_snd[i].used && g_ma_snd[i].id == (int)a[0]) {
                    if (g_ma_snd[i].voice) shim_stop_voice(g_ma_snd[i].voice);
                    g_ma_snd[i].used = 0; }
                break;
    case 0x207: { u32 r = 0; for (int i = 0; i < 24; i++)
                      if (g_ma_snd[i].used && g_ma_snd[i].id == (int)a[0] && shim_is_voice_playing(g_ma_snd[i].voice)) r = 1;
                  MK_RET = r; break; }
    case 0x208: for (int i = 0; i < 24; i++) { if (g_ma_snd[i].used && g_ma_snd[i].voice) shim_stop_voice(g_ma_snd[i].voice); g_ma_snd[i].used = 0; }
                break;
    /* wall hider */
    case 0x20F: ma_reset(); break;                                      /* make the hider (stage start) */
    case 0x210: { MaGroup *g = ma_new_group(); if (!g) break;           /* plane group */
                  g->plane = 1;
                  float n[3] = { MAF(a[3]), MAF(a[4]), MAF(a[5]) }, l = rs_sqrtf(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                  for (int k = 0; k < 3; k++) { g->p[k] = MAF(a[k]); g->n[k] = l > 0.0f ? n[k] / l : 0.0f; }
                  break; }
    case 0x211: { MaGroup *g = ma_new_group(); if (!g) break;           /* view-direction group */
                  for (int k = 0; k < 3; k++) g->n[k] = MAF(a[k]);
                  g->d = MAF(a[3]); break; }
    case 0x212: case 0x213: {                                           /* part hidden by the group (id, model obj) */
                  MaGroup *g = ma_cur(); if (!g || g->nhide >= 12u) break;
                  MaPart p = { a[0], op == 0x213u ? a[1] : 0u };
                  g->hide[g->nhide++] = p; ma_part_show(&p, 1); break; }
    case 0x214: case 0x21B: { MaGroup *g = ma_cur(); if (!g || g->nshow >= 12u) break;   /* part shown only while hidden */
                  MaPart p = { a[0], op == 0x21Bu ? a[1] : 0u };
                  g->show[g->nshow++] = p; ma_part_show(&p, 0); break; }
    case 0x215: { MaGroup *g = ma_cur(); if (g && g->nfx < 4u) g->fx[g->nfx++] = a[0]; break; }
    case 0x216: { MaGroup *g = ma_cur(); if (g && !g->func) g->func = a[0]; break; }
    case 0x217: { MaGroup *g = ma_cur(); if (g) g->script_id = (int)a[0]; break; }
    case 0x218: { u32 r = 0; for (int i = 0; i < g_ma_ngrp; i++)          /* delete groups with that id */
                      if (g_ma_grp[i].used && g_ma_grp[i].script_id == (int)a[0]) {
                          if (g_ma_grp[i].hidden) ma_group_set(&g_ma_grp[i], 0);
                          g_ma_grp[i].used = 0; r = 1; }
                  MK_RET = r; break; }
    case 0x219: for (int i = 0; i < g_ma_ngrp; i++)                      /* part leaves every group */
                    for (u32 j = 0; g_ma_grp[i].used && j < g_ma_grp[i].nhide; j++)
                        if (g_ma_grp[i].hide[j].id == a[0]) { g_ma_grp[i].hide[j] = g_ma_grp[i].hide[--g_ma_grp[i].nhide]; break; }
                break;
    case 0x21A: g_ma_r2 = MAF(a[0]); break;
    case 0x223:     /* Armageddon plyr_pdata_get_plyr_info(pdata) = Deception 1546: an Armageddon-layout copy */
    case 0x224: {   /* Armageddon get_plyr_info() (current player) = Deception 1537 */
        u32 blk = op == 0x223u ? (MA_IS_OBJ(a[0]) ? CYU(a[0] + 0x18u) : 0u) : ((u32 (*)(void))0x0016FC30u)();
        MK_RET = ma_pinfo(blk);
        if (blk) { u32 o = CYU(blk + 0x5Cu);
            MA_LOG("[mkarena] f=%u player info %08X: object at %.2f %.2f %.2f state %X rec+1C %X obj+8 %X 620F78 %08X\n", g_bridge ? g_bridge->frame_seq : 0u, blk,
                   o ? CYF(o + 0xA0u) : 0.f, o ? CYF(o + 0xA4u) : 0.f, o ? CYF(o + 0xA8u) : 0.f, CYU(CYU(blk + 0x58u) + 0x214u),
                   CYU(CYU(blk + 0x58u) + 0x1Cu), o ? CYU(o + 8u) : 0u, CYU(0x00620F78u)); }
        break; }
    case 0x225:     /* load_script_as_reaction(slot, func #): Deception has 8 slots (rows 0xE6..0xED); Armageddon
                       arenas use up to 25: slots 8+ become kind-5 rows 0xBE0 + slot - 8 of the enlarged table */
        if (a[0] < 8u) ((void (*)(u32, u32))0x0019E810u)(a[0], a[1]);
        else if (a[0] < 25u) {
            rs_rx_grow();
            if (g_rs_rx != 0x003A30A0u) {
                u32 *r = (u32 *)(uintptr_t)(g_rs_rx + 20u * (0xBE0u + a[0] - 8u));
                r[0] = 5u; r[1] = a[1]; r[2] = 5u; r[3] = 0u; r[4] = 0x12u;
            }
        }
        MA_LOG("[mkarena] reaction slot %u = function %u\n", a[0], a[1]);
        break;
    case 0x226: {   /* Armageddon 0x1000113 (0x5F140) = end a scripted arena camera: the game's camera function back
                       (Deception keeps it at 0x46B848 when 881 starts a camera script) + the script process (0x9006) */
        u32 fn = CYU(0x0046B848u);
        ((void (*)(u32))0x0013B9E0u)(0x9006u);
        if (fn) ((void (*)(u32, int))0x0004EC90u)(fn, 1);
        break; }
    case 0x227: {   /* Armageddon 0x300017E (0x1CDC10): is bone 8 in front of bone 7 along the current object's facing */
        u32 o = CYU(0x005FE9DCu);
        float b7[3], b8[3], y;
        if (!MA_IS_OBJ(o)) { MK_RET = 0; break; }
        rs_bone_pos(o, 7u, b7); rs_bone_pos(o, 8u, b8);
        y = CYF(o + 0xD4u);
        float f = rs_cosf(y) * (b8[2] - b7[2]) + rs_sinf(y) * (b8[0] - b7[0]);
        if (CYU(o + 8u) & 0x20000u) f = -f;
        MK_RET = f >= 0.0f;
        break; }
    case 0x228: {   /* Armageddon 0x2000127 (0x417C0 + 0x41530): out = where the line object A -> object B crosses the
                       segment p -> q in xz (y 0); before p: p, past q: q; parallel / no objects: p */
        float *p = (float *)(uintptr_t)a[2], *q = (float *)(uintptr_t)a[3], *out = (float *)(uintptr_t)a[4];
        if (!MA_IS_OBJ(a[2]) || !MA_IS_OBJ(a[3]) || !MA_IS_OBJ(a[4])) break;
        out[0] = p[0]; out[1] = p[1]; out[2] = p[2];
        if (!MA_IS_OBJ(a[0]) || !MA_IS_OBJ(a[1])) break;
        float ax = CYF(a[0] + 0xA0u), az = CYF(a[0] + 0xA8u), bx = CYF(a[1] + 0xA0u), bz = CYF(a[1] + 0xA8u);
        if ((ax == bx && az == bz) || (p[0] == q[0] && p[2] == q[2])) break;
        float den = (bx - ax) * (q[2] - p[2]) - (bz - az) * (q[0] - p[0]);
        if (den == 0.0f) break;
        float t1 = ((az - p[2]) * (q[0] - p[0]) - (ax - p[0]) * (q[2] - p[2])) / den;
        float t2 = ((az - p[2]) * (bx - ax) - (ax - p[0]) * (bz - az)) / den;
        if (t2 > 1.0f) { out[0] = q[0]; out[1] = q[1]; out[2] = q[2]; }
        else if (t2 >= 0.0f) { out[0] = (bx - ax) * t1 + ax; out[1] = 0.0f; out[2] = (bz - az) * t1 + az; }
        MA_LOG("[mkarena] launch target %.2f %.2f %.2f (t %.2f / %.2f)\n", out[0], out[1], out[2], t1, t2);
        break; }
    case 0x229: {   /* Armageddon 0x10001D0 (0x1B52A0): normalize the vector in place, r0 = its length (float) */
        if (!MA_IS_OBJ(a[0])) { MK_RET = 0; break; }
        float *v = (float *)(uintptr_t)a[0], l = v[0] * v[0] + v[1] * v[1] + v[2] * v[2];
        __asm__("fsqrt" : "=t"(l) : "0"(l));
        if (l > 0.0f) { float k = 1.0f / l; v[0] *= k; v[1] *= k; v[2] *= k; }
        memcpy((void *)(uintptr_t)(CYU(0x005FF630u) + 0x2Cu), &l, 4);
        break; }
    case 0x232:     /* Armageddon 0x3000230 (0x229010): pdata +0x388 = the fighter's state (Deception fighter +0x214);
                       Prison / Bell Tower stage fatalities ask for 0x4203 = dizzy at FINISH HIM */
        MK_RET = a[0] >= 0x10000u ? CYU(a[0] + 0x214u) : 0u;
        break;
    case 0x234: {   /* Armageddon 0x10001D7 (0x1B58A0): out = normalised x/z direction from a to b, y = 0 */
        if (a[0] < 0x10000u || a[1] < 0x10000u || a[2] < 0x10000u) break;
        float dx = CYF(a[2]) - CYF(a[1]), dz = CYF(a[2] + 8u) - CYF(a[1] + 8u), l = dx * dx + dz * dz;
        float r = l > 1e-12f ? 1.0f / rs_sqrtf(l) : 0.0f;
        static int align = -1; if (align < 0) align = getenv("MKD_TEST_ALIGN") != 0;   /* test aid: every direction the same */
        if (align && !g_mdrop.on) { dx = 0.0f; dz = 1.0f; r = 1.0f; }   /* not the transition's own aiming */
        CYF(a[0]) = dx * r; CYF(a[0] + 4u) = 0.0f; CYF(a[0] + 8u) = dz * r;
        break;
    }
    case 0x236:     /* Armageddon 0x1000171 (0x1E1760: get / make a limb piece of a fighter, by limb #): remembered here and
                       thrown by op 0x238 through Deception's own sever chain; returns the object (non-zero = go on) */
        g_ma_limb.obj = a[0]; g_ma_limb.limb = a[1] < 15u ? a[1] : 0u;
        MK_RET = a[0];
        break;
    case 0x237:     /* Armageddon 0x100019D (0x1B85F0: hide the limb's bones on the body): done by op 0x238 */
        break;
    case 0x238: {   /* Armageddon 0x40001F5 (piece, 0, pos, vel, ang, pivots, scale, desc) = 0x505C0: launch the piece.
                       Deception: motion process 0x15C680 for the victim's pieces, piece with velocity / spin / floor
                       bounce 0x15C270 (makes the piece from the body), then off the body 0x131F70 (as native 1419) */
        u32 obj = g_ma_limb.obj, limb = g_ma_limb.limb; int p = -1;
        for (int i = 0; i < 2; i++) if (obj && obj == ar_skel(i)) p = i;
        if (p < 0) { MA_LOG("[mkarena] limb launch: %08X is no fighter\n", obj); break; }
        u32 pl = p ? 0x00621030u : 0x00620FC4u;
        float vel[3] = { 0.0f, 0.0f, 0.0f };
        if (a[3] >= 0x10000u) for (u32 j = 0; j < 3u; j++) vel[j] = CYF(a[3] + 4u * j);
        u32 proc = ((u32 (*)(u32, u32, u32))0x0015C680u)(pl, 0u, 0x6020u), l = 0;
        if (proc) l = ((u32 (*)(u32, u32, float *, float, u32, u32, float, u32, float, u32, u32))0x0015C270u)
                (obj, limb, vel, 0.0f, proc, 1u, 0.01f, 2u, 0.3f, 0xD2u, 1u);
        if (l) { CYF(proc + 0x138u) = 0.985f; ((void (*)(u32, u32, u32))0x00131F70u)(obj, limb, 0u);
                 CYF(l + 0xB0u) = vel[0]; CYF(l + 0xB4u) = vel[1]; CYF(l + 0xB8u) = vel[2]; }
        MA_LOG("[mkarena] limb %u of P%d launched (piece %08X) vel %.3f %.3f %.3f\n", limb, p + 1, l, vel[0], vel[1], vel[2]);
        break; }
    case 0x23B: {   /* Armageddon 0x10001D2 (0x1B4D10): angle wrapped into 0..2 pi (x * 2^20 / 2pi, & 0xFFFFF, back). Armory's
                       ring-out turns the victim with it (xz_to_y_ang * pi, wrapped) before the launch; left out, the yaw
                       became 0 (facing the lava) and the backward push went to the arena's middle. */
        float v = MAF(a[0]); int t = (int)(v * 166886.09375f);
        t &= 0xFFFFF; v = (float)t * 5.9921122e-06f;
        memcpy(&MK_RET, &v, 4);
        break; }
    case 0x23D:     /* Armageddon 0x2000125 (0x41300) arc setup, struct (floats): +0 start xyz, +0xC end xyz, +0x18 height of
                       the middle above the start, +0x1C ticks, +0x20 t; writes +0x24 a, +0x28 b (y = a s^2 + b s along the
                       ground distance s), +0x2C / +0x30 x / z per tick, +0x34 ground speed (Armory's launch onto the conveyor) */
    case 0x23E: {   /* Armageddon 0x2000126 (0x41430) arc position at t (t clamped to 0..ticks) -> +0x38 x, +0x3C y, +0x40 z */
        u32 r = a[0];
        if (r < 0x10000u) break;
        float *f = (float *)(uintptr_t)r;
        if (f[8] < 0.0f) f[8] = 0.0f;
        if (f[8] > f[7]) f[8] = f[7];
        if (op == 0x23D) {
            if (f[7] <= 0.0f) f[7] = 1.0f;
            float dx = f[3] - f[0], dy = f[4] - f[1], dz = f[5] - f[2];
            float D = rs_sqrtf(dx * dx + dz * dz), H = f[6];
            float A = D > 0.001f ? -4.0f * (H - dy * 0.5f) / (D * D) : 0.0f;
            f[9] = A; f[10] = D > 0.001f ? dy / D - A * D : 0.0f;
            f[11] = dx / f[7]; f[12] = dz / f[7]; f[13] = D / f[7];
            if (getenv("MKD_DBG_MKARENA")) printf("[mkarena] arc %.2f %.2f %.2f -> %.2f %.2f %.2f height %.2f ticks %.0f\n",
                                                   f[0], f[1], f[2], f[3], f[4], f[5], H, f[7]);
        } else {
            float sd = f[13] * f[8];
            f[14] = f[8] * f[11] + f[0];
            f[16] = f[8] * f[12] + f[2];
            f[15] = f[9] * sd * sd + f[10] * sd + f[1];
        }
        break; }
    case 0x23F: {   /* Armageddon 0x200015A (0xA4C30) = the fighter's whole body bursts apart (Armory's crusher, at the
                       "squish" cue): Deception's own burst (native 1457 = 0x7AB60(player block, 1, 0.3)); left out, the
                       victim stayed whole and froze under the roller */
        u32 o = a[0], pb = 0;       /* the victim object (cut-scene cue argument); 0 = the trap's latched victim */
        for (u32 q = 0; q < 2u && !pb && o >= 0x10000u; q++) {
            u32 blk = q ? 0x00621030u : 0x00620FC4u;
            if (CYU(blk + 0x5Cu) == o) pb = blk;
        }
        if (!pb) pb = g_ma_trap_vb;
        if (getenv("MKD_DBG_MKARENA")) printf("[mkarena] body burst %08X -> player block %08X\n", a[0], pb);
        if (pb && getenv("MKD_ARMORY_BURST")) ((void (*)(u32, u32, float))0x0007AB60u)(pb, 1u, 0.3f);
        break; }
    case 0x23C: {   /* Armageddon 0x200010D material-id UV scroll (see ma_uv_tick) */
        u32 id = a[0] & 0xFFFu, i;
        for (i = 0; i < g_ma_uv_n && g_ma_uv[i].id != id; i++) ;
        if (i == g_ma_uv_n) { if (i == MA_UV_N) break; g_ma_uv_n++; }
        g_ma_uv[i].id = id;
        memset(g_ma_uv[i].rec, 0, sizeof g_ma_uv[i].rec);
        g_ma_uv[i].rec[0] = MAF(a[1]); g_ma_uv[i].rec[1] = MAF(a[2]); g_ma_uv[i].rec[2] = MAF(a[3]); g_ma_uv[i].rec[3] = MAF(a[4]);
        g_ma_uv[i].rec[5 + 0] = 1.0f; g_ma_uv[i].rec[5 + 5] = 1.0f; g_ma_uv[i].rec[5 + 10] = 1.0f; g_ma_uv[i].rec[5 + 15] = 1.0f;
        break; }
    case 0x23A: {   /* after Armageddon 0x2000096 = native 925 (reaction-row override) in a trap callback. 925 gives the
                       pending reaction to the event's fighter (collision event *0x469C70 +0xC = fighter record), which is
                       the trap victim. Deception's own event fill (0x29730) treats the event's fighter as the ATTACKER
                       (0x620F70 = its object, 0x620F6C = its opponent's, 0x620F78 = its record), so for these zone hits
                       the script (game info +0x44..+0x50), bgnd_xfer_attacker (897) and 862 mode 8 ("release the
                       attacker's opponent from the arena") all worked on swapped fighters (Armory: the attacker was
                       released, the victim hit the lava-side wall). */
        u32 ev = CYU(0x00469C70u), rec = ev >= 0x10000u ? CYU(ev + 0xCu) : 0u, v = 0, at = 0;
        u32 vb = 0, ab = 0;
        for (u32 p = 0; p < 2u; p++) if (rec && rec == CYU(p ? 0x00621088u : 0x0062101Cu)) {
            v = CYU(rec + 0x30u); at = CYU(p ? 0x0062101Cu : 0x00621088u); at = at >= 0x10000u ? CYU(at + 0x30u) : 0u;
            vb = p ? 0x00621030u : 0x00620FC4u; ab = p ? 0x00620FC4u : 0x00621030u; g_ma_trap_ar = CYU(p ? 0x0062101Cu : 0x00621088u); }
        if (!v || !at) break;
        g_ma_trap_v = v; g_ma_trap_a = at; g_ma_trap_vb = vb; g_ma_trap_ab = ab;
        CYU(0x00620F64u) = vb; CYU(0x00620F68u) = ab; CYU(0x00620F6Cu) = v; CYU(0x00620F70u) = at;
        CYU(0x00620F78u) = g_ma_trap_ar;     /* Deception's event record = the attacker's (862 modes 7 / 8 act on it / its opponent) */
        { static u32 last; if (last != v) { last = v; MA_LOG("[mkarena] trap victim %08X attacker %08X\n", v, at); } }
        break; }
    case 0x235:     /* Armageddon 0x300022C (pdata +0x14): the player's body object = Deception fighter record +0x30 */
        MK_RET = a[0] >= 0x10000u ? CYU(a[0] + 0x30u) : 0u;
        break;
    case 0x233: {   /* Armageddon 0x10000DC obj_set_pos_vel (obj, vec): Deception 1559 (0x137CD0, +0xB0 velocity) and the
                       object is remembered: Armageddon moves every object by its velocity, Deception only a fighter in
                       air move, so ma_vel_tick() moves it on ticks where the game itself didn't (Prison's fan fatality) */
        if (a[0] < 0x10000u || a[1] < 0x10000u) break;
        { static int nl; if (getenv("MKD_DBG_MKARENA") && nl++ < 6) printf("[mkarena] velocity obj %08X cur %08X proc %08X p1 %08X p2 %08X flags %08X\n", a[0], CYU(0x005FE9DCu), CYU(0x005FE9C4u),
              CYU(0x00620FC4u + 0x5Cu), CYU(0x00621030u + 0x5Cu), CYU(a[0] + 8u)); }
        if (a[0] == CYU(0x005FE9DCu) && CYU(0x005FE9E0u) && !(CYU(a[0] + 8u) & 4u)) {
            /* the running fighter itself: its ground physics holds it in place, so put it in air move (native 143,
               no args) the first time; air move then moves it by +0xB0 every tick */
            ((void (*)(void))CYU(0x003F9CF0u + 4u * 142u))();
            if (getenv("MKD_DBG_MKARENA")) printf("[mkarena] velocity for the running fighter %08X: air move\n", a[0]);
        }
        ((void (*)(u32, u32))0x00137CD0u)(a[0], a[1]);
        ma_drop_steer(a[0]);
        u32 k, fr = 99;
        for (k = 0; k < 4u; k++) { if (g_mv[k].obj == a[0]) break; if (!g_mv[k].obj && fr == 99) fr = k; }
        if (k == 4u) { if (fr == 99) fr = 0; k = fr; g_mv[k].obj = a[0]; g_mv[k].tick = 0; }
        for (u32 j = 0; j < 3u; j++) g_mv[k].last[j] = CYF(a[0] + 0xA0u + 4u * j);
        g_mv[k].tick = CYU(0x0061C3F8u);
        break; }
    case 0x221:     /* Armageddon 0x2000018 (slot or 0xDDDDEEEE = arena, part id) -> r0 = the part (0 if none):
                       Armageddon 0x33E50 = Deception 0x2F410 */
        MK_RET = ((u32 (*)(u32, u32))0x0002F410u)(a[0], a[1]);
        break;
    case 0x220: {   /* register a[0] holds the module's copy of Armageddon's g_game_info: fill the fields scripts read.
                       Armageddon 0x831A40 +0x2C..+0x50 = Deception 0x620F20 + the same (arena object, floor, trap
                       victim / attacker); player 1 fields +0xB0..+0xE0 = Deception +0x20, player 2 +0xF8..+0x128 = +0x44.
                       +0..+0x2B are left alone: Armageddon's compiler also uses the block as scratch vectors. */
        u32 g = CYU(CYU(0x005FF630u) + 0x2Cu + 4u * a[0]);
        if (g < 0x10000u) break;
        static const u16 same[] = { 0x2C, 0x30, 0x34, 0x38, 0x3C, 0x40, 0x44, 0x48, 0x4C, 0x50 };
        static const u16 p1[] = { 0xB0, 0xD8, 0xDC, 0xE0 }, p2[] = { 0xF8, 0x120, 0x124, 0x128 };
        for (u32 i = 0; i < sizeof same / 2; i++) CYU(g + same[i]) = CYU(0x00620F20u + same[i]);
        if (g_ma_trap_v && (CYU(0x005FE9DCu) == g_ma_trap_v || CYU(0x005FE9DCu) == g_ma_trap_a)) {
            /* inside the trap victim's or attacker's own process: the remembered pair (op 0x23A) */
            CYU(0x00620F64u) = CYU(g + 0x44u) = g_ma_trap_vb; CYU(0x00620F68u) = CYU(g + 0x48u) = g_ma_trap_ab;
            CYU(0x00620F6Cu) = CYU(g + 0x4Cu) = g_ma_trap_v; CYU(0x00620F70u) = CYU(g + 0x50u) = g_ma_trap_a;
            CYU(0x00620F78u) = g_ma_trap_ar;
        }
        CYU(g + 0x1Cu) = CYU(0x00620F3Cu);   /* current level index (Deception 0x620F3C, set by the level swap 0x2D3D9 as
                                                Armageddon's 0x831A5C): Bell Tower's spike fatality needs level 1 */
        for (u32 i = 0; i < 4; i++) { CYU(g + p1[i]) = CYU(0x00620F40u + p1[i]); CYU(g + p2[i]) = CYU(0x00620F64u + p2[i]); }
        /* a cut-scene cue (mkanis.inc.c) gets the trap victim as argument (frame word 3, task +0x1A4), as
           Armageddon's scene player starts it: Prison's nis_play_victim_*_sound compare each player's +0x34 with it
           to pick whose voice plays */
        if (g_mn_cue_victim) {    /* the started task runs at the next process pass: the first one to get here takes it */
            u32 t = CYU(0x005FF630u);
            u32 fr = t ? CYU(t + 0x1A4u) : 0;     /* the task's argument frame (core op 4 reads it) */
            if (fr > 0x10000u && !CYU(fr + 12u) && CYU(0x005FF3D4u) == g_mn_cue_task) { CYU(fr + 12u) = g_mn_cue_victim; g_mn_cue_victim = 0; }
        }
        { static u32 lv = 0xFFFFFFFFu;
          if (CYU(g + 0x1Cu) != lv) { lv = CYU(g + 0x1Cu); MA_LOG("[mkarena] game info: level %u\n", lv); } }
        break; }
    default: MA_LOG("[mkarena] op 0x%x not handled\n", op); break;
    }
}

/* objects an arena script gave a velocity (host op 0x233) */
/* Armageddon 0x200010D (sobj, du, dv, du2, dv2, slot): MatFX UV scroll of every material whose MK id (material ext
 * word 0 & 0xFFF, Armageddon 0x1BAA40) is `sobj`, not of a part like Deception 774 (Armory's roller belts 0xB5-0xB9).
 * Host op 0x23C keeps a matrix per id, moved each tick like 0x1BCFC0 does, and hands it to the same material ->
 * matrix table the MatFX scrolls use (g_uvmx, recomp_host.c); materials are looked up again every tick. */
static void ma_uv_tick(void) {
    u32 obj = CYU(0x00620F4Cu), fr = g_bridge ? g_bridge->frame_seq : 0u;
    if (!obj || !g_ma_uv_n) return;
    float dt = CYF(0x0061C3F0u);
    u32 offf = CYU(0x003F5E04u);
    for (u32 i = 0; i < g_ma_uv_n; i++) {
        float *m = g_ma_uv[i].rec + 5;
        m[12] += g_ma_uv[i].rec[0] * dt; m[13] += g_ma_uv[i].rec[1] * dt;
        if (m[12] > 1.0f || m[12] < -1.0f) m[12] -= (float)(int)m[12];
        if (m[13] > 1.0f || m[13] < -1.0f) m[13] -= (float)(int)m[13];
    }
    for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
        u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
        for (u32 l = clump ? CYU(end) : end; l != end && k < 1024u; l = CYU(l), k++) {
            u32 geo = CYU(l - 0x40u + 0x18u);
            if (!geo) continue;
            u32 cnt = CYU(geo + 0x24u), list = CYU(geo + 0x20u);
            for (u32 q = 0; q < cnt && q < 64u; q++) {
                u32 mat = CYU(list + 4u * q);
                if (!mat) continue;
                u32 id = CYU(mat + offf) & 0xFFFu;
                for (u32 i = 0; i < g_ma_uv_n; i++) {
                    if (g_ma_uv[i].id != id) continue;
                    u32 j;
                    for (j = 0; j < UVMX_N && g_uvmx[j].mat != mat; j++) ;
                    if (j == UVMX_N) {
                        for (j = 0; j < UVMX_N && g_uvmx[j].mat && fr - g_uvmx[j].seen < 120u; j++) ;
                        if (j == UVMX_N) break;
                        if (getenv("MKD_DBG_MKARENA")) printf("[mkarena] uv scroll id %X material %08X %s speed %g %g\n", id, mat,
                                                               CYU(mat) ? (const char *)(CYU(mat) + 0x10u) : "-", g_ma_uv[i].rec[0], g_ma_uv[i].rec[1]);
                    }
                    g_uvmx[j].mat = mat; g_uvmx[j].m = g_ma_uv[i].rec + 5; g_uvmx[j].seen = fr;
                }
            }
        }
    }
}
static void ma_vel_tick(int active) {
    if (active && g_bridge && (g_bridge->frame_seq % (getenv("MKD_DBG_MAPOS") && getenv("MKD_DBG_MAPOS")[0] == '1' ? 10u : 2u)) == 0u && getenv("MKD_DBG_MAPOS")) {   /* test aid: both fighters every 10 frames */
        u32 o1 = CYU(0x00620FC4u + 0x5Cu), o2 = CYU(0x00621030u + 0x5Cu);
        if (o1 >= 0x10000u && o2 >= 0x10000u)
            printf("[mapos] f=%u P1 %.2f %.2f %.2f yaw %.2f  P2 %.2f %.2f %.2f yaw %.2f vel %.3f %.3f\n", g_bridge->frame_seq, CYF(o1 + 0xA0u), CYF(o1 + 0xA4u), CYF(o1 + 0xA8u), CYF(o1 + 0xD4u),
                   CYF(o2 + 0xA0u), CYF(o2 + 0xA4u), CYF(o2 + 0xA8u), CYF(o2 + 0xD4u), CYF(o2 + 0xB0u), CYF(o2 + 0xB8u));
    }
    {   /* test aid MKD_DBG_DZONES=<frame>: the game's hazard-zone table 0x622280 (24 x 0x2C) once at that frame */
        static int f = -2; if (f == -2) { const char *e = getenv("MKD_DBG_DZONES"); f = -1; if (e) { f = 0; while (*e >= '0' && *e <= '9') f = f * 10 + (*e++ - '0'); } }
        if (f >= 0 && g_bridge && g_bridge->frame_seq >= (u32)f)
            for (u32 i = 0, once = (f = -1, printf("[dzone] table at frame %u (selected %u)\n", g_bridge->frame_seq, CYU(0x00469D34u)), 1); once && i < 24u; i++) {
                u32 z = 0x00622280u + i * 0x2Cu, any = 0;
                for (u32 k = 0; k < 0x2Cu; k += 4u) any |= CYU(z + k);
                if (!any) continue;
                printf("[dzone] %u: shape %u id %X size %.2f w/r %.2f d %.2f ang %.2f at %.2f %.2f %.2f vol %08X func %u\n", i,
                       CYU(z), CYU(z + 4u), CYF(z + 8u), CYF(z + 0xCu), CYF(z + 0x10u), CYF(z + 0x14u),
                       CYF(z + 0x18u), CYF(z + 0x1Cu), CYF(z + 0x20u), CYU(z + 0x24u), CYU(z + 0x28u));
            }
    }
    {   /* test aid MKD_DBG_OBJPOS=<hex object>: its position / flags every 10 frames */
        static u32 w = 1; if (w == 1) { const char *e = getenv("MKD_DBG_OBJPOS"); w = 0; while (e && *e) { char c = *e++; w = w * 16u + (u32)(c <= '9' ? c - '0' : (c | 32) - 'a' + 10); } }
        if (w && g_bridge && !(g_bridge->frame_seq % 10u))
            printf("[objpos] f=%u %08X at %.2f %.2f %.2f vel %.3f %.3f %.3f flags %08X %08X\n", g_bridge->frame_seq, w,
                   CYF(w + 0xA0u), CYF(w + 0xA4u), CYF(w + 0xA8u), CYF(w + 0xB0u), CYF(w + 0xB4u), CYF(w + 0xB8u), CYU(w + 8u), CYU(w + 0xCu));
        static u32 vis, dumped;
        if (w && g_bridge && !dumped) { if (g_bridge->frame_seq > 5000u && MA_IS_OBJ(w) && !(CYU(w + 8u) & 0x40000u) && CYF(w + 0xA4u) > -5.0f) { if (++vis == 30u) { dumped = 1; g_dbg3d_force = g_bridge->frame_seq + 1u;
            printf("[objpos] draw dump of frame %u\n", g_bridge->frame_seq + 1u); } } else vis = 0; }
    }
    for (u32 k = 0; k < 4u; k++) {
        u32 o = g_mv[k].obj;
        if (!o) continue;
        if (!active || !MA_IS_OBJ(o)) { g_mv[k].obj = 0; continue; }
        u32 t = CYU(0x0061C3F8u);
        if (t == g_mv[k].tick) continue;            /* paused / same tick */
        g_mv[k].tick = t;
        float *p = (float *)(uintptr_t)(o + 0xA0u), *v = (float *)(uintptr_t)(o + 0xB0u);
        if (v[0] == 0.f && v[1] == 0.f && v[2] == 0.f) { g_mv[k].obj = 0; continue; }
        if (p[0] == g_mv[k].last[0] && p[1] == g_mv[k].last[1] && p[2] == g_mv[k].last[2]) {   /* the game didn't move it */
            p[0] += v[0]; p[1] += v[1]; p[2] += v[2];
            CYU(o + 8u) |= 1u;
        }
        for (u32 j = 0; j < 3u; j++) g_mv[k].last[j] = p[j];
    }
}

/* every arena tick while a custom arena is loaded (active) or after it (cleanup) */
static void ma_tick(int active) {
    ma_vel_tick(active);
    if (active) ma_uv_tick();
    {   /* the arena's own anims (ids 3000 + k, table 0x6221E0): the stage loader (0x25259 -> 0x22A50) only loads them
           when the arena data record *0x620F2C names the section in word 38 (+0x98) at that point, which a mod arena's
           record isn't yet: load them here once per arena (same call, group 0x2001E) */
        static u32 done_for;
        u32 d = CYU(0x00620F2Cu);
        if (!active) done_for = 0;
        else if (d && d != done_for && CYU(d + 0x98u) >= 0x10000u) {
            u32 any = 0;
            for (u32 i = 0; i < 33u; i++) any |= CYU(0x006221E0u + 4u * i);
            done_for = d;
            if (!any) {
                u32 n = ar_bgnd_fill(CYU(0x00620F38u));
                MA_LOG("[mkarena] arena anims %s: %u loaded\n", (const char *)(uintptr_t)CYU(d + 0x98u), n);
            }
        }
    }
    {   /* MKD_DBG_VECS="addr,addr,...": print 3 floats at each address every 10 frames (debug aid) */
        static u32 va[8], nv = 99, fc;
        if (nv == 99) { nv = 0; fc = 0; const char *e = getenv("MKD_DBG_VECS"); while (e && *e && nv < 8u) { u32 v = 0; for (; (*e >= '0' && *e <= '9') || ((*e | 32) >= 'a' && (*e | 32) <= 'f'); e++) v = v * 16u + (u32)(*e <= '9' ? *e - '0' : (*e | 32) - 'a' + 10); va[nv++] = v; if (*e) e++; } }
        if (getenv("MKD_DBG_CAMPOS") && !(fc % 30u) && CYU(0x006217F8u) && CYU(0x00620FC4u + 0x5Cu) && CYU(0x00621030u + 0x5Cu)) {
            u32 c = CYU(0x006217F8u);
            printf("[campos] fn %08X mode %u/%u f=%u cam %.2f %.2f %.2f p1 %.2f %.2f %.2f p2 %.2f %.2f %.2f flags %08X %08X\n", CYU(0x0046B8A8u) ? CYU(CYU(0x0046B8A8u) + 0x30u) : 0u, CYU(0x00621700u), CYU(0x00621704u), fc, CYF(c + 0xA0u), CYF(c + 0xA4u), CYF(c + 0xA8u),
                   CYF(CYU(0x00620FC4u + 0x5Cu) + 0xA0u), CYF(CYU(0x00620FC4u + 0x5Cu) + 0xA4u), CYF(CYU(0x00620FC4u + 0x5Cu) + 0xA8u), CYF(CYU(0x00621030u + 0x5Cu) + 0xA0u), CYF(CYU(0x00621030u + 0x5Cu) + 0xA4u), CYF(CYU(0x00621030u + 0x5Cu) + 0xA8u),
                   CYU(CYU(0x00620FC4u + 0x5Cu) + 8u), CYU(0x00620F20u));
        }
        fc++;
        if (getenv("MKD_DBG_CBLIST") && !(fc % 500u))       /* the registered collision callbacks (0x6226A0, 8 entries) */
            for (u32 i = 0; i < 8u; i++) for (u32 e = CYU(0x006226A0u + 4u * i), k = 0; e >= 0x10000u && k < 16u; e = CYU(e + 4u), k++) { u32 r = CYU(e);
                if (r >= 0x10000u) printf("[cblist] %u rec %08X: id %X type %X mode %u func %u +14 %X +18 %X\n", i, r, CYU(r + 4u), CYU(r + 8u), CYU(r + 12u), CYU(r + 16u), CYU(r + 20u), CYU(r + 24u)); }
            if (0) for (u32 i = 0; i < 8u; i++) { u32 e = CYU(0x006226A0u + 4u * i); if (e >= 0x10000u) printf("[cblist] %u %08X: %08X %08X %08X %08X %08X %08X %08X %08X\n", i, e,
                CYU(e), CYU(e + 4u), CYU(e + 8u), CYU(e + 12u), CYU(e + 16u), CYU(e + 20u), CYU(e + 24u), CYU(e + 28u)); }
        if (nv && !(fc % 10u)) { printf("[vecs] f=%u", fc); for (u32 i = 0; i < nv; i++) printf(" %08X=(%.2f %.2f %.2f | %08X %08X %08X)", va[i], CYF(va[i]), CYF(va[i] + 4u), CYF(va[i] + 8u), CYU(va[i]), CYU(va[i] + 4u), CYU(va[i] + 8u)); printf("\n"); }
    }
    static int pinfo;   /* MKD_DBG_PINFO=1: P1 / P2 pdata (fighter record) and its player-info block, once in a fight */
    static int pwait;
    if (!pinfo && getenv("MKD_DBG_PINFO") && CYU(0x0062101Cu) && CYU(0x0062108Cu) && ++pwait > 300) {
        pinfo = 1;
        for (u32 z = 0; z < 24u; z++) {      /* Deception's danger-zone table (natives 735-744) */
            u32 b = 0x00622280u + 0x2Cu * z;
            dprintf(2, "[pinfo] zone %u: shape %u id %X size %X w %.2f d %.2f ang %.3f c %.2f %.2f %.2f vol %08X func %u\n", z,
                    CYU(b), CYU(b + 4u), CYU(b + 8u), CYF(b + 0xCu), CYF(b + 0x10u), CYF(b + 0x14u), CYF(b + 0x18u),
                    CYF(b + 0x1Cu), CYF(b + 0x20u), CYU(b + 0x24u), CYU(b + 0x28u));
        }
        for (int p = 0; p < 2; p++) {
            u32 rec = CYU(p ? 0x00621088u : 0x0062101Cu), inf = CYU(rec + 0x18u);
            dprintf(2, "[pinfo] P%d rec %08X skel %08X block %08X info %08X  rec+0x10..0x1C: %08X %08X %08X %08X\n", p + 1, rec,
                    CYU(p ? 0x0062108Cu : 0x00621020u), p ? 0x00621030u : 0x00620FC4u, inf,
                    CYU(rec + 0x10u), CYU(rec + 0x14u), CYU(rec + 0x18u), CYU(rec + 0x1Cu));
            if (inf > 0xFFFFu)
                for (u32 o = 0; o < 0x70u; o += 0x10u)
                    dprintf(2, "[pinfo]   info+%02X: %08X %08X %08X %08X\n", o, CYU(inf + o), CYU(inf + o + 4u), CYU(inf + o + 8u), CYU(inf + o + 12u));
        }
    }
    if (!active) { if (g_ma_ngrp > 0 || g_ma_snd[0].used) ma_reset(); g_ma_ngrp = -1; return; }
    float cam[3], f[3];
    if (!ma_camera(cam, f)) return;
    int near_mid = cam[0] * cam[0] + cam[1] * cam[1] + cam[2] * cam[2] < g_ma_r2;
    for (int i = 0; i < g_ma_ngrp; i++) {
        MaGroup *g = &g_ma_grp[i];
        if (!g->used) continue;
        int hide;
        if (near_mid) hide = 0;
        else if (g->plane) hide = g->n[0] * (cam[0] - g->p[0]) + g->n[1] * (cam[1] - g->p[1]) + g->n[2] * (cam[2] - g->p[2]) < 0.0f;
        else hide = g->n[0] * f[0] + g->n[1] * f[1] + g->n[2] * f[2] >= g->d;
        if (hide != g->hidden) {
            ma_group_set(g, hide);
            MA_LOG("[mkarena] hider group %d %s (parts", i, hide ? "hides" : "shows");
            for (u32 k = 0; k < g->nhide; k++) MA_LOG(" %X", g->hide[k].id);
            if (g->nshow) { MA_LOG(" / other way"); for (u32 k = 0; k < g->nshow; k++) MA_LOG(" %X", g->show[k].id); }
            MA_LOG(")\n");
        }
    }
    for (int i = 0; i < 24; i++) {
        MaSnd *s = &g_ma_snd[i];
        if (!s->used) continue;
        float v = ma_snd_gain(s, cam);
        if (v - s->vol > 0.03f || s->vol - v > 0.03f) { s->vol = v; ma_snd_vol(s, v); }
    }
}


/* Armageddon arenas load extra models into object slots 0-20; Deception's table 0x6226C0 has 15 (loader 0x2DF90
   refuses slot >= 15, cleanup 0x256F0 frees 15). Move it to a 32-entry copy: every absolute reference to the table
   in the code (70, checked before patching) and both bounds. */
static void ma_guard_active(void);
static void ma_guard_obj(void);
static void ma_guard_fx(void);
static void ma_guard_pblk(void);
#define MA_SLOTS 32u
static u32 g_ma_act_orig[1701];
/* Every native wrapped below is for the imported (mod) arenas only. ma_hook() remembers the game's own function and
   ma_arena_mode() puts the game's own functions back while a built-in arena (or no arena) is loaded, so Deception's
   own arenas, traps and hazards run exactly the game's code. A native wrapped twice keeps ONE saved game function
   (the old code saved the first wrapper as 1559's "original": endless recursion, crash in every arena using it). */
static u32 g_ma_game[1701], g_ma_ours[1701], g_ma_list[160], g_ma_nlist;
static int g_ma_on;                        /* the wrappers are in the native table */
static void ma_hook(u32 n, void *fn) {
    u32 *s = (u32 *)(uintptr_t)(0x003F9CF0u + 4u * (n - 1u));
    if (!g_ma_game[n]) { g_ma_game[n] = *s; if (g_ma_nlist < 160u) g_ma_list[g_ma_nlist++] = n; }
    g_ma_act_orig[n] = g_ma_game[n];
    g_ma_ours[n] = (u32)(uintptr_t)fn;
    *s = g_ma_on ? g_ma_ours[n] : g_ma_game[n];
}
static void ma_arena_mode(int mod) {
    g_ma_trap_v = g_ma_trap_a = g_ma_trap_vb = g_ma_trap_ab = g_ma_trap_ar = 0; g_ma_uv_n = 0;
    mod = mod != 0;
    if (mod == g_ma_on) return;
    g_ma_on = mod;
    for (u32 i = 0; i < g_ma_nlist; i++) {
        u32 n = g_ma_list[i];
        CYU(0x003F9CF0u + 4u * (n - 1u)) = mod ? g_ma_ours[n] : g_ma_game[n];
    }
    if (getenv("MKD_DBG_MKARENA")) dprintf(2, "[mkarena] %u arena natives: %s\n", g_ma_nlist, mod ? "mod arena wrappers" : "game's own");
}
static u32 *g_ma_slot_tab;                 /* the moved object slot table */
static void ma_n810(void);
static u32 ar_group_now(void);             /* arena.inc.c: pack group of the loaded arena */
static void ma_grow_slots(void) {
    static int done;
    if (done) return;
    done = 1;
    u32 *t = (u32 *)game_alloc(MA_SLOTS * 4u, 16u);
    g_ma_slot_tab = t;
    ma_hook(810, (void *)ma_n810);   /* before any startup */
    for (u32 i = 0; i < MA_SLOTS; i++) t[i] = i < 15u ? CYU(0x006226C0u + 4u * i) : 0u;
    /* every reference INTO the table too: Beetle Lair's own code reads slots 1-5, 7 and 8 directly (0x6226C4 ..
       0x6226E0, 64 refs in 0x35000-0x37000); moving only the 70 refs to its start left those reading the old,
       empty table (user crash Dec 31: SIGSEGV 0x13D7E9 from Beetle Lair's startup 0x35457, slot 1 = NULL) */
    u32 n = 0, inner = 0;
    for (u32 a = 0x00011000u; a < 0x00100000u; a++) {
        u32 v = CYU(a);
        if (v == 0x006226C0u) { CYU(a) = (u32)(uintptr_t)t; n++; a += 3u; }
        else if (v > 0x006226C0u && v < 0x006226FCu && !(v & 3u)) { CYU(a) = (u32)(uintptr_t)t + (v - 0x006226C0u); inner++; a += 3u; }
    }
    if (getenv("MKD_DBG_MKARENA")) dprintf(2, "[mkarena] object slots: %u refs to the table, %u into it\n", n, inner);
    u8 *b1 = (u8 *)0x0002590Du, *b2 = (u8 *)0x0002DF9Cu;
    if (*b1 == 0x0F && *b2 == 0x0F && n == 70u) { *b1 = (u8)MA_SLOTS; *b2 = (u8)MA_SLOTS; }
    else dprintf(2, "[mkarena] object slot table: %u refs, bounds %02X %02X (not changed)\n", n, *b1, *b2);
    if (getenv("MKD_DBG_MKARENA")) dprintf(2, "[mkarena] object slots: %u refs moved to %p\n", n, (void *)t);
    /* 0x130520 (clear object flag 0x40000) is called by 0x2F410 on an object slot BEFORE its NULL check; Armageddon
       scripts name slots their unported systems (breakables) fill: make it skip NULL */
    static const u8 old_b[] = { 0x55, 0x8B, 0xEC, 0x8B, 0x45, 0x08, 0x8B, 0x48, 0x08, 0x81, 0xE1, 0xFF, 0xFF, 0xFB, 0xFF };
    static const u8 new_b[] = { 0x55, 0x8B, 0xEC, 0x8B, 0x45, 0x08, 0x85, 0xC0, 0x74, 0x07,
                                0x81, 0x60, 0x08, 0xFF, 0xFF, 0xFB, 0xFF, 0x5D, 0xC3 };
    if (!memcmp((void *)0x00130520u, old_b, sizeof old_b)) memcpy((void *)0x00130520u, new_b, sizeof new_b);
    /* 0x130500 (set flag 0x40000, native 1377) on an empty slot (bgnd_fetch_obj of it gives 0): same guard */
    static const u8 old_s[] = { 0x55, 0x8B, 0xEC, 0x8B, 0x45, 0x08, 0x8B, 0x48, 0x08, 0x81, 0xC9, 0x00, 0x00, 0x04, 0x00 };
    static const u8 new_s[] = { 0x55, 0x8B, 0xEC, 0x8B, 0x45, 0x08, 0x85, 0xC0, 0x74, 0x07,
                                0x81, 0x48, 0x08, 0x00, 0x00, 0x04, 0x00, 0x5D, 0xC3 };
    if (!memcmp((void *)0x00130500u, old_s, sizeof old_s)) memcpy((void *)0x00130500u, new_s, sizeof new_s);
    ma_guard_active();
    ma_guard_obj();
    ma_guard_fx();
    ma_guard_pblk();
}


/* Deception natives working on the "active part" (0x469C68, set by native 931 from an object slot) dereference it
   without a check; Armageddon's scripts select parts of objects their unported systems would have made (Prison's
   breakables in slot 0x11), and Armageddon's code skips an empty one. These wrappers do the same. */
#define MA_G(n) static void ma_act_##n(void) { if (CYU(0x00469C68u)) ((void (*)(void))g_ma_act_orig[n])(); }
MA_G(848)
MA_G(849)
MA_G(850)
MA_G(851)
MA_G(857)
MA_G(868)
MA_G(869)
MA_G(870)
MA_G(871)
MA_G(872)
MA_G(875)
MA_G(878)
MA_G(903)
MA_G(933)
MA_G(935)
MA_G(972)
MA_G(973)
MA_G(974)
MA_G(1024)
MA_G(1052)
#undef MA_G
static void ma_guard_active(void) {
    static int done;
    if (done) return;
    done = 1;
#define MA_G(n) ma_hook(n, (void *)ma_act_##n);
MA_G(848)
MA_G(849)
MA_G(850)
MA_G(851)
MA_G(857)
MA_G(868)
MA_G(869)
MA_G(870)
MA_G(871)
MA_G(872)
MA_G(875)
MA_G(878)
MA_G(903)
MA_G(933)
MA_G(935)
MA_G(972)
MA_G(973)
MA_G(974)
MA_G(1024)
MA_G(1052)
#undef MA_G
}


/* obj_* / sobj_* natives 1521-1535 hide / unhide obj / sobj 1377-1380 and the obj_*_vel / matrix natives (1558-1561, 1568, 1570-1573, 1585, set_obj / gravity / destroy / pebble natives 1292-1315) take the object as arg 0 and dereference it unchecked; Armageddon arena scripts
   look up parts our models don't have (Armory's part 0xFA) and Armageddon's versions skip NULL. Same here. */
static u32 g_ma_pblk_orig[1701];
#define MA_P(n) static void ma_pblk_##n(void) { u32 *a = (u32 *)(uintptr_t)(CYU(0x005FF46Cu) + 4u); \
    if (*a == 0x00620FC4u + 0x28u || *a == 0x00621030u + 0x28u) *a -= 0x28u; ((void (*)(void))g_ma_pblk_orig[n])(); }
MA_P(1408)
MA_P(1409)
MA_P(1410)
MA_P(1411)
#undef MA_P
static void ma_guard_pblk(void) {
#define MA_P(n) ma_hook(n, (void *)ma_pblk_##n); g_ma_pblk_orig[n] = g_ma_game[n];
    MA_P(1408) MA_P(1409) MA_P(1410) MA_P(1411)
#undef MA_P
}
#define MA_O(n) static void ma_obj_##n(void) { if (MA_IS_OBJ(CYU(CYU(0x005FF46Cu) + 4u))) ((void (*)(void))g_ma_act_orig[n])(); }
MA_O(103)       /* set_obj_flag: Prison's intro_cam_begin flags its Sektor figures, absent outside Konquest */
MA_O(1521)
MA_O(1522)
MA_O(1523)
MA_O(1524)
MA_O(1525)
MA_O(1526)
static void ma_obj_1527(void) {
    u32 a = CYU(0x005FF46Cu), part = CYU(a + 4u), v = CYU(a + 8u);
    if (!MA_IS_OBJ(part)) return;
    { static u32 n; if (n < 40u && MA_IS_OBJ(v)) { n++; MA_LOG("[mkarena] part %X set to %.2f %.2f %.2f\n", CYU(part + 0xCu) & 0xFFFu, CYF(v), CYF(v + 4u), CYF(v + 8u)); } }
    ((void (*)(void))g_ma_act_orig[1527])();
}
/* 1528 get a part's position = its +0x30, which only 1527 (set, flag 1) fills. Armageddon's parts start at their model
   position; here an unset part read 0, so Bell Tower's bell transition (get_big_bell_pos, then set it + an offset)
   moved the big bell to the world origin (it vanished) and aimed its camera under the middle floor. Unset parts
   answer with their frame's position (part +0x14 atomic, atomic +4 frame, frame +0x40 = position in the model). */
static void ma_obj_1528(void) {
    u32 a = CYU(0x005FF46Cu), part = CYU(a + 4u), out = CYU(a + 8u);
    if (!MA_IS_OBJ(part)) return;
    u32 at = CYU(part + 0x14u), fr = MA_IS_OBJ(at) ? CYU(at + 4u) : 0u;
    if (!(CYU(part + 8u) & 1u) && MA_IS_OBJ(fr) && MA_IS_OBJ(out)) {
        CYF(out) = CYF(fr + 0x40u); CYF(out + 4u) = CYF(fr + 0x44u); CYF(out + 8u) = CYF(fr + 0x48u);
        return;
    }
    ((void (*)(void))g_ma_act_orig[1528])();
}
MA_O(1529)
MA_O(1530)
MA_O(1531)
MA_O(1532)
MA_O(1533)
MA_O(1534)
MA_O(1535)
MA_O(1377)
MA_O(1378)
MA_O(1379)
MA_O(1380)
MA_O(1558)
MA_O(1559)
MA_O(1560)
MA_O(1561)
MA_O(1568)
MA_O(1570)
MA_O(1571)
MA_O(1572)
MA_O(1573)
MA_O(1585)
MA_O(1294)
MA_O(1299)
MA_O(1300)
MA_O(1301)
MA_O(1302)
MA_O(1309)
MA_O(1310)
MA_O(1311)
MA_O(1312)
MA_O(1313)
MA_O(1314)
#undef MA_O
static void ma_guard_obj(void) {
    static int done;
    if (done) return;
    done = 1;
#define MA_O(n) ma_hook(n, (void *)ma_obj_##n);
MA_O(103)       /* set_obj_flag: Prison's intro_cam_begin flags its Sektor figures, absent outside Konquest */
MA_O(1521)
MA_O(1522)
MA_O(1523)
MA_O(1524)
MA_O(1525)
MA_O(1526)
MA_O(1527)
MA_O(1528)
MA_O(1529)
MA_O(1530)
MA_O(1531)
MA_O(1532)
MA_O(1533)
MA_O(1534)
MA_O(1535)
MA_O(1377)
MA_O(1378)
MA_O(1379)
MA_O(1380)
MA_O(1558)
MA_O(1559)
MA_O(1560)
MA_O(1561)
MA_O(1568)
MA_O(1570)
MA_O(1571)
MA_O(1572)
MA_O(1573)
MA_O(1585)
MA_O(1294)
MA_O(1299)
MA_O(1300)
MA_O(1301)
MA_O(1302)
MA_O(1309)
MA_O(1310)
MA_O(1311)
MA_O(1312)
MA_O(1313)
MA_O(1314)
#undef MA_O
}

/* 985 / 986 bgnd_launch_fx_at_bid_of_mkobj / bgnd_pfxhandle_spawn_at_bid (effect name, object, bone): object = arg 1.
   Armageddon scripts pass objects their unported systems made (Wastelands' catapult stones): skip, r0 = 0. */
static void ma_fx985(void) { if (MA_IS_OBJ(CYU(CYU(0x005FF46Cu) + 8u))) ((void (*)(void))g_ma_act_orig[985])(); }
static void ma_fx986(void) {
    if (MA_IS_OBJ(CYU(CYU(0x005FF46Cu) + 8u))) ((void (*)(void))g_ma_act_orig[986])();
    else CYU(CYU(0x005FF630u) + 0x2Cu) = 0;
}
/* 810 bgnd_preload_model(name, slot) = 0x2DF90, which looks for the model in pack group 0x2001E only. A mod arena's
   own pack can sit in another group, so Bell Tower's BTW_EXTRAS (slot 18) never loaded: its bell scripts then read
   position 0 and the bell transition camera went under the middle floor (the user saw the bell vanish). On a miss
   load it from the arena's own group, set up as 0x2DF90 does. */
static void ma_n810(void) {
    ((void (*)(void))g_ma_act_orig[810])();
    u32 *r0 = (u32 *)(uintptr_t)(CYU(0x005FF630u) + 0x2Cu), slot = CYU(CYU(0x005FF46Cu) + 8u), grp = ar_group_now();
    MA_LOG("[mkarena] preload slot %u: game gave %08X (arena group %X)\n", slot, *r0, grp);
    if (*r0 || !g_ma_slot_tab || slot >= MA_SLOTS || !grp) return;
    const char *name = (const char *)(uintptr_t)((u32 (*)(u32))0x0012C5A0u)(1u);
    u32 obj = 0, n = ((u32 (*)(u32, u32))0x001B28E0u)(grp, 0u);
    for (u32 k = n; k > 0u && !obj; k--) {
        u32 pk = ((u32 (*)(u32, u32))0x001B29F0u)(grp, k);
        int i = pk ? ((int (*)(u32, const char *, u32))0x00022ED0u)(pk, name, 0u) : -1;
        if (i >= 0) obj = ((u32 (*)(u32, u32, u32))0x00022C50u)(pk, (u32)i, 0xC000u + slot);
    }
    if (!obj) { MA_LOG("[mkarena] preload %s (slot %u): not in group %X either\n", name ? name : "?", slot, grp); return; }
    CYF(obj + 0xA0u) = CYF(obj + 0xA4u) = CYF(obj + 0xA8u) = 0.0f;
    CYU(obj + 0x2Cu) = 1u;
    ((void (*)(u32))0x00133E50u)(obj);
    ((void (*)(u32))0x00130500u)(obj);
    ((void (*)(u32))0x00130A10u)(obj);
    if (CYU(0x00620F4Cu)) ((void (*)(u32, u32))0x0013DC00u)(obj, CYU(0x00620F4Cu) + 0x28u);
    g_ma_slot_tab[slot] = obj;
    *r0 = obj;
    MA_LOG("[mkarena] preload %s into slot %u from group %X\n", name ? name : "?", slot, grp);
}
/* 914 bgnd_current_rx_set_info(4, row as float): Armageddon's arena reaction slot k = row 0x165 + k. Hell computes it at
   run time (0x165 + nearest rock tooth, int_to_float), so the converter can't remap it: done here (as kind_arow). */
static void ma_dbg862(void) {
    u32 a = CYU(0x005FF46Cu);
    MA_LOG("[mkarena] 862 mode %u: 620F78 %08X cur %08X\n", CYU(a + 4u), CYU(0x00620F78u), CYU(0x005FE9DCu));
    ((void (*)(void))g_ma_act_orig[862])();
}
static void ma_dbg913(void) {
    u32 a = CYU(0x005FF46Cu), k = CYU(a + 4u);
    ((void (*)(void))g_ma_act_orig[913])();
    u32 t = CYU(0x005FF630u); u32 r = t ? CYU(t + 0x2Cu) : 0; float f; memcpy(&f, &r, 4);
    MA_LOG("[mkarena] 913(%u) -> %08X (%.1f) cur %08X\n", k, r, f, CYU(0x005FE9DCu));
}
static void ma_rx914(void) {
    u32 a = CYU(0x005FF46Cu);
    if (CYU(a + 4u) == 4u) {
        u32 w = CYU(a + 8u); float f; memcpy(&f, &w, 4);
        if (f >= 357.f && f < 382.f && f == (float)(int)f) {
            int k = (int)f - 0x165; float g = (float)(k < 8 ? 0xE6 + k : 0xBE0 + k - 8);
            memcpy(&w, &g, 4); CYU(a + 8u) = w;
        }
    }
    { u32 w = CYU(a + 8u); float f; memcpy(&f, &w, 4);
      if (CYU(a + 4u) == 4u) MA_LOG("[mkarena] rx914 row %.0f: cur %08X p1 %08X p2 %08X\n", f, CYU(0x005FE9DCu), CYU(0x00620FC4u + 0x5Cu), CYU(0x00621030u + 0x5Cu)); }
    ((void (*)(void))g_ma_act_orig[914])();
}
/* Level drops of own-script arenas (Bell Tower's floor holes): Armageddon's floors are collision meshes with holes, so
   a victim steered down with obj_set_pos_vel (Deception 1559) between bgnd_level_transition_start / _end (1336 /
   1337) falls through. Deception's fighters have a ground height instead: arenas with "drop_floors =" get no ground
   for a fighter steered during a transition, and at the end the floor he is on (the level's too when it is lower). */
static u32 ar_drop_floors(float *f);   /* arena.inc.c: the current arena's drop_floors, count */
static u32 ar_skel(int p);
static int ma_drop_arena(void) { float f[6]; return ar_drop_floors(f) != 0; }
static void ma_n1336(void) {
    ((void (*)(void))g_ma_act_orig[1336])();
    if (ma_drop_arena()) { g_mdrop.on = 1; g_mdrop.mark[0] = g_mdrop.mark[1] = 0; MA_LOG("[drop] level transition starts\n"); }
}
static void ma_drop_steer(u32 obj) {
    if (!g_mdrop.on) return;
    for (int p = 0; p < 2; p++)
        if (obj && obj == ar_skel(p) && !g_mdrop.mark[p]) {
            g_mdrop.mark[p] = 1;
            ((void (*)(int, float))0x00026BA0u)(p, -1000.0f);
            MA_LOG("[drop] P%d steered: no ground until the transition ends\n", p + 1);
        }
}
static void ma_obj_1559(void);
static void ma_n1559(void) {                 /* replaces the object guard ma_obj_1559 in the table, and calls it */
    u32 obj = CYU(CYU(0x005FF46Cu) + 4u);
    ma_obj_1559();
    ma_drop_steer(obj);
}
static void ma_n1337(void) {
    if (g_mdrop.on) {
        float dfl[6]; u32 nd = ar_drop_floors(dfl);
        for (int p = 0; p < 2 && nd; p++) {
            u32 v = ar_skel((u32)p);
            if (!g_mdrop.mark[p] || !v) continue;
            float y = CYF(v + 0xA4u), best = dfl[0];
            int have = 0;
            for (u32 i = 0; i < nd; i++) if (dfl[i] <= y + 0.6f && (!have || dfl[i] > best)) { best = dfl[i]; have = 1; }
            if (!have) for (u32 i = 0; i < nd; i++) if (dfl[i] < best) best = dfl[i];
            if (best < CYF(0x00620F54u) - 0.5f) ((void (*)(float))0x0002D020u)(best);   /* level floor, camera floor, both grounds */
            ((void (*)(int, float))0x00026BA0u)(p, best);
            MA_LOG("[drop] P%d lands on floor %.2f (y %.2f)\n", p + 1, best, y);
        }
        g_mdrop.on = 0;
    }
    ((void (*)(void))g_ma_act_orig[1337])();
}
/* Native 828 bgnd_sobj_cam_frustum_test_into_transparent(sobj, scale, offset) registers the part in a fixed pool of 37
 * records (0x56DD0: counter 0x469E80, records 0x469E90 + 0xB0 * i, part's object at +0x90), cleared only at stage
 * load, and 0x29220 uses the record without a NULL check. Armory runs its wall-hider setup (5 parts) again at every
 * round / Practice reset, so after a few resets the pool was full and the game crashed (0x56C09, user report Jan 1).
 * A part already in the pool keeps its record (its scale / offset were applied the first time). */
static void ma_n828(void) {
    u32 *a = (u32 *)(uintptr_t)(CYU(0x005FF46Cu) + 4u);
    u32 sobj = ((u32 (*)(u32, u32))0x00134220u)(CYU(0x00620F4Cu), a[0]);
    if (!sobj) return;
    u32 obj = CYU(sobj + 0x14u), n = CYU(0x00469E80u);
    for (u32 i = 0; i < n && i < 0x25u; i++)
        if (CYU(0x00469F20u + 0xB0u * i) == obj) return;
    u32 r = ((u32 (*)(u32, u32, u32))0x00056DD0u)(obj, 1u, 1u);
    if (!r) { if (getenv("MKD_DBG_MKARENA")) printf("[mkarena] 828: part %X not registered (pool full)\n", a[0]); return; }
    ((void (*)(u32, float, float))0x00056C00u)(r, MAF(a[1]), MAF(a[2]));
}
static void ma_guard_fx(void) {
    static int done;
    if (done) return;
    done = 1;
    ma_hook(914, (void *)ma_rx914);
    if (getenv("MKD_DBG_MKARENA")) ma_hook(862, (void *)ma_dbg862);
    if (getenv("MKD_DBG_MKARENA")) ma_hook(913, (void *)ma_dbg913);
    ma_hook(1336, (void *)ma_n1336);
    ma_hook(1337, (void *)ma_n1337);
    ma_hook(1559, (void *)ma_n1559);
    ma_hook(828, (void *)ma_n828);
    ma_hook(985, (void *)ma_fx985);
    ma_hook(986, (void *)ma_fx986);
}
