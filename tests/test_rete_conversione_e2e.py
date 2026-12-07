"""Conversione nel server, dal vero (dalla 1.27.0): un gateway della rete che non parla con il TAK Server chiede di
entrare; approvato dalla pagina apre il tunnel SSH (sshd vero) con due porte, la sua pagina e i suoi pacchetti, e il
convertitore di questo server (lo stesso programma del gateway) li manda al TAK Server e gli chiede di trasmettere
alle radio quello che dal TAK Server arriva per loro."""
import json
import os
import subprocess
import sys
import time
import zipfile

import pytest

from conftest import AMBIENTE, TakFinto, porta_libera
from test_rete_e2e import RETE, Rete, aspetta, pulisci_utenti, nuova_chiave, pytestmark  # noqa: F401
from test_rete_ascolto_e2e import pacchetto_posizione
import mesh2tak as m

NOMI = ["meshtastic.prova.lan", "meshtastic-altro.prova.lan"]


@pytest.fixture(scope="module")
def rete(tmp_path_factory, pki):
    righe = open("/etc/hosts").read()
    with open("/etc/hosts", "a") as f:
        for n in NOMI:
            if n not in righe:
                f.write(f"127.0.0.1 {n}\n")
    pulisci_utenti()
    subprocess.run(["userdel", "mesh2tak-converte"], capture_output=True)
    r = Rete(tmp_path_factory.mktemp("rete"), pki)
    r.pki = pki
    di_prima = r.ambiente
    # niente download delle librerie; e il passaggio "di nuovo al gateway" non aspetta un minuto e mezzo il Raspberry
    r.ambiente = lambda: dict(di_prima(), RETE_PROVA_PYTHON=sys.executable, RETE_PROVA_ATTESA_CONVERSIONE="3")
    r.tak = TakFinto(pki, r.c)
    r.convertitore = None
    r.pacchetti = None
    yield r
    if r.convertitore is not None:
        r.convertitore.terminate()
        r.convertitore.wait(10)
    if r.pacchetti is not None:
        r.pacchetti.ferma()
    r.tak.ferma()
    r.ferma()
    subprocess.run(["userdel", "mesh2tak-converte"], capture_output=True)


def registro(rete):
    return json.load(open(rete.r / "etc/mesh2tak-rete/registro.json"))["ponti"]


def registrazione(rete):
    [reg] = [json.load(open(f)) for f in (rete.r / "var/lib/mesh2tak-rete/accesso").glob("*.json")]
    return reg


def test_1_senza_certificato_non_si_approva(rete, tmp_path):
    esito, uscita = rete.esegui("installa")
    assert esito == 0, uscita
    rete.avvia_servizio()
    # il Raspberry "altro": la sua pagina (quella di prova della rete) e la porta dei pacchetti per il server
    rete.cfg.conversione = "server"           # lo stato che la pagina legge dal gateway dice chi converte
    rete.trasmessi, rete.riferiti = [], []
    rete.pacchetti = m.Inoltro(porta_libera())
    rete.pacchetti.principale = True
    rete.pacchetti.trasmetti = lambda filo: (rete.trasmessi.append(filo), (200, {"esito": "trasmesso"}))[1]
    rete.pacchetti.riferisci = rete.riferiti.append
    rete.pacchetti.aggiunte = lambda: {"impostazioni": {"squadra": "Red", "invio": True, "validita_min": 90,
                                                         "aggiornamento_min": 0.01, "tempo_radio_percento": 10},
                                        "icone": None, "pausa": None}
    rete.pacchetti.avvia()
    rete.ponte.pacchetti = rete.pacchetti
    chiave = nuova_chiave(tmp_path, "altro")
    cfg = m.Config(**{**rete.cfg.__dict__, "accesso_chiave": str(chiave), "accesso_nome": "altro"})
    a = m.AccessoEsterno(cfg, rete.porta_pagina, porta_pacchetti=rete.pacchetti.porta)
    a.ATTESA_REGISTRAZIONE = (0.5, 0.5)
    a.RICHIESTA_OGNI_S = a.RICHIESTA_RIPROVA_S = a.ATTESA_PORTA_OCCUPATA_S = a.DURATA_STABILE_S = 1.0
    a.ATTESA_RETE = (0.5, 1.0)
    a.ATTESA_RIFIUTO_S = 3.0
    a.CONFERMA_S = 0.5
    a.contesto_https = rete.contesto()
    a.avvia()
    rete.altri.append(a)
    rete.a = a
    rete.accesso = a                          # (lo stato della pagina di prova dice com'e' il tunnel)
    assert aspetta(lambda: a.stato()["richiesta"] == "in_attesa", 30), a.stato()
    [r] = rete.stato_api()["richieste"]
    assert r["nome"] == "altro" and r["conversione"] is True and r["ascolto"] is False
    codice, d = rete.api("POST", "/api/approva", {"id": r["id"]})
    assert codice == 202, d
    assert aspetta(lambda: any(x["esito"] == "errore" for x in rete.stato_api()["lavori"]), 60), rete.esiti_lavora
    [lavoro] = rete.stato_api()["lavori"]
    assert "manca il certificato" in lavoro["messaggio"] and "certificato-convertitore" in lavoro["messaggio"]
    assert "ponte-altro" not in rete.sshd_log() and not a.stato()["collegato"]
    assert registro(rete) == {}


