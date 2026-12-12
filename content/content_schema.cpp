/* The content schema table and the validator (content_schema.h).
 * Field sources: decomp paths are relative to ../dw_decomp/. */
#include "content_schema.h"
#include "content_text.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <sstream>

namespace fs = std::filesystem;

/* ---- the table ---------------------------------------------------------- */

namespace {
using K = FieldKind;
constexpr ContentField I(const char* n, bool req, long long lo, long long hi, const char* src) {
    return {n, K::Int, req, lo, hi, 0, 0, nullptr, nullptr, nullptr, nullptr, 0, src, nullptr};
}
/* [a, b], each a whole number in lo..hi */
constexpr ContentField P(const char* n, bool req, long long lo, long long hi, const char* src) {
    return {n, K::IntPair, req, lo, hi, 0, 0, nullptr, nullptr, nullptr, nullptr, 0, src, nullptr};
}
/* every Str has a byte cap (hi) */
constexpr ContentField S(const char* n, bool req, long long lo, long long hi, const char* src) {
    return {n, K::Str, req, lo, hi, 0, 0, nullptr, nullptr, nullptr, nullptr, 0, src, nullptr};
}
/* text the game draws: hi is the cap in the game's encoding */
constexpr ContentField X(const char* n, bool req, long long lo, long long hi, const char* src) {
    return {n, K::Text, req, lo, hi, 0, 0, nullptr, nullptr, nullptr, nullptr, 0, src, nullptr};
}
constexpr ContentField SC(const char* n, bool req, long long lo, long long hi, bool (*check)(const std::string&),
                          const char* pattern, const char* src) {
    return {n, K::Str, req, lo, hi, 0, 0, nullptr, pattern, nullptr, nullptr, 0, src, check};
}
constexpr ContentField B(const char* n, bool req, const char* src) {
    return {n, K::Bool, req, 0, 0, 0, 0, nullptr, nullptr, nullptr, nullptr, 0, src, nullptr};
}
constexpr ContentField E(const char* n, bool req, const char* const* values, const char* src) {
    return {n, K::Enum, req, 0, 0, 0, 0, values, nullptr, nullptr, nullptr, 0, src, nullptr};
}
/* stock ids lo..hi; hi < lo: keys only */
constexpr ContentField R(const char* n, bool req, const char* type, long long lo, long long hi, const char* src) {
    return {n, K::Ref, req, lo, hi, 0, 0, nullptr, type, nullptr, nullptr, 0, src, nullptr};
}
constexpr ContentField A(const char* n, bool req, const char* type, const char* ext, const char* src) {
    return {n, K::Asset, req, 0, 0, 0, 0, nullptr, type, ext, nullptr, 0, src, nullptr};
}
template <size_t N>
constexpr ContentField T(const char* n, bool req, const ContentField (&f)[N], const char* src) {
    return {n, K::Table, req, 0, 0, 0, 0, nullptr, nullptr, nullptr, f, N, src, nullptr};
}
constexpr ContentField L(ContentField f, int lo, int hi) {
    f.min_items = lo;
    f.max_items = hi;
    return f;
}

/* Format checks, written by hand: std::regex recurses per character, so a long
 * string in a downloaded pack could overflow the stack. Callers cap the length
 * first. Each matches the JSON Schema pattern given next to its use. */
bool lower_alnum(char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'); }
bool digit(char c) { return c >= '0' && c <= '9'; }
/* [a-z0-9]+(\.[a-z0-9]+)* over s[b, e) */
bool pack_id_span(const std::string& s, size_t b, size_t e) {
    if (b >= e || s[b] == '.' || s[e - 1] == '.') return false;
    for (size_t i = b; i < e; ++i)
        if (!lower_alnum(s[i]) && !(s[i] == '.' && s[i - 1] != '.')) return false;
    return true;
}
/* [a-z0-9_]+ over s[b, e) */
bool name_span(const std::string& s, size_t b, size_t e) {
    if (b >= e) return false;
    for (size_t i = b; i < e; ++i)
        if (!lower_alnum(s[i]) && s[i] != '_') return false;
    return true;
}
/* 1..max_digits digits, then `dots` times "." and digits, from s[*i]; each part's value
 * goes to out[part] when out is set. max_digits <= 9 keeps every part inside an int. */
bool numbers(const std::string& s, size_t* i, int dots, int max_digits, int* out = nullptr) {
    for (int part = 0; part <= dots; ++part) {
        if (part && (*i >= s.size() || s[(*i)++] != '.')) return false;
        int value = 0, n = 0;
        for (; *i < s.size() && digit(s[*i]); ++*i, ++n) {
            if (n == max_digits) return false;
            value = value * 10 + (s[*i] - '0');
        }
        if (!n) return false;
        if (out) out[part] = value;
    }
    return true;
}
bool is_pack_id(const std::string& s) { return pack_id_span(s, 0, s.size()); }
bool is_name(const std::string& s) { return name_span(s, 0, s.size()); }
/* 64 lower-case hex digits */
bool is_sha256(const std::string& s) {
    return s.size() == 64 && std::all_of(s.begin(), s.end(), [](char c) { return digit(c) || (c >= 'a' && c <= 'f'); });
}
bool is_semver(const std::string& s) {
    size_t i = 0;
    return numbers(s, &i, 2, 9) && i == s.size();
}
/* MAJOR.MINOR, up to 4 digits each */
bool major_minor(const std::string& s, int* out) {
    size_t i = 0;
    return numbers(s, &i, 1, 4, out) && i == s.size();
}
bool is_major_minor(const std::string& s) {
    int v[2];
    return major_minor(s, v);
}
/* ">=1.0.0, <2.0.0": comma-separated, each an optional comparison and a version */
bool is_version_range(const std::string& s) {
    size_t i = 0;
    for (;;) {
        while (i < s.size() && s[i] == ' ') ++i;
        if (i < s.size() && (s[i] == '>' || s[i] == '<')) ++i;
        if (i < s.size() && s[i] == '=') ++i;
        while (i < s.size() && s[i] == ' ') ++i;
        if (!numbers(s, &i, 2, 9)) return false;
        while (i < s.size() && s[i] == ' ') ++i;
        if (i == s.size()) return true;
        if (s[i++] != ',') return false;
    }
}
/* MAJOR.MINOR.PATCH from s[*i], compared part by part */
bool version3(const std::string& s, size_t* i, std::array<int, 3>* out) { return numbers(s, i, 2, 9, out->data()); }
/* A stock map's key name (content_stock.cpp): the disc's upper-case file name, and ".<row>" when several rows use the
 * file: [A-Z0-9_]+(\.[0-9]{1,3})? over s[b, e) */
bool stock_map_name(const std::string& s, size_t b, size_t e) {
    size_t i = b;
    for (; i < e && (std::isupper((unsigned char)s[i]) || digit(s[i]) || s[i] == '_'); ++i) {}
    if (i == b) return false;
    if (i == e) return true;
    return s[i] == '.' && e - i - 1 >= 1 && e - i - 1 <= 3 && std::all_of(s.begin() + i + 1, s.begin() + e, digit);
}
/* <pack>:<type>/<name> */
bool is_key(const std::string& s, const char* type) {
    const size_t colon = s.find(':'), tn = std::strlen(type);
    if (colon == std::string::npos || !pack_id_span(s, 0, colon)) return false;
    if (s.compare(colon + 1, tn, type) != 0 || s.size() <= colon + 1 + tn || s[colon + 1 + tn] != '/') return false;
    if (!std::strcmp(type, "map") && s.compare(0, colon, "stock") == 0)
        return stock_map_name(s, colon + 2 + tn, s.size());
    return name_span(s, colon + 2 + tn, s.size());
}

#define PACK_ID_RE "^[a-z0-9]+(\\.[a-z0-9]+)*$"
#define SEMVER "[0-9]{1,9}\\.[0-9]{1,9}\\.[0-9]{1,9}"
#define CMP " *(>=|<=|>|<|=)? *"

constexpr const char* LEVELS[] = {"fresh", "in_training", "rookie", "champion", "ultimate", nullptr};
constexpr const char* ATTRIBUTES[] = {"data", "vaccine", "virus", nullptr};
constexpr const char* SPECIALS[] = {"fire", "battle", "air", "earth", "ice", "mech", "filth", nullptr};

constexpr ContentField DEPENDS[] = {
    SC("id", true, 1, 64, is_pack_id, PACK_ID_RE, "the pack needed"),
    SC("version", false, 1, 128, is_version_range, "^" CMP SEMVER "( *," CMP SEMVER ")* *$",
      "versions it works with, e.g. \">=1.0.0, <2.0.0\"; omitted: any"),
    B("optional", false, "true: use it when present, never refuse without it"),
};
constexpr ContentField GENERATED[] = {
    S("by", true, 1, 64, "the converter that wrote the pack (content/dw15_convert.h: dw15_convert)"),
    I("converter_version", true, 0, 1000000, "the converter's version when it wrote the pack"),
    SC("source_sha256", true, 64, 64, is_sha256, "^[0-9a-f]{64}$", "the SHA-256 of the image it read the stock game from"),
    SC("target_sha256", true, 64, 64, is_sha256, "^[0-9a-f]{64}$", "the SHA-256 of the image it converted"),
};
constexpr ContentField PACK[] = {
    SC("id", true, 1, 64, is_pack_id, PACK_ID_RE, "the pack id, first part of every key; stock and dw are reserved"),
    S("name", false, 1, 64, "shown in the mod report"),
    SC("version", true, 1, 32, is_semver, "^" SEMVER "$", "MAJOR.MINOR.PATCH"),
    S("author", false, 1, 128, "shown in the mod report"),
    SC("content_system", true, 1, 16, is_major_minor, "^[0-9]{1,4}\\.[0-9]{1,4}$", "the content system version the pack needs, MAJOR.MINOR"),
    L(T("depends", false, DEPENDS, "packs this one needs"), 0, 64),
    L(SC("load_after", false, 1, 64, is_pack_id, PACK_ID_RE, "packs to load before this one when present"), 0, 64),
    {"override", K::Table, false, 0, 0, 0, 0, nullptr, nullptr, nullptr, nullptr, 0,
     "[override.\"<key>\"] tables of fields to change (checked by the loader)", nullptr},
    T("generated", false, GENERATED, "port-defined: a pack a converter wrote on the player's machine, its files listed in "
      "generated.sha256 (content/dw15_convert.h)"),
};

constexpr ContentField STATS[] = {
    I("hp", true, 1, 9999, "cap 9999 (EVL_clampBaseStats, src/evl/evl.c:1534)"),
    I("mp", true, 1, 9999, "cap 9999 (src/evl/evl.c:1538)"),
    I("off", true, 1, 999, "cap 999 (src/evl/evl.c:1542)"),
    I("def", true, 1, 999, "cap 999 (src/evl/evl.c:1546)"),
    I("speed", true, 1, 999, "cap 999 (src/evl/evl.c:1550)"),
    I("brains", true, 1, 999, "cap 999 (src/evl/evl.c:1554)"),
};
constexpr ContentField RAISE[] = {
    L(I("hunger_hours", true, 0, 23, "RaiseData.hungerTimes int8[8], include/dw/partner.h:7; -1 fills unused"), 0, 8),
    I("energy_cap", true, 0, 255, "RaiseData.energyCap u8, include/dw/partner.h:8"),
    I("energy_threshold", true, 0, 255, "RaiseData.energyThreshold u8, include/dw/partner.h:9"),
    I("energy_usage", true, 0, 255, "RaiseData.energyUsage u8, include/dw/partner.h:10"),
    I("poop_timer", true, 0, 32767, "RaiseData.poopTimer int16, include/dw/partner.h:11"),
    I("poop_size", true, 0, 255, "RaiseData.poopSize u8, include/dw/partner.h:13"),
    R("favorite_food", true, "item", 0, 127, "RaiseData.favoriteFood u8, include/dw/partner.h:14"),
    I("sleep_cycle", true, 0, 7, "RaiseData.sleepCycle u8, include/dw/partner.h:15; SLEEP_PATTERN[8], src/main/partner_impl.c:184"),
    I("favored_region", true, 0, 255, "RaiseData.favoredRegion u8, include/dw/partner.h:16; src/main/map.c:4188"),
    I("training_type", true, 0, 4, "RaiseData.trainingType u8, include/dw/partner.h:17; src/trn/trn_reward.c:603"),
    I("view_x", true, -32768, 32767, "RaiseData.viewX int16, include/dw/partner.h:19; src/main/game_menu.c:3989"),
    I("view_y", true, -32768, 32767, "RaiseData.viewY int16, include/dw/partner.h:20"),
    I("view_z", true, -32768, 32767, "RaiseData.viewZ int16, include/dw/partner.h:21"),
    I("item_take_distance", false, 1, 127, "ITEM_TAKE_DISTANCE int8[66], src/main/partner_impl.c:195; omitted: 10"),
};
constexpr ContentField TRAINING[] = {
    I("offense", true, 0, 127, "TRN_TRAINING_ANIM_IDS[][2] [0], src/trn/trn_reward.c:55, started at src/trn/trn_off.c:118; 0x2E+n plays moves[n]"),
    I("offense_hit_frame", true, 1, 127, "TRN_TRAINING_ANIM_IDS [1]: the frame the hit lands on, src/trn/trn_off.c:137"),
    I("mp", true, 0, 127, "TRN2_TRAINING_ANIM_IDS[][2] [0], src/trn2/trn2_off.c:41, started at :116"),
    I("mp_hit_frame", true, 1, 127, "TRN2_TRAINING_ANIM_IDS [1], src/trn2/trn2_off.c:130"),
};
constexpr ContentField REQUIREMENTS[] = {
    R("previous_form", false, "digimon", 0, -1, "EvoRequirements.digimon, include/dw/evl.h:46; a bonus point"),
    I("hp", false, 0, 9999, "EvoRequirements.hp, include/dw/evl.h:47; stored /10; a Rookie target reads 0 or 1"),
    I("mp", false, 0, 9999, "EvoRequirements.mp, include/dw/evl.h:48; stored /10; a Rookie target reads 0 or 1"),
    I("off", false, 0, 999, "EvoRequirements.offense, include/dw/evl.h:49"),
    I("def", false, 0, 999, "EvoRequirements.defense, include/dw/evl.h:50"),
    I("speed", false, 0, 999, "EvoRequirements.speed, include/dw/evl.h:51"),
    I("brains", false, 0, 999, "EvoRequirements.brain, include/dw/evl.h:52"),
    I("care_mistakes", false, 0, 32767, "EvoRequirements.care, include/dw/evl.h:53"),
    B("care_mistakes_is_max", false, "EvoRequirements.flags bit 0x10, include/dw/evl.h:59; else a minimum"),
    I("weight", false, 0, 32767, "EvoRequirements.weight, include/dw/evl.h:54; met within +-5"),
    I("discipline", false, 0, 100, "EvoRequirements.discipline, include/dw/evl.h:55"),
    I("happiness", false, -100, 100, "EvoRequirements.happiness, include/dw/evl.h:56"),
    I("battles", false, 0, 32767, "EvoRequirements.battles, include/dw/evl.h:57"),
    B("battles_is_max", false, "EvoRequirements.flags bit 0x01, include/dw/evl.h:59; else a minimum"),
    I("techs", false, 0, 32767, "EvoRequirements.techs, include/dw/evl.h:58"),
};
constexpr ContentField EVOLUTION[] = {
    L(R("from", false, "digimon", 0, -1, "EvolutionPath.from, include/dw/evl.h:41; the native choosers take these as registry candidates (dw_evolution.c), so the stock int8[5] is no limit"), 0, 32),
    L(R("into", false, "digimon", 0, -1, "EvolutionPath.to, include/dw/evl.h:42; the native choosers take these as registry candidates (dw_evolution.c), so the stock int8[6] is no limit"), 0, 32),
    T("requirements", false, REQUIREMENTS, "EvoRequirements (28 B), include/dw/evl.h:45-61; omitted fields are not checked (-1)"),
};
constexpr ContentField GAINS[] = {
    I("hp", true, 0, 9999, "EvoStatsGains.hp, include/dw/evl.h:31"),
    I("mp", true, 0, 9999, "EvoStatsGains.mp, include/dw/evl.h:32"),
    I("off", true, 0, 999, "EvoStatsGains.offense, include/dw/evl.h:33"),
    I("def", true, 0, 999, "EvoStatsGains.defense, include/dw/evl.h:34"),
    I("speed", true, 0, 999, "EvoStatsGains.speed, include/dw/evl.h:35"),
    I("brains", true, 0, 999, "EvoStatsGains.brains, include/dw/evl.h:36"),
};
/* The 16-byte Move row (include/dw/move.h), MOVE_DATA 0x8012623C: what a lent finisher id's row holds in a fight. */
constexpr ContentField NUMBERS[] = {
    I("distance", true, 0, 2147483647, "Move.distance int32 (+0): the squared reach"),
    I("power", true, 0, 9999, "Move.power int16 (+4); damage is capped at 9999"),
    I("mp", true, 0, 255, "Move.mp u8 (+6): MP cost / 3 (the Tech screen does not show it)"),
    I("iframes", true, 0, 255, "Move.iframes u8 (+7)"),
    I("range", true, 0, 255, "Move.range u8 (+8)"),
    I("special", true, 0, 255, "Move.special u8 (+9)"),
    I("status", true, 0, 255, "Move.status u8 (+10)"),
    I("accuracy", true, 0, 255, "Move.accuracy u8 (+11)"),
    I("status_chance", true, 0, 255, "Move.statusChance u8 (+12)"),
    I("flags", true, 0, 255, "Move.flags u8 (+13)"),
    I("multiplier", false, 0, 255, "the row's last byte (+15): a damage multiplier on a lent finisher, 0 or 1 x1 "
                                   "(Digimon World 1.5's rule); omitted: 0"),
};
/* A Digimon's own finisher, lent a free finisher id for each fight (content_finisher.h). */
constexpr ContentField FINISHER[] = {
    A("effect", true, "effect", ".efe", "an EFEDAT entry's bytes (EfeFileHeader, include/dw/efe.h): 52 B to 20,480 B; "
                                        "its effect id (+0x30) is rewritten to the lent id when served"),
    X("name", true, 1, 16, "the name the fight draws (MOVE_NAMES); UTF-8 the US font draws, at most 16 bytes in the "
                           "game's encoding (content_text.h)"),
    {"numbers", K::Ref, true, 0x3A, 0x70, 0, 0, nullptr, "move", nullptr, NUMBERS, sizeof NUMBERS / sizeof NUMBERS[0],
     "a stock finisher's key (58-112) whose row it uses, or its own row", nullptr},
    B("two_hit", false, "Digimon World 1.5's second hit: x2 damage; omitted: false"),
    R("stand_in", false, "move", 0x3A, 0x70, "the stock finisher its move list holds outside fights (evolution, the "
                                             "classifiers); omitted: numbers when it is a key, else effect_type's "
                                             "Digimon's own finisher"),
};
/* A Digimon's own voice (content_voice.h): one chunk of each of the game's voice banks (CONTENT_VOICE_*_MAX). */
constexpr ContentField VOICE[] = {
    A("battle", false, "voice", ".vhb", "one VBALL.VHB chunk (7 sectors at VBALL_SOUND[type] * 7, src/main/sound.c:703): "
                                        "its battle voice, also the partner's in the field; omitted: none"),
    A("field", false, "voice", ".vhb", "one VLALL.VHB chunk (15 sectors, src/main/sound.c:686): its field voice as the "
                                       "partner; omitted: none"),
};
/* A new game's first partner (content_starter.h): its starting move, learned and equipped in its move-list slot. */
constexpr ContentField STARTER[] = {
    R("move", false, "move", 0, 121, "the move it starts with, learned (learnMove) and equipped in its slot of moves "
                                     "(moves[0] = 0x2E + index, src/main/partner_impl.c:496-503); one of its moves; "
                                     "omitted: its first move"),
};
/* A rebirth's egg (content_egg.h): which stock egg model it hatches from. */
constexpr ContentField EGG[] = {
    I("shape", false, 0, 3, "the stock egg model it is drawn as (TAMA.TMD objects shape * 6 + i, src/dooa/dooa.c:1183; 0 "
                            "Botamon's, 1 Punimon's, 2 Poyomon's, 3 Yuramon's) and its egg box icon (EGG_ICONS[shape]); "
                            "omitted: 0"),
    A("texture", false, nullptr, ".tim", "port-defined: its 3D egg's art and palette while it hatches, a 96 x 80 "
                                         "4-bit TIM with one 16-colour CLUT row written over TAMA.TIM's art (u 0-95, "
                                         "v 0-79) and its shape's CLUT row (content_egg.h); omitted: its shape's"),
    A("icon", false, nullptr, ".tim", "port-defined: its egg box icon, a 32 x 32 4-bit TIM with one 16-colour CLUT "
                                      "row (content_egg.h); omitted: its shape's stock icon"),
};
constexpr ContentField CHART[] = {
    A("icon", false, "texture", ".tim", "port-defined: its chart icon (content_chart.h)"),
    B("hidden", false, "port-defined: left off the chart (content_chart.h)"),
};
constexpr ContentField DIGIMON[] = {
    X("name", true, 1, 19, "DigimonPara.name char[20], include/dw/params.h:20; UTF-8 the US font draws, at most 19 bytes in the game's encoding (content_text.h)"),
    E("level", true, LEVELS, "DigimonPara.level, include/dw/params.h:26; fresh=1 .. ultimate=5"),
    E("type", true, ATTRIBUTES, "DigimonPara.type, include/dw/params.h:25; data=1, vaccine=2, virus=3"),
    L(E("special", true, SPECIALS, "DigimonPara.special[3], include/dw/params.h:27; fire=0 .. filth=6, filled from the first, which is the main one"), 1, 3),
    I("radius", true, 1, 32767, "DigimonPara.radius int16, include/dw/params.h:23"),
    I("height", true, 1, 32767, "DigimonPara.height int16, include/dw/params.h:24"),
    I("weight", true, 1, 99, "RaiseData.defaultWeight u8, include/dw/partner.h:18; weight is kept in 1..99 (GAME.md 8.2)"),
    I("lifespan", false, 1, 32767, "port-defined, read by part 4: PartnerPara.remainingLifetime int16, include/dw/params.h:70; omitted: 360"),
    R("drop_item", false, "item", 0, 127, "DigimonPara.dropItem, include/dw/params.h:28; stock items 0-127"),
    I("drop_chance", false, 0, 100, "DigimonPara.dropChance, include/dw/params.h:29; percent; omitted: 0"),
    T("stats", false, STATS, "port-defined, read by part 4: base stats for eggs and starters"),
    L(R("moves", true, "move", 0, 121, "DigimonPara.moves[16], include/dw/params.h:30; MOVE_DATA[122], src/main/item.c:124"), 1, 16),
    {"finisher", K::Ref, false, 0x3A, 0x70, 0, 0, nullptr, "move", nullptr, FINISHER,
     sizeof FINISHER / sizeof FINISHER[0], "the last entry of DigimonPara.moves, include/dw/params.h:30; finishers "
     "0x3A-0x70: a stock finisher, or a table: its own effect, name and numbers (content_finisher.h)", nullptr},
    A("model", true, "model", ".mmd", "the MMD loadMMD (0x800A1F68) reads"),
    L(P("skeleton", false, -1, 127, "a model file's bones: [object, parent] each, SkeletonBone {s8 objIndex, s8 parentIndex}, include/dw/model.h:10-13; DIGIMON_SKELETONS[type], read by initializeDigimonObject (src/main/model.c:2800); object -1 or one of the model's TMD objects, parent -1 or an earlier bone; 34 bones at most, PARTNER_POSITION_DATA's; a stock:model key lends its own"), 1, 34),
    R("effect_type", false, "digimon", 0, 0xB0, "the stock Digimon whose effect tables its moves use: ORIGINAL_DIGIMON_TYPES, what getOriginalType (src/main/effect_common.c:320) answers for it; a stock key or id; omitted: its model lender's, none for a model file"),
    I("sleep_anim", false, 0, 255, "the animation it plays going to bed, in place of 11 (partnerTickSleep, "
                                   "src/main/partner.c:303-308); an entry of its model's animation table; omitted: 11"),
    A("texture", true, "texture", ".tim", "the ALLTIM row loadDigimonTexture (0x800A1D40) reads"),
    {"voice", K::Asset, false, 0, 0, 0, 0, nullptr, "voice", nullptr, VOICE, sizeof VOICE / sizeof VOICE[0],
     "its voice: a stock Digimon's (stock:voice/<name>), or a table of its own battle and field chunks; omitted: none",
     nullptr},
    {"egg", K::Bool, false, 0, 0, 0, 0, nullptr, nullptr, nullptr, EGG, sizeof EGG / sizeof EGG[0],
     "port-defined: a rebirth can hatch it (content_egg.h); true, or a table naming its egg shape", nullptr},
    {"starter", K::Bool, false, 0, 0, 0, 0, nullptr, nullptr, nullptr, STARTER, sizeof STARTER / sizeof STARTER[0],
     "port-defined: a new game can start with it (content_starter.h); true, or a table naming its starting move",
     nullptr},
    B("guide", false, "port-defined: it stands in Jijimon's house as the evolution guide, in Botamon's place "
                      "(dw_house.cpp); the first such Digimon by key; omitted: false"),
    T("raise", true, RAISE, "RaiseData (28 B), include/dw/partner.h:6-22"),
    T("training_anims", true, TRAINING, "the training animation tables, src/trn/trn_reward.c:55 and src/trn2/trn2_off.c:41 (relocated by tools/gen_roster_mod.py:112-115)"),
    T("evolution", false, EVOLUTION, "EVOLUTION_PATHS and EVOLUTION_REQS, include/dw/evl.h:40-61"),
    T("gains", false, GAINS, "EvoStatsGains (14 B), include/dw/evl.h:30-38; omitted: all 0"),
    T("chart", false, CHART, "port-defined: the evolution chart (content_chart.h)"),
};

/* A pack item (content_items.h; docs/CONTENT.md, "Items"): one slot of ITEM_PARA's 128-254 rows (include/dw/item.h,
 * the 32 B ItemPara) with its description, icon and handler, and its [[effect]] tables (content_effects.h, which
 * checks them: `effect`'s description below is that vocabulary, what `content_check schema item` shows). */
constexpr const char* USE[] = {"field", "battle", "both", "none", nullptr};
constexpr const char* SORT[] = {"heal", "cure", "food", "disk", "evolution", "misc", nullptr};
constexpr ContentField ITEM[] = {
    X("name", true, 1, 19, "port-defined: the item's name, at most 19 bytes and 96 px as drawString advances it "
                           "(content_text_width)"),
    X("description", true, 1, 47, "ITEM_DESCS row, 48 B in the arena (47 + NUL); at most 244 px (content_text_width)"),
    I("price", true, 0, 999999, "ItemPara.price (include/dw/item.h); MONEY caps at 999999"),
    I("merit_price", true, 0, 65535, "ItemPara.meritPrice, a u16"),
    E("use", true, USE, "where the item can be used: ItemPara.itemColor, the use gate (field 0, battle 1, both 2, "
                        "none 0xFF)"),
    B("droppable", true, "whether the item can be thrown away"),
    E("sort", true, SORT, "the pack's sort group; food sorts as misc, as a pack item cannot be fishing bait"),
    A("icon", true, nullptr, ".tim", "port-defined: its icon, a 16 x 16 4-bit TIM with one 16-colour CLUT row "
                                     "(content_icon_problem)"),
    L(R("sold_at", false, "shop", 0, -1, "port-defined: the shops that list it, 1-7 stock:shop keys (content_stock.h)"), 1, 7),
    L({"effect", K::Table, false, 0, 0, 0, 0, nullptr, nullptr, nullptr, nullptr, 0,
       "port-defined: what using it does, effect vocabulary 2, run in order; each table's type is one of: "
       "heal: hp 0-9999, mp 0-9999 (one above 0), field and battle; "
       "cure: status, injury, sickness (true or false, one true), status only in battle; "
       "revive: hp \"half\" or \"full\", field and battle; "
       "stat: offense, defense, speed, brain 0-999; hp_max, mp_max 0-9999 (one above 0), field only; "
       "food: energy 0-100, weight -99-99, happiness, discipline, tiredness -100-100, lifetime -999-999, hunger "
       "(default true), refuse_when_full (default false), field only (lifetime in hours); "
       "evolve: into (a Digimon key), from (1-64 Digimon keys), field only, at most one an item, with use = \"field\" "
       "and no food effect; "
       "without from, the target's level must be the partner's + 1; "
       "set_var: name, value or add (one of them, a 32-bit whole number), the pack variable set or added to, field "
       "and battle; "
       "teach: move (a pack move key), field only, with use = \"field\": the partner learns it, refused when it knows "
       "it or cannot learn it (content_effects.h)", nullptr}, 0, 16),
};

/* A pack move (docs/CONTENT.md, "Moves"; content_moves.h): the Move row of a regular technique, a fight lends it a free
 * number 0x00-0x39. NUMBERS without `special` (the move's `element`) and `multiplier`; range 1-3 (4 is the buff range). */
constexpr ContentField MOVE_NUMBERS[] = {
    I("distance", true, 0, 2147483647, "Move.distance int32 (+0): the squared reach"),
    I("power", true, 0, 9999, "Move.power int16 (+4); damage is capped at 9999"),
    I("mp", true, 0, 255, "Move.mp u8 (+6): MP cost / 3 (the Tech screen does not show it)"),
    I("iframes", true, 0, 255, "Move.iframes u8 (+7)"),
    I("range", true, 1, 3, "Move.range u8 (+8): 1-3; 4 is the buffs' range, which a pack move does not take"),
    I("status", true, 0, 255, "Move.status u8 (+10)"),
    I("accuracy", true, 0, 255, "Move.accuracy u8 (+11)"),
    I("status_chance", true, 0, 255, "Move.statusChance u8 (+12)"),
    I("flags", true, 0, 255, "Move.flags u8 (+13)"),
};
constexpr ContentField MOVE[] = {
    X("name", true, 1, 16, "the name the fight, the Tech screen and the learned box draw (MOVE_NAMES); UTF-8 the US font "
                           "draws, at most 16 bytes in the game's encoding (content_text.h)"),
    E("element", true, SPECIALS, "Move.special (+9): the damage type factor, the Tech grid row and the learning rule's "
                                 "element match; fire=0 .. filth=6"),
    R("animation", true, "move", 0, 0x39, "the regular stock move whose animation each stock-model Digimon plays for it "
                                          "(not Counter, 0x2D); a Digimon can learn the move only if its list holds that "
                                          "move, or lists this move itself"),
    A("effect", false, "move", ".efe", "the effect it plays: any regular stock move's (stock:move/<name>), or an "
                                       "EFEDAT entry's bytes (52 B to 20,480 B, as a finisher's); omitted: animation's own"),
    T("numbers", true, MOVE_NUMBERS, "the Move row (MOVE_DATA, include/dw/move.h) without its element and last byte"),
    L(I("learn", false, 0, 100, "MOVE_LEARN_CHANCES row (battle_ui.c battleMoveLearning): the chance, by which of the "
                                "partner's three specials matches element, of learning it from an enemy's cast "
                                "(Part 9 Phase B); omitted: [0, 0, 0]"), 3, 3),
    L(R("learners", false, "digimon", 0, -1, "port-defined: narrows who can learn it to these Digimon keys (stock or "
                                             "pack), of those the learner rule allows; omitted: all of them"), 1, 256),
};

/* A pack map (docs/CONTENT.md, "Maps"): one screen from a folder, its built `screen.map`, `screen.tfs` and
 * `script.txt` beside map.toml. Phase A fields (docs/superpowers/specs/2026-12-04-maps-from-files-design.md); the
 * registry checks the files and the rules across fields (content_registry.cpp check_map). */
constexpr ContentField MAP_MUSIC[] = {
    I("font", true, 0, 33, "the music: SET_BGM's font (docs/GAME.md 5), the screen's MAPHEAD section's 5D <font>, 1-33; 0 keeps the music playing (playMusic refuses it, src/main/sound.c:754)"),
    I("bank", true, 0, 21, "the sound bank: MAP_ENTRIES flags bits 0-4, an index into MAP_SOUND_PARA[22] (docs/GAME.md 3.1)"),
    I("variant", false, 0, 10, "pstat 0xF5 (docs/GAME.md 5): 0 day and night variants, 1 fixed, 2-10 forced pairs; omitted: 0"),
};
constexpr ContentField MAP_ARRIVAL[] = {
    SC("name", true, 1, 32, is_name, "^[a-z0-9_]+$", "port-defined: what exits, entrances and scripts call this spot"),
    I("x", true, -32768, 32767, "where the tamer stands (MapWarps units, docs/GAME.md 3.7)"),
    I("y", true, -32768, 32767, "where the tamer stands"),
    I("z", true, -32768, 32767, "where the tamer stands"),
    I("facing", true, 0, 4095, "the tamer's facing, 0-4095"),
};
constexpr ContentField MAP_EXIT[] = {
    I("slot", true, 0, 9, "the built file's warp slot (docs/GAME.md 3.7)"),
    R("to", true, "map", 0, -1, "port-defined: the screen it leads to, a map key (stock or pack)"),
    SC("arrival", true, 1, 32, is_name, "^[a-z0-9_]+$",
       "port-defined: an arrival name of a pack screen, or a stock screen's exit number 0-9"),
};
constexpr ContentField MAP_SPOT[] = {
    I("x", true, -32768, 32767, "where the tamer stands"),
    I("y", true, -32768, 32767, "where the tamer stands"),
    I("z", true, -32768, 32767, "where the tamer stands"),
    I("facing", true, 0, 4095, "the tamer's facing, 0-4095"),
};
constexpr ContentField MAP_ENTRANCE[] = {
    R("host", true, "map", 0, -1, "port-defined: the stock screen the door is added to, a stock:map key"),
    I("slot", true, 0, 9, "the host's warp slot the door takes; it must be empty there (docs/GAME.md 3.7)"),
    L(P("cells", true, 0, 99, "the host's collision cells that become the door, [row, column]; warp cell 110 + slot "
                              "(docs/GAME.md 3.9)"), 1, 100),
    T("back", true, MAP_SPOT, "where the tamer stands in the host on the way back"),
    SC("to", true, 1, 32, is_name, "^[a-z0-9_]+$", "port-defined: this screen's arrival the door leads to"),
};
constexpr ContentField MAP_SAVE[] = {
    R("host", true, "map", 0, -1, "port-defined: the stock screen a memory card names when you save here"),
    I("exit", true, 0, 9, "the host's stock exit number the card names"),
    T("spawn", true, MAP_SPOT, "port-defined: where the tamer stands in the host after loading"),
};
/* `when`: ^(not )?(flag [a-z0-9_]{1,24}|trigger <0-799>)$ (a flag name is a pack variable's, CONTENT_VAR_NAME_MAX) */
bool is_when(const std::string& s) {
    size_t i = s.compare(0, 4, "not ") ? 0 : 4;
    if (!s.compare(i, 5, "flag ")) return s.size() - i - 5 <= 24 && name_span(s, i + 5, s.size());
    if (s.compare(i, 8, "trigger ")) return false;
    const std::string d = s.substr(i + 8);
    return !d.empty() && d.size() <= 3 && std::all_of(d.begin(), d.end(), digit) && (d.size() == 1 || d[0] != '0') &&
           std::stoi(d) < 800;
}
constexpr ContentField MAP_CHARACTER[] = {
    SC("name", true, 1, 32, is_name, "^[a-z0-9_]+$", "port-defined: what the script's `fight` calls this character"),
    I("record", true, 0, 7, "the built file's map-Digimon record it stands as, an index into its entity block "
                            "(docs/GAME.md 3.8): its place, talk section and stats stay the record's"),
    R("digimon", true, "digimon", 0, -1, "port-defined: who stands there, a Digimon key (stock or pack): the record's "
                                         "typeId and its LOAD_DIGIMON / SET_DIGIMON species, bound when the row binds"),
    I("autotalk", false, 0, 255, "SET_DIGIMON's third operand (src/main/script_interp.c:1315-1319, a u8 stored as "
                                 "NPC_ENTITIES[slot].autotalk, src/main/overworld.c:1109): 1 talks on contact, 0 on a "
                                 "press while touching, any other value never (docs/GAME.md 3.8); omitted: 0"),
    SC("when", false, 1, 34, is_when, "^(not )?(flag [a-z0-9_]{1,24}|trigger ([0-9]|[1-9][0-9]|[1-7][0-9][0-9]))$",
       "port-defined: placed only while this holds, tested at each entry: a pack flag of this pack, or a stock trigger "
       "0-799; omitted: always"),
    L(R("moves", false, "move", 0, -1, "port-defined: the moves it fights with, the record's moves[4] in order (docs/GAME.md "
                                       "3.8): a stock move of its species' move list (stock:move/<name>) or a pack move "
                                       "it can learn, lent for each fight; omitted: the record's own"), 1, 4),
};
constexpr ContentField MAP_CHEST[] = {
    SC("name", true, 1, 24, is_name, "^[a-z0-9_]+$", "port-defined: the chest's name, unique on the screen"),
    R("item", true, "item", 0, -1, "port-defined: what it holds, an item key (stock or pack)"),
    I("x", true, -5000, 4999, "where it stands (MapWarps units); the game snaps it to its 100-unit cell's centre"),
    I("z", true, -5000, 4999, "where it stands; snapped as x"),
    I("facing", true, 0, 3072, "0, 1024, 2048 or 3072: the side it opens from is 4 cells that way (0: toward -z)"),
    SC("flag", false, 1, 24, is_name, "^[a-z0-9_]{1,24}$",
       "port-defined: the pack flag set when it is opened; omitted: <folder>_<name>"),
};
constexpr ContentField MAP_PICKUP[] = {
    SC("name", true, 1, 24, is_name, "^[a-z0-9_]+$", "port-defined: the pickup's name, unique on the screen"),
    R("item", true, "item", 0, -1, "port-defined: what lies there, an item key (stock or pack)"),
    I("x", true, -4950, 5049, "where it lies (MapWarps units): cell floor((x - 50) / 100) + 50, drawn at its centre"),
    I("z", true, -4950, 5049, "where it lies: cell 50 - floor((z + 50) / 100)"),
    B("once", false, "port-defined: true (the default) lies there until it is picked up, by its flag; false comes back "
                     "at every arrival"),
    I("chance", false, 1, 100, "port-defined: the percent chance it is placed at an arrival (once = false only); "
                               "omitted: 100"),
    SC("flag", false, 1, 24, is_name, "^[a-z0-9_]{1,24}$",
       "port-defined: the pack flag set when it is picked up (once only); omitted: <folder>_<name>"),
};
constexpr ContentField MAP_SHOP_GOOD[] = {
    R("item", true, "item", 0, -1, "port-defined: what it sells, an item key (stock or pack), once a shop"),
    I("price", false, 1, 999999, "port-defined: what one costs here; omitted: the item's own price"),
};
constexpr ContentField MAP_SHOP[] = {
    SC("name", true, 1, 24, is_name, "^[a-z0-9_]+$", "port-defined: what the script's `shop` calls it, unique on the "
                                                    "screen"),
    L(T("goods", true, MAP_SHOP_GOOD, "port-defined: its buy list, in this order"), 1, 32),
};
constexpr ContentField MAP[] = {
    X("name", true, 1, 20, "port-defined: the screen's name, at most 20 bytes in the game's text"),
    I("loading_name", false, 0, 69, "MapEntry.loadingName: an index into MAP_NAME_PTR's 70 stock names, the area card's "
                                    "text (docs/GAME.md 3.1); omitted: 0"),
    B("time_of_day", false, "whether the screen follows the day and night light; omitted: true"),
    T("music", false, MAP_MUSIC, "port-defined: the screen's music"),
    L(T("arrival", false, MAP_ARRIVAL, "port-defined: the spots the tamer can arrive at; arrival n is the built file's warp "
                                        "slot n's spawn, where exit number n puts the tamer"), 0, 10),
    L(T("exit", false, MAP_EXIT, "port-defined: the built file's warps and where they lead"), 0, 10),
    L(T("entrance", false, MAP_ENTRANCE, "port-defined: doors added to stock screens at run time"), 0, 10),
    T("save", false, MAP_SAVE, "port-defined: where a card made here puts the tamer; omitted: the first [[entrance]]'s "
                                "host at its back, exit 0 (a screen with neither is refused)"),
    L(T("character", false, MAP_CHARACTER, "port-defined: a record of the built file stood by a Digimon named by key; a "
                                           "record no character names keeps its built species"), 0, 8),
    L(T("chest", false, MAP_CHEST, "port-defined: treasure chests, placed at each arrival; opened once each, by its "
                                   "flag"), 0, 8),
    L(T("pickup", false, MAP_PICKUP, "port-defined: items lying on the floor, placed at each arrival (the game's 11 "
                                     "field slots are shared with battle drops)"), 0, 8),
    L(T("shop", false, MAP_SHOP, "port-defined: buy shops a talk opens with `shop <name>`"), 0, 4),
};

#ifdef CONTENT_TEST_TYPES
constexpr ContentField TEST_WIDGET[] = {
    X("label", true, 1, 32, "fixture field"),
    I("count", true, 0, 9, "fixture field"),
    L(S("tags", false, 1, 16, "fixture field"), 0, 4),
    R("friend", false, "test_widget", 0, -1, "fixture field"),
};
#endif

#define N(a) (sizeof(a) / sizeof((a)[0]))
const ContentType TYPES[] = {
    {"pack", "pack.toml", 1, PACK, N(PACK), nullptr},
    {"digimon", "digimon.toml", 1, DIGIMON, N(DIGIMON), "digimon"},
    {"item", "item.toml", 1, ITEM, N(ITEM), "items"},
    {"map", "map.toml", 1, MAP, N(MAP), "maps"},
    {"move", "move.toml", 1, MOVE, N(MOVE), "moves"},
#ifdef CONTENT_TEST_TYPES
    {"test_widget", "widget.toml", 1, TEST_WIDGET, N(TEST_WIDGET), "test_widget"},
#endif
};
}  // namespace

const ContentType* content_types(size_t* n) {
    *n = N(TYPES);
    return TYPES;
}

const ContentType* content_type(const char* type) {
    for (const ContentType& t : TYPES)
        if (!std::strcmp(t.type, type)) return &t;
    return nullptr;
}

std::string content_problem_text(const ContentProblem& p) {
    return (p.pack.empty() ? "" : p.pack + (p.path.empty() ? "" : "/")) + p.path + (p.field.empty() ? "" : ":" + p.field) +
           ": " + p.message;
}

bool content_name_valid(const std::string& name) { return name_span(name, 0, name.size()); }

bool content_key_type(const std::string& s, std::string* type) {
    const size_t colon = s.find(':'), slash = s.find('/');
    if (colon == std::string::npos || slash == std::string::npos || slash <= colon + 1) return false;
    if (!pack_id_span(s, 0, colon) || !name_span(s, slash + 1, s.size())) return false;
    for (size_t i = colon + 1; i < slash; ++i)
        if (!(s[i] >= 'a' && s[i] <= 'z') && s[i] != '_') return false;
    *type = s.substr(colon + 1, slash - colon - 1);
    return true;
}

bool content_version_matches(const std::string& version, const std::string& range) {
    size_t i = 0;
    std::array<int, 3> have, want;
    if (!version3(version, &i, &have)) return false;
    for (i = 0;;) {
        while (i < range.size() && range[i] == ' ') ++i;
        std::string op;
        while (i < range.size() && (range[i] == '>' || range[i] == '<' || range[i] == '=')) op += range[i++];
        while (i < range.size() && range[i] == ' ') ++i;
        if (!version3(range, &i, &want)) return false;
        const bool ok = op == ">=" ? have >= want : op == "<=" ? have <= want : op == ">" ? have > want
                      : op == "<"  ? have < want  : have == want;
        if (!ok) return false;
        while (i < range.size() && (range[i] == ' ' || range[i] == ',')) ++i;
        if (i == range.size()) return true;
    }
}

bool content_pack_id_valid(const std::string& id) {
    return id != "stock" && id != "dw" && id.size() <= 64 && is_pack_id(id);
}

/* ---- validation --------------------------------------------------------- */

namespace {
using Value = toml::basic_value<toml::discard_comments, std::map, std::vector>;

struct Ctx {
    std::string pack, path;
    const std::set<std::string>* files;  /* the pack's files, relative to the pack */
    std::string folder;                  /* the content folder, "digimon/x/" */
    std::vector<ContentProblem>* out;
    void add(const std::string& field, const std::string& message) { out->push_back({pack, path, field, message}); }
};

std::string range(long long lo, long long hi) { return std::to_string(lo) + ".." + std::to_string(hi); }

/* a pack string echoed in a message, clipped */
std::string quoted(const std::string& s) { return "'" + (s.size() > 48 ? s.substr(0, 45) + "..." : s) + "'"; }
/* a pack key name echoed in a field path, clipped */
std::string clipped(const std::string& s) { return s.size() > 48 ? s.substr(0, 45) + "..." : s; }
std::string too_long(size_t cap) { return "longer than " + std::to_string(cap) + " bytes"; }

bool safe_relative(const std::string& s) {
    if (s.empty() || s.find('\\') != std::string::npos || s.find(':') != std::string::npos) return false;
    size_t start = 0;
    for (;;) {
        const size_t end = s.find('/', start);
        const std::string part = s.substr(start, end == std::string::npos ? std::string::npos : end - start);
        if (part.empty() || part == "." || part == "..") return false;  /* also refuses a leading '/' */
        if (end == std::string::npos) return true;
        start = end + 1;
    }
}

bool ends_with_ci(const std::string& s, const char* ext) {
    const size_t n = std::strlen(ext);
    if (s.size() < n) return false;
    for (size_t i = 0; i < n; ++i)
        if (std::tolower((unsigned char)s[s.size() - n + i]) != ext[i]) return false;
    return true;
}

void check_table(Ctx& c, const ContentField* fields, size_t n, const Value& v, const std::string& prefix, bool root);

void check_value(Ctx& c, const ContentField& f, const Value& v, const std::string& where) {
    switch (f.kind) {
    case K::Int:
        if (!v.is_integer()) return c.add(where, "expected a whole number");
        if (v.as_integer() < f.min || v.as_integer() > f.max)
            return c.add(where, std::to_string(v.as_integer()) + " is out of range " + range(f.min, f.max));
        return;
    case K::IntPair: {
        if (!v.is_array() || v.as_array().size() != 2 || !v.as_array()[0].is_integer() || !v.as_array()[1].is_integer())
            return c.add(where, "expected two whole numbers [a, b]");
        for (size_t i = 0; i < 2; ++i) {
            const long long x = v.as_array()[i].as_integer();
            if (x < f.min || x > f.max)
                c.add(where + "[" + std::to_string(i) + "]", std::to_string(x) + " is out of range " + range(f.min, f.max));
        }
        return;
    }
    case K::Str: {
        if (!v.is_string()) return c.add(where, "expected text in quotes");
        const std::string& s = v.as_string().str;
        if ((long long)s.size() < f.min) return c.add(where, "must not be empty");
        if ((long long)s.size() > f.max) return c.add(where, too_long((size_t)f.max));
        if (f.check && !f.check(s)) return c.add(where, quoted(s) + " does not match " + f.ref);
        return;
    }
    case K::Text: {
        if (!v.is_string()) return c.add(where, "expected text in quotes");
        const std::string& s = v.as_string().str;
        if ((long long)s.size() < f.min) return c.add(where, "must not be empty");
        if (s.find('\0') != std::string::npos) return c.add(where, "the game's font cannot draw U+0000");
        std::vector<uint8_t> game((size_t)f.max + 1);
        ContentError err;
        if (content_text_to_game(s.c_str(), game.data(), game.size(), &err) < 0) return c.add(where, err.message);
        return;
    }
    case K::Bool:
        if (f.fields && v.is_table()) return check_table(c, f.fields, f.n_fields, v, where + ".", false);
        if (!v.is_boolean()) return c.add(where, f.fields ? "expected true, false or a table" : "expected true or false");
        return;
    case K::Enum: {
        std::string all;
        for (const char* const* e = f.values; *e; ++e) {
            if (v.is_string() && v.as_string().str == *e) return;
            all += (all.empty() ? "" : ", ") + std::string(*e);
        }
        return c.add(where, "expected one of: " + all);
    }
    case K::Ref: {
        const bool ids = f.max >= f.min;
        if (f.fields && v.is_table()) return check_table(c, f.fields, f.n_fields, v, where + ".", false);
        if (ids && v.is_integer()) {
            if (v.as_integer() < f.min || v.as_integer() > f.max)
                c.add(where, std::to_string(v.as_integer()) + " is out of range " + range(f.min, f.max));
            return;
        }
        if (v.is_string() && v.as_string().str.size() > CONTENT_KEY_MAX) return c.add(where, too_long(CONTENT_KEY_MAX));
        if (v.is_string() && is_key(v.as_string().str, f.ref)) return;
        return c.add(where, std::string("expected a ") + f.ref + " key (<pack>:" + f.ref + "/<name>)" +
                                (ids ? " or a stock " + std::string(f.ref) + " id " + range(f.min, f.max) : "") +
                                (f.fields ? " or a table" : ""));
    }
    case K::Asset: {
        if (f.fields && v.is_table()) return check_table(c, f.fields, f.n_fields, v, where + ".", false);
        if (!v.is_string()) return c.add(where, f.fields ? "expected text in quotes or a table" : "expected text in quotes");
        const std::string& s = v.as_string().str;
        if (s.compare(0, 6, "stock:") == 0) {
            if (!f.ref) return c.add(where, quoted(s) + " must be a file in this folder (no stock key)");
            if (s.size() > CONTENT_KEY_MAX) return c.add(where, too_long(CONTENT_KEY_MAX));
            if (!is_key(s, f.ref)) c.add(where, quoted(s) + " is not a stock " + f.ref + " key (stock:" + f.ref + "/<name>)");
            return;
        }
        if (s.size() > CONTENT_ASSET_PATH_MAX) return c.add(where, too_long(CONTENT_ASSET_PATH_MAX));
        if (!safe_relative(s)) return c.add(where, quoted(s) + " must be a file inside this folder (a/b.ext, no .. or \\)");
        if (f.ext && !ends_with_ci(s, f.ext)) return c.add(where, quoted(s) + " must be a " + f.ext + " file");
        if (!c.files->count(c.folder + s)) return c.add(where, quoted(s) + " is not in this folder");
        return;
    }
    case K::Table:
        if (!v.is_table()) return c.add(where, "expected a table");
        if (f.fields) check_table(c, f.fields, f.n_fields, v, where + ".", false);
        return;
    }
}

void check_field(Ctx& c, const ContentField& f, const Value& v, const std::string& where) {
    if (!f.max_items) return check_value(c, f, v, where);
    if (!v.is_array()) return c.add(where, "expected a list [ ... ]");
    const auto& a = v.as_array();
    if ((int)a.size() > f.max_items)
        return c.add(where, "at most " + std::to_string(f.max_items) + " entries (has " + std::to_string(a.size()) + ")");
    if ((int)a.size() < f.min_items)
        return c.add(where, "at least " + std::to_string(f.min_items) + (f.min_items == 1 ? " entry" : " entries"));
    for (size_t i = 0; i < a.size(); ++i) check_value(c, f, a[i], where + "[" + std::to_string(i) + "]");
}

void check_table(Ctx& c, const ContentField* fields, size_t n, const Value& v, const std::string& prefix, bool root) {
    const auto& t = v.as_table();
    for (const auto& kv : t) {
        if (root && kv.first == "format") continue;
        if (std::none_of(fields, fields + n, [&](const ContentField& f) { return kv.first == f.name; }))
            c.add(prefix + clipped(kv.first), "unknown key");
    }
    for (size_t i = 0; i < n; ++i) {
        const auto it = t.find(fields[i].name);
        if (it == t.end()) {
            if (fields[i].required) c.add(prefix + fields[i].name, "missing required field");
        } else {
            check_field(c, fields[i], it->second, prefix + fields[i].name);
        }
    }
}

/* The checks across one Digimon table's fields (docs/CONTENT.md), its fields already checked alone: a skeleton is for a
 * model file and each bone's parent comes before it; effect_type names a stock Digimon, whose effect tables are on the
 * disc. A table (a digimon.toml, or an [override."<key>"]) is checked by itself. The skeleton's objects are checked
 * against the model's bytes by the loader (content_registry.cpp). */
void digimon_cross_checks(Ctx& c, const Value& v, const std::string& prefix) {
    const auto& t = v.as_table();
    const auto sk = t.find("skeleton"), model = t.find("model"), effect = t.find("effect_type");
    if (sk != t.end() && sk->second.is_array()) {
        if (model != t.end() && model->second.is_string() && !model->second.as_string().str.compare(0, 6, "stock:"))
            c.add(prefix + "skeleton", "skeleton is for a model file; a stock model lends its own");
        const auto& a = sk->second.as_array();
        for (size_t i = 0; i < a.size() && i < 34; ++i) {
            if (!a[i].is_array() || a[i].as_array().size() != 2 || !a[i].as_array()[1].is_integer()) continue;
            const long long p = a[i].as_array()[1].as_integer();
            if (p < -1 || p > 127 || p < (long long)i) continue;  /* out of range: already said */
            c.add(prefix + "skeleton[" + std::to_string(i) + "]",
                  "parent " + std::to_string(p) + " is not an earlier bone (" +
                      (i ? "-1, or 0 to " + std::to_string(i - 1) : std::string("-1: the first bone has none")) + ")");
        }
    }
    if (effect != t.end() && effect->second.is_string() && effect->second.as_string().str.size() <= CONTENT_KEY_MAX &&
        is_key(effect->second.as_string().str, "digimon") && effect->second.as_string().str.compare(0, 6, "stock:"))
        c.add(prefix + "effect_type", "effect_type must be a stock Digimon (its effect tables are on the disc)");
}

/* Past the string that opens at t[i] (basic, literal, or either multi-line form).
 * An unterminated single-line string stops at the newline; toml11 reports it. */
size_t skip_string(const std::string& t, size_t i) {
    const char q = t[i];
    const std::string three(3, q);
    const bool multi = t.compare(i, 3, three) == 0;
    for (i += multi ? 3 : 1; i < t.size(); ++i) {
        if (q == '"' && t[i] == '\\') {
            ++i;
        } else if (multi && t.compare(i, 3, three) == 0) {
            for (i += 3; i < t.size() && t[i] == q;) ++i;  /* up to two quotes may end the content */
            return i;
        } else if (!multi && (t[i] == q || t[i] == '\n')) {
            return t[i] == q ? i + 1 : i;
        }
    }
    return i;
}

/* toml11 parses and destroys values recursively, with no depth limit, so a deep file
 * overflows the stack: no try can catch that. And its parse time grows with the
 * square of the size of one top-level value. This scan bounds both before toml11
 * sees the text; strings and comments are skipped. Every limit allows its number
 * and refuses anything above it:
 * - levels: every [ and {, plus the extra parts of the dotted key that opens it,
 *   plus the current [table] header's parts ([[array]] headers one more), counted
 *   together, at most CONTENT_TOML_DEPTH;
 * - parts of one dotted key, or of one table header, at most CONTENT_TOML_DEPTH;
 *   only dots in key position count: a value's dots (1.5, a date) are not key parts;
 * - entries of one list or inline table (an inline table's entries are its keys),
 *   at most CONTENT_TOML_ITEMS;
 * - entries at every depth inside one top-level value, at most CONTENT_TOML_VALUE_ITEMS;
 * - those plus every top-level key and header in the file, at most CONTENT_TOML_FILE_ITEMS (or the caller's cap). */
std::string toml_shape_problem(const std::string& t, int file_items = CONTENT_TOML_FILE_ITEMS) {
    const int cap = CONTENT_TOML_DEPTH;
    const auto more = [](const char* what, int n, const char* unit) {
        return std::string(what) + " more than " + std::to_string(n) + " " + unit;
    };
    std::vector<int> open;     /* levels each open [ or { added */
    std::vector<int> items;    /* entries seen in each */
    std::vector<char> expect;  /* each expects an entry next */
    std::vector<char> kind;    /* each one's opening bracket */
    int depth = 0, dots = 0, table = 0, in_value = 0, in_file = 0;
    bool line_start = true, key = true;  /* key: a key may be read here (dots count) */
    for (size_t i = 0; i < t.size();) {
        const char c = t[i];
        if (c == '#') {
            while (i < t.size() && t[i] != '\n') ++i;
            continue;
        }
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
            if (c == '\n') dots = 0, line_start = true, key = key || open.empty();
            ++i;
            continue;
        }
        if (!open.empty() && expect.back() && c != ']' && c != '}' && c != ',') {  /* an entry starts */
            expect.back() = 0;
            if (++items.back() > CONTENT_TOML_ITEMS)
                return more("a list or inline table with", CONTENT_TOML_ITEMS, "entries");
            if (++in_value > CONTENT_TOML_VALUE_ITEMS)
                return more("a top-level value holding", CONTENT_TOML_VALUE_ITEMS, "entries");
            if (++in_file > file_items) return more("a file with", file_items, "values");
        }
        if (c == '"' || c == '\'') {
            i = skip_string(t, i);
            line_start = false;
            continue;
        }
        if (c == '[' && open.empty() && line_start) {  /* a [table] or [[array of tables]] header */
            const bool aot = i + 1 < t.size() && t[i + 1] == '[';
            int hdots = 0;
            for (i += aot ? 2 : 1; i < t.size() && t[i] != ']' && t[i] != '\n';) {
                if (t[i] == '"' || t[i] == '\'') {
                    i = skip_string(t, i);
                    continue;
                }
                if (t[i++] == '.' && ++hdots >= cap) return more("a table header with", cap, "parts");
            }
            table = hdots + 1 + aot;
            if (table > cap) return more("nested", cap, "levels deep");
            if (++in_file > file_items) return more("a file with", file_items, "values");
            while (i < t.size() && t[i] == ']') ++i;
            line_start = false;
            continue;
        }
        line_start = false;
        if (c == '.') {
            if (key && ++dots >= cap) return more("a dotted key with", cap, "parts");
        } else if (c == '[' || c == '{') {
            open.push_back(dots + 1);
            items.push_back(0);
            expect.push_back(1);
            kind.push_back(c);
            depth += dots + 1;
            dots = 0;
            key = c == '{';
        } else if (c == ']' || c == '}') {
            if (!open.empty()) {
                depth -= open.back();
                open.pop_back(), items.pop_back(), expect.pop_back(), kind.pop_back();
                if (open.empty()) in_value = 0;
            }
            dots = 0;
            key = false;
        } else if (c == ',') {
            if (!expect.empty()) expect.back() = 1;
            dots = 0;
            key = !kind.empty() && kind.back() == '{';
        } else if (c == '=') {
            key = false;
            if (open.empty() && ++in_file > file_items)  /* a top-level key */
                return more("a file with", file_items, "values");
        }
        if (table + depth + dots > cap) return more("nested", cap, "levels deep");
        ++i;
    }
    return "";
}

/* Parses and checks one file; returns the parsed root when it parsed. */
bool check_file(Ctx& c, const ContentType& type, const fs::path& file, Value& root) {
    try {
        /* toml11's parse time grows faster than the file, so the size is capped first. */
        std::error_code ec;
        const auto size = fs::file_size(file, ec);
        std::ifstream in(file, std::ios::binary);
        if (ec || !in) {
            c.add("", "cannot read the file");
            return false;
        }
        if (size > CONTENT_TOML_MAX_BYTES) {
            c.add("", "larger than " + std::to_string(CONTENT_TOML_MAX_BYTES / 1024) + " KiB");
            return false;
        }
        std::string text(CONTENT_TOML_MAX_BYTES + 1, '\0');
        in.read(&text[0], (std::streamsize)text.size());
        text.resize((size_t)in.gcount());
        if (text.size() > CONTENT_TOML_MAX_BYTES) {  /* grew since file_size */
            c.add("", "larger than " + std::to_string(CONTENT_TOML_MAX_BYTES / 1024) + " KiB");
            return false;
        }
        const std::string shape = toml_shape_problem(text);
        if (!shape.empty()) {
            c.add("", shape);
            return false;
        }
        std::istringstream is(text);
        root = toml::parse<toml::discard_comments, std::map, std::vector>(is, c.path);
    } catch (const toml::exception& e) {
        const std::string what = e.what();
        c.add("", "line " + std::to_string(e.location().line()) + ": not valid TOML: " + what.substr(0, what.find('\n')));
        return false;
    } catch (const std::exception& e) {
        const std::string what = e.what();
        c.add("", "not valid TOML: " + what.substr(0, what.find('\n')));
        return false;
    }
    try {
        const auto& t = root.as_table();
        const auto fmt = t.find("format");
        if (fmt == t.end()) {
            c.add("format", "missing required field");
        } else if (!fmt->second.is_integer() || fmt->second.as_integer() < 1) {
            c.add("format", "expected a whole number from 1");
        } else if (fmt->second.as_integer() > type.version) {
            c.add("format", "format " + std::to_string(fmt->second.as_integer()) + " needs a newer port (this port reads " +
                                type.type + " format " + std::to_string(type.version) + ")");
            return true;  /* newer fields would read as unknown keys */
        }
        check_table(c, type.fields, type.n, root, "", true);
        if (!std::strcmp(type.type, "digimon")) digimon_cross_checks(c, root, "");
        /* The finisher is the last entry of the game's 16-entry move list (params.h:30). */
        if (!std::strcmp(type.type, "digimon") && t.count("finisher") && t.count("moves") &&
            t.at("moves").is_array() && t.at("moves").as_array().size() >= 16)
            c.add("moves", "16 moves plus the finisher is more than the game's 16-entry move list");
    } catch (const std::exception& e) {
        c.add("", std::string("cannot check: ") + e.what());
    }
    return true;
}

}  // namespace

