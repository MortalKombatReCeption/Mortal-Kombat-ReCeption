/* Fighter floor shadows (Dec 27 2026).
 *
 * The Xbox draws each fighter's shadow like this (FUN_001B5520, PIX markers "Shadow Rendering" /
 * "Shadow PostProcessing"): an orthographic RW camera (0x472418) looking along the shadow light direction
 * (0x4723F0) draws the fighter's stride-22 REFLECT mesh into a 256x256 render target, two Im2D passes shrink
 * and blur it into the fighter's own 128x128 texture, and the SHADOWBOX model (fighter +0x43C, placed on the
 * floor below him along the light) is drawn with that texture, blend ZERO x INVSRCALPHA (darkens the floor).
 * We drop every off-screen render-target draw, so that texture stayed empty and no shadow showed.
 *
 * Here the silhouette triangles are kept in world space, the chain of copies between render targets is
 * followed by surface data address, and when the shadow box is drawn with a texture that holds a silhouette
 * the CPU rasterises it straight into that texture's memory: each silhouette point is moved along the light
 * onto the box's plane and mapped through the box's own floor -> UV mapping (fitted from its vertices), so
 * no camera conventions are needed. MKD_NO_SHADOWS=1 = old behaviour, MKD_DBG_SHADOW=1 logs. */

#define SH_SETS 8
#define SH_MAXT 4096
#define SH_MAP  16
typedef struct { u32 n, frame, done_data; float t[SH_MAXT][3][3]; } ShSet;
static ShSet g_sh_set[SH_SETS];
static int g_sh_next;
static struct { u32 data; int set; } g_sh_map[SH_MAP];
static u32 g_sh_dirty[4];                     /* texture data addresses rewritten this frame (skip the upload cache) */

static int sh_on(void)
{
    static int on = -1;
    if (on < 0) on = getenv("MKD_NO_SHADOWS") == 0;
    return on;
}
static int sh_dbg(void) { static int d = -1; if (d < 0) d = getenv("MKD_DBG_SHADOW") != 0; return d; }

static int sh_find(u32 data)
{
    for (int i = 0; i < SH_MAP; i++) if (g_sh_map[i].data == data) return i;
    return -1;
}
static void sh_set_map(u32 data, int set)
{
    int i = sh_find(data);
    if (i < 0) {
        if (set < 0) return;
        for (i = 0; i < SH_MAP && g_sh_map[i].data; i++) {}
        if (i == SH_MAP) i = 0;
        g_sh_map[i].data = data;
    }
    g_sh_map[i].set = set;
}
static u32 sh_rt_data(void)
{
    u32 rt = *(u32 *)(0x002f8070u + 0x1a04u);
    return rt ? *(u32 *)(rt + 4) : 0;
}

/* Clear of an off-screen target: whatever it held is gone. */
static void sh_clear(void)
{
    if (sh_on()) sh_set_map(sh_rt_data(), -1);
}

/* Im2D pass into an off-screen target: it now holds what its source texture held (or nothing). */
static void sh_im2d(u32 raster)
{
    if (!sh_on()) return;
    u32 dst = sh_rt_data(), src = 0;
    if (raster) { u32 d3d = *(u32 *)(raster + *(u32 *)0x00622BDCu); if (d3d) src = *(u32 *)(d3d + 4); }
    int i = src ? sh_find(src) : -1;
    sh_set_map(dst, i >= 0 ? g_sh_map[i].set : -1);
}

