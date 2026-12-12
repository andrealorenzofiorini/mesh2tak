"""1.34.0, il firmware della radio del gateway (meshtasticd sul Raspberry) aggiornato dalla pagina della rete:
mesh2tak-aggiorna scrive per la pagina la versione che c'e' e quella che si puo' avere, e fa il comando
"aggiorna-radio". Una serie nuova (da 2.7 a 2.8) si installa solo chiedendola apposta; se con la versione nuova la
radio non riparte, torna quella di prima. Con il Raspberry finto di test_comandi_ponte e il sistema dei pacchetti
finto di radio_finta."""
import json
import os
import shutil
import socket
import subprocess
import sys

import pytest

import mesh2tak as m
import radio_finta
from conftest import RADICE
from test_aggiorna_ponte import certificati  # noqa: F401 (fixture)
from test_comandi_altri_server import PiConDueServer
from test_comandi_ponte import Pi
from test_gestione import aspetta_porta, chiedi, ponte_con_gestione  # noqa: F401 (fixture)

sys.path.insert(0, os.path.join(RADICE, "server"))
import rete_meshtastic as rete  # noqa: E402

ORA = "2.7.26.54e0d8d"
NUOVA = "2.7.27.0a1b2c3"
SERIE_NUOVA = "2.8.3.9f8e7d6"


class PiConLaRadio:
    """Aggiunge al Raspberry finto meshtasticd installato e in ascolto (una porta vera, a cui il gateway si collega)."""

    def prepara_radio(self, installata=ORA, candidata=None, archivio=(ORA,)):
        self.amb.update(radio_finta.prepara(str(self.t / "stub"), str(self.radio), installata, candidata, archivio))
        self.ascolto = socket.socket()
        self.ascolto.bind(("127.0.0.1", 0))
        self.ascolto.listen(8)
        (self.t / "mesh2tak.conf").write_text(self.conf().replace("tcp:127.0.0.1:4404",
                                                                  f"tcp:127.0.0.1:{self.ascolto.getsockname()[1]}"))

    def installata(self):
        return (self.radio / "installata").read_text()

    def per_la_pagina(self):
        return json.loads((self.stato / "radio.json").read_text())

    def pacchetti(self):
        """Le chiamate che toccano i pacchetti, nell'ordine; di apt-get solo che cosa ha fatto."""
        fatte = []
        for c in self.fatte():
            if c.startswith("apt-get "):
                fatte.append("apt-get " + next(x for x in ("update", "install", "download") if f" {x} " in c + " "))
            elif c.startswith(("apt-mark ", "dpkg ")) or c == "systemctl restart meshtasticd":
                fatte.append(c)
        return fatte


class PiRadio(PiConLaRadio, Pi):
    pass


class PiRadioDueServer(PiConLaRadio, PiConDueServer):
    pass


@pytest.fixture
def pi(tmp_path, certificati):  # noqa: F811
    r = PiRadio(tmp_path, certificati)
    r.prepara_radio()
    yield r
    r.ascolto.close()
    r.ferma()


def test_la_pagina_sa_che_firmware_c_e_e_quale_si_puo_avere(pi):
    assert pi.lancia().returncode == 0
    d = pi.per_la_pagina()
    assert (d["installata"], d["disponibile"], d["serie_nuova"], d["ritorno"]) == (ORA, None, False, True)
    assert oct((pi.stato / "radio.json").stat().st_mode)[-3:] == "644", "lo legge il gateway, per la pagina"
    assert pi.pacchetti() == [], "guardare non tocca niente e non scarica niente"
    # esce una versione nuova: finche' non passa un'ora (o non cambia quella installata) non si riguarda
    (pi.radio / "candidata").write_text(NUOVA)
    pi.lancia()
    assert pi.per_la_pagina()["disponibile"] is None
    d["controllato"] -= 3601
    (pi.stato / "radio.json").write_text(json.dumps(d))
    pi.lancia()
    d = pi.per_la_pagina()
    assert (d["disponibile"], d["serie_nuova"]) == (NUOVA, False)
    # una serie nuova si riconosce
    (pi.radio / "candidata").write_text(SERIE_NUOVA)
    d["controllato"] -= 3601
    (pi.stato / "radio.json").write_text(json.dumps(d))
    pi.lancia()
    d = pi.per_la_pagina()
    assert (d["disponibile"], d["serie_nuova"]) == (SERIE_NUOVA, True)


