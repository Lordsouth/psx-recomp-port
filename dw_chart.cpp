/* dw_chart.cpp -- the evolution chart as native C (Part 2: docs/superpowers/specs/2026-11-24-chart-and-move-pages-design.md
 * section 1; docs/GAME.md 16).
 *
 * WHAT THIS IS. Function overrides under dw.content (so always on with dw.core, never under 1.5) for the stock chart's
 * renderEvoChartView, renderEvoChartDetail and tickPlayerMenu (src/main/game_menu.c:3365, :3450, :1860). Each draws
 * through the game's own 2D routines, called as guest functions, so every renderer, widescreen and Smooth 60 FPS show
 * it as they show the stock screen. dw.core leaves the three bodies unpatched (gen_content_core.py EXCLUDE); a declined
 * call, which happens only when dw.content is inert this session, runs the stock bodies on the stock tables.
 *
 * PAGE 1 IS THE STOCK CHART, call for call: the same 62 icon and frame draws over EVO_CHART_BOXES (the 62nd row lies
 * past the 61-row table and lands off screen; it is drawn, as stock draws it, and is no box: Ruling R8), the same
 * bands, strings and cursor, so with no packs and the roster off the frames are the stock ones
 * (tools/verify_chart.py parity). A hidden stock Digimon leaves its frame empty and is not selectable.
 *
 * PAGES 2+ come from content_chart_layout (the roster's species when it is on, 62-65 once raised when it is off, then
 * pack Digimon), drawn the way 1.5 draws its pages (GAME.md 16.2): a band per level, columns 24 px apart in a band and
 * 37 px between bands, rows 19 px apart, the bands centred. The raised rule is stock's (Ruling R5): an unraised Digimon
 * is an empty frame and opens nothing.
 *
 * ICONS (Task 5; Ruling R14): dw_chart_draw_icon is the one place a chart icon is drawn, on every page and in the detail
 * box. A stock chart icon is drawn the stock way, from the game's own sheet. Any other source (a pack's icon file, art
 * cut from the player's disc, the placeholder; content_icons.h) is a 16x16 4-bit TIM built the first time its box is
 * drawn (so the disc art is cut, and cached, only when a chart draw needs it: Ruling R17); each draw writes it, pixels
 * and CLUT, into its own slot of an icon block in VRAM with psx_mod_vram_write and draws it with the game's
 * renderRectPolyFT4, so the GPU draws it like the stock icons. The block is x 576-639, y 256-375: 96 slots
 * of 16x16 (16 a row) at y 256-351, then their 96 CLUTs (4 a row) at y 352-375. It lies inside the Card tab's card
 * image (every CARD.ALL TIM loads at 576, 256, 75 x 180 halfwords, game_menu.c:2380-2390), so it is the player menu's
 * own scratch: the stock game writes over it from this same menu and nothing outside the menu keeps data there
 * (docs/INTERNALS.md 3.6 has the proof). Slots: a box's is column * 9 + row (at most 80), the detail box's 81-92, so
 * no two icons of one frame share one. Nothing is cached as "uploaded": each frame writes what it draws, so a savestate,
 * a card image or a page turn is put right by the next frame. A selected box blinks as stock does (Ruling R18): on
 * the frames stock shows the icon's second frame (shift, u + 16), a non-stock icon, which has one frame, is drawn
 * from its rows 1-15 one pixel higher, a hop inside its box.
 *
 * THE PAGE BUTTON (Ruling R6), only when there is a page 2: "GO TO" over "PAGE n" under the Baby column, its 38x20
 * cursor frame at (22, 199). Down past column 0's last box reaches it (cursor row 8, as 1.5); X turns forward and wraps;
 * Left and Right turn back and forward; Up returns to column 0's last box. Its two lines are drawn in a 5x7 glyph set
 * written here (no game data), put into the game's text area and drawn with the game's renderString.
 *
 * THE DETAIL BOX reads the selected Digimon's evolutions by key: its stock-format path row (the arena's, which carries
 * the roster's wiring), then the registry's edges (packs adding to stock Digimon included), with hidden Digimon left
 * out. With nothing added and nothing hidden the row is drawn slot for slot as stock draws it, holes and quirks
 * included. Otherwise the lists are compacted and centred on the stock slots, and when there are more than the stock 5
 * "from" or 6 "into" places the box pages with the same page control (X, Left, Right). A species whose own "from" row
 * is empty (the roster's) lists the rows whose "into" names it.
 *
 * STATE in guest memory only (the arena's CHART_STATE, gen_content_core.py): the page and the detail box's page; the
 * cursor is the game's own CHART_SELECTED_COLUMN/ROW. Savestates, rewind and netplay carry both. The host keeps a
 * layout cache derived only from the immutable registry and guest values (the registry hash, the roster, the raised
 * flags of 62-65), so a restored state redraws the same.
 *
 * tickPlayerMenu is replaced whole: its tab, Medal and Card branches are the decomp's, verbatim. Leaving with
 * Triangle stores the immediate of the guest's own instruction at 0x800B95A4 (stock `addiu v0, zero, 6`; Save
 * Anywhere patches it to 4, freeing 6 for its save machine), so the replacement applies that guarded patch by
 * reading it, which is what check_mod_collisions.py's ALLOW entry for this override and dw.vanilla.qol requires
 * (Ruling R15, amended). The chart branch is rewritten for pages.
 *
 * CYCLES. The guest calls charge their own; the override bodies are credited as free (FO_CREDIT_SELF).
 * ponytail: the body's own loop and lookups are uncharged, a few hundred stock instructions a frame; measure the stock
 * bodies' cost (func_override.h) if timing parity of the menu ever matters. */
#include "content/content_chart.h"
#include "content/content_icons.h"
#include "content/content_registry.h"
#include "content/dw_content_layout.inc"

#include "cpu_state.h"
#include "dw_evolution.h"
#include "mod_plugins.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

extern "C" int dw_roster_active(void);  /* dw_roster.c */
int dw_content_key_raised(const std::string& key);  /* dw_content.cpp (content_saves.h) */
const ContentRegistry* dw_content_registry();
int dw_content_key_value(const std::string& key);
bool dw_content_pack_info(const std::string& key, uint8_t name[21], int* level);
const std::map<int, std::vector<uint8_t>>& dw_content_disc_art();  /* dw_content.cpp */
bool dw_content_has_disc_art(int species);
const std::string& dw_content_packs_dir();

/* The three replaced functions (#defines: gen_content_core.hooked_functions reads them). */
#define FN_VIEW 0x800BD940u    /* renderEvoChartView */
#define FN_DETAIL 0x800BA930u  /* renderEvoChartDetail */
#define FN_TICK 0x800B94D4u    /* tickPlayerMenu */
/* tickPlayerMenu's `addiu v0, zero, 6` before its TRIANGLE_MENU_STATE store on Triangle (game_menu.c:1895). Save
 * Anywhere's guarded patch rewrites the immediate to 4 (gen_save_anywhere.py); the replacement reads the word and
 * stores whatever immediate is there, so the patch keeps its effect with the override armed (Ruling R15, amended). */
#define TRI_EXIT_STORE 0x800B95A4u

