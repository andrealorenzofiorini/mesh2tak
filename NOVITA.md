# Novità

Ogni versione ha qui la sua sezione: quando cambia la versione in `mesh2tak.py`, GitHub costruisce i file e
pubblica la release con queste righe, che la pagina della rete mostra prima di aggiornare.

## 1.36.0

- **Copertura: via i quadretti lasciati dalle radio delle altre reti.** Fino alla 1.34.0 contavano anche le radio dei canali di altre reti (per esempio SOS-Italia). La pulizia della 1.35.0 toglieva solo il quadretto dell'ultima posizione di ognuna: quelli lasciati lungo la strada restavano, a righe grigie. Al primo avvio della 1.36.0 il gateway toglie una volta tutto quello che è arrivato ripetuto da altre radio o tramite un ripetitore, perché di chi sia non si può più sapere. Restano i quadretti colorati, sentiti direttamente. Da lì in poi i quadretti grigi e blu si riempiono solo con le radio della squadra. I dati di prima restano sul Raspberry in `copertura.json.prima-1.36.0`.
- **La pagina dice perché manca un quadretto.** Nella scheda Radio, per ogni radio della squadra, c'è quando è arrivata l'ultima posizione e, se non è entrata nella copertura, il motivo: per esempio mandata sul canale pubblico, senza GPS o troppo approssimata. Se non ne è arrivata nessuna, lo dice. Il motivo è anche nel registro del gateway.
- **Un gateway collegato a due server non cambia più icone ogni minuto.** Ognuno dei due server rimetteva le icone scelte sulla sua pagina, quindi l'icona di una radio sulla mappa TAK continuava a cambiare e il registro del gateway si riempiva di quelle righe. Ora il gateway tiene le icone scelte per ultime, su qualunque server; la pagina dell'altro server lo dice. Conviene sceglierle sempre dalla stessa pagina: una scelta fatta sull'altra porta con sé tutte le icone di quella.
- Sulla mappa «Tramite altre radio» diventa «Ripetuta da altre radio»: il quadretto è dove stava la radio della squadra, non chi l'ha ripetuta.
- Chi ha scelto `canali = privati` o altri canali tiene la copertura com'è.
- Vanno aggiornati il server della rete e i gateway: **prima il server, poi i gateway**. Il TAK Server non riparte.

## 1.35.2

- **Chiuso un passaggio da cui una radio estranea poteva arrivare sul TAK Server.** Un messaggio diretto cifrato con la chiave pubblica del gateway arriva segnato con il canale 0, che di solito è quello della squadra: chi conosceva quella chiave poteva mandare al gateway una posizione, una chat o un oggetto TAK. Ora questi messaggi contano solo se la radio è già stata sentita sul canale della squadra. Trovato rileggendo il programma, non da un caso reale.
- **Un ripetitore spento non risulta più acceso per colpa di una radio di un'altra rete.** Un pacchetto ripetuto porta solo l'ultimo byte del numero di chi l'ha ripetuto. Se una radio estranea vicina al gateway finisce con lo stesso byte, il gateway non attribuisce più il pacchetto al ripetitore della squadra, né per l'avviso «non si sente più» né per la copertura.
- **La connessione al TAK Server caduta senza preavviso si riconosce entro circa 2 minuti.** Se internet spariva mentre il gateway aveva dati spediti e non confermati, il gateway poteva restare «collegato» per molti minuti.
- Se l'orologio del Raspberry torna indietro, il gateway non perde più il tempo di trasmissione accumulato.
- Nello stack takit l'avviso sul certificato del gateway in scadenza indica la console takit invece di quella di infra-TAK, e ricorda di usare un nome nuovo: con lo stesso nome la console ridà il certificato che scade.
- «Mostra i gateway e i loro tunnel» (comando `elenco`) dice anche la versione di ogni gateway, se è collegato alla radio e al TAK Server e quante radio vede.
- Vanno aggiornati il server della rete e i gateway: **prima il server, poi i gateway**. Il TAK Server non riparte.

## 1.35.1

