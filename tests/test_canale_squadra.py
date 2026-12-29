"""1.35.0: al TAK Server e alla pagina della rete arriva solo il canale della squadra.

Fino alla 1.34.0 il gateway portava tutti i canali privati della sua radio. Qui la radio del gateway ha i canali di
un caso vero: SQUADRA, MediumFast (pubblico) e due canali privati di altre reti aggiunti dall'app (ALTRA-RETE e
TERZA-RETE). Le radio delle altre reti finivano sulla mappa TAK, nell'elenco della squadra, tra i ripetitori e nella
copertura, e la mappa della pagina si allargava fin dove stavano. Con la 1.35.0 restava ancora una radio di un'altra
rete di cui il nodo non sapeva il nome (1.35.1)."""
import json
import logging
import time
from types import SimpleNamespace

import pytest
from meshtastic.protobuf import channel_pb2

import mesh2tak as m
from test_copertura import con_segnale, oggi
from test_inventario import pacchetto as con_dati, utente
from test_ponte_logica import MIO, TakFinto, posizione
from test_solo_squadra import D, P, S, NodoLocale, canale

T = 0x1A2B3C11          # radio della squadra: il nodo la ricorda sul canale pubblico (MediumFast)
ROUTER_ALTRO = 0x3C4D5E33        # router di un'altra rete (si presenta su ALTRA-RETE)
LOMB = 0x4D5E6F44       # Router di una terza rete (router, si presenta su TERZA-RETE)
ANON = 0x5E6FAB60       # radio di ALTRA-RETE senza nome (il gateway non ne ha mai sentito il NodeInfo)
VECCHIA = 0x2B3C4D22    # ripetitore della squadra ricordato con un canale che non c'e' piu'

POSTO_GATEWAY = (45.2233, 9.473)
LONTANO = (44.7707, 11.2993)
LONTANO_2 = (44.663, 11.438)


def canali_del_gateway():
    """I canali della radio del gateway: quello della squadra, il pubblico e due di altre reti."""
    return [canale(0, P, bytes(range(32)), "SQUADRA"), canale(1, S, b"\x01", "MediumFast"),
            canale(2, S, bytes(range(1, 33)), "ALTRA-RETE"), canale(3, S, bytes(range(2, 34)), "TERZA-RETE")]


def nodo_del_gateway(nodi=None):
    nodo = NodoLocale(canali_del_gateway())
    nodo.localConfig.lora.region = 3
    tutti = {MIO: {"user": {"longName": "Gateway di prova", "shortName": "GWPR"},
                   "position": {"latitudeI": int(POSTO_GATEWAY[0] * 1e7), "longitudeI": int(POSTO_GATEWAY[1] * 1e7)}}}
    tutti.update(nodi or {})
    return SimpleNamespace(localNode=nodo, myInfo=SimpleNamespace(my_node_num=MIO), nodesByNum=tutti)


def crea(tmp_path=None, nodi=None, **opzioni):
    p = m.Ponte(m.Config(tak_host="takserver.prova", **opzioni), TakFinto(), None)
    if tmp_path is not None:
        p.squadra = m.RadioSquadra(str(tmp_path / "radio-squadra.json"))
        p.storico = m.Storico(str(tmp_path / "storico.json"))
        p.copertura = m.Copertura(str(tmp_path / "copertura.json"))
    p.collega(nodo_del_gateway(nodi))
    return p


def in_posizione(num, lat, lon):
    return {"latitudeI": int(lat * 1e7), "longitudeI": int(lon * 1e7)}


def provvisoria(num, **altro):
    """Una radio di cui il nodo non ha mai ricevuto il nome, come la ricorda la libreria meshtastic: con un utente
    provvisorio ("Meshtastic ab60", modello UNSET) e senza canale, cioe' il canale 0."""
    from meshtastic.mesh_interface import MeshInterface
    info = MeshInterface._getOrCreateByNum(SimpleNamespace(nodesByNum={}), num)
    info.update(altro)
    return info


# ---- quali canali ----

def test_scelta_dei_canali():
    c = {0: m.Canale(0, "SQUADRA", True), 1: m.Canale(1, "MediumFast", False), 2: m.Canale(2, "ALTRA-RETE", True),
         3: m.Canale(3, "TERZA-RETE", True)}
    assert m.scegli_canali(c, "squadra") == {0}
    assert m.scegli_canali(c, " Squadra ") == {0}
    assert m.scegli_canali(c, "privati") == {0, 2, 3}, "come fino alla 1.34.0"
    assert m.scegli_canali(c, "tutti") == {0, 1, 2, 3}
    assert m.scegli_canali(c, "0,2") == {0, 2} and m.scegli_canali(c, "5") == set()
    # squadra messa a mano come secondario, primario pubblico: e' il primo privato, quello su cui si trasmette
    c2 = {0: m.Canale(0, "LongFast", False), 1: m.Canale(1, "CNSAS", True), 2: m.Canale(2, "ALTRO", True)}
    assert m.scegli_canali(c2, "squadra") == {1}
    assert m.scegli_canali({0: m.Canale(0, "LongFast", False)}, "squadra") == set(), "nessun privato: niente"


