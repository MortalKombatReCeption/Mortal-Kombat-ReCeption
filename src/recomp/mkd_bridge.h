#ifndef MKD_BRIDGE_H
#define MKD_BRIDGE_H

#include <stdint.h>

#define MKD_BRIDGE_PATH   "/dev/shm/mkd_recomp_bridge"
#define MKD_BRIDGE_MAGIC  0x4D4B4442u /* 'MKDB' */
#define MKD_MAX_CMDS      4096
#define MKD_MAX_VERTS     65536
#define MKD_MAX_INDICES   65536
#define MKD_MAX_CMDS_3D   2048
#define MKD_MAX_VERTS_3D  131072
#define MKD_MAX_INDICES_3D 262144
#define MKD_TEX_POOL_SIZE (16 * 1024 * 1024)

#define MKD_SFX_RING_SIZE  128
#define MKD_MAX_ACTIVE_SFX 64

#define MKD_SFX_CMD_PLAY     0
#define MKD_SFX_CMD_UPDATE   1
#define MKD_SFX_CMD_STOP     2
#define MKD_SFX_CMD_STOP_ALL 3
#define MKD_SFX_CMD_PAUSE    4
#define MKD_SFX_CMD_RESUME   5

typedef struct {
    uint32_t cmd;       /* MKD_SFX_CMD_* */
    uint32_t voice_id;  /* Non-zero handle e.g. 0x10000001.. */
    char     bank[32];
    uint32_t sfx_idx;
    float    vol;       /* Computed MKD volume [0..1+] */
    float    pan;       /* MKD stereo/surround pan [-2..+2], -999 = keep current */
    float    pitch;     /* MKD pitch [0.5..1.5], 1.0 = normal */
    uint8_t  category;  /* MKD sound category 0..11 */
    uint8_t  pad[3];
} MkdSfxCmd;
#define MKD_TEX_BGRA8     0
#define MKD_TEX_DXT1      1
#define MKD_TEX_DXT3      2
#define MKD_TEX_DXT5      3
#define MKD_TEX_BGRA_SWIZ 4
#define MKD_TEX_P8_SWIZ   5
#define MKD_TEX_MOVIE     6   /* the looping menu movie (MkdBridge.loop_path), drawn by mkd_pc's decoder */

typedef struct {
    float x, y, z, rhw;
    uint32_t color;
    float u, v;
} MkdVert2D; /* 28 bytes, matches RwIm2DVertex */

typedef struct {
    uint32_t prim_type;  /* RwPrimitiveType: 2=polyline, 3=trilist, 4=tristrip, 5=trifan */
    uint32_t first_vert;
    uint32_t vert_count;
    uint32_t first_idx;
    uint32_t idx_count;
    uint32_t tex_id;     /* RwRaster* cast to u32, 0=untextured */
    uint32_t tex_w, tex_h;
    uint32_t tex_fmt;    /* MKD_TEX_* */
    uint32_t tex_off;    /* offset in tex_pool if newly uploaded, 0xFFFFFFFFu if cached */
    uint32_t tex_bytes;
    uint32_t src_blend;  /* RwBlendFunction */
    uint32_t dst_blend;
} MkdDrawCmd;

typedef struct {
    float x, y, z;
    float u, v;
    uint32_t color;
} MkdVert3D; /* 24 bytes: decoded 3D mesh vertex */

