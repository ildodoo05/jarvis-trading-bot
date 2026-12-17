# ============================================================
# jarvis_gui.py - Interfaccia stile J.A.R.V.I.S. (Iron Man)
#
# Pannello di controllo scuro con accenti ciano e reattore animato:
#   - prezzo BTC/USDT e medie mobili in tempo reale (dati Binance)
#   - portafoglio paper: saldo, profitto/perdita, operazioni, % vincenti
#   - pulsanti: AVVIA PAPER, FERMA, BACKTEST, apri trades.csv
#   - registro messaggi in basso
#
# SICUREZZA: questa interfaccia fa SOLO paper trading (simulazione).
# Non esiste nessun pulsante "live" e non vengono mai usate chiavi API:
# anche se in config.yaml fosse scritto mode: "live", qui si forza paper.
#
# Il bot vero resta bot.py: questa finestra lo comanda in un thread
# separato usando le sue stesse funzioni (stesse regole di rischio).
# ============================================================

import logging
import math
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox

import bot
from strategy import calcola_sma, valuta_segnale

# --- Colori stile Jarvis ---
SFONDO = "#020610"        # nero-blu profondissimo
PANNELLO = "#06121f"      # pannelli
BORDO = "#0e4d64"         # bordo dei pannelli
CIANO = "#00e5ff"         # ciano principale
CIANO_CHIARO = "#9df6ff"
CIANO_DEBOLE = "#3d7f99"
AMBRA = "#ffb000"         # avvisi / badges
ROSSO = "#ff4757"         # stop / blocchi
VERDE = "#2ee6a8"         # ok / profitti


def calcola_dati_mercato(chiusure_chiuse, periodo_veloce, periodo_lento):
    """Da una lista di chiusure orarie calcola i valori da mostrare.
    Funzione pura (niente schermo): si può provare da sola nei test."""
    sma_v = calcola_sma(chiusure_chiuse, periodo_veloce)[-1]
    sma_l = calcola_sma(chiusure_chiuse, periodo_lento)[-1]
    segnale = valuta_segnale(chiusure_chiuse, periodo_veloce, periodo_lento)
    distanza = None
    if sma_v is not None and sma_l not in (None, 0):
        distanza = (sma_v - sma_l) / sma_l * 100
    return {
        "sma_veloce": sma_v,
        "sma_lenta": sma_l,
        "segnale": segnale,
        "distanza_pct": distanza,
    }


class CodaLog(logging.Handler):
    """Collega i messaggi del bot (bot.log) alla finestra: li mette
    in una coda che l'interfaccia legge e stampa nel pannello messaggi."""

    def __init__(self, coda):
        super().__init__(level=logging.INFO)
        self.coda = coda

    def emit(self, record):
        self.coda.put(self.format(record))


