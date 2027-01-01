/* Mod manager: scans mods/, parses mod.ini + load_order.txt, resolves file overrides.
 * Plain C + dirent only so it builds into mkd_pc, mkd_launcher and (later) Windows. */
#include "mods.h"
#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

static ModInfo g_mods[MODS_MAX];
static int g_nmods;
static char g_mods_root[540];

static void copy_lim(char *d, size_t n, const char *s)
{
    if (!n) return;
    size_t i = 0;
    for (; s && s[i] && i + 1 < n; i++) d[i] = s[i];
    d[i] = 0;
}

static char *trim(char *s)
{
    while (*s && isspace((unsigned char)*s)) s++;
    size_t l = strlen(s);
    while (l && isspace((unsigned char)s[l - 1])) s[--l] = 0;
    return s;
}

static bool is_dir(const char *p)
{
    struct stat st;
    return stat(p, &st) == 0 && S_ISDIR(st.st_mode);
}

static void parse_mod_ini(ModInfo *m, const char *path)
{
    FILE *f = fopen(path, "r");
    if (!f) return;
    char line[512];
    while (fgets(line, sizeof(line), f)) {
        char *s = trim(line);
        if (!*s || *s == '#' || *s == ';' || *s == '[') continue;
        char *eq = strchr(s, '=');
        if (!eq) continue;
        *eq = 0;
        char *k = trim(s), *v = trim(eq + 1);
        if (!strcasecmp(k, "name")) copy_lim(m->name, sizeof(m->name), v);
        else if (!strcasecmp(k, "author")) copy_lim(m->author, sizeof(m->author), v);
        else if (!strcasecmp(k, "version")) copy_lim(m->version, sizeof(m->version), v);
        else if (!strcasecmp(k, "description")) copy_lim(m->description, sizeof(m->description), v);
        else if (!strcasecmp(k, "requires")) copy_lim(m->requires, sizeof(m->requires), v);
    }
    fclose(f);
}

static int cmp_str(const void *a, const void *b)
{
    return strcasecmp((const char *)a, (const char *)b);
}

static void set_env(const char *k, const char *v)
{
#ifdef _WIN32
    _putenv_s(k, v);
#else
    if (v && *v) setenv(k, v, 1);
    else unsetenv(k);
#endif
}

static int cmp_id(const void *a, const void *b)
{
    return strcasecmp(((const ModInfo *)a)->id, ((const ModInfo *)b)->id);
}

int mods_vanilla(void)
{
    const char *v = getenv("MKD_NO_MODS");
    return v && *v && strcmp(v, "0") != 0;
}

static void scan_dir(const char *rdir, const char *group, bool groups)
{
    DIR *d = opendir(rdir);
    if (!d) return;
    struct dirent *e;
    while ((e = readdir(d)) != NULL && g_nmods < MODS_MAX) {
        if (e->d_name[0] == '.') continue;
        bool dup = false;
        for (int i = 0; i < g_nmods; i++) if (!strcasecmp(g_mods[i].id, e->d_name)) dup = true;
        if (dup) continue;
        ModInfo m;
        memset(&m, 0, sizeof(m));
        snprintf(m.dir, sizeof(m.dir), "%s/%s", rdir, e->d_name);
        if (!is_dir(m.dir)) continue;
        char ini[820];
        snprintf(ini, sizeof(ini), "%s/mod.ini", m.dir);
        if (access(ini, R_OK) != 0) {
            if (groups && strcasecmp(e->d_name, "movies") != 0) scan_dir(m.dir, e->d_name, false);
            continue;
        }
        copy_lim(m.id, sizeof(m.id), e->d_name);
        copy_lim(m.group, sizeof(m.group), group);
        copy_lim(m.name, sizeof(m.name), e->d_name);
        parse_mod_ini(&m, ini);
        m.enabled = m.wanted = true;
        g_mods[g_nmods++] = m;
    }
    closedir(d);
}

