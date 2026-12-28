/* Injected code is linked as one flat image starting at __mod_base (MODCODE section VA). */
OUTPUT_FORMAT("elf32-i386")
ENTRY(mod_init)
SECTIONS
{
  . = __mod_base;
  .text   : { *(.text.stubs) *(.text .text.*) }
  .rodata : { *(.rodata .rodata.*) }
  .data   : { *(.data .data.*) }
  __mod_file_end = .;
  .bss    : { *(.bss .bss.* COMMON) }
  __mod_end = .;
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
