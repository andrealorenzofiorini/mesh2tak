"""1.35.0: al TAK Server e alla pagina della rete arriva solo il canale della squadra.

Fino alla 1.34.0 il gateway portava tutti i canali privati della sua radio. Sul gateway "casa" (16/12/2026) erano
CNSAS-VA, MediumFast (pubblico), SOS-Italia e SOS-Lomb: le radio di SOS Italia finivano sulla mappa TAK, nell'elenco
della squadra, tra i ripetitori e nella copertura, e la mappa della pagina si allargava fino a Roma."""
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

T = 0xAE77C42C          # F161, ThinkNode M1 della squadra: il nodo la ricorda sul canale MediumFast (16/12/2026)
SOS = 0xA42CE327        # SOS Italia Veneto 51 Monte Rione (router, si presenta su SOS-Italia)
LOMB = 0xE5B96136       # SOS-Italia Monticello LC (router, si presenta su SOS-Lomb)
ANON = 0x435A7E60       # radio di SOS-Italia senza nome (il gateway non ne ha mai sentito il NodeInfo)
VECCHIA = 0x19A8D207    # ripetitore della squadra ricordato con un canale che non c'e' piu'

CASA = (45.8233, 8.673)
MONTE_RIONE = (45.7707, 11.2993)
VENETO = (45.663, 11.438)


def canali_casa():
    """I canali della radio del gateway "casa" il 16/12/2026."""
    return [canale(0, P, bytes(range(32)), "CNSAS-VA"), canale(1, S, b"\x01", "MediumFast"),
            canale(2, S, bytes(range(1, 33)), "SOS-Italia"), canale(3, S, bytes(range(2, 34)), "SOS-Lomb")]


def nodo_casa(nodi=None):
    nodo = NodoLocale(canali_casa())
    nodo.localConfig.lora.region = 3
    tutti = {MIO: {"user": {"longName": "Gateway CNSAS Varese", "shortName": "GTSA"},
                   "position": {"latitudeI": int(CASA[0] * 1e7), "longitudeI": int(CASA[1] * 1e7)}}}
    tutti.update(nodi or {})
    return SimpleNamespace(localNode=nodo, myInfo=SimpleNamespace(my_node_num=MIO), nodesByNum=tutti)


def crea(tmp_path=None, nodi=None, **opzioni):
    p = m.Ponte(m.Config(tak_host="takserver.prova", **opzioni), TakFinto(), None)
    if tmp_path is not None:
        p.squadra = m.RadioSquadra(str(tmp_path / "radio-squadra.json"))
        p.storico = m.Storico(str(tmp_path / "storico.json"))
        p.copertura = m.Copertura(str(tmp_path / "copertura.json"))
    p.collega(nodo_casa(nodi))
    return p


def in_posizione(num, lat, lon):
    return {"latitudeI": int(lat * 1e7), "longitudeI": int(lon * 1e7)}


# ---- quali canali ----

def test_scelta_dei_canali():
    c = {0: m.Canale(0, "CNSAS-VA", True), 1: m.Canale(1, "MediumFast", False), 2: m.Canale(2, "SOS-Italia", True),
         3: m.Canale(3, "SOS-Lomb", True)}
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
    assert "canale 2 'SOS-Italia' (privato): ignorato: non e' il canale della squadra" in caplog.text
    assert "canale 0 'CNSAS-VA' (privato): INOLTRATO" in caplog.text
    # una radio di SOS-Italia: niente elenco, niente TAK Server, niente copertura
    p._gestisci(con_dati(SOS, m.PORTA_NODEINFO, utente("SOS Italia Veneto 51 Monte Rione", "Ve51", "RAK3401", "ROUTER"),
                         canale=2))
    p._gestisci(con_segnale(posizione(SOS, *MONTE_RIONE, canale=2), salti=2))
    # F161 sul canale della squadra: tutto come prima
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("ThinkNodeM1Fiorini", "F161", "THINKNODE_M1"), canale=0))
    p._gestisci(con_segnale(posizione(T, 45.8215, 8.6725, canale=0), snr=10.25, rssi=-51))
    assert SOS not in p.squadra and T in p.squadra and p.squadra.canali_di(T) == ["CNSAS-VA"]
    s = p.istantanea()
    assert [r["id"] for r in s["radio_rete"]] == ["!ae77c42c"]
    assert [r["id"] for r in s["radio"]] == ["!ae77c42c"] and s["radio"][0]["canale"] == "CNSAS-VA"
    assert [u for u, _ in p.tak.posizioni] == ["!abcd0001", "!ae77c42c"], "al TAK Server il gateway e la squadra"
    assert [q[:2] for q in p.copertura.dati()["celle"]] == [list(m.Copertura.quadretto(45.8215, 8.6725))]
    assert {c["nome"]: c["inoltrato"] for c in s["nodo"]["canali"]} == {
        "CNSAS-VA": True, "MediumFast": False, "SOS-Italia": False, "SOS-Lomb": False}