def test_di_serie_solo_la_squadra(tmp_path):
    assert m.Config(tak_host="x").canali == "squadra"
    for valore in ("squadra", "privati", "tutti", "0,2"):
        conf = tmp_path / f"{valore.replace(',', '-')}.conf"
        conf.write_text(f"[tak]\nhost = tak.prova\nconversione = server\n[meshtastic]\ncanali = {valore}\n")
        assert m.carica_config(str(conf)).canali == valore
    conf = tmp_path / "sbagliato.conf"
    conf.write_text("[tak]\nhost = tak.prova\nconversione = server\n[meshtastic]\ncanali = sos\n")
    with pytest.raises(m.ErroreConfig, match="'squadra', 'privati', 'tutti'"):
        m.carica_config(str(conf))


def test_il_gateway_porta_solo_la_squadra(caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    p = crea()
    assert sorted(p.canali) == [0, 1, 2, 3] and p.canali_ok == {0} and p._canale_invio() == 0
    assert "canale 2 'ALTRA-RETE' (privato): ignorato: non e' il canale della squadra" in caplog.text
    assert "canale 0 'SQUADRA' (privato): INOLTRATO" in caplog.text
    # una radio di ALTRA-RETE: niente elenco, niente TAK Server, niente copertura
    p._gestisci(con_dati(ROUTER_ALTRO, m.PORTA_NODEINFO, utente("Router di un'altra rete", "AR51", "RAK3401", "ROUTER"),
                         canale=2))
    p._gestisci(con_segnale(posizione(ROUTER_ALTRO, *LONTANO, canale=2), salti=2))
    # la radio della squadra sul suo canale: tutto come prima
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("Radio della squadra 1", "SQ01", "THINKNODE_M1"), canale=0))
    p._gestisci(con_segnale(posizione(T, 45.2215, 9.4725, canale=0), snr=10.25, rssi=-51))
    assert ROUTER_ALTRO not in p.squadra and T in p.squadra and p.squadra.canali_di(T) == ["SQUADRA"]
    s = p.istantanea()
    assert [r["id"] for r in s["radio_rete"]] == ["!1a2b3c11"]
    assert [r["id"] for r in s["radio"]] == ["!1a2b3c11"] and s["radio"][0]["canale"] == "SQUADRA"
    assert [u for u, _ in p.tak.posizioni] == ["!abcd0001", "!1a2b3c11"], "al TAK Server il gateway e la squadra"
    assert [q[:2] for q in p.copertura.dati()["celle"]] == [list(m.Copertura.quadretto(45.2215, 9.4725))]
    assert {c["nome"]: c["inoltrato"] for c in s["nodo"]["canali"]} == {
        "SQUADRA": True, "MediumFast": False, "ALTRA-RETE": False, "TERZA-RETE": False}


def test_chi_vuole_tutti_i_privati_li_ha_ancora():
    p = crea(canali="privati")
    assert p.canali_ok == {0, 2, 3}
    p._gestisci(con_segnale(posizione(ROUTER_ALTRO, *LONTANO, canale=2), salti=2))
    assert ROUTER_ALTRO in p.squadra and p.squadra.canali_di(ROUTER_ALTRO) == ["ALTRA-RETE"]


# ---- la pulizia di quello che era gia' entrato ----

def file_della_1_34(tmp_path, ora):
    """Lo stato lasciato dalla 1.34.0, che inoltrava anche ALTRA-RETE e TERZA-RETE."""
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 1, "radio": {
        "!1a2b3c11": ora - 600, "!3c4d5e33": ora - 3600, "!5e6fab60": ora - 7200}}))
    campioni = [[round(ora - 1800), 101, 4.2, 9.5, 1, 3]]
    (tmp_path / "storico.json").write_text(json.dumps({"formato": 1, "ponte": [[round(ora - 1800), 5.0, 0.5, 3, 1]],
                                                     "ripetitori": {
                                                         "!3c4d5e33": {"nome": "Router di un'altra rete",
                                                                       "campioni": campioni},
                                                         "!2b3c4d22": {"nome": "Ripetitore della squadra",
                                                                       "campioni": campioni}}}))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    giorno = int(time.strftime("%Y%m%d"))
    c.annota(45.2215, 9.4725, 0, 10.25, -51, giorno)          # la radio della squadra accanto al gateway
    c.annota(*LONTANO, 2, None, None, giorno)             # il router dell'altra rete, con tanti salti
    c.annota(*LONTANO_2, 2, None, None, giorno)                  # la radio di ALTRA-RETE senza nome
    c.annota(45.27, 9.54, 1, None, None, 20261121, via=VECCHIA)   # una camminata della squadra
    c.salva(subito=True)


