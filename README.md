# MailNext

Eigener Dienst für Einwilligungen (Double-Opt-in) und Newsletter-Versand von BST Next, für **beliebig viele Mandanten** (Kundinnen/Kunden).
Domain: mailnext.bst-next.de. Betreiber melden sich über das Portal-Cookie an (Prüfung bei SortNext).

## Stand
- Meilenstein 0 (Gerüst): `/health`, `/api/version`, verschlüsselte Einstellungen, Audit-Tabelle, Betreiber-Prüfung.
- Meilenstein A (0.1.0): Mandanten, Anmelden, Bestätigen, Abmelden, Präferenzen.
- **Meilenstein B (0.2.0): Newsletter schreiben, Testmail, Freigabe, Versand mit Limit, Protokoll.** Echtversand bleibt je Mandant gesperrt, bis ein Betreiber ihn ausdrücklich freigibt.

## Mandanten
Jeder Mandant hat eine Kennung (`slug`) und trennt alles strikt: eigenes Design (Farben, Schrift, Logo, Absender, Firmenangaben, Impressum/Datenschutz,
Rollen- und Interessenlisten, erlaubte Website-Ursprünge), eigene Einwilligungstexte (mit Version und SHA-256), eigene Kontakte, eigene Zugangsdaten.
Dieselbe E-Mail-Adresse hat in zwei Mandanten verschiedene Pseudonyme (HMAC), Tokens gelten nur im eigenen Mandanten.

## Öffentliche Schnittstelle (Kennung im Pfad)
- `GET  /api/<slug>/newsletter/formular` → Name, Einwilligungsversion und -text, Rollen, Interessen.
- `POST /api/<slug>/newsletter/anmelden` `{email, rolle?, interessen?, einwilligungs_version}` → immer `200 {"status":"ok"}` bei gültiger Form (kein Abfragen von Adressen); 400 nur `json_ungueltig | feld_ungueltig | version_unbekannt`.
- `GET /<slug>/newsletter/bestaetigen/<token>` (Seite mit Knopf, ändert nichts), `POST` bestätigt; JSON: `POST /api/<slug>/newsletter/bestaetigen {token}` (200 / 400 / 410).
- `GET /<slug>/newsletter/einstellungen?t=<persönliches Token>`: Seite zum Ändern von Rolle/Interessen und Abmelden. JSON: `GET|POST /api/<slug>/newsletter/praeferenzen`, `POST /api/<slug>/newsletter/abmelden {t}`.
- `POST /<slug>/newsletter/abmelden-one-click/<token>` (RFC 8058); alle anderen Methoden 405.
- Abmelden ersetzt den Eintrag durch den Minimaldatensatz (HMAC der Adresse, Zeitpunkt Anmeldung, Zeitpunkt Abmeldung).

## Betreiber-Schnittstelle (`/api/v1/betreiber`, Portal-Cookie, jeder Aufruf im Audit-Log)
`GET|POST /mandanten`, `GET|PUT /mandanten/<id>`, `POST /mandanten/<id>/einwilligungen`, `PUT /mandanten/<id>/versand`, `GET /mandanten/<id>/abonnenten`.
Geheimnisse (SMTP-Passwort) werden nie zurückgegeben, nur ob sie gesetzt sind.

