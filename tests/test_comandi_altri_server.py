"""1.31.0, altri server con tutte le funzioni: mesh2tak-aggiorna prende i comandi e le richieste di aggiornamento
anche dalla registrazione del gateway sugli altri server, ma solo se sul Raspberry c'e' '[inoltro] completo = si'.
Restano del server principale il certificato del TAK Server del gateway, chi converte e l'elenco degli altri server.
Con il Raspberry finto di test_comandi_ponte e una seconda pagina della rete finta (l'altro server)."""
import time

import pytest

from http_finto import ServerFinto as Server
from test_aggiorna_ponte import CHIAVE_PUB, certificati, impronta, installatore  # noqa: F401 (fixture)
from test_comandi_ponte import Pi


class PiConDueServer(Pi):
    def __init__(self, tmp_path, certificati, completo="si"):  # noqa: F811
        super().__init__(tmp_path, certificati)
        self.azioni_altro, self.richiesta_altro, self.in_ascolto = [], None, False
        self.altro = Server({f"/accesso/{impronta()}.json": self.registrazione_altro}, tls=certificati)
        self.rete_altro = f"https://127.0.0.1:{self.altro.porta}"
        with open(tmp_path / "mesh2tak.conf", "a") as f:
            f.write(f"\n[inoltro]\nreti = {self.rete_altro}\ntrasmette = no\n"
                    + (f"completo = {completo}\n" if completo else ""))

    def registrazione_altro(self):
        d = {"formato": 1, "nome": "casa", "utente": "ponte-casa", "porta": 20443, "pacchetti": 20444,
             "ssh_host": "meshtastic.altro.it", "ssh_porta": 22, "chiavi_host": ["ssh-ed25519 BBBB"], "chiave": CHIAVE_PUB}
        if self.in_ascolto:
            d["inoltro"] = True
            del d["pacchetti"]
        if self.azioni_altro:
            d["azioni"] = self.azioni_altro
        if self.richiesta_altro:
            d["aggiorna"] = self.richiesta_altro
        return d

    def comanda_altro(self, azione, ident="00000000000000a1", **altro):
        self.azioni_altro.append(dict({"id": ident, "azione": azione, "chiesto": int(time.time())}, **altro))

    def ferma(self):
        self.altro.ferma()
        super().ferma()


@pytest.fixture
def pi(tmp_path, certificati):  # noqa: F811
    r = PiConDueServer(tmp_path, certificati)
    yield r
    r.ferma()


def test_un_comando_dell_altro_server_si_fa_come_quelli_del_principale(pi):
    pi.comanda("riavvia-radio")
    pi.comanda_altro("riavvia-programma")
    r = pi.lancia()
    assert r.returncode == 0, r.stdout + r.stderr
    e = pi.esiti()
    assert e["0000000000000001"]["stato"] == "fatto" and e["00000000000000a1"]["stato"] == "fatto"
    assert "systemctl restart meshtasticd" in pi.fatte() and "systemctl restart mesh2tak" in pi.fatte()
    # il registro dice da quale server arriva
    assert f"comando dalla pagina di {pi.rete_altro}: riavvia-programma" in (pi.t / "aggiornamento.log").read_text()
    pi.lancia()
    assert pi.fatte().count("systemctl restart mesh2tak") == 1, "una volta sola anche da li'"


def test_senza_il_permesso_sul_raspberry_l_altro_server_non_comanda(tmp_path, certificati):  # noqa: F811
    for completo in ("", "no"):
        cartella = tmp_path / (completo or "niente")
        cartella.mkdir()
        pi = PiConDueServer(cartella, certificati, completo=completo)
        try:
            pi.comanda_altro("riavvia-programma")
            pi.richiesta_altro = {"versione": "1.9.0", "chiesto": 1000}
            pi.pubblica("1.9.0", installatore("1.9.0"))
            assert pi.lancia().returncode == 0
            assert pi.esiti() == {} and pi.fatte() == [] and pi.installata() == "1.8.0"
        finally:
            pi.ferma()


