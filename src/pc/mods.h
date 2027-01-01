#pragma once
/*
 * Mod manager (shared by mkd_pc and mkd_launcher).
 *
 * Layout (all relative to the game folder):
 *   mods/<id>/mod.ini          [mod] name= author= version= description= requires=
 *                              requires = <mod id>[, <mod id>...]: the mod only loads while every
 *                              listed mod is installed and switched on (character editor copies of
 *                              imported fighters use their source mod's sounds / art / moves)
 *   mods/<id>/files/...        replaces D:\... (same folder structure as orig/mkd)
 *   mods/<id>/patches/<x>.ini  code / data patches (see MODDING_REFERENCE.md)
 *   mods/<id>/audio/...        single sound / music replacements
 *   mods/<id>/textures/...     HD texture replacements
 *   mods/<id>/code/            old mod code: no longer run (the game logs it)
 *   mods/load_order.txt        one mod id per line; lower lines win; "-id" = disabled
 *
 * Folders without mod.ini are ignored (mods/movies is the older movie-override folder).
 */
#include <stdbool.h>
#include <stddef.h>

#define MODS_MAX 256
/* group folders the fighter importer puts its mods into (a folder without mod.ini is a group) */
#define MODS_GROUP_DA  "Deadly Alliance"
#define MODS_GROUP_MKA "Armageddon"

typedef struct {
    char id[64];          /* folder name */
    char group[64];       /* group folder it sits in (mods/<group>/<id>, e.g. "Armageddon"), "" = mods/<id> */
    char name[96];
    char author[64];
    char version[32];
    char description[256];
    char dir[800];        /* absolute path of mods/<id> */
    char requires[256];   /* mod ids this mod needs, comma / space separated */
    char missing[64];     /* first required mod that is missing or off ("" = none) */
    bool wanted;          /* switched on in load_order.txt (the user's choice) */
    bool enabled;         /* active: wanted and every required mod active */
} ModInfo;

/* Scan mods/ under base_dir ("" or NULL = current dir). Returns number of mods found. */
int  mods_scan(const char *base_dir);
/* Vanilla mode (launcher "Use mods" off, or MKD_NO_MODS=1): mkd_pc loads no mods at all. */
int  mods_vanilla(void);
int  mods_count(void);
ModInfo *mods_get(int i);              /* in load order: index 0 loads first, last wins */
int  mods_enabled_count(void);

/* Recompute `enabled` from `wanted` + requires (call after changing `wanted`). */
void mods_check_requires(void);

/* Reorder / toggle (launcher: flip `wanted`, then mods_check_requires), then save load_order.txt. */
void mods_move(int i, int delta);
bool mods_save_order(void);

/* Custom code in the mod's code/ folder: number of readable .c files, and of compiled .elf files the game would
 * load (one with a .c of the same name is ignored). */
void mods_code_info(const ModInfo *m, int *n_source, int *n_compiled);

/* Look up rel ("sndsxbox/x.msx", any case, / or \) in enabled mods, last one wins.
 * sub is the mod subfolder ("files", "audio", "textures"). Writes the real path. */
bool mods_resolve(const char *sub, const char *rel, char *out, size_t out_sz);

/* Exposes the enabled mod folders to mkd_recomp via MKD_MOD_DIRS (newline separated,
 * highest priority first). */
void mods_export_env(void);

/* Case-insensitive path fix-up of the components after prefix_len. Returns true if it exists. */
bool mods_fix_case(char *path, size_t prefix_len);
