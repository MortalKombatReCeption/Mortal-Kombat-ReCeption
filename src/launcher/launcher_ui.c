/* Mortal Kombat: ReCeption launcher: game files, settings, mod list, Play.
 * Linux: GTK3. Windows: Win32 front end still to do (launcher_core.c is shared). */
#include "launcher_core.h"
#include "../recomp/display_modes.h"
#include "xiso_c.h"
#include "../pc/mods.h"
#include "launcher_pads.h"
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>

#include <gtk/gtk.h>
#ifdef _WIN32
#include <windows.h>
#include <io.h>
#include <sys/stat.h>
#include <time.h>
#define realpath(p, r) _fullpath((r), (p), PATH_MAX)
#ifndef WIFEXITED
#define WIFEXITED(s) 1
#define WEXITSTATUS(s) (s)
#endif
#else
#include <sys/types.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>
#include <sys/stat.h>
#include <execinfo.h>
#include <sys/wait.h>
#endif

enum { COL_ON, COL_NAME, COL_VER, COL_AUTHOR, COL_CODE, COL_IDX, N_COLS };

typedef struct {
    GtkWidget *win;
    GtkWidget *nb;
    /* Play */
    GtkWidget *files_label;
    GtkWidget *iso_entry;
    GtkWidget *extract_btn;
    GtkWidget *progress;
    GtkWidget *ex_log, *fx_view;     /* text views: files extracted (Play tab), import output (Import tab) */
    GtkWidget *status;
    GtkWidget *play_btn;
    GtkWidget *mods_summary, *view_code;
    /* Settings */
    GtkWidget *cmb_res;
    GtkWidget *chk_wide, *chk_full, *chk_intro, *chk_dumptex, *chk_logaudio, *chk_mods, *chk_npcs, *chk_arenas, *chk_fatlist;
    /* Mods */
    GtkListStore *store;
    GtkWidget *tree;
    GtkWidget *desc;
    GtkWidget *mod_count;
    LauncherSettings set;
    bool loading;
    bool game_running;
    /* Extra fighters */
    GtkWidget *fx_mkda, *fx_gc, *fx_mka, *fx_mkax, *fx_arenas, *fx_btn, *fx_progress, *fx_status, *fx_have;
    bool fx_running;
    FILE *fx_log;
    char fx_last[512];
    GString *fx_line, *fx_eline;   /* partial line of the importer's stdout / stderr (Windows reads both) */
} Ui;

static Ui U;

/* ---------- helpers ---------- */

static void open_uri_path(const char *path)
{
    gchar *uri = g_filename_to_uri(path, NULL, NULL);
    if (!uri) return;
    /* AppImage build (MKD_APPIMAGE_VARS set by AppRun): open the folder with the desktop's own
     * xdg-open and an environment without our bundled GTK/pixbuf/GSettings paths, so the file
     * manager never loads the AppImage's libraries or modules. */
    const char *vars = getenv("MKD_APPIMAGE_VARS");
    if (vars) {
        gchar **env = g_get_environ();
        gchar **names = g_strsplit(vars, " ", -1);
        for (int i = 0; names[i]; i++)
            if (names[i][0]) env = g_environ_unsetenv(env, names[i]);
        g_strfreev(names);
        gchar *argv[] = { "xdg-open", uri, NULL };
        if (!g_spawn_async(NULL, argv, env, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL))
            gtk_show_uri_on_window(GTK_WINDOW(U.win), uri, GDK_CURRENT_TIME, NULL);
        g_strfreev(env);
    } else {
        gtk_show_uri_on_window(GTK_WINDOW(U.win), uri, GDK_CURRENT_TIME, NULL);
    }
    g_free(uri);
}

static void open_folder(const char *path)
{
    g_mkdir_with_parents(path, 0755);
    open_uri_path(path);
}

static void set_status(const char *msg)
{
    gtk_label_set_text(GTK_LABEL(U.status), msg);
}

/* Where the game files live, in words: "orig" next to the AppImage (or the launcher) rather than this
   machine's absolute path. Only an unusual fallback folder is spelled out. */
static const char *disc_where(void)
{
    static char w[1100];
    const char *ai = getenv("APPIMAGE");
    char a[PATH_MAX], g[PATH_MAX];
    if (ai && *ai) {
        char *dir = g_path_get_dirname(ai);
        bool same = realpath(dir, a) && realpath(lc_game_dir(), g) && !strcmp(a, g);
        g_free(dir);
        if (same) return "the \"orig\" folder next to the AppImage";
        snprintf(w, sizeof(w), "%s (the AppImage's folder is not writable)", lc_disc_dir());
        return w;
    }
    return "the \"orig\" folder next to the launcher";
}

static void refresh_play_tab(void)
{
    bool have = lc_have_game_files();
    char msg[1400];
    if (have)
        snprintf(msg, sizeof(msg), "Game files found in %s.", disc_where());
    else
        snprintf(msg, sizeof(msg), "Game files not found. Pick your Mortal Kombat: Deception Xbox ISO below and press "
                                   "Extract. They go to %s.", disc_where());
    gtk_label_set_text(GTK_LABEL(U.files_label), msg);
    gtk_widget_set_sensitive(U.play_btn, have && !U.game_running && !U.fx_running);
    gtk_button_set_label(GTK_BUTTON(U.play_btn), have ? "PLAY" : "PLAY  (extract the game files from your Xbox ISO first)");
    gtk_button_set_label(GTK_BUTTON(U.extract_btn), have ? "Extract again" : "Extract");

    int on = mods_enabled_count(), all = mods_count();
    if (!U.set.use_mods) snprintf(msg, sizeof(msg), "Vanilla game: mods are switched off (see the Mods tab).");
    else if (all == 0) snprintf(msg, sizeof(msg), "No mods installed.");
    else snprintf(msg, sizeof(msg), "%d of %d mod%s turned on (see the Mods tab).", on, all, all == 1 ? "" : "s");
    gtk_label_set_text(GTK_LABEL(U.mods_summary), msg);
}

static void on_browse_iso(GtkWidget *btn, gpointer data);
static void fx_browse(GtkWidget *btn, gpointer entry);
static gboolean test_quit_cb(gpointer d) { (void)d; fprintf(stderr, "[test] browse dialog ok\n"); exit(0); }
static gboolean test_browse_cb(gpointer d)
{
    int w = GPOINTER_TO_INT(d);
    fprintf(stderr, "[test] opening browse dialog %d\n", w);
    if (w == 1) on_browse_iso(NULL, NULL);
    else fx_browse(NULL, w == 2 ? U.fx_mkda : U.fx_gc);
    return FALSE;
}

/* ---------- Play tab ---------- */

/* One file picker for every Browse button. GtkFileChooserNative: with GTK_USE_PORTAL=1 (set by the
   AppImage) the desktop's own file dialog is shown through xdg-desktop-portal, so the bundled GTK
   file chooser code is only the fallback when no portal is running. */
static void pick_file(const char *title, const char *filter_name, const char *const *pats, GtkWidget *entry)
{
    GtkFileChooserNative *dlg = gtk_file_chooser_native_new(title, GTK_WINDOW(U.win), GTK_FILE_CHOOSER_ACTION_OPEN,
                                                            "_Open", "_Cancel");
    GtkFileFilter *flt = gtk_file_filter_new();
    gtk_file_filter_set_name(flt, filter_name);
    for (; *pats; pats++) gtk_file_filter_add_pattern(flt, *pats);
    gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), flt);
    GtkFileFilter *all = gtk_file_filter_new();
    gtk_file_filter_set_name(all, "All files");
    gtk_file_filter_add_pattern(all, "*");
    gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), all);
    fprintf(stderr, "[launcher] file dialog: %s\n", title);
    if (gtk_native_dialog_run(GTK_NATIVE_DIALOG(dlg)) == GTK_RESPONSE_ACCEPT) {
        char *fn = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(dlg));
        if (fn) gtk_entry_set_text(GTK_ENTRY(entry), fn);
        g_free(fn);
    }
    g_object_unref(dlg);
}

static void on_browse_iso(GtkWidget *btn, gpointer data)
{
    (void)btn; (void)data;
    static const char *const pats[] = { "*.iso", "*.ISO", NULL };
    pick_file("Select the Mortal Kombat: Deception Xbox ISO", "Xbox ISO (*.iso)", pats, U.iso_entry);
}

/* ---------- log boxes ---------- */

/* a read-only, scrolling text box (monospace); returns the scrolled window, *view = the text view */
static GtkWidget *log_box(GtkWidget **view, int min_h)
{
    GtkWidget *sc = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(sc), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_shadow_type(GTK_SCROLLED_WINDOW(sc), GTK_SHADOW_IN);
    gtk_widget_set_size_request(sc, -1, min_h);
    GtkWidget *tv = gtk_text_view_new();
    gtk_text_view_set_editable(GTK_TEXT_VIEW(tv), FALSE);
    gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(tv), FALSE);
    gtk_text_view_set_monospace(GTK_TEXT_VIEW(tv), TRUE);
    gtk_text_view_set_left_margin(GTK_TEXT_VIEW(tv), 4);
    GtkTextBuffer *b = gtk_text_view_get_buffer(GTK_TEXT_VIEW(tv));
    GtkTextIter end;
    gtk_text_buffer_get_end_iter(b, &end);
    gtk_text_buffer_create_mark(b, "end", &end, FALSE);
    gtk_container_add(GTK_CONTAINER(sc), tv);
    *view = tv;
    return sc;
}

static void log_clear(GtkWidget *tv)
{
    gtk_text_buffer_set_text(gtk_text_view_get_buffer(GTK_TEXT_VIEW(tv)), "", -1);
}

/* add a line and keep the last one in view; keeps at most 4000 lines */
static void log_add(GtkWidget *tv, const char *line)
{
    if (!tv) return;
    GtkTextBuffer *b = gtk_text_view_get_buffer(GTK_TEXT_VIEW(tv));
    GtkTextIter end;
    gtk_text_buffer_get_end_iter(b, &end);
    if (gtk_text_buffer_get_char_count(b) > 0) gtk_text_buffer_insert(b, &end, "\n", 1);
    if (g_utf8_validate(line, -1, NULL)) gtk_text_buffer_insert(b, &end, line, -1);
    else {
        char *u = g_utf8_make_valid(line, -1);
        gtk_text_buffer_insert(b, &end, u, -1);
        g_free(u);
    }
    int n = gtk_text_buffer_get_line_count(b);
    if (n > 4000) {
        GtkTextIter a, z;
        gtk_text_buffer_get_start_iter(b, &a);
        gtk_text_buffer_get_iter_at_line(b, &z, n - 4000);
        gtk_text_buffer_delete(b, &a, &z);
    }
    GtkTextMark *m = gtk_text_buffer_get_mark(b, "end");
    gtk_text_buffer_get_end_iter(b, &end);
    gtk_text_buffer_move_mark(b, m, &end);
    gtk_text_view_scroll_mark_onscreen(GTK_TEXT_VIEW(tv), m);
}

