"""Mailversand je Mandant. Standard ist 'aus': ohne ausdrückliche Einstellung geht keine einzige Mail hinaus.

Modi (je Mandant, mandanten.versandmodus):
- aus:   es wird nichts gesendet; das Ergebnis lautet 'aus'.
- datei: die Mail wird als .eml unter <Daten>/ausgang/<slug>/ abgelegt (Test auf dem Pi, Dateien werden nach 7 Tagen gelöscht).
- smtp:  Versand über das SMTP-Konto des Mandanten (verschlüsselt gespeichert). Fehlt etwas, wird nichts gesendet.
- graph:  Versand über Microsoft Graph (HTTPS, Anwendungsberechtigung Mail.Send, Zugriffstoken per Client-Credentials, Zwischenspeicher im Arbeitsspeicher). Die Mail geht als
  vollstaendige MIME-Nachricht (alle Kopfzeilen inkl. List-Unsubscribe/One-Click bleiben, anders als beim JSON-Weg, der nur x-Kopfzeilen kennt).
Kein Tracking-Pixel, Links bleiben unverändert."""
import base64
import hashlib
import html
import json
import logging
import os
import re
import secrets
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from datetime import datetime, timezone
from urllib.parse import quote

import requests

import config
import mandanten

LOG = logging.getLogger("mailnext.mailer")
AUFBEWAHRUNG_DATEI_TAGE = 7
GRAPH_TOKEN_URL = "https://login.microsoftonline.com/%s/oauth2/v2.0/token"
GRAPH_SENDEN_URL = "https://graph.microsoft.com/v1.0/users/%s/sendMail"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
GRAPH_TIMEOUT = 20
GRAPH_TOKEN_PUFFER = 300                      # Sekunden vor Ablauf wird neu geholt


def _basis(mandant: dict) -> str:
    return (mandant["design"].get("basis_url") or config.basis_url()).rstrip("/")


def link_bestaetigen(mandant: dict, token: str) -> str:
    return "%s/%s/newsletter/bestaetigen/%s" % (_basis(mandant), mandant["slug"], token)


def link_einstellungen(mandant: dict, persoenliches_token: str) -> str:
    return "%s/%s/newsletter/einstellungen?t=%s" % (_basis(mandant), mandant["slug"], persoenliches_token)


def _fusszeile_text(mandant: dict) -> str:
    d = mandant["design"]
    zeilen = []
    if d["firmenangaben"]:
        zeilen.append(d["firmenangaben"])
    if d["impressum_url"]:
        zeilen.append("Impressum: " + d["impressum_url"])
    if d["datenschutz_url"]:
        zeilen.append("Datenschutz: " + d["datenschutz_url"])
    return "\n".join(zeilen)


def _fusszeile_html(mandant: dict) -> str:
    d = mandant["design"]
    teile = []
    if d["firmenangaben"]:
        teile.append(html.escape(d["firmenangaben"]).replace("\n", "<br>"))
    links = []
    if d["impressum_url"]:
        links.append('<a href="%s" style="color:%s">Impressum</a>' % (html.escape(d["impressum_url"], quote=True), d["farbe_primaer"]))
    if d["datenschutz_url"]:
        links.append('<a href="%s" style="color:%s">Datenschutz</a>' % (html.escape(d["datenschutz_url"], quote=True), d["farbe_primaer"]))
    if links:
        teile.append(" · ".join(links))
    return "<br>".join(teile)