def test_2_con_il_certificato_il_server_converte(rete, tmp_path):
    pki = rete.pki
    z = tmp_path / "conversione-integration.zip"
    with zipfile.ZipFile(z, "w") as f:
        for nome in ("meshtastic-cnsas.pem", "meshtastic-cnsas-plain.key", "ca-chain.pem"):
            f.write(pki / nome, nome)
        f.writestr("README.txt", f"Server: 127.0.0.1\nPort: {rete.tak.porta}\n")
    esito, uscita = rete.esegui("certificato-convertitore", "--pacchetto", str(z))
    assert esito == 0, uscita
    conf = rete.r / "etc/mesh2tak-rete/convertitore"
    assert aspetta(lambda: [x for x in rete.stato_api()["richieste"] if x["stato"] in ("attesa", "errore")], 30)
    [r] = rete.stato_api()["richieste"]
    codice, d = rete.api("POST", "/api/approva", {"id": r["id"]})
    assert codice == 202, d
    assert aspetta(lambda: rete.a.stato()["collegato"], 90), (rete.a.stato(), rete.esiti_lavora)
    # per il server e' un gateway normale (la sua pagina su "porta"), con una porta in piu' per i pacchetti
    p = registro(rete)["altro"]
    assert p["conversione"] is True and p["porta_pacchetti"] != p["porta"] and "ascolto" not in p
    reg = registrazione(rete)
    assert reg["porta"] == p["porta"] and reg["pacchetti"] == p["porta_pacchetti"] and "inoltro" not in reg
    riga = (rete.r / "etc/mesh2tak-rete/chiavi/ponte-altro").read_text()
    assert f'permitlisten="127.0.0.1:{p["porta"]}",permitlisten="127.0.0.1:{p["porta_pacchetti"]}"' in riga
    assert rete.a.stato()["pacchetti"] is True
    assert "systemctl enable --now mesh2tak-rete-converte@altro.service" in rete.log.read_text()
    testo = (conf / "altro.conf").read_text()
    assert f"collegamento = inoltro:http://127.0.0.1:{p['porta_pacchetti']}" in testo and "attiva = no" in testo
    # il convertitore, come lo farebbe partire systemd
    rete.convertitore = subprocess.Popen(
        [sys.executable, str(rete.r / "opt/mesh2tak-rete/convertitore/mesh2tak.py"), "-c", str(conf / "altro.conf")],
        env=dict(AMBIENTE, MESH2TAK_ATTESE="0.1"), stdout=open(rete.c / "convertitore.log", "w"),
        stderr=subprocess.STDOUT)
    rete.pacchetti.descrivi({"num": 0x11111111, "preset": "MEDIUM_FAST", "salti": 3, "potenza_dbm": 27,
                             "regione": "EU_868", "canali": [[0, "Pubblico", False], [1, "Squadra", True]],
                             "canali_ok": [1],
                             "nodi": {str(0x22222222): {"num": 0x22222222, "user": {"id": "!22222222",
                                                                                   "longName": "Radio di prova",
                                                                                   "shortName": "RP"}}}})

    def manda():
        mp = pacchetto_posizione(0x22222222, 45.82, 8.83)
        rete.pacchetti.aggiungi({"raw": mp, "decoded": {}})
        return [e for e in rete.tak.eventi() if e.get("uid") == "!22222222"]
    registro_conv = lambda: (rete.c / "convertitore.log").read_text()[-3000:]   # noqa: E731
    assert aspetta(manda, 40), registro_conv()
    eventi = manda()
    assert abs(eventi[-1]["lat"] - 45.82) < 1e-4 and abs(eventi[-1]["lon"] - 8.83) < 1e-4
    # il convertitore dice al gateway (dal tunnel) che arriva al TAK Server: e' quello che mostra la pagina della rete
    assert aspetta(lambda: any((x.get("tak") or {}).get("collegato") is True for x in rete.riferiti), 40), registro_conv()
    assert rete.riferiti[-1]["versione"] == m.VERSIONE
    assert rete.riferiti[-1]["tak"]["server"] == f"127.0.0.1:{rete.tak.porta}"
    assert "ha affidato la conversione a questo server" in (rete.c / "convertitore.log").read_text()
    # lo stato sulla pagina della rete arriva dal gateway, e la pagina sa chi converte
    codice, corpo, _ = rete.chiedi(f"{RETE}/stato/altro.json")
    assert codice == 200, corpo[:300]
    st = json.loads(corpo)
    assert st["conversione"]["dove"] == "server" and st["conversione"]["tunnel"] is True
    assert st["impostazioni"]["conversione"] == "server" and st["ascolto"] is False
    codice, corpo, _ = rete.chiedi(f"{RETE}/ponti.json")
    [voce] = json.loads(corpo)["ponti"]
    assert voce["conversione"] is True and "ascolto" not in voce and voce["indirizzo"]
    # dalla porta dei pacchetti, sul server, si arriva solo passando dal tunnel: e ci passa anche la trasmissione
    import base64
    import urllib.request
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    rq = urllib.request.Request(f"http://127.0.0.1:{p['porta_pacchetti']}/inoltro/trasmetti",
                                data=json.dumps({"filo": base64.b64encode(b"\x07" * 25).decode()}).encode(),
                                method="POST", headers={"Content-Type": "application/json", "X-Mesh2tak": "1"})
    with apri.open(rq, timeout=20) as risposta:
        assert risposta.status == 200
    assert b"\x07" * 25 in rete.trasmessi


