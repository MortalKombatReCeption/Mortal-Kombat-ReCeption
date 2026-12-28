#include "audio_sdl.h"
#include "mods.h"
#include "audio_decode.h"
#include <dirent.h>
#include <sys/stat.h>
#include "krnl_shim.h"
#include <SDL.h>
#include <ctype.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const int ima_step[89] = {
    7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,
    157,173,190,209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,
    1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,
    10442,11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767
};
static const int ima_idx_tbl[16] = { -1,-1,-1,-1,2,4,6,8,-1,-1,-1,-1,2,4,6,8 };

static SDL_AudioDeviceID g_dev = 0;

/* Standalone (non-recomp) BGM streaming state */
static uint8_t *g_msx_data = NULL;
static size_t   g_msx_start = 0x800;
static size_t   g_msx_end = 0x800;
static size_t   g_msx_pos = 0x800;

static inline int16_t ima_step_nibble(int nib, int *pred, int *idx, int shift)
{
    int step = ima_step[*idx];
    int diff = step >> 3;
    if (nib & 1) diff += step >> 2;
    if (nib & 2) diff += step >> 1;
    if (nib & 4) diff += step;
    *pred += (nib & 8) ? -diff : diff;
    if (*pred > 32767) *pred = 32767;
    if (*pred < -32768) *pred = -32768;
    *idx += ima_idx_tbl[nib];
    if (*idx < 0) *idx = 0;
    if (*idx > 88) *idx = 88;
    return (int16_t)(*pred >> shift);
}

/* Xbox IMA ADPCM mono block: 36 bytes -> 64 mono samples */
static void decode_xbox_adpcm_mono_block(const uint8_t *blk, int16_t *out)
{
    int p = (int16_t)((uint16_t)blk[0] | ((uint16_t)blk[1] << 8));
    int idx = blk[2];
    if (idx < 0) idx = 0; else if (idx > 88) idx = 88;
    int frame = 0;
    for (int i = 0; i < 32; i++) {
        uint8_t b = blk[4 + i];
        out[frame++] = ima_step_nibble(b & 0xF, &p, &idx, 0);
        out[frame++] = ima_step_nibble(b >> 4,  &p, &idx, 0);
    }
}

/* Xbox IMA ADPCM stereo block: 72 bytes -> 64 stereo frames.
 * Layout: 4B L hdr, 4B R hdr, then 8 chunks of (4B L nibbles, 4B R nibbles). */
static void decode_xbox_adpcm_stereo_block(const uint8_t *blk, int16_t *out, int shift)
{
    int pl = (int16_t)((uint16_t)blk[0] | ((uint16_t)blk[1] << 8));
    int il = blk[2];
    int pr = (int16_t)((uint16_t)blk[4] | ((uint16_t)blk[5] << 8));
    int ir = blk[6];
    if (il < 0) il = 0; else if (il > 88) il = 88;
    if (ir < 0) ir = 0; else if (ir > 88) ir = 88;

    int frame = 0;
    for (int c = 0; c < 8; c++) {
        const uint8_t *lc = blk + 8 + c * 8;
        const uint8_t *rc = lc + 4;
        for (int i = 0; i < 4; i++) {
            uint8_t lb = lc[i];
            uint8_t rb = rc[i];
            out[frame * 2 + 0] = ima_step_nibble(lb & 0xF, &pl, &il, shift);
            out[frame * 2 + 1] = ima_step_nibble(rb & 0xF, &pr, &ir, shift);
            frame++;
            out[frame * 2 + 0] = ima_step_nibble(lb >> 4,  &pl, &il, shift);
            out[frame * 2 + 1] = ima_step_nibble(rb >> 4,  &pr, &ir, shift);
            frame++;
        }
    }
}

/* 64-slot LRU bank cache (.mbx in RAM + .msx directory in RAM + on-demand .msx slice reader) */
#define MAX_SFX_BANKS  64
#define MAX_SFX_VOICES 48
#define PC_AUDIO_RATE  48000

typedef struct {
    uint32_t sample_id;
    uint32_t data_off;
    uint32_t data_sz;
    uint16_t fmt_tag; /* 0x0069 = Xbox IMA ADPCM, 0x0001 = 16-bit PCM */
    uint16_t ch;      /* 1 or 2 */
    uint32_t rate;    /* Hz */
} MsxSampleEntry;

typedef struct {
    char            name[32];
    uint8_t        *mbx;
    size_t          mbx_sz;
    uint16_t        n_trk;
    uint16_t        n_ev;
    uint32_t        off_18;
    uint32_t        off_ev;
    uint32_t        off_map;
    uint32_t       *seq_offs; /* cumulative byte offset in mbx for each track 0..n_trk-1 */
    FILE           *msx_fp;
    size_t          msx_sz;
    MsxSampleEntry *msx_tbl;
    uint32_t        msx_cnt;
    uint32_t        last_used;
    bool            failed;
} SfxBank;

typedef struct {
    int16_t *pcm;          /* stereo PC_AUDIO_RATE S16 */
    uint32_t frames;
    uint32_t pos;
    uint32_t delay_frames; /* initial sample delay before playback begins */
    uint32_t fade_in_pos;
    uint32_t fade_in_len;  /* initial type-2 envelope ramp-in frames */
    uint32_t voice_id;     /* non-zero handle from MkdSfxCmd, or 0 for unassociated */
    float    layer_vol;
    float    layer_pan;
    float    base_vol;
    float    base_pan;
    float    gain_scale;
    int      vol_l_q8;
    int      vol_r_q8;
    bool     loop;
    bool     is_vo;
    bool     is_music;
    bool     paused;
    bool     stopping;     /* 96-frame smooth ramp-down to avoid stop clicks */
    int      stop_rem;
    bool     active;
} SfxVoice;

static SfxBank  g_banks[MAX_SFX_BANKS];
static uint32_t g_bank_lru = 1;
static SfxVoice g_voices[MAX_SFX_VOICES];
static int      g_master_vol_q8 = 256;
static int      g_audio_log = -1;

static inline bool audio_log_enabled(void)
{
    if (g_audio_log < 0) {
        const char *e = getenv("MKD_AUDIO_LOG");
        g_audio_log = (e && e[0] && e[0] != '0') ? 1 : 0;
    }
    return g_audio_log != 0;
}

void audio_set_log(int on)
{
    if ((g_audio_log == 1) != (on != 0)) printf("[audio] sound log %s\n", on ? "on" : "off");
    g_audio_log = on ? 1 : 0;
}

static void SDLCALL audio_cb(void *userdata, Uint8 *stream, int len);

static bool ensure_audio_device(void)
{
    if (g_dev) return true;
    SDL_AudioSpec want = {0}, have = {0};
    want.freq = PC_AUDIO_RATE;
    want.format = AUDIO_S16SYS;
    want.channels = 2;
    want.samples = 1024;
    want.callback = audio_cb;
    g_dev = SDL_OpenAudioDevice(NULL, 0, &want, &have, 0);
    if (g_dev) SDL_PauseAudioDevice(g_dev, 0);
    return g_dev != 0;
}

/* Fold MKD 4.0 surround pan [-2..+2] onto stereo [-1..+1] */
static float pan_to_stereo_x(float pan)
{
    if (!(pan >= -2.0f)) pan = -2.0f;
    else if (pan > 2.0f) pan = 2.0f;
    if (pan > 1.0f) return 2.0f - pan;
    if (pan < -1.0f) return -2.0f - pan;
    return pan;
}

