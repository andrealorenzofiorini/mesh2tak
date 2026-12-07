"""Conversione nel server (dalla 1.27.0): il gateway non parla con il TAK Server. Manda i pacchetti della radio al
server della rete, che li converte con lo stesso programma, e trasmette alle radio quello che il server gli passa.
Qui con processi veri: nodo Meshtastic finto, TAK Server finto, il gateway e il convertitore (senza tunnel SSH: il
convertitore legge direttamente la porta dei pacchetti del gateway, come farebbe dall'altro capo del tunnel)."""
import base64
import json
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

from conftest import AMBIENTE, porta_libera, scrivi_config
from test_bidirezionale import CAMPO, PONTE, Impianto, aspetta, cot_fresco, dalla_radio, ferma, sdk   # noqa: F401
import mesh2tak as m


def chiave_ssh(cartella):
    """Una chiave del gateway (solo il file: nelle prove nessun tunnel parte davvero)."""
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(cartella / "chiave")], check=True)
    return cartella / "chiave"


def conf_gateway(cartella, pki, porta_nodo, porta_pacchetti, porta_pagina, **extra):
    """Un gateway con la conversione nel server: nel file non c'e' ne' il TAK Server ne' il suo certificato."""
    cartella.mkdir(exist_ok=True)
    conf = scrivi_config(cartella / "c.ini", pki, 0, porta_nodo, cartella,
                         tak__conversione="server", tak__porta_pacchetti=porta_pacchetti,
                         accesso_esterno__attivo="si", accesso_esterno__nome="casa",
                         accesso_esterno__rete="https://127.0.0.1:9",
                         accesso_esterno__chiave=chiave_ssh(cartella),
                         gestione__attiva="si", gestione__porta_pagina=porta_pagina, gestione__porta_app=4403,
                         gestione__certificato=pki / "takserver-chain.pem", gestione__chiave=pki / "takserver.key",
                         **extra)
    testo = "\n".join(r for r in conf.read_text().splitlines()
                      if not r.startswith(("host =", "certificato = " + str(pki / "meshtastic"), "ca_server =",
                                           "chiave = " + str(pki / "meshtastic"))))
    conf.write_text(testo + "\n")
    return conf


def conf_convertitore(cartella, pki, porta_tak, porta_pacchetti):
    cartella.mkdir(exist_ok=True)
    return scrivi_config(cartella / "c.ini", pki, porta_tak, 0, cartella,
                         meshtastic__collegamento=f"inoltro:http://127.0.0.1:{porta_pacchetti}",
                         gestione__attiva="no")