def test_il_pacchetto_di_adesso_si_tiene_da_parte(pi):
    """L'archivio da cui si scarica ha solo l'ultima versione, e apt i suoi scaricati prima o poi li cancella: il
    pacchetto della versione installata si copia, per poter tornare indietro."""
    pi.lancia()
    scorta = pi.stato / "meshtasticd-di-prima.deb"
    assert scorta.read_text() == ORA and pi.per_la_pagina()["ritorno"] is True
    os.unlink(pi.radio / "archivio" / f"meshtasticd_{ORA}_arm64.deb")
    d = pi.per_la_pagina()
    d["controllato"] -= 3601
    (pi.stato / "radio.json").write_text(json.dumps(d))
    pi.lancia()
    assert pi.per_la_pagina()["ritorno"] is True, "apt l'ha cancellato, la copia c'e'"


def test_il_pacchetto_di_adesso_si_scarica_se_manca(tmp_path, certificati):  # noqa: F811
    """Se apt non l'ha piu', si scarica finche' l'archivio lo offre: dopo, l'archivio avra' solo la versione nuova."""
    pi = PiRadio(tmp_path, certificati)
    pi.prepara_radio(archivio=())
    (pi.stato / ".scarico-vecchio").mkdir(parents=True)          # uno scaricamento interrotto
    try:
        pi.comanda("riavvia-programma")
        pi.lancia()
        assert (pi.stato / "meshtasticd-di-prima.deb").read_text() == ORA
        assert pi.per_la_pagina()["ritorno"] is True
        assert pi.pacchetti() == ["apt-get download"]
        fatte = pi.fatte()
        assert fatte.index("systemctl restart mesh2tak") < next(i for i, c in enumerate(fatte) if "download" in c), \
            "un comando della pagina non aspetta lo scaricamento"
        assert next(c for c in pi.fatte() if c.startswith("apt-get ")).endswith(f"download meshtasticd={ORA}")
        assert [n for n in os.listdir(pi.stato) if n.startswith(".scarico")] == [], "la cartella di lavoro sparisce"
        d = pi.per_la_pagina()
        d["controllato"] -= 3601
        (pi.stato / "radio.json").write_text(json.dumps(d))
        pi.lancia()
        assert pi.pacchetti() == ["apt-get download"], "una volta messo da parte non si riscarica"
    finally:
        pi.ascolto.close()
        pi.ferma()


def test_gateway_con_la_radio_usb(tmp_path, certificati):  # noqa: F811
    pi = Pi(tmp_path, certificati)                        # meshtasticd non c'e'
    try:
        pi.comanda("aggiorna-radio")
        pi.lancia()
        e = pi.esiti()["0000000000000001"]
        assert e["stato"] == "errore" and "radio USB" in e["messaggio"]
        assert json.loads((pi.stato / "radio.json").read_text())["installata"] is None
        assert pi.fatte() == []
    finally:
        pi.ferma()


def test_gia_all_ultima_versione(pi):
    pi.comanda("aggiorna-radio")
    assert pi.lancia().returncode == 0
    e = pi.esiti()["0000000000000001"]
    assert (e["stato"], e["azione"]) == ("fatto", "aggiorna-radio")
    assert e["messaggio"] == "il firmware della radio e' gia' all'ultima versione stabile (2.7.26): niente da fare"
    assert pi.pacchetti() == ["apt-mark unhold meshtasticd", "apt-get update", "apt-mark hold meshtasticd"]
    assert pi.installata() == ORA


def test_aggiornato_dentro_la_stessa_serie(pi):
    (pi.radio / "uscita").write_text(NUOVA)               # uscita dopo l'ultimo elenco: la trova perche' lo riscarica
    pi.comanda("aggiorna-radio")
    assert pi.lancia().returncode == 0
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "fatto", e
    assert e["messaggio"] == ("firmware della radio aggiornato dalla 2.7.26 alla 2.7.27: il gateway si ricollega da "
                              "solo entro un minuto")
    assert pi.pacchetti() == ["apt-mark unhold meshtasticd", "apt-get update", "apt-get install",
                              "systemctl restart meshtasticd", "apt-mark hold meshtasticd"]
    assert pi.installata() == NUOVA
    aggiorna = next(c for c in pi.fatte() if c.startswith("apt-get ") and " update" in c)
    # tutti gli elenchi, come --aggiorna-meshtasticd: una versione nuova puo' chiedere librerie nuove
    assert aggiorna.endswith(" update -q") and "DPkg::Lock::Timeout=600" in aggiorna and "Dir::Etc" not in aggiorna
    installa = next(c for c in pi.fatte() if c.startswith("apt-get ") and " install " in c)
    assert installa.endswith("--only-upgrade -o Dpkg::Options::=--force-confold meshtasticd")
    assert "mesh2tak" not in " ".join(c for c in pi.fatte() if c.startswith("systemctl")), "il programma non si tocca"
    d = pi.per_la_pagina()
    assert (d["installata"], d["disponibile"], d["serie_nuova"]) == (NUOVA, None, False)
    assert (pi.stato / "meshtasticd-di-prima.deb").read_text() == NUOVA, "da parte c'e' ora il pacchetto nuovo"
    registro = (pi.t / "aggiornamento.log").read_text()
    assert f"meshtasticd installato: {ORA}" in registro and "comando dalla pagina: aggiorna-radio" in registro
    pi.lancia()
    assert pi.pacchetti().count("apt-get install") == 1, "un comando si fa una volta sola"


