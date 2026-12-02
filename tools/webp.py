#!/usr/bin/env python3
"""Die Abbildungen zusaetzlich als WebP ausliefern, mit PNG/JPG als Rueckfall.

    python3 tools/webp.py convert <html-verzeichnis>               # build-web, braucht Pillow
    python3 tools/webp.py swap    <html-verzeichnis> --base BASE   # pages, nur Standardbibliothek
    python3 tools/webp.py check   <html-verzeichnis> --base BASE   # pages, nur lesen

Port der Idee aus eidl-skript (`tools/webp.py`, dort mit Quellen im Repo und zwei Groessen);
hier **ohne** Quellen, weil der groesste Teil der Abbildungen dieses Buchs Notebook-
Ausgaben sind: MyST schreibt sie beim Bau als PNG nach `_public/`, es gibt keine Datei im
Repo, neben die ein WebP passte. Darum zwei Schritte.

`convert` (im Job `build-web`, hinter `optimize_images.py`): legt neben jede **referenzierte**
Abbildung eine `.webp` -- die kleinere aus verlustfrei und Qualitaet 90, und nur, wenn sie
mindestens 10 % und 2 kB spart. mystmd legt dieselbe Abbildung unter mehreren Hashnamen ab;
umgewandelt wird nur, worauf eine Seite wirklich zeigt, sonst lagen Dateien im Artefakt,
die niemand abruft.

`swap` (im Job `pages`, vor `hydration.py`): ersetzt die Adresse der Abbildung durch die
der WebP-Fassung, **hart** und ohne PNG-Rueckfall (WebP lesen alle Browser seit 2020).
Ein `<picture>` mit `urlOptimized` (so macht es eidl-skript) trifft hier nur die Bildknoten
des Markdowns, nicht die Notebook-Ausgaben: Das sind keine Bildknoten, sondern
`{content_type, hash, path}`, und der Ausgabe-Renderer des Themes kennt `urlOptimized`
nicht. Am 2026-12-02 an `/kmeans/` gemessen: im Markup stand ein `<picture>`, nach der
Hydration null, und der Browser holte PNG und WebP zugleich. Weil die Hydration dieses
Themes das Dokument aus ihrer Nutzlast neu rendert (React #418, `tools/hydration.py`),
muss die Adresse dort stehen, wo React sie liest:

* im Markup: `src="..."` an `<img>`, `href` des Bild-Preloads **und** in den Selektoren des Stylesheets `bildmasse`
  (`img[src="..."]`, `tools/image_dims.py`), sonst traefen die Reservierungen nichts mehr;
* in der Hydrations-Nutzlast, einem Turbo-Stream (`tools/turbostream.py`): `url` der
  Bildknoten, `path` der Ausgaben und `logo` der Navbar. Eine Textersetzung greift dort nicht und taete still
  nichts;
* in den Seiten-JSON daneben (`"url":"..."`, `"path":"..."`, woertlich).

Nicht angefasst werden `thumbnail`, `banner`, `og:image` und der JSON-LD-Block: Vorschaukarten
bleiben PNG, die Karte der Startseite (`social-card-*`) ist ausdruecklich ausgenommen.
`image_dims.py` liest Masse inzwischen auch aus WebP.
"""

from __future__ import annotations

import argparse
import io
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import artefakt  # noqa: E402
import turbostream  # noqa: E402

ENDUNGEN = (".png", ".jpg", ".jpeg")
TEXTDATEIEN = ("*.html", "*.json")
MIN_ERSPARNIS = 0.10
MIN_BYTES = 2048
#: Dateien, die PNG bleiben: die Vorschaukarte (og:image) und ihre Verwandten.
AUSGENOMMEN = ("social-card",)


def referenziert(html: pathlib.Path) -> set[str]:
    """Die Dateinamen im Dateiordner, auf die ein HTML oder JSON im Artefakt zeigt."""
    texte = []
    for muster in TEXTDATEIEN:
        for p in html.rglob(muster):
            texte.append(p.read_text(encoding="utf-8", errors="replace"))
    gross = "\n".join(texte)
    out = set()
    for p in artefakt.pfad(html).iterdir():
        if p.suffix.lower() in ENDUNGEN and p.name in gross and not p.name.startswith(AUSGENOMMEN):
            out.add(p.name)
    return out


