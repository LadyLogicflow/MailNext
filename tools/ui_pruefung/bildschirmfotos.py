"""Bildschirmfotos der Betreiber-Oberflaeche in echtem Chromium (Playwright) gegen einen lokalen MailNext-Server mit erfundenen Testdaten.

Aufruf (Repository-Wurzel):  PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python tools/ui_pruefung/bildschirmfotos.py <Zielordner> [Praefix]
Zeigt Mandantenliste, Newsletter-Reiter (leer und mit Entwuerfen), Testliste, Abonnenten, Editor. Keine echten Daten, kein Versand, Anmeldung per Test-Ersatz.
Voraussetzung: pip install playwright==1.64.0 (und ein Chromium unter PLAYWRIGHT_BROWSERS_PATH). Nicht Teil des Gates."""
import json
import os
import sys
import tempfile
import threading
from unittest import mock

# Nur fuer diese Fotos: Hauptschluessel und Datenordner aus dem Test-Muster (nichts davon ist ein echter Wert)
os.environ.setdefault("MAILNEXT_HAUPTSCHLUESSEL", "x" * 40 + "-nur-fuer-bildschirmfotos")
os.environ.setdefault("MAILNEXT_DATEN", tempfile.mkdtemp(prefix="mailnext-fotos-"))
WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, WURZEL)
sys.path.insert(0, os.path.join(WURZEL, "tests"))

import betreiber_auth  # noqa: E402
import db  # noqa: E402
import mandanten  # noqa: E402
import newsletter  # noqa: E402
import schluessel  # noqa: E402
from app import create_app  # noqa: E402

PORT = 8765
ROLLEN = [{"wert": "verein", "label": "Verein"}, {"wert": "beratungsstelle", "label": "Beratungsstelle"}]
INTERESSEN = [{"wert": "sortnext", "label": "SortNext"}, {"wert": "booknext", "label": "BookNext"}]


def vorbereiten():
    """Ein Mandant 'BSt Next GmbH' mit vier Abonnentinnen, einer Testadresse und (auf Wunsch) Entwuerfen."""
    d = {"absender_name": "BSt Next GmbH", "absender_adresse": "news@bst-next.test", "rollen": ROLLEN, "interessen": INTERESSEN,
         "impressum_url": "https://bst-next.test/impressum", "datenschutz_url": "https://bst-next.test/datenschutz",
         "firmenangaben": "BSt Next GmbH, Reuschenberger Strasse 11, 41472 Neuss"}
    m = mandanten.anlegen("bstnext", "BSt Next GmbH", d, "test")
    mandanten.einwilligung_anlegen(m["id"], "EINW-1", "Ich willige in den Newsletter ein.")
    mandanten.versand_setzen(m["id"], {"versandmodus": "datei"}, "test")
    m = mandanten.lesen(m["id"])
    for adresse, tags in (("anna@beispiel.test", ["Spender"]), ("bernd@beispiel.test", ["Spender", "Verein A"]), ("clara@beispiel.test", ["Verein A"]), ("dirk@beispiel.test", [])):
        with db.verbindung() as c:
            c.execute("INSERT INTO abonnent(mandant_id, email, email_hmac, status, rolle, interessen, einwilligung_version, angemeldet_am, bestaetigt_am, nonce, tags) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (m["id"], adresse, schluessel.email_hmac(m["id"], adresse), "bestaetigt", "verein", json.dumps(["sortnext"]), "EINW-1",
                                                         "2026-11-01T00:00:00Z", "2026-11-01T00:01:00Z", schluessel.neue_nonce(), json.dumps(tags)))
    newsletter.testliste_setzen(m, ["ceb@bst-next.test"])
    return m


