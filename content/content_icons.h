/* The evolution chart's icons (docs/superpowers/specs/2026-11-24-chart-and-move-pages-design.md section 1;
 * docs/CONTENT.md, "[chart] icon"; docs/GAME.md 16.4). Pure: content_check and the dw.content plugin link it.
 *
 * Every non-stock chart icon is a 16x16 4-bit TIM with one 16-colour CLUT row, whatever its source (content_chart.h's
 * ChartIcon): a pack's icon file, art cut from the player's own disc, or the placeholder this file draws. A stock icon
 * is drawn by the game from its own sheet (dw_chart.cpp) and has no TIM here. */
#pragma once
#include "content_chart.h"
#include "content_stock.h"

#include <cstdint>
#include <filesystem>
#include <map>
#include <string>
#include <vector>

#define CONTENT_ICON_TIM_SIZE 192  /* 8 header + 12 + 32 CLUT + 12 + 128 image bytes */
#define CONTENT_EGG_TEXTURE_TIM (8 + 12 + 32 + 12 + 96 * 80 / 2)  /* an [egg] texture: 96 x 80 px, 3,904 B */
#define CONTENT_EGG_ICON_TIM (8 + 12 + 32 + 12 + 32 * 32 / 2)     /* an [egg] icon: 32 x 32 px, 576 B */
#define CONTENT_TIM_MAX_W 1024     /* a TIM block fits VRAM: at most 1024 halfwords wide */
#define CONTENT_TIM_MAX_H 512      /* and 512 rows (CLUT rows too) */

/* A 4-bit TIM with a CLUT: its CLUT's VRAM x, y and rows of 16 colours (data at byte 20), the image's byte offset,
 * width in pixels and height. */
struct ContentTim {
    uint32_t clut_x, clut_y, clut_rows, image, width, height;
};
/* Parses b as such a TIM. False, having read nothing past b, unless the CLUT is 16 colours by 1-512 rows, the image is
 * 1-1024 halfwords by 1-512 rows and both lie inside b. Sizes are worked in 64 bits, so no header can wrap them. */
bool content_tim4(const std::vector<uint8_t>& b, ContentTim* t);

/* Why bytes are not a small 4-bit TIM of w x h pixels, or "": a TIM, 4-bit with a CLUT, the CLUT one row of 16
 * colours, the image w x h pixels (w a multiple of 4). Bytes past the image are ignored. */
std::string content_tim4_problem(const uint8_t* b, size_t n, uint32_t w_px, uint32_t h_px);

/* content_tim4_problem for a chart icon: 16 x 16 pixels. */
std::string content_icon_problem(const uint8_t* b, size_t n);

/* The head of a chart icon file: its first CONTENT_ICON_TIM_SIZE bytes, fewer when the file is shorter or cannot be
 * read. Never reads more, whatever the file's size (a pack file is untrusted). The loader and content_icon_build both
 * read icon files through it. */
std::vector<uint8_t> content_icon_file_head(const std::filesystem::path& file);

/* A file's first `max` bytes, fewer when it is shorter or cannot be read; never more (a pack file is untrusted). */
std::vector<uint8_t> content_file_head(const std::filesystem::path& file, size_t max);

/* A chart icon TIM from 16 BGR555 colours and 256 pixel indexes (row by row). */
std::vector<uint8_t> content_icon_tim(const uint16_t clut[16], const uint8_t px[256]);

/* The placeholder: up to two initials of name (its first two words, else its first two letters; content_glyph5x7) in
 * white on a framed tile whose colour comes from the whole name, so names with the same initials still differ. */
std::vector<uint8_t> content_icon_placeholder(const std::string& name);

/* The glyph set written in code (no game data): rows top down, bit 4 the left pixel, for A-Z and 0-9; nullptr for any
 * other character. The page button's label and the placeholder's initials share it. */
const uint8_t* content_glyph5x7(char c);

/* The player's disc art as chart icons, by chart species (GAME.md 16.4): 1-112 the colour bracket portraits of
 * \STDDAT\STDTIM.BIN (frame 0 of the type's cell, with its STD_DIGIMON_SPRITE_CLUT row), 114 (the Expanded Roster's
 * Machinedramon) the versus portrait of \STDDAT\16TAISEN.TIM's cell 63. A cell with no pixels is no art. The files are
 * found in stock.files and read through read. With cache_dir, the icons are kept in
 * <cache_dir>/chart-icons-<hash>.bin, hash an FNV-1a of the four source files' bytes (the art's own disc identity),
 * and read from there when it is there and whole (the decode is skipped, never the reads); nothing is written past
 * the cache file. *note says which ("built", "cached", or why there is no art). */
std::map<int, std::vector<uint8_t>> content_disc_art(ContentSectorReader read, void* ctx, const StockCatalog& stock,
                                                     const std::string& cache_dir, std::string* note);

/* Whether content_disc_art is expected to give species art, without building it (Ruling R17): the species is in
 * GAME.md 16.4's range (1-112 from STDTIM.BIN and STD_REL.BIN, 114 from 16TAISEN.TIM and VS_REL.BIN) and those files
 * are on the disc (stock.files). Every one of them has art on the stock disc; should one not, its box draws the
 * placeholder. The layout and the mod report ask this; only a draw that needs the image builds the art. */
bool content_disc_art_expected(const StockCatalog& stock, int species);

/* What content_icon_build reads besides the box: the registry, the packs folder (a File icon's path is relative to
 * it) and the disc art by species. */
struct ContentIconSources {
    const ContentRegistry* reg;
    std::string packs_dir;
    const std::map<int, std::vector<uint8_t>>* disc_art;
};

/* The 16x16 4-bit TIM of a box (spec section 1's order, as content_chart_layout picked it): File the pack's file
 * (refused by the loader unless content_icon_problem passes; its head read again here through content_icon_file_head,
 * and a file that no longer passes is the placeholder), DiscArt the species' disc art, Placeholder the Digimon's name. False for Stock: the game draws
 * it from its own sheet. */
bool content_icon_build(const ChartBox& b, const ContentIconSources& src, std::vector<uint8_t>* tim16);
