/* HD texture packs + texture dumper.
 *
 * Every texture the game sends is identified by a hash of its original Xbox data
 * (pixels or DXT blocks, palette included) plus size and format, which stays the same
 * between runs. Names look like  mkd_256x256_1a2b3c4d5e6f7788.png
 *
 *   MKD_DUMP_TEXTURES=1 (or =<dir>)  writes each new texture once to dump/textures/
 *   mods/<id>/textures/**            any PNG/JPG/TGA/BMP whose name contains
 *                                    mkd_<w>x<h>_<hash> replaces that texture, at any size
 *   button-icon themes               PS2 / GameCube pictures built into mkd_pc (button_themes.h, made by
 *                                    tools/buttons/embed_themes.py). The chosen one wins over mod packs and
 *                                    can change at any time (texmod_theme_set + recomp_gl_retheme).
 */
#include "texmod.h"
#include "mods.h"
#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#define STBI_ONLY_TGA
#define STBI_ONLY_BMP
#include "third_party/stb_image.h"
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "third_party/stb_image_write.h"
#include "button_themes.h"

typedef struct {
    uint64_t hash;
    char    *path;
} TexRep;

static TexRep  *g_rep;
static int      g_nrep, g_caprep;
static char     g_dump_dir[512];
static bool     g_inited;
static uint64_t *g_dumped;
static int      g_ndumped, g_capdumped;
static int      g_nreplaced_logged;

/* ---- button-icon themes (built in): index 1 = ps2, 2 = gamecube (0 = Xbox = no replacement) */
#define TM_THEMES 3
static int      g_theme;

static bool img_ext(const char *n)
{
    static const char *ex[] = { ".png", ".jpg", ".jpeg", ".tga", ".bmp", NULL };
    size_t l = strlen(n);
    for (int i = 0; ex[i]; i++) {
        size_t el = strlen(ex[i]);
        if (l > el && strcasecmp(n + l - el, ex[i]) == 0) return true;
    }
    return false;
}

/* Finds "mkd_<w>x<h>_<16 hex>" anywhere in the name. */
static bool parse_name(const char *n, uint64_t *out)
{
    for (const char *p = n; (p = strstr(p, "mkd_")) != NULL; p++) {
        const char *q = p + 4;
        if (!isdigit((unsigned char)*q)) continue;
        while (isdigit((unsigned char)*q)) q++;
        if (*q != 'x' && *q != 'X') continue;
        q++;
        if (!isdigit((unsigned char)*q)) continue;
        while (isdigit((unsigned char)*q)) q++;
        if (*q != '_') continue;
        q++;
        uint64_t h = 0;
        int k = 0;
        for (; k < 16 && isxdigit((unsigned char)q[k]); k++) {
            char c = (char)tolower((unsigned char)q[k]);
            h = (h << 4) | (uint64_t)(c <= '9' ? c - '0' : c - 'a' + 10);
        }
        if (k == 16) { *out = h; return true; }
    }
    return false;
}

static void add_rep(uint64_t h, const char *path)
{
    for (int i = 0; i < g_nrep; i++) {
        if (g_rep[i].hash == h) {          /* later mod in the load order wins */
            free(g_rep[i].path);
            g_rep[i].path = strdup(path);
            return;
        }
    }
    if (g_nrep == g_caprep) {
        int nc = g_caprep ? g_caprep * 2 : 256;
        TexRep *n = (TexRep *)realloc(g_rep, (size_t)nc * sizeof(TexRep));
        if (!n) return;
        g_rep = n;
        g_caprep = nc;
    }
    g_rep[g_nrep].hash = h;
    g_rep[g_nrep].path = strdup(path);
    g_nrep++;
}