/* A top-level Str field's value, only when it passes that field's own checks (length
 * cap, then format), so nothing reads a pack string the validator refused. */
std::string content_checked_str(const ContentValue& root, const ContentType& type, const char* key) {
    const auto& t = root.as_table();
    const auto it = t.find(key);
    if (it == t.end() || !it->second.is_string()) return {};
    const std::string& s = it->second.as_string().str;
    for (size_t i = 0; i < type.n; ++i) {
        const ContentField& f = type.fields[i];
        if (std::strcmp(f.name, key) || f.kind != K::Str) continue;
        if ((long long)s.size() < f.min || (long long)s.size() > f.max || (f.check && !f.check(s))) return {};
        return s;
    }
    return {};
}

std::string content_too_large(size_t max_bytes) { return "larger than " + std::to_string(max_bytes / 1024) + " KiB"; }

bool content_parse_toml(const std::string& text, ContentValue* root, std::string* err, size_t max_bytes,
                        int max_file_items) {
    if (text.size() > max_bytes) return *err = content_too_large(max_bytes), false;
    const std::string shape = toml_shape_problem(text, max_file_items);
    if (!shape.empty()) return *err = shape, false;
    try {
        std::istringstream is(text);
        *root = toml::parse<toml::discard_comments, std::map, std::vector>(is, "record");
        return true;
    } catch (const std::exception& e) {
        const std::string what = e.what();
        return *err = "not valid TOML: " + what.substr(0, what.find('\n')), false;
    }
}

