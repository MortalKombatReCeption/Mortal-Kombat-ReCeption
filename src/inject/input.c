/*
 * Legacy Kombatants: LT + RT + BACK opens a secondary character-select grid.
 *
 * Input side (this file): every XInputGetState call made by the game goes
 * through mod_XInputGetState. We track each controller port independently, so
 * the combo works on all 4 ports and survives hot-plugging (state resets when
 * a pad stops answering).
 *
 * Select-screen side (legacy_select.c): consumes mod_legacy_request[] while
 * the character select is active.
 */
#include "xinput.h"
#include "mod.h"

#define TRIGGER_THRESHOLD 0x40     /* analog triggers are 0..255 */
#define MAX_PORTS 4

volatile u8 mod_legacy_request[MAX_PORTS]; /* set once per press, cleared by consumer */
static u8 combo_held[MAX_PORTS];
static HANDLE port_handle[MAX_PORTS];

static int port_of(HANDLE h)
{
    int i, free_slot = -1;
    for (i = 0; i < MAX_PORTS; i++) {
        if (port_handle[i] == h) return i;
        if (!port_handle[i] && free_slot < 0) free_slot = i;
    }
    if (free_slot >= 0) port_handle[free_slot] = h;
    return free_slot;
}

static int combo_down(const XINPUT_GAMEPAD *g)
{
    return g->bAnalogButtons[XPAD_LTRIGGER] >= TRIGGER_THRESHOLD &&
           g->bAnalogButtons[XPAD_RTRIGGER] >= TRIGGER_THRESHOLD &&
           (g->wButtons & XINPUT_GAMEPAD_BACK);
}

u32 __attribute__((stdcall)) mod_XInputGetState(HANDLE dev, XINPUT_STATE *st)
{
    u32 r = XInputGetState(dev, st);
    int p = port_of(dev);
    if (p < 0) return r;
    if (r != 0) {                      /* pad removed / not connected */
        combo_held[p] = 0;
        port_handle[p] = 0;
        return r;
    }
    if (combo_down(&st->Gamepad)) {
        if (!combo_held[p]) {          /* rising edge only */
            combo_held[p] = 1;
            mod_legacy_request[p] = 1;
        }
        /* swallow BACK while the combo is held so the game doesn't treat it as "go back" */
        st->Gamepad.wButtons &= ~XINPUT_GAMEPAD_BACK;
    } else {
        combo_held[p] = 0;
    }
    return r;
}
