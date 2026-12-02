/* The 1.5 Digimon toggle's media preparer (package dw.dw15digimon, feature dw15-digimon; its manifest comes from
 * tools/gen_content_core.py). At Play it builds Digimon World 1.5's 42 new Digimon into the feature's hidden folder
 * resource "generated" (mods/generated/dw15) from the player's disc and the 1.5 patch this app ships, unless the folder is fresh
 * already; dw.content then loads that folder beside mods/packs (dw_content.cpp, psx_mod_resource_path). The framework
 * calls a package's preparer once per enabled feature, so every other feature gets nothing. */
#include "dw15_convert.h"

#include "mod_packages.h"
#include "mod_plugins.h"
#include "mod_runtime.h"

#include <cstdlib>
#include <filesystem>
#include <map>
#include <string>

namespace {

namespace fs = std::filesystem;
using PSXRecompV4::ModPatchedDisc;
using PSXRecompV4::ModPrepareContext;

constexpr const char* FEATURE = "dw15-digimon";
constexpr const char* RESOURCE = "generated";

/* The feature's folder when it is fresh: the output both callbacks return. */
bool fresh_output(const ModPrepareContext& c, std::map<std::string, fs::path>& out) {
    const auto folder = c.folders.find(RESOURCE);
    if (folder == c.folders.end() || dw15_pack_state(folder->second) != "fresh") return false;
    out[RESOURCE] = folder->second;
    return true;
}

/* The framework prefixes the reason with the package name ("1.5 Digimon: <cause>"). */
bool prepare(const ModPrepareContext& c, std::map<std::string, fs::path>& out, std::string& reason) {
    if (c.feature_id != FEATURE) return true;
    psx_mod_counter_add("content.dw15.prepare", 1);
    if (fresh_output(c, out)) return true;
    const auto folder = c.folders.find(RESOURCE);
    if (folder == c.folders.end()) return reason = "the generated folder has no path", false;
    /* Opening the patched disc applies 1.5's patch when its delta is not cached: shown before that wait. */
    if (c.progress && !c.progress(0.0f, "Patching the disc to Digimon World 1.5")) return reason = "cancelled", false;
    ModPatchedDisc disc;
    std::string error;
    if (!PSXRecompV4::mod_runtime_open_patched_disc("dw.dw15digimon", "dw15-patch", c.disc_path, disc, &error))
        return reason = error, false;
    if (disc.source_sha256 != DW15_SOURCE_SHA256 || disc.target_sha256 != DW15_TARGET_SHA256)
        return reason = "the shipped 1.5 patch is not the one this converter reads", false;
    /* A test seam (tools/verify_dw15.py convert_fault), as DW_CONTENT_FAULT is: the 1.5 reader fails at this sector. */
    const char* fault = std::getenv("DW15_CONVERT_FAULT");
    const long long fail_at = fault ? std::atoll(fault) : -1;
    const auto read_target = disc.read_target;
    const Dw15Read target = [read_target, fail_at](uint32_t lba, uint8_t* raw) {
        return (long long)lba != fail_at && read_target(lba, raw);
    };
    const auto progress = [&c](float f) { return !c.progress || c.progress(f, "Building the 1.5 Digimon"); };
    if (!dw15_convert({disc.read_source, target, disc.source_sha256, disc.target_sha256}, folder->second, &error,
                      progress))
        return reason = error, false;
    out[RESOURCE] = folder->second;
    return true;
}

/* The cached path (launcher preload): fresh means the preparer's own outputs; anything else only asks for full
 * preparation. Never opens the patched disc, whose check would hash the whole disc here. */
bool probe(const ModPrepareContext& c, std::map<std::string, fs::path>& out, std::string&) {
    return c.feature_id != FEATURE || fresh_output(c, out);
}

}  // namespace

PSX_MOD_CONSTRUCTOR(dw15_prepare_register) {
    PSXRecompV4::mod_register_media_preparer("dw.content.dw15", prepare, probe);
}
