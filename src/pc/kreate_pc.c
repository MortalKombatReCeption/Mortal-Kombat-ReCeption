/* Kreate-A-Fighter, mkd_pc side: when the builder screen (src/recomp/kreate.inc.c) asks, run
 * tools/mka/kreate_make.py <recipe> <game folder> in the background and answer when it is done.
 * Python and the tools: MKD_PYTHON / MKD_TOOLS_DIR (the AppImage), else python3 and ./tools. Its output goes to
 * bugreports/kreate_log.txt. */
#include "kreate_pc.h"
#include "proc.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static mkd_proc g_pid;
static uint32_t g_seq;

static void answer(MkdBridge *b, const char *why)
{
    char done[600];
    snprintf(done, sizeof(done), "%s.done", (const char *)b->kreate_recipe);
    FILE *f = fopen(done, "w");
    if (f) { fprintf(f, "%s\n", why); fclose(f); }
    fprintf(stderr, "[kreate] %s\n", why);
}

void kreate_pc_tick(MkdBridge *b)
{
    if (!b) return;
    if (g_pid) {
        int code = 0, sig = 0;
        if (!proc_poll(g_pid, 0, &code, &sig)) return;
        g_pid = 0;
        if (sig || code != 0) answer(b, "THE FIGHTER MAKER STOPPED. SEE BUGREPORTS/KREATE_LOG.TXT");
        b->kreate_ack_seq = g_seq;
        return;
    }
    if (b->kreate_req_seq == b->kreate_ack_seq) return;
    g_seq = b->kreate_req_seq;
    char recipe[600], py[1100], script[1200], game[1100];
    snprintf(recipe, sizeof(recipe), "%s", (const char *)b->kreate_recipe);
    unlink(strcat(strcpy(script, recipe), ".done"));
    const char *p = getenv("MKD_PYTHON"), *t = getenv("MKD_TOOLS_DIR");
#ifdef _WIN32
    if (!(p && *p) && access("python/python.exe", 0) == 0) p = "python/python.exe";   /* bundled next to the game */
    setenv("PYTHONUTF8", "1", 0);        /* the tools read and write UTF-8, as on Linux (Windows' default is cp1252) */
    snprintf(py, sizeof(py), "%s", p && *p ? p : "python");
#else
    snprintf(py, sizeof(py), "%s", p && *p ? p : "python3");
#endif
    snprintf(script, sizeof(script), "%s/mka/kreate_make.py", t && *t ? t : "./tools");
    const char *g = getenv("MKD_KREATE_GAME");               /* test aid: where the new mod goes (default: the game folder) */
    if (g && *g) snprintf(game, sizeof(game), "%s", g);
    else if (!getcwd(game, sizeof(game))) snprintf(game, sizeof(game), ".");
    struct stat sb;
    if (stat(script, &sb) != 0) { answer(b, "THE FIGHTER MAKER IS MISSING (TOOLS/MKA/KREATE_MAKE.PY)"); b->kreate_ack_seq = g_seq; return; }
    fprintf(stderr, "[kreate] making a fighter: %s %s %s\n", py, script, recipe);
    mkdir("bugreports", 0755);
    remove("bugreports/kreate_log.txt");
    const char *argv[] = { py, "-u", script, recipe, game, NULL };
    mkd_proc pid = proc_spawn(argv, "bugreports/kreate_log.txt");
    if (!pid) { answer(b, "COULD NOT START THE FIGHTER MAKER"); b->kreate_ack_seq = g_seq; return; }
    g_pid = pid;
}
