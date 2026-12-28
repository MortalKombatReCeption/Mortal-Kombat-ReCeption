#include "krnl_shim.h"
#include <SDL.h>
#include <stdio.h>
#include <string.h>

/* Matches XINPUT_STATE layout from src/inject/xinput.h */
typedef struct {
    uint16_t wButtons;
    uint8_t  bAnalogButtons[8]; /* A B X Y BLACK WHITE LTRIGGER RTRIGGER */
    int16_t  sThumbLX, sThumbLY, sThumbRX, sThumbRY;
} pc_xinput_gamepad;

typedef struct {
    uint32_t dwPacketNumber;
    pc_xinput_gamepad Gamepad;
} pc_xinput_state;

static SDL_GameController *g_pads[4];
static uint32_t g_pkt[4];

/* Controllers keep the port they were given until unplugged; a newly connected
 * controller takes the lowest free port, so the first pad plugged in is Player 1. */
static int pad_slot_of(SDL_JoystickID id)
{
    for (int p = 0; p < 4; p++) {
        if (g_pads[p] && SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(g_pads[p])) == id) {
            return p;
        }
    }
    return -1;
}

static void pad_open_device(int device_index)
{
    if (!SDL_IsGameController(device_index)) return;
    if (pad_slot_of(SDL_JoystickGetDeviceInstanceID(device_index)) >= 0) return; /* already open */
    for (int p = 0; p < 4; p++) {
        if (!g_pads[p]) {
            g_pads[p] = SDL_GameControllerOpen(device_index);
            if (g_pads[p]) {
                fprintf(stderr, "[input] Controller \"%s\" -> Player %d\n",
                        SDL_GameControllerName(g_pads[p]), p + 1);
            }
            return;
        }
    }
}

void pc_input_init(void)
{
    for (int i = 0; i < SDL_NumJoysticks(); i++) {
        pad_open_device(i);
    }
}

void pc_input_shutdown(void)
{
    for (int i = 0; i < 4; i++) {
        if (g_pads[i]) {
            SDL_GameControllerClose(g_pads[i]);
            g_pads[i] = NULL;
        }
    }
}

void pc_input_poll_event(const void *ev_ptr)
{
    const SDL_Event *e = (const SDL_Event *)ev_ptr;
    if (e->type == SDL_CONTROLLERDEVICEADDED) {
        pad_open_device(e->cdevice.which);
    } else if (e->type == SDL_CONTROLLERDEVICEREMOVED) {
        int p = pad_slot_of(e->cdevice.which);
        if (p >= 0) {
            fprintf(stderr, "[input] Player %d controller disconnected\n", p + 1);
            SDL_GameControllerClose(g_pads[p]);
            g_pads[p] = NULL;
        }
    }
}

int pc_input_pad_count(void)
{
    int n = 0;
    for (int p = 0; p < 4; p++) n += (g_pads[p] != NULL);
    return n;
}

int pc_input_port_has_pad(uint32_t port)
{
    return port < 4 && g_pads[port] != NULL;
}

static uint8_t btn_u8(SDL_GameController *c, SDL_GameControllerButton b)
{
    return SDL_GameControllerGetButton(c, b) ? 0xFF : 0;
}

static uint8_t trig_u8(SDL_GameController *c, SDL_GameControllerAxis a)
{
    int v = SDL_GameControllerGetAxis(c, a);
    if (v <= 0) return 0;
    int scaled = (v * 255) / 32767;
    return (uint8_t)(scaled > 255 ? 255 : scaled);
}

uint32_t pc_XInputGetState(uint32_t port, void *out_state)
{
    if (port >= 4 || !g_pads[port] || !out_state) return 1167; /* ERROR_DEVICE_NOT_CONNECTED */
    SDL_GameController *c = g_pads[port];
    pc_xinput_state *st = (pc_xinput_state *)out_state;
    memset(st, 0, sizeof(*st));
    st->dwPacketNumber = ++g_pkt[port];

    uint16_t w = 0;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_DPAD_UP))         w |= 0x0001;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_DPAD_DOWN))       w |= 0x0002;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_DPAD_LEFT))       w |= 0x0004;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_DPAD_RIGHT))      w |= 0x0008;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_START))           w |= 0x0010;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_BACK))            w |= 0x0020;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_LEFTSTICK))       w |= 0x0040;
    if (SDL_GameControllerGetButton(c, SDL_CONTROLLER_BUTTON_RIGHTSTICK))      w |= 0x0080;
    st->Gamepad.wButtons = w;

    st->Gamepad.bAnalogButtons[0] = btn_u8(c, SDL_CONTROLLER_BUTTON_A);
    st->Gamepad.bAnalogButtons[1] = btn_u8(c, SDL_CONTROLLER_BUTTON_B);
    st->Gamepad.bAnalogButtons[2] = btn_u8(c, SDL_CONTROLLER_BUTTON_X);
    st->Gamepad.bAnalogButtons[3] = btn_u8(c, SDL_CONTROLLER_BUTTON_Y);
    st->Gamepad.bAnalogButtons[4] = btn_u8(c, SDL_CONTROLLER_BUTTON_RIGHTSHOULDER); /* Black */
    st->Gamepad.bAnalogButtons[5] = btn_u8(c, SDL_CONTROLLER_BUTTON_LEFTSHOULDER);  /* White */
    st->Gamepad.bAnalogButtons[6] = trig_u8(c, SDL_CONTROLLER_AXIS_TRIGGERLEFT);
    st->Gamepad.bAnalogButtons[7] = trig_u8(c, SDL_CONTROLLER_AXIS_TRIGGERRIGHT);

    int lx = SDL_GameControllerGetAxis(c, SDL_CONTROLLER_AXIS_LEFTX);
    int ly = -SDL_GameControllerGetAxis(c, SDL_CONTROLLER_AXIS_LEFTY);
    int rx = SDL_GameControllerGetAxis(c, SDL_CONTROLLER_AXIS_RIGHTX);
    int ry = -SDL_GameControllerGetAxis(c, SDL_CONTROLLER_AXIS_RIGHTY);
    if (lx > -8000 && lx < 8000) lx = 0;
    if (ly > -8000 && ly < 8000) ly = 0;
    if (rx > -8000 && rx < 8000) rx = 0;
    if (ry > -8000 && ry < 8000) ry = 0;
    if (ly > 32767) ly = 32767;
    if (ry > 32767) ry = 32767;
    st->Gamepad.sThumbLX = (int16_t)lx;
    st->Gamepad.sThumbLY = (int16_t)ly;
    st->Gamepad.sThumbRX = (int16_t)rx;
    st->Gamepad.sThumbRY = (int16_t)ry;
    return 0;
}
