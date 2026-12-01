// Banco di prova: comprime e decomprime con il codice del firmware Meshtastic 2.7.26, come fa AtakPluginModule.
// Righe in ingresso: "c <olen> <esadecimale del testo>" oppure "d <olen> <esadecimale dei dati compressi>".
// In uscita: "<lunghezza restituita> <esadecimale del campo fino al primo zero>" (il firmware tratta il campo come stringa C).
#include "unishox2.h"
#include <cstdio>
#include <cstring>
#include <string>
#include <iostream>
static std::string dehex(const std::string &h) { std::string o; for (size_t i = 0; i + 1 < h.size(); i += 2) o.push_back((char)strtol(h.substr(i, 2).c_str(), 0, 16)); return o; }
int main() {
    std::string modo, hex; int olen;
    while (std::cin >> modo >> olen >> hex) {
        if (hex == "-") hex = "";
        std::string in = dehex(hex);
        static char out[4096]; memset(out, 0, sizeof(out));
        int n = modo == "c" ? unishox2_compress_lines(in.data(), (int)in.size(), out, olen, USX_PSET_DFLT, NULL)
                            : unishox2_decompress_lines(in.data(), (int)in.size(), out, olen, USX_PSET_DFLT, NULL);
        size_t l = modo == "c" ? (n > 0 ? (size_t)n : 0) : strnlen(out, sizeof(out) - 1);
        printf("%d ", n);
        if (!l) printf("-");
        for (size_t j = 0; j < l; j++) printf("%02x", (unsigned char)out[j]);
        printf("\n");
    }
}
