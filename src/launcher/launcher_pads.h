#pragma once
/* Game controllers for the launcher's Controls tab. SDL2 is loaded at run time (the same SDL2 library the game uses,
 * next to the launcher), so the launcher builds without it and still runs if it is missing. */
#include <stdbool.h>

#define LP_MAX 8
typedef struct {
    char key[72];     /* "<SDL GUID>#<n>": the same key mkd_pc uses (src/pc/ctl_route.h) */
    char name[64];    /* shown name; identical names get " 2", " 3" */
    bool pressed;     /* a button / trigger / stick is held right now */
} LpPad;

bool lp_init(void);                 /* false = no SDL2 found (the tab then says so) */
int  lp_poll(LpPad out[LP_MAX]);    /* connected game controllers, in SDL's device order */
