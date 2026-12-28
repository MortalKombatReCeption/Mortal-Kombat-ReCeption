#ifndef BUGREPORT_PC_H
#define BUGREPORT_PC_H
#include "../recomp/mkd_bridge.h"
#include <SDL.h>
#include <sys/types.h>
#include "proc.h"

void bugreport_pc_init_logging(void);       /* tee stdout/stderr to bugreports/last_run.log */
void bugreport_pc_install_handlers(void);   /* SIGUSR1 = request report, crash handlers */
void bugreport_pc_attach(MkdBridge *br, mkd_proc child, SDL_Window *win, int headless);
int  bugreport_pc_request(const char *kind); /* "manual", "hang", ... */
int  bugreport_pc_tick(int in_movie);        /* returns 0 when the game process is gone */
void bugreport_pc_frame_rendered(void);      /* call after rendering, before SwapWindow */

#endif