def test_3_dalla_pagina_di_nuovo_al_gateway(rete):
    """Finche' il Raspberry non ha cambiato il convertitore resta acceso; quando ha cambiato, il server sistema."""
    codice, d = rete.api("POST", "/api/gestisci-ponte", {"nome": "altro", "azione": "impostazioni",
                                                        "valori": {"conversione": "gateway"}})
    assert codice == 202, d

    def esito(lavoro):
        return next((x for x in rete.stato_api()["lavori"] if x["id"] == lavoro and x["esito"] in ("ok", "errore")), None)
    assert aspetta(lambda: esito(d["lavoro"]), 90), rete.esiti_lavora
    fatto = esito(d["lavoro"])
    assert fatto["esito"] == "ok" and "continua a convertire questo server" in fatto["messaggio"], fatto
    p = registro(rete)["altro"]
    assert p["conversione"] is True and p["conversione_via"] and registrazione(rete)["pacchetti"] == p["porta_pacchetti"]
    assert registrazione(rete)["azioni"][-1]["valori"] == {"conversione": "gateway"}
    assert "systemctl disable --now mesh2tak-rete-converte@altro.service" not in rete.log.read_text()
    codice, corpo, _ = rete.chiedi(f"{RETE}/ponti.json")
    assert json.loads(corpo)["ponti"][0]["conversione_via"] is True
    # il Raspberry cambia (qui: il suo stato lo dice) e al comando successivo il server spegne il convertitore
    rete.cfg.conversione = "gateway"
    rete.ponte.pacchetti = None
    assert aspetta(lambda: rete.a.stato()["collegato"], 60), rete.a.stato()
    codice, d = rete.api("POST", "/api/gestisci-ponte", {"nome": "altro", "azione": "impostazioni",
                                                        "valori": {"conversione": "gateway"}})
    assert codice == 202, d
    assert aspetta(lambda: esito(d["lavoro"]), 90), rete.esiti_lavora
    assert esito(d["lavoro"])["esito"] == "ok", esito(d["lavoro"])
    p = registro(rete)["altro"]
    assert "conversione" not in p and "porta_pacchetti" not in p and "conversione_via" not in p
    assert "pacchetti" not in registrazione(rete)
    assert (rete.r / "etc/mesh2tak-rete/chiavi/ponte-altro").read_text().count("permitlisten") == 1
    assert "systemctl disable --now mesh2tak-rete-converte@altro.service" in rete.log.read_text()
    assert not (rete.r / "etc/mesh2tak-rete/convertitore/altro.conf").exists()
    codice, corpo, _ = rete.chiedi(f"{RETE}/ponti.json")
    assert "conversione" not in json.loads(corpo)["ponti"][0]
    # il tunnel si riapre con la porta sola della pagina
    assert aspetta(lambda: rete.a.stato()["collegato"] and rete.a.stato()["pacchetti"] is False, 60), rete.a.stato()


def test_4_dalla_pagina_al_server_e_tolto(rete):
    """Un gateway gia' nella rete passa al server dalla pagina; tolto dalla rete, si ferma tutto."""
    codice, d = rete.api("POST", "/api/gestisci-ponte", {"nome": "altro", "azione": "impostazioni",
                                                        "valori": {"conversione": "server"}})
    assert codice == 202, d
    assert aspetta(lambda: registro(rete)["altro"].get("conversione") is True, 90), rete.esiti_lavora
    p = registro(rete)["altro"]
    assert aspetta(lambda: registrazione(rete).get("pacchetti") == p["porta_pacchetti"], 30)
    assert registrazione(rete)["azioni"][-1]["valori"] == {"conversione": "server"}
    assert (rete.r / "etc/mesh2tak-rete/chiavi/ponte-altro").read_text().count("permitlisten") == 2
    assert aspetta(lambda: rete.a.stato()["collegato"] and rete.a.stato()["pacchetti"] is True, 90), rete.a.stato()
    codice, d = rete.api("POST", "/api/rimuovi", {"nome": "altro"})
    assert codice == 202, d
    assert aspetta(lambda: registro(rete) == {}, 60), rete.esiti_lavora
    assert aspetta(lambda: not rete.a.stato()["collegato"], 60)
    assert rete.log.read_text().count("systemctl disable --now mesh2tak-rete-converte@altro.service") >= 2
    assert not (rete.r / "etc/mesh2tak-rete/convertitore/altro.conf").exists()
