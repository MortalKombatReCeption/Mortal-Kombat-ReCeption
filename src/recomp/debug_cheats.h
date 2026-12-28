#ifndef MKD_DEBUG_CHEATS_H
#define MKD_DEBUG_CHEATS_H

/*
 * Temporary / removable debug & cheat command module for MK: Deception recomp.
 *
 * To disable or remove later:
 *   1. Compile with -DMKD_ENABLE_DEBUG_CHEATS=0, OR
 *   2. Remove debug_cheats.c from src/recomp/Makefile and delete the
 *      #include "debug_cheats.h" + mkd_debug_cheats_tick() call in recomp_host.c.
 */

#ifndef MKD_ENABLE_DEBUG_CHEATS
#define MKD_ENABLE_DEBUG_CHEATS 1
#endif

#include "mkd_bridge.h"

/* Host 2D overlay quad emitter (implemented in recomp_host.c) */
void mkd_host_emit_overlay_quads(uint32_t rw_tex, const MkdVert2D *verts, uint32_t vert_count);

#if MKD_ENABLE_DEBUG_CHEATS
void mkd_debug_cheats_tick(MkdBridge *bridge);
/* GAME OPTIONS > CHEATS (cheatmenu.inc.c); loud = gong + toast (keyboard F1 / F2) */
void mkd_cheat_set_unlock(MkdBridge *bridge, int on, int loud);
void mkd_cheat_set_auto_fatality(MkdBridge *bridge, int on, int loud);
int  mkd_cheat_unlock_on(void);
int  mkd_cheat_auto_fatality_on(void);
#else
static inline void mkd_debug_cheats_tick(MkdBridge *bridge) { (void)bridge; }
static inline void mkd_cheat_set_unlock(MkdBridge *bridge, int on, int loud) { (void)bridge; (void)on; (void)loud; }
static inline void mkd_cheat_set_auto_fatality(MkdBridge *bridge, int on, int loud) { (void)bridge; (void)on; (void)loud; }
static inline int  mkd_cheat_unlock_on(void) { return 0; }
static inline int  mkd_cheat_auto_fatality_on(void) { return 0; }
#endif

#endif /* MKD_DEBUG_CHEATS_H */