def convert(html: pathlib.Path) -> int:
    from PIL import Image

    ordner = artefakt.pfad(html)
    namen = referenziert(html)
    n = gespart = 0
    for name in sorted(namen):
        quelle = ordner / name
        ziel = quelle.with_suffix(".webp")
        roh = quelle.read_bytes()
        im = Image.open(io.BytesIO(roh))
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        beste = None
        for kw in (dict(lossless=True, method=6), dict(quality=90, method=6)):
            puffer = io.BytesIO()
            im.save(puffer, "WEBP", **kw)
            if beste is None or len(puffer.getvalue()) < len(beste):
                beste = puffer.getvalue()
        if len(roh) - len(beste) >= MIN_BYTES and len(beste) <= (1 - MIN_ERSPARNIS) * len(roh):
            ziel.write_bytes(beste)
            n += 1
            gespart += len(roh) - len(beste)
        elif ziel.exists():
            ziel.unlink()
    print(f"✓ {n} von {len(namen)} referenzierten Abbildungen als WebP daneben gelegt, "
          f"{gespart / 1024 / 1024:.2f} MB weniger")
    return 0


def srcset_karte(html: pathlib.Path, base: str) -> dict[str, str]:
    """Adresse der Abbildung -> Adresse der WebP-Fassung, wie sie in HTML und Nutzlast steht."""
    ordner = artefakt.pfad(html)
    vor = f"{base}{artefakt.praefix(html)}"
    karte = {}
    for p in sorted(ordner.iterdir()):
        if (p.suffix.lower() in ENDUNGEN and p.with_suffix(".webp").is_file()
                and not p.name.startswith(AUSGENOMMEN)):
            karte[vor + p.name] = vor + p.with_suffix(".webp").name
    return karte


def markup(text: str, karte: dict[str, str]) -> tuple[str, int]:
    """`src="..."` im Markup und in den Selektoren von `bildmasse` auf die WebP-Adresse setzen."""
    n = 0
    for url, opt in karte.items():
        # Das Preload der ersten Abbildung (`head_meta.py` laesst eines stehen) gehoert dazu:
        # zeigte es auf das PNG, holte der Browser beide.
        for alt, neu in ((f'src="{url}"', f'src="{opt}"'),
                         (f'rel="preload" as="image" href="{url}"', f'rel="preload" as="image" href="{opt}"')):
            if alt in text:
                n += text.count(alt)
                text = text.replace(alt, neu)
    return text, n


def nutzlast_turbostream(text: str, karte: dict[str, str]) -> tuple[str, int]:
    """Die Adresse in der Turbo-Stream-Nutzlast ersetzen: `url` der Bildknoten, `path` der Ausgaben."""

    def tragen(daten: list) -> int:
        cache: dict[str, int] = {}
        n = 0
        for knoten, url in list(turbostream.bildknoten(daten)):
            if url in karte:
                turbostream.setze(daten, knoten, "url", karte[url], cache)
                n += 1
        for knoten, _, pfad in list(turbostream.knoten_mit(daten, "path")):
            if not isinstance(pfad, str) or pfad not in karte:
                continue
            if turbostream.hole(daten, knoten, "content_type") is None:
                continue   # nur Notebook-Ausgaben: {content_type, hash, path}
            turbostream.setze(daten, knoten, "path", karte[pfad], cache)
            n += 1
        # Das Logo der Navbar: das Theme rendert `<img>` und sein Preload aus diesem Feld neu.
        for knoten, _, pfad in list(turbostream.knoten_mit(daten, "logo")):
            if isinstance(pfad, str) and pfad in karte:
                turbostream.setze(daten, knoten, "logo", karte[pfad], cache)
                n += 1
        return n

    return turbostream.bearbeiten(text, tragen)