static void scan_dir(const char *dir, int depth)
{
    DIR *d = opendir(dir);
    if (!d) return;
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        if (e->d_name[0] == '.') continue;
        char p[1400];
        snprintf(p, sizeof(p), "%s/%s", dir, e->d_name);
        struct stat st;
        if (stat(p, &st) != 0) continue;
        if (S_ISDIR(st.st_mode)) {
            if (depth < 8) scan_dir(p, depth + 1);
        } else if (img_ext(e->d_name)) {
            uint64_t h;
            if (parse_name(e->d_name, &h)) add_rep(h, p);
        }
    }
    closedir(d);
}

static int cmp_rep(const void *a, const void *b)
{
    uint64_t x = ((const TexRep *)a)->hash, y = ((const TexRep *)b)->hash;
    return x < y ? -1 : x > y;
}

void texmod_init(void)
{
    if (g_inited) return;
    g_inited = true;
    const char *dump = getenv("MKD_DUMP_TEXTURES");
    if (dump && *dump && strcmp(dump, "0") != 0) {
        snprintf(g_dump_dir, sizeof(g_dump_dir), "%s", strcmp(dump, "1") == 0 ? "dump/textures" : dump);
        mkdir("dump", 0755);
        mkdir(g_dump_dir, 0755);
        printf("[mods] dumping new textures to %s/\n", g_dump_dir);
    }
    for (int i = 0; i < mods_count(); i++) {
        ModInfo *m = mods_get(i);
        if (!m->enabled) continue;
        char d[900];
        snprintf(d, sizeof(d), "%s/textures", m->dir);
        int before = g_nrep;
        scan_dir(d, 0);
        if (g_nrep != before) printf("[mods] textures: %s adds %d replacement(s)\n", m->id, g_nrep - before);
    }
    if (g_nrep) qsort(g_rep, (size_t)g_nrep, sizeof(TexRep), cmp_rep);
    printf("[buttons] %d built-in button icon pictures (PS2, GameCube)\n", (int)(sizeof k_button_pics / sizeof k_button_pics[0]));
}

int texmod_theme_available(int t)
{
    return t > 0 && t < TM_THEMES;
}

void texmod_theme_set(int t)
{
    texmod_init();
    g_theme = (t > 0 && t < TM_THEMES) ? t : 0;
}

int texmod_theme(void) { return g_theme; }

static const ButtonPic *theme_find(int t, uint64_t hash)
{
    if (t <= 0 || t >= TM_THEMES) return NULL;
    for (size_t i = 0; i < sizeof k_button_pics / sizeof k_button_pics[0]; i++)
        if (k_button_pics[i].theme == t && k_button_pics[i].hash == hash) return &k_button_pics[i];
    return NULL;
}

uint8_t *texmod_load_theme(uint64_t hash, int t, int *w, int *h)
{
    const ButtonPic *bp = theme_find(t, hash);
    int n = 0;
    return bp ? stbi_load_from_memory(bp->png, (int)bp->len, w, h, &n, 4) : NULL;
}

bool texmod_theme_knows(uint64_t hash)
{
    for (int t = 1; t < TM_THEMES; t++)
        if (theme_find(t, hash)) return true;
    return false;
}

void texmod_set_dump(int on)
{
    texmod_init();
    if (!on) { if (g_dump_dir[0]) printf("[mods] texture dumping off\n"); g_dump_dir[0] = 0; return; }
    if (g_dump_dir[0]) return;
    snprintf(g_dump_dir, sizeof(g_dump_dir), "dump/textures");
    mkdir("dump", 0755);
    mkdir(g_dump_dir, 0755);
    printf("[mods] dumping new textures to %s/\n", g_dump_dir);
}

bool texmod_active(void)
{
    texmod_init();
    return true;          /* the built-in button icons need the hash of every texture */
}

