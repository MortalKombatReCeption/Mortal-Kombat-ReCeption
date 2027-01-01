/*
 * arena.inc.c - extra arenas in the arena select list, from mods/<id>/arena.ini (MODDING_REFERENCE.md).
 * #included by recomp_host.c after roster.inc.c.
 *
 *   [arena]
 *   name   = BO' RAI CHO'S SCHOOL
 *   pack   = kon_earthrealm_0.ssf    ; a pack the game's executable knows
 *   file   = art/da_acidbath.ssf     ; instead of pack: a file in the mod's files folder, sections <x>.sec + <x>.mko
 *                                    ; (with pack = too: a copy of that stock arena, its sections named like the pack's)
 *   module = earth_0.mko             ; the arena's script module in it ("*_data": model section, collision, lights)
 *   music  = courtyard               ; whose music (see ar_music); leave out to keep the module's own
 *   mission = 1                    ; the Konquest mission the arena's script should see (see ar_startup)
 *   part   = 1 0 0 0 0 KON_TATAMI    ; only for a model that is a box of parts: see ar_parts()
 *   image  = arena.png               ; (read by mkd_pc) picture for the select screen
 *   trap   = 77 -1.5 12.6 9.9 SB_TRAIN 15.9 ; death trap: wall id, floor below, |z| of the track, |z| of the edge, train,
 *                                         |z| of the far tunnel wall
 *
 * The game: stage table 0x3E4B00 (16 bytes: pack, module name, title-string id, flags; 35 rows, 0x23 = "no stage"),
 * select list 0x3F9000 (16 bytes: stage id, name, BGS_x texture in pselect.ssf, icon flags; 22 rows). Both are copied
 * here with room for more, and the code that reads them is repointed. New stage ids start at 0x24.
 * mkd_pc decodes the picture to /dev/shm/mkd_arena_<line of MKD_MOD_ARENAS>.raw (u32 w, h, then BGRA rows).
 */
#define AR_BASE  0x24u
#define AR_MAX   96u
#define AR_STOCK 22u
static u32 g_ar_stage[(AR_BASE + AR_MAX) * 4u], g_ar_list[(AR_STOCK + AR_MAX) * 4u];
static u32 g_ar_n, g_ar_end ASM_NAME(g_ar_end) = AR_BASE;
static u32 g_ar_dojo;                    /* stage id of mods/arena_dojo (FATALITY PRACTICE's arena), 0 = not installed */
#define AR_PARTS 16u
typedef struct { u32 id; float x, y, z; u32 yaw; char tex[32]; } ArPart;
typedef struct { u32 raster, tex, data, w, h; u32 rw[0x20], ras[0x80], d3d[8]; const u32 *music; u32 mission, nparts; ArPart part[AR_PARTS]; u32 own, ndrift, drift_id[16]; float drift[16][3]; u32 nplace, place_id[24], place_obj; float place[24][4];
                u32 trap_id; float trap_floor, trap_track, trap_edge, trap_wall; char trap_model[32];
                u32 trap_anim[2], trap_hit[2], trap_wallf[2], trap_land[2]; float trap_origin;
                char trap_bank[24]; int trap_snd[6]; float trap_tr[5]; int trap_tr_set;
                u32 ntv, trap_head; int tv_frame[6], tv_idx[6];
                u32 intro, intro_n; char intro_m[3][24]; char intro_bank[24]; int intro_snd[2];   /* "intro =" camera shot (MKDCAM01) */      /* trap_voice: anim frame -> victim voice (-1 = stop it) */   /* trap_sound: bank, wall land train hit horn scream */
                u32 nnozw, nozw_decal; char nozw[16][32];
                u32 nbank, bank_id[4]; char bank_name[4][32];
                u32 nact; struct ArActor *act;
                u32 nmorph; struct ArMorph *morph;
                u32 nflare; float sun[3], flare_k[8]; char flare_tex[8][24];
                u32 nslosh, slosh_id[4]; float slosh_amp[4];
                u32 souls; float soul_c[2]; char soul_tex[2][24];
                u32 bgnd[33];
                float dfl[6]; u32 ndfl;
                float fat_hide; u32 is_begin, is_end; } ArArena;   /* intro_script = <begin func #> <end func #> */   /* fatality_hide = <y>: stage-fatality victim hidden above that height */   /* drop_floors = <floor heights>: own-script level drops (mkarena.inc.c) */   /* arena_anim = <slot> <file.mka>: the 0x6221E0 table (ids 3000 + slot) */
/* "actor = MODEL x y z turn scale speed anim.mka [anim.mka ...]": a jointed model of the arena's own pack (a type-4
 * item, e.g. Deadly Alliance's Drum Arena spectators and drummers) standing there, playing its animations (files
 * next to the .ini, MKA version 3) one after another, a random one each time, from a random frame. turn in degrees. */
#define AR_ACTORS 40u
typedef struct ArActor { char model[24]; float pos[3], yaw, scale, speed; u32 nanim, anim[6], obj, oid, ctl, cid, fail, rec; } ArActor;
/* "morph = <file.morph>": a part whose two shapes are blended by keyframes (Deadly Alliance's Drum Arena banners,
 * RpMorph in DA, DA 0xD4C30 / 0xD4DB0). The file (next to the .ini): "MKDM", u32 vertices, u32 keys, the vertex
 * positions of shape 0 and of shape 1 (3 floats each, the part's own space), then keys {u32 frame, f32 weight}
 * (the last key's frame = loop length). The part's vertex buffer is found when it is drawn (its first two
 * positions = shape 0), then every tick its positions = shape 0 + (shape 1 - shape 0) * weight. */
#define AR_MORPHS 8u
typedef struct ArMorph { u32 nv, nkey, vb, stride; float *base, *tgt, *kw; u32 *kf; float last; } ArMorph;
static void ar_root(u32 rec, float f, float *o);
static float fabsf_(float x);
static ArArena g_ar[AR_MAX];

static const struct { const char *name; u32 f[9]; } ar_music[] = {   /* bank ids and sound ids, words 14..22 of the module's data */
    { "beetlelair",   { 0x0D, 0x1E, 0xFFFFFFFF, 0x4F, 0x1B22, 0x1B23, 0xFFFFFFFF, 0x1B24, 0x1B25 } },
    { "courtyard",    { 0x1A, 0x6E, 0xFFFFFFFF, 0x4F, 0x1B4A, 0x1B4B, 0xFFFFFFFF, 0x1B4C, 0x1B4D } },
    { "kangtomb",     { 0x0C, 0x2D, 0xFFFFFFFF, 0x51, 0x1B1E, 0x1B1F, 0xFFFFFFFF, 0x1B20, 0x1B21 } },
    { "livingforest", { 0x18, 0x6E, 0xFFFFFFFF, 0x4F, 0x1B52, 0x1B53, 0xFFFFFFFF, 0x1B54, 0x1B55 } },
    { "nexus",        { 0x12, 0x2F, 0xFFFFFFFF, 0x4F, 0x1B36, 0x1B37, 0x129,      0x1B38, 0x1B39 } },
    { "portal",       { 0x19, 0x6E, 0x31,       0x4F, 0x1B5A, 0x1B5B, 0xFFFFFFFF, 0x1B5C, 0x1B5D } },
    { "thepit",       { 0x1B, 0x6E, 0x34,       0x4F, 0x1B56, 0x1B57, 0xFFFFFFFF, 0x1B58, 0x1B59 } },
};

/* the pack descriptor of an .ssf the game knows (record {name, pack, 4} with pack[0] == record) */
static u32 ar_find_pack(const char *file) {
    for (u32 a = 0x003E3580u; a + 12 <= 0x00640000u; a += 4) {
        u32 nm = *(u32 *)a, pk = *(u32 *)(a + 4);
        if (*(u32 *)(a + 8) != 4u || nm < 0x00380880u || nm >= 0x003E3580u) continue;
        if (pk < 0x00380880u || pk >= 0x00640000u || (pk & 3u) || *(u32 *)pk != a) continue;
        if (rs_streq_ci((const char *)nm, file)) return pk;
    }
    return 0;
}
/* A mod's own arena file: two sections, <x>.sec (model, textures, ring) and <x>.mko. With `like` (the pack descriptor
 * of a stock arena, arena.ini "pack =" next to "file =": an edited copy of that arena made by the arena editor) the
 * file has that pack's sections in the same order, and they are registered under its section names and types. */
static char g_ar_xsec[8][40];
static u32 g_ar_xtype[8], g_ar_nx;          /* "section =" lines of the arena being read */
static u32 ar_own_pack(const char *ini, const char *file, u32 like) {
    char path[600];
    u32 n = 0, cut = 0, hd[8 + 4 * 32];
    while (ini[n] && n < 400u) { path[n] = ini[n]; n++; if (path[n - 1u] == '/') cut = n; }
    n = cut;
    /* mods/<id>/arenas/<x>.ini: the files are in mods/<id>/files */
    if (n > 8u && !memcmp(path + n - 8u, "/arenas/", 8u)) n -= 7u;
    for (const char *q = "files/"; *q; q++) path[n++] = *q;
    for (const char *q = file; *q && n < sizeof path - 1; q++) path[n++] = *q;
    path[n] = 0;
    u32 nsec = 2;
    if (like) { nsec = 0; while (nsec < 24u && *(u32 *)(like + 12 + 12 * nsec)) nsec++; }
    u32 nbase = nsec;
    nsec += g_ar_nx;
    int fd = open(path, 0), got = fd < 0 ? -1 : read(fd, hd, (8 + 4 * nsec) * 4);
    if (fd >= 0) close(fd);
    if (got != (int)((8 + 4 * nsec) * 4) || hd[4] != nsec) {
        printf("[arena] %s is missing or not an arena file (%u sections expected)\n", path, nsec); return 0;
    }
    u32 *pack = (u32 *)game_alloc((3 + 3 * (nsec + 1)) * 4, 16u), *recs = (u32 *)game_alloc((nsec + 1) * 12, 16u);
    const char *base = file;
    for (const char *c = file; *c; c++) if (*c == '/') base = c + 1;
    char sec[64];
    u32 k = 0;
    while (base[k] && base[k] != '.' && k < 56u) { sec[k] = base[k]; k++; }
    recs[0] = (u32)rs_strdup_game(base); recs[1] = (u32)pack; recs[2] = 4u;
    pack[0] = (u32)recs; pack[1] = pack[2] = 0;
    for (u32 i = 0; i < nsec; i++) {
        u32 *r = recs + 3 * (i + 1);
        if (i >= nbase) {
            r[0] = (u32)rs_strdup_game(g_ar_xsec[i - nbase]); r[2] = g_ar_xtype[i - nbase];
        } else if (like) {
            u32 *lr = *(u32 **)(like + 12 + 12 * i);
            r[0] = lr[0]; r[2] = lr[2];
        } else {
            memcpy(sec + k, i ? ".mko" : ".sec", 5);
            r[0] = (u32)rs_strdup_game(sec); r[2] = i ? 3u : 1u;
        }
        r[1] = (u32)pack;
        pack[3 + 3 * i] = (u32)r; pack[4 + 3 * i] = hd[8 + 4 * i]; pack[5 + 3 * i] = hd[9 + 4 * i];
        if (r[2] == 1u && hd[9 + 4 * i] > g_ar_big) g_ar_big = hd[9 + 4 * i];
    }
    pack[3 + 3 * nsec] = pack[4 + 3 * nsec] = pack[5 + 3 * nsec] = 0;
    if (like) printf("[arena] %s: %u sections named like the stock pack\n", base, nsec);
    if (g_ar_nx) printf("[arena] %s: %u more section(s), first %s\n", base, g_ar_nx, g_ar_xsec[0]);
    return (u32)pack;
}
static int ar_pack_has(u32 pk, const char *section) {
    for (u32 i = 0; i < 64u; i++) {
        u32 rec = *(u32 *)(pk + 12 + 12 * i);
        if (!rec) return 0;
        if (rs_streq_ci(*(const char **)rec, section)) return 1;
    }
    return 0;
}

/* the select-screen picture: swizzled 32-bit pixels in GPU memory */
static void ar_image(ArArena *ar, u32 line) {
    char path[40] = "/dev/shm/mkd_arena_00.raw";
    path[19] = (char)('0' + line / 10u % 10u); path[20] = (char)('0' + line % 10u);
    int fd = open(path, 0);
    u32 hd[2];
    if (fd < 0) return;
    if (read(fd, hd, 8) == 8 && hd[0] >= 8u && hd[0] <= 1024u && hd[1] >= 8u && hd[1] <= 1024u && !(hd[0] & (hd[0] - 1u)) && !(hd[1] & (hd[1] - 1u))) {
        u32 w = hd[0], h = hd[1], *px = (u32 *)contig_alloc(w * h * 4u, 0x1000u);
        static u32 row[1024];
        for (u32 y = 0; px && y < h; y++) {
            u32 got = 0;
            while (got < w * 4u) { int r = read(fd, (u8 *)row + got, w * 4u - got); if (r <= 0) break; got += (u32)r; }
            for (u32 x = 0; x < w; x++) {
                u32 o = 0, sh = 0;
                for (u32 b = 1; b < w || b < h; b <<= 1) {
                    if (b < w) { if (x & b) o |= 1u << sh; sh++; }
                    if (b < h) { if (y & b) o |= 1u << sh; sh++; }
                }
                px[o] = row[x];
            }
        }
        if (px) { ar->data = (u32)px; ar->w = w; ar->h = h; }
    }
    close(fd);
}
/* a copy of one of the game's own pictures that shows ours instead */
static u32 ar_texture(ArArena *ar) {
    u32 t = ((u32 (*)(u32, const char *))0x00023800u)(0x0017006Au, "BGS_BEETLE"), off = *(u32 *)0x00622BDCu;
    if (!t || !ar->data || !*(u32 *)t || off > 0x180u) return t;
    u32 ras = *(u32 *)t, d = *(u32 *)(ras + off);
    if (!d) return t;
    memcpy(ar->rw, (void *)t, sizeof ar->rw);
    memcpy(ar->ras, (void *)ras, sizeof ar->ras);
    memcpy(ar->d3d, (void *)d, 0x14);
    u32 lw = 0, lh = 0;
    while ((1u << lw) < ar->w) lw++;
    while ((1u << lh) < ar->h) lh++;
    ar->d3d[1] = ar->data & 0x0FFFFFFFu;
    ar->d3d[3] = (ar->d3d[3] & 0x000000FFu) | 0x600u | 0x10000u | (lw << 20) | (lh << 24);
    ar->d3d[4] = 0;
    ar->rw[0] = (u32)ar->ras;
    *(u32 *)((u32)ar->ras + off) = (u32)ar->d3d;
    return (u32)ar->rw;
}
/* FUN_0017BE00: the pictures of the arena list */
static void ar_pictures(u32 *out) {
    u32 mode = *(u32 *)0x00471B24u, n = mode == 0 ? AR_STOCK + g_ar_n : mode == 1 ? 5u : mode == 2 ? 6u : 0u;
    const u32 *l = mode == 0 ? g_ar_list : (const u32 *)(mode == 1 ? 0x003F9160u : 0x003F91B0u);
    for (u32 i = 0; i < n; i++)
        out[i] = mode == 0 && i >= AR_STOCK ? ar_texture(&g_ar[i - AR_STOCK])
                                            : ((u32 (*)(u32, u32))0x00023800u)(0x0017006Au, l[i * 4u + 2u]);
}
/* "bank = <bank id> <name>": while the arena is loaded, that sound bank descriptor (0x3FC490, 36 bytes, +12 = name)
 * names the arena's own bank (a mod's files/sndsxbox/<name>.mbx/.msx), e.g. Deadly Alliance's Drum Arena music in
 * place of the courtyard music its music = line borrows. mkd_pc opens banks by that name when a sound plays.
 * Bank 30 (bg_beetle_lair) also becomes the arena's background bank (module data word 15); its sound 0xA1 (event 0)
 * is the ambience loop the arena script starts. */
static int ar_num(const char **s, float *out);
static void az_line(u32 n, char *p, const char *path);    /* arenazone.inc.c: trap_zone / spawn / event lines */
static void am_line(u32 n, char *p);                /* arenamove.inc.c: motion / pickup lines */
static void am_tick(int n, u32 obj, u32 step);
static void ma_tick(int active);     /* mkarena.inc.c */
static void mn_line(u32 arena, const char *ini, const char *s);   /* mkanis.inc.c */
static void mn_tick(u32 step);
static void mn_off(void);
static void az_tick(u32 step);
static void ar_actors_tick(ArArena *ar);
static void ar_intro_tick(ArArena *ar, u32 obj, u32 step);
static void ar_intro_script_tick(ArArena *ar, u32 obj, u32 step);
static void ar_morph_tick(ArArena *ar, u32 now);
static void ar_slosh_tick(ArArena *ar, u32 step);
static void ar_souls_tick(ArArena *ar, u32 step);
static u32 g_nare;
static int ar_dbg(void);
static void ar_emit_tick(int ari, u32 step);
static u32 g_ar_bank_orig[163];
static void ar_banks(u32 id) {
    for (u32 b = 0; b < 163u; b++)
        if (g_ar_bank_orig[b]) { *(u32 *)(0x003FC490u + 36u * b + 12u) = g_ar_bank_orig[b]; g_ar_bank_orig[b] = 0; }
    if (id < AR_BASE || id >= g_ar_end) return;
    ArArena *ar = &g_ar[id - AR_BASE];
    for (u32 i = 0; i < ar->nbank; i++) {
        u32 b = ar->bank_id[i], *nm = (u32 *)(0x003FC490u + 36u * b + 12u);
        if (b >= 163u) continue;
        if (!g_ar_bank_orig[b]) g_ar_bank_orig[b] = *nm;
        *nm = (u32)ar->bank_name[i];
        printf("[arena] sound bank %u -> %s\n", b, ar->bank_name[i]);
    }
}
static void ar_bank_line(ArArena *ar, const char *s) {
    float v = 0;
    if (ar->nbank >= 4u || !ar_num(&s, &v)) return;
    while (*s == ' ' || *s == '\t') s++;
    u32 n = 0;
    while (s[n] > ' ' && n < 31u) { ar->bank_name[ar->nbank][n] = s[n]; n++; }
    ar->bank_name[ar->nbank][n] = 0;
    if (n) ar->bank_id[ar->nbank++] = (u32)v;
}
/* FUN_00025600(stage): module and data of the stage being loaded */
static void ma_arena_mode(int mod);       /* mkarena.inc.c: imported-arena native wrappers in / out */
static void ar_load_module(u32 id) {
    ma_arena_mode(id >= AR_BASE && id < g_ar_end);   /* built-in arenas run only the game's own natives */
    ar_banks(id);
    for (u32 a = 0; a < g_ar_n; a++)
        for (u32 i = 0; i < g_ar[a].nmorph; i++) g_ar[a].morph[i].vb = 0;
    ((void (*)(u32))0x00025600u)(id);
    u32 d = *(u32 *)0x00620F2Cu;
    if (id < AR_BASE || id >= g_ar_end || !d) return;
    const u32 *m = g_ar[id - AR_BASE].music;
    printf("[arena] loading stage %u\n", id);
    if (!m) return;
    for (u32 i = 0; i < 9u; i++) *(u32 *)(d + 0x38u + 4u * i) = m[i];
    *(u32 *)(d + 0x5Cu) = *(u32 *)(d + 0x60u) = 0;
    for (u32 i = 0; i < g_ar[id - AR_BASE].nbank; i++)          /* its own ambience in bg_beetle_lair's place: the background bank */
        if (g_ar[id - AR_BASE].bank_id[i] == 0x1Eu) *(u32 *)(d + 0x3Cu) = 0x1Eu;
}
/* A Konquest "interior" model is a box of parts (floors, walls, tables), all at the origin; a room is a list of
 * part ids (the atomic's MK extension word) with positions. Show only the arena's own parts, at their places. */
