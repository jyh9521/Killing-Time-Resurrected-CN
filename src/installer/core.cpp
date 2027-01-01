#define WIN32_LEAN_AND_MEAN
#include "core.h"
#include <windows.h>
#include <bcrypt.h>
#include <tlhelp32.h>
#include <algorithm>
#include <cstring>

using std::string;
using std::wstring;

int g_stopAt = 0;

namespace {

const wchar_t kProgram[] = L"\\KillingTimeResurrected.exe";
const char kJournal[] = "KillingTimeCN.json";  // the same file as in tools/install.py
const wchar_t kNew[] = L".zh-tmp";
const size_t kChunk = 4 << 20;

// Called before every change to the disk.
void step() { if (g_stopAt && !--g_stopAt) ExitProcess(99); }

wstring wide(const string& s) {
    const int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
    wstring w(n, 0);
    if (n) MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), &w[0], n);
    return w;
}

wstring path(const wstring& game, const string& name) {
    wstring p = game + L"\\" + wide(name);
    std::replace(p.begin(), p.end(), L'/', L'\\');
    return p;
}

// Names from the journal must stay inside of the game folder.
bool tame(const string& name) {
    return !name.empty() && name.find("..") == string::npos && name.find_first_of(":\\") == string::npos && name[0] != '/';
}

