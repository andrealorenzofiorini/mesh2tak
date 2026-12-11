"""Conversione nel server (dalla 1.27.0), la parte del server: le funzioni dello script della rete provate una per una
su una cartella di prova, senza sshd ne' Caddy (quelli veri sono in test_rete_conversione_e2e.py)."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import time

import pytest

from conftest import RADICE

CHIAVE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb mesh2tak-casa@raspberry"


class Imp:
    tipo = "infra-tak"
    dominio = "prova.lan"
    pagine_dei_gateway = True
    dati = {}

    def host(self, nome=None):
        return f"meshtastic-{nome}.prova.lan" if nome else "meshtastic.prova.lan"

    def url(self, nome=None):
        return "https://" + self.host(nome)


@pytest.fixture
def rete(tmp_path, monkeypatch):
    """Lo script del server caricato come modulo, con la radice in una cartella di prova e senza toccare il sistema."""
    monkeypatch.setenv("RETE_PROVA_RADICE", str(tmp_path))
    monkeypatch.setenv("RETE_PROVA_ATTESA_CONVERSIONE", "0")
    spec = importlib.util.spec_from_file_location(f"rete_prova_{time.time_ns()}",
                                                  os.path.join(RADICE, "server", "rete_meshtastic.py"))
    r = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = r
    spec.loader.exec_module(r)
    r.chiamate = []
    r.esegui = lambda comando, **k: (r.chiamate.append(" ".join(comando)),
                                     subprocess.CompletedProcess(comando, 0, "", ""))[1]
    r.prepara_convertitore_vero = r.prepara_convertitore
    for nome in ("prepara_sshd", "prepara_convertitore"):
        setattr(r, nome, lambda *a, _n=nome, **k: r.chiamate.append(_n))
    r.prepara_utente = lambda nome: r.utente_ponte(nome)
    r.chiudi_sessioni = lambda utente: r.chiamate.append(f"chiudi {utente}")
    r.scrivi_sito = lambda imp, reg: r.chiamate.append("sito")
    r.porte_in_ascolto = lambda: set()
    r.porta_ssh = lambda: 22
    r.chiavi_host = lambda: ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]
    r.svegli = []
    r.sveglia_ponte = lambda porta: (r.svegli.append(porta), True)[1]
    r.dice = {"dove": None}
    r.dove_converte = lambda porta: r.dice["dove"]
    r.imp = Imp()
    yield r
    sys.modules.pop(spec.name, None)


def certificato(r):
    d = r.P(r.CONV_CONF_DIR)
    os.makedirs(d, exist_ok=True)
    for f in ("client.pem", "client.key"):
        open(os.path.join(d, f), "w").write("x")
    open(r.P(r.CONV_TAK), "w").write(json.dumps({"formato": 1, "host": "tak.prova.lan", "porta": 8089}))


def registro(r, **ponti):
    reg = {"formato": 1, "ponti": ponti, "authentik": {"ponti": {}}}
    for n, p in ponti.items():
        p.setdefault("chiave", CHIAVE)
        p.setdefault("impronta", "a" * 43)
    r.salva_registro(reg)
    return reg


def registrazione(r, p):
    return json.load(open(r.P(f"{r.ACCESSO_DIR}/{p['impronta']}.json")))


def lavoro(valori, cosa="impostazioni"):
    return {"id": "0123456789abcdef", "azione": "azione-ponte", "nome": "casa", "da": "admin", "cosa": cosa,
            "valori": valori}


def test_due_porte_nello_stesso_tunnel(rete):
    r = rete
    una = r.riga_autorizzata(CHIAVE, 19443)
    assert una.count("permitlisten") == 1 and 'permitlisten="127.0.0.1:19443"' in una
    assert r.riga_autorizzata(CHIAVE, [19443]) == una          # come prima della 1.27.0: il tunnel aperto resta
    due = r.riga_autorizzata(CHIAVE, [19443, 19444])
    assert 'permitlisten="127.0.0.1:19443",permitlisten="127.0.0.1:19444",command=' in due
    assert due.startswith("restrict,port-forwarding,") and due.rstrip().endswith("mesh2tak-casa@raspberry")
    assert r.stessa_chiave_e_porta(una, una) and r.stessa_chiave_e_porta(due, due)
    assert not r.stessa_chiave_e_porta(una, due) and not r.stessa_chiave_e_porta(due, una)
    normale = {"porta": 19443}
    conv = {"porta": 19443, "conversione": True, "porta_pacchetti": 19450}
    ascolto = {"porta": 19444, "ascolto": True, "porta_inoltro": 19445, "conversione": True, "porta_pacchetti": 19451}
    assert r.porte_tunnel(normale) == [19443] and r.porte_tunnel(conv) == [19443, 19450]
    assert r.porte_tunnel(ascolto) == [19445] and not r.nel_server(ascolto)     # in ascolto: mai la pagina, mai due porte
    assert not r.nel_server({"porta": 1, "conversione": True})                   # senza porta non e' pronta
    reg = {"ponti": {"a": normale, "b": conv, "c": ascolto}}
    assert r.porte_usate(reg) == {19443, 19450, 19444, 19445, 19451}
    assert r.convertiti(reg) == ["b", "c"] and r.in_ascolto(reg) == ["c"]


def test_configurazione_del_convertitore(rete):
    r = rete
    tak = {"host": "tak.prova.lan", "porta": 8089}
    testo = r.testo_conf_convertitore("casa", {"porta": 19443, "conversione": True, "porta_pacchetti": 19450}, tak)
    assert "collegamento = inoltro:http://127.0.0.1:19450" in testo and "host = tak.prova.lan" in testo
    assert "[gestione]\nattiva = no" in testo and "porta_pagina" not in testo     # su "porta" c'e' la pagina del gateway
    assert "squadra" not in testo and "invio" not in testo                         # le impostazioni sono del gateway
    ascolto = r.testo_conf_convertitore("altro", {"porta": 19444, "ascolto": True, "porta_inoltro": 19445}, tak)
    assert "collegamento = inoltro:http://127.0.0.1:19445" in ascolto and "porta_pagina = 19444" in ascolto


def test_prepara_e_toglie_la_conversione(rete):
    r = rete
    reg = registro(r, casa={"porta": 19443}, sede={"porta": 19444})
    with pytest.raises(r.Errore, match="manca il certificato"):
        r.prepara_conversione(r.imp, reg, "casa")
    assert "conversione" not in reg["ponti"]["casa"] and r.chiamate == []          # niente a meta'
    certificato(r)
    assert r.prepara_conversione(r.imp, reg, "casa") is True
    p = reg["ponti"]["casa"]
    assert p["conversione"] is True and p["porta_pacchetti"] not in (19443, 19444)
    assert r.carica_registro()["ponti"]["casa"]["porta_pacchetti"] == p["porta_pacchetti"]
    riga = open(r.P(f"{r.CHIAVI_DIR}/ponte-casa")).read()
    assert f'permitlisten="127.0.0.1:19443",permitlisten="127.0.0.1:{p["porta_pacchetti"]}"' in riga
    assert "chiudi ponte-casa" in r.chiamate            # il tunnel si riapre con la porta in piu'
    assert "systemctl enable --now mesh2tak-rete-converte@casa.service" in r.chiamate
    conf = open(r.P(f"{r.CONV_CONF_DIR}/casa.conf")).read()
    assert f"inoltro:http://127.0.0.1:{p['porta_pacchetti']}" in conf
    assert oct(os.stat(r.P(f"{r.CONV_CONF_DIR}/casa.conf")).st_mode & 0o777) == "0o640"
    # rilanciata: non cambia niente, non richiude il tunnel
    r.chiamate.clear()
    porta = p["porta_pacchetti"]
    assert r.prepara_conversione(r.imp, reg, "casa") is False
    assert p["porta_pacchetti"] == porta and "chiudi ponte-casa" not in r.chiamate
    # un secondo gateway prende un'altra porta
    assert r.prepara_conversione(r.imp, reg, "sede") is True
    assert reg["ponti"]["sede"]["porta_pacchetti"] not in (porta, 19443, 19444)
    r.pubblica_registrazioni(r.imp, reg, ["casa"])
    d = registrazione(r, p)
    assert d["pacchetti"] == porta and d["porta"] == 19443 and "inoltro" not in d
    # e si toglie: convertitore spento, una porta sola, niente 'pacchetti' nella registrazione
    r.chiamate.clear()
    r.fine_conversione(r.imp, reg, "casa")
    assert "conversione" not in p and "porta_pacchetti" not in p
    assert "systemctl disable --now mesh2tak-rete-converte@casa.service" in r.chiamate
    assert not os.path.exists(r.P(f"{r.CONV_CONF_DIR}/casa.conf"))
    assert open(r.P(f"{r.CHIAVI_DIR}/ponte-casa")).read().count("permitlisten") == 1
    assert "pacchetti" not in registrazione(r, p)
    # un gateway in ascolto lavora per un altro server: qui la conversione non si sceglie
    reg["ponti"]["altro"] = {"porta": 19460, "ascolto": True, "porta_inoltro": 19461, "chiave": CHIAVE, "impronta": "b" * 43}
    with pytest.raises(r.Errore, match="in ascolto"):
        r.prepara_conversione(r.imp, reg, "altro")


def test_dalla_pagina_al_server(rete):
    """'Chi converte: il server': prima il server si prepara, poi lo si dice al Raspberry."""
    r = rete
    reg = registro(r, casa={"porta": 19443})
    with pytest.raises(r.Errore, match="manca il certificato"):
        r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "server"}))
    assert "azioni" not in reg["ponti"]["casa"] and r.svegli == []      # al Raspberry non si e' detto niente
    certificato(r)
    messaggio = r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "server", "squadra": "Red"}))
    p = reg["ponti"]["casa"]
    assert "lo fa subito" in messaggio and p["conversione"] is True and r.svegli == [19443]
    d = registrazione(r, p)
    assert d["pacchetti"] == p["porta_pacchetti"]
    assert d["azioni"] == [{"id": "0123456789abcdef", "azione": "impostazioni", "chiesto": d["azioni"][0]["chiesto"],
                            "valori": {"conversione": "server", "squadra": "Red"}}]
    assert "sito" in r.chiamate
    # le altre impostazioni non toccano la conversione
    r.chiamate.clear()
    r.chiedi_al_ponte(r.imp, reg, lavoro({"squadra": "Blue"}))
    assert p["conversione"] is True and "sito" not in r.chiamate and "chiudi ponte-casa" not in r.chiamate


def test_dalla_pagina_di_nuovo_al_gateway(rete):
    """'Chi converte: il Raspberry': il convertitore del server si spegne solo quando il Raspberry ha cambiato."""
    r = rete
    certificato(r)
    reg = registro(r, casa={"porta": 19443})
    r.prepara_conversione(r.imp, reg, "casa")
    p = reg["ponti"]["casa"]
    r.chiamate.clear()
    r.dice["dove"] = "server"                # il Raspberry non ha (ancora) cambiato: spento, o senza certificato
    messaggio = r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "gateway"}))
    assert "continua a convertire questo server" in messaggio
    assert p["conversione"] is True and p["conversione_via"] and "pacchetti" in registrazione(r, p)
    assert not any("disable" in c for c in r.chiamate)
    assert registrazione(r, p)["azioni"][-1]["valori"] == {"conversione": "gateway"}
    # nessuna notizia: resta tutto com'e'
    r.dice["dove"] = None
    r.sistema_conversioni(r.imp, reg)
    assert p["conversione"] is True
    # ha cambiato: al prossimo giro il server sistema da solo
    r.dice["dove"] = "gateway"
    r.sistema_conversioni(r.imp, reg)
    assert "conversione" not in p and "conversione_via" not in p and "porta_pacchetti" not in p
    assert "systemctl disable --now mesh2tak-rete-converte@casa.service" in r.chiamate
    assert "pacchetti" not in registrazione(r, p)
    # e se risponde subito, tutto in un colpo
    r.prepara_conversione(r.imp, reg, "casa")
    messaggio = r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "gateway"}))
    assert "converte di nuovo da solo" in messaggio and "conversione" not in p
    # ripensamento prima che il Raspberry cambi: si torna al server, e non resta il segno "sta lasciando"
    r.prepara_conversione(r.imp, reg, "casa")
    r.dice["dove"] = "server"
    r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "gateway"}))
    assert p.get("conversione_via")
    r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "server"}))
    assert p["conversione"] is True and "conversione_via" not in p
    # un gateway che converte gia' da solo: "gateway" e' un'impostazione come le altre
    reg2 = registro(r, sede={"porta": 19470})
    assert "lo fa subito" in r.chiedi_al_ponte(r.imp, reg2, dict(lavoro({"conversione": "gateway"}), nome="sede"))
    assert "conversione_via" not in reg2["ponti"]["sede"]


def test_in_ascolto_non_si_sceglie(rete):
    r = rete
    certificato(r)
    reg = registro(r, casa={"porta": 19443, "ascolto": True, "porta_inoltro": 19444})
    with pytest.raises(r.Errore, match="in ascolto"):
        r.chiedi_al_ponte(r.imp, reg, lavoro({"conversione": "server"}))


def test_i_valori_ammessi(rete):
    r = rete
    assert r.valida_impostazioni_ponte({"conversione": "server"}) == {"conversione": "server"}
    assert r.valida_impostazioni_ponte({"conversione": "gateway", "squadra": "Red"})
    for strano in ("altrove", "", True, 1, None, "SERVER"):
        with pytest.raises(r.Errore):
            r.valida_impostazioni_ponte({"conversione": strano})


def test_la_pagina_sa_chi_converte(rete, tmp_path):
    """ponti.json dice alla pagina quali gateway converte il server (e quali stanno tornando a fare da soli)."""
    r = rete
    spec = importlib.util.spec_from_file_location(f"rete_sito_{time.time_ns()}",
                                                  os.path.join(RADICE, "server", "rete_meshtastic.py"))
    vero = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = vero
    spec.loader.exec_module(vero)
    try:
        vero.risorsa = lambda nome, b64: b"x"
        vero.scrivi_icone_mappa = lambda imp: None
        reg = {"ponti": {"a": {"porta": 1}, "b": {"porta": 2, "conversione": True, "porta_pacchetti": 3},
                         "c": {"porta": 4, "conversione": True, "porta_pacchetti": 5, "conversione_via": 1},
                         "d": {"porta": 6, "ascolto": True, "porta_inoltro": 7}}}
        vero.scrivi_sito(r.imp, reg)
        ponti = {p["nome"]: p for p in json.load(open(vero.P(vero.SITO_DIR + "/ponti.json")))["ponti"]}
    finally:
        sys.modules.pop(spec.name, None)
    assert "conversione" not in ponti["a"] and ponti["b"]["conversione"] is True and "conversione_via" not in ponti["b"]
    assert ponti["c"]["conversione"] is True and ponti["c"]["conversione_via"] is True
    assert ponti["d"] == dict(ponti["d"], ascolto=True) and "conversione" not in ponti["d"]
    assert ponti["b"]["indirizzo"] == "https://meshtastic-b.prova.lan" and ponti["d"]["indirizzo"] == ""


def test_un_raspberry_nuovo_dalla_pagina_nasce_nel_server(rete):
    """Dalla 1.28.0 e' lo standard: un Raspberry che si installa dalla pagina (invito, Raspberry Pi Imager) manda i
    pacchetti al server. Senza il certificato del convertitore l'aggiunta si ferma prima di toccare qualcosa."""
    r = rete
    for nome in ("controlla_dns", "configura_caddy", "configura_authentik"):
        setattr(r, nome, lambda *a, **k: None)
    r.leggi_impostazioni_nuovi = lambda: {"pronto": True}
    r.prepara_configurazione = lambda imp, reg, nome, installa, da: r.chiamate.append(
        ("configurazione", nome, r.nel_server(reg["ponti"][nome])))
    reg = registro(r)
    scelte = {"scheda": "usb", "posizione": ""}
    with pytest.raises(r.Errore, match="manca il certificato"):
        r.aggiungi_ponte(r.imp, reg, "velate", CHIAVE, "c" * 43, installa=scelte, da="admin")
    assert reg["ponti"] == {} and r.chiamate == []
    certificato(r)
    r.aggiungi_ponte(r.imp, reg, "velate", CHIAVE, "c" * 43, installa=scelte, da="admin")
    p = reg["ponti"]["velate"]
    assert p["conversione"] is True and p["porta_pacchetti"] != p["porta"]
    assert ("configurazione", "velate", True) in r.chiamate          # al Raspberry si dice di installarsi cosi'
    assert "systemctl enable --now mesh2tak-rete-converte@velate.service" in r.chiamate
    assert registrazione(r, p)["pacchetti"] == p["porta_pacchetti"]
    # un gateway installato a mano che converte da solo (--conversione=gateway) e chiede di entrare: resta com'e'
    altra = CHIAVE.replace("bbbb", "cccc", 1)
    r.aggiungi_ponte(r.imp, reg, "sede", altra, "d" * 43)
    assert "conversione" not in reg["ponti"]["sede"] and "pacchetti" not in registrazione(r, reg["ponti"]["sede"])