static void ar_retex(u32 atomic, u32 tex) {
    u32 geo = CYU(atomic + 0x18u), n = geo ? CYU(geo + 0x24u) : 0u, list = geo ? CYU(geo + 0x20u) : 0u;
    for (u32 i = 0; list && i < n && i < 32u; i++) {
        u32 mat = CYU(list + 4u * i), old = CYU(mat);
        if (!old || old == tex) continue;
        CYU(tex + 0x54u)++; CYU(old + 0x54u)--;           /* reference counts */
        CYU(mat) = tex;
    }
}
static void ar_parts(ArArena *ar, u32 group) {
    u32 obj = *(u32 *)0x00620F4Cu, n = obj ? CYU(obj + 0x14u) : 0u;
    int dbg = getenv("MKD_DBG_ARENA") != 0;
    for (u32 c = 0; c < n && c < 8u; c++) {
        u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
        for (u32 l = clump ? CYU(end) : end; l != end && k < 64u; l = CYU(l), k++) {
            u32 at = l - 0x40u, fr = CYU(at + 4u), id = CYU(at + 0x80u), i = 0;
            if (dbg) { u32 g = CYU(at + 0x18u); printf("[arena] part %x at %08X, geometry %08X: %u materials at %08X\n", id, at, g, CYU(g + 0x24u), CYU(g + 0x20u)); }
            while (i < ar->nparts && ar->part[i].id != id) i++;
            if (i == ar->nparts || !fr) { *(u8 *)(at + 2u) &= (u8)~4u; continue; }   /* not drawn */
            const ArPart *p = &ar->part[i];
            float cs = p->yaw == 0u ? 1.0f : p->yaw == 180u ? -1.0f : 0.0f, sn = p->yaw == 90u ? 1.0f : p->yaw == 270u ? -1.0f : 0.0f;
            for (u32 m = fr + 0x10u; m <= fr + 0x50u; m += 0x40u) {
                CYF(m) = cs; CYF(m + 4u) = 0; CYF(m + 8u) = -sn;
                CYF(m + 0x10u) = 0; CYF(m + 0x14u) = 1.0f; CYF(m + 0x18u) = 0;
                CYF(m + 0x20u) = sn; CYF(m + 0x24u) = 0; CYF(m + 0x28u) = cs;
                CYF(m + 0x30u) = p->x; CYF(m + 0x34u) = p->y; CYF(m + 0x38u) = p->z;
                CYU(m + 0xCu) &= ~0x20000u;                /* no longer the identity */
            }
            if (p->tex[0]) {
                u32 t = ((u32 (*)(u32, const char *))0x00023800u)(group, p->tex);
                if (t) ar_retex(at, t);
                else printf("[arena] no texture %s\n", p->tex);
            }
        }
    }
}
/* "part = 1e 0 0 12.5 180 [TEXTURE]": part id (hex), position, turn in degrees (0 90 180 270) */
static int ar_num(const char **s, float *out) {
    float v = 0, f = 1.0f, sg = 1.0f;
    while (**s == ' ' || **s == '\t') (*s)++;
    if (**s == '-') { sg = -1.0f; (*s)++; }
    if (**s < '0' || **s > '9') return 0;
    while (**s >= '0' && **s <= '9') v = v * 10.0f + (float)(*(*s)++ - '0');
    if (**s == '.') for ((*s)++; **s >= '0' && **s <= '9'; (*s)++) { f *= 0.1f; v += f * (float)(**s - '0'); }
    *out = sg * v;
    return 1;
}
static void ar_part_line(ArArena *ar, const char *s) {
    if (ar->nparts >= AR_PARTS) return;
    ArPart *p = &ar->part[ar->nparts];
    float v[4] = { 0, 0, 0, 0 };
    p->id = 0;
    for (;; s++) {
        u32 c = (u8)*s | 32u;
        if (*s >= '0' && *s <= '9') p->id = p->id * 16u + (u32)(*s - '0');
        else if (c >= 'a' && c <= 'f') p->id = p->id * 16u + c - 'a' + 10u;
        else break;
    }
    for (u32 i = 0; i < 4u && ar_num(&s, &v[i]); i++) ;
    while (*s == ' ' || *s == '\t') s++;
    p->x = v[0]; p->y = v[1]; p->z = v[2]; p->yaw = (u32)v[3] % 360u;
    u32 n = 0;
    while (s[n] > ' ' && n < 31u) { p->tex[n] = s[n]; n++; }
    p->tex[n] = 0;
    ar->nparts++;
}
/* "place = 6e 55.99 -13.61 -9.856 0.1388": part id (hex) put at x y z, turned by yaw (radians) about y. MK: Armageddon's
 * scripts park movable parts at the origin and place them at run time (Wastelands' lower catapults). */
static void ar_place_line(ArArena *ar, const char *s) {
    if (ar->nplace >= 24u) return;
    u32 id = 0;
    while (*s == ' ' || *s == '\t') s++;
    for (; (*s >= '0' && *s <= '9') || ((*s | 32) >= 'a' && (*s | 32) <= 'f'); s++) id = id * 16u + (u32)(*s <= '9' ? *s - '0' : (*s | 32) - 'a' + 10);
    float *v = ar->place[ar->nplace];
    v[3] = 0.0f;
    for (int i = 0; i < 4; i++) ar_num(&s, &v[i]);
    ar->place_id[ar->nplace++] = id & 0xFFFu;
}
static void ar_place_apply(ArArena *ar, u32 obj) {
    u32 n = 0;
    for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
        u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
        for (u32 l = clump ? CYU(end) : end; l != end && k < 1024u; l = CYU(l), k++) {
            u32 at = l - 0x40u, fr = CYU(at + 4u), pid = CYU(at + 0x80u) & 0xFFFu;
            for (u32 i = 0; fr && i < ar->nplace; i++) {
                if (ar->place_id[i] != pid) continue;
                const float *v = ar->place[i];
                float ex = CYF(fr + 0x40u) - v[0], ez = CYF(fr + 0x48u) - v[2];
                if (ex * ex + ez * ez < 0.0001f) continue;          /* already there */
                float cs = rs_cosf(v[3]), sn = rs_sinf(v[3]);
                CYF(fr + 0x10u) = cs; CYF(fr + 0x14u) = 0.0f; CYF(fr + 0x18u) = -sn;
                CYF(fr + 0x20u) = 0.0f; CYF(fr + 0x24u) = 1.0f; CYF(fr + 0x28u) = 0.0f;
                CYF(fr + 0x30u) = sn; CYF(fr + 0x34u) = 0.0f; CYF(fr + 0x38u) = cs;
                CYF(fr + 0x40u) = v[0]; CYF(fr + 0x44u) = v[1]; CYF(fr + 0x48u) = v[2];
                CYU(fr + 0x1Cu) &= ~0x20000u;
                ((void (*)(u32))0x001F9270u)(fr);
                n++;
            }
        }
    }
    if (ar_dbg() && n) printf("[arena] %u parts placed\n", n);
}
/* "drift = 201 0.75 -6000 2480": part id (hex) moves along x this much per tick, from here to there, again and again */
static void ar_drift_line(ArArena *ar, const char *s) {
    if (ar->ndrift >= 16u) return;
    u32 id = 0;
    for (;; s++) {
        u32 c = (u8)*s | 32u;
        if (*s >= '0' && *s <= '9') id = id * 16u + (u32)(*s - '0');
        else if (c >= 'a' && c <= 'f') id = id * 16u + c - 'a' + 10u;
        else break;
    }
    float *d = ar->drift[ar->ndrift];
    d[0] = d[1] = d[2] = 0;
    for (u32 i = 0; i < 3u && ar_num(&s, &d[i]); i++) ;
    if (d[2] > d[1]) ar->drift_id[ar->ndrift++] = id;
}
/* "trap = 77 -1.5 12.6 9.9 SB_TRAIN": a fighter hit into a wall of that id (an edge at |z| = 9.9) falls onto
 * the floor below (y -1.5) and is run over by the train (a model of the arena's .sec) on the track at |z| = 12.6.
 * The game reports every fighter that touches the wall's volume (type 5 events) to the stage callback, about once
 * a frame; the trap needs him within 1.25 m of the edge (the wall stops him about 0.9 m short) and in a hit reaction (Beetle Lair's rule, FUN_000367F0). */
static void ar_trap_line(ArArena *ar, const char *s) {
    u32 id = 0;
    while (*s == ' ' || *s == '\t') s++;
    for (;; s++) {
        u32 c = (u8)*s | 32u;
        if (*s >= '0' && *s <= '9') id = id * 16u + (u32)(*s - '0');
        else if (c >= 'a' && c <= 'f') id = id * 16u + c - 'a' + 10u;
        else break;
    }
    float v[3] = { -1.5f, 12.6f, 10.0f };
    for (u32 i = 0; i < 3u && ar_num(&s, &v[i]); i++) ;
    while (*s == ' ' || *s == '\t') s++;
    u32 n = 0;
    while (s[n] > ' ' && n < 31u) { ar->trap_model[n] = s[n]; n++; }
    ar->trap_model[n] = 0;
    s += n;
    ar->trap_wall = v[1] + 3.3f;                        /* |z| of the far tunnel wall (optional, after the train) */
    ar_num(&s, &ar->trap_wall);
    ar->trap_id = id; ar->trap_floor = v[0]; ar->trap_track = v[1]; ar->trap_edge = v[2];
}

static void ar_trap_play(const ArArena *ar, int k);
static u32 g_ar_group;                  /* pack group of the loaded arena (FUN_00025560) */
typedef int (*ar_coll_t)(int *);
static ar_coll_t g_ar_prev_cb;
static struct {
    int phase, p;                       /* 0 none, 1 in the trap, 2 train coming, 3 hit, 4 done */
    int st;                             /* victim: 0 flies to the far wall, 1 falls, 2 lies, 3 gets up, 4 dazed, 5 gone */
    float t, dir, x, z, front, tx, tz, y, vy, vz, fr, th, yaw;
    u32 train, tid, ctl, rec, landed;
    u32 an, mir, tcam, snd, tvdone, tvid;                   /* MKA anim (0 = none), the victim's mirror bit before the trap */
    float ox, oy, oz, c, hold[3], lie[3];       /* anim origin, its facing (+1 / -1 along x and z), where the body lies */
} g_tr;
static ArArena *ar_cur(void) {
    u32 id = *(u32 *)0x00620F38u;
    return id >= AR_BASE && id < g_ar_end ? &g_ar[id - AR_BASE] : 0;
}
static u32 ar_atou(const char *e) { u32 v = 0; while (*e >= '0' && *e <= '9') v = v * 10u + (u32)(*e++ - '0'); return v; }
static u32 ar_skel(int p) { u32 f = rs_fighter(p); return f ? CYU(f + 0x30u) : 0u; }
static int ar_dbg(void) { static int d = -1; if (d < 0) { const char *e = getenv("MKD_DBG_ARENA"); d = !e ? 0 : *e == '2' ? 2 : 1; } return d; }
/* the game's stage callback (0x0062162C, see FUN_000367F0 Beetle Lair): ev = {volume id, event type, contact
 * point, fighter, flags}. A fighter knocked or thrown into the trap wall (state bit 0x400 with death traps on, or
 * 0x1000) goes through it. Return 1 = the wall lets him through. */
/* show or hide a player's reflection object (player struct 0x620FC4 / 0x621030 + 0x60; clumps at +0x18, count
 * +0x14): the render bit of its atomics (flag byte +2 bit 4; the atomic list of a clump starts at clump + 8) */
static void ar_refl_show(int p, int show) {
    u32 o = CYU((p ? 0x00621030u : 0x00620FC4u) + 0x60u);
    if (o < 0x10000u) return;
    for (u32 c = 0; c < CYU(o + 0x14u) && c < 8u; c++) {
        u32 cl = CYU(o + 0x18u + 4u * c), end = cl + 8u, k = 0;
        for (u32 at = cl ? CYU(end) : end; at != end && k < 64u; at = CYU(at), k++) {
            volatile u8 *fl = (volatile u8 *)(at - 0x40u + 2u);
            if (show) *fl |= 4u; else *fl &= (u8)~4u;
        }
    }
}
static int ar_coll_cb(int *ev) {
    int r = g_ar_prev_cb ? g_ar_prev_cb(ev) : 0;
    ArArena *ar = ar_cur();
    if (!ev || !ar || !ar->trap_id || (u32)ev[0] != ar->trap_id || ev[1] != 5) return r;
    u32 f = (u32)ev[3];
    float on = ((float (*)(u32))0x00028E60u)(9u);              /* death traps option */
    if (getenv("MKD_FORCE_TRAPS")) on = 1.0f;                     /* test aid: traps on in Versus / Practice */
    u32 st = f ? CYU(f + 0x214u) : 0u;                          /* tested on the fighter REPORTED, as the game does */
    /* only a fighter in a hit reaction (0x400) falls in. Beetle Lair's rule also takes state bit 0x1000, but an
     * ATTACKER has that bit during many of his own attacks (seen: 0x1200 while the victim was 0x605), so an
     * attacker standing near the edge went over instead of the fighter he hit. */
    int hit = on > 0.0f && (st & 0x400u) && !(st & 0x1000u);
    int p = f && f == rs_fighter(0) ? 0 : f && f == rs_fighter(1) ? 1 : -1;
    /* a trap wall blocks like any wall (0) until the trap fires; passing on the previous callback's answer
     * let fighters walk over the red line and stand in the air above the tracks */
    (void)r;
    if (p < 0 || !ar_skel(p)) return 0;
    if (g_tr.phase) return 0;                       /* we place the victim ourselves */
    float z = CYF(ar_skel(p) + 0xA8u), d = ar->trap_edge - (z < 0.0f ? -z : z);
    if (ar_dbg() > 1 && d < 1.5f && !(CYU(0x0061C3F8u) % 8u)) printf("[trap] f=%u player %d %.2f m from the edge, state %X flags %X, death traps %s\n", CYU(0x0061C3F8u), p + 1, d, st, (u32)ev[4], on > 0.0f ? "on" : "off");
    if (d > 1.25f || !hit) return 0;
    if (CYF(0x00620FD0u) <= 0.0f || CYF(0x0062103Cu) <= 0.0f) return 0;     /* someone is already dead */
    g_tr.phase = 1; g_tr.p = p; g_tr.t = 0.0f; g_tr.train = 0; g_tr.st = 0; g_tr.fr = 0.0f; g_tr.rec = 0;
    g_tr.x = CYF(ar_skel(p) + 0xA0u); g_tr.z = z; g_tr.y = CYF(ar_skel(p) + 0xA4u);   /* where he falls from */
    g_tr.ctl = g_tr.landed = 0; g_tr.an = 0; g_tr.tcam = 0; g_tr.snd = 0; g_tr.tvdone = 0; g_tr.tvid = 0;
    ar_refl_show(p, 0);             /* his floor reflection would mirror him up above the platform (FUN_00136860) */
    ((void (*)(void))0x00020430u)();                /* both fighters' control processes idle (FUN_00020470 undoes it) */
    ((void (*)(int, float))0x00026BA0u)(p, ar->trap_floor);                 /* his ground is the track bed */
    if (ar->trap_bank[0] && ar->trap_snd[5] >= 0) ((u32 (*)(u32, int))0x001B6EB0u)(f, ar->trap_snd[5]);   /* his scream */
    if (ar_dbg()) dprintf(2, "[trap] player %d goes over the edge (state %X)\n", p + 1, st);
    /* never 1: on a non-zero answer FUN_00067B20 calls the volume's vtable +0x10 (FUN_00069CF0), which frees it,
     * so the trap edge was gone for the rest of the match (no trap in round 2) */
    return 0;
}
/* the fighter's own position (+0x420, the game copies it to the skeleton every frame) and the skeleton's */
static void ar_put(int p, float x, float y, float z) {
    u32 f = rs_fighter(p), k = ar_skel(p);
    if (!f || !k) return;
    CYF(f + 0x420u) = x; CYF(f + 0x424u) = y; CYF(f + 0x428u) = z;
    CYF(k + 0xA0u) = x; CYF(k + 0xA4u) = y; CYF(k + 0xA8u) = z;
    CYF(k + 0xB0u) = CYF(k + 0xB4u) = CYF(k + 0xB8u) = 0.0f;
    CYU(k + 8u) |= 1u;
}
/* a fighter's anim process (+0x5C, valid while its id +4 matches +0x60, as 0x777C5 reads it) and controller (FUN_0013BDF0) */
static u32 ar_anim_proc(u32 f) { u32 pr = f ? CYU(f + 0x5Cu) : 0u; return pr && CYU(pr + 4u) == CYU(f + 0x60u) ? pr : 0u; }
/* fixed camera (Deception's scripted camera process FUN_00053D20 in mode 4, as rs_fat_camera) */
static void ar_camera(float x, float y, float z, float lx, float ly, float lz) {
    ((void (*)(void))0x00052D60u)();
    CYF(0x00621708u) = x; CYF(0x0062170Cu) = y; CYF(0x00621710u) = z;
    CYF(0x00621714u) = lx; CYF(0x00621718u) = ly; CYF(0x0062171Cu) = lz;
    CYF(0x00621724u) = CYF(0x00621728u) = 0.08f;
    CYU(0x0062172Cu) = CYU(0x00621020u); CYU(0x00621730u) = CYU(0x0062108Cu);
    CYU(0x00621700u) = 4u; CYU(0x00621704u) = 4u;
    ((void (*)(u32, u32))0x0004EC90u)(0x00053D20u, 1u);
}
/* the arena pack's model of that name as a world object (FUN_00023CC0 does this for a player's packs) */
static u32 ar_model(const char *name) {
    u32 pk = g_ar_group ? ((u32 (*)(u32, u32))0x001B29F0u)(g_ar_group, 1u) : 0u;
    for (u32 i = 0; pk && i < CYU(pk + 0x18u); i++)
        if (rs_streq_ci(*(const char **)(CYU(pk + 0x1Cu) + 0xCu + 16u * i), name)) {
            u32 obj = ((u32 (*)(u32, u32, u32))0x00022C50u)(pk, i, 0x600Eu);
            if (obj) ((void (*)(u32))0x00130A10u)(obj);                     /* _insert_fgnd_mkobj */
            return obj;
        }
    printf("[trap] no model %s in the arena\n", name);
    return 0;
}
/* The victim's anims are driven frame by frame from here (speed 0, frame written every tick), so the
 * game's own anim queue (a get-up after a fall) can't take over. Shared anims: id 0x64 + slot of
 * misc_anims_list.ssf chunk 2. */
enum { AR_WALLSLAM = 105, AR_FALL = 85, AR_GETUP = 138, AR_DIZZY_IN = 202, AR_DIZZY = 203 };
static void ar_pose_rec(u32 rec, float frame, int loop) {
    u32 c = g_tr.ctl;
    if (!c || !rec) return;
    if (CYU(c + 0x2Cu) != rec) ((void (*)(u32, u32, u32))0x000FA7C0u)(c, rec, 3u);
    float n = CYF(c + 0x40u);
    if (loop && n > 1.0f) while (frame >= n - 1.0f) frame -= n - 1.0f;
    if (frame > n - 1.0f) frame = n - 1.0f;
    CYF(c + 0x38u) = frame < 0.0f ? 0.0f : frame;
    CYF(c + 0x44u) = CYF(c + 0x48u) = 0.0f; CYF(c + 0x64u) = 0.0f;
    CYF(c + 0xB4u) = 1.0f; CYF(c + 0xB8u) = 0.0f;      /* FUN_000FF680 only evaluates the pose while +0xB4 != 0 */
}
static void ar_pose(u32 slot, float frame, int loop) { ar_pose_rec(((u32 (*)(u32))0x001A05D0u)(0x64u + slot), frame, loop); }
static float ar_anim_len(u32 slot) {
    u32 rec = ((u32 (*)(u32))0x001A05D0u)(0x64u + slot);
    return rec ? (float)CYU(rec + 0x18u) : 30.0f;     /* +0x18 frame count (+0x1C is the track count) */
}

/* Effects of the Subway trap with the arena's own sprites (MK: Armageddon's): rock shards and dust where the
 * victim hits the tunnel wall, red blood balls when the train hits. Host-simulated particles, like roster.inc.c's. */
