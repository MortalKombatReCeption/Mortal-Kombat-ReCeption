/*
 * sfd_to_mp4.c
 * Implements Firebow59/SofdecVideoTools (SFDExtractor.py) 0x800-pack CRI Sofdec (.sfd)
 * demuxing (MPEG-1/2 video stream 0xE0 + CRI SFA/ADX audio stream 0xC0) and muxes
 * them into standard H.264 + AAC .mp4 files via libavformat/libavcodec.
 */
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/opt.h>
#include <libavutil/mathematics.h>
#include <libavutil/audio_fifo.h>
#include <libswresample/swresample.h>
#include <libswscale/swscale.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int demux_sfd_sofdec_tools(const char *sfd_path, const char *v_out_path, const char *a_out_path,
                                  int *has_video, int *has_audio)
{
    *has_video = 0;
    *has_audio = 0;
    FILE *in = fopen(sfd_path, "rb");
    if (!in) return -1;

    FILE *fv = fopen(v_out_path, "wb");
    FILE *fa = fopen(a_out_path, "wb");
    if (!fv || !fa) {
        if (fv) fclose(fv);
        if (fa) fclose(fa);
        fclose(in);
        return -1;
    }

    int v_hdr_off = -1;
    int a_hdr_off = -1;
    uint8_t blk[0x800];

    while (fread(blk, 1, 0x800, in) == 0x800) {
        uint8_t sid = blk[0x0F];
        if (sid == 0xE0) { /* Primary video track e0 */
            uint16_t seg_p = ((uint16_t)blk[0x10] << 8) | blk[0x11];
            if (v_hdr_off < 0) {
                /* SFDExtractor.py lines 726-731: locate 00 00 01 B3 within 0x14 bytes of +0x10 */
                for (int k = 0; k <= 0x14; k++) {
                    if (blk[0x10 + k] == 0x00 && blk[0x10 + k + 1] == 0x00 &&
                        blk[0x10 + k + 2] == 0x01 && blk[0x10 + k + 3] == 0xB3) {
                        v_hdr_off = k;
                        break;
                    }
                }
                if (v_hdr_off < 0) v_hdr_off = 0x0E;
            }
            int payload_off = 0x10 + v_hdr_off;
            int payload_len = ((int)seg_p - v_hdr_off) + 2;
            if (payload_off >= 0x12 && payload_len > 0 && payload_off + payload_len <= 0x800) {
                fwrite(blk + payload_off, 1, (size_t)payload_len, fv);
                *has_video = 1;
            }
        } else if (sid == 0xC0) { /* Primary audio track c0 */
            uint16_t seg_p = ((uint16_t)blk[0x10] << 8) | blk[0x11];
            if (a_hdr_off < 0) {
                /* SFDExtractor.py lines 626-636: locate CRI SFA/ADX (0x80 0x00), AIX (0x41), or AC3 (0x0B 0x77) */
                for (int k = 2; k <= 0x12; k++) {
                    if (blk[0x10 + k] == 0x80 && blk[0x10 + k + 1] == 0x00) {
                        a_hdr_off = k;
                        break;
                    }
                }
                if (a_hdr_off < 0) {
                    for (int k = 2; k <= 0x12; k++) {
                        if (blk[0x10 + k] == 0x0B && blk[0x10 + k + 1] == 0x77) {
                            a_hdr_off = k;
                            break;
                        }
                    }
                }
            }
            if (a_hdr_off >= 0) {
                int payload_off = 0x10 + a_hdr_off;
                int payload_len = ((int)seg_p - a_hdr_off) + 2;
                if (payload_off >= 0x12 && payload_len > 0 && payload_off + payload_len <= 0x800) {
                    fwrite(blk + payload_off, 1, (size_t)payload_len, fa);
                    *has_audio = 1;
                }
            }
        }
    }

    fclose(fv);
    fclose(fa);
    fclose(in);
    return *has_video ? 0 : -1;
}

