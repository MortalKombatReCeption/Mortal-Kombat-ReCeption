#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Any FFmpeg-readable audio file -> malloc'd interleaved stereo S16 at 48 kHz. */
int16_t *audio_decode_file_48k(const char *path, uint32_t *out_frames);

/* Plain 16-bit PCM .wav writer. */
bool audio_write_wav(const char *path, const int16_t *pcm, uint32_t frames, uint32_t ch, uint32_t rate);