int mods_scan(const char *base_dir)
{
    g_nmods = 0;
    char base[512];
    if (base_dir && base_dir[0]) copy_lim(base, sizeof(base), base_dir);
    else if (!getcwd(base, sizeof(base))) copy_lim(base, sizeof(base), ".");
    snprintf(g_mods_root, sizeof(g_mods_root), "%s/mods", base);

    /* mods/<id>, then KFighters/<id> (fighters made in the game's Kreate-A-Fighter; a mods/ folder of the same id wins).
       A folder without mod.ini is a group (mods/Armageddon/<id>): its mods are scanned one level down. */
    for (int root = 0; root < 2; root++) {
    char rdir[560];
    if (root) snprintf(rdir, sizeof(rdir), "%s/KFighters", base);
    else copy_lim(rdir, sizeof(rdir), g_mods_root);
    scan_dir(rdir, "", root == 0);
    }
    qsort(g_mods, (size_t)g_nmods, sizeof(ModInfo), cmp_id);

    /* Apply load_order.txt: listed mods first in file order, unlisted (new) mods after. */
    char lo[600];
    snprintf(lo, sizeof(lo), "%s/load_order.txt", g_mods_root);
    FILE *f = fopen(lo, "r");
    if (f) {
        ModInfo sorted[MODS_MAX];
        bool used[MODS_MAX] = {0};
        int ns = 0;
        char line[256];
        while (fgets(line, sizeof(line), f)) {
            char *s = trim(line);
            if (!*s || *s == '#') continue;
            bool en = true;
            if (*s == '-') { en = false; s = trim(s + 1); }
            else if (*s == '+') s = trim(s + 1);
            for (int i = 0; i < g_nmods; i++) {
                if (!used[i] && !strcasecmp(g_mods[i].id, s)) {
                    used[i] = true;
                    sorted[ns] = g_mods[i];
                    sorted[ns].wanted = en;
                    sorted[ns++].enabled = en;
                    break;
                }
            }
        }
        fclose(f);
        for (int i = 0; i < g_nmods; i++) if (!used[i]) sorted[ns++] = g_mods[i];
        memcpy(g_mods, sorted, sizeof(ModInfo) * (size_t)ns);
    }
    mods_check_requires();
    return g_nmods;
}

void mods_check_requires(void)
{
    for (int i = 0; i < g_nmods; i++) {
        g_mods[i].enabled = g_mods[i].wanted;
        g_mods[i].missing[0] = 0;
    }
    /* repeat: a mod can need a mod that is itself off because of what it needs */
    for (bool changed = true; changed;) {
        changed = false;
        for (int i = 0; i < g_nmods; i++) {
            ModInfo *m = &g_mods[i];
            if (!m->enabled || !m->requires[0]) continue;
            char req[256];
            copy_lim(req, sizeof(req), m->requires);
            for (char *t = strtok(req, ", \t"); t; t = strtok(NULL, ", \t")) {
                bool ok = false;
                for (int j = 0; j < g_nmods; j++)
                    if (g_mods[j].enabled && !strcasecmp(g_mods[j].id, t)) ok = true;
                if (!ok) {
                    m->enabled = false;
                    copy_lim(m->missing, sizeof(m->missing), t);
                    changed = true;
                    break;
                }
            }
        }
    }
}

int mods_count(void) { return g_nmods; }
ModInfo *mods_get(int i) { return (i >= 0 && i < g_nmods) ? &g_mods[i] : NULL; }

int mods_enabled_count(void)
{
    int n = 0;
    for (int i = 0; i < g_nmods; i++) n += g_mods[i].enabled;
    return n;
}

void mods_move(int i, int delta)
{
    int j = i + delta;
    if (i < 0 || i >= g_nmods || j < 0 || j >= g_nmods) return;
    ModInfo t = g_mods[i];
    g_mods[i] = g_mods[j];
    g_mods[j] = t;
}

bool mods_save_order(void)
{
    if (!g_mods_root[0]) return false;
    char lo[600];
    snprintf(lo, sizeof(lo), "%s/load_order.txt", g_mods_root);
    FILE *f = fopen(lo, "w");
    if (!f) return false;
    fprintf(f, "# Mod load order. Mods lower in the list win when two replace the same file.\n"
               "# Put '-' in front of a name to disable it.\n");
    for (int i = 0; i < g_nmods; i++)
        fprintf(f, "%s%s\n", g_mods[i].wanted ? "" : "-", g_mods[i].id);
    fclose(f);
    return true;
}

