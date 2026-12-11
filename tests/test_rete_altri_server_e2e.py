"""Un gateway con due server, dal vero (dalla 1.31.0): questo server non e' il principale del gateway, ma il
Raspberry gli da' tutte le funzioni ('[inoltro] completo = si'). Per questo server e' un gateway normale i cui
pacchetti converte lui: la richiesta, l'approvazione dalla pagina, il tunnel SSH (sshd vero) con la pagina del gateway
e i pacchetti, lo stato come lo vede questo server, i comandi. E il passaggio di un gateway che qui era solo "in
ascolto": va tolto e approvato di nuovo."""
import base64
import json
import subprocess
import sys
import urllib.request
import zipfile

import pytest

from conftest import TakFinto, porta_libera
from test_rete_e2e import RETE, Rete, aspetta, pulisci_utenti, nuova_chiave, pytestmark  # noqa: F401
import mesh2tak as m

NOMI = ["meshtastic.prova.lan", "meshtastic-altro.prova.lan", "meshtastic-vecchio.prova.lan"]
PRINCIPALE = "https://principale.invalid"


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
    r.ambiente = lambda: dict(di_prima(), RETE_PROVA_PYTHON=sys.executable, RETE_PROVA_ATTESA_CONVERSIONE="3")
    r.tak = TakFinto(pki, r.c)
    r.porte = []
    yield r
    for p in r.porte:
        p.ferma()
    r.tak.ferma()
    r.ferma()
    subprocess.run(["userdel", "mesh2tak-converte"], capture_output=True)


def registro(rete):
    return json.load(open(rete.r / "etc/mesh2tak-rete/registro.json"))["ponti"]


def registrazioni(rete):
    return {d["nome"]: d for d in (json.load(open(f)) for f in (rete.r / "var/lib/mesh2tak-rete/accesso").glob("*.json"))}


def veloce(a, rete):
    a.ATTESA_REGISTRAZIONE = (0.5, 0.5)
    a.RICHIESTA_OGNI_S = a.RICHIESTA_RIPROVA_S = a.ATTESA_PORTA_OCCUPATA_S = a.DURATA_STABILE_S = 1.0
    a.ATTESA_RETE = (0.5, 1.0)
    a.ATTESA_RIFIUTO_S = 2.0
    a.CONFERMA_S = 0.5
    a.contesto_https = rete.contesto()
    return a


def sul_raspberry(rete, cfg):
    """Quello che il gateway avvia per un altro server con tutte le funzioni: la porta dei suoi pacchetti, la pagina
    del gateway su una porta sua (con lo stato come lo vede lui) e il collegamento."""
    porta = m.Inoltro(porta_libera())
    altro = m.AltroServer(RETE, porta)
    porta.principale = True
    porta.trasmetti = lambda filo: (rete.trasmessi.append(filo), (200, {"esito": "trasmesso"}))[1]
    porta.riferisci = altro.riferito
    porta.aggiunte = lambda: {"impostazioni": {"squadra": "Red", "invio": True, "tempo_radio_percento": 3},
                              "icone": None, "pausa": None}
    porta.avvia()
    rete.porte.append(porta)
    rete.ponte.per_altri.append(porta)
    porta_pagina = porta_libera()
    rete.g.avvia_pagina_per(porta_pagina, lambda: m.stato_per_un_altro_server(rete.g.fornisci_stato(), cfg, altro))
    altro.accesso = veloce(m.AccessoEsterno(cfg, porta_pagina, rete=RETE, porta_pacchetti=porta.porta, secondario=True),
                           rete)
    return altro


