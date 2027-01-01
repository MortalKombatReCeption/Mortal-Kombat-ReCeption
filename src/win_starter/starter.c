/* Windows starters in the game folder: "Mortal Kombat ReCeption.exe", "D3KOMP Editor.exe", "MKD Arena Editor.exe".
 * Everything else lives in <game>\runtime (game, launcher, GTK, Python, tools), so the game folder only shows these
 * three programs next to orig\, save\, mods\. Each one sets the folders the programs look for, then starts:
 *   MKD_START_LAUNCHER   runtime\mkd_launcher.exe
 *   MKD_START_PY=<name>  runtime\python\pythonw.exe runtime\tools\win_start.py <name>   (editor / arena)
 * "Mortal Kombat ReCeption.exe --game" / "--prepare ..." are for RecompLauncher (recomplauncher.json): the game
 * itself (runtime\mkd_pc.exe --recomp) or the setup step (runtime\tools\recomplauncher\prepare.py), without a window,
 * waited for, with the exit code passed on; $RECOMPLAUNCHER_DATA is then the data folder (else the game folder).
 * Built by tools/win/package_windows.sh (src/win_starter/build.sh). */
#include <windows.h>
#include <stdio.h>
#include <string.h>

static void fail(const char *what, const char *path)
{
    char m[1400];
    snprintf(m, sizeof m, "%s\n\n%s\n\nThe runtime folder must sit next to this program (copy the whole package).", what, path);
    MessageBoxA(NULL, m, "Mortal Kombat: ReCeption", MB_OK | MB_ICONERROR);
}

/* a line for RecompLauncher, which reads our standard output (a windowed program has no console) */
static void say_out(const char *what, const char *path)
{
    char m[1400];
    int k = snprintf(m, sizeof m, "%s %s\r\n", what, path);
    DWORD w;
    HANDLE h = GetStdHandle(STD_OUTPUT_HANDLE);
    if (h && h != INVALID_HANDLE_VALUE && k > 0) WriteFile(h, m, (DWORD)k, &w, NULL);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmdline, int show)
{
    (void)inst; (void)prev; (void)show;
    char game[MAX_PATH], data[MAX_PATH], rt[MAX_PATH + 16], v[MAX_PATH + 64], cmd[3 * MAX_PATH + 200], exe[MAX_PATH + 64];
    DWORD n = GetModuleFileNameA(NULL, game, sizeof game);
    while (n && game[n - 1] != '\\') n--;
    game[n ? n - 1 : 0] = 0;
    snprintf(rt, sizeof rt, "%s\\runtime", game);
    /* RecompLauncher (recomplauncher.json) gives the game a data folder of its own: orig\, save\, mods\ go there */
    DWORD dn = GetEnvironmentVariableA("RECOMPLAUNCHER_DATA", data, sizeof data);
    if (!dn || dn >= sizeof data) snprintf(data, sizeof data, "%s", game);
    else CreateDirectoryA(data, NULL);
    SetEnvironmentVariableA("MKD_DATA_DIR", data);           /* orig\, save\, mods\, bugreports\ */
    SetEnvironmentVariableA("MKD_BIN_DIR", rt);              /* mkd_pc.exe, mkd_recomp.exe, cc\ */
    snprintf(v, sizeof v, "%s\\python\\python.exe", rt);
    SetEnvironmentVariableA("MKD_PYTHON", v);                /* importer, Kreate-A-Fighter */
    snprintf(v, sizeof v, "%s\\tools", rt);
    SetEnvironmentVariableA("MKD_TOOLS_DIR", v);
    SetEnvironmentVariableA("PYTHONUTF8", "1");
    int wait = 0;                                           /* started by RecompLauncher: wait, pass the exit code */
#ifdef MKD_START_LAUNCHER
    const char *rest = cmdline ? cmdline : "";
    while (*rest == ' ') rest++;
    if (!strncmp(rest, "--game", 6) && (rest[6] == 0 || rest[6] == ' ')) {
        /* straight into the game (RecompLauncher's Play), no launcher window */
        snprintf(exe, sizeof exe, "%s\\mkd_pc.exe", rt);
        snprintf(cmd, sizeof cmd, "\"%s\" --recomp%s", exe, rest + 6);
        wait = 1;
    } else if (!strncmp(rest, "--prepare", 9) && (rest[9] == 0 || rest[9] == ' ')) {
        /* RecompLauncher's setup step: the player's disc -> <data>\orig\mkd, progress lines on stdout */
        snprintf(exe, sizeof exe, "%s\\python\\python.exe", rt);
        snprintf(cmd, sizeof cmd, "\"%s\" \"%s\\tools\\recomplauncher\\prepare.py\"%s", exe, rt, rest + 9);
        wait = 1;
    } else {
        snprintf(exe, sizeof exe, "%s\\mkd_launcher.exe", rt);
        snprintf(cmd, sizeof cmd, "\"%s\" %s", exe, rest);
    }
#else
    snprintf(exe, sizeof exe, "%s\\python\\pythonw.exe", rt);
    snprintf(cmd, sizeof cmd, "\"%s\" \"%s\\tools\\win_start.py\" %s %s", exe, rt, MKD_START_PY, cmdline ? cmdline : "");
#endif
    if (GetFileAttributesA(exe) == INVALID_FILE_ATTRIBUTES) {
        if (wait) say_out("Missing (the runtime folder must sit next to this program):", exe);
        else fail("Missing:", exe);
        return 1;
    }
    STARTUPINFOA si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    if (wait) {                                             /* the launcher reads the child's output through ours */
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
        si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
        si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    }
    if (!CreateProcessA(NULL, cmd, NULL, NULL, wait ? TRUE : FALSE, wait ? CREATE_NO_WINDOW : 0, NULL, data, &si, &pi)) {
        if (wait) {
            say_out("Could not start the game's program (Windows error)", exe);
            return 1;
        }
        snprintf(v, sizeof v, "Could not start it (Windows error %lu):", GetLastError());
        fail(v, exe);
        return 1;
    }
    CloseHandle(pi.hThread);
    DWORD code = 0;
    if (wait) {
        WaitForSingleObject(pi.hProcess, INFINITE);
        GetExitCodeProcess(pi.hProcess, &code);
    }
    CloseHandle(pi.hProcess);
    return (int)code;
}
