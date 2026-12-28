/* Windows layer for mkd_recomp (built with llvm-mingw, i686). Implements the px_ functions px.h renames the
 * recomp's Linux libc / POSIX calls to, with the Linux behaviour the recomp expects (open flags, struct layouts of
 * stat64 / dirent / sigaction / ucontext, the handful of raw syscalls it makes), plus the Xbox fs: emulation.
 *
 * Process layout (docs/WINDOWS_PORT.md): mkd_recomp.exe (src/recomp/win/starter.c) owns 0x10000..0x08000000 and
 * calls mkd_recomp_main() of this DLL (mkd_recomp_core.dll, linked high), which runs the recomp's _start(). */
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <signal.h>
#include <time.h>
#include <direct.h>
#include <sys/stat.h>

typedef unsigned int u32;
typedef unsigned char u8;

void _start(int argc, char **argv);           /* the recomp's entry (recomp_host.c) */

static DWORD g_main_tid;
static void raw_err(const char *m);
static void trace(const char *b, int n);
static void px_init(void);

__declspec(dllexport) void mkd_recomp_main(void)
{
    /* the recomp's jumps to fixed XBE addresses are relative and were resolved for this base: the DLL must not move */
    if ((size_t)GetModuleHandleA("mkd_recomp_core.dll") != 0x60000000u) {
        MessageBoxA(NULL, "mkd_recomp_core.dll could not be loaded at its fixed address 0x60000000.",
                    "mkd_recomp", MB_OK | MB_ICONERROR);
        TerminateProcess(GetCurrentProcess(), 5);
    }
    px_init();
    fprintf(stderr, "[px] mkd_recomp_core started (pid %lu)\n", GetCurrentProcessId());
    _start(0, 0);
    raw_err("[px] the game code returned\n");
    fflush(NULL);
    TerminateProcess(GetCurrentProcess(), 0);
}

/* ------------------------------------------------------------------ Xbox fs: fields */
/* Offsets the XBE reads through fs: (tools/win/fs_scan.py): 0x04 TLS array, 0x18 self, 0x20 Prcb, 0x24 IRQL (byte),
 * 0x28 current thread, 0x58. fs:0 (the SEH chain) has the same meaning as in the Win32 TEB and is left alone. */
static const u32 k_xfs_off[] = { 0x04, 0x18, 0x20, 0x24, 0x28, 0x58 };
#define NXFS (sizeof k_xfs_off / sizeof k_xfs_off[0])
static DWORD g_xfs_slot[NXFS];

static int xfs_index(u32 off)
{
    for (u32 i = 0; i < NXFS; i++) if (k_xfs_off[i] == (off & ~3u)) return (int)i;
    return -1;
}
void px_xfs_set(unsigned off, unsigned value)
{
    int i = xfs_index(off);
    if (i >= 0) TlsSetValue(g_xfs_slot[i], (void *)(size_t)value);
}
unsigned px_xfs_get(unsigned off)
{
    int i = xfs_index(off);
    return i >= 0 ? (u32)(size_t)TlsGetValue(g_xfs_slot[i]) : 0u;
}
/* Rewrite `fs:[off]` (6/7/8-byte forms with a 32-bit displacement) to `fs:[0xE10 + 4*slot + (off&3)]`: the Win32
 * TEB's TlsSlots, i.e. TlsGetValue(slot). Same length, so code around it is untouched. */
static void thread_probe(const char *when);
/* The XBE is loaded over mkd_recomp.exe's own first page (both live at 0x10000), but Windows keeps reading the
 * program header there (CreateThread takes the stack sizes from it; without it no thread can start). The real header
 * is saved at startup, put back as a copy in the image's last page (0x08001000, above the game heap), and the XBE
 * page gets the two things Windows checks: "MZ" at +0 and the header offset at +0x3C. Both bytes sit in the XBE
 * magic / signature, which the game does not read at run time. */
#define PX_PE_COPY 0x08001000u
static u8 g_pe_hdr[0x400];
static void save_pe_header(void) { memcpy(g_pe_hdr, (void *)GetModuleHandleA(NULL), sizeof g_pe_hdr); }
static void restore_pe_header(void)
{
    u8 *img = (u8 *)GetModuleHandleA(NULL);
    DWORD old;
    VirtualProtect((void *)PX_PE_COPY, sizeof g_pe_hdr, PAGE_READWRITE, &old);
    memcpy((void *)PX_PE_COPY, g_pe_hdr, sizeof g_pe_hdr);
    VirtualProtect(img, 0x40, PAGE_EXECUTE_READWRITE, &old);
    img[0] = 'M'; img[1] = 'Z';
    *(u32 *)(img + 0x3C) = (PX_PE_COPY - (u32)(size_t)img) + *(u32 *)(g_pe_hdr + 0x3C);
}
int px_patch_fs(unsigned base, unsigned size)
{
    restore_pe_header();
    thread_probe("after the XBE is loaded");
    u8 *p = (u8 *)(size_t)base, *end = p + size;
    int n = 0;
    for (; p + 8 <= end; p++) {
        if (p[0] != 0x64) continue;
        u32 at;                                         /* offset of the disp32 */
        if (p[1] == 0xA1 || p[1] == 0xA3) at = 2;                               /* mov eax, fs:[m] / mov fs:[m], eax */
        else if ((p[1] == 0x8B || p[1] == 0x89 || p[1] == 0x8A || p[1] == 0x88) && (p[2] & 0xC7) == 0x05) at = 3;
        else if (p[1] == 0xC6 && p[2] == 0x05) at = 3;                          /* mov byte fs:[m], imm8 */
        else if (p[1] == 0xFF && p[2] == 0x35) at = 3;                          /* push fs:[m] */
        else if (p[1] == 0x0F && p[2] == 0xB6 && p[3] == 0x05) at = 4;          /* movzx eax, byte fs:[m] */
        else continue;
        u32 off = *(u32 *)(p + at);
        int i = xfs_index(off);
        if (i < 0 || off > 0x58) continue;
        if (g_xfs_slot[i] >= 64) return -1;
        *(u32 *)(p + at) = 0xE10u + 4u * g_xfs_slot[i] + (off & 3u);
        n++;
    }
    return n;
}
unsigned px_thread_key(void) { return (u32)(size_t)NtCurrentTeb(); }

