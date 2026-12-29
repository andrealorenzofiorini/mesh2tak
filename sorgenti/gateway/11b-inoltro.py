# --------------------------------------------------------------------------
# Inoltro verso altri server (dalla 1.23.0)
# --------------------------------------------------------------------------

class Inoltro:
    """Copia dei pacchetti ricevuti dalla radio per altri server, che li convertono per il loro TAK Server.

    Il lavoro di sempre (convertire e parlare con il TAK Server del gateway) non cambia: qui i pacchetti gia'
    gestiti finiscono anche in una memoria, da cui li legge chi si collega alla porta dell'inoltro. La porta
    ascolta solo sul Raspberry (127.0.0.1): ci arrivano i tunnel SSH aperti verso i server scelti in [inoltro],
    quindi in viaggio i pacchetti sono cifrati e li legge solo un server che ha approvato questo gateway.
    Solo ascolto: da questa porta non si comanda niente, ne' il gateway ne' la radio.
    Passano solo posizioni, nomi delle radio, telemetria e pacchetti TAK: mai i messaggi di amministrazione
    delle radio, che possono contenere la chiave del canale.

    Dalla 1.27.0 la stessa cosa serve, su un'altra porta, al server della rete quando la conversione e' affidata a
    lui ('conversione = server'): li' il server puo' anche chiedere di trasmettere alle radio un pacchetto TAK e
    dire se arriva al suo TAK Server ('trasmetti' e 'riferisci', che sulla porta degli altri server non ci sono).
    Dalla 1.30.0, solo se il Raspberry lo permette ('[inoltro] trasmette = si'), anche gli altri server possono
    chiedere di trasmettere un pacchetto TAK ('trasmetti', non 'riferisci'): cosi' un gateway lavora nei due sensi
    per due server insieme. Che cosa va in aria lo decide sempre il Raspberry, con un tetto di tempo radio per loro.
    """

    PORTE = (PORTA_POSITION, PORTA_NODEINFO, PORTA_TELEMETRY, PORTA_ATAK_V1, PORTA_ATAK_V2)
    MEMORIA = 2000            # pacchetti tenuti per chi resta indietro (un server che si ricollega)
    PER_RISPOSTA = 200
    ATTESA_MAX_S = 25.0
    NODI_MAX = 500
    CORPO_MAX = 16384         # (solo sulla porta del server della rete) una richiesta piu' lunga non si legge

    def __init__(self, porta: int, indirizzo: str = "127.0.0.1"):
        self.porta = porta
        self.indirizzo = indirizzo
        self.avvio = uuid.uuid4().hex[:12]     # cambia a ogni avvio: chi legge capisce che la numerazione riparte
        self._cond = threading.Condition()
        self._pacchetti: List[Tuple[int, str]] = []
        self._ultimo = 0
        self._descrizione: Optional[dict] = None
        self._n_descrizione = 0
        self._letture: Dict[str, float] = {}   # l'ultima volta che qualcuno ha letto i pacchetti
        self.inoltrati = 0
        self._server: Optional[http.server.ThreadingHTTPServer] = None
        # dalla 1.27.0, solo per il server della rete che converte per questo gateway (None: porta di solo ascolto)
        self.trasmetti: Optional[Callable[[bytes], Tuple[int, dict]]] = None
        self.principale = False                # (dalla 1.30.0) solo la porta del server della rete: vedi sopra
        self.radio: Optional[Callable[[], dict]] = None         # (dalla 1.30.0, altri server che trasmettono)
        self.riferisci: Optional[Callable[[dict], None]] = None
        self.aggiunte: Optional[Callable[[], dict]] = None     # impostazioni e icone con cui convertire
        self._n_extra = 0

    def rinfresca(self) -> None:
        """Le 'aggiunte' sono cambiate (le icone scelte sulla pagina): chi converte le rilegge, senza ricollegarsi."""
        with self._cond:
            self._n_extra += 1
            self._cond.notify_all()

    # ---- dal gateway ----

    def descrivi(self, d: Optional[dict]) -> None:
        """Il nodo a cui il gateway e' collegato (None: scollegato). Senza, chi legge non sa canali e nomi."""
        with self._cond:
            self._descrizione = d
            self._n_descrizione += 1
            self._cond.notify_all()

    def aggiungi(self, p: dict) -> None:
        grezzo = p.get("raw")
        if grezzo is None or "decoded" not in p or grezzo.decoded.portnum not in self.PORTE:
            return
        import base64
        testo = base64.b64encode(grezzo.SerializeToString()).decode("ascii")
        with self._cond:
            self._ultimo += 1
            self._pacchetti.append((self._ultimo, testo))
            if len(self._pacchetti) > self.MEMORIA:
                del self._pacchetti[:len(self._pacchetti) - self.MEMORIA]
            self.inoltrati += 1
            self._cond.notify_all()

    def stato(self) -> dict:
        ora = time.time()
        with self._cond:
            return {"porta": self.porta, "pacchetti": self.inoltrati,
                    "letto": sum(1 for t in self._letture.values() if ora - t < 90),
                    # dalla 1.30.0: gli altri server possono anche far trasmettere alle radio
                    "trasmette": self.trasmetti is not None and not self.principale}

    # ---- per chi legge ----

    def pacchetti(self, avvio: str, dopo: int, attesa: float, descrizione: int, extra: int = -1) -> dict:
        fine = time.time() + max(0.0, min(attesa, self.ATTESA_MAX_S))
        with self._cond:
            if avvio != self.avvio or dopo < 0 or dopo > self._ultimo:
                # lettore nuovo, o gateway riavviato: si parte da adesso, senza ripetere pacchetti vecchi
                return {"formato": 1, "avvio": self.avvio, "descrizione": self._n_descrizione, "ultimo": self._ultimo,
                        "persi": 0, "pacchetti": [], "extra": self._n_extra}
            while (self._ultimo <= dopo and descrizione == self._n_descrizione
                   and (extra < 0 or extra == self._n_extra)):
                resta = fine - time.time()
                if resta <= 0:
                    break
                self._cond.wait(resta)
            nuovi = [x for x in self._pacchetti if x[0] > dopo][:self.PER_RISPOSTA]
            primo = self._pacchetti[0][0] if self._pacchetti else self._ultimo + 1
            return {"formato": 1, "avvio": self.avvio, "descrizione": self._n_descrizione,
                    "ultimo": nuovi[-1][0] if nuovi else dopo,
                    "persi": max(0, primo - dopo - 1), "pacchetti": [[n, t] for n, t in nuovi],
                    "extra": self._n_extra}

    def descrizione(self, attesa: float = 0.0) -> dict:
        """Con 'attesa' risponde appena il gateway e' collegato alla radio: chi legge e' pronto prima del primo
        pacchetto."""
        fine = time.time() + max(0.0, min(attesa, self.ATTESA_MAX_S))
        with self._cond:
            while self._descrizione is None:
                resta = fine - time.time()
                if resta <= 0:
                    break
                self._cond.wait(resta)
            d = {"formato": 1, "versione": VERSIONE, "avvio": self.avvio, "descrizione": self._n_descrizione,
                 "ultimo": self._ultimo, "nodo": self._descrizione, "extra": self._n_extra}
        if self.principale:
            d["principale"] = True       # chi legge e' il server della rete: converte lui, e puo' trasmettere
            try:
                d["conversione"] = self.aggiunte() if self.aggiunte is not None else {}
            except Exception:  # noqa
                log.exception("Conversione nel server: impostazioni non lette")
                d["conversione"] = {}
        elif self.trasmetti is not None:
            # (dalla 1.30.0) un altro server a cui il Raspberry permette di far trasmettere: con che limiti
            d["trasmette"] = True
            try:
                d["radio"] = self.radio() if self.radio is not None else {}
            except Exception:  # noqa
                d["radio"] = {}
        return d

    def avvia(self) -> None:
        inoltro = self

        class Gestore(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 60

            def log_message(self, formato, *argomenti):
                pass

            def _manda(self, codice: int, dati: dict) -> None:
                corpo = json.dumps(dati, separators=(",", ":"), default=lambda o: None).encode("utf-8")
                self.send_response(codice)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):  # noqa: N802
                u = urllib.parse.urlsplit(self.path)
                q = urllib.parse.parse_qs(u.query)

                def numero_di(nome: str, predefinito: float) -> float:
                    try:
                        n = float(q.get(nome, [predefinito])[0])
                    except ValueError:
                        return predefinito
                    return n if -1e12 < n < 1e12 else predefinito      # (niente "inf" o "nan")
                if u.path == "/inoltro/descrizione.json":
                    self._manda(200, inoltro.descrizione(numero_di("attesa", 0)))
                elif u.path == "/inoltro/pacchetti":
                    with inoltro._cond:
                        inoltro._letture["lettore"] = time.time()
                    self._manda(200, inoltro.pacchetti(str(q.get("avvio", [""])[0])[:32], int(numero_di("dopo", -1)),
                                                       numero_di("attesa", 0), int(numero_di("descrizione", -1)),
                                                       int(numero_di("extra", -1))))
                else:
                    self._manda(404, {"errore": "qui c'e' solo l'inoltro dei pacchetti"})

            def do_POST(self):  # noqa: N802
                # Solo sulla porta del server della rete (conversione nel server) e, dalla 1.30.0, su quella degli
                # altri server se il Raspberry permette loro di trasmettere (solo 'trasmetti'). Altrimenti non c'e'
                # niente da comandare: risponde 404 come per ogni altro indirizzo.
                percorso = urllib.parse.urlsplit(self.path).path
                permessi = (("/inoltro/trasmetti", "/inoltro/riferisci") if inoltro.principale else
                            ("/inoltro/trasmetti",) if inoltro.trasmetti is not None else ())
                if percorso not in permessi:
                    self.close_connection = True
                    self._manda(404, {"errore": "qui c'e' solo l'inoltro dei pacchetti"})
                    return
                try:
                    lunghezza = int(self.headers.get("Content-Length") or -1)
                except ValueError:
                    lunghezza = -1
                if self.headers.get("X-Mesh2tak") != "1" or not 0 <= lunghezza <= inoltro.CORPO_MAX:
                    self.close_connection = True
                    self._manda(400, {"errore": "richiesta non valida"})
                    return
                try:
                    dati = json.loads(self.rfile.read(lunghezza).decode("utf-8")) if lunghezza else {}
                    if not isinstance(dati, dict):
                        raise ValueError
                except (ValueError, UnicodeDecodeError):
                    self._manda(400, {"errore": "richiesta non valida"})
                    return
                if percorso == "/inoltro/riferisci":
                    try:
                        if inoltro.riferisci is not None:
                            inoltro.riferisci(dati)
                    except Exception:  # noqa
                        log.exception("Conversione nel server: notizie del convertitore non lette")
                    self._manda(200, {"esito": "ok"})
                    return
                import base64
                import binascii
                try:
                    filo = base64.b64decode(str(dati.get("filo") or ""), validate=True)
                except (binascii.Error, ValueError):
                    self._manda(400, {"errore": "pacchetto non valido"})
                    return
                try:
                    codice, risposta = inoltro.trasmetti(filo)
                except Exception as e:  # noqa
                    log.exception("Conversione nel server: trasmissione non riuscita")
                    codice, risposta = 502, {"errore": f"trasmissione non riuscita: {e}"}
                self._manda(codice, risposta)

        self._server = http.server.ThreadingHTTPServer((self.indirizzo, self.porta), Gestore)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, name="inoltro", daemon=True).start()

    def ferma(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        with self._cond:
            self._cond.notify_all()


def descrizione_del_nodo(ponte: "Ponte", iface) -> dict:
    """Quello che serve a un server per convertire come farebbe il gateway: chi e' il nodo, i canali (senza le
    chiavi) e le radio che il nodo conosce gia'."""
    nodi = {}
    try:
        for num, info in list((iface.nodesByNum or {}).items())[:Inoltro.NODI_MAX]:
            if isinstance(num, int) and isinstance(info, dict):
                nodi[str(num)] = {k: info[k] for k in ("num", "user", "position", "lastHeard", "snr", "hopsAway",
                                                        "channel", "deviceMetrics", "viaMqtt") if k in info}
    except Exception:  # noqa
        pass
    return {"num": ponte.mio_num, "preset": ponte.preset, "salti": ponte.hop_limit, "potenza_dbm": ponte.potenza_dbm,
            "regione": ponte.regione, "canali": [[c.indice, c.nome, bool(c.privato)] for c in ponte.canali.values()],
            "canali_ok": sorted(ponte.canali_ok), "nodi": nodi,
            # (1.35.0) i canali li ha scelti il gateway con questa regola: chi converte se ne fida (vedi collega)
            "modo_canali": ponte.cfg.canali.strip().lower()}


class GatewayInPausa(ConnectionError):
    """Il gateway ha lasciato la radio a chi la sta impostando: non e' un guasto, e la nota lo dice sulla mappa."""

    def __init__(self, nota: str):
        super().__init__("il gateway e' in pausa: qualcuno sta impostando la sua radio")
        self.nota = nota


def per_il_convertitore(cfg: Config, ponte: "Ponte", per_un_altro: bool = False) -> dict:
    """Sul Raspberry, con la conversione nel server: come convertire. Le impostazioni restano qui (si cambiano dalla
    pagina della rete come sempre) e il convertitore del server le legge insieme ai pacchetti.
    'per_un_altro' (1.31.0): per il convertitore di un altro server con tutte le funzioni. Le stesse impostazioni,
    ma il tempo radio e' quello degli altri server, che il gateway fa comunque rispettare."""
    icone = ponte.icone.documento() if getattr(ponte, "icone", None) is not None else None
    invio, tempo = cfg.invio_radio, cfg.tempo_radio_percento
    if per_un_altro:
        tempo = round(ponte.quota_degli_altri(), 2)
        invio, tempo = invio and tempo >= 0.1, max(tempo, 0.1)
    return {"impostazioni": {"squadra": cfg.squadra, "validita_min": cfg.validita_min,
                             "aggiornamento_min": cfg.aggiornamento_min, "errore_massimo_m": cfg.errore_massimo_m,
                             "includi_ponte": cfg.includi_ponte, "invio": invio,
                             "tempo_radio_percento": tempo, "icona_ponte": cfg.icona_ponte,
                             "geoide_m": cfg.geoide_m, "fuso_orario": cfg.fuso_orario},
            "icone": icone, "pausa": ponte.nota_ponte if ponte.iface is None else None}


class AltroServer:
    """(1.31.0) Un server di '[inoltro] reti' con tutte le funzioni ('completo = si'). Per lui il gateway e' un
    gateway normale i cui pacchetti converte il server: ha la sua porta dei pacchetti (da cui puo' anche far
    trasmettere, con il tempo radio degli altri server), la pagina del gateway su una porta sua e un tunnel che
    le porta la'. Qui sta quello che il suo convertitore dice di se', che vale solo per lui."""

    def __init__(self, rete: str, porta: "Inoltro"):
        self.rete = rete
        self.porta = porta
        self.tak = TakNelServer()
        self.convertitore: dict = {}
        self.accesso: Optional["AccessoEsterno"] = None
        self._lock = threading.Lock()

    def riferito(self, d: dict) -> None:
        notizie = Ponte.notizie_del_convertitore(d)
        with self._lock:
            self.convertitore = notizie
        self.tak.riferito(d)

    def notizie(self) -> dict:
        with self._lock:
            return dict(self.convertitore)


def applica_dal_gateway(cfg: Config, ponte: "Ponte", extra) -> None:
    """Sul server: le impostazioni e le icone del gateway di cui si convertono i pacchetti. Ogni valore si controlla
    da capo; quello che non torna resta com'era."""
    if not isinstance(extra, dict):
        return
    imp = extra.get("impostazioni") if isinstance(extra.get("impostazioni"), dict) else {}

    def tra(nome: str, minimo: float, massimo: float) -> Optional[float]:
        v = imp.get(nome)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and minimo <= v <= massimo:
            return float(v)
        return None
    for nome, campo, minimo, massimo in (("validita_min", "validita_min", 5, 1440),
                                         ("aggiornamento_min", "aggiornamento_min", 0.01, 60),
                                         ("errore_massimo_m", "errore_massimo_m", 1, 1000000),
                                         ("tempo_radio_percento", "tempo_radio_percento", 0.1, 10),
                                         ("geoide_m", "geoide_m", -200, 200)):
        v = tra(nome, minimo, massimo)
        if v is not None:
            setattr(cfg, campo, v)
    if imp.get("squadra") in SQUADRE.values():
        cfg.squadra = imp["squadra"]
    if isinstance(imp.get("includi_ponte"), bool):
        cfg.includi_ponte = imp["includi_ponte"]
    if isinstance(imp.get("invio"), bool):
        cfg.invio_radio = imp["invio"]
    if isinstance(imp.get("icona_ponte"), str) and re.match(r"^[A-Za-z0-9 ._/-]{0,200}$", imp["icona_ponte"]):
        cfg.icona_ponte = imp["icona_ponte"]
    if isinstance(imp.get("fuso_orario"), str) and re.match(r"^[A-Za-z0-9_+/-]{1,64}$", imp["fuso_orario"]) \
            and imp["fuso_orario"] != cfg.fuso_orario:
        try:
            from zoneinfo import ZoneInfo
            ponte.tz = ZoneInfo(imp["fuso_orario"])
            cfg.fuso_orario = imp["fuso_orario"]
        except Exception:  # noqa: fuso sconosciuto su questo server: resta quello di prima
            pass
    icone = extra.get("icone")
    if isinstance(icone, dict) and getattr(ponte, "icone", None) is not None \
            and icone.get("versione") != ponte.icone.versione:
        ponte.imposta_icone(json.dumps(icone).encode("utf-8"), comunque=True)


def _classe_remota():
    import meshtastic.mesh_interface as mi
    from meshtastic.protobuf import mesh_pb2
    from pubsub import pub

    class RadioRemota(mi.MeshInterface):
        """Sul server: la radio e' quella di un gateway che inoltra (collegamento = inoltro:http://127.0.0.1:PORTA,
        la porta del suo tunnel). I pacchetti arrivano come dalla radio vera e li gestisce la stessa libreria.
        Verso la radio non si manda niente, a meno che il gateway abbia affidato la conversione a questo server
        (dalla 1.27.0, 'principale') o, dalla 1.30.0, permetta di trasmettere anche ai server in ascolto
        ('trasmette'): allora i pacchetti TAK da trasmettere si chiedono a lui, che li trasmette con la sua radio,
        sul canale della squadra e nei suoi limiti."""

        SILENZIO_MAX_S = 150.0     # il tunnel o il gateway non rispondono: collegamento perso, si riprova

        def __init__(self, indirizzo: str):
            super().__init__(noProto=True)
            self.indirizzo = indirizzo.rstrip("/")
            d = self._leggi("/inoltro/descrizione.json?attesa=20", 35)
            nodo = d.get("nodo") if isinstance(d, dict) else None
            self.principale = isinstance(d, dict) and d.get("principale") is True
            self.trasmette = not self.principale and isinstance(d, dict) and d.get("trasmette") is True
            self.radio_gateway = d.get("radio") if self.trasmette and isinstance(d.get("radio"), dict) else {}
            self.extra = d.get("conversione") if self.principale and isinstance(d.get("conversione"), dict) else None
            self.su_extra: Optional[Callable[[dict], None]] = None
            self._n_extra = d.get("extra") if isinstance(d, dict) and isinstance(d.get("extra"), int) else -1
            if not isinstance(nodo, dict) or not isinstance(nodo.get("num"), int):
                if self.extra and isinstance(self.extra.get("pausa"), str) and self.extra["pausa"]:
                    raise GatewayInPausa(pulisci(self.extra["pausa"], 200))
                raise ConnectionError("il gateway non e' collegato alla sua radio")
            self.descrizione = nodo
            self.versione_gateway = pulisci(str(d.get("versione") or ""), 20)
            self._avvio, self._n_descrizione = str(d.get("avvio", "")), d.get("descrizione")
            self.nodesByNum, self.nodes = {}, {}
            for chiave, info in (nodo.get("nodi") or {}).items():
                try:
                    num = int(chiave)
                except ValueError:
                    continue
                if isinstance(info, dict):
                    self.nodesByNum[num] = info
                    if isinstance(info.get("user"), dict) and info["user"].get("id"):
                        self.nodes[info["user"]["id"]] = info
            self.myInfo = mesh_pb2.MyNodeInfo(my_node_num=nodo["num"])
            self.localNode.nodeNum = nodo["num"]
            self._chiuso = threading.Event()
            self._dopo = -1
            threading.Thread(target=self._ciclo, name="radio-remota", daemon=True).start()

        def _leggi(self, percorso: str, limite: float) -> dict:
            apri = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with apri.open(self.indirizzo + percorso, timeout=limite) as r:
                return json.loads(r.read(8 << 20).decode("utf-8"))

        def _manda(self, percorso: str, dati: dict, limite: float) -> Tuple[int, dict]:
            apri = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            richiesta = urllib.request.Request(self.indirizzo + percorso, data=json.dumps(dati).encode("utf-8"),
                                               method="POST", headers={"Content-Type": "application/json",
                                                                       "X-Mesh2tak": "1"})
            try:
                with apri.open(richiesta, timeout=limite) as r:
                    codice, testo = r.status, r.read(65536)
            except urllib.error.HTTPError as e:
                codice, testo = e.code, e.read(65536)
            try:
                risposta = json.loads(testo.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                risposta = {}
            return codice, risposta if isinstance(risposta, dict) else {}

        def sendData(self, data, destinationId=None, portNum=None, **altro):  # noqa: N802,N803 (nomi della libreria)
            """Il pacchetto TAK da trasmettere lo trasmette il gateway: porta, canale e salti li decide lui."""
            if not (self.principale or self.trasmette):
                return None            # solo ascolto: verso la radio non si manda niente
            if portNum != PORTA_ATAK_V2 or not isinstance(data, (bytes, bytearray)):
                raise ValueError("al gateway si chiedono solo pacchetti TAK")
            import base64
            codice, risposta = self._manda("/inoltro/trasmetti", {"filo": base64.b64encode(bytes(data)).decode("ascii")},
                                           20)
            if codice != 200:
                raise ConnectionError(pulisci(str(risposta.get("errore") or f"il gateway risponde {codice}"), 200))
            return None

        def riferisci(self, dati: dict) -> None:
            """Al gateway: se questo convertitore arriva al TAK Server (lo mostra la pagina della rete)."""
            if self.principale:
                self._manda("/inoltro/riferisci", dati, 8)

        def _ciclo(self) -> None:
            import base64
            ultimo_ok = time.time()
            while not self._chiuso.is_set():
                try:
                    d = self._leggi(f"/inoltro/pacchetti?avvio={self._avvio}&dopo={self._dopo}&attesa=25"
                                    f"&descrizione={self._n_descrizione}"
                                    + (f"&extra={self._n_extra}" if self.principale else ""), 40)
                    ultimo_ok = time.time()
                except Exception as e:  # noqa: tunnel chiuso, gateway spento
                    if time.time() - ultimo_ok > self.SILENZIO_MAX_S:
                        log.warning("Il gateway non manda piu' i suoi pacchetti (%s)", e)
                        break
                    self._chiuso.wait(5)
                    continue
                if d.get("avvio") != self._avvio or d.get("descrizione") != self._n_descrizione:
                    break      # gateway riavviato o ricollegato alla radio: si rilegge tutto da capo
                if d.get("persi"):
                    log.warning("Persi %d pacchetti del gateway (collegamento rimasto indietro)", d["persi"])
                for _n, testo in d.get("pacchetti") or []:
                    try:
                        mp = mesh_pb2.MeshPacket()
                        mp.ParseFromString(base64.b64decode(testo))
                        self._handlePacketFromRadio(mp)
                    except Exception:  # noqa
                        log.exception("Pacchetto del gateway non leggibile")
                if isinstance(d.get("ultimo"), int):
                    self._dopo = d["ultimo"]
                if self.principale and isinstance(d.get("extra"), int) and d["extra"] != self._n_extra:
                    # sul gateway sono cambiate le icone scelte dalla pagina: si rileggono, senza ricollegarsi
                    try:
                        nuova = self._leggi("/inoltro/descrizione.json", 20)
                        if nuova.get("avvio") == self._avvio and isinstance(nuova.get("conversione"), dict):
                            self.extra = nuova["conversione"]
                            self._n_extra = nuova.get("extra") if isinstance(nuova.get("extra"), int) else d["extra"]
                            if self.su_extra is not None:
                                self.su_extra(self.extra)
                    except Exception:  # noqa: si riprova al prossimo giro (il numero non e' ancora aggiornato)
                        log.warning("Icone e impostazioni del gateway non rilette: riprovo")
            if not self._chiuso.is_set():
                pub.sendMessage("meshtastic.connection.lost", interface=self)

        def _sendToRadioImpl(self, toRadio) -> None:  # noqa: N802,N803 (nome della libreria)
            pass

        def close(self) -> None:
            self._chiuso.set()

    return RadioRemota
