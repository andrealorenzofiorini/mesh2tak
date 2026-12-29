# --------------------------------------------------------------------------
# Avvio
# --------------------------------------------------------------------------

def stato_per_la_rete(cfg: Config, ponte: Ponte, tak: ClienteTAK, gestione: Gestione,
                      accesso: Optional[AccessoEsterno], avviato: float,
                      sistema: Optional[Sistema] = None, inoltro: Optional["Inoltro"] = None,
                      tunnel_inoltro: Optional[List[AccessoEsterno]] = None) -> dict:
    """Quello che la pagina della rete legge da /mesh2tak/stato.json."""
    s = ponte.istantanea()
    nel_server = cfg.conversione == "server"
    if nel_server and hasattr(tak, "controlla"):
        tak.controlla()
    if nel_server and ponte.convertitore:
        # quello che arriva dal TAK Server e quello che aspetta di andare alle radio li conosce solo il convertitore
        riferito = dict(ponte.convertitore)
        s["conteggi"]["server_eventi"] = (riferito.get("contatori") or {}).get("server_eventi", 0)
        if isinstance(riferito.get("coda_radio"), int):
            s["coda_radio"] = riferito["coda_radio"]
    s.update({
        "formato": 1,
        "versione": VERSIONE,
        "ora": round(time.time()),
        "avviato": round(avviato),
        "tak": {"collegato": tak.collegato.is_set(),
                "server": getattr(tak, "server", "") if nel_server else f"{cfg.tak_host}:{cfg.tak_porta}",
                "dal": round(tak.collegato_dal) if tak.collegato_dal else None, "errore": tak.ultimo_errore},
        # dalla 1.27.0: dove si convertono i pacchetti. None: qui, come sempre. Altrimenti li converte il server
        # della rete, e qui c'e' quello che serve alla pagina per dire se sta funzionando.
        "conversione": ({"dove": "server", "errore": cfg.conversione_errore or None,
                         "tunnel": bool(accesso is not None and accesso.stato().get("pacchetti")),
                         "letto": ponte.pacchetti.stato()["letto"] > 0 if ponte.pacchetti is not None else False,
                         "pacchetti": ponte.pacchetti.inoltrati if ponte.pacchetti is not None else 0,
                         "convertitore": dict(ponte.convertitore) or None} if nel_server else None),
        "pausa": gestione.stato_pausa(),
        "gestione": {"pagina": bool(gestione.nodo_pagina), "app": bool(cfg.gestione_porta_app),
                     "radio": gestione.radio is not None,
                     "pausa_massima_min": cfg.gestione_pausa_massima_min, "chiusura_s": cfg.gestione_chiusura_s},
        "accesso": accesso.stato() if accesso is not None else None,
        "sistema": sistema.stato() if sistema is not None else None,
        "certificato": certificato_tak(cfg.certificato),
        "icone": ponte.icone.stato(),
        # dalla 1.23.0: gli altri server a cui il gateway inoltra una copia dei pacchetti (None: nessuno) e, sul
        # server, il gateway di cui questo programma converte i pacchetti (solo ascolto)
        # (dalla 1.25.0 anche quando e' stato chiesto ma non e' partito: la pagina della rete dice perche')
        "inoltro": (dict(inoltro.stato(), errore=None, server=[t.stato() for t in tunnel_inoltro or []])
                    if inoltro is not None else
                    # (1.31.0) altri server con tutte le funzioni: una porta ciascuno, le stesse notizie
                    {"porta": ponte.per_altri[0].porta, "pacchetti": max(p.inoltrati for p in ponte.per_altri),
                     "letto": sum(p.stato()["letto"] for p in ponte.per_altri), "trasmette": True, "completo": True,
                     "errore": None, "server": [t.stato() for t in tunnel_inoltro or []]}
                    if ponte.per_altri else
                    {"porta": cfg.inoltro_porta, "pacchetti": 0, "letto": 0, "errore": cfg.inoltro_errore,
                     "server": []} if cfg.inoltro_errore else None),
        "ascolto": cfg.collegamento.startswith("inoltro:"),
        # dalla 1.30.0, sul server: il gateway in ascolto lascia trasmettere alle radio anche questo server
        "ascolto_trasmette": ponte.ascolto_trasmette,
        # dalla 1.13.0: quelle che si cambiano dalla pagina della rete ("Gestisci il Raspberry")
        "impostazioni": {"squadra": cfg.squadra, "validita_min": cfg.validita_min,
                         "aggiornamento_min": cfg.aggiornamento_min, "errore_massimo_m": cfg.errore_massimo_m,
                         "includi_ponte": cfg.includi_ponte, "invio": cfg.invio_radio,
                         "tempo_radio_percento": cfg.tempo_radio_percento,
                         "pausa_massima_min": cfg.gestione_pausa_massima_min,
                         # dalla 1.26.0: la copia verso altri server si accende e si spegne dalla pagina
                         "inoltro_reti": cfg.inoltro_reti_scritte,
                         "inoltro_trasmette": cfg.inoltro_trasmette,       # dalla 1.30.0
                         "inoltro_completo": cfg.inoltro_completo,         # dalla 1.31.0
                         # dalla 1.27.0: chi converte ("gateway" o "server"), e se si puo' tornare al gateway
                         # (serve il suo certificato del TAK Server, che un gateway nato "server" non ha)
                         "conversione": cfg.conversione,
                         "conversione_gateway": bool(cfg.tak_host) and os.path.isfile(cfg.certificato)
                         and os.path.isfile(cfg.chiave)},
    })
    return s


