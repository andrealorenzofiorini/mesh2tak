"""Pacchetti TAK vecchio formato (porta 72) come li trasmette davvero una radio con firmware 2.7 (dalla 1.25.0).

Una radio in ruolo TAK o TAK_TRACKER comprime nome, identificativo e testo della chat (unishox2) e il nodo del
gateway non li decomprime: prima della 1.25.0 il gateway buttava questi pacchetti, perche' i byte compressi non
sono testo valido. I testi compressi di queste prove vengono dal codice C del firmware (tests/dati/unishox2.json,
lo scrive una volta il banco di prova descritto li' dentro)."""
import json
import os
import xml.etree.ElementTree as ET

import pytest

import mesh2tak as m
from test_ponte_logica import A, B, MIO, giri, pacchetto, ponte, sdk  # noqa: F401
from meshtastic.protobuf import atak_pb2 as atak_v1, mesh_pb2

DATI = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dati", "unishox2.json"),
                      encoding="utf-8"))
COMPRESSI = {v["testo"]: bytes.fromhex(v["compresso"]) for v in DATI["testi"]}
VARESE = dict(latitude_i=458200000, longitude_i=88300000, altitude=900)


def tak_v1(callsign, dispositivo, compresso=True, chat=None, squadra=atak_v1.Team.Cyan,
           ruolo=atak_v1.MemberRole.TeamMember, **pli):
    """Un TAKPacket vecchio formato come viaggia in radio: con 'compresso' i testi sono quelli del firmware."""
    def t(testo):
        return COMPRESSI[testo] if compresso else testo.encode("utf-8")
    p = m.classe_tak_v1()(is_compressed=compresso)
    p.contact.callsign, p.contact.device_callsign = t(callsign), t(dispositivo)
    p.group.team, p.group.role = squadra, ruolo
    if chat is not None:
        p.chat.message = t(chat)
    else:
        p.status.battery = 77
        for k, v in dict(VARESE, **pli).items():
            setattr(p.pli, k, v)
    return p.SerializeToString()


def eventi(p):
    return [(uid, ET.fromstring(xml)) for uid, xml in p.tak.posizioni]


# ---- la decompressione, confrontata con il firmware ----

def test_decomprime_come_il_firmware():
    interi = 0
    for v in DATI["testi"]:
        voluto = v["testo"].encode("utf-8") if v["intero"] else bytes.fromhex(v["decompresso"])
        assert m.decomprimi_unishox2(bytes.fromhex(v["compresso"]), 119).split(b"\0", 1)[0] == voluto, v["testo"]
        interi += v["intero"]
    assert interi > 100 and len(DATI["testi"]) > 150


def test_dati_rovinati_come_il_firmware_e_mai_un_errore():
    for ingresso, uscita in DATI["rovinati"]:
        assert m.decomprimi_unishox2(bytes.fromhex(ingresso), 119).split(b"\0", 1)[0] == bytes.fromhex(uscita), ingresso
    assert len(DATI["rovinati"]) > 100
    assert m.decomprimi_unishox2(b"") == b"" and m.decomprimi_unishox2(b"\xff" * 300, 50) is not None
    assert len(m.decomprimi_unishox2(COMPRESSI["x" * 100], 10)) == 10          # il limite vale


def test_i_testi_compressi_non_sono_testo_valido():
    """Il motivo del difetto: la classe della libreria rifiuta il pacchetto intero."""
    carico = tak_v1("Gateway CNSAS Varese", "ANDROID-1a2b3c4d5e6f7a8b")
    with pytest.raises(Exception):
        atak_v1.TAKPacket.FromString(carico)
    assert m.classe_tak_v1().FromString(carico).contact.callsign == COMPRESSI["Gateway CNSAS Varese"]


# ---- dalla radio al TAK Server ----