enum { AF_ROCK, AF_DUST, AF_BLOOD, AF_N };
static RsCgE *g_arfx[AF_N];
static float ar_rnd(float r) { return rs_klap_rnd(r); }
static float ar_fx_emit(void) {
    u32 em = CYU(0x005FF3F4u);
    int kind = -1;
    for (int i = 0; i < AF_N; i++) if (em && g_arfx[i] && g_arfx[i]->em == em && g_arfx[i]->eid == CYU(em + 4u)) kind = i;
    if (kind < 0) return -1.0f;
    RsCgE *e = g_arfx[kind];
    ArArena *ar = ar_cur();
    float k = rs_dt(), floor = ar ? ar->trap_floor : -1.5f;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        if (kind == AF_DUST) {
            q->size += 0.012f * k;
            q->alpha -= 1.6f * k;
            for (int j = 0; j < 3; j++) { q->p[j] += q->v[j] * k; q->v[j] *= 0.94f; }
        } else {
            float rest = floor + (kind == AF_BLOOD ? 0.03f : 0.05f);
            if (q->p[1] > rest || q->v[1] > 0.0f) {
                q->v[1] -= (kind == AF_BLOOD ? 0.0085f : 0.009f) * k;
                for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
                if (q->p[1] <= rest) {
                    q->p[1] = rest;
                    if (kind == AF_ROCK && q->v[1] < -0.06f) { q->v[1] *= -0.3f; q->v[0] *= 0.5f; q->v[2] *= 0.5f; }
                    else q->v[0] = q->v[1] = q->v[2] = 0.0f;
                }
            }
            if (q->age > (kind == AF_BLOOD ? 260.0f : 200.0f)) q->alpha -= 3.0f * k;
        }
        if (q->alpha < 4.0f) { *q = e->q[--e->n]; i--; continue; }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, c = (u32)q->spin;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)(q->alpha > 255.0f ? 255.0f : q->alpha) << 24) | (kind == AF_DUST ? 0x8A7F78u : 0xFFFFFFu);
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = kind == AF_BLOOD ? 0.0f : (float)(c & 3u) * 0.25f;
        ((float *)(uv + o))[1] = kind == AF_ROCK ? (float)((c >> 2) % 3u) / 3.0f : kind == AF_DUST ? (float)((c >> 2) & 1u) * 0.5f : 0.0f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    return 1.0f;
}
static RsCgE *ar_fx(int kind) {
    static const char *const tex[AF_N] = { "SB_ROCKSHARD", "SWY_SMOKEPUFF", "SWY_BLOOD01" };
    static const float cu[AF_N] = { 0.25f, 0.25f, 1.0f }, cv[AF_N] = { 1.0f / 3.0f, 0.5f, 1.0f };
    RsCgE *e = g_arfx[kind];
    if (e && e->em && rs_obj_ok(e->em, e->eid)) return e;
    u32 on = CYU(0x00620F4Cu);                              /* the arena's own object carries the emitters */
    u32 t = g_ar_group ? ((u32 (*)(u32, const char *))0x00023800u)(g_ar_group, tex[kind]) : 0u;
    if (on < 0x10000u || !t) { printf("[trap] no %s sprite\n", tex[kind]); return 0; }
    if (!e) e = g_arfx[kind] = (RsCgE *)game_alloc(sizeof(RsCgE), 16u);
    if (!e) return 0;
    memset(e, 0, sizeof *e);
    e->kind = kind; e->skel = on; e->sid = CYU(on + 4u);
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_CG_MAX, 0x132u, 0, 0, 0x501Au, (void *)ar_fx_emit, &em);
    if (!pr || !em) { printf("[trap] %s emitter failed\n", tex[kind]); return 0; }
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, on, 0u);
    ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, t);
    CYF(em + 0x28u) = -1000.0f;
    CYU(em + 8u) |= 8u;
    *(u16 *)(em + 0x40u + 0x17Cu) = 1;
    CYF(em + 0x40u + 0x184u) = cu[kind]; CYF(em + 0x40u + 0x188u) = cv[kind];
    e->em = em; e->eid = CYU(em + 4u);
    return e;
}
static void ar_burst(int kind, const float *at, int n, const float *dir, float speed, float up, float spread, float size) {
    RsCgE *e = ar_fx(kind);
    for (int i = 0; e && i < n; i++) {
        float a[3] = { at[0] + ar_rnd(spread), at[1] + ar_rnd(spread), at[2] + ar_rnd(spread) };
        float sz = size * (0.6f + 0.4f * (ar_rnd(1.0f) + 1.0f));
        RsCgP *q = rs_cg_add(e, a, sz);
        if (!q && e->n) {                               /* pool full: the oldest one makes room */
            int o = 0;
            for (int j = 1; j < e->n; j++) if (e->q[j].age > e->q[o].age) o = j;
            q = &e->q[o];
            memset(q, 0, sizeof *q);
            q->p[0] = a[0]; q->p[1] = a[1]; q->p[2] = a[2]; q->size = sz;
        }
        if (!q) break;
        float s = speed * (0.4f + 0.6f * (ar_rnd(0.5f) + 0.5f));
        q->v[0] = dir[0] * s + ar_rnd(speed * 0.45f);
        q->v[1] = up * (0.3f + 0.7f * (ar_rnd(0.5f) + 0.5f)) + dir[1] * s;
        q->v[2] = dir[2] * s + ar_rnd(speed * 0.45f);
        q->spin = (int)((ar_rnd(0.5f) + 0.5f) * 11.99f);
        q->alpha = kind == AF_DUST ? 150.0f : 255.0f;
    }
}
static void ar_trap_tick(ArArena *ar, u32 step) {
    if (!ar || !ar->trap_id) { g_tr.phase = 0; return; }
    if (*(u32 *)0x0062162Cu != (u32)ar_coll_cb) {
        u32 cur = *(u32 *)0x0062162Cu;
        g_ar_prev_cb = cur ? (ar_coll_t)cur : 0;
        *(u32 *)0x0062162Cu = (u32)ar_coll_cb;
    }
    if (ar_dbg() > 1 && step && !(CYU(0x0061C3F8u) % 10u) && ar_skel(0) && ar_skel(1))
        printf("[trap] t=%u p1 %.2f %.2f st %X  p2 %.2f %.2f %.2f st %X  (%08X %08X)\n", CYU(0x0061C3F8u),
               CYF(ar_skel(0) + 0xA0u), CYF(ar_skel(0) + 0xA8u), CYU(rs_fighter(0) + 0x214u),
               CYF(ar_skel(1) + 0xA0u), CYF(ar_skel(1) + 0xA4u), CYF(ar_skel(1) + 0xA8u), CYU(rs_fighter(1) + 0x214u), ar_skel(1), CYU(0x0062108Cu));
    /* next round: the game refills his health and puts him back at his start; either one ends the hold
     * (holding on after the game had placed him put him next to the edge in round 2) */
    int moved = 0;
    if (g_tr.phase == 4 && rs_fighter(g_tr.p)) {
        float dx = CYF(rs_fighter(g_tr.p) + 0x420u) - g_tr.hold[0], dz = CYF(rs_fighter(g_tr.p) + 0x428u) - g_tr.hold[2];
        moved = dx * dx + dz * dz > 0.09f;
    }
    if (g_tr.phase == 4 && (moved || CYF(g_tr.p ? 0x0062103Cu : 0x00620FD0u) > 0.0f)) {     /* next round: ground back */
        if (ar_dbg()) printf("[trap] next round (%s)\n", moved ? "moved" : "health");
        ((void (*)(int, float))0x00026BA0u)(g_tr.p, CYF(0x00620F54u));
        ar_refl_show(g_tr.p, 1);
        u32 f = rs_fighter(g_tr.p), pr = ar_anim_proc(f), v = ar_skel(g_tr.p);
        (void)f; (void)pr;
        if (v) CYU(v + 8u) |= 0x300u | g_tr.mir;
        g_tr.ctl = 0; g_tr.an = 0; g_tr.mir = 0; g_tr.tcam = 0;
        g_tr.phase = 0;
    }
    if (g_tr.phase >= 3 && ar_skel(g_tr.p ^ 1)) {    /* the winner stays on the platform (the KO walks him to the loser) */
        u32 w = ar_skel(g_tr.p ^ 1);
        float z = CYF(w + 0xA8u), m = ar->trap_edge - 0.9f;
        if (z > m || z < -m) ar_put(g_tr.p ^ 1, CYF(w + 0xA0u), CYF(w + 0xA4u), z > 0.0f ? m : -m);
    }
    /* nobody walks over the red line: the trap walls only report contacts, walking ignores them (a fighter
     * could stand in the air above the tracks). Only z is pulled back, so knock-backs keep their speed. */
    for (int p = 0; p < 2 && step; p++) {
        u32 k = ar_skel(p), f = rs_fighter(p);
        if (!k || !f || (g_tr.phase && g_tr.phase < 4 && p == g_tr.p) || g_tr.phase == 4) continue;
        float z = CYF(k + 0xA8u), m = ar->trap_edge - 0.6f;
        if (z > m || z < -m) { z = z > 0.0f ? m : -m; CYF(k + 0xA8u) = z; CYF(f + 0x428u) = z; }
    }
    if (g_tr.phase == 4 && g_tr.st == 6 && step && ar_skel(g_tr.p)) {    /* the body stays on the tracks */
        ar_put(g_tr.p, g_tr.hold[0], g_tr.hold[1], g_tr.hold[2]);
        if (g_tr.an) {                                  /* facing of the take (the KO code turns him otherwise) */
            u32 v = ar_skel(g_tr.p);
            CYF(v + 0xD4u) = g_tr.c < 0.0f ? 3.14159265f : 0.0f; CYU(v + 8u) = (CYU(v + 8u) & ~0x20000u) | 8u;
        }
    }
    if (!g_tr.phase || g_tr.phase == 4 || !step) return;
    u32 v = ar_skel(g_tr.p), a = ar_skel(g_tr.p ^ 1);
    if (ar_dbg() > 1 && g_tr.ctl && !(CYU(0x0061C3F8u) % 4u))
        dprintf(2, "[trap] ph %d t %d anim %08X frame %d/%d speed %d y %d\n", g_tr.phase, (int)g_tr.t, CYU(g_tr.ctl + 0x2Cu),
                (int)CYF(g_tr.ctl + 0x38u), (int)CYF(g_tr.ctl + 0x40u), (int)(CYF(g_tr.ctl + 0x44u) * 100), (int)(CYF(v + 0xA4u) * 1000));
    ar_refl_show(g_tr.p, 0);
    if (!v || !a) { g_tr.phase = 0; return; }
    float k = (float)step;
    g_tr.t += k;
    float side = g_tr.z < 0.0f ? -1.0f : 1.0f, lz = side * (ar->trap_track - 1.0f), vx = g_tr.x;
    u32 f = rs_fighter(g_tr.p);
    if (!g_tr.ctl) {                                    /* take the victim's anim controller over */
        u32 pr = ar_anim_proc(f), ctl = pr ? ((u32 (*)(u32))0x0013BDF0u)(pr) : 0u;
        if (ctl) {
            /* keep the game's anim process (FUN_000FF680: step by speed, then evaluate the pose); at speed 0 it
             * shows the frame written here every tick. 0x13B4B0 (idle) left the skeleton in its last pose. */
            ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);
            CYU(v + 8u) &= ~0x300u;                     /* no floor contact: we place him */
            g_tr.ctl = ctl; g_tr.vy = 0.11f;
            static u32 pick;
            u32 a = ar->trap_anim[pick & 1u] ? pick & 1u : 0u;
            pick++;
            if (ar->trap_anim[a]) {                     /* Armageddon's own take of the trap */
                g_tr.an = a + 1u;
                g_tr.c = side > 0.0f ? -1.0f : 1.0f;    /* he faces the platform: yaw 180 on the +z side, 0 on the -z side */
                g_tr.ox = vx; g_tr.oy = CYF(0x00620F54u) - 0.01f; g_tr.oz = side * ar->trap_origin;
                g_tr.mir = CYU(v + 8u) & 0x20000u;
                CYU(v + 8u) &= ~0x20000u;
                float e[3], h[3];
                ar_root(ar->trap_anim[a], (float)ar->trap_hit[a], h);
                ar_root(ar->trap_anim[a], (float)CYU(ar->trap_anim[a] + 0x18u), e);
                g_tr.dir = g_tr.c * (e[0] - h[0]) > 0.0f ? 1.0f : -1.0f;    /* the train pushes him the way the anim throws him */
            }
        }
    }
    if (g_tr.ctl) CYU(v + 8u) &= ~0x300u;              /* the KO / hit code turns floor contact back on */
    float wall = side * (ar->trap_wall - 0.45f), low = ar->trap_floor + 0.16f, stand = ar->trap_floor + 0.87f;
    float t = g_tr.t;
    u32 rec = g_tr.an ? ar->trap_anim[g_tr.an - 1u] : 0u;
    if (rec) CYF(v + 0xD4u) = g_tr.c < 0.0f ? 3.14159265f : 0.0f, CYU(v + 8u) |= 8u;
    float L = 18.0f;                                    /* ticks from the kick to the anim's first frame */
    if (rec && g_tr.st < 5) {
        u32 a = g_tr.an - 1u;
        float fr = t < L ? 0.0f : t - L, r[3], w[3];
        ar_root(rec, fr, r);
        w[0] = g_tr.ox + g_tr.c * r[0]; w[1] = g_tr.oy + r[1]; w[2] = g_tr.oz + g_tr.c * r[2];
        if (t < L) {                                    /* from where he was hit up to where the take starts */
            float u = t / L;
            for (int i = 0; i < 3; i++) w[i] = (i == 0 ? g_tr.x : i == 1 ? g_tr.y : g_tr.z) * (1.0f - u) + w[i] * u;
            w[1] += 0.8f * u * (1.0f - u);
        }
        ar_pose_rec(rec, fr, 0);
        ar_put(g_tr.p, w[0], w[1], w[2]);
        g_tr.fr = fr;
        for (u32 i = 0; i < ar->ntv && i < 6u; i++)
            if (!(g_tr.tvdone & (1u << i)) && t >= L && fr >= (float)ar->tv_frame[i]) {
                g_tr.tvdone |= 1u << i;
                if (ar->tv_idx[i] < 0) { if (g_tr.tvid) shim_stop_voice(g_tr.tvid); g_tr.tvid = 0; }
                else g_tr.tvid = rs_plyr_snd_req(f, ar->tv_idx[i]);
                if (ar_dbg()) printf("[trap] frame %d voice %d -> %08X\n", (int)fr, ar->tv_idx[i], g_tr.tvid);
            }
        g_tr.hold[0] = w[0]; g_tr.hold[1] = w[1]; g_tr.hold[2] = w[2];   /* where the take leaves him (also after the hit) */
        if (g_tr.st == 0 && fr >= (float)ar->trap_wallf[a]) {        /* into the tunnel wall */
            float at[3] = { w[0], w[1] + 0.2f, w[2] + (g_tr.z > 0.0f ? 0.45f : -0.45f) }, out[3] = { 0.0f, 0.1f, g_tr.z > 0.0f ? -1.0f : 1.0f };
            ar_burst(AF_ROCK, at, 26, out, 0.10f, 0.07f, 0.35f, 0.16f);
            ar_burst(AF_DUST, at, 14, out, 0.03f, 0.01f, 0.45f, 0.55f);
            ((void (*)(u32, float))0x00050510u)(2u, 0.04f);
            rs_cy_blood(1u, 3u, f, v);
            ar_trap_play(ar, 0);
            g_tr.st = 1;
        }
        if (g_tr.st == 1 && ar->trap_land[a] && fr >= (float)ar->trap_land[a]) {   /* onto the track bed */
            float at[3] = { w[0], ar->trap_floor + 0.1f, w[2] }, up[3] = { 0.0f, 1.0f, 0.0f };
            ar_burst(AF_DUST, at, 10, up, 0.02f, 0.01f, 0.5f, 0.5f);
            ((void (*)(u32, float))0x00050510u)(2u, 0.02f);
            ar_trap_play(ar, 1);
            g_tr.st = 2; g_tr.th = t;
            ar_camera(vx - 5.0f, ar->trap_floor + 1.3f, w[2] - side * 0.4f, vx, ar->trap_floor + 0.3f, w[2]);   /* down on the tracks, beside him */
        }
        if (g_tr.phase == 1 && fr + 95.0f >= (float)ar->trap_hit[a]) g_tr.st = 3;     /* time to send the train */
        g_tr.z = side * fabsf_(w[2]);
        if (g_tr.st < 2) {      /* the camera (started at the kick) follows him up into the wall and down: look point only */
            CYF(0x00621714u) = w[0]; CYF(0x00621718u) = w[1] - 0.3f; CYF(0x0062171Cu) = w[2];
            CYF(0x00621728u) = 0.25f;
        }
        g_tr.hold[0] = w[0]; g_tr.hold[1] = w[1]; g_tr.hold[2] = w[2];
    } else if (rec && g_tr.st == 6) {                   /* the train has gone by: the take's last frame, where it ends */
        ar_pose_rec(rec, (float)CYU(rec + 0x18u) - 1.0f, 0);
        ar_put(g_tr.p, g_tr.hold[0], g_tr.hold[1], g_tr.hold[2]);
        if (ar->trap_head && v && step && ((u32)g_tr.t % 5u) == 0u && g_tr.t < 190.0f) {
            /* blood pumping out of the neck: from the chest bone (9) on, away from the pelvis (3) */
            float c[3], pv[3], d[3];
            rs_bone_pos(v, 9u, c); rs_bone_pos(v, 3u, pv);
            d[0] = c[0] - pv[0]; d[1] = c[1] - pv[1]; d[2] = c[2] - pv[2];
            float l = rs_sqrtf(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
            if (l > 0.01f) {
                d[0] /= l; d[1] /= l; d[2] /= l;
                float at[3] = { c[0] + d[0] * 0.22f, c[1] + d[1] * 0.22f + 0.02f, c[2] + d[2] * 0.22f };
                float pump = g_tr.t < 90.0f ? 1.0f : (190.0f - g_tr.t) / 100.0f;      /* weaker towards the end */
                d[1] += 0.6f;
                ar_burst(AF_BLOOD, at, (int)(14.0f * pump) + 3, d, 0.05f * pump + 0.012f, 0.03f, 0.06f, 0.12f);
            }
        }
    } else if (rec) {                                   /* the train has taken him: he stays out of sight */
        ar_put(g_tr.p, g_tr.hold[0], ar->trap_floor - 30.0f, g_tr.hold[2]);
    } else if (g_tr.st == 0) {                          /* thrown across the track into the far tunnel wall */
        float u = t / 16.0f;
        if (u > 1.0f) u = 1.0f;
        ar_pose(AR_WALLSLAM, t * 0.9f, 0);
        float y = g_tr.y + (1.1f - g_tr.y) * u + 1.2f * u * (1.0f - u);
        ar_put(g_tr.p, vx, y, g_tr.z + (wall - g_tr.z) * u);
        if (u >= 1.0f) {
            float at[3] = { vx, y + 0.3f, wall + side * 0.35f }, out[3] = { 0.0f, 0.15f, -side };
            ar_burst(AF_ROCK, at, 26, out, 0.10f, 0.07f, 0.35f, 0.16f);
            ar_burst(AF_DUST, at, 14, out, 0.03f, 0.01f, 0.45f, 0.55f);
            ((void (*)(u32, float))0x00050510u)(2u, 0.04f);
            rs_cy_blood(1u, 3u, f, v);
            ar_trap_play(ar, 0);
            g_tr.st = 1; g_tr.th = t; g_tr.y = y; g_tr.vy = 0.0f; g_tr.vz = -side * 0.11f; g_tr.z = wall;   /* off the wall, clear of the far ledge (z 14.2..15.9 at platform height) */
        }
    } else if (g_tr.st == 1) {                          /* slides off the wall and drops onto the track bed */
        ar_pose(AR_WALLSLAM, 14.4f + (t - g_tr.th) * 0.9f, 0);
        g_tr.vy -= 0.01f * k;
        g_tr.y += g_tr.vy * k;
        g_tr.z += g_tr.vz * k;
        if ((g_tr.z - lz) * side < 0.0f) g_tr.z = lz;
        if (g_tr.y < 0.1f && (g_tr.z - side * (ar->trap_track + 1.3f)) * side > 0.0f) g_tr.z = side * (ar->trap_track + 1.3f);
        if (g_tr.y <= low) {
            float at[3] = { vx, low, g_tr.z }, up[3] = { 0.0f, 1.0f, 0.0f };
            ar_burst(AF_DUST, at, 8, up, 0.02f, 0.01f, 0.5f, 0.5f);
            ((void (*)(u32, float))0x00050510u)(2u, 0.02f);
            rs_cy_blood(1u, 3u, f, v);
            g_tr.y = low; g_tr.st = 2; g_tr.th = t;
            ar_trap_play(ar, 1);
        }
        ar_put(g_tr.p, vx, g_tr.y, g_tr.z);
    } else if (g_tr.st == 2) {                          /* lies on the tracks */
        ar_pose(AR_FALL, 99.0f, 0);
        ar_put(g_tr.p, vx, low, g_tr.z);
        if (t - g_tr.th >= 26.0f) { g_tr.st = 3; g_tr.th = t; }
    } else if (g_tr.st == 3) {                          /* gets up */
        float n = ar_anim_len(AR_GETUP), u = (t - g_tr.th) / n;
        if (u > 1.0f) u = 1.0f;
        ar_pose(AR_GETUP, t - g_tr.th, 0);
        ar_put(g_tr.p, vx, low + (stand - low) * u * u * (3.0f - 2.0f * u), g_tr.z);
        if (u >= 1.0f) { g_tr.st = 4; g_tr.th = t; }
    } else if (g_tr.st == 4) {                          /* dazed on the tracks, the train comes */
        float n = ar_anim_len(AR_DIZZY_IN), d = t - g_tr.th;
        if (d < n - 1.0f) ar_pose(AR_DIZZY_IN, d, 0); else ar_pose(AR_DIZZY, d - n + 1.0f, 1);
        ar_put(g_tr.p, vx, stand, g_tr.z);
    } else if (g_tr.st == 5) {                          /* hidden while the train runs over him */
        ar_put(g_tr.p, vx, ar->trap_floor - 30.0f, g_tr.z);
    } else if (g_tr.st == 6) {                          /* lies on the tracks behind the train */
        ar_pose(AR_FALL, 99.0f, 0);
        ar_put(g_tr.p, g_tr.hold[0], g_tr.hold[1], g_tr.hold[2]);
    }
    if (g_tr.phase == 1 && g_tr.st == 0 && t < 1.5f)  /* watch him fly from the platform */
        { if (g_tr.an) ar_camera(vx - 4.0f, 1.2f, side * (ar->trap_edge - 2.0f), g_tr.x, g_tr.y, g_tr.z);
          else ar_camera(vx - 4.5f, 1.9f, side * (ar->trap_edge - 3.0f), vx + 0.5f, ar->trap_floor + 1.2f, side * (ar->trap_track + 1.5f)); }
    if (!rec && g_tr.phase == 1 && g_tr.st == 2 && t - g_tr.th < 1.5f)    /* from above the platform edge, looking down */
        ar_camera(vx - 2.5f, 3.2f, side * (ar->trap_edge - 1.0f), vx + 0.3f, ar->trap_floor, g_tr.z);
    if (g_tr.phase == 1 && g_tr.st == 3) {              /* he's getting up: here comes the train */
        if (!rec) g_tr.dir = side > 0.0f ? -1.0f : 1.0f;          /* trains drive on the right */
        g_tr.tz = side * ar->trap_track;
        g_tr.front = 30.8f;
        g_tr.yaw = g_tr.dir > 0.0f ? 0.0f : 3.14159265f;
        if (ar->trap_tr_set) {      /* body between the edge and the far wall whichever way it is turned */
            int flip = (g_tr.dir > 0.0f) == (ar->trap_tr[4] != 0.0f);           /* turned half round */
            g_tr.yaw = flip ? 3.14159265f : 0.0f;
            g_tr.tz = side * ar->trap_tr[0] - (flip ? -ar->trap_tr[3] : ar->trap_tr[3]);
            g_tr.front = ar->trap_tr[2];
        }
        float ahead = rec ? (float)ar->trap_hit[g_tr.an - 1u] - g_tr.fr : 95.0f;
        if (rec) vx = g_tr.hold[0];
        g_tr.tx = vx - g_tr.dir * (g_tr.front + 1.1f * ahead);
        if (rec) g_tr.st = 4;
        g_tr.train = ar_model(ar->trap_model);
        g_tr.tid = g_tr.train ? CYU(g_tr.train + 4u) : 0u;
        if (g_tr.train) ((void (*)(u32, float, float, float))0x000403B0u)(g_tr.train, 0.0f, g_tr.yaw, 0.0f);
        if (!rec) ar_camera(vx + g_tr.dir * 6.0f, 1.3f, side * (ar->trap_edge - 1.2f), vx - g_tr.dir * 3.0f, ar->trap_floor + 0.9f, g_tr.z);
        g_tr.phase = 2;
        ar_trap_play(ar, 4);                                /* horn */
        if (!rec) ar_trap_play(ar, 2);
        if (ar_dbg()) printf("[trap] train %08X from x %.1f to the victim at %.1f %.1f\n", g_tr.train, g_tr.tx, vx, g_tr.z);
    }
    if (g_tr.phase >= 2) {
        g_tr.tx += g_tr.dir * 1.1f * k;
        if (rs_obj_ok(g_tr.train, g_tr.tid)) {
            CYF(g_tr.train + 0xA0u) = g_tr.tx; CYF(g_tr.train + 0xA4u) = ar->trap_floor + (ar->trap_tr_set ? ar->trap_tr[1] : 2.45f); CYF(g_tr.train + 0xA8u) = g_tr.tz;
            CYU(g_tr.train + 8u) |= 1u;
        }
        float fx = g_tr.tx + g_tr.dir * g_tr.front;
        if (rec && g_tr.phase == 2 && !g_tr.tcam && g_tr.fr + 40.0f >= (float)ar->trap_hit[g_tr.an - 1u]) {
            /* the get-up stays in the shot beside him; only now the view down the track at the train */
            float hx = g_tr.hold[0];
            g_tr.tcam = 1;
            ar_camera(hx + g_tr.dir * 6.0f, 1.3f, side * (ar->trap_edge - 1.2f), hx - g_tr.dir * 3.0f, ar->trap_floor + 0.9f, g_tr.z);
            CYF(0x00621724u) = CYF(0x00621728u) = 1.0f;    /* a cut, not a glide through him */
        }
        if (rec && g_tr.phase == 2 && !g_tr.snd && g_tr.fr + 150.0f >= (float)ar->trap_hit[g_tr.an - 1u]) { g_tr.snd = 1; ar_trap_play(ar, 2); }
        int hit = rec ? g_tr.fr >= (float)ar->trap_hit[g_tr.an - 1u] : (fx - vx) * g_tr.dir >= -0.5f;
        if (g_tr.phase == 2 && hit) {     /* hit */
            float at[3] = { rec ? g_tr.hold[0] : vx, rec ? g_tr.hold[1] + 0.3f : stand + 0.35f, rec ? g_tr.hold[2] : g_tr.z }, fw[3] = { g_tr.dir, 0.25f, -side * 0.35f };
            ar_burst(AF_BLOOD, at, 200, fw, 0.42f, 0.16f, 0.35f, 0.13f);
            rs_cy_blood(1u, 16u, f, v); rs_cy_blood(3u, 16u, f, v); rs_cy_blood(3u, 3u, f, v);
            ((void (*)(u32))0x000409A0u)(0x10u);                    /* _bgnd_level_fatality_start (freezes the fighters) */
            ((void (*)(u32))0x000911F0u)((u32)g_tr.p);              /* _kill_plyr_life(player 0/1) */
            ((void (*)(u32, float))0x00050510u)(2u, 0.05f);          /* camera shake */
            ar_trap_play(ar, 3);
            if (ar->trap_head) {                            /* "trap_head = 1": the train takes his head off (MKA's take) */
                rs_fat_crush_head(v);
                rs_cy_blood(0x18u, 9u, f, v);
            }
            g_tr.phase = 3; g_tr.t = 0.0f; g_tr.st = 5;
            if (rec) {                                      /* where and how the take leaves him */
                float r[3];
                ar_root(rec, (float)CYU(rec + 0x18u) - 1.0f, r);
                g_tr.lie[0] = g_tr.ox + g_tr.c * r[0]; g_tr.lie[1] = g_tr.oy + r[1]; g_tr.lie[2] = g_tr.oz + g_tr.c * r[2];
            }
            if (rec) g_tr.st = 4;                           /* the take goes on: the train throws him (hidden a moment later) */
            if (ar_dbg()) printf("[trap] hit player %d\n", g_tr.p + 1);
        }
        if (g_tr.phase == 3) {
            if (rec && g_tr.st == 4 && g_tr.t >= 3.0f) g_tr.st = 5;   /* inside the train from here */
            /* the train's tail end (model length 42.6 m behind its leading end when trap_train is given) */
            float rear = g_tr.tx + g_tr.dir * (g_tr.front - 42.6f);
            float bx = rec ? g_tr.lie[0] : vx + g_tr.dir * 3.5f;
            int past = ar->trap_tr_set ? (rear - bx) * g_tr.dir > 1.0f : g_tr.t >= 50.0f;
            if (g_tr.st == 5 && past) {                             /* the train is past him */
                /* the body lies where the take (Armageddon's own anim) ends, in its last pose, from the moment the
                 * train's tail clears him; the camera swings over from the train shot to look down at it from the
                 * platform edge (rates 0.04: a slow pan) */
                if (rec) { g_tr.hold[0] = g_tr.lie[0]; g_tr.hold[1] = g_tr.lie[1]; g_tr.hold[2] = g_tr.lie[2]; }
                else { g_tr.hold[0] = bx; g_tr.hold[1] = low; g_tr.hold[2] = side * (ar->trap_track + 0.3f); }
                float at[3] = { g_tr.hold[0], low + 0.2f, g_tr.hold[2] }, up[3] = { 0.0f, 1.0f, 0.0f };
                g_tr.st = 6;
                ar_burst(AF_BLOOD, at, 40, up, 0.03f, 0.05f, 0.6f, 0.11f);
                if (ar->trap_head) {                        /* blood pumps out of the neck while he lies there */
                    static float off[3] = { 0.0f, 0.05f, 0.0f }, dir[3] = { 0.0f, 0.75f, 0.0f };
                    u32 sk = ar_skel(g_tr.p);
                    if (sk) ((u32 (*)(u32, u32, u32, u32, float *, float *))0x0004E540u)(0x003E8AC8u, f, sk, 9u, off, dir);
                }
                ar_camera(g_tr.hold[0] - g_tr.dir * 3.0f, 1.9f, side * (ar->trap_edge - 1.0f), g_tr.hold[0], ar->trap_floor + 0.1f, g_tr.hold[2]);
                CYF(0x00621724u) = CYF(0x00621728u) = 0.04f;
            }
            if (g_tr.t >= 200.0f) {
                if (rs_obj_ok(g_tr.train, g_tr.tid)) ((void (*)(u32))0x00132980u)(g_tr.train);
                g_tr.train = 0;
                ((void (*)(void))0x00040A40u)();                    /* _bgnd_level_fatality_end */
                {   /* anims back to the game (it resets them for the next round), the lying pose stays */
                    u32 pr = ar_anim_proc(f);
                    if (g_tr.ctl && pr && ((u32 (*)(u32))0x0013BDF0u)(pr) == g_tr.ctl) {
                        if (rec) ar_pose_rec(rec, (float)CYU(rec + 0x18u) - 1.0f, 0); else ar_pose(AR_FALL, 99.0f, 0);
                        ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);
                    }
                }
                g_tr.phase = 4;
                if (ar_dbg()) printf("[trap] done\n");
            }
        }
    }
}
/* MKD_DBG_PARTS=<frame>[:<texture prefix>]: every part of the loaded arena model (id, flags, LTM position,
 * material textures) once at that frame. */
