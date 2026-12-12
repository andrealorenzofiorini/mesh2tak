#!/usr/bin/env python3
"""mesh2tak-aggiorna: quello che la pagina della rete chiede al Raspberry (lo avvia un timer, da root).

Ogni due minuti, e subito quando il server lo avvisa dal tunnel (dalla 1.13.0), legge la registrazione del ponte sulla
pagina della rete (la stessa che il ponte legge per il tunnel).

Comandi (dalla 1.13.0, "Gestisci il Raspberry"): riavvio del programma, della radio o del Raspberry, registro per la
pagina, impostazioni del ponte, certificato nuovo del TAK Server (scaricato dal server via SSH, con la chiave del
ponte), radio come all'installazione. Ognuno una volta sola; scade dopo 30 minuti (Raspberry spento intanto). Gli esiti
sono in /var/lib/mesh2tak-aggiorna/azioni.json, che il ponte mostra alla pagina.

Aggiornamento: se un amministratore ha chiesto una versione piu' nuova di quella installata:
  1. scarica l'installatore di quella versione dalla release ufficiale su GitHub e ne controlla l'impronta
     (SHA256SUMS della stessa release): il server della rete puo' solo chiedere, il programma arriva da GitHub;
  2. lo lancia (tiene configurazione, certificato, canale, approvazione e, dalla 1.13.0, le impostazioni della radio;
     con "Reimposta anche la radio" la rimette come all'installazione);
  3. controlla che il ponte riparta con la versione nuova, altrimenti rimette quella di prima.
Mai verso una versione piu' vecchia. Lo stato per la pagina della rete e' in /var/lib/mesh2tak-aggiorna/stato.json.
"""
import base64
import binascii
import configparser
import fcntl
import grp
import hashlib
import json
import math
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

VERSIONE = "@@VERSIONE@@"
REPO = "andrealorenzofiorini/mesh2tak"
SCARICA = os.environ.get("MESH2TAK_PROVA_GITHUB", "https://github.com").rstrip("/")   # le prove: un GitHub finto
CONF = os.environ.get("MESH2TAK_AGGIORNA_CONF", "/etc/mesh2tak/mesh2tak.conf")
DIR = os.environ.get("MESH2TAK_AGGIORNA_DIR", "/opt/mesh2tak")
STATO_DIR = os.environ.get("MESH2TAK_AGGIORNA_STATO", "/var/lib/mesh2tak-aggiorna")
LOG = os.environ.get("MESH2TAK_AGGIORNA_LOG", "/var/log/mesh2tak-aggiornamento.log")
LOG_INSTALLAZIONE = os.environ.get("MESH2TAK_AGGIORNA_LOG_INST", "/var/log/mesh2tak-installazione.log")
AVVIO = os.environ.get("MESH2TAK_AGGIORNA_AVVIO", "/proc/sys/kernel/random/boot_id")   # cambia a ogni accensione
SSH = os.environ.get("MESH2TAK_PROVA_SSH", "ssh")
INSTALLATORE = "installa-ponte-meshtastic.sh"
RE_VERSIONE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")
TENTATIVI = 3                       # per ogni richiesta della pagina
RIPROVA_S = 600                     # tra un tentativo non riuscito e il successivo
ATTESA_PONTE_S = float(os.environ.get("MESH2TAK_AGGIORNA_ATTESA", "180"))
ATTESA_RADIO_S = float(os.environ.get("MESH2TAK_AGGIORNA_ATTESA_RADIO", "10"))
DURATA_MAX_S = 45 * 60              # un'installazione che dura di piu' si e' bloccata (il timer ne aspetta 2)


class Errore(Exception):
    pass


def registra(t: str) -> None:
    try:
        if os.path.getsize(LOG) > 5 << 20:          # registro mai oltre 5 MB: tiene l'ultimo
            with open(LOG, "rb") as f:
                f.seek(-(1 << 20), os.SEEK_END)
                coda = f.read()
            with open(LOG, "wb") as f:
                f.write(coda[coda.find(b"\n") + 1:])
    except OSError:
        pass
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + t + "\n")
    except OSError:
        pass


def registra_una_volta(t: str) -> None:
    """Per i controlli ogni 2 minuti: la stessa riga una volta sola, finche' non cambia."""
    f = os.path.join(STATO_DIR, "ultimo-avviso")
    try:
        with open(f, encoding="utf-8") as h:
            if h.read() == t:
                return
    except OSError:
        pass
    registra(t)
    try:
        with open(f, "w", encoding="utf-8") as h:
            h.write(t)
    except OSError:
        pass


def numeri(v: str) -> Tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def configurazione() -> configparser.ConfigParser:
    """Letta come la legge il ponte (commenti in fondo alla riga, si/no)."""
    cfg = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        cfg.read(CONF, encoding="utf-8")
    except (OSError, configparser.Error):
        pass
    return cfg


def si(cfg: configparser.ConfigParser, sezione: str, chiave: str) -> bool:
    return cfg.get(sezione, chiave, fallback="").strip().lower() in ("si", "sì", "s", "yes", "y", "true", "1", "on")


def versione_installata() -> Optional[str]:
    try:
        with open(os.path.join(DIR, "mesh2tak.py"), encoding="utf-8") as f:
            m = re.search(r'^VERSIONE = "([^"]+)"', f.read(), re.M)
    except OSError:
        return None
    return m.group(1) if m and RE_VERSIONE.match(m.group(1)) else None


