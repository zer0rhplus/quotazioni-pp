"""Scarica le quotazioni che Portfolio Performance non sa leggere da solo e le salva in json/<ISIN>.json.

Formato dei file: [{"date": "AAAA-MM-GG", "close": 123.45}, ...], letto in PP con la fonte "JSON"
(percorso data $[*].date, percorso chiusura $[*].close).

Fonti (titoli.csv, colonna "fonte"):
- borsaitaliana: grafico di Borsa Italiana (POST), chiusure giornaliere degli ultimi 5 anni; chiave ISIN.MERCATO.
- fondo_bi: fondi su Borsa Italiana. La serie storica è in base 100: la si riporta in euro con il NAV ufficiale
  della pagina del fondo (salvato ogni giorno nel file) o con i prezzi già presenti nel file.
- ft_usd_in_eur: NAV in USD da Financial Times convertito in EUR con il cambio di riferimento BCE dello stesso giorno.

Solo libreria standard. I prezzi già nel file restano: si aggiungono le date nuove e si aggiornano le ultime.
Uso: python aggiorna.py [--solo ISIN ...]
"""
import csv
import datetime as dt
import html
import json
import re
import sys
import urllib.request
from pathlib import Path

QUI = Path(__file__).resolve().parent
CARTELLA = QUI / "json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def scarica(url, dati=None, intestazioni=None):
    h = {"User-Agent": UA}
    h.update(intestazioni or {})
    corpo = json.dumps(dati).encode() if dati is not None else None
    if corpo is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=corpo, headers=h)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8-sig", "replace")


def giorno(ts_ms):
    return dt.datetime.fromtimestamp(ts_ms / 1000, dt.timezone.utc).date().isoformat()


# --- fonti -------------------------------------------------------------------------------------------

def da_borsaitaliana(chiave, _vecchi):
    richiesta = {"request": {
        "SampleTime": "1d", "TimeFrame": "5y", "RequestedDataSetType": "ohlc", "ChartPriceType": "price",
        "Key": chiave, "OffSet": 0, "UseDelay": True, "KeyType": "Topic", "KeyType2": "Topic", "Language": "en-US"}}
    d = json.loads(scarica("https://charts.borsaitaliana.it/charts/services/ChartWService.asmx/GetPricesWithVolume",
                           richiesta))["d"]
    # ogni riga: [timestamp ms, apertura, massimo, minimo, chiusura, ...]
    return {giorno(r[0]): round(r[4], 4) for r in d if r[4]}


def nav_pagina_fondo(codice):
    pagina = scarica(f"https://www.borsaitaliana.it/borsa/fondi/dettaglio/{codice}.html?lang=it")
    testo = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pagina)))
    m = re.search(r"(\d+(?:\.\d{3})*,\d+)\s+[-+]?\d+,\d+%\s+Valuta:\s*EUR\s+Data:\s*(\d\d)/(\d\d)/(\d\d)", testo)
    if not m:
        raise ValueError(f"NAV non trovato nella pagina del fondo {codice}")
    nav = float(m.group(1).replace(".", "").replace(",", "."))
    return f"20{m.group(4)}-{m.group(3)}-{m.group(2)}", nav


def da_fondo_bi(codice, vecchi):
    prezzi = {}
    data_nav, nav = nav_pagina_fondo(codice)
    prezzi[data_nav] = nav
    noti = dict(vecchi)
    noti[data_nav] = nav
    r = json.loads(scarica("https://borsaitaliana.fidainformatica.it/storici/histo/serie", {"ticker": codice},
                           {"Referer": "https://www.borsaitaliana.it/"}))
    serie_id = r["ids"][0]
    serie = {}
    for blocco in r["results"]:
        for p in blocco.get(serie_id, []):
            serie[p["date"][:10]] = p["Close"]
    comuni = sorted(set(serie) & set(noti))
    if not comuni:
        print(f"   {codice}: nessuna data in comune per riportare la serie in euro, salvo solo il NAV del {data_nav}")
        return prezzi
    rif = comuni[-1]
    fattore = noti[rif] / serie[rif]
    inizio = min(noti)
    for d, v in serie.items():
        if d > rif or (d > inizio and d not in noti):  # solo i buchi, mai lo storico prima del primo prezzo noto
            prezzi[d] = round(v * fattore, 3)
    prezzi[data_nav] = nav  # il NAV ufficiale vince sempre
    return prezzi