static void ar_dbg_parts(u32 obj) {
    static const char *e = (const char *)1; static u32 at_fr, done;
    if (e == (const char *)1) { e = getenv("MKD_DBG_PARTS"); if (e) { const char *q = e; at_fr = dbg_parse_u32(&q); } }
    if (!e || done || !g_bridge || g_bridge->frame_seq < at_fr || obj < 0x10000u) return;
    done = 1;
    { u32 co = *(u32 *)0x006217F8u; u32 dev = *(u32 *)0x002F8068u;
      if (co && CYU(co + 4u) != *(u32 *)0x006217FCu) co = 0;
      const float *V = dev ? (const float *)(dev + 0xc60u) : 0;
      if (co) printf("[parts] camera object %08X pos %.2f %.2f %.2f\n", co, CYF(co + 0xA0u), CYF(co + 0xA4u), CYF(co + 0xA8u));
      if (V) {   /* camera position from the view matrix: -R^T t */
          float px = -(V[0]*V[12] + V[1]*V[13] + V[2]*V[14]), py = -(V[4]*V[12] + V[5]*V[13] + V[6]*V[14]), pz = -(V[8]*V[12] + V[9]*V[13] + V[10]*V[14]);
          printf("[parts] view matrix camera %.2f %.2f %.2f, looks along %.2f %.2f %.2f\n", px, py, pz, V[2], V[6], V[10]); } }
    { u32 vs = *(u32 *)0x00480FE0u; printf("[parts] current VS %08X clear colour %08X fog %u colour %08X\n", vs, g_bridge->clear_color, *(u32 *)0x002F7F40u, *(u32 *)0x002F7FF8u);
      for (u32 a = 0x00440000u; a < 0x00480000u; a += 4u) if (*(u32 *)a == 0x024B3551u) printf("[parts] VS 024B3551 stored at %08X\n", a);
      for (u32 a = 0x00510000u; a < 0x00630000u; a += 4u) if (*(u32 *)a == 0x024B3551u) printf("[parts] VS 024B3551 stored at %08X\n", a); }
    const char *pre = e; while (*pre && *pre != ':') pre++; if (*pre) pre++;
    for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
        u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
        for (u32 l = clump ? CYU(end) : end; l != end && k < 1024u; l = CYU(l), k++) {
            u32 at = l - 0x40u, fr = CYU(at + 4u), g = CYU(at + 0x18u), nm = g ? CYU(g + 0x24u) : 0u, ml = g ? CYU(g + 0x20u) : 0u;
            char names[160]; u32 n = 0, hit = !*pre;
            for (u32 m = 0; m < nm && m < 6u; m++) {
                u32 t = CYU(CYU(ml + 4u * m)); const char *q = t ? (const char *)(t + 0x10u) : "-";
                if (*pre) { const char *a = q, *b = pre; while (*b && *a == *b) { a++; b++; } if (!*b) hit = 1; }
                while (*q && n < sizeof names - 2) names[n++] = *q++;
                names[n++] = ' ';
            }
            names[n] = 0;
            if (!hit) continue;
            printf("[parts] clump %u part %x at %08X flags %02X frame %08X ltm %.2f %.2f %.2f model %.2f %.2f %.2f parent %08X right %.3f %.3f %.3f | %s\n", c, CYU(at + 0x80u), at,
                   *(u8 *)(at + 2u), fr, fr ? CYF(fr + 0x80u) : 0.f, fr ? CYF(fr + 0x84u) : 0.f, fr ? CYF(fr + 0x88u) : 0.f,
                   fr ? CYF(fr + 0x40u) : 0.f, fr ? CYF(fr + 0x44u) : 0.f, fr ? CYF(fr + 0x48u) : 0.f, fr ? CYU(fr + 4u) : 0u,
                   fr ? CYF(fr + 0x50u) : 0.f, fr ? CYF(fr + 0x54u) : 0.f, fr ? CYF(fr + 0x58u) : 0.f, names);
        }
    }
}
/* MKD_DBG_PARTFLAGS=1: log every arena part whose draw flags byte (atom +2) changes, with the frame */
static void ar_dbg_partflags(u32 obj) {
    static int on = -1; static u32 seen_obj, at_[1024]; static u8 fl[1024]; static u32 n;
    if (on < 0) on = getenv("MKD_DBG_PARTFLAGS") != 0;
    if (!on || obj < 0x10000u || !g_bridge) return;
    if (obj != seen_obj) { seen_obj = obj; n = 0;
        for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
            u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
            for (u32 l = clump ? CYU(end) : end; l != end && k < 1024u && n < 1024u; l = CYU(l), k++) {
                at_[n] = l - 0x40u; fl[n] = *(u8 *)(at_[n] + 2u); n++; } }
        printf("[partflags] watching %u parts\n", n); return; }
    for (u32 i = 0; i < n; i++) { u8 f = *(u8 *)(at_[i] + 2u);
        if (f != fl[i]) { printf("[partflags] f %u part %x flags %02X -> %02X\n", g_bridge->frame_seq, CYU(at_[i] + 0x80u), fl[i], f); fl[i] = f; } }
}
static void ar_tick(void) {
    static u32 last;
    u32 id = *(u32 *)0x00620F38u, obj = *(u32 *)0x00620F4Cu, now = *(u32 *)0x0061C3F8u;
    ar_dbg_parts(obj);
    ar_dbg_partflags(obj);
    { static int d = -1; if (d < 0) { const char *e = getenv("MKD_DBG_UVLIST"); d = e ? (int)dbg_parse_u32(&e) : 0; }
      if (d && g_bridge && g_bridge->frame_seq >= (u32)d && *(u32 *)0x004724BCu) { static int rep; d = ++rep < 3 ? d + 30 : 0;   /* the game's uv-scroll records (0x4724BC) */
          u32 n = 0;
          for (u32 l = *(u32 *)0x004724BCu; l && n < 64; l = CYU(l + 4u), n++) {
              u32 r = CYU(l);
              printf("[uvlist] frame %u node %08X rec %08X id %08X/%08X owner %08X atomic %08X mode %u flags %X speeds %g %g pos %g %g\n", g_bridge->frame_seq, l, r, CYU(l + 0x10u),
                     r ? CYU(r + 4u) : 0u, r ? CYU(r + 8u) : 0u, r ? CYU(r + 0x10u) : 0u, r ? CYU(r + 0x14u) : 0u, r ? CYU(r + 0x18u) : 0u,
                     r ? CYF(r + 0x1Cu) : 0.f, r ? CYF(r + 0x20u) : 0.f, r ? CYF(r + 0x60u) : 0.f, r ? CYF(r + 0x64u) : 0.f);
              if (r && CYU(r + 8u) && CYU(r + 0x10u)) {
                  u32 own = CYU(r + 8u), at = CYU(r + 0x10u), geo = CYU(at + 0x18u);
                  printf("[uvlist]   owner id %08X want %08X geometry %08X materials %u first %08X\n", CYU(own + 4u), CYU(r + 0xCu), geo,
                         geo ? CYU(geo + 0x24u) : 0u, geo && CYU(geo + 0x24u) ? CYU(CYU(geo + 0x20u)) : 0u);
              }
          }
          printf("[uvlist] %u records\n", n); } }
    { static int d = -1; if (d < 0) d = getenv("MKD_DBG_CAMZ") != 0;
      u32 co = *(u32 *)0x006217F8u; if (co && CYU(co + 4u) != *(u32 *)0x006217FCu) co = 0;
      if (d && co && g_bridge && (g_bridge->frame_seq % 10u) == 0u)
          printf("[camz] frame %u z %.2f x %.2f intro %u belt14 %02X belt15 %02X\n", g_bridge->frame_seq, CYF(co + 0xA8u), CYF(co + 0xA0u),
                 ((u32 (*)(void))0x0004A4A0u) ? 0u : 0u, 0u, 0u); }
    { static int py = -2; if (py == -2) { const char *e = getenv("MKD_DBG_PY"); py = e ? (int)dbg_parse_u32(&e) : -1; }
      if (py >= 0 && g_bridge && g_bridge->frame_seq >= (u32)py && ar_skel(0) && ar_skel(1))     /* test aid: positions per frame */
          printf("[py] f %u P1 %.2f %.2f %.2f P2 %.2f %.2f %.2f flags %08X game %08X victim %08X skel1 %08X\n", g_bridge->frame_seq, CYF(ar_skel(0) + 0xA0u), CYF(ar_skel(0) + 0xA4u),
                 CYF(ar_skel(0) + 0xA8u), CYF(ar_skel(1) + 0xA0u), CYF(ar_skel(1) + 0xA4u), CYF(ar_skel(1) + 0xA8u), CYU(ar_skel(1) + 8u),
                 CYU(0x00620F20u), CYU(0x00620F6Cu), ar_skel(1)); }
    { static int on = -1; static float c[6]; static u32 at;     /* test aid MKD_TEST_CAM="px py pz lx ly lz@frame": hold the camera there */
      if (on < 0) { const char *e = getenv("MKD_TEST_CAM"); on = 0;
          if (e) { int k = 0; while (k < 6 && ar_num(&e, &c[k])) k++; while (*e && *e != 0x40) e++; if (k == 6 && *e) { e++; at = dbg_parse_u32(&e); on = 1; } } }
      if (on && g_bridge && g_bridge->frame_seq >= at && rs_fighter(0) && rs_fighter(1)) {
          u32 cp = *(u32 *)0x0046B8A8u;
          if (cp && CYU(cp + 0x30u) != 0x00053D20u) { ar_camera(c[0], c[1], c[2], c[3], c[4], c[5]); ((void (*)(u32, u32))0x0004EC90u)(0x00053D20u, 1u); }
          CYF(0x00621708u) = c[0]; CYF(0x0062170Cu) = c[1]; CYF(0x00621710u) = c[2];
          CYF(0x00621714u) = c[3]; CYF(0x00621718u) = c[4]; CYF(0x0062171Cu) = c[5];
          CYF(0x00621724u) = CYF(0x00621728u) = 1.0f; CYU(0x00621700u) = 4u; CYU(0x00621704u) = 4u; } }
    { static int ft = -1; if (ft < 0) ft = getenv("MKD_FORCE_TRAPS") != 0;     /* test aid: death traps on in any mode */
      if (ft) *(u32 *)0x006221CCu |= 0x100u; }                                       /* option word, bit 0x100 = FUN_00028E60(9) */
    {   /* test aid MKD_TEST_FLOOR="<floor y> <level #>@frame": the fight goes on on that floor (multi-floor arenas) */
      static int on = -1; static float fy, lv; static u32 fat;
      if (on < 0) { const char *e = getenv("MKD_TEST_FLOOR"); on = 0;
          if (e && ar_num(&e, &fy) && ar_num(&e, &lv)) { const char *a = e; while (*a && *a != 0x40) a++;
              if (*a) { a++; fat = dbg_parse_u32(&a); on = 1; } } }
      if (on && g_bridge && g_bridge->frame_seq >= fat && g_bridge->frame_seq < fat + 3u && rs_fighter(0) && rs_fighter(1) && ar_skel(0) && ar_skel(1)) {
          if (g_bridge->frame_seq == fat) {
              *(u32 *)0x00620F3Cu = (u32)lv;
              ((void (*)(float))0x0002D020u)(fy);
              printf("[testfloor] floor %g, level %u\n", fy, (u32)lv);
          }
          for (u32 p = 0; p < 2u; p++) ar_put(p, CYF(ar_skel(p) + 0xA0u), fy + 0.9f, CYF(ar_skel(p) + 0xA8u));
      } }
    for (int q = 0; q < 2; q++) {   /* test aids MKD_TEST_POS / MKD_TEST_POS2="x1 z1 x2 z2@frame": put both fighters there */
      static int on[2] = { -1, -1 }; static float tp[2][4]; static u32 at[2];
      if (on[q] < 0) { const char *e = getenv(q ? "MKD_TEST_POS2" : "MKD_TEST_POS"); on[q] = 0;
          if (e) { int k = 0; while (k < 4 && ar_num(&e, &tp[q][k])) k++;
                   const char *a = e; while (a && *a && *a != 0x40) a++; if (k == 4 && a && *a) { a++; at[q] = dbg_parse_u32(&a); on[q] = 1; } } }
      if (on[q] && !at[q] && g_bridge && *(u32 *)0x00620314u && !*(u32 *)0x00620310u) { at[q] = g_bridge->frame_seq + 2u; on[q] = 2; }  /* "@0" = when FINISH HIM shows */
      if (on[q] && at[q] && g_bridge && g_bridge->frame_seq >= at[q] && g_bridge->frame_seq < at[q] + 3u && rs_fighter(0) && rs_fighter(1) && ar_skel(0) && ar_skel(1)) {
          ar_put(0, tp[q][0], CYF(ar_skel(0) + 0xA4u), tp[q][1]); ar_put(1, tp[q][2], CYF(ar_skel(1) + 0xA4u), tp[q][3]);
          if (g_bridge->frame_seq == at[q]) printf("[testpos] fighters put at (%g, %g) / (%g, %g)\n", tp[q][0], tp[q][1], tp[q][2], tp[q][3]); } }
    u32 step = now - last;
    last = now;
    if (step > 3u) step = 1u;
    if (id < AR_BASE || id >= g_ar_end) { g_tr.phase = 0; az_tick(0); am_tick(-1, 0, 0); ma_tick(0); mn_off(); return; }
    am_tick((int)(id - AR_BASE), obj, step);
    ma_tick(1);
    ArArena *ar = &g_ar[id - AR_BASE];
    if (obj >= 0x10000u) ar_intro_tick(ar, obj, step);
    if (obj >= 0x10000u) ar_intro_script_tick(ar, obj, step);
    if (step) mn_tick(step);
    if (obj >= 0x10000u) ar_trap_tick(ar, step);
    if (obj >= 0x10000u && ar->nact && step && rs_fighter(0) && rs_fighter(1) && CYU(rs_fighter(0) + 0x30u) && CYU(rs_fighter(1) + 0x30u))
        ar_actors_tick(ar);
    if (obj >= 0x10000u && ar->nmorph) ar_morph_tick(ar, now);
    if (obj >= 0x10000u && ar->nslosh) ar_slosh_tick(ar, step);
    if (obj >= 0x10000u && ar->souls) ar_souls_tick(ar, step);
    if (obj >= 0x10000u && g_nare) ar_emit_tick((int)(id - AR_BASE), step);
    if (obj >= 0x10000u) az_tick(step);
    if (obj >= 0x10000u && ar->fat_hide != 0.0f) {
        /* fatality_hide: Armageddon's own stage fatality (Tekunin Prison's ceiling fan) leaves the victim to its
           script, which keeps him in the fan and then flies him on above it; he should be gone once the fan has
           him. Stage fatality running = 0x620F20 bit 0x10; victim body object = *0x620F6C.
           Hidden with the object flag 0x40000 (native 1377); back when the stage fatality is over. */
        static u32 hid;
        u32 run = CYU(0x00620F20u) & 0x10u, body = CYU(0x00620F6Cu);
        if (run && !hid && body >= 0x10000u && CYF(body + 0xA4u) >= ar->fat_hide) {
            CYU(body + 8u) |= 0x40000u; hid = body;
            if (ar_dbg()) printf("[arena] stage fatality victim hidden at y %.2f\n", CYF(body + 0xA4u));
        }
        if (!run && hid) { CYU(hid + 8u) &= ~0x40000u; hid = 0; }
    }
    if (obj >= 0x10000u && ar->nplace) ar_place_apply(ar, obj);
    if (!step || !ar->ndrift || obj < 0x10000u) return;
    for (u32 c = 0; c < CYU(obj + 0x14u) && c < 8u; c++) {
        u32 clump = CYU(obj + 0x18u + 4u * c), end = clump + 8u, k = 0;
        for (u32 l = clump ? CYU(end) : end; l != end && k < 64u; l = CYU(l), k++) {
            u32 at = l - 0x40u, fr = CYU(at + 4u), pid = CYU(at + 0x80u) & 0xFFFu;
            for (u32 i = 0; fr && i < ar->ndrift; i++) {
                if (ar->drift_id[i] != pid) continue;
                const float *d = ar->drift[i];
                float x = CYF(fr + 0x40u) + d[0] * (float)step;
                if (x > d[2]) x -= d[2] - d[1];
                if (x < d[1]) x += d[2] - d[1];
                CYF(fr + 0x40u) = x;
                CYU(fr + 0x1Cu) &= ~0x20000u;
                ((void (*)(u32))0x001F9270u)(fr);
            }
        }
    }
}
/* Arenas made from Deadly Alliance: see-through parts take their transparency from the vertices. */
static int ar_vertex_alpha(void) {
    u32 id = *(u32 *)0x00620F38u;
    return id >= AR_BASE && id < g_ar_end && g_ar[id - AR_BASE].own;
}
static u32 ar_group_now(void) {
    u32 id = *(u32 *)0x00620F38u;
    return id >= AR_BASE && id < g_ar_end ? g_ar_group : 0u;
}
static void ar_loaded(u32 group) {
    ((void (*)(u32))0x00025560u)(group);
    g_ar_group = group;
    g_tr.phase = 0;
    u32 id = *(u32 *)0x00620F38u;
    if (id >= AR_BASE && id < g_ar_end && g_ar[id - AR_BASE].nparts) ar_parts(&g_ar[id - AR_BASE], group);
}
/* The arena's startup script. Some Konquest arenas look different per mission (FUN_000C17A0: 0x61E76C >> 16):
 * "mission =" makes it see that one. */
