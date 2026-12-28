/* Display modes of GAME OPTIONS > DISPLAY (src/recomp/cheatmenu.inc.c) and mkd_pc (src/pc/main.c), shared so both
 * sides agree on what a resolution number means. Plain data: also included by the freestanding 32-bit recomp. */
#ifndef MKD_DISPLAY_MODES_H
#define MKD_DISPLAY_MODES_H

typedef struct { unsigned short w, h; const char *name; } MkdDisplayMode;

static const MkdDisplayMode k_disp_wide[] = {
    { 1280, 720, "1280 X 720" }, { 1366, 768, "1366 X 768" }, { 1600, 900, "1600 X 900" }, { 1920, 1080, "1920 X 1080" } };
static const MkdDisplayMode k_disp_43[] = {
    { 800, 600, "800 X 600" }, { 960, 720, "960 X 720" }, { 1024, 768, "1024 X 768" }, { 1280, 960, "1280 X 960" },
    { 1440, 1080, "1440 X 1080" } };
#define MKD_DISP_N_WIDE ((unsigned)(sizeof(k_disp_wide) / sizeof(k_disp_wide[0])))
#define MKD_DISP_N_43   ((unsigned)(sizeof(k_disp_43) / sizeof(k_disp_43[0])))

static inline unsigned mkd_disp_count(int wide) { return wide ? MKD_DISP_N_WIDE : MKD_DISP_N_43; }
static inline const MkdDisplayMode *mkd_disp_mode(int wide, unsigned i)
{
    unsigned n = mkd_disp_count(wide);
    return wide ? &k_disp_wide[i < n ? i : 0] : &k_disp_43[i < n ? i : 0];
}
/* the mode of the other aspect with the nearest height (switching 16:9 <-> 4:3 keeps the size roughly the same) */
static inline unsigned mkd_disp_nearest(int wide, unsigned h)
{
    unsigned n = mkd_disp_count(wide), best = 0, bd = 0xFFFFu;
    for (unsigned i = 0; i < n; i++) {
        unsigned mh = mkd_disp_mode(wide, i)->h, d = mh > h ? mh - h : h - mh;
        if (d < bd) { bd = d; best = i; }
    }
    return best;
}
#endif
