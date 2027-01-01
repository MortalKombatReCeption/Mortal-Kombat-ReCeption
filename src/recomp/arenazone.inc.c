/*
 * arenazone.inc.c - trap zones, start points and the event list of mod arenas (the arena editor, tools/arena;
 * MODDING_REFERENCE.md "Arenas"); the mkd_arena_* helpers stay for the host code.
 * #included by recomp_host.c after arena.inc.c. Lines of arenas/<x>.ini:
 *
 *   trap_zone = <kind> x0 z0 x1 z1 y0 y1 <damage> <name> [part]
 *       edge    fighters can't walk in; one knocked in (hit reaction, death traps on) falls and loses the round
 *       hazard  hurts while a fighter stands in it: <damage> health per second (health 0..1)
 *       wall    a breakable wall: solid until a fighter is knocked into it, then it breaks (that much damage, the
 *               part [hex id] disappears, the camera shakes) and stays open until the next round
 *       block   solid, never breaks (a prop that stands in the way)
 *       drop    a level transition: one knocked in flies / falls to another floor (to=), takes <damage>, the other
 *               fighter follows, and the fight goes on there (later rounds start there too, at start=)
 *     options after the name / part (any order):
 *       turn=<radians>   the box turns about its middle (its x side runs along (cos, sin) in x / z)
 *       round            a circle: middle and radius = the box's middle and half its x size
 *       outside          the zone is everything OUTSIDE the box / circle (a ring-out)
 *       open             fighters may walk in (edge; drops always are)
 *       reach=<m>        knocked fighters count this far outside the zone too (a wall in front of a pit)
 *       blood / hide     edge: blood when he goes in / he is crushed in place (hidden) instead of falling
 *       arc=<m>          drop: he first goes up this high over the higher floor (over a wall in the way)
 *       to=x,floor,z     drop: where he lands;  start=x1,z1,x2,z2  drop: start points of later rounds there
 *       debris=MODEL,n,s wall: when it breaks, n pieces of the arena pack's model MODEL (scale s) fly out of the box,
 *                        bounce on the floor and sink away (the arena editor's breakable props)
 *       show=<hex>       wall: this part (the broken look) is hidden each round and shown when the wall breaks
 *   spawn = x1 z1 x2 z2            where player 1 and 2 start each round
 *   event = <when> [value] | <do> [values]
 *       when: round_start, every <seconds>, in_zone <zone #>, low_health <0..1>, wall_hit
 *       do:   show_part <id>, hide_part <id>, sound <id>, shake <strength>, damage <amount>, call <name>
 *
 * Zones are boxes in game space (y up). "Knocked" = in a hit reaction (state 0x400 without 0x1000; edges and drops
 * also need the death traps option on). Walking ignores special collision volumes, so edges and walls keep fighters out
 * themselves (as the Subway's red line does). MKD_DBG_ARENA=1 logs zone and event activity.
 */
#define AZ_ZONES 48u
#define AZ_EVENTS 32u
enum { AZ_EDGE = 1, AZ_HAZARD, AZ_WALL, AZ_DROP, AZ_BLOCK };
enum { AZF_OPEN = 1, AZF_BLOOD = 2, AZF_HIDE = 4, AZF_ROUND = 8, AZF_START = 16, AZF_TO = 32, AZF_OUT = 64, AZF_STAY = 128 };
enum { AZW_ROUND = 1, AZW_EVERY, AZW_ZONE, AZW_LOW, AZW_WALLHIT };
enum { AZD_SHOW = 1, AZD_HIDE, AZD_SOUND, AZD_SHAKE, AZD_DAMAGE, AZD_CALL };
/* a take: the arena's own anims played on the victim (MK: Armageddon's BGND_ANI_*), from a locator, with sounds */
#define AZ_TAKES 6u
typedef struct { u16 f; short ev; char bank[24]; } AzCue;      /* bank "voice" = fighter voice index ev */
static AzCue g_azc[640];
static u32 g_nazc;
typedef struct { u32 kind, part, flags; float b[6], dmg, turn, reach, to[3], st[4], arc;
                 u32 take[AZ_TAKES], ntake, has_at, cue0, ncue, has_cam, face; float at[4], cam[3], fling[3], fly[2], sink; u32 back;
                 char debris[24]; u32 ndebris; float dscale; u32 show; } AzZone;
typedef struct { u32 when, todo, num; float warg, darg; char name[40]; } AzEvent;
typedef struct { u32 nz, ne, spawn; AzZone z[AZ_ZONES]; AzEvent e[AZ_EVENTS]; float sp[4]; char mod[64]; } AzArena;
static AzArena g_az[AR_MAX];
typedef struct { char name[40]; void (*fn)(int); const char *mod; } AzCb;
static AzCb g_az_cb[32];
static u32 g_az_ncb;
static struct {
    u32 skel[2], round_t, hold, falling[2], fell_t[2], killed[2], broken[AZ_ZONES], inzone[2], low[AZ_EVENTS][2];
    u32 wallhit_t[2];
    float hp[2], last[2][3], floor0;          /* floor0: floor height the match started on */
    /* drops (level transitions): victim, start tick, from, to, zone; lvl = a drop moved the fight (floor, starts) */
    int dp; u32 dt0, dz, dcam, dbits, crush[2], cool[2], dland, cbits[2];
    float dfrom[3], dto[3];
    int lvl; float lfloor, lsp[4];
    /* take: victim, zone, start tick, origin of each anim (x, y, z), yaw, controller, saved flags, done */
    int tp, held; u32 tz, tt0, tctl, tbits, tdone, tcued, hrec; float hf, hy; float tor[AZ_TAKES][3], tyaw, tfrom[3], tend[3];
    u32 nofinish;                             /* we set 0x620F20 bit 5 (no FINISH HIM) for a death-trap KO */
    u32 trapped;                              /* a death trap killed someone this round (ours or a stock one) */
    int arena;
} g_azs = { .arena = -1, .dp = -1, .tp = -1 };