static void ar_startup(u32 task) {
    ma_arena_mode(ar_cur() != 0);
    u32 id = *(u32 *)0x00620F38u, old = *(u32 *)0x0061E76Cu;
    u32 m = id >= AR_BASE && id < g_ar_end ? g_ar[id - AR_BASE].mission : 0u;
    if (m) *(u32 *)0x0061E76Cu = m << 16 | (old & 0xFFFFu);
    if (getenv("MKD_DBG_ARENA")) printf("[arena] startup script, stage %u, mission %u\n", id, m);
    ((void (*)(u32))0x0012BE10u)(task);
    if (m) *(u32 *)0x0061E76Cu = old;
}
/* FUN_000406F0(stage): locked? Ours never are. */
void ar_locked_stub(void) ASM_NAME(ar_locked_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "ar_locked_stub:\n"
    "mov eax, [esp+4]\n"
    "cmp eax, 0x24\n"
    "jl 1f\n"
    "cmp eax, DWORD PTR [g_ar_end]\n"
    "jge 1f\n"
    "xor eax, eax\n"
    "ret\n"
    "1: push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x24\n"
    "push 0x000406f6\n"
    "ret\n"
    ".att_syntax prefix\n"
);

/* "no_depth_write = KK_FloorTileSides ...", "decal = ...": materials with these texture names are drawn without depth writes.
 * Katakombs' ice tiles are boxes; neighbouring tiles' side faces lie in one plane, both are see-through and write
 * depth, so they fought (flickering hatch under the ice). */
/* "trap_sound = bg_subway_station 36 48 44 58 32 70": the trap's sounds, events of that bank (the mod ships it in
 * files/sndsxbox): hitting the far wall, landing on the track bed, the train going by, the train hitting him,
 * its horn; last = the victim's fighter voice (70 = the Sky Temple fall scream). -1 = none. */
static void ar_trap_sound_line(ArArena *ar, const char *s) {
    while (*s == ' ' || *s == '\t') s++;
    u32 n = 0;
    while (s[n] > ' ' && n < 23u) { ar->trap_bank[n] = s[n]; n++; }
    ar->trap_bank[n] = 0;
    s += n;
    for (int i = 0; i < 6; i++) {
        float v = -1.0f;
        ar->trap_snd[i] = ar_num(&s, &v) ? (int)v : -1;
    }
}
static void ar_trap_play(const ArArena *ar, int k) {
    if (ar && ar->trap_bank[0] && ar->trap_snd[k] >= 0) host_play_bank(ar->trap_bank, (u32)ar->trap_snd[k], 1.0f);
}
static void ar_nozw_line(ArArena *ar, const char *s, int decal) {
    while (*s && ar->nnozw < 16u) {
        while (*s == ' ' || *s == '\t' || *s == ',') s++;
        u32 n = 0;
        while (*s && *s != ' ' && *s != '\t' && *s != ',' && n < 31u) ar->nozw[ar->nnozw][n++] = *s++;
        while (*s && *s != ' ' && *s != '\t' && *s != ',') s++;
        if (n) { if (decal) ar->nozw_decal |= 1u << ar->nnozw; ar->nozw[ar->nnozw++][n] = 0; }
    }
}
static int ar_no_zwrite(const char *name) {
    u32 id = *(u32 *)0x00620F38u;
    if (id < AR_BASE || id >= g_ar_end || !name) return 0;
    const ArArena *ar = &g_ar[id - AR_BASE];
    for (u32 i = 0; i < ar->nnozw; i++) {
        const char *a = ar->nozw[i], *b = name;
        while (*a && (*a | 32) == (*b | 32)) { a++; b++; }
        if (!*a && !*b) return (ar->nozw_decal >> i) & 1u ? 2 : 1;
    }
    /* Armageddon's hazard / death-trap warning strips (zone_red, zone_yellow, zone_green, Zone_red, bt_strikezone)
       lie exactly on the floor in every arena: always decals (they flickered against the floor) */
#define AR_LC(c) ((c) >= 'A' && (c) <= 'Z' ? (c) | 32 : (c))
    for (const char *q = name; *q; q++) {
        const char *a = "zone_", *b = q;
        while (*a && AR_LC(*b) == *a) { a++; b++; }
        int hit = !*a && q == name;                                     /* zone_* */
        if (!hit) { a = "strikezone"; b = q; while (*a && AR_LC(*b) == *a) { a++; b++; } hit = !*a; }
        if (hit) {
            static u32 logged;
            if (logged < 6u && ar_dbg()) { logged++; printf("[arena] warning strip %s drawn as a decal\n", name); }
            return 2;
        }
    }
#undef AR_LC
    return 0;
}
static int ar_key(char *s, const char *key, char *out, u32 max) {
    u32 k = 0;
    while (key[k] && (s[k] == key[k] || (s[k] >= 'A' && s[k] <= 'Z' && (s[k] | 32) == key[k]))) k++;
    if (key[k]) return 0;
    s += k;
    while (*s == ' ' || *s == '\t') s++;
    if (*s != '=') return 0;
    s++;
    while (*s == ' ' || *s == '\t') s++;
    u32 n = 0;
    while (*s && *s != ';' && *s != '\r' && n + 1u < max) out[n++] = *s++;
    while (n && (out[n - 1u] == ' ' || out[n - 1u] == '\t')) n--;
    out[n] = 0;
    return 1;
}
/* Anim records (MKA3) from a mod file: the game's own records are the file bytes as they are, so a copy in
 * game memory can be handed to the anim controller like one looked up by id. */
static float fabsf_(float x) { return x < 0.0f ? -x : x; }
static const u16 *ar_root_keys(u32 rec, u32 *n) {
    u32 nt = CYU(rec + 0x1Cu);
    for (u32 i = 0; i < nt && i < 64u; i++) {
        u32 *e = (u32 *)(rec + 0x3Cu + 12u * i);
        if (e[0] == 1u && e[1] == 0u) { *n = CYU(rec + 0x18u) + 1u; return (const u16 *)(rec + e[2]); }
    }
    *n = 0;
    return 0;
}
static void ar_root(u32 rec, float f, float *o) {        /* root position at frame f in metres: side, up, forward */
    u32 n;
    const u16 *k = ar_root_keys(rec, &n);
    o[0] = o[1] = o[2] = 0.0f;
    if (!k || !n) return;
    if (f < 0.0f) f = 0.0f;
    u32 i = (u32)f;
    if (i >= n - 1u) { i = n - 1u; f = (float)i; }
    u32 j = i + 1u < n ? i + 1u : i;
    float u = f - (float)i;
    for (int a = 0; a < 3; a++)
        o[a] = ((float)(short)k[4u * i + 1u + (u32)a] * (1.0f - u) + (float)(short)k[4u * j + 1u + (u32)a] * u) * 0.001f;
}
/* an .mka file next to the .ini, read once into game memory (a loaded anim record is the file unchanged) */
static u32 ar_mka_file(const char *ini, const char *name, u32 n) {
    static struct { char path[160]; u32 rec; } cache[48];
    static u32 ncache;
    char path[512];
    u32 d = 0;
    for (u32 i = 0; ini[i] && i < 400u; i++) if (ini[i] == '/') d = i + 1u;
    if (d + n >= sizeof path) return 0;
    memcpy(path, ini, d); memcpy(path + d, name, n); path[d + n] = 0;
    for (u32 i = 0; i < ncache; i++) if (!strcmp(cache[i].path, path)) return cache[i].rec;
    static u8 buf[0x20000];
    int fd = open(path, 0), got = 0, r;
    if (fd >= 0) { while (got < (int)sizeof buf && (r = read(fd, buf + got, sizeof buf - (u32)got)) > 0) got += r; close(fd); }
    if (got < 0x48 || memcmp(buf, "MKA\x03", 4)) { printf("[arena] anim %s: can't read it\n", path); return 0; }
    u8 *m = game_alloc((u32)got, 16u);
    if (!m) return 0;
    memcpy(m, buf, (u32)got);
    if (ncache < 48u && d + n < 160u) { memcpy(cache[ncache].path, path, d + n + 1u); cache[ncache++].rec = (u32)m; }
    return (u32)m;
}
/* model = NAME [x y z turn scale]: a static model item of the arena pack (no skeleton, no anims), e.g. the parts
 * of an Armageddon arena its script loads beside BACKGROUND (Bell Tower's upper floor, sky domes). Kept like an actor. */
static void ar_actor_line(ArArena *ar, const char *ini, const char *s);
static void ar_model_line(ArArena *ar, const char *ini, const char *s) {
    u32 n0 = ar->nact;
    ar_actor_line(ar, ini, s);
    if (ar->nact == n0 && ar->act && ar->nact < AR_ACTORS && ar->act[ar->nact].model[0]) {
        ar->act[ar->nact].nanim = 0; ar->act[ar->nact].speed = 0.0f; ar->nact++;
    }
}
static void ar_actor_line(ArArena *ar, const char *ini, const char *s) {
    if (!ar->act) ar->act = game_alloc(AR_ACTORS * sizeof(ArActor), 16u);
    if (!ar->act || ar->nact >= AR_ACTORS) return;
    ArActor *a = &ar->act[ar->nact];
    memset(a, 0, sizeof *a);
    while (*s == ' ' || *s == '\t') s++;
    u32 n = 0;
    while (s[n] > ' ' && n < sizeof a->model - 1u) { a->model[n] = s[n]; n++; }
    a->model[n] = 0;
    s += n;
    float v[6] = { 0, 0, 0, 0, 1, 1 };
    for (u32 i = 0; i < 6u && ar_num(&s, &v[i]); i++) ;
    a->pos[0] = v[0]; a->pos[1] = v[1]; a->pos[2] = v[2];
    a->yaw = v[3] * 0.017453293f; a->scale = v[4] > 0.0f ? v[4] : 1.0f; a->speed = v[5];
    while (a->nanim < 6u) {
        while (*s == ' ' || *s == '\t') s++;
        for (n = 0; s[n] > ' '; n++) ;
        if (!n) break;
        u32 r = ar_mka_file(ini, s, n);
        if (r) a->anim[a->nanim++] = r;
        s += n;
    }
    if (a->model[0] && a->nanim) ar->nact++;
}
static void ar_morph_line(ArArena *ar, const char *ini, const char *s) {
    if (!ar->morph) ar->morph = game_alloc(AR_MORPHS * sizeof(ArMorph), 16u);
    if (!ar->morph || ar->nmorph >= AR_MORPHS) return;
    while (*s == ' ' || *s == '\t') s++;
    u32 n = 0, d = 0;
    while (s[n] > ' ') n++;
    for (u32 i = 0; ini[i] && i < 400u; i++) if (ini[i] == '/') d = i + 1u;
    char path[512];
    if (!n || d + n >= sizeof path) return;
    memcpy(path, ini, d); memcpy(path + d, s, n); path[d + n] = 0;
    static u8 buf[0x10000];
    int fd = open(path, 0), got = 0, r;
    if (fd >= 0) { while (got < (int)sizeof buf && (r = read(fd, buf + got, sizeof buf - (u32)got)) > 0) got += r; close(fd); }
    u32 nv = got >= 12 ? *(u32 *)(buf + 4) : 0u, nk = got >= 12 ? *(u32 *)(buf + 8) : 0u;
    if (got < 12 || memcmp(buf, "MKDM", 4) || !nv || !nk || nv > 4096u || nk > 256u || (u32)got != 12u + 24u * nv + 8u * nk) {
        printf("[arena] morph %s: can't read it\n", path); return;
    }
    u8 *m = game_alloc((u32)got, 16u);
    if (!m) return;
    memcpy(m, buf, (u32)got);
    ArMorph *mo = &ar->morph[ar->nmorph++];
    memset(mo, 0, sizeof *mo);
    mo->nv = nv; mo->nkey = nk;
    mo->base = (float *)(m + 12); mo->tgt = mo->base + 3u * nv;
    mo->kf = (u32 *)(m + 12 + 24u * nv); mo->kw = (float *)mo->kf;
    mo->last = -1.0f;
}
/* draw_indexed_3d: a vertex buffer is being drawn; is it one of the current arena's morphing parts? */
static void ar_morph_note(const u8 *vbase, u32 stride) {
    ArArena *ar = ar_cur();
    if (!ar || !ar->nmorph || stride < 12u) return;
    for (u32 i = 0; i < ar->nmorph; i++) if (ar->morph[i].vb == (u32)vbase) return;
    for (u32 i = 0; i < ar->nmorph; i++) {
        ArMorph *mo = &ar->morph[i];
        if (mo->vb || memcmp(vbase, mo->base, 12) || memcmp(vbase + stride, mo->base + 3, 12)) continue;
        mo->vb = (u32)vbase; mo->stride = stride; mo->last = -1.0f;
        if (ar_dbg()) printf("[arena] morph %u: vertex buffer %08X stride %u, %u vertices\n", i, mo->vb, stride, mo->nv);
        return;
    }
}
static void ar_morph_tick(ArArena *ar, u32 now) {
    for (u32 i = 0; i < ar->nmorph; i++) {
        ArMorph *mo = &ar->morph[i];
        if (!mo->vb) continue;
        float *p0 = (float *)mo->vb;
        if (mo->last >= 0.0f) {         /* still our part? (vertex 0 holds what we wrote last) */
            float e = mo->base[0] + (mo->tgt[0] - mo->base[0]) * mo->last;
            if (p0[0] != e) { mo->vb = 0; continue; }
        }
        u32 len = mo->kf[2u * (mo->nkey - 1u)], t = len ? (now + i * 37u) % len : 0u, k = 0;
        while (k + 1u < mo->nkey && mo->kf[2u * (k + 1u)] <= t) k++;
        float w = mo->kw[2u * k + 1u];
        if (k + 1u < mo->nkey) {
            u32 f0 = mo->kf[2u * k], f1 = mo->kf[2u * (k + 1u)];
            if (f1 > f0) w += (mo->kw[2u * (k + 1u) + 1u] - w) * (float)(t - f0) / (float)(f1 - f0);
        }
        if (w == mo->last) continue;
        for (u32 v = 0; v < mo->nv; v++) {
            float *p = (float *)(mo->vb + v * mo->stride);
            const float *a = mo->base + 3u * v, *b = mo->tgt + 3u * v;
            p[0] = a[0] + (b[0] - a[0]) * w; p[1] = a[1] + (b[1] - a[1]) * w; p[2] = a[2] + (b[2] - a[2]) * w;
        }
        mo->last = w;
    }
}
/* "flare = x y z  offset TEXTURE  offset TEXTURE ...": Deadly Alliance's lens flare (DA 0x69150 / 0x692F0 /
 * 0x69460): sprites of the arena's own pack on the line from the sun's spot on screen through the centre
 * (offset 1 = at the sun, 0 = centre, negative = past it), added on top, the size of their picture on a
 * 640x480 screen, fading from full near the centre to 1/4 at the edge, gone once the sun is off screen. */