def leggi_json(nome: str) -> dict:
    try:
        with open(os.path.join(STATO_DIR, nome), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def scrivi_json(nome: str, dati: dict) -> None:
    os.makedirs(STATO_DIR, exist_ok=True)
    os.chmod(STATO_DIR, 0o755)                # il ponte (utente mesh2tak) lo legge per la pagina della rete
    f = os.path.join(STATO_DIR, nome)
    with open(f + ".nuovo", "w", encoding="utf-8") as h:
        json.dump(dati, h, ensure_ascii=False)
    os.chmod(f + ".nuovo", 0o644)
    os.replace(f + ".nuovo", f)


def leggi_stato() -> dict:
    return leggi_json("stato.json")


def scrivi_stato(**dati) -> dict:
    dati["quando"] = int(time.time())
    scrivi_json("stato.json", dati)
    return dati


def scarica(url: str, massimo: int, contesto: Optional[ssl.SSLContext] = None) -> bytes:
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                       urllib.request.HTTPSHandler(context=contesto or ssl.create_default_context()))
    richiesta = urllib.request.Request(url, headers={"User-Agent": f"mesh2tak-aggiorna/{VERSIONE}"})
    try:
        with apri.open(richiesta, timeout=60) as r:
            dati = r.read(massimo + 1)
    except urllib.error.HTTPError as e:
        raise Errore(f"{url} risponde {e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise Errore(f"non riesco a scaricare {url} ({getattr(e, 'reason', e)})")
    if len(dati) > massimo:
        raise Errore(f"{url}: file troppo grande")
    return dati


def impronta_chiave(riga: str) -> str:
    """Come il ponte e il server: sha256 della chiave pubblica, nome del file della registrazione."""
    parti = riga.split()
    if len(parti) < 2:
        raise Errore("chiave pubblica del gateway non valida")
    try:
        return hashlib.sha256(base64.b64decode(parti[1], validate=True)).hexdigest()
    except (binascii.Error, ValueError):
        raise Errore("chiave pubblica del gateway non valida")


def leggi_registrazione() -> Optional[dict]:
    """La registrazione del ponte pubblicata dalla pagina della rete; None se non c'e' (o il ponte non e' nella rete)."""
    cfg = configurazione()
    if not si(cfg, "accesso_esterno", "attivo"):
        return None
    rete = cfg.get("accesso_esterno", "rete", fallback="").strip().rstrip("/")
    chiave = cfg.get("accesso_esterno", "chiave", fallback="/etc/mesh2tak/accesso/chiave").strip()
    if not re.match(r"^https://[A-Za-z0-9.-]+(:\d+)?$", rete):
        return None
    try:
        with open(chiave + ".pub", encoding="ascii") as f:
            impronta = impronta_chiave(f.read())
    except (OSError, UnicodeDecodeError, Errore):
        return None
    try:
        reg = json.loads(scarica(f"{rete}/accesso/{impronta}.json", 65536).decode("utf-8"))
    except (Errore, ValueError, UnicodeDecodeError) as e:
        registra_una_volta(f"registrazione non letta: {e}")       # anche 404: ponte non (ancora) nella rete
        return None
    registra_una_volta("registrazione letta")
    return reg if isinstance(reg, dict) else None


def registrazioni_degli_altri() -> List[Tuple[str, dict]]:
    """(1.31.0) Le registrazioni del gateway sugli altri server con tutte le funzioni ('[inoltro] completo = si' sul
    Raspberry): (pagina della rete, registrazione). Anche i loro comandi e le loro richieste di aggiornamento
    valgono. Un server che ha il gateway solo in ascolto non comanda niente, e uno che non risponde si salta."""
    cfg = configurazione()
    if not si(cfg, "inoltro", "completo"):
        return []
    principale = cfg.get("accesso_esterno", "rete", fallback="").strip().rstrip("/")
    chiave = cfg.get("accesso_esterno", "chiave", fallback="/etc/mesh2tak/accesso/chiave").strip()
    try:
        with open(chiave + ".pub", encoding="ascii") as f:
            impronta = impronta_chiave(f.read())
    except (OSError, UnicodeDecodeError, Errore):
        return []
    reti = [x.strip().rstrip("/") for x in cfg.get("inoltro", "reti", fallback="").replace(";", ",").split(",")]
    trovate = []
    for rete in list(dict.fromkeys(r for r in reti if r))[:4]:
        if not re.match(r"^https://[A-Za-z0-9.-]+(:\d+)?$", rete) or rete == principale:
            continue
        try:
            reg = json.loads(scarica(f"{rete}/accesso/{impronta}.json", 65536).decode("utf-8"))
        except (Errore, ValueError, UnicodeDecodeError):
            continue
        if isinstance(reg, dict) and reg.get("inoltro") is not True:
            trovate.append((rete, reg))
    return trovate


# (1.31.0) Quello che da un altro server non si cambia, e il valore che quel server vede (e puo' rimandare uguale)
DEL_SERVER_PRINCIPALE = {"inoltro_reti": "", "conversione": "server"}
SOLO_DAL_PRINCIPALE = "si cambia solo dalla pagina del server principale di questo gateway"


def per_un_altro_server(a: dict) -> Optional[Tuple[str, str]]:
    """(1.31.0) Un comando arrivato da un altro server con tutte le funzioni. Restano del server principale le cose
    che riguardano il legame con lui: il certificato del TAK Server del gateway, chi converte, gli altri server.
    Toglie da 'valori' quelle rimandate uguali; un esito, se il comando finisce qui."""
    if a["azione"] == "certificato":
        raise Errore("il certificato del TAK Server di questo gateway " + SOLO_DAL_PRINCIPALE)
    if a["azione"] != "impostazioni":
        return None
    valori = dict(a["valori"])
    for chiave, visto in DEL_SERVER_PRINCIPALE.items():
        if chiave in valori and valori.pop(chiave) != visto:
            raise Errore(("chi converte i pacchetti " if chiave == "conversione" else
                          "l'elenco degli altri server ") + SOLO_DAL_PRINCIPALE)
    a["valori"] = valori
    return None if valori else ("fatto", "niente da cambiare: le impostazioni erano gia' queste")


def richiesta_aggiornamento(reg: Optional[dict]) -> Optional[Tuple[str, float, bool]]:
    """(versione chiesta, quando, radio da reimpostare) dalla registrazione del ponte; None se non c'e' niente."""
    r = reg.get("aggiorna") if isinstance(reg, dict) else None
    if not isinstance(r, dict) or not RE_VERSIONE.match(str(r.get("versione", ""))):
        return None
    chiesto = r.get("chiesto")
    return (str(r["versione"]), float(chiesto) if isinstance(chiesto, (int, float)) else 0.0,
            r.get("reimposta") is True)


def ponte_sano(versione: Optional[str]) -> bool:
    """Il ponte e' ripartito con quella versione: servizio attivo e la sua pagina risponde con quella versione
    (senza pagina: servizio attivo e quella versione installata)."""
    cfg = configurazione()
    try:
        porta = cfg.getint("gestione", "porta_pagina", fallback=9443) if si(cfg, "gestione", "attiva") else 0
    except ValueError:
        porta = 0
    contesto = ssl._create_unverified_context()   # la pagina del ponte, su questo stesso Raspberry
    fine = time.time() + ATTESA_PONTE_S
    while True:
        attivo = subprocess.run(["systemctl", "is-active", "--quiet", "mesh2tak"], timeout=30).returncode == 0
        if attivo and porta:
            try:
                d = json.loads(scarica(f"https://127.0.0.1:{porta}/mesh2tak/stato.json", 4 << 20, contesto))
                if isinstance(d, dict) and (versione is None or d.get("versione") == versione):
                    return True
            except (Errore, ValueError):
                pass
        elif attivo and not porta:
            return versione is None or versione_installata() == versione
        if time.time() >= fine:
            return False
        time.sleep(5)


def lancia(script: str, argomenti: Tuple[str, ...] = (), ambiente: Optional[Dict[str, str]] = None,
           durata_s: float = DURATA_MAX_S) -> Tuple[int, str]:
    registra(f"lancio {script} {' '.join(argomenti)}".rstrip())
    try:
        r = subprocess.run(["bash", script, *argomenti], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", timeout=durata_s, cwd="/root" if os.path.isdir("/root") else "/",
                           env=dict(os.environ, MESH2TAK_DA_AGGIORNAMENTO="1", **(ambiente or {})))
    except subprocess.TimeoutExpired:
        return 124, "l'installazione non ha finito in tempo"
    testo = re.sub(r"\x1b\[[0-9;]*m", "", (r.stdout or "") + (r.stderr or ""))
    registra(testo[-200000:])
    return r.returncode, testo


def ultima_riga(testo: str) -> str:
    """La riga dell'errore (l'installatore la comincia con ✘), altrimenti l'ultima."""
    righe = [r.strip() for r in testo.strip().splitlines() if r.strip()]
    utili = [r for r in righe if r.startswith(("✘", "Errore", "ERRORE"))]
    return (utili or righe or ["nessun messaggio"])[-1].strip(" ✘!")[:300]


def aggiorna(versione: str, prima: Optional[str], reimposta: bool = False) -> Tuple[str, str]:
    """Esito (fatto, errore, ripristinato) e messaggio."""
    base = f"{SCARICA}/{REPO}/releases/download/v{versione}"
    somme = scarica(f"{base}/SHA256SUMS", 65536).decode("utf-8", "replace")
    script = scarica(f"{base}/{INSTALLATORE}", 16 << 20)
    attesa = None
    for riga in somme.splitlines():
        parti = riga.split()
        if len(parti) == 2 and parti[1].lstrip("*") == INSTALLATORE:
            attesa = parti[0].lower()
    if not attesa or hashlib.sha256(script).hexdigest() != attesa:
        raise Errore("il file scaricato non e' quello pubblicato nella release: non lo installo")
    if f'VERSIONE="{versione}"'.encode() not in script[:8192]:
        raise Errore(f"il file scaricato non e' la versione {versione}: non lo installo")
    os.makedirs(STATO_DIR, exist_ok=True)
    nuovo = os.path.join(STATO_DIR, f"installatore-{versione}.sh")
    with open(os.open(nuovo, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700), "wb") as f:
        f.write(script)
    # l'installatore di adesso: se la versione nuova non riparte, si torna a questo
    precedente = os.path.join(STATO_DIR, "installatore-precedente.sh")
    salvato = os.path.join(DIR, "installatore.sh")
    if os.path.isfile(salvato):
        with open(salvato, "rb") as s, open(os.open(precedente, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700), "wb") as d:
            d.write(s.read())
    elif os.path.exists(precedente):
        os.remove(precedente)
    try:
        # dalla 1.13.0 l'installatore lascia la radio com'e'; con "Reimposta anche la radio" la rimette come all'inizio
        esito, testo = lancia(nuovo, ambiente={"MESH2TAK_REIMPOSTA_RADIO": "1"} if reimposta else None)
    finally:
        os.remove(nuovo)                      # se e' andato bene, l'installatore l'ha gia' copiato in DIR
    if esito == 0 and ponte_sano(versione):
        return "fatto", f"aggiornato dalla {prima or '?'} alla {versione}" + (" e radio reimpostata" if reimposta else "")
    motivo = (f"l'installazione della {versione} non e' riuscita: {ultima_riga(testo)}" if esito != 0
              else f"con la {versione} il gateway non riparte")
    if not prima:
        return "errore", motivo
    if versione_installata() == prima and ponte_sano(prima):
        return "errore", f"{motivo}; resta la {prima}"          # fermato prima di cambiare il programma
    if not os.path.isfile(precedente):
        return "errore", f"{motivo}; manca l'installatore della {prima} per tornare indietro"
    e2, t2 = lancia(precedente)
    if e2 == 0 and ponte_sano(prima):
        return "ripristinato", f"{motivo}; rimessa la {prima}"
    return "errore", (f"{motivo}; anche il ritorno alla {prima} non e' riuscito: "
                      + (ultima_riga(t2) if e2 else "il gateway non riparte"))


# --------------------------------------------------------------------------
# Comandi dalla pagina della rete (dalla 1.13.0): "Gestisci il Raspberry"
# --------------------------------------------------------------------------

AZIONI = ("riavvia-programma", "riavvia-radio", "riavvia-raspberry", "registro", "impostazioni", "certificato",
          "reimposta-radio", "aggiorna-radio")
IN_CORSO = {"riavvia-programma": "riavvio il programma del gateway", "riavvia-radio": "riavvio la radio",
            "riavvia-raspberry": "il Raspberry si riavvia: torna in linea in 2-3 minuti",
            "registro": "raccolgo il registro", "impostazioni": "salvo le impostazioni e riavvio il programma",
            "certificato": "installo il certificato nuovo: qualche minuto, intanto il gateway si ferma",
            "reimposta-radio": "reimposto la radio: un paio di minuti, intanto il gateway si ferma",
            "aggiorna-radio": "guardo se c'e' un firmware nuovo per la radio e, se c'e', lo installo: qualche minuto"}
RE_ID_AZIONE = re.compile(r"^[0-9a-f]{16}$")
AZIONE_SCADE_S = 30 * 60            # un comando arrivato a Raspberry spento: dopo mezz'ora non vale piu'
ESITI = "azioni.json"               # gli ultimi esiti, per la pagina (li legge il ponte)
ESITI_MOSTRATI = 12
ESITI_RICORDATI = 200               # comandi gia' visti: non si rifanno anche se restano nella registrazione
REGISTRO_PAGINA = "registro.txt"    # il registro per la pagina: lo legge solo il ponte (gruppo mesh2tak)
SQUADRE = ("White", "Yellow", "Orange", "Magenta", "Red", "Maroon", "Purple", "Dark Blue", "Blue", "Cyan", "Teal",
           "Green", "Dark Green", "Brown")
# Le impostazioni del ponte che si cambiano dalla pagina: sezione di mesh2tak.conf, tipo, minimo e massimo
IMPOSTAZIONI = {
    "squadra": ("mappa", "squadra", None, None),
    "validita_min": ("mappa", "numero", 5, 1440),
    "aggiornamento_min": ("mappa", "numero", 0.5, 60),
    "errore_massimo_m": ("mappa", "numero", 10, 100000),
    "includi_ponte": ("mappa", "si_no", None, None),
    "invio": ("radio", "si_no", None, None),
    "tempo_radio_percento": ("radio", "numero", 0.5, 10),
    "pausa_massima_min": ("gestione", "numero", 1, 240),
    # dalla 1.26.0: gli altri server a cui va una copia dei pacchetti ("" = nessuno), vedi [inoltro]
    "inoltro_reti": ("inoltro", "reti", None, None),
    # dalla 1.27.0: chi converte i pacchetti per il TAK Server, il gateway (come sempre) o il server della rete
    "conversione": ("tak", "conversione", None, None),
}
CONVERSIONI = ("gateway", "server")
NOMI_NEL_FILE = {"inoltro_reti": "reti"}       # dove il nome nel file non e' quello dell'impostazione
RE_RETI = re.compile(r"^https://[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?(,https://[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?){0,3}$")
RE_UTENTE = re.compile(r"^ponte-[a-z0-9-]{1,30}$")
RE_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
RE_CHIAVE_HOST = re.compile(r"^(ssh-ed25519|ecdsa-sha2-nistp(?:256|384|521)|rsa-sha2-(?:256|512)|ssh-rsa) "
                            r"[A-Za-z0-9+/]+={0,3}$")
RE_PACCHETTO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,78}\.(?:zip|p12|pfx)$")


