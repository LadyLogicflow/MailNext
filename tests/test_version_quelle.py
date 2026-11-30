"""Die Versionsangabe hat genau EINE Quelle: die Datei VERSION im Repo-Wurzelverzeichnis (v0.9.8, catrin 30.11.2026).

Anlass: in BookNext meldete die API nach einem Tag, der nur das Frontend aenderte, den alten Stand. Hier liest config.py die Datei beim Start (fehlt sie oder ist
sie ungueltig, startet der Dienst nicht); /health und /api/version zeigen diesen Wert."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import config
from tests.test_meilenstein_a import Basis

WURZEL = Path(__file__).resolve().parent.parent
VERSION_DATEI = WURZEL / "VERSION"


def _datei() -> str:
    return VERSION_DATEI.read_text(encoding="utf-8").strip()


class TestVersionQuelle(Basis):
    def test_datei_ist_gueltig(self):
        self.assertRegex(_datei(), r"^\d+\.\d+\.\d+$")

    def test_config_liest_die_datei(self):
        self.assertEqual(config.version(), _datei())
        self.assertEqual(config.VERSION, _datei())

    def test_keine_feste_versionszahl_im_quelltext(self):
        quelle = (WURZEL / "config.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'^VERSION\s*=\s*["\']', quelle, re.M), [])
        self.assertIn("VERSION = _version_lesen()", quelle)
        self.assertNotIn('return "unbekannt"', quelle)                       # kein stiller Rueckfall mehr

    def test_api_version_und_health_zeigen_die_datei(self):
        self.assertEqual(self.c.get("/api/version").get_json(), {"app": "mailnext", "version": _datei()})
        self.assertEqual(self.c.get("/health").get_json()["version"], _datei())

    def test_dockerfile_nimmt_die_datei_ins_image(self):
        zeilen = [z.strip() for z in (WURZEL / "Dockerfile").read_text(encoding="utf-8").splitlines()]
        self.assertTrue("COPY . ." in zeilen or "COPY VERSION ./" in zeilen, "VERSION muss im Image liegen")
        for name in (".dockerignore",):
            ignore = WURZEL / name
            if ignore.exists():
                self.assertNotIn("VERSION", [z.strip() for z in ignore.read_text(encoding="utf-8").splitlines()])


class TestLesen(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)

    def _schreiben(self, inhalt):
        pfad = os.path.join(self.ordner, "VERSION")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(inhalt)
        return pfad

    def test_liest_und_trimmt(self):
        self.assertEqual(config._version_lesen(self._schreiben("1.2.3\n")), "1.2.3")

    def test_fehlende_datei_ist_ein_lauter_fehler(self):
        with self.assertRaises(RuntimeError) as ctx:
            config._version_lesen(os.path.join(self.ordner, "gibt-es-nicht"))
        self.assertIn("fehlt", str(ctx.exception))

    def test_ungueltiger_inhalt_ist_ein_lauter_fehler(self):
        for inhalt in ("", "v1.2.3", "1.2", "1.2.3.4", "abc", "1.2.3-rc1"):
            with self.assertRaises(RuntimeError, msg=repr(inhalt)):
                config._version_lesen(self._schreiben(inhalt))


class TestTagPasstZurDatei(unittest.TestCase):
    """Steht auf dem geprueften Commit ein Versions-Tag, muss er zur Datei VERSION passen (greift, sobald nach dem Taggen getestet wird)."""

    def test_tag_am_aktuellen_commit_entspricht_der_datei(self):
        try:
            tag = subprocess.run(["git", "describe", "--tags", "--exact-match", "--match", "v[0-9]*.[0-9]*.[0-9]*", "HEAD"], cwd=WURZEL, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            self.skipTest("git nicht verfuegbar")
        if tag.returncode != 0:
            self.skipTest("HEAD traegt keinen Versions-Tag")
        if subprocess.run(["git", "status", "--porcelain", "--", "VERSION"], cwd=WURZEL, capture_output=True, text=True, timeout=20).stdout.strip():
            self.skipTest("VERSION ist gegenueber HEAD geaendert (noch nicht committet), der Tag gehoert zum alten Stand")
        self.assertEqual(tag.stdout.strip(), "v" + _datei(), "Tag und VERSION laufen auseinander")


if __name__ == "__main__":
    unittest.main()