uint64_t texmod_hash(uint32_t w, uint32_t h, uint32_t fmt, const uint8_t *data, size_t bytes)
{
    uint64_t x = 0x9E3779B97F4A7C15ull ^ ((uint64_t)w << 32) ^ ((uint64_t)h << 8) ^ fmt;
    size_t i = 0;
    for (; i + 8 <= bytes; i += 8) {
        uint64_t v;
        memcpy(&v, data + i, 8);
        x ^= v;
        x *= 0xff51afd7ed558ccdull;
        x ^= x >> 32;
    }
    for (; i < bytes; i++) {
        x ^= data[i];
        x *= 0x100000001b3ull;
    }
    x ^= x >> 33;
    x *= 0xc4ceb9fe1a85ec53ull;
    x ^= x >> 33;
    return x;
}

void texmod_name(uint64_t hash, uint32_t w, uint32_t h, char *out, size_t out_sz)
{
    snprintf(out, out_sz, "mkd_%ux%u_%016llx", w, h, (unsigned long long)hash);
}

void texmod_dump(uint64_t hash, uint32_t w, uint32_t h, const uint8_t *bgra)
{
    if (!g_dump_dir[0] || !bgra || !w || !h) return;
    /* hash set of dumped names (open addressing, grows at half full; was a linear list searched on every upload) */
    if (!hash) hash = 1;
    if (g_ndumped * 2 >= g_capdumped) {
        int nc = g_capdumped ? g_capdumped * 2 : 4096;
        uint64_t *n = (uint64_t *)calloc((size_t)nc, sizeof(uint64_t));
        if (!n) return;
        for (int i = 0; i < g_capdumped; i++)
            if (g_dumped[i]) { size_t j = (size_t)(g_dumped[i] * 0x9E3779B97F4A7C15ull >> 32) & (size_t)(nc - 1);
                               while (n[j]) j = (j + 1) & (size_t)(nc - 1); n[j] = g_dumped[i]; }
        free(g_dumped);
        g_dumped = n;
        g_capdumped = nc;
    }
    size_t j = (size_t)(hash * 0x9E3779B97F4A7C15ull >> 32) & (size_t)(g_capdumped - 1);
    while (g_dumped[j]) { if (g_dumped[j] == hash) return; j = (j + 1) & (size_t)(g_capdumped - 1); }
    g_dumped[j] = hash;
    g_ndumped++;

    char name[64], path[700];
    texmod_name(hash, w, h, name, sizeof(name));
    snprintf(path, sizeof(path), "%s/%s.png", g_dump_dir, name);
    if (access(path, F_OK) == 0) return;
    uint8_t *rgba = (uint8_t *)malloc((size_t)w * h * 4);
    if (!rgba) return;
    for (size_t i = 0; i < (size_t)w * h; i++) {
        rgba[i * 4 + 0] = bgra[i * 4 + 2];
        rgba[i * 4 + 1] = bgra[i * 4 + 1];
        rgba[i * 4 + 2] = bgra[i * 4 + 0];
        rgba[i * 4 + 3] = bgra[i * 4 + 3];
    }
    stbi_write_png(path, (int)w, (int)h, 4, rgba, (int)w * 4);
    free(rgba);
}

uint8_t *texmod_load(uint64_t hash, int *w, int *h)
{
    const ButtonPic *bp = theme_find(g_theme, hash);   /* the chosen button icons win */
    if (bp) {
        int n = 0;
        uint8_t *img = stbi_load_from_memory(bp->png, (int)bp->len, w, h, &n, 4);
        if (img) return img;
    }
    TexRep *r = NULL;
    if (g_nrep) {
        TexRep key = { hash, NULL };
        r = (TexRep *)bsearch(&key, g_rep, (size_t)g_nrep, sizeof(TexRep), cmp_rep);
    }
    if (!r) return NULL;
    int n = 0;
    uint8_t *img = stbi_load(r->path, w, h, &n, 4);
    if (!img) {
        printf("[mods] textures: can't read %s (%s), keeping the original\n", r->path, stbi_failure_reason());
        return NULL;
    }
    if (g_nreplaced_logged < 300) {
        g_nreplaced_logged++;
        printf("[mods] textures: %016llx -> %s (%dx%d)\n", (unsigned long long)hash, r->path, *w, *h);
    }
    return img;
}

