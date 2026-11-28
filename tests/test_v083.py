"""v0.8.3 (catrin #20673, Prio 0): Wiederholung des gemeldeten Versandfehlers. Drei bestaetigte Abonnentinnen (A ohne Tag, B mit Tag1, C mit Tag2), Newsletter mit
Segment tags=[Tag1] (Modus oder, Standard), Ziel abonnenten: nur B darf Empfaenger sein, in Vorschau, Segment-Zaehlung und Freigabe. Nur erfundene Adressen."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import abonnenten
import db
import newsletter
from test_meilenstein_b import Basis


class Basis083(Basis):
    def tags_setzen(self, m, adresse, tags):
        with db.verbindung() as c:
            c.execute("UPDATE abonnent SET tags=? WHERE id=?", (json.dumps(tags, ensure_ascii=False), self.zeile(m["id"], adresse)["id"]))

    def drei(self, per_tags_aendern=False):
        m = self.mandant("hilo")
        for a in ("a@beispiel.de", "b@beispiel.de", "c@beispiel.de"):
            self.abo(m, a)
        if per_tags_aendern:                                        # wie catrin: Tags nachtraeglich vergeben
            nr = lambda a: self.zeile(m["id"], a)["id"]
            abonnenten.tags_aendern(m, [nr("b@beispiel.de")], ["Tag1"], [])
            abonnenten.tags_aendern(m, [nr("c@beispiel.de")], ["Tag2"], [])
        else:
            self.tags_setzen(m, "b@beispiel.de", ["Tag1"])
            self.tags_setzen(m, "c@beispiel.de", ["Tag2"])
        return m

    def adressen(self, m, entwurf_id):
        z = newsletter._zeile(m["id"], entwurf_id)
        return sorted(a for _, _, a in newsletter._empfaenger_ermitteln(m, z))


class TestNurBMitTag1(Basis083):
    def pruefen(self, m):
        e = newsletter.anlegen(m, "Betreff", "Text", "abonnenten", {"tags": ["Tag1"]})
        self.assertEqual(e["segment"], {"rollen": None, "interessen": None, "tags": ["Tag1"], "tags_modus": "oder"})        # gespeichert und nicht leer
        self.assertEqual(self.adressen(m, e["id"]), ["b@beispiel.de"])
        self.assertEqual(newsletter.vorschau(m, e["id"])["anzahl"], 1)
        self.assertEqual(newsletter.segment_anzahl(m, {"tags": ["Tag1"]})["anzahl"], 1)
        # Aenderung des Entwurfs (PUT) behaelt das Segment
        e2 = newsletter.aendern(m, e["id"], "Neuer Betreff", "Neuer Text", "abonnenten", {"tags": ["Tag1"], "tags_modus": "oder"})
        self.assertEqual(self.adressen(m, e2["id"]), ["b@beispiel.de"])
        # PUT ohne segment-Feld (None) behaelt das gespeicherte Segment, es wird NICHT leer
        e3 = newsletter.aendern(m, e["id"], "Nur Betreff", None, None, None)
        self.assertEqual(e3["segment"]["tags"], ["Tag1"])
        self.assertEqual(self.adressen(m, e3["id"]), ["b@beispiel.de"])

    def test_tags_direkt_gesetzt(self):
        self.pruefen(self.drei())

    def test_tags_per_tags_aendern_gesetzt(self):
        self.pruefen(self.drei(per_tags_aendern=True))

    def test_ohne_segment_waeren_es_alle_drei_das_ist_der_gemeldete_fehler(self):
        """Gegenprobe zur Beschreibung des Fehlers: ein LEERES Segment erreicht alle drei, auch A ohne Tag. Die Auswahl in der Oberflaeche darf deshalb nie still
        ein leeres Segment schicken, wenn ein Tag gewaehlt wurde."""
        m = self.drei()
        e = newsletter.anlegen(m, "Betreff", "Text", "abonnenten", {})
        self.assertEqual(self.adressen(m, e["id"]), ["a@beispiel.de", "b@beispiel.de", "c@beispiel.de"])

    def test_freigabe_legt_nur_b_in_die_versandliste(self):
        m = self.drei()
        e = newsletter.anlegen(m, "Betreff", "Text", "abonnenten", {"tags": ["Tag1"]})
        import einstellungen
        newsletter.echtversand_setzen(m["id"], True, "test")
        with db.verbindung() as c:
            c.execute("UPDATE entwurf SET testmail_hash=content_hash WHERE id=?", (e["id"],))
        z = newsletter._zeile(m["id"], e["id"])
        d = dict(m); d["design"] = dict(m["design"], impressum_url="https://b.test/i", datenschutz_url="https://b.test/d", firmenangaben="Firma", absender_adresse="n@b.test", absender_name="N")
        erg = newsletter.freigeben(d, e["id"], z["content_hash"], True, "betreiber@test")
        self.assertEqual(erg["empfaenger"], 1)
        with db.verbindung() as c:
            adr = [r["email"] for r in c.execute("SELECT a.email FROM empfaenger e JOIN abonnent a ON a.id=e.abonnent_id WHERE e.entwurf_id=?", (e["id"],))]
        self.assertEqual(adr, ["b@beispiel.de"])


if __name__ == "__main__":
    unittest.main()
