"""v0.8.4 (catrin #20682): Entwuerfe archivieren (aus der Liste nehmen, nicht loeschen), wiederherstellen, kopieren (neuer Entwurf aus einem fertigen).
Nur erfundene Adressen."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import betreiber_auth
import db
import newsletter
from test_meilenstein_b import Basis


class Basis084(Basis):
    def vorbereiten(self):
        m = self.mandant("hilo")
        for a in ("a@beispiel.de", "b@beispiel.de"):
            self.abo(m, a)
        with db.verbindung() as c:
            c.execute("UPDATE abonnent SET tags='[\"Spender\"]' WHERE email='b@beispiel.de'")
        return m

    def status_setzen(self, eid, status):
        with db.verbindung() as c:
            c.execute("UPDATE entwurf SET status=? WHERE id=?", (status, eid))

    def ids(self, m, archiv=False):
        return [e["id"] for e in newsletter.liste(m, archiv=archiv)]


class TestArchivieren(Basis084):
    def test_archivierter_entwurf_verschwindet_aus_der_hauptliste_und_bleibt_erhalten(self):
        m = self.vorbereiten()
        e1 = newsletter.anlegen(m, "Eins", "Text eins", "testliste", {})
        e2 = newsletter.anlegen(m, "Zwei", "Text zwei", "abonnenten", {"tags": ["Spender"]})
        self.status_setzen(e1["id"], "fertig")
        erg = newsletter.archivieren(m, e1["id"])
        self.assertTrue(erg["archiviert_am"])
        self.assertEqual(self.ids(m), [e2["id"]])
        self.assertEqual(self.ids(m, archiv=True), [e1["id"]])
        voll = newsletter.lesen(m, e1["id"])                                       # nichts verloren: Inhalt, Status, Hash unveraendert, weiter lesbar
        self.assertEqual((voll["betreff"], voll["text"], voll["status"], voll["content_hash"]), ("Eins", "Text eins", "fertig", e1["content_hash"]))
        self.assertTrue(voll["archiviert_am"])

    def test_zweimal_archivieren_ist_harmlos_wiederherstellen_bringt_zurueck(self):
        m = self.vorbereiten()
        e = newsletter.anlegen(m, "Eins", "Text", "testliste", {})
        a1 = newsletter.archivieren(m, e["id"])["archiviert_am"]
        self.assertEqual(newsletter.archivieren(m, e["id"])["archiviert_am"], a1)
        self.assertEqual(newsletter.wiederherstellen(m, e["id"]), {"archiviert_am": None})
        self.assertEqual(self.ids(m), [e["id"]])
        self.assertEqual(self.ids(m, archiv=True), [])

    def test_laufender_oder_freigegebener_versand_wird_nicht_archiviert(self):
        m = self.vorbereiten()
        for status in ("freigegeben", "sendet"):
            e = newsletter.anlegen(m, "L-" + status, "Text", "testliste", {})
            self.status_setzen(e["id"], status)
            with self.assertRaises(newsletter.Fehler) as ctx:
                newsletter.archivieren(m, e["id"])
            self.assertEqual((ctx.exception.code, ctx.exception.status), ("versand_laeuft", 409))
            self.assertIn(e["id"], self.ids(m))
        for status in ("entwurf", "fertig", "gestoppt"):                          # Gegenprobe: alle anderen duerfen
            e = newsletter.anlegen(m, "G-" + status, "Text", "testliste", {})
            self.status_setzen(e["id"], status)
            newsletter.archivieren(m, e["id"])
            self.assertIn(e["id"], self.ids(m, archiv=True))

    def test_unbekannt_und_fremder_mandant_404(self):
        m = self.vorbereiten()
        fremd = self.mandant("andere")
        e = newsletter.anlegen(fremd, "Fremd", "Text", "testliste", {})
        for f in (lambda: newsletter.archivieren(m, 9999), lambda: newsletter.archivieren(m, e["id"]), lambda: newsletter.wiederherstellen(m, e["id"]), lambda: newsletter.kopieren(m, e["id"])):
            with self.assertRaises(newsletter.Fehler) as ctx:
                f()
            self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(self.ids(fremd), [e["id"]])                                # der fremde Entwurf blieb unberuehrt


class TestKopieren(Basis084):
    def test_kopie_eines_fertigen_newsletters_ist_ein_frischer_entwurf(self):
        m = self.vorbereiten()
        q = newsletter.anlegen(m, "Quelle", "Hallo https://beispiel.test/x", "abonnenten", {"tags": ["Spender"]})
        with db.verbindung() as c:
            c.execute("UPDATE entwurf SET status='fertig', testmail_hash=content_hash, testmail_am='2026-11-01T00:00:00Z', freigegeben_am='2026-11-01T01:00:00Z', freigegeben_von='x@y.de' WHERE id=?", (q["id"],))
            c.execute("INSERT INTO empfaenger(entwurf_id, mandant_id, abonnent_id, schluessel, status, zeit) SELECT ?, mandant_id, id, 'a'||id, 'sent', '2026-11-01T02:00:00Z' FROM abonnent", (q["id"],))
        k = newsletter.kopieren(m, q["id"])
        self.assertNotEqual(k["id"], q["id"])
        self.assertEqual((k["betreff"], k["text"], k["ziel"], k["segment"], k["format"]), ("Quelle", "Hallo https://beispiel.test/x", "abonnenten", newsletter.lesen(m, q["id"])["segment"], "text"))
        self.assertEqual(k["status"], "entwurf")
        self.assertEqual(k["content_hash"], q["content_hash"])                      # gleicher Inhalt
        self.assertEqual(k["testmail"], {"gesendet_am": None, "passender_stand": False})          # keine Testmail
        z = newsletter._zeile(m["id"], k["id"])
        self.assertEqual((z["freigegeben_am"], z["freigegeben_von"], z["gestoppt_am"], z["archiviert_am"], z["testmail_hash"]), (None, None, None, None, None))
        self.assertEqual(self.zeilen(k["id"]), [])                                  # Versandliste/Protokoll des Originals nicht uebernommen
        self.assertEqual(len(self.zeilen(q["id"])), 2)                              # Original unveraendert
        self.assertEqual(newsletter.lesen(m, q["id"])["status"], "fertig")
        self.assertIn(k["id"], self.ids(m))
        with self.assertRaises(newsletter.Fehler) as ctx:                           # ohne neue Testmail keine Freigabe der Kopie
            newsletter.freigeben(m, k["id"], k["content_hash"], True, "x@y.de")
        self.assertIn(ctx.exception.code, ("testmail_fehlt", "echtversand_gesperrt", "pflichtangaben_fehlen"))

    def test_kopie_eines_archivierten_ist_nicht_archiviert_und_aenderbar(self):
        m = self.vorbereiten()
        q = newsletter.anlegen(m, "Alt", "Text", "testliste", {})
        newsletter.archivieren(m, q["id"])
        k = newsletter.kopieren(m, q["id"])
        self.assertIsNone(k["archiviert_am"])
        self.assertIn(k["id"], self.ids(m))
        newsletter.aendern(m, k["id"], "Neuer Betreff", "Neuer Text", None, None)
        self.assertEqual(newsletter.lesen(m, q["id"])["betreff"], "Alt")           # das Original bleibt wie es war
        self.assertEqual(newsletter.lesen(m, k["id"])["betreff"], "Neuer Betreff")

    def test_kopie_eines_layout_entwurfs_hat_eigene_ansichtsadresse(self):
        m = self.vorbereiten()
        with db.verbindung() as c:                                                  # Layout-Entwurf direkt anlegen (Form der Bloecke ist hier nicht der Gegenstand)
            c.execute("INSERT INTO entwurf(mandant_id, betreff, text, ziel, segment, content_hash, erstellt, geaendert, format, blocks, ansicht_token) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (m["id"], "Layout", "Hallo", "testliste", "{}", "h", "2026-11-01T00:00:00Z", "2026-11-01T00:00:00Z", "layout",
                                                          '[{"typ":"text","text":"Hallo"}]', "originaltoken"))
            qid = c.execute("SELECT id FROM entwurf WHERE ansicht_token='originaltoken'").fetchone()[0]
        k = newsletter.kopieren(m, qid)
        zq, zk = newsletter._zeile(m["id"], qid), newsletter._zeile(m["id"], k["id"])
        self.assertEqual((zk["format"], zk["blocks"]), ("layout", zq["blocks"]))
        self.assertTrue(zk["ansicht_token"])
        self.assertNotEqual(zk["ansicht_token"], zq["ansicht_token"])               # sonst zeigte die Kopie-Ansicht den Inhalt des Originals

    def test_kopie_mit_nicht_mehr_vorhandenem_tag_bleibt_kopierbar_und_meldet_beim_speichern(self):
        m = self.vorbereiten()
        q = newsletter.anlegen(m, "Tag", "Text", "abonnenten", {"tags": ["Spender"]})
        with db.verbindung() as c:
            c.execute("UPDATE abonnent SET tags='[]'")
        k = newsletter.kopieren(m, q["id"])
        self.assertEqual(k["segment"]["tags"], ["Spender"])                         # nicht still entfernt: waere sonst eine Ausweitung auf alle
        with self.assertRaises(newsletter.Fehler) as ctx:
            newsletter.aendern(m, k["id"], "X", "Y", None, None)
        self.assertEqual(ctx.exception.code, "segment_ungueltig")


class TestSchnittstelle(Basis084):
    def aufruf(self, methode, pfad, body=None):
        with mock.patch.object(betreiber_auth, "_bei_sortnext_fragen", return_value={"email": "catrin@bst-next.de", "betreiber": True}):
            betreiber_auth.cache_leeren()
            self.c.set_cookie("bst_session", "tok")
            return getattr(self.c, methode)("/api/v1/betreiber/mandanten/" + pfad, **({"json": body} if body is not None else {}))

    def test_routen_liste_archiv_kopie_und_audit(self):
        m = self.vorbereiten()
        e = newsletter.anlegen(m, "Eins", "Text", "testliste", {})
        self.status_setzen(e["id"], "fertig")
        r = self.aufruf("post", "%d/entwuerfe/%d/archivieren" % (m["id"], e["id"]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.aufruf("get", "%d/entwuerfe" % m["id"]).get_json()["entwuerfe"], [])
        arch = self.aufruf("get", "%d/entwuerfe?archiv=1" % m["id"]).get_json()["entwuerfe"]
        self.assertEqual([x["id"] for x in arch], [e["id"]])
        self.assertTrue(arch[0]["archiviert_am"])
        r = self.aufruf("post", "%d/entwuerfe/%d/kopieren" % (m["id"], e["id"]))
        self.assertEqual(r.status_code, 201)
        neu = r.get_json()
        self.assertEqual(set(neu), {"id", "content_hash"})
        self.assertNotEqual(neu["id"], e["id"])
        self.assertEqual(self.aufruf("post", "%d/entwuerfe/%d/wiederherstellen" % (m["id"], e["id"])).status_code, 200)
        self.assertEqual(sorted(x["id"] for x in self.aufruf("get", "%d/entwuerfe" % m["id"]).get_json()["entwuerfe"]), sorted([e["id"], neu["id"]]))
        self.assertEqual(self.aufruf("post", "%d/entwuerfe/9999/archivieren" % m["id"]).status_code, 404)
        self.status_setzen(neu["id"], "sendet")
        self.assertEqual(self.aufruf("post", "%d/entwuerfe/%d/archivieren" % (m["id"], neu["id"])).status_code, 409)
        with db.verbindung() as c:
            audit = " ".join(str(tuple(z)) for z in c.execute("SELECT * FROM audit_log").fetchall())
        for aktion in ("entwurf_archiviert", "entwurf_kopiert", "entwurf_wiederhergestellt"):
            self.assertIn(aktion, audit)
        self.assertNotIn("beispiel.de", audit)

    def test_ohne_anmeldung_kein_zugriff(self):
        m = self.vorbereiten()
        e = newsletter.anlegen(m, "Eins", "Text", "testliste", {})
        for pfad in ("archivieren", "kopieren", "wiederherstellen"):
            r = self.c.post("/api/v1/betreiber/mandanten/%d/entwuerfe/%d/%s" % (m["id"], e["id"], pfad))
            self.assertIn(r.status_code, (401, 403), pfad)
        self.assertEqual(self.ids(m), [e["id"]])


if __name__ == "__main__":
    unittest.main()
