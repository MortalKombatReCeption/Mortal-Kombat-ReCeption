/* Mod code/data patches (#included by recomp_host.c, after patch_jmp).
 *
 * mkd_pc exports MKD_MOD_PATCHES = newline-separated .ini paths, winning mod first.
 * File format (see MODDING_REFERENCE.md):
 *
 *   [Faster walk]                      ; a group: all lines check out, or none are applied
 *   0x0012ABCD: 74 05 -> EB 05         ; address: original bytes -> new bytes (same length)
 *   0x003810C0 f32: 1.0 -> 1.5         ; 32-bit float
 *   0x00601E60 u32: 0x0000FFFF -> 0xFFFFFFFF
 *
 * Every original byte is compared with memory first. A mismatch means a different game
 * version, an earlier (higher priority) mod already changed the bytes, or the port itself
 * hooks that spot; the whole group is skipped and the log says why. Port hook sites are
 * recorded by patch_jmp() in g_hook_sites. */

#define MP_MAX_EDITS 256
#define MP_MAX_BYTES 64

typedef struct {
    u32 addr;
    u32 len;
    u8  orig[MP_MAX_BYTES];
    u8  repl[MP_MAX_BYTES];
} MpEdit;

static MpEdit g_mp_edits[MP_MAX_EDITS];
static char   g_mp_buf[256 * 1024];
static u32    g_mp_img_lo, g_mp_img_hi;
static u32    g_mp_applied, g_mp_rejected;

static int mp_is_space(char c) { return c == ' ' || c == '\t' || c == '\r'; }
static int mp_hexval(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static const char *mp_skip(const char *p) { while (mp_is_space(*p)) p++; return p; }

static const char *mp_parse_u32(const char *p, u32 *out, int *ok) {
    p = mp_skip(p);
    u32 v = 0; int n = 0;
    if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) {
        p += 2;
        while (mp_hexval(*p) >= 0) { v = (v << 4) | (u32)mp_hexval(*p); p++; n++; }
    } else {
        int neg = 0;
        if (*p == '-') { neg = 1; p++; }
        while (*p >= '0' && *p <= '9') { v = v * 10u + (u32)(*p - '0'); p++; n++; }
        if (neg) v = (u32)(-(i32)v);
    }
    *ok = n > 0;
    *out = v;
    return p;
}

static const char *mp_parse_f32(const char *p, float *out, int *ok) {
    p = mp_skip(p);
    double v = 0.0, sign = 1.0;
    int n = 0;
    if (*p == '-') { sign = -1.0; p++; } else if (*p == '+') p++;
    while (*p >= '0' && *p <= '9') { v = v * 10.0 + (*p - '0'); p++; n++; }
    if (*p == '.') {
        p++;
        double f = 0.1;
        while (*p >= '0' && *p <= '9') { v += (*p - '0') * f; f *= 0.1; p++; n++; }
    }
    if (n && (*p == 'e' || *p == 'E')) {
        p++;
        int es = 1, e = 0;
        if (*p == '-') { es = -1; p++; } else if (*p == '+') p++;
        while (*p >= '0' && *p <= '9') { e = e * 10 + (*p - '0'); p++; }
        while (e-- > 0) v = es > 0 ? v * 10.0 : v / 10.0;
    }
    if (*p == 'f' || *p == 'F') p++;
    *ok = n > 0;
    *out = (float)(v * sign);
    return p;
}

/* Hex byte list until "->" or end of line. */
static const char *mp_parse_bytes(const char *p, u8 *out, u32 *len, int *ok) {
    *len = 0; *ok = 1;
    for (;;) {
        p = mp_skip(p);
        if (!*p || *p == '\n' || *p == ';' || *p == '#' || (p[0] == '-' && p[1] == '>')) break;
        if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) p += 2;
        int h = mp_hexval(p[0]), l = mp_hexval(p[1]);
        if (h < 0 || l < 0 || *len >= MP_MAX_BYTES) { *ok = 0; return p; }
        out[(*len)++] = (u8)((h << 4) | l);
        p += 2;
        if (*p == ',') p++;
    }
    if (*len == 0) *ok = 0;
    return p;
}

static void mp_log_line(const char *file, u32 line, const char *msg) {
    const char *base = file;
    for (const char *c = file; *c; c++) if (*c == '/') base = c + 1;
    printf("[mods] patch %s line %u: %s\n", base, line, msg);
}

static const char *mp_hook_at(u32 addr, u32 len) {
    for (u32 i = 0; i < g_n_hook_sites; i++) {
        u32 h = g_hook_sites[i];
        if (addr < h + 5u && h < addr + len) return "port hook";
    }
    return 0;
}

static void mp_apply_group(const char *file, const char *group, u32 n) {
    if (!n) return;
    for (u32 i = 0; i < n; i++) {
        MpEdit *e = &g_mp_edits[i];
        if (e->addr < g_mp_img_lo || e->addr + e->len > g_mp_img_hi || e->addr + e->len < e->addr) {
            printf("[mods] patch %s [%s]: %08X is outside the game image, group skipped\n", file, group, e->addr);
            g_mp_rejected++;
            return;
        }
        if (memcmp((const void *)e->addr, e->orig, e->len) != 0) {
            const char *why = mp_hook_at(e->addr, e->len) ? "the port hooks this address"
                                                          : "different game version, or a higher-priority mod already patched it";
            printf("[mods] patch %s [%s]: original bytes at %08X don't match (%s), group skipped\n",
                   file, group, e->addr, why);
            printf("[mods]   expected:");
            for (u32 b = 0; b < e->len && b < 16; b++) printf(" %02X", e->orig[b]);
            printf("\n[mods]   found:   ");
            for (u32 b = 0; b < e->len && b < 16; b++) printf(" %02X", ((const u8 *)e->addr)[b]);
            printf("\n");
            g_mp_rejected++;
            return;
        }
    }
    for (u32 i = 0; i < n; i++) memcpy((void *)g_mp_edits[i].addr, g_mp_edits[i].repl, g_mp_edits[i].len);
    printf("[mods] patch %s [%s]: applied %u edit(s)\n", file, group, n);
    g_mp_applied++;
}