static void az_take_release(int p);
/* ------------------------------------------------------------------ ini lines */
static u32 az_hex(const char **s) {
    u32 v = 0;
    while (**s == ' ' || **s == '\t') (*s)++;
    if ((*s)[0] == '0' && ((*s)[1] | 32) == 'x') *s += 2;
    for (;; (*s)++) {
        u32 c = (u8)**s | 32u;
        if (**s >= '0' && **s <= '9') v = v * 16u + (u32)(**s - '0');
        else if (c >= 'a' && c <= 'f') v = v * 16u + c - 'a' + 10u;
        else break;
    }
    return v;
}
static u32 az_word(const char **s, char *out, u32 max) {
    u32 n = 0;
    while (**s == ' ' || **s == '\t') (*s)++;
    while (**s > ' ' && **s != '|' && n + 1u < max) out[n++] = *(*s)++;
    out[n] = 0;
    while (**s > ' ' && **s != '|') (*s)++;
    return n;
}
static int az_is(const char *a, const char *b) { return rs_streq_ci(a, b); }
/* called by apply_arena_ini for every line: n = the arena's slot, path = its .ini */
static void az_line(u32 n, char *p, const char *path) {
    if (n >= AR_MAX) return;
    AzArena *a = &g_az[n];
    if (!a->mod[0]) {                       /* mods/<mod>/arenas/x.ini or mods/<mod>/arena.ini -> <mod> */
        const char *e = path, *q;
        for (q = path; *q; q++) if (*q == '/') e = q;
        const char *end = e;
        if (end - path >= 7 && !memcmp(end - 7, "/arenas", 7)) end -= 7;
        const char *st = end;
        while (st > path && st[-1] != '/') st--;
        u32 k = 0;
        while (st + k < end && k < sizeof a->mod - 1) { a->mod[k] = st[k]; k++; }
        a->mod[k] = 0;
    }
    char v[1200], w[128];
    const char *s = v;
    if (ar_key(p, "trap_zone", v, sizeof v) && a->nz < AZ_ZONES) {
        AzZone *z = &a->z[a->nz];
        az_word(&s, w, sizeof w);
        z->kind = az_is(w, "edge") ? AZ_EDGE : az_is(w, "hazard") ? AZ_HAZARD : az_is(w, "wall") ? AZ_WALL :
                  az_is(w, "drop") ? AZ_DROP : az_is(w, "block") ? AZ_BLOCK : 0;
        u32 i = 0;
        for (; i < 6u && ar_num(&s, &z->b[i]); i++) ;
        z->dmg = 0.1f;
        ar_num(&s, &z->dmg);
        az_word(&s, w, sizeof w);                       /* name: only for people reading the .ini */
        z->part = az_hex(&s);
        z->flags = 0; z->turn = 0.0f; z->reach = 0.0f; z->arc = 0.0f; z->ntake = z->has_at = z->ncue = z->has_cam = z->face = 0; z->fling[0] = z->fling[1] = z->fling[2] = 0.0f; z->fly[0] = z->fly[1] = z->sink = 0.0f; z->back = 0;
        z->debris[0] = 0; z->ndebris = 0; z->dscale = 1.0f; z->show = 0;
        for (;;) {                                      /* options */
            az_word(&s, w, sizeof w);
            if (!w[0]) break;
            const char *o = w;
            float *dst = 0; u32 nv = 0;
            if (!memcmp(w, "turn=", 5)) { o = w + 5; ar_num(&o, &z->turn); }
            else if (!memcmp(w, "reach=", 6)) { o = w + 6; ar_num(&o, &z->reach); }
            else if (!memcmp(w, "arc=", 4)) { o = w + 4; ar_num(&o, &z->arc); }
            else if (!memcmp(w, "to=", 3)) { o = w + 3; dst = z->to; nv = 3; z->flags |= AZF_TO; }
            else if (!memcmp(w, "start=", 6)) { o = w + 6; dst = z->st; nv = 4; z->flags |= AZF_START; }
            else if (!memcmp(w, "at=", 3)) { o = w + 3; dst = z->at; nv = 4; z->has_at = 1; }
            else if (!memcmp(w, "cam=", 4)) { o = w + 4; dst = z->cam; nv = 3; z->has_cam = 1; }
            else if (!memcmp(w, "fling=", 6)) { o = w + 6; dst = z->fling; nv = 3; }   /* last anim: thrown dist, height, drop */
            else if (!memcmp(w, "fly=", 4)) { o = w + 4; dst = z->fly; nv = 2; }      /* anim 1 loops on an arc: ticks, height */
            else if (!memcmp(w, "sink=", 5)) { o = w + 5; ar_num(&o, &z->sink); }   /* goes under this far after landing */
            else if (!memcmp(w, "show=", 5)) {          /* show=<hex part>: the broken look */
                const char *q = w + 5;
                z->show = az_hex(&q);
            }
            else if (!memcmp(w, "debris=", 7)) {        /* debris=MODEL,count,scale */
                const char *q = w + 7;
                u32 n = 0;
                while (*q && *q != ',' && n < sizeof z->debris - 1u) z->debris[n++] = *q++;
                z->debris[n] = 0;
                float c = 8.0f;
                if (*q == ',') { q++; ar_num(&q, &c); }
                if (*q == ',') { q++; ar_num(&q, &z->dscale); }
                z->ndebris = c < 0.0f ? 0u : c > 24.0f ? 24u : (u32)c;
            }
            else if (az_is(w, "back")) z->back = 1;     /* turned away from where he came from */
            else if (az_is(w, "face")) z->face = 1;     /* the take turned towards where the victim is */
            else if (!memcmp(w, "take=", 5)) {          /* take=a.mka+b.mka*3+c.mka (*n = played n times) */
                const char *q = w + 5;
                while (*q && z->ntake < AZ_TAKES) {
                    char nm[96]; u32 n = 0, rep = 1;
                    while (*q && *q != '+' && *q != '*' && n < sizeof nm - 1u) nm[n++] = *q++;
                    nm[n] = 0;
                    if (*q == '*') { q++; rep = 0; while (*q >= '0' && *q <= '9') rep = rep * 10u + (u32)(*q++ - '0'); }
                    if (*q == '+') q++;
                    u32 rec = n ? ar_load_mka(path, nm) : 0u;
                    for (u32 r = 0; rec && r < rep && z->ntake < AZ_TAKES; r++) z->take[z->ntake++] = rec;
                }
            } else if (!memcmp(w, "cue=", 4) && g_nazc < 640u) {   /* cue=<frame>:<bank|voice>:<event> */
                AzCue *c = &g_azc[g_nazc];
                const char *q = w + 4;
                u32 f = 0, n = 0;
                while (*q >= '0' && *q <= '9') f = f * 10u + (u32)(*q++ - '0');
                if (*q == ':') q++;
                while (*q && *q != ':' && n < sizeof c->bank - 1u) c->bank[n++] = *q++;
                c->bank[n] = 0;
                if (*q == ':') q++;
                int ev = 0, neg = *q == '-'; if (neg) q++;
                while (*q >= '0' && *q <= '9') ev = ev * 10 + (*q++ - '0');
                c->f = (u16)f; c->ev = (short)(neg ? -ev : ev);
                if (!z->ncue) z->cue0 = g_nazc;
                if (z->cue0 + z->ncue == g_nazc) { g_nazc++; z->ncue++; }
            }
            else if (az_is(w, "round")) z->flags |= AZF_ROUND;
            else if (az_is(w, "outside")) z->flags |= AZF_OUT | AZF_OPEN;
            else if (az_is(w, "open")) z->flags |= AZF_OPEN;
            else if (az_is(w, "blood")) z->flags |= AZF_BLOOD;
            else if (az_is(w, "hide")) z->flags |= AZF_HIDE;
            else if (az_is(w, "stay")) z->flags |= AZF_STAY;     /* after the take the body stays in its last pose */
            for (u32 k = 0; k < nv; k++) { ar_num(&o, &dst[k]); if (*o == ',') o++; }
        }
        if (z->kind == AZ_DROP) z->flags |= AZF_OPEN;
        if (z->b[0] > z->b[2]) { float t = z->b[0]; z->b[0] = z->b[2]; z->b[2] = t; }
        if (z->b[1] > z->b[3]) { float t = z->b[1]; z->b[1] = z->b[3]; z->b[3] = t; }
        if (z->kind && i == 6u && (z->kind != AZ_DROP || (z->flags & AZF_TO))) a->nz++;
        else printf("[arena] %s: bad trap_zone line\n", path);
    } else if (ar_key(p, "spawn", v, sizeof v)) {
        u32 i = 0;
        for (; i < 4u && ar_num(&s, &a->sp[i]); i++) ;
        a->spawn = i == 4u;
    } else if (ar_key(p, "event", v, sizeof v) && a->ne < AZ_EVENTS) {
        AzEvent *e = &a->e[a->ne];
        memset(e, 0, sizeof *e);
        az_word(&s, w, sizeof w);
        e->when = az_is(w, "round_start") ? AZW_ROUND : az_is(w, "every") ? AZW_EVERY : az_is(w, "in_zone") ? AZW_ZONE :
                  az_is(w, "low_health") ? AZW_LOW : az_is(w, "wall_hit") ? AZW_WALLHIT : 0;
        ar_num(&s, &e->warg);
        while (*s && *s != '|') s++;
        if (*s == '|') s++;
        az_word(&s, w, sizeof w);
        e->todo = az_is(w, "show_part") ? AZD_SHOW : az_is(w, "hide_part") ? AZD_HIDE : az_is(w, "sound") ? AZD_SOUND :
                  az_is(w, "shake") ? AZD_SHAKE : az_is(w, "damage") ? AZD_DAMAGE : az_is(w, "call") ? AZD_CALL : 0;
        if (e->todo == AZD_SHOW || e->todo == AZD_HIDE || e->todo == AZD_SOUND) {
            while (*s == ' ' || *s == '\t') s++;
            if (e->todo == AZD_SOUND && !(s[0] == '0' && (s[1] | 32) == 'x')) { float f = 0; ar_num(&s, &f); e->num = (u32)f; }
            else e->num = az_hex(&s);
        } else if (e->todo == AZD_CALL) az_word(&s, e->name, sizeof e->name);
        else ar_num(&s, &e->darg);
        if (e->when && e->todo) a->ne++;
        else printf("[arena] %s: bad event line\n", path);
    }
}

/* ------------------------------------------------------------------ helpers */
static int az_cur(void) {
    u32 id = *(u32 *)0x00620F38u;
    return id >= AR_BASE && id < g_ar_end ? (int)(id - AR_BASE) : -1;
}
static float *az_hp(int p) { return (float *)(p ? 0x0062103Cu : 0x00620FD0u); }
static int az_knocked(int p, int need_option) {
    u32 f = rs_fighter(p);
    if (!f) return 0;
    u32 st = CYU(f + 0x214u);
    /* a hit reaction is 0x400 (victim 0x605 / 0x60C); 0x1000 is also set on the ATTACKER during many of his own
     * attacks (0x1200), so it doesn't count (the Subway trap took attackers over the edge with it) */
    if (!(st & 0x400u) || (st & 0x1000u)) return 0;
    return !need_option || getenv("MKD_FORCE_TRAPS") || ((float (*)(u32))0x00028E60u)(9u) > 0.0f;      /* death traps option (test aid MKD_FORCE_TRAPS) */
}
static void az_shake(float s) { ((void (*)(u32, float))0x00050510u)(3u, s); }
/* a death trap ended the match: no FINISH HIM (FUN_00083E60 skips the finisher window while 0x620F20 bit 5 is set) */
static void az_finish_off(int on) {
    if (on && !(CYU(0x00620F20u) & 0x20u)) { CYU(0x00620F20u) |= 0x20u; g_azs.nofinish = 1; }
    else if (!on && g_azs.nofinish) { CYU(0x00620F20u) &= ~0x20u; g_azs.nofinish = 0; }
}
/* only in the round that decides the match: set in an earlier round, bit 5 makes the game fade out as after a
 * fatality and the next round runs on a black screen (wins P1 0x621004 / P2 0x621070, rounds to win 0x5FC9A4) */
