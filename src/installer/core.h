// Installing and removing the translation. No window code here, so tests can drive it.
#pragma once
#include <functional>
#include <string>
#include "make.h"

struct Payload {
    std::string version;
    struct Input { std::string name; u64 size; std::string sha; };
    struct Part { char kind; std::string home, name, sha; size_t at, size; };  // kinds: see tools/build_installer.py
    std::vector<Input> inputs;
    std::vector<Part> parts;
    Bytes data;
};

bool readPayload(const unsigned char* packed, size_t size, Payload& out);

enum class State {
    NoGame,       // the folder does not hold the game
    Ready,        // files of the supported size, no translation
    Installed,    // this version is installed
    Partial,      // some files were put back, for example by a file check in Steam, or a run was interrupted
    Other,        // another version of the translation
    Unsupported,  // a file of another size
};

struct Result { bool ok; std::wstring text; bool needsRights = false; };
using Progress = std::function<void(int percent, const wchar_t* step)>;

State inspect(const std::wstring& game, const Payload& payload, std::wstring* file = nullptr);
std::wstring describe(State state, const std::wstring& file);
Result install(const std::wstring& game, const Payload& payload, const Progress& progress = {});
Result uninstall(const std::wstring& game, const Payload& payload, const Progress& progress = {});
std::wstring findGame();

extern int g_stopAt;  // tests: end the process before the n-th change to the disk
