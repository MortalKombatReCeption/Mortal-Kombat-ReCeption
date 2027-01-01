/* Main menu: the KREATE-A-FIGHTER row under KONQUEST (included by recomp_host.c).
 *
 * Deception's menus are data: screen_engine.ssf section scr_main_menu.sec holds a SCREEN item (a tree of objects, texts,
 * pictures, events and timelines; reader: tools/menu/sset.py) and a STRINGS item (a text file). Nothing on the disc is
 * changed: when the game asks for these two items (0x14C760 / 0x14C799) it gets a bigger copy in which the KONQUEST row
 * was cloned. Whatever doesn't look as expected -> the game gets its own data and the menu is the stock one.
 *
 * The row is locked (dark, A does nothing) until a mod brings the Kreate-a-Fighter library, i.e. the file
 * files/kreate/library.ini (written by the importer from the user's own Armageddon disc). MKD_KREATE=0|1 overrides. */
#define KR_TAG_OBJ  0x4F424A20u
#define KR_TAG_GROP 0x47524F50u
#define KR_TAG_TEXT 0x54455854u
#define KR_STEP 29.0f                 /* distance between two rows */
#define KR_MAX 512
#define KB_MODE 0x1Au                 /* the menu's number for the builder screen (unused by the game) */

static u8 *g_kr_buf, *g_kr_str;      /* one copy each, reused: the menu is only loaded once at a time */
static u32 g_kr_cap = 0, g_kr_strcap = 0;
static u8 *g_kr_b;                   /* the screen block (offsets are relative to it) */
static u32 g_kr_top, g_kr_end;       /* append position / end of the buffer, relative to g_kr_b */
static int g_kr_fail;

static int kr_unlocked(void)
{
    static int v = -1;
    if (v < 0) {
        const char *e = getenv("MKD_KREATE");
        v = 0;
        if (e && *e) v = *e != '0';
        else {
            init_mod_dirs();
            for (int i = 0; i < g_n_mod_dirs && !v; i++) {
                char p[512];
                if (g_mod_dir_len[i] + 24u >= sizeof(p)) continue;
                memcpy(p, g_mod_dirs[i], g_mod_dir_len[i]);
                str_copy_lim(p + g_mod_dir_len[i], sizeof(p) - g_mod_dir_len[i], "/kreate/parts.txt");   /* a library from before the builder has only library.ini */
                if (access(p, 0) == 0) v = 1;
            }
        }
        printf("[kreate] Kreate-A-Fighter is %s\n", v ? "available" : "locked (Armageddon's parts are not imported)");
    }
    return v;
}

static u32 *kr_w(u32 o)
{
    static u32 dummy[64];
    if ((o & 3u) || o + 4u > g_kr_top) { g_kr_fail = 1; dummy[0] = 0; return dummy; }
    return (u32 *)(g_kr_b + o);
}
#define KW(o) (*kr_w(o))

static u32 kr_alloc(u32 n)
{
    u32 o = (g_kr_top + 3u) & ~3u;
    if (o + n > g_kr_end) { g_kr_fail = 1; return 0; }
    memset(g_kr_b + o, 0, n);
    g_kr_top = o + n;
    return o;
}

/* a copy of the {count, offsets...} list the field at `at` points to, with one more entry; returns the new list */
static u32 kr_list_add(u32 at, u32 pos, u32 val)
{
    u32 l = KW(at), n = l ? KW(l) : 0, k = kr_alloc(8u + 4u * n);
    if (!k || n > KR_MAX || pos > n) { g_kr_fail = 1; return 0; }
    KW(k) = n + 1;
    for (u32 i = 0, j = 0; i <= n; i++) KW(k + 4 + 4 * i) = i == pos ? val : KW(l + 4 + 4 * j++);
    KW(at) = k;
    return k;
}

static const char *kr_name(u32 idx)
{
    u32 st = KW(0x14);
    if (idx >= KW(st)) return "";
    u32 o = KW(st + 4 + 4 * idx);
    return o && o < g_kr_top ? (const char *)g_kr_b + o : "";
}

/* first TEXT node with this name below node `o`; the way to it goes into path[] */
static int kr_find(u32 o, const char *name, u32 *path, int depth)
{
    if (depth >= 24 || g_kr_fail) return 0;
    path[depth] = o;
    u32 t = KW(o);
    if (t == KR_TAG_TEXT) return !strcmp(kr_name(KW(o + 0x10)), name) ? depth + 1 : 0;
    if (t != KR_TAG_OBJ && t != KR_TAG_GROP) return 0;
    u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        int r = kr_find(KW(l + 4 + 4 * i), name, path, depth + 1);
        if (r) return r;
    }
    return 0;
}

static u32 g_kr_lo, g_kr_hi, g_kr_d;   /* the cloned range and how far it moved */
static void kr_mv(u32 at) { u32 v = KW(at); if (v >= g_kr_lo && v < g_kr_hi) KW(at) = v + g_kr_d; }

static void kr_move_props(u32 at)      /* property list: offsets of its entries, type 5 / 6 values are offsets */
{
    kr_mv(at);
    u32 p = KW(at), n = p ? KW(p) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        kr_mv(p + 4 + 4 * i);
        u32 q = KW(p + 4 + 4 * i), ty = KW(q);
        if (ty == 5 || ty == 6) kr_mv(q + 4);
    }
}

static void kr_move_node(u32 o, u32 oldname, u32 newname, u32 colour)
{
    if (g_kr_fail) return;
    u32 t = KW(o);
    if (t == KR_TAG_TEXT) {
        if (KW(o + 0x10) == oldname) KW(o + 0x10) = newname;
        if (colour) KW(o + 0x2C) = colour;
        return;
    }
    if (t != KR_TAG_OBJ && t != KR_TAG_GROP) return;
    kr_mv(o + 0x10); kr_mv(o + 0x14); kr_mv(o + 0x18); kr_mv(o + 0x1C);
    if (KW(o + 0x1C)) kr_move_props(KW(o + 0x1C) + 4);
    u32 e = KW(o + 0x10), n = e ? KW(e) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        kr_mv(e + 4 + 4 * i);
        u32 k = KW(e + 4 + 4 * i), m = KW(k + 4);
        for (u32 j = 0; j < m && j < KR_MAX; j++) kr_move_props(k + 24 + 16 * j);
    }
    u32 l = KW(o + 0x18);
    n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        kr_mv(l + 4 + 4 * i);
        kr_move_node(KW(l + 4 + 4 * i), oldname, newname, colour);
    }
}

/* change a value in the events of a row: properties of type `ty` with value `from` become `to`; `ev` 0 = every event */
static void kr_set_prop(u32 row, u32 ev, u32 act, u32 ty, u32 from, u32 to)
{
    u32 e = KW(row + 0x10), n = e ? KW(e) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        u32 k = KW(e + 4 + 4 * i), m = KW(k + 4);
        if (ev && KW(k) != ev) continue;
        for (u32 j = 0; j < m && j < KR_MAX; j++) {
            if (act && KW(k + 16 + 16 * j) != act) continue;
            u32 p = KW(k + 24 + 16 * j), c = p ? KW(p) : 0;
            for (u32 x = 0; x < c && x < KR_MAX; x++) {
                u32 q = KW(p + 4 + 4 * x);
                if (KW(q) == ty && KW(q + 4) == from) KW(q + 4) = to;
            }
        }
    }
}

static void kr_add_y(u32 at) { float *f = (float *)(void *)kr_w(at); *f += KR_STEP; }

/* move the position keys (type 9: x y z) of a slide-in track down by one row */
static void kr_track_down(u32 t)
{
    u32 l = KW(t + 12), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        u32 c = KW(l + 4 + 4 * i), kl = KW(c + 0x18), m = kl ? KW(kl) : 0;
        for (u32 j = 0; j < m && j < KR_MAX; j++) {
            u32 k = KW(kl + 4 + 4 * j);
            if (KW(k + 0x1C) == 9) kr_add_y(k + 0x24);
        }
    }
}

static u32 kr_track_clone(u32 t, u32 size, u32 no)
{
    u32 k = kr_alloc(size);
    if (!k) return 0;
    memcpy(g_kr_b + k, g_kr_b + t, size);
    g_kr_lo = t; g_kr_hi = t + size; g_kr_d = k - t;
    KW(k) = no;
    kr_mv(k + 12);
    u32 l = KW(k + 12), n = KW(l);
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        kr_mv(l + 4 + 4 * i);
        u32 c = KW(l + 4 + 4 * i);
        kr_mv(c + 0x18);
        u32 kl = KW(c + 0x18), m = KW(kl);
        for (u32 j = 0; j < m && j < KR_MAX; j++) kr_mv(kl + 4 + 4 * j);
    }
    return k;
}

static u32 kr_add_name(const char *s)
{
    u32 n = str_len_u(s) + 1, o = kr_alloc(n), i = KW(KW(0x14));
    if (!o) return 0;
    memcpy(g_kr_b + o, s, n);
    kr_list_add(0x14, i, o);
    return i;
}

static int kr_patch_screen(void)
{
    u32 path[24];
    g_kr_fail = 0;
    int d = kr_find(KW(0x0C), "konquest", path, 0);
    if (d < 7) return 1;                                        /* ... list GROP, row OBJ, GROP, OBJ, GROP, TEXT */
    u32 text = path[d - 1], row = path[d - 5], list = path[d - 6], old = KW(text + 0x10);
    u32 l = KW(list + 0x18), n = KW(l), at = 0;
    while (at < n && KW(l + 4 + 4 * at) != row) at++;
    if (n != 9 || at != 3 || KW(row) != KR_TAG_OBJ) return 2;
    u32 rows[16];
    for (u32 i = 0; i < n; i++) rows[i] = KW(l + 4 + 4 * i);
    u32 next = rows[at + 1], size = next - row;
    if (next <= row || size > 0x2000) return 3;

    int open = kr_unlocked();
    u32 name = kr_add_name("kreate"), info = kr_add_name("kreate_text");
    u32 neu = kr_alloc(size);
    if (g_kr_fail || !neu) return 4;
    memcpy(g_kr_b + neu, g_kr_b + row, size);
    g_kr_lo = row; g_kr_hi = next; g_kr_d = neu - row;
    kr_move_node(neu, old, name, open ? 0u : 0xFF787878u);

    /* up / down between the three rows */
    kr_set_prop(neu, 0x3EE, 0, 5, rows[at - 1], row);
    kr_set_prop(row, 0x3EF, 0, 5, next, neu);
    kr_set_prop(next, 0x3EE, 0, 5, row, neu);
    /* description, and the number the menu remembers for "the last row" (4 = Konquest) */
    for (u32 i = 0; i < KW(KW(0x14)); i++)
        if (!strcmp(kr_name(i), "button4_text")) kr_set_prop(neu, 0x3EC, 0x2AFA, 4, i, info);
    kr_set_prop(neu, 0x3EC, 0x2AF8, 1, 4, 10);
    /* A: the menu's "mode" action with a number of our own (shim_kb_mode); locked: no event, no sound */
    if (open) kr_set_prop(neu, 0x3F2, 0x1389, 1, 2, KB_MODE);
    if (open) {                                                  /* Konquest goes on when "profile" == 7, else PROFILE REQUIRED */
        kr_set_prop(neu, 0x3F2, 0x2AF9, 1, 0, 1);                /* this row: when it is not 0x7FFF = always */
        kr_set_prop(neu, 0x3F2, 0x2AF9, 1, 7, 0x7FFF);
    }
    u32 e = KW(neu + 0x10), ne = KW(e), w = 0;
    for (u32 i = 0; i < ne; i++) {
        u32 k = KW(e + 4 + 4 * i);
        if (open || KW(k) != 0x3F2) KW(e + 4 + 4 * w++) = k;
    }
    KW(e) = w;

    /* timelines: the slide-in holds every row, one more per row lights it up */
    u32 tl = KW(0x10), nt = KW(tl), hi = 0;
    if (nt > KR_MAX) return 5;
    u32 nl = kr_alloc(4 + 24 * (nt + 1));
    if (!nl) return 6;
    memcpy(g_kr_b + nl, g_kr_b + tl, 4 + 24 * nt);
    KW(nl) = nt + 1;
    KW(0x10) = nl;
    for (u32 i = 0; i < nt; i++) {
        u32 t = nl + 4 + 24 * i, o = KW(t + 16), m = o ? KW(o) : 0, first = m ? KW(o + 4) : 0;
        if (first > row && first < next && !hi) {              /* Konquest's light: the same on the new row's parts */
            u32 c = kr_alloc(4 + 4 * m), x = nl + 4 + 24 * nt;
            if (!c || m > 32) return 7;
            KW(c) = m;
            for (u32 j = 0; j < m; j++) KW(c + 4 + 4 * j) = KW(o + 4 + 4 * j) + (neu - row);
            memcpy(g_kr_b + x, g_kr_b + t, 24);
            KW(x + 16) = c;
            kr_set_prop(neu, 0, 0x3FD, 1, i, nt);
            kr_set_prop(neu, 0, 0x3FC, 1, i, nt);
            hi = 1;
        } else {
            u32 j = 0;
            while (j < m && j < KR_MAX && KW(o + 4 + 4 * j) != row) j++;
            if (j >= m) continue;
            u32 dt = KW(t + 20), q = KW(dt + 0x14), nq = q ? KW(q) : 0;
            if (nq != m || m != n) return 8;
            u32 tr[16];
            for (u32 x = 0; x < nq; x++) tr[x] = KW(q + 4 + 4 * x);
            u32 k = kr_track_clone(tr[at + 1], tr[at + 2] - tr[at + 1], nq);
            for (u32 x = at + 1; x < nq; x++) kr_track_down(tr[x]);
            kr_list_add(t + 16, m, neu);
            kr_list_add(dt + 0x14, nq, k);
        }
    }
    if (!hi) return 9;

    /* places: the new row takes the next one's, everything below moves down */
    memcpy(g_kr_b + KW(neu + 0x14), g_kr_b + KW(next + 0x14), 80);
    for (u32 i = at + 1; i < n; i++) kr_add_y(KW(rows[i] + 0x14) + 0x1C);
    kr_list_add(list + 0x18, at + 1, neu);
    return g_kr_fail ? 10 : 0;
}

