/*
 * mkd_pc side of bug reports (see src/recomp/bugreport.inc.c for the recomp side).
 *
 *  - Log capture: stdout/stderr of mkd_pc and mkd_recomp go through a pipe; a thread copies them to
 *    the terminal, to bugreports/last_run.log (rotated at 64 MB) and to a 1 MB in-memory tail.
 *  - F12 / SIGUSR1 to mkd_pc / hang watchdog: asks mkd_recomp for a report (registers of every game
 *    thread, recent file opens, memory snapshot) and adds a screenshot, the log tail, pc_info.txt and
 *    a copy of save/.
 *  - mkd_recomp crash: mkd_recomp writes its part itself; mkd_pc renames the folder, adds the rest and
 *    tells the user where it is.
 *  - mkd_pc crash: backtrace + whatever mkd_recomp can still write.
 */
#include "bugreport_pc.h"
#include "recomp_gl.h"
#include <SDL.h>
#include <SDL_opengl.h>
#include <dirent.h>
#include <errno.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <execinfo.h>
#endif
#include <fcntl.h>
#ifndef O_BINARY
#define O_BINARY 0
#endif
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define BR_TAIL_SZ (1u << 20)
#define BR_LOG_MAX (64u << 20)
#define BR_HANG_MS 20000u

static char *g_tail;
static size_t g_tail_pos;   /* total bytes ever written (ring index = pos % size) */
static pthread_mutex_t g_tail_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_term_fd = -1, g_log_fd = -1;
static size_t g_log_sz;

static MkdBridge *g_br;
static mkd_proc g_child = 0;
static SDL_Window *g_win;
static int g_headless;

/* report in progress */
static int g_pending;            /* waiting for recomp ack */
static uint32_t g_pending_seq;
static uint32_t g_pending_t0;
static char g_pending_dir[260];
static char g_pending_reason[64];
static int g_shot_pending;
static size_t g_pending_tail;   /* log position when the report was requested */       /* capture next rendered frame */
static volatile sig_atomic_t g_usr1;

static uint32_t g_last_frame_seq, g_last_frame_ms;
static int g_hang_reported;
static uint32_t g_title_until;
static char g_orig_title[256];

static void *tee_thread(void *arg)
{
    int rfd = (int)(intptr_t)arg;
    char buf[8192];
    for (;;) {
        ssize_t n = read(rfd, buf, sizeof(buf));
        if (n <= 0) { if (n < 0 && errno == EINTR) continue; break; }
        if (g_term_fd >= 0) (void)!write(g_term_fd, buf, (size_t)n);
        if (g_log_fd >= 0) {
            (void)!write(g_log_fd, buf, (size_t)n);
            g_log_sz += (size_t)n;
            if (g_log_sz > BR_LOG_MAX) {
                close(g_log_fd);
                rename("bugreports/last_run.log", "bugreports/last_run.old.log");
                g_log_fd = open("bugreports/last_run.log", O_WRONLY | O_CREAT | O_TRUNC, 0644);
                g_log_sz = 0;
            }
        }
        pthread_mutex_lock(&g_tail_mu);
        for (ssize_t i = 0; i < n; i++) g_tail[(g_tail_pos + (size_t)i) % BR_TAIL_SZ] = buf[i];
        g_tail_pos += (size_t)n;
        pthread_mutex_unlock(&g_tail_mu);
    }
    return NULL;
}

