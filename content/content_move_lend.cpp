/* A pack move in a fight: the lend, the restore and the effect (content_move_lend.h). */
#include "content_move_lend.h"
#include "content_assets.h"
#include "content_moves.h"
#include "content_registry.h"
#include "content_slots.h"

#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_moves.h"

#include <algorithm>
#include <cstdio>
#include <map>
#include <string>
#include <vector>

const ContentRegistry* dw_content_registry();  /* dw_content.cpp: null while dw.content is inert */

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t MOVE_DATA = 0x8012623Cu, MOVE_NAMES = 0x80126054u;  /* Move[122], char*[122] */
constexpr uint32_t PARTNER = 0x801557A8u;  /* the partner entity: animPtr +8, stats.base.moves[4] +0x44 */
constexpr uint32_t ANIM_PTR = 8, MOVES = 0x44;
constexpr uint32_t LEND = A + CONTENT_OFF_MOVE_LEND, NAMES = A + CONTENT_OFF_MOVE_LEND_NAMES;
constexpr uint32_t ALIAS = A + CONTENT_OFF_MOVE_ALIAS, ALIAS_END = ALIAS + CONTENT_ROWS_MOVE_ALIAS * CONTENT_STRIDE_MOVE_ALIAS;
constexpr uint32_t CHAR_EQUIP = A + CONTENT_OFF_CHAR_EQUIP, VS_EQUIP = A + CONTENT_OFF_VS_EQUIP;
constexpr uint32_t FOUGHT = A + CONTENT_OFF_MOVE_FOUGHT;  /* u8 count, pad, then {u8 L, u8 pad, u16 move index} */
constexpr int MAX_FOUGHT = (int)(CONTENT_STRIDE_MOVE_FOUGHT - 4) / 4;
static_assert(CONTENT_MOVE_UNKNOWN >= DW_MOVE_FIRST_EXTRA + CONTENT_ROWS_LEARNED_EXTRA * 8, "no move holds it");
constexpr uint32_t CURRENT_SCREEN = 0x80134DA8u;  /* u8: the map loadMap last loaded (src/main/map.c:4088) */
constexpr uint32_t ENTRIES = 0x3E;  /* animation table entries 0..0x2E + 15, u32 offsets from the table (anim.c:212-218) */
constexpr int MAX_LENDS = (int)CONTENT_ROWS_MOVE_LEND - 1;
static_assert(CONTENT_STRIDE_MOVE_ALIAS >= ENTRIES * 4, "a MOVE_ALIAS row holds a whole table");
static_assert(CONTENT_ROWS_MOVE_LEND_NAMES >= (uint32_t)MAX_LENDS, "a name row per record");
static_assert(CONTENT_OFF_MOVE_LEND < CONTENT_OFF_MOVE_LEND_NAMES && CONTENT_OFF_MOVE_LEND_NAMES < CONTENT_OFF_MOVE_EQUIP,
              "content_move_across_fill keeps [MOVE_LEND, MOVE_EQUIP)");
constexpr const char* EFEDAT = "\\ETCHI\\EFEDAT.EFE";  /* 10 sectors per effect (src/main/efe.c:1043-1052) */

bool ram(uint32_t p) { return p >= 0x80000000u && p < 0x80200000u; }
uint32_t row_of(int t) { return A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA + 35; }

void log_line(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

void write_bytes(uint32_t at, const uint8_t* b, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i)
        if (psx_mod_read_byte(at + i) != b[i]) psx_mod_write_byte(at + i, b[i]);
}

bool pristine(const StockCatalog& st) { return st.move_data.size() >= 0x3A * 16 && st.move_names.size() >= 0x3A; }

/* Species t's entry (a bound slot's pack Digimon, or a stock Digimon a pack overrides), or nullptr. */
const ContentEntry* entry_of(const ContentRegistry& reg, int t) {
    if (t >= (int)CONTENT_N_STOCK) return content_slot_entry((uint8_t)t);
    if ((size_t)t >= reg.stock.digimon.size()) return nullptr;
    return content_find(&reg, ("stock:digimon/" + reg.stock.digimon[t]).c_str());
}

