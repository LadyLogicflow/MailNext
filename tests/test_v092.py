"""v0.9.2 (catrin #20702): geplanter Versand (geplant_ab). Nur erfundene Adressen."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import newsletter
from test_meilenstein_b import Basis, testmail_liste


def in_(**kw):
    return (datetime.now(timezone.utc) + timedelta(**kw)).astimezone(newsletter.ZEITZONE).strftime("%Y-%m-%dT%H:%M")


class Basis092(Basis):
    def freigabe(self, m, geplant_ab=None, ziel="abonnenten"):
        newsletter.echtversand_setzen(m["id"], True, "t")
        e = self.entwurf(m, ziel)
        testmail_liste(m, e["id"])
        e = newsletter.lesen(m, e["id"])
        return e["id"], newsletter.freigeben(m, e["id"], e["content_hash"], True, "betreiber@bst-next.de", geplant_ab)

    def zu(self, dt):
        return mock.patch.object(newsletter, "_jetzt", return_value=dt)


class TestGeplanterVersand(Basis092):
    def test_ohne_zeitpunkt_wie_bisher_sofort(self):
        m = self.mandant("hilo")
        self.abo(m, "a@beispiel.de")
        eid, erg = self.freigabe(m)
        self.assertNotIn("geplant_ab", erg)
        newsletter.lauf()
        self.assertEqual(self.an_adressen("hilo"), ["a@beispiel.de"])

    def test_geplant_sendet_erst_ab_dem_zeitpunkt_und_schreibt_empfaenger_fest(self):
        m = self.mandant("hilo")
        self.abo(m, "a@beispiel.de")
        eid, erg = self.freigabe(m, in_(hours=2))
        self.assertTrue(erg["geplant_ab"].endswith("Z"))
        self.assertEqual(erg["empfaenger"], 1)
        self.abo(m, "spaet@beispiel.de")                                                # nach der Freigabe: gehoert nicht dazu
        self.assertEqual(newsletter.lesen(m, eid)["geplant_ab"], erg["geplant_ab"])
        newsletter.lauf()
        self.assertEqual(self.an_adressen("hilo"), [])                                  # davor nichts
        self.assertEqual(newsletter.status(m, eid)["offen"], 1)
        self.assertEqual(newsletter.lesen(m, eid)["status"], "freigegeben")             # und nicht faelschlich 'fertig'
        spaeter = datetime.now(timezone.utc) + timedelta(hours=2, minutes=1)
        with self.zu(spaeter):
            newsletter.lauf()
        self.assertEqual(self.an_adressen("hilo"), ["a@beispiel.de"])

    def test_stoppen_vor_dem_start(self):
        m = self.mandant("hilo")
        self.abo(m, "a@beispiel.de")
        eid, _ = self.freigabe(m, in_(hours=2))
        self.assertEqual(newsletter.stoppen(m, eid), {"status": "gestoppt"})
        with self.zu(datetime.now(timezone.utc) + timedelta(hours=3)):
            newsletter.lauf()
        self.assertEqual(self.an_adressen("hilo"), [])
        self.assertEqual(newsletter.status(m, eid)["abgebrochen"], 1)

    def test_grenzen_und_format(self):
        for ungueltig, code in ((in_(minutes=1), "geplant_ab_zu_frueh"), (in_(hours=-3), "geplant_ab_zu_frueh"), (in_(days=91), "geplant_ab_zu_spaet"),
                                ("morgen früh", "geplant_ab_ungueltig"), (12345, "geplant_ab_ungueltig")):
            with self.assertRaises(newsletter.Fehler) as ctx:
                newsletter.geplant_pruefen(ungueltig)
            self.assertEqual((ctx.exception.code, ctx.exception.status), (code, 400), ungueltig)
        self.assertIsNone(newsletter.geplant_pruefen(None))
        self.assertIsNone(newsletter.geplant_pruefen(""))
        self.assertTrue(newsletter.geplant_pruefen(in_(minutes=6)))                      # Gegenprobe: knapp ueber der Grenze geht
        self.assertTrue(newsletter.geplant_pruefen(in_(days=89)))

    def test_ungueltiger_zeitpunkt_laesst_den_entwurf_unfreigegeben(self):
        m = self.mandant("hilo")
        self.abo(m, "a@beispiel.de")
        newsletter.echtversand_setzen(m["id"], True, "t")
        e = self.entwurf(m, "abonnenten")
        testmail_liste(m, e["id"])
        e = newsletter.lesen(m, e["id"])
        with self.assertRaises(newsletter.Fehler):
            newsletter.freigeben(m, e["id"], e["content_hash"], True, "x@y.de", in_(minutes=1))
        self.assertEqual(newsletter.lesen(m, e["id"])["status"], "entwurf")
        with db.verbindung() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM empfaenger WHERE entwurf_id=?", (e["id"],)).fetchone()[0], 0)

    def test_zeit_ohne_zone_gilt_als_berliner_zeit(self):
        berlin = datetime.fromisoformat(in_(hours=3)).replace(tzinfo=newsletter.ZEITZONE).astimezone(timezone.utc)
        self.assertEqual(newsletter.geplant_pruefen(in_(hours=3)), berlin.strftime("%Y-%m-%dT%H:%M:%SZ"))
        mit_z = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(newsletter.geplant_pruefen(mit_z), mit_z)

    def test_zwei_entwuerfe_nur_der_faellige_sendet(self):
        m = self.mandant("hilo")
        self.abo(m, "a@beispiel.de")
        e1, _ = self.freigabe(m, in_(hours=5))
        e2 = self.entwurf(m, "abonnenten", betreff="Sofort")
        testmail_liste(m, e2["id"])
        e2 = newsletter.lesen(m, e2["id"])
        newsletter.freigeben(m, e2["id"], e2["content_hash"], True, "x@y.de")
        newsletter.lauf()
        self.assertEqual(newsletter.status(m, e2["id"])["gesendet"], 1)
        self.assertEqual(newsletter.status(m, e1)["gesendet"], 0)

    def test_liste_zeigt_geplant_ab(self):
        m = self.mandant("hilo")
        self.abo(m, "a@beispiel.de")
        eid, erg = self.freigabe(m, in_(hours=2))
        self.assertEqual([e["geplant_ab"] for e in newsletter.liste(m)], [erg["geplant_ab"]])


if __name__ == "__main__":
    unittest.main()
