"""Altri server con tutte le funzioni (dalla 1.31.0): con '[inoltro] completo = si' un server di 'reti' non riceve
solo la copia dei pacchetti. Per lui il gateway e' un gateway normale i cui pacchetti converte il server: ha la pagina
del gateway (su una porta sua, con lo stato come lo vede lui), comanda e trasmette alle radio con il tempo radio degli
altri server. Restano del server principale le cose che riguardano il legame con lui."""
import json
import socket
import ssl
import time
import urllib.error
import urllib.request

import pytest

from conftest import scrivi_config
from test_bidirezionale import Impianto, aspetta, cot_fresco, ferma, sdk   # noqa: F401
from test_conversione_server import avvia, chiave_ssh, chiedi, conf_convertitore, stato
import mesh2tak as m


def porte_per_la_prova():
    """Una porta dell'inoltro libera insieme alle due che il gateway apre per il primo altro server (+2 e +3)."""
    for _ in range(200):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        base = s.getsockname()[1]
        s.close()
        if base + 3 > 65535:
            continue
        prese = []
        try:
            for p in (base, base + 2, base + 3):
                x = socket.socket()
                prese.append(x)
                x.bind(("127.0.0.1", p))
            return base
        except OSError:
            continue
        finally:
            for x in prese:
                x.close()
    raise RuntimeError("nessuna porta libera per la prova")


def leggi_pagina(porta, percorso):
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    try:
        # (come arriva dal server: passata dal login, con il nome di chi e' entrato)
        richiesta = urllib.request.Request(f"https://127.0.0.1:{porta}{percorso}",
                                           headers={"X-Authentik-Username": "prova"})
        with apri.open(richiesta, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_configurazione(pki, tmp_path):
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path)
    cfg = m.carica_config(str(conf))
    assert cfg.inoltro_completo is False                                     # spento di serie
    assert cfg.porte_per_un_altro(0) == (9449, 9450) and cfg.porte_per_un_altro(1) == (9451, 9452)
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path, accesso_esterno__nome="casa",
                         accesso_esterno__rete="https://127.0.0.1:9", accesso_esterno__chiave=chiave_ssh(tmp_path),
                         inoltro__reti="https://altro.invalid", inoltro__completo="si", inoltro__trasmette="no")
    cfg = m.carica_config(str(conf))
    assert cfg.inoltro_completo is True and cfg.inoltro_trasmette is True     # tutte le funzioni: trasmette anche
    # senza altri server non accende niente, e un convertitore non lo permette a nessuno
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path, inoltro__completo="si")
    cfg = m.carica_config(str(conf))
    assert cfg.inoltro_completo is True and cfg.inoltro_trasmette is False and cfg.inoltro_reti == ()
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 0, tmp_path, inoltro__completo="si",
                         meshtastic__collegamento="inoltro:http://127.0.0.1:9447")
    assert m.carica_config(str(conf)).inoltro_completo is False