def nodi_alla_1_34():
    """Il database del nodo: la radio della squadra T si e' presentata l'ultima volta sul canale pubblico (channel 1,
    rispondendo a chi chiedeva chi e'), il ripetitore sul canale della squadra (channel 0: il database lo omette), il
    router dell'altra rete sul suo canale, una radio senza nome (con l'utente provvisorio della libreria)."""
    return {
        T: dict(utente("Radio della squadra 1", "SQ01", "THINKNODE_M1"), channel=1,
                position=in_posizione(T, 45.2215, 9.4725),
                lastHeard=int(time.time()) - 600),
        VECCHIA: dict(utente("Ripetitore della squadra", "RIP1", "RAK4631", "CLIENT_BASE"),
                      position=in_posizione(VECCHIA, 45.2234, 9.4731), lastHeard=int(time.time()) - 300),
        ROUTER_ALTRO: dict(utente("Router di un'altra rete", "AR51", "RAK3401", "ROUTER"), channel=2,
                  position=in_posizione(ROUTER_ALTRO, *LONTANO), lastHeard=int(time.time()) - 3600),
        ANON: provvisoria(ANON, position=in_posizione(ANON, *LONTANO_2), lastHeard=int(time.time()) - 7200),
    }


def test_al_primo_avvio_resta_solo_la_squadra(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    d = json.loads((tmp_path / "radio-squadra.json").read_text())
    d["radio"]["!2b3c4d22"] = ora - 300
    (tmp_path / "radio-squadra.json").write_text(json.dumps(d))
    p = crea(tmp_path, nodi=nodi_alla_1_34())
    # resta solo il ripetitore, che il nodo ha sentito presentarsi sul canale della squadra. Escono il router
    # dell'altra rete, la radio senza nome e, per ora, anche T: il nodo la ricorda sul canale pubblico, dove risponde
    # chiunque
    assert p.squadra.numeri() == [VECCHIA] and p.squadra.canali_di(VECCHIA) == ["SQUADRA"]
    assert T not in p.squadra and ROUTER_ALTRO not in p.squadra and ANON not in p.squadra
    assert [r["id"] for r in p.istantanea()["radio_rete"]] == ["!2b3c4d22"]
    assert [u for u, _ in p.tak.posizioni] == ["!abcd0001", "!2b3c4d22"], "dal database del nodo, solo la squadra"
    assert p.istantanea()["radio"][0]["canale"] == "SQUADRA"
    # storico: su file esce il router dell'altra rete; la pagina vede solo il ripetitore
    assert sorted(p.storico.dati()["ripetitori"]) == ["!2b3c4d22"]
    assert list(p.storico_per_la_pagina()["ripetitori"]) == ["!2b3c4d22"]
    # copertura: escono i quadretti del router e della radio senza nome; restano il gateway (ricezioni dirette) e la
    # camminata (nessuna radio uscita ricorda di essere li')
    celle = {tuple(q[:2]) for q in p.copertura.dati()["celle"]}
    assert celle == {m.Copertura.quadretto(45.2215, 9.4725), m.Copertura.quadretto(45.27, 9.54)}
    assert ("Solo il canale della squadra: tolte 3 radio non sentite sul canale della squadra (Meshtastic ab60, "
            "Radio della squadra 1, Router di un'altra rete); dallo storico 1 ripetitori, dalla copertura 2 "
            "quadretti. Una radio della squadra rientra appena trasmette") in caplog.text
    # gia' su file: un riavvio non trova piu' niente da togliere
    d = json.loads((tmp_path / "radio-squadra.json").read_text())
    assert d == {"formato": 3, "radio": {"!2b3c4d22": [round(ora - 300), ["SQUADRA"]]}}
    assert "3c4d5e33" not in (tmp_path / "storico.json").read_text()
    assert len(json.loads((tmp_path / "copertura.json").read_text())["celle"]) == 2
    caplog.clear()
    p = crea(tmp_path, nodi=nodi_alla_1_34())
    assert "Solo il canale della squadra" not in caplog.text

    # T trasmette sul canale della squadra: rientra, con la sua posizione sulla mappa TAK
    p._gestisci(con_segnale(posizione(T, 45.2215, 9.4725, canale=0), snr=10.25, rssi=-51))
    assert T in p.squadra and p.squadra.canali_di(T) == ["SQUADRA"]
    assert sorted(r["id"] for r in p.istantanea()["radio_rete"]) == ["!1a2b3c11", "!2b3c4d22"]
    assert "!1a2b3c11" in [u for u, _ in p.tak.posizioni]
    # le altre trasmettono sui loro canali: non rientrano
    p._gestisci(con_dati(ROUTER_ALTRO, m.PORTA_NODEINFO, utente("Router di un'altra rete", "AR51"), canale=2))
    p._gestisci(con_segnale(posizione(ANON, *LONTANO_2, canale=2), salti=5))
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("Radio della squadra 1", "SQ01", "THINKNODE_M1"), canale=1))
    assert sorted(p.squadra.numeri()) == sorted([T, VECCHIA]) and p.squadra.canali_di(T) == ["SQUADRA"]
    assert sorted(r["id"] for r in p.istantanea()["radio_rete"]) == ["!1a2b3c11", "!2b3c4d22"]
    assert {tuple(q[:2]) for q in p.copertura.dati()["celle"]} == {m.Copertura.quadretto(45.2215, 9.4725),
                                                                   m.Copertura.quadretto(45.27, 9.54)}