/* Silhouette draw (stride-22 REFLECT mesh into the shadow target): keep its triangles in world space. */
static void sh_silhouette(u32 prim, const u16 *ix, u32 icnt, u32 vdat)
{
    if (!sh_on() || !vdat || !g_bridge) return;
    u32 dst = sh_rt_data();
    int m = sh_find(dst), s;
    if (m < 0 || g_sh_map[m].set < 0) {
        s = g_sh_next; g_sh_next = (g_sh_next + 1) % SH_SETS;
        g_sh_set[s].n = 0; g_sh_set[s].frame = g_bridge->frame_seq; g_sh_set[s].done_data = 0;
        sh_set_map(dst, s);
    } else s = g_sh_map[m].set;
    ShSet *S = &g_sh_set[s];
    const float *W = g_has_fighter_world ? g_fighter_world : (const float *)(*(u32 *)0x002f8068u + 0xc60u + 6u * 64u);
    const u8 *vb = (const u8 *)(0x80000000u | vdat);
    MkdWorldLights wl; memset(&wl, 0, sizeof wl);
    u32 ntri = prim == 6u ? (icnt >= 3 ? icnt - 2 : 0) : prim == 5u ? icnt / 3 : 0;
    for (u32 t = 0; t < ntri && S->n < SH_MAXT; t++) {
        u32 a, b, c;
        if (prim == 6u) { a = ix[t]; b = ix[t + 1]; c = ix[t + 2]; } else { a = ix[3 * t]; b = ix[3 * t + 1]; c = ix[3 * t + 2]; }
        if (a == b || b == c || a == c) continue;
        u32 k3[3] = { a, b, c };
        for (int k = 0; k < 3; k++) {
            MkdVert3D v;
            decode_3d_vertex(vb + k3[k] * 22u, 22u, 0, 0, 0, 0, &wl, W, &v);
            for (int j = 0; j < 3; j++) S->t[S->n][k][j] = v.x * W[j] + v.y * W[4 + j] + v.z * W[8 + j] + W[12 + j];
        }
        S->n++;
    }
}

static int sh_dirty(u32 data)
{
    for (int i = 0; i < 4; i++) if (g_sh_dirty[i] == data && data) return 1;
    return 0;
}

static void sh_tri(u8 *cov, int sz, const float *p0, const float *p1, const float *p2)
{
    float minx = p0[0], maxx = p0[0], miny = p0[1], maxy = p0[1];
    const float *q[3] = { p0, p1, p2 };
    for (int i = 1; i < 3; i++) {
        if (q[i][0] < minx) minx = q[i][0]; if (q[i][0] > maxx) maxx = q[i][0];
        if (q[i][1] < miny) miny = q[i][1]; if (q[i][1] > maxy) maxy = q[i][1];
    }
    int x0 = (int)minx, x1 = (int)maxx + 1, y0 = (int)miny, y1 = (int)maxy + 1;
    if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0; if (x1 > sz) x1 = sz; if (y1 > sz) y1 = sz;
    float area = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0]);
    if (area > -1e-6f && area < 1e-6f) return;
    for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++) {
            float px = x + 0.5f, py = y + 0.5f;
            float w0 = (p1[0] - px) * (p2[1] - py) - (p1[1] - py) * (p2[0] - px);
            float w1 = (p2[0] - px) * (p0[1] - py) - (p2[1] - py) * (p0[0] - px);
            float w2 = (p0[0] - px) * (p1[1] - py) - (p0[1] - py) * (p1[0] - px);
            if (area < 0) { w0 = -w0; w1 = -w1; w2 = -w2; }
            if (w0 >= 0 && w1 >= 0 && w2 >= 0) cov[y * sz + x] = 1;
        }
}

static u32 sh_swz(u32 x, u32 y, u32 w, u32 h)
{
    u32 o = 0, sh = 0;
    for (u32 i = 0; (1u << i) < w || (1u << i) < h; i++) {
        if ((1u << i) < w) { if (x & (1u << i)) o |= 1u << sh; sh++; }
        if ((1u << i) < h) { if (y & (1u << i)) o |= 1u << sh; sh++; }
    }
    return o;
}