def test_stesso_firmware_con_il_pacchetto_rifatto(pi):
    """Chi pubblica il pacchetto a volte lo rifa' senza cambiare il firmware: si installa, e il messaggio dice le
    versioni per intero (altrimenti sarebbe 'dalla 2.7.26 alla 2.7.26')."""
    (pi.radio / "candidata").write_text(ORA + "-2")
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "fatto" and f"dalla {ORA} alla {ORA}-2" in e["messaggio"], e
    assert pi.per_la_pagina()["serie_nuova"] is False


def test_una_serie_nuova_non_si_installa_senza_chiederla(pi):
    (pi.radio / "candidata").write_text(SERIE_NUOVA)
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "errore"
    assert "la 2.8.3, di una serie nuova (ora c'e' la 2.7.26)" in e["messaggio"]
    assert "va chiesta apposta dalla pagina" in e["messaggio"]
    assert pi.pacchetti() == ["apt-mark unhold meshtasticd", "apt-get update", "apt-mark hold meshtasticd"]
    assert pi.installata() == ORA
    d = pi.per_la_pagina()
    assert (d["disponibile"], d["serie_nuova"]) == (SERIE_NUOVA, True), "la pagina lo sa subito, senza aspettare un'ora"
    # valori strani non sono un permesso
    for n, valori in enumerate(({"serie_nuova": "si"}, {"serie_nuova": 1}, {"altro": True}), 2):
        pi.comanda("aggiorna-radio", ident=f"000000000000000{n}", valori=valori)
        pi.lancia()
        assert pi.esiti()[f"000000000000000{n}"]["stato"] == "errore" and pi.installata() == ORA, valori


def test_una_serie_nuova_chiesta_apposta(pi):
    (pi.radio / "candidata").write_text(SERIE_NUOVA)
    pi.comanda("aggiorna-radio", valori={"serie_nuova": True})
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "fatto" and "dalla 2.7.26 alla 2.8.3" in e["messaggio"], e
    assert pi.installata() == SERIE_NUOVA and pi.pacchetti()[-1] == "apt-mark hold meshtasticd"


def test_se_la_radio_non_riparte_torna_la_versione_di_prima(pi):
    (pi.radio / "candidata").write_text(NUOVA)
    pi.amb["PROVA_FIRMWARE_ROTTO"] = NUOVA
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "errore"
    assert e["messaggio"] == ("con la 2.7.27 la radio non ripartiva: ho rimesso la 2.7.26, e il gateway funziona come "
                              "prima")
    assert pi.installata() == ORA
    fatte = pi.pacchetti()
    assert fatte[:4] == ["apt-mark unhold meshtasticd", "apt-get update", "apt-get install",
                         "systemctl restart meshtasticd"]
    assert fatte[4] == f"dpkg -i --force-confold --force-downgrade {pi.stato / 'meshtasticd-di-prima.deb'}"
    assert fatte[5:] == ["systemctl restart meshtasticd", "apt-mark hold meshtasticd"]
    d = pi.per_la_pagina()
    assert (d["installata"], d["disponibile"]) == (ORA, NUOVA)
    assert (pi.stato / "meshtasticd-di-prima.deb").read_text() == ORA, "la scorta resta quella buona"


def test_la_radio_non_rispondeva_gia_prima(pi):
    """Se non funzionava gia' prima, tornare indietro non serve: magari si aggiornava proprio per questo."""
    (pi.radio / "candidata").write_text(NUOVA)
    pi.amb["PROVA_FIRMWARE_ROTTO"] = f"{ORA} {NUOVA}"
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "errore"
    assert e["messaggio"] == ("firmware aggiornato dalla 2.7.26 alla 2.7.27, ma la radio non risponde, come gia' prima "
                              "dell'aggiornamento: leggi il registro")
    assert pi.installata() == NUOVA and not any(c.startswith("dpkg -i") for c in pi.fatte())
    assert "(la radio adesso non risponde)" in (pi.t / "aggiornamento.log").read_text()


