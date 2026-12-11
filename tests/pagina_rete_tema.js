// L'aspetto di chi ospita la pagina (dalla 1.32.0), nel browser: node pagina_rete_tema.js CON.html SENZA.html ICONA.svg
// CON.html e' la pagina scritta dal server dentro uno stack che pubblica i suoi colori (due serie), SENZA.html quella
// di sempre. I dati li da' la prova stessa: qui si guardano colori, carattere, forma e il pulsante in fondo.
const {chromium} = require('playwright');
const fs = require('fs');
const {SFONDO} = require('./pagina_comune.js');
const [con, senza, icona] = process.argv.slice(2);

function deve(vero, che) { if (!vero) { console.log('ERRORE: ' + che); process.exit(1); } }

async function apri(browser, file, schema) {
  const ctx = await browser.newContext({viewport: {width: 390, height: 844}, colorScheme: schema});
  await ctx.route('**/*', r => {
    const u = new URL(r.request().url());
    if (u.hostname.includes('tile.')) return r.fulfill({status: 200, contentType: 'image/png', body: SFONDO});
    if (u.pathname === '/') return r.fulfill({status: 200, contentType: 'text/html; charset=utf-8', body: fs.readFileSync(file)});
    if (u.pathname === '/icona.svg') return r.fulfill({status: 200, contentType: 'image/svg+xml', body: fs.readFileSync(icona)});
    if (u.pathname === '/ponti.json') return r.fulfill({json: {formato: 1, dominio: 'prova.lan', versione: '1.32.0', ponti: []}});
    return r.fulfill({status: 404, json: {errore: 'non in questa prova'}});
  });
  const p = await ctx.newPage();
  const errori = [];
  p.on('pageerror', e => errori.push(String(e)));
  await p.goto('https://rete.prova.lan/');
  await p.waitForSelector('#versione');
  return {ctx, p, errori};
}

const colori = p => p.evaluate(() => {
  const s = getComputedStyle(document.documentElement), figura = document.querySelector('.icona-ospite');
  return {fondo: s.backgroundColor, lago: s.getPropertyValue('--lago').trim(), schema: s.colorScheme,
          titolo: getComputedStyle(document.querySelector('h1')).color, corpo: s.fontSize,
          carattere: getComputedStyle(document.body).fontFamily,
          h1: getComputedStyle(document.querySelector('h1')).fontSize,
          figura: getComputedStyle(figura).display !== 'none' && figura.naturalWidth > 0,
          ospite: document.documentElement.hasAttribute('data-ospite'), tema: document.documentElement.dataset.tema || ''};
});

(async () => {
  const browser = await chromium.launch();
  // 1. i colori dello stack valgono anche con il dispositivo in chiaro (e in scuro): la serie messa per prima
  for (const schema of ['light', 'dark']) {
    const {ctx, p, errori} = await apri(browser, con, schema);
    const c = await colori(p);
    deve(c.fondo === 'rgb(16, 20, 24)' && c.lago === '#ff7a1a' && c.schema === 'dark',
         'con il dispositivo in ' + schema + ' i colori non sono quelli dello stack: ' + JSON.stringify(c));
    // carattere, grandezza e forma delle pagine dello stack: titolo nel colore del testo, con accanto la figura
    deve(c.ospite && c.corpo === '15px' && c.carattere.startsWith('system-ui') && c.titolo === 'rgb(240, 242, 244)' &&
         Math.abs(parseFloat(c.h1) - 23.25) < 0.1 && c.figura, 'la forma non e\' quella dello stack: ' + JSON.stringify(c));
    const riquadro = await p.evaluate(() => getComputedStyle(document.querySelector('.bottone')).borderRadius);
    deve(riquadro === '9.6px', 'i pulsanti non hanno l\'arrotondamento dello stack: ' + riquadro);
    const b = p.locator('#cambia-tema');
    deve(await b.isVisible() && (await b.textContent()) === 'Tema chiaro', 'manca il pulsante per la serie chiara');
    if (schema === 'light') {
      // 2. la serie chiara, scelta in fondo alla pagina, e resta al prossimo caricamento (prima che si disegni)
      await b.click();
      let d = await colori(p);
      deve(d.tema === 'chiaro' && d.fondo === 'rgb(238, 242, 247)' && d.lago === '#b4500b' && d.schema === 'light',
           'dopo la scelta i colori non sono quelli chiari: ' + JSON.stringify(d));
      deve((await b.textContent()) === 'Tema scuro', 'il pulsante non propone di tornare allo scuro');
      await p.reload();
      await p.waitForSelector('#versione');
      d = await colori(p);
      deve(d.tema === 'chiaro' && d.fondo === 'rgb(238, 242, 247)', 'la scelta non e\' rimasta: ' + JSON.stringify(d));
      await p.locator('#cambia-tema').click();
      d = await colori(p);
      deve(d.tema === 'scuro' && d.fondo === 'rgb(16, 20, 24)', 'non si torna allo scuro: ' + JSON.stringify(d));
    }
    deve(!errori.length, 'errori nella pagina: ' + errori.join(' | '));
    await ctx.close();
  }
  // 3. senza i colori dello stack: la pagina di sempre, chiara o scura come il dispositivo, e nessun pulsante
  for (const [schema, fondo] of [['light', 'rgb(243, 246, 245)'], ['dark', 'rgb(14, 25, 29)']]) {
    const {ctx, p, errori} = await apri(browser, senza, schema);
    const c = await colori(p);
    deve(c.fondo === fondo && c.tema === '' && !c.ospite && c.corpo === '16px' && !c.figura && c.h1 === '28.8px' &&
         !c.carattere.startsWith('system-ui'), 'senza aspetto dello stack la pagina non e\' quella di sempre: ' + JSON.stringify(c));
    deve(!(await p.locator('#cambia-tema').isVisible()), 'senza tema il pulsante non deve vedersi');
    deve(!errori.length, 'errori nella pagina: ' + errori.join(' | '));
    await ctx.close();
  }
  await browser.close();
  console.log('TEMA OK');
})().catch(e => { console.log('ERRORE: ' + e.stack); process.exit(1); });