void bugreport_pc_init_logging(void)
{
    mkdir("bugreports", 0755);
    g_tail = calloc(1, BR_TAIL_SZ);
    int p[2];
    if (!g_tail || pipe(p) != 0) return;
    g_term_fd = dup(1);
    g_log_fd = open("bugreports/last_run.log", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    fflush(stdout); fflush(stderr);
    dup2(p[1], 1);
    dup2(p[1], 2);
    close(p[1]);
#ifdef _WIN32
    /* the child (mkd_recomp.exe) inherits the standard HANDLES, not CRT descriptors; the read end stays here */
    SetStdHandle(STD_OUTPUT_HANDLE, (HANDLE)_get_osfhandle(1));
    SetStdHandle(STD_ERROR_HANDLE, (HANDLE)_get_osfhandle(2));
    SetHandleInformation((HANDLE)_get_osfhandle(p[0]), HANDLE_FLAG_INHERIT, 0);
#endif
    setvbuf(stdout, NULL, _IOLBF, 0);
    pthread_t th;
    pthread_create(&th, NULL, tee_thread, (void *)(intptr_t)p[0]);
    pthread_detach(th);
}

static int tail_has_since(size_t since, const char *needle)
{
    if (!g_tail) return 1;
    size_t nl = strlen(needle);
    int found = 0;
    pthread_mutex_lock(&g_tail_mu);
    size_t pos = g_tail_pos;
    if (pos - since > BR_TAIL_SZ) since = pos - BR_TAIL_SZ;
    for (size_t i = since; i + nl <= pos && !found; i++) {
        size_t k = 0;
        while (k < nl && g_tail[(i + k) % BR_TAIL_SZ] == needle[k]) k++;
        found = (k == nl);
    }
    pthread_mutex_unlock(&g_tail_mu);
    return found;
}

static void write_tail(const char *dir)
{
    char path[400];
    snprintf(path, sizeof(path), "%s/log.txt", dir);
    usleep(100000); /* let the tee thread drain what was just printed */
    FILE *f = fopen(path, "wb");
    if (!f) return;
    pthread_mutex_lock(&g_tail_mu);
    size_t pos = g_tail_pos, n = pos < BR_TAIL_SZ ? pos : BR_TAIL_SZ;
    for (size_t i = pos - n; i < pos; i++) fputc(g_tail[i % BR_TAIL_SZ], f);
    pthread_mutex_unlock(&g_tail_mu);
    fclose(f);
}

static void copy_file(const char *src, const char *dst)
{
    int in = open(src, O_RDONLY | O_BINARY);
    if (in < 0) return;
    int out = open(dst, O_WRONLY | O_CREAT | O_TRUNC | O_BINARY, 0644);
    if (out >= 0) {
        char buf[65536];
        ssize_t n;
        while ((n = read(in, buf, sizeof(buf))) > 0) (void)!write(out, buf, (size_t)n);
        close(out);
    }
    close(in);
}

static void copy_tree(const char *src, const char *dst, int depth)
{
    if (depth > 8) return;
    DIR *d = opendir(src);
    if (!d) return;
    mkdir(dst, 0755);
    struct dirent *e;
    while ((e = readdir(d))) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        char s[1024], t[1024];
        snprintf(s, sizeof(s), "%s/%s", src, e->d_name);
        snprintf(t, sizeof(t), "%s/%s", dst, e->d_name);
        struct stat st;
        if (stat(s, &st) != 0) continue;
        if (S_ISDIR(st.st_mode)) copy_tree(s, t, depth + 1);
        else if (S_ISREG(st.st_mode) && st.st_size < (64 << 20)) copy_file(s, t);
    }
    closedir(d);
}

/* Read the current GL back buffer and save it as BMP. */
static void save_screenshot(const char *dir)
{
    int w = 0, h = 0;
    SDL_GL_GetDrawableSize(g_win, &w, &h);
    if (w <= 0 || h <= 0) return;
    uint8_t *px = malloc((size_t)w * h * 3), *row = malloc((size_t)w * 3);
    if (!px || !row) { free(px); free(row); return; }
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadBuffer(GL_BACK);
    glReadPixels(0, 0, w, h, GL_RGB, GL_UNSIGNED_BYTE, px);
    for (int y = 0; y < h / 2; y++) { /* GL is bottom-up */
        memcpy(row, px + (size_t)y * w * 3, (size_t)w * 3);
        memcpy(px + (size_t)y * w * 3, px + (size_t)(h - 1 - y) * w * 3, (size_t)w * 3);
        memcpy(px + (size_t)(h - 1 - y) * w * 3, row, (size_t)w * 3);
    }
    SDL_Surface *s = SDL_CreateRGBSurfaceWithFormatFrom(px, w, h, 24, w * 3, SDL_PIXELFORMAT_RGB24);
    if (s) {
        char path[400];
        snprintf(path, sizeof(path), "%s/screenshot.bmp", dir);
        SDL_SaveBMP(s, path);
        SDL_FreeSurface(s);
    }
    free(px); free(row);
}