def test_il_nome_provvisorio_non_e_una_presentazione():
    assert not m.Ponte._presentata(provvisoria(ANON)) and provvisoria(ANON)["user"]["longName"] == "Meshtastic ab60"
    assert not m.Ponte._presentata({}) and not m.Ponte._presentata({"user": {"longName": "Senza modello"}})
    assert m.Ponte._presentata(utente("Ripetitore della squadra", "RIP1", "RAK4631"))


def test_alla_1_35_1_esce_la_radio_entrata_con_il_nome_provvisorio(tmp_path, caplog):
    """All'aggiornamento la 1.35.0 teneva tra le radio della squadra una radio di un'altra rete di cui il nodo non
    sapeva ancora il nome: la libreria le da' un utente provvisorio e il canale 0, quello della squadra. Poi il nome
    e' arrivato, sul canale dell'altra rete: la radio restava sulla mappa TAK e tra i ripetitori, e il server mandava
    gli avvisi "non si sente piu'" e "si sente di nuovo". La 1.35.1 ricontrolla tutto una volta."""
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 2, "radio": {
        "!2b3c4d22": [ora - 300, ["SQUADRA"]], "!1a2b3c11": [ora - 600, ["SQUADRA"]],
        "!5e6fab60": [ora - 5 * 86400, ["SQUADRA"]]}}))
    campioni = [[round(ora - 1800), 101, 4.2, 9.5, 1, 3]]
    (tmp_path / "storico.json").write_text(json.dumps({"formato": 1, "ponte": [], "ripetitori": {
        "!5e6fab60": {"nome": "Nodo di un'altra rete", "campioni": campioni},
        "!2b3c4d22": {"nome": "Ripetitore della squadra", "campioni": campioni}}}))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    giorno = int(time.strftime("%Y%m%d"))
    c.annota(45.2215, 9.4725, 0, 10.25, -51, giorno)          # T accanto al gateway, sentita direttamente
    c.annota(*LONTANO_2, 7, None, None, giorno)                  # la radio dell'altra rete, con la 1.34.0
    c.salva(subito=True)
    nodi = nodi_alla_1_34()
    del nodi[ROUTER_ALTRO]
    nodi[ANON] = dict(utente("Nodo di un'altra rete", "AR60", "TBEAM", "ROUTER"), channel=2,
                      position=in_posizione(ANON, *LONTANO_2), lastHeard=int(ora) - 60)
    p = crea(tmp_path, nodi=nodi)
    assert "si ricontrolla una volta il canale di 3 radio" in caplog.text
    # resta il ripetitore della squadra; T esce per ora (si e' presentata sul canale pubblico) e rientra quando
    # trasmette sul canale della squadra
    assert p.squadra.numeri() == [VECCHIA] and ANON not in p.squadra
    assert [r["id"] for r in p.istantanea()["radio_rete"]] == ["!2b3c4d22"], "il server non ha altri ripetitori"
    assert [u for u, _ in p.tak.posizioni] == ["!abcd0001", "!2b3c4d22"]
    assert sorted(p.storico.dati()["ripetitori"]) == ["!2b3c4d22"], "si e' presentata su un'altra rete: via"
    assert {tuple(q[:2]) for q in p.copertura.dati()["celle"]} == {m.Copertura.quadretto(45.2215, 9.4725)}
    assert ("tolte 2 radio non sentite sul canale della squadra (Nodo di un'altra rete, Radio della squadra 1); dallo "
            "storico 1 ripetitori, dalla copertura 1 quadretti") in caplog.text
    assert json.loads((tmp_path / "radio-squadra.json").read_text()) == {
        "formato": 3, "radio": {"!2b3c4d22": [round(ora - 300), ["SQUADRA"]]}}
    # al riavvio non si ricontrolla piu'
    caplog.clear()
    p = crea(tmp_path, nodi=nodi)
    assert "ricontrolla" not in caplog.text and "Solo il canale della squadra" not in caplog.text
    # i suoi pacchetti sul canale dell'altra rete non la fanno rientrare
    p._gestisci(con_dati(ANON, m.PORTA_NODEINFO, utente("Nodo di un'altra rete", "AR60", "TBEAM", "ROUTER"),
                         canale=2))
    p._gestisci(con_segnale(posizione(ANON, *LONTANO_2, canale=2), salti=7))
    assert ANON not in p.squadra and [r["id"] for r in p.istantanea()["radio_rete"]] == ["!2b3c4d22"]
    assert "!5e6fab60" not in [u for u, _ in p.tak.posizioni]


