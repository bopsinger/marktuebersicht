"""Aktienseite: Weltmarkt nach Märkten und Sektoren, Bewertung, Risiko, dazu Sektoren und Shiller-KGV für die USA.

Quellen: State Street (Bestandsliste des SPDR Portfolio MSCI Global Stock Market ETF, für die Anteile der Märkte)
und Yahoo Finance (Kurse, Sektorgewichte des iShares MSCI ACWI, KGV). Renditen aus den um Dividenden bereinigten
Schlusskursen (Gesamtrendite). Liefert eine Liste eigenständiger Teile ({"teil": ...}).
Die Yahoo-Netzfunktionen kommen aus abruf.py (hole, yahoo_crumb), damit Cookies und Wiederholungen gleich bleiben.
"""
import csv
import datetime as dt
import io
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor

TEILE = ("maerkte", "sektorgewichte", "sektoren", "stress", "bewertung", "buffett", "indizes", "shiller")
SSGA = "https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spgm.xlsx"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

MAERKTE = [
    # key, Name, Handelswährungen in der Bestandsliste, Länder-ETF für Rendite und Bewertung, Bezeichnung des ETF
    ("usa", "USA", ("USD",), "SPY", "SPDR S&P 500"),
    ("eurozone", "Eurozone", ("EUR",), "EZU", "iShares MSCI Eurozone"),
    ("japan", "Japan", ("JPY",), "EWJ", "iShares MSCI Japan"),
    ("kanada", "Kanada", ("CAD",), "EWC", "iShares MSCI Canada"),
    ("grossbritannien", "Grossbritannien", ("GBP",), "EWU", "iShares MSCI United Kingdom"),
    ("china", "China", ("HKD", "CNY"), "MCHI", "iShares MSCI China"),
    ("schweiz", "Schweiz", ("CHF",), "EWL", "iShares MSCI Switzerland"),
    ("taiwan", "Taiwan", ("TWD",), "EWT", "iShares MSCI Taiwan"),
    ("indien", "Indien", ("INR",), "INDA", "iShares MSCI India"),
    ("suedkorea", "Südkorea", ("KRW",), "EWY", "iShares MSCI South Korea"),
    ("australien", "Australien", ("AUD",), "EWA", "iShares MSCI Australia"),
]
# In US-Dollar gehandelte Auslandstitel (hinterlegte Aktien) dem Heimatmarkt zuordnen
AUSLAND_IN_USD = [
    ("taiwan", r"TAIWAN SEMI|HON HAI|CHUNGHWA|UNITED MICROELECTRON|AUO CORP|ASE TECH"),
    ("suedkorea", r"SAMSUNG|POSCO|KB FINANCIAL|SHINHAN|WOORI|KOREA ELEC|\bLG\b|SK HYNIX"),
    ("indien", r"ICICI|STATE BANK OF INDI|DR\. REDDY|RELIANCE|LARSEN|INFOSYS|MAHINDRA|WIPRO|HDFC|TATA|AXIS BANK"),
    ("china", r"ALIBABA|PDD HOLDINGS|BAIDU|JD\.COM|NETEASE|TRIP\.COM|TAL EDUCATION|VIPSHOP|KE HOLDINGS|\bNIO\b|LI AUTO|XPENG|YUM CHINA|BEIGENE|BEONE|ZTO|FUTU|BILIBILI|TENCENT MUSIC|H WORLD|NEW ORIENTAL"),
    ("grossbritannien", r"ASTRAZENECA|COMPASS GROUP"),
]

FELDER = ("t1", "ytd", "j1", "j5", "j10", "pa10", "j20", "pa20")

SEKTORNAMEN = {"technology": ("Technologie", "IXN"), "financial_services": ("Finanzen", "IXG"),
               "healthcare": ("Gesundheit", "IXJ"), "industrials": ("Industrie", "EXI"),
               "consumer_cyclical": ("Zyklischer Konsum", "RXI"), "communication_services": ("Kommunikation", "IXP"),
               "consumer_defensive": ("Basiskonsum", "KXI"), "energy": ("Energie", "IXC"),
               "basic_materials": ("Grundstoffe", "MXI"), "utilities": ("Versorger", "JXI"), "realestate": ("Immobilien", "REET")}

