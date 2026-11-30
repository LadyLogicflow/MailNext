"""v0.10.0 (catrin/Kevin 30.11.2026): Versandmodus 'graph' (Microsoft Graph, Anwendungsberechtigung Mail.Send). requests.post ist gemockt; es geht keine echte Mail raus.

Belegt: Einrichtung nur mit allen vier Feldern und Absender (Formpruefung), Token per Client-Credentials mit Zwischenspeicher (Puffer, Fingerabdruck, Neuholen bei 401),
Versand als vollstaendige MIME-Nachricht (Kopfzeilen inkl. List-Unsubscribe bleiben), Fehlerabbildung ohne Adresse/Servertext/Token/Geheimnis, 'Verbindung pruefen' ohne Mail,
Betreiber-Route und Testmail/Versandlauf ueber den neuen Pfad."""
import base64
import email
import email.policy
import json
import os
import sys
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mailer
import mandanten
import newsletter
from test_meilenstein_b import Basis
from tests.test_etappe1 import Basis as RoutenBasis

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
GEHEIM = "test-client-geheimnis-xyz"
POSTFACH = "direktion@hilo.test"
TOKEN_URL = "https://login.microsoftonline.com/%s/oauth2/v2.0/token" % TENANT
SENDEN_URL = "https://graph.microsoft.com/v1.0/users/%s/sendMail" % POSTFACH


def jwt(rollen=("Mail.Send",)):
    teile = [base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip("=") for x in ({"alg": "RS256"}, {"roles": list(rollen), "tid": TENANT})]
    return "%s.%s.signatur" % tuple(teile)


class Antwort:
    def __init__(self, status=200, daten=None):
        self.status_code = status
        self._daten = daten

    def json(self):
        if self._daten is None:
            raise ValueError("kein JSON")
        return self._daten


def token_ok(token="tok-1", gueltig=3599):
    return Antwort(200, {"access_token": token, "expires_in": gueltig, "token_type": "Bearer"})


def fehler_antwort(status, code, bezug=None):
    return Antwort(status, {"error": {"code": code, "message": "Text mit privat@beispiel.de und Servernamen"}})


class Server:
    """Ersatz fuer requests.post: unterscheidet Token- und Sende-Aufruf und merkt sich beide."""

    def __init__(self, token=None, senden=None):
        self.token_antworten = list(token or [token_ok()])
        self.senden_antworten = list(senden or [Antwort(202, None)])
        self.aufrufe = []

    def __call__(self, url, **kw):
        self.aufrufe.append((url, kw))
        liste = self.token_antworten if url == TOKEN_URL else self.senden_antworten
        a = liste.pop(0) if len(liste) > 1 else liste[0]
        if isinstance(a, Exception):
            raise a
        return a

    def tokenaufrufe(self):
        return [a for a in self.aufrufe if a[0] == TOKEN_URL]

    def sendeaufrufe(self):
        return [a for a in self.aufrufe if a[0] != TOKEN_URL]


