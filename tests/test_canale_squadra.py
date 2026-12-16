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

T = 0xAE77C42C          # F161, ThinkNode M1 della squadra
SOS = 0xA42CE327        # SOS Italia Veneto 51 Monte Rione (router, si presenta su SOS-Italia)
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
    assert SOS not in p.squadra and T in p.squadra and p.squadra.canale[T] == "CNSAS-VA"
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
    assert SOS in p.squadra and p.squadra.canale[SOS] == "SOS-Italia"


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
    return {
        T: dict(utente("ThinkNodeM1Fiorini", "F161", "THINKNODE_M1"), position=in_posizione(T, 45.8215, 8.6725),
                lastHeard=int(time.time()) - 600),
        SOS: dict(utente("SOS Italia Veneto 51 Monte Rione", "Ve51", "RAK3401", "ROUTER"), channel=2,
                  position=in_posizione(SOS, *MONTE_RIONE), lastHeard=int(time.time()) - 3600),
        ANON: {"num": ANON, "position": in_posizione(ANON, *VENETO), "lastHeard": int(time.time()) - 7200},
    }


def test_al_primo_avvio_esce_quello_degli_altri_canali(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    p = crea(tmp_path, nodi=nodi_casa_alla_1_34())
    # elenco della squadra: F161 resta (si e' presentata su CNSAS-VA), le altre due escono
    assert p.squadra.numeri() == [T] and p.squadra.canale == {T: "CNSAS-VA"}
    assert [r["id"] for r in p.istantanea()["radio_rete"]] == ["!ae77c42c"]
    assert [u for u, _ in p.tak.posizioni] == ["!abcd0001", "!ae77c42c"], "dal database del nodo, solo la squadra"
    # storico: via il router di SOS Italia, resta il ripetitore della squadra
    assert sorted(p.storico.dati()["ripetitori"]) == ["!19a8d207"]
    # copertura: via i quadretti dove stavano le radio di SOS-Italia, restano casa e la camminata
    celle = {tuple(q[:2]) for q in p.copertura.dati()["celle"]}
    assert celle == {m.Copertura.quadretto(45.8215, 8.6725), m.Copertura.quadretto(45.87, 8.74)}
    assert ("Solo il canale della squadra: tolte 2 radio sentite su altri canali o senza un canale noto "
            "(Meshtastic 7e60, SOS Italia Veneto 51 Monte Rione); dallo storico 1 ripetitori, dalla copertura "
            "2 quadretti") in caplog.text
    # gia' su file, nel formato nuovo: un riavvio non trova piu' niente da togliere
    d = json.loads((tmp_path / "radio-squadra.json").read_text())
    assert d["formato"] == 2 and d["radio"] == {"!ae77c42c": [round(ora - 600), "CNSAS-VA"]}
    assert "a42ce327" not in (tmp_path / "storico.json").read_text()
    assert len(json.loads((tmp_path / "copertura.json").read_text())["celle"]) == 2
    caplog.clear()
    crea(tmp_path, nodi=nodi_casa_alla_1_34())
    assert "Solo il canale della squadra" not in caplog.text


def test_un_quadretto_della_squadra_non_si_tocca(tmp_path):
    """La copertura non dice di chi e' un quadretto: dove c'e' anche una radio che resta (o il gateway), resta."""
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    nodi = nodi_casa_alla_1_34()
    nodi[ANON]["position"] = in_posizione(ANON, 45.8215, 8.6726)       # accanto a F161, nello stesso quadretto
    nodi[SOS]["position"] = in_posizione(SOS, *CASA)                     # nel quadretto del gateway
    c = m.Copertura(str(tmp_path / "copertura.json"))
    c.annota(*CASA, 0, 9.0, -60, int(time.strftime("%Y%m%d")))
    c.salva(subito=True)
    p = crea(tmp_path, nodi=nodi)
    assert p.squadra.numeri() == [T]
    celle = {tuple(q[:2]) for q in p.copertura.dati()["celle"]}
    assert m.Copertura.quadretto(45.8215, 8.6725) in celle and m.Copertura.quadretto(*CASA) in celle
    assert m.Copertura.quadretto(*MONTE_RIONE) in celle, "nessuna radio uscita ricorda di essere li'"


def test_se_il_canale_della_squadra_cambia_nome_si_toglie_solo_dall_elenco(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="mesh2tak")
    ora = time.time()
    (tmp_path / "radio-squadra.json").write_text(json.dumps({"formato": 2, "radio": {
        "!19a8d207": [ora - 60, "CNSAS-VARESE"], "!ae77c42c": [ora - 60, "CNSAS-VA"]}}))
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
    assert "dallo storico" not in caplog.text
    p._gestisci(con_dati(VECCHIA, m.PORTA_NODEINFO, utente("Ripetitore CNSAS Varese", "RSA1"), canale=0))
    assert p.squadra.canale[VECCHIA] == "CNSAS-VA"


def test_senza_canali_letti_non_si_toglie_niente(tmp_path):
    ora = time.time()
    file_della_1_34(tmp_path, ora)
    p = m.Ponte(m.Config(tak_host="takserver.prova"), TakFinto(), None)
    p.squadra = m.RadioSquadra(str(tmp_path / "radio-squadra.json"))
    nodo = NodoLocale([canale(0, D)])
    p.collega(SimpleNamespace(localNode=nodo, myInfo=SimpleNamespace(my_node_num=MIO),
                              nodesByNum=nodi_casa_alla_1_34()))
    assert p.canali_ok == set() and sorted(p.squadra.numeri()) == sorted([T, SOS, ANON])


def test_registro_della_squadra_nel_formato_nuovo(tmp_path):
    f = tmp_path / "radio-squadra.json"
    r = m.RadioSquadra(str(f))
    ora = time.time()
    r.segna(T, ora - 10, "CNSAS-VA")
    r.segna(T, ora - 100)                       # piu' vecchio e senza canale: non cambia niente
    r.segna(SOS, ora - 5)                       # senza canale: si decide dopo (filtra)
    assert r.radio[T] == ora - 10 and r.canale == {T: "CNSAS-VA", SOS: None}
    r.segna(SOS, ora - 50, "CNSAS-VA")          # piu' vecchio, ma ora si sa il canale
    assert r.radio[SOS] == ora - 5 and r.canale[SOS] == "CNSAS-VA"
    r.salva(subito=True)
    d = json.loads(f.read_text())
    assert d == {"formato": 2, "radio": {"!ae77c42c": [round(ora - 10), "CNSAS-VA"],
                                         "!a42ce327": [round(ora - 5), "CNSAS-VA"]}}
    d["radio"]["!0000000a"] = [ora, 7]               # canale non valido
    d["radio"]["!0000000b"] = ora                    # formato 1 dentro il 2
    d["radio"]["!0000000c"] = [ora, None]            # canale non noto: si legge
    f.write_text(json.dumps(d))
    letto = m.RadioSquadra(str(f))
    assert sorted(letto.radio) == sorted([T, SOS, 0x0C]) and letto.canale[0x0C] is None
    tolte = letto.filtra({"CNSAS-VA"}, lambda n: "SOS-Italia" if n == 0x0C else None)
    assert tolte == {0x0C: "SOS-Italia"} and sorted(letto.radio) == sorted([T, SOS])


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