SEKTOR_INDEX_ETF = {"usa": "SPY"}  # Sektorgewichte des Index laut Yahoo
SEKTOREN = {
    "usa": [("Technologie", "XLK"), ("Finanzen", "XLF"), ("Gesundheit", "XLV"), ("Zyklischer Konsum", "XLY"),
            ("Basiskonsum", "XLP"), ("Energie", "XLE"), ("Industrie", "XLI"), ("Grundstoffe", "XLB"),
            ("Versorger", "XLU"), ("Kommunikation", "XLC"), ("Immobilien", "XLRE")],
}

BEWERTUNG = [("welt", "Welt", "ACWI"), ("usa", "USA (S&P 500)", "SPY"), ("nasdaq", "USA (Nasdaq 100)", "QQQ"),
             ("dow", "USA (Dow Jones)", "DIA"), ("russell", "USA (Russell 2000)", "IWM"),
             ("gleich", "USA (S&P 500 gleich gewichtet)", "RSP")] + \
    [(k, n, e) for k, n, _, e, _ in MAERKTE if k != "usa"]


def _reihe(hole, symbol, tage=7305 + 40):
    """Tägliche Schlusskurse, um Dividenden bereinigt (adjclose), als [(date, wert)]."""
    start = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=tage)).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
           f"?period1={start}&period2={int(time.time()) + 86400}&interval=1d&events=div")
    j = hole(url)["chart"]["result"][0]
    meta = j["meta"]
    tz = dt.timezone(dt.timedelta(seconds=meta.get("gmtoffset", 0)))
    adj = (j["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    werte = adj or j["indicators"]["quote"][0].get("close") or []
    reihe = [(dt.datetime.fromtimestamp(t, tz).date(), float(w)) for t, w in zip(j.get("timestamp") or [], werte) if w is not None]
    # Laufender Kurs: Faktor zwischen bereinigtem und unbereinigtem Schluss bleibt am letzten Tag 1
    letzt, zeit = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if reihe and letzt and zeit:
        tag = dt.datetime.fromtimestamp(zeit, tz).date()
        if reihe[-1][0] == tag:
            reihe[-1] = (tag, float(letzt))
        elif reihe[-1][0] < tag:
            reihe.append((tag, float(letzt)))
    # Ausschüttungen der letzten zwölf Monate (für die selbst berechnete Dividendenrendite)
    grenze = time.time() - 365 * 86400
    div12 = sum(d.get("amount", 0) for d in ((j.get("events") or {}).get("dividends") or {}).values() if d.get("date", 0) >= grenze)
    return {"reihe": reihe, "name": meta.get("longName") or meta.get("shortName"), "waehrung": meta.get("currency"),
            "dividende12": div12, "kurs": letzt,
            "stand": dt.datetime.fromtimestamp(zeit, dt.timezone.utc).isoformat() if zeit else None}


def _vor(reihe, tage):
    ziel = reihe[-1][0] - dt.timedelta(days=tage)
    if reihe[0][0] > ziel + dt.timedelta(days=10):
        return None
    kandidat = None
    for d, w in reihe:
        if d <= ziel:
            kandidat = w
    return kandidat


def _rendite(reihe, tage=None, seit=None):
    if not reihe:
        return None
    basis = _vor(reihe, tage) if tage else None
    if seit:
        vorher = [w for d, w in reihe if d <= seit]
        basis = vorher[-1] if vorher else None
    if tage == 1:
        basis = reihe[-2][1] if len(reihe) > 1 else None
    return None if not basis else round((reihe[-1][1] / basis - 1) * 100, 2)


def _kennzahlen(reihe):
    heute = reihe[-1][0]
    aus = {"t1": _rendite(reihe, 1), "w1": _rendite(reihe, 7), "m1": _rendite(reihe, 30),
           "ytd": _rendite(reihe, seit=dt.date(heute.year - 1, 12, 31)), "j1": _rendite(reihe, 365),
           "j5": _rendite(reihe, 365 * 5 + 1), "j10": _rendite(reihe, 3652), "j20": _rendite(reihe, 7305)}
    aus["pa10"] = None if aus["j10"] is None else round(((1 + aus["j10"] / 100) ** 0.1 - 1) * 100, 2)
    aus["pa20"] = None if aus["j20"] is None else round(((1 + aus["j20"] / 100) ** 0.05 - 1) * 100, 2)
    return aus


def _wochen(reihe, jahre=5, normiert=True):
    grenze = reihe[-1][0] - dt.timedelta(days=round(365.25 * jahre))
    wochen = {}
    for d, w in reihe:
        if d >= grenze:
            wochen[d.isocalendar()[:2]] = (d, w)
    punkte = sorted(wochen.values())
    if punkte and punkte[-1][0] != reihe[-1][0]:
        punkte.append(reihe[-1])
    if normiert and punkte:
        b = punkte[0][1]
        return [(d.isoformat(), round(w / b * 100, 2)) for d, w in punkte]
    return [(d.isoformat(), round(w, 2)) for d, w in punkte]


def _ssga_bestand(url=SSGA):
    """Bestandsliste als [(Name, Gewicht in %, Handelswährung)] und Stichtag."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=60) as r:
        roh = r.read()
    z = zipfile.ZipFile(io.BytesIO(roh))
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    texte = ["".join(t.text or "" for t in si.iter(m + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(m + "si")]
    zeilen = []
    for row in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(m + "row"):
        zellen = []
        for c in row.findall(m + "c"):
            v = c.find(m + "v")
            zellen.append(texte[int(v.text)] if c.get("t") == "s" and v is not None else (v.text if v is not None else ""))
        zeilen.append(zellen)
    stand = next((z[1] for z in zeilen if z and z[0].startswith("Holdings")), "")
    i = next(k for k, z in enumerate(zeilen) if z and z[0] == "Name")
    kopf = zeilen[i]
    bestand = []
    for z in zeilen[i + 1:]:
        d = dict(zip(kopf, z))
        try:
            bestand.append((d["Name"], float(d["Weight"]), d["Local Currency"]))
        except (KeyError, ValueError):
            pass
    return bestand, stand.replace("As of ", "")


def _ohne_klasse(name):
    """Firmenname ohne Aktienklasse, damit z. B. Alphabet A und C als eine Firma zählen."""
    return re.split(r"\s+(?:CL(?:ASS)?\s+[A-Z]\b|Class [A-Z]\b|Common Stock|Capital Stock|Ordinary Shares|American Depositary)", name, maxsplit=1, flags=re.I)[0].strip().upper()


def anteil_top5_us(hole):
    """Anteil der fünf grössten Firmen am Index: S&P 500 aus den Gewichten des SPY (State Street),
    Nasdaq Composite aus dem Börsenwert aller an der Nasdaq kotierten Aktien (Aktienliste von nasdaq.com)."""
    aus = {}
    try:
        bestand, _ = _ssga_bestand("https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx")
        firmen = {}
        for name, gewicht, _ in bestand:
            firmen[_ohne_klasse(name)] = firmen.get(_ohne_klasse(name), 0) + gewicht
        summe = sum(firmen.values())
        if summe > 90:
            aus["spx"] = round(sum(sorted(firmen.values(), reverse=True)[:5]) / summe * 100, 1)
    except Exception:  # noqa: BLE001
        pass
    try:
        req = urllib.request.Request("https://api.nasdaq.com/api/screener/stocks?tableonly=true&exchange=nasdaq&download=true",
                                     headers={"User-Agent": UA, "Accept": "application/json, text/plain, */*"})
        with urllib.request.urlopen(req, timeout=60) as r:
            import json
            zeilen = json.loads(r.read())["data"]["rows"]
        firmen = {}
        for z in zeilen:
            if re.search(r"warrant|\bunits?\b|\brights?\b|preferred|depositary shares? each representing a fraction|notes due", z["name"], re.I):
                continue
            try:
                cap = float(z.get("marketCap") or 0)
            except ValueError:
                continue
            if cap > 0:
                k = _ohne_klasse(z["name"])
                firmen[k] = max(firmen.get(k, 0), cap)  # jede Aktienklasse meldet den Wert der ganzen Firma
        if len(firmen) > 2000:
            aus["ixic"] = round(sum(sorted(firmen.values(), reverse=True)[:5]) / sum(firmen.values()) * 100, 1)
    except Exception:  # noqa: BLE001
        pass
    return aus


def maerkte(daten):
    bestand, stand = _ssga_bestand()
    anteil = {k: 0.0 for k, *_ in MAERKTE}
    anteil["uebrige"] = 0.0
    nach_waehrung = {w: k for k, _, ws, _, _ in MAERKTE for w in ws}
    for name, gewicht, waehrung in bestand:
        markt = nach_waehrung.get(waehrung, "uebrige")
        if waehrung == "USD":
            for ziel, muster in AUSLAND_IN_USD:
                if re.search(muster, name):
                    markt = ziel
                    break
            else:
                if re.search(r"\b(ADR|GDR|ADS)\b", name):
                    markt = "uebrige"
        anteil[markt] += gewicht
    summe = sum(anteil.values())
    zeilen = []
    for key, name, _, etf, text in MAERKTE:
        r = daten.get(etf)
        k = _kennzahlen(r["reihe"]) if r else {}
        zeilen.append({"key": key, "name": name, "anteil": round(anteil[key] / summe * 100, 2), "symbol": etf, "text": text,
                       **{f: k.get(f) for f in FELDER}})
    zeilen.sort(key=lambda z: -z["anteil"])
    welt = _kennzahlen(daten["ACWI"]["reihe"]) if "ACWI" in daten else {}
    return {"teil": "maerkte", "stand": stand, "titel": len(bestand), "uebrige": round(anteil["uebrige"] / summe * 100, 2),
            "zeilen": zeilen, "welt": {f: welt.get(f) for f in FELDER}}


def sektorgewichte(hole, crumb, daten):
    if not crumb:
        raise RuntimeError("kein Yahoo-Crumb")
    url = f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/ACWI?modules=topHoldings&crumb={urllib.parse.quote(crumb)}"
    th = hole(url)["quoteSummary"]["result"][0]["topHoldings"]
    zeilen = []
    for eintrag in th.get("sectorWeightings", []):
        for schluessel, wert in eintrag.items():
            name, etf = SEKTORNAMEN.get(schluessel, (schluessel, None))
            k = _kennzahlen(daten[etf]["reihe"]) if etf in daten else {}
            zeilen.append({"name": name, "anteil": round((wert.get("raw") or 0) * 100, 2), "symbol": etf,
                           **{f: k.get(f) for f in FELDER}})
    if not zeilen:
        raise RuntimeError("Yahoo liefert keine Sektorgewichte")
    zeilen.sort(key=lambda z: -z["anteil"])
    return {"teil": "sektorgewichte", "zeilen": zeilen}


def sektoren(daten, hole=None, crumb=None):
    """Sektoren je Region mit Wertentwicklung (Sektor-ETF) und Anteil am Index (Sektorgewichte des Index-ETF laut Yahoo)."""
    gewichte = {}
    for region, etf in SEKTOR_INDEX_ETF.items():
        try:
            url = f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{etf}?modules=topHoldings&crumb={urllib.parse.quote(crumb)}"
            th = hole(url)["quoteSummary"]["result"][0]["topHoldings"]
            gewichte[region] = {SEKTORNAMEN.get(k, (k,))[0]: round((v.get("raw") or 0) * 100, 2)
                                for e in th.get("sectorWeightings", []) for k, v in e.items()}
        except Exception:  # noqa: BLE001
            gewichte[region] = {}
    aus = {"teil": "sektoren", "regionen": {}}

    def kursrendite(sym):
        """Kursveränderung ohne Dividenden über 1 und 5 Jahre (für die Rückrechnung der Anteile)."""
        try:
            reihe, jetzt = _kurse(hole, sym, "6y")
            return {j: jetzt / _vor(reihe, 365 * j + (j > 1)) - 1 for j in (1, 5)}
        except Exception:  # noqa: BLE001
            return {}
    for region, liste in SEKTOREN.items():
        zeilen = []
        for name, sym in liste:
            if sym in daten:
                k = _kennzahlen(daten[sym]["reihe"])
                zeilen.append({"name": name, "symbol": sym, "anteil": gewichte.get(region, {}).get(name),
                               **{f: k[f] for f in ("t1", "w1", "m1", "ytd", "j1", "j5", "j10")}})
        # Anteile vor 1 und 5 Jahren geschätzt: heutiger Anteil geteilt durch die Kursveränderung seither, neu auf 100 % gerechnet
        renditen = {z["symbol"]: kursrendite(z["symbol"]) for z in zeilen if z["anteil"]}
        for j in (1, 5):
            roh = {z["symbol"]: z["anteil"] / (1 + renditen[z["symbol"]][j]) for z in zeilen
                   if z["anteil"] and renditen.get(z["symbol"], {}).get(j) is not None}
            summe = sum(roh.values())
            for z in zeilen:
                z[f"anteil_j{j}"] = round(roh[z["symbol"]] / summe * 100, 2) if z["symbol"] in roh and len(roh) == len(renditen) else None
        aus["regionen"][region] = zeilen
    if not any(aus["regionen"].values()):
        raise RuntimeError("keine Sektordaten")
    return aus


# Shiller-KGV (CAPE): Kurs des S&P 500 geteilt durch den Durchschnitt der realen Gewinne über zehn Jahre.
# Monatswerte seit 1881 aus Robert Shillers Datentabelle (shillerdata.com, ie_data.xls).
SHILLER = "https://shillerdata.com/"


def shiller():
    import xls_lesen
    def lies(url):
        for versuch in range(4):
            try:
                return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read()
            except Exception:  # noqa: BLE001
                if versuch == 3:
                    raise
                time.sleep(3 * (versuch + 1))
    seite = lies(SHILLER).decode("utf-8", "replace")
    link = re.search(r'(?:https?:)?//[^"\s]+/ie_data\.xls[^"\s]*', seite)
    if not link:
        raise RuntimeError("Shiller: kein Download-Link")
    url = link.group(0)
    zellen = xls_lesen.blatt(lies(("https:" + url) if url.startswith("//") else url), "Data")
    kopf = next(r for (r, c), v in zellen.items() if c == 0 and v == "Date")  # Kopfzeile der Datentabelle
    spalte = next(c for (r, c), v in zellen.items() if r == kopf and v == "CAPE")
    # Spalten der Datentabelle: 0 Datum, 1 Kurs, 2 Dividenden (12 Monate), 3 Gewinne (12 Monate), 6 Rendite 10J-Staatsanleihe
    reihen = {k: [] for k in ("cape", "kgv", "gewinn", "dividende", "zins", "praemie")}
    zahl = lambda r, c: zellen.get((r, c)) if isinstance(zellen.get((r, c)), float) else None
    for r in sorted({r for r, _ in zellen if r > kopf}):
        d = zahl(r, 0)
        if d is None:
            continue
        jahr, monat = int(d), round((d - int(d)) * 100)
        if not 1 <= monat <= 12:
            continue
        tag = f"{jahr}-{monat:02d}-01"
        p, dv, e, z, c = zahl(r, 1), zahl(r, 2), zahl(r, 3), zahl(r, 6), zahl(r, spalte)
        if c:
            reihen["cape"].append((tag, round(c, 2)))
        if p and e and e > 0:
            reihen["kgv"].append((tag, round(p / e, 2)))
            reihen["gewinn"].append((tag, round(e / p * 100, 2)))
            if z is not None:
                reihen["praemie"].append((tag, round(e / p * 100 - z, 2)))
        if p and dv:
            reihen["dividende"].append((tag, round(dv / p * 100, 2)))
        if z is not None:
            reihen["zins"].append((tag, round(z, 2)))
    reihe = reihen["cape"]
    if len(reihe) < 1000:
        raise RuntimeError("Shiller: zu wenige Werte")
    werte = [w for _, w in reihe]
    kennzahlen = {k: {"wert": v[-1][1], "stand": v[-1][0], "mittel": round(sum(w for _, w in v) / len(v), 2)} for k, v in reihen.items() if v}
    return {"teil": "shiller", "stand": reihe[-1][0], "wert": reihe[-1][1], "mittel": round(sum(werte) / len(werte), 1),
            "hoch": max(reihe, key=lambda x: x[1]), "tief": min(reihe, key=lambda x: x[1]), "reihe": reihe,
            "reihen": {k: v for k, v in reihen.items() if k != "cape"}, "kennzahlen": kennzahlen}


def _wochenreihe20(hole, symbol):
    j = hole(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=20y&interval=1wk")["chart"]["result"][0]
    reihe = [(dt.date.fromtimestamp(t).isoformat(), round(w, 2)) for t, w in zip(j.get("timestamp") or [], j["indicators"]["quote"][0].get("close") or []) if w is not None]
    letzt = j["meta"].get("regularMarketPrice")
    return reihe, letzt


STRESS = [  # key, Name, Yahoo-Symbol: erwartete Schwankung laut Optionsmarkt, in Prozent pro Jahr
    ("vix", "VIX (S&P 500)", "^VIX"), ("vix3m", "VIX über 3 Monate", "^VIX3M"), ("vxn", "Nasdaq 100 (VXN)", "^VXN"),
    ("vxd", "Dow Jones (VXD)", "^VXD"), ("indien", "Indien (India VIX)", "^INDIAVIX"),
    ("oel", "Rohöl (OVX)", "^OVX"), ("gold", "Gold (GVZ)", "^GVZ"),
]


def stress(hole):
    def eins(e):
        key, name, sym = e
        try:
            reihe, jetzt = _wochenreihe20(hole, sym)
        except Exception:  # noqa: BLE001
            return None
        return {"key": key, "name": name, "symbol": sym, "jetzt": round(jetzt or reihe[-1][1], 2), "reihe": reihe} if reihe else None
    with ThreadPoolExecutor(4) as ex:
        reihen = [r for r in ex.map(eins, STRESS) if r]
    vix = next(r for r in reihen if r["key"] == "vix")["reihe"]
    werte = [w for _, w in vix]
    return {"teil": "stress", "stand": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "vix_mittel": round(sum(werte) / len(werte), 1), "vix_hoch": max(vix, key=lambda x: x[1]), "reihen": reihen}


def bewertung(hole, crumb, daten):
    if not crumb:
        raise RuntimeError("kein Yahoo-Crumb")
    syms = ",".join(s for _, _, s in BEWERTUNG)
    url = f"https://query2.finance.yahoo.com/v7/finance/quote?symbols={urllib.parse.quote(syms)}&crumb={urllib.parse.quote(crumb)}"
    roh = {q["symbol"]: q for q in hole(url)["quoteResponse"]["result"]}
    zeilen = []
    for key, name, sym in BEWERTUNG:
        q, r = roh.get(sym, {}), daten.get(sym, {})
        div = r.get("dividende12") / r["kurs"] * 100 if r.get("dividende12") and r.get("kurs") else None
        zeilen.append({"key": key, "name": name, "symbol": sym,
                       "kgv": round(q["trailingPE"], 1) if q.get("trailingPE") else None,
                       "dividende": round(div, 2) if div else None})
    if not any(z["kgv"] for z in zeilen):
        raise RuntimeError("Yahoo liefert kein KGV")
    return {"teil": "bewertung", "zeilen": zeilen}


# Buffett-Indikator: Börsenwert aller kotierten inländischen Firmen geteilt durch die Wirtschaftsleistung (BIP).
# Grundlage Weltbank (CM.MKT.LCAP.GD.ZS, Jahresende, CC BY 4.0) bzw. EZB für die Eurozone (monatlich),
# fortgeschrieben mit der Kursänderung eines breiten Index seit dem Stichtag (BIP bleibt auf dem Stand des Stichtags).
BUFFETT = [  # key, Weltbank-Land, Index zum Fortschreiben, Name des Index
    ("welt", "WLD", "ACWI", "MSCI ACWI (ETF, in USD)"), ("usa", "USA", "^W5000", "Wilshire 5000"),
    ("japan", "JPN", "^N225", "Nikkei 225"), ("kanada", "CAN", "^GSPTSE", "S&P/TSX"),
    ("china", "CHN", "000001.SS", "Shanghai Composite"), ("schweiz", "CHE", "^SSHI", "SPI"),
    ("indien", "IND", "^NSEI", "Nifty 50"), ("suedkorea", "KOR", "^KS11", "KOSPI"), ("australien", "AUS", "^AXJO", "S&P/ASX 200"),
]
# Weltbank-Werte, die anderen Quellen klar widersprechen: Indien 2025 mit 267 % etwa doppelt so hoch wie
# CEIC/GuruFocus (rund 120 bis 135 %), vermutlich NSE und BSE doppelt gezählt. Dort gilt das Jahr davor.
BUFFETT_HOECHSTJAHR = {"IND": 2024}
EZB = "https://data-api.ecb.europa.eu/service/data/"


def _kurse(hole, symbol, zeitraum="3y"):
    """Schlusskurse ohne Dividendenbereinigung (Standard: drei Jahre) als [(date, wert)], dazu der laufende Kurs."""
    j = hole(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range={zeitraum}&interval=1d")["chart"]["result"][0]
    tz = dt.timezone(dt.timedelta(seconds=j["meta"].get("gmtoffset", 0)))
    reihe = [(dt.datetime.fromtimestamp(t, tz).date(), float(w)) for t, w in zip(j.get("timestamp") or [], j["indicators"]["quote"][0].get("close") or []) if w is not None]
    return reihe, j["meta"].get("regularMarketPrice") or reihe[-1][1]


def _fortschreiben(hole, symbol, stichtag):
    reihe, jetzt = _kurse(hole, symbol)
    vorher = [w for d, w in reihe if d <= stichtag]
    if not vorher or stichtag < reihe[0][0]:
        raise RuntimeError(f"{symbol}: kein Kurs zum {stichtag}")
    return jetzt / vorher[-1]


def _ezb(hole, schluessel, n):
    text = hole(f"{EZB}{schluessel}?format=csvdata&lastNObservations={n}", text=True)
    zeilen = [z for z in csv.DictReader(io.StringIO(text)) if z.get("OBS_VALUE")]
    return [(z["TIME_PERIOD"], float(z["OBS_VALUE"])) for z in zeilen]


def buffett(hole):
    laender = ";".join(sorted({l for _, l, _, _ in BUFFETT}))
    j = hole(f"https://api.worldbank.org/v2/country/{laender}/indicator/CM.MKT.LCAP.GD.ZS?format=json&mrv=5&per_page=200")
    wb = {}
    for r in j[1] or []:
        jahr, land = int(r["date"]), r["countryiso3code"]
        if r["value"] is None or jahr > BUFFETT_HOECHSTJAHR.get(land, 9999):
            continue
        if land not in wb or jahr > wb[land][0]:
            wb[land] = (jahr, r["value"])
    zeilen = []
    for key, land, sym, index in BUFFETT:
        if land not in wb:
            continue
        jahr, basis = wb[land]
        try:
            f = _fortschreiben(hole, sym, dt.date(jahr, 12, 31))
        except Exception:  # noqa: BLE001
            continue
        zeilen.append({"key": key, "wert": round(basis * f, 1), "basis": round(basis, 1), "stichtag": f"{jahr}-12-31",
                       "quelle": "Weltbank", "index": index})
    # Eurozone: Marktwert der börsenkotierten Aktien von Emittenten im Euroraum (EZB, monatlich) durch das BIP der letzten vier Quartale
    try:
        aktien = _ezb(hole, "CSEC/M.N.U2.W0.S1.S1.N.L.LE.F511._Z._Z.EUR._T.M.V.N._T", 1)[-1]
        bip = _ezb(hole, "MNA/Q.Y.I9.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.V.N", 4)
        if len(bip) == 4:
            jahr, monat = map(int, aktien[0].split("-"))
            ende = dt.date(jahr + monat // 12, monat % 12 + 1, 1) - dt.timedelta(days=1)
            basis = aktien[1] / sum(w for _, w in bip) * 100
            f = _fortschreiben(hole, "^STOXX50E", ende)
            zeilen.append({"key": "eurozone", "wert": round(basis * f, 1), "basis": round(basis, 1), "stichtag": ende.isoformat(),
                           "quelle": "EZB", "index": "Euro Stoxx 50", "bip_bis": bip[-1][0]})
    except Exception:  # noqa: BLE001
        pass
    if len(zeilen) < 5:
        raise RuntimeError(f"Buffett-Indikator: nur {len(zeilen)} Märkte")
    return {"teil": "buffett", "zeilen": zeilen}


# Aktienindizes über zwanzig Jahre: Kursindizes in Lokalwährung (DAX als Performanceindex mit Dividenden), dazu der MSCI World
INDEXVERLAUF = [  # key, Name, Region, Yahoo-Symbol, Währung
    ("welt", "MSCI World", "Welt", "^990100-USD-STRD", "USD"),
    ("spx", "S&P 500", "USA", "^GSPC", "USD"), ("dji", "Dow Jones", "USA", "^DJI", "USD"),
    ("spxew", "S&P 500 gleich gewichtet", "USA", "^SPXEW", "USD"), ("rut", "Russell 2000", "USA", "^RUT", "USD"),
    ("ixic", "Nasdaq Composite", "USA", "^IXIC", "USD"), ("dax", "DAX", "Deutschland", "^GDAXI", "EUR"),
    ("ibex", "IBEX 35", "Spanien", "^IBEX", "EUR"), ("mib", "FTSE MIB", "Italien", "FTSEMIB.MI", "EUR"),
    ("smi", "SMI", "Schweiz", "^SSMI", "CHF"), ("ftse", "FTSE 100", "Grossbritannien", "^FTSE", "GBP"),
    ("n225", "Nikkei 225", "Japan", "^N225", "JPY"), ("nifty", "Nifty 50", "Indien", "^NSEI", "INR"),
    ("shcomp", "Shanghai Composite", "China", "000001.SS", "CNY"), ("kospi", "KOSPI", "Südkorea", "^KS11", "KRW"),
]


def indizes(hole):
    def eins(e):
        key, name, region, sym, wg = e
        try:
            reihe = _reihe(hole, sym)["reihe"]  # Tageskurse über gut 20 Jahre (bei Indizes ohne Dividendenbereinigung)
        except Exception:  # noqa: BLE001
            return None
        if len(reihe) < 250:
            return None
        k = _kennzahlen(reihe)
        # Zehn Jahre: die Tagesreihe beginnt teils ein paar Tage nach dem Stichtag; dann gilt der erste Kurs
        if k["j10"] is None and (reihe[-1][0] - reihe[0][0]).days > 3640:
            k["j10"] = round((reihe[-1][1] / reihe[0][1] - 1) * 100, 2)
            k["pa10"] = round(((1 + k["j10"] / 100) ** 0.1 - 1) * 100, 2)
        if k["j20"] is None and (reihe[-1][0] - reihe[0][0]).days > 7290:
            k["j20"] = round((reihe[-1][1] / reihe[0][1] - 1) * 100, 2)
            k["pa20"] = round(((1 + k["j20"] / 100) ** 0.05 - 1) * 100, 2)
        return {"key": key, "name": name, "region": region, "symbol": sym, "waehrung": wg, "kurs": round(reihe[-1][1], 2),
                "stand": reihe[-1][0].isoformat(), **{f: k[f] for f in ("t1", "ytd", "j1", "j5", "j10", "pa10", "j20", "pa20")},
                "reihe": _wochen(reihe, 20, normiert=False)}
    with ThreadPoolExecutor(4) as ex:
        zeilen = [z for z in ex.map(eins, INDEXVERLAUF) if z]
    if len(zeilen) < 6:
        raise RuntimeError(f"Indizes: nur {len(zeilen)} Reihen")
    return {"teil": "indizes", "zeilen": zeilen}


def aktienmarkt(hole, crumb_fn, sicher):
    symbole = sorted({e for _, _, _, e, _ in MAERKTE} | {"ACWI"} | {e for _, e in SEKTORNAMEN.values()}
                     | {s for l in SEKTOREN.values() for _, s in l}
                     | {s for _, _, s in BEWERTUNG})
    daten = {}

    def eins(s):
        return s, sicher(lambda _: _reihe(hole, s), f"Aktienseite {s}")

    with ThreadPoolExecutor(4) as ex:
        for s, r in ex.map(eins, symbole):
            if r and r["reihe"]:
                daten[s] = r
    crumb = crumb_fn()
    teile = [sicher(lambda _, fn=fn: fn(daten), f"Aktienseite {fn.__name__}") for fn in (maerkte,)]
    teile.append(sicher(lambda _: sektoren(daten, hole, crumb), "Aktienseite sektoren"))
    teile.append(sicher(lambda _: sektorgewichte(hole, crumb, daten), "Aktienseite sektorgewichte"))
    teile.append(sicher(lambda _: shiller(), "Aktienseite shiller"))
    teile.append(sicher(lambda _: stress(hole), "Aktienseite stress"))
    teile.append(sicher(lambda _: bewertung(hole, crumb, daten), "Aktienseite bewertung"))
    teile.append(sicher(lambda _: buffett(hole), "Aktienseite buffett"))
    teile.append(sicher(lambda _: indizes(hole), "Aktienseite indizes"))
    return [t for t in teile if t]


if __name__ == "__main__":
    import json
    import sys
    import abruf

    teile = aktienmarkt(abruf.hole, abruf.yahoo_crumb, abruf.sicher)
    with open(sys.argv[1] if len(sys.argv) > 1 else "/dev/null", "w", encoding="utf-8") as f:
        json.dump({"rows": teile}, f, ensure_ascii=False, separators=(",", ":"))
    print([t["teil"] for t in teile], abruf.FEHLER)