static int az_match_point(int victim) {
    u32 rtw = CYU(0x005FC9A4u), w = CYU(victim ? 0x00621004u : 0x00621070u);
    if (rtw < 1u || rtw > 9u) rtw = 2u;
    if (CYU(0x0061C414u) == 4u) return 0;                     /* Practice: no rounds */
    return w + 1u >= rtw;
}
static void az_kill(int p) {
    if (g_azs.killed[p]) return;
    g_azs.killed[p] = 1;
    g_azs.trapped = 1;
    if (g_azs.falling[p] && az_match_point(p)) az_finish_off(1);
    *az_hp(p) = 0.0f;
    ((void (*)(u32))0x000911F0u)((u32)p);                    /* _kill_plyr_life */
}
static void az_damage(int p, float a) {
    if (p < 0 || p > 1 || !rs_fighter(p) || *az_hp(0) <= 0.0f || *az_hp(1) <= 0.0f) return;
    float h = *az_hp(p) - a;
    if (h <= 0.0f) az_kill(p);
    else *az_hp(p) = h > 1.0f ? 1.0f : h;
}
static u32 g_az_parts_hit;          /* atomics the last az_part call changed (debug log) */
static void az_part(u32 id, int on, const float *pos) {
    u32 obj = *(u32 *)0x00620F4Cu;
    g_az_parts_hit = 0;
    if (obj < 0x10000u) return;
    for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
        u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
        for (u32 l = clump ? CYU(end) : end; l != end && k < 256u; l = CYU(l), k++) {
            u32 at = l - 0x40u;
            if ((CYU(at + 0x80u) & 0xFFFFu) != (id & 0xFFFFu)) continue;
            g_az_parts_hit++;
            if (pos) {
                u32 fr = CYU(at + 4u);
                if (!fr) continue;
                CYF(fr + 0x40u) = pos[0]; CYF(fr + 0x44u) = pos[1]; CYF(fr + 0x48u) = pos[2];
                ((void (*)(u32))0x001F9270u)(fr);
            } else {
                volatile u8 *fl = (volatile u8 *)(at + 2u);
                if (on) *fl |= 4u; else *fl &= (u8)~4u;
            }
        }
    }
}
/* a point in the zone's own frame (u along its x side, v along its z side, from its middle) */
static void az_local(const AzZone *z, float x, float zz, float *u, float *v) {
    float cx = (z->b[0] + z->b[2]) * 0.5f, cz = (z->b[1] + z->b[3]) * 0.5f, dx = x - cx, dz = zz - cz;
    if (z->turn != 0.0f) {
        float c = rs_cosf(z->turn), sn = rs_sinf(z->turn);
        *u = dx * c + dz * sn; *v = -dx * sn + dz * c;
    } else { *u = dx; *v = dz; }
}
static int az_in(const AzZone *z, int p, float m) {
    u32 k = ar_skel(p);
    if (!k) return 0;
    float x = CYF(k + 0xA0u), y = CYF(k + 0xA4u), zz = CYF(k + 0xA8u), u, v;
    /* y = his pelvis (about 0.9 m up): a low prop / wall still stops him, a jump clears it */
    float top = z->b[5] + ((z->kind == AZ_BLOCK || z->kind == AZ_WALL) ? 1.2f : 0.0f);
    if (y < z->b[4] - 1.0f || y > top) return 0;
    az_local(z, x, zz, &u, &v);
    float hw = (z->b[2] - z->b[0]) * 0.5f, hd = (z->b[3] - z->b[1]) * 0.5f;
    if (z->flags & AZF_OUT) {                       /* a ring-out: the margin moves the line inwards */
        if (z->flags & AZF_ROUND) return u * u + v * v > (hw - m) * (hw - m);
        return !(u >= -hw + m && u <= hw - m && v >= -hd + m && v <= hd - m);
    }
    if (z->flags & AZF_ROUND) return u * u + v * v <= (hw + m) * (hw + m);
    return u >= -hw - m && u <= hw + m && v >= -hd - m && v <= hd + m;
}
static int az_zone_of(AzArena *a, int p) {
    for (u32 i = 0; i < a->nz; i++) if (az_in(&a->z[i], p, 0.0f)) return (int)i;
    return -1;
}

/* ------------------------------------------------------------------ events */
static void az_fire(AzArena *a, AzEvent *e, int p) {
    if (ar_dbg()) printf("[arena] event %u -> %u (player %d)\n", e->when, e->todo, p + 1);
    switch (e->todo) {
    case AZD_SHOW: az_part(e->num, 1, 0); break;
    case AZD_HIDE: az_part(e->num, 0, 0); break;
    case AZD_SOUND: rs_snd(e->num); break;
    case AZD_SHAKE: az_shake(e->darg > 0.0f ? e->darg : 0.04f); break;
    case AZD_DAMAGE: if (p >= 0) az_damage(p, e->darg); else { az_damage(0, e->darg); az_damage(1, e->darg); } break;
    case AZD_CALL:
        for (u32 i = 0; i < g_az_ncb; i++)
            if (rs_streq_ci(g_az_cb[i].name, e->name) && (!g_az_cb[i].mod || !a->mod[0] || rs_streq_ci(g_az_cb[i].mod, a->mod))) {
                g_pl_cur_mod = g_az_cb[i].mod;
                g_az_cb[i].fn(p);
                g_pl_cur_mod = 0;
            }
        break;
    }
}
static void az_when(AzArena *a, u32 when, int p) {
    for (u32 i = 0; i < a->ne; i++) if (a->e[i].when == when) az_fire(a, &a->e[i], p);
}

/* stage callback (see ar_coll_cb): fighters knocked into the ring wall -> "wall_hit" */
static ar_coll_t g_az_prev_cb;
static int az_coll_cb(int *ev) {
    int r = g_az_prev_cb ? g_az_prev_cb(ev) : 0;
    int n = az_cur();
    if (n < 0 || !ev || ev[0] != 0x1F || ev[1] != 5) return r;
    u32 f = (u32)ev[3];
    int p = f && f == rs_fighter(0) ? 0 : f && f == rs_fighter(1) ? 1 : -1;
    u32 now = CYU(0x0061C3F8u);
    if (p >= 0 && az_knocked(p, 0) && now - g_azs.wallhit_t[p] > 45u) {
        g_azs.wallhit_t[p] = now;
        az_when(&g_az[n], AZW_WALLHIT, p);
    }
    return r;
}