def test_il_collegamento_a_un_altro_server_chiede_di_entrare_come_gateway_normale(pki, tmp_path, monkeypatch):
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path, accesso_esterno__nome="casa",
                         accesso_esterno__rete="https://principale.invalid",
                         accesso_esterno__chiave=chiave_ssh(tmp_path))
    cfg = m.carica_config(str(conf))
    a = m.AccessoEsterno(cfg, 9450, rete="https://altro.invalid/", porta_pacchetti=9449, secondario=True)
    principale = m.AccessoEsterno(cfg, 9443)
    ascolto = m.AccessoEsterno(cfg, 9447, rete="https://altro.invalid", inoltro=True)
    assert a.rete == "https://altro.invalid" and a.secondario and not a.inoltro
    assert a.etichetta == "Server https://altro.invalid" and principale.etichetta == "Accesso da internet"
    # la chiave di quel server resta in un file suo, lo stesso di quando era solo in ascolto
    assert a.known_hosts == ascolto.known_hosts != principale.known_hosts
    assert a.url_registrazione.startswith("https://altro.invalid/accesso/")
    # la richiesta: un gateway normale i cui pacchetti converte il server, non uno "in ascolto"
    mandati = []

    class Risposta:
        status = 202

        def read(self, n=-1):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *x):
            return False

    class Apri:
        def open(self, richiesta, timeout=0):
            mandati.append((richiesta.full_url, json.loads(richiesta.data.decode())))
            return Risposta()
    monkeypatch.setattr(m.urllib.request, "build_opener", lambda *a, **k: Apri())
    assert a._richiesta()[0] == 202
    indirizzo, dati = mandati[0]
    assert indirizzo == "https://altro.invalid/accesso/richiesta"
    assert dati["conversione"] == "server" and "inoltro" not in dati and dati["nome"] == "casa"
    # il tunnel porta la pagina (la porta del gateway per quel server) e i pacchetti
    reg = m.AccessoEsterno.valida({"utente": "ponte-casa", "porta": 20001, "pacchetti": 20002, "ssh_host": "altro.invalid",
                                   "ssh_porta": 22, "chiavi_host": ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA"]})
    comando = " ".join(a.comando(reg))
    assert "-R 127.0.0.1:20001:127.0.0.1:9450" in comando and "-R 127.0.0.1:20002:127.0.0.1:9449" in comando


def test_lo_stato_per_un_altro_server(pki, tmp_path):
    """Lo stesso gateway, ma quello che riguarda il legame con il server e' il suo: convertitore, tunnel, niente
    inoltro, e le cose del server principale come le vede lui (cosi' la pagina non le rimanda cambiate)."""
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path, accesso_esterno__attivo="si",
                         accesso_esterno__nome="casa", accesso_esterno__rete="https://principale.invalid",
                         accesso_esterno__chiave=chiave_ssh(tmp_path), inoltro__reti="https://altro.invalid",
                         inoltro__completo="si", gestione__attiva="si", gestione__porta_pagina=9443,
                         gestione__certificato=pki / "takserver-chain.pem", gestione__chiave=pki / "takserver.key")
    cfg = m.carica_config(str(conf))
    porta = m.Inoltro(1)
    altro = m.AltroServer("https://altro.invalid", porta)
    del_principale = {"formato": 1, "nome": "Gateway", "conteggi": {"radio_trasmessi": 4, "server_eventi": 99},
                      "coda_radio": 7, "tak": {"collegato": True, "server": "tak.principale.invalid:8089"},
                      "conversione": None, "accesso": {"rete": "https://principale.invalid", "collegato": True},
                      "inoltro": {"porta": 9449, "server": [{"rete": "https://altro.invalid"}], "completo": True},
                      "impostazioni": {"squadra": "Cyan", "inoltro_reti": "https://altro.invalid",
                                       "inoltro_trasmette": True, "inoltro_completo": True, "conversione": "gateway",
                                       "conversione_gateway": True}}
    s = m.stato_per_un_altro_server(del_principale, cfg, altro)
    assert s["secondario"] == {"principale": "https://principale.invalid"}
    assert s["tak"]["collegato"] is False and "non si e' ancora fatto sentire" in s["tak"]["errore"]
    assert s["conversione"] == {"dove": "server", "errore": None, "tunnel": False, "letto": False, "pacchetti": 0,
                                "convertitore": None}
    assert s["inoltro"] is None and s["accesso"] is None
    assert s["impostazioni"] == {"squadra": "Cyan", "inoltro_reti": "", "inoltro_trasmette": False,
                                 "inoltro_completo": False, "conversione": "server", "conversione_gateway": False}
    assert s["conteggi"] == {"radio_trasmessi": 4, "server_eventi": 0} and s["nome"] == "Gateway"
    # lo stato del server principale non si tocca
    assert del_principale["tak"]["server"] == "tak.principale.invalid:8089" and "secondario" not in del_principale
    assert del_principale["impostazioni"]["conversione"] == "gateway" and del_principale["conteggi"]["server_eventi"] == 99
    # il convertitore di quel server si fa sentire: vale solo per lui
    altro.riferito({"versione": "1.31.0", "tak": {"collegato": True, "server": "tak.altro.invalid:8089", "dal": 1000},
                    "contatori": {"server_eventi": 3, "radio_trasmessi": 1}, "coda_radio": 2})
    s = m.stato_per_un_altro_server(del_principale, cfg, altro)
    assert s["tak"] == {"collegato": True, "server": "tak.altro.invalid:8089", "dal": 1000, "errore": None}
    assert s["conversione"]["convertitore"]["versione"] == "1.31.0" and s["conteggi"]["server_eventi"] == 3
    assert s["coda_radio"] == 2
    # se tace troppo, per quel server non e' piu' collegato
    altro.tak.visto = time.time() - 600
    assert m.stato_per_un_altro_server(del_principale, cfg, altro)["tak"]["collegato"] is False


def test_al_convertitore_di_un_altro_server_va_il_tempo_radio_degli_altri(pki, tmp_path):
    def gateway(percento, completo="si"):
        conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path, accesso_esterno__nome="casa",
                             accesso_esterno__rete="https://principale.invalid",
                             accesso_esterno__chiave=tmp_path / "chiave", inoltro__reti="https://altro.invalid",
                             inoltro__completo=completo, radio__tempo_radio_percento=percento)
        cfg = m.carica_config(str(conf))
        return cfg, m.Ponte(cfg, tak=None, sdk=None)
    chiave_ssh(tmp_path)
    cfg, ponte = gateway(3)
    assert m.per_il_convertitore(cfg, ponte)["impostazioni"]["tempo_radio_percento"] == 3
    per_altro = m.per_il_convertitore(cfg, ponte, per_un_altro=True)["impostazioni"]
    assert per_altro["tempo_radio_percento"] == 3 and per_altro["invio"] is True
    cfg, ponte = gateway(8)
    assert m.per_il_convertitore(cfg, ponte, per_un_altro=True)["impostazioni"]["tempo_radio_percento"] == 2
    # con il 10% al gateway per gli altri non resta niente: il loro convertitore non manda alle radio
    cfg, ponte = gateway(10)
    per_altro = m.per_il_convertitore(cfg, ponte, per_un_altro=True)["impostazioni"]
    assert per_altro["invio"] is False
    assert m.per_il_convertitore(cfg, ponte)["impostazioni"]["invio"] is True


