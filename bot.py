# ============================================================
# bot.py - Bot di trading di criptovalute (per Windows)
#
# DUE MODALITÀ (si sceglie nel file config.yaml, campo "mode"):
#   - "paper" (default): usa dati REALI e pubblici di Binance,
#     ma simula gli ordini con un portafoglio finto da 1000 USDT.
#     In questa modalità NON parte mai nessun ordine reale.
#   - "live": manda ordini veri. Si attiva SOLO se:
#       1. hai scritto mode: "live" in config.yaml
#       2. hai inserito le chiavi API nel file .env
#       3. scrivi "SI" alla conferma che appare a ogni avvio
#
# REGOLE DI RISCHIO (sempre attive, in entrambe le modalità):
#   - stop loss e take profit per ogni operazione
#   - massimo UNA posizione aperta alla volta
#   - massimo 10% del capitale per operazione
#   - blocco automatico se la perdita giornaliera supera il 5%
#
# Ogni operazione viene salvata in trades.csv.
# Gli errori vengono scritti in bot.log e il bot non si blocca.
#
# SICUREZZA: le chiavi stanno solo in .env, mai nel codice.
# Le chiavi NON devono avere il permesso di "prelievo" (withdrawal):
# al bot servono solo lettura e trading.
# ============================================================

import csv
import logging
import os
import sys
import time
from datetime import datetime, date

import ccxt
import yaml
from dotenv import load_dotenv

from strategy import valuta_segnale

# ------------------------------------------------------------
# Lettura configurazione e log
# ------------------------------------------------------------

# Cartella del progetto. Quando il programma è un eseguibile (.exe
# creato con PyInstaller) i file stanno accanto all'eseguibile;
# quando gira come script Python stanno accanto a questo file.
if getattr(sys, "frozen", False):
    CARTELLA = os.path.dirname(sys.executable)
else:
    CARTELLA = os.path.dirname(os.path.abspath(__file__))

# Valori di riserva: usati solo se config.yaml manca (es. .exe spostato
# da solo). Sono gli stessi valori scritti nel file config.yaml.
CONFIG_DEFAULT = {
    "mode": "paper",
    "exchange": "binance",
    "symbol": "BTC/USDT",
    "timeframe": "15m",
    "sma_fast": 9,
    "sma_slow": 21,
    "initial_balance_usdt": 1000,
    "max_position_pct": 10,
    "max_daily_loss_pct": 5,
    "stop_loss_pct": 2,
    "take_profit_pct": 4,
    "loop_seconds": 30,
    "ohlcv_limit": 100,
}


def carica_config():
    """Legge config.yaml e restituisce un dizionario con i parametri.
    Se il file non esiste usa i valori di riserva (modalità paper)."""
    percorso = os.path.join(CARTELLA, "config.yaml")
    if not os.path.exists(percorso):
        return dict(CONFIG_DEFAULT)
    with open(percorso, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    # Completa eventuali parametri mancanti coi valori di riserva
    for chiave, valore in CONFIG_DEFAULT.items():
        config.setdefault(chiave, valore)
    return config


# Scriviamo gli errori anche su file bot.log, così resta una traccia
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.StreamHandler(),  # a schermo
        logging.FileHandler(os.path.join(CARTELLA, "bot.log"), encoding="utf-8"),
    ],
)
log = logging.getLogger("bot")

# File dove registriamo ogni operazione
FILE_TRADES = os.path.join(CARTELLA, "trades.csv")
COLONNE_TRADES = [
    "data_ora", "modalita", "simbolo", "azione", "prezzo",
    "quantita", "prezzo_ingresso", "stop_loss", "take_profit",
    "motivo", "profitto_perdita_usdt", "esito",
]


def salva_operazione(riga):
    """Aggiunge una riga a trades.csv (crea l'intestazione se è nuovo)."""
    nuovo = not os.path.exists(FILE_TRADES)
    with open(FILE_TRADES, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLONNE_TRADES)
        if nuovo:
            writer.writeheader()
        writer.writerow(riga)


# ------------------------------------------------------------
# Il portafoglio (usato identico in paper e in live)
# ------------------------------------------------------------