/* Shadow box drawn with texture `tex`: if that texture holds a silhouette, draw it into the texture. */
static void sh_receive(u32 tex, const MkdVert3D *v, u32 vcnt, float *W)
{
    if (!sh_on() || !tex || !g_bridge || vcnt < 3) return;
    u32 data = *(u32 *)(tex + 4), fmt = *(u32 *)(tex + 12);
    int m = sh_find(data);
    if (m < 0 || g_sh_map[m].set < 0) return;
    ShSet *S = &g_sh_set[g_sh_map[m].set];
    if (S->done_data == data && S->frame == g_bridge->frame_seq) return;
    u32 dfmt = (fmt >> 8) & 0xFFu, w = 1u << ((fmt >> 20) & 0xFu), h = 1u << ((fmt >> 24) & 0xFu);
    if (dfmt != 0x06u || w != h || w > 256u) return;
    /* light direction and the box's plane / floor -> uv mapping (least squares over its vertices) */
    float L[3] = { *(float *)0x004723f0u, *(float *)0x004723f4u, *(float *)0x004723f8u };
    if (L[1] > -0.05f && L[1] < 0.05f) return;
    double sx = 0, sz = 0, sy = 0, sxx = 0, sxz = 0, szz = 0, su = 0, sv = 0, sxu = 0, szu = 0, sxv = 0, szv = 0;
    for (u32 i = 0; i < vcnt; i++) {
        float x = v[i].x * W[0] + v[i].y * W[4] + v[i].z * W[8] + W[12];
        float y = v[i].x * W[1] + v[i].y * W[5] + v[i].z * W[9] + W[13];
        float z = v[i].x * W[2] + v[i].y * W[6] + v[i].z * W[10] + W[14];
        sx += x; sz += z; sy += y; sxx += x * x; sxz += x * z; szz += z * z;
        su += v[i].u; sv += v[i].v; sxu += x * v[i].u; szu += z * v[i].u; sxv += x * v[i].v; szv += z * v[i].v;
    }
    double n = vcnt, A[3][3] = { { sxx, sxz, sx }, { sxz, szz, sz }, { sx, sz, n } };
    double det = A[0][0] * (A[1][1] * A[2][2] - A[1][2] * A[2][1]) - A[0][1] * (A[1][0] * A[2][2] - A[1][2] * A[2][0])
               + A[0][2] * (A[1][0] * A[2][1] - A[1][1] * A[2][0]);
    if (det > -1e-9 && det < 1e-9) return;
    double inv[3][3];
    inv[0][0] = (A[1][1] * A[2][2] - A[1][2] * A[2][1]) / det; inv[0][1] = (A[0][2] * A[2][1] - A[0][1] * A[2][2]) / det;
    inv[0][2] = (A[0][1] * A[1][2] - A[0][2] * A[1][1]) / det; inv[1][0] = (A[1][2] * A[2][0] - A[1][0] * A[2][2]) / det;
    inv[1][1] = (A[0][0] * A[2][2] - A[0][2] * A[2][0]) / det; inv[1][2] = (A[0][2] * A[1][0] - A[0][0] * A[1][2]) / det;
    inv[2][0] = (A[1][0] * A[2][1] - A[1][1] * A[2][0]) / det; inv[2][1] = (A[0][1] * A[2][0] - A[0][0] * A[2][1]) / det;
    inv[2][2] = (A[0][0] * A[1][1] - A[0][1] * A[1][0]) / det;
    double bu[3] = { sxu, szu, su }, bv[3] = { sxv, szv, sv }, cu[3], cv[3];
    for (int r = 0; r < 3; r++) {
        cu[r] = inv[r][0] * bu[0] + inv[r][1] * bu[1] + inv[r][2] * bu[2];
        cv[r] = inv[r][0] * bv[0] + inv[r][1] * bv[1] + inv[r][2] * bv[2];
    }
    float py = (float)(sy / n);
    /* rasterise at twice the size, then shrink and blur (the game's two Im2D passes) */
    static u8 cov[512 * 512];
    static float acc[256 * 256], tmp[256 * 256];
    int big = (int)w * 2;
    memset(cov, 0, (u32)(big * big));
    float qb[4] = { 1e9f, -1e9f, 1e9f, -1e9f }, wb[3][2] = { { 1e9f, -1e9f }, { 1e9f, -1e9f }, { 1e9f, -1e9f } };
    for (u32 t = 0; t < S->n; t++) {
        float q[3][2];
        for (int k = 0; k < 3; k++) {
            const float *p = S->t[t][k];
            float s = (py - p[1]) / L[1];
            float x = p[0] + L[0] * s, z = p[2] + L[2] * s;
            q[k][0] = (float)((cu[0] * x + cu[1] * z + cu[2]) * big);
            q[k][1] = (float)((cv[0] * x + cv[1] * z + cv[2]) * big);
        }
        sh_tri(cov, big, q[0], q[1], q[2]);
        if (sh_dbg()) for (int k = 0; k < 3; k++) {
            if (q[k][0] < qb[0]) qb[0] = q[k][0]; if (q[k][0] > qb[1]) qb[1] = q[k][0];
            if (q[k][1] < qb[2]) qb[2] = q[k][1]; if (q[k][1] > qb[3]) qb[3] = q[k][1];
            for (int j = 0; j < 3; j++) { if (S->t[t][k][j] < wb[j][0]) wb[j][0] = S->t[t][k][j]; if (S->t[t][k][j] > wb[j][1]) wb[j][1] = S->t[t][k][j]; } }
    }

    for (u32 y = 0; y < w; y++)
        for (u32 x = 0; x < w; x++) {
            const u8 *c = cov + (2 * y) * big + 2 * x;
            acc[y * w + x] = (c[0] + c[1] + c[big] + c[big + 1]) * 0.25f;
        }
    for (int pass = 0; pass < 3; pass++) {                 /* 3x3 box blur, three times */
        for (u32 y = 0; y < w; y++)
            for (u32 x = 0; x < w; x++) {
                float s = 0; int c = 0;
                for (int dy = -1; dy <= 1; dy++) for (int dx = -1; dx <= 1; dx++) {
                    int xx = (int)x + dx, yy = (int)y + dy;
                    if (xx < 0 || yy < 0 || xx >= (int)w || yy >= (int)w) continue;
                    s += acc[yy * w + xx]; c++;
                }
                tmp[y * w + x] = s / c;
            }
        memcpy(acc, tmp, sizeof(float) * w * w);
    }
    static int peak = -1;
    if (peak < 0) { const char *e = getenv("MKD_SHADOW_ALPHA"); peak = 230; if (e) { peak = 0; while (*e >= '0' && *e <= '9') peak = peak * 10 + (*e++ - '0'); } }
    u32 *px = (u32 *)(0x80000000u | data);
    for (u32 y = 0; y < w; y++)
        for (u32 x = 0; x < w; x++) {
            u32 a = (u32)(acc[y * w + x] * (float)peak + 0.5f);
            if (a > 255u) a = 255u;
            /* fade out at the texture edge so a clipped silhouette never shows a hard line */
            u32 e = x < y ? x : y; u32 e2 = (w - 1 - x) < (w - 1 - y) ? (w - 1 - x) : (w - 1 - y); if (e2 < e) e = e2;
            if (e < 4u) a = a * e / 4u;
            px[sh_swz(x, y, w, w)] = a << 24;
        }
    S->done_data = data; S->frame = g_bridge->frame_seq;
    { static float lift = -1.0f;                 /* the box lies 5 mm over the collision floor; some decks (Netherbelly's ship)
                                                    are drawn a little higher and hid it: lift the box (moves the shadow < 1 cm) */
      if (lift < 0.0f) { const char *e = getenv("MKD_SHADOW_LIFT"); lift = 0.03f; if (e) { lift = 0.0f; float f = 0.1f; int d = 0;
          for (; *e; e++) { if (*e == '.') d = 1; else if (*e >= '0' && *e <= '9') { if (d) { lift += (*e - '0') * f; f *= 0.1f; } else lift = lift * 10.0f + (*e - '0'); } } } }
      W[13] += lift; }
    { static int k; g_sh_dirty[k++ & 3] = data; }
    if (sh_dbg()) {
        static u32 cnt;
        if ((cnt++ % 120u) == 0)
            printf("[shadow] frame %u: %u triangles into texture %08X (%ux%u), plane y %.3f, light %.3f %.3f %.3f, uv = %.3fx%+.3fz%+.3f / %.3fx%+.3fz%+.3f\n",
                   g_bridge->frame_seq, S->n, data, w, w, py, L[0], L[1], L[2], cu[0], cu[1], cu[2], cv[0], cv[1], cv[2]);
        if ((cnt % 120u) == 1)
            printf("[shadow]   ZFUNC %u ZENABLE %u bias %08X %08X %08X\n", *(u32 *)0x002f7eb4u, *(u32 *)(0x002f7dd0u + 4u * 7u), *(u32 *)0x002F7F04u, *(u32 *)0x002F7F08u, *(u32 *)0x002F7F14u),
            printf("[shadow]   silhouette px x %.0f..%.0f y %.0f..%.0f of %d; world x %.2f..%.2f y %.2f..%.2f z %.2f..%.2f\n", qb[0], qb[1], qb[2], qb[3], big,
                   wb[0][0], wb[0][1], wb[1][0], wb[1][1], wb[2][0], wb[2][1]);
    }
}
