#include "recomp_sfd.h"
#include "mods.h"
#include "krnl_shim.h"

#include <SDL2/SDL_opengl.h>
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libswresample/swresample.h>
#include <libswscale/swscale.h>

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

/*
 * Check mods/movies/ for a modder-supplied replacement video (.mp4, .mkv, .webm, .avi, .mov, .sfd)
 * before falling back to the original .sfd in orig/mkd/moviexbox/.
 */
static void sfd_resolve_mod_path(const char *orig_path, char *out_path, size_t out_sz) {
    snprintf(out_path, out_sz, "%s", orig_path);
    const char *slash = strrchr(orig_path, '/');
    const char *fname = slash ? slash + 1 : orig_path;
    const char *dot = strrchr(fname, '.');
    size_t stem_len = dot ? (size_t)(dot - fname) : strlen(fname);
    if (stem_len == 0 || stem_len >= 128) return;

    char stem[128], stem_lo[128], stem_hi[128];
    memcpy(stem, fname, stem_len);
    stem[stem_len] = '\0';
    for (size_t i = 0; i <= stem_len; i++) {
        stem_lo[i] = (char)tolower((unsigned char)stem[i]);
        stem_hi[i] = (char)toupper((unsigned char)stem[i]);
    }

    static const char *exts[] = { "mp4", "mkv", "webm", "avi", "mov", "mpg", "sfd" };
    const char *stems[3] = { stem, stem_lo, stem_hi };
    int in_krypt = (strstr(orig_path, "/KRYPT/") != NULL || strstr(orig_path, "/krypt/") != NULL);
    char cand[512];
    /* Mod packs: mods/<id>/files/moviexbox/[KRYPT/]<stem>.<ext> (any supported container) */
    for (int e = 0; e < 7; e++) {
        snprintf(cand, sizeof(cand), "moviexbox/%s%s.%s", in_krypt ? "KRYPT/" : "", stem, exts[e]);
        char hit[512];
        if (mods_resolve("files", cand, hit, sizeof(hit))) {
            snprintf(out_path, out_sz, "%s", hit);
            return;
        }
    }
    for (int e = 0; e < 7 && !mods_vanilla(); e++) {
        for (int s = 0; s < 3; s++) {
            if (in_krypt) {
                snprintf(cand, sizeof(cand), "mods/movies/KRYPT/%s.%s", stems[s], exts[e]);
                if (access(cand, R_OK) == 0) {
                    snprintf(out_path, out_sz, "%s", cand);
                    return;
                }
                snprintf(cand, sizeof(cand), "mods/movies/krypt/%s.%s", stems[s], exts[e]);
                if (access(cand, R_OK) == 0) {
                    snprintf(out_path, out_sz, "%s", cand);
                    return;
                }
            }
            snprintf(cand, sizeof(cand), "mods/movies/%s.%s", stems[s], exts[e]);
            if (access(cand, R_OK) == 0) {
                snprintf(out_path, out_sz, "%s", cand);
                return;
            }
        }
    }
}

static int sfd_poll_skip(SDL_Window *win, int *quit_out) {
    SDL_Event ev;
    while (SDL_PollEvent(&ev)) {
        if (ev.type == SDL_QUIT) {
            *quit_out = 1;
            return 1;
        }
        if (ev.type == SDL_KEYDOWN && !ev.key.repeat) {
            SDL_Keycode k = ev.key.keysym.sym;
            if (k == SDLK_RETURN || k == SDLK_SPACE || k == SDLK_ESCAPE) {
                return 1;
            }
        }
        if (ev.type == SDL_MOUSEBUTTONDOWN) {
            return 1;
        }
    }
    struct {
        uint32_t dwPacketNumber;
        uint16_t wButtons;
        uint8_t  bAnalog[8];
        int16_t  sThumb[4];
    } st;
    static uint16_t prev_btn = 0xFFFFu; /* debounce held buttons from previous screen */
    int p1 = pc_input_p1();                  /* player 1's controller only (keys above always skip) */
    if (p1 != -1 && pc_XInputGetState(p1 >= 0 ? (uint32_t)p1 : 0u, &st) == 0) {
        uint16_t cur = st.wButtons;
        uint16_t pressed = (uint16_t)(cur & (uint16_t)~prev_btn);
        prev_btn = cur;
        if (pressed & 0x3010u) { /* START (0x0010) | A (0x1000) | B (0x2000) */
            return 1;
        }
    }
    (void)win;
    return 0;
}

