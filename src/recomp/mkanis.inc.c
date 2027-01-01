/* mkanis.inc.c - MK: Armageddon's NIS cut-scene player for converted Armageddon arenas (#included by recomp_host.c
 * after arenazone.inc.c).
 *
 * Armageddon plays arena cut-scenes (the Outworld Spire stairs drop, Goro's Lair gate, the Prison grate, ...) with
 * a scene player: native 0x10000E4 loads a scene by name (0x295C30), 0x10000E6 binds a fighter object to an actor
 * name (0x295A30 -> 0x295220), 0x10000EB resets it (0x295F70), 0x10000EC plays it (0x295FB0, process 0xB014 =
 * 0x296060 / 0x2963E0), 0x10000E9 = finished? (0x295DE0), 0x10000F0 = let go (0x296740, flag 4).
 * While it plays, each actor's curve block (world position + rotation in degrees) is written straight into the bound
 * object (0x298590: obj +0xC0 position, +0xF0 angles) and the actor's clip (an NIS_ANI_<k> fighter anim of the arena)
 * poses the body from there; the "Director" camera takes over the game camera (0x296290).
 *
 * Here the scenes are baked by tools/mka/mka_nis.py (bake_scene) into MKDNIS03 files: named actors (names = the
 * game's MD4 name hash matched against the arena script's strings), per frame and actor the position, angles and anim
 * frame, plus the camera. Fighters and props (arena parts, Deception sobj: +0x30 position, +0x50 angles, +8 flags
 * 1 moved / 8 turned) are bound by name; a LOCATOR actor's object is the scene's origin (0x297CE0). arena .ini:
 *   nis = <scene name as the script loads it> <file.nis> <anim file per actor ...>
 * The converted arena script calls host ops 0x22A..0x231 (mkarena.inc.c ma_op -> mn_op); mn_tick runs every tick from
 * the arena tick. MKD_DBG_NIS=1 logs. */
#define MN_DEFS 24u
#define MN_ACT 12u
#define MN_ROW 8u                    /* per actor and frame: on, x, y, z, rx, ry, rz, anim frame */
typedef struct {
    u32 arena;                       /* g_ar index */
    char name[32];
    const float *d;                  /* frame rows */
    u32 nf, na, cam, stride;
    int loc;                         /* LOCATOR actor (-1: the scene is in world space) */
    char an[MN_ACT][32];             /* actor names */
    u32 kind[MN_ACT];                /* 1 fighter anim, 2 prop clip (not played), 0 none */
    u32 rec[MN_ACT][4];              /* anim records per clip (ar_load_mka); frame value = clip * 4096 + frame */
    /* run-time */
    u32 bind[MN_ACT], playing, took_cam, saved_cam;
    float t;
    u32 ctl[2], bits[2], last[2];    /* per player: controller taken over, its object's +8 bits before */
    u32 ncue;                        /* script cues ("CUES" block after the rows): start an arena-script function */
    float cue_t[8]; u32 cue_fn[8]; char cue_nm[8][40];
    u32 cue_done;                    /* bit k = cue k started this play */
    u32 nsnd;                        /* timed sounds ("SNDS" block after the cues): the scene's own sound track */
    float snd_t[64]; u32 snd_id[64];
    u64 snd_done;                    /* bit k = sound k played this play */
} MnDef;
static MnDef g_mn[MN_DEFS];
static u32 g_mn_n;
static int mn_dbg(void) { static int d = -1; if (d < 0) d = getenv("MKD_DBG_NIS") ? 1 : 0; return d; }

