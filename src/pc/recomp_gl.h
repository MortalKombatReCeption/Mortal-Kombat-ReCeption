#ifndef MKD_RECOMP_GL_H
#define MKD_RECOMP_GL_H

#include "../recomp/mkd_bridge.h"

/*
 * Renders one frame from the 32-bit recomp shared-memory bridge:
 *   1. Clears color + depth buffers using br->clear_color
 *   2. Renders 3D indexed meshes (cmds3d / verts3d / indices3d) with depth testing
 *   3. Renders 2D UI / HUD / text quads (cmds / verts / indices) in orthographic space
 *   4. Acknowledges br->frame_seq via br->ack_seq
 */
void recomp_render_frame(MkdBridge *br, int win_w, int win_h);
/* picture shape (16/9 or 4/3): a window of another shape gets black bars instead of a stretched picture; 0 = fill */
void recomp_gl_set_aspect(float aspect);
/* GL texture for MKD_TEX_MOVIE draws (the looping menu movie); set by mkd_pc (recomp_loop_movie_tex), NULL = none */
extern unsigned (*recomp_movie_tex_fn)(const MkdBridge *br);

#endif /* MKD_RECOMP_GL_H */
