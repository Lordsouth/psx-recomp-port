/* Pack flags and call ids: see content_flags.h. */
#include "content_flags.h"

#include "content_saves.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_evolution.h"
#include "../dw_moves.h"

#include <algorithm>
#include <cstdio>

namespace {
#define GET_TRIGGER_OFFSET 0x80106CA8u  /* getTriggerOffset (a #define: gen_content_core.py check_hooked reads it) */
/* Its callers' return addresses, one jal each (docs/GAME.md 4.8) */
constexpr uint32_t RA_TEST = 0x80106450u;   /* isTriggerSet */
constexpr uint32_t RA_SET = 0x801065D4u;    /* setTrigger */
constexpr uint32_t RA_UNSET = 0x80106610u;  /* unsetTrigger */
constexpr uint32_t SCRATCH = CONTENT_ARENA_BASE + CONTENT_OFF_FLAG_SCRATCH;
constexpr uint32_t BITS = CONTENT_ARENA_BASE + CONTENT_OFF_FLAG_BITS;
static_assert(CONTENT_FLAG_MAX == CONTENT_ROWS_FLAG_BITS * CONTENT_STRIDE_FLAG_BITS * 8, "a bit per flag fills FLAG_BITS");

const ContentRegistry* g_reg;

bool compare(int32_t v, Cmp cmp, int32_t to) {
    switch (cmp) {
        case Cmp::Eq: return v == to;
        case Cmp::Ne: return v != to;
        case Cmp::Lt: return v < to;
        case Cmp::Le: return v <= to;
        case Cmp::Gt: return v > to;
        case Cmp::Ge: return v >= to;
    }
    return false;
}

/* A variable: the registry gave every name a row (content_registry.cpp refuse_storage), so this fails only past that:
 * a record or the debug command filled the pack's rows first. Said and counted, never thrown. */
void write(const std::string& pack, const std::string& name, int32_t value) {
    std::string why;
    if (content_var_set(pack, name, value, &why)) return;
    psx_mod_counter_add("content.flag.write_failed", 1);
    std::printf("dw.content: ERROR: %s %s = %d not written: %s\n", pack.c_str(), name.c_str(), (int)value, why.c_str());
    std::fflush(stdout);
}

int ov_trigger_offset(struct CPUState* cpu) {
    const uint32_t id = cpu->gpr[4] & 0xFFFFu;
    if (id < (uint32_t)CALL_BAND || !g_reg || !dw_content_ready()) return 0;  /* a stock trigger: the stock arithmetic */
    const uint32_t ra = cpu->gpr[31];
    const bool set = ra == RA_SET, unset = ra == RA_UNSET;
    /* by caller (verify_maps.py flags): an override runs before any backend, so there is no body phase to count */
    psx_mod_counter_add(set ? "content.flag.set" : unset ? "content.flag.unset" : ra == RA_TEST ? "content.flag.test"
                                                                                                : "content.flag.other", 1);
    bool bit = false;
    if (id - CALL_BAND < g_reg->calls.size()) {
        const CallEntry& c = g_reg->calls[id - CALL_BAND];
        const std::string& pack = g_reg->packs[(size_t)c.pack - 1].id;
        int32_t v = 0;  /* a variable's value (a missing row: 0); a flag reads its bit instead */
        if (c.kind != CallKind::Flag && c.kind != CallKind::Teach && c.kind != CallKind::Knows)
            content_var_get(pack, c.var, &v);
        switch (c.kind) {
            case CallKind::Flag:
                if (set || unset) content_flag_put(c.bit, set);
                else bit = content_flag_get(c.bit);
                break;
            case CallKind::VarTest: bit = compare(v, c.cmp, c.value); break;
            case CallKind::Teach:  /* a no-op when the partner cannot learn it or knows it: a statement, not an item */
                if (set)
                    psx_mod_counter_add(dw_move_teach(c.var.c_str()) == DW_TEACH_TAUGHT ? "content.move.script_taught"
                                                                                       : "content.move.script_teach_none", 1);
                break;
            case CallKind::Knows: bit = dw_move_teach_check(c.var.c_str()) == DW_TEACH_KNOWN; break;
            case CallKind::VarSet:
            case CallKind::VarAdd:
                if (set)
                    write(pack, c.var, c.kind == CallKind::VarSet
                                           ? c.value
                                           : (int32_t)std::clamp<int64_t>((int64_t)v + c.value, INT32_MIN, INT32_MAX));
                break;
        }
    } else {
        psx_mod_counter_add("content.flag.unknown", 1);  /* a state from another pack set's script: answers clear */
    }
    psx_mod_write_word(SCRATCH, bit);
    psx_mod_write_word(cpu->gpr[5], SCRATCH);  /* *outPtr */
    psx_mod_write_byte(cpu->gpr[6], 1);        /* *outMask */
    return 1;
}
}  // namespace

void content_flags_activate(const ContentRegistry* reg) { g_reg = reg; }

void content_flags_install() {
    /* getTriggerOffset's first words: move a3,a0; bgez a0 (the signed % 8); andi v0,a0,7; beqz v0. Its body is about a
     * dozen instructions, charged as getOriginalType's is. */
    static const uint32_t g_words[] = {0x00803821u, 0x04810004u, 0x30820007u, 0x10400002u};
    psx_mod_register_function_override("dw.content:trigger_offset", GET_TRIGGER_OFFSET, ov_trigger_offset, g_words, 4,
                                       12);
}

int content_flag_id(int pack, const std::string& name) {
    return g_reg ? content_call_find(g_reg->calls, pack, {CallKind::Flag, name}) : -1;
}

int content_flag_bit(int pack, const std::string& name) {
    const int id = content_flag_id(pack, name);
    return id < 0 ? -1 : g_reg->calls[(size_t)(id - CALL_BAND)].bit;
}

bool content_flag_get(int bit) {
    return bit >= 0 && bit < (int)CONTENT_FLAG_MAX && (psx_mod_read_byte(BITS + (uint32_t)bit / 8) >> (bit % 8) & 1);
}

void content_flag_put(int bit, bool on) {
    if (bit < 0 || bit >= (int)CONTENT_FLAG_MAX) return;  /* the registry's cap: never past it */
    const uint32_t at = BITS + (uint32_t)bit / 8;
    const uint8_t m = (uint8_t)(1u << (bit % 8)), b = psx_mod_read_byte(at);
    psx_mod_write_byte(at, on ? b | m : b & ~m);
}

void content_flags_clear() {
    for (uint32_t o = 0; o < CONTENT_FLAG_MAX / 8; o += 4) psx_mod_write_word(BITS + o, 0);
}

int content_call_id(int pack, CallKind kind, const std::string& var, Cmp cmp, int32_t value) {
    return g_reg ? content_call_find(g_reg->calls, pack, {kind, var, cmp, value}) : -1;
}