static void extract_progress(int done, int total, const char *rel, void *user)
{
    (void)user;
    if (total > 0) gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(U.progress), (double)done / total);
    char msg[700];
    snprintf(msg, sizeof(msg), "Extracting %d/%d: %s", done, total, rel);
    set_status(msg);
    snprintf(msg, sizeof(msg), "[%d/%d]  %s", done, total, rel);
    log_add(U.ex_log, msg);
    while (gtk_events_pending()) gtk_main_iteration();
}

static void on_extract(GtkWidget *btn, gpointer data)
{
    (void)btn; (void)data;
    const char *iso = gtk_entry_get_text(GTK_ENTRY(U.iso_entry));
    if (!iso[0]) { set_status("Pick the ISO file first."); return; }
    if (lc_have_game_files()) {
        GtkWidget *q = gtk_message_dialog_new(GTK_WINDOW(U.win), GTK_DIALOG_MODAL, GTK_MESSAGE_QUESTION,
                                              GTK_BUTTONS_YES_NO,
                                              "Game files are already there. Extract the ISO over them?\n\n"
                                              "Your saves and mods are not touched.");
        int r = gtk_dialog_run(GTK_DIALOG(q));
        gtk_widget_destroy(q);
        if (r != GTK_RESPONSE_YES) return;
    }
    gtk_widget_set_sensitive(U.extract_btn, FALSE);
    gtk_widget_set_sensitive(U.play_btn, FALSE);
    g_mkdir_with_parents(lc_disc_dir(), 0755);
    log_clear(U.ex_log);
    {
        char m[1300];
        snprintf(m, sizeof(m), "Extracting %s", iso);
        log_add(U.ex_log, m);
        snprintf(m, sizeof(m), "  into %s", lc_disc_dir());
        log_add(U.ex_log, m);
    }
    int n = xiso_extract_all(iso, lc_disc_dir(), extract_progress, NULL);
    gtk_widget_set_sensitive(U.extract_btn, TRUE);
    if (n < 0) {
        set_status("Extraction failed. Is this an Xbox ISO of Mortal Kombat: Deception?");
        log_add(U.ex_log, "Extraction failed. Is this an Xbox ISO of Mortal Kombat: Deception?");
    } else {
        char msg[200];
        snprintf(msg, sizeof(msg), "Extracted %d files.%s", n,
                 lc_have_game_files() ? " Ready to play." : " But default.xbe is missing: wrong ISO?");
        set_status(msg);
        log_add(U.ex_log, msg);
        gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(U.progress), 1.0);
    }
    refresh_play_tab();
}

static void on_game_exit(GPid pid, gint st, gpointer data)
{
    (void)data;
    g_spawn_close_pid(pid);
    U.game_running = false;
    gtk_widget_show(U.win);
    gtk_window_present(GTK_WINDOW(U.win));
    if (WIFEXITED(st) && WEXITSTATUS(st) == 0) set_status("Game closed.");
    else set_status("The game stopped unexpectedly. A crash report may be in the bug reports folder.");
    refresh_play_tab();
}

static void on_play(GtkWidget *btn, gpointer data)
{
    (void)btn; (void)data;
    lc_save_settings(&U.set);
    mods_save_order();
    intptr_t pid = lc_launch_game();
    if (pid <= 0) { set_status("Could not start the game (run.sh / mkd_pc missing?)."); return; }
    U.game_running = true;
    set_status("Game running...");
    g_child_watch_add((GPid)pid, on_game_exit, NULL);   /* Linux: pid, Windows: process HANDLE */
    gtk_widget_hide(U.win);
}

static void on_open_bugreports(GtkWidget *b, gpointer d)
{
    (void)b; (void)d;
    char p[1200];
    snprintf(p, sizeof(p), "%s/bugreports", lc_game_dir());
    open_folder(p);
}

static GtkWidget *build_play_tab(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_container_set_border_width(GTK_CONTAINER(box), 14);

    GtkWidget *title = gtk_label_new(NULL);
    gtk_label_set_markup(GTK_LABEL(title), "<span size='x-large' weight='bold'>Mortal Kombat: ReCeption</span>");
    gtk_widget_set_halign(title, GTK_ALIGN_START);
    gtk_box_pack_start(GTK_BOX(box), title, FALSE, FALSE, 0);

    U.files_label = gtk_label_new("");
    gtk_label_set_line_wrap(GTK_LABEL(U.files_label), TRUE);
    gtk_label_set_xalign(GTK_LABEL(U.files_label), 0);
    gtk_box_pack_start(GTK_BOX(box), U.files_label, FALSE, FALSE, 0);

    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_box_pack_start(GTK_BOX(row), gtk_label_new("Xbox ISO:"), FALSE, FALSE, 0);
    U.iso_entry = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(U.iso_entry), "Only needed once, to extract the game files");
    gtk_box_pack_start(GTK_BOX(row), U.iso_entry, TRUE, TRUE, 0);
    GtkWidget *browse = gtk_button_new_with_label("Browse...");
    g_signal_connect(browse, "clicked", G_CALLBACK(on_browse_iso), NULL);
    gtk_box_pack_start(GTK_BOX(row), browse, FALSE, FALSE, 0);
    U.extract_btn = gtk_button_new_with_label("Extract");
    g_signal_connect(U.extract_btn, "clicked", G_CALLBACK(on_extract), NULL);
    gtk_box_pack_start(GTK_BOX(row), U.extract_btn, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), row, FALSE, FALSE, 0);

    U.progress = gtk_progress_bar_new();
    gtk_box_pack_start(GTK_BOX(box), U.progress, FALSE, FALSE, 0);

    U.mods_summary = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(U.mods_summary), 0);
    gtk_box_pack_start(GTK_BOX(box), U.mods_summary, FALSE, FALSE, 0);

    GtkWidget *exl = gtk_label_new("Extracted files:");
    gtk_label_set_xalign(GTK_LABEL(exl), 0);
    gtk_box_pack_start(GTK_BOX(box), exl, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), log_box(&U.ex_log, 120), TRUE, TRUE, 0);

    U.play_btn = gtk_button_new_with_label("PLAY");
    gtk_widget_set_size_request(U.play_btn, -1, 56);
    gtk_style_context_add_class(gtk_widget_get_style_context(U.play_btn), "suggested-action");
    g_signal_connect(U.play_btn, "clicked", G_CALLBACK(on_play), NULL);
    gtk_box_pack_start(GTK_BOX(box), U.play_btn, FALSE, FALSE, 0);

    GtkWidget *bottom = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    U.status = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(U.status), 0);
    gtk_label_set_ellipsize(GTK_LABEL(U.status), PANGO_ELLIPSIZE_MIDDLE);
    gtk_box_pack_start(GTK_BOX(bottom), U.status, TRUE, TRUE, 0);
    GtkWidget *bug = gtk_button_new_with_label("Bug reports folder");
    g_signal_connect(bug, "clicked", G_CALLBACK(on_open_bugreports), NULL);
    gtk_box_pack_start(GTK_BOX(bottom), bug, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), bottom, FALSE, FALSE, 0);
    return box;
}

/* ---------- Import tab ---------- */

static void section(GtkWidget *box, const char *t);
static void ct_fill(int p);
static void bt_fill(void);
static void fill_mod_list(int select);

typedef struct { const char *mod, *label; } FxMod;
static const FxMod k_fx_mkda[] = { {"da_reptile", "Reptile"}, {"da_cyrax", "Cyrax"}, {"da_kano", "Kano"},
    {"da_khan", "Hsu Hao"}, {"da_mavado", "Mavado"}, {"da_mokap", "Mokap"}, {"da_moloch", "Moloch"},
    {"da_torch", "Blaze"}, {"da_scorpion", "Scorpion"}, {"da_subzero", "Sub-Zero"}, {"da_blind", "Kenshi"},
    {"da_drunkenfighter", "Bo' Rai Cho"} };
static const FxMod k_fx_gc[] = { {"gc_goro", "Goro"}, {"gc_shaokahn", "Shao Kahn"} };
static const FxMod k_fx_mka[] = { {"mka_khameleon", "Khameleon"}, {"mka_blaze", "Blaze (boss)"},
    {"mka_chameleon", "Chameleon"},
    {"mka_reptile", "Reptile"}, {"mka_rain", "Rain"}, {"mka_noob", "Noob"}, {"mka_smoke", "Smoke"},
    {"mka_sektor", "Sektor"}, {"mka_stryker", "Stryker"}, {"mka_jarek", "Jarek"}, {"mka_reiko", "Reiko"},
    {"mka_fujin", "Fujin"}, {"mka_kai", "Kai"}, {"mka_taven", "Taven"}, {"mka_daegon", "Daegon"},
    {"mka_shinnok", "Shinnok"}, {"mka_sareena", "Sareena"}, {"mka_meat", "Meat"}, {"mka_sheeva", "Sheeva"},
    {"mka_kintaro", "Kintaro"}, {"mka_motaro", "Motaro"}, {"mka_moloch", "Moloch"}, {"mka_dragonking", "Onaga"},
    {"mka_mokap", "Mokap"}, {"mka_cyrax", "Cyrax"} };

static bool fx_installed(const char *mod)
{
    char p[1300];
    static const char *groups[] = { "", MODS_GROUP_DA "/", MODS_GROUP_MKA "/" };
    for (size_t i = 0; i < G_N_ELEMENTS(groups); i++) {
        snprintf(p, sizeof(p), "%s/mods/%s%s/roster.ini", lc_game_dir(), groups[i], mod);
        if (g_file_test(p, G_FILE_TEST_EXISTS)) return true;
    }
    return false;
}