/* "nis = <name> <file.nis> <anim.mka or - per actor ...>" */
static void mn_line(u32 arena, const char *ini, const char *s) {
    if (g_mn_n >= MN_DEFS) return;
    char nm[2 + MN_ACT][64];
    u32 k = 0;
    while (*s && k < 2u + MN_ACT) {
        while (*s == ' ' || *s == '\t') s++;
        u32 n = 0;
        while (s[n] > ' ' && n < 63u) { nm[k][n] = s[n]; n++; }
        nm[k][n] = 0; s += n;
        if (n) k++;
    }
    if (k < 2u) return;
    char path[512];
    u32 d = 0;
    for (u32 i = 0; ini[i] && i < 400u; i++) if (ini[i] == '/') d = i + 1u;
    memcpy(path, ini, d);
    { u32 n = 0; while (nm[1][n] && d + n < sizeof path - 1u) { path[d + n] = nm[1][n]; n++; } path[d + n] = 0; }
    static u8 buf[0x80000];
    int fd = open(path, 0), got = 0, r;
    if (fd >= 0) { while (got < (int)sizeof buf && (r = read(fd, buf + got, sizeof buf - (u32)got)) > 0) got += r; close(fd); }
    u32 nf = got >= 24 ? *(u32 *)(buf + 8) : 0u, na = got >= 24 ? *(u32 *)(buf + 12) : 0u, cam = got >= 24 ? *(u32 *)(buf + 16) : 0u;
    int loc = got >= 24 ? *(int *)(buf + 20) : -1;
    u32 stride = MN_ROW * na + 7u * (cam ? 1u : 0u), hdr = 24u + 84u * na;
    if (got < 24 || memcmp(buf, "MKDNIS03", 8) || na > MN_ACT || !nf || hdr + 4u * stride * nf > (u32)got) {
        printf("[nis] %s: can't read it\n", path); return;
    }
    u8 *m = game_alloc((u32)got, 16u);
    if (!m) return;
    memcpy(m, buf, (u32)got);
    MnDef *n = &g_mn[g_mn_n];
    memset(n, 0, sizeof *n);
    n->arena = arena; n->nf = nf; n->na = na; n->cam = cam ? 1u : 0u; n->stride = stride;
    n->loc = loc >= 0 && (u32)loc < na ? loc : -1;
    n->d = (const float *)(m + hdr);
    u32 l = 0; while (nm[0][l] && l < 31u) { n->name[l] = nm[0][l]; l++; } n->name[l] = 0;
    for (u32 i = 0; i < na; i++) {
        const u8 *a = m + 24u + 84u * i;
        memcpy(n->an[i], a, 31); n->an[i][31] = 0;
        n->kind[i] = *(const u32 *)(a + 80);
        const char *f = 2u + i < k ? nm[2u + i] : "-";
        for (u32 c = 0; n->kind[i] == 1u && f[0] != '-' && *f && c < 4u; c++) {   /* "a.mka+b.mka" */
            char one[64]; u32 q = 0;
            while (f[q] && f[q] != '+' && q < 63u) { one[q] = f[q]; q++; }
            one[q] = 0; f += q; if (*f == '+') f++;
            n->rec[i][c] = ar_load_mka(ini, one);
        }
    }
    {   /* optional "CUES" block after the frame rows */
        u32 tail = hdr + 4u * stride * nf;
        if (tail + 8u <= (u32)got && !memcmp(buf + tail, "CUES", 4)) {
            u32 nc = *(u32 *)(buf + tail + 4u);
            for (u32 c = 0; c < nc && n->ncue < 8u && tail + 8u + 48u * (c + 1u) <= (u32)got; c++) {
                const u8 *q = buf + tail + 8u + 48u * c;
                n->cue_t[n->ncue] = *(const float *)q; n->cue_fn[n->ncue] = *(const u32 *)(q + 4);
                memcpy(n->cue_nm[n->ncue], q + 8, 39); n->cue_nm[n->ncue][39] = 0;
                n->ncue++;
            }
            tail += 8u + 48u * nc;
        }
        if (tail + 8u <= (u32)got && !memcmp(buf + tail, "SNDS", 4)) {
            u32 ns = *(u32 *)(buf + tail + 4u);
            for (u32 c = 0; c < ns && n->nsnd < 64u && tail + 8u + 12u * (c + 1u) <= (u32)got; c++) {
                const u8 *q = buf + tail + 8u + 12u * c;
                n->snd_t[n->nsnd] = *(const float *)q; n->snd_id[n->nsnd] = *(const u32 *)(q + 4);
                n->nsnd++;
            }
        }
    }
    g_mn_n++;
    if (mn_dbg()) {
        printf("[nis] %s: %u frames, %u actors, camera %u, locator %d (%s)\n", n->name, nf, na, n->cam, n->loc, path);
        for (u32 i = 0; i < na; i++) printf("[nis]   actor %u %s kind %u anims %08X %08X\n", i, n->an[i], n->kind[i], n->rec[i][0], n->rec[i][1]);
    }
}

