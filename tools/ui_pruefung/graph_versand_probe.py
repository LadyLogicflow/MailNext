"""Chromium-Probe des Versandformulars, Modus 'Microsoft 365 (Graph)' (v0.10.0). Erfundene Daten, Anmeldung per Test-Ersatz, Microsoft per Mock: es geht nichts raus.

Aufruf (Repository-Wurzel):  PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python tools/ui_pruefung/graph_versand_probe.py <Zielordner>   (nicht Teil des Gates)"""
import base64
import json
import os
import sys
import tempfile
import threading
from unittest import mock

os.environ["MAILNEXT_HAUPTSCHLUESSEL"] = "x" * 40 + "-nur-fuer-probe"
os.environ["MAILNEXT_DATEN"] = tempfile.mkdtemp(prefix="mailnext-probe-")
WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, WURZEL)

import betreiber_auth  # noqa: E402
import mailer  # noqa: E402
import mandanten  # noqa: E402
from app import create_app  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 8767
ZIEL = sys.argv[1]
os.makedirs(ZIEL, exist_ok=True)
TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class Antwort:
    def __init__(self, status, daten):
        self.status_code, self._d = status, daten

    def json(self):
        return self._d


def jwt(rollen):
    teile = [base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip("=") for x in ({"alg": "RS256"}, {"roles": rollen})]
    return "%s.%s.sig" % tuple(teile)


SZENARIO = {"antwort": None}


def falscher_post(url, **kw):
    return SZENARIO["antwort"]


verz = tempfile.TemporaryDirectory()
app = create_app(os.path.join(verz.name, "t.db"))
d = {"absender_name": "Testfirma", "absender_adresse": "news@testfirma.test", "rollen": [], "interessen": [], "impressum_url": "https://t.test/i", "datenschutz_url": "https://t.test/d", "firmenangaben": "Testfirma"}
m = mandanten.anlegen("testfirma", "Testfirma", d, "test")
mandanten.einwilligung_anlegen(m["id"], "EINW-1", "Ich willige in den Newsletter ein.")
mandanten.versand_setzen(m["id"], {"versandmodus": "datei"}, "test")
server = make_server("127.0.0.1", PORT, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
mock.patch.object(betreiber_auth, "_bei_sortnext_fragen", return_value={"email": "catrin@bst-next.test", "betreiber": True}).start()
mock.patch.object(mailer.requests, "post", side_effect=falscher_post).start()

SICHTBAR = """() => ({smtp: document.getElementById('smtp-fields').getBoundingClientRect().height > 0, graph: document.getElementById('graph-fields').getBoundingClientRect().height > 0,
  scrollt: document.documentElement.scrollWidth > window.innerWidth + 1,
  ausserhalb: [...document.querySelectorAll('main button, main input, main select')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1); }).map(e => e.id || e.textContent.trim().slice(0, 20))})"""

with sync_playwright() as p:
    b = p.chromium.launch()
    for breite, hoehe in ((1440, 900), (390, 844)):
        ctx = b.new_context(viewport={"width": breite, "height": hoehe})
        ctx.add_cookies([{"name": "bst_session", "value": "tok", "url": "http://127.0.0.1:%d" % PORT}])
        s = ctx.new_page()
        fehler = []
        s.on("pageerror", lambda e: fehler.append(str(e)))
        s.on("console", lambda msg: fehler.append(msg.text) if msg.type == "error" else None)
        s.goto("http://127.0.0.1:%d/betreiber/" % PORT)
        s.wait_for_timeout(900)
        s.locator("#main button", has_text="Testfirma").first.click()
        s.wait_for_timeout(900)
        s.locator("#main").get_by_role("button", name="Versand", exact=True).first.click()
        s.wait_for_timeout(900)
        print(breite, "Modi:", [t.strip() for t in s.locator('input[name=versandmodus]').evaluate_all("els => els.map(e => e.parentElement.textContent)")])
        print(breite, "DATEI:", json.dumps(s.evaluate(SICHTBAR)))
        s.get_by_label("MICROSOFT 365 (GRAPH)").check()
        print(breite, "GRAPH:", json.dumps(s.evaluate(SICHTBAR)))
        # speichern ohne Angaben: Fehlermeldung des Backends
        s.get_by_role("button", name="Speichern").first.click()
        s.wait_for_timeout(700)
        print(breite, "Speichern leer ->", s.locator("#versand-error").inner_text()[:90])
        s.fill("#graph_tenant", TENANT)
        s.fill("#graph_client_id", CLIENT)
        s.fill("#graph_client_geheimnis", "test-geheimnis")
        s.fill("#graph_benutzer", "direktion@hilo-neuss.de")
        s.screenshot(path="%s/graph-ausgefuellt-%d.png" % (ZIEL, breite), full_page=True)
        s.get_by_role("button", name="Speichern").first.click()
        s.wait_for_timeout(1200)
        print(breite, "gespeichert: Modus =", mandanten.versandmodus(m["id"]), "| gesetzt =", {k: v for k, v in mandanten.versand_zustand(m["id"])["graph_gesetzt"].items()})
        print(breite, "Neuaufbau:", json.dumps(s.evaluate(SICHTBAR)), "| Radio:", s.evaluate("() => document.querySelector('input[name=versandmodus]:checked').value"),
              "| Labels:", s.evaluate("() => [...document.querySelectorAll('#graph-fields label')].map(l => l.textContent)"))
        for name, antwort in (("ok", Antwort(200, {"access_token": jwt(["Mail.Send"]), "expires_in": 3599})),
                              ("ohne Rolle", Antwort(200, {"access_token": jwt(["User.Read.All"]), "expires_in": 3599})),
                              ("falsches Geheimnis", Antwort(401, {"error": "invalid_client", "error_description": "AADSTS7000215: bad"})),
                              ("Tenant unbekannt", Antwort(400, {"error": "invalid_request", "error_description": "AADSTS90002: nope"}))):
            SZENARIO["antwort"] = antwort
            s.click("#graph-pruefen")
            for _ in range(40):                                                              # CSP (script-src 'self') erlaubt kein wait_for_function mit Text
                s.wait_for_timeout(200)
                if not s.locator("#graph-pruef-ergebnis").inner_text().startswith("Prüfe"):
                    break
            print(breite, "Prüfen [%s]:" % name, s.locator("#graph-pruef-ergebnis").inner_text()[:150], "| Klasse:", s.locator("#graph-pruef-ergebnis").get_attribute("class"))
        s.screenshot(path="%s/graph-pruefen-%d.png" % (ZIEL, breite), full_page=True)
        print(breite, "Mess:", json.dumps(s.evaluate(SICHTBAR)))
        s.get_by_label("SMTP", exact=True).check()
        print(breite, "zurück auf SMTP:", json.dumps(s.evaluate(SICHTBAR)))
        print(breite, "Konsolenfehler:", fehler)
        ctx.close()
    b.close()
server.shutdown()