@pytest.fixture
def due_server(tmp_path, pki):
    """Il TAK Server di sempre del gateway (a) e quello dell'altro server (b)."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, b = Impianto(tmp_path / "a", pki), Impianto(tmp_path / "b", pki)
    a.tak()
    b.tak()
    yield a, b
    b.chiudi()
    a.chiudi()


def test_un_altro_server_con_tutte_le_funzioni(due_server, pki, tmp_path, sdk):   # noqa: F811
    """Il programma vero del gateway e il convertitore vero dell'altro server, com'e' sul server quando il gateway
    e' approvato come gateway normale: niente pagina sua, lo stato lo riferisce al gateway."""
    a, b = due_server
    nodo = a.nodo(0xABCD0001)
    base, porta_gw = porte_per_la_prova(), None
    porta_pacchetti, porta_pagina_altro = base + 2, base + 3
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    porta_gw = s.getsockname()[1]
    s.close()
    (tmp_path / "gw").mkdir()
    conf_gw = scrivi_config(tmp_path / "gw" / "c.ini", pki, a.porta_tak, nodo, tmp_path / "gw",
                            accesso_esterno__nome="casa", accesso_esterno__rete="https://127.0.0.1:9",
                            accesso_esterno__chiave=chiave_ssh(tmp_path / "gw"),
                            inoltro__reti="https://altro.invalid", inoltro__porta=base, inoltro__completo="si",
                            gestione__attiva="si", gestione__porta_pagina=porta_gw, gestione__porta_app=4403,
                            gestione__certificato=pki / "takserver-chain.pem", gestione__chiave=pki / "takserver.key")
    gateway = avvia(conf_gw, 0.1)
    convertitore = avvia(conf_convertitore(tmp_path / "srv", pki, b.porta_tak, porta_pacchetti), 0.1)
    registri = None
    try:
        # il server principale: il gateway converte da solo, come sempre, e dice chi altro ha tutte le funzioni
        assert aspetta(lambda: ((stato(porta_gw) or {}).get("tak") or {}).get("collegato"), 60), stato(porta_gw)
        # l'altro server: il suo convertitore riferisce, e la pagina sulla sua porta lo dice a lui soltanto
        assert aspetta(lambda: ((stato(porta_pagina_altro) or {}).get("tak") or {}).get("collegato"), 60), \
            stato(porta_pagina_altro)
        p, s = stato(porta_gw), stato(porta_pagina_altro)
        assert p["tak"]["server"] == f"127.0.0.1:{a.porta_tak}" and s["tak"]["server"] == f"127.0.0.1:{b.porta_tak}"
        assert p["conversione"] is None and "secondario" not in p
        assert p["inoltro"]["completo"] is True and p["inoltro"]["trasmette"] is True and p["inoltro"]["letto"] == 1
        assert [x["rete"] for x in p["inoltro"]["server"]] == ["https://altro.invalid"]
        assert p["impostazioni"]["inoltro_completo"] is True and p["impostazioni"]["conversione"] == "gateway"
        assert s["secondario"] == {"principale": ""}                 # (nella prova l'accesso del principale e' spento)
        assert s["conversione"]["dove"] == "server" and s["conversione"]["letto"] is True
        assert s["conversione"]["convertitore"]["versione"] == m.VERSIONE and s["inoltro"] is None
        assert s["impostazioni"]["conversione"] == "server" and s["impostazioni"]["inoltro_reti"] == ""
        assert s["versione"] == p["versione"] and s["ascolto"] is False and s["gestione"]["radio"] is True
        # la stessa pagina del gateway: radio da lontano, copertura, storico rispondono anche li'
        assert leggi_pagina(porta_pagina_altro, "/mesh2tak/copertura.json")[0] == 200
        assert leggi_pagina(porta_pagina_altro, "/mesh2tak/storico.json")[0] == 200
        codice, corpo = leggi_pagina(porta_pagina_altro, "/mesh2tak/radio/schema")
        assert codice == 200 and corpo.startswith(b"{"), corpo[:200]
        assert leggi_pagina(porta_pagina_altro, "/mesh2tak/radio/ops") == leggi_pagina(porta_gw, "/mesh2tak/radio/ops")
        # la porta dei pacchetti di quel server: come quella del server della rete (conversione e notizie)
        d = chiedi(porta_pacchetti, "/inoltro/descrizione.json")[1]
        assert d["principale"] is True and d["conversione"]["impostazioni"]["tempo_radio_percento"] == 3
        time.sleep(1)
        # dal TAK Server dell'altro server alle radio, con il tempo radio degli altri server
        uno = cot_fresco("geochat_simple")
        b.dal_server(uno)
        assert aspetta(lambda: len(a.trasmissioni()) == 1, 30), a.trasmissioni()
        [t] = a.trasmissioni()
        assert (t["porta"], t["canale"], t["hop_limit"]) == (78, 1, 3)
        assert sdk.decodifica(bytes.fromhex(t["carico"])).WhichOneof("payload_variant") == "chat"
        # lo stesso messaggio dal TAK Server di sempre: in aria non si ripete
        a.dal_server(uno)
        due = cot_fresco("drawing_circle")
        a.dal_server(due)
        assert aspetta(lambda: len(a.trasmissioni()) == 2, 30), a.trasmissioni()
        b.dal_server(due)
        time.sleep(4)
        assert len(a.trasmissioni()) == 2
        p = stato(porta_gw)
        assert p["conteggi"]["radio_trasmessi_per_altri"] == 1 and p["conteggi"]["radio_trasmessi"] == 2
        assert p["conteggi"]["radio_doppioni_scartati"] >= 1
        # le radio arrivano a tutti e due i TAK Server
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in a.eventi()), 30)
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in b.eventi()), 30)
        # quello che il convertitore dell'altro server ha mandato alle radio lo vede solo lui
        assert aspetta(lambda: (stato(porta_pagina_altro)["conversione"]["convertitore"]["contatori"]
                                .get("radio_trasmessi", 0)) >= 1, 30)
    finally:
        registri = [ferma(gateway), ferma(convertitore)]
    assert "Traceback" not in registri[0] and "Traceback" not in registri[1], registri
    assert "ha tutte le funzioni del server principale" in registri[0]
    assert registri[0].count("-> radio (da un altro server)") == 1
    assert "ha affidato la conversione a questo server" in registri[1]


