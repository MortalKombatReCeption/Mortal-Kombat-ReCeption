/* layout_test.exe (prototype of mkd_recomp.exe): owns 0x10000..0x08000000 for the XBE + game arena, starts layout_test.dll (linked high) */
#include <windows.h>
__asm__(".section .xbox,\"bw\"\n\t.globl _xbox_space\n_xbox_space:\n\t.space 0x07FEF000\n\t.text\n");
void __stdcall start(void)
{
    HMODULE m = LoadLibraryA("layout_test.dll");
    if (!m) ExitProcess(2);
    void (*run)(void) = (void (*)(void))GetProcAddress(m, "mkd_recomp_main");
    if (!run) ExitProcess(3);
    run();                       /* never returns; this image is overwritten by the XBE */
    ExitProcess(4);
}