def certificato_vero(r, giorni, nome="convertitori-prova"):
    """Un certificato vero (scade tra 'giorni') al posto di quello dei convertitori."""
    certificato(r)
    d = r.P(r.CONV_CONF_DIR)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                    "-days", str(giorni), "-subj", f"/CN={nome}", "-keyout", os.path.join(d, "client.key"),
                    "-out", os.path.join(d, "client.pem")], check=True, capture_output=True)


def test_il_certificato_dei_convertitori_si_legge(rete):
    """1.29.0: nome e scadenza del certificato dei convertitori, per gli avvisi (il servizio della pagina non puo'
    leggerlo: lo legge root e lo scrive per lui)."""
    r = rete
    assert r.certificato_del_convertitore() is None                     # non c'e'
    certificato(r)
    assert r.certificato_del_convertitore() is None                     # c'e' ma non si legge: niente, senza errori
    certificato_vero(r, 10)
    c = r.certificato_del_convertitore()
    assert c["nome"] == "convertitori-prova" and abs(c["scade"] - (time.time() + 10 * 86400)) < 2 * 86400
    os.unlink(r.P(r.CONV_TAK))                                         # senza il TAK Server scritto non vale
    assert r.certificato_del_convertitore() is None


def test_dopo_un_ripristino_i_file_tornano_del_gruppo_dei_convertitori(rete, monkeypatch):
    """1.29.0: dopo un ripristino su un server nuovo i file tornano con i numeri del server di prima; alla prima
    preparazione si rimettono a root e al gruppo del convertitore di qui. Le cartelle e i collegamenti no."""
    r = rete
    certificato(r)
    d = r.P(r.CONV_CONF_DIR)
    os.makedirs(os.path.join(d, "nuovo"))
    os.symlink("/etc/passwd", os.path.join(d, "collegamento"))
    fatti = []
    monkeypatch.setattr(r.os, "chown", lambda percorso, u, g: fatti.append((os.path.basename(percorso), u, g)))
    r.rimetti_i_proprietari(os.getegid())                              # gia' giusti: niente da fare
    assert fatti == []
    altro = os.getegid() + 1
    r.rimetti_i_proprietari(altro)
    assert sorted(fatti) == [("client.key", os.geteuid(), altro), ("client.pem", os.geteuid(), altro),
                             ("tak.json", os.geteuid(), altro)]


