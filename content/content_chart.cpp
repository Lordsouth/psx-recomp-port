/* content_chart.h: the evolution chart's layout. */
#include "content_chart.h"

#include <algorithm>
#include <cstring>
#include <map>

namespace {
constexpr int ROSTER_FIRST = 63, ROSTER_LAST = 114;
constexpr int OFF_PAGE_FIRST = CHART_STOCK_BOXES + 1, STOCK_RAISED_LAST = 65;  /* 62-65: raise data, no page-0 box */
constexpr int RAISED_TRIGGER = 0x200;  /* hasDigimonRaised(type) is isTriggerSet(type + 0x200) (GAME.md 16.1) */
constexpr const char* LEVELS[] = {"fresh", "in_training", "rookie", "champion", "ultimate"};
const std::string STOCK_DIGIMON = "stock:digimon/", STOCK_TEXTURE = "stock:texture/";

bool have_disc(const StockCatalog& st) {
    return st.digimon.size() > (size_t)ROSTER_LAST + 1 && st.digimon_level.size() == st.digimon.size() &&
           st.chart_boxes.size() == CHART_STOCK_BOXES;
}

int stock_index(const StockCatalog& st, const std::string& s, const std::string& prefix) {
    if (s.compare(0, prefix.size(), prefix)) return -1;
    const auto it = std::find(st.digimon.begin(), st.digimon.end(), s.substr(prefix.size()));
    return it == st.digimon.end() ? -1 : (int)(it - st.digimon.begin());
}

const ContentValue* field_of(const ContentRegistry& reg, const std::string& key, const char* name) {
    const ContentEntry* e = content_find(&reg, key.c_str());
    if (!e) return nullptr;
    const ContentFields f = content_fields(*e);
    return content_field(f, name);  /* points into e, which outlives f */
}

/* 1 (Baby) .. 5 (Ultimate): a level field (a pack's, or an override's), else the stock row's. The roster's 114 is
 * Machinedramon, whose record is 115's (INTERNALS 4.1). 0 when neither says. */
int level_of(const ContentRegistry& reg, const std::string& key, int species) {
    if (const ContentValue* v = field_of(reg, key, "level"); v && v->is_string())
        for (int i = 0; i < 5; ++i)
            if (v->as_string().str == LEVELS[i]) return i + 1;
    return species >= 0 ? reg.stock.digimon_level[species == ROSTER_LAST ? species + 1 : species] : 0;
}

/* The cursor cell (game_menu.c:1969-1986) whose box is at (x, y): the box sits at cursor x + 2, y 0x2B + 0x13 row. */
void stock_cell(std::pair<int, int> xy, int* column, int* row) {
    *column = *row = -1;
    for (int c = 0; c < 9; ++c) {
        const int x = c < 3 ? c * 0x25 + 0x1C : c < 7 ? (c - 3) * 0x18 + 0x8B : (c - 7) * 0x18 + 0xF8;
        if (x + 2 == xy.first && xy.second >= 0x2B && (xy.second - 0x2B) % 0x13 == 0)
            *column = c, *row = (xy.second - 0x2B) / 0x13;
    }
}

/* Ruling R7: a [chart] icon file; a stock:texture/ icon of a species with a stock chart icon, else the placeholder (the
 * loader warns); a stock species' own stock icon, else its disc art; else the placeholder. species is -1 for a pack's. */
ChartIcon icon_of(const ContentRegistry& reg, const std::string& key, int species, const ChartInputs& in,
                  std::string* ref) {
    const StockCatalog& st = reg.stock;
    ref->clear();
    if (const ContentValue* v = field_of(reg, key, "chart.icon"); v && v->is_string()) {
        const std::string& s = v->as_string().str;
        if (!s.compare(0, STOCK_TEXTURE.size(), STOCK_TEXTURE)) {
            if (content_chart_stock_icon(st, s)) return *ref = s, ChartIcon::Stock;
            return ChartIcon::Placeholder;
        }
        /* named under the packs folder, as reports say it (content_icon_build reads the absolute file) */
        const ContentEntry& e = *content_find(&reg, key.c_str());
        const auto o = e.overrides.find("chart.icon");
        std::string folder = e.folder;
        if (o != e.overrides.end())
            for (const ContentPack& p : reg.packs)
                if (p.id == o->second.pack) folder = p.folder;
        return *ref = folder + "/" + s, ChartIcon::File;
    }
    if (species >= 1 && species <= CHART_STOCK_ICONS)
        return *ref = STOCK_TEXTURE + st.digimon[species], ChartIcon::Stock;
    if (species >= 0 && (size_t)species < st.digimon.size() && in.disc_art && in.disc_art(species))
        return *ref = STOCK_TEXTURE + st.digimon[species], ChartIcon::DiscArt;
    return ChartIcon::Placeholder;
}
}  // namespace

bool content_chart_stock_icon(const StockCatalog& stock, const std::string& texture_key) {
    const int id = stock_index(stock, texture_key, STOCK_TEXTURE);
    return id >= 1 && id <= CHART_STOCK_ICONS;
}

int content_chart_rows(int level, int column) { return level == 3 && column != 0 ? 9 : 8; }

bool content_chart_hidden(const ContentRegistry& reg, const std::string& key) {
    const ContentValue* v = field_of(reg, key, "chart.hidden");
    return v && v->is_boolean() && v->as_boolean();
}