def html_rahmen(mandant: dict, titel: str, inhalt_html: str) -> str:
    """E-Mail-HTML im Design des Mandanten (nur Inline-Stil, wie Mailprogramme es brauchen)."""
    d = mandant["design"]
    schrift = mandanten.SCHRIFTEN[d["schrift"]]
    import layout                                                    # gemeinsamer Kopf mit den Layout-Mails (catrin #19144)
    kopf = layout.kopf_html(mandant)
    return ('<!doctype html><html lang="de"><head><meta charset="utf-8"><title>%s</title></head>'
            '<body style="margin:0;background:%s;font-family:%s;color:%s">'
            '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">'
            '<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%%;background:#ffffff;border-radius:8px;overflow:hidden">'
            '%s'
            '<tr><td style="padding:24px;font-size:16px;line-height:1.5">%s</td></tr>'
            '<tr><td style="padding:16px 24px;border-top:1px solid #e5e7eb;font-size:12px;color:#6b7280;line-height:1.5">%s</td></tr>'
            '</table></td></tr></table></body></html>'
            % (html.escape(titel), d["farbe_hintergrund"], schrift, d["farbe_text"], kopf, inhalt_html, _fusszeile_html(mandant)))


def bestaetigungsmail(mandant: dict, token: str) -> tuple[str, str, str]:
    """(Betreff, Text, HTML) der Double-Opt-in-Mail."""
    d = mandant["design"]
    betreff = (d["betreff_bestaetigung"] or "Bitte bestätigen Sie Ihre Anmeldung zum Newsletter von {name}").replace("{name}", mandant["name"])
    url = link_bestaetigen(mandant, token)
    text = ("Guten Tag,\n\nSie (oder jemand mit Ihrer E-Mail-Adresse) haben sich zum Newsletter von %s angemeldet.\n"
            "Bitte bestätigen Sie die Anmeldung mit diesem Link (gültig 48 Stunden):\n\n%s\n\n"
            "Wenn Sie sich nicht angemeldet haben, ignorieren Sie diese Nachricht. Dann passiert nichts und Sie erhalten keine weiteren Mails.\n\n%s\n"
            % (mandant["name"], url, _fusszeile_text(mandant)))
    knopf = ('<p style="margin:24px 0"><a href="%s" style="background:%s;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:6px;display:inline-block">'
             'Anmeldung bestätigen</a></p>' % (html.escape(url, quote=True), d["farbe_primaer"]))
    inhalt = ("<p>Guten Tag,</p><p>Sie (oder jemand mit Ihrer E-Mail-Adresse) haben sich zum Newsletter von <b>%s</b> angemeldet. "
              "Bitte bestätigen Sie die Anmeldung (der Link gilt 48 Stunden):</p>%s"
              '<p style="font-size:13px;color:#6b7280">Funktioniert der Knopf nicht? Kopieren Sie diesen Link in den Browser:<br>%s</p>'
              "<p>Wenn Sie sich nicht angemeldet haben, ignorieren Sie diese Nachricht. Dann passiert nichts.</p>"
              % (html.escape(mandant["name"]), knopf, html.escape(url)))
    return betreff, text, html_rahmen(mandant, betreff, inhalt)


def _nachricht(mandant: dict, an: str, betreff: str, text: str, html_text: str, header: dict | None) -> EmailMessage:
    d = mandant["design"]
    m = EmailMessage()
    m["From"] = formataddr((d["absender_name"] or mandant["name"], d["absender_adresse"]))
    m["To"] = an
    m["Subject"] = betreff
    m["Date"] = format_datetime(datetime.now(timezone.utc))
    m["Message-ID"] = make_msgid(domain=d["absender_adresse"].split("@", 1)[1])
    for k, v in (header or {}).items():
        m[k] = v
    m.set_content(text)
    m.add_alternative(html_text, subtype="html")
    return m


def _aufraeumen(verz) -> None:
    grenze = time.time() - AUFBEWAHRUNG_DATEI_TAGE * 86400
    for p in verz.glob("*.eml"):
        try:
            if p.stat().st_mtime < grenze:
                p.unlink()
        except OSError:
            pass


_LETZTER = threading.local()