/* The slots of species t's row its own `moves` holds pack moves at (0xFF at rest): key -> slot. Only the slots the row
 * kept (content_moves_kept): a pack move dropped past the model's animations has none, and lends as any other. */
std::vector<std::pair<std::string, int>> own_slots(const ContentRegistry& reg, int t) {
    std::vector<std::pair<std::string, int>> out;
    const ContentEntry* e = entry_of(reg, t);
    const ContentFields f = e ? content_fields(*e) : ContentFields{};
    const ContentValue* moves = content_field(f, "moves");
    if (!moves || !moves->is_array()) return out;
    const size_t keep = (size_t)content_moves_kept(t);
    for (size_t i = 0; i < moves->as_array().size() && i < keep; ++i) {
        const ContentValue& m = moves->as_array()[i];
        if (m.is_string() && m.as_string().str.compare(0, 6, "stock:") && psx_mod_read_byte(row_of(t) + (uint32_t)i) == 0xFF)
            out.emplace_back(m.as_string().str, (int)i);
    }
    return out;
}

/* mv's effect into b (b null: only whether it reads): its file through content_finisher_effect_bytes' checks, or its
 * stock entry's 10 sectors of EFEDAT, which the file must hold whole. */
bool effect_of(const ContentRegistry* reg, const ContentMove& mv, std::vector<uint8_t>* b) {
    std::vector<uint8_t> probe;
    if (!mv.effect_file.empty()) {
        const ContentEntry* e = content_find(reg, mv.key.c_str());
        return e && content_finisher_effect_bytes(*e, mv.effect_file, b ? b : &probe, "effect");
    }
    uint32_t lba = 0, size = 0;
    if (mv.effect_stock < 0 || !psx_mod_disc_file_extent(EFEDAT, &lba, &size) ||
        (uint32_t)(mv.effect_stock + 1) * CONTENT_EFFECT_MAX > size)
        return false;
    if (!b) return true;
    b->resize(CONTENT_EFFECT_MAX);
    return psx_mod_read_disc_sectors(lba + (uint32_t)mv.effect_stock * 10, 10, b->data()) != 0;
}

void failed(const ContentMove& mv, int slot, const char* why) {
    psx_mod_counter_add("content.move.lend_failed", 1);
    log_line("ERROR: " + mv.key + " (equip slot " + std::to_string(slot) + "): " + why + "; the slot fights empty");
}
}  // namespace

int content_moves_kept(int t) try {
    const ContentRegistry* reg = dw_content_registry();
    const ContentEntry* e = reg && t >= 0 && t < (int)CONTENT_N_ROWS ? entry_of(*reg, t) : nullptr;
    const ContentFields f = e ? content_fields(*e) : ContentFields{};
    if (!content_field(f, "moves")) return 16;  /* no list of its own: no pack move in it */
    const int slots = t >= (int)CONTENT_N_STOCK ? content_lender_move_slots(-1, e, content_field(f, "model"))
                                                : content_lender_move_slots(t, e, nullptr);  /* it keeps its own model */
    if (slots < 0) return 16;  /* plan_entry dropped nothing */
    bool fin = false;          /* plan_entry's finisher, kept last (a fight's finisher lend keeps it in 0x3A-0x70) */
    for (uint32_t i = 0; i < 16; ++i) {
        const uint8_t b = psx_mod_read_byte(row_of(t) + i);
        fin = fin || (b >= 0x3A && b <= 0x70);
    }
    return std::max(0, std::min(16, slots - (int)fin));
} catch (...) {
    return 16;
}