static int mn_player(u32 obj) {
    for (int p = 0; p < 2; p++) if (obj && (obj == ar_skel((u32)p) || obj == CYU((p ? 0x00621030u : 0x00620FC4u) + 0x5Cu))) return p;
    return -1;
}
static int mn_any_playing(void) { for (u32 i = 0; i < g_mn_n; i++) if (g_mn[i].playing) return 1; return 0; }
static MnDef *mn_get(u32 h) { return h && h <= g_mn_n ? &g_mn[h - 1u] : 0; }

/* bind an object to the actor called name; a fighter whose name isn't in the scene takes the first free fighter actor */
static int mn_bind(MnDef *n, const char *name, u32 obj) {
    for (u32 i = 0; name && i < n->na; i++)
        if (rs_streq_ci(n->an[i], name)) { n->bind[i] = obj; return (int)i; }
    if (obj && mn_player(obj) >= 0)
        for (u32 i = 0; i < n->na; i++)
            if (n->kind[i] == 1u && !n->bind[i]) { n->bind[i] = obj; return (int)i; }
    return -1;
}
static u32 mn_nbound(const MnDef *n) { u32 c = 0; for (u32 i = 0; i < n->na; i++) c += n->bind[i] != 0; return c; }

/* hand the bodies and the camera back to the game */
static void mn_stop(MnDef *n) {
    if (!n->playing) return;
    n->playing = 0;
    for (int p = 0; p < 2; p++) {
        if (!n->ctl[p]) continue;
        u32 v = ar_skel((u32)p);
        if (v) CYU(v + 8u) = (CYU(v + 8u) & ~0x20300u) | (n->bits[p] & 0x20300u);
        n->ctl[p] = 0;
    }
    if (n->took_cam) {      /* Armageddon (0x295120) gives the fight camera back, not the shot from before the scene */
        u32 fn = CYU(0x0046B848u) ? CYU(0x0046B848u) : 0x0004ED00u;
        if (mn_dbg()) printf("[nis] camera back: %08X (before the scene %08X)\n", fn, n->saved_cam);
        ((void (*)(u32, u32))0x0004EC90u)(fn, 1u);
        n->took_cam = 0;
    }
    if (mn_dbg()) printf("[nis] %s stopped at frame %d\n", n->name, (int)n->t);
}

/* host ops: 0x22A load(name) -> handle, 0x22B bind a fighter (h, name, obj), 0x22C reset(h), 0x22D play(h),
 * 0x22E finished(h), 0x22F let go(h), 0x230 bind VICTIM + ATTACKER and play (h, victim, attacker) (Armageddon
 * 0x295D90), 0x231 bind any object (h, name, obj) (0x10000E5; 0x10000E7 binds a name to nothing = not driven) */
