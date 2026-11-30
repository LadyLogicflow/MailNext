# Microsoft 365 (Graph) einrichten – Anleitung für den Administrator

MailNext sendet im Modus **Microsoft 365 (Graph)** über die Microsoft-Graph-Schnittstelle (HTTPS) mit einer **Anwendungsberechtigung**. Es gibt kein Passwort des Postfachs, nur eine App im Verzeichnis. Der Absender bleibt z. B. `direktion@hilo-neuss.de`.

> **Stand:** nach der Microsoft-Dokumentation geschrieben, **nicht an einem echten Tenant geprüft**. Bezeichnungen im Azure-Portal ändern sich gelegentlich; im Zweifel gilt die aktuelle Microsoft-Dokumentation. Ein erster echter Test (siehe Schritt 6) gehört zur Einrichtung.

## Was Sie am Ende in MailNext eintragen

| Feld in MailNext | Woher |
|---|---|
| Verzeichnis-ID (Tenant) | Schritt 1 |
| Anwendungs-ID (Client) | Schritt 1 |
| Client-Zugangsschlüssel | Schritt 2 (der **Wert**, nicht die Schlüssel-ID) |
| Postfach (Absender) | das Postfach, aus dem gesendet wird, z. B. `direktion@hilo-neuss.de` |

## Schritt 1: App registrieren

1. Microsoft Entra Admin Center (entra.microsoft.com) → **Identität → Anwendungen → App-Registrierungen → Neue Registrierung**.
2. Name z. B. „MailNext Versand“, Kontotyp **Nur Konten in diesem Organisationsverzeichnis** (einzelner Mandant), keine Umleitungs-URI nötig.
3. Auf der Übersichtsseite notieren: **Anwendungs-ID (Client)** und **Verzeichnis-ID (Mandant)**.

## Schritt 2: Client-Zugangsschlüssel erzeugen

1. In der App: **Zertifikate & Geheimnisse → Neuer geheimer Clientschlüssel**.
2. Beschreibung „MailNext“, Ablauf höchstens 24 Monate.
3. **Sofort den Wert kopieren** (er wird nur einmal angezeigt). Nicht die „Geheimnis-ID“ verwenden.
4. Ablaufdatum in den Kalender eintragen: Danach scheitert der Versand mit `invalid_client`. Zum Erneuern einen zweiten Schlüssel erzeugen, in MailNext eintragen, den alten löschen.

## Schritt 3: Berechtigung Mail.Send erteilen

1. In der App: **API-Berechtigungen → Berechtigung hinzufügen → Microsoft Graph → Anwendungsberechtigungen → Mail.Send**.
2. **Administratorzustimmung für <Organisation> erteilen** (dafür braucht es die Rolle „Globaler Administrator“ oder „Administrator für privilegierte Rollen“). Der Status muss grün „Erteilt“ zeigen.

> Wichtig: Eine Anwendungsberechtigung gilt zunächst für **alle Postfächer** des Verzeichnisses. Ohne Schritt 4 könnte die App als jede Person senden. Bitte Schritt 4 nicht auslassen.

## Schritt 4: Auf ein Postfach beschränken (Application Access Policy)

In Exchange Online PowerShell (`Connect-ExchangeOnline`):

