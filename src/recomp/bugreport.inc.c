/*
 * Bug / crash report writer for mkd_recomp.  #included by recomp_host.c (needs its statics).
 *
 * A report is a folder (bugreports/<name>/) containing:
 *   report.txt   - reason, registers, code bytes, stack scan + frame chain of the reporting thread,
 *                  the same for every other game thread (peeked via SIGUSR1), recent file opens,
 *                  heap usage and a few well-known game globals.
 *   memory.bin   - snapshot of game memory: XBE image, game heap arena, contiguous (GPU) pool and
 *                  thread stacks.  Format: "MKDMEM01" then records {u32 addr, u32 len, bytes[len]}.
 *                  Read it with tools/bugreport/mkdmem.py.
 * mkd_pc adds screenshot.bmp, log.txt (tail of stdout/stderr), pc_info.txt and a copy of save/.
 *
 * Triggers:
 *   - fatal signal (SIGSEGV/SIGBUS/SIGILL/SIGFPE/SIGABRT): segv_handler -> br_crash()
 *   - mkd_pc request (F12, hang watchdog, mkd_pc crash): bridge->bug_req_seq + SIGUSR1 to this process
 * Everything here is async-signal-safe: raw syscalls, static buffers, no printf/malloc.  Memory that
 * may be unmapped is copied with process_vm_readv on ourselves, which fails instead of faulting.
 */
int mkdir(const char *path, u32 mode);
int write(int fd, const void *buf, u32 n);
int getpid(void);
static char g_save_root[512]; /* defined with the save-path code in recomp_host.c */

#define BR_SIG_PEEK 10 /* SIGUSR1 */
#define SA_ONSTACK_ 0x08000000u

typedef struct { u32 lwp, xtid, entry, alive; } BrThread;
static BrThread g_br_threads[64];
static u32 g_br_main_lwp, g_br_pid;
static volatile u32 g_frame_no;
static struct { u32 frame; char path[124]; } g_br_files[48];
static volatile u32 g_br_file_n;
static volatile int g_br_busy;
static volatile u32 g_br_dump_seq;

static u32 br_gettid(void) { return (u32)syscall(224 /* gettid */); }

