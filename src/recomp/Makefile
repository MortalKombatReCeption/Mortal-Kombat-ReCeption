# clang + lld by default (the Windows build in win/ uses the same clang flags); `make CC=gcc LD=ld` still works.
# -march=i686: x87 floating point, no SSE (the XBE calls our hooks with a 4-byte aligned stack).
# --image-base: keep the program above the Xbox range 0x10000..0x08000000 (lld would put it at 0x400000).
CC = clang
LD = ld.lld
CFLAGS = -m32 -march=i686 -mstackrealign -O2 -ffreestanding -fno-pic -fno-pie -fno-stack-protector -fno-math-errno -Wall

OBJS = ../../build/recomp/recomp_host.o ../../build/recomp/debug_cheats.o

../../build/recomp/mkd_recomp: recomp_host.c bugreport.inc.c locks.inc.c modpatch.inc.c roster.inc.c classic.inc.c mka.inc.c mkarena.inc.c arena.inc.c arenazone.inc.c mkanis.inc.c arenamove.inc.c freecam.inc.c limbcut.inc.c fatlist.inc.c fatprops.inc.c plugins.inc.c cheatmenu.inc.c menukreate.inc.c kreate.inc.c fatpractice.inc.c vscpu.inc.c cpu_box.h modprops.inc.c shadow.inc.c debug_cheats.c debug_cheats.h mkd_bridge.h xasm.h
	mkdir -p ../../build/recomp
	$(CC) $(CFLAGS) -c recomp_host.c -o ../../build/recomp/recomp_host.o
	$(CC) $(CFLAGS) -c debug_cheats.c -o ../../build/recomp/debug_cheats.o
	$(LD) -m elf_i386 --image-base=0x08048000 -dynamic-linker /lib32/ld-linux.so.2 \
		$(OBJS) /lib32/libc.so.6 -o $@