/* ---- FATALITY PRACTICE: a 4th row in the KOMBAT submenu (ARCADE / VERSUS / PRACTICE).
 * The submenus are one second list whose rows get their texts and visibility from the event that opens each
 * submenu (the KOMBAT one sets arcade_submenu_* and hides row 4; OPTIONS shows row 4 = CONTROLLER). Row 4 gets
 * the KOMBAT texts, is shown, and its A / focus events become copies of row 3's (PRACTICE) with this row's
 * numbers and the mode FP_MODE (fatpractice.inc.c). Everything is found by structure; any surprise = no row. */
#define FP_MODE 0x1Bu
static int kr_str_idx(const char *s)
{
    u32 st = KW(0x14), n = KW(st);
    for (u32 i = 0; i < n && i < 4096u; i++) if (!strcmp(kr_name(i), s)) return (int)i;
    return -1;
}
static u32 kr_ev_n(u32 node) { u32 e = KW(node + 0x10); return e ? KW(e) : 0; }
static u32 kr_ev(u32 node, u32 i) { return KW(KW(node + 0x10) + 4 + 4 * i); }
static u32 kr_act_prop(u32 k, u32 j, u32 x, u32 *ty)   /* value of prop x of action j of event k */
{
    u32 p = KW(k + 24 + 16 * j), c = p ? KW(p) : 0;
    if (x >= c) { *ty = 0xFFFFFFFFu; return 0; }
    u32 q = KW(p + 4 + 4 * x);
    *ty = KW(q);
    return KW(q + 4);
}
static int kr_has_act(u32 k, u32 act) { for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) if (KW(k + 16 + 16 * j) == act) return 1; return 0; }
/* node of the tree under `o` that holds `target`, with its ancestors in path[]; returns depth or 0 */
static int kr_path_to(u32 o, u32 target, u32 *path, int depth)
{
    if (depth >= 24 || g_kr_fail) return 0;
    path[depth] = o;
    if (o == target) return depth + 1;
    u32 t = KW(o);
    if (t != KR_TAG_OBJ && t != KR_TAG_GROP) return 0;
    u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) { int r = kr_path_to(KW(l + 4 + 4 * i), target, path, depth + 1); if (r) return r; }
    return 0;
}
static u32 kr_row_of(u32 text)                         /* the menu row (has an event 0x3EF = down) above a text */
{
    u32 path[24];
    int d = kr_path_to(KW(0x0C), text, path, 0);
    for (int i = d - 2; i >= 0; i--)
        for (u32 e = 0; e < kr_ev_n(path[i]) && e < KR_MAX; e++) if (KW(kr_ev(path[i], e)) == 0x3EFu) return path[i];
    return 0;
}
/* the event of `node` with id `id` that has an action `act` (index in the node's list in *at) */
static u32 kr_ev_with(u32 node, u32 id, u32 act, u32 *at)
{
    for (u32 e = 0; e < kr_ev_n(node) && e < KR_MAX; e++) {
        u32 k = kr_ev(node, e);
        if (KW(k) == id && kr_has_act(k, act)) { if (at) *at = e; return k; }
    }
    return 0;
}
static u32 kr_ev_clone(u32 k, u32 extra)               /* copy of an event with room for `extra` more actions */
{
    u32 n = KW(k + 4), c = kr_alloc(12 + 16 * (n + extra));
    if (c) memcpy(g_kr_b + c, g_kr_b + k, 12 + 16 * n);
    return c;
}
static u32 kr_props_copy(u32 p)                        /* new copy of a property list and its entries */
{
    u32 n = p ? KW(p) : 0, c = kr_alloc(4 + 4 * n);
    if (!c || n > 16) { g_kr_fail = 1; return 0; }
    KW(c) = n;
    for (u32 i = 0; i < n; i++) {
        u32 q = KW(p + 4 + 4 * i), d = kr_alloc(12);
        if (!d) return 0;
        memcpy(g_kr_b + d, g_kr_b + q, 12);
        KW(c + 4 + 4 * i) = d;
    }
    return c;
}
/* in a copied event: give every action its own props, then map type-`ty` values of actions `act` */
static void kr_ev_map(u32 k, u32 act, u32 ty, const u32 (*m)[2], u32 nm)
{
    for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
        if (KW(k + 16 + 16 * j) != act) continue;
        u32 p = KW(k + 24 + 16 * j), c = p ? KW(p) : 0;
        for (u32 x = 0; x < c && x < 16; x++) {
            u32 q = KW(p + 4 + 4 * x);
            if (KW(q) != ty) continue;
            for (u32 i = 0; i < nm; i++) if (KW(q + 4) == m[i][0]) { KW(q + 4) = m[i][1]; break; }
        }
    }
}
static void kr_ev_own_props(u32 k)
{
    for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) KW(k + 24 + 16 * j) = kr_props_copy(KW(k + 24 + 16 * j));
}

static int kr_patch_fatpractice(void)
{
    int i_pr = kr_str_idx("arcade_submenu_PRACTICE"), i_ctl = kr_str_idx("option_submenu_control");
    int i_b1 = kr_str_idx("button1_text"), i_k3 = kr_str_idx("button3kontent_text"), i_k4 = kr_str_idx("button4kontent_text");
    if (i_pr < 0 || i_ctl < 0 || i_b1 < 0 || i_k3 < 0 || i_k4 < 0) return 1;
    /* the event that opens the KOMBAT submenu: it sets the PRACTICE texts */
    u32 open = 0, w_ar = 0, t3[3], t4[3], n3 = 0, n4 = 0, last_pr = 0, node_open = 0, at_open = 0;
    u32 stack[256], sp = 0;
    stack[sp++] = KW(0x0C);
    while (sp && !open) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX && !open; e++) {
            u32 k = kr_ev(o, e);
            for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
                u32 ty, v = kr_act_prop(k, j, 1, &ty);
                if (KW(k + 16 + 16 * j) == 0x2AFAu && ty == 4 && v == (u32)i_pr) { open = k; node_open = o; at_open = e; w_ar = KW(k + 20 + 16 * j); break; }
            }
        }
        u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
        for (u32 i = 0; i < n && i < KR_MAX && sp < 256; i++) stack[sp++] = KW(l + 4 + 4 * i);
    }
    if (!open) return 2;
    for (u32 j = 0; j < KW(open + 4) && j < KR_MAX; j++) {
        u32 ty, v = kr_act_prop(open, j, 1, &ty), ty0, tg = kr_act_prop(open, j, 0, &ty0);
        if (KW(open + 16 + 16 * j) != 0x2AFAu || ty != 4 || ty0 != 5) continue;
        if (v == (u32)i_pr && n3 < 3) { t3[n3++] = tg; last_pr = j; }
    }
    /* row 4's texts: the OPTIONS submenu sets option_submenu_control on them (another event) */
    sp = 0; stack[sp++] = KW(0x0C);
    while (sp && n4 < 3) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX; e++) {
            u32 k = kr_ev(o, e);
            for (u32 j = 0; j < KW(k + 4) && j < KR_MAX && n4 < 3; j++) {
                u32 ty, v = kr_act_prop(k, j, 1, &ty), ty0, tg = kr_act_prop(k, j, 0, &ty0);
                if (KW(k + 16 + 16 * j) == 0x2AFAu && ty == 4 && v == (u32)i_ctl && ty0 == 5) t4[n4++] = tg;
            }
        }
        u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
        for (u32 i = 0; i < n && i < KR_MAX && sp < 256; i++) stack[sp++] = KW(l + 4 + 4 * i);
    }
    if (n3 != 3 || n4 != 3) return 3;
    u32 row3 = kr_row_of(t3[0]), row4 = kr_row_of(t4[0]);
    if (!row3 || !row4 || row3 == row4) return 4;
    {   /* row 3's "down" goes to row 4 */
        u32 dn = 0;
        for (u32 e = 0; e < kr_ev_n(row3); e++) if (KW(kr_ev(row3, e)) == 0x3EFu) dn = kr_ev(row3, e);
        u32 ty, v = dn ? kr_act_prop(dn, 0, 0, &ty) : 0;
        if (!dn || ty != 5 || v != row4) return 5;
    }
    u32 at3d, at4d, at3t, at4t;
    u32 d3 = kr_ev_with(row3, 0x3F2u, 0x1389u, &at3d), d4 = kr_ev_with(row4, 0x3F2u, 0x1389u, &at4d);
    u32 x3 = kr_ev_with(row3, 0x3ECu, 0x2AF9u, &at3t), x4 = kr_ev_with(row4, 0x3ECu, 0x2AF9u, &at4t);
    if (!d3 || !d4 || !x3 || !x4) return 6;

    u32 i_fat = kr_add_name("arcade_submenu_FATALITY"), i_ft = kr_add_name("fatpractice_text");
    /* 1) the opener with three more actions: row 4's texts */
    u32 n = KW(open + 4), op2 = kr_ev_clone(open, 3);
    if (!op2 || g_kr_fail) return 7;
    memmove(g_kr_b + op2 + 12 + 16 * (last_pr + 4), g_kr_b + op2 + 12 + 16 * (last_pr + 1), 16 * (n - last_pr - 1));
    for (u32 i = 0; i < 3; i++) {
        u32 a = op2 + 12 + 16 * (last_pr + 1 + i), pl = kr_props_copy(KW(open + 24 + 16 * last_pr));
        if (!pl) return 8;
        memcpy(g_kr_b + a, g_kr_b + open + 12 + 16 * last_pr, 12);
        KW(a + 12) = pl;
        KW(KW(pl + 4) + 4) = t4[i];
        KW(KW(pl + 8) + 4) = i_fat;
    }
    KW(op2 + 4) = n + 3;
    /* an action's word +8 = (count << 16) | first index of the actions it governs (if / else bodies, 0x2865A0 /
     * 0x2865B0); the 3 inserted actions shift every later index, so move the ranges with them (without this the
     * one-controller VERSUS grey-out ran the wrong actions) */
    {
        u32 ins = last_pr + 1;
        for (u32 j = 0; j < n + 3; j++) {
            u32 w = KW(op2 + 20 + 16 * j), first = w & 0xFFFFu, cnt = w >> 16;
            if (first >= ins) first += 3;
            else if (cnt && first + cnt >= ins) cnt += 3;
            KW(op2 + 20 + 16 * j) = (cnt << 16) | first;
        }
        if ((w_ar & 0xFFFFu) >= ins) w_ar += 3;   /* leaves' word = an index too; the commit below matches on it */
    }
    /* 2) row 4's A and focus: copies of row 3's */
    static const u32 mset[][2] = { { 0x67, 0x68 }, { 0x387, 0x388 }, { 0x323, 0x324 }, { 0x2BF, 0x2C0 }, { 0x2C0, 0x2C1 } };
    static const u32 mmode[][2] = { { 0x0B, FP_MODE }, { 0x0F, 0x0E } };
    u32 dc = kr_ev_clone(d3, 0), xc = kr_ev_clone(x3, 0);
    if (!dc || !xc) return 9;
    kr_ev_own_props(dc); kr_ev_own_props(xc);
    if (g_kr_fail) return 10;
    (void)mset;   /* keep Practice's menu-state values: other values skip the select screen */
    kr_ev_map(dc, 0x1389u, 1, mmode, 2);
    const u32 mtxt[][2] = { { (u32)i_b1, i_ft }, { (u32)i_k3, (u32)i_k4 } };
    kr_ev_map(xc, 0x2AFAu, 4, mtxt, 2);
    if (g_kr_fail) return 11;
    /* 3) commit: show row 4 in the KOMBAT submenu, swap in the copies */
    for (u32 j = 0; j < KW(op2 + 4); j++) {
        u32 a = KW(op2 + 16 + 16 * j), ty, v = kr_act_prop(op2, j, 0, &ty);
        if ((a == 0x3F0u || a == 0x403u) && KW(op2 + 20 + 16 * j) == w_ar && ty == 5 && v == row4) {
            u32 p = KW(op2 + 24 + 16 * j) = kr_props_copy(KW(op2 + 24 + 16 * j));
            if (p && KW(p) >= 2) KW(KW(p + 8) + 4) = 1;
        }
    }
    if (g_kr_fail) return 12;
    KW(KW(node_open + 0x10) + 4 + 4 * at_open) = op2;
    KW(KW(row4 + 0x10) + 4 + 4 * at4d) = dc;
    KW(KW(row4 + 0x10) + 4 + 4 * at4t) = xc;
    return 0;
}


