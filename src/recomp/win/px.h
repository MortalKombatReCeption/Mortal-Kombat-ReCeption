/* Windows build of mkd_recomp: force-included (gcc -include) before recomp_host.c / debug_cheats.c.
 * The recomp declares its own Linux libc / POSIX prototypes; on Windows many of those names exist in the CRT with
 * different behaviour (open flags, text mode, ...), so every one of them is renamed to a px_ function that
 * src/recomp/win/px_win.c implements with Linux semantics. Plain C library calls that behave the same
 * (printf, snprintf, getenv, malloc, mem*, str*) are left alone. */
#ifndef MKD_PX_H
#define MKD_PX_H
#define MKD_WIN 1

#define open        px_open
#define read        px_read
#define write       px_write
#define lseek       px_lseek
#define close       px_close
#define ftruncate   px_ftruncate
#define access      px_access
#define mkdir       px_mkdir
#define getcwd      px_getcwd
#define getpid      px_getpid
#define dprintf     px_dprintf
#define printf      px_printf     /* one write per call: lines are never cut */
#define _exit       px_exit
#define mmap        px_mmap
#define mprotect    px_mprotect
#define mallopt     px_mallopt
#define memalign    px_memalign
#define syscall     px_syscall
#define sigaction   px_sigaction
#define setitimer   px_setitimer
#define alarm       px_alarm
#define usleep      px_usleep
#define opendir     px_opendir
#define readdir     px_readdir
#define closedir    px_closedir
#define strcasecmp  px_strcasecmp
#define strncasecmp px_strncasecmp
#define pthread_create px_pthread_create
#define pthread_exit   px_pthread_exit
#define pthread_detach px_pthread_detach
#define pthread_self   px_pthread_self

/* Xbox fs: fields (Windows owns FS): the values the XBE reads at fs:<off> live in Win32 TLS slots, see
 * px_xfs_set / px_xfs_get and px_patch_fs (rewrites the XBE's fs:<off> instructions to those slots). */
void px_xfs_set(unsigned off, unsigned value);
unsigned px_xfs_get(unsigned off);
int px_patch_fs(unsigned base, unsigned size);
unsigned px_thread_key(void);          /* per-thread id for the critical-section owner field */
void px_step(const char *what);         /* Windows bring-up: "got here" marker straight to stderr */
#define PX_STEP(s) px_step(s)
#endif
