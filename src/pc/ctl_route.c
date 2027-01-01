/* ctl_route.c: see ctl_route.h. Both players "auto" = the old rules (0 pads: keyboard is P1; 1 pad: pad P1,
 * keyboard P2; 2+: pads only). A chosen device that is not connected counts as "auto" until it comes back; an
 * "auto" player takes the first controller nobody chose, else the keyboard if nobody chose it. */
#include <string.h>
#include "ctl_route.h"

#define AUTO (-3)
static int ctl_find(const char *c, char keys[4][CTL_KEYLEN])
{
    if (!c || !*c || !strcmp(c, "auto")) return AUTO;
    if (!strcmp(c, "keyboard")) return CTL_KB;
    for (int s = 0; s < 4; s++) if (keys[s][0] && !strcmp(keys[s], c)) return s;
    return AUTO;
}

void ctl_route(const char *p1, const char *p2, char keys[4][CTL_KEYLEN], int src[4])
{
    int r[2] = { ctl_find(p1, keys), ctl_find(p2, keys) }, npads = 0;
    for (int s = 0; s < 4; s++) { src[s] = -1; npads += keys[s][0] != 0; }
    if (r[0] == AUTO && r[1] == AUTO) {
        for (int p = 0; p < 4; p++) if (keys[p][0]) src[p] = p;
        if (npads < 2)
            for (int p = 0; p < 2; p++) if (src[p] < 0) { src[p] = CTL_KB; break; }
        return;
    }
    if (r[1] == r[0]) r[1] = AUTO;                 /* both chose the same device: player 2 falls back to auto */
    int used_pad[4] = {0}, used_kb = 0;
    for (int p = 0; p < 2; p++)
        if (r[p] != AUTO) { src[p] = r[p]; if (r[p] == CTL_KB) used_kb = 1; else used_pad[r[p]] = 1; }
    for (int p = 0; p < 2; p++) {
        if (r[p] != AUTO) continue;
        for (int s = 0; s < 4 && src[p] < 0 && src[p] != CTL_KB; s++)
            if (keys[s][0] && !used_pad[s]) { src[p] = s; used_pad[s] = 1; }
        if (src[p] == -1 && !used_kb) { src[p] = CTL_KB; used_kb = 1; }
    }
    for (int p = 2; p < 4; p++)
        for (int s = 0; s < 4 && src[p] < 0; s++)
            if (keys[s][0] && !used_pad[s]) { src[p] = s; used_pad[s] = 1; }
}