bool mods_fix_case(char *path, size_t prefix_len)
{
    if (access(path, F_OK) == 0) return true;
    size_t i = prefix_len;
    while (path[i] == '/') i++;
    while (path[i]) {
        size_t seg = i;
        while (path[i] && path[i] != '/') i++;
        char saved = path[i];
        path[i] = 0;
        if (access(path, F_OK) != 0) {
            bool found = false;
            if (seg > 0) {
                path[seg - 1] = 0;
                DIR *d = opendir(path[0] ? path : "/");
                path[seg - 1] = '/';
                if (d) {
                    struct dirent *e;
                    while ((e = readdir(d)) != NULL) {
                        if (strlen(e->d_name) == i - seg && !strcasecmp(e->d_name, path + seg)) {
                            memcpy(path + seg, e->d_name, i - seg);
                            found = true;
                            break;
                        }
                    }
                    closedir(d);
                }
            }
            if (!found) { path[i] = saved; return false; }
        }
        path[i] = saved;
        while (path[i] == '/') i++;
    }
    return access(path, F_OK) == 0;
}

bool mods_resolve(const char *sub, const char *rel, char *out, size_t out_sz)
{
    if (!rel) return false;
    if (rel[0] && rel[1] == ':') rel += 2;           /* D:\foo */
    while (*rel == '/' || *rel == '\\') rel++;
    for (int i = g_nmods - 1; i >= 0; i--) {
        if (!g_mods[i].enabled) continue;
        char p[1200];
        int pl = snprintf(p, sizeof(p), "%s/%s", g_mods[i].dir, sub);
        if (pl <= 0 || (size_t)pl >= sizeof(p)) continue;
        snprintf(p + pl, sizeof(p) - (size_t)pl, "/%s", rel);
        for (char *c = p + pl; *c; c++) if (*c == '\\') *c = '/';
        if (mods_fix_case(p, (size_t)pl)) {
            if (strlen(p) >= out_sz) return false;
            copy_lim(out, out_sz, p);
            return true;
        }
    }
    return false;
}

void mods_code_info(const ModInfo *m, int *n_source, int *n_compiled)
{
    *n_source = *n_compiled = 0;
    char dir[820];
    snprintf(dir, sizeof(dir), "%s/code", m->dir);
    DIR *d = opendir(dir);
    if (!d) return;
    char src[64][128], elf[64][128];
    int ns = 0, ne = 0;
    struct dirent *e;
    while ((e = readdir(d))) {
        size_t l = strlen(e->d_name);
        if (l > 2 && l < 128 && e->d_name[0] != '.' && strcasecmp(e->d_name + l - 2, ".c") == 0 && ns < 64)
            snprintf(src[ns++], 128, "%.*s", (int)l - 2, e->d_name);
        if (l > 4 && l < 128 && strcasecmp(e->d_name + l - 4, ".elf") == 0 && ne < 64)
            snprintf(elf[ne++], 128, "%.*s", (int)l - 4, e->d_name);
    }
    closedir(d);
    *n_source = ns;
    for (int i = 0; i < ne; i++) {
        bool readable = false;
        for (int k = 0; k < ns; k++) if (strcasecmp(src[k], elf[i]) == 0) readable = true;
        if (!readable) (*n_compiled)++;
    }
}