static void fx_refresh(void)
{
    GString *m = g_string_new("");
    const FxMod *lists[3] = { k_fx_mkda, k_fx_gc, k_fx_mka };
    const int counts[3] = { (int)G_N_ELEMENTS(k_fx_mkda), (int)G_N_ELEMENTS(k_fx_gc), (int)G_N_ELEMENTS(k_fx_mka) };
    const char *titles[3] = { "From MK: Deadly Alliance", "From MK: Deception (GameCube)", "From MK: Armageddon" };
    int any = 0;
    for (int l = 0; l < 3; l++) {
        g_string_append_printf(m, "<b>%s:</b> ", titles[l]);
        int n = 0;
        for (int i = 0; i < counts[l]; i++)
            if (fx_installed(lists[l][i].mod)) {
                g_string_append_printf(m, "%s%s", n ? ", " : "", lists[l][i].label);
                n++;
            }
        if (!n) g_string_append(m, "<i>not imported</i>");
        g_string_append(m, "\n");
        any += n;
    }
    if (any) g_string_append(m, "Character select: L3 / R3 (keyboard: ` / Tab) for the previous / next page.");
    gtk_label_set_markup(GTK_LABEL(U.fx_have), m->str);
    g_string_free(m, TRUE);
    bool have = lc_have_game_files();
    gtk_widget_set_sensitive(U.fx_btn, have && !U.fx_running && !U.game_running);
    if (!have && !U.fx_running)
        gtk_label_set_text(GTK_LABEL(U.fx_status), "Extract the MK: Deception Xbox game files first (Play tab).");
}

static void fx_browse(GtkWidget *btn, gpointer entry)
{
    (void)btn;
    bool mka = entry == (gpointer)U.fx_mka, gc = mka || entry == (gpointer)U.fx_gc;   /* both Nintendo images */
    static const char *const pats_gc[] = { "*.rvz", "*.RVZ", "*.iso", "*.ISO", "*.gcm", "*.GCM", "*.wia", "*.WIA", NULL };
    static const char *const pats_x[] = { "*.iso", "*.ISO", NULL };
    pick_file(mka ? "Select your MK: Armageddon Wii disc image" : gc ? "Select your MK: Deception GameCube disc image" : entry == (gpointer)U.fx_mkax ? "Select your MK: Armageddon Xbox ISO" : "Select your MK: Deadly Alliance Xbox ISO",
              mka ? "Wii disc (*.rvz, *.iso, *.wia)" : gc ? "GameCube disc (*.rvz, *.iso, *.gcm, *.wia)" : "Xbox ISO (*.iso)", gc ? pats_gc : pats_x,
              GTK_WIDGET(entry));
}

static void fx_line(const char *ln)
{
    if (U.fx_log) { fputs(ln, U.fx_log); fputc('\n', U.fx_log); fflush(U.fx_log); }
    int pct;
    char txt[400];
    if (sscanf(ln, "PROGRESS %d %399[^\n]", &pct, txt) == 2) {
        gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(U.fx_progress), pct / 100.0);
        gtk_label_set_text(GTK_LABEL(U.fx_status), txt);
        char m[440];
        snprintf(m, sizeof(m), "== %s", txt);
        log_add(U.fx_view, m);
    } else if (ln[0]) {
        snprintf(U.fx_last, sizeof(U.fx_last), "%s", ln);
        log_add(U.fx_view, ln);
    }
}

static gboolean fx_on_output(GIOChannel *ch, GIOCondition cond, gpointer d)
{
    GString *ln = d;
    if (cond & G_IO_IN) {
        char buf[4096];
        gsize n = 0;
        if (g_io_channel_read_chars(ch, buf, sizeof(buf), &n, NULL) == G_IO_STATUS_NORMAL && n) {
            for (gsize i = 0; i < n; i++) {
                if (buf[i] == '\n') { fx_line(ln->str); g_string_truncate(ln, 0); }
                else if (buf[i] != '\r') g_string_append_c(ln, buf[i]);
            }
            return TRUE;
        }
    }
    if (ln->len) { fx_line(ln->str); g_string_truncate(ln, 0); }
    g_io_channel_shutdown(ch, FALSE, NULL);
    g_io_channel_unref(ch);
    return FALSE;
}

static void fx_on_exit(GPid pid, gint st, gpointer d)
{
    (void)d;
    g_spawn_close_pid(pid);
    U.fx_running = false;
    if (U.fx_log) { fclose(U.fx_log); U.fx_log = NULL; }
    if (WIFEXITED(st) && WEXITSTATUS(st) == 0) {
        gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(U.fx_progress), 1.0);
        gtk_label_set_text(GTK_LABEL(U.fx_status), "Import finished. The new fighters are in the Mods tab.");
        log_add(U.fx_view, "== Import finished. The new fighters are in the Mods tab.");
    } else {
        char msg[700];
        snprintf(msg, sizeof(msg), "Import failed: %s  (full log: bugreports/import_log.txt)", U.fx_last);
        gtk_label_set_text(GTK_LABEL(U.fx_status), msg);
        log_add(U.fx_view, msg);
    }
    mods_scan(lc_game_dir());
    fill_mod_list(-1);
    fx_refresh();
    refresh_play_tab();
}

/* python + tools: AppImage sets MKD_PYTHON / MKD_TOOLS_DIR; otherwise python3 and <game>/tools */
static bool fx_find_tools(char *py, size_t pysz, char *script, size_t ssz)
{
    const char *p = getenv("MKD_PYTHON");
#ifdef _WIN32
    char wpy[1100];                     /* the bundled Python next to the launcher */
    snprintf(wpy, sizeof(wpy), "%s\\python\\python.exe", lc_game_dir());
    snprintf(py, pysz, "%s", p && *p ? p : g_file_test(wpy, G_FILE_TEST_EXISTS) ? wpy : "python");
#else
    snprintf(py, pysz, "%s", p && *p ? p : "python3");
#endif
    const char *t = getenv("MKD_TOOLS_DIR");
    char cand[2][1100];
    snprintf(cand[0], sizeof(cand[0]), "%s", t && *t ? t : "");
    snprintf(cand[1], sizeof(cand[1]), "%s/tools", lc_game_dir());
    for (int i = 0; i < 2; i++) {
        if (!cand[i][0]) continue;
        snprintf(script, ssz, "%s/importer/import_fighters.py", cand[i]);
        if (g_file_test(script, G_FILE_TEST_EXISTS)) return true;
    }
    return false;
}

static void fx_on_import(GtkWidget *b, gpointer d)
{
    (void)b; (void)d;
    const char *mk = gtk_entry_get_text(GTK_ENTRY(U.fx_mkda));
    const char *gc = gtk_entry_get_text(GTK_ENTRY(U.fx_gc));
    const char *ka = gtk_entry_get_text(GTK_ENTRY(U.fx_mka));
    const char *kx = gtk_entry_get_text(GTK_ENTRY(U.fx_mkax));
    if (!*mk && !*gc && !*ka && !*kx) { gtk_label_set_text(GTK_LABEL(U.fx_status), "Pick at least one disc image first."); return; }
    int discs = (*mk != 0) + (*gc != 0) + (*ka != 0) + (*kx != 0);
    if (discs >= 2) {           /* several discs: a long run, say so first */
        GtkWidget *q = gtk_message_dialog_new(GTK_WINDOW(U.win), GTK_DIALOG_MODAL, GTK_MESSAGE_INFO,
                                              GTK_BUTTONS_OK_CANCEL,
                                              "Importing from %d discs may take 15-20 minutes or more.", discs);
        gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(q),
            "The launcher stays open and shows the progress. Leave it running until it says the import is done.");
        gtk_window_set_title(GTK_WINDOW(q), "Import");
        int r = gtk_dialog_run(GTK_DIALOG(q));
        gtk_widget_destroy(q);
        if (r != GTK_RESPONSE_OK) return;
    }
    char py[1100], script[1200];
    if (!fx_find_tools(py, sizeof(py), script, sizeof(script))) {
        gtk_label_set_text(GTK_LABEL(U.fx_status), "The converter tools are missing (tools/importer next to the game).");
        return;
    }
    char *argv[24];
    int a = 0;
#ifndef _WIN32
    argv[a++] = "/bin/sh"; argv[a++] = "-c"; argv[a++] = "exec \"$@\" 2>&1"; argv[a++] = "sh";
#endif
    argv[a++] = py; argv[a++] = "-u"; argv[a++] = script;
    argv[a++] = "--game"; argv[a++] = (char *)lc_game_dir();
    if (*mk) { argv[a++] = "--mkda"; argv[a++] = (char *)mk; }
    if (*gc) { argv[a++] = "--gc"; argv[a++] = (char *)gc; }
    if (*ka) { argv[a++] = "--mka"; argv[a++] = (char *)ka; }
    if (*kx) { argv[a++] = "--mkax"; argv[a++] = (char *)kx; }
    if (gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.fx_arenas))) argv[a++] = "--arenas";
    argv[a] = NULL;
    GPid pid;
    gint out_fd, err_fd = -1;
    GError *err = NULL;
#ifdef _WIN32       /* no shell to merge stderr into stdout: read both pipes */
    gint *errp = &err_fd;
#else
    gint *errp = NULL;
#endif
    if (!g_spawn_async_with_pipes(lc_game_dir(), argv, NULL, G_SPAWN_DO_NOT_REAP_CHILD, NULL, NULL, &pid,
                                  NULL, &out_fd, errp, &err)) {
        char msg[600];
        snprintf(msg, sizeof(msg), "Could not start the importer: %s", err ? err->message : "?");
        gtk_label_set_text(GTK_LABEL(U.fx_status), msg);
        if (err) g_error_free(err);
        return;
    }
    char lp[1300];
    snprintf(lp, sizeof(lp), "%s/bugreports", lc_game_dir());
    g_mkdir_with_parents(lp, 0755);
    snprintf(lp, sizeof(lp), "%s/bugreports/import_log.txt", lc_game_dir());
    U.fx_log = fopen(lp, "w");
    U.fx_last[0] = 0;
    if (!U.fx_line) U.fx_line = g_string_new("");
    g_string_truncate(U.fx_line, 0);
    U.fx_running = true;
    gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(U.fx_progress), 0.0);
    gtk_label_set_text(GTK_LABEL(U.fx_status), "Starting the import (this takes a few minutes)...");
    log_clear(U.fx_view);
    log_add(U.fx_view, "Starting the import...");
    for (int k = 0; k < 2; k++) {
        gint fd = k ? err_fd : out_fd;
        if (fd < 0) continue;
#ifdef _WIN32
        GIOChannel *ch = g_io_channel_win32_new_fd(fd);
#else
        GIOChannel *ch = g_io_channel_unix_new(fd);
#endif
        g_io_channel_set_encoding(ch, NULL, NULL);
        g_io_channel_set_close_on_unref(ch, TRUE);
        if (k && !U.fx_eline) U.fx_eline = g_string_new("");
        if (k) g_string_truncate(U.fx_eline, 0);
        g_io_add_watch(ch, G_IO_IN | G_IO_HUP | G_IO_ERR, fx_on_output, k ? U.fx_eline : U.fx_line);
    }
    g_child_watch_add(pid, fx_on_exit, NULL);
    fx_refresh();
    refresh_play_tab();
}

