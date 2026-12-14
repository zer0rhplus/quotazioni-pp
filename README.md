# Quotazioni per Portfolio Performance

Un file JSON per titolo (`json/<ISIN>.json`), aggiornato da GitHub Actions dal martedì al sabato, per i titoli che
Portfolio Performance non riesce a scaricare da solo.

- BTP e obbligazioni: chiusure giornaliere di Borsa Italiana (MOT / EuroTLX).
- Fondi italiani: NAV ufficiale dalla pagina del fondo su Borsa Italiana.
- Fondi solo in USD: NAV di Financial Times convertito in EUR con il cambio di riferimento BCE.

Elenco dei titoli e fonti in `titoli.csv`. Script: `aggiorna.py` (solo libreria standard di Python).

## In Portfolio Performance
Titolo → Modifica → Quotazioni storiche → fornitore **JSON**:
- URL: `https://raw.githubusercontent.com/<utente>/<repository>/main/json/<ISIN>.json`
- Percorso data: `$[*].date`
- Percorso chiusura: `$[*].close`

Dati a solo scopo personale; la fonte di ogni prezzo resta quella indicata sopra.
