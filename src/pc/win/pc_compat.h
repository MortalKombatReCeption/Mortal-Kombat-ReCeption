/* Force-included (-include) into every mkd_pc / launcher file on Windows: the few POSIX calls mingw lacks.
 * Process handling is NOT here: it goes through proc.h. */
#ifndef MKD_PC_COMPAT_H
#define MKD_PC_COMPAT_H
#ifdef _WIN32
#include <stdlib.h>
#include <string.h>
#include <io.h>
#include <direct.h>
#include <fcntl.h>

#define mkdir(p, m) _mkdir(p)
#define pipe(fds) _pipe((fds), 1 << 16, _O_BINARY)

static inline int setenv(const char *k, const char *v, int overwrite)
{
    if (!overwrite && getenv(k)) return 0;
    return _putenv_s(k, v ? v : "");
}
static inline int unsetenv(const char *k) { return _putenv_s(k, ""); }
static inline const char *mkd_strsignal(int s)
{
    switch (s) { case 2: return "Interrupt"; case 4: return "Illegal instruction"; case 8: return "Floating point exception";
                 case 11: return "Segmentation fault"; case 15: return "Terminated"; case 22: return "Aborted"; }
    return "signal";
}
#define strsignal mkd_strsignal
#include <time.h>
#ifndef localtime_r
#define localtime_r(t, tm) (localtime_s((tm), (t)) == 0 ? (tm) : NULL)
#endif
#endif
#endif