bool exists(const wstring& p) {
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

wstring reason(const wstring& what, DWORD e = GetLastError()) {
    if (e == ERROR_SHARING_VIOLATION || e == ERROR_LOCK_VIOLATION) return what + L"，文件正被其他程序使用";
    if (e == ERROR_DISK_FULL || e == ERROR_HANDLE_DISK_FULL) return what + L"，磁盘空间不足";
    return what + L"（错误 " + std::to_wstring(e) + L"）";
}

class File {
public:
    explicit File(const wstring& p, bool write = false, bool create = false)
        : h_(CreateFileW(p.c_str(), write ? GENERIC_READ | GENERIC_WRITE : GENERIC_READ, write ? 0 : FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                         create ? CREATE_ALWAYS : OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL | FILE_FLAG_SEQUENTIAL_SCAN, nullptr)) {}
    ~File() { if (h_ != INVALID_HANDLE_VALUE) CloseHandle(h_); }
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    explicit operator bool() const { return h_ != INVALID_HANDLE_VALUE; }
    u64 size() const { LARGE_INTEGER n{}; GetFileSizeEx(h_, &n); return n.QuadPart; }
    bool seek(u64 at) const { LARGE_INTEGER p; p.QuadPart = at; return SetFilePointerEx(h_, p, nullptr, FILE_BEGIN) != FALSE; }
    bool read(u64 at, size_t n, Bytes& to) const {
        if (n > 1u << 30) { SetLastError(ERROR_INVALID_DATA); return false; }
        to.resize(n);
        DWORD done = 0;
        if (!seek(at) || !ReadFile(h_, to.data(), static_cast<DWORD>(n), &done, nullptr)) return false;
        if (done != n) { SetLastError(ERROR_HANDLE_EOF); return false; }
        return true;
    }
    bool write(u64 at, const Bytes& b) const {
        step();
        DWORD done = 0;
        if (!seek(at)) return false;
        for (size_t i = 0; i < b.size(); i += done) {
            if (!WriteFile(h_, b.data() + i, static_cast<DWORD>((std::min)(b.size() - i, kChunk)), &done, nullptr) || !done) return false;
        }
        return true;
    }
    bool cut(u64 size) const { step(); return seek(size) && SetEndOfFile(h_); }
    bool flush() const { return FlushFileBuffers(h_) != FALSE; }
private:
    HANDLE h_;
};

class Sha {
public:
    Sha() { BCryptCreateHash(BCRYPT_SHA256_ALG_HANDLE, &h_, nullptr, 0, nullptr, 0, 0); }
    ~Sha() { BCryptDestroyHash(h_); }
    Sha(const Sha&) = delete;
    Sha& operator=(const Sha&) = delete;
    void add(const unsigned char* p, size_t n) { BCryptHashData(h_, const_cast<PUCHAR>(p), static_cast<ULONG>(n), 0); }
    string end() {
        unsigned char d[32] = {};
        BCryptFinishHash(h_, d, 32, 0);
        string out;
        for (unsigned char c : d) { out += "0123456789abcdef"[c >> 4]; out += "0123456789abcdef"[c & 15]; }
        return out;
    }
private:
    BCRYPT_HASH_HANDLE h_ = nullptr;
};

string shaOf(const unsigned char* p, size_t n) { Sha s; s.add(p, n); return s.end(); }
string shaOf(const Bytes& b) { return shaOf(b.data(), b.size()); }

bool load(const wstring& p, Bytes& out) {
    File f(p);
    return f && f.read(0, static_cast<size_t>((std::min)(f.size(), ~0ull >> 32)), out);
}

string shaFile(const wstring& p) {
    Bytes b;
    return load(p, b) ? shaOf(b) : string();
}

// Writes beside the target first, so the target is always whole.
bool store(const wstring& p, const Bytes& data) {
    const wstring staged = p + kNew;
    bool ok;
    {
        File f(staged, true, true);
        ok = f && f.write(0, data) && f.flush();
    }
    step();
    ok = ok && MoveFileExW(staged.c_str(), p.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    if (!ok) { const DWORD e = GetLastError(); DeleteFileW(staged.c_str()); SetLastError(e); }
    return ok;
}

bool removeFile(const wstring& p) {
    step();
    return DeleteFileW(p.c_str()) || GetLastError() == ERROR_FILE_NOT_FOUND || GetLastError() == ERROR_PATH_NOT_FOUND;
}

bool gameRunning() {
    HANDLE s = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (s == INVALID_HANDLE_VALUE) return false;
    PROCESSENTRY32W p{sizeof p};
    bool found = false;
    for (BOOL ok = Process32FirstW(s, &p); ok && !found; ok = Process32NextW(s, &p)) found = !_wcsicmp(p.szExeFile, kProgram + 1);
    CloseHandle(s);
    return found;
}

bool mayWrite(const wstring& folder) {
    HANDLE h = CreateFileW((folder + L"\\_zh_cn.probe").c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_FLAG_DELETE_ON_CLOSE, nullptr);
    if (h == INVALID_HANDLE_VALUE) return GetLastError() != ERROR_ACCESS_DENIED;
    CloseHandle(h);
    return true;
}

// ---- the journal: everything needed to return to the original files

struct Archive { u64 size = 0, made = 0; string sha; std::vector<Edit> edits; };
struct Loose { bool existed = false; Bytes old; string now; };
struct Journal {
    string version;
    std::map<string, Archive> archives;
    std::map<string, Loose> files;
};

string quoted(const string& s) {
    string out = "\"";
    for (char c : s) { if (c == '"' || c == '\\') out += '\\'; out += c; }
    return out + "\"";
}

Bytes writeJournal(const Journal& j) {
    string s = "{\n \"version\": " + quoted(j.version) + ",\n \"archives\": {";
    const char* gap = "\n  ";
    for (const auto& a : j.archives) {
        s += gap + quoted(a.first) + ": {\"size\": " + std::to_string(a.second.size) + ", \"made\": " + std::to_string(a.second.made) +
             ", \"sha256\": " + quoted(a.second.sha) + ", \"entries\": [";
        const char* between = "\n   ";
        for (const Edit& e : a.second.edits) {
            s += between + ("[" + std::to_string(e.at)) + ", " + quoted(encode64(e.before)) + ", " + quoted(encode64(e.after)) + "]";
            between = ",\n   ";
        }
        s += "]}";
        gap = ",\n  ";
    }
    s += "\n },\n \"files\": {";
    gap = "\n  ";
    for (const auto& f : j.files) {
        s += gap + quoted(f.first) + ": {\"old\": " + (f.second.existed ? quoted(encode64(f.second.old)) : "null") + ", \"new\": " + quoted(f.second.now) + "}";
        gap = ",\n  ";
    }
    s += "\n }\n}\n";
    return Bytes(s.begin(), s.end());
}

bool readJournal(const wstring& game, Journal& j) {
    Bytes text;
    Json root;
    if (!load(path(game, kJournal), text) || !parseJson(text, root)) return false;
    if (const Json* v = root.find("version")) j.version = v->text;
    const Json *archives = root.find("archives"), *files = root.find("files");
    if (!archives || !files) return false;
    for (const auto& a : archives->object) {
        const Json *size = a.second.find("size"), *made = a.second.find("made"), *sha = a.second.find("sha256"), *entries = a.second.find("entries");
        if (!tame(a.first) || !size || size->kind != Json::Number || !sha || !entries) return false;
        Archive& out = j.archives[a.first];
        out.size = size->number;
        out.made = made ? made->number : 0;
        out.sha = sha->text;
        for (const Json& e : entries->list) {
            Edit edit{};
            if (e.list.size() != 3 || e.list[0].kind != Json::Number || !decode64(e.list[1].text, edit.before) || !decode64(e.list[2].text, edit.after)) return false;
            edit.at = e.list[0].number;
            if (edit.at + edit.before.size() > out.size) return false;
            out.edits.push_back(std::move(edit));
        }
        std::sort(out.edits.begin(), out.edits.end(), [](const Edit& x, const Edit& y) { return x.at < y.at; });
    }
    for (const auto& f : files->object) {
        const Json *old = f.second.find("old"), *now = f.second.find("new");
        if (!tame(f.first) || !old || !now) return false;
        Loose& out = j.files[f.first];
        out.existed = old->kind == Json::Text;
        out.now = now->text;
        if (out.existed && !decode64(old->text, out.old)) return false;
    }
    return true;
}

// Progress over a number of bytes.
struct Meter {
    const Progress& progress;
    int from, to;
    u64 total;
    const wchar_t* step;
    u64 done = 0;
    void add(u64 n) {
        done += n;
        if (progress && total) progress(from + static_cast<int>((to - from) * (std::min)(done, total) / total), step);
    }
};

// What the hash would be with the edits taken back and without anything behind `size`.
string originalSha(const File& f, const Archive& a, Meter& meter) {
    Sha sha;
    Bytes b;
    if (f.size() < a.size) return {};
    size_t next = 0;
    for (u64 at = 0; at < a.size;) {
        size_t n = static_cast<size_t>((std::min)(a.size - at, static_cast<u64>(kChunk)));
        if (!f.read(at, n, b)) return {};
        for (; next < a.edits.size(); ++next) {
            const Edit& e = a.edits[next];
            if (e.at >= at + n) break;
            if (e.at + e.before.size() > at + n) { n = static_cast<size_t>(e.at - at); break; }  // goes into the next piece whole
            std::copy(e.before.begin(), e.before.end(), b.begin() + static_cast<ptrdiff_t>(e.at - at));
        }
        sha.add(b.data(), n);
        at += n;
        meter.add(n);
    }
    return sha.end();
}

// Takes the translation back. `known` gets the archives that are original afterwards.
bool restore(const wstring& game, const Journal& j, const Progress& progress, int from, int to, std::map<string, string>& known, std::vector<string>& changed, wstring& error) {
    u64 total = 0;
    for (const auto& a : j.archives) {
        total += a.second.size;
        if (exists(path(game, a.first)) && !File(path(game, a.first), true)) { error = reason(L"无法写入 " + wide(a.first)); return false; }
    }
    Meter meter{progress, from, to, total, L"正在恢复原版文件"};
    for (const auto& a : j.archives) {
        File f(path(game, a.first), true);
        if (!f) { changed.push_back(a.first); continue; }
        if (originalSha(f, a.second, meter) != a.second.sha) { changed.push_back(a.first); continue; }  // replaced by an update
        for (const Edit& e : a.second.edits)
            if (!f.write(e.at, e.before)) { error = reason(L"无法还原 " + wide(a.first)); return false; }
        if (!f.cut(a.second.size) || !f.flush()) { error = reason(L"无法还原 " + wide(a.first)); return false; }
        known[a.first] = a.second.sha;
    }
    for (const auto& l : j.files) {
        const wstring p = path(game, l.first);
        DeleteFileW((p + kNew).c_str());
        if (!exists(p) || shaFile(p) != l.second.now) continue;
        if (!(l.second.existed ? store(p, l.second.old) : removeFile(p))) { error = reason(L"无法还原 " + wide(l.first)); return false; }
    }
    if (!removeFile(path(game, kJournal))) { error = reason(wstring(L"无法删除 ") + wide(kJournal)); return false; }
    return true;
}

wstring registry(HKEY root, const wchar_t* key, const wchar_t* value) {
    wchar_t b[MAX_PATH * 2];
    DWORD size = sizeof b;
    return RegGetValueW(root, key, value, RRF_RT_REG_SZ | RRF_SUBKEY_WOW6432KEY, nullptr, b, &size) ? wstring() : b;
}

bool number(const string& s, u64& out) {
    out = 0;
    for (char c : s) { if (c < '0' || c > '9') return false; out = out * 10 + (c - '0'); }
    return !s.empty();
}

}  // namespace

bool readPayload(const unsigned char* packed, size_t size, Payload& out) {
    out = Payload();
    out.data = unpack(packed, size);
    size_t at = 0;
    std::vector<string> row(1);
    u64 n = 0;
    size_t start = 0;
    for (; at < out.data.size() && out.data[at]; ++at) {  // the list ends with a zero, then comes the data
        const char c = static_cast<char>(out.data[at]);
        if (c == '\t') row.emplace_back();
        else if (c != '\n') row.back() += c;
        else {
            if (row[0] == "version" && row.size() == 2) out.version = row[1];
            else if (row[0] == "input" && row.size() == 4 && number(row[2], n)) out.inputs.push_back({row[1], n, row[3]});
            else if (row[0].size() == 1 && row.size() == 5 && number(row[3], n)) {
                out.parts.push_back({row[0][0], row[1], row[2], row[4], start, static_cast<size_t>(n)});
                start += static_cast<size_t>(n);
            } else return false;
            row.assign(1, string());
        }
    }
    for (auto& p : out.parts) p.at += at + 1;
    return !out.version.empty() && !out.inputs.empty() && at + 1 + start == out.data.size();
}

State inspect(const wstring& game, const Payload& payload, wstring* file) {
    if (game.empty() || !exists(game + kProgram)) return State::NoGame;
    Journal j;
    if (exists(path(game, kJournal)) && readJournal(game, j)) {
        if (j.version != payload.version) return State::Other;
        for (const auto& a : j.archives) {
            File f(path(game, a.first));
            if (!f || f.size() != a.second.made) return State::Partial;
        }
        for (const auto& l : j.files) if (shaFile(path(game, l.first)) != l.second.now) return State::Partial;
        return State::Installed;
    }
    for (const auto& i : payload.inputs) {
        File f(path(game, i.name));
        if (f && f.size() == i.size) continue;
        if (file) *file = wide(i.name);
        return State::Unsupported;
    }
    return State::Ready;
}

wstring describe(State state, const wstring& file) {
    switch (state) {
    case State::NoGame: return L"这个目录里没有找到游戏，请点“更改”选择游戏的安装目录";
    case State::Ready: return L"找到游戏了，可以安装";
    case State::Installed: return L"汉化已经装好。在游戏的语言菜单里选 English，就会显示中文";
    case State::Partial: return L"有一部分汉化文件被还原了，点“修复”补上";
    case State::Other: return L"装的是其他版本的汉化，点“更新”换成这一版";
    case State::Unsupported: return file + L" 不是支持的版本。请先在 Steam 里验证游戏文件完整性，再来安装";
    }
    return {};
}

Result install(const wstring& game, const Payload& payload, const Progress& progress) {
    const auto tell = [&](int percent, const wchar_t* what) { if (progress) progress(percent, what); };
    const wstring broken = L"安装程序已损坏，请重新下载";
    wstring untouched = L"\n没有改动任何文件";
    if (!exists(game + kProgram)) return {false, describe(State::NoGame, {})};
    if (gameRunning()) return {false, L"游戏正在运行，请先退出"};
    if (!mayWrite(game) || !mayWrite(game + L"\\movies")) return {false, L"没有写入游戏目录的权限", true};
    ULARGE_INTEGER space{};
    if (GetDiskFreeSpaceExW(game.c_str(), &space, nullptr, nullptr) && space.QuadPart < 300ull << 20) return {false, L"磁盘空间不足，请至少留出 300 MB"};

    std::map<string, string> known;  // archives whose hash was just taken
    std::vector<string> changed;
    wstring error;
    tell(0, L"正在核对游戏文件");
    if (exists(path(game, kJournal))) {
        Journal old;
        if (!readJournal(game, old)) return {false, L"KillingTimeCN.json 已损坏，无法还原旧的汉化\n请在 Steam 里验证游戏文件完整性，删除这个文件，再来安装"};
        if (!restore(game, old, progress, 0, 40, known, changed, error)) return {false, error};
        untouched = L"\n旧的汉化已经还原";
    }

    u64 total = 0;
    for (const auto& i : payload.inputs) if (!known.count(i.name)) total += i.size;
    Meter check{progress, known.empty() ? 0 : 40, 50, total, L"正在核对游戏文件"};
    for (const auto& i : payload.inputs) {
        string sha;
        const auto k = known.find(i.name);
        if (k != known.end()) sha = k->second;
        else {
            File f(path(game, i.name));
            if (!f) return {false, reason(L"无法读取 " + wide(i.name)) + untouched};
            if (f.size() == i.size) sha = originalSha(f, {i.size, 0, {}, {}}, check);
        }
        if (sha != i.sha) return {false, describe(State::Unsupported, wide(i.name)) + untouched};
    }

    // Make everything before the first change.
    Journal j;
    j.version = payload.version;
    std::map<string, std::map<string, Bytes>> made;  // archive, file in it
    std::map<string, Bytes> loose;
    struct Work { Bytes tail; };
    std::map<string, Work> work;
    std::map<string, std::vector<Member>> members;
    std::map<string, std::map<string, Texture>> textures;
    size_t count = 0;
    for (const auto& p : payload.parts) {
        tell(50 + static_cast<int>(35 * count++ / payload.parts.size()), L"正在生成中文文件");
        const unsigned char* data = payload.data.data() + p.at;
        Bytes original, result;
        bool ok = false;
        if (p.kind == 'k' || p.kind == 'p' || p.kind == 't') {
            File f(path(game, p.home));
            if (!f) return {false, reason(L"无法读取 " + wide(p.home)) + untouched};
            const Reader read = [&](u64 at, size_t n, Bytes& to) { return f.read(at, n, to); };
            if (p.kind == 't') {
                auto& all = textures[p.home];
                if (all.empty() && !listTarc(read, all)) return {false, reason(L"无法读取 " + wide(p.home)) + untouched};
                const auto t = all.find(lower(p.name));
                ok = t != all.end() && read(t->second.data, t->second.size, original) && undelta(original, data, p.size, result);
            } else {
                auto& all = members[p.home];
                if (all.empty() && !listKpf(f.size(), read, all)) return {false, reason(L"无法读取 " + wide(p.home)) + untouched};
                const auto m = std::find_if(all.begin(), all.end(), [&](const Member& x) { return lower(x.name) == lower(p.name); });
                ok = m != all.end() && readMember(*m, read, original) && (p.kind == 'p' ? remakePng : undelta)(original, data, p.size, result);
            }
            if (!ok || shaOf(result) != p.sha) return {false, broken + untouched};
            made[p.home][p.name] = std::move(result);
        } else {  // 'r': replaces a file, 'n': a new one
            const wstring target = path(game, p.name);
            const bool there = exists(target);
            Loose& l = j.files[p.name];
            if (p.kind == 'r') {
                if (!load(target, l.old)) return {false, reason(L"无法读取 " + wide(p.name)) + untouched};
                l.existed = true;
            } else if (there && shaFile(target) != p.sha) return {false, wide(p.name) + L" 已经存在，可能装过别的补丁\n请先在 Steam 里验证游戏文件完整性，并删除这个文件" + untouched};
            if (!undelta(l.old, data, p.size, result) || shaOf(result) != p.sha) return {false, broken + untouched};
            l.now = p.sha;
            loose[p.name] = std::move(result);
        }
    }
    for (const auto& m : made) {
        const auto input = std::find_if(payload.inputs.begin(), payload.inputs.end(), [&](const auto& i) { return i.name == m.first; });
        if (input == payload.inputs.end()) return {false, broken + untouched};
        Archive& a = j.archives[m.first];
        a.size = input->size;
        a.sha = input->sha;
        Bytes& tail = work[m.first].tail;
        const bool ok = textures.count(m.first) ? tarcTail(textures[m.first], a.size, m.second, tail, a.edits) : kpfTail(std::move(members[m.first]), a.size, m.second, tail);
        if (!ok) return {false, broken + untouched};
        a.made = a.size + tail.size();
    }
    made.clear();
    for (const auto& w : work)
        if (!File(path(game, w.first), true)) return {false, reason(L"无法写入 " + wide(w.first)) + untouched};

    tell(86, L"正在写入汉化文件");
    if (!store(path(game, kJournal), writeJournal(j))) return {false, reason(L"无法写入 KillingTimeCN.json") + untouched};
    for (const auto& w : work) {
        const wstring p = path(game, w.first);
        File f(p, true);
        const u64 size = j.archives[w.first].size;
        bool ok = f && f.write(size, w.second.tail);
        for (const Edit& e : j.archives[w.first].edits) ok = ok && f.write(e.at, e.after);
        ok = ok && f.flush();
        if (!ok) error = reason(L"无法写入 " + wide(w.first));
        Bytes back;
        if (ok && (!f.read(size, w.second.tail.size(), back) || back != w.second.tail)) { ok = false; error = wide(w.first) + L" 写入后校验失败"; }
        if (!ok) break;
    }
    if (error.empty())
        for (const auto& l : loose)
            if (!store(path(game, l.first), l.second)) { error = reason(L"无法写入 " + wide(l.first)); break; }
    if (error.empty() && inspect(game, payload) != State::Installed) error = L"写入后校验失败";
    if (!error.empty()) {
        wstring second;
        Journal now;
        const bool back = readJournal(game, now) && restore(game, now, progress, 90, 100, known, changed, second);
        return {false, error + (back ? L"\n已经恢复原版" : L"\n请点“恢复原版”还原已经写入的部分")};
    }
    tell(100, L"完成");
    return {true, L"安装完成。从 Steam 启动游戏，在语言菜单里选 English，就会显示中文"};
}

Result uninstall(const wstring& game, const Payload&, const Progress& progress) {
    if (!exists(game + kProgram)) return {false, describe(State::NoGame, {})};
    if (gameRunning()) return {false, L"游戏正在运行，请先退出"};
    if (!exists(path(game, kJournal))) return {false, L"没有安装汉化"};
    if (!mayWrite(game) || !mayWrite(game + L"\\movies")) return {false, L"没有写入游戏目录的权限", true};
    Journal j;
    if (!readJournal(game, j)) return {false, L"KillingTimeCN.json 已损坏，无法还原\n请在 Steam 里验证游戏文件完整性"};
    std::map<string, string> known;
    std::vector<string> changed;
    wstring error;
    if (!restore(game, j, progress, 0, 99, known, changed, error)) return {false, error};
    if (progress) progress(100, L"完成");
    if (changed.empty()) return {true, L"已经恢复原版"};
    wstring names;
    for (const string& n : changed) names += L"\n" + wide(n);
    return {true, L"已经恢复原版。这些文件被游戏更新换过，保持不动：" + names};
}

wstring findGame() {
    const wchar_t place[] = L"\\steamapps\\common\\Killing Time Remastered";
    std::vector<wstring> places;
    wstring steam = registry(HKEY_CURRENT_USER, L"Software\\Valve\\Steam", L"SteamPath");
    std::replace(steam.begin(), steam.end(), L'/', L'\\');
    if (steam.empty()) steam = registry(HKEY_LOCAL_MACHINE, L"SOFTWARE\\Valve\\Steam", L"InstallPath");
    if (!steam.empty()) {
        places.push_back(steam + place);
        Bytes b;
        if (load(steam + L"\\steamapps\\libraryfolders.vdf", b)) {
            const string text(b.begin(), b.end());
            for (size_t at = 0; (at = text.find("\"path\"", at)) != string::npos;) {
                const size_t from = text.find('"', at + 6), to = from == string::npos ? from : text.find('"', from + 1);
                if (to == string::npos) break;
                string p;
                for (size_t i = from + 1; i < to; ++i) { if (text[i] == '\\' && i + 1 < to) ++i; p += text[i]; }
                wstring library = wide(p);
                while (!library.empty() && library.back() == L'\\') library.pop_back();
                places.push_back(library + place);
                at = to;
            }
        }
    }
    for (const wstring& p : places) if (exists(p + kProgram)) return p;
    return {};
}
