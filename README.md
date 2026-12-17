# Bot di trading criptovalute (Python, Windows)

Bot semplice e commentato in italiano. Scarica i prezzi reali e pubblici
di Bitcoin (BTC/USDT) da Binance e applica la strategia di incrocio
delle medie mobili SMA 9/21 su candele da 15 minuti: segnali molto
più frequenti della versione originale a 1 ora (490 operazioni in
6 mesi di backtest contro 54). Più trade significa anche più rumore
e, nel mondo reale, più commissioni: vedi l'avviso in fondo.

**Di default gira in modalità `paper` (simulazione):** usa 1000 USDT finti
e non manda mai ordini reali. Nessuna API key necessaria.

## Interfaccia Jarvis (consigliata, niente programmazione)

1. Scarica **JarvisTradingBot-Setup.exe** dalla pagina
   [Releases](https://github.com/ildodoo05/jarvis-trading-bot/releases)
   di GitHub e avvialo: installa il programma (icona sul Desktop,
   nessuna chiave API richiesta).
   In alternativa usa l'eseguibile portatile `JarvisTradingBot.exe`
   senza installare nulla.
2. Apri **Jarvis Trading Bot** dal Desktop o dal menu Start.
3. Premi **▶ AVVIA PAPER**: il pannello mostrerà in tempo reale prezzo,
   medie mobili SMA 9/21 (candele 15m), segnale, saldo finto (1000 USDT), profitto/perdita
   e operazioni. I prezzi sono veri (Binance), gli ordini sono simulati:
   **nessun ordine reale parte mai da questa interfaccia**.
   A schermo vedrai sempre, in parole semplici:
   - **COSA STA PENSANDO JARVIS**: perché compra o aspetta, con i numeri;
   - **PROSSIMO TRADE PIÙ PROBABILE**: nome (BTC/USDT), azione secondo le
     regole, prezzo, importo, quantità stimata, stop loss e take profit
     (è uno scenario basato sulle regole, non una previsione del mercato);
   - **GRAFICO** con prezzo e le due medie mobili;
   - quando avviene un trade: **banner colorato a tutto schermo** per
     30 secondi, riga evidenziata nel registro, suono e campo
     "ULTIMO TRADE" aggiornato.
4. **■ FERMA** ferma il bot; **BACKTEST 6 MESI** prova la strategia
   sugli ultimi 6 mesi; **APRI trades.csv** mostra il registro operazioni.
5. I file creati dall'app (operazioni, log, configurazione) stanno
   nella cartella di installazione:
   `%LOCALAPPDATA%\JarvisTradingBot` (trades.csv, bot.log, config.yaml).

Per rigenerare exe/installer dal codice: esegui in PowerShell
`.\build_windows.ps1` (serve Inno Setup 6 per il setup finale).

## Installazione da codice (una volta sola, PowerShell)

```powershell
cd C:\Users\ildod\bot-trading
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Se PowerShell blocca l'attivazione con un errore di policy, esegui prima
questo comando (vale solo per quella finestra) e riprova:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

## Avviare il paper trading (simulazione, soldi finti)

```powershell
cd C:\Users\ildod\bot-trading
.\.venv\Scripts\Activate.ps1
python bot.py
```

Si ferma con `Ctrl+C`. Ogni operazione finisce in `trades.csv`,
gli errori in `bot.log`. In alternativa all'interfaccia grafica,
la stessa simulazione si avvia con `python jarvis_gui.py`.

## Lanciare il backtest (prova sui dati storici, ultimi 6 mesi)

```powershell
cd C:\Users\ildod\bot-trading
.\.venv\Scripts\Activate.ps1
python backtest.py
```

Mostra capitale finale, profitto/perdita, numero di operazioni e
percentuale di operazioni vincenti. Dettaglio in `backtest_trades.csv`.

## File del progetto

| File | A cosa serve |
|---|---|
| `config.yaml` | Modalità (`paper`/`live`) e tutti i parametri |
| `bot.py` | Il bot in tempo reale |
| `jarvis_gui.py` | Interfaccia grafica stile Jarvis (consigliata) |
| `installer.iss` / `build_windows.ps1` | Creazione di installer ed eseguibile |
| `strategy.py` | Calcolo SMA e segnali di incrocio |
| `backtest.py` | Prova la strategia sugli ultimi 6 mesi |
| `trades.csv` | Registro delle operazioni del bot |
| `bot.log` | Errori e messaggi registrati |
| `.env` | Chiavi API (solo per il `live`; mai nel codice) |

## Modalità live (soldi veri) — DISATTIVATA di default

Per attivarla servono tutte queste cose, e solo se sai cosa stai facendo:

1. In `config.yaml` cambi `mode: "paper"` in `mode: "live"`.
2. Inserisci le chiavi API nel file `.env` (vedi `.env.example`).
   Le chiavi devono avere solo lettura + trading, **mai prelievo**.
3. A ogni avvio il bot chiede di scrivere `SI` per confermare.

## Gestione del rischio già incorporata

- Stop loss −2% e take profit +4% per ogni operazione
- Massimo una posizione aperta alla volta
- Massimo 10% del capitale per operazione
- Blocco automatico se la perdita giornaliera supera il 5%

Attenzione: stop loss e take profit sono controllati dal bot mentre è
in esecuzione (non sono ordini piazzati sull'exchange). Se chiudi il bot,
non vengono più controllati. I risultati passati non garantiscono
guadagni futuri: il trading di criptovalute comporta rischio di perdita del capitale.
