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

`templates/site/book-theme.zip` ist seit dem 2026-12-02 Version 2.1.1, das Release-Asset
https://github.com/jupyter-book/myst-theme/releases/download/myst-to-react%402.1.1/book-theme.zip
(23.487.865 B, SHA256 unten; dieselbe Datei wie in eidl-skript). Davor lag hier v1.4.1
(Upstream-Commit 23f2df5). Das Archiv von 2.x hat keine Wurzelebene; beide Formen werden
an template.yml erkannt.

Danach uebersetzt es die **Bedienung** des Themes (Suche, Sprungmarken, Download-Menue,
Kopierknoepfe, Beschriftungen fuer Screenreader, Brotkrumen) direkt in den Buendeln, in
Server- und Browser-Buendeln gleich oft; das Theme kennt keine Lokalisierung (mystmd#166
ist seit 2023 offen). Port aus eidl-skript (`_site/vendor/install_template.py`) ohne dessen
Struktureingriffe an den Kaesten; ds-skript setzt keine {prf:}-Kaesten ein. Jedes Muster
steht als regulaerer Ausdruck mit einem Pruefext, der einen frueheren Lauf anzeigt; findet
sich eines nicht, bricht das Skript ab -- dann hat sich das Theme bewegt.

Idempotent, braucht kein Netz. Aktualisieren: neues Archiv nach templates/site/, SHA256
unten eintragen, `rm -rf _build/templates/site/myst/book-theme`, Skript und
`myst build --html` laufen lassen und die Seite ansehen, bevor committet wird.
"""

import hashlib
import pathlib
import re
import shutil
import sys
import zipfile

WURZEL = pathlib.Path(__file__).resolve().parent.parent
ARCHIV = WURZEL / "templates" / "site" / "book-theme.zip"
SHA256 = "9104dd5eb5f94726cdc46e750dfcaab8332cfe55d40e91ce9db65e25d010128a"
ZIEL = WURZEL / "_build" / "templates" / "site" / "myst" / "book-theme"
MARKER = "template.yml"
# 2.x traegt keine Version im package.json; der Stempel haelt fest, welches Archiv entpackt wurde.
STEMPEL = ".archiv-sha256"


def tolerant(muster: str) -> str:
    """Läßt offen, welches Anführungszeichen gemeint ist.

    Der Bündler von Theme 2.x schreibt Zeichenketten in **Backticks**, der von 1.4.x in
    doppelten Anführungszeichen; Attributnamen bleiben in beiden doppelt gequotet
    (`"aria-label":` ` `Table of Contents` `). Jedes `"` im Muster darf deshalb auch
    `` ` `` oder `'` sein — gemessen am 2026-11-18: damit greifen in 2.1.1 alle 37
    Bedienungsmuster, und zwar gleich oft im Server- wie in den Browser-Bündeln.

    **Nicht auf die Prüftexte anwenden.** Die suchen den deutschen Text so, wie dieses
    Skript ihn geschrieben hat, und das ist immer mit doppelten Anführungszeichen.
    """
    return muster.replace('"', '["\'`]')


# (Muster, Ersatz, Prüftext): Prüftext steht nach dem Ersetzen im Bündel und zeigt einen
# früheren Lauf an. Die Muster sind reguläre Ausdrücke; Gruppen werden mitgenommen.
BEDIENUNG = [
    (r'"Skip to article frontmatter"', '"Zum Artikelkopf springen"', "Zum Artikelkopf springen"),
    (r'"Skip to article content"', '"Zum Inhalt springen"', "Zum Inhalt springen"),
    (r'"skip to content options"', '"Sprungmarken"', '"Sprungmarken"'),
    (r'"article frontmatter"', '"Artikelkopf"', '"Artikelkopf"'),
    (r'placeholder:"Search"', 'placeholder:"Suchen"', 'placeholder:"Suchen"'),
    (r'children:"Search"\}', 'children:"Suche"}', 'children:"Suche"}'),
    (r'"Search Website"', '"Website durchsuchen"', "Website durchsuchen"),
    (r'"Search articles and their contents using fuzzy-search and prefix-matching"',
     '"Durchsucht Titel und Text aller Kapitel; ungefähre Schreibweise und Wortanfänge genügen"',
     "Wortanfänge genügen"),
    (r'"No results found\."', '"Keine Treffer."', '"Keine Treffer."'),
    # Der Suchknopf trägt sein Wort in einem Span, der unter `sm` verborgen ist; mobil hatte er
    # deshalb keinen Namen (axe „Buttons must have discernible text“, Lighthouse Agentic 1/2).
    (r'(\{\.\.\.\w+,"aria-controls":\w+\["aria-expanded"\]\?\w+:void 0,)(className:\(0,[\w$]+\.default\)\("myst-search-bar")',
     r'\1"aria-label":"Suche",\2', '"aria-label":"Suche",className:'),
    (r'"sr-only",children:"Downloads"\}', '"sr-only",children:"Herunterladen"}', '"sr-only",children:"Herunterladen"}'),
    (r'title:"Download"\}', 'title:"Herunterladen"}', 'title:"Herunterladen"}'),
    (r'children:\["Download",(\w)\?` as \$\{\1\}`:""',
     r'children:["Herunterladen",\1?` (${\1})`:""', 'children:["Herunterladen",'),
    (r'children:\["Visit URL ",', 'children:["Öffnen: ",', 'children:["Öffnen: ",'),
    (r'"Open Menu"', '"Menü öffnen"', '"Menü öffnen"'),
    (r'"aria-label":"Table of Contents"', '"aria-label":"Inhaltsverzeichnis"', '"aria-label":"Inhaltsverzeichnis"'),
    # Neu in Theme 2.x: die Brotkrumen über dem Seitentitel. Sie bleiben sichtbar --
    # abschalten ließe sich das mit `hide_breadcrumbs: true` in der Template-Option --,
    # und ihr Name wird deutsch. „Pfad" statt einer Übersetzung von „breadcrumb": Der
    # Screenreader sagt dann „Pfad, Navigation", und das beschreibt, was dasteht.
    (r'"aria-label":"Breadcrumb"', '"aria-label":"Pfad"', '"aria-label":"Pfad"'),
    # Die Literaturliste am Ende eines Kapitels: Ueberschrift und ihr Anker-Titel.
    (r'children:\["References",', 'children:["Literatur",', 'children:["Literatur",'),
    (r'title:"Link to References"', 'title:"Link zur Literatur"', 'title:"Link zur Literatur"'),
    # Der Link zur Startseite in der Navbar: Mit Logo und ohne `logo_text` setzt das Theme einen
    # nur fuer Screenreader sichtbaren Text, und der ist "Made with MyST" -- als Name des
    # Links, neben dem Alt-Text des Logos. Das ist weder der Seitentitel noch wahr. Ohne
    # Logo steht dort statt dessen der Seitenname; mit Logo bleibt der Alt-Text des Bildes der
    # Name des Links und der Span ist leer.
    (r'(function HomeLink\(\{logo:(?P<e>\w+),logoDark:\w+,logoText:(?P<n>\w+),logoAlt:\w+,name:(?P<c>\w+),url:\w+\}\)'
     r'[\s\S]{0,1500}?children:)(?P=n)\|\|.Made with MyST.',
     r'\1/*ds:homelink*/\g<n>||(\g<e>?null:\g<c>)', "/*ds:homelink*/"),
    # Wird erst im Browser gesetzt (observeScrollableA11y, nach dem Mount), steht also nur in den
    # Browser-Buendeln: deshalb "nur-browser", die einzige Ausnahme von der Gleichzahl-Regel.
    (r'setAttribute\(.aria-label.,.cell output.\)', 'setAttribute("aria-label","Ausgabe der Zelle")',
     'setAttribute("aria-label","Ausgabe der Zelle")', "nur-browser"),
    # Ausgaben der Notebooks: der Name der Region um eine Textausgabe.
    (r'"aria-label":"cell output stream"', '"aria-label":"Ausgabe der Zelle"', '"aria-label":"Ausgabe der Zelle"'),
    (r'"Open Folder"', '"Ordner öffnen"', '"Ordner öffnen"'),
    (r'"Toggle theme between light and dark mode"', '"Zwischen hellem und dunklem Design wechseln"',
     "Zwischen hellem und dunklem Design wechseln"),
    (r'"Launch in external computing interface"', '"In externer Rechenumgebung starten"',
     "In externer Rechenumgebung starten"),
    (r'"Copied!!":"Copy to Clipboard"', '"Kopiert":"In die Zwischenablage kopieren"',
     '"Kopiert":"In die Zwischenablage kopieren"'),
    (r'"Copy code to clipboard"', '"Code in die Zwischenablage kopieren"', "Code in die Zwischenablage kopieren"),
    (r'defaultMessage:"Copy Link",copiedMessage:"Link Copied"',
     'defaultMessage:"Link kopieren",copiedMessage:"Link kopiert"', 'copiedMessage:"Link kopiert"'),
    (r'"Author Details"', '"Zur Person"', '"Zur Person"'),
    (r'"Document Outline"', '"Gliederung"', '"Gliederung"'),
    (r'"Open Contents"', '"Inhaltsverzeichnis öffnen"', '"Inhaltsverzeichnis öffnen"'),
    (r'preamble:"Content License: "', 'preamble:"Lizenz: "', 'preamble:"Lizenz: "'),
    (r'"table content"', '"Tabelleninhalt"', '"Tabelleninhalt"'),
    # Der Kopf ueber der Seiten-Outline. **Nicht "Inhalt"**: Das ist die Gliederung
    # *dieser Seite*, nicht das Inhaltsverzeichnis des Buchs -- und mobil steht sie
    # genau dort, wo das Inhaltsverzeichnis waere (die Seitenleiste ist unter `lg`
    # ausgeblendet). Wer dort "INHALT" liest, haelt die Abschnittsliste eines Kapitels
    # fuer das Buch. Befund im SEO-Audit vom 2026-11-15, §4.
    (r'="Contents",top:', '="Auf dieser Seite",top:', '="Auf dieser Seite",top:'),
    (r'"Previous: ":"Next: "', '"Zurück: ":"Weiter: "', '"Zurück: ":"Weiter: "'),
    (r'`Link to this \$\{(\w)\}`', '`Link zu dieser Stelle`', "`Link zu dieser Stelle`"),
    (r'"aria-label":"Close"', '"aria-label":"Schließen"', '"aria-label":"Schließen"'),
    (r'"aria-label":"code block content"', '"aria-label":"Codeblock"', '"aria-label":"Codeblock"'),
    # Erläuterungen an den Lizenz-Symbolen; der Lizenzname selbst bleibt der offizielle.
    (r'title:"Credit must be given to the creator"', 'title:"Namensnennung erforderlich"',
     'title:"Namensnennung erforderlich"'),
    (r'title:"Adaptations must be shared under the same terms"',
     'title:"Bearbeitungen nur unter denselben Bedingungen weitergeben"', "unter denselben Bedingungen weitergeben"),
    (r'title:"Only noncommercial uses of the work are permitted"', 'title:"Nur nicht kommerzielle Nutzung erlaubt"',
     'title:"Nur nicht kommerzielle Nutzung erlaubt"'),
    (r'title:"No derivatives or adaptations of the work are permitted"', 'title:"Keine Bearbeitungen erlaubt"',
     'title:"Keine Bearbeitungen erlaubt"'),
    (r'title:"CC0: Work is in the worldwide public domain"', 'title:"CC0: gemeinfrei"', 'title:"CC0: gemeinfrei"'),
]


def server_buendel() -> pathlib.Path:
    """Das Bündel fürs Server-Rendering, in beiden Layouts."""
    for rel in ("build/index.js", "renderer/server/index.js"):
        pfad = ZIEL / rel
        if pfad.is_file():
            return pfad
    sys.exit(f"FEHLER: kein Server-Bündel in {ZIEL.relative_to(WURZEL)} — Layout bewegt?")


def browser_buendel() -> list[pathlib.Path]:
    """Die Bündel fürs Hydrieren im Browser, in beiden Layouts."""
    for rel in ("public/build", "renderer/client"):
        ordner = ZIEL / rel
        if ordner.is_dir():
            return sorted(ordner.rglob("*.js"))
    sys.exit(f"FEHLER: keine Browser-Bündel in {ZIEL.relative_to(WURZEL)} — Layout bewegt?")


def bedienung_eindeutschen(liste: list | None = None, was: str = "Bedienung") -> int:
    """Wendet eine Ersetzungsliste an, in Server- und Browser-Bündeln gleich oft.

    Mit der Vorgabe sind das die Bedientexte; `STRUKTUR` benutzt dieselbe Maschinerie für
    den Umbau der Kästen.
    """
    liste = BEDIENUNG if liste is None else liste
    server = server_buendel()
    browser = browser_buendel()
    texte = {p: p.read_text(encoding="utf-8", errors="surrogateescape") for p in [server, *browser]}
    fehler = 0
    for eintrag in liste:
        muster, ersatz, pruef = eintrag[:3]
        nur_browser = len(eintrag) > 3 and eintrag[3] == "nur-browser"
        rx = re.compile(tolerant(muster))
        n_server = len(rx.findall(texte[server]))
        n_browser = sum(len(rx.findall(texte[p])) for p in browser)
        if nur_browser and n_server == 0 and n_browser > 0:
            for p in browser:
                texte[p] = rx.sub(ersatz, texte[p])
            continue
        if n_server == n_browser == 0:
            if pruef in texte[server] and any(pruef in texte[p] for p in browser):
                continue  # schon übersetzt
            print(f"FEHLER: {was}: {muster!r} nicht gefunden — Template bewegt, oder "
                  f"{ZIEL.relative_to(WURZEL)} stammt aus einer älteren Patch-Fassung "
                  f"(dann einmal löschen)?", file=sys.stderr)
            fehler += 1
        elif n_server != n_browser:
            print(f"FEHLER: {muster!r} {n_server}x im Server-, {n_browser}x in den Browser-Bündeln",
                  file=sys.stderr)
            fehler += 1
        else:
            for p in texte:
                texte[p] = rx.sub(ersatz, texte[p])
    if fehler:
        return 1
    for p, t in texte.items():
        if t != p.read_text(encoding="utf-8", errors="surrogateescape"):
            p.write_text(t, encoding="utf-8", errors="surrogateescape")
            print(f"{was} angepasst: {p.relative_to(WURZEL)}")
    return 0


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
    stempel = ZIEL / STEMPEL
    if (ZIEL / MARKER).is_file() and stempel.is_file() and stempel.read_text().strip() == SHA256:
        print(f"Template liegt schon in {ZIEL.relative_to(WURZEL)}.")
        return bedienung_eindeutschen()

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
    # Zwei Archivformen: 1.4.x hat genau eine Wurzelebene, 2.x liegt unmittelbar im Archiv.
    # Erkannt an template.yml.
    if (roh / MARKER).is_file():
        roh.rename(ZIEL)
    else:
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
    (ZIEL / STEMPEL).write_text(SHA256 + "\n")
    print(f"Template entpackt nach {ZIEL.relative_to(WURZEL)}")
    return bedienung_eindeutschen()


if __name__ == "__main__":
    raise SystemExit(main())
