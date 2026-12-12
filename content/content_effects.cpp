/* content_effects.h: effect vocabulary 2. */
#include "content_effects.h"

#include <algorithm>
#include <climits>
#include <cstring>

namespace {
enum Kind { Num, Flag, HalfFull, Key, Keys, Name, MoveKey };
struct Field {
    const char* name;
    Kind kind;
    long long lo, hi;  /* Num: the range; Keys: the list's length; Name: its length */
    bool required;
};
struct Type {
    const char* name;
    EffectType type;
    const Field* fields;
    size_t n;
};

/* The vocabulary (docs/CONTENT.md, "Items"; the schema's `effect` description says the same). The ranges are what
 * the game's own fields hold: HP/MP to 9999, a stat to 999 (addWithLimit's caps, recon 1), happiness and discipline
 * to 100, weight 1-99 (handleFood's epilogue). */
constexpr Field HEAL[] = {{"hp", Num, 0, 9999, false}, {"mp", Num, 0, 9999, false}};
constexpr Field CURE[] = {{"status", Flag, 0, 0, false}, {"injury", Flag, 0, 0, false}, {"sickness", Flag, 0, 0, false}};
constexpr Field REVIVE[] = {{"hp", HalfFull, 0, 0, true}};
constexpr Field STAT[] = {{"offense", Num, 0, 999, false}, {"defense", Num, 0, 999, false},
                          {"speed", Num, 0, 999, false},   {"brain", Num, 0, 999, false},
                          {"hp_max", Num, 0, 9999, false}, {"mp_max", Num, 0, 9999, false}};
constexpr Field FOOD[] = {{"energy", Num, 0, 100, false},        {"weight", Num, -99, 99, false},
                          {"happiness", Num, -100, 100, false},  {"discipline", Num, -100, 100, false},
                          {"tiredness", Num, -100, 100, false},  {"lifetime", Num, -999, 999, false},
                          {"hunger", Flag, 0, 0, false},         {"refuse_when_full", Flag, 0, 0, false}};
constexpr Field EVOLVE[] = {{"into", Key, 0, 0, true}, {"from", Keys, 1, 64, false}};
constexpr Field SET_VAR[] = {{"name", Name, 1, 24, true}, {"value", Num, INT32_MIN, INT32_MAX, false},
                             {"add", Num, INT32_MIN, INT32_MAX, false}};
constexpr Field TEACH[] = {{"move", MoveKey, 0, 0, true}};
#define N(a) (sizeof(a) / sizeof((a)[0]))
constexpr Type TYPES[] = {{"heal", EffectType::Heal, HEAL, N(HEAL)},         {"cure", EffectType::Cure, CURE, N(CURE)},
                          {"revive", EffectType::Revive, REVIVE, N(REVIVE)}, {"stat", EffectType::Stat, STAT, N(STAT)},
                          {"food", EffectType::Food, FOOD, N(FOOD)},         {"evolve", EffectType::Evolve, EVOLVE, N(EVOLVE)},
                          {"set_var", EffectType::SetVar, SET_VAR, N(SET_VAR)},
                          {"teach", EffectType::Teach, TEACH, N(TEACH)}};

const Type* type_of(const std::string& name) {
    for (const Type& t : TYPES)
        if (name == t.name) return &t;
    return nullptr;
}
std::string clipped(const std::string& s) { return s.size() > 48 ? s.substr(0, 45) + "..." : s; }
bool digimon_key(const ContentValue& v) {
    std::string type;
    return v.is_string() && v.as_string().str.size() <= CONTENT_KEY_MAX && content_key_type(v.as_string().str, &type) &&
           type == "digimon";
}
/* A pack's move key: a stock technique is not taught this way (its bit is the card's, learnMove's) */
bool pack_move_key(const ContentValue& v) {
    std::string type;
    return v.is_string() && v.as_string().str.size() <= CONTENT_KEY_MAX && v.as_string().str.compare(0, 6, "stock:") &&
           content_key_type(v.as_string().str, &type) && type == "move";
}
}  // namespace

