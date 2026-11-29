"""v0.9.6 (catrin #20772): Logo groß und zentriert im Mail-Kopf und in der Browser-Ansicht, Größe je Firma (klein/mittel/gross, Standard gross)."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import layout
import mandanten
import newsletter
from test_v080 import Basis080, bild, text, v2
from test_etappe1 import png


class TestLogoBreite(Basis080):
    def logo_html(self, m, breite=None):
        if breite is not None:
            mandanten.aendern(m["id"], design={"logo_breite": breite})
            m = mandanten.lesen(m["id"])
        return layout.kopf_html(m)

    def mit_logo(self, breite_px=1200):
        import bilder
        m, ids = self.vorbereiten()
        b = bilder.speichern(m, png(groesse=(breite_px, 300)), "Logo gross")["id"]
        mandanten.aendern(m["id"], design={"logo_bild_id": b})
        return mandanten.lesen(m["id"])

    def test_standard_ist_gross_und_zentriert(self):
        m = self.mit_logo()
        self.assertEqual(m["design"]["logo_breite"], "gross")
        h = layout.kopf_html(m)
        self.assertIn('width="600"', h)
        self.assertIn("max-width:600px", h)
        self.assertIn("margin:0 auto", h)
        self.assertIn('align="center"', h)
        self.assertNotIn("max-height:48px", h)
        self.assertNotIn("max-width:240px", h)

    def test_stufen_klein_mittel_gross(self):
        m = self.mit_logo()
        for stufe, px in (("klein", 200), ("mittel", 400), ("gross", 600)):
            h = self.logo_html(m, stufe)
            self.assertIn('width="%d"' % px, h, stufe)
            self.assertIn("max-width:%dpx" % px, h, stufe)

    def test_nie_ueber_die_originalgroesse_hinaus(self):
        m = self.mit_logo(breite_px=300)
        h = self.logo_html(m, "gross")
        self.assertIn('width="300"', h)
        self.assertIn("max-width:300px", h)

    def test_fremde_logo_adresse_hat_hoechstbreite_ohne_aufblasen(self):
        m, ids = self.vorbereiten()
        mandanten.aendern(m["id"], design={"logo_url": "https://beispiel.test/logo.png", "logo_breite": "mittel"})
        h = layout.kopf_html(mandanten.lesen(m["id"]))
        self.assertIn("max-width:400px", h)
        self.assertIn("width:auto", h)
        self.assertNotRegex(h, r' width="\d+"')

    def test_ungueltige_stufe_wird_abgelehnt(self):
        m, ids = self.vorbereiten()
        for roh in ("riesig", "", None, 600):
            with self.assertRaises(mandanten.Ungueltig, msg=repr(roh)):
                mandanten.aendern(m["id"], design={"logo_breite": roh})

    def test_gilt_fuer_mail_und_browser_ansicht_und_stapelt_auf_dem_handy(self):
        m = self.mit_logo()
        sauber, _ = layout.pruefen(m, v2([text("<p>x</p>")]))
        mail = layout.html_rendern(m, "B", sauber, "https://x.test/e", "https://x.test/a")
        ansicht = layout.html_rendern(m, "B", sauber, None, None, breite=layout.ANSICHT_BREITE_PX)
        for h in (mail, ansicht):
            self.assertIn("max-width:600px", h)
            self.assertIn('class="kopf-logo"', h)
        self.assertIn(".kopf-logo{max-width:100%!important}", mail)                      # auf dem Handy volle Kartenbreite statt starrer 600 px

    def test_bestehende_firma_ohne_feld_bekommt_gross(self):
        m, ids = self.vorbereiten()
        import db, json
        with db.verbindung() as c:
            z = c.execute("SELECT design FROM mandant WHERE id=?", (m["id"],)).fetchone()
            d = json.loads(z["design"] or "{}")
            d.pop("logo_breite", None)
            c.execute("UPDATE mandant SET design=? WHERE id=?", (json.dumps(d), m["id"]))
        self.assertEqual(mandanten.lesen(m["id"])["design"]["logo_breite"], "gross")


if __name__ == "__main__":
    unittest.main()