def test_un_quadretto_della_squadra_non_si_tocca(tmp_path):
    """La copertura non dice di chi e' un quadretto: dove c'e' anche una radio della squadra o il gateway, o dove il
    gateway ha sentito qualcuno direttamente, il quadretto resta."""
    ora = time.time()
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 1, "radio": {
        "!1a2b3c11": ora - 600, "!3c4d5e33": ora - 3600, "!4d5e6f44": ora - 3600, "!5e6fab60": ora - 3600}}))
    giorno = int(time.strftime("%Y%m%d"))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    c.annota(45.20, 9.40, 1, None, None, giorno)              # dove sta T, tramite altre radio
    c.annota(*POSTO_GATEWAY, 2, None, None, giorno)           # il quadretto del gateway, solo tramite altre radio
    c.annota(45.25, 9.59, 0, -8.0, -110, giorno)              # sentito direttamente
    c.annota(*LONTANO, 2, None, None, giorno)
    c.salva(subito=True)
    nodi = nodi_alla_1_34()
    nodi[T].pop("channel")                                    # qui T si e' presentata sul canale della squadra
    nodi[T]["position"] = in_posizione(T, 45.20, 9.40)
    nodi[ROUTER_ALTRO]["position"] = in_posizione(ROUTER_ALTRO, 45.20, 9.4001)            # nel quadretto di T
    nodi[LOMB] = dict(utente("Router di una terza rete", "AR56", "RAK4631", "ROUTER"), channel=3,
                      position=in_posizione(LOMB, *POSTO_GATEWAY), lastHeard=int(time.time()) - 3600)
    nodi[ANON] = dict(utente("Radio di un'altra rete", "AR01"), channel=2, position=in_posizione(ANON, 45.25, 9.59),
                      lastHeard=int(time.time()) - 3600)
    p = crea(tmp_path, nodi=nodi)
    assert p.squadra.numeri() == [T], "escono tutte e tre: si sono presentate su ALTRA-RETE e TERZA-RETE"
    celle = {tuple(q[:2]) for q in p.copertura.dati()["celle"]}
    assert celle == {m.Copertura.quadretto(45.20, 9.40), m.Copertura.quadretto(*POSTO_GATEWAY),
                     m.Copertura.quadretto(45.25, 9.59), m.Copertura.quadretto(*LONTANO)}, \
        "T e il gateway proteggono i loro quadretti, una ricezione diretta resta, dove stava il router non c'e' piu' " \
        "nessuno"


def test_se_il_canale_della_squadra_cambia_nome_si_toglie_solo_dall_elenco(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 3, "radio": {
        "!2b3c4d22": [ora - 60, ["SQUADRA-PRIMA"]], "!1a2b3c11": [ora - 60, ["SQUADRA"]]}}))
    (tmp_path / "storico.json").write_text(json.dumps({"formato": 1, "ponte": [], "ripetitori": {
        "!2b3c4d22": {"nome": "Ripetitore della squadra", "campioni": [[round(ora - 1800), 101, 4.2, 9.5, 1, 3]]}}}))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    c.annota(45.27, 9.54, 0, 5.0, -90, 20261121)
    c.salva(subito=True)
    nodi = {VECCHIA: dict(utente("Ripetitore della squadra", "RIP1", "RAK4631", "CLIENT_BASE"),
                          position=in_posizione(VECCHIA, 45.27, 9.54))}
    p = crea(tmp_path, nodi=nodi)
    assert p.squadra.numeri() == [T], "il nome vecchio non c'e' piu' sul nodo: esce, e rientra quando trasmette"
    assert list(p.storico.dati()["ripetitori"]) == ["!2b3c4d22"] and len(p.copertura.dati()["celle"]) == 1
    assert p.storico_per_la_pagina()["ripetitori"] == {}, "sulla pagina solo la squadra"
    assert "dallo storico" not in caplog.text
    p._gestisci(con_dati(VECCHIA, m.PORTA_NODEINFO, utente("Ripetitore della squadra", "RIP1"), canale=0))
    assert p.squadra.canali_di(VECCHIA) == ["SQUADRA"]
    assert list(p.storico_per_la_pagina()["ripetitori"]) == ["!2b3c4d22"], "rientrato, si rivede il suo andamento"