def test_gli_avvisi_sanno_del_certificato_dei_convertitori(rete):
    """sorveglianza.json (per gli avvisi) porta nome e scadenza del certificato dei convertitori, solo se qui se ne
    converte qualcuno."""
    r = rete
    certificato_vero(r, 20)
    spec = importlib.util.spec_from_file_location(f"rete_sorv_{time.time_ns()}",
                                                  os.path.join(RADICE, "server", "rete_meshtastic.py"))
    vero = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = vero
    spec.loader.exec_module(vero)
    try:
        vero.risorsa = lambda nome, b64: b"x"
        vero.scrivi_icone_mappa = lambda imp: None
        vero.scrivi_sito(r.imp, {"ponti": {"a": {"porta": 1}}})
        senza = json.load(open(vero.P(vero.SORVEGLIANZA)))
        vero.scrivi_sito(r.imp, {"ponti": {"a": {"porta": 1}, "b": {"porta": 2, "conversione": True,
                                                                    "porta_pacchetti": 3}}})
        con = json.load(open(vero.P(vero.SORVEGLIANZA)))
    finally:
        sys.modules.pop(spec.name, None)
    assert "convertitore" not in senza and [p["nome"] for p in senza["ponti"]] == ["a"]   # com'era prima
    assert con["convertitore"]["nome"] == "convertitori-prova" and con["convertitore"]["scade"] > time.time()