int content_move_fought(uint8_t L) {
    const int n = std::min<int>(psx_mod_read_byte(FOUGHT), MAX_FOUGHT);
    for (int i = 0; i < n; ++i)
        if (psx_mod_read_byte(FOUGHT + 4 + 4u * (uint32_t)i) == L) return psx_mod_read_half(FOUGHT + 6 + 4u * (uint32_t)i);
    return 0;
}

void content_move_fought_clear(void) {
    for (uint32_t o = 0; o < CONTENT_STRIDE_MOVE_FOUGHT; o += 4)
        if (psx_mod_read_word(FOUGHT + o)) psx_mod_write_word(FOUGHT + o, 0);
}

void content_move_restore(bool fought) {
    const ContentRegistry* reg = dw_content_registry();
    const int n = std::min<int>(psx_mod_read_byte(LEND), MAX_LENDS);
    if (!reg || !n) return;
    const StockCatalog& st = reg->stock;
    if (fought) content_move_fought_clear();
    for (int r = 1; r <= n; ++r) {
        const uint32_t rec = LEND + (uint32_t)r * 16;
        const uint8_t L = psx_mod_read_byte(rec), t = psx_mod_read_byte(rec + 1), k = psx_mod_read_byte(rec + 2);
        const int count = psx_mod_read_byte(FOUGHT);
        if (fought && count < MAX_FOUGHT && !content_move_fought(L)) {  /* fighters sharing one L: one entry */
            const uint32_t e = FOUGHT + 4 + 4u * (uint32_t)count;
            psx_mod_write_byte(e, L);
            psx_mod_write_half(e + 2, psx_mod_read_half(rec + 4));
            psx_mod_write_byte(FOUGHT, (uint8_t)(count + 1));
        }
        const uint8_t old = psx_mod_read_byte(rec + 3), slot = psx_mod_read_byte(rec + 7);
        const uint32_t own = psx_mod_read_word(rec + 8), ent = psx_mod_read_word(rec + 12);
        if (t < CONTENT_N_ROWS && k < 16) write_bytes(row_of(t) + k, &old, 1);
        if (L < 0x3A && pristine(st)) {
            write_bytes(MOVE_DATA + L * 16u, st.move_data.data() + L * 16u, 16);
            if (psx_mod_read_word(MOVE_NAMES + L * 4u) != st.move_names[L]) psx_mod_write_word(MOVE_NAMES + L * 4u, st.move_names[L]);
        }
        if (ram(ent) && slot < 4 && k < 16) {  /* only what the lend wrote: an entity re-made since keeps its own */
            if (psx_mod_read_byte(ent + MOVES + slot) == 0x2E + k) psx_mod_write_byte(ent + MOVES + slot, 0xFF);
            const uint32_t p = psx_mod_read_word(ent + ANIM_PTR);
            if (p >= ALIAS && p < ALIAS_END) psx_mod_write_word(ent + ANIM_PTR, own);
        }
    }
    for (uint32_t o = 0; o < (uint32_t)(n + 1) * 16; o += 4) psx_mod_write_word(LEND + o, 0);
    psx_mod_counter_add("content.move.restore", 1);
}

