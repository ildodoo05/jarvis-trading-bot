# ============================================================
# backtest.py - Prova la strategia sui dati storici (ultimi 6 mesi)
#
# NON usa soldi veri e NON manda ordini: è solo una simulazione
# sul passato, per capire se la strategia avrebbe funzionato.
#
# Uso:  python backtest.py
#
# Applica le stesse regole del bot (stesso config.yaml):
#   - SMA veloci/lente da config.yaml su BTC/USDT (candele da 15 minuti)
#   - massimo 10% del capitale per operazione
#   - una sola posizione alla volta
#   - stop loss 2% e take profit 4%
# Le operazioni simulate vengono salvate in backtest_trades.csv.
#
# Nota onesta: il passato non garantisce il futuro. Un buon backtest
# non significa che la strategia farà soldi veri.
# ============================================================

import csv
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

import ccxt

from strategy import calcola_sma

# Come in bot.py: accanto all'eseguibile se "congelato" (.exe),
# altrimenti accanto a questo file.
if getattr(sys, "frozen", False):
    CARTELLA = os.path.dirname(sys.executable)
else:
    CARTELLA = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.FileHandler(os.path.join(CARTELLA, "bot.log"), encoding="utf-8")],
)


def carica_config():
    # Riusa la lettura di bot.py (stessi valori di riserva se manca il file)
    import bot
    return bot.carica_config()


def scarica_storico(exchange, simbolo, timeframe, mesi=6):
    """Scarica le candele degli ultimi `mesi` mesi, un pezzo alla volta
    (Binance restituisce al massimo 1000 candele per richiesta)."""
    ora = datetime.now(timezone.utc)
    inizio = ora - timedelta(days=30 * mesi)
    da = int(inizio.timestamp() * 1000)
    tutte = []
    while True:
        pezzo = exchange.fetch_ohlcv(simbolo, timeframe, since=da, limit=1000)
        if not pezzo:
            break
        tutte.extend(pezzo)
        da = pezzo[-1][0] + 1  # dal timestamp dell'ultima candela + 1
        if len(pezzo) < 1000:
            break
    return tutte