/* ---- PLAYER VS CPU: a 5th row in the KOMBAT submenu (after kr_patch_fatpractice, before kr_patch_cheats) ----
 * Same recipe as FATALITY PRACTICE one row lower: the KOMBAT opener sets row 5's texts and shows it, row 5's A / focus
 * events become copies of row 3's (PRACTICE) with the mode VC_MODE (vscpu.inc.c) and its own description. The GAME
 * OPTIONS patch later mutes the OPTIONS branch of the copied A event and gives row 5 its own one (CONTROLLER). */
#define VC_MODE 0x1Cu
static int kr_row_texts(u32 row, u32 *t);
#define CC_MODE 0x1Du        /* CPU VS CPU (vscpu.inc.c): the same recipe one row lower again */
static int kr_patch_krow(const char *above, const char *name, const char *desc, u32 mode)
{
    int i_fat = kr_str_idx(above), i_pr = kr_str_idx("arcade_submenu_PRACTICE");
    int i_b1 = kr_str_idx("button1_text"), i_ft = kr_str_idx("fatpractice_text");
    if (i_fat < 0 || i_pr < 0 || i_b1 < 0 || i_ft < 0) return 1;
    u32 open = 0, node_open = 0, at_open = 0, w_ar = 0, t4[3], t3[3], n4 = 0, n3 = 0, last = 0;
    u32 stack[256], sp = 0;
    stack[sp++] = KW(0x0C);
    while (sp && !open) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX && !open; e++) {
            u32 k = kr_ev(o, e);
            n4 = n3 = 0;
            for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
                u32 ty, v = kr_act_prop(k, j, 1, &ty), ty0, tg = kr_act_prop(k, j, 0, &ty0);
                if (KW(k + 16 + 16 * j) != 0x2AFAu || ty != 4 || ty0 != 5) continue;
                if (v == (u32)i_fat && n4 < 3) { t4[n4++] = tg; last = j; w_ar = KW(k + 20 + 16 * j); }
                if (v == (u32)i_pr && n3 < 3) t3[n3++] = tg;
            }
            if (n4 == 3 && n3 == 3) { open = k; node_open = o; at_open = e; }
        }
        u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
        for (u32 i = 0; i < n && i < KR_MAX && sp < 256; i++) stack[sp++] = KW(l + 4 + 4 * i);
    }
    if (!open) return 2;
    u32 row3 = kr_row_of(t3[0]), row4 = kr_row_of(t4[0]), path[24];
    if (!row3 || !row4) return 3;
    int d = kr_path_to(KW(0x0C), row4, path, 0);
    if (d < 2) return 4;
    u32 lst = KW(path[d - 2] + 0x18), nr = lst ? KW(lst) : 0, at = 0;
    while (at < nr && KW(lst + 4 + 4 * at) != row4) at++;
    if (at + 1 >= nr) return 5;
    u32 row5 = KW(lst + 4 + 4 * (at + 1)), t5[3];
    if (!kr_row_texts(row5, t5)) return 6;
    u32 at3d, at3t, at5d = 0, at5t = 0;
    u32 d3 = kr_ev_with(row3, 0x3F2u, 0x1389u, &at3d), x3 = kr_ev_with(row3, 0x3ECu, 0x2AF9u, &at3t);
    u32 d5 = kr_ev_with(row5, 0x3F2u, 0x1389u, &at5d), x5 = kr_ev_with(row5, 0x3ECu, 0x2AF9u, &at5t);
    if (!d3 || !x3) return 7;

    u32 i_vc = kr_add_name(name), i_vt = kr_add_name(desc);
    u32 n = KW(open + 4), op2 = kr_ev_clone(open, 3);
    if (!op2 || g_kr_fail) return 8;
    memmove(g_kr_b + op2 + 12 + 16 * (last + 4), g_kr_b + op2 + 12 + 16 * (last + 1), 16 * (n - last - 1));
    for (u32 i = 0; i < 3; i++) {
        u32 a = op2 + 12 + 16 * (last + 1 + i), pl = kr_props_copy(KW(open + 24 + 16 * last));
        if (!pl) return 9;
        memcpy(g_kr_b + a, g_kr_b + open + 12 + 16 * last, 12);
        KW(a + 12) = pl;
        KW(KW(pl + 4) + 4) = t5[i];
        KW(KW(pl + 8) + 4) = i_vc;
    }
    KW(op2 + 4) = n + 3;
    {
        u32 ins = last + 1;
        for (u32 j = 0; j < n + 3; j++) {
            u32 w = KW(op2 + 20 + 16 * j), first = w & 0xFFFFu, cnt = w >> 16;
            if (first >= ins) first += 3;
            else if (cnt && first + cnt >= ins) cnt += 3;
            KW(op2 + 20 + 16 * j) = (cnt << 16) | first;
        }
        if ((w_ar & 0xFFFFu) >= ins) w_ar += 3;
    }
    int shown = 0;
    for (u32 j = 0; j < KW(op2 + 4); j++) {
        u32 a = KW(op2 + 16 + 16 * j), ty, v = kr_act_prop(op2, j, 0, &ty);
        if ((a == 0x3F0u || a == 0x403u) && KW(op2 + 20 + 16 * j) == w_ar && ty == 5 && v == row5) {
            u32 pp = KW(op2 + 24 + 16 * j) = kr_props_copy(KW(op2 + 24 + 16 * j));
            if (pp && KW(pp) >= 2) { KW(KW(pp + 8) + 4) = 1; shown++; }
        }
    }
    if (getenv("MKD_DBG_MENU")) printf("[vscpu] rows %x %x %x, d5 %x x5 %x, shown %d\n", row3, row4, row5, d5, x5, shown);
    if (!shown) return 10;
    const u32 mmode[][2] = { { 0x0B, mode }, { 0x0F, 0x0E } };
    u32 dc = kr_ev_clone(d3, 0), xc = kr_ev_clone(x3, 0);
    if (!dc || !xc) return 11;
    kr_ev_own_props(dc); kr_ev_own_props(xc);
    if (g_kr_fail) return 12;
    kr_ev_map(dc, 0x1389u, 1, mmode, 2);
    const u32 mtxt[][2] = { { (u32)i_b1, i_vt } };
    kr_ev_map(xc, 0x2AFAu, 4, mtxt, 1);
    if (g_kr_fail) return 13;
    KW(KW(node_open + 0x10) + 4 + 4 * at_open) = op2;
    if (d5) KW(KW(row5 + 0x10) + 4 + 4 * at5d) = dc; else kr_list_add(row5 + 0x10, kr_ev_n(row5), dc);
    if (x5) KW(KW(row5 + 0x10) + 4 + 4 * at5t) = xc; else kr_list_add(row5 + 0x10, kr_ev_n(row5), xc);
    return g_kr_fail ? 14 : 0;
}

/* ---- QUIT: a last row under GAME OPTIONS. A copy of the KONQUEST row placed one row below GAME OPTIONS; its A event
 * is the game's menu action 0x235A (once the Area 51 demo, 0x14C200: replaced by qm_entry_stub) with a property 'QUIT',
 * so the menu stays and the game's own popup (common/c_generic_popup, FUN_000E0670's calls) asks; YES ends mkd_recomp
 * with status 0, which mkd_pc takes as a normal quit. */
#define QM_TAG 0x54495551u
#define QM_MSG "Are you sure ?"
static int kr_track_inside(u32 t, u32 size)          /* every part of a slide-in track lies in [t, t + size) */
{
    u32 e = t + size, l = KW(t + 12), n = l ? KW(l) : 0;
#define KR_IN(p, s) ((p) >= t && (p) + (s) <= e)
    if (!KR_IN(l, 4 + 4 * n) || n > 64) return 0;
    for (u32 i = 0; i < n; i++) {
        u32 c = KW(l + 4 + 4 * i), kl;
        if (!KR_IN(c, 0x1C)) return 0;
        kl = KW(c + 0x18);
        if (!KR_IN(kl, 4)) return 0;
        u32 m = KW(kl);
        if (m > 64 || !KR_IN(kl, 4 + 4 * m)) return 0;
        for (u32 j = 0; j < m; j++) if (!KR_IN(KW(kl + 4 + 4 * j), 0x30)) return 0;
    }
#undef KR_IN
    return 1;
}

static int kr_patch_quit(void)
{
    u32 path[24];
    g_kr_fail = 0;
    int d = kr_find(KW(0x0C), "konquest", path, 0);
    if (d < 7) return 1;
    u32 text = path[d - 1], row = path[d - 5], list = path[d - 6], old = KW(text + 0x10);
    u32 l = KW(list + 0x18), n = KW(l), at = 0;
    while (at < n && KW(l + 4 + 4 * at) != row) at++;
    if (n != 10 || at != 3 || KW(row) != KR_TAG_OBJ) return 2;   /* after the KREATE row: 10 rows, KONQUEST 4th */
    u32 rows[16];
    for (u32 i = 0; i < n; i++) rows[i] = KW(l + 4 + 4 * i);
    u32 next = rows[5], size = next - row, last = rows[n - 1], first = rows[0], kre = rows[4];
    if (next <= row || size > 0x2000) return 3;
    u32 name = kr_add_name("quit"), info = kr_add_name("quit_text");
    u32 neu = kr_alloc(size);
    if (g_kr_fail || !neu) return 4;
    memcpy(g_kr_b + neu, g_kr_b + row, size);
    g_kr_lo = row; g_kr_hi = next; g_kr_d = neu - row;
    kr_move_node(neu, old, name, 0u);
    /* up / down: GAME OPTIONS <-> QUIT <-> the first row */
    kr_set_prop(neu, 0x3EE, 0, 5, rows[2], last);
    kr_set_prop(neu, 0x3EF, 0, 5, kre, first);
    kr_set_prop(last, 0x3EF, 0, 5, first, neu);
    kr_set_prop(first, 0x3EE, 0, 5, last, neu);
    int b4 = kr_str_idx("button4_text");
    if (b4 < 0) return 5;
    kr_set_prop(neu, 0x3EC, 0x2AFA, 4, (u32)b4, info);
    kr_set_prop(neu, 0x3EC, 0x2AF8, 1, 4, 11);
    /* A: one action 0x235A with the property 'QUIT' instead of Konquest's mode / profile check */
    u32 ea, ek = kr_ev_with(neu, 0x3F2u, 0x1389u, &ea);
    if (!ek) return 6;
    u32 e = kr_alloc(12 + 16), pl = kr_alloc(8), q = kr_alloc(12);
    if (g_kr_fail || !e || !pl || !q) return 7;
    KW(e) = 0x3F2; KW(e + 4) = 1; KW(e + 8) = 1;
    KW(e + 12) = 0xFFFFFFFFu; KW(e + 16) = 0x235A; KW(e + 20) = 1; KW(e + 24) = pl;
    KW(pl) = 1; KW(pl + 4) = q;
    KW(q) = 1; KW(q + 4) = QM_TAG; KW(q + 8) = 0;
    KW(KW(neu + 0x10) + 4 + 4 * ea) = e;

    /* timelines, as for the KREATE row; the slide-in track is a copy of GAME OPTIONS' one row lower */
    u32 tl = KW(0x10), nt = KW(tl), hi = 0;
    if (nt > KR_MAX) return 8;
    u32 nl = kr_alloc(4 + 24 * (nt + 1));
    if (!nl) return 9;
    memcpy(g_kr_b + nl, g_kr_b + tl, 4 + 24 * nt);
    KW(nl) = nt + 1;
    for (u32 i = 0; i < nt; i++) {
        u32 t = nl + 4 + 24 * i, o = KW(t + 16), m = o ? KW(o) : 0, f = m ? KW(o + 4) : 0;
        if (f > row && f < next && !hi) {
            u32 c = kr_alloc(4 + 4 * m), x = nl + 4 + 24 * nt;
            if (!c || m > 32) return 10;
            KW(c) = m;
            for (u32 j = 0; j < m; j++) KW(c + 4 + 4 * j) = KW(o + 4 + 4 * j) + (neu - row);
            memcpy(g_kr_b + x, g_kr_b + t, 24);
            KW(x + 16) = c;
            kr_set_prop(neu, 0, 0x3FD, 1, i, nt);
            kr_set_prop(neu, 0, 0x3FC, 1, i, nt);
            hi = 1;
        } else {
            u32 j = 0, jl = 0;
            while (j < m && j < KR_MAX && KW(o + 4 + 4 * j) != row) j++;
            if (j >= m) continue;
            while (jl < m && KW(o + 4 + 4 * jl) != last) jl++;
            u32 dt = KW(t + 20), qq = KW(dt + 0x14), nq = qq ? KW(qq) : 0;
            if (nq != m || m != n || jl >= m || jl == 0) return 11;
            u32 tr = KW(qq + 4 + 4 * jl), tp = KW(qq + 4 + 4 * (jl - 1));
            if (tr <= tp || tr - tp > 0x2000 || !kr_track_inside(tr, tr - tp)) return 12;
            u32 k = kr_track_clone(tr, tr - tp, nq);
            if (!k) return 13;
            kr_track_down(k);
            kr_list_add(t + 16, m, neu);
            kr_list_add(dt + 0x14, nq, k);
        }
    }
    if (!hi) return 14;
    KW(0x10) = nl;
    memcpy(g_kr_b + KW(neu + 0x14), g_kr_b + KW(last + 0x14), 80);
    kr_add_y(KW(neu + 0x14) + 0x1C);
    kr_list_add(list + 0x18, n, neu);
    return g_kr_fail ? 15 : 0;
}

