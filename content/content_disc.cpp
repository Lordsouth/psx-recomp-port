/* content_stock_from_disc and content_stock_committed (content_stock.h): the stock names from the player's own disc
 * image, or from the committed USA list. Host only: the plugin does not link this file. The image's layout is
 * tools/extract_disc_file.py's (MODE2/2352: 24 header bytes, 2048 of data); content_stock_from_iso reads the rest. */
#include "content_stock.h"

#include "content_stock_names.inc"

#include <algorithm>
#include <filesystem>
#include <fstream>

void content_stock_committed(StockCatalog* out) {
#define N(a) (sizeof(a) / sizeof((a)[0]))
    content_stock_build(STOCK_DIGIMON, N(STOCK_DIGIMON), STOCK_MOVES, N(STOCK_MOVES), STOCK_ITEMS, N(STOCK_ITEMS),
                        STOCK_MODELS, N(STOCK_MODELS), STOCK_MAP_FILES, N(STOCK_MAP_FILES), out);
#undef N
}

bool content_disc_read(const char* bin_path, uint32_t lba, uint32_t size, std::vector<uint8_t>* out) {
    std::ifstream f(std::filesystem::u8path(bin_path), std::ios::binary);
    out->assign(size, 0);
    for (uint32_t done = 0; f && done < size; done += 2048) {
        f.seekg((std::streamoff)(lba + done / 2048) * 2352 + 24);
        f.read((char*)out->data() + done, std::min<uint32_t>(2048, size - done));
    }
    return (bool)f;
}

int content_stock_from_disc(const char* bin_path, StockCatalog* out, std::string* error) {
    std::ifstream f(std::filesystem::u8path(bin_path), std::ios::binary);
    const auto sector = [](void* ctx, uint32_t lba, char* buf) {
        auto& in = *static_cast<std::ifstream*>(ctx);
        in.seekg((std::streamoff)lba * 2352 + 24);
        return (bool)in.read(buf, 2048);
    };
    if (!f || content_stock_from_iso(sector, &f, out, error) != 0) {
        *error = "cannot read " + std::string(bin_path) + " as a Digimon World (USA) disc image (MODE2/2352 .bin)" +
                 (f ? ": " + *error : "");
        return -1;
    }
    const std::string bin = bin_path;
    const auto extents = out->model_extents;
    out->model_bytes = [bin, extents](int i, std::vector<uint8_t>* b) {
        return i >= 0 && (size_t)i < extents.size() && extents[i].second <= 0x18800u &&  /* CONTENT_MODEL_MAX */
               content_disc_read(bin.c_str(), extents[i].first, extents[i].second, b);
    };
    return 0;
}