def test_senza_canali_letti_non_si_toglie_niente(tmp_path):
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    p = m.Ponte(m.Config(tak_host="takserver.prova"), TakFinto(), None)
    p.squadra = m.RadioSquadra(str(tmp_path / "radio-squadra.json"))
    nodo = NodoLocale([canale(0, D)])
    p.collega(SimpleNamespace(localNode=nodo, myInfo=SimpleNamespace(my_node_num=MIO),
                              nodesByNum=nodi_alla_1_34()))
    assert p.canali_ok == set() and sorted(p.squadra.radio) == sorted([T, ROUTER_ALTRO, ANON]), "il file non si tocca"
    assert p.squadra.numeri() == [] and p.istantanea()["radio_rete"] == [], "ma nessuna conta"


def test_registro_della_squadra_nel_formato_nuovo(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    f = tmp_path / "radio-squadra.json"
    r = m.RadioSquadra(str(f))
    ora = time.time()
    r.segna(T, ora - 10, "SQUADRA")
    r.segna(T, ora - 100)                       # piu' vecchio e senza canale: non cambia niente
    r.segna(ROUTER_ALTRO, ora - 5)                       # senza canale: ricordata, ma non conta
    assert r.radio[T] == ora - 10 and r.canali == {T: ["SQUADRA"], ROUTER_ALTRO: []}
    assert T in r and ROUTER_ALTRO not in r and r.numeri() == [T]
    r.segna(ROUTER_ALTRO, ora - 50, "SQUADRA")          # piu' vecchio, ma ora si sa un canale
    r.segna(ROUTER_ALTRO, ora - 1, "ALTRA-RETE")         # con 'canali = privati' anche un altro
    r.segna(ROUTER_ALTRO, ora - 1, "SQUADRA")
    assert r.radio[ROUTER_ALTRO] == ora - 1 and ROUTER_ALTRO in r
    assert r.canali_di(ROUTER_ALTRO) == ["SQUADRA", "ALTRA-RETE"]
    r.salva(subito=True)
    d = json.loads(f.read_text())
    assert d == {"formato": 3, "radio": {"!1a2b3c11": [round(ora - 10), ["SQUADRA"]],
                                         "!3c4d5e33": [round(ora - 1), ["SQUADRA", "ALTRA-RETE"]]}}
    d["radio"]["!0000000a"] = [ora, "SQUADRA"]      # la forma provata prima della 1.35.0: non si legge
    d["radio"]["!0000000b"] = ora                    # formato 1 dentro il 2
    d["radio"]["!0000000c"] = [ora, []]              # canali non noti
    d["radio"]["!0000000d"] = [ora, []]
    d["radio"]["!0000000e"] = [ora, []]
    d["radio"]["!0000000f"] = [ora, ["TERZA-RETE"]]    # sentita solo su un canale che ora non si inoltra
    d["radio"]["!00000010"] = [ora, ["x" * 41]]      # nome impossibile
    f.write_text(json.dumps(d))
    letto = m.RadioSquadra(str(f))
    assert sorted(letto.radio) == sorted([T, ROUTER_ALTRO, 0x0C, 0x0D, 0x0E, 0x0F]) and 0x0C not in letto
    dal_nodo = {0x0C: "ALTRA-RETE", 0x0D: "MediumFast", 0x0E: "SQUADRA"}
    tolte = letto.filtra({"SQUADRA"}, dal_nodo.get)
    assert tolte == {0x0C: ["ALTRA-RETE"], 0x0D: ["MediumFast"], 0x0F: ["TERZA-RETE"]}
    assert sorted(letto.radio) == sorted([T, ROUTER_ALTRO, 0x0E]) and letto.canali_di(0x0E) == ["SQUADRA"]
    letto.radio[0x11], letto.canali[0x11] = ora, []
    assert letto.filtra({"SQUADRA"}, lambda n: None) == {0x11: []}, "non si sa: esce"
    # il formato 2 (1.35.0): le stesse radio, ma i canali si rileggono senza e si ricontrollano tutte una volta
    assert "ricontrolla" not in caplog.text
    d["formato"] = 2
    f.write_text(json.dumps(d))
    letto = m.RadioSquadra(str(f))
    assert sorted(letto.radio) == sorted([T, ROUTER_ALTRO, 0x0C, 0x0D, 0x0E, 0x0F]) and letto.numeri() == []
    assert "si ricontrolla una volta il canale di 3 radio" in caplog.text


# ---- il server che converte per un gateway ----

def descrizione(canali_ok, modo=None):
    d = {"num": MIO, "preset": "MEDIUM_FAST", "salti": 3,
         "canali": [[0, "SQUADRA", True], [1, "MediumFast", False], [2, "ALTRA-RETE", True], [3, "TERZA-RETE", True]],
         "canali_ok": canali_ok, "nodi": {}}
    if modo is not None:
        d["modo_canali"] = modo
    return d


def remoto(d):
    return SimpleNamespace(descrizione=d, myInfo=SimpleNamespace(my_node_num=MIO), nodesByNum={},
                           localNode=SimpleNamespace(channels=[]))


def test_il_server_prende_solo_la_squadra_anche_da_un_gateway_vecchio():
    p = m.Ponte(m.Config(tak_host="takserver.prova"), TakFinto(), None)
    p.collega(remoto(descrizione([0, 2, 3])))               # gateway 1.34.0: tutti i privati
    assert p.canali_ok == {0}
    p.collega(remoto(descrizione([0, 2, 3], "privati")))    # 1.35.0 con 'canali = privati': lo ha scelto lui
    assert p.canali_ok == {0, 2, 3}
    p.collega(remoto(descrizione([0], "squadra")))
    assert p.canali_ok == {0}


def test_la_descrizione_del_gateway_dice_la_regola():
    p = crea()
    d = m.descrizione_del_nodo(p, nodo_del_gateway())
    assert d["modo_canali"] == "squadra" and d["canali_ok"] == [0]
    assert channel_pb2.Channel.Role.Name(nodo_del_gateway().localNode.channels[2].role) == "SECONDARY"
    assert oggi(p) > 20261215


# ---- 1.35.2: messaggi diretti cifrati e radio estranee che ripetono ----

def pacchetto_tak_v1(da, **altro):
    """Una posizione TAK (porta 72) mandata dall'app di chi ha la radio 'da'."""
    from meshtastic.protobuf import atak_pb2, mesh_pb2
    t = atak_pb2.TAKPacket()
    t.contact.callsign = t.contact.device_callsign = "ESTRANEO"
    t.pli.latitude_i, t.pli.longitude_i = int(LONTANO[0] * 1e7), int(LONTANO[1] * 1e7)
    mp = mesh_pb2.MeshPacket(channel=0)
    setattr(mp, "from", da)
    mp.decoded.portnum, mp.decoded.payload = m.PORTA_ATAK_V1, t.SerializeToString()
    return dict({"from": da, "to": MIO, "channel": 0, "rxTime": int(time.time()), "decoded": {}, "raw": mp}, **altro)


@pytest.mark.parametrize("fatto", [pacchetto_tak_v1, lambda da, **a: dict(posizione(da, *LONTANO, canale=0), **a)])
def test_messaggio_diretto_cifrato_solo_dalla_squadra(fatto):
    p = crea()
    p.tak.posizioni.clear()
    p._gestisci(fatto(ROUTER_ALTRO, pkiEncrypted=True))
    assert p.tak.posizioni == [] and ROUTER_ALTRO not in p.stato and p.contatori["scartate_canale"] == 1
    # una radio gia' sentita sul canale della squadra puo' scrivere anche al gateway direttamente
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("Radio della squadra 1", "SQ01"), canale=0))
    p._gestisci(fatto(T, pkiEncrypted=True))
    assert len(p.tak.posizioni) == 1 and T in p.stato


