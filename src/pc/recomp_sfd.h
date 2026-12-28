#ifndef MKD_RECOMP_SFD_H
#define MKD_RECOMP_SFD_H

#include <SDL2/SDL.h>
#include <stdint.h>

/*
 * Plays a CRI Sofdec (.sfd) video using FFmpeg (libavformat/libavcodec/libswscale/libswresample)
 * and renders it to the active SDL2/OpenGL window with SDL2 audio output.
 * Returns 1 if the user pressed Skip (Start/A/Enter/Space/Click),
 * 0 if the video finished naturally, or -1 if the user closed the window (SDL_QUIT).
 */
int recomp_sfd_play(SDL_Window *win, const char *path, int loop);

#endif /* MKD_RECOMP_SFD_H */

/* Returns 1 (and logs) if the "skip intro movies" setting skips this movie. */
int recomp_sfd_skip_intro(const char *path);

#include "../recomp/mkd_bridge.h"
/* the looping main-menu movie's current frame as a GL texture (MkdBridge.loop_path), 0 = none */
unsigned recomp_loop_movie_tex(const MkdBridge *br);