def main():
    config = carica_config()
    capitale = float(config["initial_balance_usdt"])
    cassa = capitale
    posizione = None  # dict con quantita, ingresso, stop_loss, take_profit

    operazioni = []   # lista delle operazioni chiuse (per le statistiche)
    dettagli = []     # righe da salvare nel CSV
    picco = capitale
    max_drawdown = 0.0

    print(f"Scarico i dati storici da Binance (ultimi 6 mesi, candele da {config['timeframe']})...")
    exchange = ccxt.binance({"enableRateLimit": True})
    candele = scarica_storico(exchange, config["symbol"], config["timeframe"], mesi=6)
    if len(candele) < config["sma_slow"] + 10:
        print("Dati insufficienti scaricati. Controlla la connessione e riprova.")
        return

    chiusure = [float(c[4]) for c in candele]
    sma_veloce = calcola_sma(chiusure, config["sma_fast"])
    sma_lenta = calcola_sma(chiusure, config["sma_slow"])

    def chiudi(prezzo, quando, motivo):
        """Chiude la posizione simulata e aggiorna i conti."""
        nonlocal cassa, posizione
        ricavo = posizione["quantita"] * prezzo
        pnl = (prezzo - posizione["ingresso"]) * posizione["quantita"]
        cassa += ricavo
        operazioni.append(pnl)
        dettagli.append({
            "data_ingresso": posizione["quando"],
            "data_uscita": quando,
            "prezzo_ingresso": round(posizione["ingresso"], 2),
            "prezzo_uscita": round(prezzo, 2),
            "quantita": posizione["quantita"],
            "motivo_uscita": motivo,
            "profitto_perdita_usdt": round(pnl, 2),
            "esito": "VINCE" if pnl > 0 else "PERDE",
        })
        posizione = None

    # Scorriamo candela per candela, come farebbe il bot in tempo reale
    for i, candela in enumerate(candele):
        _, apertura, massimo, minimo, chiusura, _ = candela
        quando = datetime.fromtimestamp(candela[0] / 1000).isoformat(timespec="seconds")
        prezzo = float(chiusura)

        # 1) Stop loss / take profit dentro questa candela.
        #    Se la candela tocca entrambi, vinciamo la prudenza: prima lo stop loss.
        if posizione:
            if minimo <= posizione["stop_loss"]:
                chiudi(posizione["stop_loss"], quando, "stop_loss")
            elif massimo >= posizione["take_profit"]:
                chiudi(posizione["take_profit"], quando, "take_profit")

        # 2) Segnali di incrocio alla chiusura della candela
        if i >= 1 and sma_veloce[i] is not None and sma_lenta[i] is not None \
                and sma_veloce[i - 1] is not None and sma_lenta[i - 1] is not None:

            incrocio_su = sma_veloce[i - 1] <= sma_lenta[i - 1] and sma_veloce[i] > sma_lenta[i]
            incrocio_giu = sma_veloce[i - 1] >= sma_lenta[i - 1] and sma_veloce[i] < sma_lenta[i]

            if incrocio_su and not posizione:
                budget = cassa * config["max_position_pct"] / 100
                quantita = budget / prezzo
                if quantita > 0:
                    cassa -= budget
                    posizione = {
                        "quantita": quantita,
                        "ingresso": prezzo,
                        "stop_loss": prezzo * (1 - config["stop_loss_pct"] / 100),
                        "take_profit": prezzo * (1 + config["take_profit_pct"] / 100),
                        "quando": quando,
                    }
            elif incrocio_giu and posizione:
                chiudi(prezzo, quando, "incrocio_sma_20_50")

        # Curva del capitale: per calcolare la massima perdita dai picchi (drawdown)
        valore = cassa + (posizione["quantita"] * prezzo if posizione else 0)
        picco = max(picco, valore)
        if picco > 0:
            max_drawdown = min(max_drawdown, (valore - picco) / picco * 100)

    # Se a fine periodo c'è ancora una posizione aperta, la chiudiamo all'ultimo prezzo
    if posizione:
        ultimo_prezzo = float(candele[-1][4])
        quando = datetime.fromtimestamp(candele[-1][0] / 1000).isoformat(timespec="seconds")
        chiudi(ultimo_prezzo, quando, "fine_backtest")

    # Salva le operazioni simulate
    percorso_csv = os.path.join(CARTELLA, "backtest_trades.csv")
    if dettagli:
        with open(percorso_csv, "w", newline="", encoding="utf-8") as f:
            campi = list(dettagli[0].keys())
            writer = csv.DictWriter(f, fieldnames=campi)
            writer.writeheader()
            writer.writerows(dettagli)

    # ---- Risultati ----
    finale = cassa
    n = len(operazioni)
    vincenti = sum(1 for p in operazioni if p > 0)
    print("\n" + "=" * 55)
    print(f"BACKTEST: {config['symbol']} - ultimi 6 mesi - candele {config['timeframe']}")
    print(f"  Capitale iniziale:  {capitale:,.2f} USDT")
    print(f"  Capitale finale:    {finale:,.2f} USDT")
    print(f"  Profitto/perdita:   {finale - capitale:+,.2f} USDT "
          f"({(finale - capitale) / capitale * 100:+.2f}%)")
    print(f"  Operazioni chiuse:  {n}")
    print(f"  Operazioni vincenti: {vincenti} ({vincenti / n * 100:.1f}%)" if n else "  Operazioni vincenti: 0")
    print(f"  Max drawdown:       {max_drawdown:.2f}% (peggior caduta dai massimi)")
    ultima = candele[-1]
    print(f"  Periodo esaminato:  {datetime.fromtimestamp(candele[0][0] / 1000):%d/%m/%Y} -> "
          f"{datetime.fromtimestamp(ultima[0] / 1000):%d/%m/%Y} ({len(candele)} candele)")
    print("=" * 55)
    print("Dettaglio operazioni salvato in backtest_trades.csv")
    print("Ricorda: i risultati passati NON garantiscono guadagni futuri.")


if __name__ == "__main__":
    main()
