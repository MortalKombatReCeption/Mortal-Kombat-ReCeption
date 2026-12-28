/* Xbox critical sections (kernel 277 / 291 / 294). They used to be no-ops, although the game's worker threads
 * really run at the same time here: the sound library's "finished objects" queue (push 0x291570, pop 0x2915D0)
 * then lost updates and handed deleted objects to the per-frame update (crashes at 0x290C03 / 0x1E6D96).
 * RTL_CRITICAL_SECTION, 28 bytes: 16 event header (last word used as our waiter count), LockCount, RecursionCount,
 * owner (0 = free). Owner = the glibc thread pointer (gs:0), so DPC timer threads without a TEB work too.
 * MKD_NO_LOCKS=1 = the old no-ops, MKD_TEST_LOCKS=1 = stress test of the game's queue at frame 300. */
typedef struct { u32 ev[3]; u32 waiters; i32 lock_count; u32 rec; u32 owner; } XCrit;
static int g_no_locks;
static u32 g_lock_contended, g_lock_stolen;
#ifdef MKD_WIN
static inline u32 lk_me(void) { return px_thread_key(); }
#else
static inline u32 lk_me(void) { u32 v; __asm__ volatile("mov %%gs:0, %0" : "=r"(v)); return v; }
#endif

static void __attribute__((stdcall)) shim_RtlInitCrit(XCrit *cs)
{
    if (cs) { memset(cs, 0, sizeof *cs); cs->lock_count = -1; }
}
static void __attribute__((stdcall)) shim_RtlEnterCrit(XCrit *cs)
{
    u32 me = lk_me(), cur = 0;
    if (g_no_locks || !cs) return;
    if (__atomic_load_n(&cs->owner, __ATOMIC_RELAXED) == me) { cs->rec++; return; }
    if (!__atomic_compare_exchange_n(&cs->owner, &cur, me, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
        int ms[2] = { 0, 1000000 };                       /* timespec: 1 ms */
        __atomic_add_fetch(&g_lock_contended, 1, __ATOMIC_RELAXED);
        __atomic_add_fetch(&cs->waiters, 1, __ATOMIC_SEQ_CST);
        for (u32 n = 0, naps = 0; ; n++) {
            cur = 0;
            if (__atomic_compare_exchange_n(&cs->owner, &cur, me, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) break;
            if (n < 100u) { __asm__ volatile("pause"); continue; }
            syscall(240 /* futex */, &cs->owner, 128 /* WAIT | PRIVATE */, cur, ms, 0, 0);
            if (++naps == 8000u) {                        /* some 8 s: never hang where the no-op locks didn't */
                printf("[locks] %08X held too long (owner %08X), waiting thread %08X goes on from %08X\n", (u32)cs, cur, me, (u32)__builtin_return_address(0));
                __atomic_store_n(&cs->owner, me, __ATOMIC_SEQ_CST);
                g_lock_stolen++;
                break;
            }
        }
        __atomic_sub_fetch(&cs->waiters, 1, __ATOMIC_SEQ_CST);
    }
    cs->rec = 1;
    cs->lock_count = 0;
}
static void __attribute__((stdcall)) shim_RtlLeaveCrit(XCrit *cs)
{
    if (g_no_locks || !cs || cs->owner != lk_me()) return;
    if (--cs->rec) return;
    u32 w = cs->waiters;                                  /* before the release: the owner may free it right after */
    cs->lock_count = -1;
    __atomic_store_n(&cs->owner, 0, __ATOMIC_SEQ_CST);
    if (w) syscall(240 /* futex */, &cs->owner, 129 /* WAKE | PRIVATE */, 1, 0, 0, 0);
}
/* 0x28D420, the sound library's condition wait (its callers re-check in a loop): events are not emulated, so it
 * would spin on the lock and starve the other side. */
static void __attribute__((fastcall)) shim_cond_wait(void *cond, u32 edx, XCrit *cs)
{
    (void)cond; (void)edx;
    shim_RtlLeaveCrit(cs);
    usleep(500u);
    shim_RtlEnterCrit(cs);
}

#define LKT_N 3000000u
static u32 g_lkt_q[0x40];
static void *lkt_producer(void *p)
{
    typedef void (__attribute__((fastcall)) *push_t)(u32 *, u32, u32);
    (void)p;
    for (u32 i = 1; i <= LKT_N; i++) ((push_t)0x00291570u)(g_lkt_q, 0, i);
    return 0;
}
static void lk_test(void)
{
    typedef u8 (__attribute__((fastcall)) *pop_t)(u32 *, u32, u32 *);
    static u32 ring[256];
    shim_RtlInitCrit((XCrit *)g_lkt_q);
    g_lkt_q[0x28 / 4] = (u32)ring; g_lkt_q[0x2C / 4] = g_lkt_q[0x30 / 4] = (u32)(ring + 256);
    u32 th = 0, next = 1, bad = 0, first = 0, got = 0, empty = 0, c0 = g_lock_contended;
    pthread_create(&th, 0, lkt_producer, 0);
    while (next <= LKT_N && empty < 3000u && got < 2u * LKT_N) {
        u32 v = 0;
        if (!((pop_t)0x002915D0u)(g_lkt_q, 0, &v)) { empty++; usleep(100u); continue; }
        empty = 0; got++;
        if (v != next) { if (!bad++) first = got; next = v; }
        next++;
    }
    printf("[locks] queue test, locks %s: %u taken, %u WRONG (first at %u), last %u of %u, contended %u, stolen %u\n",
           g_no_locks ? "off" : "on", got, bad, first, next - 1u, LKT_N, g_lock_contended - c0, g_lock_stolen);
}
