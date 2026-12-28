#include <stdint.h>
#include <string.h>
/* harness stand-in for xinput_sdl.c (recomp_sfd.c's skip check): no pad */
uint32_t pc_XInputGetState(uint32_t port, void *state) { (void)port; if (state) memset(state, 0, 16); return 1167; }
