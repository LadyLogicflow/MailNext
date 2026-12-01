// Treibt Webys MailNext-Betreiberoberfläche in jsdom gegen den echten MailNext-Testserver. Eingabe: JSON-Argument, Ausgabe: eine Zeile RESULT {...}
const {JSDOM, VirtualConsole} = require('jsdom');
const arg = JSON.parse(process.argv[2]);
const BASE = `http://127.0.0.1:${arg.port}`;
const jar = {bst_session: 'tok'};
const requests = [];
const toasts = [];
const alerts = [];
function cookieHeader() { return Object.entries(jar).map(([k, v]) => `${k}=${v}`).join('; '); }
async function shimFetch(url, opts = {}) {
  const u = new URL(url, BASE + '/');
  const headers = Object.assign({}, opts.headers || {}, {Cookie: cookieHeader()});
  const res = await fetch(u, {method: opts.method || 'GET', headers, body: opts.body, redirect: 'manual'});
  const rec = {m: opts.method || 'GET', p: u.pathname, s: res.status};
  if (opts.body && String(opts.body).length < 4000) { try { rec.body = JSON.parse(opts.body); if (rec.body.daten) rec.body.daten = '<' + rec.body.daten.length + ' Zeichen>'; } catch (e) {} }
  requests.push(rec);
  return res;
}
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
async function main() {
  const vc = new VirtualConsole();
  const fehler = [];
  vc.on('jsdomError', (e) => fehler.push('jsdomError: ' + (e.detail && e.detail.message || e.message)));
  const dom = await JSDOM.fromURL(BASE + '/betreiber/', {runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(win) { win.fetch = (u, o) => shimFetch(u, o); win.__bestaetigen = true; win.__prompt = ''; win.confirm = (t) => { alerts.push('confirm: ' + t); return win.__bestaetigen; }; win.prompt = (t) => { alerts.push('prompt: ' + t); return win.__prompt; }; win.alert = (t) => { alerts.push('alert: ' + t); }; }});
  const win = dom.window; const doc = win.document;
  const klick = async (text, wo) => {
    const b = [...(wo || doc).querySelectorAll('button')].find(x => x.textContent.trim() === text);
    if (!b) throw new Error('Knopf nicht gefunden: ' + text);
    b.click(); await sleep(arg.warte || 700);
  };
  // 0.9.5: Einstellungen sind eine Kachel-Startseite; Import steht unter Abonnenten, Bilder und KI unter Einstellungen
  const kachel = async (titel) => {
    const b = [...doc.querySelectorAll('.kachel')].find(x => x.querySelector('strong').textContent === titel);
    if (!b) throw new Error('Kachel nicht gefunden: ' + titel);
    b.click(); await sleep(arg.warte || 700);
  };
  const zuEinst = async (titel) => { await klick('Einstellungen', doc.getElementById('main')); await kachel(titel); };
  const out = {};
  await sleep(1200);
  out.nav = [...doc.querySelectorAll('#nav button')].map(b => b.textContent);
  await klick(arg.mandant_name);
  out.tabs = [...doc.querySelectorAll('button')].map(b => b.textContent.trim());
  const toastText = () => doc.getElementById('toast').textContent;
  const sichtbarFehler = () => [...doc.querySelectorAll('.error:not(.hidden),.field-error:not(.hidden)')].map(e => e.textContent);
  if (arg.szenario === 'farben') {
    await zuEinst('Farben');
    const ids = ['farbe_primaer', 'farbe_akzent', 'farbe_hintergrund', 'farbe_text'];
    const lies = () => ({
      typen: ids.map(f => doc.getElementById('edit-' + f).type),
      werte: ids.map(f => doc.getElementById('edit-' + f).value),
      hex_text: ids.map(f => doc.getElementById('edit-' + f).closest('.color-input-wrapper').querySelector('.color-hex-display').textContent),
      hinweise: ids.map(f => doc.getElementById('edit-' + f).closest('.color-input-wrapper').querySelector('small').textContent),
      aktiv: doc.getElementById('edit-aktiv').checked,
      beschriftungen: [...doc.querySelectorAll('#details-form label')].map(l => l.textContent.trim()).filter(t => t),
      titel: doc.title, kopf: doc.querySelector('header h1') ? doc.querySelector('header h1').textContent : null,
      logo: doc.querySelector('header img.header-logo') ? doc.querySelector('header img.header-logo').getAttribute('src') : null,
    });
    out.vorher = lies();
    for (const [f, wert] of Object.entries(arg.neu || {})) {
      const el = doc.getElementById('edit-' + f); el.value = wert; el.dispatchEvent(new win.Event('input', {bubbles: true}));
    }
    out.live = lies();
    const vor = requests.length;
    doc.getElementById('details-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
    await sleep(1500);
    out.requests = requests.slice(vor).map(r => r.m + ' ' + r.p + ' ' + r.s);
    out.put_farben = (requests.slice(vor).find(r => r.m === 'PUT') || {body: {design: {}}}).body.design;
    out.toast = toastText();
    await klick(arg.mandant_name);
    await zuEinst('Farben');
    out.nachher = lies();
  }
  if (arg.szenario === 'abonnenten') {
    await klick('Abonnenten');
    out.kopf = [...doc.querySelectorAll('th:not(.abo-extra)')].map(t => t.textContent);
    out.zeilen = [...doc.querySelectorAll('tbody tr:not(.abo-tags-zeile)')].map(tr => [...tr.querySelectorAll('td:not(.abo-extra)')].map(td => td.textContent));
  }
  if (arg.szenario === 'newsletter') {
    await klick('Newsletter');
    await klick('Neuer Entwurf');
    await sleep(800);
    const cbs = (k) => [...doc.querySelectorAll('.segment-' + k)].map(c => ({wert: c.value, label: c.parentElement.textContent.trim()}));
    out.rollen = cbs('rolle'); out.interessen = cbs('interesse'); out.tags = cbs('tag');
    out.empfaenger_start = doc.getElementById('vorschau-anzahl').textContent;
    out.fehler_start = sichtbarFehler();
    out.schritte = [];
    for (const schritt of arg.schritte || []) {
      for (const cls of ['rolle', 'interesse', 'tag']) for (const cb of doc.querySelectorAll('.segment-' + cls)) cb.checked = (schritt[cls] || []).includes(cb.value) || (schritt[cls + '_label'] || []).some(l => cb.parentElement.textContent.includes(l));
      for (const r of doc.querySelectorAll('input[name="tags_modus"]')) r.checked = r.value === (schritt.modus || 'oder');
      const vor = requests.length;
      await klick('Empfänger aktualisieren');
      await sleep(700);
      out.schritte.push({schritt, empfaenger: doc.getElementById('vorschau-anzahl').textContent, fehler: sichtbarFehler(), requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`)});
    }
  }
  if (arg.szenario === 'import') {
    await klick('Abonnenten');
    await klick('Import');
    const datei = doc.getElementById('import-file');
    const fake = {name: 'export.csv', size: arg.csv.length, text: async () => arg.csv};
    Object.defineProperty(datei, 'files', {value: [fake], configurable: true});
    doc.getElementById('import-quelle').value = arg.quelle || '';
    for (const id of ['import-quelle']) doc.getElementById(id).dispatchEvent(new win.Event('input', {bubbles: true}));
    datei.dispatchEvent(new win.Event('change', {bubbles: true}));
    const rolle = doc.getElementById('import-rolle');
    out.rolle_optionen = rolle ? [...rolle.options].map(o => ({value: o.value, text: o.textContent})) : null;
    out.interessen_boxen = [...doc.querySelectorAll('.import-interesse')].map(c => ({wert: c.value, label: c.parentElement.textContent.trim()}));
    if (arg.rolle && rolle) rolle.value = arg.rolle;
    for (const c of doc.querySelectorAll('.import-interesse')) c.checked = (arg.interessen || []).includes(c.value);
    out.knoepfe_vor = {pruefen: doc.getElementById('btn-pruefen').disabled, import: doc.getElementById('btn-importieren').disabled};
    const vor = requests.length;
    await klick('Prüfen', doc);
    out.pruefung = {requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`), fehler: sichtbarFehler(), vorschau_sichtbar: !doc.getElementById('import-vorschau').classList.contains('hidden'),
      vorschau_text: doc.getElementById('import-vorschau').textContent.replace(/\s+/g, ' ').trim(), dl_anzahl: doc.querySelectorAll('#import-vorschau dl').length,
      import_knopf_gesperrt: doc.getElementById('btn-importieren').disabled, einwilligung_sichtbar: !doc.getElementById('import-einwilligung').classList.contains('hidden')};
    if (arg.importieren) {
      const check = doc.getElementById('import-einwilligung-check');
      check.checked = true; check.dispatchEvent(new win.Event('change', {bubbles: true}));
      out.import_knopf_nach_haken_gesperrt = doc.getElementById('btn-importieren').disabled;
      const v2 = requests.length;
      await klick('Importieren', doc);
      out.import = {requests: requests.slice(v2).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`), fehler: sichtbarFehler(), ergebnis_text: doc.getElementById('import-ergebnis').textContent.replace(/\s+/g, ' ').trim(),
        ergebnis_sichtbar: !doc.getElementById('import-ergebnis').classList.contains('hidden'), toast: toastText()};
    }
  }
  if (arg.szenario === 'ki_global') {
    await klick('Einstellungen', doc.getElementById('nav'));
    const feld = doc.getElementById('ki-schluessel');
    out.feld = {typ: feld ? feld.type : null, wert: feld ? feld.value : null, autocomplete: feld ? feld.autocomplete : null};
    out.seite_vor = doc.getElementById('main').textContent.replace(/\s+/g, ' ').trim();
    if (arg.schluessel_eingeben !== undefined) {
      feld.value = arg.schluessel_eingeben;
      const vor = requests.length;
      doc.getElementById('ki-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
      await sleep(900);
      out.speichern = {requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s}`), fehler: sichtbarFehler(), feld_danach: doc.getElementById('ki-schluessel').value, toast: toastText(),
        dom_hat_schluessel: doc.documentElement.outerHTML.includes(arg.schluessel_eingeben)};
    }
  }
  if (arg.szenario === 'ki_tab') {
    await zuEinst('KI');
    await sleep(500);
    out.seite = doc.getElementById('main').textContent.replace(/\s+/g, ' ').trim();
    const cb = doc.getElementById('ki-aktiv');
    out.aktiv_vorher = cb ? cb.checked : null;
    if (cb && arg.aktiv !== undefined) {
      cb.checked = arg.aktiv;
      const vor = requests.length;
      const form = cb.closest('form');
      form.dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
      await sleep(900);
      out.speichern = {requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`), toast: toastText(), aktiv_danach: doc.getElementById('ki-aktiv') ? doc.getElementById('ki-aktiv').checked : null};
    }
  }
  if (arg.szenario === 'editor') {
    await klick('Newsletter');
    await sleep(800);
    out.schritte = [];
    const sichtbar = () => ({vorschau: doc.getElementById('vorschau-anzahl') ? doc.getElementById('vorschau-anzahl').textContent : null,
      knoepfe: [...doc.querySelectorAll('#main button')].map(b => b.textContent.trim()), fehler: sichtbarFehler(), toast: toastText(),
      betreff: doc.getElementById('newsletter-betreff') ? doc.getElementById('newsletter-betreff').value : null,
      text: doc.getElementById('newsletter-text') ? doc.getElementById('newsletter-text').value : null,
      ki_knopf: [...doc.querySelectorAll('#main button')].some(b => b.textContent.trim() === 'Text verbessern'),
      ki_hinweis: ([...doc.querySelectorAll('#main p')].find(e => e.textContent.includes('Anthropic')) || {textContent: null}).textContent,
      ki_vorschau_sichtbar: doc.getElementById('ki-vorschau-container') ? !doc.getElementById('ki-vorschau-container').classList.contains('hidden') : null,
      ki_vorschau_text: doc.getElementById('ki-vorschau-text') ? doc.getElementById('ki-vorschau-text').textContent : null,
      ki_vorschau_betreff: doc.getElementById('ki-vorschau-betreff') && !doc.getElementById('ki-vorschau-betreff').classList.contains('hidden') ? doc.getElementById('ki-vorschau-betreff-text').textContent : null,
      ki_fehler: doc.getElementById('ki-verbesserung-error') && !doc.getElementById('ki-verbesserung-error').classList.contains('hidden') ? doc.getElementById('ki-verbesserung-error').textContent : null,
      dom_hat_schluessel: arg.schluessel ? doc.documentElement.outerHTML.includes(arg.schluessel) : null,
      reiter: [...doc.querySelectorAll('.reiter-btn')].map(b => b.textContent + (b.classList.contains('aktiv') ? '*' : '')),
      krumen: doc.querySelector('.brotkrumen') ? doc.querySelector('.brotkrumen').textContent : null,
      karten: [...doc.querySelectorAll('#main > .card')].map(c => c.id || 'karte'),
      leer: doc.querySelector('.leer-karte') ? doc.querySelector('.leer-karte').textContent : null,
      listen_zeilen: [...doc.querySelectorAll('#main tbody tr')].map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent.trim()))});
    for (const op of arg.ops) {
      const vor = requests.length; alerts.length = 0;
      if (op.op === 'neu') await klick('Neuer Entwurf');
      if (op.op === 'oeffnen') {
        const zeile = [...doc.querySelectorAll('#main tbody tr')].find(tr => tr.textContent.includes(op.betreff));
        if (!zeile) throw new Error('Entwurf nicht in der Liste: ' + op.betreff);
        zeile.click(); await sleep(900);
      }
      if (op.op === 'fuellen') {
        if (op.betreff !== undefined) doc.getElementById('newsletter-betreff').value = op.betreff;
        if (op.text !== undefined) doc.getElementById('newsletter-text').value = op.text;
        if (op.ziel) for (const r of doc.querySelectorAll('input[name="ziel"]')) r.checked = r.value === op.ziel;
        if (op.tags) for (const cb of doc.querySelectorAll('.segment-tag')) cb.checked = op.tags.includes(cb.value);
        if (op.modus) for (const r of doc.querySelectorAll('input[name="tags_modus"]')) r.checked = r.value === op.modus;
        if (op.rollen) for (const cb of doc.querySelectorAll('.segment-rolle')) cb.checked = op.rollen.includes(cb.value);
        if (op.interessen) for (const cb of doc.querySelectorAll('.segment-interesse')) cb.checked = op.interessen.includes(cb.value);
        if (op.aktualisieren) { await klick('Empfänger aktualisieren'); }
      }
      if (op.op === 'speichern') {
        if (op.bestaetigen !== undefined) win.__bestaetigen = op.bestaetigen;
        doc.getElementById('newsletter-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
        await sleep(1200);
      }
      if (op.op === 'testmail') { await klick('Testmail senden'); await sleep(600); }
      if (op.op === 'freigeben') {
        // seit 0.9.2 zwei Schritte: Panel "Versand starten" oeffnen (optional Zeitpunkt setzen), dann bestaetigen
        win.__bestaetigen = op.bestaetigen !== false;
        if (!doc.getElementById('freigabe-panel')) { await klick('Freigeben & Versenden'); await sleep(600); }
        if (op.nur_panel) { /* Panel offen lassen */ }
        else {
          if (op.geplant) {
            const r = doc.querySelector('input[name="freigabe-zeit"][value="geplant"]');
            r.checked = true; r.dispatchEvent(new win.Event('change', {bubbles: true}));
            doc.getElementById('freigabe-zeitpunkt').value = op.geplant;
          }
          const ok = doc.getElementById('freigabe-bestaetigen');
          if (ok) ok.click();
          await sleep(900);
        }
      }
      if (op.op === 'liste') await klick('Zurück zur Liste');
      if (op.op === 'warten') await sleep(op.ms || 500);
      if (op.op === 'zeilenknopf') {
        const zeile = [...doc.querySelectorAll('#main tbody tr')].find(tr => tr.textContent.includes(op.betreff));
        if (!zeile) throw new Error('Zeile nicht in der Liste: ' + op.betreff);
        const knopf = [...zeile.querySelectorAll('button')].find(b => b.textContent.trim() === op.knopf);
        if (!knopf) throw new Error('Knopf nicht in der Zeile: ' + op.knopf);
        knopf.click(); await sleep(op.ms || 1000);
      }
      if (op.op === 'knopf') { if (op.bestaetigen !== undefined) win.__bestaetigen = op.bestaetigen; await klick(op.text); await sleep(op.ms || 600); }
      if (op.op === 'ki_anweisung') doc.getElementById('ki-anweisung').value = op.wert;
      if (op.op === 'ki_verbessern') {
        out.knoepfe_vor_ki = [...doc.querySelectorAll('#main button')].map(b => b.textContent.trim());
        await klick('Text verbessern'); await sleep(600);
        out.knoepfe_nach_ki = [...doc.querySelectorAll('#main button')].map(b => b.textContent.trim());
      }
      if (op.op === 'ki_uebernehmen') await klick('Übernehmen');
      if (op.op === 'ki_verwerfen') await klick('Verwerfen');
      out.schritte.push({op, requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`), alerts: alerts.slice(), zustand: sichtbar()});
    }
  }
  if (arg.szenario === 'testliste') {
    await klick('Newsletter');
    await sleep(900);
    const sicht = (vor) => ({
      zaehler: doc.getElementById('testliste-counter') ? doc.getElementById('testliste-counter').textContent : null,
      eintraege: [...doc.querySelectorAll('#testliste-container li span')].map(e => e.textContent),
      leer_text: [...doc.querySelectorAll('#testliste-container p')].map(e => e.textContent),
      fehler: doc.getElementById('testliste-error') && !doc.getElementById('testliste-error').classList.contains('hidden') ? doc.getElementById('testliste-error').textContent : null,
      hinzufuegen_gesperrt: (() => { const b = [...doc.querySelectorAll('#testliste-container button')].find(x => x.textContent.trim() === 'Hinzufügen'); return b ? b.disabled : null; })(),
      eingabe: doc.getElementById('testliste-email-input') ? doc.getElementById('testliste-email-input').value : null,
      toast: toastText(),
      html_elemente_in_liste: doc.querySelectorAll('#testliste-container li *:not(span):not(button)').length,
      requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`),
    });
    out.start = sicht(requests.length);
    out.start_requests = requests.filter(r => r.p.endsWith('/testliste')).map(r => `${r.m} ${r.p} ${r.s}`);
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      const eingabe = doc.getElementById('testliste-email-input');
      if (op.op === 'tippen') { eingabe.value = op.wert; eingabe.dispatchEvent(new win.Event('input', {bubbles: true})); }
      if (op.op === 'klick_hinzufuegen') { const b = [...doc.querySelectorAll('#testliste-container button')].find(x => x.textContent.trim() === 'Hinzufügen'); b.disabled = !!op.erzwingen ? false : b.disabled; b.click(); await sleep(900); }
      if (op.op === 'enter') { eingabe.dispatchEvent(new win.KeyboardEvent('keypress', {key: 'Enter', bubbles: true, cancelable: true})); await sleep(900); }
      if (op.op === 'loeschen') {
        const li = [...doc.querySelectorAll('#testliste-container li')].find(x => x.querySelector('span').textContent === op.adresse);
        if (!li) throw new Error('Eintrag nicht gefunden: ' + op.adresse);
        [...li.querySelectorAll('button')].find(b => b.textContent.trim() === 'Löschen').click(); await sleep(900);
      }
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  if (arg.szenario === 'abonnent') {
    await klick('Abonnenten');
    await sleep(600);
    const sicht = (vor) => ({
      fehler: doc.getElementById('abonnent-error') && !doc.getElementById('abonnent-error').classList.contains('hidden') ? doc.getElementById('abonnent-error').textContent : null,
      erfolg: doc.getElementById('abonnent-success') && !doc.getElementById('abonnent-success').classList.contains('hidden') ? doc.getElementById('abonnent-success').textContent : null,
      toast: toastText(),
      email: doc.getElementById('abonnent-email') ? doc.getElementById('abonnent-email').value : null,
      quelle: doc.getElementById('abonnent-quelle') ? doc.getElementById('abonnent-quelle').value : null,
      knopf: (() => { const b = doc.querySelector('#abonnent-form button[type=submit]'); return b ? {text: b.textContent, gesperrt: b.disabled} : null; })(),
      requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body ? JSON.stringify(r.body) : ''}`),
    });
    out.formular = {
      vorhanden: !!doc.getElementById('abonnent-form'),
      quelle_attrs: (() => { const q = doc.getElementById('abonnent-quelle'); return q ? {min: q.minLength, max: q.maxLength, required: q.required} : null; })(),
      rolle_optionen: doc.getElementById('abonnent-rolle') ? [...doc.getElementById('abonnent-rolle').options].map(o => ({value: o.value, text: o.textContent})) : null,
      interessen: [...doc.querySelectorAll('.abonnent-interesse')].map(c => ({wert: c.value, label: c.parentElement.textContent.trim()})),
    };
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      doc.getElementById('abonnent-email').value = op.email !== undefined ? op.email : '';
      doc.getElementById('abonnent-quelle').value = op.quelle !== undefined ? op.quelle : '';
      const rs = doc.getElementById('abonnent-rolle'); if (rs) rs.value = op.rolle || '';
      for (const cb of doc.querySelectorAll('.abonnent-interesse')) cb.checked = (op.interessen || []).includes(cb.value);
      doc.getElementById('abonnent-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
      await sleep(op.warte || 1000);
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  if (arg.szenario === 'bilder') {
    await zuEinst('Bilder');
    await sleep(900);
    const sicht = (vor) => ({
      fehler: doc.getElementById('bild-upload-error') && !doc.getElementById('bild-upload-error').classList.contains('hidden') ? doc.getElementById('bild-upload-error').textContent : null,
      toast: toastText(),
      upload_knopf_gesperrt: (() => { const f = doc.getElementById('bild-file'); const a = doc.getElementById('bild-alt'); return !(f && f.files && f.files.length > 0 && a && a.value.trim().length > 0); })(),
      alt_wert: doc.getElementById('bild-alt') ? doc.getElementById('bild-alt').value : null,
      liste_count: doc.querySelectorAll('#bilder-list-container .bild-item').length,
      requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s} ${r.body && typeof r.body === 'object' ? JSON.stringify(r.body) : ''}`),
    });
    out.start = sicht(requests.length);
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      if (op.op === 'tippen_alt') { const inp = doc.getElementById('bild-alt'); if (inp) { inp.value = op.wert; inp.dispatchEvent(new win.Event('input', {bubbles: true})); } }
      if (op.op === 'datei_waehlen') {
        const inp = doc.getElementById('bild-file');
        if (inp) {
          const fake = {name: op.name || 'test.png', size: op.size || 100000, type: op.type || 'image/png'};
          Object.defineProperty(inp, 'files', {value: [fake], configurable: true});
          inp.dispatchEvent(new win.Event('change', {bubbles: true}));
        }
      }
      if (op.op === 'hochladen') {
        const form = doc.getElementById('bild-upload-form');
        if (form) {
          form.dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
          await sleep(1200);
        }
      }
      if (op.op === 'loeschen') {
        const items = [...doc.querySelectorAll('#bilder-list-container .bild-item')];
        const item = items.find(x => x.dataset.bildId === String(op.bild_id));
        if (!item) throw new Error('Bild nicht gefunden: ' + op.bild_id);
        const btn = [...item.querySelectorAll('button')].find(b => b.textContent.includes('Löschen'));
        btn.click(); await sleep(900);
      }
      out.schritte.push({op, zustand: sicht(vor)});
    }
    let mandantSicht;
    if (arg.mandant_speichern || arg.check_mandant) {
      await zuEinst('Allgemein');          // Einstellungen (alle Felder liegen im selben Formular; der Mandant ist durch den gemeinsamen Vorspann schon geöffnet)
      await sleep(600);
      mandantSicht = () => ({
        logo_optionen: doc.getElementById('edit-logo_bild_id') ? [...doc.getElementById('edit-logo_bild_id').options].map(o => ({value: o.value, text: o.textContent})) : null,
        logo_wert: doc.getElementById('edit-logo_bild_id') ? doc.getElementById('edit-logo_bild_id').value : null,
        balken_primaer_checked: doc.getElementById('edit-balken_primaer') ? doc.getElementById('edit-balken_primaer').checked : null,
        balken_farbe_sichtbar: doc.getElementById('balken-farbe-wrapper') ? doc.getElementById('balken-farbe-wrapper').style.display !== 'none' : null,
        balken_farbe_wert: doc.getElementById('edit-balken_farbe') ? doc.getElementById('edit-balken_farbe').value : null,
      });
      out.mandant_vorher = mandantSicht();
      out.mandant = out.mandant_vorher;
    }
    if (arg.mandant_speichern) {
      if (arg.mandant_speichern.logo_bild_id !== undefined) doc.getElementById('edit-logo_bild_id').value = arg.mandant_speichern.logo_bild_id || '';
      if (arg.mandant_speichern.balken_primaer !== undefined) {
        const cb = doc.getElementById('edit-balken_primaer');
        cb.checked = arg.mandant_speichern.balken_primaer;
        cb.dispatchEvent(new win.Event('change', {bubbles: true}));
      }
      if (arg.mandant_speichern.balken_farbe !== undefined) doc.getElementById('edit-balken_farbe').value = arg.mandant_speichern.balken_farbe;
      if (arg.check_mandant) out.mandant = mandantSicht();          // Stand NACH dem Setzen der Felder (vor dem Speichern); der Stand davor steht in mandant_vorher
      const vor = requests.length;
      doc.getElementById('details-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
      await sleep(1500);
      out.speichern = {
        requests: requests.slice(vor).map(r => `${r.m} ${r.p} ${r.s}`),
        put_design: (requests.slice(vor).find(r => r.m === 'PUT') || {body: {design: {}}}).body.design,
        toast: toastText(),
      };
    }
  }
  if (arg.szenario === 'layout') {
    await klick('Newsletter');
    await sleep(800);
    win.__cmds = [];
    doc.execCommand = (name, ui, wert) => { win.__cmds.push([name, wert === undefined ? null : wert]); return true; };
    const sicht = () => {
      const q = (s) => doc.querySelector(s);
      const sichtbarEl = (el) => !!el && !el.classList.contains('hidden');
      const rahmen = doc.getElementById('layout-vorschau-frame');
      const link = doc.getElementById('ansicht-link');
      return {
        format: [...doc.querySelectorAll('input[name="format"]')].map(r => ({wert: r.value, aktiv: r.checked, gesperrt: r.disabled})),
        text_gruppe_sichtbar: sichtbarEl(doc.getElementById('text-gruppe')),
        layout_sichtbar: !!doc.getElementById('layout-gruppe') && sichtbarEl(doc.getElementById('layout-host')),
        ki_sichtbar: doc.getElementById('ki-gruppe') ? sichtbarEl(doc.getElementById('ki-gruppe')) : null,
        textfeld_pflicht: doc.getElementById('newsletter-text') ? doc.getElementById('newsletter-text').required : null,
        leiste: [...doc.querySelectorAll('#layout-leiste button')].map(b => b.textContent.trim()),
        editor_html: doc.getElementById('layout-text') ? doc.getElementById('layout-text').innerHTML : null,
        balken_text: doc.getElementById('layout-balken-text') ? doc.getElementById('layout-balken-text').value : null,
        balken_url: doc.getElementById('layout-balken-url') ? doc.getElementById('layout-balken-url').value : null,
        bilder: [...doc.querySelectorAll('.layout-bild')].map(p => ({
          bild_id: p.querySelector('.layout-bild-auswahl').value, alt: p.querySelector('.layout-bild-alt').value,
          unterschrift: p.querySelector('.layout-bild-unterschrift').value, url: p.querySelector('.layout-bild-url').value,
          vorschau_src: p.querySelector('.layout-bild-vorschau').getAttribute('src'),
          optionen: [...p.querySelectorAll('.layout-bild-auswahl option')].map(o => o.value)})),
        hinzufuegen_gesperrt: doc.getElementById('layout-bild-hinzufuegen') ? doc.getElementById('layout-bild-hinzufuegen').disabled : null,
        zaehler: doc.getElementById('layout-bilder-zaehler') ? doc.getElementById('layout-bilder-zaehler').textContent : null,
        feld_fehler: Object.fromEntries([...doc.querySelectorAll('#layout-gruppe [data-feld]')].filter(d => !d.classList.contains('hidden')).map(d => [d.dataset.feld, d.textContent])),
        markiert: [...doc.querySelectorAll('#layout-gruppe [aria-invalid]')].length,
        fehler: sichtbarFehler(),
        vorschau: {
          rahmen: !!rahmen, sandbox: rahmen ? rahmen.getAttribute('sandbox') : null, hat_allow: rahmen ? rahmen.hasAttribute('allow') : null,
          srcdoc: rahmen ? rahmen.srcdoc : null, srcdoc_attr: rahmen ? rahmen.hasAttribute('srcdoc') : null,
          warnungen: [...doc.querySelectorAll('#layout-vorschau-warnungen li')].map(li => li.textContent),
          text_knopf: sichtbarEl(doc.getElementById('layout-vorschau-text-btn')),
          text_sichtbar: doc.getElementById('layout-vorschau-text') ? sichtbarEl(doc.getElementById('layout-vorschau-text')) : null,
          text: doc.getElementById('layout-vorschau-text') ? doc.getElementById('layout-vorschau-text').textContent : null,
          fehler: doc.getElementById('layout-vorschau-fehler') && !doc.getElementById('layout-vorschau-fehler').classList.contains('hidden') ? doc.getElementById('layout-vorschau-fehler').textContent : null,
        },
        ansicht: link ? {href: link.getAttribute('href'), target: link.getAttribute('target'), rel: link.getAttribute('rel'), text: link.textContent} : null,
        knoepfe: [...doc.querySelectorAll('#main button')].map(b => b.textContent.trim()),
        liste: [...doc.querySelectorAll('#main thead th')].map(t => t.textContent),
        listen_zeilen: [...doc.querySelectorAll('#main tbody tr')].map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent.trim())),
        befehle: win.__cmds.slice(),
        betreff: doc.getElementById('newsletter-betreff') ? doc.getElementById('newsletter-betreff').value : null,
        toast: toastText(),
      };
    };
    out.start = sicht();
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      const editor = doc.getElementById('layout-text');
      const platz = (i) => doc.querySelectorAll('.layout-bild')[i];
      if (op.op === 'neu') await klick('Neuer Entwurf');
      if (op.op === 'oeffnen') {
        const zeile = [...doc.querySelectorAll('#main tbody tr')].find(tr => tr.textContent.includes(op.betreff));
        if (!zeile) throw new Error('Entwurf nicht in der Liste: ' + op.betreff);
        zeile.click(); await sleep(1200);
      }
      if (op.op === 'format') {
        const r = [...doc.querySelectorAll('input[name="format"]')].find(x => x.value === op.wert);
        r.checked = true; r.dispatchEvent(new win.Event('change', {bubbles: true})); await sleep(900);
      }
      if (op.op === 'betreff') doc.getElementById('newsletter-betreff').value = op.wert;
      if (op.op === 'balken') {
        if (op.text !== undefined) doc.getElementById('layout-balken-text').value = op.text;
        if (op.url !== undefined) doc.getElementById('layout-balken-url').value = op.url;
      }
      if (op.op === 'html_roh') editor.innerHTML = op.wert;
      if (op.op === 'html_laden') win.layoutHtmlLaden(editor, op.wert);
      if (op.op === 'bild_neu') { for (let n = 0; n < (op.anzahl || 1); n++) { doc.getElementById('layout-bild-hinzufuegen').click(); } }
      if (op.op === 'bild_zwangsklick') { const b = doc.getElementById('layout-bild-hinzufuegen'); b.disabled = false; b.click(); }
      if (op.op === 'bild_setzen') {
        const p = platz(op.index);
        if (op.bild_id !== undefined) { const s = p.querySelector('.layout-bild-auswahl'); s.value = String(op.bild_id); s.dispatchEvent(new win.Event('change', {bubbles: true})); }
        if (op.alt !== undefined) p.querySelector('.layout-bild-alt').value = op.alt;
        if (op.unterschrift !== undefined) p.querySelector('.layout-bild-unterschrift').value = op.unterschrift;
        if (op.url !== undefined) p.querySelector('.layout-bild-url').value = op.url;
      }
      if (op.op === 'bild_entfernen') [...platz(op.index).querySelectorAll('button')].find(b => b.textContent.trim() === 'Bild entfernen').click();
      if (op.op === 'auswahl') {
        const ziel = editor.querySelector(op.selektor);
        const r = doc.createRange(); r.setStart(ziel.firstChild || ziel, 0); r.collapse(true);
        const s = doc.getSelection(); s.removeAllRanges(); s.addRange(r);
      }
      if (op.op === 'leiste') await klick(op.knopf, doc.getElementById('layout-leiste'));
      if (op.op === 'link_url') doc.getElementById('layout-link-url').value = op.wert;
      if (op.op === 'vorschau') { await klick('Vorschau aktualisieren'); await sleep(900); }
      if (op.op === 'text_fassung') await klick(op.knopf || 'Text-Fassung anzeigen');
      if (op.op === 'speichern') {
        doc.getElementById('newsletter-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
        await sleep(op.warte || 1500);
      }
      const neu = requests.slice(vor);
      out.schritte.push({op, requests: neu.map(r => `${r.m} ${r.p} ${r.s}`), bodies: neu.filter(r => r.body).map(r => ({m: r.m, p: r.p, s: r.s, body: r.body})), zustand: sicht()});
    }
  }
  if (arg.szenario === 'firmenbegriff') {
    // 0.9.5: sichtbare Begriffe "Firma/Firmen" statt "Mandant/Mandanten" (Liste, Neue Firma, Brotkrumen)
    const sichtbarerText = () => doc.getElementById('main').textContent;
    await klick('Firmen', doc.getElementById('nav'));          // der gemeinsame Vorspann hat die Firma schon geoeffnet: zurueck zur Liste
    out.liste = {titel: doc.querySelector('#main h2') ? doc.querySelector('#main h2').textContent : null, text: sichtbarerText()};
    await klick('Neue Firma', doc.getElementById('nav'));
    out.anlegen = {titel: doc.querySelector('#main h2') ? doc.querySelector('#main h2').textContent : null, knopf: [...doc.querySelectorAll('#main button[type=submit]')].map(b => b.textContent.trim()), text: sichtbarerText()};
    await klick('Firmen', doc.getElementById('nav'));
    await klick(arg.mandant_name);
    out.krumen = doc.querySelector('.brotkrumen') ? doc.querySelector('.brotkrumen').textContent : null;
    out.seite = doc.body.textContent;
  }
  if (arg.szenario === 'navigation095') {
    const krumen = () => doc.querySelector('.brotkrumen').textContent.replace(/\u203A/g, '>');
    const reiter = () => [...doc.querySelectorAll('.reiter-btn')].map(b => b.textContent + (b.classList.contains('aktiv') ? '*' : ''));
    out.start = {krumen: krumen(), reiter: reiter(), unter: [...doc.querySelectorAll('.unter-reiter-btn')].length};
    await klick('Einstellungen', doc.getElementById('main'));
    out.kacheln = {krumen: krumen(), reiter: reiter(), titel: [...doc.querySelectorAll('.kachel strong')].map(e => e.textContent), formular: !!doc.getElementById('details-form')};
    await kachel('Farben');
    out.farben = {krumen: krumen(), reiter: reiter(), sichtbar: [...doc.querySelectorAll('.einst-abschnitt')].filter(d => !d.classList.contains('hidden')).map(d => d.id)};
    await klick('Einstellungen', doc.querySelector('.brotkrumen'));
    await kachel('Bilder');
    out.bilder = {krumen: krumen(), reiter: reiter()};
    await klick('Abonnenten', doc.getElementById('main'));
    out.abo = {krumen: krumen(), reiter: reiter(), unter: [...doc.querySelectorAll('.unter-reiter-btn')].map(b => b.textContent + (b.classList.contains('aktiv') ? '*' : '')), rahmen: !!doc.querySelector('.tabelle-scroll table')};
    await klick('Import', doc.querySelector('.unter-reiter'));
    out.import = {krumen: krumen(), reiter: reiter(), unter: [...doc.querySelectorAll('.unter-reiter-btn')].map(b => b.textContent + (b.classList.contains('aktiv') ? '*' : ''))};
  }
  if (arg.szenario === 'chips') {
    await zuEinst('Rollen & Interessen');
    // 0.9.3: Rollen/Interessen als Chips, CORS im Expertenbereich (Tab Einstellungen ist beim Oeffnen des Mandanten aktiv)
    const sicht = (vor) => ({
      rollen: [...doc.querySelectorAll('#edit-rollen .chip')].map(c => c.firstChild.textContent + '|' + c.querySelector('small').textContent),
      interessen: [...doc.querySelectorAll('#edit-interessen .chip')].map(c => c.firstChild.textContent + '|' + c.querySelector('small').textContent),
      fehler: sichtbarFehler(),
      roh_json: !!doc.querySelector('#edit-rollen textarea, #edit-interessen textarea'),
      experten_sichtbar: doc.getElementById('abschnitt-experten') ? !doc.getElementById('abschnitt-experten').classList.contains('hidden') : null,
      cors_wert: doc.getElementById('edit-cors_ursprunge') ? doc.getElementById('edit-cors_ursprunge').value : null,
      put: (requests.slice(vor).find(r => r.m === 'PUT') || {body: null}).body,
      toast: toastText(),
    });
    out.start = sicht(0);
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      const f = (id) => doc.getElementById(id);
      if (op.op === 'tippen') { f(op.id).value = op.wert; f(op.id).dispatchEvent(new win.Event('input', {bubbles: true})); }
      if (op.op === 'plus') { doc.querySelector('#edit-' + op.liste + ' .chip-neu button').click(); await sleep(200); }
      if (op.op === 'enter') { f(op.id).dispatchEvent(new win.KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true})); await sleep(200); }
      if (op.op === 'entfernen') { doc.querySelector('#edit-' + op.liste + ' .chip button').click(); await sleep(200); }
      if (op.op === 'experten') { await klick('Einstellungen', doc.querySelector('.brotkrumen')); await kachel('Expertenbereich'); }
      if (op.op === 'speichern') { f('details-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true})); await sleep(1200); }
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  if (arg.szenario === 'versandrate') {
    await klick('Versand');
    await sleep(900);
    const sicht = (vor) => {
      const eingabe = doc.getElementById('versandrate-limit');
      const fehler = doc.getElementById('versandrate-fehler');
      const knopf = doc.querySelector('#versandrate-form button[type=submit]');
      return {
        formular: !!doc.getElementById('versandrate-form'),
        ladefehler: doc.getElementById('versandrate-ladefehler') ? doc.getElementById('versandrate-ladefehler').textContent : null,
        label: doc.querySelector('label[for="versandrate-limit"]') ? doc.querySelector('label[for="versandrate-limit"]').textContent : null,
        wert: eingabe ? eingabe.value : null,
        attrs: eingabe ? {typ: eingabe.type, min: eingabe.min, max: eingabe.max, step: eingabe.step} : null,
        hinweis: doc.getElementById('versandrate-hinweis') ? doc.getElementById('versandrate-hinweis').textContent : null,
        knopf: knopf ? {text: knopf.textContent, gesperrt: knopf.disabled} : null,
        feld_fehler: fehler && !fehler.classList.contains('hidden') ? fehler.textContent : null,
        markiert: eingabe ? eingabe.getAttribute('aria-invalid') : null,
        toast: toastText(),
        requests: requests.slice(vor).filter(r => r.p.endsWith('/versand-rate')).map(r => ({m: r.m, s: r.s, body: r.body === undefined ? null : r.body})),
      };
    };
    out.start = sicht(0);
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      const eingabe = doc.getElementById('versandrate-limit');
      if (op.op === 'tippen') { eingabe.value = op.wert; eingabe.dispatchEvent(new win.Event('input', {bubbles: true})); }
      if (op.op === 'speichern') {
        doc.getElementById('versandrate-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
        await sleep(op.warte || 1000);
      }
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  if (arg.szenario === 'echtversand') {
    await klick('Versand');
    await sleep(900);
    const sicht = (vor) => {
      const sw = doc.getElementById('echtversand-schalter');
      const fe = doc.getElementById('echtversand-fehler');
      return {
        box: !!doc.getElementById('echtversand-box'),
        ladefehler: doc.getElementById('echtversand-ladefehler') ? doc.getElementById('echtversand-ladefehler').textContent : null,
        status: doc.getElementById('echtversand-status') ? doc.getElementById('echtversand-status').textContent : null,
        hinweis: doc.getElementById('echtversand-hinweis') ? doc.getElementById('echtversand-hinweis').textContent : null,
        schalter: sw ? {text: sw.textContent, gesperrt: sw.disabled} : null,
        fehler: fe && !fe.classList.contains('hidden') ? fe.textContent : null,
        toast: toastText(),
        alerts: alerts.slice(),
        requests: requests.slice(vor).filter(r => r.p.endsWith('/echtversand')).map(r => ({m: r.m, s: r.s, body: r.body === undefined ? null : r.body})),
      };
    };
    out.start = sicht(0);
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length; alerts.length = 0;
      if (op.op === 'ablehnen') win.__bestaetigen = false;
      if (op.op === 'bestaetigen') win.__bestaetigen = true;
      if (op.op === 'klick') { doc.getElementById('echtversand-schalter').click(); await sleep(op.warte || 900); }
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  if (arg.szenario === 'tagauswahl') {
    await klick('Newsletter');
    await sleep(800);
    const sicht = (vor) => {
      const sichtbarEl = (el) => !!el && !el.classList.contains('hidden');
      const fehlerEl = doc.getElementById('segment-fehler');
      const speichern = doc.querySelector('#newsletter-form button[type=submit]');
      return {
        modi: [...doc.querySelectorAll('input[name="tags_modus"]')].map(r => ({wert: r.value, aktiv: r.checked, text: r.parentElement.textContent.trim()})),
        tags_gruppe_sichtbar: doc.getElementById('segment-tags-gruppe') ? sichtbarEl(doc.getElementById('segment-tags-gruppe')) : null,
        tags: [...doc.querySelectorAll('.segment-tag')].map(c => ({wert: c.value, an: c.checked})),
        segment_fehler: sichtbarEl(fehlerEl) ? fehlerEl.textContent : null,
        speichern_gesperrt: speichern ? speichern.disabled : null,
        anzahl: doc.getElementById('vorschau-anzahl') ? doc.getElementById('vorschau-anzahl').textContent : null,
        toast: toastText(),
        fehler: sichtbarFehler(),
        requests: requests.slice(vor).map(r => ({m: r.m, p: r.p.replace('/api/v1/betreiber', ''), s: r.s, body: r.body === undefined ? null : r.body})),
      };
    };
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      if (op.op === 'neu') { await klick('Neuer Entwurf'); await sleep(600); }
      if (op.op === 'oeffnen') {
        const zeile = [...doc.querySelectorAll('#main tbody tr')].find(tr => tr.textContent.includes(op.betreff));
        if (!zeile) throw new Error('Entwurf nicht in der Liste: ' + op.betreff);
        zeile.click(); await sleep(1200);
      }
      if (op.op === 'fuellen') {
        if (op.betreff !== undefined) doc.getElementById('newsletter-betreff').value = op.betreff;
        if (op.text !== undefined) doc.getElementById('newsletter-text').value = op.text;
      }
      if (op.op === 'modus') {
        const r = [...doc.querySelectorAll('input[name="tags_modus"]')].find(x => x.value === op.wert);
        r.checked = true; r.dispatchEvent(new win.Event('change', {bubbles: true})); await sleep(op.warte || 700);
      }
      if (op.op === 'tags') {
        for (const c of doc.querySelectorAll('.segment-tag')) {
          const soll = op.liste.includes(c.value);
          if (c.checked !== soll) { c.checked = soll; c.dispatchEvent(new win.Event('change', {bubbles: true})); await sleep(op.warte || 700); }
        }
      }
      if (op.op === 'speichern') {
        doc.getElementById('newsletter-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
        await sleep(1500);
      }
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  if (arg.szenario === 'layout2') {
    await klick('Newsletter');
    await sleep(800);
    win.__cmds = [];
    doc.execCommand = (name, ui, wert) => { win.__cmds.push([name, wert === undefined ? null : wert]); return true; };
    const sichtbarEl = (el) => !!el && !el.classList.contains('hidden');
    const block = (seite, i) => doc.querySelectorAll(`#spalte-${seite} .layout-block`)[i];
    const stand = (huelle) => huelle ? huelle.querySelector('.layout-farbe-stand').textContent.trim() : null;
    const blockSicht = (b) => {
      const typ = b.dataset.typ;
      const o = {typ, titel: b.querySelector('.layout-block-titel').textContent, hoch_gesperrt: b.querySelector('.layout-block-hoch').disabled, runter_gesperrt: b.querySelector('.layout-block-runter').disabled};
      if (typ === 'text') {
        o.text_html = b.querySelector('.layout-block-text').innerHTML;
        o.ausrichtung = b.querySelector('.layout-block-ausrichtung').value;
        o.farbe = stand(b.querySelector('.layout-block-farbe'));
        o.leiste = [...b.querySelectorAll('.layout-leiste button')].map(x => x.textContent.trim());
      } else {
        o.bild_id = b.querySelector('.layout-bild-auswahl').value;
        o.alt = b.querySelector('.layout-bild-alt').value;
        o.alt_platzhalter = b.querySelector('.layout-bild-alt').placeholder;
        o.unterschrift = b.querySelector('.layout-bild-unterschrift').value;
        o.farbe = stand(b.querySelector('.layout-bild-farbe'));
        o.url = b.querySelector('.layout-bild-url').value;
      }
      return o;
    };
    const sicht = () => {
      const rahmen = doc.getElementById('layout-vorschau-frame');
      const link = doc.getElementById('ansicht-link');
      const wurzel = doc.getElementById('layout-gruppe');
      const spalte = (seite) => doc.getElementById('spalte-' + seite);
      return {
        version: wurzel ? (wurzel.dataset.version || null) : null,
        teilung: doc.getElementById('layout-teilung') ? doc.getElementById('layout-teilung').value : null,
        spalten_klasse: doc.querySelector('#layout-gruppe .layout-spalten') ? doc.querySelector('#layout-gruppe .layout-spalten').className : null,
        hinweis_v1: doc.querySelector('.layout-hinweis-v1') ? doc.querySelector('.layout-hinweis-v1').textContent : null,
        format: [...doc.querySelectorAll('input[name="format"]')].map(r => ({wert: r.value, aktiv: r.checked, gesperrt: r.disabled})),
        text_gruppe_sichtbar: sichtbarEl(doc.getElementById('text-gruppe')),
        layout_sichtbar: !!wurzel && sichtbarEl(doc.getElementById('layout-host')),
        balken: wurzel && wurzel.dataset.version === '2' ? {text: doc.getElementById('layout-balken-text').value, url: doc.getElementById('layout-balken-url').value, farbe: stand(doc.querySelector('.layout-balken-farbe'))} : null,
        spalten: Object.fromEntries(['links', 'rechts'].map(s => [s, spalte(s) ? [...spalte(s).querySelectorAll('.layout-block')].map(blockSicht) : null])),
        spalten_titel: ['links', 'rechts'].map(s => spalte(s) ? spalte(s).querySelector('h4').textContent : null),
        spalten_zaehler: Object.fromEntries(['links', 'rechts'].map(s => [s, spalte(s) ? spalte(s).querySelector('.layout-spalte-zaehler').textContent : null])),
        add: Object.fromEntries(['links', 'rechts'].map(s => [s, spalte(s) ? {text: spalte(s).querySelector('.layout-add-text').textContent, text_gesperrt: spalte(s).querySelector('.layout-add-text').disabled, bild: spalte(s).querySelector('.layout-add-bild').textContent, bild_gesperrt: spalte(s).querySelector('.layout-add-bild').disabled} : null])),
        bilder_zaehler: doc.getElementById('layout-bilder-zaehler') ? doc.getElementById('layout-bilder-zaehler').textContent : null,
        feld_fehler: Object.fromEntries([...doc.querySelectorAll('#layout-gruppe [data-feld]')].filter(d => !d.classList.contains('hidden')).map(d => [d.dataset.feld, d.textContent])),
        markiert: doc.querySelectorAll('#layout-gruppe [aria-invalid]').length,
        fehler: sichtbarFehler(),
        vorschau: {
          rahmen: !!rahmen, sandbox: rahmen ? rahmen.getAttribute('sandbox') : null, hat_allow: rahmen ? rahmen.hasAttribute('allow') : null,
          srcdoc: rahmen ? rahmen.getAttribute('srcdoc') : null,
          warnungen: [...doc.querySelectorAll('#layout-vorschau-warnungen li')].map(li => li.textContent),
          text_knopf: sichtbarEl(doc.getElementById('layout-vorschau-text-btn')),
          text_sichtbar: doc.getElementById('layout-vorschau-text') ? sichtbarEl(doc.getElementById('layout-vorschau-text')) : null,
          text: doc.getElementById('layout-vorschau-text') ? doc.getElementById('layout-vorschau-text').textContent : null,
          fehler: sichtbarEl(doc.getElementById('layout-vorschau-fehler')) ? doc.getElementById('layout-vorschau-fehler').textContent : null,
        },
        ansicht: link ? {href: link.getAttribute('href'), target: link.getAttribute('target'), rel: link.getAttribute('rel')} : null,
        speichern_gesperrt: doc.querySelector('#newsletter-form button[type=submit]') ? doc.querySelector('#newsletter-form button[type=submit]').disabled : null,
        liste: [...doc.querySelectorAll('#main tbody tr')].map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent.trim())),
        befehle: win.__cmds.slice(),
        betreff: doc.getElementById('newsletter-betreff') ? doc.getElementById('newsletter-betreff').value : null,
        toast: toastText(),
      };
    };
    const farbe = (huelle, wert) => {
      if (wert === null) { [...huelle.querySelectorAll('button')].find(b => b.textContent.trim() === 'Standardfarbe').click(); return; }
      const e = huelle.querySelector('.layout-farbe-eingabe');
      e.value = wert; e.dispatchEvent(new win.Event('input', {bubbles: true}));
    };
    out.start = sicht();
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      if (op.op === 'neu') { await klick('Neuer Entwurf'); await sleep(600); }
      if (op.op === 'oeffnen') {
        const zeile = [...doc.querySelectorAll('#main tbody tr')].find(tr => tr.textContent.includes(op.betreff));
        if (!zeile) throw new Error('Entwurf nicht in der Liste: ' + op.betreff);
        zeile.click(); await sleep(1300);
      }
      if (op.op === 'format') {
        const r = [...doc.querySelectorAll('input[name="format"]')].find(x => x.value === op.wert);
        r.checked = true; r.dispatchEvent(new win.Event('change', {bubbles: true})); await sleep(900);
      }
      if (op.op === 'betreff') doc.getElementById('newsletter-betreff').value = op.wert;
      if (op.op === 'teilung') { const t = doc.getElementById('layout-teilung'); t.value = op.wert; t.dispatchEvent(new win.Event('change', {bubbles: true})); }
      if (op.op === 'balken') {
        if (op.text !== undefined) doc.getElementById('layout-balken-text').value = op.text;
        if (op.url !== undefined) doc.getElementById('layout-balken-url').value = op.url;
        if (op.farbe !== undefined) farbe(doc.querySelector('.layout-balken-farbe'), op.farbe);
      }
      if (op.op === 'add') {
        for (let n = 0; n < (op.anzahl || 1); n++) doc.querySelector(`#spalte-${op.spalte} .layout-add-${op.typ}`).click();
      }
      if (op.op === 'add_erzwungen') { const b = doc.querySelector(`#spalte-${op.spalte} .layout-add-${op.typ}`); b.disabled = false; b.click(); }
      if (op.op === 'text') {
        const b = block(op.spalte, op.index);
        const editor = b.querySelector('.layout-block-text');
        if (op.html !== undefined) editor.innerHTML = op.html;
        if (op.laden !== undefined) win.layoutHtmlLaden(editor, op.laden, true);
        if (op.ausrichtung !== undefined) { const s = b.querySelector('.layout-block-ausrichtung'); s.value = op.ausrichtung; s.dispatchEvent(new win.Event('change', {bubbles: true})); }
        if (op.farbe !== undefined) farbe(b.querySelector('.layout-block-farbe'), op.farbe);
      }
      if (op.op === 'bild') {
        const b = block(op.spalte, op.index);
        if (op.bild_id !== undefined) { const s = b.querySelector('.layout-bild-auswahl'); s.value = String(op.bild_id); s.dispatchEvent(new win.Event('change', {bubbles: true})); }
        if (op.alt !== undefined) b.querySelector('.layout-bild-alt').value = op.alt;
        if (op.unterschrift !== undefined) b.querySelector('.layout-bild-unterschrift').value = op.unterschrift;
        if (op.url !== undefined) b.querySelector('.layout-bild-url').value = op.url;
        if (op.farbe !== undefined) farbe(b.querySelector('.layout-bild-farbe'), op.farbe);
      }
      if (op.op === 'hoch') block(op.spalte, op.index).querySelector('.layout-block-hoch').click();
      if (op.op === 'runter') block(op.spalte, op.index).querySelector('.layout-block-runter').click();
      if (op.op === 'loeschen') block(op.spalte, op.index).querySelector('.layout-block-loeschen').click();
      if (op.op === 'auswahl') {
        const b = block(op.spalte, op.index);
        const ziel = b.querySelector('.layout-block-text ' + (op.selektor || ''));
        const r = doc.createRange();
        if (op.ganz) r.selectNodeContents(ziel); else { r.setStart(ziel.firstChild || ziel, 0); r.collapse(true); }
        const s = doc.getSelection(); s.removeAllRanges(); s.addRange(r);
      }
      if (op.op === 'leiste') {
        const b = block(op.spalte, op.index);
        [...b.querySelectorAll('.layout-leiste button')].find(x => x.textContent.trim() === op.knopf).click();
      }
      if (op.op === 'link_url') block(op.spalte, op.index).querySelector('.layout-link-url').value = op.wert;
      if (op.op === 'markierungsfarbe') block(op.spalte, op.index).querySelector('.layout-markierung-farbe').value = op.wert;
      if (op.op === 'vorschau') { await klick('Vorschau aktualisieren'); await sleep(900); }
      if (op.op === 'text_fassung') await klick(op.knopf || 'Text-Fassung anzeigen');
      if (op.op === 'speichern') {
        doc.getElementById('newsletter-form').dispatchEvent(new win.Event('submit', {bubbles: true, cancelable: true}));
        await sleep(op.warte || 1500);
      }
      const neu = requests.slice(vor);
      out.schritte.push({op, requests: neu.map(r => `${r.m} ${r.p} ${r.s}`), bodies: neu.filter(r => r.body).map(r => ({m: r.m, p: r.p, s: r.s, body: r.body})), zustand: sicht()});
    }
  }
  if (arg.szenario === 'tagsaendern') {
    await klick('Abonnenten');
    await sleep(900);
    const zeilenEls = () => [...doc.querySelectorAll('#main tbody tr:not(.abo-tags-zeile)')];
    const zeileVon = (email) => zeilenEls().find(tr => tr.children[1] && tr.children[1].textContent === email);
    const sicht = (vor) => {
      const alle = doc.getElementById('abo-alle');
      const fehler = doc.getElementById('tags-fehler');
      const panel = doc.querySelector('.abo-tags-zeile');
      const panelZeile = panel ? panel.previousElementSibling : null;
      return {
        zeilen: zeilenEls().map(tr => {
          const box = tr.querySelector('.abo-zeile-auswahl');
          const b = tr.querySelector('.abo-tags-bearbeiten');
          return {email: tr.children[1].textContent, status: tr.children[2].textContent, tags: tr.children[5].textContent, box: box ? {an: box.checked, gesperrt: box.disabled} : null, bearbeiten_gesperrt: b ? b.disabled : null};
        }),
        alle: alle ? {an: alle.checked, teils: alle.indeterminate, gesperrt: alle.disabled} : null,
        zaehler: doc.getElementById('abo-auswahl-zaehler') ? doc.getElementById('abo-auswahl-zaehler').textContent : null,
        eingabe: doc.getElementById('tags-eingabe') ? doc.getElementById('tags-eingabe').value : null,
        knoepfe: {hinzufuegen_gesperrt: doc.getElementById('tags-hinzufuegen') ? doc.getElementById('tags-hinzufuegen').disabled : null, entfernen_gesperrt: doc.getElementById('tags-entfernen') ? doc.getElementById('tags-entfernen').disabled : null},
        fehler: fehler && !fehler.classList.contains('hidden') ? fehler.textContent : null,
        markiert: doc.getElementById('tags-eingabe') ? doc.getElementById('tags-eingabe').getAttribute('aria-invalid') : null,
        vorschlaege: [...doc.querySelectorAll('#tags-vorschlaege option')].map(o => o.value),
        panel: panel ? {
          fuer: panelZeile.children[1].textContent,
          chips: [...panel.querySelectorAll('.abo-tag-name')].map(c => c.textContent),
          fehler: (panel.querySelector('.abo-tags-fehler') && !panel.querySelector('.abo-tags-fehler').classList.contains('hidden')) ? panel.querySelector('.abo-tags-fehler').textContent : null,
          hinzufuegen_gesperrt: panel.querySelector('.abo-tag-hinzufuegen').disabled,
        } : null,
        toast: toastText(),
        requests: requests.slice(vor).map(r => ({m: r.m, p: r.p.replace('/api/v1/betreiber', ''), s: r.s, body: r.body === undefined ? null : r.body})),
      };
    };
    out.start = sicht(0);
    out.schritte = [];
    for (const op of arg.ops || []) {
      const vor = requests.length;
      if (op.op === 'waehle') {
        for (const email of op.emails) {
          const box = zeileVon(email).querySelector('.abo-zeile-auswahl');
          box.checked = !box.disabled ? (op.an !== false) : box.checked;
          box.dispatchEvent(new win.Event('change', {bubbles: true}));
        }
      }
      if (op.op === 'erzwinge') {                       // gesperrte Zeile trotzdem anklicken (Prüfung, dass sie nicht zählt)
        const box = zeileVon(op.email).querySelector('.abo-zeile-auswahl');
        box.click();
      }
      if (op.op === 'alle') { const a = doc.getElementById('abo-alle'); a.checked = op.an !== false; a.dispatchEvent(new win.Event('change', {bubbles: true})); }
      if (op.op === 'tag') { const e = doc.getElementById('tags-eingabe'); e.value = op.wert; e.dispatchEvent(new win.Event('input', {bubbles: true})); }
      if (op.op === 'hinzufuegen') { const b = doc.getElementById('tags-hinzufuegen'); if (op.erzwingen) b.disabled = false; b.click(); await sleep(op.warte || 1100); }
      if (op.op === 'entfernen') { const b = doc.getElementById('tags-entfernen'); if (op.erzwingen) b.disabled = false; b.click(); await sleep(op.warte || 1100); }
      if (op.op === 'bearbeiten') { zeileVon(op.email).querySelector('.abo-tags-bearbeiten').click(); await sleep(300); }
      if (op.op === 'chip_entfernen') {
        const chip = [...doc.querySelectorAll('.abo-tags-zeile .abo-tag-chip')].find(c => c.querySelector('.abo-tag-name').textContent === op.tag);
        chip.querySelector('.abo-tag-entfernen').click(); await sleep(1100);
      }
      if (op.op === 'zeile_tag') { const e = doc.querySelector('.abo-tags-zeile .abo-tag-eingabe'); e.value = op.wert; e.dispatchEvent(new win.Event('input', {bubbles: true})); }
      if (op.op === 'zeile_hinzufuegen') { const b = doc.querySelector('.abo-tags-zeile .abo-tag-hinzufuegen'); if (op.erzwingen) b.disabled = false; b.click(); await sleep(1100); }
      out.schritte.push({op, zustand: sicht(vor)});
    }
  }
  out.toast = toastText();
  out.fehler_js = fehler.slice(0, 5);
  return out;
}
(async () => {
  let out;
  try { out = await main(); out.ok = true; } catch (e) { out = {ok: false, fehler: String(e.message || e)}; }
  console.log('RESULT ' + JSON.stringify(out));
  process.exit(0);
})();
