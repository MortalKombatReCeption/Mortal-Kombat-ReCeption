#pragma once
#include "xinput.h"

extern volatile u8 mod_legacy_request[4];

/* Legacy roster entry: points at assets Deception already ships (art/mkda_*.ssf). */
typedef struct {
    const char *name;     /* display name                      */
    const char *asset;    /* base asset name, e.g. "mkda_frost" */
} legacy_fighter;

extern const legacy_fighter mod_legacy_roster[];
extern const int mod_legacy_roster_count;