static void ar_flare_line(ArArena *ar, const char *s) {
    float v[3] = { 0, 0, 0 };
    for (u32 i = 0; i < 3u && ar_num(&s, &v[i]); i++) ;
    memcpy(ar->sun, v, sizeof v);
    while (ar->nflare < 8u) {
        float k;
        if (!ar_num(&s, &k)) break;
        while (*s == ' ' || *s == '\t') s++;
        u32 n = 0;
        while (s[n] > ' ' && n < 23u) { ar->flare_tex[ar->nflare][n] = s[n]; n++; }
        ar->flare_tex[ar->nflare][n] = 0;
        s += n;
        if (!n) break;
        ar->flare_k[ar->nflare++] = k;
    }
}
/* "slosh = <part id> <amplitude>": Deadly Alliance's acid pool (DA 0x25490): the part scrolls (native 774 in the
 * startup script) and every tick its speeds become amplitude * sin(a), amplitude * sin(b); a starts at pi/2, b at
 * -pi/4, both move 1 degree a tick and turn back at +-pi/2. The game's scroll record (list 0x4724BC, node +0 =
 * record) is found by its atomic's part id (record +0x10 = atomic, +0x80 = id); speeds at +0x1C / +0x20. */
static void ar_slosh_line(ArArena *ar, const char *s) {
    float id, a;
    if (ar->nslosh < 4u && ar_num(&s, &id) && ar_num(&s, &a)) { ar->slosh_id[ar->nslosh] = (u32)id; ar->slosh_amp[ar->nslosh++] = a; }
}
static float ar_sinf(float x) { float r; __asm__("fsin" : "=t"(r) : "0"(x)); return r; }
static void ar_slosh_tick(ArArena *ar, u32 step) {
    static float a = 1.5707964f, b = -0.7853982f, da = -0.017453292f, db = 0.017453292f;
    for (u32 k = 0; k < step; k++) {
        a += da; b += db;
        if (b > 1.5707964f) db = -0.017453292f; else if (b < -1.5707964f) db = 0.017453292f;
        if (a > 1.5707964f) da = -0.017453292f; else if (a < -1.5707964f) da = 0.017453292f;
    }
    u32 n = 0;
    for (u32 l = CYU(0x004724BCu); l && n < 256u; l = CYU(l + 4u), n++) {
        u32 r = CYU(l), at = r ? CYU(r + 0x10u) : 0u;
        if (at < 0x10000u) continue;
        for (u32 i = 0; i < ar->nslosh; i++)
            if ((CYU(at + 0x80u) & 0xFFFu) == ar->slosh_id[i]) {
                *(float *)(r + 0x1Cu) = ar->slosh_amp[i] * ar_sinf(a);
                *(float *)(r + 0x20u) = ar->slosh_amp[i] * ar_sinf(b);
            }
    }
}

/* "souls = <x> <z> <SOUL SPRITE> <TRAIL SPRITE>": Deadly Alliance's souls in Shang Tsung's Palace (DA 0xA1590 /
 * 0xA1C10). Vortex (emitter 0x8005, 0xA1D90): one soul every 20 ticks on average, at most 100; each circles the
 * point (x, z) at angle index int(speed * age) of 1024 (speed 2..4), radius 6..9 shrinking by 2 over its 150 ticks,
 * height 2..20 times 0.999 a tick. Stream (emitter 0x8004, 0xA1710): one every 30 ticks, starts at z 99..101,
 * y 1..2; f = (z + 20) / 120, z += (1 + 7 (1 - f^2)) vz (vz -0.02..-0.07), y += vy (0..0.01),
 * x = 20 sin(pi (1 - f)) sin(2 pi age / 1024) - 7 (1 - sqrt f); gone at z -20. Both draw the soul face sprite
 * (1.5 m); the trail emitters (0x800A / 0x800E: 15 copies each) are drawn as fading glows left behind every 2 ticks. */
enum { SO_VORTEX, SO_STREAM, SO_TRAIL, SO_N };
static RsCgE *g_so[SO_N];
static void ar_souls_line(ArArena *ar, const char *s) {
    if (!ar_num(&s, &ar->soul_c[0]) || !ar_num(&s, &ar->soul_c[1])) return;
    for (int k = 0; k < 2; k++) {
        while (*s == ' ' || *s == '\t') s++;
        u32 n = 0;
        while (s[n] > ' ' && n < 23u) { ar->soul_tex[k][n] = s[n]; n++; }
        ar->soul_tex[k][n] = 0; s += n;
    }
    ar->souls = ar->soul_tex[0][0] && ar->soul_tex[1][0];
}
static float ar_so_sqrt(float x) { float r; __asm__("fsqrt" : "=t"(r) : "0"(x)); return r; }
static float ar_so_cos(float x) { float r; __asm__("fcos" : "=t"(r) : "0"(x)); return r; }
static float ar_so_emit(void) {
    u32 em = CYU(0x005FF3F4u);
    int kind = -1;
    for (int i = 0; i < SO_N; i++) if (em && g_so[i] && g_so[i]->em == em && g_so[i]->eid == CYU(em + 4u)) kind = i;
    if (kind < 0) return -1.0f;
    RsCgE *e = g_so[kind];
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, a = (u32)(q->alpha > 255.0f ? 255.0f : q->alpha < 0.0f ? 0.0f : q->alpha);
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = (a << 24) | 0xFFFFFFu;
        *(float *)(siz + o) = q->size;
    }
    CYU(em + 0x94u) = (u32)e->n;
    return 1.0f;
}
static RsCgE *ar_so_fx(ArArena *ar, int kind) {
    RsCgE *e = g_so[kind];
    if (e && e->em && rs_obj_ok(e->em, e->eid)) return e;
    u32 on = CYU(0x00620F4Cu);
    u32 t = g_ar_group ? ((u32 (*)(u32, const char *))0x00023800u)(g_ar_group, ar->soul_tex[kind == SO_TRAIL]) : 0u;
    if (on < 0x10000u || !t) { static int c; if (c++ < 3) printf("[souls] no sprite %s\n", ar->soul_tex[kind == SO_TRAIL]); return 0; }
    if (!e) e = g_so[kind] = (RsCgE *)game_alloc(sizeof(RsCgE), 16u);
    if (!e) return 0;
    memset(e, 0, sizeof *e);
    e->kind = kind;
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_CG_MAX, 0x32u, 0, 0, 0x501Au, (void *)ar_so_emit, &em);
    if (!pr || !em) return 0;
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, on, 0u);
    ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, t);
    CYF(em + 0x28u) = -1000.0f;
    CYU(em + 8u) |= 8u;
    e->em = em; e->eid = CYU(em + 4u);
    if (ar_dbg()) printf("[souls] emitter %d = %08X (%s)\n", kind, em, ar->soul_tex[kind == SO_TRAIL]);
    return e;
}
/* "emit = fire WSTL_BLAST 4 4 16 0.9 0.5 40  x,y,z x,y,z ...": a looping effect at fixed spots, with a sprite of the
 * arena pack (a cols x rows flipbook, frames used). kind: fire (rises a little, grows, plays the flipbook once over
 * its life), smoke (rises, spreads, fades), ember (small, rises fast and drifts), glow (stays, flickers).
 * size = sprite size in metres, rate = new sprites per tick per spot, life = ticks. MK: Armageddon's arena fx modules
 * (torch_fire, bgnd_fire, catapult_smoke...) rebuilt as host particles. */
