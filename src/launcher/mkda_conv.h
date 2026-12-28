#pragma once

/* Convert missing MK: Deadly Alliance .ssf files from mkda_artxbox into mkd_art.
   Returns number of imported characters. */
int mkda_import_all(const char *mkda_artxbox_dir, const char *mkd_art_dir);