def json_text(text: str, karte: dict[str, str]) -> tuple[str, int]:
    """Dieselben zwei Felder in den Seiten-JSON, wo sie woertlich stehen."""
    n = 0
    for url, opt in karte.items():
        for key in ("url", "path", "logo"):
            alt = f'"{key}":"{url}"'
            if alt in text:
                n += text.count(alt)
                text = text.replace(alt, f'"{key}":"{opt}"')
    return text, n


def swap(html: pathlib.Path, base: str) -> int:
    karte = srcset_karte(html, base)
    if not karte:
        sys.exit("FEHLER: keine WebP-Fassung im Artefakt -- `webp.py convert` im Job build-web vergessen?")
    n_bild = n_markup = n_json = 0
    for muster in TEXTDATEIEN:
        for p in sorted(html.rglob(muster)):
            text = p.read_text(encoding="utf-8")
            neu = text
            if p.suffix == ".html":
                neu, k = nutzlast_turbostream(neu, karte)
                n_bild += k
                neu, k = markup(neu, karte)
                n_markup += k
            else:
                neu, k = json_text(neu, karte)
                n_json += k
            if neu != text:
                p.write_text(neu, encoding="utf-8")
    print(f"✓ {len(karte)} Abbildungen auf WebP umgestellt: {n_markup} src im Markup, "
          f"{n_bild} Eintraege der Nutzlast, {n_json} im Seiten-JSON")
    return 0


def check(html: pathlib.Path, base: str) -> int:
    """Kein Verweis zeigt mehr auf das PNG, jede genannte WebP-Datei liegt im Artefakt."""
    karte = srcset_karte(html, base)
    if not karte:
        print("✗ keine WebP-Fassung im Artefakt")
        return 1
    fehler = 0
    reste: dict[str, int] = {}
    ordner = artefakt.pfad(html)
    genannt = 0
    for muster in TEXTDATEIEN:
        for p in sorted(html.rglob(muster)):
            text = p.read_text(encoding="utf-8")
            for url in karte:
                for form in (f'src="{url}"', f'as="image" href="{url}"', f'"url":"{url}"', f'"path":"{url}"', f'"logo":"{url}"'):
                    if form in text:
                        reste[p.name] = reste.get(p.name, 0) + text.count(form)
            if p.suffix == ".html":
                daten = turbostream.lesen(text)
                if daten is not None:
                    for knoten, url in turbostream.bildknoten(daten):
                        if url in karte:
                            reste[p.name] = reste.get(p.name, 0) + 1
                    for knoten, _, pfad in turbostream.knoten_mit(daten, "path"):
                        if isinstance(pfad, str) and pfad in karte and turbostream.hole(daten, knoten, "content_type"):
                            reste[p.name] = reste.get(p.name, 0) + 1
            for ziel in set(re.findall(re.escape(base + artefakt.praefix(html)) + r"([\w.@-]+\.webp)", text)):
                genannt += 1
                if not (ordner / ziel).is_file():
                    print(f"✗ {p.name}: verweist auf {ziel}, die Datei fehlt")
                    fehler += 1
    for name, k in sorted(reste.items()):
        print(f"✗ {name}: {k} Verweis(e) zeigen noch auf ein PNG/JPG mit WebP-Fassung")
        fehler += 1
    if not genannt:
        print("✗ kein Verweis auf eine WebP-Datei im Artefakt")
        fehler += 1
    if fehler:
        return 1
    gespart = sum((ordner / pathlib.PurePosixPath(u).name).stat().st_size
                  - (ordner / pathlib.PurePosixPath(o).name).stat().st_size for u, o in karte.items())
    print(f"✓ {len(karte)} Abbildungen als WebP ausgeliefert, {gespart / 1024 / 1024:.2f} MB weniger als PNG; "
          f"kein Verweis mehr auf das PNG (Markup, bildmasse, Nutzlast, Seiten-JSON)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("modus", choices=("convert", "swap", "check"))
    ap.add_argument("html", type=pathlib.Path)
    ap.add_argument("--base", default="", help="BASE_URL, der Pfad, unter dem die Seite liegt")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    if args.modus == "convert":
        return convert(args.html)
    if args.modus == "swap":
        return swap(args.html, base)
    return check(args.html, base)


if __name__ == "__main__":
    raise SystemExit(main())