## Import von Bestandsadressen (ab 0.3.0)
Für Adressen, die schon eine Einwilligung gegeben haben (z. B. Export aus Mailchimp). Nur Betreiber, Einwilligungen müssen vorliegen (der Betreiber bestätigt das bei jedem echten Import, es steht im Audit).
`POST /api/v1/betreiber/mandanten/<id>/abonnenten/import`, JSON: `daten` (Text der CSV-Datei oder eine Adresse je Zeile; höchstens 3 MB und 20 000 Zeilen), `quelle` (Pflicht, 1–100 Zeichen), `nur_pruefen` (true = nur zählen, nichts speichern), `einwilligung_bestaetigt` (Pflicht beim echten Import), optional `rolle` und `interessen` (Werte aus dem Mandanten, gelten für den ganzen Lauf; unbekannte Werte → 400).
Gelesen werden nur die Spalten E-Mail (am Kopf erkannt: Email Address, E-Mail-Adresse, E-Mail, Email, Mail; ohne Kopf die erste Spalte), Status und Tags. Trennzeichen, BOM, Anführungszeichen und Zeilenenden werden erkannt; Namen und alle anderen Spalten werden nie gelesen oder gespeichert. Nur Zeilen mit leerem Status oder `subscribed`/`abonniert` werden übernommen (unsubscribed, cleaned, non-subscribed, pending usw. nicht).
Importierte Adressen sind sofort bestätigt (kein Double-Opt-in, keine Mail), mit Herkunft `import`, Datum und Quelle, und haben wie alle persönliche Abmelde-Links. Abgemeldete, unzustellbare und unbestätigte Adressen werden NIE verändert (insbesondere nie wieder aktiviert). Bekannte bestätigte Adressen werden nicht doppelt angelegt: Interessen und Tags werden vereinigt, die Rolle nur gesetzt, wenn noch keine da ist (sonst `rolle_konflikt`).
Tags (Mailchimp-Spalte `TAGS`): freie Schlagwörter je Abonnent (höchstens 20, je höchstens 40 Zeichen, Komma, Semikolon oder | als Trenner, Groß-/Kleinschreibung egal), in der Abonnentenliste sichtbar.
Antwort: `{nur_pruefen, zeilen, neu, dublette, ungueltig, uebersprungen: {abgemeldet, unzustellbar, unbestaetigt, status}, uebersprungen_gesamt, zusammengefuehrt, rolle_konflikt, tags: {verschiedene, haeufigste: [{tag, anzahl}], verworfen}, kennzahlen}`. Fehler: 400 `daten_fehlen`, `spalte_nicht_gefunden`, `zu_viele_zeilen`, `einwilligung_nicht_bestaetigt`, `eingabe_ungueltig`; 413 `zu_gross`. Audit: nur Anzahlen und Quelle, nie Adressen. Auf dem Pi: `python manage.py import <slug> <datei.csv> "<Quelle>" [nur-pruefen] [einwilligung-liegt-vor] [rolle=<Wert>] [interessen=<Wert,Wert>]` (ohne `einwilligung-liegt-vor` nur Prüfung).
**Versand nach Tags.** Die Zielgruppe eines Newsletters (`segment`) kennt neben `rollen` und `interessen` jetzt `tags` (Liste vorhandener Tags des Mandanten, höchstens 20) und `tags_modus` (`oder` = Standard, `und`, ab 0.7.0 `ausser` = alle OHNE einen der gewählten Tags, `tags` Pflicht, und `ohne_tags` = nur Abonnentinnen ohne jeden Tag, `tags` dabei nicht angeben). Innerhalb einer Auswahl gilt ODER (bei `tags` wählbar UND), zwischen Rolle, Interessen und Tags UND; nur bestätigte Abonnentinnen, nie Abgemeldete, Unzustellbare oder Unbestätigte. `GET /api/v1/betreiber/mandanten/<id>/abonnenten/tags` liefert die vorhandenen Tags mit Anzahl (nur bestätigte, keine Adressen); `POST …/abonnenten/vorschau {"segment": {…}}` die Zahl der Empfänger für ein Segment, ohne Entwurf.

