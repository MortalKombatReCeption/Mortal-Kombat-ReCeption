#include "launcher_core.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#endif

static char g_game_dir[1024] = ".";
static char g_disc_dir[1100];
static char g_cfg_path[1100];

void lc_init(const char *argv0)
{
#ifdef _WIN32
    (void)argv0;
    GetModuleFileNameA(NULL, g_game_dir, sizeof(g_game_dir));
    char *sl = strrchr(g_game_dir, '\\');
    if (sl) *sl = 0;
#else
    ssize_t rl = readlink("/proc/self/exe", g_game_dir, sizeof(g_game_dir) - 1);
    if (rl > 0) {
        g_game_dir[rl] = 0;
        char *sl = strrchr(g_game_dir, '/');
        if (sl) *sl = 0;
    } else if (argv0 && strchr(argv0, '/')) {
        snprintf(g_game_dir, sizeof(g_game_dir), "%s", argv0);
        *strrchr(g_game_dir, '/') = 0;
    }
#endif
    /* AppImage: the binaries live on a read-only mount; AppRun points MKD_DATA_DIR at the
     * writable game folder (orig/mkd, save, mods, bugreports, mkd_launcher.json). */
    const char *data = getenv("MKD_DATA_DIR");
    if (data && *data) {
        snprintf(g_game_dir, sizeof(g_game_dir), "%s", data);
#ifndef _WIN32
        char mk[1100];
        snprintf(mk, sizeof(mk), "mkdir -p '%s'", g_game_dir);
        if (system(mk) != 0) { /* reported later when files can't be written */ }
#endif
    }
    snprintf(g_disc_dir, sizeof(g_disc_dir), "%s/orig/mkd", g_game_dir);
    snprintf(g_cfg_path, sizeof(g_cfg_path), "%s/mkd_launcher.json", g_game_dir);
}

const char *lc_game_dir(void) { return g_game_dir; }
const char *lc_disc_dir(void) { return g_disc_dir; }

bool lc_have_game_files(void)
{
    char p[1200];
    snprintf(p, sizeof(p), "%s/default.xbe", g_disc_dir);
    FILE *f = fopen(p, "rb");
    if (!f) return false;
    fclose(f);
    return true;
}

static int json_bool(const char *buf, const char *key, int def)
{
    char k[64];
    snprintf(k, sizeof(k), "\"%s\"", key);
    const char *p = strstr(buf, k);
    if (!p || !(p = strchr(p + strlen(k), ':'))) return def;
    p++;
    while (*p == ' ' || *p == '\t') p++;
    if (*p == '"') p++;                    /* "true" in quotes too (RecompLauncher writes strings) */
    if (!strncmp(p, "true", 4)) return 1;
    if (!strncmp(p, "false", 5)) return 0;
    return def;
}

static void json_str(const char *buf, const char *key, char *out, size_t cap)
{
    char k[64];
    snprintf(k, sizeof(k), "\"%s\"", key);
    const char *p = strstr(buf, k), *q;
    if (!p || !(p = strchr(p + strlen(k), ':')) || !(p = strchr(p, '"')) || !(q = strchr(p + 1, '"'))) return;
    size_t n = (size_t)(q - p - 1);
    if (n >= cap) n = cap - 1;
    memcpy(out, p + 1, n);
    out[n] = 0;
}

