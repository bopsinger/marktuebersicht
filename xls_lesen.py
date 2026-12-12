"""Liest Tabellenblätter aus alten Excel-Dateien (.xls, BIFF8) nur mit der Python-Standardbibliothek.

Unterstützt Zahlen, Texte aus der gemeinsamen Textliste und Ergebnisse von Formeln; genug für Datentabellen
wie Robert Shillers ie_data.xls. Aufruf: blatt(roh, "Data") -> {(zeile, spalte): wert}.
"""
import struct


def _ole_strom(roh, gesucht="Workbook"):
    """Holt einen Datenstrom aus der zusammengesetzten Datei (OLE2), in der alte Excel-Dateien stecken."""
    if roh[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("keine alte Excel-Datei")
    gross = 1 << struct.unpack_from("<H", roh, 0x1E)[0]
    klein = 1 << struct.unpack_from("<H", roh, 0x20)[0]
    erster_ordner, grenze = struct.unpack_from("<I", roh, 0x30)[0], struct.unpack_from("<I", roh, 0x38)[0]
    erste_minifat, n_minifat = struct.unpack_from("<II", roh, 0x3C)
    erste_difat, n_difat = struct.unpack_from("<II", roh, 0x44)
    sektor = lambda n: roh[(n + 1) * gross:(n + 2) * gross]
    fat_sektoren = [s for s in struct.unpack_from("<109I", roh, 0x4C) if s < 0xFFFFFFFA]
    n = erste_difat
    for _ in range(n_difat):
        werte = struct.unpack(f"<{gross // 4}I", sektor(n))
        fat_sektoren += [s for s in werte[:-1] if s < 0xFFFFFFFA]
        n = werte[-1]
    fat = []
    for s in fat_sektoren:
        fat += struct.unpack(f"<{gross // 4}I", sektor(s))

    def kette(start, tabelle, lesen):
        teile, n, gesehen = [], start, set()
        while n < 0xFFFFFFFA and n not in gesehen:
            gesehen.add(n)
            teile.append(lesen(n))
            n = tabelle[n]
        return b"".join(teile)

    ordner = kette(erster_ordner, fat, sektor)
    eintraege = []
    for i in range(0, len(ordner), 128):
        e = ordner[i:i + 128]
        laenge = struct.unpack_from("<H", e, 0x40)[0]
        name = e[:max(0, laenge - 2)].decode("utf-16-le", "replace")
        eintraege.append((name, e[0x42], struct.unpack_from("<I", e, 0x74)[0], struct.unpack_from("<I", e, 0x78)[0]))
    wurzel = next(e for e in eintraege if e[1] == 5)
    for name, art, start, groesse in eintraege:
        if art == 2 and name in (gesucht, "Book"):
            if groesse >= grenze:
                return kette(start, fat, sektor)[:groesse]
            mf = kette(erste_minifat, fat, sektor) if n_minifat else b""
            minifat = struct.unpack(f"<{len(mf) // 4}I", mf)
            ministrom = kette(wurzel[2], fat, sektor)
            return kette(start, minifat, lambda m: ministrom[m * klein:(m + 1) * klein])[:groesse]
    raise ValueError("kein Arbeitsmappen-Strom")


def _datensaetze(strom):
    i = 0
    while i + 4 <= len(strom):
        art, laenge = struct.unpack_from("<HH", strom, i)
        yield i, art, strom[i + 4:i + 4 + laenge]
        i += 4 + laenge


def _textliste(teile):
    """Gemeinsame Textliste (SST) samt Fortsetzungsdatensätzen lesen."""
    pos = [0, 8]  # Teil, Stelle; die ersten 8 Bytes sind zwei Zähler

    def lies(n):
        aus = b""
        while n > 0:
            t = teile[pos[0]]
            if pos[1] >= len(t):
                pos[0] += 1
                pos[1] = 0
                continue
            stueck = t[pos[1]:pos[1] + n]
            aus += stueck
            pos[1] += len(stueck)
            n -= len(stueck)
        return aus

    def lies_zeichen(anzahl, breit):
        aus = []
        while anzahl > 0:
            t = teile[pos[0]]
            if pos[1] >= len(t):  # Text läuft in den nächsten Datensatz: dort steht zuerst ein neues Kennzeichen
                pos[0] += 1
                pos[1] = 0
                breit = teile[pos[0]][0] & 1
                pos[1] = 1
                continue
            je = 2 if breit else 1
            moeglich = min(anzahl, (len(t) - pos[1]) // je)
            roh = t[pos[1]:pos[1] + moeglich * je]
            aus.append(roh.decode("utf-16-le" if breit else "latin-1"))
            pos[1] += moeglich * je
            anzahl -= moeglich
        return "".join(aus)

    gesamt = struct.unpack_from("<I", teile[0], 4)[0]
    texte = []
    for _ in range(gesamt):
        if pos[0] >= len(teile) or (pos[0] == len(teile) - 1 and pos[1] >= len(teile[-1])):
            break
        anzahl = struct.unpack("<H", lies(2))[0]
        kennung = lies(1)[0]
        laeufe = struct.unpack("<H", lies(2))[0] if kennung & 8 else 0
        zusatz = struct.unpack("<I", lies(4))[0] if kennung & 4 else 0
        texte.append(lies_zeichen(anzahl, kennung & 1))
        lies(4 * laeufe + zusatz)
    return texte


def _rk(wert):
    if wert & 2:
        z = wert >> 2
        if z & 0x20000000:
            z -= 0x40000000
        z = float(z)
    else:
        z = struct.unpack("<d", struct.pack("<Q", (wert & 0xFFFFFFFC) << 32))[0]
    return z / 100 if wert & 1 else z


def blatt(roh, name):
    """Alle Zellen eines Tabellenblatts als {(zeile, spalte): Zahl oder Text}."""
    strom = _ole_strom(roh)
    blaetter, sst, i_sst = {}, [], None
    saetze = list(_datensaetze(strom))
    for k, (_, art, daten) in enumerate(saetze):
        if art == 0x0085:  # Blattverzeichnis
            lang, kennung = daten[6], daten[7]
            n = daten[8:8 + lang * (2 if kennung & 1 else 1)].decode("utf-16-le" if kennung & 1 else "latin-1")
            blaetter[n] = struct.unpack_from("<I", daten, 0)[0]
        elif art == 0x00FC and i_sst is None:
            i_sst = k
    if i_sst is not None:
        teile = [saetze[i_sst][2]]
        for _, art, daten in saetze[i_sst + 1:]:
            if art != 0x003C:
                break
            teile.append(daten)
        sst = _textliste(teile)
    if name not in blaetter:
        raise ValueError(f"Blatt {name} fehlt")
    zellen = {}
    for _, art, d in _datensaetze(strom[blaetter[name]:]):
        if art == 0x000A:  # Blattende
            break
        if art == 0x0203:
            r, c = struct.unpack_from("<HH", d)
            zellen[(r, c)] = struct.unpack_from("<d", d, 6)[0]
        elif art == 0x027E:
            r, c = struct.unpack_from("<HH", d)
            zellen[(r, c)] = _rk(struct.unpack_from("<I", d, 6)[0])
        elif art == 0x00BD:
            r, c = struct.unpack_from("<HH", d)
            for j in range((len(d) - 6) // 6):
                zellen[(r, c + j)] = _rk(struct.unpack_from("<I", d, 4 + 6 * j + 2)[0])
        elif art == 0x00FD:
            r, c = struct.unpack_from("<HH", d)
            k = struct.unpack_from("<I", d, 6)[0]
            if k < len(sst):
                zellen[(r, c)] = sst[k]
        elif art == 0x0006:
            r, c = struct.unpack_from("<HH", d)
            if d[12:14] != b"\xff\xff":
                zellen[(r, c)] = struct.unpack_from("<d", d, 6)[0]
    return zellen