/* ------------------------------------------------------------------ every tick */
/* ------------------------------------------------------------------ debris of breakable props */
#define AZ_DEBRIS 64u
typedef struct { u32 obj, oid, t, rest; float p[3], v[3], a[3], w[3]; } AzPiece;
static AzPiece g_azd[AZ_DEBRIS];
static void az_debris_clear(void) {
    for (u32 i = 0; i < AZ_DEBRIS; i++) {
        if (g_azd[i].obj && rs_obj_ok(g_azd[i].obj, g_azd[i].oid)) ((void (*)(u32))0x00132980u)(g_azd[i].obj);
        g_azd[i].obj = 0;
    }
}
static float az_rnd(float lo, float hi) { return lo + (hi - lo) * (float)(ar_rand() & 0xFFFFu) / 65535.0f; }
/* the box flies apart away from the fighter knocked into it (skeleton k) */
static void az_debris_burst(const AzZone *z, u32 k) {
    float cx = (z->b[0] + z->b[2]) * 0.5f, cz = (z->b[1] + z->b[3]) * 0.5f;
    float hw = (z->b[2] - z->b[0]) * 0.5f, hd = (z->b[3] - z->b[1]) * 0.5f, y0 = z->b[4], y1 = z->b[5];
    float dx = cx - CYF(k + 0xA0u), dz = cz - CYF(k + 0xA8u), l = rs_sqrtf(dx * dx + dz * dz);
    if (l > 0.01f) { dx /= l; dz /= l; } else { dx = 0.0f; dz = 1.0f; }
    float c = rs_cosf(z->turn), sn = rs_sinf(z->turn);
    u32 made = 0;
    for (u32 n = 0; n < z->ndebris; n++) {
        u32 i = 0;
        while (i < AZ_DEBRIS && g_azd[i].obj) i++;
        if (i == AZ_DEBRIS) break;
        AzPiece *q = &g_azd[i];
        u32 obj = ar_model(z->debris);
        if (!obj) break;
        memset(q, 0, sizeof *q);
        q->obj = obj; q->oid = CYU(obj + 4u);
        CYU(obj + 0x2Cu) = CYU(*(u32 *)0x00620F4Cu + 0x2Cu);           /* the arena's lights */
        float u = az_rnd(-hw, hw) * 0.8f, v = az_rnd(-hd, hd) * 0.8f;
        if (z->flags & AZF_ROUND) v *= hd > 0.0f ? hw / hd : 1.0f;
        q->p[0] = cx + u * c - v * sn; q->p[2] = cz + u * sn + v * c; q->p[1] = az_rnd(y0 + (y1 - y0) * 0.2f, y1);
        float ox = q->p[0] - cx, oz = q->p[2] - cz, ol = rs_sqrtf(ox * ox + oz * oz);
        if (ol > 0.01f) { ox /= ol; oz /= ol; }
        float sp = az_rnd(0.03f, 0.08f);
        q->v[0] = (dx * 0.7f + ox * 0.5f) * sp + az_rnd(-0.015f, 0.015f);
        q->v[2] = (dz * 0.7f + oz * 0.5f) * sp + az_rnd(-0.015f, 0.015f);
        q->v[1] = az_rnd(0.04f, 0.11f);
        q->a[0] = az_rnd(0.0f, 6.28f); q->a[1] = az_rnd(0.0f, 6.28f); q->a[2] = az_rnd(0.0f, 6.28f);
        q->w[0] = az_rnd(-0.25f, 0.25f); q->w[1] = az_rnd(-0.25f, 0.25f); q->w[2] = az_rnd(-0.25f, 0.25f);
        if (z->dscale != 1.0f) rs_scale(obj, z->dscale * az_rnd(0.75f, 1.15f));
        made++;
    }
    if (ar_dbg()) printf("[arena] debris: %u pieces of %s\n", made, z->debris);
}
static void az_debris_tick(u32 step) {
    float fl = CYF(0x00620F54u);
    for (u32 i = 0; i < AZ_DEBRIS; i++) {
        AzPiece *q = &g_azd[i];
        if (!q->obj) continue;
        if (!rs_obj_ok(q->obj, q->oid)) { q->obj = 0; continue; }
        for (u32 s = 0; s < step; s++) {
            q->t++;
            if (q->t > 300u) { q->p[1] -= 0.004f; if (q->t > 400u) break; continue; }   /* sinks away */
            if (q->rest) continue;
            q->v[1] -= 0.006f;
            for (int j = 0; j < 3; j++) { q->p[j] += q->v[j]; q->a[j] += q->w[j]; }
            if (q->p[1] < fl + 0.03f) {
                q->p[1] = fl + 0.03f;
                if (q->v[1] < -0.02f) { q->v[1] *= -0.35f; q->v[0] *= 0.6f; q->v[2] *= 0.6f;
                                        for (int j = 0; j < 3; j++) q->w[j] *= 0.6f; }
                else { q->v[0] = q->v[1] = q->v[2] = 0.0f; q->rest = 1; }
            }
        }
        if (q->t > 400u) { ((void (*)(u32))0x00132980u)(q->obj); q->obj = 0; continue; }
        CYF(q->obj + 0xA0u) = q->p[0]; CYF(q->obj + 0xA4u) = q->p[1]; CYF(q->obj + 0xA8u) = q->p[2];
        CYU(q->obj + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(q->obj, q->a[0], q->a[1], q->a[2]);
    }
}
/* push a fighter out of a turned / round prop box (in the box's own frame) */
static void az_push_local(const AzZone *z, int p, u32 k) {
    float u, v, m = 0.36f;
    az_local(z, CYF(k + 0xA0u), CYF(k + 0xA8u), &u, &v);
    float hw = (z->b[2] - z->b[0]) * 0.5f, hd = (z->b[3] - z->b[1]) * 0.5f;
    if (z->flags & AZF_ROUND) {
        float r = rs_sqrtf(u * u + v * v), want = hw + m;
        if (r >= want) return;
        if (r < 0.001f) { u = want; v = 0.0f; } else { u *= want / r; v *= want / r; }
    } else {
        float dl = u + hw + m, dr = hw + m - u, df = v + hd + m, db = hd + m - v, best = dl; int side = 0;
        if (dl <= 0.0f || dr <= 0.0f || df <= 0.0f || db <= 0.0f) return;
        if (dr < best) { best = dr; side = 1; }
        if (df < best) { best = df; side = 2; }
        if (db < best) side = 3;
        if (side == 0) u = -hw - m; else if (side == 1) u = hw + m; else if (side == 2) v = -hd - m; else v = hd + m;
    }
    float c = rs_cosf(z->turn), sn = rs_sinf(z->turn), cx = (z->b[0] + z->b[2]) * 0.5f, cz = (z->b[1] + z->b[3]) * 0.5f;
    ar_put(p, cx + u * c - v * sn, CYF(k + 0xA4u), cz + u * sn + v * c);
}
static void az_new_round(AzArena *a, int n) {
    /* a death trap ended the last round (a stock trap's stage fatality, native 1338 = 0x620F20 bit 0x10, or one of
     * ours): the next round starts on the floor the match started on, at the arena's start points (`spawn =`).
     * The trap's fall left the floor where it dropped the victim (Dragon King's arena: -26.8), which counted as
     * "a round on another floor" and skipped the start points. Level changes that don't kill (fence drops) keep
     * the fight down there, as in the stock arenas. */
    int trapped = g_azs.trapped;
    g_azs.trapped = 0;
    if (trapped && a->spawn) {
        float f = CYF(0x00620F54u);
        if (g_azs.lvl || f > g_azs.floor0 + 0.5f || f < g_azs.floor0 - 0.5f)
            ((void (*)(float))0x0002D020u)(g_azs.floor0);     /* level floor, camera floor, both fighters' ground */
        g_azs.lvl = 0;
        for (int p = 0; p < 2; p++) {
            g_azs.falling[p] = 0;
            ar_put(p, a->sp[2 * p], g_azs.floor0 + 0.9f, a->sp[2 * p + 1]);
        }
        if (ar_dbg()) printf("[arena] round after a death trap: start points %.2f %.2f / %.2f %.2f on floor %.2f\n",
                             a->sp[0], a->sp[1], a->sp[2], a->sp[3], g_azs.floor0);
    }
    for (int p = 0; p < 2 && !a->spawn && !g_azs.lvl; p++) {
        /* the game keeps the fighters where they are between rounds: one who died in a trap would start the round
         * in it (or 35 m under it). He starts beside the other one, towards the arena's middle, facing him */
        u32 k = ar_skel(p), k2 = ar_skel(1 - p);
        if (!g_azs.falling[p] || !k || !k2) continue;
        float ax = CYF(k2 + 0xA0u), az = CYF(k2 + 0xA8u), l = rs_sqrtf(ax * ax + az * az);
        float dx = l > 0.5f ? -ax / l : 0.0f, dz = l > 0.5f ? -az / l : 1.0f;
        ar_put(p, ax + dx * 2.2f, CYF(0x00620F54u) + 0.9f, az + dz * 2.2f);
        if (ar_dbg()) printf("[arena] player %d back from the trap at %.2f %.2f\n", p + 1, ax + dx * 2.2f, az + dz * 2.2f);
    }
    for (int p = 0; p < 2; p++) {
        if (g_azs.falling[p]) ((void (*)(int, float))0x00026BA0u)(p, CYF(0x00620F54u));
        g_azs.falling[p] = g_azs.killed[p] = g_azs.inzone[p] = 0;
        for (u32 i = 0; i < AZ_EVENTS; i++) g_azs.low[i][p] = 0;
    }
    for (u32 i = 0; i < a->nz; i++) {
        if (g_azs.broken[i] && a->z[i].part) az_part(a->z[i].part, 1, 0);
        if (a->z[i].show) az_part(a->z[i].show, 0, 0);          /* the broken look waits for the break */
        g_azs.broken[i] = 0;
    }
    az_debris_clear();
    for (int p = 0; p < 2; p++) g_azs.crush[p] = g_azs.cool[p] = 0;
    az_finish_off(0);
    if (g_azs.tp >= 0) { az_take_release(g_azs.tp); g_azs.tp = -1; }          /* a take cut short */
    if (g_azs.held) { az_take_release(g_azs.held - 1); g_azs.held = 0; }      /* a body left on the spikes */
    if (g_azs.dp >= 0) { ((void (*)(void))0x00020470u)(); g_azs.dp = -1; }     /* a drop cut short: control back */
    if (g_azs.lvl) ((void (*)(float))0x0002D020u)(g_azs.lfloor);              /* the fight stays on that floor */
    g_azs.round_t = CYU(0x0061C3F8u);
    g_azs.hold = a->spawn || g_azs.lvl ? 150u : 0u;
    if (ar_dbg()) printf("[arena] %s: new round\n", g_ar[n].own ? "arena" : "arena copy");
    az_when(a, AZW_ROUND, -1);
}
/* ------------------------------------------------------------------ takes (the arena's own trap anims) */
/* world position of anim i at frame f: origin + yaw-turned root (side, up, forward), as the Subway take */
static void az_take_pos(u32 i, float f, float *w) {
    AzZone *z = &g_az[g_azs.arena].z[g_azs.tz];
    float r[3], c = rs_cosf(g_azs.tyaw), sn = rs_sinf(g_azs.tyaw);
    ar_root(z->take[i], f, r);
    w[0] = g_azs.tor[i][0] + c * r[0] + sn * r[2];
    w[1] = g_azs.tor[i][1] + r[1];
    w[2] = g_azs.tor[i][2] - sn * r[0] + c * r[2];
}
static float az_take_len(u32 rec) { return (float)CYU(rec + 0x18u); }   /* frames 0..n */
static float az_take_pos_root_y(u32 i, float f) {   /* pelvis height of anim i at frame f over its frame 0 */
    AzZone *z = &g_az[g_azs.arena].z[g_azs.tz];
    float r[3], r0[3];
    ar_root(z->take[i], f, r); ar_root(z->take[i], 0.0f, r0);
    return r[1] - r0[1];
}
static void az_take_start(AzArena *a, u32 zi, int p, u32 now) {
    AzZone *z = &a->z[zi];
    u32 f = rs_fighter(p), k = ar_skel(p), pr = ar_anim_proc(f), ctl = pr ? ((u32 (*)(u32))0x0013BDF0u)(pr) : 0u;
    if (!ctl || !z->ntake) { g_azs.tp = -1; return; }
    g_azs.tp = p; g_azs.tz = zi; g_azs.tt0 = now; g_azs.tctl = ctl; g_azs.tdone = 0; g_azs.tcued = 0;
    g_azs.tbits = CYU(k + 8u) & (0x300u | 0x20000u | 8u);
    g_azs.tfrom[0] = CYF(k + 0xA0u); g_azs.tfrom[1] = CYF(k + 0xA4u); g_azs.tfrom[2] = CYF(k + 0xA8u);
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);                 /* the anim process shows the frames we write */
    {   u32 tk = *(u32 *)(p ? 0x00621094u : 0x00621028u);               /* his fighter task waits (its hit reaction) */
        if (tk) ((void (*)(u32, u32))0x0013BB40u)(tk, 0x0013B4B0u); }
    u32 i0 = z->fly[0] > 0.0f && z->ntake > 1u ? 1u : 0u;      /* fly: anim 0 is the flight, the take starts at anim 1 */
    if (i0 && !z->has_at) { z->at[0] = z->to[0]; z->at[1] = z->to[1]; z->at[2] = z->to[2]; z->at[3] = 0.0f; z->has_at = 1; z->face = 1; }
    if (z->has_at) {
        g_azs.tor[i0][0] = z->at[0]; g_azs.tor[i0][1] = z->at[1]; g_azs.tor[i0][2] = z->at[2];
        g_azs.tyaw = z->at[3] * 0.017453293f;
        if (z->face) g_azs.tyaw = rs_atan2f(g_azs.tfrom[0] - z->at[0], g_azs.tfrom[2] - z->at[2]);
        if (z->back) g_azs.tyaw += 3.14159265f;
    } else {                                    /* from where he is, the way he faces */
        g_azs.tyaw = CYF(k + 0xD4u);
        float r[3]; ar_root(z->take[0], 0.0f, r);
        float c = rs_cosf(g_azs.tyaw), sn = rs_sinf(g_azs.tyaw);
        g_azs.tor[0][0] = g_azs.tfrom[0] - (c * r[0] + sn * r[2]);
        g_azs.tor[0][1] = CYF(0x00620F54u);
        g_azs.tor[0][2] = g_azs.tfrom[2] - (-sn * r[0] + c * r[2]);
    }
    if (i0) { g_azs.tor[0][0] = g_azs.tor[1][0]; g_azs.tor[0][1] = g_azs.tor[1][1]; g_azs.tor[0][2] = g_azs.tor[1][2]; }
    for (u32 i = i0 + 1u; i < z->ntake; i++) {   /* each next anim carries on from where the last one ends */
        float e[3], r0[3], c = rs_cosf(g_azs.tyaw), sn = rs_sinf(g_azs.tyaw);
        az_take_pos(i - 1u, az_take_len(z->take[i - 1u]), e);
        ar_root(z->take[i], 0.0f, r0);
        g_azs.tor[i][0] = e[0] - (c * r0[0] + sn * r0[2]);
        g_azs.tor[i][1] = e[1] - r0[1];
        g_azs.tor[i][2] = e[2] - (-sn * r0[0] + c * r0[2]);
    }
    CYU(k + 8u) = (CYU(k + 8u) & ~(0x300u | 0x20000u)) | 0x2000000u;
    if (ar_dbg()) printf("[take] player %d, zone %u: %u anims from %.2f %.2f %.2f yaw %.1f\n", p + 1, zi, z->ntake,
                         g_azs.tor[0][0], g_azs.tor[0][1], g_azs.tor[0][2], g_azs.tyaw * 57.29578f);
}
/* 1 while the take runs; when it is over the victim is left at g_azs.tend in its last frame */
static int az_take_tick(u32 now) {
    int p = g_azs.tp;
    if (p < 0) return 0;
    AzZone *z = &g_az[g_azs.arena].z[g_azs.tz];
    u32 k = ar_skel(p), f = rs_fighter(p);
    if (!k || !f) { g_azs.tp = -1; return 0; }
    const float L = 10.0f;                      /* ticks from where he was hit to the take's first frame */
    float t = (float)(now - g_azs.tt0), F = t - L, w[3];
    u32 i = 0, i0 = z->fly[0] > 0.0f && z->ntake > 1u ? 1u : 0u;
    float lf = F < 0.0f ? 0.0f : F, T = i0 ? z->fly[0] : 0.0f, all = 0.0f;
    int flying = i0 && lf < T;
    if (i0 && !flying) { lf -= T; i = 1; }
    for (u32 j = i0; j < z->ntake; j++) all += az_take_len(z->take[j]) + 1.0f;
    float done = 0.0f;                          /* frames of the take after the flight so far */
    if (flying) {
        float l0 = az_take_len(z->take[0]) + 1.0f;
        lf = lf - l0 * (float)(int)(lf / l0);
    } else {
        while (i + 1u < z->ntake && lf > az_take_len(z->take[i])) { done += az_take_len(z->take[i]) + 1.0f; lf -= az_take_len(z->take[i]) + 1.0f; i++; if (lf < 0.0f) lf = 0.0f; }
        done += lf;
    }
    int over = !flying && i + 1u >= z->ntake && lf >= az_take_len(z->take[i]);
    if (over) lf = az_take_len(z->take[i]);
    az_take_pos(i, lf, w);
    if (flying) {                               /* an arc from where he was hit to where anim 1 starts */
        float e[3], u = (F < 0.0f ? 0.0f : F) / T, top;
        az_take_pos(1, 0.0f, e);
        top = (g_azs.tfrom[1] > e[1] ? g_azs.tfrom[1] : e[1]) + z->fly[1];
        float a = g_azs.tfrom[1], b = e[1];   /* y(u) through a, top (at the vertex), b: two half parabolas */
        float um = 0.5f;
        if (top > a && top > b) { float sa = rs_sqrtf(top - a), sb = rs_sqrtf(top - b); um = sa / (sa + sb); }
        w[1] = u < um ? top - (top - a) * (1.0f - u / um) * (1.0f - u / um) : top - (top - b) * ((u - um) / (1.0f - um)) * ((u - um) / (1.0f - um));
        w[0] = g_azs.tfrom[0] + (e[0] - g_azs.tfrom[0]) * u;
        w[2] = g_azs.tfrom[2] + (e[2] - g_azs.tfrom[2]) * u;
        w[1] += az_take_pos_root_y(0, lf);   /* the flying anim's own pelvis height over its first frame */
    }
    float sunk = !flying && z->sink > 0.0f && all > 0.0f ? z->sink * done / all : 0.0f;
    w[1] -= sunk;
    if (!flying && z->fling[0] > 0.0f && i + 1u == z->ntake) {      /* thrown away along a curve (pose from the anim, not its path) */
        float b0[3], u = lf / (az_take_len(z->take[i]) > 1.0f ? az_take_len(z->take[i]) : 1.0f);
        az_take_pos(i, 0.0f, b0);
        float dx, dz, cx = (z->b[0] + z->b[2]) * 0.5f, cz = (z->b[1] + z->b[3]) * 0.5f;
        dx = cx - g_azs.tfrom[0]; dz = cz - g_azs.tfrom[2];   /* on the way he was knocked, through the zone */
        float l = rs_sqrtf(dx * dx + dz * dz);
        if (l < 0.5f) { dx = rs_sinf(g_azs.tyaw); dz = rs_cosf(g_azs.tyaw); l = 1.0f; }
        w[0] = b0[0] + dx / l * z->fling[0] * u;
        w[2] = b0[2] + dz / l * z->fling[0] * u;
        w[1] = b0[1] + 4.0f * z->fling[1] * u * (1.0f - u) - z->fling[2] * u * u;
    }
    if (t < L) {
        float u = t / L;
        for (int j = 0; j < 3; j++) w[j] = g_azs.tfrom[j] * (1.0f - u) + w[j] * u;
    }
    ar_pose_ctl(g_azs.tctl, z->take[i], lf);
    ar_put(p, w[0], w[1], w[2]);
    CYF(k + 0xD4u) = g_azs.tyaw;
    CYU(k + 8u) = (CYU(k + 8u) & ~(0x300u | 0x20000u)) | 0x2000000u | 8u;
    CYF(k + 0xB0u) = CYF(k + 0xB4u) = CYF(k + 0xB8u) = 0.0f;
    g_azs.tend[0] = w[0]; g_azs.tend[1] = w[1]; g_azs.tend[2] = w[2];
    for (u32 c = 0; c < z->ncue && c < 32u; c++) {          /* sounds and voices at their frames */
        AzCue *q = &g_azc[z->cue0 + c];
        if ((g_azs.tcued >> c) & 1u || F < (float)q->f) continue;
        g_azs.tcued |= 1u << c;
        if (!strcmp(q->bank, "voice")) rs_plyr_snd_req(f, q->ev);
        else if (!strcmp(q->bank, "shake")) az_shake(0.01f * (float)q->ev);
        else if (!strcmp(q->bank, "blood")) rs_cy_blood((u32)q->ev, 3u, f, k);
        else host_play_bank(q->bank, (u32)q->ev, 1.0f);
        if (ar_dbg()) printf("[take] frame %d: %s %d\n", (int)F, q->bank, q->ev);
    }
    {   /* the camera keeps him in view: cam= offset from him (world), else from behind his way and above */
        float o[3] = { 0.0f, 3.0f, -5.0f };
        if (z->has_cam) { o[0] = z->cam[0]; o[1] = z->cam[1]; o[2] = z->cam[2]; }
        else {
            float e[3]; az_take_pos(z->ntake - 1u, az_take_len(z->take[z->ntake - 1u]), e);
            float dx = e[0] - g_azs.tfrom[0], dz = e[2] - g_azs.tfrom[2], l = rs_sqrtf(dx * dx + dz * dz);
            if (l > 0.5f) { o[0] = -dx / l * 5.0f; o[2] = -dz / l * 5.0f; }
        }
        if (t < 1.5f) ar_camera(w[0] + o[0], w[1] + o[1], w[2] + o[2], w[0], w[1], w[2]);
        if (!(z->fling[0] > 0.0f && i + 1u == z->ntake)) {      /* thrown away: the camera stays and watches him go */
            CYF(0x00621708u) = w[0] + o[0]; CYF(0x0062170Cu) = w[1] + sunk + o[1]; CYF(0x00621710u) = w[2] + o[2];
        }
        CYF(0x00621714u) = w[0]; CYF(0x00621718u) = w[1] + sunk; CYF(0x0062171Cu) = w[2];
        CYF(0x00621724u) = CYF(0x00621728u) = 0.2f;
    }
    if (ar_dbg() == 2 && !(now & 15u)) printf("[take] t %d anim %u frame %.0f at %.2f %.2f %.2f\n", (int)t, i, lf, w[0], w[1], w[2]);
    if (!over) return 1;
    g_azs.tp = -1;
    return 0;
}
/* after a take that the victim survives: his own anims and fighter task again (stance) */
static void az_take_release(int p) {
    u32 k = ar_skel(p);
    if (k) CYU(k + 8u) = (CYU(k + 8u) & ~(0x300u | 0x20000u | 8u | 0x2000000u)) | g_azs.tbits;
    if (g_azs.tctl) { CYF(g_azs.tctl + 0x44u) = 1.0f; }
    u32 tk = *(u32 *)(p ? 0x00621094u : 0x00621028u);
    if (tk) ((void (*)(u32, u32))0x0013BB40u)(tk, 0x0006FE00u);
}
/* ------------------------------------------------------------------ drops (level transitions) */
static void az_drop_start(AzArena *a, u32 i, int p, u32 now) {
    AzZone *z = &a->z[i];
    u32 k = ar_skel(p), cp = *(u32 *)0x0046B8A8u;
    g_azs.dp = p; g_azs.dz = i; g_azs.dt0 = now; g_azs.dland = 0;
    g_azs.dfrom[0] = CYF(k + 0xA0u); g_azs.dfrom[1] = CYF(k + 0xA4u); g_azs.dfrom[2] = CYF(k + 0xA8u);
    g_azs.dto[0] = z->to[0]; g_azs.dto[1] = z->to[1]; g_azs.dto[2] = z->to[2];
    g_azs.dbits = CYU(k + 8u) & 0x300u;
    g_azs.dcam = cp ? CYU(cp + 0x30u) : 0u;
    ((void (*)(void))0x00020430u)();                                   /* both fighters' control idle */
    ((void (*)(int, float))0x00026BA0u)(p, z->to[1]);                  /* his ground: the floor he lands on */
    {   /* watch it from the side: middle of the way, 7 m off it */
        float mx = (g_azs.dfrom[0] + z->to[0]) * 0.5f, mz = (g_azs.dfrom[2] + z->to[2]) * 0.5f;
        float dx = z->to[0] - g_azs.dfrom[0], dz = z->to[2] - g_azs.dfrom[2], l = rs_sqrtf(dx * dx + dz * dz);
        float nx = l > 0.1f ? -dz / l : 1.0f, nz = l > 0.1f ? dx / l : 0.0f;
        float hy = (g_azs.dfrom[1] > z->to[1] ? g_azs.dfrom[1] : z->to[1]), ly = (g_azs.dfrom[1] + z->to[1]) * 0.5f;
        u32 co = *(u32 *)0x006217F8u;
        if (co && (CYF(co + 0xA0u) - mx) * nx + (CYF(co + 0xA8u) - mz) * nz < 0.0f) { nx = -nx; nz = -nz; }
        ar_camera(mx + nx * 7.0f, hy + 2.0f, mz + nz * 7.0f, mx, ly + 0.8f, mz);
    }
    if (z->ntake) az_take_start(a, i, p, now);
    if (ar_dbg()) printf("[arena] player %d drops (zone %u) from %.1f %.1f %.1f to %.1f %.1f %.1f\n", p + 1, i,
                         g_azs.dfrom[0], g_azs.dfrom[1], g_azs.dfrom[2], z->to[0], z->to[1], z->to[2]);
}
static void az_drop_tick(AzArena *a, u32 now) {
    int p = g_azs.dp;
    AzZone *z = &a->z[g_azs.dz];
    u32 k = ar_skel(p);
    float dy = g_azs.dto[1] - g_azs.dfrom[1], ady = dy < 0.0f ? -dy : dy;
    float T = 30.0f + 2.5f * ady + (z->arc > 0.0f ? 2.0f * z->arc : 0.0f);
    if (T > 110.0f) T = 110.0f;
    float t = (float)(now - g_azs.dt0) / T;
    if (z->ntake && !g_azs.dland) {             /* the arena's own anims take him down; then he lands where they end */
        if (g_azs.tp == p && az_take_tick(now)) return;
        g_azs.dto[0] = g_azs.tend[0]; g_azs.dto[2] = g_azs.tend[2];
        t = 1.0f;
    }
    if (t < 1.0f) {
        float x, y, zz;
        if (z->arc > 0.0f) {        /* straight up over the wall first, then across and down */
            float top = (g_azs.dfrom[1] > g_azs.dto[1] ? g_azs.dfrom[1] : g_azs.dto[1]) + z->arc;
            float u = t < 0.25f ? 0.0f : (t - 0.25f) / 0.75f;
            x = g_azs.dfrom[0] + (g_azs.dto[0] - g_azs.dfrom[0]) * u; zz = g_azs.dfrom[2] + (g_azs.dto[2] - g_azs.dfrom[2]) * u;
            if (t < 0.25f) { float r = t / 0.25f; y = g_azs.dfrom[1] + (top - g_azs.dfrom[1]) * (1.0f - (1.0f - r) * (1.0f - r)); }
            else y = top + (g_azs.dto[1] - top) * u * u;
        } else {
            float e = dy < 0.0f ? t * t : 1.0f - (1.0f - t) * (1.0f - t);
            x = g_azs.dfrom[0] + (g_azs.dto[0] - g_azs.dfrom[0]) * t; zz = g_azs.dfrom[2] + (g_azs.dto[2] - g_azs.dfrom[2]) * t;
            y = g_azs.dfrom[1] + dy * e + 1.2f * rs_sinf(3.14159f * t);
        }
        if (ar_dbg() == 2 && (now & 7u) == 0u) printf("[drop] t %.2f was %.2f %.2f %.2f put %.2f %.2f %.2f\n", t, CYF(k + 0xA0u), CYF(k + 0xA4u), CYF(k + 0xA8u), x, y, zz);
        ar_put(p, x, y, zz);
        CYU(k + 8u) = (CYU(k + 8u) & ~0x300u) | 0x2000000u;   /* bit 25 on either: no keep-together clamp (FUN_00068E90) */
        {   /* the attacker jumps after him (the game keeps the two fighters close: alone he was held back) */
            float dx = g_azs.dto[0] - g_azs.dfrom[0], dz = g_azs.dto[2] - g_azs.dfrom[2], l = rs_sqrtf(dx * dx + dz * dz);
            u32 k2 = ar_skel(1 - p);
            if (l > 0.5f && k2 && t > 0.15f) {
                float f = t < 0.3f ? (t - 0.15f) / 0.15f : 1.0f;          /* blend from where he stands */
                float ax = x - dx / l * 2.2f, az2 = zz - dz / l * 2.2f, ay = y - 0.5f;
                ar_put(1 - p, CYF(k2 + 0xA0u) + (ax - CYF(k2 + 0xA0u)) * f, CYF(k2 + 0xA4u) + (ay - CYF(k2 + 0xA4u)) * f,
                       CYF(k2 + 0xA8u) + (az2 - CYF(k2 + 0xA8u)) * f);
                CYU(k2 + 8u) &= ~0x300u;
                ((void (*)(int, float))0x00026BA0u)(1 - p, g_azs.dto[1]);
            }
        }
        {   /* the camera follows him from behind and above (a fixed side shot was often behind a wall) */
            float dx = g_azs.dto[0] - g_azs.dfrom[0], dz = g_azs.dto[2] - g_azs.dfrom[2], l = rs_sqrtf(dx * dx + dz * dz);
            float ox = l > 0.5f ? dx / l : 0.0f, oz = l > 0.5f ? dz / l : 1.0f;
            CYF(0x00621708u) = x - ox * 4.5f; CYF(0x0062170Cu) = y + 3.0f; CYF(0x00621710u) = zz - oz * 4.5f;
            CYF(0x00621714u) = x; CYF(0x00621718u) = y + 0.3f; CYF(0x0062171Cu) = zz;
            CYF(0x00621724u) = CYF(0x00621728u) = 0.35f;
        }
        return;
    }
    float dx = g_azs.dto[0] - g_azs.dfrom[0], dz = g_azs.dto[2] - g_azs.dfrom[2], l = rs_sqrtf(dx * dx + dz * dz);
    if (l < 0.1f) { dx = 1.0f; dz = 0.0f; l = 1.0f; }
    float ax = g_azs.dto[0] - dx / l * 2.2f, az = g_azs.dto[2] - dz / l * 2.2f;
    if (!g_azs.dland) {                                                /* landed: the fight goes on down there */
        g_azs.dland = now ? now : 1u;
        if (z->ntake) az_take_release(p);
        ar_put(p, g_azs.dto[0], g_azs.dto[1], g_azs.dto[2]);
        CYU(k + 8u) = (CYU(k + 8u) & ~0x300u) | g_azs.dbits;
        ((void (*)(float))0x0002D020u)(g_azs.dto[1]);                 /* floor, both grounds, camera floor */
        float at[3] = { g_azs.dto[0], g_azs.dto[1] + 0.2f, g_azs.dto[2] }, up[3] = { 0.0f, 1.0f, 0.0f };
        ar_burst(AF_DUST, at, 14, up, 0.03f, 0.01f, 0.5f, 0.55f);
        az_shake(0.07f);
        az_damage(p, z->dmg);
        if (ar_dbg()) printf("[arena] player %d landed on floor %.2f\n", p + 1, g_azs.dto[1]);
    }
    /* the attacker follows (held there a moment: his own attack's root motion would take him back) */
    ar_put(1 - p, ax, g_azs.dto[1], az);
    {   u32 k2 = ar_skel(1 - p); if (k2) CYU(k2 + 8u) &= ~0x300u; }
    CYF(0x00621708u) = (g_azs.dto[0] + ax) * 0.5f - dz / l * 5.5f; CYF(0x0062170Cu) = g_azs.dto[1] + 2.4f;
    CYF(0x00621710u) = (g_azs.dto[2] + az) * 0.5f + dx / l * 5.5f;
    CYF(0x00621714u) = (g_azs.dto[0] + ax) * 0.5f; CYF(0x00621718u) = g_azs.dto[1] + 1.0f; CYF(0x0062171Cu) = (g_azs.dto[2] + az) * 0.5f;
    if (now - g_azs.dland < 25u) return;
    {   u32 k2 = ar_skel(1 - p); if (k2) CYU(k2 + 8u) |= g_azs.dbits; }
    CYU(k + 8u) &= ~0x2000000u;
    ((void (*)(void))0x00020470u)();                                   /* control back */
    if (g_azs.dcam) ((void (*)(u32, u32))0x0004EC90u)(g_azs.dcam, 1u);
    g_azs.lvl = 1; g_azs.lfloor = g_azs.dto[1];
    g_azs.cool[0] = g_azs.cool[1] = now ? now : 1u;
    if (z->flags & AZF_START) for (int j = 0; j < 4; j++) g_azs.lsp[j] = z->st[j];
    else { g_azs.lsp[0] = g_azs.dto[0] - 1.5f; g_azs.lsp[1] = g_azs.dto[2]; g_azs.lsp[2] = g_azs.dto[0] + 1.5f; g_azs.lsp[3] = g_azs.dto[2]; }
    g_azs.dp = -1;
}
static void az_tick(u32 step) {
    int n = az_cur();
    if (n < 0) { g_azs.arena = -1; az_finish_off(0); return; }
    AzArena *a = &g_az[n];
    if (!a->nz && !a->ne && !a->spawn) return;
    if (!rs_fighter(0) || !rs_fighter(1) || !ar_skel(0) || !ar_skel(1)) return;
    u32 now = CYU(0x0061C3F8u);
    if (a->ne && *(u32 *)0x0062162Cu != (u32)az_coll_cb && *(u32 *)0x0062162Cu != (u32)ar_coll_cb) {
        u32 cur = *(u32 *)0x0062162Cu;
        g_az_prev_cb = cur ? (ar_coll_t)cur : 0;
        *(u32 *)0x0062162Cu = (u32)az_coll_cb;
    }
    /* round start: a new match (other skeletons) or health refilled */
    int other = n != g_azs.arena;
    int fresh = other || ar_skel(0) != g_azs.skel[0] || ar_skel(1) != g_azs.skel[1];
    for (int p = 0; p < 2; p++) if (*az_hp(p) > g_azs.hp[p] + 0.3f) fresh = 1;
    int match = other || ar_skel(0) != g_azs.skel[0] || ar_skel(1) != g_azs.skel[1];
    g_azs.arena = n; g_azs.skel[0] = ar_skel(0); g_azs.skel[1] = ar_skel(1);
    if (match) { g_azs.floor0 = CYF(0x00620F54u); g_azs.lvl = 0; g_azs.dp = -1; g_azs.held = 0; g_azs.tp = -1; g_azs.trapped = 0; }
    if (CYU(0x00620F20u) & 0x10u) g_azs.trapped = 1;           /* a stock death trap's stage fatality is running */
    if (fresh) {
        if (other) memset(g_azs.broken, 0, sizeof g_azs.broken);     /* parts of another arena: don't touch */
        az_new_round(a, n);
    }
    g_azs.hp[0] = *az_hp(0); g_azs.hp[1] = *az_hp(1);
    if (!step) return;
    az_debris_tick(step);
    /* start points: held while the round starts; the game moves fighters to its own spots too, so a jump of
     * more than 1.5 m in one tick (not knocked) starts the hold again */
    for (int p = 0; (a->spawn || g_azs.lvl) && p < 2; p++) {
        u32 k = ar_skel(p);
        float x = CYF(k + 0xA0u), z = CYF(k + 0xA8u), dx = x - g_azs.last[p][0], dz = z - g_azs.last[p][2];
        if (now - g_azs.round_t < 600u && dx * dx + dz * dz > 2.25f && !az_knocked(p, 0)) g_azs.hold = g_azs.hold > 40u ? g_azs.hold : 40u;
    }
    /* a round on another floor (a stock trap dropped the fight to a lower level): the level's own start points */
    float fl = CYF(0x00620F54u) - g_azs.floor0;
    if (g_azs.hold && !g_azs.lvl && (fl > 0.5f || fl < -0.5f)) {
        if (ar_dbg()) printf("[arena] round on another floor (%.2f): start points not held\n", CYF(0x00620F54u));
        g_azs.hold = 0;
    }
    if (g_azs.hold) {
        g_azs.hold = g_azs.hold > step ? g_azs.hold - step : 0u;
        if (!g_azs.hold && ar_dbg()) {
            u32 co = *(u32 *)0x006217F8u;
            printf("[arena] start points held: p1 %.2f %.2f p2 %.2f %.2f, camera %.2f %.2f %.2f\n", CYF(ar_skel(0) + 0xA0u),
                   CYF(ar_skel(0) + 0xA8u), CYF(ar_skel(1) + 0xA0u), CYF(ar_skel(1) + 0xA8u), co ? CYF(co + 0xA0u) : 0.f,
                   co ? CYF(co + 0xA4u) : 0.f, co ? CYF(co + 0xA8u) : 0.f);
        }
        for (int p = 0; p < 2; p++) {
            u32 k = ar_skel(p);
            const float *sp = g_azs.lvl ? g_azs.lsp : a->sp;
            float tx = sp[2 * p], tz = sp[2 * p + 1], dx = CYF(k + 0xA0u) - tx, dz = CYF(k + 0xA8u) - tz;
            if (dx * dx + dz * dz > 0.0025f) ar_put(p, tx, CYF(k + 0xA4u), tz);
        }
    }
    for (int p = 0; p < 2; p++) {
        u32 k = ar_skel(p);
        g_azs.last[p][0] = CYF(k + 0xA0u); g_azs.last[p][1] = CYF(k + 0xA4u); g_azs.last[p][2] = CYF(k + 0xA8u);
    }
    int over = *az_hp(0) <= 0.0f || *az_hp(1) <= 0.0f;
    if (ar_dbg() == 2 && now % 30u < step) {
        u32 co = *(u32 *)0x006217F8u;
        printf("[zones] t %u p1 %.1f %.1f %.1f p2 %.1f %.1f %.1f cam %.1f %.1f %.1f floor %.2f\n", now, CYF(ar_skel(0) + 0xA0u),
               CYF(ar_skel(0) + 0xA4u), CYF(ar_skel(0) + 0xA8u), CYF(ar_skel(1) + 0xA0u), CYF(ar_skel(1) + 0xA4u), CYF(ar_skel(1) + 0xA8u),
               co ? CYF(co + 0xA0u) : 0.f, co ? CYF(co + 0xA4u) : 0.f, co ? CYF(co + 0xA8u) : 0.f, CYF(0x00620F54u));
    }
    if (g_azs.dp >= 0) { az_drop_tick(a, now); return; }
    /* zones */
    for (int p = 0; p < 2; p++) {
        u32 k = ar_skel(p);
        if (g_azs.held == p + 1) {                          /* the body stays as the take left it */
            ar_pose_ctl(g_azs.tctl, g_azs.hrec, g_azs.hf);
            ar_put(p, g_azs.tend[0], g_azs.tend[1], g_azs.tend[2]);
            CYF(k + 0xD4u) = g_azs.tyaw;
            CYU(k + 8u) = (CYU(k + 8u) & ~(0x300u | 0x20000u)) | 0x2000000u | 8u;
            CYF(k + 0xB0u) = CYF(k + 0xB4u) = CYF(k + 0xB8u) = 0.0f;
            continue;
        }
        if (g_azs.falling[p] && g_azs.tp == p) {            /* a death take runs; then he is gone (hide) or dead where it ends */
            if (az_take_tick(now)) continue;
            AzZone *tz = &a->z[g_azs.tz];
            if (tz->flags & AZF_STAY) {         /* dead where the take ended, in its last pose (impaled, crushed...) */
                g_azs.held = p + 1; g_azs.hrec = tz->take[tz->ntake - 1u]; g_azs.hf = az_take_len(g_azs.hrec);
                g_azs.hy = g_azs.tor[tz->ntake - 1u][1];
                ((void (*)(int, float))0x00026BA0u)(p, g_azs.hy);
                az_kill(p);
                continue;
            }
            if (tz->flags & AZF_HIDE) {         /* out of sight under the zone (the next round starts him from near there) */
                ar_put(p, (tz->b[0] + tz->b[2]) * 0.5f, CYF(0x00620F54u) - 35.0f, (tz->b[1] + tz->b[3]) * 0.5f);
                g_azs.crush[p] = now - 18u; g_azs.cbits[p] = 0;
            }
            else az_kill(p);
            continue;
        }
        if (g_azs.falling[p] && g_azs.crush[p]) {           /* crushed in the trap: blood, then out of sight */
            u32 t = now - g_azs.crush[p];
            if (t < 18u) {
                CYF(k + 0xB0u) = CYF(k + 0xB4u) = CYF(k + 0xB8u) = 0.0f;
                CYU(k + 8u) &= ~0x300u;
            }
            if (t < 24u && (t % 3u) < step) {
                float at[3] = { CYF(k + 0xA0u), CYF(k + 0xA4u) + 0.9f, CYF(k + 0xA8u) }, up[3] = { 0.0f, 1.0f, 0.0f };
                ar_burst(AF_BLOOD, at, 14, up, 0.06f, 0.05f, 0.35f, 0.14f);
            }
            /* out of sight, but standing on a ground of his own down there: the round only ends once the
             * KO'd fighter has landed (hovering above his ground kept the screen black for good) */
            if (t >= 18u && CYF(k + 0xA4u) > CYF(0x00620F54u) - 30.0f) {
                float g = CYF(0x00620F54u) - 35.0f;
                ((void (*)(int, float))0x00026BA0u)(p, g);
                ar_put(p, CYF(k + 0xA0u), g + 0.3f, CYF(k + 0xA8u));
                CYF(k + 0xB0u) = CYF(k + 0xB4u) = CYF(k + 0xB8u) = 0.0f;
                CYU(k + 8u) |= g_azs.cbits[p];
            }
            if (t >= 18u) az_kill(p);
            continue;
        }
        if (g_azs.falling[p]) {                             /* off the edge: down he goes, then the round is his loss */
            if (CYF(k + 0xA4u) > CYF(0x00620F54u) - 30.0f && CYF(k + 0xB4u) > -0.06f) CYF(k + 0xB4u) -= 0.01f * (float)step;
            CYU(k + 8u) &= ~0x300u;                         /* no floor contact pulling him back up */
            if (CYF(k + 0xA4u) < CYF(0x00620F54u) - 4.0f || now - g_azs.fell_t[p] > 150u) az_kill(p);
            continue;
        }
        for (u32 i = 0; i < a->nz; i++) {
            AzZone *z = &a->z[i];
            if (z->kind == AZ_HAZARD) {
                if (!over && az_in(z, p, 0.0f)) az_damage(p, z->dmg * (float)step / 60.0f);
                continue;
            }
            if (z->kind == AZ_WALL && g_azs.broken[i]) continue;
            if (!az_in(z, p, z->reach > 0.35f ? z->reach : 0.35f)) continue;
            if ((z->kind == AZ_EDGE || z->kind == AZ_DROP) && now - g_azs.cool[p] < 150u && g_azs.cool[p]) continue;  /* just landed */
            if (z->kind == AZ_EDGE || z->kind == AZ_DROP) {    /* not before the game has put him back for this round */
                float dy = CYF(k + 0xA4u) - CYF(0x00620F54u);
                if (now - g_azs.round_t < 90u || dy < -2.0f || dy > 6.0f) continue;
            }
            if (!over && z->kind != AZ_BLOCK && az_knocked(p, z->kind == AZ_EDGE || z->kind == AZ_DROP)) {
                if (z->kind == AZ_DROP) {
                    if (!az_in(z, p, z->reach)) continue;
                    az_drop_start(a, i, p, now);
                    return;
                }
                if (z->kind == AZ_EDGE) {
                    if (!az_in(z, p, z->reach)) continue;
                    g_azs.falling[p] = 1; g_azs.fell_t[p] = now;
                    if (z->ntake && g_azs.tp < 0) {         /* the arena's own death anims */
                        ((void (*)(void))0x00020430u)();
                        ((void (*)(int, float))0x00026BA0u)(p, CYF(0x00620F54u) - 40.0f);
                        az_take_start(a, i, p, now);
                        if (g_azs.tp == p) { if (ar_dbg()) printf("[arena] player %d: trap take at zone %u\n", p + 1, i); break; }
                    }
                    if (z->flags & (AZF_BLOOD | AZF_HIDE)) {
                        float at[3] = { CYF(k + 0xA0u), CYF(k + 0xA4u) + 0.9f, CYF(k + 0xA8u) }, up[3] = { 0.0f, 1.0f, 0.0f };
                        ar_burst(AF_BLOOD, at, 40, up, 0.08f, 0.06f, 0.4f, 0.16f);
                        az_shake(0.06f);
                    }
                    if (z->flags & AZF_HIDE) { g_azs.crush[p] = now ? now : 1u; g_azs.cbits[p] = CYU(k + 8u) & 0x300u; }
                    ((void (*)(int, float))0x00026BA0u)(p, CYF(0x00620F54u) - 40.0f);  /* his ground is far below */
                    ((void (*)(void))0x00020430u)();                                   /* both fighters' control idle */
                    {   /* watch him drop, from the side the fight camera is on (the next round's camera starts
                         * from where this one is: from the fighters' line it came back on the other side) */
                        u32 co = *(u32 *)0x006217F8u;
                        float side = co && CYF(co + 0xA8u) < 0.0f ? -1.0f : 1.0f, x = CYF(k + 0xA0u), zz = CYF(k + 0xA8u);
                        if (z->flags & AZF_OPEN) {      /* a pit / machine at the arena's side: from the middle's side, above */
                            float l = rs_sqrtf(x * x + zz * zz), ox = l > 0.5f ? x / l : 0.0f, oz = l > 0.5f ? zz / l : side;
                            int hid = (z->flags & AZF_HIDE) != 0;
                            ar_camera(x - ox * 6.0f, CYF(0x00620F54u) + (hid ? 2.5f : 4.0f), zz - oz * 6.0f,
                                      x, CYF(0x00620F54u) + (hid ? 0.8f : -2.0f), zz);
                        } else
                        ar_camera(x * 0.6f, CYF(0x00620F54u) + 2.5f, zz + side * 4.5f, x, CYF(0x00620F54u) - 2.5f, zz);
                    }
                    if (ar_dbg()) printf("[arena] player %d falls off at zone %u\n", p + 1, i);
                    break;
                }
                g_azs.broken[i] = 1;                                                   /* breakable wall */
                g_az_parts_hit = 0;
                if (z->part) az_part(z->part, 0, 0);
                u32 hid = g_az_parts_hit;
                if (z->show) {
                    az_part(z->show, 1, 0);
                    if (ar_dbg()) printf("[arena] broken look: part %X (%u shown)\n", z->show, g_az_parts_hit);
                }
                if (z->ndebris) az_debris_burst(z, k);
                g_az_parts_hit = hid;
                az_shake(0.08f);
                az_damage(p, z->dmg);
                if (ar_dbg()) printf("[arena] player %d breaks wall zone %u (part %X: %u hidden)\n", p + 1, i, z->part, g_az_parts_hit);
                continue;
            }
            /* solid: push him out the nearest side */
            if ((z->flags & AZF_OPEN)) continue;
            if ((z->kind == AZ_WALL || z->kind == AZ_BLOCK) && (z->turn != 0.0f || (z->flags & AZF_ROUND))) {
                az_push_local(z, p, k);                 /* props: turned boxes and round ones too */
                continue;
            }
            if (z->turn != 0.0f || (z->flags & AZF_ROUND)) continue;
            float x = CYF(k + 0xA0u), zz = CYF(k + 0xA8u), m = 0.36f;
            float dl = x - (z->b[0] - m), dr = z->b[2] + m - x, df = zz - (z->b[1] - m), db = z->b[3] + m - zz;
            float best = dl; int side = 0;
            if (dr < best) { best = dr; side = 1; }
            if (df < best) { best = df; side = 2; }
            if (db < best) { side = 3; }
            if (side == 0) x = z->b[0] - m; else if (side == 1) x = z->b[2] + m; else if (side == 2) zz = z->b[1] - m; else zz = z->b[3] + m;
            ar_put(p, x, CYF(k + 0xA4u), zz);
        }
    }
    /* events */
    for (u32 i = 0; i < a->ne; i++) {
        AzEvent *e = &a->e[i];
        if (e->when == AZW_EVERY && !over && e->warg > 0.0f) {
            u32 per = (u32)(e->warg * 60.0f);
            if (per && now != g_azs.round_t && (now - g_azs.round_t) % per < step) az_fire(a, e, -1);
        } else if (e->when == AZW_LOW && !over) {
            for (int p = 0; p < 2; p++)
                if (!g_azs.low[i][p] && *az_hp(p) < e->warg) { g_azs.low[i][p] = 1; az_fire(a, e, p); }
        }
    }
    for (int p = 0; p < 2; p++) {
        int zn = az_zone_of(a, p);
        u32 was = g_azs.inzone[p];
        g_azs.inzone[p] = (u32)(zn + 1);
        if (zn >= 0 && (u32)(zn + 1) != was && !over)
            for (u32 i = 0; i < a->ne; i++) if (a->e[i].when == AZW_ZONE && (int)a->e[i].warg == zn) az_fire(a, &a->e[i], p);
    }
}

