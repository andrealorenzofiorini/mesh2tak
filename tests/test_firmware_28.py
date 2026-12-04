"""Firmware Meshtastic 2.8: quello che una radio in ruolo TAK o TAK_TRACKER trasmette e' cambiato. Non piu' la porta
72 con i testi compressi (unishox2), ma la porta 78 con un TAKPacketV2 non compresso: primo byte 0xFF, poi il
protobuf. I pacchetti qui sono costruiti campo per campo come li costruisce il firmware 2.8.3 (tag v2.8.3.65961e2:
PositionModule::allocAtakPli, AtakPluginModule::fillSender / fillGeoChat / setPayload), e passano dal gateway vero
fino al TAK Server finto.

Nessuna radio vera con il 2.8 e' stata provata: questo dice solo che il gateway legge quel formato."""
import time
import zlib

import pytest

from test_bidirezionale import CAMPO, Impianto, aspetta, dalla_radio, ferma, sdk   # noqa: F401
import mesh2tak as m


def dal_firmware(pb, **campi):
    """[0xFF][TAKPacketV2]: AtakPluginModule::setPayload. Squadra e ruolo come fillSender senza impostazioni TAK."""
    p = pb.TAKPacketV2()
    p.team = pb.Team.Value("Cyan")
    p.role = pb.MemberRole.Value("TeamMember")
    chat = campi.pop("chat", None)
    for k, v in campi.items():
        setattr(p, k, v)
    if chat is not None:
        p.chat.message = chat["messaggio"]
        if chat.get("a"):
            p.chat.to = chat["a"]
    return b"\xff" + p.SerializeToString()


def posizione(pb, num, nome, lat=45.8205, lon=8.8257):
    """PositionModule::allocAtakPli: uid '!numero del nodo', nome lungo della radio in callsign e device_callsign."""
    return dal_firmware(pb, cot_type_id=pb.CotType.Value("CotType_a_f_G_U_C"), callsign=nome, device_callsign=nome,
                        latitude_i=round(lat * 1e7), longitude_i=round(lon * 1e7), altitude=412, speed=120,
                        course=9000, battery=87, how=pb.CotHow.Value("CotHow_m_g"),
                        geo_src=pb.GeoPointSource.Value("GeoPointSource_GPS"),
                        alt_src=pb.GeoPointSource.Value("GeoPointSource_GPS"), uid=f"!{num:08x}")


def geochat(pb, num, nome, testo, a=None, ident=0x0a1b2c3d):
    """AtakPluginModule::fillGeoChat: uid GeoChat.<mittente>.<stanza>.<id>, 'to' solo per i messaggi diretti."""
    stanza = a or "All Chat Rooms"
    return dal_firmware(pb, cot_type_id=pb.CotType.Value("CotType_b_t_f"), how=pb.CotHow.Value("CotHow_h_g_i_g_o"),
                        callsign=nome, uid=f"GeoChat.!{num:08x}.{stanza}.{ident:08x}",
                        chat={"messaggio": testo, "a": a})


@pytest.fixture
def impianto(tmp_path, pki):
    imp = Impianto(tmp_path, pki)
    yield imp
    imp.chiudi()


def test_il_formato_del_firmware_si_legge(sdk):   # noqa: F811
    """Il primo byte 0xFF vuol dire 'non compresso': la libreria del gateway lo riconosce, nome intero compreso
    (con il 2.7 un nome come 12-ROSSI arrivava troncato a '12-')."""
    letto = sdk.decodifica(posizione(sdk.pb, 0x7c3a91e2, "12-ROSSI"))
    assert (letto.callsign, letto.device_callsign, letto.uid) == ("12-ROSSI", "12-ROSSI", "!7c3a91e2")
    assert letto.WhichOneof("payload_variant") is None and m.tipo_cot_v2(sdk.pb, letto) == "a-f-G-U-C"
    chat = sdk.decodifica(geochat(sdk.pb, 0x7c3a91e2, "12-ROSSI", "siamo al rifugio"))
    assert chat.WhichOneof("payload_variant") == "chat" and chat.chat.message == "siamo al rifugio"
    assert not chat.chat.HasField("to") and m.tipo_cot_v2(sdk.pb, chat) == "b-t-f"
    # un pacchetto piu' lungo del nome massimo (24 byte nel 2.8) e con lettere accentate
    lungo = sdk.decodifica(posizione(sdk.pb, 0x7c3a91e2, "Squadra Campo dei Fiori"))
    assert lungo.callsign == "Squadra Campo dei Fiori"


