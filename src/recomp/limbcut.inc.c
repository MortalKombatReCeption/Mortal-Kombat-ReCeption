/* Severed limbs of MKDA bodies (#included by recomp_host.c before decode_3d_vertex).
 *
 * Deception places each severed limb's mesh by the limb number in its MATERIAL id
 * (FUN_001CF5A0: (id & 0xBFF) / 10 - 1 -> matrix dismember_state + limb * 64, object +0x80, severed bits
 * at +0x780), so its fighters are modelled as one mesh per limb. MKDA bodies (one skeleton tree, materials
 * across the whole body) are not: their severed limbs were animated but stayed where the body is.
 * After the game's palette upload the owner of every bone is looked up here (a severed limb object took the
 * bone's matrix pointer, +0x40) and its matrix is moved into the owner's space. Then the draw call
 *  - skins each vertex only with the piece most of its weight belongs to,
 *  - closes triangles across the cut at the joint, for both pieces (DA shrank the hidden bones to a point). */
#define LC_MAXPAL 64
static struct {
    int on, n;
    signed char grp[LC_MAXPAL];          /* palette entry -> limb number, -1 = the body */
    float tip[15][2][3];                 /* per severed limb: the cut joint as seen from the limb / from the body */
    u32 have;                            /* severed limbs with tips */
} g_lc;

static void orig_1cf5a0(u32 atomic, u32 mesh, u32 out) ASM_NAME(orig_1cf5a0);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_1cf5a0:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "and esp, 0xfffffff0\n"
    XJMP("0x001cf5a6")
    ".att_syntax prefix\n"
);

static int lc_inv(const float *m, float *o)              /* affine, row vectors */
{
    float a = m[0], b = m[1], c = m[2], d = m[4], e = m[5], f = m[6], g = m[8], h = m[9], i = m[10];
    float D = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
    if (D < 1e-9f && D > -1e-9f) return 0;
    D = 1.0f / D;
    o[0] = (e * i - f * h) * D; o[1] = (c * h - b * i) * D; o[2]  = (b * f - c * e) * D;
    o[4] = (f * g - d * i) * D; o[5] = (a * i - c * g) * D; o[6]  = (c * d - a * f) * D;
    o[8] = (d * h - e * g) * D; o[9] = (b * g - a * h) * D; o[10] = (a * e - b * d) * D;
    for (int k = 0; k < 3; k++) o[12 + k] = -(m[12] * o[k] + m[13] * o[4 + k] + m[14] * o[8 + k]);
    return 1;
}
static void lc_mul(const float *a, const float *b, float *o)
{
    for (int r = 0; r < 16; r += 4)
        for (int c = 0; c < 3; c++)
            o[r + c] = a[r] * b[c] + a[r + 1] * b[4 + c] + a[r + 2] * b[8 + c] + (r == 12 ? b[12 + c] : 0.0f);
}
static u32 lc_limb(u32 fighter, int i)
{
    u32 l = *(u32 *)(fighter + 0x124u + 8u * (u32)i);
    return l && *(u32 *)(l + 4u) == *(u32 *)(fighter + 0x128u + 8u * (u32)i) ? l : 0u;
}

static int g_lc_dbg = -1;
#define LC_OUT(why) do { static int c; if (g_lc_dbg > 0 && c < 3) { c++; dprintf(2, "[limbcut] skip %s obj %08X (P1 %08X P2 %08X)\n", why, obj, *(u32 *)0x0062101Cu, *(u32 *)0x00621088u); } return; } while (0)

