/* mkd_recomp.exe for Windows: owns 0x10000..0x08000000 (XBE + game heap) through an uninitialised section, then
 * starts the recomp in mkd_recomp_core.dll (linked high). Built with -nostdlib (no C runtime, no TLS callbacks):
 * the core maps the XBE over this whole image, this code included. See docs/WINDOWS_PORT.md. */
#include <windows.h>
__asm__(".section .xbox,\"bw\"\n\t.globl _xbox_space\n_xbox_space:\n\t.space 0x07FEF000\n\t.text\n");
void __stdcall start(void)
{
    HMODULE m = LoadLibraryA("mkd_recomp_core.dll");
    if (!m) {
        MessageBoxA(NULL, "mkd_recomp_core.dll is missing or can't be loaded.", "mkd_recomp", MB_OK | MB_ICONERROR);
        ExitProcess(2);
    }
    void (*run)(void) = (void (*)(void))GetProcAddress(m, "mkd_recomp_main");
    if (!run) ExitProcess(3);
    run();                       /* never returns */
    ExitProcess(4);
}