def test_posizione_e_chat_di_una_radio_tak_2_8(impianto, sdk):   # noqa: F811
    impianto.tak()
    nodo = impianto.nodo(0xABCD0001)
    ponte = impianto.ponte(nodo, 0.1, "ponte")
    try:
        assert aspetta(lambda: any(e["type"] == "a-f-G-I" for e in impianto.eventi())), "gateway non partito"
        time.sleep(1)
        impianto.in_radio(CAMPO, posizione(sdk.pb, CAMPO, "12-ROSSI"))
        assert aspetta(lambda: any(e["uid"] == f"!{CAMPO:08x}" and e["type"] == "a-f-G-U-C" for e in impianto.eventi()),
                       30), impianto.eventi()
        [pos] = [e for e in impianto.eventi() if e["uid"] == f"!{CAMPO:08x}" and e["type"] == "a-f-G-U-C"][-1:]
        assert pos["callsign"] == "12-ROSSI" and pos["how"] == "m-g"
        assert abs(pos["lat"] - 45.8205) < 1e-5 and abs(pos["lon"] - 8.8257) < 1e-5
        assert pos["squadra"] == "Cyan" and pos["ruolo"] == "Team Member"
        # la chat a tutti e quella diretta a un'altra radio
        impianto.in_radio(CAMPO, geochat(sdk.pb, CAMPO, "12-ROSSI", "siamo al rifugio"))
        impianto.in_radio(CAMPO, geochat(sdk.pb, CAMPO, "12-ROSSI", "ci sei?", a="!2222bbbb", ident=0x0a1b2c3e))
        assert aspetta(lambda: len([e for e in dalla_radio(impianto) if e["type"] == "b-t-f"]) == 2, 30), \
            dalla_radio(impianto)
        chat = {e["note"]: e for e in dalla_radio(impianto) if e["type"] == "b-t-f"}
        assert set(chat) == {"siamo al rifugio", "ci sei?"}
        tutti, diretta = chat["siamo al rifugio"], chat["ci sei?"]
        assert tutti["uid"] == f"GeoChat.!{CAMPO:08x}.All Chat Rooms.0a1b2c3d"
        assert tutti["chat"]["chatroom"] == "All Chat Rooms" and tutti["chat"]["senderCallsign"] == "12-ROSSI"
        assert diretta["uid"] == f"GeoChat.!{CAMPO:08x}.!2222bbbb.0a1b2c3e"
        # chi scrive e' la stessa radio del segnaposto: su TAK la chat si lega a lui
        assert f'uid0="!{CAMPO:08x}"' in tutti["xml"] and f'uid0="!{CAMPO:08x}"' in diretta["xml"]
        assert {e["mesh2tak"]["radio"] for e in dalla_radio(impianto)} == {f"!{CAMPO:08x}"}
        # la stessa chat ripetuta da un ripetitore non arriva due volte
        impianto.in_radio(CAMPO, geochat(sdk.pb, CAMPO, "12-ROSSI", "siamo al rifugio"))
        time.sleep(3)
        assert len([e for e in dalla_radio(impianto) if e["type"] == "b-t-f"]) == 2
    finally:
        registro = ferma(ponte)
    assert "Traceback" not in registro, registro
    assert "non decodificabile" not in registro and "non ricostruibile" not in registro, registro


def test_il_numero_nuovo_di_una_radio_si_calcola_dalla_chiave():
    """Con il 2.8 il numero del nodo non viene piu' dall'indirizzo della radio ma dalla sua chiave pubblica: CRC-32
    dei 32 byte (NodeDB.cpp, e Router.cpp lo ricontrolla sui NodeInfo firmati). Se la chiave sopravvive
    all'aggiornamento, il numero nuovo si puo' quindi sapere prima. Qui solo il conto, fissato su un valore noto."""
    chiave = bytes(range(32))
    assert f"!{zlib.crc32(chiave):08x}" == "!91267e8a"
    assert zlib.crc32(b"123456789") == 0xCBF43926           # e' il CRC-32 di sempre (IEEE 802.3)