static void update_voice_gains(SfxVoice *sv)
{
    float v = sv->base_vol * sv->layer_vol;
    if (!(v > 0.0f)) v = 0.0f;
    if (v > 1.5f) v = 1.5f;

    float x = pan_to_stereo_x(sv->base_pan) + pan_to_stereo_x(sv->layer_pan);
    if (x < -1.0f) x = -1.0f;
    else if (x > 1.0f) x = 1.0f;

    float pan_l = (x <= 0.0f) ? 1.0f : (1.0f - x);
    float pan_r = (x >= 0.0f) ? 1.0f : (1.0f + x);

    int ql = (int)(v * pan_l * sv->gain_scale + 0.5f);
    int qr = (int)(v * pan_r * sv->gain_scale + 0.5f);
    if (ql < 0) ql = 0; else if (ql > 384) ql = 384;
    if (qr < 0) qr = 0; else if (qr > 384) qr = 384;
    sv->vol_l_q8 = ql;
    sv->vol_r_q8 = qr;
}

static int16_t  g_bgm_rem[64 * 2];
static int      g_bgm_rem_pos = 0;
static int      g_bgm_rem_len = 0;
static int16_t  g_bgm_prev[2] = {0, 0};
static int16_t  g_bgm_curr[2] = {0, 0};
static uint32_t g_bgm_phase = 0;

static void next_bgm_32k_frame(int16_t out[2])
{
    if (g_bgm_rem_pos >= g_bgm_rem_len) {
        if (g_msx_pos + 72 > g_msx_end) g_msx_pos = g_msx_start;
        decode_xbox_adpcm_stereo_block(g_msx_data + g_msx_pos, g_bgm_rem, 1);
        g_msx_pos += 72;
        g_bgm_rem_pos = 0;
        g_bgm_rem_len = 64;
    }
    out[0] = g_bgm_rem[g_bgm_rem_pos * 2 + 0];
    out[1] = g_bgm_rem[g_bgm_rem_pos * 2 + 1];
    g_bgm_rem_pos++;
}

static void SDLCALL audio_cb(void *userdata, Uint8 *stream, int len)
{
    (void)userdata;
    int16_t *dst = (int16_t *)stream;
    int frames_needed = len / 4; /* stereo s16 */

    if (g_msx_data && g_msx_end > g_msx_start) {
        for (int i = 0; i < frames_needed; i++) {
            g_bgm_phase += 32000u;
            while (g_bgm_phase >= PC_AUDIO_RATE) {
                g_bgm_phase -= PC_AUDIO_RATE;
                g_bgm_prev[0] = g_bgm_curr[0];
                g_bgm_prev[1] = g_bgm_curr[1];
                next_bgm_32k_frame(g_bgm_curr);
            }
            int32_t l = g_bgm_prev[0] + (((int32_t)(g_bgm_curr[0] - g_bgm_prev[0]) * (int32_t)g_bgm_phase) / PC_AUDIO_RATE);
            int32_t r = g_bgm_prev[1] + (((int32_t)(g_bgm_curr[1] - g_bgm_prev[1]) * (int32_t)g_bgm_phase) / PC_AUDIO_RATE);
            dst[i * 2 + 0] = (int16_t)l;
            dst[i * 2 + 1] = (int16_t)r;
        }
    } else {
        memset(dst, 0, (size_t)frames_needed * 4);
    }

    int mvol = g_master_vol_q8;
    for (int v = 0; v < MAX_SFX_VOICES; v++) {
        SfxVoice *sv = &g_voices[v];
        if (!sv->active || !sv->pcm || sv->frames == 0) continue;
        if (sv->paused && !sv->stopping) continue;

        int vl = (sv->vol_l_q8 * mvol) >> 8;
        int vr = (sv->vol_r_q8 * mvol) >> 8;

        for (int i = 0; i < frames_needed; i++) {
            if (sv->delay_frames > 0) {
                if (sv->stopping) {
                    free(sv->pcm);
                    sv->pcm = NULL;
                    sv->active = false;
                    sv->stopping = false;
                    sv->voice_id = 0;
                    break;
                }
                sv->delay_frames--;
                continue;
            }
            if (sv->pos >= sv->frames) {
                if (sv->loop && !sv->stopping) {
                    sv->pos = 0;
                } else {
                    free(sv->pcm);
                    sv->pcm = NULL;
                    sv->active = false;
                    sv->voice_id = 0;
                    break;
                }
            }
            int cur_vl = vl;
            int cur_vr = vr;
            if (sv->fade_in_pos < sv->fade_in_len) {
                cur_vl = (int)(((int64_t)cur_vl * sv->fade_in_pos) / sv->fade_in_len);
                cur_vr = (int)(((int64_t)cur_vr * sv->fade_in_pos) / sv->fade_in_len);
                sv->fade_in_pos++;
            }
            if (sv->stopping) {
                if (sv->stop_rem <= 0) {
                    free(sv->pcm);
                    sv->pcm = NULL;
                    sv->active = false;
                    sv->stopping = false;
                    sv->voice_id = 0;
                    break;
                }
                cur_vl = (cur_vl * sv->stop_rem) / 96;
                cur_vr = (cur_vr * sv->stop_rem) / 96;
                sv->stop_rem--;
            }
            int l = dst[i * 2 + 0] + ((sv->pcm[sv->pos * 2 + 0] * cur_vl) >> 8);
            int r = dst[i * 2 + 1] + ((sv->pcm[sv->pos * 2 + 1] * cur_vr) >> 8);
            if (l > 32767) l = 32767; else if (l < -32768) l = -32768;
            if (r > 32767) r = 32767; else if (r < -32768) r = -32768;
            dst[i * 2 + 0] = (int16_t)l;
            dst[i * 2 + 1] = (int16_t)r;
            sv->pos++;
        }
        if (sv->active && !sv->loop && sv->pos >= sv->frames) {
            if (audio_log_enabled() && sv->is_vo) {
                fprintf(stderr, "[audio] VO completed: voice_id=0x%08X frames=%u\n", sv->voice_id, sv->frames);
            }
            free(sv->pcm);
            sv->pcm = NULL;
            sv->active = false;
            sv->voice_id = 0;
        }
    }
    if (audio_log_enabled()) {
        static uint32_t s_cb_cnt = 0;
        static int32_t  s_peak = 0;
        for (int i = 0; i < frames_needed * 2; i++) {
            int32_t a = dst[i] < 0 ? -dst[i] : dst[i];
            if (a > s_peak) s_peak = a;
        }
        if ((++s_cb_cnt % 94u) == 0u) { /* ~every 2s at 48kHz/1024 */
            fprintf(stderr, "[audio] mixer_cb #%u peak_pcm=%d\n", s_cb_cnt, (int)s_peak);
            s_peak = 0;
        }
    }
}

static FILE *open_snd_file(const char *bank, const char *ext, size_t *out_sz)
{
    char lbank[32];
    size_t bi = 0;
    for (; bank[bi] && bi + 1 < sizeof(lbank); bi++) {
        lbank[bi] = (char)tolower((unsigned char)bank[bi]);
    }
    lbank[bi] = 0;

    char cfg_dir[560];
    cfg_dir[0] = 0;
    if (g_pc_cfg.mkd_data[0]) {
        snprintf(cfg_dir, sizeof(cfg_dir), "%s/sndsxbox", g_pc_cfg.mkd_data);
    }

    const char *dirs[6];
    int nd = 0;
    if (cfg_dir[0]) dirs[nd++] = cfg_dir;
    dirs[nd++] = "sndsxbox";
    dirs[nd++] = "orig/mkd/sndsxbox";
    dirs[nd++] = "mkd/sndsxbox";
    dirs[nd] = NULL;

    char path[640];
    {
        char rel[96];
        snprintf(rel, sizeof(rel), "sndsxbox/%s.%s", bank, ext);
        if (mods_resolve("files", rel, path, sizeof(path))) {
            FILE *mf = fopen(path, "rb");
            if (mf && fseek(mf, 0, SEEK_END) == 0) {
                long sz = ftell(mf);
                fseek(mf, 0, SEEK_SET);
                if (sz > 0) {
                    printf("[mods] sound bank %s.%s -> %s\n", bank, ext, path);
                    if (out_sz) *out_sz = (size_t)sz;
                    return mf;
                }
            }
            if (mf) fclose(mf);
        }
    }
    for (int i = 0; i < nd; i++) {
        snprintf(path, sizeof(path), "%s/%s.%s", dirs[i], lbank, ext);
        FILE *f = fopen(path, "rb");
        if (!f && strcmp(lbank, bank) != 0) {
            snprintf(path, sizeof(path), "%s/%s.%s", dirs[i], bank, ext);
            f = fopen(path, "rb");
        }
        if (!f) continue;
        if (fseek(f, 0, SEEK_END) == 0) {
            long sz = ftell(f);
            fseek(f, 0, SEEK_SET);
            if (sz > 0) {
                if (out_sz) *out_sz = (size_t)sz;
                return f;
            }
        }
        fclose(f);
    }
    return NULL;
}