/* ------------------------------------------------------------------ files */
#define PX_SHM_BASE 1000
typedef struct { int used; HANDLE map; u32 size; char name[96]; } PxShm;
static PxShm g_shm[8];

static void slashes(char *s) { for (; *s; s++) if (*s == '\\') *s = '/'; }

int px_open(const char *path, int flags, ...)
{
    int mode = 0644;
    va_list ap; va_start(ap, flags); if (flags & 0100) mode = va_arg(ap, int); va_end(ap);
    char tmpf[MAX_PATH];
    if (!strncmp(path, "/dev/shm/mkd_arena_", 19)) {    /* arena menu pictures from mkd_pc: plain files in %TEMP% */
        DWORD k = GetTempPathA(MAX_PATH - 40, tmpf);
        snprintf(tmpf + k, MAX_PATH - k, "%s", path + 9);
        path = tmpf;
    } else
    if (!strncmp(path, "/dev/shm/", 9)) {                /* the bridge: a named file mapping, made at ftruncate */
        for (int i = 0; i < 8; i++) if (!g_shm[i].used) {
            memset(&g_shm[i], 0, sizeof g_shm[i]);
            g_shm[i].used = 1;
            snprintf(g_shm[i].name, sizeof g_shm[i].name, "Local\\%s", path + 9);
            g_shm[i].map = OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, g_shm[i].name);
            return PX_SHM_BASE + i;
        }
        return -1;
    }
    {   DWORD at = GetFileAttributesA(path);           /* Linux opens directories read-only; Windows can't: */
        if (at != INVALID_FILE_ATTRIBUTES && (at & FILE_ATTRIBUTE_DIRECTORY))   /* stand-in descriptor */
            return (flags & 3) ? -1 : _open("NUL", _O_RDONLY | _O_BINARY | _O_NOINHERIT);
    }
    int f = _O_BINARY | _O_NOINHERIT;
    switch (flags & 3) { case 0: f |= _O_RDONLY; break; case 1: f |= _O_WRONLY; break; default: f |= _O_RDWR; }
    if (flags & 0100) f |= _O_CREAT;
    if (flags & 0200) f |= _O_EXCL;
    if (flags & 01000) f |= _O_TRUNC;
    if (flags & 02000) f |= _O_APPEND;
    (void)mode;
    return _open(path, f, _S_IREAD | _S_IWRITE);
}
static PxShm *shm_of(int fd) { return fd >= PX_SHM_BASE && fd < PX_SHM_BASE + 8 && g_shm[fd - PX_SHM_BASE].used ? &g_shm[fd - PX_SHM_BASE] : 0; }
int px_read(int fd, void *b, u32 n) { return shm_of(fd) ? -1 : _read(fd, b, n); }
int px_write(int fd, const void *b, u32 n) { return shm_of(fd) ? -1 : _write(fd, b, n); }
long px_lseek(int fd, long off, int wh) { return shm_of(fd) ? -1 : _lseek(fd, off, wh); }
int px_close(int fd)
{
    PxShm *s = shm_of(fd);
    if (s) { s->used = 0; return 0; }               /* the mapping handle stays open: views keep it alive anyway */
    return _close(fd);
}
int px_ftruncate(int fd, long len)
{
    PxShm *s = shm_of(fd);
    if (!s) return _chsize(fd, len);
    if (!s->map) s->map = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, (DWORD)len, s->name);
    s->size = (u32)len;
    return s->map ? 0 : -1;
}
int px_access(const char *path, int mode) { return _access(path, mode & 6); }
int px_mkdir(const char *path, u32 mode) { (void)mode; return CreateDirectoryA(path, NULL) ? 0 : -1; }
char *px_getcwd(char *buf, u32 size) { char *r = _getcwd(buf, (int)size); if (r) slashes(r); return r; }
int px_getpid(void) { return (int)GetCurrentProcessId(); }
void px_exit(int code)
{
    char b[80];
    snprintf(b, sizeof b, "[px] _exit(%d) from %p\n", code, __builtin_return_address(0));
    DWORD w; WriteFile(GetStdHandle(STD_ERROR_HANDLE), b, (DWORD)strlen(b), &w, NULL);
    TerminateProcess(GetCurrentProcess(), (UINT)code);
}
int px_dprintf(int fd, const char *fmt, ...)
{
    char b[4096];
    va_list ap; va_start(ap, fmt);
    int n = vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    if (n > (int)sizeof b - 1) n = sizeof b - 1;
    return n > 0 ? _write(fd, b, (unsigned)n) : n;
}
int px_strcasecmp(const char *a, const char *b) { return _stricmp(a, b); }
int px_strncasecmp(const char *a, const char *b, u32 n) { return _strnicmp(a, b, n); }