class Portafoglio:
    """Tiene i conti: soldi in cassa, posizione aperta, statistiche."""

    def __init__(self, capitale_iniziale):
        self.cassa = float(capitale_iniziale)   # USDT disponibili (nel live: riferimento interno)
        self.iniziale = float(capitale_iniziale)
        self.quantita = 0.0                      # BTC in posizione (0 = nessuna posizione)
        self.prezzo_ingresso = None
        self.stop_loss = None
        self.take_profit = None
        self.data_ingresso = None
        self.operazioni_chiuse = 0
        self.operazioni_vincenti = 0
        self.profitto_totale = 0.0               # somma dei profitti/perdite realizzati
        # Valore del portafoglio all'inizio della giornata (per il blocco giornaliero)
        self.valore_inizio_giornata = float(capitale_iniziale)
        self.giorno = date.today()

    def valore_totale(self, prezzo_attuale):
        """Valore totale: cassa + valore della posizione al prezzo attuale."""
        return self.cassa + self.quantita * prezzo_attuale

    def aggiorna_giorno(self, prezzo_attuale):
        """Se è cambiato il giorno, resetta il controllo perdita giornaliera."""
        oggi = date.today()
        if oggi != self.giorno:
            self.giorno = oggi
            self.valore_inizio_giornata = self.valore_totale(prezzo_attuale)
            log.info("Nuova giornata: controllo perdita giornaliera azzerato.")

    def perdita_giornaliera_pct(self, prezzo_attuale):
        """Percentuale di perdita rispetto all'inizio giornata (0 se in guadagno)."""
        if self.valore_inizio_giornata <= 0:
            return 0.0
        variazione = (self.valore_totale(prezzo_attuale) - self.valore_inizio_giornata) \
            / self.valore_inizio_giornata * 100
        return min(0.0, variazione)  # solo le perdite contano, come numero negativo


def stampa_riepilogo(portafoglio, prezzo_attuale, modalita):
    """Stampa a schermo in modo chiaro la situazione del portafoglio."""
    valore = portafoglio.valore_totale(prezzo_attuale)
    pnl = portafoglio.profitto_totale
    n = portafoglio.operazioni_chiuse
    pct_vinte = (portafoglio.operazioni_vincenti / n * 100) if n > 0 else 0.0
    print("\n" + "=" * 55)
    print(f"RIEPILOGO ({modalita.upper()})")
    print(f"  Saldo totale:        {valore:,.2f} USDT")
    print(f"  Profitto/perdita:    {pnl:+,.2f} USDT")
    print(f"  Operazioni chiuse:   {n}")
    print(f"  Operazioni vincenti: {portafoglio.operazioni_vincenti} ({pct_vinte:.1f}%)")
    if portafoglio.quantita > 0:
        print(f"  Posizione aperta:    {portafoglio.quantita:.6f} BTC "
              f"@ {portafoglio.prezzo_ingresso:,.2f} USDT "
              f"(SL {portafoglio.stop_loss:,.2f} | TP {portafoglio.take_profit:,.2f})")
    else:
        print("  Posizione aperta:    nessuna")
    print("=" * 55 + "\n")


# ------------------------------------------------------------
# Connessione all'exchange
# ------------------------------------------------------------

def crea_exchange(config, modalita):
    """Crea il collegamento a Binance.

    In paper NON servono chiavi. In live le chiavi vengono lette
    SOLO dal file .env (mai scritte nel codice).
    """
    load_dotenv(os.path.join(CARTELLA, ".env"))

    if modalita == "live":
        api_key = os.getenv("BINANCE_API_KEY", "").strip()
        api_secret = os.getenv("BINANCE_API_SECRET", "").strip()
        if not api_key or not api_secret:
            raise SystemExit(
                "ERRORE: modalità live ma mancano le chiavi.\n"
                "Inseriscile nel file .env (vedi .env.example).\n"
                "Le chiavi NON devono avere il permesso di prelievo (withdrawal)."
            )
        exchange = ccxt.binance({
            "apiKey": api_key,
            "secret": api_secret,
            "enableRateLimit": True,
        })
    else:
        # Paper: nessuna chiave, solo dati pubblici di mercato
        exchange = ccxt.binance({"enableRateLimit": True})

    return exchange