typedef struct {
    uint32_t prim_type;  /* RwPrimitiveType: 3=trilist, 4=tristrip, 5=trifan */
    uint32_t first_vert;
    uint32_t vert_count;
    uint32_t first_idx;
    uint32_t idx_count;
    uint32_t tex_id;
    uint32_t tex_w, tex_h;
    uint32_t tex_fmt;
    uint32_t tex_off;
    uint32_t tex_bytes;
    uint32_t src_blend;
    uint32_t dst_blend;
    float    world[16];  /* D3DTS_WORLD (4x4 row-major) */
    float    view[16];   /* D3DTS_VIEW  (4x4 row-major) */
    float    proj[16];   /* D3DTS_PROJECTION (4x4 row-major) */
    /* D3D table fog for this draw (fatality "black void" uses LINEAR 0..10 black fog) */
    uint32_t fog_mode;   /* 0 = off, 1 = EXP, 2 = EXP2, 3 = LINEAR (D3DFOGMODE) */
    uint32_t fog_color;  /* D3DCOLOR ARGB */
    float    fog_start, fog_end, fog_density;
    uint32_t order2d;   /* number of 2D cmds the game had issued before this 3D draw (keeps 2D/3D interleaving) */
} MkdDrawCmd3D;

typedef struct {
    uint32_t magic;
    volatile uint32_t frame_seq;
    volatile uint32_t ack_seq;
    volatile uint32_t pc_attached;
    uint32_t width, height;
    uint32_t clear_color;

    /* Controller state from 64-bit SDL2 host -> 32-bit recomp */
    uint32_t pad_buttons[4];
    uint8_t  pad_analog[4][8]; /* A, B, X, Y, Black, White, LT, RT */
    int16_t  pad_lx[4], pad_ly[4];
    int16_t  pad_rx[4], pad_ry[4];

    /* Per-frame 2D draw list */
    uint32_t cmd_count;
    uint32_t vert_count;
    uint32_t idx_count;
    uint32_t tex_pool_used;
    MkdDrawCmd cmds[MKD_MAX_CMDS];
    MkdVert2D  verts[MKD_MAX_VERTS];
    uint16_t   indices[MKD_MAX_INDICES];

    /* Per-frame 3D draw list */
    uint32_t cmd3d_count;
    uint32_t vert3d_count;
    uint32_t idx3d_count;
    MkdDrawCmd3D cmds3d[MKD_MAX_CMDS_3D];
    MkdVert3D    verts3d[MKD_MAX_VERTS_3D];
    uint16_t     indices3d[MKD_MAX_INDICES_3D];

    uint8_t    tex_pool[MKD_TEX_POOL_SIZE];

    /* CRI Sofdec (.sfd) fullscreen movie playback request */
    volatile uint32_t sfd_req_seq;
    volatile uint32_t sfd_ack_seq;
    volatile uint32_t sfd_result;  /* 1 = skipped by user input, 0 = played to end */
    uint32_t          sfd_movie_id;
    char              sfd_path[512];

    /* Sound effects & voice acting queue (32-bit recomp -> 64-bit pc) */
    volatile uint32_t sfx_write;
    volatile uint32_t sfx_read;
    MkdSfxCmd         sfx_ring[MKD_SFX_RING_SIZE];

    /* Active voice handles & master fade (64-bit pc <-> 32-bit recomp) */
    volatile uint32_t sfx_active_ids[MKD_MAX_ACTIVE_SFX];
    volatile float    sfx_master_vol;

    /* Controller ports currently plugged in (bit N = port N), written by mkd_pc.
     * Covers SDL game controllers plus the keyboard when it is acting as a player.
     * 0 = mkd_pc has not published yet (recomp treats that as port 0 only). */
    volatile uint32_t pad_connected;

    /* Bug reports (see src/recomp/bugreport.inc.c, src/pc/bugreport_pc.c).
     * mkd_pc -> recomp: fill bug_dir/bug_reason, bump bug_req_seq, send SIGUSR1; recomp writes
     * report.txt + memory.bin into bug_dir and sets bug_ack_seq = bug_req_seq.
     * recomp -> mkd_pc: on a fatal signal recomp writes its own folder, stores it in crash_dir and
     * bumps crash_seq before exiting. */
    volatile uint32_t bug_req_seq;
    volatile uint32_t bug_ack_seq;
    char              bug_dir[260];
    char              bug_reason[64];
    volatile uint32_t crash_seq;
    char              crash_dir[64];

    /* Kreate-A-Fighter (src/recomp/kreate.inc.c, src/pc/kreate_pc.c): recomp writes a recipe file, puts its path here and
     * bumps kreate_req_seq; mkd_pc runs tools/mka/kreate_make.py on it and sets kreate_ack_seq. The script leaves its
     * answer in <recipe>.done. */
    volatile uint32_t kreate_req_seq;
    volatile uint32_t kreate_ack_seq;
    char              kreate_recipe[512];

    /* GAME OPTIONS > DISPLAY (src/recomp/cheatmenu.inc.c): disp_wide 1 = 16:9 / 0 = 4:3, disp_res = index into that
     * aspect's list in display_modes.h, disp_full 1 = fullscreen. recomp fills them at start (from MKD_DISPLAY, set by
     * mkd_pc) and bumps disp_seq after a change in the menu; mkd_pc then resizes / switches the window and saves the
     * settings. mkd_pc writes disp_full itself on F11 / Alt+Enter (no seq bump). */
    volatile uint32_t disp_seq;
    volatile uint32_t disp_wide, disp_res, disp_full;

    /* GAME OPTIONS settings that are launcher settings too: CHEATS > UNLOCK NPCS (unlock_npcs) and GAMEPLAY >
     * FATALITIES MENU (fatality_list). recomp bumps opt_seq after a change; mkd_pc saves them in mkd_launcher.json. */
    volatile uint32_t opt_seq;
    volatile uint32_t opt_npcs, opt_fatlist;
    /* GAME OPTIONS > EXTRAS = launcher settings dump_textures / skip_intro / log_audio (same opt_seq) */
    volatile uint32_t opt_dumptex, opt_skipintro, opt_logaudio;

    /* Main-menu movies on a texture (ARCADE / CHESS / PUZZLE / KONQUEST.SFD, the game's "loop" movies): recomp puts the
     * movie's host path here (empty = none) and bumps loop_seq; draws that use the menu's movie texture come with
     * tex_fmt MKD_TEX_MOVIE and mkd_pc binds the current frame of its own looping decoder (recomp_sfd.c). */
    volatile uint32_t loop_seq;
    char              loop_path[512];

    /* GAME OPTIONS > CONTROLLER SLOTS (src/recomp/cheatmenu.inc.c) = launcher Controls tab (p1_device / p2_device):
     * mkd_pc lists the choices (0 AUTOMATIC, 1 KEYBOARD, then connected controllers, then chosen ones that are
     * unplugged) in ctl_names and the current choice per player in ctl_sel; the menu writes ctl_req and bumps ctl_seq. */
    volatile uint32_t ctl_seq;
    volatile uint32_t ctl_req[2];
    volatile uint32_t ctl_n;
    volatile uint32_t ctl_sel[2];
    char              ctl_names[8][40];
    /* Button icons (GAME OPTIONS > CONTROLLER SLOTS > BUTTON ICONS): btn_setting = the setting mkd_pc applies
     * (0 automatic, 1 Xbox, 2 PS2, 3 GameCube), btn_have = bit per available theme (bit 2 PS2, bit 3 GameCube;
     * both built in), btn_shown = what is drawn now (1-3); the menu writes btn_req and bumps btn_seq. */
    volatile uint32_t btn_seq;
    volatile uint32_t btn_req;
    volatile uint32_t btn_setting;
    volatile uint32_t btn_have;
    volatile uint32_t btn_shown;
    /* the game port (0 / 1) whose Start press paused the fight (recomp; 0xFFFFFFFF = not paused): with Automatic
     * icons the pause menu and move list show that player's controller */
    volatile uint32_t btn_pause_port;
    /* mkd_pc, from what the last frame drew: 1 = the game's controller screen with no player panel open (the
     * recomp then draws its PLAYER 1 / PLAYER 2 / BUTTON ICONS panel there), 2 = a panel open, 0 = another screen */
    volatile uint32_t ctl_screen;
} MkdBridge;

#endif