enum { AE_FIRE, AE_SMOKE, AE_EMBER, AE_GLOW, AE_RAIN, AE_SPLASH };
typedef struct { int ar, kind; char spr[24]; u32 cols, rows, frames, np; float size, rate, life, acc, pts[24][3]; RsCgE *e; } ArEmit;
static ArEmit g_are[40];
static u32 g_nare;
static void ar_emit_line(int ari, const char *s) {
    if (g_nare >= 40u) return;
    ArEmit *m = &g_are[g_nare];
    memset(m, 0, sizeof *m);
    m->ar = ari;
    char w[32]; u32 n = 0;
    while (*s == ' ' || *s == '\t') s++;
    while (*s > ' ' && n < 31u) w[n++] = *s++;
    w[n] = 0;
    m->kind = !strcmp(w, "smoke") ? AE_SMOKE : !strcmp(w, "ember") ? AE_EMBER : !strcmp(w, "glow") ? AE_GLOW :
              !strcmp(w, "rain") ? AE_RAIN : !strcmp(w, "splash") ? AE_SPLASH : AE_FIRE;
    while (*s == ' ' || *s == '\t') s++;
    n = 0;
    while (*s > ' ' && n < sizeof m->spr - 1u) m->spr[n++] = *s++;
    float v[7] = { 1, 1, 1, 1, 0.3f, 30, 0 };
    for (int i = 0; i < 6; i++) ar_num(&s, &v[i]);
    m->cols = v[0] < 1 ? 1u : (u32)v[0]; m->rows = v[1] < 1 ? 1u : (u32)v[1]; m->frames = v[2] < 1 ? 1u : (u32)v[2];
    m->size = v[3]; m->rate = v[4]; m->life = v[5] < 2 ? 2.0f : v[5];
    while (m->np < 24u) {
        float x, y, z;
        if (!ar_num(&s, &x)) break;
        if (*s == ',') s++;
        if (!ar_num(&s, &y)) break;
        if (*s == ',') s++;
        if (!ar_num(&s, &z)) break;
        m->pts[m->np][0] = x; m->pts[m->np][1] = y; m->pts[m->np][2] = z; m->np++;
    }
    if (m->np || m->kind >= AE_RAIN) g_nare++;
}
static float ar_emit_cb(void) {
    u32 em = CYU(0x005FF3F4u);
    ArEmit *m = 0;
    for (u32 i = 0; i < g_nare; i++) if (em && g_are[i].e && g_are[i].e->em == em && g_are[i].e->eid == CYU(em + 4u)) m = &g_are[i];
    if (!m) return -1.0f;
    RsCgE *e = m->e;
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    float cu = 1.0f / (float)m->cols, cv = 1.0f / (float)m->rows;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, a = (u32)(q->alpha > 255.0f ? 255.0f : q->alpha < 0.0f ? 0.0f : q->alpha);
        u32 f = m->kind == AE_FIRE || m->kind == AE_SMOKE || m->kind == AE_SPLASH ? (u32)(q->age / m->life * (float)m->frames) : (u32)q->spin;
        if (f >= m->frames) f = m->frames - 1u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = (a << 24) | (m->kind == AE_SMOKE ? 0xB0A8A0u : m->kind >= AE_RAIN ? 0xC8D4E0u : 0xFFFFFFu);
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(f % m->cols) * cu;
        ((float *)(uv + o))[1] = (float)(f / m->cols) * cv;
    }
    CYU(em + 0x94u) = (u32)e->n;
    return 1.0f;
}
static void ar_emit_tick(int ari, u32 step) {
    u32 on = CYU(0x00620F4Cu);
    if (on < 0x10000u || !step) return;
    for (u32 i = 0; i < g_nare; i++) {
        ArEmit *m = &g_are[i];
        if (m->ar != ari) continue;
        RsCgE *e = m->e;
        if (!e || !e->em || !rs_obj_ok(e->em, e->eid)) {
            u32 t = g_ar_group ? ((u32 (*)(u32, const char *))0x00023800u)(g_ar_group, m->spr) : 0u;
            if (!t) { static int c; if (c++ < 5) printf("[emit] no sprite %s\n", m->spr); continue; }
            if (!e) e = m->e = (RsCgE *)game_alloc(sizeof(RsCgE), 16u);
            if (!e) continue;
            memset(e, 0, sizeof *e);
            typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
            u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_CG_MAX, 0x132u, 0, 0, 0x501Au, (void *)ar_emit_cb, &em);
            if (!pr || !em) continue;
            ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
            ((void (*)(u32, u32, u32))0x00138F10u)(em, on, 0u);
            ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, t);
            CYF(em + 0x28u) = -1000.0f;
            CYU(em + 8u) |= 8u;
            *(u16 *)(em + 0x40u + 0x17Cu) = 1;
            CYF(em + 0x40u + 0x184u) = 1.0f / (float)m->cols; CYF(em + 0x40u + 0x188u) = 1.0f / (float)m->rows;
            e->em = em; e->eid = CYU(em + 4u);
            if (ar_dbg()) printf("[emit] %s at %u spots = %08X\n", m->spr, m->np, em);
        }
        for (u32 k = 0; k < step; k++) {
            for (int j = 0; j < e->n; j++) {
                RsCgP *q = &e->q[j];
                q->age += 1.0f;
                if (q->age >= m->life) { *q = e->q[--e->n]; j--; continue; }
                float u = q->age / m->life;
                for (int c = 0; c < 3; c++) q->p[c] += q->v[c];
                if (m->kind == AE_FIRE) { q->size *= 1.004f; q->alpha = u < 0.15f ? u / 0.15f * 230.0f : (1.0f - u) / 0.85f * 230.0f; }
                else if (m->kind == AE_SMOKE) { q->size *= 1.012f; q->alpha = u < 0.2f ? u / 0.2f * 110.0f : (1.0f - u) / 0.8f * 110.0f; }
                else if (m->kind == AE_EMBER) { q->v[0] += ar_rnd(0.002f); q->v[2] += ar_rnd(0.002f); q->alpha = (1.0f - u) * 255.0f; }
                else if (m->kind == AE_RAIN) { if (q->p[1] < CYF(0x00620F54u)) { *q = e->q[--e->n]; j--; continue; } }
                else if (m->kind == AE_SPLASH) { q->size *= 1.01f; q->alpha = (1.0f - u) * 200.0f; }
                else q->alpha = 140.0f + ar_rnd(60.0f);
            }
            if (m->kind == AE_RAIN || m->kind == AE_SPLASH) {
                /* DA's weather rain (0xFE000: emitters 0x33 / 0x34 falling streaks, 0x35 splashes): drops in a box
                 * (pts[0] = half width, height, half depth) between the camera and the fighters, splashes on the floor */
                u32 co = *(u32 *)0x006217F8u;
                if (co && CYU(co + 4u) != *(u32 *)0x006217FCu) co = 0;
                if (!co || !ar_skel(0) || !ar_skel(1)) continue;
                float c[3], fl = CYF(0x00620F54u);
                for (int a = 0; a < 3; a += 2)
                    c[a] = CYF(co + 0xA0u + 4u * a) + 0.4f * (0.5f * (CYF(ar_skel(0) + 0xA0u + 4u * a) + CYF(ar_skel(1) + 0xA0u + 4u * a)) - CYF(co + 0xA0u + 4u * a));
                m->acc += m->rate;
                while (m->acc >= 1.0f && e->n < RS_CG_MAX) {
                    m->acc -= 1.0f;
                    RsCgP *q = &e->q[e->n++];
                    memset(q, 0, sizeof *q);
                    q->p[0] = c[0] + ar_rnd(m->pts[0][0]); q->p[2] = c[2] + ar_rnd(m->pts[0][2]);
                    q->size = m->size * (0.8f + 0.2f * (ar_rnd(1.0f) + 1.0f));
                    if (m->kind == AE_RAIN) {
                        q->p[1] = fl + m->pts[0][1] * (0.55f + 0.225f * (ar_rnd(1.0f) + 1.0f));
                        q->v[0] = 0.015f; q->v[1] = -0.40f - 0.05f * (ar_rnd(1.0f) + 1.0f);
                        q->alpha = 190.0f + ar_rnd(50.0f);
                    } else {
                        q->p[1] = fl + 0.03f;
                        q->alpha = 200.0f;
                    }
                }
                continue;
            }
            m->acc += m->rate;
            while (m->acc >= 1.0f) {
                m->acc -= 1.0f;
                for (u32 pi = 0; pi < m->np && e->n < RS_CG_MAX; pi++) {
                    float r = m->kind == AE_GLOW ? 0.0f : m->size * 0.15f;
                    float a[3] = { m->pts[pi][0] + ar_rnd(r), m->pts[pi][1] + ar_rnd(r * 0.5f), m->pts[pi][2] + ar_rnd(r) };
                    RsCgP *q = &e->q[e->n++];
                    memset(q, 0, sizeof *q);
                    memcpy(q->p, a, 12);
                    q->size = m->size * (0.75f + 0.25f * (ar_rnd(1.0f) + 1.0f));
                    q->spin = (int)((ar_rnd(1.0f) + 1.0f) * 0.5f * (float)m->frames) % (int)m->frames;
                    float up = m->kind == AE_FIRE ? 0.012f : m->kind == AE_SMOKE ? 0.02f : m->kind == AE_EMBER ? 0.035f : 0.0f;
                    q->v[1] = up * (0.7f + 0.3f * (ar_rnd(1.0f) + 1.0f));
                    q->v[0] = m->kind == AE_GLOW ? 0.0f : ar_rnd(0.004f); q->v[2] = m->kind == AE_GLOW ? 0.0f : ar_rnd(0.004f);
                    if (m->kind == AE_GLOW && e->n > (int)m->np) { e->n--; }
                }
            }
        }
    }
}
static void ar_souls_tick(ArArena *ar, u32 step) {
    RsCgE *v = ar_so_fx(ar, SO_VORTEX), *st = ar_so_fx(ar, SO_STREAM), *tr = ar_so_fx(ar, SO_TRAIL);
    if (!v || !st || !tr) return;
    const float PI = 3.14159265f;
    for (u32 k = 0; k < step; k++) {
        for (int i = 0; i < tr->n; i++) {                 /* trails fade over 15 ticks */
            RsCgP *q = &tr->q[i];
            q->alpha -= 110.0f / 15.0f; q->size *= 0.96f;
            if (q->alpha <= 0.0f) { *q = tr->q[--tr->n]; i--; }
        }
        for (int i = 0; i < v->n; i++) {
            RsCgP *q = &v->q[i];
            q->age += 1.0f; q->v[1] *= 0.999f;
            if (q->age > 150.0f) { *q = v->q[--v->n]; i--; continue; }
            float r = q->v[2] - 2.0f * q->age / 150.0f, a = (float)((int)(q->v[0] * q->age) & 1023) * (2.0f * PI / 1024.0f);
            q->p[0] = ar->soul_c[0] + r * ar_so_cos(a); q->p[2] = ar->soul_c[1] + r * ar_sinf(a); q->p[1] = q->v[1];
            q->alpha = q->age < 15.0f ? q->age * 17.0f : q->age > 135.0f ? (150.0f - q->age) * 17.0f : 255.0f;
        }
        for (int i = 0; i < st->n; i++) {
            RsCgP *q = &st->q[i];
            q->age += 1.0f;
            float f = (q->p[2] + 20.0f) / 120.0f;
            q->p[1] += q->v[1];
            q->p[2] += (1.0f + 7.0f * (1.0f - f * f)) * q->v[2];
            if (q->p[2] < -20.0f) { *q = st->q[--st->n]; i--; continue; }
            f = (q->p[2] + 20.0f) / 120.0f;
            q->p[0] = 20.0f * ar_sinf(PI * (1.0f - f)) * ar_sinf(2.0f * PI * q->age / 1024.0f) - 7.0f * (1.0f - ar_so_sqrt(f > 0.0f ? f : 0.0f));
            q->alpha = q->age < 30.0f ? q->age * 8.5f : 255.0f;
        }
        if (v->n < 100 && ar_rnd(0.5f) + 0.5f < 1.0f / 20.0f) {
            float y = 2.0f + 18.0f * (ar_rnd(0.5f) + 0.5f), at[3] = { 0.0f, y, -2000.0f };
            RsCgP *q = rs_cg_add(v, at, 1.5f);
            if (q) { q->v[0] = 2.0f + 2.0f * (ar_rnd(0.5f) + 0.5f); q->v[1] = y; q->v[2] = 6.0f + 3.0f * (ar_rnd(0.5f) + 0.5f); q->age = 0.0f; q->alpha = 0.0f; }
        }
        if (st->n < 100 && ar_rnd(0.5f) + 0.5f < 1.0f / 30.0f) {
            float at[3] = { ar_rnd(0.05f), 1.0f + ar_rnd(0.5f) + 0.5f, 101.0f - 2.0f * (ar_rnd(0.5f) + 0.5f) };
            RsCgP *q = rs_cg_add(st, at, 1.5f);
            if (q) { q->v[0] = -7.0f; q->v[1] = 0.01f * (ar_rnd(0.5f) + 0.5f); q->v[2] = -0.02f - 0.05f * (ar_rnd(0.5f) + 0.5f); q->age = 0.0f; q->alpha = 0.0f; }
        }
        if (!(CYU(0x0061C3F8u) & 1u))
            for (int w = 0; w < 2; w++) {
                RsCgE *src = w ? st : v;
                for (int i = 0; i < src->n && tr->n < RS_CG_MAX; i++)
                    if (src->q[i].alpha > 40.0f && src->q[i].p[2] > -1000.0f) {
                        RsCgP *q = rs_cg_add(tr, src->q[i].p, 1.2f);
                        if (q) q->alpha = 110.0f * src->q[i].alpha / 255.0f;
                    }
            }
    }
}
static void ar_flare_emit(void) {
    ArArena *ar = ar_cur();
    if (!ar || !ar->nflare || !g_bridge || !g_ar_group || CYU(0x00620F4Cu) < 0x10000u) return;
    const MkdDrawCmd3D *c = 0;          /* the camera: the first 3D draw with a real view matrix */
    for (u32 i = 0; i < g_bridge->cmd3d_count && i < 64u && !c; i++) {
        const float *v = g_bridge->cmds3d[i].view;
        if (!(v[0] == 1.0f && v[5] == 1.0f && v[10] == 1.0f && v[12] == 0.0f && v[13] == 0.0f && v[14] == 0.0f)) c = &g_bridge->cmds3d[i];
    }
    if (!c) return;
    float e[4], q[4];
    for (int j = 0; j < 4; j++) e[j] = ar->sun[0] * c->view[j] + ar->sun[1] * c->view[4 + j] + ar->sun[2] * c->view[8 + j] + c->view[12 + j];
    for (int j = 0; j < 4; j++) q[j] = e[0] * c->proj[j] + e[1] * c->proj[4 + j] + e[2] * c->proj[8 + j] + e[3] * c->proj[12 + j];
    if (q[3] <= 0.001f) return;
    float nx = q[0] / q[3], ny = q[1] / q[3], m = nx < 0 ? -nx : nx, my = ny < 0 ? -ny : ny;
    if (my > m) m = my;
    if (m >= 1.0f) return;
    float W = (float)(g_bridge->width ? g_bridge->width : 640u), H = (float)(g_bridge->height ? g_bridge->height : 480u);
    u32 a = (u32)(((1.0f - m) * 0.75f + 0.25f) * 255.0f);
    for (u32 i = 0; i < ar->nflare; i++) {
        u32 t = ((u32 (*)(u32, const char *))0x00023800u)(g_ar_group, ar->flare_tex[i]);
        u32 ras = t ? CYU(t) : 0u;
        if (!ras) continue;
        float tw = (float)CYU(ras + 0x0Cu) * W / 640.0f, th = (float)CYU(ras + 0x10u) * H / 480.0f;
        float x = W * 0.5f * (1.0f + ar->flare_k[i] * nx) - tw * 0.5f, y = H * 0.5f * (1.0f - ar->flare_k[i] * ny) - th * 0.5f;
        MkdVert2D v[4] = { { x, y, 0, 1, a << 24 | 0xFFFFFFu, 0, 0 }, { x + tw, y, 0, 1, a << 24 | 0xFFFFFFu, 1, 0 },
                           { x + tw, y + th, 0, 1, a << 24 | 0xFFFFFFu, 1, 1 }, { x, y + th, 0, 1, a << 24 | 0xFFFFFFu, 0, 1 } };
        u32 before = g_bridge->cmd_count;
        mkd_host_emit_overlay_quads(t, v, 4u);
        if (g_bridge->cmd_count > before) { g_bridge->cmds[before].src_blend = 5u; g_bridge->cmds[before].dst_blend = 2u; }
    }
}
static u32 ar_rand(void) { static u32 x = 0x2545F491u; x = x * 1103515245u + 12345u; return x >> 8; }
static void ar_actor_anim(ArActor *a) {
    u32 rec = a->anim[ar_rand() % a->nanim];
    if (!a->ctl || CYU(a->ctl + 4u) != a->cid) {
        a->ctl = ((u32 (*)(u32, u32, u32, u32, float, float, u32))0x00040410u)(a->obj, rec, 0u, 0u, 0.0f, a->speed, 0u);
        a->cid = a->ctl ? CYU(a->ctl + 4u) : 0u;
        if (!a->ctl) return;
    }
    ((void (*)(u32, u32, u32))0x000FA7C0u)(a->ctl, rec, 3u);
    a->rec = rec;
    CYF(a->ctl + 0x44u) = a->speed;
    CYF(a->ctl + 0x64u) = 0.0f;                          /* stays where it was put */
}
static void ar_actors_tick(ArArena *ar) {
    static u32 none[2] = { 0, 0 };
    for (u32 i = 0; i < ar->nact; i++) {
        ArActor *a = &ar->act[i];
        if (a->fail > 3u) continue;
        if (!rs_obj_ok(a->obj, a->oid)) {
            a->ctl = 0;
            a->obj = ar_model(a->model);
            if (!a->obj) { if (!a->fail) printf("[arena] actor %s: no model\n", a->model); a->fail++; continue; }
            a->oid = CYU(a->obj + 4u);
            CYU(a->obj + 0x2Cu) = CYU(*(u32 *)0x00620F4Cu + 0x2Cu);      /* lights: as the arena's own model */
            if (!a->nanim) {                                     /* static model */
                CYF(a->obj + 0xA0u) = a->pos[0]; CYF(a->obj + 0xA4u) = a->pos[1]; CYF(a->obj + 0xA8u) = a->pos[2];
                CYU(a->obj + 8u) |= 1u;
                ((void (*)(u32, float, float, float))0x000403B0u)(a->obj, 0.0f, a->yaw, 0.0f);
                if (a->scale != 1.0f) rs_scale(a->obj, a->scale);
                if (getenv("MKD_DBG_ARENA")) printf("[arena] model %s at %.2f %.2f %.2f: object %x\n", a->model, a->pos[0], a->pos[1], a->pos[2], a->obj);
                continue;
            }
            if (!((u32 (*)(u32, u32 *))0x000F9820u)(a->obj, none)) printf("[arena] actor %s has no skeleton\n", a->model);
            ((void (*)(u32))0x00133E50u)(a->obj);                /* mesh objects (atomic ext +8): the skinned draw skips atomics without one */
            CYF(a->obj + 0xA0u) = a->pos[0]; CYF(a->obj + 0xA4u) = a->pos[1]; CYF(a->obj + 0xA8u) = a->pos[2];
            CYU(a->obj + 8u) |= 1u;
            ((void (*)(u32, float, float, float))0x000403B0u)(a->obj, 0.0f, a->yaw, 0.0f);
            if (a->scale != 1.0f) rs_scale(a->obj, a->scale);
            ar_actor_anim(a);
            if (a->ctl) { float nf = CYF(a->ctl + 0x40u); if (nf > 2.0f) CYF(a->ctl + 0x38u) = (float)(ar_rand() % (u32)(nf - 1.0f)); }
            if (getenv("MKD_DBG_ARENA")) printf("[arena] actor %s at %.2f %.2f %.2f: object %x controller %x\n", a->model, a->pos[0], a->pos[1], a->pos[2], a->obj, a->ctl);
            continue;
        }
        CYF(a->obj + 0xA0u) = a->pos[0]; CYF(a->obj + 0xA4u) = a->pos[1]; CYF(a->obj + 0xA8u) = a->pos[2];
        CYU(a->obj + 8u) |= 1u;
        if (!a->nanim) continue;
        if (!a->ctl || CYU(a->ctl + 4u) != a->cid) { ar_actor_anim(a); continue; }
        float nf = CYF(a->ctl + 0x40u);
        { static int d = -1; if (d < 0) { const char *e = getenv("MKD_DBG_ACTOR"); d = e ? (int)dbg_parse_u32(&e) : 0; }
          if (d && i == 0 && g_bridge && g_bridge->frame_seq >= (u32)d) { d = 0;     /* test aid: one actor's bones */
              printf("[actor] %s obj %08X flags %08X ctl %08X rec %08X frame %.2f/%.0f ctlflags %08X bones %u\n", a->model, a->obj, CYU(a->obj + 8u),
                     a->ctl, CYU(a->ctl + 0x2Cu), CYF(a->ctl + 0x38u), nf, CYU(a->ctl + 0x70u), CYU(a->obj + 0x4Cu));
              for (u32 j = 0; j < CYU(a->obj + 0x4Cu) && j < 40u; j++) {
                  u32 b = CYU(CYU(a->obj + 0x48u) + 4u * j);
                  if (b) printf("[actor]  %2u id %08X part %X off %.3f %.3f %.3f q %.3f %.3f %.3f %.3f bind %.3f %.3f %.3f\n", j, CYU(b + 0x48u), CYU(b + 0x4Cu),
                                CYF(b + 0xA0u), CYF(b + 0xA4u), CYF(b + 0xA8u), CYF(b + 0xD0u), CYF(b + 0xD4u), CYF(b + 0xD8u), CYF(b + 0xDCu),
                                CYF(b + 0x100u), CYF(b + 0x104u), CYF(b + 0x108u));
              } } }
        if (CYU(a->ctl + 0x2Cu) != a->rec || CYF(a->ctl + 0x38u) >= nf - 1.5f) ar_actor_anim(a);
    }
}
/* an MKA3 anim record from a file next to the arena .ini (name: no directory); kept in game memory for good,
 * the same file is loaded once */
static u32 ar_load_mka(const char *ini, const char *name) {
    static struct { char path[160]; u32 rec; } cache[48];
    static u32 nc;
    char path[512];
    u32 d = 0, n = 0;
    for (u32 i = 0; ini[i] && i < 400u; i++) if (ini[i] == '/') d = i + 1u;
    memcpy(path, ini, d);
    while (name[n] > ' ' && d + n < sizeof path - 1u) { path[d + n] = name[n]; n++; }
    path[d + n] = 0;
    for (u32 i = 0; i < nc; i++) if (!strcmp(cache[i].path, path)) return cache[i].rec;
    u32 plen = d + n;
    static u8 buf[0x20000];
    int fd = open(path, 0), got = 0, r;
    if (fd >= 0) { while (got < (int)sizeof buf && (r = read(fd, buf + got, sizeof buf - (u32)got)) > 0) got += r; close(fd); }
    if (got < 0x48 || memcmp(buf, "MKA\x03", 4)) { printf("[arena] anim %s: can't read it\n", path); return 0; }
    u8 *m = game_alloc((u32)got, 16u);
    if (!m) return 0;
    memcpy(m, buf, (u32)got);
    if (nc < 48u && plen < sizeof cache[0].path) { memcpy(cache[nc].path, path, plen + 1u); cache[nc++].rec = (u32)m; }
    return (u32)m;
}
/* frame of an anim on any controller (ar_pose_rec drives the Subway victim's) */
static void ar_pose_ctl(u32 c, u32 rec, float frame) {
    if (!c || !rec) return;
    if (CYU(c + 0x2Cu) != rec) ((void (*)(u32, u32, u32))0x000FA7C0u)(c, rec, 3u);
    float n = CYF(c + 0x40u);
    if (frame > n - 1.0f) frame = n - 1.0f;
    CYF(c + 0x38u) = frame < 0.0f ? 0.0f : frame;
    CYF(c + 0x44u) = CYF(c + 0x48u) = 0.0f; CYF(c + 0x64u) = 0.0f;
    CYF(c + 0xB4u) = 1.0f; CYF(c + 0xB8u) = 0.0f;
}
static void ar_trap_anims(ArArena *ar, const char *ini, const char *s) {
    const char *q = s;
    ar->trap_origin = 0.0f;
    ar_num(&q, &ar->trap_origin);                       /* |z| of the anims' origin (MKA's locator) */
    for (u32 a = 0; a < 2u; ) {
        while (*q == ' ' || *q == '\t') q++;
        if (!*q) break;
        char path[512];
        u32 d = 0, n = 0;
        for (u32 i = 0; ini[i] && i < 400u; i++) if (ini[i] == '/') d = i + 1u;
        memcpy(path, ini, d);
        while (q[n] > ' ' && d + n < sizeof path - 1u) { path[d + n] = q[n]; n++; }
        path[d + n] = 0;
        q += n;
        static u8 buf[0x20000];
        int fd = open(path, 0), got = 0, r;
        if (fd >= 0) { while (got < (int)sizeof buf && (r = read(fd, buf + got, sizeof buf - (u32)got)) > 0) got += r; close(fd); }
        if (got < 0x48 || memcmp(buf, "MKA\x03", 4)) { printf("[arena] trap anim %s: can't read it\n", path); continue; }
        u8 *m = game_alloc((u32)got, 16u);
        if (!m) break;
        memcpy(m, buf, (u32)got);
        u32 rec = (u32)m, nk;
        const u16 *k = ar_root_keys(rec, &nk);
        if (!k || nk < 40u) { printf("[arena] trap anim %s: no root track\n", path); continue; }
        /* events: the wall (root furthest back in the first 40 frames), landing (first frame low on the track bed),
         * the train's hit (late frame where the root starts sliding along the track) */
        u32 wf = 0, lf = 0, hf = nk - 2u;
        for (u32 i = 1; i < 40u; i++) if ((short)k[4u * i + 3u] < (short)k[4u * wf + 3u]) wf = i;
        for (u32 i = wf; i < nk; i++) if ((short)k[4u * i + 2u] < -900) { lf = i; break; }
        for (u32 i = nk / 2u; i < nk; i++) { int dx = (short)k[4u * i + 1u] - (short)k[4u * i - 3u]; if (dx > 80 || dx < -80) { hf = i - 1u; break; } }
        ar->trap_anim[a] = rec; ar->trap_wallf[a] = wf; ar->trap_land[a] = lf; ar->trap_hit[a] = hf;
        printf("[arena] trap anim %u: %s, %u frames, wall %u, lands %u, train %u\n", a, path, nk - 1u, wf, lf, hf);
        a++;
    }
}
/* "intro = subway_intro.cam NIS_TRAIN NIS_TRAINDOOR_L NIS_TRAINDOOR_R": a camera shot baked by tools/mka/mka_nis.py from
 * MK: Armageddon's NIS (SUBWAY_INTRO_NSB): per frame camera xyz, look xyz, train xyz + yaw (deg), two doors xyz, roll, zoom.
 * Played once when the arena is loaded, with the three models moved along. */
static void ar_intro_line(ArArena *ar, const char *ini, const char *s) {
    char path[512], nm[4][64];
    u32 d = 0, k = 0;
    for (u32 i = 0; ini[i] && i < 400u; i++) if (ini[i] == '/') d = i + 1u;
    while (*s && k < 4u) {
        while (*s == ' ' || *s == '\t') s++;
        u32 n = 0;
        while (s[n] > ' ' && n < 63u) { nm[k][n] = s[n]; n++; }
        nm[k][n] = 0; s += n;
        if (n) k++;
    }
    if (k < 1u) return;
    memcpy(path, ini, d); { u32 n = 0; while (nm[0][n] && d + n < sizeof path - 1u) { path[d + n] = nm[0][n]; n++; } path[d + n] = 0; }
    static u8 buf[0x10000];
    int fd = open(path, 0), got = 0, r;
    if (fd >= 0) { while (got < (int)sizeof buf && (r = read(fd, buf + got, sizeof buf - (u32)got)) > 0) got += r; close(fd); }
    if (got < 16 || memcmp(buf, "MKDCAM01", 8) || *(u32 *)(buf + 12) != 18u || 16u + *(u32 *)(buf + 8) * 72u > (u32)got) {
        printf("[arena] intro %s: can't read it\n", path); return;
    }
    u8 *m = game_alloc((u32)got, 16u);
    if (!m) return;
    memcpy(m, buf, (u32)got);
    ar->intro = (u32)m + 16u; ar->intro_n = *(u32 *)(buf + 8);
    for (u32 i = 0; i < 3u; i++) { ar->intro_m[i][0] = 0; if (i + 1u < k) { u32 n = 0; while (nm[i + 1][n] && n < 23u) { ar->intro_m[i][n] = nm[i + 1][n]; n++; } ar->intro_m[i][n] = 0; } }
    printf("[arena] intro %s: %u frames\n", path, ar->intro_n);
}
#define AR_INTRO_WAIT 24u
static struct { u32 seen, on, saved, m[3], mid[3], vis, held; float t; } g_in;
/* "intro_sound = <bank> <event>...": sounds started with the intro */
/* intro_script: the arena script's own intro functions (Armageddon's engine calls intro_cam_begin / intro_cam_end
 * by name; Prison's binds its doors and the two Sektor figures to the NIS prison_into and plays it). Begin once per
 * arena load when both fighters exist and the arena has been drawn a while; end once no cut-scene is playing. */
