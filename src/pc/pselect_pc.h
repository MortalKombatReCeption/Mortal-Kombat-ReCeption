#pragma once
#include <stdbool.h>
#include <stdint.h>

void pc_pselect_init(void);
void pc_pselect_shutdown(void);
void pc_pselect_update(uint32_t pad_buttons, uint8_t lt, uint8_t rt, bool patched);
void pc_pselect_render(float virt_w, float virt_h);