static void write_pc_info(const char *dir, const char *reason, const char *extra)
{
    char path[400];
    snprintf(path, sizeof(path), "%s/pc_info.txt", dir);
    FILE *f = fopen(path, "w");
    if (!f) return;
    time_t t = time(NULL);
    fprintf(f, "reason: %s\n%s%stime: %s", reason, extra ? extra : "", extra ? "\n" : "", ctime(&t));
    fprintf(f, "mkd_pc build: %s %s\n", __DATE__, __TIME__);
    const char *v = (const char *)glGetString(GL_VERSION), *r = (const char *)glGetString(GL_RENDERER);
    fprintf(f, "GL: %s / %s\n", v ? v : "?", r ? r : "?");
    int w = 0, hh = 0;
    if (g_win) SDL_GetWindowSize(g_win, &w, &hh);
    fprintf(f, "window: %dx%d\n", w, hh);
    if (g_br) {
        fprintf(f, "bridge: frame_seq=%u ack_seq=%u pad_connected=0x%x sfd_req=%u sfd_ack=%u\n",
                g_br->frame_seq, g_br->ack_seq, g_br->pad_connected, g_br->sfd_req_seq, g_br->sfd_ack_seq);
        fprintf(f, "last movie: %.200s\n", g_br->sfd_path);
    }
    fprintf(f, "controllers: %d\n", SDL_NumJoysticks());
    for (int i = 0; i < SDL_NumJoysticks(); i++) fprintf(f, "  %d: %s\n", i, SDL_JoystickNameForIndex(i));
    fclose(f);
}

static void make_dir_name(char *out, size_t n, const char *kind)
{
    time_t t = time(NULL);
    struct tm tm;
    localtime_r(&t, &tm);
    char ts[64];
    strftime(ts, sizeof(ts), "%Y-%m-%d_%H-%M-%S", &tm);
    snprintf(out, n, "bugreports/%s_%s", ts, kind);
    struct stat st;
    for (int k = 2; stat(out, &st) == 0 && k < 100; k++) snprintf(out, n, "bugreports/%s_%s_%d", ts, kind, k);
}

static void set_title(const char *msg)
{
    if (!g_win) return;
    char t[400];
    snprintf(t, sizeof(t), "%s - %s", g_orig_title, msg);
    SDL_SetWindowTitle(g_win, t);
    g_title_until = SDL_GetTicks() + 8000u;
}

static void finish_report(const char *dir, const char *reason, const char *extra)
{
    write_pc_info(dir, reason, extra);
    char sd[400];
    snprintf(sd, sizeof(sd), "%s/save", dir);
    copy_tree("save", sd, 0);
    write_tail(dir);
    fprintf(stderr, "[bugreport] report complete: %s\n", dir);
}

void bugreport_pc_attach(MkdBridge *br, mkd_proc child, SDL_Window *win, int headless)
{
    g_br = br; g_child = child; g_win = win; g_headless = headless;
    if (win) snprintf(g_orig_title, sizeof(g_orig_title), "%s", SDL_GetWindowTitle(win));
    g_last_frame_ms = SDL_GetTicks();
}

