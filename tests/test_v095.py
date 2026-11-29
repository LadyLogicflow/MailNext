"""v0.9.5 (catrin #20742): Begriff "Firma" statt "Mandant" in allen Meldungen, die in der Betreiber-Oberfläche erscheinen. Bezeichner bleiben."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mandanten
import newsletter
from test_v080 import Basis080, text, v2


class TestFirmenbegriffInMeldungen(Basis080):
    def test_firma_nicht_gefunden(self):
        with self.assertRaises(mandanten.Ungueltig) as r:
            mandanten.aendern(9999, name="X")
        self.assertEqual(str(r.exception), "Firma nicht gefunden")

    def test_bild_gehoert_nicht_zur_firma_und_echtversand_gesperrt(self):
        m, ids = self.vorbereiten()
        with self.assertRaises(layout_fehler()) as r:
            from layout import pruefen
            pruefen(m, v2([{"typ": "bild", "bild_id": 99999, "alt": "x"}]))
        self.assertIn("für diese Firma", r.exception.meldung)
        self.assertNotIn("Mandant", r.exception.meldung)
        e = newsletter.anlegen(m, "B", "Hallo https://x.test/y", "abonnenten", {})
        with self.assertRaises(newsletter.Fehler) as r:
            newsletter.freigeben(m, e["id"], e["content_hash"], True, "x@y.de")
        self.assertIn("für diese Firma", r.exception.meldung)
        self.assertNotIn("Mandant", r.exception.meldung)


def layout_fehler():
    import layout
    return layout.LayoutFehler


if __name__ == "__main__":
    unittest.main()