def avvia(conf, attese):
    return subprocess.Popen([sys.executable, PONTE, "-c", str(conf)], env=dict(AMBIENTE, MESH2TAK_ATTESE=str(attese)),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def stato(porta_pagina):
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    try:
        with apri.open(f"https://127.0.0.1:{porta_pagina}/mesh2tak/stato.json", timeout=10) as r:
            return json.loads(r.read().decode())
    except OSError:
        return None


def chiedi(porta, percorso, dati=None, intestazioni=None):
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    r = urllib.request.Request(f"http://127.0.0.1:{porta}{percorso}",
                               data=None if dati is None else json.dumps(dati).encode(),
                               headers=dict({"Content-Type": "application/json", "X-Mesh2tak": "1"},
                                            **(intestazioni or {})), method="GET" if dati is None else "POST")
    try:
        with apri.open(r, timeout=20) as risposta:
            return risposta.status, json.loads(risposta.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


@pytest.fixture
def impianto(tmp_path, pki):
    imp = Impianto(tmp_path, pki)
    yield imp
    imp.chiudi()


def test_il_server_converte_nei_due_sensi(impianto, sdk, pki, tmp_path):   # noqa: F811
    """Lo stesso giro di test_server_radio_e_ritorno, ma al TAK Server parla il convertitore: stessi risultati."""
    impianto.tak()
    nodo = impianto.nodo(0xABCD0001)
    porta_pacchetti, porta_pagina = porta_libera(), porta_libera()
    gateway = avvia(conf_gateway(tmp_path / "gw", pki, nodo, porta_pacchetti, porta_pagina), 0.1)
    convertitore = avvia(conf_convertitore(tmp_path / "srv", pki, impianto.porta_tak, porta_pacchetti), 0.1)
    registri = None
    try:
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in impianto.eventi()), 60), "il convertitore non converte"
        # la pagina della rete legge lo stato dal gateway, come sempre: il TAK Server lo riferisce il convertitore
        assert aspetta(lambda: ((stato(porta_pagina) or {}).get("tak") or {}).get("collegato"), 40), stato(porta_pagina)
        s = stato(porta_pagina)
        assert s["conversione"]["dove"] == "server" and s["conversione"]["errore"] is None
        assert s["conversione"]["letto"] is True and s["conversione"]["convertitore"]["versione"] == m.VERSIONE
        assert s["tak"]["server"] == f"127.0.0.1:{impianto.porta_tak}" and s["tak"]["errore"] is None
        assert s["impostazioni"]["conversione"] == "server" and s["impostazioni"]["conversione_gateway"] is False
        assert s["certificato"] is None and s["ascolto"] is False and s["gestione"]["radio"] is True
        time.sleep(1)
        impianto.dal_server(cot_fresco("geochat_simple"))
        impianto.dal_server(cot_fresco("drawing_circle"))
        impianto.dal_server(cot_fresco("emergency_911"))
        impianto.dal_server(cot_fresco("pli_full"))
        from test_unita import poligono
        impianto.dal_server(poligono(150))
        assert aspetta(lambda: len(impianto.trasmissioni()) >= 3, 30), impianto.trasmissioni()
        time.sleep(1.5)
        uscite = impianto.trasmissioni()
        # porta, canale e salti li ha decisi il gateway: il convertitore ha passato solo il pacchetto
        assert {(r["porta"], r["canale"], r["hop_limit"]) for r in uscite} == {(78, 1, 3)}
        tipi = sorted(sdk.decodifica(bytes.fromhex(r["carico"])).WhichOneof("payload_variant") for r in uscite)
        assert tipi == ["chat", "emergency", "shape"], tipi
        avvisi = [e for e in impianto.eventi() if e["type"] == "b-t-f" and e.get("marti")]
        assert len(avvisi) == 1 and "troppo grande" in avvisi[0]["note"]
        # dal campo: un segnaposto e una chat via radio arrivano al TAK Server, una volta sola
        _, filo = sdk.da_xml(cot_fresco("marker_spot"))
        impianto.in_radio(CAMPO, filo)
        _, filo = sdk.da_xml(cot_fresco("geochat_dm"))
        impianto.in_radio(CAMPO, filo)
        assert aspetta(lambda: {"b-m-p-s-m", "b-t-f"} <= {e["type"] for e in dalla_radio(impianto)}, 30)
        dal_campo = dalla_radio(impianto)
        assert {e["mesh2tak"]["radio"] for e in dal_campo} == {"!1111aaaa"}
        assert len(dal_campo) == 2, "ogni oggetto arriva una volta sola"
        s = stato(porta_pagina)
        assert s["conteggi"]["radio_trasmessi"] == 3
        assert aspetta(lambda: stato(porta_pagina)["conversione"]["convertitore"]["contatori"].get("radio_trasmessi") == 3,
                       30)
        s = stato(porta_pagina)
        assert s["conteggi"]["server_eventi"] >= 5 and s["coda_radio"] == 0
    finally:
        registri = [ferma(gateway), ferma(convertitore)]
    assert "Traceback" not in registri[0] and "Traceback" not in registri[1], registri
    assert "i pacchetti li converte il server della rete" in registri[0]
    assert registri[0].count("-> radio (dal convertitore del server)") == 3
    assert "TAK Server 127.0.0.1" not in registri[0]            # il gateway non l'ha mai cercato
    assert "ha affidato la conversione a questo server" in registri[1]
    assert "-> radio: ALLARME" in registri[1] and "-> TAK: segnaposto «R 1» da" in registri[1]


