/* Decode any audio file FFmpeg understands (wav, ogg, mp3, flac, opus, ...) into
 * interleaved stereo S16 at 48 kHz. Used for mod sound / music replacements. */
#include "audio_decode.h"
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/channel_layout.h>
#include <libswresample/swresample.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static bool grow(int16_t **buf, uint32_t *cap, uint32_t need_frames)
{
    if (need_frames <= *cap) return true;
    uint32_t nc = *cap ? *cap : 48000u;
    while (nc < need_frames) nc *= 2u;
    int16_t *nb = (int16_t *)realloc(*buf, (size_t)nc * 2u * sizeof(int16_t));
    if (!nb) return false;
    *buf = nb;
    *cap = nc;
    return true;
}

int16_t *audio_decode_file_48k(const char *path, uint32_t *out_frames)
{
    *out_frames = 0;
    AVFormatContext *fmt = NULL;
    if (avformat_open_input(&fmt, path, NULL, NULL) != 0) return NULL;
    int16_t *pcm = NULL;
    uint32_t frames = 0, cap = 0;
    AVCodecContext *ctx = NULL;
    SwrContext *swr = NULL;
    AVPacket *pkt = NULL;
    AVFrame *frm = NULL;
    bool ok = false;

    if (avformat_find_stream_info(fmt, NULL) < 0) goto done;
    int sidx = av_find_best_stream(fmt, AVMEDIA_TYPE_AUDIO, -1, -1, NULL, 0);
    if (sidx < 0) goto done;
    const AVCodec *dec = avcodec_find_decoder(fmt->streams[sidx]->codecpar->codec_id);
    if (!dec) goto done;
    ctx = avcodec_alloc_context3(dec);
    if (!ctx || avcodec_parameters_to_context(ctx, fmt->streams[sidx]->codecpar) < 0 ||
        avcodec_open2(ctx, dec, NULL) < 0) goto done;
    if (ctx->ch_layout.nb_channels <= 0) av_channel_layout_default(&ctx->ch_layout, 2);

    AVChannelLayout stereo = AV_CHANNEL_LAYOUT_STEREO;
    if (swr_alloc_set_opts2(&swr, &stereo, AV_SAMPLE_FMT_S16, 48000,
                            &ctx->ch_layout, ctx->sample_fmt, ctx->sample_rate, 0, NULL) != 0 ||
        swr_init(swr) < 0) goto done;

    pkt = av_packet_alloc();
    frm = av_frame_alloc();
    if (!pkt || !frm) goto done;

    bool flushing = false;
    for (;;) {
        if (!flushing) {
            int r = av_read_frame(fmt, pkt);
            if (r < 0) { flushing = true; avcodec_send_packet(ctx, NULL); }
            else {
                if (pkt->stream_index == sidx) avcodec_send_packet(ctx, pkt);
                av_packet_unref(pkt);
            }
        }
        for (;;) {
            int r = avcodec_receive_frame(ctx, frm);
            if (r != 0) break;
            int max_out = swr_get_out_samples(swr, frm->nb_samples);
            if (max_out < 0 || !grow(&pcm, &cap, frames + (uint32_t)max_out)) goto done;
            uint8_t *outp = (uint8_t *)(pcm + (size_t)frames * 2u);
            int got = swr_convert(swr, &outp, max_out, (const uint8_t **)frm->extended_data, frm->nb_samples);
            if (got > 0) frames += (uint32_t)got;
            av_frame_unref(frm);
            if (frames > 48000u * 60u * 20u) goto done; /* 20 minutes: refuse absurd files */
        }
        if (flushing) break;
    }
    /* drain the resampler */
    for (;;) {
        int max_out = swr_get_out_samples(swr, 0);
        if (max_out <= 0 || !grow(&pcm, &cap, frames + (uint32_t)max_out)) break;
        uint8_t *outp = (uint8_t *)(pcm + (size_t)frames * 2u);
        int got = swr_convert(swr, &outp, max_out, NULL, 0);
        if (got <= 0) break;
        frames += (uint32_t)got;
    }
    ok = frames > 0;

done:
    if (frm) av_frame_free(&frm);
    if (pkt) av_packet_free(&pkt);
    if (swr) swr_free(&swr);
    if (ctx) avcodec_free_context(&ctx);
    avformat_close_input(&fmt);
    if (!ok) { free(pcm); return NULL; }
    *out_frames = frames;
    return pcm;
}

bool audio_write_wav(const char *path, const int16_t *pcm, uint32_t frames, uint32_t ch, uint32_t rate)
{
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    uint32_t data = frames * ch * 2u;
    uint8_t h[44];
    memcpy(h, "RIFF", 4);
    uint32_t v = 36u + data; memcpy(h + 4, &v, 4);
    memcpy(h + 8, "WAVEfmt ", 8);
    v = 16; memcpy(h + 16, &v, 4);
    uint16_t s = 1; memcpy(h + 20, &s, 2);
    s = (uint16_t)ch; memcpy(h + 22, &s, 2);
    memcpy(h + 24, &rate, 4);
    v = rate * ch * 2u; memcpy(h + 28, &v, 4);
    s = (uint16_t)(ch * 2u); memcpy(h + 32, &s, 2);
    s = 16; memcpy(h + 34, &s, 2);
    memcpy(h + 36, "data", 4);
    memcpy(h + 40, &data, 4);
    bool ok = fwrite(h, 1, 44, f) == 44 && fwrite(pcm, 1, data, f) == data;
    fclose(f);
    return ok;
}
