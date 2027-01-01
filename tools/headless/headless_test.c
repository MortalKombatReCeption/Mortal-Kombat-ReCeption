#define GL_GLEXT_PROTOTYPES
#include <SDL2/SDL.h>
#include <SDL2/SDL_opengl.h>
#include <SDL2/SDL_opengl_glext.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#include "recomp_gl.h"
#include "kreate_pc.h"
#include "mods.h"
#include "texmod.h"
#ifdef HL_MOVIES                     /* build with -DHL_MOVIES src/pc/recomp_sfd.c + FFmpeg libs: main-menu movies */
#include "recomp_sfd.h"
#endif

static void save_ppm(const char *path, int w, int h) {
    uint8_t *px = (uint8_t *)malloc((size_t)w * (size_t)h * 3);
    glReadPixels(0, 0, w, h, GL_RGB, GL_UNSIGNED_BYTE, px);
    FILE *f = fopen(path, "wb");
    if (f) {
        fprintf(f, "P6\n%d %d\n255\n", w, h);
        for (int y = h - 1; y >= 0; y--) {
            fwrite(px + (size_t)y * (size_t)w * 3, 1, (size_t)w * 3, f);
        }
        fclose(f);
        printf("[headless] Saved %s (%dx%d)\n", path, w, h);
    }
    free(px);
}

