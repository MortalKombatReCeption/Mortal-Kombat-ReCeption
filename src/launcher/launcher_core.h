#pragma once
/* UI-independent launcher logic, shared by the GTK (Linux) and future Win32 front ends. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    bool widescreen;
    bool fullscreen;
    bool skip_intro;
    bool dump_textures;
    bool log_audio;
    bool use_mods;        /* false = vanilla game, no mods at all */
    bool custom_arenas;   /* arenas from mods (arena.ini) in the arena list; default on */
    bool fatality_list;   /* pause menu move list: fatality inputs + distance */
    bool unlock_npcs;     /* select screen: Onaga, Monster, Ghost + the hidden MKDA fighters */
    unsigned res_w, res_h; /* "resolution" (src/recomp/display_modes.h); shared with the game's GAME OPTIONS > DISPLAY */
    /* Controls tab = GAME OPTIONS > CONTROLLER SLOTS: "auto", "keyboard" or a controller key "<SDL GUID>#<n>"
     * (src/pc/ctl_route.h), plus the controller's name so an unplugged choice can still be shown */
    char dev[2][72], dev_name[2][64];
    char btn[16];            /* button icons: auto | xbox | ps2 | gamecube (themes in <game>/buttons/) */
} LauncherSettings;

/* Folder that holds run.sh / mkd_pc (the launcher's own folder). */
const char *lc_game_dir(void);
void lc_init(const char *argv0);

bool lc_have_game_files(void);           /* orig/mkd/default.xbe present */
const char *lc_disc_dir(void);           /* <game>/orig/mkd */

void lc_load_settings(LauncherSettings *s);
bool lc_save_settings(const LauncherSettings *s);

/* Starts the game. Returns the child pid (> 0) or -1. */
intptr_t lc_launch_game(void);