/* the popup: opened from the row's action, answered in qm_tick (every frame) */
static int g_qm_on, g_qm_t;
static int qm_pressed(int ev)
{
    for (int p = 0; p < 4; p++)
        if (((int (*)(int, int))0x0008A310u)(p, ev)) { ((void (*)(int, int))0x0008A470u)(p, ev); return 1; }
    return 0;
}
static void qm_open(void)
{
    if (g_qm_on) return;
    static int type = -1;
    if (type < 0) { const char *e = getenv("MKD_QUIT_POPUP_TYPE"); type = e ? (int)dbg_parse_u32(&e) : 10; }
    ((void (*)(void))0x000E03F0u)();                         /* FUN_000E0670's order: reset, title, text, buttons, type, show */
    ((void (*)(const char *))0x000E04E0u)("QUIT GAME");
    ((void (*)(const char *))0x000E0540u)(QM_MSG);
    ((void (*)(const char *))0x000E05A0u)("+ YES      = NO");
    ((void (*)(int))0x000E0600u)(type);
    ((void (*)(void))0x000E0430u)();
    for (int ev = 5; ev <= 6; ev++) qm_pressed(ev);
    g_qm_on = 1; g_qm_t = 0;
    printf("[quit] asking (popup type %d)\n", type);
}
/* who paused: the pause menu object (0x15ADE0, the one the move list builder 0x11220 reads) points at the pausing
 * player's fighter (+8 -> +0x58); matched against the two fighters (0x62101C / 0x621088) */
static int btn_ptr_ok(u32 a) { return (a >= 0x00010000u && a < 0x00660000u) || (a >= 0x01000000u && a < 0x08000000u); }
static void btn_pause_tick(void)
{
    if (!g_bridge) return;
    u32 f1 = CYU(0x0062101Cu), f2 = CYU(0x00621088u), port = 0xFFFFFFFFu;
    if (f1 && f2) {
        u32 menu = ((u32 (*)(void))0x0015ADE0u)();
        if (btn_ptr_ok(menu)) {
            u32 m8 = CYU(menu + 8u);
            if (btn_ptr_ok(m8)) {
                u32 f = CYU(m8 + 0x58u);
                if (f && f == f1) port = 0; else if (f && f == f2) port = 1;
            }
        }
    }
    { static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_PAUSE") != 0;
      if (dbg && g_bridge->frame_seq % 30u == 0u) printf("[pause] port %d\n", (int)port); }
    if (port != g_bridge->btn_pause_port && port != 0xFFFFFFFFu) printf("[buttons] paused by player %u\n", port + 1u);
    g_bridge->btn_pause_port = port;
}
static void qm_tick(void)
{
    btn_pause_tick();
    if (!g_qm_on || ++g_qm_t < 10) return;                   /* the A that chose the row must not answer */
    if (qm_pressed(6)) {
        ((void (*)(void))0x000E0410u)();
        printf("[quit] YES: closing the game\n");
        { extern int fflush(void *); fflush(0); }
        _exit(0);
    }
    if (qm_pressed(5)) {
        ((void (*)(void))0x000E0410u)();
        g_qm_on = 0;
        printf("[quit] NO: back to the menu\n");
    }
}

/* FUN_0007F150(box, font, text) lays a text box out; box +0x20 = horizontal alignment (0 left, 1 centre, 2 right).
 * The popup's message box is left-aligned: our question is centred, and a box we changed gets its old value back
 * when it is given any other text. */
static u32 g_qm_box[4], g_qm_old[4];
static void __attribute__((cdecl, used)) qm_text_hook(u32 box, const char *str) ASM_NAME(qm_text_hook);
static void __attribute__((cdecl, used)) qm_text_hook(u32 box, const char *str)
{
    int ours = str && !strcmp(str, QM_MSG);
    for (int i = 0; i < 4; i++)
        if (g_qm_box[i] == box) {
            if (!ours) { *(u32 *)(box + 0x20u) = g_qm_old[i]; g_qm_box[i] = 0; }
            else *(u32 *)(box + 0x20u) = 1u;
            return;
        }
    if (!ours) return;
    for (int i = 0; i < 4; i++)
        if (!g_qm_box[i]) { g_qm_box[i] = box; g_qm_old[i] = *(u32 *)(box + 0x20u); break; }
    *(u32 *)(box + 0x20u) = 1u;
}
extern void qm_text_stub(void) ASM_NAME(qm_text_stub);
__asm__(".text\n.globl qm_text_stub\nqm_text_stub:\n"
        " mov 4(%esp), %eax\n mov 12(%esp), %edx\n push %edx\n push %eax\n call qm_text_hook\n add $8, %esp\n"
        " push %ebp\n mov %esp, %ebp\n cmpl $0, 0x10(%ebp)\n push $0x0007F157\n ret\n");
static void apply_quit_menu(void)
{
    static const u8 want[] = { 0x55, 0x8B, 0xEC, 0x83, 0x7D, 0x10, 0x00, 0x75, 0x07 };
    if (memcmp((void *)0x0007F150u, want, sizeof want)) { printf("[quit] unexpected code at 0x7F150, message left-aligned\n"); return; }
    patch_jmp(0x0007F150u, (void *)qm_text_stub);
}
/* 0x14C200 (menu action 0x235A): the dispatcher's EBP still points at its frame; -0xC = the action's property list */
static void __attribute__((cdecl, used)) qm_entry(u32 ebp) ASM_NAME(qm_entry);
static void __attribute__((cdecl, used)) qm_entry(u32 ebp)
{
    u32 pl = *(u32 *)(ebp - 0xCu);
    if (pl && *(u32 *)pl >= 1u && *(u32 *)(pl + 4u) && *(u32 *)(*(u32 *)(pl + 4u) + 4u) == QM_TAG) { qm_open(); return; }
    printf("[recomp] Area 51 demo: a separate Xbox program, not part of this port\n");
}
extern void qm_entry_stub(void) ASM_NAME(qm_entry_stub);
__asm__(".text\n.globl qm_entry_stub\nqm_entry_stub:\n push %ebp\n call qm_entry\n add $4, %esp\n ret\n");

/* ---- CHEATS: a 5th row in the GAME OPTIONS submenu (GAMEPLAY / AUDIO / VIDEO / CONTROLLER / CHEATS).
 * Same pattern as FATALITY PRACTICE: the submenu rows are one list whose texts and visibility come from the event
 * that opens each submenu. In the OPTIONS branch row 5 gets option_submenu_cheats and is shown; it gets one more A
 * event, a copy of CONTROLLER's with the menu state CH_PAGE and the options screen (0xF) instead of the controller
 * screen (0xE); its Kontent branch can never match (7 -> 0x7FFF). cheatmenu.inc.c turns CH_PAGE into the GAMEPLAY
 * page + "cheats", and ch_patch_options rebuilds that page when the options screens load. */
/* An A event for a GAME OPTIONS row: a copy of `tmpl` (an A event of a submenu row whose OPTIONS branch sets the menu
 * state 0x238D to one of 0x385..0x388 and opens screen 0xE / 0xF) that sets `page` and opens `screen`; the branches
 * of every other menu state never match in it (0x238D compares other than 9 -> 0x7FFF). */
static void kr_ev_state_never(u32 k, int keep9)           /* 2AF9 [9:0x238D, op, value]: value 9 kept or killed */
{
    for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
        if (KW(k + 16 + 16 * j) != 0x2AF9u) continue;
        u32 p = KW(k + 24 + 16 * j), c = p ? KW(p) : 0;
        if (c < 3 || KW(KW(p + 4)) != 9 || KW(KW(p + 4) + 4) != 0x238Du) continue;
        u32 q = KW(p + 12);
        if (KW(q) != 1) continue;
        if (keep9 ? KW(q + 4) != 9u : KW(q + 4) == 9u) KW(q + 4) = 0x7FFFu;
    }
}
static u32 kr_opt_event(u32 tmpl, u32 page, u32 screen)
{
    u32 ec = kr_ev_clone(tmpl, 0);
    if (!ec) return 0;
    kr_ev_own_props(ec);
    const u32 m_page[][2] = { { 0x385u, page }, { 0x386u, page }, { 0x387u, page }, { 0x388u, page } },
              m_scr[][2] = { { 0xEu, screen }, { 0xFu, screen } };
    kr_ev_map(ec, 0x2AF8u, 1, m_page, 4);
    kr_ev_map(ec, 0x1389u, 1, m_scr, 2);
    kr_ev_state_never(ec, 1);
    return g_kr_fail ? 0 : ec;
}
/* a row's A event whose OPTIONS branch no longer matches (the row gets another job in GAME OPTIONS) */
static int kr_opt_mute(u32 row)
{
    for (u32 e = 0; e < kr_ev_n(row) && e < KR_MAX; e++) {
        u32 k = kr_ev(row, e);
        if (KW(k) != 0x3F2u || !kr_has_act(k, 0x2AF8u)) continue;
        u32 c = kr_ev_clone(k, 0);
        if (!c) return 1;
        kr_ev_own_props(c);
        kr_ev_state_never(c, 0);
        KW(KW(row + 0x10) + 4 + 4 * e) = c;
    }
    return g_kr_fail;
}
/* the 3 TEXT nodes of a row, in the order the opener sets them */
static int kr_row_texts(u32 row, u32 *t)
{
    u32 stack[256], sp = 0, n = 0;
    stack[sp++] = row;
    while (sp && n < 4) {
        u32 o = stack[--sp], ty = KW(o);
        if (ty == KR_TAG_TEXT) { if (n < 3) t[n] = o; n++; continue; }
        if (ty != KR_TAG_OBJ && ty != KR_TAG_GROP) continue;
        u32 l = KW(o + 0x18), c = l ? KW(l) : 0;
        for (u32 i = c; i-- > 0 && sp < 256;) stack[sp++] = KW(l + 4 + 4 * i);
    }
    return n == 3;
}
/* GAME OPTIONS submenu: GAMEPLAY, AUDIO, DISPLAY, VIDEO, CONTROLLER, CHEATS. The submenu reuses the main submenu's
 * row objects; the opener event (0x3EC on the list) sets their texts per menu state (OPTIONS = 0x238D == 9). Rows 3
 * and 4 (VIDEO, CONTROLLER) get the texts DISPLAY and VIDEO, rows 5 and 6 are shown as CONTROLLER and CHEATS, and every
 * row from 3 on gets an A event of its own for the OPTIONS state (the old ones' OPTIONS branches are muted). */