def test_impostazioni_e_icone_restano_del_gateway(impianto, pki, tmp_path):
    """Squadra, tempi e invio alle radio si cambiano sul gateway (dalla pagina, come sempre): il convertitore li
    legge da li'. Con 'invio = no' quello che arriva dal TAK Server non va alle radio."""
    impianto.tak()
    nodo = impianto.nodo(0xABCD0001)
    porta_pacchetti, porta_pagina = porta_libera(), porta_libera()
    gateway = avvia(conf_gateway(tmp_path / "gw", pki, nodo, porta_pacchetti, porta_pagina, mappa__squadra="Red",
                                 radio__invio="no"), 0.1)
    convertitore = avvia(conf_convertitore(tmp_path / "srv", pki, impianto.porta_tak, porta_pacchetti), 0.1)
    try:
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in impianto.eventi()), 60)
        d = chiedi(porta_pacchetti, "/inoltro/descrizione.json")[1]
        assert d["principale"] is True and d["conversione"]["impostazioni"]["squadra"] == "Red"
        assert d["conversione"]["impostazioni"]["invio"] is False and "psk" not in json.dumps(d).lower()
        impianto.dal_server(cot_fresco("geochat_simple"))
        time.sleep(4)
        assert impianto.trasmissioni() == []
        # e se il server insiste (un convertitore guasto, o qualcun altro sul server): il gateway dice no
        codice, r = chiedi(porta_pacchetti, "/inoltro/trasmetti", {"filo": base64.b64encode(b"x" * 20).decode()})
        assert codice == 403 and "spento" in r["errore"]
        assert impianto.trasmissioni() == []
    finally:
        registri = [ferma(gateway), ferma(convertitore)]
    assert "Traceback" not in registri[0] + registri[1], registri
    assert "niente (invio spento sul gateway)" in registri[1]


def test_la_porta_dei_pacchetti_accetta_solo_quello_che_serve(impianto, pki, tmp_path):
    impianto.tak()
    nodo = impianto.nodo(0xABCD0001)
    porta_pacchetti, porta_pagina = porta_libera(), porta_libera()
    gateway = avvia(conf_gateway(tmp_path / "gw", pki, nodo, porta_pacchetti, porta_pagina,
                                 radio__tempo_radio_percento=0.5), 0.1)
    try:
        assert aspetta(lambda: ((stato(porta_pagina) or {}).get("nodo") or {}).get("collegato"), 40)
        s = stato(porta_pagina)
        # nessun convertitore si e' fatto sentire: la pagina lo dice, e il gateway resta gestibile
        assert s["tak"]["collegato"] is False and "non si e' ancora fatto sentire" in s["tak"]["errore"]
        assert s["conversione"]["letto"] is False and s["conversione"]["convertitore"] is None
        filo = base64.b64encode(b"\x01" * 40).decode()
        assert chiedi(porta_pacchetti, "/inoltro/trasmetti", {"filo": filo}, {"X-Mesh2tak": "0"})[0] == 400
        assert chiedi(porta_pacchetti, "/inoltro/trasmetti", {"filo": "non base64 !"})[0] == 400
        assert chiedi(porta_pacchetti, "/inoltro/trasmetti", {"filo": ""})[0] == 400
        assert chiedi(porta_pacchetti, "/inoltro/trasmetti",
                      {"filo": base64.b64encode(b"\x01" * (m.MAX_FILO + 1)).decode()})[0] == 400
        assert chiedi(porta_pacchetti, "/inoltro/altro", {})[0] == 404
        assert chiedi(porta_pacchetti, "/mesh2tak/stato.json")[0] == 404
        # un pacchetto buono parte: porta 78, canale della squadra, salti del nodo, a tutti
        codice, r = chiedi(porta_pacchetti, "/inoltro/trasmetti", {"filo": filo, "canale": 0, "porta": 1, "a": 5})
        assert codice == 200 and r["esito"] == "trasmesso", r
        assert aspetta(lambda: len(impianto.trasmissioni()) == 1, 15)
        [t] = impianto.trasmissioni()
        assert (t["porta"], t["canale"], t["hop_limit"]) == (78, 1, 3) and t["carico"] == (b"\x01" * 40).hex()
        # il tetto di tempo radio e' del gateway: a forza di chiedere, il server si sente dire di aspettare
        esiti = [chiedi(porta_pacchetti, "/inoltro/trasmetti", {"filo": filo})[0] for _ in range(60)]
        assert 429 in esiti and esiti[esiti.index(429):] == [429] * (60 - esiti.index(429)), esiti
        # le notizie del convertitore: quello che non torna si scarta, il resto arriva alla pagina
        assert chiedi(porta_pacchetti, "/inoltro/riferisci", {
            "versione": "9.9.9", "tak": {"collegato": True, "server": "tak.esempio.it:8089", "dal": 1700000000},
            "contatori": {"buono": 3, "strano": "x", "negativo": -1}, "coda_radio": 2})[0] == 200
        s = stato(porta_pagina)
        assert s["tak"] == {"collegato": True, "server": "tak.esempio.it:8089", "dal": 1700000000, "errore": None}
        assert s["conversione"]["convertitore"]["contatori"] == {"buono": 3}
        assert s["conversione"]["convertitore"]["coda_radio"] == 2
        assert chiedi(porta_pacchetti, "/inoltro/riferisci", {"tak": {"collegato": False, "errore": "certificato rifiutato"}})[0] == 200
        s = stato(porta_pagina)
        assert s["tak"]["collegato"] is False and s["tak"]["errore"] == "certificato rifiutato"
    finally:
        registro = ferma(gateway)
    assert "Traceback" not in registro, registro