def test_1_chiede_di_entrare_come_gateway_normale_e_si_approva(rete, tmp_path):
    esito, uscita = rete.esegui("installa")
    assert esito == 0, uscita
    z = tmp_path / "conversione-integration.zip"
    with zipfile.ZipFile(z, "w") as f:
        for nome in ("meshtastic-cnsas.pem", "meshtastic-cnsas-plain.key", "ca-chain.pem"):
            f.write(rete.pki / nome, nome)
        f.writestr("README.txt", f"Server: 127.0.0.1\nPort: {rete.tak.porta}\n")
    esito, uscita = rete.esegui("certificato-convertitore", "--pacchetto", str(z))
    assert esito == 0, uscita
    rete.avvia_servizio()
    rete.trasmessi = []
    chiave = nuova_chiave(tmp_path, "altro")
    cfg = m.Config(**{**rete.cfg.__dict__, "accesso_chiave": str(chiave), "accesso_nome": "altro",
                      "accesso_attivo": True, "accesso_rete": PRINCIPALE})
    rete.altro = altro = sul_raspberry(rete, cfg)
    a = altro.accesso
    a.avvia()
    rete.altri.append(a)
    assert aspetta(lambda: a.stato()["richiesta"] == "in_attesa", 30), a.stato()
    [r] = rete.stato_api()["richieste"]
    assert r["nome"] == "altro" and r["conversione"] is True and r["ascolto"] is False
    codice, d = rete.api("POST", "/api/approva", {"id": r["id"]})
    assert codice == 202, d
    assert aspetta(lambda: a.stato()["collegato"], 90), (a.stato(), rete.esiti_lavora)
    # per questo server e' un gateway normale, con la porta in piu' per i pacchetti: niente "in ascolto"
    p = registro(rete)["altro"]
    assert p["conversione"] is True and p["porta_pacchetti"] != p["porta"] and "ascolto" not in p
    reg = registrazioni(rete)["altro"]
    assert reg["porta"] == p["porta"] and reg["pacchetti"] == p["porta_pacchetti"] and "inoltro" not in reg
    assert a.stato()["pacchetti"] is True and a.stato()["rete"] == RETE
    assert "systemctl enable --now mesh2tak-rete-converte@altro.service" in rete.log.read_text()
    testo = (rete.r / "etc/mesh2tak-rete/convertitore/altro.conf").read_text()
    assert f"collegamento = inoltro:http://127.0.0.1:{p['porta_pacchetti']}" in testo and "attiva = no" in testo


def test_2_lo_stato_e_quello_per_questo_server(rete):
    p = registro(rete)["altro"]
    codice, corpo, _ = rete.chiedi(f"{RETE}/stato/altro.json")
    assert codice == 200, corpo[:300]
    st = json.loads(corpo)
    assert st["secondario"] == {"principale": PRINCIPALE}
    assert st["conversione"]["dove"] == "server" and st["conversione"]["tunnel"] is True
    assert st["tak"]["collegato"] is False, "il convertitore di questo server non si e' ancora fatto sentire"
    assert st["impostazioni"]["conversione"] == "server" and st["impostazioni"]["inoltro_reti"] == ""
    assert st["inoltro"] is None and st["accesso"]["rete"] == RETE and st["accesso"]["collegato"] is True
    # il convertitore di questo server riferisce dal tunnel (come farebbe quello vero), e vale solo per lui
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def manda(percorso, dati):
        rq = urllib.request.Request(f"http://127.0.0.1:{p['porta_pacchetti']}{percorso}", data=json.dumps(dati).encode(),
                                    method="POST", headers={"Content-Type": "application/json", "X-Mesh2tak": "1"})
        with apri.open(rq, timeout=20) as risposta:
            return risposta.status
    assert manda("/inoltro/riferisci", {"versione": m.VERSIONE, "contatori": {"server_eventi": 5}, "coda_radio": 1,
                                        "tak": {"collegato": True, "server": "tak.questo.lan:8089", "dal": 1000}}) == 200
    st = json.loads(rete.chiedi(f"{RETE}/stato/altro.json")[1])
    assert st["tak"] == {"collegato": True, "server": "tak.questo.lan:8089", "dal": 1000, "errore": None}
    assert st["conversione"]["convertitore"]["versione"] == m.VERSIONE and st["conteggi"]["server_eventi"] == 5
    # sulla pagina del gateway per il suo server principale non cambia niente
    del_principale = rete.g.fornisci_stato()
    assert "secondario" not in del_principale and del_principale["tak"].get("server") != "tak.questo.lan:8089"
    assert del_principale["conversione"] is None
    # dal tunnel passa anche la trasmissione alle radio
    assert manda("/inoltro/trasmetti", {"filo": base64.b64encode(b"\x07" * 25).decode()}) == 200
    assert b"\x07" * 25 in rete.trasmessi
    # e la pagina della rete di questo server arriva alla pagina del gateway (radio da lontano, copertura)
    codice, corpo, _ = rete.chiedi(f"{RETE}/radio/altro/schema")
    assert codice in (200, 404) and (codice == 200 or b"gestione delle radio non attiva" in corpo), (codice, corpo[:200])
    voce = next(x for x in json.loads(rete.chiedi(f"{RETE}/ponti.json")[1])["ponti"] if x["nome"] == "altro")
    assert voce["conversione"] is True and "ascolto" not in voce and voce["indirizzo"]