void lc_load_settings(LauncherSettings *s)
{
    strcpy(s->dev[0], "auto"); strcpy(s->dev[1], "auto");
    s->dev_name[0][0] = s->dev_name[1][0] = 0;
    strcpy(s->btn, "auto");
    s->widescreen = true;
    s->fullscreen = false;
    s->skip_intro = false;
    s->dump_textures = false;
    s->log_audio = false;
    s->use_mods = true;
    s->unlock_npcs = false;
    s->fatality_list = false;
    s->custom_arenas = true;
    s->res_w = s->res_h = 0;
    FILE *f = fopen(g_cfg_path, "rb");
    if (!f) return;
    char buf[4096];
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
    buf[n] = 0;
    s->widescreen    = json_bool(buf, "widescreen", 1);
    s->fullscreen    = json_bool(buf, "fullscreen", 0);
    s->skip_intro    = json_bool(buf, "skip_intro", 0);
    s->dump_textures = json_bool(buf, "dump_textures", 0);
    s->log_audio     = json_bool(buf, "log_audio", 0);
    s->use_mods      = json_bool(buf, "use_mods", 1);
    s->unlock_npcs   = json_bool(buf, "unlock_npcs", 0);
    s->fatality_list = json_bool(buf, "fatality_list", 0);
    s->custom_arenas = json_bool(buf, "custom_arenas", 1);
    json_str(buf, "p1_device", s->dev[0], sizeof s->dev[0]);
    json_str(buf, "p2_device", s->dev[1], sizeof s->dev[1]);
    json_str(buf, "p1_device_name", s->dev_name[0], sizeof s->dev_name[0]);
    json_str(buf, "p2_device_name", s->dev_name[1], sizeof s->dev_name[1]);
    json_str(buf, "button_icons", s->btn, sizeof s->btn);
    const char *r = strstr(buf, "\"resolution\"");
    if (r && (r = strchr(r + 12, ':')) && (r = strchr(r, '"'))) sscanf(r + 1, "%ux%u", &s->res_w, &s->res_h);
}

bool lc_save_settings(const LauncherSettings *s)
{
    FILE *f = fopen(g_cfg_path, "w");
    if (!f) return false;
    fprintf(f,
            "{\n"
            "  \"mode\": \"vanilla\",\n"
            "  \"widescreen\": %s,\n"
            "  \"fullscreen\": %s,\n"
            "  \"skip_intro\": %s,\n"
            "  \"dump_textures\": %s,\n"
            "  \"log_audio\": %s,\n"
            "  \"use_mods\": %s,\n"
            "  \"unlock_npcs\": %s,\n"
            "  \"fatality_list\": %s,\n"
            "  \"custom_arenas\": %s,\n"
            "  \"resolution\": \"%ux%u\",\n"
            "  \"p1_device\": \"%s\",\n"
            "  \"p1_device_name\": \"%s\",\n"
            "  \"p2_device\": \"%s\",\n"
            "  \"p2_device_name\": \"%s\",\n"
            "  \"button_icons\": \"%s\",\n"
            "  \"mkd_data\": \"orig/mkd\"\n"
            "}\n",
            s->widescreen ? "true" : "false", s->fullscreen ? "true" : "false",
            s->skip_intro ? "true" : "false", s->dump_textures ? "true" : "false",
            s->log_audio ? "true" : "false", s->use_mods ? "true" : "false",
            s->unlock_npcs ? "true" : "false", s->fatality_list ? "true" : "false",
            s->custom_arenas ? "true" : "false",
            s->res_h ? s->res_w : (s->widescreen ? 1280u : 960u), s->res_h ? s->res_h : 720u,
            s->dev[0][0] ? s->dev[0] : "auto", s->dev_name[0], s->dev[1][0] ? s->dev[1] : "auto", s->dev_name[1],
            s->btn[0] ? s->btn : "auto");
    fclose(f);
    return true;
}

intptr_t lc_launch_game(void)
{
#ifdef _WIN32
    char cmd[1200];
    const char *bin = getenv("MKD_BIN_DIR");   /* the starter in the game folder: everything is in runtime\ */
    snprintf(cmd, sizeof(cmd), "\"%s\\mkd_pc.exe\" --recomp", bin && *bin ? bin : g_game_dir);
    STARTUPINFOA si = { sizeof(si) };
    PROCESS_INFORMATION pi = {0};
    /* mkd_pc.exe is a console program (its log); from the launcher it runs without a console window */
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, g_game_dir, &si, &pi)) return -1;
    CloseHandle(pi.hThread);
    return (intptr_t)pi.hProcess;
#else
    pid_t pid = fork();
    if (pid == 0) {
        if (chdir(g_game_dir) != 0) _exit(127);
        const char *game = getenv("MKD_GAME_LAUNCH");     /* AppImage: <AppDir>/usr/bin/mkd-game */
        if (game && *game) execl(game, game, (char *)NULL);
        if (access("./run.sh", X_OK) == 0) execl("./run.sh", "./run.sh", (char *)NULL);
        execl("./mkd_pc", "./mkd_pc", "--recomp", (char *)NULL);
        _exit(127);
    }
    return pid > 0 ? (intptr_t)pid : -1;
#endif
}
