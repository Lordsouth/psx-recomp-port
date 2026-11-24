/* The evolution chart's layout (docs/superpowers/specs/2026-11-24-chart-and-move-pages-design.md sections 1, 2 and
 * 6; docs/GAME.md 16). Pure: content_check and the dw.content plugin link it, and the native chart draws from it.
 *
 * Page 0 is the stock chart: stock ids 1-62 in id order, each at its stock cursor cell (column 0-8, row), the cell
 * whose cursor x + 2 and y the box's EVO_CHART_BOXES row holds (src/main/game_menu.c:1969-1986). The stock loops run
 * to 62 over a 61-row table, so species 62's box lies off screen and has no cell: column and row -1.
 * Pages 1+ hold the roster's species 63-114 (roster on), else stock 63-65 once raised, then pack Digimon in load order
 * (packs in load order, keys in order within a pack), grouped by level band as page 0 is (Baby, In-Training, Rookie,
 * Champion, Ultimate). Each band starts a new column; a column holds content_chart_rows boxes; a page holds
 * CHART_PAGE_COLUMNS columns, and the next page continues where it stops. A page exists only when it holds a box.
 * Hidden Digimon have no box anywhere (a hidden page-0 Digimon leaves its frame empty).
 * The stock cells and levels come from the player's disc (StockCatalog's disc-only fields): without them the layout
 * is empty. */
#pragma once
#include "content_registry.h"

#include <functional>
#include <string>
#include <vector>

enum class ChartIcon { Stock, File, DiscArt, Placeholder };
struct ChartBox {
    std::string key;
    int page, column, row;
    ChartIcon icon;
    std::string icon_ref; /* File: the file under the packs folder; Stock, DiscArt: "stock:texture/<name>"; else "" */
};
struct ChartInputs {
    bool roster_on;
    std::function<bool(const std::string& key)> raised; /* asked only for stock 63-65 with the roster off */
    std::function<bool(int species)> disc_art;          /* a stock species the player's disc has small art for */
};

#define CHART_STOCK_BOXES 62  /* page 0: the stock loops' i < 0x3E (game_menu.c:1979, :3394) */
#define CHART_STOCK_ICONS 62  /* stock ids 1-62 have a stock chart icon (Ruling R7) */
#define CHART_PAGE_COLUMNS 9  /* as page 0 and 1.5's page 2 (GAME.md 16.2) */

/* Boxes a column of pages 1+ holds (GAME.md 16.2): 9 in a Rookie band, 8 in the others, and 8 in column 0, whose row 8
 * is the page button. level is 1 (Baby) .. 5 (Ultimate). */
int content_chart_rows(int level, int column);

std::vector<ChartBox> content_chart_layout(const ContentRegistry& reg, const ChartInputs& in);
bool content_chart_hidden(const ContentRegistry& reg, const std::string& key);

/* For content_check and the in-game mod report: for each Digimon in the registry, where it lands on the chart, where
 * its icon comes from and where its raised flag is kept, then a "warning: " line for each stock:texture/ icon that
 * has no stock chart icon (the placeholder is drawn). */
std::vector<std::string> content_chart_lines(const ContentRegistry& reg, const ChartInputs& in);
