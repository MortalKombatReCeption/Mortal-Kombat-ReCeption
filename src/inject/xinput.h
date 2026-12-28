#pragma once
/* Xbox XDK XInput types (layout from the public XDK headers). */
typedef unsigned char  u8;
typedef unsigned short u16;
typedef unsigned int   u32;
typedef void *HANDLE;

typedef struct {
    u16 wButtons;           /* digital: dpad, start, back, thumb clicks */
    u8  bAnalogButtons[8];  /* A B X Y BLACK WHITE LTRIGGER RTRIGGER (0-255) */
    short sThumbLX, sThumbLY, sThumbRX, sThumbRY;
} XINPUT_GAMEPAD;

typedef struct {
    u32 dwPacketNumber;
    XINPUT_GAMEPAD Gamepad;
} XINPUT_STATE;

#define XINPUT_GAMEPAD_DPAD_UP     0x0001
#define XINPUT_GAMEPAD_DPAD_DOWN   0x0002
#define XINPUT_GAMEPAD_DPAD_LEFT   0x0004
#define XINPUT_GAMEPAD_DPAD_RIGHT  0x0008
#define XINPUT_GAMEPAD_START       0x0010
#define XINPUT_GAMEPAD_BACK        0x0020
#define XINPUT_GAMEPAD_LEFT_THUMB  0x0040
#define XINPUT_GAMEPAD_RIGHT_THUMB 0x0080

enum { XPAD_A, XPAD_B, XPAD_X, XPAD_Y, XPAD_BLACK, XPAD_WHITE, XPAD_LTRIGGER, XPAD_RTRIGGER };

/* Real XDK function inside the game (address supplied by symbols.ld). */
extern u32 __attribute__((stdcall)) XInputGetState(HANDLE dev, XINPUT_STATE *st);
