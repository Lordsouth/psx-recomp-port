/* content_registry.h: the pack loader. */
#include "content_registry.h"

#include <cstdio>
#include <cstring>
#include <filesystem>

namespace fs = std::filesystem;

namespace {
struct Pack {
    std::string folder, id, version;
    std::set<std::string> files;  /* relative to the pack folder */
    ContentValue root;            /* pack.toml */
    bool ok = false;              /* pack.toml checked clean, with an id no other pack has */
    std::vector<ContentEntry> entries;  /* its content folders that checked clean */
};

std::string u8(const fs::path& p) {
    const auto s = p.u8string();
    return std::string(s.begin(), s.end());
}
std::string quoted(const std::string& s) { return "'" + (s.size() > 48 ? s.substr(0, 45) + "..." : s) + "'"; }
std::string join(const std::vector<std::string>& v) {
    std::string o;
    for (const std::string& s : v) o += (o.empty() ? "" : ", ") + s;
    return o;
}
const ContentValue* get(const ContentValue& table, const char* key) {
    const auto it = table.as_table().find(key);
    return it == table.as_table().end() ? nullptr : &it->second;
}
/* the problem's pack folder and path for an entry */
ContentProblem entry_problem(const ContentEntry& e, const std::string& field, const std::string& message) {
    const size_t slash = e.folder.find('/');
    return {e.folder.substr(0, slash), e.folder.substr(slash + 1) + "/" + e.type->file, field, message};
}
std::vector<std::pair<std::string, std::string>> entry_refs(const ContentEntry& e) {
    std::vector<std::pair<std::string, std::string>> refs;
    for (size_t i = 0; i < e.type->n; ++i)
        if (const ContentValue* v = get(e.data, e.type->fields[i].name))
            content_field_refs(e.type->fields[i], *v, e.type->fields[i].name, &refs);
    return refs;
}

struct Fnv {
    uint64_t h = 0xcbf29ce484222325ULL;
    void add(const std::string& s) {
        for (const unsigned char c : s) h = (h ^ c) * 0x100000001b3ULL;
        h = (h ^ 0xFF) * 0x100000001b3ULL;  /* ends each string: no two lists hash alike by joining */
    }
    void value(const ContentValue& v) {  /* checked values: tables, lists, text, whole numbers, true/false */
        if (v.is_table()) {
            add("{");
            for (const auto& kv : v.as_table()) add(kv.first), value(kv.second);
            add("}");
        } else if (v.is_array()) {
            add("[");
            for (const auto& x : v.as_array()) value(x);
            add("]");
        } else if (v.is_string()) {
            add("s" + v.as_string().str);
        } else if (v.is_integer()) {
            add("i" + std::to_string(v.as_integer()));
        } else {
            add(v.is_boolean() && v.as_boolean() ? "t" : "f");
        }
    }
};

void load(const char* packs_dir, const StockCatalog& stock, ContentRegistry* out, ContentReport* report) {
    std::vector<ContentProblem>& problems = report->problems;
    const ContentType& pack_type = *content_type("pack");

    /* The walk of folder_content_sha256 (psxrecomp/runtime/src/mod_packages.cpp), so this reads exactly the files the
     * plan fingerprint hashes. Everything below is derived from this one list: no other probe of the folder. */
    const fs::path root = fs::u8path(packs_dir);
    std::error_code ec;
    std::map<std::string, Pack> packs;          /* by folder: the direct children of packs_dir (locked rule) */
    std::map<std::string, uintmax_t> sizes;     /* by path under packs_dir */
    if (fs::exists(root, ec)) {
        if (!fs::is_directory(root, ec)) return problems.push_back({"", packs_dir, "", "not a folder"});
        for (fs::recursive_directory_iterator it(root, ec), end; !ec && it != end; it.increment(ec)) {
            if (!it->is_regular_file(ec)) continue;
            const auto rel8 = it->path().lexically_relative(root).generic_u8string();
            const std::string rel(rel8.begin(), rel8.end());
            const size_t slash = rel.find('/');
            if (slash == std::string::npos) continue;  /* a file beside the packs is no pack */
            packs[rel.substr(0, slash)].files.insert(rel.substr(slash + 1));
            std::error_code size_ec;
            sizes[rel] = it->file_size(size_ec);
        }
        if (ec) return problems.push_back({"", packs_dir, "", "cannot list: " + ec.message()});
    }
    report->found = (int)packs.size();

    /* Each pack: its budget, pack.toml, then every content folder <dir>/<name>/<file>. */
    std::map<std::string, std::vector<std::string>> ids;  /* pack id -> folders */
    for (auto& [folder, p] : packs) {
        p.folder = folder;
        std::map<std::pair<const ContentType*, std::string>, bool> cfolders;  /* -> has its file */
        size_t n_types = 0;
        const ContentType* types = content_types(&n_types);
        for (const std::string& f : p.files) {
            const size_t a = f.find('/'), b = a == std::string::npos ? a : f.find('/', a + 1);
            if (b == std::string::npos) continue;
            for (size_t i = 0; i < n_types; ++i) {
                const ContentType& t = types[i];
                if (!t.dir || f.compare(0, a, t.dir) != 0) continue;
                bool& has = cfolders[{&t, f.substr(a + 1, b - a - 1)}];
                has = has || f.substr(b + 1) == t.file;
            }
        }
        /* a file over CONTENT_TOML_MAX_BYTES costs nothing: it is refused unread */
        const auto parsed = [&](const std::string& rel) {
            const uintmax_t n = sizes.count(rel) ? sizes[rel] : 0;
            return n > CONTENT_TOML_MAX_BYTES ? 0 : n;
        };
        uintmax_t bytes = parsed(folder + "/pack.toml");
        for (const auto& [key, has] : cfolders)
            if (has) bytes += parsed(folder + "/" + key.first->dir + "/" + key.second + "/" + key.first->file);
        if (cfolders.size() > CONTENT_PACK_MAX_FOLDERS) {
            problems.push_back({folder, "", "", "more than " + std::to_string(CONTENT_PACK_MAX_FOLDERS) +
                                                    " content folders (has " + std::to_string(cfolders.size()) +
                                                    "); nothing in it is read"});
            continue;
        }
        if (bytes > CONTENT_PACK_MAX_TOML) {
            problems.push_back({folder, "", "", "its TOML files total more than " +
                                                    std::to_string(CONTENT_PACK_MAX_TOML / 1024) + " KiB (" +
                                                    std::to_string((bytes + 1023) / 1024) + " KiB); nothing in it is read"});
            continue;
        }

        if (!p.files.count("pack.toml")) {
            problems.push_back({folder, "pack.toml", "", "missing: a pack folder needs a pack.toml"});
        } else {
            const size_t before = problems.size();
            if (content_check_file(pack_type, u8(root / fs::u8path(folder + "/pack.toml")), folder, "pack.toml", "",
                                   p.files, &p.root, &problems)) {
                const std::string id = content_checked_str(p.root, pack_type, "id");
                if (id == "stock" || id == "dw") problems.push_back({folder, "pack.toml", "id", "'" + id + "' is reserved for the port"});
                if (!id.empty()) ids[id].push_back(folder);
                std::string cs = content_checked_str(p.root, pack_type, "content_system");
                const size_t dot = cs.find('.');
                if (dot != std::string::npos) {  /* checked: up to 4 digits a part */
                    const int major = std::stoi(cs.substr(0, dot)), minor = std::stoi(cs.substr(dot + 1));
                    if (major > CONTENT_SYSTEM_MAJOR || (major == CONTENT_SYSTEM_MAJOR && minor > CONTENT_SYSTEM_MINOR) ||
                        major < 1)
                        problems.push_back({folder, "pack.toml", "content_system",
                                            "needs content system " + std::to_string(major) + "." + std::to_string(minor) +
                                                ", this port has " + std::to_string(CONTENT_SYSTEM_MAJOR) + "." +
                                                std::to_string(CONTENT_SYSTEM_MINOR)});
                }
                p.ok = problems.size() == before;
                p.id = id;
                p.version = content_checked_str(p.root, pack_type, "version");
            }
        }
        for (const auto& [key, has] : cfolders) {
            const ContentType& t = *key.first;
            const std::string dir = std::string(t.dir) + "/" + key.second + "/";
            if (key.second.size() > CONTENT_NAME_MAX || !content_name_valid(key.second)) {
                problems.push_back({folder, dir, "", "folder name is the key's name: 1 to " +
                                                         std::to_string(CONTENT_NAME_MAX) + " of a-z, 0-9 and _"});
            } else if (!has) {
                problems.push_back({folder, dir + t.file, "", std::string("missing: a ") + t.type + " folder needs a " + t.file});
            } else {
                const size_t before = problems.size();
                ContentValue data;
                content_check_file(t, u8(root / fs::u8path(folder + "/" + dir + t.file)), folder, dir + t.file, dir,
                                   p.files, &data, &problems);
                if (p.ok && problems.size() == before)
                    p.entries.push_back({p.id + ":" + t.type + "/" + key.second, &t, p.id, folder + "/" + dir.substr(0, dir.size() - 1),
                                         std::move(data), {}});
            }
        }
    }
    for (const auto& [id, folders] : ids) {
        if (folders.size() < 2) continue;
        for (const std::string& f : folders) {
            std::vector<std::string> others;
            for (const std::string& o : folders)
                if (o != f) others.push_back(o);
            problems.push_back({f, "pack.toml", "id", "pack id '" + id + "' is also used by: " + join(others)});
            packs[f].ok = false;
        }
    }

    /* Dependencies, to a fixed point: a pack refused for any reason refuses the packs that need it. */
    std::map<std::string, Pack*> live;  /* by id */
    for (auto& [folder, p] : packs)
        if (p.ok) live[p.id] = &p;
    const ContentValue::array_type none;
    const auto depends = [&none](const Pack& p) -> const ContentValue::array_type& {
        const ContentValue* d = get(p.root, "depends");
        return d ? d->as_array() : none;
    };
    for (bool changed = true; changed;) {
        changed = false;
        for (auto it = live.begin(); it != live.end();) {
            Pack& p = *it->second;
            bool refused = false;
            const auto& deps = depends(p);
            for (size_t i = 0; i < deps.size(); ++i) {
                const std::string& id = deps[i].as_table().at("id").as_string().str;
                const ContentValue* opt = get(deps[i], "optional");
                const ContentValue* range = get(deps[i], "version");
                const auto dep = live.find(id);
                const std::string field = "depends[" + std::to_string(i) + "]";
                if (dep == live.end()) {
                    if (opt && opt->as_boolean()) continue;
                    problems.push_back({p.folder, "pack.toml", field, "needs pack '" + id + "', which is not loaded"});
                    refused = true;
                } else if (range && !content_version_matches(dep->second->version, range->as_string().str)) {
                    problems.push_back({p.folder, "pack.toml", field,
                                        "needs '" + id + "' " + range->as_string().str + ", found " + dep->second->version});
                    refused = true;
                }
            }
            if (refused) {
                it = live.erase(it);
                changed = true;
            } else {
                ++it;
            }
        }
    }

    /* Load order: dependencies first, then load_after, then pack id. A load_after loop gives way to pack id; a
     * dependency loop refuses every pack it holds up. Iterative: no recursion on pack-controlled depth. */
    std::vector<Pack*> order;
    std::set<std::string> done, waiting;
    for (const auto& kv : live) waiting.insert(kv.first);
    const auto ready = [&](const Pack& p, bool hints) {
        for (const auto& d : depends(p)) {
            const std::string& id = d.as_table().at("id").as_string().str;
            if (live.count(id) && !done.count(id)) return false;
        }
        if (const ContentValue* after = hints ? get(p.root, "load_after") : nullptr)
            for (const auto& a : after->as_array())
                if (live.count(a.as_string().str) && !done.count(a.as_string().str)) return false;
        return true;
    };
    while (!waiting.empty()) {
        std::string pick;
        for (const bool hints : {true, false}) {
            for (const std::string& id : waiting)
                if (ready(*live[id], hints)) {
                    pick = id;
                    break;
                }
            if (!pick.empty()) break;
        }
        if (pick.empty()) {
            std::vector<std::string> first(waiting.begin(), waiting.end());
            const size_t more = first.size() > 8 ? first.size() - 8 : 0;  /* each line stays short */
            first.resize(first.size() - more);
            const std::string all = join(first) + (more ? " and " + std::to_string(more) + " more" : "");
            for (const std::string& id : waiting) {
                problems.push_back({live[id]->folder, "pack.toml", "depends", "its dependencies loop: " + all});
                live.erase(id);
            }
            break;
        }
        order.push_back(live[pick]);
        done.insert(pick);
        waiting.erase(pick);
    }

    /* Keys, to a fixed point: a key that does not resolve refuses the folder holding it, which can strand others. */
    std::map<std::string, ContentEntry>& entries = out->entries;
    for (Pack* p : order)
        for (ContentEntry& e : p->entries) entries.emplace(e.key, std::move(e));
    for (bool changed = true; changed;) {
        changed = false;
        for (auto it = entries.begin(); it != entries.end();) {
            bool refused = false;
            for (const auto& [field, key] : entry_refs(it->second))
                if (!stock.keys.count(key) && !entries.count(key)) {
                    problems.push_back(entry_problem(it->second, field, "unknown key " + quoted(key)));
                    refused = true;
                }
            if (refused) {
                it = entries.erase(it);
                changed = true;
            } else {
                ++it;
            }
        }
    }

    /* Overrides, in load order. A bad [override."<key>"] table is refused whole. */
    std::map<std::string, ContentPackReport> reports;  /* by pack id */
    std::map<std::string, std::map<std::string, std::vector<std::string>>> setters;  /* key -> field -> pack ids */
    std::map<std::string, std::string> folder_of;
    for (Pack* p : order) {
        reports[p->id] = {p->folder, p->id, p->version, true, {}, {}};
        folder_of[p->id] = p->folder;
        const ContentValue* ov = get(p->root, "override");
        if (!ov) continue;
        for (const auto& [key, table] : ov->as_table()) {
            const std::string where = "override.\"" + (key.size() > 48 ? key.substr(0, 45) + "..." : key) + "\"";
            const auto refuse = [&](const std::string& m) { problems.push_back({p->folder, "pack.toml", where, m}); };
            std::string type;
            if (key.size() > CONTENT_KEY_MAX) {
                refuse("longer than " + std::to_string(CONTENT_KEY_MAX) + " bytes");
                continue;
            }
            if (!content_key_type(key, &type)) {
                refuse(quoted(key) + " is not a key (<pack>:<type>/<name>)");
                continue;
            }
            const ContentType* t = content_type(type.c_str());
            if (!t || !t->dir) {
                refuse(type + " content cannot be overridden yet");
                continue;
            }
            if (!stock.keys.count(key) && !entries.count(key)) {
                refuse("unknown key " + quoted(key));
                continue;
            }
            const size_t before = problems.size();
            std::vector<ContentLeaf> leaves;
            content_check_override(*t, table, p->folder, where, p->files, &leaves, &problems);
            for (const ContentLeaf& l : leaves) {
                std::vector<std::pair<std::string, std::string>> refs;
                content_field_refs(*l.def, *l.value, where + "." + l.field, &refs);
                for (const auto& [field, ref] : refs)
                    if (!stock.keys.count(ref) && !entries.count(ref))
                        problems.push_back({p->folder, "pack.toml", field, "unknown key " + quoted(ref)});
            }
            if (problems.size() != before) continue;
            ContentEntry& e = entries.emplace(key, ContentEntry{key, t, "stock", "", ContentValue::table_type{}, {}})
                                  .first->second;
            for (const ContentLeaf& l : leaves) {
                e.overrides[l.field] = {p->id, *l.value};
                setters[key][l.field].push_back(p->id);
                reports[p->id].overrides.push_back(key + " " + l.field);
            }
        }
    }
    for (const auto& [key, fields] : setters)
        for (const auto& [field, by] : fields)
            if (by.size() > 1)
                report->conflicts.push_back({folder_of[by.back()], "pack.toml", "override.\"" + key + "\"." + field,
                                             "set by " + join(by) + "; " + by.back() + " wins"});

    for (const auto& [key, e] : entries)
        if (e.pack != "stock") reports[e.pack].contents.push_back(key);
    for (Pack* p : order) {
        out->packs.push_back({p->id, p->version, p->folder});
        report->packs.push_back(reports[p->id]);
    }
    for (const auto& [folder, p] : packs)
        if (!(p.ok && live.count(p.id))) report->packs.push_back({folder, p.id, p.version, false, {}, {}});
}
}  // namespace