static int kr_patch_cheats(void)
{
    int i_ctl = kr_str_idx("option_submenu_control"), i_vid = kr_str_idx("option_submenu_videoOpts");
    if (i_ctl < 0 || i_vid < 0) return 1;
    u32 open = 0, node_open = 0, at_open = 0, w_ctl = 0, t4[3], n4 = 0, last = 0;
    u32 stack[256], sp = 0;
    stack[sp++] = KW(0x0C);
    while (sp && !open) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX && !open; e++) {
            u32 k = kr_ev(o, e);
            for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
                u32 ty, v = kr_act_prop(k, j, 1, &ty), ty0, tg = kr_act_prop(k, j, 0, &ty0);
                if (KW(k + 16 + 16 * j) == 0x2AFAu && ty == 4 && v == (u32)i_ctl && ty0 == 5 && n4 < 3) {
                    t4[n4++] = tg; last = j; w_ctl = KW(k + 20 + 16 * j);
                    if (n4 == 3) { open = k; node_open = o; at_open = e; }
                }
            }
            if (!open) n4 = 0;
        }
        u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
        for (u32 i = 0; i < n && i < KR_MAX && sp < 256; i++) stack[sp++] = KW(l + 4 + 4 * i);
    }
    if (!open) return 2;
    u32 row4 = kr_row_of(t4[0]), path[24];
    if (!row4) return 3;
    int d = kr_path_to(KW(0x0C), row4, path, 0);
    if (d < 2) return 4;
    u32 lst = KW(path[d - 2] + 0x18), nr = lst ? KW(lst) : 0, at = 0;
    while (at < nr && KW(lst + 4 + 4 * at) != row4) at++;
    if (at < 1 || at + 4 >= nr) return 5;
    u32 row3 = KW(lst + 4 + 4 * (at - 1)), row5 = KW(lst + 4 + 4 * (at + 1)), row6 = KW(lst + 4 + 4 * (at + 2)),
        row7 = KW(lst + 4 + 4 * (at + 3)), row8 = KW(lst + 4 + 4 * (at + 4)), t5[3], t6[3], t7[3], t8[3];
    if (!kr_row_texts(row5, t5) || !kr_row_texts(row6, t6) || !kr_row_texts(row7, t7) || !kr_row_texts(row8, t8)) return 6;
    u32 a4 = 0, e4 = kr_ev_with(row4, 0x3F2u, 0x2AF8u, &a4);
    if (!e4) return 7;

    u32 i_ch = kr_add_name("option_submenu_cheats"), i_dp = kr_add_name("option_submenu_display"),
        i_ex = kr_add_name("option_submenu_extras");
    const u32 NI = 9;                                            /* 3 texts each for rows 5, 6, 7 */
    u32 n = KW(open + 4), op2 = kr_ev_clone(open, NI);
    if (!op2 || g_kr_fail) return 8;
    memmove(g_kr_b + op2 + 12 + 16 * (last + 1 + NI), g_kr_b + op2 + 12 + 16 * (last + 1), 16 * (n - last - 1));
    for (u32 i = 0; i < NI; i++) {                               /* rows 5-7: CONTROLLER, CHEATS, EXTRAS */
        u32 a = op2 + 12 + 16 * (last + 1 + i), pl = kr_props_copy(KW(open + 24 + 16 * last));
        if (!pl) return 9;
        memcpy(g_kr_b + a, g_kr_b + open + 12 + 16 * last, 12);
        KW(a + 12) = pl;
        KW(KW(pl + 4) + 4) = i < 3 ? t5[i] : i < 6 ? t6[i - 3] : t7[i - 6];
        KW(KW(pl + 8) + 4) = i < 3 ? (u32)i_ctl : i < 6 ? i_ch : i_ex;
    }
    KW(op2 + 4) = n + NI;
    {   /* the if / else index words behind the insert point move by NI (see kr_patch_fatpractice) */
        u32 ins = last + 1;
        for (u32 j = 0; j < n + NI; j++) {
            u32 w = KW(op2 + 20 + 16 * j), first = w & 0xFFFFu, cnt = w >> 16;
            if (first >= ins) first += NI;
            else if (cnt && first + cnt >= ins) cnt += NI;
            KW(op2 + 20 + 16 * j) = (cnt << 16) | first;
        }
        if ((w_ctl & 0xFFFFu) >= ins) w_ctl += NI;
    }
    int shown5 = 0, shown6 = 0, shown7 = 0, shown8 = 0, retext = 0;
    for (u32 j = 0; j < KW(op2 + 4); j++) {
        u32 a = KW(op2 + 16 + 16 * j), ty, v = kr_act_prop(op2, j, 0, &ty), ty1, v1 = kr_act_prop(op2, j, 1, &ty1);
        if (KW(op2 + 20 + 16 * j) != w_ctl) continue;
        if ((a == 0x3F0u || a == 0x403u) && ty == 5 && (v == row5 || v == row6 || v == row7)) {   /* show rows 5-7 */
            u32 p = KW(op2 + 24 + 16 * j) = kr_props_copy(KW(op2 + 24 + 16 * j));
            if (p && KW(p) >= 2) { KW(KW(p + 8) + 4) = 1; if (v == row5) shown5++; else if (v == row6) shown6++; else shown7++; }
        }
        if (a == 0x2AFAu && j <= last && ty1 == 4 && (v1 == (u32)i_vid || v1 == (u32)i_ctl)) {
            /* the old row 3 / row 4 texts (not the 6 inserted after `last`): VIDEO -> DISPLAY, CONTROLLER -> VIDEO */
            u32 p = KW(op2 + 24 + 16 * j) = kr_props_copy(KW(op2 + 24 + 16 * j));
            if (p) { KW(KW(p + 8) + 4) = v1 == (u32)i_vid ? i_dp : (u32)i_vid; retext++; }
        }
    }
    if (getenv("MKD_DBG_MENU"))
        printf("[cheats] rows %x %x %x %x %x %x, w_ctl %x, shown %d %d %d %d, texts changed %d\n", row3, row4, row5, row6, row7, row8, w_ctl, shown5, shown6, shown7, shown8, retext);
    (void)shown8; (void)row8;
    if (!shown5 || !shown6 || !shown7 || retext != 6) return 10;
    /* A events for the OPTIONS state (the CONTROLLER screen gets the PLAYER 1 / PLAYER 2 / BUTTON ICONS panel of
     * ctlpanel in cheatmenu.inc.c) */
    u32 ev3 = kr_opt_event(e4, DS_PAGE, 0xFu), ev4 = kr_opt_event(e4, 0x387u, 0xFu),
        ev5 = kr_opt_event(e4, 0x388u, 0xEu), ev6 = kr_opt_event(e4, CH_PAGE, 0xFu), ev7 = kr_opt_event(e4, EX_PAGE, 0xFu);
    if (!ev3 || !ev4 || !ev5 || !ev6 || !ev7) return 11;
    if (kr_opt_mute(row3) || kr_opt_mute(row4) || kr_opt_mute(row5) || kr_opt_mute(row6) || kr_opt_mute(row7)) return 12;
    KW(KW(node_open + 0x10) + 4 + 4 * at_open) = op2;
    kr_list_add(row3 + 0x10, kr_ev_n(row3), ev3);
    kr_list_add(row4 + 0x10, kr_ev_n(row4), ev4);
    kr_list_add(row5 + 0x10, kr_ev_n(row5), ev5);
    kr_list_add(row6 + 0x10, kr_ev_n(row6), ev6);
    kr_list_add(row7 + 0x10, kr_ev_n(row7), ev7);
    return g_kr_fail ? 13 : 0;
}

/* The options screen as the CHEATS page: its GAMEPLAY rows KOMBAT CPU / CHESS CPU become UNLOCK EVERYTHING /
 * AUTOMATIC FATALITIES (NO / YES), the other six GAMEPLAY rows are hidden, the title says CHEATS. */
static u32 kr_list_row(u32 var, u32 *list)                     /* the LIST row whose value variable is `var` */
{
    u32 stack[512], sp = 0;
    stack[sp++] = KW(0x0C);
    while (sp) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        u32 c = KW(o + 0x1C);
        if (t == KR_TAG_OBJ && c && KW(c) == 0x4C495354u) {
            u32 p = KW(c + 4), np = p ? KW(p) : 0;
            if (np >= 3 && KW(KW(p + 8)) == 9 && KW(KW(p + 12)) == 9 && KW(KW(p + 12) + 4) == var) {
                if (list) *list = KW(KW(p + 8) + 4);
                return o;
            }
        }
        u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
        for (u32 i = 0; i < n && i < KR_MAX && sp < 512; i++) stack[sp++] = KW(l + 4 + 4 * i);
    }
    return 0;
}
static void kr_rename_texts(u32 o, u32 from, u32 to)
{
    u32 t = KW(o);
    if (t == KR_TAG_TEXT) { if (KW(o + 0x10) == from) KW(o + 0x10) = to; return; }
    if (t != KR_TAG_OBJ && t != KR_TAG_GROP) return;
    u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) kr_rename_texts(KW(l + 4 + 4 * i), from, to);
}
static u32 kr_first_text(u32 o)
{
    u32 t = KW(o);
    if (t == KR_TAG_TEXT) return KW(o + 0x10);
    if (t != KR_TAG_OBJ && t != KR_TAG_GROP) return 0xFFFFFFFFu;
    u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) { u32 r = kr_first_text(KW(l + 4 + 4 * i)); if (r != 0xFFFFFFFFu) return r; }
    return 0xFFFFFFFFu;
}
static void kr_set_targets(u32 row, u32 ev, u32 to)            /* every type-5 property of `row`'s events `ev` */
{
    for (u32 e = 0; e < kr_ev_n(row) && e < KR_MAX; e++) {
        u32 k = kr_ev(row, e);
        if (KW(k) != ev) continue;
        for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
            u32 p = KW(k + 24 + 16 * j), c = p ? KW(p) : 0;
            for (u32 x = 0; x < c && x < 16; x++) { u32 q = KW(p + 4 + 4 * x); if (KW(q) == 5) KW(q + 4) = to; }
        }
    }
}
/* ---- GAMEPLAY page: FATALITIES MENU row under BLOOD LEVEL (CH_FATLIST, cheatmenu.inc.c) ----
 * Rows of the options pages sit at fixed places 29 px apart (OBJ transform), so the new row is a copy of BLOOD LEVEL
 * 29 px lower. Its parts' highlight timelines (whole timelines whose objects all lie inside the row) are copied,
 * the page fade timeline (has the row among others) gets a copy of the row's track, and every show / enable action
 * elsewhere that names BLOOD LEVEL (the page switch events) gets the same action for the new row right after it. */
