/* Child processes for mkd_pc: see proc.h. */
#include "proc.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>

static void quote_arg(char *o, size_t n, const char *a)
{
    size_t k = strlen(o);
    if (k + 4 >= n) return;
    if (k) o[k++] = ' ';
    o[k++] = '"';
    for (; *a && k + 3 < n; a++) { if (*a == '"') o[k++] = '\\'; o[k++] = *a; }
    o[k++] = '"'; o[k] = 0;
}
mkd_proc proc_spawn(const char *const argv[], const char *out_path)
{
    char cmd[4096] = "";
    for (int i = 0; argv[i]; i++) quote_arg(cmd, sizeof cmd, argv[i]);
    STARTUPINFOA si; PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof si); si.cb = sizeof si;
    HANDLE out = INVALID_HANDLE_VALUE;
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    if (out_path) {
        SECURITY_ATTRIBUTES sa = { sizeof sa, NULL, TRUE };
        out = CreateFileA(out_path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_ALWAYS, 0, NULL);
        si.hStdOutput = si.hStdError = out;
    } else {
        si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
        si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    }
    BOOL ok = CreateProcessA(NULL, cmd, NULL, NULL, TRUE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi);
    if (out != INVALID_HANDLE_VALUE) CloseHandle(out);
    if (!ok) { fprintf(stderr, "[pc] could not start %s (Windows error %lu)\n", argv[0], GetLastError()); return 0; }
    CloseHandle(pi.hThread);
    return (mkd_proc)pi.hProcess;
}
static int file_ok(const char *p) { DWORD a = GetFileAttributesA(p); return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY); }
mkd_proc proc_spawn_recomp(void)
{
    char exe[1100], dir[1024];
    const char *bin = getenv("MKD_BIN_DIR");
    if (!bin || !*bin) {           /* default: next to mkd_pc.exe */
        DWORD n = GetModuleFileNameA(NULL, dir, sizeof dir);
        while (n && dir[n - 1] != '\\' && dir[n - 1] != '/') n--;
        dir[n ? n - 1 : 0] = 0;
        bin = n ? dir : ".";
    }
    snprintf(exe, sizeof exe, "%s\\mkd_recomp.exe", bin);
    if (!file_ok(exe)) snprintf(exe, sizeof exe, "mkd_recomp.exe");
    if (!file_ok(exe)) { fprintf(stderr, "[pc] ERROR: mkd_recomp.exe not found next to mkd_pc.exe\n"); return 0; }
    const char *a[] = { exe, NULL };
    return proc_spawn(a, NULL);
}
int proc_poll(mkd_proc p, int wait, int *code, int *sig)
{
    if (!p) return 1;
    if (WaitForSingleObject((HANDLE)p, wait ? INFINITE : 0) != WAIT_OBJECT_0) return 0;
    DWORD c = 0;
    GetExitCodeProcess((HANDLE)p, &c);
    if (code) *code = (int)c;
    if (sig) *sig = (c >= 0xC0000000u) ? 11 : 0;      /* exception code = a crash */
    return 1;
}
void proc_signal(mkd_proc p, int what)
{
    if (!p) return;
    if (what == PROC_BUGREPORT) {
        char name[80];
        snprintf(name, sizeof name, "Local\\mkd_recomp_sig10_%lu", GetProcessId((HANDLE)p));
        HANDLE e = OpenEventA(EVENT_MODIFY_STATE, FALSE, name);
        if (e) { SetEvent(e); CloseHandle(e); }
        return;
    }
    TerminateProcess((HANDLE)p, 0);                 /* PROC_TERM = normal quit: exit code 0 */
}
int proc_clean_exit(int code, int sig) { return sig == 0 && code == 0; }
const char *proc_sig_name(int sig) { return sig ? "crash" : ""; }

#else
#include <signal.h>
#include <fcntl.h>
#include <sys/wait.h>
#include <unistd.h>

mkd_proc proc_spawn(const char *const argv[], const char *out_path)
{
    pid_t pid = fork();
    if (pid == 0) {
        if (out_path) {
            int fd = open(out_path, O_WRONLY | O_CREAT | O_APPEND, 0644);
            if (fd >= 0) { dup2(fd, 1); dup2(fd, 2); close(fd); }
        }
        signal(SIGPIPE, SIG_DFL);
        execvp(argv[0], (char *const *)argv);
        _exit(127);
    }
    return pid > 0 ? (mkd_proc)pid : 0;
}
mkd_proc proc_spawn_recomp(void)
{
    pid_t pid = fork();
    if (pid == 0) {
        /* AppImage: mkd_recomp + its 32-bit loader are in MKD_BIN_DIR (cwd = game data folder) */
        const char *bin = getenv("MKD_BIN_DIR");
        if (bin && *bin) {
            char ld[1024], lp[1024], rc[1024];
            snprintf(ld, sizeof(ld), "%s/lib32/ld-linux.so.2", bin);
            snprintf(lp, sizeof(lp), "%s/lib32", bin);
            snprintf(rc, sizeof(rc), "%s/mkd_recomp", bin);
            char *ab_args[] = { ld, "--library-path", lp, rc, NULL };
            execv(ld, ab_args);
            perror("execv MKD_BIN_DIR mkd_recomp");
        }
        if (access("./lib32/ld-linux.so.2", X_OK) == 0 && access("./mkd_recomp", R_OK) == 0) {
            char *ld_args[] = { "./lib32/ld-linux.so.2", "--library-path", "./lib32", "./mkd_recomp", NULL };
            execv("./lib32/ld-linux.so.2", ld_args);
        }
        char *args[] = { "./mkd_recomp", NULL };
        if (access("./mkd_recomp", X_OK) == 0) execv("./mkd_recomp", args);
        if (access("./build/recomp/mkd_recomp", X_OK) == 0) execv("./build/recomp/mkd_recomp", args);
        perror("execv mkd_recomp");
        _exit(127);
    }
    return pid > 0 ? (mkd_proc)pid : 0;
}
int proc_poll(mkd_proc p, int wait, int *code, int *sig)
{
    if (p <= 0) return 1;
    int st = 0;
    if (waitpid((pid_t)p, &st, wait ? 0 : WNOHANG) != (pid_t)p) return 0;
    if (code) *code = WIFEXITED(st) ? WEXITSTATUS(st) : 0;
    if (sig) *sig = WIFSIGNALED(st) ? WTERMSIG(st) : 0;
    return 1;
}
void proc_signal(mkd_proc p, int what)
{
    if (p <= 0) return;
    kill((pid_t)p, what == PROC_BUGREPORT ? SIGUSR1 : what == PROC_KILL ? SIGKILL : SIGTERM);
}
int proc_clean_exit(int code, int sig)
{
    return (sig == 0 && code == 0) || sig == SIGTERM || sig == SIGINT || sig == SIGHUP;
}
const char *proc_sig_name(int sig) { return strsignal(sig); }
#endif