def fehler_kurz(exc: BaseException) -> str:
    """Kurzbeschreibung eines Versandfehlers für Log und Antwort: Klassenname, bei Betriebssystemfehlern (OSError und Unterklassen wie ConnectionRefusedError, gaierror) zusätzlich
    ``[Errno <Nummer>: <Systemtext>]`` (z. B. OSError[Errno 101: Network is unreachable]). Nie Servertext, Adresse oder Dateipfad: SMTP-/TLS-Fehler bekommen nur den Namen
    (deren Text kann Servernamen oder Zertifikatsangaben enthalten), der Systemtext wird auf druckbare Zeichen und 80 Zeichen begrenzt; ``filename`` wird nie benutzt."""
    name = type(exc).__name__
    if isinstance(exc, (smtplib.SMTPException, ssl.SSLError)) or not isinstance(exc, OSError) or exc.errno is None:
        return name
    text = "".join(ch for ch in str(exc.strerror or "") if ch.isprintable())[:80]
    return "%s[Errno %s%s]" % (name, exc.errno, ": " + text if text else "")


def letzter_fehlertyp() -> str | None:
    """Name der Ausnahme (ohne Meldungstext, ohne Adresse) des letzten ``senden``-Aufrufs dieses Threads, wenn er 'fehler' ergab, sonst ``None``.
    Hilft der Oberfläche, die Ursache zu nennen (z. B. SMTPAuthenticationError), ohne dass Einzelheiten des Servers nach außen gehen."""
    return getattr(_LETZTER, "typ", None)


# ----- Microsoft Graph (v0.10.0) -----

class GraphTokenFehler(Exception):
    """Token konnte nicht geholt werden; ``typ`` ist ein kurzer, unbedenklicher Code (nie Geheimnis, Token, Adresse oder Servertext)."""

    def __init__(self, typ: str):
        super().__init__(typ)
        self.typ = typ


_TOKEN_CACHE: dict = {}                       # mandant_id -> (Token, Ablauf als Unix-Zeit, Fingerabdruck der Zugangsdaten); nur im Arbeitsspeicher
_TOKEN_SPERRE = threading.Lock()
_MS_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_AADSTS = re.compile(r"AADSTS\d{4,7}")


def graph_cache_leeren(mandant_id: int | None = None) -> None:
    with _TOKEN_SPERRE:
        if mandant_id is None:
            _TOKEN_CACHE.clear()
        else:
            _TOKEN_CACHE.pop(int(mandant_id), None)


def _graph_token(mandant_id: int, z: dict, neu: bool = False) -> tuple[str, float]:
    """Zugriffstoken per Client-Credentials (Scope https://graph.microsoft.com/.default). Zwischenspeicher je Firma, Erneuerung 5 Minuten vor Ablauf; geaenderte
    Zugangsdaten (Fingerabdruck) oder ``neu`` verwerfen ihn. Gibt (Token, Ablaufzeit) zurueck, wirft ``GraphTokenFehler``."""
    abdruck = hashlib.sha256("\x00".join((z["graph_tenant"], z["graph_client_id"], z["graph_client_geheimnis"])).encode("utf-8")).hexdigest()
    with _TOKEN_SPERRE:
        jetzt = time.time()
        gemerkt = _TOKEN_CACHE.get(int(mandant_id))
        if gemerkt and not neu and gemerkt[2] == abdruck and gemerkt[1] - GRAPH_TOKEN_PUFFER > jetzt:
            return gemerkt[0], gemerkt[1]
        try:
            antwort = requests.post(GRAPH_TOKEN_URL % z["graph_tenant"], data={"grant_type": "client_credentials", "client_id": z["graph_client_id"],
                                                                                   "client_secret": z["graph_client_geheimnis"], "scope": GRAPH_SCOPE}, timeout=GRAPH_TIMEOUT)
        except requests.RequestException as exc:
            raise GraphTokenFehler("GraphToken-" + fehler_kurz(exc)) from None
        try:
            daten = antwort.json()
        except ValueError:
            daten = {}
        if not isinstance(daten, dict):
            daten = {}
        if antwort.status_code != 200 or not isinstance(daten.get("access_token"), str) or not daten["access_token"]:
            code = daten.get("error") if isinstance(daten.get("error"), str) and _MS_CODE.match(daten["error"]) else None
            nummer = _AADSTS.search(str(daten.get("error_description") or ""))
            raise GraphTokenFehler("GraphToken%d%s%s" % (antwort.status_code, ":" + code if code else "", ":" + nummer.group(0) if nummer else ""))
        try:
            gueltig = int(daten.get("expires_in"))
        except (TypeError, ValueError):
            gueltig = 3599
        ablauf = jetzt + max(60, gueltig)
        _TOKEN_CACHE[int(mandant_id)] = (daten["access_token"], ablauf, abdruck)
        return daten["access_token"], ablauf