def conferma_live():
    """In modalità live chiede una conferma esplicita a ogni avvio.

    È una protezione in più: anche se mode è "live" per errore,
    il bot non parte finché qualcuno non scrive SI.
    """
    print("\n" + "!" * 55)
    print("ATTENZIONE: modalità LIVE attiva!")
    print("Il bot userà soldi VERI tramite le tue chiavi API.")
    print("Verifica che le chiavi NON abbiano il permesso di prelievo.")
    print("!" * 55)
    risposta = input('Scrivi SI per continuare, qualsiasi altra cosa per annullare: ')
    if risposta.strip().upper() != "SI":
        raise SystemExit("Avvio annullato dall'utente. Nessun ordine verrà inviato.")


# ------------------------------------------------------------
# Acquisto e vendita (paper = simula, live = ordine vero)
# ------------------------------------------------------------

def compra(portafoglio, exchange, config, modalita, prezzo, motivo):
    """Apre una posizione. In paper muove solo i numeri finti, in live
    manda un ordine vero. Rispetta sempre il tetto del 10% del capitale."""
    if portafoglio.quantita > 0:
        return False  # una sola posizione alla volta

    # Quanto possiamo spendere: il 10% del valore totale del portafoglio
    valore = portafoglio.valore_totale(prezzo)
    budget = valore * config["max_position_pct"] / 100
    quantita = budget / prezzo
    if quantita <= 0:
        return False

    # In live la quantità deve rispettare i minimi dell'exchange:
    # li chiediamo a Binance invece di indovinarli.
    mercato = exchange.market(config["symbol"])
    quantita = float(exchange.amount_to_precision(config["symbol"], quantita))
    min_qty = (mercato.get("limits") or {}).get("amount", {}).get("min") or 0
    if quantita < min_qty:
        log.warning(f"Quantità calcolata {quantita} sotto il minimo {min_qty}: acquisto saltato.")
        return False

    prezzo_effettivo = prezzo
    if modalita == "live":
        try:
            ordine = exchange.create_market_buy_order(config["symbol"], quantita)
            # Se Binance ci dice il prezzo medio reale, lo usiamo
            prezzo_effettivo = float(ordine.get("average") or prezzo)
            spesa = float(ordine.get("cost") or (quantita * prezzo_effettivo))
            log.info(f"Ordine BUY live inviato: {quantita} @ ~{prezzo_effettivo:,.2f}")
        except Exception as e:
            log.error(f"Errore invio ordine BUY live: {e}")
            return False
    else:
        spesa = quantita * prezzo_effettivo

    if spesa > portafoglio.cassa:
        log.warning("Cassa insufficiente per l'acquisto calcolato: acquisto saltato.")
        return False

    # Aggiorna il portafoglio
    portafoglio.cassa -= spesa
    portafoglio.quantita = quantita
    portafoglio.prezzo_ingresso = prezzo_effettivo
    portafoglio.stop_loss = prezzo_effettivo * (1 - config["stop_loss_pct"] / 100)
    portafoglio.take_profit = prezzo_effettivo * (1 + config["take_profit_pct"] / 100)
    portafoglio.data_ingresso = datetime.now()

    salva_operazione({
        "data_ora": datetime.now().isoformat(timespec="seconds"),
        "modalita": modalita,
        "simbolo": config["symbol"],
        "azione": "BUY",
        "prezzo": round(prezzo_effettivo, 2),
        "quantita": quantita,
        "prezzo_ingresso": round(prezzo_effettivo, 2),
        "stop_loss": round(portafoglio.stop_loss, 2),
        "take_profit": round(portafoglio.take_profit, 2),
        "motivo": motivo,
        "profitto_perdita_usdt": "",
        "esito": "APERTA",
    })
    log.info(f"BUY {quantita} {config['symbol']} @ {prezzo_effettivo:,.2f} "
             f"(SL {portafoglio.stop_loss:,.2f} | TP {portafoglio.take_profit:,.2f}) - {motivo}")
    return True