static int flush_enc(AVCodecContext *enc, AVFormatContext *oc, AVStream *ost) {
    AVPacket *opkt = av_packet_alloc();
    int r = 0;
    while ((r = avcodec_receive_packet(enc, opkt)) == 0) {
        av_packet_rescale_ts(opkt, enc->time_base, ost->time_base);
        opkt->stream_index = ost->index;
        av_interleaved_write_frame(oc, opkt);
        av_packet_unref(opkt);
    }
    av_packet_free(&opkt);
    return (r == AVERROR(EAGAIN) || r == AVERROR_EOF) ? 0 : r;
}

static int mux_to_mp4(const char *v_path, const char *a_path, int has_audio, const char *mp4_path)
{
    AVFormatContext *vfmt = NULL, *afmt = NULL, *oc = NULL;
    if (avformat_open_input(&vfmt, v_path, NULL, NULL) < 0) return -1;
    if (avformat_find_stream_info(vfmt, NULL) < 0) { avformat_close_input(&vfmt); return -1; }
    int vsi = av_find_best_stream(vfmt, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    if (vsi < 0) { avformat_close_input(&vfmt); return -1; }

    const AVCodec *vdec = avcodec_find_decoder(vfmt->streams[vsi]->codecpar->codec_id);
    AVCodecContext *vdctx = avcodec_alloc_context3(vdec);
    avcodec_parameters_to_context(vdctx, vfmt->streams[vsi]->codecpar);
    if (avcodec_open2(vdctx, vdec, NULL) < 0) return -1;

    int asi = -1;
    AVCodecContext *adctx = NULL;
    if (has_audio && avformat_open_input(&afmt, a_path, NULL, NULL) == 0) {
        if (avformat_find_stream_info(afmt, NULL) >= 0) {
            asi = av_find_best_stream(afmt, AVMEDIA_TYPE_AUDIO, -1, -1, NULL, 0);
            if (asi >= 0) {
                const AVCodec *adec = avcodec_find_decoder(afmt->streams[asi]->codecpar->codec_id);
                if (adec) {
                    adctx = avcodec_alloc_context3(adec);
                    avcodec_parameters_to_context(adctx, afmt->streams[asi]->codecpar);
                    if (avcodec_open2(adctx, adec, NULL) < 0) {
                        avcodec_free_context(&adctx);
                        asi = -1;
                    }
                } else {
                    asi = -1;
                }
            }
        }
    }

    if (avformat_alloc_output_context2(&oc, NULL, "mp4", mp4_path) < 0) return -1;

    /* Video encoder: libx264 (SofdecVideoTools default MP4 output) */
    const AVCodec *venc = avcodec_find_encoder_by_name("libx264");
    if (!venc) venc = avcodec_find_encoder(AV_CODEC_ID_MPEG4);
    AVStream *vost = avformat_new_stream(oc, NULL);
    AVCodecContext *vectx = avcodec_alloc_context3(venc);
    vectx->width = vdctx->width;
    vectx->height = vdctx->height;
    vectx->pix_fmt = AV_PIX_FMT_YUV420P;
    AVRational fps = vfmt->streams[vsi]->avg_frame_rate.num ? vfmt->streams[vsi]->avg_frame_rate : (AVRational){30000, 1001};
    vectx->framerate = fps;
    vectx->time_base = av_inv_q(fps);
    vost->time_base = vectx->time_base;
    if (oc->oformat->flags & AVFMT_GLOBALHEADER) vectx->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
    if (venc->id == AV_CODEC_ID_H264) {
        av_opt_set(vectx->priv_data, "preset", "superfast", 0);
        av_opt_set(vectx->priv_data, "crf", "20", 0);
    } else {
        vectx->bit_rate = 6000000;
    }
    if (avcodec_open2(vectx, venc, NULL) < 0) return -1;
    avcodec_parameters_from_context(vost->codecpar, vectx);

    /* Audio encoder: AAC 192k 48kHz stereo */
    AVStream *aost = NULL;
    AVCodecContext *aectx = NULL;
    SwrContext *swr = NULL;
    AVAudioFifo *fifo = NULL;
    if (adctx) {
        const AVCodec *aenc = avcodec_find_encoder(AV_CODEC_ID_AAC);
        if (aenc) {
            aost = avformat_new_stream(oc, NULL);
            aectx = avcodec_alloc_context3(aenc);
            aectx->sample_rate = 48000;
            aectx->ch_layout = (AVChannelLayout)AV_CHANNEL_LAYOUT_STEREO;
            aectx->sample_fmt = aenc->sample_fmts ? aenc->sample_fmts[0] : AV_SAMPLE_FMT_FLTP;
            aectx->bit_rate = 192000;
            aectx->time_base = (AVRational){1, 48000};
            aost->time_base = aectx->time_base;
            if (oc->oformat->flags & AVFMT_GLOBALHEADER) aectx->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
            if (avcodec_open2(aectx, aenc, NULL) == 0) {
                avcodec_parameters_from_context(aost->codecpar, aectx);
                swr_alloc_set_opts2(&swr, &aectx->ch_layout, aectx->sample_fmt, aectx->sample_rate,
                                    &adctx->ch_layout, adctx->sample_fmt, adctx->sample_rate, 0, NULL);
                swr_init(swr);
                fifo = av_audio_fifo_alloc(aectx->sample_fmt, 2, 1);
            } else {
                avcodec_free_context(&aectx);
                aost = NULL;
            }
        }
    }

    if (!(oc->oformat->flags & AVFMT_NOFILE)) {
        if (avio_open(&oc->pb, mp4_path, AVIO_FLAG_WRITE) < 0) return -1;
    }
    if (avformat_write_header(oc, NULL) < 0) return -1;

    AVPacket *pkt = av_packet_alloc();
    AVFrame *frm = av_frame_alloc();
    AVFrame *vout = av_frame_alloc();
    vout->format = AV_PIX_FMT_YUV420P;
    vout->width = vectx->width;
    vout->height = vectx->height;
    av_frame_get_buffer(vout, 32);
    struct SwsContext *sws = sws_getContext(vdctx->width, vdctx->height, vdctx->pix_fmt,
                                            vectx->width, vectx->height, AV_PIX_FMT_YUV420P,
                                            SWS_BILINEAR, NULL, NULL, NULL);

    int64_t v_pts = 0, a_pts = 0;
    int v_eof = 0, a_eof = (aectx && afmt && fifo) ? 0 : 1;
    int fsz = (aectx && aectx->frame_size > 0) ? aectx->frame_size : 1024;
    AVPacket *apkt = av_packet_alloc();
    AVFrame *afrm_dec = av_frame_alloc();

    while (!v_eof || !a_eof) {
        int do_video = !v_eof && (a_eof || av_compare_ts(v_pts, vectx->time_base, a_pts, aectx->time_base) <= 0);
        if (do_video) {
            if (av_read_frame(vfmt, pkt) >= 0) {
                if (pkt->stream_index == vsi && avcodec_send_packet(vdctx, pkt) == 0) {
                    while (avcodec_receive_frame(vdctx, frm) == 0) {
                        av_frame_make_writable(vout);
                        sws_scale(sws, (const uint8_t * const *)frm->data, frm->linesize,
                                  0, vdctx->height, vout->data, vout->linesize);
                        vout->pts = v_pts++;
                        if (avcodec_send_frame(vectx, vout) == 0) flush_enc(vectx, oc, vost);
                    }
                }
                av_packet_unref(pkt);
            } else {
                avcodec_send_packet(vdctx, NULL);
                while (avcodec_receive_frame(vdctx, frm) == 0) {
                    av_frame_make_writable(vout);
                    sws_scale(sws, (const uint8_t * const *)frm->data, frm->linesize,
                              0, vdctx->height, vout->data, vout->linesize);
                    vout->pts = v_pts++;
                    if (avcodec_send_frame(vectx, vout) == 0) flush_enc(vectx, oc, vost);
                }
                avcodec_send_frame(vectx, NULL);
                flush_enc(vectx, oc, vost);
                v_eof = 1;
            }
        } else {
            while (av_audio_fifo_size(fifo) < fsz) {
                if (av_read_frame(afmt, apkt) >= 0) {
                    if (apkt->stream_index == asi && avcodec_send_packet(adctx, apkt) == 0) {
                        while (avcodec_receive_frame(adctx, afrm_dec) == 0) {
                            uint8_t **cbuf = NULL;
                            int max_out = (int)av_rescale_rnd(swr_get_delay(swr, adctx->sample_rate) + afrm_dec->nb_samples,
                                                              48000, adctx->sample_rate, AV_ROUND_UP);
                            av_samples_alloc_array_and_samples(&cbuf, NULL, 2, max_out, aectx->sample_fmt, 0);
                            int n = swr_convert(swr, cbuf, max_out, (const uint8_t **)afrm_dec->data, afrm_dec->nb_samples);
                            if (n > 0) av_audio_fifo_write(fifo, (void **)cbuf, n);
                            if (cbuf) { av_freep(&cbuf[0]); av_freep(&cbuf); }
                        }
                    }
                    av_packet_unref(apkt);
                } else {
                    a_eof = 1;
                    break;
                }
            }
            while (av_audio_fifo_size(fifo) >= fsz || (a_eof && av_audio_fifo_size(fifo) > 0)) {
                int chunk = av_audio_fifo_size(fifo) >= fsz ? fsz : av_audio_fifo_size(fifo);
                AVFrame *af = av_frame_alloc();
                af->nb_samples = chunk;
                af->ch_layout = aectx->ch_layout;
                af->format = aectx->sample_fmt;
                af->sample_rate = 48000;
                av_frame_get_buffer(af, 0);
                av_audio_fifo_read(fifo, (void **)af->data, chunk);
                af->pts = a_pts;
                a_pts += chunk;
                if (avcodec_send_frame(aectx, af) == 0) flush_enc(aectx, oc, aost);
                av_frame_free(&af);
            }
            if (a_eof) {
                avcodec_send_frame(aectx, NULL);
                flush_enc(aectx, oc, aost);
            }
        }
    }
    av_frame_free(&afrm_dec);
    av_packet_free(&apkt);

    av_write_trailer(oc);
    if (!(oc->oformat->flags & AVFMT_NOFILE)) avio_closep(&oc->pb);

    if (fifo) av_audio_fifo_free(fifo);
    if (swr) swr_free(&swr);
    if (aectx) avcodec_free_context(&aectx);
    if (adctx) avcodec_free_context(&adctx);
    if (afmt) avformat_close_input(&afmt);
    sws_freeContext(sws);
    av_frame_free(&vout);
    av_frame_free(&frm);
    av_packet_free(&pkt);
    avcodec_free_context(&vectx);
    avcodec_free_context(&vdctx);
    avformat_close_input(&vfmt);
    avformat_free_context(oc);
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "Usage: %s <input.sfd> <output.mp4>\n", argv[0]);
        return 1;
    }
    char vtmp[512], atmp[512];
    snprintf(vtmp, sizeof(vtmp), "/tmp/sfd_v_%d.m1v", (int)getpid());
    snprintf(atmp, sizeof(atmp), "/tmp/sfd_a_%d.adx", (int)getpid());

    int has_v = 0, has_a = 0;
    if (demux_sfd_sofdec_tools(argv[1], vtmp, atmp, &has_v, &has_a) != 0) {
        unlink(vtmp); unlink(atmp);
        fprintf(stderr, "Failed to demux SFD: %s\n", argv[1]);
        return 1;
    }
    int r = mux_to_mp4(vtmp, atmp, has_a, argv[2]);
    unlink(vtmp);
    unlink(atmp);
    if (r != 0) {
        fprintf(stderr, "Failed to mux MP4: %s\n", argv[2]);
        return 1;
    }
    printf("[sfd_to_mp4] Converted %s -> %s (audio=%d)\n", argv[1], argv[2], has_a);
    return 0;
}