bool content_check_file(const ContentType& type, const std::string& file, const std::string& pack,
                        const std::string& path, const std::string& folder, const std::set<std::string>& files,
                        ContentValue* root, std::vector<ContentProblem>* out) {
    Ctx c{pack, path, &files, folder, out};
    return check_file(c, type, fs::u8path(file), *root);
}

namespace {
/* where: the field in messages; field: its name in the override */
void override_fields(Ctx& c, const ContentField* fields, size_t n, const Value& t, const std::string& where,
                     const std::string& field, std::vector<ContentLeaf>* leaves) {
    for (const auto& kv : t.as_table()) {
        const ContentField* f = std::find_if(fields, fields + n, [&](const ContentField& x) { return kv.first == x.name; });
        const std::string name = clipped(kv.first);
        if (f == fields + n) {
            c.add(where + name, "unknown key");
        } else if (f->kind == K::Table && f->fields && !f->max_items && kv.second.is_table()) {
            override_fields(c, f->fields, f->n_fields, kv.second, where + name + ".", field + name + ".", leaves);
        } else {
            const size_t before = c.out->size();
            check_field(c, *f, kv.second, where + name);
            if (c.out->size() == before) leaves->push_back({field + name, f, &kv.second});
        }
    }
}
}  // namespace

void content_check_override(const ContentType& type, const ContentValue& table, const std::string& pack,
                            const std::string& prefix, const std::set<std::string>& files,
                            std::vector<ContentLeaf>* leaves, std::vector<ContentProblem>* out) {
    Ctx c{pack, "pack.toml", &files, "", out};
    try {
        if (!table.is_table()) return c.add(prefix, "expected a table");
        override_fields(c, type.fields, type.n, table, prefix + ".", "", leaves);
        if (!std::strcmp(type.type, "digimon")) digimon_cross_checks(c, table, prefix + ".");
    } catch (const std::exception& e) {
        c.add(prefix, std::string("cannot check: ") + e.what());
    }
}