def vendi(portafoglio, exchange, config, modalita, prezzo, motivo):
    """Chiude la posizione aperta (segnale, stop loss o take profit)."""
    if portafoglio.quantita <= 0:
        return False

    quantita = portafoglio.quantita
    prezzo_effettivo = prezzo

    if modalita == "live":
        try:
            ordine = exchange.create_market_sell_order(config["symbol"], quantita)
            prezzo_effettivo = float(ordine.get("average") or prezzo)
            ricavo = float(ordine.get("cost") or (quantita * prezzo_effettivo))
            log.info(f"Ordine SELL live inviato: {quantita} @ ~{prezzo_effettivo:,.2f}")
        except Exception as e:
            log.error(f"Errore invio ordine SELL live: {e}")
            return False
    else:
        ricavo = quantita * prezzo_effettivo

    # Conti dell'operazione appena chiusa
    pnl = (prezzo_effettivo - portafoglio.prezzo_ingresso) * quantita
    esito = "VINCE" if pnl > 0 else ("PERDE" if pnl < 0 else "PAREGGIO")

    salva_operazione({
        "data_ora": datetime.now().isoformat(timespec="seconds"),
        "modalita": modalita,
        "simbolo": config["symbol"],
        "azione": "SELL",
        "prezzo": round(prezzo_effettivo, 2),
        "quantita": quantita,
        "prezzo_ingresso": round(portafoglio.prezzo_ingresso, 2),
        "stop_loss": round(portafoglio.stop_loss, 2),
        "take_profit": round(portafoglio.take_profit, 2),
        "motivo": motivo,
        "profitto_perdita_usdt": round(pnl, 2),
        "esito": esito,
    })

    portafoglio.cassa += ricavo
    portafoglio.profitto_totale += pnl
    portafoglio.operazioni_chiuse += 1
    if pnl > 0:
        portafoglio.operazioni_vincenti += 1
    log.info(f"SELL {quantita} @ {prezzo_effettivo:,.2f} | PnL {pnl:+,.2f} USDT ({esito}) - {motivo}")

    # Posizione chiusa: azzeriamo tutto
    portafoglio.quantita = 0.0
    portafoglio.prezzo_ingresso = None
    portafoglio.stop_loss = None
    portafoglio.take_profit = None
    return True


# ------------------------------------------------------------
# Un singolo giro di controllo del bot
# ------------------------------------------------------------

def ciclo(portafoglio, exchange, config, modalita):
    """Scarica le candele, controlla stop loss / take profit / segnali.

    Restituisce True per continuare, False se il bot deve fermarsi
    (blocco perdita giornaliera).
    """
    candele = exchange.fetch_ohlcv(
        config["symbol"], config["timeframe"], limit=config["ohlcv_limit"]
    )
    if len(candele) < config["sma_slow"] + 2:
        log.warning("Dati insufficienti per ora, riprovo al prossimo giro.")
        return True

    # Prezzo attuale: chiusura dell'ultima candela (quella in formazione)
    prezzo = float(candele[-1][4])
    portafoglio.aggiorna_giorno(prezzo)

    # --- Blocco di sicurezza: perdita giornaliera oltre il limite ---
    perdita = portafoglio.perdita_giornaliera_pct(prezzo)
    if perdita <= -float(config["max_daily_loss_pct"]):
        log.error(f"BLOCCO PERDITA GIORNALIERA: {perdita:.2f}% ha superato il limite "
                  f"del {config['max_daily_loss_pct']}%. Bot fermato.")
        print(f"\nBLOCCO DI SICUREZZA: perdita giornaliera {perdita:.2f}% "
              f"oltre il limite del {config['max_daily_loss_pct']}%.")
        print("Il bot si ferma. Le posizioni restano quelle che sono; "
              "ricontrolla tu la situazione sull'exchange.")
        return False

    # --- Stop loss / take profit (controllati a ogni giro) ---
    # Nota: sono controlli del bot, non ordini piazzati sull'exchange.
    # Funzionano solo mentre il bot è in esecuzione.
    if portafoglio.quantita > 0:
        if prezzo <= portafoglio.stop_loss:
            vendi(portafoglio, exchange, config, modalita, prezzo, "stop_loss")
            return True
        if prezzo >= portafoglio.take_profit:
            vendi(portafoglio, exchange, config, modalita, prezzo, "take_profit")
            return True

    # --- Segnale di incrocio sulle candele CHIUSE (scartiamo l'ultima) ---
    chiusure_chiuse = [float(c[4]) for c in candele[:-1]]
    segnale = valuta_segnale(chiusure_chiuse, config["sma_fast"], config["sma_slow"])

    if segnale == "BUY" and portafoglio.quantita == 0:
        compra(portafoglio, exchange, config, modalita, prezzo, "incrocio_medie_mobili")
    elif segnale == "SELL" and portafoglio.quantita > 0:
        vendi(portafoglio, exchange, config, modalita, prezzo, "incrocio_medie_mobili")

    log.info(f"Prezzo {config['symbol']}: {prezzo:,.2f} USDT | "
             f"Saldo: {portafoglio.valore_totale(prezzo):,.2f} USDT | "
             f"Posizione: {'aperta' if portafoglio.quantita > 0 else 'nessuna'}")
    return True