def con_ripetitore(nodi=None):
    p = crea(nodi=nodi)
    p._gestisci(con_dati(VECCHIA, m.PORTA_NODEINFO, utente("Ripetitore della squadra", "RIP1", ruolo="ROUTER"), canale=0))
    return p


def ripetuto(p):
    r = con_segnale(posizione(T, 45.2215, 9.4725, canale=0), salti=1)
    r["relayNode"] = VECCHIA & 0xFF
    p._gestisci(r)
    return p.viste[VECCHIA].ripetuti


def test_una_radio_estranea_vicina_non_fa_sembrare_acceso_il_ripetitore():
    stesso_byte = 0x6F7A8B00 | (VECCHIA & 0xFF)
    assert ripetuto(con_ripetitore()) == 1
    # dal database del nodo: conta solo se vicina e sentita da poco
    ora = int(time.time())
    assert ripetuto(con_ripetitore({stesso_byte: {"hopsAway": 0, "lastHeard": ora - 60}})) == 0
    assert ripetuto(con_ripetitore({stesso_byte: {"hopsAway": 3, "lastHeard": ora - 60}})) == 1
    assert ripetuto(con_ripetitore({stesso_byte: {"hopsAway": 0, "lastHeard": ora - 9 * 86400}})) == 1
    # sentita adesso, con un pacchetto che il nodo non sa decifrare
    p = con_ripetitore()
    cifrato = con_dati(stesso_byte, 1, canale=0x5A)
    del cifrato["decoded"]
    p._gestisci(cifrato)
    assert ripetuto(p) == 0