def test_aggiornamento_rimasto_a_meta(pi):
    """Il pacchetto resta installato a meta' (meshtasticd non c'e' piu' davvero): si rimette quello di prima."""
    (pi.radio / "candidata").write_text(NUOVA)
    pi.amb["PROVA_APT_A_META"] = "1"
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "errore"
    assert e["messaggio"].startswith("l'aggiornamento alla 2.7.27 si e' fermato a meta' (E: Sub-process")
    assert e["messaggio"].endswith(": ho rimesso la 2.7.26, e il gateway funziona come prima")
    assert pi.installata() == ORA and not (pi.radio / "stato").exists()
    assert any(c.startswith("dpkg -i") for c in pi.fatte()) and pi.pacchetti()[-1] == "apt-mark hold meshtasticd"


def test_la_radio_non_riparte_e_il_pacchetto_di_prima_non_c_e(tmp_path, certificati):  # noqa: F811
    pi = PiRadio(tmp_path, certificati)
    pi.prepara_radio(candidata=NUOVA, archivio=())
    pi.amb["PROVA_FIRMWARE_ROTTO"] = NUOVA
    try:
        pi.lancia()
        assert pi.per_la_pagina()["ritorno"] is False, "la pagina non promette un ritorno che non c'e'"
        pi.comanda("aggiorna-radio")
        pi.lancia()
        e = pi.esiti()["0000000000000001"]
        assert e["stato"] == "errore"
        assert e["messaggio"] == ("con la 2.7.27 la radio non ripartiva, e il pacchetto della 2.7.26 sul Raspberry "
                                  "non c'e' piu': leggi il registro")
        assert pi.installata() == NUOVA and pi.pacchetti()[-1] == "apt-mark hold meshtasticd"
        assert not any(c.startswith("dpkg -i") for c in pi.fatte())
    finally:
        pi.ascolto.close()
        pi.ferma()


def test_non_si_riesce_a_rimettere_quella_di_prima(pi):
    (pi.radio / "candidata").write_text(NUOVA)
    pi.amb.update(PROVA_FIRMWARE_ROTTO=NUOVA, PROVA_DPKG_ROTTO="1")
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "errore" and "non sono riuscito a rimettere la 2.7.26" in e["messaggio"]
    assert pi.pacchetti()[-1] == "apt-mark hold meshtasticd"


@pytest.mark.parametrize("guasto, messaggio", [
    ("PROVA_SENZA_INTERNET", "non riesco a leggere l'elenco delle versioni"),
    ("PROVA_APT_ROTTO", "l'aggiornamento alla 2.7.27 non e' riuscito"),
])
def test_guasti_che_lasciano_tutto_com_era(pi, guasto, messaggio):
    (pi.radio / "candidata").write_text(NUOVA)
    pi.amb[guasto] = "1"
    pi.comanda("aggiorna-radio")
    pi.lancia()
    e = pi.esiti()["0000000000000001"]
    assert e["stato"] == "errore" and messaggio in e["messaggio"] and "resta la 2.7.26" in e["messaggio"], e
    assert pi.installata() == ORA
    assert pi.pacchetti()[-1] == "apt-mark hold meshtasticd", "meshtasticd torna fermo anche quando va male"
    assert "systemctl restart meshtasticd" not in pi.fatte(), "la radio non si e' mai fermata"


def test_anche_da_un_altro_server_con_tutte_le_funzioni(tmp_path, certificati):  # noqa: F811
    """1.31.0: il firmware e' del gateway, non del legame con un server: lo aggiorna anche un altro server."""
    pi = PiRadioDueServer(tmp_path, certificati)
    pi.prepara_radio(candidata=NUOVA)
    try:
        pi.comanda_altro("aggiorna-radio")
        pi.lancia()
        e = pi.esiti()["00000000000000a1"]
        assert e["stato"] == "fatto" and "alla 2.7.27" in e["messaggio"], e
        assert pi.installata() == NUOVA
        assert f"comando dalla pagina di {pi.rete_altro}: aggiorna-radio" in (pi.t / "aggiornamento.log").read_text()
    finally:
        pi.ascolto.close()
        pi.ferma()


# ---------------------------------------------------------------- il programma del gateway lo dice alla pagina

