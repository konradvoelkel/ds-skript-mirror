#!/usr/bin/env python3
"""Legt das mitgelieferte Site-Template dort ab, wo `myst build` es erwartet.

`site.template: book-theme` laedt MyST bei jedem Lauf von
https://github.com/myst-templates/book-theme/archive/refs/heads/main.zip -- von einem
wandernden Branch. Am 2026-11-10 ist dort v2.0.0 erschienen, mit neuem Aufbau (`renderer/`
statt `build/`). mystmd 1.11.0 baut damit "erfolgreich", schreibt aber weder `build/` noch
`config.json` nach `_build/html`; gescheitert ist erst der pages-Job (Pipeline 185811,
`head_meta.py`: "public/config.json fehlt").

Ein lokaler Pfad in `myst.yml` hilft nicht: `site.template` wird als Template-*Name* gegen
api.mystmd.org aufgeloest. Was funktioniert, ist das Cache-Verzeichnis vorzubelegen -- dann
laedt MyST nichts nach. Dasselbe Verfahren wie in eidl-skript und eipy-skript
(HHU-PLAYBOOK 3.4); hier ohne deren Patches am Theme.

`templates/site/book-theme.zip` ist v1.4.1 (Upstream-Commit 23f2df5, 2026-09-21), mit dem
diese Seite bis zum 3.11. gebaut wurde; inhaltlich identisch mit
https://github.com/myst-templates/book-theme/archive/23f2df5493e2.zip (geprueft 2026-11-17).

Idempotent, braucht kein Netz. Aktualisieren: neues Archiv nach templates/site/, SHA256
unten eintragen, `rm -rf _build/templates/site/myst/book-theme`, Skript und
`myst build --html` laufen lassen und die Seite ansehen, bevor committet wird.
"""

import hashlib
import pathlib
import shutil
import sys
import zipfile

WURZEL = pathlib.Path(__file__).resolve().parent.parent
ARCHIV = WURZEL / "templates" / "site" / "book-theme.zip"
SHA256 = "b090c1e7d05bd1c7f9cf50308bae286bbe0509e9d311f2dd1d5ffb008581681d"
ZIEL = WURZEL / "_build" / "templates" / "site" / "myst" / "book-theme"
MARKER = "template.yml"
VERSION = '"version": "1.4.1"'


def main() -> int:
    if not ARCHIV.is_file():
        print(f"FEHLER: {ARCHIV.relative_to(WURZEL)} fehlt", file=sys.stderr)
        return 1
    ist = hashlib.sha256(ARCHIV.read_bytes()).hexdigest()
    if ist != SHA256:
        print(f"FEHLER: {ARCHIV.relative_to(WURZEL)} hat SHA256 {ist}, erwartet {SHA256}",
              file=sys.stderr)
        return 1

    # Ein Cache aus einem frueheren Lauf zaehlt nur, wenn er dieselbe Version ist; sonst
    # baute ein Rechner, der einmal v2 gezogen hat, stillschweigend weiter damit.
    paket = ZIEL / "package.json"
    if (ZIEL / MARKER).is_file() and paket.is_file() and VERSION in paket.read_text():
        print(f"Template liegt schon in {ZIEL.relative_to(WURZEL)}.")
        return 0

    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    if ZIEL.exists():
        shutil.rmtree(ZIEL)

    # In einen Nachbarordner entpacken und die eine Wrapper-Ebene (`book-theme-main/`) zum
    # Zielnamen machen.
    roh = ZIEL.parent / "_entpackt"
    if roh.exists():
        shutil.rmtree(roh)
    with zipfile.ZipFile(ARCHIV) as archiv:
        archiv.extractall(roh)
    inhalt = [p for p in roh.iterdir() if p.is_dir()]
    if len(inhalt) != 1:
        print(f"FEHLER: erwartet genau ein Wurzelverzeichnis im Archiv, gefunden: "
              f"{[p.name for p in inhalt]}", file=sys.stderr)
        return 1
    inhalt[0].rename(ZIEL)
    shutil.rmtree(roh)

    if not (ZIEL / MARKER).is_file():
        print(f"FEHLER: {MARKER} fehlt nach dem Entpacken", file=sys.stderr)
        return 1
    print(f"Template entpackt nach {ZIEL.relative_to(WURZEL)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
