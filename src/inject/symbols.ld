/* Game symbols (Deception 4D570019). Names from Ghidra + XbSymbolDatabase. */
XInputGetState   = 0x00378fcc;

/* p_select module */
pselect_tick     = 0x0017a1c0;
pselect_notify   = 0x0015b8c0;
pselect_set_slot = 0x0017aca0;
pselect_mode     = 0x00471b24;  /* 0=normal, 1=chess, 2=puzzle */
p1_slot          = 0x00471b1c;
p2_slot          = 0x00471b18;
p1_state         = 0x00620fcc;
p2_state         = 0x00621038;
p1_char_id       = 0x00621018;
p2_char_id       = 0x00621084;
pad_base         = 0x0062109c;  /* 4 * 0x1c bytes; +0x10 = held, +0x14 = pressed */
pselect_slots    = 0x003f9210;  /* 24 * 0x28 bytes */
pz_select_slots  = 0x003f95d0;  /* 12 * 0x28 bytes */