def test_chi_vuole_tutti_i_privati_li_ha_ancora():
    p = crea(canali="privati")
    assert p.canali_ok == {0, 2, 3}
    p._gestisci(con_segnale(posizione(SOS, *MONTE_RIONE, canale=2), salti=2))
    assert SOS in p.squadra and p.squadra.canali_di(SOS) == ["SOS-Italia"]


# ---- la pulizia di quello che era gia' entrato ----

def file_della_1_34(tmp_path, ora):
    """Lo stato lasciato dalla 1.34.0, che inoltrava anche SOS-Italia e SOS-Lomb."""
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 1, "radio": {
        "!ae77c42c": ora - 600, "!a42ce327": ora - 3600, "!435a7e60": ora - 7200}}))
    campioni = [[round(ora - 1800), 101, 4.2, 9.5, 1, 3]]
    (tmp_path / "storico.json").write_text(json.dumps({"formato": 1, "ponte": [[round(ora - 1800), 5.0, 0.5, 3, 1]],
                                                     "ripetitori": {
                                                         "!a42ce327": {"nome": "SOS Italia Veneto 51", "campioni": campioni},
                                                         "!19a8d207": {"nome": "Ripetitore CNSAS Varese",
                                                                       "campioni": campioni}}}))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    giorno = int(time.strftime("%Y%m%d"))
    c.annota(45.8215, 8.6725, 0, 10.25, -51, giorno)          # F161 a casa
    c.annota(*MONTE_RIONE, 2, None, None, giorno)             # il router di SOS Italia, con tanti salti
    c.annota(*VENETO, 2, None, None, giorno)                  # la radio di SOS-Italia senza nome
    c.annota(45.87, 8.74, 1, None, None, 20261121, via=VECCHIA)   # una camminata della squadra
    c.salva(subito=True)


def nodi_casa_alla_1_34():
    """Il database del nodo come sul gateway "casa": F161 si e' presentata l'ultima volta sul canale pubblico
    (channel 1, rispondendo a chi chiedeva chi e'), RSA1 sul canale della squadra (channel 0: il database lo omette),
    il router di SOS Italia sul suo canale, una radio senza nome."""
    return {
        T: dict(utente("ThinkNodeM1Fiorini", "F161", "THINKNODE_M1"), channel=1, position=in_posizione(T, 45.8215, 8.6725),
                lastHeard=int(time.time()) - 600),
        VECCHIA: dict(utente("Ripetitore CNSAS Varese", "RSA1", "RAK4631", "CLIENT_BASE"),
                      position=in_posizione(VECCHIA, 45.8234, 8.6731), lastHeard=int(time.time()) - 300),
        SOS: dict(utente("SOS Italia Veneto 51 Monte Rione", "Ve51", "RAK3401", "ROUTER"), channel=2,
                  position=in_posizione(SOS, *MONTE_RIONE), lastHeard=int(time.time()) - 3600),
        ANON: {"num": ANON, "position": in_posizione(ANON, *VENETO), "lastHeard": int(time.time()) - 7200},
    }


