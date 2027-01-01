static void ar_tick(void);
/* Roster extension: brand-new fighter ids from mods (#included by recomp_host.c after modpatch.inc.c).
 *
 * mkd_pc exports MKD_MOD_ROSTER = newline-separated roster.ini paths (one per mod that has one).
 * roster.ini (see MODDING_REFERENCE.md):
 *
 *   [fighter]
 *   name = REPTILE                 ; shown on the select screen / health bar (max 31 chars)
 *   base = 40                      ; existing fighter whose moves, anims, weapon and sounds are used
 *   file = art/mkda_reptile.ssf    ; the new fighter's pack, relative to <mod>/files/
 *   extra = hunggar.mko 3, style_hung_gar.sec 1, hunggar_anims.sec 2
 *                                  ; names/types of pack files after the base fighter's ones
 *                                  ; (type 1 .sec, 2 anims .sec, 3 .mko), in file order
 *   special = a 17 forward forward  ; special move: attack button (x, y, a, b = handler 1-4),
 *                                  ; function # (1-based) in the fighter's main .mko, then the
 *                                  ; joystick inputs in the order they are pressed (forward/back/
 *                                  ; up/down, or f/b/u/d); optional window=<frames> (default 25)
 *   reaction = 0xd1 8 0 0 0x01      ; hit-reaction row <row>: run function # 8 of the ATTACKER's main .mko
 *                                  ; on the victim; then height, class, flags (only rows Deception emptied)
 *   fatality = y 1 forward back forward down
 *                                  ; fatality 1 or 2 (entry of the fighter's *_fat_data_tbl, run by
 *                                  ; the game's own 0x147C10 / 0x147CB0 during FINISH HIM)
 *
 * How fighters are wired in the XBE (CLAUDE.md B9):
 *   master table 0x003F89E0, 41 x 16 bytes: name, pack (main), pack (alt costume), mko name.
 *   pack descriptor: u32 first-record ptr, 0, 0, then 12-byte entries {record ptr, file offset,
 *   size}, zero-terminated. A record is {name ptr, pack ptr, type}; the first record (type 4) names
 *   the .ssf file itself. Files are looked up by name inside the current pack only, so the new
 *   pack keeps the base fighter's internal file names and only its first record changes.
 * The host builds a bigger master table in the game arena, repoints the 14 code references and
 * widens the two "id < 41" checks in the move-script loaders. Id 41 is the game's "no fighter /
 * pick random" marker (0x2429D writes it at boot), so it stays invalid and new ids are 42, 43, ...
 * FUN_0017c900 ("is this a valid fighter id") is replaced by rs_valid_id().
 */

#define RS_ORIG_N   41u
#define RS_MAX_NEW  128u          /* ids 42..169 (Dec 31: 38 more Armageddon fighters); the unlock masks end at 63: rs_locked */
#define RS_IDS      176u          /* size of the per-fighter arrays */
#define RS_NONE     41u           /* the game's own "no fighter / pick random" marker */
#define RS_TABLE    0x003F89E0u
#define RS_MAX_SPECIAL 16u

static u32 g_rs_count = RS_ORIG_N;        /* fighters in the (possibly extended) table */
static u32 g_rs_table = RS_TABLE;
static char g_rs_names[RS_MAX_NEW][32];
static u32 g_rs_new;                      /* number of fighters added */
u32 g_rs_freezer ASM_NAME(g_rs_freezer) = 38u;        /* MKDA's Sub-Zero: his victims freeze in Sub-Zero's pose */
static char g_rs_portrait[RS_IDS][40];
static u32  g_rs_order[RS_IDS], g_rs_norder;      /* fighter ids the mods define ([fighter] sections), in load order */
static void rs_order_add(u32 id) {
    for (u32 i = 0; i < g_rs_norder; i++) if (g_rs_order[i] == id) return;
    if (g_rs_norder < RS_IDS) g_rs_order[g_rs_norder++] = id;
}         /* select-screen HEAD_ texture per fighter id ("" = silhouette) */
static char g_rs_body[RS_IDS][40];             /* select-screen BODY_ preview art per fighter id ("" = template's) */
static char g_rs_styles[RS_IDS][3][24];        /* fighting-style names in the select screen's info box */
static char g_rs_abody[RS_IDS][40];            /* alternate-costume preview art per fighter id: section name without .sec */
/* roster.ini anim_swap = <id> <id>: this fighter plays its own animation instead of a shared one (its own
 * hit reactions); looked up in shim_anim_by_id for the current fighter */
#define RS_ASWAP_MAX 512
static struct { u16 fid, from, to; } g_rs_aswap[RS_ASWAP_MAX];
static u32 g_rs_naswap;
static u16 g_rs_aswap_pend[64][2];
static u32 g_rs_aswap_npend;
static int  g_rs_win[RS_IDS];                  /* "<name> wins" call: mod sound index (mods/x/audio/da_wins/<n>) + 1, 0 = the pack's own */
static int  g_rs_voice[RS_IDS];                /* select-screen name: mod sound index (mods/x/audio/da_names/<n>) + 1, 0 = none */
static u16  g_rs_vbase2[RS_IDS];               /* sidekick fighters: voice set of the second character (roster partner_voice_base) */
static u8   g_rs_pstyle[RS_IDS];               /* sidekick fighters: style slots (bit k = slot k) of the second character */
static u8   g_rs_pair[RS_IDS];                 /* roster `sidekick = 1`: two characters in one fighter (docs/TAG_FIGHTERS.md);
                                                * 2 = its fatality table has 6 records (records 4-6 = the second character's) */
/* the second character is the active one: fighter +0x708 = sidekick exists, +0x704 = which is out */
static int rs_partner_active(u32 fighter) {
    if (!fighter) return 0;
    u32 id = *(volatile u32 *)(fighter + 0x1ACu);
    return id < 176u && g_rs_pair[id] && *(volatile u32 *)(fighter + 0x704u);
}
static u16  g_rs_vbase[RS_IDS];                /* fighter voice set: mod sound id of voice index 0 (roster voice_base), 0 = game's */

/* [sounds] number parsing: decimal / 0x hex integer, simple float */
static const char *rs_numx(const char *c, u32 *out) {
    u32 x = 0;
    while (*c == ' ' || *c == '\t') c++;
    if (c[0] == '0' && (c[1] == 'x' || c[1] == 'X')) {
        c += 2;
        for (;; c++) {
            u32 d = (*c >= '0' && *c <= '9') ? (u32)(*c - '0') : (*c >= 'a' && *c <= 'f') ? (u32)(*c - 'a' + 10)
                  : (*c >= 'A' && *c <= 'F') ? (u32)(*c - 'A' + 10) : 99u;
            if (d > 15u) break;
            x = x * 16u + d;
        }
    } else while (*c >= '0' && *c <= '9') x = x * 10u + (u32)(*c++ - '0');
    *out = x;
    return c;
}
static const char *rs_flt(const char *c, float *out) {
    while (*c == ' ' || *c == '\t') c++;
    float x = 0.0f, sc = 1.0f, sg = 1.0f;
    if (*c == '-') { sg = -1.0f; c++; }
    while (*c >= '0' && *c <= '9') x = x * 10.0f + (float)(*c++ - '0');
    if (*c == '.') { c++; while (*c >= '0' && *c <= '9') { sc *= 0.1f; x += sc * (float)(*c++ - '0'); } }
    *out = sg * x;
    return c;
}

/* [sounds]  0x7200 = <bank> <event> <gain> <category>   (kept sorted by id for rs_snd_find) */
static void rs_add_sound(const char *s) {
    u32 id = 0, ev = 0, cat = 0;
    float gain = 1.0f;
    const char *c = rs_numx(s, &id);
    while (*c && *c != '=') c++;
    if (*c != '=' || id < 0x2000u || (id >= 0x7000u && id < 0x7200u) || id >= 0x10000u || g_rs_snd_n >= RS_SND_MAX) return;
    c++;
    while (*c == ' ' || *c == '\t') c++;
    char bank[24];
    u32 n = 0;
    while (*c && *c != ' ' && *c != '\t' && n + 1 < sizeof(bank)) bank[n++] = *c++;
    bank[n] = 0;
    c = rs_numx(c, &ev);
    c = rs_flt(c, &gain);
    rs_numx(c, &cat);
    if (!n) return;
    u32 i = g_rs_snd_n;
    for (u32 k = 0; k < g_rs_snd_n; k++)
        if (g_rs_snd[k].id == id) { i = k; break; }       /* later mod line replaces */
    if (i == g_rs_snd_n) {
        while (i > 0 && g_rs_snd[i - 1].id > id) { g_rs_snd[i] = g_rs_snd[i - 1]; i--; }
        g_rs_snd_n++;
    }
    g_rs_snd[i].id = (u16)id;
    g_rs_snd[i].ev = (u16)ev;
    g_rs_snd[i].cat = (u8)cat;
    g_rs_snd[i].gain = gain;
    str_copy_lim(g_rs_snd[i].bank, sizeof(g_rs_snd[i].bank), bank);
}

/* replaces FUN_001B6EB0(obj, idx): play voice <idx> (0..91) of the fighter object's voice set.
 * Same logic as the game's (voice set byte 0x3FDBCC / 0x3FDBD4 from the loaded fighter bank, set
 * 0x16 has two halves), except that a roster fighter with voice_base plays mod sound base + idx. */
static u32 rs_plyr_snd_req(u32 obj, int idx) {
    if (idx < 0 || idx >= 92 + 32) return 0;   /* 92+: Armageddon-only clips (voice_base + 0x1C0 + k) */
    int v = -1, add = 0;
    u32 id = 0xFFFFFFFFu;
    if (obj == *(volatile u32 *)0x0062101Cu) {
        id = *(volatile u32 *)0x00621018u;
        v = *(volatile u8 *)0x003FDBCCu;
        if (v == 0x16) add = *(volatile u32 *)0x00472450u ? 0 : 92;
    }
    if (obj == *(volatile u32 *)0x00621088u) {
        id = *(volatile u32 *)0x00621084u;
        v = *(volatile u8 *)0x003FDBD4u;
        if (v == 0x16) add = *(volatile u32 *)0x00472454u ? 0 : 92;
    }
    { static int d = -1; if (d < 0) d = getenv("MKD_DBG_SOUND") != 0;
      if (d) printf("[voice] plyr_snd_req obj %08X idx %d -> fighter id %d set %d (P1 %08X P2 %08X)\n", obj, idx, (int)id, v,
                    *(volatile u32 *)0x0062101Cu, *(volatile u32 *)0x00621088u); }
    typedef u32 (*play_fn)(int);
    /* Armageddon-only clips (92+, asked for by converted Armageddon arena scripts, e.g. Prison's fan toss 0x41 -> 99):
       a fighter without that clip (Deception's own, Deadly Alliance imports) gets Deception's falling scream 70 */
    if (idx >= 92 && !(id < RS_IDS && g_rs_vbase[id] && rs_snd_find((int)g_rs_vbase[id] + 0x1C0 + idx - 92) >= 0)) idx = 70;
    if (id < RS_IDS && g_rs_vbase2[id] && rs_partner_active(obj))
        return ((play_fn)0x001B6F70u)((int)g_rs_vbase2[id] + (idx < 92 ? idx : 0x1C0 + idx - 92));
    if (id < RS_IDS && g_rs_vbase[id]) return ((play_fn)0x001B6F70u)((int)g_rs_vbase[id] + (idx < 92 ? idx : 0x1C0 + idx - 92));
    if (v < 0 || v >= 26 || idx >= 92) return 0;
    return ((play_fn)0x001B6F70u)((int)*(volatile u32 *)(0x003FC428u + (u32)v * 4u) + idx + add);
}
static u32 *g_rs_packs[4u * RS_IDS];     /* pack descriptors built from mod files (new fighters and
                                            * taken-over ids; records at pack[3 + 3 * i]) */
static u32 g_rs_nsec[4u * RS_IDS];
static u32 g_rs_npacks;                    /* entries used in g_rs_packs */
static u32 g_rs_replaced;                  /* existing ids taken over by `replace = <id>` */

/* code addresses whose 4-byte operand is 0x3F89E0 + field */
static const u32 g_rs_refs[] = {
    0x000118F6u, 0x00011907u, 0x00084D74u, 0x000DCBD4u, 0x000F21CFu, 0x0017B98Bu, 0x0017E1BAu, 0x0017E2D3u, /* +0 */
    0x0016BDD6u, 0x0016E268u,                                                                         /* +4 */
    0x0016BDBCu, 0x0016E257u,                                                                         /* +8 */
    0x0016DD21u, 0x0016E292u,                                                                         /* +C */
};
/* "cmp [ebp+x], 0x29" (imm8 at +3): move-script loaders and the valid-id check, id must be < 41 */
static const u32 g_rs_limits[] = { 0x0016DD08u, 0x0016E275u };

static char g_rs_buf[65536];

static int rs_streq_ci(const char *a, const char *b) {
    while (*a && *b) {
        char x = *a++, y = *b++;
        if (x >= 'A' && x <= 'Z') x += 32;
        if (y >= 'A' && y <= 'Z') y += 32;
        if (x != y) return 0;
    }
    return *a == *b;
}

static char *rs_strdup_game(const char *s) {
    u32 n = 0;
    while (s[n]) n++;
    char *p = (char *)game_alloc(n + 1, 4u);
    for (u32 i = 0; i <= n; i++) p[i] = s[i];
    return p;
}

/* -> new id, or 0 on error */
/* ---------------------------------------------------------------- overridden pack files
 * Every multi-section .ssf the game loads has a pack descriptor in the XBE with each section's
 * file offset and size hardcoded (file record {name, pack, 4}; pack[0] = that record, then
 * {record, offset, size} entries from pack+12, 0-terminated). A mod that replaces such a file with
 * a rebuilt one (bigger sections: new select portraits in pselect.ssf, specials added to a
 * built-in MKDA fighter) would be read at the old offsets. So at startup every pack whose file a
 * mod overrides gets its offsets/sizes from the replacement's own header (0x10 = count,
 * 0x20 + 16 i = offset, size), when the section count matches. */
static void mod_refresh_packs(void)
{
    init_mod_dirs();
    if (g_n_mod_dirs <= 0) return;
    u32 found = 0, fixed = 0;
    for (u32 a = 0x003E3580u; a + 12 <= 0x00640000u; a += 4) {
        u32 nm = *(u32 *)a, pk = *(u32 *)(a + 4);
        if (*(u32 *)(a + 8) != 4u || nm < 0x00380880u || nm >= 0x003E3580u) continue;
        if (pk < 0x00380880u || pk >= 0x00640000u || (pk & 3u) || *(u32 *)pk != a) continue;
        const char *name = (const char *)nm;
        u32 l = str_len_u(name);
        if (l < 5 || l > 64 || name[l - 4] != '.' || name[l - 3] != 's' || name[l - 2] != 's' || name[l - 1] != 'f') continue;
        found++;
        char path[600];
        u32 n = 0;
        for (u32 i = 0; g_disc_root[i] && n < 400; i++) path[n++] = g_disc_root[i];
        const char *sub = "/art/";
        for (u32 i = 0; sub[i]; i++) path[n++] = sub[i];
        for (u32 i = 0; name[i] && n < sizeof(path) - 1; i++) path[n++] = name[i];
        path[n] = 0;
        char orig[600];
        str_copy_lim(orig, sizeof(orig), path);
        mod_overlay_path(path, sizeof(path));
        { u32 k = 0; while (orig[k] && orig[k] == path[k]) k++; if (orig[k] == path[k]) continue; }   /* not overridden */
        int fd = open(path, 0);
        if (fd < 0) continue;
        static u8 hdr[0x20 + 16 * 64];
        int got = read(fd, hdr, sizeof(hdr));
        close(fd);
        if (got < 0x20) continue;
        u32 cnt = *(u32 *)(hdr + 0x10), pn = 0;
        while (pn < 64 && *(u32 *)(pk + 12 + 12 * pn)) pn++;
        if (cnt != pn || (u32)got < 0x20 + 16 * cnt) {
            printf("[mods] %s: replacement has %u sections, the game's pack %u: offsets NOT updated\n", name, cnt, pn);
            continue;
        }
        u32 changed = 0;
        for (u32 i = 0; i < cnt; i++) {
            u32 off = *(u32 *)(hdr + 0x20 + 16 * i), sz = *(u32 *)(hdr + 0x24 + 16 * i);
            u32 *e = (u32 *)(pk + 12 + 12 * i);
            if (e[1] != off || e[2] != sz) { e[1] = off; e[2] = sz; changed++; }
        }
        if (changed) { fixed++; printf("[mods] %s: %u section offsets/sizes taken from the replacement\n", name, changed); }
    }
    printf("[mods] %u pack files known, %u updated for mod replacements\n", found, fixed);
}

/* ---------------------------------------------------------------- missing pack slots
 * FUN_001B28E0(handle) = number of files in pack slot <handle> (group << 16 | index); its callers
 * dereference the slot unconditionally, so an unregistered slot crashed in 0x1B28F6. Logged. */
/* FUN_0014BAC0 (native 1116): lets Mileena sink through the floor for her fall from the sky; the
 * game only does it for her own fighter ids. Khameleon has the same move. */
static void shim_sky_float(int on)
{
    u32 f = *(u32 *)0x005FE9E0u, o = *(u32 *)0x005FE9DCu, id;
    if (!f || !o) return;
    id = *(u32 *)(f + 0x1ACu);
    if (id != 4u && id != 0x1Bu && id < 42u) return;
    *(u32 *)(f + 0x29Cu) = on == 1;
    if (on == 1) *(u32 *)(o + 8u) &= ~0x300u;
    else         *(u32 *)(o + 8u) |= 0x300u;
}
/* 0x1B2780: lays the memory slots of a loading group out (slot = {id, address, size, files, list}).
 * Slot 0x6A holds the select screen's two art sections in 0x78A000 bytes, and a file that does not fit is
 * silently never loaded (black screen). When the mods' portraits need more, the slot gets a block of its own. */
static u32 g_ar_big;   /* biggest model section (type 1) of a mod arena's own pack; set by arena.inc.c */
static void __attribute__((cdecl)) shim_group_slots(u32 *info, u32 *grp)
{
    static u32 own, own_sz;
    u32 *t = (u32 *)info[1], n = 0, at = grp[3];
    while ((int)t[2 * n] != -1) n++;
    grp[2] = n;
    u32 *s = ((u32 *(*)(u32))0x001B2460u)(n * 0x14u);
    grp[5] = (u32)s;
    for (u32 i = 0; i < n; i++, s += 5) {
        s[0] = t[2 * i]; s[1] = at; s[2] = t[2 * i + 1]; s[3] = s[4] = 0;
        at += s[2];
        { static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_SLOTS") != 0;
          if (dbg) printf("[slots] group %x slot %x: %u KB at %08x\n", grp[0], s[0], s[2] >> 10, s[1]); }
        if ((grp[0] == 3u || grp[0] == 4u) && s[0] >= 0xAu && s[0] <= 0xCu) {
            /* a player's model sections (body, second colours, sh_): slot 0xA holds 1332 KB, 0xB/0xC 1000 KB.
             * A mod fighter with big textures (an editor fighter with 512 px pictures) overran the slot and
             * the next one's data was read as pointers (crash in 0x1F5884 from 0x22C50 at fight load). */
            static u32 blk[2][3], blk_sz[2][3], big = 0xFFFFFFFFu;
            if (big == 0xFFFFFFFFu) {
                big = 0;
                for (u32 f = 0; f < g_rs_npacks; f++)
                    for (u32 k = 0; g_rs_packs[f] && k < g_rs_nsec[f]; k++) {
                        u32 rec = g_rs_packs[f][3 + 3 * k], sz = g_rs_packs[f][5 + 3 * k];
                        if (rec && *(u32 *)(rec + 8) == 1u && sz > big) big = sz;
                    }
            }
            u32 need = ((big + 0x7FFu) & ~0x7FFu) + 0x1000u, g = grp[0] - 3u, k = s[0] - 0xAu;
            if (need > s[2]) {
                if (blk_sz[g][k] < need) {
                    if (blk[g][k]) contig_free((void *)blk[g][k]);
                    blk[g][k] = (u32)(uintptr_t)contig_alloc(need, 0x1000u); blk_sz[g][k] = blk[g][k] ? need : 0u;
                    printf("[roster] player %u model slot %x: %u KB (the game's own has %u KB)%s\n", g + 1, s[0], need >> 10,
                           s[2] >> 10, blk[g][k] ? "" : ": OUT OF MEMORY");
                }
                if (blk[g][k]) { s[1] = blk[g][k]; s[2] = blk_sz[g][k]; }
            }
            continue;
        }
        if (grp[0] == 2u && s[0] == 0x1Eu) {
            /* the arena's model section: the game's slot holds 4800 KB. A mod arena made from a big model
             * (arena editor, an OBJ / glTF with many pictures) overran it: nothing was loaded and the arena
             * object stayed NULL (crash 0x2D34D at stage load). */
            static u32 ablk, ablk_sz;
            u32 need = ((g_ar_big + 0x7FFu) & ~0x7FFu) + 0x1000u;
            if (need > s[2]) {
                if (ablk_sz < need) {
                    if (ablk) contig_free((void *)ablk);
                    ablk = (u32)(uintptr_t)contig_alloc(need, 0x1000u); ablk_sz = ablk ? need : 0u;
                    printf("[arena] model slot: %u KB (the game's own has %u KB)%s\n", need >> 10, s[2] >> 10,
                           ablk ? "" : ": OUT OF MEMORY");
                }
                if (ablk) { s[1] = ablk; s[2] = ablk_sz; }
            }
            continue;
        }
        if (s[0] != 0x6Au) continue;
        const u32 *r = (const u32 *)(0x003900F8u + 12u);
        u32 need = ((r[2] + 0x7FFu) & ~0x7FFu) + ((r[5] + 0x7FFu) & ~0x7FFu) + 0x1000u;
        if (need <= s[2]) continue;
        if (own_sz < need) {
            if (own) contig_free((void *)own);
            own = (u32)(uintptr_t)contig_alloc(need, 0x1000u); own_sz = own ? need : 0u;
            printf("[roster] select screen art: %u KB (the game's own slot has %u KB)%s\n", need >> 10, s[2] >> 10, own ? "" : ": OUT OF MEMORY");
        }
        if (own) { s[1] = own; s[2] = own_sz; }
    }
}

static u32 shim_pack_slot_count(u32 handle)
{
    /* FUN_001B2940 dereferences the slot GROUP first (0x1B29B0 returns 0 when it is not registered) */
    u32 r = ((u32 (*)(u32))0x001B29B0u)(handle >> 16) ? ((u32 (*)(u32))0x001B2900u)(handle) : 0u;
    if (!r) {
        static u32 logged;
        if (logged < 20u) {
            logged++;
            u32 *bp = (u32 *)__builtin_frame_address(0);
            printf("[packs] no pack slot %x (group %u index %u) asked by %08x <- %08x <- %08x\n", handle, handle >> 16,
                   handle & 0xFFFFu, (u32)__builtin_return_address(0), bp && bp[0] ? ((u32 *)bp[0])[1] : 0u,
                   bp && bp[0] && ((u32 *)bp[0])[0] ? ((u32 *)((u32 *)bp[0])[0])[1] : 0u);
            { extern int fflush(void *); fflush((void *)0); }
        }
        return 0;
    }
    return *(u32 *)(r + 0xC);
}

/* ---------------------------------------------------------------- particle effect lookup by name
 * FUN_001646E0(name) / FUN_00164710(name, mask) hash the name (FUN_00168FB0) and look the live effect
 * up with FUN_00164470(hash, u32 out[3]), returning out[2]. On a miss 0x164470 never writes out,
 * so the game returned an uninitialised stack word; callers (e.g. native n1642 -> FUN_00166C10)
 * only check for 0. A transplanted fatality (Sub-Zero's on Frost) stops its "snow" effect after it
 * may already have ended: the stale word was a host address and the write crashed in 0x166C37.
 * Same lookup, with out zeroed first, so a miss returns 0. */
#define FXU(a) (*(volatile u32 *)(u32)(a))
static void shim_fx_find(u32 h, u32 *out)          /* 0x164470 itself: nothing found = zeros, for all its callers */
{
    u32 g, n = h & 0xFu, i = (h & 0x3FF0u) >> 4, *e;
    out[0] = out[1] = out[2] = 0u;
    if (((h & 0xC000u) >> 14) != 1u || !n) return;
    g = FXU(0x00470B50u + 8u * n);
    if (!g || FXU(g + 4u) != FXU(0x00470B54u + 8u * n) || FXU(g + 8u) != n || FXU(g + 0xCu) != h >> 24) return;
    if (i >= FXU(g + 0x1Cu)) return;
    e = (u32 *)(FXU(g + 0x20u) + 8u * i);
    if (!e[0] || FXU(e[0] + 4u) != e[1]) return;
    out[0] = g; out[1] = i; out[2] = e[0];
}

/* FUN_001A05D0: animation record by id (0..99 current style, 100.. shared, 400.. the fighter's main
 * slots at +0x2E8, 500.. / 600.. the attacker's, 700.. global tables). Imported fighters' sections
 * have empty slots; an empty slot's entry points at whatever follows it (the next record or the
 * next section's " CES" header), and starting or queueing that read garbage keys until it fell off
 * the arena (0xFE99D at 0x08000000: MKA Reptile, Dec 15; Armageddon Blaze's empty block slots).
 * Same lookup; a fighter-table entry that isn't an MKA record is logged (id, fighter, caller) and
 * replaced by the current style's stance (style slot 0), or 0 if that is bad too. */
static int rs_is_anim(u32 r) {
    if (!(r >= 0x00010000u && r < 0x08000000u) && !(r >= 0x80000000u && r < 0x84000000u)) return 0;
    return (FXU(r) & 0x00FFFFFFu) == 0x00414B4Du;            /* "MKA" */
}
static u32 g_rs_badanim_n;

/* Type-5 keys on the head / hand bones queue a face or hand-pose animation by index into the
 * fighter's face table (+0x3A8 = main slots 48-73) or the global hand table; the engine copies
 * table[idx] into the sub controller's queue (+0xCC / +0xD0) without a check (0xFCA4F, 0xFCACA,
 * 0xFD787). Armageddon's animations carry face keys 0-10, imported fighters have no face
 * animations, and an empty slot resolves to whatever data follows it -> the queued "animation"
 * walked garbage keys to 0x08000000 (0xFE99D; MKA Reptile, Dec 15). A non-animation entry now
 * repeats the current one, as the engine does for the loop marker 0xFF/0xFF. */
static u32 g_rs_badface_n;
static u32 __attribute__((used, cdecl)) rs_face_rec(u32 r, u32 cur) ASM_NAME(rs_face_rec);
static u32 __attribute__((used, cdecl)) rs_face_rec(u32 r, u32 cur)
{
    if (rs_is_anim(r)) return r;
    if (g_rs_badface_n++ < 10u) printf("[anim] face/hand key names an empty slot, kept the current animation\n");
    return cur;
}
__asm__(
    ".text\n"
    "rs_fq_d0:\n"                       /* eax = controller, ecx = table, edx = index */
    "  movl (%ecx,%edx,4), %edx\n"
    "  pushl %eax\n"
    "  pushl 0x2c(%eax)\n"
    "  pushl %edx\n"
    "  call rs_face_rec\n"
    "  addl $8, %esp\n"
    "  movl %eax, %edx\n"
    "  popl %eax\n"
    "  movl %edx, 0xd0(%eax)\n"
    "  ret\n"
    "rs_fq_cc:\n"
    "  movl (%ecx,%edx,4), %edx\n"
    "  pushl %eax\n"
    "  pushl 0x2c(%eax)\n"
    "  pushl %edx\n"
    "  call rs_face_rec\n"
    "  addl $8, %esp\n"
    "  movl %eax, %edx\n"
    "  popl %eax\n"
    "  movl %edx, 0xcc(%eax)\n"
    "  ret\n"
    "rs_fq_cc2:\n"                      /* edx = controller, eax = table, ecx = index */
    "  movl (%eax,%ecx,4), %ecx\n"
    "  pushl %edx\n"
    "  pushl 0x2c(%edx)\n"
    "  pushl %ecx\n"
    "  call rs_face_rec\n"
    "  addl $8, %esp\n"
    "  movl %eax, %ecx\n"
    "  popl %edx\n"
    "  movl %ecx, 0xcc(%edx)\n"
    "  ret\n");
void rs_fq_d0(void) ASM_NAME(rs_fq_d0); void rs_fq_cc(void) ASM_NAME(rs_fq_cc); void rs_fq_cc2(void) ASM_NAME(rs_fq_cc2);
static void rs_call9(u32 at, const u8 *orig, void *fn)
{
    u8 *p = (u8 *)at;
    for (int i = 0; i < 9; i++) if (p[i] != orig[i]) { printf("[anim] face guard: unexpected code at %08X\n", at); return; }
    p[0] = 0xE8; *(u32 *)(p + 1) = (u32)fn - (at + 5u);
    p[5] = p[6] = p[7] = p[8] = 0x90;
}
/* 0x169B40(rec, fn) plays an extra animation on a hit when the attacker's style table has one in its
 * last slot (style +0x178, test at 0x19ECBF). Packs built by our tools gave empty items a non-zero
 * offset, so that slot pointed at zeros and the player crashed (0xFAB16, Kreate-A-Fighter fighters). */
static u32 __attribute__((used, cdecl)) rs_hitanim_ok(u32 rec) ASM_NAME(rs_hitanim_ok);
static u32 __attribute__((used, cdecl)) rs_hitanim_ok(u32 rec)
{
    static u32 n;
    if (rs_is_anim(rec)) return 1;
    if (n++ < 5u) printf("[anim] hit animation %08X is not an animation, skipped\n", rec);
    return 0;
}
__asm__(
    ".text\n"
    "rs_hitanim_stub:\n"
    "  pushl 4(%esp)\n"
    "  call rs_hitanim_ok\n"
    "  addl $4, %esp\n"
    "  testl %eax, %eax\n"
    "  jz 1f\n"
    "  pushl %ebp\n"
    "  movl %esp, %ebp\n"
    "  subl $8, %esp\n"
    "  pushl $0x00169B46\n"
    "  ret\n"
    "1:\n"
    "  ret\n");
void rs_hitanim_stub(void) ASM_NAME(rs_hitanim_stub);
static void apply_face_guard(void)
{
    {   static const u8 h[6] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x08 };
        if (!memcmp((const void *)0x00169B40u, h, 6)) patch_jmp(0x00169B40u, (void *)rs_hitanim_stub);
        else printf("[anim] hit animation guard: unexpected code\n"); }
    static const u8 a[9] = { 0x8B, 0x14, 0x91, 0x89, 0x90, 0xD0, 0x00, 0x00, 0x00 };
    static const u8 b[9] = { 0x8B, 0x14, 0x91, 0x89, 0x90, 0xCC, 0x00, 0x00, 0x00 };
    static const u8 c[9] = { 0x8B, 0x0C, 0x88, 0x89, 0x8A, 0xCC, 0x00, 0x00, 0x00 };
    rs_call9(0x000FCA4Fu, a, (void *)rs_fq_d0);
    rs_call9(0x000FCACAu, b, (void *)rs_fq_cc);
    rs_call9(0x000FD787u, c, (void *)rs_fq_cc2);
}
/* modprops.inc.c (roster.ini anim = / back_weapons = / hand_prop =) */
static u32 mp_anim(u32 f, int id);
static u32 mp_anim_rec(u32 f, u32 rec);
static int mp_key(const char *k);
static void mp_pend(const char *k, const char *v);
static void mp_commit(u32 id, const char *roster_path);
static void mp_reset(void);
static u32 g_mp_any;                     /* some fighter has its own animation files */
static u32 shim_anim_by_id(int id)
{
    u32 tab, i;
    if (id == -0x5B406 || id < 0) return 0;
    { static int dbg = -2; if (dbg == -2) { const char *e = getenv("MKD_DBG_ANIMID"); dbg = -1; if (e) { dbg = 0; for (; *e >= 0x30 && *e <= 0x39; e++) dbg = dbg * 10 + (*e - 0x30); } }
      if (dbg >= 0) { u32 cur = FXU(0x005FE9E0u); static u32 n; static int last = -1;
        if (cur && FXU(cur + 0x1ACu) == (u32)dbg && id != last && n++ < 400u) {
            last = id; printf("[animid] fighter %d asks anim %d (caller %08X)\n", dbg, id, (u32)__builtin_return_address(0)); } } }
    if (g_rs_naswap && id < 0x10000) {
        u32 cur = FXU(0x005FE9E0u), fid = cur ? FXU(cur + 0x1ACu) : 0xFFFFu;
        for (u32 k = 0; k < g_rs_naswap; k++)
            if (g_rs_aswap[k].fid == fid && g_rs_aswap[k].from == (u32)id) {
                static u32 logged;
                if (getenv("MKD_DBG_SPECIAL") && logged++ < 40u) printf("[anim] fighter %u: anim %d -> own %u\n", fid, id, g_rs_aswap[k].to);
                id = g_rs_aswap[k].to;
                break;
            }
    }
    if (g_mp_any && id < 0x10000) {        /* roster.ini anim = <id> <file.mka> */
        u32 cur = FXU(0x005FE9E0u), r = cur ? mp_anim(cur, id) : 0u;
        if (r) return r;
    }
    if (id >= 3000) { i = id - 3000; tab = FXU(0x003E4FA8u); }
    else if (id >= 2000) { i = id - 2000; tab = 0x005FCA20u; }
    else if (id >= 1000) { i = id - 1000; tab = 0x0061E3C0u; }
    else if (id >= 900) { i = id - 900; tab = 0x0061E680u; }
    else if (id >= 700) { i = id - 700; tab = 0x0061E780u; }
    else if (id >= 600) { i = id - 600; tab = FXU(0x005FE9D4u) + 0x338u; }
    else if (id >= 500) { i = id - 500; tab = FXU(FXU(0x005FE9D4u) + 0x2DCu) + 0x128u; }
    else if (id >= 400) { i = id - 400; tab = FXU(0x005FE9E0u) + 0x2E8u; }
    else if (id >= 100) { i = id - 100; tab = 0x005FE540u; }
    else { i = (u32)id; tab = FXU(FXU(0x005FE9E0u) + 0x2DCu) + 0x44u; }
    u32 r = FXU(tab + 4u * i);
    if (!r || id >= 700) return r;
    if (rs_is_anim(r)) return r;
    u32 cur = FXU(0x005FE9E0u), st = cur ? FXU(FXU(cur + 0x2DCu) + 0x44u) : 0u;
    if (g_rs_badanim_n++ < 40u)
        printf("[anim] id %d is an empty slot (fighter id %u, caller %08X), %s\n", id,
               cur ? FXU(cur + 0x1ACu) : 0u, (u32)__builtin_return_address(0), rs_is_anim(st) ? "stance instead" : "none");
    return rs_is_anim(st) ? st : 0u;
}

/* anim_swap for animations started by record (hit reactions take the shared record straight from the table at
 * 0x5FE540, not through the id lookup): the two controller start functions 0xFA7E0 / 0xFACB0 get the swap
 * on their record argument. */
u32 rs_aswap_rec(u32 rec) ASM_NAME(rs_aswap_rec);
u32 rs_aswap_rec(u32 rec)
{
    if (!rec || (!g_rs_naswap && !g_mp_any)) return rec;
    u32 cur = FXU(0x005FE9E0u);
    if (g_mp_any && cur) { u32 r = mp_anim_rec(cur, rec); if (r) return r; }
    { static int dbg = -1; static u32 n; if (dbg < 0) dbg = getenv("MKD_DBG_ANIMSTART") != 0;
      if (dbg && n++ < 3000u) printf("[animstart] cur %u rec %08X %.19s ret %08X\n", cur ? FXU(cur + 0x1ACu) : 999u, rec,
                                    (const char *)(rec + 4u), (u32)__builtin_return_address(1)); }
    if (!cur) return rec;
    u32 fid = FXU(cur + 0x1ACu);
    for (u32 k = 0; k < g_rs_naswap; k++) {
        if (g_rs_aswap[k].fid != fid) continue;
        u32 from = g_rs_aswap[k].from;
        if (from < 100u || from >= 400u || FXU(0x005FE540u + 4u * (from - 100u)) != rec) continue;
        u32 r = shim_anim_by_id(g_rs_aswap[k].to);
        static u32 logged;
        if (getenv("MKD_DBG_SPECIAL") && logged++ < 40u) printf("[anim] fighter %u: shared anim %u -> own %u (%s)\n", fid, from, g_rs_aswap[k].to, r ? "ok" : "missing");
        return r ? r : rec;
    }
    return rec;
}
void rs_fa7e0_stub(void) ASM_NAME(rs_fa7e0_stub);
void rs_facb0_stub(void) ASM_NAME(rs_facb0_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_fa7e0_stub:\n"
    "pushad\n"
    "push DWORD PTR [esp+0x28]\n"
    "call rs_aswap_rec\n"
    "add esp, 4\n"
    "mov DWORD PTR [esp+0x28], eax\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x14\n"
    XJMP("0x000fa7e6")
    "rs_facb0_stub:\n"
    "pushad\n"
    "push DWORD PTR [esp+0x28]\n"
    "call rs_aswap_rec\n"
    "add esp, 4\n"
    "mov DWORD PTR [esp+0x28], eax\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x18\n"
    XJMP("0x000facb6")
    ".att_syntax prefix\n");
static void apply_anim_swap(void)
{
    static const u8 a[6] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x14 }, b[6] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x18 };
    if (!g_rs_naswap && !g_mp_any) return;
    if (memcmp((void *)0x000FA7E0u, a, 6) || memcmp((void *)0x000FACB0u, b, 6)) { printf("[roster] anim start code changed, anim_swap off\n"); return; }
    patch_jmp(0x000FA7E0u, (void *)rs_fa7e0_stub); ((u8 *)0x000FA7E0u)[5] = 0x90;
    patch_jmp(0x000FACB0u, (void *)rs_facb0_stub); ((u8 *)0x000FACB0u)[5] = 0x90;
    printf("[roster] anim_swap: %u entries%s\n", g_rs_naswap, g_mp_any ? ", own animation files" : "");
}

static u32 shim_fx_lookup(u32 name)
{
    u32 out[3] = { 0u, 0u, 0u };
    u32 h = ((u32 (*)(u32, u32))0x00168FB0u)(name, 0xFFu);
    ((void (*)(u32, u32 *))0x00164470u)(h, out);
    return out[2];
}

static u32 shim_fx_lookup_mask(u32 name, u32 mask)
{
    u32 out[3] = { 0u, 0u, 0u };
    u32 h = ((u32 (*)(u32, u32))0x00168FB0u)(name, mask);
    ((void (*)(u32, u32 *))0x00164470u)(h, out);
    return out[2];
}

/* Effect handle -> effect / emitter (0x169130, 0x169190): the same stale stack word on a miss, and the second
 * one then read through it (Stryker's gun effects end twice: SIGSEGV 0x1691D2). */
static u32 shim_fx_by_handle(u32 h)
{
    u32 out[3] = { 0u, 0u, 0u }, t = (h & 0xC000u) >> 14;
    if (t != 1u && t != 2u) return 0u;
    ((void (*)(u32, u32 *))0x00164470u)((h & 0xFFFF3FFFu) | 0x4000u, out);
    return out[2];
}

static u32 shim_fx_emitter(u32 h)
{
    u32 e = shim_fx_by_handle(h), i = (h & 0xF0000u) >> 16;
    if (!e || (i32)i >= *(i32 *)(e + 0x40u + 0x1BCu)) return 0u;
    return *(u32 *)(e + 0x40u + 0x1C0u) + i * 0x2F4u;
}

/* native 97, insert_item_obj(object, &{object, id}): an object Deception can't make (Fujin's light) is 0 */
static void shim_insert_item(void)
{
    u32 a = *(u32 *)0x005FF46Cu, o = *(u32 *)(a + 4u), *d = *(u32 **)(a + 8u);
    if (!d) return;
    d[0] = o;
    d[1] = o ? *(u32 *)(o + 4u) : 0u;
}

/* ---------------------------------------------------------------- dismemberment of MKDA skeletons
 * FUN_00131B60(obj, limb_obj, limb) moves the bones of one limb into a limb object: breadth-first search
 * for the first live bone (+0x40 != 0) whose part number (+0x4C) is the limb, then FUN_00131CB0 takes its
 * whole subtree. Deception's fighters have separate root trees (linked through +0x78) for pelvis (13),
 * legs (9, 12) and upper body (14). An MKDA skeleton is ONE tree under the pelvis, so taking limb 13 took
 * every bone, and the next limb was an empty object that crashed in FUN_00134C40 (0x134D6E).
 * For single-tree skeletons the limb's root bone comes straight from the game's limb -> slot table
 * (0x3F5A6C), and limb 13 leaves the legs and the upper body where they are. */
/* Deception's skeletons have a duplicate of each cut joint on both sides of the cut (nodes 0x9xxx), and the
 * game follows them (blood at the shoulder, slot 15, of the upper-body piece). In a single tree the joint
 * went with the arm, so the piece gets stand-ins for its missing child joints, two levels deep. They keep
 * their pose and have a matrix of their own, so they never write the matrices the other piece is drawn with. */
static float g_rs_standin_mtx[128][16] __attribute__((aligned(16)));
static u32 g_rs_standin_n;

static void rs_standins(u32 src_bone, u32 new_parent, u32 limb_obj, int depth)
{
    u32 *dst = *(u32 **)(limb_obj + 0x48), n = *(u32 *)(limb_obj + 0x4C), c, i;
    for (c = *(u32 *)(src_bone + 0x74); c; c = *(u32 *)(c + 0x70)) {
        u32 slot = *(u32 *)(c + 0x50), b;
        float *m;
        if (slot >= n || dst[slot] || (*(u32 *)(c + 0x48) & 0x2000u)) continue;   /* 0x2000 = cloth bone */
        b = ((u32 (*)(void))0x000F9580u)();
        if (!b) return;
        for (i = 0; i < 0x44; i++) ((u32 *)b)[i] = ((u32 *)c)[i];                 /* as FUN_00131CB0 does */
        for (i = 0x18; i <= 0x20; i++) ((u32 *)b)[i] = 0;
        *(u32 *)(b + 0x68) = *(u32 *)0x0061C3F8u - 1u;
        *(u32 *)(b + 0x54) &= ~0xE0u;                                            /* FUN_000F90B0 sets 0x80 again */
        m = g_rs_standin_mtx[g_rs_standin_n++ & 127u];
        for (i = 0; i < 16; i++) m[i] = (i % 5u) ? 0.0f : 1.0f;
        ((u32 *)m)[3] = 3u;                                                      /* RwMatrix flags */
        *(u32 *)(b + 0x40) = (u32)m;
        dst[slot] = b;
        ((void (*)(u32, u32))0x000F90B0u)(b, new_parent);
        if (depth > 1) rs_standins(c, b, limb_obj, depth - 1);
    }
}

/* Midway's own MKDA fighters (ids 30-40) have no limb numbers (root 13, everything else 15): give them the
 * same numbers mkd_model.number_limbs writes into the rebuilt ones, the first time such a body is cut */
static void rs_number_limbs(u32 *bones, u32 nb, u32 b, int part, int depth)
{
    const u32 *slot = (const u32 *)0x003F5A6Cu;
    for (; b && depth < 64; b = *(u32 *)(b + 0x70)) {
        int mine = part;
        for (int i = 0; i < 15; i++) if (slot[i] < nb && bones[slot[i]] == b) mine = i;
        *(int *)(b + 0x4C) = mine;
        rs_number_limbs(bones, nb, *(u32 *)(b + 0x74), mine, depth + 1);
    }
}
static void rs_take_limb(u32 obj, u32 limb_obj, int limb)
{
    u32 *bones = *(u32 **)(obj + 0x48), nb = *(u32 *)(obj + 0x4C);
    u32 root = bones[*(u32 *)(obj + 0x50)];
    void (*copy)(u32, u32, u32, u32) = (void (*)(u32, u32, u32, u32))0x00131CB0u;
    if (!root) return;
    if (!*(u32 *)(root + 0x78) && limb >= 0 && limb < 15) {
        static const u8 apart[3] = { 9, 12, 14 };
        const u32 *slot = (const u32 *)0x003F5A6Cu;
        u32 b = slot[limb] < nb ? bones[slot[limb]] : 0u, hid[3], mtx[3], i, n = 0;
        if (b && *(int *)(b + 0x4C) == 15 && *(int *)(root + 0x4C) == 13) {
            rs_number_limbs(bones, nb, *(u32 *)(root + 0x74), 13, 0);
        }
        if (b && *(int *)(b + 0x4C) == limb) {
            if (!*(u32 *)(b + 0x40)) return;                     /* already taken */
            for (i = 0; limb == 13 && i < 3; i++) {
                u32 c = slot[apart[i]] < nb ? bones[slot[apart[i]]] : 0u;
                if (!c || !*(u32 *)(c + 0x40) || *(int *)(c + 0x4C) != apart[i]) continue;
                hid[n] = c; mtx[n++] = *(u32 *)(c + 0x40);
                *(u32 *)(c + 0x40) = 0;                          /* FUN_00131CB0 skips bones without a matrix */
            }
            copy(*(u32 *)(b + 0x50), 0, obj, limb_obj);
            for (i = 0; i < n; i++) *(u32 *)(hid[i] + 0x40) = mtx[i];
            {
                u32 *dst = *(u32 **)(limb_obj + 0x48), got[160], k = 0;
                for (i = 0; i < nb && k < 160; i++) if (dst[i] && bones[i]) got[k++] = i;
                for (i = 0; i < k; i++) rs_standins(bones[got[i]], dst[got[i]], limb_obj, 2);
            }
            return;
        }
    }
    {   /* the game's own search */
        u32 q[160], h = 0, t = 0, c;
        for (c = root; c && t < 160; c = *(u32 *)(c + 0x78)) q[t++] = c;
        while (h < t) {
            u32 b = q[h++];
            if (!*(u32 *)(b + 0x40)) continue;
            if (*(int *)(b + 0x4C) == limb) { copy(*(u32 *)(b + 0x50), 0, obj, limb_obj); return; }
            for (c = *(u32 *)(b + 0x74); c && t < 160; c = *(u32 *)(c + 0x70)) q[t++] = c;
        }
    }
}

/* FUN_00136200: per-tick process that keeps a limb bone's world position current; args at *0x5FF3D8 are
 * passed in. Skip it when the limb object has no such bone (the game wrote through NULL + 0x30). */
static void rs_limb_bone_pos(u32 *p)
{
    u32 o = p[2] && *(u32 *)(p[2] + 4) == p[3] ? p[2] : 0u, b;
    if (!o) { if (p[1]) ((void (*)(u32 *))*(u32 *)(p[0] + 0x10))(p); return; }
    b = p[4] < *(u32 *)(o + 0x4C) ? (*(u32 **)(o + 0x48))[p[4]] : 0u;
    if (b) ((void (*)(u32, u32, u32))0x00135540u)(o, p[4], b + 0x30);
}

/* FUN_00134C40 (skeleton update) with an empty limb object: nothing to update */
void rs_skel_update_stub(void) ASM_NAME(rs_skel_update_stub);
__asm__(
    ".globl rs_skel_update_stub\n"
    "rs_skel_update_stub:\n"
    "  movl 4(%esp), %eax\n"
    "  movl 0x48(%eax), %ecx\n"
    "  movl 0x50(%eax), %edx\n"
    "  cmpl $0, (%ecx,%edx,4)\n"
    "  je 1f\n"
    "  pushl %ebp\n"
    "  movl %esp, %ebp\n"
    "  andl $0xfffffff0, %esp\n"
    "  pushl $0x00134C46\n"
    "  ret\n"
    "1: ret\n");

/* ---------------------------------------------------------------- FINISH HIM in the alternate costume
 * FUN_00082900 (may the winner finish?) asks for a SECOND fatality when the winner wears the alternate
 * costume (player +0x14 bit 0): *_fat_data_tbl (fighter+0x6C0 -> +0x84, 24-byte records {anims, func, ...})
 * record 2's function must not be 0. The MKDA fighters mostly have one fatality, so their alternates never
 * got FINISH HIM. An empty second record becomes a copy of the first, for those fighters only (id >= 30). */
void rs_fill_fatality2(void) ASM_NAME(rs_fill_fatality2);
void rs_fill_fatality2(void)
{
    int p;
    for (p = 0; p < 2; p++) {
        u32 pl = p ? 0x00621030u : 0x00620FC4u, f = *(u32 *)(pl + 0x58), pd, *t, i;
        if (!f || *(u32 *)(pl + 0x54) < 30u) continue;
        pd = *(u32 *)(f + 0x6C0);
        t = pd ? *(u32 **)(pd + 0x84) : 0;
        if (t && t[1] && !t[7]) for (i = 0; i < 6; i++) t[6 + i] = t[i];
    }
}

void rs_can_finish_stub(void) ASM_NAME(rs_can_finish_stub);
__asm__(
    ".globl rs_can_finish_stub\n"
    "rs_can_finish_stub:\n"
    "  call rs_fill_fatality2\n"
    "  pushl %ebp\n"
    "  movl %esp, %ebp\n"
    "  subl $0x8, %esp\n"
    "  pushl $0x00082906\n"
    "  ret\n");

/* ---------------------------------------------------------------- fatality anim sections
 * A fatality's anim section is found by NAME (FUN_000778F0): it makes the shared pack
 * fatalityanims.ssf (descriptor 0x390258) current with FUN_0012CC90, looks the name up with
 * FUN_0012D1D0 (searches only the current pack) and hands the record to FUN_001B2ED0 without a
 * NULL check. So a fatality section that only exists in a mod fighter's own pack crashed in
 * 0x12CEF2, and one named like a stock section silently loaded the stock copy (Reptile's head
 * bite played Scorpion's spine-rip anims). The two lookup calls (0x77975: fatality 1/2 record
 * name, 0x77997: hara-kiri) fall back to the roster packs' records when the shared pack has no
 * match; the record's pack then streams the section from the mod fighter's .ssf. */
static u32 rs_fat_lookup(const char *name)
{
    typedef u32 (*find_fn)(const char *);
    u32 r = ((find_fn)0x0012D1D0u)(name);
    if (r || !name) return r;
    for (u32 f = 0; f < g_rs_npacks; f++) {
        u32 *pack = g_rs_packs[f];
        for (u32 i = 0; pack && i < g_rs_nsec[f]; i++) {
            u32 rec = pack[3 + 3 * i];
            const char *a = (const char *)*(u32 *)rec, *b = name;
            while (*a && *a == *b) { a++; b++; }
            if (*a == *b) {
                /* the queued load remembers the CURRENT pack and finds the section's file entry
                 * in it (FUN_0012CED0, NULL -> crash in 0x12CF89), so make the record's own pack
                 * current, as the game does with fatalityanims.ssf right before the lookup */
                typedef void (*setpack_fn)(u32);
                ((setpack_fn)0x0012CC90u)(*(u32 *)(rec + 4));
                return rec;
            }
        }
    }
    printf("[roster] fatality section %s not found\n", name);
    return 0;
}

/* ---------------------------------------------------------------- GameCube-only natives
 * Converted GameCube fighters (tools/gc) call a few natives the Xbox build doesn't have. The
 * converter maps them to spare Xbox native slots (7, 8: the empty function 0x16FC20, called by no
 * disc script), and these host versions are put in the native table 0x3F9CF0 before any module is
 * relocated. Natives are void f(void): args at *(u32*)0x5FF46C + 4.., current object *0x5FE9DC.
 *  7 = GC _mks_set_flipped_bones(table): object +0x8C = {count, u32 map[count]}, the bone slot
 *      swap used when the fighter is mirrored (default 0x3EEA70 = 58 human bones). Goro passes
 *      goro_flipped_bones (93 slots: his upper arms 67-72 <-> 80-85); without it his upper arms
 *      were drawn with the other side's pose whenever he was mirrored. */
static void rs_nat_set_flipped_bones(void)
{
    u32 args = *(volatile u32 *)0x005FF46Cu;
    u32 obj = *(volatile u32 *)0x005FE9DCu;
    if (args && obj) *(u32 *)(obj + 0x8Cu) = *(u32 *)(args + 4u);
}

/*  8 = GC _reset_fake_bone_matcher(matcher, v1, v2, v3, bone, new target object, float f): moves
 *      an existing fake bone matcher (the handle n1426 / GC _ft_fake_bone_matcher returned; Xbox
 *      FUN_00079A70 record: +0x10 prop object, +0x14 its id, +0x18 target object, +0x1C its id,
 *      +0x20 flags (1/2/4 = v1/v2/v3 set, 8 = flag arg), +0x24 target bone slot, +0x28/+0x34/+0x40
 *      v1/v2/v3, +0x4C/+0x50 f, +0x54 prop position) onto another object's bone. Goro's sai stab
 *      fatality hands the sais from his hands to the victim with it; as a no-op they stayed in his
 *      hands. Same steps as the GameCube reset_fake_bone_matcher (0x800BF7F8); the prop position
 *      copy uses obj +0xA0 like FUN_00079A70 (the GC reads obj+0x24 -> +0x30, presumably the same). */
static void rs_nat_reset_fake_bone_matcher(void)
{
    u32 *a = (u32 *)(*(volatile u32 *)0x005FF46Cu + 4u);
    u32 *m = (u32 *)a[0];
    u32 obj = a[5], bone = a[4];
    float f = *(float *)&a[6];
    if (!m || !m[4] || *(u32 *)(m[4] + 4u) != m[5] || !obj) return;
    *(float *)&m[19] = f;
    *(float *)&m[20] = f;
    m[6] = obj;
    m[7] = *(u32 *)(obj + 4u);
    for (u32 k = 0; k < 3; k++) {
        const u32 *v = (const u32 *)a[1 + k];
        if (!v) continue;
        m[10 + 3 * k] = v[0]; m[11 + 3 * k] = v[1]; m[12 + 3 * k] = v[2];
        m[8] |= 1u << k;
    }
    m[9] = bone;
    u32 bones = *(u32 *)(obj + 0x48u);
    u32 b = bones ? *(u32 *)(bones + 4u * bone) : 0;
    if (!b) return;
    *(u32 *)(b + 0x54u) |= 8u;
    if (f == 0.0f) return;
    m[21] = *(u32 *)(m[4] + 0xA0u);
    m[22] = *(u32 *)(m[4] + 0xA4u);
    m[23] = *(u32 *)(m[4] + 0xA8u);
}

/* 61 = GC _mks_start_goro_arms_fixup(): starts p_goro_arms_fixup (GC 0x8001AED0) on the current
 *      object. Each tick, for 12 {lower arm, upper arm} bone pairs (goro_arms_fixup_map), an upper
 *      arm bone the current anim did NOT pose this tick (bone +0x68 != tick counter 0x61C3F8) is
 *      eased toward its lower-arm partner with weights 0.9 own / 0.1 partner (GC
 *      gxQuatInterpQuat(out, a, b, t) = a*sin(t*th)/sin(th) + b*sin((1-t)*th)/sin(th); done here
 *      as a normalised lerp), then the bone's "local changed" flag (GC byte 85 bit 1 = Xbox +0x54
 *      bit 14: GC bitfields are MSB-first) is set and the quat copied to +0xE0. Bone layout = GC
 *      alloc_bone (Xbox 0xF9580, 0x110 bytes, local rotation quat x,y,z,w at +0xD0). Without it,
 *      anims with no upper-arm tracks left his upper arms frozen in their last pose.
 *      Process API (same as GC): 0x139DB0 create_mkproc_generic_nostack(id, prio, fn, size, &data),
 *      0x13DC40 mk_insert_no_own(obj, proc + 0x38); the scheduler sets *0x5FF3D8 (apdata) to the
 *      object and destroys the process once the object is gone. The GC function then also starts
 *      mks_start_goro_xtra_weapons (gauntlets on the upper hands): not ported. */
static const u8 rs_goro_arm_map[24] = { 12, 67, 15, 68, 18, 69, 20, 70, 22, 71, 24, 72,
                                        14, 80, 17, 81, 19, 82, 21, 83, 23, 84, 25, 85 };
static u32 g_rs_arms_ticks;

static float rs_goro_arms_proc(void)
{
    u32 obj = *(volatile u32 *)0x005FF3D8u;
    if (!obj) return 1.0f;
    u32 bones = *(u32 *)(obj + 0x48u);
    int n = *(int *)(obj + 0x4Cu);
    u32 tick = *(volatile u32 *)0x0061C3F8u;
    if (!bones) return 1.0f;
    u32 eased = 0;
    for (int i = 0; i < 12; i++) {
        int s = rs_goro_arm_map[2 * i], t = rs_goro_arm_map[2 * i + 1];
        if (s >= n || t >= n) continue;
        u32 bs = *(u32 *)(bones + 4u * s), bt = *(u32 *)(bones + 4u * t);
        if (!bs || !bt || *(u32 *)(bt + 0x68u) == tick) continue;
        float *a = (float *)(bt + 0xD0u), *b = (float *)(bs + 0xD0u);
        float c = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
        float sb = c < 0.0f ? -1.0f : 1.0f;
        float q[4], len = 0.0f;
        for (int k = 0; k < 4; k++) { q[k] = 0.9f * a[k] + 0.1f * sb * b[k]; len += q[k] * q[k]; }
        if (len <= 1e-12f) continue;
        len = 1.0f / __builtin_sqrtf(len);
        for (int k = 0; k < 4; k++) a[k] = q[k] * len;
        *(u32 *)(bt + 0x54u) |= 0x4000u;
        float *prev = (float *)(bt + 0xE0u);
        for (int k = 0; k < 4; k++) prev[k] = a[k];
        eased++;
    }
    if (eased != g_rs_arms_ticks && getenv("MKD_DBG_GORO_ARMS"))
        printf("[roster] goro arms: object %x tick %u frame %u eased %u of 12\n", obj, tick,
               g_bridge ? g_bridge->frame_seq : 0u, eased);
    g_rs_arms_ticks = eased;
    return 1.0f;
}

static void rs_nat_start_goro_arms_fixup(void)
{
    typedef u32 (*create_fn)(u32 id, u32 prio, void *fn, u32 size, u32 *out);
    typedef u32 (*insert_fn)(u32 obj, u32 list);
    u32 obj = *(volatile u32 *)0x005FE9DCu;
    if (!obj) return;
    u32 proc = ((create_fn)0x00139DB0u)(0x502Eu, 14u, (void *)rs_goro_arms_proc, 0u, (u32 *)0);
    if (proc) ((insert_fn)0x0013DC40u)(obj, proc + 0x38u);
    printf("[roster] goro arms fixup started on object %x (process %x)\n", obj, proc);
}

/* 62 = GC _bone_matcher_child_set_offset(matcher, vec): matcher +0x3C..+0x44 = vec (the parent
 *      version, Xbox native 1563 -> FUN_000FF9B0, writes +0x1C..+0x24; GC 0x8000E06C). Shao Kahn's
 *      fatalities / hara-kiri place the victim against his hammer with it. */
static void rs_nat_bone_matcher_child_set_offset(void)
{
    u32 *a = (u32 *)(*(volatile u32 *)0x005FF46Cu + 4u);
    u32 m = a[0];
    const u32 *v = (const u32 *)a[1];
    if (!m || !v) return;
    ((u32 *)(m + 0x3Cu))[0] = v[0];
    ((u32 *)(m + 0x3Cu))[1] = v[1];
    ((u32 *)(m + 0x3Cu))[2] = v[2];
}

/* Taunts performed (GC plyr_pdata +0x748, reset by player_initialize_chores): Shao Kahn's taunt
 * picks one of 3 animations by it, and the GC X handler only offers the taunt (roster `special =
 * ... taunt`) while it is < 3. Kept per player here, reset when that player's fighter object
 * changes (so per fight; the GC may reset per round). */
static u32 g_rs_taunts[2], g_rs_taunt_obj[2];
static int rs_cur_player(u32 obj) {
    for (int p = 0; p < 2; p++) {
        u32 po = *(volatile u32 *)(p ? 0x00621088u : 0x0062101Cu);
        if (obj && (obj == po || (po && obj == *(volatile u32 *)(po + 0x30u)))) {
            if (g_rs_taunt_obj[p] != po) { g_rs_taunt_obj[p] = po; g_rs_taunts[p] = 0; }
            return p;
        }
    }
    return -1;
}
static int rs_cur_player_any(void) {
    int p = rs_cur_player(*(volatile u32 *)0x005FE9DCu);
    return p >= 0 ? p : rs_cur_player(*(volatile u32 *)0x005FE9E0u);
}
/* 11 = GC _get_taunts_performed(): result in the current task's +0x2C */
static void rs_nat_get_taunts(void)
{
    int p = rs_cur_player_any();
    u32 task = *(volatile u32 *)0x005FF630u;
    if (task) *(u32 *)(task + 0x2Cu) = p >= 0 ? g_rs_taunts[p] : 0u;
    if (getenv("MKD_DBG_SPECIAL")) printf("[taunt] get: player %d = %u (obj %x fighter %x)\n", p, p >= 0 ? g_rs_taunts[p] : 0u,
                                          *(volatile u32 *)0x005FE9DCu, *(volatile u32 *)0x005FE9E0u);
}
/* 15 = GC _increment_taunts_performed() */
static void rs_nat_inc_taunts(void)
{
    int p = rs_cur_player_any();
    if (p >= 0) g_rs_taunts[p]++;
}

/* ---- MK: Deadly Alliance bombs (Cyrax) on Deception's projectile system ----
 * DA's engine routine (DA XBE 0x97E40 throw, 0x981D0 per-tick process; CLAUDE.md B14) throws the
 * bomb flat along the facing at `speed` (0.12 long / 0.045 short), gravity -0.005 per tick,
 * ground = floor + 0.16, each bounce vy *= -0.6 and vx/vz *= 0.5, rests after the 3rd bounce; a
 * 100-tick fuse from the throw, then it explodes and hits a fighter within 1.0.
 * Native 17 = `_da_bomb(speed, fuse_ticks, radius)` (unused by every disc script) installs
 * rs_bomb_mover as the active projectile's process function. The explosion runs the projectile's
 * hit script (FUN_00175D00: effects) and Deception's radius check + reaction the way its own
 * ground-wait state FUN_00179820 does. */
#define RS_MAXBOMB 8
typedef struct { u32 proj, oid; float v[3]; int bounces; float fuse; } RsBomb;
static RsBomb g_rs_bomb[RS_MAXBOMB];

static u32 rs_proj_obj(u32 proj) {
    u32 o = *(u32 *)(proj + 0x28u);
    return (o && *(u32 *)(o + 4u) == *(u32 *)(proj + 0x2Cu)) ? o : 0u;
}
static void rs_proj_track(u32 proj, u32 obj) {
    u32 pl = *(u32 *)(*(u32 *)(proj + 0x10u) + 0x10u);
    *(u32 *)(pl + 0x57Cu) = 1u;
    *(u32 *)(pl + 0x580u) = *(u32 *)(obj + 0xA0u);
    *(u32 *)(pl + 0x584u) = *(u32 *)(obj + 0xA4u);
    *(u32 *)(pl + 0x588u) = *(u32 *)(obj + 0xA8u);
}
static float rs_bomb_mover(void)
{
    typedef void (*setfn_t)(void *);
    typedef void (*v1_t)(u32);
    typedef u32 (*near_t)(u32 *, float *, float *, float, float);
    typedef void (*rx_t)(u32, u32, u32);
    typedef void (*bc_t)(u32, u32);
    u32 proj = *(volatile u32 *)0x00471AF4u;
    u32 obj = proj ? rs_proj_obj(proj) : 0u;
    RsBomb *b = 0;
    for (int i = 0; i < RS_MAXBOMB && obj; i++)
        if (g_rs_bomb[i].proj == proj && g_rs_bomb[i].oid == *(u32 *)(obj + 4u)) b = &g_rs_bomb[i];
    if (!b) { ((setfn_t)0x00178E90u)((void *)0x00176360u); return 0.0f; }
    float k = *(volatile float *)0x0061C3F0u;          /* ticks this frame (1.0 at full speed) */
    if (!(k > 0.0f) || k > 4.0f) k = 1.0f;
    float *p = (float *)(obj + 0xA0u);
    float ground = *(volatile float *)0x00620F54u + 0.16f;
    float *ov = (float *)(obj + 0xB0u);
    ov[0] = ov[1] = ov[2] = 0.0f;
    if (b->bounces < 3) {
        b->v[1] -= 0.005f * k;
        for (int j = 0; j < 3; j++) p[j] += b->v[j] * k;
        if (p[1] < ground) {
            p[1] = ground;
            if (++b->bounces == 3) { b->v[0] = b->v[1] = b->v[2] = 0.0f; }
            else { b->v[1] *= -0.6f; b->v[0] *= 0.5f; b->v[2] *= 0.5f; }
        }
    }
    rs_proj_track(proj, obj);
    b->fuse -= k;
    if (b->fuse >= 1.0f) return 1.0f;
    /* explode */
    u32 owner = *(u32 *)(proj + 0x10u);
    u32 *pl = owner == *(volatile u32 *)0x0062101Cu ? (u32 *)0x00620FC4u : (u32 *)0x00621030u;
    ((v1_t)0x00175D00u)(proj);                          /* hit script: explosion effects */
    float dir[3] = { -1.5707964f, 0.0f, 0.0f };
    u32 hit = ((near_t)0x000621A0u)(pl, p, dir, *(float *)(proj + 0x50u), 0.3f);
    if (getenv("MKD_DBG_SPECIAL"))
        printf("[bomb] explode at %.2f %.2f %.2f radius %.2f -> %s\n", p[0], p[1], p[2], *(float *)(proj + 0x50u), hit ? "hit" : "miss");
    if (hit && *(i32 *)(proj + 0x44u) != -1 && !((*(u32 *)(owner + 0x1Cu) >> 6) & 1u)) {
        ((bc_t)0x000BC4A0u)(1u, pl[1]);
        ((rx_t)0x0019E8D0u)(*(u32 *)(proj + 0x44u), *(u32 *)(proj + 0x48u), *(u32 *)(proj + 0x4Cu));
    }
    b->proj = 0;
    ((setfn_t)0x00178E90u)((void *)0x00176360u);
    return 0.0f;
}
static void rs_nat_da_bomb(void)
{
    typedef void (*setfn_t)(void *);
    float *a = (float *)(*(volatile u32 *)0x005FF46Cu + 4u);
    u32 proj = *(volatile u32 *)0x00471AF4u;
    u32 obj = proj ? rs_proj_obj(proj) : 0u;
    if (!obj) return;
    RsBomb *b = &g_rs_bomb[0];
    for (int i = 0; i < RS_MAXBOMB; i++) {
        u32 q = g_rs_bomb[i].proj;
        if (!q) { b = &g_rs_bomb[i]; break; }
    }
    float *v = (float *)(obj + 0xB0u);
    float h = v[0] * v[0] + v[2] * v[2];
    float s = h > 1e-12f ? a[0] / __builtin_sqrtf(h) : 0.0f;
    b->proj = proj; b->oid = *(u32 *)(obj + 4u);
    b->v[0] = v[0] * s; b->v[1] = 0.0f; b->v[2] = v[2] * s;
    b->bounces = 0;
    b->fuse = a[1];
    *(float *)(proj + 0x50u) = a[2];
    *(float *)(proj + 0x30u) = 100000.0f;
    ((setfn_t)0x00178E90u)((void *)rs_bomb_mover);
    if (getenv("MKD_DBG_SPECIAL"))
        printf("[bomb] thrown: speed %.3f fuse %.0f radius %.2f dir %.3f %.3f\n", a[0], a[1], a[2], b->v[0], b->v[2]);
}

/* ---- MKDA Mavado's grappling hooks (DA n99 -> native 20, DA n107 6..9 -> native 22) ----
 * DA: n99(dist) stores the hook distance on the fighter (+0x200); n107 6/7 fire a hook from the
 * left/right hand (bone slot 0x18/0x19) to the floor point dist metres from the hand towards the
 * opponent (6 ticks), with a rope; n107 8/9 reel it back in (10 ticks). Purely visual in DA. */
static float g_rs_hook_dist[2] = {4.0f, 4.0f};
static const char *g_rs_hook_model = "HOOK";
static u32 g_rs_hook_own;                          /* use this object, already in the world (Jarek's lasso) */
static void rs_hook_fire(int p, int hand);
static void rs_hook_reel(int p, int hand);
static void rs_mv_fatality(int p, u32 *a);
static void rs_nat_da_hook_dist(void)
{
    float *a = (float *)(*(volatile u32 *)0x005FF46Cu + 4u);
    int p = rs_cur_player_any();
    if (p >= 0) g_rs_hook_dist[p] = a[0];
    if (getenv("MKD_DBG_SPECIAL")) printf("[hook] player %d dist %.2f\n", p, a[0]);
}
static void rs_nat_da_hook(void)
{
    u32 *a = (u32 *)(*(volatile u32 *)0x005FF46Cu + 4u);
    int p = rs_cur_player_any();
    if (getenv("MKD_DBG_SPECIAL")) printf("[hook] player %d routine %u\n", p, a[0]);
    if (p < 0) return;
    switch (a[0]) {
    case 6: rs_hook_fire(p, 0); break;
    case 7: rs_hook_fire(p, 1); break;
    case 8: rs_hook_reel(p, 0); break;
    case 9: rs_hook_reel(p, 1); break;
    case 0x10: rs_mv_fatality(p, a); break;
    }
}
typedef struct {
    u32 obj, oid;          /* hook prop (FUN_00023CC0 "HOOK" from the player's pack) */
    u32 fighter, skel;     /* fighter struct (+0x30 skeleton object) when fired */
    u32 *rec;              /* rope record read by the spear rope emitter FUN_00161E50 (+0x2B4) */
    int phase;             /* 0 free, 1 flying, 2 stuck, 3 reeling */
    float t, dur, from[3], to[3];
} RsHook;
static RsHook g_rs_hook[2][2];
static float rs_atan2(float y, float x) { float r; __asm__("fpatan" : "=t"(r) : "0"(x), "u"(y) : "st(1)"); return r; }
static u32 g_rs_hook_serial = 0x4B00u;

static u32 rs_fighter(int p) { return *(volatile u32 *)(p ? 0x00621088u : 0x0062101Cu); }
static int rs_obj_ok(u32 obj, u32 id) { return obj && *(volatile u32 *)(obj + 4u) == id; }
static void rs_bone_pos(u32 skel, u32 slot, float *out)
{
    typedef void (*fn_t)(u32, u32, float *);
    ((fn_t)0x00135540u)(skel, slot, out);
}
static void rs_hook_free(RsHook *h)
{
    typedef void (*fn_t)(u32);
    if (h->rec) h->rec[1] = 0;                         /* the rope emitter sees a new id and ends */
    if (rs_obj_ok(h->obj, h->oid)) ((fn_t)0x00132980u)(h->obj);   /* _destroy_mkobj */
    h->obj = 0; h->phase = 0;
}
static void rs_hook_fire(int p, int hand)
{
    typedef u32 (*load_t)(const char *, int, u32, u32);
    typedef void (*ins_t)(u32);
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, u32, u32 *);
    typedef void (*v2_t)(u32, u32);
    typedef void (*att_t)(u32, u32, u32);
    typedef u32 (*u1_t)(u32);
    typedef u32 (*tex_t)(u32, const char *);
    typedef void (*settex_t)(u32, u32);
    typedef void (*ang_t)(u32, float, float, float);
    RsHook *h = &g_rs_hook[p][hand];
    if (h->phase == 1 || h->phase == 2) { rs_hook_reel(p, hand); return; }   /* DA: fire again = reel in */
    if (h->phase == 3) rs_hook_free(h);
    u32 f = rs_fighter(p), fo = rs_fighter(p ^ 1);
    u32 skel = f ? *(volatile u32 *)(f + 0x30u) : 0u, oskel = fo ? *(volatile u32 *)(fo + 0x30u) : 0u;
    if (!skel || !oskel) return;
    u32 obj = g_rs_hook_own ? g_rs_hook_own : ((load_t)0x00023CC0u)(g_rs_hook_model, p, 0x600Eu, 0u);
    if (!obj) { if (getenv("MKD_DBG_SPECIAL")) printf("[hook] no HOOK model in player %d's pack\n", p); return; }
    if (!g_rs_hook_own) ((ins_t)0x00130A10u)(obj);     /* _insert_fgnd_mkobj */
    if (!g_rs_hook_own && g_rs_hook_model[0] == 'S') {                   /* Scorpion's spear is a skinned model: it needs its bones */
        static u32 none[2] = { 0, 0 };
        *(volatile u32 *)(obj + 0x2Cu) = *(volatile u32 *)(skel + 0x2Cu);
        ((u32 (*)(u32, u32 *))0x000F9820u)(obj, none);
    }
    u32 slot = hand ? 0x19u : 0x18u;
    float hp[3], dx, dz, l;
    rs_bone_pos(skel, slot, hp);
    dx = *(float *)(oskel + 0xA0u) - *(float *)(skel + 0xA0u);
    dz = *(float *)(oskel + 0xA8u) - *(float *)(skel + 0xA8u);
    l = __builtin_sqrtf(dx * dx + dz * dz);
    if (l < 1e-4f) { dx = 1.0f; dz = 0.0f; l = 1.0f; }
    dx /= l; dz /= l;
    float d = g_rs_hook_dist[p];
    h->obj = obj; h->oid = *(u32 *)(obj + 4u); h->fighter = f; h->skel = skel;
    memcpy(h->from, hp, sizeof hp);
    h->to[0] = hp[0] + dx * d; h->to[1] = *(volatile float *)0x00620F54u; h->to[2] = hp[2] + dz * d;
    h->phase = 1; h->t = 0.0f; h->dur = 6.0f;
    *(float *)(obj + 0xA0u) = hp[0]; *(float *)(obj + 0xA4u) = hp[1]; *(float *)(obj + 0xA8u) = hp[2];
    *(u32 *)(obj + 8u) |= 1u;
    {   /* point the hook along its flight (yaw; the model's long axis is z) */
        float yaw = rs_atan2(d >= 0 ? dx : -dx, d >= 0 ? dz : -dz);
        ((ang_t)0x000403B0u)(obj, 0.0f, yaw, 0.0f);
    }
    /* rope: Scorpion's spear rope emitter between the hook and the hand bone (FUN_00161A30) */
    if (!h->rec) h->rec = (u32 *)game_alloc(0x40u, 16u);
    if (!h->rec) return;
    memset(h->rec, 0, 0x40u);
    h->rec[1] = ++g_rs_hook_serial;
    h->rec[0x1C / 4] = f;
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, 100, 0x202u, 0, 0, 0x501Au, 0x00161E50u, &em);
    if (!pr || !em) return;
    ((v2_t)0x0013B5C0u)(pr, 0x2Cu);
    ((att_t)0x00138F10u)(em, obj, 0u);
    *(u32 *)(em + 0x2B4u) = (u32)h->rec;
    *(u32 *)(em + 0x2B8u) = h->rec[1];
    *(u32 *)(em + 0x288u) = slot;
    u32 tex = ((tex_t)0x00023800u)(((u1_t)0x001B3050u)(skel), "ROPE");
    if (tex) ((settex_t)0x0024F8A0u)(em + 0x40u, tex);
    else if (getenv("MKD_DBG_SPECIAL")) printf("[hook] no ROPE texture for player %d\n", p);
    *(u32 *)(em + 400u) |= 2u;
    *(float *)(em + 500u) = 0.1f;
    *(u32 *)(em + 8u) |= 8u;
    *(float *)(em + 0x294u) = 0.5f;     /* DA values: wave amplitude, decay, ... */
    *(float *)(em + 0x298u) = 0.0f;
    *(float *)(em + 0x29Cu) = 0.955f;
    *(float *)(em + 0x2A0u) = 0.94f;
    *(float *)(em + 0x2A4u) = 0.0f;
    *(u32 *)(em + 0x284u) = 3u;
    *(u32 *)(em + 0x28Cu) = 1u;
    *(float *)(em + 0x28u) = -50.0f;
    if (getenv("MKD_DBG_SPECIAL"))
        printf("[hook] P%d hand %d fired: obj %x emitter %x from %.2f %.2f %.2f to %.2f %.2f %.2f tex %x\n",
               p + 1, hand, obj, em, hp[0], hp[1], hp[2], h->to[0], h->to[1], h->to[2], tex);
}
static void rs_hook_reel(int p, int hand)
{
    RsHook *h = &g_rs_hook[p][hand];
    if (!h->phase || h->phase == 3) return;
    if (!rs_obj_ok(h->obj, h->oid)) { rs_hook_free(h); return; }
    memcpy(h->from, (float *)(h->obj + 0xA0u), sizeof h->from);
    h->phase = 3; h->t = 0.0f; h->dur = 10.0f;
}
/* per frame (shim_D3DSwap): fly / reel the hooks */
static void rs_hook_tick(void)
{
    float k = *(volatile float *)0x0061C3F0u;
    if (!(k > 0.0f && k < 10.0f)) k = 1.0f;
    for (int p = 0; p < 2; p++)
        for (int hand = 0; hand < 2; hand++) {
            RsHook *h = &g_rs_hook[p][hand];
            if (!h->phase) continue;
            if (!rs_obj_ok(h->obj, h->oid) || rs_fighter(p) != h->fighter ||
                *(volatile u32 *)(h->fighter + 0x30u) != h->skel) { h->obj = 0; rs_hook_free(h); continue; }
            if (h->phase == 2) continue;
            h->t += k;
            float u = h->t >= h->dur ? 1.0f : h->t / h->dur, *pos = (float *)(h->obj + 0xA0u), tgt[3];
            if (h->phase == 3) rs_bone_pos(h->skel, hand ? 0x19u : 0x18u, tgt);
            else memcpy(tgt, h->to, sizeof tgt);
            for (int i = 0; i < 3; i++) pos[i] = h->from[i] + (tgt[i] - h->from[i]) * u;
            *(u32 *)(h->obj + 8u) |= 1u;
            if (u >= 1.0f) {
                if (h->phase == 1) h->phase = 2;
                else rs_hook_free(h);
            }
        }
}

/* ---- MKDA Hsu Hao's Khan Klap (DA n107 0x15 -> native 23) ----
 * DA 0x522A0: spawn the shockwave, then a 0.1 m wide line in front of him: within 3.0 m reaction 8
 * (0.14 damage), within 4.5 m r_klap_soft (DA row 0xA9 = MKD 0xD1, 0.10), else state 0x4206 (missed).
 * FUN_0006F4D0 is DA's area check + hit in one call. The shockwave is 3 particle emitters (DA
 * 0x7E520 / 0x7ED90 / 0x7F3A0) simulated here and written into Deception emitters. */
#define RS_KLAP_MAX 750
typedef struct { float p[3], v[3], size, alpha, age; } RsKlapP;
typedef struct { u32 em, eid; int kind, n, cap; float left, hold, t, dir[2], org[3]; RsKlapP *q; } RsKlapE;
static RsKlapE g_rs_klap[2][3];
static u32 g_rs_klap_seed = 0x1234567u;
static float rs_klap_rnd(float r) {                     /* -r .. +r */
    g_rs_klap_seed = g_rs_klap_seed * 1103515245u + 12345u;
    return ((float)((g_rs_klap_seed >> 16) & 0x7FFFu) / 16383.5f - 1.0f) * r;
}
static void *rs_prt_prop(u32 em, u32 id) {
    typedef void *(*fn_t)(u32, int, u32);
    return ((fn_t)0x0024FC90u)(em + 0x40u, -2, id);
}
static void rs_klap_spawn(RsKlapE *e, int n)
{
    while (n-- > 0 && e->n < e->cap) {
        RsKlapP *q = &e->q[e->n++];
        memset(q, 0, sizeof *q);
        memcpy(q->p, e->org, sizeof q->p);
        if (e->kind == 1) { q->size = 6.0f; q->alpha = 255.0f; continue; }        /* flash */
        for (int i = 0; i < 3; i++) q->p[i] += rs_klap_rnd(0.1f);
        float sp = e->kind == 0 ? 0.3f : 0.15f;
        q->v[0] = e->dir[0] * sp; q->v[2] = e->dir[1] * sp;
        q->v[1] = rs_klap_rnd(e->kind == 0 ? 0.08f : 0.07f);
        q->size = e->kind == 0 ? 0.2f : 0.4f;
        q->alpha = e->kind == 0 ? 160.0f : 255.0f;
        if (e->kind == 2) q->age = 10.0f + rs_klap_rnd(10.0f);
    }
}
static float rs_klap_emit(void)
{
    u32 em = *(volatile u32 *)0x005FF3F4u;
    RsKlapE *e = 0;
    for (int i = 0; i < 6; i++)
        if (em && g_rs_klap[i / 3][i % 3].em == em && g_rs_klap[i / 3][i % 3].eid == *(u32 *)(em + 4u)) e = &g_rs_klap[i / 3][i % 3];
    if (!e) return -1.0f;
    float k = *(volatile float *)0x0061C3F0u;
    if (!(k > 0.0f && k < 10.0f)) k = 1.0f;
    float fade = e->kind == 0 ? 2.0f : e->kind == 1 ? 15.0f : 0.0f, dead = e->kind == 0 ? 12.0f : 25.0f;
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        if (e->hold <= 0.0f) q->alpha -= fade * k;
        if (q->alpha <= dead) { *q = e->q[--e->n]; i--; continue; }
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == 0 && q->size < 0.5f) { q->size += 0.02f * k; if (q->size > 0.5f) q->size = 0.5f; }
        q->age += k;
    }
    float t0 = e->t;
    e->t += k;
    if (e->hold > 0.0f) e->hold -= k;
    e->left -= k;
    if (e->kind == 0 && t0 < 50.0f) rs_klap_spawn(e, 15);                           /* 15 a tick for 50 ticks */
    else if (e->kind == 1 && t0 < 3.0f && e->t >= 3.0f) rs_klap_spawn(e, 1);        /* one flash after 3 ticks */
    else if (e->kind == 2 && t0 < 50.0f && ((int)t0 & 1) == 0) rs_klap_spawn(e, 1); /* debris every 2nd tick */
    u8 *pos = rs_prt_prop(em, 0x100u);
    u32 stride = *(u32 *)(em + 0xF4u);
    u8 *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = (u32)(q->age / (e->kind == 2 ? 2.0f : 4.0f)) & 15u;    /* 4x4 flipbook */
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = 0x00FFFFFFu | ((u32)q->alpha << 24);
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    *(u32 *)(em + 0x94u) = (u32)e->n;
    if (e->left <= 0.0f || (e->n == 0 && e->t > 4.0f)) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static void rs_klap_wave(int p)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    typedef void (*v2_t)(u32, u32);
    typedef void (*att_t)(u32, u32, u32);
    typedef u32 (*u1_t)(u32);
    typedef u32 (*tex_t)(u32, const char *);
    typedef void (*settex_t)(u32, u32);
    static const char *const tn[3] = { "KLAP_SMOKE", "KLAP_FLASH", "KLAP_BITS" };
    static const int cap[3] = { RS_KLAP_MAX, 1, 49 };
    u32 f = rs_fighter(p), fo = rs_fighter(p ^ 1);
    u32 skel = f ? *(volatile u32 *)(f + 0x30u) : 0u, os = fo ? *(volatile u32 *)(fo + 0x30u) : 0u;
    if (!skel || !os) return;
    float a[3], b[3];
    rs_bone_pos(skel, 0x18u, a); rs_bone_pos(skel, 0x19u, b);      /* between his hands */
    float dx = *(float *)(os + 0xA0u) - *(float *)(skel + 0xA0u), dz = *(float *)(os + 0xA8u) - *(float *)(skel + 0xA8u);
    float l = __builtin_sqrtf(dx * dx + dz * dz);
    if (l < 1e-4f) { dx = 1.0f; dz = 0.0f; l = 1.0f; }
    for (int i = 0; i < 3; i++) {
        RsKlapE *e = &g_rs_klap[p][i];
        RsKlapP *q = e->q ? e->q : (RsKlapP *)game_alloc((u32)cap[i] * sizeof(RsKlapP), 16u);
        memset(e, 0, sizeof *e);                                   /* an older wave ends at its next tick */
        e->q = q;
        if (!q) continue;
        u32 tex = ((tex_t)0x00023800u)(((u1_t)0x001B3050u)(skel), tn[i]);
        if (!tex) { printf("[klap] no %s texture for player %d\n", tn[i], p); continue; }
        u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, (u32)cap[i], 0x132u, 0, 0, 0x501Au, (void *)rs_klap_emit, &em);
        if (!pr || !em) { printf("[klap] emitter %d failed\n", i); continue; }
        ((v2_t)0x0013B5C0u)(pr, 0x2Cu);
        ((att_t)0x00138F10u)(em, skel, 0u);
        ((settex_t)0x0024F8A0u)(em + 0x40u, tex);
        *(float *)(em + 0x28u) = -1000.0f;
        *(u32 *)(em + 8u) |= 8u;                                   /* as the spear rope does */
        *(u16 *)(em + 0x40u + 0x17Cu) = 1;                         /* UVs = cell size + property 0x104 */
        *(float *)(em + 0x40u + 0x184u) = 0.25f;
        *(float *)(em + 0x40u + 0x188u) = 0.25f;
        e->em = em; e->eid = *(u32 *)(em + 4u);
        e->kind = i; e->cap = cap[i];
        e->left = i == 1 ? 30.0f : 200.0f; e->hold = i == 0 ? 30.0f : 0.0f;
        e->dir[0] = dx / l; e->dir[1] = dz / l;
        for (int j = 0; j < 3; j++) e->org[j] = (a[j] + b[j]) * 0.5f;
        if (getenv("MKD_DBG_SPECIAL")) {
            u32 np = *(u32 *)(em + 0x40u + 0x1D4u), *t = *(u32 **)(em + 0x40u + 0x1D8u);
            printf("[klap] emitter %d: em %x stride %u flags %x, %u props:", i, em, *(u32 *)(em + 0xF4u), *(u32 *)(em + 0x210u), np);
            for (u32 j = 0; t && j < np && j < 16u; j++) printf(" %x@%u+%u", t[j * 3], t[j * 3 + 1], t[j * 3 + 2]);
            printf("\n");
        }
    }
}
static void rs_nat_da_klap(void)
{
    typedef u32 (*area_t)(float, float, u32, float, u32);
    typedef void (*v1_t)(u32);
    typedef void (*v2_t)(u32, u32);
    int p = rs_cur_player_any();
    if (p < 0) return;
    rs_klap_wave(p);
    int r = 0;
    if (((area_t)0x0006F4D0u)(0.1f, 3.0f, 8u, 0.14f, 0u)) r = 1;
    else if (((area_t)0x0006F4D0u)(0.1f, 4.5f, 0xD1u, 0.1f, 0u)) r = 2;
    else {
        ((v2_t)0x000BC4A0u)(0u, p == 0);
        ((v1_t)0x00073AC0u)(0x4206u);
        ((v1_t)0x00073AA0u)(0u);
    }
    if (getenv("MKD_DBG_SPECIAL")) printf("[klap] player %d: %s\n", p, r == 1 ? "close hit" : r == 2 ? "far hit" : "miss");
}

/* ---- MKDA Cyrax (DA n107 0x2D/0x2E and his engine moves -> native 40, tools/mkda/cyrax_moves.py) ----
 * `_da_cyrax(op)`:
 *   0x2D / 0x2E  chest doors open / closed (DA sets a flag on the fighter). His door bones (hierarchy
 *                ids 0x33/0x34 = bone slots 58/59) are only posed by PT_cyrax_* and FT_cyrax, so if one
 *                of those is interrupted the doors would stay open: rs_cyrax_tick puts them back
 *   1  Slice and Dice: the saw comes out of his chest (DA 0xEFC40), runs on the script's task
 *   2  step forward if the last hit landed (end of the spin kicks)
 *   3 / 4  the victim being sawn: placement / the loop (DA reaction 0x119CC0)
 *   0x10 the claw fatality (DA 0x5A900)
 * Sounds: roster.ini [sounds] 0x7600+k = DA sound 0xD9+k (bank c_cyrax, events 0-17). */
#define RS_CY_SND(da) (0x7600u + (da) - 0xD9u)
#define CYF(a) (*(volatile float *)(u32)(a))
#define CYU(a) (*(volatile u32 *)(u32)(a))
typedef struct { u32 obj, oid, beat; int hold; float s, ds; } RsProp;   /* hold: not removed when its script stops; s/ds = scale + step per tick */
typedef struct { u32 skel, sid, ctl; int have, open; float q[2][4]; RsProp prop; } RsCyrax;
static RsCyrax g_rs_cy[2];
static int rs_dbg_special(void) { static int v = -1; if (v < 0) v = getenv("MKD_DBG_SPECIAL") != 0; return v; }

/* wait n ticks on the current script task's own stack, like the game's natives do */
static __attribute__((noinline)) void rs_yield(float n)
{
    CYF(0x005FF3D0u) = n;
    u32 pr = CYU(0x005FF3D4u);
    ((void (*)(void))CYU(CYU(pr) + 0x18u))();
}
static float rs_sinf(float x) { float r; __asm__("fsin" : "=t"(r) : "0"(x)); return r; }
static float rs_sqrtf(float x) { __asm__("fsqrt" : "+t"(x)); return x; }
static float rs_cosf(float x) { float r; __asm__("fcos" : "=t"(r) : "0"(x)); return r; }
static float rs_dt(void) { float k = CYF(0x0061C3F0u); return k > 0.0f && k < 4.0f ? k : 1.0f; }
static void rs_snd(u32 id) { ((u32 (*)(u32))0x001B6F70u)(id); }
static void rs_sfx_group(u32 n) { ((void (*)(u32))0x001B6940u)(n); }
static void rs_voice_group(u32 n) { ((u32 (*)(u32))0x001B6CC0u)(n); }
static u32 rs_bone(u32 obj, u32 slot)
{
    u32 b = obj ? CYU(obj + 0x48u) : 0u;
    return b && slot < CYU(obj + 0x4Cu) ? CYU(b + 4u * slot) : 0u;
}
static void rs_scale(u32 obj, float s)
{
    CYU(obj + 8u) |= 0x40u;
    CYF(obj + 0xF0u) = CYF(obj + 0xF4u) = CYF(obj + 0xF8u) = s;
}
static void rs_prop_free(RsProp *q)
{
    if (rs_obj_ok(q->obj, q->oid)) ((void (*)(u32))0x00132980u)(q->obj);
    q->obj = 0; q->hold = 0; q->ds = 0.0f;
}
/* a jointed prop from the player's sh_ section, held at his chest (bone 9, or 6 when mirrored) */
static u32 rs_chest_prop(int p, const char *name, u32 mflags, float scale)
{
    typedef u32 (*load_t)(const char *, int, u32, u32);
    typedef u32 (*bones_t)(u32, u32 *);
    typedef u32 (*match_t)(u32, u32, u32, u32, float);
    static u32 none[2] = { 0, 0 };
    RsProp *q = &g_rs_cy[p].prop;
    rs_prop_free(q);
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return 0;
    u32 obj = ((load_t)0x00023CC0u)(name, p, 0x600Eu, 0u);
    if (!obj) { printf("[cyrax] no %s model in player %d's pack\n", name, p); return 0; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    q->obj = obj; q->oid = CYU(obj + 4u); q->beat = CYU(0x0061C3F8u);
    if (!((bones_t)0x000F9820u)(obj, none)) { printf("[cyrax] %s has no skeleton\n", name); rs_prop_free(q); return 0; }
    rs_scale(obj, scale);
    int mir = (CYU(skel + 8u) >> 17) & 1u;
    u32 m = ((match_t)0x000FFA10u)(skel, mir ? 6u : 9u, obj, 0u, 0.0f);
    if (m) {
        CYU(m + 8u) |= mflags;       /* 2 = the bone's orientation, 0x10 = the fighter's facing (level) */
        CYF(m + 0x1Cu) = 0.0f;
        CYF(m + 0x20u) = mir ? -0.02f : -0.036f;
        CYF(m + 0x24u) = mir ? 0.13f : 0.1228f;
    }
    if (rs_dbg_special()) printf("[cyrax] P%d %s: object %x, %u bones, mirrored %d, matcher %x\n", p + 1, name, obj, CYU(obj + 0x4Cu), mir, m);
    return obj;
}

typedef struct { const char *model; u32 bone, row, on, off; } RsSaw;
static void rs_cy_saw(int p, const RsSaw *w)
{
    typedef u32 (*near_t)(u32, u32, u32, float, float);
    typedef u32 (*rx_t)(u32, float, u32);
    u32 f = rs_fighter(p), skel = CYU(f + 0x30u);
    RsProp *q = &g_rs_cy[p].prop;
    u32 obj = rs_chest_prop(p, w->model, 0x10u, 0.03f);
    if (!obj) return;
    float s = 0.001f, a = 0.0f, spin = 0.0f, len = 0.0f, t = 0.0f;
    int hit = 0, ending = 0;
    rs_snd(w->on);
    CYU(f + 0x1BCu) = 0u;
    while (t < 95.0f) {
        if (!rs_obj_ok(q->obj, q->oid)) return;
        float k = rs_dt();
        t += k;
        if (!ending) { s += 0.1f * k; if (s > 1.0f) s = 1.0f; }
        else { s -= 0.1f * k; if (s < 0.001f) s = 0.001f; }
        rs_scale(obj, rs_sqrtf(s));     /* with matcher flag 0x10 the engine applies the scale twice */
        if (!ending) { spin += 0.02f * k; if (spin > 0.71f) spin = 0.71f; }
        else { spin -= 0.02f * k; if (spin < 0.0f) spin = 0.0f; }
        a += spin * k;
        if (a > 6.2831853f) a -= 6.2831853f;
        u32 b = rs_bone(obj, w->bone);
        if (b) {
            float *d = (float *)(b + 0xD0u);
            d[0] = rs_sinf(a * 0.5f); d[1] = d[2] = 0.0f; d[3] = rs_cosf(a * 0.5f);
            memcpy((float *)(b + 0xE0u), d, 16);
            CYU(b + 0x54u) |= 0x4000u;
        }
        if (t >= 5.0f && !hit && !ending) {
            len += 0.3f * k; if (len > 2.2f) len = 2.2f;
            if (((near_t)0x000621A0u)(CYU(CYU(f + 0x10u) + 0x18u), skel + 0xA0u, skel + 0xD0u, 0.2f, len)) {
                hit = 1;
                ((void (*)(u32, u32))0x000BC4A0u)(1u, p == 0);
                ((void (*)(void))0x00071650u)();
                u32 r = ((rx_t)0x0019E8D0u)(w->row, 0.13f, 0u);
                if (rs_dbg_special()) printf("[cyrax] saw contact at tick %.0f (state %u, result %u)\n", t, CYU(f + 0x1BCu), r);
            }
        }
        if (t >= 85.0f && !ending) {
            ending = 1;
            ((void (*)(u32))0x00073AC0u)(0x4210u);
            rs_snd(w->off);
        }
        q->beat = CYU(0x0061C3F8u);
        rs_yield(1.0f);
    }
    if (!hit) ((void (*)(u32, u32))0x000BC4A0u)(0u, p == 0);
    rs_prop_free(q);
}

/* the fighter being sawn (current fighter = victim, 5FE9D4 = Cyrax) */
static void rs_cy_victim_place(void)
{
    u32 me = CYU(0x005FE9DCu), he = CYU(0x005FE9D8u);
    if (!me || !he) return;
    float yaw = CYF(he + 0xD4u);
    CYF(me + 0xA0u) = CYF(he + 0xA0u) + rs_sinf(yaw) * 2.0f;
    CYF(me + 0xA8u) = CYF(he + 0xA8u) + rs_cosf(yaw) * 2.0f;
    CYF(me + 0xB0u) = CYF(me + 0xB4u) = CYF(me + 0xB8u) = 0.0f;
    ((void (*)(void))0x00074060u)();
}
static void rs_cy_blood(u32 flags, u32 bone, u32 fighter, u32 obj)
{
    ((int (*)(u32, u32, u32, u32))0x0015E400u)(flags, bone, fighter, obj);
}
static void rs_cy_victim_loop(u32 snd)
{
    u32 me = CYU(0x005FE9E0u), skel = CYU(0x005FE9DCu), ctl = CYU(0x005FE9C4u), pr = CYU(0x005FE9D0u);
    if (!me || !skel || !ctl || !pr) return;
    u32 rec = CYU(ctl + 0x2Cu);
    CYF(ctl + 0x64u) = 0.0f;                                        /* root motion off: stays on the saw */
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);             /* the anim runs by itself */
    rs_snd(snd);
    for (float t = 0.0f; t < 100.0f; ) {
        u32 at = CYU(0x005FE9D4u);
        if (!at || CYU(at + 0x214u) != 0x120Fu) break;              /* saw going back in, or Cyrax was hit */
        if (CYU(ctl + 0x2Cu) != rec || CYF(ctl + 0x38u) >= CYF(ctl + 0x40u) - 1.0f) break;
        rs_cy_blood(1u, 16u, me, skel);
        ((void (*)(void))0x001A0000u)();
        for (int i = 0; i < 2; i++) { rs_yield(9.0f); t += 9.0f; rs_sfx_group(13u); }
    }
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x0013B4B0u);
    ((void (*)(void))0x00073BB0u)();                                /* root motion / speed / velocity back to normal */
    rs_cy_blood(3u, 16u, me, skel);
    rs_sfx_group(13u);
    ((void (*)(void))0x00074060u)();
}

/* ---- the claw fatality (DA 0x5A900; waits = frames of FT_cyrax) ----
 * Runs on Cyrax's fatality script task after the script started FT_cyrax (him) and FT_R_cyrax (victim).
 * 0x46BC50 = the game's participant block: +4 Cyrax's object, +0x18 victim's player struct,
 * +0x1C victim's object, +0x28 victim's anim controller. */
static void rs_cy_wait(float frame) { ((void (*)(float))0x000732F0u)(frame); }
static void rs_cy_voice(u32 fighter, u32 group)
{
    u32 me = CYU(0x005FE9E0u);
    CYU(0x005FE9E0u) = fighter;
    rs_voice_group(group);
    CYU(0x005FE9E0u) = me;
}
static void rs_matcher_end(u32 *m, u32 id)
{
    if (*m && CYU(*m + 4u) && CYU(*m + 4u) == id) ((void (*)(u32))CYU(CYU(*m) + 0x10u))(*m);
    *m = 0;
}
static void rs_cy_slam(u32 pl, u32 vf, u32 v, u32 bone)
{
    CYU(v + 8u) |= 0x100u;                               /* floor contact: he is smashed onto the ground */
    rs_snd(RS_CY_SND(0xE7u));
    rs_cy_voice(vf, 7u);
    rs_sfx_group(1u);
    rs_cy_blood(0x18u, bone, vf, v);
    ((void (*)(u32, u32, u32))0x0015E360u)(pl, bone, 1u);
    ((void (*)(u32, float))0x00050510u)(8u, 0.05f);
}
static void rs_cy_fatality(int p, u32 arm_anim)
{
    typedef u32 (*match_t)(u32, u32, u32, u32, float);
    typedef u32 (*play_t)(u32, u32, u32, u32, float, float, u32);
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, cf = rs_fighter(p);
    RsProp *q = &g_rs_cy[p].prop;
    if (!me || !v || !vf) return;
    /* DA 0x5C180: 2.25 m apart. The victim gets Cyrax's own yaw (DA sets it when the claw grabs, frame
     * 82): FT_R_cyrax already holds the half turn toward him. */
    {
        float yaw = CYF(me + 0xD4u);
        CYF(v + 0xA0u) = CYF(me + 0xA0u) + rs_sinf(yaw) * 2.25f;
        CYF(v + 0xA8u) = CYF(me + 0xA8u) + rs_cosf(yaw) * 2.25f;
        CYF(v + 0xD4u) = yaw;
        CYU(v + 8u) |= 9u;
    }
    CYU(me + 8u) &= ~0x300u;
    CYU(v + 8u) &= ~0x200u;
    u32 rec = ((u32 (*)(u32))0x001A05D0u)(arm_anim);
    u32 arm = rs_chest_prop(p, "CLAW", 2u, 0.001f), ctl = 0;
    if (arm) {
        q->hold = 1; q->s = 0.001f;
        CYU(arm + 8u) |= 0x40000u;
        if (rec) ctl = ((play_t)0x00040410u)(arm, rec, 0u, 0u, 0.0f, 1.0f, 0u);
        if (ctl) { ((void (*)(u32, u32, u32))0x000FA7C0u)(ctl, rec, 3u); CYF(ctl + 0x38u) = CYF(ctl + 0x34u) = CYF(CYU(0x005FE9C4u) + 0x38u); }
    }
    if (rs_dbg_special())
        printf("[cyrax] fatality: claw %x anim %x controller %x, victim %x, frame %.1f\n", arm, rec, ctl, v, CYF(CYU(0x005FE9C4u) + 0x38u));
    rs_cy_wait(50.0f);
    rs_snd(RS_CY_SND(0xD9u));
    if (arm) { CYU(arm + 8u) &= ~0x40000u; q->ds = 0.05f; }
    rs_cy_wait(71.0f);
    rs_snd(RS_CY_SND(0xE3u));
    rs_cy_wait(82.0f);
    u32 m = arm ? ((match_t)0x000FFA10u)(arm, 4u, v, 0x10u, 5.0f) : 0u, mid = m ? CYU(m + 4u) : 0u;
    if (m) { CYF(m + 0x1Cu) = 0.0f; CYF(m + 0x20u) = 0.2f; CYF(m + 0x24u) = 0.2f; }
    rs_cy_blood(0x18u, 16u, vf, v);
    rs_snd(RS_CY_SND(0xE4u));
    rs_cy_voice(vf, 3u);
    rs_cy_wait(100.0f);
    rs_snd(RS_CY_SND(0xE5u));
    rs_cy_wait(110.0f);
    CYU(v + 8u) &= ~0x100u;
    rs_snd(RS_CY_SND(0xE6u));
    static const float slam[3][3] = { { 187.0f, 193.0f, 200.0f }, { 293.0f, 299.0f, 307.0f }, { 401.0f, 407.0f, 426.0f } };
    for (int i = 0; i < 3; i++) {
        rs_cy_wait(slam[i][0]);
        rs_cy_slam(pl, vf, v, 13u);
        rs_cy_wait(slam[i][1]);
        if (i == 2) rs_matcher_end(&m, mid);
        CYU(v + 8u) &= ~0x100u;
        rs_cy_blood(1u, 13u, vf, v);
        rs_snd(RS_CY_SND(0xE5u));
        rs_cy_wait(slam[i][2]);
        rs_cy_blood(1u, 13u, vf, v);
        if (i < 2) rs_snd(RS_CY_SND(0xE6u));
    }
    rs_cy_wait(490.0f);
    rs_snd(RS_CY_SND(0xE8u));
    if (arm && rs_obj_ok(q->obj, q->oid)) q->ds = -0.03f;
    rs_cy_wait(519.0f);
    /* he is pulled into the chest: the body vanishes from the head down */
    rs_cy_blood(0x18u, 9u, vf, me);
    rs_sfx_group(13u);
    static const struct { float f; u8 bone; } hide[4] = { { 522.0f, 16 }, { 525.0f, 9 }, { 529.0f, 6 }, { 532.0f, 3 } };
    for (int i = 0; i < 4; i++) {
        rs_cy_wait(hide[i].f);
        u32 b = rs_bone(v, hide[i].bone);
        if (b) CYU(b + 0x54u) |= 0x100u;
        rs_cy_blood(i == 1 ? 0x18u : 1u, 9u, vf, me);
        if (i & 1) rs_sfx_group(13u);
    }
    rs_cy_wait(536.0f);
    m = ((match_t)0x000FFA10u)(me, 6u, v, 0u, 5.0f);
    mid = m ? CYU(m + 4u) : 0u;
    rs_sfx_group(13u);
    for (int i = 0; i < 12; i++) {                       /* DA shrinks the legs bone by bone; here the rest of the body */
        rs_scale(v, 1.0f - 0.08f * (float)(i + 1));
        if (i == 9) { rs_snd(RS_CY_SND(0xD9u)); rs_cy_blood(0x18u, 9u, vf, me); }
        rs_cy_wait(538.0f + 2.0f * (float)i);
    }
    CYU(v + 8u) |= 0x40000u;
    if (arm && rs_obj_ok(q->obj, q->oid)) rs_prop_free(q);
    rs_cy_wait(573.0f);
    rs_snd(RS_CY_SND(0xE9u));                            /* he grinds him up */
    for (int i = 0; i < 4; i++) { rs_cy_blood(1u, 6u, vf, me); rs_cy_wait(603.0f + 30.0f * (float)i); }
    rs_cy_wait(773.0f);
    rs_snd(RS_CY_SND(0xD9u));
    rs_cy_blood(0x20u, 6u, vf, me);
    rs_cy_wait(781.0f);
    rs_snd(RS_CY_SND(0xEAu));                            /* and spits out what is left */
    for (int i = 0; i < 5; i++) { rs_cy_blood(0x18u, 9u, vf, me); rs_cy_wait(785.0f + 5.0f * (float)i); }
    ((void (*)(u32, u32, u32))0x0015E360u)(CYU(0x0046BC50u), 9u, 1u);
    rs_cy_wait(840.0f);
    rs_snd(RS_CY_SND(0xDEu));
    rs_cy_wait(1035.0f);
    (void)cf;
}

static void rs_nat_da_cyrax(void)
{
    u32 op = ((u32 *)(CYU(0x005FF46Cu) + 4u))[0];
    int p = rs_cur_player_any();
    if (p < 0) return;
    if (rs_dbg_special()) printf("[cyrax] player %d op 0x%x\n", p, op);
    switch (op) {
    case 0x2D: g_rs_cy[p].open = 1; g_rs_cy[p].ctl = CYU(0x005FE9C4u); break;
    case 0x2E: break;                                               /* rs_cyrax_tick closes them when the next anim starts */
    case 1: { static const RsSaw w = { "CUTTER", 4u, 0xD4u, RS_CY_SND(0xDFu), RS_CY_SND(0xE2u) }; rs_cy_saw(p, &w); break; }
    case 2: if (CYU(rs_fighter(p) + 0x1BCu) == 1u) ((void (*)(float, u32, float, u32))0x00071110u)(0.08f, 0x14u, 0.8f, 8u); break;
    case 3: rs_cy_victim_place(); break;
    case 4: rs_cy_victim_loop(RS_CY_SND(0xE0u)); break;
    case 0x10: g_rs_cy[p].ctl = CYU(0x005FE9C4u); g_rs_cy[p].open = 1; rs_cy_fatality(p, ((u32 *)(CYU(0x005FF46Cu) + 4u))[1]); break;
    }
}

static int rs_anim_has_bone(u32 rec, u32 bone)
{
    if (!rec || (CYU(rec) & 0xFFFFFFu) != 0x414B4Du) return 0;
    u32 n = CYU(rec + 0x1Cu);
    for (u32 i = 0; i < n && i < 200u; i++)
        if (CYU(rec + 0x3Cu + 12u * i + 4u) == bone) return 1;
    return 0;
}
/* per frame: props whose script was interrupted, chest doors left open */
static void rs_cyrax_tick(void)
{
    for (int p = 0; p < 2; p++) {
        RsCyrax *c = &g_rs_cy[p];
        u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
        if (c->prop.obj && (!rs_obj_ok(c->prop.obj, c->prop.oid) || !skel || (!c->prop.hold && CYU(0x0061C3F8u) - c->prop.beat > 4u))) {
            if (rs_dbg_special()) printf("[cyrax] P%d prop removed (move interrupted)\n", p + 1);
            rs_prop_free(&c->prop);
        }
        if (c->prop.obj && c->prop.ds != 0.0f) {
            c->prop.s += c->prop.ds * rs_dt();
            if (c->prop.s >= 1.0f) { c->prop.s = 1.0f; c->prop.ds = 0.0f; }
            if (c->prop.s <= 0.001f) { c->prop.s = 0.001f; c->prop.ds = 0.0f; }
            rs_scale(c->prop.obj, c->prop.s);
        }
        if (!skel) { c->skel = 0; c->have = 0; c->open = 0; continue; }
        u32 b0 = rs_bone(skel, 58u), b1 = rs_bone(skel, 59u);
        if ((c->skel != skel || c->sid != CYU(skel + 4u)) && b0 && b1 && CYU(b1 + 0x40u)) {
            c->skel = skel; c->sid = CYU(skel + 4u); c->open = 0;
            c->have = (CYU(b0 + 0x48u) & 0xFFFFu) == 0x33u && (CYU(b1 + 0x48u) & 0xFFFFu) == 0x34u;
            if (c->have) {
                memcpy(c->q[0], (float *)(b0 + 0xD0u), 16); memcpy(c->q[1], (float *)(b1 + 0xD0u), 16);
                if (rs_dbg_special()) printf("[cyrax] P%d chest doors: closed pose %.3f %.3f %.3f %.3f / %.3f %.3f %.3f %.3f\n", p + 1,
                    c->q[0][0], c->q[0][1], c->q[0][2], c->q[0][3], c->q[1][0], c->q[1][1], c->q[1][2], c->q[1][3]);
            }
        }
        if (!c->have) continue;
        u32 ctl = c->open ? c->ctl : 0u;
        if (!ctl || CYU(ctl + 0x10u) != skel || rs_anim_has_bone(CYU(ctl + 0x2Cu), 58u)) continue;
        for (int i = 0; i < 2; i++) {                                /* another anim runs: close the doors */
            u32 b = i ? b1 : b0;
            memcpy((float *)(b + 0xD0u), c->q[i], 16); memcpy((float *)(b + 0xE0u), c->q[i], 16);
            CYU(b + 0x54u) |= 0x4000u;
        }
        c->open = 0;
        if (rs_dbg_special()) printf("[cyrax] P%d chest doors closed\n", p + 1);
    }
}

/* ---- MKDA Kano (engine moves 0xEA740 / 0x5D550 -> native 42, tools/mkda/kano_moves.py) ----
 * `_da_kano(op)`:
 *   0  the glowing eye on his face (DA 0xFFE50), from the startup scripts
 *   1  Eye Laser: beam + hit test, runs on the script's task
 *   2  recovery after a miss
 *   3  the victim held by the beam (DA reaction 0x1185B0)
 *   0x10  the organ fatality
 * Sounds: 0x7700 + event of c_kano (0 ball, 1 laser), 0x7720 + k = DA's shared gore sounds
 * (mkda_sounds.SHARED: 0x1AD 0x193 0x192 0x1AC 0x191 0x1B4 0x1AB 0x1AA). */
#define RS_KA_SND(e) (0x7700u + (e))
#define RS_KA_BEAM 120
typedef struct { u32 obj, oid, m, mid, snd; int fall, n; float v[3], ang[3]; } RsOrgan;
typedef struct {
    u32 eye, eid;
    u32 em, emid, beat, snd;
    float t, to[2], from[3];           /* beam: start, end (x, z), ticks since fired */
    float size, dy, grow;              /* sprite size, height above `from`, sprites added per tick */
    RsOrgan org[4];
} RsKano;
static RsKano g_rs_ka[2];

static void rs_ka_eye(int p)
{
    typedef u32 (*load_t)(const char *, int, u32, u32);
    typedef u32 (*bones_t)(u32, u32 *);
    typedef u32 (*match_t)(u32, u32, u32, u32, float);
    static u32 none[2] = { 0, 0 };
    RsKano *k = &g_rs_ka[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    if (rs_obj_ok(k->eye, k->eid)) return;
    u32 obj = ((load_t)0x00023CC0u)("LASEREYE", p, 0x5006u, 0u);
    if (!obj) { printf("[kano] no LASEREYE model in player %d's pack\n", p); return; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((bones_t)0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return; }
    u32 m = ((match_t)0x000FFA10u)(skel, 16u, obj, 0u, 0.0f);
    if (m) CYU(m + 8u) |= 2u;
    k->eye = obj; k->eid = CYU(obj + 4u);
    if (rs_dbg_special()) printf("[kano] P%d eye: object %x, matcher %x\n", p + 1, obj, m);
}

/* the beam: sprites every 5 cm along the line, 8 more each tick (DA emitter 0xEF890, row 0x20) */
static float rs_ka_beam_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsKano *k = em && g_rs_ka[0].em == em && g_rs_ka[0].emid == CYU(em + 4u) ? &g_rs_ka[0]
              : em && g_rs_ka[1].em == em && g_rs_ka[1].emid == CYU(em + 4u) ? &g_rs_ka[1] : 0;
    if (!k) return -1.0f;
    if (CYU(0x0061C3F8u) - k->beat > 4u) { k->em = 0; return -1.0f; }        /* the move was interrupted */
    k->t += rs_dt();
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { k->em = 0; return -1.0f; }
    float dx = k->to[0] - k->from[0], dz = k->to[1] - k->from[2], l = rs_sqrtf(dx * dx + dz * dz), s = 0.0f;
    if (l > 1e-4f) { dx /= l; dz /= l; }
    int n = 0;
    for (; n < RS_KA_BEAM && s <= l - 0.05f && (float)n <= k->grow * k->t; n++) {
        u32 o = (u32)n * stride;
        s += 0.05f;
        ((float *)(pos + o))[0] = k->from[0] + dx * s;
        ((float *)(pos + o))[1] = k->from[1] + k->dy;
        ((float *)(pos + o))[2] = k->from[2] + dz * s;
        *(u32 *)(col + o) = 0x64FFFFFFu;
        *(float *)(siz + o) = k->size;
        ((float *)(uv + o))[0] = ((float *)(uv + o))[1] = 0.0f;
    }
    CYU(em + 0x94u) = (u32)n;
    return 1.0f;
}
static void rs_ka_beam_start(int p, u32 skel, const char *name, float size, float dy, float grow)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    RsKano *k = &g_rs_ka[p];
    k->em = 0; k->t = 0.0f; k->size = size; k->dy = dy; k->grow = grow;
    u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), name);
    if (!tex) { printf("[kano] no %s texture for player %d\n", name, p); return; }
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_KA_BEAM, 0x132u, 0, 0, 0x501Au, (void *)rs_ka_beam_emit, &em);
    if (!pr || !em) return;
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, skel, 0u);
    ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
    CYF(em + 0x28u) = -1000.0f;
    CYU(em + 8u) |= 8u;
    *(u16 *)(em + 0x40u + 0x17Cu) = 1;
    CYF(em + 0x40u + 0x184u) = CYF(em + 0x40u + 0x188u) = 1.0f;
    k->em = em; k->emid = CYU(em + 4u);
}
static void rs_ka_beam_end(RsKano *k)
{
    k->em = 0;                                                               /* the emitter ends itself */
    if (k->snd) ((void (*)(u32))0x001B74C0u)(k->snd);
    k->snd = 0;
}
static void rs_ka_laser(int p)
{
    typedef u32 (*near_t)(u32, u32, u32, float, float);
    typedef u32 (*rx_t)(u32, float, u32);
    RsKano *k = &g_rs_ka[p];
    u32 f = rs_fighter(p), skel = CYU(f + 0x30u), fo = rs_fighter(p ^ 1), os = fo ? CYU(fo + 0x30u) : 0u, pr = CYU(0x005FE9D0u);
    if (!os) return;
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);                      /* the loop anim runs by itself */
    float len = 0.0f, hold = 0.0f;
    int hit = 0;
    CYU(f + 0x1BCu) = 0u;
    k->beat = CYU(0x0061C3F8u);
    rs_bone_pos(skel, 16u, k->from);
    k->to[0] = CYF(skel + 0xA0u) + rs_sinf(CYF(skel + 0xD4u)) * 5.0f;
    k->to[1] = CYF(skel + 0xA8u) + rs_cosf(CYF(skel + 0xD4u)) * 5.0f;
    rs_ka_beam_start(p, skel, "LASERBEAM", 0.1f, 0.05f, 8.0f);
    k->snd = ((u32 (*)(u32))0x001B6F70u)(RS_KA_SND(1u));
    for (float t = 0.0f; t < 80.0f; t += rs_dt()) {
        k->beat = CYU(0x0061C3F8u);
        rs_bone_pos(skel, 16u, k->from);
        if (!hit) {
            float dx = CYF(os + 0xA0u) - CYF(skel + 0xA0u), dz = CYF(os + 0xA8u) - CYF(skel + 0xA8u), d2 = dx * dx + dz * dz;
            int past = 0;                                                    /* close, but beside the beam */
            if (len > 2.0f && d2 < 2.0f && d2 < len * len - 2.0f) {
                float d = rs_sqrtf(d2);
                if (d > 1e-4f && (dx * rs_sinf(CYF(skel + 0xD4u)) + dz * rs_cosf(CYF(skel + 0xD4u))) / d < 0.9f) past = 1;
            }
            if (!past && ((near_t)0x000621A0u)(CYU(CYU(f + 0x10u) + 0x18u), (u32)k->from, skel + 0xD0u, 0.01f, len)) {
                hit = 1;
                ((void (*)(u32, u32))0x000BC4A0u)(1u, p == 0);
                ((void (*)(u32))0x00073AC0u)(0x4206u);
                ((void (*)(u32))0x00073AA0u)(0u);
                ((void (*)(void))0x00071650u)();
                u32 r = ((rx_t)0x0019E8D0u)(0xC1u, 0.12f, 0u);
                if (rs_dbg_special()) printf("[kano] laser contact at tick %.0f, length %.1f: state %u, result %u, victim state %x\n", t, len, CYU(f + 0x1BCu), r, CYU(fo + 0x214u));
            }
        }
        if (hit) {                                                           /* the beam stops at the victim */
            k->to[0] = CYF(os + 0xA0u); k->to[1] = CYF(os + 0xA8u);
            hold += rs_dt();
            if (hold >= 50.0f) break;
        }
        rs_yield(1.0f);
        len += 0.4f * rs_dt(); if (len > 5.0f) len = 5.0f;
    }
    ((void (*)(u32))0x00073AC0u)(0xD202u);
    rs_ka_beam_end(k);
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x0013B4B0u);
    if (!hit) ((void (*)(u32, u32))0x000BC4A0u)(0u, p == 0);
}
static void rs_ka_victim(void)
{
    u32 ctl = CYU(0x005FE9C4u), pr = CYU(0x005FE9D0u);
    if (!ctl || !pr) return;
    u32 rec = CYU(ctl + 0x2Cu);
    rs_voice_group(3u);
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);
    for (float t = 0.0f; t < 100.0f; t += rs_dt()) {
        u32 at = CYU(0x005FE9D4u);
        if (!at || CYU(at + 0x214u) != 0x4206u) break;                       /* beam off, or Kano was hit */
        if (CYU(ctl + 0x2Cu) != rec || CYF(ctl + 0x38u) >= CYF(ctl + 0x40u) - 1.0f) break;
        rs_yield(1.0f);
    }
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x0013B4B0u);
    ((void (*)(void))0x00073BB0u)();
}

/* ---- the organ fatality (DA 0x5D550; waits = frames of FT_kano) ---- */
static int rs_ka_organ(int p, int i, const char *name)
{
    RsOrgan *o = &g_rs_ka[p].org[i];
    if (rs_obj_ok(o->obj, o->oid)) ((void (*)(u32))0x00132980u)(o->obj);
    memset(o, 0, sizeof *o);
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)(name, p, 0x600Eu, 0u);
    if (!obj) { printf("[kano] no %s model in player %d's pack\n", name, p); return 0; }
    ((void (*)(u32))0x00130A10u)(obj);
    o->obj = obj; o->oid = CYU(obj + 4u);
    return 1;
}
static void rs_ka_hold(int p, int i, const char *name, u32 owner, u32 bone)
{
    typedef u32 (*fake_t)(u32, u32, u32, float *, float *, float *, u32, float);
    static float off[3] = { 0.0f, -0.075f, 0.0f };
    if (!rs_ka_organ(p, i, name)) return;
    RsOrgan *o = &g_rs_ka[p].org[i];
    o->m = ((fake_t)0x00079A70u)(o->obj, owner, bone, 0, 0, off, 1u, 0.0f);
    o->mid = o->m ? CYU(o->m + 4u) : 0u;
}
/* let go: a fresh copy of the prop falls from the hand (DA 0x5CB40: gravity 0.004, bounce 0.47) */
static void rs_ka_drop(int p, int i, const char *name, u32 owner, u32 bone, float vx)
{
    float at[3];
    rs_bone_pos(owner, bone, at);
    if (!rs_ka_organ(p, i, name)) return;
    RsOrgan *o = &g_rs_ka[p].org[i];
    memcpy((float *)(o->obj + 0xA0u), at, sizeof at);
    CYU(o->obj + 8u) |= 1u;
    o->fall = 1; o->snd = RS_KA_SND(0x25u);
    o->v[0] = vx; o->v[1] = -0.08f; o->v[2] = 0.0f;
}
static void rs_ka_grab(u32 me, u32 v, u32 vf, u32 pl, u32 hand, float frame, u32 snd)
{
    float h[3];
    rs_cy_voice(vf, 7u);
    rs_snd(RS_KA_SND(snd));
    rs_cy_blood(0x18u, hand, vf, me);
    ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
    rs_cy_wait(frame);
    rs_bone_pos(me, hand, h);                                                /* DA puts the victim where the hand is */
    CYF(v + 0xA0u) = h[0]; CYF(v + 0xA8u) = h[2];
    CYU(v + 8u) |= 1u;
}
/* Fixed fatality camera (DA kano_fatality_cam: 2.892 m from the performer at 5.622 rad from the
 * line between the fighters, 1.645 m up, looking down on both). Runs Deception's own scripted
 * camera (process FUN_00053D20, state 0x621700..) in mode 4 = fixed point; the side is the one the
 * camera is already on. */
static void rs_fat_camera(u32 me, u32 v, float along, float side, float high, float look_along, float look_y)
{
    float dx = CYF(v + 0xA0u) - CYF(me + 0xA0u), dz = CYF(v + 0xA8u) - CYF(me + 0xA8u);
    float l = rs_sqrtf(dx * dx + dz * dz), fl = CYF(0x00620F54u);
    u32 cam = CYU(0x006217F4u);
    if (l < 0.01f || !cam) return;
    float ux = dx / l, uz = dz / l, mx = CYF(me + 0xA0u) + ux * look_along, mz = CYF(me + 0xA8u) + uz * look_along;
    if ((CYF(cam + 0xA0u) - mx) * -uz + (CYF(cam + 0xA8u) - mz) * ux < 0.0f) side = -side;
    ((void (*)(void))0x00052D60u)();
    CYF(0x00621708u) = CYF(me + 0xA0u) + ux * along - uz * side;
    CYF(0x0062170Cu) = fl + high;
    CYF(0x00621710u) = CYF(me + 0xA8u) + uz * along + ux * side;
    CYF(0x00621714u) = mx; CYF(0x00621718u) = fl + look_y; CYF(0x0062171Cu) = mz;
    CYF(0x00621724u) = CYF(0x00621728u) = 0.05f;
    CYU(0x0062172Cu) = me; CYU(0x00621730u) = v;
    CYU(0x00621700u) = 4u; CYU(0x00621704u) = 4u;
    ((void (*)(u32, u32))0x0004EC90u)(0x00053D20u, 1u);
}

/* DA 0x5DE60: Kano's last kick throws the gutted victim on its back (R_Buppercut3 = shared anim
 * slot 85, DA: up 0.1, gravity -0.007). +0xA4 is the pelvis height, so the body lies at floor + 0.16.
 * The anim is stopped just before its end: a victim whose anim runs out stands up again. */
static void rs_ka_collapse(u32 me, u32 v, u32 vc)
{
    u32 r = ((u32 (*)(u32))0x001A05D0u)(0x64u + 85u);
    float y0 = CYF(v + 0xA4u), vy = 0.1f;
    if (!r) return;
    ((void (*)(u32, u32, u32))0x000FA7C0u)(vc, r, 3u);
    CYF(vc + 0x44u) = 1.0f;
    CYF(vc + 0x64u) = 0.0f;                                                  /* the flight is done here, not by the anim */
    CYU(v + 8u) &= ~0x300u;
    rs_fat_camera(me, v, 2.4f, 3.6f, 1.9f, 1.9f, 0.6f);
    int landed = 0;
    float yaw = CYF(v + 0xD4u), x = CYF(v + 0xA0u), y = y0, z = CYF(v + 0xA8u), low = CYF(0x00620F54u) + 0.16f;
    for (int i = 0; i < 200; i++) {
        float k = rs_dt();
        if (!landed) {
            vy -= 0.007f * k;
            y += vy * k;
            x -= rs_sinf(yaw) * 0.045f * k;
            z -= rs_cosf(yaw) * 0.045f * k;
            if (y <= low) {
                y = low; landed = 1;
                rs_snd(RS_KA_SND(0x26u));
                ((void (*)(u32, float))0x00050510u)(2u, 0.02f);
                CYF(vc + 0x44u) = 2.0f;
            }
        }
        CYF(v + 0xA0u) = x; CYF(v + 0xA4u) = y; CYF(v + 0xA8u) = z;
        CYF(v + 0xB0u) = CYF(v + 0xB4u) = CYF(v + 0xB8u) = 0.0f;
        CYU(v + 8u) |= 1u;
        if (CYF(vc + 0x38u) >= CYF(vc + 0x40u) - 3.0f) { CYF(vc + 0x44u) = 0.0f; if (landed) break; }
        rs_yield(1.0f);
    }
    if (rs_dbg_special()) printf("[kano] collapse: %d mm from Kano, frame %d of %d, y %d mm (start %d)\n", (int)(rs_sqrtf((CYF(v + 0xA0u) - CYF(me + 0xA0u)) * (CYF(v + 0xA0u) - CYF(me + 0xA0u)) + (CYF(v + 0xA8u) - CYF(me + 0xA8u)) * (CYF(v + 0xA8u) - CYF(me + 0xA8u))) * 1000), (int)CYF(vc + 0x38u), (int)CYF(vc + 0x40u), (int)(CYF(v + 0xA4u) * 1000), (int)(y0 * 1000));
}

static void rs_ka_fatality(int p, u32 anim2, u32 anim3)
{
    typedef void (*set_t)(u32, u32, u32);
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u;
    if (!me || !v || !vf || !vc) return;
    u32 r2 = ((u32 (*)(u32))0x001A05D0u)(anim2), r3 = ((u32 (*)(u32))0x001A05D0u)(anim3);
    float yaw = CYF(me + 0xD4u);
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + rs_sinf(yaw) * 1.7f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + rs_cosf(yaw) * 1.7f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 2.28f, 1.78f, 1.645f, 0.85f, 1.0f);
    int mir = (CYU(me + 8u) >> 17) & 1u;
    u32 h1 = mir ? 0x24u : 0x25u, h2 = mir ? 0x25u : 0x24u;
    if (!rs_bone(me, h1) || !rs_bone(me, h2)) { h1 = mir ? 0x18u : 0x19u; h2 = mir ? 0x19u : 0x18u; }
    if (rs_dbg_special()) printf("[kano] fatality: victim %x, mirrored %d, hand bones %u %u, anims %x %x\n", v, mir, h1, h2, r2, r3);
    CYF(vc + 0x44u) = 0.0f;                                                  /* the victim's anim starts at frame 35 */
    rs_cy_wait(35.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_cy_wait(49.0f);
    rs_ka_grab(me, v, vf, pl, h1, 54.0f, 0x20u);
    rs_cy_wait(87.0f);
    rs_snd(RS_KA_SND(0x21u));
    rs_cy_blood(0x18u, h1, vf, me); rs_cy_blood(1u, 6u, vf, v);
    rs_ka_hold(p, 0, "ORGAN1", me, h1);
    rs_cy_wait(130.0f);
    rs_cy_blood(1u, 6u, vf, v);
    rs_cy_wait(200.0f);
    if (r2) ((set_t)0x000FA7C0u)(vc, r2, 3u);
    rs_cy_wait(201.0f);
    rs_ka_grab(me, v, vf, pl, h2, 206.0f, 0x20u);
    rs_cy_wait(248.0f);
    rs_snd(RS_KA_SND(0x22u));
    rs_cy_blood(0x18u, h2, vf, me); rs_cy_blood(1u, 6u, vf, v);
    rs_ka_hold(p, 1, "ORGAN2", me, h2);
    rs_cy_wait(311.0f);
    rs_cy_blood(1u, h1, vf, me); rs_cy_blood(1u, h2, vf, me);
    rs_cy_wait(362.0f);
    rs_ka_drop(p, 0, "ORGAN1", me, h1, -0.01f);
    rs_ka_drop(p, 1, "ORGAN2", me, h2, -0.01f);
    rs_cy_wait(431.0f);
    if (r3) ((set_t)0x000FA7C0u)(vc, r3, 3u);
    rs_cy_wait(437.0f);
    rs_ka_grab(me, v, vf, pl, h1, 440.0f, 0x23u);
    rs_cy_wait(482.0f);
    rs_snd(RS_KA_SND(0x24u));
    rs_cy_blood(0x18u, h1, vf, me); rs_cy_blood(0x18u, h2, vf, me); rs_cy_blood(0x18u, 6u, vf, v);
    ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
    rs_ka_hold(p, 2, "ORGAN2", me, h1);
    rs_ka_hold(p, 3, "ORGAN3", me, h2);
    rs_cy_wait(509.0f);
    rs_cy_blood(0x18u, 6u, vf, v);
    rs_cy_wait(601.0f);
    rs_cy_voice(vf, 2u);
    rs_ka_collapse(me, v, vc);
    rs_cy_wait(705.0f);
    rs_cy_blood(1u, h1, vf, me); rs_cy_blood(1u, h2, vf, me);
    rs_ka_drop(p, 2, "ORGAN2", me, h1, 0.01f);
    rs_ka_drop(p, 3, "ORGAN3", me, h2, 0.01f);
    rs_cy_wait(813.0f);
}

static void rs_nat_da_kano(void)
{
    u32 *a = (u32 *)(CYU(0x005FF46Cu) + 4u);
    int p = rs_cur_player_any();
    if (p < 0) return;
    if (rs_dbg_special()) printf("[kano] player %d op 0x%x\n", p, a[0]);
    switch (a[0]) {
    case 0: rs_ka_eye(p); break;
    case 1: rs_ka_laser(p); break;
    case 2: if (CYU(rs_fighter(p) + 0x1BCu) == 0u) rs_yield(20.0f); break;
    case 3: rs_ka_victim(); break;
    case 0x10: rs_ka_fatality(p, a[1], a[2]); break;
    }
}
/* per frame: a beam whose move was interrupted, falling organs */
static void rs_kano_tick(void)
{
    float k = rs_dt(), floor = CYF(0x00620F54u);
    for (int p = 0; p < 2; p++) {
        RsKano *c = &g_rs_ka[p];
        if (c->snd && CYU(0x0061C3F8u) - c->beat > 4u) rs_ka_beam_end(c);
        for (int i = 0; i < 4; i++) {
            RsOrgan *o = &c->org[i];
            if (!o->fall) continue;
            if (!rs_obj_ok(o->obj, o->oid)) { o->fall = 0; continue; }
            float *pos = (float *)(o->obj + 0xA0u);
            o->v[1] -= 0.004f * k;
            for (int j = 0; j < 3; j++) pos[j] += o->v[j] * k;
            o->ang[0] += 0.03f * k; o->ang[1] -= 0.02f * k;
            if (pos[1] < floor + 0.1f && o->v[1] < 0.0f) {
                pos[1] = floor + 0.1f;
                if (o->snd) rs_snd(o->snd);
                o->v[0] *= 0.47f; o->v[2] *= 0.47f; o->v[1] = 0.08f;
                for (int j = 0; j <= o->n; j++) o->v[1] *= 0.47f;
                o->n++;
                if (o->v[1] < 0.01f) o->fall = 0;
            }
            CYU(o->obj + 8u) |= 1u;
            ((void (*)(u32, float, float, float))0x000403B0u)(o->obj, o->ang[0], o->ang[1], 0.0f);
        }
    }
}

/* ---- MKDA Mokap / Blaze: the shared fireball and charge punch -> native 50 = _da_fire(op, sound) ----
 * Both use DA's scripts torch_zap / torch_propell (misc_anims_list); the engine parts were DA n135 0x1E
 * (0x141BE0: projectile from the hand, 0.2 m a tick, 120 ticks, reaction 0xC0 = MKD 0xDD, damage 0.1)
 * and n107 0x23 (0x52420: 20 ticks of strike test, reaction 8, damage 0.15, block 4). The fire is DA's
 * five emitters: glow (0x141CE0), trail (0x8DD60), embers (0x8F730), and at the victim the burst
 * (0x8E6E0) and sparks (0x8EF30); textures FB_FLAME (4x4 flipbook) and FB_GLOW from the DA file. */
typedef struct { u32 em, eid, obj, oid, vic; int kind, n, cap, done; float left, t, last[3], vel[3]; RsKlapP *q; } RsFireE;
static RsFireE g_rs_fire[2][5];
static const int g_rs_fire_cap[5] = { 1, 22, 120, 10, 20 };
static float rs_fire_emit(void)
{
    static const float rate[5] = { 1.0f, 1.0f, 1.5f, 1.0f, 2.0f };
    u32 em = CYU(0x005FF3F4u);
    RsFireE *e = 0;
    for (int i = 0; i < 10; i++)
        if (em && g_rs_fire[i / 5][i % 5].em == em && g_rs_fire[i / 5][i % 5].eid == CYU(em + 4u)) e = &g_rs_fire[i / 5][i % 5];
    if (!e) return -1.0f;
    float k = rs_dt();
    int live = rs_obj_ok(e->obj, e->oid);
    if (live) { memcpy(e->last, (void *)(e->obj + 0xA0u), 12); memcpy(e->vel, (void *)(e->obj + 0xB0u), 12); }
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        q->age += k;
        if (e->kind == 0) { if (!live) { e->n = 0; break; } memcpy(q->p, e->last, 12); continue; }
        if (e->kind == 2) q->alpha -= 4.0f * k;
        if (e->kind == 2 ? q->alpha < 15.0f : q->age >= 16.0f) { *q = e->q[--e->n]; i--; continue; }
        if (e->kind == 1) { if (!live) q->size = 0.7f; else if (q->size > 0.2f) q->size -= 0.01f * k; }
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
    }
    int add = 0;
    if (e->kind < 3) {
        if (live) add = e->kind == 0 ? (e->n == 0) : e->kind == 1 ? 1 : 3;
    } else if (!live && !e->done) {
        /* the projectile is gone: at the victim it burst, elsewhere it just went out */
        float dx = CYF(e->vic + 0xA0u) - e->last[0], dz = CYF(e->vic + 0xA8u) - e->last[2];
        if (e->t == 0.0f && dx * dx + dz * dz > 1.5f * 1.5f) { e->em = 0; return -1.0f; }
        if (e->t == 0.0f) { e->last[0] += dx; e->last[2] += dz; }
        add = e->kind == 3 ? 1 : 20;
        e->t += k;
        if (e->kind == 4 || e->t >= 10.0f) e->done = 1;
    }
    while (add-- > 0 && e->n < e->cap) {
        RsKlapP *q = &e->q[e->n++];
        memset(q, 0, sizeof *q);
        memcpy(q->p, e->last, 12);
        q->alpha = e->kind == 0 ? 255.0f : 170.0f;
        switch (e->kind) {
        case 0: q->size = 0.8f; break;
        case 1: q->size = 0.4f; break;
        case 2: for (int j = 0; j < 3; j++) { q->p[j] += rs_klap_rnd(0.08f) - 1.5f * e->vel[j]; q->v[j] = rs_klap_rnd(0.025f); }
                q->size = 0.18f + rs_klap_rnd(0.06f); break;
        case 3: for (int j = 0; j < 3; j++) q->p[j] += rs_klap_rnd(0.5f);
                q->size = 1.05f + rs_klap_rnd(0.15f); break;
        case 4: for (int j = 0; j < 3; j++) { q->p[j] += rs_klap_rnd(0.5f); q->v[j] = rs_klap_rnd(0.15f); }
                q->size = 0.15f + rs_klap_rnd(0.05f); break;
        }
    }
    u32 stride = CYU(em + 0xF4u);
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = e->kind ? rs_prt_prop(em, 0x104u) : 0;
    if (!pos || !col || !siz || (e->kind && !uv) || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = (u32)(q->age / rate[e->kind]) & 15u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = 0x00FFFFFFu | ((u32)q->alpha << 24);
        *(float *)(siz + o) = q->size;
        if (uv) { ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f; ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f; }
    }
    CYU(em + 0x94u) = (u32)e->n;
    e->left -= k;
    if (e->left <= 0.0f || (!live && e->n == 0 && (e->kind < 3 || e->done))) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static void rs_fire_zap(int p)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    u32 f = rs_fighter(p), skel = CYU(f + 0x30u), fo = rs_fighter(p ^ 1), os = fo ? CYU(fo + 0x30u) : 0u;
    if (!os) return;
    off[0] = off[1] = off[2] = 0.0f;
    u32 obj = ((start_t)0x00176D50u)(((CYU(skel + 8u) >> 17) & 1u) ? 0x19u : 0x18u, 0u, 0, 0.2f, 10.0f, off);
    u32 proj = CYU(0x00471AF4u);
    if (!obj || !proj) { printf("[fire] projectile not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xDDu, 0.1f, 0u);
    if (rs_dbg_special()) printf("[fire] thrown by player %d: obj %x radius %.2f ticks %.0f speed %.3f %.3f %.3f\n", p, obj, CYF(proj + 0x50u), CYF(proj + 0x30u), CYF(obj + 0xB0u), CYF(obj + 0xB4u), CYF(obj + 0xB8u));
    for (int i = 0; i < 5; i++) {
        RsFireE *e = &g_rs_fire[p][i];
        RsKlapP *q = e->q ? e->q : (RsKlapP *)game_alloc((u32)g_rs_fire_cap[i] * sizeof(RsKlapP), 16u);
        memset(e, 0, sizeof *e);
        e->q = q;
        if (!q) continue;
        u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), i ? "FB_FLAME" : "FB_GLOW");
        if (!tex) { printf("[fire] no %s texture for player %d\n", i ? "FB_FLAME" : "FB_GLOW", p); continue; }
        u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, (u32)g_rs_fire_cap[i], i ? 0x132u : 0x32u, 0, 0, 0x501Au, (void *)rs_fire_emit, &em);
        if (!pr || !em) { printf("[fire] emitter %d failed\n", i); continue; }
        ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
        ((void (*)(u32, u32, u32))0x00138F10u)(em, skel, 0u);
        ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
        CYF(em + 0x28u) = -1000.0f;
        CYU(em + 8u) |= 8u;
        if (i) {
            *(u16 *)(em + 0x40u + 0x17Cu) = 1;
            CYF(em + 0x40u + 0x184u) = 0.25f;
            CYF(em + 0x40u + 0x188u) = 0.25f;
        }
        e->em = em; e->eid = CYU(em + 4u);
        e->obj = obj; e->oid = CYU(obj + 4u); e->vic = os;
        e->kind = i; e->cap = g_rs_fire_cap[i]; e->left = 300.0f;
        memcpy(e->last, (void *)(obj + 0xA0u), 12);
    }
}
static void rs_fire_charge(int p)
{
    u32 f = rs_fighter(p), skel = CYU(f + 0x30u);
    float pos[3];
    CYU(f + 0x1BCu) = 0u;
    for (float t = 0.0f; t < 20.0f; t += rs_dt()) {
        rs_bone_pos(skel, 6u, pos);
        if (((u32 (*)(u32, u32, u32, float, float))0x000621A0u)(CYU(CYU(f + 0x10u) + 0x18u), (u32)pos, skel + 0xD0u, 0.3f, 1.0f)) {
            ((void (*)(u32, u32))0x000BC4A0u)(1u, p == 0);
            ((void (*)(void))0x00071650u)();
            u32 r = ((u32 (*)(u32, float, u32))0x0019E8D0u)(8u, 0.15f, 4u);
            if (rs_dbg_special()) printf("[fire] charge contact at tick %.0f, result %u\n", t, r);
            rs_yield(8.0f);
            return;
        }
        rs_yield(1.0f);
    }
    ((void (*)(u32, u32))0x000BC4A0u)(0u, p == 0);
}
static void rs_bl_on(int p);
static void cl_tick(void);
static void rs_nat_da_fire(void)
{
    u32 *a = (u32 *)(CYU(0x005FF46Cu) + 4u);
    int p = rs_cur_player_any();
    if (p < 0) return;
    if (a[0] == 0u) rs_fire_zap(p); else if (a[0] == 2u) rs_bl_on(p); else rs_fire_charge(p);
}

/* ---- MKDA Hsu Hao's fatality (DA engine routine 0x5F260 -> native 52, tools/mkda/khan_moves.py) ----
 * `_da_khan(op, ...)`:
 *   0     the implant on his chest (DA 0x100390), from the startup scripts
 *   0x10  the fatality: args = his loop and out anims, the victim's loop, fall, crawl and die anims
 * DA had a second copy of the victim's body for the lower half. Here the upper body is Deception's
 * severed limb 14 with an anim controller of its own (as Kabal's cut in two, FUN_0015C470), and the
 * victim object keeps pelvis and legs. Sounds: 0x7800 + event of c_kahn (10 laser, 11 cut). */
#define RS_KH_SND(e) (0x7800u + (e))
static struct { u32 obj, oid; } g_rs_kh_ring[2];

static void rs_kh_ring(int p)
{
    typedef u32 (*load_t)(const char *, int, u32, u32);
    typedef u32 (*bones_t)(u32, u32 *);
    typedef u32 (*match_t)(u32, u32, u32, u32, float);
    static u32 none[2] = { 0, 0 };
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel || rs_obj_ok(g_rs_kh_ring[p].obj, g_rs_kh_ring[p].oid)) return;
    u32 obj = ((load_t)0x00023CC0u)("CHESTRING", p, 0x5007u, 0u);
    if (!obj) { printf("[khan] no CHESTRING model in player %d's pack\n", p); return; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((bones_t)0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return; }
    u32 m = ((match_t)0x000FFA10u)(skel, 9u, obj, 0u, 0.0f);
    if (m) CYU(m + 8u) |= 2u;
    g_rs_kh_ring[p].obj = obj; g_rs_kh_ring[p].oid = CYU(obj + 4u);
    if (rs_dbg_special()) printf("[khan] P%d implant: object %x, matcher %x\n", p + 1, obj, m);
}

/* the burning waist: smoke (DA row 0x21, 8 sprites a tick for 32 ticks) and small sparks (row 0x23),
 * from 16 points around the victim */
typedef struct { u32 em, eid; int kind, n, cap, on; float left; RsKlapP *q; } RsBurnE;
static RsBurnE g_rs_burn[2];
static u32 g_rs_burn_at, g_rs_burn_bone;                 /* object + bone slot that burns */
static float rs_burn_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsBurnE *e = 0;
    for (int i = 0; i < 2; i++) if (em && g_rs_burn[i].em == em && g_rs_burn[i].eid == CYU(em + 4u)) e = &g_rs_burn[i];
    if (!e) return -1.0f;
    float k = rs_dt(), life = e->kind ? 16.0f : 32.0f, org[3];
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        q->age += k;
        if (q->age >= life) { *q = e->q[--e->n]; i--; continue; }
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        q->p[1] += (e->kind ? 0.001f : 0.0025f) * q->age * 0.5f * k;
    }
    e->left -= k;
    if (e->left <= 0.0f) e->on = 0;
    if (e->on) {
        rs_bone_pos(g_rs_burn_at, g_rs_burn_bone, org);
        for (int c = e->kind ? 1 : 8; c > 0 && e->n < e->cap; c--) {
            RsKlapP *q = &e->q[e->n++];
            float a = rs_klap_rnd(3.1415927f), s = rs_sinf(a), o = rs_cosf(a);
            q->p[0] = org[0] + s * 0.16f + rs_klap_rnd(0.02f);
            q->p[1] = org[1] + 0.05f + rs_klap_rnd(0.02f);
            q->p[2] = org[2] + o * 0.16f + rs_klap_rnd(0.02f);
            q->v[0] = s * 0.004f + rs_klap_rnd(0.005f);
            q->v[1] = 0.01f + rs_klap_rnd(0.01f);
            q->v[2] = o * 0.004f + rs_klap_rnd(0.005f);
            q->size = e->kind ? 0.08f : 0.4f; q->alpha = e->kind ? 255.0f : 110.0f; q->age = 0.0f;
        }
    }
    u32 stride = CYU(em + 0xF4u);
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = (u32)(q->age * 16.0f / life) & 15u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = 0x00FFFFFFu | ((u32)(q->alpha * (1.0f - q->age / life)) << 24);
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f; ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!e->on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static void rs_burn_start(u32 skel, u32 v, u32 bone)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    static const char *const name[2] = { "KHANSMOKE", "KHANSEAR" };
    static const int cap[2] = { 260, 25 };
    g_rs_burn_at = v; g_rs_burn_bone = bone;
    for (int i = 0; i < 2; i++) {
        RsBurnE *e = &g_rs_burn[i];
        RsKlapP *q = e->q ? e->q : (RsKlapP *)game_alloc((u32)cap[i] * sizeof(RsKlapP), 16u);
        memset(e, 0, sizeof *e);
        e->q = q;
        u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), name[i]);
        if (!q || !tex) { printf("[khan] no %s\n", name[i]); continue; }
        u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, (u32)cap[i], 0x132u, 0, 0, 0x501Au, (void *)rs_burn_emit, &em);
        if (!pr || !em) continue;
        ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
        ((void (*)(u32, u32, u32))0x00138F10u)(em, skel, 0u);
        ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
        CYF(em + 0x28u) = -1000.0f;
        CYU(em + 8u) |= 8u;
        *(u16 *)(em + 0x40u + 0x17Cu) = 1;
        CYF(em + 0x40u + 0x184u) = CYF(em + 0x40u + 0x188u) = 0.25f;
        e->em = em; e->eid = CYU(em + 4u); e->kind = i; e->cap = cap[i]; e->on = 1; e->left = 900.0f;
    }
}

/* the upper body as a severed limb with its own anim controller (FUN_0015C470) */
static u32 rs_kh_upper(u32 pl, u32 v, u32 vf, u32 anim, float rate, u32 *obj)
{
    typedef u32 (*new_t)(u32, u32, u32 *, u32);
    u32 c = 0, pr = ((new_t)0x000FA610u)(0x9012u, 0x000FF680u, &c, 0u);
    *obj = 0;
    if (!pr || !c) return 0;
    u32 l = ((u32 (*)(u32, u32, u32, u32))0x00130EE0u)(v, 14u, 0u, 1u);
    if (!l) { if (CYU(pr + 4u)) ((void (*)(u32))CYU(CYU(pr) + 0x10u))(pr); return 0; }
    if (!CYU(CYU(l + 0x48u) + 4u * CYU(l + 0x50u))) {                        /* nothing was cut off */
        printf("[khan] the victim has no upper body limb\n");
        if (CYU(pr + 4u)) ((void (*)(u32))CYU(CYU(pr) + 0x10u))(pr);
        return 0;
    }
    CYU(l + 8u) |= 0x100u;
    ((void (*)(u32))0x00130AB0u)(l);
    CYU(l + 0x2Cu) = CYU(v + 0x2Cu);
    CYU(c + 0x10u) = l; CYU(c + 0x14u) = CYU(l + 4u);
    CYU(vf + 0x124u + 14u * 8u) = l; CYU(vf + 0x128u + 14u * 8u) = CYU(l + 4u);
    CYU(l + 0x6Cu) = CYU(v + 0x6Cu); CYU(l + 0x70u) = CYU(v + 0x70u);
    CYU(l + 8u) &= ~0x20000000u;
    ((void (*)(u32, u32, float))0x000FB160u)(c, 0u, 1.0f);
    ((void (*)(u32, u32, u32))0x000FA7C0u)(c, anim, 3u);
    CYF(c + 0x44u) = rate;
    *obj = l;
    return c;
}
static void rs_kh_puddle(u32 vf, u32 obj, u32 bone)
{
    typedef void (*fx_t)(const char *, u32, float *);
    float at[4];
    rs_bone_pos(obj, bone, at);
    at[1] = CYF(0x00620F54u) + CYF(0x00381650u);
    ((fx_t)0x0004DB70u)("blpuddle2", vf, at);
}
static void rs_kh_log(const char *t, u32 l, u32 c)
{
    if (!rs_dbg_special()) return;
    float b[3];
    rs_bone_pos(l, 3u, b);
    printf("[khan] %s: frame %d of %d, object %d %d %d mm, spine %d %d %d mm, flags %x\n", t, (int)CYF(c + 0x38u), (int)CYF(c + 0x40u), (int)(CYF(l + 0xA0u) * 1000), (int)(CYF(l + 0xA4u) * 1000), (int)(CYF(l + 0xA8u) * 1000), (int)(b[0] * 1000), (int)(b[1] * 1000), (int)(b[2] * 1000), CYU(l + 8u));
}
/* wait until controller c (of the piece) reaches a frame */
static void rs_kh_until(u32 c, float frame)
{
    float end = CYF(c + 0x40u) - 2.0f;
    if (frame > end) frame = end;
    for (int i = 0; i < 1200 && CYF(c + 0x38u) < frame; i++) rs_yield(1.0f);
}

static void rs_kh_fatality(int p, u32 *a)
{
    typedef void (*set_t)(u32, u32, u32);
    typedef u32 (*rec_t)(u32);
    typedef void (*shake_t)(u32, float);
    typedef u32 (*fake_t)(u32, u32, u32, float *, float *, float *, u32, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static float zero[3], dl[3] = { 0.3f, 0.5f, 0.0f }, dr[3] = { -0.3f, 0.5f, 0.0f }, cap_off[3] = { 0.0f, -0.19f, 0.0f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[6];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 6; i++) {
        r[i] = ((rec_t)0x001A05D0u)(a[1 + i]);
        if (!r[i]) { printf("[khan] fatality anim 0x%x missing\n", a[1 + i]); return; }
    }
    RsKano *k = &g_rs_ka[p];
    float yaw = CYF(me + 0xD4u);
    /* the upper body ends 5.4 m in front of him: keep that inside the arena */
    float out = CYF(me + 0xA0u) * rs_sinf(yaw) + CYF(me + 0xA8u) * rs_cosf(yaw) + 5.4f - 6.0f;
    if (out > 0.0f) {
        if (out > 5.0f) out = 5.0f;
        CYF(me + 0xA0u) -= rs_sinf(yaw) * out; CYF(me + 0xA8u) -= rs_cosf(yaw) * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + rs_sinf(yaw) * 2.25f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + rs_cosf(yaw) * 2.25f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 3.766f, 2.205f, 1.196f, 1.95f, 1.1f);
    if (rs_dbg_special()) printf("[khan] fatality: me %x victim %x\n", me, v);
    /* he bares his chest */
    CYF(mc + 0x44u) = 0.5f; CYF(vc + 0x44u) = 0.25f;
    rs_cy_wait(24.0f);
    CYF(vc + 0x44u) = 0.75f;
    /* the laser: until the victim's anim is through */
    ((set_t)0x000FA7C0u)(mc, r[0], 0u);
    CYF(mc + 0x44u) = 1.0f;
    k->snd = ((u32 (*)(u32))0x001B6F70u)(RS_KH_SND(10u));
    k->beat = CYU(0x0061C3F8u);
    rs_bone_pos(me, 9u, k->from);
    k->to[0] = CYF(v + 0xA0u); k->to[1] = CYF(v + 0xA8u);
    rs_ka_beam_start(p, me, "KHANBEAM", 0.4f, -0.08f, 3.0f);
    int burn = 0;
    float held = 0.0f;
    for (int i = 0; i < 1200; i++) {
        float b[3];
        k->beat = CYU(0x0061C3F8u);
        rs_bone_pos(me, 9u, k->from);
        rs_bone_pos(v, 0u, b);
        k->to[0] = b[0]; k->to[1] = b[2];
        if (!burn && CYF(vc + 0x38u) >= 20.0f) { burn = 1; rs_cy_voice(vf, 7u); rs_burn_start(me, v, 3u); }
        if (burn == 1 && CYF(vc + 0x38u) >= 164.0f) {
            burn = 2;
            ((set_t)0x000FA7C0u)(vc, r[2], 0u);
            CYF(vc + 0x44u) = 1.0f;
        }
        if (burn == 2) { held += rs_dt(); if (held >= 10.0f) break; }
        rs_yield(1.0f);
    }
    /* cut in two: the legs stay as they are, the upper body falls */
    CYF(vc + 0x44u) = 0.0f;
    CYU(v + 8u) &= ~0x300u;
    u32 l = 0, c = rs_kh_upper(pl, v, vf, r[3], 0.4f, &l);
    if (rs_dbg_special()) printf("[khan] upper body: object %x controller %x\n", l, c);
    ((void (*)(u32, u32, u32))0x00131F70u)(v, 14u, 0u);
    ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 1u, zero, dl);
    rs_ka_beam_end(k);
    rs_snd(RS_KH_SND(11u));
    ((set_t)0x000FA7C0u)(mc, r[1], 3u);
    CYF(mc + 0x44u) = 1.0f;
    if (!c) { rs_yield(120.0f); return; }
    CYU(l + 8u) &= ~0x300u;
    g_rs_burn_at = l; g_rs_burn_bone = 3u;
    if (rs_ka_organ(p, 0, "GORECAP")) ((fake_t)0x00079A70u)(k->org[0].obj, l, 3u, 0, 0, cap_off, 1u, 0.0f);
    rs_kh_log("falls", l, c);
    rs_kh_until(c, 4.0f);
    ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 2u, zero, dr);
    rs_kh_until(c, 18.0f);
    rs_sfx_group(1u);
    ((shake_t)0x00050510u)(2u, 0.02f);
    g_rs_burn[0].on = g_rs_burn[1].on = 0;
    CYF(c + 0x44u) = 0.7f;
    rs_kh_puddle(vf, l, 3u);
    rs_fat_camera(me, v, 5.2f, 4.3f, 1.4f, 4.1f, 0.5f);                      /* follow it: legs and crawling torso */
    rs_kh_log("lands", l, c);
    rs_kh_until(c, 37.0f);
    ((shake_t)0x00050510u)(2u, 0.02f);
    rs_kh_until(c, 40.0f);
    rs_kh_puddle(vf, l, 3u);
    rs_kh_until(c, 9999.0f);
    /* crawls away */
    ((set_t)0x000FA7C0u)(c, r[4], 3u);
    CYF(c + 0x44u) = 1.0f;
    rs_kh_log("crawls", l, c);
    for (float fr = 30.0f; fr < CYF(c + 0x40u) - 2.0f; fr += 30.0f) { rs_kh_until(c, fr); rs_kh_puddle(vf, l, 3u); }
    rs_kh_until(c, 9999.0f);
    ((set_t)0x000FA7C0u)(c, r[5], 3u);
    CYF(c + 0x44u) = 1.0f;
    rs_kh_log("dies", l, c);
    rs_kh_until(c, 9999.0f);
    CYF(c + 0x44u) = 0.0f;
    rs_kh_log("end", l, c);
    rs_yield(60.0f);
}
static void rs_jx_fatality(int p, u32 *a);
static void rs_hat_wear(int p);
static void rs_hat_hand(int p);
static void rs_hat_throw(int p);
static void rs_kl_fatality(int p, u32 *a);
static void rs_skull_throw(int p, u32 anim);
static void rs_qc_fatality(int p, u32 *a);
static void rs_cg_throw(int p);
static void rs_cg_trail(int p, int hand);
static void rs_cg_fatality(int p, u32 *a);
static void rs_sn_kiss(int p);
static void rs_sn_kick(int p);
static void rs_sn_fatality(int p, u32 *a);
static void rs_nt_spit(int p);
static void rs_nt_fatality(int p, u32 *a);
static void rs_sh_hold(int p);
static void rs_sh_arc(int p, float len);
static void rs_sh_straight(int p);
static void rs_sh_soul(int p);
static void rs_sh_stolen(int p);
static void rs_sh_fatality(int p, u32 *a);
static void rs_fr_ice(int p);
static void rs_classic(int p, u32 *a);
static void rs_mka(u32 *a);
static void rs_fr_fatality(int p, u32 *a);
static void rs_kt_lift(int p, u32 out);
static void rs_kt_fan(int p);
static void rs_kt_float(int p, float ticks);
static void rs_kt_fatality(int p, u32 *a);
static void rs_bz_teleport(int p);
static void rs_dr_flies(int p);
static void rs_dr_fatality(int p, u32 *a);
static void rs_jx_gun(int p, int hand);
static void rs_jx_fire(int p);
static void rs_jx_rows(int p, u32 close, u32 far);
static void rs_jx_wave(int p);
static void rs_jx_glow(int p);
static void mp_aim(void);
/* native 52 op 0xF0 (any fatality script, e.g. tools/editor/custom_fatality.py): rs_fat_camera with the
 * numbers given as float words: along (towards the victim), side, height, look point along, look height,
 * [glide rate 0..1, 0 = 0.05]. The side is the one the camera is already on. */
static void rs_custom_cam(int p, const u32 *a)
{
    u32 f = rs_fighter(p), g = rs_fighter(1 - p), me, v;
    float x[6];
    memcpy(x, a + 1, sizeof x);
    printf("[fatcam] player %d: %.2f %.2f %.2f look %.2f %.2f\n", p, x[0], x[1], x[2], x[3], x[4]);
    if (!f || !g || !(me = CYU(f + 0x30u)) || !(v = CYU(g + 0x30u))) return;
    rs_fat_camera(me, v, x[0], x[1], x[2], x[3], x[4]);
    if (x[5] > 0.0f && x[5] <= 1.0f) CYF(0x00621724u) = CYF(0x00621728u) = x[5];
}

/* native 52 op 0xF2 (2-person fatalities, tools/editor/custom_fatality.py --paired): right after the 'in' pair
 * (n34 / n35) put the victim `dist` metres straight in front of the performer, facing him, with the performer's
 * mirroring (a 2-person clip is made for both unmirrored, or both mirrored = the whole scene mirrored). The game's
 * own 2-player start puts him 1.32 m away and 0.1 m aside with the opposite mirroring, and an anim's root motion
 * is relative to where it starts, so the two halves would not meet. Args: f32 dist. */
static void rs_paired_place(int p, const u32 *a)
{
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu);
    float dist;
    memcpy(&dist, a + 1, 4);
    (void)p;
    if (!me || !v || dist <= 0.0f || dist > 5.0f) return;
    float yaw = CYF(me + 0xD4u);
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + rs_sinf(yaw) * dist;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + rs_cosf(yaw) * dist;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    if ((CYU(me + 8u) ^ CYU(v + 8u)) & 0x20000u) CYU(v + 8u) ^= 0x20000u;
    CYU(v + 8u) |= 9u;
    CYU(me + 8u) |= 1u;
    /* args 2 / 3 (tools from Dec 31): the clip's frame-0 root (pelvis) height of the victim / performer, m above
     * the floor. The game starts each body at its current height and only adds the root track's changes from
     * frame 0, so a clip starting with the victim on the floor (lying, gets up, then the move) had
     * it ~0.9 m up in the air all through. */
    u32 argc = a[-1] & 0xFFFFu;
    float floor_y = CYF(0x00620F54u), h;
    if (argc >= 3u) { memcpy(&h, a + 2, 4); if (h > -1.0f && h < 4.0f) CYF(v + 0xA4u) = floor_y + h; }
    if (argc >= 4u) { memcpy(&h, a + 3, 4); if (h > -1.0f && h < 4.0f) CYF(me + 0xA4u) = floor_y + h; }
    if (rs_dbg_special()) printf("[fatality] victim placed %.2f m in front (mirror %u), heights %.3f / %.3f\n", dist,
                                 (CYU(me + 8u) >> 17) & 1u, CYF(v + 0xA4u), CYF(me + 0xA4u));
}

/* native 52 op 0xF3 (custom grabs, tools/editor/custom_grab.py): a throw whose 2-person animation comes from a
 * glTF clip. Mode 0 (performer, right after the grab connects) puts the opponent `dist` m straight in front, facing
 * him, with the performer's mirroring (as op 0xF2, but from the player records: a throw has no fatality participant
 * block), and takes floor contact (object +8 bits 0x100 / 0x200) off both so lifts stay up. Mode 1 (each fighter at
 * the end of its half) gives the current fighter its floor contact back. Args: mode, f32 dist. */
extern u32 g_ps_frame_counter;
static u32 g_grab_bits[2], g_grab_coll[2], g_grab_on, g_grab_until;
static void rs_grab_restore(void)
{
    for (int k = 0; k < 2; k++) { u32 cb = CYU(k ? 0x00621048u : 0x00620FDCu); if (cb) CYU(cb + 0x8CD0u) = g_grab_coll[k]; }
    g_grab_on = 0;
}
static void rs_grab_place(int p, const u32 *a)
{
    if (p < 0) return;
    u32 fm = rs_fighter(p), fv = rs_fighter(1 - p);
    u32 me = fm ? CYU(fm + 0x30u) : 0u, v = fv ? CYU(fv + 0x30u) : 0u;
    if (a[1] == 1u) {
        if (me) CYU(me + 8u) = (CYU(me + 8u) & ~0x300u) | g_grab_bits[p];
        if (g_grab_on == (u32)p + 1u) rs_grab_restore();      /* the thrower's end: body push back on */
        if (rs_dbg_special()) printf("[grab] player %d floor contact back\n", p);
        return;
    }
    float dist;
    memcpy(&dist, a + 2, 4);
    if (!me || !v || dist <= 0.0f || dist > 5.0f) return;
    float yaw = CYF(me + 0xD4u);
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + rs_sinf(yaw) * dist;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + rs_cosf(yaw) * dist;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    if ((CYU(me + 8u) ^ CYU(v + 8u)) & 0x20000u) CYU(v + 8u) ^= 0x20000u;
    g_grab_bits[p] = CYU(me + 8u) & 0x300u;
    g_grab_bits[1 - p] = CYU(v + 8u) & 0x300u;
    CYU(me + 8u) = (CYU(me + 8u) & ~0x300u) | 1u;
    CYU(v + 8u) = (CYU(v + 8u) & ~0x300u) | 9u;
    /* the bodies overlap in most wrestling moves: FUN_00068E90 would push them apart every tick (the overlap test
     * FUN_000622A0 only runs while P2's collision block +0x8CD0 is set), stock throws avoid it by binding */
    if (!g_grab_on) {
        for (int k = 0; k < 2; k++) { u32 cb = CYU(k ? 0x00621048u : 0x00620FDCu); g_grab_coll[k] = cb ? CYU(cb + 0x8CD0u) : 0u; if (cb) CYU(cb + 0x8CD0u) = 0u; }
        g_grab_on = (u32)p + 1u;
    }
    if (getenv("MKD_DBG_GRABWATCH")) { extern void mkd_watch_arm(u32 lo, u32 hi); mkd_watch_arm(me + 0xA0u, me + 0xACu); }
    g_grab_until = g_ps_frame_counter + (a[3] && a[3] < 4000u ? a[3] : 600u) + 60u;   /* an interrupted grab: on again then */
    if (rs_dbg_special()) printf("[grab] player %d: victim placed %.2f m in front (mirror %u)\n", p, dist, (CYU(me + 8u) >> 17) & 1u);
}

/* native 52 op 0xF4 (custom grabs): go to function #n of the running module. The interpreter (0x12BE10) reads the
 * task's ip (+0x14) before every instruction, so setting it the way FUN_0012BD20 does is a jump (Deception's n2 is
 * a conditional combo link, not a goto). Module = task +8: function table +0x74 (12 bytes, word 1 = code offset in
 * words), count +0x44, code +0x88. Args: func # (1-based). */
static void rs_goto_func(u32 fn)
{
    u32 task = CYU(0x005FF630u), m = task ? CYU(task + 8u) : 0u;
    if (!m || !fn || fn > CYU(m + 0x44u)) { printf("[grab] goto function %u: no such function\n", fn); return; }
    CYU(task + 0x14u) = CYU(m + 0x88u) + CYU(CYU(m + 0x74u) + (fn - 1u) * 12u + 4u) * 4u;
    if (rs_dbg_special()) printf("[grab] goto function #%u\n", fn);
}


/* ---- gore for custom fatalities = native 52 op 0xF5 (tools/editor/custom_fatality.py "gore" events) ----
 * op 0xF5 0 <limb> <f32 up> <f32 out> <pump ticks>: cut a limb off the fatality's victim and throw it.
 *   How the stock fatalities do it: FUN_0015D580(victim, limb, 1) makes the limb piece (a fighter-class object
 *   with its own bones, kept in the fighter record's limb table +0x124 + 8*limb) and FUN_00131F70(victim, limb, 1)
 *   takes it off the body (hides those bones and puts the stump caps on). A piece does NOT move by itself: the
 *   stock scripts give it a motion process (native 1416 = FUN_0015C270 with FUN_0015C680's process, native 1419 =
 *   FUN_0015E040 for the head, e.g. Baraka's fatality (0.07, 0.15, 0.07) spin 0). Limbs: 0 head, 1 / 2 arms ...
 *   Neck blood = FUN_0015E400(spray bits, bone slot, victim fighter = player +0x58, victim object), the same
 *   sprays the stock finishers use (bits 7 = spurts, 0x18 = gush), repeated while the stump pumps.
 *   Where the piece comes to rest: a "blpuddle2" floor decal (FUN_0004DB70(name, owner, pos), what
 *   FUN_0015E360 does under a bone) + a splash on the piece.
 * op 0xF5 1 <f32 x> <f32 z>: a blood puddle on the floor at that point in the PERFORMER's frame (x side, z ahead).
 * op 0xF5 2: the body bursts apart (native 1457). 3 <limb> <bone> <f32 x y z>: limb into the performer's bone (native
 * 1420). 4 <effect #> <bone>: blood_fx effect at a victim bone. 5 <bits> <bone>: blood spray. 6 <bone>: puddle under it. */
#define RS_GORE_MAX 4
static void rs_fprop(int p, u32 *a);         /* fatprops.inc.c: props / gore models / weapon / prop and limb clips (sub-ops 13..26) */
static void rs_fprop_tick(void);
static void rs_fprop_init(void);
static struct RsGore { u32 piece, pid, vf, v, vid, ticks, beat; int pump, landed; float vy0; } g_gore[RS_GORE_MAX];
static void rs_gore_puddle(u32 vf, float x, float z)
{
    float pos[3] = { x, CYF(0x00620F54u) + 0.01f, z };
    if (vf) ((void (*)(const char *, u32, float *))0x0004DB70u)("blpuddle2", vf, pos);
}
static void rs_gore_body(int p, u32 *a);
/* op 0xF5 outside a finisher (custom special moves, tools/editor/custom_special.py): the participant block
 * 0x46BC50 is only filled by a fatality start, so for the call it is filled from the running script's fighter
 * (+0 his player struct, +4 his object *0x5FE9DC, +0x14 his record *0x5FE9E0) and the opponent (+0x18 player
 * struct, +0x1C object *0x5FE9D8), then put back. Props (13..26) need a fatality's controllers: skipped. */
static void rs_gore(int p, u32 *a)
{
    if (CYU(0x00620310u) || CYU(0x00620314u)) { rs_gore_body(p, a); return; }
    u32 me = CYU(0x005FE9DCu), he = CYU(0x005FE9D8u);
    int pp = rs_cur_player(me);
    if (pp < 0 || !he || (a[1] >= 13u && a[1] <= 26u)) {
        if (rs_dbg_special()) printf("[gore] effect %u skipped outside a fatality (player %d)\n", a[1], pp);
        return;
    }
    u32 keep[13];
    for (int i = 0; i < 13; i++) keep[i] = CYU(0x0046BC50u + 4u * i);
    CYU(0x0046BC50u) = pp ? 0x00621030u : 0x00620FC4u;
    CYU(0x0046BC54u) = me;
    CYU(0x0046BC64u) = CYU(0x005FE9E0u);
    CYU(0x0046BC68u) = pp ? 0x00620FC4u : 0x00621030u;
    CYU(0x0046BC6Cu) = he;
    if (rs_dbg_special()) printf("[gore] effect %u in a special move (player %d)\n", a[1], pp);
    rs_gore_body(p, a);
    for (int i = 0; i < 13; i++) CYU(0x0046BC50u + 4u * i) = keep[i];
}
static void rs_gore_body(int p, u32 *a)
{
    u32 me = CYU(0x0046BC54u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u;
    (void)p;
    if (!me || !v) { if (rs_dbg_special()) printf("[gore] no fatality victim\n"); return; }
    if (a[1] >= 13u && a[1] <= 26u) { rs_fprop(p, a); return; }
    if (a[1] >= 7u && a[1] <= 12u) {
        /* sounds, as the stock fatality scripts make them:
         *  7 g   = shared fight sound group g (FUN_001B6940; fightfx1: 0xB blood squirt, 0xC blood splat, 5 body slam,
         *          0xD flesh tear, 3 knockdown, 7 / 8 / 0xE / 0xF hits)
         *  8 g   = the victim screams: random voice of voice group g (native 1432 -> FUN_001B6CC0 with the current
         *          fighter switched to the opponent; groups table 0x3FC010: 14 = the usual fatality scream)
         *  9 k   = the victim says voice k (native 1433 -> FUN_001B6E80)
         *  10 k  = the performer says voice k (native 176)
         *  11 id = sound id (native 162 -> FUN_001B6F70)
         *  12 g  = the performer: random voice of group g */
        u32 keep = CYU(0x005FE9E0u), r = 0u;
        if (a[1] == 7u) ((void (*)(u32))0x001B6940u)(a[2]);
        else if (a[1] == 11u) r = ((u32 (*)(u32))0x001B6F70u)(a[2]);
        else {
            /* *0x5FE9E0 = the current fighter's record (0x470C78..), +0x10 = its opponent's: the performer's while
             * his script runs; the victim is its opponent, as native 1432 / 1433 switch to it */
            if ((a[1] == 8u || a[1] == 9u) && keep) CYU(0x005FE9E0u) = CYU(keep + 0x10u);
            if (a[1] == 8u || a[1] == 12u) r = ((u32 (*)(u32))0x001B6CC0u)(a[2]);
            else r = ((u32 (*)(u32))0x001B6E80u)(a[2]);
            CYU(0x005FE9E0u) = keep;
        }
        if (rs_dbg_special()) printf("[gore] sound %u %u -> %u\n", a[1], a[2], r);
        return;
    }
    if (a[1] == 1u) {
        float yaw = CYF(me + 0xD4u), x = CYF(a + 2), z = CYF(a + 3);
        rs_gore_puddle(vf, CYF(me + 0xA0u) + rs_sinf(yaw) * z + rs_cosf(yaw) * x, CYF(me + 0xA8u) + rs_cosf(yaw) * z - rs_sinf(yaw) * x);
        return;
    }
    if (a[1] == 2u) {           /* the whole body bursts apart: native 1457 = FUN_0007AB60 (every limb thrown with its
                                 * own speed / spin by FUN_0015D670, meat chunks, gushes on the pieces; waits 10 ticks) */
        if (pl) ((void (*)(u32, u32, float))0x0007AB60u)(pl, 1u, 0.3f);
        if (rs_dbg_special()) printf("[gore] body bursts apart\n");
        return;
    }
    if (a[1] == 3u) {           /* limb ripped off into the performer's hand: native 1420 = FUN_0015DE30(holder player,
                                 * holder bone slot, offset (bone space), turn, victim player, limb, 0, 1); the hold
                                 * process (0x15D050) keeps it there for 600 ticks */
        u32 hp = CYU(0x0046BC50u), limb = a[2] < 15u ? a[2] : 0u;
        float off[3] = { CYF(a + 4), CYF(a + 5), CYF(a + 6) }, ang[3] = { 0.0f, 0.0f, 0.0f };
        if (hp && pl) {
            ((void (*)(u32, u32, float *, float *, u32, u32, u32, u32))0x0015DE30u)(hp, a[3], off, ang, pl, limb, 0u, 1u);
            ((void (*)(u32, u32, u32))0x00131F70u)(v, limb, 0u);
            u32 neck = limb == 0u ? 13u : 9u;
            if (vf) { rs_cy_blood(7u, neck, vf, v); rs_cy_blood(0x18u, neck, vf, v); }
            int k = 0;      /* the stump keeps pumping (rs_gore_tick) */
            for (int i = 0; i < RS_GORE_MAX; i++) if (!g_gore[i].piece) { k = i; break; }
            u32 pc = CYU(CYU(pl + 0x58u) + 0x124u + 8u * limb);
            if (pc) { struct RsGore *g = &g_gore[k]; g->piece = pc; g->pid = CYU(pc + 4u); g->vf = vf; g->v = v;
                      g->vid = CYU(v + 4u); g->ticks = 0; g->beat = CYU(0x0061C3F8u); g->pump = 120; g->landed = 1; }
        }
        if (rs_dbg_special()) printf("[gore] limb %u into the performer's bone %u\n", limb, a[3]);
        return;
    }
    if (a[1] == 4u) {           /* a blood effect of blood_fx.mko (in every fighter pack) at a victim bone; names = the module's registered ones */
        static const char *const fx[] = { "bdexfs", "bdexsw", "bdgp", "bdgpck", "bdsp_4x4", "bdsp_4x4lg", "meatchunk",
            "meatchunk_explode", "flesh_explode", "gusher0", "bleedfall", "bltrlg", "blsplat", "blsmash" };
        u32 i = a[2] < sizeof fx / sizeof fx[0] ? a[2] : 0u;
        u32 r = ((u32 (*)(const char *, u32, u32))0x0007A730u)(fx[i], v, a[3]);
        if (rs_dbg_special()) printf("[gore] effect %s at bone %u -> %x\n", fx[i], a[3], r);
        return;
    }
    if (a[1] == 5u) {           /* blood spray at a victim bone (FUN_0015E400 bits: 1, 2, 7 spurts, 0x18 gush) */
        if (vf) rs_cy_blood(a[2], a[3], vf, v);
        return;
    }
    if (a[1] == 6u) {           /* puddle under a victim bone (native 1450 = FUN_0015E360) */
        if (pl) ((void (*)(u32, u32, u32))0x0015E360u)(pl, a[2], 1u);
        return;
    }
    u32 limb = a[2] < 15u ? a[2] : 0u;
    /* the engine's own sever chain (FUN_0015E040 = native 1419 "pop head up" does exactly this for the head):
     * motion process for the pieces of this player, piece with velocity / spin, bounces on the floor twice
     * (floor + 0.01, bounce 0.3, 210 ticks), then off the body */
    u32 l = 0;
    if (pl) {
        u32 proc = ((u32 (*)(u32, u32, u32))0x0015C680u)(pl, 0u, 0x6020u);
        float vel[3] = { 0.0f, CYF(a + 3), 0.0f };
        if (proc) l = ((u32 (*)(u32, u32, float *, float, u32, u32, float, u32, float, u32, u32))0x0015C270u)
                (v, limb, vel, limb == 0u ? -0.003f : 0.0f, proc, 1u, 0.01f, 2u, 0.3f, 0xD2u, 1u);
        if (l) CYF(proc + 0x138u) = 0.985f;      /* sideways speed kept per tick in the air (bounce = -vy * 0.3 * bounces left) */
        if (l) ((void (*)(u32, u32, u32))0x00131F70u)(v, limb, 0u);
    }
    if (!l) { if (rs_dbg_special()) printf("[gore] limb %u: no piece\n", limb); return; }
    /* thrown up and away from the performer */
    float dx = CYF(v + 0xA0u) - CYF(me + 0xA0u), dz = CYF(v + 0xA8u) - CYF(me + 0xA8u);
    float d = rs_sqrtf(dx * dx + dz * dz);
    if (d < 0.01f) { float yaw = CYF(me + 0xD4u); dx = rs_sinf(yaw); dz = rs_cosf(yaw); d = 1.0f; }
    dx /= d; dz /= d; d = 1.0f;
    {   /* straight away from the performer the piece lands along the falling body, which then covers it: turn the
         * throw 45 degrees to the side the camera is on (camera object *0x6217F8, position +0xA0 / +0xA8) */
        u32 cam = CYU(0x006217F8u);
        float px = -dz, pz = dx;
        if (cam && (CYF(cam + 0xA0u) - CYF(v + 0xA0u)) * px + (CYF(cam + 0xA8u) - CYF(v + 0xA8u)) * pz < 0.0f) { px = -px; pz = -pz; }
        dx = 0.707f * (dx + px); dz = 0.707f * (dz + pz);
    }
    CYF(l + 0xB0u) = dx / d * CYF(a + 4);
    CYF(l + 0xB4u) = CYF(a + 3);
    CYF(l + 0xB8u) = dz / d * CYF(a + 4);
    u32 neck = limb == 0u ? 13u : 9u;                     /* bone slot the blood comes out of */
    if (vf) { rs_cy_blood(7u, neck, vf, v); rs_cy_blood(0x18u, neck, vf, v); }
    int k = 0;
    for (int i = 0; i < RS_GORE_MAX; i++) if (!g_gore[i].piece) { k = i; break; }
    struct RsGore *g = &g_gore[k];
    g->piece = l; g->pid = CYU(l + 4u); g->vf = vf; g->v = v; g->vid = CYU(v + 4u);
    g->ticks = 0; g->beat = CYU(0x0061C3F8u); g->pump = (int)a[5]; g->landed = 0; g->vy0 = CYF(a + 3);
    if (rs_dbg_special()) printf("[gore] limb %u off (piece %x), thrown up %.3f out %.3f, neck pumps %d ticks\n",
                                 limb, l, CYF(a + 3), CYF(a + 4), g->pump);
}
static void rs_gore_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    for (int i = 0; i < RS_GORE_MAX; i++) {
        struct RsGore *g = &g_gore[i];
        if (!g->piece || now == g->beat) continue;      /* paused: nothing moves */
        g->beat = now;
        g->ticks++;
        if (!rs_obj_ok(g->piece, g->pid) || !rs_obj_ok(g->v, g->vid) || g->ticks > 900u) { g->piece = 0; continue; }
        u32 neck = 13u;
        if (g->pump > 0 && g->ticks % 9u == 0u && (int)g->ticks <= g->pump && g->vf)
            rs_cy_blood(g->ticks < 60u ? 0x18u : 0x10u, neck, g->vf, g->v);
        float y = CYF(g->piece + 0xA4u), fl = CYF(0x00620F54u), vy = CYF(g->piece + 0xB4u);
        if (!g->landed && g->ticks > 4u && y < fl + 0.35f && vy > -0.02f && vy < 0.02f) {
            g->landed = 1;
            rs_gore_puddle(g->vf, CYF(g->piece + 0xA0u), CYF(g->piece + 0xA8u));
            if (g->vf) rs_cy_blood(1u, 0x40000000u, g->vf, g->piece);
            if (rs_dbg_special()) printf("[gore] piece landed at %.2f %.2f (tick %u): puddle\n",
                                         CYF(g->piece + 0xA0u), CYF(g->piece + 0xA8u), g->ticks);
        }
        if (getenv("MKD_DBG_GORE") && g->ticks % 5u == 0u)
            printf("[gore] t%u piece %.3f %.3f %.3f v %.3f %.3f %.3f flags %08x\n", g->ticks, CYF(g->piece + 0xA0u), y,
                   CYF(g->piece + 0xA8u), CYF(g->piece + 0xB0u), vy, CYF(g->piece + 0xB8u), CYU(g->piece + 8u));
        if (g->landed && (int)g->ticks > g->pump) g->piece = 0;
    }
}
static void rs_nat_da_khan(void)
{
    u32 *a = (u32 *)(CYU(0x005FF46Cu) + 4u);
    int p = rs_cur_player_any();
    if (a[0] == 0xF1u || a[0] == 0xC55F3588u) { mp_aim(); return; }        /* modprops.inc.c (also the old plugin call "aim_projectile") */
    if (a[0] >= 0x10000u) return;                                       /* old mod-code calls: no plugins any more */
    if (a[0] == 0xF4u) { rs_goto_func(a[1]); return; }
    if (a[0] >= 0x100u) { rs_mka(a); return; }
    if (p < 0) return;
    if (a[0] == 0u) rs_kh_ring(p);
    else if (a[0] == 0x10u) rs_kh_fatality(p, a);
    else if (a[0] == 0x20u) rs_jx_fatality(p, a);
    else if (a[0] == 0x30u) rs_hat_wear(p);
    else if (a[0] == 0x31u) rs_hat_hand(p);
    else if (a[0] == 0x32u) rs_hat_throw(p);
    else if (a[0] == 0x33u) rs_kl_fatality(p, a);
    else if (a[0] == 0x40u) rs_skull_throw(p, a[1]);
    else if (a[0] == 0x41u) rs_qc_fatality(p, a);
    else if (a[0] == 0x50u) rs_cg_throw(p);
    else if (a[0] == 0x51u) rs_cg_trail(p, 0);
    else if (a[0] == 0x52u) rs_cg_trail(p, 1);
    else if (a[0] == 0x53u) rs_cg_fatality(p, a);
    else if (a[0] == 0x60u) rs_sn_kiss(p);
    else if (a[0] == 0x61u) rs_sn_kick(p);
    else if (a[0] == 0x62u) rs_sn_fatality(p, a);
    else if (a[0] == 0x80u) rs_nt_spit(p);
    else if (a[0] == 0x81u) rs_nt_fatality(p, a);
    else if (a[0] == 0x90u) rs_sh_hold(p);
    else if (a[0] == 0x91u) rs_sh_arc(p, (float)a[1]);
    else if (a[0] == 0x92u) rs_sh_straight(p);
    else if (a[0] == 0x93u) rs_sh_soul(p);
    else if (a[0] == 0x94u) rs_sh_stolen(p);
    else if (a[0] == 0x95u) rs_sh_fatality(p, a);
    else if (a[0] == 0xA0u) rs_fr_ice(p);
    else if (a[0] == 0xA1u) rs_fr_fatality(p, a);
    else if (a[0] >= 0xE0u && a[0] < 0xF0u) rs_classic(p, a);
    else if (a[0] == 0xF0u) rs_custom_cam(p, a);
    else if (a[0] == 0xF2u) rs_paired_place(p, a);
    else if (a[0] == 0xF3u) rs_grab_place(p, a);
    else if (a[0] == 0xF5u) rs_gore(p, a);
    else if (a[0] == 0xB0u) rs_kt_lift(p, a[1]);
    else if (a[0] == 0xB1u) rs_kt_fatality(p, a);
    else if (a[0] == 0xB2u) rs_kt_fan(p);
    else if (a[0] == 0xB3u) rs_kt_float(p, (float)a[1]);
    else if (a[0] == 0xC0u) rs_dr_flies(p);
    else if (a[0] == 0xD0u) rs_bz_teleport(p);
    else if (a[0] == 0xC1u) rs_dr_fatality(p, a);
    else if (a[0] == 0x70u) rs_jx_gun(p, 0);
    else if (a[0] == 0x71u) rs_jx_gun(p, 1);
    else if (a[0] == 0x72u) {                   /* args 1, 2 (optional): the reaction rows (tools/mkda/add_special.py HOST_RX) */
        u32 argc = a[-1] & 0xFFFFu;
        rs_jx_rows(p, argc >= 3u ? a[1] : 0xD7u, argc >= 3u ? a[2] : 0xC2u);
        rs_jx_fire(p);
    }
    else if (a[0] == 0x73u) rs_jx_gun(p, 0);
    else if (a[0] == 0x74u) rs_jx_glow(p);
    else if (a[0] == 0x75u) rs_jx_wave(p);
}

/* ---- MKDA Mavado's fatality (DA 0x60FE0) = native 22 op 0x10 ----
 * args: his anims loop_1 walk loop_2 liftleg_1 1legloop liftleg_2 loop_3, the 2-fighter anim, the victim's
 * dizzy loop. Hooks into the floor, backwards on the cords, blades out of the boots, slingshot into the
 * victim; from there the 2-fighter anim carries both (Deception's n28 = FUN_00072540). */
#define RS_MV_SND(e) (0x7900u + (e))                     /* 0x20.. = DA's shared sounds 0x1A6 0x1AB 0x1B4 */
static u32 rs_mv_rec(u32 id) { return ((u32 (*)(u32))0x001A05D0u)(id); }
/* a 2-fighter anim on both fighters. The function returns a float: declared void, it stayed on the x87 stack */
static void rs_play_both(u32 rec, float speed) { volatile float f = ((float (*)(u32, float))0x00072540u)(rec, speed); (void)f; }
static void rs_mv_play(u32 rec, u32 mode, float speed)
{
    ((void (*)(u32, u32, float))0x00073000u)(rec, mode, 0.1f);               /* play with blend, one tick */
    CYF(CYU(0x005FE9C4u) + 0x44u) = speed;
}
/* until a frame of a looping anim, or until it has wrapped */
static void rs_mv_until(u32 c, float frame)
{
    float last = CYF(c + 0x38u), end = CYF(c + 0x40u) - 1.0f;
    if (frame > end) frame = end;
    for (int i = 0; i < 1500; i++) {
        float f = CYF(c + 0x38u);
        if (f >= frame || f < last - 1.0f) return;
        last = f;
        rs_yield(1.0f);
    }
}
static void rs_mv_wrap(u32 c)
{
    float last = CYF(c + 0x38u);
    for (int i = 0; i < 1500; i++) {
        rs_yield(1.0f);
        float f = CYF(c + 0x38u);
        if (f < last - 1.0f) return;
        last = f;
    }
}
static void rs_mv_attach(int p, int i, const char *name, u32 owner, u32 bone, float y, float z)
{
    typedef u32 (*fake_t)(u32, u32, u32, float *, float *, float *, u32, float);
    static float off[4][3];
    if (!rs_ka_organ(p, i, name)) return;
    RsOrgan *o = &g_rs_ka[p].org[i];
    off[i][0] = 0.0f; off[i][1] = y; off[i][2] = z;
    o->m = ((fake_t)0x00079A70u)(o->obj, owner, bone, 0, 0, off[i], 1u, 0.0f);
    o->mid = o->m ? CYU(o->m + 4u) : 0u;
}
static void rs_mv_remove(int p, int i)
{
    RsOrgan *o = &g_rs_ka[p].org[i];
    if (rs_obj_ok(o->obj, o->oid)) ((void (*)(u32))0x00132980u)(o->obj);
    memset(o, 0, sizeof *o);
}
static void rs_mv_log(const char *t, u32 me, u32 v, u32 c)
{
    if (!rs_dbg_special()) return;
    float dx = CYF(me + 0xA0u) - CYF(v + 0xA0u), dz = CYF(me + 0xA8u) - CYF(v + 0xA8u);
    printf("[mavado] %s: frame %d of %d, at %d %d %d mm, victim %d mm away (y %d), flags %x %x\n", t, (int)CYF(c + 0x38u), (int)CYF(c + 0x40u),
           (int)(CYF(me + 0xA0u) * 1000), (int)(CYF(me + 0xA4u) * 1000), (int)(CYF(me + 0xA8u) * 1000),
           (int)(rs_sqrtf(dx * dx + dz * dz) * 1000), (int)(CYF(v + 0xA4u) * 1000), CYU(me + 8u), CYU(v + 8u));
}
/* one boot: flesh on it, shaken off, blade folded in (DA frames 244.. and 342..) */
static void rs_mv_boot(int p, u32 me, u32 vf, u32 mc, int spike, int slot, const char *name, u32 foot, u32 toe, const float *fr)
{
    rs_cy_voice(vf, 3u);
    rs_cy_blood(0x18u, toe, vf, me); rs_cy_blood(1u, toe, vf, me);
    rs_mv_attach(p, slot, name, me, foot, -0.2f, 0.0f);
    rs_cy_wait(fr[0]);
    rs_ka_drop(p, slot, name, me, foot, 0.0f);
    g_rs_ka[p].org[slot].snd = RS_MV_SND(0x22u);
    CYF(mc + 0x44u) = 0.25f;
    rs_snd(RS_MV_SND(0x22u));
    rs_cy_wait(fr[1]);
    CYF(mc + 0x44u) = 0.75f;
    rs_cy_wait(fr[2]);
    rs_mv_remove(p, spike);
    CYF(mc + 0x44u) = 1.0f;
    rs_snd(RS_MV_SND(11u));
    rs_cy_wait(fr[3]);
    rs_sfx_group(1u);
    rs_cy_blood(1u, toe, vf, me);
}
static void rs_mv_fatality(int p, u32 *a)
{
    typedef void (*set_t)(u32, u32, u32);
    typedef void (*sets_t)(u32, u32, u32, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static float zero[3], dl[3] = { 0.5f, 0.0f, 0.5f }, dr[3] = { -0.5f, 0.0f, 0.5f };
    static const float boot1[4] = { 275.0f, 280.0f, 300.0f, 314.0f }, boot2[4] = { 370.0f, 375.0f, 385.0f, 397.0f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[9];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 9; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[mavado] fatality anim 0x%x missing\n", a[1 + i]); return; }
    int mir = (CYU(me + 8u) >> 17) & 1u;
    if (CYU(mc + 0x30u) & 8u) mir = !mir;                                    /* DA 0x57AD0 */
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    /* he backs away 4.5 m: keep that inside the arena */
    float out = -(CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz) + 4.5f - 6.0f;
    if (out > 0.0f) {
        if (out > 5.0f) out = 5.0f;
        CYF(me + 0xA0u) += sx * out; CYF(me + 0xA8u) += sz * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.25f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.25f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    ((set_t)0x000FA7C0u)(vc, r[8], 0u);
    rs_fat_camera(me, v, 1.42f, 2.01f, 3.018f, 0.89f, 1.0f);
    for (int h = 0; h < 2; h++) if (g_rs_hook[p][h].phase) rs_hook_free(&g_rs_hook[p][h]);
    g_rs_hook_dist[p] = 1.3f;
    rs_mv_log("start", me, v, mc);
    /* the hooks */
    rs_cy_wait(25.0f);
    rs_snd(RS_MV_SND(10u));
    rs_hook_fire(p, mir ? 0 : 1);
    rs_cy_wait(30.0f);
    rs_snd(RS_MV_SND(11u));
    rs_cy_wait(77.0f);
    rs_snd(RS_MV_SND(10u));
    rs_hook_fire(p, mir ? 1 : 0);
    rs_cy_wait(82.0f);
    rs_snd(RS_MV_SND(11u));
    rs_mv_until(mc, CYF(mc + 0x40u) - 10.0f);
    rs_mv_play(r[0], 0u, 1.0f);
    rs_mv_until(mc, CYF(mc + 0x40u) - 10.0f);
    /* backwards until the cords are tight */
    rs_snd(RS_MV_SND(12u));
    rs_fat_camera(me, v, -1.3f, 3.7f, 1.3f, -0.9f, 0.85f);
    ((sets_t)0x000FA7E0u)(mc, r[1], 0u, 40.0f);
    CYF(mc + 0x44u) = 0.75f;
    rs_mv_until(mc, 105.0f);
    rs_snd(RS_MV_SND(12u));
    rs_mv_wrap(mc);
    rs_mv_until(mc, 40.0f);
    rs_snd(RS_MV_SND(12u));
    rs_mv_until(mc, 105.0f);
    rs_snd(RS_MV_SND(12u));
    rs_mv_wrap(mc);
    rs_mv_until(mc, 22.0f);
    rs_mv_play(r[2], 0u, 0.5f);
    rs_mv_log("cords tight", me, v, mc);
    rs_mv_wrap(mc);
    CYF(mc + 0x44u) = 0.75f;
    rs_mv_until(mc, CYF(mc + 0x40u) - 10.0f);
    /* a blade out of each boot */
    rs_fat_camera(me, v, 1.3f, 1.7f, 1.1f, 0.1f, 0.8f);
    rs_mv_play(r[3], 3u, 1.0f);
    rs_mv_until(mc, CYF(mc + 0x40u) - 10.0f);
    rs_mv_play(r[4], 0u, 1.0f);
    rs_mv_until(mc, 20.0f);
    rs_mv_attach(p, 0, "BOOTBLADE", me, mir ? 8u : 7u, -0.1f, 0.07f);
    rs_snd(RS_MV_SND(11u));
    CYF(mc + 0x44u) = 0.3f;
    rs_mv_until(mc, 9999.0f);
    rs_mv_play(r[5], 3u, 0.2f);
    CYU(me + 8u) &= ~0x300u;                                                 /* off the floor, hanging on the cords */
    rs_mv_until(mc, 9999.0f);
    ((set_t)0x000FA7C0u)(mc, r[6], 0u);
    rs_mv_attach(p, 1, "BOOTBLADE", me, mir ? 7u : 8u, -0.1f, 0.07f);
    rs_snd(RS_MV_SND(11u));
    CYF(mc + 0x44u) = 1.0f;
    for (float t = 0.0f; t < 21.0f; t += rs_dt()) {
        CYF(me + 0xA0u) -= sx * 0.05f * rs_dt(); CYF(me + 0xA8u) -= sz * 0.05f * rs_dt();
        CYU(me + 8u) |= 1u;
        rs_yield(1.0f);
    }
    rs_mv_log("lets go", me, v, mc);
    /* the slingshot */
    rs_fat_camera(me, v, 4.2f, 3.9f, 1.4f, 4.6f, 0.9f);
    rs_snd(RS_MV_SND(13u)); rs_snd(RS_MV_SND(0x20u));
    rs_voice_group(1u);
    float old = 1e9f;
    for (int i = 0; i < 200; i++) {
        float dx = CYF(v + 0xA0u) - CYF(me + 0xA0u), dz = CYF(v + 0xA8u) - CYF(me + 0xA8u), q = dx * dx + dz * dz;
        if (q > old || q <= 1.25f) break;
        old = q;
        CYF(me + 0xA0u) += sx * 0.2f * rs_dt(); CYF(me + 0xA8u) += sz * 0.2f * rs_dt();
        CYU(me + 8u) |= 1u;
        rs_yield(1.0f);
    }
    rs_mv_log("hits", me, v, mc);
    rs_play_both(r[7], 0.5f);                         /* both fighters in one anim */
    rs_fat_camera(me, v, 1.2f, 2.7f, 1.6f, 1.0f, 0.75f);
    rs_snd(RS_MV_SND(9u));
    rs_cy_voice(vf, 16u);
    rs_cy_blood(0x18u, 10u, vf, me);
    u32 g[2], gid[2];
    for (int i = 0; i < 2; i++) { g[i] = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, me, 10u + (u32)i, zero, i ? dr : dl); gid[i] = g[i] ? CYU(g[i] + 4u) : 0u; }
    while (CYF(mc + 0x38u) < 9.0f) { rs_cy_blood(1u, 5u, vf, me); rs_yield(4.0f); }
    rs_snd(RS_MV_SND(0x21u));
    for (int i = 0; i < 2; i++) rs_matcher_end(&g[i], gid[i]);
    CYU(v + 8u) |= 0x100u;
    rs_hook_reel(p, 0); rs_hook_reel(p, 1);
    CYF(mc + 0x44u) = 1.0f;
    rs_kh_puddle(vf, v, 6u);
    rs_snd(RS_MV_SND(5u));
    rs_mv_log("on the victim", me, v, mc);
    rs_cy_wait(120.0f);
    rs_mv_log("frame 120", me, v, mc);
    rs_cy_wait(244.0f);
    rs_snd(RS_MV_SND(3u));
    rs_mv_boot(p, me, vf, mc, mir ? 0 : 1, 2, "ORGAN2", 8u, 11u, boot1);
    CYU(me + 8u) |= 0x300u;
    CYU(v + 8u) |= 0x100u;
    rs_cy_wait(342.0f);
    rs_mv_log("frame 342", me, v, mc);
    rs_snd(RS_MV_SND(1u));
    rs_mv_boot(p, me, vf, mc, mir ? 1 : 0, 3, "ORGAN3", 7u, 10u, boot2);
    rs_cy_wait(444.0f);
    rs_sfx_group(1u);
    rs_cy_wait(543.0f);
    rs_mv_log("end", me, v, mc);
    rs_yield(60.0f);
}

/* ---- MKDA Jax's fatality (DA 0x5D130) = native 52 op 0x20 (arg: the 2-fighter anim) ----
 * One 2-fighter anim: victim onto the floor (frames 111 / 127), run-up, jump, both feet on the head at 323. */
#define RS_JX_SND(e) (0x6000u + (e))                     /* 0x30.. = DA's shared sounds 0x1B4 0x1AB 0x1AD */
/* the head is gone: cut it off like a head fatality does, then keep the piece out of sight */
static u32 rs_fat_crush_head(u32 v)
{
    u32 l = ((u32 (*)(u32, u32, u32))0x0015D580u)(v, 0u, 1u);
    if (!l) return 0;
    ((void (*)(u32, u32, u32))0x00131F70u)(v, 0u, 1u);
    CYU(l + 8u) &= ~0x300u;
    CYF(l + 0xA4u) = CYF(0x00620F54u) - 30.0f;
    CYF(l + 0xB0u) = CYF(l + 0xB4u) = CYF(l + 0xB8u) = 0.0f;
    CYU(l + 8u) |= 1u;
    return l;
}
static void rs_jx_fatality(int p, u32 *a)
{
    typedef void (*shake_t)(u32, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static float goff[3] = { 0.0f, 0.2f, 0.0f }, gdir[3] = { 0.0f, 0.5f, 1.0f };
    static const char *const bits[3] = { "ORGAN1", "ORGAN2", "ORGAN3" };
    static const float fly[3][3] = { { 0.028f, 0.075f, 0.012f }, { -0.026f, 0.062f, 0.022f }, { 0.006f, 0.08f, -0.028f } };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r = rs_mv_rec(a[1]);
    if (!me || !mc || !v || !vf || !vc || !r) return;
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float out = CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz + 4.0f - 6.5f;
    if (out > 0.0f) {
        if (out > 4.0f) out = 4.0f;
        CYF(me + 0xA0u) -= sx * out; CYF(me + 0xA8u) -= sz * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.25f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.25f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 1.3f, 3.6f, 1.4f, 1.3f, 0.8f);
    rs_mv_log("jax before", me, v, mc);
    rs_yield(4.0f);                                                          /* a finished start pose to blend from */
    rs_mv_log("jax settled", me, v, mc);
    rs_play_both(r, 1.0f);
    mc = CYU(0x005FE9C4u);
    CYU(v + 8u) &= ~0x300u;
    rs_mv_log("jax start", me, v, mc);
    for (float f = 20.0f; f < 101.0f; f += 20.0f) { rs_cy_wait(f); rs_mv_log("jax", me, v, mc); }
    rs_cy_wait(108.0f);
    rs_snd(RS_JX_SND(0x31u));
    rs_cy_wait(111.0f);
    ((shake_t)0x00050510u)(2u, 0.02f);
    rs_cy_wait(127.0f);
    ((shake_t)0x00050510u)(2u, 0.02f);
    CYU(v + 8u) |= 0x100u;
    CYU(me + 8u) &= ~0x300u;
    rs_cy_voice(vf, 3u);
    rs_cy_blood(1u, 0x10u, vf, v);
    rs_fat_camera(me, v, 1.1f, 4.0f, 1.3f, 1.2f, 1.1f);                      /* run-up and jump */
    for (float f = 145.0f; f < 260.0f; f += 25.0f) { rs_cy_wait(f); rs_mv_log("jax", me, v, mc); }
    rs_cy_wait(265.0f);
    rs_voice_group(1u);
    rs_cy_wait(323.0f);
    /* both feet on the head */
    float b0[3], b1[3];
    ((shake_t)0x00050510u)(3u, 0.04f);
    rs_snd(RS_JX_SND(10u)); rs_snd(RS_JX_SND(0x32u));
    rs_bone_pos(v, 0u, b0);
    rs_bone_pos(v, 13u, b1);
    rs_cy_blood(0x18u, 0x10u, vf, v);
    rs_cy_blood(0x18u, 13u, vf, v);
    u32 l = rs_fat_crush_head(v);
    rs_kh_puddle(vf, v, 13u);
    if (rs_dbg_special()) printf("[mavado] jax crushes: head piece %x, pelvis %d %d, neck %d %d %d mm\n", l, (int)(b0[0] * 1000), (int)(b0[2] * 1000), (int)(b1[0] * 1000), (int)(b1[1] * 1000), (int)(b1[2] * 1000));
    for (int i = 0; i < 3; i++) {
        rs_ka_drop(p, i, bits[i], v, 13u, 0.0f);
        RsOrgan *o = &g_rs_ka[p].org[i];
        if (!o->obj) continue;
        o->snd = RS_JX_SND(0x30u);
        CYF(o->obj + 0xA0u) = 2.0f * b1[0] - b0[0]; CYF(o->obj + 0xA8u) = 2.0f * b1[2] - b0[2];
        CYF(o->obj + 0xA4u) = CYF(0x00620F54u) + 0.1f;
        memcpy(o->v, fly[i], sizeof o->v);
    }
    rs_mv_log("jax crush", me, v, mc);
    rs_fat_camera(me, v, 0.3f, 3.2f, 1.5f, 0.3f, 0.85f);
    rs_cy_wait(342.0f);
    CYU(me + 8u) |= 0x300u;
    rs_cy_wait(460.0f);
    ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 13u, goff, gdir);
    rs_mv_log("jax neck", me, v, mc);
    rs_cy_wait(700.0f);
    rs_mv_log("jax end", me, v, mc);
    rs_yield(60.0f);
}

/* ---- MKDA Kung Lao's hat (DA 0x100840 / 0x13D120 / 0x5FA30) = native 52, tools/mkda/kunglao_moves.py ----
 *   0x30  wear it (startup scripts): main costume on the head (the top knot 0x201F is hidden), alternate on the back
 *   0x31  into the throwing hand   0x32  throw   0x33  the fatality (args: his anim, victim dizzy, hit, fall)
 * rs_hat_tick() flies it and puts it back on when the move's 100 ticks are over. */
#define RS_KL_SND(e) (0x6300u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
enum { HAT_NONE, HAT_WORN, HAT_HAND, HAT_FLY, HAT_LOOSE, HAT_SCENE, HAT_DROP };
typedef struct {
    u32 obj, oid, m, mid, skel, sid, po, poid, ctl, rec, tick, em, emid;
    int st, np, cut;
    float t, v[3], ang[3], spin[3], life;
    RsKlapP *q;
} RsHat;
#define RS_HAT_TRAIL 60
static RsHat g_rs_hat[2];

static const float g_rs_hat_ho[3] = { -0.001f, 0.075f, 0.027f }, g_rs_hat_ha[3] = { 0.086f, 0.026f, -0.104f };   /* on the head */

static void rs_hat_free(RsHat *h)
{
    rs_matcher_end(&h->m, h->mid);
    if (rs_obj_ok(h->obj, h->oid)) ((void (*)(u32))0x00132980u)(h->obj);
    h->obj = 0;
}
static int rs_hat_make(int p, u32 skel)
{
    static u32 none[2] = { 0, 0 };
    RsHat *h = &g_rs_hat[p];
    rs_hat_free(h);
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("HAT", p, 0x600Eu, 0u);
    if (!obj) { printf("[hat] no HAT model in player %d's pack\n", p); return 0; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((u32 (*)(u32, u32 *))0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return 0; }
    h->obj = obj; h->oid = CYU(obj + 4u);
    return 1;
}
/* turn of the hat's only bone; the matcher takes it over when it is made */
static void rs_hat_turn_m(u32 obj, const float *m)
{
    float q[4] = { 0, 0, 0, 1 };
    u32 b = rs_bone(obj, 0u), f = b ? CYU(b + 0x40u) : 0u;
    if (!f) return;
    memcpy((void *)f, m, 12); memcpy((void *)(f + 16u), m + 4, 12); memcpy((void *)(f + 32u), m + 8, 12);
    CYF(f + 48u) = CYF(f + 52u) = CYF(f + 56u) = 0.0f;
    float w = 1.0f + m[0] + m[5] + m[10];
    if (w > 0.001f) {
        w = rs_sqrtf(w) * 0.5f;
        q[0] = (m[6] - m[9]) / (4.0f * w); q[1] = (m[8] - m[2]) / (4.0f * w); q[2] = (m[1] - m[4]) / (4.0f * w); q[3] = w;
    } else { q[0] = 1.0f; q[3] = 0.0f; }                                     /* half a turn about x */
    memcpy((void *)(b + 0xD0u), q, 16);
    memcpy((void *)(b + 0xE0u), q, 16);
}
static void rs_hat_turn(u32 obj, const float *ang)
{
    float m[16], a[3] = { ang[0], ang[1], ang[2] };
    ((void (*)(float *, float *))0x0012DFA0u)(a, m);
    rs_hat_turn_m(obj, m);
}
static void rs_hat_on(int p, u32 owner, u32 bone, const float *off, const float *ang)
{
    RsHat *h = &g_rs_hat[p];
    if (!rs_hat_make(p, owner)) return;
    rs_hat_turn(h->obj, ang);
    h->m = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(owner, bone, h->obj, 0u, 0.0f);
    h->mid = h->m ? CYU(h->m + 4u) : 0u;
    if (!h->m) return;
    CYU(h->m + 8u) |= 2u;
    memcpy((void *)(h->m + 0x1Cu), off, 12);
}
/* The hat's mesh has no bone data, so it is drawn with the object's own turn: worn, that comes from a fake bone matcher. */
static void rs_hat_worn(int p, u32 owner, u32 bone, const float *off, const float *ang)
{
    typedef u32 (*fake_t)(u32, u32, u32, const float *, const float *, const float *, u32, float);
    RsHat *h = &g_rs_hat[p];
    if (!rs_hat_make(p, owner)) return;
    h->m = ((fake_t)0x00079A70u)(h->obj, owner, bone, ang, 0, off, 1u, 0.0f);
    h->mid = h->m ? CYU(h->m + 4u) : 0u;
}
static void rs_hat_loose(int p, u32 owner, const float *at)
{
    static const float zero[3];
    RsHat *h = &g_rs_hat[p];
    if (!rs_hat_make(p, owner)) return;
    rs_hat_turn(h->obj, zero);
    memcpy((void *)(h->obj + 0xA0u), at, 12);
    CYU(h->obj + 8u) |= 1u;
    h->ang[0] = h->ang[1] = h->ang[2] = 0.0f;
}
static int rs_hat_alt(int p) { return (int)(CYU(p ? 0x00621044u : 0x00620FD8u) & 1u); }
static void rs_hat_hair(int p, u32 skel, int hide)
{
    if (rs_hat_alt(p)) return;
    for (u32 i = 0; i < CYU(skel + 0x4Cu); i++) {
        u32 b = rs_bone(skel, i);
        if (b && (CYU(b + 0x48u) & 0x2FFFu) == 0x201Fu) CYU(b + 0x54u) = (CYU(b + 0x54u) & ~0x100u) | (hide ? 0x100u : 0u);
    }
}
static void rs_hat_wear(int p)
{
    static const float bo[3] = { 0.0f, -0.132f, -0.16f }, ba[3] = { -1.44f, 0.0f, 0.0f };
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    RsHat *h = &g_rs_hat[p];
    if (!skel) return;
    int alt = rs_hat_alt(p);
    rs_hat_worn(p, skel, alt ? 9u : 0x10u, alt ? bo : g_rs_hat_ho, alt ? ba : g_rs_hat_ha);
    h->cut = 0;
    rs_hat_hair(p, skel, 1);
    h->st = h->m ? HAT_WORN : HAT_NONE;
    h->skel = skel; h->sid = CYU(skel + 4u);
    if (rs_dbg_special()) printf("[hat] P%d worn on the %s: object %x matcher %x\n", p + 1, alt ? "back" : "head", h->obj, h->m);
}
static void rs_hat_hand(int p)
{
    static const float off[3] = { -0.255f, -0.06f, 0.0f }, zero[3];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    RsHat *h = &g_rs_hat[p];
    if (!skel) return;
    rs_hat_on(p, skel, 0x19u, off, zero);
    rs_hat_hair(p, skel, 0);
    h->st = HAT_HAND; h->skel = skel; h->sid = CYU(skel + 4u);
    h->ctl = CYU(0x005FE9C4u); h->rec = h->ctl ? CYU(h->ctl + 0x2Cu) : 0u;
    h->t = 0.0f;
    rs_snd(RS_KL_SND(0x23u));
}
/* grey streaks from the rim of the flying hat */
static float rs_hat_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsHat *h = em && g_rs_hat[0].em == em && g_rs_hat[0].emid == CYU(em + 4u) ? &g_rs_hat[0]
             : em && g_rs_hat[1].em == em && g_rs_hat[1].emid == CYU(em + 4u) ? &g_rs_hat[1] : 0;
    if (!h) return -1.0f;
    float k = rs_dt();
    int live = (h->st == HAT_FLY || h->st == HAT_LOOSE) && rs_obj_ok(h->obj, h->oid);
    for (int i = 0; i < h->np; i++) {
        h->q[i].alpha -= 9.0f * k;
        if (h->q[i].alpha <= 2.0f) h->q[i--] = h->q[--h->np];
    }
    if (live) for (int s = 0; s < 4 && h->np < RS_HAT_TRAIL; s++) {
        RsKlapP *q = &h->q[h->np++];
        float a = h->ang[1] + 1.5707963f * (float)s;
        memcpy(q->p, (void *)(h->obj + 0xA0u), 12);
        q->p[0] += rs_sinf(a) * 0.26f; q->p[2] += rs_cosf(a) * 0.26f;
        q->alpha = 230.0f;
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { h->em = 0; return -1.0f; }
    for (int i = 0; i < h->np; i++) {
        u32 o = (u32)i * stride;
        memcpy(pos + o, h->q[i].p, 12);
        *(u32 *)(col + o) = 0x00D8D8D8u | ((u32)h->q[i].alpha << 24);
        *(float *)(siz + o) = 0.2f;
        ((float *)(uv + o))[0] = ((float *)(uv + o))[1] = 0.0f;
    }
    CYU(em + 0x94u) = (u32)h->np;
    if (rs_dbg_special() && h->np == 20) printf("[hat] trail %d sprites, first at %d %d %d mm alpha %d\n", h->np, (int)(h->q[0].p[0] * 1000), (int)(h->q[0].p[1] * 1000), (int)(h->q[0].p[2] * 1000), (int)h->q[0].alpha);
    if (!live && h->np == 0) { h->em = 0; return -1.0f; }
    return 1.0f;
}
static void rs_hat_trail(int p, u32 skel)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    RsHat *h = &g_rs_hat[p];
    h->em = 0; h->np = 0;
    if (!h->q) h->q = (RsKlapP *)game_alloc(RS_HAT_TRAIL * sizeof(RsKlapP), 16u);
    u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), "SOFT_SMOKE");
    if (!h->q || !tex) return;
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_HAT_TRAIL, 0x132u, 0, 0, 0x501Au, (void *)rs_hat_emit, &em);
    if (!pr || !em) return;
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, skel, 0u);
    ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
    CYF(em + 0x28u) = -1000.0f;
    CYU(em + 8u) |= 8u;
    *(u16 *)(em + 0x40u + 0x17Cu) = 1;
    CYF(em + 0x40u + 0x184u) = CYF(em + 0x40u + 0x188u) = 1.0f;
    h->em = em; h->emid = CYU(em + 4u);
    if (rs_dbg_special()) printf("[hat] trail emitter %x texture %x\n", em, tex);
}
static void rs_hat_throw(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    RsHat *h = &g_rs_hat[p];
    if (!skel || h->st != HAT_HAND) return;
    float at[3];
    u32 hand = ((CYU(skel + 8u) >> 17) & 1u) ? 0x18u : 0x19u;
    if (rs_obj_ok(h->obj, h->oid) && rs_bone(h->obj, 0u)) rs_bone_pos(h->obj, 0u, at); else rs_bone_pos(skel, hand, at);
    off[0] = off[1] = off[2] = 0.0f;
    u32 obj = ((start_t)0x00176D50u)(hand, 0u, 0, 0.2f, 10.0f, off);
    if (!obj || !CYU(0x00471AF4u)) { printf("[hat] projectile not started\n"); rs_hat_wear(p); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xDDu, 0.12f, 0u);
    rs_hat_loose(p, skel, at);
    h->po = obj; h->poid = CYU(obj + 4u);
    h->life = CYF(p ? 0x00620FD0u : 0x0062103Cu);
    memcpy(h->v, (void *)(obj + 0xB0u), 12);
    h->spin[0] = h->spin[2] = 0.0f; h->spin[1] = 0.5f;
    h->st = HAT_FLY;
    rs_hat_trail(p, skel);
    rs_snd(RS_KL_SND(10u)); rs_snd(RS_KL_SND(0x24u));
    if (rs_dbg_special()) printf("[hat] P%d throws: projectile %x at %d %d %d mm, hat at %d mm, speed %d %d %d mm\n", p + 1, obj, (int)(CYF(obj + 0xA0u) * 1000), (int)(CYF(obj + 0xA4u) * 1000), (int)(CYF(obj + 0xA8u) * 1000), (int)(at[1] * 1000), (int)(h->v[0] * 1000), (int)(h->v[1] * 1000), (int)(h->v[2] * 1000));
}
static void rs_hat_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    float k = rs_dt();
    for (int p = 0; p < 2; p++) {
        RsHat *h = &g_rs_hat[p];
        if (h->st == HAT_NONE || h->tick == now) continue;                   /* paused: nothing moves */
        h->tick = now;
        u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
        if (!skel || skel != h->skel || h->sid != CYU(skel + 4u)) { h->st = HAT_NONE; h->em = 0; h->m = 0; continue; }
        u32 head = CYU(f + 0x124u);                                          /* limb 0, once it is cut off */
        if ((h->st == HAT_WORN || h->st == HAT_SCENE) && !h->cut && !rs_hat_alt(p) && rs_obj_ok(head, CYU(f + 0x128u)) && rs_bone(head, 0x10u) && rs_obj_ok(h->obj, h->oid)) {
            float at[3];
            h->cut = 1;
            rs_bone_pos(head, 0x10u, at);
            if (rs_dbg_special()) printf("[hat] P%d head %x off at %d mm, the hat goes with it\n", p + 1, head, (int)(at[1] * 1000));
            if (at[1] > CYF(0x00620F54u) - 1.0f) rs_hat_on(p, head, 0x10u, g_rs_hat_ho, g_rs_hat_ha);
            else {                                                           /* crushed: only the hat is left */
                rs_bone_pos(skel, 13u, at);
                rs_hat_loose(p, skel, at);
                h->v[0] = h->v[2] = 0.0f; h->v[1] = 0.05f;
                h->st = HAT_DROP;
            }
        }
        if (h->st == HAT_WORN && h->m && CYU(h->m + 4u) != h->mid && rs_obj_ok(h->obj, h->oid)) {
            float at[3];                                                     /* the head it sat on is gone */
            rs_bone_pos(h->obj, 0u, at);
            h->m = 0;
            rs_hat_loose(p, skel, at);
            h->v[0] = h->v[2] = 0.0f; h->v[1] = 0.05f;
            h->st = HAT_DROP;
            if (rs_dbg_special()) printf("[hat] P%d hat falls from %d mm\n", p + 1, (int)(at[1] * 1000));
        }
        if (h->st == HAT_DROP && rs_obj_ok(h->obj, h->oid)) {
            float *q = (float *)(h->obj + 0xA0u), fl = CYF(0x00620F54u) + 0.04f;
            h->v[1] -= 0.004f * k;
            q[1] += h->v[1] * k;
            if (q[1] <= fl) { q[1] = fl; h->st = HAT_NONE; }
            CYU(h->obj + 8u) |= 1u;
        }
        if (h->st == HAT_SCENE || h->st == HAT_WORN || h->st == HAT_DROP || h->st == HAT_NONE) continue;
        h->t += k;
        if (h->st == HAT_HAND) {
            if (!h->ctl || CYU(h->ctl + 0x2Cu) != h->rec || h->t > 60.0f) rs_hat_wear(p);      /* the throw was interrupted */
            continue;
        }
        if (h->t >= 100.0f) { rs_hat_wear(p); continue; }
        if (!rs_obj_ok(h->obj, h->oid)) continue;
        float *pos = (float *)(h->obj + 0xA0u);
        if (h->st == HAT_FLY) {
            if (rs_obj_ok(h->po, h->poid)) {
                float *q = (float *)(h->po + 0xA0u);
                pos[0] = q[0]; pos[2] = q[2];
                pos[1] += (q[1] - pos[1]) * 0.3f;
            } else {
                float lost = h->life - CYF(p ? 0x00620FD0u : 0x0062103Cu);
                u32 fo = rs_fighter(p ^ 1), os = fo ? CYU(fo + 0x30u) : 0u;
                float dx = os ? CYF(os + 0xA0u) - pos[0] : 9.0f, dz = os ? CYF(os + 0xA8u) - pos[2] : 9.0f;
                int near = dx * dx + dz * dz < 2.25f;
                h->st = HAT_LOOSE;
                if (near && lost > 0.04f) h->v[1] = 0.05f;                   /* cuts through and sails on */
                else if (near) {                                             /* blocked: bounces off somewhere */
                    float a = rs_klap_rnd(3.1415927f);
                    h->v[0] = rs_sinf(a) * 0.2f; h->v[2] = rs_cosf(a) * 0.2f; h->v[1] = 0.05f;
                    h->spin[0] = 0.2f;
                }
                if (rs_dbg_special()) printf("[hat] P%d hat %s after %d ticks\n", p + 1, near ? lost > 0.04f ? "hit" : "blocked" : "missed", (int)h->t);
            }
        } else for (int j = 0; j < 3; j++) pos[j] += h->v[j] * k;
        for (int j = 0; j < 3; j++) h->ang[j] += h->spin[j] * k;
        CYU(h->obj + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(h->obj, h->ang[0], h->ang[1], h->ang[2]);
    }
}

/* the fatality (DA 0x5FA30; waits = frames of FT_kunglao) */
static void rs_hat_frames(int p, u32 to, u32 bone, int ticks, float arc, float spin)
{
    RsHat *h = &g_rs_hat[p];
    if (!rs_obj_ok(h->obj, h->oid)) return;
    float a[3], b[3], *pos = (float *)(h->obj + 0xA0u);
    memcpy(a, pos, 12);
    for (float t = 0.0f; t < (float)ticks && rs_obj_ok(h->obj, h->oid); ) {
        rs_yield(1.0f);
        t += rs_dt();
        float s = t / (float)ticks; if (s > 1.0f) s = 1.0f;
        rs_bone_pos(to, bone, b);
        for (int j = 0; j < 3; j++) pos[j] = a[j] + (b[j] - a[j]) * s;
        pos[1] += arc * 4.0f * s * (1.0f - s);
        h->ang[1] += 0.5f; h->ang[2] += spin;
        CYU(h->obj + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(h->obj, h->ang[0], h->ang[1], h->ang[2]);
    }
}
static void rs_kl_fatality(int p, u32 *a)
{
    typedef void (*set_t)(u32, u32, u32);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static float goff[3] = { 0.0f, 0.1f, 0.1f }, gdir[3] = { 0.0f, 0.75f, 0.2f };
    static const float h1[3] = { -0.255f, -0.06f, 0.0f }, h2[3] = { 0.255f, -0.06f, 0.0f }, in[3] = { 0.0f, 0.2f, 0.25f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[4];
    RsHat *h = &g_rs_hat[p];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 4; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[hat] fatality anim 0x%x missing\n", a[1 + i]); return; }
    int alt = rs_hat_alt(p), mir = (CYU(me + 8u) >> 17) & 1u;
    float at[3], ht[3] = { mir ? -3.1415927f : 0.0f, 0.0f, 0.0f }, st[3] = { 0.0f, 0.0f, mir ? 1.5707963f : -1.5707963f };
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    if (h->st != HAT_WORN) rs_hat_wear(p);
    h->skel = me; h->sid = CYU(me + 4u);
    h->st = HAT_SCENE;
    float out = CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz + 3.0f - 6.5f;
    if (out > 0.0f) {
        if (out > 4.0f) out = 4.0f;
        CYF(me + 0xA0u) -= sx * out; CYF(me + 0xA8u) -= sz * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.25f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.25f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    ((set_t)0x000FA7C0u)(vc, r[1], 0u);
    rs_fat_camera(me, v, 1.0f, 3.3f, 1.4f, 1.15f, 1.05f);                      /* DA: one shot over the victim's shoulder, which loses sight of the body */
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("kunglao start", me, v, mc);
    rs_cy_wait(alt ? 38.0f : 30.0f);
    rs_hat_on(p, me, 0x1Bu, h1, ht);
    if (!alt) { rs_cy_wait(33.0f); rs_hat_hair(p, me, 0); }
    rs_voice_group(1u);
    rs_cy_wait(73.0f);
    /* thrown into the victim's head */
    rs_snd(RS_KL_SND(0x25u)); rs_snd(RS_KL_SND(10u));
    if (h->m && rs_obj_ok(h->obj, h->oid)) rs_bone_pos(h->obj, 0u, at); else rs_bone_pos(me, 0x1Bu, at);
    rs_hat_loose(p, me, at);
    rs_hat_frames(p, v, 0x10u, 5, 0.0f, 0.3f);
    rs_hat_on(p, v, 0x10u, in, st);
    rs_snd(RS_KL_SND(0x20u)); rs_snd(RS_KL_SND(11u));
    rs_cy_voice(vf, 3u);
    rs_cy_blood(0x10u, 0x10u, vf, v);
    ((set_t)0x000FA7C0u)(vc, r[2], 3u);
    CYF(vc + 0x44u) = 0.6f;
    u32 g = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 0x10u, goff, gdir), gid = g ? CYU(g + 4u) : 0u;
    rs_fat_camera(me, v, 2.1f, 3.3f, 1.5f, 2.7f, 0.9f);
    rs_mv_log("kunglao hat in the head", me, v, mc);
    int fell = 0;
    for (int i = 0; i < 400 && CYF(mc + 0x38u) < 330.0f; i++) {
        if (!fell && CYF(vc + 0x38u) >= 83.0f) { fell = 1; rs_snd(RS_KL_SND(0x22u)); rs_cy_blood(1u, 0x10u, vf, v); }
        rs_yield(1.0f);
    }
    rs_mv_log("kunglao walks over", me, v, mc);
    rs_fat_camera(me, v, 2.6f, 4.2f, 1.6f, 2.9f, 0.8f);
    CYF(mc + 0x44u) = 1.3f;
    rs_cy_wait(543.0f);
    CYF(mc + 0x44u) = 1.0f;
    rs_cy_wait(589.0f);
    /* called back: the victim drops */
    rs_snd(RS_KL_SND(0x21u));
    rs_mv_log("kunglao calls the hat", me, v, mc);
    if (rs_obj_ok(h->obj, h->oid)) rs_bone_pos(h->obj, 0u, at); else rs_bone_pos(v, 0x10u, at);
    ((set_t)0x000FA7C0u)(vc, r[3], 3u);
    CYF(vc + 0x44u) = 0.8f;
    rs_cy_blood(2u, 0x10u, vf, v);
    rs_matcher_end(&g, gid);
    rs_hat_loose(p, me, at);
    rs_hat_frames(p, me, 0x1Au, 37, 1.0f, 0.2f);
    rs_hat_on(p, me, 0x1Au, h2, ht);
    rs_cy_wait(650.0f);
    rs_kh_puddle(vf, v, 0x10u);
    rs_cy_wait(666.0f);
    rs_hat_wear(p);
    rs_mv_log("kunglao hat back on", me, v, mc);
    rs_cy_wait(719.0f); rs_voice_group(1u);
    rs_cy_wait(903.0f); rs_voice_group(1u);
    rs_cy_wait(924.0f); rs_voice_group(1u);
    rs_cy_wait(1040.0f);
    rs_mv_log("kunglao end", me, v, mc);
    rs_yield(60.0f);
}

/* ---- MKDA Quan Chi (DA 0x13B8A0.. / 0x67440) = native 52, tools/mkda/quanchi_moves.py ----
 *   0x40  the skull leaves his hands (arg: anim id of skull_green)      0x41  the neck stretch (args: his anim, victim's, fall)
 * An invisible Deception projectile does the flying and the hit; rs_skull_tick() carries the skull along. On a hit it
 * hangs on the victim's chest for 70 ticks and flies on, blocked it shoots off into the arena. */
#define RS_QC_SND(e) (0x6200u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
enum { SK_NONE, SK_FLY, SK_PULL, SK_SUCK, SK_AWAY };
#define RS_SK_MAX 60
typedef struct { u32 em, eid; int n, kind; float t; RsKlapP q[RS_SK_MAX]; } RsSkE;
typedef struct {
    u32 obj, oid, po, poid, skel, sid, tick;
    int st, smack;
    float t, v[3], yaw, pitch, life;
    RsSkE *e[3];                                         /* flame, smoke, burst on the victim */
} RsSkull;
static RsSkull g_rs_sk[2];

static float rs_atan2f(float y, float x) { float r; __asm__("fpatan" : "=t"(r) : "0"(x), "u"(y) : "st(1)"); return r; }

static float rs_skull_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsSkull *s = 0; RsSkE *e = 0;
    for (int i = 0; i < 6; i++) {
        RsSkE *x = g_rs_sk[i / 3].e[i % 3];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) { s = &g_rs_sk[i / 3]; e = x; }
    }
    if (!e) return -1.0f;
    float k = rs_dt(), life = e->kind == 0 ? 16.0f : 32.0f;
    int live = s->st != SK_NONE && rs_obj_ok(s->obj, s->oid), add = live ? 3 : 0;
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        q->age += k;
        if (q->age >= life) { *q = e->q[--e->n]; i--; continue; }
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == 0 && q->size > 0.05f) q->size -= 0.01f * k;
        if (e->kind == 1 && q->size < 0.5f) q->size += 0.05f * k;
    }
    e->t += k;
    if (e->kind == 2) add = live && (e->t <= 3.0f || (e->t > 8.0f && e->t <= 11.0f)) ? 3 : 0;
    float sy = rs_sinf(s->yaw), cy = rs_cosf(s->yaw);
    while (add-- > 0 && e->n < RS_SK_MAX) {
        RsKlapP *q = &e->q[e->n++];
        float x = 0.0f, z = 0.0f;
        memset(q, 0, sizeof *q);
        memcpy(q->p, (void *)(s->obj + 0xA0u), 12);
        q->alpha = 255.0f;
        if (e->kind == 0) {
            x = rs_klap_rnd(0.15f); z = -0.15f + rs_klap_rnd(0.05f);
            q->p[1] += rs_klap_rnd(0.1f) + rs_klap_rnd(0.1f);
            q->size = 0.275f + rs_klap_rnd(0.075f);
        } else if (e->kind == 1) {
            x = rs_klap_rnd(0.08f); z = -0.1f + rs_klap_rnd(0.08f);
            q->p[1] += rs_klap_rnd(0.08f);
            q->v[1] = 0.0025f + rs_klap_rnd(0.0025f);
            q->size = 0.2f; q->alpha = 150.0f;
        } else {
            for (int j = 0; j < 3; j++) q->v[j] = rs_klap_rnd(0.1f);
            q->size = 0.175f + rs_klap_rnd(0.075f);
        }
        q->p[0] += x * cy + z * sy; q->p[2] += z * cy - x * sy;
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsKlapP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = (u32)(q->age / (life / 16.0f)) & 15u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = 0x00FFFFFFu | ((u32)q->alpha << 24);
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f; ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (e->n == 0 && (!live || (e->kind == 2 && e->t > 11.0f))) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static void rs_skull_fx(int p, int kind, u32 skel)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    static const char *const names[3] = { "QC_FLAME", "QC_SMOKE", "QC_BURST" };
    RsSkull *s = &g_rs_sk[p];
    RsSkE *e = s->e[kind];
    if (!e) e = s->e[kind] = (RsSkE *)game_alloc(sizeof(RsSkE), 16u);
    u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), names[kind]);
    if (!e || !tex) { printf("[skull] no %s texture for player %d\n", names[kind], p); return; }
    memset(e, 0, sizeof *e);
    e->kind = kind;
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_SK_MAX, 0x132u, 0, 0, 0x501Au, (void *)rs_skull_emit, &em);
    if (!pr || !em) { printf("[skull] emitter %d failed\n", kind); return; }
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, skel, 0u);
    ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
    CYF(em + 0x28u) = -1000.0f;
    CYU(em + 8u) |= 8u;
    *(u16 *)(em + 0x40u + 0x17Cu) = 1;
    CYF(em + 0x40u + 0x184u) = CYF(em + 0x40u + 0x188u) = 0.25f;
    e->em = em; e->eid = CYU(em + 4u);
}
static void rs_skull_free(RsSkull *s)
{
    if (rs_obj_ok(s->obj, s->oid)) ((void (*)(u32))0x00132980u)(s->obj);
    s->obj = 0; s->st = SK_NONE;
}
static void rs_skull_throw(int p, u32 anim)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    typedef u32 (*play_t)(u32, u32, u32, u32, float, float, u32);
    static float off[3];
    static u32 none[2] = { 0, 0 };
    RsSkull *s = &g_rs_sk[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u, rec = rs_mv_rec(anim);
    float a[3], b[3];
    if (!skel) return;
    rs_skull_free(s);
    rs_bone_pos(skel, 0x1Au, a); rs_bone_pos(skel, 0x1Bu, b);
    for (int j = 0; j < 3; j++) a[j] = (a[j] + b[j]) * 0.5f;
    off[0] = off[1] = off[2] = 0.0f;
    u32 po = ((start_t)0x00176D50u)(0x19u, 0u, 0, 0.14f, 10.0f, off), proj = CYU(0x00471AF4u);
    if (!po || !proj) { printf("[skull] projectile not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xD5u, 0.13f, 0u);
    CYF(proj + 0x30u) = 100.0f;
    memcpy((void *)(po + 0xA0u), a, 12);
    CYU(po + 8u) |= 1u;
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("SKULL", p, 0x600Eu, 0u);
    if (!obj) { printf("[skull] no SKULL model in player %d's pack\n", p); return; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((u32 (*)(u32, u32 *))0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return; }
    rs_scale(obj, 0.6f);
    if (rec) {
        u32 c = ((play_t)0x00040410u)(obj, rec, 0u, 0u, 0.0f, 0.2f, 0u);
        if (c) CYF(c + 0x64u) = 0.0f;                                        /* no root motion: the skull goes where the projectile is */
    }
    memcpy((void *)(obj + 0xA0u), a, 12);
    memcpy(s->v, (void *)(po + 0xB0u), 12);
    s->yaw = CYF(skel + 0xD4u); s->pitch = 0.0f;
    if (s->v[0] * s->v[0] + s->v[2] * s->v[2] < 0.0001f) { s->v[0] = rs_sinf(s->yaw) * 0.14f; s->v[1] = 0.0f; s->v[2] = rs_cosf(s->yaw) * 0.14f; }
    s->obj = obj; s->oid = CYU(obj + 4u); s->po = po; s->poid = CYU(po + 4u);
    s->skel = skel; s->sid = CYU(skel + 4u);
    s->life = CYF(p ? 0x00620FD0u : 0x0062103Cu);
    s->t = 0.0f; s->smack = 0; s->st = SK_FLY;
    rs_snd(RS_QC_SND(0u));
    rs_skull_fx(p, 0, skel); rs_skull_fx(p, 1, skel);
    if (rs_dbg_special()) printf("[skull] P%d throws: object %x (%u bones) anim %x at %d %d %d mm, speed %d %d %d mm, radius %d mm\n", p + 1, obj, CYU(obj + 0x4Cu), rec, (int)(a[0] * 1000), (int)(a[1] * 1000), (int)(a[2] * 1000), (int)(s->v[0] * 1000), (int)(s->v[1] * 1000), (int)(s->v[2] * 1000), (int)(CYF(proj + 0x50u) * 1000));
}
static void rs_skull_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    float k = rs_dt();
    for (int p = 0; p < 2; p++) {
        RsSkull *s = &g_rs_sk[p];
        if (s->st == SK_NONE || s->tick == now) continue;                    /* paused: nothing moves */
        s->tick = now;
        u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u, fo = rs_fighter(p ^ 1), os = fo ? CYU(fo + 0x30u) : 0u;
        if (!skel || skel != s->skel || s->sid != CYU(skel + 4u) || !rs_obj_ok(s->obj, s->oid)) { s->st = SK_NONE; s->obj = 0; continue; }
        float *pos = (float *)(s->obj + 0xA0u), b[3];
        s->t += k;
        if (s->st == SK_FLY) {
            if (rs_obj_ok(s->po, s->poid)) memcpy(pos, (void *)(s->po + 0xA0u), 12);
            else {
                float lost = s->life - CYF(p ? 0x00620FD0u : 0x0062103Cu);
                float dx = os ? CYF(os + 0xA0u) - pos[0] : 9.0f, dz = os ? CYF(os + 0xA8u) - pos[2] : 9.0f;
                int near = dx * dx + dz * dz < 2.25f, hit = near && lost > 0.04f;
                if (rs_dbg_special()) printf("[skull] P%d skull %s after %d ticks\n", p + 1, hit ? "hit" : near ? "blocked" : "missed", (int)s->t);
                s->t = 0.0f;
                s->st = hit ? SK_PULL : SK_AWAY;
                if (hit) { rs_skull_fx(p, 2, skel); rs_cy_blood(1u, 9u, fo, os); }
                else if (near && CYU(0x006217F4u)) {                         /* blocked: into the background, sometimes at the camera */
                    float *c = (float *)(CYU(0x006217F4u) + 0xA0u), cx = pos[0] - c[0], cz = pos[2] - c[2], a = rs_klap_rnd(1.309f);
                    if (rs_klap_rnd(1.0f) < -0.7f) { s->v[0] = -cx; s->v[1] = c[1] - pos[1]; s->v[2] = -cz; s->smack = 1; }
                    else { s->v[0] = cx * rs_cosf(a) + cz * rs_sinf(a); s->v[1] = 0.0f; s->v[2] = cz * rs_cosf(a) - cx * rs_sinf(a); }
                    float l = rs_sqrtf(s->v[0] * s->v[0] + s->v[1] * s->v[1] + s->v[2] * s->v[2]);
                    if (l > 0.01f) for (int j = 0; j < 3; j++) s->v[j] *= 0.14f / l;
                    s->yaw = rs_atan2f(s->v[0], s->v[2]);
                }
            }
        } else if (s->st == SK_PULL) {
            rs_bone_pos(os, 9u, b);
            pos[0] += (b[0] - pos[0]) * 0.5f; pos[2] += (b[2] - pos[2]) * 0.5f;
            if (s->t >= 3.0f) { s->t = 0.0f; s->st = SK_SUCK; }
        } else if (s->st == SK_SUCK) {
            float a = CYF(os + 0xD4u);
            rs_bone_pos(os, 9u, b);
            pos[0] = b[0] + rs_sinf(a) * 0.32f; pos[2] = b[2] + rs_cosf(a) * 0.32f;
            s->yaw = a + 3.1415927f;
            if (s->smack == 0 && s->t >= 35.0f) { s->smack = 2; rs_cy_blood(1u, 9u, fo, os); }
            if (s->t >= 70.0f) { s->t = 0.0f; s->smack = 0; s->st = SK_AWAY; s->yaw = rs_atan2f(s->v[0], s->v[2]); }
        } else {
            for (int j = 0; j < 3; j++) pos[j] += s->v[j] * k;
            if (s->smack == 1 && CYU(0x006217F4u)) {
                float *c = (float *)(CYU(0x006217F4u) + 0xA0u), d = 0.0f;
                for (int j = 0; j < 3; j++) d += (c[j] - pos[j]) * (c[j] - pos[j]);
                if (d < 1.0f) { s->smack = 0; rs_snd(RS_QC_SND(0x21u)); }
            }
            if (s->t > 150.0f || pos[0] * pos[0] + pos[2] * pos[2] > 400.0f) { rs_skull_free(s); continue; }
        }
        CYU(s->obj + 8u) |= 1u;
        ((void (*)(u32, float, float, float))0x000403B0u)(s->obj, 0.0f, s->yaw, 0.0f);
    }
}

/* the neck stretch (DA 0x67440; waits = frames of FT_quan_chi). Bone flag 0x400 = scale the bone by +0xB0..0xB8,
 * everything above it follows */
static void rs_qc_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef u32 (*match_t)(u32, u32, u32, u32, float);
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[3];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 3; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[quanchi] fatality anim 0x%x missing\n", a[1 + i]); return; }
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float out = CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz + 2.5f - 6.5f;
    if (out > 0.0f) {
        if (out > 4.0f) out = 4.0f;
        CYF(me + 0xA0u) -= sx * out; CYF(me + 0xA8u) -= sz * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 1.7f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 1.7f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    if (!((CYU(me + 8u) ^ CYU(v + 8u)) & 0x20000u)) CYU(v + 8u) ^= 0x20000u;     /* as DA 0x5BFB0: one of the two is mirrored */
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 0.7f, 3.7f, 1.4f, 0.9f, 1.0f);                        /* DA's single shot (2.9 m, behind the victim) loses the neck */
    ((blend_t)0x000FACB0u)(vc, r[1], 0xBu, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("quanchi start", me, v, mc);
    rs_cy_wait(95.0f);
    CYU(me + 8u) &= ~0x300u;
    rs_voice_group(11u);
    rs_fat_camera(me, v, 0.3f, 3.5f, 1.9f, 1.6f, 1.75f);
    rs_cy_wait(135.0f);
    u32 m = ((match_t)0x000FFA10u)(me, 0xBu, v, 0xFu, 5.0f), mid = m ? CYU(m + 4u) : 0u;
    if (m) { CYF(m + 0xCu) = 1.0f; CYF(m + 0x1Cu) = CYF(m + 0x20u) = -0.05f; }
    rs_mv_log("quanchi holds the head", me, v, mc);
    rs_cy_wait(225.0f);
    rs_snd(RS_QC_SND(10u));
    rs_cy_voice(vf, 3u);
    u32 neck = rs_bone(v, 13u);
    if (neck && !(CYU(neck + 0x54u) & 0x400u)) CYF(neck + 0xB0u) = CYF(neck + 0xB4u) = CYF(neck + 0xB8u) = 1.0f;
    if (neck) CYU(neck + 0x54u) |= 0x400u;
    for (int i = 0; i < 200 && CYF(mc + 0x38u) < 300.0f; i++) {
        if (neck) CYF(neck + 0xB4u) += 0.08f * rs_dt();
        rs_yield(1.0f);
    }
    rs_mv_log("quanchi stretched", me, v, mc);
    rs_cy_wait(335.0f);
    rs_matcher_end(&m, mid);
    rs_voice_group(11u);
    rs_cy_wait(380.0f);
    CYU(me + 8u) |= 0x300u;
    rs_voice_group(12u);
    rs_fat_camera(me, v, 1.7f, 4.2f, 1.7f, 2.0f, 1.05f);
    rs_cy_wait(410.0f);
    CYF(vc + 0x44u) = 0.25f;
    ((blend_t)0x000FACB0u)(vc, r[2], 3u, 0.1f, 20.0f);
    CYF(vc + 0x44u) = 0.25f;
    rs_mv_log("quanchi lets go", me, v, mc);
    for (int i = 0, fell = 0; i < 400 && CYF(vc + 0x38u) < 57.0f; i++) {           /* R_Fbackhit1: 60 frames */
        if (!fell && CYF(vc + 0x38u) >= 28.0f) { fell = 1; rs_snd(RS_QC_SND(0x20u)); CYF(vc + 0x44u) = 0.5f; }
        rs_yield(1.0f);
    }
    CYF(vc + 0x44u) = 0.0f;                                                  /* stays down */
    rs_cy_wait(480.0f);
    rs_mv_log("quanchi end", me, v, mc);
    rs_yield(60.0f);
}

/* ---- MKDA Johnny Cage (DA 0x13A540.. / 0x9AE10 / 0x9F280 / 0x657A0) = native 52, tools/mkda/cage_moves.py ----
 *   0x50  the forceball leaves his hand      0x51  Shadow Kick trail      0x52  uppercut trail (hand)
 *   0x53  fatality (args: his punch, the 2-fighter face punch, his pull, the victim's stomach hit, its fall)
 * The ball is lobbed (DA: 0.2 forward, 0.09 up, gravity 0.007) and bursts on the floor or the opponent. An invisible
 * Deception projectile does the hit; rs_cage_tick() bends its path. All effects are green glow sprites. */
#define RS_CG_SND(e) (0x6400u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
#define RS_CG_MAX 220
enum { CG_STAR, CG_TRAIL, CG_BURST, CG_KICK, CG_HAND, CG_N };
typedef struct { float p[3], v[3], size, alpha, age; int spin; } RsCgP;
typedef struct { u32 em, eid, skel, sid; int n, kind, p, mir, has; float t, c[3], v[3], last[3]; RsCgP q[RS_CG_MAX]; } RsCgE;
typedef struct { u32 po, poid, proj, tick; int fly; float t, pos[3], v[3]; RsCgE *e[CG_N]; } RsCage;
static RsCage g_rs_cg[2];

static RsCgP *rs_cg_add(RsCgE *e, const float *at, float size)
{
    if (e->n >= RS_CG_MAX) return 0;
    RsCgP *q = &e->q[e->n++];
    memset(q, 0, sizeof *q);
    memcpy(q->p, at, 12);
    q->size = size; q->alpha = 255.0f;
    return q;
}
static float rs_cg_emit(void)
{
    static const u8 line[2][6][2] = { { { 17, 21 }, { 21, 25 }, { 17, 2 }, { 2, 5 }, { 5, 8 }, { 16, 13 } },
                                      { { 15, 20 }, { 20, 24 }, { 15, 1 }, { 1, 4 }, { 4, 7 }, { 16, 13 } } };
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * CG_N; i++) {
        RsCgE *x = g_rs_cg[i / CG_N].e[i % CG_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsCage *g = &g_rs_cg[e->p];
    float k = rs_dt(), a[3], b[3];
    int body = rs_obj_ok(e->skel, e->sid), on = 0;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        if (e->kind == CG_TRAIL) { q->size *= 1.0f - 0.1f * k; q->alpha -= 20.0f * k; if (q->size < 0.4f) q->alpha = 0.0f; }
        else if (e->kind == CG_BURST) {
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
            if (q->spin > 0) {                                               /* one third: falls, bounces three times, lies, fades */
                float fl = CYF(0x00620F54u) + 0.03f;
                if (q->spin < 4) {
                    q->v[1] -= 0.005f * k;
                    if (q->p[1] < fl) { q->p[1] = fl; q->v[1] *= -0.5f; q->v[0] *= 0.5f; q->v[2] *= 0.5f; q->spin++; }
                    if (q->spin == 4) q->v[0] = q->v[1] = q->v[2] = 0.0f;
                } else q->alpha -= 3.0f * k;
            } else q->alpha -= 10.0f * k;
        } else if (e->kind != CG_STAR) { q->alpha -= 13.0f * k; if (q->alpha <= 23.0f) q->alpha = 0.0f; }
        if (q->alpha <= 0.0f) { *q = e->q[--e->n]; i--; }
    }
    e->t += k;
    if (e->kind == CG_STAR) {
        on = g->fly;
        e->n = 0;
        if (on) { float s = 0.5f + 0.05f * e->t; rs_cg_add(e, g->pos, s > 0.9f ? 0.9f : s); }
    } else if (e->kind == CG_TRAIL) {
        on = g->fly;
        if (on && e->t > 1.5f && e->n < 9) rs_cg_add(e, g->pos, 0.8f);
    } else if (e->kind == CG_BURST) {
        on = e->t < 3.5f;
        for (int i = 0; on && i < 50; i++) {
            RsCgP *q = rs_cg_add(e, e->c, 0.15f);
            if (!q) break;
            q->v[0] = rs_klap_rnd(0.15f); q->v[1] = rs_klap_rnd(0.18f); q->v[2] = rs_klap_rnd(0.15f);
            q->spin = i % 3 == 0;
            if (!q->spin && q->v[1] < 0.0f) q->v[1] = -q->v[1];
        }
        for (int j = 0; j < 3; j++) { e->c[j] += e->v[j] * k; e->v[j] *= 0.88f; }
    } else if (e->kind == CG_KICK) {
        on = body && e->t < 25.5f;
        for (int i = 0; on && i < 12; i++) {
            const u8 *l = line[e->mir][i % 6];
            float s = 0.5f + rs_klap_rnd(0.5f);
            rs_bone_pos(e->skel, l[0], a); rs_bone_pos(e->skel, l[1], b);
            for (int j = 0; j < 3; j++) a[j] += (b[j] - a[j]) * s;
            rs_cg_add(e, a, 0.6f);
        }
    } else {
        on = body && e->t < 26.5f;
        if (on) {
            rs_bone_pos(e->skel, e->mir ? 0x1Au : 0x1Bu, a);
            if (e->has) { for (int j = 0; j < 3; j++) b[j] = (a[j] + e->last[j]) * 0.5f; rs_cg_add(e, b, 0.6f); }
            rs_cg_add(e, a, 0.6f);
            memcpy(e->last, a, 12); e->has = 1;
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, al = (u32)q->alpha, c = e->kind >= CG_KICK ? al : 255u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = (al << 24) | (c << 16) | (c << 8) | c;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = ((float *)(uv + o))[1] = 0.0f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
/* a particle emitter on object `on` with a sprite of player p's pack; `cell` = size of a flipbook cell (1 = the whole sprite) */
static RsCgE *rs_fx_start(RsCgE **slot, int p, int kind, const char *name, void *fn, u32 on, float cell)
{
    typedef u32 (*prc_t)(u32, u32, u32, u32, u32, u32, u32, void *, u32 *);
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    RsCgE *e = *slot;
    if (!skel || !on) return 0;
    if (!e) e = *slot = (RsCgE *)game_alloc(sizeof(RsCgE), 16u);
    u32 tex = ((u32 (*)(u32, const char *))0x00023800u)(((u32 (*)(u32))0x001B3050u)(skel), name);
    if (!e || !tex) { printf("[effects] no %s texture for player %d\n", name, p); return 0; }
    memset(e, 0, sizeof *e);
    e->kind = kind; e->p = p; e->skel = on; e->sid = CYU(on + 4u);
    e->mir = (int)((CYU(on + 8u) >> 17) & 1u);
    u32 em = 0, pr = ((prc_t)0x00138C90u)(0, 0, RS_CG_MAX, 0x132u, 0, 0, 0x501Au, fn, &em);
    if (!pr || !em) { printf("[effects] %s emitter failed\n", name); return 0; }
    ((void (*)(u32, u32))0x0013B5C0u)(pr, 0x2Cu);
    ((void (*)(u32, u32, u32))0x00138F10u)(em, on, 0u);
    ((void (*)(u32, u32))0x0024F8A0u)(em + 0x40u, tex);
    CYF(em + 0x28u) = -1000.0f;
    CYU(em + 8u) |= 8u;
    *(u16 *)(em + 0x40u + 0x17Cu) = 1;
    CYF(em + 0x40u + 0x184u) = CYF(em + 0x40u + 0x188u) = cell;
    e->em = em; e->eid = CYU(em + 4u);
    if (rs_dbg_special()) printf("[effects] P%d %s, effect %d, mirrored %d\n", p + 1, name, kind, e->mir);
    return e;
}
static RsCgE *rs_cg_fx(int p, int kind)
{
    u32 f = rs_fighter(p);
    return rs_fx_start(&g_rs_cg[p].e[kind], p, kind, kind == CG_STAR ? "CG_STAR" : "CG_GLOW", (void *)rs_cg_emit, f ? CYU(f + 0x30u) : 0u, 1.0f);
}
static void rs_cg_trail(int p, int hand) { rs_cg_fx(p, hand ? CG_HAND : CG_KICK); }
static void rs_cg_throw(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsCage *g = &g_rs_cg[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    off[0] = off[1] = off[2] = 0.0f;
    u32 po = ((start_t)0x00176D50u)(0x19u, 0u, 0, 0.2f, 10.0f, off), proj = CYU(0x00471AF4u);
    if (!po || !proj) { printf("[cage] projectile not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xDDu, 0.13f, 0u);
    CYF(proj + 0x30u) = 120.0f;
    CYF(proj + 0x50u) = 0.3f;
    rs_bone_pos(skel, (CYU(skel + 8u) >> 17) & 1u ? 0x1Au : 0x1Bu, g->pos);
    g->pos[1] += 0.08f;
    memcpy((void *)(po + 0xA0u), g->pos, 12);
    memcpy(g->v, (void *)(po + 0xB0u), 12);
    float l = rs_sqrtf(g->v[0] * g->v[0] + g->v[2] * g->v[2]), yaw = CYF(skel + 0xD4u);
    g->v[0] = l > 0.01f ? g->v[0] * 0.2f / l : rs_sinf(yaw) * 0.2f;
    g->v[2] = l > 0.01f ? g->v[2] * 0.2f / l : rs_cosf(yaw) * 0.2f;
    g->v[1] = 0.09f;
    memcpy((void *)(po + 0xB0u), g->v, 12);
    CYU(po + 8u) |= 5u;
    g->po = po; g->poid = CYU(po + 4u); g->proj = proj; g->t = 0.0f; g->fly = 1; g->tick = CYU(0x0061C3F8u);
    rs_cg_fx(p, CG_STAR); rs_cg_fx(p, CG_TRAIL);
    if (rs_dbg_special()) printf("[cage] P%d throws from %d %d %d mm, speed %d %d %d mm\n", p + 1, (int)(g->pos[0] * 1000), (int)(g->pos[1] * 1000), (int)(g->pos[2] * 1000), (int)(g->v[0] * 1000), (int)(g->v[1] * 1000), (int)(g->v[2] * 1000));
}
static void rs_cage_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    float k = rs_dt();
    for (int p = 0; p < 2; p++) {
        RsCage *g = &g_rs_cg[p];
        if (!g->fly || g->tick == now) continue;
        g->tick = now;
        if (!rs_fighter(p)) { g->fly = 0; continue; }
        g->t += k;
        int alive = rs_obj_ok(g->po, g->poid), floor = 0;
        if (alive) {
            memcpy(g->pos, (void *)(g->po + 0xA0u), 12);
            g->v[1] -= 0.007f * k;
            memcpy((void *)(g->po + 0xB0u), g->v, 12);
            CYU(g->po + 8u) |= 4u;
            floor = g->pos[1] < CYF(0x00620F54u) + 0.27f;
            if (floor && CYU(g->proj + 0x28u) == g->po) CYF(g->proj + 0x30u) = 0.0f;
        }
        if (alive && !floor && g->t < 130.0f) continue;
        g->fly = 0;
        RsCgE *e = rs_cg_fx(p, CG_BURST);
        if (e) { memcpy(e->c, g->pos, 12); memcpy(e->v, g->v, 12); if (floor) e->v[1] = 0.0f; }
        if (rs_dbg_special()) printf("[cage] P%d ball %s after %d ticks at %d %d %d mm\n", p + 1, floor ? "bursts on the floor" : "has hit", (int)g->t, (int)(g->pos[0] * 1000), (int)(g->pos[1] * 1000), (int)(g->pos[2] * 1000));
    }
}

/* the fatality (DA 0x657A0): a punch into the stomach, then one that takes the face off; it stays on his arm */
static void rs_cg_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef void (*shake_t)(u32, float);
    typedef u32 (*fake_t)(u32, u32, u32, float *, float *, float *, u32, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static float mask_off[3] = { 0.0f, 0.06f, 0.13f }, glove_off[3], glove_ang[3];
    static float goff[3] = { 0.0f, 0.05f, 0.05f }, gdir[3] = { 0.0f, -0.5f, 0.5f };
    RsKano *o = &g_rs_ka[p];
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[5];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 5; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[cage] fatality anim 0x%x missing\n", a[1 + i]); return; }
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float out = CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz + 4.0f - 6.5f;
    if (out > 0.0f) {
        if (out > 4.0f) out = 4.0f;
        CYF(me + 0xA0u) -= sx * out; CYF(me + 0xA8u) -= sz * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.3f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.3f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 1.3f, 3.7f, 1.4f, 1.3f, 1.0f);
    rs_mv_play(r[0], 3u, 2.0f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("cage start", me, v, mc);
    rs_cy_wait(80.0f);
    rs_voice_group(0u);
    ((blend_t)0x000FACB0u)(vc, r[3], 3u, 0.1f, 176.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_cy_wait(90.0f);
    rs_sfx_group(1u);
    rs_cy_voice(vf, 2u);
    ((shake_t)0x00050510u)(2u, 0.02f);
    for (int i = 0, slow = 0; i < 200 && CYF(mc + 0x38u) < 150.0f; i++) {
        if (!slow && CYF(mc + 0x38u) >= 130.0f) { slow = 1; CYF(mc + 0x44u) = 1.0f; }
        CYF(v + 0xA0u) += sx * 0.02f * rs_dt(); CYF(v + 0xA8u) += sz * 0.02f * rs_dt();
        CYU(v + 8u) |= 1u;
        rs_yield(1.0f);
    }
    CYF(mc + 0x44u) = 1.0f;
    rs_cy_blood(2u, 0x10u, vf, v);
    rs_mv_log("cage stomach hit", me, v, mc);
    rs_cy_wait(290.0f);
    rs_voice_group(1u);
    rs_cy_wait(302.0f);
    rs_mv_log("cage before the face", me, v, mc);
    /* through the face: both fighters in one anim */
    rs_fat_camera(me, v, 0.75f, 2.5f, 1.6f, 0.6f, 1.35f);
    u32 mf = CYU(me + 8u), vfl = CYU(v + 8u);
    rs_play_both(r[1], 1.0f);
    mc = CYU(0x005FE9C4u);
    CYU(v + 8u) &= ~0x300u;
    rs_cy_wait(3.0f);
    rs_snd(RS_CG_SND(10u));
    if (rs_ka_organ(p, 0, "MEATMASK")) {
        RsOrgan *x = &o->org[0];
        x->m = ((fake_t)0x00079A70u)(x->obj, v, 0x10u, 0, 0, mask_off, 1u, 0.0f);
        x->mid = x->m ? CYU(x->m + 4u) : 0u;
    }
    ((shake_t)0x00050510u)(3u, 0.03f);
    rs_cy_voice(vf, 3u);
    rs_cy_blood(0x18u, 0x10u, vf, v);
    ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
    int right = (int)((CYU(me + 8u) >> 17) & 1u);
    u32 hand = right ? 0x18u : 0x19u;
    u32 gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 0x10u, goff, gdir), gid = gu ? CYU(gu + 4u) : 0u;
    rs_mv_log("cage in the face", me, v, mc);
    rs_cy_blood(1u, hand, vf, me);
    rs_cy_wait(100.0f);
    rs_cy_blood(0x18u, 0x10u, vf, v);
    rs_snd(RS_CG_SND(0x21u));
    rs_cy_wait(203.0f);
    /* torn off: it hangs on his arm */
    rs_mv_log("cage pulls", me, v, mc);
    rs_snd(RS_CG_SND(0x22u));
    rs_matcher_end(&gu, gid);
    ((void (*)(void))0x001698F0u)();
    CYF(vc + 0xB4u) = 1.0f;                                                  /* the 2-fighter anim had switched the victim's own one off */
    ((void (*)(u32, u32))0x0013BB40u)(CYU(0x0046BC74u), 0x000FF680u);
    CYU(me + 8u) = mf; CYU(v + 8u) = vfl;
    rs_cy_blood(2u, hand, vf, me); rs_cy_blood(0x18u, 0x10u, vf, v);
    if (rs_ka_organ(p, 1, "MEATGLOVE")) {
        RsOrgan *x = &o->org[1];
        float s = right ? 1.0f : -1.0f;
        glove_off[0] = 0.3f * s; glove_off[1] = -0.02f; glove_off[2] = 0.02f;
        glove_ang[0] = 0.0f; glove_ang[1] = 1.47f * s; glove_ang[2] = s;
        x->m = ((fake_t)0x00079A70u)(x->obj, me, right ? 0x14u : 0x15u, glove_ang, 0, glove_off, 1u, 0.0f);
        x->mid = x->m ? CYU(x->m + 4u) : 0u;
    }
    rs_mv_play(r[2], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    ((blend_t)0x000FACB0u)(vc, r[4], 3u, 0.1f, 70.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_fat_camera(me, v, 0.9f, 3.6f, 1.6f, 0.7f, 0.95f);
    int done = 0;
    for (int i = 0; i < 400 && CYF(mc + 0x38u) < 200.0f; i++) {
        float f = CYF(mc + 0x38u);
        if (CYF(vc + 0x38u) >= 115.0f) CYF(vc + 0x44u) = 0.0f;               /* stays down */
        if (done == 0 && f >= 40.0f) { done = 1; rs_kh_puddle(vf, v, 0x10u); rs_cy_blood(1u, 0x10u, vf, v); rs_mv_log("cage victim down", me, v, mc); rs_mv_log("cage victim anim", v, me, vc); }
        if (done == 1 && f >= 80.0f) { done = 2; rs_cy_blood(1u, hand, vf, me); rs_cy_blood(1u, 0x10u, vf, v); }
        if (done == 2 && f >= 160.0f) { done = 3; rs_cy_blood(1u, hand, vf, me); rs_cy_blood(1u, 0x10u, vf, v); }
        rs_yield(1.0f);
    }
    CYF(vc + 0x44u) = 0.0f;
    rs_mv_log("cage end", me, v, mc);
    rs_yield(60.0f);
}

/* ---- MKDA Sonya (DA 0x887F0 + 0x13E920 / 0x9F280 / 0x62A00) = native 52, tools/mkda/sonya_moves.py ----
 *   0x60  Kiss of Death: a puff of pink dust and the invisible projectile in it (DA: 0.2 forward, * 0.925 a tick, 50 ticks)
 *   0x61  Fly Kick: puffs behind the foot
 *   0x62  fatality (args: her kiss, loop, stomp; the victim's choke, loop, stomp, twitch) */
#define RS_SN_SND(e) (0x6500u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
enum { SN_DUST, SN_KICK, SN_FDUST, SN_HEART, SN_VOMIT, SN_CHUNK, SN_N };
typedef struct { u32 po, poid, tick; float t, v[3]; RsCgE *e[SN_N]; } RsSonya;
static RsSonya g_rs_sn[2];

/* where the mouth of a bent-over head is and which way it points */
static void rs_sn_mouth(u32 o, float *at, float *dir)
{
    float n[3], h[3], yaw = CYF(o + 0xD4u), s[3] = { rs_cosf(yaw), 0.0f, -rs_sinf(yaw) };
    rs_bone_pos(o, 13u, n); rs_bone_pos(o, 0x10u, h);
    for (int i = 0; i < 3; i++) n[i] = h[i] - n[i];
    float l = rs_sqrtf(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
    if (l < 0.01f) { n[0] = n[2] = 0.0f; n[1] = l = 1.0f; }
    for (int i = 0; i < 3; i++) n[i] /= l;
    dir[0] = s[1] * n[2] - s[2] * n[1]; dir[1] = s[2] * n[0] - s[0] * n[2]; dir[2] = s[0] * n[1] - s[1] * n[0];
    for (int i = 0; i < 3; i++) at[i] = h[i] + dir[i] * 0.1f;
}
static float rs_sn_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * SN_N; i++) {
        RsCgE *x = g_rs_sn[i / SN_N].e[i % SN_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    float k = rs_dt(), a[3], d[3], fl = CYF(0x00620F54u), t0 = e->t;
    int body = rs_obj_ok(e->skel, e->sid), on = 0;
    e->t += k;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == SN_DUST) {
            q->v[0] *= 1.0f - 0.075f * k; q->v[2] *= 1.0f - 0.075f * k; q->v[1] += 0.0003f * k;
            if (q->size < 0.4f) q->size += 0.02f * k;
            if (e->t > 20.0f) q->alpha -= 4.0f * k;
            if (q->alpha < 15.0f) q->alpha = 0.0f;
        } else if (e->kind == SN_KICK) { q->alpha -= 3.0f * k; if (q->age >= 31.5f) q->alpha = 0.0f; }
        else if (e->kind == SN_FDUST) { if (q->age > 45.0f) q->alpha -= 3.0f * k; }
        else if (e->kind == SN_HEART) { if (q->size < 0.8f) q->size += 0.06f * k; if (q->age > 45.0f) q->alpha -= 6.0f * k; }
        else { q->v[1] -= (e->kind == SN_VOMIT ? 0.005f : 0.003f) * k; if (q->p[1] < fl + 0.02f || q->age > 60.0f) q->alpha = 0.0f; }
        if (q->alpha <= 0.0f) { *q = e->q[--e->n]; i--; }
    }
    if (e->kind == SN_DUST) {
        on = body && t0 < 15.0f;
        for (int i = 0; on && i < 4; i++) {
            RsCgP *q = rs_cg_add(e, e->c, 0.01f);
            if (!q) break;
            float sp = 0.05f + rs_klap_rnd(0.05f) + (i ? 0.1f : 0.0f), side = rs_klap_rnd(0.009f);
            q->v[0] = e->v[0] * sp + e->v[2] * side; q->v[2] = e->v[2] * sp - e->v[0] * side;
            q->v[1] = rs_klap_rnd(i ? 0.01f : 0.005f);
            q->alpha = 175.0f;
        }
    } else if (e->kind == SN_KICK) {
        on = body && e->t < 25.5f;
        if (on) {
            rs_bone_pos(e->skel, e->mir ? 10u : 11u, a);
            if (e->has) { for (int j = 0; j < 3; j++) d[j] = (a[j] + e->last[j]) * 0.5f; rs_cg_add(e, d, 0.6f); }
            rs_cg_add(e, a, 0.6f);
            memcpy(e->last, a, 12); e->has = 1;
        }
    } else if (e->kind == SN_FDUST) {
        on = e->t < 33.0f;
        for (int i = 0; on && i < 3; i++) {
            RsCgP *q = rs_cg_add(e, e->c, 0.35f + 0.015f * e->t);
            if (!q) break;
            float sp = 0.008f + rs_klap_rnd(0.005f), side = rs_klap_rnd(0.004f);
            q->v[0] = e->v[0] * sp + e->v[2] * side; q->v[2] = e->v[2] * sp - e->v[0] * side;
            q->v[1] = 0.001f + rs_klap_rnd(0.004f);
            q->alpha = 75.0f;
        }
        for (int j = 0; j < 3; j++) e->c[j] += e->v[j] * 0.035f * k;
    } else if (e->kind == SN_HEART) {
        on = t0 == 0.0f;
        if (on) { RsCgP *q = rs_cg_add(e, e->c, 0.1f); if (q) { q->v[0] = e->v[0] * 0.006f; q->v[2] = e->v[2] * 0.006f; } }
    } else {
        on = body && e->has;
        if (on) {
            rs_sn_mouth(e->skel, a, d);
            int n = e->kind == SN_VOMIT ? 3 : ((int)t0 % 2 == 0);
            for (int i = 0; i < n; i++) {
                RsCgP *q = rs_cg_add(e, a, e->kind == SN_VOMIT ? 0.2f : 0.13f);
                if (!q) break;
                for (int j = 0; j < 3; j++) { q->v[j] = d[j] * (0.035f + rs_klap_rnd(0.01f)) + rs_klap_rnd(0.006f); q->p[j] += q->v[j] * (float)i * 0.33f; }
            }
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = 0;
        if (e->kind == SN_KICK) fr = (u32)(q->age * 0.5f);
        else if (e->kind == SN_VOMIT) fr = (u32)(q->age * 0.4f);
        else if (e->kind == SN_CHUNK) fr = ((u32)(q->age * 0.5f) + (u32)i * 5u) & 15u;
        if (fr > 15u) fr = 15u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)q->alpha << 24) | 0xFFFFFFu;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_sn_fx(int p, int kind, u32 on)
{
    static const char *const tn[SN_N] = { "SN_DUST", "SN_PUFF", "SN_DUST", "SN_HEART", "SN_VOMIT", "SN_CHUNK" };
    return rs_fx_start(&g_rs_sn[p].e[kind], p, kind, tn[kind], (void *)rs_sn_emit, on, kind == SN_KICK || kind >= SN_VOMIT ? 0.25f : 1.0f);
}
static void rs_sn_kiss(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsSonya *g = &g_rs_sn[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    float at[3];
    if (!skel) return;
    off[0] = off[1] = off[2] = 0.0f;
    rs_bone_pos(skel, (CYU(skel + 8u) >> 17) & 1u ? 0x19u : 0x18u, at);
    u32 po = ((start_t)0x00176D50u)(0x18u, 0u, 0, 0.2f, 10.0f, off), proj = CYU(0x00471AF4u);
    if (!po || !proj) { printf("[sonya] projectile not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xD2u, 0.0f, 0u);
    CYF(proj + 0x30u) = 50.0f;
    CYF(proj + 0x50u) = 0.2f;
    memcpy((void *)(po + 0xA0u), at, 12);
    float yaw = CYF(skel + 0xD4u), l;
    memcpy(g->v, (void *)(po + 0xB0u), 12);
    l = rs_sqrtf(g->v[0] * g->v[0] + g->v[2] * g->v[2]);
    g->v[0] = l > 0.01f ? g->v[0] / l : rs_sinf(yaw);
    g->v[2] = l > 0.01f ? g->v[2] / l : rs_cosf(yaw);
    g->v[1] = 0.0f;
    RsCgE *e = rs_sn_fx(p, SN_DUST, skel);
    if (e) { memcpy(e->c, at, 12); e->c[1] += 0.05f; memcpy(e->v, g->v, 12); }
    g->v[0] *= 0.2f; g->v[2] *= 0.2f;
    memcpy((void *)(po + 0xB0u), g->v, 12);
    CYU(po + 8u) |= 5u;
    g->po = po; g->poid = CYU(po + 4u); g->t = 0.0f; g->tick = CYU(0x0061C3F8u);
    if (rs_dbg_special()) printf("[sonya] P%d kiss from %d %d %d mm, speed %d %d mm\n", p + 1, (int)(at[0] * 1000), (int)(at[1] * 1000), (int)(at[2] * 1000), (int)(g->v[0] * 1000), (int)(g->v[2] * 1000));
}
static void rs_sn_kick(int p) { u32 f = rs_fighter(p); if (f) rs_sn_fx(p, SN_KICK, CYU(f + 0x30u)); }
static void rs_sonya_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    for (int p = 0; p < 2; p++) {
        RsSonya *g = &g_rs_sn[p];
        if (!g->po || g->tick == now) continue;
        g->tick = now;
        g->t += rs_dt();
        if (!rs_obj_ok(g->po, g->poid) || g->t > 60.0f) {
            if (rs_dbg_special()) printf("[sonya] P%d kiss over after %d ticks\n", p + 1, (int)g->t);
            g->po = 0;
            continue;
        }
        float m = 1.0f - 0.075f * rs_dt();
        g->v[0] *= m; g->v[2] *= m;
        memcpy((void *)(g->po + 0xB0u), g->v, 12);
        CYU(g->po + 8u) |= 4u;
    }
}

/* the fatality (DA 0x62A00): the kiss makes the victim throw up until it lies on the floor, then she lands on its head */
static int rs_sn_named(u32 vf, const char *const *list)
{
    u32 id = CYU(vf + 0x1ACu);
    const char *n = id < RS_IDS && id < g_rs_count ? (const char *)CYU(g_rs_table + id * 16u) : 0;
    for (; n && *list; list++) { int i = 0; while (n[i] && n[i] == (*list)[i]) i++; if (!n[i] && !(*list)[i]) return 1; }
    return 0;
}
static void rs_sn_puddle(int p, int i, u32 v, float fwd)
{
    float at[3], d[3];
    if (!rs_ka_organ(p, i, "SN_PUDDLE")) return;
    u32 o = g_rs_ka[p].org[i].obj;
    rs_sn_mouth(v, at, d);
    float yaw = CYF(v + 0xD4u);
    CYF(o + 0xA0u) = at[0] + rs_sinf(yaw) * fwd; CYF(o + 0xA8u) = at[2] + rs_cosf(yaw) * fwd;
    CYF(o + 0xA4u) = CYF(0x00620F54u) + 0.012f + 0.004f * (float)i;
    CYF(o + 0xD4u) = yaw + 1.7f * (float)i;
    CYU(o + 8u) |= 9u;
}
static void rs_sn_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef void (*shake_t)(u32, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static const char *const women[] = { "MILEENA", "ASHRAH", "SINDEL", "LI MEI", "TANYA", "KIRA", "JADE", "SONYA", "NITARA", "FROST", "KITANA", 0 };
    static const char *const beasts[] = { "REPTILE", "DRAHMIN", 0 }, *const robot[] = { "CYRAX", 0 };
    static float goff[3] = { 0.0f, 0.2f, 0.0f }, gdir[3] = { 0.0f, 0.65f, -0.5f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[7];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 7; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[sonya] fatality anim 0x%x missing\n", a[1 + i]); return; }
    int oil = rs_sn_named(vf, robot);
    u32 cough = RS_SN_SND(15u + (rs_sn_named(vf, women) ? 0u : rs_sn_named(vf, beasts) ? 8u : 4u));
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw), dir[3] = { sx, 0.0f, sz }, at[3];
    float out = CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz + 4.0f - 6.5f;
    if (out > 0.0f) {
        if (out > 4.0f) out = 4.0f;
        CYF(me + 0xA0u) -= sx * out; CYF(me + 0xA8u) -= sz * out;
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.25f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.25f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 1.2f, 3.4f, 1.5f, 1.15f, 1.15f);
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("sonya start", me, v, mc);
    rs_cy_wait(34.0f);
    rs_snd(RS_SN_SND(10u));
    rs_cy_wait(105.0f);
    rs_snd(RS_SN_SND(11u));
    rs_bone_pos(me, (CYU(me + 8u) >> 17) & 1u ? 0x19u : 0x18u, at);
    RsCgE *e = rs_sn_fx(p, SN_FDUST, me);
    if (e) { memcpy(e->c, at, 12); memcpy(e->v, dir, 12); }
    e = rs_sn_fx(p, SN_HEART, me);
    if (e) { for (int j = 0; j < 3; j++) e->c[j] = at[j] + dir[j] * 0.45f; e->c[1] += 0.1f; memcpy(e->v, dir, 12); }
    rs_mv_log("sonya blows the kiss", me, v, mc);
    rs_cy_wait(129.0f);
    CYF(mc + 0x44u) = 0.05f;
    rs_yield(50.0f);
    /* it chokes; everything below runs on the frames of the victim's anim */
    ((blend_t)0x000FACB0u)(vc, r[3], 3u, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 1.2f;
    CYF(mc + 0x44u) = 0.5f;
    static const struct { float f; u8 snd, act; } ev[] = {                     /* snd: 1-4 cough, 0x20.. shared, act: what starts / stops */
        { 120.0f, 1, 1 }, { 120.5f, 0x21, 0 }, { 154.0f, 3, 2 }, { 154.5f, 0x23, 0 }, { 172.0f, 0, 3 }, { 222.0f, 2, 4 }, { 222.5f, 0x20, 0 },
        { 276.0f, 0, 5 }, { 303.0f, 0, 6 }, { 339.0f, 0, 7 }, { 370.0f, 0, 6 }, { 436.0f, 0x24, 8 }, { 475.0f, 0x26, 0 }, { 501.0f, 4, 9 },
        { 501.5f, 0x21, 0 }, { 521.0f, 0, 9 } };
    RsCgE *w = 0, *c = 0;
    int loop = 0, cam = 0;
    rs_fat_camera(me, v, 0.7f, 2.9f, 1.4f, 1.6f, 0.95f);
    for (int i = 0, n = 0; i < 900 && CYF(vc + 0x38u) < 559.0f; i++) {
        float f = CYF(vc + 0x38u);
        if (!loop && CYF(mc + 0x38u) >= CYF(mc + 0x40u) - 10.0f) { loop = 1; rs_mv_play(r[1], 0u, 0.2f); mc = CYU(0x005FE9C4u); }
        if (!cam && f >= 385.0f) { cam = 1; rs_fat_camera(me, v, 1.0f, 3.3f, 1.5f, 1.6f, 0.6f); }
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            u32 s = ev[n].snd, x = ev[n].act;
            if (s >= 0x20u) rs_snd(RS_SN_SND(s));
            else if (s && !oil) rs_snd(cough + s - 1u);
            else if (s) rs_cy_voice(vf, 3u);
            if (x == 6u || x == 5u || x == 7u) rs_cy_voice(vf, 1u);
            if (oil && (x == 1u || x == 2u || x == 4u)) rs_cy_blood(2u, 0x10u, vf, v);
            else if (x == 1u || x == 4u) { w = rs_sn_fx(p, SN_VOMIT, v); if (w) w->has = 1; }
            else if (x == 2u) { c = rs_sn_fx(p, SN_CHUNK, v); if (c) c->has = 1; }
            if ((x == 3u || x == 7u) && w) w->has = 0;
            if (x == 5u && c) c->has = 0;
            if (!oil && (x == 2u || x == 3u || x == 5u)) rs_sn_puddle(p, x == 2u ? 0 : x == 3u ? 1 : 2, v, x == 3u ? 0.22f : 0.08f);
            if (x == 8u) { rs_cy_blood(0x18u, 0x10u, vf, v); rs_kh_puddle(vf, v, 0x10u); }
            if (x == 9u) { rs_cy_blood(2u, 0x10u, vf, v); rs_cy_blood(1u, 0x10u, vf, v); }
            if (x) rs_mv_log("sonya victim", v, me, vc);
        }
        rs_yield(1.0f);
    }
    if (w) w->has = 0;
    if (c) c->has = 0;
    ((blend_t)0x000FACB0u)(vc, r[4], 0u, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 0.5f;
    CYF(mc + 0x44u) = 0.5f;
    rs_mv_until(mc, CYF(mc + 0x40u) - 10.0f);
    /* she jumps and comes down on the head */
    rs_fat_camera(me, v, 0.8f, 5.2f, 1.5f, 1.0f, 1.4f);
    CYU(me + 8u) &= ~0x300u;
    ((blend_t)0x000FACB0u)(vc, r[5], 3u, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 0.75f;
    rs_mv_play(r[2], 3u, 0.75f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("sonya jumps", me, v, mc);
    rs_mv_log("sonya victim", v, me, vc);
    rs_cy_wait(15.0f);
    rs_snd(RS_SN_SND(0x25u));
    rs_cy_wait(21.0f);
    rs_voice_group(1u);
    rs_cy_wait(38.0f);
    float b[3], h[3];
    rs_bone_pos(v, 9u, b); rs_bone_pos(me, 0x10u, h);
    for (int i = 0; i < 60 && CYF(mc + 0x38u) < 57.5f; i++) {
        CYF(me + 0xA0u) += (b[0] - h[0]) * 0.05f * rs_dt(); CYF(me + 0xA8u) += (b[2] - h[2]) * 0.05f * rs_dt();
        CYU(me + 8u) |= 1u;
        rs_yield(1.0f);
    }
    rs_mv_log("sonya lands", me, v, mc);
    rs_snd(RS_SN_SND(12u));
    ((shake_t)0x00050510u)(4u, 0.02f);
    rs_cy_blood(0x18u, 0x10u, vf, v);
    rs_cy_blood(0x18u, 13u, vf, v);
    u32 l = rs_fat_crush_head(v);
    rs_kh_puddle(vf, v, 13u);
    u32 gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 13u, goff, gdir), gid = gu ? CYU(gu + 4u) : 0u;
    if (rs_dbg_special()) printf("[mavado] sonya crushes: head piece %x\n", l);
    rs_fat_camera(me, v, 0.8f, 3.4f, 1.5f, 1.1f, 0.8f);
    static const u8 seq[8] = { 0x23, 0x22, 0x21, 0x20, 0x23, 0x22, 0x21, 0x20 };
    float next = 1.0f;
    int n = 0, down = 0;
    for (int i = 0; i < 700 && CYF(mc + 0x38u) < CYF(mc + 0x40u) - 4.0f; i++) {
        float f = CYF(mc + 0x38u);
        next -= rs_dt();
        if (next <= 0.0f && n < 4) { rs_snd(RS_SN_SND(seq[n++])); next = 8.0f; }
        else if (next <= 0.0f && down == 2 && n < 8) { rs_snd(RS_SN_SND(seq[n++])); next = 12.0f; }
        if (down == 0 && CYF(vc + 0x38u) >= CYF(vc + 0x40u) - 3.0f) { down = 1; CYF(vc + 0x44u) = 0.0f; rs_matcher_end(&gu, gid); }
        if (down == 1 && f >= 200.0f) { down = 2; CYU(me + 8u) |= 0x100u; ((blend_t)0x000FACB0u)(vc, r[6], 3u, 0.1f, 0.0f); CYF(vc + 0x44u) = 1.0f; }
        if (down == 2 && CYF(vc + 0x38u) >= CYF(vc + 0x40u) - 3.0f) CYF(vc + 0x44u) = 0.0f;
        rs_yield(1.0f);
    }
    CYF(mc + 0x44u) = 0.0f;
    for (int i = 0; i < 80; i++) { if (CYF(vc + 0x38u) >= CYF(vc + 0x40u) - 3.0f) CYF(vc + 0x44u) = 0.0f; rs_yield(1.0f); }
    CYF(vc + 0x44u) = 0.0f;
    rs_mv_log("sonya end", me, v, mc);
    rs_mv_log("sonya victim", v, me, vc);
}

/* Attack shapes: FUN_00060180 turns a shape number (1..14) into a list of hand / foot bones. Armageddon added 15..18
 * for the second pair of arms (Kintaro's and Goro's grabs), and the spheres on those arms. Same tables, made longer. */
static u32 g_shape_bone[28 * 5 + 4], g_shape_list[20];
/* A bone only has its world matrix (its first 16 words) while bit 3 is set; the extra arms never had it */
static void shim_shape_sphere(u32 *out, u32 *sphere, u32 bone)
{
    u32 obj = *((u32 *(*)(void))0x0005F8D0u)();
    if (obj && bone >= 0x44u) {
        u32 b = bone < CYU(obj + 0x4Cu) ? CYU(CYU(obj + 0x48u) + 4u * bone) : 0u, m = CYU(obj + 0x24u);
        if (!b || !CYU(b + 0x40u)) { sphere[3] = 0u; bone = CYU(obj + 0x50u); }          /* no such arm */
        else if (!(CYU(b + 0x54u) & 8u)) {
            CYU(b + 0x54u) |= 8u;
            if (m) {
                ((void (*)(u32, u32, u32))0x001E1550u)(b, CYU(b + 0x40u), m);
                ((void (*)(u32, u32, u32, u32))0x001E1940u)(b + 0x30u, CYU(b + 0x40u) + 0x30u, m, m + 0x30u);
            }
        }
    }
    ((void (*)(u32 *, u32 *, u32))0x000604A0u)(out, sphere, bone);
}
static void apply_attack_shapes(void)
{
    static const u32 s15[] = { 0x44, 0x46, 0x48, ~0u, 0x51, 0x53, 0x55, 0 };
    static const u32 s16[] = { 0x51, 0x53, 0x55, ~0u, 0x11, 0x13, 0x15, 0x17, 0x19, 0 };
    static const u32 s17[] = { 0x44, 0x46, 0x48, ~0u, 0xF, 0x12, 0x14, 0x16, 0x18, 0 };
    static const u32 s18[] = { 0x44, 0x46, 0x48, ~0u, 0x51, 0x53, 0x55, ~0u, 0x11, 0x13, 0x15, 0x17, 0x19, ~0u, 0xF, 0x12, 0x14, 0x16, 0x18, 0 };
    static const u32 arm[6] = { 0x44, 0x51, 0x46, 0x53, 0x48, 0x55 };
    static const u32 ref[6][2] = { { 0x0006020Au, 0 }, { 0x0006023Cu, 4 }, { 0x00060262u, 4 }, { 0x00060286u, 0 }, { 0x000602A8u, 12 }, { 0x0006040Bu, 12 } };
    if (CYU(0x00060192u) != 0x003E94E4u || *(volatile u8 *)0x000601EDu != 0x16 || *(volatile u8 *)0x0006021Bu != 0x16) return;
    for (int i = 0; i < 6; i++) if (CYU(ref[i][0]) != 0x00381BD0u + ref[i][1]) return;
    for (int i = 0; i < 22 * 5; i++) g_shape_bone[i] = CYU(0x00381BD0u + 4u * (u32)i);
    for (int i = 0; i < 6; i++) {
        u32 *r = &g_shape_bone[(22 + i) * 5]; float *f = (float *)r; int mid = i == 2 || i == 3;
        r[0] = 0x1000u | arm[i]; r[1] = 1u + (u32)(i & 1); f[2] = 0.0f; f[3] = mid ? 0.188f : 0.125f; f[4] = mid ? 0.16f : 0.125f;
    }
    for (int i = 0; i < 15; i++) g_shape_list[i] = CYU(0x003E94E4u + 4u * (u32)i);
    g_shape_list[15] = (u32)s15; g_shape_list[16] = (u32)s16; g_shape_list[17] = (u32)s17; g_shape_list[18] = (u32)s18;
    for (int i = 0; i < 6; i++) CYU(ref[i][0]) = (u32)g_shape_bone + ref[i][1];
    CYU(0x00060192u) = (u32)g_shape_list;
    CYU(0x000602D9u) = (u32)shim_shape_sphere - 0x000602DDu;
    *(volatile u8 *)0x000601EDu = 28; *(volatile u8 *)0x0006021Bu = 28;
}

static void apply_gc_natives(void)
{
    volatile u32 *tab = (volatile u32 *)0x003F9CF0u;
    static int done;
    if (done) return;           /* also called by apply_arenas (converted Armageddon arena scripts use native 52) */
    done = 1;
    if (tab[6] != 0x0016FC20u) { printf("[roster] native 7 is not the empty function, GC natives not installed\n"); return; }
    tab[6] = (u32)rs_nat_set_flipped_bones;
    if (tab[7] == 0x0016FC20u) tab[7] = (u32)rs_nat_reset_fake_bone_matcher;
    if (tab[60] == 0x0016FC20u) tab[60] = (u32)rs_nat_start_goro_arms_fixup;
    if (tab[61] == 0x0016FC20u) tab[61] = (u32)rs_nat_bone_matcher_child_set_offset;
    /* 11 / 15: natives no disc script (and no shipped mod) calls */
    if (tab[10] == 0x001A0A50u) tab[10] = (u32)rs_nat_get_taunts;
    if (tab[14] == 0x001A0BB0u) tab[14] = (u32)rs_nat_inc_taunts;
    if (tab[16] == 0x001A0E70u) tab[16] = (u32)rs_nat_da_bomb;   /* 17 = DA bomb (Cyrax) */
    if (tab[19] == 0x001A0ED0u) tab[19] = (u32)rs_nat_da_hook_dist;   /* 20 = DA n99 (Mavado) */
    if (tab[21] == 0x001A0F30u) tab[21] = (u32)rs_nat_da_hook;        /* 22 = DA n107 6..9 hooks */
    if (tab[22] == 0x001A0F50u) tab[22] = (u32)rs_nat_da_klap;        /* 23 = DA n107 0x15 (Hsu Hao) */
    if (tab[39] == 0x001A1230u) tab[39] = (u32)rs_nat_da_cyrax;       /* 40 = DA Cyrax (doors, saw, claw) */
    if (tab[41] == 0x001A12E0u) tab[41] = (u32)rs_nat_da_kano;        /* 42 = DA Kano (eye, laser, organ fatality) */
    if (tab[49] == 0x001A14E0u) tab[49] = (u32)rs_nat_da_fire;        /* 50 = DA Mokap / Blaze (fireball, charge) */
    if (tab[51] == 0x001A1540u) tab[51] = (u32)rs_nat_da_khan;        /* 52 = DA Hsu Hao (implant, laser fatality) */
}

static void rs_patch_call(u32 at, void *to)
{
    if (g_n_hook_sites < sizeof(g_hook_sites) / sizeof(g_hook_sites[0])) g_hook_sites[g_n_hook_sites++] = at;
    u8 *p = (u8 *)at;
    if (p[0] != 0xE8) { printf("[roster] call site %x is not a call, not patched\n", at); return; }
    *(i32 *)(p + 1) = (i32)((u32)to - (at + 5));
}

/* extra = "name type, name type, ..." -> names/types of the pack files after the base fighter's */
/* `pack = name type, ...` (every section of the fighter's own pack, e.g. a GameCube boss whose
 * sections share no names with any Xbox fighter) and `module = goro.mko` (main script module name
 * for the master table entry; default = the base fighter's). Set per [fighter] by the parser. */
static char g_rs_pack[1200];
static char g_rs_module[48];

static u32 rs_parse_extra(const char *x, char names[][48], u32 *types, u32 max) {
    u32 n = 0;
    while (*x && n < max) {
        while (*x == ' ' || *x == ',' || *x == '\t') x++;
        if (!*x) break;
        u32 k = 0;
        while (*x && *x != ' ' && *x != ',' && k < 47) names[n][k++] = *x++;
        names[n][k] = 0;
        while (*x == ' ' || *x == '\t') x++;
        u32 t = 0;
        while (*x >= '0' && *x <= '9') t = t * 10 + (u32)(*x++ - '0');
        types[n++] = t ? t : 1u;
        while (*x && *x != ',') x++;
    }
    return n;
}

/* pack descriptor for <mod>/files/<file>: the base fighter's section names (+ `extra`), or the
 * fighter's own list when g_rs_pack is set. NULL (logged) when the file doesn't match. */
static u32 *rs_build_pack(const char *ini_path, const char *name, u32 base, const char *file, const char *extra) {
    /* <mod>/roster.ini -> <mod>/files/<file> */
    char path[600];
    u32 k = 0, slash = 0;
    while (ini_path[k] && k < 400) { if (ini_path[k] == '/') slash = k; k++; }
    u32 n = 0;
    for (u32 i = 0; i <= slash && n < sizeof(path) - 1; i++) path[n++] = ini_path[i];
    const char *sub = "files/";
    for (u32 i = 0; sub[i] && n < sizeof(path) - 1; i++) path[n++] = sub[i];
    for (u32 i = 0; file[i] && n < sizeof(path) - 1; i++) path[n++] = file[i];
    path[n] = 0;

    int fd = open(path, 0);
    if (fd < 0 && !strncmp(file, "art/mka_blank_", 14)) {   /* Kreate-a-Fighter's hidden fighters lie next to their .ini */
        str_copy_lim(path + slash + 1, sizeof(path) - slash - 1, file + 8);
        fd = open(path, 0);
    }
    if (fd < 0) { printf("[roster] %s: can't open %s\n", name, path); return (u32 *)0; }
    u8 hdr[0x20 + 16 * 32];
    int got = read(fd, hdr, sizeof(hdr));
    close(fd);
    if (got < 0x20 || hdr[0x14] != '0' || hdr[0x15] != '.' || hdr[0x16] != '2') {
        printf("[roster] %s: %s is not an MKD fighter .ssf\n", name, path);
        return (u32 *)0;
    }
    u32 nsec = *(u32 *)(hdr + 0x10);

    const u32 *bentry = (const u32 *)(RS_TABLE + base * 16u);
    const u32 *bpack = (const u32 *)bentry[1];
    u32 bn = 0;
    while (bpack[3 + 3 * bn] != 0 && bn < 64) bn++;
    static char xnames[24][48];
    static u32 xtypes[24];
    u32 nx = extra && extra[0] ? rs_parse_extra(extra, xnames, xtypes, 16) : 0;
    if (g_rs_pack[0]) {
        /* own section list: none of the base fighter's names */
        nx = rs_parse_extra(g_rs_pack, xnames, xtypes, 24);
        bn = 0;
    }
    if (bn + nx != nsec || (u32)got < 0x20 + 16 * nsec) {
        printf("[roster] %s: %s has %u sections, base fighter %u has %u + %u extra\n", name, path, nsec, base, bn, nx);
        return (u32 *)0;
    }

    /* new pack descriptor + its own copies of the records (they point back at their pack) */
    u32 *pack = (u32 *)game_alloc((3 + 3 * nsec + 3) * 4, 16u);
    u32 *recs = (u32 *)game_alloc((nsec + 1) * 12, 16u);
    const char *base_name = file;
    for (const char *c = file; *c; c++) if (*c == '/') base_name = c + 1;
    const u32 *brec0 = (const u32 *)bpack[0];
    recs[0] = (u32)rs_strdup_game(base_name);
    recs[1] = (u32)pack;
    recs[2] = brec0[2];
    pack[0] = (u32)recs;
    pack[1] = 0;
    pack[2] = 0;
    for (u32 i = 0; i < nsec; i++) {
        u32 *r = recs + 3 * (i + 1);
        if (i < bn) {
            const u32 *br = (const u32 *)bpack[3 + 3 * i];
            r[0] = br[0];
            r[2] = br[2];
        } else {
            r[0] = (u32)rs_strdup_game(xnames[i - bn]);
            r[2] = xtypes[i - bn];
        }
        r[1] = (u32)pack;
        pack[3 + 3 * i] = (u32)r;
        pack[4 + 3 * i] = *(u32 *)(hdr + 0x20 + 16 * i);
        pack[5 + 3 * i] = *(u32 *)(hdr + 0x24 + 16 * i);
    }
    pack[3 + 3 * nsec] = pack[4 + 3 * nsec] = pack[5 + 3 * nsec] = 0;

    if (g_rs_npacks >= sizeof(g_rs_packs) / sizeof(g_rs_packs[0])) printf("[roster] too many packs, %s not registered\n", base_name);
    else {
        g_rs_packs[g_rs_npacks] = pack;
        g_rs_nsec[g_rs_npacks++] = nsec;
    }
    printf("[roster] %s: pack %s, %u sections\n", name, base_name, nsec);
    return pack;
}

/* `alt_file` / `alt_pack`: the alternate costume's own pack (e.g. GameCube goro_alt.ssf: sections
 * goro_alt.sec / goro_alt_ap.sec / goro_alt_anims.sec instead of goro*.sec; the alt startup script
 * looks those names up, so pointing the alt costume at the main pack broke his moves). */
static char g_rs_alt_file[200];
static char g_rs_alt_pack[1200];

static u32 rs_add_fighter(const char *ini_path, const char *name, u32 base, const char *file, const char *extra, u32 replace) {
    if (replace < RS_ORIG_N) base = replace;     /* take over an existing fighter: its own pack is the base */
    if (replace < RS_ORIG_N && !file[0]) {
        /* only an alternate costume (or only specials / portrait): the fighter's own pack stays */
        if (g_rs_alt_file[0]) {
            u32 *a = rs_build_pack(ini_path, name, base, g_rs_alt_file, extra);
            if (a) ((u32 *)(g_rs_table + replace * 16u))[2] = (u32)a;
        }
        g_rs_replaced++;
        return replace;
    }
    if ((replace >= RS_ORIG_N && g_rs_new >= RS_MAX_NEW) || base >= RS_ORIG_N || !file[0] || (!name[0] && replace >= RS_ORIG_N)) return 0;
    u32 *pack = rs_build_pack(ini_path, name, base, file, extra);
    if (!pack) return 0;
    u32 *alt = pack;
    if (g_rs_alt_file[0]) {
        static char main_list[1200];
        str_copy_lim(main_list, sizeof(main_list), g_rs_pack);
        if (g_rs_alt_pack[0]) str_copy_lim(g_rs_pack, sizeof(g_rs_pack), g_rs_alt_pack);
        u32 *a = rs_build_pack(ini_path, name, base, g_rs_alt_file, extra);
        str_copy_lim(g_rs_pack, sizeof(g_rs_pack), main_list);
        if (a) alt = a;
        else printf("[roster] %s: alt costume uses the main pack\n", name);
    }
    const char *base_name = file;
    for (const char *c = file; *c; c++) if (*c == '/') base_name = c + 1;
    const u32 *bentry = (const u32 *)(RS_TABLE + base * 16u);
    u32 nsec = 0;
    while (pack[3 + 3 * nsec]) nsec++;
    if (replace < RS_ORIG_N) {
        /* existing fighter (e.g. a built-in MKDA fighter getting specials + a fatality section):
         * same name / move module, both costumes now read from the mod's rebuilt pack */
        u32 *e = (u32 *)(g_rs_table + replace * 16u);
        e[1] = (u32)pack;
        e[2] = (u32)alt;
        g_rs_replaced++;
        printf("[roster] fighter %u taken over by %s (%u sections)\n", replace, base_name, nsec);
        return replace;
    }
    u32 id = g_rs_count;
    u32 *e = (u32 *)(g_rs_table + id * 16u);
    str_copy_lim(g_rs_names[g_rs_new], sizeof(g_rs_names[0]), name);
    e[0] = (u32)rs_strdup_game(g_rs_names[g_rs_new]);
    e[1] = (u32)pack;
    e[2] = (u32)alt;
    e[3] = g_rs_module[0] ? (u32)rs_strdup_game(g_rs_module) : bentry[3];
    g_rs_new++;
    g_rs_count++;
    printf("[roster] fighter %u = %s (moves/anims of fighter %u, pack %s, %u sections)\n",
           id, name, base, base_name, nsec);
    for (const char *c = file; *c; c++) if (!memcmp(c, "da_subzero.", 11)) g_rs_freezer = id;
    return id;
}

/* ---------------------------------------------------------------- special moves
 * The four attack-button handlers (FUN_00147f20 / 00148410 / 001487a0 / 00148b40, buttons 1-4,
 * called through 0x14a070 with the button number) each switch on the fighter id
 * (*(0x5FE9E0) + 0x1AC) and pass a per-fighter table to the input matcher FUN_0008af10. Ids above
 * the switch range take the default branch, so its `ja default` is redirected to rs_sp_stubN, which
 * calls the matcher with the roster fighter's own table. Table entry (CLAUDE.md B9):
 * {u32 cond (0 = always), u32 0x3000000 | window (function # in the fighter's main module),
 *  u32 func#, direction words 0x80000001 fwd / 2 back / 3 up / 4 down, in input order}; 0xffffffff ends. */
static u32 g_rs_sp_lim[RS_IDS][4];           /* same without `taunt` entries (used once 3 taunts are done) */
static u32 g_rs_air[RS_IDS][4];              /* air specials (roster `air =`), checked while jumping */
static u32 g_rs_hk[RS_IDS][4];               /* hara-kiri inputs (roster `harakiri =`), checked while dizzy */
static int g_rs_build_air, g_rs_build_partner;
static u32 g_rs_sp2[RS_IDS][4], g_rs_air2[RS_IDS][4], g_rs_hk2[RS_IDS][4];   /* the second character's (partner_special ...) */
static u32 g_rs_sp[RS_IDS][4];               /* game-arena table per fighter id and button, 0 = none
                                          * (ids 30-40 too: handlers 1-3 switch only on ids 0-29;
                                          * handler 4 (B) still switches on 3-33, apply_specials points its 30-33 here) */

static int rs_word(const char **pp, char *out, u32 max) {
    const char *p = *pp;
    while (*p == ' ' || *p == '\t' || *p == ',') p++;
    u32 n = 0;
    while (*p && *p != ' ' && *p != '\t' && *p != ',') { if (n + 1 < max) out[n++] = *p; p++; }
    out[n] = 0;
    *pp = p;
    return n > 0;
}

static u32 rs_num(const char *w) {
    u32 v = 0;
    if (w[0] == '0' && (w[1] == 'x' || w[1] == 'X')) {
        for (w += 2; *w; w++) {
            u32 d = (*w >= '0' && *w <= '9') ? (u32)(*w - '0') : (*w >= 'a' && *w <= 'f') ? (u32)(*w - 'a' + 10)
                  : (*w >= 'A' && *w <= 'F') ? (u32)(*w - 'A' + 10) : 99u;
            if (d > 15) break;
            v = v * 16 + d;
        }
    } else {
        for (; *w >= '0' && *w <= '9'; w++) v = v * 10 + (u32)(*w - '0');
    }
    return v;
}

static void rs_build_specials(u32 id, const char *fname, char sp[][96], u32 n) {
    if (!n) return;
    static u32 words[4][RS_MAX_SPECIAL * 16 + 1], lim[4][RS_MAX_SPECIAL * 16 + 1];
    u32 nw[4] = {0, 0, 0, 0}, nl[4] = {0, 0, 0, 0}, ntaunt = 0;
    for (u32 i = 0; i < n; i++) {
        const char *p = sp[i];
        int partner = p[0] == '%';                          /* '%' = the second character's (sidekick fighters) */
        if (partner) p++;
        if (partner != g_rs_build_partner) continue;
        int air = p[0] == '^' ? 1 : p[0] == '~' ? 2 : 0;    /* '^' air special, '~' hara-kiri */
        if (air) p++;
        if (air != g_rs_build_air) continue;
        int fatal = p[0] == '!';
        if (fatal) p++;
        char w[32];
        if (!rs_word(&p, w, sizeof(w))) continue;
        u32 btn = rs_streq_ci(w, "x") ? 1 : rs_streq_ci(w, "y") ? 2 : rs_streq_ci(w, "a") ? 3
                : rs_streq_ci(w, "b") ? 4 : rs_num(w);
        if (air == 2) str_copy_lim(w, sizeof(w), "3");     /* hara-kiri: no function # (record 3 of the fatality table) */
        if (btn < 1 || btn > 4 || (air != 2 && !rs_word(&p, w, sizeof(w)))) {
            printf("[roster] %s: bad special '%s' (button x/y/a/b, function #, inputs)\n", fname, sp[i]);
            continue;
        }
        u32 func = rs_num(w), window = (fatal || air == 2) ? 50u : 25u, busy = 0, dirs[12], nd = 0;
        int bad = func == 0 || (fatal && func > 2), taunt = 0;
        while (rs_word(&p, w, sizeof(w))) {
            u32 d = rs_streq_ci(w, "f") || rs_streq_ci(w, "forward") ? 1u : rs_streq_ci(w, "b") || rs_streq_ci(w, "back") ? 2u
                  : rs_streq_ci(w, "u") || rs_streq_ci(w, "up") ? 3u : rs_streq_ci(w, "d") || rs_streq_ci(w, "down") ? 4u : 0u;
            if (d && nd < 12) dirs[nd++] = 0x80000000u | d;
            else if ((w[0] == 'w' || w[0] == 'W') && w[1] && w[6] == '=') window = rs_num(w + 7);
            else if (w[0] == 'i' && w[1] == 'd' && w[2] == '=') busy = rs_num(w + 3);   /* not while this move's timer (script n197) runs */
            else if (rs_streq_ci(w, "taunt")) taunt = 1;
            else bad = 1;
        }
        if (bad || !nd) { printf("[roster] %s: bad special '%s'\n", fname, sp[i]); continue; }
        u32 *t = words[btn - 1];
        u32 k = nw[btn - 1];
        if (air == 2) {   /* the game's own hara-kiri entries (tables 0x3F61F0..): {0x3ffffffd, native 0x32, 0x147d50} */
            t[k++] = 0x3FFFFFFDu;
            t[k++] = 0x1000000u | (window & 0xFFFFu);
            t[k++] = 0x00147D50u;
        } else if (fatal) {      /* the game's own fatality entries: {0x3ffffffe, native 0x32, 0x147c10/0x147cb0} */
            t[k++] = 0x3FFFFFFEu;
            t[k++] = 0x1000000u | (window & 0xFFFFu);
            t[k++] = func == 1 ? 0x00147C10u : 0x00147CB0u;
        } else {
            t[k++] = busy;
            t[k++] = 0x3000000u | (window & 0xFFFFu);
            t[k++] = func;
        }
        for (u32 j = 0; j < nd; j++) t[k++] = dirs[j];   /* in input order (Bo' Rai Cho's B,F puke = {back, forward}) */
        if (taunt) ntaunt++;
        else for (u32 j = nw[btn - 1]; j < k; j++) lim[btn - 1][nl[btn - 1]++] = t[j];
        nw[btn - 1] = k;
        if (air == 2) printf("[roster] %s: hara-kiri on button %u, %u inputs\n", fname, btn, nd);
        else if (fatal) printf("[roster] %s: fatality %u on button %u, %u inputs\n", fname, func, btn, nd);
        else printf("[roster] %s: %s%s on button %u -> main module function #%u, %u inputs\n", fname, g_rs_build_partner ? "second character's " : "",
                    g_rs_build_air ? "air special" : "special", btn, func, nd);
    }
    for (u32 b = 0; b < 4; b++) {
        if (!nw[b]) continue;
        u32 *t = (u32 *)game_alloc((nw[b] + 1) * 4u, 16u);
        for (u32 j = 0; j < nw[b]; j++) t[j] = words[b][j];
        t[nw[b]] = 0xFFFFFFFFu;
        if (id < RS_IDS && g_rs_build_partner) (g_rs_build_air == 2 ? g_rs_hk2 : g_rs_build_air ? g_rs_air2 : g_rs_sp2)[id][b] = (u32)t;
        else if (id < RS_IDS) (g_rs_build_air == 2 ? g_rs_hk : g_rs_build_air ? g_rs_air : g_rs_sp)[id][b] = (u32)t;
        if (ntaunt && id < RS_IDS && !g_rs_build_air && !g_rs_build_partner) {
            u32 *l = (u32 *)game_alloc((nl[b] + 1) * 4u, 16u);
            for (u32 j = 0; j < nl[b]; j++) l[j] = lim[b][j];
            l[nl[b]] = 0xFFFFFFFFu;
            g_rs_sp_lim[id][b] = (u32)l;
        }
    }
}

/* called by rs_sp_stubN when the fighter id is past the handler's switch range */
__attribute__((used)) static u32 rs_special_table(u32 button) ASM_NAME(rs_special_table);
__attribute__((used)) static u32 rs_special_table(u32 button) {
    u32 fighter = *(u32 *)0x005FE9E0u;
    if (!fighter || button < 1 || button > 4) return 0;
    u32 id = *(u32 *)(fighter + 0x1ACu);
    if (id >= RS_IDS || id == RS_NONE) return 0;
    static u32 logged;
    if (getenv("MKD_DBG_SPECIAL") && logged < 200) {
        logged++;
        printf("[special] fighter %u button %u table %08X\n", id, button, g_rs_sp[id][button - 1]);
    }
    if (rs_partner_active(fighter)) return g_rs_sp2[id][button - 1];   /* the second character's own moves */
    if (g_rs_sp_lim[id][button - 1]) {
        int p = rs_cur_player(fighter);
        if (p < 0) p = rs_cur_player(*(volatile u32 *)0x005FE9DCu);
        if (p >= 0 && g_rs_taunts[p] >= 3u) return g_rs_sp_lim[id][button - 1];
    }
    return g_rs_sp[id][button - 1];
}

#define RS_SP_STUB(n, cont, deflt) \
    "rs_sp_stub" #n ":\n" \
    XJBE(cont)            /* flags from the handler's own `cmp id, max` */ \
    "pushad\n" \
    "push " #n "\n" \
    "call rs_special_table\n" \
    "add esp, 4\n" \
    "mov DWORD PTR [esp+28], eax\n" \
    "popad\n" \
    "test eax, eax\n" \
    "jz 1f\n" \
    "push eax\n" \
    XCALL("0x0008af10") \
    "add esp, 4\n" \
    "1: " XJMP(deflt)
void rs_sp_stub1(void) ASM_NAME(rs_sp_stub1); void rs_sp_stub2(void) ASM_NAME(rs_sp_stub2); void rs_sp_stub3(void) ASM_NAME(rs_sp_stub3); void rs_sp_stub4(void) ASM_NAME(rs_sp_stub4);
__asm__(
    ".intel_syntax noprefix\n"
    RS_SP_STUB(1, "0x00147ffc", "0x001482ab")
    RS_SP_STUB(2, "0x001484ef", "0x001486cf")
    RS_SP_STUB(3, "0x001488ba", "0x00148a78")
    RS_SP_STUB(4, "0x00148c52", "0x00148e75")
    /* button 4 switches on ids 3..33; its jump-table entries for 30..32 (the built-in MKDA
     * fighters Jax, Raiden, Quan Chi) are the default case: they enter the stub with "above" flags */
    "rs_sp_b_thunk:\n"
    "test esp, esp\n"
    "jmp rs_sp_stub4\n"
    ".att_syntax prefix\n"
);
void rs_sp_b_thunk(void) ASM_NAME(rs_sp_b_thunk);

/* Hara-kiri: the loser's dizzy loop FUN_0013EE00 calls FUN_0013EEF0 every tick, which checks the buttons
 * X / Y / A / B (game input events 7 / 4 / 6 / 5) and per fighter id (ids 0-27 only) matches one entry
 * {0x3ffffffd, 0x1000032, 0x147D50 (start FUN_00077400 = fatality-table record 3), directions}. Roster
 * fighters with `harakiri =` lines are checked here instead. */
__attribute__((used)) static u32 rs_hk_check(void) ASM_NAME(rs_hk_check);
__attribute__((used)) static u32 rs_hk_check(void) {
    u32 fighter = *(u32 *)0x005FE9E0u;
    if (!fighter) return 0;
    u32 id = *(u32 *)(fighter + 0x1ACu);
    { static u32 n; if (getenv("MKD_DBG_SPECIAL") && (n++ % 60u) == 0u) printf("[harakiri] dizzy check, fighter %u\n", id); }
    if (id >= RS_IDS) return 0;
    u32 (*hk)[4] = rs_partner_active(fighter) ? g_rs_hk2 : g_rs_hk;
    if (!(hk[id][0] | hk[id][1] | hk[id][2] | hk[id][3])) return g_rs_pair[id] ? 1 : 0;
    static const u32 ev[4] = { 7u, 4u, 6u, 5u };
    for (u32 b = 0; b < 4; b++)
        if (hk[id][b] && ((u32 (*)(u32))0x00070610u)(ev[b])) {
            if (getenv("MKD_DBG_SPECIAL")) printf("[harakiri] fighter %u button %u: table %08X\n", id, b + 1, hk[id][b]);
            ((void (*)(u32))0x0008AF10u)(hk[id][b]);
            break;
        }
    return 1;
}
void rs_hk_stub(void) ASM_NAME(rs_hk_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_hk_stub:\n"                       /* replaces 0x13EEF0: push ebp; mov ebp, esp; sub esp, 0x10 */
    "pushad\n"
    "call rs_hk_check\n"
    "test eax, eax\n"
    "popad\n"
    "jnz 1f\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x10\n"
    XJMP("0x0013eef6")
    "1: ret\n"
    ".att_syntax prefix\n"
);
/* Sidekick fighters (roster `sidekick =`). The leaving body's exit FUN_0016AC30 plays main anim slot 0 / 11
 * (Noob-Smoke's SS_smoke_1_into / BI_male_2); a mod pair has its own specials there or nothing, so for
 * those ids the body is just hidden (0x130500). Returns a float like the original (the caller pops it). */
__attribute__((used)) static u32 rs_sk_exit(u32 f) ASM_NAME(rs_sk_exit);
__attribute__((used)) static u32 rs_sk_exit(u32 f) {
    u32 id = f ? *(volatile u32 *)(f + 0x1ACu) : 0xFFFFFFFFu;
    if (id >= RS_IDS || !g_rs_pair[id]) return 0;
    u32 o = *(volatile u32 *)(f + 0x6F4u);
    if (o && *(volatile u32 *)(o + 4u) == *(volatile u32 *)(f + 0x6F8u)) ((void (*)(u32))0x00130500u)(o);
    if (getenv("MKD_DBG_SPECIAL")) printf("[sidekick] fighter %u: other character out (%s active)\n", id,
                                         *(volatile u32 *)(f + 0x704u) ? "second" : "first");
    return 1;
}
void rs_sk_exit_stub(void) ASM_NAME(rs_sk_exit_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_sk_exit_stub:\n"                 /* replaces 0x16AC30: push ebp; mov ebp, esp; sub esp, 0x24 */
    "pushad\n"
    "push dword ptr [esp + 36]\n"
    "call rs_sk_exit\n"
    "add esp, 4\n"
    "test eax, eax\n"
    "popad\n"
    "jnz 1f\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x24\n"
    XJMP("0x0016ac36")
    "1: fld1\n"
    "ret\n"
    ".att_syntax prefix\n"
);
/* Noob-Smoke's round intro / partner entrance FUN_001442C0 (process 0xC028 / 0xC029, started from 0x14424A /
 * 0x14428D) shows the sidekick, plays main anim slot 0 on it and waits for a frame of that anim before hiding it;
 * on a mod pair slot 0 is one of its own moves (or nothing), the wait never ended and the second character stood
 * next to the first one all fight (Arcade). For mod pairs the process just hides it. */
__attribute__((used)) static u32 rs_sk_intro(void) ASM_NAME(rs_sk_intro);
__attribute__((used)) static u32 rs_sk_intro(void) {
    u32 pr = *(volatile u32 *)0x005FF3D8u, f = pr ? *(volatile u32 *)(pr + 8u) : 0u;
    u32 id = f ? *(volatile u32 *)(f + 0x1ACu) : 0xFFFFFFFFu;
    if (id >= RS_IDS || !g_rs_pair[id]) return 0;
    u32 o = *(volatile u32 *)(f + 0x6F4u);
    if (o && *(volatile u32 *)(o + 4u) == *(volatile u32 *)(f + 0x6F8u)) ((void (*)(u32))0x00130500u)(o);
    if (getenv("MKD_DBG_SPECIAL")) printf("[sidekick] fighter %u: intro, other character hidden\n", id);
    return 1;
}
void rs_sk_intro_stub(void) ASM_NAME(rs_sk_intro_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_sk_intro_stub:\n"                /* replaces 0x1442C0: push ebp; mov ebp, esp; sub esp, 0xb0 */
    "pushad\n"
    "call rs_sk_intro\n"
    "test eax, eax\n"
    "popad\n"
    "jnz 1f\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0xb0\n"
    XJMP("0x001442c9")
    "1: fld dword ptr [0x00380b04]\n"    /* the value the process returns when it is done */
    "ret\n"
    ".att_syntax prefix\n"
);
/* records 4-6 of a 6-record *_fat_data_tbl belong to the second character: player data +0x84 is pointed
 * at them while it is out (fatality start 0x77040 / 0x77220 / hara-kiri 0x77400 read +0x84) */
/* show one character of a pair body: like FUN_00170000(obj, which), but only by the partner bit 0x400 (it also
 * always hid materials whose id ends in 6-9 as dismemberment caps; editor bodies take the base fighter's ids per
 * picture slot, so the second character's shirt front with the belt slot's id 0x92 was never drawn: user report Dec 31).
 * Real caps (the base's stump material) keep the flag the game gives them. which = 1 first, 0 partner. */
static void rs_show_half(u32 obj, u32 which) {
    u32 clump = *(volatile u32 *)(obj + 0x18u);
    if (!clump) return;
    u32 head = clump + 8u, offf = CYU(0x003F5E04u), offx = CYU(0x0045DF50u);
    int guard = 0;
    for (u32 n = *(volatile u32 *)head; n && n != head && guard < 64; n = *(volatile u32 *)n, guard++) {
        u32 geo = *(volatile u32 *)(n - 40u);
        if (!geo) continue;
        u32 cnt = *(volatile u32 *)(geo + 0x24u), list = *(volatile u32 *)(geo + 0x20u);
        for (u32 k = 0; k < cnt && k < 256u; k++) {
            u32 mat = *(volatile u32 *)(list + 4u * k);
            if (!mat) continue;
            u32 id = *(volatile u32 *)(mat + offf);
            if ((id & 0xBFFu) % 10u > 5u && (id & 0x400u) == 0u) continue;   /* first character: caps as the game has them */
            int partner = (id & 0x400u) != 0u;
            volatile u32 *fl = (volatile u32 *)(mat + offx + 0x2Cu);
            if (partner == (which == 0u)) *fl &= ~1u; else *fl |= 1u;
        }
    }
}
static void rs_sk_tick(void) {
    static u32 pd0[2], tab0[2], mo0[2];
    for (int p = 0; p < 2; p++) {
        u32 f = rs_fighter(p);
        u32 id = f ? *(volatile u32 *)(f + 0x1ACu) : 0xFFFFFFFFu;
        if (id >= RS_IDS || !g_rs_pair[id]) { pd0[p] = 0; mo0[p] = 0; continue; }
        /* Which character is out follows the style slot (roster partner_styles): the one body shows that
         * character's materials (FUN_00170000(obj, 1) = the first one's, 0 = the partner's, bit 0x400). No
         * engine sidekick (Dec 31: the pack's player data no longer claims one): the engine's Noob-Smoke swap
         * traded two bodies, ran the partner in from off-screen and slid the new character back (reaction
         * 0x7C, natives 715-717), user report "he just walks off screen". */
        u32 rec = *(volatile u32 *)(f + 0x18u), mo = rec ? *(volatile u32 *)(rec + 0x5Cu) : 0u;
        int slot = (int)*(volatile u32 *)(f + 0x2D8u);
        if (mo && slot >= 0 && slot <= 2) {
            u32 want = (g_rs_pstyle[id] >> slot) & 1u;
            if (mo != mo0[p] || (*(volatile u32 *)(f + 0x704u) ? 1u : 0u) != want) {
                if (mo == mo0[p]) {
                    ((void (*)(int))0x001B6F70u)(0xDF0);          /* Noob-Smoke's swap sound */
                    if (getenv("MKD_DBG_SPECIAL")) printf("[sidekick] fighter %u: style %d -> %s character\n", id, slot + 1, want ? "second" : "first");
                }
                *(volatile u32 *)(f + 0x704u) = want;
                rs_show_half(mo, want ? 0u : 1u);
                mo0[p] = mo;
            }
        }
        {   /* an engine sidekick (packs built before Dec 31) stays parked 30 m under the floor */
            u32 so = *(volatile u32 *)(f + 0x6F4u);
            if (mo && so && so != mo && *(volatile u32 *)(so + 4u) == *(volatile u32 *)(f + 0x6F8u) && *(volatile u32 *)(f + 0x708u)) {
                *(float *)(so + 0xA0) = *(float *)(mo + 0xA0);
                *(float *)(so + 0xA4) = CYF(0x00620F54u) - 30.0f;
                *(float *)(so + 0xA8) = *(float *)(mo + 0xA8);
                *(float *)(so + 0xB0) = *(float *)(so + 0xB4) = *(float *)(so + 0xB8) = 0.0f;
            }
        }
        if (g_rs_pair[id] != 2) continue;
        u32 pd = *(volatile u32 *)(f + 0x6C0u);
        if (!pd) continue;
        if (pd != pd0[p]) { pd0[p] = pd; tab0[p] = *(volatile u32 *)(pd + 0x84u); }
        if (!tab0[p]) continue;
        u32 want = tab0[p] + (rs_partner_active(f) ? 0x48u : 0u);
        if (*(volatile u32 *)(pd + 0x84u) != want) {
            *(volatile u32 *)(pd + 0x84u) = want;
            if (getenv("MKD_DBG_SPECIAL")) printf("[sidekick] player %d: fatality records of the %s character\n", p + 1, want == tab0[p] ? "first" : "second");
        }
    }
}
/* The style button (FUN_00144A00 = next style) swaps the characters, as Noob-Smoke's styles do: when the new
 * style belongs to the other character, FUN_0016AF50(fighter, 0) trades the bodies (0 = no sound and no
 * second style change, which FUN_0016AF50(.., 1) would start). */
void rs_next_style_orig(u32 f) ASM_NAME(rs_next_style_orig);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_next_style_orig:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0xc\n"
    XJMP("0x00144a06")
    ".att_syntax prefix\n"
);
/* FUN_0016AF50(fighter, sound) = the swap; returns a float (callers pop it) */
float rs_swap_orig(u32 f, u32 snd) ASM_NAME(rs_swap_orig);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_swap_orig:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x7c\n"
    XJMP("0x0016af56")
    ".att_syntax prefix\n"
);
static void rs_next_style(u32 f) {
    rs_next_style_orig(f);      /* the character swap itself follows the style slot in rs_sk_tick */
}
/* The game's style-change script swaps on EVERY style press for a fighter with a sidekick (native 715 ->
 * FUN_0016AF50(f, 2): bodies traded, then FUN_00144A00); that only fits Noob-Smoke's two styles. For mod
 * pairs a swap with a sound (715 / 716 / 717 / 1100) becomes "next style, swap if it is the other
 * character's" (rs_next_style). */
static float rs_swap(u32 f, u32 snd) {
    u32 id = f ? *(volatile u32 *)(f + 0x1ACu) : 0xFFFFFFFFu;
    if (snd && id < RS_IDS && g_rs_pair[id]) {
        rs_next_style(f);
        return 1.0f;
    }
    return rs_swap_orig(f, snd);
}
/* natives 715 / 716 / 717 (FUN_0016B850 / B8E0 / BA20(fighter)): swap, then reaction 0x7C (Noob-Smoke's tag-in
 * run) or the new character placed 3 m from / behind the opponent. For mod pairs only the in-place swap (the
 * reaction slid the new character ~2 m back: user report Dec 31 "he just walks off screen"). */
__attribute__((used)) static u32 rs_sk_native(u32 f) ASM_NAME(rs_sk_native);
__attribute__((used)) static u32 rs_sk_native(u32 f) {
    u32 id = f ? *(volatile u32 *)(f + 0x1ACu) : 0xFFFFFFFFu;
    if (id >= RS_IDS || !g_rs_pair[id]) return 0;
    rs_next_style(f);
    return 1;
}
#define RS_SK_NAT(name, frame, cont) \
    void name(void) ASM_NAME(name); \
    __asm__(".intel_syntax noprefix\n" #name ":\n" \
            "pushad\n" "push dword ptr [esp + 36]\n" "call rs_sk_native\n" "add esp, 4\n" "test eax, eax\n" "popad\n" \
            "jnz 1f\n" "push ebp\n" "mov ebp, esp\n" "sub esp, " #frame "\n" XJMP(cont) \
            "1: fld1\n" "ret\n" ".att_syntax prefix\n");
RS_SK_NAT(rs_sk_n715, 0x10, "0x0016b856")
RS_SK_NAT(rs_sk_n716, 0x30, "0x0016b8e6")
RS_SK_NAT(rs_sk_n717, 0x3c, "0x0016ba26")
static void apply_sidekicks(void) {
    static int done;
    u32 any = 0;
    for (u32 i = 0; i < RS_IDS; i++) any |= g_rs_pair[i];
    if (!any || done) return;
    done = 1;
    patch_jmp(0x0016AC30u, (void *)rs_sk_exit_stub);
    patch_jmp(0x00144A00u, (void *)rs_next_style);
    patch_jmp(0x0016AF50u, (void *)rs_swap);
    patch_jmp(0x001442C0u, (void *)rs_sk_intro_stub);
    patch_jmp(0x0016B850u, (void *)rs_sk_n715);
    patch_jmp(0x0016B8E0u, (void *)rs_sk_n716);
    patch_jmp(0x0016BA20u, (void *)rs_sk_n717);
    printf("[roster] sidekick fighters: exit hook in\n");
}
static void apply_harakiri(void) {
    u32 any = 0;
    for (u32 i = 0; i < RS_IDS; i++) for (u32 b = 0; b < 4; b++) any |= g_rs_hk[i][b] | g_rs_hk2[i][b];
    if (!any) return;
    static const u8 pro[6] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x10 };
    if (*(u8 *)0x0013EEF0u == 0xE9) return;
    if (memcmp((void *)0x0013EEF0u, pro, 6)) { printf("[roster] hara-kiri hook site changed, mod hara-kiris off\n"); return; }
    patch_jmp(0x0013EEF0u, (void *)rs_hk_stub);
    ((u8 *)0x0013EEF0u)[5] = 0x90;
    printf("[roster] hara-kiri inputs for mod fighters on\n");
}

/* Native 1441 (0x1AF450 -> FUN_00078610, "the fighter's weapon object") switches styles until one with a
 * weapon (FUN_001417B0) comes up; a fighter without a weapon style loops forever. Weapon hara-kiris
 * (Mileena, Nightwolf, Li Mei, Kira, Kabal, Kenshi) given to such a fighter froze the game. Now it
 * returns 0 (no object; 1442 / 1444 skip a 0 object) when no style has a weapon. */
__attribute__((used)) static void rs_nat_weapon_obj(void) {
    u32 f = *(u32 *)(*(u32 *)0x005FF46Cu + 4u), ok = 0;
    for (u32 i = 0; f && i < 3u && !ok; i++) {
        u32 st = *(u32 *)(f + 0x2CCu + 4u * i);
        if (st && ((u32 (*)(u32))0x001417B0u)(st)) ok = 1;
    }
    if (!ok) {
        static u32 n;
        if (n++ < 5) printf("[roster] native 1441: fighter %08X has no weapon style, no weapon object\n", f);
        *(u32 *)(*(u32 *)0x005FF630u + 0x2Cu) = 0;
        return;
    }
    ((void (*)(void))0x001AF450u)();
}
static void apply_weapon_guard(void) {
    u32 *slot = (u32 *)(0x003F9CF0u + 4u * (1441u - 1u));
    if (*slot == 0x001AF450u) *slot = (u32)rs_nat_weapon_obj;
}

static void apply_specials(void) {
    static const u32 site[4] = { 0x00147FF6u, 0x001484E9u, 0x001488B4u, 0x00148C4Cu };
    static const u32 deflt[4] = { 0x001482ABu, 0x001486CFu, 0x00148A78u, 0x00148E75u };
    void (*stub[4])(void) = { rs_sp_stub1, rs_sp_stub2, rs_sp_stub3, rs_sp_stub4 };
    u32 any = 0;
    for (u32 i = 0; i < RS_IDS; i++) for (u32 b = 0; b < 4; b++) any |= g_rs_sp[i][b] | g_rs_sp2[i][b];
    if (!any) return;
    for (u32 b = 0; b < 4; b++) {
        u8 *at = (u8 *)site[b];
        if (at[0] == 0xE9) continue;                 /* done already (called again by kb_register) */
        if (at[0] != 0x0F || at[1] != 0x87 || site[b] + 6u + *(u32 *)(at + 2) != deflt[b]) {
            printf("[roster] special-move hook site %08X changed, button %u specials off\n", site[b], b + 1);
            continue;
        }
        patch_jmp(site[b], (void *)stub[b]);
        at[5] = 0x90;
    }
    for (u32 id = 30; id <= 33; id++) {
        u32 *slot = (u32 *)(0x00148EC1u + 4u * (id - 3u));
        if (g_rs_sp[id][3] && *slot == (id == 33u ? 0x00148C9Eu : 0x00148E75u)) *slot = (u32)rs_sp_b_thunk;
    }
}

/* Air specials: each attack-button handler has a branch for a fighter in the air (state 0x6001) that starts
 * the jump punch / kick. The stubs check the fighter's `air =` table there first; FUN_0008af10 starts the
 * matched function and does not come back, otherwise the jump attack goes on as before. */
__attribute__((used)) static void rs_air_check(u32 button) ASM_NAME(rs_air_check);
__attribute__((used)) static void rs_air_check(u32 button) {
    u32 fighter = *(u32 *)0x005FE9E0u;
    if (!fighter || button < 1 || button > 4) return;
    u32 id = *(u32 *)(fighter + 0x1ACu);
    if (id >= RS_IDS) return;
    u32 t = rs_partner_active(fighter) ? g_rs_air2[id][button - 1] : g_rs_air[id][button - 1];
    if (!t) return;
    if (getenv("MKD_DBG_SPECIAL")) printf("[special] fighter %u button %u in the air\n", id, button);
    ((void (*)(u32))0x0008AF10u)(t);
}
#define RS_AIR_STUB(n, orig, back) \
    "rs_air_stub" #n ":\n" \
    "pushad\n" \
    "push " #n "\n" \
    "call rs_air_check\n" \
    "add esp, 4\n" \
    "popad\n" \
    orig \
    XJMP(back)
void rs_air_stub1(void) ASM_NAME(rs_air_stub1); void rs_air_stub2(void) ASM_NAME(rs_air_stub2); void rs_air_stub3(void) ASM_NAME(rs_air_stub3); void rs_air_stub4(void) ASM_NAME(rs_air_stub4);
__asm__(
    ".intel_syntax noprefix\n"
    RS_AIR_STUB(1, "push 0\npush 0x00145fa0\n", "0x00147f8b")
    RS_AIR_STUB(2, "push 0\npush 0x00145fa0\n", "0x0014847b")
    RS_AIR_STUB(3, XCALL("0x000753d0"), "0x00148819")
    RS_AIR_STUB(4, XCALL("0x000753d0"), "0x00148ba9")
    ".att_syntax prefix\n"
);

static void apply_air_specials(void) {
    static const u32 site[4] = { 0x00147F84u, 0x00148474u, 0x00148814u, 0x00148BA4u };
    static const u8 push7[7] = { 0x6A, 0x00, 0x68, 0xA0, 0x5F, 0x14, 0x00 };
    void (*stub[4])(void) = { rs_air_stub1, rs_air_stub2, rs_air_stub3, rs_air_stub4 };
    u32 any = 0;
    for (u32 i = 0; i < RS_IDS; i++) for (u32 b = 0; b < 4; b++) any |= g_rs_air[i][b] | g_rs_air2[i][b];
    if (!any) return;
    for (u32 b = 0; b < 4; b++) {
        u8 *at = (u8 *)site[b];
        int ok = b < 2 ? !memcmp(at, push7, 7) : at[0] == 0xE8 && site[b] + 5u + *(u32 *)(at + 1) == 0x000753D0u;
        if (!ok) { printf("[roster] air-special hook site %08X changed, button %u air specials off\n", site[b], b + 1); continue; }
        patch_jmp(site[b], (void *)stub[b]);
        if (b < 2) at[5] = at[6] = 0x90;
    }
    printf("[roster] air specials hooked\n");
}

/* reaction = <row> <func #> <height> <class> <flags>: hit-reaction row run from the ATTACKER's main module
 * (kind 3). Only rows Deception left as the 0x10F870 placeholder may be taken. */
/* rows past Deception's own 0x13A (GameCube Goro's 0x13A, Armageddon fighters' 0x200 + 0x40 each, tools/mka/mka_fighter.py):
 * a bigger copy of the table */
#define RS_RX_ROWS 0x1800u      /* Armageddon fighters from no 22 use rows 0xC00 + 0x40 * (no - 22) */
#define RS_RX_XBOX 0x13Au        /* rows in the XBE's table (0x3A30A0..; row 0x13A is other data) */
static u32 g_rs_rx = 0x003A30A0u;
static void rs_rx_grow(void) {
    static const u16 at[] = { 0xE7FB, 0xF531, 0xF656, 0xF88E, 0xF537, 0xF65C, 0xF894, 0xE86F, 0xF17B, 0xF191, 0xF1A7, 0xF1B6, 0xF1F6,
        0xF5AA, 0xE90F, 0xFB83, 0xE8BC, 0xEB84, 0xEBA5, 0xF005, 0xF37B, 0xF393, 0xF3A9, 0xF4CC, 0xF59D, 0xF5CA, 0xF8DA, 0xF8F4,
        0xFADA, 0xFAF2, 0xFB08 };
    if (g_rs_rx != 0x003A30A0u) return;
    u32 *n = (u32 *)game_alloc(RS_RX_ROWS * 20u, 16u);
    if (!n) return;
    memcpy(n, (void *)0x003A30A0u, RS_RX_XBOX * 20u);      /* was 0x120 rows: 0x120-0x139 (Nightwolf's charge, Shujinko's
                                                              * slam, Beetle Lair's transition, ...) were lost with MKA mods */
    for (u32 r = RS_RX_XBOX; r < RS_RX_ROWS; r++) { n[5 * r] = 1u; n[5 * r + 1] = 0x0010F870u; n[5 * r + 2] = n[5 * r + 3] = n[5 * r + 4] = 0u; }
    for (u32 i = 0; i < sizeof at / sizeof at[0]; i++) {
        u32 *q = (u32 *)(0x00190000u + at[i]);
        if (*q - 0x003A30A0u >= 20u) { printf("[roster] reaction table: unexpected code at %x\n", (u32)q); continue; }
        *q = *q - 0x003A30A0u + (u32)n;
    }
    g_rs_rx = (u32)n;
}
static void rs_set_reaction(const char *path, const char *v)
{
    u32 a[5] = { 0, 0, 0, 0, 0 };
    for (int i = 0; i < 5; i++) v = rs_numx(v, &a[i]);
    if (a[0] >= RS_RX_XBOX && a[0] < RS_RX_ROWS) rs_rx_grow();
    u32 *r = (u32 *)(g_rs_rx + 20u * a[0]);
    if (a[0] < 0x78u || (a[0] > 0xFFu && a[0] < RS_RX_XBOX) || a[0] >= RS_RX_ROWS || (a[0] >= RS_RX_XBOX && g_rs_rx == 0x003A30A0u) || !a[1]) { printf("[roster] %s: bad reaction line (row 0x%x)\n", path, a[0]); return; }
    if (r[0] != 3u && !(r[0] == 1u && r[1] == 0x0010F870u)) {
        printf("[roster] %s: reaction row 0x%x is in use (kind %u, %x), skipped\n", path, a[0], r[0], r[1]);
        return;
    }
    if (a[0] < 0x200u) printf("[roster] reaction 0x%x -> function #%u of the attacker's module\n", a[0], a[1]);
    r[0] = 3u; r[1] = a[1]; r[2] = a[2]; r[3] = a[3]; r[4] = a[4];
}

static void rs_set_styles(u32 id, const char *v) {
    for (u32 k = 0; k < 3u; k++) {
        while (*v == ' ' || *v == '\t' || *v == ',') v++;
        u32 n = 0;
        while (*v && *v != ',' && *v != ';' && *v != '\r' && n < sizeof(g_rs_styles[0][0]) - 1u) g_rs_styles[id][k][n++] = *v++;
        while (n && g_rs_styles[id][k][n - 1] == ' ') n--;
        g_rs_styles[id][k][n] = 0;
        while (*v && *v != ',' && *v != ';') v++;
        if (!*v || *v == ';') break;
    }
}

/* [art_by_name]  <NAME> = <HEAD_x> <BODY_x>: select art for another mod's fighter of that name that has none
 * (Armageddon's Moloch for Deadly Alliance's, whose disc has no picture of him) */
static struct { char name[32], head[40], body[40]; } g_rs_by_name[8];
static u32 g_rs_nby_name;
/* "... needs=<mod>" at the end of a fatality line: cut it off; is that mod switched on? */
static int rs_needs(char *v)
{
    const char *e = getenv("MKD_MOD_ROSTER");
    char *q = v;
    u32 n = 0;
    while (*q && !(q[0] == 'n' && q[1] == 'e' && q[2] == 'e' && q[3] == 'd' && q[4] == 's' && q[5] == '=')) q++;
    if (!*q) return 1;
    *q = 0;
    q += 6;
    while (q[n] > ' ') n++;
    for (; e && *e; e++)
        if (e[0] == '/' && e[n + 1] == '/' && !memcmp(e + 1, q, n)) return 1;
    return 0;
}
static void rs_art_by_name(char *s) {
    if (g_rs_nby_name >= 8u) return;
    char *d[3] = { g_rs_by_name[g_rs_nby_name].name, g_rs_by_name[g_rs_nby_name].head, g_rs_by_name[g_rs_nby_name].body };
    u32 lim[3] = { 32, 40, 40 };
    for (u32 k = 0; k < 3u; k++) {
        u32 n = 0;
        while (*s == ' ' || *s == '\t' || *s == '=') s++;
        while (*s && *s != '\r' && *s != ';' && *s != (k ? ' ' : '=') && n + 1u < lim[k]) d[k][n++] = *s++;
        while (n && d[k][n - 1] == ' ') n--;
        d[k][n] = 0;
        if (!n) return;
    }
    g_rs_nby_name++;
}
static void rs_fill_art(void) {
    for (u32 i = 0; i < g_rs_nby_name; i++)
        for (u32 id = RS_NONE + 1u; id < g_rs_count && id < RS_IDS; id++) {
            const char *a = *(const char **)(g_rs_table + id * 16u), *b = g_rs_by_name[i].name;
            if (g_rs_portrait[id][0] || !a) continue;
            while (*a && *a == *b) a++, b++;
            if (*a || *b) continue;
            str_copy_lim(g_rs_portrait[id], sizeof(g_rs_portrait[0]), g_rs_by_name[i].head);
            if (!g_rs_body[id][0]) str_copy_lim(g_rs_body[id], sizeof(g_rs_body[0]), g_rs_by_name[i].body);
        }
}

static void rs_apply_file(const char *path) {
    int fd = open(path, 0);
    if (fd < 0) { printf("[roster] can't open %s\n", path); return; }
    int got = read(fd, g_rs_buf, sizeof(g_rs_buf) - 1);
    close(fd);
    if (got <= 0) return;
    g_rs_buf[got] = 0;
    got = strip_cr(g_rs_buf, got);
    char name[32] = "", file[200] = "", extra[400] = "", portrait[40] = "", body[40] = "", abody[40] = "", styles[80] = "";
    u32 replace = 0xFFFFFFFFu;
    int in_byname = 0, in_portraits = 0, in_bodies = 0, in_abodies = 0, in_styles = 0, in_voices = 0, in_sounds = 0, voice = 0, win = 0, in_wins = 0;
    u32 vbase = 0, vbase2 = 0, pair = 0, pstyle = 0;
    static char specials[RS_MAX_SPECIAL][96];
    u32 nspecial = 0;
    u32 base = 0xFFFFFFFFu;
    int in_fighter = 0;
    char *p = g_rs_buf;
    for (;;) {
        char *eol = p;
        while (*eol && *eol != '\n') eol++;
        char save = *eol;
        *eol = 0;
        char *s = p;
        while (*s == ' ' || *s == '\t') s++;
        if (*s == '[' || save == 0) {
            if (in_fighter) {
                if (base == 0xFFFFFFFFu && replace == 0xFFFFFFFFu) printf("[roster] %s: [fighter] without base = (or replace =)\n", path);
                else {
                    u32 id = rs_add_fighter(path, name, base, file, extra, replace);
                    for (g_rs_build_partner = 0; id && g_rs_build_partner < 2; g_rs_build_partner++) {
                        rs_build_specials(id, name, specials, nspecial); g_rs_build_air = 1; rs_build_specials(id, name, specials, nspecial);
                        g_rs_build_air = 2; rs_build_specials(id, name, specials, nspecial); g_rs_build_air = 0;
                    }
                    g_rs_build_partner = 0;
                    if (id && id < RS_IDS && pair) { g_rs_pair[id] = (u8)pair; g_rs_pstyle[id] = (u8)(pstyle ? pstyle : 2u); }
                    if (id && id < RS_IDS && vbase2) g_rs_vbase2[id] = (u16)vbase2;
                    if (id) rs_order_add(id);
                    if (id && id < RS_IDS && portrait[0]) str_copy_lim(g_rs_portrait[id], sizeof(g_rs_portrait[0]), portrait);
                    if (id && id < RS_IDS && body[0]) str_copy_lim(g_rs_body[id], sizeof(g_rs_body[0]), body);
                    if (id && id < RS_IDS && abody[0]) str_copy_lim(g_rs_abody[id], sizeof(g_rs_abody[0]), abody);
                    if (id && id < RS_IDS && styles[0]) rs_set_styles(id, styles);
                    if (id && id < RS_IDS && voice) g_rs_voice[id] = voice;
                    if (id && id < RS_IDS && win) g_rs_win[id] = win;
                    for (u32 k = 0; id && k < g_rs_aswap_npend && g_rs_naswap < RS_ASWAP_MAX; k++) {
                        g_rs_aswap[g_rs_naswap].fid = (u16)id;
                        g_rs_aswap[g_rs_naswap].from = g_rs_aswap_pend[k][0];
                        g_rs_aswap[g_rs_naswap++].to = g_rs_aswap_pend[k][1];
                    }
                    if (id && id < RS_IDS && vbase) g_rs_vbase[id] = (u16)vbase;
                    if (id) mp_commit(id, path);
                }
            }
            in_fighter = (*s == '[') && rs_streq_ci(s, "[fighter]");
            in_portraits = (*s == '[') && rs_streq_ci(s, "[portraits]");
            in_byname = (*s == '[') && rs_streq_ci(s, "[art_by_name]");
            in_bodies = (*s == '[') && rs_streq_ci(s, "[bodies]");
            in_abodies = (*s == '[') && rs_streq_ci(s, "[alt_bodies]");
            in_styles = (*s == '[') && rs_streq_ci(s, "[styles]");
            in_voices = (*s == '[') && rs_streq_ci(s, "[voices]");
            in_wins = (*s == '[') && rs_streq_ci(s, "[wins]");
            in_sounds = (*s == '[') && rs_streq_ci(s, "[sounds]");
            vbase = 0; vbase2 = 0; pair = 0; pstyle = 0;
            name[0] = file[0] = extra[0] = portrait[0] = body[0] = abody[0] = styles[0] = 0;
            g_rs_pack[0] = g_rs_module[0] = g_rs_alt_file[0] = g_rs_alt_pack[0] = 0;
            replace = 0xFFFFFFFFu;
            voice = 0;
            win = 0;
            nspecial = 0;
            g_rs_aswap_npend = 0;
            mp_reset();
            base = 0xFFFFFFFFu;
        } else if (in_byname && *s && *s != ';') {
            rs_art_by_name(s);
        } else if (in_sounds && *s >= '0' && *s <= '9') {
            rs_add_sound(s);
        } else if (in_styles && *s >= '0' && *s <= '9') {
            /* [styles]  <fighter id> = NAME, NAME, NAME   (the third is the weapon style) */
            u32 id = 0;
            char *c = s;
            while (*c >= '0' && *c <= '9') id = id * 10 + (u32)(*c++ - '0');
            while (*c && *c != '=') c++;
            if (*c == '=' && id < RS_IDS) rs_set_styles(id, c + 1);
        } else if (in_wins && *s >= '0' && *s <= '9') {
            /* [wins]  <fighter id> = <index in mods/x/audio/da_wins/>  ("<name> wins") */
            u32 id = 0, v = 0;
            char *c = s;
            while (*c >= '0' && *c <= '9') id = id * 10 + (u32)(*c++ - '0');
            while (*c && *c != '=') c++;
            if (*c == '=') { c++; while (*c == ' ' || *c == '\t') c++; while (*c >= '0' && *c <= '9') v = v * 10 + (u32)(*c++ - '0'); }
            if (id < RS_IDS) g_rs_win[id] = (int)v + 1;
        } else if (in_voices && *s >= '0' && *s <= '9') {
            /* [voices]  <fighter id> = <index in mods/x/audio/da_names/> */
            u32 id = 0, v = 0;
            char *c = s;
            while (*c >= '0' && *c <= '9') id = id * 10 + (u32)(*c++ - '0');
            while (*c && *c != '=') c++;
            if (*c == '=') { c++; while (*c == ' ' || *c == '\t') c++; while (*c >= '0' && *c <= '9') v = v * 10 + (u32)(*c++ - '0'); }
            if (id < RS_IDS && *s) g_rs_voice[id] = (int)v + 1;
        } else if ((in_portraits || in_bodies || in_abodies) && *s >= '0' && *s <= '9') {
            /* [portraits]  <fighter id> = HEAD_NAME   (e.g. the built-in MKDA fighters 30-40)
             * [bodies]     <fighter id> = BODY_NAME   (big preview art next to the grid)
             * [alt_bodies] <fighter id> = <x>       (files/art/<x>.ssf: the same for the alternate costume) */
            u32 id = 0;
            char *c = s;
            while (*c >= '0' && *c <= '9') id = id * 10 + (u32)(*c++ - '0');
            while (*c && *c != '=') c++;
            if (*c == '=' && id < RS_IDS) {
                c++;
                while (*c == ' ' || *c == '\t') c++;
                char *e = c;
                while (*e && *e != ' ' && *e != ';' && *e != '\r' && *e != '\t') e++;
                char sv = *e; *e = 0;
                if (in_bodies) str_copy_lim(g_rs_body[id], sizeof(g_rs_body[0]), c);
                else if (in_abodies) str_copy_lim(g_rs_abody[id], sizeof(g_rs_abody[0]), c);
                else str_copy_lim(g_rs_portrait[id], sizeof(g_rs_portrait[0]), c);
                *e = sv;
            }
        } else if (in_fighter && *s && *s != ';' && *s != '#') {
            char *eq = s;
            while (*eq && *eq != '=') eq++;
            if (*eq == '=') {
                char *ke = eq;
                while (ke > s && (ke[-1] == ' ' || ke[-1] == '\t')) ke--;
                *ke = 0;
                char *v = eq + 1;
                while (*v == ' ' || *v == '\t') v++;
                char *ve = v;
                while (*ve && *ve != ';' && *ve != '\r') ve++;
                while (ve > v && (ve[-1] == ' ' || ve[-1] == '\t')) ve--;
                *ve = 0;
                if (rs_streq_ci(s, "name")) str_copy_lim(name, sizeof(name), v);
                else if (rs_streq_ci(s, "portrait")) str_copy_lim(portrait, sizeof(portrait), v);
                else if (rs_streq_ci(s, "body")) str_copy_lim(body, sizeof(body), v);
                else if (rs_streq_ci(s, "styles")) str_copy_lim(styles, sizeof(styles), v);
                else if (rs_streq_ci(s, "alt_body")) str_copy_lim(abody, sizeof(abody), v);
                else if (rs_streq_ci(s, "replace")) { u32 x = 0; for (char *c = v; *c >= '0' && *c <= '9'; c++) x = x * 10 + (u32)(*c - '0'); replace = x; }
                else if (rs_streq_ci(s, "anim_swap")) {
                    u32 a = 0, b = 0;
                    const char *c = rs_numx(v, &a);
                    rs_numx(c, &b);
                    if (a && b && g_rs_aswap_npend < 64u) { g_rs_aswap_pend[g_rs_aswap_npend][0] = (u16)a; g_rs_aswap_pend[g_rs_aswap_npend++][1] = (u16)b; }
                }
                else if (mp_key(s)) mp_pend(s, v);
                else if (rs_streq_ci(s, "win")) { int x = 0; for (char *c = v; *c >= '0' && *c <= '9'; c++) x = x * 10 + (*c - '0'); win = x + 1; }
                else if (rs_streq_ci(s, "voice")) { int x = 0; for (char *c = v; *c >= '0' && *c <= '9'; c++) x = x * 10 + (*c - '0'); voice = x + 1; }
                else if (rs_streq_ci(s, "voice_base")) rs_numx(v, &vbase);
                else if (rs_streq_ci(s, "partner_voice_base")) rs_numx(v, &vbase2);
                else if (rs_streq_ci(s, "sidekick")) rs_numx(v, &pair);
                else if (rs_streq_ci(s, "partner_styles")) {   /* style numbers 1-3 of the second character */
                    pstyle = 0;
                    for (const char *c = v; *c; c++) if (*c >= '1' && *c <= '3') pstyle |= 1u << (*c - '1');
                }
                else if ((rs_streq_ci(s, "partner_special") || rs_streq_ci(s, "partner_fatality") || rs_streq_ci(s, "partner_harakiri")
                          || rs_streq_ci(s, "partner_air")) && nspecial < RS_MAX_SPECIAL) {
                    /* the second character's moves: '%' + the same marker as the plain key */
                    char *d = specials[nspecial++];
                    d[0] = '%';
                    int k = 1;
                    if (rs_streq_ci(s, "partner_fatality")) d[k++] = '!';
                    else if (rs_streq_ci(s, "partner_harakiri")) d[k++] = '~';
                    else if (rs_streq_ci(s, "partner_air")) d[k++] = '^';
                    str_copy_lim(d + k, sizeof(specials[0]) - (u32)k, v);
                }
                else if (rs_streq_ci(s, "file")) str_copy_lim(file, sizeof(file), v);
                else if (rs_streq_ci(s, "extra")) str_copy_lim(extra, sizeof(extra), v);
                else if (rs_streq_ci(s, "pack")) str_copy_lim(g_rs_pack, sizeof(g_rs_pack), v);
                else if (rs_streq_ci(s, "module")) str_copy_lim(g_rs_module, sizeof(g_rs_module), v);
                else if (rs_streq_ci(s, "alt_file")) str_copy_lim(g_rs_alt_file, sizeof(g_rs_alt_file), v);
                else if (rs_streq_ci(s, "alt_pack")) str_copy_lim(g_rs_alt_pack, sizeof(g_rs_alt_pack), v);
                else if (rs_streq_ci(s, "special") && nspecial < RS_MAX_SPECIAL)
                    str_copy_lim(specials[nspecial++], sizeof(specials[0]), v);
                else if (rs_streq_ci(s, "air") && nspecial < RS_MAX_SPECIAL) {
                    specials[nspecial][0] = '^';       /* marks an air special: only while jumping */
                    str_copy_lim(specials[nspecial++] + 1, sizeof(specials[0]) - 1, v);
                }
                else if (rs_streq_ci(s, "harakiri") && !rs_needs(v))
                    printf("[roster] %s: hara-kiri left out, the mod it comes from is not active\n", name);
                else if (rs_streq_ci(s, "harakiri") && nspecial < RS_MAX_SPECIAL) {
                    specials[nspecial][0] = '~';       /* marks a hara-kiri line */
                    str_copy_lim(specials[nspecial++] + 1, sizeof(specials[0]) - 1, v);
                }
                else if (rs_streq_ci(s, "fatality") && !rs_needs(v))
                    printf("[roster] %s: fatality left out, the mod it comes from is not active\n", name);
                else if (rs_streq_ci(s, "fatality") && nspecial < RS_MAX_SPECIAL) {
                    specials[nspecial][0] = '!';       /* marks a fatality line */
                    str_copy_lim(specials[nspecial++] + 1, sizeof(specials[0]) - 1, v);
                }
                else if (rs_streq_ci(s, "reaction")) rs_set_reaction(path, v);
                else if (rs_streq_ci(s, "base")) {
                    u32 b = 0;
                    for (char *c = v; *c >= '0' && *c <= '9'; c++) b = b * 10 + (u32)(*c - '0');
                    base = b;
                }
            }
        }
        if (save == 0) break;
        p = eol + 1;
    }
}

/* replaces FUN_0017c900(s64 id): 1 = valid fighter id */
static int rs_valid_id(u32 lo, u32 hi);
/* FUN_000B1BF0 / FUN_0017C7F0: is this fighter (alt: costume) unlocked / locked? The game's masks hold 64 ids. */
static int rs_mask_bit(u32 lo, u32 hi, u32 id) { return (int)((id < 32u ? lo >> id : id < 64u ? hi >> (id - 32u) : id < g_rs_count) & 1u); }
static int rs_unlocked(u32 id, u32 alt) {
    u32 pr = CYU(0x0046CD84u) + (alt ? 0x148u : 0x140u), df = alt ? 0x00471B28u : 0x003F8FF0u;
    return rs_mask_bit(CYU(pr) | CYU(df), CYU(pr + 4u) | CYU(df + 4u), id);
}
static int g_fp_on, g_rs_locked_on;     /* fatpractice.inc.c */
static int fp_locked(u32 id);
static void fp_tick(void);
static void vc_tick(void);
static int rs_locked(u32 id, u32 alt) {
    if (!rs_valid_id(id, (u32)((i32)id >> 31))) return 1;
    if (fp_locked(id)) return 1;
    u32 a = CYU(0x0061C414u) == 6u ? 0x00601E90u : alt ? 0x00601E68u : 0x00601E60u;
    u32 d = CYU(0x0061C414u) == 6u ? 0x003F8FF8u : alt ? 0x00471B28u : 0x003F8FF0u;
    return !rs_mask_bit(CYU(a) | CYU(d), CYU(a + 4u) | CYU(d + 4u), id);
}
static int rs_valid_id(u32 lo, u32 hi) {
    if (hi != 0) return 0;
    return lo < RS_ORIG_N || (lo > RS_NONE && lo < g_rs_count);
}

static void apply_select_page2(void);
static u32 ps_make_list(void);
static void apply_script_trace(void);

/* extended master table: original 41 + room for RS_MAX_NEW; entry 41 (the game's "no fighter"
 * id, never valid) gets a harmless copy of Drahmin's entry, because empty select squares use it */
static void rs_table_setup(void) {
    u8 *t = (u8 *)game_alloc((RS_ORIG_N + RS_MAX_NEW) * 16u, 16u);
    for (u32 i = 0; i < RS_ORIG_N * 16u; i++) t[i] = ((const u8 *)RS_TABLE)[i];
    for (u32 i = 0; i < 16u; i++) t[RS_NONE * 16u + i] = t[40u * 16u + i];
    g_rs_table = (u32)t;
    g_rs_count = RS_NONE + 1u;
}

/* point the game at the moved table: code refs, id limits, valid-id check */
static u32 g_rs_bad;
static u32 g_rs_spare, g_rs_limit;        /* room for fighters added while the game runs (kreate.inc.c) */
static void kb_roster(void);
static void rs_table_commit(void) {
    g_rs_limit = g_rs_count + g_rs_spare;
    if (g_rs_limit > RS_ORIG_N + RS_MAX_NEW) g_rs_limit = RS_ORIG_N + RS_MAX_NEW;
    patch_jmp(0x0017C900u, (void *)rs_valid_id);
    patch_jmp(0x000B1BF0u, (void *)rs_unlocked);
    patch_jmp(0x0017C7F0u, (void *)rs_locked);
    g_rs_locked_on = 1;
    for (u32 i = 0; i < sizeof(g_rs_refs) / sizeof(g_rs_refs[0]); i++) {
        u32 *op = (u32 *)g_rs_refs[i];
        u32 field = *op - RS_TABLE;
        if (field > 12u || (field & 3u)) { g_rs_bad++; continue; }
        *op = g_rs_table + field;
    }
    for (u32 i = 0; i < sizeof(g_rs_limits) / sizeof(g_rs_limits[0]); i++) {
        u8 *ins = (u8 *)g_rs_limits[i];
        if (ins[0] == 0x83 && ins[1] == 0x7D && ins[3] == 0x29 && ins[4] == 0x7C) {
            /* imm8 is sign-extended: from 128 on it read as negative and the signed jl turned every fighter id away
             * (no fighter loaded at all, crash 0x16D112; Dec 31, 30+ more Armageddon fighters). Over 127 the jump
             * becomes the unsigned jb: "id below 0xFFFFFF80 + n" still keeps out -1 */
            ins[3] = (u8)g_rs_limit;
            if (g_rs_limit > 127u) ins[4] = 0x72;
        } else g_rs_bad++;
    }
}

/* Young Shujinko (id 26) has a hara-kiri in his own script (shujinko_13.mko function #3, the 3rd
 * fatality record, anims HK_Shujinko_1_* in his pack) but the game never gave him an input: the
 * dizzy-check switch (0x13EEF0) has no case 26. With Unlock NPCs he gets the adult's table
 * (0x3F64A8: down, back, down, back + A; its 0x147D50 runs record 3 of the fighter's own module).
 * Also with Unlock NPCs: his specials / fatalities / hara-kiri no longer need learning in Konquest. */
__attribute__((used)) static u32 rs_learned_free(u32 fighter) ASM_NAME(rs_learned_free);
__attribute__((used)) static u32 rs_learned_free(u32 fighter) {
    u32 mode = *(volatile u32 *)0x0061C414u;          /* 7 Konquest overworld, 8 Konquest fight */
    return fighter && *(u32 *)(fighter + 0x1ACu) == 26u && mode != 7u && mode != 8u;
}
void rs_learned_stub(void) ASM_NAME(rs_learned_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_learned_stub:\n"                 /* replaces 0x170240: push ebp; mov ebp, esp; sub esp, 8 */
    "mov eax, [esp+4]\n"
    "push eax\n"
    "call rs_learned_free\n"
    "add esp, 4\n"
    "test eax, eax\n"
    "jz 1f\n"
    "mov eax, 1\n"
    "ret\n"
    "1: push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 8\n"
    XJMP("0x00170246")
    ".att_syntax prefix\n"
);
/* Unlock NPCs: launcher setting (env MKD_UNLOCK_NPCS=1) and GAME OPTIONS > CHEATS row (rs_set_npcs, live) */
static int g_rs_npcs = -1;
static int rs_npc_on(void)
{
    if (g_rs_npcs < 0) { const char *v = getenv("MKD_UNLOCK_NPCS"); g_rs_npcs = v && v[0] == '1'; }
    return g_rs_npcs;
}
static void rs_young_shujinko(void) {
    /* test aid MKD_DBG_SHUJ_MOVES=1: FUN_00170240 (has Shujinko, id 25 / 26, learned this move in
     * Konquest? signed-in profile) always says yes; the harness has no profile signed in */
    { const char *t = getenv("MKD_DBG_SHUJ_MOVES");
      if (t && t[0] == '1') { u8 *f = (u8 *)0x00170240u; f[0] = 0xB8; f[1] = 1; f[2] = f[3] = f[4] = 0; f[5] = 0xC3;
                              printf("[roster] test aid: every Shujinko move counts as learned\n"); } }
    if (!rs_npc_on()) return;
    /* FUN_00170240 (move learned in Konquest?) applies to ids 25 and 26: with Unlock NPCs young
     * Shujinko has all his moves outside Konquest (game mode 0x61C414 == 7 overworld / 8 fight); in Konquest and for the
     * adult the game's rule stays */
    { static const u8 pro[9] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x08, 0xC7, 0x45, 0xF8 };
      if (!memcmp((void *)0x00170240u, pro, 9)) { patch_jmp(0x00170240u, (void *)rs_learned_stub); ((u8 *)0x00170240u)[5] = 0x90;
                                                   printf("[roster] young Shujinko: all moves outside Konquest\n"); } }
    if (g_rs_hk[26][0] | g_rs_hk[26][1] | g_rs_hk[26][2] | g_rs_hk[26][3]) return;
    if (*(u32 *)0x003F64A8u != 0x3FFFFFFDu) { printf("[roster] young Shujinko: hara-kiri table not found\n"); return; }
    g_rs_hk[26][2] = 0x003F64A8u;
    printf("[roster] young Shujinko: hara-kiri on button 3 (A)\n");
}

static u32 g_rs_moved_tab, g_rs_moved_cnt;
/* no new / replaced fighters: the moved table is only needed for the extra select pages (NPCs) */
static void rs_pages_only(void) {
    apply_harakiri();
    apply_sidekicks();
    if (ps_make_list() == 0) {      /* kept for Unlock NPCs switched on in game (rs_set_npcs) */
        g_rs_moved_tab = g_rs_table; g_rs_moved_cnt = g_rs_count;
        g_rs_table = RS_TABLE; g_rs_count = RS_ORIG_N; return;
    }
    rs_table_commit();
    apply_select_page2();
}
/* 0x4BC30 (blood path setup at fight load) looks up the sh_ item "ALT_BLOODPATH" when the alternate
 * costume is on and reads the result without a check. Packs without that item (stock Raiden's alt,
 * young Shujinko, who has no second costume but can still be picked with START) crashed at 0x4BCB3.
 * A missing item now falls back to "BLOODPATH". */
__attribute__((used)) static u32 rs_bloodpath(u32 obj, const char *name) {
    u32 r = ((u32 (*)(u32, const char *))0x00023970u)(obj, name);
    if (!r && name && !strcmp(name, "ALT_BLOODPATH")) {
        r = ((u32 (*)(u32, const char *))0x00023970u)(obj, "BLOODPATH");
        static u32 n;
        if (n++ < 3) printf("[roster] no ALT_BLOODPATH in this fighter's pack: using BLOODPATH (%s)\n", r ? "found" : "missing too");
    }
    return r;
}
static void apply_roster(void) {
    apply_script_trace();
    { u8 *c = (u8 *)0x0004BC90u;
      if (c[0] == 0xE8 && (u32)(0x0004BC95u + *(int32_t *)(c + 1)) == 0x00023970u) rs_patch_call(0x0004BC90u, (void *)rs_bloodpath); }
    const char *e = getenv("MKD_MOD_ROSTER");
    rs_table_setup();

    char path[512];
    while (e && *e) {
        u32 n = 0;
        while (e[n] && e[n] != '\n') n++;
        if (n > 0 && n < sizeof(path)) {
            memcpy(path, e, n);
            path[n] = 0;
            rs_apply_file(path);
        }
        e += n;
        while (*e == '\n') e++;
    }
    kb_roster();
    rs_young_shujinko();
    {   /* also with arena mods only: converted Armageddon arena scripts ask for Armageddon-only clips (92+) */
        const char *ma = getenv("MKD_MOD_ARENAS");
        int want = ma && *ma;
        for (u32 i = 0; i < RS_IDS && !want; i++) if (g_rs_vbase[i] || g_rs_vbase2[i]) want = 1;
        if (want) { patch_jmp(0x001B6EB0u, (void *)rs_plyr_snd_req); printf("[roster] fighter voice sets hooked (%u mod sounds)\n", g_rs_snd_n); }
    }
    if (!g_rs_new && !g_rs_replaced) { rs_pages_only(); return; }
    rs_fill_art();
    rs_table_commit();
    apply_gc_natives();
    apply_attack_shapes();
    rs_patch_call(0x00077975u, (void *)rs_fat_lookup);
    rs_patch_call(0x00077997u, (void *)rs_fat_lookup);
    apply_specials();
    apply_harakiri();
    apply_sidekicks();
    apply_weapon_guard();
    apply_air_specials();

    /* new fighters start unlocked: default fighter / alt-costume masks (OR'ed into the profile's) */
    for (u32 id = RS_NONE + 1u; id < g_rs_count && id < 64u; id++) {
        volatile u32 *m1 = (volatile u32 *)(id < 32 ? 0x003F8FF0u : 0x003F8FF4u);
        volatile u32 *m2 = (volatile u32 *)(id < 32 ? 0x00471B28u : 0x00471B2Cu);
        *m1 |= 1u << (id & 31u);
        *m2 |= 1u << (id & 31u);
    }
    apply_select_page2();
    printf("[roster] %u new fighter(s), ids %u..%u; master table moved to %08X%s\n",
           g_rs_new, RS_NONE + 1u, g_rs_count - 1, g_rs_table, g_rs_bad ? " (SOME CODE SITES DID NOT MATCH)" : "");
}

/* ---------------------------------------------------------------- extra select-screen pages
 * R3 (right stick click; keyboard Tab) on the character select cycles page 1 (the normal 24-square
 * grid) -> page 2 -> ... -> page 1. The extra pages hold, in this order:
 *   - with "Unlock NPCs" (launcher setting, env MKD_UNLOCK_NPCS=1): Onaga (29), Monster (28),
 *     Ghost (17), young Shujinko (26), then Deception's hidden MKDA-era fighters (ids 30-40);
 *   - every fighter a mod defines in a [fighter] section (new ids and replace = <id>), in mod load
 *     order. So the built-in MKDA fighters only appear when imported (da_builtin) or unlocked.
 * 24 per page; squares past the end get fighter id 41 (the game's "no fighter" id; rs_valid_id
 * says no, so FUN_0017c7f0 treats it as locked and the cursor skips it). Not -1: some select-screen
 * code reads the master table entry of squares the cursor passes, table[-1] is the heap header. The grid table (0x003F9210, 24 x 0x28 bytes: id, announcer sound, HEAD_x,
 * HEAD_x_LOCKED, BODY_x, body_x_alt.sec, difficulty, 3 style names) is swapped in place, so every
 * reader sees the page; it is put back when the select screen stops running.
 */
#define PS_GRID      0x003F9210u
#define PS_ENTRY     0x28u
#define PS_SQUARES   24u
#define PS_MAX_PAGES 10u
static u8  g_ps_page[PS_MAX_PAGES][PS_SQUARES * PS_ENTRY];   /* [0] = the game's own page 1 */
static u32 g_ps_npages;                                       /* incl. page 1; < 2 = no extra pages */
static u32 g_ps_cur;                                          /* page shown (0 = page 1) */
static u32 g_ps_list[(PS_MAX_PAGES - 1u) * PS_SQUARES], g_ps_nlist;
static u32 g_ps_per_page = PS_SQUARES;   /* test aid MKD_PS_PAGE_SIZE=<n>: fewer fighters per page */
static int g_ps_built;
static u32 g_ps_last_frame;
static u8  g_ps_combo_held[4];
extern u32 g_ps_frame_counter;
u32 g_ps_frame_counter;

static void ps_list_add(u32 id) {
    for (u32 i = 0; i < g_ps_nlist; i++) if (g_ps_list[i] == id) return;
    /* never a second square for a fighter of the normal grid (list is built while page 1 is in place) */
    if (!g_ps_cur)
        for (u32 i = 0; i < PS_SQUARES; i++) if (*(volatile u32 *)(PS_GRID + i * PS_ENTRY) == id) return;
    if (g_ps_nlist < sizeof(g_ps_list) / sizeof(g_ps_list[0])) g_ps_list[g_ps_nlist++] = id;
}

/* the fighters of the extra pages (see above); returns their count */
static u32 ps_make_list(void) {
    g_ps_nlist = 0;
    if (rs_npc_on()) {
        ps_list_add(29u);          /* ONAGA */
        ps_list_add(28u);          /* MONSTER */
        ps_list_add(17u);          /* GHOST (liukang_ghost) */
        ps_list_add(26u);          /* young SHUJINKO (shujinko_13, the Konquest prologue's 13-year-old) */
        for (u32 id = 30u; id <= 40u; id++) ps_list_add(id);
    }
    for (u32 i = 0; i < g_rs_norder; i++) ps_list_add(g_rs_order[i]);
    return g_ps_nlist;
}

/* ---- alternate-costume preview art (START on the select screen)
 * The process 0x17B380 loads grid entry +0x14 (a section name of pselect.ssf, body_<x>_alt.sec with one
 * 256x256 texture BODY_ALT) into slot 0x17006B / 0x17006C. Mod fighters have theirs in a one-section file
 * of their own, files/art/<x>.ssf, so pselect.ssf needn't change: the stub makes that file's pack current
 * instead. A square without alt art shows its normal BODY picture (the stub still refreshes the screen). */
static u32 g_ps_alt_pack[RS_IDS];      /* pack descriptor per fighter id */
static char g_ps_alt_name[RS_IDS][48]; /* its section name: <x>.sec */

static void ps_cat3(char *out, u32 sz, const char *a, const char *b, const char *c) {
    str_copy_lim(out, sz, a);
    str_copy_lim(out + str_len_u(out), sz - str_len_u(out), b);
    str_copy_lim(out + str_len_u(out), sz - str_len_u(out), c);
}

static u32 ps_alt_art(u32 id) {
    const char *nm = id < RS_IDS ? g_rs_abody[id] : "";
    if (!nm[0]) return 0;
    if (g_ps_alt_pack[id]) return (u32)g_ps_alt_name[id];
    char rel[80], path[600];
    ps_cat3(rel, sizeof(rel), "/art/", nm, ".ssf");
    ps_cat3(path, sizeof(path), g_disc_root, rel, "");
    mod_overlay_path(path, sizeof(path));
    u8 hdr[0x30];
    int fd = open(path, 0);
    int got = fd < 0 ? -1 : (int)read(fd, hdr, sizeof(hdr));
    if (fd >= 0) close(fd);
    if (got < 0x30 || hdr[0x14] != '0' || hdr[0x15] != '.' || hdr[0x16] != '2' || *(u32 *)(hdr + 0x10) != 1u) {
        printf("[roster] %s is not a one-section .ssf\n", path);
        return 0;
    }
    ps_cat3(g_ps_alt_name[id], sizeof(g_ps_alt_name[0]), nm, ".sec", "");
    u32 *pack = (u32 *)game_alloc(9 * 4, 16u), *recs = (u32 *)game_alloc(6 * 4, 16u);
    char *fname = (char *)game_alloc(64, 16u);
    ps_cat3(fname, 64, nm, ".ssf", "");
    recs[0] = (u32)fname;                 recs[1] = (u32)pack; recs[2] = 4u;
    recs[3] = (u32)g_ps_alt_name[id];     recs[4] = (u32)pack; recs[5] = 1u;
    pack[0] = (u32)recs; pack[1] = pack[2] = 0;
    pack[3] = (u32)(recs + 3); pack[4] = *(u32 *)(hdr + 0x20); pack[5] = *(u32 *)(hdr + 0x24);
    pack[6] = pack[7] = pack[8] = 0;
    g_ps_alt_pack[id] = (u32)pack;
    return (u32)g_ps_alt_name[id];
}

__attribute__((used)) static u32 rs_alt_art_pack(const char *name) ASM_NAME(rs_alt_art_pack);
__attribute__((used)) static u32 rs_alt_art_pack(const char *name) {
    if (!name) return 0;
    for (u32 i = 0; i < RS_IDS; i++)      /* every fighter id (was 64: ids from 64 on never found their art) */
        if (g_ps_alt_pack[i] && name == g_ps_alt_name[i]) return g_ps_alt_pack[i];
    return 0x003900F8u;                   /* pselect.ssf */
}
void rs_altart_stub(void) ASM_NAME(rs_altart_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_altart_stub:\n"                  /* replaces 0x17B3D9: push 0x3900F8 */
    "push DWORD PTR [ebp-8]\n"
    "call rs_alt_art_pack\n"
    "add esp, 4\n"
    "test eax, eax\n"
    "jz 1f\n"
    "push eax\n"
    XJMP("0x0017b3de")
    "1: mov edx, DWORD PTR [ebp-4]\n"
    "mov DWORD PTR [edx], 0\n"
    XJMP("0x0017b42c")                   /* refresh (0x15AF90) like a found picture: FUN_0017bcf0 then shows the
                                            square's normal BODY picture instead of the previous alt one */
    ".att_syntax\n");

static void ps_build_pages(void) {
    memcpy(g_ps_page[0], (const void *)PS_GRID, sizeof(g_ps_page[0]));
    static char blank[] = " ";
    static char head[] = "HEAD_KENSHI_LOCKED";     /* silhouette: fighters without portrait art, empty squares */
    static char ghost_head[] = "HEAD_LIUKANG", ghost_body[] = "BODY_LIUKANG", no_body[] = "BODY_NONE";
    static char locked[RS_IDS][48];
    for (u32 pg = 1; pg < g_ps_npages; pg++) {
        for (u32 i = 0; i < PS_SQUARES; i++) {
            u32 k = (pg - 1u) * g_ps_per_page + i;
            u32 *e = (u32 *)(g_ps_page[pg] + i * PS_ENTRY);
            memcpy(e, g_ps_page[0] + 2u * PS_ENTRY, PS_ENTRY);   /* Scorpion's square as the template */
            e[2] = e[3] = (u32)head;
            e[5] = 0;                       /* no alternate-costume art */
            e[4] = (u32)no_body;
            e[7] = e[8] = e[9] = (u32)blank;
            if (i >= g_ps_per_page || k >= g_ps_nlist) { e[0] = RS_NONE; continue; }   /* empty: id 41, never valid */
            u32 id = g_ps_list[k];
            e[0] = id;
            /* announcer name: mod sound; without one, an empty mod slot (silent) instead of the
             * template's "Scorpion" */
            e[1] = (id < RS_IDS && g_rs_voice[id]) ? 0x7000u + (u32)(g_rs_voice[id] - 1) : 0x70FFu;
            if (id == 26u)                  /* young Shujinko: the adult square's name call and style names */
                for (u32 j = 0; j < PS_SQUARES; j++) {
                    const u32 *a = (const u32 *)(g_ps_page[0] + j * PS_ENTRY);
                    if (a[0] != 25u) continue;
                    if (!(g_rs_voice[id])) e[1] = a[1];
                    e[7] = a[7]; e[8] = a[8]; e[9] = a[9];
                }
            const char *pn = (id < RS_IDS && g_rs_portrait[id][0]) ? g_rs_portrait[id] : id == 17u ? ghost_head : 0;
            if (pn) {
                /* own portrait (roster.ini portrait = / [portraits]); _LOCKED twin for locked squares */
                u32 n = 0;
                while (pn[n] && n < 40) { locked[id][n] = pn[n]; n++; }
                str_copy_lim(locked[id] + n, sizeof(locked[0]) - n, "_LOCKED");
                e[2] = (u32)pn;
                e[3] = (u32)locked[id];
            }
            e[5] = ps_alt_art(id);
            for (u32 k2 = 0; k2 < 3u && id < RS_IDS; k2++) if (g_rs_styles[id][k2][0]) e[7 + k2] = (u32)g_rs_styles[id][k2];
            if (id < RS_IDS && g_rs_body[id][0]) e[4] = (u32)g_rs_body[id];   /* roster.ini body = BODY_x */
            else if (id == 17u) e[4] = (u32)ghost_body;
            else e[4] = (u32)no_body;       /* no art on any disc: empty preview, not Scorpion's */
        }
    }
    g_ps_built = 1;
}

/* The select screen's widgets fill their texture arrays once, on entry: FUN_0017baa0(out) looks up
 * every square's HEAD_x (or HEAD_x_LOCKED) portrait, FUN_0017bcf0(out) the BODY_x previews. The
 * stubs below remember the arrays so a page toggle can run both again on the swapped grid. */
#define PS_MAX_ARR 6
static struct { int port; u16 dir1, dir2; } g_ps_tap[2];
static u32 g_ps_tap_n, g_ps_tap_t;
static u32 g_ps_arrs[2][PS_MAX_ARR], g_ps_narr[2];   /* [0] HEAD_ arrays, [1] BODY_ arrays (one per widget) */
__attribute__((used)) static void rs_note_arr(u32 arr, u32 kind) ASM_NAME(rs_note_arr);
__attribute__((used)) static void rs_note_arr(u32 arr, u32 kind) {
    if (kind > 1u || arr < 0x10000u) return;
    g_ps_last_frame = g_ps_frame_counter;     /* widgets are built on entry, before the first loop frame */
    for (u32 i = 0; i < g_ps_narr[kind]; i++)
        if (g_ps_arrs[kind][i] == arr) return;
    if (g_ps_narr[kind] < PS_MAX_ARR) g_ps_arrs[kind][g_ps_narr[kind]++] = arr;
    if (getenv("MKD_DBG_CHARID")) printf("[roster] select picture list %08x (%s), %u known\n", arr, kind ? "BODY" : "HEAD", g_ps_narr[kind]);
}
/* FUN_0017d9c0 reloads the whole select screen (FUN_0015af50) after unlocks: the Unlock Everything
 * cheat and the game's own unlock path (0x1729B0). The widgets are rebuilt with NEW arrays and the old
 * ones are freed, so the remembered list must start over (a page toggle after the cheat wrote portrait
 * pointers into freed memory -> SIGSEGV 0x150822). */
__attribute__((used)) static void rs_select_reload(void) ASM_NAME(rs_select_reload);
__attribute__((used)) static void rs_select_reload(void) {
    if (getenv("MKD_DBG_CHARID")) printf("[roster] select screen rebuilt: %u + %u picture lists forgotten\n", g_ps_narr[0], g_ps_narr[1]);
    g_ps_narr[0] = g_ps_narr[1] = 0;
    g_ps_tap_n = 0;
}
void rs_heads_stub(void) ASM_NAME(rs_heads_stub);
void rs_bodies_stub(void) ASM_NAME(rs_bodies_stub);
void rs_reload_stub(void) ASM_NAME(rs_reload_stub);
void rs_refresh_stub(void) ASM_NAME(rs_refresh_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_reload_stub:\n"
    "pushad\n"
    "call rs_select_reload\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "push ecx\n"
    "push 4\n"
    XJMP("0x0017d9c6")
    /* FUN_0015af90 = refresh the current screen (also rebuilds the select widgets and frees their picture
     * lists). The select code calls it when a player picks or cancels an alternate costume (0x17B380 /
     * 0x17B720); a page switch afterwards wrote pictures into the freed lists, which the game had given
     * to other widgets (user crash 0x150822 reading "_MKA" text as a pointer). */
    "rs_refresh_stub:\n"
    "pushad\n"
    "call rs_select_reload\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "push ecx\n"
    "mov DWORD PTR [ebp-4], 0\n"
    XJMP("0x0015af9b")
    "rs_heads_stub:\n"
    "mov eax, DWORD PTR [esp+4]\n"
    "pushad\n"
    "push 0\n"
    "push eax\n"
    "call rs_note_arr\n"
    "add esp, 8\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x10\n"
    XJMP("0x0017baa6")
    "rs_bodies_stub:\n"
    "mov eax, DWORD PTR [esp+4]\n"
    "pushad\n"
    "push 1\n"
    "push eax\n"
    "call rs_note_arr\n"
    "add esp, 8\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x10\n"
    XJMP("0x0017bcf6")
    ".att_syntax prefix\n"
);

/* Page-switch redraw: the select grid is a generic menu widget that keeps its own selection and only
 * redraws when IT moves the cursor (then it tells the select code, action 8000 -> FUN_0017aca0).
 * So after a page switch each active player gets a short fake d-pad tap toward an open neighbour and
 * back (XInput bits: up 1, down 2, left 4, right 8), held 3 frames each with 3-frame gaps. */
u16 rs_fake_buttons(u32 port) {
    if (!g_ps_tap_n || g_ps_tap_t >= 12u) return 0;
    u16 b = 0;
    for (u32 i = 0; i < g_ps_tap_n; i++) {
        if ((u32)g_ps_tap[i].port != port) continue;
        if (g_ps_tap_t < 3u) b |= g_ps_tap[i].dir1;
        else if (g_ps_tap_t >= 6u && g_ps_tap_t < 9u) b |= g_ps_tap[i].dir2;
    }
    return b;
}

static int ps_square_open(u32 slot) {
    u32 id = *(volatile u32 *)(PS_GRID + slot * PS_ENTRY);
    return ((int (*)(u32, u32))0x0017C7F0u)(id, 0) == 0;      /* FUN_0017c7f0: 0 = selectable */
}

/* The name under each player's preview comes from FUN_0017B940(player) = master name of the fighter on the grid
 * square under his cursor, read every frame. Once a player has picked (state +8 == 2) the other player can flip
 * pages, which put another fighter on that square and renamed him (user report Dec 27: P1's Scorpion became
 * "BO' RAI CHO"). After the pick the name now comes from his chosen fighter id (player +0x54). */
__attribute__((used)) static u32 rs_ps_name_id(u32 player, u32 slot) ASM_NAME(rs_ps_name_id);
__attribute__((used)) static u32 rs_ps_name_id(u32 player, u32 slot)
{
    if (player < 2u && *(volatile u32 *)(0x00620FCCu + player * 0x6Cu) == 2u) {
        u32 id = *(volatile u32 *)(0x00621018u + player * 0x6Cu);
        if (rs_valid_id(id, 0)) return id;
    }
    return ((u32 (*)(u32))0x0017AC60u)(slot);
}
void rs_ps_name_stub(void) ASM_NAME(rs_ps_name_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_ps_name_stub:\n"
    "push DWORD PTR [ebp-4]\n"
    "push DWORD PTR [ebp+8]\n"
    "call rs_ps_name_id\n"
    "add esp, 8\n"
    "shl eax, 4\n"
    XJMP("0x0017B989") "\n"
    ".att_syntax prefix\n");

/* BODY_ previews: one list per player widget (noted in widget order, P1 first). A player who has picked keeps
 * his fighter's preview at his square while the other player flips pages; the grid squares stay the page's. */
static u32 g_ps_pick_slot[2] = { 0xFFFFFFFFu, 0xFFFFFFFFu };
static u8  g_ps_pick_ent[2][PS_ENTRY];
static void ps_rebuild_bodies(void)
{
    static u8 save[PS_ENTRY];
    for (u32 i = 0; i < g_ps_narr[1]; i++) {
        u32 sl = (g_ps_narr[1] == 2u && *(volatile u32 *)(0x00620FCCu + i * 0x6Cu) == 2u) ? g_ps_pick_slot[i] : 0xFFFFFFFFu;
        u8 *sq = (u8 *)PS_GRID + (sl < PS_SQUARES ? sl : 0u) * PS_ENTRY;
        if (sl < PS_SQUARES) { memcpy(save, sq, PS_ENTRY); memcpy(sq, g_ps_pick_ent[i], PS_ENTRY); }
        ((void (*)(u32))0x0017BCF0u)(g_ps_arrs[1][i]);
        if (sl < PS_SQUARES) memcpy(sq, save, PS_ENTRY);
    }
}
/* every select frame: remember each pick's square + grid entry; a cancel puts the page's preview back */
static void ps_pick_watch(void)
{
    static u32 last[2];
    for (u32 p = 0; p < 2; p++) {
        u32 st = *(volatile u32 *)(0x00620FCCu + p * 0x6Cu);
        if (st == 2u && last[p] != 2u) {
            u32 sl = *(volatile u32 *)(p ? 0x00471B18u : 0x00471B1Cu);
            g_ps_pick_slot[p] = sl;
            if (sl < PS_SQUARES) memcpy(g_ps_pick_ent[p], (u8 *)PS_GRID + sl * PS_ENTRY, PS_ENTRY);
        }
        if (st == 1u && last[p] == 2u && g_ps_built) ps_rebuild_bodies();
        last[p] = st;
    }
}

static void ps_show(u32 page) {
    typedef void (*set_slot_fn)(int player, u32 slot);
    set_slot_fn set_slot = (set_slot_fn)0x0017ACA0u;
    memcpy((void *)PS_GRID, g_ps_page[page], sizeof(g_ps_page[0]));
    g_ps_cur = page;
    for (u32 i = 0; i < g_ps_narr[0]; i++) ((void (*)(u32))0x0017BAA0u)(g_ps_arrs[0][i]);
    ps_rebuild_bodies();
    /* Each cursor: if its square is empty on this page, let FUN_0017aca0 walk it to an open one.
     * Then queue the redraw tap (see g_ps_tap) toward an open neighbour and back. */
    static const u32 player_on[2] = { 0x00620FCCu, 0x00621038u }, cursor[2] = { 0x00471B1Cu, 0x00471B18u };
    static const u32 player_port[2] = { 0x00620FC4u, 0x00621030u };
    g_ps_tap_n = 0;
    for (int p = 0; p < 2; p++) {
        if (*(volatile u32 *)player_on[p] != 1u) continue;
        u32 slot = *(volatile u32 *)cursor[p];
        if (slot >= PS_SQUARES || !ps_square_open(slot)) {
            set_slot(p, slot < PS_SQUARES ? slot : 0u);
            slot = *(volatile u32 *)cursor[p];
        }
        int port = *(volatile int *)player_port[p];
        if (port < 0 || port > 3) continue;
        u16 d1 = 8, d2 = 4;                                         /* right, then left */
        if (slot % 8u != 7u && slot + 1u < PS_SQUARES && ps_square_open(slot + 1u)) { d1 = 8; d2 = 4; }
        else if (slot % 8u != 0u && ps_square_open(slot - 1u))                     { d1 = 4; d2 = 8; }
        else if (slot + 8u < PS_SQUARES && ps_square_open(slot + 8u))              { d1 = 2; d2 = 1; }
        else if (slot >= 8u && ps_square_open(slot - 8u))                          { d1 = 1; d2 = 2; }
        g_ps_tap[g_ps_tap_n].port = port;
        g_ps_tap[g_ps_tap_n].dir1 = d1;
        g_ps_tap[g_ps_tap_n].dir2 = d2;
        g_ps_tap_n++;
    }
    g_ps_tap_t = 0;
    printf("[roster] select screen page %u of %u\n", page + 1u, g_ps_npages);
}

/* called every frame of the select screen loop (stub at 0x00179D49) */
__attribute__((used)) static void rs_pselect_frame(void) ASM_NAME(rs_pselect_frame);
__attribute__((used)) static void rs_pselect_frame(void) {
    g_ps_last_frame = g_ps_frame_counter;
    if (*(volatile u32 *)0x00471B24u != 0u) return;          /* chess / puzzle select: leave alone */
    { static int d = -1; static u32 prev[0x90]; if (d < 0) d = getenv("MKD_DBG_PSEL") != 0;   /* player structs + select globals: changes */
      if (d) { static const u32 base[3] = { 0x00620FC4u, 0x00621030u, 0x00471B00u };
        for (int b = 0; b < 3; b++) for (u32 k = 0; k < 0x30u; k++) { u32 v = *(volatile u32 *)(base[b] + 4u * k);
            if (v != prev[b * 0x30 + k]) { printf("[psel] frame %u %08X: %08X -> %08X\n", g_bridge ? g_bridge->frame_seq : 0u, base[b] + 4u * k, prev[b * 0x30 + k], v); prev[b * 0x30 + k] = v; } } } }
    if (!g_ps_built) ps_build_pages();
    ps_pick_watch();
    int step = 0;
    for (u32 port = 0; port < 4; port++) {                   /* R3 = next page, L3 = previous (Dec 31, user request) */
        u32 held = *(volatile u32 *)(0x0062109Cu + port * 0x1Cu + 0x10u) & 0x600u;   /* game bits L3 0x200, R3 0x400 */
        if (held && !g_ps_combo_held[port]) step = held & 0x400u ? 1 : -1;   /* LT+RT+BACK opens the Kode box */
        g_ps_combo_held[port] = held != 0u;
    }
    if (step && g_ps_npages > 1u) ps_show((g_ps_cur + g_ps_npages + (u32)step) % g_ps_npages);
}

/* "L3" / "R3" beside the grid while the select screen has extra pages (called from shim_D3DSwap, after the
 * game's own 2D). Font 3 = DANTONSILVER24, the game's chiseled menu letters; places as in the user's concept */
float mkd_ui_text_font(int font, float x, float y, float h, u32 col, const char *s, int align);
static void ps_hint_draw(void)
{
    if (g_ps_npages < 2u || g_ps_frame_counter - g_ps_last_frame > 2u || *(volatile u32 *)0x00471B24u != 0u) return;
    if (!g_bridge || g_fc_menu || g_fc_no_ui) return;
    float w = g_bridge->width ? (float)g_bridge->width : 720.0f, h = 40.0f, y = 371.0f - h * 0.5f, xl = w * 0.071f, xr = w * 0.936f;
    if (w < 700.0f) { h = 26.0f; y = 244.0f; xl = w * 0.066f; xr = w * 0.934f; }   /* 4:3: the grid fills the width, so above its corners */
    static int dx = -1000; if (dx == -1000) { const char *e = getenv("MKD_PS_HINT_X"); dx = 0; if (e) { int sg = *e == '-' ? -1 : 1; for (e += *e == '-'; *e >= '0' && *e <= '9'; e++) dx = dx * 10 + (*e - '0'); dx *= sg; } }
    mkd_ui_text_font(3, xl - (float)dx, y, h, 0xFFFFE0B8u, "L3", 1);
    mkd_ui_text_font(3, xr + (float)dx, y, h, 0xFFFFE0B8u, "R3", 1);
}

/* ---- MKDA Jax (DA 0xEB5D0 / 0xECD10 / 0xECD30 / 0xFFD80) = native 52, tools/mkda/jax_moves.py ----
 *   0x70  the machine gun on his back (startup)    0x71  into his hands    0x72  60 ticks of fire    0x73  back again
 *   0x74  Ground Pound: glow around the fist       0x75  the shock wave: two rings on the floor
 * rs_jax_tick() lets the rings grow and puts the gun back when the move was interrupted. */
#define RS_JX_SND(e) (0x6000u + (e))
enum { JX_FLASH, JX_BULLET, JX_SHELL, JX_GLOW, JX_N };
typedef struct { u32 obj, oid; float s, end; } RsRing;
typedef struct {
    u32 gun, gid, m, mid, skel, sid, ctl, rec[3], beat, tick;
    int hand, fire, next;
    u32 rx[2];                          /* reaction rows close / far: 0xD7 / 0xC2 = Jax's; a transplant passes its own */
    RsRing ring[2];
    RsCgE *e[JX_N];
} RsJax;
static RsJax g_rs_jx[2];
static void rs_jx_rows(int p, u32 close, u32 far) { if (p >= 0 && p < 2) { g_rs_jx[p].rx[0] = close; g_rs_jx[p].rx[1] = far; } }

static void rs_jx_gun(int p, int hand)
{
    static const float bo[3] = { 0.02f, -0.266f, -0.25f };
    /* flat on his back, the barrel (-x) up over the right shoulder */
    static const float bm[16] = { 0.70711f, -0.70711f, 0, 0,  0, 0, -1, 0,  0.70711f, 0.70711f, 0, 0,  0, 0, 0, 1 };
    static const float ho[3] = { -0.1f, -0.01f, 0.0f }, zero[3];
    static u32 none[2] = { 0, 0 };
    RsJax *g = &g_rs_jx[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    rs_matcher_end(&g->m, g->mid);
    if (rs_obj_ok(g->gun, g->gid)) ((void (*)(u32))0x00132980u)(g->gun);
    g->gun = 0;
    u32 obj = ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("WEAPON2", p, 0x600Eu, 0u);
    if (!obj) { printf("[jax] no WEAPON2 model in player %d's pack\n", p); return; }
    ((void (*)(u32))0x00130A10u)(obj);
    CYU(obj + 0x2Cu) = CYU(skel + 0x2Cu);
    if (!((u32 (*)(u32, u32 *))0x000F9820u)(obj, none)) { ((void (*)(u32))0x00132980u)(obj); return; }
    int turn = hand && ((CYU(skel + 8u) >> 17) & 1u);                        /* mirrored: the other hand, whose bone points the other way */
    static const float half[3] = { 0.0f, 0.0f, 3.1415927f }, hq[4] = { 0.0f, 0.0f, 1.0f, 0.0f };
    if (!hand) rs_hat_turn_m(obj, bm); else rs_hat_turn(obj, turn ? half : zero);
    if (turn && rs_bone(obj, 0u)) { memcpy((void *)(rs_bone(obj, 0u) + 0xD0u), hq, 16); memcpy((void *)(rs_bone(obj, 0u) + 0xE0u), hq, 16); }
    g->gun = obj; g->gid = CYU(obj + 4u); g->skel = skel; g->sid = CYU(skel + 4u); g->hand = hand;
    g->m = ((u32 (*)(u32, u32, u32, u32, float))0x000FFA10u)(skel, hand ? 0x19u : 9u, obj, 0u, 0.0f);
    g->mid = g->m ? CYU(g->m + 4u) : 0u;
    if (!g->m) return;
    CYU(g->m + 8u) |= turn ? 10u : 2u;
    memcpy((void *)(g->m + 0x1Cu), hand ? ho : bo, 12);
    if (hand) {
        g->ctl = CYU(0x005FE9C4u);
        for (u32 i = 0; i < 3u; i++) g->rec[i] = ((u32 (*)(u32))0x001A05D0u)(0x190u + i);
    } else g->fire = 0;
    if (rs_dbg_special()) printf("[jax] P%d gun %s: object %x matcher %x\n", p + 1, hand ? "in his hands" : "on his back", obj, g->m);
}
/* a point given in the space of one of a fighter's bones */
static void rs_bone_point(u32 skel, u32 slot, float x, float y, float z, float *out)
{
    u32 b = rs_bone(skel, slot), m = b ? CYU(b + 0x40u) : 0u;
    float l[4] = { 0, 0, 0, 1 };
    if (!m) { rs_bone_pos(skel, slot, out); return; }
    for (u32 i = 0; i < 3u; i++) l[i] = CYF(m + 4u * i) * x + CYF(m + 16u + 4u * i) * y + CYF(m + 32u + 4u * i) * z + CYF(m + 48u + 4u * i);
    ((void (*)(float *, float *, u32, u32))0x0012EDF0u)(out, l, CYU(skel + 0x24u), skel + 0xA0u);
}
static void rs_jx_muzzle(RsCgE *e, float along, float *at)
{
    RsJax *g = &g_rs_jx[e->p];
    if (rs_obj_ok(g->gun, g->gid)) rs_bone_point(g->gun, 0u, along, e->mir ? -0.2f : 0.2f, 0.2f, at);
    else rs_bone_pos(e->skel, 0x19u, at);
}
static float rs_jx_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * JX_N; i++) {
        RsCgE *x = g_rs_jx[i / JX_N].e[i % JX_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsJax *g = &g_rs_jx[e->p];
    float k = rs_dt(), a[3], fl = CYF(0x00620F54u) + 0.03f, t0 = e->t;
    int body = rs_obj_ok(e->skel, e->sid), on = body && g->fire, aim = e->t >= 4.0f;
    e->t += k;
    float yaw = body ? CYF(e->skel + 0xD4u) : 0.0f, sy = rs_sinf(yaw), cy = rs_cosf(yaw);
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == JX_FLASH) q->alpha = 0.0f;
        else if (e->kind == JX_BULLET) { if (q->age > 15.0f) q->alpha = 0.0f; }
        else if (e->kind == JX_GLOW) { q->alpha -= 10.0f * k; if (q->age > 10.0f) q->alpha = 0.0f; }
        else if (q->spin < 4) {                                              /* shells fall, bounce, lie there, fade */
            q->v[1] -= 0.005f * k;
            if (q->p[1] < fl) { q->p[1] = fl; q->v[1] *= -0.4f - rs_klap_rnd(0.15f); q->v[0] *= 0.6f; q->v[2] *= 0.6f; q->spin++; }
            if (q->spin == 4) q->v[0] = q->v[1] = q->v[2] = 0.0f;
        } else if (q->age > 120.0f) q->alpha -= 5.0f * k;
        if (q->alpha <= 0.0f) { *q = e->q[--e->n]; i--; }
    }
    if (e->kind == JX_FLASH) {
        if (on && aim) { rs_jx_muzzle(e, -1.0f, a); rs_cg_add(e, a, 1.0f); }
    } else if (e->kind == JX_BULLET) {
        if (on && aim && (int)(e->t * 0.5f) != (int)(t0 * 0.5f)) {
            rs_jx_muzzle(e, -1.0f, a);
            RsCgP *q = rs_cg_add(e, a, 0.085f);
            if (q) { float v = 0.9f + rs_klap_rnd(0.1f); q->v[0] = sy * v; q->v[2] = cy * v; q->v[1] = rs_klap_rnd(0.0003f); }
        }
    } else if (e->kind == JX_SHELL) {
        if (on && aim && (int)(e->t * 0.25f) != (int)(t0 * 0.25f)) {
            rs_jx_muzzle(e, -0.2f, a);
            RsCgP *q = rs_cg_add(e, a, 0.1f);
            if (q) {
                float d = yaw + (e->mir ? -1.5707963f : 1.5707963f) + rs_klap_rnd(0.5f), v = 0.045f + rs_klap_rnd(0.012f);
                q->v[0] = rs_sinf(d) * v; q->v[2] = rs_cosf(d) * v; q->v[1] = 0.03f + rs_klap_rnd(0.01f);
            }
        }
    } else {
        on = body && e->t < 35.5f;
        if (on) {
            rs_bone_pos(e->skel, e->mir ? 0x1Bu : 0x1Au, a);
            for (int i = 0; i < 3; i++) {
                float b[3] = { a[0] + rs_klap_rnd(0.05f), a[1] + rs_klap_rnd(0.05f), a[2] + rs_klap_rnd(0.05f) };
                RsCgP *q = rs_cg_add(e, b, 0.8f);
                if (q) q->alpha = 100.0f;
            }
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = e->kind == JX_FLASH ? (u32)(e->t * 0.5f) & 3u : 0u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)q->alpha << 24) | 0xFFFFFFu;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 1u) * 0.5f + (e->kind == JX_FLASH && e->mir ? 0.5f : 0.0f);
        ((float *)(uv + o))[1] = (float)(fr >> 1) * 0.5f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_jx_fx(int p, int kind)
{
    static const char *const tn[JX_N] = { "MUZZLEFLASH", "BULLETSHELL", "BULLETSHELL", "DA_JAXBLASTTAIL" };
    u32 f = rs_fighter(p);
    RsCgE *e = rs_fx_start(&g_rs_jx[p].e[kind], p, kind, tn[kind], (void *)rs_jx_emit, f ? CYU(f + 0x30u) : 0u, kind == JX_FLASH ? 0.5f : 1.0f);
    if (e && kind == JX_FLASH && e->mir) CYF(e->em + 0x40u + 0x184u) = -0.5f;                  /* the flash points the other way */
    return e;
}
static void rs_jx_glow(int p) { rs_jx_fx(p, JX_GLOW); }
static void rs_jx_fire(int p)
{
    typedef u32 (*near_t)(u32, u32, u32, float, float);
    RsJax *g = &g_rs_jx[p];
    u32 f = rs_fighter(p), skel = CYU(f + 0x30u), fo = rs_fighter(p ^ 1), os = fo ? CYU(fo + 0x30u) : 0u, pr = CYU(0x005FE9D0u);
    if (!os) return;
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x000FF680u);                      /* the loop anim runs by itself */
    CYU(f + 0x1BCu) = 0u;
    g->fire = 1; g->beat = CYU(0x0061C3F8u);
    for (int i = JX_FLASH; i <= JX_SHELL; i++) rs_jx_fx(p, i);
    rs_snd(RS_JX_SND(4u));
    int hit = 0;
    for (float t = 0.0f; t < 60.0f; t += rs_dt()) {
        g->beat = CYU(0x0061C3F8u);
        if (!hit) {
            float dx = CYF(os + 0xA0u) - CYF(skel + 0xA0u), dz = CYF(os + 0xA8u) - CYF(skel + 0xA8u), d2 = dx * dx + dz * dz;
            int past = 0;                                                    /* close, but beside the line of fire */
            if (t >= 16.0f && d2 < 2.0f) {
                float d = rs_sqrtf(d2);
                if (d > 1e-4f && (dx * rs_sinf(CYF(skel + 0xD4u)) + dz * rs_cosf(CYF(skel + 0xD4u))) / d < 0.9f) past = 1;
            }
            u32 pl = CYU(CYU(f + 0x10u) + 0x18u), near = 0;
            if (!past && ((near_t)0x000621A0u)(pl, skel + 0xA0u, skel + 0xD0u, 0.1f, 2.0f)) near = 1;
            else if (!past && ((near_t)0x000621A0u)(pl, skel + 0xA0u, skel + 0xD0u, 0.1f, 4.5f)) near = 2;
            if (near) {
                hit = 1;
                ((void (*)(u32, u32))0x000BC4A0u)(1u, p == 0);
                ((void (*)(void))0x00071650u)();
                u32 r = ((u32 (*)(u32, float, u32))0x0019E8D0u)(g->rx[near == 1 ? 0 : 1] ? g->rx[near == 1 ? 0 : 1] : (near == 1 ? 0xD7u : 0xC2u),
                                                                    near == 1 ? 0.13f : 0.08f, 0u);
                if (rs_dbg_special()) printf("[jax] P%d gun hits at tick %d, distance %d mm (%s), result %u, victim state %x\n", p + 1, (int)t, (int)(rs_sqrtf(d2) * 1000), near == 1 ? "near" : "far", r, CYU(fo + 0x214u));
            }
        }
        rs_yield(1.0f);
    }
    g->fire = 0;
    ((void (*)(u32, u32))0x0013BB40u)(pr, 0x0013B4B0u);
    if (!hit) ((void (*)(u32, u32))0x000BC4A0u)(0u, p == 0);
    if (rs_dbg_special()) printf("[jax] P%d stops firing, %s\n", p + 1, hit ? "has hit" : "missed");
}
static void rs_ring_start(int p, int i, const float *at, float s, float end)
{
    RsRing *r = &g_rs_jx[p].ring[i];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (rs_obj_ok(r->obj, r->oid)) ((void (*)(u32))0x00132980u)(r->obj);
    r->obj = skel ? ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)("DA_JAXBLAST", p, 0x600Eu, 0u) : 0u;
    if (!r->obj) { printf("[jax] no DA_JAXBLAST model in player %d's pack\n", p); return; }
    ((void (*)(u32))0x00130A10u)(r->obj);
    CYU(r->obj + 0x2Cu) = CYU(skel + 0x2Cu);
    r->oid = CYU(r->obj + 4u); r->s = s; r->end = end;
    CYF(r->obj + 0xA0u) = at[0]; CYF(r->obj + 0xA4u) = CYF(0x00620F54u) + 0.02f; CYF(r->obj + 0xA8u) = at[2];
    rs_scale(r->obj, s); CYF(r->obj + 0xF4u) = 1.0f;
    CYU(r->obj + 8u) |= 1u;
    if (rs_dbg_special()) printf("[jax] P%d ring %d at %d %d mm\n", p + 1, i, (int)(at[0] * 1000), (int)(at[2] * 1000));
}
static void rs_jx_wave(int p)
{
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    float at[3];
    if (!skel) return;
    rs_bone_pos(skel, (CYU(skel + 8u) >> 17) & 1u ? 0x1Bu : 0x1Au, at);
    rs_ring_start(p, 0, at, 1.0f, 6.0f);
    g_rs_jx[p].next = 1;
    g_rs_jx[p].tick = CYU(0x0061C3F8u);
}
static void rs_jax_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    for (int p = 0; p < 2; p++) {
        RsJax *g = &g_rs_jx[p];
        if (g->tick == now) continue;
        g->tick = now;
        for (int i = 0; i < 2; i++) {
            RsRing *r = &g->ring[i];
            if (!r->obj) continue;
            if (!rs_obj_ok(r->obj, r->oid)) { r->obj = 0; continue; }
            r->s += 0.2f * rs_dt();
            if (i == 0 && g->next && r->s >= 2.5f) {
                g->next = 0;
                rs_ring_start(p, 1, (float *)(r->obj + 0xA0u), 1.0f, 4.0f);
            }
            if (r->s >= r->end) { ((void (*)(u32))0x00132980u)(r->obj); r->obj = 0; continue; }
            rs_scale(r->obj, r->s); CYF(r->obj + 0xF4u) = 1.0f;
            float al = r->s > 2.5f ? 255.0f * (r->end - r->s) / (r->end - 2.5f) : 255.0f;
            for (u32 c = 0; c < CYU(r->obj + 0x14u) && c < 4u; c++)          /* RpClumpForAllAtomics, material alpha */
                ((void (*)(u32, u32, u32))0x0020CCF0u)(CYU(r->obj + 0x18u + 4u * c), 0x000801D0u, (u32)al);
        }
        if (!g->hand) continue;
        u32 f = rs_fighter(p);
        if (!f || CYU(f + 0x30u) != g->skel || !rs_obj_ok(g->skel, g->sid)) { g->hand = g->fire = 0; continue; }
        if (g->fire && now - g->beat > 4u) g->fire = 0;
        u32 rec = g->ctl ? CYU(g->ctl + 0x2Cu) : 0u;
        if (rec != g->rec[0] && rec != g->rec[1] && rec != g->rec[2]) {
            if (rs_dbg_special()) printf("[jax] P%d lets go of the gun (anim %x)\n", p + 1, rec);
            rs_jx_gun(p, 0);
        }
    }
}

/* ---- MKDA Nitara (DA 0x139410.. / 0x65190) = native 52, tools/mkda/nitara_moves.py ----
 *   0x80  Blood Spit: a ball of blood in a trail of drops from her mouth, 0.13 forward (DA 0x135(5))
 *   0x81  fatality (args: her leap, the 2-fighter bite, her jump off; the victim's turn and fall) */
#define RS_NT_SND(e) (0x6600u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
enum { NT_BALL, NT_DROPS, NT_MOUTH, NT_BURST, NT_N };
typedef struct { u32 po, poid, tick; float t, pos[3], v[3]; int fly; RsCgE *e[NT_N]; } RsNitara;
static RsNitara g_rs_nt[2];

static float rs_nt_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * NT_N; i++) {
        RsCgE *x = g_rs_nt[i / NT_N].e[i % NT_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsNitara *g = &g_rs_nt[e->p];
    float k = rs_dt(), fl = CYF(0x00620F54u), t0 = e->t;
    int on = 0;
    e->t += k;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == NT_DROPS && !q->spin) q->alpha -= 14.0f * k;
        else q->v[1] -= 0.005f * k;                                           /* DA: 0.005 a tick */
        if (q->p[1] < fl || q->age > 120.0f) q->alpha = 0.0f;
        if (q->alpha <= 25.0f) { *q = e->q[--e->n]; i--; }
    }
    if (e->kind == NT_BALL) {
        on = g->fly;
        e->n = 0;
        if (on) { float s = 0.1f + 0.02f * e->t; while (s > 0.4f) s -= 0.3f; rs_cg_add(e, g->pos, s); }
    } else if (e->kind == NT_DROPS) {
        on = g->fly;
        for (int i = 0; on && e->t > 5.0f && i < 12; i++) {
            float d[3] = { rs_klap_rnd(1.0f), rs_klap_rnd(1.0f), rs_klap_rnd(1.0f) }, at[3];
            float l = rs_sqrtf(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]), r = 0.1f + 0.02f + rs_klap_rnd(0.02f);
            if (l < 0.01f) continue;
            for (int j = 0; j < 3; j++) { d[j] /= l; at[j] = g->pos[j] - g->v[j] * 1.5f + d[j] * r; }
            RsCgP *q = rs_cg_add(e, at, 0.09f);
            if (!q) break;
            for (int j = 0; j < 3; j++) q->v[j] = d[j] * 0.01f;
            if (i == 0 && (int)t0 % 4 == 0) { q->spin = 1; q->v[1] = -0.01f; }
        }
    } else {
        on = t0 < (e->kind == NT_MOUTH ? 2.5f : 1.5f);
        for (int i = 0; on && i < (e->kind == NT_MOUTH ? 10 : 60); i++) {
            float at[3];
            RsCgP *q;
            for (int j = 0; j < 3; j++) at[j] = e->c[j] + rs_klap_rnd(0.02f);
            if (!(q = rs_cg_add(e, at, e->kind == NT_MOUTH ? 0.08f : 0.11f))) break;
            if (e->kind == NT_MOUTH) {                                        /* a spray in front of her face */
                float s = 0.07f + rs_klap_rnd(0.07f), side = rs_klap_rnd(0.04f);
                q->v[0] = e->v[0] * s + e->v[2] * side; q->v[2] = e->v[2] * s - e->v[0] * side;
                q->v[1] = 0.01f + rs_klap_rnd(0.01f);
            } else { q->v[0] = rs_klap_rnd(0.06f); q->v[2] = rs_klap_rnd(0.06f); q->v[1] = 0.02f + rs_klap_rnd(0.08f); }
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = e->kind == NT_BALL ? 0u : ((u32)q->age + (u32)i * 5u) & 7u;   /* the last cells are nearly empty */
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)q->alpha << 24) | 0xFFFFFFu;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_nt_fx(int p, int kind)
{
    u32 f = rs_fighter(p);
    return rs_fx_start(&g_rs_nt[p].e[kind], p, kind, kind == NT_BALL ? "NT_BALL" : "NT_DROPS", (void *)rs_nt_emit, f ? CYU(f + 0x30u) : 0u, kind == NT_BALL ? 1.0f : 0.25f);
}
static void rs_nt_spit(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsNitara *g = &g_rs_nt[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    off[0] = off[1] = off[2] = 0.0f;
    u32 po = ((start_t)0x00176D50u)(0x10u, 0u, 0, 0.13f, 10.0f, off), proj = CYU(0x00471AF4u);
    if (!po || !proj) { printf("[nitara] projectile not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xDDu, 0.15f, 0u);
    CYF(proj + 0x30u) = 120.0f;
    CYF(proj + 0x50u) = 0.25f;
    memcpy(g->v, (void *)(po + 0xB0u), 12);
    float l = rs_sqrtf(g->v[0] * g->v[0] + g->v[2] * g->v[2]), yaw = CYF(skel + 0xD4u), dx, dz;
    dx = l > 0.01f ? g->v[0] / l : rs_sinf(yaw);
    dz = l > 0.01f ? g->v[2] / l : rs_cosf(yaw);
    rs_bone_pos(skel, 0x10u, g->pos);
    g->pos[0] += dx * 0.12f; g->pos[2] += dz * 0.12f;
    g->v[0] = dx * 0.13f; g->v[1] = 0.0f; g->v[2] = dz * 0.13f;
    memcpy((void *)(po + 0xA0u), g->pos, 12);
    memcpy((void *)(po + 0xB0u), g->v, 12);
    CYU(po + 8u) |= 5u;
    g->po = po; g->poid = CYU(po + 4u); g->t = 0.0f; g->fly = 1; g->tick = CYU(0x0061C3F8u);
    RsCgE *e = rs_nt_fx(p, NT_MOUTH);
    if (e) { memcpy(e->c, g->pos, 12); e->v[0] = dx; e->v[2] = dz; }
    rs_nt_fx(p, NT_BALL); rs_nt_fx(p, NT_DROPS);
    rs_snd(RS_NT_SND(0u));
    if (rs_dbg_special()) printf("[nitara] P%d spits from %d %d %d mm\n", p + 1, (int)(g->pos[0] * 1000), (int)(g->pos[1] * 1000), (int)(g->pos[2] * 1000));
}
static void rs_nitara_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    for (int p = 0; p < 2; p++) {
        RsNitara *g = &g_rs_nt[p];
        if (!g->fly || g->tick == now) continue;
        g->tick = now;
        g->t += rs_dt();
        if (rs_fighter(p) && rs_obj_ok(g->po, g->poid) && g->t < 130.0f) { memcpy(g->pos, (void *)(g->po + 0xA0u), 12); continue; }
        g->fly = 0;
        u32 vf = rs_fighter(1 - p), v = vf ? CYU(vf + 0x30u) : 0u;
        float dx = v ? CYF(v + 0xA0u) - g->pos[0] : 9.0f, dz = v ? CYF(v + 0xA8u) - g->pos[2] : 9.0f;
        int hit = dx * dx + dz * dz < 1.0f && g->t < 119.0f;
        if (hit && rs_fighter(p)) { RsCgE *e = rs_nt_fx(p, NT_BURST); if (e) { e->c[0] = v ? CYF(v + 0xA0u) : 0.0f; e->c[1] = g->pos[1]; e->c[2] = v ? CYF(v + 0xA8u) : 0.0f; } }
        if (rs_dbg_special()) printf("[nitara] P%d spit %s after %d ticks\n", p + 1, hit ? "has hit" : "is gone", (int)g->t);
    }
}

/* the fatality (DA 0x65190): she leaps onto the victim, drinks, and kicks herself off it */
static void rs_nt_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static float goff[3] = { 0.0f, 0.05f, 0.02f }, gdir[3] = { 0.0f, 0.3f, 0.3f }, hoff[3] = { 0.0f, 0.05f, 0.0f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[5];
    (void)p;
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 5; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[nitara] fatality anim 0x%x missing\n", a[1 + i]); return; }
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float out = CYF(me + 0xA0u) * sx + CYF(me + 0xA8u) * sz + 4.5f - 6.5f;
    if (out > 0.0f) {
        if (out > 4.0f) out = 4.0f;
        CYF(me + 0xA0u) -= sx * out; CYF(me + 0xA8u) -= sz * out;
        CYU(me + 8u) |= 1u;
    }
    /* and away from the pillars along the walls, which would stand in front of the camera */
    float cx = CYF(me + 0xA0u) + sx, cz = CYF(me + 0xA8u) + sz, cr = rs_sqrtf(cx * cx + cz * cz);
    if (cr > 3.5f) {
        CYF(me + 0xA0u) -= cx * (1.0f - 3.5f / cr); CYF(me + 0xA8u) -= cz * (1.0f - 3.5f / cr);
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.0f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.0f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    u32 mf = CYU(me + 8u), vfl = CYU(v + 8u);
    rs_fat_camera(me, v, 1.0f, 3.6f, 1.5f, 1.0f, 1.15f);
    CYU(me + 8u) &= ~0x300u;
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("nitara start", me, v, mc);
    rs_cy_wait(20.0f);
    rs_snd(RS_NT_SND(10u));
    rs_cy_wait(121.0f);
    ((blend_t)0x000FACB0u)(vc, r[3], 3u, 0.2f, 0.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_snd(RS_NT_SND(0x24u));
    rs_mv_log("nitara flies", me, v, mc);
    rs_cy_wait(143.0f);
    rs_mv_log("nitara before the bite", me, v, mc);
    rs_play_both(r[1], 1.0f);
    mc = CYU(0x005FE9C4u);
    CYU(v + 8u) &= ~0x300u;
    rs_cy_wait(4.0f);
    rs_fat_camera(me, v, 0.55f, 2.7f, 1.6f, 0.55f, 1.2f);
    rs_cy_voice(vf, 2u);
    rs_mv_log("nitara on the victim", me, v, mc);
    static const struct { float f; u8 snd, act; } ev[] = {                     /* frames of the bite; act 1 bite, 2 gush ends, 3 blood, 4 she looks up */
        { 140.0f, 11, 1 }, { 140.5f, 0x23, 0 }, { 200.0f, 0, 2 }, { 220.0f, 0x23, 3 }, { 300.0f, 0, 4 }, { 340.0f, 12, 4 },
        { 395.0f, 0x21, 1 }, { 395.5f, 0x23, 0 }, { 455.0f, 0, 2 }, { 475.0f, 0, 4 }, { 505.0f, 10, 0 } };
    u32 gu = 0, gid = 0;
    for (int i = 0, n = 0; i < 900 && CYF(mc + 0x38u) < 650.0f; i++) {
        float f = CYF(mc + 0x38u);
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            u32 x = ev[n].act;
            if (ev[n].snd) rs_snd(RS_NT_SND(ev[n].snd));
            if (x == 1u) {
                rs_cy_voice(vf, 3u);
                gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 9u, goff, gdir); gid = gu ? CYU(gu + 4u) : 0u;
                ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
            }
            if (x == 2u) rs_matcher_end(&gu, gid);
            if (x == 1u || x == 3u) rs_cy_blood(7u, 0x10u, vf, me);
            if (x == 4u) rs_cy_blood(2u, 0x10u, vf, me);
            if (x) rs_mv_log("nitara bite", me, v, mc);
        }
        rs_yield(1.0f);
    }
    rs_matcher_end(&gu, gid);
    rs_voice_group(1u);
    /* off again: the victim falls on its back */
    ((void (*)(void))0x001698F0u)();
    CYF(vc + 0xB4u) = 1.0f;
    ((void (*)(u32, u32))0x0013BB40u)(CYU(0x0046BC74u), 0x000FF680u);
    CYU(v + 8u) = vfl;
    rs_mv_play(r[2], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    ((blend_t)0x000FACB0u)(vc, r[4], 3u, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_fat_camera(me, v, 0.3f, 4.2f, 1.6f, 0.3f, 1.0f);
    rs_mv_log("nitara lets go", me, v, mc);
    rs_mv_log("nitara victim", v, me, vc);
    rs_cy_wait(5.0f);
    gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 0x10u, hoff, gdir); gid = gu ? CYU(gu + 4u) : 0u;
    rs_kh_puddle(vf, v, 0x10u);
    rs_cy_wait(33.0f);
    CYU(me + 8u) = mf;
    rs_snd(RS_NT_SND(0x24u));
    rs_voice_group(2u);
    rs_mv_log("nitara lands", me, v, mc);
    for (int i = 0, down = 0; i < 300 && CYF(mc + 0x38u) < 66.0f; i++) {
        if (!down && CYF(vc + 0x38u) >= 46.0f) { down = 1; rs_kh_puddle(vf, v, 0x10u); rs_mv_log("nitara victim down", v, me, vc); }
        rs_yield(1.0f);
    }
    rs_mv_log("nitara end", me, v, mc);
    rs_yield(60.0f);
    rs_matcher_end(&gu, gid);
}

/* ---- MKDA Shang Tsung (DA 0x135DA0 / 0x1413A0 / 0x51C30 / 0x64230) = native 52, tools/mkda/shang_moves.py ----
 *   0x90  fire in both hands (glow)             0x91  let go: two fireballs that swing out and meet (arg: metres)
 *   0x92  Straight Fire, one ball               0x93  Soul Steal (runs on his script)
 *   0x94  the victim's side of Soul Steal       0x95  fatality (args: his anim, the victim's) */
#define RS_SH_SND(e) (0x6700u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
enum { SH_BALL, SH_TRAIL, SH_BURST, SH_SOUL, SH_HANDS, SH_BEAM, SH_ORB, SH_OSPARK, SH_RING, SH_N };
typedef struct { u32 po, poid, proj; int fly; float t, pos[3], base[3], dir[3], side[3], len; } RsShBall;
typedef struct { u32 tick, rec, ctl; float hold; int beam, hands, orbs, norb; float orb_at[3]; RsShBall b[3]; RsCgE *e[SH_N]; } RsShang;
static RsShang g_rs_sh[2];

#define RS_SH_RING_DRAG 0.05f
static float rs_sh_emit(void)
{
    static const u8 la[24] = { 24, 7, 7, 4, 10, 15, 17, 8, 8, 5, 11, 17, 15, 4, 4, 1, 10, 15, 21, 8, 8, 5, 11, 17 };   /* DA 0x266D38: lines on the body */
    static const u8 lb[24] = { 20, 4, 4, 1, 7, 1, 21, 5, 5, 2, 8, 2, 20, 7, 7, 4, 7, 1, 25, 5, 5, 2, 8, 2 };
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * SH_N; i++) {
        RsCgE *x = g_rs_sh[i / SH_N].e[i % SH_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsShang *g = &g_rs_sh[e->p];
    u32 f = rs_fighter(e->p), me = f ? CYU(f + 0x30u) : 0u;
    float k = rs_dt(), t0 = e->t, a[3], b[3], h[2][3];
    int on = 0, flying = g->b[0].fly || g->b[1].fly || g->b[2].fly, flip = e->kind == SH_TRAIL || e->kind == SH_BURST;
    if (!me || !rs_obj_ok(e->skel, e->sid)) { e->em = 0; return -1.0f; }
    e->t += k;
    rs_bone_pos(me, 0x19u, h[0]); rs_bone_pos(me, 0x18u, h[1]);
    if (e->kind == SH_BALL) {
        on = flying || g->hold > 0.0f;
        e->n = 0;
        float s = 0.06f * rs_sinf(e->t * 0.9f);
        if (g->hold > 0.0f) for (int i = 0; i < 2; i++) { float z = 0.12f + 0.025f * e->t; rs_cg_add(e, h[i], (z > 0.6f ? 0.6f : z) + s); }
        for (int i = 0; i < 3; i++) if (g->b[i].fly) rs_cg_add(e, g->b[i].pos, 0.8f + s);
    } else if (flip) {
        for (int i = 0; i < e->n; i++) {
            RsCgP *q = &e->q[i];
            q->age += k;
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
            q->v[0] *= 1.0f - 0.05f * k; q->v[2] *= 1.0f - 0.05f * k;
            if (q->age >= 15.5f) { *q = e->q[--e->n]; i--; }
        }
        if (e->kind == SH_TRAIL) {
            on = flying || e->t < 2.0f;
            for (int i = 0; i < 3; i++) for (int n = 0; g->b[i].fly && g->b[i].t > 1.0f && n < 2; n++) {
                for (int j = 0; j < 3; j++) a[j] = g->b[i].pos[j] + rs_klap_rnd(0.06f);
                RsCgP *q = rs_cg_add(e, a, 0.4f);
                if (q) { q->v[1] = 0.012f + rs_klap_rnd(0.008f); q->v[0] = rs_klap_rnd(0.01f); q->v[2] = rs_klap_rnd(0.01f); }
            }
        } else {
            on = t0 < 4.0f;
            for (int i = 0; on && i < 9; i++) {
                for (int j = 0; j < 3; j++) a[j] = e->c[j] + rs_klap_rnd(0.08f);
                RsCgP *q = rs_cg_add(e, a, 0.6f);
                if (q) { q->v[0] = rs_klap_rnd(0.07f); q->v[1] = 0.02f + rs_klap_rnd(0.05f); q->v[2] = rs_klap_rnd(0.07f); }
            }
        }
    } else if (e->kind == SH_SOUL) {
        /* sparks on the victim's limbs; after 25 ticks they fly into his hands */
        on = t0 < 6.0f;
        for (int i = 0; on && i < 12; i++) {
            u32 n = (u32)i + ((int)t0 & 1 ? 12u : 0u);
            float s = 0.5f + rs_klap_rnd(0.5f);
            rs_bone_pos(e->skel, la[n], a); rs_bone_pos(e->skel, lb[n], b);
            for (int j = 0; j < 3; j++) a[j] += (b[j] - a[j]) * s;
            RsCgP *q = rs_cg_add(e, a, 1.0f);
            if (q) { q->spin = rs_klap_rnd(1.0f) > 0.0f; q->v[0] = 0.01f; }
        }
        for (int i = 0; i < e->n; i++) {
            RsCgP *q = &e->q[i];
            float d[3], l = 0.0f;
            q->age += k;
            if (q->size > 0.5f) q->size -= 0.01f * k;
            if (e->t < 25.0f) continue;
            for (int j = 0; j < 3; j++) { d[j] = h[q->spin][j] - q->p[j]; l += d[j] * d[j]; }
            l = rs_sqrtf(l);
            if (l < 0.2f || e->t > 160.0f) {
                if (!e->has) { e->has = 1; g->hands = 1; }        /* not started from here: an emitter cannot start another */
                *q = e->q[--e->n]; i--;
                continue;
            }
            if (q->v[0] < 0.2f) q->v[0] += 0.006f * k;
            for (int j = 0; j < 3; j++) q->p[j] += d[j] / l * q->v[0] * k;
        }
    } else if (e->kind == SH_HANDS) {
        on = e->t < 35.0f;
        e->n = 0;
        for (int i = 0; on && i < 2; i++) {
            RsCgP *q = rs_cg_add(e, h[i], 0.5f + 0.1f * rs_sinf(e->t * 0.8f));
            if (q && e->t > 15.0f) q->alpha = 255.0f * (35.0f - e->t) / 20.0f;
        }
    } else if (e->kind == SH_ORB) {
        /* DA 0xA0850: green souls rise from the victim's body and are drawn into him */
        on = g->orbs;
        for (int i = 0; i < e->n; i++) {
            RsCgP *q = &e->q[i];
            float d[3], l = 0.0f, dr = 1.0f - 0.03f * k;
            q->age += k;
            for (int j = 0; j < 3; j++) { d[j] = CYF(me + 0xA0u + 4u * j) - q->p[j]; l += d[j] * d[j]; }
            l = rs_sqrtf(l);
            if ((l < 0.2f && q->age > 4.0f) || q->age > 240.0f) { *q = e->q[--e->n]; i--; continue; }
            for (int j = 0; j < 3; j++) {
                q->v[j] = (q->v[j] + (l > 0.01f ? d[j] / l : 0.0f) * 0.01f * k) * dr;
                q->p[j] += q->v[j] * k;
            }
        }
        for (; g->norb > 0; g->norb--) {
            RsCgP *q = rs_cg_add(e, g->orb_at, 0.5f);
            if (q) { q->v[0] = rs_klap_rnd(0.2f); q->v[1] = 0.05f + rs_klap_rnd(0.05f); q->v[2] = rs_klap_rnd(0.2f); }
        }
    } else if (e->kind == SH_OSPARK) {                    /* the sparks they trail */
        RsCgE *o = g->e[SH_ORB];
        on = g->orbs;
        for (int i = 0; i < e->n; i++) {
            RsCgP *q = &e->q[i];
            q->age += k;
            q->alpha = 255.0f * (1.0f - q->age / 22.0f);
            if (q->age > 20.0f) { *q = e->q[--e->n]; i--; continue; }
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        }
        for (int i = 0; o && o->em && i < o->n && i < 8; i++) {
            for (int j = 0; j < 3; j++) a[j] = o->q[i].p[j] + rs_klap_rnd(0.05f);
            RsCgP *q = rs_cg_add(e, a, 0.3f);
            if (q) for (int j = 0; j < 3; j++) q->v[j] = rs_klap_rnd(0.004f);
        }
    } else if (e->kind == SH_RING) {
        /* DA 0xB78D0: a green shock wave when he lands, 0.375 m above the floor */
        on = t0 < 5.0f;
        for (int i = 0; i < e->n; i++) {
            RsCgP *q = &e->q[i];
            float dr = 1.0f - RS_SH_RING_DRAG * k;
            q->age += k;
            q->alpha = 255.0f * (1.0f - q->age / 60.0f);
            if (q->age > 59.0f) { *q = e->q[--e->n]; i--; continue; }
            for (int j = 0; j < 3; j += 2) { q->v[j] *= dr; q->p[j] += q->v[j] * k; }
        }
        for (int i = 0; on && i < 50; i++) {
            float an = rs_klap_rnd(3.1415927f), q0 = rs_sinf(an) * 0.25f, q2 = rs_cosf(an) * 0.25f;
            a[0] = e->c[0] + q0; a[1] = e->c[1]; a[2] = e->c[2] + q2;
            RsCgP *q = rs_cg_add(e, a, 0.5f);
            if (q) { q->v[0] = q0; q->v[2] = q2; }
        }
    } else {
        /* the beam: rings of sparks that run from his head to the victim and grow on the way */
        u32 v = e->skel;
        float l = 0.0f, d[3], u[3], w[3];
        on = g->beam;
        e->n = 0;
        rs_bone_pos(me, 0x10u, a); rs_bone_pos(v, 9u, b);
        for (int j = 0; j < 3; j++) { d[j] = b[j] - a[j]; l += d[j] * d[j]; }
        l = rs_sqrtf(l);
        if (on && l > 0.1f) {
            for (int j = 0; j < 3; j++) d[j] /= l;
            float hl = rs_sqrtf(d[0] * d[0] + d[2] * d[2]);
            if (hl < 0.05f) { d[0] += 0.1f; hl = 0.1f; }
            u[0] = d[2] / hl; u[1] = 0.0f; u[2] = -d[0] / hl;
            w[0] = d[1] * u[2] - d[2] * u[1]; w[1] = d[2] * u[0] - d[0] * u[2]; w[2] = d[0] * u[1] - d[1] * u[0];
            for (int i = 0; i < 12; i++) {
                float x = (float)i / 12.0f + e->t * 0.02f;
                x -= (float)(int)x;
                float r = 0.04f + 0.2f * x;
                for (int c = 0; c < 10; c++) {
                    float an = 0.6283185f * (float)c + e->t * 0.25f + x * 6.0f, s = rs_sinf(an) * r, o = rs_cosf(an) * r, p[3];
                    for (int j = 0; j < 3; j++) p[j] = a[j] + d[j] * (0.12f + x * (l - 0.1f)) + u[j] * o + w[j] * s;
                    RsCgP *q = rs_cg_add(e, p, 0.14f + 0.1f * x);
                    if (q && x > 0.85f) q->alpha = 255.0f * (1.0f - x) / 0.15f;
                }
            }
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = flip ? (u32)q->age & 15u : 0u, cam = CYU(0x006217F4u);
        float al = q->alpha, dx, dy, dz;
        if (cam) {                                        /* fire that flies past the camera must not fill the screen */
            dx = CYF(cam + 0xA0u) - q->p[0]; dy = CYF(cam + 0xA4u) - q->p[1]; dz = CYF(cam + 0xA8u) - q->p[2];
            float l = rs_sqrtf(dx * dx + dy * dy + dz * dz);
            if (l < 2.2f) al *= l < 1.0f ? 0.0f : (l - 1.0f) / 1.2f;
        }
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)al << 24) | (e->kind == SH_RING ? 0x96FF96u : 0xFFFFFFu);
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_sh_fx(int p, int kind, u32 on)
{
    static const char *const tn[SH_N] = { "SH_GLOW", "SH_FIRE", "SH_FIRE", "SH_SPARK", "SH_SOUL", "SH_BEAM", "SH_SOUL", "SH_SPARK", "SH_SOUL" };
    return rs_fx_start(&g_rs_sh[p].e[kind], p, kind, tn[kind], (void *)rs_sh_emit, on, kind == SH_TRAIL || kind == SH_BURST ? 0.25f : 1.0f);
}
static int rs_sh_start(int p, int i, const float *at, float radius)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsShBall *b = &g_rs_sh[p].b[i];
    u32 skel = CYU(rs_fighter(p) + 0x30u);
    memset(b, 0, sizeof *b);
    off[0] = off[1] = off[2] = 0.0f;
    u32 po = ((start_t)0x00176D50u)(i == 1 ? 0x18u : 0x19u, 0u, 0, 0.2f, 10.0f, off), proj = CYU(0x00471AF4u);
    if (!po || !proj) { printf("[shang] projectile not started\n"); return 0; }
    ((void (*)(u32, float, u32))0x00178460u)(0xDDu, 0.1f, 0u);
    CYF(proj + 0x30u) = 120.0f;
    CYF(proj + 0x50u) = radius;
    float vx = CYF(po + 0xB0u), vz = CYF(po + 0xB8u), l = rs_sqrtf(vx * vx + vz * vz), yaw = CYF(skel + 0xD4u);
    b->dir[0] = l > 0.01f ? vx / l : rs_sinf(yaw);
    b->dir[2] = l > 0.01f ? vz / l : rs_cosf(yaw);
    memcpy(b->pos, at, 12); memcpy(b->base, at, 12);
    memcpy((void *)(po + 0xA0u), at, 12);
    CYF(po + 0xB0u) = b->dir[0] * 0.2f; CYF(po + 0xB4u) = 0.0f; CYF(po + 0xB8u) = b->dir[2] * 0.2f;
    CYU(po + 8u) |= 5u;
    b->po = po; b->poid = CYU(po + 4u); b->proj = proj; b->fly = 1;
    g_rs_sh[p].tick = CYU(0x0061C3F8u);
    return 1;
}
static void rs_sh_hold(int p)
{
    RsShang *g = &g_rs_sh[p];
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u;
    if (!me) return;
    g->hold = 60.0f; g->ctl = CYU(0x005FE9C4u); g->rec = g->ctl ? CYU(g->ctl + 0x2Cu) : 0u;
    rs_sh_fx(p, SH_BALL, me);
}
/* both fireballs: out to the sides on half a sine wave, together again `len` metres away */
static void rs_sh_arc(int p, float len)
{
    RsShang *g = &g_rs_sh[p];
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u;
    float h[2][3], d[3];
    if (!me) return;
    g->hold = 0.0f;
    rs_bone_pos(me, 0x19u, h[0]); rs_bone_pos(me, 0x18u, h[1]);
    for (int i = 0; i < 2; i++) {
        if (!rs_sh_start(p, i, h[i], 0.4f)) continue;
        RsShBall *b = &g->b[i];
        for (int j = 0; j < 3; j++) d[j] = h[i][j] - h[1 - i][j];
        float s = d[0] * b->dir[2] - d[2] * b->dir[0] < 0.0f ? -1.0f : 1.0f;
        b->len = len;
        b->side[0] = b->dir[2] * s * len * 0.7f; b->side[2] = -b->dir[0] * s * len * 0.7f;
    }
    rs_sh_fx(p, SH_BALL, me); rs_sh_fx(p, SH_TRAIL, me);
    rs_snd(RS_SH_SND(0u));
    if (rs_dbg_special()) printf("[shang] P%d 3D fire, %d cm\n", p + 1, (int)(len * 100));
}
static void rs_sh_straight(int p)
{
    RsShang *g = &g_rs_sh[p];
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u;
    float a[3], b[3];
    if (!me) return;
    g->hold = 0.0f;
    rs_bone_pos(me, 0x19u, a); rs_bone_pos(me, 0x18u, b);
    for (int j = 0; j < 3; j++) a[j] = (a[j] + b[j]) * 0.5f;
    if (!rs_sh_start(p, 2, a, 0.25f)) return;
    rs_sh_fx(p, SH_BALL, me); rs_sh_fx(p, SH_TRAIL, me);
    rs_snd(RS_SH_SND(0u));
    if (rs_dbg_special()) printf("[shang] P%d straight fire from %d %d %d mm\n", p + 1, (int)(a[0] * 1000), (int)(a[1] * 1000), (int)(a[2] * 1000));
}
static void rs_shang_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    for (int p = 0; p < 2; p++) {
        RsShang *g = &g_rs_sh[p];
        if (g->tick == now) continue;
        g->tick = now;
        u32 f = rs_fighter(p);
        if (g->hands) { g->hands = 0; if (f) rs_sh_fx(p, SH_HANDS, CYU(f + 0x30u)); }
        if (g->hold > 0.0f) {
            g->hold -= rs_dt();
            if (!f || !g->ctl || CYU(g->ctl + 0x2Cu) != g->rec) g->hold = 0.0f;     /* interrupted */
        }
        for (int i = 0; i < 3; i++) {
            RsShBall *b = &g->b[i];
            if (!b->fly) continue;
            b->t += rs_dt();
            if (f && rs_obj_ok(b->po, b->poid) && b->t < 130.0f) {
                memcpy(b->pos, (void *)(b->po + 0xA0u), 12);
                if (b->len <= 0.0f) continue;
                float end = b->len / 0.2f, s, n[3];
                if (b->t < end) {
                    s = rs_sinf(3.1415927f * (b->t + 1.0f) / end);
                    for (int j = 0; j < 3; j++) n[j] = b->base[j] + b->dir[j] * 0.2f * (b->t + 1.0f) + b->side[j] * s;
                    for (int j = 0; j < 3; j++) CYF(b->po + 0xB0u + 4u * (u32)j) = n[j] - b->pos[j];
                    CYU(b->po + 8u) |= 4u;
                    continue;
                }
                CYF(b->proj + 0x30u) = 0.0f;                                  /* nobody there: it bursts where they meet */
            }
            b->fly = 0;
            if (f) { RsCgE *e = rs_sh_fx(p, SH_BURST, CYU(f + 0x30u)); if (e) memcpy(e->c, b->pos, 12); }
            if (rs_dbg_special()) printf("[shang] P%d fireball %d bursts after %d ticks at %d %d %d mm\n", p + 1, i, (int)b->t, (int)(b->pos[0] * 1000), (int)(b->pos[1] * 1000), (int)(b->pos[2] * 1000));
        }
    }
}

/* Soul Steal (DA 0x51C30): 3.3 m, unarmed until the 12th tick; takes 0.1 and gives him 0.09 */
static void rs_sh_soul(int p)
{
    typedef u32 (*area_t)(float, float, u32, float, u32);
    int hit = 0, i = 0;
    for (; i < 12 && !hit; i++) {
        if (((area_t)0x0006F4D0u)(0.25f, 3.3f, 0xC3u, 0.1f, 0u)) hit = 1;
        else rs_yield(1.0f);
    }
    if (hit) {
        u32 at = p ? 0x0062103Cu : 0x00620FD0u;
        float h = CYF(at) + 0.09f;
        if (CYF(at) > 0.0f) CYF(at) = h > 1.0f ? 1.0f : h;
        for (u32 s = 14u; s < 17u; s++) rs_snd(RS_SH_SND(s));
    } else {
        ((void (*)(u32, u32))0x000BC4A0u)(0u, p == 0);
        ((void (*)(u32))0x00073AC0u)(0x4206u);
        ((void (*)(u32))0x00073AA0u)(0u);
    }
    if (rs_dbg_special()) printf("[shang] P%d soul steal: %s, health %d\n", p + 1, hit ? "hit" : "miss", (int)(CYF(p ? 0x0062103Cu : 0x00620FD0u) * 1000));
    for (; i < 40; i++) rs_yield(1.0f);
}
static void rs_sh_stolen(int p)                          /* on the victim's task */
{
    u32 v = rs_fighter(p);
    if (v && rs_fighter(1 - p)) rs_sh_fx(1 - p, SH_SOUL, CYU(v + 0x30u));
    rs_voice_group(3u);
}

/* the fatality (DA 0x64230): a beam of energy lifts the victim, and it is slammed into the ground three times */
static void rs_sh_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    typedef void (*shake_t)(u32, float);
    static float goff[3] = { 0.0f, 0.0f, 0.0f }, gdir[3] = { 0.0f, 0.3f, 0.2f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[2], loop = 0, gu = 0, gid = 0, burst = 0;
    float next = 9999.0f, soul = 9999.0f;
    RsShang *g = &g_rs_sh[p];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 2; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[shang] fatality anim 0x%x missing\n", a[1 + i]); return; }
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float cx = CYF(me + 0xA0u) + sx * 0.6f, cz = CYF(me + 0xA8u) + sz * 0.6f, cr = rs_sqrtf(cx * cx + cz * cz);
    if (cr > 3.0f) {                                      /* room for the slams and the camera */
        CYF(me + 0xA0u) -= cx * (1.0f - 3.0f / cr); CYF(me + 0xA8u) -= cz * (1.0f - 3.0f / cr);
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 1.2f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 1.2f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    CYU(v + 8u) &= ~0x300u;
    rs_fat_camera(me, v, 1.6f, 4.0f, 1.45f, 0.95f, 1.3f);     /* DA: 3.2 m, too close for the lifted victim here */
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    ((blend_t)0x000FACB0u)(vc, r[1], 3u, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 1.0f;
    g->orbs = 1; g->norb = 0;
    rs_sh_fx(p, SH_ORB, me);
    rs_sh_fx(p, SH_OSPARK, me);
    rs_mv_log("shang start", me, v, mc);
    /* act: 1 beam on, 2/3/4 slams, 5 blood, 6 the jump onto the body, 8 end of the noise */
    static const struct { float f; u8 snd, act, b0, b1, b2, gush; } ev[] = {
        { 30.0f, 0, 1, 0, 0, 0, 0 }, { 205.0f, 0x21, 0, 0, 0, 0, 0 }, { 215.0f, 11, 2, 9, 0x10, 0x11, 0x11 }, { 250.0f, 0, 5, 9, 0, 0, 0 },
        { 340.0f, 0x22, 0, 0, 0, 0, 0 }, { 348.0f, 11, 3, 9, 0x10, 0xF, 1 }, { 390.0f, 0, 5, 9, 0, 0, 0 },
        { 515.0f, 0x23, 0, 0, 0, 0, 0 }, { 527.0f, 11, 4, 9, 0x10, 0x11, 9 }, { 640.0f, 0, 7, 0, 0, 0, 0 }, { 660.0f, 0, 9, 0, 0, 0, 0 }, { 680.0f, 0, 9, 0, 0, 0, 0 }, { 700.0f, 12, 6, 9, 0x10, 0x11, 3 },
        { 1050.0f, 0, 8, 0, 0, 0, 0 } };
    for (int i = 0, n = 0; i < 1400 && CYF(mc + 0x38u) < 1140.0f; i++) {
        float f = CYF(mc + 0x38u);
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            u32 x = ev[n].act;
            const u8 bn[3] = { ev[n].b0, ev[n].b1, ev[n].b2 };
            if (ev[n].snd) rs_snd(RS_SH_SND(ev[n].snd));
            if (x == 1u) {
                g->beam = 1;
                rs_sh_fx(p, SH_BEAM, v);
                loop = ((u32 (*)(u32))0x001B6F70u)(RS_SH_SND(10u));
                rs_cy_voice(vf, 7u);
            }
            if ((x >= 2u && x <= 4u) || x == 6u) {
                ((shake_t)0x00050510u)(x == 6u ? 4u : 3u, x == 6u ? 0.05f : 0.02f);
                rs_snd(RS_SH_SND(x == 2u ? 13u : x == 3u ? 14u : x == 4u ? 13u : 1u));
                rs_sfx_group(1u);
                rs_cy_voice(vf, x == 6u ? 7u : 3u);
                rs_kh_puddle(vf, v, 9u);
                ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
                for (int j = 0; j < 3; j++) if (bn[j]) rs_cy_blood(j ? 7u : 0x18u, bn[j], vf, v);
                rs_matcher_end(&gu, gid);
                gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, ev[n].gush, goff, gdir); gid = gu ? CYU(gu + 4u) : 0u;
            }
            if (x >= 2u && x <= 4u) {                      /* two souls leave the body at each slam */
                rs_bone_pos(v, 9u, g->orb_at);
                g->norb = 2;
            }
            if (x == 7u) CYU(me + 8u) &= ~0x300u;          /* he leaps: the floor must not hold him (DA 0x56720) */
            if (x == 4u) {
                g->beam = 0;
                if (loop) ((void (*)(u32))0x001B74C0u)(loop);
                loop = 0;
            }
            if (x == 5u) rs_cy_blood(7u, bn[0], vf, v);
            if (x == 6u) {
                RsCgE *re = rs_sh_fx(p, SH_RING, me);
                if (re) { re->c[0] = CYF(me + 0xA0u); re->c[1] = CYF(0x00620F54u) + 0.375f; re->c[2] = CYF(me + 0xA8u); }
                soul = 705.0f;
                CYU(v + 8u) |= 0x100u;
                rs_kh_puddle(vf, v, 0x10u); rs_kh_puddle(vf, v, 1u);
                loop = ((u32 (*)(u32))0x001B6F70u)(RS_SH_SND(17u));
                next = 715.0f;
            }
            if (x == 8u) { next = 9999.0f; if (loop) ((void (*)(u32))0x001B74C0u)(loop); loop = 0; }
            rs_mv_log("shang", me, v, mc);
        }
        if (f >= soul && f < 1050.0f) {                    /* and five more every 50 ticks while he stands on it */
            soul += 50.0f;
            rs_bone_pos(v, 9u, g->orb_at);
            g->norb = 5;
        }
        if (f >= next) {                                  /* standing on the victim: pieces fly */
            next += 17.0f;
            if (++burst % 3 == 0) {
                rs_snd(RS_SH_SND(13u));
                rs_cy_blood(0x18u, 9u, vf, v);
                rs_matcher_end(&gu, gid);
                gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 3u, goff, gdir); gid = gu ? CYU(gu + 4u) : 0u;
            } else rs_cy_blood(7u, burst & 1 ? 9u : 0x10u, vf, v);
        }
        rs_yield(1.0f);
    }
    g->beam = 0;
    g->orbs = 0;
    CYF(vc + 0x44u) = 0.0f;                               /* stays down */
    rs_matcher_end(&gu, gid);
    rs_mv_log("shang end", me, v, mc);
    rs_yield(60.0f);
}


/* ---- MKDA Frost (DA 0x138060 / 0xEBF90 / 0x5C420) = native 52, tools/mkda/frost_moves.py ----
 *   0xA0  Ground Ice: she sprays the floor, then ice runs along it towards the opponent (23 pieces, 0.26 m apart)
 *   0xA1  fatality (args: her anims in loop out kick, the victim's, its flying upper body)
 * An invisible Deception projectile runs along with the ice and does the hit (reaction 0xA0 = frozen). */
#define RS_FR_SND(e) (0x6800u + (e))
#define RS_FR_N 23
enum { FR_SPRAY, FR_MIST, FR_BEAM, FR_GLOW, FR_SHARD, FR_N };
typedef struct { u32 obj, oid; float s, wait; } RsFrPiece;
typedef struct {
    u32 tick, po, poid, proj; int run, n, beam, glow, piece, show; float t, org[3], dir[3], yaw;
    RsFrPiece s[RS_FR_N], ice[9]; float alpha[9]; RsCgE *e[FR_N];
} RsFrost;
static RsFrost g_rs_fr[2];

static float rs_fr_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * FR_N; i++) {
        RsCgE *x = g_rs_fr[i / FR_N].e[i % FR_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsFrost *g = &g_rs_fr[e->p];
    u32 f = rs_fighter(e->p), me = f ? CYU(f + 0x30u) : 0u, tint = 0xFFFFFFu;
    float k = rs_dt(), t0 = e->t, fl = CYF(0x00620F54u), a[3], b[3];
    int on = 0;
    if (!me || !rs_obj_ok(e->skel, e->sid)) { e->em = 0; return -1.0f; }
    int mir = (int)((CYU(me + 8u) >> 17) & 1u), hand = mir ? 0x18 : 0x19;
    e->t += k;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        int dead = 0;
        q->age += k;
        for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
        if (e->kind == FR_SPRAY) dead = q->age > 16.0f || q->p[1] < fl;
        else if (e->kind == FR_MIST) { q->size += 0.006f * k; q->alpha -= 4.0f * k; dead = q->alpha <= 0.0f; }
        else if (e->kind == FR_BEAM) { q->alpha = q->age > 14.0f ? 100.0f * (20.0f - q->age) / 6.0f : 100.0f; dead = q->age >= 20.0f; }
        else if (e->kind == FR_SHARD) {
            q->v[1] -= 0.006f * k;
            if (q->p[1] < fl + 0.02f && q->v[1] < 0.0f) { q->p[1] = fl + 0.02f; q->v[1] *= -0.35f; q->v[0] *= 0.6f; q->v[2] *= 0.6f; if (q->v[1] < 0.02f) q->v[0] = q->v[1] = q->v[2] = 0.0f; }
            if (q->age > 110.0f) q->alpha -= 4.0f * k;
            dead = q->alpha <= 0.0f;
        }
        if (dead) { *q = e->q[--e->n]; i--; }
    }
    if (e->kind == FR_SPRAY) {
        on = g->run && e->t < 24.0f;
        rs_bone_pos(me, (u32)hand, a);
        for (int i = 0; on && i < 8; i++) {
            RsCgP *q = rs_cg_add(e, a, 0.2f);
            if (!q) break;
            q->alpha = 110.0f;
            float d[3] = { g->dir[0] + rs_klap_rnd(0.25f), -0.75f + rs_klap_rnd(0.2f), g->dir[2] + rs_klap_rnd(0.25f) }, v = 0.09f + rs_klap_rnd(0.03f);
            for (int j = 0; j < 3; j++) { q->v[j] = d[j] * v; q->p[j] += d[j] * v * rs_klap_rnd(0.5f); }
        }
    } else if (e->kind == FR_MIST) {
        for (int i = 0; i < RS_FR_N; i++) {
            RsFrPiece *s = &g->s[i];
            if (!s->obj) continue;
            on = 1;
            if (s->wait > 0.0f || rs_klap_rnd(1.0f) < 0.72f) continue;
            a[0] = CYF(s->obj + 0xA0u) + rs_klap_rnd(0.2f); a[1] = fl + 0.06f; a[2] = CYF(s->obj + 0xA8u) + rs_klap_rnd(0.2f);
            RsCgP *q = rs_cg_add(e, a, 0.16f);
            if (q) { q->alpha = 110.0f; q->v[1] = 0.006f + rs_klap_rnd(0.003f); q->v[0] = rs_klap_rnd(0.004f); q->v[2] = rs_klap_rnd(0.004f); }
        }
        tint = 0xD6E6FFu;
    } else if (e->kind == FR_BEAM) {
        on = g->beam;
        rs_bone_pos(me, mir ? 0x1Bu : 0x1Au, a); rs_bone_pos(e->skel, 9u, b);
        for (int i = 0; on && i < 3; i++) {
            RsCgP *q = rs_cg_add(e, a, 0.4f);
            if (!q) break;
            q->alpha = 100.0f;
            for (int j = 0; j < 3; j++) q->v[j] = (b[j] - a[j]) * 0.05f + rs_klap_rnd(0.012f);
            float s = 0.5f + rs_klap_rnd(0.5f);
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * s;
        }
    } else if (e->kind == FR_GLOW) {
        on = g->glow;
        e->n = 0;
        rs_bone_pos(me, (u32)hand, a);
        if (on) rs_cg_add(e, a, 0.2f + 0.02f * rs_sinf(e->t * 0.7f));
    } else {
        on = t0 < 1.0f;
        for (int i = 0; on && i < 90; i++) {
            for (int j = 0; j < 3; j++) a[j] = e->c[j] + rs_klap_rnd(j == 1 ? 0.35f : 0.22f);
            RsCgP *q = rs_cg_add(e, a, 0.05f + 0.03f * (1.0f + rs_klap_rnd(1.0f)));
            if (!q) break;
            q->spin = i & 15;
            for (int j = 0; j < 3; j++) q->v[j] = e->v[j] + rs_klap_rnd(0.06f);
            q->v[1] += 0.03f;
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u), cam = CYU(0x006217F4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = e->kind == FR_SHARD ? ((u32)q->spin + (q->age < 60.0f ? (u32)(q->age * 0.4f) : 24u)) & 15u : 0u;
        float al = q->alpha;
        if (cam) {                                        /* nothing may fill the screen right in front of the camera */
            float dx = CYF(cam + 0xA0u) - q->p[0], dy = CYF(cam + 0xA4u) - q->p[1], dz = CYF(cam + 0xA8u) - q->p[2];
            float l = rs_sqrtf(dx * dx + dy * dy + dz * dz);
            if (l < 1.6f) al *= l < 0.6f ? 0.0f : l - 0.6f;
        }
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)al << 24) | tint;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_fr_fx(int p, int kind, u32 on)
{
    static const char *const tn[FR_N] = { "FR_CRYSTAL", "FR_MIST", "FR_CRYSTAL", "FR_GLOW", "FR_SHARDS" };
    return rs_fx_start(&g_rs_fr[p].e[kind], p, kind, tn[kind], (void *)rs_fr_emit, on, kind == FR_SHARD ? 0.25f : 1.0f);
}
static void rs_fr_drop(RsFrPiece *s)
{
    if (rs_obj_ok(s->obj, s->oid)) ((void (*)(u32))0x00132980u)(s->obj);
    s->obj = 0;
}
/* an unskinned model of her pack, at `at`, turned by yaw */
static int rs_fr_prop(RsFrPiece *s, int p, const char *name, const float *at, float yaw, float sx, float sy, float sz)
{
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    s->obj = skel ? ((u32 (*)(const char *, int, u32, u32))0x00023CC0u)(name, p, 0x600Eu, 0u) : 0u;
    if (!s->obj) { printf("[frost] no %s model in player %d's pack\n", name, p); return 0; }
    ((void (*)(u32))0x00130A10u)(s->obj);
    CYU(s->obj + 0x2Cu) = CYU(skel + 0x2Cu);
    s->oid = CYU(s->obj + 4u);
    memcpy((void *)(s->obj + 0xA0u), at, 12);
    ((void (*)(u32, float, float, float))0x000403B0u)(s->obj, 0.0f, yaw, 0.0f);
    rs_scale(s->obj, 1.0f);
    CYF(s->obj + 0xF0u) = sx; CYF(s->obj + 0xF4u) = sy; CYF(s->obj + 0xF8u) = sz;
    CYU(s->obj + 8u) |= 1u;
    return 1;
}
static void rs_fr_path(RsFrost *g, float t, float *at)      /* where the front of the ice is at tick t */
{
    float d = t < 7.0f ? 0.2f : 1.35f + 0.26f * (t - 8.0f);   /* stays with her until the ice starts */
    at[0] = g->org[0] + g->dir[0] * d; at[2] = g->org[2] + g->dir[2] * d;
    at[1] = CYF(0x00620F54u) + 0.2f;
}
static void rs_fr_ice(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsFrost *g = &g_rs_fr[p];
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u, fo = rs_fighter(1 - p), v = fo ? CYU(fo + 0x30u) : 0u;
    if (!me) return;
    for (int i = 0; i < RS_FR_N; i++) rs_fr_drop(&g->s[i]);
    off[0] = off[1] = off[2] = 0.0f;
    float yaw = CYF(me + 0xD4u), dx = rs_sinf(yaw), dz = rs_cosf(yaw);
    if (v) {
        float x = CYF(v + 0xA0u) - CYF(me + 0xA0u), z = CYF(v + 0xA8u) - CYF(me + 0xA8u), l = rs_sqrtf(x * x + z * z);
        if (l > 0.1f) { dx = x / l; dz = z / l; }
    }
    memcpy(g->org, (void *)(me + 0xA0u), 12);
    g->dir[0] = dx; g->dir[1] = 0.0f; g->dir[2] = dz; g->yaw = yaw + 3.1415927f + 1.178f;
    g->t = 0.0f; g->n = 0; g->run = 1; g->tick = CYU(0x0061C3F8u);
    u32 po = ((start_t)0x00176D50u)(0x19u, 0u, 0, 0.26f, 10.0f, off), proj = CYU(0x00471AF4u);
    g->po = 0;
    if (po && proj) {
        float at[3];
        ((void (*)(u32, float, u32))0x00178460u)(0xA0u, 0.0f, 1u);
        CYF(proj + 0x30u) = 40.0f;
        CYF(proj + 0x50u) = 0.2f;
        rs_fr_path(g, 0.0f, at);
        memcpy((void *)(po + 0xA0u), at, 12);
        CYF(po + 0xB0u) = CYF(po + 0xB4u) = CYF(po + 0xB8u) = 0.0f;
        CYU(po + 8u) |= 5u;
        g->po = po; g->poid = CYU(po + 4u); g->proj = proj;
    } else printf("[frost] projectile not started\n");
    rs_fr_fx(p, FR_SPRAY, me);
    if (rs_dbg_special()) printf("[frost] P%d ground ice from %d %d mm\n", p + 1, (int)(g->org[0] * 1000), (int)(g->org[2] * 1000));
}
static void rs_frost_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    float k = rs_dt();
    for (int p = 0; p < 2; p++) {
        RsFrost *g = &g_rs_fr[p];
        if (g->tick == now) continue;
        g->tick = now;
        u32 f = rs_fighter(p);
        if (!f) { g->run = g->po = 0; for (int i = 0; i < RS_FR_N; i++) g->s[i].obj = 0; for (int i = 0; i < 9; i++) g->ice[i].obj = 0; continue; }
        if (g->run) {
            g->t += k;
            if (g->po) {
                if (!rs_obj_ok(g->po, g->poid)) {
                    g->po = 0;
                    rs_snd(RS_FR_SND(2u));
                    if (rs_dbg_special()) { u32 o = rs_fighter(1 - p); printf("[frost] P%d ice hits at tick %d, victim state %x\n", p + 1, (int)g->t, o ? CYU(o + 0x214u) : 0u); }
                } else if (g->t >= (float)(8 + RS_FR_N)) { CYF(g->proj + 0x30u) = 0.0f; g->po = 0; if (rs_dbg_special()) printf("[frost] P%d ice ends\n", p + 1); }
                else {
                    float at[3];
                    rs_fr_path(g, g->t + 1.0f, at);
                    for (u32 j = 0; j < 3; j++) CYF(g->po + 0xB0u + 4u * j) = at[j] - CYF(g->po + 0xA0u + 4u * j);
                    CYU(g->po + 8u) |= 4u;
                }
            }
            while (g->n < RS_FR_N && g->t >= 8.0f + (float)g->n) {
                float at[3];
                rs_fr_path(g, 8.0f + (float)g->n, at);
                at[1] = CYF(0x00620F54u);
                RsFrPiece *s = &g->s[g->n];
                s->s = 1.0f; s->wait = 31.0f + 0.5f * (float)g->n;
                if (!rs_fr_prop(s, p, "FR_SPIKE", at, g->yaw, 1.0f, 1.0f, 1.0f)) { g->n = RS_FR_N; break; }
                if (g->n++ == 0) rs_fr_fx(p, FR_MIST, CYU(f + 0x30u));
            }
            int left = g->n < RS_FR_N;
            for (int i = 0; i < g->n && i < RS_FR_N; i++) {
                RsFrPiece *s = &g->s[i];
                if (!s->obj) continue;
                if (!rs_obj_ok(s->obj, s->oid)) { s->obj = 0; continue; }
                left = 1;
                if (s->wait > 0.0f) { s->wait -= k; continue; }
                s->s -= 0.04f * k;
                if (s->s <= 0.04f) { rs_fr_drop(s); continue; }
                rs_scale(s->obj, s->s);
            }
            if (!left) { g->run = 0; if (rs_dbg_special()) printf("[frost] P%d ice has melted\n", p + 1); }
        }
        for (int i = 0; i < 9; i++) {                      /* the block of the fatality: each piece fades in */
            RsFrPiece *s = &g->ice[i];
            if (!s->obj) continue;
            if (!rs_obj_ok(s->obj, s->oid)) { s->obj = 0; continue; }
            float al = i == 8 ? 255.0f : 180.0f;
            if (g->alpha[i] < al) { g->alpha[i] *= 1.0f + 0.08f * k; if (g->alpha[i] > al) g->alpha[i] = al; }
            for (u32 c = 0; c < CYU(s->obj + 0x14u) && c < 4u; c++)
                ((void (*)(u32, u32, u32))0x0020CCF0u)(CYU(s->obj + 0x18u + 4u * c), 0x000801D0u, (u32)g->alpha[i]);
        }
    }
}
/* Deception keeps the frozen pose for Sub-Zero's victims (id 3); Frost's file has the same anim in the same slot */
void rs_freeze_pose_stub(void) ASM_NAME(rs_freeze_pose_stub);
__asm__(
    ".intel_syntax noprefix\n"
    ".globl rs_freeze_pose_stub\n"
    "rs_freeze_pose_stub:\n"
    "mov eax, DWORD PTR ds:0x5fe9d4\n"
    "cmp DWORD PTR [eax+0x1ac], 38\n"
    "je 1f\n"
    "push ecx\n"
    "mov ecx, DWORD PTR g_rs_freezer\n"      /* MKDA's Sub-Zero */
    "cmp DWORD PTR [eax+0x1ac], ecx\n"
    "pop ecx\n"
    "je 1f\n"
    XJMP("0x0019ac40")
    "1: " XJMP("0x0019ac49")
    ".att_syntax prefix\n"
);
static void rs_fr_frozen(u32 vf, int on)
{
    u32 me = CYU(0x005FE9E0u);
    CYU(0x005FE9E0u) = vf;
    if (on) ((void (*)(void))0x0007FA30u)(); else ((void (*)(void))0x0007FDF0u)();
    CYU(0x005FE9E0u) = me;
}
/* the fatality (DA 0x5C420): a block of ice grows around the victim, then she kicks the upper body off */
static void rs_fr_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef void (*shake_t)(u32, float);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    static const float when[9] = { 20.0f, 25.0f, 58.0f, 94.0f, 136.0f, 179.0f, 186.0f, 193.0f, 201.0f };
    static const float high[9] = { 0.119f, 0.375f, 0.682f, 1.039f, 1.334f, 1.334f, 1.334f, 1.334f, 1.183f };
    static const float first[9] = { 126.0f, 9.0f, 9.0f, 9.0f, 9.0f, 72.0f, 72.0f, 72.0f, 162.0f };
    static float goff[3], gdir[3] = { 0.0f, 0.5f, 0.2f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[6];
    RsFrost *g = &g_rs_fr[p];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 6; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[frost] fatality anim 0x%x missing\n", a[1 + i]); return; }
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float cx = CYF(me + 0xA0u) + sx * 1.8f, cz = CYF(me + 0xA8u) + sz * 1.8f, cr = rs_sqrtf(cx * cx + cz * cz);
    if (cr > 3.0f) {                                      /* room for the flying half and the camera */
        CYF(me + 0xA0u) -= cx * (1.0f - 3.0f / cr); CYF(me + 0xA8u) -= cz * (1.0f - 3.0f / cr);
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.25f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.25f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 2.1f, 2.6f, 1.4f, 0.4f, 1.15f);
    rs_mv_play(r[0], 3u, 0.5f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("frost start", me, v, mc);
    rs_snd(RS_FR_SND(8u));
    g->glow = 1;
    rs_fr_fx(p, FR_GLOW, me);
    rs_mv_until(mc, CYF(mc + 0x40u) - 2.0f);
    rs_mv_play(r[1], 0u, 1.0f);
    mc = CYU(0x005FE9C4u);
    for (int i = 0; i < 3; i++) rs_mv_wrap(mc);
    /* the ice */
    rs_fat_camera(me, v, 1.2f, 3.3f, 1.4f, 1.3f, 1.0f);
    rs_mv_play(r[2], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    CYU(v + 8u) &= ~0x300u;
    ((blend_t)0x000FACB0u)(vc, r[4], 3u, 0.1f, 0.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_cy_wait(20.0f);
    rs_snd(RS_FR_SND(6u));
    rs_cy_voice(vf, 3u);
    g->glow = 0; g->beam = 1;
    rs_fr_fx(p, FR_BEAM, v);
    for (int i = 0; i < 9; i++) {
        char name[8] = "FR_ICE0";
        float at[3], b[3];
        rs_mv_until(mc, when[i]);
        rs_bone_pos(v, 0u, b);
        name[6] = (char)('0' + i);
        at[0] = b[0] - sx * 0.1f; at[2] = b[2] - sz * 0.1f;
        at[1] = CYF(0x00620F54u) + high[i] * 0.95f;
        rs_fr_drop(&g->ice[i]);
        g->alpha[i] = first[i];
        rs_fr_prop(&g->ice[i], p, name, at, yaw + 3.1415927f - 0.84f, 1.05f, 0.95f, 1.1f);
        rs_mv_log("frost ice", me, v, vc);
    }
    g->beam = 0;
    rs_fr_frozen(vf, 1);
    rs_mv_until(mc, CYF(mc + 0x40u) - 3.0f);
    /* the kick */
    CYF(vc + 0x44u) = 0.0f;
    rs_fat_camera(me, v, 1.4f, 3.6f, 1.4f, 1.9f, 1.0f);
    rs_mv_play(r[3], 3u, 0.75f);
    mc = CYU(0x005FE9C4u);
    for (int i = 0; i < 60 && CYF(mc + 0x38u) < 15.0f; i++) {
        float m[3], b[3];                                 /* close enough for the foot to reach the chest */
        rs_bone_pos(me, 0u, m); rs_bone_pos(v, 9u, b);
        float gap = (b[0] - m[0]) * sx + (b[2] - m[2]) * sz - 0.95f;
        if (gap > 0.0f && CYF(mc + 0x38u) > 3.0f) { gap *= 0.2f; CYF(me + 0xA0u) += sx * gap; CYF(me + 0xA8u) += sz * gap; CYU(me + 8u) |= 1u; }
        rs_yield(1.0f);
    }
    rs_mv_log("frost kicks", me, v, mc);
    u32 l = 0, c = rs_kh_upper(pl, v, vf, r[5], 0.5f, &l);
    ((void (*)(u32, u32, u32))0x00131F70u)(v, 14u, 0u);
    rs_snd(RS_FR_SND(7u));
    RsCgE *e = rs_fr_fx(p, FR_SHARD, v);
    if (e) { rs_bone_pos(v, 3u, e->c); e->v[0] = sx * 0.05f; e->v[1] = 0.02f; e->v[2] = sz * 0.05f; }
    for (int i = 4; i < 8; i++) rs_fr_drop(&g->ice[i]);
    CYF(mc + 0x44u) = 0.25f; CYF(mc + 0x64u) = 0.2f;
    ((shake_t)0x00050510u)(3u, 0.03f);
    if (c) {
        CYU(l + 8u) &= ~0x300u;
        rs_kh_log("frost upper body", l, c);
        rs_kh_until(c, 22.0f);
        rs_kh_log("frost bursts", l, c);
    }
    /* it bursts on the floor */
    float b[3];
    rs_bone_pos(c ? l : v, c ? 9u : 3u, b);
    ((shake_t)0x00050510u)(3u, 0.03f);
    rs_snd(RS_FR_SND(7u));
    rs_sfx_group(1u);
    rs_fr_frozen(vf, 0);
    e = rs_fr_fx(p, FR_SHARD, v);
    if (e) { memcpy(e->c, b, 12); e->v[0] = sx * 0.02f; e->v[1] = 0.03f; e->v[2] = sz * 0.02f; }
    u32 gu = 0, gid = 0;
    if (c) {
        rs_cy_blood(0x18u, 9u, vf, l);
        rs_cy_blood(7u, 0x10u, vf, l);
        gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, l, 9u, goff, gdir); gid = gu ? CYU(gu + 4u) : 0u;
        rs_kh_puddle(vf, l, 9u);
        rs_yield(2.0f);
        CYF(c + 0x44u) = 0.0f;
        CYF(l + 0xA4u) -= 30.0f;
        CYU(l + 8u) |= 1u;
    }
    CYF(mc + 0x44u) = 0.6f;
    rs_mv_log("frost end", me, v, mc);
    for (int i = 0; i < 75; i++) { if (CYF(mc + 0x38u) >= CYF(mc + 0x40u) - 3.0f) CYF(mc + 0x44u) = 0.0f; if (i == 20) rs_matcher_end(&gu, gid); rs_yield(1.0f); }
    rs_matcher_end(&gu, gid);
}

/* ---- MKDA Kitana (DA 0x8A240 / 0x52960 / 0x13EDF0 / 0x676E0) = native 52, tools/mkda/kitana_moves.ssf ----
 *   0xB0  Fan Lift (arg: the anim that ends it): rings of wind fly from her fan and grow; 8 ticks of strike test
 *   0xB1  fatality, the Kiss of Death (args: her anims kiss and wait, the victim's)
 *   0xB2  fan throw
 *   0xB3  wait (ticks), for the victim's script */
#define RS_KT_SND(e) (0x6900u + (e))
#define RS_KT_N 10
typedef struct {
    u32 tick, ctl, rec, out, snd, po, poid; int run, lifts; u32 last, fobj, fid, frec, fctl, fbits; float fup, next, org[3], dir[3], yaw, spin;
    RsFrPiece ring[RS_KT_N]; RsCgE *e[2];
} RsKitana;
static RsKitana g_rs_kt[2];

static void rs_kt_ring(int p, float t)
{
    RsKitana *g = &g_rs_kt[p];
    float at[3], s = 1.0f + 0.02f * t;
    if (s >= 2.0f) return;
    for (int i = 0; i < RS_KT_N; i++) {
        RsFrPiece *r = &g->ring[i];
        if (r->obj) continue;
        for (int j = 0; j < 3; j++) at[j] = g->org[j] + g->dir[j] * 0.035f * t;
        r->s = s;
        rs_fr_prop(r, p, "KT_RING", at, g->yaw + 3.1415927f, s, s, s);
        return;
    }
}
static void rs_kt_lift(int p, u32 out)
{
    typedef u32 (*area_t)(float, float, u32, float, u32);
    RsKitana *g = &g_rs_kt[p];
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u, now = CYU(0x0061C3F8u);
    if (!me) return;
    if (now - g->last > 300u) g->lifts = 0;               /* DA: not again once the victim has been juggled three times */
    g->yaw = CYF(me + 0xD4u);
    g->dir[0] = rs_sinf(g->yaw); g->dir[1] = 0.0f; g->dir[2] = rs_cosf(g->yaw);
    rs_bone_pos(me, (CYU(me + 8u) >> 17) & 1u ? 0x1Bu : 0x1Au, g->org);
    g->ctl = CYU(0x005FE9C4u); g->rec = CYU(g->ctl + 0x2Cu); g->out = rs_mv_rec(out);
    g->run = 1; g->next = 0.0f; g->tick = now;
    for (int i = 0; i < RS_KT_N; i++) rs_fr_drop(&g->ring[i]);
    for (int i = 0; i < 7; i++) rs_kt_ring(p, 8.0f * (float)i);
    if (g->snd) ((void (*)(u32))0x001B74C0u)(g->snd);
    g->snd = ((u32 (*)(u32))0x001B6F70u)(RS_KT_SND(0u));
    int hit = 0;
    for (int i = 0; i < 8 && !hit; i++) {
        if (g->lifts < 3 && ((area_t)0x0006F4D0u)(0.2f, 2.7f, 0xC4u, 0.0f, 0u)) hit = 1;
        else rs_yield(1.0f);
    }
    if (hit) { g->lifts++; g->last = now; }
    else {
        ((void (*)(u32, u32))0x000BC4A0u)(0u, p == 0);
        ((void (*)(u32))0x00073AC0u)(0x4206u);
        ((void (*)(u32))0x00073AA0u)(0u);
    }
    if (rs_dbg_special()) { u32 o = rs_fighter(1 - p); printf("[kitana] P%d fan lift: %s (%d), victim state %x\n", p + 1, hit ? "hit" : "miss", g->lifts, o ? CYU(o + 0x214u) : 0u); }
    rs_yield(hit ? 10.0f : 60.0f);
}
/* on the victim's task: a hit stops the anim process (0x19E8D0), start it again; with object flags 8 / 9 the floor
 * contact would pull the floating body down to the ground (put back by the tick once another anim runs) */
static void rs_kt_float(int p, float ticks)
{
    RsKitana *g = &g_rs_kt[p];
    u32 f = rs_fighter(p), v = f ? CYU(f + 0x30u) : 0u, c = CYU(0x005FE9C4u);
    ((void (*)(u32, u32))0x0013BB40u)(CYU(0x005FE9D0u), 0x000FF680u);
    if (c) CYF(c + 0x44u) = 1.0f;
    if (v && c && !g->fobj && ticks < 1.0f) {             /* before the anim starts */
        g->fobj = v; g->fid = CYU(v + 4u); g->fctl = c; g->frec = 0; g->fup = 0.0f;
        g->fbits = CYU(v + 8u) & 0x300u;
        CYU(v + 8u) &= ~0x300u;
        return;
    }
    if (g->fobj == v && c && !g->frec) g->frec = CYU(c + 0x2Cu);
    rs_yield(ticks);
}
static void rs_kt_fan(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsKitana *g = &g_rs_kt[p];
    off[0] = off[1] = off[2] = 0.0f;
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u;
    u32 po = me ? ((start_t)0x00176D50u)(0x18u, 0u, "KT_FAN", 0.23f, 10.0f, off) : 0u, proj = CYU(0x00471AF4u);
    g->po = 0;
    if (!po || !proj) { printf("[kitana] fan not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0x2Cu, 0.09f, 0u);
    CYF(proj + 0x30u) = 200.0f;
    g->po = po; g->poid = CYU(po + 4u); g->spin = 0.0f;
    if (rs_dbg_special()) printf("[kitana] P%d throws her fan\n", p + 1);
}
static void rs_kitana_tick(void)
{
    u32 now = CYU(0x0061C3F8u);
    float k = rs_dt();
    for (int p = 0; p < 2; p++) {
        RsKitana *g = &g_rs_kt[p];
        if (g->tick == now) continue;
        if (p == 0) g_kt_rings = 0;
        g->tick = now;
        u32 f = rs_fighter(p);
        if (!f) { g->run = 0; g->po = 0; g->fobj = 0; g->snd = 0; g->lifts = 0; for (int i = 0; i < RS_KT_N; i++) g->ring[i].obj = 0; continue; }
        if (g->fobj && (!rs_obj_ok(g->fobj, g->fid) || (g->frec && CYU(g->fctl + 0x2Cu) != g->frec))) {
            if (rs_obj_ok(g->fobj, g->fid)) CYU(g->fobj + 8u) |= g->fbits;
            g->fobj = 0;
        }
        if (g->fobj && g->frec && g->fup < 0.5f) {          /* the anim floats 0.5 m up, but only its changes are applied */
            float up = 0.03f * k;
            g->fup += up;
            CYF(g->fobj + 0xA4u) += up;
            CYU(g->fobj + 8u) |= 1u;
        }
        if (g->po) {
            if (!rs_obj_ok(g->po, g->poid)) {
                g->po = 0;
                if (rs_dbg_special()) { u32 o = rs_fighter(1 - p); printf("[kitana] P%d fan gone, victim state %x\n", p + 1, o ? CYU(o + 0x214u) : 0u); }
            } else { g->spin += 0.45f * k; ((void (*)(u32, float, float, float))0x000403B0u)(g->po, 0.0f, g->spin, 1.5707963f); }
        }
        if (g->run) {
            u32 rec = CYU(g->ctl + 0x2Cu);
            if (rec != g->rec && (rec != g->out || CYF(g->ctl + 0x38u) >= 12.0f)) g->run = 0;
            else if ((g->next += k) >= 8.0f) { g->next = 0.0f; rs_kt_ring(p, 0.0f); }
        }
        int left = g->run;
        for (int i = 0; i < RS_KT_N; i++) {
            RsFrPiece *r = &g->ring[i];
            if (!r->obj) continue;
            if (!rs_obj_ok(r->obj, r->oid)) { r->obj = 0; continue; }
            r->s += 0.02f * k;
            if (r->s >= 2.0f) { rs_fr_drop(r); continue; }
            g_kt_rings = 1;
            left = 1;
            for (u32 j = 0; j < 3; j++) CYF(r->obj + 0xA0u + 4u * j) += g->dir[j] * 0.035f * k;
            CYU(r->obj + 8u) |= 1u;
            CYF(r->obj + 0xF0u) = CYF(r->obj + 0xF4u) = CYF(r->obj + 0xF8u) = r->s;
            for (u32 c = 0; r->s > 1.6f && c < CYU(r->obj + 0x14u) && c < 4u; c++)
                ((void (*)(u32, u32, u32))0x0020CCF0u)(CYU(r->obj + 0x18u + 4u * c), 0x000801D0u, (u32)(255.0f * (2.0f - r->s) / 0.4f));
        }
        if (!left && g->snd) { ((void (*)(u32))0x001B74C0u)(g->snd); g->snd = 0; }
    }
}
/* the flesh of the burst (DA emitters 0xADBF0 / 0xB6BA0): chunks fly out, bounce and stay */
static float rs_kt_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 4; i++) {
        RsCgE *x = g_rs_kt[i / 2].e[i % 2];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    float k = rs_dt(), fl = CYF(0x00620F54u);
    if (!rs_obj_ok(e->skel, e->sid)) { e->em = 0; return -1.0f; }
    if (e->t < 1.0f)
        for (int i = 0; i < (e->has ? 25 : 70); i++) {                          /* has: a head only (Drahmin's fatality) */
            float w = e->has ? 0.5f : 1.0f;
            float a[3] = { e->c[0] + rs_klap_rnd(0.22f * w), e->c[1] + rs_klap_rnd(0.45f * w * w), e->c[2] + rs_klap_rnd(0.22f * w) };
            RsCgP *q = rs_cg_add(e, a, 0.07f * w * (1.6f + rs_klap_rnd(0.9f)));
            if (!q) break;
            q->spin = i & 15;
            q->v[0] = rs_klap_rnd(0.075f); q->v[2] = rs_klap_rnd(0.075f); q->v[1] = 0.05f + rs_klap_rnd(0.06f);
        }
    e->t += k;
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        q->age += k;
        if (q->v[0] != 0.0f || q->v[1] != 0.0f) {
            q->v[1] -= 0.004f * k;
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
            if (q->p[1] < fl + q->size * 0.4f && q->v[1] < 0.0f) {
                q->p[1] = fl + q->size * 0.4f; q->v[1] *= -0.35f; q->v[0] *= 0.55f; q->v[2] *= 0.55f;
                if (q->v[1] < 0.012f) q->v[0] = q->v[1] = q->v[2] = 0.0f;
            }
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u), cam = CYU(0x006217F4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = ((u32)q->spin + (q->age < 60.0f ? (u32)(q->age * 0.5f) : 30u)) & 15u;
        float al = 255.0f;
        if (cam) {
            float dx = CYF(cam + 0xA0u) - q->p[0], dy = CYF(cam + 0xA4u) - q->p[1], dz = CYF(cam + 0xA8u) - q->p[2];
            float l = rs_sqrtf(dx * dx + dy * dy + dz * dz);
            if (l < 1.6f) al *= l < 0.8f ? 0.0f : (l - 0.8f) / 0.8f;
        }
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)al << 24) | 0xC8C8C8u;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 3u) * 0.25f;
        ((float *)(uv + o))[1] = (float)(fr >> 2) * 0.25f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    return 1.0f;
}
/* her kiss blows up parts of the victim (DA 0xB7E50): 10 ticks of growing (or shrinking back) across each bone */
static void rs_kt_swell(u32 v, float by)
{
    static const u8 bone[12] = { 9, 17, 15, 3, 2, 1, 5, 4, 19, 18, 21, 20 };     /* the trunk grows in x and z, arms in y and z (DA also the hands, which tears the fingers apart) */
    for (int i = 0; i < 12; i++) {
        u32 b = rs_bone(v, bone[i]);
        if (b && !(CYU(b + 0x54u) & 0x400u)) { CYF(b + 0xB0u) = CYF(b + 0xB4u) = CYF(b + 0xB8u) = 1.0f; CYU(b + 0x54u) |= 0x400u; }
    }
    for (float t = 0.0f; t <= 10.0f;) {
        float k = rs_dt();
        for (int i = 0; i < 12; i++) {
            u32 b = rs_bone(v, bone[i]);
            if (!b) continue;
            for (u32 c = 0; c < 3; c++) {
                if (c == (i < 8 ? 1u : 0u)) continue;
                float s = CYF(b + 0xB0u + 4u * c) + by * k;
                CYF(b + 0xB0u + 4u * c) = s < 0.001f ? 0.001f : s;
            }
        }
        t += k;
        rs_yield(1.0f);
    }
}
static void rs_kt_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef void (*shake_t)(u32, float);
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[3];
    RsKitana *g = &g_rs_kt[p];
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 3; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[kitana] fatality anim 0x%x missing\n", a[1 + i]); return; }
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float cx = CYF(me + 0xA0u) + sx * 0.9f, cz = CYF(me + 0xA8u) + sz * 0.9f, cr = rs_sqrtf(cx * cx + cz * cz);
    if (cr > 3.0f) {
        CYF(me + 0xA0u) -= cx * (1.0f - 3.0f / cr); CYF(me + 0xA8u) -= cz * (1.0f - 3.0f / cr);
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 1.8f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 1.8f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    if (!((CYU(me + 8u) ^ CYU(v + 8u)) & 0x20000u)) CYU(v + 8u) ^= 0x20000u;     /* as DA 0x5BFB0: one of the two is mirrored, else the victim has its back to us */
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 0.9f, 3.2f, 1.5f, 0.9f, 1.15f);
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    ((blend_t)0x000FACB0u)(vc, r[2], 3u, 0.1f, 100.0f);
    CYF(vc + 0x44u) = 1.0f;
    rs_mv_log("kitana start", me, v, mc);
    /* act: 1 swell, 2 shrink, 3 blood and the scream, 4 the burst; frames of the victim's anim (DA 0x677C0) */
    static const struct { float f; u8 act, snd; } ev[] = { { 500.0f, 1, 11 }, { 600.0f, 2, 12 }, { 680.0f, 1, 11 }, { 770.0f, 2, 12 },
                                                           { 805.0f, 3, 0 }, { 890.0f, 1, 11 }, { 960.0f, 4, 13 } };
    int st = 0, n = 0;
    for (int i = 0; i < 1500 && n < (int)(sizeof ev / sizeof ev[0]); i++) {
        float f = CYF(mc + 0x38u);
        if (st == 0 && f >= 125.0f) { st = 1; rs_snd(RS_KT_SND(10u)); rs_mv_log("kitana kiss", me, v, mc); }
        else if (st == 1 && f >= CYF(mc + 0x40u) - 10.0f) {
            st = 2;
            rs_mv_play(r[1], 0u, 1.0f);
            mc = CYU(0x005FE9C4u);
            rs_fat_camera(me, v, 1.5f, 3.2f, 1.5f, 1.9f, 1.1f);
        }
        if (st >= 1 && CYF(vc + 0x38u) >= ev[n].f) {
            u32 x = ev[n].act;
            if (ev[n].snd) rs_snd(RS_KT_SND(ev[n].snd));
            rs_mv_log("kitana", me, v, vc);
            n++;
            if (x == 1u) { rs_cy_voice(vf, 3u); rs_kt_swell(v, 0.2f); }
            else if (x == 2u) rs_kt_swell(v, -0.2f);
            else if (x == 3u) { rs_cy_blood(7u, 0x10u, vf, v); rs_cy_voice(vf, 7u); }
        } else rs_yield(1.0f);
    }
    /* the burst */
    static const u8 from[2] = { 3, 9 };
    static const char *const tn[2] = { "KT_GORE1", "KT_GORE2" }, *const on[3] = { "ORGAN1", "ORGAN2", "ORGAN3" };
    float c[3];
    ((shake_t)0x00050510u)(4u, 0.02f);
    for (int i = 0; i < 2; i++) {
        rs_bone_pos(v, from[i], c);
        RsCgE *e = rs_fx_start(&g->e[i], p, i, tn[i], (void *)rs_kt_emit, me, 0.25f);
        if (e) memcpy(e->c, c, sizeof c);
    }
    rs_bone_pos(v, 9u, c);
    for (int i = 0; i < 3; i++) {
        if (!rs_ka_organ(p, i, on[i])) continue;
        RsOrgan *o = &g_rs_ka[p].org[i];
        memcpy((void *)(o->obj + 0xA0u), c, 12);
        CYU(o->obj + 8u) |= 1u;
        o->fall = 1; o->snd = RS_KT_SND(0x21u);
        o->v[0] = rs_klap_rnd(0.04f); o->v[1] = 0.07f + 0.02f * (float)i; o->v[2] = rs_klap_rnd(0.04f);
    }
    rs_kh_puddle(vf, v, 9u); rs_kh_puddle(vf, v, 2u); rs_kh_puddle(vf, v, 5u);
    ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
    rs_cy_blood(0x18u, 9u, vf, v); rs_cy_blood(0x18u, 3u, vf, v); rs_cy_blood(7u, 0x10u, vf, v); rs_cy_blood(7u, 6u, vf, v);
    rs_snd(RS_KT_SND(0x20u));
    CYF(vc + 0x44u) = 0.0f;
    CYU(v + 8u) &= ~0x300u;
    rs_yield(2.0f);                                       /* the bones are still where the blood starts */
    rs_scale(v, 0.01f);
    CYF(v + 0xA4u) = CYF(0x00620F54u) - 30.0f;            /* nothing is left of the body */
    CYU(v + 8u) |= 1u;
    rs_mv_log("kitana end", me, v, vc);
    rs_yield(240.0f);
}
/* ---- MKDA Drahmin (DA 0x137580 / 0x63F50) = native 52, tools/mkda/drahmin_moves.py ----
 *   0xC0  Ball-o-Flies: a swarm from his club, 0.16 a tick towards the opponent, 120 ticks
 *   0xC1  fatality, the Club Bash (args: his anim, the victim's, its fall) */
#define RS_DR_SND(e) (0x6A00u + (e))                     /* 0x20.. = DA's shared sounds, mkda_sounds.SHARED */
enum { DR_SWARM, DR_FLIES, DR_BURST, DR_N };
typedef struct { u32 po, poid, tick; float t, pos[3]; int fly; RsCgE *e[DR_N]; } RsDrahmin;
static RsDrahmin g_rs_dr[2];

static float rs_dr_emit(void)
{
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2 * DR_N; i++) {
        RsCgE *x = g_rs_dr[i / DR_N].e[i % DR_N];
        if (em && x && x->em == em && x->eid == CYU(em + 4u)) e = x;
    }
    if (!e) return -1.0f;
    RsDrahmin *g = &g_rs_dr[e->p];
    float k = rs_dt(), t0 = e->t;
    int on = e->kind == DR_BURST ? t0 < 30.0f : g->fly;
    e->t += k;
    if (e->kind == DR_BURST && e->has) {                                        /* they stay around the opponent */
        u32 vf = rs_fighter(1 - e->p), v = vf ? CYU(vf + 0x30u) : 0u;
        float c[3];
        if (v && rs_bone(v, 9u)) { rs_bone_pos(v, 9u, c); for (int j = 0; j < 3; j++) e->c[j] += (c[j] - e->c[j]) * 0.5f; }
    }
    if (e->kind == DR_SWARM) {
        e->n = 0;
        float s = 0.1f + 0.08f * e->t;
        if (on) rs_cg_add(e, g->pos, s > 0.75f ? 0.75f : s);
    } else {
        for (int i = 0; i < e->n; i++) {
            RsCgP *q = &e->q[i];
            q->age += k;
            for (int j = 0; j < 3; j++) q->p[j] += q->v[j] * k;
            if (e->kind == DR_BURST && e->t > 20.0f) q->alpha -= (8.0f + (float)(i & 7)) * k;
            if (q->alpha <= 20.0f || (e->kind == DR_FLIES && q->age > 8.0f)) { *q = e->q[--e->n]; i--; }
        }
        for (int i = 0; on && i < (e->kind == DR_BURST ? t0 < 5.0f ? 16 : 5 : 4); i++) {
            float at[3];
            for (int j = 0; j < 3; j++) at[j] = (e->kind == DR_BURST ? e->c[j] : g->pos[j]) + rs_klap_rnd(e->kind == DR_BURST ? 0.4f : 0.22f);
            RsCgP *q = rs_cg_add(e, at, e->kind == DR_BURST ? 0.07f : 0.05f);
            if (!q) break;
            for (int j = 0; j < 3; j++) q->v[j] = rs_klap_rnd(e->kind == DR_BURST ? 0.05f : 0.03f);
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u), tint = e->kind == DR_SWARM ? 0xFFFFFFu : 0x6A511Cu;
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = e->kind == DR_SWARM ? 0u : ((u32)(e->t / 3.0f) + (u32)i) & 3u;
        memcpy(pos + o, q->p, 12);
        *(u32 *)(col + o) = ((u32)q->alpha << 24) | tint;
        *(float *)(siz + o) = q->size;
        ((float *)(uv + o))[0] = (float)(fr & 1u) * 0.5f;
        ((float *)(uv + o))[1] = (float)(fr >> 1) * 0.5f;
    }
    CYU(em + 0x94u) = (u32)e->n;
    if (!on && e->n == 0) { e->em = 0; return -1.0f; }
    return 1.0f;
}
static RsCgE *rs_dr_fx(int p, int kind)
{
    u32 f = rs_fighter(p);
    return rs_fx_start(&g_rs_dr[p].e[kind], p, kind, kind == DR_SWARM ? "DR_SWARM" : "DR_FLY", (void *)rs_dr_emit, f ? CYU(f + 0x30u) : 0u, kind == DR_SWARM ? 1.0f : 0.5f);
}
static void rs_dr_flies(int p)
{
    typedef u32 (*start_t)(u32, u32, const char *, float, float, float *);
    static float off[3];
    RsDrahmin *g = &g_rs_dr[p];
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    u32 hand = CYU(skel + 8u) & 0x20000u ? 0x18u : 0x19u;       /* mirrored: the other arm throws */
    off[0] = off[1] = off[2] = 0.0f;
    u32 po = ((start_t)0x00176D50u)(hand, 0u, 0, 0.16f, 10.0f, off), proj = CYU(0x00471AF4u);
    if (!po || !proj) { printf("[drahmin] projectile not started\n"); return; }
    ((void (*)(u32, float, u32))0x00178460u)(0xC5u, 0.15f, 0u);
    CYF(proj + 0x30u) = 120.0f;
    CYF(proj + 0x50u) = 0.25f;
    rs_bone_pos(skel, hand, g->pos);
    u32 vf = rs_fighter(1 - p), v = vf ? CYU(vf + 0x30u) : 0u;
    float dx = v ? CYF(v + 0xA0u) - g->pos[0] : 0.0f, dz = v ? CYF(v + 0xA8u) - g->pos[2] : 0.0f, l = rs_sqrtf(dx * dx + dz * dz);
    if (l < 0.3f) { l = 1.0f; dx = rs_sinf(CYF(skel + 0xD4u)); dz = rs_cosf(CYF(skel + 0xD4u)); }
    memcpy((void *)(po + 0xA0u), g->pos, 12);
    CYF(po + 0xB0u) = dx / l * 0.16f; CYF(po + 0xB4u) = 0.0f; CYF(po + 0xB8u) = dz / l * 0.16f;
    CYU(po + 8u) |= 5u;
    g->po = po; g->poid = CYU(po + 4u); g->t = 0.0f; g->fly = 1; g->tick = CYU(0x0061C3F8u);
    rs_dr_fx(p, DR_SWARM); rs_dr_fx(p, DR_FLIES);
    if (rs_dbg_special()) printf("[drahmin] P%d flies from %d %d %d mm, %d mm away\n", p + 1, (int)(g->pos[0] * 1000), (int)(g->pos[1] * 1000), (int)(g->pos[2] * 1000), (int)(l * 1000));
}
static void rs_drahmin_tick(void)
{
    if (getenv("MKD_DBG_YAW")) {
        u32 f = rs_fighter(0), s = f ? CYU(f + 0x30u) : 0u; int y = 0, n = 0;
        for (const char *c = getenv("MKD_DBG_YAW"); *c; c++) { if (*c == '-') n = 1; else y = y * 10 + *c - '0'; }
        if (s) { CYF(s + 0xD4u) = (n ? -y : y) / 57.2958f; CYU(s + 8u) |= 8u; }
    }
    if (getenv("MKD_DBG_ATTACH") && (g_frame_no % 60u == 0u || CYU(0x00620310u))) for (int p = 0; p < 2; p++) {
        u32 f = rs_fighter(p), s = f ? CYU(f + 0x30u) : 0u, o[2] = { g_rs_hat[p].obj, 0 };
        if (!s) continue;
        o[1] = g_rs_jx[p].gun;
        for (int k = 0; k < 3; k++) {
            u32 x = k ? o[k - 1] : s, b = x ? rs_bone(x, k ? 0u : 9u) : 0u, m = b ? CYU(b + 0x40u) : 0u;
            if (!m) continue;
            printf("[att] %u P%d %s mir %u yaw %d:", g_frame_no, p + 1, k == 0 ? "bone9" : k == 1 ? "hat" : "gun", (CYU(s + 8u) >> 17) & 1u, (int)(CYF(x + 0xD4u) * 57.3f));
            u32 tm = b;
            printf(" W"); for (int r = 0; r < 4; r++) printf(" (%d %d %d)", (int)(CYF(tm + 16u * r) * 100), (int)(CYF(tm + 16u * r + 4u) * 100), (int)(CYF(tm + 16u * r + 8u) * 100)); printf(" L");
            for (int r = 0; r < 4; r++) printf(" (%d %d %d)", (int)(CYF(m + 16u * r) * 100), (int)(CYF(m + 16u * r + 4u) * 100), (int)(CYF(m + 16u * r + 8u) * 100));
            printf(" at %d %d %d ang %d %d\n", (int)(CYF(x + 0xA0u) * 100), (int)(CYF(x + 0xA4u) * 100), (int)(CYF(x + 0xA8u) * 100), (int)(CYF(x + 0xD0u) * 57.3f), (int)(CYF(x + 0xD8u) * 57.3f));
        }
    }
    u32 now = CYU(0x0061C3F8u);
    for (int p = 0; p < 2; p++) {
        RsDrahmin *g = &g_rs_dr[p];
        if (!g->fly || g->tick == now) continue;
        g->tick = now;
        g->t += rs_dt();
        if (rs_fighter(p) && rs_obj_ok(g->po, g->poid) && g->t < 130.0f) { memcpy(g->pos, (void *)(g->po + 0xA0u), 12); continue; }
        g->fly = 0;
        u32 vf = rs_fighter(1 - p), v = vf ? CYU(vf + 0x30u) : 0u;
        float dx = v ? CYF(v + 0xA0u) - g->pos[0] : 9.0f, dz = v ? CYF(v + 0xA8u) - g->pos[2] : 9.0f;
        int hit = dx * dx + dz * dz < 1.0f && g->t < 119.0f;
        if (rs_fighter(p)) { RsCgE *e = rs_dr_fx(p, DR_BURST); if (e) { memcpy(e->c, g->pos, 12); e->has = hit; } }
        if (rs_dbg_special()) printf("[drahmin] P%d flies %s after %d ticks, victim state %x\n", p + 1, hit ? "have hit" : "are gone", (int)g->t, vf ? CYU(vf + 0x214u) : 0u);
    }
}

#include "classic.inc.c"
#include "mka.inc.c"
#include "mkarena.inc.c"
#include "plugins.inc.c"
#include "modprops.inc.c"
#include "fatlist.inc.c"
#include "fatprops.inc.c"
/* the fatality (DA 0x63F50): his club knocks the head off, then the body down */
static void rs_dr_fatality(int p, u32 *a)
{
    typedef void (*blend_t)(u32, u32, u32, float, float);
    typedef void (*set_t)(u32, u32, u32);
    typedef u32 (*gush_t)(u32, u32, u32, u32, float *, float *);
    typedef void (*shake_t)(u32, float);
    static float goff[3] = { 0.0f, 0.05f, 0.0f }, gdir[3] = { 0.0f, 0.75f, 0.0f };
    u32 me = CYU(0x0046BC54u), mc = CYU(0x0046BC60u), v = CYU(0x0046BC6Cu), pl = CYU(0x0046BC68u), vc = CYU(0x0046BC78u);
    u32 vf = pl ? CYU(pl + 0x58u) : 0u, r[3], gu = 0, gid = 0, diz = rs_mv_rec(0x12Fu);
    if (!me || !mc || !v || !vf || !vc) return;
    for (int i = 0; i < 3; i++) if (!(r[i] = rs_mv_rec(a[1 + i]))) { printf("[drahmin] fatality anim 0x%x missing\n", a[1 + i]); return; }
    CYU(me + 8u) &= ~0x20000u;                            /* DA: never mirrored, the club is on his right arm */
    float yaw = CYF(me + 0xD4u), sx = rs_sinf(yaw), sz = rs_cosf(yaw);
    float cx = CYF(me + 0xA0u) + sx, cz = CYF(me + 0xA8u) + sz, cr = rs_sqrtf(cx * cx + cz * cz);
    if (cr > 3.0f) {
        CYF(me + 0xA0u) -= cx * (1.0f - 3.0f / cr); CYF(me + 0xA8u) -= cz * (1.0f - 3.0f / cr);
        CYU(me + 8u) |= 1u;
    }
    CYF(v + 0xA0u) = CYF(me + 0xA0u) + sx * 2.0f;
    CYF(v + 0xA8u) = CYF(me + 0xA8u) + sz * 2.0f;
    CYF(v + 0xD4u) = yaw + 3.1415927f;
    CYU(v + 8u) |= 9u;
    rs_fat_camera(me, v, 1.0f, 3.0f, 1.4f, 1.0f, 1.0f);
    if (diz) { ((set_t)0x000FA7C0u)(vc, diz, 0u); CYF(vc + 0x44u) = 1.0f; }
    rs_mv_play(r[0], 3u, 1.0f);
    mc = CYU(0x005FE9C4u);
    rs_mv_log("drahmin start", me, v, mc);
    static const struct { float f; u8 act, snd; } ev[] = { { 10.0f, 0, 0 }, { 170.0f, 1, 0 }, { 180.0f, 2, 10 }, { 508.0f, 3, 11 }, { 516.0f, 4, 0x20 }, { 570.0f, 5, 0 } };
    for (int i = 0, n = 0; i < 1000 && CYF(mc + 0x38u) < 700.0f; i++) {
        float f = CYF(mc + 0x38u);
        for (; n < (int)(sizeof ev / sizeof ev[0]) && f >= ev[n].f; n++) {
            u32 x = ev[n].act;
            rs_mv_log("drahmin", me, v, mc);
            if (ev[n].snd) rs_snd(RS_DR_SND(ev[n].snd));
            if (x == 1u) { ((blend_t)0x000FACB0u)(vc, r[1], 3u, 0.1f, 180.0f); CYF(vc + 0x44u) = 1.0f; }
            else if (x == 2u) {
                float c[3];
                ((shake_t)0x00050510u)(3u, 0.04f);
                rs_bone_pos(v, 0x10u, c);
                rs_cy_voice(vf, 3u);
                rs_cy_blood(0x18u, 0x10u, vf, v); rs_cy_blood(0x18u, 0x19u, vf, me);
                ((void (*)(u32, u32, u32))0x0015E360u)(pl, 9u, 1u);
                RsCgE *e = rs_fx_start(&g_rs_kt[p].e[0], p, 0, "DR_GORE1", (void *)rs_kt_emit, me, 0.25f);
                if (e) { memcpy(e->c, c, sizeof c); e->has = 1; }
                rs_fat_crush_head(v);
                gu = ((gush_t)0x0004E540u)(0x003E8AC8u, vf, v, 9u, goff, gdir); gid = gu ? CYU(gu + 4u) : 0u;
            } else if (x == 3u) {
                ((shake_t)0x00050510u)(3u, 0.04f);
                rs_cy_blood(0x18u, 0x19u, vf, me); rs_cy_blood(7u, 9u, vf, v);
                ((blend_t)0x000FACB0u)(vc, r[2], 3u, 0.1f, 0.0f);
                CYF(vc + 0x44u) = 1.0f;
                rs_fat_camera(me, v, 1.2f, 3.1f, 1.3f, 1.2f, 0.75f);
            } else if (x == 4u) { rs_kh_puddle(vf, v, 9u); rs_mv_log("drahmin victim", v, me, vc); }
        }
        rs_yield(1.0f);
    }
    rs_matcher_end(&gu, gid);
    rs_mv_log("drahmin end", me, v, mc);
    rs_yield(60.0f);
}
/* per presented frame: restore page 1 once the select screen has stopped running */
static void rs_dump_natives_tick(void);
static void rs_findref_tick(void);
static void rs_dumpmods_tick(void);
/* ---- MKDA Blaze's flames (DA emitter 0x7A520 / 0x7A620 -> native 50 op 2, from his startup scripts) ----
 * Flames along ten limb segments (two sets, in turn). DA starts them ten at a time, up to 83, which pulses; here they
 * come evenly, nearly twice as many, and half follow him when he moves. A flame rises, grows once it is
 * 0.14 m up and fades in and out again; sprite BL_FLAME (DA chunk 1 item 12) = 16 frames from fire to smoke. */
static struct { u32 skel, sid; float wait; RsCgE *e; } g_rs_bl[2];
static float rs_bl_emit(void)
{
    static const u8 seg[2][10][2] = {
        { { 24, 20 }, { 7, 4 }, { 7, 4 }, { 4, 1 }, { 10, 7 }, { 17, 21 }, { 8, 5 }, { 8, 5 }, { 5, 2 }, { 11, 8 } },
        { { 15, 20 }, { 4, 7 }, { 4, 7 }, { 1, 4 }, { 10, 7 }, { 21, 25 }, { 8, 5 }, { 8, 5 }, { 5, 2 }, { 11, 8 } } };
    u32 em = CYU(0x005FF3F4u);
    RsCgE *e = 0;
    for (int i = 0; i < 2; i++)
        if (em && g_rs_bl[i].e && g_rs_bl[i].e->em == em && g_rs_bl[i].e->eid == CYU(em + 4u)) e = g_rs_bl[i].e;
    if (!e) return -1.0f;
    if (!rs_obj_ok(e->skel, e->sid)) { e->em = 0; return -1.0f; }
    float k = rs_dt(), mv[3], root[3];
    rs_bone_pos(e->skel, 9u, root);
    for (int j = 0; j < 3; j++) {                            /* how far he moved since the last tick */
        mv[j] = e->last[j] == 0.0f ? 0.0f : 0.5f * (root[j] - e->last[j]);
        if (mv[j] > 0.3f || mv[j] < -0.3f) mv[j] = 0.0f;
        e->last[j] = root[j];
    }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        for (int j = 0; j < 3; j++) q->p[j] += mv[j];
        q->age += k;
        if (q->spin) {                                       /* fading in */
            q->alpha += 5.0f * k;
            if (q->alpha >= 250.0f) { q->alpha = 255.0f; q->spin = 0; }
        } else q->alpha -= 15.0f * k;
        if ((!q->spin && q->alpha < 25.0f) || q->age > 120.0f) { *q = e->q[--e->n]; i--; continue; }
        q->v[0] += q->v[1] * k;                              /* v[0]: height above the limb */
        if (q->v[0] > 0.14f && q->size < 0.27f) q->size += 0.0135f * k;
        q->p[1] += q->v[1] * k;
    }
    e->t += 3.3f * k;
    if (e->t > 20.0f) e->t = 20.0f;
    if ((CYU(e->skel + 8u) >> 18) & 1u) e->t = 0.0f;        /* he is hidden */
    for (; e->t >= 1.0f; e->t -= 1.0f) {
        {
            int i = e->has % 10;
            e->has = (e->has + 7) % 1000;
            if (!(e->has % 3)) e->kind ^= 1;
            float a[3], b[3], w = rs_klap_rnd(0.5f) + 0.5f, r = i == 0 || i == 4 || i == 5 || i == 9 ? 0.12f : 0.14f;
            float h = rs_klap_rnd(r * 0.5f) + r * 0.5f;
            const u8 *s = seg[e->kind & 1][i];
            if (!rs_bone(e->skel, s[0]) || !rs_bone(e->skel, s[1])) continue;
            rs_bone_pos(e->skel, s[0], a); rs_bone_pos(e->skel, s[1], b);
            float ln = 0.0f;
            for (int j = 0; j < 3; j++) ln += (b[j] - a[j]) * (b[j] - a[j]);
            if (ln < 0.0004f) continue;                       /* cut off in a fatality */
            for (int j = 0; j < 3; j++) a[j] += (b[j] - a[j]) * w;
            a[0] += rs_klap_rnd(r); a[1] += h; a[2] += rs_klap_rnd(r);
            RsCgP *q = rs_cg_add(e, a, 1.35f * (h > 0.1f ? 0.06f : h > 0.05f ? 0.09f : 0.12f));
            if (!q) break;
            q->alpha = 95.0f; q->spin = 1;
            q->v[0] = h; q->v[1] = 0.0095f + rs_klap_rnd(0.0025f);
        }
    }
    u8 *pos = rs_prt_prop(em, 0x100u), *col = rs_prt_prop(em, 0x101u), *siz = rs_prt_prop(em, 0x102u), *uv = rs_prt_prop(em, 0x104u);
    u32 stride = CYU(em + 0xF4u), cam = CYU(0x006217F4u);
    if (!pos || !col || !siz || !uv || !stride) { e->em = 0; return -1.0f; }
    for (int i = 0; i < e->n; i++) {
        RsCgP *q = &e->q[i];
        u32 o = (u32)i * stride, fr = q->age < 30.0f ? (u32)(q->age * 0.5f) : 15u;
        float al = q->alpha;
        if (cam) {                                           /* none right in front of the camera */
            float dx = CYF(cam + 0xA0u) - q->p[0], dy = CYF(cam + 0xA4u) - q->p[1], dz = CYF(cam + 0xA8u) - q->p[2];
            float l = rs_sqrtf(dx * dx + dy * dy + dz * dz);
            if (l < 1.2f) al *= l < 0.6f ? 0.0f : (l - 0.6f) / 0.6f;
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
static void rs_bl_tick(void)
{
    for (int p = 0; p < 2; p++) {
        u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
        if (!g_rs_bl[p].skel) continue;
        if (skel != g_rs_bl[p].skel || !rs_obj_ok(skel, g_rs_bl[p].sid)) { g_rs_bl[p].skel = 0; continue; }
        RsCgE *e = g_rs_bl[p].e;
        if (e && e->em && rs_obj_ok(e->em, e->eid) && e->skel == skel && e->sid == g_rs_bl[p].sid) continue;
        if (g_rs_bl[p].wait > 0.0f) { g_rs_bl[p].wait -= 1.0f; continue; }
        g_rs_bl[p].wait = 60.0f;
        rs_fx_start(&g_rs_bl[p].e, p, 0, "BL_FLAME", (void *)rs_bl_emit, skel, 0.25f);
    }
}
static void rs_bl_on(int p)
{
    u32 f = rs_fighter(p), skel = f ? CYU(f + 0x30u) : 0u;
    if (!skel) return;
    g_rs_bl[p].skel = skel; g_rs_bl[p].sid = CYU(skel + 4u); g_rs_bl[p].wait = 0.0f;
}
/* ---- Armageddon's Blaze: Melting Lava Teleport (native 52 op 0xD0, tools/mka/bossblaze.py) ----
 * He sinks through the floor, comes up two metres behind the opponent and leaps out. The floor contact is off
 * meanwhile (object +8 bits 0x300); rs_bz_tick puts it back if the move is cut short. */
static struct { u32 obj, id, seen, tick; float floor, t[2]; RsFrPiece pool[2]; } g_rs_bz[2];
static void rs_bz_pool(int p, int i, u32 o)                /* the lava he sinks into (0) and comes out of (1) */
{
    float at[3] = { CYF(o + 0xA0u), CYF(0x00620F54u) + 0.02f, CYF(o + 0xA8u) };
    rs_fr_drop(&g_rs_bz[p].pool[i]);
    g_rs_bz[p].t[i] = 0.0f;
    rs_fr_prop(&g_rs_bz[p].pool[i], p, "LAVA_POOL", at, 0.0f, 0.05f, 1.0f, 0.05f);
}
#define RS_BZ_POOL 1.0f
static void rs_bz_land(int p)
{
    u32 o = g_rs_bz[p].obj;
    g_rs_bz[p].obj = 0;
    if (!rs_obj_ok(o, g_rs_bz[p].id)) return;
    if (CYF(o + 0xA4u) < g_rs_bz[p].floor) CYF(o + 0xA4u) = g_rs_bz[p].floor;
    CYU(o + 8u) |= 0x301u;
}
static void rs_bz_tick(void)
{
    for (int p = 0; p < 2; p++)
    {
        if (g_rs_bz[p].obj && CYU(0x0061C3F8u) - g_rs_bz[p].seen > 3u) rs_bz_land(p);
        if (g_rs_bz[p].tick == CYU(0x0061C3F8u)) continue;
        g_rs_bz[p].tick = CYU(0x0061C3F8u);
        for (int i = 0; i < 2; i++) {
            RsFrPiece *r = &g_rs_bz[p].pool[i];
            float t = g_rs_bz[p].t[i] += rs_dt(), k = t < 15.0f ? t / 15.0f : t < 55.0f ? 1.0f : 1.0f - (t - 55.0f) / 25.0f;
            if (!r->obj) continue;
            if (!rs_obj_ok(r->obj, r->oid)) { r->obj = 0; continue; }
            if (k <= 0.0f) { rs_fr_drop(r); continue; }
            CYF(r->obj + 0xF0u) = CYF(r->obj + 0xF8u) = RS_BZ_POOL * k;
            CYU(r->obj + 8u) |= 1u;
        }
    }
}
static void rs_bz_step(int p)
{
    g_rs_bz[p].seen = CYU(0x0061C3F8u);
    CYU(g_rs_bz[p].obj + 8u) = (CYU(g_rs_bz[p].obj + 8u) & ~0x300u) | 1u;
    rs_yield(1.0f);
}
static void rs_bz_teleport(int p)
{
    u32 f = rs_fighter(p), me = f ? CYU(f + 0x30u) : 0u, o = rs_fighter(1 - p), v = o ? CYU(o + 0x30u) : 0u;
    if (!me || !v) return;
    g_rs_bz[p].obj = me; g_rs_bz[p].id = CYU(me + 4u);
    float y0 = g_rs_bz[p].floor = CYF(me + 0xA4u);
    rs_bz_pool(p, 0, me);
    for (float d = 0.0f; d < 3.0f; ) {
        d += (0.04f + 0.05f * d) * rs_dt();
        CYF(me + 0xA4u) = y0 - d;
        rs_bz_step(p);
    }
    for (int i = 0; i < 10; i++) rs_bz_step(p);
    float dx = CYF(v + 0xA0u) - CYF(me + 0xA0u), dz = CYF(v + 0xA8u) - CYF(me + 0xA8u), n = rs_sqrtf(dx * dx + dz * dz);
    if (n > 0.01f) {
        CYF(me + 0xA0u) = CYF(v + 0xA0u) + dx / n * 2.0f;
        CYF(me + 0xA8u) = CYF(v + 0xA8u) + dz / n * 2.0f;
        CYF(me + 0xD4u) += 3.1415927f;
    }
    rs_bz_pool(p, 1, me);
    for (float y = -3.0f, vy = 0.37f; y < 0.0f || vy > 0.0f; ) {
        y += vy * rs_dt(); vy -= 0.02f * rs_dt();
        CYF(me + 0xA4u) = y0 + y;
        rs_bz_step(p);
    }
    rs_bz_land(p);
    if (rs_dbg_special()) printf("[blaze] P%d teleport: %d mm to the other side\n", p + 1, (int)(n * 1000.0f));
}
static void rs_frame_tick(void) {
    g_ps_frame_counter++;
    rs_gore_tick();
    rs_sk_tick();
    { static int fp_init; if (!fp_init) { rs_fprop_init(); fp_init = 1; } }
    rs_fprop_tick();
    if (g_grab_on && rs_dbg_special() && g_ps_frame_counter % 10u == 0u) {
        for (int k = 0; k < 2; k++) { u32 f = rs_fighter(k), o = f ? CYU(f + 0x30u) : 0u;
            if (o) printf("[grab] t%u P%d obj %.3f %.3f %.3f yaw %.3f flags %08x\n", g_ps_frame_counter, k + 1, CYF(o + 0xA0u), CYF(o + 0xA4u), CYF(o + 0xA8u), CYF(o + 0xD4u), CYU(o + 8u)); }
    }
    if (g_grab_on && (int)(g_ps_frame_counter - g_grab_until) > 0) { rs_grab_restore(); if (rs_dbg_special()) printf("[grab] body push back on (timeout)\n"); }
    fp_tick();                          /* FATALITY PRACTICE (fatpractice.inc.c) */
    vc_tick();                          /* PLAYER VS CPU (vscpu.inc.c) */
    {   /* MKD_DBG_STATE=1 also logs game mode changes (0x61C414: 7 Konquest overworld, 8 Konquest fight, 6 Puzzle, 5 Kontent) */
        static u32 lm = 0xFFFFFFFFu;
        if (getenv("MKD_DBG_STATE") && *(volatile u32 *)0x0061C414u != lm) {
            lm = *(volatile u32 *)0x0061C414u;
            printf("[state] frame %u game mode %u\n", g_ps_frame_counter, lm);
        }
    }
    {   /* MKD_DBG_STATE=1: P1 fighter state (+0x214) and height changes */
        static int on = -1; static u32 last[2] = { 0xFFFFFFFFu, 0xFFFFFFFFu };
        if (on < 0) on = getenv("MKD_DBG_STATE") != 0;
        for (int pl = 0; on && pl < 2; pl++) {
            u32 o = *(volatile u32 *)(pl ? 0x00621088u : 0x0062101Cu);
            if (o && *(volatile u32 *)(o + 0x214) != last[pl]) {
                last[pl] = *(volatile u32 *)(o + 0x214);
                dprintf(2, "[state] frame %u P%d state 0x%x\n", g_ps_frame_counter, pl + 1, last[pl]);
            }
        }
    }
    /* "<name> wins": the round-end text (FUN_00084A90) plays player data field 27 (+0x6C) through
     * FUN_001B6F70 when it is not 0 or -1; roster `win = n` / [wins] make it mod sound 0x7100 + n
     * (mods/x/audio/da_wins/<n>_*.wav). The player data is the fighter's own (module data), set each frame. */
    for (int pl = 0; pl < 2; pl++) {
        u32 o = *(volatile u32 *)(pl ? 0x00621088u : 0x0062101Cu);
        u32 id = o ? *(volatile u32 *)(o + 0x1ACu) : 0xFFFFFFFFu;
        u32 pd = (id < RS_IDS && g_rs_win[id]) ? *(volatile u32 *)(o + 0x6C0u) : 0;
        if (pd) *(volatile u32 *)(pd + 0x6Cu) = 0x7100u + (u32)(g_rs_win[id] - 1);
    }
    {   /* MKD_DBG_VICTORY=1: each fighter's player data (+0x6C0) and its victory function (field 78) */
        static int on = -1; static u32 last[2];
        if (on < 0) on = getenv("MKD_DBG_VICTORY") != 0;
        for (int pl = 0; on && pl < 2; pl++) {
            u32 o = *(volatile u32 *)(pl ? 0x00621088u : 0x0062101Cu);
            u32 pd = o ? *(volatile u32 *)(o + 0x6C0) : 0;
            u32 v = pd ? *(volatile u32 *)(pd + 0x138) : 0;
            if ((pd ^ v) != last[pl]) {
                last[pl] = pd ^ v;
                dprintf(2, "[victory] frame %u P%d fighter id %u player data %08x word0 %x field78 %08x win call (+0x6C) %d\n", g_ps_frame_counter,
                        pl + 1, o ? *(volatile u32 *)(o + 0x1AC) : 0, pd, pd ? *(volatile u32 *)pd : 0, v,
                        pd ? *(volatile int *)(pd + 0x6C) : 0);
            }
        }
    }
    {   /* MKD_DBG_FDUMP=1: P1 fighter words +0..+0x7FF that changed since the last frame (small numbers and
         * game pointers only, from 40 frames after the fighter appears): finds state fields */
        static int on = -1; static u32 last[512]; static u32 lo, since;
        if (on < 0) on = getenv("MKD_DBG_FDUMP") != 0;
        u32 o = on ? *(volatile u32 *)0x0062101Cu : 0;
        if (o) {
            if (o != lo) { memcpy(last, (void *)o, sizeof last); lo = o; since = 0; }
            for (u32 i = 0; i < 512u; i++) {
                u32 v = *(volatile u32 *)(o + 4u * i), w = last[i];
                int small = (v < 0x10000u || (v >= 0x00400000u && v < 0x08000000u)) && (w < 0x10000u || (w >= 0x00400000u && w < 0x08000000u));
                if (v != w && small && since > 40u) dprintf(2, "[fdump] frame %u +0x%x %08x -> %08x\n", g_ps_frame_counter, 4u * i, w, v);
                last[i] = v;
            }
            since++;
        }
    }
    mp_frame();                                                         /* modprops.inc.c */
    if (g_ps_tap_n && ++g_ps_tap_t >= 12u) g_ps_tap_n = 0;
    rs_dump_natives_tick();
    rs_findref_tick();
    rs_dumpmods_tick();
    rs_bz_tick();
    mk_tick();
    mk_lasso_tick();
    rs_hook_tick();
    rs_cyrax_tick();
    rs_kano_tick();
    rs_hat_tick();
    ar_tick();
    rs_skull_tick();
    rs_cage_tick();
    rs_sonya_tick();
    rs_jax_tick();
    rs_nitara_tick();
    rs_shang_tick();
    rs_frost_tick();
    rs_kitana_tick();
    rs_drahmin_tick();
    rs_bl_tick();
    cl_tick();
    cl_light_tick();
    if (g_ps_frame_counter - g_ps_last_frame > 10u)
        g_ps_narr[0] = g_ps_narr[1] = 0;                     /* widgets gone: their arrays are freed */
    if (g_ps_cur && g_ps_frame_counter - g_ps_last_frame > 10u) {
        memcpy((void *)PS_GRID, g_ps_page[0], sizeof(g_ps_page[0]));
        g_ps_cur = 0;
        printf("[roster] select screen closed: grid page 1 restored\n");
    }
}

void rs_pselect_stub(void) ASM_NAME(rs_pselect_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_pselect_stub:\n"
    "pushad\n"
    "call rs_pselect_frame\n"
    "popad\n"
    "mov DWORD PTR ds:0x5ff3d0, 0x3f800000\n"   /* the 10 bytes the jmp replaced */
    XJMP("0x00179d53")
    ".att_syntax prefix\n"
);

static int g_ps_hooked;              /* the select-screen page hooks are in */
static void apply_select_page2(void) {
    u32 n = ps_make_list();
    if (n == 0) return;             /* no imported fighters, NPCs not unlocked: no extra pages */
    const char *pps = getenv("MKD_PS_PAGE_SIZE");
    if (pps && *pps) {
        u32 v = 0;
        for (const char *c = pps; *c >= '0' && *c <= '9'; c++) v = v * 10u + (u32)(*c - '0');
        if (v >= 1u && v <= PS_SQUARES) g_ps_per_page = v;
    }
    g_ps_npages = 1u + (n + g_ps_per_page - 1u) / g_ps_per_page;
    if (g_ps_npages > PS_MAX_PAGES) g_ps_npages = PS_MAX_PAGES;
    /* listed fighters are selectable: default fighter / alt-costume unlock masks */
    for (u32 i = 0; i < n; i++) {
        u32 id = g_ps_list[i];
        if (id >= 64u) continue;
        *(volatile u32 *)(id < 32 ? 0x003F8FF0u : 0x003F8FF4u) |= 1u << (id & 31u);
        *(volatile u32 *)(id < 32 ? 0x00471B28u : 0x00471B2Cu) |= 1u << (id & 31u);
    }
    u8 *at = (u8 *)0x00179D49u;
    if (at[0] != 0xC7 || at[1] != 0x05) { printf("[roster] select hook site changed, page 2 off\n"); return; }
    patch_jmp(0x00179D49u, (void *)rs_pselect_stub);
    at[5] = at[6] = at[7] = at[8] = at[9] = 0x90;
    g_ps_hooked = 1;
    if (*(u8 *)0x0017B3D9u == 0x68 && *(u32 *)0x0017B3DAu == 0x003900F8u) patch_jmp(0x0017B3D9u, (void *)rs_altart_stub);
    else printf("[roster] alternate select art hook site changed\n");
    static const u8 prolog[6] = { 0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x10 };
    if (!memcmp((void *)0x0017BAA0u, prolog, 6) && !memcmp((void *)0x0017BCF0u, prolog, 6)) {
        patch_jmp(0x0017BAA0u, (void *)rs_heads_stub);
        patch_jmp(0x0017D9C0u, (void *)rs_reload_stub);
        static const u8 refresh[11] = { 0x55, 0x8B, 0xEC, 0x51, 0xC7, 0x45, 0xFC, 0, 0, 0, 0 };
        if (!memcmp((void *)0x0015AF90u, refresh, 11)) patch_jmp(0x0015AF90u, (void *)rs_refresh_stub);
        else printf("[roster] screen refresh hook site changed\n");
        patch_jmp(0x0017BCF0u, (void *)rs_bodies_stub);
        if (*(u32 *)0x0017B97Au == 0x52FC558Bu) patch_jmp(0x0017B97Au, (void *)rs_ps_name_stub);   /* picked player's name */
        ((u8 *)0x0017BAA0u)[5] = 0x90;
        ((u8 *)0x0017BCF0u)[5] = 0x90;
    } else {
        printf("[roster] portrait builder changed, page 2 portraits refresh off\n");
    }
    printf("[roster] character select: %u extra fighter(s) on %u extra page(s); right stick (R3) or Tab\n",
           n, g_ps_npages - 1u);
}

/* ---------------------------------------------------------------- debug: MKD_DUMP_NATIVES=<frame>
 * Prints the script-name hash table at 0x0046DC08 (FUN_00087410: +4 bucket array, +8 bucket count,
 * entries {name, value, ?, next}) once at the given presented frame. */
static void rs_dump_natives_tick(void) {
    static int at = -2;
    if (at == -2) {
        const char *e = getenv("MKD_DUMP_NATIVES");
        at = -1;
        if (e) { at = 0; for (; *e >= '0' && *e <= '9'; e++) at = at * 10 + (*e - '0'); }
    }
    if (at < 0 || (int)g_ps_frame_counter != at) return;
    const u32 *ht = (const u32 *)0x0046DC08u;
    const u32 *buckets = (const u32 *)ht[1];
    u32 nb = ht[2], n = 0;
    printf("[natives] table %08X buckets %08X count %u\n", (u32)ht, (u32)buckets, nb);
    for (u32 b = 0; buckets && b < nb && b < 100000u; b++) {
        for (const u32 *en = (const u32 *)buckets[b]; en; en = (const u32 *)en[3]) {
            printf("[natives] %s = %08X %08X\n", (const char *)en[0], en[1], en[2]);
            if (++n > 20000u) return;
        }
    }
    printf("[natives] %u entries\n", n);
}

/* ---------------------------------------------------------------- debug: MKD_TRACE_SCRIPT=1
 * Logs script control transfers: the interpreter FUN_0012be10 stores the argc-word pointer in
 * DAT_005FF46C at 0x0012BEF2 (ECX = it). Each time an instruction is not the one right after the
 * previous instruction of the same task, print task, target and module+word offset (matches
 * tools/mkda/mko.py). Module slots: 20 x 0xA8 at 0x0046CEF8 (name at +0, code begin +0x88/+0x8C
 * relative to the slot). Each (task, target) pair is logged at most 3 times. */
#define TR_MAX 4096
static u32 g_tr_task[64], g_tr_next[64], g_tr_last[64], g_tr_n;

static const char *rs_mod_of(u32 code, u32 *woff) {
    for (u32 m = 0; m < 20; m++) {
        u32 sb = 0x0046CEF8u + m * 0xA8u;
        u32 cb = *(u32 *)(sb + 0x88u), ce = *(u32 *)(sb + 0x8Cu);
        if (cb && code >= cb && code < ce) { *woff = (code - cb) / 4u; return (const char *)sb; }
    }
    *woff = code;
    return "?";
}
static u32 g_tr_seen_t[TR_MAX], g_tr_seen_a[TR_MAX];
static u8  g_tr_seen_c[TR_MAX];
static u32 g_tr_count;

extern int fflush(void *);
__attribute__((used)) static void rs_trace(u32 argp) ASM_NAME(rs_trace);
__attribute__((used)) static void rs_trace(u32 argp) {
    u32 task = *(volatile u32 *)0x005FF630u;
    u32 code = argp - 4u;
    u32 argc = *(u32 *)argp & 0xFFFFu;
    static const char *step_mod = (const char *)1;
    if (step_mod == (const char *)1) step_mod = getenv("MKD_TRACE_MOD");
    if (step_mod) {          /* MKD_TRACE_MOD=<module.mko>: every instruction in that module, flushed */
        u32 woff;
        const char *mod = rs_mod_of(code, &woff);
        if (mod[0] != '?' && rs_streq_ci(mod, step_mod)) {
            printf("[step] frame %u task %08X %s+%u fn %08X argc %u a0 %08X a1 %08X a2 %08X\n", g_ps_frame_counter,
                   task, mod, woff, *(u32 *)code, argc, argc > 0 ? ((u32 *)argp)[1] : 0,
                   argc > 1 ? ((u32 *)argp)[2] : 0, argc > 2 ? ((u32 *)argp)[3] : 0);
            fflush(0);
        }
    }
    u32 slot = 0;
    while (slot < g_tr_n && g_tr_task[slot] != task) slot++;
    if (slot == g_tr_n && g_tr_n < 64) { g_tr_task[g_tr_n] = task; g_tr_next[g_tr_n] = 0; g_tr_n++; }
    if (slot < 64 && g_tr_next[slot] != code) {
        u32 k = 0;
        while (k < g_tr_count && !(g_tr_seen_t[k] == task && g_tr_seen_a[k] == code)) k++;
        if (k == g_tr_count && g_tr_count < TR_MAX) { g_tr_seen_t[k] = task; g_tr_seen_a[k] = code; g_tr_seen_c[k] = 0; g_tr_count++; }
        if (k < TR_MAX && g_tr_seen_c[k] < 3) {
            g_tr_seen_c[k]++;
            u32 woff, soff;
            const char *mod = rs_mod_of(code, &woff);
            const char *smod = slot < 64 && g_tr_last[slot] ? rs_mod_of(g_tr_last[slot], &soff) : "-";
            if (smod[0] == '-') soff = 0;
            printf("[script] frame %u task %08X %s+%u -> %s+%u\n", g_ps_frame_counter, task, smod, soff, mod, woff);
        }
    }
    if (slot < 64) { g_tr_next[slot] = argp + 4u + argc * 4u; g_tr_last[slot] = code; }
}

void rs_trace_stub(void) ASM_NAME(rs_trace_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_trace_stub:\n"
    "pushad\n"
    "push ecx\n"
    "call rs_trace\n"
    "add esp, 4\n"
    "popad\n"
    "mov DWORD PTR ds:0x5ff46c, ecx\n"     /* the 6 bytes the jmp replaced */
    XJMP("0x0012bef8")
    ".att_syntax prefix\n"
);

static void apply_script_trace(void) {
    if (!getenv("MKD_TRACE_SCRIPT") && !getenv("MKD_TRACE_MOD")) return;
    u8 *at = (u8 *)0x0012BEF2u;
    if (at[0] != 0x89 || at[1] != 0x0D) { printf("[script] trace hook site changed\n"); return; }
    patch_jmp(0x0012BEF2u, (void *)rs_trace_stub);
    at[5] = 0x90;
    u8 *st = (u8 *)0x0012BD20u;
    if (st[0] == 0x55 && st[1] == 0x8B && st[2] == 0xEC && st[3] == 0x51 && st[4] == 0x83) {
        void rs_start_stub(void) ASM_NAME(rs_start_stub);
        patch_jmp(0x0012BD20u, (void *)rs_start_stub);
    }
    printf("[script] tracing script control transfers\n");
}

/* ---------------------------------------------------------------- debug: MKD_FIND_REF=<module>:<word>@<frame>
 * At the given presented frame, finds every u32 in the game arena and the XBE image equal to the
 * address of <module> code word <word> (e.g. baraka.mko:1506@3600) and prints 8 words around it. */
static void rs_findref_tick(void) {
    static int state = 0;          /* 0 = not parsed, 1 = armed, 2 = done/off */
    static char mod[48]; static u32 word, at;
    if (state == 0) {
        const char *e = getenv("MKD_FIND_REF");
        state = 2;
        if (!e) return;
        u32 k = 0;
        while (*e && *e != ':' && k < 47) mod[k++] = *e++;
        mod[k] = 0;
        if (*e != ':') return;
        e++;
        word = 0; while (*e >= '0' && *e <= '9') word = word * 10 + (u32)(*e++ - '0');
        if (*e != '@') return;
        e++;
        at = 0; while (*e >= '0' && *e <= '9') at = at * 10 + (u32)(*e++ - '0');
        state = 1;
    }
    if (state != 1 || g_ps_frame_counter != at) return;
    state = 2;
    u32 target = 0;
    for (u32 m = 0; m < 20; m++) {
        u32 sb = 0x0046CEF8u + m * 0xA8u;
        if (rs_streq_ci((const char *)sb, mod) && *(u32 *)(sb + 0x88u)) { target = *(u32 *)(sb + 0x88u) + 4u * word; break; }
    }
    if (!target) { printf("[findref] module %s not loaded\n", mod); return; }
    printf("[findref] %s:%u = %08X\n", mod, word, target);
    u32 hits = 0;
    const u32 ranges[2][2] = { { 0x00010000u, 0x00656000u }, { 0x01000000u, g_ga_top } };
    for (u32 r = 0; r < 2; r++) {
        for (u32 a = ranges[r][0]; a + 4 <= ranges[r][1] && hits < 40; a += 4) {
            if (*(volatile u32 *)a != target) continue;
            hits++;
            printf("[findref] @%08X:", a);
            for (int i = -4; i < 4; i++) printf(" %08X", *(volatile u32 *)(a + 4 * i));
            printf("\n");
        }
    }
    printf("[findref] %u hit(s)\n", hits);
}

/* MKD_TRACE_SCRIPT also logs every FUN_0012bd20(module, func#) call ("start script function"):
 * caller return address, module name and function number (1-based, tools/mkda/mko.py order). */
__attribute__((used)) static void rs_trace_start(u32 ret, u32 module, u32 fidx) ASM_NAME(rs_trace_start);
__attribute__((used)) static void rs_trace_start(u32 ret, u32 module, u32 fidx) {
    static u32 seen_ret[256], seen_f[256], n;
    for (u32 i = 0; i < n; i++) if (seen_ret[i] == ret && seen_f[i] == fidx) return;
    if (n < 256) { seen_ret[n] = ret; seen_f[n] = fidx; n++; }
    printf("[script] frame %u start %s func#%u from %08X\n", g_ps_frame_counter,
           module ? (const char *)module : "?", fidx, ret);
}

void rs_start_stub(void);
__asm__(
    ".intel_syntax noprefix\n"
    "rs_start_stub:\n"
    "pushad\n"
    "push DWORD PTR [esp+40]\n"     /* func# (arg 2) */
    "push DWORD PTR [esp+40]\n"     /* module (arg 1) */
    "push DWORD PTR [esp+40]\n"     /* return address */
    "call rs_trace_start\n"
    "add esp, 12\n"
    "popad\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "push ecx\n"
    "cmp DWORD PTR ds:0x5ff630, 0\n"
    XJMP("0x0012bd2b")
    ".att_syntax prefix\n"
);

/* ---------------------------------------------------------------- debug: MKD_DUMP_MODS=<frame>
 * Lists the 20 script module slots (0x0046CEF8, 0xA8 each) with their function names, and the
 * global module pointer DAT_00471A9C used by special moves of kind 0x4000000. */
static void rs_dumpmods_tick(void) {
    static int at = -2;
    if (at == -2) {
        const char *e = getenv("MKD_DUMP_MODS");
        at = -1;
        if (e) { at = 0; for (; *e >= '0' && *e <= '9'; e++) at = at * 10 + (*e - '0'); }
    }
    if (at < 0 || (int)g_ps_frame_counter != at) return;
    printf("[mods] global module DAT_00471A9C = %08X (%s)\n", *(u32 *)0x00471A9Cu,
           *(u32 *)0x00471A9Cu ? (const char *)*(u32 *)0x00471A9Cu : "-");
    for (u32 m = 0; m < 20; m++) {
        u32 sb = 0x0046CEF8u + m * 0xA8u;
        if (!*(u32 *)(sb + 0x88u)) continue;
        u32 nf = *(u32 *)(sb + 0x44u), ft = *(u32 *)(sb + 0x74u), nb = *(u32 *)(sb + 0x78u);
        printf("[mods] slot %u %08X %s: %u functions:", m, sb, (const char *)sb, nf);
        for (u32 i = 0; i < nf && i < 400; i++) printf(" %u=%s", i + 1, (const char *)(nb + *(u32 *)(ft + 12u * i) - 1u));
        printf("\n");
    }
}

/* GAME OPTIONS > CHEATS > UNLOCK NPCS changed (cheatmenu.inc.c): rebuild the extra select pages now */
static void rs_set_npcs(int on)
{
    rs_npc_on();
    if (g_rs_npcs == on) return;
    g_rs_npcs = on;
    if (on) rs_young_shujinko();
    u32 n = ps_make_list();
    if (n && g_rs_table == RS_TABLE && g_rs_moved_tab) {      /* vanilla start: the moved master table goes in now */
        g_rs_table = g_rs_moved_tab; g_rs_count = g_rs_moved_cnt;
        rs_table_commit();
    }
    if (g_ps_hooked) {
        g_ps_npages = 1u + (n + g_ps_per_page - 1u) / g_ps_per_page;
        if (g_ps_npages > PS_MAX_PAGES) g_ps_npages = PS_MAX_PAGES;
        for (u32 i = 0; i < n; i++) {
            u32 id = g_ps_list[i];
            if (id >= 64u) continue;
            *(volatile u32 *)(id < 32 ? 0x003F8FF0u : 0x003F8FF4u) |= 1u << (id & 31u);
            *(volatile u32 *)(id < 32 ? 0x00471B28u : 0x00471B2Cu) |= 1u << (id & 31u);
        }
    } else apply_select_page2();
    g_ps_built = 0;
    if (on && *(u32 *)0x001726E0u == 0x83EC8B55u) ((void (*)(void))0x001726E0u)();   /* session unlock masks */
    printf("[roster] Unlock NPCs %s: %u fighter(s) on extra select pages\n", on ? "on" : "off", n);
}
