/* mkd_threads.exe <process name>: for every thread of that (32-bit) process, print where it is: EIP and the code
 * addresses found on its stack, with module + offset. Runs as a separate process, so nothing that is stuck inside the
 * game (locks, a frozen thread) can stop it. Windows bring-up tool for mkd_recomp (src/recomp/win/build.sh). */
#include <windows.h>
#include <tlhelp32.h>
#include <psapi.h>
#include <stdio.h>
#include <string.h>

typedef unsigned int u32;
static HANDLE g_proc;
static struct { u32 base, size; char name[64]; } g_mod[256];
static int g_nmod;

static void load_modules(void)
{
    HMODULE m[256]; DWORD need = 0;
    if (!EnumProcessModulesEx(g_proc, m, sizeof m, &need, LIST_MODULES_ALL)) return;
    for (DWORD i = 0; i < need / sizeof(HMODULE) && g_nmod < 256; i++) {
        MODULEINFO mi;
        if (!GetModuleInformation(g_proc, m[i], &mi, sizeof mi)) continue;
        g_mod[g_nmod].base = (u32)(size_t)mi.lpBaseOfDll;
        g_mod[g_nmod].size = mi.SizeOfImage;
        GetModuleBaseNameA(g_proc, m[i], g_mod[g_nmod].name, sizeof g_mod[0].name);
        g_nmod++;
    }
}
static const char *where(u32 a, char *o, int n)
{
    if (a >= 0x10000u && a < 0x00660000u) { snprintf(o, n, "%08X(XBE)", a); return o; }
    if (a >= 0x01000000u && a < 0x08000000u) { snprintf(o, n, "%08X(game heap)", a); return o; }
    for (int i = 0; i < g_nmod; i++)
        if (a >= g_mod[i].base && a < g_mod[i].base + g_mod[i].size && g_mod[i].base != 0x10000u) {
            snprintf(o, n, "%08X(%s+%X)", a, g_mod[i].name, a - g_mod[i].base); return o;
        }
    snprintf(o, n, "%08X", a); return o;
}
static int is_code(u32 a)
{
    if (a >= 0x10000u && a < 0x00660000u) return 1;
    for (int i = 0; i < g_nmod; i++)
        if (a >= g_mod[i].base && a < g_mod[i].base + g_mod[i].size && g_mod[i].base != 0x10000u) return 1;
    return 0;
}
int main(int argc, char **argv)
{
    const char *name = argc > 1 ? argv[1] : "mkd_recomp.exe";
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS | TH32CS_SNAPTHREAD, 0);
    PROCESSENTRY32 pe; pe.dwSize = sizeof pe;
    DWORD pid = 0;
    for (BOOL ok = Process32First(snap, &pe); ok; ok = Process32Next(snap, &pe))
        if (!_stricmp(pe.szExeFile, name)) pid = pe.th32ProcessID;
    if (!pid) { printf("%s is not running\n", name); return 1; }
    g_proc = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, pid);
    if (!g_proc) { printf("cannot open process %lu (error %lu)\n", pid, GetLastError()); return 1; }
    load_modules();
    SYSTEMTIME st; GetLocalTime(&st);
    printf("== %s pid %lu at %02d:%02d:%02d, %d modules\n", name, pid, st.wHour, st.wMinute, st.wSecond, g_nmod);
    THREADENTRY32 te; te.dwSize = sizeof te;
    for (BOOL ok = Thread32First(snap, &te); ok; ok = Thread32Next(snap, &te)) {
        if (te.th32OwnerProcessID != pid) continue;
        HANDLE t = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | THREAD_QUERY_INFORMATION, FALSE, te.th32ThreadID);
        if (!t) { printf("thread %lu: cannot open (%lu)\n", te.th32ThreadID, GetLastError()); continue; }
        FILETIME c, e, k, u; unsigned long long cpu = 0;
        if (GetThreadTimes(t, &c, &e, &k, &u))
            cpu = (((unsigned long long)k.dwHighDateTime << 32 | k.dwLowDateTime) +
                   ((unsigned long long)u.dwHighDateTime << 32 | u.dwLowDateTime)) / 10000ULL;
        DWORD prev = SuspendThread(t);
        CONTEXT ctx; memset(&ctx, 0, sizeof ctx); ctx.ContextFlags = CONTEXT_FULL;
        BOOL got = GetThreadContext(t, &ctx);
        static u32 stk[2048]; SIZE_T rd = 0;
        if (got) ReadProcessMemory(g_proc, (void *)(size_t)ctx.Esp, stk, sizeof stk, &rd);
        ResumeThread(t);
        char w[96];
        printf("thread %lu: cpu %llu ms, suspend count %ld, priority %d\n", te.th32ThreadID, cpu, (long)prev, GetThreadPriority(t));
        if (!got) { printf("  no context (%lu)\n", GetLastError()); CloseHandle(t); continue; }
        printf("  EIP %s  ESP %08lX EBP %08lX  EAX %08lX EBX %08lX ECX %08lX EDX %08lX ESI %08lX EDI %08lX EFL %08lX\n",
               where(ctx.Eip, w, sizeof w), ctx.Esp, ctx.Ebp, ctx.Eax, ctx.Ebx, ctx.Ecx, ctx.Edx, ctx.Esi, ctx.Edi, ctx.EFlags);
        printf("  stack:");
        int shown = 0;
        for (u32 i = 0; i < rd / 4 && shown < 24; i++)
            if (is_code(stk[i])) { printf(" %s", where(stk[i], w, sizeof w)); shown++; }
        printf("\n");
        CloseHandle(t);
    }
    return 0;
}