def test_configurazione(pki, tmp_path):
    """Spento finche' non lo si sceglie; con 'server' il certificato del TAK Server non serve; senza il collegamento
    al server della rete il gateway parte lo stesso e dice che cosa manca."""
    conf = scrivi_config(tmp_path / "c.ini", pki, 8089, 4403, tmp_path)
    cfg = m.carica_config(str(conf))
    assert cfg.conversione == "gateway" and cfg.conversione_errore == ""
    conf = conf_gateway(tmp_path / "gw", pki, 4403, 9448, 9443)
    assert "host" not in conf.read_text().split("[meshtastic]")[0]
    cfg = m.carica_config(str(conf))
    assert cfg.conversione == "server" and cfg.conversione_errore == "" and cfg.tak_host == ""
    # senza nome nella rete: niente tunnel, quindi niente conversione; lo dice
    conf.write_text(conf.read_text().replace("nome = casa", "nome ="))
    cfg = m.carica_config(str(conf))
    assert cfg.conversione == "server" and "collegamento al server della rete non e' attivo" in cfg.conversione_errore
    t = m.TakNelServer(cfg.conversione_errore)
    t.riferito({"tak": {"collegato": True}})
    t.controlla()
    assert not t.collegato.is_set() and t.ultimo_errore == cfg.conversione_errore
    # valore sbagliato: errore di configurazione, come gli altri
    conf.write_text(conf.read_text().replace("conversione = server", "conversione = altrove"))
    with pytest.raises(m.ErroreConfig):
        m.carica_config(str(conf))
    # un convertitore non puo' affidare la conversione a un altro
    conf = scrivi_config(tmp_path / "s.ini", pki, 8089, 0, tmp_path, tak__conversione="server",
                         meshtastic__collegamento="inoltro:http://127.0.0.1:9448")
    assert m.carica_config(str(conf)).conversione == "gateway"


def test_il_convertitore_che_tace_non_e_collegato():
    t = m.TakNelServer()
    assert not t.collegato.is_set() and "non si e' ancora fatto sentire" in t.ultimo_errore
    t.riferito({"versione": "1.27.0", "tak": {"collegato": True, "server": "tak:8089", "dal": 100}})
    t.controlla()
    assert t.collegato.is_set() and t.collegato_dal == 100 and t.ultimo_errore is None and t.server == "tak:8089"
    t.visto = time.time() - t.FRESCO_S - 1
    t.controlla()
    assert not t.collegato.is_set() and "non si fa sentire" in t.ultimo_errore
    t.riferito({"tak": {"collegato": True}})
    assert t.collegato.is_set() and t.collegato_dal is not None