void content_move_lend(const int* types, const uint32_t* entities, const LendSource* sources, int count) {
    const ContentRegistry* reg = dw_content_registry();
    if (!reg) return;
    content_move_restore();
    if (count <= 0 || !pristine(reg->stock)) return;
    struct Want {
        int fighter, slot, index;
        const ContentMove* mv;
    };
    std::vector<Want> want;
    const bool map_ok = psx_mod_read_half(CHAR_EQUIP) == psx_mod_read_byte(CURRENT_SCREEN);
    for (int i = 0; i < count; ++i) {
        const LendSource s = sources[i];
        if (!ram(entities[i]) || types[i] < 0 || types[i] >= (int)CONTENT_N_ROWS) continue;
        for (int k = 0; k < 4; ++k) {
            int index = 0;
            const bool empty = psx_mod_read_byte(entities[i] + MOVES + (uint32_t)k) == 0xFF;
            if (s.kind == LendSource::Partner && entities[i] == PARTNER && k < 3) index = dw_move_equipped(k);
            else if (!empty) continue;
            else if (s.kind == LendSource::Record && map_ok && s.index < 8)
                index = psx_mod_read_half(CHAR_EQUIP + 4 + (uint32_t)(s.index * 4 + k) * 2);
            else if (s.kind == LendSource::Versus && s.index < CONTENT_ROWS_VS_EQUIP && k < 3)
                index = psx_mod_read_half(VS_EQUIP + (uint32_t)s.index * CONTENT_STRIDE_VS_EQUIP + (uint32_t)k * 2);
            if (const ContentMove* mv = index ? dw_move_pack((uint32_t)index) : nullptr) want.push_back({i, k, index, mv});
        }
    }
    if (want.empty()) return;
    /* 1. The evolution guard, then 2. the pool: the fighters' equipped techniques (entityGetTechFromAnim's raw read;
     * its one special case, type 0x3C anim 0x3C, is a finisher), and per species the slots any fighter of it equips. */
    struct Species {
        uint8_t row[16];
        std::vector<std::pair<std::string, int>> own;
        bool taken[16] = {}, held[16] = {};
        uint32_t tab = 0, base = 0;  /* its MOVE_ALIAS row, and the table it was copied from */
    };
    std::map<int, Species> sp;
    bool eq[0x3A] = {};
    for (int i = 0; i < count; ++i) {
        if (!ram(entities[i]) || types[i] < 0 || types[i] >= (int)CONTENT_N_ROWS) continue;
        Species& S = sp[types[i]];
        for (uint32_t j = 0; j < 4; ++j) {
            const uint8_t a = psx_mod_read_byte(entities[i] + MOVES + j);
            if (a < 0x2E || a >= 0x2E + 16) continue;
            const uint8_t tech = psx_mod_read_byte(row_of(types[i]) + (a - 0x2E));
            if (tech == 0xFF) {
                psx_mod_write_byte(entities[i] + MOVES + j, 0xFF);
                continue;
            }
            if (tech < 0x3A) eq[tech] = true;
            S.held[a - 0x2E] = true;
        }
    }
    for (auto& [t, S] : sp) {
        for (uint32_t i = 0; i < 16; ++i) S.row[i] = psx_mod_read_byte(row_of(t) + i);
        S.own = own_slots(*reg, t);
        for (const auto& o : S.own) S.taken[o.second] = true;  /* each pack move's own slot is its alone */
    }
    uint8_t Ls[16];
    const int nL = content_move_pick(eq, std::min<int>((int)want.size(), 16), Ls);
    std::vector<uint32_t> orig(count);  /* each fighter's own animPtr, before any repoint */
    for (int i = 0; i < count; ++i) orig[i] = ram(entities[i]) ? psx_mod_read_word(entities[i] + ANIM_PTR) : 0;
    struct Lent {
        uint8_t L, k, old;
        int src;
    };
    std::map<std::pair<int, int>, Lent> lent;  /* (species, move index): one L and one slot k for the species' fighters */
    uint32_t next_alias = ALIAS;
    int n = 0, nextL = 0, names = 0;
    for (const Want& w : want) {
        const ContentMove& mv = *w.mv;
        const int t = types[w.fighter];
        const uint32_t e = entities[w.fighter];
        Species& S = sp[t];
        if (n >= MAX_LENDS) {
            failed(mv, w.slot, "every lend record is taken");
            continue;
        }
        if (!effect_of(reg, mv, nullptr)) {  /* before anything is written: the move would cast another's effect */
            failed(mv, w.slot, "its effect cannot be read");
            continue;
        }
        auto it = lent.find({t, w.index});
        int k = -1, src = it == lent.end() ? -1 : it->second.src;
        uint8_t old = 0xFF;
        if (it == lent.end()) {
            for (const auto& o : S.own)
                if (o.first == mv.key) k = o.second;
            if (k < 0) {
                for (int i = 0; i < 16 && src < 0; ++i)
                    if (mv.animation >= 0 && S.row[i] == mv.animation) src = i;
                if (src < 0) {
                    failed(mv, w.slot, "its animation move is not in the species' move list");
                    continue;
                }
                for (int i = 0; i < 16 && k < 0; ++i)
                    if (S.row[i] == 0xFF && !S.taken[i]) k = i;
                for (int i = 15; i >= 0 && k < 0; --i)  /* a full row: borrow the last slot no fighter of it equips */
                    if (!S.taken[i] && !S.held[i]) k = i, old = S.row[i];
                if (k < 0) {
                    failed(mv, w.slot, "its species' move list has no slot to lend");
                    continue;
                }
            }
        }
        if (src >= 0 && (!ram(orig[w.fighter]) || (!S.tab && next_alias >= ALIAS_END))) {
            failed(mv, w.slot, !ram(orig[w.fighter]) ? "the fighter has no animation table" : "no alias row is free");
            continue;
        }
        if (it == lent.end()) {
            if (nextL >= nL) {
                failed(mv, w.slot, "no technique number is free");
                continue;
            }
            const uint8_t L = Ls[nextL++];
            S.taken[k] = true;
            write_bytes(MOVE_DATA + L * 16u, mv.row, 16);
            const uint32_t name = NAMES + (uint32_t)names++ * CONTENT_STRIDE_MOVE_LEND_NAMES;
            uint8_t nb[CONTENT_STRIDE_MOVE_LEND_NAMES] = {};
            std::copy_n(mv.name_game.begin(), std::min<size_t>(mv.name_game.size(), sizeof nb - 1), nb);
            write_bytes(name, nb, sizeof nb);
            psx_mod_write_word(MOVE_NAMES + L * 4u, name);
            psx_mod_write_byte(row_of(t) + (uint32_t)k, L);
            it = lent.emplace(std::make_pair(t, w.index), Lent{L, (uint8_t)k, old, src}).first;
        }
        const Lent& l = it->second;
        if (l.src >= 0) {  /* 4. the alias: one table copy for the species, rebased; entry 0x2E + k plays src's */
            const auto rebased = [&](uint32_t v) { return v ? v + S.base - S.tab : 0; };
            if (!S.tab) {
                S.tab = next_alias, S.base = orig[w.fighter];
                next_alias += CONTENT_STRIDE_MOVE_ALIAS;
                for (uint32_t i = 0; i < ENTRIES; ++i) psx_mod_write_word(S.tab + i * 4, rebased(psx_mod_read_word(S.base + i * 4)));
            }
            psx_mod_write_word(S.tab + (0x2Eu + l.k) * 4, rebased(psx_mod_read_word(S.base + (0x2Eu + l.src) * 4)));
            psx_mod_write_word(e + ANIM_PTR, S.tab);
        }
        psx_mod_write_byte(e + MOVES + (uint32_t)w.slot, (uint8_t)(0x2E + l.k));
        ++n;
        const uint32_t rec = LEND + (uint32_t)n * 16;
        const uint8_t b[8] = {l.L, (uint8_t)t, l.k, l.old, (uint8_t)w.index, (uint8_t)(w.index >> 8), (uint8_t)w.fighter,
                              (uint8_t)w.slot};
        write_bytes(rec, b, 8);
        psx_mod_write_word(rec + 8, orig[w.fighter]);
        psx_mod_write_word(rec + 12, e);
        psx_mod_write_byte(LEND, (uint8_t)n);  /* each record counts at once: dw_move_equipped keeps its slot live */
    }
    if (n) psx_mod_counter_add("content.move.lend", (uint32_t)n);
}