static int mn_any_playing(void);
static struct { u32 seen, st, vis, held, t; } g_is;
static void ar_intro_script_tick(ArArena *ar, u32 obj, u32 step) {
    if (!ar->is_begin) return;
    if (g_is.seen != obj) {
        if (!rs_fighter(0) || !rs_fighter(1) || !ar_skel(0) || !ar_skel(1)) return;
        memset(&g_is, 0, sizeof g_is); g_is.seen = obj; g_is.st = 1u;
        if (ar_dbg()) printf("[intro] arena load seen, script intro %u / %u\n", ar->is_begin, ar->is_end);
    }
    if (g_is.st == 1u) {
        if (g_bridge && g_bridge->cmd3d_count > 20u) g_is.vis += step;
        g_is.held += step;
        if (g_is.vis <= 24u && g_is.held <= 120u) return;
        ((void (*)(u32, u32))0x000341E0u)(0xC012u, ar->is_begin);
        g_is.st = 2u;
        if (ar_dbg()) printf("[intro] arena script function %u started\n", ar->is_begin);
    } else if (g_is.st == 2u) {
        g_is.t += step;
        if (g_is.t < 4u || (mn_any_playing() && g_is.t < 900u)) return;
        if (ar->is_end) ((void (*)(u32, u32))0x000341E0u)(0xC012u, ar->is_end);
        g_is.st = 3u;
        if (ar_dbg()) printf("[intro] arena script function %u started (after %u ticks)\n", ar->is_end, g_is.t);
    }
}
static void ar_intro_tick(ArArena *ar, u32 obj, u32 step) {
    if (!ar->intro) return;
    if (g_in.seen != obj) {                             /* a new arena load: wait for both fighters, then play it */
        if (!rs_fighter(0) || !rs_fighter(1) || !ar_skel(0) || !ar_skel(1)) return;
        g_in.seen = obj; g_in.on = 1u; g_in.t = 0.0f; g_in.vis = 0; g_in.held = 0;
        u32 cp = *(u32 *)0x0046B8A8u;
        g_in.saved = cp ? CYU(cp + 0x30u) : 0u;
        for (u32 i = 0; i < 3u; i++) {
            g_in.m[i] = ar->intro_m[i][0] ? ar_model(ar->intro_m[i]) : 0u;
            g_in.mid[i] = g_in.m[i] ? CYU(g_in.m[i] + 4u) : 0u;
        }
        ar_camera(0, 0, 0, 0, 0, 1);
        for (u32 i = 0; i < 2u; i++) if (ar->intro_bank[0] && ar->intro_snd[i] >= 0) host_play_bank(ar->intro_bank, (u32)ar->intro_snd[i], 1.0f);
        if (ar_dbg()) printf("[intro] start (%u frames, camera process fn %08X)\n", ar->intro_n, g_in.saved);
    }
    if (!g_in.on) return;
    if (!rs_fighter(0) || !rs_fighter(1)) { g_in.on = 0; return; }
    /* hold the first frame until the arena has been drawn for a while (loading screen, then the game's fade-in) */
    if (g_bridge && g_bridge->cmd3d_count > 20u) g_in.vis += step;
    g_in.held += step;          /* the first shot may see few parts (Evil Tower's starts below the tower): 2 s at most */
    if (g_in.vis > AR_INTRO_WAIT || g_in.held > 120u) g_in.t += (float)step;
    u32 f = (u32)g_in.t;
    if (ar_dbg() > 1 && g_bridge) printf("[intro] frame %u 3d %u vis %u t %.0f\n", g_bridge->frame_seq, g_bridge->cmd3d_count, g_in.vis, g_in.t);
    int end = f >= ar->intro_n;
    if (end) f = ar->intro_n - 1u;
    const float *r = (const float *)(ar->intro + f * 72u);
    {   /* the game starts its own camera after loading (round intro): take the camera back, give that one back at the end */
        u32 cp = *(u32 *)0x0046B8A8u, fn = cp ? CYU(cp + 0x30u) : 0u;
        if (cp && fn != 0x00053D20u) {
            if (ar_dbg()) printf("[intro] camera fn %08X -> ours\n", fn);
            g_in.saved = fn;
            ((void (*)(u32, u32))0x0004EC90u)(0x00053D20u, 1u);
        }
    }
    CYF(0x00621708u) = r[0]; CYF(0x0062170Cu) = r[1]; CYF(0x00621710u) = r[2];
    CYF(0x00621714u) = r[3]; CYF(0x00621718u) = r[4]; CYF(0x0062171Cu) = r[5];
    CYF(0x00621724u) = CYF(0x00621728u) = 1.0f;
    CYU(0x00621700u) = 4u; CYU(0x00621704u) = 4u;
    for (u32 i = 0; i < 3u; i++) {
        u32 o = g_in.m[i];
        if (!o || !rs_obj_ok(o, g_in.mid[i])) continue;
        const float *q = i == 0u ? r + 6 : r + 10 + 3u * (i - 1u);
        CYF(o + 0xA0u) = q[0]; CYF(o + 0xA4u) = q[1]; CYF(o + 0xA8u) = q[2];
        CYU(o + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(o, 0.0f, r[9] * 0.01745329f, 0.0f);
    }
    if (end) {                                          /* back to the game's own camera; the NIS train leaves */
        g_in.on = 0;
        for (u32 i = 0; i < 3u; i++) if (g_in.m[i] && rs_obj_ok(g_in.m[i], g_in.mid[i])) ((void (*)(u32))0x00132980u)(g_in.m[i]);
        if (g_in.saved) ((void (*)(u32, u32))0x0004EC90u)(g_in.saved, 1u);
        if (ar_dbg()) printf("[intro] end\n");
    }
}
static void ar_add(const char *path, u32 line) {
    static char buf[16384];
    char name[64] = "", pack[64] = "", module[64] = "", file[64] = "", music[32] = "", mission[8] = "";
    g_ar_nx = 0;
    int fd = open(path, 0), got = fd < 0 ? -1 : read(fd, buf, sizeof buf - 1);
    if (fd >= 0) close(fd);
    if (got <= 0) { printf("[arena] can't read %s\n", path); return; }
    got = strip_cr(buf, got);
    buf[got] = 0;
    if (g_ar_n < AR_MAX) { g_ar[g_ar_n].nparts = g_ar[g_ar_n].ndrift = g_ar[g_ar_n].trap_id = 0; g_ar[g_ar_n].nplace = g_ar[g_ar_n].place_obj = 0; g_ar[g_ar_n].trap_anim[0] = g_ar[g_ar_n].trap_anim[1] = 0; g_ar[g_ar_n].nbank = 0; g_ar[g_ar_n].nact = 0; g_ar[g_ar_n].nmorph = 0; g_ar[g_ar_n].nflare = 0; g_ar[g_ar_n].nslosh = 0; g_ar[g_ar_n].souls = 0; g_ar[g_ar_n].trap_bank[0] = 0; g_ar[g_ar_n].trap_tr_set = 0; g_ar[g_ar_n].ntv = 0; g_ar[g_ar_n].trap_head = 0; g_ar[g_ar_n].intro = 0; g_ar[g_ar_n].intro_bank[0] = 0; }
    for (char *p = buf; *p; ) {
        char *e = p;
        while (*e && *e != '\n') e++;
        int more = *e != 0;
        *e = 0;
        while (*p == ' ' || *p == '\t') p++;
        char pl[1024];
        if (g_ar_n < AR_MAX && ar_key(p, "part", pl, sizeof pl)) ar_part_line(&g_ar[g_ar_n], pl);
        if (g_ar_n < AR_MAX && ar_key(p, "drift", pl, sizeof pl)) ar_drift_line(&g_ar[g_ar_n], pl);
        if (g_ar_n < AR_MAX && ar_key(p, "place", pl, sizeof pl)) ar_place_line(&g_ar[g_ar_n], pl);
        if (g_ar_n < AR_MAX && ar_key(p, "trap", pl, sizeof pl)) ar_trap_line(&g_ar[g_ar_n], pl);
        if (g_ar_n < AR_MAX && ar_key(p, "trap_anim", pl, sizeof pl)) ar_trap_anims(&g_ar[g_ar_n], path, pl);
        if (g_ar_n < AR_MAX && ar_key(p, "intro", pl, sizeof pl)) ar_intro_line(&g_ar[g_ar_n], path, pl);
        if (g_ar_n < AR_MAX && ar_key(p, "nis", pl, sizeof pl)) mn_line(g_ar_n, path, pl);
        if (g_ar_n < AR_MAX && ar_key(p, "arena_anim", pl, sizeof pl)) {
            const char *q = pl; float v = 0;
            if (ar_num(&q, &v) && v >= 0 && v < 33) { while (*q == ' ' || *q == '\t') q++; g_ar[g_ar_n].bgnd[(u32)v] = ar_load_mka(path, q); }
        }
        if (g_ar_n < AR_MAX && ar_key(p, "drop_floors", pl, sizeof pl)) {
            const char *q = pl; float v; ArArena *a = &g_ar[g_ar_n];
            while (a->ndfl < 6u && ar_num(&q, &v)) a->dfl[a->ndfl++] = v;
        }
        if (g_ar_n < AR_MAX && ar_key(p, "emit", pl, sizeof pl)) ar_emit_line((int)g_ar_n, pl);
        if (g_ar_n < AR_MAX && ar_key(p, "trap_head", pl, sizeof pl)) g_ar[g_ar_n].trap_head = pl[0] == '1';
        if (g_ar_n < AR_MAX && ar_key(p, "fatality_hide", pl, sizeof pl)) { const char *q = pl; ar_num(&q, &g_ar[g_ar_n].fat_hide); }
        if (g_ar_n < AR_MAX && ar_key(p, "intro_script", pl, sizeof pl)) {
            const char *q = pl; float b = 0, e = 0;
            if (ar_num(&q, &b)) { ar_num(&q, &e); g_ar[g_ar_n].is_begin = (u32)b; g_ar[g_ar_n].is_end = (u32)e; }
        }
        if (g_ar_n < AR_MAX && ar_key(p, "intro_sound", pl, sizeof pl)) {
            ArArena *a = &g_ar[g_ar_n]; const char *q = pl; u32 n = 0;
            while (*q == ' ') q++;
            while (*q > ' ' && n < 23u) a->intro_bank[n++] = *q++;
            a->intro_bank[n] = 0;
            for (u32 i = 0; i < 2u; i++) { float v = -1.0f; a->intro_snd[i] = ar_num(&q, &v) ? (int)v : -1; }
        }
        if (g_ar_n < AR_MAX && ar_key(p, "no_depth_write", pl, sizeof pl)) ar_nozw_line(&g_ar[g_ar_n], pl, 0);
        /* "decal = SB_gate_shadow ...": layers lying exactly on another surface (Subway floor shadows / stripes):
         * no depth writes, pulled towards the camera and drawn after the rest of the scene (src_blend 0x800) */
        if (g_ar_n < AR_MAX && ar_key(p, "decal", pl, sizeof pl)) ar_nozw_line(&g_ar[g_ar_n], pl, 1);
        if (g_ar_n < AR_MAX && ar_key(p, "trap_sound", pl, sizeof pl)) ar_trap_sound_line(&g_ar[g_ar_n], pl);
        /* "trap_voice = 7:38 69:103 236:104 293:stop": the victim's voice at frames of the trap_anim take (Armageddon's
         * subway_level_fatality: plyr_snd_req 31 / 70 / 71 in its own numbering, then a stop when the train hits).
         * Indices are ours (voice_map: 103 / 104 are Armageddon-only clips, so only Armageddon fighters have them). */
        if (g_ar_n < AR_MAX && ar_key(p, "trap_voice", pl, sizeof pl)) {
            ArArena *a = &g_ar[g_ar_n]; const char *q = pl;
            a->ntv = 0;
            while (*q && a->ntv < 6u) {
                while (*q == ' ' || *q == '\t' || *q == ',') q++;
                if (!*q) break;
                int fr = 0, ix = 0;
                while (*q >= '0' && *q <= '9') fr = fr * 10 + (*q++ - '0');
                if (*q == ':') q++;
                if (*q == 's') ix = -1; else while (*q >= '0' && *q <= '9') ix = ix * 10 + (*q++ - '0');
                while (*q && *q != ' ' && *q != '\t' && *q != ',') q++;
                a->tv_frame[a->ntv] = fr; a->tv_idx[a->ntv++] = ix;
            }
        }
        /* "trap_train = 12.03 2.84 11.82 -1.245 1": the train model: |z| of its body's middle, height of its origin
         * above the track floor, origin -> leading end, body middle along the model's z (unturned), 1 = the leading
         * end is the model's -x end (it is turned half round to drive towards +x). Subway: Armageddon's own pass-by
         * placement (call_passby_train: z +-10.78, y 1.34, turned 3.142 on the +z side, headlights at -x). */
        if (g_ar_n < AR_MAX && ar_key(p, "trap_train", pl, sizeof pl)) {
            const char *q = pl; ArArena *a = &g_ar[g_ar_n];
            int k = 0;
            while (k < 5 && ar_num(&q, &a->trap_tr[k])) k++;
            a->trap_tr_set = k == 5;
        }
        if (g_ar_n < AR_MAX && ar_key(p, "bank", pl, sizeof pl)) ar_bank_line(&g_ar[g_ar_n], pl);
        { static char al[512]; if (g_ar_n < AR_MAX && ar_key(p, "actor", al, sizeof al)) ar_actor_line(&g_ar[g_ar_n], path, al); }
        { static char ml[256]; if (g_ar_n < AR_MAX && ar_key(p, "model", ml, sizeof ml)) ar_model_line(&g_ar[g_ar_n], path, ml); }
        if (g_ar_n < AR_MAX && ar_key(p, "morph", pl, sizeof pl)) ar_morph_line(&g_ar[g_ar_n], path, pl);
        { static char fl[512]; if (g_ar_n < AR_MAX && ar_key(p, "flare", fl, sizeof fl)) ar_flare_line(&g_ar[g_ar_n], fl); }
        { static char sl[128]; if (g_ar_n < AR_MAX && ar_key(p, "slosh", sl, sizeof sl)) ar_slosh_line(&g_ar[g_ar_n], sl); }
        { static char so[128]; if (g_ar_n < AR_MAX && ar_key(p, "souls", so, sizeof so)) ar_souls_line(&g_ar[g_ar_n], so); }
        if (g_ar_n < AR_MAX) az_line(g_ar_n, p, path);
        if (g_ar_n < AR_MAX) am_line(g_ar_n, p);                  /* arenamove.inc.c: motion / pickup lines */
        /* "section = warhammer.mko 3": one more section of the file = pack (after the model and the module, or after the
         * stock pack's sections with pack =), in file order; types 1 .sec, 2 anims .sec, 3 .mko (Deception's own
         * arena weapons: the weapon style's module, label and anims, see arenamove.inc.c) */
        { static char xl[96]; if (ar_key(p, "section", xl, sizeof xl) && g_ar_nx < 8u) {
            u32 k = 0; const char *q = xl;
            while (*q == ' ' || *q == '\t') q++;
            while (*q > ' ' && k < 39u) g_ar_xsec[g_ar_nx][k++] = *q++;
            g_ar_xsec[g_ar_nx][k] = 0;
            float t = 0.0f;
            if (k && ar_num(&q, &t) && t >= 1.0f && t <= 3.0f) g_ar_xtype[g_ar_nx++] = (u32)t;
        } }
        (void)(ar_key(p, "name", name, sizeof name) || ar_key(p, "pack", pack, sizeof pack) ||
               ar_key(p, "module", module, sizeof module) || ar_key(p, "file", file, sizeof file) || ar_key(p, "music", music, sizeof music) ||
               ar_key(p, "mission", mission, sizeof mission));
        p = e + more;
    }
    u32 pk = file[0] ? ar_own_pack(path, file, pack[0] ? ar_find_pack(pack) : 0) : pack[0] ? ar_find_pack(pack) : 0;
    if (!name[0] || !pk || !ar_pack_has(pk, module)) {
        printf("[arena] %s: %s\n", path, !name[0] ? "no name =" : !pk ? "the game has no such pack" : "no such module in that pack");
        return;
    }
    if (g_ar_n >= AR_MAX) { printf("[arena] %s: too many arenas\n", path); return; }
    for (u32 i = 0; name[i]; i++) if (name[i] >= 'a' && name[i] <= 'z') name[i] -= 32;
    ArArena *ar = &g_ar[g_ar_n];
    u32 id = AR_BASE + g_ar_n, *st = &g_ar_stage[id * 4u], *li = &g_ar_list[(AR_STOCK + g_ar_n) * 4u];
    ar->own = file[0] && !pack[0];           /* a copy of a stock arena draws like the stock one */
    if (music[0]) {
        for (u32 i = 0; i < sizeof ar_music / sizeof ar_music[0]; i++) if (rs_streq_ci(ar_music[i].name, music)) ar->music = ar_music[i].f;
        if (!ar->music) printf("[arena] %s: unknown music \"%s\"\n", path, music);
    }
    { const char *q = mission; float v = 0; ar->mission = ar_num(&q, &v) ? (u32)v : 0u; }
    ar_image(ar, line);
    st[0] = pk; st[1] = (u32)rs_strdup_game(module); st[2] = 0; st[3] = 1;
    li[0] = id; li[1] = (u32)rs_strdup_game(name); li[2] = (u32)"BGS_BEETLE"; li[3] = 0;
    for (const char *q = path; *q; q++) if (!strncmp(q, "arena_dojo/", 11)) g_ar_dojo = id;
    g_ar_n++; g_ar_end++;
    printf("[arena] stage %u = %s (%s, %s)%s\n", id, name, file[0] ? file : pack, module, ar->data ? "" : ", no picture");
}

static u32 ar_drop_floors(float *f) {
    ArArena *c = ar_cur();
    if (!c) return 0;
    for (u32 i = 0; i < c->ndfl; i++) f[i] = c->dfl[i];
    return c->ndfl;
}
/* fill the arena anim table 0x6221E0 from the arena's arena_anim lines (the stage loader only fills it when the
   arena data record names its anims section at load time, which a mod arena's record doesn't): count filled */
static u32 ar_bgnd_fill(u32 id) {
    ArArena *a = id >= AR_BASE && id < g_ar_end ? &g_ar[id - AR_BASE] : 0;
    u32 n = 0;
    if (!a) return 0;
    for (u32 i = 0; i < 33u; i++) if (a->bgnd[i]) { *(u32 *)(0x006221E0u + 4u * i) = a->bgnd[i]; n++; }
    return n;
}
static u32 ar_stage_pack(u32 id) { return id < AR_BASE + AR_MAX ? g_ar_stage[id * 4u] : 0u; }

static int ar_byte(u32 at, u8 was, u8 now) {
    if (*(u8 *)at != was) { printf("[arena] code at %08X is not what was expected\n", at); return 0; }
    *(u8 *)at = now;
    return 1;
}
static void ar_dword(u32 at, u32 was, u32 now) {
    if (*(u32 *)at != was) { printf("[arena] code at %08X is not what was expected\n", at); return; }
    *(u32 *)at = now;
}
static void apply_gc_natives(void);   /* roster.inc.c: host natives (native 52 ops) */
static void ma_grow_slots(void);
static void apply_arenas(void) {
    const char *e = getenv("MKD_MOD_ARENAS");
    if (!e || !*e) return;
    memcpy(g_ar_stage, (void *)0x003E4B00u, 35u * 16u);
    memcpy(g_ar_list, (void *)0x003F9000u, AR_STOCK * 16u);
    char path[512];
    for (u32 line = 0; *e; line++) {
        u32 n = 0;
        while (e[n] && e[n] != '\n') n++;
        if (n && n < sizeof path) { memcpy(path, e, n); path[n] = 0; ar_add(path, line); }
        e += n;
        if (*e == '\n') e++;
    }
    static const u8 prolog[6] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x24 };
    if (!g_ar_n) return;
    if (memcmp((void *)0x000406F0u, prolog, 6)) { printf("[arena] unlock check changed, no extra arenas\n"); return; }
    u32 t = (u32)g_ar_stage, l = (u32)g_ar_list;
    ar_dword(0x0002560Bu, 0x003E4B00u, t); ar_dword(0x00025620u, 0x003E4B04u, t + 4u);
    ar_dword(0x00025195u, 0x003E4B0Cu, t + 12u); ar_dword(0x000251CFu, 0x003E4B0Cu, t + 12u);
    ar_dword(0x0017C018u, 0x003F9000u, l); ar_dword(0x0017C195u, 0x003F9000u, l); ar_dword(0x0017CE15u, 0x003F9000u, l);
    ar_dword(0x0017B9CBu, 0x003F9004u, l + 4u);
    static const u32 cnt[4] = { 0x0017BF51u, 0x0017C01Fu, 0x0017C19Cu, 0x0017CE1Cu };
    for (u32 i = 0; i < 4u; i++) ar_dword(cnt[i], AR_STOCK, AR_STOCK + g_ar_n);
    /* "id < 0x23" tests become "id != 0x23" */
    ar_byte(0x000834D3u, 0x7D, 0x74); ar_byte(0x00083503u, 0x7C, 0x75); ar_byte(0x00083532u, 0x7C, 0x75);
    ar_byte(0x001B862Bu, 0x7C, 0x75); ar_byte(0x001B875Bu, 0x7C, 0x75); ar_byte(0x001B87FBu, 0x7C, 0x75);
    ar_byte(0x000F532Cu, 0x23, 0x17);                     /* table 0x3EE270 only has 22 stages + the ladder */
    patch_jmp(0x0017BE00u, (void *)ar_pictures);
    patch_jmp(0x000406F0u, (void *)ar_locked_stub);
    rs_patch_call(0x00025122u, (void *)ar_load_module);
    rs_patch_call(0x000254E2u, (void *)ar_loaded);
    rs_patch_call(0x000250DDu, (void *)ar_startup);
    apply_gc_natives();
    ma_grow_slots();
}