namespace {
/* ---- the game (USA executable; decomp config/us/symbols.txt) ------------------------------------------------- */
constexpr uint32_t RENDER_RECT = 0x800B8928u, UI_BOX_FREE = 0x800BA1D4u, LOAD_CARD = 0x800BB500u,
                   RENDER_CARD = 0x800BB524u, RENDER_CARD_COUNT = 0x800BB5A0u, RENDER_INSET = 0x800BE734u,
                   RENDER_BORDER = 0x800BE990u, CHART_STRINGS = 0x800C0718u, CREATE_BOX = 0x800C3014u,
                   REMOVE_BOX = 0x800C31FCu, PLAY_SOUND = 0x800C6374u, MEDAL_TEXTURE = 0x800E24A4u,
                   LINE3 = 0x800E3D14u, LINE2 = 0x800E3E7Cu, RENDER_STRING = 0x800E5B50u, KEY_DOWN = 0x800FC054u,
                   HAS_MEDAL = 0x800FF85Cu, CARD_AMOUNT = 0x801067ECu, CLEAR_TEXT = 0x8010CBC4u,
                   DRAW_STRING = 0x8010CF24u;
constexpr uint32_t TRI = 0x80134D30u, MENU = 0x80134D34u, SUB = 0x80134D35u, PLAYER = 0x80134D37u,
                   SEL_MEDAL = 0x80134D3Cu, MEDAL_IDX = 0x80134D3Du, SEL_CARD = 0x80134D3Eu, SEL = 0x80134D40u,
                   COL = 0x80134D42u, ROW = 0x80134D44u, D46 = 0x80134D46u, D48 = 0x80134D48u,
                   POLLED = 0x80134EE4u, CHANGED = 0x80134EECu, PLAYTIME = 0x80134F00u, COLORCODE = 0x8013465Cu,
                   TAMER_ON_SCREEN = 0x801557A1u, PARTNER_ON_SCREEN = 0x801557DDu;  /* entity.isOnScreen */
constexpr uint32_t BOXES = 0x80124544u, VIEW_CLUTS = 0x80123E1Cu, DETAIL_CLUTS = 0x80123E6Cu,
                   FROM_LINES_EVEN = 0x80124944u, FROM_LINES_ODD = 0x80124984u, TO_LINES_EVEN = 0x801249D4u,
                   TO_LINES_ODD = 0x80124A34u, TO_COLORS = 0x80124A84u, FROM_SPR_EVEN = 0x80124AA8u,
                   FROM_SPR_ODD = 0x80124AC8u, TO_SPR_EVEN = 0x80124AF0u, TO_SPR_ODD = 0x80124B20u,
                   INSETS = 0x80124B48u, NAME_AREA = 0x80134310u;
constexpr int CONFIRM = 0x40, CANCEL = 0x10;
constexpr uint32_t LEFT = 0x8000, RIGHT = 0x2000, UP = 0x1000, DOWN = 0x4000;
constexpr int STOCK_LOOP = 0x3E;  /* the stock loops' 62 boxes over the 61-row table */
constexpr int BUTTON_ROW = 8;     /* the page button's cursor row (GAME.md 16.2) */
constexpr int DETAIL_SHADOW = 0x87;  /* the stock detail box calls renderString with 8 arguments: its 9th (hasShadow)
                                      * is the outgoing slot the last renderBorderBox left, b = 0x87 */
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t ST = A + CONTENT_OFF_CHART_STATE;  /* u16 page, u16 detail page, +8: a name for drawString */
constexpr uint32_t ST_PAGE = ST, ST_DPAGE = ST + 2, ST_NAME = ST + 8;
/* No caps (Ruling R16): every Digimon a launch can load, stock and roster rows included, one a box, cannot make more
 * pages than a u16 holds, on the chart (8 boxes or more a column, 9 columns a page) or in a detail box (5 a page). */
constexpr uint32_t MAX_DIGIMON = (uint32_t)CONTENT_LAUNCH_MAX_PACKS * CONTENT_PACK_MAX_FOLDERS + CONTENT_N_ROWS;
static_assert(MAX_DIGIMON / 5 + 1 <= 0xFFFF, "a page number fits CHART_STATE's u16");
constexpr uint32_t DDATA = A + CONTENT_OFF_DIGIMON_DATA, PATHS = A + CONTENT_OFF_EVO_PATHS_STOCK;
constexpr uint32_t TEXT_VRAM_X = 704, TEXT_VRAM_Y = 256;  /* the text area, 4-bit (src/main/font.c:17-18) */
constexpr int LABEL_FIT = 34;  /* the text's width inside the 38 px frame, 2 px a side */
constexpr int LABEL_W = 40, LABEL_H = 15, LABEL_U = 192, LABEL_V_CHART = 176, LABEL_V_DETAIL = 192;
constexpr int BUTTON_X = 22, BUTTON_Y = 199, DETAIL_BUTTON_X = 254;  /* 1.5's frame; the detail box's, bottom right */
/* The icon block (ICONS above): slots of 16x16 4-bit pixels, then a CLUT row each. */
constexpr uint32_t ICON_X = 576, ICON_Y = 256, ICON_CLUT_Y = ICON_Y + 96;
constexpr int ICON_SLOTS = 96, ICON_TPAGE = 0x19;  /* GetTPage(0, 0, 576, 256): 4-bit */
constexpr int SLOT_DETAIL = CHART_PAGE_COLUMNS * 9;  /* 81: a box's slot is column * 9 + row (rows 0-8) */
static_assert(SLOT_DETAIL + 1 + 5 + 6 <= ICON_SLOTS, "the detail box's 12 icons fit after the page's");

int8_t rd8(uint32_t a) { return (int8_t)psx_mod_read_byte(a); }
int16_t rd16(uint32_t a) { return (int16_t)psx_mod_read_half(a); }
void wr8(uint32_t a, int v) { psx_mod_write_byte(a, (uint8_t)v); }
void wr16(uint32_t a, int v) { psx_mod_write_half(a, (uint16_t)v); }

/* Guest calls from an override: arguments 5+ go in the outgoing area at 0x10($sp) below the caller's stack, as the
 * game's own calls pass them; 0x100 bytes above that hold the RECTs and strings a call points at. */
struct Guest {
    CPUState* cpu;
    uint32_t sp, scratch, ra;
    explicit Guest(CPUState* c) : cpu(c), sp(c->gpr[29]), scratch((c->gpr[29] - 0x100u) & ~7u), ra(c->gpr[31]) {}
    ~Guest() { cpu->gpr[29] = sp; }
    uint32_t call(uint32_t fn, std::initializer_list<int32_t> args) {
        int32_t a[12] = {0};
        int n = 0;
        for (int32_t v : args) a[n++] = v;
        const uint32_t frame = scratch - 0x40u;
        for (int i = 4; i < n; ++i) psx_mod_write_word(frame + 0x10u + 4u * (uint32_t)(i - 4), (uint32_t)a[i]);
        cpu->gpr[29] = frame;
        const uint32_t v = psx_mod_call_guest(cpu, fn, ra, (uint32_t)a[0], (uint32_t)a[1], (uint32_t)a[2], (uint32_t)a[3]);
        cpu->gpr[29] = sp;
        return v;
    }
    /* A RECT at scratch + slot * 8. */
    uint32_t rect(int slot, int x, int y, int w, int h) {
        const uint32_t r = scratch + 8u * (uint32_t)slot;
        wr16(r, x), wr16(r + 2, y), wr16(r + 4, w), wr16(r + 6, h);
        return r;
    }
    bool key(int mask) { return call(KEY_DOWN, {mask}) != 0; }
    void sound(int id) { call(PLAY_SOUND, {0, id}); }
    void rect_ft4(int x, int y, int w, int h, int u, int v, int tpage, int clut, int z) {
        call(RENDER_RECT, {(int16_t)x, (int16_t)y, (uint8_t)w, (uint8_t)h, (uint8_t)u, (uint8_t)v, (int16_t)tpage,
                           (int16_t)clut, z, 0});
    }
    void border(int x, int y, int w, int h, int32_t c1, int32_t c2, int r, int g, int b, int z) {
        call(RENDER_BORDER, {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h, c1, c2, (uint8_t)r, (uint8_t)g, (uint8_t)b, z});
    }
    void string(int color, int x, int y, int w, int h, int u, int v, int z, int shadow) {
        call(RENDER_STRING, {color, x, y, w, h, u, v, z, shadow});
    }
};

int cursor_x(int column) {  /* game_menu.c:1969-1986: the stock cursor x of a page-1 column */
    return column < 3 ? column * 0x25 + 0x1C : column < 7 ? (column - 3) * 0x18 + 0x8B : (column - 7) * 0x18 + 0xF8;
}

/* ---- the layout --------------------------------------------------------------------------------------------- */
struct Box {
    std::string key;
    int page, column, row, level;
    ChartIcon icon;
    int icon_species;  /* Stock: the stock species whose chart icon it draws */
    int species;       /* the key's stock id, -1 for a pack Digimon */
    int x;             /* pages 2+: the icon's screen x (page 1: EVO_CHART_BOXES) */
    std::string icon_ref;      /* ChartBox's */
    mutable bool tim_built = false;
    mutable std::vector<uint8_t> tim;  /* not Stock: its 16x16 icon, built at its first draw (icon_tim) */
};
struct Band { int level, first, columns, x, w; };
struct Layout {
    uint64_t sig = ~0ull;
    std::vector<Box> boxes;
    int pages = 1;
    std::vector<std::vector<Band>> bands;  /* by page; page 0 is stock's and has none here */
    std::map<std::string, int> at;          /* key -> index in boxes */
    bool hidden0[STOCK_LOOP + 1] = {};      /* stock 1-62 hidden by a pack */
    std::set<std::string> hidden;           /* every hidden Digimon key */
    const Box* box0[STOCK_LOOP + 1] = {};   /* stock 1-61's page-1 box, when it has one (not hidden) */
    std::map<std::string, std::vector<std::string>> into_x, from_x;  /* the registry's edges, by key */
    std::vector<std::string> names;         /* stock names by id ("" past the catalog) */
    int path_rows = 0;                      /* the stock-format path rows that hold paths: the stock table's 62, or
                                             * with the roster on all 128 (it clears past 62 and wires its own); the
                                             * fill copies 128 from the stock address, so rows 63+ are other bytes */
};

const std::string STOCK_DIGIMON = "stock:digimon/";

int stock_of(const Layout& l, const std::string& key) {
    if (key.compare(0, STOCK_DIGIMON.size(), STOCK_DIGIMON)) return -1;
    const auto it = std::find(l.names.begin(), l.names.end(), key.substr(STOCK_DIGIMON.size()));
    return it == l.names.end() ? -1 : (int)(it - l.names.begin());
}

std::string key_of(const Layout& l, int id) {
    return id >= 0 && (size_t)id < l.names.size() && !l.names[id].empty() ? STOCK_DIGIMON + l.names[id] : "";
}

uint64_t signature() {
    uint64_t h = 0;
    for (uint32_t i = 0; i < 8; ++i) h = h << 8 | psx_mod_read_byte(A + CONTENT_OFF_REGISTRY_HASH + i);
    h ^= (uint64_t)(dw_roster_active() != 0);
    for (uint32_t s = 62; s <= 65; ++s) h ^= (uint64_t)(dw_species_raised(s) != 0) << (s - 60);
    return h;
}

void build(const ContentRegistry& reg, Layout* l) {
    l->names = reg.stock.digimon;
    const bool roster = dw_roster_active() != 0;
    l->path_rows = roster ? (int)CONTENT_ROWS_EVO_PATHS_STOCK : STOCK_LOOP;
    const std::vector<ChartBox> boxes = content_chart_layout(
        reg, {roster, [](const std::string& k) { return dw_content_key_raised(k) != 0; }, dw_content_has_disc_art});
    l->boxes.clear();
    l->at.clear();
    l->pages = 1;
    for (const ChartBox& b : boxes) {
        Box x{b.key, b.page, b.column, b.row, b.level, b.icon, -1, stock_of(*l, b.key), 0, b.icon_ref};
        if (b.icon == ChartIcon::Stock) x.icon_species = stock_of(*l, STOCK_DIGIMON + b.icon_ref.substr(14));
        l->at[b.key] = (int)l->boxes.size();
        l->boxes.push_back(x);
        l->pages = std::max(l->pages, b.page + 1);
    }
    /* Pages 2+ (GAME.md 16.2): a band per run of columns of one level, 24 px a column and 10 more, 3 px between bands,
     * centred; a column's first frame 6 px into its band, the icon 3 px into the frame. */
    l->bands.assign((size_t)l->pages, {});
    for (int p = 1; p < l->pages; ++p) {
        int level[CHART_PAGE_COLUMNS] = {0};
        for (const Box& b : l->boxes)
            if (b.page == p) level[b.column] = b.level;
        std::vector<Band>& bands = l->bands[(size_t)p];
        for (int c = 0; c < CHART_PAGE_COLUMNS && level[c]; ++c)
            if (bands.empty() || bands.back().level != level[c]) bands.push_back({level[c], c, 1, 0, 0});
            else ++bands.back().columns;
        int w = -3;
        for (Band& b : bands) b.w = 24 * b.columns + 10, w += b.w + 3;
        int x = (320 - w) / 2 - 1;
        for (Band& b : bands) b.x = x, x += b.w + 3;
        for (Box& b : l->boxes)
            if (b.page == p)
                for (const Band& band : bands)
                    if (b.column >= band.first && b.column < band.first + band.columns)
                        b.x = band.x + 9 + 24 * (b.column - band.first);
    }
    l->hidden.clear();
    l->into_x.clear();
    l->from_x.clear();
    for (const auto& [key, e] : reg.entries) {
        if (std::strcmp(e.type->type, "digimon")) continue;
        if (content_chart_hidden(reg, key)) l->hidden.insert(key);
        const ContentFields f = content_fields(e);
        if (const ContentValue* from = content_field(f, "evolution.from"))
            for (const auto& s : from->as_array()) {
                l->into_x[s.as_string().str].push_back(key);
                l->from_x[key].push_back(s.as_string().str);
            }
        if (const ContentValue* into = content_field(f, "evolution.into"))
            for (const auto& t : into->as_array()) {
                l->into_x[key].push_back(t.as_string().str);
                l->from_x[t.as_string().str].push_back(key);
            }
    }
    for (int s = 1; s <= STOCK_LOOP; ++s) {
        l->hidden0[s] = l->hidden.count(key_of(*l, s)) > 0;
        const auto it = l->at.find(key_of(*l, s));
        l->box0[s] = it != l->at.end() && l->boxes[(size_t)it->second].page == 0 ? &l->boxes[(size_t)it->second] : nullptr;
    }
    for (auto* m : {&l->into_x, &l->from_x})
        for (auto& [k, v] : *m) {
            std::sort(v.begin(), v.end());
            v.erase(std::unique(v.begin(), v.end()), v.end());
        }
}

/* The emulation thread's layout: rebuilt when the registry, the roster or the raised flags it reads change. */
Layout g_layout;
const Layout* layout() {
    const ContentRegistry* reg = dw_content_registry();
    if (!reg) return nullptr;
    const uint64_t sig = signature();
    if (sig != g_layout.sig) {
        build(*reg, &g_layout);
        g_layout.sig = sig;
    }
    return &g_layout;
}

int page_of(const Layout& l) {
    const int p = psx_mod_read_half(ST_PAGE);
    return p < l.pages ? p : 0;
}

const Box* box_at(const Layout& l, int page, int column, int row) {
    for (const Box& b : l.boxes)
        if (b.page == page && b.column == column && b.row == row) return &b;
    return nullptr;
}

int rows_in(const Layout& l, int page, int column) {
    int n = 0;
    for (const Box& b : l.boxes) n += b.page == page && b.column == column;
    return n;
}

int columns_on(const Layout& l, int page) {
    int n = 0;
    for (const Box& b : l.boxes)
        if (b.page == page) n = std::max(n, b.column + 1);
    return n;
}

bool hidden(const Layout& l, const std::string& key) { return l.hidden.count(key) > 0; }

bool raised_key(const Layout& l, const std::string& key) {
    if (hidden(l, key)) return false;
    const int s = stock_of(l, key);
    return s >= 0 ? dw_species_raised((uint32_t)s) == 1 : dw_content_key_raised(key) == 1;
}

/* The box under the cursor: page 1's stock lookup (game_menu.c:1966-1980; the 62nd row is no box, Ruling R8) or the
 * layout's. Its key is "" for no box. */
std::string cursor_key(const Layout& l, int page, int* stock_id) {
    const int col = rd16(COL), row = rd16(ROW);
    *stock_id = -1;
    if (page == 0) {
        for (int i = 0; i < CHART_STOCK_BOXES; ++i)
            if (cursor_x(col) + 2 == rd16(BOXES + 8u * (uint32_t)i) && row * 0x13 + 0x2B == rd16(BOXES + 8u * (uint32_t)i + 2))
                return l.hidden0[i + 1] ? "" : (*stock_id = i + 1, key_of(l, i + 1));  /* hidden: an empty box */
        return "";
    }
    const Box* b = box_at(l, page, col, row);
    return b ? b->key : "";
}

/* ---- drawing -------------------------------------------------------------------------------------------------- */
/* A box's icon TIM, built at its first draw (emulation thread): only a DiscArt box asks for the disc art, which is cut
 * and cached then (Ruling R17). No exception leaves the override (a file or disc read that runs out of memory, say):
 * the box draws the placeholder, and with that failing too, nothing. */
const std::vector<uint8_t>& icon_tim(const Box& b) {
    const ContentRegistry* reg = dw_content_registry();
    if (!b.tim_built && b.icon != ChartIcon::Stock && reg) {
        b.tim_built = true;
        try {
            content_icon_build({b.key, b.page, b.column, b.row, b.level, b.icon, b.icon_ref},
                               {reg, dw_content_packs_dir(),
                                b.icon == ChartIcon::DiscArt ? &dw_content_disc_art() : nullptr},
                               &b.tim);
        } catch (...) {
            try {
                b.tim.clear();
                content_icon_build({b.key, b.page, b.column, b.row, b.level, ChartIcon::Placeholder, ""},
                                   {reg, "", nullptr}, &b.tim);
            } catch (...) {
                b.tim.clear();
            }
        }
    }
    return b.tim;
}

/* The one place a chart icon is drawn (Ruling R14; ICONS above). (x, y) is the 16x16 icon's top left as
 * renderRectPolyFT4 takes it (centred coordinates), shift the stock blink (u + 16), cluts the stock icon CLUT table.
 * Any other source draws tim from icon slot `slot`. */
void dw_chart_draw_icon(Guest& g, ChartIcon icon, int icon_species, const std::vector<uint8_t>& tim, int slot, int x,
                        int y, int shift, uint32_t cluts, int z) {
    if (icon == ChartIcon::Stock && icon_species >= 1 && icon_species <= CHART_STOCK_ICONS) {
        const uint32_t row = BOXES + 8u * (uint32_t)(icon_species - 1);
        g.rect_ft4(x, y, 16, 16, shift + psx_mod_read_byte(row + 4), psx_mod_read_byte(row + 5), 0x18,
                   rd16(cluts + 2u * psx_mod_read_byte(row + 6)), z);
        return;
    }
    if (tim.size() < CONTENT_ICON_TIM_SIZE || slot < 0 || slot >= ICON_SLOTS) return;
    uint16_t px[64], clut[16];
    for (int i = 0; i < 64; ++i) px[i] = (uint16_t)(tim[64 + 2 * i] | tim[65 + 2 * i] << 8);
    for (int i = 0; i < 16; ++i) clut[i] = (uint16_t)(tim[20 + 2 * i] | tim[21 + 2 * i] << 8);
    const uint32_t cx = ICON_X + (uint32_t)(slot % 4) * 16, cy = ICON_CLUT_Y + (uint32_t)(slot / 4);
    psx_mod_vram_write(ICON_X + (uint32_t)(slot % 16) * 4, ICON_Y + (uint32_t)(slot / 16) * 16, 4, 16, px);
    psx_mod_vram_write(cx, cy, 16, 1, clut);
    const int hop = shift ? 1 : 0;  /* stock's blink frame (Ruling R18): rows 1-15, one pixel higher */
    g.rect_ft4(x, y, 16, 16 - hop, slot % 16 * 16, slot / 16 * 16 + hop, ICON_TPAGE, (int)(cy << 6 | cx >> 4), z);
}

/* The page button's glyphs: the 5x7 set written in code that the placeholder icons share (content_icons.h). */
const uint8_t* glyph(char c) { return content_glyph5x7(c); }

/* "GO TO" over "PAGE n" in the text area at (LABEL_U, v), drawn with renderString; the frame is the cursor's texture
 * stretched over 38 px as two halves. (fx, fy): the frame's top left on screen. */
void page_button(Guest& g, int fx, int fy, int target_page, int v, bool frame, int z) {
    uint8_t px[LABEL_H][LABEL_W] = {};
    const int ink = (psx_mod_read_byte(COLORCODE) & 15) ? (psx_mod_read_byte(COLORCODE) & 15) : 1;
    /* The second line shortens until it fits inside the frame, never clipped (Ruling R16): "PAGE n", "PG n", then
     * the number alone (5 digits, a u16's widest, take 29 px). */
    const auto width = [](const std::string& t) {
        int w = 0;
        for (char c : t) w += glyph(c) ? 6 : 3;
        return w - 1;
    };
    const std::string n = std::to_string(target_page);
    std::string second = "PAGE " + n;
    if (width(second) > LABEL_FIT) second = "PG " + n;
    if (width(second) > LABEL_FIT) second = n;
    const std::string lines[2] = {"GO TO", second};
    for (int l = 0; l < 2; ++l) {
        int x = 0;
        for (char c : lines[l]) {
            const uint8_t* r = glyph(c);
            if (!r) {
                x += 3;  /* a space */
                continue;
            }
            for (int y = 0; y < 7; ++y)
                for (int b = 0; b < 5; ++b)
                    if (r[y] >> (4 - b) & 1 && x + b < LABEL_W) px[l * 8 + y][x + b] = (uint8_t)ink;
            x += 6;
        }
    }
    uint16_t words[LABEL_H * LABEL_W / 4];
    for (int y = 0; y < LABEL_H; ++y)
        for (int w = 0; w < LABEL_W / 4; ++w)
            words[y * (LABEL_W / 4) + w] = (uint16_t)(px[y][4 * w] | px[y][4 * w + 1] << 4 | px[y][4 * w + 2] << 8 |
                                                      px[y][4 * w + 3] << 12);
    psx_mod_vram_write(TEXT_VRAM_X + LABEL_U / 4, TEXT_VRAM_Y + (uint32_t)v, LABEL_W / 4, LABEL_H, words);
    if (frame) {  /* the 24x20 cursor texture's left 21 px, then its right 19 */
        g.rect_ft4(fx - 1 - 0xA0, fy - 0x78, 21, 0x14, 0, 0xE8, 0x18, 0x7DC7, z);
        g.rect_ft4(fx + 20 - 0xA0, fy - 0x78, 19, 0x14, 5, 0xE8, 0x18, 0x7DC7, z);
    }
    g.string(0, fx + 2 - 0xA0, fy + 2 - 0x78, LABEL_W, LABEL_H, LABEL_U, v, z, 1);
}

void stock_hints(Guest& g) {  /* game_menu.c:3432-3442 (US) */
    g.string(0xF, -0x1A, 0x54, 0xC, 0xC, 0, 0xC, 5, 1);
    g.string(0, -0xE, 0x54, 0x3C, 0xC, 0xC, 0xC, 5, 1);
    g.string(7, 0x3A, 0x54, 0xC, 0xC, 0x48, 0xC, 5, 1);
    g.string(0, 0x46, 0x54, 0x3C, 0xC, 0x54, 0xC, 5, 1);
}

/* The level bands' renderBorderBox colours (game_menu.c:3416-3425), by level 1-5. */
const int32_t BAND[6][5] = {{0}, {0xAAA0C8, 0x5A3C8C, 0xA5, 0x5A, 0x73}, {0xA078A5, 0x46144B, 0x6E, 0x2D, 0x5A},
                            {0xC88250, 0x5F370A, 0xF, 0x50, 0x82},   {0x6EAF5A, 0x285A00, 0, 0x87, 0x41},
                            {0x6996D2, 0x1E4178, 0xAF, 0x64, 0x2D}};

void draw_page0(Guest& g, const Layout& l, int ms) {
    const int sel = rd16(SEL);
    for (int i = 0; i < STOCK_LOOP; ++i) {
        const int s = i + 1;
        if (!l.hidden0[s] && dw_species_raised((uint32_t)s)) {
            const uint32_t row = BOXES + 8u * (uint32_t)i;
            const int shift = s == sel && ms > 1 && psx_mod_read_half(PLAYTIME) % 10 < 5 ? 0x10 : 0;
            const Box* b = s <= CHART_STOCK_BOXES ? l.box0[s] : nullptr;
            if (b && !(b->icon == ChartIcon::Stock && b->icon_species == s))  /* a pack chose another icon */
                dw_chart_draw_icon(g, b->icon, b->icon_species, icon_tim(*b), b->column * 9 + b->row, rd16(row) - 0xA0,
                                   rd16(row + 2) - 0x78, shift, VIEW_CLUTS, 5);
            else  /* its own stock icon, the stock call (the 62nd row's off-screen draw included) */
                g.rect_ft4(rd16(row) - 0xA0, rd16(row + 2) - 0x78, 16, 16, shift + psx_mod_read_byte(row + 4),
                           psx_mod_read_byte(row + 5), 0x18, rd16(VIEW_CLUTS + 2u * psx_mod_read_byte(row + 6)), 5);
        }
    }
    for (int i = 0; i < STOCK_LOOP; ++i)
        g.border(rd16(BOXES + 8u * (uint32_t)i) - 1, rd16(BOXES + 8u * (uint32_t)i + 2) - 1, 0x12, 0x12, 0xBEBEBE,
                 0x3C3C3C, 0x87, 0x87, 0x87, 5);
    static const int B[5][4] = {{0x15, 0x27, 0x22, 0x9F}, {0x3A, 0x27, 0x22, 0x9F}, {0x5F, 0x27, 0x22, 0xB0},
                                {0x84, 0x27, 0x6A, 0x9F}, {0xF1, 0x27, 0x38, 0x9F}};
    for (int b = 0; b < 5; ++b)
        g.border(B[b][0], B[b][1], B[b][2], B[b][3], BAND[b + 1][0], BAND[b + 1][1], BAND[b + 1][2], BAND[b + 1][3],
                 BAND[b + 1][4], 5);
    stock_hints(g);
}

void draw_pageN(Guest& g, const Layout& l, int page, int ms) {
    const int col = rd16(COL), row = rd16(ROW);
    const bool blink = ms > 1 && psx_mod_read_half(PLAYTIME) % 10 < 5;
    for (const Box& b : l.boxes)
        if (b.page == page && raised_key(l, b.key))
            dw_chart_draw_icon(g, b.icon, b.icon_species, icon_tim(b), b.column * 9 + b.row, b.x - 0xA0,
                               0x2B + 0x13 * b.row - 0x78, blink && b.column == col && b.row == row ? 0x10 : 0,
                               VIEW_CLUTS, 5);
    for (const Box& b : l.boxes)
        if (b.page == page)
            g.border(b.x - 1, 0x2B + 0x13 * b.row - 1, 0x12, 0x12, 0xBEBEBE, 0x3C3C3C, 0x87, 0x87, 0x87, 5);
    bool hint = true;
    for (const Band& b : l.bands[(size_t)page]) {
        const int h = b.level == 3 ? 0xB0 : 0x9F;
        g.border(b.x, 0x27, b.w, h, BAND[b.level][0], BAND[b.level][1], BAND[b.level][2], BAND[b.level][3],
                 BAND[b.level][4], 5);
        if (b.level == 3 && b.x < 0xA0 + 0x46 + 0x3C && b.x + b.w > 0xA0 - 0x1A) hint = false;  /* 1.5 hides it too */
    }
    if (hint) stock_hints(g);
}

int ov_view(CPUState* cpu) {
    const Layout* lp = layout();
    if (!lp) return 0;
    const Layout& l = *lp;
    psx_mod_counter_add("content.chart.view", 1);
    Guest g(cpu);
    const int ms = rd8(MENU);
    const int page = page_of(l);
    const bool on_button = l.pages > 1 && rd16(COL) == 0 && rd16(ROW) == BUTTON_ROW;
    switch (ms) {
    case 0:
        if (rd8(SUB) == 0) wr16(ST_PAGE, 0);  /* where drawEvoChartStrings puts the cursor at (0, 0): a new visit */
        if ((int32_t)g.call(CHART_STRINGS, {0}) == 1) wr8(MENU, 1);
        break;
    case 2:
    case 3:
    case 4:
        if (!on_button) {
            int x = cursor_x(rd16(COL));
            if (page > 0) {
                const Box* b = box_at(l, page, rd16(COL), rd16(ROW));
                x = b ? b->x - 2 : -0x100;
            }
            g.rect_ft4(x - 0xA2, rd16(ROW) * 0x13 - 0x4E, 0x18, 0x14, 0, 0xE8, 0x18, 0x7DC7, 5);
        }
        /* fall through */
    case 1:
        if (l.pages > 1) page_button(g, BUTTON_X, BUTTON_Y, (page + 1) % l.pages + 1, LABEL_V_CHART, ms >= 2 && on_button, 5);
        if (page == 0) draw_page0(g, l, ms);
        else draw_pageN(g, l, page, ms);
        break;
    }
    return 1;
}

/* ---- the detail box ----------------------------------------------------------------------------------------- */
struct Detail {
    bool verbatim = true;          /* the stock row, slot for slot */
    int8_t from_slot[5], to_slot[6];
    std::vector<std::string> from, into;  /* compacted, by key */
    int pages = 1;
};

Detail detail_of(const Layout& l, const std::string& key) {
    Detail d;
    std::memset(d.from_slot, -1, sizeof d.from_slot);
    std::memset(d.to_slot, -1, sizeof d.to_slot);
    const int s = stock_of(l, key);
    const bool row = s >= 1 && s <= l.path_rows;
    if (row)
        for (uint32_t i = 0; i < 11; ++i) {
            const int8_t v = (int8_t)psx_mod_read_byte(PATHS + (uint32_t)(s - 1) * CONTENT_STRIDE_EVO_PATHS_STOCK + i);
            (i < 5 ? d.from_slot[i] : d.to_slot[i - 5]) = v;
        }
    std::vector<std::string> from, into;
    bool any_from = false;
    for (int8_t v : d.from_slot)
        if (v > 0) {
            any_from = true;
            if (hidden(l, key_of(l, v))) d.verbatim = false;
            else from.push_back(key_of(l, v));
        }
    for (int8_t v : d.to_slot)
        if (v > 0) {
            if (hidden(l, key_of(l, v))) d.verbatim = false;
            else into.push_back(key_of(l, v));
        }
    const auto add = [&](std::vector<std::string>* list, const std::string& k) {
        if (k.empty() || hidden(l, k) || std::find(list->begin(), list->end(), k) != list->end()) return;
        list->push_back(k);
        d.verbatim = false;
    };
    if (const auto it = l.from_x.find(key); it != l.from_x.end())
        for (const std::string& k : it->second) add(&from, k);
    if (const auto it = l.into_x.find(key); it != l.into_x.end())
        for (const std::string& k : it->second) add(&into, k);
    if (s >= 1 && !any_from)  /* a row with no "from" of its own (the roster's): the rows that evolve into it */
        for (int t = 1; t <= l.path_rows; ++t)
            for (uint32_t i = 5; i < 11; ++i)
                if ((int8_t)psx_mod_read_byte(PATHS + (uint32_t)(t - 1) * CONTENT_STRIDE_EVO_PATHS_STOCK + i) == s)
                    add(&from, key_of(l, t));
    d.from = from, d.into = into;
    if (!d.verbatim)
        d.pages = std::max({1, ((int)from.size() + 4) / 5, ((int)into.size() + 5) / 6});
    return d;
}

/* One Digimon's icon in the detail box, in icon slot `slot`, as its chart box draws it; one with no box (not on the
 * chart) its stock icon or the placeholder. */
void detail_icon_any(Guest& g, const Layout& l, const std::string& key, int slot, int x, int y) {
    const auto it = l.at.find(key);
    if (it != l.at.end()) {
        const Box& b = l.boxes[(size_t)it->second];
        return dw_chart_draw_icon(g, b.icon, b.icon_species, icon_tim(b), slot, x, y, 0, DETAIL_CLUTS, 4);
    }
    const int s = stock_of(l, key);
    std::vector<uint8_t> tim;
    const ContentRegistry* reg = dw_content_registry();
    if (!(s >= 1 && s <= CHART_STOCK_ICONS) && reg) {
        try {
            content_icon_build({key, 0, 0, 0, 0, ChartIcon::Placeholder, ""}, {reg, "", nullptr}, &tim);
        } catch (...) {
            tim.clear();  /* no icon rather than an exception out of the override */
        }
    }
    dw_chart_draw_icon(g, s >= 1 && s <= CHART_STOCK_ICONS ? ChartIcon::Stock : ChartIcon::Placeholder, s, tim, slot, x,
                       y, 0, DETAIL_CLUTS, 4);
}

/* A "from" or "into" item's icon: raised only. */
void detail_icon(Guest& g, const Layout& l, const std::string& key, int slot, int x, int y) {
    if (raised_key(l, key)) detail_icon_any(g, l, key, slot, x, y);
}

void line_set(Guest& g, uint32_t ln, uint32_t c1, uint32_t c2) {  /* game_menu.c:3505-3570: three strokes */
    /* Line4Points: i16 x1, x2, x3, x4, y1, y2, y3, y4 (game_menu.c:121-130) */
    const int x1 = rd16(ln), x2 = rd16(ln + 2), x3 = rd16(ln + 4), x4 = rd16(ln + 6), y1 = rd16(ln + 8), y2 = rd16(ln + 10),
              y3 = rd16(ln + 12), y4 = rd16(ln + 14);
    for (int d : {-1, 0, 1}) {
        const int32_t c = (int32_t)(d ? c2 : c1);
        g.call(LINE3, {c, x1, y1 + d, x2, y2 + d, x3, y3 + d, 4, 0});
        g.call(LINE2, {c, x3, y3 + d, x4, y4 + d, 4, 0});
    }
}

int ov_detail(CPUState* cpu) {
    const Layout* lp = layout();
    if (!lp) return 0;
    const Layout& l = *lp;
    psx_mod_counter_add("content.chart.detail", 1);
    Guest g(cpu);
    int stock_id;
    const std::string key = cursor_key(l, page_of(l), &stock_id);
    if (key.empty()) return 1;
    const Detail d = detail_of(l, key);
    const int dp = std::min<int>(psx_mod_read_half(ST_DPAGE), d.pages - 1);
    wr8(SUB, 2);
    /* The slots this page fills: the stock row, or the compacted lists centred on the table their count picks. */
    std::string from[5], into[6];
    int nf = 0, ni = 0;
    if (d.verbatim) {
        for (int8_t v : d.from_slot) nf += v != -1;
        for (int8_t v : d.to_slot) ni += v != -1;
    } else {
        nf = std::max(0, std::min(5, (int)d.from.size() - 5 * dp));
        ni = std::max(0, std::min(6, (int)d.into.size() - 6 * dp));
    }
    const bool f_even = nf % 2 == 0, t_even = ni % 2 == 0;
    const int f_slots = f_even ? 4 : 5, t_slots = t_even ? 6 : 5;
    for (int j = 0; j < 5; ++j) {
        if (d.verbatim) from[j] = d.from_slot[j] > 0 ? key_of(l, d.from_slot[j]) : "";
        else if (j >= (f_slots - nf) / 2 && j < (f_slots - nf) / 2 + nf) from[j] = d.from[(size_t)(5 * dp + j - (f_slots - nf) / 2)];
    }
    for (int j = 0; j < 6; ++j) {
        if (d.verbatim) into[j] = d.to_slot[j] > 0 ? key_of(l, d.to_slot[j]) : "";
        else if (j >= (t_slots - ni) / 2 && j < (t_slots - ni) / 2 + ni) into[j] = d.into[(size_t)(6 * dp + j - (t_slots - ni) / 2)];
    }
    const uint32_t f_lines = f_even ? FROM_LINES_EVEN : FROM_LINES_ODD, f_spr = f_even ? FROM_SPR_EVEN : FROM_SPR_ODD;
    const uint32_t t_lines = t_even ? TO_LINES_EVEN : TO_LINES_ODD, t_spr = t_even ? TO_SPR_EVEN : TO_SPR_ODD;
    for (int j = 0; j < f_slots; ++j)
        if (!from[j].empty()) line_set(g, f_lines + 16u * (uint32_t)j, 0x794E3, 0x65DB);
    for (int j = 0; j < t_slots; ++j)
        if (!into[j].empty()) {
            const uint32_t c = TO_COLORS + 6u * (uint32_t)j;
            line_set(g, t_lines + 16u * (uint32_t)j,
                     psx_mod_read_byte(c) | psx_mod_read_byte(c + 1) << 8 | psx_mod_read_byte(c + 2) << 16,
                     psx_mod_read_byte(c + 3) | psx_mod_read_byte(c + 4) << 8 | psx_mod_read_byte(c + 5) << 16);
        }
    const int s = stock_of(l, key);
    detail_icon_any(g, l, key, SLOT_DETAIL, -8, -0x14);
    g.border(0x97, 99, 0x12, 0x12, 0xBEBEBE, 0x3C3C3C, 0x87, 0x87, 0x87, 4);
    for (int j = 0; j < f_slots; ++j)
        if (!from[j].empty()) {
            const int x = rd16(f_spr + 8u * (uint32_t)j), y = rd16(f_spr + 8u * (uint32_t)j + 2);
            detail_icon(g, l, from[j], SLOT_DETAIL + 1 + j, x, y);
            g.border(x + 0x9F, y + 0x77, 0x12, 0x12, 0xBEBEBE, 0x3C3C3C, 0x87, 0x87, 0x87, 4);
        }
    for (int j = 0; j < t_slots; ++j)
        if (!into[j].empty()) {
            const int x = rd16(t_spr + 8u * (uint32_t)j), y = rd16(t_spr + 8u * (uint32_t)j + 2);
            detail_icon(g, l, into[j], SLOT_DETAIL + 6 + j, x, y);
            g.border(x + 0x9F, y + 0x77, 0x12, 0x12, 0xBEBEBE, 0x3C3C3C, 0x87, 0x87, 0x87, 4);
        }
    /* Level and name (US, game_menu.c:3637-3659), from the arena's row or, for a pack Digimon, the registry. */
    uint8_t name[21] = {0};
    int level = 0;
    uint32_t name_at = ST_NAME;
    if (s >= 0) {
        name_at = DDATA + (uint32_t)s * CONTENT_STRIDE_DIGIMON_DATA;
        for (uint32_t i = 0; i < 20; ++i) name[i] = psx_mod_read_byte(name_at + i);
        level = psx_mod_read_byte(name_at + 0x1D);
    } else if (dw_content_pack_info(key, name, &level)) {
        for (uint32_t i = 0; i < 21; ++i) psx_mod_write_byte(ST_NAME + i, name[i]);
    }
    const uint32_t area = g.rect(0, rd16(NAME_AREA), rd16(NAME_AREA + 2), rd16(NAME_AREA + 4), rd16(NAME_AREA + 6));
    g.call(CLEAR_TEXT, {(int32_t)area});
    g.call(DRAW_STRING, {(int32_t)name_at, 0, 0x30});
    g.string(3, -0x14, -0x4F, 0x24, 0xC, 0, 0x18, 4, DETAIL_SHADOW);
    static const int LV[6][4] = {{0}, {-0x5B, 0x2E, 0x24, 0x18}, {-0x63, 0x3E, 0x52, 0x18}, {-0x5B, 0x2F, 0, 0x24},
                                 {-0x64, 0x41, 0x2F, 0x24}, {-0x64, 0x41, 0, 0x3C}};
    if (level >= 1 && level <= 5) g.string(0, LV[level][0], 0x3A, LV[level][1], 0xC, LV[level][2], LV[level][3], 4, DETAIL_SHADOW);
    const int len = (int)strnlen((const char*)name, 20) / 2;
    g.string(0, -0x5C - (len - 4) * 6, 0x4D, 0x78, 0xC, 0, 0x30, 4, DETAIL_SHADOW);
    for (uint32_t i = 0; i < 6; ++i)
        g.call(RENDER_INSET, {rd16(INSETS + 8 * i), rd16(INSETS + 8 * i + 2), rd16(INSETS + 8 * i + 4),
                              rd16(INSETS + 8 * i + 6), 4});
    if (d.pages > 1) page_button(g, DETAIL_BUTTON_X, BUTTON_Y, (dp + 1) % d.pages + 1, LABEL_V_DETAIL, true, 4);
    return 1;
}

/* ---- tickPlayerMenu (game_menu.c:1860-2130) ------------------------------------------------------------------- */
int selector_x(const Layout& l, int page) {
    if (page == 0) return cursor_x(rd16(COL));
    const Box* b = box_at(l, page, rd16(COL), rd16(ROW));
    return b ? b->x - 2 : cursor_x(0);
}

void turn(Guest& g, const Layout& l, int to) {
    wr16(ST_PAGE, (to + l.pages) % l.pages);
    g.sound(3);
}

void chart_tick(Guest& g, const Layout& l) {
    int page = page_of(l);
    if (page != psx_mod_read_half(ST_PAGE)) wr16(ST_PAGE, page);  /* a page the layout lost: page 1 */
    const uint32_t in = psx_mod_read_word(CHANGED);
    if (rd8(MENU) == 2) {
        const int prev_col = rd16(COL), prev_row = rd16(ROW);
        if (l.pages > 1 && prev_col == 0 && prev_row == BUTTON_ROW) {  /* on the page button */
            wr16(SEL, -1);
            if (in & UP) {
                wr16(ROW, page == 0 ? 6 : rows_in(l, page, 0) - 1);
                g.sound(2);
            } else if (g.key(CONFIRM) || (in & RIGHT)) {
                turn(g, l, page + 1);
            } else if (in & LEFT) {
                turn(g, l, page - 1);
            }
            return;
        }
        const int last0 = page == 0 ? 6 : rows_in(l, page, 0) - 1;
        if (l.pages > 1 && prev_col == 0 && prev_row == last0 && (in & DOWN) && !(in & (LEFT | RIGHT))) {
            wr16(ROW, BUTTON_ROW);
            wr16(SEL, -1);
            g.sound(2);
            return;
        }
        int col = prev_col, row = prev_row;
        if (page == 0) {  /* the stock cursor (game_menu.c:1910-1962) */
            if (in & LEFT) --col;
            if (in & RIGHT) ++col;
            col = std::max(0, std::min(8, col));
            uint8_t max;
            if (col == 0 || col == 1) {
                if (in & UP) row -= 2;
                if (in & DOWN) row += 2;
                row = (int16_t)(row / 2 * 2);
                max = 6;
            } else {
                if (in & UP) --row;
                if (in & DOWN) ++row;
                max = col == 2 ? 8 : (col >= 4 && col < 7) || col == 8 ? 6 : 7;
            }
            row = std::max(0, std::min<int>(max, row));
        } else {  /* pages 2+: the columns and boxes the page holds */
            if (in & LEFT) --col;
            if (in & RIGHT) ++col;
            col = std::max(0, std::min(columns_on(l, page) - 1, col));
            if (in & UP) --row;
            if (in & DOWN) ++row;
            row = std::max(0, std::min(rows_in(l, page, col) - 1, row));
        }
        wr16(COL, col), wr16(ROW, row);
        if (col != prev_col || row != prev_row) g.sound(2);
        int stock_id;
        const std::string key = cursor_key(l, page, &stock_id);
        wr16(SEL, key.empty() ? -1 : page == 0 ? stock_id : dw_content_key_value(key));
        if (g.key(CONFIRM)) {
            if (!key.empty() && raised_key(l, key)) {
                const int x = selector_x(l, page);
                if ((int32_t)g.call(UI_BOX_FREE, {2}) == 1) {
                    const uint32_t fin = g.rect(0, -0x96, -0x59, 0x12C, 0xBE);
                    const uint32_t start = g.rect(1, x - 0x99, row * 0x13 - 0x45, 10, 10);
                    wr8(D46, 0);
                    wr16(ST_DPAGE, 0);
                    g.call(CREATE_BOX, {2, 1, 0, (int32_t)fin, (int32_t)start, 0, (int32_t)FN_DETAIL});
                    g.sound(3);
                    wr8(MENU, 3);
                }
            } else {
                g.sound(4);
            }
        }
    } else if (rd8(MENU) == 3) {
        if (g.key(CANCEL)) {
            const uint32_t fin = g.rect(0, selector_x(l, page) - 0x99, rd16(ROW) * 0x13 - 0x45, 10, 10);
            g.call(REMOVE_BOX, {2, (int32_t)fin});
            g.sound(3);
            wr8(MENU, 2);
            return;
        }
        int stock_id;
        const std::string key = cursor_key(l, page, &stock_id);
        const int pages = key.empty() ? 1 : detail_of(l, key).pages;
        if (pages > 1) {
            const int dp = psx_mod_read_half(ST_DPAGE) % pages;
            if (g.key(CONFIRM) || (in & RIGHT)) wr16(ST_DPAGE, (dp + 1) % pages), g.sound(3);
            else if (in & LEFT) wr16(ST_DPAGE, (dp + pages - 1) % pages), g.sound(3);
        }
    }
}

/* The state Triangle's exit stores: the immediate of the guest word at TRI_EXIT_STORE when it is
 * `addiu v0, zero, imm` (0x2402xxxx: stock 6, Save Anywhere 4), else stock's 6, said once. */
int32_t tri_exit_state() {
    const uint32_t w = psx_mod_read_word(TRI_EXIT_STORE);
    if ((w & 0xFFFF0000u) == 0x24020000u) return (int16_t)(w & 0xFFFFu);
    static bool said;  /* the plan log only; no game state */
    if (!said) {
        said = true;
        std::printf("dw.chart: tickPlayerMenu's exit word 0x%08X at 0x%08X is not addiu v0, zero, imm: storing 6\n",
                    (unsigned)w, (unsigned)TRI_EXIT_STORE);
        std::fflush(stdout);
    }
    return 6;
}

int ov_tick(CPUState* cpu) {
    const Layout* lp = layout();
    if (!lp) return 0;
    psx_mod_counter_add("content.chart.tick", 1);
    Guest g(cpu);
    if (rd8(MENU) < 2) {
        if (psx_mod_read_word(CHANGED) & RIGHT) {
            const int p = rd8(PLAYER) + 1;
            if (p >= 4) {
                wr8(PLAYER, 3);
            } else {
                wr8(PLAYER, p), wr8(MENU, 0), wr8(SUB, 0);
                g.sound(2);
            }
        }
        if (psx_mod_read_word(CHANGED) & LEFT) {
            const int p = rd8(PLAYER) - 1;
            if (p < 0) {
                wr8(PLAYER, 0);
            } else {
                wr8(PLAYER, p), wr8(MENU, 0), wr8(SUB, 0);
                g.sound(2);
            }
        }
        if (g.key(CANCEL)) {
            psx_mod_write_word(TRI, (uint32_t)tri_exit_state());
            g.sound(4);
        }
        if (g.key(CONFIRM) && rd8(MENU) == 1 && rd8(PLAYER) != 0 && rd8(PLAYER) != 4) {
            wr8(MENU, 2);
            g.sound(3);
            wr8(SEL_MEDAL, 0), wr8(MEDAL_IDX, 0);
            wr8(SEL_CARD, 0);
        }
    } else {
        if (g.key(CANCEL) && rd8(MENU) == 2) {
            g.sound(4);
            wr8(MENU, 1);
            wr16(SEL, -1);
        }
        if (rd8(PLAYER) == 1) chart_tick(g, *lp);
        if (rd8(PLAYER) == 2) {  /* the US build has no MENU_STATE test here */
            const uint32_t in = psx_mod_read_word(CHANGED);
            if ((in & LEFT) && rd8(MEDAL_IDX) % 5 != 0) wr8(MEDAL_IDX, rd8(MEDAL_IDX) - 1);
            if ((in & RIGHT) && rd8(MEDAL_IDX) % 5 != 4) wr8(MEDAL_IDX, rd8(MEDAL_IDX) + 1);
            if ((in & UP) && rd8(MEDAL_IDX) >= 5) wr8(MEDAL_IDX, rd8(MEDAL_IDX) - 5);
            if ((in & DOWN) && rd8(MEDAL_IDX) < 10) wr8(MEDAL_IDX, rd8(MEDAL_IDX) + 5);
            if (rd8(SEL_MEDAL) != rd8(MEDAL_IDX)) {
                if (g.call(HAS_MEDAL, {(uint16_t)rd8(MEDAL_IDX)}) != 0) {
                    g.call(MEDAL_TEXTURE, {rd8(MEDAL_IDX), rd8(SEL_MEDAL)});
                    wr8(MENU, 3);
                }
                g.sound(2);
            }
            wr8(SEL_MEDAL, rd8(MEDAL_IDX));
        }
        if (rd8(PLAYER) == 3) {
            const uint8_t prev = (uint8_t)rd8(SEL_CARD);
            if (rd8(MENU) == 2) {
                if (g.key(CONFIRM) && g.call(CARD_AMOUNT, {(uint8_t)rd8(SEL_CARD)}) != 0) {
                    g.sound(3);
                    wr8(MENU, 3);
                    g.call(LOAD_CARD, {rd8(SEL_CARD)});
                    const int c = rd8(SEL_CARD);
                    const uint32_t start = g.rect(0, c % 11 * 0x18 - 0x79, c / 11 * 0x18 - 0x36, 1, 1);
                    const uint32_t fin = g.rect(1, -0x4B, -0x53, 0x96, 0xB4);
                    const uint32_t fin2 = g.rect(2, 0x4A, 0x45, 0x36, 0x18);
                    g.call(CREATE_BOX, {2, 1, 0, (int32_t)fin, (int32_t)start, 0, (int32_t)RENDER_CARD});
                    g.call(CREATE_BOX, {3, 1, 0, (int32_t)fin2, (int32_t)start, 0, (int32_t)RENDER_CARD_COUNT});
                }
                if (rd8(MENU) == 2) {
                    const uint32_t in = psx_mod_read_word(CHANGED);
                    if ((in & LEFT) && rd8(SEL_CARD) % 11 != 0) wr8(SEL_CARD, rd8(SEL_CARD) - 1);
                    if ((in & RIGHT) && rd8(SEL_CARD) % 11 != 10) wr8(SEL_CARD, rd8(SEL_CARD) + 1);
                    if ((in & UP) && rd8(SEL_CARD) >= 11) wr8(SEL_CARD, rd8(SEL_CARD) - 11);
                    if ((in & DOWN) && rd8(SEL_CARD) < 0x37) wr8(SEL_CARD, rd8(SEL_CARD) + 11);
                    if (prev != rd8(SEL_CARD)) g.sound(2);
                }
            }
            if (g.key(CANCEL) && rd8(MENU) == 3) {
                g.sound(4);
                wr8(MENU, 2);
                const int c = rd8(SEL_CARD);
                const uint32_t start = g.rect(0, c % 11 * 0x18 - 0x79, c / 11 * 0x18 - 0x36, 1, 1);
                g.call(REMOVE_BOX, {2, (int32_t)start});
                g.call(REMOVE_BOX, {3, (int32_t)start});
            }
        }
    }
    if (psx_mod_read_word(POLLED) == 0) wr16(D48, 0);
    else wr16(D48, rd16(D48) + 1);
    wr8(TAMER_ON_SCREEN, 0);
    wr8(PARTNER_ON_SCREEN, 0);
    return 1;
}
}  // namespace

