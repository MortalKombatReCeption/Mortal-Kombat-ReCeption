/* Which device plays as which game port (launcher Controls tab, GAME OPTIONS > CONTROLLER SLOTS).
 * A player's setting is "auto", "keyboard" or a controller key "<SDL GUID>#<n>" (n = how many game controllers with
 * the same GUID come before it in SDL's device order, so two identical pads are told apart). */
#ifndef MKD_CTL_ROUTE_H
#define MKD_CTL_ROUTE_H
#define CTL_KEYLEN 72
#define CTL_KB (-2)
/* keys[s] = key of the controller in input slot s ("" = empty); src[p] = slot, CTL_KB or -1 for game port p */
void ctl_route(const char *p1, const char *p2, char keys[4][CTL_KEYLEN], int src[4]);
#endif
