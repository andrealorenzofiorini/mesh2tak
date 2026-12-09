"""Un gateway nei due sensi per due server (dalla 1.30.0): il suo TAK Server di sempre, e un altro server a cui manda
la copia dei pacchetti ('[inoltro]') e a cui, con 'trasmette = si', permette anche di far trasmettere alle radio.
Serve durante un passaggio da un server all'altro. Che cosa va in aria lo decide il Raspberry: solo pacchetti TAK,
il canale della squadra, un tetto di tempo radio per gli altri server; e lo stesso oggetto arrivato da tutti e due i
server va in aria una volta sola."""
import base64
import time

import pytest

from conftest import porta_libera, scrivi_config
from test_bidirezionale import Impianto, aspetta, cot_fresco, ferma, sdk   # noqa: F401
from test_conversione_server import avvia, chiave_ssh, chiedi, stato
import mesh2tak as m

NODO = {"num": 0x11111111, "preset": "MEDIUM_FAST", "salti": 3, "potenza_dbm": 27, "regione": "EU_868",
        "canali": [[1, "Squadra", True]], "canali_ok": [1], "nodi": {}}


def test_la_porta_degli_altri_server_trasmette_solo_se_il_gateway_lo_permette():
    """Con 'trasmette' la porta degli altri server accetta 'trasmetti' (non 'riferisci', non la conversione) e dice
    con che limiti; chi legge da li' (un convertitore in ascolto) allora manda i pacchetti TAK al gateway."""
    chiesti = []
    i = m.Inoltro(porta_libera())
    i.trasmetti = lambda filo: (chiesti.append(filo), (200, {"esito": "trasmesso"}))[1]
    i.radio = lambda: {"invio": True, "tempo_radio_percento": 3}
    i.avvia()
    remota = None
    try:
        i.descrivi(dict(NODO))
        d = chiedi(i.porta, "/inoltro/descrizione.json")[1]
        assert d["trasmette"] is True and d["radio"] == {"invio": True, "tempo_radio_percento": 3}
        assert "principale" not in d and "conversione" not in d
        assert i.stato()["trasmette"] is True
        assert chiedi(i.porta, "/inoltro/riferisci", {"tak": {"collegato": True}})[0] == 404
        remota = m._classe_remota()(f"http://127.0.0.1:{i.porta}")
        assert remota.principale is False and remota.trasmette is True and remota.extra is None
        assert remota.radio_gateway == {"invio": True, "tempo_radio_percento": 3}
        remota.sendData(b"\x05" * 30, destinationId=0xffffffff, portNum=m.PORTA_ATAK_V2)
        assert chiesti == [b"\x05" * 30]
        with pytest.raises(ValueError):
            remota.sendData(b"ciao", destinationId=0xffffffff, portNum=1)
        remota.riferisci({"tak": {"collegato": True}})            # non e' il server della rete: non lo manda
    finally:
        if remota is not None:
            remota.close()
        i.ferma()
    # senza permesso resta come prima: niente 'trasmette', e trasmetti risponde 404
    j = m.Inoltro(porta_libera())
    j.avvia()
    try:
        j.descrivi(dict(NODO))
        d = chiedi(j.porta, "/inoltro/descrizione.json")[1]
        assert "trasmette" not in d and j.stato()["trasmette"] is False
        assert chiedi(j.porta, "/inoltro/trasmetti", {"filo": base64.b64encode(b"x" * 20).decode()})[0] == 404
    finally:
        j.ferma()


def test_configurazione(pki, tmp_path):
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path)
    assert m.carica_config(str(conf)).inoltro_trasmette is False            # spento di serie
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 2, tmp_path, inoltro__trasmette="si")
    assert m.carica_config(str(conf)).inoltro_trasmette is True
    # un convertitore (la radio e' di un gateway che inoltra) non permette niente a nessuno
    conf = scrivi_config(tmp_path / "c.ini", pki, 1, 0, tmp_path, inoltro__trasmette="si",
                         meshtastic__collegamento="inoltro:http://127.0.0.1:9447")
    assert m.carica_config(str(conf)).inoltro_trasmette is False


