# NOTE di progetto — Bot di trading criptovalute

 Ultimo aggiornamento: 17/12/2026 (interfaccia Jarvis, exe, installer, GitHub)

## Cosa è stato fatto finora

- Creato il progetto completo in `C:\Users\ildod\bot-trading`, senza codice
  preesistente (cartella vuota all'avvio).
- `config.yaml`: parametri centralizzati — modalità, mercato, strategia,
  capitale paper, regole di rischio.
- `strategy.py`: calcolo SMA e rilevamento incroci su candele chiuse
  (nessun effetto collaterale, riusato da bot e backtest).
- `bot.py`: bot in tempo reale con due modalità:
  - `paper` (default): dati pubblici reali Binance via ccxt, portafoglio
    finto da 1000 USDT, nessun ordine reale possibile (nel codice il
    percorso paper non chiama mai funzioni di invio ordini).
  - `live`: ordini reali via API key da `.env`, codice presente ma
    disattivato. Richiede `mode: live` + chiavi in `.env` + conferma "SI"
    scritta a ogni avvio prima di qualsiasi connessione autenticata.
- Entrambe le modalità condividono la stessa gestione del rischio.
- `backtest.py`: prova sugli ultimi 6 mesi di candele orarie scaricate da
  Binance (paginazione da 1000 candele), stessi parametri del bot,
  stop loss/take profit valutati su min/max della singola candela
  (in caso di entrambi toccati nella stessa candela, vince lo stop loss
  per prudenza), risultati a schermo + `backtest_trades.csv`.
- Registro operazioni `trades.csv` (data, prezzo, quantità, ingresso,
  SL/TP, motivo, PnL, esito) e riepilogo a schermo (saldo, P/L totale,
  n. operazioni, % vincenti).
- Log errori in `bot.log`; il ciclo principale cattura errori di rete/API
  e imprevisti senza crashare e riprova al giro successivo.
- `.env.example` con istruzioni di sicurezza e `.env` vuoto; chiavi mai
  nel codice. `.gitignore` per escludere `.env`, venv, log e CSV.
- `README.md` con installazione, avvio paper e backtest.
- Nessuna dipendenza da pandas: SMA calcolate in Python puro, solo
  `ccxt`, `PyYAML`, `python-dotenv` (`requirements.txt`).
- Verifiche eseguite il 15/12/2026: sintassi di tutti i file OK;
  test della strategia su dati sintetici (un incrocio in su = un solo
  BUY, un incrocio in giù = un solo SELL, nessun segnale ripetuto);
  test paper di acquisto/vendita con exchange finto (tetto 10%
  rispettato, una sola posizione, PnL e CSV corretti, blocco
  giornaliero oltre il 5% rilevato); un ciclo paper reale su Binance
  senza chiavi API riuscito.
- Backtest reale eseguito (18/06/2026 → 15/12/2026, 4320 candele orarie):
  capitale finale 998,82 USDT, P/L −1,18 USDT (−0,12%), 53 operazioni,
  17 vincenti (32,1%), max drawdown −1,61%. Dettaglio in
  `backtest_trades.csv`. Lettura onesta: sugli ultimi 6 mesi la
  strategia SMA 20/50 è rimasta essenzialmente ferma (leggermente
  negativa): va usata in paper per imparare, non come promessa di guadagno.
- Ambiente già pronto su questa macchina: creato `.venv` e installati
  i pacchetti da `requirements.txt`; i comandi di installazione
  restano validi e innocui se ripetuti.
- Prova dal vivo del 15/12/2026: avviato `bot.py` vero in paper per
  circa 3 minuti (16:11:38–16:13:39). Tre controlli a ~60 secondi,
  prezzi BTC reali Binance (44.792,98 → 44.732,01 → 44.742,74 USDT),
  saldo sempre 1.000,00 USDT, nessuna posizione aperta. Nessuna
  operazione: SMA20 (45.324,42) è sotto la SMA50 (46.556,73) e non
  c'è stato alcun incrocio nuovo, quindi il bot correttamente non
  ha comprato (per questo `trades.csv` non è stato ancora creato:
  viene creato alla prima operazione). Fermata remota di prova
  diversa da Ctrl+C in console: in uso reale Ctrl+C stampa il
  riepilogo finale come previsto.
- Test lungo dal vivo del 15/12/2026: `bot.py` in paper lasciato
  girare 55 minuti in background (16:17:02–17:11:35), attraversando
  la chiusura della candela oraria delle 17:00. Esito: 54 controlli
  completati, prezzo BTC reale da 44.778,60 a 45.001,79 USDT,
  saldo sempre 1.000,00 USDT, zero errori/warning nel log,
  nessuna posizione aperta e nessuna operazione eseguita
  (`trades.csv` mai creato). A fine prova SMA20 45.237,15 ancora
  sotto SMA50 46.500,31: nessun incrocio, quindi il bot non ha
  comprato — comportamento corretto, non un guasto. Lunghe attese
  senza operazioni sono normali per segnali su candele orarie.
- Interfaccia grafica `jarvis_gui.py` stile J.A.R.V.I.S.: pannelli
  scuri/ciano, reattore centrale animato, prezzo/SMA/segnale live,
  portafoglio paper, pulsanti AVVIA PAPER / FERMA / BACKTEST /
  apri trades.csv, registro messaggi. Solo paper: forza
  `mode: paper` e non usa mai chiavi API. Riusa `bot.ciclo` in un
  thread: stesse regole di rischio della versione da terminale.
- `bot.py`/`backtest.py` adattati agli eseguibili: la cartella dei
  file è accanto all'.exe quando "congelato" con PyInstaller,
  con valori di riserva in CONFIG_DEFAULT se config.yaml manca.
- Eseguibile `JarvisTradingBot.exe` (PyInstaller onefile+windowed,
  ~23 MB) verificato da cartella pulita con solo exe+config.
- Installer Inno Setup (`installer.iss`, ~25 MB): installazione
  per-utente senza admin in %LOCALAPPDATA%\JarvisTradingBot,
  scorciatoie Desktop/Menu, config.yaml con onlyifdoesntexist,
  nessun .env/chiavi inclusi. Installazione silenziosa di prova
  riuscita e app installata avviata OK su questa macchina.
- Script `build_windows.ps1` per rigenerare exe+installer.
- Repository GitHub pubblico creato e codice caricato:
  https://github.com/ildodoo05/jarvis-trading-bot
  Release v1.0.0 con JarvisTradingBot.exe e
  JarvisTradingBot-Setup.exe allegati:
  https://github.com/ildodoo05/jarvis-trading-bot/releases/tag/v1.0.0
  Nel repo NON ci sono: .env, .venv, log, trades.csv, dist/build
  (esclusi via .gitignore; binari solo nelle Release).
- Interfaccia aggiornata (v1.1.0, 17/12/2026) su richiesta dell'utente:
  - Pannello "COSA STA PENSANDO JARVIS": spiega in italiano semplice
    perché compra o aspetta (valori SMA, distanza %, direzione
    dell'incrocio, stima indicativa delle ore all'incrocio se il
    ritmo continua, forza dell'avvicinamento).
  - Pannello "PROSSIMO TRADE PIÙ PROBABILE (secondo le regole)":
    nome BTC/USDT, azione secondo le regole, prezzo, importo (10%),
    quantità stimata, stop loss, take profit e rischio max in USDT.
    Presentato come scenario da regole, non come previsione.
    Con posizione aperta mostra la vendita probabile e i livelli SL/TP.
  - Grafico in tempo reale: prezzo (ciano), SMA veloce (ambra),
    SMA lenta (verde), ultime 100 candele orarie, scala prezzi.
  - Trade ben visibili: banner colorato a tutto schermo per 30s
    (verde acquisto/profitto, rosso vendita in perdita), riga
    evidenziata nel registro, suono breve, campo ULTIMO TRADE.
    Rilevamento verificato con acquisto/vendita simulati in test.
  - Layout compattato per stare in finestra intera (zoomed):
    corretto un pannello registro tagliato fuori dallo schermo,
    verificato con screenshot a 1920x1080.
  - Release v1.1.0 con exe e installer aggiornati:
    https://github.com/ildodoo05/jarvis-trading-bot/releases/tag/v1.1.0
- Modalità frequente (v1.2.0, 17/12/2026) su richiesta dell'utente
  ("molti più trade, molto più spesso"): confrontate con backtest
  di 6 mesi (con commissioni stimate 0,1% a lato) più varianti:
  1h 20/50 = 54 trade, -1,1%; 15m 20/50 = 200 trade, -3,1%;
  15m 9/21 = 490 trade, -10,6%; 5m 9/21 = 1.451 trade, -26,2%;
  1m 9/21 = 7.182 trade, -77,2%. Scelta: candele 15m, SMA 9/21,
  SL 2% / TP 4% (invariati), controlli ogni 30s. Backtest ufficiale
  (senza commissioni, come nel programma): -1,32%, 490 operazioni,
  33,9% vincenti. AVVISO: con commissioni reali Binance spot il
  risultato peggiora di circa 9-10 punti (le commissioni su
  ~490 operazioni pesano più del segnale): è una modalità da
  simulazione/osservazione, assolutamente da non usare in live
  così com'è. Per tornare alla versione tranquilla basta rimettere
  in config.yaml: timeframe "1h", sma_fast 20, sma_slow 50,
  loop_seconds 60 e reinstallare/aggiornare il config.
  Il config installato NON viene sovrascritto dall'installer
  (onlyifdoesntexist): per aggiornare un'installazione esistente
  va cancellato prima %LOCALAPPDATA%\JarvisTradingBot\config.yaml.
  Release v1.2.0:
  https://github.com/ildodoo05/jarvis-trading-bot/releases/tag/v1.2.0

## Cosa resta da fare

- Backtest reale già eseguito il 15/12/2026 (risultati sopra, sezione
  "Cosa è stato fatto finora"): da ripetere dopo ogni cambio di
  parametri in `config.yaml` prima di fidarsi di una modifica.
- Far girare il bot in paper per un periodo e controllare `trades.csv`.
- Eventuale miglioramento futuro: stop loss/take profit anche come ordini
  sull'exchange (oggi sono controlli software del bot mentre è in
  esecuzione), notifiche, più strategie. Nessuna di queste è attiva ora.
- La modalità `live` resta disattivata finché l'utente non la attiva
  consapevolmente (config + `.env` + "SI" a ogni avvio).

## Come avviare il bot e il backtest

Uso consigliato (interfaccia Jarvis, anche senza installare Python):
scarica `JarvisTradingBot-Setup.exe` dalle Release GitHub
(https://github.com/ildodoo05/jarvis-trading-bot/releases/tag/v1.0.0),
installalo, apri "Jarvis Trading Bot" e premi ▶ AVVIA PAPER.
È solo simulazione: prezzi veri Binance, 1000 USDT finti, nessun
ordine reale e nessuna API key. File creati in
%LOCALAPPDATA%\JarvisTradingBot (trades.csv, bot.log, config.yaml).

Da terminale (alternativa):

Installazione (una volta sola, PowerShell):

```powershell
cd C:\Users\ildod\bot-trading
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

In caso di blocco da policy di esecuzione, prima:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Paper trading (simulazione, default):

```powershell
cd C:\Users\ildod\bot-trading
.\.venv\Scripts\Activate.ps1
python bot.py
```

Stop: `Ctrl+C`. Riepilogo finale a schermo, dettaglio in `trades.csv`,
errori in `bot.log`.

Backtest ultimi 6 mesi:

```powershell
cd C:\Users\ildod\bot-trading
.\.venv\Scripts\Activate.ps1
python backtest.py
```

## Decisioni prese e parametri scelti

- Modalità di default: `paper` con 1000 USDT finti, dati pubblici Binance,
  nessuna API key. Sicurezza per scelta: il live è opt-in esplicito e
  richiede conferma "SI" a ogni avvio.
- Strategia: incrocio SMA 20/50 su BTC/USDT, candele 1h (`sma_fast: 20`,
  `sma_slow: 50`, `timeframe: "1h"` in config.yaml). Segnali valutati solo
  su candele chiuse per evitare segnali "a metà candela" che cambiano idea.
- Rischio: stop loss 2%, take profit 4% (rapporto 1:2), max 10% del
  capitale per operazione (`max_position_pct: 10`), una sola posizione
  alla volta, blocco se perdita giornaliera > 5% (`max_daily_loss_pct: 5`)
  rispetto al valore a inizio giornata.
- Controllo ogni 60 secondi (`loop_seconds: 60`): sufficiente per candele
  orarie e gentile con i limiti dell'API.
- Dimensionamento live: quantità corretta con `amount_to_precision` e
  controllo del minimo richiesto dal mercato Binance, invece di valori
  fissi indovinati. Prezzo effettivo live preso dalla risposta
  dell'ordine (`average`/`cost`) quando disponibile.
- Commissioni exchange non modellate nel paper (scelta di semplicità;
  nel live il prezzo/costo reali dell'ordine vengono usati nei conti).
- Chiavi solo in `.env`; avvertenza esplicita a non dare mai il permesso
  di prelievo (withdrawal) alle chiavi.

## Problemi noti

- Stop loss e take profit sono controlli software: funzionano solo mentre
  il bot è in esecuzione. Se il PC si spegne o il bot viene chiuso, le
  posizioni non sono protette. Non sono ordini piazzati sull'exchange.
- In modalità live la posizione aperta è tenuta solo in memoria: se il
  bot viene riavviato, riparte senza posizione anche se sull'exchange
  ce n'è una. Da gestire a mano prima di un eventuale uso live.
- Il blocco per perdita giornaliera si ferma al riavvio del bot lo stesso
  giorno (il conteggio riparte dal valore iniziale configurato): è una
  protezione di comportamento, non un blocco inviolabile.
- Il backtest entra al prezzo di chiusura della candela del segnale
  (semplificazione dichiarata): i risultati sono indicativi, non
  una garanzia. Le commissioni non sono conteggiate nel backtest.
- Binance può non essere raggiungibile da alcuni Paesi/reti: in tal caso
  il bot registra l'errore in `bot.log` e continua a riprovare senza
  crashare, e il backtest segnala dati insufficienti.
