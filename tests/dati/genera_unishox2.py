"""Scrive tests/dati/unishox2.json: testi compressi dal codice C del firmware Meshtastic 2.7.26 (unishox2.cpp,
come li comprime AtakPluginModule: USX_PSET_DFLT, campo di 120 byte) e, per dati rovinati, quello che il firmware
ne ricava. Si rilancia solo se cambia il firmware di riferimento; le prove usano il file gia' scritto.

  git clone --depth 1 -b v2.7.26.54e0d8d https://github.com/meshtastic/firmware fw
  g++ -O1 -w -Ifw/src/mesh/compression fw/src/mesh/compression/unishox2.cpp tests/dati/banco_unishox2.cpp -o usx
  python3 tests/dati/genera_unishox2.py ./usx
"""
import json, os, random, subprocess, sys

BANCO = sys.argv[1] if len(sys.argv) > 1 else "./usx"
QUI = os.path.dirname(os.path.abspath(__file__))
random.seed(2726)
fissi = ["12-ROSSI", "05-BIANCHI", "07-BIANCHI", "21-VERDI", "ICARO-1234", "ANDROID-1a2b3c4d5e6f7a8b",
         "ANDROID-1a2b3c4d5e6f7a8b|3f2a9c", "Gateway CNSAS Varese", "Tracker Zaino 3", "3F2504E0-4F89-11D3-9A0C-0305E82C3301",
         "3f2504e0-4f89-11d3-9a0c-0305e82c3301", "All Chat Rooms", "Sono al rifugio, tutto ok", "Arrivati al rifugio",
         "Squadra 1 al punto 3: 2 feriti lievi, ETA 15:30!", "2026-11-29T15:07:00.123Z", "(035) 123-4567", "15:07:33",
         "https://takit.org/x", "aaaaaaaaaaaaaaaaaaaa", "a", "A", "é", "Perché è così? Già, più giù.", "ROSSI ROSSI ROSSI ROSSI ROSSI",
         "ciao ciao ciao ciao ciao ciao", "!a1b2c3d4", "Привет, как дела", "山岳救助", "🚁 in arrivo", "VECCHIO-ATAK",
         "ANDROID-9|msg1", "ANDROID-9", "08-NERI", "Rifugio Campo dei Fiori", "x" * 100]
alf = ["abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "0123456789", " -_.,:;/|@#'\"(){}[]<>=+*&%$!?", "àèéìòùç", "0123456789abcdef"]
casuali = []
for _ in range(160):
    q = random.sample(alf, random.randint(1, 3))
    casuali.append("".join(random.choice(random.choice(q)) for _ in range(random.randint(1, 60))))
def banco(righe):
    r = subprocess.run([BANCO], input="\n".join(righe) + "\n", capture_output=True, text=True, check=True)
    return [x.split() for x in r.stdout.splitlines()]
testi = list(dict.fromkeys(fissi + casuali))
compressi = banco([f"c 119 {t.encode().hex()}" for t in testi])
voci, grezzi = [], []
for t, (n, h) in zip(testi, compressi):
    assert int(n) > 0, t
    c = bytes.fromhex(h)
    filo = c.split(b"\0", 1)[0]          # il firmware spedisce il campo come stringa: fino al primo zero
    grezzi.append(filo)
voluti = banco([f"d 119 {(c.hex() or '-')}" for c in grezzi])
for t, c, (n, h) in zip(testi, grezzi, voluti):
    esce = bytes.fromhex(h) if h != "-" else b""
    voci.append({"testo": t, "compresso": c.hex(), "intero": esce == t.encode()} if esce == t.encode() else
                {"testo": t, "compresso": c.hex(), "intero": False, "decompresso": esce.hex()})
rovinati = []
for c in grezzi:
    if len(c) > 2 and random.random() < 0.5:
        b = bytearray(c)
        if random.random() < 0.5: b = b[:random.randint(1, len(b) - 1)]
        else: b[random.randrange(len(b))] ^= 1 << random.randrange(8)
        rovinati.append(bytes(b))
for _ in range(60):
    rovinati.append(bytes(random.randrange(1, 256) for _ in range(random.randint(1, 30))))
esiti = banco([f"d 119 {r.hex()}" for r in rovinati])
json.dump({"da": "firmware Meshtastic 2.7.26 (v2.7.26.54e0d8d), src/mesh/compression/unishox2.cpp, USX_PSET_DFLT, campo di 120 byte",
           "come": "tests/dati/banco_unishox2.cpp e tests/dati/genera_unishox2.py (servono i sorgenti del firmware e g++)",
           "testi": voci, "rovinati": [[r.hex(), (h if h != "-" else "")] for r, (n, h) in zip(rovinati, esiti)]},
          open(os.path.join(QUI, "unishox2.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(voci), "testi,", sum(1 for v in voci if v["intero"]), "interi,", len(rovinati), "rovinati")
print([v["testo"][:30] for v in voci if not v["intero"]][:10])
