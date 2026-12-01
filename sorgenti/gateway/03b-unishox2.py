# --------------------------------------------------------------------------
# Testi compressi dei pacchetti TAK vecchio formato (porta 72, firmware 2.7), dalla 1.25.0
# --------------------------------------------------------------------------
#
# Con il firmware 2.7 una radio in ruolo TAK o TAK_TRACKER comprime nome, identificativo e testo della chat prima
# di trasmettere (unishox2). Li decomprime solo un nodo che ha lo stesso ruolo: quello del gateway e' CLIENT o
# CLIENT_MUTE e passa i pacchetti cosi' come sono arrivati, quindi si decomprime qui.
#
# Solo la decompressione, con le tabelle di serie (USX_PSET_DFLT), tradotta riga per riga da
# src/mesh/compression/unishox2.cpp del firmware Meshtastic 2.7.26, che viene da Unishox2 di Siara Logics:
#   Copyright (C) 2020 Siara Logics (cc), autori Arundale Ramanathan e James Z. M. Gao.
#   Licensed under the Apache License, Version 2.0: http://www.apache.org/licenses/LICENSE-2.0
# Le prove confrontano questa traduzione con testi compressi dal codice C del firmware (tests/dati/unishox2.json).

class _Usx:
    ALPHA, SYM, NUM, DICT, DELTA = 0, 1, 2, 3, 4
    HCODES = (0x00, 0x40, 0x80, 0xC0, 0xE0)
    HCODE_LENS = (2, 2, 2, 3, 3)
    FREQ_SEQ = ('": "', '": ', "</", '="', '":"', "://")
    TEMPLATES = ("tfff-of-tfTtf:rf:rf.fffZ", "tfff-of-tf", "(fff) fff-ffff", "tf:rf:rf")
    SETS = (
        (0, 32, 101, 116, 97, 111, 105, 110, 115, 114, 108, 99, 100, 104,
         117, 112, 109, 98, 103, 119, 102, 121, 118, 107, 113, 106, 120, 122),
        (34, 123, 125, 95, 60, 62, 58, 10, 0, 91, 93, 92, 59, 39,
         9, 64, 42, 38, 63, 33, 94, 124, 13, 126, 96, 0, 0, 0),
        (0, 44, 46, 48, 49, 57, 50, 53, 45, 47, 51, 52, 54, 55,
         56, 40, 41, 32, 61, 43, 36, 37, 35, 0, 0, 0, 0, 0))
    VSECTIONS = (0x7F, 0xBF, 0xDF, 0xEF, 0xFF)
    VSECTION_POS = (0, 4, 8, 12, 20)
    VSECTION_MASK = (0x7F, 0x3F, 0x1F, 0x0F, 0x0F)
    VSECTION_SHIFT = (5, 4, 3, 1, 0)
    VCODE_LOOKUP = (
        (1 << 5) + 0, (1 << 5) + 0, (2 << 5) + 1, (2 << 5) + 2,
        (3 << 5) + 3, (3 << 5) + 4, (3 << 5) + 5, (3 << 5) + 6,
        (3 << 5) + 7, (3 << 5) + 7, (4 << 5) + 8, (4 << 5) + 9,
        (5 << 5) + 10, (5 << 5) + 10, (5 << 5) + 11, (5 << 5) + 11,
        (5 << 5) + 12, (5 << 5) + 12, (6 << 5) + 13, (6 << 5) + 14, (6 << 5) + 15, (6 << 5) + 15,
        (6 << 5) + 16, (6 << 5) + 16,
        (6 << 5) + 17, (6 << 5) + 17, (7 << 5) + 18, (7 << 5) + 19, (7 << 5) + 20, (7 << 5) + 21,
        (7 << 5) + 22, (7 << 5) + 23, (7 << 5) + 24, (7 << 5) + 25, (7 << 5) + 26, (7 << 5) + 27)
    LEN_MASKS = (0x80, 0xC0, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE, 0xFF)
    COUNT_BIT_LENS = (2, 4, 7, 11, 16)
    COUNT_ADDER = (4, 20, 148, 2196, 67732)
    UNI_BIT_LEN = (6, 12, 14, 16, 21)
    UNI_ADDER = (0, 64, 4160, 20544, 86080)
    NICE_LEN = 5
    FINE = 99


class _Pieno(Exception):
    """Il testo decompresso supera il limite: ci si ferma, tenendo quello che c'e'."""