@pytest.fixture
def due_server(tmp_path, pki):
    """Il TAK Server di sempre del gateway (a) e quello dell'altro server (b), con il loro convertitore."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, b = Impianto(tmp_path / "a", pki), Impianto(tmp_path / "b", pki)
    a.tak()
    b.tak()
    yield a, b
    b.chiudi()
    a.chiudi()


def gateway_e_convertitore(a, b, pki, tmp_path, trasmette):
    nodo = a.nodo(0xABCD0001)
    porta_inoltro, porta_gw, porta_srv = porta_libera(), porta_libera(), porta_libera()
    (tmp_path / "gw").mkdir()
    (tmp_path / "srv").mkdir()
    conf_gw = scrivi_config(tmp_path / "gw" / "c.ini", pki, a.porta_tak, nodo, tmp_path / "gw",
                            accesso_esterno__nome="casa", accesso_esterno__rete="https://127.0.0.1:9",
                            accesso_esterno__chiave=chiave_ssh(tmp_path / "gw"),
                            inoltro__reti="https://altro.invalid", inoltro__porta=porta_inoltro,
                            inoltro__trasmette=trasmette,
                            gestione__attiva="si", gestione__porta_pagina=porta_gw, gestione__porta_app=4403,
                            gestione__certificato=pki / "takserver-chain.pem", gestione__chiave=pki / "takserver.key")
    conf_srv = scrivi_config(tmp_path / "srv" / "c.ini", pki, b.porta_tak, 0, tmp_path / "srv",
                             meshtastic__collegamento=f"inoltro:http://127.0.0.1:{porta_inoltro}",
                             gestione__attiva="si", gestione__porta_pagina=porta_srv,
                             gestione__indirizzo="127.0.0.1", gestione__porta_app=4403,
                             gestione__certificato=pki / "takserver-chain.pem", gestione__chiave=pki / "takserver.key")
    return avvia(conf_gw, 0.1), avvia(conf_srv, 0.1), porta_gw, porta_srv


def test_nei_due_sensi_per_due_server(due_server, pki, tmp_path, sdk):   # noqa: F811
    a, b = due_server
    gateway, convertitore, porta_gw, porta_srv = gateway_e_convertitore(a, b, pki, tmp_path, "si")
    registri = None
    try:
        assert aspetta(lambda: (stato(porta_srv) or {}).get("ascolto_trasmette") is True, 60), stato(porta_srv)
        assert aspetta(lambda: ((stato(porta_gw) or {}).get("tak") or {}).get("collegato"), 40)
        s = stato(porta_gw)
        assert s["inoltro"]["trasmette"] is True and s["impostazioni"]["inoltro_trasmette"] is True
        time.sleep(1)
        # dal TAK Server dell'altro server: arriva alle radio, dal gateway
        uno = cot_fresco("geochat_simple")
        b.dal_server(uno)
        assert aspetta(lambda: len(a.trasmissioni()) == 1, 30), a.trasmissioni()
        [t] = a.trasmissioni()
        assert (t["porta"], t["canale"], t["hop_limit"]) == (78, 1, 3)
        assert sdk.decodifica(bytes.fromhex(t["carico"])).WhichOneof("payload_variant") == "chat"
        # lo stesso messaggio arriva anche dal TAK Server di sempre: in aria non si ripete
        a.dal_server(uno)
        # un oggetto dal TAK Server di sempre, poi lo stesso dall'altro: una volta sola anche cosi'
        due = cot_fresco("drawing_circle")
        a.dal_server(due)
        assert aspetta(lambda: len(a.trasmissioni()) == 2, 30), a.trasmissioni()
        b.dal_server(due)
        time.sleep(4)
        uscite = a.trasmissioni()
        assert len(uscite) == 2, [sdk.decodifica(bytes.fromhex(r["carico"])).WhichOneof("payload_variant")
                                  for r in uscite]
        assert sorted(sdk.decodifica(bytes.fromhex(r["carico"])).WhichOneof("payload_variant")
                      for r in uscite) == ["chat", "shape"]
        assert aspetta(lambda: (stato(porta_gw) or {}).get("conteggi", {}).get("radio_doppioni_scartati", 0) >= 1, 20)
        s = stato(porta_gw)
        assert s["conteggi"]["radio_trasmessi_per_altri"] == 1 and s["conteggi"]["radio_trasmessi"] == 2
        # le radio arrivano a tutti e due i TAK Server, come prima
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in a.eventi()), 30)
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in b.eventi()), 30)
    finally:
        registri = [ferma(gateway), ferma(convertitore)]
    assert "Traceback" not in registri[0] and "Traceback" not in registri[1], registri
    assert "possono anche far trasmettere alle radio" in registri[0]
    assert registri[0].count("-> radio (da un altro server)") == 1
    assert "lascia trasmettere anche a questo server" in registri[1]


def test_senza_permesso_l_altro_server_resta_in_ascolto(due_server, pki, tmp_path):
    a, b = due_server
    gateway, convertitore, porta_gw, porta_srv = gateway_e_convertitore(a, b, pki, tmp_path, "no")
    try:
        assert aspetta(lambda: ((stato(porta_srv) or {}).get("nodo") or {}).get("collegato"), 60), stato(porta_srv)
        s = stato(porta_srv)
        assert s["ascolto_trasmette"] is False and s["impostazioni"]["invio"] is False
        assert stato(porta_gw)["inoltro"]["trasmette"] is False
        time.sleep(1)
        b.dal_server(cot_fresco("geochat_simple"))
        time.sleep(5)
        assert a.trasmissioni() == []
    finally:
        registri = [ferma(gateway), ferma(convertitore)]
    assert "Traceback" not in registri[0] and "Traceback" not in registri[1], registri
    assert "-> radio" not in registri[0]


# ---- dalla 1.30.1: tetto di legge sul tempo radio, e il doppione controllato insieme alla trasmissione ----

def ponte_con_radio(sdk, **opzioni):   # noqa: F811
    from test_ponte_logica import IfaceFinta, TakFinto
    cfg = m.Config(tak_host="takserver.prova", inoltro_reti=("https://altro.invalid",), inoltro_trasmette=True,
                   **opzioni)
    p = m.Ponte(cfg, TakFinto(), sdk)
    p.ATTESA_VERSO_RADIO = (0.0, 0.0)
    p.SPAZIO_TRA_INVII_S = 0.0
    p.collega(IfaceFinta())
    return p


def test_il_tempo_radio_di_tutti_non_supera_il_dieci_per_cento():
    def quote(t, trasmette=True, reti=("https://altro.invalid",)):
        p = m.Ponte(m.Config(tak_host="x", tempo_radio_percento=t, inoltro_trasmette=trasmette, inoltro_reti=reti),
                    tak=None, sdk=None)
        return p.quota_degli_altri(), p.quota_del_server()
    assert quote(3) == (3, 6)                       # di serie: 3% il gateway, 3% gli altri (o 6% il server che converte)
    assert quote(5) == (5, 5)
    assert quote(8) == (2, 8)                       # il lavoro di sempre non cede niente: agli altri quello che resta
    assert quote(10) == (0, 10)
    assert quote(3, trasmette=False) == (0, 6) and quote(3, reti=()) == (0, 6)
    assert quote(8, trasmette=False) == (0, 10)     # (era 16%: il doppio senza tetto)
    for t in (0.5, 1, 3, 4, 5, 6.5, 8, 9.95, 10):
        altri, server = quote(t)
        assert altri + t <= 10 + 1e-9 and altri + server <= 10 + 1e-9 and server >= t and 0 <= altri <= t


def descrizione(porta):
    """La descrizione che il gateway da' a chi legge la copia ({} finche' la porta non risponde)."""
    try:
        codice, d = chiedi(porta, "/inoltro/descrizione.json")
    except OSError:
        return {}
    return d if codice == 200 and isinstance(d, dict) else {}


def test_agli_altri_server_il_gateway_dice_la_loro_parte(due_server, pki, tmp_path):
    """Con il gateway all'8% agli altri restano 2: il convertitore lo sa e si regola."""
    a, b = due_server
    nodo = a.nodo(0xABCD0002)
    porta_inoltro = porta_libera()
    (tmp_path / "gw").mkdir()
    conf = scrivi_config(tmp_path / "gw" / "c.ini", pki, a.porta_tak, nodo, tmp_path / "gw",
                         accesso_esterno__nome="casa", accesso_esterno__rete="https://127.0.0.1:9",
                         accesso_esterno__chiave=chiave_ssh(tmp_path / "gw"), radio__tempo_radio_percento=8,
                         inoltro__reti="https://altro.invalid", inoltro__porta=porta_inoltro, inoltro__trasmette="si")
    gateway = avvia(conf, 0.1)
    try:
        assert aspetta(lambda: descrizione(porta_inoltro).get("trasmette"), 40)
        assert descrizione(porta_inoltro)["radio"] == {"invio": True, "tempo_radio_percento": 2}
    finally:
        registro = ferma(gateway)
    assert "tetto di tempo radio (2%)" in registro


