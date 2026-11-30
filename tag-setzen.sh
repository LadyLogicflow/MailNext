#!/bin/bash
# Setzt einen Versions-Tag NUR, wenn die Datei VERSION genau diese Version nennt (v0.9.8, catrin 30.11.2026: einheitlich fuer alle Produkte).
# Aufruf:  ./tag-setzen.sh 0.9.9 "MailNext v0.9.9: Kurzbeschreibung"
# Der Tag wird nur angelegt; gepusht wird ausdruecklich von Hand:  git push origin main v0.9.9
set -euo pipefail
cd "$(dirname "$0")"
version="${1:-}"
nachricht="${2:-}"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || [ -z "$nachricht" ]; then
  echo "Aufruf: $0 <x.y.z> \"<Tag-Nachricht>\"" >&2
  exit 2
fi
datei="$(tr -d '[:space:]' < VERSION)"
if [ "$datei" != "$version" ]; then
  echo "FEHLER: VERSION sagt '$datei', der Tag soll '$version' sein. Erst VERSION anpassen und committen." >&2
  exit 1
fi
if [ -n "$(git status --porcelain)" ]; then
  echo "FEHLER: Es gibt uncommittete Aenderungen. Erst committen, dann taggen." >&2
  exit 1
fi
if git rev-parse -q --verify "refs/tags/v$version" > /dev/null; then
  echo "FEHLER: Tag v$version gibt es schon (bestehende Tags werden nicht verschoben)." >&2
  exit 1
fi
git tag -a "v$version" -m "$nachricht"
echo "Tag v$version angelegt auf $(git rev-parse --short HEAD). Push von Hand: git push origin main v$version"