def entwuerfe_anlegen(m):
    e1 = newsletter.anlegen(m, "Neues aus dem November", "Liebe Leserinnen und Leser,\n\nhier die Neuigkeiten.", "abonnenten", {"tags": ["Spender"]})
    e2 = newsletter.anlegen(m, "Einladung zum Webinar", "Wir laden Sie herzlich ein.", "testliste", {})
    e3 = newsletter.anlegen(m, "Jahresrueckblick 2025", "Ein Rueckblick.", "abonnenten", {})
    with db.verbindung() as c:
        c.execute("UPDATE entwurf SET status='fertig' WHERE id=?", (e3["id"],))
        # ein bereits freigegebener, fuer spaeter geplanter Entwurf (0.9.2)
        from datetime import datetime, timedelta, timezone
        c.execute("UPDATE entwurf SET status='freigegeben', geplant_ab=? WHERE id=?",
                  ((datetime.now(timezone.utc) + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%SZ"), e2["id"]))
    return e1, e2, e3


def layout_entwurf_anlegen(m):
    """Ein Layout-Entwurf mit Text links und Bild rechts (0.9.4: mit Aufteilung 2:1, soweit der Stand sie kennt); gibt (Entwurf, Adresse der Browser-Ansicht) zurueck."""
    import io
    import bilder
    import layout
    from PIL import Image
    puffer = io.BytesIO()
    Image.new("RGB", (800, 600), (30, 74, 138)).save(puffer, "JPEG")
    import mailer
    mock.patch.object(mailer, "_basis", return_value="http://127.0.0.1:%d" % PORT).start()      # nur fuer diese Fotos: Bilder und Ansicht vom lokalen Testserver
    logo = Image.new("RGB", (1200, 240), (255, 255, 255))                                       # breites Beispiel-Logo (Navy-Balken mit Lime-Streifen)
    from PIL import ImageDraw
    zeichner = ImageDraw.Draw(logo)
    zeichner.rectangle([0, 60, 1200, 180], fill=(11, 37, 69))
    zeichner.rectangle([0, 180, 1200, 196], fill=(163, 230, 53))
    logo_puffer = io.BytesIO()
    logo.save(logo_puffer, "PNG")
    logo_bild = bilder.speichern(mandanten.lesen(m["id"]), logo_puffer.getvalue(), "Beispiel-Logo")
    mandanten.aendern(m["id"], design={"logo_bild_id": logo_bild["id"]})
    m = mandanten.lesen(m["id"])
    bild = bilder.speichern(m, puffer.getvalue(), "Beispielbild")
    absatz = "<p>Liebe Leserinnen und Leser, hier stehen die Neuigkeiten des Monats. Der Text steht links und nimmt den groesseren Teil der Breite ein, damit er gut lesbar bleibt.</p>"
    blocks = {"version": 2, "balken": {"text": "Neues aus dem Dezember", "url": None},
              "spalten": {"links": [{"typ": "text", "text_html": absatz}, {"typ": "text", "text_html": absatz}], "rechts": [{"typ": "bild", "bild_id": bild["id"], "alt": "Beispielbild", "bildunterschrift": "Ein Beispielbild"}]}}
    if hasattr(layout, "TEILUNGEN"):
        blocks["teilung"] = "2:1"
    e = newsletter.anlegen(m, "Layout-Beispiel", None, "testliste", {}, format="layout", blocks=blocks)
    return e, newsletter.ansicht_adresse(m, newsletter._ansicht_kennung(newsletter._zeile(m["id"], e["id"])))


def main(ziel, praefix=""):
    from playwright.sync_api import sync_playwright
    from werkzeug.serving import make_server
    os.makedirs(ziel, exist_ok=True)
    verz = tempfile.TemporaryDirectory()
    app = create_app(os.path.join(verz.name, "t.db"))
    m = vorbereiten()
    server = make_server("127.0.0.1", PORT, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    patcher = mock.patch.object(betreiber_auth, "_bei_sortnext_fragen", return_value={"email": "catrin@bst-next.de", "betreiber": True})
    patcher.start()
    basis = "http://127.0.0.1:%d/betreiber/" % PORT

    def foto(seite, name):
        # Fensterhoehe auf die Seitenhoehe stellen, damit feste Leisten (sticky) am echten Seitenende stehen und nicht mitten im Bild
        breite = seite.viewport_size["width"]
        hoehe = seite.viewport_size["height"]
        seite.set_viewport_size({"width": breite, "height": min(max(hoehe, seite.evaluate("document.documentElement.scrollHeight")), 6000)})
        seite.wait_for_timeout(150)
        seite.screenshot(path=os.path.join(ziel, praefix + name + ".png"))
        seite.set_viewport_size({"width": breite, "height": hoehe})
        print("Foto:", praefix + name + ".png", flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        ctx.add_cookies([{"name": "bst_session", "value": "tok", "url": "http://127.0.0.1:%d" % PORT}])
        s = ctx.new_page()
        s.goto(basis)
        s.wait_for_timeout(900)
        foto(s, "01-mandantenliste")
        s.get_by_text("BSt Next GmbH").first.click()
        s.wait_for_timeout(900)
        foto(s, "02-firma-newsletter-erste-seite")
        s.locator("#main").get_by_role("button", name="Einstellungen", exact=True).first.click()
        s.wait_for_timeout(700)
        foto(s, "02a-einstellungen-kacheln")
        s.locator(".kachel", has_text="Farben").first.click()
        s.wait_for_timeout(700)
        foto(s, "02b-einstellungen-farben")
        s.locator("#main").get_by_role("button", name="Einstellungen", exact=True).first.click()
        s.wait_for_timeout(500)
        s.locator(".kachel", has_text="Rollen").first.click()
        s.wait_for_timeout(700)
        foto(s, "02c-einstellungen-rollen")
        s.locator("#main").get_by_role("button", name="Einstellungen", exact=True).first.click()
        s.wait_for_timeout(500)
        s.locator(".kachel", has_text="Allgemein").first.click()
        s.wait_for_timeout(700)
        foto(s, "02d-einstellungen-allgemein")
        s.get_by_role("button", name="Newsletter").first.click()
        s.wait_for_timeout(900)
        foto(s, "03-newsletter-leer")
        entwuerfe_anlegen(m)
        s.get_by_role("button", name="Abonnenten").first.click()
        s.wait_for_timeout(700)
        foto(s, "05-abonnenten")
        s.get_by_role("button", name="Newsletter").first.click()
        s.wait_for_timeout(1200)
        foto(s, "04-newsletter-mit-entwuerfen")
        s.get_by_text("Neues aus dem November").first.click()
        s.wait_for_timeout(1200)
        foto(s, "06-editor")
        s.get_by_role("button", name="Freigeben & Versenden").first.click()
        s.wait_for_timeout(700)
        s.get_by_label("Zu bestimmtem Zeitpunkt").check()
        s.get_by_label("Datum und Uhrzeit (Berliner Zeit)").fill("2026-12-01T09:30")
        s.wait_for_timeout(300)
        foto(s, "12-freigabe-panel")
        for nr, reiter in (("07", "Versand"), ("08", "Import"), ("09", "Bilder"), ("10", "KI")):
            haupt = s.locator("#main")
            if reiter == "Versand":
                haupt.get_by_role("button", name="Versand", exact=True).first.click()
            elif reiter == "Import":
                haupt.get_by_role("button", name="Abonnenten", exact=True).first.click()
                s.wait_for_timeout(500)
                haupt.get_by_role("button", name="Import", exact=True).first.click()
            else:
                haupt.get_by_role("button", name="Einstellungen", exact=True).first.click()
                s.wait_for_timeout(500)
                s.locator(".kachel", has_text=reiter).first.click()
            s.wait_for_timeout(900)
            foto(s, nr + "-" + reiter.lower())
        # 0.9.4: Layout-Entwurf, oeffentliche Browser-Ansicht und Editor mit Spaltenbreite
        layout_e, ansicht_url = layout_entwurf_anlegen(m)
        a = ctx.new_page()
        a.goto(ansicht_url)
        a.wait_for_timeout(900)
        foto(a, "13-ansicht-oeffentlich")
        s.goto(basis)
        s.wait_for_timeout(700)
        s.get_by_text("BSt Next GmbH").first.click()
        s.wait_for_timeout(700)
        s.get_by_role("button", name="Newsletter", exact=True).first.click()
        s.wait_for_timeout(900)
        s.get_by_text("Layout-Beispiel").first.click()
        s.wait_for_timeout(1500)
        foto(s, "14-editor-layout")
        # schmaler Bildschirm (Telefon)
        t = browser.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2)
        t.add_cookies([{"name": "bst_session", "value": "tok", "url": "http://127.0.0.1:%d" % PORT}])
        k = t.new_page()
        k.goto(basis)
        k.wait_for_timeout(700)
        k.get_by_text("BSt Next GmbH").first.click()
        k.wait_for_timeout(700)
        k.get_by_role("button", name="Newsletter", exact=True).first.click()
        k.wait_for_timeout(1000)
        foto(k, "11-telefon-newsletter")
        browser.close()
    patcher.stop()
    server.shutdown()
    verz.cleanup()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/mn-fotos", sys.argv[2] if len(sys.argv) > 2 else "")
