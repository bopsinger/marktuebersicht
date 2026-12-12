# Projektbeschreibung Marktübersicht

Diese Datei liest jede neue Sitzung zuerst. Sie beschreibt, wie das Projekt aufgebaut ist und welche Regeln gelten.

## Zusammenarbeit

- Der Inhaber hat **keinen Programmierhintergrund**. Immer einfach und klar auf Deutsch erklären, ohne Fachjargon; Fachbegriffe kurz übersetzen.
- Schreibstil: Deutsch, **keine Gedankenstriche** (– oder —) im Fliesstext, Anglizismen vermeiden (nur etablierte Begriffe wie Bitcoin). Gilt auch für Texte auf der Seite und für Commit-Nachrichten.
- Proaktiv arbeiten: nichts an den Inhaber abschieben, was selbst erledigt werden kann.
- Informationen (Quellen, Lizenzen, Zahlen) aktuell recherchieren statt aus dem Gedächtnis; widersprechen sich Quellen, beide Angaben offen zeigen.
- Grössere neue Bausteine: zuerst kurz Vorschläge machen, dann nach Freigabe bauen.
- Keine Kundendaten (Namen, E-Mails, Offerten) ins Repository: es ist **öffentlich**.

## Was die Seite ist

Finanz-Übersicht, öffentlich unter https://bopsinger.github.io/marktuebersicht/ (GitHub Pages). Statische Seite; Daten als JSON-Dateien.

- **Startseite**: nur noch die Sektion anlageklassen; darüber das Hauptmenü (Reiter Übersicht, Aktien, Anleihen, Immobilien, Rohstoffe, Gold, Silber, Krypto, Makro). Alle übrigen Sektionen tragen `data-unterseite` und erscheinen nur auf ihren Unterseiten. Die Nachrichten (news) sind vorerst auf keiner Seite eingeblendet (Code bleibt, Attribut `data-ausgeblendet`); die frühere Sprungleiste `.mu-nav` ist ausgeblendet.
- **Unterseiten** (Adresse mit `#/`): `#/aktien` (indizes, weltmarkt, titel, bewertung, stress; Reihenfolge = Reihenfolge im HTML) mit 11 Marktseiten `#/aktien/usa` usw. (USA ist die Vorlage für die übrigen Märkte: indizes mit Dow und S&P 500 gleich gewichtet, sektoren als Kachelkarte, titel, umsatz, bewertung mit Verlaufsdiagramm aus Shiller-Daten und Fed-Buffett-Indikator (Teil `buffett` in usa.json), stress); `#/immobilien` (immowelt, wohnpreise, gewerbepreise, reits); `#/rohstoffe` (rohwelt, terminkurven, verhaeltnisse, rohstoffe); `#/makro` (makro: IWF-Tabelle, laender: Länderübersicht USA); `#/anleihen`, `#/gold`, `#/silber`, `#/krypto` zeigen vorerst die Sektionen der Startseite.
- Sektionen mit dem Attribut `data-unterseite` erscheinen nur auf Unterseiten.
- **Einbettung** auf fremden Websites: `?einbetten=1&abschnitte=id,id#/seite` bzw. `einbetten.js`; Anleitung in `EINBETTUNG.md`.
- **Lizenzstatus der Datenquellen**: `QUELLEN.md`. Grundsatz bis zum MVP: weiter ausbauen, neue Bausteine bevorzugt aus offenen Quellen (Status „offen“); gesperrte Quellen (Yahoo, CNBC) nur für den Prototyp.

## Dateien

- `index.html`: die ganze Seite (Stile, HTML-Sektionen, Zeichenskripte). Gebaut wird daraus mit `baue_seite.py`.
- `baue_seite.py`: legt ein Gerüst um `index.html` (Ersatz für das `dash`-Objekt: `dash.data`, `dash.draw`, `dash.neuZeichnen`, Laden der JSON-Dateien) und kopiert `d3.min.js`, `einbetten.js`, `beispiel-einbettung.html`. Datenadresse per Umgebungsvariable `DATEN_URL` (Standard: GitHub-Zweig `live`; leer = nur `daten/` neben der Seite).
- `abruf.py`: holt alle Daten (nur Python-Standardbibliothek), schreibt JSON-Dateien. Aufruf `python3 abruf.py <ziel> [daten/aktien.json]` oder `--nachrichten <ziel>`.
- Zusatzmodule, von `abruf.py` aufgerufen: `land_usa.py` (usa.json: Fed, BIZ, US-Finanzministerium), `aktien_markt.py` (aktienmarkt.json: Märkte, Sektoren, Bewertung, Buffett-Indikator, Indexverläufe über 10 Jahre mit MSCI World, Schwankungsindizes VIX und Verwandte), `immobilien.py` (immobilien.json: Savills, BIZ, REITs), `rohstoffe_seite.py` (rohstoffseite.json: Produktionswert, Terminkurven, Verhältnisse), `anleihen.py` (anleihen.json: Weltanleihenmarkt BIZ, Renditen OECD, Inflation und Leitzinsen BIZ, Anleihen-ETF, GZ-Aufschlag der Fed, Ratingaufschläge Damodaran). Jedes Modul liefert eine Liste von Teilen `{"teil": ...}`; fällt ein Teil aus, bleibt sein letzter Stand (`mit_vorstand` in `abruf.py`, erlaubte Teile in `TEILE`).
- `uebernehmen.py`: übernimmt neue Dateien nach `daten/` nur mit Mindestzahl Zeilen (`MINDEST`).
- `zweig_schreiben.sh`: schreibt `daten/*.json` in den Zweig `live`.
- `.github/workflows/aktualisieren.yml`: bei jedem Push auf `main` und auf Knopfdruck: Daten holen, sichern, Seite bauen, veröffentlichen (mit zweitem Versuch, falls GitHub das Seitenpaket nicht findet).
- `.github/workflows/dauerlauf.yml`: an Werktagen 6 bis 22 Uhr UTC: Kurse stündlich, Nachrichten alle 10 Minuten, schreibt nur in den Zweig `live`.