def test_senza_il_permesso_resta_tutto_come_prima(due_server, pki, tmp_path):
    """Senza 'completo' le porte per gli altri server non si aprono: resta la sola copia dei pacchetti."""
    a, b = due_server
    nodo = a.nodo(0xABCD0001)
    base = porte_per_la_prova()
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    porta_gw = s.getsockname()[1]
    s.close()
    (tmp_path / "gw").mkdir()
    conf_gw = scrivi_config(tmp_path / "gw" / "c.ini", pki, a.porta_tak, nodo, tmp_path / "gw",
                            accesso_esterno__nome="casa", accesso_esterno__rete="https://127.0.0.1:9",
                            accesso_esterno__chiave=chiave_ssh(tmp_path / "gw"),
                            inoltro__reti="https://altro.invalid", inoltro__porta=base,
                            gestione__attiva="si", gestione__porta_pagina=porta_gw, gestione__porta_app=4403,
                            gestione__certificato=pki / "takserver-chain.pem", gestione__chiave=pki / "takserver.key")
    gateway = avvia(conf_gw, 0.1)
    try:
        assert aspetta(lambda: ((stato(porta_gw) or {}).get("tak") or {}).get("collegato"), 60), stato(porta_gw)
        p = stato(porta_gw)
        assert p["inoltro"]["porta"] == base and "completo" not in p["inoltro"] and p["inoltro"]["trasmette"] is False
        assert p["impostazioni"]["inoltro_completo"] is False
        for porta in (base + 2, base + 3):
            with pytest.raises(OSError):
                socket.create_connection(("127.0.0.1", porta), timeout=2).close()
        assert chiedi(base, "/inoltro/riferisci", {"tak": {"collegato": True}})[0] == 404
    finally:
        registro = ferma(gateway)
    assert "Traceback" not in registro and "tutte le funzioni" not in registro