int bugreport_pc_request(const char *kind)
{
    if (!g_br || !g_child || g_pending) return 0;
    make_dir_name(g_pending_dir, sizeof(g_pending_dir), kind);
    mkdir(g_pending_dir, 0755);
    snprintf(g_pending_reason, sizeof(g_pending_reason), "%s", kind);
    memcpy(g_br->bug_dir, g_pending_dir, sizeof(g_br->bug_dir));
    snprintf(g_br->bug_reason, sizeof(g_br->bug_reason), "%s", kind);
    __sync_synchronize();
    g_pending_seq = g_br->bug_req_seq + 1u;
    g_br->bug_req_seq = g_pending_seq;
    proc_signal(g_child, PROC_BUGREPORT);
    g_pending = 1;
    g_pending_t0 = SDL_GetTicks();
    pthread_mutex_lock(&g_tail_mu); g_pending_tail = g_tail_pos; pthread_mutex_unlock(&g_tail_mu);
    g_shot_pending = 1;
    fprintf(stderr, "[bugreport] %s report requested -> %s\n", kind, g_pending_dir);
    set_title("writing bug report...");
    return 1;
}

static void on_usr1(int sig) { (void)sig; g_usr1 = 1; }
static volatile sig_atomic_t g_quit;
static void on_quit(int sig) { (void)sig; g_quit = 1; }

static void pc_crash_handler(int sig)
{
    static volatile sig_atomic_t in;
    if (in++) _exit(128 + sig);
    char dir[300];
    snprintf(dir, sizeof(dir), "bugreports/pc_crash_%ld", (long)time(NULL));
    mkdir(dir, 0755);
    char p[400];
    snprintf(p, sizeof(p), "%s/pc_backtrace.txt", dir);
    int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        char line[160];
        int k = snprintf(line, sizeof line, "mkd_pc crashed with signal %d (%s)\n", sig, strsignal(sig));
        (void)!write(fd, line, k);
#ifdef _WIN32
        void *bt[64];
        int n = CaptureStackBackTrace(0, 64, bt, NULL);
        for (int i = 0; i < n; i++) {
            HMODULE m = NULL; char mn[MAX_PATH] = "?";
            GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)bt[i], &m);
            if (m) GetModuleFileNameA(m, mn, sizeof mn);
            k = snprintf(line, sizeof line, "%p %s+0x%llx\n", bt[i], mn, (unsigned long long)((char *)bt[i] - (char *)m));
            (void)!write(fd, line, k);
        }
#else
        void *bt[64];
        int n = backtrace(bt, 64);
        backtrace_symbols_fd(bt, n, fd);
#endif
        close(fd);
    }
    if (g_br && g_child) { /* ask recomp for its half before we go */
        memcpy(g_br->bug_dir, dir, strlen(dir) + 1);
        snprintf(g_br->bug_reason, sizeof(g_br->bug_reason), "mkd_pc crash");
        uint32_t seq = g_br->bug_req_seq + 1u;
        g_br->bug_req_seq = seq;
        proc_signal(g_child, PROC_BUGREPORT);
        for (int i = 0; i < 300 && g_br->bug_ack_seq != seq; i++) usleep(10000);
        proc_signal(g_child, PROC_TERM);
    }
    write_tail(dir);
    _exit(128 + sig);
}

void bugreport_pc_install_handlers(void)
{
#ifndef _WIN32
    signal(SIGUSR1, on_usr1);
    signal(SIGBUS, pc_crash_handler);
    signal(SIGPIPE, SIG_IGN);
    signal(SIGHUP, on_quit);
#else
    (void)on_usr1;
#endif
    signal(SIGSEGV, pc_crash_handler);
    signal(SIGILL, pc_crash_handler);
    signal(SIGFPE, pc_crash_handler);
    signal(SIGABRT, pc_crash_handler);
    signal(SIGTERM, on_quit);
    signal(SIGINT, on_quit);
}