/* `content chart [from] | chart detail <key> [from]` (dw_content.cpp's command, on the debug server's thread): the
 * layout as drawn now (its own copy: the emulation thread's cache is not shared), the page, the cursor and the detail
 * box's page; from: the text from that offset (a reply holds 1 KiB). */
std::string chart_text(const std::string& verb, std::istringstream& in);
std::string dw_chart_command(const std::string& verb, std::istringstream& in) {
    const bool number = !verb.empty() && verb.find_first_not_of("0123456789") == std::string::npos;
    std::string from = number ? verb : "";
    const std::string text = chart_text(number ? "" : verb, in);
    if (from.empty()) in >> from;
    const size_t at = from.empty() || from.find_first_not_of("0123456789") != std::string::npos ? 0 : std::stoul(from);
    return at < text.size() ? text.substr(at) : std::string();
}

std::string chart_text(const std::string& verb, std::istringstream& in) {
    const ContentRegistry* reg = dw_content_registry();
    if (!reg) return "chart: dw.content is inert this session\n";
    Layout l;
    build(*reg, &l);
    if (verb == "detail") {
        std::string key;
        in >> key;
        const Detail d = detail_of(l, key);
        std::vector<std::string> from = d.from, into = d.into;
        std::string out = "pages " + std::to_string(d.pages) + (d.verbatim ? " verbatim" : "") + "\n";
        for (int p = 0; p < d.pages; ++p) {
            std::string f, t;
            for (size_t i = 5 * (size_t)p; i < from.size() && i < 5 * (size_t)p + 5; ++i) f += (f.empty() ? "" : ",") + from[i];
            for (size_t i = 6 * (size_t)p; i < into.size() && i < 6 * (size_t)p + 6; ++i) t += (t.empty() ? "" : ",") + into[i];
            out += "page " + std::to_string(p) + " from " + f + " into " + t + "\n";
        }
        return out;
    }
    const int page = page_of(l);
    int stock_id;
    const std::string key = cursor_key(l, page, &stock_id);
    const int dpages = key.empty() ? 0 : detail_of(l, key).pages;
    std::string out = "chart page " + std::to_string(page) + " pages " + std::to_string(l.pages) + " cursor " +
                      std::to_string(rd16(COL)) + " " + std::to_string(rd16(ROW)) + " box " + (key.empty() ? "-" : key) +
                      " detail " + std::to_string(psx_mod_read_half(ST_DPAGE)) + " " + std::to_string(dpages) + "\n";
    for (const Box& b : l.boxes) {  /* then the icon's top left on screen */
        const uint32_t row = BOXES + 8u * (uint32_t)(b.species - 1);
        const int x = b.page ? b.x : rd16(row), y = b.page ? 0x2B + 0x13 * b.row : rd16(row + 2);
        out += "box " + std::to_string(b.page) + " " + std::to_string(b.column) + " " + std::to_string(b.row) + " " +
               b.key + " " + std::to_string(raised_key(l, b.key) ? 1 : 0) + " " +
               (b.icon == ChartIcon::Stock ? "stock" : b.icon == ChartIcon::File ? "file"
                : b.icon == ChartIcon::DiscArt ? "disc_art" : "placeholder") +  /* content_check's names */
               " " + std::to_string(x) + " " + std::to_string(y) + "\n";
    }
    return out;
}

PSX_MOD_CONSTRUCTOR(dw_chart_register) {
    /* The first four words of each function on the stock disc (none is patched: gen_content_core.py EXCLUDE). */
    static const uint32_t g_view[] = {0x27BDFFB8u, 0xAFBF0034u, 0xAFB20030u, 0xAFB1002Cu};
    static const uint32_t g_detail[] = {0x27BDFFA0u, 0xAFBF004Cu, 0xAFBE0048u, 0xAFB70044u};
    static const uint32_t g_tick[] = {0x27BDFFC0u, 0x83829208u, 0xAFBF0024u, 0x28410002u};
    psx_mod_register_function_override("dw.content:chart_view", FN_VIEW, ov_view, g_view, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:chart_detail", FN_DETAIL, ov_detail, g_detail, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:player_menu", FN_TICK, ov_tick, g_tick, 4, FO_CREDIT_SELF);
}
