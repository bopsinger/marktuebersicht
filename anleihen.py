"""Anleihenseite: Weltanleihenmarkt (BIZ), Renditen über 20 Jahre (OECD), Inflation und Leitzinsen (BIZ),
Kreditrisiko (Anleihen-ETF von Yahoo, Kreditaufschlag der US-Notenbank, Aufschläge je Ratingstufe von Damodaran).

Liefert eine Liste eigenständiger Teile ({"teil": ...}); fällt ein Teil aus, bleibt sein letzter Stand (abruf.mit_vorstand).
"""
import csv
import datetime as dt
import html
import io
import re
from collections import Counter, defaultdict

import aktien_markt as am

TEILE = ("welt", "renditen", "aufschlaege", "etf", "gz", "ratings")
AB = "2006-01"

OECD = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,/{laender}.M.IRLT.PA.....?"
        "startPeriod={ab}&format=csv")
BIS = "https://stats.bis.org/api/v2/data/dataflow/BIS/{fluss}/1.0/{schluessel}?{zusatz}&format=csv"
FED_GZ = "https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv"
DAMODARAN = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ratings.html"

# Seite, Name, OECD-Code, BIZ-Code (Inflation), BIZ-Code (Leitzins), Kürzel in zinsen.json
LAENDER = [
    ("usa", "USA", "USA", "US", "US", "US"),
    ("deutschland", "Deutschland", "DEU", "DE", "XM", "DE"),
    ("frankreich", "Frankreich", "FRA", "FR", "XM", None),
    ("italien", "Italien", "ITA", "IT", "XM", None),
    ("spanien", "Spanien", "ESP", "ES", "XM", None),
    ("grossbritannien", "Grossbritannien", "GBR", "GB", "GB", "GB"),
    ("schweiz", "Schweiz", "CHE", "CH", "CH", "CH"),
    ("japan", "Japan", "JPN", "JP", "JP", "JP"),
    ("kanada", "Kanada", "CAN", "CA", "CA", "CA"),
    ("australien", "Australien", "AUS", "AU", "AU", "AU"),
    ("china", "China", "CHN", "CN", "CN", "CN"),
    ("indien", "Indien", "IND", "IN", "IN", None),
    ("brasilien", "Brasilien", "BRA", "BR", "BR", None),
    ("suedkorea", "Südkorea", "KOR", "KR", "KR", None),
]
# Aufschläge gegenüber der deutschen Bundesanleihe (Eurozone)
EURO_AUFSCHLAG = [("ITA", "Italien"), ("FRA", "Frankreich"), ("ESP", "Spanien"), ("GRC", "Griechenland"), ("PRT", "Portugal")]