- **Corretto un errore della 1.35.0: una radio di un'altra rete poteva restare tra quelle della squadra.** All'aggiornamento la 1.35.0 decideva dal database della radio del gateway quali radio già ricordate erano della squadra. Di una radio di cui la radio del gateway non ha ancora ricevuto il nome, la libreria Meshtastic dà un nome provvisorio («Meshtastic 7e60») e il canale 0, che di solito è quello della squadra: la 1.35.0 la prendeva per una radio sentita lì. Così una radio di un'altra rete senza nome restava sulla mappa TAK, nell'elenco e tra i ripetitori anche dopo che il suo nome era arrivato sul canale dell'altra rete, e il server mandava su di lei gli avvisi «non si sente più» e «si sente di nuovo».
- Ora una radio di cui la radio del gateway non sa il nome non conta mai come radio della squadra finché il gateway non la sente trasmettere sul canale della squadra.
- **Al primo avvio della 1.35.1 si ricontrollano una volta tutte le radio della squadra**, con la regola del primo avvio della 1.35.0: restano quelle che la radio del gateway ha sentito presentarsi sul canale della squadra. Le altre escono dall'elenco, dalla mappa TAK, dall'andamento dei ripetitori se si sono presentate su un'altra rete e, dalla copertura, dal quadretto dove si trovavano (non da quelli dove c'è una radio della squadra o il gateway, né da quelli dove il gateway ha sentito qualcuno direttamente). Una radio della squadra uscita per questo rientra appena trasmette sul canale della squadra. Il registro del gateway dice quali radio sono uscite.
- Una radio che esce dall'elenco del gateway esce anche dagli avvisi del server, senza un ultimo messaggio.
- Vanno aggiornati il server della rete e i gateway: **prima il server, poi i gateway**. Il server ricontrolla anche le radio dei gateway che converte lui. Il TAK Server non riparte. Le radio uscite spariscono dalla mappa TAK quando scade la loro ultima posizione: al più tardi dopo il tempo di validità impostato (di serie un'ora e mezza).

## 1.35.0

- **Al TAK Server e alla pagina della rete arriva solo il canale della squadra.** Fino alla 1.34.0 il gateway portava tutti i canali privati della sua radio: un canale di un'altra rete aggiunto dall'app (per esempio SOS-Italia) faceva arrivare le radio di quella rete sulla mappa TAK, con il colore della squadra, nell'elenco delle radio, tra i ripetitori e nella copertura. La mappa della pagina si allargava fin dove stavano, e la copertura della squadra spariva sotto il segno del gateway.
- Il canale della squadra è il primo canale privato della radio del gateway, lo stesso su cui il gateway trasmette. Gli altri canali restano sulla radio come sono stati scelti, ma mesh2tak li ignora. Nella scheda del gateway compaiono come «privato, non inoltrato».
- **Sulla pagina e sul TAK Server compaiono solo le radio della squadra**, cioè quelle che il gateway ha sentito sul canale della squadra. Al primo avvio esce ogni radio di cui il gateway non lo sa con certezza: dall'elenco, dalla mappa TAK, dall'andamento dei ripetitori e, dalla copertura, i quadretti dove si trovava (non quelli dove c'è una radio della squadra o il gateway, né quelli dove il gateway ha sentito qualcuno direttamente). Il canale su cui il nodo ricorda una radio non basta: è quello dell'ultima presentazione, e anche le radio della squadra rispondono sul canale pubblico a chi chiede chi sono. Una radio della squadra uscita per questo rientra appena trasmette sul canale della squadra. Il registro del gateway dice quali radio sono uscite.
- Chi vuole davvero tutti i canali privati mette `canali = privati` nella configurazione del gateway, come prima; la scelta resta anche dopo gli aggiornamenti.
- Il server che converte i pacchetti di un gateway non ancora aggiornato prende solo il canale della squadra anche da lui.
- Vanno aggiornati il server della rete e i gateway: **prima il server, poi i gateway**. Il TAK Server non riparte. Le radio delle altre reti spariscono dalla mappa TAK quando scade la loro ultima posizione: al più tardi dopo il tempo di validità impostato (di serie un'ora e mezza).

## 1.34.0

- **Il firmware della radio del gateway si aggiorna dalla pagina della rete.** In «Gestisci il Raspberry» c'è la sezione «Firmware della radio»: dice la versione di meshtasticd che il gateway ha e se ne è uscita una nuova, e un pulsante la installa. Finora si faceva solo dal terminale del Raspberry (`--aggiorna-meshtasticd`, che resta).
- Il firmware resta fermo alla versione installata, come prima: gli aggiornamenti automatici non lo toccano e si aggiorna solo quando lo si chiede. Durante l'aggiornamento il gateway si ferma per qualche minuto.
- Una **serie nuova** (per esempio da 2.7 a 2.8) non si installa per sbaglio: la pagina lo dice e chiede una conferma a parte, perché può cambiare il numero con cui la radio compare sulla rete e le sue impostazioni. Dentro la stessa serie basta il pulsante.
- Se con la versione nuova la radio non riparte, il Raspberry rimette quella di prima: ne tiene da parte il pacchetto. Se l'aggiornamento non riesce (niente internet, archivio che non risponde) resta tutto com'era.
- Vale anche dalla pagina di un altro server con tutte le funzioni (1.31.0). Un gateway con la radio collegata con il cavo USB non ha meshtasticd: la pagina lo dice.
- Vanno aggiornati il server della rete e i gateway.

## 1.33.0

- **Dentro uno stack la pagina della rete scrive con il suo carattere.** Se l'aspetto dello stack elenca i file dei suoi caratteri (`caratteri` in `marca/tema.json`), il server li copia accanto alla pagina e la pagina li prende da lì: niente viene scaricato da internet. Vale anche per il carattere a larghezza fissa di indirizzi, chiavi e comandi (`carattere_fisso`).
- Se un file manca o non è un carattere, il server lo dice e la pagina prende il resto dell'aspetto, scrivendo con i caratteri del dispositivo.
- **Dentro uno stack i segni di stato sono solo pallini**: verde a posto, giallo da guardare, rosso problema, anello spento, come nelle altre sue pagine. La parola resta sempre accanto.
- **Dentro uno stack l'arancio vuol dire "premi qui"**, come nella console: resta ai pulsanti principali e ai collegamenti. Scheda attiva, sfondo della mappa scelto, figura scelta, riquadro della versione nuova e codice di controllo sono del colore del testo.
- Accanto a infra-TAK, o con uno stack che non dà il suo aspetto, non cambia niente: i caratteri di prima, e cerchio, rombo e triangolo.
- Come per l'aspetto: dopo aver aggiornato lo stack basta «Aggiorna il server». Cambia solo il server della rete; i gateway no.

## 1.32.0

- **Dentro uno stack la pagina della rete prende il suo aspetto.** Se lo stack pubblica l'aspetto delle sue pagine (`marca/tema.json` nella sua cartella), la pagina della rete lo usa al posto del suo, così è uguale alla console e al login: colori (una o due serie di nove), carattere e grandezza del testo, arrotondamento dei riquadri, e la figura della pagina, nella scheda del browser e accanto al titolo. Cambia anche la forma: titolo nel colore del testo, stato della rete in una pillola, gateway e ripetitori in riquadri, pulsanti e campi come nelle altre pagine dello stack.
- Con due serie di colori (scura e chiara), in fondo alla pagina c'è un pulsante per passare dall'una all'altra; la scelta resta in quel browser.
- L'aspetto si legge ogni volta che la pagina viene riscritta: dopo aver aggiornato lo stack basta «Aggiorna il server».
- Accanto a infra-TAK, o con uno stack che non pubblica il suo aspetto, la pagina resta com'è: i suoi colori, chiari o scuri come il dispositivo di chi guarda. Un file scritto male non ferma niente: il server lo dice e la pagina resta la sua.
- Cambia solo il server della rete; i gateway no.

## 1.31.0

- **Un gateway con due server, tutti e due con tutte le funzioni.** Finora un secondo server riceveva la copia dei pacchetti (`--inoltro`) e, dalla 1.30.0, poteva far trasmettere alle radio; ma il gateway e le radio si comandavano solo dal server principale. Ora, se il Raspberry lo permette, anche l'altro server ha tutto: la scheda del gateway con il suo stato, le radio gestite da lontano, la copertura, lo storico, «Gestisci il Raspberry» (riavvii, registro, impostazioni, radio come all'installazione) e gli aggiornamenti. Serve durante un passaggio da un server all'altro.
- Si accende sul Raspberry, non da un server: `sudo bash installa-ponte-meshtastic.sh --inoltro-completo=si` (`=no` lo spegne; di serie è spento). Comprende la trasmissione alle radio, con il tempo radio degli altri server.
- Per l'altro server il gateway diventa un gateway normale i cui dati converte il server. Se lì era già «in ascolto»: sulla pagina della sua rete va tolto e poi, tra quelli tolti, «Lascia rientrare» (rientra come chiede adesso, non più in ascolto).
- Restano del solo server principale le cose che riguardano il legame con lui: il certificato del TAK Server del gateway, chi converte e l'elenco degli altri server. Dalla pagina dell'altro server non compaiono, e il Raspberry le rifiuta.
- Per uno stesso comando dato dai due server vale l'ultimo arrivato; per gli aggiornamenti la versione più nuova chiesta da uno dei due, mai una più vecchia.
- Vanno aggiornati il gateway e il server che riceve tutte le funzioni. Il server principale può restare com'è.

## 1.30.2

- **Il server che converte: il convertitore parte anche dentro lo stack.** Le sue librerie le installa l'amministratore e le usa un servizio senza privilegi. Nello stack, installate dal pulsante del certificato, nascevano leggibili solo dall'amministratore: il convertitore non partiva ("Permission denied") e il gateway restava "non risponde". Ora i permessi li decide questo programma, non chi lo lancia, e a ogni preparazione (aggiornamento, certificato, approvazione di un gateway) rimette a posto anche le librerie già installate così.
- Accanto a infra-TAK non cambia niente. Chiavi e certificati restano riservati come prima.
- Va aggiornato il server che converte ("Aggiorna il server" dalla pagina della rete); i gateway no.

## 1.30.1

- Gateway che trasmette per due server: lo stesso oggetto arrivato dai due nello stesso istante non va più in aria due volte (il controllo del doppione è ora nello stesso passaggio della trasmissione, anche per quello che arriva dal TAK Server del gateway).
- Il tempo radio di tutto quello che il gateway trasmette non supera mai il 10% di legge: agli altri server va il tempo radio impostato, ma solo fin dove resta spazio (con il 3% di serie: 3% e 3%; con l'8%: 8% e 2%; con il 10% gli altri ascoltano soltanto, e il registro lo dice). Vale anche per il tetto del server che converte.
- Va aggiornato il gateway; i server no.

## 1.30.0

- **Un gateway nei due sensi per due server insieme.** Per un passaggio da un server all'altro: il gateway lavora come sempre per il suo server, manda la copia dei pacchetti all'altro (`--inoltro`) e, con `--inoltro-trasmette=si`, permette anche all'altro di far trasmettere alle radio quello che arriva dal suo TAK Server. Sul Raspberry: `sudo bash installa-ponte-meshtastic.sh --inoltro-trasmette=si` (`=no` lo spegne; di serie è spento).
- Che cosa va in aria lo decide sempre il Raspberry: solo pacchetti TAK, sul canale della squadra, e per gli altri server tutti insieme al massimo il tempo radio impostato (a parte quello del suo server). Lo stesso oggetto arrivato da più server (lo stesso utente, un programma collegato a tutti e due) va in aria una volta sola; vale anche per la conversione nel server.
- Il server che riceve la copia non cambia: lo stesso convertitore, che trasmette solo se il gateway lo permette. Il suo certificato del TAK Server deve poter leggere (nello stack lo fa il pulsante del certificato dalla 2.1.3). Sulla pagina della rete la scheda dice "In ascolto, nei due sensi".
- Va aggiornato il gateway (che decide) e il server che riceve la copia (che converte); il server principale del gateway no.

## 1.29.0

- **Avviso quando sta per scadere il certificato dei convertitori.** È uno solo per tutti i gateway i cui dati converte il server (dalla 1.28.0 tutti quelli nuovi): quando scade, si fermano tutti insieme. Ora arriva un'email a 30, 7 e 1 giorno dalla scadenza e il giorno in cui scade, una sola per tutto il server, con che cosa fare.
- Per quei gateway non arriva più l'avviso sul loro certificato: con la conversione nel server è solo di scorta (serve per tornare a convertire sul Raspberry), e per un gateway in ascolto era lo stesso certificato dei convertitori, avvisato una volta per gateway. Sulla pagina della rete il certificato di scorta si vede tra i dettagli, senza avvisi.
- Dopo un ripristino del backup su un server nuovo, i file del certificato dei convertitori tornano del gruppo giusto alla prima preparazione (installazione o aggiornamento): prima potevano restare con i numeri del server vecchio, e il convertitore non leggeva la sua chiave.
- Il controllo di un convertitore fermo c'era già: dopo 10 minuti arriva «Gateway X: non collegato al TAK Server», con il motivo.
- Wi-Fi del gateway: se il sistema ferma il servizio proprio mentre il suo Wi-Fi si sta aprendo, ora lo richiude (prima restava aperto fino all'avvio successivo).
- Per l'avviso del certificato basta aggiornare il server della rete.

## 1.28.0

- **Un gateway nuovo nasce con la conversione nel server.** Da questa versione è lo standard per ogni installazione nuova: il Raspberry manda al server della rete i pacchetti della radio, il server li converte e parla con il TAK Server, e il Raspberry trasmette alle radio quello che il server gli passa (la funzione è quella della 1.27.0).
- **I gateway già installati non cambiano**: restano come sono, anche dopo l'aggiornamento. Per passarli al server si usa, come prima, la scheda del gateway, «Gestisci il Raspberry», «Chi converte per il TAK Server i dati delle radio».
- Installazione a mano: `sudo bash installa-ponte-meshtastic.sh` non chiede più il pacchetto del TAK Server; chiede il nome del gateway e l'indirizzo della pagina della rete, come con `--accesso-esterno`. Se il pacchetto c'è lo installa lo stesso, di scorta: serve per tornare a convertire sul Raspberry.
- Installazione dalla pagina (invito, Raspberry Pi Imager): approvato il Raspberry, il server si prepara a convertire e gli dice di installarsi così.
- **Sul server serve, una volta sola, il certificato per la conversione** (`sudo bash rete-meshtastic.sh certificato-convertitore --pacchetto FILE.zip`; nello stack il bottone del certificato della rete radio), con lettura e scrittura sul canale della squadra. Se manca, l'approvazione di un gateway nuovo si ferma e dice che cosa fare: niente resta a metà.
- Per un gateway nuovo che converte da solo, come fino alla 1.27.0: `--conversione=gateway` con il pacchetto del TAK Server. Dopo l'installazione si cambia anche dalla pagina.
- Servono la 1.28.0 (o almeno la 1.27.0) sul server della rete: **prima il server, poi i gateway nuovi**.

## 1.27.0

- **Chi converte per il TAK Server ora si può scegliere: il Raspberry, come sempre, oppure il server.** Con «il server» il gateway non parla più con il TAK Server: manda al server della rete i pacchetti che riceve dalla radio, e lì lo stesso programma li converte e li passa al TAK Server. La funzione nasce spenta: finché non la scegli, un gateway lavora esattamente come prima.
- Funziona **nei due sensi**: chat, segnaposti, forme e allarmi che arrivano dal TAK Server per le radio li prepara il server e li trasmette il gateway. Che cosa va in aria lo decide sempre il Raspberry: solo pacchetti TAK, solo sul canale della squadra, e mai oltre un tetto di tempo radio che il server non può alzare (il doppio di quello impostato).
- Per tutto il resto il gateway resta un gateway normale: la sua scheda sulla pagina della rete, «Gestisci la radio», «Gestisci il Raspberry», aggiornamenti, copertura, icone. Colore della squadra, tempi e invio alle radio restano impostazioni del gateway e si cambiano dove si cambiavano. La chiave del canale non esce dal Raspberry.
- Si sceglie dalla pagina della rete: scheda del gateway, «Gestisci il Raspberry», «Impostazioni», voce **«Chi converte per il TAK Server i dati delle radio»**. Prima si prepara il server e poi cambia il Raspberry; tornando indietro, il convertitore del server si spegne solo quando il Raspberry ha ripreso a convertire da solo: in mezzo c'è sempre qualcuno che converte. La scelta resta agli aggiornamenti.
- La scheda del gateway dice chi converte e se il convertitore arriva al TAK Server; se server e Raspberry non sono d'accordo (un passaggio rimasto a metà) lo dice, con che cosa fare.
- Sul server serve, una volta sola, il certificato con cui il convertitore parla con il TAK Server (lo stesso dei gateway in ascolto): `sudo bash rete-meshtastic.sh certificato-convertitore --pacchetto FILE.zip`. Perché dal TAK Server arrivi qualcosa alle radio deve avere lettura e scrittura sul canale della squadra. Senza certificato la pagina si ferma prima di toccare il gateway e dice che cosa manca.
- **Un gateway nuovo si può installare senza il certificato del TAK Server**: `sudo bash installa-ponte-meshtastic.sh --conversione=server --accesso-esterno`. La richiesta sulla pagina della rete dice che chiede la conversione al server. Un gateway nato così torna a convertire da solo solo dopo aver ricevuto un suo certificato (dalla pagina, «Certificato del TAK Server»). `--conversione=gateway` torna al Raspberry.
- Un gateway in ascolto (che lavora per un altro server) resta com'era: lì si ascolta soltanto e non si trasmette niente.
- MicroSD di scorta (`sudo mesh2tak-scorta`): non si ferma più con un errore se, appena scritta la tabella delle partizioni, il sistema ci mette un attimo a mostrarle.
- Servono la 1.27.0 sul server e sul gateway: **prima il server, poi il gateway**.

## 1.26.0

- La copia dei pacchetti verso un altro server (un gateway che lavora per il suo server e in più si fa ascoltare da un altro) ora **si accende e si spegne dalla pagina della rete**: scheda del gateway, «Gestisci il Raspberry», «Impostazioni», campo «Manda una copia dei pacchetti della radio anche a». Si scrive l'indirizzo della pagina della rete dell'altro server e si salva; vuoto la spegne. Prima serviva un comando sul Raspberry (che funziona ancora).
- Dopo il salvataggio la scheda del gateway dice a che punto è: in attesa di essere approvato sull'altro server, con il **codice di controllo** da confrontare prima di approvare, poi collegato.
- La scelta fatta dalla pagina resta agli aggiornamenti del gateway.
- Si fa dalla pagina del server per cui il gateway lavora, non da quella del server che ascolta. Servono la 1.26.0 sul gateway e su quel server; sull'altro server non cambia niente.

## 1.25.0

- **Le app TAK con radio a firmware 2.7 (ATAK con il plugin Meshtastic, ICARO) ora arrivano al TAK Server.** Una radio in ruolo TAK comprime nomi e chat prima di trasmettere; il gateway buttava quei pacchetti come illeggibili, quindi posizioni e chat mandate in radio da quelle app non comparivano. Ora li legge. Vale anche per i tracker (ruolo TAK_TRACKER).
- Chi è, lo dice il pacchetto e non più il ruolo della radio: un'app che manda il suo identificativo TAK esce con quello (un solo segnaposto, da internet o dalla radio); senza, la persona è la sua radio (`!xxxxxxxx`), che è l'identificativo con cui l'app ICARO si presenta al TAK Server. Non serve più aspettare che la radio mandi il suo nome (in ruolo TAK lo fa una volta al giorno).
- Limite del firmware 2.7, non del gateway: un nominativo come «12-ROSSI» in radio arriva tagliato («12-»). Se la radio si chiama come la persona, il gateway usa il nome della radio; altrimenti resta tagliato. Con i pacchetti TAK nuovi (porta 78) il problema non c'è.
- Una radio in ruolo TAK la cui app manda solo la posizione normale non sparisce più dalla mappa: la posizione normale si scarta solo se dalla stessa radio è arrivata una posizione TAK negli ultimi dieci minuti.
- Chi è collegato al TAK Server via internet non viene ripetuto dalla radio, qualunque sia il tipo di pacchetto arrivato (prima valeva solo per i pacchetti TAK).
- Ripetitori: in «Gestisci da lontano» la pagina avvisa se una radio ha «Che cosa ripete» su CORE_PORTNUMS_ONLY. Con il firmware 2.7 succede da solo scegliendo il ruolo Router, e in quella modalità il ripetitore non ripete i pacchetti TAK, in nessuna delle due direzioni: va messo LOCAL_ONLY.
- Wi-Fi del gateway: accende la scheda Wi-Fi se era spenta (succede sui Raspberry preparati solo con il cavo); prima di aprire il suo Wi-Fi riprova le reti note che vede, così un router riacceso viene ritrovato subito; il suo Wi-Fi usa solo WPA2 con AES; si chiude da solo quando il servizio viene fermato; una rete scritta a mano viene cercata anche se nascosta; una password sbagliata non fa perdere quella salvata prima per la stessa rete; se il Raspberry non conosce nessun Wi-Fi, il suo resta aperto senza le interruzioni ogni cinque minuti.
- Gateway in ascolto (inoltro verso altri server): sul server che ascolta la scheda non propone più aggiornamenti o controlli del Raspberry, che non lo riguardano; sul gateway, se la copia verso altri server è stata chiesta ma non parte, la scheda dice perché.
- Per avere tutto questo servono la 1.25.0 sul gateway e, per le novità della pagina, sul server. Sul Raspberry non cambia niente della radio.

## 1.24.0

- **Wi-Fi del gateway**: se il Raspberry resta senza rete per qualche minuto (né cavo né un Wi-Fi che conosce), apre un suo Wi-Fi, «Gateway-NOME». Ci si collega con il telefono e si apre una pagina con le reti viste dal Raspberry: si sceglie la rete, si scrive la password, e il gateway si collega. Serve per portare un gateway in un posto nuovo senza cavo, schermo o tastiera.
- Nome e password di quel Wi-Fi li dice l'installatore alla fine e, dopo, `sudo mesh2tak-wifi` sul Raspberry: conviene scriverli su un'etichetta. La password è diversa per ogni gateway.
- Mentre il gateway prova la rete scelta il suo Wi-Fi si spegne (il Raspberry ha una radio Wi-Fi sola): se entro due minuti non ricompare, ha funzionato. Se ricompare, la pagina dice perché (password sbagliata, rete non trovata) e la rete non viene salvata.
- Con il suo Wi-Fi aperto e nessuno collegato, ogni cinque minuti il gateway lo chiude un momento e riprova le reti che conosce: un router rimasto spento viene ritrovato da solo. Appena torna il cavo o una rete, il Wi-Fi del gateway si chiude.
- Da quella pagina si sceglie solo il Wi-Fi: niente certificato, canale o radio. Chi è a portata e conosce la password può però cambiare la rete del gateway: per spegnere la funzione, `sudo bash installa-ponte-meshtastic.sh --wifi-gateway=no`.
- Funziona con Raspberry Pi OS recente (rete gestita da NetworkManager) e un Raspberry con il Wi-Fi; altrimenti l'installatore lo dice e non installa niente. Sul server non cambia niente.

## 1.23.0

- Un gateway può mandare una copia di quello che riceve dalla radio anche ad **altri server** (al massimo 4), oltre al lavoro di sempre con il suo TAK Server. La funzione nasce spenta: finché non la accendi non cambia niente.
- L'altro server **ascolta soltanto**: converte i pacchetti per il suo TAK Server, e da lì non si comanda né il gateway né la radio, e niente va in radio. Passano posizioni, nomi delle radio, telemetria e pacchetti TAK; la chiave del canale non esce dal Raspberry. In viaggio è tutto cifrato, con un collegamento come quello di oggi.
- Si accende sul Raspberry: `sudo bash installa-ponte-meshtastic.sh --inoltro=https://PAGINA-DELLA-RETE-DELL-ALTRO-SERVER` (`--inoltro=no` lo spegne; la scelta resta agli aggiornamenti). Sull'altro server la richiesta compare nella pagina della rete con scritto «Chiede solo di essere ascoltato» e si approva con il codice di controllo, come sempre; «Togli dalla rete» lo ferma.
- Sul server che ascolta serve una volta sola il certificato con cui mandare i dati al suo TAK Server: `sudo bash rete-meshtastic.sh certificato-convertitore --pacchetto FILE.zip`. Il convertitore (lo stesso programma del gateway, con le sue librerie) si installa solo quando si approva il primo gateway in ascolto.
- Sulla scheda di un gateway che inoltra c'è scritto a quali server manda la copia e se sono collegati.
- Chi non usa la funzione: aggiornare è facoltativo, server e gateway restano come sono. Per usarla servono la 1.23.0 sul gateway e sul server che ascolta; il server principale del gateway può restare alla versione che ha.

## 1.22.0

- Dentro lo **stack takit** torna «Gestisci la radio» da internet: ogni gateway ha di nuovo il suo indirizzo (meshtastic-NOME), che lo stack pubblica dietro al suo login, solo per gli amministratori. Quando aggiungi o togli un gateway, la console takit rilegge gli indirizzi da sola (qualche secondo senza pagine). Serve lo stack alfa.21 o successivo.
- Dentro lo stack «Aggiorna il server» si preme dalla pagina, come accanto a infra-TAK: lo esegue la console takit, che controlla la versione nuova e la installa; nella console resta l'operazione con il nome di chi l'ha chiesta.
- Accanto a infra-TAK non cambia niente di quello che vedi: aggiorna il server dalla pagina come sempre. I gateway non cambiano: non serve aggiornarli.

## 1.21.0

- La rete può stare anche dentro lo **stack takit**, come suo modulo «Rete radio», invece che accanto a infra-TAK. Lì l'indirizzo della pagina e il login li gestisce lo stack (solo i suoi amministratori aprono la pagina), gli avvisi partono con la posta di servizio dello stack e la rete si aggiorna dalla console takit. Si installa dalla console takit, non a mano.
- Dentro lo stack la pagina è una sola: la gestione del nodo di un gateway («Gestisci la radio») si fa dalla rete di casa del gateway o con l'app Meshtastic; tutto il resto (gateway, radio della squadra da lontano, Raspberry, copertura, storico, gateway nuovi) funziona come prima.
- Accanto a infra-TAK non cambia niente: aggiornare il server è facoltativo. I gateway non cambiano: non serve aggiornarli.

## 1.20.0

- Velocità della rete: un gateway nuovo ora nasce in Medium Fast, la velocità delle radio della squadra. Prima nasceva in Long Fast e, con le radio in Medium Fast, non le avrebbe sentite.
- La velocità si sceglie in «Certificato e canale per i gateway nuovi», accanto al canale: deve essere la stessa su gateway, ripetitori e radio. Le impostazioni già salvate valgono con Medium Fast, senza ricaricare niente.
- I gateway già installati non cambiano: l'aggiornamento legge la velocità che la loro radio ha adesso e la ricorda, così «Reimposta la radio» e una radio sostituita tornano su quella.
- Dal terminale del Raspberry: `sudo bash installa-ponte-meshtastic.sh --preset MEDIUM_FAST` cambia subito la velocità di un gateway già installato.
- Serve aggiornare prima il server, poi i gateway.

## 1.19.0

- Più punti di prova insieme: con «Prova un punto» tocchi la mappa una volta per ogni posto che vuoi provare, fino a otto, e premi «Fine». Si calcolano e si vedono tutti insieme sulla mappa, con la rete di oggi. Anche «Prova qui» su una proposta aggiunge un punto, con il nome del posto, senza togliere gli altri.
- Per ogni punto di prova la pagina dice quanto aggiunge da solo, con che margine si collega a ogni gateway, a ogni ripetitore e agli altri punti di prova, e qual è la sua strada verso TAK (diretta, o passando da un altro impianto). Sotto, quanto aggiungono tutti insieme.
- In «Mostra» c'è «Solo i punti di prova», e ogni punto da solo. Ogni punto ha i suoi «Dati dell'impianto» e si toglie da solo; «Togli tutti i punti» li toglie insieme.
- «Posti nuovi»: l'impianto che si immagina per un posto nuovo (di fabbrica antenna a 3 m, 2 dBi, 22 dBm) si scrive una volta e vale per «Trova i punti migliori», per «Copri un punto» e per i punti di prova che non hanno dati propri.
- Serve aggiornare il server; i gateway non cambiano.

## 1.18.0

- «Trova i punti migliori»: con la copertura prevista accesa, sotto la mappa, la pagina cerca nella zona che la mappa mostra le cime e i sostegni che ci sono già (tralicci, torri, serbatoi dell'acqua, rifugi) e propone i cinque posti che aggiungerebbero più zona alla rete di oggi, dicendo per ognuno quanti km² aggiunge e con che margine si collegherebbe a un gateway o a un ripetitore. I punti compaiono numerati sulla mappa; «Prova qui» ne calcola uno per intero.
- «Copri un punto»: tocchi sulla mappa la valle, il rifugio o il sentiero che ti interessa e la pagina dice com'è messo oggi e da quali cime o sostegni lo si raggiungerebbe.
- «Profilo»: il disegno del terreno tra due impianti, o tra un posto proposto e il punto da coprire, con la linea tra le antenne e lo spazio che deve restare libero: si vede quale crinale ferma il segnale e di quanto.
- Per ogni impianto la pagina dice che cosa si perderebbe se si spegnesse: la zona che copre solo lui e, per un gateway, i ripetitori che resterebbero senza strada verso TAK.
- I nomi delle cime, i tralicci, i serbatoi e i rifugi li chiede a OpenStreetMap il server, un quadrato alla volta, e li tiene tre mesi: chi apre la pagina non parla con siti nuovi. Se OpenStreetMap non risponde la ricerca funziona lo stesso, con le sole cime del rilievo. Serve aggiornare il server; i gateway non cambiano.

## 1.17.1

- Tolto «Scarica per ATAK» dalla mappa della rete: la copertura, misurata e prevista, si guarda sulla pagina.

## 1.17.0

- Copertura prevista calcolata dalla pagina: con «Copertura prevista», sopra la mappa, la pagina calcola dal rilievo del terreno dove una radio portatile si collegherebbe a ogni gateway e a ogni ripetitore, anche dove nessuno è ancora passato. I quadretti previsti stanno sotto a quelli misurati, con gli stessi colori più chiari; un cerchio tratteggiato dice fin dove è arrivato il calcolo (10, 20 o 30 km).
- Ogni impianto con i suoi dati veri: posizione, potenza e impostazione radio le legge dal gateway; altezza e guadagno dell'antenna, perdite del cavo e potenza si scrivono in «Dati dell'impianto», per ogni gateway, per ogni ripetitore e per le radio portatili. Finché non li scrivi usa valori di fabbrica, e lo dice.
- Tarata sulle misure: il calcolo di ogni gateway viene corretto con i quadretti dove quel gateway ha sentito davvero le radio, e la pagina dice su quanti quadretti e con che errore tipico. Contano anche i quadretti dove il segnale era troppo forte per essere misurato e quelli arrivati solo tramite altre radio. I ripetitori, che non misurano, usano la correzione media dei gateway; per loro la pagina dice quanti dei quadretti arrivati davvero tramite quel ripetitore cadono nella zona prevista, e con che margine si collega a ogni gateway.
- «Prova un punto»: tocchi la mappa dove vorresti mettere un ripetitore e la pagina dice quanta zona aggiungerebbe alla rete di oggi e se arriverebbe ai gateway. Il punto resta finché la pagina è aperta.
- «Scarica per ATAK» porta anche la copertura prevista, in una cartella a parte che in ATAK si accende e si spegne da sola.
- Il rilievo (quote del terreno, dati pubblici) lo scarica il server una volta sola e lo tiene: chi apre la pagina non parla con siti nuovi. È un calcolo sul solo terreno: alberi e case li recupera la taratura, quindi vale di più dove ci sono già misure vicine. Serve aggiornare sia il server sia i gateway.

## 1.16.2

- Controllo degli aggiornamenti: se GitHub rifiuta le richieste del server (succede quando altri programmi dello stesso server ne fanno troppe in un'ora), la versione nuova si legge lo stesso da un altro indirizzo di GitHub che non ha quel limite.
- Se il controllo non riesce, ora c'è scritto accanto a "Controlla adesso" (prima la pagina continuava a dire "Tutto aggiornato").

## 1.16.1

- Schede ridotte a quattro: Rete, Radio, Storico, Gestione. Mappa, gateway e ripetitori stanno insieme nella scheda Rete, una sotto l'altra; i vecchi indirizzi (#mappa, #gateway, #ripetitori) portano al punto giusto.

## 1.16.0

- Avvisi per email anche per i ripetitori: quando un ripetitore non si sente più da 12 ore e quando la sua batteria scende al 20% (e quando tornano a posto). Valgono per i nodi fissi che i gateway sentono; se un gateway non risponde, dei ripetitori non si dice niente.
- Storico: nuova scheda con i grafici degli ultimi 30 giorni, un punto ogni mezz'ora. Per ogni ripetitore batteria, segnale verso il gateway e quando è stato sentito; per ogni gateway canale radio occupato e radio sulla mappa TAK. Lo storico parte dall'aggiornamento del gateway.
- La pagina torna a schede: Mappa, Gateway, Ripetitori, Radio, Storico, Gestione. Lo stato di tutta la rete e l'elenco delle cose da controllare restano sempre in alto, e portano alla scheda giusta.
- Copertura prevista: nella scheda di ogni gateway e ripetitore un collegamento apre il Site Planner di Meshtastic già impostato con posizione, nome e frequenza, per stimare dal rilievo dove arriva. È un sito esterno, che riceve posizione e nome; nella mappa c'è anche il collegamento a MeshPeaks per cercare dove mettere un ripetitore.
- Un nome solo: anche email, installatore e messaggi dicono "gateway" invece di "ponte". Nomi dei file e comandi non cambiano. In Raspberry Pi Imager il sistema ora si chiama "Gateway Meshtastic (mesh2tak)".
- Licenza GPL-3.0. Le prove automatiche ora girano su GitHub prima di ogni rilascio: se una non passa, la versione non esce.

## 1.15.0

- Pagina della rete rifatta, tutta in una pagina: in alto si legge subito se va tutto bene ("Tutto a posto") o quante cose controllare, con l'elenco che porta al punto giusto. Sotto, la mappa della rete con accanto gateway e ripetitori e il loro stato; poi le loro schede (in vista solo quello che conta, il resto in "Altri dettagli"), le radio della squadra e, chiusa in fondo, la gestione: aggiungere un gateway, avvisi per email, aggiornamenti. Sul telefono una colonna sola. Nella pagina il ponte ora si chiama gateway, come il suo nodo.
- Radio della squadra: contano solo quelle che trasmettono davvero sul canale della squadra (prima comparivano anche quelle sentite quando il canale principale era LongFast: per esempio 16 invece di 1). L'elenco riparte vuoto con l'aggiornamento e si riempie da solo appena le radio trasmettono; le radio estranee non vanno sulla mappa TAK neanche quando il gateway riparte.
- Ripetitori: un nodo fisso della squadra (ruolo Router o Repeater, oppure posizione impostata a mano) ha la sua scheda: batteria, quando si è fatto sentire, quando ha ripetuto un messaggio verso il gateway, segnale con il gateway, copertura. Se non manda la batteria, la scheda dice come attivarla sul ripetitore.
- Copertura: le posizioni arrivate al gateway con un solo passaggio da un ripetitore fisso contano per quel ripetitore ("Tramite un ripetitore", in blu). "Mostra" fa vedere tutta la rete, un gateway o un ripetitore; sulla mappa i gateway sono quadrati e i ripetitori cerchi, colorati se c'è qualcosa da guardare.

## 1.14.0

- Scheda "Copertura" nella pagina della rete: una mappa a quadretti di circa 200 m che dice con che segnale i ponti
  hanno sentito le radio della squadra in ogni punto: buono, discreto, debole, al limite, oppure arrivato solo
  tramite un'altra radio. È una misura, non una stima: un quadretto vuoto vuol dire che lì non è passata nessuna
  radio, non che manca il segnale.
- Tutti i ponti insieme o uno alla volta; tutto il periodo, gli ultimi 30 o 7 giorni oppure oggi; mappa topografica
  (OpenTopoMap) o stradale (OpenStreetMap). Passando sopra un quadretto si legge il segnale di ogni ponte.
  "Scarica per ATAK" dà il file KML da importare in ATAK (o in Google Earth).
- Ogni ponte tiene solo quadretto, segnale e giorno, non quale radio né a che ora. "Azzera" ricomincia la mappa di
  un ponte, per esempio dopo aver spostato l'antenna. La mappa si vede solo dalla pagina della rete, dietro
  Authentik.
- La mappa si riempie dalle posizioni che arrivano dopo l'aggiornamento del ponte alla 1.14.0.

## 1.13.0

- Gli aggiornamenti non cambiano più le impostazioni della radio del ponte: resta quello che si è scelto dall'app
  Meshtastic o dalla pagina, compreso un canale secondario acceso. Il ponte non spegne più i canali secondari da
  solo. Per rimettere la radio come la prepara l'installatore (regione, nome, ruolo, solo il canale della squadra,
  posizione fissa) c'è "Reimposta la radio", oppure la casella "Rimetti anche la radio" quando si aggiorna.
- "Gestisci il Raspberry" nella scheda di ogni ponte: riavvia il programma, la radio o tutto il Raspberry; legge il
  registro (senza chiavi né password) e lo scarica; cambia le impostazioni del ponte (colore della squadra, minuti
  sulla mappa, invio alle radio, tempo radio, pausa massima); sostituisce il certificato del TAK Server caricando il
  pacchetto della console infra-TAK; reimposta la radio. Sotto, com'è andato ogni comando.
- I comandi li fa il Raspberry stesso, entro pochi secondi: il server li scrive nella registrazione del ponte e lo
  avvisa dal tunnel. Il certificato nuovo il Raspberry lo scarica con la sua chiave; il server lo cancella appena
  installato (al più tardi dopo un giorno). Un comando arrivato mentre il Raspberry era spento scade dopo mezz'ora.
  Se con le impostazioni nuove il ponte non riparte, il Raspberry rimette quelle di prima.
- Gli aggiornamenti dalla pagina partono subito, non entro 2 minuti (per i ponti già alla 1.13.0: il passaggio
  dalla 1.12.0 parte ancora entro 2 minuti).

## 1.12.0

- Il ponte si chiama "Gateway": il ponte di casa diventa "Gateway CNSAS Varese" (sigla GTSA), i ponti nuovi
  "Gateway CNSAS Nome" (G e tre lettere, es. GVEL). Il nome cambia sul nodo e sulla mappa con l'aggiornamento.
- Il nodo di ogni ponte ha solo il canale della squadra: il canale secondario (il pubblico LongFast) si spegne
  con l'aggiornamento e ogni volta che il ponte si collega al suo nodo, anche se qualcuno lo rimette dall'app.
  Il QR del canale contiene solo la squadra. Tolta dalla pagina la voce "Canale pubblico secondario";
  l'opzione `--canale-pubblico` dell'installatore si ignora.

## 1.11.0

- Icona sulla mappa per ogni radio e ogni ponte, scelta dalla pagina della rete: "Icona sulla mappa" nella scheda
  "Radio" e nella scheda di ogni ponte. Persone (soccorritore, squadra a piedi, sanitario, unità cinofila, sci,
  bici), mezzi (auto, ambulanza, vigili del fuoco, moto, elicottero), basi con i simboli ICS (posto di comando,
  base, campo, area di raccolta, elibase, piazzola), luoghi (traliccio, rifugio, bivacco, tenda, ospedale) e
  pallini colorati.
- Le icone sono quelle che ATAK e TAK Aware hanno di serie (insieme OSM, lo stesso del traliccio dei ponti): chi
  non le ha vede il simbolo militare più vicino. La scelta vale per tutti i ponti: il server la manda a ognuno
  dal suo tunnel, anche a quelli spenti appena tornano.

## 1.10.0

- Ponti nuovi senza terminale: sulla pagina della rete si caricano una volta certificato e canale, poi per ogni
  Raspberry si prepara un invito. Chi ha il Raspberry scrive la microSD con Raspberry Pi Imager (elenco
  "Ponte Meshtastic", da questa release), incolla la chiave d'invito tra le chiavi SSH e lo accende con la radio:
  il Raspberry si presenta da solo, riceve certificato e canale cifrati, si installa e compare tra i ponti. La
  pagina mostra a che punto è e, se qualcosa va storto, "Riprova l'installazione".
- Certificato e chiave del canale restano sul server leggibili solo da root; ogni ponte nuovo può scaricare solo
  la sua configurazione, con la sua chiave, e a installazione finita viene cancellata. Nell'immagine non c'è
  nessun indirizzo né chiave.
- Radio della squadra gestite da lontano: nella scheda "Radio", "Gestisci da lontano" legge e cambia nome,
  posizione fissa, tutte le impostazioni (come nell'app Meshtastic) e i canali, e riavvia la radio, attraverso il
  nodo di un ponte. Serve una volta, da vicino, la chiave di amministrazione del ponte sulla radio (firmware 2.5 o
  successivo). Le chiavi dei canali non escono mai dal ponte.
- Nell'elenco delle radio e sulla mappa solo quelle del canale della squadra: le radio estranee sentite sul canale
  pubblico non entrano più nemmeno al riavvio del ponte.
- Niente avvisi "ponte che non risponde" per un ponte nuovo che si sta ancora installando.

## 1.9.0

- Ponti nuovi installati da casa: si prepara la microSD con Raspberry Pi Imager (con Raspberry Pi Connect)
  e ci si copia il pacchetto del certificato; poi, dal terminale remoto di connect.raspberrypi.com, un solo
  comando scarica l'installatore da GitHub e lo avvia.
- Il certificato si trova anche sulla microSD (disco "bootfs") e dopo l'installazione viene cancellato da lì.
- Dopo il riavvio a metà l'installazione continua da sola: non serve ricollegarsi per rilanciarla.
- Ogni ponte nuovo ha il suo nome sulla radio e sulla mappa: "Ponte CNSAS Velate" (sigla PVEL) per il ponte
  "velate". I ponti già installati tengono il loro nome.
- Raspberry Pi Connect resta raggiungibile anche dopo i riavvii del Raspberry.

## 1.8.0

- Aggiornamenti dalla pagina della rete: quando esce una versione nuova la pagina lo dice, con le novità.
  "Aggiorna il server" e poi "Aggiorna i ponti": niente più terminale.
- Il server e i Raspberry scaricano la versione nuova solo dalla release ufficiale su GitHub e controllano
  che il file sia quello pubblicato. La pagina della rete può soltanto chiedere l'aggiornamento.
- Se dopo l'aggiornamento il server o un ponte non ripartono, tornano da soli alla versione di prima.
- Mai verso una versione più vecchia; ogni ponte riprova al massimo tre volte per ogni richiesta.
- Nella scheda di ogni ponte: esito dell'ultimo aggiornamento.
- L'indirizzo del TAK Server va sempre indicato (nessun indirizzo predefinito).

## 1.7.0

- Riavvio automatico se il Raspberry si blocca (watchdog), registri di sistema limitati, aggiornamenti di
  sicurezza automatici ogni notte con meshtasticd fermo alla versione installata.
- `sudo mesh2tak-scorta`: copia del sistema su una microSD di scorta, in un lettore USB.
- Avvisi per email dalla pagina della rete, con la posta di infra-TAK: ponte che non risponde, radio o TAK
  Server scollegati, certificato in scadenza, corrente insufficiente, microSD quasi piena, riavvii.

## 1.6.0

- Scheda "Radio" nella pagina della rete: le radio della squadra sentite da ogni ponte, con batteria,
  segnale e ultimo contatto.

## Versioni precedenti

- 1.5.0: i ponti si aggiungono dalla pagina della rete (richiesta del Raspberry e approvazione).
- 1.4.0: accesso da internet ai ponti e pagina della rete sul server infra-TAK.
- 1.3.x: gestione del nodo dal browser e dall'app Meshtastic attraverso il ponte; icona del ponte.
- 1.2.x: le due direzioni (dalla radio al TAK Server e ritorno), configurazione del nodo più robusta.
