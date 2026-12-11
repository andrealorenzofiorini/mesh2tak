# ---- gateway in ascolto: i pacchetti li converte questo server (dalla 1.23.0) ----
#
# Un gateway puo' chiedere di entrare "in ascolto": lavora per un altro server (converte e parla con quel TAK Server)
# e a questo manda solo una copia dei pacchetti che riceve dalla radio. Qui li converte lo stesso programma del
# gateway (mesh2tak.py, incorporato in questo script), un servizio per gateway, con un utente senza privilegi e un
# certificato del TAK Server di questo server. La pagina del convertitore ascolta dove ascolterebbe il tunnel di un
# gateway normale ("porta"): per la pagina della rete, la mappa e gli avvisi e' un gateway come gli altri. Il tunnel
# del Raspberry arriva su un'altra porta ("porta_inoltro"), da cui escono solo i pacchetti.
# Solo ascolto: da qui non si trasmette alle radio e non si comanda il Raspberry.
#
# Dalla 1.27.0 lo stesso convertitore serve anche ai gateway di questa rete che gli affidano la conversione
# ("conversione" nel registro): il Raspberry non parla con il TAK Server, manda qui i pacchetti (sulla porta
# "porta_pacchetti", accanto a quella della sua pagina, nello stesso tunnel) e trasmette alle radio quello che il
# convertitore gli chiede. Per tutto il resto resta un gateway normale: la sua pagina, i comandi, gli aggiornamenti.
# Il convertitore qui non ha una pagina: lo stato lo riferisce al gateway, che lo mostra come sempre.

CONV_DIR = OPT_DIR + "/convertitore"
CONV_VENV = CONV_DIR + "/venv"
CONV_PROGRAMMA = CONV_DIR + "/mesh2tak.py"
CONV_LIBRERIE = CONV_DIR + "/librerie.txt"
CONV_CONF_DIR = CONF_DIR + "/convertitore"           # certificato del TAK Server e configurazioni: root e il servizio
CONV_TAK = CONV_CONF_DIR + "/tak.json"
CONV_STATO_DIR = "/var/lib/mesh2tak-rete-convertitore"
UTENTE_CONV = "mesh2tak-converte"
UNITA_CONV = "/etc/systemd/system/mesh2tak-rete-converte@.service"
# Le stesse librerie del Raspberry (installa.sh.in): build.py controlla che le versioni siano uguali
CONV_MESHTASTIC = "2.7.11"
CONV_TAK_SDK = "0.10.0"
CONV_TAK_SDK_FILE = "meshtastic_tak-0.10.0-py3-none-any.whl"
CONV_TAK_SDK_SHA256 = "34c0501137830712f69a41c2a2cfa0d0f57ab55a5f395d7b525e9b14219365d1"
PONTE_GZ_B64 = "@@PONTE_GZ_B64@@"


def porta_tunnel(p: dict) -> int:
    """Dove arriva il tunnel SSH del Raspberry: la pagina del gateway, o per uno in ascolto i suoi pacchetti."""
    return p["porta_inoltro"] if p.get("ascolto") else p["porta"]


def nel_server(p: dict) -> bool:
    """Gateway di questa rete che affida la conversione a questo server (dalla 1.27.0)."""
    return bool(p.get("conversione")) and not p.get("ascolto") and isinstance(p.get("porta_pacchetti"), int)


def porte_tunnel(p: dict) -> List[int]:
    """Le porte che il tunnel del Raspberry puo' aprire su questo server."""
    return [porta_tunnel(p)] + ([p["porta_pacchetti"]] if nel_server(p) else [])


def porte_usate(reg: dict) -> set:
    usate = set()
    for p in reg["ponti"].values():
        usate.update(x for x in (p.get("porta"), p.get("porta_inoltro"), p.get("porta_pacchetti")) if isinstance(x, int))
    return usate


def in_ascolto(reg: dict) -> List[str]:
    return sorted(n for n, p in reg["ponti"].items() if p.get("ascolto"))


def convertiti(reg: dict) -> List[str]:
    """I gateway i cui pacchetti li converte questo server: quelli in ascolto e quelli con la conversione nel server."""
    return sorted(n for n, p in reg["ponti"].items() if p.get("ascolto") or nel_server(p))