static u32 mn_op(u32 op, u32 *a) {
    const char *(*str)(u32) = (const char *(*)(u32))0x0012C5A0u;   /* string in argument word k (1 = the op) */
    if (mn_dbg() && op != 0x22A && op != 0x22F && !mn_get(a[0]))
        printf("[nis] op %X: no scene for handle %08X (args %08X %08X %08X)\n", op, a[0], a[1], a[2], a[3]);
    switch (op) {
    case 0x22A: {
        const char *s = str(2u);
        ArArena *cur = ar_cur();
        u32 ai = cur ? (u32)(cur - g_ar) : 0xFFFFFFFFu;
        for (u32 i = 0; s && i < g_mn_n; i++)
            if (g_mn[i].arena == ai && rs_streq_ci(g_mn[i].name, s)) {
                mn_stop(&g_mn[i]); memset(g_mn[i].bind, 0, sizeof g_mn[i].bind);
                if (mn_dbg()) printf("[nis] load %s -> %u\n", s, i + 1u);
                return i + 1u;
            }
        if (mn_dbg()) printf("[nis] load %s: not baked\n", s ? s : "?");
        return 0u;
    }
    case 0x22B: case 0x231: {
        MnDef *n = mn_get(a[0]);
        if (!n) return 0u;
        const char *nm = str(3u);
        u32 obj = MA_IS_OBJ(a[2]) ? a[2] : 0u;
        int k = mn_bind(n, nm, obj);
        if (mn_dbg()) printf("[nis] %s bind %s %08X -> actor %d\n", n->name, nm ? nm : "?", obj, k);
        return 1u;
    }
    case 0x230: {
        MnDef *n = mn_get(a[0]);
        if (!n) return 0u;
        if (MA_IS_OBJ(a[1])) mn_bind(n, "VICTIM", a[1]);
        if (MA_IS_OBJ(a[2])) mn_bind(n, "ATTACKER", a[2]);
        if (mn_dbg()) printf("[nis] %s bind VICTIM %08X ATTACKER %08X\n", n->name, a[1], a[2]);
    }   /* fall through: plays */
    case 0x22D: {
        MnDef *n = mn_get(a[0]);
        if (!n || !mn_nbound(n)) return 0u;
        n->playing = 1; n->t = 0.0f; n->took_cam = 0; n->cue_done = 0; n->snd_done = 0;
        n->ctl[0] = n->ctl[1] = 0;
        if (mn_dbg()) printf("[nis] %s plays (%u frames, %u bound)\n", n->name, n->nf, mn_nbound(n));
        return 1u;
    }
    case 0x22C: { MnDef *n = mn_get(a[0]); if (n) { mn_stop(n); memset(n->bind, 0, sizeof n->bind); } return 1u; }
    case 0x22E: { MnDef *n = mn_get(a[0]); return !n || !n->playing ? 1u : 0u; }
    case 0x22F: return 1u;
    }
    return 0u;
}

/* a bound object is either a game object (vtable in the XBE; position +0xA0, angles +0xD0 = Armageddon's +0xC0 /
 * +0xF0) or an arena part record (Deception sobj: position +0x30, angles +0x50) */
