#include "mods.h"
#include "krnl_shim.h"
#include <ctype.h>
#include <stdio.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <dirent.h>
#include <sys/stat.h>
#endif

mkd_pc_config g_pc_cfg = {
    .patched = false,
    .widescreen = true,
    .mkd_data = ".",
    .mkda_data = "",
};

uint32_t pc_XGetVideoFlags(void)
{
    return g_pc_cfg.widescreen ? XC_VIDEO_FLAGS_WIDESCREEN : 0u;
}

/* Maps Xbox paths like "D:\\art\\subzero.ssf" to "<mkd_data>/art/subzero.ssf". */
void pc_translate_xbox_path(const char *xbox_path, char *out, size_t out_sz)
{
    const char *p = xbox_path;
    if ((p[0] == 'D' || p[0] == 'd' || p[0] == 'T' || p[0] == 't') && p[1] == ':') {
        p += 2;
    }
    while (*p == '\\' || *p == '/') p++;
    if (mods_resolve("files", p, out, out_sz)) return;
    snprintf(out, out_sz, "%s/%s", g_pc_cfg.mkd_data, p);
    for (size_t i = 0; out[i]; i++) {
        if (out[i] == '\\') out[i] = '/';
    }
}