void content_field_refs(const ContentField& f, const ContentValue& v, const std::string& where,
                        std::vector<std::pair<std::string, std::string>>* out) {
    if (f.max_items && v.is_array()) {
        ContentField one = f;
        one.max_items = 0;
        const auto& a = v.as_array();
        for (size_t i = 0; i < a.size(); ++i) content_field_refs(one, a[i], where + "[" + std::to_string(i) + "]", out);
    } else if ((f.kind == K::Table || f.kind == K::Ref || f.kind == K::Asset || f.kind == K::Bool) && f.fields &&
               v.is_table()) {
        for (size_t i = 0; i < f.n_fields; ++i) {
            const auto it = v.as_table().find(f.fields[i].name);
            if (it != v.as_table().end()) content_field_refs(f.fields[i], it->second, where + "." + f.fields[i].name, out);
        }
    } else if ((f.kind == K::Ref && v.is_string()) ||
               (f.kind == K::Asset && v.is_string() && v.as_string().str.compare(0, 6, "stock:") == 0)) {
        out->push_back({where, v.as_string().str});
    }
}

/* ---- JSON Schema -------------------------------------------------------- */

namespace {
std::string js(const std::string& s) {
    std::string o = "\"";
    for (const char ch : s) {
        if (ch == '"' || ch == '\\') o += '\\';
        o += ch;
    }
    return o + "\"";
}

std::string schema_object(const ContentField* fields, size_t n, int format_max);

std::string schema_value(const ContentField& f) {
    switch (f.kind) {
    case K::Int:
        return "{\"type\":\"integer\",\"minimum\":" + std::to_string(f.min) + ",\"maximum\":" + std::to_string(f.max) + "}";
    case K::Str:
    case K::Text: {
        std::string o = "{\"type\":\"string\"";
        if (f.min) o += ",\"minLength\":" + std::to_string(f.min);
        o += ",\"maxLength\":" + std::to_string(f.max);  /* bytes in TOML; characters here */
        if (f.ref) o += ",\"pattern\":" + js(f.ref);
        return o + "}";
    }
    case K::IntPair:
        return "{\"type\":\"array\",\"minItems\":2,\"maxItems\":2,\"items\":{\"type\":\"integer\",\"minimum\":" +
               std::to_string(f.min) + ",\"maximum\":" + std::to_string(f.max) + "}}";
    case K::Bool:
        return f.fields ? "{\"anyOf\":[{\"type\":\"boolean\"}," + schema_object(f.fields, f.n_fields, 0) + "]}"
                        : "{\"type\":\"boolean\"}";
    case K::Enum: {
        std::string o = "{\"enum\":[";
        for (const char* const* e = f.values; *e; ++e) o += (e == f.values ? "" : ",") + js(*e);
        return o + "]}";
    }
    case K::Ref: {
        const std::string pack_key = std::string("[a-z0-9]+(\\.[a-z0-9]+)*:") + f.ref + "/[a-z0-9_]+";
        const std::string key = "{\"type\":\"string\",\"maxLength\":" + std::to_string(CONTENT_KEY_MAX) + ",\"pattern\":" +
                                js(!std::strcmp(f.ref, "map") ? "^(" + pack_key + "|stock:map/[A-Z0-9_]+(\\.[0-9]{1,3})?)$"
                                                              : "^" + pack_key + "$") + "}";
        const std::string table = f.fields ? "," + schema_object(f.fields, f.n_fields, 0) : "";
        if (f.max < f.min) return table.empty() ? key : "{\"anyOf\":[" + key + table + "]}";
        return "{\"anyOf\":[" + key + ",{\"type\":\"integer\",\"minimum\":" + std::to_string(f.min) +
               ",\"maximum\":" + std::to_string(f.max) + "}" + table + "]}";
    }
    case K::Asset: {
        const std::string text = "{\"type\":\"string\",\"maxLength\":" + std::to_string(CONTENT_ASSET_PATH_MAX) + "}";
        return f.fields ? "{\"anyOf\":[" + text + "," + schema_object(f.fields, f.n_fields, 0) + "]}" : text;
    }
    case K::Table:
        return f.fields ? schema_object(f.fields, f.n_fields, 0) : "{\"type\":\"object\"}";
    }
    return "{}";
}

std::string schema_field(const ContentField& f) {
    std::string v = schema_value(f);
    if (f.max_items)
        v = "{\"type\":\"array\",\"minItems\":" + std::to_string(f.min_items) + ",\"maxItems\":" +
            std::to_string(f.max_items) + ",\"items\":" + v + "}";
    return v.substr(0, v.size() - 1) + ",\"description\":" + js(f.source) + "}";
}

std::string schema_object(const ContentField* fields, size_t n, int format_max) {
    std::string props, req;
    if (format_max) {
        props = "\"format\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":" + std::to_string(format_max) + "}";
        req = "\"format\"";
    }
    for (size_t i = 0; i < n; ++i) {
        props += (props.empty() ? "" : ",\n") + js(fields[i].name) + ":" + schema_field(fields[i]);
        if (fields[i].required) req += (req.empty() ? "" : ",") + js(fields[i].name);
    }
    return "{\"type\":\"object\",\"properties\":{\n" + props + "},\"required\":[" + req + "],\"additionalProperties\":false}";
}
}  // namespace

std::string content_json_schema(const ContentType& type) {
    const std::string body = schema_object(type.fields, type.n, type.version);
    return "{\"$schema\":\"https://json-schema.org/draft/2020-12/schema\",\"title\":" +
           js(std::string(type.file) + " format " + std::to_string(type.version)) + "," + body.substr(1) + "\n";
}