def test_posizione_compressa_di_un_app_con_il_suo_identificativo(ponte):
    """ATAK con il plugin Meshtastic: l'identificativo e' quello del telefono, lo stesso che usa via internet."""
    p = ponte()
    p._gestisci(pacchetto(B, 72, tak_v1("Rifugio Campo dei Fiori", "ANDROID-1a2b3c4d5e6f7a8b")))
    (uid, ev), = eventi(p)
    assert uid == "ANDROID-1a2b3c4d5e6f7a8b" and ev.get("uid") == uid
    assert ev.find("detail/contact").get("callsign") == "Rifugio Campo dei Fiori"
    assert ev.find("detail/contact").get("endpoint")           # una persona, non una radio
    assert ev.find("detail/__group").get("name") == "Cyan"       # quella del pacchetto
    assert ev.find("detail/status").get("battery") == "77"
    assert abs(float(ev.find("point").get("lat")) - 45.82) < 1e-6
    assert p.contatori["tak_v1_decompressi"] == 1 and not p.contatori["scartate_tak_illeggibile"]


def test_posizione_compressa_di_icaro_esce_con_l_identificativo_della_radio(ponte):
    """ICARO mette il nominativo anche nel secondo campo: la persona e' la radio, !xxxxxxxx, che e' anche
    l'identificativo con cui l'app si presenta al TAK Server."""
    p = ponte()
    p._gestisci(pacchetto(A, 72, tak_v1("Tracker Zaino 3", "Tracker Zaino 3")))      # A e' in ruolo TAK
    (uid, ev), = eventi(p)
    assert uid == f"!{A:08x}"
    assert ev.find("detail/contact").get("callsign") == "Tracker Zaino 3"
    assert ev.find("detail/contact").get("endpoint") and ev.find("detail/__group").get("name") == "Cyan"


def test_nominativo_tagliato_dal_firmware_vale_il_nome_della_radio(ponte):
    """Il firmware 2.7 spedisce "07-BIANCHI" compresso solo fino al primo byte a zero: arriva "07-"."""
    assert m.testo_tak_v1(COMPRESSI["07-BIANCHI"], True) == "07-"
    p = ponte()
    p._gestisci(pacchetto(A, 72, tak_v1("07-BIANCHI", "07-BIANCHI")))      # il nome lungo di A e' 07-BIANCHI
    (uid, ev), = eventi(p)
    assert uid == f"!{A:08x}" and ev.find("detail/contact").get("callsign") == "07-BIANCHI"
    assert p.contatori["tak_v1_nome_dalla_radio"] == 1


def test_tracker_del_firmware_resta_una_radio(ponte):
    p = ponte()
    p.iface.nodesByNum[B]["user"]["role"] = "TAK_TRACKER"
    p._gestisci(pacchetto(B, 72, tak_v1("Gateway CNSAS Varese", "Gateway CNSAS Varese")))
    (uid, ev), = eventi(p)
    assert uid == f"!{B:08x}" and ev.find("detail/__mesh2tak") is not None
    assert not ev.find("detail/contact").get("endpoint")


def test_radio_dal_ruolo_non_ancora_noto(ponte):
    """In ruolo TAK la radio manda il suo nome una volta al giorno: il gateway non deve aspettarlo."""
    p = ponte()
    nuova = 0x3333CCCC
    p._gestisci(pacchetto(nuova, 72, tak_v1("Rifugio Campo dei Fiori", "ANDROID-1a2b3c4d5e6f7a8b")))
    p._gestisci(pacchetto(nuova + 1, 72, tak_v1("Tracker Zaino 3", "Tracker Zaino 3")))
    uid = [u for u, _ in eventi(p)]
    assert uid == ["ANDROID-1a2b3c4d5e6f7a8b", f"!{nuova + 1:08x}"]


def test_chat_compressa_arriva_al_server(ponte):
    p = ponte()
    p._gestisci(pacchetto(B, 72, tak_v1("Rifugio Campo dei Fiori", "ANDROID-9|msg1", chat="Arrivati al rifugio")))
    p._gestisci(pacchetto(A, 72, tak_v1("Tracker Zaino 3", "Tracker Zaino 3", chat="Sono al rifugio, tutto ok")))
    giri(p)
    a, b = p.tak.una_volta
    assert a.get("uid") == "GeoChat.ANDROID-9.All Chat Rooms.msg1"
    assert a.find("detail/remarks").text == "Arrivati al rifugio"
    assert a.find("detail/__chat").get("senderCallsign") == "Rifugio Campo dei Fiori"
    assert b.get("uid").startswith(f"GeoChat.!{A:08x}.All Chat Rooms.")       # senza identificativo suo: la radio
    assert b.find("detail/remarks").text == "Sono al rifugio, tutto ok"
    assert p.contatori["chat_v1_decompresse"] == 2


