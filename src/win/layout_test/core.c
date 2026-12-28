/* Windows layout test: what mkd_recomp needs from a 32-bit process. Writes layout_test.txt next to the exe. */
#include <windows.h>
#include <stdio.h>
static FILE *f;
static int bad;
static void ok(int c, const char *what) { fprintf(f, "%s  %s\n", c ? "OK  " : "FAIL", what); if (!c) bad++; }
static DWORD WINAPI th(LPVOID p) { *(volatile int *)p = 1; return 0; }
__declspec(dllexport) void mkd_recomp_main(void)
{
    char path[MAX_PATH], *s;
    GetModuleFileNameA(NULL, path, MAX_PATH);
    if ((s = strrchr(path, '\\'))) strcpy(s + 1, "layout_test.txt");
    f = fopen(path, "w");
    if (!f) ExitProcess(5);
    HMODULE exe = GetModuleHandleA(NULL);
    fprintf(f, "exe at %p, test dll at %p\n", (void *)exe, (void *)GetModuleHandleA("layout_test.dll"));
    ok(exe == (HMODULE)0x10000, "starter .exe loaded at 0x00010000");
    MEMORY_BASIC_INFORMATION mi;
    size_t a = 0x10000; int holes = 0;
    while (a < 0x08000000) {                       /* everything 0x10000..0x08000000 should belong to the exe */
        if (!VirtualQuery((void *)a, &mi, sizeof mi)) break;
        if (mi.AllocationBase != (void *)exe) { holes++; fprintf(f, "      not ours: %p size %lx\n", mi.BaseAddress, (unsigned long)mi.RegionSize); }
        a = (size_t)mi.BaseAddress + mi.RegionSize;
    }
    ok(holes == 0, "0x00010000..0x08000000 is all the exe's image");
    DWORD old;
    ok(VirtualProtect((void *)0x10000, 0x08000000 - 0x10000, PAGE_EXECUTE_READWRITE, &old), "make it read/write/execute");
    volatile unsigned char *p = (unsigned char *)0x11000;
    p[0] = 0xC3;                                    /* ret */
    ((void (*)(void))0x11000)();                    /* run code written there */
    *(volatile unsigned *)0x07FFF000 = 0x12345678;
    ok(*(volatile unsigned *)0x07FFF000 == 0x12345678, "write + run code in the XBE area, write at the end of the arena");
    void *hi = VirtualAlloc((void *)0x80000000, 0x04000000, MEM_RESERVE | MEM_COMMIT, PAGE_EXECUTE_READWRITE);
    fprintf(f, "      contiguous block at %p\n", hi);
    ok(hi == (void *)0x80000000, "64 MB at 0x80000000 (needs 64-bit Windows + large address aware)");
    if (hi) { *(volatile unsigned *)0x83FFFFFC = 1; }
    DWORD slot = TlsAlloc();
    TlsSetValue(slot, (void *)0xCAFEBABE);
    unsigned v = 0;
    if (slot < 64) __asm__ volatile("movl %%fs:(%1), %0" : "=r"(v) : "r"(0xE10 + 4 * slot));
    fprintf(f, "      TLS slot %lu\n", slot);
    ok(v == 0xCAFEBABE, "TLS slot readable through fs: (used to replace the Xbox fs: fields)");
    volatile int done = 0;
    HANDLE h = CreateThread(NULL, 0, th, (LPVOID)&done, 0, NULL);
    WaitForSingleObject(h, 5000);
    ok(done, "threads still start after the exe's image was overwritten");
    SYSTEM_INFO si; GetNativeSystemInfo(&si);
    OSVERSIONINFOA ov = { sizeof ov }; GetVersionExA(&ov);
    fprintf(f, "Windows %lu.%lu build %lu, %s\n", ov.dwMajorVersion, ov.dwMinorVersion, ov.dwBuildNumber,
            si.wProcessorArchitecture == PROCESSOR_ARCHITECTURE_AMD64 ? "64-bit" : "32-bit");
    fprintf(f, bad ? "\n%d check(s) FAILED\n" : "\nALL OK\n", bad);
    fclose(f);
    MessageBoxA(NULL, bad ? "Some checks failed: see layout_test.txt" : "All checks passed (layout_test.txt)", "MKD Windows layout test", MB_OK);
    ExitProcess(0);
}