static u32 g_gp_tl_from[8], g_gp_tl_to[8], g_gp_ntl;
static void gp_own_props(u32 o)                                  /* the copied row: own property lists, timelines mapped */
{
    u32 t = KW(o);
    if (t != KR_TAG_OBJ && t != KR_TAG_GROP) return;
    for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX; e++) {
        u32 k = kr_ev(o, e);
        kr_ev_own_props(k);
        for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
            u32 a = KW(k + 16 + 16 * j);
            if (a != 0x3FDu && a != 0x3FCu) continue;
            u32 q = KW(KW(k + 24 + 16 * j) + 4);
            if (KW(q) != 1) continue;
            for (u32 i = 0; i < g_gp_ntl; i++) if (KW(q + 4) == g_gp_tl_from[i]) { KW(q + 4) = g_gp_tl_to[i]; break; }
        }
    }
    u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) gp_own_props(KW(l + 4 + 4 * i));
}
/* a copy of event k with a copy of action j (type-5 `from` -> `to`) right after it; if / else index words shifted */
static u32 kr_ev_dup_action(u32 k, u32 j, u32 from, u32 to)
{
    u32 n = KW(k + 4), c = kr_ev_clone(k, 1), ins = j + 1, inside = 0;
    if (!c) return 0;
    memmove(g_kr_b + c + 12 + 16 * (ins + 1), g_kr_b + c + 12 + 16 * ins, 16 * (n - ins));
    memcpy(g_kr_b + c + 12 + 16 * ins, g_kr_b + c + 12 + 16 * j, 12);
    u32 pl = kr_props_copy(KW(k + 24 + 16 * j));
    if (!pl) return 0;
    KW(c + 24 + 16 * ins) = pl;
    for (u32 x = 0; x < KW(pl) && x < 16; x++) { u32 q = KW(pl + 4 + 4 * x); if (KW(q) == 5 && KW(q + 4) == from) KW(q + 4) = to; }
    KW(c + 4) = n + 1;
    for (u32 a = 0; a < n + 1; a++) {
        if (a == ins) continue;
        u32 w = KW(c + 20 + 16 * a), first = w & 0xFFFFu, cnt = w >> 16;
        if (cnt && first <= j && j < first + cnt) inside = 1;
        if (first >= ins) first++;
        else if (cnt && first + cnt >= ins) cnt++;
        KW(c + 20 + 16 * a) = (cnt << 16) | first;
    }
    KW(c + 20 + 16 * ins) = KW(c + 20 + 16 * j);
    if (!inside) KW(c + 8) = KW(c + 8) + 1;                   /* +8 = number of top-level actions */
    return c;
}
static int gp_patch_gameplay(void)
{
    g_kr_fail = 0;
    int i_bl = kr_str_idx("BLOOD_LEVEL");
    u32 l9, row = kr_list_row(0x3333u, &l9), top = kr_list_row(0x332Cu, 0), above = kr_list_row(0x3332u, 0), path[24];
    if (i_bl < 0 || !row || !top || !above) return 1;
    int d = kr_path_to(KW(0x0C), row, path, 0);
    if (d < 2) return 2;
    u32 list = path[d - 2], l = KW(list + 0x18), n = l ? KW(l) : 0, at = 0;
    while (at < n && KW(l + 4 + 4 * at) != row) at++;
    if (at + 1 >= n) return 3;
    u32 next = KW(l + 4 + 4 * (at + 1)), size = next - row;
    if (next <= row || size > 0x2000) return 4;
    u32 name = kr_add_name("FATALITY_MENU"), neu = kr_alloc(size);
    if (g_kr_fail || !neu) return 5;
    memcpy(g_kr_b + neu, g_kr_b + row, size);
    g_kr_lo = row; g_kr_hi = next; g_kr_d = neu - row;
    kr_move_node(neu, (u32)i_bl, name, 0u);
    if (g_kr_fail) return 6;
    {   float *y = (float *)(void *)kr_w(KW(neu + 0x14) + 28);   /* transform: x at +24, y at +28 */
        *y += 29.0f; }
    /* timelines */
    u32 tl = KW(0x10), nt = KW(tl), fade = 0;
    if (nt > KR_MAX) return 7;
    g_gp_ntl = 0;
    for (u32 i = 0; i < nt; i++) {
        u32 o = KW(tl + 4 + 24 * i + 16), m = o ? KW(o) : 0, in = 0;
        if (m > 64) return 8;
        for (u32 j = 0; j < m; j++) { u32 ob = KW(o + 4 + 4 * j); if (ob >= row && ob < next) in++; if (ob == row) fade = 1 + i; }
        if (m && in == m && g_gp_ntl < 8) g_gp_tl_from[g_gp_ntl++] = i;
    }
    u32 nl = kr_alloc(4 + 24 * (nt + g_gp_ntl));
    if (!nl) return 9;
    memcpy(g_kr_b + nl, g_kr_b + tl, 4 + 24 * nt);
    KW(nl) = nt + g_gp_ntl;
    for (u32 c = 0; c < g_gp_ntl; c++) {
        u32 t = nl + 4 + 24 * g_gp_tl_from[c], x = nl + 4 + 24 * (nt + c), o = KW(t + 16), m = KW(o), ol = kr_alloc(4 + 4 * m);
        if (!ol) return 10;
        KW(ol) = m;
        for (u32 j = 0; j < m; j++) KW(ol + 4 + 4 * j) = KW(o + 4 + 4 * j) + (neu - row);
        memcpy(g_kr_b + x, g_kr_b + t, 24);
        KW(x + 16) = ol;
        g_gp_tl_to[c] = nt + c;
    }
    if (fade) {   /* the page fade: a copy of the row's track (tracks lie one after another: size = gap to the one before) */
        u32 t = nl + 4 + 24 * (fade - 1), o = KW(t + 16), m = KW(o), dt = KW(t + 20), qq = KW(dt + 0x14), j = 0;
        while (j < m && KW(o + 4 + 4 * j) != row) j++;
        if (j == 0 || j >= m || KW(qq) != m) return 11;
        u32 tr = KW(qq + 4 + 4 * j), tp = KW(qq + 4 + 4 * (j - 1)), ts = tr - tp;
        if (tr <= tp || ts > 0x1000 || !kr_track_inside(tr, ts)) return 12;
        u32 k = kr_track_clone(tr, ts, m);
        if (!k) return 13;
        kr_list_add(t + 16, m, neu);
        kr_list_add(dt + 0x14, m, k);
    }
    KW(0x10) = nl;
    gp_own_props(neu);
    /* up / down: BLOOD LEVEL <-> FATALITIES MENU <-> KOMBAT CPU */
    kr_set_targets(neu, 0x3EEu, row);
    kr_set_targets(row, 0x3EFu, neu);
    kr_set_targets(top, 0x3EEu, neu);
    /* its variable */
    {   u32 p = KW(KW(neu + 0x1C) + 4);
        kr_set_prop(neu, 0, 0x2B03u, 9, 0x3333u, CH_FATLIST);
        kr_set_prop(neu, 0, 0x2B03u, 9, KW(KW(p + 8) + 4), CH_LIST_OO);
        KW(KW(p + 8) + 4) = CH_LIST_OO;
        KW(KW(p + 12) + 4) = CH_FATLIST; }
    /* show / enable actions elsewhere that name BLOOD LEVEL */
    u32 stack[512], sp = 0, dups = 0;
    stack[sp++] = KW(0x0C);
    while (sp) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        if (!(o >= row && o < next) && !(o >= neu && o < neu + size))
            for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX; e++) {
                u32 k = kr_ev(o, e);
                for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
                    u32 a = KW(k + 16 + 16 * j), ty, v = kr_act_prop(k, j, 0, &ty);
                    if (a == 0x3E8u || ty != 5 || v != row) continue;
                    u32 c = kr_ev_dup_action(k, j, row, neu);
                    if (!c) return 14;
                    KW(KW(o + 0x10) + 4 + 4 * e) = k = c;
                    j++;
                    dups++;
                }
            }
        u32 cl = KW(o + 0x18), cn = cl ? KW(cl) : 0;
        for (u32 i = 0; i < cn && i < KR_MAX && sp < 512; i++) stack[sp++] = KW(cl + 4 + 4 * i);
    }
    kr_list_add(list + 0x18, at + 1, neu);
    if (getenv("MKD_DBG_MENU"))
        printf("[cheats] FATALITIES MENU row %x (copy of %x): %u timelines copied, fade %u, %u actions added\n", neu, row, g_gp_ntl, fade, dups);
    return g_kr_fail ? 15 : 0;
}

/* page 1 = CHEATS (2 rows), 2 = DISPLAY (3 rows); built on the GAMEPLAY page's first rows, the rest are hidden */
static int ch_patch_options(int page)
{
    g_kr_fail = 0;
    int i_title = kr_str_idx("option_submenu_gameOpts");
    if (i_title < 0) return 1;
    const int disp = page == 2, extra = page == 3, ctl = page == 4;
    const u32 nrow = page == 1 ? 4u : 3u;                        /* CHEATS has a 4th row: FPS DISPLAY */
    u32 var[4] = { disp ? DS_ASPECT : CH_UNLOCK, disp ? DS_RES : CH_AUTOF, disp ? DS_MODE : CH_NPCS, CH_FPS },
        lst[4] = { disp ? DS_LIST_ASPECT : CH_LIST, disp ? DS_LIST_RES : CH_LIST, disp ? DS_LIST_MODE : CH_LIST, CH_LIST_OO };
    const char *names[4] = { disp ? "DISP_ASPECT" : "CHEAT_UNLOCK", disp ? "DISP_RES" : "CHEAT_AUTOFAT", disp ? "DISP_MODE" : "CHEAT_NPCS", "CHEAT_FPS" };
    if (extra) {                                                 /* EXTRAS: three OFF / ON launcher settings */
        var[0] = EX_DUMPTEX; var[1] = EX_SKIP; var[2] = EX_LOGSND;
        lst[0] = lst[1] = lst[2] = CH_LIST_OO;
        names[0] = "EXTRA_DUMPTEX"; names[1] = "EXTRA_SKIP"; names[2] = "EXTRA_LOGSND";
    }
    if (ctl) {                                                   /* CONTROLLER SLOTS: the device of player 1 / 2, button icons */
        var[0] = CT_P1; var[1] = CT_P2; var[2] = CT_BTN;
        lst[0] = lst[1] = CT_LIST; lst[2] = CT_BTN_LIST;
        names[0] = "CTL_P1"; names[1] = "CTL_P2"; names[2] = "CTL_BTN";
    }
    u32 rows[4], ls[4], hide[9], nh = 0;
    for (u32 i = 0; i < 8; i++) {
        u32 l, r = kr_list_row(0x332Cu + i, &l);
        if (!r) return 2;
        if (i < nrow) { rows[i] = r; ls[i] = l; } else hide[nh++] = r;
    }
    { u32 r = kr_list_row(CH_FATLIST, 0); if (r) hide[nh++] = r; }   /* GAMEPLAY's added row */
    u32 i_ch = kr_add_name(disp ? "option_submenu_display" : extra ? "option_submenu_extras" : ctl ? "CTL_TITLE" : "option_submenu_cheats"), nm[4];
    for (u32 r = 0; r < nrow; r++) nm[r] = kr_add_name(names[r]);
    if (g_kr_fail) return 4;
    /* the rows: our variables, our names, up / down round the rows */
    for (u32 r = 0; r < nrow; r++) {
        u32 p = KW(KW(rows[r] + 0x1C) + 4);
        KW(KW(p + 8) + 4) = lst[r];
        KW(KW(p + 12) + 4) = var[r];
        kr_set_prop(rows[r], 0, 0x2B03u, 9, 0x332Cu + r, var[r]);
        kr_set_prop(rows[r], 0, 0x2B03u, 9, ls[r], lst[r]);
        kr_rename_texts(rows[r], kr_first_text(rows[r]), nm[r]);
        kr_set_targets(rows[r], 0x3EEu, rows[(r + nrow - 1) % nrow]);
        kr_set_targets(rows[r], 0x3EFu, rows[(r + 1) % nrow]);
    }
    if (disp) {   /* ASPECT RATIO's LEFT / RIGHT also redraw RESOLUTION (its list changes): its 0x7DB pair, aimed at row 2 */
        for (u32 e = 0; e < kr_ev_n(rows[0]) && e < KR_MAX; e++) {
            u32 k = kr_ev(rows[0], e), n = KW(k + 4), j7[2], n7 = 0;
            if (KW(k) != 0x3F0u && KW(k) != 0x3F1u) continue;
            for (u32 j = 0; j < n && j < KR_MAX && n7 < 2; j++) {
                u32 ty, v = kr_act_prop(k, j, 0, &ty);
                if (KW(k + 16 + 16 * j) == 0x7DBu && ty == 5 && v == rows[0]) j7[n7++] = j;
            }
            if (n7 != 2) return 6;
            u32 c = kr_ev_clone(k, 2);
            if (!c) return 7;
            for (u32 i = 0; i < 2; i++) {
                u32 a = c + 12 + 16 * (n + i), pl = kr_props_copy(KW(k + 24 + 16 * j7[i]));
                if (!pl) return 8;
                memcpy(g_kr_b + a, g_kr_b + k + 12 + 16 * j7[i], 12);
                KW(a + 12) = pl;
                KW(KW(pl + 4) + 4) = rows[1];
            }
            KW(c + 4) = n + 2;
            if (KW(c + 8) == n) KW(c + 8) = n + 2;                 /* (count words of a plain list of actions) */
            for (u32 j = 0; j < n + 2; j++) if (KW(c + 20 + 16 * j) == n) KW(c + 20 + 16 * j) = n + 2;
            KW(KW(rows[0] + 0x10) + 4 + 4 * e) = c;
        }
    }
    /* title, and the other six rows: every "enable" of them (action 0x7DB, value 1) becomes "hide" */
    u32 stack[512], sp = 0, hid = 0;
    stack[sp++] = KW(0x0C);
    while (sp) {
        u32 o = stack[--sp], t = KW(o);
        if (t != KR_TAG_OBJ && t != KR_TAG_GROP) continue;
        for (u32 e = 0; e < kr_ev_n(o) && e < KR_MAX; e++) {
            u32 k = kr_ev(o, e);
            for (u32 j = 0; j < KW(k + 4) && j < KR_MAX; j++) {
                u32 a = KW(k + 16 + 16 * j), ty0, v0 = kr_act_prop(k, j, 0, &ty0), ty1, v1 = kr_act_prop(k, j, 1, &ty1);
                if (a == 0x2AFAu && ty1 == 4 && v1 == (u32)i_title) KW(KW(KW(k + 24 + 16 * j) + 8) + 4) = i_ch;
                if (a == 0x7DBu && ty0 == 5 && ty1 == 1 && v1 == 1)  /* 0x7DB = enable; 0x3F0 (value type 0) = show */
                    for (u32 h = 0; h < nh; h++)
                        if (v0 == hide[h]) {
                            u32 q = KW(KW(k + 24 + 16 * j) + 8);
                            KW(k + 16 + 16 * j) = 0x3F0u;
                            KW(q) = 0; KW(q + 4) = 0;
                            hid++;
                        }
            }
        }
        u32 l = KW(o + 0x18), n = l ? KW(l) : 0;
        for (u32 i = 0; i < n && i < KR_MAX && sp < 512; i++) stack[sp++] = KW(l + 4 + 4 * i);
    }
    if (getenv("MKD_DBG_MENU")) printf("[cheats] page %d: rows %x %x, %u show actions of the other rows turned off\n", page, rows[0], rows[1], hid);
    return g_kr_fail ? 5 : 0;
}

typedef u32 (*kr_item_fn)(u32, u32, const char *, u32 *);

/* Pause menu (pause_main_xboxLive, fights and Konquest): a FREE CAMERA row right above FRIENDS LIST, i.e. below
 * PLAYER SELECT in a fight and below RESUME in Konquest (MOVES LIST / PLAYER SELECT are hidden there). The rows'
 * places come from timeline "layout" keys, one key time per kind of menu (0 = fight, 0xF00 = Konquest, set by
 * action 0x3FE on timeline 9): the new row takes FRIENDS LIST's place at every key time and every row from there on
 * moves one step down. A = set variable FC_VAR (cheatmenu.inc.c hooks the variable setter) -> freecam.inc.c. */