def test_3_da_questo_server_si_comanda(rete):
    codice, d = rete.api("POST", "/api/gestisci-ponte", {"nome": "altro", "azione": "impostazioni",
                                                        "valori": {"squadra": "Red"}})
    assert codice == 202, d
    assert aspetta(lambda: (registrazioni(rete)["altro"].get("azioni") or [{}])[-1].get("valori") == {"squadra": "Red"},
                   60), registrazioni(rete)["altro"]
    azione = registrazioni(rete)["altro"]["azioni"][-1]
    assert azione["azione"] == "impostazioni" and len(azione["id"]) == 16
    # e' la stessa registrazione che mesh2tak-aggiorna legge sul Raspberry (test_comandi_altri_server.py)
    assert rete.altro.accesso.url_registrazione.startswith(RETE + "/accesso/")


def test_4_un_gateway_che_qui_era_in_ascolto_va_tolto_e_lasciato_rientrare(rete, tmp_path):
    """Com'e' sul server vero: il gateway c'era gia' 'in ascolto' (1.23.0-1.30.2), poi sul Raspberry si accende
    'completo'. Finche' qui resta in ascolto il tunnel non si apre (porterebbe la pagina dove si aspettano i
    pacchetti); tolto dalla pagina, la richiesta nuova arriva da sola."""
    chiave = nuova_chiave(tmp_path, "vecchio")
    cfg = m.Config(**{**rete.cfg.__dict__, "accesso_chiave": str(chiave), "accesso_nome": "vecchio",
                      "accesso_attivo": True, "accesso_rete": PRINCIPALE})
    inoltro = m.Inoltro(porta_libera())
    inoltro.avvia()
    rete.porte.append(inoltro)
    prima = veloce(m.AccessoEsterno(cfg, inoltro.porta, rete=RETE, inoltro=True), rete)
    prima.avvia()
    rete.altri.append(prima)
    assert aspetta(lambda: [x for x in rete.stato_api()["richieste"] if x["nome"] == "vecchio"], 30), prima.stato()
    [r] = [x for x in rete.stato_api()["richieste"] if x["nome"] == "vecchio"]
    assert r["ascolto"] is True
    assert rete.api("POST", "/api/approva", {"id": r["id"]})[0] == 202
    assert aspetta(lambda: prima.stato()["collegato"], 90), (prima.stato(), rete.esiti_lavora)
    assert registro(rete)["vecchio"]["ascolto"] is True
    prima.ferma()
    # sul Raspberry: 'completo = si'. Il gateway riparte e si presenta come gateway normale
    altro = sul_raspberry(rete, cfg)
    a = altro.accesso
    a.avvia()
    rete.altri.append(a)
    assert aspetta(lambda: "registrato solo in ascolto" in a.stato()["messaggio"], 30), a.stato()
    assert a.stato()["collegato"] is False and a.controllo in a.stato()["messaggio"]
    assert "va tolto" in a.stato()["messaggio"]
    # tolto dalla pagina: da solo non rientra (e' la regola di sempre per un gateway tolto), ma il server si ricorda
    # come chiede di rientrare adesso, e con "Lascia rientrare" rientra cosi': gateway normale, non piu' in ascolto
    codice, d = rete.api("POST", "/api/rimuovi", {"nome": "vecchio"})
    assert codice == 202, d

    def tolto():
        return [x for x in rete.stato_api()["rifiutate"] if x["nome"] == "vecchio"]
    assert aspetta(lambda: a.stato()["richiesta"] == "rifiutata" and tolto() and tolto()[0].get("conversione") is True,
                   90), (rete.stato_api()["rifiutate"], a.stato(), rete.esiti_lavora)
    [x] = tolto()
    assert x["motivo"] == "tolto" and not x.get("ascolto") and "vecchio" not in registro(rete)
    codice, d = rete.api("POST", "/api/riammetti", {"id": x["id"]})
    assert codice == 202, d
    assert aspetta(lambda: a.stato()["collegato"], 90), (a.stato(), rete.esiti_lavora)
    p = registro(rete)["vecchio"]
    assert p["conversione"] is True and "ascolto" not in p and "porta_inoltro" not in p
    assert a.stato()["pacchetti"] is True
    st = json.loads(rete.chiedi(f"{RETE}/stato/vecchio.json")[1])
    assert st["secondario"] == {"principale": PRINCIPALE} and st["conversione"]["tunnel"] is True