def esegui(comando: List[str], attesa: float = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(comando, capture_output=True, text=True, errors="replace", timeout=attesa,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(comando, 124, "", f"{comando[0]}: non ha finito in {attesa:.0f} s")
    except OSError as e:
        return subprocess.CompletedProcess(comando, 127, "", f"{comando[0]}: {e}")


def avvio_attuale() -> str:
    try:
        with open(AVVIO, encoding="ascii") as f:
            return f.read(64).strip()
    except (OSError, UnicodeDecodeError):
        return ""


def leggi_esiti() -> Tuple[List[dict], List[str]]:
    d = leggi_json(ESITI)
    esiti = [a for a in d.get("azioni", []) if isinstance(a, dict) and RE_ID_AZIONE.match(str(a.get("id", "")))]
    visti = [i for i in d.get("visti", []) if isinstance(i, str) and RE_ID_AZIONE.match(i)]
    return esiti, visti


def scrivi_esiti(esiti: List[dict], visti: List[str]) -> None:
    scrivi_json(ESITI, {"formato": 1, "azioni": esiti[-ESITI_MOSTRATI:], "visti": visti[-ESITI_RICORDATI:]})


def segna_azione(a: dict, stato: str, messaggio: str, **extra) -> None:
    esiti, visti = leggi_esiti()
    voce = next((e for e in esiti if e["id"] == a["id"]), None)
    if voce is None:
        voce = {"id": a["id"], "azione": a["azione"], "chiesto": int(a["chiesto"])}
        esiti.append(voce)
    voce.update(stato=stato, messaggio=messaggio[:400], quando=int(time.time()), **extra)
    if a["id"] not in visti:
        visti.append(a["id"])
    scrivi_esiti(esiti, visti)


def azioni_nuove(reg: dict) -> List[dict]:
    """I comandi della registrazione non ancora visti, dal piu' vecchio."""
    lista = reg.get("azioni")
    if not isinstance(lista, list):
        return []
    _, visti = leggi_esiti()
    nuove = []
    for a in lista[-20:]:
        if not isinstance(a, dict):
            continue
        ident, azione, chiesto = str(a.get("id", "")), a.get("azione"), a.get("chiesto")
        if (not RE_ID_AZIONE.match(ident) or azione not in AZIONI or isinstance(chiesto, bool)
                or not isinstance(chiesto, (int, float)) or ident in visti or any(x["id"] == ident for x in nuove)):
            continue
        valori = a.get("valori")
        nuove.append({"id": ident, "azione": azione, "chiesto": float(chiesto),
                      "valori": valori if isinstance(valori, dict) else {}})
    return sorted(nuove, key=lambda x: x["chiesto"])


def chiudi_interrotte() -> bool:
    """Comandi rimasti 'in corso' (il blocco e' libero: nessuno li sta facendo). Il riavvio del Raspberry e' fatto
    quando il Raspberry si e' acceso di nuovo; gli altri si sono interrotti a meta'. True se il Raspberry sta per
    riavviarsi (chiesto da poco, stessa accensione): allora non si comincia altro."""
    esiti, visti = leggi_esiti()
    avvio, cambiato, ora, in_attesa = avvio_attuale(), False, time.time(), False
    for a in esiti:
        if a.get("stato") != "in_corso":
            continue
        if a.get("azione") == "riavvia-raspberry":
            if a.get("avvio") and avvio and a["avvio"] != avvio:
                acceso = acceso_alle()
                a.update(stato="fatto", messaggio="Raspberry riavviato", quando=int(acceso or ora))
            elif ora - float(a.get("quando") or 0) > 600:
                a.update(stato="errore", messaggio="il Raspberry non si e' riavviato", quando=int(ora))
            else:
                in_attesa = True
                continue
        else:
            a.update(stato="errore", messaggio="interrotto a meta' (Raspberry spento o riavviato?): riprova",
                     quando=int(ora))
        cambiato = True
    if cambiato:
        scrivi_esiti(esiti, visti)
    return in_attesa


def acceso_alle() -> Optional[float]:
    try:
        with open("/proc/uptime", encoding="ascii") as f:
            return time.time() - float(f.read(64).split()[0])
    except (OSError, ValueError, IndexError):
        return None


def esegui_azioni(reg: dict, altro: str = "") -> bool:
    """Fa i comandi nuovi, uno alla volta; il riavvio del Raspberry per ultimo. True se il Raspberry si riavvia.
    'altro' (1.31.0): la registrazione e' quella di un altro server con tutte le funzioni, non del principale."""
    ora = time.time()
    riavvii = []
    for a in azioni_nuove(reg):
        if a["chiesto"] > ora + 300:
            registra_una_volta(f"comando {a['azione']} con l'ora piu' avanti di quella del Raspberry: aspetto che il "
                               "suo orologio si regoli da internet")
            continue
        if ora - a["chiesto"] > AZIONE_SCADE_S:
            segna_azione(a, "scaduto", "arrivato quando il Raspberry non rispondeva: chiesto piu' di 30 minuti fa, "
                                       "se serve ancora richiedilo")
            registra(f"comando {a['azione']} ({a['id']}) scaduto")
            continue
        if a["azione"] == "riavvia-raspberry":
            riavvii.append(a)
            continue
        segna_azione(a, "in_corso", IN_CORSO[a["azione"]])
        registra(f"=== comando dalla pagina{' di ' + altro if altro else ''}: {a['azione']} ({a['id']})")
        try:
            finito = per_un_altro_server(a) if altro else None
            esito, messaggio = finito if finito is not None else FUNZIONI[a["azione"]](a, reg)
        except Errore as e:
            esito, messaggio = "errore", str(e)
        except Exception as e:  # noqa
            esito, messaggio = "errore", f"errore inatteso: {e}"
        registra(f"esito: {esito}: {messaggio}")
        segna_azione(a, esito, messaggio)
    if not riavvii:
        return False
    avvio = avvio_attuale()
    for a in riavvii:                        # piu' richieste insieme: un riavvio solo
        segna_azione(a, "in_corso", IN_CORSO["riavvia-raspberry"], avvio=avvio)
    registra(f"=== comando dalla pagina: riavvia-raspberry ({', '.join(a['id'] for a in riavvii)})")
    os.sync()
    r = esegui(["systemctl", "reboot"], 60)
    if r.returncode != 0:
        for a in riavvii:
            segna_azione(a, "errore", "il Raspberry non accetta il riavvio: " + ultima_riga(r.stdout + r.stderr))
        return False
    return True


def azione_riavvia_programma(a: dict, reg: dict) -> Tuple[str, str]:
    r = esegui(["systemctl", "restart", "mesh2tak"], 180)
    if r.returncode != 0:
        raise Errore("il programma del gateway non si riavvia: " + ultima_riga(r.stdout + r.stderr))
    if ponte_sano(versione_installata()):
        return "fatto", "programma del gateway riavviato"
    return "errore", "dopo il riavvio il programma del gateway non risponde: leggi il registro"


def azione_riavvia_radio(a: dict, reg: dict) -> Tuple[str, str]:
    collegamento = configurazione().get("meshtastic", "collegamento", fallback="").strip()
    if collegamento.startswith("serial:"):
        # radio USB: il ponte la tiene aperta, quindi si ferma mentre il comando di riavvio arriva alla radio
        esegui(["systemctl", "stop", "mesh2tak"], 180)
        try:
            r = esegui([os.path.join(DIR, "venv", "bin", "python"), os.path.join(DIR, "mesh2tak.py"), "--riavvia-nodo",
                        collegamento], 240)
        finally:
            esegui(["systemctl", "start", "mesh2tak"], 180)
        if "ESITO riavvio=ok" not in (r.stdout or ""):
            raise Errore("la radio USB non ha preso il comando: " + ultima_riga(r.stdout + r.stderr))
        return "fatto", "radio USB riavviata: il gateway si ricollega da solo entro un minuto"
    r = esegui(["systemctl", "restart", "meshtasticd"], 180)
    if r.returncode != 0:
        raise Errore("meshtasticd non si riavvia: " + ultima_riga(r.stdout + r.stderr))
    time.sleep(ATTESA_RADIO_S)
    if esegui(["systemctl", "is-active", "--quiet", "meshtasticd"], 30).returncode != 0:
        return "errore", "dopo il riavvio meshtasticd non e' attivo: leggi il registro"
    return "fatto", "radio riavviata (meshtasticd): il gateway si ricollega da solo entro un minuto"


def oscura(testo: str) -> str:
    """Il registro va sulla pagina: via chiavi, password e il link del canale (contiene la chiave)."""
    t = re.sub(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
               "[chiave privata tolta]", testo, flags=re.S)
    t = re.sub(r"(https?://(?:www\.)?meshtastic\.org/[ev]/)\S*", r"\1[canale tolto]", t)
    t = re.sub(r"(?i)\b(psk|password|passwd|pass|secret|token|m2t_pass)(\s*[:=]\s*)\S+", r"\1\2[tolto]", t)
    return re.sub(r"[A-Za-z0-9+/]{20,}={1,2}", "[tolto]", t)       # chiavi in base64 (es. quella di un canale)


def raccogli_registro() -> str:
    parti = [f"Registro del gateway (mesh2tak {versione_installata() or '?'}) del {time.strftime('%d/%m/%Y alle %H:%M')}",
             "Chiavi, password e link del canale sono tolti.", ""]

    def aggiungi(titolo: str, testo: str) -> None:
        testo = testo.rstrip()
        if len(testo) > 300_000:
            testo = "...\n" + testo[-300_000:]
        parti.extend([f"===== {titolo}", testo or "(niente)", ""])

    def comando(titolo: str, cmd: List[str]) -> None:
        r = esegui(cmd, 60)
        aggiungi(titolo, (r.stdout or "") + (r.stderr or ""))

    def coda(titolo: str, percorso: str, righe: int) -> None:
        try:
            with open(percorso, "rb") as f:
                f.seek(max(0, os.fstat(f.fileno()).st_size - 400_000))
                testo = f.read().decode("utf-8", "replace")
            aggiungi(titolo, "\n".join(testo.splitlines()[-righe:]))
        except OSError:
            aggiungi(titolo, "(nessun file)")

    comando("Servizi", ["systemctl", "--no-pager", "--lines=0", "status", "mesh2tak", "meshtasticd",
                        "mesh2tak-aggiorna.timer", "mesh2tak-aggiorna.path"])
    comando("Raspberry: acceso da, spazio, memoria, corrente",
            ["sh", "-c", "uptime; echo; df -h /; echo; free -m; command -v vcgencmd >/dev/null && vcgencmd get_throttled"])
    comando("Programma del gateway (mesh2tak), ultime 400 righe",
            ["journalctl", "-u", "mesh2tak", "-n", "400", "--no-pager", "-o", "short-iso"])
    comando("Radio (meshtasticd), ultime 200 righe",
            ["journalctl", "-u", "meshtasticd", "-n", "200", "--no-pager", "-o", "short-iso"])
    comando("Errori del sistema da quando e' acceso", ["journalctl", "-p", "err", "-b", "-n", "100", "--no-pager",
                                                       "-o", "short-iso"])
    coda("Aggiornamenti e comandi dalla pagina", LOG, 200)
    coda("Installazione", LOG_INSTALLAZIONE, 150)
    return oscura("\n".join(parti))


def scrivi_per_il_ponte(nome: str, testo: str) -> None:
    """Un file che legge solo il programma del ponte (gruppo mesh2tak), per la pagina della rete."""
    os.makedirs(STATO_DIR, exist_ok=True)
    f = os.path.join(STATO_DIR, nome)
    try:
        os.unlink(f + ".nuovo")
    except OSError:
        pass
    fd = os.open(f + ".nuovo", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
    try:
        os.write(fd, testo.encode("utf-8"))
        try:
            os.fchown(fd, 0, grp.getgrnam("mesh2tak").gr_gid)
        except (KeyError, PermissionError):
            pass                              # le prove, senza root
        os.fchmod(fd, 0o640)
    finally:
        os.close(fd)
    os.replace(f + ".nuovo", f)


def azione_registro(a: dict, reg: dict) -> Tuple[str, str]:
    testo = raccogli_registro()
    scrivi_per_il_ponte(REGISTRO_PAGINA, testo)
    return "fatto", f"registro pronto ({testo.count(chr(10))} righe)"


def controlla_impostazioni(d) -> Dict[str, object]:
    """Solo le impostazioni previste, nei loro limiti: le manda la pagina, ma qui si controlla da capo."""
    if not isinstance(d, dict) or not d:
        raise Errore("nessuna impostazione da cambiare")
    for k, v in d.items():
        if k not in IMPOSTAZIONI:
            raise Errore(f"impostazione sconosciuta: {str(k)[:40]}")
        _, tipo, minimo, massimo = IMPOSTAZIONI[k]
        if tipo == "squadra":
            ok = v in SQUADRE
        elif tipo == "si_no":
            ok = isinstance(v, bool)
        elif tipo == "reti":
            ok = isinstance(v, str) and (v == "" or bool(RE_RETI.match(v))) and len(set(v.split(","))) == len(v.split(","))
        elif tipo == "conversione":
            ok = isinstance(v, str) and v in CONVERSIONI
        else:
            ok = (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                  and minimo <= v <= massimo)
        if not ok:
            raise Errore(f"valore non valido per {k}")
    return dict(d)


def controlla_inoltro(reti: str) -> None:
    """La copia dei pacchetti verso altri server chiesta dalla pagina: il gateway deve essere nella rete (nome e
    chiave), e tra gli altri server non ci puo' essere il suo."""
    if not reti:
        return
    cfg = configurazione()
    nome = cfg.get("accesso_esterno", "nome", fallback="").strip()
    principale = cfg.get("accesso_esterno", "rete", fallback="").strip().rstrip("/")
    chiave = cfg.get("accesso_esterno", "chiave", fallback="/etc/mesh2tak/accesso/chiave").strip()
    if not nome or not os.path.isfile(chiave):
        raise Errore("per mandare una copia ad altri server il gateway deve avere nome e chiave nella rete")
    if principale and principale in reti.split(","):
        raise Errore("tra gli altri server c'e' la pagina della rete di questo gateway: li' c'e' gia'")


def controlla_conversione(dove: str) -> None:
    """Chi converte, chiesto dalla pagina: al server si puo' affidare solo se il gateway e' collegato alla rete; al
    gateway si torna solo se ha ancora il suo certificato del TAK Server (uno nato 'server' non l'ha mai avuto)."""
    cfg = configurazione()
    if dove == "server":
        nome = cfg.get("accesso_esterno", "nome", fallback="").strip()
        chiave = cfg.get("accesso_esterno", "chiave", fallback="/etc/mesh2tak/accesso/chiave").strip()
        if not si(cfg, "accesso_esterno", "attivo") or not nome or not os.path.isfile(chiave):
            raise Errore("per affidare la conversione al server il gateway deve essere collegato alla pagina della rete")
        return
    host = cfg.get("tak", "host", fallback="").strip()
    certificato = cfg.get("tak", "certificato", fallback="/etc/mesh2tak/client.pem").strip()
    chiave = cfg.get("tak", "chiave", fallback="/etc/mesh2tak/client.key").strip()
    if not host or not os.path.isfile(certificato) or not os.path.isfile(chiave):
        raise Errore("questo gateway non ha un suo certificato del TAK Server: per convertire da solo va reinstallato "
                     "con il pacchetto del TAK Server")


def testo_valore(v) -> str:
    if isinstance(v, bool):
        return "si" if v else "no"
    if isinstance(v, (int, float)):
        return f"{float(v):.2f}".rstrip("0").rstrip(".")
    return str(v)


def cambia_impostazioni(testo: str, valori: Dict[str, object]) -> Tuple[str, List[str]]:
    """mesh2tak.conf con i valori nuovi; commenti e il resto restano com'erano. (testo nuovo, voci cambiate)"""
    righe = testo.splitlines(keepends=True)
    if righe and not righe[-1].endswith("\n"):
        righe[-1] += "\n"
    cambiate = []
    for chiave, valore in valori.items():
        sezione, nuovo = IMPOSTAZIONI[chiave][0], testo_valore(valore)
        impostazione, chiave = chiave, NOMI_NEL_FILE.get(chiave, chiave)
        attuale, dove, fine_sezione = None, None, None
        for i, r in enumerate(righe):
            m = re.match(r"^\s*\[([^\]]+)\]\s*$", r)
            if m:
                attuale = m.group(1).strip().lower()
                continue
            if attuale == sezione:
                fine_sezione = i
                if dove is None and re.match(rf"^\s*{chiave}\s*=", r):
                    dove = i
        if dove is not None:
            m = re.match(rf"^(\s*{chiave}\s*=\s*)([^#;\r\n]*?)(\s*[#;][^\r\n]*)?(\r?\n)$", righe[dove])
            if m and m.group(2) == nuovo:
                continue
            righe[dove] = (m.group(1) + nuovo + (m.group(3) or "") + m.group(4)) if m else f"{chiave} = {nuovo}\n"
        elif impostazione == "inoltro_reti" and not nuovo:
            continue                             # spenta ed e' gia' spenta: niente da scrivere
        elif impostazione == "conversione" and nuovo == "gateway":
            continue                             # converte il gateway, ed e' gia' cosi': niente da scrivere
        elif fine_sezione is not None:
            while fine_sezione > 0 and not righe[fine_sezione].strip():
                fine_sezione -= 1                # dopo l'ultima riga piena della sezione
            righe.insert(fine_sezione + 1, f"{chiave} = {nuovo}\n")
        else:
            righe.extend(["\n", f"[{sezione}]\n", f"{chiave} = {nuovo}\n"])
        if impostazione == "inoltro_reti":
            cambiate.append(f"copia dei pacchetti anche a {nuovo.replace(',', ', ')}" if nuovo else
                            "copia dei pacchetti verso altri server spenta")
        elif impostazione == "conversione":
            cambiate.append("i pacchetti li converte il server della rete" if nuovo == "server" else
                            "i pacchetti li converte di nuovo il gateway")
        else:
            cambiate.append(f"{chiave} = {nuovo}")
    return "".join(righe), cambiate


def scrivi_conf(testo: str) -> None:
    with open(CONF + ".nuovo", "w", encoding="utf-8") as f:
        f.write(testo)
    os.chmod(CONF + ".nuovo", 0o644)
    os.replace(CONF + ".nuovo", CONF)


def azione_impostazioni(a: dict, reg: dict) -> Tuple[str, str]:
    valori = controlla_impostazioni(a["valori"])
    if "inoltro_reti" in valori:
        controlla_inoltro(str(valori["inoltro_reti"]))
    if "conversione" in valori:
        controlla_conversione(str(valori["conversione"]))
    try:
        with open(CONF, encoding="utf-8") as f:
            prima = f.read()
    except OSError as e:
        raise Errore(f"non leggo la configurazione del gateway ({e.strerror})")
    nuovo, cambiate = cambia_impostazioni(prima, valori)
    if not cambiate:
        return "fatto", "niente da cambiare: le impostazioni erano gia' queste"
    with open(CONF + ".prima-della-pagina", "w", encoding="utf-8") as f:
        f.write(prima)                        # quella di prima, anche per tornarci a mano
    scrivi_conf(nuovo)
    installata = versione_installata()
    esegui(["systemctl", "restart", "mesh2tak"], 180)
    if ponte_sano(installata):
        return "fatto", "impostazioni salvate: " + ", ".join(cambiate)
    scrivi_conf(prima)
    esegui(["systemctl", "restart", "mesh2tak"], 180)
    return "errore", "con le impostazioni nuove il gateway non ripartiva: rimesse quelle di prima"


def dati_ssh(reg: dict) -> dict:
    utente, host, porta, chiavi = (str(reg.get("utente", "")), str(reg.get("ssh_host", "")), reg.get("ssh_porta", 22),
                                   reg.get("chiavi_host"))
    if (not RE_UTENTE.match(utente) or not RE_HOST.match(host) or isinstance(porta, bool) or not isinstance(porta, int)
            or not 1 <= porta <= 65535 or not isinstance(chiavi, list) or not chiavi
            or not all(isinstance(c, str) and RE_CHIAVE_HOST.match(c.strip()) for c in chiavi)):
        raise Errore("registrazione del server non valida per SSH")
    return {"utente": utente, "host": host, "porta": porta, "chiavi": [c.strip() for c in chiavi]}


def chiedi_al_server(reg: dict, comando: str, attesa: float = 90) -> subprocess.CompletedProcess:
    """Il comando del ponte sul server della rete (utente del ponte, comando forzato), con la chiave del tunnel. Le
    chiavi del server arrivano con la registrazione, via HTTPS: niente fiducia alla cieca."""
    s = dati_ssh(reg)
    noti = os.path.join(STATO_DIR, "server-rete.known_hosts")
    with open(os.open(noti, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
        f.writelines(f"mesh2tak-rete {c}\n" for c in s["chiavi"])
    chiave = configurazione().get("accesso_esterno", "chiave", fallback="/etc/mesh2tak/accesso/chiave").strip()
    return esegui([SSH, "-F", "/dev/null", "-T", "-i", chiave, "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                   "-o", "BatchMode=yes", "-o", "PasswordAuthentication=no", "-o", "KbdInteractiveAuthentication=no",
                   "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={noti}",
                   "-o", "GlobalKnownHostsFile=/dev/null", "-o", "HostKeyAlias=mesh2tak-rete", "-o", "UpdateHostKeys=no",
                   "-o", "CheckHostIP=no", "-o", "ConnectTimeout=20", "-o", "LogLevel=ERROR",
                   "-p", str(s["porta"]), f"{s['utente']}@{s['host']}", comando], attesa)


def azione_certificato(a: dict, reg: dict) -> Tuple[str, str]:
    script = os.path.join(DIR, "installatore.sh")
    if not os.path.isfile(script):
        raise Errore("sul Raspberry manca l'installatore: aggiorna il gateway dalla pagina, poi riprova")
    r = chiedi_al_server(reg, "certificato")
    if r.returncode == 3:
        raise Errore("sul server non c'e' un certificato da installare per questo gateway (gia' installato o scaduto): "
                     "caricalo di nuovo")
    if r.returncode != 0:
        raise Errore("il server della rete non ha dato il certificato (" + ultima_riga(r.stderr or r.stdout) + ")")
    try:
        c = json.loads(r.stdout)
        pacchetto = base64.b64decode(str(c["pacchetto"]), validate=True)
        nome, password, host = str(c["nome_pacchetto"]), str(c.get("password") or ""), str(c.get("host") or "")
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise Errore("certificato ricevuto dal server non valido")
    if (not RE_PACCHETTO.match(nome) or not 0 < len(pacchetto) <= 1 << 20 or not password.isprintable()
            or len(password) > 128 or (host and not RE_HOST.match(host))):
        raise Errore("certificato ricevuto dal server non valido")
    host = host or configurazione().get("tak", "host", fallback="").strip()
    cartella = os.path.join(STATO_DIR, "certificato")
    shutil.rmtree(cartella, ignore_errors=True)
    os.makedirs(cartella, mode=0o700)
    file_pacchetto = os.path.join(cartella, nome)
    with open(os.open(file_pacchetto, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(pacchetto)
    ambiente = {"MESH2TAK_PASSWORD": password or "atakatak"}
    if host and RE_HOST.match(host):
        ambiente["MESH2TAK_HOST"] = host
    try:
        esito, testo = lancia(script, (file_pacchetto,), ambiente)
    finally:
        shutil.rmtree(cartella, ignore_errors=True)
    if esito != 0:
        return "errore", "certificato non installato: " + ultima_riga(testo)
    fatto = chiedi_al_server(reg, "certificato-fatto", 45)   # sul server non serve piu'
    if fatto.returncode != 0:
        registra("il server non ha tolto il certificato consegnato (lo toglie da solo dopo un giorno)")
    if not ponte_sano(versione_installata()):
        return "errore", "certificato installato, ma il gateway non riparte: leggi il registro"
    if "Il TAK Server non ha accettato il collegamento" in testo:
        return "errore", ("certificato installato, ma il TAK Server non accetta il collegamento: controlla nella "
                          "console infra-TAK che sia quello del gateway")
    m = re.search(r"certificato '([^'\n]*)' \(scade: ([^)\n]*)\)", testo)
    return "fatto", "certificato sostituito" + (f": '{m.group(1)}', scade {m.group(2)}" if m else "")


def azione_reimposta_radio(a: dict, reg: dict) -> Tuple[str, str]:
    script = os.path.join(DIR, "installatore.sh")
    if not os.path.isfile(script):
        raise Errore("sul Raspberry manca l'installatore: aggiorna il gateway dalla pagina, poi riprova")
    esito, testo = lancia(script, ("--reimposta-radio",), durata_s=20 * 60)
    if esito != 0:
        return "errore", "radio non reimpostata: " + ultima_riga(testo)
    return "fatto", "radio del gateway come all'installazione; le altre impostazioni scelte dall'app restano"


# ---- Il firmware della radio del gateway (meshtasticd), aggiornato dalla pagina della rete (dalla 1.34.0) ----
# Sul Raspberry meshtasticd resta fermo alla versione installata: gli aggiornamenti automatici non lo toccano, perche'
# una versione nuova puo' cambiare la rete radio. Finora si aggiornava solo dal terminale (--aggiorna-meshtasticd, che
# fa le stesse cose). Il comando "aggiorna-radio" lo fa dalla pagina, con due cautele in piu':
# - una SERIE nuova (da 2.7 a 2.8) non si installa per sbaglio: va chiesta apposta ("serie_nuova"), perche' puo'
#   cambiare il numero del nodo e le impostazioni; dentro la stessa serie basta il comando;
# - se dopo l'aggiornamento la radio non riparte, torna la versione di prima. L'archivio da cui si scarica tiene solo
#   l'ultima versione, e apt i pacchetti che non si possono piu' scaricare li cancella: il pacchetto della versione
#   installata si tiene da parte qui (preso tra quelli che apt ha gia' scaricato, o scaricato finche' c'e').
# In radio.json (lo legge il programma del gateway, per la pagina) la versione installata e quella che si puo' avere.
RADIO = "radio.json"
PACCHETTO_RADIO = "meshtasticd"
SCORTA_RADIO = "meshtasticd-di-prima.deb"
RADIO_OGNI_S = 3600.0
ARCHIVIO_APT = os.environ.get("MESH2TAK_PROVA_ARCHIVIO_APT", "/var/cache/apt/archives")
ATTESA_RADIO_NUOVA_S = float(os.environ.get("MESH2TAK_AGGIORNA_ATTESA_RADIO_NUOVA", "90"))
ATTESA_RADIO_PRIMA_S = float(os.environ.get("MESH2TAK_AGGIORNA_ATTESA_RADIO_PRIMA", "5"))
APT = ["apt-get", "-o", "Acquire::Retries=3", "-o", "Acquire::http::Timeout=30", "-o", "Acquire::https::Timeout=30",
       "-o", "DPkg::Lock::Timeout=600"]


def esegui_c(comando: List[str], attesa: float = 120, cartella: Optional[str] = None) -> subprocess.CompletedProcess:
    """Come esegui, ma con i messaggi in inglese (si leggono) e senza domande."""
    ambiente = dict(os.environ, LC_ALL="C", LANG="C", DEBIAN_FRONTEND="noninteractive")
    try:
        return subprocess.run(comando, capture_output=True, text=True, errors="replace", timeout=attesa,
                              stdin=subprocess.DEVNULL, env=ambiente, cwd=cartella)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(comando, 124, "", f"{comando[0]}: non ha finito in {attesa:.0f} s")
    except OSError as e:
        return subprocess.CompletedProcess(comando, 127, "", f"{comando[0]}: {e}")


def versione_radio() -> str:
    """La versione installata di meshtasticd; vuoto se non c'e' (gateway con la radio USB) o se e' rimasto a meta'."""
    r = esegui_c(["dpkg-query", "-W", "-f=${db:Status-Abbrev}|${Version}", PACCHETTO_RADIO], 30)
    stato, _, versione = (r.stdout or "").strip().partition("|")
    return versione.strip() if r.returncode == 0 and stato.strip()[1:2] == "i" else ""


def candidata_radio() -> str:
    """La versione che apt installerebbe adesso (quella dell'ultimo elenco scaricato); vuoto se non si sa."""
    r = esegui_c(["apt-cache", "policy", PACCHETTO_RADIO], 60)
    m = re.search(r"^\s*Candidate:\s*(\S+)", r.stdout or "", re.M)
    return m.group(1) if r.returncode == 0 and m and m.group(1) != "(none)" else ""


def serie_radio(versione: str) -> str:
    """'2.7' da '2.7.26.54e0d8d~...': dentro una serie le radio restano quelle che sono."""
    m = re.match(r"^(?:\d+:)?(\d+)\.(\d+)", versione)
    return f"{m.group(1)}.{m.group(2)}" if m else ""


def corta(versione: str) -> str:
    """Per i messaggi: '2.7.26' da '2.7.26.54e0d8d~obs...'."""
    m = re.match(r"^(?:\d+:)?(\d+\.\d+\.\d+)", versione)
    return m.group(1) if m else versione[:40]


def da_a(prima: str, dopo: str) -> str:
    """'dalla 2.7.26 alla 2.7.27'; per intero quando cambia solo il pacchetto (stesso firmware, rifatto)."""
    if corta(prima) == corta(dopo):
        return f"dalla {prima[:60]} alla {dopo[:60]}"
    return f"dalla {corta(prima)} alla {corta(dopo)}"


def piu_nuova(a: str, b: str) -> bool:
    return bool(a and b) and esegui_c(["dpkg", "--compare-versions", a, "gt", b], 30).returncode == 0


def versione_del_pacchetto(percorso: str) -> str:
    r = esegui_c(["dpkg-deb", "-f", percorso, "Version"], 30)
    return (r.stdout or "").strip() if r.returncode == 0 else ""


def metti_da_parte(percorso: str) -> str:
    scorta = os.path.join(STATO_DIR, SCORTA_RADIO)
    os.makedirs(STATO_DIR, exist_ok=True)
    shutil.copyfile(percorso, scorta + ".nuovo")
    os.chmod(scorta + ".nuovo", 0o644)
    os.replace(scorta + ".nuovo", scorta)
    return scorta


def pacchetto_di_prima(versione: str, scarica_se_manca: bool = False) -> str:
    """Il pacchetto della versione installata, tenuto da parte: quello gia' messo qui, o uno che apt ha ancora tra i
    suoi scaricati, o (scarica_se_manca) scaricato adesso, finche' l'archivio lo offre. Vuoto se non c'e'."""
    scorta = os.path.join(STATO_DIR, SCORTA_RADIO)
    if os.path.isfile(scorta) and versione_del_pacchetto(scorta) == versione:
        return scorta
    try:
        nomi = sorted(n for n in os.listdir(ARCHIVIO_APT) if n.startswith(PACCHETTO_RADIO + "_") and n.endswith(".deb"))
    except OSError:
        nomi = []
    for nome in nomi:
        percorso = os.path.join(ARCHIVIO_APT, nome)
        if os.path.isfile(percorso) and not os.path.islink(percorso) and versione_del_pacchetto(percorso) == versione:
            try:
                return metti_da_parte(percorso)
            except OSError:
                return percorso
    if not scarica_se_manca:
        return ""
    import tempfile
    os.makedirs(STATO_DIR, exist_ok=True)
    for vecchia in os.listdir(STATO_DIR):          # lasciate da uno scaricamento interrotto
        if vecchia.startswith(".scarico-"):
            shutil.rmtree(os.path.join(STATO_DIR, vecchia), ignore_errors=True)
    cartella = tempfile.mkdtemp(prefix=".scarico-", dir=STATO_DIR)
    try:
        r = esegui_c(APT + ["download", f"{PACCHETTO_RADIO}={versione}"], 600, cartella=cartella)
        for nome in sorted(os.listdir(cartella)) if r.returncode == 0 else []:
            percorso = os.path.join(cartella, nome)
            if (nome.endswith(".deb") and os.path.isfile(percorso) and not os.path.islink(percorso)
                    and versione_del_pacchetto(percorso) == versione):
                registra(f"messo da parte il pacchetto di meshtasticd {versione}, per poter tornare indietro")
                return metti_da_parte(percorso)
    except OSError:
        pass
    finally:
        shutil.rmtree(cartella, ignore_errors=True)
    return ""


def nota_radio(forza: bool = False) -> None:
    """Scrive per la pagina la versione installata e quella disponibile; al massimo una volta all'ora, o quando
    cambia quella installata. L'elenco delle versioni lo aggiorna il Raspberry da se' una volta al giorno (e il
    comando della pagina prima di decidere). Non deve mai fermare il resto: un errore qui si scrive e basta."""
    try:
        prima = leggi_json(RADIO)
        installata = versione_radio()
        if (not forza and (prima.get("installata") or "") == installata
                and 0 <= time.time() - float(prima.get("controllato") or 0) < RADIO_OGNI_S):
            return
        disponibile = candidata_radio() if installata else ""
        nuova = piu_nuova(disponibile, installata)
        scrivi_json(RADIO, {"formato": 1, "installata": installata or None,
                            "disponibile": disponibile if nuova else None,
                            "serie_nuova": nuova and serie_radio(disponibile) != serie_radio(installata),
                            "ritorno": bool(installata and pacchetto_di_prima(installata, scarica_se_manca=True)),
                            "controllato": int(time.time())})
    except Exception as e:  # noqa
        registra_una_volta(f"firmware della radio: non riesco a guardare le versioni ({e})")


def radio_risponde(attesa: float) -> bool:
    """meshtasticd e' attivo e accetta collegamenti, li' dove si collega il programma del gateway."""
    import socket
    m = re.match(r"^tcp:([^:\s]+):(\d{2,5})$", configurazione().get("meshtastic", "collegamento", fallback="").strip())
    dove = (m.group(1), int(m.group(2))) if m else ("127.0.0.1", 4403)
    fine = time.time() + attesa
    while True:
        if esegui(["systemctl", "is-active", "--quiet", PACCHETTO_RADIO], 30).returncode == 0:
            try:
                socket.create_connection(dove, timeout=3).close()
                return True
            except OSError:
                pass
        if time.time() >= fine:
            return False
        time.sleep(min(3.0, max(0.2, attesa / 10)))


def rimetti(prima: str, pacchetto: str) -> Tuple[bool, bool]:
    """Reinstalla la versione di prima dal pacchetto tenuto da parte: (rimessa, la radio risponde)."""
    r = esegui_c(["dpkg", "-i", "--force-confold", "--force-downgrade", pacchetto], 900)
    registra((r.stdout or "") + (r.stderr or ""))
    esegui(["systemctl", "restart", PACCHETTO_RADIO], 180)
    rimessa = r.returncode == 0 and versione_radio() == prima
    return rimessa, rimessa and radio_risponde(ATTESA_RADIO_NUOVA_S)


def azione_aggiorna_radio(a: dict, reg: dict) -> Tuple[str, str]:
    prima = versione_radio()
    if not prima:
        raise Errore("su questo gateway non c'e' meshtasticd (ha la radio USB, o il pacchetto e' rimasto a meta': "
                     "leggi il registro): il firmware di una radio USB si aggiorna collegandola a un computer")
    rispondeva = radio_risponde(ATTESA_RADIO_PRIMA_S)
    registra(f"meshtasticd installato: {prima}" + ("" if rispondeva else " (la radio adesso non risponde)"))
    esegui_c(["apt-mark", "unhold", PACCHETTO_RADIO], 60)
    try:
        r = esegui_c(APT + ["update", "-q"], 900)
        registra((r.stdout or "") + (r.stderr or ""))
        if r.returncode != 0:
            raise Errore("non riesco a leggere l'elenco delle versioni (il Raspberry e' collegato a internet?): "
                         f"resta la {corta(prima)}")
        nuova = candidata_radio()
        if not piu_nuova(nuova, prima):
            return "fatto", (f"il firmware della radio e' gia' all'ultima versione stabile ({corta(prima)}): "
                             "niente da fare")
        if serie_radio(nuova) != serie_radio(prima) and a["valori"].get("serie_nuova") is not True:
            return "errore", (f"la versione disponibile e' la {corta(nuova)}, di una serie nuova (ora c'e' la "
                              f"{corta(prima)}): puo' cambiare il numero della radio sulla rete e le sue impostazioni. "
                              "Non l'ho installata: va chiesta apposta dalla pagina")
        di_prima = pacchetto_di_prima(prima)
        r = esegui_c(APT + ["install", "-y", "-q", "--only-upgrade", "-o", "Dpkg::Options::=--force-confold",
                            PACCHETTO_RADIO], 1500)
        registra((r.stdout or "") + (r.stderr or ""))
        dopo = versione_radio()
        if dopo == prima:
            # non installata: e' rimasta quella di prima (se intanto si e' fermata, riparte)
            if rispondeva and not radio_risponde(10):
                esegui(["systemctl", "restart", PACCHETTO_RADIO], 180)
            raise Errore(f"l'aggiornamento alla {corta(nuova)} non e' riuscito ({ultima_riga(r.stdout + r.stderr)}): "
                         f"resta la {corta(prima)}")
        if dopo:
            esegui(["systemctl", "restart", PACCHETTO_RADIO], 180)
            if radio_risponde(ATTESA_RADIO_NUOVA_S):
                return "fatto", (f"firmware della radio aggiornato {da_a(prima, dopo)}: il gateway si ricollega "
                                 "da solo entro un minuto")
            if not rispondeva:
                # non funzionava gia' prima: tornare indietro non serve (magari l'aggiornamento era per questo)
                return "errore", (f"firmware aggiornato {da_a(prima, dopo)}, ma la radio non risponde, come gia' prima "
                                  "dell'aggiornamento: leggi il registro")
            guasto = f"con la {corta(dopo)} la radio non ripartiva"
        else:
            guasto = f"l'aggiornamento alla {corta(nuova)} si e' fermato a meta' ({ultima_riga(r.stdout + r.stderr)})"
        registra(guasto)
        if not di_prima:
            return "errore", (f"{guasto}, e il pacchetto della {corta(prima)} sul Raspberry non c'e' piu': "
                              "leggi il registro")
        rimessa, risponde = rimetti(prima, di_prima)
        if rimessa and risponde:
            return "errore", f"{guasto}: ho rimesso la {corta(prima)}, e il gateway funziona come prima"
        if rimessa:
            return "errore", f"{guasto}: ho rimesso la {corta(prima)}, ma la radio non risponde: leggi il registro"
        return "errore", f"{guasto}, e non sono riuscito a rimettere la {corta(prima)}: leggi il registro"
    finally:
        esegui_c(["apt-mark", "hold", PACCHETTO_RADIO], 60)
        nota_radio(forza=True)


FUNZIONI: Dict[str, Callable[[dict, dict], Tuple[str, str]]] = {
    "riavvia-programma": azione_riavvia_programma, "riavvia-radio": azione_riavvia_radio,
    "registro": azione_registro, "impostazioni": azione_impostazioni, "certificato": azione_certificato,
    "reimposta-radio": azione_reimposta_radio, "aggiorna-radio": azione_aggiorna_radio}


def principale() -> int:
    if os.geteuid() != 0 and not os.environ.get("MESH2TAK_PROVA_GITHUB"):
        print("Va avviato da root (lo fa il timer mesh2tak-aggiorna).")
        return 1
    os.makedirs(STATO_DIR, exist_ok=True)
    blocco = open(os.path.join(STATO_DIR, ".blocco"), "w")
    try:
        fcntl.flock(blocco, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                               # un aggiornamento o un comando e' gia' in corso
    stato = leggi_stato()
    installata = versione_installata()
    if stato.get("stato") == "in_corso":      # col blocco libero non e' in corso niente: interrotto (riavvio?)
        if installata and stato.get("versione") == installata:
            stato = scrivi_stato(**dict(stato, stato="fatto",
                                        messaggio=f"aggiornato dalla {stato.get('da') or '?'} alla {installata}"))
        else:
            stato = scrivi_stato(**dict(stato, stato="errore", messaggio=f"l'aggiornamento alla {stato.get('versione')}"
                                        " si e' interrotto (Raspberry spento o riavviato?)"))
    if chiudi_interrotte():
        return 0                               # il Raspberry sta per riavviarsi: il resto dopo
    try:
        return comandi_e_aggiornamenti(stato, installata)
    finally:
        nota_radio()                           # (1.34.0) dopo i comandi: puo' scaricare, e nessuno deve aspettare


def comandi_e_aggiornamenti(stato: dict, installata: Optional[str]) -> int:
    reg = leggi_registrazione()
    if reg is not None and esegui_azioni(reg):
        return 0                               # il Raspberry si riavvia: il resto al prossimo giro
    # (1.31.0) gli altri server con tutte le funzioni: i loro comandi, e la versione piu' nuova che uno chiede
    richieste = [richiesta_aggiornamento(reg)]
    for rete, reg_altro in registrazioni_degli_altri():
        if esegui_azioni(reg_altro, altro=rete):
            return 0
        richieste.append(richiesta_aggiornamento(reg_altro))
    richieste = [x for x in richieste if x]
    r = max(richieste, key=lambda x: numeri(x[0])) if richieste else None
    if not r or not installata:
        return 0
    versione, chiesto, reimposta = r
    if numeri(versione) <= numeri(installata):
        return 0                               # gia' fatto, o una versione piu' vecchia: mai indietro
    ora = time.time()
    tentativi = 0
    if stato.get("richiesta") == [versione, chiesto]:
        tentativi = int(stato.get("tentativi") or 0)
        if tentativi >= TENTATIVI:
            return 0
        if stato.get("stato") in ("errore", "ripristinato") and ora - float(stato.get("quando") or 0) < RIPROVA_S:
            return 0
    base = {"versione": versione, "da": installata, "richiesta": [versione, chiesto], "tentativi": tentativi + 1}
    scrivi_stato(stato="in_corso", messaggio=f"aggiornamento alla {versione} in corso", **base)
    registra(f"=== aggiornamento {installata} -> {versione} (tentativo {tentativi + 1})"
             + (", con la radio da reimpostare" if reimposta else ""))
    try:
        esito, messaggio = aggiorna(versione, installata, reimposta)
    except Errore as e:
        esito, messaggio = "errore", str(e)
    except Exception as e:  # noqa
        esito, messaggio = "errore", f"errore inatteso: {e}"
    registra(f"esito: {esito}: {messaggio}")
    scrivi_stato(stato=esito, messaggio=messaggio, **base)
    return 0 if esito == "fatto" else 1


if __name__ == "__main__":
    sys.exit(principale())