def test_non_compresso_come_prima(ponte):
    """Un nodo in ruolo TAK darebbe al gateway anche la copia decompressa: stesso risultato, un solo segnaposto."""
    p = ponte()
    p._gestisci(pacchetto(B, 72, tak_v1("Rifugio Campo dei Fiori", "ANDROID-1a2b3c4d5e6f7a8b")))
    p._gestisci(pacchetto(B, 72, tak_v1("Rifugio Campo dei Fiori", "ANDROID-1a2b3c4d5e6f7a8b", compresso=False)))
    assert {u for u, _ in eventi(p)} == {"ANDROID-1a2b3c4d5e6f7a8b"}
    p._gestisci(pacchetto(B, 72, b"\xff\xff\xff"))                      # un pacchetto rovinato non rompe niente
    assert p.contatori["scartate_tak_illeggibile"] == 1


# ---- la posizione normale (porta 3) delle radio abbinate a un'app ----

def posizione(da, lat=45.83, lon=8.84):
    pos = mesh_pb2.Position(latitude_i=int(lat * 1e7), longitude_i=int(lon * 1e7), altitude=800, precision_bits=32)
    d = pacchetto(da, 3, pos.SerializeToString())
    d["decoded"]["position"] = {"latitudeI": pos.latitude_i, "longitudeI": pos.longitude_i, "altitude": 800,
                                "precisionBits": 32}
    return d


def test_porta_3_di_una_radio_in_ruolo_tak_senza_pacchetti_tak(ponte):
    """ICARO con i pacchetti TAK spenti manda solo la posizione normale: prima la radio in ruolo TAK spariva."""
    p = ponte()
    p._gestisci(posizione(A))
    (uid, ev), = eventi(p)
    assert uid == f"!{A:08x}" and not p.contatori["scartate_doppione_tak"]


def test_porta_3_scartata_finche_arrivano_i_pacchetti_tak(ponte):
    p = ponte()
    p._gestisci(pacchetto(A, 72, tak_v1("Rifugio Campo dei Fiori", "ANDROID-1a2b3c4d5e6f7a8b")))
    p._gestisci(posizione(A))
    assert [u for u, _ in eventi(p)] == ["ANDROID-1a2b3c4d5e6f7a8b"] and p.contatori["scartate_doppione_tak"] == 1
    p._ultimo_tak[A] -= p.TAK_RECENTE_S + 1          # l'app tace da piu' di dieci minuti: torna a valere la radio
    p._gestisci(posizione(A))
    assert [u for u, _ in eventi(p)][-1] == f"!{A:08x}"


def test_radio_di_chi_e_collegato_via_internet_non_si_ripete(ponte):
    """L'app ICARO si presenta al TAK Server con l'identificativo della sua radio: finche' e' collegata, la copia
    arrivata dalla radio (pacchetto TAK o posizione normale) non va al TAK Server."""
    p = ponte()
    diretto = (f'<event version="2.0" uid="!{A:08x}" type="a-f-G-U-C" how="m-g" time="2026-12-01T10:00:00Z" '
               'start="2026-12-01T10:00:00Z" stale="2036-12-01T10:02:00Z"><point lat="45.8" lon="8.8" hae="400" '
               'ce="10" le="10"/><detail><contact callsign="07-BIANCHI" endpoint="*:-1:stcp"/>'
               '<__group name="Cyan" role="Team Member"/><takv platform="ICARO" version="0.1" device="iPhone" '
               'os="iOS"/></detail></event>').encode()
    p._dal_tak(diretto)
    p._gestisci(posizione(A))
    p._gestisci(pacchetto(A, 72, tak_v1("Tracker Zaino 3", "Tracker Zaino 3")))
    assert eventi(p) == [] and p.contatori["scartate_collegate_via_internet"] == 2
    p._gestisci(posizione(B))                      # le altre radio non c'entrano
    assert [u for u, _ in eventi(p)] == [f"!{B:08x}"]
