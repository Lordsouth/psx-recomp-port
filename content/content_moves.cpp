/* A pack's own moves: the folder's resolve and the learner rule (content_moves.h). Host-safe: no guest memory. */
#include "content_moves.h"
#include "content_text.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <set>

namespace {
const std::string MOVE = "stock:move/", DIGI = "stock:digimon/";
constexpr int COUNTER = 0x2D, LAST_REGULAR = 0x39;
constexpr const char* ELEMENTS[] = {"fire", "battle", "air", "earth", "ice", "mech", "filth"};

/* A stock key's id in names ("stock:<type>/<name>"), the id itself for a whole number, else -1. */
int id_of(const ContentValue& v, const std::vector<std::string>& names, const std::string& prefix) {
    if (v.is_integer()) return (int)v.as_integer();
    if (!v.is_string() || v.as_string().str.compare(0, prefix.size(), prefix)) return -1;
    const auto it = std::find(names.begin(), names.end(), v.as_string().str.substr(prefix.size()));
    return it == names.end() ? -1 : (int)(it - names.begin());
}
std::string text_of(const ContentValue& v) { return v.is_string() ? "'" + v.as_string().str + "'" : toml::format(v); }

/* What the rule reads of one Digimon. */
struct View {
    std::string key;
    std::vector<int> stock;     /* the stock moves of its list (the slots the row kept): every entry that is a stock id */
    std::set<std::string> own;  /* the pack moves its own `moves` names in the slots the row kept */
    int type = -1;              /* the effect type it fights with, -1 none */
};

int stock_digimon(const StockCatalog& st, const std::string& key) {
    if (key.compare(0, DIGI.size(), DIGI)) return -1;
    const auto it = std::find(st.digimon.begin(), st.digimon.end(), key.substr(DIGI.size()));
    return it == st.digimon.end() ? -1 : (int)(it - st.digimon.begin());
}

/* keep: the `moves` entries its row kept (dw_content.cpp plan_entry drops those past its model's animations); a pack
 * move past it has no slot of its own. */
View view_of(const ContentRegistry& reg, const StockCatalog& st, const std::string& key, int keep = 16) {
    View v;
    v.key = key;
    const ContentEntry* e = key.empty() ? nullptr : content_find(&reg, key.c_str());
    const ContentFields f = e ? content_fields(*e) : ContentFields{};
    const int d = stock_digimon(st, key);
    if (const ContentValue* moves = content_field(f, "moves")) {
        int i = 0;
        for (const ContentValue& m : moves->as_array()) {
            const int id = id_of(m, st.moves, MOVE);
            if (i++ >= keep) break;  /* dropped from the row */
            if (id >= 0) v.stock.push_back(id);
            else if (m.is_string() && m.as_string().str.compare(0, 6, "stock:")) v.own.insert(m.as_string().str);
        }
    } else if (d >= 0 && (size_t)d < st.digimon_moves.size()) {
        for (const uint8_t b : st.digimon_moves[d]) {
            if (b == 0xFF) break;
            v.stock.push_back(b);
        }
    }
    if (d >= 0) {  /* a stock Digimon keeps its own model and effect type, whatever an override names (dw_content.cpp) */
        v.type = content_stock_original_type(st, d);
    } else if (const ContentValue* et = content_field(f, "effect_type")) {
        v.type = content_stock_original_type(st, id_of(*et, st.digimon, DIGI));
    } else if (const ContentValue* m = content_field(f, "model")) {  /* its model lender's: the lowest id with that model */
        const int mi = id_of(*m, st.models, "stock:model/");
        for (size_t i = 0; mi >= 0 && i < st.digimon_model.size(); ++i)
            if (st.digimon_model[i] == mi) {
                v.type = content_stock_original_type(st, (int)i);
                break;
            }
    }
    return v;
}

/* The species-list types of mv's own effect file, sorted; empty for a stock effect or a file that cannot be read. */
std::vector<int16_t> file_types(const ContentRegistry& reg, const ContentMove& mv) {
    if (mv.effect_file.empty()) return {};
    const ContentEntry* e = content_find(&reg, mv.key.c_str());
    if (!e) return {};
    std::ifstream in(std::filesystem::u8path(content_asset_folder(reg, *e, "effect") + "/" + mv.effect_file),
                     std::ios::binary);
    const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    return content_efe_types(b.data(), b.size());
}

/* The rule for view v with move list `list` (stock ids) and effect type `type`. */
bool rule(const StockCatalog& st, const ContentMove& mv, const std::vector<int16_t>& lists, const View& v,
          const std::vector<int>& list, int type) {
    if (!mv.learners.empty() && std::find(mv.learners.begin(), mv.learners.end(), v.key) == mv.learners.end())
        return false;
    if (v.own.count(mv.key)) return true;
    if (mv.animation < 0 || type < 0 || std::find(list.begin(), list.end(), mv.animation) == list.end()) return false;
    if (!mv.effect_file.empty()) return std::binary_search(lists.begin(), lists.end(), (int16_t)type);
    return content_stock_effect_lists(st, mv.effect_stock >= 0 ? mv.effect_stock : mv.animation, (int16_t)type);
}
}  // namespace