static void free_bank_slot(SfxBank *b)
{
    if (b->msx_fp) { fclose(b->msx_fp); b->msx_fp = NULL; }
    free(b->mbx);      b->mbx = NULL;
    free(b->seq_offs); b->seq_offs = NULL;
    free(b->msx_tbl);  b->msx_tbl = NULL;
    memset(b, 0, sizeof(*b));
}

static uint16_t rd_u16(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t rd_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static SfxBank *get_bank(const char *bank)
{
    for (int i = 0; i < MAX_SFX_BANKS; i++) {
        if (g_banks[i].name[0] && strcasecmp(g_banks[i].name, bank) == 0) {
            g_banks[i].last_used = ++g_bank_lru;
            return g_banks[i].failed ? NULL : &g_banks[i];
        }
    }

    int slot = -1;
    for (int i = 0; i < MAX_SFX_BANKS; i++) {
        if (!g_banks[i].name[0]) { slot = i; break; }
    }
    if (slot < 0) {
        slot = 0;
        for (int i = 1; i < MAX_SFX_BANKS; i++) {
            if (g_banks[i].last_used < g_banks[slot].last_used) slot = i;
        }
        free_bank_slot(&g_banks[slot]);
    }

    SfxBank *b = &g_banks[slot];
    snprintf(b->name, sizeof(b->name), "%s", bank);
    b->last_used = ++g_bank_lru;

    size_t mbx_sz = 0;
    FILE *mbx_fp = open_snd_file(bank, "mbx", &mbx_sz);
    if (!mbx_fp || mbx_sz < 0x24 || mbx_sz > 0x400000) {
        if (mbx_fp) fclose(mbx_fp);
        b->failed = true;
        return NULL;
    }
    b->mbx = (uint8_t *)malloc(mbx_sz);
    if (!b->mbx || fread(b->mbx, 1, mbx_sz, mbx_fp) != mbx_sz) {
        fclose(mbx_fp);
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }
    fclose(mbx_fp);
    b->mbx_sz = mbx_sz;

    b->n_trk   = rd_u16(b->mbx + 0x0A);
    b->n_ev    = rd_u16(b->mbx + 0x0C);
    b->off_18  = rd_u32(b->mbx + 0x18);
    b->off_ev  = rd_u32(b->mbx + 0x1C);
    b->off_map = rd_u32(b->mbx + 0x20);
    if (b->n_trk == 0 || b->off_18 + (size_t)b->n_trk * 16 > mbx_sz ||
        b->off_map + (size_t)b->n_ev * 2 > mbx_sz || b->off_ev > mbx_sz) {
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }

    b->seq_offs = (uint32_t *)malloc((size_t)b->n_trk * sizeof(uint32_t));
    if (!b->seq_offs) {
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }
    uint32_t cur_off = b->off_ev;
    for (uint16_t t = 0; t < b->n_trk; t++) {
        b->seq_offs[t] = cur_off;
        uint32_t ncmd = rd_u32(b->mbx + b->off_18 + (size_t)t * 16 + 8);
        cur_off += ncmd * 48u;
    }

    size_t msx_sz = 0;
    FILE *msx_fp = open_snd_file(bank, "msx", &msx_sz);
    if (!msx_fp || msx_sz < 0x40) {
        if (msx_fp) fclose(msx_fp);
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }
    b->msx_fp = msx_fp;
    b->msx_sz = msx_sz;

    uint8_t top[0x34];
    if (fread(top, 1, sizeof(top), msx_fp) != sizeof(top)) {
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }
    uint32_t msx_cnt = rd_u32(top + 4);
    uint32_t msx_hdr = rd_u32(top + 8);
    if (msx_cnt == 0 || msx_cnt > 16384 || 0x34u + (size_t)msx_cnt * 24u > msx_sz) {
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }

    size_t hdr_read = msx_hdr;
    size_t min_tbl  = 0x34u + (size_t)msx_cnt * 24u;
    if (hdr_read < min_tbl) hdr_read = min_tbl;
    if (hdr_read > msx_sz)  hdr_read = msx_sz;
    if (hdr_read > 0x100000u) hdr_read = min_tbl;

    uint8_t *hdr_buf = (uint8_t *)malloc(hdr_read);
    b->msx_tbl = (MsxSampleEntry *)calloc(msx_cnt, sizeof(MsxSampleEntry));
    if (!hdr_buf || !b->msx_tbl) {
        free(hdr_buf);
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }
    fseek(msx_fp, 0, SEEK_SET);
    if (fread(hdr_buf, 1, hdr_read, msx_fp) != hdr_read) {
        free(hdr_buf);
        free_bank_slot(b);
        snprintf(b->name, sizeof(b->name), "%s", bank);
        b->last_used = g_bank_lru;
        b->failed = true;
        return NULL;
    }

    b->msx_cnt = msx_cnt;

    for (uint32_t i = 0; i < msx_cnt; i++) {
        const uint8_t *e = hdr_buf + 0x34 + (size_t)i * 24u;
        uint32_t sid    = rd_u32(e + 0);
        uint32_t doff   = rd_u32(e + 4);
        uint32_t dsz    = rd_u32(e + 8);
        uint32_t roff   = rd_u32(e + 12);
        uint32_t is_ram = rd_u32(e + 20);
        b->msx_tbl[i].sample_id = sid;
        b->msx_tbl[i].data_off  = (is_ram ? msx_hdr : 0u) + doff;
        b->msx_tbl[i].data_sz   = dsz;
        if (dsz == 0) continue;

        uint8_t wf[8];
        bool wf_ok = false;
        if ((size_t)roff + 28u <= hdr_read) {
            memcpy(wf, hdr_buf + roff + 20u, 8);
            wf_ok = true;
        } else if ((size_t)roff + 28u <= msx_sz && fseek(msx_fp, (long)(roff + 20u), SEEK_SET) == 0) {
            wf_ok = (fread(wf, 1, 8, msx_fp) == 8);
        }
        if (wf_ok) {
            b->msx_tbl[i].fmt_tag = rd_u16(wf + 0);
            b->msx_tbl[i].ch      = rd_u16(wf + 2);
            b->msx_tbl[i].rate    = rd_u32(wf + 4);
        }
    }
    free(hdr_buf);
    return b;
}

/* ---- Mod sound / music replacements ---------------------------------------------
 * mods/<id>/audio/<bank>/<sid>[_any_text].<wav|ogg|mp3|flac|opus|m4a>, sid decimal or 0x hex
 * (the names written by --dump-audio). Each bank folder is indexed once, the first time
 * the bank plays; decoded audio is cached for the rest of the session. */
typedef struct {
    uint32_t sid;
    char     path[1200];
    int16_t *pcm;
    uint32_t frames;
    bool     tried;
} AmEntry;

typedef struct {
    char     bank[32];
    AmEntry *e;
    int      n;
} AmBank;

#define AM_MAX_BANKS 256
static AmBank g_am[AM_MAX_BANKS];
static int    g_am_n;
static int    g_am_any = -1;
static bool   g_am_bypass;

static bool am_audio_ext(const char *name)
{
    static const char *exts[] = { ".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a", ".aac", NULL };
    size_t l = strlen(name);
    for (int i = 0; exts[i]; i++) {
        size_t el = strlen(exts[i]);
        if (l > el && strcasecmp(name + l - el, exts[i]) == 0) return true;
    }
    return false;
}

static bool am_any(void)
{
    if (g_am_any < 0) {
        g_am_any = 0;
        for (int i = 0; i < mods_count(); i++) {
            ModInfo *m = mods_get(i);
            char d[900];
            snprintf(d, sizeof(d), "%s/audio", m->dir);
            DIR *dd = m->enabled ? opendir(d) : NULL;
            if (dd) { closedir(dd); g_am_any = 1; break; }
        }
    }
    return g_am_any == 1;
}

static AmBank *am_bank(const char *bank)
{
    for (int i = 0; i < g_am_n; i++)
        if (strcasecmp(g_am[i].bank, bank) == 0) return &g_am[i];
    if (g_am_n >= AM_MAX_BANKS) return NULL;
    AmBank *ab = &g_am[g_am_n++];
    memset(ab, 0, sizeof(*ab));
    snprintf(ab->bank, sizeof(ab->bank), "%s", bank);
    int cap = 0;
    for (int i = 0; i < mods_count(); i++) {   /* load order: later mods overwrite */
        ModInfo *m = mods_get(i);
        if (!m->enabled) continue;
        char d[900];
        int pl = snprintf(d, sizeof(d), "%s/audio", m->dir);
        snprintf(d + pl, sizeof(d) - (size_t)pl, "/%s", bank);
        if (!mods_fix_case(d, (size_t)pl)) continue;
        DIR *dd = opendir(d);
        if (!dd) continue;
        struct dirent *de;
        while ((de = readdir(dd)) != NULL) {
            const char *nm = de->d_name;
            if (!am_audio_ext(nm)) continue;
            char *end = NULL;
            unsigned long sid = (nm[0] == '0' && (nm[1] == 'x' || nm[1] == 'X'))
                              ? strtoul(nm + 2, &end, 16) : strtoul(nm, &end, 10);
            if (end == nm || (end && *end != '.' && *end != '_' && *end != '-' && *end != ' ')) continue;
            AmEntry *e = NULL;
            for (int k = 0; k < ab->n; k++) if (ab->e[k].sid == (uint32_t)sid) { e = &ab->e[k]; break; }
            if (!e) {
                if (ab->n == cap) {
                    int nc = cap ? cap * 2 : 16;
                    AmEntry *ne = (AmEntry *)realloc(ab->e, (size_t)nc * sizeof(AmEntry));
                    if (!ne) break;
                    ab->e = ne;
                    cap = nc;
                }
                e = &ab->e[ab->n++];
                memset(e, 0, sizeof(*e));
                e->sid = (uint32_t)sid;
            }
            snprintf(e->path, sizeof(e->path), "%s/%s", d, nm);
        }
        closedir(dd);
    }
    if (ab->n) printf("[mods] audio: %d replacement(s) for bank '%s'\n", ab->n, bank);
    return ab;
}

/* Returns cached 48 kHz stereo PCM (not owned by the caller) or NULL. */
static const int16_t *am_get(const char *bank, uint32_t sid, uint32_t *frames)
{
    *frames = 0;
    if (g_am_bypass || !am_any()) return NULL;
    AmBank *ab = am_bank(bank);
    if (!ab) return NULL;
    for (int k = 0; k < ab->n; k++) {
        AmEntry *e = &ab->e[k];
        if (e->sid != sid) continue;
        if (!e->tried) {
            e->tried = true;
            e->pcm = audio_decode_file_48k(e->path, &e->frames);
            if (e->pcm) printf("[mods] audio: %s 0x%08X -> %s (%.2fs)\n", bank, sid, e->path, e->frames / 48000.0);
            else printf("[mods] audio: could not decode %s, keeping the original sound\n", e->path);
        }
        *frames = e->frames;
        return e->pcm;
    }
    return NULL;
}

static int16_t *decode_msx_sample(SfxBank *b, uint32_t sample_id, float pitch,
                                  bool loop, bool seamless_in, bool seamless_out,
                                  uint32_t *out_frames)
{
    *out_frames = 0;
    if (!b || !b->msx_fp || !b->msx_tbl) return NULL;

    uint32_t src_frames = 0;
    int16_t *src_pcm = NULL;
    uint16_t ch = 2;
    uint32_t src_rate = PC_AUDIO_RATE;

    uint32_t rep_frames = 0;
    const int16_t *rep = am_get(b->name, sample_id, &rep_frames);
    if (rep && rep_frames) {
        src_pcm = (int16_t *)malloc((size_t)rep_frames * 2u * sizeof(int16_t));
        if (!src_pcm) return NULL;
        memcpy(src_pcm, rep, (size_t)rep_frames * 2u * sizeof(int16_t));
        src_frames = rep_frames;
        goto have_src;
    }

    const MsxSampleEntry *me = NULL;
    for (uint32_t i = 0; i < b->msx_cnt; i++) {
        if (b->msx_tbl[i].sample_id == sample_id && b->msx_tbl[i].data_sz > 0) {
            me = &b->msx_tbl[i];
            break;
        }
    }
    if (!me) return NULL;
    if ((size_t)me->data_off + me->data_sz > b->msx_sz) return NULL;
    if ((me->ch != 1 && me->ch != 2) || me->rate < 4000 || me->rate > 96000) return NULL;
    if (me->fmt_tag != 0x0069 && me->fmt_tag != 0x0001) return NULL;

    uint8_t *raw = (uint8_t *)malloc(me->data_sz);
    if (!raw) return NULL;
    if (fseek(b->msx_fp, (long)me->data_off, SEEK_SET) != 0 ||
        fread(raw, 1, me->data_sz, b->msx_fp) != me->data_sz) {
        free(raw);
        return NULL;
    }

    ch = me->ch;
    src_rate = me->rate;

    if (me->fmt_tag == 0x0069) {
        uint32_t blk_sz = (ch == 1) ? 36u : 72u;
        uint32_t n_blk  = me->data_sz / blk_sz;
        if (n_blk == 0) { free(raw); return NULL; }
        src_frames = n_blk * 64u;
        src_pcm = (int16_t *)malloc((size_t)src_frames * ch * sizeof(int16_t));
        if (!src_pcm) { free(raw); return NULL; }
        for (uint32_t i = 0; i < n_blk; i++) {
            const uint8_t *blk = raw + (size_t)i * blk_sz;
            if (ch == 1) decode_xbox_adpcm_mono_block(blk, src_pcm + (size_t)i * 64u);
            else         decode_xbox_adpcm_stereo_block(blk, src_pcm + (size_t)i * 128u, 0);
        }
    } else {
        uint32_t frame_bytes = (uint32_t)ch * 2u;
        src_frames = me->data_sz / frame_bytes;
        if (src_frames == 0) { free(raw); return NULL; }
        src_pcm = (int16_t *)malloc((size_t)src_frames * ch * sizeof(int16_t));
        if (!src_pcm) { free(raw); return NULL; }
        memcpy(src_pcm, raw, (size_t)src_frames * frame_bytes);
    }
    free(raw);

have_src:
    if (!(pitch >= 0.5f)) pitch = 0.5f;
    else if (pitch > 1.5f) pitch = 1.5f;
    uint32_t eff_rate = (uint32_t)((float)src_rate * pitch + 0.5f);
    if (eff_rate < 2000) eff_rate = 2000;

    uint32_t dst_frames = (uint32_t)(((uint64_t)src_frames * PC_AUDIO_RATE) / eff_rate);
    if (dst_frames == 0) { free(src_pcm); return NULL; }
    int16_t *dst_pcm = (int16_t *)malloc((size_t)dst_frames * 2u * sizeof(int16_t));
    if (!dst_pcm) { free(src_pcm); return NULL; }

    for (uint32_t i = 0; i < dst_frames; i++) {
        uint64_t num = (uint64_t)i * eff_rate;
        uint32_t si0 = (uint32_t)(num / PC_AUDIO_RATE);
        uint32_t frac = (uint32_t)(num % PC_AUDIO_RATE);
        if (si0 >= src_frames) si0 = src_frames - 1u;
        uint32_t si1 = (si0 + 1u < src_frames) ? (si0 + 1u) : (loop ? 0u : si0);
        if (ch == 1) {
            int32_t s = src_pcm[si0] + (((int32_t)(src_pcm[si1] - src_pcm[si0]) * (int32_t)frac) / PC_AUDIO_RATE);
            dst_pcm[i * 2 + 0] = (int16_t)s;
            dst_pcm[i * 2 + 1] = (int16_t)s;
        } else {
            int32_t l = src_pcm[si0 * 2 + 0] + (((int32_t)(src_pcm[si1 * 2 + 0] - src_pcm[si0 * 2 + 0]) * (int32_t)frac) / PC_AUDIO_RATE);
            int32_t r = src_pcm[si0 * 2 + 1] + (((int32_t)(src_pcm[si1 * 2 + 1] - src_pcm[si0 * 2 + 1]) * (int32_t)frac) / PC_AUDIO_RATE);
            dst_pcm[i * 2 + 0] = (int16_t)l;
            dst_pcm[i * 2 + 1] = (int16_t)r;
        }
    }
    free(src_pcm);

    if (!loop) {
        uint32_t fi_len = seamless_in ? 8u : 48u;
        uint32_t fo_len = seamless_out ? 8u : 48u;
        if (fi_len > dst_frames) fi_len = dst_frames;
        if (fo_len > dst_frames) fo_len = dst_frames;
        for (uint32_t i = 0; i < fi_len; i++) {
            dst_pcm[i * 2 + 0] = (int16_t)((dst_pcm[i * 2 + 0] * (int32_t)i) / (int32_t)fi_len);
            dst_pcm[i * 2 + 1] = (int16_t)((dst_pcm[i * 2 + 1] * (int32_t)i) / (int32_t)fi_len);
        }
        for (uint32_t i = 0; i < fo_len; i++) {
            uint32_t ti = dst_frames - 1u - i;
            dst_pcm[ti * 2 + 0] = (int16_t)((dst_pcm[ti * 2 + 0] * (int32_t)i) / (int32_t)fo_len);
            dst_pcm[ti * 2 + 1] = (int16_t)((dst_pcm[ti * 2 + 1] * (int32_t)i) / (int32_t)fo_len);
        }
    } else if (dst_frames >= 64u) {
        /* Smooth loop wrap boundary over 32 frames to prevent loop clicks */
        for (uint32_t i = 0; i < 32u; i++) {
            uint32_t ti = dst_frames - 32u + i;
            int32_t w_end = (int32_t)(32u - i);
            int32_t w_beg = (int32_t)i;
            dst_pcm[ti * 2 + 0] = (int16_t)((dst_pcm[ti * 2 + 0] * w_end + dst_pcm[0] * w_beg) / 32);
            dst_pcm[ti * 2 + 1] = (int16_t)((dst_pcm[ti * 2 + 1] * w_end + dst_pcm[1] * w_beg) / 32);
        }
    }

    *out_frames = dst_frames;
    return dst_pcm;
}

static bool is_vo_bank(const char *bank, uint8_t cat)
{
    if (cat == 6 || cat == 8 || cat == 10 || cat == 11) return true;
    size_t len = strlen(bank);
    if (len >= 3 && strcasecmp(bank + len - 3, "_vo") == 0) return true;
    if (strncasecmp(bank, "announcr", 8) == 0) return true;
    if (strcasecmp(bank, "konq_nis_intro") == 0) return true;
    return false;
}

static bool is_music_bank(const char *bank, uint8_t cat)
{
    if (cat == 2 || cat == 7) return true;
    if (strcasecmp(bank, "shell_music") == 0 || strncasecmp(bank, "music_", 6) == 0) return true;
    return false;
}

static bool is_ambient_bank(uint8_t cat)
{
    return cat == 3;
}

#define MAX_MBX_LAYERS 8

typedef struct {
    uint32_t sid;
    uint32_t delay_frames;
    uint32_t fade_in_frames;
    float    vol;
    float    pan;
    float    pitch;
    bool     loop;
} MbxLayer;

static int parse_mbx_event(SfxBank *b, uint32_t sfx_idx, MbxLayer out_layers[MAX_MBX_LAYERS])
{
    if (!b || sfx_idx >= b->n_ev) return 0;
    int trk = (int)(*(const int16_t *)(b->mbx + b->off_map + (size_t)sfx_idx * 2u)) - 1;
    if (trk < 0 || trk >= (int)b->n_trk) return 0;

    uint32_t soff = b->seq_offs[trk];
    uint32_t ncmd = rd_u32(b->mbx + b->off_18 + (size_t)trk * 16u + 8u);
    if (ncmd == 0 || (size_t)soff + (size_t)ncmd * 48u > b->mbx_sz) return 0;

    /* Scan for type-5 random/variation group and type-2 target envelope volume */
    bool is_random_group = (*(const int8_t *)(b->mbx + soff + 8u) == 5);
    float max_env_vol = 0.0f;

    for (uint32_t c = 0; c < ncmd; c++) {
        const uint8_t *rec = b->mbx + soff + (size_t)c * 48u;
        int8_t ctype = *(const int8_t *)(rec + 8u);
        if (ctype == 2) {
            float ev_vol = *(const float *)(rec + 32u);
            if (ev_vol > max_env_vol) max_env_vol = ev_vol;
        } else if (ctype == 7) {
            break;
        }
    }

    if (is_random_group) {
        uint32_t cand_idx[32];
        int n_cand = 0;
        for (uint32_t c = 1; c < ncmd && n_cand < 32; c++) {
            const uint8_t *rec = b->mbx + soff + (size_t)c * 48u;
            int8_t ctype = *(const int8_t *)(rec + 8u);
            if (ctype == 6 || ctype == 7) break;
            if (ctype == 1 && rd_u32(rec) != 0 && rd_u32(rec) != 0xFFFFFFFFu) {
                cand_idx[n_cand++] = c;
            }
        }
        if (n_cand == 0) return 0;
        uint32_t pick = cand_idx[(uint32_t)rand() % (uint32_t)n_cand];
        const uint8_t *rec = b->mbx + soff + (size_t)pick * 48u;
        int16_t rep  = *(const int16_t *)(rec + 10u);
        float   cvol = *(const float *)(rec + 32u);
        float   cpan = *(const float *)(rec + 36u);
        float   cpit = *(const float *)(rec + 40u);
        if (cvol <= 0.001f && max_env_vol > 0.0f) cvol = max_env_vol;
        if (!(cvol > 0.0f)) cvol = 1.0f;
        if (!(cpit >= 0.5f && cpit <= 2.0f)) cpit = 1.0f;
        out_layers[0].sid            = rd_u32(rec);
        out_layers[0].delay_frames   = 0u;
        out_layers[0].fade_in_frames = 0u;
        out_layers[0].vol            = cvol;
        out_layers[0].pan            = cpan;
        out_layers[0].pitch          = cpit;
        out_layers[0].loop           = (rep == 0);
        return 1;
    }

    int n_out = 0;
    float cur_delay_sec = 0.0f;
    for (uint32_t c = 0; c < ncmd && n_out < MAX_MBX_LAYERS; c++) {
        const uint8_t *rec = b->mbx + soff + (size_t)c * 48u;
        int8_t ctype = *(const int8_t *)(rec + 8u);
        if (ctype == 7) break;

        float dt = *(const float *)(rec + 24u);
        if (dt > 0.0f && dt < 600.0f) cur_delay_sec += dt;
        if (ctype != 1) continue;

        uint32_t sid = rd_u32(rec);
        if (sid == 0 || sid == 0xFFFFFFFFu) continue;

        int16_t  rep     = *(const int16_t *)(rec + 10u);
        float    cvol    = *(const float *)(rec + 32u);
        float    cpan    = *(const float *)(rec + 36u);
        float    cpit    = *(const float *)(rec + 40u);
        uint32_t delay_f = (uint32_t)(cur_delay_sec * (float)PC_AUDIO_RATE + 0.5f);
        uint32_t fade_f  = 0u;

        /* Apply paired type-2 initial ramp/pan/pitch modifier when present (e.g. shell ev=50 wind) */
        if (c + 1u < ncmd) {
            const uint8_t *nrec = b->mbx + soff + (size_t)(c + 1u) * 48u;
            if (*(const int8_t *)(nrec + 8u) == 2 && *(const float *)(nrec + 24u) == 0.0f &&
                rd_u32(nrec + 12u) == c) {
                float rsec = *(const float *)(nrec + 28u);
                float nvol = *(const float *)(nrec + 32u);
                float npan = *(const float *)(nrec + 36u);
                float npit = *(const float *)(nrec + 40u);
                if (cvol <= 0.001f && rsec > 0.05f && rsec < 30.0f) {
                    fade_f = (uint32_t)(rsec * (float)PC_AUDIO_RATE + 0.5f);
                }
                if (nvol > cvol) cvol = nvol;
                cpan = npan;
                if (npit >= 0.5f && npit <= 2.0f) cpit = npit;
            }
        }

        /* Skip rear-surround (>1.0) duplicate of an already-queued front stereo sample */
        bool dup = false;
        if (fabsf(cpan) > 1.01f) {
            for (int k = 0; k < n_out; k++) {
                if (out_layers[k].sid == sid) {
                    dup = true;
                    break;
                }
            }
        }
        if (dup) continue;

        if (cvol <= 0.001f && max_env_vol > 0.0f) cvol = max_env_vol;
        if (!(cpit >= 0.5f && cpit <= 2.0f)) cpit = 1.0f;

        out_layers[n_out].sid            = sid;
        out_layers[n_out].delay_frames   = delay_f;
        out_layers[n_out].fade_in_frames = fade_f;
        out_layers[n_out].vol            = cvol;
        out_layers[n_out].pan            = cpan;
        out_layers[n_out].pitch          = cpit;
        out_layers[n_out].loop           = (rep == 0);
        n_out++;
    }
    return n_out;
}

static int alloc_voice_slot(void)
{
    for (int v = 0; v < MAX_SFX_VOICES; v++) {
        if (!g_voices[v].active) return v;
    }
    /* Prefer stealing a stopping voice, then a non-looping non-VO voice closest to completion */
    for (int v = 0; v < MAX_SFX_VOICES; v++) {
        if (g_voices[v].stopping) return v;
    }
    int best = -1;
    for (int v = 0; v < MAX_SFX_VOICES; v++) {
        if (!g_voices[v].loop && !g_voices[v].is_vo) {
            if (best < 0 || g_voices[v].pos > g_voices[best].pos) best = v;
        }
    }
    if (best >= 0) return best;
    best = 0;
    for (int v = 1; v < MAX_SFX_VOICES; v++) {
        if (g_voices[v].pos > g_voices[best].pos) best = v;
    }
    return best;
}

static void play_sfx_internal(uint32_t voice_id, const char *bank, uint32_t sfx_idx,
                              float vol, float pan, float pitch, uint8_t category)
{
    if (!bank || !bank[0] || !ensure_audio_device()) return;

    if (strncmp(bank, "mod:", 4) == 0) {
        /* sounds that exist only in mods (recomp: sound ids 0x7000+, e.g. the imported MK: Deadly
         * Alliance fighters' announcer names): mods/<mod>/audio/<bank>/<index>.<wav|ogg|...> */
        uint32_t fr = 0;
        const int16_t *src = am_get(bank + 4, sfx_idx, &fr);
        if (!src || !fr) {
            if (audio_log_enabled()) fprintf(stderr, "[audio] MISS mod sound %s/%u\n", bank + 4, sfx_idx);
            return;
        }
        int16_t *pcm = (int16_t *)malloc((size_t)fr * 4u);
        if (!pcm) return;
        memcpy(pcm, src, (size_t)fr * 4u);
        SDL_LockAudioDevice(g_dev);
        int slot = alloc_voice_slot();
        free(g_voices[slot].pcm);
        memset(&g_voices[slot], 0, sizeof(SfxVoice));
        g_voices[slot].pcm        = pcm;
        g_voices[slot].frames     = fr;
        g_voices[slot].voice_id   = voice_id;
        g_voices[slot].layer_vol  = 1.0f;
        g_voices[slot].layer_pan  = 0.0f;
        g_voices[slot].base_vol   = vol;
        g_voices[slot].base_pan   = pan;
        g_voices[slot].gain_scale = 185.0f;
        g_voices[slot].is_vo      = true;
        g_voices[slot].active     = true;
        update_voice_gains(&g_voices[slot]);
        SDL_UnlockAudioDevice(g_dev);
        if (audio_log_enabled()) fprintf(stderr, "[audio] PLAY mod sound %s/%u (%u frames)\n", bank + 4, sfx_idx, fr);
        return;
    }

    bool vo  = is_vo_bank(bank, category);
    bool mus = is_music_bank(bank, category);
    bool amb = !vo && !mus && is_ambient_bank(category);

    /* 20ms same-event burst guard for non-VO one-shot SFX */
    if (!vo && !mus) {
        static struct { char bank[32]; uint32_t idx; uint32_t ticks; } s_cd[16];
        static int s_cd_next = 0;
        uint32_t now = SDL_GetTicks();
        for (int i = 0; i < 16; i++) {
            if (s_cd[i].idx == sfx_idx && strcasecmp(s_cd[i].bank, bank) == 0 && (now - s_cd[i].ticks) < 20u) {
                return;
            }
        }
        snprintf(s_cd[s_cd_next].bank, sizeof(s_cd[s_cd_next].bank), "%s", bank);
        s_cd[s_cd_next].idx = sfx_idx;
        s_cd[s_cd_next].ticks = now;
        s_cd_next = (s_cd_next + 1) & 15;
    }

    SfxBank *b = get_bank(bank);
    if (!b) {
        if (audio_log_enabled()) fprintf(stderr, "[audio] MISS bank='%s' idx=%u\n", bank, sfx_idx);
        return;
    }

    MbxLayer layers[MAX_MBX_LAYERS];
    int n_layers = parse_mbx_event(b, sfx_idx, layers);
    if (n_layers <= 0) {
        if (audio_log_enabled()) fprintf(stderr, "[audio] MISS event bank='%s' idx=%u/%u\n", bank, sfx_idx, b->n_ev);
        return;
    }

    int n_simul = 0;
    for (int k = 0; k < n_layers; k++) {
        if (layers[k].delay_frames == 0u || (!mus && layers[k].loop)) n_simul++;
    }
    float simul_atten = (n_simul > 1) ? (1.0f / sqrtf((float)n_simul)) : 1.0f;
    float gain_scale = vo ? 185.0f : (mus ? 112.0f : ((amb ? 65.0f : 95.0f) * simul_atten));

    int16_t *decoded_pcm[MAX_MBX_LAYERS] = {0};
    uint32_t decoded_frames[MAX_MBX_LAYERS] = {0};
    int valid_layers = 0;
    int max_amp = 0;
    for (int k = 0; k < n_layers; k++) {
        bool seamless_in  = (layers[k].delay_frames > 0u);
        bool seamless_out = (!layers[k].loop && (k + 1 < n_layers) &&
                             layers[k + 1].delay_frames > layers[k].delay_frames);
        decoded_pcm[k] = decode_msx_sample(b, layers[k].sid, pitch * layers[k].pitch,
                                           layers[k].loop, seamless_in, seamless_out,
                                           &decoded_frames[k]);
        if (decoded_pcm[k] && decoded_frames[k] > 0) {
            valid_layers++;
            if (audio_log_enabled()) {
                for (uint32_t s = 0; s < decoded_frames[k] * 2u; s += 16u) {
                    int a = decoded_pcm[k][s] < 0 ? -decoded_pcm[k][s] : decoded_pcm[k][s];
                    if (a > max_amp) max_amp = a;
                }
            }
        }
    }
    if (valid_layers == 0) {
        if (audio_log_enabled()) fprintf(stderr, "[audio] MISS sample bank='%s' idx=%u sid=0x%08X\n", bank, sfx_idx, layers[0].sid);
        return;
    }
    if (audio_log_enabled()) {
        fprintf(stderr, "[audio] PLAY vid=0x%08X bank='%s' idx=%u layers=%d frames=%u delay1=%u peak=%d vol=%.2f pan=%.2f pitch=%.2f cat=%u vo=%d loopLast=%d\n",
                voice_id, bank, sfx_idx, valid_layers, decoded_frames[0],
                (n_layers > 1 ? layers[1].delay_frames : 0u), max_amp,
                vol, pan, pitch, category, (int)vo, (int)layers[n_layers - 1].loop);
        fprintf(stderr, "[audio]   samples (mods/<mod>/audio/%s/<id>.wav):", bank);
        for (int k = 0; k < n_layers; k++) fprintf(stderr, " 0x%08X", layers[k].sid);
        fprintf(stderr, "\n");
    }

    SDL_LockAudioDevice(g_dev);
    /* If a music bank is triggered, smoothly fade out any previously active/queued music layers */
    if (mus) {
        for (int v = 0; v < MAX_SFX_VOICES; v++) {
            if (g_voices[v].active && g_voices[v].is_music) {
                g_voices[v].stopping = true;
                g_voices[v].stop_rem = 96;
                g_voices[v].voice_id = 0u;
            }
        }
    }
    for (int k = 0; k < n_layers; k++) {
        if (!decoded_pcm[k] || decoded_frames[k] == 0) continue;
        int slot = alloc_voice_slot();
        free(g_voices[slot].pcm);
        memset(&g_voices[slot], 0, sizeof(SfxVoice));
        g_voices[slot].pcm          = decoded_pcm[k];
        g_voices[slot].frames       = decoded_frames[k];
        g_voices[slot].pos          = 0;
        g_voices[slot].delay_frames = layers[k].delay_frames;
        g_voices[slot].fade_in_pos  = 0;
        g_voices[slot].fade_in_len  = layers[k].fade_in_frames;
        g_voices[slot].voice_id     = voice_id;
        g_voices[slot].layer_vol    = layers[k].vol;
        g_voices[slot].layer_pan    = layers[k].pan;
        g_voices[slot].base_vol     = vol;
        g_voices[slot].base_pan     = pan;
        g_voices[slot].gain_scale   = gain_scale;
        g_voices[slot].loop         = layers[k].loop;
        g_voices[slot].is_vo        = vo;
        g_voices[slot].is_music     = mus;
        g_voices[slot].active       = true;
        update_voice_gains(&g_voices[slot]);
    }
    SDL_UnlockAudioDevice(g_dev);
}

void pc_audio_play_sfx(const char *bank, uint32_t sfx_idx, float vol)
{
    play_sfx_internal(0u, bank, sfx_idx, vol, 0.0f, 1.0f, 0u);
}

static void sync_bridge_active_voices(MkdBridge *bridge)
{
    uint32_t ids[MKD_MAX_ACTIVE_SFX];
    uint32_t n = 0;

    if (g_dev) SDL_LockAudioDevice(g_dev);
    for (int v = 0; v < MAX_SFX_VOICES && n < MKD_MAX_ACTIVE_SFX; v++) {
        if (g_voices[v].active && !g_voices[v].stopping && g_voices[v].voice_id != 0u) {
            uint32_t vid = g_voices[v].voice_id;
            bool seen = false;
            for (uint32_t j = 0; j < n; j++) {
                if (ids[j] == vid) { seen = true; break; }
            }
            if (!seen) ids[n++] = vid;
        }
    }
    if (g_dev) SDL_UnlockAudioDevice(g_dev);

    for (uint32_t i = 0; i < MKD_MAX_ACTIVE_SFX; i++) {
        bridge->sfx_active_ids[i] = (i < n) ? ids[i] : 0u;
    }
}

void pc_audio_process_bridge(MkdBridge *bridge)
{
    if (!bridge) return;

    float mv = bridge->sfx_master_vol;
    if (!(mv >= 0.0f)) mv = 0.0f;
    else if (mv > 1.5f) mv = 1.5f;
    g_master_vol_q8 = (int)(mv * 256.0f + 0.5f);

    while (bridge->sfx_read != bridge->sfx_write) {
        MkdSfxCmd c = bridge->sfx_ring[bridge->sfx_read & (MKD_SFX_RING_SIZE - 1u)];
        switch (c.cmd) {
        case MKD_SFX_CMD_PLAY:
            play_sfx_internal(c.voice_id, c.bank, c.sfx_idx, c.vol, c.pan, c.pitch, c.category);
            break;
        case MKD_SFX_CMD_UPDATE:
            if (g_dev && c.voice_id) {
                SDL_LockAudioDevice(g_dev);
                for (int v = 0; v < MAX_SFX_VOICES; v++) {
                    if (g_voices[v].active && !g_voices[v].stopping && g_voices[v].voice_id == c.voice_id) {
                        g_voices[v].base_vol = c.vol;
                        if (c.pan > -900.0f) g_voices[v].base_pan = c.pan;
                        update_voice_gains(&g_voices[v]);
                    }
                }
                SDL_UnlockAudioDevice(g_dev);
            }
            break;
        case MKD_SFX_CMD_STOP:
            if (audio_log_enabled()) fprintf(stderr, "[audio] STOP vid=0x%08X\n", c.voice_id);
            if (g_dev && c.voice_id) {
                SDL_LockAudioDevice(g_dev);
                for (int v = 0; v < MAX_SFX_VOICES; v++) {
                    if (g_voices[v].active && g_voices[v].voice_id == c.voice_id) {
                        g_voices[v].stopping = true;
                        g_voices[v].stop_rem = 96;
                        g_voices[v].voice_id = 0u;
                    }
                }
                SDL_UnlockAudioDevice(g_dev);
            }
            break;
        case MKD_SFX_CMD_STOP_ALL:
            if (audio_log_enabled()) fprintf(stderr, "[audio] STOP_ALL\n");
            if (g_dev) {
                SDL_LockAudioDevice(g_dev);
                for (int v = 0; v < MAX_SFX_VOICES; v++) {
                    if (g_voices[v].active) {
                        g_voices[v].stopping = true;
                        g_voices[v].stop_rem = 96;
                        g_voices[v].voice_id = 0u;
                    }
                }
                SDL_UnlockAudioDevice(g_dev);
            }
            break;
        case MKD_SFX_CMD_PAUSE:
            if (g_dev) {
                SDL_LockAudioDevice(g_dev);
                for (int v = 0; v < MAX_SFX_VOICES; v++) {
                    if (g_voices[v].active) g_voices[v].paused = true;
                }
                SDL_UnlockAudioDevice(g_dev);
            }
            break;
        case MKD_SFX_CMD_RESUME:
            if (g_dev) {
                SDL_LockAudioDevice(g_dev);
                for (int v = 0; v < MAX_SFX_VOICES; v++) {
                    if (g_voices[v].active) g_voices[v].paused = false;
                }
                SDL_UnlockAudioDevice(g_dev);
            }
            break;
        default:
            break;
        }
        /* Sync active voice IDs BEFORE advancing sfx_read so shim_is_voice_playing sees zero gap */
        sync_bridge_active_voices(bridge);
        __asm__ volatile("" ::: "memory");
        bridge->sfx_read++;
    }
    sync_bridge_active_voices(bridge);
}

bool pc_audio_init(const char *msx_path)
{
    FILE *f = fopen(msx_path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz < 0x1000) { fclose(f); return false; }
    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
    if (!buf || fread(buf, 1, (size_t)sz, f) != (size_t)sz) {
        fclose(f); free(buf); return false;
    }
    fclose(f);

    uint32_t trk_off = rd_u32(buf + 0x10);
    uint32_t trk_sz  = rd_u32(buf + 0x14);
    if (trk_off < 0x800 || (size_t)trk_off + 72 > (size_t)sz) trk_off = 0x800;
    size_t max_sz = (size_t)sz - trk_off;
    if (trk_sz == 0 || trk_sz > max_sz) trk_sz = (uint32_t)max_sz;
    trk_sz = (trk_sz / 72) * 72;

    if (!ensure_audio_device()) { free(buf); return false; }
    SDL_LockAudioDevice(g_dev);
    free(g_msx_data);
    g_msx_data  = buf;
    g_msx_start = trk_off;
    g_msx_end   = trk_off + trk_sz;
    g_msx_pos   = g_msx_start;
    g_bgm_rem_pos = 0;
    g_bgm_rem_len = 0;
    SDL_UnlockAudioDevice(g_dev);
    return true;
}

void pc_audio_shutdown(void)
{
    if (g_dev) { SDL_CloseAudioDevice(g_dev); g_dev = 0; }
    free(g_msx_data);
    g_msx_data = NULL;
    for (int v = 0; v < MAX_SFX_VOICES; v++) {
        free(g_voices[v].pcm);
        memset(&g_voices[v], 0, sizeof(SfxVoice));
    }
    for (int i = 0; i < MAX_SFX_BANKS; i++) {
        free_bank_slot(&g_banks[i]);
    }
}

/* Original sample at its own rate / channel count (for --dump-audio). */
static int16_t *decode_msx_native(SfxBank *b, const MsxSampleEntry *me, uint32_t *frames)
{
    *frames = 0;
    if ((size_t)me->data_off + me->data_sz > b->msx_sz || (me->ch != 1 && me->ch != 2)) return NULL;
    if (me->fmt_tag != 0x0069 && me->fmt_tag != 0x0001) return NULL;
    uint8_t *raw = (uint8_t *)malloc(me->data_sz);
    if (!raw) return NULL;
    if (fseek(b->msx_fp, (long)me->data_off, SEEK_SET) != 0 || fread(raw, 1, me->data_sz, b->msx_fp) != me->data_sz) {
        free(raw);
        return NULL;
    }
    int16_t *pcm = NULL;
    if (me->fmt_tag == 0x0069) {
        uint32_t blk = me->ch == 1 ? 36u : 72u, n = me->data_sz / blk;
        pcm = n ? (int16_t *)malloc((size_t)n * 64u * me->ch * sizeof(int16_t)) : NULL;
        for (uint32_t i = 0; pcm && i < n; i++) {
            if (me->ch == 1) decode_xbox_adpcm_mono_block(raw + (size_t)i * blk, pcm + (size_t)i * 64u);
            else decode_xbox_adpcm_stereo_block(raw + (size_t)i * blk, pcm + (size_t)i * 128u, 0);
        }
        if (pcm) *frames = n * 64u;
    } else {
        uint32_t n = me->data_sz / (me->ch * 2u);
        pcm = n ? (int16_t *)malloc((size_t)n * me->ch * sizeof(int16_t)) : NULL;
        if (pcm) { memcpy(pcm, raw, (size_t)n * me->ch * 2u); *frames = n; }
    }
    free(raw);
    return pcm;
}

/* ---- --dump-audio: export every original sample as <out>/<bank>/<sid>.wav ------------ */
int pc_audio_dump_all(const char *out_dir, const char *const *only, int n_only)
{
    g_am_bypass = true;
    const char *cands[5];
    int nc = 0;
    char cfg_dir[600];
    if (g_pc_cfg.mkd_data[0]) {
        snprintf(cfg_dir, sizeof(cfg_dir), "%s/sndsxbox", g_pc_cfg.mkd_data);
        cands[nc++] = cfg_dir;
    }
    cands[nc++] = "sndsxbox";
    cands[nc++] = "orig/mkd/sndsxbox";
    cands[nc++] = "mkd/sndsxbox";
    DIR *d = NULL;
    const char *src = NULL;
    for (int i = 0; i < nc && !d; i++) { d = opendir(cands[i]); src = cands[i]; }
    if (!d) { fprintf(stderr, "[dump-audio] can't find the sndsxbox folder\n"); return 1; }
    mkdir(out_dir, 0755);
    printf("[dump-audio] %s -> %s\n", src, out_dir);

    int banks = 0, files = 0;
    struct dirent *de;
    while ((de = readdir(d)) != NULL) {
        size_t l = strlen(de->d_name);
        if (l < 5 || l > 36 || strcasecmp(de->d_name + l - 4, ".msx") != 0) continue;
        char bank[40];
        memcpy(bank, de->d_name, l - 4);
        bank[l - 4] = 0;
        for (char *c = bank; *c; c++) *c = (char)tolower((unsigned char)*c);
        if (n_only > 0) {
            bool want = false;
            for (int k = 0; k < n_only; k++) if (strcasecmp(only[k], bank) == 0) want = true;
            if (!want) continue;
        }
        SfxBank *b = get_bank(bank);
        if (!b) { printf("[dump-audio] %s: no matching .mbx, skipped\n", bank); continue; }
        char bdir[700];
        snprintf(bdir, sizeof(bdir), "%s/%s", out_dir, bank);
        mkdir(bdir, 0755);
        int nb = 0;
        for (uint32_t i = 0; i < b->msx_cnt; i++) {
            if (!b->msx_tbl[i].data_sz) continue;
            uint32_t fr = 0;
            int16_t *pcm = decode_msx_native(b, &b->msx_tbl[i], &fr);
            if (!pcm) continue;
            char wp[800];
            snprintf(wp, sizeof(wp), "%s/0x%08X.wav", bdir, b->msx_tbl[i].sample_id);
            if (audio_write_wav(wp, pcm, fr, b->msx_tbl[i].ch, b->msx_tbl[i].rate)) nb++;
            free(pcm);
        }
        char ep[800];
        snprintf(ep, sizeof(ep), "%s/events.txt", bdir);
        FILE *ef = fopen(ep, "w");
        if (ef) {
            fprintf(ef, "# bank %s: sound event number -> sample ids it plays (in order)\n"
                        "# Replace a sample with mods/<your mod>/audio/%s/<id>.wav (or .ogg/.mp3/.flac)\n", bank, bank);
            for (uint32_t ev = 0; ev < b->n_ev; ev++) {
                MbxLayer layers[MAX_MBX_LAYERS];
                int n = parse_mbx_event(b, ev, layers);
                if (n <= 0) continue;
                fprintf(ef, "event %u:", ev);
                for (int k = 0; k < n; k++) fprintf(ef, " 0x%08X%s", layers[k].sid, layers[k].loop ? "(loop)" : "");
                fprintf(ef, "\n");
            }
            fclose(ef);
        }
        printf("[dump-audio] %-24s %d sample(s)\n", bank, nb);
        files += nb;
        banks++;
        free_bank_slot(b);
    }
    closedir(d);
    printf("[dump-audio] done: %d bank(s), %d file(s)\n", banks, files);
    if (banks == 0 && n_only > 0) printf("[dump-audio] no bank matched; bank names are the .msx file names in sndsxbox\n");
    g_am_bypass = false;
    return 0;
}
