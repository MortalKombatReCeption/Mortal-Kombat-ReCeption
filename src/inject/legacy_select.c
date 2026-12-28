/*
 * Secondary "Legacy Kombatants" character-select grid.
 *
 * Pressing LT + RT + BACK on the character select screen toggles between the
 * normal 24-character Deception grid and the Legacy Kombatants grid (the 11
 * MKDA fighters + 4 boss/NPC fighters already present in Deception's master
 * character table at 0x003F89E0).
 *
 * When toggled, each player's cursor stays at the same grid position, the
 * displayed fighter name updates immediately, and all legacy slots are marked
 * unlocked so they can be highlighted and locked in.
 */
#include "mod.h"

extern void pselect_tick(void);
extern void pselect_notify(int msg, int arg);
extern void pselect_set_slot(int player, int slot);

extern volatile u32 pselect_mode;
extern volatile u32 p1_slot;
extern volatile u32 p2_slot;
extern volatile u32 p1_state;
extern volatile u32 p2_state;
extern volatile u32 p1_char_id;
extern volatile u32 p2_char_id;
extern volatile u8  pad_base[];
extern const u32 pselect_slots[];    /* stride 10 dwords (0x28) */
extern const u32 pz_select_slots[];  /* stride 10 dwords (0x28) */

/* Master character IDs (indices into 0x003F89E0) mapped onto the 24 grid slots. */
static const u8 legacy_grid[24] = {
    30, /* JAX (mkda_jax) */
    31, /* RAIDEN (mkda_rayden) */
    32, /* QUAN CHI (mkda_quanchi) */
    33, /* KUNG LAO (mkda_kunglao) */
    34, /* JOHNNY CAGE (mkda_cage) */
    35, /* SONYA (mkda_sonya) */
    36, /* NITARA (mkda_nitara) */
    37, /* SHANG TSUNG (mkda_shang) */
    38, /* FROST (mkda_frost) */
    39, /* KITANA (mkda_kitana) */
    40, /* DRAHMIN (mkda_drahmin) */
    28, /* MONSTER (freak) */
    29, /* ONAGA (dragonking) */
    17, /* GHOST LIU KANG */
    26, /* YOUNG SHUJINKO */
    30, 31, 32, 33, 34, 35, 36, 37, 38
};

static u8 legacy_mode;

int mod_slot_to_char(int slot)
{
    if ((u32)slot > 0x29) slot = 0;
    if (legacy_mode && pselect_mode == 0 && (u32)slot < 24) {
        return legacy_grid[slot];
    }
    if (pselect_mode == 2) {
        return (int)pz_select_slots[slot * 10];
    }
    return (int)pselect_slots[slot * 10];
}

/* Original prologue of FUN_0017c7f0 (6 bytes) + jump to 0x0017c7f6. */
__attribute__((naked)) static int orig_is_char_locked(int char_id, int flag)
{
    __asm__ volatile(
        ".intel_syntax noprefix\n"
        "push ebp\n"
        "mov ebp, esp\n"
        "sub esp, 0x1c\n"
        "jmp 0x0017c7f6\n"
        ".att_syntax prefix\n"
    );
}

int mod_is_char_locked(int char_id, int flag)
{
    if (legacy_mode && pselect_mode == 0) {
        return 0; /* all legacy fighters unlocked */
    }
    return orig_is_char_locked(char_id, flag);
}

static u8 pad_combo_held[4];

/* Deception pad bits: PAD_L1 (LT)=0x4, PAD_R2 (RT)=0x2, PAD_SELECT (BACK)=0x100 */
#define MKD_COMBO_MASK 0x00000106u

void mod_pselect_frame(void)
{
    int i, toggled = 0;
    for (i = 0; i < 4; i++) {
        u32 held = *(volatile u32 *)(pad_base + i * 0x1c + 0x10);
        if (mod_legacy_request[i]) {
            mod_legacy_request[i] = 0;
            toggled = 1;
        }
        if ((held & MKD_COMBO_MASK) == MKD_COMBO_MASK) {
            if (!pad_combo_held[i]) {
                pad_combo_held[i] = 1;
                toggled = 1;
            }
        } else {
            pad_combo_held[i] = 0;
        }
    }
    if (toggled && pselect_mode == 0) {
        legacy_mode ^= 1;
        if (p1_state == 1) pselect_set_slot(0, (int)p1_slot);
        if (p2_state == 1) pselect_set_slot(1, (int)p2_slot);
        p1_char_id = (u32)mod_slot_to_char((int)p1_slot);
        p2_char_id = (u32)mod_slot_to_char((int)p2_slot);
        pselect_notify(0x1fa4, 0);
        pselect_notify(0x1fa4, 1);
    }
}

void mod_init(void) {}