1. Eine E-Mail-aktivierte Sicherheitsgruppe anlegen, die **nur** das Absender-Postfach enthält (z. B. „MailNext-Absender“).
2. Richtlinie anlegen:
   ```powershell
   New-ApplicationAccessPolicy -AppId <Anwendungs-ID> -PolicyScopeGroupId <Gruppen-Adresse> `
       -AccessRight RestrictAccess -Description "MailNext darf nur als direktion@hilo-neuss.de senden"
   ```
3. Prüfen:
   ```powershell
   Test-ApplicationAccessPolicy -Identity direktion@hilo-neuss.de -AppId <Anwendungs-ID>   # AccessCheckResult: Granted
   Test-ApplicationAccessPolicy -Identity jemand.anderes@hilo-neuss.de -AppId <Anwendungs-ID>   # Denied
   ```
4. Die Richtlinie wirkt nach Microsoft-Angaben mit Verzögerung (bis zu etwa 30 Minuten).

> Hinweis: Microsoft führt mit „RBAC for Applications“ einen neueren Weg für dieselbe Einschränkung ein. Welcher Weg in Ihrem Verzeichnis aktuell empfohlen ist, bitte in der Microsoft-Dokumentation zu „Mail.Send einschränken“ nachsehen.

## Schritt 5: Postfach

Das Absender-Postfach muss in Exchange Online existieren (Benutzerpostfach mit Lizenz oder freigegebenes Postfach). Die Absenderadresse im MailNext-Design muss zu diesem Postfach passen.

## Schritt 6: In MailNext einrichten und prüfen

1. MailNext → Firma → **Versand** → Modus **MICROSOFT 365 (GRAPH)** → die vier Felder eintragen → **Speichern**. (Auf dem Server alternativ: `python manage.py graph <slug> <tenant-id> <client-id> <postfach>`, der Schlüssel wird verdeckt abgefragt.)
2. **Verbindung prüfen**: holt ein Token und prüft die Berechtigung Mail.Send. Es wird keine Mail gesendet. (`python manage.py graph-pruefen <slug>`)
3. **Testmail** an die Testliste senden.
4. Die Testmail in Gmail öffnen → **Original anzeigen**: Die Kopfzeilen `List-Unsubscribe` und `List-Unsubscribe-Post` müssen vorhanden sein und auf MailNext zeigen (Abmelden im Mailprogramm muss bei MailNext ankommen). Fehlen sie, bitte melden, bevor an Abonnenten gesendet wird.

## Fehlercodes in MailNext

| Meldung | Bedeutung und Abhilfe |
|---|---|
| `GraphToken401:invalid_client` (`AADSTS7000215`) | Client-Zugangsschlüssel falsch, abgelaufen oder die Schlüssel-ID statt des Wertes eingetragen. Neuen Schlüssel erzeugen (Schritt 2). |
| `GraphToken400:invalid_request` (`AADSTS90002`) | Verzeichnis-ID (Tenant) unbekannt, vertippt. |
| `AADSTS700016` | Anwendungs-ID (Client) gibt es im Verzeichnis nicht. |
| `GraphToken-ConnectionError` / `-Timeout` | Microsoft vom Server nicht erreichbar: Netzwerk/Firewall (Ausgehend HTTPS 443 zu `login.microsoftonline.com` und `graph.microsoft.com`). |
| Prüfung: „Mail.Send fehlt“ | Berechtigung nicht hinzugefügt oder Administratorzustimmung fehlt (Schritt 3). |
| `GraphHTTP403:ErrorAccessDenied` | Berechtigung oder Application Access Policy lässt dieses Postfach nicht zu (Schritt 4, ggf. 30 Minuten warten). |
| `GraphHTTP404:…` | Postfach existiert nicht oder ist nicht für die Schnittstelle aktiviert (Schritt 5). |
| `GraphHTTP429:…` | Microsoft drosselt. MailNext versucht es später erneut. Versandrate senken. |
| `GraphHTTP401:InvalidAuthenticationToken` | Token abgelehnt, MailNext holt einmal ein neues; bleibt es dabei, Zugangsdaten prüfen. |

## Betriebshinweise

- Gesendete Mails erscheinen im Ordner **Gesendete Elemente** des Postfachs (bei der verwendeten MIME-Form speichert Microsoft sie dort). Bei großen Newslettern wächst das Postfach.
- Exchange Online begrenzt Postfächer (nach Microsoft-Angaben u. a. etwa 30 Nachrichten pro Minute und eine Tagesgrenze für Empfänger). Die Versandrate von MailNext (Standard 100 pro Stunde) liegt darunter.
- Der Client-Zugangsschlüssel steht verschlüsselt in der MailNext-Datenbank und wird nie angezeigt. Das Zugriffstoken liegt nur im Arbeitsspeicher und wird ca. 5 Minuten vor Ablauf erneuert.