#define FC_VAR 0x7A03u
#define FC_ROW_STEP 25.5f
static void kr_for_pos_keys(u32 track, void (*fn)(u32 key, void *c), void *c)   /* every position key (type 9) */
{
    u32 l = KW(track + 12), n = l ? KW(l) : 0;
    for (u32 i = 0; i < n && i < KR_MAX; i++) {
        u32 ch = KW(l + 4 + 4 * i), kl = KW(ch + 0x18), m = kl ? KW(kl) : 0;
        for (u32 j = 0; j < m && j < KR_MAX; j++) { u32 k = KW(kl + 4 + 4 * j); if (KW(k + 0x1C) == 9) fn(k, c); }
    }
}
static u32 g_fp_time[16]; static float g_fp_y[16]; static u32 g_fp_n;
static void fp_note(u32 k, void *c) { (void)c; if (g_fp_n < 16u) { g_fp_time[g_fp_n] = KW(k); g_fp_y[g_fp_n++] = *(float *)(void *)kr_w(k + 0x24); } }
static void fp_shift(u32 k, void *c)
{
    (void)c;
    float *y = (float *)(void *)kr_w(k + 0x24);
    for (u32 i = 0; i < g_fp_n; i++) if (g_fp_time[i] == KW(k) && *y >= g_fp_y[i] - 0.5f) { *y += FC_ROW_STEP; return; }
}
/* then squeeze the rows back into the old height (the frame and the emblem under the list don't move) */
static float g_fp_lo[16], g_fp_hi[16];
static void fp_range(u32 k, void *c)
{
    (void)c;
    float y = *(float *)(void *)kr_w(k + 0x24);
    for (u32 i = 0; i < g_fp_n; i++) if (g_fp_time[i] == KW(k)) { if (y < g_fp_lo[i]) g_fp_lo[i] = y; if (y > g_fp_hi[i]) g_fp_hi[i] = y; return; }
}
static void fp_squeeze(u32 k, void *c)
{
    (void)c;
    float *y = (float *)(void *)kr_w(k + 0x24);
    for (u32 i = 0; i < g_fp_n; i++)
        if (g_fp_time[i] == KW(k)) {
            float span = g_fp_hi[i] - g_fp_lo[i];
            if (span > FC_ROW_STEP * 2.0f) *y = g_fp_lo[i] + (*y - g_fp_lo[i]) * (span - FC_ROW_STEP) / span;
            return;
        }
}
static int kr_has_ev(u32 node, u32 id) { for (u32 e = 0; e < kr_ev_n(node) && e < KR_MAX; e++) if (KW(kr_ev(node, e)) == id) return 1; return 0; }
static int fc_patch_pause(void)
{
    u32 path[24];
    g_kr_fail = 0;
    int i_fr = kr_str_idx("FRIENDS_LIST");
    int d = kr_find(KW(0x0C), "FRIENDS_LIST", path, 0);
    if (i_fr < 0 || d < 3) return 1;
    u32 row = kr_row_of(path[d - 1]), pp[24];
    if (!row) return 2;
    int dl = kr_path_to(KW(0x0C), row, pp, 0);
    if (dl < 2) return 3;
    u32 list = pp[dl - 2], l = KW(list + 0x18), n = l ? KW(l) : 0, at = 0;
    while (at < n && KW(l + 4 + 4 * at) != row) at++;
    if (at == 0 || at + 1 >= n) return 4;
    u32 prev = KW(l + 4 + 4 * (at - 1)), next = KW(l + 4 + 4 * (at + 1)), size = next - row;
    if (next <= row || size > 0x2000 || !kr_has_ev(prev, 0x3EFu) || !kr_has_ev(next, 0x3EEu)) return 5;
    u32 name = kr_add_name("FREE_CAMERA"), neu = kr_alloc(size);
    if (g_kr_fail || !neu) return 6;
    memcpy(g_kr_b + neu, g_kr_b + row, size);
    g_kr_lo = row; g_kr_hi = next; g_kr_d = neu - row;
    kr_move_node(neu, (u32)i_fr, name, 0u);
    /* up / down: PLAYER SELECT <-> FREE CAMERA <-> FRIENDS LIST (the game skips rows that are off) */
    kr_set_prop(prev, 0x3EF, 0, 5, row, neu);
    kr_set_prop(row, 0x3EE, 0, 5, prev, neu);
    kr_set_prop(neu, 0x3EF, 0, 5, next, row);
    /* A: the click sound, then FC_VAR = 1 instead of opening the friends list */
    u32 ea, ek = kr_ev_with(neu, 0x3F2u, 0x3EBu, &ea);
    if (!ek) return 7;
    u32 ec = kr_ev_clone(ek, 0);
    if (!ec) return 8;
    kr_ev_own_props(ec);
    for (u32 j = 0; j < KW(ec + 4) && j < KR_MAX; j++) {
        if (KW(ec + 16 + 16 * j) != 0x3EBu) continue;
        u32 pl = kr_alloc(12), q1 = kr_alloc(12), q2 = kr_alloc(12);
        if (g_kr_fail || !pl || !q1 || !q2) return 9;
        KW(pl) = 2; KW(pl + 4) = q1; KW(pl + 8) = q2;
        KW(q1) = 9; KW(q1 + 4) = FC_VAR; KW(q1 + 8) = 0xFFFFFFFFu;
        KW(q2) = 1; KW(q2 + 4) = 1; KW(q2 + 8) = 1;
        KW(ec + 16 + 16 * j) = 0x2AF8u;
        KW(ec + 24 + 16 * j) = pl;
    }
    KW(KW(neu + 0x10) + 4 + 4 * ea) = ec;
    /* timelines: the row's own highlight timeline is copied; the layout timeline(s) get a track for the new row */
    u32 tl = KW(0x10), nt = KW(tl), hi = 0, lay = 0;
    if (nt > KR_MAX) return 10;
    u32 nl = kr_alloc(4 + 24 * (nt + 1));
    if (!nl) return 11;
    memcpy(g_kr_b + nl, g_kr_b + tl, 4 + 24 * nt);
    KW(nl) = nt + 1;
    for (u32 i = 0; i < nt; i++) {
        u32 t = nl + 4 + 24 * i, o = KW(t + 16), m = o ? KW(o) : 0, f = m ? KW(o + 4) : 0;
        if (m > 32) return 12;
        if (f > row && f < next && !hi) {
            u32 c = kr_alloc(4 + 4 * m), x = nl + 4 + 24 * nt;
            if (!c) return 13;
            KW(c) = m;
            for (u32 j = 0; j < m; j++) KW(c + 4 + 4 * j) = KW(o + 4 + 4 * j) + (neu - row);
            memcpy(g_kr_b + x, g_kr_b + t, 24);
            KW(x + 16) = c;
            kr_set_prop(neu, 0, 0x3FD, 1, i, nt);
            kr_set_prop(neu, 0, 0x3FC, 1, i, nt);
            hi = 1;
            continue;
        }
        u32 j = 0;
        while (j < m && KW(o + 4 + 4 * j) != row) j++;
        if (j >= m) continue;
        u32 dt = KW(t + 20), qq = KW(dt + 0x14), nq = qq ? KW(qq) : 0;
        if (nq != m || j + 1 >= m) return 14;
        u32 tr = KW(qq + 4 + 4 * j), tn = KW(qq + 4 + 4 * (j + 1));
        if (tn <= tr || tn - tr > 0x2000 || !kr_track_inside(tr, tn - tr)) return 15;
        u32 k = kr_track_clone(tr, tn - tr, nq);
        if (!k) return 16;
        g_fp_n = 0;
        kr_for_pos_keys(k, fp_note, 0);
        for (u32 x = 0; x < g_fp_n; x++) { g_fp_lo[x] = 1e9f; g_fp_hi[x] = -1e9f; }
        for (u32 x = 0; x < m; x++) {                              /* rows only (not the side ornaments) */
            u32 ob = KW(o + 4 + 4 * x);
            if (kr_has_ev(ob, 0x3EFu)) { kr_for_pos_keys(KW(qq + 4 + 4 * x), fp_shift, 0); kr_for_pos_keys(KW(qq + 4 + 4 * x), fp_range, 0); }
        }
        kr_for_pos_keys(k, fp_range, 0);
        for (u32 x = 0; x < m; x++) if (kr_has_ev(KW(o + 4 + 4 * x), 0x3EFu)) kr_for_pos_keys(KW(qq + 4 + 4 * x), fp_squeeze, 0);
        kr_for_pos_keys(k, fp_squeeze, 0);
        kr_list_add(t + 16, m, neu);
        kr_list_add(dt + 0x14, nq, k);
        lay++;
    }
    if (!hi || !lay) return 17;
    KW(0x10) = nl;
    kr_list_add(list + 0x18, n, neu);
    if (getenv("MKD_DBG_MENU")) printf("[freecam] pause row %x cloned to %x, %u layout key times, row below %x\n", row, neu, g_fp_n, next);
    return g_kr_fail ? 18 : 0;
}

/* PLAYER VS CPU (vscpu.inc.c): the "2" by player 2's cursor reads CPU (shim_kr_strings); its text object is made
 * smaller so the word fits the badge dot. b = the select screen (SXBX), nodes as in tools/menu/sset.py. */
static const float g_vc_dx = 17.0f, g_vc_dy = 3.0f; /* measured on screen: centres "CPU" on the dot */
static u32 vc_shrink_node(u8 *b, u32 sz, u32 o, u32 num, int depth)
{
    if (o + 0x20 > sz || depth > 40) return 0;
    u32 cnt = 0, tag = *(u32 *)(b + o);
    if (tag != 0x4F424A20u && tag != 0x47524F50u) return 0;         /* 'OBJ ' / 'GROP' */
    u32 c = *(u32 *)(b + o + 0x18);
    if (!c || c + 4 > sz) return 0;
    u32 nc = *(u32 *)(b + c);
    for (u32 i = 0; i < nc && c + 8 + 4 * i <= sz; i++) {
        u32 k = *(u32 *)(b + c + 4 + 4 * i);
        if (k + 0x30 > sz) continue;
        if (tag == 0x4F424A20u && *(u32 *)(b + k) == 0x47524F50u) { /* OBJ -> GROP -> TEXT 'NUM_02' */
            u32 gc = *(u32 *)(b + k + 0x18), xf = *(u32 *)(b + o + 0x14);
            if (gc && gc + 8 <= sz && *(u32 *)(b + gc) == 1u) {
                u32 t = *(u32 *)(b + gc + 4);
                if (t + 0x30 <= sz && *(u32 *)(b + t) == 0x54455854u && *(u32 *)(b + t + 16) == num && xf && xf + 80 <= sz) {
                    float *x = (float *)(b + xf);
                    x[3] *= 0.5f; x[4] *= 0.5f;          /* scale */
                    x[6] += g_vc_dx;
                    x[7] += g_vc_dy;
                    cnt++;
                    continue;
                }
            }
        }
        cnt += vc_shrink_node(b, sz, k, num, depth + 1);
    }
    return cnt;
}
static u32 vc_shrink_num(u8 *b, u32 sz, const char *label)
{
    if (sz < 0x20 || *(u32 *)b != 0x53584258u) return 0;
    u32 root = *(u32 *)(b + 0xC), st = *(u32 *)(b + 0x14), num = 0xFFFFFFFFu;
    if (st + 4 > sz) return 0;
    for (u32 i = 0, n = *(u32 *)(b + st); i < n && st + 8 + 4 * i <= sz; i++) {
        u32 so = *(u32 *)(b + st + 4 + 4 * i);
        if (so && so + 7 <= sz && !memcmp(b + so, label, 7)) { num = i; break; }
    }
    return num == 0xFFFFFFFFu ? 0 : vc_shrink_node(b, sz, root, num, 0);
}