std::vector<ChartBox> content_chart_layout(const ContentRegistry& reg, const ChartInputs& in) {
    std::vector<ChartBox> out;
    const StockCatalog& st = reg.stock;
    if (!have_disc(st)) return out;
    const auto box = [&](const std::string& key, int species, int page, int column, int row, int level) {
        ChartBox b{key, page, column, row, level, ChartIcon::Placeholder, ""};
        b.icon = icon_of(reg, key, species, in, &b.icon_ref);
        out.push_back(b);
    };
    for (int s = 1; s <= CHART_STOCK_BOXES; ++s) {
        const std::string key = STOCK_DIGIMON + st.digimon[s];
        int column, row;
        stock_cell(st.chart_boxes[s - 1], &column, &row);
        if (column >= 0 && !content_chart_hidden(reg, key))  /* no cell: lines warn */
            box(key, s, 0, column, row, level_of(reg, key, s));
    }
    std::vector<std::pair<std::string, int>> band[6];  /* by level: (key, stock species or -1) */
    const auto add = [&](const std::string& key, int species) {
        const int level = level_of(reg, key, species);
        if (level >= 1 && level <= 5 && !content_chart_hidden(reg, key)) band[level].push_back({key, species});
    };
    for (int s = OFF_PAGE_FIRST; s <= ROSTER_LAST; ++s) {
        const std::string key = STOCK_DIGIMON + st.digimon[s];
        if (in.roster_on || (s <= STOCK_RAISED_LAST && in.raised && in.raised(key))) add(key, s);
    }
    for (const ContentPack& p : reg.packs)
        for (const auto& [key, e] : reg.entries)
            if (e.pack == p.id && !std::strcmp(e.type->type, "digimon")) add(key, -1);
    int page = 1, column = 0;
    for (int level = 1; level <= 5; ++level) {
        int row = 0;
        for (const auto& [key, species] : band[level]) {
            if (row == content_chart_rows(level, column)) ++column, row = 0;
            if (row == 0 && column == CHART_PAGE_COLUMNS) ++page, column = 0;
            box(key, species, page, column, row++, level);
        }
        if (row) ++column;
    }
    return out;
}

std::vector<std::string> content_chart_lines(const ContentRegistry& reg, const ChartInputs& in) {
    const StockCatalog& st = reg.stock;
    const std::vector<ChartBox> layout = content_chart_layout(reg, in);
    std::map<std::string, const ChartBox*> at;
    for (const ChartBox& b : layout) at[b.key] = &b;
    std::vector<std::string> out, warnings;
    for (const auto& [key, e] : reg.entries) {
        if (std::strcmp(e.type->type, "digimon")) continue;
        const int s = e.pack == "stock" ? stock_index(st, key, STOCK_DIGIMON) : -1;
        const auto it = at.find(key);
        const bool roster = s >= ROSTER_FIRST && s <= ROSTER_LAST;
        const std::string where = content_chart_hidden(reg, key) ? "hidden"
                            : !have_disc(st)               ? "placed only with your disc"
                            : it != at.end()   ? "page " + std::to_string(it->second->page + 1) + " column " +
                                                   std::to_string(it->second->column + 1)
                            : s >= OFF_PAGE_FIRST && s <= ROSTER_LAST && !level_of(reg, key, s)
                                ? "none: its stock row has no level (an override can give it one)"
                            : s >= OFF_PAGE_FIRST && s <= STOCK_RAISED_LAST && !in.roster_on ? "shown once raised"
                            : roster && !in.roster_on                           ? "shown with the Expanded Roster on"
                                                                                : "none: not raisable";
        out.push_back(key + ": chart: " + where);
        std::string ref;
        const ChartIcon icon = icon_of(reg, key, s, in, &ref);
        out.push_back(key + ": chart icon: " +
                      (icon == ChartIcon::File    ? "the file " + ref
                       : icon == ChartIcon::Stock ? "the stock icon of " + ref.substr(STOCK_TEXTURE.size())
                       : icon == ChartIcon::DiscArt ? std::string("art from your disc")
                                                    : std::string("the placeholder")));
        out.push_back(key + ": raised flag: " +
                      (e.pack != "stock"                ? std::string("the per-save set")
                       : s >= 1 && s < ROSTER_FIRST     ? "stock trigger " + std::to_string(RAISED_TRIGGER + s)
                       : roster && in.roster_on         ? std::string("the Expanded Roster's trigger")
                       : roster && s <= STOCK_RAISED_LAST ? std::string("the per-save set")
                       : roster ? std::string("the Expanded Roster's trigger, when it is on")
                                : std::string("none: not raisable")));
    }
    /* Not the stock executable's table: a page-0 box no cursor cell matches is left out, and said. */
    for (int s = 1; have_disc(st) && s <= CHART_STOCK_BOXES; ++s) {
        int column, row;
        stock_cell(st.chart_boxes[s - 1], &column, &row);
        if (column < 0)
            warnings.push_back("warning: chart: " + STOCK_DIGIMON + st.digimon[s] + ": its stock chart box (" +
                               std::to_string(st.chart_boxes[s - 1].first) + ", " +
                               std::to_string(st.chart_boxes[s - 1].second) +
                               ") matches no cursor cell, so it is left off page 1 (not the stock executable?)");
    }
    out.insert(out.end(), warnings.begin(), warnings.end());
    return out;
}