def cambi_bce():
    testo = scarica("https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?lastNObservations=60&format=csvdata")
    righe = list(csv.DictReader(testo.splitlines()))
    return {r["TIME_PERIOD"]: float(r["OBS_VALUE"]) for r in righe if r.get("OBS_VALUE")}


def da_ft_usd_in_eur(simbolo, _vecchi):
    pagina = scarica(f"https://markets.ft.com/data/funds/tearsheet/historical?s={simbolo}")
    righe = re.findall(r"<span[^>]*>([A-Za-z]+, [A-Za-z]+ \d+, \d{4})</span>.*?</td><td[^>]*>[\d,\.]+</td>"
                       r"<td[^>]*>[\d,\.]+</td><td[^>]*>[\d,\.]+</td><td[^>]*>([\d,\.]+)</td>", pagina)
    if not righe:
        raise ValueError(f"nessuna riga nella tabella FT di {simbolo}")
    cambi = cambi_bce()
    prezzi = {}
    for data_txt, chiusura in righe:
        d = dt.datetime.strptime(data_txt, "%A, %B %d, %Y").date().isoformat()
        if d in cambi:  # senza il cambio BCE del giorno (festivi BCE) il prezzo si salta
            prezzi[d] = round(float(chiusura.replace(",", "")) / cambi[d], 2)
    return prezzi


FONTI = {"borsaitaliana": da_borsaitaliana, "fondo_bi": da_fondo_bi, "ft_usd_in_eur": da_ft_usd_in_eur}


# --- file ---------------------------------------------------------------------------------------------

def leggi(file):
    if not file.exists():
        return {}
    return {p["date"]: p["close"] for p in json.loads(file.read_text(encoding="utf-8"))}


def scrivi(file, prezzi):
    # sempre con i decimali: PP rifiuta i prezzi interi (es. 100 invece di 100.0)
    righe = [{"date": d, "close": float(prezzi[d])} for d in sorted(prezzi)]
    file.write_text(json.dumps(righe, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    solo = set(sys.argv[sys.argv.index("--solo") + 1:]) if "--solo" in sys.argv else None
    CARTELLA.mkdir(exist_ok=True)
    errori = 0
    with open(QUI / "titoli.csv", encoding="utf-8") as f:
        titoli = list(csv.DictReader(f, delimiter=";"))
    for t in titoli:
        if solo and t["file"] not in solo:
            continue
        file = CARTELLA / f"{t['file']}.json"
        vecchi = leggi(file)
        try:
            nuovi = FONTI[t["fonte"]](t["chiave"], vecchi)
        except Exception as e:  # un titolo che non risponde non ferma gli altri
            errori += 1
            print(f"!! {t['file']} {t['nome']}: {e}")
            continue
        if not nuovi:
            errori += 1
            print(f"!! {t['file']} {t['nome']}: nessun prezzo")
            continue
        tutti = {**vecchi, **nuovi}
        scrivi(file, tutti)
        ultimo = max(tutti)
        print(f"ok {t['file']} {t['nome']}: {len(tutti)} prezzi, ultimo {ultimo} = {tutti[ultimo]}")
    # esce con errore solo se non è andato bene nessun titolo, così GitHub avvisa per email
    if errori and errori == len([t for t in titoli if not solo or t["file"] in solo]):
        sys.exit(1)


if __name__ == "__main__":
    main()