def decomprimi_unishox2(dati: bytes, limite: int = 512) -> bytes:
    """I byte del testo originale. Come nel firmware: dati rovinati o troncati danno il testo letto fino a li',
    mai un errore. 'limite' e' la lunghezza massima del risultato (nel firmware il campo e' di 120 o 200 byte)."""
    u = _Usx
    ingresso = bytes(dati)
    n_bit = len(ingresso) << 3
    esce = bytearray()
    pos = [1]                    # il primo bit e' il "bit magico": si salta

    def metti(c: int) -> None:
        if len(esce) >= limite:
            raise _Pieno()
        esce.append(c & 0xFF)

    def metti_tutti(pezzo: bytes) -> None:
        for c in pezzo:
            metti(c)

    def bit(i: int) -> int:
        return ingresso[i >> 3] & (0x80 >> (i & 7))

    def otto_bit(i: int) -> int:
        resto, k = i & 7, i >> 3
        codice = (ingresso[k] << resto) & 0xFF
        k += 1
        if k < len(ingresso):
            codice |= ingresso[k] >> (8 - resto)
        else:
            codice |= 0xFF >> (8 - resto)
        return codice & 0xFF

    def codice_v() -> int:
        if pos[0] < n_bit:
            codice = otto_bit(pos[0])
            for i in range(5):
                if codice <= u.VSECTIONS[i]:
                    v = u.VCODE_LOOKUP[u.VSECTION_POS[i] + ((codice & u.VSECTION_MASK[i]) >> u.VSECTION_SHIFT[i])]
                    pos[0] += (v >> 5) + 1
                    if pos[0] > n_bit:
                        return u.FINE
                    return v & 0x1F
        return u.FINE

    def codice_h() -> int:
        if pos[0] < n_bit:
            codice = otto_bit(pos[0])
            for i in range(5):
                if (codice & u.LEN_MASKS[u.HCODE_LENS[i] - 1]) == u.HCODES[i]:
                    pos[0] += u.HCODE_LENS[i]
                    return i
        return u.FINE

    def gradino(massimo: int) -> int:
        i = 0
        while pos[0] < n_bit and bit(pos[0]):
            i += 1
            pos[0] += 1
            if i == massimo:
                return i
        if pos[0] >= n_bit:
            return u.FINE
        pos[0] += 1
        return i

    def numero_da_bit(da: int, quanti: int) -> int:
        """Il numero scritto nei prossimi 'quanti' bit; -1 se i dati finiscono prima."""
        valore = 0
        for k in range(quanti):
            if da >= n_bit:
                return -1
            if bit(da):
                valore += 1 << (quanti - 1 - k)
            da += 1
        return valore

    def conto() -> int:
        i = gradino(4)
        if i == u.FINE:
            return -1
        if pos[0] + u.COUNT_BIT_LENS[i] - 1 >= n_bit:
            return -1
        c = numero_da_bit(pos[0], u.COUNT_BIT_LENS[i]) + (u.COUNT_ADDER[i - 1] if i else 0)
        pos[0] += u.COUNT_BIT_LENS[i]
        return c

    def unicode_delta() -> Tuple[bool, int]:
        """(speciale, valore): con speciale il valore e' il codice speciale (99 = fine dei dati)."""
        i = gradino(5)
        if i == u.FINE:
            return True, u.FINE
        if i == 5:
            return True, gradino(4)
        segno = bit(pos[0]) if pos[0] < n_bit else 0
        pos[0] += 1
        if pos[0] + u.UNI_BIT_LEN[i] - 1 >= n_bit:
            return True, u.FINE
        c = numero_da_bit(pos[0], u.UNI_BIT_LEN[i]) + u.UNI_ADDER[i]
        pos[0] += u.UNI_BIT_LEN[i]
        return False, (-c if segno else c)

    def scrivi_utf8(cp: int) -> None:
        if cp < (1 << 11):
            metti(0xC0 + (cp >> 6))
            metti(0x80 + (cp & 0x3F))
        elif cp < (1 << 16):
            metti(0xE0 + (cp >> 12))
            metti(0x80 + ((cp >> 6) & 0x3F))
            metti(0x80 + (cp & 0x3F))
        else:
            metti(0xF0 + (cp >> 18))
            metti(0x80 + ((cp >> 12) & 0x3F))
            metti(0x80 + ((cp >> 6) & 0x3F))
            metti(0x80 + (cp & 0x3F))

    def ripeti() -> bool:
        """Una sequenza gia' scritta, copiata di nuovo. False: dati non validi."""
        lunga = conto() + u.NICE_LEN
        if lunga < u.NICE_LEN:
            return False
        indietro = conto() + u.NICE_LEN - 1
        if indietro < u.NICE_LEN - 1:
            return False
        if len(esce) >= limite:
            raise _Pieno()
        da = len(esce) - indietro
        if da < 0:
            return False
        # come memmove su un campo azzerato: oltre la fine di quello che c'e' gia' si copiano zeri
        metti_tutti(bytes(esce[da:da + lunga]).ljust(lunga, b"\0"))
        return True

    def cifra_esadecimale(n: int, maiuscola: bool) -> int:
        if 0 <= n <= 9:
            return 48 + n
        return (65 if maiuscola else 97) + n - 10

    stato = h = u.ALPHA
    tutto_maiuscolo = False
    cp_prima = 0
    try:
        while pos[0] < n_bit:
            inizio = pos[0]
            if stato == u.DELTA or h == u.DELTA:
                if stato != u.DELTA:
                    h = stato
                speciale, delta = unicode_delta()
                if speciale:
                    if delta == u.FINE:
                        break
                    if delta == 0:
                        metti(32)
                        continue
                    if delta == 1:
                        h = codice_h()
                        if h == u.FINE:
                            pos[0] = n_bit
                            continue
                        if h in (u.DELTA, u.ALPHA):
                            stato = h
                            continue
                        if h == u.DICT:
                            if not ripeti():
                                return bytes(esce)
                            h = stato
                            continue
                    elif delta == 2:
                        metti(44)
                        continue
                    elif delta == 3:
                        metti(46)
                        continue
                    elif delta == 4:
                        metti(10)
                        continue
                else:
                    cp_prima += delta
                    scrivi_utf8(cp_prima)
                if stato == u.DELTA and h == u.DELTA:
                    continue
            else:
                h = stato
            c = 0
            maiuscola = tutto_maiuscolo
            v = codice_v()
            if v == u.FINE or h == u.FINE:
                break
            if v == 0 and h != u.SYM:
                if pos[0] >= n_bit:
                    break
                if h != u.NUM or stato != u.DELTA:
                    h = codice_h()
                    if h == u.FINE or pos[0] >= n_bit:
                        break
                if h == u.ALPHA:
                    if stato == u.ALPHA:
                        if tutto_maiuscolo:
                            tutto_maiuscolo = False
                            continue
                        v = codice_v()
                        if v == u.FINE:
                            break
                        if v == 0:
                            h = codice_h()
                            if h == u.FINE:
                                break
                            if h == u.ALPHA:
                                tutto_maiuscolo = True
                                continue
                        maiuscola = True
                    else:
                        stato = u.ALPHA
                        continue
                elif h == u.DICT:
                    if not ripeti():
                        break
                    continue
                elif h == u.DELTA:
                    continue
                else:
                    if h != u.NUM or stato != u.DELTA:
                        v = codice_v()
                    if v == u.FINE:
                        break
                    if h == u.NUM and v == 0:
                        i = gradino(5)
                        if i == u.FINE:
                            break
                        if i == 0:
                            i = gradino(4)
                            if i >= 5:
                                break
                            resto = conto()
                            if resto < 0:
                                break
                            if i >= len(u.TEMPLATES):
                                break
                            modello = u.TEMPLATES[i]
                            if resto > len(modello):
                                break
                            finiti = False
                            for ct in modello[:len(modello) - resto]:
                                if ct in "frtoF":
                                    quanti = 4 if ct in "fF" else (3 if ct == "r" else (2 if ct == "t" else 1))
                                    grezzo = numero_da_bit(pos[0], quanti)
                                    if grezzo < 0:
                                        finiti = True
                                        break
                                    metti(cifra_esadecimale(grezzo, ct != "f"))
                                    pos[0] += quanti
                                else:
                                    metti(ord(ct))
                            if finiti:
                                break
                        elif i == 5:
                            quanti = conto()
                            if quanti <= 0:
                                break
                            while quanti:
                                grezzo = numero_da_bit(pos[0], 8)
                                if grezzo < 0:
                                    break
                                metti(grezzo)
                                pos[0] += 8
                                quanti -= 1
                            if quanti > 0:
                                break
                        else:
                            if i in (2, 4):
                                quanti = 32
                            else:
                                quanti = conto()
                                if quanti <= 0:
                                    break
                            while quanti:
                                mezzo = numero_da_bit(pos[0], 4)
                                if mezzo < 0:
                                    break
                                metti(cifra_esadecimale(mezzo, i >= 3))
                                if i in (2, 4) and quanti in (25, 21, 17, 13):
                                    metti(45)
                                pos[0] += 4
                                quanti -= 1
                            if quanti > 0:
                                break
                        if stato == u.DELTA:
                            h = u.DELTA
                        continue
            if maiuscola and v == 1:
                h = stato = u.DELTA       # da qui in poi caratteri non latini, uno dopo l'altro
                continue
            if h < 3 and v < 28:
                c = u.SETS[h][v]
            if 97 <= c <= 122:
                stato = u.ALPHA
                if maiuscola:
                    c -= 32
            elif 48 <= c <= 57:
                stato = u.NUM
            elif c == 0:
                if v == 8:
                    metti(13)
                    metti(10)
                elif h == u.NUM and v == 26:
                    quanti = conto()
                    if quanti < 0:
                        break
                    quanti += 4
                    if not esce:
                        return b""
                    ultimo = esce[-1]
                    for _ in range(quanti):
                        metti(ultimo)
                elif h == u.SYM and v > 24:
                    metti_tutti(u.FREQ_SEQ[v - 25].encode("ascii"))
                elif h == u.NUM and 22 < v < 26:
                    metti_tutti(u.FREQ_SEQ[v - 20].encode("ascii"))
                else:
                    break                 # fine del testo
                if stato == u.DELTA:
                    h = u.DELTA
                continue
            if stato == u.DELTA:
                h = u.DELTA
            metti(c)
    except (_Pieno, IndexError):
        pass
    return bytes(esce)


