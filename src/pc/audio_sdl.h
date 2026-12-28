#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "../recomp/mkd_bridge.h"

/* Stream Xbox IMA ADPCM (.msx) & .mbx sound banks, 3D panned SFX, and voice acting via SDL2 audio. */
bool pc_audio_init(const char *msx_path);
void pc_audio_play_sfx(const char *bank, uint32_t sfx_idx, float vol);
void pc_audio_process_bridge(MkdBridge *bridge);
void audio_set_log(int on);                 /* GAME OPTIONS > EXTRAS > LOG SOUNDS (live) */
void pc_audio_shutdown(void);

/* mkd_pc --dump-audio [dir] [bank ...]: original samples as <dir>/<bank>/<sid>.wav + events.txt.
 * n_only == 0 dumps every bank (about 2.7 GB). */
int pc_audio_dump_all(const char *out_dir, const char *const *only, int n_only);