def stato_per_un_altro_server(stato: dict, cfg: Config, altro: "AltroServer") -> dict:
    """(1.31.0) Lo stato del gateway come lo legge un altro server con tutte le funzioni. Il gateway e le radio
    sono gli stessi; cambia quello che riguarda il legame con il server: per lui i pacchetti li converte il suo
    convertitore (che dice se arriva al suo TAK Server), il tunnel e' il suo, e non c'e' niente da inoltrare.
    'secondario' dice alla pagina che le cose del server principale da li' non si cambiano."""
    s = dict(stato)
    altro.tak.controlla()
    notizie = altro.notizie()
    s["conteggi"] = dict(s.get("conteggi") or {},
                         server_eventi=(notizie.get("contatori") or {}).get("server_eventi", 0))
    if isinstance(notizie.get("coda_radio"), int):
        s["coda_radio"] = notizie["coda_radio"]
    tak, accesso = altro.tak, altro.accesso
    s["tak"] = {"collegato": tak.collegato.is_set(), "server": tak.server,
                "dal": round(tak.collegato_dal) if tak.collegato_dal else None, "errore": tak.ultimo_errore}
    s["conversione"] = {"dove": "server", "errore": None,
                        "tunnel": bool(accesso is not None and accesso.stato().get("pacchetti")),
                        "letto": altro.porta.stato()["letto"] > 0, "pacchetti": altro.porta.inoltrati,
                        "convertitore": notizie or None}
    s["accesso"] = accesso.stato() if accesso is not None else None
    s["inoltro"] = None
    s["secondario"] = {"principale": cfg.accesso_rete.rstrip("/") if cfg.accesso_attivo else ""}
    s["impostazioni"] = dict(s.get("impostazioni") or {}, inoltro_reti="", inoltro_trasmette=False,
                             inoltro_completo=False, conversione="server", conversione_gateway=False)
    return s


RAPPORTO_OGNI_S = 15.0


def rapporto_del_convertitore(cfg: Config, ponte: Ponte, tak: ClienteTAK) -> dict:
    """Sul server (conversione nel server): quello che il convertitore dice al gateway, per la pagina della rete."""
    return {"formato": 1, "versione": VERSIONE,
            "tak": {"collegato": tak.collegato.is_set(), "server": f"{cfg.tak_host}:{cfg.tak_porta}",
                    "dal": round(tak.collegato_dal) if tak.collegato_dal else None, "errore": tak.ultimo_errore},
            "contatori": {k: int(v) for k, v in ponte.contatori.items()},
            "coda_radio": len(ponte.coda_radio)}