static GtkWidget *fx_disc_row(GtkWidget *box, const char *label, const char *hint, GtkWidget **entry)
{
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    GtkWidget *l = gtk_label_new(label);
    gtk_widget_set_size_request(l, 150, -1);
    gtk_label_set_xalign(GTK_LABEL(l), 0);
    gtk_box_pack_start(GTK_BOX(row), l, FALSE, FALSE, 0);
    *entry = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(*entry), hint);
    gtk_box_pack_start(GTK_BOX(row), *entry, TRUE, TRUE, 0);
    GtkWidget *br = gtk_button_new_with_label("Browse...");
    gtk_box_pack_start(GTK_BOX(row), br, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), row, FALSE, FALSE, 0);
    return br;
}

static GtkWidget *build_fighters_tab(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_container_set_border_width(GTK_CONTAINER(box), 14);
    GtkWidget *intro = gtk_label_new(NULL);
    gtk_label_set_text(GTK_LABEL(intro),
        "Add fighters from your other Mortal Kombat discs. Pick the disc images you have and press Import.");
    gtk_label_set_line_wrap(GTK_LABEL(intro), TRUE);
    gtk_label_set_xalign(GTK_LABEL(intro), 0);
    gtk_box_pack_start(GTK_BOX(box), intro, FALSE, FALSE, 0);

    GtkWidget *b1 = fx_disc_row(box, "Deadly Alliance (Xbox):", "Mortal Kombat - Deadly Alliance .iso", &U.fx_mkda);
    g_signal_connect(b1, "clicked", G_CALLBACK(fx_browse), U.fx_mkda);
    GtkWidget *b2 = fx_disc_row(box, "Deception (GameCube):", "Mortal Kombat - Deception .rvz / .iso", &U.fx_gc);
    g_signal_connect(b2, "clicked", G_CALLBACK(fx_browse), U.fx_gc);
    GtkWidget *b3 = fx_disc_row(box, "Armageddon (Wii):", "Mortal Kombat - Armageddon .rvz / .iso", &U.fx_mka);
    g_signal_connect(b3, "clicked", G_CALLBACK(fx_browse), U.fx_mka);
    GtkWidget *b4 = fx_disc_row(box, "Armageddon (Xbox):", "Mortal Kombat - Armageddon Xbox .iso", &U.fx_mkax);
    g_signal_connect(b4, "clicked", G_CALLBACK(fx_browse), U.fx_mkax);

    U.fx_arenas = gtk_check_button_new_with_label("Arenas (w.i.p.)");     /* off: no arena mods are built */
    gtk_widget_set_tooltip_text(U.fx_arenas, "Also import the arenas of Deadly Alliance and Armageddon "
                                "(some are not right yet).");
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.fx_arenas), FALSE);
    gtk_box_pack_start(GTK_BOX(box), U.fx_arenas, FALSE, FALSE, 0);

    U.fx_btn = gtk_button_new_with_label("Import");
    gtk_style_context_add_class(gtk_widget_get_style_context(U.fx_btn), "suggested-action");
    gtk_widget_set_size_request(U.fx_btn, -1, 40);
    g_signal_connect(U.fx_btn, "clicked", G_CALLBACK(fx_on_import), NULL);
    gtk_box_pack_start(GTK_BOX(box), U.fx_btn, FALSE, FALSE, 0);
    U.fx_progress = gtk_progress_bar_new();
    gtk_box_pack_start(GTK_BOX(box), U.fx_progress, FALSE, FALSE, 0);
    U.fx_status = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(U.fx_status), 0);
    gtk_label_set_line_wrap(GTK_LABEL(U.fx_status), TRUE);
    gtk_box_pack_start(GTK_BOX(box), U.fx_status, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), log_box(&U.fx_view, 140), TRUE, TRUE, 0);

    section(box, "Installed");
    U.fx_have = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(U.fx_have), 0);
    gtk_label_set_line_wrap(GTK_LABEL(U.fx_have), TRUE);
    gtk_box_pack_start(GTK_BOX(box), U.fx_have, FALSE, FALSE, 0);
    return box;
}

/* ---------- Settings tab ---------- */

/* Resolution list for the current aspect (src/recomp/display_modes.h); keeps the nearest height on an aspect switch */
static void fill_res(void)
{
    int wide = U.set.widescreen;
    unsigned n = mkd_disp_count(wide), sel = U.set.res_h ? mkd_disp_nearest(wide, U.set.res_h) : 0;
    for (unsigned i = 0; i < n; i++)
        if (mkd_disp_mode(wide, i)->w == U.set.res_w && mkd_disp_mode(wide, i)->h == U.set.res_h) sel = i;
    bool was = U.loading;
    U.loading = true;
    gtk_combo_box_text_remove_all(GTK_COMBO_BOX_TEXT(U.cmb_res));
    for (unsigned i = 0; i < n; i++) gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(U.cmb_res), mkd_disp_mode(wide, i)->name);
    gtk_combo_box_set_active(GTK_COMBO_BOX(U.cmb_res), (int)sel);
    U.set.res_w = mkd_disp_mode(wide, sel)->w;
    U.set.res_h = mkd_disp_mode(wide, sel)->h;
    U.loading = was;
}
static void on_res_changed(GtkComboBox *c, gpointer d)
{
    (void)d;
    if (U.loading) return;
    int i = gtk_combo_box_get_active(c);
    if (i < 0) return;
    U.set.res_w = mkd_disp_mode(U.set.widescreen, (unsigned)i)->w;
    U.set.res_h = mkd_disp_mode(U.set.widescreen, (unsigned)i)->h;
    set_status(lc_save_settings(&U.set) ? "Settings saved." : "Could not save mkd_launcher.json.");
}

/* the game writes widescreen / fullscreen / resolution / unlock_npcs / fatality_list too (GAME OPTIONS): take them over again
 * whenever the launcher window comes back to the front, so a later save here doesn't undo them */
static gboolean on_focus_in(GtkWidget *w, GdkEvent *e, gpointer d)
{
    (void)w; (void)e; (void)d;
    LauncherSettings t;
    lc_load_settings(&t);
    if (t.widescreen == U.set.widescreen && t.fullscreen == U.set.fullscreen && t.res_w == U.set.res_w && t.res_h == U.set.res_h &&
        t.unlock_npcs == U.set.unlock_npcs && t.fatality_list == U.set.fatality_list &&
        t.skip_intro == U.set.skip_intro && t.dump_textures == U.set.dump_textures && t.log_audio == U.set.log_audio &&
        !strcmp(t.dev[0], U.set.dev[0]) && !strcmp(t.dev[1], U.set.dev[1]) && !strcmp(t.btn, U.set.btn))
        return FALSE;
    memcpy(U.set.btn, t.btn, sizeof t.btn);
    bt_fill();
    memcpy(U.set.dev, t.dev, sizeof t.dev);
    memcpy(U.set.dev_name, t.dev_name, sizeof t.dev_name);
    ct_fill(0); ct_fill(1);
    U.set.widescreen = t.widescreen; U.set.fullscreen = t.fullscreen; U.set.res_w = t.res_w; U.set.res_h = t.res_h;
    U.set.unlock_npcs = t.unlock_npcs; U.set.fatality_list = t.fatality_list;
    U.set.skip_intro = t.skip_intro; U.set.dump_textures = t.dump_textures; U.set.log_audio = t.log_audio;
    U.loading = true;
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_intro), U.set.skip_intro);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_dumptex), U.set.dump_textures);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_logaudio), U.set.log_audio);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_npcs), U.set.unlock_npcs);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_fatlist), U.set.fatality_list);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_wide), U.set.widescreen);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_full), U.set.fullscreen);
    fill_res();
    U.loading = false;
    return FALSE;
}

static void on_setting_toggled(GtkToggleButton *b, gpointer d)
{
    (void)b; (void)d;
    if (U.loading) return;
    bool was_wide = U.set.widescreen;
    U.set.widescreen    = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_wide));
    if (U.set.widescreen != was_wide) fill_res();
    U.set.fullscreen    = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_full));
    U.set.skip_intro    = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_intro));
    U.set.dump_textures = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_dumptex));
    U.set.log_audio     = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_logaudio));
    U.set.custom_arenas = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_arenas));
    U.set.unlock_npcs   = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_npcs));
    U.set.fatality_list = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_fatlist));
    if (U.chk_mods) {
        U.set.use_mods = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(U.chk_mods));
        gtk_widget_set_sensitive(U.tree, U.set.use_mods);
        refresh_play_tab();
    }
    set_status(lc_save_settings(&U.set) ? "Settings saved." : "Could not save mkd_launcher.json.");
}

static GtkWidget *add_check(GtkWidget *box, const char *label, const char *hint)
{
    GtkWidget *c = gtk_check_button_new_with_label(label);
    g_signal_connect(c, "toggled", G_CALLBACK(on_setting_toggled), NULL);
    gtk_box_pack_start(GTK_BOX(box), c, FALSE, FALSE, 0);
    if (hint) {
        GtkWidget *h = gtk_label_new(NULL);
        char *m = g_markup_printf_escaped("<small>%s</small>", hint);
        gtk_label_set_markup(GTK_LABEL(h), m);
        g_free(m);
        gtk_label_set_xalign(GTK_LABEL(h), 0);
        gtk_label_set_line_wrap(GTK_LABEL(h), TRUE);
        gtk_widget_set_margin_start(h, 26);
        gtk_style_context_add_class(gtk_widget_get_style_context(h), "dim-label");
        gtk_box_pack_start(GTK_BOX(box), h, FALSE, FALSE, 0);
    }
    return c;
}

