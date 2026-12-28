/* Child processes for mkd_pc, the same calls on Linux and Windows.
 * Linux: fork/exec/waitpid/kill. Windows: CreateProcess, process handles, and the named events the Windows
 * mkd_recomp (src/recomp/win/px_win.c) waits on in place of Linux signals. */
#ifndef MKD_PROC_H
#define MKD_PROC_H
#include <stdint.h>

typedef intptr_t mkd_proc;          /* 0 = none */

/* argv[0] = program. out_path: stdout + stderr of the child go to that file (NULL = inherit ours). */
mkd_proc proc_spawn(const char *const argv[], const char *out_path);
/* argv for mkd_recomp in this install (AppImage dir, 32-bit loader on Linux, .exe on Windows); 0 = not found */
mkd_proc proc_spawn_recomp(void);
/* 1 = exited (code / sig filled: sig != 0 = killed by that signal, Windows: crash exception code in code),
 * 0 = still running. wait = block until it exits. */
int proc_poll(mkd_proc p, int wait, int *code, int *sig);
enum { PROC_BUGREPORT = 10, PROC_TERM = 15, PROC_KILL = 9 };
void proc_signal(mkd_proc p, int what);
/* exit of the child counts as a normal quit (no crash report) */
int proc_clean_exit(int code, int sig);
const char *proc_sig_name(int sig);

#endif