void texmod_free(uint8_t *img)
{
    stbi_image_free(img);
}

void texmod_arena_images(void)
{
    const char *e = getenv("MKD_MOD_ARENAS");
    for (int line = 0; e && *e && line < 100; line++) {
        char ini[900], img[1200], name[200] = "arena.png", raw[600], l[512];
        size_t n = strcspn(e, "\n");
        snprintf(ini, sizeof ini, "%.*s", (int)(n < 800 ? n : 800), e);
        e += n;
        if (*e == '\n') e++;
#ifdef _WIN32       /* the Windows mkd_recomp reads /dev/shm/mkd_arena_* from %TEMP% (px_open) */
        snprintf(raw, sizeof raw, "%s\\mkd_arena_%02d.raw", getenv("TEMP") ? getenv("TEMP") : ".", line);
#else
        snprintf(raw, sizeof raw, "/dev/shm/mkd_arena_%02d.raw", line);
#endif
        unlink(raw);
        FILE *f = fopen(ini, "rb");
        while (f && fgets(l, sizeof l, f)) {
            char v[200];
            if (sscanf(l, " image = %199[^;\r\n]", v) == 1) {
                size_t k = strlen(v);
                while (k && (v[k - 1] == ' ' || v[k - 1] == '\t')) v[--k] = 0;
                snprintf(name, sizeof name, "%s", v);
            }
        }
        if (f) fclose(f);
        char *sl = strrchr(ini, '/');
        if (sl) *sl = 0;
        snprintf(img, sizeof img, "%s/%s", sl ? ini : ".", name);
        int w, h, c;
        uint8_t *px = stbi_load(img, &w, &h, &c, 4);
        if (!px) { printf("[arena] no picture %s\n", img); continue; }
        /* always 256x128 like the game's own, averaged down: the recomp keeps every picture in contiguous (GPU)
         * memory, and 54 arenas at 512x256 (512 KB each) left too little for the select screen (black screen) */
        uint32_t hd[2] = { 256u, 128u };
        uint8_t *out = malloc((size_t)hd[0] * hd[1] * 4);
        for (uint32_t y = 0; out && y < hd[1]; y++)
            for (uint32_t x = 0; x < hd[0]; x++) {
                int x0 = (int)((uint64_t)x * w / hd[0]), x1 = (int)((uint64_t)(x + 1) * w / hd[0]);
                int y0 = (int)((uint64_t)y * h / hd[1]), y1 = (int)((uint64_t)(y + 1) * h / hd[1]);
                uint32_t s[3] = { 0, 0, 0 }, cnt = 0;
                if (x1 <= x0) x1 = x0 + 1;
                if (y1 <= y0) y1 = y0 + 1;
                for (int b = y0; b < y1; b++)
                    for (int a = x0; a < x1; a++, cnt++)
                        for (int k = 0; k < 3; k++) s[k] += px[((size_t)b * w + a) * 4 + k];
                uint8_t *o = out + ((size_t)y * hd[0] + x) * 4;
                o[0] = (uint8_t)(s[2] / cnt); o[1] = (uint8_t)(s[1] / cnt); o[2] = (uint8_t)(s[0] / cnt); o[3] = 255;
            }
        f = out ? fopen(raw, "wb") : NULL;
        if (f) {
            fwrite(hd, 4, 2, f);
            fwrite(out, 4, (size_t)hd[0] * hd[1], f);
            fclose(f);
        }
        free(out);
        stbi_image_free(px);
    }
}

bool texmod_write_png(const char *path, int w, int h, const uint8_t *rgb_bottom_up)
{
    return stbi_write_png(path, w, h, 3, rgb_bottom_up + (size_t)(h - 1) * w * 3, -w * 3) != 0;
}