int content_move_resolve(const ContentFields& f, const StockCatalog& st, ContentMove* out, std::string* field,
                         std::string* why, const std::string& key) {
    *out = {};
    out->key = key;
    const auto refuse = [&](const char* at, const std::string& m) { return *field = at, *why = m, -1; };
    const auto get = [&](const char* k) { return content_field(f, k); };
    const ContentValue *name = get("name"), *element = get("element"), *anim = get("animation");
    if (!name || !element || !anim || !get("numbers.distance"))
        return refuse("", "a move needs name, element, animation and numbers");
    uint8_t buf[17];
    ContentError err;
    const int n = content_text_to_game(name->as_string().str.c_str(), buf, sizeof buf, &err);
    if (n < 0) return refuse("name", err.message);
    out->name_game.assign((const char*)buf, (size_t)n);
    for (size_t i = 0; i < sizeof ELEMENTS / sizeof *ELEMENTS; ++i)
        if (element->as_string().str == ELEMENTS[i]) out->element = (uint8_t)i;
    if (anim->is_string() && anim->as_string().str.compare(0, MOVE.size(), MOVE))
        return refuse("animation", text_of(*anim) + " is not a stock move: a stock-model Digimon plays a stock move's "
                                                    "animation (stock:move/<name>)");
    out->animation = id_of(*anim, st.moves, MOVE);
    if (out->animation > LAST_REGULAR)
        return refuse("animation", text_of(*anim) + " is move " + std::to_string(out->animation) +
                                       ", a finisher or a baby move: a move plays a regular move's animation (0-57, "
                                       "0x00-0x39)");
    if (out->animation == COUNTER)
        return refuse("animation", text_of(*anim) + " is Counter (0x2D), which the battle code knows by its number: "
                                                    "name another move's animation");
    if (const ContentValue* eff = get("effect")) {
        if (eff->as_string().str.compare(0, 6, "stock:")) {
            out->effect_file = eff->as_string().str;
        } else {
            out->effect_stock = id_of(*eff, st.moves, MOVE);
            if (out->effect_stock > LAST_REGULAR)
                return refuse("effect", text_of(*eff) + " is move " + std::to_string(out->effect_stock) +
                                            ", not a regular move (0-57, 0x00-0x39): a finisher's effect is a file");
        }
    } else {
        out->effect_stock = out->animation;
    }
    const auto num = [&](const char* k) { return (uint32_t)get((std::string("numbers.") + k).c_str())->as_integer(); };
    const uint32_t dist = num("distance"), power = num("power");
    out->row[0] = (uint8_t)dist, out->row[1] = (uint8_t)(dist >> 8), out->row[2] = (uint8_t)(dist >> 16);
    out->row[3] = (uint8_t)(dist >> 24), out->row[4] = (uint8_t)power, out->row[5] = (uint8_t)(power >> 8);
    static const char* const bytes[] = {"mp", "iframes", "range"};
    for (int i = 0; i < 3; ++i) out->row[6 + i] = (uint8_t)num(bytes[i]);
    out->row[9] = out->element;
    static const char* const rest[] = {"status", "accuracy", "status_chance", "flags"};
    for (int i = 0; i < 4; ++i) out->row[10 + i] = (uint8_t)num(rest[i]);
    if (const ContentValue* l = get("learn"))
        for (size_t i = 0; i < 3 && i < l->as_array().size(); ++i) out->learn[i] = (uint8_t)l->as_array()[i].as_integer();
    if (const ContentValue* l = get("learners"))
        for (const ContentValue& k : l->as_array()) out->learners.push_back(k.as_string().str);
    return 1;
}

bool content_move_learnable(const ContentRegistry& reg, const StockCatalog& st, const ContentMove& mv, int species,
                            const uint8_t live_row[16], int effect_type, const char* digimon_key, int keep) {
    const std::string key = digimon_key ? digimon_key
                            : species >= 0 && (size_t)species < st.digimon.size() ? DIGI + st.digimon[species] : "";
    const View v = view_of(reg, st, key, keep);
    std::vector<int> list;
    for (int i = 0; i < 16; ++i)
        if (live_row[i] != 0xFF) list.push_back(live_row[i]);
    return rule(st, mv, file_types(reg, mv), v, list, effect_type != INT_MIN ? effect_type : v.type);
}

std::vector<std::string> content_move_learners(const ContentRegistry& reg, const StockCatalog& st, const ContentMove& mv,
                                               const std::map<std::string, int>* keep) {
    std::vector<std::string> keys, out;
    for (const std::string& n : st.digimon) keys.push_back(DIGI + n);
    for (const auto& [key, e] : reg.entries)
        if (e.pack != "stock" && std::string(e.type->type) == "digimon") keys.push_back(key);
    const std::vector<int16_t> lists = file_types(reg, mv);
    for (const std::string& key : keys) {
        const auto k = keep ? keep->find(key) : std::map<std::string, int>::const_iterator{};
        const View v = view_of(reg, st, key, keep && k != keep->end() ? k->second : 16);
        if (rule(st, mv, lists, v, v.stock, v.type)) out.push_back(key);
    }
    return out;
}
