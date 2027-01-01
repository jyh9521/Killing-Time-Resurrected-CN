#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <compressapi.h>
#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <zlib.h>
#include "make.h"

using std::string;

namespace {

u64 little(const unsigned char* p, int n) { u64 v = 0; while (n--) v = v << 8 | p[n]; return v; }
void put(Bytes& to, u64 v, int n) { while (n--) { to.push_back(static_cast<unsigned char>(v)); v >>= 8; } }
unsigned big(const unsigned char* p) { return unsigned(p[0]) << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
void putBig(Bytes& to, unsigned v) { for (int s = 24; s >= 0; s -= 8) to.push_back(static_cast<unsigned char>(v >> s)); }

int predict(int kind, int left, int up, int corner) {
    if (kind == 1) return left;
    if (kind == 2) return up;
    if (kind == 3) return (left + up) / 2;
    if (kind != 4) return 0;
    const int p = left + up - corner, x = abs(p - left), y = abs(p - up), z = abs(p - corner);
    return x <= y && x <= z ? left : y <= z ? up : corner;
}

struct Shape { unsigned width = 0, height = 0; size_t pixel = 0, row = 0; };

// 8 bits per channel, not interlaced, as all pictures of the game are.
bool shapeOf(const unsigned char* png, size_t size, Shape& s) {
    static const unsigned char head[] = {0x89, 'P', 'N', 'G', 13, 10, 26, 10, 0, 0, 0, 13, 'I', 'H', 'D', 'R'};
    if (size < 33 || memcmp(png, head, sizeof head)) return false;
    s.width = big(png + 16);
    s.height = big(png + 20);
    const int type = png[25];
    s.pixel = type == 2 ? 3 : type == 6 ? 4 : type == 3 || type == 0 ? 1 : 0;
    if (png[24] != 8 || !s.pixel || png[28] || !s.width || !s.height || s.width > 16384 || s.height > 16384) return false;
    s.row = s.width * s.pixel;
    return true;
}

bool pixelsOf(const Bytes& png, Shape& s, Bytes& out) {
    if (!shapeOf(png.data(), png.size(), s)) return false;
    Bytes packed;
    for (size_t at = 8; at + 12 <= png.size();) {
        const size_t n = big(&png[at]);
        if (n > png.size() - at - 12) return false;
        if (!memcmp(&png[at + 4], "IDAT", 4)) packed.insert(packed.end(), &png[at + 8], &png[at + 8] + n);
        at += n + 12;
    }
    Bytes raw((s.row + 1) * s.height);
    uLongf size = static_cast<uLongf>(raw.size());
    if (uncompress(raw.data(), &size, packed.data(), static_cast<uLong>(packed.size())) != Z_OK || size != raw.size()) return false;
    out.assign(s.row * s.height, 0);
    for (size_t y = 0; y < s.height; ++y) {
        const unsigned char* from = &raw[(s.row + 1) * y];
        unsigned char* to = &out[s.row * y];
        const unsigned char* up = y ? to - s.row : nullptr;
        const int kind = *from++;
        if (kind > 4) return false;
        for (size_t i = 0; i < s.row; ++i)
            to[i] = static_cast<unsigned char>(from[i] + predict(kind, i >= s.pixel ? to[i - s.pixel] : 0, up ? up[i] : 0, up && i >= s.pixel ? up[i - s.pixel] : 0));
    }
    return true;
}

bool packPixels(const Bytes& pixels, const Shape& s, Bytes& out) {
    Bytes raw((s.row + 1) * s.height), line(s.row);
    for (size_t y = 0; y < s.height; ++y) {
        const unsigned char *from = &pixels[s.row * y], *up = y ? from - s.row : nullptr;
        unsigned char* to = &raw[(s.row + 1) * y];
        u64 best = ~0ull;
        for (int kind = 0; kind < (s.pixel == 1 ? 1 : 5); ++kind) {  // pictures with a palette do better without
            u64 sum = 0;
            for (size_t i = 0; i < s.row; ++i) {
                line[i] = static_cast<unsigned char>(from[i] - predict(kind, i >= s.pixel ? from[i - s.pixel] : 0, up ? up[i] : 0, up && i >= s.pixel ? up[i - s.pixel] : 0));
                sum += abs(static_cast<signed char>(line[i]));
            }
            if (sum >= best) continue;
            best = sum;
            to[0] = static_cast<unsigned char>(kind);
            memcpy(to + 1, line.data(), s.row);
        }
    }
    uLongf size = compressBound(static_cast<uLong>(raw.size()));
    out.resize(size);
    if (compress2(out.data(), &size, raw.data(), static_cast<uLong>(raw.size()), 6) != Z_OK) return false;
    out.resize(size);
    return true;
}

const char k64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

struct Parser {
    const unsigned char *p, *end;
    int depth = 0;
    void space() { while (p < end && strchr(" \t\r\n", *p) && *p) ++p; }
    bool take(char c) { space(); if (p == end || *p != c) return false; ++p; return true; }
    bool text(string& out) {
        if (!take('"')) return false;
        while (p < end && *p != '"') {
            if (*p == '\\') {  // names and base64 never need more than this
                if (++p == end || !strchr("\"\\/", *p)) return false;
            }
            out += static_cast<char>(*p++);
        }
        return p < end && *p++ == '"';
    }
    bool value(Json& out) {
        if (++depth > 20) return false;
        space();
        if (p == end) return false;
        bool ok = true;
        if (*p == '"') { out.kind = Json::Text; ok = text(out.text); }
        else if (*p == '{') {
            out.kind = Json::Object;
            ++p;
            if (!take('}')) {
                do {
                    string key;
                    ok = text(key) && take(':') && value(out.object[key]);
                } while (ok && take(','));
                ok = ok && take('}');
            }
        } else if (*p == '[') {
            out.kind = Json::List;
            ++p;
            if (!take(']')) {
                do { out.list.emplace_back(); ok = value(out.list.back()); } while (ok && take(','));
                ok = ok && take(']');
            }
        } else if (*p >= '0' && *p <= '9') {
            out.kind = Json::Number;
            while (p < end && *p >= '0' && *p <= '9') out.number = out.number * 10 + (*p++ - '0');
        } else if (end - p >= 4 && !memcmp(p, "null", 4)) p += 4;
        else ok = false;
        --depth;
        return ok;
    }
};

}  // namespace

string lower(string s) {
    for (char& c : s) if (c >= 'A' && c <= 'Z') c += 32;
    return s;
}

Bytes unpack(const unsigned char* data, size_t size) {
    DECOMPRESSOR_HANDLE d = nullptr;
    SIZE_T whole = 0;
    Bytes out;
    if (!CreateDecompressor(COMPRESS_ALGORITHM_LZMS, nullptr, &d)) return out;
    Decompress(d, data, size, nullptr, 0, &whole);
    if (GetLastError() == ERROR_INSUFFICIENT_BUFFER && whole < 1u << 30) {
        out.resize(whole);
        if (!Decompress(d, data, size, out.data(), out.size(), &whole)) out.clear();
    }
    CloseDecompressor(d);
    return out;
}

// Records of (place in the original, bytes to copy, count of new bytes) followed by the new bytes.
bool undelta(const Bytes& original, const unsigned char* d, size_t size, Bytes& out) {
    out.clear();
    for (size_t at = 0; at < size;) {
        if (size - at < 12) return false;
        const u64 from = little(d + at, 4), copy = little(d + at + 4, 4), fresh = little(d + at + 8, 4);
        at += 12;
        if (from + copy > original.size() || fresh > size - at) return false;
        out.insert(out.end(), original.begin() + static_cast<ptrdiff_t>(from), original.begin() + static_cast<ptrdiff_t>(from + copy));
        out.insert(out.end(), d + at, d + at + fresh);
        at += static_cast<size_t>(fresh);
    }
    return true;
}

// The bytes before and after the picture data, each with its length, then a difference of the pixels.
bool remakePng(const Bytes& original, const unsigned char* d, size_t size, Bytes& out) {
    if (size < 8) return false;
    const size_t head = static_cast<size_t>(little(d, 4)), tail = static_cast<size_t>(little(d + 4, 4));
    if (head > size - 8 || tail > size - 8 - head) return false;
    const unsigned char* at = d + 8;
    Shape was, is;
    Bytes before, after, packed;
    if (!shapeOf(at, head, is) || !pixelsOf(original, was, before) || !undelta(before, at + head + tail, size - 8 - head - tail, after)) return false;
    if (after.size() != is.row * is.height || !packPixels(after, is, packed)) return false;
    out.assign(at, at + head);
    putBig(out, static_cast<unsigned>(packed.size()));
    const size_t kind = out.size();
    out.insert(out.end(), {'I', 'D', 'A', 'T'});
    out.insert(out.end(), packed.begin(), packed.end());
    putBig(out, crc32(0, &out[kind], static_cast<uInt>(out.size() - kind)));
    out.insert(out.end(), at + head, at + head + tail);
    return true;
}

string encode64(const Bytes& b) {
    string out;
    for (size_t i = 0; i < b.size(); i += 3) {
        const size_t n = (std::min)(b.size() - i, size_t(3));
        const unsigned v = b[i] << 16 | (n > 1 ? b[i + 1] << 8 : 0) | (n > 2 ? b[i + 2] : 0);
        out += k64[v >> 18];
        out += k64[v >> 12 & 63];
        out += n > 1 ? k64[v >> 6 & 63] : '=';
        out += n > 2 ? k64[v & 63] : '=';
    }
    return out;
}

bool decode64(const string& text, Bytes& out) {
    out.clear();
    unsigned v = 0;
    int bits = 0;
    for (char c : text) {
        if (c == '=') break;
        const char* at = c ? strchr(k64, c) : nullptr;
        if (!at) return false;
        v = v << 6 | static_cast<unsigned>(at - k64);
        if ((bits += 6) >= 8) out.push_back(static_cast<unsigned char>(v >> (bits -= 8)));
    }
    return text.size() % 4 == 0;
}

const Json* Json::find(const char* key) const {
    const auto f = object.find(key);
    return f == object.end() ? nullptr : &f->second;
}

bool parseJson(const Bytes& text, Json& out) {
    Parser p{text.data(), text.data() + text.size()};
    if (!p.value(out)) return false;
    p.space();
    return p.p == p.end;
}

// ---- .kpf: a zip without compression

bool listKpf(u64 size, const Reader& read, std::vector<Member>& out) {
    Bytes end, raw;
    if (size < 22 || !read(size - 22, 22, end) || little(end.data(), 4) != 0x06054b50) return false;
    const u64 count = little(&end[10], 2), length = little(&end[12], 4), at = little(&end[16], 4);
    if (at + length + 22 != size || !read(at, static_cast<size_t>(length), raw)) return false;
    size_t pos = 0;
    for (u64 i = 0; i < count; ++i) {
        if (raw.size() - pos < 46 || little(&raw[pos], 4) != 0x02014b50) return false;
        const size_t name = static_cast<size_t>(little(&raw[pos + 28], 2));
        const size_t whole = 46 + name + static_cast<size_t>(little(&raw[pos + 30], 2) + little(&raw[pos + 32], 2));
        if (whole > raw.size() - pos) return false;
        Member m;
        m.name.assign(raw.begin() + static_cast<ptrdiff_t>(pos + 46), raw.begin() + static_cast<ptrdiff_t>(pos + 46 + name));
        m.record.assign(raw.begin() + static_cast<ptrdiff_t>(pos), raw.begin() + static_cast<ptrdiff_t>(pos + whole));
        m.at = little(&raw[pos + 42], 4);
        m.size = static_cast<unsigned>(little(&raw[pos + 24], 4));
        if (little(&raw[pos + 10], 2) || little(&raw[pos + 20], 4) != m.size) return false;
        out.push_back(std::move(m));
        pos += whole;
    }
    return true;
}

bool readMember(const Member& m, const Reader& read, Bytes& out) {
    Bytes head;
    if (!read(m.at, 30, head) || little(head.data(), 4) != 0x04034b50) return false;
    return read(m.at + 30 + little(&head[26], 2) + little(&head[28], 2), m.size, out);
}

// The new files and a new directory, to go behind the old end of the archive.
bool kpfTail(std::vector<Member> members, u64 start, const std::map<string, Bytes>& files, Bytes& out) {
    const unsigned date = 1 << 5 | 1 | 45 << 9;
    std::map<string, size_t> places;
    for (size_t i = 0; i < members.size(); ++i) places[lower(members[i].name)] = i;
    for (const auto& f : files) {
        const auto place = places.find(lower(f.first));
        if (place == places.end()) return false;
        Member& m = members[place->second];
        const u64 at = start + out.size();
        const unsigned crc = crc32(0, f.second.data(), static_cast<uInt>(f.second.size()));
        const auto common = [&](Bytes& to) {
            put(to, 0, 6);
            put(to, date, 2);
            put(to, crc, 4);
            put(to, f.second.size(), 4);
            put(to, f.second.size(), 4);
            put(to, m.name.size(), 2);
            put(to, 0, 2);
        };
        put(out, 0x04034b50, 4);
        put(out, 20, 2);
        common(out);
        out.insert(out.end(), m.name.begin(), m.name.end());
        out.insert(out.end(), f.second.begin(), f.second.end());
        m.record.clear();
        put(m.record, 0x02014b50, 4);
        put(m.record, 20, 2);
        put(m.record, 20, 2);
        common(m.record);
        put(m.record, 0, 6);
        put(m.record, 0x20, 4);
        put(m.record, at, 4);
        m.record.insert(m.record.end(), m.name.begin(), m.name.end());
    }
    const u64 directory = start + out.size();
    for (const Member& m : members) out.insert(out.end(), m.record.begin(), m.record.end());
    const u64 length = start + out.size() - directory;
    if (start + out.size() >= 1ull << 31 || members.size() > 0x7fff) return false;  // more than the game can read
    put(out, 0x06054b50, 4);
    put(out, 0, 4);
    put(out, members.size(), 2);
    put(out, members.size(), 2);
    put(out, length, 4);
    put(out, directory, 4);
    put(out, 0, 2);
    return true;
}

// ---- .tarc: a head of 20 bytes, then an entry of 96 bytes for every texture

bool listTarc(const Reader& read, std::map<string, Texture>& out) {
    Bytes head, raw;
    if (!read(0, 20, head) || memcmp(head.data(), "TARC", 4) || little(&head[4], 4) != 2) return false;
    const u64 count = little(&head[8], 4), base = little(&head[12], 8);
    if (count > 200000 || !read(20, static_cast<size_t>(count * 96), raw)) return false;
    for (size_t i = 0; i < count; ++i) {
        const unsigned char* e = &raw[i * 96];
        Texture t;
        t.name = lower(string(reinterpret_cast<const char*>(e), strnlen(reinterpret_cast<const char*>(e), 64)));
        std::replace(t.name.begin(), t.name.end(), '\\', '/');
        t.at = 20 + i * 96;
        t.entry.assign(e, e + 96);
        t.data = base + little(e + 64, 8);
        t.size = static_cast<unsigned>(little(e + 72, 4));
        out[t.name] = std::move(t);
    }
    return true;
}

bool tarcTail(const std::map<string, Texture>& textures, u64 start, const std::map<string, Bytes>& files, Bytes& out, std::vector<Edit>& edits) {
    const auto align = [&] { while ((start + out.size()) % 16) out.push_back(0); };
    align();
    for (const auto& f : files) {
        const auto found = textures.find(lower(f.first));
        if (found == textures.end() || found->second.size != f.second.size()) return false;
        const Texture& t = found->second;
        const u64 base = t.data - little(&t.entry[64], 8);
        Edit e{t.at, t.entry, Bytes(t.entry.begin(), t.entry.begin() + 64)};
        put(e.after, start + out.size() - base, 8);
        e.after.insert(e.after.end(), t.entry.begin() + 72, t.entry.end());
        edits.push_back(std::move(e));
        out.insert(out.end(), f.second.begin(), f.second.end());
        align();
    }
    return true;
}