class GraphBasis(Basis):
    def setUp(self):
        super().setUp()
        mailer.graph_cache_leeren()
        self.addCleanup(mailer.graph_cache_leeren)

    def graph_firma(self, slug="hilo"):
        if not hasattr(self, "_firmen"):
            self._firmen = {}
        if slug not in self._firmen:                                                         # mehrfach je Test aufrufbar
            m = self.mandant(slug)
            mandanten.versand_setzen(m["id"], {"versandmodus": "graph", "graph_tenant": TENANT, "graph_client_id": CLIENT, "graph_client_geheimnis": GEHEIM, "graph_benutzer": POSTFACH}, "test")
            self._firmen[slug] = m["id"]
        return mandanten.lesen(self._firmen[slug])

    def senden(self, m, server, an="a@beispiel.de"):
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            return mailer.senden(m, an, "Betreff äöü", "Klartext", "<p>HTML</p>", {"List-Unsubscribe": "<https://mailnext.test/hilo/x>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


class TestEinrichtung(GraphBasis):
    def test_modus_nur_mit_allen_vier_feldern_und_absender(self):
        m = self.mandant("hilo")
        vier = {"graph_tenant": TENANT, "graph_client_id": CLIENT, "graph_client_geheimnis": GEHEIM, "graph_benutzer": POSTFACH}
        for fehlt in vier:
            eingabe = {k: v for k, v in vier.items() if k != fehlt}
            eingabe["versandmodus"] = "graph"
            with self.assertRaises(mandanten.Ungueltig, msg=fehlt):
                mandanten.versand_setzen(m["id"], eingabe, "t")
        self.assertEqual(mandanten.versandmodus(m["id"]), "datei")
        mandanten.versand_setzen(m["id"], dict(vier, versandmodus="graph"), "t")
        self.assertEqual(mandanten.versandmodus(m["id"]), "graph")

    def test_ohne_absender_kein_modus(self):
        m = self.mandant("hilo", absender_adresse="")
        with self.assertRaises(mandanten.Ungueltig):
            mandanten.versand_setzen(m["id"], {"versandmodus": "graph", "graph_tenant": TENANT, "graph_client_id": CLIENT, "graph_client_geheimnis": GEHEIM, "graph_benutzer": POSTFACH}, "t")

    def test_formpruefung_der_felder(self):
        m = self.mandant("hilo")
        for feld, wert in (("graph_tenant", "mit leerzeichen"), ("graph_tenant", ""), ("graph_client_id", "keine-guid"), ("graph_client_id", CLIENT + "x"),
                           ("graph_benutzer", "keine-adresse"), ("graph_benutzer", "a b@c.de"), ("graph_client_geheimnis", ""), ("graph_client_geheimnis", "x" * 513)):
            with self.assertRaises(mandanten.Ungueltig, msg=(feld, wert)):
                mandanten.versand_setzen(m["id"], {feld: wert}, "t")
        with self.assertRaises(mandanten.Ungueltig):
            mandanten.versand_setzen(m["id"], {"graph_unbekannt": "x"}, "t")

    def test_leerzeichen_am_rand_werden_entfernt(self):
        m = self.mandant("hilo")
        mandanten.versand_setzen(m["id"], {"graph_client_geheimnis": "  " + GEHEIM + "\n", "graph_tenant": " " + TENANT + " "}, "t")
        z = mandanten.graph_lesen(m["id"])
        self.assertEqual((z["graph_client_geheimnis"], z["graph_tenant"]), (GEHEIM, TENANT))

    def test_geheimnis_kommt_nie_zurueck(self):
        m = self.graph_firma()
        zustand = mandanten.versand_zustand(m["id"])
        self.assertEqual(zustand["versandmodus"], "graph")
        self.assertTrue(all(zustand["graph_gesetzt"][f] for f in mandanten.GRAPH_FELDER))
        self.assertFalse(any(f in zustand["gesetzt"] for f in mandanten.GRAPH_FELDER))                 # der bisherige Block 'gesetzt' bleibt unveraendert (nur SMTP)
        text = json.dumps(zustand)
        for geheim in (GEHEIM, TENANT, CLIENT, POSTFACH):
            self.assertNotIn(geheim, text)

    def test_unbekannter_modus_bleibt_abgelehnt(self):
        m = self.mandant("hilo")
        with self.assertRaises(mandanten.Ungueltig):
            mandanten.versand_setzen(m["id"], {"versandmodus": "xoauth2"}, "t")


class TestToken(GraphBasis):
    def test_token_anfrage_nach_microsoft_vorgabe(self):
        server = Server()
        self.assertEqual(self.senden(self.graph_firma(), server), "gesendet")
        url, kw = server.tokenaufrufe()[0]
        self.assertEqual(url, TOKEN_URL)
        self.assertEqual(kw["data"], {"grant_type": "client_credentials", "client_id": CLIENT, "client_secret": GEHEIM, "scope": "https://graph.microsoft.com/.default"})
        self.assertEqual(kw["timeout"], 20)

    def test_token_wird_wiederverwendet(self):
        m = self.graph_firma()
        server = Server()
        for _ in range(3):
            self.assertEqual(self.senden(m, server), "gesendet")
        self.assertEqual(len(server.tokenaufrufe()), 1)
        self.assertEqual(len(server.sendeaufrufe()), 3)

    def test_erneuerung_fuenf_minuten_vor_ablauf(self):
        m = self.graph_firma()
        server = Server(token=[token_ok("t1", 3600), token_ok("t2", 3600)])
        uhr = [1_000_000.0]
        with mock.patch("mailer.time.time", side_effect=lambda: uhr[0]):
            self.senden(m, server)
            uhr[0] += 3299                                                                   # noch mehr als 300 s uebrig
            self.senden(m, server)
            self.assertEqual(len(server.tokenaufrufe()), 1)
            uhr[0] += 2                                                                      # jetzt weniger als 300 s
            self.senden(m, server)
        self.assertEqual(len(server.tokenaufrufe()), 2)
        self.assertEqual(server.sendeaufrufe()[-1][1]["headers"]["Authorization"], "Bearer t2")

    def test_geaenderte_zugangsdaten_verwerfen_den_zwischenspeicher(self):
        m = self.graph_firma()
        server = Server(token=[token_ok("t1"), token_ok("t2")])
        self.senden(m, server)
        mandanten.versand_setzen(m["id"], {"graph_client_geheimnis": "ein-neues-geheimnis"}, "t")
        self.senden(m, server)
        self.assertEqual(len(server.tokenaufrufe()), 2)

    def test_cache_je_firma(self):
        a = self.graph_firma("hilo")
        b = self.graph_firma("andere")
        server = Server()
        self.senden(a, server)
        self.senden(b, server)
        self.assertEqual(len(server.tokenaufrufe()), 2)

    def test_fehlendes_expires_in_gilt_als_eine_stunde(self):
        m = self.graph_firma()
        server = Server(token=[Antwort(200, {"access_token": "t1"})])
        self.senden(m, server)
        self.senden(m, server)
        self.assertEqual(len(server.tokenaufrufe()), 1)


class TestTokenFehler(GraphBasis):
    def typ(self, token_antwort):
        m = self.graph_firma()
        server = Server(token=[token_antwort])
        self.assertEqual(self.senden(m, server), "fehler")
        self.assertEqual(server.sendeaufrufe(), [])                                          # ohne Token wird nichts gesendet
        return mailer.letzter_fehlertyp()

    def test_falsches_geheimnis(self):
        self.assertEqual(self.typ(Antwort(401, {"error": "invalid_client", "error_description": "AADSTS7000215: Invalid client secret provided. Trace ID: x"})), "GraphToken401:invalid_client:AADSTS7000215")

    def test_unbekannter_tenant(self):
        self.assertEqual(self.typ(Antwort(400, {"error": "invalid_request", "error_description": "AADSTS90002: Tenant 'x' not found."})), "GraphToken400:invalid_request:AADSTS90002")

    def test_antwort_ohne_json_und_ohne_token(self):
        self.assertEqual(self.typ(Antwort(502, None)), "GraphToken502")
        self.assertEqual(self.typ(Antwort(200, {"token_type": "Bearer"})), "GraphToken200")

    def test_unbrauchbarer_fehlercode_wird_nicht_uebernommen(self):
        self.assertEqual(self.typ(Antwort(400, {"error": "privat@beispiel.de ist ungültig", "error_description": "kein Code"})), "GraphToken400")

    def test_netzfehler(self):
        self.assertEqual(self.typ(requests.ConnectionError("Server meldet privat@beispiel.de")), "GraphToken-ConnectionError")
        self.assertEqual(self.typ(requests.Timeout("zu langsam")), "GraphToken-Timeout")

    def test_weder_geheimnis_noch_adresse_im_log(self):
        m = self.graph_firma()
        with self.assertLogs("mailnext.mailer", level="WARNING") as log:
            self.senden(m, Server(token=[Antwort(401, {"error": "invalid_client", "error_description": "AADSTS7000215 Secret %s" % GEHEIM})]), an="privat@beispiel.de")
        text = " ".join(log.output)
        for verboten in ("privat@beispiel.de", GEHEIM, CLIENT, TENANT, POSTFACH):
            self.assertNotIn(verboten, text)

    def test_fehlgeschlagene_token_holung_wird_nicht_gemerkt(self):
        m = self.graph_firma()
        server = Server(token=[Antwort(401, {"error": "invalid_client"}), token_ok("t2")])
        self.assertEqual(self.senden(m, server), "fehler")
        self.assertEqual(self.senden(m, server), "gesendet")
        self.assertEqual(len(server.tokenaufrufe()), 2)


class TestSenden(GraphBasis):
    def test_aufbau_der_sende_anfrage(self):
        m = self.graph_firma()
        server = Server()
        self.assertEqual(self.senden(m, server), "gesendet")
        url, kw = server.sendeaufrufe()[0]
        self.assertEqual(url, SENDEN_URL)
        self.assertEqual(kw["headers"], {"Authorization": "Bearer tok-1", "Content-Type": "text/plain"})
        self.assertEqual(kw["timeout"], 20)

    def test_mail_geht_als_vollstaendige_mime_nachricht_mit_allen_kopfzeilen(self):
        m = self.graph_firma()
        server = Server()
        self.senden(m, server)
        roh = base64.b64decode(server.sendeaufrufe()[0][1]["data"])                          # gueltiges base64
        mail = email.message_from_bytes(roh, policy=email.policy.default)
        self.assertEqual(str(mail["To"]), "a@beispiel.de")
        self.assertEqual(str(mail["Subject"]), "Betreff äöü")
        self.assertIn("news@hilo.test", str(mail["From"]))
        self.assertEqual(str(mail["List-Unsubscribe"]), "<https://mailnext.test/hilo/x>")
        self.assertEqual(str(mail["List-Unsubscribe-Post"]), "List-Unsubscribe=One-Click")
        self.assertIsNotNone(mail["Message-ID"])
        self.assertIn("Klartext", mail.get_body(("plain",)).get_content())
        self.assertIn("<p>HTML</p>", mail.get_body(("html",)).get_content())

    def test_postfach_in_der_adresse_wird_kodiert(self):
        m = self.mandant("hilo")
        mandanten.versand_setzen(m["id"], {"versandmodus": "graph", "graph_tenant": TENANT, "graph_client_id": CLIENT, "graph_client_geheimnis": GEHEIM, "graph_benutzer": "dir+test@hilo.test"}, "t")
        server = Server()
        self.senden(mandanten.lesen(m["id"]), server)
        self.assertEqual(server.sendeaufrufe()[0][0], "https://graph.microsoft.com/v1.0/users/dir%2Btest@hilo.test/sendMail")

    def test_bei_401_wird_einmal_neu_angemeldet(self):
        m = self.graph_firma()
        server = Server(token=[token_ok("alt"), token_ok("neu")], senden=[fehler_antwort(401, "InvalidAuthenticationToken"), Antwort(202, None)])
        self.assertEqual(self.senden(m, server), "gesendet")
        self.assertEqual(len(server.tokenaufrufe()), 2)
        self.assertEqual([a[1]["headers"]["Authorization"] for a in server.sendeaufrufe()], ["Bearer alt", "Bearer neu"])

    def test_zweimal_401_ist_ein_fehler_ohne_endlosschleife(self):
        m = self.graph_firma()
        server = Server(token=[token_ok("a"), token_ok("b")], senden=[fehler_antwort(401, "InvalidAuthenticationToken")])
        self.assertEqual(self.senden(m, server), "fehler")
        self.assertEqual(mailer.letzter_fehlertyp(), "GraphHTTP401:InvalidAuthenticationToken")
        self.assertEqual(len(server.sendeaufrufe()), 2)

    def test_fehler_403_429_5xx(self):
        m = self.graph_firma()
        for status, code, erwartet in ((403, "ErrorAccessDenied", "GraphHTTP403:ErrorAccessDenied"), (429, "ApplicationThrottled", "GraphHTTP429:ApplicationThrottled"),
                                       (503, "ServiceNotAvailable", "GraphHTTP503:ServiceNotAvailable")):
            self.assertEqual(self.senden(m, Server(senden=[fehler_antwort(status, code)])), "fehler", status)
            self.assertEqual(mailer.letzter_fehlertyp(), erwartet)
        self.assertEqual(self.senden(m, Server(senden=[Antwort(502, None)])), "fehler")
        self.assertEqual(mailer.letzter_fehlertyp(), "GraphHTTP502")

    def test_ungueltiger_empfaenger_ist_abgelehnt(self):
        m = self.graph_firma()
        for code in ("ErrorInvalidRecipients", "ErrorRecipientNotFound", "ErrorInvalidSmtpAddress"):
            self.assertEqual(self.senden(m, Server(senden=[fehler_antwort(400, code)])), "abgelehnt", code)
        self.assertEqual(self.senden(m, Server(senden=[fehler_antwort(400, "ErrorMimeContentInvalidBase64String")])), "fehler")

    def test_netzfehler_beim_senden(self):
        m = self.graph_firma()
        self.assertEqual(self.senden(m, Server(senden=[requests.Timeout("x")])), "fehler")
        self.assertEqual(mailer.letzter_fehlertyp(), "Timeout")

    def test_weder_adresse_noch_servertext_noch_token_im_log(self):
        m = self.graph_firma()
        with self.assertLogs("mailnext.mailer", level="WARNING") as log:
            self.senden(m, Server(token=[token_ok("geheimes-token-abc")], senden=[fehler_antwort(403, "ErrorAccessDenied")]), an="privat@beispiel.de")
        text = " ".join(log.output)
        for verboten in ("privat@beispiel.de", "Servernamen", "geheimes-token-abc", GEHEIM, POSTFACH):
            self.assertNotIn(verboten, text)

    def test_unvollstaendige_zugangsdaten_senden_nichts(self):
        m = self.graph_firma()
        z = mandanten.graph_lesen(m["id"])
        z["graph_benutzer"] = None
        server = Server()
        with mock.patch.object(mailer.mandanten, "graph_lesen", return_value=z):
            self.assertEqual(self.senden(m, server), "konfiguration_fehlt")
        self.assertEqual(server.aufrufe, [])

    def test_ohne_absender_sendet_nichts(self):
        m = self.graph_firma()
        m["design"]["absender_adresse"] = ""
        server = Server()
        self.assertEqual(self.senden(m, server), "absender_fehlt")
        self.assertEqual(server.aufrufe, [])

    def test_smtp_und_datei_pfad_bleiben_unveraendert(self):
        m = self.mandant("hilo")
        with mock.patch.object(mailer.requests, "post") as post:
            self.assertEqual(mailer.senden(m, "a@beispiel.de", "B", "T", "<p>T</p>"), "datei")
        post.assert_not_called()


class TestPruefen(GraphBasis):
    def pruefen(self, token_antwort, **kw):
        m = self.graph_firma()
        server = Server(token=[token_antwort])
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            return mailer.graph_pruefen(m), server

    def test_alles_in_ordnung(self):
        erg, server = self.pruefen(token_ok(jwt(("Mail.Send",))))
        self.assertEqual((erg["ok"], erg["token"], erg["mail_send"], erg["rollen"]), (True, True, True, ["Mail.Send"]))
        self.assertGreater(erg["laeuft_ab_in"], 3000)
        self.assertEqual(server.sendeaufrufe(), [])                                          # keine Mail
        self.assertNotIn(jwt(("Mail.Send",)), json.dumps(erg))                               # Token nie in der Antwort

    def test_berechtigung_fehlt(self):
        erg, _ = self.pruefen(token_ok(jwt(("User.Read.All",))))
        self.assertEqual((erg["ok"], erg["token"], erg["mail_send"]), (False, True, False))
        self.assertEqual(erg["fehler"], "Mail.Send fehlt")
        erg, _ = self.pruefen(token_ok(jwt(())))
        self.assertIs(erg["mail_send"], False)

    def test_token_ohne_lesbare_rollen(self):
        erg, _ = self.pruefen(token_ok("kein-jwt"))
        self.assertEqual((erg["ok"], erg["token"], erg["mail_send"]), (False, True, None))

    def test_token_fehler_wird_gemeldet(self):
        erg, _ = self.pruefen(Antwort(401, {"error": "invalid_client", "error_description": "AADSTS7000215"}))
        self.assertEqual((erg["ok"], erg["token"], erg["fehler"]), (False, False, "GraphToken401:invalid_client:AADSTS7000215"))

    def test_fehlende_felder(self):
        m = self.mandant("hilo")
        erg = mailer.graph_pruefen(m)
        self.assertEqual((erg["ok"], erg["fehler"]), (False, "konfiguration_fehlt"))
        self.assertEqual(sorted(erg["fehlt"]), sorted(mandanten.GRAPH_FELDER))

    def test_prueft_immer_frisch_und_ersetzt_den_zwischenspeicher(self):
        m = self.graph_firma()
        server = Server(token=[token_ok(jwt()), token_ok(jwt())])
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            mailer.graph_pruefen(m)
            mailer.graph_pruefen(m)
        self.assertEqual(len(server.tokenaufrufe()), 2)


class TestTestmailUndLauf(GraphBasis):
    def test_testmail_geht_ueber_graph_mit_den_mailnext_kopfzeilen(self):
        m = self.graph_firma()
        newsletter.testliste_setzen(m, ["a@beispiel.de", "b@beispiel.de"])
        e = self.entwurf(m)
        server = Server()
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            r = newsletter.testmail(m, e["id"])
        self.assertEqual((r["status"], r["gesendet"], r["fehler"]), ("gesendet", 2, 0))
        self.assertEqual(len(server.sendeaufrufe()), 2)
        mail = email.message_from_bytes(base64.b64decode(server.sendeaufrufe()[0][1]["data"]), policy=email.policy.default)
        self.assertIn("/hilo/newsletter/abmelden-one-click/", str(mail["List-Unsubscribe"]))
        self.assertEqual(str(mail["List-Unsubscribe-Post"]), "List-Unsubscribe=One-Click")
        self.assertTrue(str(mail["Subject"]).startswith("[TEST] "))

    def test_testmail_zeigt_den_fehlercode_in_der_meldung(self):
        m = self.graph_firma()
        newsletter.testliste_setzen(m, ["a@beispiel.de"])
        e = self.entwurf(m)
        with mock.patch.object(mailer.requests, "post", side_effect=Server(token=[Antwort(401, {"error": "invalid_client", "error_description": "AADSTS7000215"})])):
            with self.assertRaises(newsletter.Fehler) as ctx:
                newsletter.testmail(m, e["id"])
        self.assertEqual(ctx.exception.code, "versand_nicht_moeglich")
        self.assertIn("GraphToken401:invalid_client:AADSTS7000215", ctx.exception.meldung)

    def test_versandlauf_sendet_ueber_graph_und_wiederholt_bei_429(self):
        m = self.graph_firma()
        self.abo(m, "a@beispiel.de")
        newsletter.testliste_setzen(m, ["t@beispiel.de"])
        with mock.patch.object(mailer.requests, "post", side_effect=Server()):
            self.freigegeben(m, "abonnenten")
        server = Server(senden=[fehler_antwort(429, "ApplicationThrottled")])
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            newsletter.lauf()
        self.assertEqual(len(server.sendeaufrufe()), 1)
        with newsletter.db.verbindung() as c:
            zeile = c.execute("SELECT status FROM empfaenger ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(zeile["status"], "queued")                                          # bleibt in der Warteschlange, wird spaeter erneut versucht


class TestRouten(RoutenBasis):
    def graph_firma(self):
        m = self.mandant("hilo")
        mandanten.versand_setzen(m["id"], {"versandmodus": "graph", "graph_tenant": TENANT, "graph_client_id": CLIENT, "graph_client_geheimnis": GEHEIM, "graph_benutzer": POSTFACH}, "t")
        return m

    def setUp(self):
        super().setUp()
        mailer.graph_cache_leeren()
        self.addCleanup(mailer.graph_cache_leeren)

    def test_pruefen_ueber_die_betreiber_route(self):
        m = self.graph_firma()
        server = Server(token=[token_ok(jwt())])
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            r = self.anfrage("post", "/mandanten/%d/versand/graph-pruefen" % m["id"])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        j = r.get_json()
        self.assertEqual((j["ok"], j["token"], j["mail_send"]), (True, True, True))
        text = r.get_data(as_text=True)
        for geheim in (GEHEIM, jwt()):
            self.assertNotIn(geheim, text)
        self.assertEqual(server.sendeaufrufe(), [])

    def test_unbekannte_firma_404_und_ohne_anmeldung_gesperrt(self):
        self.assertEqual(self.anfrage("post", "/mandanten/99999/versand/graph-pruefen").status_code, 404)
        self.c.delete_cookie("bst_session")
        self.assertIn(self.c.post("/api/v1/betreiber/mandanten/1/versand/graph-pruefen").status_code, (401, 403))

    def test_zugangsdaten_aendern_ueber_die_route_verwirft_den_token(self):
        m = self.graph_firma()
        server = Server(token=[token_ok(jwt()), token_ok(jwt())])
        with mock.patch.object(mailer.requests, "post", side_effect=server):
            mailer.graph_pruefen(mandanten.lesen(m["id"]))
            r = self.anfrage("put", "/mandanten/%d/versand" % m["id"], json={"graph_client_geheimnis": "neu-neu-neu"})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            self.assertNotIn("neu-neu-neu", r.get_data(as_text=True))
            mailer.senden(mandanten.lesen(m["id"]), "a@beispiel.de", "B", "T", "<p>T</p>")
        self.assertEqual(len(server.tokenaufrufe()), 2)

    def test_put_versand_mit_graph_modus_ohne_felder_wird_abgelehnt(self):
        m = self.mandant("hilo")
        r = self.anfrage("put", "/mandanten/%d/versand" % m["id"], json={"versandmodus": "graph"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