def manca_il_certificato(imp: "Impostazioni") -> str:
    return ("manca il certificato con cui questo server manda al suo TAK Server i dati dei gateway che converte. "
            + ("Nella console takit: Rete radio, 'Certificato per i gateway in ascolto'."
               if getattr(imp, "tipo", INFRA_TAK) == TAKIT_STACK else
               "Sul server: sudo bash rete-meshtastic.sh certificato-convertitore --pacchetto FILE.zip"))


def unita_convertitore(nome: str) -> str:
    return f"mesh2tak-rete-converte@{nome}.service"


def testo_unita_convertitore() -> str:
    return f"""[Unit]
Description=Rete Meshtastic: converte per il TAK Server i pacchetti del gateway %i (senza privilegi)
After=network-online.target
Wants=network-online.target

[Service]
User={UTENTE_CONV}
Group={UTENTE_CONV}
ExecStart={CONV_VENV}/bin/python {CONV_PROGRAMMA} -c {CONV_CONF_DIR}/%i.conf
Restart=always
RestartSec=10
NoNewPrivileges=true
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictNamespaces=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
LockPersonality=true
ReadWritePaths={CONV_STATO_DIR}
MemoryMax=256M

[Install]
WantedBy=multi-user.target
"""


def leggi_tak_convertitore() -> Optional[dict]:
    testo = leggi(P(CONV_TAK))
    try:
        d = json.loads(testo) if testo else None
    except ValueError:
        return None
    if (isinstance(d, dict) and RE_HOST_TAK.match(str(d.get("host", ""))) and isinstance(d.get("porta"), int)
            and os.path.isfile(P(CONV_CONF_DIR + "/client.pem")) and os.path.isfile(P(CONV_CONF_DIR + "/client.key"))):
        return d
    return None


def certificato_del_convertitore() -> Optional[dict]:
    """Nome e scadenza del certificato con cui i convertitori parlano con il TAK Server (dalla 1.29.0, per gli
    avvisi): uno solo per tutti i gateway, quindi quando scade si fermano tutti insieme. None: non c'e'."""
    percorso = P(CONV_CONF_DIR + "/client.pem")
    if not leggi_tak_convertitore():
        return None
    try:
        d = ssl._ssl._test_decode_cert(percorso)  # noqa: SLF001  (legge il primo certificato del file)
        nome = next((v for rdn in d.get("subject", ()) for k, v in rdn if k == "commonName"), "")
        return {"nome": re.sub(r"[^\w.@ -]", "", str(nome))[:64],
                "scade": int(ssl.cert_time_to_seconds(d["notAfter"]))}
    except Exception:  # noqa  (Python senza il lettore interno, o file rovinato: lo chiede a openssl)
        pass
    try:     # mai un errore da qui: lo chiede chi scrive la pagina della rete
        r = esegui(["openssl", "x509", "-noout", "-enddate", "-in", percorso], controlla=False, attesa=10)
        fine = r.stdout.strip().split("=", 1)[1] if r.returncode == 0 and "=" in (r.stdout or "") else ""
        return {"nome": "", "scade": int(ssl.cert_time_to_seconds(fine))} if fine else None
    except Exception:  # noqa
        return None


def rimetti_i_proprietari(gruppo: int) -> None:
    """I file del certificato e delle configurazioni dei convertitori sono di root e del gruppo del convertitore
    (dalla 1.29.0 lo si rimette a ogni preparazione). Dopo un ripristino del backup su un server nuovo tornano con i
    numeri del server di prima, e l'utente del convertitore qui puo' avere un altro numero: senza questo il
    convertitore non legge la sua chiave e non arriva al TAK Server."""
    cartella, root = P(CONV_CONF_DIR), 0 if not RADICE else os.geteuid()
    for f in sorted(os.listdir(cartella)):
        x = os.path.join(cartella, f)
        if os.path.isfile(x) and not os.path.islink(x):
            st = os.stat(x)
            if (st.st_uid, st.st_gid) != (root, gruppo):
                os.chown(x, root, gruppo)


def _gruppo_convertitore() -> int:
    try:
        return pwd.getpwnam(UTENTE_CONV).pw_gid
    except KeyError:
        if not RADICE:
            raise Errore(f"utente {UTENTE_CONV} non creato")
        return os.getegid()     # prove con useradd finto