void content_effect_check(const ContentValue& t, size_t n, std::vector<std::string>* problems) {
    const std::string at = "effect[" + std::to_string(n) + "]";
    const auto add = [&](const std::string& field, const std::string& why) {
        problems->push_back(at + (field.empty() ? "" : "." + field) + ": " + why);
    };
    try {
        if (!t.is_table()) return add("", "expected a table");
        const auto& tab = t.as_table();
        const auto ty = tab.find("type");
        if (ty == tab.end()) return add("type", "missing required field");
        if (!ty->second.is_string()) return add("type", "expected text in quotes");
        const Type* type = type_of(ty->second.as_string().str);
        if (!type)
            return add("type", "unknown effect type '" + clipped(ty->second.as_string().str) + "': this build knows " +
                                   "effect vocabulary version " + std::to_string(CONTENT_EFFECT_VOCABULARY));
        const size_t before = problems->size();
        std::string names;
        for (size_t i = 0; i < type->n; ++i) names += (i ? ", " : "") + std::string(type->fields[i].name);
        for (const auto& kv : tab) {
            if (kv.first == "type") continue;
            if (std::none_of(type->fields, type->fields + type->n, [&](const Field& f) { return kv.first == f.name; }))
                add(clipped(kv.first), std::string("unknown key: ") + (type->name[0] == 'e' ? "an " : "a ") +
                                           type->name + " effect's fields are " + names);
        }
        const auto key = [&](const ContentValue& v, const std::string& where) {
            if (!digimon_key(v)) add(where, "expected a digimon key (<pack>:digimon/<name>)");
        };
        for (size_t i = 0; i < type->n; ++i) {
            const Field& f = type->fields[i];
            const auto it = tab.find(f.name);
            if (it == tab.end()) {
                if (f.required) add(f.name, "missing required field");
                continue;
            }
            const ContentValue& v = it->second;
            switch (f.kind) {
            case Num:
                if (!v.is_integer()) add(f.name, "expected a whole number");
                else if (v.as_integer() < f.lo || v.as_integer() > f.hi)
                    add(f.name, std::to_string(v.as_integer()) + " is out of range " + std::to_string(f.lo) + ".." +
                                    std::to_string(f.hi));
                break;
            case Flag:
                if (!v.is_boolean()) add(f.name, "expected true or false");
                break;
            case HalfFull:
                if (!v.is_string() || (v.as_string().str != "half" && v.as_string().str != "full"))
                    add(f.name, "expected \"half\" or \"full\"");
                break;
            case Key:
                key(v, f.name);
                break;
            case Keys:
                if (!v.is_array()) {
                    add(f.name, "expected a list [ ... ]");
                } else if ((long long)v.as_array().size() < f.lo || (long long)v.as_array().size() > f.hi) {
                    add(f.name, std::to_string(f.lo) + " to " + std::to_string(f.hi) + " Digimon keys (has " +
                                    std::to_string(v.as_array().size()) + ")");
                } else {
                    for (size_t k = 0; k < v.as_array().size(); ++k)
                        key(v.as_array()[k], std::string(f.name) + "[" + std::to_string(k) + "]");
                }
                break;
            case MoveKey:
                if (!pack_move_key(v)) add(f.name, "expected a pack move key (<pack>:move/<name>, not stock)");
                break;
            case Name:
                if (!v.is_string()) add(f.name, "expected text in quotes");
                else if ((long long)v.as_string().str.size() < f.lo || (long long)v.as_string().str.size() > f.hi ||
                         !content_name_valid(v.as_string().str))
                    add(f.name, "'" + clipped(v.as_string().str) + "' is not a variable name (1 to 24 of a-z, 0-9 and _)");
                break;
            }
        }
        if (problems->size() != before) return;
        /* the table as a whole: an effect that would do nothing is a mistake */
        const auto num = [&](const char* k) { return tab.count(k) ? tab.at(k).as_integer() : 0; };
        const auto flag = [&](const char* k) { return tab.count(k) && tab.at(k).as_boolean(); };
        if (type->type == EffectType::Heal && !num("hp") && !num("mp"))
            add("", "a heal effect needs hp or mp above 0");
        if (type->type == EffectType::Cure && !flag("status") && !flag("injury") && !flag("sickness"))
            add("", "a cure effect needs one of its fields true");
        if (type->type == EffectType::Stat && !num("offense") && !num("defense") && !num("speed") && !num("brain") &&
            !num("hp_max") && !num("mp_max"))
            add("", "a stat effect needs one of its numbers above 0");
        if (type->type == EffectType::SetVar && tab.count("value") + tab.count("add") != 1)
            add("", "a set_var effect takes exactly one of value or add");
    } catch (const std::exception& e) {
        add("", std::string("cannot check: ") + e.what());
    }
}

std::vector<ItemEffect> content_item_effects(const ContentEntry& e) {
    std::vector<ItemEffect> out;
    try {
        const ContentFields f = content_fields(e);
        const ContentValue* list = content_field(f, "effect");
        if (!list || !list->is_array()) return out;
        for (const ContentValue& t : list->as_array()) {
            if (!t.is_table() || !t.as_table().count("type") || !t.as_table().at("type").is_string()) continue;
            const auto& tab = t.as_table();
            const Type* type = type_of(tab.at("type").as_string().str);
            if (!type) continue;
            const auto num = [&](const char* k) {
                const auto it = tab.find(k);
                return it != tab.end() && it->second.is_integer() ? (int32_t)it->second.as_integer() : 0;
            };
            const auto flag = [&](const char* k, bool otherwise) {
                const auto it = tab.find(k);
                return it != tab.end() && it->second.is_boolean() ? it->second.as_boolean() : otherwise;
            };
            const auto str = [&](const char* k) {
                const auto it = tab.find(k);
                return it != tab.end() && it->second.is_string() ? it->second.as_string().str : std::string();
            };
            ItemEffect x;
            x.type = type->type;
            switch (x.type) {
            case EffectType::Heal:
                x.hp = num("hp"), x.mp = num("mp");
                break;
            case EffectType::Cure:
                x.status = flag("status", false), x.injury = flag("injury", false), x.sickness = flag("sickness", false);
                break;
            case EffectType::Revive:
                x.full = str("hp") == "full";
                break;
            case EffectType::Stat:
                x.off = num("offense"), x.def = num("defense"), x.speed = num("speed"), x.brain = num("brain");
                x.hp_max = num("hp_max"), x.mp_max = num("mp_max");
                break;
            case EffectType::Food:
                x.energy = num("energy"), x.weight = num("weight"), x.happiness = num("happiness");
                x.discipline = num("discipline"), x.tiredness = num("tiredness"), x.lifetime = num("lifetime");
                x.hunger = flag("hunger", true), x.refuse_when_full = flag("refuse_when_full", false);
                break;
            case EffectType::Evolve:
                x.into = str("into");
                if (tab.count("from") && tab.at("from").is_array())
                    for (const ContentValue& k : tab.at("from").as_array())
                        if (k.is_string()) x.from.push_back(k.as_string().str);
                break;
            case EffectType::SetVar:
                x.var = str("name"), x.has_add = tab.count("add") > 0, x.value = num(x.has_add ? "add" : "value");
                break;
            case EffectType::Teach:
                x.move = str("move");
                break;
            }
            out.push_back(std::move(x));
        }
    } catch (const std::exception&) {
    }
    return out;
}
