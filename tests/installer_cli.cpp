// Runs one action of the installer without its window.
// usage: installer_cli inspect|install|uninstall GAME PAYLOAD [STOP_AT]
//        installer_cli remake FOLDER COUNT     (makes N.new from N.old and N.delta)
#define WIN32_LEAN_AND_MEAN
#include <cstdio>
#include <fstream>
#include <iterator>
#include <windows.h>
#include "../src/installer/core.h"

static Bytes load(const std::wstring& path) {
    std::ifstream f(path, std::ios::binary);
    return Bytes(std::istreambuf_iterator<char>(f), {});
}

int wmain(int argc, wchar_t** argv) {
    if (argc < 4) return 2;
    const std::wstring action = argv[1], game = argv[2];
    if (action == L"remake") {
        for (int i = 0; i < _wtoi(argv[3]); ++i) {
            const std::wstring name = game + L"\\" + std::to_wstring(i);
            const Bytes delta = load(name + L".delta");
            Bytes out;
            if (!remakePng(load(name + L".old"), delta.data(), delta.size(), out)) return 1;
            std::ofstream(name + L".new", std::ios::binary).write(reinterpret_cast<const char*>(out.data()), static_cast<std::streamsize>(out.size()));
        }
        return 0;
    }
    const Bytes packed = load(argv[3]);
    Payload payload;
    if (!readPayload(packed.data(), packed.size(), payload)) return 3;
    g_stopAt = argc > 4 ? _wtoi(argv[4]) : 0;
    std::wstring text;
    int code;
    if (action == L"inspect") {
        std::wstring file;
        const State s = inspect(game, payload, &file);
        text = describe(s, file);
        code = 10 + static_cast<int>(s);
    } else {
        const Result r = action == L"install" ? install(game, payload) : uninstall(game, payload);
        text = r.text;
        code = r.ok ? 0 : 1;
    }
    char out[4096];
    WideCharToMultiByte(CP_UTF8, 0, text.c_str(), -1, out, sizeof out, nullptr, nullptr);
    puts(out);
    return code;
}
