/*
 * 32-bit Static Recomp Host for MK: Deception (4D570019).
 * Maps default.xbe at 0x00010000, patches the 151 XBOXKRNL thunks at 0x00380880,
 * sets up an x86 FS: TEB/TLS segment, and runs the game's x86-32 code natively.
 */
typedef unsigned char      u8;
typedef unsigned short     u16;
typedef unsigned int       u32;
typedef unsigned long long u64;
typedef int                i32;

/* Minimal libc / POSIX prototypes (linked against /lib32/libc.so.6) */
int   printf(const char *fmt, ...);
void *malloc(u32 sz);
void *calloc(u32 n, u32 sz);
void  free(void *p);
int   mallopt(int param, int value);
void *memalign(u32 align, u32 sz);
void *memset(void *s, int c, u32 n);
void *memcpy(void *d, const void *s, u32 n);
int   open(const char *path, int flags, ...);
int   read(int fd, void *buf, u32 n);
long  lseek(int fd, long off, int whence);
int   close(int fd);
void *mmap(void *addr, u32 len, int prot, int flags, int fd, long off);
long  syscall(long number, ...);
void  _exit(int code);
int   pthread_create(u32 *th, const void *attr, void *(*fn)(void *), void *arg);
void  pthread_exit(void *retval);
int   usleep(u32 usec);
int   ftruncate(int fd, long len);
int   access(const char *path, int mode);
int   dprintf(int fd, const char *fmt, ...);
char *getcwd(char *buf, u32 size);
void *opendir(const char *name);
void *readdir(void *dirp);
int   closedir(void *dirp);
int   strcasecmp(const char *s1, const char *s2);
int   strncmp(const char *s1, const char *s2, u32 n);
int   memcmp(const void *a, const void *b, u32 n);
char *getenv(const char *name);

#include "xasm.h"
#ifndef PX_STEP
#define PX_STEP(s) ((void)0)
#endif
#include "mkd_bridge.h"
static void bridge_drop_2d(void);
static void ar_flare_emit(void);   /* arena.inc.c */
static void bridge_drop_2d_above(float ymax);
#include "debug_cheats.h"
static MkdBridge *g_bridge = 0;

static void init_bridge(void)
{
    int fd = open(MKD_BRIDGE_PATH, 0102, 0666); /* O_RDWR | O_CREAT */
    if (fd < 0) {
        dprintf(2, "[recomp] ERROR: cannot create %s (exists and belongs to another user? delete it)\n",
                MKD_BRIDGE_PATH);
        return;
    }
    ftruncate(fd, (long)sizeof(MkdBridge));
    void *p = mmap(0, sizeof(MkdBridge), 3 /* PROT_READ|PROT_WRITE */, 1 /* MAP_SHARED */, fd, 0);
    close(fd);
    if (p != (void *)-1) {
        g_bridge = (MkdBridge *)p;
        memset(g_bridge, 0, sizeof(MkdBridge));
        g_bridge->magic = MKD_BRIDGE_MAGIC;
        g_bridge->width = 720;
        g_bridge->height = 480;
        g_bridge->sfx_master_vol = 1.0f;
        {   /* display settings from mkd_pc: MKD_DISPLAY = "<16:9 1|0>,<resolution index>,<fullscreen 1|0>" */
            const char *e = getenv("MKD_DISPLAY");
            g_bridge->disp_wide = 1;
            if (e && e[0] >= '0' && e[0] <= '1') {
                g_bridge->disp_wide = (u32)(e[0] - '0');
                if (e[1] == ',' && e[2] >= '0' && e[2] <= '9') g_bridge->disp_res = (u32)(e[2] - '0');
                if (e[1] == ',' && e[3] == ',' && e[4] == '1') g_bridge->disp_full = 1;
            }
        }
        {   const char *a = getenv("MKD_UNLOCK_NPCS"), *b = getenv("MKD_FATALITY_LIST");
            g_bridge->opt_npcs = a && a[0] == '1'; g_bridge->opt_fatlist = b && b[0] == '1';
            const char *x = getenv("MKD_DUMP_TEXTURES"), *y = getenv("MKD_SKIP_INTRO"), *z = getenv("MKD_AUDIO_LOG");
            g_bridge->opt_dumptex = x && x[0] && x[0] != '0'; g_bridge->opt_skipintro = y && y[0] && y[0] != '0';
            g_bridge->opt_logaudio = z && z[0] && z[0] != '0'; }
        printf("[recomp] Bridge mapped at %p (%u bytes)\n", p, (u32)sizeof(MkdBridge));
    }
}

#define PROT_READ   1
#define PROT_WRITE  2
#define PROT_EXEC   4
#define MAP_PRIVATE 2
#define MAP_ANON    0x20
#define MAP_FIXED   0x10
#define SYS_set_thread_area 243

#define XOR_EP_RETAIL 0xA8FC57ABu
#define XOR_KT_RETAIL 0x5B6D40B6u

struct user_desc {
    u32 entry_number;
    u32 base_addr;
    u32 limit;
    u32 flags;
};

static u32 u32_at(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

#include "krnl_ords.h"

/* --- XBOXKRNL Shims (stdcall) --- */
static u8 g_launch_data_page[0x1000];
static u32 g_xbox_hw_info[4] = { 0x00000000u, 0x000000D2u, 0, 0 }; /* Retail/Chihiro/etc */
static u16 g_xbox_krnl_ver[4] = { 1, 0, 5849, 1 };
static u32 g_xbox_boot_flags = 0;
static u32 g_perf_cnt = 1000000;

static u32 g_dbg3d_seq; /* see dbg3d_log() */
static volatile u32 g_dbg3d_force; /* bug reports: also dump draws of this frame_seq */
static u32 __attribute__((stdcall)) shim_stub0(void) { return 0; }
static u32 __attribute__((stdcall)) shim_KeGetCurrentIrql(void) { return 0; }

/* Fatal-signal handler: prints the faulting EIP, writes a bug report folder (bugreport.inc.c), exits */
static void br_crash(int sig, void *info, void *uctx);
static u32 dbg_parse_u32(const char **pp);
/* Debug write watch (MKD_DBG_FPOS tools, debug_cheats.c): the page holding [g_watch_lo, g_watch_hi)
 * is made read-only; a write fault there makes the page writable again and single-steps the
 * writing instruction (EFLAGS.TF); the SIGTRAP after it logs the writer's EIP and the new value
 * when the write hit the watched range, then re-protects the page. */
int mprotect(void *addr, unsigned int len, int prot);
static volatile u32 g_watch_page, g_watch_lo, g_watch_hi, g_watch_eip, g_watch_hit, g_watch_n;
static void watch_arm(u32 lo, u32 hi)
{
    g_watch_lo = lo; g_watch_hi = hi; g_watch_page = lo & ~0xFFFu; g_watch_n = 0;
    mprotect((void *)g_watch_page, 0x1000, 1 /* PROT_READ */);
}
static void watch_disarm(void)
{
    u32 pg = g_watch_page;
    g_watch_page = 0;
    if (pg) mprotect((void *)pg, 0x1000, 3);
}
static void trap_handler(int sig, void *info, void *uctx)
{
    (void)sig; (void)info;
    u32 *efl = (u32 *)((u8 *)uctx + 20 + 16 * 4);   /* REG_EFL = 16 */
    *efl &= ~0x100u;
    if (g_watch_hit && g_watch_n < 3000) {
        g_watch_n++;
        printf("[watch] EIP=%08X wrote %08X: %08X %08X %08X\n", g_watch_eip, g_watch_lo,
               *(volatile u32 *)g_watch_lo, *(volatile u32 *)(g_watch_lo + 4), *(volatile u32 *)(g_watch_lo + 8));
    }
    g_watch_hit = 0;
    if (g_watch_page) mprotect((void *)g_watch_page, 0x1000, 1);
}
static void segv_handler(int sig, void *info, void *uctx)
{
    u32 addr = info ? *(u32 *)((u8 *)info + 12) : 0; /* siginfo_t.si_addr on i386 */
    u32 eip  = uctx ? *(u32 *)((u8 *)uctx + 20 + 14 * 4) : 0; /* uc_mcontext.gregs[REG_EIP=14] */
    if (sig == 11 && g_watch_page && (addr & ~0xFFFu) == g_watch_page) {
        g_watch_eip = eip;
        g_watch_hit = addr >= g_watch_lo && addr < g_watch_hi;
        mprotect((void *)g_watch_page, 0x1000, 3);
        *(u32 *)((u8 *)uctx + 20 + 16 * 4) |= 0x100u;   /* single-step the write */
        return;
    }
    u32 esp  = uctx ? *(u32 *)((u8 *)uctx + 20 + 7 * 4) : 0;  /* REG_ESP=7 */
    printf("[recomp] SIGNAL %d at EIP=%08X addr=%08X ESP=%08X\n", sig, eip, addr, esp);
    if (sig != 14 /* SIGALRM */) br_crash(sig, info, uctx);
    _exit(139);
}

int sigaction(int signum, const void *act, void *oldact);
unsigned int alarm(unsigned int seconds);

/* ---- Xbox-like low-address game heap -------------------------------------------------------------
 * MKD math reads RwMatrix flag/pad words and other leftover pointer-sized fields as floats. On a real
 * Xbox those hold low heap addresses (< 0x04000000, or 0x80xxxxxx) that are ~1e-38 as floats. glibc
 * hands out 0xE0000000+ addresses (mmap chunks, and *everything* when mkd_recomp is started through
 * ./lib32/ld-linux.so.2, which puts brk high), which read as ~1e25 and wrecked the stage collision
 * volumes (Lower Mines death traps firing from anywhere, Beetle Lair wall re-triggering).
 * Every allocation the game can see therefore comes from this fixed arena at 0x01000000..0x08000000,
 * independent of how the process was launched. Blocks are zeroed; freed blocks go to size-class lists. */
#define GA_BASE   0x01000000u
#define GA_END    0x08000000u
#define GA_MAGIC  0x4D4B4152u /* 'MKAR' */
#define GA_PMAGIC 0x4D4B4150u /* 'MKAP' page-aligned, never freed */
#define GA_NCLS   320u
static u32 g_ga_top = 0;
static u32 g_ga_free[GA_NCLS];
static volatile int g_ga_lock = 0;
static u32 g_ga_live = 0, g_ga_peak = 0;
static void ga_lock(void)   { while (__sync_lock_test_and_set(&g_ga_lock, 1)) { } }
static void ga_unlock(void) { __sync_lock_release(&g_ga_lock); }
static u32 ga_cls_size(u32 c) {
    if (c < 256u) return (c + 1u) * 16u;
    u32 k = c - 256u, p = 12u + k / 4u, q = k % 4u;
    return (1u << p) + (q + 1u) * (1u << (p - 2u));
}
static u32 ga_size_cls(u32 sz) {
    sz = (sz + 15u) & ~15u;
    if (sz <= 4096u) return sz / 16u - 1u;
    for (u32 c = 256u; c < GA_NCLS; c++) if (ga_cls_size(c) >= sz) return c;
    return GA_NCLS;
}
static void ga_init(void) {
    void *m = mmap((void *)GA_BASE, GA_END - GA_BASE, PROT_READ | PROT_WRITE | PROT_EXEC,
                   MAP_PRIVATE | MAP_ANON | 0x100000 /* MAP_FIXED_NOREPLACE */, -1, 0);
    if (m == (void *)GA_BASE) g_ga_top = GA_BASE;
    else printf("[recomp] WARNING: low game heap at %08X unavailable (%p); using libc heap\n", GA_BASE, m);
}
static void *ga_fallback(u32 sz, u32 align) {
    static int warned = 0;
    if (!warned) { warned = 1; printf("[recomp] WARNING: low game heap exhausted, falling back to libc\n"); }
    void *p = (align > 16u) ? memalign(align, sz) : malloc(sz);
    if (p) memset(p, 0, sz);
    return p;
}
static void rs_frame_tick(void);   /* roster.inc.c */
static void qm_tick(void);         /* menukreate.inc.c: QUIT popup */
static void ch_tick(void);         /* cheatmenu.inc.c: saved cheat settings */
static void ch_fps_draw(void);     /* cheatmenu.inc.c: CHEATS > FPS DISPLAY */
static void ct_panel(void);        /* cheatmenu.inc.c: controller screen panel */
static void vc_draw(void);         /* vscpu.inc.c: CPU difficulty line */
static int g_fc_on, g_fc_no_ui, g_fc_no_fighters;   /* freecam.inc.c */
static int g_fc_menu, g_fc_swallow;                 /* freecam.inc.c */
static void ps_hint_draw(void);                     /* roster.inc.c */
static void fc_draw(void);
static void fc_tick(void);
static int g_kb_on;                          /* Kreate-A-Fighter screen open: kreate.inc.c */
static void kb_capture(u32 atomic);
static void kb_draw(u32 dev);
static void *game_alloc(u32 sz, u32 align) {
    if (!sz) sz = 1;
    if (!g_ga_top) return ga_fallback(sz, align);
    void *ret = 0;
    ga_lock();
    if (align > 16u) {
        u32 p = (g_ga_top + 16u + align - 1u) & ~(align - 1u);
        u32 end = (p + sz + 15u) & ~15u;
        if (end <= GA_END) {
            ((u32 *)p)[-4] = GA_PMAGIC; ((u32 *)p)[-3] = 0; ((u32 *)p)[-2] = sz; ((u32 *)p)[-1] = 1;
            g_ga_top = end; ret = (void *)p;
        }
    } else {
        u32 c = ga_size_cls(sz);
        if (c < GA_NCLS) {
            u32 csz = ga_cls_size(c), p = 0;
            if (g_ga_free[c]) { p = g_ga_free[c]; g_ga_free[c] = *(u32 *)p; }
            else if (g_ga_top + 16u + csz <= GA_END) { p = g_ga_top + 16u; g_ga_top += 16u + csz; }
            if (p) {
                ((u32 *)p)[-4] = GA_MAGIC; ((u32 *)p)[-3] = c; ((u32 *)p)[-2] = sz; ((u32 *)p)[-1] = 1;
                g_ga_live += csz; if (g_ga_live > g_ga_peak) g_ga_peak = g_ga_live;
                ret = (void *)p;
            }
        }
    }
    ga_unlock();
    if (!ret) return ga_fallback(sz, align);
    memset(ret, 0, sz);
    return ret;
}
static int game_owns(const void *p) { return (u32)p >= GA_BASE + 16u && (u32)p < GA_END; }
static void game_free(void *vp) {
    u32 p = (u32)vp;
    if (!game_owns(vp) || (p & 15u)) return; /* not ours (static/contiguous/libc): ignore */
    ga_lock();
    u32 *h = (u32 *)p - 4;
    if (h[0] == GA_MAGIC && h[3] == 1u && h[1] < GA_NCLS) {
        h[3] = 0;
        g_ga_live -= ga_cls_size(h[1]);
        *(u32 *)p = g_ga_free[h[1]];
        g_ga_free[h[1]] = p;
    }
    ga_unlock();
}
static u32 game_alloc_size(const void *p) {
    if (!game_owns(p)) return 0;
    const u32 *h = (const u32 *)p - 4;
    return (h[0] == GA_MAGIC || h[0] == GA_PMAGIC) ? h[2] : 0;
}

static void * __attribute__((stdcall)) shim_ExAllocatePool(u32 sz, u32 tag) {
    (void)tag;
    return game_alloc(sz ? sz : 1, 16u);
}
static u32 __attribute__((stdcall)) shim_ExQueryPoolBlockSize(void *p) {
    u32 n = game_alloc_size(p);
    return n ? n : 0x1000;
}
static void __attribute__((stdcall)) shim_ExFreePool(void *p) {
    game_free(p);
}
/* ---- Xbox contiguous ("physical") memory: textures, vertex/index buffers, push buffers ----
 * D3D converts these to GPU addresses with (va & 0x0FFFFFFF) and back with (pa | 0x80000000), so every
 * block MUST live inside the 0x80000000 window (mapped in _start).  Page allocator with first-fit +
 * real frees: it used to be a bump pointer whose MmFreeContiguousMemory was a no-op, so Konquest (which
 * streams areas/NPCs in and out) exhausted the 62 MB window after a few minutes of walking; the overflow
 * fell back to the low heap (~0x04000000), D3D turned that into 0x84000000 and the game crashed. */
#define CT_BASE  0x80200000u
#define CT_END   0x84000000u
#define CT_PAGES ((CT_END - CT_BASE) >> 12)
static u16 g_ct_len[CT_PAGES];   /* block length in pages at a block's first page, 0 otherwise */
static u8  g_ct_used[CT_PAGES];
static u32 g_ct_live, g_ct_peak; /* pages */
static volatile int g_ct_lock;
static u32 g_contig_ptr = CT_BASE; /* high-water mark (bug-report memory dump range) */
static u32 g_ct_who[CT_PAGES][3]; /* game return addresses that allocated each block (first page; leak hunting) */
static u32 g_ct_caller[3];        /* set by the kernel shims just before contig_alloc */
static void ct_note_caller(u32 *bp) {
    /* bp = the shim's own frame pointer: [bp+4] returns into the XBE; walk two more game frames */
    u32 sp = (u32)(uintptr_t)&bp;
    for (int k = 0; k < 3; k++) {
        if (!bp || (u32)(uintptr_t)bp < sp || (u32)(uintptr_t)bp > sp + 0x100000u) { g_ct_caller[k] = 0; continue; }
        g_ct_caller[k] = bp[1];
        bp = (u32 *)(uintptr_t)bp[0];
    }
}
static void *contig_alloc(u32 sz, u32 align) {
    u32 np = (sz + 0xFFFu) >> 12, ap = align > 0x1000u ? align >> 12 : 1u;
    if (!np) np = 1;
    if (ap > 512u) ap = 512u; /* CT_BASE is 2 MB aligned */
    u32 found = CT_PAGES;
    while (__sync_lock_test_and_set(&g_ct_lock, 1)) ;
    for (u32 i = 0; i + np <= CT_PAGES; ) {
        if (i % ap) { i += ap - i % ap; continue; }
        u32 k = 0;
        while (k < np && !g_ct_used[i + k]) k++;
        if (k == np) { found = i; break; }
        i += k + 1;
    }
    if (found < CT_PAGES) {
        memset(&g_ct_used[found], 1, np);
        g_ct_len[found] = (u16)np;
        g_ct_who[found][0] = g_ct_caller[0]; g_ct_who[found][1] = g_ct_caller[1]; g_ct_who[found][2] = g_ct_caller[2];
        g_ct_caller[0] = g_ct_caller[1] = g_ct_caller[2] = 0;
        g_ct_live += np; if (g_ct_live > g_ct_peak) g_ct_peak = g_ct_live;
        u32 end = CT_BASE + ((found + np) << 12);
        if (end > g_contig_ptr) g_contig_ptr = end;
    }
    __sync_lock_release(&g_ct_lock);
    if (found == CT_PAGES) {
        printf("[recomp] ERROR: contiguous memory exhausted (%u KB requested, %u KB live)\n", sz >> 10, g_ct_live * 4u);
        return 0;
    }
    void *p = (void *)(CT_BASE + (found << 12));
    memset(p, 0, np << 12);
    return p;
}
static u32 contig_block_pages(const void *p) {
    u32 a = (u32)p;
    if (a < CT_BASE || a >= CT_END || (a & 0xFFFu)) return 0;
    return g_ct_len[(a - CT_BASE) >> 12];
}
static int contig_free(void *p) {
    u32 np = contig_block_pages(p);
    if (!np) return 0;
    u32 i = ((u32)p - CT_BASE) >> 12;
    while (__sync_lock_test_and_set(&g_ct_lock, 1)) ;
    if (g_ct_len[i] == np) { memset(&g_ct_used[i], 0, np); g_ct_len[i] = 0; g_ct_live -= np; }
    __sync_lock_release(&g_ct_lock);
    return 1;
}
static void * __attribute__((stdcall)) shim_MmAllocContig(u32 sz) {
    ct_note_caller((u32 *)__builtin_frame_address(0));
    return contig_alloc(sz, 0x1000u);
}
static void * __attribute__((stdcall)) shim_MmAllocContigEx(u32 sz, u32 lo, u32 hi, u32 align, u32 prot) {
    (void)lo; (void)hi; (void)prot;
    ct_note_caller((u32 *)__builtin_frame_address(0));
    return contig_alloc(sz, align);
}
/* the 8 biggest owners of live contiguous memory, by allocating call chain (heap log line, MKD_CT_OWNERS=1) */
static void ct_owners(void) {
    static u32 key[512][3], kb[512], cnt[512];
    u32 n = 0;
    for (u32 i = 0; i < CT_PAGES; i++) {
        if (!g_ct_len[i]) continue;
        u32 k = 0;
        while (k < n && (key[k][0] != g_ct_who[i][0] || key[k][1] != g_ct_who[i][1] || key[k][2] != g_ct_who[i][2])) k++;
        if (k == n) { if (n == 512) continue; key[n][0] = g_ct_who[i][0]; key[n][1] = g_ct_who[i][1]; key[n][2] = g_ct_who[i][2]; kb[n] = cnt[n] = 0; n++; }
        kb[k] += g_ct_len[i] * 4u; cnt[k]++;
    }
    for (int r = 0; r < 8; r++) {
        u32 best = n;
        for (u32 k = 0; k < n; k++) if (kb[k] && (best == n || kb[k] > kb[best])) best = k;
        if (best == n) break;
        printf("[contig] %6u KB in %4u blocks from %08x <- %08x <- %08x\n", kb[best], cnt[best], key[best][0], key[best][1], key[best][2]);
        kb[best] = 0;
    }
}
static void __attribute__((stdcall)) shim_MmFreeContig(void *p) {
    if (!contig_free(p)) game_free(p);
}
/* XLaunchNewImage: only the disc's Area 51 demo (menu action 0x235A) uses it, and an extracted disc has no console to
 * restart into that. It used to crash: MmPersistContiguousMemory fell through to a stub that pops no arguments. */
static void __attribute__((stdcall)) shim_MmPersist(u32 a, u32 n, u32 on) { (void)a; (void)n; (void)on; }
static u32 __attribute__((stdcall)) shim_XLaunchNewImage(const char *path, void *data) {
    (void)data;
    printf("[recomp] the game wants to start another program (%s): not supported, staying here\n", path ? path : "dashboard");
    return 2u;                                       /* ERROR_FILE_NOT_FOUND */
}
/* The menu entry itself (0x14C200) faded the screen out first; it is now qm_entry_stub (QUIT row, menukreate.inc.c). */
/* Text files written on Windows (the importer's / tools' roster.ini, arena.ini, ...) end their lines with \r\n.
 * The readers below look for '\n' only, so "[fighter]\r" never matched and every generated roster was skipped
 * (only the GameCube fighters, whose roster.ini is copied unchanged, loaded). Drops every '\r'; returns the new length. */
static int strip_cr(char *b, int n)
{
    int o = 0;
    for (int i = 0; i < n; i++)
        if (b[i] != '\r') b[o++] = b[i];
    if (o < n) b[o] = 0;
    return o;
}

#include "bugreport.inc.c"
static u32 __attribute__((stdcall)) shim_MmQueryAllocSize(void *p) {
    u32 n = contig_block_pages(p);
    if (n) return n << 12;
    n = game_alloc_size(p);
    return n ? n : 0x10000u;
}
static u32 __attribute__((stdcall)) shim_MmGetPhys(void *p) {
    u32 v = (u32)p;
    return (v >= 0x80000000u) ? (v & 0x0FFFFFFFu) : v;
}
static u32 __attribute__((stdcall)) shim_MmIsValid(void *p) { return p != 0; }
static u32 __attribute__((stdcall)) shim_NtAllocVirt(void **base, u32 zero, u32 *sz, u32 type, u32 prot) {
    (void)zero; (void)type; (void)prot;
    if (base && sz && *sz) {
        u32 rsz = (*sz + 0xFFFu) & ~0xFFFu;
        /* Low Xbox-like game heap, never mmap(0): see game_alloc() */
        void *p = game_alloc(rsz, 0x1000u);
        if (!p) return 0xC0000017u;
        *base = p;
        *sz = rsz;
        return 0;
    }
    return 0;
}
static u32 __attribute__((stdcall)) shim_RtlCmpMemUlong(const u32 *src, u32 len, u32 pat) {
    u32 cnt = len / 4, i = 0;
    while (i < cnt && src[i] == pat) i++;
    return i * 4;
}
static void __attribute__((stdcall)) shim_RtlInitAnsi(u32 *str, const char *cstr) {
    u32 len = 0;
    while (cstr && cstr[len]) len++;
    str[0] = (len & 0xFFFFu) | (((len + 1) & 0xFFFFu) << 16);
    str[1] = (u32)cstr;
}
#include "locks.inc.c"
static u32 __attribute__((stdcall)) shim_RtlNtStatusToDos(u32 st) {
    switch (st) {
    case 0x00000000u: return 0u;   /* ERROR_SUCCESS */
    case 0x80000006u: return 18u;  /* STATUS_NO_MORE_FILES -> ERROR_NO_MORE_FILES (0x12) */
    case 0xC000000Fu: return 2u;   /* STATUS_NO_SUCH_FILE -> ERROR_FILE_NOT_FOUND */
    case 0xC0000034u: return 2u;   /* STATUS_OBJECT_NAME_NOT_FOUND -> ERROR_FILE_NOT_FOUND */
    case 0xC000003Au: return 3u;   /* STATUS_OBJECT_PATH_NOT_FOUND -> ERROR_PATH_NOT_FOUND */
    case 0xC0000035u: return 183u; /* STATUS_OBJECT_NAME_COLLISION -> ERROR_ALREADY_EXISTS (0xB7) */
    case 0xC0000022u: return 5u;   /* STATUS_ACCESS_DENIED -> ERROR_ACCESS_DENIED */
    case 0xC00000BAu: return 5u;   /* STATUS_FILE_IS_A_DIRECTORY -> ERROR_ACCESS_DENIED */
    case 0xC0000008u: return 6u;   /* STATUS_INVALID_HANDLE -> ERROR_INVALID_HANDLE */
    case 0xC000007Fu: return 112u; /* STATUS_DISK_FULL -> ERROR_DISK_FULL (0x70) */
    case 0xC0000101u: return 145u; /* STATUS_DIRECTORY_NOT_EMPTY -> ERROR_DIR_NOT_EMPTY */
    case 0xC0000103u: return 267u; /* STATUS_NOT_A_DIRECTORY -> ERROR_DIRECTORY */
    case 0xC000014Fu: return 1005u;/* STATUS_UNRECOGNIZED_VOLUME */
    default:          return 31u;  /* ERROR_GEN_FAILURE */
    }
}
static u8 __attribute__((stdcall)) shim_KeRaiseIrqlToDpc(void) { return 0; }
static void __attribute__((fastcall)) shim_KfLowerIrql(u8 irql) { (void)irql; }

static void waith_dump_reset(void);
static u64 __attribute__((stdcall)) shim_KeQueryPerf(void);
/* ---- MKD_PROF=1: 1 kHz SIGPROF sampler of XBE EIPs (and frame-pointer callers); dumped on slow frames ---- */
#define PROF_LO 0x00010000u
#define PROF_HI 0x00400000u
static u32 *g_prof_eip, *g_prof_caller, g_prof_host, g_prof_total;
static void prof_handler(int sig, void *info, void *uctx) {
    (void)sig; (void)info;
    if (!uctx || !g_prof_eip) return;
    const u32 *gr = (const u32 *)((u8 *)uctx + 20);
    u32 eip = gr[14], ebp = gr[6];
    g_prof_total++;
    if (eip >= PROF_LO && eip < PROF_HI) {
        g_prof_eip[(eip - PROF_LO) >> 4]++;
        if (ebp >= 0x00100000u && ebp < 0xC0000000u && (ebp & 3u) == 0u) {
            u32 ra = ((const u32 *)ebp)[1];
            if (ra >= PROF_LO && ra < PROF_HI) g_prof_caller[(ra - PROF_LO) >> 4]++;
        }
    } else {
        g_prof_host++;
    }
}
int setitimer(int which, const void *nv, void *ov);
long syscall(long n, ...);
int getpid(void);
static volatile u32 g_main_last_swap_ms = 0;
static void main_peek_handler(int sig, void *info, void *uctx) {
    (void)sig; (void)info;
    if (!uctx) return;
    const u32 *gr = (const u32 *)((u8 *)uctx + 20);
    u32 eip = gr[14], ebp = gr[6], esp = gr[7];
    printf("[peek] main EIP=%08X ESP=%08X EBP=%08X stack-ras:", eip, esp, ebp);
    if (esp > 0x00100000u && esp < 0xF0000000u) {
        const u32 *sp = (const u32 *)esp;
        int n = 0;
        for (int k = 0; k < 256 && n < 10; k++) {
            u32 w = sp[k];
            if ((w >= 0x00011000u && w < 0x002E6B20u) || (w >= 0x08049000u && w < 0x08058000u)) { printf(" %08X", w); n++; }
        }
    }
    printf(" | chain:");
    const u32 *fp = (const u32 *)ebp;
    for (int d = 0; d < 8 && (u32)fp > 0x00100000u && ((u32)fp & 3u) == 0u && (u32)fp < 0xF0000000u; d++) {
        printf(" %08X", fp[1]);
        fp = (const u32 *)fp[0];
    }
    printf("\n");
}
static void *main_watchdog(void *arg) {
    (void)arg;
    int pid = getpid();
    for (;;) {
        usleep(500000);
        u32 now = (u32)(shim_KeQueryPerf() >> 10); /* ~ms; no 64-bit divide in this freestanding build */
        if (g_main_last_swap_ms && now - g_main_last_swap_ms > 1000u)
            syscall(270 /* tgkill */, pid, pid, 12 /* SIGUSR2 */);
    }
    return 0;
}
static void prof_init(void) {
    if (!getenv("MKD_PROF")) return;
    g_prof_eip = (u32 *)calloc((PROF_HI - PROF_LO) >> 4, 4);
    g_prof_caller = (u32 *)calloc((PROF_HI - PROF_LO) >> 4, 4);
    static u32 sa[35];
    sa[0] = (u32)prof_handler;
    sa[33] = 4u | 0x10000000u; /* SA_SIGINFO | SA_RESTART */
    sigaction(27 /* SIGPROF */, sa, 0);
    static const u32 it[4] = { 0, 1000, 0, 1000 };
    setitimer(2 /* ITIMER_PROF */, it, 0);
    static u32 sb[35];
    sb[0] = (u32)main_peek_handler;
    sb[33] = 4u | 0x10000000u;
    sigaction(12, sb, 0);
    u32 th;
    pthread_create(&th, 0, main_watchdog, 0);
}
static void prof_dump_reset(const char *why) {
    if (!g_prof_eip) return;
    printf("[prof] %s: %u samples, %u in host/libc\n", why, g_prof_total, g_prof_host);
    for (int pass = 0; pass < 2; pass++) {
        u32 *h = pass ? g_prof_caller : g_prof_eip;
        for (int t = 0; t < 12; t++) {
            u32 best = 0, bi = 0;
            for (u32 i = 0; i < ((PROF_HI - PROF_LO) >> 4); i++) if (h[i] > best) { best = h[i]; bi = i; }
            if (!best) break;
            printf("[prof]   %s %08X  %u\n", pass ? "caller" : "eip   ", PROF_LO + (bi << 4), best);
            h[bi] = 0;
        }
    }
    memset(g_prof_eip, 0, ((PROF_HI - PROF_LO) >> 4) * 4);
    memset(g_prof_caller, 0, ((PROF_HI - PROF_LO) >> 4) * 4);
    g_prof_host = 0; g_prof_total = 0;
    waith_dump_reset();
}

/* MKD_PROF: who sleeps/waits (return address histogram with total wall time) */
#define WAITH_N 64
static struct { u32 ra; u32 kind; u32 calls; u64 us; } g_waith[WAITH_N];
static void waith_add(u32 kind, u32 ra, u64 us) {
    if (!g_prof_eip) return;
    for (int i = 0; i < WAITH_N; i++) {
        if (g_waith[i].calls == 0 || (g_waith[i].ra == ra && g_waith[i].kind == kind)) {
            g_waith[i].ra = ra; g_waith[i].kind = kind; g_waith[i].calls++; g_waith[i].us += us; return;
        }
    }
}
static void waith_dump_reset(void) {
    static const char *kn[] = { "vblank", "KeDelay", "NtWait", "NtWaitEx", "KeWait" };
    for (int i = 0; i < WAITH_N && g_waith[i].calls; i++)
        if (g_waith[i].us > 50000ULL)
            printf("[prof]   wait %-8s ra=%08X calls=%u total=%u ms\n", kn[g_waith[i].kind], g_waith[i].ra, g_waith[i].calls, (u32)g_waith[i].us / 1000u);
    memset(g_waith, 0, sizeof(g_waith));
}
static u64 g_io_us = 0; static u32 g_io_calls = 0, g_io_bytes = 0; /* MKD_LOAD_LOG stats */
static u64 __attribute__((stdcall)) shim_KeQueryPerf(void) {
    struct { long tv_sec; long tv_nsec; } ts;
    ts.tv_sec = 0; ts.tv_nsec = 0;
    syscall(265 /* SYS_clock_gettime */, 1 /* CLOCK_MONOTONIC */, &ts);
    return (u64)ts.tv_sec * 1000000ULL + (u64)(ts.tv_nsec / 1000L);
}
static u64 __attribute__((stdcall)) shim_KeQueryPerfFreq(void) {
    return 1000000ULL;
}
static u32 __attribute__((stdcall)) shim_KeQuerySysTime(u64 *out) {
    struct { long tv_sec; long tv_nsec; } ts;
    ts.tv_sec = 0; ts.tv_nsec = 0;
    if (syscall(265 /* SYS_clock_gettime */, 0 /* CLOCK_REALTIME */, &ts) == 0 && ts.tv_sec > 0) {
        if (out) *out = ((u64)(u32)ts.tv_sec + 11644473600ULL) * 10000000ULL + (u64)(ts.tv_nsec / 100L);
    } else if (out) {
        *out = 130000000000000000ULL;
    }
    return 0;
}
static u32 __attribute__((stdcall)) shim_ExQueryNV(u32 idx, u32 *type, void *val, u32 sz, u32 *res) {
    (void)sz;
    if (type) *type = 4;
    if (val && sz >= 4) *(u32 *)val = (idx == 8) ? 0x00090000u : 1; /* 480p + widescreen */
    if (res) *res = 4;
    return 0;
}
/* --- Xbox Hard Disk (./save) & File I/O / Volume Shims (stdcall) --- */
typedef struct { u16 len, max_len; const char *buf; } XBOX_ANSI_STR;
typedef struct { u32 root_dir; XBOX_ANSI_STR *obj_name; u32 attrs; } XBOX_OBJ_ATTR;
typedef struct { u32 status; u32 info; } XBOX_IO_STATUS;

static int tolower_c(int c) { return (c >= 'A' && c <= 'Z') ? (c + 32) : c; }

static int str_istarts_with(const char *s, const char *pfx) {
    while (*pfx) {
        if (tolower_c((u8)*s) != tolower_c((u8)*pfx)) return 0;
        s++; pfx++;
    }
    return 1;
}

static void str_copy_lim(char *dst, u32 dst_sz, const char *src) {
    u32 i = 0;
    if (!dst_sz) return;
    while (src && src[i] && i + 1 < dst_sz) { dst[i] = src[i]; i++; }
    dst[i] = 0;
}

static int str_ends_with(const char *s, const char *sfx) {
    u32 sl = 0, xl = 0;
    while (s[sl]) sl++;
    while (sfx[xl]) xl++;
    if (sl < xl) return 0;
    for (u32 i = 0; i < xl; i++) {
        if (s[sl - xl + i] != sfx[i]) return 0;
    }
    return 1;
}

static char g_save_root[512];
static char g_disc_root[512];

static void host_mkdir_p(const char *path) {
    char tmp[512];
    str_copy_lim(tmp, sizeof(tmp), path);
    for (u32 i = 1; tmp[i]; i++) {
        if (tmp[i] == '/') {
            tmp[i] = 0;
            syscall(39 /* SYS_mkdir */, tmp, 0755);
            tmp[i] = '/';
        }
    }
    if (tmp[0]) syscall(39 /* SYS_mkdir */, tmp, 0755);
}

static int host_stat_path(const char *path, u64 *out_sz, int *out_is_dir, u64 *out_ft) {
    u8 st[128];
    memset(st, 0, sizeof(st));
    if (!path || !path[0] || syscall(195 /* SYS_stat64 */, path, st) != 0) return -1;
    u32 mode = *(u32 *)(st + 16);
    u64 sz   = *(u64 *)(st + 44);
    u32 mt   = *(u32 *)(st + 64);
    int is_dir = ((mode & 0170000u) == 0040000u) ? 1 : 0;
    if (out_sz) *out_sz = is_dir ? 0ULL : sz;
    if (out_is_dir) *out_is_dir = is_dir;
    if (out_ft) *out_ft = ((u64)mt + 11644473600ULL) * 10000000ULL;
    return 0;
}

typedef struct {
    int  active;
    char sym[64];
    char tgt[256];
} XboxSymLink;

static XboxSymLink g_symlinks[16];

static void set_xbox_symlink(const char *sym, const char *tgt) {
    int free_slot = -1;
    for (int i = 0; i < 16; i++) {
        if (g_symlinks[i].active && strcasecmp(g_symlinks[i].sym, sym) == 0) {
            str_copy_lim(g_symlinks[i].tgt, sizeof(g_symlinks[i].tgt), tgt);
            return;
        }
        if (!g_symlinks[i].active && free_slot < 0) free_slot = i;
    }
    if (free_slot >= 0) {
        g_symlinks[free_slot].active = 1;
        str_copy_lim(g_symlinks[free_slot].sym, sizeof(g_symlinks[free_slot].sym), sym);
        str_copy_lim(g_symlinks[free_slot].tgt, sizeof(g_symlinks[free_slot].tgt), tgt);
    }
}

typedef struct {
    u8   open;
    u8   is_save;
    u8   is_dir;
    u8   delete_on_close;
    u8   dir_has_returned;
    void *dirp;
    char dir_mask[128];
    char path[512];
} XboxHandleInfo;

#define MAX_XBOX_FDS 512
static XboxHandleInfo g_handles[MAX_XBOX_FDS];

static void init_save_dirs(void) {
    if (g_save_root[0]) return;
    const char *disc = (access("./orig/mkd", 0) == 0) ? "./orig/mkd"
                     : (access("./mkd", 0) == 0) ? "./mkd" : "./orig/mkd";
    str_copy_lim(g_disc_root, sizeof(g_disc_root), disc);

    char exe_dir[512];
    memset(exe_dir, 0, sizeof(exe_dir));
    long r = syscall(85 /* SYS_readlink */, "/proc/self/exe", exe_dir, sizeof(exe_dir) - 1);
    if (r > 0) {
        exe_dir[r] = 0;
        int last_sl = -1;
        for (int i = 0; exe_dir[i]; i++) if (exe_dir[i] == '/') last_sl = i;
        if (last_sl > 0) exe_dir[last_sl] = 0;
        else str_copy_lim(exe_dir, sizeof(exe_dir), ".");
        if (str_ends_with(exe_dir, "/lib32")) {
            u32 l = 0; while (exe_dir[l]) l++;
            exe_dir[l - 6] = 0;
        }
        if (str_ends_with(exe_dir, "/build/recomp")) {
            u32 l = 0; while (exe_dir[l]) l++;
            exe_dir[l - 13] = 0;
        }
    } else {
        str_copy_lim(exe_dir, sizeof(exe_dir), ".");
    }
    if (!exe_dir[0]) str_copy_lim(exe_dir, sizeof(exe_dir), ".");
    /* AppImage: the exe is on a read-only mount; the game data folder (cwd) holds save/ */
    {
        const char *sd = getenv("MKD_DATA_DIR");
        if (sd && *sd) str_copy_lim(exe_dir, sizeof(exe_dir), sd);
    }

    u32 bi = 0;
    while (exe_dir[bi] && bi + 8 < sizeof(g_save_root)) { g_save_root[bi] = exe_dir[bi]; bi++; }
    const char *sfx = "/save";
    for (u32 j = 0; sfx[j] && bi + 1 < sizeof(g_save_root); j++) g_save_root[bi++] = sfx[j];
    g_save_root[bi] = 0;

    char sub[512];
    host_mkdir_p(g_save_root);
    const char *dirs[] = {
        "/UDATA", "/UDATA/4d570019",
        "/TDATA", "/TDATA/4d570019", "/TDATA/4d570019/$u",
        "/ZDATA"
    };
    for (int d = 0; d < 6; d++) {
        str_copy_lim(sub, sizeof(sub), g_save_root);
        u32 k = 0; while (sub[k]) k++;
        for (u32 j = 0; dirs[d][j] && k + 1 < sizeof(sub); j++) sub[k++] = dirs[d][j];
        sub[k] = 0;
        host_mkdir_p(sub);
    }

    set_xbox_symlink("\\??\\D:", "\\Device\\CdRom0");
    set_xbox_symlink("\\??\\T:", "\\Device\\Harddisk0\\partition1\\TDATA\\4d570019");
    set_xbox_symlink("\\??\\U:", "\\Device\\Harddisk0\\partition1\\UDATA\\4d570019");
    set_xbox_symlink("\\??\\Z:", "\\Device\\Harddisk0\\partition2");
    printf("[recomp] Emulated Xbox Hard Disk rooted at: %s\n", g_save_root);
}

static void resolve_case_components(char *path, u32 path_sz, u32 prefix_len) {
    u32 i = prefix_len;
    while (path[i] == '/') i++;
    while (path[i]) {
        u32 seg_start = i;
        while (path[i] && path[i] != '/') i++;
        char saved = path[i];
        path[i] = 0;
        if (access(path, 0) != 0 && seg_start > 0) {
            path[seg_start - 1] = 0;
            void *d = opendir(path[0] ? path : "/");
            path[seg_start - 1] = '/';
            if (d) {
                u8 *ent;
                while ((ent = (u8 *)readdir(d)) != 0) {
                    const char *name = (const char *)(ent + 11);
                    if (strcasecmp(name, path + seg_start) == 0) {
                        u32 j = 0;
                        while (name[j] && seg_start + j < i) {
                            path[seg_start + j] = name[j];
                            j++;
                        }
                        break;
                    }
                }
                closedir(d);
            }
        }
        path[i] = saved;
        while (path[i] == '/') i++;
    }
    (void)path_sz;
}

static int translate_obj_path_raw(const XBOX_OBJ_ATTR *oa, char *out, u32 out_sz, int *out_is_save) {
    init_save_dirs();
    out[0] = 0;
    if (out_is_save) *out_is_save = 0;

    char raw[512];
    const XBOX_ANSI_STR *s = oa ? oa->obj_name : 0;
    u32 n = (s && s->buf) ? s->len : 0;
    if (n >= sizeof(raw)) n = sizeof(raw) - 1;
    if (n) memcpy(raw, s->buf, n);
    raw[n] = 0;
    for (u32 i = 0; i < n; i++) if (raw[i] == '\\') raw[i] = '/';

    /* Strip trailing slashes unless root */
    while (n > 1 && raw[n - 1] == '/' && raw[n - 2] != ':') raw[--n] = 0;

    u32 root_h = oa ? oa->root_dir : 0;
    if (root_h >= 0x1000u && root_h < 0x1000u + MAX_XBOX_FDS) {
        u32 idx = root_h - 0x1000u;
        if (!g_handles[idx].open) return -1;
        const char *base = g_handles[idx].path;
        if (out_is_save) *out_is_save = g_handles[idx].is_save;
        const char *rel = raw;
        while (*rel == '/') rel++;
        u32 bi = 0;
        while (base[bi] && bi + 2 < out_sz) { out[bi] = base[bi]; bi++; }
        u32 pfx = bi;
        if (rel[0]) {
            out[bi++] = '/';
            for (u32 ri = 0; rel[ri] && bi + 1 < out_sz; ri++) out[bi++] = rel[ri];
        }
        out[bi] = 0;
        resolve_case_components(out, out_sz, pfx);
        return 0;
    }

    const char *p = raw;
    if (p[0] == '/' && p[1] == '?' && p[2] == '?' && p[3] == '/') p += 4;

    char base_buf[512];
    const char *rel = "";
    int is_save = 0;

    if (p[0] && p[1] == ':') {
        int drv = tolower_c((u8)p[0]);
        rel = p + 2;
        while (*rel == '/') rel++;
        if (drv == 'd') {
            str_copy_lim(base_buf, sizeof(base_buf), g_disc_root);
            is_save = 0;
        } else if (drv == 'u') {
            str_copy_lim(base_buf, sizeof(base_buf), g_save_root);
            u32 l = 0; while (base_buf[l]) l++;
            str_copy_lim(base_buf + l, sizeof(base_buf) - l, "/UDATA/4d570019");
            is_save = 1;
        } else if (drv == 't') {
            str_copy_lim(base_buf, sizeof(base_buf), g_save_root);
            u32 l = 0; while (base_buf[l]) l++;
            str_copy_lim(base_buf + l, sizeof(base_buf) - l, "/TDATA/4d570019");
            is_save = 1;
        } else if (drv == 'z') {
            str_copy_lim(base_buf, sizeof(base_buf), g_save_root);
            u32 l = 0; while (base_buf[l]) l++;
            str_copy_lim(base_buf + l, sizeof(base_buf) - l, "/ZDATA");
            is_save = 1;
        } else {
            /* Unmounted MU drive letter (F:..M:) */
            return -1;
        }
    } else if (str_istarts_with(p, "/Device/CdRom0")) {
        str_copy_lim(base_buf, sizeof(base_buf), g_disc_root);
        rel = p + 14;
        while (*rel == '/') rel++;
        is_save = 0;
    } else if (str_istarts_with(p, "/Device/Harddisk0/")) {
        const char *q = p + 18;
        if (str_istarts_with(q, "partition1")) {
            str_copy_lim(base_buf, sizeof(base_buf), g_save_root);
            rel = q + 10;
            while (*rel == '/') rel++;
            is_save = 1;
        } else if (str_istarts_with(q, "partition")) {
            str_copy_lim(base_buf, sizeof(base_buf), g_save_root);
            u32 l = 0; while (base_buf[l]) l++;
            str_copy_lim(base_buf + l, sizeof(base_buf) - l, "/ZDATA");
            rel = q + 9;
            while (*rel && *rel != '/') rel++;
            while (*rel == '/') rel++;
            is_save = 1;
        } else {
            return -1;
        }
    } else if (p[0] == '/') {
        return -1;
    } else {
        str_copy_lim(base_buf, sizeof(base_buf), g_disc_root);
        rel = p;
        is_save = 0;
    }

    if (out_is_save) *out_is_save = is_save;
    u32 bi = 0;
    while (base_buf[bi] && bi + 2 < out_sz) { out[bi] = base_buf[bi]; bi++; }
    u32 pfx = bi;
    if (rel[0]) {
        out[bi++] = '/';
        for (u32 ri = 0; rel[ri] && bi + 1 < out_sz; ri++) out[bi++] = rel[ri];
    }
    out[bi] = 0;
    resolve_case_components(out, out_sz, pfx);
    return 0;
}

/* ---- Mod file overrides --------------------------------------------------------
 * mkd_pc exports MKD_MOD_DIRS = "<mod>/files\n<mod>/files..." (highest priority first).
 * Any disc (D:\) path is looked up in those folders before orig/mkd. A path that already
 * points into a mod folder (relative open through a directory handle opened from a mod)
 * is re-resolved too, so mods can add whole new folders. */
#define MAX_MOD_DIRS 256
static char g_mod_dirs[MAX_MOD_DIRS][384];
static u32  g_mod_dir_len[MAX_MOD_DIRS];
static int  g_n_mod_dirs = -1;

static u32 str_len_u(const char *s) { u32 n = 0; while (s[n]) n++; return n; }

static void init_mod_dirs(void) {
    if (g_n_mod_dirs >= 0) return;
    g_n_mod_dirs = 0;
    const char *e = getenv("MKD_MOD_DIRS");
    while (e && *e && g_n_mod_dirs < MAX_MOD_DIRS) {
        u32 n = 0;
        while (e[n] && e[n] != '\n') n++;
        if (n > 0 && n < sizeof(g_mod_dirs[0])) {
            memcpy(g_mod_dirs[g_n_mod_dirs], e, n);
            g_mod_dirs[g_n_mod_dirs][n] = 0;
            while (n > 1 && g_mod_dirs[g_n_mod_dirs][n - 1] == '/') g_mod_dirs[g_n_mod_dirs][--n] = 0;
            g_mod_dir_len[g_n_mod_dirs] = n;
            printf("[mods] file overrides from %s\n", g_mod_dirs[g_n_mod_dirs]);
            g_n_mod_dirs++;
        }
        e += n;
        while (*e == '\n') e++;
    }
}

static void mod_overlay_path(char *out, u32 out_sz) {
    init_mod_dirs();
    if (g_n_mod_dirs <= 0) return;
    const char *rel = 0;
    u32 dl = str_len_u(g_disc_root);
    if (!strncmp(out, g_disc_root, dl) && (out[dl] == '/' || out[dl] == 0)) rel = out + dl;
    int from_mod = -1;
    for (int i = 0; !rel && i < g_n_mod_dirs; i++) {
        u32 ml = g_mod_dir_len[i];
        if (!strncmp(out, g_mod_dirs[i], ml) && (out[ml] == '/' || out[ml] == 0)) { rel = out + ml; from_mod = i; }
    }
    if (!rel) return;
    while (*rel == '/') rel++;
    if (!*rel) return; /* the drive root itself */
    char relbuf[512];
    str_copy_lim(relbuf, sizeof(relbuf), rel);
    if (!strncmp(rel, "art/mka_blank_", 14)) {            /* Kreate-a-Fighter's hidden fighters */
        str_copy_lim(relbuf, sizeof(relbuf), "kreate/");
        str_copy_lim(relbuf + 7, sizeof(relbuf) - 7, rel + 8);
    }
    char cand[512];
    for (int i = 0; i < g_n_mod_dirs; i++) {
        u32 ml = g_mod_dir_len[i];
        if (ml + 2 + str_len_u(relbuf) >= sizeof(cand)) continue;
        memcpy(cand, g_mod_dirs[i], ml);
        cand[ml] = '/';
        str_copy_lim(cand + ml + 1, sizeof(cand) - ml - 1, relbuf);
        resolve_case_components(cand, sizeof(cand), ml);
        if (access(cand, 0) == 0) {
            if (i != from_mod) {
                static u32 logged;
                if (logged < 200u) { logged++; printf("[mods] D:/%s -> %s\n", relbuf, cand); }
            }
            str_copy_lim(out, out_sz, cand);
            return;
        }
    }
    if (from_mod >= 0) { /* not in any mod: fall back to the disc */
        if (dl + 2 + str_len_u(relbuf) >= out_sz) return;
        memcpy(out, g_disc_root, dl);
        out[dl] = '/';
        str_copy_lim(out + dl + 1, out_sz - dl - 1, relbuf);
        resolve_case_components(out, out_sz, dl);
    }
}

static int translate_obj_path(const XBOX_OBJ_ATTR *oa, char *out, u32 out_sz, int *out_is_save) {
    int is_save = 0;
    int r = translate_obj_path_raw(oa, out, out_sz, &is_save);
    if (out_is_save) *out_is_save = is_save;
    if (r == 0 && !is_save && out[0]) mod_overlay_path(out, out_sz);
    return r;
}

static void translate_nt_path(const XBOX_ANSI_STR *s, char *out, u32 out_sz) {
    XBOX_OBJ_ATTR oa = { 0, (XBOX_ANSI_STR *)s, 0x40u };
    translate_obj_path(&oa, out, out_sz, 0);
}

static u32 __attribute__((stdcall)) shim_XGetVideoFlags(void);

/* Main-menu movies on a texture (movie table loop flag 1: ARCADE / CHESS / PUZZLE / KONQUEST.SFD behind the first four
 * rows). The game (0x1BF110 -> 0x1E2DE0) has its Sofdec player decode into texture slot 0 (0x4754C0, 0x38 bytes: +0x20
 * player, +0x24 RwTexture 256x512 made by 0x1E2D40, +0x2C object count, +0x30 menu object, +0x34 its own texture) and
 * puts that texture on the menu object; 0x1E2F80 frees the slot. That player gives no frames here (the square stayed
 * white), so the texture switch is done here and mkd_pc decodes the movie (MkdBridge.loop_path, MKD_TEX_MOVIE draws). */
static u32 g_lm_rwtex, g_lm_d3d;
static void loop_movie_stop(void)
{
    if (!g_bridge || !g_lm_rwtex) return;
    g_lm_rwtex = g_lm_d3d = 0;
    g_bridge->loop_path[0] = 0;
    g_bridge->loop_seq++;
    printf("[movie] menu movie stopped\n");
}
/* 2D space width: the game lays its 2D out on a 640-wide screen in 4:3 (XGetVideoFlags without WIDESCREEN) and on
 * 720 in 16:9, while the back buffer stays 720 wide; mapping 4:3 2D as 720 squeezed every menu, HUD and movie
 * into the left 8/9 of the picture (user report Dec 27). MKD_2D_WIDTH=<n> forces a width. */
static void ui_width_tick(void)
{
    static int force = -1;
    if (force < 0) { const char *e = getenv("MKD_2D_WIDTH"); force = 0; if (e) while (*e >= '0' && *e <= '9') force = force * 10 + (*e++ - '0'); }
    if (!g_bridge) return;
    u32 w = force > 0 ? (u32)force : (shim_XGetVideoFlags() & 1u) ? 720u : 640u;
    if (g_bridge->width != w) { printf("[display] 2D space now %u x 480\n", w); g_bridge->width = w; }
    { static int d = -1; if (d < 0) d = getenv("MKD_DBG_2DEXT") != 0;      /* x / y range of this frame's 2D vertices */
      if (d && g_bridge->vert_count && (g_bridge->frame_seq % 100u) == 0u) {
          float x0 = 1e9f, x1 = -1e9f, y0 = 1e9f, y1 = -1e9f;
          for (u32 i = 0; i < g_bridge->vert_count && i < MKD_MAX_VERTS; i++) {
              const MkdVert2D *v = &g_bridge->verts[i];
              if (v->x < x0) x0 = v->x; if (v->x > x1) x1 = v->x; if (v->y < y0) y0 = v->y; if (v->y > y1) y1 = v->y; }
          { const char *e = getenv("MKD_DBG_2DEXT"); u32 want = 0; while (*e >= '0' && *e <= '9') want = want * 10u + (u32)(*e++ - '0');
            if (want == g_bridge->frame_seq) for (u32 c = 0; c < g_bridge->cmd_count && c < MKD_MAX_CMDS; c++) {
              const MkdDrawCmd *cm = &g_bridge->cmds[c]; float a0 = 1e9f, a1 = -1e9f, b0 = 1e9f, b1 = -1e9f;
              for (u32 i = cm->first_vert; i < cm->first_vert + cm->vert_count && i < MKD_MAX_VERTS; i++) {
                  const MkdVert2D *v = &g_bridge->verts[i]; if (v->x < a0) a0 = v->x; if (v->x > a1) a1 = v->x; if (v->y < b0) b0 = v->y; if (v->y > b1) b1 = v->y; }
              printf("[2dcmd] %u n %u x %.1f..%.1f y %.1f..%.1f tex %08X %ux%u\n", c, cm->vert_count, a0, a1, b0, b1, cm->tex_id, cm->tex_w, cm->tex_h); } }
          printf("[2dext] frame %u: %u verts x %.1f..%.1f y %.1f..%.1f (space %u)\n", g_bridge->frame_seq, g_bridge->vert_count, x0, x1, y0, y1, w); } }
}
static void loop_movie_tick(void)          /* every frame: the menu freed the slot -> stop */
{
    if (g_lm_rwtex && *(u32 *)(0x004754C0u + 0x24u) != g_lm_rwtex) loop_movie_stop();
}
static void translate_nt_path(const XBOX_ANSI_STR *s, char *out, u32 out_sz);
static u32 loop_movie_start(u32 movie_id, const u32 *entry)
{
    static int off = -1;
    if (off < 0) off = getenv("MKD_NO_MENU_MOVIES") != 0;
    u32 slot = 0x004754C0u, rwtex = *(u32 *)(slot + 0x24u);
    if (off || !rwtex || !g_bridge) return 0;
    int n = *(int *)(slot + 0x2Cu);
    if (n < 1) n = 1;
    for (int k = 0; k < n && k < 2; k++) {          /* what 0x1E2DE0 does before it starts the player */
        u32 obj = *(u32 *)(slot + 0x30u + 4u * (u32)k);
        if (obj && ((u32 (*)(u32))0x0014C1F0u)(obj) != rwtex) ((void (*)(u32, u32))0x0014C1D0u)(obj, rwtex);
    }
    u32 ras = *(u32 *)rwtex, off2 = *(u32 *)0x00622BDCu;
    u32 d3d = (ras >= 0x00010000u && off2 < 0x1000u) ? *(u32 *)(ras + off2) : 0u;
    u32 wide = (shim_XGetVideoFlags() & 1u) && entry[3] >= 0x00010000u;
    const char *name = (const char *)(wide ? entry[3] : entry[0]);
    char xp[256] = "D:\\moviexbox\\", hp[512];
    int i = 13, j = 0;
    while (name && name[j] && i + 1 < 256) xp[i++] = name[j++];
    xp[i] = 0;
    XBOX_ANSI_STR xs = { (u16)i, (u16)(i + 1), xp };
    translate_nt_path(&xs, hp, sizeof(hp));
    if (!d3d || access(hp, 0) != 0) return 0;
    g_lm_rwtex = rwtex;
    g_lm_d3d = d3d;
    for (i = 0; hp[i] && i + 1 < 512; i++) g_bridge->loop_path[i] = hp[i];
    g_bridge->loop_path[i] = 0;
    g_bridge->loop_seq++;
    printf("[movie] menu movie %u: %s on texture %08X (fmt %08X)\n", movie_id, hp, d3d, *(u32 *)(d3d + 12));
    return 0;
}

static u32 shim_play_sfd(u32 movie_id, u32 skip_cb) {
    (void)skip_cb;
    if (!g_bridge || movie_id >= 44u) return 0;
    const u32 *entry = (const u32 *)(0x00430dc0u + movie_id * 32u);
    if (entry[6] != 0) return loop_movie_start(movie_id, entry);

    /* XC_VIDEO_FLAGS_WIDESCREEN = 1 (what shim_XGetVideoFlags returns); 0x10000 never matched, so 16:9 played the
     * 4:3 movies (LOGON / openingn / TITLEN / quadn instead of LOGOW / openingw / TITLEW / quadw) */
    u32 use_wide = (shim_XGetVideoFlags() & 1u) && entry[3] >= 0x00010000u;
    const char *name = (const char *)(use_wide ? entry[3] : entry[0]);
    if (!name || !name[0]) return 0;

    char xbox_path[256];
    const char *pfx = "D:\\moviexbox\\";
    int i = 0;
    while (pfx[i]) { xbox_path[i] = pfx[i]; i++; }
    int j = 0;
    while (name[j] && i + 1 < 256) xbox_path[i++] = name[j++];
    xbox_path[i] = 0;

    XBOX_ANSI_STR xs = { (u16)i, (u16)(i + 1), xbox_path };
    char host_path[512];
    translate_nt_path(&xs, host_path, sizeof(host_path));
    if (access(host_path, 0) != 0) return 0;

    if (!g_bridge->pc_attached) {
        if (movie_id == 41u) *(u32 *)0x00469c00u = 1u;
        else if (movie_id == 4u || movie_id == 43u) *(u32 *)0x00469bfcu = 1u;
        return 1u;
    }
    i = 0;
    while (host_path[i] && i + 1 < 512) { g_bridge->sfd_path[i] = host_path[i]; i++; }
    g_bridge->sfd_path[i] = 0;
    g_bridge->sfd_movie_id = movie_id;
    u32 req = g_bridge->sfd_req_seq + 1u;
    g_bridge->sfd_req_seq = req;
    while (g_bridge->sfd_ack_seq != req) usleep(2000);

    if (g_bridge->sfd_result == 1u) {
        if (movie_id == 41u) *(u32 *)0x00469c00u = 1u;
        else if (movie_id == 4u || movie_id == 43u) *(u32 *)0x00469bfcu = 1u;
        return 1u;
    }
    return 0u;
}

static u8 __attribute__((stdcall)) shim_RtlEqualString(
    const XBOX_ANSI_STR *s1, const XBOX_ANSI_STR *s2, u8 case_ins)
{
    if (!s1 || !s2 || s1->len != s2->len) return 0;
    for (u16 i = 0; i < s1->len; i++) {
        int a = (u8)s1->buf[i], b = (u8)s2->buf[i];
        if (case_ins) { a = tolower_c(a); b = tolower_c(b); }
        if (a != b) return 0;
    }
    return 1;
}
static void *cdecl_malloc(u32 sz) { return game_alloc(sz ? sz : 1, 16u); }
static void *cdecl_calloc(u32 n, u32 sz) { return game_alloc((n ? n : 1) * (sz ? sz : 1), 16u); }
static u32 __attribute__((stdcall)) shim_RtlCreateHeap(u32 fl, void *base, u32 res, u32 com, void *lock, void *par) {
    (void)fl; (void)base; (void)res; (void)com; (void)lock; (void)par;
    return 0x12340000u;
}
static void * __attribute__((stdcall)) shim_RtlAllocHeap(u32 heap, u32 fl, u32 sz) {
    (void)heap; (void)fl;
    return game_alloc(sz ? sz : 1, 16u);
}
static u32 __attribute__((stdcall)) shim_RtlFreeHeap(u32 heap, u32 fl, void *p) {
    (void)heap; (void)fl;
    game_free(p); /* ignores pointers it does not own and double frees */
    return 1;
}
static int orig_RwEngineOpen(void *p) ASM_NAME(orig_RwEngineOpen);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_RwEngineOpen:\n"
    "mov edx, DWORD PTR ds:0x623c70\n"
    XJMP("0x001fb586")
    ".att_syntax prefix\n"
);
static int shim_RwEngineOpen(void *p)
{
    int r = orig_RwEngineOpen(p);
    printf("[recomp] RwEngineOpen() -> %d (fpSystem=%08X)\n", r, *(u32 *)0x00623b34);
    if (!r) {
        typedef int (*rw_sys_fn)(int, void *, void *, int);
        rw_sys_fn fp = (rw_sys_fn)(*(u32 *)0x00623b34);
        if (fp) {
            int sr = fp(0xb, (void *)0x00623b68, 0, 0x1d); /* rwDEVICESYSTEMSTANDARDS */
            printf("[recomp] fpSystem(STANDARDS) -> %d (fpRasterCreate=%08X)\n", sr, *(u32 *)0x00623b78);
        }
        *(u32 *)0x00622c20 = 0x002F806Cu;
        *(u32 *)0x00622c68 = 0x20;
        *(u32 *)0x00623c70 = 2; /* rwENGINE_OPENED */
        return 1;
    }
    return r;
}
static int orig_RwEngineStart(void) ASM_NAME(orig_RwEngineStart);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_RwEngineStart:\n"
    "sub esp, 8\n"
    "push 0\n"
    XJMP("0x001fb125")
    ".att_syntax prefix\n"
);
static void shim_261b80(void *p, u32 v) { if (p) *(u32 *)((u8 *)p + 0x4c) = v; }
static void shim_261b90(void *p, u32 v) { if (p) *(u32 *)((u8 *)p + 0x50) = v; }
static void shim_261ba0(void *p, u32 v) { if (p) *(u32 *)((u8 *)p + 0x54) = v; }
static void shim_261bb0(void *p, u32 v) {
    if (p) *(u32 *)((u8 *)p + 0x58) = v;
    if (g_bridge) {
        union { u32 u; float f; } uv;
        uv.u = v;
        if (uv.f >= 0.0f && uv.f <= 2.0f) g_bridge->sfx_master_vol = uv.f;
    }
}
static void shim_261bc0(void *p, u32 v) { if (p) *(u32 *)((u8 *)p + 0x5c) = v; }
static void shim_261bd0(void *p, u32 v) { if (p) *(u32 *)((u8 *)p + 0x60) = v; }
static void shim_261be0(void *p, u32 v) { if (p) *(u32 *)((u8 *)p + 0x64) = v; }
static float orig_27a20(u32 p, u32 out) ASM_NAME(orig_27a20);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_27a20:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x24\n"
    XJMP("0x00027a26")
    ".att_syntax prefix\n"
);
static float shim_27a20(u32 p, u32 out) {
    if (!p || !*(u32 *)(p + 0x10)) return 0.0f;
    return orig_27a20(p, out);
}
static int orig_38060(u32 p) ASM_NAME(orig_38060);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_38060:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x2c\n"
    XJMP("0x00038066")
    ".att_syntax prefix\n"
);
static int shim_38060(u32 p) {
    if (!p || !*(u32 *)(p + 0x10)) return 0;
    return orig_38060(p);
}
static u8 *orig_RwRasterLock(u32 r, u32 level, u32 mode) ASM_NAME(orig_RwRasterLock);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_RwRasterLock:\n"
    "sub esp, 0x14\n"
    "mov eax, DWORD PTR ds:0x622bdc\n"
    XJMP("0x002039b8")
    ".att_syntax prefix\n"
);
static u8 *shim_RwRasterLock(u32 ppixels, u32 raster, u32 mode) {
    if (!ppixels || !raster) return 0;
    return orig_RwRasterLock(ppixels, raster, mode);
}
static int orig_261930(void *p, void *q) ASM_NAME(orig_261930);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_261930:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x0c\n"
    XJMP("0x00261936")
    ".att_syntax prefix\n"
);
static int shim_261930(void *p, void *q) {
    if (!p) return 0;
    return orig_261930(p, q);
}
static int shim_RwEngineStart(void)
{
    int r = orig_RwEngineStart();
    printf("[recomp] RwEngineStart() -> %d (RwDevice.fpSystem=%08X)\n", r, *(u32 *)0x00623b34);
    if (!r) {
        *(u32 *)0x00623c70 = 4; /* rwENGINE_STARTED */
        return 1;
    }
    return r;
}
static u32 __attribute__((stdcall)) shim_HalGetIntVec(u32 lvl, u8 *irql) {
    if (irql) *irql = 3;
    return 3;
}
static void __attribute__((stdcall)) shim_KeInitInt(
    void *intr, void *sr, void *ctx, u32 vec, u8 irql, u32 mode, u8 share)
{
    (void)intr; (void)sr; (void)ctx; (void)vec; (void)irql; (void)mode; (void)share;
}
static u8 __attribute__((stdcall)) shim_KeConnInt(void *intr) { (void)intr; return 1; }
static void * __attribute__((stdcall)) shim_MmClaimGpu(u32 sz, u32 *base) {
    if (base) *base = 0x10000;
    return game_alloc(sz ? sz : 0x10000, 0x1000u);
}
static void * __attribute__((stdcall)) shim_MmMapIo(u32 phys, u32 sz, u32 prot) {
    (void)sz; (void)prot;
    if (phys >= 0xFD000000u && phys < 0xFE000000u) return (void *)phys;
    return game_alloc(sz ? sz : 0x1000, 0x1000u);
}
static void __attribute__((stdcall)) shim_MmUnmapIo(void *base, u32 sz) { (void)base; (void)sz; }
static u32 shim_audio_ring_241000(u32 obj, u32 mode, u32 req, u32 *out) {
    (void)obj; (void)mode; (void)req;
    if (out) { out[0] = 0; out[1] = 0; }
    return 0;
}
static volatile u32 g_next_voice_seq = 1u;

static void push_sfx_cmd(const MkdSfxCmd *c) {
    if (!g_bridge) return;
    u32 w = g_bridge->sfx_write;
    if (w - g_bridge->sfx_read < MKD_SFX_RING_SIZE) {
        u32 slot = w & (MKD_SFX_RING_SIZE - 1u);
        g_bridge->sfx_ring[slot] = *c;
        __asm__ volatile("" ::: "memory");
        g_bridge->sfx_write = w + 1u;
    }
}

static float compute_mkd_sound_vol(int sound_id, float in_vol, int is_new, u8 *out_cat, u32 *out_bidx, u32 *out_sidx) {
    if (sound_id < 0 || sound_id >= 0x1c38) return -1.0f;
    if (!(in_vol > 0.0f)) in_vol = 0.0f;
    if (in_vol > 1.0f) in_vol = 1.0f;

    u32 off = 0x003FDFF0u + (u32)sound_id * 28u;
    u32 bidx = *(u32 *)(off + 0u);
    u32 sidx = *(u32 *)(off + 4u);
    if (*(u32 *)0x0061C414u == 6u && bidx == 8u) bidx = 0x8Du;
    if (bidx >= 0xA4u) return -1.0f;

    u8 cat = *(u8 *)(off + 20u); /* 0x003FE004 */
    if (cat >= 12u) return -1.0f;
    u8 slider = *(u8 *)(0x00430CBCu + (u32)cat * 8u);
    if (slider >= 6u) return -1.0f;

    float snd_gain = *(float *)(off + 16u); /* 0x003FE000 */
    float cat_gain = *(float *)(0x00430CB8u + (u32)cat * 8u);

    /* User volume sliders at 0x005FC980[0..5]; default 1.0f only before options init */
    int any_slider = 0;
    for (int i = 0; i < 6; i++) {
        if (*(u32 *)(0x005FC980u + (u32)i * 4u) != 0u) { any_slider = 1; break; }
    }
    float slider_gain = any_slider ? *(float *)(0x005FC980u + (u32)slider * 4u) : 1.0f;

    float v = in_vol * snd_gain * cat_gain * slider_gain;
    if (is_new && *(u32 *)0x0061C414u == 6u && bidx != 0x8Cu && bidx < 0x72u) {
        v *= 0.55f;
    }
    if (!(v > 0.0f)) v = 0.0f;
    if (v > 1.0f) v = 1.0f;

    if (out_cat)  *out_cat  = cat;
    if (out_bidx) *out_bidx = bidx;
    if (out_sidx) *out_sidx = sidx;
    return v;
}

/* Mod-only sounds (ids 0x7000..0x7FFF, e.g. the announcer names of imported MKDA fighters, set by
 * roster.inc.c on select page 2): played from mods/<mod>/audio/<bank>/<index>.* by mkd_pc. Each
 * group borrows the volume/category of a real sound of the same kind. */
#define MOD_SOUND_BASE 0x7000
static const struct { int lo, hi, donor; const char *bank; } g_mod_sounds[] = {
    { 0x7000, 0x7100, 0x99, "mod:da_names" },     /* select-screen names (donor: Scorpion's name) */
    { 0x7100, 0x7200, 0x99, "mod:da_wins" },      /* "<name> wins" */
};
/* Mod sound table (roster.ini [sounds], filled by roster.inc.c): id (0x2000..0x6FFF, 0x7200..0xFFFF) -> bank name,
 * event, gain, category. The bank is played by name by mkd_pc (a mod ships it as
 * files/sndsxbox/<bank>.mbx/.msx), e.g. the GameCube-only c_goro / fighter_goro banks. */
#define RS_SND_MAX 12288
static struct { u16 id, ev; u8 cat; float gain; char bank[24]; } g_rs_snd[RS_SND_MAX];
static u32 g_rs_snd_n;

static int rs_snd_find(int id) {
    u32 lo = 0, hi = g_rs_snd_n;               /* sorted by id when parsed */
    while (lo < hi) {
        u32 mid = (lo + hi) / 2;
        if (g_rs_snd[mid].id == (u16)id) return (int)mid;
        if (g_rs_snd[mid].id < (u16)id) lo = mid + 1; else hi = mid;
    }
    return -1;
}

/* volume of a table sound (same steps as compute_mkd_sound_vol) */
static float mod_sound_vol(float in_vol, float snd_gain, u8 cat) {
    if (!(in_vol > 0.0f)) in_vol = 0.0f;
    if (in_vol > 1.0f) in_vol = 1.0f;
    if (cat >= 12u) return -1.0f;
    u8 slider = *(u8 *)(0x00430CBCu + (u32)cat * 8u);
    if (slider >= 6u) return -1.0f;
    float cat_gain = *(float *)(0x00430CB8u + (u32)cat * 8u);
    int any_slider = 0;
    for (int i = 0; i < 6; i++)
        if (*(u32 *)(0x005FC980u + (u32)i * 4u) != 0u) { any_slider = 1; break; }
    float slider_gain = any_slider ? *(float *)(0x005FC980u + (u32)slider * 4u) : 1.0f;
    float v = in_vol * snd_gain * cat_gain * slider_gain;
    if (!(v > 0.0f)) v = 0.0f;
    if (v > 1.0f) v = 1.0f;
    return v;
}

static u32 shim_play_sfx_ex(int sound_id, float pan, float vol, float pitch) {
    {   static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_SOUND") ? 1 : 0;
        if (dbg) {      /* MKD_DBG_SOUND=2 also prints the game's callers (frame-pointer chain) */
            u32 fp = (u32)(uintptr_t)__builtin_frame_address(0), ra[4] = { 0 };
            if (getenv("MKD_DBG_SOUND")[0] == '2')
                for (int k = 0; k < 4 && fp > 0x10000u && fp < 0xF0000000u; k++) {
                    ra[k] = ((u32 *)(uintptr_t)fp)[1]; fp = ((u32 *)(uintptr_t)fp)[0];
                }
            printf("[sound] play id 0x%x  %08x %08x %08x %08x\n", sound_id, ra[0], ra[1], ra[2], ra[3]);
        } }
    const char *mod_bank = 0;
    u32 mod_idx = 0;
    float mod_vol = -1.0f;
    u8 mod_cat = 0;
    if ((sound_id >= 0x2000 && sound_id < 0x7000) || (sound_id >= 0x7200 && sound_id < 0x10000)) {   /* 0x8000+: Armageddon fighters from no 22 */
        int k = rs_snd_find(sound_id);
        if (k < 0) return 0u;
        mod_bank = g_rs_snd[k].bank;
        mod_idx = g_rs_snd[k].ev;
        mod_cat = g_rs_snd[k].cat;
        mod_vol = mod_sound_vol(vol, g_rs_snd[k].gain, mod_cat);
        if (mod_vol < 0.0f || !g_bridge) return 0u;
        static u32 logged;
        if (logged < 40u && getenv("MKD_DBG_SOUND")) { logged++; printf("[sound] mod table sound 0x%x = %s/%u\n", sound_id, mod_bank, mod_idx); }
    }
    for (u32 i = 0; i < sizeof(g_mod_sounds) / sizeof(g_mod_sounds[0]); i++)
        if (sound_id >= g_mod_sounds[i].lo && sound_id < g_mod_sounds[i].hi) {
            mod_bank = g_mod_sounds[i].bank;
            mod_idx = (u32)(sound_id - g_mod_sounds[i].lo);
            sound_id = g_mod_sounds[i].donor;
        }
    u8 cat = 0;
    u32 bidx = 0, sidx = 0;
    float mkd_vol;
    const char *bname;
    if (mod_vol >= 0.0f) {
        mkd_vol = mod_vol; cat = mod_cat; bname = mod_bank; sidx = mod_idx;
    } else {
    if (!g_bridge || sound_id < 0 || sound_id >= 0x1c38) return 0u;
    mkd_vol = compute_mkd_sound_vol(sound_id, vol, 1, &cat, &bidx, &sidx);
    if (mkd_vol < 0.0f) return 0u;

    bname = *(const char **)(0x003FC490u + bidx * 36u + 12u);
    }
    if (mod_bank && mod_vol < 0.0f) {
        bname = mod_bank; sidx = mod_idx;
        static u32 logged;
        if (logged < 40u) { logged++; printf("[sound] mod sound %s/%u\n", mod_bank, mod_idx); }
    }
    if (!bname || !bname[0]) return 0u;

    if (!(pan >= -2.0f)) pan = -2.0f;
    else if (pan > 2.0f) pan = 2.0f;
    if (!(pitch >= 0.5f)) pitch = 0.5f;
    else if (pitch > 1.5f) pitch = 1.5f;

    u32 seq = __sync_fetch_and_add(&g_next_voice_seq, 1u) & 0x0FFFFFFFu;
    if (seq == 0u) seq = __sync_fetch_and_add(&g_next_voice_seq, 1u) & 0x0FFFFFFFu;
    u32 vid = 0x10000000u | seq;

    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_PLAY;
    c.voice_id = vid;
    str_copy_lim(c.bank, sizeof(c.bank), bname);
    c.sfx_idx = sidx;
    c.vol = mkd_vol;
    c.pan = pan;
    c.pitch = pitch;
    c.category = cat;
    push_sfx_cmd(&c);
    { static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_SOUND") ? 1 : 0;
      if (dbg) printf("[sound]   -> voice %08x %s/%u\n", vid, bname, sidx); }
    return vid;
}

static u32 shim_play_sfx(int sound_id, float vol) {
    return shim_play_sfx_ex(sound_id, 0.0f, vol, 1.0f);
}
/* play event <ev> of a sound bank by name (a mod's files/sndsxbox/<bank>.mbx/.msx), as an effect (category 5) */
static u32 host_play_bank(const char *bank, u32 ev, float gain) {
    if (!g_bridge || !bank || !bank[0]) return 0u;
    float v = mod_sound_vol(1.0f, gain, 5u);
    if (v <= 0.0f) return 0u;
    u32 seq = __sync_fetch_and_add(&g_next_voice_seq, 1u) & 0x0FFFFFFFu;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_PLAY; c.voice_id = 0x10000000u | (seq ? seq : 1u);
    str_copy_lim(c.bank, sizeof(c.bank), bank);
    c.sfx_idx = ev; c.vol = v; c.pan = 0.0f; c.pitch = 1.0f; c.category = 5u;
    push_sfx_cmd(&c);
    if (getenv("MKD_DBG_SOUND")) printf("[sound] host plays %s/%u\n", bank, ev);
    return c.voice_id;
}

static u32 shim_play_sfx_pan_pitch(int sound_id, float pan, float vol, float pitch) {
    return shim_play_sfx_ex(sound_id, pan, vol, pitch);
}

static void shim_update_voice_vol(u32 handle, int sound_id, float vol) {
    if (!g_bridge || !handle || sound_id < 0 || sound_id >= 0x1c38) return;
    u8 cat = 0;
    float mkd_vol = compute_mkd_sound_vol(sound_id, vol, 0, &cat, 0, 0);
    if (mkd_vol < 0.0f) return;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_UPDATE;
    c.voice_id = handle;
    c.vol = mkd_vol;
    c.pan = -999.0f; /* preserve current pan */
    c.pitch = 0.0f;  /* preserve current pitch */
    c.category = cat;
    push_sfx_cmd(&c);
}

static void shim_update_voice_pan_vol(u32 handle, int sound_id, float pan, float vol) {
    if (!g_bridge || !handle || sound_id < 0 || sound_id >= 0x1c38) return;
    u8 cat = 0;
    float mkd_vol = compute_mkd_sound_vol(sound_id, vol, 0, &cat, 0, 0);
    if (mkd_vol < 0.0f) return;
    if (!(pan >= -2.0f)) pan = -2.0f;
    else if (pan > 2.0f) pan = 2.0f;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_UPDATE;
    c.voice_id = handle;
    c.vol = mkd_vol;
    c.pan = pan;
    c.pitch = 0.0f;
    c.category = cat;
    push_sfx_cmd(&c);
}

static void dbg_sound_stop(const char *what, u32 handle) {
    static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_SOUND") ? 1 : 0;
    if (!dbg) return;
    printf("[sound] %s %08x  from %08x\n", what, handle, (u32)(uintptr_t)__builtin_return_address(0));
}

static void shim_stop_voice(u32 handle) {
    dbg_sound_stop("stop", handle);
    if (!g_bridge || !handle) return;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_STOP;
    c.voice_id = handle;
    push_sfx_cmd(&c);
}

static void shim_stop_all_voices(void) {
    dbg_sound_stop("stop all", 0);
    if (!g_bridge) return;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_STOP_ALL;
    push_sfx_cmd(&c);
}

static void shim_pause_all_voices(void) {
    if (!g_bridge) return;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_PAUSE;
    push_sfx_cmd(&c);
}

static void shim_resume_all_voices(void) {
    if (!g_bridge) return;
    MkdSfxCmd c;
    memset(&c, 0, sizeof(c));
    c.cmd = MKD_SFX_CMD_RESUME;
    push_sfx_cmd(&c);
}

static u32 shim_is_voice_playing(u32 handle) {
    if (!g_bridge || !handle || !g_bridge->pc_attached) return 0u;
    /* Check unread commands in sfx_ring first so frame-0 queries never miss */
    u32 r = g_bridge->sfx_read;
    u32 w = g_bridge->sfx_write;
    int pending_state = -1;
    while (r != w) {
        const MkdSfxCmd *c = &g_bridge->sfx_ring[r & (MKD_SFX_RING_SIZE - 1u)];
        if (c->cmd == MKD_SFX_CMD_STOP_ALL) pending_state = 0;
        else if (c->voice_id == handle) {
            if (c->cmd == MKD_SFX_CMD_PLAY) pending_state = 1;
            else if (c->cmd == MKD_SFX_CMD_STOP) pending_state = 0;
        }
        r++;
    }
    if (pending_state >= 0) return (u32)pending_state;

    for (u32 i = 0; i < MKD_MAX_ACTIVE_SFX; i++) {
        if (g_bridge->sfx_active_ids[i] == handle) return 1u;
    }
    return 0u;
}

static void shim_bank_load_1b7910(int bank_id) {
    if (bank_id < 0 || bank_id >= 0xA3) return;
    *(u32 *)(0x003FC490u + (u32)bank_id * 0x24u) = 0x77770000u | (u32)bank_id;
    *(u32 *)(0x003FC494u + (u32)bank_id * 0x24u) = 0u;
}

static void shim_bank_unload_1b76b0(int bank_id) {
    if (bank_id < 0 || bank_id >= 0xA3) return;
    *(u32 *)(0x003FC490u + (u32)bank_id * 0x24u) = 0u;
    *(u32 *)(0x003FC494u + (u32)bank_id * 0x24u) = 0u;
}

static void shim_clear_bank_slot_1b84f0(int slot_or_bank) {
    if (__builtin_return_address(0) == (void *)0x001B84DBu) {
        /* 0x001B84D6 passes bank_id instead of slot_id; safely clear matching slot(s) in 0..27 */
        for (u32 s = 0; s < 28u; s++) {
            if (*(u32 *)(0x003FDB80u + s * 8u) == (u32)slot_or_bank) {
                *(u32 *)(0x003FDB80u + s * 8u) = 0xFFFFFFFFu;
                *(u8  *)(0x003FDB84u + s * 8u) = 0u;
            }
        }
        return;
    }
    if ((u32)slot_or_bank < 28u) {
        *(u32 *)(0x003FDB80u + (u32)slot_or_bank * 8u) = 0xFFFFFFFFu;
        *(u8  *)(0x003FDB84u + (u32)slot_or_bank * 8u) = 0u;
    }
}

static u32 shim_mbx_enum_events_25f360(void *mbx_ptr, u32 **out_list) {
    u32 v = (u32)mbx_ptr;
    if ((v & 0xFFFF0000u) != 0x77770000u) return 0u;
    u32 bidx = v & 0xFFFFu;
    if (bidx >= 0xA3u) return 0u;
    const char *bname = *(const char **)(0x003FC490u + bidx * 36u + 12u);
    if (!bname || !bname[0]) return 0u;

    char xbox_path[256];
    const char *pfx = "D:\\sndsxbox\\";
    u32 i = 0;
    while (pfx[i]) { xbox_path[i] = pfx[i]; i++; }
    for (u32 j = 0; bname[j] && i + 5 < sizeof(xbox_path); j++) xbox_path[i++] = bname[j];
    xbox_path[i++] = '.'; xbox_path[i++] = 'm'; xbox_path[i++] = 'b'; xbox_path[i++] = 'x';
    xbox_path[i] = 0;

    XBOX_ANSI_STR xs = { (u16)i, (u16)(i + 1u), xbox_path };
    char host_path[512];
    translate_nt_path(&xs, host_path, sizeof(host_path));
    int fd = open(host_path, 0);
    if (fd < 0) return 0u;
    long sz = lseek(fd, 0, 2);
    lseek(fd, 0, 0);
    if (sz < 0x24 || sz > 0x100000) { close(fd); return 0u; }
    u8 *mbx = (u8 *)malloc((u32)sz);
    if (!mbx || read(fd, mbx, (u32)sz) != (int)sz) { free(mbx); close(fd); return 0u; }
    close(fd);

    u16 n_trk = *(u16 *)(mbx + 0x0Au);
    u16 n_ev  = *(u16 *)(mbx + 0x0Cu);
    u32 off_map = *(u32 *)(mbx + 0x20u);
    u32 count = 0u;
    u32 *dst = (u32 *)0x005EDEF0u;
    for (u32 ev = 0; ev < n_ev && count < 512u && off_map + (ev + 1u) * 2u <= (u32)sz; ev++) {
        int trk = (int)(*(short *)(mbx + off_map + ev * 2u)) - 1;
        if (trk >= 0 && trk < (int)n_trk) {
            dst[count++] = ev;
        }
    }
    free(mbx);
    if (out_list) *out_list = dst;
    return count;
}
static u32 __attribute__((stdcall)) shim_ret1(void) { return 1; }
static u32 g_dummy_surf[64];
static u32 g_fence_ring[512];
static u32 g_gpu_put = 0x00100000u;
static u32 __attribute__((stdcall)) shim_D3DCreateDevice(
    u32 adp, u32 typ, void *hwnd, u32 flags, void *pp, void **ppDev)
{
    (void)adp; (void)typ; (void)hwnd; (void)flags; (void)pp;
    if (ppDev) *ppDev = (void *)0x002F8070u;
    *(u32 *)0x002f8068 = 0x002F8070u; /* D3D__pDevice */
    *(u32 *)0xFD003244u = 0x00100000u; /* PFIFO DMA_GET */
    *(u32 *)(0x002f8070u + 0x0000u) = 0x80100000u; /* m_pPut */
    *(u32 *)(0x002f8070u + 0x0024u) = 0x80100000u; /* m_pBase */
    *(u32 *)(0x002f8070u + 0x0028u) = 0x801F8000u; /* m_pThreshold */
    *(u32 *)(0x002f8070u + 0x0030u) = (u32)&g_gpu_put;
    *(u32 *)(0x002f8070u + 0x0038u) = 0xFFu;
    *(u32 *)(0x002f8070u + 0x0040u) = 0x80200000u; /* m_pEnd */
    *(u32 *)(0x002f8070u + 0x0048u) = (u32)g_fence_ring;
    *(u32 *)(0x002f8070u + 0x1c20u) = 0xFD003200u; /* PFIFO regs */
    g_dummy_surf[0] = 0x00010100u; /* refcount=0x100 */
    g_dummy_surf[1] = 0x00200000u; /* Data phys addr */
    g_dummy_surf[3] = 0x00011200u; /* Format: D3DFMT_LIN_A8R8G8B8 (0x12 << 8) */
    g_dummy_surf[4] = 0x01DF02CFu; /* Size: 720x480 */
    *(u32 *)(0x002f8070u + 0x1a04u) = (u32)g_dummy_surf; /* BackBuffer */
    *(u32 *)(0x002f8070u + 0x1a08u) = (u32)g_dummy_surf; /* DepthStencil */
    *(u32 *)(0x002f8070u + 0x1a14u) = (u32)g_dummy_surf; /* Front/BackBuffer[0] */
    *(u32 *)(0x002f8070u + 0x1a18u) = (u32)g_dummy_surf; /* BackBuffer[1] */
    *(u32 *)(0x002f8070u + 0x1a1cu) = (u32)g_dummy_surf; /* BackBuffer[2] */
    *(u32 *)(0x002f8070u + 0x0794u) = (u32)g_dummy_surf; /* Current RenderTarget */
    *(u32 *)0x002f9c98 = 0xFD000000u;
    printf("[recomp] Direct3D_CreateDevice -> OK (002F8070)\n");
    return 0; /* D3D_OK */
}
static u32 __attribute__((stdcall)) shim_CDeviceInit(void *pp) {
    (void)pp;
    *(u32 *)0x002f9c98 = 0xFD000000u; /* NV2A RegBase */
    printf("[recomp] D3D::CDevice::Init -> OK\n");
    return 0; /* D3D_OK */
}
static int is_offscreen_rt(void);
static void rt_note(const char *kind, u32 stride, u32 n);
static void sh_clear(void);
static void sh_im2d(u32 raster);
static int sh_dirty(u32 data);
static u32 __attribute__((stdcall)) shim_D3DClear(u32 a, void *b, u32 c, u32 d, u32 e, u32 f) {
    (void)a; (void)b; (void)c; (void)e; (void)f;
    if (is_offscreen_rt()) { rt_note("clear", c, d); sh_clear(); return 0; }
    if (g_bridge) g_bridge->clear_color = d;
    return 0;
}
static void shim_D3DBlockUntilVerticalBlank(void) {
    static int chk = 0, fast = 0;
    if (!chk) { chk = 1; fast = (getenv("MKD_HEADLESS") != 0); }
    u64 t0 = shim_KeQueryPerf();
    usleep(fast ? 500 : 16000);
    waith_add(0, (u32)__builtin_return_address(0), shim_KeQueryPerf() - t0);
}

static void flush_pending_tex(int commit);
static u32 g_ke_tick_count = 1000u;

static int shim_force_stage(void) {
    extern char *getenv(const char *);
    const char *s = getenv("MKD_FORCE_STAGE");
    if (s && s[0]) {
        int v = 0;
        for (int i = 0; s[i] >= '0' && s[i] <= '9'; i++) v = v * 10 + (s[i] - '0');
        return v;
    }
    return 0x12;
}



static int orig_64eb0(u32 a, u32 b, u32 c) ASM_NAME(orig_64eb0);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_64eb0:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "sub esp, 0x18\n"
    XJMP("0x00064eb6")
    ".att_syntax prefix\n"
);
static int shim_64eb0(u32 a, u32 b, u32 c) {
    int r = orig_64eb0(a, b, c);
    static u32 n = 0;
    { static u32 m; const float *fb = (const float *)b, *fa = (const float *)a;
      if (r && m < 300u && g_bridge && (*(u32 *)(b + 0x80) & 7u) == 2u && fb[8] > 5.0f) { m++;   /* contacts with big trigger cylinders */
        printf("[zonehit] f=%u a: type %u pos %.2f %.2f %.2f r %.2f h %.2f | words %08X %08X %08X | b: pos %.2f %.2f %.2f r %.2f h %.2f  a+0x80 %08X a+0x84 %08X\n", g_bridge->frame_seq,
               *(u32 *)(a + 0x80) & 7u, fa[4], fa[5], fa[6], fa[8], fa[9], *(u32 *)(a + 0x30), *(u32 *)(a + 0x34), *(u32 *)(a + 0x38), fb[4], fb[5], fb[6], fb[8], fb[9],
               *(u32 *)(a + 0x80), *(u32 *)(a + 0x84)); } }
    if (n < 400u && g_bridge) { /* MKD_COLL_LOG only: first 400 sweep tests */
        n++;
        const float *fa = (const float *)a, *fb = (const float *)b, *fc = (const float *)c;
        printf("[sweep] r=%d ta=%u tb=%u a=[%.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f] b=[%.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f] c=[%.2f %.2f %.2f %.2f]\n",
               r, *(u32 *)(a + 0x80) & 7u, *(u32 *)(b + 0x80) & 7u,
               fa[0], fa[1], fa[2], fa[3], fa[4], fa[5], fa[6], fa[7], fa[8], fa[9], fa[10], fa[11],
               fb[0], fb[1], fb[2], fb[3], fb[4], fb[5], fb[6], fb[7], fb[8], fb[9], fb[10], fb[11], fb[12], fb[13], fb[14],
               c ? fc[0] : 0.f, c ? fc[1] : 0.f, c ? fc[2] : 0.f, c ? fc[3] : 0.f);
    }
    return r;
}
/* ---- MKD_COLL_LOG=1: log every stage-collision callback event (0x0062162C) ---- */
typedef int (*mkd_coll_cb_t)(int *ev);
static mkd_coll_cb_t g_coll_orig = 0;
static int coll_log_wrap(int *ev) {
    int r = g_coll_orig ? g_coll_orig(ev) : 0;
    if (ev) {
        u32 f = (u32)ev[3];
        const float *cp = (const float *)(u32)ev[2];
        u32 st = (f >= 0x00010000u) ? *(u32 *)(f + 0x214u) : 0u;
        const float *p1 = *(u32 *)0x0062101Cu ? (const float *)(*(u32 *)(*(u32 *)0x0062101Cu + 0x30u) + 0xA0u) : 0;
        const float *p2 = *(u32 *)0x00621088u ? (const float *)(*(u32 *)(*(u32 *)0x00621088u + 0x30u) + 0xA0u) : 0;
        printf("[coll] f=%u id=0x%X type=%d flags=%X fighter=%08X st=%X cp=(%.2f %.2f %.2f) ret=%d from=%08X P1 %.2f %.2f %.2f P2 %.2f %.2f %.2f\n",
               g_bridge ? g_bridge->frame_seq : 0u, ev[0], ev[1], ev[4], f, st,
               cp ? cp[0] : 0.f, cp ? cp[1] : 0.f, cp ? cp[2] : 0.f, r, (u32)__builtin_return_address(0),
               p1 ? p1[0] : 0.f, p1 ? p1[1] : 0.f, p1 ? p1[2] : 0.f, p2 ? p2[0] : 0.f, p2 ? p2[1] : 0.f, p2 ? p2[2] : 0.f);
        if (f >= 0x00010000u) {     /* the generic arena callback's own gate (0x2D8F0): fighter +0x14, *(fighter +0x18) +0x5C */
            u32 q = *(u32 *)(f + 0x18u);
            printf("[coll]   gate: +14 %08X +18 %08X ->5C %08X\n", *(u32 *)(f + 0x14u), q, q >= 0x10000u ? *(u32 *)(q + 0x5Cu) : 0u);
        }
    }
    return r;
}
static void coll_log_tick(void) {
    static int en = -1;
    if (en < 0) en = getenv("MKD_COLL_LOG") != 0;
    if (!en) return;
    u32 cur = *(u32 *)0x0062162cu;
    if (cur && cur != (u32)coll_log_wrap) { g_coll_orig = (mkd_coll_cb_t)cur; *(u32 *)0x0062162cu = (u32)coll_log_wrap;
        printf("[coll] wrapped stage collision callback %08X\n", cur); }
}

static void glow_flush(void);
static u32 __attribute__((stdcall)) shim_D3DSwap(u32 flags) {
    (void)flags;
    static int frame = 0;
    *(u32 *)(0x002f8070u + 0x0000u) = 0x80100000u; /* reset m_pPut */
    frame++;
    g_frame_no = (u32)frame;
    if (frame == 300 && getenv("MKD_TEST_LOCKS")) lk_test();
    if (g_dbg3d_force && g_bridge && g_bridge->frame_seq >= g_dbg3d_force) { /* bug-report draw dump finished */
        extern int fflush(void *);
        printf("[bugreport] draw dump of frame %u complete\n", g_dbg3d_force);
        fflush(0);
        g_dbg3d_force = 0;
    }
    g_ke_tick_count += 17u;
    {   /* MKD_TEST_CRASH=<frame>: deliberate NULL write to exercise the crash reporter */
        static int tc = -2;
        if (tc == -2) { const char *e = getenv("MKD_TEST_CRASH"); tc = e ? (int)dbg_parse_u32(&e) : -1; }
        if (tc > 0 && frame == tc) { printf("[recomp] MKD_TEST_CRASH: faulting on purpose\n"); *(volatile u32 *)0 = 0xDEADu; }
        static int th = -2; /* MKD_TEST_HANG=<frame>: spin forever to exercise the hang watchdog */
        if (th == -2) { const char *e = getenv("MKD_TEST_HANG"); th = e ? (int)dbg_parse_u32(&e) : -1; }
        if (th > 0 && frame == th) { printf("[recomp] MKD_TEST_HANG: spinning on purpose\n"); for (volatile u32 k = 0;; k++) ; }
    }
    {
        extern char *getenv(const char *);
        const char *fs = getenv("MKD_FORCE_STAGE");
        if (fs && fs[0]) {
            *(int *)0x0062031Cu = shim_force_stage();
        }
    }
    if (frame == 1 || (frame % 60) == 0) {
        extern int fflush(void *);
        printf("[recomp] D3DDevice_Swap frame=%d cmds=%u verts=%u tex=%u\n",
               frame, g_bridge ? g_bridge->cmd_count : 0,
               g_bridge ? g_bridge->vert_count : 0,
               g_bridge ? g_bridge->tex_pool_used : 0);
        fflush(0);
    }
    {   /* MKD_DBG_CHARID=1: log every change of the players' fighter ids (roster debugging) */
        static int dbg = -1; static u32 l1 = 0xFFFFFFFFu, l2 = 0xFFFFFFFFu;
        if (dbg < 0) dbg = getenv("MKD_DBG_CHARID") ? 1 : 0;
        if (dbg) {
            u32 c1 = *(volatile u32 *)0x00621018u, c2 = *(volatile u32 *)0x00621084u;
            if (c1 != l1 || c2 != l2) printf("[charid] frame %d: P1 %d P2 %d\n", frame, (int)c1, (int)c2);
            l1 = c1; l2 = c2;
            /* background flags (*0x620F2C +0x70): bit 3 = fighters get the mirrored reflection
             * object (0x6D0BA -> 0x136860, needs a REFLECT model matching *_obj_to_shadow_bone_map) */
            static u32 lf = 0xFFFFFFFFu;
            u32 bg = *(volatile u32 *)0x00620F2Cu, fl = bg ? *(volatile u32 *)(bg + 0x70u) : 0xFFFFFFFEu;
            if (fl != lf) printf("[charid] frame %d: background %08x flags %08x\n", frame, bg, fl);
            lf = fl;
            /* reflection map check: player +0x58 fighter data +0x1B4 = {count, {u32, slot}[]},
             * slots index the reflection object's (+0x60) bones (+0x48, count +0x4C) */
            static u32 lchk[2];
            for (int pl = 0; pl < 2; pl++) {
                u32 P = pl ? 0x00621030u : 0x00620FC4u;
                u32 fd = *(volatile u32 *)(P + 0x58u), ro = *(volatile u32 *)(P + 0x60u);
                u32 t = fd ? *(volatile u32 *)(fd + 0x1B4u) : 0;
                u32 key = fd ^ ro ^ t;
                if (!t || !ro || key == lchk[pl]) continue;
                lchk[pl] = key;
                u32 n = *(volatile u32 *)t, arr = *(volatile u32 *)(t + 4u), mx = 0;
                for (u32 i = 0; i < n && i < 256u; i++) { u32 sl = *(volatile u32 *)(arr + 8u * i + 4u); if (sl > mx) mx = sl; }
                printf("[charid] frame %d: P%d reflection map %u entries, max bone slot %u, reflection object has %u bones%s\n",
                       frame, pl + 1, n, mx, *(volatile u32 *)(ro + 0x4Cu), mx >= *(volatile u32 *)(ro + 0x4Cu) ? "  <-- OUT OF RANGE" : "");
            }
        }
    }
    {   /* MKD_FORCE_P2=<id>: test aid, P2's fighter id is overwritten while no P2 fighter is loaded
         * (select screen -> fight load), e.g. 42 = first roster fighter for "fatality on Reptile". */
        static int f2 = -2;
        if (f2 == -2) { const char *e = getenv("MKD_FORCE_P2"); f2 = -1; if (e) { int v = 0; while (*e >= '0' && *e <= '9') v = v * 10 + (*e++ - '0'); f2 = v; } }
        if (f2 >= 0 && frame > 1500 && *(volatile u32 *)0x00621088u == 0 && *(volatile u32 *)0x00621084u < 176u)
            *(volatile u32 *)0x00621084u = (u32)f2;
    }
    {   /* MKD_FORCE_P1=<id>: the same for P1 (0x621018, fighter object 0x62101C) */
        static int f1 = -2;
        if (f1 == -2) { const char *e = getenv("MKD_FORCE_P1"); f1 = -1; if (e) { int v = 0; while (*e >= '0' && *e <= '9') v = v * 10 + (*e++ - '0'); f1 = v; } }
        if (f1 >= 0 && frame > 1500 && *(volatile u32 *)0x0062101Cu == 0 && *(volatile u32 *)0x00621018u < 176u)
            *(volatile u32 *)0x00621018u = (u32)f1;
    }
    {   /* MKD_FORCE_ALT=<mask>: test aid, alt costume for P1 (bit 0) / P2 (bit 1) while that player's
         * fighter isn't loaded: player struct +0x14 bit 0 (P1 0x620FD8, P2 0x621044) picks the master
         * table's alt pack (0x16BDA9) */
        static int fa = -2;
        if (fa == -2) { const char *e = getenv("MKD_FORCE_ALT"); fa = e ? (int)(*e - '0') : 0; }
        if (fa > 0 && frame > 1500) {
            if ((fa & 1) && *(volatile u32 *)0x0062101Cu == 0) *(volatile u32 *)0x00620FD8u |= 1u;
            if ((fa & 2) && *(volatile u32 *)0x00621088u == 0) *(volatile u32 *)0x00621044u |= 1u;
        }
        /* MKD_FORCE_AP=<mask>: same for the second colour set (+0x14 bit 1: player data field 19 / 21 =
         * the costume's _ap section, FUN_0016E3B0; what a mirror match gives player 2) */
        static int fp = -2;
        if (fp == -2) { const char *e = getenv("MKD_FORCE_AP"); fp = e ? (int)(*e - '0') : 0; }
        if (fp > 0 && frame > 1500) {
            if ((fp & 1) && *(volatile u32 *)0x0062101Cu == 0) *(volatile u32 *)0x00620FD8u |= 2u;
            if ((fp & 2) && *(volatile u32 *)0x00621088u == 0) *(volatile u32 *)0x00621044u |= 2u;
        }
    }
    rs_frame_tick();                    /* roster.inc.c: restore the select grid after page 2 */
    qm_tick();
    ui_width_tick();
    loop_movie_tick();
    ch_tick();                          /* cheatmenu.inc.c: saved cheat settings, applied once */
    if (g_bridge) {
        glow_flush();
        mkd_debug_cheats_tick(g_bridge);
        fc_tick();
        if ((g_fc_no_ui || g_fc_menu) && !g_kb_on) {   /* free camera: no interface (from the pause menu: no menu either) */
            bridge_drop_2d();
            for (u32 i = 0; i < g_bridge->cmd3d_count; i++) g_bridge->cmds3d[i].order2d = 0;
        }
        fc_draw();                      /* freecam.inc.c: the controls panel */
        ch_fps_draw();
        ct_panel();                     /* cheatmenu.inc.c: PLAYER 1 / 2 + BUTTON ICONS on the controller screen */
        vc_draw();                      /* vscpu.inc.c: CPU difficulty on the select screen (RT) */
        ps_hint_draw();                 /* roster.inc.c: "L3" / "R3" beside the select grid when it has more pages */
        ar_flare_emit();                /* arena.inc.c: Deadly Alliance's lens flare (after the free camera's interface cut) */
        coll_log_tick();
        {
            static int ll = -1; static u64 last_us = 0;
            if (ll < 0) ll = getenv("MKD_LOAD_LOG") != 0;
            u64 now = shim_KeQueryPerf();
            if (ll && last_us && now - last_us > 250000ULL) {
                printf("[load] frame %d took %u ms: %u reads, %u KB, %u ms in read()\n", frame,
                       (u32)(now - last_us) / 1000u, g_io_calls, g_io_bytes / 1024u, (u32)g_io_us / 1000u);
                prof_dump_reset("slow frame");
            } else if (g_prof_eip && (frame % 60) == 0) {
                prof_dump_reset("reset"), (void)0;
            }
            last_us = now; g_io_us = 0; g_io_calls = 0; g_io_bytes = 0;
            g_main_last_swap_ms = (u32)(now >> 10);
        }
        if (getenv("MKD_DBG_P2HP") && frame >= ({ const char *e_ = getenv("MKD_DBG_P2HP"); u32 v_ = 0; while (*e_ >= 0x30 && *e_ <= 0x39) v_ = v_ * 10u + (u32)(*e_++ - 0x30); v_; })) { /* test aid: clamp P2 health (float @ 0x0062103C) so rounds end in one hit
                                                       (a value > 1 = only from that frame on) */
            float *hp = (float *)0x0062103cu;
            if ((frame % 120) == 0) printf("[dbg] hp p1=%f p2=%f\n", *(float *)0x00620fd0u, *hp);
            if (*hp > 0.02f && *hp <= 1.5f) *hp = 0.02f;
            float *h1 = (float *)0x00620fd0u;       /* MKD_DBG_P1FULL=1: P1 never loses */
            if (getenv("MKD_DBG_P1FULL") && *h1 > 0.0f && *h1 < 1.0f) *h1 = 1.0f;
        }
        if ((frame % 1200) == 0)
        {
            if (g_lock_contended) printf("[locks] %u waits so far, %u given up\n", g_lock_contended, g_lock_stolen);
            printf("[recomp] game heap: used %u KB of %u KB (live pool %u KB, peak %u KB); contiguous: live %u KB, peak %u KB of %u KB\n",
                   (g_ga_top ? g_ga_top - GA_BASE : 0u) / 1024u, (GA_END - GA_BASE) / 1024u, g_ga_live / 1024u, g_ga_peak / 1024u,
                   g_ct_live * 4u, g_ct_peak * 4u, CT_PAGES * 4u);
            if (getenv("MKD_CT_OWNERS")) ct_owners();
        }
        g_bridge->frame_seq = (u32)frame;
        g_dbg3d_seq = 0;
        if (g_bridge->pc_attached) {
            /* wait up to 5 s by the clock: on Windows usleep(<1000) only yields (px_win.c), so a count of
             * 25000 short sleeps ran out in a few ms and the next frame was written while mkd_pc was still
             * drawing this one (black / half-drawn frames flickering in) */
            u64 t0 = shim_KeQueryPerf(), tw = 0;
            while (g_bridge->ack_seq != g_bridge->frame_seq && (tw = shim_KeQueryPerf() - t0) < 5000000ULL)
                usleep(tw < 3000ULL ? 200 : 1000);
            flush_pending_tex(g_bridge->ack_seq == g_bridge->frame_seq);
        } else {
            flush_pending_tex(0);
            usleep(100);
        }
        g_bridge->cmd_count = 0;
        g_bridge->vert_count = 0;
        g_bridge->idx_count = 0;
        g_bridge->cmd3d_count = 0;
        g_bridge->vert3d_count = 0;
        g_bridge->idx3d_count = 0;
        g_bridge->tex_pool_used = 0;
    } else {
        usleep(16000);
    }
    /* Cap to 60.0 FPS default (16,667 us/frame) so uncapped GL swap doesn't speed up the game */
    {
        extern char *getenv(const char *);
        if (!getenv("MKD_NO_FPS_CAP")) {
            static u64 next_us = 0;
            struct { u32 tv_sec; u32 tv_nsec; } ts = {0, 0};
            syscall(265, 1, &ts);
            u64 now_us = (u64)ts.tv_sec * 1000000ULL + (u64)(ts.tv_nsec / 1000u);
            if (!next_us || now_us > next_us + 100000ULL) next_us = now_us;
            if (next_us > now_us) {
                u32 wait_us = (u32)(next_us - now_us);
                if (wait_us > 100u && wait_us < 20000u) usleep(wait_us);
            }
            next_us += 16667ULL;
        }
    }
    return 0;
}

/* RenderWare 2D draw hooks -> MkdBridge */
#define MAX_CACHED_TEX 8192
typedef struct {
    u32 id;
    u32 data;
    u32 pdat;
    u32 fmt;
} CachedTexEntry;
static CachedTexEntry g_cached_tex[MAX_CACHED_TEX];
static int g_num_cached_tex = 0;
static CachedTexEntry g_pending_tex[512];
static int g_num_pending_tex = 0;

/* PLAYER VS CPU (vscpu.inc.c): player 2's cursor box PS_P2_HL (screen_engine.ssf, select screen) is sent as
 * tools/menu/cpu_box.png while the mode is on. Found by the texture-pack hash of its upload (src/pc/texmod.c). */
static int g_vc_on;
static u32 g_vc_hl_tex;
#include "cpu_box.h"
/* CPU VS CPU (vscpu.inc.c): player 1's cursor box PS_P1_HL becomes tools/menu/cpu_box_p1.png as well */
static int g_cc_on;
static u32 g_cc_hl_tex;
#include "cpu_box_p1.h"
static uint64_t vc_texhash(u32 w, u32 h, u32 fmt, const u8 *data, u32 bytes)
{
    uint64_t x = 0x9E3779B97F4A7C15ull ^ ((uint64_t)w << 32) ^ ((uint64_t)h << 8) ^ fmt;
    u32 i = 0;
    for (; i + 8 <= bytes; i += 8) { uint64_t v; memcpy(&v, data + i, 8); x ^= v; x *= 0xff51afd7ed558ccdull; x ^= x >> 32; }
    for (; i < bytes; i++) { x ^= data[i]; x *= 0x100000001b3ull; }
    x ^= x >> 33; x *= 0xc4ceb9fe1a85ec53ull; x ^= x >> 33;
    return x;
}
static void vc_box_fill(u8 *dst, int p1)         /* 256x256 linear BGRA */
{
    memset(dst, 0, 256u * 256u * 4u);
    if (p1) {
        for (u32 y = 0; y < CPU1_BOX_H; y++)
            memcpy(dst + ((CPU1_BOX_Y + y) * 256u + CPU1_BOX_X) * 4u, g_cpu_box_p1 + y * CPU1_BOX_W * 4u, CPU1_BOX_W * 4u);
        return;
    }
    for (u32 y = 0; y < CPU_BOX_H; y++)
        memcpy(dst + ((CPU_BOX_Y + y) * 256u + CPU_BOX_X) * 4u, g_cpu_box + y * CPU_BOX_W * 4u, CPU_BOX_W * 4u);
}

static int is_tex_cached(u32 id, u32 data, u32 pdat, u32 fmt) {
    for (int i = g_num_pending_tex - 1; i >= 0; i--) {
        if (g_pending_tex[i].id == id) {
            return (g_pending_tex[i].data == data &&
                    g_pending_tex[i].pdat == pdat &&
                    g_pending_tex[i].fmt  == fmt);
        }
    }
    for (int i = 0; i < g_num_cached_tex; i++) {
        if (g_cached_tex[i].id == id) {
            return (g_cached_tex[i].data == data &&
                    g_cached_tex[i].pdat == pdat &&
                    g_cached_tex[i].fmt  == fmt);
        }
    }
    return 0;
}
static void commit_tex_cached(u32 id, u32 data, u32 pdat, u32 fmt) {
    for (int i = 0; i < g_num_cached_tex; i++) {
        if (g_cached_tex[i].id == id) {
            g_cached_tex[i].data = data;
            g_cached_tex[i].pdat = pdat;
            g_cached_tex[i].fmt  = fmt;
            return;
        }
    }
    if (g_num_cached_tex < MAX_CACHED_TEX) {
        g_cached_tex[g_num_cached_tex].id   = id;
        g_cached_tex[g_num_cached_tex].data = data;
        g_cached_tex[g_num_cached_tex].pdat = pdat;
        g_cached_tex[g_num_cached_tex].fmt  = fmt;
        g_num_cached_tex++;
    }
}
static void mark_tex_cached(u32 id, u32 data, u32 pdat, u32 fmt) {
    for (int i = 0; i < g_num_pending_tex; i++) {
        if (g_pending_tex[i].id == id) {
            g_pending_tex[i].data = data;
            g_pending_tex[i].pdat = pdat;
            g_pending_tex[i].fmt  = fmt;
            return;
        }
    }
    if (g_num_pending_tex < 512) {
        g_pending_tex[g_num_pending_tex].id   = id;
        g_pending_tex[g_num_pending_tex].data = data;
        g_pending_tex[g_num_pending_tex].pdat = pdat;
        g_pending_tex[g_num_pending_tex].fmt  = fmt;
        g_num_pending_tex++;
    }
}
static void flush_pending_tex(int commit) {
    if (commit) {
        for (int ti = 0; ti < g_num_pending_tex; ti++) {
            commit_tex_cached(g_pending_tex[ti].id, g_pending_tex[ti].data,
                              g_pending_tex[ti].pdat, g_pending_tex[ti].fmt);
        }
    }
    g_num_pending_tex = 0;
}
/* Throw away this frame's 2D commands (builder screen, free camera without interface). A texture that
 * rode on one of them for its first upload never reached mkd_pc, so it must not count as sent either:
 * otherwise every later use of it draws a white box (HUD names, style labels). */
static void bridge_drop_2d(void) {
    for (u32 i = 0; i < g_bridge->cmd_count; i++) {
        const MkdDrawCmd *c = &g_bridge->cmds[i];
        if (c->tex_off == 0xFFFFFFFFu || !c->tex_id) continue;
        for (int k = 0; k < g_num_pending_tex; k++)
            if (g_pending_tex[k].id == c->tex_id) { g_pending_tex[k] = g_pending_tex[--g_num_pending_tex]; break; }
    }
    g_bridge->cmd_count = 0;
}

/* Throw away this frame's 2D commands that lie entirely above y = ymax (640x480 space): the fight HUD's health
 * bars, names, breakers and round skulls for Fatality Practice. Keeps the 2D/3D interleaving (order2d). */
static void bridge_drop_2d_above(float ymax) {
    static int dbg = -1;
    static u32 calls;
    if (dbg < 0) { const char *e = getenv("MKD_DBG_FPHUD"); dbg = e && *e == '1' ? 2 : 0; }
    if (dbg && ++calls % 400u == 200u) dbg = 1;   /* log one frame in 400 */
    u32 n = g_bridge->cmd_count, k = 0, map[MKD_MAX_CMDS + 1];
    for (u32 i = 0; i < n; i++) {
        MkdDrawCmd *c = &g_bridge->cmds[i];
        float lo = 1e9f, hi = -1e9f;
        for (u32 v = 0; v < c->vert_count && c->first_vert + v < MKD_MAX_VERTS; v++) {
            float y = g_bridge->verts[c->first_vert + v].y;
            if (y < lo) lo = y;
            if (y > hi) hi = y;
        }
        map[i] = k;
        if (c->vert_count && hi < ymax) {
            if (dbg == 1) printf("[fphud] drop cmd %u y %.0f..%.0f tex %#x\n", i, lo, hi, c->tex_id);
            if (c->tex_off != 0xFFFFFFFFu && c->tex_id)
                for (int t = 0; t < g_num_pending_tex; t++)
                    if (g_pending_tex[t].id == c->tex_id) { g_pending_tex[t] = g_pending_tex[--g_num_pending_tex]; break; }
            continue;
        }
        if (dbg == 1) printf("[fphud] keep cmd %u y %.0f..%.0f tex %#x\n", i, lo, hi, c->tex_id);
        if (k != i) g_bridge->cmds[k] = *c;
        k++;
    }
    map[n] = k;
    if (dbg == 1) dbg = 2;
    for (u32 i = 0; i < g_bridge->cmd3d_count; i++) {
        u32 o = g_bridge->cmds3d[i].order2d;
        g_bridge->cmds3d[i].order2d = o <= n ? map[o] : k;
    }
    g_bridge->cmd_count = k;
}

static void record_im2d(u32 prim_type, const MkdVert2D *verts, u32 nverts,
                        const u16 *idxs, u32 nidxs)
{
    if (!g_bridge) return;
    if (g_bridge->cmd_count >= MKD_MAX_CMDS) return;
    if (g_bridge->vert_count + nverts > MKD_MAX_VERTS) return;
    if (idxs && g_bridge->idx_count + nidxs > MKD_MAX_INDICES) return;
    /* Skip offscreen render-target 2D passes (e.g., 128x128 shadow blur) */
    if (is_offscreen_rt()) rt_note("im2d", 0, nverts);
    {
        u32 rt  = *(u32 *)(0x002f8070u + 0x1a04u);
        u32 bb0 = *(u32 *)(0x002f8070u + 0x1a14u);
        u32 bb1 = *(u32 *)(0x002f8070u + 0x1a18u);
        u32 bb2 = *(u32 *)(0x002f8070u + 0x1a1cu);
        if (rt && rt != bb0 && rt != bb1 && rt != bb2) {
            u32 r = 0; ((int (*)(int, void *))0x001fdd90)(1, &r);
            sh_im2d(r);
            return;
        }
    }

    typedef int (*rw_rs_get_fn)(int, void *);
    rw_rs_get_fn rs_get = (rw_rs_get_fn)0x001fdd90;
    u32 raster = 0, src_b = 5, dst_b = 6;
    rs_get(1, &raster);
    rs_get(10, &src_b);
    rs_get(11, &dst_b);

    MkdDrawCmd *cmd = &g_bridge->cmds[g_bridge->cmd_count++];
    cmd->prim_type  = prim_type;
    cmd->first_vert = g_bridge->vert_count;
    cmd->vert_count = nverts;
    cmd->first_idx  = g_bridge->idx_count;
    cmd->idx_count  = idxs ? nidxs : 0;
    cmd->tex_id     = raster;
    cmd->tex_off    = 0xFFFFFFFFu;
    cmd->tex_bytes  = 0;
    cmd->tex_w      = 0;
    cmd->tex_h      = 0;
    cmd->tex_fmt    = MKD_TEX_BGRA8;
    cmd->src_blend  = src_b;
    cmd->dst_blend  = dst_b;

    memcpy(&g_bridge->verts[g_bridge->vert_count], verts, nverts * sizeof(MkdVert2D));
    g_bridge->vert_count += nverts;
    if (idxs && nidxs) {
        memcpy(&g_bridge->indices[g_bridge->idx_count], idxs, nidxs * sizeof(u16));
        g_bridge->idx_count += nidxs;
    }

    if (raster && !is_tex_cached(raster, raster, 0, 0)) {
        u32 w = *(u32 *)(raster + 0x0C);
        u32 h = *(u32 *)(raster + 0x10);
        u32 stride = *(u32 *)(raster + 0x18);
        typedef u8 *(*rw_lock_fn)(u32, u8, int);
        typedef u32 (*rw_unlock_fn)(u32);
        u8 *px = ((rw_lock_fn)0x002039B0)(raster, 0, 2); /* rwRASTERLOCKREAD */
        if (px && w && h && w <= 2048 && h <= 2048) {
            u32 row_bytes = w * 4;
            u32 total = row_bytes * h;
            if (g_bridge->tex_pool_used + total <= MKD_TEX_POOL_SIZE) {
                cmd->tex_w = w;
                cmd->tex_h = h;
                cmd->tex_fmt = MKD_TEX_BGRA8;
                cmd->tex_off = g_bridge->tex_pool_used;
                cmd->tex_bytes = total;
                u8 *dst = &g_bridge->tex_pool[g_bridge->tex_pool_used];
                for (u32 y = 0; y < h; y++) {
                    memcpy(dst + y * row_bytes, px + y * (stride ? stride : row_bytes), row_bytes);
                }
                g_bridge->tex_pool_used += total;
                mark_tex_cached(raster, raster, 0, 0);
            }
        }
        if (px) ((rw_unlock_fn)0x00203D20)(raster);
    }
}

static void record_d3d_tex_stage(MkdDrawCmd *cmd, u32 tex, u32 stage) {
    if (tex < 0x00010000u) return;
    if (tex == g_lm_d3d) {                       /* the menu movie's texture: mkd_pc draws the movie frame */
        u32 f = *(u32 *)(tex + 0x0c);
        cmd->tex_id = tex;
        cmd->tex_w = 1u << ((f >> 20) & 0xFu);
        cmd->tex_h = 1u << ((f >> 24) & 0xFu);
        cmd->tex_fmt = MKD_TEX_MOVIE;
        cmd->tex_off = 0xFFFFFFFFu;
        cmd->tex_bytes = 0;
        /* The menu draws the square at vertex alpha 0x64 (MODULATE); the Xbox shows the movie far brighter than 39% of
         * its mask (user's emulator shots), so only the mask counts here (MKD_MENU_MOVIE_ALPHA=1 = keep the game's) */
        { static int keep = -1; if (keep < 0) keep = getenv("MKD_MENU_MOVIE_ALPHA") != 0;
          if (!keep) for (u32 k = 0; k < cmd->vert_count; k++) g_bridge->verts[cmd->first_vert + k].color |= 0xFF000000u; }
        { static u32 n; if (getenv("MKD_DBG_MENUMOVIE") && (n++ % 120u) == 0u) {
            const MkdVert2D *v = &g_bridge->verts[cmd->first_vert];
            printf("[movie] square: %u verts blend %u/%u prim %u tss0 cop %u %u %u aop %u %u %u", cmd->vert_count, cmd->src_blend, cmd->dst_blend, cmd->prim_type, *(u32 *)0x002f7c00u, *(u32 *)0x002f7c08u, *(u32 *)0x002f7c0cu, *(u32 *)0x002f7c10u, *(u32 *)0x002f7c18u, *(u32 *)0x002f7c1cu);
            for (u32 k = 0; k < cmd->vert_count && k < 4; k++) printf(" (%.0f,%.0f c%08X uv %.3f,%.3f)", v[k].x, v[k].y, v[k].color, v[k].u, v[k].v);
            printf("\n"); } }
        return;
    }
    u32 data = *(u32 *)(tex + 0x04);
    u32 fmt  = *(u32 *)(tex + 0x0c);
    u32 size = *(u32 *)(tex + 0x10);
    if (!data) return;
    const u8 *px = (const u8 *)(0x80000000u | data);
    u32 dfmt = (fmt >> 8) & 0xFFu;
    u32 pal = (dfmt == 0x0B) ? *(u32 *)(0x002f8070u + 0x0f98u + (stage & 3u) * 4u) : 0;
    u32 pdat = (pal >= 0x00010000u) ? *(u32 *)(pal + 0x04) : 0;
    if (dfmt == 0x12 || dfmt == 0x1E || dfmt == 0x11 || dfmt == 0x3F) {
        u32 lw = (size & 0xFFFu) + 1u;
        u32 lh = ((size >> 12) & 0xFFFu) + 1u;
        u32 lbytes = lw * lh * 4u;
        u32 step = lbytes / 32u;
        if (step < 4u) step = 4u;
        u32 h = 2166136261u;
        for (u32 o = 0; o + 4u <= lbytes; o += step) {
            h ^= *(const u32 *)(px + o);
            h *= 16777619u;
        }
        pdat = h;
    }
    if (dfmt == 0x0B && !pdat) return; /* Don't overwrite/cache P8 texture before palette is bound */
    /* Content fingerprint in the cache key: the game reloads sections into the same memory slot (select
     * screen BODY_ALT pictures, style labels), so a new picture can have the same header, pixel and palette
     * addresses and format as the old one and was never sent again (the previous fighter's picture stayed). */
    u32 key = fmt;
    if (!(dfmt == 0x12 || dfmt == 0x1E || dfmt == 0x11 || dfmt == 0x3F)) {
        u32 lw = 1u << ((fmt >> 20) & 0xFu), lh = 1u << ((fmt >> 24) & 0xFu);
        u32 n = (lw * lh) / 2u, step = n / 61u, hsh = 2166136261u;
        if (step < 4u) step = 4u;
        for (u32 o = 0; o + 4u <= n; o += step) { hsh ^= *(const u32 *)(px + o); hsh *= 16777619u; }
        if (dfmt == 0x0B) {
            const u32 *pp = (const u32 *)(0x80000000u | pdat);
            for (u32 i = 0; i < 256u; i += 7u) { hsh ^= pp[i]; hsh *= 16777619u; }
        }
        key = fmt ^ (hsh & 0xFFFF00FFu);            /* bits 8-15 stay the format byte */
    }
    int vc_box = g_vc_on && g_vc_hl_tex && tex == g_vc_hl_tex && dfmt == 0x0B;
    int cc_box = g_cc_on && g_cc_hl_tex && tex == g_cc_hl_tex && dfmt == 0x0B;
    if (cc_box) vc_box = 1;
    int vc_keyed = vc_box;
    if (vc_box) key ^= cc_box ? 0x005A0000u : 0x00A50000u;                  /* its own cache entry: switching the mode re-sends it */
    if (!sh_dirty(data) && is_tex_cached(tex, data, pdat, key)) return;
    u32 w = 0, h = 0, bytes = 0, mfmt = MKD_TEX_BGRA8;
    if (dfmt == 0x12 || dfmt == 0x1E || dfmt == 0x11 || dfmt == 0x3F) {
        w = (size & 0xFFFu) + 1u;
        h = ((size >> 12) & 0xFFFu) + 1u;
        bytes = w * h * 4u;
        mfmt = MKD_TEX_BGRA8;
    } else if (dfmt == 0x06 || dfmt == 0x07) {
        w = 1u << ((fmt >> 20) & 0xFu);
        h = 1u << ((fmt >> 24) & 0xFu);
        bytes = w * h * 4u;
        mfmt = MKD_TEX_BGRA_SWIZ;
    } else if (dfmt == 0x0C) {
        w = 1u << ((fmt >> 20) & 0xFu);
        h = 1u << ((fmt >> 24) & 0xFu);
        bytes = ((w + 3u) / 4u) * ((h + 3u) / 4u) * 8u;
        mfmt = MKD_TEX_DXT1;
    } else if (dfmt == 0x0E || dfmt == 0x0F) {
        w = 1u << ((fmt >> 20) & 0xFu);
        h = 1u << ((fmt >> 24) & 0xFu);
        bytes = ((w + 3u) / 4u) * ((h + 3u) / 4u) * 16u;
        mfmt = (dfmt == 0x0E) ? MKD_TEX_DXT3 : MKD_TEX_DXT5;
    } else if (dfmt == 0x0B) {
        w = 1u << ((fmt >> 20) & 0xFu);
        h = 1u << ((fmt >> 24) & 0xFu);
        bytes = 1024u + w * h; /* 256*4 BGRA palette + swizzled P8 indices */
        mfmt = MKD_TEX_P8_SWIZ;
    } else {
        static u32 seen_dfmt[16];
        static int n_seen_dfmt = 0;
        int f = 0;
        for (int i = 0; i < n_seen_dfmt; i++) if (seen_dfmt[i] == dfmt) f = 1;
        if (!f && n_seen_dfmt < 16) {
            seen_dfmt[n_seen_dfmt++] = dfmt;
            printf("[recomp] UNSUPPORTED tex dfmt=0x%02x fmt=%08X size=%08X\n", dfmt, fmt, size);
        }
    }
    if (w && h && bytes && w <= 2048 && h <= 2048 &&
        g_bridge->tex_pool_used + bytes <= MKD_TEX_POOL_SIZE) {
        cmd->tex_w = w;
        cmd->tex_h = h;
        cmd->tex_fmt = mfmt;
        cmd->tex_off = g_bridge->tex_pool_used;
        cmd->tex_bytes = bytes;
        if (mfmt == MKD_TEX_P8_SWIZ) {
            memcpy(&g_bridge->tex_pool[g_bridge->tex_pool_used],
                   (const void *)(0x80000000u | pdat), 1024u);
            memcpy(&g_bridge->tex_pool[g_bridge->tex_pool_used + 1024u], px, w * h);
            if (w == 256u && h == 256u && tex != g_vc_hl_tex &&
                vc_texhash(w, h, mfmt, &g_bridge->tex_pool[g_bridge->tex_pool_used], bytes) == 0x96c2c96282c83c4full) {
                g_vc_hl_tex = tex;
                printf("[vscpu] player 2 cursor box is D3D tex %08X\n", tex);
                vc_box = g_vc_on;
            }
            if (w == 256u && h == 256u && tex != g_cc_hl_tex &&
                vc_texhash(w, h, mfmt, &g_bridge->tex_pool[g_bridge->tex_pool_used], bytes) == 0xbbd16f546e77a6a3ull) {
                g_cc_hl_tex = tex;
                printf("[vscpu] player 1 cursor box is D3D tex %08X\n", tex);
                if (g_cc_on) vc_box = cc_box = 1;
            }
            if (vc_box && g_bridge->tex_pool_used + 256u * 256u * 4u <= MKD_TEX_POOL_SIZE) {
                vc_box_fill(&g_bridge->tex_pool[g_bridge->tex_pool_used], cc_box);
                cmd->tex_fmt = mfmt = MKD_TEX_BGRA8;
                cmd->tex_bytes = bytes = 256u * 256u * 4u;
                if (!vc_keyed) key ^= cc_box ? 0x005A0000u : 0x00A50000u;
            }
        } else {
            u8 *dst_px = &g_bridge->tex_pool[g_bridge->tex_pool_used];
            memcpy(dst_px, px, bytes);
            if (dfmt == 0x1E) {
                for (u32 pi = 3; pi < bytes; pi += 4) dst_px[pi] = 0xFFu;
            }
        }
        g_bridge->tex_pool_used += bytes;
        mark_tex_cached(tex, data, pdat, key);
        printf("[recomp] Uploaded D3D tex %08X (%ux%u fmt=0x%02x bytes=%u)\n", tex, w, h, dfmt, bytes);
    }
}

static void record_d3d_tex(MkdDrawCmd *cmd, u32 tex) {
    record_d3d_tex_stage(cmd, tex, 0u);
}

void mkd_host_emit_overlay_quads(u32 rw_tex, const MkdVert2D *verts, u32 vert_count) {
    if (!g_bridge || !verts || !vert_count) return;
    if (g_bridge->cmd_count >= MKD_MAX_CMDS) return;
    if (g_bridge->vert_count + vert_count > MKD_MAX_VERTS) return;

    u32 d3d_tex = 0;
    u32 prev_pal0 = *(u32 *)(0x002f8070u + 0x0f98u);
    if (rw_tex >= 0x00010000u) {
        u32 raster = *(u32 *)rw_tex;
        u32 ext_off = *(u32 *)0x00622BDCu;
        if (raster >= 0x00010000u && ext_off < 0x1000u) {
            d3d_tex = *(u32 *)(raster + ext_off + 0x00u);
            u32 d3d_pal = *(u32 *)(raster + ext_off + 0x04u);
            if (d3d_pal) *(u32 *)(0x002f8070u + 0x0f98u) = d3d_pal;
        }
    }

    MkdDrawCmd *cmd = &g_bridge->cmds[g_bridge->cmd_count++];
    cmd->prim_type  = 8u; /* D3DPT_QUADLIST -> GL_QUADS */
    cmd->first_vert = g_bridge->vert_count;
    cmd->vert_count = vert_count;
    cmd->first_idx  = 0;
    cmd->idx_count  = 0;
    cmd->tex_id     = d3d_tex;
    cmd->tex_off    = 0xFFFFFFFFu;
    cmd->tex_bytes  = 0;
    cmd->tex_w      = 0;
    cmd->tex_h      = 0;
    cmd->tex_fmt    = MKD_TEX_BGRA8;
    cmd->src_blend  = 5u; /* SRC_ALPHA */
    cmd->dst_blend  = 6u; /* ONE_MINUS_SRC_ALPHA */

    memcpy(&g_bridge->verts[g_bridge->vert_count], verts, vert_count * sizeof(MkdVert2D));
    g_bridge->vert_count += vert_count;

    if (d3d_tex) {
        record_d3d_tex(cmd, d3d_tex);
        *(u32 *)(0x002f8070u + 0x0f98u) = prev_pal0;
    }
}

/* Shrink each quad's UV rectangle by (du, dv) on every side so bilinear sampling stays inside the cell.
 * Quads narrower than 2 texels in a direction are left alone in that direction. */
static void inset_quad_uvs(MkdVert2D *v, u32 n, float du, float dv) {
    for (u32 q = 0; q + 4u <= n; q += 4u) {
        float u0 = v[q].u, u1 = v[q].u, v0 = v[q].v, v1 = v[q].v;
        for (u32 k = 1; k < 4u; k++) {
            if (v[q + k].u < u0) u0 = v[q + k].u;
            if (v[q + k].u > u1) u1 = v[q + k].u;
            if (v[q + k].v < v0) v0 = v[q + k].v;
            if (v[q + k].v > v1) v1 = v[q + k].v;
        }
        int iu = (u1 - u0) > 4.0f * du, iv = (v1 - v0) > 4.0f * dv;
        for (u32 k = 0; k < 4u; k++) {
            if (iu) v[q + k].u += (v[q + k].u <= u0 + 1e-6f) ? du : -du;
            if (iv) v[q + k].v += (v[q + k].v <= v0 + 1e-6f) ? dv : -dv;
        }
    }
}

static u32 d3d_prim_to_rw(u32 prim) {
    /* Xbox D3DPT: 5=TRIANGLELIST, 6=TRIANGLESTRIP, 7=TRIANGLEFAN, 8=QUADLIST, 9=QUADSTRIP */
    if (prim == 5) return 3;
    if (prim == 6) return 4;
    if (prim == 7) return 5;
    return prim;
}

static float g_font_vs_const[24];
static void __attribute__((fastcall)) hook_font_vs_const(u32 bytes, const float *src) {
    if (src && bytes >= 32) {
        u32 n = bytes / 4u;
        if (n > 24u) n = 24u;
        for (u32 i = 0; i < n; i++) g_font_vs_const[i] = src[i];
    }
    ((void (__attribute__((fastcall)) *)(u32, const float *))0x002eaeb0u)(bytes, src);
}

static u32 g_rpskin_bone_base = 5u;
static float g_rpskin_world[16] = {
    1.0f, 0.0f, 0.0f, 0.0f,
    0.0f, 1.0f, 0.0f, 0.0f,
    0.0f, 0.0f, 1.0f, 0.0f,
    0.0f, 0.0f, 0.0f, 1.0f
};
static void orig_2176b0(u32 bone_ptr, u32 atomic, u32 skin) ASM_NAME(orig_2176b0);
/* MKDA Raiden's body lightning (classic.inc.c cl_light_*): a mesh around his body, drawn with his own bone matrices.
 * map: its hierarchy node -> his. x: picture each of its strands shows (0 = none). cur: the one being drawn */
static struct { u32 skel, sid, obj, oid, hier, body; u8 map[160]; float x[8], v[8], wait[8], snd; int hide; } g_rs_rl[2];
static int g_rs_rl_cur;
__asm__(
    ".intel_syntax noprefix\n"
    "orig_2176b0:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "and esp, 0xfffffff0\n"
    XJMP("0x002176b6")
    ".att_syntax prefix\n"
);
static void shim_2176b0(u32 bone_ptr, u32 atomic, u32 skin) {
    if (bone_ptr >= 0x00482c90u && bone_ptr < 0x00483290u) {
        g_rpskin_bone_base = (bone_ptr - 0x00482c90u) >> 4;
    }
    /* Capture atomic->frame LTM when rpSKIN bones are in local atomic space */
    float ident[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 1.0f
    };
    memcpy(g_rpskin_world, ident, 64);
    if (atomic >= 0x00010000u) {
        u32 frame = *(u32 *)(atomic + 4u);
        if (frame >= 0x00010000u) {
            const float *ltm = ((const float *(*)(u32))0x001f92d0u)(frame);
            if (ltm) {
                memcpy(g_rpskin_world, ltm, 64);
                g_rpskin_world[3]  = 0.0f;
                g_rpskin_world[7]  = 0.0f;
                g_rpskin_world[11] = 0.0f;
                g_rpskin_world[15] = 1.0f;
            }
        }
    }
    orig_2176b0(bone_ptr, atomic, skin);
}

/* Capture per-fighter and per-severed-limb world LTM for fighter skin & gore cap meshes */
static int g_has_fighter_world = 0;
static float g_fighter_world[16] = {
    1.0f, 0.0f, 0.0f, 0.0f,
    0.0f, 1.0f, 0.0f, 0.0f,
    0.0f, 0.0f, 1.0f, 0.0f,
    0.0f, 0.0f, 0.0f, 1.0f
};
static void set_fighter_world_from_rw_ltm(const float *ltm) {
    if (!ltm || (u32)ltm < 0x00010000u) return;
    memcpy(g_fighter_world, ltm, 64);
    g_fighter_world[3]  = 0.0f;
    g_fighter_world[7]  = 0.0f;
    g_fighter_world[11] = 0.0f;
    g_fighter_world[15] = 1.0f;
    g_has_fighter_world = 1;
}
static void orig_1cd040(u32 a0, u32 a1, u32 a2, u32 atomic, u32 a4, u32 a5) ASM_NAME(orig_1cd040);
static void orig_1cd660(u32 out_inv, const float *limb_ltm, u32 view_m, u32 out_mvp, u32 atomic, u32 proj_m, u32 vp_info) ASM_NAME(orig_1cd660);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_1cd040:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "and esp, 0xfffffff0\n"
    XJMP("0x001cd046")
    "orig_1cd660:\n"
    "push ebp\n"
    "mov ebp, esp\n"
    "and esp, 0xfffffff0\n"
    XJMP("0x001cd666")
    ".att_syntax prefix\n"
);
static void shim_1cd040(u32 a0, u32 a1, u32 a2, u32 atomic, u32 a4, u32 a5) {
    if (atomic >= 0x00010000u) {
        u32 frame = *(u32 *)(atomic + 4u);
        if (frame >= 0x00010000u) {
            const float *ltm = ((const float *(*)(u32))0x001f92d0u)(frame);
            set_fighter_world_from_rw_ltm(ltm);
        }
    }
    orig_1cd040(a0, a1, a2, atomic, a4, a5);
}
static void shim_1cd660(u32 out_inv, const float *limb_ltm, u32 view_m, u32 out_mvp, u32 atomic, u32 proj_m, u32 vp_info) {
    set_fighter_world_from_rw_ltm(limb_ltm);
    orig_1cd660(out_inv, limb_ltm, view_m, out_mvp, atomic, proj_m, vp_info);
}

/* Khameleon (MK: Armageddon): 1 = this mesh is her skin / hair (invisible: only a pale rim shows),
 * 2 = the colour layer under her clothes, which runs through the colours of its gradient texture,
 * 3 = her limbs' clothes: the thigh plates have no such layer, so they are tinted here, 4 = her eyes (same colours). */
static int g_kham;
/* Armageddon material scroll (MK material extension tail word 0 = UV units per frame; our converter drops it):
 * RwXboxSetTexture 0x1FE3E0 (tex, stage) sees the texture by name, so it notes the speed for the next draws
 * that really use that D3D texture. */
static float g_uv_speed;
static u32 g_uv_d3d;
static void orig_1fe3e0(u32 tex, u32 stage) ASM_NAME(orig_1fe3e0);
__asm__(
    ".intel_syntax noprefix\n"
    "orig_1fe3e0:\n"
    "push ecx\n"
    "push ebp\n"
    "push esi\n"
    "mov esi, [esp + 0x10]\n"
    XJMP("0x001fe3e7")
    ".att_syntax prefix\n"
);
/* Cyrax's chest display (Deadly Alliance / Armageddon): the texture cyrax_anim_01 is one picture of an
 * 8-frame loop. When it is bound, bind frame (tick >> 3) & 7 from his own sh_ section instead
 * (DA: CYRAX_LED0..7 / CYRAX_APLED0..7 from tools/mkda/cyrax_leds.py; Armageddon: CYR_CYRAX_ANIM_000..007).
 * g_led_skel = the skeleton of the mesh being drawn (limbcut.inc.c shim_1cf5a0). */
static u32 g_led_skel;
static u32 cyrax_led_frame(u32 tex)
{
    static u32 skel[4], tx[4][2][8];
    const char *q = (const char *)(tex + 0x10u);
    int ap = q[0] == 'a' && q[1] == 'p' && q[2] == '_';
    if (ap) q += 3;
    { const char *x = q, *y = "cyrax_anim_01"; while (*y && *x == *y) { x++; y++; } if (*y || *x) return tex; }
    u32 s = g_led_skel, k = (*(u32 *)0x0061C3F8u >> 3) & 7u, i;
    for (i = 0; i < 4 && skel[i] != s; i++) ;
    if (i == 4) {                                   /* not cached: look the 8 frames up in his pack */
        static u32 next; i = next++ & 3u; skel[i] = s;
        u32 grp = ((u32 (*)(u32))0x001B3050u)(s);
        for (u32 a = 0; a < 2; a++)
            for (u32 f = 0; f < 8; f++) {
                char n[16] = "CYRAX_APLED0", m[20] = "CYR_CYRAX_ANIM_000";
                if (a) n[11] = (char)('0' + f); else { n[6] = 'L'; n[7] = 'E'; n[8] = 'D'; n[9] = (char)('0' + f); n[10] = 0; }
                m[17] = (char)('0' + f);
                u32 t = ((u32 (*)(u32, const char *))0x00023800u)(grp, n);
                tx[i][a][f] = t ? t : ((u32 (*)(u32, const char *))0x00023800u)(grp, m);
            }
        { static int c; if (c++ < 6) printf("[cyrax] LED frames for skeleton %08X: %08X %08X / ap %08X\n", s, tx[i][0][0], tx[i][0][1], tx[i][1][0]); }
    }
    u32 t = tx[i][ap][k] ? tx[i][ap][k] : tx[i][0][k];
    return t ? t : tex;
}
static u32 g_last_tex0;
/* RenderWare MatFX UV transform (RpMatFXMaterialSetUVTransformMatrices 0x1EEA40): arena scripts scroll parts with
 * _bgnd_start_sobj_uv_scroll (native 774 -> 0x1BC480), whose per-frame updater (0x1BCCF0 -> 0x1BCFC0) moves the
 * matrix's pos.x/y by speed * dt and hands it to every material of the part (Slaughterhouse's SH_Blood waterfall).
 * The Xbox applies it in the MatFX vertex shader; we note texture -> matrix here and apply it in draw_indexed_3d. */
#define UVMX_N 256
static struct { u32 mat; const float *m; u32 seen; } g_uvmx[UVMX_N];
u32 g_settex_esi ASM_NAME(g_settex_esi);                 /* ESI of RwXboxSetTexture's caller: the MatFX render loop 0x2114C0 keeps its mesh there */
static const float *g_uv_mx;
static u32 g_uv_mx_d3d;
static u32 shim_matfx_uvxform(u32 mat, u32 base, u32 dual)
{
    u32 *d = ((u32 *(*)(u32, u32))0x001EDE50u)(mat, 5u);
    d[0] = base; d[1] = dual;
    u32 tex = mat ? *(u32 *)mat : 0u, i, fr = g_bridge ? g_bridge->frame_seq : 0u;
    if (mat && base) {
        for (i = 0; i < UVMX_N && g_uvmx[i].mat != mat; i++) ;
        if (i == UVMX_N) {                       /* new: take a free or stale slot */
            for (i = 0; i < UVMX_N && g_uvmx[i].mat && fr - g_uvmx[i].seen < 120u; i++) ;
            if (i == UVMX_N) i = 0;
            if (getenv("MKD_DBG_UVMX")) printf("[uvmx] %s material %08X matrix %08X speeds %g %g / %g %g\n", tex ? (const char *)(tex + 0x10u) : "-", mat, base,
                ((float *)base)[-5], ((float *)base)[-4], ((float *)base)[-3], ((float *)base)[-2]);
        }
        g_uvmx[i].mat = mat; g_uvmx[i].m = (const float *)base; g_uvmx[i].seen = fr;
    }
    return mat;
}
/* Native 633 _bgnd_get_camera_z_pos (only Hell's Foundry's monitor_tray_steam_for_hiding calls it): for one frame
 * while the fight camera moves in, the camera object is outside the arena for a few frames (z -50, then -23.8 ..
 * -22.2). The script samples that, hides the far conveyor belt (sobjs 0x14 / 0x16) as if the camera were on that
 * side, and never shows it again, because it only acts while |z| > 5 and the fight camera stays inside. The arena's
 * end walls are at z +-20.05, so |z| > 20 is never a real view: report 0, which the script ignores. */
static void rs_nat_camera_z(void)
{
    float z = ((float (*)(void))0x0004A4A0u)();
    static int dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_CAMZ") != 0;
    if (dbg) printf("[camz] frame %u script reads z %.2f\n", g_bridge ? g_bridge->frame_seq : 0u, z);
    if (z > 20.0f || z < -20.0f) z = 0.0f;
    *(float *)(*(u32 *)0x005FF630u + 0x2Cu) = z;
}
void shim_rw_settex(u32 tex, u32 stage) ASM_NAME(shim_rw_settex) __attribute__((used));
void rw_settex_stub(void) ASM_NAME(rw_settex_stub);
__asm__(".intel_syntax noprefix\n.text\nrw_settex_stub:\nmov [g_settex_esi], esi\njmp shim_rw_settex\n.att_syntax prefix\n");
static int ar_no_zwrite(const char *name);   /* arena.inc.c */
static void ar_morph_note(const u8 *vbase, u32 stride);   /* arena.inc.c */
static int g_tex0_nozw;
void shim_rw_settex(u32 tex, u32 stage)
{
    if (stage == 0u) g_tex0_nozw = tex ? ar_no_zwrite((const char *)(tex + 0x10u)) : 0;
    if (stage == 0u) {
        u32 fr = g_bridge ? g_bridge->frame_seq : 0u;
        g_uv_mx = 0; g_uv_mx_d3d = 0u;
        u32 mat = (u32)(uintptr_t)__builtin_return_address(0) == 0x00211534u && g_settex_esi ? *(u32 *)(g_settex_esi + 0x10u) : 0u;
        for (u32 i = 0; tex && mat && i < UVMX_N; i++)
            if (g_uvmx[i].mat == mat && fr - g_uvmx[i].seen < 120u) {
                u32 r = *(u32 *)tex;
                g_uv_mx = g_uvmx[i].m; g_uv_mx_d3d = r ? *(u32 *)(r + *(u32 *)0x00622BDCu) : 0u;
            }
        /* Parts drawn outside the MatFX loop (the converted DA arenas' native geometry: Shang Tsung's Palace soul
         * wall) don't tell us their material: take the scroll of a fresh material with this texture, if only one. */
        if (tex && !mat && !g_uv_mx) {
            u32 hit = UVMX_N, n = 0;
            for (u32 i = 0; i < UVMX_N && n < 2u; i++)
                if (g_uvmx[i].mat && fr - g_uvmx[i].seen < 120u && *(u32 *)g_uvmx[i].mat == tex) {
                    if (hit == UVMX_N || g_uvmx[hit].m != g_uvmx[i].m) n++;
                    hit = i;
                }
            if (n == 1u) {
                u32 r = *(u32 *)tex;
                g_uv_mx = g_uvmx[hit].m; g_uv_mx_d3d = r ? *(u32 *)(r + *(u32 *)0x00622BDCu) : 0u;
            }
        }
    }
    if (stage == 0u) g_last_tex0 = tex;
    if (stage == 0u) {
        static const struct { const char *n; float sp; } T[] = {
            { "meat_bloodflow", -0.005f }, { "water_hose", 0.04f }, { "sm_smoke", 0.005f }, { "fu_funnel", 0.02f } };
        g_uv_speed = 0.0f; g_uv_d3d = 0u;
        if (tex && g_led_skel) tex = cyrax_led_frame(tex);
        if (tex) {
            const char *q = (const char *)(tex + 0x10u);
            for (u32 i = 0; i < sizeof T / sizeof T[0]; i++)
                if (({ const char *x = q, *y = T[i].n; while (*y && *x == *y) { x++; y++; } !*y && !*x; })) { u32 r = *(u32 *)tex; g_uv_speed = T[i].sp; g_uv_d3d = r ? *(u32 *)(r + *(u32 *)0x00622BDCu) : 0u; }
        }
    }
    { static int want = -2; if (want == -2) { const char *e = getenv("MKD_DUMP3D"); want = -1; if (e) { want = 0; while (*e >= 0x30 && *e <= 0x39) want = want * 10 + (*e++ - 0x30); } }
      if (want >= 0 && g_bridge && g_bridge->frame_seq == (u32)want && tex)
          printf("[rwtex] stage %u %s raster %08X d3d %08X\n", stage, (const char *)(tex + 0x10u), *(u32 *)tex,
                 *(u32 *)tex ? *(u32 *)(*(u32 *)tex + *(u32 *)0x00622BDCu) : 0u); }
    orig_1fe3e0(tex, stage);
}
int strcmp(const char *, const char *);
static void rs_light_pose(u32 atomic)
{
    u32 h = g_rs_rl[0].hier || g_rs_rl[1].hier ? *(u32 *)(atomic + *(u32 *)0x00482C34u) : 0u;
    for (int p = 0; h && p < 2; p++) {
        if (h != g_rs_rl[p].hier) continue;
        g_rs_rl_cur = p;
        set_fighter_world_from_rw_ltm(((const float *(*)(u32))0x001f92d0u)(*(u32 *)(*(u32 *)(g_rs_rl[p].skel + 0x18u) + 4u)));
        for (u32 i = 0, n = *(u32 *)(h + 4u); i < n && i < 160u; i++)
            memcpy((void *)(*(u32 *)(h + 8u) + 64u * i), (void *)(*(u32 *)(g_rs_rl[p].body + 8u) + 64u * g_rs_rl[p].map[i]), 64);
    }
}
#include "limbcut.inc.c"

/* Evaluate fixed-function D3DRS_TEXTUREFACTOR (0x002f8020) when Stage 0/1 uses D3DTA_TFACTOR (3) */
static void eval_tss_tfactor(int *use_rgb, int *rep_rgb, int *use_alp, int *rep_alp, u32 *tf_out) {
    *use_rgb = 0; *rep_rgb = 0; *use_alp = 0; *rep_alp = 0;
    *tf_out = *(const u32 *)0x002f8020u;
    if (*(const u32 *)0x00480fe4u != 0u) return; /* Custom NV2A pixel shader bound */
    u32 cop0 = *(const u32 *)0x002f7c00u, ca10 = *(const u32 *)0x002f7c08u, ca20 = *(const u32 *)0x002f7c0cu;
    u32 aop0 = *(const u32 *)0x002f7c10u, aa10 = *(const u32 *)0x002f7c18u, aa20 = *(const u32 *)0x002f7c1cu;
    u32 cop1 = *(const u32 *)0x002f7c80u, ca11 = *(const u32 *)0x002f7c88u, ca21 = *(const u32 *)0x002f7c8cu;
    u32 aop1 = *(const u32 *)0x002f7c90u, aa11 = *(const u32 *)0x002f7c98u, aa21 = *(const u32 *)0x002f7c9cu;
    if ((cop0 == 2u && ca10 == 3u) || (cop0 != 1u && cop1 == 2u && ca11 == 3u)) {
        *use_rgb = 1; *rep_rgb = 1;
    } else if ((cop0 >= 4u && (ca10 == 3u || ca20 == 3u)) ||
               (cop0 != 1u && cop1 >= 4u && (ca11 == 3u || ca21 == 3u))) {
        *use_rgb = 1;
    }
    if ((aop0 == 2u && aa10 == 3u) || (aop0 != 1u && aop1 == 2u && aa11 == 3u)) {
        *use_alp = 1; *rep_alp = 1;
    } else if ((aop0 >= 4u && (aa10 == 3u || aa20 == 3u)) ||
               (aop0 != 1u && aop1 >= 4u && (aa11 == 3u || aa21 == 3u))) {
        *use_alp = 1;
    }
}

static u32 apply_tfactor_to_argb(u32 col, int use_rgb, int rep_rgb, int use_alp, int rep_alp, u32 tf, int allow_alpha) {
    u32 a = (col >> 24) & 0xFFu;
    u32 r = (col >> 16) & 0xFFu;
    u32 g = (col >> 8)  & 0xFFu;
    u32 b =  col        & 0xFFu;
    if (use_rgb) {
        u32 tr = (tf >> 16) & 0xFFu, tg = (tf >> 8) & 0xFFu, tb = tf & 0xFFu;
        if (rep_rgb) { r = tr; g = tg; b = tb; }
        else { r = (r * tr + 127u) / 255u; g = (g * tg + 127u) / 255u; b = (b * tb + 127u) / 255u; }
    }
    if (allow_alpha && use_alp) {
        u32 ta = (tf >> 24) & 0xFFu;
        a = rep_alp ? ta : ((a * ta + 127u) / 255u);
    } else if (!allow_alpha) {
        a = 0xFFu;
    }
    return (a << 24) | (r << 16) | (g << 8) | b;
}

static void __attribute__((fastcall)) shim_SetVSConstFast(u32 reg, const u32 *src, u32 dwords) {
    if (src && reg < 192u && dwords > 0u) {
        u32 max_dw = (192u - reg) * 4u;
        if (dwords > max_dw) dwords = max_dw;
        memcpy((u8 *)0x002f6fb0u + reg * 16u, src, dwords * 4u);
    }
}

typedef struct {
    float amb[3];
    float dir[4][3];
    float col[4][3];
    int ndir;
    int has_lights;
} MkdWorldLights;

static void gather_world_lights(MkdWorldLights *wl) {
    memset(wl, 0, sizeof(*wl));
    u32 world = *(u32 *)0x00623b24u;
    if (world < 0x00010000u) return;
    u32 head = world + 0x3cu;
    u32 lnk = *(u32 *)head;
    for (int step = 0; step < 12 && lnk >= 0x00010000u && lnk != head; step++, lnk = *(u32 *)lnk) {
        u32 lt = lnk - 0x34u;
        if (lt < 0x00010000u) break;
        if ((*(u8 *)(lt + 2u) & 1u) == 0u) continue;
        u8 ltype = *(u8 *)(lt + 1u);
        const float *lc = (const float *)(lt + 0x18u);
        if (ltype == 2u) {
            wl->amb[0] += lc[0];
            wl->amb[1] += lc[1];
            wl->amb[2] += lc[2];
            wl->has_lights = 1;
        } else if (ltype == 1u && wl->ndir < 4) {
            u32 lf = *(u32 *)(lt + 4u);
            if (lf >= 0x00010000u) {
                const float *ltm = ((const float *(*)(u32))0x001f92d0u)(lf);
                if (ltm) {
                    int k = wl->ndir++;
                    wl->dir[k][0] = ltm[8];
                    wl->dir[k][1] = ltm[9];
                    wl->dir[k][2] = ltm[10];
                    wl->col[k][0] = lc[0];
                    wl->col[k][1] = lc[1];
                    wl->col[k][2] = lc[2];
                    wl->has_lights = 1;
                }
            }
        }
    }
}

static u32 pack_rgb_clamped(u32 a, float r, float g, float b) {
    if (r < 0.0f) r = 0.0f; else if (r > 1.0f) r = 1.0f;
    if (g < 0.0f) g = 0.0f; else if (g > 1.0f) g = 1.0f;
    if (b < 0.0f) b = 0.0f; else if (b > 1.0f) b = 1.0f;
    u32 ri = (u32)(r * 255.0f + 0.5f); if (ri > 255u) ri = 255u;
    u32 gi = (u32)(g * 255.0f + 0.5f); if (gi > 255u) gi = 255u;
    u32 bi = (u32)(b * 255.0f + 0.5f); if (bi > 255u) bi = 255u;
    return (a << 24) | (ri << 16) | (gi << 8) | bi;
}

static void eval_fighter_lights(float snx, float sny, float snz, float *or_r, float *or_g, float *or_b) {
    u32 amb_lt  = *(u32 *)0x00474b70u;
    u32 dir0_lt = *(u32 *)0x00474b60u;
    u32 dir1_lt = *(u32 *)0x00474b64u;
    u32 pt0_lt  = *(u32 *)0x00474b68u;
    u32 pt1_lt  = *(u32 *)0x00474b6cu;
    if (amb_lt >= 0x00010000u || dir0_lt >= 0x00010000u || dir1_lt >= 0x00010000u) {
        const float *c5  = (const float *)0x002f6fb0u + 5 * 4;
        const float *c7  = (const float *)0x002f6fb0u + 7 * 4;
        const float *c10 = (const float *)0x002f6fb0u + 10 * 4;
        const float *c12 = (const float *)0x002f6fb0u + 12 * 4;
        float lr = 0.0f, lg = 0.0f, lb = 0.0f;
        if (amb_lt >= 0x00010000u) {
            const float *ac = (const float *)(amb_lt + 0x18u);
            lr += ac[0]; lg += ac[1]; lb += ac[2];
        }
        if (dir0_lt >= 0x00010000u) {
            const float *dc0 = (const float *)(dir0_lt + 0x18u);
            float d0 = -(snx * c5[0] + sny * c5[1] + snz * c5[2]);
            if (d0 > 0.0f) { lr += dc0[0] * d0; lg += dc0[1] * d0; lb += dc0[2] * d0; }
        }
        if (dir1_lt >= 0x00010000u) {
            const float *dc1 = (const float *)(dir1_lt + 0x18u);
            float d1 = -(snx * c7[0] + sny * c7[1] + snz * c7[2]);
            if (d1 > 0.0f) { lr += dc1[0] * d1; lg += dc1[1] * d1; lb += dc1[2] * d1; }
        }
        if (pt0_lt >= 0x00010000u) {
            const float *pc0 = (const float *)(pt0_lt + 0x18u);
            float p0 = snx * c10[0] + sny * c10[1] + snz * c10[2];
            if (p0 > 0.0f) { lr += pc0[0] * p0 * 0.5f; lg += pc0[1] * p0 * 0.5f; lb += pc0[2] * p0 * 0.5f; }
        }
        if (pt1_lt >= 0x00010000u) {
            const float *pc1 = (const float *)(pt1_lt + 0x18u);
            float p1 = snx * c12[0] + sny * c12[1] + snz * c12[2];
            if (p1 > 0.0f) { lr += pc1[0] * p1 * 0.5f; lg += pc1[1] * p1 * 0.5f; lb += pc1[2] * p1 * 0.5f; }
        }
        *or_r = lr; *or_g = lg; *or_b = lb;
        return;
    }
    float ax = snx >= 0.0f ? snx : -snx;
    float az = snz >= 0.0f ? snz : -snz;
    float ndotl = ax * 0.45f + (sny > 0.0f ? sny * 0.55f : 0.0f) + az * 0.55f;
    if (ndotl > 1.0f) ndotl = 1.0f;
    float lit = 0.52f + 0.48f * ndotl;
    *or_r = lit; *or_g = lit; *or_b = lit;
}

static int ar_vertex_alpha(void);
static int g_unlit_fade;
static void decode_3d_vertex(const u8 *vp, u32 stride, const u8 *vp1, u32 stride1, u32 vs, int allow_alpha, const MkdWorldLights *wl, const float *world_mat, MkdVert3D *out) {
    const float *fp = (const float *)vp;
    const u32 *dp = (const u32 *)vp;
    const int16_t *sp = (const int16_t *)vp;
    out->x = fp[0];
    out->y = fp[1];
    out->z = fp[2];
    out->u = 0.0f;
    out->v = 0.0f;
    out->color = 0xFFFFFFFFu;
    if (stride == 22) {
        /* 0x00455fd4 / VSH 0x00455e60: FLOAT3 pos (0) + SHORT1 bone (12) + NORMPACKED3 nrm (14) + PBYTE4 col (18) */
        int b = sp[6];
        u32 p = *(const u32 *)(vp + 14u);
        float nx = (float)((int32_t)(p << 21) >> 21) / 1023.0f;
        float ny = (float)((int32_t)(p << 10) >> 21) / 1023.0f;
        float nz = (float)((int32_t)p >> 22) / 511.0f;
        if (b >= 0 && b <= 170) {
            const float *bm = (const float *)0x002f6fb0u + (21 + b) * 4;
            float x = out->x, y = out->y, z = out->z;
            out->x = x * bm[0] + y * bm[1] + z * bm[2]  + bm[3];
            out->y = x * bm[4] + y * bm[5] + z * bm[6]  + bm[7];
            out->z = x * bm[8] + y * bm[9] + z * bm[10] + bm[11];
            float snx = nx * bm[0] + ny * bm[1] + nz * bm[2];
            float sny = nx * bm[4] + ny * bm[5] + nz * bm[6];
            float snz = nx * bm[8] + ny * bm[9] + nz * bm[10];
            nx = snx; ny = sny; nz = snz;
        }
        float nlen = __builtin_sqrtf(nx * nx + ny * ny + nz * nz);
        if (nlen > 0.0001f) { nx /= nlen; ny /= nlen; nz /= nlen; }
        float lr = 1.0f, lg = 1.0f, lb = 1.0f;
        eval_fighter_lights(nx, ny, nz, &lr, &lg, &lb);
        float vr = (float)vp[18] / 255.0f;
        float vg = (float)vp[19] / 255.0f;
        float vb = (float)vp[20] / 255.0f;
        u32 va = allow_alpha ? (u32)vp[21] : 0xFFu;
        out->color = pack_rgb_clamped(va, lr * vr, lg * vg, lb * vb);
    } else if (stride == 68) {
        /* 0x004573c8: FLOAT3 pos (0) + D3DCOLOR (12) + FLOAT2 uv0 (16) + FLOAT2 uv1 (24) + TBN (32..68, normal @ 56) */
        out->u = fp[4];
        out->v = fp[5];
        u32 c = dp[3];
        /* 85% opaque only for the pixel-shader reflective floors (TSS stage 1 COLOROP = DISABLE: Beetle Lair,
         * Slaughterhouse), which sit over a mirrored room. Fixed-function floors (Netherbelly's deck, stage 1
         * COLOROP 7) keep their vertex alpha: at 85% the real lower deck and the sea showed through (user report
         * Jan 1 2027). MKD_FLOOR_ALPHA_OLD=1 = old rule. */
        u32 ca = 0xFFu;
        if (allow_alpha) {
            static int old = -1; if (old < 0) old = getenv("MKD_FLOOR_ALPHA_OLD") != 0;
            ca = (old || *(const u32 *)0x002f7c80u == 1u) ? 0xD8u : (c >> 24);
            { static u32 st = 0xFFFFFFFFu; if (ca != 0xD8u && st != *(u32 *)0x00620F38u) { st = *(u32 *)0x00620F38u;
                printf("[floor] stage %u: fixed-function floor (stage 1 op %u), vertex alpha %02X\n", st, *(const u32 *)0x002f7c80u, ca); } }
        }
        float vr = (float)((c >> 16) & 0xFFu) / 255.0f;
        float vg = (float)((c >> 8)  & 0xFFu) / 255.0f;
        float vb = (float)( c        & 0xFFu) / 255.0f;
        float nx = fp[14], ny = fp[15], nz = fp[16];
        if (world_mat) {
            float wnx = nx * world_mat[0] + ny * world_mat[4] + nz * world_mat[8];
            float wny = nx * world_mat[1] + ny * world_mat[5] + nz * world_mat[9];
            float wnz = nx * world_mat[2] + ny * world_mat[6] + nz * world_mat[10];
            nx = wnx; ny = wny; nz = wnz;
        }
        float nlen = __builtin_sqrtf(nx * nx + ny * ny + nz * nz);
        if (nlen > 0.0001f) { nx /= nlen; ny /= nlen; nz /= nlen; }
        if (wl && wl->has_lights) {
            float lr = vr + wl->amb[0];
            float lg = vg + wl->amb[1];
            float lb = vb + wl->amb[2];
            for (int k = 0; k < wl->ndir; k++) {
                float d = -(nx * wl->dir[k][0] + ny * wl->dir[k][1] + nz * wl->dir[k][2]);
                if (d > 0.0f) {
                    lr += wl->col[k][0] * d;
                    lg += wl->col[k][1] * d;
                    lb += wl->col[k][2] * d;
                }
            }
            out->color = pack_rgb_clamped(ca, lr, lg, lb);
        } else {
            out->color = pack_rgb_clamped(ca, vr, vg, vb);
        }
    } else if (stride == 86 || stride == 78 || stride == 74) {
        float w[3], nrm[3] = { 0.0f, 1.0f, 0.0f };
        int16_t b[3];
        memcpy(w, vp + 12, 12);
        memcpy(b, vp + 24, 6);
        if (stride >= 78) memcpy(nrm, vp + 30, 12);
        else if (stride == 74) memcpy(nrm, vp + 62, 12);
        float wsum = w[0] + w[1] + w[2];
        float snx = nrm[0], sny = nrm[1], snz = nrm[2];
        if (wsum > 0.5f && wsum < 1.5f && w[0] >= -0.01f && w[1] >= -0.01f && w[2] >= -0.01f) {
            float x = out->x, y = out->y, z = out->z;
            float sx = 0.0f, sy = 0.0f, sz = 0.0f;
            float nx = 0.0f, ny = 0.0f, nz = 0.0f;
            int skinned = 0;
            if (g_lc.on && stride == 86) {               /* cut body: only the bones of this vertex's own piece */
                int g = lc_vert_group(vp);
                float ws = 0.0f;
                for (int bi = 0; bi < 3; bi++) {
                    if (b[bi] < 0 || b[bi] / 3 >= g_lc.n || g_lc.grp[b[bi] / 3] != g) w[bi] = 0.0f;
                    ws += w[bi];
                }
                if (ws > 0.0001f) for (int bi = 0; bi < 3; bi++) w[bi] /= ws;
            }
            for (int bi = 0; bi < 3; bi++) {
                if (w[bi] > 0.0001f && b[bi] >= 0 && b[bi] <= 170) {
                    const float *bm = (const float *)0x002f6fb0u + (21 + b[bi]) * 4;
                    sx += w[bi] * (x * bm[0] + y * bm[1] + z * bm[2]  + bm[3]);
                    sy += w[bi] * (x * bm[4] + y * bm[5] + z * bm[6]  + bm[7]);
                    sz += w[bi] * (x * bm[8] + y * bm[9] + z * bm[10] + bm[11]);
                    nx += w[bi] * (nrm[0] * bm[0] + nrm[1] * bm[1] + nrm[2] * bm[2]);
                    ny += w[bi] * (nrm[0] * bm[4] + nrm[1] * bm[5] + nrm[2] * bm[6]);
                    nz += w[bi] * (nrm[0] * bm[8] + nrm[1] * bm[9] + nrm[2] * bm[10]);
                    skinned = 1;
                }
            }
            if (skinned) {
                out->x = sx; out->y = sy; out->z = sz;
                snx = nx; sny = ny; snz = nz;
            }
        }
        float nlen = __builtin_sqrtf(snx * snx + sny * sny + snz * snz);
        if (nlen > 0.0001f) { snx /= nlen; sny /= nlen; snz /= nlen; }
        float lr = 1.0f, lg = 1.0f, lb = 1.0f;
        eval_fighter_lights(snx, sny, snz, &lr, &lg, &lb);
        out->color = pack_rgb_clamped(0xFFu, lr, lg, lb);
        if (stride == 86) {
            memcpy(&out->u, vp + 42, 4);
            memcpy(&out->v, vp + 46, 4);
        } else if (stride == 74) {
            memcpy(&out->u, vp + 30, 4);
            memcpy(&out->v, vp + 34, 4);
        }
    } else {
        int uv_set = 0, col_set = 0, has_nrm = 0;
        float nx = 0.0f, ny = 1.0f, nz = 0.0f;
        if (vs >= 0x00010000u) {
            for (u32 slot = 1u; slot < 16u; slot++) {
                u32 stm  = *(const u32 *)(vs + slot * 16u + 0x14u);
                u32 off  = *(const u32 *)(vs + slot * 16u + 0x18u);
                u32 type = *(const u32 *)(vs + slot * 16u + 0x1cu);
                if (stm != 0u) continue;
                if (!uv_set && type == 0x22u && off + 8u <= stride) {
                    memcpy(&out->u, vp + off, 4);
                    memcpy(&out->v, vp + off + 4u, 4);
                    uv_set = 1;
                } else if (!col_set && type == 0x40u && off + 4u <= stride) {
                    u32 c = *(const u32 *)(vp + off);
                    out->color = allow_alpha ? c : (0xFF000000u | (c & 0x00FFFFFFu));
                    col_set = 1;
                } else if (!col_set && type == 0x44u && off + 4u <= stride) {
                    /* D3DVSDT_PBYTE4 (NV2A UB_OGL): 4 normalized RGBA bytes [R, G, B, A] */
                    u32 r = vp[off + 0u];
                    u32 g = vp[off + 1u];
                    u32 b = vp[off + 2u];
                    u32 a = allow_alpha ? (u32)vp[off + 3u] : 0xFFu;
                    out->color = (a << 24) | (r << 16) | (g << 8) | b;
                    col_set = 1;
                } else if (!has_nrm && type == 0x16u && off + 4u <= stride) {
                    u32 p = *(const u32 *)(vp + off);
                    nx = (float)((int32_t)(p << 21) >> 21) / 1023.0f;
                    ny = (float)((int32_t)(p << 10) >> 21) / 1023.0f;
                    nz = (float)((int32_t)p >> 22) / 511.0f;
                    has_nrm = 1;
                } else if (!has_nrm && type == 0x32u && off + 12u <= stride) {
                    memcpy(&nx, vp + off, 4);
                    memcpy(&ny, vp + off + 4u, 4);
                    memcpy(&nz, vp + off + 8u, 4);
                    has_nrm = 1;
                }
            }
        }
        if (!uv_set) {
            if (stride == 20) {
                out->u = fp[3]; out->v = fp[4];
            } else if (stride == 24) {
                out->u = fp[4]; out->v = fp[5];
            } else if (stride >= 28) {
                out->u = fp[5]; out->v = fp[6];
                if (!col_set && (dp[4] >> 24) == 0xFFu) {
                    out->color = dp[4];
                    col_set = 1;
                }
            }
        }
        u32 bound_vs = *(const u32 *)0x00480fe0u;
        if (uv_set && bound_vs != 0u && bound_vs == *(const u32 *)0x00455e14u) {
            /* VSH 0x004544f8 UV matrix + scroll offset in c[17], c[18] */
            const float *c17 = (const float *)0x002f6fb0u + (96 + 17) * 4;
            const float *c18 = (const float *)0x002f6fb0u + (96 + 18) * 4;
            float u0 = out->u, v0 = out->v;
            out->u = c17[0] * u0 + c17[2] * v0 + c18[0];
            out->v = c17[1] * u0 + c17[3] * v0 + c18[1];
        }
        /* RenderWare rpSKIN two-stream skinning (Stream 1 holds nw uint8 weights + nw int16 bone offsets) */
        int is_rpskin = 0;
        if (vp1 && (stride1 == 3u || stride1 == 6u || stride1 == 9u || stride1 == 12u)) {
            is_rpskin = 1;
            u32 nw = stride1 / 3u;
            const int16_t *b_idx = (const int16_t *)(vp1 + nw);
            float x = out->x, y = out->y, z = out->z;
            float sx = 0.0f, sy = 0.0f, sz = 0.0f;
            float snx = 0.0f, sny = 0.0f, snz = 0.0f;
            int skinned = 0;
            for (u32 bi = 0; bi < nw; bi++) {
                float w = (float)vp1[bi] / 255.0f;
                int b = b_idx[bi];
                if (w > 0.0001f && b >= 0 && (u32)b + g_rpskin_bone_base + 2u < 192u) {
                    const float *bm = (const float *)0x002f6fb0u + (g_rpskin_bone_base + (u32)b) * 4u;
                    sx += w * (x * bm[0] + y * bm[1] + z * bm[2]  + bm[3]);
                    sy += w * (x * bm[4] + y * bm[5] + z * bm[6]  + bm[7]);
                    sz += w * (x * bm[8] + y * bm[9] + z * bm[10] + bm[11]);
                    if (has_nrm) {
                        snx += w * (nx * bm[0] + ny * bm[1] + nz * bm[2]);
                        sny += w * (nx * bm[4] + ny * bm[5] + nz * bm[6]);
                        snz += w * (nx * bm[8] + ny * bm[9] + nz * bm[10]);
                    }
                    skinned = 1;
                }
            }
            if (skinned) {
                out->x = sx; out->y = sy; out->z = sz;
                if (has_nrm) { nx = snx; ny = sny; nz = snz; }
            }
        }
        int is_custom_world_vs = (bound_vs != 0u &&
                                  (bound_vs == *(const u32 *)0x00455e10u ||
                                   bound_vs == *(const u32 *)0x00455e14u));
        u32 dev_m = *(const u32 *)0x002f8068u;
        const float *mat_diff = (dev_m >= 0x00010000u) ? (const float *)(dev_m + 0x0f00u) : 0;
        /* Live D3DRS_DIFFUSEMATERIALSOURCE (render state 111 @ 0x002f7f8c): 0 = D3DMCS_MATERIAL, 1 = D3DMCS_COLOR1.
         * Drives both diffuse RGB and alpha (Sky Temple clouds/terrain = MATERIAL; Beetle Lair light beams and
         * alpha-0 parked props = COLOR1). RW's 0x00623098/0x0062309c caches do not track the real device state. */
        u32 dif_src = *(const u32 *)0x002f7f8cu;
        u32 alp_src = (stride == 28u || stride == 36u) && ar_vertex_alpha() ? 1u : dif_src;   /* arena.inc.c */
        /* D3DRS_LIGHTING (102 @ 0x2F7F68) off: fixed function passes the vertex colour through and never looks at
         * the material, so the vertex alpha counts (Sky Temple's sky dome fades out at its open top). Only for
         * meshes with MIXED vertex alphas (g_unlit_fade, set per draw): many unlit meshes carry alpha 0 everywhere
         * and the game still shows them (Red Dragon's walls and statue vanished with the plain rule). */
        if (col_set && g_unlit_fade && *(const u32 *)0x002f7f68u == 0u) alp_src = 1u;
        u32 resolved_ca = 0xFFu;
        if (allow_alpha) {
            if (!is_rpskin && !is_custom_world_vs && alp_src == 0u && mat_diff) {
                float ma = mat_diff[3];
                if (ma < 0.0f) ma = 0.0f;
                if (ma > 1.0f) ma = 1.0f;
                resolved_ca = (u32)(ma * 255.0f + 0.5f);
            } else {
                resolved_ca = col_set ? ((out->color >> 24) & 0xFFu) : 0xFFu;
            }
        }
        if (has_nrm) {
            float nlen = __builtin_sqrtf(nx * nx + ny * ny + nz * nz);
            if (nlen > 0.0001f) { nx /= nlen; ny /= nlen; nz /= nlen; }
            u32 ca = resolved_ca;
            float vr = col_set ? ((float)((out->color >> 16) & 0xFFu) / 255.0f) : 0.0f;
            float vg = col_set ? ((float)((out->color >> 8)  & 0xFFu) / 255.0f) : 0.0f;
            float vb = col_set ? ((float)( out->color        & 0xFFu) / 255.0f) : 0.0f;
            float mr = (!col_set && dif_src == 0u && mat_diff) ? mat_diff[0] : 1.0f;
            float mg = (!col_set && dif_src == 0u && mat_diff) ? mat_diff[1] : 1.0f;
            float mb = (!col_set && dif_src == 0u && mat_diff) ? mat_diff[2] : 1.0f;
            if (is_rpskin) {
                /* 0x00219864 / 0x00217200: slot 5 = scene ambient, slots 6..bone_base-1 = (dir, color) pairs */
                const float *amb = (const float *)0x002f6fb0u + 5 * 4;
                float lr = vr + amb[0], lg = vg + amb[1], lb = vb + amb[2];
                for (u32 ls = 6u; ls + 1u < g_rpskin_bone_base && ls < 14u; ls += 2u) {
                    const float *ldir = (const float *)0x002f6fb0u + ls * 4u;
                    const float *lcol = (const float *)0x002f6fb0u + (ls + 1u) * 4u;
                    float d = -(nx * ldir[0] + ny * ldir[1] + nz * ldir[2]);
                    if (d > 0.0f) {
                        lr += lcol[0] * d;
                        lg += lcol[1] * d;
                        lb += lcol[2] * d;
                    }
                }
                if (g_rpskin_bone_base <= 5u && lr + lg + lb < 0.02f) {
                    lr = lg = lb = 0.75f;
                }
                out->color = pack_rgb_clamped(ca, lr, lg, lb);
            } else if (is_custom_world_vs) {
                /* Exact NV2A VSH 0x00454430 / 0x004544f8 world & mountain lighting */
                const float *c5  = (const float *)0x002f6fb0u + (96 + 5) * 4;
                const float *c6  = (const float *)0x002f6fb0u + (96 + 6) * 4;
                const float *c7  = (const float *)0x002f6fb0u + (96 + 7) * 4;
                const float *c8  = (const float *)0x002f6fb0u + (96 + 8) * 4;
                const float *c9  = (const float *)0x002f6fb0u + (96 + 9) * 4;
                const float *c12 = (const float *)0x002f6fb0u + (96 + 12) * 4;
                const float *c13 = (const float *)0x002f6fb0u + (96 + 13) * 4;
                float d0 = -(nx * c5[0] + ny * c5[1] + nz * c5[2]);
                if (d0 < 0.0f) d0 = 0.0f;
                float d1 = -(nx * c7[0] + ny * c7[1] + nz * c7[2]);
                if (d1 < 0.0f) d1 = 0.0f;
                float lr = vr + c13[0] * c9[0] + c12[0] * (c6[0] * d0 + c8[0] * d1);
                float lg = vg + c13[1] * c9[1] + c12[1] * (c6[1] * d0 + c8[1] * d1);
                float lb = vb + c13[2] * c9[2] + c12[2] * (c6[2] * d0 + c8[2] * d1);
                out->color = pack_rgb_clamped(ca, lr, lg, lb);
            } else if (wl && wl->has_lights) {
                float wnx = nx, wny = ny, wnz = nz;
                if (world_mat) {
                    wnx = nx * world_mat[0] + ny * world_mat[4] + nz * world_mat[8];
                    wny = nx * world_mat[1] + ny * world_mat[5] + nz * world_mat[9];
                    wnz = nx * world_mat[2] + ny * world_mat[6] + nz * world_mat[10];
                    float wl_len = __builtin_sqrtf(wnx * wnx + wny * wny + wnz * wnz);
                    if (wl_len > 0.0001f) { wnx /= wl_len; wny /= wl_len; wnz /= wl_len; }
                }
                float lr = vr + wl->amb[0] * mr;
                float lg = vg + wl->amb[1] * mg;
                float lb = vb + wl->amb[2] * mb;
                for (int k = 0; k < wl->ndir; k++) {
                    float d = -(wnx * wl->dir[k][0] + wny * wl->dir[k][1] + wnz * wl->dir[k][2]);
                    if (d > 0.0f) {
                        lr += wl->col[k][0] * mr * d;
                        lg += wl->col[k][1] * mg * d;
                        lb += wl->col[k][2] * mb * d;
                    }
                }
                out->color = pack_rgb_clamped(ca, lr, lg, lb);
            } else if (!col_set) {
                float ax = nx >= 0.0f ? nx : -nx;
                float az = nz >= 0.0f ? nz : -nz;
                float ndotl = ax * 0.45f + (ny > 0.0f ? ny * 0.55f : 0.0f) + az * 0.55f;
                if (ndotl > 1.0f) ndotl = 1.0f;
                float lit = 0.58f + 0.42f * ndotl;
                out->color = pack_rgb_clamped(ca, lit * mr, lit * mg, lit * mb);
            } else {
                out->color = (ca << 24) | (out->color & 0x00FFFFFFu);
            }
        } else {
            if (!col_set && !is_rpskin && !is_custom_world_vs && dif_src == 0u && mat_diff) {
                out->color = pack_rgb_clamped(resolved_ca, mat_diff[0], mat_diff[1], mat_diff[2]);
            } else {
                out->color = (resolved_ca << 24) | (out->color & 0x00FFFFFFu);
            }
        }
    }
}

static int is_offscreen_rt(void) {
    u32 rt  = *(u32 *)(0x002f8070u + 0x1a04u);
    u32 bb0 = *(u32 *)(0x002f8070u + 0x1a14u);
    u32 bb1 = *(u32 *)(0x002f8070u + 0x1a18u);
    u32 bb2 = *(u32 *)(0x002f8070u + 0x1a1cu);
    return (rt && rt != bb0 && rt != bb1 && rt != bb2);
}
/* test aid MKD_DBG_RT=<frame>: what the game draws into off-screen render targets during frames <frame>..+1 */
static void rt_note(const char *kind, u32 stride, u32 n)
{
    static int want = -2;
    if (want == -2) { const char *e = getenv("MKD_DBG_RT"); int v = 0; while (e && *e >= '0' && *e <= '9') v = v * 10 + (*e++ - '0'); want = e ? v : -1; }
    if (want < 0 || !g_bridge || g_bridge->frame_seq < (u32)want || g_bridge->frame_seq > (u32)want + 1u) return;
    u32 rt = *(u32 *)(0x002f8070u + 0x1a04u), t0 = *(u32 *)(0x002f8070u + 0x0f88u), t1 = *(u32 *)(0x002f8070u + 0x0f8cu);
    printf("[rt] f%u %s rt=%08X(data %08X fmt %08X size %08X) zs=%08X str=%u n=%u vs=%08X t0=%08X(data %08X fmt %08X) t1=%08X AB=%u src=%u dst=%u ZW=%u ZF=%u c0op=%u a0op=%u TF=%08X\n",
           g_bridge->frame_seq, kind, rt, rt ? *(u32 *)(rt + 4) : 0, rt ? *(u32 *)(rt + 12) : 0, rt ? *(u32 *)(rt + 16) : 0,
           *(u32 *)(0x002f8070u + 0x1a08u), stride, n, *(u32 *)0x00480fe0u, t0, t0 ? *(u32 *)(t0 + 4) : 0, t0 ? *(u32 *)(t0 + 12) : 0, t1,
           *(u32 *)0x002f7ebcu, *(u32 *)0x002f7ec8u, *(u32 *)0x002f7eccu, *(u32 *)0x002f7ed0u, *(u32 *)0x002f7eb4u,
           *(u32 *)0x002f7c00u, *(u32 *)0x002f7c10u, *(u32 *)0x002f8020u);
    printf("[rt]   args c %X %X a %X %X  diffsrc %u light %u", *(u32 *)0x002f7c08u, *(u32 *)0x002f7c0cu, *(u32 *)0x002f7c18u, *(u32 *)0x002f7c1cu,
           *(u32 *)0x002F7F8Cu, *(u32 *)0x002f7f68u);
    { static int dumped; if (stride == 22u && dumped < 2) { dumped++; const float *k = (const float *)0x002f6fb0u;
        printf("[rt]   consts:"); for (int i = 0; i < 192; i++) if (k[4*i] || k[4*i+1] || k[4*i+2] || k[4*i+3]) printf(" c%d=%.4f,%.4f,%.4f,%.4f", i - 96, k[4*i], k[4*i+1], k[4*i+2], k[4*i+3]);
        u32 dv = *(u32 *)0x002f8068u; const float *m = (const float *)(dv + 0xc60u);
        printf("\n[rt]   dev view %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f\n[rt]   dev proj %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f\n",
               m[0],m[1],m[2],m[3],m[4],m[5],m[6],m[7],m[8],m[9],m[10],m[11],m[12],m[13],m[14],m[15],
               m[16],m[17],m[18],m[19],m[20],m[21],m[22],m[23],m[24],m[25],m[26],m[27],m[28],m[29],m[30],m[31]); } }
    const float *c = (const float *)0x002f6fb0u + 96 * 4;
    printf(" c96 %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f | %.3f %.3f %.3f %.3f\n",
           c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7], c[8], c[9], c[10], c[11], c[12], c[13], c[14], c[15]);
}


/* Copy live D3D table-fog state into a 3D command. FOGENABLE (92 @ 0x2F7F40), FOGTABLEMODE (93 @ 0x2F7F44),
 * FOGSTART/END/DENSITY (94..96 @ 0x2F7F48..50), FOGCOLOR (138 @ 0x2F7FF8). Vertex-shader fog (table mode 0)
 * is not emulated. Fatalities turn on LINEAR 0..10 black fog so only the floor around the fighters stays lit. */
/* Called right after every MkdDrawCmd3D is allocated: fog state + draw order relative to the 2D list. */
static void set_cmd_fog(MkdDrawCmd3D *cmd) {
    cmd->order2d = g_bridge ? g_bridge->cmd_count : 0u;
    u32 mode = *(const u32 *)0x002f7f44u;
    cmd->fog_mode = (*(const u32 *)0x002f7f40u && mode >= 1u && mode <= 3u) ? mode : 0u;
    cmd->fog_color = *(const u32 *)0x002f7ff8u;
    memcpy(&cmd->fog_start,   (const void *)0x002f7f48u, 4);
    memcpy(&cmd->fog_end,     (const void *)0x002f7f4cu, 4);
    memcpy(&cmd->fog_density, (const void *)0x002f7f50u, 4);
}

static u32 gl_blend_to_rw(u32 gl_b) {
    if (gl_b == 0) return 1;
    if (gl_b == 1) return 2;
    if (gl_b >= 0x300u && gl_b <= 0x307u) return (gl_b - 0x300u) + 3u;
    return 2;
}

/* ---- Env-gated 3D draw debugging (MKD_DUMP3D=<frame> logs draws, MKD_HIDE3D=a,b,c drops draw indices) ---- */
static u32 g_dbg3d_seq;          /* per-frame 3D draw attempt counter (reset in shim_D3DSwap) */
static u32 dbg_parse_u32(const char **pp) {
    const char *p = *pp; u32 v = 0;
    while (*p >= '0' && *p <= '9') v = v * 10u + (u32)(*p++ - '0');
    *pp = p; return v;
}
static int dbg3d_hidden(u32 idx) {
    static const char *hide = (const char *)1;
    if (hide == (const char *)1) hide = getenv("MKD_HIDE3D");
    if (!hide) return 0;
    (void)idx;
    u32 seq = g_dbg3d_seq;
    for (const char *p = hide; *p;) {
        const char *st = p;
        u32 v = dbg_parse_u32(&p);
        if (p == st) break;
        if (v == seq) return 1;
        if (*p == ',') p++;
    }
    return 0;
}
static int dbg3d_on(const char *want) {
    if (!g_bridge) return 0;
    if (g_dbg3d_force && g_bridge->frame_seq == g_dbg3d_force) return 1;
    if (!want) return 0;
    const char *w = want;
    return g_bridge->frame_seq == dbg_parse_u32(&w);
}
static int atoi_simple(const char *e) { int v = 0; while (*e >= '0' && *e <= '9') v = v * 10 + (*e++ - '0'); return v; }
static void dbg3d_log(const char *kind, u32 stride, u32 stride1, u32 vdat1, u32 tex, u32 tex1, u32 tstage, u32 vcnt, u32 icnt) {
    static const char *want = (const char *)1;
    if (want == (const char *)1) want = getenv("MKD_DUMP3D");
    u32 seq = g_dbg3d_seq++;
    { static const char *vc = (const char *)1; if (vc == (const char *)1) vc = getenv("MKD_DBG_VSC");
      if (vc && g_last_tex0 && g_bridge && g_bridge->frame_seq >= (u32)atoi_simple(vc) && g_bridge->frame_seq < (u32)atoi_simple(vc) + 4u) {
          const char *n = (const char *)(g_last_tex0 + 0x10u), *m = "SH_Blood"; while (*m && *n == *m) { n++; m++; }
          if (!*m && !*n) {
              const float *c = (const float *)0x002f6fb0u;
              printf("[vsc] frame %u vs %08X", g_bridge->frame_seq, *(u32 *)0x00480fe0u);
              for (int i = 0; i < 192; i++) if (c[4*i] || c[4*i+1] || c[4*i+2] || c[4*i+3]) printf(" c%d=%.4f,%.4f,%.4f,%.4f", i - 96, c[4*i], c[4*i+1], c[4*i+2], c[4*i+3]);
              { u32 vb = *(u32 *)0x002fa570u, vd = vb >= 0x10000u ? *(u32 *)(vb + 4) : 0u; const float *f = vd ? (const float *)(0x80000000u | vd) : 0;
                printf(" tex %08X vd %08X uv0 %.4f %.4f uv1 %.4f %.4f tss0", *(u32 *)(0x002f8070u + 0x0f88u), vd, f ? f[5] : 0.f, f ? f[6] : 0.f, f ? f[12] : 0.f, f ? f[13] : 0.f);
                for (int t = 0; t < 32; t++) printf(" %X", *(u32 *)(0x002f7c00u + 4u * t));
                for (int k = 0; f && k < 75; k += 5) printf(" [y %.2f v %.3f]", f[7*k+1], f[7*k+6]); }
              printf("\n");
          } } }
    if (!dbg3d_on(want)) return;
    u32 f0 = tex ? (*(u32 *)(tex + 12) >> 8) & 0xFFu : 0, f1 = tex1 ? (*(u32 *)(tex1 + 12) >> 8) & 0xFFu : 0;
    printf("[d3d] #%u %s str=%u/%u skin=%d vs=%08X t0=%08X(f%02X) t1=%08X(f%02X) use=%u v=%u i=%u AB=%u src=%u dst=%u AT=%u AREF=%u AF=%u ZW=%u c0op=%u c0a1=%u c0a2=%u a0op=%u a0a1=%u c1op=%u a1op=%u OFS=%u/%08X/%08X\n",
           seq, kind, stride, stride1, vdat1 != 0, *(u32 *)0x00480fe0u,
           *(u32 *)(0x002f8070u + 0x0f88u), f0, *(u32 *)(0x002f8070u + 0x0f8cu), f1, tstage, vcnt, icnt,
           *(u32 *)0x002f7ebcu, *(u32 *)0x002f7ec8u, *(u32 *)0x002f7eccu,
           *(u32 *)0x002f7ec0u, *(u32 *)0x002f7ec4u, *(u32 *)0x002f7eb8u, *(u32 *)0x002f7ed0u,
           *(u32 *)0x002f7c00u, *(u32 *)0x002f7c08u, *(u32 *)0x002f7c0cu, *(u32 *)0x002f7c10u, *(u32 *)0x002f7c18u,
           *(u32 *)0x002f7c80u, *(u32 *)0x002f7c90u, *(u32 *)0x002f7f14u, *(u32 *)0x002f7f08u, *(u32 *)0x002f7f04u);
    if (getenv("MKD_DBG_RS")) {                           /* render states 64..140 (colour write 67, stencil, ...) */
        printf("[rs] #%u", seq);
        for (u32 r = 64; r < 141; r++) printf(" %u=%X", r, *(u32 *)(0x002f7dd0u + 4u * r));
        printf("\n");
    }
    if (stride == 68u && getenv("MKD_DBG_FLOOR")) {      /* floor draws: all 4 stages, their TSS, the VS constants */
        printf("[floor] t2=%08X t3=%08X", *(u32 *)(0x002f8070u + 0x0f90u), *(u32 *)(0x002f8070u + 0x0f94u));
        for (int st = 0; st < 4; st++) { printf(" | s%d", st); for (int t = 0; t < 32; t++) printf(" %X", *(u32 *)(0x002f7c00u + 0x80u * st + 4u * t)); }
        const float *c = (const float *)0x002f6fb0u;
        for (int i = 0; i < 192; i++) if (c[4*i] || c[4*i+1] || c[4*i+2] || c[4*i+3]) printf(" c%d=%.4f,%.4f,%.4f,%.4f", i - 96, c[4*i], c[4*i+1], c[4*i+2], c[4*i+3]);
        u32 vb = *(u32 *)0x002fa570u, vd = vb >= 0x10000u ? *(u32 *)(vb + 4) : 0u;
        const u32 *w = vd ? (const u32 *)(0x80000000u | vd) : 0;
        for (int k = 0; w && k < 3; k++) { printf(" [v%d", k); for (int j = 0; j < 17; j++) printf(" %08X", w[17*k+j]); printf("]"); }
        printf("\n");
    }
    if (getenv("MKD_DBG_VSFIND")) {
        if (0) {}
        u32 vs = *(u32 *)0x00480fe0u;
        const float *c = (const float *)0x002f6fb0u + 96 * 4;
        printf("[vsfind] vs %08X c17 %.4f %.4f %.4f %.4f c18 %.4f %.4f %.4f %.4f at:", vs, c[68], c[69], c[70], c[71], c[72], c[73], c[74], c[75]);
        for (u32 a = 0x00400000u; vs && a < 0x00480000u; a += 4u) if (*(u32 *)a == vs) printf(" %08X", a);
        printf("\n");
    }
}

static void dbg3d_entry(const char *kind, u32 a, u32 b) {
    static const char *want = (const char *)1;
    if (want == (const char *)1) want = getenv("MKD_DUMP3D");
    if (!dbg3d_on(want)) return;
    u32 t0 = *(u32 *)(0x002f8070u + 0x0f88u);
    printf("[d3dentry] %s a=%u b=%u str=%u str1=%u vb=%08X vb1=%08X vs=%08X t0=%08X(f%02X) offrt=%d rt=%08X\n", kind, a, b,
           *(u32 *)0x002fa568u, *(u32 *)0x002fa574u, *(u32 *)0x002fa570u, *(u32 *)0x002fa57cu, *(u32 *)0x00480fe0u,
           t0, t0 ? (*(u32 *)(t0 + 12) >> 8) & 0xFFu : 0u, is_offscreen_rt(), *(u32 *)(*(u32 *)0x002f8068u + 0x1a04u));
    if (getenv("MKD_DBG_RS")) {
        printf("[rsentry]");
        for (u32 r = 50; r < 150; r++) printf(" %u=%X", r, *(u32 *)(0x002f7dd0u + 4u * r));
        printf(" | tss0 %X %X %X %X | VS c96..:", *(u32 *)0x002f7c00u, *(u32 *)0x002f7c08u, *(u32 *)0x002f7c10u, *(u32 *)0x002f7c18u);
        for (int k = 0; k < 192; k++) { const float *c = (const float *)0x002f6fb0u + 4 * k;
            if (c[0] || c[1] || c[2] || c[3]) printf(" c%d=%.3f,%.3f,%.3f,%.3f", k - 96, c[0], c[1], c[2], c[3]); }
        printf("\n");
    }
}

/* A frozen fighter (fighter+0x1C bit 1, FUN_0007FA50) gets the game's ice texture as a reflection map on every
 * material, at full strength. The renderer has no reflection maps, so the ice is drawn over the skin instead, see-through. */
static int g_ice_pass;
/* A second texture stage that modulates the first (RenderWare MatFX "dual pass", e.g. the baked shadow maps on Deadly
 * Alliance's arena floors: stride 36 = two UV sets, the shadow map on stage 1 with its own UVs at +28). The renderer
 * draws one texture per command, so the stage is drawn again as a multiply over the first (MKD_NO_DUAL_PASS=1 = off). */
/* Deception's own bump floors (stride 68: normal map stage 0, colour stage 1, uv0 @16) carry a baked light map on
 * stage 2 with the second UV set (@24): the window shadows on Beetle Lair's floor. The Xbox combines the three in a
 * pixel shader; here the light map is drawn as the same multiply pass (g_dual_pass 2; MKD_NO_FLOOR_LIGHTMAP=1 = off). */
static int g_dual_pass;
static int dual_pass_wanted(void)
{
    static int off = -1, off68 = -1;
    if (off < 0) off = getenv("MKD_NO_DUAL_PASS") != 0;
    if (off68 < 0) off68 = getenv("MKD_NO_FLOOR_LIGHTMAP") != 0;
    if (off || is_offscreen_rt()) return 0;
    u32 st = *(u32 *)0x002fa568u;
    if (st == 36u && *(u32 *)(0x002f8070u + 0x0f88u) && *(u32 *)(0x002f8070u + 0x0f8cu) && *(u32 *)0x002F7C80u == 4u)
        return 1;
    /* only the pixel-shader floors (Beetle Lair, Slaughterhouse: TSS stage 1 COLOROP = DISABLE) have a light map in
       stage 2; on fixed-function floors (Netherbelly: stage 1 in use) slot 2 holds a STALE texture from an earlier
       draw / arena (user report Dec 31: hard-edged dark rectangle on Netherbelly's floor) */
    if (st == 68u && !off68 && *(u32 *)0x002F7C80u == 1u && *(u32 *)(0x002f8070u + 0x0f90u) && *(u32 *)(0x002f8070u + 0x0f8cu) &&
        !(*(u32 *)0x004573ecu != 0xFFFFFFFFu && *(u32 *)0x00480fe0u == *(u32 *)0x004573ecu))
        return 2;
    return 0;
}
static u32 frozen_texture(void)
{
    static u32 seq = 0xFFFFFFFFu, tex;
    if (!g_bridge || g_bridge->frame_seq == seq) return tex;
    seq = g_bridge->frame_seq;
    tex = 0;
    u32 a = *(u32 *)0x0062101Cu, b = *(u32 *)0x00621088u, off = *(u32 *)0x00622BDCu;
    if (!((a && (*(u32 *)(a + 0x1Cu) & 2u)) || (b && (*(u32 *)(b + 0x1Cu) & 2u)))) return 0;
    u32 rw = ((u32 (*)(u32, u32))0x00023770u)(0x10005u, 0x2003Bu), ras = rw >= 0x00010000u ? *(u32 *)rw : 0u;
    if (ras >= 0x00010000u && off < 0x1000u) tex = *(u32 *)(ras + off);
    return tex;
}
static u32 frozen_color(u32 c)
{
    u32 r = (c >> 16) & 0xFFu, g = (c >> 8) & 0xFFu, b = c & 0xFFu, l = (r + g + b) / 3u;
    r = 60u + l * 120u / 255u; g = 85u + l * 150u / 255u; b = 110u + l * 145u / 255u;
    return 0x98000000u | (r << 16) | (g << 8) | b;
}

/* Glowing blades (g_kham 7, Armageddon's Cyrax / Sektor): the moving shell is light added on top of the core, then
 * again a few times blown up and fainter as a halo. All of it is kept back and drawn after the last fighter mesh of the
 * frame, so a fighter drawn later can't paint over it. */
#define GLOW_PASSES 7
static int g_glow_pass;
static MkdDrawCmd3D g_glow[64];
static u32 g_glow_n, g_glow_at;
static void glow_flush(void)
{
    u32 n = g_glow_n, at = g_glow_at, c = g_bridge->cmd3d_count;
    g_glow_n = g_glow_at = 0;
    if (!n || !at || at > c || c + n > MKD_MAX_CMDS_3D) return;
    for (u32 i = c; i > at; i--) g_bridge->cmds3d[i - 1u + n] = g_bridge->cmds3d[i - 1u];
    for (u32 i = 0; i < n; i++) { g_glow[i].order2d = g_bridge->cmds3d[at - 1u].order2d; g_bridge->cmds3d[at + i] = g_glow[i]; }
    g_bridge->cmd3d_count = c + n;
}

static int g_kt_rings;           /* roster.inc.c: wind rings in the air */
static u32 draw_indexed_3d(u32 prim, u32 icnt, u32 idata_addr);
static u32 __attribute__((stdcall)) shim_D3DDrawIndexedVertices(u32 prim, u32 icnt, u32 idata_addr)
{
    u32 r = draw_indexed_3d(prim, icnt, idata_addr), tex1 = *(u32 *)(0x002f8070u + 0x0f8cu);
    if (tex1 && *(u32 *)0x002fa568u == 86u && tex1 == frozen_texture()) {
        g_ice_pass = 1;
        draw_indexed_3d(prim, icnt, idata_addr);
        g_ice_pass = 0;
    }
    else if (dual_pass_wanted()) {
        { static int n; if (getenv("MKD_DBG_DUAL") && n < 12) { n++; const u32 *t = (const u32 *)0x002F7C80u;
            printf("[dual] t1=%08X stage1 %08X %08X %08X %08X %08X %08X %08X %08X\n", *(u32 *)(0x002f8070u + 0x0f8cu),
                   t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7]); } }
        g_dual_pass = dual_pass_wanted();
        { static u32 said = 0xFFFFFFFFu; u32 st = *(u32 *)0x00620F38u;
          if (g_dual_pass == 2 && said != st) { said = st; printf("[floor] light map pass on stage %u\n", st); } }
        draw_indexed_3d(prim, icnt, idata_addr);
        g_dual_pass = 0;
    }
    else if ((g_kham == 7 || g_kham == 8) && *(u32 *)0x002fa568u == 86u && !is_offscreen_rt()) {
        for (g_glow_pass = 1; g_glow_pass < GLOW_PASSES; g_glow_pass++) draw_indexed_3d(prim, icnt, idata_addr);
        g_glow_pass = 0;
    }
    return r;
}

static void kham_vertex(int kind, const u8 *vp, MkdVert3D *v, const MkdDrawCmd3D *cmd)
{
    float w[3], nrm[3], n[3] = { 0.0f, 0.0f, 0.0f };
    int16_t b[3];
    u32 t = *(u32 *)0x0061C3F8u % 600u;                           /* once through the colours in 10 seconds */
    if (kind == 5) {                                              /* v = 8 * strand + 0..1; 4 x 4 pictures in the texture */
        int st = (int)(v->v * 0.125f) & 7, f = g_rs_rl[g_rs_rl_cur].hide ? 0 : (int)g_rs_rl[g_rs_rl_cur].x[st];
        if (f > 16) f = 16;
        v->color = f > 0 ? 0xFFFFFFFFu : 0x00FFFFFFu;
        f = f > 0 ? f - 1 : 0;
        v->u = 0.25f * (float)(f & 3) + 0.25f * v->u;
        v->v = 0.25f * (float)(f >> 2) + 0.25f * (v->v - 8.0f * (float)st);
        return;
    }
    if (kind == 3) {
        static const u8 col[16][3] = { {107,109,107}, {82,85,107}, {57,77,189}, {41,73,231}, {41,73,222}, {49,113,189}, {82,182,107},
            {90,203,66}, {140,211,57}, {247,231,41}, {255,231,49}, {255,207,74}, {239,138,165}, {231,101,206}, {189,93,165}, {99,89,99} };
        float fu = v->u - (float)((int)(v->u + 64.0f) - 64), fv = v->v - (float)((int)(v->v + 64.0f) - 64);
        if (*(u32 *)0x002f7ebcu || fu < 0.195f || fu > 0.605f || fv > 0.5f) return;
        u32 i = t * 16u / 600u, f = t * 16u % 600u, c = v->color & 0xFF000000u;
        for (int k = 0; k < 3; k++) {
            u32 m = (col[i][k] * (600u - f) + col[(i + 1u) & 15u][k] * f) / 600u, x = (v->color >> (16 - 8 * k)) & 0xFFu;
            c |= (x * m / 255u) << (16 - 8 * k);
        }
        v->color = c;
        return;
    }
    if (kind == 4) { v->v = (float)t / 600.0f; return; }
    if (kind == 6) { v->color = 0xFFFFFFFFu; return; }  /* the core of a glowing blade */
    memcpy(w, vp + 12, 12);
    memcpy(b, vp + 24, 6);
    memcpy(nrm, vp + 30, 12);
    for (int k = 0; k < 3; k++) {
        if (!(w[k] > 0.0001f) || b[k] < 0 || b[k] > 170) continue;
        const float *m = (const float *)0x002f6fb0u + (21 + b[k]) * 4;
        for (int r = 0; r < 3; r++) n[r] += w[k] * (nrm[0] * m[4 * r] + nrm[1] * m[4 * r + 1] + nrm[2] * m[4 * r + 2]);
    }
    float n0[3], l0 = __builtin_sqrtf(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
    for (int c = 0; c < 3; c++) n0[c] = l0 > 1e-6f ? n[c] / l0 : 0.0f;
    float p[3] = { v->x, v->y, v->z }, q[3], e[3], nv[3];         /* position / normal as the camera sees them */
    const float *W = cmd->world, *V = cmd->view;
    for (int c = 0; c < 3; c++) {
        q[c] = p[0] * W[c] + p[1] * W[4 + c] + p[2] * W[8 + c] + W[12 + c];
        nv[c] = n[0] * W[c] + n[1] * W[4 + c] + n[2] * W[8 + c];
    }
    for (int c = 0; c < 3; c++) {
        e[c] = q[0] * V[c] + q[1] * V[4 + c] + q[2] * V[8 + c] + V[12 + c];
        n[c] = nv[0] * V[c] + nv[1] * V[4 + c] + nv[2] * V[8 + c];
    }
    float ln = __builtin_sqrtf(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]), le = __builtin_sqrtf(e[0] * e[0] + e[1] * e[1] + e[2] * e[2]);
    if (ln < 1e-6f) ln = 1.0f;
    if (le < 1e-6f) le = 1.0f;
    if (kind == 2) {
        v->u = 0.5f;
        v->v = (float)t / 600.0f + 0.04f * n[1] / ln;
        return;
    }
    float d = (n[0] * e[0] + n[1] * e[1] + n[2] * e[2]) / (ln * le);
    if (d < 0.0f) d = -d;
    if (kind == 7) {                                              /* its shell (pass 0) and halo */
        static const float out[GLOW_PASSES] = { 0.0f, 0.015f, 0.035f, 0.060f, 0.090f, 0.125f, 0.165f },
                           lum[GLOW_PASSES] = { 1.0f, 0.90f, 0.85f, 0.75f, 0.62f, 0.48f, 0.34f };
        float g = out[g_glow_pass], i = lum[g_glow_pass] * (g_glow_pass ? d * d : 1.0f);
        u32 x = (u32)(i * 255.0f);
        for (int c = 0; c < 3; c++) (&v->x)[c] = p[c] + (w[0] + w[1] + w[2] > 0.0f ? n0[c] : 0.0f) * g;
        if (g_kham == 8) {                                        /* DA Cyrax: a violet halo, no scrolling */
            v->color = 0xFF000000u | ((u32)(i * 200.0f) << 16) | ((u32)(i * 110.0f) << 8) | (u32)(i * 255.0f);
            return;
        }
        v->v += (float)(*(u32 *)0x0061C3F8u % 1000u) * 0.03f;
        v->color = 0xFF000000u | (x << 16) | (x << 8) | x;
        return;
    }
    d = 1.0f - d;
    float a = 0.03f + 0.34f * d * d * d;
    u32 c = v->color, r = (c >> 16) & 0xFFu, g = (c >> 8) & 0xFFu, bl = c & 0xFFu;
    r = 90u + r / 2u; g = 100u + g / 2u; bl = 115u + bl / 2u;
    v->color = ((u32)(a * 255.0f) << 24) | (r << 16) | (g << 8) | bl;
}

#include "shadow.inc.c"

static u32 draw_indexed_3d(
    u32 prim, u32 icnt, u32 idata_addr)
{
    dbg3d_entry("IDX", icnt, prim);
    if (!g_bridge || !icnt || idata_addr < 0x00010000u) return 0;
    if (g_bridge->cmd3d_count >= MKD_MAX_CMDS_3D) return 0;
    if (g_bridge->idx3d_count + icnt > MKD_MAX_INDICES_3D) return 0;

    u32 vb = *(u32 *)0x002fa570u;
    u32 stride = *(u32 *)0x002fa568u;
    u32 vb1 = *(u32 *)0x002fa57cu;
    u32 stride1 = *(u32 *)0x002fa574u;
    u32 dev = *(u32 *)0x002f8068u;
    u32 vs = *(u32 *)(0x002f8070u + 0x0794u);
    { static int d = -1; static u32 n; if (d < 0) d = getenv("MKD_DBG_CULL") != 0;
      if (d && (stride == 86u || stride == 28u || stride == 68u) && n < 3000u) { n++; printf("[cull] stride %u: rs 140..150 =", stride);
        for (u32 k = 140; k <= 150; k++) printf(" %X", *(u32 *)(0x002F7DD0u + 4u * k)); printf("\n"); } }
    if (is_offscreen_rt()) {
        rt_note("site1", *(u32 *)0x002fa568u, 0);
        if (stride == 22u && vb >= 0x00010000u) sh_silhouette(prim, (const u16 *)idata_addr, icnt, *(u32 *)(vb + 4));
        return 0;
    }
    /* Each fighter's REFLECT body (stride 22, untextured, unlit, colour = the vertex colour, white) is drawn mirrored
       under the floor every frame: on the Xbox it is a white MASK that the reflective floors' pixel shader uses for
       the floor reflection. We don't emulate that floor effect, so the mask only showed as solid white figures under
       or through floors (user report Dec 31: free camera under Sky Temple; see-through floors). Not drawn
       (MKD_SHOW_REFLECT_MASK=1 = draw it as before). The off-screen copy (shadow pass) is handled above. */
    if (stride == 22u && !*(u32 *)(0x002f8070u + 0x0f88u) && !*(u32 *)(0x002f8070u + 0x0f8cu) && !*(u32 *)0x002f7f68u &&
        *(u32 *)0x002f7c00u == 2u && *(u32 *)0x002f7c08u == 0u) {
        static int show = -1;
        if (show < 0) show = getenv("MKD_SHOW_REFLECT_MASK") != 0;
        if (!show) return 0;
    }
    /* Skip Xbox destination-alpha-only gloss mask pass (0x001d4297 sets COLORWRITEENABLE to alpha-only) */
    if (stride == 68 && *(u32 *)0x004573ecu != 0xFFFFFFFFu && *(u32 *)0x00480fe0u == *(u32 *)0x004573ecu) {
        return 0;
    }
    u32 tex = *(u32 *)(0x002f8070u + 0x0f88u);
    u32 tex1 = *(u32 *)(0x002f8070u + 0x0f8cu);
    u32 tex_stage = 0;
    if (!tex && tex1) {
        tex = tex1;
        tex_stage = 1;
    } else if (stride == 68 && tex1) {
        tex = tex1;
        tex_stage = 1; /* Stage 1 is diffuse color for arena floor; Stage 0 is normal map */
    } else if ((stride == 86 || stride == 78 || stride == 74) && tex && tex1) {
        u32 df0 = (*(u32 *)(tex + 12) >> 8) & 0xFFu;
        u32 df1 = (*(u32 *)(tex1 + 12) >> 8) & 0xFFu;
        if ((df0 == 0x06u && df1 == 0x0Bu) || *(u32 *)0x00480fe0u == *(u32 *)0x00455e38u) {
            tex = tex1;
            tex_stage = 1; /* Bump-mapped fighter submesh: Stage 0 is normal map, Stage 1 is diffuse P8 */
        }
    }
    int frozen = g_ice_pass, dual = g_dual_pass;
    if (frozen || dual) { tex = tex1; tex_stage = 1; }
    if (dual == 2) { tex = *(u32 *)(0x002f8070u + 0x0f90u); tex_stage = 2; }
    u32 vdat = (vb >= 0x00010000u) ? *(u32 *)(vb + 4) : 0;
    u32 vdat1 = (vb1 >= 0x00010000u) ? *(u32 *)(vb1 + 4) : 0;
    if (!vdat || !dev || stride < 12) return 0;

    const u16 *ix = (const u16 *)idata_addr;
    u32 min_v = 0xFFFFFFFFu, max_v = 0;
    for (u32 i = 0; i < icnt; i++) {
        if (ix[i] < min_v) min_v = ix[i];
        if (ix[i] > max_v) max_v = ix[i];
    }
    u32 vcnt = (max_v - min_v) + 1u;
    if (g_bridge->vert3d_count + vcnt > MKD_MAX_VERTS_3D) return 0;

    int is_fighter_mesh = (stride == 86u || stride == 78u || stride == 74u || stride == 22u);
    if (g_fc_no_fighters && is_fighter_mesh) return 0;
    if (g_kb_on && is_fighter_mesh) { kb_draw(dev); return 0; }
    if (stride == 86u) {      /* MKD_DBG_SKIN=<frame_seq>: bone palette matrices of every stride-86 draw */
        static const char *sw = (const char *)1;
        if (sw == (const char *)1) sw = getenv("MKD_DBG_SKIN");
        if (dbg3d_on(sw)) {
            printf("[skin] draw v=%u..%u i=%u\n", min_v, max_v, icnt);
            { const float *wm = g_fighter_world;   /* the world matrix the draw is given */
              printf("[skin] world %.3f %.3f %.3f | %.3f %.3f %.3f | %.3f %.3f %.3f | pos %.3f %.3f %.3f\n", wm[0], wm[1], wm[2],
                     wm[4], wm[5], wm[6], wm[8], wm[9], wm[10], wm[12], wm[13], wm[14]); }
            for (int k = 0; k < 32; k++) {
                const float *bm = (const float *)0x002f6fb0u + (21 + 3 * k) * 4;
                printf("[skin] %d %.5f %.5f %.5f %.5f %.5f %.5f %.5f %.5f %.5f %.5f %.5f %.5f\n", k,
                       bm[0], bm[1], bm[2], bm[3], bm[4], bm[5], bm[6], bm[7], bm[8], bm[9], bm[10], bm[11]);
            }
        }
    }
    int force_opaque = (stride == 86u || stride == 78u || stride == 74u || vdat1 != 0);
    int allow_alpha = (!force_opaque && *(u32 *)0x002f7ebcu != 0);
    int tf_rgb = 0, tf_rep_rgb = 0, tf_alp = 0, tf_rep_alp = 0;
    u32 tfactor = 0xFFFFFFFFu;
    if (!is_fighter_mesh && stride != 68u && !vdat1) {
        eval_tss_tfactor(&tf_rgb, &tf_rep_rgb, &tf_alp, &tf_rep_alp, &tfactor);
        if (stride == 24u && !(tfactor & 0x00FFFFFFu)) tf_rgb = 0;   /* a factor left over from another draw (Moloch's ball was black) */
        if (allow_alpha && tf_alp && ((tfactor >> 24) == 0u) && *(u32 *)0x002f7ec8u != 1u) {
            return 0; /* 100% transparent stage prop / parked effect (set_bgnd_obj_alpha(obj, 0)) */
        }
    }
    if (dbg3d_hidden(0)) { g_dbg3d_seq++; return 0; }
    dbg3d_log("idx", stride, stride1, vdat1, tex, tex1, tex_stage, vcnt, icnt);
    MkdDrawCmd3D *cmd = &g_bridge->cmds3d[g_bridge->cmd3d_count++];
    set_cmd_fog(cmd);
    cmd->prim_type  = d3d_prim_to_rw(prim);
    cmd->first_vert = g_bridge->vert3d_count;
    cmd->vert_count = vcnt;
    cmd->first_idx  = g_bridge->idx3d_count;
    cmd->idx_count  = icnt;
    cmd->tex_id     = tex;
    cmd->tex_off    = 0xFFFFFFFFu;
    cmd->tex_bytes  = 0;
    cmd->tex_w      = 0;
    cmd->tex_h      = 0;
    cmd->tex_fmt    = MKD_TEX_BGRA8;
    /* Fighter/skinned meshes ignore vertex alpha (allow_alpha = 0) but still honor the live blend state:
     * hair cards, feathers and lashes (e.g. Nightwolf) are drawn with SRC_ALPHA/INV_SRC_ALPHA and rely on the
     * texture alpha. Forcing them opaque painted their translucent texels over the eyes and face. */
    cmd->src_blend  = *(u32 *)0x002f7ebcu ? gl_blend_to_rw(*(u32 *)0x002f7ec8u) : 2u;
    cmd->dst_blend  = *(u32 *)0x002f7ebcu ? gl_blend_to_rw(*(u32 *)0x002f7eccu) : 1u;
    if (stride == 68u) cmd->src_blend |= 0x100u; /* Arena floor writes depth to occlude underground pit geometry */
    cmd->src_blend |= (*(u32 *)0x002f7ed0u) && !(g_kt_rings && stride == 28u && icnt == 164u) &&
                      !(g_tex0_nozw && *(u32 *)(0x002f8070u + 0x0f88u) == (g_last_tex0 && *(u32 *)g_last_tex0 ? *(u32 *)(*(u32 *)g_last_tex0 + *(u32 *)0x00622BDCu) : 1u)) ? 0x100u : 0x200u; /* Honor D3DRS_ZWRITEENABLE (render state 64); not Kitana's wind rings, which would cut holes into her fan */
    if (g_tex0_nozw == 2 && *(u32 *)(0x002f8070u + 0x0f88u) == (g_last_tex0 && *(u32 *)g_last_tex0 ? *(u32 *)(*(u32 *)g_last_tex0 + *(u32 *)0x00622BDCu) : 1u))
        cmd->src_blend |= 0x800u;                    /* arena .ini decal: drawn after the rest, see recomp_gl.c */
    /* Fighter textures use alpha as a gloss/rim mask, not coverage: MK draws them with D3DRS_ALPHATESTENABLE
     * (60 @ 0x002f7ec0) off or ALPHAFUNC (58 @ 0x002f7eb8) = ALWAYS (NV2A 0x207). Our default GL alpha test
     * punched holes wherever that mask is 0 -- most visibly the eyes (Nightwolf, Liu Kang, ...).
     * 0x400 = disable alpha test for this draw. */
    if (is_fighter_mesh && (*(u32 *)0x002f7ec0u == 0u || *(u32 *)0x002f7eb8u == 0x207u)) cmd->src_blend |= 0x400u;
    /* Back-face culling, D3DRS_CULLMODE (147 @ 0x002F801C; MK keeps 0x900 = D3DCULL_CW on): fighters only for now.
     * Double-sided cloth (DA Shang Tsung's robe: 323 pairs of coincident opposite-facing triangles) z-fought
     * without it (user report Dec 27). 0x1000 = cull faces clockwise on screen, 0x2000 = counter-clockwise. */
    { static int nc = -1; if (nc < 0) nc = getenv("MKD_NO_CULL") != 0;
      u32 cm = *(u32 *)0x002F801Cu;
      if (!nc && is_fighter_mesh && !frozen) cmd->src_blend |= cm == 0x900u ? 0x1000u : cm == 0x901u ? 0x2000u : 0u; }
    if (frozen) { cmd->src_blend = (cmd->src_blend & ~0xFFu) | 5u; cmd->dst_blend = 6u; }
    if (dual) {                                   /* multiply, no depth writes: DESTCOLOR x ZERO, or ZERO x SRCALPHA when the
                                                     stage reads the texture's alpha (D3DTA_ALPHAREPLICATE, Konquest's
                                                     KON_lightmap: black RGB, light in alpha) */
        u32 a1 = *(u32 *)0x002F7C88u, a2 = *(u32 *)0x002F7C8Cu;
        int rep = dual == 1 && (((a1 & 0xFu) == 2u && (a1 & 0x20u)) || ((a2 & 0xFu) == 2u && (a2 & 0x20u)));
        if (rep) { cmd->src_blend = 0x600u | 1u; cmd->dst_blend = 5u; }
        else { cmd->src_blend = 0x600u | 9u; cmd->dst_blend = 1u; }
    }
    int kham = stride == 86u && !frozen ? g_kham : 0;
    if (kham == 8) kham = g_glow_pass ? 7 : 6;   /* Deadly Alliance's Cyrax: his own blade as the self-lit core, then the halo */
    if (kham == 1 || kham == 5) { cmd->src_blend = (cmd->src_blend & ~0x3FFu) | 0x605u; cmd->dst_blend = 6u; }   /* see-through, no depth */
    if (kham == 7) { cmd->src_blend = 0x602u; cmd->dst_blend = 2u; cmd->fog_mode = 0; }                          /* added light */
    memcpy(cmd->view,  (const void *)(dev + 0xc60u + 0u * 64u), 64);
    memcpy(cmd->proj,  (const void *)(dev + 0xc60u + 1u * 64u), 64);
    if (vdat1) {
        memcpy(cmd->world, g_rpskin_world, 64);
    } else if (is_fighter_mesh && g_has_fighter_world) {
        memcpy(cmd->world, g_fighter_world, 64);
    } else {
        memcpy(cmd->world, (const void *)(dev + 0xc60u + 6u * 64u), 64);
    }

    { static const char *fc = (const char *)1; if (fc == (const char *)1) fc = getenv("MKD_DBG_MVP");
      if (fc && tex == ({ const char *fq = fc; dbg_parse_u32(&fq); })) {
        const float *p = (const float *)(0x80000000u | vdat) + (min_v * stride) / 4u;
        const float *c = (const float *)0x002f6fb0u + 96 * 4, *W = cmd->world, *V = cmd->view, *P = cmd->proj;
        float x = p[0], y = p[1], z = p[2], cc[4], w[4], v[4], q[4];
        for (int r = 0; r < 4; r++) cc[r] = c[4*r] * x + c[4*r+1] * y + c[4*r+2] * z + c[4*r+3];
        for (int k = 0; k < 4; k++) w[k] = x * W[k] + y * W[4+k] + z * W[8+k] + W[12+k];
        for (int k = 0; k < 4; k++) v[k] = w[0] * V[k] + w[1] * V[4+k] + w[2] * V[8+k] + w[3] * V[12+k];
        for (int k = 0; k < 4; k++) q[k] = v[0] * P[k] + v[1] * P[4+k] + v[2] * P[8+k] + v[3] * P[12+k];
        printf("[mvp] vs %08X stride %u pos %.3f %.3f %.3f  const-clip %.2f %.2f %.2f %.2f  dev-clip %.2f %.2f %.2f %.2f  world-pos %.2f %.2f %.2f\n",
               vs, stride, x, y, z, cc[0], cc[1], cc[2], cc[3], q[0], q[1], q[2], q[3], w[0], w[1], w[2]);
        printf("[mvp] world %.3f %.3f %.3f | %.3f %.3f %.3f | %.3f %.3f %.3f | %.3f %.3f %.3f  rwvs %08X\n", W[0], W[1], W[2], W[4], W[5], W[6], W[8], W[9], W[10], W[12], W[13], W[14], *(u32 *)0x00480fe0u);
      } }
    MkdWorldLights wl;
    gather_world_lights(&wl);
    const u8 *vbase = (const u8 *)(0x80000000u | vdat);
    const u8 *vbase1 = vdat1 ? (const u8 *)(0x80000000u | vdat1) : 0;
    if (stride == 28u || stride == 36u) ar_morph_note(vbase, stride);
    MkdVert3D *dst = &g_bridge->verts3d[g_bridge->vert3d_count];
    g_unlit_fade = 0;
    if (stride == 28u && !vbase1 && *(const u32 *)0x002f7f68u == 0u && !({ static int no = -1; if (no < 0) no = getenv("MKD_NO_UNLIT_ALPHA") != 0; no; })) {
        u32 zero = 0, other = 0;                  /* prelit colour at +16 */
        for (u32 i = 0; i < vcnt && !(zero && other); i++) { if (vbase[(min_v + i) * stride + 19u]) other = 1; else zero = 1; }
        g_unlit_fade = zero && other;
    }
    for (u32 i = 0; i < vcnt; i++) {
        const u8 *vp1 = (vbase1 && stride1) ? (vbase1 + (min_v + i) * stride1) : 0;
        decode_3d_vertex(vbase + (min_v + i) * stride, stride, vp1, stride1, vs, allow_alpha, &wl, cmd->world, &dst[i]);
        if (tf_rgb || tf_alp) {
            dst[i].color = apply_tfactor_to_argb(dst[i].color, tf_rgb, tf_rep_rgb, tf_alp, tf_rep_alp, tfactor, allow_alpha);
        }
        { static const char *fc = (const char *)1; if (fc == (const char *)1) fc = getenv("MKD_DBG_REDTEX");
          if (fc && *(u32 *)(0x002f8070u + 0x0f88u) == ({ const char *fq = fc; dbg_parse_u32(&fq); })) dst[i].color = 0xFFFF0000u; }
        { static const char *fh = (const char *)1; if (fh == (const char *)1) fh = getenv("MKD_DBG_HIDETEX");   /* alpha 0: alpha-tested draws vanish */
          if (fh && *(u32 *)(0x002f8070u + 0x0f88u) == ({ const char *fq = fh; dbg_parse_u32(&fq); })) dst[i].color &= 0x00FFFFFFu; }
        if (frozen) dst[i].color = frozen_color(dst[i].color);
        if (dual) { const float *t = (const float *)(vbase + (min_v + i) * stride + (dual == 2 ? 24u : 28u)); dst[i].u = t[0]; dst[i].v = t[1]; dst[i].color = 0xFFFFFFFFu; }
        if (kham) kham_vertex(kham, vbase + (min_v + i) * stride, &dst[i], cmd);
    }
    g_unlit_fade = 0;
    { static const char *fe = (const char *)1; if (fe == (const char *)1) fe = getenv("MKD_DBG_FLAT");
      if (fe && g_bridge->frame_seq == ({ const char *fq = fe; dbg_parse_u32(&fq); }) && vcnt) {   /* flat draws: y, extent */
          float y0 = dst[0].y, x0 = dst[0].x, x1 = x0, z0 = dst[0].z, z1 = z0; int flat = 1;
          for (u32 i = 1; i < vcnt; i++) { float d = dst[i].y - y0; if (d > 0.002f || d < -0.002f) { flat = 0; break; }
              if (dst[i].x < x0) x0 = dst[i].x; if (dst[i].x > x1) x1 = dst[i].x; if (dst[i].z < z0) z0 = dst[i].z; if (dst[i].z > z1) z1 = dst[i].z; }
          if (flat) printf("[flat] tex %08X stride %u y %.3f x %.2f..%.2f z %.2f..%.2f v %u AB %u ZW %u\n", *(u32 *)(0x002f8070u + 0x0f88u), stride, y0, x0, x1, z0, z1, vcnt,
                           *(u32 *)0x002f7ebcu, *(u32 *)0x002f7ed0u); } }
    { static const char *fc = (const char *)1; static int once;
      if (fc == (const char *)1) fc = getenv("MKD_DBG_VERTS");
      if (fc && !once && tex == ({ const char *fq = fc; dbg_parse_u32(&fq); })) {    /* decoded vertices of one draw */
          once = 1;
          { u32 dm = *(const u32 *)0x002f8068u; const float *md = dm >= 0x10000u ? (const float *)(dm + 0x0f00u) : 0;
            printf("[verts] vs %08X LIGHTING %u COLORVERTEX %u DIFFSRC %u AMBSRC %u matdiff %.2f %.2f %.2f %.2f allow_alpha %d\n", *(u32 *)0x00480fe0u,
                   *(u32 *)0x002f7f68u, *(u32 *)0x002f7f74u, *(u32 *)0x002f7f8cu, *(u32 *)0x002f7f90u, md ? md[0] : -1.f, md ? md[1] : -1.f, md ? md[2] : -1.f, md ? md[3] : -1.f, allow_alpha); }
          for (u32 i = 0; i < vcnt; i++) { const float *p = (const float *)(vbase + (min_v + i) * stride);
              printf("[verts] %u raw %.2f %.2f %.2f rawcol %08X decoded %.2f %.2f %.2f col %08X uv %.3f %.3f\n", i, p[0], p[1], p[2],
                     stride >= 28 ? *(const u32 *)(vbase + (min_v + i) * stride + 16) : 0u, dst[i].x, dst[i].y, dst[i].z, dst[i].color, dst[i].u, dst[i].v); } } }
    if (g_uv_d3d && *(u32 *)(0x002f8070u + 0x0f88u) == g_uv_d3d) {
        float o = g_uv_speed * (float)(*(u32 *)0x0061C3F8u % 6000u);
        o -= (float)(int)o;
        for (u32 i = 0; i < vcnt; i++) dst[i].u += o;                 /* along u: Rain's hose runs along u */
    }
    if (g_uv_mx && g_uv_mx_d3d && *(u32 *)(0x002f8070u + 0x0f88u) == g_uv_mx_d3d && !({ static int no = -1; if (no < 0) no = getenv("MKD_NO_UVMX") != 0; no; }) &&
        *(u32 *)0x00480fe0u != *(u32 *)0x00455e14u) {                  /* that VS already applies c17/c18 */
        const float *m = g_uv_mx;                                    /* RwMatrix: right 0..2, up 4..6, pos 12..14 */
        { static int c2, dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_UVMX") != 0; if (dbg && (c2++ % 50) == 0) printf("[uvmx] applied speed %g %g frame %u pos %.3f v0 %.3f vs %08X\n", m[-5], m[-4], g_bridge->frame_seq, m[13], dst[0].v, *(u32 *)0x00480fe0u); }
        { static int c, dbg = -1; if (dbg < 0) dbg = getenv("MKD_DBG_UVMX") != 0; if (dbg && (c++ % 600) == 0)
            printf("[uvmx] frame %u vs %08X m %.3f %.3f %.3f %.3f pos %.4f %.4f speeds %g %g %g %g dt %g\n", g_bridge->frame_seq, *(u32 *)0x00480fe0u, m[0], m[1], m[4], m[5], m[12], m[13],
                   m[-5], m[-4], m[-3], m[-2], *(float *)0x0061C3F0u); }
        for (u32 i = 0; i < vcnt; i++) {
            float u = dst[i].u, v = dst[i].v;
            dst[i].u = m[0] * u + m[4] * v + m[12];
            dst[i].v = m[1] * u + m[5] * v + m[13];
        }
    }
    u16 *dst_ix = &g_bridge->indices3d[g_bridge->idx3d_count];
    for (u32 i = 0; i < icnt; i++) {
        dst_ix[i] = (u16)(ix[i] - min_v);
    }
    if (g_lc.on && stride == 86u && (cmd->prim_type == 3u || cmd->prim_type == 4u)) {
        int n = lc_cut(cmd->prim_type, ix, icnt, min_v, vbase, stride, dst, &vcnt, MKD_MAX_VERTS_3D - g_bridge->vert3d_count,
                       dst_ix, MKD_MAX_INDICES_3D - g_bridge->idx3d_count);
        if (n >= 0) {
            cmd->prim_type = 3u;
            cmd->vert_count = vcnt;
            cmd->idx_count = icnt = (u32)n;
        } else {
            for (u32 i = 0; i < icnt; i++) dst_ix[i] = (u16)(ix[i] - min_v);
        }
    }
    g_bridge->vert3d_count += vcnt;
    g_bridge->idx3d_count  += icnt;

    if (tex && stride == 28u && !tex_stage) sh_receive(tex, dst, vcnt, cmd->world);
    if (tex && ({ static int d = -1; if (d < 0) d = getenv("MKD_DBG_SHADOWBOX") != 0; d; }) && sh_find(*(u32 *)(tex + 4)) >= 0) {   /* the shadow boxes drawn opaque, with NDC per vertex */
        cmd->src_blend = (cmd->src_blend & ~0xFFu) | 2u; cmd->dst_blend = 1u;
        for (u32 i = 0; i < vcnt; i++) dst[i].color = 0xFFFF0000u;
        for (u32 i = 0; i < vcnt; i += 4) { const float *W = cmd->world, *V = cmd->view, *P = cmd->proj; float x = dst[i].x, y = dst[i].y, z = dst[i].z, w[4], v[4], q[4];
            for (int k = 0; k < 4; k++) w[k] = x * W[k] + y * W[4+k] + z * W[8+k] + W[12+k];
            for (int k = 0; k < 4; k++) v[k] = w[0] * V[k] + w[1] * V[4+k] + w[2] * V[8+k] + w[3] * V[12+k];
            for (int k = 0; k < 4; k++) q[k] = v[0] * P[k] + v[1] * P[4+k] + v[2] * P[8+k] + v[3] * P[12+k];
            printf("[shbox] v%u local %.2f %.2f %.2f uv %.2f %.2f world %.2f %.2f %.2f ndc %.2f %.2f %.3f\n", i, x, y, z, dst[i].u, dst[i].v, w[0], w[1], w[2], q[0] / q[3], q[1] / q[3], q[2] / q[3]); }
    }
    if (tex) {
        MkdDrawCmd tmp = {0};
        tmp.tex_off = 0xFFFFFFFFu;
        record_d3d_tex_stage(&tmp, tex, tex_stage);
        cmd->tex_w     = tmp.tex_w;
        cmd->tex_h     = tmp.tex_h;
        cmd->tex_fmt   = tmp.tex_fmt;
        cmd->tex_off   = tmp.tex_off;
        cmd->tex_bytes = tmp.tex_bytes;
    }
    if (kham == 7) {
        if (g_glow_n < 64u) g_glow[g_glow_n++] = *cmd;
        g_bridge->cmd3d_count--;
    }
    if (stride == 86u) g_glow_at = g_bridge->cmd3d_count;
    return 0;
}

static u32 __attribute__((stdcall)) shim_D3DDrawVertices(
    u32 prim, u32 start_vert, u32 vert_count)
{
    dbg3d_entry("DV", vert_count, prim);
    if (!g_bridge || !vert_count) return 0;
    if (is_offscreen_rt()) { rt_note("site2", *(u32 *)0x002fa568u, 0); return 0; }

    u32 vb = *(u32 *)0x002fa570u;
    u32 stride = *(u32 *)0x002fa568u;
    u32 tex = *(u32 *)(0x002f8070u + 0x0f88u);
    u32 vdat = (vb >= 0x00010000u && vb < 0x80000000u) ? *(u32 *)(vb + 4) : 0;
    if (!vdat) return 0;

    /* Route non-indexed 3D meshes (e.g. RenderWare 0x0020A8C5 fallback, stride != 16) to 3D pipeline */
    if (stride != 16u && stride >= 12u) {
        u32 dev = *(u32 *)0x002f8068u;
        u32 vs = *(u32 *)(0x002f8070u + 0x0794u);
        if (!dev) return 0;
        if (g_bridge->cmd3d_count >= MKD_MAX_CMDS_3D) return 0;
        if (g_bridge->vert3d_count + vert_count > MKD_MAX_VERTS_3D) return 0;
        int allow_alpha = (*(u32 *)0x002f7ebcu != 0);
        int tf_rgb = 0, tf_rep_rgb = 0, tf_alp = 0, tf_rep_alp = 0;
        u32 tfactor = 0xFFFFFFFFu;
        eval_tss_tfactor(&tf_rgb, &tf_rep_rgb, &tf_alp, &tf_rep_alp, &tfactor);
        if (allow_alpha && tf_alp && ((tfactor >> 24) == 0u) && *(u32 *)0x002f7ec8u != 1u) {
            return 0;
        }
        MkdDrawCmd3D *cmd = &g_bridge->cmds3d[g_bridge->cmd3d_count++];
        set_cmd_fog(cmd);
        cmd->prim_type  = d3d_prim_to_rw(prim);
        cmd->first_vert = g_bridge->vert3d_count;
        cmd->vert_count = vert_count;
        cmd->first_idx  = 0;
        cmd->idx_count  = 0;
        cmd->tex_id     = tex;
        cmd->tex_off    = 0xFFFFFFFFu;
        cmd->tex_bytes  = 0;
        cmd->tex_w      = 0;
        cmd->tex_h      = 0;
        cmd->tex_fmt    = MKD_TEX_BGRA8;
        cmd->src_blend  = allow_alpha ? gl_blend_to_rw(*(u32 *)0x002f7ec8u) : 2u;
        cmd->dst_blend  = allow_alpha ? gl_blend_to_rw(*(u32 *)0x002f7eccu) : 1u;
        cmd->src_blend |= (*(u32 *)0x002f7ed0u) ? 0x100u : 0x200u; /* Honor D3DRS_ZWRITEENABLE */
        memcpy(cmd->view,  (const void *)(dev + 0xc60u + 0u * 64u), 64);
        memcpy(cmd->proj,  (const void *)(dev + 0xc60u + 1u * 64u), 64);
        memcpy(cmd->world, (const void *)(dev + 0xc60u + 6u * 64u), 64);

        MkdWorldLights wl;
        gather_world_lights(&wl);
        const u8 *vbase = (const u8 *)(0x80000000u | vdat) + start_vert * stride;
        MkdVert3D *dst3 = &g_bridge->verts3d[g_bridge->vert3d_count];
        for (u32 i = 0; i < vert_count; i++) {
            decode_3d_vertex(vbase + i * stride, stride, 0, 0, vs, allow_alpha, &wl, cmd->world, &dst3[i]);
            if (tf_rgb || tf_alp) {
                dst3[i].color = apply_tfactor_to_argb(dst3[i].color, tf_rgb, tf_rep_rgb, tf_alp, tf_rep_alp, tfactor, allow_alpha);
            }
        }
        g_bridge->vert3d_count += vert_count;
        if (tex) {
            MkdDrawCmd tmp = {0};
            tmp.tex_off = 0xFFFFFFFFu;
            record_d3d_tex_stage(&tmp, tex, 0);
            cmd->tex_w = tmp.tex_w; cmd->tex_h = tmp.tex_h;
            cmd->tex_fmt = tmp.tex_fmt; cmd->tex_off = tmp.tex_off; cmd->tex_bytes = tmp.tex_bytes;
        }
        return 0;
    }

    if (g_bridge->cmd_count >= MKD_MAX_CMDS) return 0;
    if (g_bridge->vert_count + vert_count > MKD_MAX_VERTS) return 0;

    /* Read 2D text/sprite VS constants captured at 0x002533a2 */
    float sx = g_font_vs_const[0];
    float sy = g_font_vs_const[1];
    float ox = g_font_vs_const[2];
    float oy = g_font_vs_const[3];
    if (sx == 0.0f && sy == 0.0f) { sx = 1.0f; sy = 1.0f; }
    u32 r = (u32)(g_font_vs_const[4] * 255.0f); if (r > 255) r = 255;
    u32 g = (u32)(g_font_vs_const[5] * 255.0f); if (g > 255) g = 255;
    u32 b = (u32)(g_font_vs_const[6] * 255.0f); if (b > 255) b = 255;
    u32 a = (u32)(g_font_vs_const[7] * 255.0f); if (a > 255) a = 255;
    u32 col = (a << 24) | (r << 16) | (g << 8) | b;

    MkdDrawCmd *cmd = &g_bridge->cmds[g_bridge->cmd_count++];
    cmd->prim_type  = d3d_prim_to_rw(prim);
    cmd->first_vert = g_bridge->vert_count;
    cmd->vert_count = vert_count;
    cmd->first_idx  = 0;
    cmd->idx_count  = 0;
    cmd->tex_id     = tex;
    cmd->tex_off    = 0xFFFFFFFFu;
    cmd->tex_bytes  = 0;
    cmd->tex_w      = 0;
    cmd->tex_h      = 0;
    cmd->tex_fmt    = MKD_TEX_BGRA8;
    cmd->src_blend  = 5; /* SRC_ALPHA */
    cmd->dst_blend  = 6; /* ONE_MINUS_SRC_ALPHA */

    const float *src = (const float *)(0x80000000u | vdat) + start_vert * 4u;
    MkdVert2D *dst = &g_bridge->verts[g_bridge->vert_count];
    float m00 = g_font_vs_const[8],  m01 = g_font_vs_const[9],  tx = g_font_vs_const[11];
    float m10 = g_font_vs_const[12], m11 = g_font_vs_const[13], ty = g_font_vs_const[15];
    if (m00 == 0.0f && m01 == 0.0f && m10 == 0.0f && m11 == 0.0f) {
        m00 = 1.0f; m11 = 1.0f;
    }
    for (u32 i = 0; i < vert_count; i++) {
        float lx = src[i * 4u + 0u] * sx + ox;
        float ly = src[i * 4u + 1u] * sy + oy;
        dst[i].x     = lx * m00 + ly * m01 + tx;
        dst[i].y     = lx * m10 + ly * m11 + ty;
        dst[i].z     = 0.0f;
        dst[i].rhw   = 1.0f;
        dst[i].color = col;
        dst[i].u     = src[i * 4u + 2u];
        dst[i].v     = src[i * 4u + 3u];
    }
    /* Glyph quads map 1:1 onto their cell in the font atlas with UVs exactly on the cell border. Once the
     * 720x480 UI is upscaled, bilinear filtering at those borders blends in half a texel of the neighbouring
     * glyph (vertical streaks / slivers around menu text). Inset each quad's UV rect by half a texel. */
    if (prim == 8u && tex >= 0x00010000u) {
        u32 tf = *(u32 *)(tex + 0x0c), ts = *(u32 *)(tex + 0x10);
        u32 dfm = (tf >> 8) & 0xFFu;
        float tw, th;
        if (dfm == 0x12 || dfm == 0x1E || dfm == 0x11 || dfm == 0x3F) { tw = (float)((ts & 0xFFFu) + 1u); th = (float)(((ts >> 12) & 0xFFFu) + 1u); }
        else { tw = (float)(1u << ((tf >> 20) & 0xFu)); th = (float)(1u << ((tf >> 24) & 0xFu)); }
        if (tw >= 8.0f && th >= 8.0f) inset_quad_uvs(dst, vert_count, 0.5f / tw, 0.5f / th);
    }
    g_bridge->vert_count += vert_count;
    record_d3d_tex(cmd, tex);
    return 0;
}

static u32 __attribute__((stdcall)) shim_D3DDrawVerticesUP(
    u32 prim, u32 vcnt, const void *vdata, u32 stride)
{
    dbg3d_entry("UP", vcnt, stride);
    {
        static const char *want = (const char *)1;
        if (want == (const char *)1) want = getenv("MKD_DUMP3D");
        if (vdata && vcnt && dbg3d_on(want)) {
            const u32 *dw = (const u32 *)vdata;
            const float *c101 = (const float *)0x002f6fb0u + 101u * 4u;
            printf("[d3dup] prim=%u n=%u stride=%u prt_vs=%08X c101=(%.3f %.3f %.3f %.3f) tf=%08X AB=%u src=%u dst=%u c0op=%u c0a1=%u c0a2=%u a0op=%u v0=",
                   prim, vcnt, stride, *(u32 *)0x0051c1d8u, c101[0], c101[1], c101[2], c101[3], *(u32 *)0x002f8020u,
                   *(u32 *)0x002f7ebcu, *(u32 *)0x002f7ec8u, *(u32 *)0x002f7eccu,
                   *(u32 *)0x002f7c00u, *(u32 *)0x002f7c08u, *(u32 *)0x002f7c0cu, *(u32 *)0x002f7c10u);
            for (u32 k = 0; k < stride / 4u && k < 12u; k++) printf("%08X ", dw[k]);
            if (*(u32 *)0x0051c1d8u) {
                const float *cc = (const float *)0x002f6fb0u;
                printf(" consts:");
                for (u32 r = 96u; r < 100u; r++) printf(" c%u=(%.4f %.4f %.4f %.4f)", r - 96u, cc[r*4], cc[r*4+1], cc[r*4+2], cc[r*4+3]);
                if (getenv("MKD_DUMP_UPVERTS")) {
                    for (u32 r = 0; r < 192u; r++) {
                        const float *q = cc + r * 4u;
                        if (q[0] != 0.0f || q[1] != 0.0f || q[2] != 0.0f || q[3] != 0.0f)
                            printf("\n    K%d=(%.6f %.6f %.6f %.6f)", (int)r - 96, q[0], q[1], q[2], q[3]);
                    }
                    const float *fv = (const float *)vdata;
                    for (u32 k = 0; k < vcnt && k < 64u; k++) printf("\n    v%u=(%.2f %.2f %.2f) uv=(%.3f %.3f)", k, fv[k*stride/4], fv[k*stride/4+1], fv[k*stride/4+2], fv[k*stride/4+3], fv[k*stride/4+4]);
                }
                for (u32 r = 100u; r < 112u; r++) printf(" c%u=(%.2f %.2f %.2f %.2f)", r - 96u, cc[r*4], cc[r*4+1], cc[r*4+2], cc[r*4+3]);
            }
            printf("\n");
        }
    }
    if (is_offscreen_rt()) { rt_note("site3", *(u32 *)0x002fa568u, 0); return 0; }
    static u32 seen_ps[16];
    static int n_seen_ps = 0;
    u32 ps_key = (prim << 16) | (stride & 0xFFFFu);
    int found = 0;
    for (int i = 0; i < n_seen_ps; i++) {
        if (seen_ps[i] == ps_key) { found = 1; break; }
    }
    if (!found && n_seen_ps < 16) {
        seen_ps[n_seen_ps++] = ps_key;
        const u32 *dw = (const u32 *)vdata;
        const float *fl = (const float *)vdata;
        printf("[recomp] DrawVerticesUP prim=%u stride=%u vcnt=%u tex=%08X\n",
               prim, stride, vcnt, *(u32 *)(0x002f8070u + 0x0f88u));
        for (u32 k = 0; k < 2 && k < vcnt; k++) {
            u32 off = (k * stride) / 4;
            printf("  v%u: f=(%.2f, %.2f, %.2f, %.2f, %.2f, %.2f) d=(%08X,%08X,%08X,%08X,%08X,%08X)\n",
                   k, fl[off], fl[off+1], fl[off+2], fl[off+3], fl[off+4], fl[off+5],
                   dw[off], dw[off+1], dw[off+2], dw[off+3], dw[off+4], dw[off+5]);
        }
    }
    if (!g_bridge || !vdata || !vcnt) return 0;
    u32 prt_vs = *(u32 *)0x0051c1d8u;
    if ((stride == 20u || (prt_vs != 0u && stride == 24u)) && !is_offscreen_rt()) {
        u32 tex = *(u32 *)(0x002f8070u + 0x0f88u);
        u32 dev = *(u32 *)0x002f8068u;
        if (dev && g_bridge->cmd3d_count < MKD_MAX_CMDS_3D && g_bridge->vert3d_count + vcnt <= MKD_MAX_VERTS_3D) {
            int allow_alpha = (*(u32 *)0x002f7ebcu != 0);
            const float *prt_col = (const float *)0x002f6fb0u + 101u * 4u;
            /* Skip completely invisible (alpha == 0) constant-color particle batches */
            if (prt_vs != 0u && stride == 20u && allow_alpha && prt_col[3] <= 0.002f &&
                *(u32 *)0x002f7ec8u != 1u) {
                return 0;
            }
            MkdDrawCmd3D *cmd = &g_bridge->cmds3d[g_bridge->cmd3d_count++];
            set_cmd_fog(cmd);
            /* RpPrtStd particles carry the full emitter*View*Proj in proj with identity view/world, so GL
             * fixed-function fog would measure distance in emitter/world units: in fogged Konquest areas
             * every blood particle came out fully fogged (blue-grey "blood").  The Xbox particle VS
             * handles fog itself; don't apply table fog to them. */
            if (prt_vs != 0u) cmd->fog_mode = 0;
            cmd->prim_type  = d3d_prim_to_rw(prim);
            cmd->first_vert = g_bridge->vert3d_count;
            cmd->vert_count = vcnt;
            cmd->first_idx  = 0;
            cmd->idx_count  = 0;
            cmd->tex_id     = tex;
            cmd->tex_off    = 0xFFFFFFFFu;
            cmd->tex_bytes  = 0;
            cmd->tex_w      = 0;
            cmd->tex_h      = 0;
            cmd->tex_fmt    = MKD_TEX_BGRA8;
            cmd->src_blend  = allow_alpha ? gl_blend_to_rw(*(u32 *)0x002f7ec8u) : 2u;
            cmd->dst_blend  = allow_alpha ? gl_blend_to_rw(*(u32 *)0x002f7eccu) : 1u;
            if (prt_vs != 0u) {
                /* 0x00254720 uploads transposed (emitter_LTM * View * Proj) into c[96..99] */
                static const float ident[16] = {
                    1.0f, 0.0f, 0.0f, 0.0f,
                    0.0f, 1.0f, 0.0f, 0.0f,
                    0.0f, 0.0f, 1.0f, 0.0f,
                    0.0f, 0.0f, 0.0f, 1.0f
                };
                const float *c96 = (const float *)0x002f6fb0u + 96u * 4u;
                for (int r = 0; r < 4; r++) {
                    for (int cl = 0; cl < 4; cl++) {
                        cmd->proj[cl * 4 + r] = c96[r * 4 + cl];
                    }
                }
                /* 0x00258D60 picks the particle VS from 5 tables by emitter flags; the one at 0x00460AB0
                 * (emitter flag +0x150 & 0x40, handle cached at +8) is a screen-space shader: vertex x/y are
                 * already pixels in the 720x480 frame and c[96..99] (camera) is not applied.  Puzzle Kombat's
                 * falling/NEXT blocks ("minigames.c-puzzle_blocks", 0x000F40E0) use it; through the camera
                 * matrix they landed behind the camera and were invisible.  Map pixels straight to clip
                 * space, in front of everything (z = near), like the Xbox did. */
                if (prt_vs == *(u32 *)0x00460ab8u) {
                    float sw = (float)(g_bridge->width ? g_bridge->width : 720u);
                    float sh = (float)(g_bridge->height ? g_bridge->height : 480u);
                    memset(cmd->proj, 0, 64);
                    cmd->proj[0]  = 2.0f / sw;  cmd->proj[12] = -1.0f;  /* x_ndc = 2x/W - 1 */
                    cmd->proj[5]  = -2.0f / sh; cmd->proj[13] = 1.0f;   /* y_ndc = 1 - 2y/H */
                    cmd->proj[14] = -1.0f;                              /* z_ndc = -1 (near) */
                    cmd->proj[15] = 1.0f;
                }
                memcpy(cmd->view,  ident, 64);
                memcpy(cmd->world, ident, 64);
            } else {
                memcpy(cmd->view,  (const void *)(dev + 0xc60u + 0u * 64u), 64);
                memcpy(cmd->proj,  (const void *)(dev + 0xc60u + 1u * 64u), 64);
                memcpy(cmd->world, (const void *)(dev + 0xc60u + 6u * 64u), 64);
            }
            const u8 *vbase = (const u8 *)vdata;
            MkdVert3D *dst = &g_bridge->verts3d[g_bridge->vert3d_count];
            if (prt_vs != 0u) {
                u32 pa = allow_alpha ? (u32)(prt_col[3] * 255.0f + 0.5f) : 0xFFu;
                if (pa > 255u) pa = 255u;
                u32 ccol = pack_rgb_clamped(pa, prt_col[0], prt_col[1], prt_col[2]);
                for (u32 i = 0; i < vcnt; i++) {
                    const u8 *vp = vbase + i * stride;
                    const float *fp = (const float *)vp;
                    dst[i].x = fp[0];
                    dst[i].y = fp[1];
                    dst[i].z = fp[2];
                    dst[i].u = fp[3];
                    dst[i].v = fp[4];
                    if (stride == 24u) {
                        u32 vc = *(const u32 *)(vp + 20u);
                        dst[i].color = allow_alpha ? vc : (0xFF000000u | (vc & 0x00FFFFFFu));
                    } else {
                        dst[i].color = ccol;
                    }
                }
            } else {
                u32 vs = *(u32 *)(0x002f8070u + 0x0794u);
                MkdWorldLights wl;
                gather_world_lights(&wl);
                for (u32 i = 0; i < vcnt; i++) {
                    decode_3d_vertex(vbase + i * stride, stride, 0, 0, vs, allow_alpha, &wl, cmd->world, &dst[i]);
                }
            }
            g_bridge->vert3d_count += vcnt;
            if (tex) {
                MkdDrawCmd tmp = {0};
                tmp.tex_off = 0xFFFFFFFFu;
                record_d3d_tex_stage(&tmp, tex, 0);
                cmd->tex_w = tmp.tex_w; cmd->tex_h = tmp.tex_h;
                cmd->tex_fmt = tmp.tex_fmt; cmd->tex_off = tmp.tex_off; cmd->tex_bytes = tmp.tex_bytes;
            }
            return 0;
        }
    }
    if (g_bridge->cmd_count >= MKD_MAX_CMDS) return 0;
    if (g_bridge->vert_count + vcnt > MKD_MAX_VERTS) return 0;

    if (stride == 28) {
        record_im2d(d3d_prim_to_rw(prim), (const MkdVert2D *)vdata, vcnt, 0, 0);
        return 0;
    }
    if (stride == 24 || stride == 48) {
        u32 tex = *(u32 *)(0x002f8070u + 0x0f88u);
        /* Skip Xbox render-target downsample/blur/frontbuffer post-process passes */
        if (tex == 0x004750ccu ||
            (prim == 9 && (stride == 48 || (tex >= 0x08000000u && tex < 0x10000000u)))) {
            return 0;
        }
        u32 lin_w = 0, lin_h = 0;
        if (tex >= 0x00010000u) {
            u32 tfmt = *(u32 *)(tex + 0x0c);
            u32 tsize = *(u32 *)(tex + 0x10);
            u32 dfmt = (tfmt >> 8) & 0xFFu;
            if (dfmt == 0x12 || dfmt == 0x1E || dfmt == 0x11) {
                lin_w = (tsize & 0xFFFu) + 1u;
                lin_h = ((tsize >> 12) & 0xFFFu) + 1u;
            }
        }
        MkdDrawCmd *cmd = &g_bridge->cmds[g_bridge->cmd_count++];
        cmd->prim_type  = d3d_prim_to_rw(prim);
        cmd->first_vert = g_bridge->vert_count;
        cmd->vert_count = vcnt;
        cmd->first_idx  = 0;
        cmd->idx_count  = 0;
        cmd->tex_id     = tex;
        cmd->tex_off    = 0xFFFFFFFFu;
        cmd->tex_bytes  = 0;
        cmd->tex_w      = 0;
        cmd->tex_h      = 0;
        cmd->tex_fmt    = MKD_TEX_BGRA8;
        cmd->src_blend  = 5; /* SRC_ALPHA */
        cmd->dst_blend  = 6; /* ONE_MINUS_SRC_ALPHA */

        const u8 *src = (const u8 *)vdata;
        MkdVert2D *dst = &g_bridge->verts[g_bridge->vert_count];
        for (u32 i = 0; i < vcnt; i++) {
            const float *f = (const float *)(src + i * stride);
            const u32 *d = (const u32 *)(src + i * stride);
            dst[i].x = f[0];
            dst[i].y = f[1];
            dst[i].z = f[2];
            if (stride == 48 || prim == 9) {
                dst[i].rhw = f[3];
                dst[i].u = f[4];
                dst[i].v = f[5];
                dst[i].color = 0xFFFFFFFFu;
            } else {
                dst[i].rhw = 1.0f;
                dst[i].u = f[3];
                dst[i].v = f[4];
                dst[i].color = d[5];
            }
            if (lin_w && lin_h) {
                dst[i].u /= (float)lin_w;
                dst[i].v /= (float)lin_h;
            }
        }
        g_bridge->vert_count += vcnt;
        record_d3d_tex(cmd, tex);
    }
    return 0;
}
static int shim_RwIm2DRenderPrimitive(u32 prim_type, const MkdVert2D *verts, u32 nverts) {
    record_im2d(prim_type, verts, nverts, 0, 0);
    return 1;
}
static int shim_RwIm2DRenderIndexedPrimitive(u32 prim_type, const MkdVert2D *verts, u32 nverts,
                                             const u16 *idxs, u32 nidxs) {
    record_im2d(prim_type, verts, nverts, idxs, nidxs);
    return 1;
}
static int shim_RwIm2DRenderTriangle(const MkdVert2D *a, const MkdVert2D *b, const MkdVert2D *c) {
    MkdVert2D tri[3] = { *a, *b, *c };
    record_im2d(3, tri, 3, 0, 0);
    return 1;
}
static u32 __attribute__((stdcall)) shim_XMountUtil(u32 clean) {
    (void)clean;
    init_save_dirs();
    printf("[recomp] XMountUtilityDrive -> OK (%s/ZDATA)\n", g_save_root);
    return 1;
}
static u32 __attribute__((stdcall)) shim_stub1(u32 a) { (void)a; return 0; }
static u32 __attribute__((stdcall)) shim_NtCreateEvent(
    u32 *h, u32 access, void *oa, u32 type, u8 init_state)
{
    (void)access; (void)oa; (void)type; (void)init_state;
    if (h) *h = 0x3001;
    return 0;
}
static u32 __attribute__((stdcall)) shim_NtClearEvent(u32 h) { (void)h; return 0; }
static u32 __attribute__((stdcall)) shim_NtSetEvent(u32 h, u32 *prev) {
    (void)h; if (prev) *prev = 0; return 0;
}
static u32 __attribute__((stdcall)) shim_NtWaitSingle(u32 h, u8 alert, void *to) {
    (void)h; (void)alert; (void)to; return 0;
}
static u8 g_thread_kobj[64][0x200];

/* Thread objects: XAPI reads KTHREAD-ish fields from these, e.g. GetExitCodeThread() uses
 * +0x04 (non-zero = terminated) and +0x120 (exit status). CreateThread hands out 0x4001 + tid. */
static void mark_thread_exited(u32 tid, u32 status) {
    u8 *ko = g_thread_kobj[tid & 63u];
    *(u32 *)(ko + 0x120) = status;
    __sync_synchronize();
    ko[4] = 1;
}
static u32 __attribute__((stdcall)) shim_ObRefByHandle(u32 h, void *type, void **obj) {
    (void)type;
    u32 idx = 0u;
    if (h >= 0x5000u) idx = (h - 0x5000u) & 63u;
    else if (h > 0x4001u && h < 0x4001u + 0x1000u) idx = (h - 0x4001u) & 63u; /* CreateThread handle */
    if (obj) *obj = g_thread_kobj[idx];
    return 0;
}
static i32 __attribute__((stdcall)) shim_KeSetBasePrio(void *th, i32 inc) {
    (void)th; (void)inc; return 0;
}
static u32 __attribute__((stdcall)) shim_MmQueryStats(u32 *stats) {
    if (stats) {
        memset(stats, 0, 36);
        stats[0] = 36;    /* Length */
        stats[1] = 16384; /* TotalPhysicalPages (64MB) */
        stats[2] = 8192;  /* AvailablePages */
    }
    return 0;
}
static u32 __attribute__((stdcall)) shim_PhyInit(u32 force, void *param) {
    (void)force; (void)param; return 0;
}
static u32 __attribute__((stdcall)) shim_PhyGetLink(u32 update) {
    (void)update; return 0; /* no Ethernet link */
}
static void __attribute__((stdcall)) shim_KeStall(u32 us) { (void)us; }

/* Authentic SHA-1 + HMAC-SHA1 for Xbox save game signatures (XCalculateSignature*) */
typedef struct {
    u32 state[5];
    u32 count[2];
    u8  buf[64];
} XboxSha1Ctx;

static u32 sha1_rol(u32 v, int b) { return (v << b) | (v >> (32 - b)); }

static void sha1_block(u32 st[5], const u8 blk[64]) {
    u32 w[80];
    for (int i = 0; i < 16; i++) {
        w[i] = ((u32)blk[i * 4 + 0] << 24) | ((u32)blk[i * 4 + 1] << 16)
             | ((u32)blk[i * 4 + 2] << 8)  |  (u32)blk[i * 4 + 3];
    }
    for (int i = 16; i < 80; i++) {
        w[i] = sha1_rol(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
    }
    u32 a = st[0], b = st[1], c = st[2], d = st[3], e = st[4];
    for (int i = 0; i < 80; i++) {
        u32 f, k;
        if (i < 20)      { f = (b & c) | ((~b) & d); k = 0x5A827999u; }
        else if (i < 40) { f = b ^ c ^ d;            k = 0x6ED9EBA1u; }
        else if (i < 60) { f = (b & c) | (b & d) | (c & d); k = 0x8F1BBCDCu; }
        else             { f = b ^ c ^ d;            k = 0xCA62C1D6u; }
        u32 tmp = sha1_rol(a, 5) + f + e + k + w[i];
        e = d; d = c; c = sha1_rol(b, 30); b = a; a = tmp;
    }
    st[0] += a; st[1] += b; st[2] += c; st[3] += d; st[4] += e;
}

static void __attribute__((stdcall)) shim_XcSHAInit(void *pctx) {
    if (getenv("MKD_DBG_SIG")) printf("[sig] XcSHAInit ret %08X\n", (u32)__builtin_return_address(0));
    XboxSha1Ctx *c = (XboxSha1Ctx *)pctx;
    if (!c) return;
    c->state[0] = 0x67452301u;
    c->state[1] = 0xEFCDAB89u;
    c->state[2] = 0x98BADCFEu;
    c->state[3] = 0x10325476u;
    c->state[4] = 0xC3D2E1F0u;
    c->count[0] = 0;
    c->count[1] = 0;
}
static void __attribute__((stdcall)) shim_XcSHAUpdate(void *pctx, const void *in, u32 len) {
    XboxSha1Ctx *c = (XboxSha1Ctx *)pctx;
    if (!c || !in || !len) return;
    if (getenv("MKD_DBG_SIG") && len >= 16u) {
        char h[80]; u32 n = 0;
        for (u32 i = 0; i < 20u && i < len; i++) { u8 v = ((const u8 *)in)[i] ^ (len == 64u || len == 84u ? 0x36u : 0u);
            h[n++] = "0123456789abcdef"[v >> 4]; h[n++] = "0123456789abcdef"[v & 15]; }
        h[n] = 0;
        printf("[sig] XcSHAUpdate len %u first %s ret %08X\n", len, h, (u32)__builtin_return_address(0));
    }
    const u8 *data = (const u8 *)in;
    u32 idx = (c->count[0] >> 3) & 63u;
    u32 bits = len << 3;
    c->count[0] += bits;
    if (c->count[0] < bits) c->count[1]++;
    c->count[1] += (len >> 29);
    u32 i = 0;
    if (idx + len >= 64u) {
        u32 first = 64u - idx;
        memcpy(c->buf + idx, data, first);
        sha1_block(c->state, c->buf);
        for (i = first; i + 64u <= len; i += 64u) sha1_block(c->state, data + i);
        idx = 0;
    }
    if (i < len) memcpy(c->buf + idx, data + i, len - i);
}
static void __attribute__((stdcall)) shim_XcSHAFinal(void *pctx, void *out) {
    XboxSha1Ctx *c = (XboxSha1Ctx *)pctx;
    if (!c || !out) return;
    u8 bits[8];
    for (int i = 0; i < 4; i++) {
        bits[i]     = (u8)(c->count[1] >> (24 - i * 8));
        bits[4 + i] = (u8)(c->count[0] >> (24 - i * 8));
    }
    u8 pad = 0x80u, zero = 0u;
    shim_XcSHAUpdate(c, &pad, 1);
    while (((c->count[0] >> 3) & 63u) != 56u) shim_XcSHAUpdate(c, &zero, 1);
    shim_XcSHAUpdate(c, bits, 8);
    u8 *dg = (u8 *)out;
    for (int i = 0; i < 5; i++) {
        dg[i * 4 + 0] = (u8)(c->state[i] >> 24);
        dg[i * 4 + 1] = (u8)(c->state[i] >> 16);
        dg[i * 4 + 2] = (u8)(c->state[i] >> 8);
        dg[i * 4 + 3] = (u8)(c->state[i]);
    }
}
static void __attribute__((stdcall)) shim_XcRC4Key(void *ctx, u32 len, const void *key) {
    (void)ctx; (void)len; (void)key;
}
static void __attribute__((stdcall)) shim_XcRC4Crypt(void *ctx, u32 len, void *buf) {
    (void)ctx; (void)len; (void)buf;
}
static void __attribute__((stdcall)) shim_XcDESKeyParity(u8 *key, u32 len) {
    (void)key; (void)len;
}
static void __attribute__((stdcall)) shim_XcHMAC(
    const void *k, u32 kl, const void *i1, u32 i1l, const void *i2, u32 i2l, void *out)
{
    if (!out) return;
    if (getenv("MKD_DBG_SIG")) {     /* test aid: log save-signature HMACs (key, input sizes) */
        char h[80]; u32 n = 0;
        for (u32 i = 0; i < kl && i < 32u && k; i++) { u8 v = ((const u8 *)k)[i]; h[n++] = "0123456789abcdef"[v >> 4]; h[n++] = "0123456789abcdef"[v & 15]; }
        h[n] = 0;
        printf("[sig] XcHMAC key(%u)=%s in1 %u in2 %u ret %08X\n", kl, h, i1l, i2l, (u32)__builtin_return_address(0));
    }
    u8 kpad[64], ipad[64], opad[64], inner[20];
    memset(kpad, 0, 64);
    if (k && kl) memcpy(kpad, k, (kl > 64u) ? 64u : kl);
    for (int i = 0; i < 64; i++) {
        ipad[i] = kpad[i] ^ 0x36u;
        opad[i] = kpad[i] ^ 0x5Cu;
    }
    XboxSha1Ctx ctx;
    shim_XcSHAInit(&ctx);
    shim_XcSHAUpdate(&ctx, ipad, 64);
    if (i1 && i1l) shim_XcSHAUpdate(&ctx, i1, i1l);
    if (i2 && i2l) shim_XcSHAUpdate(&ctx, i2, i2l);
    shim_XcSHAFinal(&ctx, inner);

    shim_XcSHAInit(&ctx);
    shim_XcSHAUpdate(&ctx, opad, 64);
    shim_XcSHAUpdate(&ctx, inner, 20);
    shim_XcSHAFinal(&ctx, out);
}

static u8 g_xbox_hd_key[16] = {
    0x4Du, 0x4Bu, 0x44u, 0x35u, 0x37u, 0x30u, 0x30u, 0x31u,
    0x39u, 0x48u, 0x44u, 0x4Bu, 0x45u, 0x59u, 0x01u, 0x02u
};
static u8 g_xbox_sig_key[16] = {
    0xA5u, 0x5Au, 0x4Du, 0x57u, 0x00u, 0x19u, 0x33u, 0xCCu,
    0x96u, 0x69u, 0xF0u, 0x0Fu, 0x12u, 0x34u, 0x56u, 0x78u
};
static u8 g_xbox_alt_sig_keys[16][16];
static u32 g_hal_disk_cache_count = 3;
static u32 g_smc_video_mode = 1;

static u64 u64_div32(u64 num, u32 den, u32 *rem_out) {
    u64 q = 0, r = 0;
    for (int i = 63; i >= 0; i--) {
        r = (r << 1) | ((num >> i) & 1ULL);
        if (r >= den) { r -= den; q |= (1ULL << i); }
    }
    if (rem_out) *rem_out = (u32)r;
    return q;
}

static void __attribute__((stdcall)) shim_RtlTimeToTimeFields(const u64 *time, u16 *tf) {
    if (!tf) return;
    memset(tf, 0, 16);
    u64 t = time ? *time : 130000000000000000ULL;
    u32 rem = 0;
    u64 total_ms  = u64_div32(t, 10000u, 0);
    u64 total_sec = u64_div32(total_ms, 1000u, &rem); tf[6] = (u16)rem;
    u64 total_min = u64_div32(total_sec, 60u, &rem);  tf[5] = (u16)rem;
    u64 total_hr  = u64_div32(total_min, 60u, &rem);  tf[4] = (u16)rem;
    u64 days64    = u64_div32(total_hr, 24u, &rem);   tf[3] = (u16)rem;
    u32 days      = (u32)days64;
    tf[7] = (u16)((days + 1u) % 7u);
    /* Civil date from days since 1601-01-01 */
    i32 z = (i32)days - 134774 + 719468;
    i32 era = (z >= 0 ? z : z - 146096) / 146097;
    u32 doe = (u32)(z - era * 146097);
    u32 yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    i32 y = (i32)yoe + era * 400;
    u32 doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    u32 mp = (5 * doy + 2) / 153;
    u32 d = doy - (153 * mp + 2) / 5 + 1;
    u32 m = mp < 10 ? mp + 3 : mp - 9;
    if (m <= 2) y += 1;
    tf[0] = (u16)(y > 1601 ? y : 2026);
    tf[1] = (u16)m;
    tf[2] = (u16)d;
}

static u8 __attribute__((stdcall)) shim_RtlTimeFieldsToTime(const u16 *tf, u64 *time) {
    if (!tf || !time) return 0;
    i32 y = (i32)tf[0];
    u32 m = (u32)tf[1];
    u32 d = (u32)tf[2];
    if (m < 1 || m > 12 || d < 1 || d > 31) return 0;
    y -= (m <= 2);
    i32 era = (y >= 0 ? y : y - 399) / 400;
    u32 yoe = (u32)(y - era * 400);
    u32 doy = (153 * (m > 2 ? m - 3 : m + 9) + 2) / 5 + d - 1;
    u32 doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    i32 days_1970 = era * 146097 + (i32)doe - 719468;
    i32 days_1601 = days_1970 + 134774;
    if (days_1601 < 0) days_1601 = 0;
    u64 secs = (u64)days_1601 * 86400ULL + (u64)tf[3] * 3600ULL + (u64)tf[4] * 60ULL + (u64)tf[5];
    *time = secs * 10000000ULL + (u64)tf[6] * 10000ULL;
    return 1;
}

static u32 __attribute__((stdcall)) shim_NtResumeThread(u32 h, u32 *prev) {
    (void)h; if (prev) *prev = 1; return 0;
}
static void __attribute__((fastcall)) shim_ObfDeref(void *obj) { (void)obj; }
static u32 __attribute__((stdcall)) shim_NtWaitSingleEx(u32 h, u32 mode, u8 alert, void *to) {
    (void)h; (void)mode; (void)alert; (void)to; return 0;
}
static void * __attribute__((stdcall)) shim_AvGetSavedData(void) { return 0; }
static u32 __attribute__((stdcall)) shim_AvSendTV_wrap(void *reg, u32 opt, u32 param, u32 *res) {
    printf("[recomp] AvSendTVEncoderOption(opt=%u, param=%x) from %08X\n",
           opt, param, (u32)__builtin_return_address(0));
    (void)reg;
    if (res) *res = (opt == 6) ? 0x00400101u : 0; /* 0x01 = HDTV (supports 480p/widescreen) */
    return 0;
}
static u32 __attribute__((stdcall)) shim_AvSetDisplayMode(
    void *reg, u32 step, u32 mode, u32 fmt, u32 pitch, u32 fb)
{
    (void)reg; (void)step; (void)mode; (void)fmt; (void)pitch; (void)fb;
    return 0;
}
static void __attribute__((stdcall)) shim_AvSetSavedData(void *p) { (void)p; }
static u32 __attribute__((stdcall)) shim_XeSection(u32 *sec) {
    if (sec) sec[6]++; /* SectionReferenceCount */
    return 0;
}

static u32 __attribute__((stdcall)) shim_IoCreateSymLink(XBOX_ANSI_STR *sym, XBOX_ANSI_STR *tgt) {
    init_save_dirs();
    char sbuf[64], tbuf[256];
    u32 sl = (sym && sym->buf) ? sym->len : 0;
    u32 tl = (tgt && tgt->buf) ? tgt->len : 0;
    if (sl >= sizeof(sbuf)) sl = sizeof(sbuf) - 1;
    if (tl >= sizeof(tbuf)) tl = sizeof(tbuf) - 1;
    if (sl) memcpy(sbuf, sym->buf, sl);
    sbuf[sl] = 0;
    if (tl) memcpy(tbuf, tgt->buf, tl);
    tbuf[tl] = 0;
    if (sl) set_xbox_symlink(sbuf, tbuf);
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtOpenSymLink(u32 *h, XBOX_OBJ_ATTR *oa) {
    init_save_dirs();
    char sbuf[64];
    const XBOX_ANSI_STR *s = oa ? oa->obj_name : 0;
    u32 sl = (s && s->buf) ? s->len : 0;
    if (sl >= sizeof(sbuf)) sl = sizeof(sbuf) - 1;
    if (sl) memcpy(sbuf, s->buf, sl);
    sbuf[sl] = 0;
    while (sl > 2 && (sbuf[sl - 1] == '\\' || sbuf[sl - 1] == '/')) sbuf[--sl] = 0;

    char full[72];
    if (oa && oa->root_dir == 0xFFFFFFFDu && sbuf[0] != '\\') {
        full[0] = '\\'; full[1] = '?'; full[2] = '?'; full[3] = '\\';
        str_copy_lim(full + 4, sizeof(full) - 4, sbuf);
    } else {
        str_copy_lim(full, sizeof(full), sbuf);
    }
    for (int i = 0; i < 16; i++) {
        if (g_symlinks[i].active && strcasecmp(g_symlinks[i].sym, full) == 0) {
            if (h) *h = (u32)(0x2000 + i);
            return 0;
        }
    }
    return 0xC0000034u; /* STATUS_OBJECT_NAME_NOT_FOUND */
}

static u32 __attribute__((stdcall)) shim_NtQuerySymLink(u32 h, XBOX_ANSI_STR *target, u32 *ret_len) {
    const char *dev = "\\Device\\CdRom0";
    if (h >= 0x2000u && h < 0x2010u && g_symlinks[h - 0x2000u].active) {
        dev = g_symlinks[h - 0x2000u].tgt;
    }
    u32 dlen = 0;
    while (dev[dlen]) dlen++;
    if (ret_len) *ret_len = dlen + 1;
    if (target && target->buf) {
        if (target->max_len < dlen) return 0xC0000023u; /* STATUS_BUFFER_TOO_SMALL */
        memcpy((void *)target->buf, dev, dlen);
        if (target->max_len > dlen) ((char *)target->buf)[dlen] = 0;
        target->len = (u16)dlen;
    }
    return 0;
}
static XBOX_ANSI_STR g_xe_image_name = { 26, 27, "\\Device\\CdRom0\\default.xbe" };
static u32 __attribute__((stdcall)) shim_IoDeleteSymLink(XBOX_ANSI_STR *sym) {
    if (!sym || !sym->buf) return 0;
    char sbuf[64];
    u32 sl = sym->len < sizeof(sbuf) - 1 ? sym->len : sizeof(sbuf) - 1;
    memcpy(sbuf, sym->buf, sl);
    sbuf[sl] = 0;
    for (int i = 0; i < 16; i++) {
        if (g_symlinks[i].active && strcasecmp(g_symlinks[i].sym, sbuf) == 0) {
            /* Keep core D:/T:/U:/Z: drives mounted */
            if (strcasecmp(sbuf, "\\??\\D:") != 0 && strcasecmp(sbuf, "\\??\\T:") != 0 &&
                strcasecmp(sbuf, "\\??\\U:") != 0 && strcasecmp(sbuf, "\\??\\Z:") != 0) {
                g_symlinks[i].active = 0;
            }
        }
    }
    return 0;
}

static void register_xbox_fd(int fd, const char *path, int is_save, int is_dir, int del_close) {
    if (fd >= 0 && fd < MAX_XBOX_FDS) {
        if (g_handles[fd].dirp) { closedir(g_handles[fd].dirp); g_handles[fd].dirp = 0; }
        memset(&g_handles[fd], 0, sizeof(g_handles[fd]));
        g_handles[fd].open = 1;
        g_handles[fd].is_save = (u8)is_save;
        g_handles[fd].is_dir = (u8)is_dir;
        g_handles[fd].delete_on_close = (u8)del_close;
        str_copy_lim(g_handles[fd].path, sizeof(g_handles[fd].path), path);
        {   /* MKD_FILE_LOG=1: print every file the game opens (finds files to replace in mods) */
            static int flog = -1;
            if (flog < 0) flog = getenv("MKD_FILE_LOG") ? 1 : 0;
            if (flog && !is_dir) printf("[file] %s%s\n", path, is_save ? " (save)" : "");
        }
        if (!is_dir) br_note_file(path);
    }
}

static u32 __attribute__((stdcall)) shim_NtCreateFile(
    u32 *handle, u32 desired_access, XBOX_OBJ_ATTR *oa, XBOX_IO_STATUS *iosb,
    void *alloc_sz, u32 attrs, u32 share, u32 disp, u32 opts)
{
    (void)alloc_sz; (void)attrs; (void)share;
    char path[512];
    int is_save = 0;
    if (translate_obj_path(oa, path, sizeof(path), &is_save) != 0 || !path[0]) {
        if (iosb) { iosb->status = 0xC000003Au; iosb->info = 0; }
        return 0xC000003Au; /* STATUS_OBJECT_PATH_NOT_FOUND */
    }

    u64 st_sz = 0;
    int st_isdir = 0;
    int exists = (host_stat_path(path, &st_sz, &st_isdir, 0) == 0);
    int want_dir = (opts & 0x01u) ? 1 : 0;      /* FILE_DIRECTORY_FILE */
    int want_nondir = (opts & 0x40u) ? 1 : 0;   /* FILE_NON_DIRECTORY_FILE */
    int del_close = (opts & 0x1000u) ? 1 : 0;   /* FILE_DELETE_ON_CLOSE */

    if (exists) {
        if (want_dir && !st_isdir) {
            if (iosb) { iosb->status = 0xC0000103u; iosb->info = 0; }
            return 0xC0000103u; /* STATUS_NOT_A_DIRECTORY */
        }
        if (want_nondir && st_isdir) {
            if (iosb) { iosb->status = 0xC00000BAu; iosb->info = 0; }
            return 0xC00000BAu; /* STATUS_FILE_IS_A_DIRECTORY */
        }
        if (disp == 2u /* FILE_CREATE */) {
            if (iosb) { iosb->status = 0xC0000035u; iosb->info = 0; }
            return 0xC0000035u; /* STATUS_OBJECT_NAME_COLLISION */
        }
    } else {
        if (disp == 1u /* FILE_OPEN */ || disp == 4u /* FILE_OVERWRITE */) {
            /* Check if parent directory exists */
            char parent[512];
            str_copy_lim(parent, sizeof(parent), path);
            int lsl = -1;
            for (int i = 0; parent[i]; i++) if (parent[i] == '/') lsl = i;
            u32 err = 0xC0000034u; /* STATUS_OBJECT_NAME_NOT_FOUND */
            if (lsl > 0) {
                parent[lsl] = 0;
                int pdir = 0;
                if (host_stat_path(parent, 0, &pdir, 0) != 0 || !pdir) err = 0xC000003Au;
            }
            if (iosb) { iosb->status = err; iosb->info = 0; }
            return err;
        }
        if (!is_save) {
            if (iosb) { iosb->status = 0xC0000022u; iosb->info = 0; }
            return 0xC0000022u; /* STATUS_ACCESS_DENIED on read-only CdRom0 */
        }
    }

    /* Ensure parent directories exist when creating inside save/ */
    if (!exists && is_save) {
        char parent[512];
        str_copy_lim(parent, sizeof(parent), path);
        int lsl = -1;
        for (int i = 0; parent[i]; i++) if (parent[i] == '/') lsl = i;
        if (lsl > 0) {
            parent[lsl] = 0;
            host_mkdir_p(parent);
        }
    }

    int fd = -1;
    u32 info_code = exists ? 1u : 2u; /* FILE_OPENED (1) vs FILE_CREATED (2) */

    if (want_dir || (exists && st_isdir)) {
        if (!exists) {
            if (syscall(39 /* SYS_mkdir */, path, 0755) != 0 && access(path, 0) != 0) {
                if (iosb) { iosb->status = 0xC000003Au; iosb->info = 0; }
                return 0xC000003Au;
            }
            info_code = 2u;
        }
        fd = open(path, 0 /* O_RDONLY */);
        st_isdir = 1;
    } else {
        int flags = 0; /* O_RDONLY */
        if (is_save && (!exists || disp == 0u || disp == 4u || disp == 5u || (desired_access & 0x40020116u))) {
            flags = 2; /* O_RDWR */
            if (!exists || disp == 0u || disp == 2u || disp == 3u || disp == 5u) flags |= 0100; /* O_CREAT */
            if (exists && (disp == 0u || disp == 4u || disp == 5u)) {
                flags |= 01000; /* O_TRUNC */
                info_code = (disp == 0u) ? 0u : 3u; /* FILE_SUPERSEDED (0) / FILE_OVERWRITTEN (3) */
            }
        }
        fd = open(path, flags, 0644);
        if (fd < 0 && exists && flags != 0) fd = open(path, 0);
    }

    if (fd < 0) {
        if (iosb) { iosb->status = 0xC0000034u; iosb->info = 0; }
        return 0xC0000034u;
    }

    register_xbox_fd(fd, path, is_save, st_isdir, del_close);
    if (handle) *handle = (u32)(fd + 0x1000);
    if (iosb) { iosb->status = 0; iosb->info = info_code; }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtOpenFile(
    u32 *handle, u32 desired_access, XBOX_OBJ_ATTR *oa, XBOX_IO_STATUS *iosb, u32 share, u32 opts)
{
    return shim_NtCreateFile(handle, desired_access, oa, iosb, 0, 0, share, 1u /* FILE_OPEN */, opts);
}

static u32 __attribute__((stdcall)) shim_NtDeleteFile(XBOX_OBJ_ATTR *oa) {
    char path[512];
    int is_save = 0;
    if (translate_obj_path(oa, path, sizeof(path), &is_save) != 0 || !path[0]) return 0xC0000034u;
    if (!is_save) return 0xC0000022u;
    int is_dir = 0;
    if (host_stat_path(path, 0, &is_dir, 0) != 0) return 0xC0000034u;
    long r = is_dir ? syscall(40 /* SYS_rmdir */, path) : syscall(10 /* SYS_unlink */, path);
    return (r == 0) ? 0u : 0xC0000101u;
}

static u32 __attribute__((stdcall)) shim_NtFlushBuffersFile(u32 handle, XBOX_IO_STATUS *iosb) {
    (void)handle;
    if (iosb) { iosb->status = 0; iosb->info = 0; }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtDuplicateObject(u32 src_h, u32 *tgt_h, u32 opts) {
    (void)opts;
    if (src_h >= 0x1000u && src_h < 0x1000u + MAX_XBOX_FDS) {
        int sfd = (int)(src_h - 0x1000u);
        int dfd = (int)syscall(41 /* SYS_dup */, sfd);
        if (dfd >= 0 && dfd < MAX_XBOX_FDS) {
            register_xbox_fd(dfd, g_handles[sfd].path, g_handles[sfd].is_save, g_handles[sfd].is_dir, 0);
            if (tgt_h) *tgt_h = (u32)(dfd + 0x1000);
            return 0;
        }
    }
    if (tgt_h) *tgt_h = src_h;
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtFreeVirt(void **base, u32 *sz, u32 type) {
    (void)base; (void)sz; (void)type;
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtFsControlFile(
    u32 h, u32 ev, void *apc, void *apc_ctx, XBOX_IO_STATUS *iosb,
    u32 ctl, void *in_b, u32 in_l, void *out_b, u32 out_l)
{
    (void)h; (void)ev; (void)apc; (void)apc_ctx; (void)ctl; (void)in_b; (void)in_l;
    if (out_b && out_l) memset(out_b, 0, out_l);
    if (iosb) { iosb->status = 0; iosb->info = 0; }
    return 0;
}

static void __attribute__((stdcall)) shim_NtUserIoApcDispatcher(
    void *apc_ctx, XBOX_IO_STATUS *iosb, u32 reserved)
{
    (void)reserved;
    if (apc_ctx) {
        typedef void (__attribute__((stdcall)) *comp_fn)(u32, u32, void *);
        ((comp_fn)apc_ctx)(iosb ? iosb->status : 0, iosb ? iosb->info : 0, iosb);
    }
}
static u32 __attribute__((stdcall)) shim_NtReadFile(
    u32 handle, u32 ev, void *apc, void *apc_ctx, XBOX_IO_STATUS *iosb,
    void *buf, u32 len, u64 *byte_off)
{
    int fd = (int)handle - 0x1000;
    if (fd < 0) return 0xC0000008u;
    if (byte_off && *byte_off != (u64)-1LL && *byte_off != (u64)-2LL) {
        lseek(fd, (long)*byte_off, 0);
    }
    u64 t_rd0 = shim_KeQueryPerf();
    int r = read(fd, buf, len);
    g_io_us += shim_KeQueryPerf() - t_rd0;
    g_io_calls++;
    if (r > 0) g_io_bytes += (u32)r;
    if (r < 0) return 0xC0000001u;
    if (iosb) { iosb->status = 0; iosb->info = (u32)r; }
    if (ev) shim_NtSetEvent(ev, 0);
    if (apc) {
        typedef void (__attribute__((stdcall)) *apc_fn)(void *, XBOX_IO_STATUS *, u32);
        ((apc_fn)apc)(apc_ctx, iosb, 0);
    }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtWriteFile(
    u32 handle, u32 ev, void *apc, void *apc_ctx, XBOX_IO_STATUS *iosb,
    const void *buf, u32 len, u64 *byte_off)
{
    int fd = (int)handle - 0x1000;
    if (fd < 0) return 0xC0000008u;
    if (byte_off && *byte_off != (u64)-1LL && *byte_off != (u64)-2LL) {
        lseek(fd, (long)*byte_off, 0);
    }
    extern int write(int, const void *, u32);
    int w = write(fd, buf, len);
    if (w < 0) return 0xC0000001u;
    if (iosb) { iosb->status = 0; iosb->info = (u32)w; }
    if (ev) shim_NtSetEvent(ev, 0);
    if (apc) {
        typedef void (__attribute__((stdcall)) *apc_fn)(void *, XBOX_IO_STATUS *, u32);
        ((apc_fn)apc)(apc_ctx, iosb, 0);
    }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtQueryInfoFile(
    u32 handle, XBOX_IO_STATUS *iosb, void *info, u32 len, u32 cls)
{
    int fd = (int)handle - 0x1000;
    if (fd < 0 || fd >= MAX_XBOX_FDS || !g_handles[fd].open) return 0xC0000008u;
    if (info && len) memset(info, 0, len);

    u64 sz = 0, ft = 130000000000000000ULL;
    int is_dir = g_handles[fd].is_dir;
    if (host_stat_path(g_handles[fd].path, &sz, &is_dir, &ft) != 0 && !is_dir) {
        long cur = lseek(fd, 0, 1);
        long end = lseek(fd, 0, 2);
        if (cur >= 0) lseek(fd, cur, 0);
        if (end > 0) sz = (u64)end;
    }
    u64 alloc = is_dir ? 0ULL : ((sz + 0x3FFFull) & ~0x3FFFull);
    u32 fattr = is_dir ? 0x10u : (g_handles[fd].is_save ? 0x20u : 0x80u);

    if (info && cls == 4 && len >= 40) { /* FileBasicInformation */
        *(u64 *)((u8 *)info + 0)  = ft;
        *(u64 *)((u8 *)info + 8)  = ft;
        *(u64 *)((u8 *)info + 16) = ft;
        *(u64 *)((u8 *)info + 24) = ft;
        *(u32 *)((u8 *)info + 32) = fattr;
    } else if (info && cls == 5 && len >= 24) { /* FileStandardInformation */
        *(u64 *)((u8 *)info + 0)  = alloc;
        *(u64 *)((u8 *)info + 8)  = sz;
        *(u32 *)((u8 *)info + 16) = 1u;
        *((u8 *)info + 20)        = g_handles[fd].delete_on_close;
        *((u8 *)info + 21)        = (u8)is_dir;
    } else if (info && cls == 6 && len >= 8) { /* FileInternalInformation */
        *(u64 *)((u8 *)info + 0)  = (u64)(u32)(fd + 1);
    } else if (info && cls == 14 && len >= 8) { /* FilePositionInformation */
        long cur = is_dir ? 0 : lseek(fd, 0, 1);
        *(u64 *)((u8 *)info + 0)  = (cur >= 0) ? (u64)cur : 0ULL;
    } else if (info && cls == 34 && len >= 56) { /* FileNetworkOpenInformation */
        *(u64 *)((u8 *)info + 0)  = ft;
        *(u64 *)((u8 *)info + 8)  = ft;
        *(u64 *)((u8 *)info + 16) = ft;
        *(u64 *)((u8 *)info + 24) = ft;
        *(u64 *)((u8 *)info + 32) = alloc;
        *(u64 *)((u8 *)info + 40) = sz;
        *(u32 *)((u8 *)info + 48) = fattr;
    } else if (info && cls == 35 && len >= 8) { /* FileAttributeTagInformation */
        *(u32 *)((u8 *)info + 0)  = fattr;
    }
    if (iosb) { iosb->status = 0; iosb->info = len; }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtSetInfoFile(
    u32 handle, XBOX_IO_STATUS *iosb, void *info, u32 len, u32 cls)
{
    int fd = (int)handle - 0x1000;
    if (fd < 0 || fd >= MAX_XBOX_FDS || !g_handles[fd].open) return 0xC0000008u;

    if (info && cls == 13 && len >= 1) { /* FileDispositionInformation */
        if (!g_handles[fd].is_save) return 0xC0000022u;
        g_handles[fd].delete_on_close = (*(u8 *)info) ? 1u : 0u;
    } else if (info && cls == 14 && len >= 8) { /* FilePositionInformation */
        lseek(fd, (long)*(u64 *)info, 0);
    } else if (info && cls == 20 && len >= 8) { /* FileEndOfFileInformation */
        if (g_handles[fd].is_save) ftruncate(fd, (long)*(u64 *)info);
    } else if (info && cls == 10 && len >= 12) { /* FileRenameInformation */
        if (!g_handles[fd].is_save) return 0xC0000022u;
        u8 replace = *(u8 *)info;
        u32 root_h = *(u32 *)((u8 *)info + 4);
        XBOX_ANSI_STR *ns = (XBOX_ANSI_STR *)((u8 *)info + 8);
        XBOX_OBJ_ATTR dst_oa = { root_h, ns, 0x40u };
        char dst_path[512];
        int dst_save = 0;
        if (translate_obj_path(&dst_oa, dst_path, sizeof(dst_path), &dst_save) == 0 && dst_save) {
            if (!replace && access(dst_path, 0) == 0) return 0xC0000035u;
            if (syscall(38 /* SYS_rename */, g_handles[fd].path, dst_path) == 0) {
                str_copy_lim(g_handles[fd].path, sizeof(g_handles[fd].path), dst_path);
            }
        }
    }
    if (iosb) { iosb->status = 0; iosb->info = 0; }
    return 0;
}

static int xbox_wildcard_match(const char *pat, const char *str) {
    if (!pat || !pat[0] || (pat[0] == '*' && pat[1] == 0) ||
        (pat[0] == '*' && pat[1] == '.' && pat[2] == '*' && pat[3] == 0)) {
        return 1;
    }
    while (*pat) {
        if (*pat == '*' || *pat == '<') {
            while (*pat == '*' || *pat == '<') pat++;
            if (!*pat) return 1;
            while (*str) {
                if (xbox_wildcard_match(pat, str)) return 1;
                str++;
            }
            return 0;
        }
        if (*pat == '?' || *pat == '>') {
            if (!*str) return 0;
            pat++; str++;
        } else if (*pat == '"') {
            if (*str == '.') { pat++; str++; }
            else if (!*str) { pat++; }
            else return 0;
        } else {
            if (tolower_c((u8)*pat) != tolower_c((u8)*str)) return 0;
            pat++; str++;
        }
    }
    return *str == 0;
}

static u32 __attribute__((stdcall)) shim_NtQueryDirectoryFile(
    u32 handle, u32 evt, void *apc, void *apc_ctx, XBOX_IO_STATUS *iosb,
    void *info, u32 len, u32 cls, XBOX_ANSI_STR *mask, u32 restart)
{
    (void)apc; (void)apc_ctx; (void)cls;
    int fd = (int)handle - 0x1000;
    if (fd < 0 || fd >= MAX_XBOX_FDS || !g_handles[fd].open) {
        if (iosb) { iosb->status = 0xC0000008u; iosb->info = 0; }
        return 0xC0000008u;
    }
    XboxHandleInfo *hi = &g_handles[fd];
    int first_query = (!hi->dirp || restart) ? 1 : 0;

    if (restart && hi->dirp) {
        closedir(hi->dirp);
        hi->dirp = 0;
        hi->dir_has_returned = 0;
    }
    if (mask && mask->buf && mask->len > 0) {
        u32 ml = mask->len < sizeof(hi->dir_mask) - 1 ? mask->len : sizeof(hi->dir_mask) - 1;
        memcpy(hi->dir_mask, mask->buf, ml);
        hi->dir_mask[ml] = 0;
    } else if (first_query && mask && mask->len == 0) {
        hi->dir_mask[0] = 0;
    }
    if (!hi->dirp) {
        hi->dirp = opendir(hi->path);
        if (!hi->dirp) {
            if (iosb) { iosb->status = 0xC000000Fu; iosb->info = 0; }
            return 0xC000000Fu;
        }
    }

    u8 *ent;
    while ((ent = (u8 *)readdir(hi->dirp)) != 0) {
        const char *name = (const char *)(ent + 11);
        if (name[0] == '.' && (name[1] == 0 || (name[1] == '.' && name[2] == 0))) continue;
        if (!xbox_wildcard_match(hi->dir_mask, name)) continue;

        u32 nlen = 0;
        while (name[nlen]) nlen++;
        if (!info || len < 64u + nlen) {
            if (iosb) { iosb->status = 0x80000005u; iosb->info = 0; }
            return 0x80000005u; /* STATUS_BUFFER_OVERFLOW */
        }

        char full[512];
        u32 bi = 0;
        while (hi->path[bi] && bi + 2 < sizeof(full)) { full[bi] = hi->path[bi]; bi++; }
        full[bi++] = '/';
        for (u32 j = 0; j < nlen && bi + 1 < sizeof(full); j++) full[bi++] = name[j];
        full[bi] = 0;

        u64 fsz = 0, fft = 130000000000000000ULL;
        int fisdir = 0;
        host_stat_path(full, &fsz, &fisdir, &fft);
        u64 falloc = fisdir ? 0ULL : ((fsz + 0x3FFFull) & ~0x3FFFull);
        u32 fattr = fisdir ? 0x10u : (hi->is_save ? 0x20u : 0x80u);

        memset(info, 0, 64u + nlen);
        *(u32 *)((u8 *)info + 0x00) = 0u; /* NextEntryOffset */
        *(u32 *)((u8 *)info + 0x04) = 0u; /* FileIndex */
        *(u64 *)((u8 *)info + 0x08) = fft;
        *(u64 *)((u8 *)info + 0x10) = fft;
        *(u64 *)((u8 *)info + 0x18) = fft;
        *(u64 *)((u8 *)info + 0x20) = fft;
        *(u64 *)((u8 *)info + 0x28) = fsz;    /* EndOfFile */
        *(u64 *)((u8 *)info + 0x30) = falloc; /* AllocationSize */
        *(u32 *)((u8 *)info + 0x38) = fattr;  /* FileAttributes */
        *(u32 *)((u8 *)info + 0x3C) = nlen;   /* FileNameLength (ANSI bytes on Xbox) */
        memcpy((u8 *)info + 0x40, name, nlen);

        hi->dir_has_returned = 1;
        u32 written = 64u + nlen;
        if (iosb) { iosb->status = 0; iosb->info = written; }
        if (evt) shim_NtSetEvent(evt, 0);
        return 0;
    }

    /* No matching entry left: return STATUS_NO_MORE_FILES (0x80000006 -> ERROR_NO_MORE_FILES 0x12)
       for wildcard/continuation queries, or STATUS_NO_SUCH_FILE for specific missing names */
    u32 end_st = (!hi->dir_has_returned && hi->dir_mask[0] != 0 &&
                  hi->dir_mask[0] != '*' && hi->dir_mask[0] != '?')
               ? 0xC000000Fu : 0x80000006u;
    if (iosb) { iosb->status = end_st; iosb->info = 0; }
    return end_st;
}

static u32 __attribute__((stdcall)) shim_NtQueryVolInfo(
    u32 handle, XBOX_IO_STATUS *iosb, void *info, u32 len, u32 cls)
{
    int fd = (int)handle - 0x1000;
    int is_save = (fd >= 0 && fd < MAX_XBOX_FDS && g_handles[fd].open) ? g_handles[fd].is_save : 0;
    if (info && len) memset(info, 0, len);

    if (info && cls == 1 && len >= 18) { /* FileFsVolumeInformation */
        *(u64 *)((u8 *)info + 0)  = 130000000000000000ULL;
        *(u32 *)((u8 *)info + 8)  = is_save ? 0x4D570019u : 0xCD000001u;
        *(u32 *)((u8 *)info + 12) = 0u;
        *((u8 *)info + 16)        = 0u;
    } else if (info && cls == 3 && len >= 24) { /* FileFsSizeInformation */
        if (is_save) {
            *(u64 *)((u8 *)info + 0)  = 305920ULL; /* ~4.89 GB Xbox partition1 */
            *(u64 *)((u8 *)info + 8)  = 250000ULL; /* ~4.00 GB free (50000+ Xbox blocks) */
            *(u32 *)((u8 *)info + 16) = 32u;       /* 32 * 512 = 16384 (16 KB FATX cluster) */
            *(u32 *)((u8 *)info + 20) = 512u;
        } else {
            *(u64 *)((u8 *)info + 0)  = 65536ULL;
            *(u64 *)((u8 *)info + 8)  = 0ULL;
            *(u32 *)((u8 *)info + 16) = 4u;
            *(u32 *)((u8 *)info + 20) = 2048u;
        }
    } else if (info && cls == 4 && len >= 8) { /* FileFsDeviceInformation */
        *(u32 *)((u8 *)info + 0) = is_save ? 0x00000007u /* FILE_DEVICE_DISK */
                                           : 0x00000002u /* FILE_DEVICE_CD_ROM */;
        *(u32 *)((u8 *)info + 4) = is_save ? 0x00000000u : 0x00000001u;
    } else if (info && cls == 5 && len >= 12) { /* FileFsAttributeInformation */
        *(u32 *)((u8 *)info + 0) = 0u;
        *(u32 *)((u8 *)info + 4) = is_save ? 42u : 255u;
        *(u32 *)((u8 *)info + 8) = 4u;
        if (len >= 16) memcpy((u8 *)info + 12, is_save ? "FATX" : "GDFX", 4);
    }
    if (iosb) { iosb->status = 0; iosb->info = len; }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtQueryFullAttr(XBOX_OBJ_ATTR *oa, void *info)
{
    char path[512];
    int is_save = 0;
    if (translate_obj_path(oa, path, sizeof(path), &is_save) != 0 || !path[0]) {
        return 0xC000003Au;
    }
    u64 sz = 0, ft = 130000000000000000ULL;
    int is_dir = 0;
    if (host_stat_path(path, &sz, &is_dir, &ft) != 0) return 0xC0000034u;
    if (info) {
        u64 alloc = is_dir ? 0ULL : ((sz + 0x3FFFull) & ~0x3FFFull);
        u32 fattr = is_dir ? 0x10u : (is_save ? 0x20u : 0x80u);
        memset(info, 0, 56);
        *(u64 *)((u8 *)info + 0)  = ft;
        *(u64 *)((u8 *)info + 8)  = ft;
        *(u64 *)((u8 *)info + 16) = ft;
        *(u64 *)((u8 *)info + 24) = ft;
        *(u64 *)((u8 *)info + 32) = alloc;
        *(u64 *)((u8 *)info + 40) = sz;
        *(u32 *)((u8 *)info + 48) = fattr;
    }
    return 0;
}

static u32 __attribute__((stdcall)) shim_NtClose(u32 h) {
    if (h >= 0x1000u && h < 0x1000u + MAX_XBOX_FDS) {
        u32 idx = h - 0x1000u;
        if (g_handles[idx].open) {
            if (g_handles[idx].dirp) {
                closedir(g_handles[idx].dirp);
                g_handles[idx].dirp = 0;
            }
            close((int)idx);
            if (g_handles[idx].delete_on_close && g_handles[idx].is_save && g_handles[idx].path[0]) {
                if (g_handles[idx].is_dir) syscall(40 /* SYS_rmdir */, g_handles[idx].path);
                else syscall(10 /* SYS_unlink */, g_handles[idx].path);
            }
            g_handles[idx].open = 0;
        }
    }
    return 0;
}
static u32 __attribute__((stdcall)) shim_KeDelay(u32 mode, u8 alert, i32 *interval) {
    (void)mode; (void)alert; (void)interval;
    u64 t0 = shim_KeQueryPerf();
    /* Relative intervals are negative 100 ns units. Honour them (Sleep(10) etc.), minimum 1 ms as before
     * so Sleep(0) yield-loops don't spin harder, capped at 1 s. */
    u32 us = 1000u;
    if (interval && interval[1] < 0) {
        u32 lo = (u32)interval[0], hi = (u32)interval[1];
        u64 v = ((u64)hi << 32) | lo;
        u64 hns = (u64)0 - v;
        u32 h32 = (hns >> 32) ? 0xFFFFFFFFu : (u32)hns;
        u32 req = h32 / 10u;
        if (req > us) us = (req > 1000000u) ? 1000000u : req;
    }
    usleep(us);
    if (g_prof_eip) {   /* MKD_PROF only: attribute to SleepEx's caller (SleepEx keeps an EBP frame) */
        const u32 *fp = (const u32 *)__builtin_frame_address(0);
        u32 ra = (u32)__builtin_return_address(0);
        u32 chain[6] = {0};
        for (int d = 0; d < 6 && (u32)fp > 0x00100000u && ((u32)fp & 3u) == 0u; d++) {
            fp = (const u32 *)fp[0];
            if ((u32)fp <= 0x00100000u) break;
            chain[d] = fp[1];
        }
        if (chain[0]) ra = chain[0];
        static u32 chains_logged = 0;
        if (g_prof_eip && chains_logged < 40 && (chains_logged++ % 8) == 0)
            printf("[prof] sleep chain %08X %08X %08X %08X %08X %08X\n", chain[0], chain[1], chain[2], chain[3], chain[4], chain[5]);
        i32 req_ms = (interval && interval[1] < 0) ? (i32)((u32)(-(interval[0] | 0)) / 10000u) : -1;
        waith_add(1, ra, shim_KeQueryPerf() - t0);
        (void)req_ms;
    }
    return 0;
}
static u32 __attribute__((stdcall)) shim_HalRegShutdown(void *notif, u32 reg) {
    (void)notif; (void)reg; return 0;
}
static void __attribute__((stdcall)) shim_KeInitTimerEx(void *timer, u32 type) { (void)timer; (void)type; }
static i32 __attribute__((stdcall)) shim_KeQueryBasePrio(void *thread) { (void)thread; return 8; }
typedef struct {
    void *dpc;
    void *fn;
    void *ctx;
    void *timer;
    u32 period_ms;
    int active;
} RecompDpcTimer;
static RecompDpcTimer g_dpc_timers[32];
static int g_num_dpcs = 0;

static void *dpc_timer_thread(void *arg) {
    RecompDpcTimer *dt = (RecompDpcTimer *)arg;
    extern int pthread_detach(u32);
    extern u32 pthread_self(void);
    pthread_detach(pthread_self());
    typedef void (__attribute__((stdcall)) *dpc_fn)(void *, void *, void *, void *);
    dpc_fn fn = (dpc_fn)dt->fn;
    u32 ms = dt->period_ms ? dt->period_ms : 16u;
    while (dt->active) {
        usleep(ms * 1000u);
        if (!dt->active) break;
        fn(dt->dpc, dt->ctx, 0, 0);
        if (!dt->period_ms) break;
    }
    return 0;
}

static void __attribute__((stdcall)) shim_KeInitDpc(void *dpc, void *fn, void *ctx) {
    for (int i = 0; i < g_num_dpcs; i++) {
        if (g_dpc_timers[i].dpc == dpc) {
            g_dpc_timers[i].fn = fn;
            g_dpc_timers[i].ctx = ctx;
            return;
        }
    }
    if (g_num_dpcs < 32) {
        g_dpc_timers[g_num_dpcs].dpc = dpc;
        g_dpc_timers[g_num_dpcs].fn = fn;
        g_dpc_timers[g_num_dpcs].ctx = ctx;
        g_dpc_timers[g_num_dpcs].active = 0;
        g_num_dpcs++;
    }
}
static u8 __attribute__((stdcall)) shim_KeSetTimerEx(void *t, u32 due_lo, i32 due_hi, u32 period, void *dpc) {
    (void)due_lo; (void)due_hi;
    if (dpc) {
        for (int i = 0; i < g_num_dpcs; i++) {
            if (g_dpc_timers[i].dpc == dpc && g_dpc_timers[i].fn) {
                g_dpc_timers[i].timer = t;
                g_dpc_timers[i].period_ms = period;
                if (!g_dpc_timers[i].active) {
                    g_dpc_timers[i].active = 1;
                    u32 pth = 0;
                    pthread_create(&pth, 0, dpc_timer_thread, &g_dpc_timers[i]);
                }
                break;
            }
        }
    }
    return 0;
}
static u8 __attribute__((stdcall)) shim_KeSetTimer(void *t, u32 due_lo, i32 due_hi, void *dpc) {
    return shim_KeSetTimerEx(t, due_lo, due_hi, 0, dpc);
}
static i32 __attribute__((stdcall)) shim_KeSetEvent(void *ev, i32 inc, u8 wait) {
    (void)ev; (void)inc; (void)wait; return 0;
}
static u32 __attribute__((stdcall)) shim_KeWaitSingle(void *obj, u32 reason, u32 mode, u8 alert, void *timeout) {
    (void)obj; (void)reason; (void)mode; (void)alert; (void)timeout; return 0;
}
/* D3D::CDevice::BlockOnTime(time, flags) @ 0x002EE090: spins on NV2A MMIO (0xFD400B10 vs the push-buffer
 * get pointer) until the GPU has passed `time`.  We have no GPU consuming push buffers (all draws are
 * captured into MkdBridge and textures are copied at upload), so nothing is ever outstanding.  Reached
 * via D3D_BlockOnResource (0x2EE3C0) when D3D_DestroyResource frees a texture that the device considers
 * still in flight; the Konquest tutorial (after the "move back and forth" lesson) froze here forever. */
/* D3DDevice_IsFencePending (0x2EDE60): compares the fence with the "GPU finished" word *(device+0x30), which only
 * the real NV2A advances. Every fence looked pending forever, so RenderWare's GPU-memory pool (0x2032D0, deferred
 * frees in 0x203080 wait for the fence) never got freed textures back: +2-4 MB per match until the 62 MB
 * contiguous window was full and menu text, button glyphs and move lists stopped loading (user report Dec 19).
 * We draw everything before the frame is acknowledged, so every fence has passed. */
static u32 __attribute__((stdcall)) shim_D3DIsFencePending(u32 fence) { (void)fence; return 0; }
static void __attribute__((stdcall)) shim_D3DBlockOnTime(u32 time, u32 flags) {
    static u32 n;
    if (n++ < 3) printf("[recomp] D3D BlockOnTime(%08X, %u) from %08X skipped (no GPU fences)\n", time, flags, (u32)__builtin_return_address(0));
}
static void __attribute__((stdcall)) shim_PsTerminateSystemThread(u32 status) {
    u32 tid = 0;
#ifdef MKD_WIN
    tid = px_xfs_get(0x18);
#else
    __asm__ volatile("mov %%fs:0x18, %0" : "=r"(tid));     /* TEB self */
#endif
    if (tid >= 0x00010000u) tid = *(u32 *)(tid + 0x12c);  /* UniqueThread */
    mark_thread_exited(tid, status);                       /* lets GetExitCodeThread see it (ADX shutdown) */
    br_thread_exit(tid);                                   /* bug reports: don't try to peek a dead thread */
    pthread_exit((void *)status);
}

static u32 __attribute__((stdcall)) shim_PsCreateSystemThreadEx(
    void **th, u32 ext_sz, u32 stack_sz, u32 tls_sz, u32 *tid,
    void *start_ctx1, void *start_ctx2, u8 susp, u8 dbg, void *start_routine)
{
    (void)ext_sz; (void)stack_sz; (void)tls_sz; (void)start_ctx1; (void)start_ctx2; (void)susp; (void)dbg; (void)start_routine;
    if (th) *th = (void *)0x1001;
    if (tid) *tid = 2;
    return 0; /* STATUS_SUCCESS */
}

/* Unimplemented ordinal trap: logs ordinal number and name */
static u32 unimpl_ord(u32 ord)
{
    printf("[recomp] Hit unimplemented XBOXKRNL ordinal %u (%s)\n", ord, krnl_ord_name(ord));
    return 0;
}

/* Generate small stdcall stub thunks for unimplemented ordinals so stack stays balanced */
static u8 *g_tramp = 0;
static u32 make_unimpl_stub(u32 ord)
{
    if (!g_tramp) {
        g_tramp = (u8 *)mmap(0, 0x4000, PROT_READ | PROT_WRITE | PROT_EXEC,
                             MAP_PRIVATE | MAP_ANON, -1, 0);
    }
    u8 *p = g_tramp + (ord & 511) * 16;
    /* mov eax, ord; push eax; call unimpl_ord; add esp, 4; ret */
    p[0] = 0x68; *(u32 *)(p + 1) = ord;
    p[5] = 0xE8; *(i32 *)(p + 6) = (i32)((u32)unimpl_ord - (u32)(p + 10));
    p[10] = 0x83; p[11] = 0xC4; p[12] = 0x04;
    p[13] = 0xC3;
    return (u32)p;
}

static u32 resolve_krnl(u32 ord)
{
    switch (ord) {
    case 1:   return (u32)shim_AvGetSavedData;    /* AvGetSavedDataAddress */
    case 2:   return (u32)shim_AvSendTV_wrap;     /* AvSendTVEncoderOption */
    case 3:   return (u32)shim_AvSetDisplayMode;  /* AvSetDisplayMode */
    case 4:   return (u32)shim_AvSetSavedData;    /* AvSetSavedDataAddress */
    case 15:  return (u32)shim_ExAllocatePool;    /* ExAllocatePoolWithTag */
    case 16:  return (u32)&g_xbox_boot_flags;    /* ExEventObjectType */
    case 17:  return (u32)shim_ExFreePool;        /* ExFreePool */
    case 23:  return (u32)shim_ExQueryPoolBlockSize; /* ExQueryPoolBlockSize */
    case 24:  return (u32)shim_ExQueryNV;         /* ExQueryNonVolatileSetting */
    case 40:  return (u32)&g_hal_disk_cache_count;/* HalDiskCachePartitionCount */
    case 44:  return (u32)shim_HalGetIntVec;      /* HalGetInterruptVector */
    case 47:  return (u32)shim_HalRegShutdown;    /* HalRegisterShutdownNotification */
    case 67:  return (u32)shim_IoCreateSymLink;   /* IoCreateSymbolicLink */
    case 69:  return (u32)shim_IoDeleteSymLink;   /* IoDeleteSymbolicLink */
    case 98:  return (u32)shim_KeConnInt;         /* KeConnectInterrupt */
    case 99:  return (u32)shim_KeDelay;           /* KeDelayExecutionThread */
    case 107: return (u32)shim_KeInitDpc;         /* KeInitializeDpc */
    case 109: return (u32)shim_KeInitInt;         /* KeInitializeInterrupt */
    case 113: return (u32)shim_KeInitTimerEx;     /* KeInitializeTimerEx */
    case 124: return (u32)shim_KeQueryBasePrio;   /* KeQueryBasePriorityThread */
    case 126: return (u32)shim_KeQueryPerf;       /* KeQueryPerformanceCounter */
    case 127: return (u32)shim_KeQueryPerfFreq;   /* KeQueryPerformanceFrequency */
    case 128: return (u32)shim_KeQuerySysTime;    /* KeQuerySystemTime */
    case 129: return (u32)shim_KeRaiseIrqlToDpc;  /* KeRaiseIrqlToDpcLevel */
    case 143: return (u32)shim_KeSetBasePrio;   /* KeSetBasePriorityThread */
    case 144: return (u32)shim_KeSetBasePrio;   /* KeSetDisableBoostThread */
    case 145: return (u32)shim_KeSetEvent;        /* KeSetEvent */
    case 149: return (u32)shim_KeSetTimer;        /* KeSetTimer */
    case 150: return (u32)shim_KeSetTimerEx;      /* KeSetTimerEx */
    case 151: return (u32)shim_KeStall;           /* KeStallExecutionProcessor */
    case 156: return (u32)&g_ke_tick_count;       /* KeTickCount */
    case 159: return (u32)shim_KeWaitSingle;      /* KeWaitForSingleObject */
    case 160: return (u32)shim_KfLowerIrql;       /* KfRaiseIrql (fastcall, returns 0) */
    case 161: return (u32)shim_KfLowerIrql;       /* KfLowerIrql */
    case 164: return (u32)g_launch_data_page;     /* LaunchDataPage */
    case 165: return (u32)shim_MmAllocContig;     /* MmAllocateContiguousMemory */
    case 166: return (u32)shim_MmAllocContigEx;   /* MmAllocateContiguousMemoryEx */
    case 168: return (u32)shim_MmClaimGpu;        /* MmClaimGpuInstanceMemory */
    case 178: return (u32)shim_MmPersist;         /* MmPersistContiguousMemory */
    case 171: return (u32)shim_MmFreeContig;      /* MmFreeContiguousMemory */
    case 173: return (u32)shim_MmGetPhys;         /* MmGetPhysicalAddress */
    case 177: return (u32)shim_MmMapIo;           /* MmMapIoSpace */
    case 180: return (u32)shim_MmQueryAllocSize;  /* MmQueryAllocationSize */
    case 181: return (u32)shim_MmQueryStats;      /* MmQueryStatistics */
    case 182: return (u32)shim_MmUnmapIo;         /* MmUnmapIoSpace */
    case 184: return (u32)shim_NtAllocVirt;       /* NtAllocateVirtualMemory */
    case 186: return (u32)shim_NtClearEvent;    /* NtClearEvent */
    case 187: return (u32)shim_NtClose;           /* NtClose */
    case 189: return (u32)shim_NtCreateEvent;     /* NtCreateEvent */
    case 190: return (u32)shim_NtCreateFile;      /* NtCreateFile */
    case 195: return (u32)shim_NtDeleteFile;      /* NtDeleteFile */
    case 196: return (u32)shim_NtFsControlFile;   /* NtDeviceIoControlFile */
    case 197: return (u32)shim_NtDuplicateObject; /* NtDuplicateObject */
    case 198: return (u32)shim_NtFlushBuffersFile;/* NtFlushBuffersFile */
    case 199: return (u32)shim_NtFreeVirt;        /* NtFreeVirtualMemory */
    case 200: return (u32)shim_NtFsControlFile;   /* NtFsControlFile */
    case 202: return (u32)shim_NtOpenFile;        /* NtOpenFile */
    case 203: return (u32)shim_NtOpenSymLink;     /* NtOpenSymbolicLinkObject */
    case 207: return (u32)shim_NtQueryDirectoryFile; /* NtQueryDirectoryFile */
    case 210: return (u32)shim_NtQueryFullAttr;   /* NtQueryFullAttributesFile */
    case 211: return (u32)shim_NtQueryInfoFile;   /* NtQueryInformationFile */
    case 215: return (u32)shim_NtQuerySymLink;    /* NtQuerySymbolicLinkObject */
    case 218: return (u32)shim_NtQueryVolInfo;    /* NtQueryVolumeInformationFile */
    case 219: return (u32)shim_NtReadFile;        /* NtReadFile */
    case 224: return (u32)shim_NtResumeThread;    /* NtResumeThread */
    case 225: return (u32)shim_NtSetEvent;        /* NtSetEvent */
    case 226: return (u32)shim_NtSetInfoFile;     /* NtSetInformationFile */
    case 231: return (u32)shim_NtResumeThread;    /* NtSuspendThread (2-arg stdcall) */
    case 232: return (u32)shim_NtUserIoApcDispatcher; /* NtUserIoApcDispatcher */
    case 233: return (u32)shim_NtWaitSingle;    /* NtWaitForSingleObject */
    case 234: return (u32)shim_NtWaitSingleEx;  /* NtWaitForSingleObjectEx */
    case 236: return (u32)shim_NtWriteFile;       /* NtWriteFile */
    case 246: return (u32)shim_ObRefByHandle;     /* ObReferenceObjectByHandle */
    case 250: return (u32)shim_ObfDeref;          /* ObfDereferenceObject */
    case 252: return (u32)shim_PhyGetLink;        /* PhyGetLinkState */
    case 253: return (u32)shim_PhyInit;           /* PhyInitialize */
    case 255: return (u32)shim_PsCreateSystemThreadEx; /* PsCreateSystemThreadEx */
    case 258: return (u32)shim_PsTerminateSystemThread; /* PsTerminateSystemThread */
    case 259: return (u32)&g_xbox_boot_flags;    /* PsThreadObjectType */
    case 269: return (u32)shim_RtlCmpMemUlong;   /* RtlCompareMemoryUlong */
    case 277: return (u32)shim_RtlEnterCrit;      /* RtlEnterCriticalSection */
    case 279: return (u32)shim_RtlEqualString;    /* RtlEqualString */
    case 289: return (u32)shim_RtlInitAnsi;       /* RtlInitAnsiString */
    case 291: return (u32)shim_RtlInitCrit;       /* RtlInitializeCriticalSection */
    case 294: return (u32)shim_RtlLeaveCrit;      /* RtlLeaveCriticalSection */
    case 301: return (u32)shim_RtlNtStatusToDos;  /* RtlNtStatusToDosError */
    case 304: return (u32)shim_RtlTimeFieldsToTime;/* RtlTimeFieldsToTime */
    case 305: return (u32)shim_RtlTimeToTimeFields;/* RtlTimeToTimeFields */
    case 322: return (u32)g_xbox_hw_info;         /* XboxHardwareInfo */
    case 323: return (u32)g_xbox_hd_key;          /* XboxHDKey */
    case 324: return (u32)g_xbox_krnl_ver;        /* XboxKrnlVersion */
    case 325: return (u32)g_xbox_sig_key;         /* XboxSignatureKey */
    case 326: return (u32)&g_xe_image_name;       /* XeImageFileName */
    case 327: return (u32)shim_XeSection;       /* XeLoadSection */
    case 328: return (u32)shim_XeSection;       /* XeUnloadSection */
    case 335: return (u32)shim_XcSHAInit;       /* XcSHAInit */
    case 336: return (u32)shim_XcSHAUpdate;     /* XcSHAUpdate */
    case 337: return (u32)shim_XcSHAFinal;      /* XcSHAFinal */
    case 338: return (u32)shim_XcRC4Key;        /* XcRC4Key */
    case 339: return (u32)shim_XcRC4Crypt;      /* XcRC4Crypt */
    case 340: return (u32)shim_XcHMAC;          /* XcHMAC */
    case 346: return (u32)shim_XcDESKeyParity;  /* XcDESKeyParity */
    case 354: return (u32)g_xbox_alt_sig_keys;  /* XboxAlternateSignatureKeys */
    case 356: return (u32)&g_smc_video_mode;    /* HalBootSMCVideoMode */
    case 360: return (u32)shim_stub0;           /* HalIsResetOrShutdownPending */
    default:  return make_unimpl_stub(ord);
    }
}

static void setup_x86_fs_teb(u32 tid)
{
    u8 *teb = (u8 *)game_alloc(0x1000, 0x1000u);
    u32 *tls_slots = (u32 *)game_alloc(128 * 4, 16u);
    u8 *tls_buf = (u8 *)game_alloc(128 * 256, 16u);
    for (int i = 0; i < 128; i++) tls_slots[i] = (u32)(tls_buf + i * 256);
    *(u32 *)(teb + 0x00) = 0xFFFFFFFFu;     /* fs:0x00 -> SEH chain end */
    *(u32 *)(teb + 0x04) = (u32)&tls_slots[64]; /* fs:0x04 -> TLS array (supports negative XDK TLS indices) */
    *(u32 *)(teb + 0x18) = (u32)teb;        /* fs:0x18 -> Self */
    *(u32 *)(teb + 0x20) = (u32)teb;        /* fs:0x20 -> KPCR/Prcb */
    *(u8  *)(teb + 0x24) = 0;               /* fs:0x24 -> PASSIVE_LEVEL (< 2) */
    *(u32 *)(teb + 0x28) = (u32)teb;        /* fs:0x28 -> KTHREAD */
    *(u32 *)(teb + 0x12c) = tid;            /* UniqueThread */
#ifdef MKD_WIN
    /* Windows owns FS: the XBE's fs:<off> reads were rewritten to TLS slots (px_patch_fs), filled here */
    px_xfs_set(0x04, *(u32 *)(teb + 0x04));
    px_xfs_set(0x18, (u32)teb);
    px_xfs_set(0x20, (u32)teb);
    px_xfs_set(0x24, 0);
    px_xfs_set(0x28, (u32)teb);
    px_xfs_set(0x58, *(u32 *)(teb + 0x58));
    return;
#endif

    struct user_desc ud = {
        .entry_number = (u32)-1,
        .base_addr = (u32)teb,
        .limit = 0x1000,
        .flags = 0x51, /* 32-bit, usable, present, byte-granularity */
    };
    if (syscall(SYS_set_thread_area, &ud) == 0) {
        u16 sel = (u16)((ud.entry_number << 3) | 3);
        __asm__ volatile("mov %0, %%fs" :: "r"(sel));
    }
}

typedef struct {
    u32 (*fn)(void *);
    void *arg;
    u32 tid;
} THREAD_ARGS;

static void *thread_trampoline(void *p)
{
    THREAD_ARGS ta = *(THREAD_ARGS *)p;
    free(p);
    setup_x86_fs_teb(ta.tid);
    br_note_thread(ta.tid, (u32)ta.fn);
    printf("[recomp] Worker thread tid=%u starting %08X\n", ta.tid, (u32)ta.fn);
    u32 rc = ta.fn(ta.arg);
    br_thread_exit(ta.tid);
    mark_thread_exited(ta.tid, rc);
    return 0;
}

/* Hooked XAPILIB::CreateThread -> run main CRT synchronously, spawn workers via pthread */
static u32 __attribute__((stdcall)) shim_CreateThread(
    void *sa, u32 stack, u32 (*fn)(void *), void *arg, u32 flags, u32 *tid)
{
    (void)sa; (void)stack; (void)flags;
    static u32 next_tid = 1;
    u32 my_tid = __sync_fetch_and_add(&next_tid, 1);
    if (tid) *tid = my_tid;
    if ((u32)fn == 0x001EB3B7u) {
        printf("[recomp] XAPILIB::CreateThread -> calling main CRT %08X (tid=%u)\n", (u32)fn, my_tid);
        u32 r = fn(arg);
        printf("[recomp] thread %08X returned %u\n", (u32)fn, r);
        return 0x4000;
    }
    THREAD_ARGS *ta = (THREAD_ARGS *)malloc(sizeof(THREAD_ARGS));
    ta->fn = fn; ta->arg = arg; ta->tid = my_tid;
    g_thread_kobj[my_tid & 63u][4] = 0;
    *(u32 *)(g_thread_kobj[my_tid & 63u] + 0x120) = 0x103u; /* STILL_ACTIVE */
    u32 pth = 0;
    pthread_create(&pth, 0, thread_trampoline, ta);
    return 0x4001 + my_tid;
}

static void __attribute__((stdcall)) shim_XapiBootToDash(u32 a, u32 b, u32 c)
{
    printf("[recomp] XapiBootToDash(%u, %u, %u) from %08X\n",
           a, b, c, (u32)__builtin_return_address(0));
    _exit(0);
}

static void __attribute__((stdcall)) shim_XInitDevices(u32 cnt, void *types) {
    (void)cnt; (void)types;
    printf("[recomp] XInitDevices(%u) -> OK\n", cnt);
}
/* Ports with a controller (or the keyboard acting as one) plugged in, as published by mkd_pc.
 * Port 0 is always reported so single-player works before mkd_pc attaches. */
static u32 pads_connected_now(void) {
    u32 m = g_bridge ? g_bridge->pad_connected : 0u;
    return (m | 1u) & 0xFu;
}
/* Mask already announced through XGetDeviceChanges. Starts at 0 on purpose: MKD only marks a
 * port usable (0x0062109C flag bit 1) when XGetDeviceChanges reports it as inserted, so pads
 * present at boot must still arrive once as insertions. */
static u32 g_pads_reported = 0u;

static u32 __attribute__((stdcall)) shim_XGetDevices(void *type) {
    /* Gamepads (0x00377834) only; report 0 controller-slot Memory Units (0x003777B8) */
    if (type == (void *)0x00377834u) return pads_connected_now();
    return 0u;
}
static u32 __attribute__((stdcall)) shim_XGetDeviceChanges(void *type, u32 *ins, u32 *rem) {
    u32 i = 0u, r = 0u;
    if (type == (void *)0x00377834u) {
        u32 now = pads_connected_now();
        i = now & ~g_pads_reported;
        r = g_pads_reported & ~now;
        if (i || r) {
            printf("[recomp] Controllers changed: %X -> %X\n", g_pads_reported, now);
        }
        g_pads_reported = now;
    }
    if (ins) *ins = i;
    if (rem) *rem = r;
    return (i | r) ? 1u : 0u;
}
static u32 __attribute__((stdcall)) shim_XInputOpen(void *type, u32 port, u32 slot, void *pp) {
    (void)type; (void)slot; (void)pp;
    printf("[recomp] XInputOpen(port=%u)\n", port);
    return (port < 4) ? (0x6000u + port) : 0;
}
static void __attribute__((stdcall)) shim_XInputClose(u32 h) {
    printf("[recomp] XInputClose(port=%u)\n", h - 0x6000u);
}
static u32 __attribute__((stdcall)) shim_XInputGetCaps(u32 h, u8 *caps) {
    (void)h;
    if (caps) {
        /* XINPUT_CAPABILITIES: +0 SubType. The game counts a port as a real controller only
         * when SubType is GC_GAMEPAD (1) / GAMEPAD_ALT (2) / 0x20 / 0x21 (FUN_001c5720), and
         * Versus needs two of them. All zeros made it see no controllers at all. */
        memset(caps, 0, 28);
        caps[0] = 1u; /* XINPUT_DEVSUBTYPE_GC_GAMEPAD */
        memset(caps + 3, 0xFF, 18); /* In.Gamepad: every button/axis supported */
    }
    return 0;
}
u16 rs_fake_buttons(u32 port);   /* roster.inc.c: select-page redraw tap */
static u32 __attribute__((stdcall)) shim_XInputGetState(u32 h, u8 *state) {
    static int gcnt = 0;
    u32 port = h - 0x6000u;
    if (port >= 4 || !state) return 1167; /* ERROR_DEVICE_NOT_CONNECTED */
    memset(state, 0, 24);
    *(u32 *)(state + 0) = g_bridge ? g_bridge->frame_seq : 1;
    if (g_bridge) {
        *(u16 *)(state + 4) = (u16)(g_bridge->pad_buttons[port] | rs_fake_buttons(port));
        if (g_kb_on) { *(u16 *)(state + 4) = 0; return 0; }     /* the builder reads the pads itself */
        if (g_fc_swallow) *(u16 *)(state + 4) &= (u16)~0x0010u;   /* the START that left the free camera */
        if (g_fc_on) {                  /* the pads steer the free camera; START still pauses (F3 camera only) */
            *(u16 *)(state + 4) &= g_fc_menu ? 0u : 0x0010u;
            return 0;
        }
        memcpy(state + 6, g_bridge->pad_analog[port], 8);
        *(int16_t *)(state + 14) = g_bridge->pad_lx[port];
        *(int16_t *)(state + 16) = g_bridge->pad_ly[port];
        *(int16_t *)(state + 18) = g_bridge->pad_rx[port];
        *(int16_t *)(state + 20) = g_bridge->pad_ry[port];
        if (port == 0 && getenv("MKD_INPUT_DEBUG")) {
            static u32 dbg_n = 0;
            if ((dbg_n++ % 30u) == 0) {
                printf("[inputdbg] f=%u players=%d mode=%d ebdc4=%d f24=%08X p1=%d p2=%d",
                       g_bridge->frame_seq, *(int *)0x00621150u, *(int *)0x0061c414u,
                       *(int *)0x003ebdc4u, *(u32 *)0x00620f24u, *(int *)0x00620fc4u, *(int *)0x00621030u);
                for (int p = 0; p < 4; p++)
                    printf(" [%d fl=%X pl=%08X]", p, *(u32 *)(0x0062109cu + p * 0x1c), *(u32 *)(0x006210a4u + p * 0x1c));
                printf("\n");
            }
        }
        if (port == 0 && gcnt < 3) {
            printf("[recomp] XInputGetState(port=0) btn=%04X\n", g_bridge->pad_buttons[0]);
            gcnt++;
        }
    }
    return 0;
}
static u32 __attribute__((stdcall)) shim_XInputSetState(u32 h, void *fb) {
    (void)h; (void)fb;
    return 0;
}
static u32 __attribute__((stdcall)) shim_XGetVideoFlags(void)
{
    return !g_bridge || g_bridge->disp_wide ? 1u : 0u; /* 1 = 16:9 widescreen (GAME OPTIONS > DISPLAY, read live by 0x1D4F50) */
}

static u32 g_hook_sites[160];
static u32 g_n_hook_sites;

static void patch_jmp(u32 at, void *to)
{
    if (g_n_hook_sites < sizeof(g_hook_sites) / sizeof(g_hook_sites[0])) g_hook_sites[g_n_hook_sites++] = at;
    u8 *p = (u8 *)at;
    p[0] = 0xE9;
    *(i32 *)(p + 1) = (i32)((u32)to - (at + 5));
}

/* Object heap (4 MB "game object" heap, handle 0x475274) allocator FUN_00130310 with a log of
 * failures: fighter bones (0x110 each), bone arrays, cloth particles... come from here, and a
 * failed bone allocation leaves a NULL slot that FUN_00134C40 later dereferences. */
static u32 shim_objheap_alloc(u32 size)
{
    typedef u32 (*alloc_fn)(u32, u32, u32, u32, u32, u32);
    u32 r = ((alloc_fn)0x001DD3B0u)(*(volatile u32 *)0x00475274u, size, 4, 0, 0, 0);
    if (!r) {
        static int n;
        if (n++ < 40) {
            extern int fflush(void *);
            printf("[objheap] allocation of %u bytes failed (caller %08x)\n", size, (u32)(uintptr_t)__builtin_return_address(0));
            fflush(0);
        }
    }
    return r;
}

#include "modpatch.inc.c"
#include "roster.inc.c"
#include "arena.inc.c"
#include "arenazone.inc.c"
#include "mkanis.inc.c"
#include "arenamove.inc.c"
#include "cheatmenu.inc.c"
#include "menukreate.inc.c"
#include "freecam.inc.c"
#include "kreate.inc.c"
#include "fatpractice.inc.c"
#include "vscpu.inc.c"

static char g_err_cwd[1024];
void _start(int argc, char **argv)
{
    (void)argc; (void)argv;
    /* Game-visible memory must live at Xbox-like low addresses: see game_alloc(). Host-side libc
     * allocations also avoid mmap chunks (M_MMAP_MAX = -4) as a second line of defence. */
    ga_init();
    mallopt(-4, 0);
    /* The unmodified retail XBE: dev trees keep a clean copy (orig/mkd_clean.xbe, because the dev
     * orig/mkd/default.xbe was patched by an old injection experiment); a user's folder only has the
     * launcher's extraction, orig/mkd/default.xbe (the retail file). Startup errors go to stderr,
     * unbuffered: stdout is a pipe here and _exit() would drop its buffer. */
    extern int fflush(void *);
    static const char *const xbe_try[] = {
        "./orig/mkd_clean.xbe", "./mkd_clean.xbe", "./orig/mkd/default.xbe", "./mkd/default.xbe", 0 };
    const char *xbe_path = xbe_try[0];
    for (int i = 0; xbe_try[i]; i++)
        if (access(xbe_try[i], 0) == 0) { xbe_path = xbe_try[i]; break; }
    int fd = open(xbe_path, 0);
    if (fd < 0) {
        dprintf(2, "[recomp] ERROR: game files not found: no orig/mkd/default.xbe in %s "
                   "(extract your MK: Deception Xbox ISO with the launcher first)\n",
                getcwd(g_err_cwd, sizeof(g_err_cwd)) ? g_err_cwd : ".");
        _exit(1);
    }
    printf("[recomp] XBE: %s\n", xbe_path);
    long fsz = lseek(fd, 0, 2);
    lseek(fd, 0, 0);
    u8 *file = (u8 *)malloc((u32)fsz);
    read(fd, file, (u32)fsz);
    close(fd);

    u32 base = u32_at(file + 0x104);
    u32 img_sz = u32_at(file + 0x10C);
    u32 hdr_sz = u32_at(file + 0x108);
    u32 nsec = u32_at(file + 0x11C);
    u32 sh_off = u32_at(file + 0x120) - base;
    u32 ep = u32_at(file + 0x128) ^ XOR_EP_RETAIL;
    u32 kt = u32_at(file + 0x158) ^ XOR_KT_RETAIL;

    u32 map_sz = (img_sz + 0xFFFFu) & ~0xFFFFu;
    void *mem = mmap((void *)base, map_sz, PROT_READ | PROT_WRITE | PROT_EXEC,
                     MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0);
    if (mem != (void *)base) {
        dprintf(2, "[recomp] ERROR: cannot map the game at %08X (got %p); check vm.mmap_min_addr <= 65536\n", base, mem);
        _exit(1);
    }
    memcpy((void *)base, file, hdr_sz);
    /* Mirror XBE header at 0x80010000 (Xbox kernel/physical alias used by CRT init) */
    void *mir = mmap((void *)0x80010000u, 0x10000, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0);
    if (mir == (void *)0x80010000u) {
        memcpy(mir, file, hdr_sz);
    }
    /* Map dummy NV2A MMIO region (0xFD000000..0xFE000000) and Xbox phys window (0x80000000..0x81000000) */
    mmap((void *)0xFD000000u, 0x01000000u, PROT_READ | PROT_WRITE,
         MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0);
    *(u32 *)0xFD003220u = 0x00001010u; /* PFIFO idle */
    *(u32 *)0xFD003214u = 0x00000010u; /* PFIFO empty */
    *(u32 *)0xFD002400u = 0x00000010u; /* PGRAPH idle */
    mmap((void *)0x80000000u, 0x04000000u, PROT_READ | PROT_WRITE,
         MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0);
    mmap((void *)0xFEF00000u, 0x00010000u, PROT_READ | PROT_WRITE,
         MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0); /* NVNet NIC MMIO */
    mmap((void *)0xFE800000u, 0x00100000u, PROT_READ | PROT_WRITE,
         MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0); /* MCPX APU Audio MMIO */
    *(u32 *)0xFE820010u = 0x20u; /* APU VP ready */
    mmap((void *)0xFEC00000u, 0x00010000u, PROT_READ | PROT_WRITE,
         MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0); /* AC97 / ACI Audio MMIO */
    for (u32 i = 0; i < nsec; i++) {
        const u8 *sh = file + sh_off + i * 0x38;
        u32 va = u32_at(sh + 4), vsz = u32_at(sh + 8), raw = u32_at(sh + 12), rsz = u32_at(sh + 16);
        if (rsz && raw + rsz <= (u32)fsz) {
            memcpy((void *)va, file + raw, rsz);
        }
        (void)vsz;
    }
    free(file);
#ifdef MKD_WIN
    {   int nfs = px_patch_fs(base, img_sz);
        printf("[recomp] Windows: %d fs: instructions moved to TLS slots\n", nfs);
        if (nfs < 0) { dprintf(2, "[recomp] ERROR: no low TLS slots for the Xbox fs: fields\n"); _exit(1); }
    }
#endif

    /* Resolve XBOXKRNL thunks */
    u32 *kt_ptr = (u32 *)kt;
    int kcnt = 0;
    while (*kt_ptr) {
        u32 ord = *kt_ptr & 0x7FFFFFFFu;
        *kt_ptr = resolve_krnl(ord);
        kt_ptr++;
        kcnt++;
    }
    printf("[recomp] Mapped XBE @ %08X (entry=%08X, %d kernel thunks)\n", base, ep, kcnt);

    PX_STEP("fs");
    setup_x86_fs_teb(1);
    PX_STEP("save dirs");
    init_save_dirs();
    PX_STEP("bridge");
    init_bridge();
    PX_STEP("signals");

    /* Install SIGSEGV diagnostic handler */
    static u32 sa[35];
    sa[0] = (u32)segv_handler;
    sa[33] = 4u | SA_ONSTACK_; /* SA_SIGINFO | SA_ONSTACK (survives stack overflows) */
    br_init();               /* bug reports: SIGUSR1 handler, main-thread alt stack */
    sigaction(11, sa, 0);    /* SIGSEGV */
    sigaction(7, sa, 0);     /* SIGBUS */
    sigaction(4, sa, 0);     /* SIGILL */
    sigaction(8, sa, 0);     /* SIGFPE */
    sigaction(6, sa, 0);     /* SIGABRT */
    sigaction(14, sa, 0); /* SIGALRM */
    {   static u32 st[35];
        st[0] = (u32)trap_handler;
        st[33] = 4u | SA_ONSTACK_;
        sigaction(5, st, 0);  /* SIGTRAP: debug write watch single-step */
    }
    prof_init();
    PX_STEP("hooks");

    /* Hook XAPI video flags + thread/boot stubs for bring-up */
    g_no_locks = getenv("MKD_NO_LOCKS") != 0;
    patch_jmp(0x0028D420, shim_cond_wait);
    patch_jmp(0x001ECD65, shim_stub0); /* Xbox kernel PE .INIT check */
    patch_jmp(0x001E6E57, shim_XGetVideoFlags);
    if (getenv("MKD_FORCE_STAGE")) patch_jmp(0x00040640, shim_force_stage);
    patch_jmp(0x00378148, shim_XInitDevices);
    patch_jmp(0x003790D5, shim_XGetDevices);
    patch_jmp(0x003790F7, shim_XGetDeviceChanges);
    patch_jmp(0x00378D92, shim_XInputOpen);
    patch_jmp(0x0014C200, qm_entry_stub);          /* menu action 0x235A: QUIT row (menukreate.inc.c) */
    apply_quit_menu();
    patch_jmp(0x001E6B9D, shim_XLaunchNewImage);
    patch_jmp(0x00378DE8, shim_XInputClose);
    patch_jmp(0x00378DF4, shim_XInputGetCaps);
    patch_jmp(0x00378FCC, shim_XInputGetState);
    patch_jmp(0x0037903F, shim_XInputSetState);
    patch_jmp(0x00207A40, shim_RwIm2DRenderTriangle);
    patch_jmp(0x00207AB0, shim_RwIm2DRenderPrimitive);
    patch_jmp(0x00207AE0, shim_RwIm2DRenderIndexedPrimitive);
    patch_jmp(0x002EC380, shim_D3DDrawVerticesUP);
    patch_jmp(0x002EC4F0, shim_D3DDrawVertices);
    patch_jmp(0x002EC590, shim_D3DDrawIndexedVertices);
    patch_jmp(0x002E85E0, shim_D3DBlockUntilVerticalBlank);
    {
        u8 *p = (u8 *)0x002533a2u;
        p[0] = 0xE8u;
        *(i32 *)(p + 1) = (i32)((u32)hook_font_vs_const - (0x002533a2u + 5u));
    }
    patch_jmp(0x00322A9B, shim_D3DClear); /* XNetStartupEx: 6-arg stdcall -> 0 (success) */
    patch_jmp(0x00333D1E, shim_stub1);    /* XOnlineStartup: 1-arg stdcall -> 0 */
    patch_jmp(0x001B6FB0, shim_play_sfx);           /* Play 2D SFX / VO / music via SDL2 bridge */
    /* the "play VO later" / "play if valid" wrappers (select-screen name calls go through both)
     * reject ids >= 0x1C38; mod sounds use 0x7000+ (shim_play_sfx_ex) */
    if (*(u32 *)0x001B7527u == 0x1C38u) *(u32 *)0x001B7527u = 0x10000u;
    if (*(u32 *)0x001B6F86u == 0x1C38u) *(u32 *)0x001B6F86u = 0x10000u;
    patch_jmp(0x001B73B0, shim_play_sfx_pan_pitch); /* Play panned / 3D emitter SFX & VO */
    patch_jmp(0x001B71F0, shim_update_voice_vol);   /* Update active voice volume */
    patch_jmp(0x001B7260, shim_update_voice_pan_vol);/* Update active 3D voice pan & volume */
    patch_jmp(0x001B74C0, shim_stop_voice);         /* Stop voice by handle */
    patch_jmp(0x0025AC30, shim_stop_voice);         /* Low-level stop voice by handle */
    patch_jmp(0x001B74F0, shim_stop_all_voices);    /* Stop all voices */
    patch_jmp(0x00261910, shim_stop_all_voices);    /* Low-level stop all voices */
    patch_jmp(0x001B88E0, shim_pause_all_voices);   /* Pause voices (Konquest/Fight pause menu) */
    patch_jmp(0x001B8910, shim_resume_all_voices);  /* Resume voices */
    patch_jmp(0x0025AA80, shim_is_voice_playing);   /* Query whether voice / VO handle is playing */
    patch_jmp(0x001B7910, shim_bank_load_1b7910);   /* Mark bank loaded (lets 0x001B7E30 map slots natively) */
    patch_jmp(0x001B76B0, shim_bank_unload_1b76b0); /* Unload bank slot */
    patch_jmp(0x001B84F0, shim_clear_bank_slot_1b84f0); /* Guard 0x1B84D6 bank_id vs slot_id bounds */
    patch_jmp(0x0025F360, shim_mbx_enum_events_25f360); /* Enumerate valid .mbx events (Puzzle jukebox) */
    patch_jmp(0x00241000, shim_audio_ring_241000);  /* Guard stubbed audio ring buffer SIGFPE */
    patch_jmp(0x001BF110, shim_play_sfd);    /* Play CRI Sofdec .sfd intro/title movies via FFmpeg */
    patch_jmp(0x00261930, shim_261930);   /* Null-guard sound stream helper */
    patch_jmp(0x00261B80, shim_261b80);
    patch_jmp(0x00261B90, shim_261b90);
    patch_jmp(0x00261BA0, shim_261ba0);
    patch_jmp(0x00261BB0, shim_261bb0);
    patch_jmp(0x00261BC0, shim_261bc0);
    patch_jmp(0x00261BD0, shim_261bd0);
    patch_jmp(0x00261BE0, shim_261be0);
    if (getenv("MKD_COLL_LOG")) patch_jmp(0x00064EB0, shim_64eb0);
    patch_jmp(0x00027A20, shim_27a20);    /* Null-guard fighter opponent distance */
    patch_jmp(0x00038060, shim_38060);    /* Null-guard fighter opponent update */
    patch_jmp(0x002039B0, shim_RwRasterLock);
    patch_jmp(0x001ED1F4, shim_CreateThread);
    patch_jmp(0x001EC3CD, shim_XapiBootToDash);
    /* 0x001E7955 is Win32 CloseHandle (calls ord 187 NtClose and returns BOOL TRUE=1) */
    patch_jmp(0x001E840C, shim_XMountUtil);
    patch_jmp(0x001FB580, shim_RwEngineOpen);
    patch_jmp(0x001FB120, shim_RwEngineStart);
    patch_jmp(0x002ED9B0, shim_D3DCreateDevice);
    patch_jmp(0x002F1C14, shim_CDeviceInit); /* Skip NV2A hardware init inside D3D::CDevice */
    *(u16 *)0x002efb44 = 0x9090;             /* NOP privileged wbinvd in D3D */
    *(u16 *)0x002ee1cf = 0x9090;             /* NOP D3D fence spinloop */
    *(u16 *)0x001dcd03 = 0x9090;             /* NOP privileged wbinvd in SSF loader */
    *(u8  *)0x002efb60 = 0xEB;               /* Skip NV2A GPU fence spinloop */
    patch_jmp(0x002EAE60, (void *)0x002EAE00); /* Mirror SetVertexShaderConstant1Fast into 0x002f6fb0 */
    patch_jmp(0x002EAF60, shim_SetVSConstFast); /* Mirror SetVertexShaderConstantNotInlineFast into 0x002f6fb0 */
    patch_jmp(0x002EB040, shim_SetVSConstFast); /* Mirror SetVertexShaderConstantNotInline into 0x002f6fb0 */
    patch_jmp(0x002176B0, shim_2176b0);       /* Capture rpSKIN bone base register and atomic world LTM */
    patch_jmp(0x001CD040, shim_1cd040);       /* Capture fighter/gore base atomic world LTM */
    patch_jmp(0x0007743A, harakiri_stub);     /* hara-kiri without a fatality table (limbcut.inc.c) */
    if (getenv("MKD_NO_HARAKIRI")) { *(volatile u8 *)0x00020402u = 0xEBu; *(volatile u8 *)0x00020403u = 0x16u; }   /* test aid: a CPU loser waits for the finisher */
    if (*(u32 *)(0x003F9CF0u + 4u * 632u) == 0x001A6FF0u) *(u32 *)(0x003F9CF0u + 4u * 632u) = (u32)rs_nat_camera_z;   /* native 633 */
    patch_jmp(0x001EEA40, shim_matfx_uvxform); /* MatFX UV transform: arena UV scrolls (Slaughterhouse blood) */
    patch_jmp(0x001FE3E0, rw_settex_stub);    /* Armageddon UV scroll by texture name */
    patch_jmp(0x001CF5A0, shim_1cf5a0);       /* Severed limbs of MKDA bodies (limbcut.inc.c) */
    patch_jmp(0x001CD660, shim_1cd660);       /* Capture severed/unsevered per-limb world LTM */
    patch_jmp(0x002EDEB0, shim_stub0);       /* Skip D3D::CDevice::KickOffAndWait */
    if (!getenv("MKD_NO_FENCE_FIX")) patch_jmp(0x002EDE60, shim_D3DIsFencePending); /* same: RW deferred GPU-memory frees never ran (contiguous leak) */
    patch_jmp(0x002EE090, shim_D3DBlockOnTime); /* No GPU: fences are always passed (Konquest tutorial freeze) */
    patch_jmp(0x002EDE30, shim_stub0);       /* Skip D3D::CDevice::BlockUntilIdle */
    patch_jmp(0x002ED4D0, shim_D3DClear);
    patch_jmp(0x002ED320, shim_D3DSwap);
    patch_jmp(0x001E9E33, shim_RtlCreateHeap);
    patch_jmp(0x001EA257, shim_RtlAllocHeap);
    patch_jmp(0x001EA9D2, shim_RtlFreeHeap);
    patch_jmp(0x0029AF03, cdecl_calloc);
    patch_jmp(0x002998A8, cdecl_malloc);
    patch_jmp(0x00130310u, (void *)shim_objheap_alloc);
    apply_mod_patches(base, base + img_sz); /* after the port's own hooks, so clashes are detected */
    mod_refresh_packs();                    /* pack offsets of mod-replaced .ssf files (roster.inc.c) */
    patch_jmp(0x0014BAC0u, (void *)shim_sky_float);
    patch_jmp(0x001B2780u, (void *)shim_group_slots);       /* room for more select screen art */
    patch_jmp(0x001B28E0u, (void *)shim_pack_slot_count);   /* logs lookups of unregistered pack slots */
    patch_jmp(0x001A2380u, (void *)shim_insert_item);
    patch_jmp(0x00169130u, (void *)shim_fx_by_handle);
    patch_jmp(0x00169190u, (void *)shim_fx_emitter);
    patch_jmp(0x001646E0u, (void *)shim_fx_lookup);         /* effect lookup by name: 0 on a miss, not stack garbage */
    patch_jmp(0x00164710u, (void *)shim_fx_lookup_mask);
    patch_jmp(0x00164470u, (void *)shim_fx_find);
    patch_jmp(0x001A05D0u, (void *)shim_anim_by_id);        /* empty animation slots of imported fighters */
    apply_face_guard();                                      /* face / hand keys naming empty slots */
    apply_fatality_list();                                   /* launcher: fatalities on the move list */
    patch_jmp(0x00131B60u, (void *)rs_take_limb);           /* limbs of single-tree (MKDA) skeletons */
    patch_jmp(0x00136200u, (void *)rs_limb_bone_pos);       /* limb object without the followed bone */
    patch_jmp(0x00082900u, (void *)rs_can_finish_stub);     /* FINISH HIM for alternates with one fatality */
    patch_jmp(0x0019AC3Bu, (void *)rs_freeze_pose_stub);    /* Frost's victims keep Sub-Zero's frozen pose */
    patch_jmp(0x00134C40u, (void *)rs_skel_update_stub);    /* empty limb object: skip */
    apply_roster();                         /* extra fighter ids from mods (roster.inc.c) */
    apply_anim_swap();                      /* roster anim_swap: own hit reactions (roster.inc.c) */
    apply_spear();                          /* roster spear =: Scorpion's spear for other fighters (modprops.inc.c) */
    apply_arenas();                         /* extra arenas from mods (arena.inc.c) */
    apply_cheat_menu();                     /* GAME OPTIONS > CHEATS (cheatmenu.inc.c) */
    apply_kreate_menu();                    /* KREATE-A-FIGHTER row in the main menu (menukreate.inc.c) */
    apply_kreate();                         /* the screen behind it (kreate.inc.c) */
    apply_fatpractice();                    /* FATALITY PRACTICE (fatpractice.inc.c) */
    apply_vscpu();                          /* PLAYER VS CPU (vscpu.inc.c) */
    apply_plugins();                        /* code plugins from mods/<id>/code (plugins.inc.c) */
    /* Let's inspect/call entry point! */
    printf("[recomp] Jumping to XBE entry %08X...\n", ep);
    ((void (*)(void))ep)();
    printf("[recomp] entry returned cleanly!\n");
    _exit(0);
}

void mkd_watch_arm(u32 lo, u32 hi) { watch_arm(lo, hi); }
void mkd_watch_disarm(void) { watch_disarm(); }