## Bilder und Logo (ab 0.6.0)
`POST/GET /api/v1/betreiber/mandanten/<id>/bilder`, `DELETE .../bilder/<bild_id>`. Upload als multipart (`file`, `alt` Pflicht 1-150 Zeichen): nur jpg/png/webp (am Inhalt erkannt),
bis 5 MB und 25 Megapixel, Neu-Kodierung ohne EXIF/GPS/Farbprofil, höchstens 1600 px, keine animierten Bilder. Ablage unter `/data/bilder/<mandant_id>/<Zufallstoken>.<Endung>`
(Pillow, in Docker fertige Wheels). Öffentlich nur lesend: `GET /<slug>/bild/<token>.<endung>` (fester Content-Type, `nosniff`, auch auf dem öffentlichen Port), alles andere ist 404.
`design.logo_bild_id` (Bild des Mandanten oder null) hat Vorrang vor `design.logo_url` im Mail-Kopf; `design.balken_farbe` (#rrggbb, leer = Primärfarbe) ist für das Layout der folgenden Etappen vorbereitet.
Ein als Logo benutztes Bild lässt sich nicht löschen (409). Das Audit-Log enthält nur Mandant, Bild-Nummer und Größe.

## Layout-Newsletter (ab 0.6.1)
Entwürfe haben `format` (`text` wie bisher oder `layout`). Ein Layout-Entwurf trägt statt `text` die Blöcke `blocks`: `{"version":1, "balken":{"text","url"}, "text_html", "bilder":[{"bild_id","alt","bildunterschrift","url"}]}`
(Balken 0-60 Zeichen, Link optional und nur https; 0 bis 6 Bilder des Mandanten, Alt-Text Pflicht 1-150, Unterschrift 0-200; `text_html` höchstens 20 000 Zeichen).
`text_html` wird serverseitig bereinigt (`textformat.py`): erlaubt sind p, br, strong/b, em/i, h2, h3, ul, ol, li und a (https oder mailto); Zentrierung als `data-ausrichtung="zentriert"`;
alles andere (Skripte, Stile, Klassen, Handler, Bilder im Text, Kommentare) fällt weg. Die Antwort liefert die BEREINIGTE Fassung. Der Klartext-Teil der Mail wird abgeleitet.
Die Mail (`layout.py`) ist ein Tabellen-Layout mit 600 px: Kopf mit Logo, Balken, zwei Spalten (Text links, Bilder rechts mit Unterschrift), Fuß mit Abmeldelink; auf schmalen Bildschirmen stapeln die Spalten,
Dunkelmodus per color-scheme. Der Inhalts-Hash der Freigabe bindet die Blöcke und Bild-Nummern ein (Textentwürfe behalten ihren bisherigen Hash). Bilder, die ein Entwurf nutzt, lassen sich nicht löschen (409).
Fehlercodes mit `feld`: blocks_ungueltig, bild_unbekannt, zu_viele_bilder, alt_fehlt, url_ungueltig, format_passt_nicht, format_ungueltig.

## Layout-Newsletter Version 2 (ab 0.8.0)
`blocks` mit `version: 2`: `{balken: {text ≤60, url|null, farbe "#rrggbb"|null}, spalten: {links: [Block…], rechts: [Block…]}}` (beide Listen Pflicht, mindestens ein Block gesamt). Textblock
`{typ: "text", text_html, ausrichtung: "links"|"blocksatz"|"zentriert", farbe: "#rrggbb"|null}`, Bildblock `{typ: "bild", bild_id, alt (leer = aus dem Bild), bildunterschrift ≤200,
bildunterschrift_farbe, url (https)}`; frei gemischt, Reihenfolge je Spalte = Listenreihenfolge. Grenzen: 20 Blöcke je Spalte, 12 Bilder, 60 000 Zeichen Text gesamt (20 000 je Block).
Farben nur als exakter Hex-Wert (sonst 400 `farbe_ungueltig`), im Text per `<span data-farbe="#rrggbb">`; Stile entstehen nur beim Rendern, nie aus Client-Angaben. Fehlercodes:
`blocks_ungueltig`, `zu_viele_bloecke`, `zu_viele_bilder`, `bild_unbekannt`, `alt_fehlt`, `url_ungueltig`, `farbe_ungueltig`, `ausrichtung_ungueltig`, `block_typ_ungueltig` mit `feld`
(z. B. `spalten.links[0].farbe`). Die Vorschau liefert zusätzlich Kontrasthinweise (`warnungen`, Verhältnis unter 4,5 : 1, nur Hinweis). Darstellung: zwei gleich breite Spalten
(600 px), mobil untereinander (links, dann rechts), leere Spalte = volle Breite; Klartext: Balken, linke Spalte, rechte Spalte. Version 1 bleibt unverändert.

## Vorschau und "Im Browser ansehen" (ab 0.6.2)
`POST /api/v1/betreiber/mandanten/<id>/entwuerfe/vorschau` mit `{betreff?, blocks}` liefert `{html, text, warnungen, blocks}`: das echte Mail-HTML (dieselbe Funktion wie Testmail und Versand) und den
Klartext-Teil; es wird nichts gespeichert oder gesendet. Die Oberfläche zeigt `html` in einem iframe mit leerem `sandbox` (kein Skript). Warnungen (Texte): kein Logo, fehlende Firmenangaben/Impressum, Basis-Adresse nicht https,
Bilder zusammen über 1,5 MB, kein Balken. Jeder Layout-Entwurf hat `ansicht_url` (`/<slug>/newsletter/ansicht/<kennung>`, Kennung zufällig, bleibt beim Ändern gleich): öffentlich, dauerhaft erreichbar, für alle gleich
(ohne persönliche Links, ohne Skripte, ohne Tracking, `noindex`, CSP ohne Skripte). Die Mail enthält oben "Im Browser ansehen" und im Text-Teil dieselbe Adresse.

## KI-Textverbesserung (ab 0.4.0)
Auf Klick (nie automatisch) macht Claude (Anthropic, Modell `claude-sonnet-5-5`) einen **Vorschlag** für Betreff und Text eines Newsletter-Entwurfs. Der Vorschlag wird nirgends gespeichert; der Betreiber übernimmt ihn per Klick und speichert den Entwurf wie gewohnt.
Datenschutz: Je Mandant nur nach Aktivierung (Standard **aus**, Antwort sonst `409 funktion_nicht_aktiv`). An den Dienst gehen ausschließlich Betreff, Text, eine optionale kurze Anweisung und eine feste Systemanweisung, nie Adressen, Abonnentendaten, Mandanten-Kennung oder Betreibername. Text und Antwort stehen nie in Logs oder im Audit (nur Zeitpunkt, Mandant, Zeichenzahlen). Hinweistext für die Oberfläche: `GET /api/v1/betreiber/mandanten/<id>/ki` → `hinweis` (Wortlaut von Irony).
Zugang: Der Schlüssel liegt verschlüsselt in den Einstellungen (wie die SMTP-Passwörter), nur schreibbar: `PUT /api/v1/betreiber/ki {"schluessel": "..."}` (Antwort nur `{schluessel_gesetzt: true}`), `GET …/ki` → nur `{schluessel_gesetzt, modell}`, `DELETE …/ki`; auf dem Pi `python manage.py ki-schluessel` (Eingabe am Terminal ohne Anzeige) und `ki-schluessel-loeschen`.
Schalter: `PUT /api/v1/betreiber/mandanten/<id>/ki {"aktiv": true|false}`, `GET` liefert `{aktiv, schluessel_gesetzt, hinweis, modell, limit_je_stunde, limit_je_tag}`; auf dem Pi `manage.py ki-aktiv <slug> ja|nein`.
Aufruf: `POST /api/v1/betreiber/mandanten/<id>/entwuerfe/text-verbessern {"betreff": "..." (optional, höchstens 150 Zeichen, eine Zeile), "text": "..." (1–8000 Zeichen), "anweisung": "..." (optional, höchstens 300 Zeichen)}` → `{"vorschlag": {"betreff": "..."|null, "text": "..."}}`. Fehler (immer ohne Inhalte): `409 funktion_nicht_aktiv`, `503 kein_ki_zugang`, `504 zeitueberschreitung` (nach 60 s), `502 ki_fehler | ki_zugang_ungueltig | ki_antwort_unbrauchbar` (u. a. abgeschnittene oder leere Antwort), `429 limit_erreicht`, `400` bei ungültiger Eingabe. Limit: 20 Aufrufe je Betreiber und Stunde, 100 je Tag insgesamt (auch gescheiterte zählen); die Kosten je Aufruf sind durch `max_tokens` (8192) begrenzt.
Rechtlich offen (catrin/Irony): Vertragslage mit Anthropic und 14 Tage Ankündigungsfrist; bis dahin bleibt der Schalter aus.

## Newsletter (je Mandant, Betreiber-Schnittstelle `/api/v1/betreiber/mandanten/<id>/…`)
- `entwuerfe` (GET, POST `{betreff, text, ziel: testliste|abonnenten, segment: {rollen, interessen}}`), `entwuerfe/<eid>` (GET, PUT nur im Status entwurf).
- Archiv und Kopie (ab 0.8.4, catrin #20682): `entwuerfe?archiv=1` (GET) liefert nur die archivierten Entwürfe, ohne den Parameter stehen sie nicht in der Liste. `entwuerfe/<eid>/archivieren` (POST, nimmt einen Entwurf aus der Liste, löscht nichts; im Status freigegeben/sendet 409 `versand_laeuft`; zweimal ist harmlos), `…/wiederherstellen` (POST), `…/kopieren` (POST, 201 `{id, content_hash}`: neuer Entwurf mit Betreff, Text bzw. Blöcken, Ziel und Segment des Originals; Status entwurf, ohne Testmail, Freigabe, Versandliste; bei Layout eigene Ansichts-Adresse; Original unverändert).
- Begriff „Firma“ statt „Mandant“ (ab 0.9.5, catrin #20742): in der Betreiber-Oberfläche und in allen Meldungen, die dort erscheinen (Reiter „Firmen“ / „Neue Firma“, Brotkrumen, Knöpfe, Hinweise, Fehlertexte). Bezeichner bleiben unverändert (Tabelle `mandant`, `mandant_id`, API-Pfade `/mandanten/…`, JSON-Schlüssel), ebenso die Kommandozeile `manage.py`.
- Logo-Größe und Chevron (ab 0.9.6, catrin #20772/#20776): Das Firmenlogo steht groß und zentriert im Mail-Kopf und in der Browser-Ansicht; Design-Feld `logo_breite` (`klein` 200 / `mittel` 400 / `gross` 600 px, Standard `gross`, einstellbar unter Einstellungen › Allgemein), nie über die Kartenbreite und nie über das Originalbild hinaus. Das Chevron der Wortmarke „MailNext›“ im Betreiber-Kopf ist eine SVG-Polyline mit drei Punkten (kein Textzeichen), Höhe ab 0.9.7 (catrin #20799) = Versalhöhe der Wortmarke (Archivo Black 0,69 em, Oberkante des „t“-Stamms bis Grundlinie), gleichschenklig, Spitze mittig (in 0.9.6 war es die x-Höhe 0,53 em).
- Umstrukturierung der Betreiber-Oberfläche (ab 0.9.5, catrin #20744/#20746/#20748/#20750): Reiter **Newsletter | Abonnenten | Versand | Einstellungen**; Import ist Unterpunkt von Abonnenten (Liste | Import), Bilder und KI liegen unter Einstellungen. Einstellungen beginnen mit einer Kachel-Startseite (Allgemein, Farben, Absender, Links, Einwilligungstext, Bilder, KI, Rollen & Interessen, Expertenbereich); jede Kachel öffnet eine eigene Seite, Brotkrumen „Firmen › Name › Einstellungen › Farben“. Die Abonnenten-Tabelle bleibt im Rahmen der Karte (Scroll-Container, lange Werte brechen um). Anzeigewerte groß geschrieben (Abonnenten, Testliste, Entwurf, Freigegeben …), die gespeicherten Werte bleiben unverändert. Layout-Newsletter: bei 2:1 und 1:2 ist die schmale Spalte eine feste 150-px-Zelle (Bild klein und zentriert), der Text füllt den Rest; „50:50“ bleibt symmetrisch. In der Mail `<table>` mit `width="150"` für die schmale Zelle, die andere ohne Breitenangabe.
- Spaltenbreite im Layout-Newsletter (ab 0.9.4, catrin #20731/#20735): Blockschema v2 mit optionalem `teilung` (`50:50`, `2:1` = links 2/3 und rechts 1/3, `1:2`); in der Mail als `<table>` mit `width="66%"`/`"34%"` (Outlook-fest), Bildbreiten passen sich an. Ohne Angabe gilt 2:1, auch für bereits gespeicherte, freigegebene und versendete Entwürfe (kein Eingriff in die Datenbank: der Standard gilt beim Lesen und Rendern; `content_hash` und `testmail_hash` bleiben gültig, weil „keine Angabe“ und „2:1“ denselben Hash ergeben). Die öffentliche Browser-Ansicht (`/<slug>/newsletter/ansicht/<kennung>`) ist jetzt 1040 px breit statt 600 px; die Mail selbst bleibt 600 px.
- Einstellungen vereinfacht (ab 0.9.3, catrin #20721): Rollen und Interessen als Chips (Anzeige + Wert, Enter oder „+“ fügt hinzu, „×“ entfernt; Backend-Format `[{wert,label}]` unverändert), CORS-Ursprünge nur noch hinter „Expertenfelder anzeigen“ (Wert bleibt beim Speichern erhalten).
- Geplanter Versand (ab 0.9.2, catrin #20702): Freigabe mit optionalem `geplant_ab` (ISO-Zeitpunkt; ohne Zeitzone gilt Europe/Berlin, gespeichert als UTC in `entwurf.geplant_ab`, NULL = sofort). Mindestens 5 Minuten voraus, höchstens 90 Tage. Die Empfängerliste wird bei der Freigabe festgeschrieben, der Versandlauf nimmt Zeilen erst ab dem Zeitpunkt auf `sending`. Stoppen geht auch vor dem Start. Oberfläche: Panel „Versand starten“ (Sofort / Zu bestimmtem Zeitpunkt), Spalte „Geplant ab“, „Geplanten Versand stoppen".
- Betreiber-Formulare mehrspaltig (ab 0.9.1, catrin #20700): Einstellungen und Import in zwei Spalten ab 900 px (Paare Name/E-Mail, Impressum/Datenschutz, Logo-URL/Basis-URL, Logo/Schrift), Abschnittsüberschriften und lange Textfelder über die volle Breite, Versand mit zwei Teilkarten nebeneinander, KI-Status als Kachelzeile; auf schmalen Bildschirmen eine Spalte.
- Echtversand-Schalter (ab 0.10.1, catrin #21350): Im Reiter Versand jeder Firma zeigt die Karte „Echtversand“ den Stand (Standard: gesperrt) und gibt ihn mit Bestätigungsdialog frei oder sperrt ihn wieder (GET/PUT `/mandanten/<id>/echtversand`); fehlende Pflichtangaben im Design werden als Hinweis genannt.
- Betreiber-Oberfläche (ab 0.9.0, catrin #20695): Gestaltung nach BSt Next Stylebook v1.1 (Navy 900 trägt, Lime als einziger Akzent, Paper-Grund, Archivo Black / Inter / JetBrains Mono, selbst ausgeliefert unter `ui/betreiber/*.woff2`, Lizenztexte in `ui/betreiber/LIZENZ-Schriften-OFL.txt`, nicht ausgeliefert). Bedienung: Reiter nach Arbeitsablauf, Pfad Mandanten > Name, Entwurfsliste und Testliste als getrennte Karten, erklärender Leerzustand, Rückfrage beim Löschen einer Testadresse, feste Aktionsleiste langer Formulare, schmale Bildschirme. Bildschirmfotos in echtem Chromium: `PLAYWRIGHT_BROWSERS_PATH=… python tools/ui_pruefung/bildschirmfotos.py <Ordner> [Präfix]` (braucht `playwright==1.64.0`; nicht Teil des Gates).
- `entwuerfe/<eid>/testmail` (POST `{an?}`: ohne `an` an ALLE Adressen der Testliste, `an` (Text oder Liste) nur als Teilmenge der Testliste; leere Testliste = 400 `testliste_leer`; Antwort `{status (gesendet|teilweise), content_hash, gesendet, fehler, ergebnisse:[{adresse, ergebnis (gesendet|datei|fehler), grund?}]}`), `…/empfaengervorschau` (nur Zahl), `…/freigeben` (POST `{content_hash, bestaetigt: true}`),
  `…/stoppen`, `…/status`, `…/protokoll` und `…/protokoll.csv` (Adressen, wird protokolliert; CSV mit Formelschutz).
- `testliste` (GET, PUT, höchstens 50), `echtversand` (GET, PUT `{freigegeben: bool}`, Standard false).
- Regeln: Freigabe nur mit Testmail zum aktuellen Stand (SHA-256 über Betreff, Text, Ziel, Segment); Empfängerliste wird bei der Freigabe festgeschrieben (nur bestätigte Adressen);
  Echtversand (`ziel: abonnenten`) nur nach Freigabe des Mandanten, auch der Versandlauf prüft das nochmals; Abmeldestatus wird vor jedem Senden erneut geprüft.
- Versandlauf: jede Minute im Hintergrund (`MAILNEXT_VERSAND_JOB=0` schaltet ihn ab), je Mandant standardmäßig 100 Mails je Stunde (einstellbar 1 bis 600, `PUT …/versand-rate` oder `manage.py versand-rate`), je Lauf mindestens 5 und bei höherem Limit entsprechend mehr, höchstens einmal je Person und Entwurf.
  Vorübergehende Fehler: bis zu 3 Versuche im Abstand von 5 Minuten, dann `fehlgeschlagen`. Harte Ablehnung: Adresse wird `unzustellbar`. Hängt eine Zeile über 10 Minuten in `sending`, wird sie `unklar` und nie automatisch wiederholt.
- Jede Mail: Text und HTML im Mandantendesign, persönlicher Einstellungs- und Abmeldelink, `List-Unsubscribe` mit One-Click, kein Tracking.

## Versand
Standard je Mandant: `aus` (es geht keine Mail hinaus). `datei`: Mails landen als .eml unter `<Daten>/ausgang/<slug>/` (Test auf dem Pi, 7 Tage). `smtp`: über das SMTP-Konto des Mandanten. `graph` (ab 0.10.0): über Microsoft Graph (HTTPS, Anwendungsberechtigung Mail.Send, Client-Credentials); je Firma Tenant-ID, Client-ID, Client-Zugangsschlüssel (verschlüsselt, nie angezeigt) und Postfach; die Mail geht als vollständige MIME-Nachricht, damit List-Unsubscribe und One-Click erhalten bleiben (das JSON-Format von Graph erlaubt nur x-Kopfzeilen). Das Token liegt nur im Arbeitsspeicher (Erneuerung 5 Minuten vor Ablauf, einmaliger Neuversuch bei 401); Fehler nur als `GraphToken<Status>[:<Code>]` bzw. `GraphHTTP<Status>[:<Code>]`, nie Adresse, Servertext, Token oder Schlüssel. „Verbindung prüfen“ (Oberfläche oder `python manage.py graph-pruefen <slug>`) holt ein Token und prüft die Rolle Mail.Send, ohne Mail. Einrichtung im Azure-Portal: docs/azure-graph-einrichtung.md.

## Kommandozeile (Einrichtung und Tests)
`python manage.py` – Mandant anlegen, Design ändern, Einwilligungstext anlegen, Versandmodus aus/datei, Liste, Abonnenten, Import (siehe Kopf der Datei). Ab 0.5.0 auch der Versand:
`smtp` (Konto je Mandant, Passwort am Terminal ohne Anzeige), `echtversand ja|nein`, `versand-rate`, `entwurf` (aus einer Datei), `testmail`, `freigeben` (mit Empfängerzahl als Bestätigung).
Sie rufen dieselben Funktionen wie die Betreiber-Schnittstelle auf (gleiche Prüfungen, kein Parallelcode) und schreiben ins Audit-Log (Akteur `manage`).

## Betreiber-Anmeldung und Pi-Testinstanz (ab 0.5.0)
- `MAILNEXT_BETREIBER_AUTH`: `portal` (Standard: Portal-Cookie, unverändert) oder `offen` (nur Pi im Heimnetz: Betreiber-Oberfläche und -Schnittstelle ohne Anmeldung). Jeder andere Wert gilt als `portal`.
  Im Offen-Modus wird ein Betreiberaufruf nur beantwortet, wenn die Verbindung direkt von einer Loopback-/privaten Adresse kommt, kein Proxy-Kopf vorhanden ist, der Host-Kopf `MAILNEXT_PI_ADRESSE` oder localhost ist und ändernde Aufrufe mit Origin-Kopf vom selben Host stammen; sonst 403. Start-Warnung im Log, `/health` zeigt `betreiber_offen`.
  `MAILNEXT_BETREIBER_OFFEN_EMAIL`: Akteur im Audit (seit 0.6.3 nicht mehr Empfänger der Testmail: die geht immer an die Testliste).
- `MAILNEXT_OEFFENTLICHER_PORT` (z. B. `8001`): Auf diesem Port beantwortet die App nur die öffentlichen Newsletter-Seiten, alles andere 404. Entschieden wird am Port der Verbindung (nicht am Host-Kopf). Das Image lauscht auf 8000 (alles) und 8001; ein Tunnel/Reverse Proxy darf nur auf 8001 zeigen. Ohne die Variable gibt es keine Trennung (Produktion unverändert).
- Freigabe an Abonnenten verlangt ab 0.5.0 `impressum_url`, `datenschutz_url`, `firmenangaben` und `absender_adresse` im Design, sonst 409 `pflichtangaben_fehlen` (Feldnamen, keine Werte). Freigaben an die Testliste sind ausgenommen.
- Versandrate je Mandant: `GET`/`PUT /api/v1/betreiber/mandanten/<id>/versand-rate {"limit_pro_stunde": 1..600}` (Standard 100).
- Anleitung für den Pi einschließlich Tunnel und Checkliste Echtversand: `PI-TESTINSTANZ.md`.

## Konfiguration
- `MAILNEXT_HAUPTSCHLUESSEL` (geheim, mind. 32 Zeichen, kein Standardwert): Ohne ihn startet der Dienst,
  meldet aber unter `/health` HTTP 503 mit `hauptschluessel_fehlt`; öffentliche Aufrufe antworten 503 `nicht_bereit`. Es wird nie ein Ersatzschlüssel erzeugt.
- `SORTNEXT_BASE_URL` (Standard `https://sortnext.bst-next.de`), `MAILNEXT_DATEN` (Standard `/data`),
  `MAILNEXT_BASIS_URL` (Standard `https://mailnext.bst-next.de`, für Links in Mails; je Mandant überschreibbar),
  `MAILNEXT_PROXIES` (Anzahl vorgeschalteter Proxys für `X-Forwarded-For`, Standard 1), `MAILNEXT_BETREIBER_AUTH`, `MAILNEXT_BETREIBER_OFFEN_EMAIL`, `MAILNEXT_PI_ADRESSE`, `MAILNEXT_OEFFENTLICHER_PORT` (siehe oben).
- Alles Weitere (Mail-Konten, Mandanten) liegt in der Datenbank, Zugangsdaten verschlüsselt.

## Betrieb
Testinstanz auf dem Pi (ohne Coolify): `docker-compose.pi.yaml`, Anleitung in `PI-TESTINSTANZ.md`.
Produktion: `docker-compose.coolify.yaml` (Volume `mailnext-data` → `/data`, Port 8000, Healthcheck `/health`).
Deploy per Git-Tag, `main` bleibt auslieferbar. SQLite-Datei: `/data/mailnext.db` (Sicherung nötig).

## Tests
`python3 -m unittest discover -s tests`
