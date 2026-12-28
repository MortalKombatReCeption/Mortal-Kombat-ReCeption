/* Windows starters in the game folder: "Mortal Kombat ReCeption.exe", "D3KOMP Editor.exe", "MKD Arena Editor.exe".
 * Everything else lives in <game>\runtime (game, launcher, GTK, Python, tools), so the game folder only shows these
 * three programs next to orig\, save\, mods\. Each one sets the folders the programs look for, then starts:
 *   MKD_START_LAUNCHER   runtime\mkd_launcher.exe
 *   MKD_START_PY=<name>  runtime\python\pythonw.exe runtime\tools\win_start.py <name>   (editor / arena)
 * Built by tools/win/package_windows.sh (src/win_starter/build.sh). */
#include <windows.h>
#include <stdio.h>

static void fail(const char *what, const char *path)
{
    char m[1400];
    snprintf(m, sizeof m, "%s\n\n%s\n\nThe runtime folder must sit next to this program (copy the whole package).", what, path);
    MessageBoxA(NULL, m, "Mortal Kombat: ReCeption", MB_OK | MB_ICONERROR);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmdline, int show)
{
    (void)inst; (void)prev; (void)show;
    char game[MAX_PATH], rt[MAX_PATH + 16], v[MAX_PATH + 64], cmd[3 * MAX_PATH + 200], exe[MAX_PATH + 64];
    DWORD n = GetModuleFileNameA(NULL, game, sizeof game);
    while (n && game[n - 1] != '\\') n--;
    game[n ? n - 1 : 0] = 0;
    snprintf(rt, sizeof rt, "%s\\runtime", game);
    SetEnvironmentVariableA("MKD_DATA_DIR", game);           /* orig\, save\, mods\, bugreports\ */
    SetEnvironmentVariableA("MKD_BIN_DIR", rt);              /* mkd_pc.exe, mkd_recomp.exe, cc\ */
    snprintf(v, sizeof v, "%s\\python\\python.exe", rt);
    SetEnvironmentVariableA("MKD_PYTHON", v);                /* importer, Kreate-A-Fighter */
    snprintf(v, sizeof v, "%s\\tools", rt);
    SetEnvironmentVariableA("MKD_TOOLS_DIR", v);
    SetEnvironmentVariableA("PYTHONUTF8", "1");
#ifdef MKD_START_LAUNCHER
    snprintf(exe, sizeof exe, "%s\\mkd_launcher.exe", rt);
    snprintf(cmd, sizeof cmd, "\"%s\" %s", exe, cmdline ? cmdline : "");
#else
    snprintf(exe, sizeof exe, "%s\\python\\pythonw.exe", rt);
    snprintf(cmd, sizeof cmd, "\"%s\" \"%s\\tools\\win_start.py\" %s %s", exe, rt, MKD_START_PY, cmdline ? cmdline : "");
#endif
    if (GetFileAttributesA(exe) == INVALID_FILE_ATTRIBUTES) { fail("Missing:", exe); return 1; }
    STARTUPINFOA si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, game, &si, &pi)) {
        snprintf(v, sizeof v, "Could not start it (Windows error %lu):", GetLastError());
        fail(v, exe);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