def _scrivi_segreto(percorso: str, testo: str) -> bool:
    """Leggibile da root e dal servizio dei convertitori, da nessun altro."""
    cambiato = scrivi(percorso, testo, 0o640)
    os.chown(percorso, 0 if not RADICE else os.geteuid(), _gruppo_convertitore())
    return cambiato


def apri_in_lettura(cartella: str) -> int:
    """Cartelle e file sotto 'cartella' leggibili da tutti (e apribili o eseguibili da tutti, se lo sono per il
    proprietario). Per le librerie del convertitore: le installa root, le usa un servizio senza privilegi, e non sono
    segreti. Fino alla 1.30.1 i loro permessi dipendevano da chi lanciava lo script: nello stack il pulsante del
    certificato lo lancia con la maschera stretta (umask 077), le librerie nascevano leggibili solo da root e il
    convertitore non partiva ("Permission denied", 203/EXEC). Rimette a posto anche quelle gia' installate cosi'.
    Dice quanti permessi ha cambiato."""
    cambiati = 0
    for base, _cartelle, nomi in os.walk(cartella):
        for x in [base] + [os.path.join(base, n) for n in nomi]:
            try:
                st = os.lstat(x)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                continue                 # venv/bin/python: conta il file a cui porta
            modo = stat.S_IMODE(st.st_mode)
            voluto = modo | 0o044 | (0o011 if stat.S_ISDIR(st.st_mode) or modo & 0o100 else 0)
            if voluto != modo:
                os.chmod(x, voluto)
                cambiati += 1
    return cambiati