/* directories: readdir returns a Linux i386 struct dirent: d_type at +10, d_name at +11 */
typedef struct { HANDLE h; WIN32_FIND_DATAA fd; int first; u8 ent[11 + MAX_PATH + 1]; } PxDir;
void *px_opendir(const char *name)
{
    char pat[MAX_PATH + 4];
    snprintf(pat, sizeof pat, "%s/*", name && name[0] ? name : ".");
    PxDir *d = (PxDir *)calloc(1, sizeof *d);
    if (!d) return 0;
    d->h = FindFirstFileA(pat, &d->fd);
    if (d->h == INVALID_HANDLE_VALUE) { free(d); return 0; }
    d->first = 1;
    return d;
}
void *px_readdir(void *dirp)
{
    PxDir *d = (PxDir *)dirp;
    if (!d) return 0;
    if (!d->first && !FindNextFileA(d->h, &d->fd)) return 0;
    d->first = 0;
    memset(d->ent, 0, 11);
    d->ent[10] = (d->fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ? 4 : 8;   /* DT_DIR / DT_REG */
    snprintf((char *)d->ent + 11, MAX_PATH + 1, "%s", d->fd.cFileName);
    return d->ent;
}
int px_closedir(void *dirp) { PxDir *d = (PxDir *)dirp; if (d) { FindClose(d->h); free(d); } return 0; }

/* ------------------------------------------------------------------ memory */
static DWORD prot_win(int prot)
{
    switch (prot & 7) {
    case 0: return PAGE_NOACCESS;
    case 1: return PAGE_READONLY;
    case 2: case 3: return PAGE_READWRITE;
    case 4: return PAGE_EXECUTE;
    case 5: return PAGE_EXECUTE_READ;
    default: return PAGE_EXECUTE_READWRITE;
    }
}
/* Fixed mappings: memory already ours (the starter's image range 0x10000..0x08000000, or an earlier mapping) gets
 * new protection and is zeroed, free ranges are allocated. */
/* Fixed Xbox ranges the recomp maps (GPU memory, NV2A / APU registers), reserved at the very start of the process,
 * before Windows can place thread stacks or other allocations there. */
static const u32 k_res[][2] = { { 0x80000000u, 0x04000000u }, { 0xFD000000u, 0x01000000u }, { 0xFE800000u, 0x00100000u },
                                { 0xFEC00000u, 0x00010000u }, { 0xFEF00000u, 0x00010000u } };
#define NRES (sizeof k_res / sizeof k_res[0])
static int g_res_ok[NRES];
static void reserve_xbox_ranges(void)
{
    for (u32 i = 0; i < NRES; i++) {
        g_res_ok[i] = VirtualAlloc((void *)(size_t)k_res[i][0], k_res[i][1], MEM_RESERVE, PAGE_NOACCESS) != NULL;
        if (!g_res_ok[i]) {
            MEMORY_BASIC_INFORMATION mi; char b[200];
            VirtualQuery((void *)(size_t)k_res[i][0], &mi, sizeof mi);
            snprintf(b, sizeof b, "[px] could not reserve %08X+%X (error %lu; state %lX type %lX at allocation %p)\n",
                     k_res[i][0], k_res[i][1], GetLastError(), mi.State, mi.Type, mi.AllocationBase);
            raw_err(b);
        }
    }
}
static int map_fixed(u8 *a, u32 len, DWORD pr)
{
    u8 *e = a + len;
    /* Only the starter's own range (mkd_recomp.exe image: 0x10000..0x08002000) may be re-used. Anywhere else the
     * memory must be free: Windows may have put a thread stack, a TEB or a DLL there, and zeroing it would wipe it. */
    u8 *img = (u8 *)GetModuleHandleA(NULL);
    u32 img_end = 0x08002000u;
    int ours = a >= img && e <= (u8 *)(size_t)img_end;
    for (int i = 0; i < NRES && !ours; i++) ours = (u32)(size_t)a >= k_res[i][0] && (u32)(size_t)e <= k_res[i][0] + k_res[i][1] && g_res_ok[i];
    if (!ours) {
        for (u8 *q = a; q < e; ) {
            MEMORY_BASIC_INFORMATION mi;
            if (!VirtualQuery(q, &mi, sizeof mi)) break;
            if (mi.State != MEM_FREE) {
                char b[200];
                snprintf(b, sizeof b, "[px] fixed map %p+%X: %p is in use (%s, allocation %p, %lX bytes) - not overwritten\n",
                         (void *)a, len, (void *)q, mi.Type == MEM_IMAGE ? "image" : mi.Type == MEM_MAPPED ? "mapped" : "private",
                         mi.AllocationBase, (unsigned long)mi.RegionSize);
                raw_err(b);
                return -1;
            }
            q = (u8 *)mi.BaseAddress + mi.RegionSize;
        }
        if (!VirtualAlloc(a, len, MEM_RESERVE | MEM_COMMIT, pr)) return -1;
        return 0;
    }
    while (a < e) {
        MEMORY_BASIC_INFORMATION mi;
        if (!VirtualQuery(a, &mi, sizeof mi)) return -1;
        u8 *re = (u8 *)mi.BaseAddress + mi.RegionSize;
        if (re > e) re = e;
        u32 n = (u32)(re - a);
        if (mi.State == MEM_FREE) {
            if (!VirtualAlloc(a, n, MEM_RESERVE | MEM_COMMIT, pr)) return -1;
        } else {
            DWORD old;
            if (mi.State == MEM_RESERVE && !VirtualAlloc(a, n, MEM_COMMIT, pr)) return -1;
            if (!VirtualProtect(a, n, PAGE_READWRITE, &old)) return -1;
            memset(a, 0, n);
            if (pr != PAGE_READWRITE && !VirtualProtect(a, n, pr, &old)) return -1;
        }
        a = re;
    }
    return 0;
}
void *px_mmap(void *addr, u32 len, int prot, int flags, int fd, long off)
{
    DWORD pr = prot_win(prot);
    if (flags & 1) {                                   /* MAP_SHARED: the bridge */
        PxShm *s = shm_of(fd);
        if (!s || !s->map) return (void *)-1;
        void *v = MapViewOfFile(s->map, FILE_MAP_ALL_ACCESS, 0, (DWORD)off, len);
        return v ? v : (void *)-1;
    }
    u8 *p;
    if (flags & 0x100010) {                            /* MAP_FIXED / MAP_FIXED_NOREPLACE */
        if (map_fixed((u8 *)addr, len, (flags & 0x20) ? pr : PAGE_READWRITE)) {
            fprintf(stderr, "[px] mmap fixed %p + %x failed (%lu)\n", addr, len, GetLastError());
            return (void *)-1;
        }
        p = (u8 *)addr;
    } else {
        p = (u8 *)VirtualAlloc(NULL, len, MEM_RESERVE | MEM_COMMIT, (flags & 0x20) ? pr : PAGE_READWRITE);
        if (!p) return (void *)-1;
    }
    if (!(flags & 0x20) && fd >= 0) {                  /* private file mapping: read it in */
        long at = _lseek(fd, 0, SEEK_CUR);
        _lseek(fd, off, SEEK_SET);
        _read(fd, p, len);
        _lseek(fd, at, SEEK_SET);
        DWORD old;
        if (pr != PAGE_READWRITE) VirtualProtect(p, len, pr, &old);
    }
    return p;
}
int px_mprotect(void *addr, unsigned len, int prot)
{
    DWORD old;
    return VirtualProtect(addr, len, prot_win(prot), &old) ? 0 : -1;
}
int px_mallopt(int a, int b) { (void)a; (void)b; return 1; }
void *px_memalign(u32 align, u32 sz)
{
    /* blocks from memalign are freed with free(): over-allocate from malloc is not possible, so these come from
     * VirtualAlloc (page aligned) and are never freed (free() on them would be wrong; see callers) */
    (void)align;
    return VirtualAlloc(NULL, sz ? sz : 1, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
}

/* ------------------------------------------------------------------ threads */
typedef struct { void *(*fn)(void *); void *arg; u32 xfs[NXFS]; } PxThr;
static DWORD WINAPI thr_start(LPVOID p)
{
    { ULONG g = 64 * 1024; SetThreadStackGuarantee(&g); }
    PxThr t = *(PxThr *)p;
    free(p);
    for (u32 i = 0; i < NXFS; i++) TlsSetValue(g_xfs_slot[i], (void *)(size_t)t.xfs[i]);  /* like Linux: inherit fs */
    t.fn(t.arg);
    return 0;
}
int px_pthread_create(u32 *th, const void *attr, void *(*fn)(void *), void *arg)
{
    (void)attr;
    PxThr *t = (PxThr *)malloc(sizeof *t);
    if (!t) return -1;
    t->fn = fn; t->arg = arg;
    for (u32 i = 0; i < NXFS; i++) t->xfs[i] = (u32)(size_t)TlsGetValue(g_xfs_slot[i]);
    DWORD id;
    HANDLE h = CreateThread(NULL, 8u << 20, thr_start, t, STACK_SIZE_PARAM_IS_A_RESERVATION, &id);
    if (!h) { free(t); return -1; }
    CloseHandle(h);
    if (th) *th = id;
    return 0;
}
void px_pthread_exit(void *r) { ExitThread((DWORD)(size_t)r); }
int px_pthread_detach(u32 th) { (void)th; return 0; }
u32 px_pthread_self(void) { return GetCurrentThreadId(); }
int px_usleep(u32 us)
{
    if (us < 1000) { SwitchToThread(); return 0; }
    Sleep(us / 1000);
    return 0;
}

/* ------------------------------------------------------------------ signals (from Windows exceptions) */
typedef void (*PxHandler)(int, void *, void *);
static PxHandler g_sig[32];

/* Linux i386 ucontext: gregs at +20: GS FS ES DS EDI ESI EBP ESP EBX EDX ECX EAX TRAPNO ERR EIP CS EFL UESP SS */
static void ctx_to_uc(const CONTEXT *c, u32 *uc)
{
    memset(uc, 0, 96 * 4);
    u32 *g = uc + 5;
    g[0] = c->SegGs; g[1] = c->SegFs; g[2] = c->SegEs; g[3] = c->SegDs;
    g[4] = c->Edi; g[5] = c->Esi; g[6] = c->Ebp; g[7] = c->Esp; g[8] = c->Ebx; g[9] = c->Edx; g[10] = c->Ecx;
    g[11] = c->Eax; g[14] = c->Eip; g[15] = c->SegCs; g[16] = c->EFlags; g[17] = c->Esp; g[18] = c->SegSs;
}
static void uc_to_ctx(const u32 *uc, CONTEXT *c)
{
    const u32 *g = uc + 5;
    c->Edi = g[4]; c->Esi = g[5]; c->Ebp = g[6]; c->Esp = g[7]; c->Ebx = g[8]; c->Edx = g[9]; c->Ecx = g[10];
    c->Eax = g[11]; c->Eip = g[14]; c->EFlags = g[16];
}
static void exc_log(const char *what, EXCEPTION_POINTERS *ep)
{
    static volatile LONG n;
    if (InterlockedIncrement(&n) > 40) return;
    const CONTEXT *c = ep->ContextRecord;
    const EXCEPTION_RECORD *r = ep->ExceptionRecord;
    char b[400];
    int k = snprintf(b, sizeof b, "[px] %s: code %08lX at EIP %08lX (addr %08lX) thread %lu  eax %08lX ebx %08lX ecx %08lX "
                     "edx %08lX esi %08lX edi %08lX ebp %08lX esp %08lX\n", what, r->ExceptionCode, c->Eip,
                     r->NumberParameters >= 2 ? (unsigned long)r->ExceptionInformation[1] : 0ul, GetCurrentThreadId(),
                     c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi, c->Ebp, c->Esp);
    DWORD w;
    WriteFile(GetStdHandle(STD_ERROR_HANDLE), b, (DWORD)k, &w, NULL);
}
static LONG WINAPI px_unhandled(EXCEPTION_POINTERS *ep) { exc_log("UNHANDLED", ep); return EXCEPTION_CONTINUE_SEARCH; }
static void raw_err(const char *m) { trace(m, (int)strlen(m)); DWORD w; WriteFile(GetStdHandle(STD_ERROR_HANDLE), m, (DWORD)strlen(m), &w, NULL); }
static void __cdecl px_badparam(const wchar_t *e, const wchar_t *f, const wchar_t *fi, unsigned line, uintptr_t r)
{
    (void)e; (void)f; (void)fi; (void)line; (void)r;
    char b[160];
    snprintf(b, sizeof b, "[px] C runtime: invalid parameter (called from %p)\n", __builtin_return_address(0));
    raw_err(b);
}
static volatile LONG g_lines;
/* Second log that does not go through WriteFile: a 4 MB memory-mapped file (%TEMP%\mkd_recomp_trace.txt). Lines are
 * copied into the view; Windows writes the pages out itself, so a filter that holds up WriteFile can't stop it. */
static char *g_tr; static volatile LONG g_tr_pos;
#define TR_SIZE (4u << 20)
static void trace_open(void)
{
    char p[MAX_PATH];
    DWORD k = GetTempPathA(MAX_PATH - 32, p);
    lstrcpyA(p + k, "mkd_recomp_trace.txt");
    HANDLE f = CreateFileA(p, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, CREATE_ALWAYS, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return;
    HANDLE m = CreateFileMappingA(f, NULL, PAGE_READWRITE, 0, TR_SIZE, NULL);
    if (m) g_tr = (char *)MapViewOfFile(m, FILE_MAP_WRITE, 0, 0, TR_SIZE);
    if (g_tr) memset(g_tr, ' ', TR_SIZE);
}
static void trace(const char *b, int n)
{
    if (!g_tr || n <= 0) return;
    LONG at = InterlockedExchangeAdd(&g_tr_pos, n);
    if ((u32)at + (u32)n > TR_SIZE - 2) return;
    for (int i = 0; i < n; i++) g_tr[at + i] = b[i];
}
int px_printf(const char *fmt, ...)
{
    char b[4096];
    va_list ap; va_start(ap, fmt);
    int n = vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    if (n < 0) return n;
    if (n > (int)sizeof b - 1) n = sizeof b - 1;
    trace(b, n);
    DWORD w;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), b, (DWORD)n, &w, NULL);
    InterlockedIncrement(&g_lines);
    return n;
}
/* Every 3 s: is the main thread using CPU (busy loop) or not (waiting)? Lock-free on purpose: no C runtime (its first
 * call in a thread allocates, which waits for the heap lock), no loader lock; own file %TEMP%\mkd_recomp_heartbeat.txt. */
static int hb_num(char *o, unsigned long long v) { char t[24]; int n = 0, k = 0; do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v); while (n) o[k++] = t[--n]; return k; }
static int hb_str(char *o, const char *s) { int k = 0; while (s[k]) { o[k] = s[k]; k++; } return k; }
static HANDLE g_hb_file = INVALID_HANDLE_VALUE;
static DWORD WINAPI heartbeat(LPVOID p)
{
    HANDLE th = (HANDLE)p;
    unsigned long long last = 0;
    DWORD w0;
    WriteFile(g_hb_file, "heartbeat thread started\r\n", 26, &w0, NULL);
    for (int k = 0; k < 25; k++) {
        WriteFile(g_hb_file, "sleeping\r\n", 10, &w0, NULL);
        Sleep(3000);
        trace("woke\r\n", 6);
        WriteFile(g_hb_file, "woke\r\n", 6, &w0, NULL);
        FILETIME c, e, kt, ut;
        unsigned long long cpu = 0, kern = 0;
        if (GetThreadTimes(th, &c, &e, &kt, &ut)) {
            kern = ((unsigned long long)kt.dwHighDateTime << 32 | kt.dwLowDateTime) / 10000ULL;
            cpu = kern + ((unsigned long long)ut.dwHighDateTime << 32 | ut.dwLowDateTime) / 10000ULL;
        }
        DWORD ex = 0; GetExitCodeThread(th, &ex);
        char b[200]; int n = 0;
        n += hb_str(b + n, "heartbeat "); n += hb_num(b + n, (unsigned)k);
        n += hb_str(b + n, ": main thread CPU "); n += hb_num(b + n, cpu);
        n += hb_str(b + n, " ms (+"); n += hb_num(b + n, cpu - last);
        n += hb_str(b + n, ", kernel "); n += hb_num(b + n, kern);
        n += hb_str(b + n, " ms), "); n += hb_str(b + n, ex == STILL_ACTIVE ? "alive" : "ended");
        n += hb_str(b + n, ", log lines "); n += hb_num(b + n, (unsigned)g_lines);
        b[n++] = '\r'; b[n++] = '\n';
        last = cpu;
        trace(b, n);
        DWORD w; WriteFile(g_hb_file, b, (DWORD)n, &w, NULL);
    }
    return 0;
}
void px_step(const char *what)
{
    char b[120];
    snprintf(b, sizeof b, "[px] step %s (%lu ms)\n", what, GetTickCount());
    raw_err(b);
}
static void px_atexit(void) { raw_err("[px] exit() called\n"); }
static LONG WINAPI px_veh(EXCEPTION_POINTERS *ep)
{
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    int sig;
    if (code != EXCEPTION_SINGLE_STEP && code != 0x406D1388u && code != 0x40010006u && code != 0x4001000Au)
        exc_log("exception", ep);
    switch (code) {
    case EXCEPTION_ACCESS_VIOLATION: case EXCEPTION_STACK_OVERFLOW: case EXCEPTION_IN_PAGE_ERROR: sig = 11; break;
    case EXCEPTION_ILLEGAL_INSTRUCTION: case EXCEPTION_PRIV_INSTRUCTION: sig = 4; break;
    case EXCEPTION_INT_DIVIDE_BY_ZERO: case EXCEPTION_INT_OVERFLOW: case EXCEPTION_FLT_DIVIDE_BY_ZERO:
    case EXCEPTION_FLT_INVALID_OPERATION: case EXCEPTION_FLT_OVERFLOW: sig = 8; break;
    case EXCEPTION_SINGLE_STEP: sig = 5; break;
    default: return EXCEPTION_CONTINUE_SEARCH;
    }
    if (!g_sig[sig]) return EXCEPTION_CONTINUE_SEARCH;
    u32 info[32] = { 0 }, uc[96];
    info[0] = (u32)sig;
    if (code == EXCEPTION_ACCESS_VIOLATION && ep->ExceptionRecord->NumberParameters >= 2)
        info[3] = (u32)ep->ExceptionRecord->ExceptionInformation[1];          /* si_addr */
    ctx_to_uc(ep->ContextRecord, uc);
    g_sig[sig](sig, info, uc);
    uc_to_ctx(uc, ep->ContextRecord);
    return EXCEPTION_CONTINUE_EXECUTION;
}
static void crt_abort(int s) { (void)s; if (g_sig[6]) g_sig[6](6, 0, 0); }

