/* The content schema, defined once (docs/CONTENT.md). content_check and the
 * dw.content plugin validate packs against this table, and the JSON Schema is
 * generated from it. Nothing here prints or exits, and no exception gets out.
 * Packs are untrusted. A file past any CONTENT_TOML_* cap below is refused before
 * toml11 parses it, so no pack can overflow the stack. Each cap allows its number
 * and refuses more. Inside the caps, parse time stays bounded: the slowest file
 * found took about 1.0 s on build-debug (RelWithDebInfo; 1.05-1.08 s). That file
 * (262,082 B) is one top-level value, x = [[, then 130,525 comment lines "#",
 * then 256 entries 1, "]", 255 more entries 1, "]"
 * (tools/test_content_check.py, test_near_caps_worst_measured). */
#pragma once
#include "toml.hpp"

#include <cstddef>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#define CONTENT_SYSTEM_MAJOR 1
#define CONTENT_SYSTEM_MINOR 0

/* Size and shape caps, checked before toml11 parses a file. */
#define CONTENT_TOML_MAX_BYTES (256 * 1024)  /* one pack.toml or content TOML */
#define CONTENT_TOML_DEPTH 32                /* levels: [ {, dotted-key and header parts together; and
                                                parts of one dotted key, or of one header */
#define CONTENT_TOML_ITEMS 256               /* entries in one list or inline table */
#define CONTENT_TOML_VALUE_ITEMS 512         /* entries at every depth inside one top-level value */
#define CONTENT_TOML_FILE_ITEMS 4096         /* those plus top-level keys and headers, per file */

/* Length caps. A string is read (as an id, a version, a key) only after its field's
 * cap and format check pass. */
#define CONTENT_KEY_MAX 128         /* a key, or a stock asset key */
#define CONTENT_ASSET_PATH_MAX 260  /* a file path inside a content folder */
#define CONTENT_NAME_MAX 48         /* a content folder's name, the key's last part */

enum class FieldKind {
    Int,   /* whole number in min..max */
    IntPair, /* an array of exactly two whole numbers, each in min..max */
    Str,   /* UTF-8 text, min..max bytes, passing `check` if set (`ref`: the same rule as a JSON Schema pattern) */
    Text,  /* text the game draws: UTF-8 the US font can draw, min..max bytes in the game's encoding (content_text.h) */
    Bool,
    Enum,  /* one of `values` */
    Ref,   /* a key "<pack>:<ref>/<name>", or a stock id in min..max when max >= min; with `fields`, or a table of those
              fields (content_fields keeps the whole value under the field's name) */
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
/* "<pack>/<path>:<field>: <message>"; "<pack>: <message>" for the whole pack */
std::string content_problem_text(const ContentProblem& p);

using ContentValue = toml::basic_value<toml::discard_comments, std::map, std::vector>;

/* Reads one pack file (UTF-8 path), refuses it past any CONTENT_TOML_* cap before toml11 sees it, parses it and checks
 * it against type. Problems go to out as <pack>/<path>. File assets are looked up in files (the pack's files) under
 * folder ("digimon/x/"). True when it parsed; *root is then set. Packs are parsed only through this. */
bool content_check_file(const ContentType& type, const std::string& file, const std::string& pack,
                        const std::string& path, const std::string& folder, const std::set<std::string>& files,
                        ContentValue* root, std::vector<ContentProblem>* out);

/* Text the port wrote itself and reads back (a content record beside a memory card, content_record.h): the pack
 * files' depth cap, its own byte, file-entry and list caps (a list cap past CONTENT_TOML_VALUE_ITEMS raises that one
 * too), then parsed. False with *err when refused. */
bool content_parse_toml(const std::string& text, ContentValue* root, std::string* err, size_t max_bytes,
                        int max_file_items, int max_list_items = CONTENT_TOML_ITEMS);
/* Its refusal of a text over max_bytes ("larger than <n> KiB"), for a reader that checks a file's size first. */
std::string content_too_large(size_t max_bytes);
/* A top-level Str field's value, only when it passes that field's own checks; otherwise empty. */
std::string content_checked_str(const ContentValue& root, const ContentType& type, const char* key);

/* An override's table checked against type: only the fields it names, a sub-table field by its fields. Problems go to
 * out (<pack>/pack.toml, fields under prefix); every field it sets goes to leaves. A file asset is looked up from the
 * pack's folder. */
struct ContentLeaf {
    std::string field;  /* "radius", "stats.hp" */
    const ContentField* def;
    const ContentValue* value;
};
void content_check_override(const ContentType& type, const ContentValue& table, const std::string& pack,
                            const std::string& prefix, const std::set<std::string>& files,
                            std::vector<ContentLeaf>* leaves, std::vector<ContentProblem>* out);

/* Every key a checked field's value names (Ref keys, stock: assets), as (field, key). */
void content_field_refs(const ContentField& f, const ContentValue& v, const std::string& where,
                        std::vector<std::pair<std::string, std::string>>* out);

bool content_name_valid(const std::string& name);  /* [a-z0-9_]+ */
/* The type of a key "<pack>:<type>/<name>"; false when s is not a key. */
bool content_key_type(const std::string& s, std::string* type);
/* Whether version MAJOR.MINOR.PATCH meets range (">=1.0.0, <2.0.0"; a bare version is exact); both pass their checks. */
bool content_version_matches(const std::string& version, const std::string& range);

std::string content_json_schema(const ContentType& type);

bool content_pack_id_valid(const std::string& id);   /* syntax and not reserved */