def prova(cfg: Config) -> int:
    """Controllo usato dall'installatore: nodo, canali, TAK Server."""
    esito = 0
    print("Controllo il nodo Meshtastic (" + descrivi_collegamento(cfg.collegamento) + ")...")
    try:
        iface = apri_interfaccia(cfg)
    except Exception as e:  # noqa
        print("  ERRORE: " + spiega_errore_nodo(e, cfg))
        print("ESITO nodo=errore")
        esito |= 1
    else:
        try:
            canali, ok = leggi_canali(iface, cfg)
            mio = iface.myInfo.my_node_num if iface.myInfo else 0
            u = (iface.nodesByNum.get(mio) or {}).get("user", {})
            print(f"  nodo '{u.get('longName', '?')}' (!{mio:08x}) collegato")
            for c in canali.values():
                print(f"  canale {c.indice} '{c.nome}': {'privato' if c.privato else 'pubblico'}"
                      f" -> {'inoltrato' if c.indice in ok else 'ignorato'}")
            ora = time.time()
            recenti = 0
            for num, info in iface.nodesByNum.items():
                pos = info.get("position") or {}
                if num == mio or not (pos.get("latitudeI") or pos.get("longitudeI")):
                    continue
                if (info.get("channel", 0) in ok
                        and ora - float(info.get("lastHeard") or 0) <= cfg.validita_min * 60):
                    recenti += 1
            privati = sum(1 for c in canali.values() if c.privato)
            print(f"  radio con posizione recente sui canali inoltrati: {recenti}")
            print(f"ESITO nodo=ok privati={privati} inoltrati={len(ok)} recenti={recenti}")
        finally:
            try:
                iface.close()
            except Exception:  # noqa
                pass
    if cfg.conversione == "server":
        # dalla 1.27.0: al TAK Server parla il server della rete, qui non c'e' niente da provare
        print("TAK Server: i pacchetti di questo gateway li converte il server della rete, che parla lui con il "
              "TAK Server")
        print("ESITO tak=server")
    else:
        print(f"Controllo il TAK Server {cfg.tak_host}:{cfg.tak_porta}...")
        ok_tak, messaggio = prova_tak(cfg)
        print(("  " if ok_tak else "  ERRORE: ") + messaggio)
        print("ESITO tak=" + ("ok" if ok_tak else "errore"))
        if not ok_tak:
            esito |= 2
    if not verifica_librerie():
        esito |= 4
    return esito