/* Signals another process / thread sends (Linux kill / tgkill): the target thread is suspended, its registers go to
 * the handler (run on the calling thread), then it resumes. mkd_pc's bug-report request (SIGUSR1) arrives as the
 * named event Local\mkd_recomp_sig<n>_<pid>. */
static void deliver_to_thread(DWORD tid, int sig)
{
    if (!g_sig[sig]) return;
    u32 info[32] = { 0 }, uc[96];
    info[0] = (u32)sig;
    if (tid == GetCurrentThreadId()) { CONTEXT c; memset(&c, 0, sizeof c); g_sig[sig](sig, info, 0); (void)c; return; }
    HANDLE h = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT, FALSE, tid);
    if (!h) return;
    if (SuspendThread(h) != (DWORD)-1) {
        CONTEXT c; memset(&c, 0, sizeof c);
        c.ContextFlags = CONTEXT_FULL;
        if (GetThreadContext(h, &c)) { ctx_to_uc(&c, uc); g_sig[sig](sig, info, uc); }
        else g_sig[sig](sig, info, 0);
        ResumeThread(h);
    }
    CloseHandle(h);
}
static DWORD WINAPI sig_waiter(LPVOID p)
{
    int sig = (int)(size_t)p;
    char name[64];
    snprintf(name, sizeof name, "Local\\mkd_recomp_sig%d_%lu", sig, GetCurrentProcessId());
    HANDLE ev = CreateEventA(NULL, FALSE, FALSE, name);
    for (;;) { if (WaitForSingleObject(ev, INFINITE) != WAIT_OBJECT_0) return 0; deliver_to_thread(g_main_tid, sig); }
}
int px_sigaction(int sig, const void *act, void *old)
{
    (void)old;
    if (sig <= 0 || sig >= 32 || !act) return 0;
    int had = g_sig[sig] != 0;
    g_sig[sig] = (PxHandler)(size_t)((const u32 *)act)[0];
    if (sig == 6) signal(SIGABRT, crt_abort);
    if (!had && (sig == 10 || sig == 12)) CloseHandle(CreateThread(NULL, 0, sig_waiter, (LPVOID)(size_t)sig, 0, NULL));
    return 0;
}
int px_setitimer(int which, const void *nv, void *ov) { (void)which; (void)nv; (void)ov; return -1; }   /* MKD_PROF: not on Windows */
static volatile LONG g_alarm_gen;
static DWORD WINAPI alarm_thr(LPVOID p)
{
    u32 a = (u32)(size_t)p, sec = a & 0xFFFF; LONG gen = (LONG)(a >> 16);
    Sleep(sec * 1000);
    if (g_alarm_gen == gen && g_sig[14]) g_sig[14](14, 0, 0);
    return 0;
}
unsigned px_alarm(unsigned sec)
{
    LONG gen = InterlockedIncrement(&g_alarm_gen) & 0x7FFF;
    if (sec) CloseHandle(CreateThread(NULL, 0, alarm_thr, (LPVOID)(size_t)((u32)gen << 16 | (sec & 0xFFFF)), 0, NULL));
    return 0;
}