/* ------------------------------------------------------------------ plugin API */
int mkd_arena_loaded(void) {
    int n = az_cur();
    if (n < 0) return 0;
    if (!g_pl_cur_mod) return 1;
    const char *b = g_pl_cur_mod;
    for (const char *q = g_pl_cur_mod; *q; q++) if (*q == '/' || *q == '\\') b = q + 1;
    return g_az[n].mod[0] && rs_streq_ci(b, g_az[n].mod);
}
int mkd_on_arena_event(const char *name, void (*fn)(int)) {
    if (!name || !fn || g_az_ncb >= 32u) return -1;
    AzCb *c = &g_az_cb[g_az_ncb++];
    u32 k = 0;
    while (name[k] && k < sizeof c->name - 1) { c->name[k] = name[k]; k++; }
    c->name[k] = 0;
    c->fn = fn;
    c->mod = 0;
    if (g_pl_cur_mod) {                         /* compare by the mod folder's name */
        const char *b = g_pl_cur_mod;
        for (const char *q = g_pl_cur_mod; *q; q++) if (*q == '/' || *q == '\\') b = q + 1;
        c->mod = rs_strdup_game(b);
    }
    return 0;
}
void mkd_arena_part_show(u32 part, int on) { if (az_cur() >= 0) az_part(part, on, 0); }
void mkd_arena_part_move(u32 part, const float *xyz) { if (az_cur() >= 0 && xyz) az_part(part, 1, xyz); }
void mkd_camera_shake(float s) { az_shake(s); }
void mkd_fighter_pos(int p, float *xyz) {
    u32 k = (p == 0 || p == 1) ? ar_skel(p) : 0u;
    if (!xyz) return;
    xyz[0] = k ? CYF(k + 0xA0u) : 0.0f; xyz[1] = k ? CYF(k + 0xA4u) : 0.0f; xyz[2] = k ? CYF(k + 0xA8u) : 0.0f;
}
void mkd_fighter_damage(int p, float a) { if (p == 0 || p == 1) az_damage(p, a); }
int mkd_arena_zone(int p) {
    int n = az_cur();
    return n >= 0 && (p == 0 || p == 1) ? az_zone_of(&g_az[n], p) : -1;
}