static void mp_apply_file(const char *path) {
    int fd = open(path, 0 /* O_RDONLY */);
    if (fd < 0) { printf("[mods] can't open patch %s\n", path); return; }
    int got = read(fd, g_mp_buf, sizeof(g_mp_buf) - 1);
    close(fd);
    if (got <= 0) return;
    g_mp_buf[got] = 0;

    const char *fname = path;
    for (const char *c = path; *c; c++) if (*c == '/') fname = c + 1;
    char group[96];
    str_copy_lim(group, sizeof(group), "patch");
    u32 n = 0, line = 0;
    int bad_group = 0;
    const char *p = g_mp_buf;
    while (*p) {
        line++;
        const char *s = mp_skip(p);
        const char *eol = s;
        while (*eol && *eol != '\n') eol++;
        if (*s == '[') {
            if (bad_group) { printf("[mods] patch %s [%s]: has errors, group skipped\n", fname, group); g_mp_rejected++; }
            else mp_apply_group(fname, group, n);
            n = 0; bad_group = 0;
            u32 k = 0;
            s++;
            while (s < eol && *s != ']' && k + 1 < sizeof(group)) group[k++] = *s++;
            group[k] = 0;
        } else if (*s && *s != '\n' && *s != ';' && *s != '#' &&
                   (mp_hexval(*s) >= 0)) {
            int ok = 0;
            u32 addr;
            const char *q = mp_parse_u32(s, &addr, &ok);
            if (!ok) { mp_log_line(fname, line, "bad address"); bad_group = 1; goto next; }
            q = mp_skip(q);
            int kind = 0; /* 0 bytes, 1 u32, 2 f32 */
            if ((q[0] == 'u' || q[0] == 'U') && q[1] == '3' && q[2] == '2') { kind = 1; q += 3; }
            else if ((q[0] == 'f' || q[0] == 'F') && q[1] == '3' && q[2] == '2') { kind = 2; q += 3; }
            q = mp_skip(q);
            if (*q != ':' && *q != '=') { mp_log_line(fname, line, "expected ':' after the address"); bad_group = 1; goto next; }
            q++;
            if (n >= MP_MAX_EDITS) { mp_log_line(fname, line, "too many edits in one group"); bad_group = 1; goto next; }
            MpEdit *e = &g_mp_edits[n];
            e->addr = addr;
            if (kind == 0) {
                u32 l2 = 0;
                q = mp_parse_bytes(q, e->orig, &e->len, &ok);
                if (ok) { q = mp_skip(q); ok = (q[0] == '-' && q[1] == '>'); q += 2; }
                if (ok) q = mp_parse_bytes(q, e->repl, &l2, &ok);
                if (!ok) { mp_log_line(fname, line, "expected: <hex bytes> -> <hex bytes>"); bad_group = 1; goto next; }
                if (l2 != e->len) { mp_log_line(fname, line, "original and new byte counts differ (pad with 90 = NOP)"); bad_group = 1; goto next; }
            } else {
                u32 a = 0, b = 0;
                if (kind == 1) {
                    q = mp_parse_u32(q, &a, &ok);
                    if (ok) { q = mp_skip(q); ok = (q[0] == '-' && q[1] == '>'); q += 2; }
                    if (ok) q = mp_parse_u32(q, &b, &ok);
                } else {
                    float fa = 0, fb = 0;
                    q = mp_parse_f32(q, &fa, &ok);
                    if (ok) { q = mp_skip(q); ok = (q[0] == '-' && q[1] == '>'); q += 2; }
                    if (ok) q = mp_parse_f32(q, &fb, &ok);
                    memcpy(&a, &fa, 4); memcpy(&b, &fb, 4);
                }
                if (!ok) { mp_log_line(fname, line, kind == 1 ? "expected: u32: <old> -> <new>" : "expected: f32: <old> -> <new>"); bad_group = 1; goto next; }
                e->len = 4;
                memcpy(e->orig, &a, 4);
                memcpy(e->repl, &b, 4);
            }
            n++;
        } else if (*s && *s != '\n' && *s != ';' && *s != '#') {
            /* key = value lines (name=, description=) are informational */
        }
    next:
        p = *eol ? eol + 1 : eol;
    }
    if (bad_group) { printf("[mods] patch %s [%s]: has errors, group skipped\n", fname, group); g_mp_rejected++; }
    else mp_apply_group(fname, group, n);
}

static void apply_mod_patches(u32 img_lo, u32 img_hi) {
    const char *e = getenv("MKD_MOD_PATCHES");
    if (!e || !*e) return;
    g_mp_img_lo = img_lo;
    g_mp_img_hi = img_hi;
    char path[512];
    while (*e) {
        u32 n = 0;
        while (e[n] && e[n] != '\n') n++;
        if (n > 0 && n < sizeof(path)) {
            memcpy(path, e, n);
            path[n] = 0;
            mp_apply_file(path);
        }
        e += n;
        while (*e == '\n') e++;
    }
    printf("[mods] patches: %u group(s) applied, %u skipped\n", g_mp_applied, g_mp_rejected);
}
