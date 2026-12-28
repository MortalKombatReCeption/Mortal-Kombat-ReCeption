#include "xiso_c.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <direct.h>
#define mkdir_p(p) _mkdir(p)
#define fseek64 _fseeki64
#else
#include <sys/stat.h>
#define mkdir_p(p) mkdir(p, 0755)
#define fseek64 fseeko
#endif

#define XISO_SECTOR 2048ULL
static const uint64_t g_offsets[] = { 0x10000ULL, 0x18310000ULL, 0x0FD90000ULL };

static uint16_t rd16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }
static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void make_dirs(const char *path)
{
    char tmp[1024];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/' || *p == '\\') {
            char c = *p;
            *p = 0;
            mkdir_p(tmp);
            *p = c;
        }
    }
    mkdir_p(tmp);
}

typedef struct {
    char     rel[512];
    bool     is_dir;
    uint32_t sector;
    uint32_t size;
} xiso_item;

typedef struct {
    xiso_item *items;
    int        count;
    int        cap;
} item_list;

static void push_item(item_list *L, const char *rel, bool is_dir, uint32_t sec, uint32_t sz)
{
    if (L->count == L->cap) {
        L->cap = L->cap ? L->cap * 2 : 256;
        L->items = (xiso_item *)realloc(L->items, (size_t)L->cap * sizeof(xiso_item));
    }
    xiso_item *it = &L->items[L->count++];
    snprintf(it->rel, sizeof(it->rel), "%s", rel);
    it->is_dir = is_dir;
    it->sector = sec;
    it->size = sz;
}

static void scan_dir(FILE *f, uint64_t base, uint32_t sector, uint32_t size, const char *prefix, item_list *L)
{
    if (!sector || !size || size > 4 * 1024 * 1024) return;
    uint8_t *buf = (uint8_t *)malloc(size);
    if (!buf) return;
    fseek64(f, (long long)(base + (uint64_t)sector * XISO_SECTOR), SEEK_SET);
    if (fread(buf, 1, size, f) != size) { free(buf); return; }

    uint32_t stack[512];
    int sp = 0;
    uint8_t *visited = (uint8_t *)calloc(size / 4 + 1, 1);
    stack[sp++] = 0;

    while (sp > 0) {
        uint32_t off = stack[--sp];
        if (off + 14 > size || visited[off / 4]) continue;
        visited[off / 4] = 1;

        uint16_t left  = rd16(buf + off + 0);
        uint16_t right = rd16(buf + off + 2);
        uint32_t fsec  = rd32(buf + off + 4);
        uint32_t fsz   = rd32(buf + off + 8);
        uint8_t  attr  = buf[off + 12];
        uint8_t  nlen  = buf[off + 13];
        if (off + 14 + nlen > size) continue;

        if (left  && left  != 0xFFFF && sp < 510) stack[sp++] = (uint32_t)left * 4;
        if (right && right != 0xFFFF && sp < 510) stack[sp++] = (uint32_t)right * 4;

        char name[260];
        memcpy(name, buf + off + 14, nlen);
        name[nlen] = 0;

        char rel[512];
        if (prefix[0]) snprintf(rel, sizeof(rel), "%s/%s", prefix, name);
        else           snprintf(rel, sizeof(rel), "%s", name);

        bool is_dir = (attr & 0x10) != 0;
        push_item(L, rel, is_dir, fsec, fsz);
    }
    free(visited);
    free(buf);
}

int xiso_extract_all(const char *iso_path, const char *out_dir, xiso_progress_cb cb, void *user)
{
    FILE *f = fopen(iso_path, "rb");
    if (!f) return -1;

    uint64_t base = 0;
    uint32_t root_sec = 0, root_sz = 0;
    bool found = false;
    for (int i = 0; i < 3; i++) {
        uint8_t hdr[32];
        fseek64(f, (long long)g_offsets[i], SEEK_SET);
        if (fread(hdr, 1, 32, f) == 32 && memcmp(hdr, "MICROSOFT*XBOX*MEDIA", 20) == 0) {
            base = g_offsets[i] - 32ULL * XISO_SECTOR;
            root_sec = rd32(hdr + 20);
            root_sz  = rd32(hdr + 24);
            found = true;
            break;
        }
    }
    if (!found) { fclose(f); return -1; }

    item_list L = {0};
    scan_dir(f, base, root_sec, root_sz, "", &L);
    for (int i = 0; i < L.count; i++) {
        if (L.items[i].is_dir) {
            scan_dir(f, base, L.items[i].sector, L.items[i].size, L.items[i].rel, &L);
        }
    }

    int total_files = 0;
    for (int i = 0; i < L.count; i++) if (!L.items[i].is_dir) total_files++;

    make_dirs(out_dir);
    uint8_t *io = (uint8_t *)malloc(1024 * 1024);
    int done = 0;
    for (int i = 0; i < L.count; i++) {
        char dst[1024];
        snprintf(dst, sizeof(dst), "%s/%s", out_dir, L.items[i].rel);
        if (L.items[i].is_dir) {
            make_dirs(dst);
            continue;
        }
        char *slash = strrchr(dst, '/');
        if (slash) { *slash = 0; make_dirs(dst); *slash = '/'; }

        FILE *wf = fopen(dst, "wb");
        if (wf) {
            fseek64(f, (long long)(base + (uint64_t)L.items[i].sector * XISO_SECTOR), SEEK_SET);
            uint32_t rem = L.items[i].size;
            while (rem > 0) {
                uint32_t n = rem > 1024 * 1024 ? 1024 * 1024 : rem;
                size_t got = fread(io, 1, n, f);
                if (!got) break;
                fwrite(io, 1, got, wf);
                rem -= (uint32_t)got;
            }
            fclose(wf);
        }
        done++;
        if (cb && (done == total_files || (done % 20) == 0)) {
            cb(done, total_files, L.items[i].rel, user);
        }
    }

    free(io);
    free(L.items);
    fclose(f);
    return done;
}