#: Fehlercodes von Graph/Exchange, die eine ungueltige Empfaengeradresse meinen (dauerhaft unzustellbar); alles andere ist ein wiederholbarer 'fehler'
_GRAPH_EMPFAENGER_CODES = {"ErrorInvalidRecipients", "ErrorRecipientNotFound", "ErrorInvalidSmtpAddress", "ErrorInvalidRecipient"}


def _senden_graph(mandant: dict, an: str, betreff: str, text: str, html_text: str, header: dict | None) -> str:
    """Eine Mail ueber Graph: POST /users/<Postfach>/sendMail mit der vollstaendigen MIME-Nachricht (Content-Type text/plain, base64). Erfolg = 202.
    Bei 401 wird EINMAL ein neues Token geholt und wiederholt. Gibt dieselben Ergebnisse wie ``senden`` zurueck; Adresse, Servertext, Token und Geheimnis
    gehen nie in Log oder Fehlertyp (nur ``GraphHTTP<Status>[:<Fehlercode>]`` bzw. ``GraphToken...``)."""
    z = mandanten.graph_lesen(mandant["id"])
    if not all(z.get(f) for f in mandanten.GRAPH_FELDER):
        return "konfiguration_fehlt"
    roh = base64.b64encode(bytes(_nachricht(mandant, an, betreff, text, html_text, header))).decode("ascii")
    url = GRAPH_SENDEN_URL % quote(z["graph_benutzer"], safe="@")
    antwort = None
    for versuch in (0, 1):
        try:
            token, _ablauf = _graph_token(mandant["id"], z, neu=bool(versuch))
        except GraphTokenFehler as exc:
            _LETZTER.typ = exc.typ
            LOG.warning("Mailversand fehlgeschlagen (Mandant %s, %s)", mandant["slug"], exc.typ)
            return "fehler"
        try:
            antwort = requests.post(url, headers={"Authorization": "Bearer " + token, "Content-Type": "text/plain"}, data=roh, timeout=GRAPH_TIMEOUT)
        except requests.RequestException as exc:
            _LETZTER.typ = fehler_kurz(exc)
            LOG.warning("Mailversand fehlgeschlagen (Mandant %s, %s)", mandant["slug"], _LETZTER.typ)
            return "fehler"
        if antwort.status_code == 401 and versuch == 0:
            continue
        break
    if antwort.status_code == 202:
        return "gesendet"
    try:
        daten = antwort.json()
    except ValueError:
        daten = {}
    fehler = daten.get("error") if isinstance(daten, dict) and isinstance(daten.get("error"), dict) else {}
    code = fehler.get("code") if isinstance(fehler.get("code"), str) and _MS_CODE.match(fehler["code"]) else None
    if antwort.status_code == 400 and code in _GRAPH_EMPFAENGER_CODES:
        return "abgelehnt"
    _LETZTER.typ = "GraphHTTP%d%s" % (antwort.status_code, ":" + code if code else "")
    LOG.warning("Mailversand fehlgeschlagen (Mandant %s, %s)", mandant["slug"], _LETZTER.typ)
    return "fehler"


