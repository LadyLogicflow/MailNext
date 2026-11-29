"""v0.9.4 (catrin #20731): Aufteilung der zwei Spalten (50:50, 2:1, 1:2) in Mail und Browser-Ansicht, breitere öffentliche Ansicht. Nur erfundene Adressen."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import layout
import newsletter
from test_v080 import Basis080, bild, text, v2


def mit_teilung(teilung, links, rechts):
    b = v2(links, rechts)
    if teilung is not None:
        b["teilung"] = teilung
    return b


class TestTeilung(Basis080):
    """0.9.4 (Aufteilung) und 0.9.5 (catrin #20748/#20750): bei 2:1 und 1:2 ist die schmale Spalte eine feste 150-px-Zelle mit kleinem, zentriertem Bild, der Text fließt."""

    SCHMAL_RECHTS = '<td class="sp" width="150" valign="top" style="padding:0">'

    def test_ohne_teilung_gilt_2_zu_1_und_50_50_bleibt_waehlbar(self):
        m, ids = self.vorbereiten()
        sauber, _ = layout.pruefen(m, v2([text()], [bild(ids[0])]))
        self.assertEqual(sauber["teilung"], "2:1")
        h = self.html(m, v2([text()], [bild(ids[0])]))
        self.assertIn(self.SCHMAL_RECHTS, h)
        self.assertNotIn('width="50%"', h)
        h = self.html(m, mit_teilung("50:50", [text()], [bild(ids[0])]))
        self.assertEqual(h.count('width="50%"'), 2)
        self.assertNotIn('width="150"', h)

    def test_text_links_fliesst_bild_rechts_ist_klein_und_zentriert(self):
        m, ids = self.vorbereiten()
        h = self.html(m, mit_teilung("2:1", [text("<p>TEXT</p>")], [bild(ids[0], bildunterschrift="Unter")]))
        self.assertIn('<td class="sp" valign="top" style="padding:0 12px 0 0">', h)               # Text links: keine Breitenangabe, nimmt den Rest
        self.assertLess(h.index('class="sp" valign="top"'), h.index(self.SCHMAL_RECHTS))
        self.assertIn("max-width:150px", h)                                                       # Bild hoechstens 150 px
        self.assertRegex(h, r'<td align="center" style="padding:0 0 18px"><img [^>]*margin:0 auto;')
        self.assertIn("text-align:center", h)                                                     # Bildunterschrift zentriert
        self.assertNotIn('width="66%"', h)
        self.assertNotIn('width="34%"', h)

    def test_umgekehrt_bild_links_klein_text_rechts_fliesst(self):
        m, ids = self.vorbereiten()
        h = self.html(m, mit_teilung("1:2", [bild(ids[0])], [text("<p>TEXT</p>")]))
        self.assertLess(h.index('<td class="sp" width="150" valign="top"'), h.index('<td class="sp" valign="top" style="padding:0 0 0 12px">'))
        self.assertIn("max-width:150px", h)

    def test_bild_in_der_breiten_spalte_wird_so_breit_wie_der_rest(self):
        m, ids = self.vorbereiten()
        h = self.html(m, mit_teilung("2:1", [bild(ids[0])], [text("<p>TEXT</p>")]))
        self.assertIn("max-width:390px", h)                                                       # 552 - 150 - 12
        self.assertNotIn("max-width:150px", h)

    def test_eine_spalte_belegt_ignoriert_die_teilung(self):
        m, ids = self.vorbereiten()
        h = self.html(m, mit_teilung("2:1", [], [text("<p>Nur rechts</p>"), bild(ids[0])]))
        self.assertEqual(h.count('class="sp"'), 1)
        self.assertIn('width="100%" valign="top"', h)
        self.assertNotIn('width="150"', h)
        self.assertIn("max-width:552px", h)

    def test_ungueltige_teilung_ist_ein_400er_fehler(self):
        m, ids = self.vorbereiten()
        for roh in ("3:1", "", 2, None, "50/50"):
            b = v2([text()], [])
            b["teilung"] = roh
            code, feld = self.fehler(m, b)
            self.assertEqual((code, feld), ("teilung_ungueltig", "teilung"), roh)

    def test_die_mail_bleibt_600_breit_die_oeffentliche_ansicht_wird_breiter(self):
        m, ids = self.vorbereiten()
        sauber, _ = layout.pruefen(m, mit_teilung("2:1", [bild(ids[0])], [bild(ids[0])]))
        mail = layout.html_rendern(m, "B", sauber, "https://x.test/e", "https://x.test/a")
        self.assertIn('width="600"', mail)
        self.assertIn("max-width:600px", mail)
        self.assertNotIn("1040", mail)
        self.assertIn("max-width:390px", mail)
        breit = layout.html_rendern(m, "B", sauber, None, None, breite=layout.ANSICHT_BREITE_PX)
        self.assertIn('width="1040"', breit)
        self.assertIn("max-width:1040px", breit)
        self.assertIn("max-width:830px", breit)                                                   # 1040 - 48 - 150 - 12: der Text bekommt den Platz
        self.assertIn("max-width:150px", breit)                                                   # das kleine Bild bleibt klein
        self.assertGreaterEqual(layout.ANSICHT_BREITE_PX, 1024)
        self.assertLessEqual(layout.ANSICHT_BREITE_PX, 1100)

    def test_gespeicherter_entwurf_in_der_browser_ansicht_ist_breit(self):
        m, ids = self.vorbereiten()
        e = newsletter.anlegen(m, "Titel", None, "testliste", {}, format="layout", blocks=mit_teilung("2:1", [text("<p>TEXT</p>")], [bild(ids[0])]))
        kennung = newsletter._ansicht_kennung(newsletter._zeile(m["id"], e["id"]))
        h = newsletter.ansicht_html(m["slug"], kennung)
        self.assertIn('width="1040"', h)
        self.assertIn(self.SCHMAL_RECHTS, h)


class TestRueckwirkendBestehendeEntwuerfe(Basis080):
    """catrin #20735: Layouts ohne ``teilung`` (vor 0.9.4 gespeichert) erscheinen rückwirkend mit 2:1, ohne dass Zeile, Hash oder Status angefasst werden."""

    @staticmethod
    def alter_hash(entwurf, blocks_roh):
        """Der Hash, wie ihn 0.9.3 gebildet hat: über die gespeicherten Blöcke ohne teilung."""
        import hashlib
        import json
        roh = json.dumps([entwurf["betreff"], entwurf["text"], entwurf["ziel"], entwurf["segment"], blocks_roh], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(roh.encode("utf-8")).hexdigest()

    def alter_entwurf(self, m, ids, status="entwurf"):
        """Legt einen Layout-Entwurf an und stellt den Stand von 0.9.3 her: Blöcke ohne teilung, Hash nach der alten Formel."""
        import json
        import db
        neu = v2([text("<p>Alt</p>")], [bild(ids[0])])
        e = newsletter.anlegen(m, "Alt", None, "testliste", {}, format="layout", blocks=neu)
        with db.verbindung() as c:
            z = c.execute("SELECT * FROM entwurf WHERE id=?", (e["id"],)).fetchone()
            roh = json.loads(z["blocks"])
            roh.pop("teilung")
            h = self.alter_hash({"betreff": z["betreff"], "text": z["text"], "ziel": z["ziel"], "segment": json.loads(z["segment"])}, roh)
            c.execute("UPDATE entwurf SET blocks=?, content_hash=?, status=? WHERE id=?", (json.dumps(roh, ensure_ascii=False), h, status, e["id"]))
        return e["id"], h

    def zeile(self, eid):
        import db
        with db.verbindung() as c:
            return dict(c.execute("SELECT * FROM entwurf WHERE id=?", (eid,)).fetchone())

    def test_alter_entwurf_hat_nach_der_umstellung_teilung_2_zu_1(self):
        import json
        m, ids = self.vorbereiten()
        for status in ("entwurf", "freigegeben", "fertig"):                               # Entwuerfe, freigegebene und versendete
            eid, h = self.alter_entwurf(m, ids, status)
            gelesen = newsletter.lesen(m, eid)
            self.assertEqual(gelesen["blocks"]["teilung"], "2:1", status)
            kennung = newsletter._ansicht_kennung(self.zeile(eid))
            ansicht = newsletter.ansicht_html(m["slug"], kennung)
            self.assertIn('<td class="sp" width="150" valign="top"', ansicht, status)
            self.assertIn('width="1040"', ansicht, status)
            z = self.zeile(eid)                                                          # nichts in der Zeile angefasst
            self.assertNotIn("teilung", json.loads(z["blocks"]), status)
            self.assertEqual((z["content_hash"], z["status"]), (h, status))

    def test_hash_bleibt_nach_der_umstellung_gueltig_und_gleich(self):
        import json
        m, ids = self.vorbereiten()
        eid, alt = self.alter_entwurf(m, ids)
        z = self.zeile(eid)
        gelesen = newsletter.lesen(m, eid)
        self.assertEqual(gelesen["content_hash"], alt)                                   # die API nennt weiter den gespeicherten Hash
        mit_default = newsletter._hash(z["betreff"], z["text"], z["ziel"], json.loads(z["segment"]), newsletter._blocks_von(z))
        ausdruecklich = newsletter._hash(z["betreff"], z["text"], z["ziel"], json.loads(z["segment"]), {**json.loads(z["blocks"]), "teilung": "2:1"})
        self.assertEqual((mit_default, ausdruecklich), (alt, alt))                       # "keine Angabe" = "2:1" = alter Hash
        for andere in ("50:50", "1:2"):                                                  # eine echte Aenderung der Aufteilung aendert den Hash weiterhin
            self.assertNotEqual(newsletter._hash(z["betreff"], z["text"], z["ziel"], json.loads(z["segment"]), {**json.loads(z["blocks"]), "teilung": andere}), alt)

    def test_testmail_und_freigabe_mit_dem_alten_hash_funktionieren_weiter(self):
        import db
        from hilfen_testmail import testmail_liste
        m, ids = self.vorbereiten()
        eid, alt = self.alter_entwurf(m, ids)
        testmail_liste(m, eid)                                                           # Testmail vor der Umstellung gedacht: gleicher Hash
        self.assertEqual(self.zeile(eid)["testmail_hash"], alt)
        self.assertEqual(newsletter.freigeben(m, eid, alt, True, "catrin@bst-next.de")["status"], "freigegeben")
        z = self.zeile(eid)
        self.assertEqual((z["status"], z["content_hash"], z["testmail_hash"]), ("freigegeben", alt, alt))
        self.assertTrue(z["freigegeben_am"])

    def test_speichern_ohne_inhaltliche_aenderung_aendert_den_hash_nicht(self):
        m, ids = self.vorbereiten()
        eid, alt = self.alter_entwurf(m, ids)
        offen = newsletter.lesen(m, eid)                                                 # so schickt die Oberflaeche die Bloecke zurueck: jetzt mit teilung 2:1
        neu = newsletter.aendern(m, eid, offen["betreff"], None, offen["ziel"], offen["segment"], offen["blocks"])
        self.assertEqual(neu["content_hash"], alt)
        self.assertEqual(neu["blocks"]["teilung"], "2:1")


if __name__ == "__main__":
    unittest.main()
