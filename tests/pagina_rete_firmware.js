// Il firmware della radio del gateway in "Gestisci il Raspberry" (dalla 1.34.0), nel browser:
//   node pagina_rete_firmware.js PAGINA.html STATO.json GESTIONE.json [FOTO.png]
// PAGINA.html e' la pagina costruita, STATO.json lo stato vero di un gateway, GESTIONE.json quello che il servizio
// della pagina da' a un amministratore. Il server lo fa la prova stessa: qui si guarda che cosa la pagina dice del
// firmware, che cosa chiede prima di aggiornare e che cosa manda al server.
const {chromium} = require('playwright');
const fs = require('fs');
const {SFONDO} = require('./pagina_comune.js');
const [pagina, fileStato, fileGestione, foto] = process.argv.slice(2);

const ORA = '2.7.26.54e0d8d', NUOVA = '2.7.27.0a1b2c3', SERIE = '2.8.3.9f8e7d6';
function deve(vero, che) { if (!vero) { console.log('ERRORE: ' + che); process.exit(1); } }

(async () => {
  const browser = await chromium.launch();
  const base = JSON.parse(fs.readFileSync(fileStato, 'utf8'));
  const gestione = JSON.parse(fs.readFileSync(fileGestione, 'utf8'));
  const adesso = () => Math.round(Date.now() / 1000);
  // il gateway finto: lo stato vero, con il Raspberry che fa i comandi e dice il firmware
  let stato = null, mandati = [], risposta = null, numero = 0;
  function gateway(versione, radio) {
    stato = JSON.parse(JSON.stringify(base));
    stato.versione = versione;
    stato.ora = adesso();
    stato.sistema = Object.assign({}, stato.sistema || {}, {comandi: true, azioni: [], radio});
    mandati = [];
  }
  async function apri(largo) {
    const ctx = await browser.newContext({viewport: {width: largo, height: 900}});
    await ctx.route('**/*', async r => {
      const u = new URL(r.request().url());
      if (u.hostname.includes('tile.')) return r.fulfill({status: 200, contentType: 'image/png', body: SFONDO});
      if (u.pathname === '/') return r.fulfill({status: 200, contentType: 'text/html; charset=utf-8', body: fs.readFileSync(pagina)});
      if (u.pathname === '/ponti.json') {
        return r.fulfill({json: {formato: 1, dominio: 'prova.lan', versione: '1.34.0',
                                 ponti: [{nome: 'casa', indirizzo: '', stato: 'stato/casa.json', aggiunto: ''}]}});
      }
      if (u.pathname === '/stato/casa.json') { stato.ora = adesso(); return r.fulfill({json: stato}); }
      if (u.pathname === '/api/stato') return r.fulfill({json: gestione});
      if (u.pathname === '/api/gestisci-ponte' && r.request().method() === 'POST') {
        const corpo = JSON.parse(r.request().postData());
        mandati.push(corpo);
        const id = (++numero).toString(16).padStart(16, '0');
        // il Raspberry lo fa subito: l'esito e' gia' nel suo stato alla prossima lettura
        const esito = risposta(corpo);
        stato.sistema.azioni.push({id, azione: corpo.azione, stato: esito.stato, messaggio: esito.messaggio,
                                   chiesto: adesso(), quando: adesso()});
        if (esito.radio) stato.sistema.radio = esito.radio;
        return r.fulfill({status: 202, json: {esito: 'in_corso', lavoro: id,
                                              messaggio: 'Chiedo al gateway di aggiornare il firmware della sua radio.'}});
      }
      return r.fulfill({status: 404, json: {errore: 'non in questa prova'}});
    });
    const p = await ctx.newPage();
    const errori = [], domande = [];
    p.on('pageerror', e => errori.push(String(e)));
    p.on('dialog', d => { domande.push(d.message()); d.accept(); });
    await p.goto('https://rete.prova.lan/#gateway');
    const bottone = 'section.ponte:has(h3:text-is("casa")) button:has-text("Gestisci il Raspberry")';
    await p.waitForSelector(bottone, {timeout: 20000});
    await p.click(bottone);
    await p.waitForSelector('#raspberry[open] #raspberry-firmware');
    return {ctx, p, errori, domande};
  }
  const testo = p => p.innerText('#raspberry-firmware');
  const pulsante = p => p.innerText('#raspberry-firmware button');
  async function premi(p) {
    await p.click('#raspberry-firmware button');
    await p.waitForFunction(() => {
      const s = document.getElementById('raspberry-stato');
      return s && ['fatto', 'errore'].includes(s.dataset.esito);
    }, null, {timeout: 30000});
    return {riga: await p.innerText('#raspberry-stato'), esito: await p.$eval('#raspberry-stato', e => e.dataset.esito)};
  }
  const radio = (installata, disponibile, serie, ritorno) =>
    ({installata, disponibile: disponibile || null, serie_nuova: !!serie, ritorno: ritorno !== false,
      controllato: adesso() - 600});

  // 1. all'ultima versione: lo dice, e il pulsante controlla di nuovo
  gateway('1.34.0', radio(ORA));
  risposta = () => ({stato: 'fatto',
                     messaggio: "il firmware della radio e' gia' all'ultima versione stabile (2.7.26): niente da fare"});
  let {ctx, p, errori, domande} = await apri(1280);
  const sezioni = await p.$$eval('#raspberry-dentro h3', x => x.map(e => e.textContent));
  deve(sezioni.indexOf('Firmware della radio') === sezioni.indexOf('Radio del gateway') - 1 && sezioni.indexOf('Firmware della radio') > 0,
       'la sezione del firmware non e\' prima di quella della radio: ' + sezioni.join(' | '));
  let t = await testo(p);
  deve(t.includes('Firmware 2.7.26') && t.includes('Nessuna versione nuova: il Raspberry controlla una volta al giorno') &&
       !t.includes('54e0d8d'), 'non dice la versione che c\'e\': ' + t);
  deve((await pulsante(p)) === 'Controlla e aggiorna', 'pulsante: ' + await pulsante(p));
  if (foto) await p.locator('#raspberry-firmware').scrollIntoViewIfNeeded();
  if (foto) await p.screenshot({path: foto.replace(/\.png$/, '-aggiornato.png')});
  let r = await premi(p);
  deve(domande.length === 1 && domande[0].startsWith('Controllo se è uscita una versione nuova della stessa serie') &&
       domande[0].includes('il gateway si ferma per qualche minuto') && domande[0].includes('torna quella di adesso') &&
       domande[0].endsWith('Procedo?') && !domande[0].includes('serie nuova'),
       'la domanda prima di controllare: ' + domande.join(' / '));
  deve(mandati.length === 1 && JSON.stringify(mandati[0]) === JSON.stringify({nome: 'casa', azione: 'aggiorna-radio'}),
       'al server: ' + JSON.stringify(mandati));
  deve(r.esito === 'fatto' && r.riga.startsWith("Il firmware della radio e' gia' all'ultima versione stabile (2.7.26)"),
       'esito: ' + JSON.stringify(r));
  deve((await p.innerText('#raspberry-comandi li')).startsWith('Firmware della radio: fatto'), 'ultimi comandi');
  deve(errori.length === 0, 'errori della pagina: ' + errori.join(' / '));
  await ctx.close();

  // 2. una versione nuova della stessa serie: il pulsante la nomina; dopo, la pagina dice la versione nuova
  gateway('1.34.0', radio(ORA, NUOVA));
  risposta = () => ({stato: 'fatto', radio: radio(NUOVA),
                     messaggio: 'firmware della radio aggiornato dalla 2.7.26 alla 2.7.27: il gateway si ricollega da ' +
                                'solo entro un minuto'});
  ({ctx, p, errori, domande} = await apri(390));
  t = await testo(p);
  deve(t.includes('Firmware 2.7.26') && t.includes("C'è la 2.7.27, della stessa serie"), 'stessa serie: ' + t);
  deve((await pulsante(p)) === 'Aggiorna alla 2.7.27', 'pulsante: ' + await pulsante(p));
  if (foto) await p.locator('#raspberry-firmware').scrollIntoViewIfNeeded();
  if (foto) await p.screenshot({path: foto.replace(/\.png$/, '-telefono.png')});
  r = await premi(p);
  deve(domande.length === 1 && domande[0].startsWith('Il gateway si ferma per qualche minuto') &&
       domande[0].endsWith('Aggiorno il firmware della radio?'), 'la domanda prima di aggiornare: ' + domande.join(' / '));
  deve(JSON.stringify(mandati) === JSON.stringify([{nome: 'casa', azione: 'aggiorna-radio'}]),
       'al server: ' + JSON.stringify(mandati));
  deve(r.esito === 'fatto' && r.riga.startsWith('Firmware della radio aggiornato dalla 2.7.26 alla 2.7.27'),
       'esito: ' + JSON.stringify(r));
  t = await testo(p);
  deve(t.includes('Firmware 2.7.27') && t.includes('Nessuna versione nuova'), 'dopo l\'aggiornamento: ' + t);
  deve(!(await p.$eval('#raspberry-firmware button', b => b.disabled)), 'il pulsante resta spento dopo il comando');
  deve(errori.length === 0, 'errori della pagina: ' + errori.join(' / '));
  await ctx.close();

  // 3. una serie nuova: avviso, domanda a parte, e solo allora il permesso va al server. Senza il pacchetto di
  //    prima la pagina non promette il ritorno
  gateway('1.34.0', radio(ORA, SERIE, true, false));
  risposta = () => ({stato: 'fatto', radio: radio(SERIE),
                     messaggio: 'firmware della radio aggiornato dalla 2.7.26 alla 2.8.3: il gateway si ricollega da ' +
                                'solo entro un minuto'});
  ({ctx, p, errori, domande} = await apri(1280));
  t = await testo(p);
  deve(t.includes("C'è la 2.8.3, di una serie nuova") && t.includes('quando si aggiornano anche le altre radio'),
       'serie nuova: ' + t);
  deve((await pulsante(p)) === 'Installa la serie nuova (2.8.3)', 'pulsante: ' + await pulsante(p));
  if (foto) await p.locator('#raspberry-firmware').scrollIntoViewIfNeeded();
  if (foto) await p.screenshot({path: foto.replace(/\.png$/, '-serie-nuova.png')});
  r = await premi(p);
  deve(domande.length === 1 && domande[0].startsWith('La 2.8.3 è di una serie nuova') &&
       domande[0].endsWith('Installo la 2.8.3?') && !domande[0].includes('torna quella di adesso'),
       'la domanda per la serie nuova: ' + domande.join(' / '));
  deve(JSON.stringify(mandati) === JSON.stringify([{nome: 'casa', azione: 'aggiorna-radio', valori: {serie_nuova: true}}]),
       'al server: ' + JSON.stringify(mandati));
  deve(r.esito === 'fatto' && errori.length === 0, 'esito: ' + JSON.stringify(r) + ' ' + errori.join(' / '));
  await ctx.close();

  // 4. la serie nuova scoperta dal Raspberry (la pagina non lo sapeva): si ferma, lo dice, e la pagina cambia
  gateway('1.34.0', radio(ORA));
  risposta = () => ({stato: 'errore', radio: radio(ORA, SERIE, true),
                     messaggio: "la versione disponibile e' la 2.8.3, di una serie nuova (ora c'e' la 2.7.26): puo' " +
                                "cambiare il numero della radio sulla rete e le sue impostazioni. Non l'ho installata: " +
                                'va chiesta apposta dalla pagina'});
  ({ctx, p, errori, domande} = await apri(1280));
  r = await premi(p);
  deve(r.esito === 'errore' && r.riga.includes('va chiesta apposta dalla pagina') && !mandati[0].valori,
       'esito: ' + JSON.stringify(r));
  deve((await pulsante(p)) === 'Installa la serie nuova (2.8.3)', 'dopo: ' + await pulsante(p));
  await ctx.close();

  // 4b. stesso firmware, pacchetto rifatto: non "c'e' la 2.7.26" quando la 2.7.26 c'e' gia'
  gateway('1.34.0', radio(ORA, ORA + '-2'));
  ({ctx, p, errori} = await apri(1280));
  t = await testo(p);
  deve(t.includes('revisione dello stesso firmware (' + ORA + '-2)') &&
       (await pulsante(p)) === 'Installa la revisione', 'pacchetto rifatto: ' + t);
  await ctx.close();

  // 5. gateway con la radio USB, gateway che non l'ha ancora detto e gateway non ancora aggiornato: niente pulsante,
  //    e si dice perche'
  gateway('1.34.0', {installata: null, disponibile: null, serie_nuova: false, ritorno: false, controllato: adesso()});
  ({ctx, p, errori} = await apri(1280));
  t = await testo(p);
  deve(t.includes('cavo USB') && !(await p.$('#raspberry-firmware button')), 'radio USB: ' + t);
  await ctx.close();
  gateway('1.34.0', null);
  ({ctx, p, errori} = await apri(1280));
  t = await testo(p);
  deve(t.includes('non ha ancora detto che firmware ha') && !(await p.$('#raspberry-firmware button')),
       'gateway appena aggiornato: ' + t);
  await ctx.close();
  gateway('1.33.0', null);
  ({ctx, p, errori} = await apri(1280));
  t = await testo(p);
  deve(t.includes('quando il gateway è alla versione 1.34.0') && !(await p.$('#raspberry-firmware button')),
       'gateway vecchio: ' + t);
  deve(errori.length === 0, 'errori della pagina: ' + errori.join(' / '));
  await ctx.close();

  await browser.close();
  console.log('FIRMWARE OK');
})().catch(e => { console.log('ERRORE: ' + e); process.exit(1); });