# Schuldtitel: Sektoren und Währungen
SEKTOREN = [("S13", "Staaten"), ("S12", "Banken und Finanzfirmen"), ("S11", "Übrige Firmen")]
EURO = {"AT", "BE", "BG", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PT", "SI", "SK"}
WAEHRUNG = {"US": "USD", "CN": "CNY", "JP": "JPY", "GB": "GBP", "CH": "CHF", "CA": "CAD", "AU": "AUD", "KR": "KRW", "BR": "BRL",
            "MX": "MXN", "SE": "SEK", "DK": "DKK", "NO": "NOK", "HK": "HKD", "SG": "SGD"}
WAEHRUNG_NAME = {"USD": "US-Dollar", "EUR": "Euro", "CNY": "Renminbi", "JPY": "Yen", "GBP": "Pfund", "CAD": "Kanadischer Dollar",
                 "CHF": "Franken", "AUD": "Australischer Dollar", "KRW": "Won", "BRL": "Real"}
LANDNAME = {"US": "USA", "CN": "China", "JP": "Japan", "GB": "Grossbritannien", "FR": "Frankreich", "DE": "Deutschland",
            "IT": "Italien", "CA": "Kanada", "BR": "Brasilien", "ES": "Spanien", "AU": "Australien", "NL": "Niederlande",
            "KR": "Südkorea", "MX": "Mexiko", "LU": "Luxemburg", "IE": "Irland", "BE": "Belgien", "CH": "Schweiz", "SE": "Schweden"}

# Anleihen-ETF als Ratingleiter (Symbol, Name, Stufe, Vergleichsanleihe in zinsen.json)
ETF = [("staat", "US-Staatsanleihen 7 bis 10 Jahre", "IEF", "AAA/AA+ (Staat)", "US-10J"),
       ("ig_us", "Firmen guter Bonität USA", "LQD", "überwiegend A und BBB", "US-10J"),
       ("bb_us", "Firmen BB USA", "HYBB", "BB (beste Junk-Stufe)", "US-10J"),
       ("hy_us", "Hochzins USA", "HYG", "BB bis CCC", "US-10J"),
       ("ig_eu", "Firmen guter Bonität Euro", "IEAC.L", "überwiegend A und BBB", "DE-10J"),
       ("hy_eu", "Hochzins Euro", "IHYG.L", "BB bis CCC", "DE-10J"),
       ("em", "Schwellenländer-Staaten in USD", "EMB", "gemischt, rund BB", "US-10J")]


def _csv(hole, url):
    return list(csv.DictReader(io.StringIO(hole(url, text=True))))


def _monat(p):
    """'2026-08' -> '2026-08-15' (Monatsmitte, damit Monatsreihen im Diagramm sauber liegen)."""
    return p[:7] + "-15"


def _bis(hole, fluss, schluessel, zusatz):
    return _csv(hole, BIS.format(fluss=fluss, schluessel=schluessel, zusatz=zusatz))


def _wert(x):
    try:
        v = float(x)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Weltanleihenmarkt


def welt(hole):
    schl = "Q.N..XW.S1+S11+S12+S13.S1.N.L.LE.F3.T._Z.USD._T+XDC+X1..V.N._T"
    zeilen = _bis(hole, "WS_NA_SEC_DSS", schl, "lastNObservations=1")
    grenze = f"{dt.date.today().year - 2}-Q1"
    roh = defaultdict(dict)  # land -> (sektor, waehrung) -> {bewertung: (periode, wert)}
    for z in zeilen:
        land, w = z["REF_AREA"], _wert(z["OBS_VALUE"])
        if w is None or z["TIME_PERIOD"] < grenze or land in ("U2", "XW") or len(land) != 2:
            continue
        roh[land].setdefault((z["REF_SECTOR"], z["CURRENCY_DENOM"]), {})[z["VALUATION"]] = (z["TIME_PERIOD"], w)

    def nimm(d, schluessel):
        b = d.get(schluessel) or {}
        for art in ("N", "M", "F"):  # Nennwert bevorzugt, sonst Marktwert
            if art in b:
                return b[art]
        return None

    # Anteile der Währungen am internationalen Markt (für den Fremdwährungsteil)
    intl = {}
    for z in _bis(hole, "WS_DEBT_SEC2_PUB", "Q.3P.3P.1.1.C.A.A..A.A.A.A.A.I", "lastNObservations=1"):
        w = _wert(z["OBS_VALUE"])
        if w and z["ISSUE_CUR_GROUP"] == "A" and z["TIME_PERIOD"] >= grenze:
            intl[z["ISSUE_CUR"]] = w
    gesamt_intl = intl.pop("TO1", None) or sum(intl.values())
    intl.pop("EU1", None)

    sektoren, waehrungen, laender, perioden = Counter(), Counter(), Counter(), Counter()
    for land, d in roh.items():
        sek = {s: nimm(d, (s, "_T")) for s, _ in SEKTOREN}
        total = nimm(d, ("S1", "_T"))
        summe_sek = sum(v[1] for v in sek.values() if v)
        gesamt = total[1] if total else summe_sek
        if not gesamt:
            continue
        perioden[(total or next(v for v in sek.values() if v))[0]] += 1
        laender[land] += gesamt
        for s, _ in SEKTOREN:
            if sek[s]:
                sektoren[s] += sek[s][1]
        eigene = "EUR" if land in EURO else WAEHRUNG.get(land, "Übrige")
        inland, fremd = nimm(d, ("S1", "XDC")), nimm(d, ("S1", "X1"))
        if inland and fremd:
            waehrungen[eigene] += inland[1]
            # Fremdwährungsteil nach den Anteilen am internationalen Markt verteilen (ohne die eigene Währung)
            andere = {c: w for c, w in intl.items() if c != eigene}
            s = sum(andere.values())
            for c, w in andere.items():
                waehrungen[c] += fremd[1] * w / s
        else:
            waehrungen[eigene] += gesamt  # ohne Aufteilung: alles in Landeswährung (USA, China, Australien u. a.)
    summe = sum(laender.values())
    oben = [c for c in ("USD", "EUR", "CNY", "JPY", "GBP", "CAD") if c in waehrungen]
    w_aus = sorted([[WAEHRUNG_NAME[c], round(waehrungen[c])] for c in oben], key=lambda x: -x[1])
    w_aus.append(["Übrige", round(summe - sum(waehrungen[c] for c in oben))])
    top = laender.most_common(9)
    l_aus = [[LANDNAME.get(c, c), round(w)] for c, w in top]
    l_aus.append(["Übrige", round(summe - sum(w for _, w in top))])
    s_summe = sum(sektoren.values())
    return {"teil": "welt", "stand": perioden.most_common(1)[0][0], "gesamt": round(summe), "laender_anzahl": len(laender),
            "sektoren": [[n, round(sektoren[s])] for s, n in SEKTOREN],
            "sektoren_summe": round(s_summe), "waehrungen": w_aus, "laender": l_aus,
            "intl_usd": round(intl.get("USD", 0) / gesamt_intl * 100, 1) if gesamt_intl else None}


# ---------------------------------------------------------------- Renditen, Inflation, Leitzinsen


def _oecd_renditen(hole, codes):
    aus = defaultdict(list)
    for z in _csv(hole, OECD.format(laender="+".join(codes), ab=AB)):
        w = _wert(z["OBS_VALUE"])
        if w is not None:
            aus[z["REF_AREA"]].append((z["TIME_PERIOD"], w))
    return {k: sorted(v) for k, v in aus.items()}


def _bis_monat(hole, fluss, codes, suffix):
    aus = defaultdict(list)
    for z in _bis(hole, fluss, f"M.{'+'.join(sorted(set(codes)))}{suffix}", f"startPeriod={AB}"):
        w = _wert(z["OBS_VALUE"])
        if w is not None:
            aus[z["REF_AREA"]].append((z["TIME_PERIOD"], w))
    return {k: sorted(v) for k, v in aus.items()}


def _aenderung(reihe, jahre):
    """Veränderung in Basispunkten gegenüber dem gleichen Monat vor n Jahren."""
    if not reihe:
        return None
    j, m = int(reihe[-1][0][:4]), reihe[-1][0][5:7]
    ziel = f"{j - jahre}-{m}"
    vorher = dict(reihe).get(ziel)
    return None if vorher is None else round((reihe[-1][1] - vorher) * 100)


def renditen(hole):
    codes = [l[2] for l in LAENDER] + [c for c, _ in EURO_AUFSCHLAG]
    ren = _oecd_renditen(hole, set(codes))
    inf = _bis_monat(hole, "WS_LONG_CPI", [l[3] for l in LAENDER], ".771")
    pol = _bis_monat(hole, "WS_CBPOL", [l[4] for l in LAENDER], "")
    zeilen = []
    for seite, name, oecd, cpi, leit, kuerzel in LAENDER:
        r = ren.get(oecd)
        if not r:
            continue
        i, p = inf.get(cpi, []), pol.get(leit, [])
        idict = dict(i)
        real = [(m, round(w - idict[m], 2)) for m, w in r if m in idict]
        z = {"key": seite, "name": name, "kuerzel": kuerzel, "euro": leit == "XM",
             "rendite": r[-1][1], "rendite_stand": r[-1][0],
             "inflation": i[-1][1] if i else None, "inflation_stand": i[-1][0] if i else None,
             "leitzins": p[-1][1] if p else None, "leitzins_stand": p[-1][0] if p else None,
             "real": real[-1][1] if real else None, "real_stand": real[-1][0] if real else None,
             "j1": _aenderung(r, 1), "j5": _aenderung(r, 5), "j10": _aenderung(r, 10), "j20": _aenderung(r, 20),
             "hoch": max(r, key=lambda x: x[1]), "tief": min(r, key=lambda x: x[1]), "beginn": r[0][0],
             "reihe": [(_monat(m), round(w, 2)) for m, w in r],
             "real_reihe": [(_monat(m), w) for m, w in real],
             "inflation_reihe": [(_monat(m), round(w, 2)) for m, w in i],
             "leitzins_reihe": [(_monat(m), round(w, 2)) for m, w in p]}
        zeilen.append(z)
    # Aufschläge gegenüber der Bundesanleihe in Basispunkten
    de = dict(ren.get("DEU", []))
    auf = []
    for code, name in EURO_AUFSCHLAG:
        reihe = [(_monat(m), round((w - de[m]) * 100)) for m, w in ren.get(code, []) if m in de]
        if reihe:
            auf.append({"key": code, "name": name, "aktuell": reihe[-1][1], "stand": reihe[-1][0],
                        "hoch": max(reihe, key=lambda x: x[1]), "reihe": reihe})
    return [{"teil": "renditen", "zeilen": zeilen}, {"teil": "aufschlaege", "zeilen": auf}]


# ---------------------------------------------------------------- Kreditrisiko


def etf(hole):
    zeilen = []
    for key, name, sym, stufe, anleihe in ETF:
        r = am._reihe(hole, sym)
        k = am._kennzahlen(r["reihe"])
        rendite = r["dividende12"] / r["kurs"] * 100 if r.get("dividende12") and r.get("kurs") else None
        zeilen.append({"key": key, "name": name, "symbol": sym, "stufe": stufe, "text": r["name"], "waehrung": r["waehrung"],
                       "anleihe": anleihe, "ausschuettung": round(rendite, 2) if rendite else None, **k,
                       "reihe": am._wochen(r["reihe"], jahre=20)})
    return {"teil": "etf", "zeilen": zeilen}


def gz(hole):
    reihe = []
    for z in _csv(hole, FED_GZ):
        a, b = _wert(z.get("gz_spread")), _wert(z.get("ebp"))
        if a is not None and z.get("date"):
            reihe.append((z["date"][:7] + "-15", round(a, 2), None if b is None else round(b, 2)))
    if len(reihe) < 100:
        raise RuntimeError("GZ-Aufschlag: zu wenige Werte")
    hoch = max(reihe, key=lambda x: x[1])
    schnitt = round(sum(x[1] for x in reihe) / len(reihe), 2)
    return {"teil": "gz", "stand": reihe[-1][0], "aktuell": reihe[-1][1], "ebp": reihe[-1][2], "schnitt": schnitt,
            "hoch": [hoch[0], hoch[1]], "reihe": reihe}


def ratings(hole):
    roh = hole(DAMODARAN, text=True)
    text = html.unescape(re.sub(r"<[^>]+>", " ", roh))
    stand = re.search(r"as of\s+([A-Za-z]+\s+\d{4})", text)
    tok = text.split()
    treffer = []
    for i, t in enumerate(tok):
        if re.fullmatch(r"[A-Za-z]{1,3}\d?/[A-Z]{1,3}[+-]?", t) and i + 1 < len(tok) and re.fullmatch(r"\d+(\.\d+)?%", tok[i + 1]):
            treffer.append((tok[i - 2], tok[i - 1], t, float(tok[i + 1].rstrip("%"))))
    # Die Seite stellt zwei Tabellen zeilenweise nebeneinander: grosse Firmen ausserhalb des Finanzsektors, dann Finanzfirmen
    gross = treffer[0::2]
    if len(gross) < 10:
        raise RuntimeError("Damodaran: Tabelle nicht erkannt")
    stufen = []
    for von, bis, rating, aufschlag in reversed(gross):  # AAA zuerst
        moodys, sp = rating.split("/")
        stufen.append({"sp": sp, "moodys": moodys, "aufschlag": aufschlag, "deckung_ab": _wert(von) if (_wert(von) or 0) > -1000 else None})
    return {"teil": "ratings", "stand": stand.group(1) if stand else None, "stufen": stufen}


def anleihen(hole, sicher):
    teile = [sicher(lambda _: welt(hole), "Anleihen Weltmarkt")]
    teile += sicher(lambda _: renditen(hole), "Anleihen Renditen") or []
    teile += [sicher(lambda _: etf(hole), "Anleihen ETF"), sicher(lambda _: gz(hole), "Anleihen GZ-Aufschlag"),
              sicher(lambda _: ratings(hole), "Anleihen Ratings")]
    return [t for t in teile if t]


if __name__ == "__main__":
    import json
    import sys
    import abruf

    teile = anleihen(abruf.hole, abruf.sicher)
    with open(sys.argv[1] if len(sys.argv) > 1 else "/dev/null", "w", encoding="utf-8") as f:
        json.dump({"rows": teile}, f, ensure_ascii=False, separators=(",", ":"))
    print([t["teil"] for t in teile], abruf.FEHLER)