static void shim_1cf5a0(u32 atomic, u32 mesh, u32 out)
{
    static const signed char parent[26] = { -1, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 9, 12, 13, 14, 15, 17, 18, 19, 20, 21, 22, 23 };
    rs_light_pose(atomic);
    orig_1cf5a0(atomic, mesh, out);
    kb_capture(atomic);
    g_lc.on = 0;
    g_kham = 0;
    g_led_skel = 0u;
    {                                                    /* Cyrax's chest display: frame swap in shim_rw_settex */
        u32 mt = *(u32 *)(mesh + 0x10u), tt = mt ? *(u32 *)mt : 0u, ob = *(u32 *)(atomic + *(u32 *)0x003F5DFCu + 8u);
        const char *q = tt ? (const char *)(tt + 0x10u) : "";
        if (ob && (!strcmp(q, "cyrax_anim_01") || !strcmp(q, "ap_cyrax_anim_01"))) g_led_skel = *(u32 *)(ob + 0x1Cu);
    }
    {                                                    /* Khameleon's parts, by texture name (RwTexture +0x10) */
        u32 mat = *(u32 *)(mesh + 0x10u), t = mat ? *(u32 *)mat : 0u;
        if (t && *(u32 *)(t + 0x10u) == 0x6D61686Bu) {   /* "kham" */
            u32 n = *(u32 *)(t + 0x14u);
            g_kham = n == 0x696B735Fu ? 1 : n == 0x6172675Fu ? 2 : n == 0x6D696C5Fu ? 3 : n == 0x6579655Fu ? 4 : 0;       /* "_ski(n)" / "_gra(d)" / "_lim(bs)" / "_eye" */
        }
        else if (t && *(u32 *)(t + 0x10u) == 0x6D616863u && *(u32 *)(t + 0x14u) == 0x6172675Fu)
            g_kham = 2;                                  /* "cham_gra(d)": the male Chameleon's colour layer */
        else if (t && *(u32 *)(t + 0x10u) == 0x5F657965u && *(u32 *)(t + 0x14u) == 0x64617267u && !*(u8 *)(t + 0x18u))
            g_kham = 4;                                  /* "eye_grad": his eyes (no Deception texture has the name) */
        else if (t && *(u32 *)(t + 0x10u) == 0x6B736863u && !*(u8 *)(t + 0x14u))
            g_kham = 1;                                  /* "chsk": his skin, see-through (tools/mka/chameleon.py renames it) */
        else if (t && *(u32 *)(t + 0x10u) == 0x6C5F6472u && *(u32 *)(t + 0x14u) == 0x74686769u)
            g_kham = 5;                                  /* "rd_light": the lightning on MKDA Raiden's body (tools/mkda/raiden_light.py) */
        else if (t) {                                    /* the pulse blades of Armageddon's Cyrax / Sektor: shell and core */
            const char *q = (const char *)(t + 0x10u);
            if (!strcmp(q, "cyblade_scrolling") || !strcmp(q, "blade_scrolling")) g_kham = 7;
            else if (!strcmp(q, "da_cyrax_saber1")) g_kham = 8;                       /* DA Cyrax's blade (tools/mkda/cyrax_moves.py glow) */

            else if ((!strcmp(q, "cyblade") || !strcmp(q, "pulseblade2")) && *(float *)(mat + 0x10u) > 0.9f) g_kham = 6;   /* self-lit; the handle (specular 0.02) is not */
        }
    }
    if (g_lc_dbg < 0) g_lc_dbg = getenv("MKD_DBG_LIMBCUT") != 0;
    u32 obj = *(u32 *)(atomic + *(u32 *)0x003F5DFCu + 8u), f, limb[15];
    if (!obj) return;
    /* obj = the mesh object (+0x1C skeleton object, +0x80 dismember state, 0 until something is cut off) */
    u32 dm = *(u32 *)(obj + 0x80u), skel = *(u32 *)(obj + 0x1Cu);
    if (!dm || !skel) return;
    if (skel == *(u32 *)0x00621020u) f = *(u32 *)0x0062101Cu;
    else if (skel == *(u32 *)0x0062108Cu) f = *(u32 *)0x00621088u;
    else LC_OUT("player");
    u32 *bones = *(u32 **)(skel + 0x48u), nb = *(u32 *)(skel + 0x4Cu);
    if (!f || !dm || !bones || *(u32 *)(skel + 0x50u) >= nb) LC_OUT("fields");
    u32 root = bones[*(u32 *)(skel + 0x50u)];
    if (!root || *(u32 *)(root + 0x78u)) LC_OUT("trees");         /* Deception's own skeletons: several trees */
    int any = 0;
    for (int i = 0; i < 15; i++) { limb[i] = lc_limb(f, i); any |= limb[i] != 0; }
    if (!any) LC_OUT("limbs");
    u32 hier = *(u32 *)(atomic + *(u32 *)0x00482C34u);
    const u32 *ext = *(u32 **)(*(u32 *)(mesh + 0x10u) + 0x1Cu + *(u32 *)0x003F5E04u);
    if (!hier || !ext || !ext[0] || !ext[1] || ext[1] > LC_MAXPAL) LC_OUT("palette");
    u32 mats = *(u32 *)(hier + 8u), nodes = *(u32 *)(hier + 4u);
    const u32 *list = (const u32 *)ext[2];
    const float *inv = (const float *)((u32 (*)(u32))0x00216800u)(((u32 (*)(u32))0x00216780u)(*(u32 *)(atomic + 0x18u)));
    if (!mats || !inv || nodes > 160u) LC_OUT("mats");
    signed char own[160];
    memset(own, -1, sizeof own);
    for (int i = 0; i < 15; i++) {
        if (!limb[i]) continue;
        u32 *lb = *(u32 **)(limb[i] + 0x48u), ln = *(u32 *)(limb[i] + 0x4Cu);
        for (u32 k = 0; lb && k < ln; k++) {
            u32 m = lb[k] ? *(u32 *)(lb[k] + 0x40u) : 0u;
            if (m >= mats && m < mats + nodes * 64u) own[(m - mats) / 64u] = (signed char)i;
        }
    }
    const float *body = ((const float *(*)(u32))0x001F92D0u)(*(u32 *)(atomic + 4u));
    float ib[16], d[16][16];                             /* d[i + 1]: space of piece i -> space of this draw */
    if (!lc_inv(g_fighter_world, ib)) LC_OUT("world");
    lc_mul(body, ib, d[0]);
    for (int i = 0; i < 15; i++) if (limb[i]) lc_mul((const float *)(dm + (u32)i * 64u), ib, d[i + 1]);
    g_lc.n = (int)ext[1];
    for (int i = 0; i < g_lc.n; i++) {
        int g = list[i] < nodes ? own[list[i]] : -1;
        float *bm = (float *)0x002F6FB0u + (21 + 3 * i) * 4, o[12];
        const float *D = d[g + 1];
        g_lc.grp[i] = (signed char)g;
        for (int r = 0; r < 3; r++)
            for (int c = 0; c < 4; c++)
                o[4 * r + c] = D[r] * bm[c] + D[4 + r] * bm[4 + c] + D[8 + r] * bm[8 + c] + (c == 3 ? D[12 + r] : 0.0f);
        memcpy(bm, o, sizeof o);
    }
    /* the joints at the cuts */
    g_lc.have = 0;
    for (int i = 0; i < 15; i++) {
        if (!limb[i]) continue;
        u32 slot = ((const u32 *)0x003F5A6Cu)[i];
        int nd[2] = { -1, -1 };                          /* node of the limb's root bone, of the bone it hung on */
        for (int s = 0; s < 2; s++) {
            int want = s ? (slot < 26u ? parent[slot] : -1) : (int)slot;
            if (want < 0 || (u32)want >= nb) continue;
            for (int k = -1; k < 15 && nd[s] < 0; k++) {
                u32 o = k < 0 ? skel : limb[k], b = o ? (*(u32 **)(o + 0x48u))[want] : 0u, m = b ? *(u32 *)(b + 0x40u) : 0u;
                if (m >= mats && m < mats + nodes * 64u) nd[s] = (int)((m - mats) / 64u);
            }
        }
        if (nd[0] < 0) continue;
        if (nd[1] < 0) nd[1] = nd[0];
        float bind[16], t[16], w[16];
        if (!lc_inv(inv + 16 * nd[0], bind)) continue;   /* row 3 = the joint in the bind pose */
        for (int s = 0; s < 2; s++) {
            lc_mul(inv + 16 * nd[s], (const float *)mats + 16 * nd[s], t);
            lc_mul(t, d[own[nd[s]] + 1], w);
            for (int k = 0; k < 3; k++)
                g_lc.tip[i][s][k] = bind[12] * w[k] + bind[13] * w[4 + k] + bind[14] * w[8 + k] + w[12 + k];
        }
        g_lc.have |= 1u << i;
    }
    g_lc.on = 1;
    static int cnt;
    if (g_lc_dbg > 0 && cnt++ % 400 == 0) {
        int c = 0;
        for (int i = 0; i < g_lc.n; i++) c += g_lc.grp[i] >= 0;
        dprintf(2, "[limbcut] obj %08X pal %d severed %d have %X d14 %d,%d,%d mm\n", obj, g_lc.n, c, g_lc.have,
                (int)(1000 * d[15][12]), (int)(1000 * d[15][13]), (int)(1000 * d[15][14]));
    }
}

