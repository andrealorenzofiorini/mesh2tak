"""Il sistema dei pacchetti del Raspberry, finto, per le prove del firmware della radio (1.34.0): dpkg-query,
apt-cache, apt-get, apt-mark, dpkg e dpkg-deb leggono e scrivono una cartella (PROVA_RADIO); quelli che cambiano
qualcosa si segnano in PROVA_CHIAMATE (o PROVA_LANCI), come gli altri programmi finti delle prove.

Nella cartella:
- installata   la versione di meshtasticd installata (se manca: non e' installato, gateway con la radio USB)
- candidata    quella che l'archivio offre secondo l'ultimo elenco scaricato
- uscita       una versione uscita dopo l'ultimo elenco: diventa la candidata solo con "apt-get update"
- archivio/    i pacchetti che apt ha ancora tra i suoi scaricati
Un pacchetto .deb finto e' un file di testo con dentro la sua versione.

Per far andare male le cose: PROVA_SENZA_INTERNET (update fallisce), PROVA_APT_ROTTO (install fallisce senza
toccare niente), PROVA_APT_A_META (install si ferma a meta': il pacchetto resta "iF"), PROVA_DPKG_ROTTO (dpkg -i
fallisce)."""
import os

SEGNA = 'echo "{nome} $*" >> "${{PROVA_CHIAMATE:-$PROVA_LANCI}}"\n'

PROGRAMMI = {
    # lo stato del pacchetto: "ii" (installato) se non c'e' il file "stato" (per esempio "iF": rimasto a meta')
    "dpkg-query": ('[ -f "$PROVA_RADIO/installata" ] || { echo "dpkg-query: no packages found matching meshtasticd" >&2;'
                   ' exit 1; }\n'
                   'printf \'%s |%s\' "$(cat "$PROVA_RADIO/stato" 2>/dev/null || echo ii)" "$(cat "$PROVA_RADIO/installata")"\n'),
    "apt-cache": ('echo "meshtasticd:"\n'
                  'echo "  Installed: $(cat "$PROVA_RADIO/installata" 2>/dev/null || echo "(none)")"\n'
                  'echo "  Candidate: $(cat "$PROVA_RADIO/candidata" 2>/dev/null || echo "(none)")"\n'),
    "apt-get": (SEGNA.format(nome="apt-get") +
                'case " $* " in\n'
                '  *" update "*) [ -n "$PROVA_SENZA_INTERNET" ] && { echo "E: Failed to fetch InRelease" >&2; exit 100; }\n'
                '    [ -f "$PROVA_RADIO/uscita" ] && mv "$PROVA_RADIO/uscita" "$PROVA_RADIO/candidata"\n'
                '    exit 0 ;;\n'
                '  *" install "*) [ -n "$PROVA_APT_ROTTO" ] && { echo "E: Sub-process dpkg returned an error" >&2; exit 100; }\n'
                '    cp "$PROVA_RADIO/candidata" "$PROVA_RADIO/installata"\n'
                '    [ -n "$PROVA_APT_A_META" ] && { echo iF > "$PROVA_RADIO/stato"; '
                'echo "E: Sub-process /usr/bin/dpkg returned an error code (1)" >&2; exit 100; }\n'
                '    mkdir -p "$PROVA_RADIO/archivio"\n'
                '    cp "$PROVA_RADIO/candidata" "$PROVA_RADIO/archivio/meshtasticd_$(cat "$PROVA_RADIO/candidata")_arm64.deb"\n'
                '    exit 0 ;;\n'
                # si scarica solo la versione che l'archivio offre adesso, nella cartella in cui si e'
                '  *" download "*) v="${@: -1}"; v="${v#meshtasticd=}"\n'
                '    [ "$v" = "$(cat "$PROVA_RADIO/candidata" 2>/dev/null)" ] || '
                '{ echo "E: Version \'$v\' for \'meshtasticd\' was not found" >&2; exit 100; }\n'
                '    printf %s "$v" > "meshtasticd_${v}_arm64.deb"; exit 0 ;;\n'
                'esac\nexit 0\n'),
    "apt-mark": SEGNA.format(nome="apt-mark") + "exit 0\n",
    "dpkg": ('case "$1" in\n'
             '  --compare-versions) [ "$3" = gt ] || exit 2\n'
             '    [ "$2" != "$4" ] && [ "$(printf \'%s\\n%s\\n\' "$2" "$4" | sort -V | tail -n 1)" = "$2" ]; exit $? ;;\n'
             '  -i) ' + SEGNA.format(nome="dpkg").strip() + '\n'
             '    [ -n "$PROVA_DPKG_ROTTO" ] && { echo "dpkg: error processing archive" >&2; exit 1; }\n'
             '    cat "${@: -1}" > "$PROVA_RADIO/installata"; rm -f "$PROVA_RADIO/stato"; exit 0 ;;\n'
             'esac\nexit 2\n'),
    "dpkg-deb": '[ "$1" = "-f" ] && [ "$3" = "Version" ] && cat "$2"\n',
}


def prepara(stub, radio, installata=None, candidata=None, archivio=()):
    """Mette i programmi finti in 'stub' e prepara la cartella 'radio'. Torna le variabili d'ambiente da aggiungere."""
    os.makedirs(stub, exist_ok=True)
    os.makedirs(os.path.join(radio, "archivio"), exist_ok=True)
    for nome, corpo in PROGRAMMI.items():
        f = os.path.join(stub, nome)
        with open(f, "w") as h:
            h.write("#!/bin/bash\n" + corpo)
        os.chmod(f, 0o755)
    for nome, versione in (("installata", installata), ("candidata", candidata or installata)):
        if versione:
            with open(os.path.join(radio, nome), "w") as h:
                h.write(versione)
    for versione in archivio:
        with open(os.path.join(radio, "archivio", f"meshtasticd_{versione}_arm64.deb"), "w") as h:
            h.write(versione)
    return {"PROVA_RADIO": str(radio), "MESH2TAK_PROVA_ARCHIVIO_APT": os.path.join(str(radio), "archivio"),
            "MESH2TAK_AGGIORNA_ATTESA_RADIO_NUOVA": "0.5", "MESH2TAK_AGGIORNA_ATTESA_RADIO_PRIMA": "0.5"}