def sistema(tmp_path, radio):
    r = tmp_path / "pi"
    f = r / m.Sistema.RADIO.lstrip("/")
    f.parent.mkdir(parents=True)
    f.write_text(radio if isinstance(radio, str) else json.dumps(radio))
    return m.Sistema(str(r)).stato()


def test_lo_stato_del_gateway_dice_il_firmware(tmp_path):
    s = sistema(tmp_path, {"formato": 1, "installata": ORA, "disponibile": NUOVA, "serie_nuova": False,
                           "ritorno": True, "controllato": 1765500000})
    assert s["radio"] == {"installata": ORA, "disponibile": NUOVA, "serie_nuova": False, "ritorno": True,
                          "controllato": 1765500000}
    assert "aggiorna-radio" in m.Sistema.NOMI_AZIONI


def test_radio_usb_lo_stato_lo_dice(tmp_path):
    s = sistema(tmp_path, {"formato": 1, "installata": None, "disponibile": NUOVA, "serie_nuova": True,
                           "ritorno": True, "controllato": 1765500000})
    assert s["radio"] == {"installata": None, "disponibile": None, "serie_nuova": False, "ritorno": False,
                          "controllato": 1765500000}


@pytest.mark.parametrize("radio", ["", "non json", "[]", {}, {"installata": ""}, {"installata": 7}])
def test_file_mancante_o_rovinato_non_si_sa(tmp_path, radio):
    assert sistema(tmp_path, radio)["radio"] is None


def test_senza_il_file_non_si_sa(tmp_path):
    (tmp_path / "pi").mkdir()
    assert m.Sistema(str(tmp_path / "pi")).stato()["radio"] is None


def test_un_file_strano_non_arriva_alla_pagina_com_e(tmp_path):
    for n, strana in enumerate(("2.7.26\n<script>", "2.7.26 <b>", "2." + "7" * 80, "v2.7.26", "2.7.26\n")):
        assert sistema(tmp_path / f"strana{n}", {"installata": strana})["radio"] is None, strana
    r = sistema(tmp_path, {"installata": ORA, "disponibile": "2.8.3\"><script>", "serie_nuova": "si", "ritorno": 1,
                           "controllato": True})["radio"]
    assert r == {"installata": ORA, "disponibile": None, "serie_nuova": False, "ritorno": False, "controllato": None}


# ---------------------------------------------------------------- la pagina della rete, nel browser

@pytest.mark.skipif(not shutil.which("node"), reason="serve node con playwright")
def test_nel_browser_la_sezione_del_firmware(ponte_con_gestione, tmp_path, monkeypatch):
    """La pagina costruita, lo stato vero di un gateway e quello che il servizio della pagina da' a un amministratore:
    che cosa dice del firmware, che cosa chiede prima di aggiornare e che cosa manda al server."""
    porte, _, aspetta, _ = ponte_con_gestione
    aspetta_porta(porte["pagina"])
    codice, corpo = chiedi(porte["pagina"], "/mesh2tak/stato.json")
    assert codice == 200
    stato = json.loads(corpo)
    assert stato["nodo"] and "radio" in stato["sistema"], "lo stato vero ha il posto per il firmware"
    (tmp_path / "stato.json").write_text(json.dumps(stato))
    monkeypatch.setattr(rete, "RADICE", str(tmp_path / "r"))
    for d in (rete.SITO_DIR, rete.ACCESSO_DIR, rete.RICHIESTE_DIR, rete.LAVORI_DIR, rete.TMP_DIR, rete.ESITI_DIR):
        os.makedirs(rete.P(d))
    with open(rete.P(rete.SITO_DIR + "/ponti.json"), "w") as f:
        json.dump({"formato": 1, "ponti": [{"nome": "casa", "indirizzo": ""}]}, f)
    (tmp_path / "gestione.json").write_text(json.dumps(rete.Servizio().stato("amministratore")))
    pagina = tmp_path / "index.html"
    pagina.write_text(open(os.path.join(RADICE, "server/pagina/index.html")).read()
                      .replace("<!--i colori di chi ospita la pagina-->", ""))
    foto = os.environ.get("RETE_FOTO", "")
    p = subprocess.run(["node", os.path.join(os.path.dirname(__file__), "pagina_rete_firmware.js"), str(pagina),
                        str(tmp_path / "stato.json"), str(tmp_path / "gestione.json"),
                        foto.replace(".png", "-firmware.png") if foto else ""],
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "FIRMWARE OK" in p.stdout