static void section(GtkWidget *box, const char *t)
{
    GtkWidget *l = gtk_label_new(NULL);
    char *m = g_markup_printf_escaped("<b>%s</b>", t);
    gtk_label_set_markup(GTK_LABEL(l), m);
    g_free(m);
    gtk_label_set_xalign(GTK_LABEL(l), 0);
    gtk_widget_set_margin_top(l, 6);
    gtk_box_pack_start(GTK_BOX(box), l, FALSE, FALSE, 0);
}

static GtkWidget *build_settings_tab(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    gtk_container_set_border_width(GTK_CONTAINER(box), 14);
    section(box, "Display");
    U.chk_wide = add_check(box, "Widescreen (16:9)", "Off = the original 4:3 picture.");
    {
        GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
        gtk_box_pack_start(GTK_BOX(row), gtk_label_new("Resolution"), FALSE, FALSE, 0);
        U.cmb_res = gtk_combo_box_text_new();
        g_signal_connect(U.cmb_res, "changed", G_CALLBACK(on_res_changed), NULL);
        gtk_box_pack_start(GTK_BOX(row), U.cmb_res, FALSE, FALSE, 0);
        gtk_box_pack_start(GTK_BOX(box), row, FALSE, FALSE, 2);
    }
    U.chk_full = add_check(box, "Fullscreen",
                           "The game uses the same settings: GAME OPTIONS > DISPLAY in the game changes them here too. "
                           "In game, F11 or Alt+Enter also switches between window and fullscreen.");
    section(box, "Startup");
    U.chk_intro = add_check(box, "Skip intro movies",
                            "Skips the logos and opening movie. Mode intros, bios and Krypt movies still play. "
                            "Same setting as GAME OPTIONS > EXTRAS > SKIP INTRO in the game.");
    section(box, "Character select");
    U.chk_npcs = add_check(box, "Unlock NPCs",
                           "Adds Onaga, Monster, Ghost and young Shujinko, then the hidden Deadly Alliance fighters (Jax, Raiden, "
                           "Quan Chi, ...), to the extra character pages (L3 / R3, keyboard ` / Tab). Bosses may have rough edges. "
                           "Same setting as GAME OPTIONS > CHEATS > UNLOCK NPCS in the game.");
    U.chk_arenas = add_check(box, "Custom arenas",
                             "Adds Bo' Rai Cho's School, the Dojo, the Katakombs, the Kamidogu Chamber, the Earthrealm Field and other arena mods to the arena list. "
                             "Arena mods can be switched off in the Mods tab.");
    section(box, "Move list");
    U.chk_fatlist = add_check(box, "Fatalities Menu",
                              "Just display fatality combos in the moves list. "
                              "Same setting as GAME OPTIONS > GAMEPLAY > FATALITIES MENU in the game.");
    section(box, "Modding tools");
    U.chk_dumptex = add_check(box, "Dump textures",
                              "Saves every texture you see to dump/textures/ as PNG, for HD texture packs. "
                              "Uses disk space; turn it off when you're done. Same setting as GAME OPTIONS > EXTRAS > DUMP TEXTURES in the game.");
    U.chk_logaudio = add_check(box, "Log sounds",
                               "Writes each sound's bank and sample number to bugreports/last_run.log, "
                               "for sound replacement mods. Same setting as GAME OPTIONS > EXTRAS > LOG SOUNDS in the game.");
    return box;
}

/* ---------- Mods tab ---------- */

static void fill_mod_list(int select)
{
    gtk_list_store_clear(U.store);
    for (int i = 0; i < mods_count(); i++) {
        ModInfo *m = mods_get(i);
        GtkTreeIter it;
        gtk_list_store_append(U.store, &it);
        char nm[200];
        if (m->wanted && !m->enabled) snprintf(nm, sizeof(nm), "%s  (off: needs %s)", m->name, m->missing);
        else snprintf(nm, sizeof(nm), "%s", m->name);
        int src, bin;
        mods_code_info(m, &src, &bin);
        gtk_list_store_set(U.store, &it, COL_CODE, bin ? "compiled" : src ? "readable" : "", COL_ON, m->wanted, COL_NAME, nm, COL_VER, m->version,
                           COL_AUTHOR, m->author, COL_IDX, i, -1);
    }
    char msg[200];
    snprintf(msg, sizeof(msg), "%d mod%s, %d on. Mods lower in the list win when two change the same thing.",
             mods_count(), mods_count() == 1 ? "" : "s", mods_enabled_count());
    gtk_label_set_text(GTK_LABEL(U.mod_count), msg);
    if (select >= 0 && select < mods_count()) {
        GtkTreePath *p = gtk_tree_path_new_from_indices(select, -1);
        gtk_tree_selection_select_path(gtk_tree_view_get_selection(GTK_TREE_VIEW(U.tree)), p);
        gtk_tree_path_free(p);
    }
    refresh_play_tab();
}

static int selected_mod(void)
{
    GtkTreeModel *m;
    GtkTreeIter it;
    if (!gtk_tree_selection_get_selected(gtk_tree_view_get_selection(GTK_TREE_VIEW(U.tree)), &m, &it)) return -1;
    int idx = -1;
    gtk_tree_model_get(m, &it, COL_IDX, &idx, -1);
    return idx;
}

/* "Custom code: ..." line of a mod, "" = it has none */
static void code_line(const ModInfo *m, char *out, size_t sz)
{
    int src, bin;
    mods_code_info(m, &src, &bin);
    out[0] = 0;
    if (bin || src)       /* mod code was retired (Dec 25 2026): the game ignores the code folder */
        snprintf(out, sz, "This mod has a code folder (%d file%s); the game no longer runs mod code, so it is ignored.",
                 src + bin, src + bin == 1 ? "" : "s");
}

static int cmp_name(const void *a, const void *b) { return g_ascii_strcasecmp(*(char *const *)a, *(char *const *)b); }

/* read-only window with everything in the mod's code/ and patches/ folders */
static GtkWidget *code_window(const ModInfo *m)
{
    GtkWidget *w = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    char *t = g_strdup_printf("%s: custom code", m->name);
    gtk_window_set_title(GTK_WINDOW(w), t);
    g_free(t);
    gtk_window_set_default_size(GTK_WINDOW(w), 860, 640);
    if (U.win) gtk_window_set_transient_for(GTK_WINDOW(w), GTK_WINDOW(U.win));
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    gtk_container_set_border_width(GTK_CONTAINER(box), 10);
    gtk_container_add(GTK_CONTAINER(w), box);
    char line[400];
    code_line(m, line, sizeof(line));
    GtkWidget *l = gtk_label_new(NULL);
    t = g_strdup_printf("%s%sCode of a mod runs with the same rights as the game: it can do anything on your computer that you can.",
                        line, line[0] ? "\n" : "");
    gtk_label_set_markup(GTK_LABEL(l), t);
    g_free(t);
    gtk_label_set_line_wrap(GTK_LABEL(l), TRUE);
    gtk_label_set_xalign(GTK_LABEL(l), 0);
    gtk_box_pack_start(GTK_BOX(box), l, FALSE, FALSE, 0);
    GtkWidget *nb = gtk_notebook_new();
    gtk_notebook_set_scrollable(GTK_NOTEBOOK(nb), TRUE);
    gtk_box_pack_start(GTK_BOX(box), nb, TRUE, TRUE, 0);
    static const char *subs[] = { "code", "patches" };
    for (int k = 0; k < 2; k++) {
        char *dir = g_build_filename(m->dir, subs[k], NULL);
        GDir *d = g_dir_open(dir, 0, NULL);
        GPtrArray *names = g_ptr_array_new_with_free_func(g_free);
        const char *n;
        while (d && (n = g_dir_read_name(d))) g_ptr_array_add(names, g_strdup(n));
        if (d) g_dir_close(d);
        g_ptr_array_sort(names, cmp_name);
        for (guint i = 0; i < names->len; i++) {
            n = names->pdata[i];
            char *path = g_build_filename(dir, n, NULL), *data = NULL, *text;
            gsize len = 0;
            if (!g_file_test(path, G_FILE_TEST_IS_REGULAR)) { g_free(path); continue; }
            struct stat st;
            if (stat(path, &st) == 0 && st.st_size > (4 << 20)) text = g_strdup("(too big to show here)");
            else if (!g_file_get_contents(path, &data, &len, NULL)) text = g_strdup("(can't be opened)");
            else if (memchr(data, 0, len)) text = g_strdup_printf("(compiled or binary file, %lu bytes: its content can't be read)", (unsigned long)len);
            else text = g_utf8_make_valid(data, (gssize)len);
            GtkWidget *tv = gtk_text_view_new();
            gtk_text_view_set_editable(GTK_TEXT_VIEW(tv), FALSE);
            gtk_text_view_set_monospace(GTK_TEXT_VIEW(tv), TRUE);
            gtk_text_view_set_left_margin(GTK_TEXT_VIEW(tv), 8);
            gtk_text_buffer_set_text(gtk_text_view_get_buffer(GTK_TEXT_VIEW(tv)), text, -1);
            GtkWidget *sc = gtk_scrolled_window_new(NULL, NULL);
            gtk_container_add(GTK_CONTAINER(sc), tv);
            char *tab = g_strdup_printf("%s/%s", subs[k], n);
            gtk_notebook_append_page(GTK_NOTEBOOK(nb), sc, gtk_label_new(tab));
            g_free(tab); g_free(text); g_free(data); g_free(path);
        }
        g_ptr_array_free(names, TRUE);
        g_free(dir);
    }
    return w;
}

static void on_mod_selected(GtkTreeSelection *sel, gpointer d)
{
    (void)sel; (void)d;
    ModInfo *m = mods_get(selected_mod());
    if (!m) { gtk_label_set_text(GTK_LABEL(U.desc), ""); return; }
    char code[400];
    code_line(m, code, sizeof(code));
    char *a = g_markup_printf_escaped("<b>%s</b>%s%s\n%s\n<small>Folder: mods/%s%s%s</small>", m->name,
                                      m->author[0] ? " by " : "", m->author,
                                      m->description[0] ? m->description : "(no description)",
                                      m->group, m->group[0] ? "/" : "", m->id);
    char *t = g_strconcat(a, code[0] ? "\n" : "", code, NULL);
    g_free(a);
    gtk_label_set_markup(GTK_LABEL(U.desc), t);
    g_free(t);
}

static void on_mod_toggled(GtkCellRendererToggle *r, gchar *path, gpointer d)
{
    (void)r; (void)d;
    int i = atoi(path);
    ModInfo *m = mods_get(i);
    if (!m) return;
    m->wanted = !m->wanted;
    mods_check_requires();
    mods_save_order();
    fill_mod_list(i);
}