def test_il_tunnel_porta_anche_i_pacchetti(pki, tmp_path):
    cfg = m.carica_config(str(conf_gateway(tmp_path / "gw", pki, 4403, 9448, 9443)))
    reg = {"utente": "ponte-casa", "porta": 9500, "ssh_host": "rete.esempio.it", "ssh_porta": 22,
           "chiavi_host": ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"],
           "indirizzo": "https://meshtastic-casa.esempio.it"}
    a = m.AccessoEsterno(cfg, 9443, porta_pacchetti=9448)
    senza = a.comando(a.valida(reg))
    assert senza.count("-R") == 1                 # il server non ha (ancora) preparato la conversione
    con = a.comando(a.valida(dict(reg, pacchetti=9501)))
    assert con.count("-R") == 2 and "127.0.0.1:9501:127.0.0.1:9448" in con and "127.0.0.1:9500:127.0.0.1:9443" in con
    assert con[-1] == "ponte-casa@rete.esempio.it"
    # una porta che non torna si ignora; e un gateway che converte da solo non apre mai la seconda
    for strana in (9500, 80, "9501", True, 70000):
        assert a.valida(dict(reg, pacchetti=strana))["pacchetti"] is None
    assert a.valida(dict(reg, pacchetti=9501, inoltro=True))["pacchetti"] is None
    normale = m.AccessoEsterno(cfg, 9443)
    assert normale.comando(normale.valida(dict(reg, pacchetti=9501))).count("-R") == 1
    assert normale.stato()["pacchetti"] is None and a.stato()["pacchetti"] is None


NODO = {"num": 0x11111111, "preset": "MEDIUM_FAST", "salti": 3, "potenza_dbm": 27, "regione": "EU_868",
        "canali": [[0, "Squadra", True]], "canali_ok": [0], "nodi": {}}


def test_la_porta_degli_altri_server_resta_di_solo_ascolto():
    """La porta dell'inoltro verso altri server (1.23.0) non cambia: li' non si trasmette e non si riferisce niente."""
    i = m.Inoltro(porta_libera())
    i.avvia()
    try:
        i.descrivi(dict(NODO))
        d = chiedi(i.porta, "/inoltro/descrizione.json")[1]
        assert "principale" not in d and "conversione" not in d and d["nodo"]["num"] == 0x11111111
        assert chiedi(i.porta, "/inoltro/trasmetti", {"filo": base64.b64encode(b"x" * 20).decode()})[0] == 404
        assert chiedi(i.porta, "/inoltro/riferisci", {"tak": {"collegato": True}})[0] == 404
        # e chi legge da li' (un convertitore in ascolto) verso la radio non manda niente
        remota = m._classe_remota()(f"http://127.0.0.1:{i.porta}")
        try:
            assert remota.principale is False and remota.extra is None
            assert remota.sendData(b"x" * 20, destinationId=0xffffffff, portNum=m.PORTA_ATAK_V2) is None
        finally:
            remota.close()
    finally:
        i.ferma()


def test_pausa_e_icone_arrivano_al_convertitore():
    """Quando sul gateway qualcuno imposta la radio, il convertitore lo sa (e lo scrive sulla mappa); quando dalla
    pagina cambiano le icone, le rilegge senza ricollegarsi."""
    aggiunte = {"impostazioni": {"squadra": "Red"}, "icone": None, "pausa": "IN PAUSA: radio in gestione dalle 10:15"}
    chiesti = []
    i = m.Inoltro(porta_libera())
    i.principale = True              # (dalla 1.30.0 detto a parte: 'trasmetti' c'e' anche per gli altri server)
    i.trasmetti = lambda filo: (chiesti.append(filo), (200, {"esito": "trasmesso"}))[1]
    i.aggiunte = lambda: dict(aggiunte)
    i.avvia()
    remota = None
    try:
        with pytest.raises(m.GatewayInPausa) as e:
            m._classe_remota()(f"http://127.0.0.1:{i.porta}").close()
        assert e.value.nota == "IN PAUSA: radio in gestione dalle 10:15"
        aggiunte["pausa"] = None
        with pytest.raises(ConnectionError) as e:
            m._classe_remota()(f"http://127.0.0.1:{i.porta}").close()
        assert not isinstance(e.value, m.GatewayInPausa)
        i.descrivi(dict(NODO))
        remota = m._classe_remota()(f"http://127.0.0.1:{i.porta}")
        assert remota.principale is True and remota.extra["impostazioni"] == {"squadra": "Red"}
        arrivate = []
        remota.su_extra = arrivate.append
        aggiunte["icone"] = {"formato": 1, "versione": "abc", "icone": {}}
        i.rinfresca()
        assert aspetta(lambda: arrivate, 20), "le icone nuove non sono state rilette"
        assert arrivate[-1]["icone"]["versione"] == "abc" and not remota._chiuso.is_set()
        # il pacchetto da trasmettere arriva al gateway cosi' com'e'; solo pacchetti TAK
        remota.sendData(b"\x05" * 30, destinationId=0xffffffff, portNum=m.PORTA_ATAK_V2, wantAck=False,
                        channelIndex=3, hopLimit=7)
        assert chiesti == [b"\x05" * 30]
        with pytest.raises(ValueError):
            remota.sendData(b"ciao", destinationId=0xffffffff, portNum=1)
        # il gateway dice no (invio spento, troppo tempo radio): chi converte lo sa e riprova piu' tardi
        i.trasmetti = lambda filo: (429, {"errore": "troppo tempo radio chiesto dal server: il gateway aspetta"})
        with pytest.raises(ConnectionError, match="troppo tempo radio"):
            remota.sendData(b"\x05" * 30, destinationId=0xffffffff, portNum=m.PORTA_ATAK_V2)
    finally:
        if remota is not None:
            remota.close()
        i.ferma()