#define MN_ISOBJ(o) (CYU(o) >= 0x00380000u && CYU(o) < 0x00480000u)
#define MN_POS(o) ((o) + (MN_ISOBJ(o) ? 0xA0u : 0x30u))
#define MN_ANG(o) ((o) + (MN_ISOBJ(o) ? 0xD0u : 0x50u))
static void mn_off(void) { for (u32 i = 0; i < g_mn_n; i++) { g_mn[i].playing = 0; memset(g_mn[i].bind, 0, sizeof g_mn[i].bind); } }
static void mn_tick(u32 step) {
    for (u32 i = 0; i < g_mn_n; i++) {
        MnDef *n = &g_mn[i];
        if (!n->playing) continue;
        if (!rs_fighter(0) || !rs_fighter(1)) { n->playing = 0; continue; }
        n->t += (float)step;
        /* script cues: Armageddon's scene player starts these arena-script functions at their frame (Prison grate:
         * fan_break = the fan he is blasted through breaks; Goro's Lair: the gate pieces); engine 0x341E0 = native
         * 629 bgnd_start_script_in_proc (process 0xC012 as the arena script's own calls) */
        for (u32 c = 0; c < n->ncue; c++)
            if (!(n->cue_done >> c & 1u) && n->t >= n->cue_t[c]) {
                n->cue_done |= 1u << c;
                if (mn_dbg()) printf("[nis] %s cue %s (function %u) at frame %.1f\n", n->name, n->cue_nm[c], n->cue_fn[c], n->t);
                {   /* = 0x341E0, keeping the process: its script gets the trap victim as argument (mkarena op
                       0x220), as Armageddon's player starts cues (Prison's victim sounds test each player against it) */
                    u32 d = 0, pr = ((u32 (*)(u32, u32, u32, u32, u32 *))0x00139E30u)(0xC012u, 0x1Eu, 0x000342A0u, 0xCu, &d);
                    if (pr && d) {
                        CYU(d + 8u) = n->cue_fn[c];
                        g_mn_cue_task = pr; g_mn_cue_victim = CYU(0x00620F6Cu);
                        ((void (*)(u32))0x0012B3A0u)(pr);
                    }
                }
            }
        /* the scene's sound track (Armageddon's <NAME>_SND ids at the sound records' frames; Prison: fan hits,
         * crash, vent): mod sound ids of the arena's cut-scene block (roster.ini [sounds]), played like a voice */
        for (u32 c = 0; c < n->nsnd; c++)
            if (!(n->snd_done >> c & 1u) && n->t >= n->snd_t[c]) {
                n->snd_done |= (u64)1u << c;
                if (mn_dbg()) printf("[nis] %s sound %X at frame %.1f\n", n->name, n->snd_id[c], n->t);
                ((u32 (*)(int))0x001B6F70u)((int)n->snd_id[c]);
            }
        u32 f = (u32)n->t;
        int end = f >= n->nf;
        if (end) f = n->nf - 1u;
        const float *row = n->d + f * n->stride;
        /* the scene's origin: the object bound to LOCATOR (an arena part: sobj +0x30 position, +0x54 yaw) */
        float ox = 0, oy = 0, oz = 0, oyaw = 0;
        if (n->loc >= 0 && n->bind[n->loc]) {
            u32 lo = n->bind[n->loc], pa = MN_POS(lo), aa = MN_ANG(lo);
            ox = CYF(pa); oy = CYF(pa + 4u); oz = CYF(pa + 8u); oyaw = CYF(aa + 4u);
            if (mn_dbg() && n->t <= (float)step)
                printf("[nis] %s locator %08X (%s) at %.2f %.2f %.2f yaw %.3f\n", n->name, lo, MN_ISOBJ(lo) ? "object" : "part", ox, oy, oz, oyaw);
        }
        float oc = rs_cosf(oyaw), os = rs_sinf(oyaw);
#define MN_WX(x, z) (ox + oc * (x) + os * (z))
#define MN_WZ(x, z) (oz - os * (x) + oc * (z))
        /* props: an arena part bound to an actor follows its curve (Armageddon 0x298590 writes the object's position
         * and angles directly) */
        for (u32 k = 0; k < n->na; k++) {
            u32 o = n->bind[k];
            const float *r = row + MN_ROW * k;
            if (!o || (int)k == n->loc || mn_player(o) >= 0 || r[0] < 0.5f) continue;
            u32 pa = MN_POS(o), aa = MN_ANG(o);
            CYF(pa) = MN_WX(r[1], r[3]); CYF(pa + 4u) = oy + r[2]; CYF(pa + 8u) = MN_WZ(r[1], r[3]);
            CYF(aa) = r[4]; CYF(aa + 4u) = r[5] + oyaw; CYF(aa + 8u) = r[6];
            CYU(o + 8u) |= MN_ISOBJ(o) ? 1u : 1u | 8u;      /* object: moved; part: moved + turned */
            if (mn_dbg() && !(f % 30u)) printf("[nis] %s f %u prop %s at %.2f %.2f %.2f\n", n->name, f, n->an[k], CYF(pa), CYF(pa + 4u), CYF(pa + 8u));
        }
        /* each fighter follows the latest-started actor bound to him that is on */
        for (int p = 0; p < 2; p++) {
            int use = -1;
            for (u32 k = 0; k < n->na; k++)
                if (mn_player(n->bind[k]) == p && row[MN_ROW * k] > 0.5f) use = (int)k;
            if (use < 0) continue;
            const float *r = row + MN_ROW * (u32)use;
            u32 v = ar_skel((u32)p), fr = rs_fighter((u32)p);
            if (!v || !fr) continue;
            u32 clip = r[7] >= 0.0f ? (u32)(r[7] * (1.0f / 4096.0f)) : 0u;
            float afr = r[7] - 4096.0f * (float)clip;
            u32 rec = n->kind[use] == 1u && clip < 4u ? n->rec[use][clip] : 0u;
            if (!rec) {                                 /* an actor with a path only: place him, he keeps his own anim */
                CYF(v + 0xD4u) = r[5] + oyaw; CYU(v + 8u) |= 8u;
                ar_put((u32)p, MN_WX(r[1], r[3]), oy + r[2], MN_WZ(r[1], r[3]));
                continue;
            }
            if (!n->ctl[p]) {                           /* take the anim controller over (as the Subway trap) */
                u32 pr = ar_anim_proc(fr), ctl = pr ? ((u32 (*)(u32))0x0013BDF0u)(pr) : 0u;
                if (!ctl) continue;
                ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);
                n->ctl[p] = ctl; n->bits[p] = CYU(v + 8u);
                if (mn_dbg()) printf("[nis] %s: P%d taken over\n", n->name, p + 1);
            }
            CYU(v + 8u) &= ~0x20300u;                   /* no floor contact, not mirrored: the scene places him */
            CYF(v + 0xD4u) = r[5] + oyaw; CYU(v + 8u) |= 8u;
            ar_pose_ctl(n->ctl[p], rec, afr);
            ar_put((u32)p, MN_WX(r[1], r[3]), oy + r[2], MN_WZ(r[1], r[3]));
            if (mn_dbg() && !(f % 15u) && n->last[p] != f + 1u) {
                n->last[p] = f + 1u;
                printf("[nis] %s f %u P%d actor %s at %.2f %.2f %.2f yaw %.2f anim frame %.1f\n", n->name, f, p + 1, n->an[use],
                       MN_WX(r[1], r[3]), oy + r[2], MN_WZ(r[1], r[3]), r[5] + oyaw, r[7]);
            }
        }
        if (n->cam) {
            const float *c = row + MN_ROW * n->na;
            if (c[0] > 0.5f) {
                u32 cp = *(u32 *)0x0046B8A8u, fn = cp ? CYU(cp + 0x30u) : 0u;
                float px = MN_WX(c[1], c[3]), py = oy + c[2], pz = MN_WZ(c[1], c[3]);
                float lx = MN_WX(c[4], c[6]), ly = oy + c[5], lz = MN_WZ(c[4], c[6]);
                if (!n->took_cam) { n->took_cam = 1; n->saved_cam = fn != 0x00053D20u ? fn : 0u; ar_camera(px, py, pz, lx, ly, lz); }
                else if (cp && fn != 0x00053D20u) { n->saved_cam = fn; ((void (*)(u32, u32))0x0004EC90u)(0x00053D20u, 1u); }
                CYF(0x00621708u) = px; CYF(0x0062170Cu) = py; CYF(0x00621710u) = pz;
                CYF(0x00621714u) = lx; CYF(0x00621718u) = ly; CYF(0x0062171Cu) = lz;
                CYF(0x00621724u) = CYF(0x00621728u) = 1.0f;
                CYU(0x00621700u) = 4u; CYU(0x00621704u) = 4u;
            }
        }
#undef MN_WX
#undef MN_WZ
        if (end) mn_stop(n);
    }
}
