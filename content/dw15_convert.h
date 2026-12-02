/* The Digimon World 1.5 converter (docs/superpowers/specs/2026-11-26-dw15-converter-design.md): the 42 new Digimon of
 * Digimon World 1.5 as one ordinary pack, dw15, built on the player's machine from their own stock disc and 1.5 image.
 * Every value is computed at convert time from the two images; this file and dw15_convert.cpp hold only addresses,
 * sizes, index rules and the two images' SHA-256. content_check convert-dw15 runs it offline; nothing here prints. */
#pragma once
#include <cstdint>
#include <filesystem>
#include <functional>
#include <string>

#define DW15_CONVERTER_VERSION 8
#define DW15_SOURCE_SHA256 "06084490ea0db34099b31495ccba4ec18fb0ff25c7683c508e9d2db93d4495f4"
#define DW15_TARGET_SHA256 "c51099d7b2cf44401eca5a54f7838f85205bccfff207b72dc2de7675ec6b8826"

using Dw15Read = std::function<bool(uint32_t lba, uint8_t* raw2352)>;
struct Dw15Inputs {
    Dw15Read stock, dw15;                      /* raw 2352-byte sector readers */
    std::string source_sha256, target_sha256;  /* as verified by whoever opened them */
};

/* "fresh", "missing" or "stale: <why>" (generated.sha256 vs the files, no extra or missing file,
 * [generated] equal to DW15_CONVERTER_VERSION and both constants). Reads only the folder. */
std::string dw15_pack_state(const std::filesystem::path& out_dir);

/* Checks both hashes against the constants before reading a sector. Fresh: writes nothing, returns true.
 * out_dir, "<out_dir>.tmp" and "<out_dir>.old" must each be absent, an empty folder or a folder whose pack.toml says
 * [generated] by = "dw15_convert" (the .tmp also one holding only pack.toml.part, an interrupted run's); anything else
 * is refused, naming it, with nothing touched.
 * Otherwise builds the pack in "<out_dir>.tmp", then swaps it in (old to "<out_dir>.old", tmp to out_dir, old
 * removed). On any failure nothing at out_dir changes and the temp folder is removed. progress gets 0..1 as the
 * species are read; returning false cancels (an error). */
bool dw15_convert(const Dw15Inputs& in, const std::filesystem::path& out_dir, std::string* error,
                  const std::function<bool(float)>& progress = {});