def test_le_impostazioni_del_gateway_si_controllano_da_capo(tmp_path):
    cfg = m.Config(tak_host="x")
    ponte = m.Ponte(cfg, tak=None, sdk=None)
    ponte.icone = m.IconeMappa(str(tmp_path / "icone.json"))
    m.applica_dal_gateway(cfg, ponte, {"impostazioni": {
        "squadra": "Red", "validita_min": 30, "aggiornamento_min": 5, "errore_massimo_m": 50, "includi_ponte": False,
        "invio": True, "tempo_radio_percento": 1.5, "icona_ponte": "", "geoide_m": 40, "fuso_orario": "Europe/London"},
        "icone": {"formato": 1, "versione": "0123456789abcdef", "icone": {"!7c3a91e2": {
            "tipo": "a-f-G-U-C", "percorso": "6d781afb-89a6-4c07-b2b9-a89748b6a38f/Leisure/dog.png"}}}})
    assert (cfg.squadra, cfg.validita_min, cfg.aggiornamento_min, cfg.errore_massimo_m) == ("Red", 30, 5, 50)
    assert (cfg.includi_ponte, cfg.invio_radio, cfg.tempo_radio_percento, cfg.icona_ponte) == (False, True, 1.5, "")
    assert cfg.geoide_m == 40 and cfg.fuso_orario == "Europe/London" and str(ponte.tz) == "Europe/London"
    assert ponte.icone.versione == "0123456789abcdef" and ponte.icone.di("!7c3a91e2")[0] == "a-f-G-U-C"
    # quello che non torna resta com'era: niente valori strani presi per buoni da un gateway (o da chi si spaccia)
    m.applica_dal_gateway(cfg, ponte, {"impostazioni": {
        "squadra": "Rosa", "validita_min": 1, "aggiornamento_min": "5", "errore_massimo_m": -3, "includi_ponte": "si",
        "invio": 1, "tempo_radio_percento": 80, "icona_ponte": "../../etc/passwd<", "geoide_m": True,
        "fuso_orario": "Marte/Olympus"}, "icone": {"formato": 9}})
    assert (cfg.squadra, cfg.validita_min, cfg.aggiornamento_min, cfg.errore_massimo_m) == ("Red", 30, 5, 50)
    assert (cfg.includi_ponte, cfg.invio_radio, cfg.tempo_radio_percento, cfg.icona_ponte) == (False, True, 1.5, "")
    assert cfg.geoide_m == 40 and cfg.fuso_orario == "Europe/London" and ponte.icone.versione == "0123456789abcdef"
    for strano in (None, [], "x", {"impostazioni": []}):
        m.applica_dal_gateway(cfg, ponte, strano)
    # e il gateway le sue le manda cosi': le stesse voci, senza chiavi
    cfg2 = m.Config(tak_host="", squadra="Blue")
    p2 = m.Ponte(cfg2, tak=m.TakNelServer(), sdk=None)
    d = m.per_il_convertitore(cfg2, p2)
    assert d["impostazioni"]["squadra"] == "Blue" and d["icone"] is None and d["pausa"] is None
    assert p2.verso == "-> convertitore del server" and ponte.verso == "-> TAK"
    p2.nota_ponte = "IN PAUSA"
    assert m.per_il_convertitore(cfg2, p2)["pausa"] == "IN PAUSA"       # (scollegato dalla radio: e' in pausa)