/* the piece a stride-86 vertex goes with */
static int lc_vert_group(const u8 *vp)
{
    float w[3], best = -1.0f;
    int16_t b[3];
    int g = -1;
    memcpy(w, vp + 12, 12); memcpy(b, vp + 24, 6);
    for (int i = 0; i < 3; i++) {
        if (w[i] <= 0.0001f || b[i] < 0 || b[i] / 3 >= g_lc.n) continue;
        float s = 0.0f;
        int gi = g_lc.grp[b[i] / 3];
        for (int j = 0; j < 3; j++) if (w[j] > 0.0001f && b[j] >= 0 && b[j] / 3 < g_lc.n && g_lc.grp[b[j] / 3] == gi) s += w[j];
        if (s > best) { best = s; g = gi; }
    }
    return g;
}

/* strip / list -> triangle list with the cut closed. dst = the draw's decoded vertices (room for more after them),
 * returns the index count, or -1 when there is no room (draw as it is) */
static int lc_cut(u32 prim, const u16 *ix, u32 icnt, u32 min_v, const u8 *vb, u32 stride, MkdVert3D *dst, u32 *vcnt, u32 vroom, u16 *dix, u32 iroom)
{
    u32 n = 0, nv = *vcnt, step = prim == 4u ? 1u : 3u;
    for (u32 i = 0; i + 2u < icnt; i += step) {
        u32 t[3] = { ix[i], ix[i + 1u], ix[i + 2u] };
        if (prim == 4u && (i & 1u)) { u32 x = t[0]; t[0] = t[1]; t[1] = x; }
        if (t[0] == t[1] || t[1] == t[2] || t[0] == t[2]) continue;
        int g[3];
        for (int k = 0; k < 3; k++) g[k] = lc_vert_group(vb + t[k] * stride);
        if (n + 6u > iroom) return -1;
        if (g[0] == g[1] && g[1] == g[2]) {
            for (int k = 0; k < 3; k++) dix[n++] = (u16)(t[k] - min_v);
            continue;
        }
        for (int k = 0; k < 3; k++) {                    /* a pair of corners in one piece + the joint */
            int a = k, b = (k + 1) % 3, c = (k + 2) % 3;
            if (g[a] != g[b]) continue;
            /* which limb was cut off here, and is this pair on its side? */
            int side = 0, x = g[a];
            if (x < 0 || (g[c] >= 0 && *(u32 *)(0x003F5A6Cu + 4u * (u32)g[c]) > *(u32 *)(0x003F5A6Cu + 4u * (u32)x))) { side = 1; x = g[c]; }
            if (x < 0 || !(g_lc.have & (1u << x)) || nv >= vroom || nv >= 65535u) break;
            dst[nv] = dst[t[c] - min_v];
            dst[nv].x = g_lc.tip[x][side][0]; dst[nv].y = g_lc.tip[x][side][1]; dst[nv].z = g_lc.tip[x][side][2];
            dix[n++] = (u16)(t[a] - min_v); dix[n++] = (u16)(t[b] - min_v); dix[n++] = (u16)nv++;
            break;
        }
    }
    *vcnt = nv;
    return (int)n;
}

/* Hara-kiri (0x773F0..) of a fighter without a fatality table (the stock MKDA fighters): do nothing instead of
 * reading through NULL, as the game does for an empty record */
void harakiri_stub(void) ASM_NAME(harakiri_stub);
__asm__(
    ".intel_syntax noprefix\n"
    "harakiri_stub:\n"
    "mov eax, dword ptr [edx + 0x84]\n"
    "test eax, eax\n"
    "jz 1f\n"
    XJMP("0x00077440")
    "1: " XJMP("0x00077605")
    ".att_syntax prefix\n"
);
