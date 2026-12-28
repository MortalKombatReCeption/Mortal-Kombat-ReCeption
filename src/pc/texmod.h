#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* HD texture replacement and dumping (see texmod.c / MODDING_REFERENCE.md). */
void     texmod_init(void);                 /* after mods_scan() */
bool     texmod_active(void);               /* replacements present or dumping on */
void     texmod_set_dump(int on);           /* GAME OPTIONS > EXTRAS > DUMP TEXTURES (live; new textures only) */
uint64_t texmod_hash(uint32_t w, uint32_t h, uint32_t fmt, const uint8_t *data, size_t bytes);
void     texmod_name(uint64_t hash, uint32_t w, uint32_t h, char *out, size_t out_sz);
void     texmod_dump(uint64_t hash, uint32_t w, uint32_t h, const uint8_t *bgra);
uint8_t *texmod_load(uint64_t hash, int *w, int *h);   /* RGBA8, free with texmod_free */
void     texmod_free(uint8_t *img);

/* Pictures of the mods' extra arenas (arena.ini "image ="), decoded for mkd_recomp (arena.inc.c) into
 * /dev/shm/mkd_arena_<line of MKD_MOD_ARENAS>.raw; after mods_export_env(). */
void     texmod_arena_images(void);

bool     texmod_write_png(const char *path, int w, int h, const uint8_t *rgb_bottom_up);