def test_al_primo_avvio_resta_solo_la_squadra(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    d = json.loads((tmp_path / "radio-squadra.json").read_text())
    d["radio"]["!19a8d207"] = ora - 300
    (tmp_path / "radio-squadra.json").write_text(json.dumps(d))
    p = crea(tmp_path, nodi=nodi_casa_alla_1_34())
    # resta solo RSA1, che il nodo ha sentito presentarsi sul canale della squadra. Escono il router di SOS Italia,
    # la radio senza nome e, per ora, anche F161: il nodo la ricorda sul canale pubblico, dove risponde chiunque
    assert p.squadra.numeri() == [VECCHIA] and p.squadra.canali_di(VECCHIA) == ["CNSAS-VA"]
    assert T not in p.squadra and SOS not in p.squadra and ANON not in p.squadra
    assert [r["id"] for r in p.istantanea()["radio_rete"]] == ["!19a8d207"]
    assert [u for u, _ in p.tak.posizioni] == ["!abcd0001", "!19a8d207"], "dal database del nodo, solo la squadra"
    assert p.istantanea()["radio"][0]["canale"] == "CNSAS-VA"
    # storico: su file esce il router di SOS Italia; la pagina vede solo RSA1
    assert sorted(p.storico.dati()["ripetitori"]) == ["!19a8d207"]
    assert list(p.storico_per_la_pagina()["ripetitori"]) == ["!19a8d207"]
    # copertura: escono i quadretti del router e della radio senza nome; restano casa (ricezioni dirette) e la
    # camminata (nessuna radio uscita ricorda di essere li')
    celle = {tuple(q[:2]) for q in p.copertura.dati()["celle"]}
    assert celle == {m.Copertura.quadretto(45.8215, 8.6725), m.Copertura.quadretto(45.87, 8.74)}
    assert ("Solo il canale della squadra: tolte 3 radio non sentite sul canale della squadra (Meshtastic 7e60, "
            "SOS Italia Veneto 51 Monte Rione, ThinkNodeM1Fiorini); dallo storico 1 ripetitori, dalla copertura 2 "
            "quadretti. Una radio della squadra rientra appena trasmette") in caplog.text
    # gia' su file: un riavvio non trova piu' niente da togliere
    d = json.loads((tmp_path / "radio-squadra.json").read_text())
    assert d == {"formato": 2, "radio": {"!19a8d207": [round(ora - 300), ["CNSAS-VA"]]}}
    assert "a42ce327" not in (tmp_path / "storico.json").read_text()
    assert len(json.loads((tmp_path / "copertura.json").read_text())["celle"]) == 2
    caplog.clear()
    p = crea(tmp_path, nodi=nodi_casa_alla_1_34())
    assert "Solo il canale della squadra" not in caplog.text

    # F161 trasmette sul canale della squadra: rientra, con la sua posizione sulla mappa TAK
    p._gestisci(con_segnale(posizione(T, 45.8215, 8.6725, canale=0), snr=10.25, rssi=-51))
    assert T in p.squadra and p.squadra.canali_di(T) == ["CNSAS-VA"]
    assert sorted(r["id"] for r in p.istantanea()["radio_rete"]) == ["!19a8d207", "!ae77c42c"]
    assert "!ae77c42c" in [u for u, _ in p.tak.posizioni]
    # le altre trasmettono sui loro canali: non rientrano
    p._gestisci(con_dati(SOS, m.PORTA_NODEINFO, utente("SOS Italia Veneto 51 Monte Rione", "Ve51"), canale=2))
    p._gestisci(con_segnale(posizione(ANON, *VENETO, canale=2), salti=5))
    p._gestisci(con_dati(T, m.PORTA_NODEINFO, utente("ThinkNodeM1Fiorini", "F161", "THINKNODE_M1"), canale=1))
    assert sorted(p.squadra.numeri()) == sorted([T, VECCHIA]) and p.squadra.canali_di(T) == ["CNSAS-VA"]
    assert sorted(r["id"] for r in p.istantanea()["radio_rete"]) == ["!19a8d207", "!ae77c42c"]
    assert {tuple(q[:2]) for q in p.copertura.dati()["celle"]} == {m.Copertura.quadretto(45.8215, 8.6725),
                                                                   m.Copertura.quadretto(45.87, 8.74)}


def test_un_quadretto_della_squadra_non_si_tocca(tmp_path):
    """La copertura non dice di chi e' un quadretto: dove c'e' anche una radio della squadra o il gateway, o dove il
    gateway ha sentito qualcuno direttamente, il quadretto resta."""
    ora = time.time()
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 1, "radio": {
        "!ae77c42c": ora - 600, "!a42ce327": ora - 3600, "!e5b96136": ora - 3600, "!435a7e60": ora - 3600}}))
    giorno = int(time.strftime("%Y%m%d"))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    c.annota(45.80, 8.60, 1, None, None, giorno)              # dove sta F161, tramite altre radio
    c.annota(*CASA, 2, None, None, giorno)                    # il quadretto del gateway, solo tramite altre radio
    c.annota(45.85, 8.79, 0, -8.0, -110, giorno)              # sentito direttamente
    c.annota(*MONTE_RIONE, 2, None, None, giorno)
    c.salva(subito=True)
    nodi = nodi_casa_alla_1_34()
    nodi[T].pop("channel")                                    # qui F161 si e' presentata sul canale della squadra
    nodi[T]["position"] = in_posizione(T, 45.80, 8.60)
    nodi[SOS]["position"] = in_posizione(SOS, 45.80, 8.6001)            # nel quadretto di F161
    nodi[LOMB] = dict(utente("SOS-Italia Monticello LC", "Lo56", "RAK4631", "ROUTER"), channel=3,
                      position=in_posizione(LOMB, *CASA), lastHeard=int(time.time()) - 3600)
    nodi[ANON] = dict(utente("SOS Brianza", "SB01"), channel=2, position=in_posizione(ANON, 45.85, 8.79),
                      lastHeard=int(time.time()) - 3600)
    p = crea(tmp_path, nodi=nodi)
    assert p.squadra.numeri() == [T], "escono tutte e tre: si sono presentate su SOS-Italia e SOS-Lomb"
    celle = {tuple(q[:2]) for q in p.copertura.dati()["celle"]}
    assert celle == {m.Copertura.quadretto(45.80, 8.60), m.Copertura.quadretto(*CASA),
                     m.Copertura.quadretto(45.85, 8.79), m.Copertura.quadretto(*MONTE_RIONE)}, \
        "F161 e il gateway proteggono i loro quadretti, una ricezione diretta resta, a Monte Rione non c'e' piu' nessuno"