/* Called on every new game thread (and the main thread at startup). */
static void br_alt_stack(void) {
    void *stk = mmap(0, 0x10000u, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (stk == (void *)-1) return;
    u32 ss[3] = { (u32)stk, 0, 0x10000u }; /* stack_t {ss_sp, ss_flags, ss_size} */
    syscall(186 /* sigaltstack */, ss, 0);
}
static void br_note_thread(u32 xtid, u32 entry) {
    BrThread *t = &g_br_threads[xtid & 63u];
    t->lwp = br_gettid(); t->xtid = xtid; t->entry = entry; t->alive = 1;
    br_alt_stack();
}
static void br_thread_exit(u32 xtid) { g_br_threads[xtid & 63u].alive = 0; }
static void br_note_file(const char *path) {
    u32 i = __sync_fetch_and_add(&g_br_file_n, 1u) % 48u;
    g_br_files[i].frame = g_frame_no;
    u32 n = 0;
    while (path[n] && n < sizeof(g_br_files[i].path) - 1) { g_br_files[i].path[n] = path[n]; n++; }
    g_br_files[i].path[n] = 0;
}

/* ---- safe memory access ---- */
static int br_safe_read(void *dst, u32 src, u32 n) {
    u32 liov[2] = { (u32)dst, n }, riov[2] = { src, n };
    return syscall(347 /* process_vm_readv */, g_br_pid, liov, 1, riov, 1, 0) == (long)n;
}

/* ---- tiny formatted output (no printf: it may hold stdio locks of the interrupted thread) ---- */
static char g_br_out[16384];
static u32 g_br_olen;
static int g_br_fd = -1;
static void br_flush(void) { if (g_br_fd >= 0 && g_br_olen) write(g_br_fd, g_br_out, g_br_olen); g_br_olen = 0; }
static void br_s(const char *s) { while (*s) { if (g_br_olen >= sizeof(g_br_out)) br_flush(); g_br_out[g_br_olen++] = *s++; } }
static void br_x(u32 v) { char b[9]; for (int i = 7; i >= 0; i--) { b[i] = "0123456789ABCDEF"[v & 15u]; v >>= 4; } b[8] = 0; br_s(b); }
static void br_x2(u32 v) { char b[3] = { "0123456789ABCDEF"[(v >> 4) & 15u], "0123456789ABCDEF"[v & 15u], 0 }; br_s(b); }
static void br_d(u32 v) { char b[11]; int i = 10; b[i] = 0; do { b[--i] = (char)('0' + v % 10u); v /= 10u; } while (v); br_s(b + i); }
static void br_kv(const char *k, u32 v) { br_s(k); br_s("0x"); br_x(v); br_s("\n"); }

static int br_is_code(u32 w) { return w >= 0x00011000u && w < 0x00380880u; } /* XBE .text .. XPP */

static const char *br_signame(int sig) {
    switch (sig) {
    case 4: return "SIGILL (illegal instruction)";
    case 6: return "SIGABRT (abort)";
    case 7: return "SIGBUS (bus error)";
    case 8: return "SIGFPE (divide error)";
    case 11: return "SIGSEGV (bad memory access)";
    default: return "signal";
    }
}

/* Print registers, code bytes, return-address scan and EBP chain for one context. */
static void br_dump_ctx(const u32 *gr) {
    /* i386 ucontext gregs: GS FS ES DS EDI ESI EBP ESP EBX EDX ECX EAX TRAPNO ERR EIP CS EFL UESP SS */
    static const char *nm[] = { "GS", "FS", "ES", "DS", "EDI", "ESI", "EBP", "ESP", "EBX", "EDX",
                                "ECX", "EAX", "TRAPNO", "ERR", "EIP", "CS", "EFL" };
    for (int i = 0; i < 17; i++) {
        br_s(nm[i]); br_s("="); br_x(gr[i]); br_s((i % 6) == 5 ? "\n" : "  ");
    }
    br_s("\n");
    u32 eip = gr[14], esp = gr[7], ebp = gr[6];
    br_s(br_is_code(eip) ? "EIP is in XBE code\n" : "EIP is in host code (recomp shim / libc)\n");
    u8 code[32];
    if (br_safe_read(code, eip - 8u, 32u)) {
        br_s("code @EIP-8: ");
        for (int i = 0; i < 32; i++) { if (i == 8) br_s("| "); br_x2(code[i]); br_s(" "); }
        br_s("\n");
    }
    br_s("EBP chain:");
    u32 fp = ebp;
    for (int d = 0; d < 16; d++) {
        u32 pair[2];
        if ((fp & 3u) || !br_safe_read(pair, fp, 8u)) break;
        br_s(" "); br_x(pair[1]);
        if (pair[0] <= fp) break;
        fp = pair[0];
    }
    br_s("\nstack return addresses (ESP+off: value):\n");
    static u32 st[1024];
    u32 n = 0;
    for (u32 k = 0; k < 1024u; k += 64u) { if (!br_safe_read(st + k, esp + k * 4u, 256u)) break; n = k + 64u; }
    int shown = 0;
    for (u32 k = 0; k < n && shown < 40; k++) {
        if (br_is_code(st[k])) { br_s("  +"); br_x(k * 4u); br_s(": "); br_x(st[k]); br_s("\n"); shown++; }
    }
    br_s("raw stack (first 64 dwords):\n");
    for (u32 k = 0; k < 64u && k < n; k++) { br_x(st[k]); br_s((k & 7u) == 7u ? "\n" : " "); }
    br_s("\n");
}

/* ---- peek other threads ---- */
static volatile u32 g_br_peek_lwp, g_br_peek_done;
static u32 g_br_peek_gr[19];

static void br_peek_self(const void *uctx) {
    memcpy(g_br_peek_gr, (const u8 *)uctx + 20, sizeof(g_br_peek_gr));
    __sync_synchronize();
    g_br_peek_done = 1;
}
static int br_peek(u32 lwp) {
    g_br_peek_done = 0;
    g_br_peek_lwp = lwp;
    __sync_synchronize();
    if (syscall(270 /* tgkill */, g_br_pid, lwp, BR_SIG_PEEK) != 0) { g_br_peek_lwp = 0; return 0; }
    for (int i = 0; i < 200 && !g_br_peek_done; i++) usleep(1000);
    g_br_peek_lwp = 0;
    return g_br_peek_done;
}

/* ---- memory snapshot ---- */
static u8 g_br_chunk[0x10000];
static void br_mem_region(int fd, u32 lo, u32 hi) {
    for (u32 a = lo & ~0xFFFu; a < hi; ) {
        u32 n = hi - a; if (n > 0x10000u) n = 0x10000u;
        if (br_safe_read(g_br_chunk, a, n)) {
            u32 h[2] = { a, n }; write(fd, h, 8); write(fd, g_br_chunk, n); a += n; continue;
        }
        for (u32 p = a; p < a + n; p += 0x1000u) { /* partially mapped: page by page */
            if (br_safe_read(g_br_chunk, p, 0x1000u)) { u32 h[2] = { p, 0x1000u }; write(fd, h, 8); write(fd, g_br_chunk, 0x1000u); }
        }
        a += n;
    }
}

static void br_path(char *dst, const char *dir, const char *file) {
    u32 n = 0;
    while (*dir && n < 300) dst[n++] = *dir++;
    dst[n++] = '/';
    while (*file && n < 380) dst[n++] = *file++;
    dst[n] = 0;
}

/* Write the whole report into `dir`.  `gr` = registers of the reporting thread (0 if none). */
static void br_write(const char *dir, const char *reason, int sig, u32 fault_addr, u32 si_code, const u32 *gr) {
    char path[400];
    mkdir("bugreports", 0755);
    mkdir(dir, 0755);
    br_path(path, dir, "report.txt");
    g_br_fd = open(path, 01101 /* O_WRONLY|O_CREAT|O_TRUNC */, 0644);
    if (g_br_fd < 0) return;
    g_br_olen = 0;
    u32 me = br_gettid();
    br_s("MK: Deception recomp bug report\n===============================\n");
    br_s("reason: "); br_s(reason); br_s("\n");
    br_s("build:  " __DATE__ " " __TIME__ "\n");
    br_s("unix time: "); br_d((u32)syscall(13 /* time */, 0)); br_s("\n");
    br_s("frame: "); br_d(g_frame_no); br_s("\n");
    br_s("game heap: top "); br_d((g_ga_top ? g_ga_top - GA_BASE : 0u) >> 10); br_s(" KB, live ");
    br_d(g_ga_live >> 10); br_s(" KB, peak "); br_d(g_ga_peak >> 10); br_s(" KB; contiguous live "); br_d(g_ct_live * 4u);
    br_s(" KB, peak "); br_d(g_ct_peak * 4u); br_s(" KB, high-water "); br_x(g_contig_ptr); br_s("\n");
    br_s("\n-- game globals --\n");
    br_kv("stage id      [0062031C] = ", *(volatile u32 *)0x0062031Cu);
    br_kv("player count  [00621150] = ", *(volatile u32 *)0x00621150u);
    br_kv("port0 flags   [0062109C] = ", *(volatile u32 *)0x0062109Cu);
    br_kv("port1 flags   [006210B8] = ", *(volatile u32 *)0x006210B8u);
    br_kv("finish window [00620314] = ", *(volatile u32 *)0x00620314u);
    br_kv("finisher on   [00620310] = ", *(volatile u32 *)0x00620310u);
    br_kv("P1 fighter    [0062101C] = ", *(volatile u32 *)0x0062101Cu);
    br_kv("P2 fighter    [00621088] = ", *(volatile u32 *)0x00621088u);
    br_kv("current VS    [00480FE0] = ", *(volatile u32 *)0x00480FE0u);
    br_s("save folder: "); br_s(g_save_root); br_s("\n");
    if (g_bridge) { br_s("last movie: "); br_s(g_bridge->sfd_path); br_s("\n"); }

    br_s("\n-- reporting thread --\n");
    if (sig) {
        br_s("signal: "); br_d((u32)sig); br_s(" "); br_s(br_signame(sig)); br_s("  si_code=");
        br_d(si_code); br_s("  fault address="); br_x(fault_addr); br_s("\n");
    }
    {
        u32 xt = 0, en = 0;
        for (u32 i = 0; i < 64; i++) if (g_br_threads[i].lwp == me && g_br_threads[i].alive) { xt = g_br_threads[i].xtid; en = g_br_threads[i].entry; }
        br_s("lwp "); br_d(me); br_s(me == g_br_main_lwp ? " (main game thread)" : (xt ? " (game worker)" : " (host thread)"));
        if (xt) { br_s(" xbox tid "); br_d(xt); br_s(" entry "); br_x(en); }
        br_s("\n");
    }
    if (gr) br_dump_ctx(gr); else br_s("(no register context)\n");

    for (u32 i = 0; i < 64; i++) {
        BrThread t = g_br_threads[i];
        if (!t.alive || !t.lwp || t.lwp == me) continue;
        br_s("\n-- thread lwp "); br_d(t.lwp);
        br_s(t.lwp == g_br_main_lwp ? " (main game thread)" : ""); br_s(" xbox tid "); br_d(t.xtid);
        br_s(" entry "); br_x(t.entry); br_s(" --\n");
        br_flush();
        if (br_peek(t.lwp)) br_dump_ctx(g_br_peek_gr);
        else if (syscall(270, g_br_pid, t.lwp, 0) != 0) br_s("(thread has exited)\n");
        else br_s("(did not respond)\n");
    }

    br_s("\n-- recent file opens (oldest first) --\n");
    {
        u32 n = g_br_file_n, start = n > 48u ? n - 48u : 0u;
        for (u32 k = start; k < n; k++) {
            u32 i = k % 48u;
            br_s("  frame "); br_d(g_br_files[i].frame); br_s("  "); br_s(g_br_files[i].path); br_s("\n");
        }
    }
    br_flush();
    close(g_br_fd);
    g_br_fd = -1;

    /* memory snapshot */
    br_path(path, dir, "memory.bin");
    int mfd = open(path, 01101, 0644);
    if (mfd >= 0) {
        write(mfd, "MKDMEM01", 8);
        br_mem_region(mfd, 0x00010000u, 0x00656000u);                     /* XBE image + .data/.bss */
        if (g_ga_top) br_mem_region(mfd, GA_BASE, g_ga_top);              /* game heap arena */
        br_mem_region(mfd, 0x80000000u, g_contig_ptr);                    /* contiguous / GPU pool */
        if (gr) br_mem_region(mfd, (gr[7] - 0x1000u) & ~0xFFFu, gr[7] + 0x20000u);
        for (u32 i = 0; i < 64; i++) {                                    /* other stacks (best effort) */
            if (!g_br_threads[i].alive || g_br_threads[i].lwp == me) continue;
            if (br_peek(g_br_threads[i].lwp)) br_mem_region(mfd, (g_br_peek_gr[7] - 0x1000u) & ~0xFFFu, g_br_peek_gr[7] + 0x20000u);
        }
        close(mfd);
    }
}

static void br_say(const char *a, const char *b) {
    write(2, a, (u32)__builtin_strlen(a)); if (b) write(2, b, (u32)__builtin_strlen(b)); write(2, "\n", 1);
}

/* SIGUSR1: either "tell me your registers" (peek) or "mkd_pc wants a report". */
static void br_usr1_handler(int sig, void *info, void *uctx) {
    (void)sig; (void)info;
    if (g_br_peek_lwp && g_br_peek_lwp == br_gettid()) { if (uctx) br_peek_self(uctx); return; }
    if (!g_bridge || g_bridge->bug_req_seq == g_bridge->bug_ack_seq) return;
    if (__sync_lock_test_and_set(&g_br_busy, 1)) return;
    char dir[260], reason[64];
    memcpy(dir, (const char *)g_bridge->bug_dir, sizeof(dir) - 1); dir[sizeof(dir) - 1] = 0;
    memcpy(reason, (const char *)g_bridge->bug_reason, sizeof(reason) - 1); reason[sizeof(reason) - 1] = 0;
    u32 seq = g_bridge->bug_req_seq;
    br_say("[bugreport] writing report to ", dir);
    br_write(dir, reason[0] ? reason : "manual", 0, 0, 0, uctx ? (const u32 *)((u8 *)uctx + 20) : 0);
    br_say("[bugreport] done", 0);
    g_dbg3d_force = g_bridge->frame_seq + 1u; /* log every draw call of the next frame into the log */
    br_say("[bugreport] dumping draw calls of the next frame into the log", 0);
    g_br_dump_seq++;
    g_bridge->bug_ack_seq = seq;
    __sync_lock_release(&g_br_busy);
}

/* Fatal signal on any thread: write crash report, tell mkd_pc where it is, exit. */
static void br_crash(int sig, void *info, void *uctx) {
    u32 addr = info ? *(u32 *)((u8 *)info + 12) : 0;
    u32 code = info ? *(u32 *)((u8 *)info + 8) : 0;
    if (__sync_lock_test_and_set(&g_br_busy, 1)) { for (;;) usleep(100000); } /* another thread is reporting */
    char dir[64] = "bugreports/crash_";
    {
        u32 t = (u32)syscall(13, 0), n = 17; char b[11]; int i = 10; b[i] = 0;
        do { b[--i] = (char)('0' + t % 10u); t /= 10u; } while (t);
        while (b[i]) dir[n++] = b[i++];
        dir[n] = 0;
    }
    br_say("[bugreport] CRASH: ", br_signame(sig));
    br_say("[bugreport] writing crash report to ", dir);
    br_write(dir, "crash", sig, addr, code, uctx ? (const u32 *)((u8 *)uctx + 20) : 0);
    if (g_bridge) {
        memcpy((char *)g_bridge->crash_dir, dir, sizeof(dir));
        __sync_synchronize();
        g_bridge->crash_seq++;
    }
    br_say("[bugreport] crash report done", 0);
}

static void br_init(void) {
    g_br_pid = (u32)getpid();
    g_br_main_lwp = br_gettid();
    br_note_thread(1, 0x001EB3B7u); /* main CRT runs on the original thread with xbox tid 1 */
    static u32 sa[35];
    sa[0] = (u32)br_usr1_handler;
    sa[33] = 4u | 0x10000000u | SA_ONSTACK_; /* SA_SIGINFO | SA_RESTART | SA_ONSTACK */
    sigaction(BR_SIG_PEEK, sa, 0);
}