bool content_move_effect(int efe_id, uint32_t buf) try {
    const ContentRegistry* reg = dw_content_registry();
    const int n = std::min<int>(psx_mod_read_byte(LEND), MAX_LENDS);
    for (int r = 1; reg && r <= n; ++r) {
        const uint32_t rec = LEND + (uint32_t)r * 16;
        const uint8_t L = psx_mod_read_byte(rec);
        if (0x100 + L != efe_id) continue;
        const ContentMove* mv = dw_move_pack(psx_mod_read_half(rec + 4));
        std::vector<uint8_t> b;
        if (!mv || !effect_of(reg, *mv, &b)) {
            psx_mod_counter_add("content.move.effect_failed", 1);
            log_line("ERROR: move id " + std::to_string(L) + " (" + (mv ? mv->key : std::string("?")) +
                     "): its effect could not be read or its header does not fit it; stock effect " +
                     std::to_string(efe_id) + " plays instead");
            return false;
        }
        b.resize(CONTENT_EFFECT_MAX, 0);
        for (int i = 0; i < 4; ++i) b[0x30 + i] = (uint8_t)((uint32_t)efe_id >> (8 * i));
        for (uint32_t i = 0; i < CONTENT_EFFECT_MAX; i += 4)
            psx_mod_write_word(buf + i, b[i] | b[i + 1] << 8 | b[i + 2] << 16 | (uint32_t)b[i + 3] << 24);
        psx_mod_counter_add("content.move.effect", 1);
        return true;
    }
    return false;
} catch (...) {
    return false;
}