/* ------------------------------------------------------------------ syscall() */
static long px_stat64(const char *path, u8 *st)
{
    WIN32_FILE_ATTRIBUTE_DATA a;
    if (!GetFileAttributesExA(path, GetFileExInfoStandard, &a)) return -1;
    memset(st, 0, 96);
    *(u32 *)(st + 16) = (a.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ? 0040755u : 0100644u;
    *(unsigned long long *)(st + 44) = ((unsigned long long)a.nFileSizeHigh << 32) | a.nFileSizeLow;
    unsigned long long ft = ((unsigned long long)a.ftLastWriteTime.dwHighDateTime << 32) | a.ftLastWriteTime.dwLowDateTime;
    *(u32 *)(st + 64) = (u32)(ft / 10000000ULL - 11644473600ULL);
    return 0;
}
long px_syscall(long n, ...)
{
    va_list ap; va_start(ap, n);
    u32 a0 = va_arg(ap, u32), a1 = va_arg(ap, u32), a2 = va_arg(ap, u32), a3 = va_arg(ap, u32);
    va_end(ap);
    switch (n) {
    case 10: return DeleteFileA((const char *)(size_t)a0) ? 0 : -1;                         /* unlink */
    case 13: return (long)time(NULL);                                                          /* time */
    case 38: return MoveFileExA((const char *)(size_t)a0, (const char *)(size_t)a1, MOVEFILE_REPLACE_EXISTING) ? 0 : -1;
    case 39: return CreateDirectoryA((const char *)(size_t)a0, NULL) ? 0 : -1;               /* mkdir */
    case 40: return RemoveDirectoryA((const char *)(size_t)a0) ? 0 : -1;                     /* rmdir */
    case 41: return _dup((int)a0);                                                            /* dup */
    case 85: {                                                                                 /* readlink */
        if (strcmp((const char *)(size_t)a0, "/proc/self/exe")) return -1;
        char *b = (char *)(size_t)a1;
        DWORD k = GetModuleFileNameA(NULL, b, a2);
        if (!k || k >= a2) return -1;
        b[k] = 0; slashes(b);
        return (long)k;
    }
    case 186: return 0;                                                                        /* sigaltstack */
    case 195: return px_stat64((const char *)(size_t)a0, (u8 *)(size_t)a1);                  /* stat64 */
    case 224: { DWORD t = GetCurrentThreadId(); return t == g_main_tid ? (long)GetCurrentProcessId() : (long)t; }  /* gettid */
    case 240: {                                                                                /* futex */
        u32 *addr = (u32 *)(size_t)a0;
        if ((a1 & 127) == 0) {
            const u32 *ts = (const u32 *)(size_t)a3;
            DWORD ms = ts ? ts[0] * 1000u + (ts[1] + 999999u) / 1000000u : INFINITE;
            u32 cmp = a2;
            return WaitOnAddress(addr, &cmp, 4, ms) ? 0 : -1;
        }
        if (a2 > 1) WakeByAddressAll(addr); else WakeByAddressSingle(addr);
        return 0;
    }
    case 243: return -1;                                                                       /* set_thread_area */
    case 265: {                                                                                /* clock_gettime */
        u32 *ts = (u32 *)(size_t)a1;
        if (a0 == 0) {
            FILETIME f; GetSystemTimePreciseAsFileTime(&f);
            unsigned long long t = ((unsigned long long)f.dwHighDateTime << 32 | f.dwLowDateTime) - 116444736000000000ULL;
            ts[0] = (u32)(t / 10000000ULL); ts[1] = (u32)(t % 10000000ULL) * 100u;
        } else {
            static LARGE_INTEGER fq;
            LARGE_INTEGER c;
            if (!fq.QuadPart) QueryPerformanceFrequency(&fq);
            QueryPerformanceCounter(&c);
            ts[0] = (u32)(c.QuadPart / fq.QuadPart);
            ts[1] = (u32)((c.QuadPart % fq.QuadPart) * 1000000000LL / fq.QuadPart);
        }
        return 0;
    }
    case 270: {                                                                                /* tgkill */
        DWORD tid = a1 == GetCurrentProcessId() ? g_main_tid : a1;
        if (a2 == 0) { HANDLE h = OpenThread(SYNCHRONIZE, FALSE, tid); if (!h) return -1;
                       DWORD w = WaitForSingleObject(h, 0); CloseHandle(h); return w == WAIT_TIMEOUT ? 0 : -1; }
        deliver_to_thread(tid, (int)a2);
        return 0;
    }
    case 347: {                                                                                /* process_vm_readv */
        const u32 *liov = (const u32 *)(size_t)a1, *riov = (const u32 *)(size_t)a3;
        SIZE_T got = 0;
        if (!ReadProcessMemory(GetCurrentProcess(), (void *)(size_t)riov[0], (void *)(size_t)liov[0], liov[1], &got)) return -1;
        return (long)got;
    }
    }
    fprintf(stderr, "[px] syscall %ld not emulated\n", n);
    return -1;
}

/* ------------------------------------------------------------------ init */
static DWORD WINAPI flusher(LPVOID p)    /* stdout is block-buffered into a pipe / file: flush it often, so a log */
{                                         /* survives the process being killed */
    (void)p;
    for (;;) { Sleep(250); fflush(stdout); }
}
/* Watch the main thread: every 3 s with no new output... simply report where it is (EIP + code addresses on its
 * stack, with module names), at most 12 times. Written straight to the stderr handle, past the C runtime locks. */
/* module names are looked up once at start: the watcher must not take the loader lock (the main thread may hold it) */
static struct { u32 base; char name[24]; } g_mods[16];
static int g_nmods;
static void note_modules(void)
{
    static const char *const names[] = { "ntdll.dll", "kernel32.dll", "kernelbase.dll", "ucrtbase.dll", "user32.dll",
                                         "win32u.dll", "winmm.dll", "mkd_recomp_core.dll", 0 };
    for (int i = 0; names[i] && g_nmods < 16; i++) {
        HMODULE m = GetModuleHandleA(names[i]);
        if (!m) continue;
        g_mods[g_nmods].base = (u32)(size_t)m;
        snprintf(g_mods[g_nmods].name, sizeof g_mods[0].name, "%s", names[i]);
        g_nmods++;
    }
}
static void addr_name(u32 a, char *out, int n)
{
    if (a >= 0x10000u && a < 0x08000000u) { snprintf(out, n, "%08X(xbe/heap)", a); return; }
    MEMORY_BASIC_INFORMATION mi;
    if (!VirtualQuery((void *)(size_t)a, &mi, sizeof mi)) { out[0] = 0; return; }
    u32 ab = (u32)(size_t)mi.AllocationBase;
    for (int i = 0; i < g_nmods; i++)
        if (g_mods[i].base == ab) { snprintf(out, n, "%08X(%s+%X)", a, g_mods[i].name, a - ab); return; }
    snprintf(out, n, "%08X(mod %08X)", a, ab);
}
static DWORD WINAPI stuck_watch(LPVOID p)
{
    HANDLE th = (HANDLE)p;
    static u32 stk[512];
    for (int k = 0; k < 20; k++) {
        Sleep(k < 6 ? 1000 : 4000);
        char b[2048]; int n = 0;
        CONTEXT c; memset(&c, 0, sizeof c); c.ContextFlags = CONTEXT_FULL;
        u32 got = 0;
        /* while the main thread is paused: only raw reads (no loader lock, heap or C runtime) */
        if (SuspendThread(th) == (DWORD)-1) return 0;
        BOOL ok = GetThreadContext(th, &c);
        if (ok) { SIZE_T r = 0; ReadProcessMemory(GetCurrentProcess(), (void *)(size_t)c.Esp, stk, sizeof stk, &r); got = (u32)(r / 4); }
        ResumeThread(th);
        n += snprintf(b + n, sizeof b - n, "[px] watch %d: ", k);
        if (ok) {
            char nm[160];
            addr_name(c.Eip, nm, sizeof nm);
            n += snprintf(b + n, sizeof b - n, "EIP %s ESP %08lX EBP %08lX EAX %08lX ECX %08lX EDX %08lX | stack:",
                          nm[0] ? nm : "?", c.Esp, c.Ebp, c.Eax, c.Ecx, c.Edx);
            int shown = 0;
            for (u32 i = 0; i < got && shown < 16 && n < (int)sizeof b - 200; i++) {
                u32 v = stk[i];
                MEMORY_BASIC_INFORMATION mi;
                if (v < 0x10000u || !VirtualQuery((void *)(size_t)v, &mi, sizeof mi) || mi.State != MEM_COMMIT ||
                    !(mi.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY))) continue;
                addr_name(v, nm, sizeof nm);
                if (nm[0]) { n += snprintf(b + n, sizeof b - n, " %s", nm); shown++; }
            }
        } else n += snprintf(b + n, sizeof b - n, "no context (%lu)", GetLastError());
        b[n++] = '\n';
        DWORD w; WriteFile(GetStdHandle(STD_ERROR_HANDLE), b, (DWORD)n, &w, NULL);
    }
    return 0;
}
static volatile LONG g_probe_ran;
static DWORD WINAPI probe_thr(LPVOID p) { (void)p; InterlockedExchange(&g_probe_ran, 1); return 0; }
static void thread_probe(const char *when)
{
    char b[400];
    NT_TIB *tib = (NT_TIB *)NtCurrentTeb();
    u8 *peb = *(u8 **)((u8 *)NtCurrentTeb() + 0x30);
    RTL_CRITICAL_SECTION *ll = *(RTL_CRITICAL_SECTION **)(peb + 0xA0);
    g_probe_ran = 0;
    DWORD t0 = GetTickCount();
    HANDLE h = CreateThread(NULL, 0, probe_thr, NULL, 0, NULL);
    DWORD w = h ? WaitForSingleObject(h, 3000) : 0xFFFFFFFFu;
    snprintf(b, sizeof b, "[px] thread check %s: created %s, %s after %lu ms (wait %lu); main stack %p..%p esp %p; loader lock owner %p (me %lu)\n",
             when, h ? "yes" : "NO", g_probe_ran ? "ran" : "DID NOT RUN", GetTickCount() - t0, w, tib->StackLimit, tib->StackBase,
             (void *)&b, ll ? (void *)ll->OwningThread : 0, GetCurrentThreadId());
    if (h) CloseHandle(h);
    raw_err(b);
}
static void own_log(void)     /* the program writes its own log: %TEMP%\mkd_recomp_log.txt (no cmd redirection) */
{
    char p[MAX_PATH];
    DWORD k = GetTempPathA(MAX_PATH - 32, p);
    lstrcpyA(p + k, "mkd_recomp_log.txt");
    HANDLE h = CreateFileA(p, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, CREATE_ALWAYS, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    SetStdHandle(STD_OUTPUT_HANDLE, h);
    SetStdHandle(STD_ERROR_HANDLE, h);
    int fd = _open_osfhandle((intptr_t)h, _O_BINARY | _O_WRONLY);
    if (fd >= 0) { _dup2(fd, 1); _dup2(fd, 2); }
}
static void px_init(void)
{
    if (getenv("MKD_WIN_OWN_LOG")) { own_log(); trace_open(); }
    reserve_xbox_ranges();
    g_main_tid = GetCurrentThreadId();
    for (u32 i = 0; i < NXFS; i++) g_xfs_slot[i] = TlsAlloc();
    _setmode(1, _O_BINARY);
    _setmode(2, _O_BINARY);
    setvbuf(stderr, NULL, _IONBF, 0);
    setvbuf(stdout, NULL, _IONBF, 0);          /* until the Windows build is known good: nothing lost on a crash */
    SetUnhandledExceptionFilter(px_unhandled);
    _set_invalid_parameter_handler(px_badparam);
    atexit(px_atexit);
    { ULONG g = 64 * 1024; SetThreadStackGuarantee(&g); }   /* room for the handler after a stack overflow */
    timeBeginPeriod(1);
    AddVectoredExceptionHandler(1, px_veh);
    save_pe_header();
    note_modules();
    thread_probe("at start");
    {   char hp[MAX_PATH];
        DWORD k = GetTempPathA(MAX_PATH - 32, hp);
        lstrcpyA(hp + k, "mkd_recomp_heartbeat.txt");
        g_hb_file = CreateFileA(hp, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, 0, NULL);
        HANDLE me;
        DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &me, 0, FALSE, DUPLICATE_SAME_ACCESS);
        HANDLE hb = CreateThread(NULL, 0, heartbeat, me, 0, NULL);
        {   char b[160];
            snprintf(b, sizeof b, "[px] heartbeat: file %s, thread %s (error %lu)\n",
                     g_hb_file != INVALID_HANDLE_VALUE ? "open" : "NOT open", hb ? "created" : "NOT created", GetLastError());
            raw_err(b);
        }
        SetThreadPriority(hb, THREAD_PRIORITY_TIME_CRITICAL);   /* runs even if the main thread spins at high priority */
        CloseHandle(hb);
    }
    if (getenv("MKD_WIN_WATCH")) {       /* thread that reports where the main thread is (it pauses it to look) */
        HANDLE me;
        DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &me, 0, FALSE, DUPLICATE_SAME_ACCESS);
        CloseHandle(CreateThread(NULL, 0, stuck_watch, me, 0, NULL));
    }
}