## Bausteine im Code (index.html)

- Neue Datenquelle: Datei in `daten/`, Name in `QUELLEN` in `baue_seite.py`, in der Liste „Daten neu laden“ in `index.html`, in `MINDEST` in `uebernehmen.py` und in `dateien` in `abruf.py` ergänzen.
- Zeichnen: `dash.draw('name', (el) => {...})` für Elemente mit `data-draw="name"`. Achtung: Elemente mit `hidden` werden nicht neu gezeichnet; zum Ausblenden in Zeichenfunktionen `style.display` verwenden.
- Hilfen: `MU.neu`, `MU.prozent`, `MU.pz`, `MU.kompakt`, `MU.anteil`, `MU.klasse`, `MU.spark` (Kleingrafik), `MU.linien(el, reihen, opt)` (Liniendiagramm, Legende zum Ein- und Ausblenden), `MU.kuchen(el, eintraege, opt)` (Kuchen mit Legende, Hervorheben beim Darüberfahren), `MU.verknuepfe`. Sortierbare Tabellenspalten auf der Aktienseite: `th` mit `data-sort="feld"`, Hilfen `sortierbar` und `sortiere` im Aktienskript. Kurze Erklärung zu einer Tabellenspalte: `<span class="mu-info mu-spalteninfo" tabindex="0" data-hinweis="…">i</span>` im Kopf (schwebt über der Seite, wird von rollbaren Tabellen nicht abgeschnitten).
- Tabellen: Standard ist `.mu-tab` (Fliesstextgrösse wie die Indextabelle der Aktienseite, Zeilen 7 px gepolstert, erste Spalte halbfett); keine eigenen Schriftgrössen je Tabelle. Zwischenzeilen nach Region: `tr.mu-regionzeile`, in Kachelrastern `.mu-kachelgruppe`. Diagramm jeweils vor der Tabelle.
- Seiten und Filter: `SEITEN`, `REGIONEN` und `ANLEIHELAENDER` im Skript „Sektionen einklappen …“; `MU.seite` enthält die aktuelle Seite und ihre Filter.
- Kennzahlen aus Kursreihen: `aktien_markt._reihe` (dividendenbereinigt, 20 Jahre), `_kennzahlen` (1T bis 20J, p.a.), `_wochen`.

- **Heller und dunkler Modus**: Standard dunkel; der Knopf „Hell/Dunkel“ setzt die Klasse `mu-hell` auf `<html>` (gemerkt im Browser, eingebettet per `?modus=hell`). Farben über die CSS-Variablen (`--color-fg`, `--color-panel`, `--color-border-line` usw.) setzen, nicht fest; für Aufhellungen `rgba(var(--mu-weiss), a)` verwenden. Neue Bausteine in beiden Modi prüfen.

## Testen vor jedem Commit

1. `python3 -m py_compile` für geänderte Python-Dateien; Module lassen sich einzeln ausführen, z. B. `python3 immobilien.py daten/immobilien.json`.
2. Seite bauen: `rm -rf site && python3 baue_seite.py site && cp -r daten site/daten`, dann `cd site && python3 -m http.server 8771`.
3. Mit Playwright prüfen (Desktop 1300 px und iPhone 13): keine Skriptfehler, `document.documentElement.scrollWidth` auf dem Handy 390 (kein seitliches Scrollen), Bildschirmfotos ansehen. Live-Daten blockieren, damit die lokalen Dateien gelten: `page.route('**raw.githubusercontent.com/**', r => r.abort())`.

## Veröffentlichen

- Commit auf `main`, dann `git push origin HEAD:main`; scheitert der Push (die Abläufe committen Daten dazwischen), `git pull --rebase -X theirs origin main` und erneut pushen.
- Danach den Lauf „Daten aktualisieren“ abwarten (`gh run list`) und im Protokoll `"fehler": []` sowie die Zeilenzahlen prüfen.
- Das Löschen von Zweigen und andere Schreibzugriffe auf die GitHub-Schnittstelle sind aus der Sitzung gesperrt.

## Offene Punkte

- Hosting: GitHub Pages ist für kommerzielle Angebote nicht zugelassen. Geplant: Seite beim Hoster der bestehenden Website in einem Unterordner (Upload per SFTP aus GitHub Actions). Für Vertraulichkeit: Repository privat, Daten mit hochladen, Datenabruf auf den Server verlegen.
- Unterseiten Gold, Silber und Krypto sind noch nicht ausgebaut. Anleihen: Schwankungsindex (MOVE) vorerst bewusst weggelassen.
- Weitere Länderübersichten (Makro) geplant, Grundlage BIZ-Daten.
- Am Projektende nicht mehr benötigte Netzadressen aus der Sitzungsumgebung entfernen.