void content_move_across_fill(void (*fill)(void)) {
    const uint32_t lo = LEND, hi = A + CONTENT_OFF_MOVE_EQUIP;
    std::vector<uint32_t> keep;
    for (uint32_t p = lo; p < hi; p += 4) keep.push_back(psx_mod_read_word(p));
    for (uint32_t p = ALIAS; p < ALIAS_END; p += 4) keep.push_back(psx_mod_read_word(p));
    for (uint32_t o = 0; o < CONTENT_STRIDE_MOVE_FOUGHT; o += 4) keep.push_back(psx_mod_read_word(FOUGHT + o));
    fill();
    size_t i = 0;
    for (uint32_t p = lo; p < hi; p += 4) psx_mod_write_word(p, keep[i++]);
    for (uint32_t p = ALIAS; p < ALIAS_END; p += 4) psx_mod_write_word(p, keep[i++]);
    for (uint32_t o = 0; o < CONTENT_STRIDE_MOVE_FOUGHT; o += 4) psx_mod_write_word(FOUGHT + o, keep[i++]);
    for (int f = 0; f < std::min<int>(psx_mod_read_byte(FOUGHT), MAX_FOUGHT); ++f)  /* L kept, the index unknown */
        psx_mod_write_half(FOUGHT + 6 + 4u * (uint32_t)f, CONTENT_MOVE_UNKNOWN);
    const int n = std::min<int>(psx_mod_read_byte(LEND), MAX_LENDS);
    for (int r = 1; r <= n; ++r) {  /* the refilled rows lent again; each record keeps the fresh byte to restore */
        const uint32_t rec = LEND + (uint32_t)r * 16;
        const uint8_t t = psx_mod_read_byte(rec + 1), k = psx_mod_read_byte(rec + 2);
        if (t >= CONTENT_N_ROWS || k >= 16) continue;
        int first = r;  /* fighters of one species sharing a slot: the first record's fresh byte is theirs too */
        for (int q = 1; q < r && first == r; ++q)
            if (psx_mod_read_byte(LEND + (uint32_t)q * 16 + 1) == t && psx_mod_read_byte(LEND + (uint32_t)q * 16 + 2) == k)
                first = q;
        psx_mod_write_byte(rec + 3, first < r ? psx_mod_read_byte(LEND + (uint32_t)first * 16 + 3)
                                              : psx_mod_read_byte(row_of(t) + k));
        psx_mod_write_byte(row_of(t) + k, psx_mod_read_byte(rec));
    }
}