int bugreport_pc_tick(int in_movie)
{
    uint32_t now = SDL_GetTicks();
    if (g_quit) return 0;
    if (g_usr1) { g_usr1 = 0; bugreport_pc_request("manual"); }
    if (g_title_until && (int32_t)(now - g_title_until) > 0) {
        g_title_until = 0;
        SDL_SetWindowTitle(g_win, g_orig_title);
    }
    if (!g_br) return 1;

    /* a movie plays inside one pass of the main loop: time this function was not called is not a freeze */
    static uint32_t last_tick;
    if (last_tick && now - last_tick > 1000u) g_last_frame_ms = now;
    last_tick = now;

    /* hang watchdog: no new frame for 20 s outside movies -> one automatic report */
    if (g_br->frame_seq != g_last_frame_seq || in_movie) {
        g_last_frame_seq = g_br->frame_seq;
        g_last_frame_ms = now;
        g_hang_reported = 0;
    } else if (!g_hang_reported && !g_pending && now - g_last_frame_ms > BR_HANG_MS && !getenv("MKD_NO_HANG_REPORT")) {
        g_hang_reported = 1;
        fprintf(stderr, "[bugreport] no frame for %u s - game looks frozen, writing a report\n", BR_HANG_MS / 1000u);
        bugreport_pc_request("hang");
    }

    if (g_pending) {
        int acked = g_br->bug_ack_seq == g_pending_seq;
        static uint32_t ack_ms;
        if (acked && !ack_ms) ack_ms = now | 1u;
        /* after the ack, wait until mkd_recomp has logged the draw calls of the next frame (or 3 s) */
        int dumped = acked && (tail_has_since(g_pending_tail, "draw dump of frame") || (int32_t)(now - ack_ms) > 3000);
        if (dumped || now - g_pending_t0 > 15000u) {
            ack_ms = 0;
            if (g_shot_pending) { /* frozen game: no new frame came, redraw the last one */
                int w, h;
                SDL_GetWindowSize(g_win, &w, &h);
                recomp_render_frame(g_br, w, h);
                save_screenshot(g_pending_dir);
                g_shot_pending = 0;
            }
            finish_report(g_pending_dir, g_pending_reason, acked ? NULL : "WARNING: mkd_recomp did not answer within 15 s (report.txt/memory.bin may be missing)");
            char msg[340];
            snprintf(msg, sizeof(msg), "bug report saved to %s", g_pending_dir);
            set_title(msg);
            g_pending = 0;
        }
    }

    /* recomp exited? */
    if (g_child) {
        int code = 0, sig = 0;
        if (proc_poll(g_child, 0, &code, &sig)) {
            g_child = 0;
            if (proc_clean_exit(code, sig)) { fprintf(stderr, "[pc] mkd_recomp exited (code %d), no crash report\n", code); return 0; }
            char extra[160];
            if (sig) snprintf(extra, sizeof(extra), "mkd_recomp killed by signal %d (%s, code 0x%x)", sig, proc_sig_name(sig), code);
            else snprintf(extra, sizeof(extra), "mkd_recomp exit status %d", code);
            char dir[300];
            make_dir_name(dir, sizeof(dir), "crash");
            if (g_br->crash_seq && g_br->crash_dir[0] && rename(g_br->crash_dir, dir) == 0) {
                /* recomp wrote report.txt + memory.bin */
            } else {
                mkdir(dir, 0755);
            }
            fprintf(stderr, "[bugreport] game process died (%s), writing crash report\n", extra);
            int w, h;
            SDL_GetWindowSize(g_win, &w, &h);
            recomp_render_frame(g_br, w, h); /* last frame the game produced */
            save_screenshot(dir);
            finish_report(dir, "crash", extra);
            if (!g_headless) {
                char cwd[512], msg[1200];
                if (!getcwd(cwd, sizeof(cwd))) strcpy(cwd, ".");
                snprintf(msg, sizeof(msg),
                         "Mortal Kombat: Deception crashed.\n\nA bug report was saved to:\n%s/%s\n\n"
                         "It contains a screenshot, the log, a memory snapshot and a copy of your saves.\n"
                         "Send that folder (zipped) to whoever is fixing the port.", cwd, dir);
                SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "MK: Deception crashed", msg, g_win);
            }
            return 0;
        }
    }
    return 1;
}

void bugreport_pc_frame_rendered(void)
{
    if (g_shot_pending && g_pending) {
        save_screenshot(g_pending_dir);
        g_shot_pending = 0;
    }
}
