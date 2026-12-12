# --------------------------------------------------------------------------
# Pagina della rete e registrazioni per i Raspberry
# --------------------------------------------------------------------------

def risorsa(nome: str, incorporata: str) -> bytes:
    if not incorporata.startswith("@" "@"):   # (scritto cosi' perche' build.py non lo scambi per un segnaposto)
        return base64.b64decode(incorporata)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pagina", nome), "rb") as f:
        return f.read()   # prove: file accanto allo script


# ---- L'aspetto di chi ospita la pagina (dalla 1.32.0) ----
# Di suo la pagina ha i suoi colori (chiari o scuri come il dispositivo di chi guarda), il suo carattere e la sua forma.
# Dentro uno stack che pubblica il suo aspetto (un file JSON) prende quello, cosi' e' uguale alle altre sue pagine:
# una o due serie di nove colori (con due, in fondo alla pagina si sceglie) e, se ci sono, carattere, grandezza del
# testo, arrotondamento dei riquadri e la figura della pagina. Si legge ogni volta che la pagina viene riscritta.
# Dalla 1.33.0 anche i file del carattere ("caratteri"): la pagina non li ha, glieli da' lo stack dalla sua cartella,
# e la pagina li consegna dal suo indirizzo. Niente si prende da internet.
TEMA_COLORI = ("fondo", "carta", "bordo", "testo", "tenue", "accento", "bene", "avviso", "male")
TEMA_SERIE = ("scuro", "chiaro")
TEMA_MASSIMO = 16384
ICONA_MASSIMA = 65536
RE_COLORE = re.compile(r"^#[0-9a-fA-F]{6}$")
RE_CARATTERE = re.compile(r"^[A-Za-z0-9 ,\"'_-]{1,200}$")
RE_ICONA_DEL_TEMA = re.compile(r"^[a-z0-9][a-z0-9_-]*(/[a-z0-9][a-z0-9._-]*)*\.svg$")
# in una figura presa da fuori: niente programmi, niente pezzi di pagina, niente indirizzi che portano altrove
RE_FIGURA_VIETATA = re.compile(r"<\s*script|<\s*foreignObject|javascript:|\son[a-z]+\s*=|href\s*=\s*[\"'](?!#)|"
                               r"url\(\s*[\"']?(?!#)|<!ENTITY|<\s*(iframe|object|embed|image|use)\b", re.I)
