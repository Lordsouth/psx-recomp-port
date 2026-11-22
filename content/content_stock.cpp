/* content_stock.h: stock keys from the game's names. */
#include "content_stock.h"

#include "content_stock_names.inc"

namespace {
std::vector<std::string> key_names(const char* const* names, size_t n) {
    std::vector<std::string> out;
    std::set<std::string> taken;
    for (size_t id = 0; id < n; ++id) {
        std::string s = names[id];
        for (char& c : s) {
            if (c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
            if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'))) c = '_';
        }
        if (s.empty() || taken.count(s)) s += "_" + std::to_string(id);
        taken.insert(s);
        out.push_back(s);
    }
    return out;
}
}  // namespace

void content_stock_build(const char* const* digimon, size_t n_digimon, const char* const* moves, size_t n_moves,
                         const char* const* models, size_t n_models, StockCatalog* out) {
    *out = {};
    out->digimon = key_names(digimon, n_digimon);
    out->moves = key_names(moves, n_moves);
    out->models = key_names(models, n_models);
    for (const std::string& n : out->digimon)
        for (const char* type : {"digimon", "texture", "voice"}) out->keys.insert("stock:" + std::string(type) + "/" + n);
    for (const std::string& n : out->moves) out->keys.insert("stock:move/" + n);
    for (const std::string& n : out->models) out->keys.insert("stock:model/" + n);
}

int content_stock_catalog(StockCatalog* out) {
#define N(a) (sizeof(a) / sizeof((a)[0]))
    content_stock_build(STOCK_DIGIMON, N(STOCK_DIGIMON), STOCK_MOVES, N(STOCK_MOVES), STOCK_MODELS, N(STOCK_MODELS), out);
#undef N
    return 0;
}