def prepara_convertitore() -> None:
    """Utente, cartelle, programma e librerie del convertitore. Si puo' rilanciare: rifa' solo quello che manca."""
    try:
        pwd.getpwnam(UTENTE_CONV)
    except KeyError:
        esegui(["useradd", "--system", "--no-create-home", "--home-dir", "/nonexistent", "--shell",
                "/usr/sbin/nologin", "--user-group", "--comment", "Rete Meshtastic, gateway in ascolto (mesh2tak)",
                UTENTE_CONV])
    gruppo = _gruppo_convertitore()
    for d, modo in ((CONV_DIR, 0o755), (CONV_CONF_DIR, 0o750), (CONV_STATO_DIR, 0o750)):
        os.makedirs(P(d), exist_ok=True)
        os.chmod(P(d), modo)
    os.chown(P(CONV_CONF_DIR), 0 if not RADICE else os.geteuid(), gruppo)
    rimetti_i_proprietari(gruppo)
    if not RADICE:
        os.chown(P(CONV_STATO_DIR), pwd.getpwnam(UTENTE_CONV).pw_uid, gruppo)
    if PONTE_GZ_B64.startswith("@" "@"):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mesh2tak.py"),
                  encoding="utf-8") as f:
            programma = f.read()      # prove: il programma accanto, nel repository
    else:
        import gzip
        programma = gzip.decompress(base64.b64decode(PONTE_GZ_B64)).decode("utf-8")
    scrivi(P(CONV_PROGRAMMA), programma, 0o755)
    scrivi(P(UNITA_CONV), testo_unita_convertitore(), 0o644)
    volute = f"meshtastic=={CONV_MESHTASTIC} meshtastic-tak=={CONV_TAK_SDK}\n"
    python = P(CONV_VENV) + "/bin/python"
    if RADICE and os.environ.get("RETE_PROVA_PYTHON"):
        os.makedirs(os.path.dirname(python), exist_ok=True)       # prove: niente download
        if not os.path.exists(python):
            os.symlink(os.environ["RETE_PROVA_PYTHON"], python)
        scrivi(P(CONV_LIBRERIE), volute, 0o644)
    elif leggi(P(CONV_LIBRERIE)) != volute or not os.path.exists(python):
        info(f"librerie del convertitore (Meshtastic {CONV_MESHTASTIC}, TAK {CONV_TAK_SDK}): le scarico, un minuto...")
        if not os.path.exists(python):
            r = esegui([sys.executable, "-m", "venv", P(CONV_VENV)], controlla=False, attesa=300)
            if r.returncode != 0:
                shutil.rmtree(P(CONV_VENV), ignore_errors=True)
                esegui(["apt-get", "install", "-y", "-q", "python3-venv"], controlla=False, attesa=600,
                       ambiente=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
                esegui([sys.executable, "-m", "venv", P(CONV_VENV)], attesa=300)
        pip = [python, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
        esegui(pip + ["--upgrade", "pip"], controlla=False, attesa=600)
        esegui(pip + ["--no-deps", f"meshtastic=={CONV_MESHTASTIC}"], attesa=600)
        libreria_tak = f"meshtastic-tak=={CONV_TAK_SDK}"
        ruota = P(CONV_DIR + "/" + CONV_TAK_SDK_FILE)
        try:
            with urllib.request.urlopen("https://github.com/meshtastic/TAKPacket-SDK/releases/download/"
                                        f"v{CONV_TAK_SDK}/{CONV_TAK_SDK_FILE}", timeout=120) as r:
                dati = r.read(64 << 20)
            if hashlib.sha256(dati).hexdigest() == CONV_TAK_SDK_SHA256:
                with open(ruota, "wb") as f:
                    f.write(dati)
                libreria_tak = ruota
        except (OSError, ValueError):
            pass
        if libreria_tak != ruota:
            avviso("libreria TAK non scaricata da GitHub (o diversa da quella provata): la cerco su PyPI")
        esegui(pip + ["pyserial>=3.5", "protobuf>=5.29,<8", "pypubsub>=4.0.3", "tabulate>=0.9", "requests>=2.31",
                      "packaging>=24.0", "zstandard>=0.23,<1", libreria_tak], attesa=900)
        togli(ruota)
        esegui([python, "-c", "import meshtastic.mesh_interface, pubsub, google.protobuf"], attesa=120)
        scrivi(P(CONV_LIBRERIE), volute, 0o644)
    if apri_in_lettura(P(CONV_VENV)):
        info("librerie del convertitore: erano leggibili solo da root, ora le legge anche il suo servizio")
    if not os.path.isfile(P(CONV_CONF_DIR + "/pagina.key")):
        # la pagina del convertitore parla solo con questo server (127.0.0.1), come il tunnel di un gateway
        esegui(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                "-days", "3650", "-subj", "/CN=mesh2tak-convertitore", "-keyout", P(CONV_CONF_DIR + "/pagina.key"),
                "-out", P(CONV_CONF_DIR + "/pagina.pem")], attesa=60)
        os.chmod(P(CONV_CONF_DIR + "/pagina.key"), 0o640)
        os.chown(P(CONV_CONF_DIR + "/pagina.key"), 0 if not RADICE else os.geteuid(), gruppo)
        os.chmod(P(CONV_CONF_DIR + "/pagina.pem"), 0o644)
    esegui(["systemctl", "daemon-reload"], attesa=60)


def testo_conf_convertitore(nome: str, p: dict, tak: dict) -> str:
    ca = P(CONV_CONF_DIR + "/ca.pem")
    if nel_server(p):
        # Conversione nel server: i pacchetti arrivano dal tunnel del gateway ("porta_pacchetti"). Niente pagina:
        # su "porta" c'e' quella del gateway. Colore della squadra, tempi e invio alle radio sono quelli del
        # gateway (li legge insieme ai pacchetti), quindi qui non si scrivono.
        return f"""# Gateway {nome}, conversione nel server: lo scrive rete-meshtastic.sh, non modificarlo a mano
[tak]
host = {tak['host']}
porta = {tak['porta']}
certificato = {P(CONV_CONF_DIR)}/client.pem
chiave = {P(CONV_CONF_DIR)}/client.key
ca_server = {ca if os.path.isfile(ca) else ''}

[meshtastic]
collegamento = inoltro:http://127.0.0.1:{p['porta_pacchetti']}

[gestione]
attiva = no

[accesso_esterno]
cartella_stato = {P(CONV_STATO_DIR)}/{nome}
"""
    return f"""# Gateway {nome} in ascolto: lo scrive rete-meshtastic.sh, non modificarlo a mano
[tak]
host = {tak['host']}
porta = {tak['porta']}
certificato = {P(CONV_CONF_DIR)}/client.pem
chiave = {P(CONV_CONF_DIR)}/client.key
ca_server = {ca if os.path.isfile(ca) else ''}

[meshtastic]
collegamento = inoltro:http://127.0.0.1:{p['porta_inoltro']}

[gestione]
attiva = si
indirizzo = 127.0.0.1
porta_pagina = {p['porta']}
porta_app = 0
certificato = {P(CONV_CONF_DIR)}/pagina.pem
chiave = {P(CONV_CONF_DIR)}/pagina.key

[accesso_esterno]
cartella_stato = {P(CONV_STATO_DIR)}/{nome}
"""


def avvia_convertitore(nome: str, p: dict) -> None:
    tak = leggi_tak_convertitore()
    if not tak:
        raise Errore("manca il certificato con cui questo server manda al suo TAK Server i dati dei gateway che converte")
    stato = P(f"{CONV_STATO_DIR}/{nome}")
    os.makedirs(stato, exist_ok=True)
    os.chmod(stato, 0o750)
    if not RADICE:
        pw = pwd.getpwnam(UTENTE_CONV)
        os.chown(stato, pw.pw_uid, pw.pw_gid)
    cambiato = _scrivi_segreto(P(f"{CONV_CONF_DIR}/{nome}.conf"), testo_conf_convertitore(nome, p, tak))
    esegui(["systemctl", "enable", "--now", unita_convertitore(nome)], attesa=60)
    if cambiato:
        esegui(["systemctl", "restart", unita_convertitore(nome)], attesa=60)
    ok(f"gateway {nome}{' in ascolto' if p.get('ascolto') else ''}: i suoi pacchetti li converte questo server per "
       f"{tak['host']}:{tak['porta']}")


def prepara_conversione(imp: "Impostazioni", reg: dict, nome: str) -> bool:
    """La parte del server della conversione nel server per un gateway di questa rete: certificato, una porta in
    piu' per il tunnel, il convertitore acceso. Si puo' rilanciare. True se qualcosa e' cambiato."""
    p = reg["ponti"][nome]
    if p.get("ascolto"):
        raise Errore(f"il gateway '{nome}' e' in ascolto: lavora per un altro server, qui si convertono gia' i suoi "
                     "pacchetti")
    if not leggi_tak_convertitore():
        raise Errore(manca_il_certificato(imp))
    era = nel_server(p)
    if not era:
        usate, occupate = porte_usate(reg), porte_in_ascolto()
        porta = PORTA_BASE
        while porta in usate or porta in occupate:
            porta += 1
        p.update(conversione=True, porta_pacchetti=porta)
    lasciava = p.pop("conversione_via", None) is not None
    prepara_convertitore()
    prepara_ponti(imp, reg, [nome])      # la riga della chiave con due porte (il tunnel aperto si richiude da solo)
    salva_registro(reg)
    avvia_convertitore(nome, p)
    return not era or lasciava


def fine_conversione(imp: "Impostazioni", reg: dict, nome: str) -> None:
    """Il gateway converte di nuovo da solo: convertitore spento, porta dei pacchetti tolta."""
    p = reg["ponti"][nome]
    togli_convertitore(nome)
    for k in ("conversione", "porta_pacchetti", "conversione_via"):
        p.pop(k, None)
    prepara_ponti(imp, reg, [nome])
    salva_registro(reg)
    scrivi_sito(imp, reg)
    pubblica_registrazioni(imp, reg, [nome])
    ok(f"gateway {nome}: converte di nuovo da solo, il convertitore di questo server e' spento")


def stato_del_ponte(porta: int, attesa: float = 6.0) -> Optional[dict]:
    """Lo stato del gateway letto dal suo tunnel (None: non risponde)."""
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                       urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
    richiesta = urllib.request.Request(f"https://127.0.0.1:{porta}/mesh2tak/stato.json",
                                       headers={"User-Agent": f"mesh2tak-rete/{VERSIONE}"})
    try:
        with apri.open(richiesta, timeout=attesa) as r:
            d = json.loads(r.read(4 << 20).decode("utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: gateway spento, tunnel chiuso
        return None


def dove_converte(porta: int) -> Optional[str]:
    """"gateway" o "server", come lo dice adesso il gateway (None: non risponde, o e' di prima della 1.27.0)."""
    d = stato_del_ponte(porta)
    dove = ((d or {}).get("impostazioni") or {}).get("conversione")
    return dove if dove in ("gateway", "server") else None


ATTESA_CONVERSIONE_S = float(os.environ.get("RETE_PROVA_ATTESA_CONVERSIONE") or 90)


def sistema_conversioni(imp: "Impostazioni", reg: dict) -> None:
    """I gateway a cui si e' chiesto di tornare a convertire da soli: il convertitore di questo server si spegne
    solo quando il gateway dice di aver cambiato (prima, nessuno convertirebbe). Chi non risponde resta com'e'."""
    for nome, p in sorted(reg["ponti"].items()):
        if nel_server(p) and p.get("conversione_via") and dove_converte(p["porta"]) == "gateway":
            fine_conversione(imp, reg, nome)


def togli_convertitore(nome: str) -> None:
    esegui(["systemctl", "disable", "--now", unita_convertitore(nome)], controlla=False, attesa=60)
    togli(P(f"{CONV_CONF_DIR}/{nome}.conf"))
    shutil.rmtree(P(f"{CONV_STATO_DIR}/{nome}"), ignore_errors=True)


def aggiorna_convertitori(reg: dict) -> None:
    """Dopo un aggiornamento dello script: programma nuovo e servizi riavviati. Senza gateway da convertire non fa
    niente (e non installa niente)."""
    nomi = convertiti(reg)
    if not nomi:
        return
    prepara_convertitore()
    if not leggi_tak_convertitore():
        avviso("gateway convertiti da questo server fermi: manca il certificato del TAK Server per il convertitore")
        return
    for n in nomi:
        avvia_convertitore(n, reg["ponti"][n])
        esegui(["systemctl", "restart", unita_convertitore(n)], controlla=False, attesa=60)


def togli_convertitori(reg: dict) -> None:
    for n in convertiti(reg):
        togli_convertitore(n)
    togli(P(UNITA_CONV))
    shutil.rmtree(P(CONV_CONF_DIR), ignore_errors=True)
    shutil.rmtree(P(CONV_STATO_DIR), ignore_errors=True)
    try:
        pwd.getpwnam(UTENTE_CONV)
        esegui(["userdel", UTENTE_CONV], controlla=False)
    except KeyError:
        pass


def _apri_pacchetto(percorso: str, password: str, cartella: str) -> dict:
    """Dal pacchetto (.zip della console, oppure .p12) a certificato, chiave senza password e autorita' in PEM."""
    file_dentro: Dict[str, str] = {}
    if percorso.lower().endswith(".zip"):
        import zipfile
        try:
            z = zipfile.ZipFile(percorso)
            for i in z.infolist():
                b = os.path.basename(i.filename)
                if (not i.is_dir() and i.file_size < 1 << 20 and len(file_dentro) < 40 and not b.startswith("._")
                        and re.match(r"^[A-Za-z0-9._ -]{1,100}$", b)):
                    with open(os.path.join(cartella, "z-" + b), "wb") as f:
                        f.write(z.read(i))
                    file_dentro[b] = os.path.join(cartella, "z-" + b)
        except (zipfile.BadZipFile, OSError, RuntimeError, ValueError):
            raise Errore("il file .zip non si apre")
    else:
        file_dentro[os.path.basename(percorso)] = percorso
    host, porta = "", 8089
    if "README.txt" in file_dentro:
        testo = open(file_dentro["README.txt"], encoding="utf-8", errors="replace").read()
        m = re.search(r"^Server:\s*(\S+)", testo, re.M)
        if m and RE_HOST_TAK.match(m.group(1)):
            host = m.group(1)
        m = re.search(r"^Port:\s*(\d+)", testo, re.M)
        if m and 0 < int(m.group(1)) < 65536:
            porta = int(m.group(1))
    nomi = sorted(file_dentro)
    cert = next((file_dentro[b] for b in nomi if b.endswith(".pem") and b not in ("ca-chain.pem", "ca.pem")), None)
    chiave = next((file_dentro[b] for b in nomi if b.endswith(".key")), None)
    p12 = next((file_dentro[b] for b in nomi if b.endswith((".p12", ".pfx")) and not b.endswith("-legacy.p12")
                and not b.startswith("truststore-")), None)
    ca = next((file_dentro[b] for b in nomi if b in ("ca-chain.pem", "ca.pem")), None)
    fiducia = next((file_dentro[b] for b in nomi if b.startswith("truststore-") and b.endswith(".p12")), None)
    esce = {k: os.path.join(cartella, k) for k in ("client.pem", "client.key", "ca.pem")}

    def dal_p12(sorgente: str, opzioni: List[str], dest: str, pw: str) -> bool:
        for extra in ([], ["-legacy"]):
            r = openssl(["pkcs12"] + extra + ["-in", sorgente, "-passin", "env:M2T_PASS"] + opzioni + ["-out", dest], pw)
            if r.returncode == 0 and os.path.getsize(dest) > 0:
                return True
        return False
    if cert and chiave:
        shutil.copyfile(cert, esce["client.pem"])
        if openssl(["pkey", "-in", chiave, "-passin", "env:M2T_PASS", "-out", esce["client.key"]], password).returncode:
            raise Errore("password del certificato sbagliata")
    elif p12:
        if not (dal_p12(p12, ["-clcerts", "-nokeys"], esce["client.pem"], password)
                and dal_p12(p12, ["-nocerts", "-nodes"], esce["client.key"], password)):
            raise Errore("password del certificato sbagliata, o file .p12 rovinato")
        if not ca:
            dal_p12(p12, ["-cacerts", "-nokeys"], esce["ca.pem"], password)
    else:
        raise Errore("nel pacchetto non c'e' ne' il certificato .pem/.key ne' il .p12")
    if ca:
        shutil.copyfile(ca, esce["ca.pem"])
    elif fiducia and not (os.path.exists(esce["ca.pem"]) and os.path.getsize(esce["ca.pem"])):
        dal_p12(fiducia, ["-nokeys"], esce["ca.pem"], password) or dal_p12(fiducia, ["-nokeys"], esce["ca.pem"], "atakatak")
    r = openssl(["x509", "-in", esce["client.pem"], "-noout", "-subject", "-enddate", "-nameopt", "multiline"], "")
    m = re.search(r"commonName\s*=\s*(.+)", r.stdout or "")
    return {"host": host, "porta": porta, "file": esce,
            "nome": re.sub(r"[^\w.@ -]", "", m.group(1).strip())[:64] if m else ""}


def cmd_certificato_convertitore(a) -> int:
    """Il certificato con cui questo server manda al suo TAK Server i dati dei gateway in ascolto. Nello stack takit
    lo lancia il modulo, con un certificato fatto apposta; accanto a infra-TAK si lancia a mano con il pacchetto
    scaricato dalla console."""
    if not os.path.isfile(a.pacchetto):
        raise Errore(f"non trovo {a.pacchetto}")
    password = a.password
    if a.password_da:
        password = (leggi(a.password_da) or "").strip()
    with Blocco(attendi=True):
        prepara_convertitore()
        cartella = P(CONV_CONF_DIR + "/nuovo")
        shutil.rmtree(cartella, ignore_errors=True)
        os.makedirs(cartella, mode=0o700)
        try:
            c = _apri_pacchetto(a.pacchetto, password or "atakatak", cartella)
            host, porta = a.host or c["host"], a.porta or c["porta"]
            if not RE_HOST_TAK.match(host or ""):
                raise Errore("il pacchetto non dice l'indirizzo del TAK Server: aggiungi --host takserver.tuodominio.it")
            for nome_file, sorgente in c["file"].items():
                if os.path.isfile(sorgente) and os.path.getsize(sorgente):
                    _scrivi_segreto(P(f"{CONV_CONF_DIR}/{nome_file}"), open(sorgente, encoding="utf-8").read())
                else:
                    togli(P(f"{CONV_CONF_DIR}/{nome_file}"))
            scrivi(P(CONV_TAK), json.dumps({"formato": 1, "host": host, "porta": porta, "certificato": c["nome"],
                                           "aggiornato": int(time.time())}) + "\n", 0o644)
        finally:
            shutil.rmtree(cartella, ignore_errors=True)
        ok(f"certificato '{c['nome'] or '?'}' per i gateway in ascolto, TAK Server {host}:{porta}")
        reg = carica_registro()
        for n in convertiti(reg):
            avvia_convertitore(n, reg["ponti"][n])
            esegui(["systemctl", "restart", unita_convertitore(n)], controlla=False, attesa=60)
        try:
            scrivi_sito(trova_impostazioni(), reg)     # dalla 1.29.0: la scadenza nuova agli avvisi
        except (Errore, OSError) as e:
            avviso(f"gli avvisi vedranno il certificato nuovo al prossimo aggiornamento della rete ({e})")
    return 0