static void sfd_draw_frame(SDL_Window *win, GLuint tex, int vw, int vh) {
    int win_w = 1280, win_h = 720;
    SDL_GetWindowSize(win, &win_w, &win_h);
    glViewport(0, 0, win_w, win_h);
    glClearColor(0.0f, 0.0f, 0.0f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);

    glDisable(GL_DEPTH_TEST);
    glDisable(GL_BLEND);
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glOrtho(0.0, (double)win_w, (double)win_h, 0.0, -1.0, 1.0);
    glMatrixMode(GL_MODELVIEW);
    glLoadIdentity();

    /* Fit video: anamorphic 16:9 Xbox .sfd (704x480 / 736x320) fills 16:9; others preserve aspect */
    float dw, dh, x0, y0;
    if ((vw == 704 && vh == 480) || (vw == 736 && vh == 320)) {
        dw = (float)win_w;
        dh = (float)win_h;
        x0 = 0.0f;
        y0 = 0.0f;
    } else {
        float scale_x = (float)win_w / (float)vw;
        float scale_y = (float)win_h / (float)vh;
        float scale = (scale_x < scale_y) ? scale_x : scale_y;
        dw = (float)vw * scale;
        dh = (float)vh * scale;
        x0 = ((float)win_w - dw) * 0.5f;
        y0 = ((float)win_h - dh) * 0.5f;
    }

    glEnable(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D, tex);
    glColor4f(1.0f, 1.0f, 1.0f, 1.0f);
    glBegin(GL_QUADS);
    glTexCoord2f(0.0f, 0.0f); glVertex2f(x0, y0);
    glTexCoord2f(1.0f, 0.0f); glVertex2f(x0 + dw, y0);
    glTexCoord2f(1.0f, 1.0f); glVertex2f(x0 + dw, y0 + dh);
    glTexCoord2f(0.0f, 1.0f); glVertex2f(x0, y0 + dh);
    glEnd();

    SDL_GL_SwapWindow(win);
}

/* "Skip intro movies" setting: startup logos + opening cinematic only; mode intros,
 * bios and Krypt movies still play. Returns 1 (and logs) when the movie is skipped. */
int recomp_sfd_skip_intro(const char *path) {
    const char *e = getenv("MKD_SKIP_INTRO");             /* "0" = off (GAME OPTIONS > EXTRAS switched it off) */
    if (!path || !e || !e[0] || e[0] == '0') return 0;
    const char *fn = strrchr(path, '/');
    fn = fn ? fn + 1 : path;
    if (strncasecmp(fn, "logo", 4) != 0 && strncasecmp(fn, "opening", 7) != 0) return 0;
    printf("[movie] %s: skipped (skip intro movies is on)\n", fn);
    return 1;
}

