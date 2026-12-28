#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    bool patched;
    bool widescreen;
    char mkd_data[512];
    char mkda_data[512];
} mkd_pc_config;

extern mkd_pc_config g_pc_cfg;

/* Xbox video flags (XDK) */
#define XC_VIDEO_FLAGS_WIDESCREEN 0x00000001u
#define XC_VIDEO_FLAGS_HDTV_720p  0x00000002u

uint32_t pc_XGetVideoFlags(void);
void pc_translate_xbox_path(const char *xbox_path, char *out, size_t out_sz);

/* Controller bridge (xinput_sdl.c) */
void pc_input_init(void);
void pc_input_shutdown(void);
void pc_input_poll_event(const void *sdl_event);
uint32_t pc_XInputGetState(uint32_t port, void *out_xinput_state);
int pc_input_pad_count(void);
int pc_input_port_has_pad(uint32_t port);
