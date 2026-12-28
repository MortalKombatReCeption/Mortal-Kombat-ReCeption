/* Minimal gdk-pixbuf PNG loader module for the AppImage.
 *
 * gdk-pixbuf >= 2.44 (the build machine's) decodes PNG/JPEG through glycin, which runs separate loader
 * programs installed on the host (/usr/libexec/glycin-loaders). Distros without them make every PNG
 * load fail, and GTK 3 aborts on a failed icon load ("No image loaders are configured", seen with a
 * PNG icon theme when the file chooser opened). This module decodes PNG with the bundled libpng, so
 * the AppImage doesn't depend on glycin. Incremental loads are buffered and decoded at stop_load.
 *
 * build: cc -shared -fPIC -O2 pixbuf_png_loader.c -o libpixbufloader-mkdpng.so \
 *        $(pkg-config --cflags --libs gdk-pixbuf-2.0 libpng)
 */
#define GDK_PIXBUF_ENABLE_BACKEND
#include <gdk-pixbuf/gdk-pixbuf-io.h>
#include <png.h>
#include <string.h>

typedef struct {
    GdkPixbufModuleSizeFunc size_func;
    GdkPixbufModulePreparedFunc prepared_func;
    GdkPixbufModuleUpdatedFunc updated_func;
    gpointer user_data;
    GByteArray *buf;
} Ctx;

static void free_pixels(guchar *pixels, gpointer data) { (void)data; g_free(pixels); }

static GdkPixbuf *decode(const guchar *data, gsize len, GError **error)
{
    png_image img;
    memset(&img, 0, sizeof(img));
    img.version = PNG_IMAGE_VERSION;
    if (!png_image_begin_read_from_memory(&img, data, len)) {
        g_set_error(error, GDK_PIXBUF_ERROR, GDK_PIXBUF_ERROR_CORRUPT_IMAGE, "PNG: %s", img.message);
        return NULL;
    }
    img.format = PNG_FORMAT_RGBA;
    gsize stride = (gsize)img.width * 4;
    guchar *pix = g_try_malloc(stride * img.height);
    if (!pix) {
        png_image_free(&img);
        g_set_error(error, GDK_PIXBUF_ERROR, GDK_PIXBUF_ERROR_INSUFFICIENT_MEMORY, "PNG: out of memory");
        return NULL;
    }
    if (!png_image_finish_read(&img, NULL, pix, (png_int_32)stride, NULL)) {
        g_free(pix);
        g_set_error(error, GDK_PIXBUF_ERROR, GDK_PIXBUF_ERROR_CORRUPT_IMAGE, "PNG: %s", img.message);
        return NULL;
    }
    return gdk_pixbuf_new_from_data(pix, GDK_COLORSPACE_RGB, TRUE, 8, img.width, img.height, (int)stride,
                                    free_pixels, NULL);
}

static GdkPixbuf *load_file(FILE *f, GError **error)
{
    GByteArray *b = g_byte_array_new();
    guchar tmp[65536];
    size_t n;
    while ((n = fread(tmp, 1, sizeof(tmp), f)) > 0) g_byte_array_append(b, tmp, (guint)n);
    GdkPixbuf *pb = decode(b->data, b->len, error);
    g_byte_array_free(b, TRUE);
    return pb;
}

static gpointer begin_load(GdkPixbufModuleSizeFunc size_func, GdkPixbufModulePreparedFunc prepared_func,
                           GdkPixbufModuleUpdatedFunc updated_func, gpointer user_data, GError **error)
{
    (void)error;
    Ctx *c = g_new0(Ctx, 1);
    c->size_func = size_func;
    c->prepared_func = prepared_func;
    c->updated_func = updated_func;
    c->user_data = user_data;
    c->buf = g_byte_array_new();
    return c;
}

static gboolean load_increment(gpointer ctx, const guchar *data, guint size, GError **error)
{
    (void)error;
    g_byte_array_append(((Ctx *)ctx)->buf, data, size);
    return TRUE;
}

static gboolean stop_load(gpointer ctx, GError **error)
{
    Ctx *c = ctx;
    GdkPixbuf *pb = decode(c->buf->data, c->buf->len, error);
    gboolean ok = pb != NULL;
    if (pb) {
        int w = gdk_pixbuf_get_width(pb), h = gdk_pixbuf_get_height(pb);
        if (c->size_func) c->size_func(&w, &h, c->user_data);   /* the loader scales afterwards */
        if (c->prepared_func) c->prepared_func(pb, NULL, c->user_data);
        if (c->updated_func) c->updated_func(pb, 0, 0, gdk_pixbuf_get_width(pb), gdk_pixbuf_get_height(pb), c->user_data);
        g_object_unref(pb);
    }
    g_byte_array_free(c->buf, TRUE);
    g_free(c);
    return ok;
}

G_MODULE_EXPORT void fill_vtable(GdkPixbufModule *module)
{
    module->load = load_file;
    module->begin_load = begin_load;
    module->load_increment = load_increment;
    module->stop_load = stop_load;
}

G_MODULE_EXPORT void fill_info(GdkPixbufFormat *info)
{
    static GdkPixbufModulePattern signature[] = {
        { "\x89PNG\r\n\x1a\x0a", NULL, 100 },
        { NULL, NULL, 0 }
    };
    static gchar *mime_types[] = { "image/png", NULL };
    static gchar *extensions[] = { "png", NULL };
    info->name = "png";
    info->signature = signature;
    info->description = "PNG (MKD AppImage loader)";
    info->mime_types = mime_types;
    info->extensions = extensions;
    info->flags = GDK_PIXBUF_FORMAT_THREADSAFE;
    info->license = "LGPL";
}