static void move_sel(int delta)
{
    int i = selected_mod();
    if (i < 0 || i + delta < 0 || i + delta >= mods_count()) return;
    mods_move(i, delta);
    mods_save_order();
    fill_mod_list(i + delta);
}
static void on_up(GtkWidget *b, gpointer d) { (void)b; (void)d; move_sel(-1); }
static void on_down(GtkWidget *b, gpointer d) { (void)b; (void)d; move_sel(1); }

static void on_refresh(GtkWidget *b, gpointer d)
{
    (void)b; (void)d;
    mods_scan(lc_game_dir());
    fill_mod_list(-1);
}

static void on_open_mods(GtkWidget *b, gpointer d)
{
    (void)b; (void)d;
    char p[1200];
    snprintf(p, sizeof(p), "%s/mods", lc_game_dir());
    open_folder(p);
}

static void on_open_guide(GtkWidget *b, gpointer d)
{
    (void)b; (void)d;
    char p[1200];
    snprintf(p, sizeof(p), "%s/mods/MODDING.md", lc_game_dir());
    open_uri_path(p);
}


/* ---- Controls tab: which device is Player 1 / Player 2 (= GAME OPTIONS > CONTROLLER in the game). The game
 * and this tab share "p1_device" / "p2_device" in mkd_launcher.json. ---- */
static struct {
    GtkWidget *cmb[2], *det[2], *list, *hint, *btn, *btn_note;
    char key[2][LP_MAX + 4][72];       /* the combo rows' device keys */
    int rows[2];
    int detect;                        /* 1 / 2 = waiting for a press for that player */
    char sig[LP_MAX * 80];             /* connected controllers last time (rebuild the combos when it changes) */
    LpPad pads[LP_MAX];
    int npads;
    bool sdl;
} C;

static void ct_save(void)
{
    set_status(lc_save_settings(&U.set) ? "Controls saved." : "Could not save mkd_launcher.json.");
}
static void ct_fill(int p)
{
    bool was = U.loading;
    U.loading = true;
    GtkComboBoxText *cb = GTK_COMBO_BOX_TEXT(C.cmb[p]);
    gtk_combo_box_text_remove_all(cb);
    int n = 0, sel = 0;
    strcpy(C.key[p][n], "auto"); gtk_combo_box_text_append_text(cb, "Automatic"); n++;
    strcpy(C.key[p][n], "keyboard"); gtk_combo_box_text_append_text(cb, "Keyboard"); n++;
    for (int i = 0; i < C.npads; i++) {
        snprintf(C.key[p][n], 72, "%s", C.pads[i].key);
        gtk_combo_box_text_append_text(cb, C.pads[i].name);
        n++;
    }
    for (int i = 0; i < n; i++) if (!strcmp(C.key[p][i], U.set.dev[p])) sel = i;
    if (!sel && strcmp(U.set.dev[p], "auto") && U.set.dev[p][0]) {     /* chosen controller, unplugged */
        char t[96];
        snprintf(C.key[p][n], 72, "%s", U.set.dev[p]);
        snprintf(t, sizeof t, "%s (unplugged)", U.set.dev_name[p][0] ? U.set.dev_name[p] : "Controller");
        gtk_combo_box_text_append_text(cb, t);
        sel = n++;
    }
    C.rows[p] = n;
    gtk_combo_box_set_active(GTK_COMBO_BOX(C.cmb[p]), sel);
    U.loading = was;
}
static void ct_set(int p, const char *key, const char *name)
{
    snprintf(U.set.dev[p], sizeof U.set.dev[p], "%s", key);
    snprintf(U.set.dev_name[p], sizeof U.set.dev_name[p], "%s", name ? name : "");
    for (char *c = U.set.dev_name[p]; *c; c++) if (*c == '"' || *c == '\\') *c = ' ';
    if (!strcmp(U.set.dev[0], U.set.dev[1]) && strcmp(key, "auto")) {   /* the other player had it: he goes automatic */
        int o = !p;
        strcpy(U.set.dev[o], "auto"); U.set.dev_name[o][0] = 0;
        ct_fill(o);
    }
    ct_fill(p);
    ct_save();
}
/* button icons (GAME OPTIONS > CONTROLLER > BUTTON ICONS in game): Xbox, PS2 or GameCube pictures, built in */
static const char *const k_bt_keys[4] = { "auto", "xbox", "ps2", "gamecube" };
static void bt_fill(void)
{
    if (!C.btn) return;
    int sel = 0;
    for (int i = 0; i < 4; i++) if (!strcmp(U.set.btn, k_bt_keys[i])) sel = i;
    bool was = U.loading;
    U.loading = true;
    gtk_combo_box_set_active(GTK_COMBO_BOX(C.btn), sel);
    U.loading = was;
    gtk_label_set_markup(GTK_LABEL(C.btn_note), "<small>The button pictures in menus, help texts and move lists. Automatic: "
        "the icons of Player 1's controller type (PlayStation or GameCube / Nintendo pads; anything else and the keyboard "
        "show Xbox icons). In the game: GAME OPTIONS \xe2\x86\x92 CONTROLLER (top of the screen).</small>");
}
static void on_bt_changed(GtkComboBox *c, gpointer d)
{
    (void)d;
    int i = gtk_combo_box_get_active(c);
    if (U.loading || i < 0 || i > 3) return;
    snprintf(U.set.btn, sizeof U.set.btn, "%s", k_bt_keys[i]);
    set_status(lc_save_settings(&U.set) ? "Controls saved." : "Could not save mkd_launcher.json.");
}

static void on_ct_changed(GtkComboBox *c, gpointer d)
{
    int p = GPOINTER_TO_INT(d), i = gtk_combo_box_get_active(c);
    if (U.loading || i < 0 || i >= C.rows[p]) return;
    const char *name = "";
    for (int k = 0; k < C.npads; k++) if (!strcmp(C.pads[k].key, C.key[p][i])) name = C.pads[k].name;
    if (i >= 2 && !*name) name = U.set.dev_name[p];
    char key[72];
    snprintf(key, sizeof key, "%s", C.key[p][i]);
    ct_set(p, key, name);
}
static void ct_detect_end(void)
{
    for (int p = 0; p < 2; p++) gtk_button_set_label(GTK_BUTTON(C.det[p]), "Detect");
    C.detect = 0;
}
static void on_ct_detect(GtkButton *b, gpointer d)
{
    (void)b;
    int p = GPOINTER_TO_INT(d);
    if (C.detect == p + 1) { ct_detect_end(); set_status(""); return; }
    ct_detect_end();
    C.detect = p + 1;
    gtk_button_set_label(GTK_BUTTON(C.det[p]), "Press a button...");
    char m[120];
    snprintf(m, sizeof m, "Player %d: press any button on a controller, or a key on the keyboard.", p + 1);
    set_status(m);
}
static void on_ct_swap(GtkButton *b, gpointer d)
{
    (void)b; (void)d;
    char k[72], n[64];
    memcpy(k, U.set.dev[0], sizeof k); memcpy(n, U.set.dev_name[0], sizeof n);
    memcpy(U.set.dev[0], U.set.dev[1], sizeof k); memcpy(U.set.dev_name[0], U.set.dev_name[1], sizeof n);
    memcpy(U.set.dev[1], k, sizeof k); memcpy(U.set.dev_name[1], n, sizeof n);
    ct_fill(0); ct_fill(1);
    ct_save();
}
static gboolean on_ct_key(GtkWidget *w, GdkEventKey *e, gpointer d)
{
    (void)w; (void)e; (void)d;
    if (!C.detect) return FALSE;
    int p = C.detect - 1;
    ct_detect_end();
    ct_set(p, "keyboard", "");
    set_status(p ? "Player 2 = keyboard." : "Player 1 = keyboard.");
    return TRUE;
}
static gboolean ct_tick(gpointer d)
{
    (void)d;
    if (!C.sdl) return G_SOURCE_REMOVE;
    static bool held[LP_MAX];
    LpPad now[LP_MAX];
    int n = lp_poll(now);
    char sig[sizeof C.sig] = "";
    for (int i = 0; i < n; i++) { strcat(sig, now[i].key); strcat(sig, now[i].name); strcat(sig, ";"); }
    memcpy(C.pads, now, sizeof now);
    C.npads = n;
    if (strcmp(sig, C.sig)) {                 /* plugged in / out: new lists */
        strcpy(C.sig, sig);
        memset(held, 1, sizeof held);          /* a button already held doesn't count as a press */
        for (int p = 0; p < 2; p++) {
            gboolean open = FALSE;
            g_object_get(C.cmb[p], "popup-shown", &open, NULL);
            if (!open) ct_fill(p);
        }
    }
    /* the list: every controller, lit while one of its buttons is held */
    GString *m = g_string_new(NULL);
    if (!n) g_string_append(m, "<i>No controllers connected.</i>");
    for (int i = 0; i < n; i++) {
        char *e = g_markup_escape_text(now[i].name, -1);
        const char *who = !strcmp(now[i].key, U.set.dev[0]) ? "  (Player 1)" : !strcmp(now[i].key, U.set.dev[1]) ? "  (Player 2)" : "";
        if (now[i].pressed) g_string_append_printf(m, "<b><span foreground=\"#3a3\">\xe2\x97\x8f %s%s</span></b>\n", e, who);
        else g_string_append_printf(m, "\xe2\x97\x8b %s%s\n", e, who);
        g_free(e);
    }
    if (strcmp(gtk_label_get_label(GTK_LABEL(C.list)), m->str)) gtk_label_set_markup(GTK_LABEL(C.list), m->str);
    g_string_free(m, TRUE);
    for (int i = 0; i < n; i++) {
        if (now[i].pressed && !held[i] && C.detect) {
            int p = C.detect - 1;
            char msg[120];
            ct_detect_end();
            ct_set(p, now[i].key, now[i].name);
            snprintf(msg, sizeof msg, "Player %d = %s.", p + 1, now[i].name);
            set_status(msg);
        }
        held[i] = now[i].pressed;
    }
    return G_SOURCE_CONTINUE;
}