def test_con_il_dieci_per_cento_gli_altri_ascoltano_soltanto(due_server, pki, tmp_path):
    a, b = due_server
    nodo = a.nodo(0xABCD0003)
    porta_inoltro = porta_libera()
    (tmp_path / "gw").mkdir()
    conf = scrivi_config(tmp_path / "gw" / "c.ini", pki, a.porta_tak, nodo, tmp_path / "gw",
                         accesso_esterno__nome="casa", accesso_esterno__rete="https://127.0.0.1:9",
                         accesso_esterno__chiave=chiave_ssh(tmp_path / "gw"), radio__tempo_radio_percento=10,
                         inoltro__reti="https://altro.invalid", inoltro__porta=porta_inoltro, inoltro__trasmette="si")
    gateway = avvia(conf, 0.1)
    try:
        assert aspetta(lambda: descrizione(porta_inoltro).get("nodo"), 40)
        assert "trasmette" not in descrizione(porta_inoltro)
        assert chiedi(porta_inoltro, "/inoltro/trasmetti", {"filo": base64.b64encode(b"x" * 20).decode()})[0] == 404
    finally:
        registro = ferma(gateway)
    assert "non resta tempo radio per gli altri server" in registro and "solo ascolto" in registro


def test_lo_stesso_oggetto_nello_stesso_istante_va_in_aria_una_volta(sdk):   # noqa: F811
    """1.30.0: il doppione si guardava prima di prendere il lucchetto della trasmissione, e l'oggetto in uscita dalla
    coda del gateway non era ne' in coda ne' tra i trasmessi. Qui la radio e' lenta apposta."""
    import threading
    p = ponte_con_radio(sdk)
    pkt, filo = sdk.da_xml(cot_fresco("geochat_simple"))
    impronta = sdk.impronta(pkt)
    dentro, via = threading.Event(), threading.Event()
    vera = p.iface.sendData

    def lenta(*a, **k):
        dentro.set()
        via.wait(5)
        return vera(*a, **k)
    p.iface.sendData = lenta
    # 1) il gateway sta trasmettendo il suo (uscito dalla coda), e l'altro server chiede lo stesso
    v = m.VoceRadio(priorita=1, categoria="chat", uid="x", descrizione="chat", filo=filo, impronta=impronta,
                    creata=time.time(), pronta=0, scadenza=time.time() + 60)
    esiti = {}
    suo = threading.Thread(target=lambda: esiti.__setitem__("suo", p._trasmetti(v)))
    suo.start()
    assert dentro.wait(5)
    altro = threading.Thread(target=lambda: esiti.__setitem__("altro", p.trasmetti_per_il_server(filo, ascolto=True)))
    altro.start()
    time.sleep(0.3)                      # l'altro e' fermo al lucchetto (prima era gia' passato dal controllo)
    via.set()
    suo.join(5)
    altro.join(5)
    assert esiti["suo"] == "trasmesso" and esiti["altro"] == (200, {"esito": "gia' trasmesso", "aria_s": 0})
    assert len(p.iface.trasmessi) == 1 and p.contatori["radio_doppioni_scartati"] == 1
    # 2) al contrario: l'altro server sta trasmettendo, e il gateway tira fuori dalla coda lo stesso oggetto
    pkt2, filo2 = sdk.da_xml(cot_fresco("drawing_circle"))
    v2 = m.VoceRadio(priorita=2, categoria="oggetto", uid="y", descrizione="cerchio", filo=filo2,
                     impronta=sdk.impronta(pkt2), creata=time.time(), pronta=0, scadenza=time.time() + 60)
    dentro.clear()
    via.clear()
    altro = threading.Thread(target=lambda: esiti.__setitem__("altro2", p.trasmetti_per_il_server(filo2, ascolto=True)))
    altro.start()
    assert dentro.wait(5)
    p.coda_radio.metti(v2)
    credito = p._credito_radio
    suo = threading.Thread(target=lambda: p._forse_trasmetti(time.time()))
    suo.start()
    time.sleep(0.3)
    via.set()
    altro.join(5)
    suo.join(5)
    assert esiti["altro2"][1]["esito"] == "trasmesso"
    assert len(p.iface.trasmessi) == 2 and len(p.coda_radio) == 0 and p.contatori["radio_doppioni_scartati"] == 2
    assert p._credito_radio >= credito               # il doppione non consuma tempo radio
    # 3) due richieste uguali insieme (due altri server): una sola in aria
    pkt3, filo3 = sdk.da_xml(cot_fresco("pli_basic"))
    dentro.clear()
    via.clear()
    risposte = []
    fili = [threading.Thread(target=lambda: risposte.append(p.trasmetti_per_il_server(filo3, ascolto=True)))
            for _ in range(2)]
    for f in fili:
        f.start()
    assert dentro.wait(5)
    time.sleep(0.3)
    via.set()
    for f in fili:
        f.join(5)
    assert sorted(r[1]["esito"] for r in risposte) == ["gia' trasmesso", "trasmesso"] and len(p.iface.trasmessi) == 3