def test_se_il_canale_della_squadra_cambia_nome_si_toglie_solo_dall_elenco(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 2, "radio": {
        "!19a8d207": [ora - 60, ["CNSAS-VARESE"]], "!ae77c42c": [ora - 60, ["CNSAS-VA"]]}}))
    (tmp_path / "storico.json").write_text(json.dumps({"formato": 1, "ponte": [], "ripetitori": {
        "!19a8d207": {"nome": "Ripetitore CNSAS Varese", "campioni": [[round(ora - 1800), 101, 4.2, 9.5, 1, 3]]}}}))
    c = m.Copertura(str(tmp_path / "copertura.json"))
    c.annota(45.87, 8.74, 0, 5.0, -90, 20261121)
    c.salva(subito=True)
    nodi = {VECCHIA: dict(utente("Ripetitore CNSAS Varese", "RSA1", "RAK4631", "CLIENT_BASE"),
                          position=in_posizione(VECCHIA, 45.87, 8.74))}
    p = crea(tmp_path, nodi=nodi)
    assert p.squadra.numeri() == [T], "il nome vecchio non c'e' piu' sul nodo: esce, e rientra quando trasmette"
    assert list(p.storico.dati()["ripetitori"]) == ["!19a8d207"] and len(p.copertura.dati()["celle"]) == 1
    assert p.storico_per_la_pagina()["ripetitori"] == {}, "sulla pagina solo la squadra"
    assert "dallo storico" not in caplog.text
    p._gestisci(con_dati(VECCHIA, m.PORTA_NODEINFO, utente("Ripetitore CNSAS Varese", "RSA1"), canale=0))
    assert p.squadra.canali_di(VECCHIA) == ["CNSAS-VA"]
    assert list(p.storico_per_la_pagina()["ripetitori"]) == ["!19a8d207"], "rientrato, si rivede il suo andamento"