# ------------------------------------------------------------
# Programma principale
# ------------------------------------------------------------

def main():
    config = carica_config()
    modalita = str(config.get("mode", "paper")).lower().strip()
    if modalita not in ("paper", "live"):
        raise SystemExit(f"ERRORE: mode '{modalita}' non valido in config.yaml. "
                         "Usa \"paper\" oppure \"live\".")

    if modalita == "live":
        conferma_live()  # chiede SI a ogni avvio, prima di tutto

    exchange = crea_exchange(config, modalita)
    portafoglio = Portafoglio(config["initial_balance_usdt"])

    print("\n" + "=" * 55)
    print("BOT DI TRADING - avvio")
    print(f"  Modalità:  {modalita.upper()}" +
          ("  (SOLO SIMULAZIONE, nessun ordine reale partirà)" if modalita == "paper" else "  (ORDINI REALI)"))
    print(f"  Mercato:   {config['symbol']} - candele {config['timeframe']}")
    print(f"  Strategia: SMA {config['sma_fast']}/{config['sma_slow']}")
    print(f"  Capitale:  {config['initial_balance_usdt']} USDT | "
          f"max {config['max_position_pct']}% per operazione | "
          f"max una posizione alla volta")
    print(f"  Stop loss {config['stop_loss_pct']}% | Take profit {config['take_profit_pct']}% | "
          f"blocco perdita giornaliera {config['max_daily_loss_pct']}%")
    print("  Premi Ctrl+C per fermare il bot in modo sicuro.")
    print("=" * 55)

    ultimo_prezzo = None
    try:
        while True:
            try:
                continua = ciclo(portafoglio, exchange, config, modalita)
                if not continua:
                    break  # blocco perdita giornaliera
            except (ccxt.NetworkError, ccxt.ExchangeError) as e:
                # Connessione persa o errore API: niente panico, riproviamo
                log.error(f"Errore di rete/API (bot NON si ferma, riprovo): {e}")
            except Exception as e:
                log.error(f"Errore imprevisto nel ciclo (bot NON si ferma, riprovo): {e}")

            # Ultimo prezzo noto, per il riepilogo finale
            try:
                ticker = exchange.fetch_ticker(config["symbol"])
                ultimo_prezzo = float(ticker["last"])
            except Exception:
                pass

            time.sleep(config["loop_seconds"])

    except KeyboardInterrupt:
        print("\nFermato dall'utente (Ctrl+C).")

    # Riepilogo finale
    prezzo_finale = ultimo_prezzo or 0.0
    stampa_riepilogo(portafoglio, prezzo_finale, modalita)
    print("Operazioni registrate nel file trades.csv, errori nel file bot.log.")
    print("Arrivederci.")


if __name__ == "__main__":
    main()
