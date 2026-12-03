# Marktübersicht

Öffentliches Finanz-Dashboard: Nachrichten, Anlageklassen, Aktienindizes mit ihren grössten Titeln, Rohstoffe, Staatsanleihen und Krypto.

- `abruf.py` holt alle Daten (nur Python-Standardbibliothek) und schreibt sie nach `daten/`.
- `index.html` ist die Seite, `baue_seite.py` baut daraus die eigenständige Website für GitHub Pages.
- `.github/workflows/aktualisieren.yml` holt die Daten bei jeder Änderung und auf Knopfdruck und veröffentlicht die Seite; `dauerlauf.yml` aktualisiert an Werktagen laufend.
- Projektbeschreibung für die Weiterentwicklung: `CLAUDE.md`; Datenquellen und Lizenzen: `QUELLEN.md`; Einbettung: `EINBETTUNG.md`.

Quellen: Yahoo Finance, CNBC, CoinMarketCap, US-Finanzministerium, Bundesbank, Bank of England, japanisches Finanzministerium, Bank of Canada, Reserve Bank of Australia, SNB, CFETS, State Street Global Market Portfolio 2026, S&P GSCI. Keine Anlageberatung.