def verifica_librerie() -> bool:
    """La libreria TAK di Meshtastic si carica accanto a quella della radio e converte davvero."""
    print("Controllo la libreria TAK di Meshtastic (chat, segnaposti, forme)...")
    try:
        import meshtastic  # noqa: F401  (va caricata prima, come nel servizio)
        sdk = LibreriaTak()
        sdk.verifica()
    except Exception as e:  # noqa
        print(f"  ERRORE: {type(e).__name__}: {e}")
        print("ESITO librerie=errore")
        return False
    print(f"  meshtastic-tak {sdk.versione}: conversione di prova riuscita")
    print("ESITO librerie=ok")
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gateway Meshtastic <-> TAK Server")
    ap.add_argument("-c", "--config", default=CONFIG_PREDEFINITA, help="file di configurazione")
    ap.add_argument("--prova", action="store_true", help="controlla nodo, TAK Server e librerie, poi esce")
    ap.add_argument("--verifica-librerie", action="store_true", help="controlla solo le librerie, poi esce")
    ap.add_argument("--debug", action="store_true", help="registro dettagliato")
    ap.add_argument("--versione", action="version", version=f"mesh2tak {VERSIONE}")
    ap.add_argument("--codice-controllo", metavar="CHIAVE.pub",
                    help="mostra il codice di controllo di una chiave del gateway (lo usa l'installatore)")
    nodo = ap.add_argument_group("configurazione del nodo (usata dall'installatore)")
    nodo.add_argument("--configura-nodo", metavar="COLLEGAMENTO",
                      help="imposta regione EU 868, nome, ruolo, canale privato; es. tcp:127.0.0.1:4403")
    nodo.add_argument("--nome", default="Gateway CNSAS Varese")
    nodo.add_argument("--nome-breve", default="GTSA")
    nodo.add_argument("--canale", default="CNSAS")
    nodo.add_argument("--ruolo", default="CLIENT")
    nodo.add_argument("--preset", default="",
                      help="velocita' della rete da mettere sulla radio (" + ", ".join(PRESET_AMMESSI)
                           + "); vuoto = resta quella della radio, su una radio nuova " + PRESET_RETE)
    nodo.add_argument("--posizione", default="", help="lat,lon[,quota] della posizione fissa")
    nodo.add_argument("--file-link", default="", help="dove salvare il link del canale")
    nodo.add_argument("--chiave-canale-file", default="",
                      help="file con la chiave (base64) del canale della squadra: il primario prende --canale e questa chiave")
    nodo.add_argument("--parti", default="tutto",
                      help="cosa sistemare sulla radio: tutto, nessuna o un elenco tra " + ", ".join(PARTI_NODO)
                           + " (dalla 1.13.0 gli aggiornamenti non cambiano la radio)")
    nodo.add_argument("--riavvia-nodo", metavar="COLLEGAMENTO",
                      help="riavvia la radio (quella USB: meshtasticd si riavvia con systemctl), poi esce")
    args = ap.parse_args(argv)

    if args.codice_controllo:
        try:
            with open(args.codice_controllo, encoding="utf-8") as f:
                print(codice_controllo(impronta_chiave(f.read())))
            return 0
        except (OSError, ValueError) as e:
            print(f"ERRORE: {e}", file=sys.stderr)
            return 1

    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(levelname)s %(message)s", stream=sys.stdout)
    # La libreria meshtastic scrive messaggi tecnici (anche "reconnecting" quando non si ricollega):
    # lo stato del collegamento lo racconta gia' questo programma.
    logging.getLogger("meshtastic").setLevel(logging.DEBUG if args.debug else logging.CRITICAL)

    if args.verifica_librerie:
        return 0 if verifica_librerie() else 1

    if args.riavvia_nodo:
        return riavvia_nodo(args.riavvia_nodo)

    if args.configura_nodo:
        if len(args.canale.encode("utf-8")) > 11:
            print("ERRORE: il nome del canale puo' avere al massimo 11 caratteri")
            return 2
        try:
            parti = leggi_parti(args.parti)
        except ValueError as e:
            print(f"ERRORE: {e}")
            print("ESITO configurazione=errore")
            return 2
        preset = args.preset.strip().upper().replace("-", "_")
        if preset and preset not in PRESET_AMMESSI:
            print(f"ERRORE: velocita' della rete '{args.preset}' non valida (si puo' scegliere: {', '.join(PRESET_AMMESSI)})")
            print("ESITO configurazione=errore")
            return 2
        posizione = None
        if args.posizione.strip():
            try:
                posizione = _leggi_posizione(args.posizione)
            except ValueError as e:
                print(f"ERRORE: posizione non valida ({e})")
                return 2
        chiave = None
        if args.chiave_canale_file:
            try:
                chiave = leggi_chiave_canale(open(args.chiave_canale_file, encoding="utf-8").read())
            except (OSError, ValueError) as e:
                print(f"ERRORE: chiave del canale non valida ({e})")
                print("ESITO configurazione=errore")
                return 2
        return configura_nodo(args.configura_nodo, args.nome.strip(), args.nome_breve.strip()[:4],
                              args.canale.strip(), args.ruolo.strip().upper(), posizione,
                              args.file_link or None, chiave_canale=chiave, parti=parti, preset=preset)

    try:
        cfg = carica_config(args.config)
    except ErroreConfig as e:
        log.error("Configurazione: %s", e)
        return 78  # EX_CONFIG: systemd non insiste a riavviare un servizio mal configurato

    if args.prova:
        return prova(cfg)

    try:
        from pubsub import pub
    except ImportError as e:
        log.error("Libreria mancante (%s): rifai l'installazione", e)
        return 1

    try:
        import meshtastic  # noqa: F401  (prima la libreria della radio, poi quella TAK)
        sdk: Optional[LibreriaTak] = LibreriaTak()
    except Exception as e:  # noqa
        sdk = None
        log.error("Libreria TAK di Meshtastic non disponibile (%s): passano solo le posizioni delle radio, "
                  "niente ATAK/TAK Aware, chat e oggetti. Rifai l'installazione", e)

    nel_server = cfg.conversione == "server"
    if nel_server:
        tak = TakNelServer(cfg.conversione_errore)
    else:
        try:
            tak = ClienteTAK(cfg)
        except (ssl.SSLError, OSError) as e:
            log.error("Certificato o chiave del gateway non leggibili (%s): rifai l'installazione", e)
            return 78
    ponte = Ponte(cfg, tak, sdk)
    ponte.icone = IconeMappa(os.path.join(cfg.accesso_cartella_stato, "icone.json"))
    ponte.copertura = Copertura(os.path.join(cfg.accesso_cartella_stato, "copertura.json"),
                                 solo_squadra=cfg.canali.strip().lower() == "squadra")
    ponte.squadra = RadioSquadra(os.path.join(cfg.accesso_cartella_stato, "radio-squadra.json"))
    ponte.storico = Storico(os.path.join(cfg.accesso_cartella_stato, "storico.json"))
    tak.su_evento = ponte.su_evento_tak
    if os.environ.get("MESH2TAK_ATTESE"):  # solo per le prove automatiche: attese piu' brevi
        f = float(os.environ["MESH2TAK_ATTESE"])
        for nome in ("ATTESA_VERSO_SERVER", "ATTESA_VERSO_RADIO", "ATTESA_VERSO_RADIO_ALLARME"):
            setattr(ponte, nome, tuple(x * f for x in getattr(Ponte, nome)))
        ponte.SPAZIO_TRA_INVII_S = Ponte.SPAZIO_TRA_INVII_S * f
    pub.subscribe(ponte.su_pacchetto, "meshtastic.receive")
    pub.subscribe(ponte.su_perdita, "meshtastic.connection.lost")

    fermo = threading.Event()

    def _ferma(_sig, _frame):
        fermo.set()
        ponte.persa.set()

    signal.signal(signal.SIGTERM, _ferma)
    signal.signal(signal.SIGINT, _ferma)

    if nel_server:
        log.info("mesh2tak %s avviato: i pacchetti li converte il server della rete %s (che parla lui con il TAK "
                 "Server), %s, canali '%s'", VERSIONE, cfg.accesso_rete or "?",
                 descrivi_collegamento(cfg.collegamento), cfg.canali)
        if cfg.conversione_errore:
            log.error("Conversione nel server: %s", cfg.conversione_errore)
    else:
        log.info("mesh2tak %s avviato: TAK Server %s:%d, %s, canali '%s'", VERSIONE, cfg.tak_host,
                 cfg.tak_porta, descrivi_collegamento(cfg.collegamento), cfg.canali)
        log.info("Posizioni: inoltrate appena arrivano, ripetute al TAK Server ogni %g minuti finche' valide "
                 "(%g minuti dall'ultimo segnale); riepilogo ogni ora", cfg.aggiornamento_min, cfg.validita_min)
    if sdk is not None and not nel_server:
        log.info("Libreria TAK meshtastic-tak %s; dal TAK Server alle radio: %s", sdk.versione,
                 f"chat e oggetti, al massimo {cfg.tempo_radio_percento:g}% del tempo radio"
                 if cfg.invio_radio else "disattivato (invio = no)")
    solo_ascolto = cfg.collegamento.startswith("inoltro:")   # sul server: la radio e' di un gateway che inoltra
    tak.avvia()
    ponte.avvia_uscite()
    pausa = Pausa()
    gestione: Optional[Gestione] = None
    if cfg.gestione_attiva:
        try:
            gestione = Gestione(cfg, pausa, ponte.tz)
            if not solo_ascolto:
                gestione.radio = GestioneRadio(ponte)
            gestione.icone = ponte.imposta_icone
            gestione.copertura = ponte.copertura_per_la_pagina
            gestione.storico = ponte.storico_per_la_pagina      # (1.35.0) solo i ripetitori della squadra
            gestione.avvia()
            if gestione.nodo_pagina:
                dove = [f"pagina nel browser sulla porta {cfg.gestione_porta_pagina}"] if cfg.gestione_porta_pagina else []
                if cfg.gestione_porta_app:
                    dove.append(f"app Meshtastic via Wi-Fi sulla porta {cfg.gestione_porta_app}")
                log.info("Gestione del nodo: %s. Mentre la si usa il gateway va in pausa da solo", ", ".join(dove))
            else:
                log.info("Stato del gateway per la pagina della rete sulla porta %d (radio USB: la radio si gestisce "
                         "dall'app Meshtastic)", cfg.gestione_porta_pagina)
        except Exception as e:  # noqa
            log.error("Gestione del nodo non avviata (%s): il gateway lavora lo stesso", e)
            gestione = None

    # dalla 1.27.0, conversione nel server: i pacchetti (e le richieste di trasmettere) passano da una porta che
    # ascolta solo qui, e che il tunnel verso il server della rete porta la'. Se non parte, la pagina lo dice.
    if nel_server and not cfg.conversione_errore:
        try:
            pacchetti = Inoltro(cfg.pacchetti_porta)
            pacchetti.principale = True
            pacchetti.trasmetti = ponte.trasmetti_per_il_server
            pacchetti.riferisci = ponte.riferito_dal_server
            pacchetti.aggiunte = lambda: per_il_convertitore(cfg, ponte)
            pacchetti.avvia()
            ponte.pacchetti = pacchetti
        except Exception as e:  # noqa
            cfg.conversione_errore = f"la porta dei pacchetti per il server non si apre ({e})"
            tak = ponte.tak = TakNelServer(cfg.conversione_errore)
            log.error("Conversione nel server: %s", cfg.conversione_errore)
    accesso: Optional[AccessoEsterno] = None
    if cfg.accesso_errore:
        log.error("Accesso da internet spento: %s. Il gateway lavora lo stesso", cfg.accesso_errore)
    elif cfg.accesso_attivo:
        if gestione is None or not cfg.gestione_porta_pagina:
            log.error("Accesso da internet spento: la pagina del gateway non e' partita")
        else:
            try:
                accesso = AccessoEsterno(cfg, cfg.gestione_porta_pagina,
                                         porta_pacchetti=cfg.pacchetti_porta if ponte.pacchetti is not None else 0)
                accesso.avvia()
                log.info("Accesso da internet: gateway '%s' sulla pagina della rete %s", cfg.accesso_nome,
                         cfg.accesso_rete)
            except Exception as e:  # noqa
                log.error("Accesso da internet non avviato (%s): il gateway lavora lo stesso", e)
                accesso = None
    # dalla 1.23.0: una copia dei pacchetti ricevuti anche ad altri server. Spento se in [inoltro] non c'e' niente;
    # se qualcosa qui non parte, il lavoro di sempre continua.
    inoltro: Optional[Inoltro] = None
    tunnel_inoltro: List[AccessoEsterno] = []
    altri: List[AltroServer] = []
    completo = cfg.inoltro_completo and bool(cfg.inoltro_reti)
    if completo and (gestione is None or not cfg.gestione_porta_pagina):
        completo = False
        log.error("Altri server con tutte le funzioni ('completo = si'): serve la pagina del gateway, che non e' "
                  "partita. Ricevono solo la copia dei pacchetti")
    if cfg.inoltro_errore:
        log.error("Inoltro verso altri server spento: %s. Il gateway lavora lo stesso", cfg.inoltro_errore)
    elif completo:
        # dalla 1.31.0: gli altri server hanno tutte le funzioni. Per ognuno una porta dei pacchetti (come quella
        # del server della rete quando converte lui, ma con il tempo radio degli altri) e la pagina del gateway su
        # una porta sua; il tunnel le porta la'. I tunnel partono piu' sotto, quando lo stato e' pronto.
        try:
            for i, rete in enumerate(cfg.inoltro_reti):
                porta_pacchetti, _ = cfg.porte_per_un_altro(i)
                porta = Inoltro(porta_pacchetti)
                altro = AltroServer(rete, porta)
                porta.principale = True
                porta.trasmetti = lambda filo: ponte.trasmetti_per_il_server(filo, ascolto=True)
                porta.riferisci = altro.riferito
                porta.aggiunte = lambda: per_il_convertitore(cfg, ponte, per_un_altro=True)
                porta.avvia()
                altri.append(altro)
                ponte.per_altri.append(porta)
            if ponte.quota_degli_altri() < 0.1:
                log.warning("Altri server: con tempo_radio_percento = %g non resta tempo radio per loro (in tutto al "
                            "massimo il 10%%): vedono e comandano, ma verso le radio non trasmettono",
                            cfg.tempo_radio_percento)
        except Exception as e:  # noqa
            log.error("Altri server con tutte le funzioni non avviati (%s): il gateway lavora lo stesso", e)
            for altro in altri:
                try:
                    altro.porta.ferma()
                except Exception:  # noqa
                    pass
            altri, ponte.per_altri = [], []
            cfg.inoltro_errore = f"non avviato: {e}"
    elif cfg.inoltro_reti:
        try:
            inoltro = Inoltro(cfg.inoltro_porta)
            altri_trasmettono = cfg.inoltro_trasmette
            if altri_trasmettono and ponte.quota_degli_altri() < 0.1:
                # (dalla 1.30.1) il gateway usa gia' tutto il 10% di legge: per gli altri non resta tempo radio
                altri_trasmettono = False
                log.warning("Inoltro: 'trasmette = si', ma con tempo_radio_percento = %g non resta tempo radio per "
                            "gli altri server (in tutto al massimo il 10%%): ascoltano soltanto",
                            cfg.tempo_radio_percento)
            if altri_trasmettono:
                # dalla 1.30.0: anche gli altri server possono far trasmettere alle radio (tetto di tempo a parte;
                # dalla 1.30.1 il tetto e' quello che dice quota_degli_altri, e lo sa anche chi trasmette)
                inoltro.trasmetti = lambda filo: ponte.trasmetti_per_il_server(filo, ascolto=True)
                inoltro.radio = lambda: {"invio": cfg.invio_radio,
                                         "tempo_radio_percento": round(ponte.quota_degli_altri(), 2)}
            inoltro.avvia()
            for rete in cfg.inoltro_reti:
                t = AccessoEsterno(cfg, cfg.inoltro_porta, rete=rete, inoltro=True)
                t.avvia()
                tunnel_inoltro.append(t)
            ponte.inoltro = inoltro
            log.info("Inoltro: una copia dei pacchetti ricevuti dalla radio va anche a %s (%s)", ", ".join(cfg.inoltro_reti),
                     f"possono anche far trasmettere alle radio pacchetti TAK, dentro il loro tetto di tempo radio "
                     f"({ponte.quota_degli_altri():g}%)"
                     if altri_trasmettono else "solo ascolto: da li' non si comanda ne' il gateway ne' la radio")
        except Exception as e:  # noqa
            log.error("Inoltro verso altri server non avviato (%s): il gateway lavora lo stesso", e)
            # (dalla 1.25.0) niente a meta': quello che era gia' partito si ferma, e lo stato dice "nessun inoltro"
            for t in tunnel_inoltro:
                try:
                    t.ferma()
                except Exception:  # noqa
                    pass
            tunnel_inoltro = []
            if inoltro is not None:
                try:
                    inoltro.ferma()
                except Exception:  # noqa
                    pass
            inoltro = ponte.inoltro = None
            cfg.inoltro_errore = f"non avviato: {e}"
    avviato = time.time()
    sistema: Optional[Sistema] = None
    if not solo_ascolto:
        sistema = Sistema()
        threading.Thread(target=sistema.ciclo, args=(fermo,), name="sistema", daemon=True).start()
    if gestione is not None:
        gestione.fornisci_stato = lambda: stato_per_la_rete(cfg, ponte, tak, gestione, accesso, avviato, sistema,
                                                            inoltro, tunnel_inoltro)
        for i, altro in enumerate(altri):
            porta_pacchetti, porta_pagina = cfg.porte_per_un_altro(i)
            try:
                gestione.avvia_pagina_per(
                    porta_pagina, lambda altro=altro: stato_per_un_altro_server(gestione.fornisci_stato(), cfg, altro))
                altro.accesso = AccessoEsterno(cfg, porta_pagina, rete=altro.rete, porta_pacchetti=porta_pacchetti,
                                               secondario=True)
                altro.accesso.avvia()
                tunnel_inoltro.append(altro.accesso)
                log.info("Server %s: ha tutte le funzioni del server principale (pagina, comandi, trasmissione alle "
                         "radio con il tempo radio degli altri server, %g%%). Restano del principale il certificato "
                         "del TAK Server del gateway, chi converte e l'elenco degli altri server", altro.rete,
                         ponte.quota_degli_altri())
            except Exception as e:  # noqa
                log.error("Server %s non collegato (%s): il gateway lavora lo stesso", altro.rete, e)

    def aspetta(secondi: float) -> bool:
        """Attesa prima di riprovare, interrotta da una pausa; True se il ponte si deve fermare."""
        fine = time.time() + secondi
        while not fermo.is_set() and not pausa.attiva:
            resta = fine - time.time()
            if resta <= 0:
                break
            fermo.wait(min(resta, 1.0))
        return fermo.is_set()

    attesa = 0
    attesa_remota = 3.0 * float(os.environ.get("MESH2TAK_ATTESE") or 1)   # (nelle prove automatiche: piu' breve)
    remoto_avvisato = False
    principale_avvisato = False
    trasmette_avvisato = False
    prossimo_rapporto = 0.0
    while not fermo.is_set():
        if pausa.attiva:
            pausa.rilasciato.set()   # il nodo e' libero: la pagina puo' usarlo
            while pausa.attiva and not fermo.is_set():
                fermo.wait(0.5)
            ponte.nota_ponte = None
            attesa = 0
            continue
        if attesa and aspetta(attesa):
            break
        if pausa.attiva:
            continue
        try:
            iface = apri_interfaccia(cfg)
        except Exception as e:  # noqa
            if solo_ascolto:
                # il gateway non e' (ancora) collegato a questo server: si riprova spesso, costa nulla, e lo si
                # dice una volta sola
                attesa = attesa_remota
                if isinstance(e, GatewayInPausa) and ponte.nota_ponte != e.nota:
                    ponte.annuncia_pausa(e.nota)      # (conversione nel server) lo si legge nel gateway sulla mappa
                if not remoto_avvisato:
                    remoto_avvisato = True
                    log.info("In attesa del gateway: %s", spiega_errore_nodo(e, cfg))
                continue
            attesa = min(max(attesa * 2, 10), 120)
            log.error("Nodo Meshtastic: %s. Riprovo tra %d s", spiega_errore_nodo(e, cfg), attesa)
            continue
        remoto_avvisato = False
        principale = solo_ascolto and getattr(iface, "principale", False)
        trasmette = solo_ascolto and not principale and getattr(iface, "trasmette", False)
        if solo_ascolto and not principale:
            cfg.invio_radio = False       # gateway in ascolto: verso le sue radio non si manda niente...
            if trasmette:
                # ...a meno che (dalla 1.30.0) il gateway lo permetta: allora con i suoi limiti, che il Raspberry
                # comunque fa rispettare
                r = getattr(iface, "radio_gateway", None) or {}
                cfg.invio_radio = r.get("invio") is True
                t = r.get("tempo_radio_percento")
                if isinstance(t, (int, float)) and not isinstance(t, bool) and 0.1 <= t <= 10:
                    cfg.tempo_radio_percento = float(t)
            ponte.ascolto_trasmette = bool(trasmette and cfg.invio_radio and sdk is not None)
            if trasmette and not trasmette_avvisato:
                trasmette_avvisato = True
                log.info("Il gateway (mesh2tak %s) lascia trasmettere anche a questo server: verso le radio %s",
                         getattr(iface, "versione_gateway", "?") or "?",
                         f"chat e oggetti, al massimo {cfg.tempo_radio_percento:g}% del tempo radio"
                         if ponte.ascolto_trasmette else "niente (invio spento sul gateway)")
        if principale:
            # dalla 1.27.0: il gateway ha affidato la conversione a questo server. Impostazioni e icone sono le sue
            # (si cambiano dalla pagina della rete, come sempre), e quello che arriva dal TAK Server per le radio lo
            # trasmette lui.
            ponte.nota_ponte = None
            applica_dal_gateway(cfg, ponte, iface.extra)
            iface.su_extra = lambda extra: applica_dal_gateway(cfg, ponte, extra)
            if not principale_avvisato:
                principale_avvisato = True
                log.info("Il gateway (mesh2tak %s) ha affidato la conversione a questo server: verso le radio %s",
                         getattr(iface, "versione_gateway", "?") or "?",
                         f"chat e oggetti, al massimo {cfg.tempo_radio_percento:g}% del tempo radio"
                         if cfg.invio_radio and sdk is not None else "niente (invio spento sul gateway)")
        if pausa.attiva:   # chiesta mentre ci si collegava
            try:
                iface.close()
            except Exception:  # noqa
                pass
            continue
        inizio = time.time()
        intervallo = min(15.0, cfg.aggiornamento_min * 30)
        try:
            ponte.collega(iface)
            prossima = time.time() + intervallo
            while not fermo.is_set() and not pausa.attiva and not ponte.persa.wait(timeout=0.5):
                if time.time() >= prossima:
                    ponte.manutenzione()
                    prossima = time.time() + intervallo
                if principale and time.time() >= prossimo_rapporto:
                    prossimo_rapporto = time.time() + RAPPORTO_OGNI_S
                    try:
                        iface.riferisci(rapporto_del_convertitore(cfg, ponte, tak))
                    except Exception as e:  # noqa: lo si ridice al prossimo giro
                        log.debug("Notizie al gateway non arrivate (%s)", e)
            if pausa.attiva and not fermo.is_set():
                ponte.annuncia_pausa(pausa.nota)
        finally:
            ponte.scollega()
            try:
                iface.close()
            except Exception:  # noqa
                pass
        if fermo.is_set():
            break
        if pausa.attiva:
            continue   # nessuna attesa: alla fine della pausa il ponte si ricollega subito
        durata = time.time() - inizio
        attesa = cfg.riconnessione_nodo_s if durata > 300 else min(max(attesa * 2, cfg.riconnessione_nodo_s), 900)
        if solo_ascolto:
            attesa = attesa_remota
            log.info("Il gateway che inoltra si e' riavviato, ricollegato alla radio o non risponde: lo aspetto")
        elif cfg.collegamento.startswith("serial"):
            log.warning("La radio USB si e' scollegata dopo %d s: riprovo tra %d s", durata, attesa)
        else:
            log.warning("Il nodo Meshtastic ha chiuso il collegamento dopo %d s. Succede anche quando un'altra "
                        "app si collega al Raspberry via rete: riprovo tra %d s", durata, attesa)
    log.info("Arresto in corso")
    if accesso is not None:
        accesso.ferma()
    for t in tunnel_inoltro:
        t.ferma()
    if inoltro is not None:
        inoltro.ferma()
    if ponte.pacchetti is not None:
        ponte.pacchetti.ferma()
    for porta in ponte.per_altri:
        porta.ferma()
    if gestione is not None:
        gestione.ferma()
    ponte.ferma_uscite()
    ponte.copertura.salva(subito=True)
    ponte.squadra.salva(subito=True)
    ponte.storico.salva(subito=True)
    tak.ferma()
    return 0


if __name__ == "__main__":
    sys.exit(main())