static GtkWidget *build_controls_tab(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    gtk_container_set_border_width(GTK_CONTAINER(box), 12);
    section(box, "Players");
    GtkWidget *grid = gtk_grid_new();
    gtk_grid_set_row_spacing(GTK_GRID(grid), 6);
    gtk_grid_set_column_spacing(GTK_GRID(grid), 10);
    for (int p = 0; p < 2; p++) {
        GtkWidget *l = gtk_label_new(p ? "Player 2" : "Player 1");
        gtk_label_set_xalign(GTK_LABEL(l), 0);
        C.cmb[p] = gtk_combo_box_text_new();
        gtk_widget_set_hexpand(C.cmb[p], TRUE);
        g_signal_connect(C.cmb[p], "changed", G_CALLBACK(on_ct_changed), GINT_TO_POINTER(p));
        C.det[p] = gtk_button_new_with_label("Detect");
        gtk_widget_set_tooltip_text(C.det[p], "Click, then press a button on the controller (or a key) this player uses");
        g_signal_connect(C.det[p], "clicked", G_CALLBACK(on_ct_detect), GINT_TO_POINTER(p));
        gtk_grid_attach(GTK_GRID(grid), l, 0, p, 1, 1);
        gtk_grid_attach(GTK_GRID(grid), C.cmb[p], 1, p, 1, 1);
        gtk_grid_attach(GTK_GRID(grid), C.det[p], 2, p, 1, 1);
    }
    gtk_box_pack_start(GTK_BOX(box), grid, FALSE, FALSE, 0);
    GtkWidget *sw = gtk_button_new_with_label("Swap players");
    gtk_widget_set_halign(sw, GTK_ALIGN_START);
    g_signal_connect(sw, "clicked", G_CALLBACK(on_ct_swap), NULL);
    gtk_box_pack_start(GTK_BOX(box), sw, FALSE, FALSE, 0);
    C.hint = gtk_label_new(NULL);
    gtk_label_set_markup(GTK_LABEL(C.hint), "<small>Automatic: with no controller the keyboard is Player 1; with one controller it is "
        "Player 1 and the keyboard Player 2; with two or more the controllers play in the order they were plugged in. "
        "A chosen controller that is unplugged counts as Automatic until it is back. "
        "In the game: GAME OPTIONS \xe2\x86\x92 CONTROLLER (top of the screen).</small>");
    gtk_label_set_xalign(GTK_LABEL(C.hint), 0);
    gtk_label_set_line_wrap(GTK_LABEL(C.hint), TRUE);
    gtk_style_context_add_class(gtk_widget_get_style_context(C.hint), "dim-label");
    gtk_box_pack_start(GTK_BOX(box), C.hint, FALSE, FALSE, 0);
    section(box, "Button icons");
    C.btn = gtk_combo_box_text_new();
    gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(C.btn), "Automatic (by controller)");
    gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(C.btn), "Xbox");
    gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(C.btn), "PlayStation 2");
    gtk_combo_box_text_append_text(GTK_COMBO_BOX_TEXT(C.btn), "GameCube");
    gtk_widget_set_halign(C.btn, GTK_ALIGN_START);
    g_signal_connect(C.btn, "changed", G_CALLBACK(on_bt_changed), NULL);
    gtk_box_pack_start(GTK_BOX(box), C.btn, FALSE, FALSE, 0);
    C.btn_note = gtk_label_new(NULL);
    gtk_label_set_xalign(GTK_LABEL(C.btn_note), 0);
    gtk_label_set_line_wrap(GTK_LABEL(C.btn_note), TRUE);
    gtk_style_context_add_class(gtk_widget_get_style_context(C.btn_note), "dim-label");
    gtk_box_pack_start(GTK_BOX(box), C.btn_note, FALSE, FALSE, 0);
    bt_fill();
    section(box, "Connected controllers (press a button to see which one it is)");
    C.list = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(C.list), 0);
    gtk_label_set_yalign(GTK_LABEL(C.list), 0);
    gtk_widget_set_margin_start(C.list, 8);
    gtk_box_pack_start(GTK_BOX(box), C.list, FALSE, FALSE, 0);
    C.sdl = lp_init();
    ct_fill(0); ct_fill(1);
    if (!C.sdl) {
        gtk_label_set_markup(GTK_LABEL(C.list), "<i>Controllers can't be listed here (the SDL2 library next to the launcher "
                             "was not found). Automatic and Keyboard still work.</i>");
        gtk_widget_set_sensitive(C.det[0], FALSE);
        gtk_widget_set_sensitive(C.det[1], FALSE);
    } else {
        ct_tick(NULL);
        g_timeout_add(40, ct_tick, NULL);
    }
    return box;
}

static GtkWidget *build_mods_tab(void)
{
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    gtk_container_set_border_width(GTK_CONTAINER(box), 14);
    U.chk_mods = add_check(box, "Use mods",
                           "Off = the vanilla game: no mod files, patches, sounds, textures or extra fighters. "
                           "Your mod list below is kept for when you turn it back on.");

    U.store = gtk_list_store_new(N_COLS, G_TYPE_BOOLEAN, G_TYPE_STRING, G_TYPE_STRING, G_TYPE_STRING, G_TYPE_STRING, G_TYPE_INT);
    U.tree = gtk_tree_view_new_with_model(GTK_TREE_MODEL(U.store));
    GtkCellRenderer *tog = gtk_cell_renderer_toggle_new();
    g_signal_connect(tog, "toggled", G_CALLBACK(on_mod_toggled), NULL);
    gtk_tree_view_append_column(GTK_TREE_VIEW(U.tree),
                                gtk_tree_view_column_new_with_attributes("On", tog, "active", COL_ON, NULL));
    GtkTreeViewColumn *cn = gtk_tree_view_column_new_with_attributes("Mod", gtk_cell_renderer_text_new(),
                                                                     "text", COL_NAME, NULL);
    gtk_tree_view_column_set_expand(cn, TRUE);
    gtk_tree_view_append_column(GTK_TREE_VIEW(U.tree), cn);
    gtk_tree_view_append_column(GTK_TREE_VIEW(U.tree),
        gtk_tree_view_column_new_with_attributes("Version", gtk_cell_renderer_text_new(), "text", COL_VER, NULL));
    gtk_tree_view_append_column(GTK_TREE_VIEW(U.tree),
        gtk_tree_view_column_new_with_attributes("Author", gtk_cell_renderer_text_new(), "text", COL_AUTHOR, NULL));
    g_signal_connect(gtk_tree_view_get_selection(GTK_TREE_VIEW(U.tree)), "changed", G_CALLBACK(on_mod_selected), NULL);

    GtkWidget *scroll = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_container_add(GTK_CONTAINER(scroll), U.tree);
    gtk_box_pack_start(GTK_BOX(box), scroll, TRUE, TRUE, 0);

    U.desc = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(U.desc), 0);
    gtk_label_set_line_wrap(GTK_LABEL(U.desc), TRUE);
    gtk_widget_set_size_request(U.desc, -1, 60);
    gtk_box_pack_start(GTK_BOX(box), U.desc, FALSE, FALSE, 0);

    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    const struct { const char *t; GCallback cb; } btns[] = {
        { "Move up", G_CALLBACK(on_up) }, { "Move down", G_CALLBACK(on_down) },
        { "Refresh", G_CALLBACK(on_refresh) }, { "Open mods folder", G_CALLBACK(on_open_mods) },
        { "Modding guide", G_CALLBACK(on_open_guide) },
    };
    for (size_t i = 0; i < sizeof(btns) / sizeof(btns[0]); i++) {
        GtkWidget *b = gtk_button_new_with_label(btns[i].t);
        g_signal_connect(b, "clicked", btns[i].cb, NULL);
        gtk_box_pack_start(GTK_BOX(row), b, FALSE, FALSE, 0);
    }
    gtk_box_pack_start(GTK_BOX(box), row, FALSE, FALSE, 0);

    U.mod_count = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(U.mod_count), 0);
    gtk_box_pack_start(GTK_BOX(box), U.mod_count, FALSE, FALSE, 0);
    return box;
}

static void launcher_crash(int sig)
{
    static const char m[] = "\n[launcher] crashed, signal ";
    char b[8];
    int n = 0;
    b[n++] = '0' + (sig / 10) % 10; b[n++] = '0' + sig % 10; b[n++] = '\n';
    if (write(2, m, sizeof(m) - 1) < 0 || write(2, b, n) < 0) {}
#ifndef _WIN32
    void *bt[48];
    backtrace_symbols_fd(bt, backtrace(bt, 48), 2);
#endif
    signal(sig, SIG_DFL);
    raise(sig);
}

/* Double-clicked AppImage: no terminal, so keep stderr (GTK warnings, crash backtrace) in
   bugreports/launcher.log next to the game files. */
static void launcher_log_init(void)
{
#ifdef _WIN32
    if (isatty(2)) return;              /* Windows: the launcher has no console, keep stderr in launcher.log */
#else
    if (!getenv("APPIMAGE") || isatty(2)) return;
#endif
    char p[PATH_MAX];
    snprintf(p, sizeof(p), "%s/bugreports", lc_game_dir());
    g_mkdir_with_parents(p, 0755);
    snprintf(p, sizeof(p), "%s/bugreports/launcher.log", lc_game_dir());
    struct stat st;
    bool big = stat(p, &st) == 0 && st.st_size > (4 << 20);
    if (freopen(p, big ? "w" : "a", stderr)) {
        setvbuf(stderr, NULL, _IONBF, 0);
        time_t t = time(NULL);
        fprintf(stderr, "\n==== launcher started %s", ctime(&t));
    }
    signal(SIGSEGV, launcher_crash);
    signal(SIGABRT, launcher_crash);
#ifdef SIGBUS
    signal(SIGBUS, launcher_crash);
#endif
    signal(SIGILL, launcher_crash);
    signal(SIGFPE, launcher_crash);
}

#ifdef _WIN32
/* Windows: GTK's data sits next to mkd_launcher.exe (share\ icons + schemas, lib\gdk-pixbuf-2.0\...\loaders).
 * Point GTK at it before gtk_init, and write the image-loader list with this folder's absolute paths
 * (gdk-pixbuf has no fixed install path here). Hand-set environment variables win. */