int main(int argc, char **argv) {
#ifdef HL_MOVIES
    recomp_movie_tex_fn = recomp_loop_movie_tex;
#endif
    const char *out_prefix = (argc > 1) ? argv[1] : "/tmp/mkd_hl";
    int max_frames = (argc > 2) ? atoi(argv[2]) : 1600;

    SDL_setenv("SDL_AUDIODRIVER", "dummy", 1);
    if (getenv("MKD_HL_TEXMODS")) mods_scan(getenv("MKD_HL_TEXMODS"));   /* texture mods (mods/<id>/textures) of that game folder */
    if (SDL_Init(SDL_INIT_VIDEO) != 0) {
        fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 1);
    SDL_Window *win = SDL_CreateWindow("hl", 0, 0, 640, 360, SDL_WINDOW_OPENGL | SDL_WINDOW_HIDDEN);
    if (!win) {
        fprintf(stderr, "SDL_CreateWindow failed: %s\n", SDL_GetError());
        return 1;
    }
    SDL_GLContext ctx = SDL_GL_CreateContext(win);
    (void)ctx;

    int W = getenv("MKD_HL_W") ? atoi(getenv("MKD_HL_W")) : 1280;
    int H = getenv("MKD_HL_H") ? atoi(getenv("MKD_HL_H")) : 720;
    GLuint fbo = 0, rbo_col = 0, rbo_dep = 0;
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glGenRenderbuffers(1, &rbo_col);
    glBindRenderbuffer(GL_RENDERBUFFER, rbo_col);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, W, H);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, rbo_col);
    glGenRenderbuffers(1, &rbo_dep);
    glBindRenderbuffer(GL_RENDERBUFFER, rbo_dep);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, W, H);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, rbo_dep);

    unlink(MKD_BRIDGE_PATH);
    pid_t pid = fork();
    if (pid == 0) {
        setenv("MKD_HEADLESS", "1", 1);
        setenv("MKD_NO_FPS_CAP", "1", 1);
        /* MKD_HL_LOADER=<dir with ld-linux.so.2 + libc.so.6>: launch like mkd_pc does from the deploy folder */
        const char *ldr = getenv("MKD_HL_LOADER");
        if (ldr) {
            static char ld[512], lp[512];
            snprintf(ld, sizeof(ld), "%s/ld-linux.so.2", ldr);
            snprintf(lp, sizeof(lp), "%s", ldr);
            char *bin = getenv("MKD_HL_BIN") ? getenv("MKD_HL_BIN") : "./build/recomp/mkd_recomp";
            char *largs[] = { ld, "--library-path", lp, bin, NULL };
            execv(ld, largs);
        }
        char *args[] = { "./build/recomp/mkd_recomp", NULL };
        execv("./build/recomp/mkd_recomp", args);
        perror("execv");
        _exit(127);
    }

    MkdBridge *br = NULL;
    for (int t = 0; t < 200 && !br; t++) {
        int fd = open(MKD_BRIDGE_PATH, O_RDWR);
        if (fd >= 0) {
            void *p = mmap(NULL, sizeof(MkdBridge), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
            close(fd);
            if (p != MAP_FAILED && ((MkdBridge *)p)->magic == MKD_BRIDGE_MAGIC) {
                br = (MkdBridge *)p;
                br->pc_attached = 1;
                break;
            }
            if (p != MAP_FAILED) munmap(p, sizeof(MkdBridge));
        }
        usleep(10000);
    }
    if (!br) {
        fprintf(stderr, "Failed to attach bridge\n");
        kill(pid, SIGKILL);
        return 1;
    }

    int f = 0;
    while (f < max_frames) {
        kreate_pc_tick(br);           /* Kreate-A-Fighter: run the fighter maker (src/pc/kreate_pc.c) */
        {   /* button icons (mkd_pc's btn_tick; no pads here: AUTOMATIC = Xbox). MKD_HL_BUTTONS=<0-3> = start setting */
            static uint32_t seen = 0xFFFFFFFFu, shown = 0;
            if (seen == 0xFFFFFFFFu) { br->btn_setting = getenv("MKD_HL_BUTTONS") ? (uint32_t)atoi(getenv("MKD_HL_BUTTONS")) & 3u : 0u; seen = br->btn_seq; }
            if (br->btn_seq != seen) { seen = br->btn_seq; br->btn_setting = br->btn_req & 3u; }
            /* MKD_HL_PSTYLES="<p1>,<p2>" (1 Xbox, 2 PS2, 3 GameCube) = the players' controller kinds for Automatic */
            int ps1 = 1, ps2 = 1;
            if (getenv("MKD_HL_PSTYLES")) sscanf(getenv("MKD_HL_PSTYLES"), "%d,%d", &ps1, &ps2);
            recomp_gl_player_icons(!br->btn_setting && ps1 != ps2, ps1 - 1, ps2 - 1, br->btn_pause_port < 2u ? (int)br->btn_pause_port : -1);
            br->ctl_screen = (uint32_t)recomp_gl_ctl_screen();
            if (getenv("MKD_HL_CTLNAME")) {   /* test aid: a connected controller with this name (3rd choice) */
                snprintf((char *)br->ctl_names[0], 40, "AUTOMATIC"); snprintf((char *)br->ctl_names[1], 40, "KEYBOARD");
                snprintf((char *)br->ctl_names[2], 40, "%s", getenv("MKD_HL_CTLNAME")); br->ctl_n = 3;
            }
            uint32_t want = br->btn_setting ? br->btn_setting : (uint32_t)ps1;
            if (want > 1u && !texmod_theme_available((int)want - 1)) want = 1u;
            br->btn_have = (texmod_theme_available(1) ? 4u : 0u) | (texmod_theme_available(2) ? 8u : 0u);
            br->btn_shown = want;
            if (want != shown) { shown = want; texmod_theme_set((int)want - 1); recomp_gl_retheme(); printf("[buttons] harness shows style %u\n", want); }
        }
        if (br->sfd_req_seq != br->sfd_ack_seq) {
            br->sfd_result = 1;
            br->sfd_ack_seq = br->sfd_req_seq;
            continue;
        }
        /* Drain sfx_ring */
        br->sfx_read = br->sfx_write;

        if (br->frame_seq != br->ack_seq) {
            f = (int)br->frame_seq;
            memset(br->pad_buttons, 0, sizeof(br->pad_buttons));
            memset(br->pad_analog, 0, sizeof(br->pad_analog));
            /* MKD_PADS=<hex mask> simulates which controller ports are plugged in (default: port 0 only) */
            br->pad_connected = getenv("MKD_PADS") ? (uint32_t)strtoul(getenv("MKD_PADS"), NULL, 16) : 1u;

            /*
             * Input script:
             *  f=180..185: F1 (Unlock Everything)
             *  f=220..225: Start (enter Main Menu)
             *  f=320..325: A (select Kombat / Arcade, or Practice)
             *   Let's go to Practice or Versus or Arcade!
             *  Wait: on Main Menu, index 0 is KOMBAT -> submenu index 0 is ARCADE (or DOWN -> VERSUS / PRACTICE)!
             */
            if (f >= 160 && f <= 164 && !getenv("MKD_NO_UNLOCK")) br->pad_buttons[0] |= 0x00010000u; /* F1 unlock all */

            /* Custom scripted pulses via env MKD_BTN_SEQ="frame-end[@port][%period]:btn_hex,..." */
            const char *seq = getenv("MKD_BTN_SEQ");
            if (seq) {
                const char *p = seq;
                while (*p) {
                    int sf = (int)strtol(p, (char **)&p, 10);
                    if (*p == '-') {
                        p++;
                        int ef = (int)strtol(p, (char **)&p, 10);
                        int port = 0;
                        int period = 0;
                        if (*p == '@') {
                            p++;
                            port = (int)strtol(p, (char **)&p, 10) & 3;
                        }
                        if (*p == '%') {
                            p++;
                            period = (int)strtol(p, (char **)&p, 10);
                        }
                        if (*p == ':') {
                            p++;
                            uint32_t bv = (uint32_t)strtoul(p, (char **)&p, 16);
                            int active = (f >= sf && f <= ef);
                            if (active && period > 0) {
                                active = (((f - sf) % period) < 6);
                            }
                            if (active) {
                                /* 0x0100 = Black, 0x0200 = White (analog-only buttons, kept out of wButtons) */
                                br->pad_buttons[port] |= bv & ~0xC0300u;
                                if (bv & 0x0100u) br->pad_analog[port][4] = 0xFF;
                                if (bv & 0x0200u) br->pad_analog[port][5] = 0xFF;
                                if (bv & 0x1000u) br->pad_analog[port][0] = 0xFF;
                                if (bv & 0x2000u) br->pad_analog[port][1] = 0xFF;
                                if (bv & 0x4000u) br->pad_analog[port][2] = 0xFF;
                                if (bv & 0x8000u) br->pad_analog[port][3] = 0xFF;
                                if (bv & 0x40000u) br->pad_analog[port][6] = 0xFF; /* L trigger */
                                if (bv & 0x80000u) br->pad_analog[port][7] = 0xFF; /* R trigger */
                            }
                        }
                    }
                    while (*p && *p != ',') p++;
                    if (*p == ',') p++;
                }
            }

            glBindFramebuffer(GL_FRAMEBUFFER, fbo);
            recomp_render_frame(br, W, H);

            const char *shots = getenv("MKD_SHOTS");
            if (shots) {
                const char *p = shots;
                while (*p) {
                    int sf = (int)strtol(p, (char **)&p, 10);
                    if (sf == f) {
                        char path[512];
                        snprintf(path, sizeof(path), "%s_%04d.ppm", out_prefix, f);
                        save_ppm(path, W, H);
                    }
                    while (*p && *p != ',') p++;
                    if (*p == ',') p++;
                }
            } else if (f == max_frames) {
                char path[512];
                snprintf(path, sizeof(path), "%s_%04d.ppm", out_prefix, f);
                save_ppm(path, W, H);
            }
        } else {
            usleep(200);
        }
    }

    kill(pid, SIGTERM);
    waitpid(pid, NULL, 0);
    SDL_Quit();
    return 0;
}
