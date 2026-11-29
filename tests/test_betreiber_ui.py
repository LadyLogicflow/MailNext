"""Betreiber-Oberfläche: statische Auslieferung unter /betreiber (nur flache Dateinamen, strenge Kopfzeilen)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import betreiber_ui
from app import create_app


class UiTests(unittest.TestCase):
    def setUp(self):
        self.verz = tempfile.TemporaryDirectory()
        self.c = create_app(os.path.join(self.verz.name, "t.db")).test_client()

    def tearDown(self):
        self.verz.cleanup()

    def test_startseite_und_kopfzeilen(self):
        r = self.c.get("/betreiber")                                                   # ohne Schrägstrich würden die relativen CSS/JS-Adressen ins Leere zeigen: Umleitung
        self.assertEqual((r.status_code, r.headers["Location"]), (308, "/betreiber/"))
        for pfad in ("/betreiber/", "/betreiber/index.html"):
            r = self.c.get(pfad)
            self.assertEqual(r.status_code, 200, pfad)
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
            self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
            self.assertEqual(r.headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(r.headers["Cache-Control"], "no-store")
            self.assertIn("noindex", r.headers["X-Robots-Tag"])

    def test_pfadtricks_und_fremde_dateien_404(self):
        for pfad in ("/betreiber/..%2Fapp.py", "/betreiber/../app.py", "/betreiber/%2e%2e/app.py", "/betreiber/app.py", "/betreiber/.env",
                     "/betreiber/nichtda.js", "/betreiber/a/b.js", "/betreiber/index.html%00.js"):
            self.assertIn(self.c.get(pfad).status_code, (404, 308, 400), pfad)
        self.assertEqual(self.c.get("/betreiber/app.py").status_code, 404)

    # ----- Kopfzeile mit BSt-Next-Logo (Weby e6b6ea5) -----

    def _html(self):
        return self.c.get("/betreiber/").get_data(as_text=True)

    def test_kopfzeile_titel_logo_und_keine_inline_stile(self):
        import re
        html = self._html()
        self.assertIn("<title>MailNext</title>", html)                              # ohne \"Betreiber\"
        self.assertNotIn("Betreiber", re.search(r"<title>(.*?)</title>", html, re.S).group(1))
        # Stylebook v1.1 (0.9.0): Produktname dominant als Wortmarke Mail + Next (Lime) + Chevron, die Dachmarke BSt Next klein daneben; Titel/aria-label bleiben Klartext
        self.assertRegex(html, r'<h1 class="produktname" aria-label="MailNext"><span class="pn-kern">Mail</span><span class="pn-next">Next</span><svg class="pn-chevron"')
        self.assertIn('<img src="bstnext-logo-white.svg" alt="BSt Next" class="header-logo">', html)
        self.assertLess(html.index('class="produktname"'), html.index('class="header-logo"'))        # der Produktname steht vor der Dachmarke
        # strenge CSP (style-src 'self', script-src 'self'): keine Inline-Stile, -Skripte oder -Ereignisse
        self.assertNotRegex(html, r"(?i)<style|\sstyle\s*=|<script(?![^>]*\ssrc=)|\son[a-z]+\s*=|javascript:")

    def test_alle_dateien_der_seite_sind_lokal_und_vorhanden(self):
        import re
        from urllib.parse import urlsplit
        html = self._html()
        verweise = re.findall(r'(?:href|src)="([^"]+)"', html)
        self.assertTrue(verweise)
        for v in verweise:
            teile = urlsplit(v)
            self.assertEqual((teile.scheme, teile.netloc), ("", ""), "nur lokale Dateien: " + v)
            self.assertFalse(v.startswith("/"), v)                                      # relativ unter /betreiber/
            self.assertEqual(self.c.get("/betreiber/" + v).status_code, 200, v)

    # ----- 0.9.0: Gestaltung nach BSt Next Stylebook v1.1 -----

    PALETTE = {"0b2545", "15355f", "1e4a8a", "e8f0f8", "a3e635", "6abf1e", "4d7c0f", "ecfccb", "f8fafc", "15191f", "4b5563",     # Stylebook: Navy, Lime, Paper, Ink
               "d4dfec", "aebfd3",                                                                                           # Linien (Navy-Familie)
               "b42318", "fff"}                                                                                               # Fehlerzustand und Weiss

    def test_schriften_werden_selbst_ausgeliefert_und_sind_eingebunden(self):
        import re
        css = self.c.get("/betreiber/betreiber.css").get_data(as_text=True)
        urls = re.findall(r"url\('([^']+)'\)", css)
        self.assertEqual(sorted(urls), ["ArchivoBlack.woff2", "Inter.woff2", "JetBrainsMono.woff2"])
        for u in urls:
            r = self.c.get("/betreiber/" + u)
            self.assertEqual(r.status_code, 200, u)
            self.assertEqual(r.get_data()[:4], b"wOF2", u)                                  # echte woff2-Datei
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])      # Schrift nur von uns (keine externe Quelle)
        for familie in ("Archivo Black", "Inter", "JetBrains Mono"):
            self.assertIn("font-family: '%s'" % familie, css)
        self.assertNotRegex(css, r"(?i)url\(\s*['\"]?(https?:)?//")                         # nirgends ein externer Schriftendienst
        self.assertEqual(self.c.get("/betreiber/LIZENZ-Schriften-OFL.txt").status_code, 404)  # die Lizenzdatei liegt im Repository, wird aber nicht ausgeliefert

    def test_css_benutzt_nur_stylebook_farben(self):
        import re
        css = self.c.get("/betreiber/betreiber.css").get_data(as_text=True)
        farben = {f.lower().lstrip("#") for f in re.findall(r"#([0-9a-fA-F]{3,6})\b", css)}
        self.assertFalse(farben - self.PALETTE, "Farben ausserhalb der Stylebook-Palette: %s" % sorted(farben - self.PALETTE))
        for pflicht in ("0b2545", "a3e635", "4d7c0f", "f8fafc"):                          # Navy 900, Lime 300, Lime 600, Paper kommen vor
            self.assertIn(pflicht, farben)

    def test_skript_enthaelt_keine_alten_grautoene(self):
        import re
        js = self.c.get("/betreiber/betreiber.js").get_data(as_text=True)
        for alt in ("#6b7280", "#9ca3af", "#f9fafb", "#f0f9ff", "#d1fae5", "#065f46", "#fef3c7", "#92400e", "#059669"):
            self.assertNotIn(alt, js, alt)

    def test_logo_wird_als_svg_ausgeliefert_und_ist_inaktiv(self):
        import re
        r = self.c.get("/betreiber/bstnext-logo-white.svg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["Content-Type"].split(";")[0], "image/svg+xml")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("img-src 'self'", r.headers["Content-Security-Policy"])
        svg = r.get_data(as_text=True)
        self.assertTrue(svg.lstrip().startswith("<svg"))
        self.assertNotRegex(svg, r"(?i)<script|\son[a-z]+\s*=|javascript:|<foreignObject|<use\b|<image\b|<style|@import")
        self.assertEqual(re.findall(r'(?i)(?:href|src)\s*=\s*"https?:[^"]*"|url\(\s*["\']?https?:', svg), [])      # keine externen Verweise
        import hashlib
        self.assertTrue(hashlib.md5(r.get_data()).hexdigest().startswith("33e9e6d674e3"))                      # unverändert das gültige Logo (Prüfsumme von Docky)

    # ----- Farbfelder und Aktiv-Haken (Weby 6db452f, catrin #18720 Safari) -----

    def test_css_farbfeld_und_haken_haben_eigene_regeln(self):
        """Die allgemeine Eingabefeld-Regel (volle Breite, Innenabstand) machte im Safari aus dem Farbfeld eine leere Fläche und aus dem Haken ein breites Feld."""
        import re
        css = self.c.get("/betreiber/betreiber.css").get_data(as_text=True)
        farbe = re.search(r'\.form-group input\[type="color"\]\s*\{([^}]*)\}', css)
        self.assertIsNotNone(farbe)
        self.assertRegex(farbe.group(1), r"width:\s*4rem")
        self.assertRegex(farbe.group(1), r"padding:\s*0\b")
        haken = re.search(r'\.form-group\.checkbox-inline input\[type="checkbox"\]\s*\{([^}]*)\}', css)
        self.assertIsNotNone(haken)
        self.assertRegex(haken.group(1), r"width:\s*auto")

    def test_js_fuellt_farbfelder_haken_und_hex_text(self):
        js = self.c.get("/betreiber/betreiber.js").get_data(as_text=True)
        self.assertIn("input.value = m.design[f] || '#000000';", js)
        self.assertIn("hexDisplay.textContent = m.design[f] || '#000000';", js)
        self.assertIn("hexDisplay.textContent = input.value;", js)                           # live
        self.assertIn("aktivCheckbox.checked = m.aktiv;", js)
        self.assertIn("aktivGroup.className = 'form-group checkbox-inline feld-unten';", js)
        self.assertIn("farbe_primaer: 'Primärfarbe'", js)
        self.assertIn("hint.textContent = '#rrggbb';", js)

    def test_dateinamen_regel(self):
        for gut in ("index.html", "app.js", "stil.css", "logo.svg"):
            self.assertTrue(betreiber_ui.DATEINAME.match(gut), gut)
        for schlecht in ("../x.js", "a/b.js", ".versteckt.js", "x.py", "x.html.py", "x" * 70 + ".js"):
            self.assertFalse(betreiber_ui.DATEINAME.match(schlecht), schlecht)

    def test_api_bleibt_geschuetzt(self):
        self.assertEqual(self.c.get("/api/v1/betreiber/mandanten").status_code, 401)


class TestOberflaecheStatisch(unittest.TestCase):
    """Wächter über ui/betreiber/betreiber.js (ersetzt keine Prüfung im Browser, siehe tools/ui_pruefung)."""

    def quelle(self):
        pfad = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "betreiber", "betreiber.js")
        with open(pfad, encoding="utf-8") as f:
            return f.read()

    def test_keine_unscharfe_knopfsuche(self):
        """document.querySelector('.btn-secondary') greift den ersten beliebigen Knopf der Seite, nicht den gemeinten."""
        q = self.quelle()
        for muster in ("querySelector('.btn-secondary')", "querySelector('.btn-primary')", 'querySelector(".btn-secondary")', 'querySelector("button")', "querySelector('button')"):
            self.assertNotIn(muster, q, muster)

    def test_rollen_und_interessen_werden_als_wert_und_bezeichnung_benutzt(self):
        q = self.quelle()
        for muster in ("checkbox.value = rolle;", "checkbox.value = interesse;", "option.value = rolle;", "' ' + rolle)", "' ' + interesse)"):
            self.assertNotIn(muster, q, muster)

    def test_keine_inline_stile_als_attribut_und_kein_eval(self):
        q = self.quelle()
        for muster in ("setAttribute('style'", 'setAttribute("style"', "style=\"", "cssText", "eval(", "new Function("):
            self.assertNotIn(muster, q, muster)

    def test_formulare_nutzen_das_zweispalten_raster(self):
        """v0.9.1 (catrin #20700): Einstellungen und Import zweispaltig, Versand mit zwei Teilkarten, KI als Kachelzeile."""
        q = self.quelle()
        for muster in ("form.className = 'form-spalten'", "d.className = 'form-spalten einst-abschnitt'", "'feld-voll", "feld-unten", "zwei-panels", "teilkarte", "form-spalten-innen", "info-raster", "einw-zeile"):
            self.assertIn(muster, q, muster)
        self.assertGreaterEqual(q.count("form.className = 'form-spalten'") + q.count("className = 'form-spalten einst-abschnitt'"), 2)  # Einstellungsseiten und Import

    def test_css_raster_ist_mobil_einspaltig(self):
        pfad = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "betreiber", "betreiber.css")
        with open(pfad, encoding="utf-8") as f:
            css = f.read()
        self.assertIn("repeat(2, minmax(0, 1fr))", css)
        mobil = css[css.index("@media (max-width: 900px)"):]
        for klasse in (".form-spalten", ".einw-zeile", ".zwei-panels", ".form-spalten-innen", ".info-raster"):
            self.assertIn(klasse, mobil, klasse)
        self.assertIn("grid-column: 1 / -1", css)  # Abschnittsueberschriften und lange Felder ueber die volle Breite


    def test_geplanter_versand_ist_in_der_oberflaeche(self):
        """v0.9.2 (catrin #20702): Zeitpunkt in der Freigabe, Spalte Geplant ab, Stoppen des geplanten Versands."""
        q = self.quelle()
        for muster in ("type = 'datetime-local'", "geplant_ab", "'Geplant ab'", "Geplanten Versand stoppen", "Zu bestimmtem Zeitpunkt", "Sofort nach Freigabe", "Europe/Berlin"):
            self.assertIn(muster, q, muster)

    def test_rollen_und_interessen_sind_chips_cors_ist_expertenfeld(self):
        """v0.9.3 (catrin #20721): keine rohen JSON-Textareas fuer Rollen/Interessen; CORS (ab 0.9.5) nur im Expertenbereich der Einstellungen."""
        q = self.quelle()
        for muster in ("function chipListe(", "chipListe({id: 'rollen'", "chipListe({id: 'interessen'", "Expertenbereich", "experten-bereich"):
            self.assertIn(muster, q, muster)
        for veraltet in ("'Rollen (JSON)'", "'Interessen (JSON)'", "Rollen, Interessen, CORS"):
            self.assertNotIn(veraltet, q, veraltet)

    def test_keine_sichtbaren_mandant_begriffe_in_der_oberflaeche(self):
        """v0.9.5 (catrin #20742): in der Betreiber-Oberflaeche heisst es Firma/Firmen. Bezeichner und Schnittstellenpfade (mandanten/, mandant_id) bleiben."""
        import re
        q = self.quelle()
        sichtbar = []
        for m in re.finditer(r"'([^'\n]*)'|\"([^\"\n]*)\"|`([^`\n]*)`", q):
            s = m.group(1) or m.group(2) or m.group(3) or ""
            if "andant" in s and not re.search(r"[/_$]|^[a-z]", s):
                sichtbar.append(s)
        self.assertEqual(sichtbar, [])
        for neu in ("'Firmen'", "'Neue Firma'", "'Firma anlegen'", "Neue Firma anlegen", "Firma erfolgreich angelegt", "für diese Firma aktivieren"):
            self.assertIn(neu, q, neu)
        pfad = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "betreiber", "index.html")
        with open(pfad, encoding="utf-8") as f:
            self.assertNotIn("andant", f.read())

    def test_spaltenbreite_im_layout_editor(self):
        """v0.9.4 (catrin #20731/#20735): Auswahl Spaltenbreite 50:50 / 2:1 / 1:2, Standard 2:1 auch fuer Entwuerfe ohne Angabe."""
        q = self.quelle()
        for muster in ("'layout-teilung'", "teilung: teilungWahl.value", "(daten && daten.teilung) || '2:1'", "layout-spalten"):
            self.assertIn(muster, q, muster)

    def test_chevron_ist_ein_svg_in_x_hoehe_und_die_logo_groesse_ist_waehlbar(self):
        """v0.9.6 (catrin #20772/#20776): Chevron der Wortmarke = SVG-Polyline mit drei Punkten (kein Textzeichen), Hoehe = Versalhoehe (0,69 em, catrin #20799); Logo-Groesse im Formular."""
        import re
        basis = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "betreiber")
        with open(os.path.join(basis, "index.html"), encoding="utf-8") as f:
            kopf = f.read()
        m = re.search(r'<h1 class="produktname"[^>]*>(.*?)</h1>', kopf, re.S)
        self.assertIsNotNone(m)
        wortmarke = m.group(1)
        self.assertIn('<svg class="pn-chevron"', wortmarke)
        punkte = [tuple(float(w) for w in p.split(",")) for p in re.search(r'<polyline points="([^"]+)"', wortmarke).group(1).split()]
        self.assertEqual(len(punkte), 3)                                                                     # drei Punkte in Keilform
        self.assertEqual(punkte[0][0], punkte[2][0])                                                         # gleichschenklig: beide Enden auf gleicher Hoehe der Linie
        self.assertAlmostEqual(punkte[1][1], (punkte[0][1] + punkte[2][1]) / 2, places=2)                    # Spitze mittig
        self.assertAlmostEqual(punkte[0][1], 7.35)                                                           # oben und unten bleibt die halbe Strichstaerke bis zum Rand von 0 bis 69
        self.assertAlmostEqual(punkte[2][1], 69 - 7.35)
        self.assertNotIn("&gt;", wortmarke)
        self.assertNotRegex(re.sub(r"<[^>]+>", "", wortmarke), r"[>\u203a]")                                     # kein Textzeichen
        with open(os.path.join(basis, "betreiber.css"), encoding="utf-8") as f:
            css = f.read()
        regel = css[css.index(".produktname .pn-chevron {"):]
        regel = regel[:regel.index("}")]
        self.assertIn("height: 0.69em", regel)
        self.assertIn("var(--lime-300)", regel)
        q = self.quelle()
        for muster in ("edit-logo_breite", "logo_breite: document.getElementById('edit-logo_breite').value", "Logo-Größe im Newsletter"):
            self.assertIn(muster, q, muster)

    def test_reiter_kacheln_und_anzeigenamen(self):
        """v0.9.5 (catrin #20744/#20746): Reiter Newsletter | Abonnenten | Versand | Einstellungen, Kacheln als Startseite der Einstellungen, grosse Anzeigenamen."""
        q = self.quelle()
        for muster in ("{id: 'newsletter', label: 'Newsletter'}, {id: 'abonnenten', label: 'Abonnenten'}, {id: 'versand', label: 'Versand'}, {id: 'details', label: 'Einstellungen'}",
                       "function renderEinstellungenKacheln(", "unter-reiter", "tabelle-scroll", "const ANZEIGE", "anzeige(e.status)", "'Abonnenten (alle)'"):
            self.assertIn(muster, q, muster)
        for titel in ("Allgemein", "Farben", "Absender", "Links", "Einwilligungstext", "Bilder", "KI", "Rollen & Interessen", "Expertenbereich"):
            self.assertIn("titel: '%s'" % titel, q, titel)
        self.assertNotIn("'abonnenten (alle)'", q)


if __name__ == "__main__":
    unittest.main()