static void win_gtk_env(void)
{
    char dir[MAX_PATH], p[MAX_PATH + 200];
    DWORD n = GetModuleFileNameA(NULL, dir, sizeof dir);
    while (n && dir[n - 1] != '\\') n--;
    dir[n ? n - 1 : 0] = 0;
    for (char *c = dir; *c; c++) if (*c == '\\') *c = '/';
    snprintf(p, sizeof p, "%s/share", dir);
    if (!getenv("XDG_DATA_DIRS")) _putenv_s("XDG_DATA_DIRS", p);
    snprintf(p, sizeof p, "%s/share/glib-2.0/schemas", dir);
    if (!getenv("GSETTINGS_SCHEMA_DIR")) _putenv_s("GSETTINGS_SCHEMA_DIR", p);
    if (!getenv("PYTHONUTF8")) _putenv_s("PYTHONUTF8", "1");   /* the importer reads/writes UTF-8 as on Linux */
    if (getenv("GDK_PIXBUF_MODULE_FILE")) return;
    static const char *const ld[][2] = {
        { "libpixbufloader-png.dll", "\"png\" 5 \"gdk-pixbuf\" \"PNG\" \"LGPL\"\n\"image/png\" \"\"\n\"png\" \"\"\n\"\\211PNG\\r\\n\\032\\n\" \"\" 100\n" },
        { "libpixbufloader-jpeg.dll", "\"jpeg\" 5 \"gdk-pixbuf\" \"JPEG\" \"LGPL\"\n\"image/jpeg\" \"\"\n\"jpeg\" \"jpe\" \"jpg\" \"\"\n\"\\377\\330\" \"\" 100\n" },
        { "libpixbufloader-ico.dll", "\"ico\" 4 \"gdk-pixbuf\" \"Windows icon\" \"LGPL\"\n\"image/x-icon\" \"image/x-ico\" \"image/vnd.microsoft.icon\" \"\"\n\"ico\" \"cur\" \"\"\n\"  \\001   \" \"zz znz\" 100\n\"  \\002   \" \"zz znz\" 100\n" },
        { "pixbufloader_svg.dll", "\"svg\" 6 \"gdk-pixbuf\" \"Scalable Vector Graphics\" \"LGPL\"\n\"image/svg+xml\" \"image/svg\" \"image/svg-xml\" \"\"\n\"svg\" \"svgz\" \"svg.gz\" \"\"\n\" <svg\" \"*    \" 100\n\" <!DOCTYPE svg\" \"*             \" 100\n" },
    };
    char cache[MAX_PATH + 100];
    snprintf(cache, sizeof cache, "%s/cache", dir);
    CreateDirectoryA(cache, NULL);
    snprintf(cache, sizeof cache, "%s/cache/pixbuf_loaders.cache", dir);
    FILE *f = fopen(cache, "wb");
    if (!f) return;
    for (unsigned i = 0; i < sizeof ld / sizeof ld[0]; i++)   /* blank line after each entry (gdk-pixbuf 2.42+) */
        fprintf(f, "\"%s/lib/gdk-pixbuf-2.0/2.10.0/loaders/%s\"\n%s\n", dir, ld[i][0], ld[i][1]);
    fclose(f);
    _putenv_s("GDK_PIXBUF_MODULE_FILE", cache);
}
#endif

int main(int argc, char **argv)
{
#ifdef _WIN32
    win_gtk_env();
#endif
    gtk_init(&argc, &argv);
    {   /* dark look: on Windows by default (Linux keeps the desktop's own theme); MKD_DARK=1 / 0 forces it on / off */
        const char *dk = getenv("MKD_DARK");
#ifdef _WIN32
        gboolean dark = !(dk && (!strcmp(dk, "0") || !strcmp(dk, "off")));
#else
        gboolean dark = dk && strcmp(dk, "0") && strcmp(dk, "off");
#endif
        if (dark) g_object_set(gtk_settings_get_default(), "gtk-application-prefer-dark-theme", TRUE, NULL);
    }
    lc_init(argv[0]);
    launcher_log_init();
    mods_scan(lc_game_dir());
    lc_load_settings(&U.set);

    const char *shot = NULL;
    int shot_tab = 0;
    for (int i = 1; i + 1 < argc; i++)
        if (!strcmp(argv[i], "--screenshot")) { shot = argv[i + 1]; shot_tab = (i + 2 < argc) ? atoi(argv[i + 2]) : 0; }

    /* --screenshot renders into an off-screen window so nothing appears on the desktop. */
    U.win = shot ? gtk_offscreen_window_new() : gtk_window_new(GTK_WINDOW_TOPLEVEL);
    if (shot) gtk_widget_set_size_request(U.win, 680, 470);
    gtk_window_set_title(GTK_WINDOW(U.win), "Mortal Kombat: ReCeption Launcher");
    gtk_window_set_default_size(GTK_WINDOW(U.win), 680, 470);
    g_signal_connect(U.win, "destroy", G_CALLBACK(gtk_main_quit), NULL);
    g_signal_connect(U.win, "focus-in-event", G_CALLBACK(on_focus_in), NULL);
    g_signal_connect(U.win, "key-press-event", G_CALLBACK(on_ct_key), NULL);

    U.nb = gtk_notebook_new();
    gtk_notebook_append_page(GTK_NOTEBOOK(U.nb), build_play_tab(), gtk_label_new("Play"));
    gtk_notebook_append_page(GTK_NOTEBOOK(U.nb), build_settings_tab(), gtk_label_new("Settings"));
    gtk_notebook_append_page(GTK_NOTEBOOK(U.nb), build_controls_tab(), gtk_label_new("Controls"));
    gtk_notebook_append_page(GTK_NOTEBOOK(U.nb), build_mods_tab(), gtk_label_new("Mods"));
    gtk_notebook_append_page(GTK_NOTEBOOK(U.nb), build_fighters_tab(), gtk_label_new("Import"));
    gtk_container_add(GTK_CONTAINER(U.win), U.nb);
    if (getenv("MKD_LAUNCHER_TEST_LOG")) {      /* test aid: sample lines in both log boxes */
        char m[200];
        for (int k = 1; k <= 30; k++) {
            snprintf(m, sizeof(m), "[%d/30]  art/sample_%02d.ssf", k, k);
            log_add(U.ex_log, m);
        }
        fx_line("PROGRESS 40 Deadly Alliance: Reptile");
        fx_line("da_reptile: 17 sections, move list 42 moves");
        fx_line("PROGRESS 45 Deadly Alliance: Cyrax");
    }

    U.loading = true;
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_wide), U.set.widescreen);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_full), U.set.fullscreen);
    fill_res();
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_intro), U.set.skip_intro);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_npcs), U.set.unlock_npcs);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_fatlist), U.set.fatality_list);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_arenas), U.set.custom_arenas);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_dumptex), U.set.dump_textures);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_logaudio), U.set.log_audio);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(U.chk_mods), U.set.use_mods);
    gtk_widget_set_sensitive(U.tree, U.set.use_mods);
    U.loading = false;

    fill_mod_list(-1);
    refresh_play_tab();
    fx_refresh();
    set_status(lc_have_game_files() ? "Ready." : "");

    gtk_widget_show_all(U.win);

    /* Test aid: --screenshot <file.png> [tab]  renders the window off-screen, saves it, quits. */
    if (shot && shot_tab == 9) {
        /* tab 9 = the file chooser the Browse buttons open, in an off-screen window */
        GtkWidget *ow = gtk_offscreen_window_new();
        gtk_widget_set_size_request(ow, 760, 500);
        GtkWidget *fc = gtk_file_chooser_widget_new(GTK_FILE_CHOOSER_ACTION_OPEN);
        gtk_file_chooser_set_current_folder(GTK_FILE_CHOOSER(fc), lc_game_dir());
        gtk_container_add(GTK_CONTAINER(ow), fc);
        gtk_widget_show_all(ow);
        for (int k = 0; k < 150; k++) {
            while (gtk_events_pending()) gtk_main_iteration();
            g_usleep(10000);
        }
        GdkPixbuf *pb = gtk_offscreen_window_get_pixbuf(GTK_OFFSCREEN_WINDOW(ow));
        if (pb) { gdk_pixbuf_save(pb, shot, "png", NULL, NULL); g_object_unref(pb); }
        return pb ? 0 : 1;
    }
    if (shot && shot_tab == 10) {
        /* tab 10 = the "View code" window of mod MKD_LAUNCHER_TEST_MOD */
        const char *id = getenv("MKD_LAUNCHER_TEST_MOD");
        for (int i = 0; id && i < mods_count(); i++) {
            if (strcmp(mods_get(i)->id, id)) continue;
            GtkWidget *cw = code_window(mods_get(i)), *in = gtk_bin_get_child(GTK_BIN(cw)), *ow = gtk_offscreen_window_new();
            gtk_widget_set_size_request(ow, 860, 640);
            g_object_ref(in);
            gtk_container_remove(GTK_CONTAINER(cw), in);
            gtk_container_add(GTK_CONTAINER(ow), in);
            gtk_widget_show_all(ow);
            for (int k = 0; k < 60; k++) {
                while (gtk_events_pending()) gtk_main_iteration();
                g_usleep(10000);
            }
            GdkPixbuf *pb = gtk_offscreen_window_get_pixbuf(GTK_OFFSCREEN_WINDOW(ow));
            if (pb) { gdk_pixbuf_save(pb, shot, "png", NULL, NULL); g_object_unref(pb); }
            return pb ? 0 : 1;
        }
        return 1;
    }
    if (shot) {
        gtk_notebook_set_current_page(GTK_NOTEBOOK(U.nb), shot_tab);
        if (shot_tab == 2 && mods_count() > 0) {
            const char *id = getenv("MKD_LAUNCHER_TEST_MOD");
            int sel = 0;
            for (int i = 0; id && i < mods_count(); i++) if (!strcmp(mods_get(i)->id, id)) sel = i;
            fill_mod_list(sel);
        }
        for (int k = 0; k < 60; k++) {
            while (gtk_events_pending()) gtk_main_iteration();
            g_usleep(10000);
        }
        GdkPixbuf *pb = gtk_offscreen_window_get_pixbuf(GTK_OFFSCREEN_WINDOW(U.win));
        if (pb) { gdk_pixbuf_save(pb, shot, "png", NULL, NULL); g_object_unref(pb); }
        return pb ? 0 : 1;
    }
    /* Test aid: MKD_LAUNCHER_TEST_BROWSE=1|2|3 opens the Play / Deadly Alliance / GameCube Browse
       dialog after 1 s and exits 0 three seconds later (a crash exits earlier). */
    const char *tb = getenv("MKD_LAUNCHER_TEST_BROWSE");
    if (tb && *tb) {
        g_timeout_add(1000, test_browse_cb, GINT_TO_POINTER(atoi(tb)));
        g_timeout_add(4000, test_quit_cb, NULL);
    }
    gtk_main();
    return 0;
}