int recomp_sfd_play(SDL_Window *win, const char *path, int loop) {
    if (!path || !path[0]) return 0;
    if (getenv("MKD_SKIP_SFD")) return atoi(getenv("MKD_SKIP_SFD"));
    if (recomp_sfd_skip_intro(path)) return 1;

    char resolved_path[512];
    sfd_resolve_mod_path(path, resolved_path, sizeof(resolved_path));
    printf("[movie] playing %s\n", resolved_path);

    AVFormatContext *fmt = NULL;
    if (avformat_open_input(&fmt, resolved_path, NULL, NULL) < 0) {
        fprintf(stderr, "[sfd] Failed to open %s\n", resolved_path);
        return 0;
    }
    if (avformat_find_stream_info(fmt, NULL) < 0) {
        avformat_close_input(&fmt);
        return 0;
    }

    int vidx = av_find_best_stream(fmt, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    int aidx = av_find_best_stream(fmt, AVMEDIA_TYPE_AUDIO, -1, -1, NULL, 0);
    if (vidx < 0) {
        avformat_close_input(&fmt);
        return 0;
    }

    const AVCodec *vdec = avcodec_find_decoder(fmt->streams[vidx]->codecpar->codec_id);
    AVCodecContext *vctx = avcodec_alloc_context3(vdec);
    avcodec_parameters_to_context(vctx, fmt->streams[vidx]->codecpar);
    if (avcodec_open2(vctx, vdec, NULL) < 0) {
        avcodec_free_context(&vctx);
        avformat_close_input(&fmt);
        return 0;
    }

    AVCodecContext *actx = NULL;
    SwrContext *swr = NULL;
    SDL_AudioDeviceID adev = 0;
    if (aidx >= 0) {
        const AVCodec *adec = avcodec_find_decoder(fmt->streams[aidx]->codecpar->codec_id);
        if (adec) {
            actx = avcodec_alloc_context3(adec);
            avcodec_parameters_to_context(actx, fmt->streams[aidx]->codecpar);
            if (avcodec_open2(actx, adec, NULL) == 0) {
                AVChannelLayout out_ch = AV_CHANNEL_LAYOUT_STEREO;
                if (swr_alloc_set_opts2(&swr, &out_ch, AV_SAMPLE_FMT_S16, 48000,
                                        &actx->ch_layout, actx->sample_fmt, actx->sample_rate,
                                        0, NULL) == 0 && swr_init(swr) == 0) {
                    SDL_AudioSpec want;
                    memset(&want, 0, sizeof(want));
                    want.freq = 48000;
                    want.format = AUDIO_S16SYS;
                    want.channels = 2;
                    want.samples = 2048;
                    adev = SDL_OpenAudioDevice(NULL, 0, &want, NULL, 0);
                    if (adev) SDL_PauseAudioDevice(adev, 0);
                }
            }
        }
    }

    int vw = vctx->width, vh = vctx->height;
    struct SwsContext *sws = sws_getContext(
        vw, vh, vctx->pix_fmt, vw, vh, AV_PIX_FMT_RGBA, SWS_BILINEAR, NULL, NULL, NULL);
    uint8_t *rgba = (uint8_t *)malloc((size_t)vw * vh * 4);

    GLuint gl_tex = 0;
    glGenTextures(1, &gl_tex);
    glBindTexture(GL_TEXTURE_2D, gl_tex);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    AVPacket *pkt = av_packet_alloc();
    AVFrame *frm = av_frame_alloc();
    AVFrame *afrm = av_frame_alloc();

    /* Drain any held button state before starting skip detection */
    int dummy_q = 0;
    sfd_poll_skip(win, &dummy_q);

    int skipped = 0, quit = 0;
    double tb = av_q2d(fmt->streams[vidx]->time_base);
    uint32_t start_ms = SDL_GetTicks();

    fprintf(stderr, "[sfd] Playing %s (%dx%d, loop=%d)\n", resolved_path, vw, vh, loop);

    for (;;) {
        int rd = av_read_frame(fmt, pkt);
        if (rd < 0) {
            if (loop && !skipped && !quit) {
                av_seek_frame(fmt, vidx, 0, AVSEEK_FLAG_BACKWARD);
                avcodec_flush_buffers(vctx);
                if (actx) avcodec_flush_buffers(actx);
                start_ms = SDL_GetTicks();
                continue;
            }
            break;
        }
        if (pkt->stream_index == vidx) {
            if (avcodec_send_packet(vctx, pkt) == 0) {
                while (avcodec_receive_frame(vctx, frm) == 0) {
                    if (sfd_poll_skip(win, &quit)) {
                        skipped = 1;
                        break;
                    }
                    double pts_s = (frm->best_effort_timestamp != AV_NOPTS_VALUE)
                        ? (double)frm->best_effort_timestamp * tb : 0.0;
                    uint32_t target_ms = start_ms + (uint32_t)(pts_s * 1000.0);
                    uint32_t now_ms = SDL_GetTicks();
                    if (target_ms > now_ms && target_ms - now_ms < 500) {
                        SDL_Delay(target_ms - now_ms);
                    }
                    uint8_t *dst[1] = { rgba };
                    int stride[1] = { vw * 4 };
                    sws_scale(sws, (const uint8_t * const *)frm->data, frm->linesize, 0, vh, dst, stride);
                    glBindTexture(GL_TEXTURE_2D, gl_tex);
                    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, vw, vh, 0, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
                    sfd_draw_frame(win, gl_tex, vw, vh);
                }
            }
        } else if (pkt->stream_index == aidx && actx && swr && adev) {
            if (avcodec_send_packet(actx, pkt) == 0) {
                while (avcodec_receive_frame(actx, afrm) == 0) {
                    int out_samples = av_rescale_rnd(
                        swr_get_delay(swr, actx->sample_rate) + afrm->nb_samples,
                        48000, actx->sample_rate, AV_ROUND_UP);
                    uint8_t *abuf = (uint8_t *)malloc((size_t)out_samples * 4);
                    if (abuf) {
                        uint8_t *out_ptr[1] = { abuf };
                        int conv = swr_convert(swr, out_ptr, out_samples,
                                               (const uint8_t **)afrm->data, afrm->nb_samples);
                        if (conv > 0) {
                            SDL_QueueAudio(adev, abuf, (uint32_t)(conv * 4));
                        }
                        free(abuf);
                    }
                }
            }
        }
        av_packet_unref(pkt);
        if (skipped || quit) break;
    }

    if (adev) { SDL_ClearQueuedAudio(adev); SDL_CloseAudioDevice(adev); }
    if (swr) swr_free(&swr);
    if (actx) avcodec_free_context(&actx);
    glDeleteTextures(1, &gl_tex);
    free(rgba);
    sws_freeContext(sws);
    av_frame_free(&frm);
    av_frame_free(&afrm);
    av_packet_free(&pkt);
    avcodec_free_context(&vctx);
    avformat_close_input(&fmt);

    return quit ? -1 : skipped;
}

/* ---- Main-menu movies on a texture (MkdBridge.loop_path, MKD_TEX_MOVIE draws) ------------------------------------
 * The game shows ARCADE / CHESS / PUZZLE / KONQUEST.SFD (256x512 = 256x256 picture over its grey alpha mask, no sound)
 * behind the first four main-menu rows. The
 * recomp names the movie; this keeps one looping video decoder (frame times from the stream, restarted at the end)
 * and returns its current frame as a GL texture whenever the renderer meets a draw of that texture. */
static struct {
    uint32_t seq;
    AVFormatContext *fmt;
    AVCodecContext *ctx;
    struct SwsContext *sws;
    AVPacket *pkt;
    AVFrame *frm;
    int vidx, w, h, have;
    double tb, start, next_pts, base;
    uint8_t *rgba;
    GLuint tex;
} g_lm;

static void lm_close(void)
{
    if (g_lm.sws) sws_freeContext(g_lm.sws);
    if (g_lm.frm) av_frame_free(&g_lm.frm);
    if (g_lm.pkt) av_packet_free(&g_lm.pkt);
    if (g_lm.ctx) avcodec_free_context(&g_lm.ctx);
    if (g_lm.fmt) avformat_close_input(&g_lm.fmt);
    free(g_lm.rgba);
    g_lm.sws = NULL; g_lm.rgba = NULL;
    g_lm.have = 0;
}

static int lm_open(const char *path)
{
    char res[512];
    sfd_resolve_mod_path(path, res, sizeof(res));
    if (avformat_open_input(&g_lm.fmt, res, NULL, NULL) < 0) { g_lm.fmt = NULL; return 0; }
    if (avformat_find_stream_info(g_lm.fmt, NULL) < 0) return 0;
    g_lm.vidx = av_find_best_stream(g_lm.fmt, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    if (g_lm.vidx < 0) return 0;
    AVStream *st = g_lm.fmt->streams[g_lm.vidx];
    const AVCodec *dec = avcodec_find_decoder(st->codecpar->codec_id);
    if (!dec) return 0;
    g_lm.ctx = avcodec_alloc_context3(dec);
    avcodec_parameters_to_context(g_lm.ctx, st->codecpar);
    if (avcodec_open2(g_lm.ctx, dec, NULL) < 0) return 0;
    g_lm.w = g_lm.ctx->width; g_lm.h = g_lm.ctx->height;
    g_lm.sws = sws_getContext(g_lm.w, g_lm.h, g_lm.ctx->pix_fmt, g_lm.w, g_lm.h, AV_PIX_FMT_RGBA, SWS_BILINEAR,
                              NULL, NULL, NULL);
    g_lm.rgba = (uint8_t *)malloc((size_t)g_lm.w * g_lm.h * 4);
    g_lm.pkt = av_packet_alloc();
    g_lm.frm = av_frame_alloc();
    g_lm.tb = av_q2d(st->time_base);
    g_lm.start = SDL_GetTicks() / 1000.0;
    g_lm.base = 0.0;
    g_lm.next_pts = -1.0;
    printf("[movie] menu movie %s (%dx%d)\n", res, g_lm.w, g_lm.h);
    return g_lm.sws && g_lm.rgba;
}

/* decode one frame into rgba; at the end of the stream start again. Returns the frame's time or -1 */
static double lm_decode(void)
{
    for (int tries = 0; tries < 2000; tries++) {
        if (avcodec_receive_frame(g_lm.ctx, g_lm.frm) == 0) {
            uint8_t *dst[4] = { g_lm.rgba, NULL, NULL, NULL };
            int stride[4] = { g_lm.w * 4, 0, 0, 0 };
            sws_scale(g_lm.sws, (const uint8_t * const *)g_lm.frm->data, g_lm.frm->linesize, 0, g_lm.h, dst, stride);
            int64_t p = g_lm.frm->best_effort_timestamp;
            double t = (p == AV_NOPTS_VALUE ? g_lm.next_pts + 1.0 / 30.0 : p * g_lm.tb);
            return t;
        }
        int rd = av_read_frame(g_lm.fmt, g_lm.pkt);
        if (rd < 0) {                                   /* end: loop */
            av_seek_frame(g_lm.fmt, g_lm.vidx, 0, AVSEEK_FLAG_BACKWARD);
            avcodec_flush_buffers(g_lm.ctx);
            g_lm.base += (g_lm.next_pts > 0 ? g_lm.next_pts + 1.0 / 30.0 : 1.0);
            g_lm.next_pts = -1.0;
            continue;
        }
        if (g_lm.pkt->stream_index == g_lm.vidx) avcodec_send_packet(g_lm.ctx, g_lm.pkt);
        av_packet_unref(g_lm.pkt);
    }
    return -1.0;
}

unsigned recomp_loop_movie_tex(const MkdBridge *br)
{
    if (!br) return 0;
    if (br->loop_seq != g_lm.seq) {
        g_lm.seq = br->loop_seq;
        lm_close();
        if (br->loop_path[0] && !lm_open(br->loop_path)) { lm_close(); printf("[movie] menu movie %s: can't open\n", br->loop_path); }
    }
    if (!g_lm.fmt || !g_lm.sws) return 0;
    if (!g_lm.tex) {
        glGenTextures(1, &g_lm.tex);
        glBindTexture(GL_TEXTURE_2D, g_lm.tex);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    }
    double now = SDL_GetTicks() / 1000.0 - g_lm.start;
    int got = 0;
    for (int n = 0; n < 8 && (!g_lm.have || g_lm.base + g_lm.next_pts < now); n++) {   /* catch up, max 8 frames */
        double t = lm_decode();
        if (t < 0) break;
        g_lm.next_pts = t;
        g_lm.have = got = 1;
    }
    glBindTexture(GL_TEXTURE_2D, g_lm.tex);
    if (got) {
        /* these movies are twice as tall as wide: the picture on top, its alpha mask (grey) below. The menu square
         * shows the picture faded out at its edges; merge the mask into the picture's alpha */
        int h = g_lm.h;
        { static int dumped, nf; const char *dm = getenv("MKD_DUMP_MENU_MOVIE");   /* test aid: one raw frame as .ppm */
          if (dm && !dumped && ++nf > 0) { dumped = 1; FILE *f = fopen(dm, "wb");
            if (f) { fprintf(f, "P6 %d %d 255\n", g_lm.w, g_lm.h); for (size_t i = 0; i < (size_t)g_lm.w * g_lm.h; i++) fwrite(g_lm.rgba + 4 * i, 1, 3, f); fclose(f); } } }
        if (g_lm.h == 2 * g_lm.w) {
            h = g_lm.h / 2;
            const uint8_t *m = g_lm.rgba + (size_t)g_lm.w * h * 4;
            for (size_t i = 0; i < (size_t)g_lm.w * h; i++) g_lm.rgba[4 * i + 3] = m[4 * i + 1];
        }
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, g_lm.w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, g_lm.rgba);
    }
    return g_lm.have ? g_lm.tex : 0;
}