class FinestraJarvis:
    def __init__(self, radice):
        self.radice = radice
        self.config = bot.carica_config()
        self.config["mode"] = "paper"  # l'interfaccia è SOLO simulazione

        self.coda_log = queue.Queue()
        logging.getLogger("bot").addHandler(CodaLog(self.coda_log))

        self.stop_event = threading.Event()
        self.thread_bot = None
        self.thread_backtest = None
        self.portafoglio = None
        self.stato = {
            "prezzo": None, "sma_veloce": None, "sma_lenta": None,
            "segnale": None, "distanza_pct": None,
            "prossimo_controllo": None, "bloccato": False,
        }
        self.angolo = 0

        self.crea_interfaccia()
        self.aggiorna_schermo()
        self.anima_reattore()

        # Primo aggiornamento dei dati di mercato (sola lettura, pubbliche)
        threading.Thread(target=self.aggiorna_dati_iniziali, daemon=True).start()
        self.log_grafico("Sistema avviato. Premi AVVIA PAPER per iniziare la simulazione.")

    # --------------------------------------------------
    # Costruzione della finestra
    # --------------------------------------------------

    def crea_interfaccia(self):
        r = self.radice
        r.title("J.A.R.V.I.S. - Trading Console (PAPER)")
        r.configure(bg=SFONDO)
        r.geometry("1120x780")
        r.minsize(900, 640)

        # --- Intestazione ---
        intest = tk.Frame(r, bg=SFONDO)
        intest.pack(fill="x", padx=16, pady=(12, 4))
        tk.Label(intest, text="J.A.R.V.I.S.", font=("Consolas", 26, "bold"),
                 fg=CIANO, bg=SFONDO).pack(side="left")
        tk.Label(intest, text="JUST A RATHER VERY INTELLIGENT SYSTEM  •  TRADING CONSOLE",
                 font=("Consolas", 10), fg=CIANO_DEBOLE, bg=SFONDO).pack(side="left", padx=14, pady=8)
        tk.Label(intest, text=" PAPER • SOLO SIMULAZIONE ", font=("Consolas", 11, "bold"),
                 fg=AMBRA, bg="#2a1c00", bd=1, relief="solid").pack(side="right", pady=4)

        # --- Zona centrale: pannello sinistro | reattore | pannello destro ---
        centro = tk.Frame(r, bg=SFONDO)
        centro.pack(fill="x", padx=16, pady=6)

        self.pannello_sinistro = self.crea_pannello(centro, "ANALISI MERCATO")
        self.pannello_sinistro.pack(side="left", fill="both", expand=True, padx=(0, 8))

        self.tela = tk.Canvas(centro, width=330, height=330, bg=SFONDO,
                              highlightthickness=0)
        self.tela.pack(side="left", padx=4)

        self.pannello_destro = self.crea_pannello(centro, "PORTAFOGLIO PAPER")
        self.pannello_destro.pack(side="right", fill="both", expand=True, padx=(8, 0))

        # Valori del pannello sinistro
        self.val_prezzo = self.riga_valore(self.pannello_sinistro, "PREZZO BTC/USDT", 15, CIANO_CHIARO)
        self.val_sma_v = self.riga_valore(self.pannello_sinistro, f"SMA {self.config['sma_fast']}", 12)
        self.val_sma_l = self.riga_valore(self.pannello_sinistro, f"SMA {self.config['sma_slow']}", 12)
        self.val_segnale = self.riga_valore(self.pannello_sinistro, "SEGNALE", 12, AMBRA)
        self.val_distanza = self.riga_valore(self.pannello_sinistro, "DISTANZA TRA MEDIE", 12)
        self.val_trend = self.riga_valore(self.pannello_sinistro, "TREND", 12)
        self.val_conto = self.riga_valore(self.pannello_sinistro, "PROSSIMO CONTROLLO BOT", 12, CIANO_DEBOLE)

        # Valori del pannello destro
        self.val_saldo = self.riga_valore(self.pannello_destro, "SALDO TOTALE (USDT)", 15, CIANO_CHIARO)
        self.val_pnl = self.riga_valore(self.pannello_destro, "PROFITTO / PERDITA", 12)
        self.val_num = self.riga_valore(self.pannello_destro, "OPERAZIONI CHIUSE", 12)
        self.val_vinte = self.riga_valore(self.pannello_destro, "% OPERAZIONI VINCENTI", 12)
        self.val_posizione = self.riga_valore(self.pannello_destro, "POSIZIONE APERTA", 11, AMBRA)
        self.val_rischio = self.riga_valore(
            self.pannello_destro, "RISCHIO",
            10, CIANO_DEBOLE)
        self.val_rischio.config(
            text=f"SL -{self.config['stop_loss_pct']}%  •  TP +{self.config['take_profit_pct']}%  •  "
                 f"max {self.config['max_position_pct']}%/operazione\n"
                 f"Blocco perdita giornaliera: -{self.config['max_daily_loss_pct']}%")

        # Stato del sistema sotto il reattore
        self.etichetta_stato = tk.Label(r, text="SISTEMA IN ATTESA", font=("Consolas", 13, "bold"),
                                         fg=CIANO, bg=SFONDO)
        self.etichetta_stato.pack(pady=(2, 6))

        # --- Pulsanti ---
        pulsanti = tk.Frame(r, bg=SFONDO)
        pulsanti.pack(pady=4)
        stile = {"font": ("Consolas", 12, "bold"), "bd": 1, "relief": "solid",
                 "activebackground": "#0a2e3d", "cursor": "hand2", "padx": 14, "pady": 7}
        self.btn_avvia = tk.Button(pulsanti, text="▶  AVVIA PAPER", fg=SFONDO, bg=CIANO,
                                   activeforeground=SFONDO, command=self.avvia_bot, **stile)
        self.btn_avvia.pack(side="left", padx=6)
        self.btn_ferma = tk.Button(pulsanti, text="■  FERMA", fg=ROSSO, bg=SFONDO,
                                   command=self.ferma_bot, state="disabled", **stile)
        self.btn_ferma.pack(side="left", padx=6)
        self.btn_backtest = tk.Button(pulsanti, text="BACKTEST 6 MESI", fg=CIANO,
                                      bg=SFONDO, command=self.avvia_backtest, **stile)
        self.btn_backtest.pack(side="left", padx=6)
        tk.Button(pulsanti, text="APRI trades.csv", fg=CIANO_DEBOLE, bg=SFONDO,
                  command=self.apri_trades, **stile).pack(side="left", padx=6)

        # --- Registro messaggi ---
        reg = self.crea_pannello(r, "REGISTRO MESSAGGI")
        reg.pack(fill="both", expand=True, padx=16, pady=(8, 4))
        self.testo_log = tk.Text(reg, bg="#010409", fg="#7df9ff", font=("Consolas", 10),
                                 bd=0, highlightthickness=0, state="disabled", wrap="word")
        barra_log = tk.Scrollbar(reg, command=self.testo_log.yview)
        self.testo_log.config(yscrollcommand=barra_log.set)
        self.testo_log.pack(side="left", fill="both", expand=True)
        barra_log.pack(side="right", fill="y")

        # --- Avviso legale in fondo ---
        tk.Label(r, text="Solo simulazione con soldi finti: nessun ordine reale viene mai inviato da questa finestra. "
                         "I risultati passati non garantiscono guadagni futuri. Non è consulenza finanziaria.",
                 font=("Consolas", 9), fg=CIANO_DEBOLE, bg=SFONDO, wraplength=1080, justify="center"
                 ).pack(pady=(2, 10))

        r.protocol("WM_DELETE_WINDOW", self.chiudi_finestra)

    def crea_pannello(self, padre, titolo):
        """Creaw un riquadro con bordo ciano e titolo in alto."""
        cornice = tk.Frame(padre, bg=PANNELLO, bd=1, relief="solid",
                           highlightbackground=BORDO, highlightthickness=1)
        piano = tk.Frame(cornice, bg=PANNELLO)
        piano.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        etichetta = tk.Label(piano, text=f"◆  {titolo}", font=("Consolas", 11, "bold"),
                             fg=CIANO, bg=PANNELLO)
        etichetta.pack(anchor="w", pady=(2, 8))
        return piano

    def riga_valore(self, pannello, titolo, dimensione=12, colore=CIANO):
        """Riga 'etichetta piccola + valore grande'. Restituisce l'etichetta del valore."""
        tk.Label(pannello, text=titolo, font=("Consolas", 9), fg=CIANO_DEBOLE,
                 bg=PANNELLO).pack(anchor="w", pady=(6, 0))
        valore = tk.Label(pannello, text="—", font=("Consolas", dimensione, "bold"),
                          fg=colore, bg=PANNELLO)
        valore.pack(anchor="w")
        return valore

    # --------------------------------------------------
    # Reattore animato (solo disegni sul Canvas)
    # --------------------------------------------------

    def anima_reattore(self):
        self.angolo = (self.angolo + 2) % 360
        self.disegna_reattore(self.angolo)
        self.radice.after(50, self.anima_reattore)

    def disegna_reattore(self, angolo):
        t = self.tela
        t.delete("all")
        cx, cy = 165, 165

        def arco(r, inizio, estensione, colore, larghezza):
            t.create_arc(cx - r, cy - r, cx + r, cy + r, start=inizio,
                         extent=estensione, style="arc", outline=colore, width=larghezza)

        def cerchio(r, colore, larghezza=2):
            t.create_oval(cx - r, cy - r, cx + r, cy + r, outline=colore, width=larghezza)

        # Anelli esterni che ruotano in direzioni opposte
        cerchio(150, BORDO, 2)
        for i in range(12):  # tacche intorno al reattore
            a = math.radians(angolo * 0.5 + i * 30)
            x1, y1 = cx + 138 * math.cos(a), cy + 138 * math.sin(a)
            x2, y2 = cx + 150 * math.cos(a), cy + 150 * math.sin(a)
            t.create_line(x1, y1, x2, y2, fill=CIANO_DEBOLE, width=2)
        arco(122, angolo, 100, CIANO, 5)
        arco(122, angolo + 180, 100, CIANO, 5)
        arco(105, -angolo, 70, CIANO_CHIARO, 3)
        arco(105, -angolo + 160, 140, CIANO_DEBOLE, 3)
        cerchio(88, CIANO, 3)
        arco(72, angolo * 2, 90, AMBRA, 3)
        arco(72, angolo * 2 + 180, 90, AMBRA, 3)

        # Palline orbitali
        for i, r in enumerate((122, 105)):
            a = math.radians(angolo * (2 if i == 0 else -1) + i * 90)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            t.create_oval(x - 5, y - 5, x + 5, y + 5, fill=CIANO_CHIARO, outline="")

        # Nucleo che pulsa
        impulso = 5 * (0.5 + 0.5 * math.sin(math.radians(angolo * 3)))
        for r, col in ((46, "#05303d"), (38, "#076178"), (30 + impulso, CIANO), (20 + impulso, CIANO_CHIARO)):
            t.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline="")

        # Testo "BTC" al centro basso del reattore
        t.create_text(cx, cy + 58, text="BTC / USDT", fill=CIANO_DEBOLE,
                      font=("Consolas", 10, "bold"))

    # --------------------------------------------------
    # Dati di mercato (lettura pubblica, thread separato)
    # --------------------------------------------------

    def aggiorna_dati_iniziali(self):
        """Prima lettura dei prezzi appena aperta la finestra."""
        try:
            exchange = bot.crea_exchange(self.config, "paper")
            self.aggiorna_prezzi(exchange)
        except Exception as e:
            self.coda_log.put(f"Avviso avvio: {e}")

    def aggiorna_prezzi(self, exchange):
        """Scarica prezzo e medie e li salva nello stato condiviso."""
        ticker = exchange.fetch_ticker(self.config["symbol"])
        self.stato["prezzo"] = float(ticker["last"])
        candele = exchange.fetch_ohlcv(self.config["symbol"], self.config["timeframe"],
                                       limit=self.config["ohlcv_limit"])
        chiuse = [float(c[4]) for c in candele[:-1]]
        dati = calcola_dati_mercato(chiuse, self.config["sma_fast"], self.config["sma_slow"])
        self.stato.update(dati)

    # --------------------------------------------------
    # Giro del bot in background (thread)
    # --------------------------------------------------

    def avvia_bot(self):
        if self.thread_bot and self.thread_bot.is_alive():
            return
        self.stop_event.clear()
        self.stato["bloccato"] = False
        self.portafoglio = bot.Portafoglio(self.config["initial_balance_usdt"])
        self.btn_avvia.config(state="disabled")
        self.btn_ferma.config(state="normal")
        self.thread_bot = threading.Thread(target=self.gira_bot, daemon=True)
        self.thread_bot.start()

    def ferma_bot(self):
        self.stop_event.set()
        self.btn_ferma.config(state="disabled")

    def gira_bot(self):
        """Il ciclo vero e proprio: usa bot.ciclo (regole identiche alla
        versione da terminale) e tra un controllo e l'altro aggiorna
        il prezzo mostrato ogni 10 secondi."""
        exchange = bot.crea_exchange(self.config, "paper")
        log = logging.getLogger("bot")
        log.info("Bot PAPER avviato dall'interfaccia (simulazione, soldi finti).")
        while not self.stop_event.is_set():
            try:
                continua = bot.ciclo(self.portafoglio, exchange, self.config, "paper")
                self.aggiorna_prezzi(exchange)
                if not continua:
                    self.stato["bloccato"] = True
                    log.error("Bot fermato: blocco perdita giornaliera raggiunto.")
                    break
            except Exception as e:
                # Rete caduta o errore API: registriamo e riproviamo, niente crash
                log.error(f"Errore nel giro (il bot continua): {e}")

            # Attesa fino al prossimo controllo, aggiornando il prezzo
            secondi = int(self.config["loop_seconds"])
            for _ in range(secondi):
                if self.stop_event.is_set():
                    break
                self.stato["prossimo_controllo"] = secondi
                # Ogni 10 secondi rinfreschiamo prezzo e medie a schermo
                if secondi % 10 == 0:
                    try:
                        self.aggiorna_prezzi(exchange)
                    except Exception:
                        pass
                self.stop_event.wait(1)
                secondi -= 1
        log.info("Bot PAPER fermato.")
        self.radice.after(0, self.bot_terminato)

    def bot_terminato(self):
        self.btn_avvia.config(state="normal")
        self.btn_ferma.config(state="disabled")
        self.stato["prossimo_controllo"] = None

    def chiudi_finestra(self):
        self.stop_event.set()
        self.radice.destroy()

    # --------------------------------------------------
    # Backtest (stesso thread di sfondo)
    # --------------------------------------------------

    def avvia_backtest(self):
        if self.thread_backtest and self.thread_backtest.is_alive():
            return
        self.btn_backtest.config(state="disabled")
        self.log_grafico("Backtest avviato: scarico gli ultimi 6 mesi da Binance...")
        self.thread_backtest = threading.Thread(target=self.gira_backtest, daemon=True)
        self.thread_backtest.start()

    def gira_backtest(self):
        import io
        from contextlib import redirect_stdout
        import backtest as modulo_backtest
        buffer = io.StringIO()
        try:
            with redirect_stdout(buffer):
                modulo_backtest.main()
            for riga in buffer.getvalue().splitlines():
                if riga.strip():
                    self.coda_log.put(f"[BACKTEST] {riga}")
        except Exception as e:
            self.coda_log.put(f"[BACKTEST] Errore: {e}")
        self.radice.after(0, lambda: self.btn_backtest.config(state="normal"))

    def apri_trades(self):
        percorso = os.path.join(bot.CARTELLA, "trades.csv")
        if os.path.exists(percorso):
            os.startfile(percorso)  # lo apre con Excel/Blocco note
        else:
            messagebox.showinfo("Nessuna operazione",
                                "Il file trades.csv verrà creato alla prima operazione del bot paper.")

    # --------------------------------------------------
    # Aggiornamento schermo (ogni 200 ms, solo thread grafico)
    # --------------------------------------------------

    def aggiorna_schermo(self):
        # Messaggi in arrivo dal bot/backtest
        while True:
            try:
                messaggio = self.coda_log.get_nowait()
            except queue.Empty:
                break
            self.log_grafico(messaggio)

        s = self.stato
        p = self.portafoglio

        if s["prezzo"]:
            self.val_prezzo.config(text=f"{s['prezzo']:,.2f} USDT")
        if s["sma_veloce"]:
            self.val_sma_v.config(text=f"{s['sma_veloce']:,.2f}")
        if s["sma_lenta"]:
            self.val_sma_l.config(text=f"{s['sma_lenta']:,.2f}")
        if s["distanza_pct"] is not None:
            segno = "+" if s["distanza_pct"] >= 0 else ""
            self.val_distanza.config(text=f"{segno}{s['distanza_pct']:.2f}%")
        if s["sma_veloce"] and s["sma_lenta"]:
            sopra = s["sma_veloce"] > s["sma_lenta"]
            self.val_trend.config(
                text="SOPRA la media lenta" if sopra else "SOTTO la media lenta",
                fg=VERDE if sopra else ROSSO)

        testo_segnale = {"BUY": "INCROCIO DI ACQUISTO", "SELL": "INCROCIO DI VENDITA"}.get(
            s["segnale"], "NESSUN SEGNALE")
        self.val_segnale.config(text=testo_segnale,
                                fg={ "BUY": VERDE, "SELL": ROSSO }.get(s["segnale"], AMBRA))

        if s["prossimo_controllo"] is not None:
            self.val_conto.config(text=f"tra {s['prossimo_controllo']} s")
        else:
            self.val_conto.config(text="—")

        # Portafoglio
        if p is not None:
            prezzo = s["prezzo"] or 0.0
            self.val_saldo.config(text=f"{p.valore_totale(prezzo):,.2f} USDT")
            self.val_pnl.config(text=f"{p.profitto_totale:+,.2f} USDT",
                                fg=VERDE if p.profitto_totale >= 0 else ROSSO)
            self.val_num.config(text=str(p.operazioni_chiuse))
            pct = (p.operazioni_vincenti / p.operazioni_chiuse * 100) if p.operazioni_chiuse else 0.0
            self.val_vinte.config(text=f"{pct:.1f}%")
            if p.quantita > 0:
                self.val_posizione.config(
                    text=f"{p.quantita:.6f} BTC @ {p.prezzo_ingresso:,.2f}\n"
                         f"SL {p.stop_loss:,.2f} • TP {p.take_profit:,.2f}", fg=AMBRA)
            else:
                self.val_posizione.config(text="NESSUNA", fg=CIANO_DEBOLE)
        else:
            self.val_saldo.config(text=f"{self.config['initial_balance_usdt']:,.2f} USDT")

        # Stato generale
        in_esecuzione = self.thread_bot is not None and self.thread_bot.is_alive()
        if s["bloccato"]:
            self.etichetta_stato.config(text="■ BLOCCO PERDITA GIORNALIERA RAGGIUNTO", fg=ROSSO)
        elif in_esecuzione:
            self.etichetta_stato.config(text="● BOT PAPER IN ESECUZIONE", fg=VERDE)
        elif self.thread_backtest and self.thread_backtest.is_alive():
            self.etichetta_stato.config(text="● BACKTEST IN CORSO...", fg=AMBRA)
        else:
            self.etichetta_stato.config(text="SISTEMA IN ATTESA", fg=CIANO)

        self.radice.after(200, self.aggiorna_schermo)

    def log_grafico(self, messaggio):
        self.testo_log.config(state="normal")
        self.testo_log.insert("end", messaggio + "\n")
        self.testo_log.see("end")
        self.testo_log.config(state="disabled")


def main():
    radice = tk.Tk()
    FinestraJarvis(radice)
    radice.mainloop()


if __name__ == "__main__":
    main()
