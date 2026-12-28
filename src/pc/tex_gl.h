#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <SDL_opengl.h>

typedef struct {
    GLuint   gl_tex;
    uint32_t width;
    uint32_t height;
} pc_texture;

/* Decode a Midway .sec paletted-8bit texture entry (0x80 header + 0x400 RGBA palette + W*H pixels)
   into an OpenGL RGBA8 texture. Handles Xbox Morton swizzling. */
bool tex_gl_load_midway(const uint8_t *data, size_t size, bool unswizzle, pc_texture *out);
void tex_gl_draw_quad(const pc_texture *tex, float x, float y, float w, float h);
void tex_gl_free(pc_texture *tex);