# ---- 1.30.2: le librerie del convertitore le legge il suo servizio, chiunque lanci lo script ----

def _modo(percorso):
    return stat.S_IMODE(os.lstat(percorso).st_mode)


def test_le_librerie_installate_con_la_maschera_stretta_tornano_leggibili(rete, tmp_path):
    """Nello stack il pulsante del certificato lancia lo script con umask 077: l'ambiente delle librerie nasceva
    leggibile solo da root e il convertitore (senza privilegi) non partiva: 'Permission denied', 203/EXEC."""
    venv = tmp_path / "venv"
    vecchia = os.umask(0o077)
    try:
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, timeout=120)
        (venv / "lib" / "libreria.py").write_text("x = 1\n")
        (venv / "bin" / "strumento").write_text("#!/bin/sh\n")
        os.chmod(venv / "bin" / "strumento", 0o700)
    finally:
        os.umask(vecchia)
    assert _modo(venv) == 0o700 and _modo(venv / "pyvenv.cfg") == 0o600         # il difetto, com'era sul server
    assert os.path.islink(venv / "bin" / "python")
    assert rete.apri_in_lettura(str(venv)) > 3
    for base, cartelle, nomi in os.walk(venv):
        assert _modo(base) & 0o055 == 0o055, base
        for n in nomi:
            f = os.path.join(base, n)
            assert os.path.islink(f) or _modo(f) & 0o044 == 0o044, f
    assert _modo(venv / "lib" / "libreria.py") == 0o644                         # non diventa eseguibile
    assert _modo(venv / "bin" / "strumento") == 0o755
    assert os.path.islink(venv / "bin" / "python")                              # il collegamento resta com'e'
    assert rete.apri_in_lettura(str(venv)) == 0                                 # gia' a posto: non tocca niente
    assert rete.apri_in_lettura(str(tmp_path / "non-c-e")) == 0