def test_orologio_indietro_non_toglie_tempo_radio():
    p = crea()
    ora = time.time()
    p._ricarica(ora)
    prima = p._credito_radio
    p._ricarica(ora - 3600)
    assert p._credito_radio == prima


def test_connessione_caduta_riconosciuta_in_due_minuti():
    import socket
    if not hasattr(socket, "TCP_USER_TIMEOUT"):
        pytest.skip("solo Linux")
    with socket.socket() as s:
        m._keepalive(s)
        assert s.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT) == 120_000


# ---- 1.36.0: i quadretti lasciati lungo la strada, e perche' una posizione non lascia un quadretto ----

def test_escono_i_quadretti_che_le_altre_reti_hanno_lasciato_lungo_la_strada(tmp_path, caplog):
    """Una radio di un'altra rete in movimento lasciava un quadretto per ogni posizione; la 1.35.0 toglieva solo
    l'ultimo. Alla 1.36.0 esce una volta tutto quello che e' arrivato ripetuto; le misure dirette restano."""
    caplog.set_level(logging.INFO, logger="mesh2tak")
    f = tmp_path / "copertura.json"
    c = m.Copertura(str(f))
    for i in range(5):
        c.annota(44.70 + i / 100, 11.29, 4, None, None, 20261215)
    c.annota(44.90, 11.29, 1, None, None, 20261215, via=ROUTER_ALTRO)
    c.annota(45.2215, 9.4725, 0, 10.0, -51, 20261215)
    c.annota(45.2215, 9.4725, 2, None, None, 20261215)
    c.salva(subito=True)
    vecchio = f.read_bytes()
    assert json.loads(vecchio)["formato"] == 2
    assert len(m.Copertura(str(f)).celle) == 7 and f.read_bytes() == vecchio, "con altri canali scelti resta com'e'"
    # senza la copia dei dati di prima non si toglie niente, e si riprova al prossimo avvio
    (tmp_path / "copertura.json.prima-1.36.0").mkdir()
    c = m.Copertura(str(f), solo_squadra=True)
    c.annota(45.2215, 9.4725, 0, 10.0, -51, 20261215)
    c.salva(subito=True)
    assert len(c.celle) == 7 and json.loads(f.read_text())["formato"] == 2
    f.write_bytes(vecchio)
    (tmp_path / "copertura.json.prima-1.36.0").rmdir()
    c = m.Copertura(str(f), solo_squadra=True)
    assert c.dati()["celle"] == [[*m.Copertura.quadretto(45.2215, 9.4725), 1, 10.0, 10.0, -51, 0, 20261215, {}]]
    assert "tolti 6 quadretti" in caplog.text
    assert (tmp_path / "copertura.json.prima-1.36.0").read_bytes() == vecchio
    # da qui in poi quelli ripetuti sono della squadra, e restano ai riavvii
    c.annota(45.30, 9.50, 2, None, None, 20261229)
    c.salva(subito=True)
    assert json.loads(f.read_text())["formato"] == 3
    assert len(m.Copertura(str(f), solo_squadra=True).celle) == 2


def test_la_pagina_sa_perche_una_posizione_non_e_nella_copertura(caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    p = crea()

    def dice():
        [r] = p.istantanea()["radio_rete"]
        return r["posizione"] is not None, r["posizione_scartata"]
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("Radio della squadra 1", "SQ01"), canale=0))
    assert dice() == (False, None), "sentita, ma nessuna posizione"
    p._gestisci(con_segnale(posizione(T, 45.2215, 9.4725, canale=1)))
    assert dice()[1] == "la sua posizione arriva sul canale 'MediumFast', non inoltrato"
    p._gestisci(con_segnale(posizione(T, 45.2215, 9.4725, canale=0)))
    assert dice() == (True, None) and len(p.copertura.celle) == 1
    larga = con_segnale(posizione(T, 45.2215, 9.4725, canale=0))
    larga["decoded"]["position"]["precisionBits"] = 17
    p._gestisci(larga)
    assert "approssimata di 182 m" in dice()[1]
    vuota = con_segnale(posizione(T, 0, 0, canale=0))
    p._gestisci(vuota)
    assert "GPS senza fix" in dice()[1]
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("Radio della squadra 1", "SQ01"), canale=0))
    assert "GPS senza fix" in dice()[1], "un pacchetto senza posizione non cambia niente"
    assert "Copertura: la posizione di" in caplog.text
    p._gestisci(con_segnale(posizione(ROUTER_ALTRO, *LONTANO, canale=2)))
    assert len(p.istantanea()["radio_rete"]) == 1, "una radio estranea non entra nell'elenco"