def testo_tak_v1(grezzo: bytes, compresso: bool, limite: int = 220) -> str:
    """Un testo di un pacchetto TAK vecchio formato: decompresso se serve, poi letto come UTF-8 (i byte che non
    tornano diventano '?': meglio un nome con un segno strano che un pacchetto buttato)."""
    dati = decomprimi_unishox2(grezzo, limite) if compresso else bytes(grezzo)[:limite]
    return dati.split(b"\0", 1)[0].decode("utf-8", "replace")     # (per il firmware il testo finisce al primo zero)


_TAK_V1 = None


def classe_tak_v1():
    """Il pacchetto TAK vecchio formato (TAKPacket di atak.proto, porta 72) con i testi come byte.

    La classe della libreria Meshtastic rifiuta il pacchetto intero se un testo non e' UTF-8 valido, e un testo
    compresso quasi mai lo e'. Qui ci sono solo i campi del vecchio formato; squadra e ruolo sono numeri."""
    global _TAK_V1
    if _TAK_V1 is not None:
        return _TAK_V1
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    T = descriptor_pb2.FieldDescriptorProto
    fd = descriptor_pb2.FileDescriptorProto(name="mesh2tak/tak_v1.proto", package="mesh2tak.takv1", syntax="proto3")

    def messaggio(nome: str, campi) -> None:
        msg = fd.message_type.add(name=nome)
        for nome_campo, numero, tipo, di in campi:
            campo = msg.field.add(name=nome_campo, number=numero, type=tipo, label=T.LABEL_OPTIONAL)
            if di:
                campo.type_name = ".mesh2tak.takv1." + di
            if nome == "TAKPacket" and numero >= 5:
                campo.oneof_index = 0
        if nome == "TAKPacket":
            msg.oneof_decl.add(name="payload_variant")

    messaggio("Contact", [("callsign", 1, T.TYPE_BYTES, ""), ("device_callsign", 2, T.TYPE_BYTES, "")])
    messaggio("Group", [("role", 1, T.TYPE_INT32, ""), ("team", 2, T.TYPE_INT32, "")])
    messaggio("Status", [("battery", 1, T.TYPE_UINT32, "")])
    messaggio("PLI", [("latitude_i", 1, T.TYPE_SFIXED32, ""), ("longitude_i", 2, T.TYPE_SFIXED32, ""),
                      ("altitude", 3, T.TYPE_INT32, ""), ("speed", 4, T.TYPE_UINT32, ""),
                      ("course", 5, T.TYPE_UINT32, "")])
    messaggio("GeoChat", [("message", 1, T.TYPE_BYTES, ""), ("to", 2, T.TYPE_BYTES, ""),
                          ("to_callsign", 3, T.TYPE_BYTES, ""), ("receipt_for_uid", 4, T.TYPE_BYTES, ""),
                          ("receipt_type", 5, T.TYPE_INT32, "")])
    messaggio("TAKPacket", [("is_compressed", 1, T.TYPE_BOOL, ""), ("contact", 2, T.TYPE_MESSAGE, "Contact"),
                            ("group", 3, T.TYPE_MESSAGE, "Group"), ("status", 4, T.TYPE_MESSAGE, "Status"),
                            ("pli", 5, T.TYPE_MESSAGE, "PLI"), ("chat", 6, T.TYPE_MESSAGE, "GeoChat"),
                            ("detail", 7, T.TYPE_BYTES, "")])
    pool = descriptor_pool.DescriptorPool()
    pool.AddSerializedFile(fd.SerializeToString())
    _TAK_V1 = message_factory.GetMessageClass(pool.FindMessageTypeByName("mesh2tak.takv1.TAKPacket"))
    return _TAK_V1