def test_il_convertitore_si_prepara_uguale_con_la_maschera_stretta(rete, monkeypatch):
    def finto(comando, **k):
        if comando[0] == "openssl":
            for opzione in ("-keyout", "-out"):
                open(comando[comando.index(opzione) + 1], "w").write("x")
        return subprocess.CompletedProcess(comando, 0, "", "")
    rete.esegui = finto
    monkeypatch.setenv("RETE_PROVA_PYTHON", sys.executable)
    venv = rete.P(rete.CONV_VENV)
    vecchia = os.umask(0o077)
    try:
        rete.prepara_convertitore_vero()
        assert (_modo(venv), _modo(venv + "/bin")) == (0o755, 0o755)
        # gia' installato male da una versione di prima: lo rimette a posto la preparazione successiva
        os.chmod(venv + "/bin", 0o700)
        os.chmod(venv, 0o700)
        rete.prepara_convertitore_vero()
        assert (_modo(venv), _modo(venv + "/bin")) == (0o755, 0o755)
    finally:
        os.umask(vecchia)
    # quello che e' riservato resta riservato
    conf = rete.P(rete.CONV_CONF_DIR)
    assert _modo(conf) == 0o750 and _modo(conf + "/pagina.key") == 0o640
    assert _modo(rete.P(rete.CONV_STATO_DIR)) == 0o750


def test_i_permessi_non_dipendono_dalla_maschera_di_chi_lancia_lo_script(rete):
    vecchia = os.umask(0o077)
    try:
        rete.main(["elenco"])
        adesso = os.umask(0o077)
    finally:
        os.umask(vecchia)
    assert adesso == 0o022