int content_load(const char* packs_dir, const StockCatalog* stock, ContentRegistry* out, ContentReport* report) {
    *out = {};
    *report = {};
    try {
        load(packs_dir, *stock, out, report);
    } catch (const std::exception& e) {
        *out = {};
        report->problems.push_back({"", packs_dir, "", std::string("cannot load: ") + e.what()});
    }
    report->hash = content_registry_hash(out);
    return (int)report->problems.size();
}

const ContentEntry* content_find(const ContentRegistry* reg, const char* key) {
    const auto it = reg->entries.find(key);
    return it == reg->entries.end() ? nullptr : &it->second;
}

uint64_t content_registry_hash(const ContentRegistry* reg) {
    Fnv f;
    for (const ContentPack& p : reg->packs) f.add(p.id), f.add(p.version);
    for (const auto& [key, e] : reg->entries) {
        f.add(key);
        f.value(e.data);
        for (const auto& [field, o] : e.overrides) f.add(field), f.add(o.pack), f.value(o.value);
    }
    return f.h;
}

void content_report_text(const ContentReport* r, char* buf, size_t cap) {
    if (!cap) return;
    int loaded = 0;
    for (const ContentPackReport& p : r->packs) loaded += p.loaded;
    char head[160];
    std::snprintf(head, sizeof head, "content: %d pack(s), %d loaded, %d problem(s), %d conflict(s), registry %016llx\n",
                  r->found, loaded, (int)r->problems.size(), (int)r->conflicts.size(), (unsigned long long)r->hash);
    std::string s = head;
    for (const ContentPackReport& p : r->packs) {
        if (!p.loaded) {
            s += "refused pack " + p.folder + (p.id.empty() ? "" : " (" + p.id + " " + p.version + ")") + "\n";
            continue;
        }
        s += "pack " + p.id + " " + p.version + " (" + p.folder + ")\n";
        for (const std::string& k : p.contents) s += "  " + k + "\n";
        for (const std::string& o : p.overrides) s += "  override " + o + "\n";
    }
    for (const ContentProblem& p : r->problems) s += "problem: " + content_problem_text(p) + "\n";
    for (const ContentProblem& p : r->conflicts) s += "conflict: " + content_problem_text(p) + "\n";
    const size_t n = s.size() < cap - 1 ? s.size() : cap - 1;
    std::memcpy(buf, s.data(), n);
    buf[n] = 0;
}