def test_senza_canali_letti_non_si_toglie_niente(tmp_path):
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    p = m.Ponte(m.Config(tak_host="takserver.prova"), TakFinto(), None)
    p.squadra = m.RadioSquadra(str(tmp_path / "radio-squadra.json"))
    nodo = NodoLocale([canale(0, D)])
    p.collega(SimpleNamespace(localNode=nodo, myInfo=SimpleNamespace(my_node_num=MIO),
                              nodesByNum=nodi_casa_alla_1_34()))
    assert p.canali_ok == set() and sorted(p.squadra.radio) == sorted([T, SOS, ANON]), "il file non si tocca"
    assert p.squadra.numeri() == [] and p.istantanea()["radio_rete"] == [], "ma nessuna conta"


def test_registro_della_squadra_nel_formato_nuovo(tmp_path):
    f = tmp_path / "radio-squadra.json"
    r = m.RadioSquadra(str(f))
    ora = time.time()
    r.segna(T, ora - 10, "CNSAS-VA")
    r.segna(T, ora - 100)                       # piu' vecchio e senza canale: non cambia niente
    r.segna(SOS, ora - 5)                       # senza canale: ricordata, ma non conta
    assert r.radio[T] == ora - 10 and r.canali == {T: ["CNSAS-VA"], SOS: []}
    assert T in r and SOS not in r and r.numeri() == [T]
    r.segna(SOS, ora - 50, "CNSAS-VA")          # piu' vecchio, ma ora si sa un canale
    r.segna(SOS, ora - 1, "SOS-Italia")         # con 'canali = privati' anche un altro
    r.segna(SOS, ora - 1, "CNSAS-VA")
    assert r.radio[SOS] == ora - 1 and r.canali_di(SOS) == ["CNSAS-VA", "SOS-Italia"] and SOS in r
    r.salva(subito=True)
    d = json.loads(f.read_text())
    assert d == {"formato": 2, "radio": {"!ae77c42c": [round(ora - 10), ["CNSAS-VA"]],
                                         "!a42ce327": [round(ora - 1), ["CNSAS-VA", "SOS-Italia"]]}}
    d["radio"]["!0000000a"] = [ora, "CNSAS-VA"]      # la forma provata prima della 1.35.0: non si legge
    d["radio"]["!0000000b"] = ora                    # formato 1 dentro il 2
    d["radio"]["!0000000c"] = [ora, []]              # canali non noti
    d["radio"]["!0000000d"] = [ora, []]
    d["radio"]["!0000000e"] = [ora, []]
    d["radio"]["!0000000f"] = [ora, ["SOS-Lomb"]]    # sentita solo su un canale che ora non si inoltra
    d["radio"]["!00000010"] = [ora, ["x" * 41]]      # nome impossibile
    f.write_text(json.dumps(d))
    letto = m.RadioSquadra(str(f))
    assert sorted(letto.radio) == sorted([T, SOS, 0x0C, 0x0D, 0x0E, 0x0F]) and 0x0C not in letto
    dal_nodo = {0x0C: "SOS-Italia", 0x0D: "MediumFast", 0x0E: "CNSAS-VA"}
    tolte = letto.filtra({"CNSAS-VA"}, dal_nodo.get)
    assert tolte == {0x0C: ["SOS-Italia"], 0x0D: ["MediumFast"], 0x0F: ["SOS-Lomb"]}
    assert sorted(letto.radio) == sorted([T, SOS, 0x0E]) and letto.canali_di(0x0E) == ["CNSAS-VA"]
    letto.radio[0x11], letto.canali[0x11] = ora, []
    assert letto.filtra({"CNSAS-VA"}, lambda n: None) == {0x11: []}, "non si sa: esce"


# ---- il server che converte per un gateway ----

def descrizione(canali_ok, modo=None):
    d = {"num": MIO, "preset": "MEDIUM_FAST", "salti": 3,
         "canali": [[0, "CNSAS-VA", True], [1, "MediumFast", False], [2, "SOS-Italia", True], [3, "SOS-Lomb", True]],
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
    d = m.descrizione_del_nodo(p, nodo_casa())
    assert d["modo_canali"] == "squadra" and d["canali_ok"] == [0]
    assert channel_pb2.Channel.Role.Name(nodo_casa().localNode.channels[2].role) == "SECONDARY"
    assert oggi(p) > 20261215