RE_FAMIGLIA = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,59}$")
# un file dentro la cartella dell'aspetto: ogni pezzo del percorso comincia con una lettera o una cifra (niente "..")
RE_FILE_CARATTERE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_-]{0,40}/){0,3}[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.woff2$")
RE_PESO = re.compile(r"^[1-9]00( [1-9]00)?$")
CARATTERI_MASSIMI = 4
CARATTERE_MASSIMO = 262144                    # un file di carattere: i due dello stack sono 48 e 26 kB
CARATTERI_SITO = SITO_DIR + "/caratteri"      # dove la pagina li trova: caratteri/<file> (root)
MISURE_DEL_TEMA = {"dimensione": (13, 20), "raggio": (0, 24)}      # in px: grandezza del testo, arrotondamento
SEGNAPOSTO_TEMA = "<!--i colori di chi ospita la pagina-->"
APERTURA_PAGINA = '<html lang="it">'


def controlla_tema(d) -> dict:
    """L'aspetto, controllato: {"predefinito": serie, serie: {nome: "#rrggbb"}} e, se ci sono, "carattere",
    "dimensione", "raggio", "icona". Quello che c'e' nel file finisce nella pagina: colori scritti per esteso, un
    elenco di caratteri senza altro, numeri dentro limiti sensati."""
    if not isinstance(d, dict) or d.get("formato") != 1:
        raise Errore("non e' un aspetto che questa versione conosce (formato 1)")
    tema: dict = {}
    for serie in TEMA_SERIE:
        colori = d.get(serie)
        if colori is None:
            continue
        if not isinstance(colori, dict):
            raise Errore(f"la serie '{serie}' non e' un elenco di colori")
        for nome in TEMA_COLORI:
            if not isinstance(colori.get(nome), str) or not RE_COLORE.match(colori[nome]):
                raise Errore(f"nella serie '{serie}' il colore '{nome}' manca o non e' scritto come #rrggbb")
        tema[serie] = {nome: colori[nome].lower() for nome in TEMA_COLORI}
    if d.get("predefinito") not in tema:
        raise Errore("'predefinito' deve essere una delle serie presenti (scuro o chiaro)")
    tema["predefinito"] = d["predefinito"]
    if d.get("carattere") is not None:
        if not isinstance(d["carattere"], str) or not RE_CARATTERE.match(d["carattere"]) \
                or d["carattere"].count('"') % 2 or d["carattere"].count("'") % 2:
            raise Errore("'carattere' deve essere un elenco di nomi di caratteri, come in un foglio di stile")
        tema["carattere"] = d["carattere"].strip()
    if d.get("carattere_fisso") is not None:       # dalla 1.33.0: per indirizzi, chiavi e comandi
        v = d["carattere_fisso"]
        if not isinstance(v, str) or not RE_CARATTERE.match(v) or v.count('"') % 2 or v.count("'") % 2:
            raise Errore("'carattere_fisso' deve essere un elenco di nomi di caratteri, come in un foglio di stile")
        tema["carattere_fisso"] = v.strip()
    if d.get("caratteri") is not None:             # dalla 1.33.0: i file dei caratteri nominati qui sopra
        elenco = d["caratteri"]
        if not isinstance(elenco, list) or len(elenco) > CARATTERI_MASSIMI:
            raise Errore(f"'caratteri' deve essere un elenco di al piu' {CARATTERI_MASSIMI} file")
        tema["caratteri"] = []
        for x in elenco:
            if not isinstance(x, dict) or not isinstance(x.get("famiglia"), str) or not RE_FAMIGLIA.match(x["famiglia"]) \
                    or not isinstance(x.get("file"), str) or not RE_FILE_CARATTERE.match(x["file"]) \
                    or not isinstance(x.get("peso", "400"), str) or not RE_PESO.match(x.get("peso", "400")):
                raise Errore("in 'caratteri' ogni voce ha 'famiglia' (il nome), 'file' (un .woff2 nella cartella "
                             "dell'aspetto, es. caratteri/testo.woff2) e 'peso' (es. 400, oppure 200 800)")
            tema["caratteri"].append({"famiglia": x["famiglia"], "file": x["file"], "peso": x.get("peso", "400")})
        if len({os.path.basename(x["file"]) for x in tema["caratteri"]}) != len(tema["caratteri"]):
            raise Errore("in 'caratteri' due file hanno lo stesso nome")
    for nome, (minimo, massimo) in MISURE_DEL_TEMA.items():
        v = d.get(nome)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not minimo <= v <= massimo:
            raise Errore(f"'{nome}' deve essere un numero tra {minimo} e {massimo}")
        tema[nome] = round(float(v), 1)
    if d.get("icona") is not None:
        if not isinstance(d["icona"], str) or not RE_ICONA_DEL_TEMA.match(d["icona"]):
            raise Errore("'icona' deve essere un file .svg nella cartella dell'aspetto, es. icone/rete.svg")
        tema["icona"] = d["icona"]
    return tema


def figura_del_tema(percorso: str) -> str:
    """La figura della pagina data dallo stack: un disegno SVG e nient'altro."""
    if os.path.getsize(percorso) > ICONA_MASSIMA:
        raise Errore("la figura e' troppo grande")
    with open(percorso, encoding="utf-8") as f:
        testo = f.read()
    if not re.match(r"^\s*(<\?xml[^>]*\?>\s*)?<svg[\s>]", testo) or RE_FIGURA_VIETATA.search(testo):
        raise Errore("la figura non e' un disegno SVG semplice (senza programmi e senza cose prese da fuori)")
    return testo


def carattere_del_tema(percorso: str) -> bytes:
    """Un file di carattere dato dallo stack: un woff2, non troppo grande."""
    if os.path.getsize(percorso) > CARATTERE_MASSIMO:
        raise Errore(f"{os.path.basename(percorso)} e' troppo grande")
    with open(percorso, "rb") as f:
        dati = f.read()
    if dati[:4] != b"wOF2":
        raise Errore(f"{os.path.basename(percorso)} non e' un carattere woff2")
    return dati


def leggi_tema(imp) -> Optional[dict]:
    """L'aspetto di chi ospita la pagina, o None (accanto a infra-TAK, o se lo stack non ne pubblica). Un file
    sbagliato non ferma niente: lo dice, e la pagina resta con il suo aspetto. In "figura" il disegno della pagina."""
    percorso = imp.tema() if hasattr(imp, "tema") else ""
    if not percorso or not os.path.isfile(percorso):
        return None
    try:
        if os.path.getsize(percorso) > TEMA_MASSIMO:
            raise Errore("e' troppo grande")
        with open(percorso, encoding="utf-8") as f:
            tema = controlla_tema(json.load(f))
        if tema.get("icona"):
            tema["figura"] = figura_del_tema(os.path.join(os.path.dirname(percorso), tema["icona"]))
        if tema.get("caratteri"):
            # i caratteri sono un di piu': se un file manca o non e' un carattere la pagina prende il resto dell'aspetto
            # e scrive con i caratteri del dispositivo (quelli che seguono nell'elenco "carattere")
            try:
                tema["file_dei_caratteri"] = {os.path.basename(x["file"]):
                                              carattere_del_tema(os.path.join(os.path.dirname(percorso), x["file"]))
                                              for x in tema["caratteri"]}
            except (OSError, Errore) as e:
                avviso(f"i caratteri dello stack non si possono usare: {e}. La pagina scrive con quelli del dispositivo")
        return tema
    except (OSError, ValueError, Errore) as e:
        avviso(f"l'aspetto dello stack ({percorso}) non si puo' usare: {e}. La pagina resta con il suo")
        return None


def _miscela(sopra: str, sotto: str, quanto: float) -> str:
    """Un colore steso sopra un altro con quella opacita' (per i fondi tenui degli avvisi)."""
    a, b = (int(sopra[i:i + 2], 16) for i in (1, 3, 5)), (int(sotto[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x * quanto + y * (1 - quanto)):02x}" for x, y in zip(a, b))


def variabili_del_tema(c: dict, serie: str) -> str:
    """I nove colori dell'aspetto nei nomi che usa il foglio di stile della pagina."""
    v = {"neve": c["fondo"], "carta": c["carta"], "granito": c["testo"], "ardesia": c["tenue"], "nebbia": c["bordo"],
         "lago": c["accento"], "lago-tenue": _miscela(c["accento"], c["carta"], 0.16),
         "curve": _miscela(c["tenue"], c["fondo"], 0.16), "larice": c["bene"], "ambra": c["avviso"],
         "ambra-tenue": _miscela(c["avviso"], c["carta"], 0.16), "soccorso": c["male"],
         "soccorso-tenue": _miscela(c["male"], c["carta"], 0.16)}
    return "".join(f"--{nome}:{valore};" for nome, valore in v.items()) + \
        f"color-scheme:{'dark' if serie == 'scuro' else 'light'}"


def pagina_con_il_tema(pagina: str, tema: Optional[dict]) -> str:
    """La pagina con l'aspetto di chi la ospita al posto del segnaposto (o senza niente: il suo)."""
    if not tema:
        return pagina.replace(SEGNAPOSTO_TEMA, "")
    predefinito = tema["predefinito"]
    altro = next((s for s in TEMA_SERIE if s != predefinito and s in tema), "")
    misure = ""
    if tema.get("carattere"):
        misure += f"--testo:{tema['carattere']};--titoli:{tema['carattere']};"
    if tema.get("carattere_fisso"):
        misure += f"--fisso:{tema['carattere_fisso']};"
    # i file dei caratteri che lo stack ha dato: la pagina li prende da se stessa (caratteri/<file>)
    presenti = tema.get("file_dei_caratteri") or {}
    facce = [f'@font-face{{font-family:"{x["famiglia"]}";font-style:normal;font-weight:{x["peso"]};font-display:swap;'
             f'src:url("caratteri/{os.path.basename(x["file"])}") format("woff2")}}'
             for x in tema.get("caratteri") or [] if os.path.basename(x["file"]) in presenti]
    for nome, variabile in (("dimensione", "corpo"), ("raggio", "raggio")):
        if nome in tema:
            misure += f"--{variabile}:{tema[nome]:g}px;"
    regole = facce + [":root{" + misure + variabili_del_tema(tema[predefinito], predefinito) + "}"]
    regole += [f'html[data-tema="{s}"]{{' + variabili_del_tema(tema[s], s) + "}" for s in TEMA_SERIE if s in tema]
    # la scelta fatta in fondo alla pagina si applica subito, prima che la pagina si disegni
    ricorda = ('<script>try{var t=localStorage.getItem("rete-tema");if(t==="scuro"||t==="chiaro")'
               'document.documentElement.setAttribute("data-tema",t)}catch(e){}</script>') if altro else ""
    blocco = (f'<style id="tema-ospite" data-predefinito="{predefinito}" data-altro="{altro}">\n'
              + "\n".join(regole) + "\n</style>" + ricorda)
    # data-ospite: la pagina prende anche la forma delle pagine di chi la ospita (vedi in fondo al foglio di stile)
    return pagina.replace(APERTURA_PAGINA, APERTURA_PAGINA[:-1] + " data-ospite>", 1).replace(SEGNAPOSTO_TEMA, blocco)


def scrivi_caratteri(file: Dict[str, bytes]) -> None:
    """I file dei caratteri dello stack accanto alla pagina (caratteri/<file>); quelli che non servono piu' si tolgono."""
    cartella = P(CARATTERI_SITO)
    if not file and not os.path.isdir(cartella):
        return
    os.makedirs(cartella, exist_ok=True)
    os.chmod(cartella, 0o755)
    for vecchio in os.listdir(cartella):
        if vecchio not in file:
            togli(os.path.join(cartella, vecchio))
    for nome, dati in file.items():
        percorso = os.path.join(cartella, nome)
        try:
            with open(percorso, "rb") as f:
                uguale = f.read() == dati
        except OSError:
            uguale = False
        if not uguale:
            with open(percorso + ".nuovo", "wb") as f:
                f.write(dati)
            os.replace(percorso + ".nuovo", percorso)
        os.chmod(percorso, 0o644)


def scrivi_sito(imp: Impostazioni, reg: dict) -> None:
    os.makedirs(P(SITO_DIR), exist_ok=True)
    os.makedirs(P(ACCESSO_DIR), exist_ok=True)
    for d in (P(WEB_DIR), P(SITO_DIR), P(ACCESSO_DIR)):
        os.chmod(d, 0o755)
    tema = leggi_tema(imp)
    scrivi(P(SITO_DIR + "/index.html"), pagina_con_il_tema(risorsa("index.html", PAGINA_B64).decode("utf-8"), tema))
    # la figura della pagina (scheda del browser e, con l'aspetto dello stack, accanto al titolo): quella dello
    # stack se ne da' una, se no la sua
    scrivi(P(SITO_DIR + "/icona.svg"), (tema or {}).get("figura") or risorsa("icona.svg", ICONA_B64).decode("utf-8"))
    scrivi_caratteri((tema or {}).get("file_dei_caratteri") or {})
    # "indirizzo": la gestione del nodo di ogni gateway da internet; con lo stack takit non c'e' (dalla 1.21.0)
    # "conversione" (dalla 1.27.0): i pacchetti di questo gateway li converte questo server; "conversione_via":
    # gli e' stato chiesto di tornare a convertire da solo, e il convertitore resta acceso finche' non lo fa
    ponti = [dict({"nome": n, "indirizzo": imp.url(n) if imp.pagine_dei_gateway and not p.get("ascolto") else "",
                   "stato": f"stato/{n}.json", "aggiunto": p.get("aggiunto", "")},
                  **({"ascolto": True} if p.get("ascolto") else {}),
                  **({"conversione": True} if nel_server(p) else {}),
                  **({"conversione_via": True} if nel_server(p) and p.get("conversione_via") else {}))
             for n, p in sorted(reg["ponti"].items())]
    sito = {"formato": 1, "dominio": imp.dominio, "versione": VERSIONE, "piattaforma": imp.tipo, "ponti": ponti}
    if imp.tipo == TAKIT_STACK:
        sito["tak"] = imp.tak()       # il TAK Server dello stack: la pagina lo propone per i gateway nuovi
    scrivi(P(SITO_DIR + "/ponti.json"), json.dumps(sito, ensure_ascii=False, indent=1) + "\n")
    # per gli avvisi del servizio (senza privilegi): dove chiedere lo stato dei ponti e dove mandare le email; dalla
    # 1.21.0 anche la piattaforma (con lo stack takit il servizio fa anche da pagina e le email le manda root); dalla
    # 1.29.0 la scadenza del certificato dei convertitori, se qui se ne converte qualcuno e il certificato c'e' (il
    # servizio non puo' leggerlo: e' nella cartella dei convertitori)
    conv = certificato_del_convertitore() if convertiti(reg) else None
    scrivi(P(SORVEGLIANZA), json.dumps(dict({"formato": 1, "pagina": imp.url(), "piattaforma": imp.tipo,
                                             "console": porta_console(imp) if imp.tipo == INFRA_TAK else 0,
                                             "ponti": [{"nome": n, "porta": p["porta"]}
                                                       for n, p in sorted(reg["ponti"].items())]},
                                            **({"convertitore": conv} if conv else {})),
                                       ensure_ascii=False, indent=1) + "\n")
    scrivi_riassunto_nuovi(leggi_impostazioni_nuovi())
    scrivi_icone_mappa(imp)


def figure_infratak(imp: Impostazioni) -> Dict[str, bytes]:
    """Le figure delle icone dell'elenco, dal catalogo che infra-TAK usa per i suoi flussi (nodered/
    icon-catalog.json, le stesse icone che ATAK ha di serie). Il codice di mesh2tak non le contiene: la pagina
    le mostra solo se il catalogo c'e' (accanto a infra-TAK il suo; dalla 1.22.0, con lo stack takit, quello che
    lo stack ha scaricato e controllato)."""
    catalogo = imp.catalogo_icone()
    if not catalogo:
        return {}
    try:
        if os.path.getsize(catalogo) > 64 << 20:
            return {}
        with open(catalogo, encoding="utf-8") as f:
            dati = json.load(f)
    except (OSError, ValueError):
        return {}
    insiemi = {}
    for insieme in (dati.values() if isinstance(dati, dict) else []):
        if isinstance(insieme, dict) and isinstance(insieme.get("groups"), dict):
            insiemi[str(insieme.get("uid"))] = insieme["groups"]
    figure = {}
    for chiave, voce in ICONE_PER_CHIAVE.items():
        uid, gruppo, nome_file = voce["percorso"].split("/", 2)
        for x in (insiemi.get(uid) or {}).get(gruppo) or []:
            if not isinstance(x, dict) or x.get("f") != nome_file or not isinstance(x.get("b"), str):
                continue
            try:
                png = base64.b64decode(x["b"], validate=True)
            except (ValueError, binascii.Error):
                break
            if png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) <= 32768:
                figure[chiave] = png
            break
    return figure


def scrivi_icone_mappa(imp: Impostazioni) -> None:
    """Elenco delle icone per la pagina (icone-mappa.json) e le loro figure (icone/CHIAVE.png)."""
    figure = figure_infratak(imp)
    os.makedirs(P(ICONE_SITO), exist_ok=True)
    os.chmod(P(ICONE_SITO), 0o755)
    for f in glob.glob(P(ICONE_SITO) + "/*.png"):
        if os.path.basename(f)[:-4] not in figure:
            togli(f)
    for chiave, png in figure.items():
        percorso = P(f"{ICONE_SITO}/{chiave}.png")
        if leggi_bytes(percorso) != png:
            with open(os.open(percorso + ".nuovo", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644), "wb") as f:
                f.write(png)
            os.chmod(percorso + ".nuovo", 0o644)
            os.replace(percorso + ".nuovo", percorso)
    elenco = [{"chiave": v["chiave"], "nome": v["nome"], "gruppo": v["gruppo"], "tipo": v["tipo"],
               "figura": f"icone/{v['chiave']}.png" if v["chiave"] in figure else ""}
              for v in ICONE_PER_CHIAVE.values()]
    scrivi(P(ICONE_ELENCO), json.dumps({"formato": 1, "icone": elenco}, ensure_ascii=False, indent=1) + "\n")


def leggi_bytes(percorso: str) -> Optional[bytes]:
    try:
        with open(percorso, "rb") as f:
            return f.read()
    except OSError:
        return None


def porta_console(imp: Impostazioni) -> int:
    try:
        porta = int(imp.dati.get("console_port") or 5001)
    except (TypeError, ValueError):
        porta = 5001
    return porta if 0 < porta < 65536 else 5001


def scrivi_registrazione(imp: Impostazioni, nome: str, p: dict, porta_sshd: int, chiavi: List[str]) -> None:
    # anche la chiave del Raspberry: il nome del file e' la sua impronta, quindi la conosce gia' chi lo trova
    dati = {"formato": 1, "nome": nome, "utente": utente_ponte(nome), "porta": porta_tunnel(p),
            "ssh_host": imp.host(), "ssh_porta": porta_sshd, "chiavi_host": chiavi, "indirizzo": imp.url(nome),
            "chiave": p["chiave"]}
    if p.get("ascolto"):
        dati["inoltro"] = True     # dalla 1.23.0: il tunnel porta i pacchetti, non la pagina del gateway
    elif nel_server(p):
        # dalla 1.27.0, conversione nel server: nello stesso tunnel, su quest'altra porta, i pacchetti del gateway
        dati["pacchetti"] = p["porta_pacchetti"]
    agg = p.get("aggiorna")
    if isinstance(agg, dict) and RE_VERSIONE_RILASCIO.match(str(agg.get("versione", ""))):
        # dalla 1.8.0: il Raspberry vede la richiesta e scarica quella versione da GitHub (mai da qui)
        dati["aggiorna"] = {"versione": agg["versione"], "chiesto": int(agg.get("chiesto") or 0)}
        if agg.get("reimposta") is True:
            dati["aggiorna"]["reimposta"] = True      # dalla 1.13.0: anche la radio come all'installazione
    azioni = azioni_da_pubblicare(p)
    if azioni:
        # dalla 1.13.0: comandi per il Raspberry (senza chi li ha chiesti: la registrazione e' pubblica)
        dati["azioni"] = azioni
    ins = p.get("installa")
    if isinstance(ins, dict) and os.path.exists(file_configurazione(nome)):
        # dalla 1.10.0: c'e' una configurazione da installare; il Raspberry la scarica via SSH, con la sua chiave
        dati["installa"] = {"tentativo": int(ins.get("tentativo") or 1)}
    scrivi(P(f"{ACCESSO_DIR}/{p['impronta']}.json"), json.dumps(dati, indent=1) + "\n")


def azioni_da_pubblicare(p: dict) -> List[dict]:
    ora = time.time()
    risultato = []
    for a in p.get("azioni") or []:
        if (isinstance(a, dict) and RE_ID.match(str(a.get("id", ""))) and a.get("azione") in AZIONI_PONTE + ("certificato",)
                and isinstance(a.get("chiesto"), int) and ora - a["chiesto"] < AZIONI_DURATA_S):
            v = {"id": a["id"], "azione": a["azione"], "chiesto": a["chiesto"]}
            if isinstance(a.get("valori"), dict) and a["valori"]:
                v["valori"] = a["valori"]
            risultato.append(v)
    return risultato[-AZIONI_MAX:]


def sveglia_ponte(porta: int) -> bool:
    """Dal tunnel: il Raspberry legge subito la sua registrazione, invece che entro 2 minuti (dalla 1.13.0). Non porta
    comandi: quelli sono nella registrazione."""
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                       urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
    richiesta = urllib.request.Request(f"https://127.0.0.1:{porta}/mesh2tak/controlla", data=b"{}", method="POST",
                                       headers={"Content-Type": "application/json", "X-Mesh2tak": "1",
                                                "User-Agent": f"mesh2tak-rete/{VERSIONE}"})
    try:
        with apri.open(richiesta, timeout=8) as r:
            return r.status == 200
    except Exception:  # noqa: ponte spento o di prima della 1.13.0
        return False


def chiedi_al_ponte(imp: Impostazioni, reg: dict, lavoro: dict) -> str:
    """Lavori "azione-ponte" e (dopo il certificato) "certificato-ponte": il comando nella registrazione del ponte,
    con lo stesso numero del lavoro (la pagina segue com'e' andata nello stato del ponte)."""
    nome = lavoro["nome"]
    if nome not in reg["ponti"]:
        raise Errore("gateway non trovato: ricarica la pagina")
    p = reg["ponti"][nome]
    ora = int(time.time())
    # dalla 1.27.0: chi converte. Verso il server, prima si prepara tutto qui (se manca il certificato ci si ferma
    # senza aver toccato il gateway) e poi lo si dice al Raspberry. Verso il gateway, prima lo si dice al Raspberry e
    # il convertitore di qui si spegne solo quando lui ha cambiato: cosi' c'e' sempre qualcuno che converte.
    voluta = (lavoro.get("valori") or {}).get("conversione") if lavoro["cosa"] == "impostazioni" else None
    if voluta is not None and p.get("ascolto"):
        raise Errore("questo gateway e' in ascolto (lavora per un altro server): chi converte per lui si decide la'")
    torna, preparata = False, False
    if voluta == "server":
        preparata = prepara_conversione(imp, reg, nome)
        if preparata:
            scrivi_sito(imp, reg)
    elif voluta == "gateway" and nel_server(p):
        p["conversione_via"] = ora
        torna = True
    azione = {"id": lavoro["id"], "azione": lavoro["cosa"], "chiesto": ora, "da": lavoro["da"]}
    if lavoro.get("valori"):
        azione["valori"] = lavoro["valori"]
    tenute = [a for a in p.get("azioni") or [] if isinstance(a, dict) and isinstance(a.get("chiesto"), int)
              and ora - a["chiesto"] < AZIONI_DURATA_S]
    p["azioni"] = (tenute + [azione])[-AZIONI_MAX:]
    salva_registro(reg)
    pubblica_registrazioni(imp, reg, [nome])
    if torna:
        scrivi_sito(imp, reg)
        sveglio = sveglia_ponte(p["porta"])
        fine = time.time() + (ATTESA_CONVERSIONE_S if sveglio else 0)
        while True:
            if dove_converte(p["porta"]) == "gateway":
                fine_conversione(imp, reg, nome)
                return "il gateway converte di nuovo da solo: il convertitore di questo server e' spento"
            if time.time() >= fine:
                break
            time.sleep(3)
        info(f"il gateway {nome} non ha ancora cambiato: il convertitore di questo server resta acceso finche' non lo fa")
        return ("chiesto al gateway di tornare a convertire da solo: non ha ancora cambiato (spento, o senza il suo "
                "certificato del TAK Server). Intanto continua a convertire questo server")
    # (preparata la conversione, il tunnel del gateway si e' appena richiuso per riaprirsi con la porta in piu':
    # gli si lascia mezzo minuto per tornare, invece di aspettare il suo prossimo controllo)
    for _ in range(10 if preparata and not os.environ.get("RETE_PROVA_ATTESA_CONVERSIONE") else 1):
        if sveglia_ponte(p["porta"]):
            ok(f"il gateway {nome} lo fa subito")
            return "chiesto al gateway: lo fa subito"
        if preparata:
            time.sleep(3)
    info(f"il gateway {nome} non risponde adesso: lo fa appena torna raggiungibile (entro mezz'ora, poi scade)")
    return "chiesto al gateway: non risponde adesso, lo fa appena torna raggiungibile (entro mezz'ora)"


def file_certificato_ponte(nome: str) -> str:
    return P(f"{CONFIGURAZIONI_DIR}/{nome}.certificato.json")


def prepara_certificato_ponte(imp: Impostazioni, reg: dict, lavoro: dict) -> str:
    """Lavoro "certificato-ponte" (da root): controlla il pacchetto e lo lascia da scaricare al solo utente SSH di quel
    ponte, poi chiede al Raspberry di installarlo (comando "certificato")."""
    nome, d = lavoro["nome"], lavoro["impostazioni"]
    if nome not in reg["ponti"]:
        raise Errore("gateway non trovato: ricarica la pagina")
    dati = base64.b64decode(d["pacchetto"])
    password = d["password"] or "atakatak"
    info(f"pacchetto {d['nome_pacchetto']} ({len(dati) // 1024 + 1} kB) per il gateway {nome}")
    c = controlla_pacchetto(dati, d["nome_pacchetto"], password)
    if c["certificato"]:
        ok(f"certificato '{c['certificato']}'" + (f", scade il {giorno_it(c['scade'])}" if c["scade"] else ""))
    prepara_cartelle_ponti()
    f = file_certificato_ponte(nome)
    togli(f)
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
    try:
        os.write(fd, (json.dumps({"formato": 1, "pacchetto": d["pacchetto"], "nome_pacchetto": d["nome_pacchetto"],
                                  "password": password, "host": c["host"] or d["host"]}) + "\n").encode("utf-8"))
        try:
            os.fchown(fd, pwd.getpwnam(utente_ponte(nome)).pw_uid, 0)
        except KeyError:
            if not RADICE:
                raise Errore(f"manca l'utente {utente_ponte(nome)}")
        os.fchmod(fd, 0o400)
    finally:
        os.close(fd)
    esito = chiedi_al_ponte(imp, reg, dict(lavoro, cosa="certificato", valori=None))
    return (f"Certificato '{c['certificato'] or '?'}' pronto per il gateway {nome}: " + esito.replace("chiesto al gateway: ", "")
            + ".")


