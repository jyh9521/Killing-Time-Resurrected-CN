// Turns the packed differences into finished files, using the player's own game files. No disk access here.
#pragma once
#include <functional>
#include <map>
#include <string>
#include <utility>
#include <vector>

typedef std::vector<unsigned char> Bytes;
typedef unsigned long long u64;

Bytes unpack(const unsigned char* data, size_t size);  // what tools/build_installer.py has compressed; empty on failure
bool undelta(const Bytes& original, const unsigned char* delta, size_t size, Bytes& out);
bool remakePng(const Bytes& original, const unsigned char* delta, size_t size, Bytes& out);

std::string encode64(const Bytes& data);
bool decode64(const std::string& text, Bytes& out);

// The journal of the patch, the only JSON read here.
struct Json {
    enum Kind { Null, Number, Text, List, Object } kind = Null;
    u64 number = 0;
    std::string text;
    std::vector<Json> list;
    std::map<std::string, Json> object;
    const Json* find(const char* key) const;
};
bool parseJson(const Bytes& text, Json& out);

// Archives of the game. `read` gets bytes of the original file.
typedef std::function<bool(u64 at, size_t n, Bytes& to)> Reader;
struct Member { std::string name; Bytes record; u64 at = 0; unsigned size = 0; };
bool listKpf(u64 size, const Reader& read, std::vector<Member>& out);
bool readMember(const Member& m, const Reader& read, Bytes& out);
bool kpfTail(std::vector<Member> members, u64 start, const std::map<std::string, Bytes>& files, Bytes& out);

struct Texture { std::string name; u64 at = 0; Bytes entry; u64 data = 0; unsigned size = 0; };
bool listTarc(const Reader& read, std::map<std::string, Texture>& out);
struct Edit { u64 at; Bytes before, after; };
bool tarcTail(const std::map<std::string, Texture>& textures, u64 start, const std::map<std::string, Bytes>& files, Bytes& out, std::vector<Edit>& edits);

std::string lower(std::string s);
