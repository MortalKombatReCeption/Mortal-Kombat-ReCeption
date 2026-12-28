/* Inline-assembly helpers that build with both gcc (Linux) and clang (Windows, llvm-mingw).
 * - XJMP / XCALL / XJBE: jump or call to a fixed XBE address. Written as an indirect jump through a pointer that
 *   sits next to it in .data (the same encoding in AT&T and Intel syntax blocks); clang refuses `jmp 0xADDR`.
 *   Flags and stack are left exactly as a direct jump / call would leave them.
 * - ASM_NAME(x): give a C symbol that assembly refers to (or a label defined in assembly) the plain name x on every
 *   platform (Windows C names otherwise get a leading underscore). */
#ifndef MKD_XASM_H
#define MKD_XASM_H
#define XJMP(a)  ".byte 0xFF,0x25\n.long 1000f\n.pushsection .data\n1000: .long " a "\n.popsection\n"
#define XCALL(a) ".byte 0xFF,0x15\n.long 1000f\n.pushsection .data\n1000: .long " a "\n.popsection\n"
#define XJBE(a)  "ja 1001f\n" XJMP(a) "1001:\n"
#define ASM_NAME(x) __asm__(#x)
#endif