void mods_export_env(void)
{
    char buf[MODS_MAX * 820];
    size_t n = 0;
    buf[0] = 0;
    for (int i = g_nmods - 1; i >= 0; i--) {
        if (!g_mods[i].enabled) continue;
        char files[820];
        snprintf(files, sizeof(files), "%s/files", g_mods[i].dir);
        if (!is_dir(files)) continue;
        int w = snprintf(buf + n, sizeof(buf) - n, "%s%s", n ? "\n" : "", files);
        if (w < 0 || (size_t)w >= sizeof(buf) - n) break;
        n += (size_t)w;
    }
    set_env("MKD_MOD_DIRS", buf);

    /* Patch files, winning mod first (its bytes go in first; later clashes are refused). */
    n = 0;
    buf[0] = 0;
    for (int i = g_nmods - 1; i >= 0; i--) {
        if (!g_mods[i].enabled) continue;
        char pdir[820];
        snprintf(pdir, sizeof(pdir), "%s/patches", g_mods[i].dir);
        DIR *d = opendir(pdir);
        if (!d) continue;
        char names[64][128];
        int nn = 0;
        struct dirent *e;
        while ((e = readdir(d)) != NULL && nn < 64) {
            size_t l = strlen(e->d_name);
            if (l < 5 || l >= 128 || strcasecmp(e->d_name + l - 4, ".ini") != 0) continue;
            memcpy(names[nn++], e->d_name, l + 1);
        }
        closedir(d);
        qsort(names, (size_t)nn, sizeof(names[0]), cmp_str);
        for (int k = 0; k < nn; k++) {
            int w = snprintf(buf + n, sizeof(buf) - n, "%s%s/%s", n ? "\n" : "", pdir, names[k]);
            if (w < 0 || (size_t)w >= sizeof(buf) - n) break;
            n += (size_t)w;
        }
    }
    set_env("MKD_MOD_PATCHES", buf);

    /* New fighters (roster.ini), in load order so fighter ids stay stable while the list does. */
    n = 0;
    buf[0] = 0;
    for (int i = 0; i < g_nmods; i++) {
        if (!g_mods[i].enabled) continue;
        char rp[820];
        snprintf(rp, sizeof(rp), "%s/roster.ini", g_mods[i].dir);
        FILE *f = fopen(rp, "rb");
        if (!f) continue;
        fclose(f);
        int w = snprintf(buf + n, sizeof(buf) - n, "%s%s", n ? "\n" : "", rp);
        if (w < 0 || (size_t)w >= sizeof(buf) - n) break;
        n += (size_t)w;
    }
    set_env("MKD_MOD_ROSTER", buf);

    /* Code plugins: each enabled mod's code/ folder (freestanding i386 ELF files, loaded by mkd_recomp), load order. */
    n = 0;
    buf[0] = 0;
    for (int i = 0; i < g_nmods; i++) {
        if (!g_mods[i].enabled) continue;
        char cdir[820];
        snprintf(cdir, sizeof(cdir), "%s/code", g_mods[i].dir);
        if (!is_dir(cdir)) continue;
        int w = snprintf(buf + n, sizeof(buf) - n, "%s%s", n ? "\n" : "", cdir);
        if (w < 0 || (size_t)w >= sizeof(buf) - n) break;
        n += (size_t)w;
    }
    set_env("MKD_MOD_CODE", buf);

    /* Extra arenas: arena.ini, and any number of arenas/<x>.ini (a name starting with "-" is switched off). */
    n = 0;
    buf[0] = 0;
    for (int i = 0; i < g_nmods; i++) {
        if (!g_mods[i].enabled) continue;
        char rp[820];
        snprintf(rp, sizeof(rp), "%s/arena.ini", g_mods[i].dir);
        FILE *f = fopen(rp, "rb");
        if (f) {
            fclose(f);
            int w = snprintf(buf + n, sizeof(buf) - n, "%s%s", n ? "\n" : "", rp);
            if (w < 0 || (size_t)w >= sizeof(buf) - n) { buf[n] = 0; break; }
            n += (size_t)w;
        }
        snprintf(rp, sizeof(rp), "%s/arenas", g_mods[i].dir);
        DIR *d = opendir(rp);
        if (!d) continue;
        char names[64][128];
        int nn = 0;
        struct dirent *e;
        while ((e = readdir(d)) != NULL && nn < 64) {
            size_t l = strlen(e->d_name);
            if (e->d_name[0] == '-' || l < 5 || l >= 128 || strcasecmp(e->d_name + l - 4, ".ini") != 0) continue;
            memcpy(names[nn++], e->d_name, l + 1);
        }
        closedir(d);
        qsort(names, (size_t)nn, sizeof(names[0]), cmp_str);
        for (int k = 0; k < nn; k++) {
            int w = snprintf(buf + n, sizeof(buf) - n, "%s%s/%s", n ? "\n" : "", rp, names[k]);
            if (w < 0 || (size_t)w >= sizeof(buf) - n) { buf[n] = 0; break; }
            n += (size_t)w;
        }
    }
    set_env("MKD_MOD_ARENAS", buf);
}