def graph_pruefen(mandant: dict) -> dict:
    """'Verbindung pruefen' (ohne Mail): holt ein frisches Token und liest seine Berechtigungen (Rollen) aus. Postfach und Zugriffsrichtlinie lassen sich ohne Senden nicht pruefen
    (dafuer waere eine weitere Leseberechtigung noetig). Das Token selbst wird nie zurueckgegeben."""
    z = mandanten.graph_lesen(mandant["id"])
    fehlt = [f for f in mandanten.GRAPH_FELDER if not z.get(f)]
    if fehlt:
        return {"ok": False, "token": False, "mail_send": None, "fehler": "konfiguration_fehlt", "fehlt": fehlt}
    try:
        token, ablauf = _graph_token(mandant["id"], z, neu=True)
    except GraphTokenFehler as exc:
        return {"ok": False, "token": False, "mail_send": None, "fehler": exc.typ}
    rollen = None
    try:
        teile = token.split(".")
        nutzdaten = json.loads(base64.urlsafe_b64decode(teile[1] + "=" * (-len(teile[1]) % 4)).decode("utf-8"))
        roh = nutzdaten.get("roles")
        rollen = [r for r in roh if isinstance(r, str)] if isinstance(roh, list) else []
    except (IndexError, ValueError, UnicodeDecodeError, TypeError):
        rollen = None
    mail_send = None if rollen is None else "Mail.Send" in rollen
    return {"ok": mail_send is True, "token": True, "mail_send": mail_send, "rollen": rollen, "laeuft_ab_in": int(max(0, ablauf - time.time())),
            "fehler": None if mail_send is not False else "Mail.Send fehlt"}


def senden(mandant: dict, an: str, betreff: str, text: str, html_text: str, header: dict | None = None) -> str:
    """Gibt 'aus' | 'datei' | 'gesendet' | 'abgelehnt' | 'absender_fehlt' | 'konfiguration_fehlt' | 'fehler' zurück. Wirft nie; Adressen werden nicht protokolliert."""
    _LETZTER.typ = None
    modus = mandanten.versandmodus(mandant["id"])
    if modus == "aus":
        return "aus"
    if not mandant["design"]["absender_adresse"]:
        return "absender_fehlt"
    try:
        if modus == "graph":
            return _senden_graph(mandant, an, betreff, text, html_text, header)
        nachricht = _nachricht(mandant, an, betreff, text, html_text, header)
        if modus == "datei":
            verz = config.ausgang_verzeichnis() / mandant["slug"]
            verz.mkdir(parents=True, exist_ok=True)
            _aufraeumen(verz)
            pfad = verz / ("%019d-%s.eml" % (time.time_ns(), secrets.token_hex(3)))        # Name sortiert nach Zeit
            fd = os.open(str(pfad), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(bytes(nachricht))
            return "datei"
        e = mandanten.versand_lesen(mandant["id"])
        if not all(e.get(f) for f in mandanten.SMTP_FELDER):
            return "konfiguration_fehlt"
        kontext = ssl.create_default_context()
        if e["smtp_verschluesselung"] == "ssl":
            smtp = smtplib.SMTP_SSL(e["smtp_host"], int(e["smtp_port"]), timeout=20, context=kontext)
        else:
            smtp = smtplib.SMTP(e["smtp_host"], int(e["smtp_port"]), timeout=20)
            smtp.starttls(context=kontext)
        with smtp:
            smtp.login(e["smtp_benutzer"], e["smtp_passwort"])
            smtp.send_message(nachricht)
        return "gesendet"
    except smtplib.SMTPRecipientsRefused:                                          # harte Ablehnung der Adresse: dauerhaft unzustellbar
        return "abgelehnt"
    except Exception as exc:
        _LETZTER.typ = fehler_kurz(exc)
        LOG.warning("Mailversand fehlgeschlagen (Mandant %s, %s)", mandant["slug"], _LETZTER.typ)
        return "fehler"