static u32 shim_kr_screen(u32 grp, u32 sec, const char *name, u32 *len)
{
    u32 p = ((kr_item_fn)0x00023B30u)(grp, sec, name, len), n = len ? *len : 0;
    const u32 *h = (const u32 *)p;
    if (!p || n < 0x100 || h[0] != 0x53534554u || h[4] > 16) return p;
    if (getenv("MKD_DBG_MENU")) {                            /* test aid: which screen sets load when */
        printf("[menu] screen set loaded (frame %u):", g_bridge ? g_bridge->frame_seq : 0u);
        for (u32 i = 0; i < h[4]; i++) if (h[5 + i] && h[5 + i] < n) printf(" %s", (const char *)p + h[5 + i]);
        printf("\n");
    }
    u32 at = 0, op = 0, pm = 0;
    for (u32 i = 0; i < h[4]; i++) {
        u32 nm = h[5 + i];
        if (nm && nm < n && !strcmp((const char *)p + nm, "pause_main_xboxLive")) pm = ((const u32 *)(p + h[2]))[i];
        if (nm && nm < n && !strcmp((const char *)p + nm, "m_mode_select")) at = ((const u32 *)(p + h[2]))[i];
        if (nm && nm < n && !strcmp((const char *)p + nm, "op_options")) op = ((const u32 *)(p + h[2]))[i];
    }
    if (g_vc_on) {                                                  /* PLAYER VS CPU: smaller "CPU" on the select screens */
        int sel = 0;
        for (u32 i = 0; i < h[4]; i++) {
            u32 nm = h[5 + i];
            if (nm && nm < n && !strcmp((const char *)p + nm, "p_select")) sel = 1;
        }
        if (sel) {
            static u8 *buf; static u32 cap;
            if (!buf || cap < n) { cap = n; buf = game_alloc(cap, 32u); if (!buf) { cap = 0; return p; } }
            memcpy(buf, (const void *)p, n);
            u32 k = 0;
            for (u32 i = 0; i < h[4]; i++) {
                u32 ps = ((const u32 *)(p + h[2]))[i], pe = n;
                if (!ps || ps >= n) continue;
                for (u32 j = 0; j < h[4]; j++) {
                    u32 q = ((const u32 *)(p + h[2]))[j];
                    if (q > ps && q < pe) pe = q;
                }
                k += vc_shrink_num(buf + ps, pe - ps, "NUM_02");
                if (g_cc_on) k += vc_shrink_num(buf + ps, pe - ps, "NUM_01");
            }
            printf("[vscpu] select screens: %u CPU labels made smaller\n", k);
            if (k) return (u32)buf;
        }
    }
    if (pm && pm < n && *(const u32 *)(p + pm) == 0x53584258u) {   /* pause menu: + FREE CAMERA */
        static u8 *buf; static u32 cap;
        if (!buf || cap < n + 0x6000u) { cap = n + 0x6000u; buf = game_alloc(cap, 32u); if (!buf) { cap = 0; return p; } }
        memcpy(buf, (const void *)p, n);
        memset(buf + n, 0, cap - n);
        g_kr_b = buf + pm;
        g_kr_top = (n - pm + 15u) & ~15u;
        g_kr_end = cap - pm;
        int r = fc_patch_pause();
        if (r) { printf("[freecam] pause menu row not added (%d)\n", r); return p; }
        if (len) *len = pm + g_kr_top;
        return (u32)buf;
    }
    if (op && op < n && *(const u32 *)(p + op) == 0x53584258u) {
        static u8 *buf; static u32 cap;
        if (!buf || cap < n + 0x8000u) { cap = n + 0x8000u; buf = game_alloc(cap, 32u); if (!buf) { cap = 0; return p; } }
        memcpy(buf, (const void *)p, n);
        memset(buf + n, 0, cap - n);
        g_kr_b = buf + op;
        g_kr_top = (n - op + 15u) & ~15u;
        g_kr_end = cap - op;
        int g = gp_patch_gameplay();                             /* GAMEPLAY: + FATALITIES MENU */
        if (g) {
            printf("[cheats] FATALITIES MENU row not added (%d)\n", g);
            memcpy(buf, (const void *)p, n);
            memset(buf + n, 0, cap - n);
            g_kr_top = (n - op + 15u) & ~15u;
        }
        if (!g_ch_page) {                                        /* GAMEPLAY / AUDIO / VIDEO: the game's own pages */
            if (g) return p;
            if (len) *len = op + g_kr_top;
            return (u32)buf;
        }
        int r = ch_patch_options(g_ch_page);
        if (r) printf("[cheats] page %d not made (%d)\n", g_ch_page, r);
        else printf("[cheats] options screen opens as the %s page\n", g_ch_page == 2 ? "DISPLAY" : g_ch_page == 3 ? "EXTRAS" : g_ch_page == 4 ? "CONTROLLER" : "CHEATS");
        if (r) return p;
        if (len) *len = op + g_kr_top;
        return (u32)buf;
    }
    if (!at || at >= n || *(const u32 *)(p + at) != 0x53584258u) return p;
    if (!g_kr_buf || g_kr_cap < n + 0x10000u) {
        g_kr_cap = n + 0x10000u;
        g_kr_buf = game_alloc(g_kr_cap, 32u);
        if (!g_kr_buf) { g_kr_cap = 0; return p; }
    }
    memcpy(g_kr_buf, (const void *)p, n);
    memset(g_kr_buf + n, 0, g_kr_cap - n);
    g_kr_b = g_kr_buf + at;
    g_kr_top = (n - at + 15u) & ~15u;
    g_kr_end = g_kr_cap - at;
    int r = kr_patch_screen();
    printf(r ? "[kreate] main menu row not added (%d)\n" : "[kreate] main menu row added\n", r);
    if (r) return p;
    r = kr_patch_fatpractice();                                  /* the original nodes change only in its last step */
    printf(r ? "[fatpractice] KOMBAT submenu row not added (%d)\n" : "[fatpractice] KOMBAT submenu row added\n", r);
    g_kr_fail = 0;
    if (!r) {
        r = kr_patch_krow("arcade_submenu_FATALITY", "arcade_submenu_VSCPU", "vscpu_text", VC_MODE);
        printf(r ? "[vscpu] KOMBAT submenu row not added (%d)\n" : "[vscpu] KOMBAT submenu row added\n", r);
        g_kr_fail = 0;
        if (!r) {
            r = kr_patch_krow("arcade_submenu_VSCPU", "arcade_submenu_CVC", "cvc_text", CC_MODE);
            printf(r ? "[vscpu] CPU VS CPU row not added (%d)\n" : "[vscpu] CPU VS CPU row added\n", r);
            g_kr_fail = 0;
        }
    }
    r = kr_patch_quit();
    printf(r ? "[quit] main menu row not added (%d)\n" : "[quit] main menu row added\n", r);
    g_kr_fail = 0;
    r = kr_patch_cheats();
    printf(r ? "[cheats] GAME OPTIONS row not added (%d)\n" : "[cheats] GAME OPTIONS row added\n", r);
    g_kr_fail = 0;
    if (len) *len = at + g_kr_top;
    return (u32)g_kr_buf;
}

static u32 kr_put(u32 o, const char *s) { while (*s) g_kr_str[o++] = (u8)*s++; return o; }

static u32 kr_line(u32 o, const char *lang, u32 nl, const char *key, const char *text)
{
    static const char hx[] = "0123456789ABCDEF";
    memcpy(g_kr_str + o, lang, nl);                              /* "Strings/<language>/" */
    o = kr_put(kr_put(o + nl, key), "/");
    for (;; text++) {
        u8 c = (u8)*text;
        o = kr_put(o, "\\u00");
        g_kr_str[o++] = hx[c >> 4];
        g_kr_str[o++] = hx[c & 15];
        if (!c) break;
    }
    return kr_put(o, "\r\n");
}

static u32 shim_kr_strings(u32 grp, u32 sec, const char *name, u32 *len)
{
    u32 p = ((kr_item_fn)0x00023B30u)(grp, sec, name, len), n = len ? *len : 0;
    const char *s = (const char *)p;
    if (getenv("MKD_DBG_VSCPU")) printf("[vscpu] strings lookup %x %x %s len %u\n", grp, sec, name ? name : "-", n);
    if (!p || n < 64) return p;
    /* the main menu's texts (have konquest) or the options screens' (have DEATH_TRAPS); each gets its own copy */
    /* 4th: the select screen's "2" by player 2's cursor says CPU in PLAYER VS CPU (vscpu.inc.c) */
    static const char *keys[4] = { "/konquest/", "/DEATH_TRAPS/", "/FRIENDS_LIST/", "/NUM_02/" };   /* + NUM_01 in CPU VS CPU */
    static u8 *bufs[4]; static u32 caps[4];
    for (int f = 0; f < 4; f++) {
        if (f == 3 && !g_vc_on) continue;
        u32 kl = str_len_u(keys[f]), i = 0, b;
        while (i + kl < n && strncmp(s + i, keys[f], kl)) i++;
        if (i + kl >= n) continue;
        for (b = i; b && s[b - 1] != '\n'; b--) {}
        if (strncmp(s + b, "Strings/", 8) || i + 1 - b > 64) return p;
        if (!bufs[f] || caps[f] < n + 0x1000u) {
            caps[f] = n + 0x1000u;
            bufs[f] = game_alloc(caps[f], 16u);
            if (!bufs[f]) { caps[f] = 0; return p; }
        }
        g_kr_str = bufs[f];
        memcpy(g_kr_str, s, b);
        u32 o = b, ln = i + 1 - b;
        if (f == 0) {
            o = kr_line(o, s + b, ln, "kreate", "KREATE-A-FIGHTER");
            o = kr_line(o, s + b, ln, "kreate_text",
                        kr_unlocked() ? "Kreate a custom fighter" : "To use Kreate-A-Fighter import assets from Armageddon");
            o = kr_line(o, s + b, ln, "arcade_submenu_FATALITY", "FATALITY PRACTICE");
            o = kr_line(o, s + b, ln, "fatpractice_text", "Practice a fighter's fatalities");
            o = kr_line(o, s + b, ln, "arcade_submenu_VSCPU", "PLAYER VS CPU");
            o = kr_line(o, s + b, ln, "vscpu_text", "Pick your fighter, the computer's and the arena");
            o = kr_line(o, s + b, ln, "arcade_submenu_CVC", "CPU VS CPU");
            o = kr_line(o, s + b, ln, "cvc_text", "Pick two fighters and watch them fight");
            o = kr_line(o, s + b, ln, "quit", "QUIT");
            o = kr_line(o, s + b, ln, "quit_text", "Close the game");
        } else if (f == 2) {
            o = kr_line(o, s + b, ln, "FREE_CAMERA", "FREE CAMERA");
        } else if (f == 3) {                  /* every language's NUM_02 line is replaced (an extra line is not used) */
            u32 r = b, cnt = 0;
            while (r < n) {
                u32 e = r;
                while (e < n && s[e] != '\n') e++;
                if (e < n) e++;
                u32 k = r;
                while (k + kl <= e && strncmp(s + k, keys[f], kl)) k++;
                u32 k1 = r;
                while (g_cc_on && k1 + 8u <= e && strncmp(s + k1, "/NUM_01/", 8)) k1++;
                if (k + kl <= e && !strncmp(s + r, "Strings/", 8) && k + 1 - r <= 64) {
                    o = kr_line(o, s + r, k + 1 - r, "NUM_02", "CPU");
                    cnt++;
                } else if (g_cc_on && k1 + 8u <= e && !strncmp(s + r, "Strings/", 8) && k1 + 1 - r <= 64) {
                    o = kr_line(o, s + r, k1 + 1 - r, "NUM_01", "CPU");
                    cnt++;
                } else {
                    memcpy(g_kr_str + o, s + r, e - r);
                    o += e - r;
                }
                r = e;
            }
            printf("[vscpu] select screen strings: NUM_02 = CPU (%u lines)\n", cnt);
            *len = o;
            return (u32)g_kr_str;
        } else {
            o = kr_line(o, s + b, ln, "DISP_ASPECT", "ASPECT RATIO");
            o = kr_line(o, s + b, ln, "DISP_RES", "RESOLUTION");
            o = kr_line(o, s + b, ln, "DISP_MODE", "SCREEN MODE");
            o = kr_line(o, s + b, ln, "CHEAT_UNLOCK", "UNLOCK EVERYTHING");
            o = kr_line(o, s + b, ln, "CHEAT_NPCS", "UNLOCK NPCS");
            o = kr_line(o, s + b, ln, "FATALITY_MENU", "FATALITIES MENU");
            o = kr_line(o, s + b, ln, "CHEAT_AUTOFAT", "AUTO FATALITIES");
            o = kr_line(o, s + b, ln, "CHEAT_FPS", "FPS DISPLAY");
        }
        o = kr_line(o, s + b, ln, "option_submenu_cheats", "CHEATS");
        o = kr_line(o, s + b, ln, "option_submenu_display", "DISPLAY");
        o = kr_line(o, s + b, ln, "option_submenu_extras", "EXTRAS");
        o = kr_line(o, s + b, ln, "CTL_TITLE", "CONTROLLER");
        o = kr_line(o, s + b, ln, "CTL_P1", "PLAYER 1");
        o = kr_line(o, s + b, ln, "CTL_P2", "PLAYER 2");
        o = kr_line(o, s + b, ln, "CTL_BTN", "BUTTON ICONS");
        o = kr_line(o, s + b, ln, "EXTRA_DUMPTEX", "DUMP TEXTURES");
        o = kr_line(o, s + b, ln, "EXTRA_SKIP", "SKIP INTRO");
        o = kr_line(o, s + b, ln, "EXTRA_LOGSND", "LOG SOUNDS");
        memcpy(g_kr_str + o, s + b, n - b);
        *len = o + n - b;
        return (u32)g_kr_str;
    }
    return p;
}

static void apply_kreate_menu(void)
{
    static const struct { u32 at; void *to; } c[] = {{0x0014C760u, shim_kr_strings}, {0x0014C799u, shim_kr_screen}};
    for (int i = 0; i < 2; i++)
        if (*(u8 *)c[i].at != 0xE8 || c[i].at + 5 + *(i32 *)(c[i].at + 1) != 0x00023B30u) {
            printf("[kreate] unexpected code at %08x, main menu left alone\n", c[i].at);
            return;
        }
    for (int i = 0; i < 2; i++) *(i32 *)(c[i].at + 1) = (i32)((u32)c[i].to - (c[i].at + 5));
}