def test_un_server_che_ha_il_gateway_solo_in_ascolto_non_comanda(pi):
    pi.in_ascolto = True
    pi.comanda_altro("riavvia-programma")
    assert pi.lancia().returncode == 0
    assert pi.esiti() == {} and pi.fatte() == []


def test_le_impostazioni_si_cambiano_anche_dall_altro_server(pi):
    # la pagina dell'altro server vede "conversione = server" e nessun altro server: se le rimanda uguali, passano
    pi.comanda_altro("impostazioni", valori={"squadra": "Red", "conversione": "server", "inoltro_reti": ""})
    pi.lancia()
    e = pi.esiti()["00000000000000a1"]
    assert e["stato"] == "fatto" and e["messaggio"] == "impostazioni salvate: squadra = Red", e
    conf = pi.conf()
    assert "squadra = Red\n" in conf and f"reti = {pi.rete_altro}\n" in conf and "completo = si\n" in conf
    assert "conversione" not in conf, "chi converte per il server principale non cambia"


def test_le_cose_del_server_principale_dall_altro_non_si_cambiano(pi):
    prima = pi.conf()
    pi.comanda_altro("impostazioni", valori={"conversione": "gateway"})
    pi.comanda_altro("impostazioni", ident="00000000000000a2", valori={"squadra": "Red", "inoltro_reti": "https://x.it"})
    pi.comanda_altro("certificato", ident="00000000000000a3")
    pi.comanda_altro("impostazioni", ident="00000000000000a4", valori={"conversione": "server", "inoltro_reti": ""})
    pi.lancia()
    e = pi.esiti()
    assert e["00000000000000a1"]["stato"] == "errore"
    assert e["00000000000000a1"]["messaggio"] == ("chi converte i pacchetti si cambia solo dalla pagina del server "
                                                  "principale di questo gateway")
    assert e["00000000000000a2"]["stato"] == "errore" and "l'elenco degli altri server" in e["00000000000000a2"]["messaggio"]
    assert e["00000000000000a3"]["stato"] == "errore" and "certificato del TAK Server" in e["00000000000000a3"]["messaggio"]
    assert e["00000000000000a4"]["stato"] == "fatto" and "niente da cambiare" in e["00000000000000a4"]["messaggio"]
    assert pi.conf() == prima, "niente a meta': con una voce rifiutata non cambia nemmeno il resto"
    assert not any(x.startswith(("ssh ", "systemctl ")) for x in pi.fatte()), pi.fatte()
    # dal server principale le stesse cose si cambiano come sempre
    pi.comanda("impostazioni", valori={"inoltro_reti": ""})
    pi.lancia()
    assert pi.esiti()["0000000000000001"]["stato"] == "fatto" and f"reti = {pi.rete_altro}" not in pi.conf()


def test_l_aggiornamento_lo_puo_chiedere_anche_l_altro_server(pi):
    pi.pubblica("1.9.0", installatore("1.9.0"))
    pi.pubblica("1.10.0", installatore("1.10.0"))
    pi.richiesta_altro = {"versione": "1.9.0", "chiesto": 1000}
    assert pi.lancia().returncode == 0
    assert pi.installata() == "1.9.0"
    # i due server chiedono versioni diverse: vale la piu' nuova, mai indietro
    pi.chiedi("1.9.0")
    pi.richiesta_altro = {"versione": "1.10.0", "chiesto": 2000}
    assert pi.lancia().returncode == 0
    assert pi.installata() == "1.10.0"
    pi.richiesta_altro = {"versione": "1.9.0", "chiesto": 3000}
    assert pi.lancia().returncode == 0
    assert pi.installata() == "1.10.0"


def test_se_l_altro_server_non_risponde_il_principale_comanda_lo_stesso(pi):
    pi.altro.ferma()
    pi.comanda("riavvia-programma")
    r = pi.lancia()
    assert r.returncode == 0, r.stdout + r.stderr
    assert pi.esiti()["0000000000000001"]["stato"] == "fatto"
    pi.altro = Server({}, tls=None)      # (per la chiusura della prova)
