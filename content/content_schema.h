/* The content schema, defined once (docs/CONTENT.md). content_check and the
 * dw.content plugin validate packs against this table, and the JSON Schema is
 * generated from it. Nothing here prints, exits or lets an exception out. */
#pragma once
#include <cstddef>
#include <string>
#include <vector>

#define CONTENT_SYSTEM_MAJOR 1
#define CONTENT_SYSTEM_MINOR 0

/* Length caps, checked before anything else reads a pack string (packs are untrusted). */
#define CONTENT_KEY_MAX 128         /* a key, or a stock asset key */
#define CONTENT_ASSET_PATH_MAX 260  /* a file path inside a content folder */
#define CONTENT_NAME_MAX 48         /* a content folder's name, the key's last part */

enum class FieldKind {
    Int,   /* whole number in min..max */
    Str,   /* UTF-8 text, min..max bytes, passing `check` if set (`ref`: the same rule as a JSON Schema pattern) */
    Bool,
    Enum,  /* one of `values` */
    Ref,   /* a key "<pack>:<ref>/<name>", or a stock id in min..max when max >= min */
    Asset, /* a file in the content folder (ending in `ext` if set), or "stock:<ref>/<name>" */
    Table, /* `fields`; a table with no fields takes anything (the loader checks it) */
};

struct ContentField {
    const char* name;
    FieldKind kind;
    bool required;
    long long min, max;
    int min_items, max_items;   /* max_items 0: one value; else a list of min_items..max_items */
    const char* const* values;  /* Enum: names, nullptr-terminated */
    const char* ref;
    const char* ext;
    const ContentField* fields;
    size_t n_fields;
    const char* source;         /* where the field and its range come from */
    bool (*check)(const std::string&);
};

struct ContentType {
    const char* type;           /* the key's type: <pack>:<type>/<name> */
    const char* file;           /* the file each folder holds */
    int version;                /* newest `format` this port reads */
    const ContentField* fields;
    size_t n;
    const char* dir;            /* folder in a pack holding one folder per entry; nullptr: the pack root */
};

const ContentType* content_types(size_t* n);
const ContentType* content_type(const char* type);

struct ContentProblem {
    std::string pack;    /* the pack's folder name */
    std::string path;    /* the file, relative to the pack folder */
    std::string field;   /* "stats.hp", "moves[3]"; empty for the whole file */
    std::string message;
};
/* "<pack>/<path>:<field>: <message>" */
std::string content_problem_text(const ContentProblem& p);

/* Checks every pack in packs_dir (UTF-8 path). A missing folder holds no packs.
 * The walk is the framework's identity = "contents" walk: regular files, file
 * symlinks followed, directory symlinks skipped. */
std::vector<ContentProblem> content_check_packs(const std::string& packs_dir, int* pack_count);

std::string content_json_schema(const ContentType& type);

bool content_pack_id_valid(const std::string& id);   /* syntax and not reserved */
